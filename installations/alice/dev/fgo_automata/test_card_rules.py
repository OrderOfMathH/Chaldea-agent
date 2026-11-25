import unittest
import json
import tempfile
from pathlib import Path
from card_rules import match_groups, evaluate_result, RetryCursor
from card_preview import preview


def hand(colors='QAABB'):
    return [dict(slot=i+1, owner='alice', color=c) for i, c in enumerate(colors)]


def group(gid, colors):
    return dict(group_id=gid, owner_ref='alice',
                required_counts={c: colors.count(c) for c in set(colors)},
                attack_order=[dict(card_kind='normal', color=c, require_critical=False) for c in colors])


class CardRulesTests(unittest.TestCase):
    def test_priority_and_distinct_slots(self):
        r = match_groups(hand(), [group('qab', 'QAB'), group('baa', 'BAA')])
        self.assertEqual(r['selected'], 'qab')
        self.assertEqual(r['groups'][1]['slots'], [4, 2, 3])

    def test_no_borrowing_or_reusing(self):
        cards = hand('QABBB'); cards[1]['owner'] = 'other'
        self.assertEqual(match_groups(cards, [group('baa', 'BAA')])['status'], 'missing')

    def test_unknown_is_not_missing(self):
        cards = hand('QABBB'); cards[2]['color'] = None
        self.assertEqual(match_groups(cards, [group('baa', 'BAA')])['status'], 'unknown')

    def test_unknown_earlier_group_blocks_priority(self):
        cards = hand('AAABB'); cards[0]['color'] = None
        r = match_groups(cards, [group('qab', 'QAB'), group('baa', 'BAA')])
        self.assertIsNone(r['selected'])
        self.assertEqual(r['groups'][1]['status'], 'available')

    def test_two_card_gate_is_not_attack(self):
        g = group('aa', 'AA'); g['attack_order'] = None
        r = match_groups(hand(), [g])['groups'][0]
        self.assertEqual(len(r['slots']), 2)
        self.assertFalse(r['attack_complete'])

    def test_duplicate_slots_rejected(self):
        cards = hand(); cards[4]['slot'] = 1
        with self.assertRaises(ValueError): match_groups(cards, [group('qab', 'QAB')])

    def test_unknown_crit_config_not_executable(self):
        g = group('qab', 'QAB'); g['attack_order'][0]['require_critical'] = None
        self.assertFalse(match_groups(hand(), [g])['groups'][0]['attack_complete'])

    def test_numeric_crit_flag_rejected(self):
        g = group('qab', 'QAB'); g['attack_order'][0]['require_critical'] = 1
        with self.assertRaises(ValueError): match_groups(hand(), [g])

    def test_real_annotated_sample_missing(self):
        root = Path(__file__).resolve().parent
        r = preview(root.parent.parent / 'docs/design/turn-plan.draft.json',
                    root / 'evidence/cards_20261017/observation.json')
        self.assertEqual(r['match']['status'], 'missing')
        self.assertFalse(r['executable'])

    def test_wrong_turn_observation_rejected(self):
        root = Path(__file__).resolve().parent
        with self.assertRaises(ValueError):
            preview(root.parent.parent / 'docs/design/turn-plan.draft.json',
                    root / 'evidence/cards_20261017/observation.json', 1)

    def test_extra_must_finish_and_crit_is_one_way(self):
        self.assertEqual(evaluate_result([False], [True], True, True, False), 'unknown')
        self.assertEqual(evaluate_result([False], [True], True, True, True), 'passed')
        self.assertEqual(evaluate_result([True], [None], True, True, True), 'unknown')
        self.assertEqual(evaluate_result([True], [False], True, True, True), 'failed')
        self.assertEqual(evaluate_result([False], [None], True, False, True), 'failed')

    def test_groups_then_skill_no_replay_separate_counts(self):
        c = RetryCursor(['qab', 'baa'], ['skill1', 'skill2'])
        for skill_index in range(3):
            for group_index, gid in enumerate(['qab', 'baa']):
                self.assertEqual(c.next_action(), ('attack', gid))
                c.acknowledge('attack', 'failed')
                if skill_index == 2 and group_index == 1: break
                self.assertEqual(c.next_action()[0], 'restore')
                c.acknowledge('restore', 'passed')
                if group_index == 1:
                    self.assertEqual(c.next_action(), ('skill', 'skill%d' % (skill_index+1)))
                    c.acknowledge('skill', 'passed')
        self.assertEqual(c.next_action()[0], 'retreat_required')
        self.assertEqual((c.sl_count, c.attempt_count, c.restart_count), (2, 6, 5))

    def test_unknown_skill_never_replayed(self):
        c = RetryCursor(['qab'], ['skill1'])
        c.acknowledge('attack', 'failed'); c.acknowledge('restore', 'passed')
        c.acknowledge('skill', 'unknown')
        self.assertEqual(c.next_action()[0], 'pause')
        self.assertEqual(c.sl_count, 0)
        with self.assertRaises(ValueError): c.acknowledge('skill', 'passed')


if __name__ == '__main__':
    unittest.main()
