"""No device access. Result traces are synthetic; screenshot is same-source."""
from copy import deepcopy
import json
from pathlib import Path
import subprocess
import tempfile
import unittest

from battle_monitor import ResultMonitor, requirements_from_turn
from card_rules import RetryCursor
from test_battle_monitor import setup, frame, fact, settle
from turn_plan import new_plan, make_group, validate, save_plan, load_plan

ROOT = Path(__file__).parent


def monitor():
    ctx, req, base, policy = setup()
    req['break_detection'] = 'icon_or_bar'
    return ResultMonitor(ctx, req, base, policy)


def marker(target='enemy1', **changes):
    result = dict(fact(True, evidence='new-break-popup'), target_ref=target, new_since_dispatch=True)
    result.update(changes)
    return result


def marked(stamp=150, target='enemy1', **changes):
    f = frame(stamp, complete=False)
    f['break_markers'] = {target: marker(target, **changes)}
    return f


def settle_missing_bars(m):
    for t in (200, 300, 400):
        f = frame(t); f['enemies'] = {}
        result = m.feed(f, t)
    return result


class BreakIconTests(unittest.TestCase):
    def test_transient_new_target_marker_latched_until_chain_and_extra_finish(self):
        m = monitor()
        self.assertEqual(m.feed(marked(), 150)['status'], 'observing')
        result = settle_missing_bars(m)
        self.assertEqual(result['status'], 'passed')
        self.assertTrue(result['break_observed'])
        self.assertEqual(result['break_marker_evidence_id'], 'new-break-popup')

    def test_no_marker_no_bars_is_unknown_not_failure(self):
        m = monitor()
        self.assertEqual(settle_missing_bars(m)['status'], 'observing')
        self.assertEqual(m.tick(3100)['recommendation'], 'pause')

    def test_false_marker_is_not_confirmed_no_break(self):
        m = monitor(); f = marked(); f['break_markers']['enemy1']['value'] = False
        m.feed(f, 150)
        self.assertEqual(settle_missing_bars(m)['status'], 'observing')

    def test_wrong_enemy_old_popup_unknown_phase_or_low_confidence_not_latched(self):
        variants = [marked(target='enemy2'), marked(new_since_dispatch=False), marked(confidence=.1)]
        f = marked(); f['phase'] = 'unknown'; variants.append(f)
        f = marked(); f['break_markers']['enemy1'].pop('new_since_dispatch'); variants.append(f)
        for f in variants:
            m = monitor(); m.feed(f, 150)
            self.assertEqual(settle_missing_bars(m)['status'], 'observing')
            self.assertIsNone(m.break_marker_id)

    def test_old_bar_only_configuration_ignores_popup(self):
        m = ResultMonitor(*setup()); m.feed(marked(), 150)
        self.assertEqual(settle_missing_bars(m)['status'], 'observing')

    def test_no_break_proven_by_stable_unchanged_bars_uses_existing_sl_rules(self):
        m = monitor(); result = settle(m)
        self.assertEqual(result['status'], 'failed')
        cursor = RetryCursor(['QAB', 'BAA'], ['skill-2'])
        self.assertEqual(m.acknowledge_retry(cursor), ('restore', None))
        self.assertEqual(cursor.sl_count, 0)
        cursor.acknowledge('restore', 'passed')
        self.assertEqual(cursor.next_action(), ('attack', 'BAA'))

    def test_icon_and_unchanged_bar_conflict_pauses(self):
        m = monitor(); m.feed(marked(), 150)
        result = m.feed(frame(200, bars=2), 200)
        self.assertEqual(result['reason'], 'conflicting_break_icon_and_bars')
        self.assertEqual(result['recommendation'], 'pause')

    def test_bar_reduction_remains_accepted(self):
        self.assertEqual(settle(monitor(), bars=1)['status'], 'passed')

    def test_raw_template_candidate_cannot_be_promoted_to_result(self):
        m = monitor(); f = marked(); f['source'] = 'break_template_unverified'
        self.assertEqual(m.feed(f, 150)['recommendation'], 'pause')

    def test_malformed_fields_and_stop_do_not_continue(self):
        m = monitor(); f = marked(); f['break_markers'] = []
        self.assertEqual(m.feed(f, 150)['status'], 'unknown')
        m = monitor(); m.feed(marked(), 150)
        self.assertEqual(m.tick(160, stopped=True)['recommendation'], 'pause')

    def test_mode_validates_and_roundtrips_without_changing_card_or_sl_rules(self):
        p = new_plan(1); t = p['turns'][0]; g = make_group('member1', 'BBB')
        g['attack_sequence'] = [dict(card_kind='normal', owner_ref='member1', color='B', require_critical=False) for _ in range(3)]
        t['groups'] = [g]
        t['result_requirements'] = dict(require_break=True, break_target='enemy1', break_detection='icon_or_bar')
        self.assertEqual(requirements_from_turn(t, g['group_id'])['break_detection'], 'icon_or_bar')
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/'plan.json'; save_plan(p, path)
            self.assertEqual(load_plan(path), p)
        t['result_requirements']['break_detection'] = 'assume_absence_is_failure'
        with self.assertRaises(ValueError): validate(p)

    @unittest.skipUnless((ROOT/'.venv-vision/Scripts/python.exe').is_file(), 'Requires isolated vision runtime')
    def test_actual_template_detector_offline_in_vision_runtime(self):
        command = [str(ROOT/'.venv-vision/Scripts/python.exe'), str(ROOT.parents[1]/'tools/verify_break_icon.py')]
        result = subprocess.run(command, capture_output=True, text=True, timeout=60)
        self.assertEqual(result.returncode, 0, result.stderr)
        report = json.loads(result.stdout)
        self.assertTrue(report['screenshot_positive']['candidates'][0]['present'])
        self.assertFalse(report['screenshot_positive']['sl_allowed'])
        self.assertIsNone(report['synthetic_blank']['candidates'][0]['present'])
