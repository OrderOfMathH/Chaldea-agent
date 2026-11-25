"""Source-schema fixtures and explicit player choices, never game outcomes."""
from copy import deepcopy
import json
from pathlib import Path
import unittest

from chaldea_workflow import adopt_attack, source_summary
from script_input import analyze, apply_review, confirm_imported_draft, import_confirmation_valid
from turn_plan import new_plan, missing_fields, make_group
from visual_model import read_catalog, read_master_catalog

ROOT = Path(__file__).parent


class ChaldeaWorkflowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.catalog = read_catalog(ROOT)
        cls.masters = read_master_catalog(ROOT)

    def setUp(self):
        self.source = json.loads((ROOT / 'fixtures/chaldea-share-synthetic.json').read_text(encoding='utf-8'))
        base = new_plan(1)
        review = analyze(json.dumps(self.source), self.catalog, base, self.masters)
        self.plan = apply_review(review, base)

    def test_adopts_mixed_owners_in_source_order_and_explicit_gate_appends(self):
        first = make_group('member1', 'AA')
        self.plan['turns'][0]['groups'].append(first)
        before = deepcopy(self.plan)
        result = adopt_attack(self.plan, 0, 'member2', 'AA', 'require_source')
        turn = result['turns'][0]
        group = turn['groups'][-1]
        self.assertEqual(self.plan, before)
        self.assertEqual(turn['groups'][0], first)
        self.assertEqual((group['owner_ref'], group['gate_order']), ('member2', 'AA'))
        self.assertEqual([c['owner_ref'] for c in group['attack_sequence']], ['member2', 'member4', 'member2'])
        self.assertEqual([c['require_critical'] for c in group['attack_sequence']], [False, True, False])
        self.assertNotIn('imported_attack_sequence', turn)
        self.assertEqual(group['source_chaldea_attack']['sequence'], before['turns'][0]['imported_attack_sequence'])
        self.assertEqual(result['chaldea_import']['source'], self.source)
        self.assertFalse(turn['wave_confirmed'])
        self.assertIsNone(turn['sl_actions'])
        self.assertFalse(import_confirmation_valid(result))
        with self.assertRaisesRegex(ValueError, '尚未采用'):
            adopt_attack(result, 0, 'member2', 'AA', 'require_source')

    def test_critical_policies_are_player_choices_and_unknown_stays_pending(self):
        ignored = adopt_attack(self.plan, 0, 'member2', 'A', 'ignore')
        unknown = adopt_attack(self.plan, 0, 'member2', 'A', 'unknown')
        self.assertEqual([c['require_critical'] for c in ignored['turns'][0]['groups'][0]['attack_sequence']],
                         [False, False, False])
        self.assertEqual([c['require_critical'] for c in unknown['turns'][0]['groups'][0]['attack_sequence']],
                         [False, None, None])
        self.assertTrue(any('暴击' in issue for issue in missing_fields(unknown)))
        self.plan['turns'][0]['imported_attack_sequence'][1]['source_critical'] = None
        with self.assertRaisesRegex(ValueError, '源暴击值缺失'):
            adopt_attack(self.plan, 0, 'member2', 'A', 'require_source')

    def test_three_np_sequence_needs_explicit_owner_and_gate(self):
        self.plan['turns'][0]['imported_attack_sequence'] = [
            dict(owner_ref='member%d' % i, card_kind='np', source_critical=False) for i in (1, 2, 3)]
        for owner, colors in ((None, 'Q'), ('member1', ''), ('member1', None)):
            with self.assertRaises(ValueError):
                adopt_attack(self.plan, 0, owner, colors, 'ignore')
        group = adopt_attack(self.plan, 0, 'member1', 'Q', 'ignore')['turns'][0]['groups'][0]
        self.assertEqual(group['gate_order'], 'Q')
        self.assertTrue(all(card['card_kind'] == 'np' for card in group['attack_sequence']))

    def test_partial_unknown_color_and_unknown_policy_do_not_change_plan(self):
        for mode in ('partial', 'color', 'policy'):
            plan = deepcopy(self.plan)
            if mode == 'partial':
                plan['turns'][0]['imported_attack_sequence'].pop()
            elif mode == 'color':
                plan['turns'][0]['imported_attack_sequence'][1]['color'] = None
            before = deepcopy(plan)
            with self.assertRaises(ValueError):
                adopt_attack(plan, 0, 'member2', 'A', 'bad' if mode == 'policy' else 'ignore')
            self.assertEqual(plan, before)

    def test_existing_confirmation_digest_detects_adoption_change(self):
        confirmed = confirm_imported_draft(self.plan)
        self.assertTrue(import_confirmation_valid(confirmed))
        changed = adopt_attack(confirmed, 0, 'member2', 'A', 'ignore')
        self.assertFalse(import_confirmation_valid(changed))
        self.assertTrue(import_confirmation_valid(confirm_imported_draft(changed)))

    def test_source_color_conflict_is_visible_and_explicit_adoption_keeps_source_color(self):
        card = self.plan['turns'][0]['imported_attack_sequence'][1]
        card.update(color='B', atlas_default_color='Q', color_status='source_atlas_conflict_or_unknown')
        self.assertIn('源色B / Atlas默认Q', source_summary(self.plan))
        changed = adopt_attack(self.plan, 0, 'member2', 'A', 'ignore')
        self.assertEqual(changed['turns'][0]['groups'][0]['attack_sequence'][1]['color'], 'B')
        self.assertIn('源色B / Atlas默认Q', source_summary(changed))
        self.assertFalse(import_confirmation_valid(changed))

    def test_unknown_attack_owner_and_plan_without_source_candidates_raise_explicitly(self):
        self.plan['turns'][0]['imported_attack_sequence'][1]['owner_ref'] = 'unknown-member'
        before = deepcopy(self.plan)
        with self.assertRaises(ValueError):
            adopt_attack(self.plan, 0, 'member2', 'A', 'ignore')
        self.assertEqual(self.plan, before)
        with self.assertRaisesRegex(ValueError, '尚未采用'):
            adopt_attack(new_plan(1), 0, 'member2', 'A', 'ignore')

    def test_summary_keeps_missing_data_and_simulation_limits_explicit(self):
        text = source_summary(self.plan)
        self.assertIn('没有携带完整伤害 / NP 回收结果', text)
        self.assertIn('Lv.待确认', text)
        self.assertIn('源攻击待采用', text)
        self.assertIn('多组指令卡', text)
        self.assertIn('SL 顺序', text)
        self.assertIn('不是屏幕卡位', text)
        self.assertIn('当前未导入', source_summary(new_plan(1)))


if __name__ == '__main__':
    unittest.main()
