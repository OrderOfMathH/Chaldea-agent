import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from skill_step import SkillStepSession
from test_probe import FakeAdapter


class SkillAdapter(FakeAdapter):
    def __init__(self):
        super().__init__()
        self.presses = 0
        self.same = True
        self.fail_press = False

    def describe_skill(self, plan):
        return {'pixel': [147, 1160]}

    def same_skill_view(self, old, new, descriptor):
        return self.same

    def press_skill_once(self, descriptor):
        self.presses += 1
        if self.fail_press:
            raise RuntimeError('transport outcome unknown')


class SkillStepTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def make(self, a, permit=None, state='battle_attack_marker'):
        return SkillStepSession(self.tmp.name, lambda: a, lambda f, d: {'state': state},
                                lambda f: (f, {}), permit)

    def preview(self):
        a = SkillAdapter()
        s = self.make(a)
        self.assertEqual(s.run()['outcome'], 'preview_ready')
        self.assertEqual(a.presses, 0)
        self.assertTrue(a.closed)
        return s.preview

    def test_preview_is_read_only_and_one_dispatch_is_not_effect_success(self):
        permit = self.preview()
        a = SkillAdapter()
        s = self.make(a, permit)
        with patch.object(s.cancel, 'wait', return_value=False):
            self.assertEqual(s.run()['outcome'], 'sent_needs_review')
        self.assertEqual(a.presses, 1)
        self.assertEqual(a.captures, 7)
        self.assertFalse(s.result['effect_verified'])
        self.assertTrue((s.directory / 'intent.json').exists())
        self.assertTrue(permit['consumed'])
        with self.assertRaises(RuntimeError):
            s.run()
        other = SkillAdapter()
        self.assertEqual(self.make(other, permit).run()['outcome'], 'blocked')
        self.assertEqual(other.presses, 0)

    def test_stale_changed_and_unknown_views_do_not_press(self):
        for reason in ['expired', 'changed', 'unknown', 'mapping', 'plan']:
            permit = self.preview()
            a = SkillAdapter()
            if reason == 'expired':
                permit['at'] -= 121
            if reason == 'changed':
                a.same = False
            if reason == 'mapping':
                permit['descriptor']['pixel'] = [1, 2]
            if reason == 'plan':
                permit['plan']['front_slot'] = 2
            s = self.make(a, permit, 'unknown' if reason == 'unknown' else 'battle_attack_marker')
            self.assertEqual(s.run()['outcome'], 'blocked', reason)
            self.assertEqual(a.presses, 0)
            self.assertTrue(a.closed)

    def test_native_error_is_uncertain_never_retried(self):
        permit = self.preview()
        a = SkillAdapter()
        a.fail_press = True
        s = self.make(a, permit)
        self.assertEqual(s.run()['outcome'], 'dispatch_uncertain')
        self.assertEqual(a.presses, 1)
        self.assertTrue(a.closed)
        self.assertTrue(permit['consumed'])

    def test_stop_before_and_after_dispatch(self):
        for after in [False, True]:
            a = SkillAdapter()
            s = self.make(a, self.preview())
            if after:
                a.press_skill_once = lambda descriptor: s.request_stop()
            else:
                s.request_stop()
            self.assertEqual(s.run()['outcome'], 'stop_requested_after_dispatch' if after else 'stop_requested')
            self.assertEqual(s.result['dispatch_attempted'], after)
            self.assertFalse((Path(self.tmp.name) / 'probe.lock').exists())

    def test_lock_owned_by_another_session_is_preserved(self):
        permit = self.preview()
        lock = Path(self.tmp.name) / 'probe.lock'
        lock.write_text('other')
        a = SkillAdapter()
        self.assertEqual(self.make(a, permit).run()['outcome'], 'blocked')
        self.assertEqual(a.captures, 0)
        self.assertEqual(a.presses, 0)
        self.assertEqual(lock.read_text(), 'other')

    def test_failed_cleanup_invalidates_preview(self):
        a = SkillAdapter()
        a.fail = 'close'
        s = self.make(a)
        self.assertEqual(s.run()['outcome'], 'cleanup_failed')
        self.assertIsNone(s.preview)


if __name__ == '__main__':
    unittest.main()
