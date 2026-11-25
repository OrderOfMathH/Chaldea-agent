"""Synthetic inputs only; no Chaldea service, BBC or game interaction."""
import base64
from copy import deepcopy
import gzip
import json
from pathlib import Path
import tempfile
import tkinter as tk
import unittest
from unittest.mock import patch

from chaldea_share import decode_share, convert_share, MAX_JSON
from script_input import analyze, apply_review
from turn_plan import new_plan, save_plan, load_plan, missing_fields
from visual_model import read_catalog, read_master_catalog, execution_preview
from execution_handoff import build_request, preflight
from plan_editor import PlanEditor

ROOT = Path(__file__).parent
FIXTURE = ROOT / 'fixtures' / 'chaldea-share-synthetic.json'


def encoded(source, legacy=False):
    raw = gzip.compress(json.dumps(source, ensure_ascii=False).encode('utf-8'), mtime=0)
    return (base64.b64encode(raw).decode('ascii') if legacy else
            'G' + base64.urlsafe_b64encode(raw).decode('ascii').rstrip('='))


class ChaldeaShareTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.catalog = read_catalog(ROOT)
        cls.masters = read_master_catalog(ROOT)

    def setUp(self):
        self.source = json.loads(FIXTURE.read_text(encoding='utf-8'))
        self.base = new_plan(2)
        self.base['title'] = '原玩家草稿保持不变'

    def review(self, source=None):
        return analyze(json.dumps(self.source if source is None else source, ensure_ascii=False),
                       self.catalog, self.base, self.masters)

    def test_g_legacy_and_inline_url_decode_same_data(self):
        for value in [encoded(self.source), encoded(self.source, True),
                      'https://chaldea.center/laplace/share?data=' + encoded(self.source)]:
            self.assertEqual(decode_share(value), self.source)
            self.assertTrue(analyze(value, self.catalog, self.base, self.masters)['can_apply'])

    def test_actions_interleave_targets_swap_identity_and_trailing_skill(self):
        before = deepcopy(self.base)
        result = self.review()
        self.assertEqual(result['errors'], [])
        self.assertEqual(self.base, before)
        plan = result['plan']
        first, second, tail = plan['turns']
        actions = first['regular_actions']
        self.assertEqual([a['source_index'] for a in actions], list(range(6)))
        self.assertEqual([a.get('actor_ref', 'swap') for a in actions],
                         ['member1', 'master', 'member2', 'swap', 'member4', 'member3'])
        self.assertEqual(actions[0]['target_ref'], 'member3')
        self.assertEqual(actions[1]['target_ref'], 'enemy2')
        self.assertEqual(actions[5]['target_ref'], 'enemy3')
        self.assertEqual((actions[3]['out_ref'], actions[3]['in_ref']), ('member1', 'member4'))
        self.assertEqual(second['regular_actions'][2]['actor_ref'], 'member1')
        self.assertEqual(second['regular_actions'][2]['target_ref'], 'member2')
        self.assertEqual(tail['regular_actions'][0]['source_index'], 11)
        self.assertEqual(plan['chaldea_import']['planned_final_slots'], ['member%d' % i for i in range(1, 7)])

    def test_attack_order_np_normals_and_simulated_critical_preserved_not_applied(self):
        plan = self.review()['plan']
        cards = plan['turns'][0]['imported_attack_sequence']
        self.assertEqual([(c['owner_ref'], c['card_kind']) for c in cards],
                         [('member2', 'np'), ('member4', 'normal'), ('member2', 'normal')])
        self.assertEqual([c['source_critical'] for c in cards], [False, True, False])
        self.assertTrue(all(c['require_critical'] is None for c in cards))
        self.assertEqual([c.get('color') for c in cards], [None, 'Q', 'A'])
        for turn in plan['turns']:
            self.assertEqual(turn['groups'], [])
            self.assertIsNone(turn['sl_actions'])
            self.assertFalse(turn['wave_confirmed'])

    def test_targets_follow_post_swap_current_slot(self):
        self.source['actions'][4].update(svt=1, skill=0, options={'playerTarget': 0, 'enemyTarget': 0})
        result = self.review()
        self.assertEqual(result['errors'], [])
        action = result['plan']['turns'][0]['regular_actions'][4]
        self.assertEqual(action['source_targets']['player_ref'], 'member4')

    def test_source_and_roundtrip_are_lossless_and_stale_apply_rejected(self):
        result = self.review()
        plan = apply_review(result, self.base)
        self.assertEqual(plan['chaldea_import']['source'], self.source)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / '导入.json'
            save_plan(plan, path)
            self.assertEqual(load_plan(path), plan)
            self.assertEqual(execution_preview(load_plan(path), self.catalog), execution_preview(plan, self.catalog))
        self.base['title'] = 'changed'
        with self.assertRaises(ValueError):
            apply_review(result, self.base)

    def test_formation_only_never_becomes_empty_confirmed_actions(self):
        self.source['actions'] = []
        self.source['delegate'] = {}
        plan = self.review()['plan']
        self.assertEqual(plan['chaldea_import']['kind'], 'formation_only')
        self.assertIsNone(plan['turns'][0]['regular_actions'])
        self.assertIsNone(plan['turns'][0]['sl_actions'])
        self.assertEqual(plan['turns'][0]['groups'], [])

    def test_simulator_loadout_preserves_levels_extra_slots_and_card_settings(self):
        item = self.source['team']['onFieldSvts'][0]
        item.update(lv=120, tdLv=5, atkFou=2000, hpFou=1000, grandSvt=True,
                    appendLvs=[10, 10, 0, 0, 10], commandCodeIds=[None, 8400010, None, None, None],
                    cardStrengthens=[0, 20, 0, 0, 0],
                    equip1=dict(id=9402100, lv=100, limitBreak=True),
                    equip2=dict(id=99999999, lv=1, limitBreak=False), equip3=dict(id=None, lv=0))
        equipment = {9402100: dict(id=9402100, name='魔性菩萨', region='JP',
                                   max_level=100, source_sha256='local-test-source')}
        plan, _ = convert_share(self.source, self.catalog, self.masters, equipment)
        member = plan['party'][0]
        config = member['chaldea_configuration']
        self.assertEqual((config['servant_level'], config['np_level']), (120, 5))
        self.assertEqual(config['append_levels'], item['appendLvs'])
        self.assertEqual(config['command_code_ids'], item['commandCodeIds'])
        self.assertEqual(config['card_strengthens'], item['cardStrengthens'])
        self.assertEqual(member['craft_essence']['id'], 9402100)
        self.assertEqual(member['craft_essence']['level'], 100)
        self.assertTrue(member['craft_essence']['mlb'])
        self.assertEqual(member['craft_essence']['ownership'], 'unknown')
        self.assertEqual([e['local_status'] for e in config['craft_essence_slots']], ['found', 'missing', 'empty'])
        self.assertEqual(plan['chaldea_import']['source'], self.source)

    def test_unknown_source_servant_and_equipment_remain_readable_without_catalog_binding(self):
        item = self.source['team']['onFieldSvts'][0]
        item.update(svtId=99999998, lv=80, tdLv=2, equip1=dict(id=99999999, lv=15, limitBreak=True))
        plan, _ = convert_share(self.source, self.catalog, self.masters, {})
        member = plan['party'][0]
        self.assertNotIn('data_ref', member)
        self.assertNotIn('craft_essence', member)
        self.assertEqual(member['chaldea_configuration']['servant_level'], 80)
        self.assertEqual(member['chaldea_configuration']['craft_essence_slots'][0]['local_status'], 'missing')

    def test_missing_loadout_values_are_unknown_and_invalid_source_values_are_rejected(self):
        plan = self.review()['plan']
        config = plan['party'][0]['chaldea_configuration']
        self.assertIsNone(config['servant_level'])
        self.assertIsNone(config['np_level'])
        self.assertIsNone(config['append_levels'])
        for key, value in [('lv', True), ('tdLv', 0), ('appendLvs', [11]),
                           ('commandCodeIds', [False]), ('grandSvt', 'yes'),
                           ('equip1', dict(id=9402100, lv=100, limitBreak='yes'))]:
            source = deepcopy(self.source)
            source['team']['onFieldSvts'][0][key] = value
            self.assertFalse(self.review(source)['can_apply'], key)

    def test_explicit_other_region_does_not_bind_same_id_to_jp_data(self):
        self.source['quest'] = dict(id=123, phase=1, enemyHash='test-only', region='NA')
        result = self.review()
        self.assertFalse(result['can_apply'])
        self.assertIn('未载入 NA 区服', result['errors'][0]['message'])
        self.source['quest']['region'] = 'JP'
        result = self.review()
        self.assertTrue(result['can_apply'])
        self.assertEqual(result['plan']['chaldea_import']['source']['quest'], self.source['quest'])

    def test_missing_values_no_skill_level_support_or_ascension_defaults(self):
        item = self.source['team']['onFieldSvts'][0]
        for key in ('skillLvs', 'skillIds', 'supportType', 'limitCount'):
            item.pop(key, None)
        plan = self.review()['plan']
        member = plan['party'][0]
        self.assertIsNone(member['is_support'])
        self.assertIsNone(member['data_ref']['display_ascension'])
        self.assertIsNone(member['skill_config']['1']['level'])
        self.assertIsNone(member['skill_config']['1']['skill_id'])
        self.assertIsNone(plan['turns'][0]['regular_actions'][0]['target_ref'])
        self.assertIn('目标待确认', execution_preview(plan, self.catalog))

    def test_two_identical_servants_remain_distinct_members(self):
        self.source['team']['backupSvts'][0] = deepcopy(self.source['team']['onFieldSvts'][0])
        plan = self.review()['plan']
        self.assertEqual(plan['party'][0]['display_name'], plan['party'][3]['display_name'])
        self.assertEqual(plan['turns'][0]['regular_actions'][4]['actor_ref'], 'member4')

    def test_unknown_action_and_special_delegate_prevent_partial_apply(self):
        for mutation in ('unknown', 'base', 'delegate'):
            source = deepcopy(self.source)
            if mutation == 'delegate':
                source['delegate']['tdTypeChanges'] = [3]
            else:
                source['actions'][2]['type'] = mutation
            result = self.review(source)
            self.assertFalse(result['can_apply'])
            self.assertIsNone(result['plan'])
            self.assertTrue(result['errors'])
            with self.assertRaises(ValueError):
                apply_review(result, self.base)

    def test_invalid_indexes_bool_and_one_based_skill_three_are_rejected(self):
        for key, bad in [('skill', 3), ('skill', True), ('svt', 3), ('svt', -1)]:
            source = deepcopy(self.source)
            source['actions'][0][key] = bad
            self.assertFalse(self.review(source)['can_apply'])
        for value in (True, 3, -1):
            source = deepcopy(self.source)
            source['actions'][0]['options']['playerTarget'] = value
            self.assertFalse(self.review(source)['can_apply'])

    def test_missing_extra_or_global_swap_indexes_are_rejected(self):
        for swaps in ([], [[0, 3], [0, 0]], [[True, 0], [0, 0]], [[0, 0]] * 3):
            source = deepcopy(self.source)
            source['delegate']['replaceMemberIndexes'] = swaps
            self.assertFalse(self.review(source)['can_apply'])

    def test_invalid_skill_version_is_not_guessed(self):
        self.source['team']['onFieldSvts'][0]['skillIds'][0] = 123
        self.assertFalse(self.review()['can_apply'])

    def test_card_conflict_remains_visible_and_source_index_not_screen_slot(self):
        self.source['actions'][6]['attacks'][1]['cardType'] = 2
        plan = self.review()['plan']
        candidate = plan['turns'][0]['imported_attack_sequence'][1]
        self.assertEqual(candidate['source_card_index'], 0)
        self.assertEqual(candidate['color'], 'B')
        self.assertEqual(candidate['atlas_default_color'], 'Q')
        self.assertEqual(candidate['color_status'], 'source_atlas_conflict_or_unknown')
        self.assertNotIn('observed_card_slot', candidate)

    def test_no_normal_order_is_not_filled(self):
        self.source['actions'][6]['attacks'] = self.source['actions'][6]['attacks'][:1]
        sequence = self.review()['plan']['turns'][0]['imported_attack_sequence']
        self.assertEqual(len(sequence), 1)
        self.assertEqual(sequence[0]['card_kind'], 'np')

    def test_duplicate_cards_missing_np_kind_and_extra_attack_rejected(self):
        for mode in ('duplicate', 'kind', 'extra'):
            source = deepcopy(self.source)
            cards = source['actions'][6]['attacks']
            if mode == 'duplicate':
                cards[2] = deepcopy(cards[1])
            elif mode == 'kind':
                cards[0].pop('isTD')
            else:
                cards.append(deepcopy(cards[-1]))
            self.assertFalse(self.review(source)['can_apply'])

    def test_bounded_decompression_corruption_duplicate_json_and_future_version(self):
        bomb = 'G' + base64.urlsafe_b64encode(gzip.compress(b' ' * (MAX_JSON + 1))).decode('ascii')
        extra = encoded(self.source) + 'AAAA'
        for value in (bomb, extra, 'GH4sI', '{"team":{},"team":{}}', '{"team":{},"x":NaN}'):
            with self.assertRaises(ValueError):
                decode_share(value)
        self.source['dataVer'] = 999
        self.assertFalse(self.review()['can_apply'])

    def test_offline_url_id_only_duplicates_and_foreign_url_rejected(self):
        for value in ('12345', 'https://chaldea.center/laplace/share?id=12345',
                      'https://example.com/?data=' + encoded(self.source),
                      'https://chaldea.center/laplace/share?data=x&data=y'):
            self.assertFalse(analyze(value, self.catalog, self.base)['can_apply'])

    def test_unknown_fields_and_multiple_formations_are_not_silently_dropped(self):
        for section in ('action', 'options', 'formation'):
            source = deepcopy(self.source)
            if section == 'action':
                source['actions'][0]['newActionFeature'] = True
            elif section == 'options':
                source['actions'][0]['options']['newTargetMode'] = 1
            else:
                source['team']['svts'] = []
            self.assertFalse(self.review(source)['can_apply'])

    def test_global_import_gate_blocks_preflight_even_after_player_fills_groups(self):
        from turn_plan import make_group
        plan = self.review()['plan']
        plan['turns'] = plan['turns'][:1]
        turn = plan['turns'][0]
        turn.update(regular_actions=[], sl_actions=[], wave_confirmed=True,
                    result_requirements=dict(require_break=False, break_target=None))
        turn.pop('imported_attack_sequence')
        group = make_group('member2', 'QAB')
        group['attack_sequence'] = [dict(owner_ref='member2', card_kind='normal',
            color=c, require_critical=False) for c in 'QAB']
        turn['groups'] = [group]
        self.assertTrue(any('分享映射' in x for x in missing_fields(plan)))
        request = build_request(plan)
        obs = dict(source='manual_annotation', scene='battle_attack_marker', wave=1, turn=1,
            captured_at_unix=100, plan_sha256=request['plan_sha256'],
            front=dict(member1=1, member2=2, member3=3), cards=[
                dict(slot=i+1, owner='member2', color=c) for i, c in enumerate('QQABB')])
        result = preflight(request, obs, now=101)
        self.assertEqual(result['status'], 'pause')
        self.assertFalse(result['device_dispatch'])
        self.assertTrue(any('分享映射' in x for x in result['blockers']))
        plan.pop('chaldea_import')
        request = build_request(plan)
        obs['plan_sha256'] = request['plan_sha256']
        self.assertEqual(preflight(request, obs, now=101)['status'], 'ready_for_adapter_validation')

    def test_malformed_delegate_and_unknown_master_third_skill_fail_closed(self):
        for bad in (False, [], 0):
            source = deepcopy(self.source)
            source['delegate'] = bad
            self.assertFalse(self.review(source)['can_apply'])
        self.source['team']['mysticCode']['mysticCodeId'] = 99999
        self.assertFalse(self.review()['can_apply'])


