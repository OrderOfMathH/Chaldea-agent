"""Original Store entry evidence; synthetic owners only, no current task access."""
import subprocess
import unittest
from copy import deepcopy
from execution_pages import digest
from device_session import DeviceError
import test_execution_entry_trial as fixture


class EntryBaselineTests(unittest.TestCase):
    def setUp(self):
        self.f=fixture.EntryTrialTests();self.f.setUp();self.addCleanup(self.f.doCleanups)
        f=self.f;f.build();f.r.authorize_trial(f.authorization('support_list'));f.start_entry()
        selected=f.select();f.r.dispatch_entry(selected['action']['action_id'])
        self.frame=f.nav('team_confirmation','enter_quest')
        self.ticket=f.r.observe_entry(self.frame)['action'];self.aid=self.ticket['action_id']

    def test_original_observation_persisted_once_not_effect(self):
        f=self.f;before=deepcopy(f.r._entry_frame)
        f.r.dispatch_entry(self.aid)
        row=f.h.state()['entry_effect_baselines'][self.aid]
        self.assertEqual(row['payload']['observation'],before)
        self.assertEqual(row['sha256'],digest(row['payload']))
        self.assertEqual(row['status'],'pre_dispatch_not_effect')
        self.assertFalse(row['native_return_verified']);self.assertFalse(row['effect_verified'])
        count=len(f.fake.calls);state=f.h.state()
        with self.assertRaisesRegex(DeviceError,'frame_invalidated'):f.r.dispatch_entry(self.aid)
        self.assertEqual(len(f.fake.calls),count)
        self.assertEqual(f.h.state()['entry_effect_baselines'],state['entry_effect_baselines'])
        self.assertEqual(f.h.state()['supervised_trial']['used'],2)
        f.r.observe_entry(f.nav('battle_command'))
        self.assertIsNone(f.r.event);self.assertEqual(f.h.state()['cursor'],0)
        self.assertEqual(f.h.state()['entry_effect_baselines'][self.aid],row)

    def test_command_timeout_keeps_baseline_unknown_without_retry(self):
        f=self.f;runner=f.s.runner;calls=[]
        def uncertain(args,timeout=5):
            if 'input' in args:
                calls.append(list(args));raise subprocess.TimeoutExpired('OFFLINE-ADB',timeout)
            return runner(args,timeout=timeout)
        f.s.runner=uncertain
        f.r.dispatch_entry(self.aid)
        self.assertEqual(len(calls),1)
        row=f.h.state()['entry_effect_baselines'][self.aid]
        self.assertFalse(row['effect_verified']);self.assertFalse(row['native_return_verified'])
        self.assertEqual(f.r.entry_session.state['pending']['dispatch_state'],'uncertain')
        with self.assertRaises(DeviceError):f.r.dispatch_entry(self.aid)
        self.assertEqual(len(calls),1);self.assertEqual(f.h.state()['cursor'],0)

    def test_stop_prevents_new_baseline_and_dispatch(self):
        f=self.f;count=len(f.fake.calls);f.r.stop()
        with self.assertRaises(DeviceError):f.r.dispatch_entry(self.aid)
        self.assertEqual(len(f.fake.calls),count)
        self.assertNotIn(self.aid,f.h.state().get('entry_effect_baselines',{}))


if __name__=='__main__':unittest.main()