class ChaldeaEditorTests(unittest.TestCase):
    def setUp(self):
        self.root = tk.Tk()
        self.root.withdraw()
        self.editor = PlanEditor(self.root, ROOT, new_plan(1))

    def tearDown(self):
        self.root.update_idletasks()
        self.root.destroy()

    def test_original_panel_preview_apply_edit_save_reload(self):
        panel = self.editor.script_panel
        text = FIXTURE.read_text(encoding='utf-8')
        panel.input.insert('1.0', text)
        panel.analyze()
        self.assertEqual(panel.review['errors'], [])
        output = panel.output.get('1.0', 'end-1c')
        self.assertIn('Chaldea源攻击候选', output)
        self.assertIn('模拟critical=True', output)
        self.assertIn('Wave 待确认', output)
        self.assertEqual(self.editor.plan['title'], '新剧本')
        panel.apply()
        self.assertEqual(self.editor.visual.timeline.size(), 6)
        self.assertEqual(self.editor.count_var.get(), '3')
        self.assertEqual(self.editor.wave_var.get(), '待确认')
        self.editor.commit()
        self.assertFalse(self.editor.plan['turns'][0]['wave_confirmed'])
        self.editor.wave_var.set('2')
        self.editor.commit()
        self.assertTrue(self.editor.plan['turns'][0]['wave_confirmed'])
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'editor.json'
            with patch('plan_editor.filedialog.asksaveasfilename', return_value=str(path)):
                self.editor.save()
            expected = deepcopy(self.editor.plan)
            with patch('plan_editor.filedialog.askopenfilename', return_value=str(path)):
                self.editor.open()
            self.assertEqual(self.editor.plan, expected)
            self.assertEqual(self.editor.wave_var.get(), '2')
            self.assertEqual(self.editor.visual.timeline.size(), 6)


if __name__ == '__main__':
    unittest.main()
