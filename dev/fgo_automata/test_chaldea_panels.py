"""Offline Tk workflow: imported calculation, explicit rules and static quests."""
from copy import deepcopy
import json
from pathlib import Path
import tempfile
import tkinter as tk
from tkinter import ttk
import unittest
from unittest.mock import patch

from plan_editor import PlanEditor
from script_input import import_confirmation_valid
from turn_plan import new_plan, make_group, load_plan
from test_visual_workbench import button, widgets


ROOT = Path(__file__).parent
TEST_OUTPUT = ROOT/'evidence/chaldea_bridge_20261111'


class ChaldeaPanelTests(unittest.TestCase):
    def setUp(self):
        TEST_OUTPUT.mkdir(parents=True, exist_ok=True)
        self.window = tk.Tk(); self.window.withdraw()
        self.editor = PlanEditor(self.window, ROOT, new_plan(1))
        self.errors = []
        self.editor.error = self.errors.append

    def tearDown(self):
        self.window.update_idletasks(); self.window.destroy()

    def import_share(self, quest=None):
        panel = self.editor.script_panel
        source = json.loads((ROOT/'fixtures/chaldea-share-synthetic.json').read_text(encoding='utf-8'))
        if quest is not None: source['quest'] = deepcopy(quest)
        panel.input.insert('1.0', json.dumps(source,ensure_ascii=False))
        panel.analyze(); self.assertEqual(panel.review['errors'], [])
        panel.apply(); self.assertEqual(self.errors, [])

    def test_import_adopt_confirm_save_reload_and_handoff_retains_unknowns(self):
        self.import_share()
        e = self.editor; panel = e.chaldea_panel
        source = deepcopy(e.plan['chaldea_import']['source'])
        e.plan['turns'][0]['groups'].append(make_group('member2', 'AA'))
        original = deepcopy(e.plan['turns'][0]['groups'][0])
        panel.owner.set(e.member_names()['member2']); panel.gate.set('QAB')
        self.assertEqual(panel.critical.get(), '待确认')
        panel.adopt()
        self.assertEqual(self.errors, [])
        turn = e.plan['turns'][0]
        self.assertEqual(turn['groups'][0], original)
        self.assertEqual(len(turn['groups']), 2)
        self.assertNotIn('imported_attack_sequence', turn)
        self.assertTrue(all(c['require_critical'] is None for c in turn['groups'][1]['attack_sequence'] if c['card_kind']=='normal'))
        self.assertEqual(e.plan['chaldea_import']['source'], source)
        self.assertIn('完整伤害 / NP 回收结果', panel.summary.get('1.0', 'end'))
        with tempfile.TemporaryDirectory(dir=str(TEST_OUTPUT)) as folder:
            path = Path(folder)/'reviewed.json'
            with patch('plan_editor.filedialog.asksaveasfilename', return_value=str(path)):
                panel.confirm()
            self.assertEqual(self.errors, [])
            self.assertTrue(import_confirmation_valid(e.plan))
            self.assertEqual(load_plan(path), e.plan)
            from execution_handoff import write_request
            with patch('script_panel.write_request', side_effect=lambda request,unused:write_request(request, Path(folder)/'outbox')):
                panel.handoff()
            requests = list((Path(folder)/'outbox').glob('*.json'))
            self.assertEqual(len(requests), 1)
            request = json.loads(requests[0].read_text(encoding='utf-8'))
            self.assertFalse(request['device_dispatch'])
            self.assertTrue(request['configuration_pending'])
            self.assertEqual(request['plan'], e.plan)
            self.assertEqual(e.notebook.tab(e.notebook.select(), 'text'), '剧本输入与识别')

    def test_adopt_requires_explicit_gate_owner_and_does_not_modify_plan(self):
        self.import_share()
        before = deepcopy(self.editor.plan)
        self.editor.chaldea_panel.adopt()
        self.assertEqual(self.editor.plan, before)
        self.assertIn('门槛角色', str(self.errors[-1]))

    def test_conflicting_source_color_is_visible_at_adopt_and_stays_source_color(self):
        self.import_share()
        e = self.editor; panel = e.chaldea_panel
        cards = e.plan['turns'][0]['imported_attack_sequence']
        index = next(i for i,c in enumerate(cards) if c['card_kind']=='normal')
        cards[index].update(color='Q', atlas_default_color='B', color_status='source_atlas_conflict_or_unknown')
        e.show_turn()
        self.assertIn('源色 Q / Atlas 默认 B', panel.color_warning.get())
        self.assertIn('保留明确源色', panel.color_warning.get())
        panel.owner.set(e.member_names()['member2']); panel.gate.set('QAB'); panel.adopt()
        self.assertEqual(self.errors, [])
        adopted = e.plan['turns'][0]['groups'][-1]
        self.assertEqual(adopted['attack_sequence'][index]['color'], 'Q')
        self.assertEqual(adopted['source_chaldea_attack']['sequence'][index]['atlas_default_color'], 'B')

    def test_share_quest_button_opens_exact_cached_tuple_without_binding(self):
        ref = dict(region='JP',id=94072598,phase=1,enemyHash='1_0483_5e12e66')
        self.import_share(ref)
        e = self.editor; before = deepcopy(e.plan)
        button(e.chaldea_panel, '查看分享关卡').invoke()
        panel = e.quest_panel
        self.assertEqual(e.notebook.tab(e.notebook.select(),'text'), '关卡与状态资料')
        self.assertEqual((panel.region.get(),panel.query.get(),panel.phase.get(),panel.enemy_hash.get()),
                         ('JP','94072598','1','1_0483_5e12e66'))
        self.assertEqual(panel.raw_data['share_quest'],ref)
        self.assertEqual(panel.raw_data['catalog_phase']['enemy_hash'],ref['enemyHash'])
        self.assertIn('静态敌方',panel.details.get('1.0','end'))
        self.assertEqual(e.plan,before)

    def test_uncached_share_quest_or_hash_retains_source_without_substitution(self):
        self.import_share()
        e = self.editor; panel = e.quest_panel
        for ref in (dict(region='JP',id=94072598,phase=1,enemyHash='not-cached-version'),
                    dict(region='JP',id=999999999,phase=7,enemyHash='source-version')):
            with self.subTest(ref=ref):
                e.plan['chaldea_import']['source']['quest'] = deepcopy(ref)
                e.chaldea_panel.reload(); before = deepcopy(e.plan)
                e.chaldea_panel.open_share_quest()
                self.assertEqual(panel.query.get(),str(ref['id']))
                self.assertEqual(panel.phase.get(),str(ref['phase']))
                self.assertEqual(panel.enemy_hash.get(),ref['enemyHash'])
                self.assertIn('未缓存',panel.details.get('1.0','end'))
                self.assertEqual(panel.raw_data['share_quest'],ref)
                self.assertEqual(e.plan,before)

    def test_share_quest_missing_region_phase_or_hash_is_not_defaulted(self):
        self.import_share()
        e = self.editor; panel = e.quest_panel
        for ref, field, expected in [
                (dict(id=94072598,phase=1,enemyHash='1_0483_5e12e66'),'region',''),
                (dict(region='JP',id=94072598,enemyHash='1_0483_5e12e66'),'phase','未提供'),
                (dict(region='JP',id=94072598,phase=1),'enemy_hash','未指定')]:
            with self.subTest(field=field):
                e.plan['chaldea_import']['source']['quest'] = deepcopy(ref)
                before = deepcopy(e.plan)
                e.chaldea_panel.open_share_quest()
                self.assertEqual(getattr(panel,field).get(),expected)
                self.assertIn('未提供',panel.details.get('1.0','end'))
                self.assertEqual(e.plan,before)

    def test_imported_skill_target_must_be_selected_before_source_pending_clears(self):
        self.import_share()
        e = self.editor
        action = e.plan['turns'][0]['regular_actions'][0]
        action.update(target_ref=None, source_target_status='源友方目标缺失')
        e.show_turn(); e.edit_item('regular_actions', 0)
        dialog = next(w for w in widgets(e) if isinstance(w, tk.Toplevel))
        target = next(w for w in widgets(dialog) if isinstance(w, ttk.Combobox) and w.get()=='待确认，请选择目标')
        button(dialog, '保存动作').invoke()
        self.assertIn('source_target_status', e.plan['turns'][0]['regular_actions'][0])
        target.set('无指定目标'); button(dialog, '保存动作').invoke()
        updated = e.plan['turns'][0]['regular_actions'][0]
        self.assertNotIn('source_target_status', updated)
        self.assertIsNone(updated['target_ref'])

    def test_local_no_target_action_preserves_existing_semantics_without_import(self):
        e = self.editor
        action = dict(action_id='local-action',kind='skill',actor_ref='member1',skill=1,target_ref=None,
                      source_target_status='本地资料：无需选人；实际窗口待核验')
        e.plan['turns'][0]['regular_actions'] = [deepcopy(action)]
        e.show_turn(); e.edit_item('regular_actions',0)
        dialog = next(w for w in widgets(e) if isinstance(w,tk.Toplevel))
        choices = [w for w in widgets(dialog) if isinstance(w,ttk.Combobox)]
        self.assertNotIn('待确认，请选择目标',[w.get() for w in choices])
        self.assertIn('无指定目标',[w.get() for w in choices])
        button(dialog,'保存动作').invoke()
        self.assertEqual(self.errors,[])
        self.assertEqual(e.plan['turns'][0]['regular_actions'][0],action)

    def test_quest_version_selection_static_binding_and_buff_search(self):
        e = self.editor; panel = e.quest_panel
        before = deepcopy(e.plan)
        panel.query.set('94072598'); panel.search()
        self.assertEqual(len(panel.records), 1)
        panel.results.selection_set(0); panel.select()
        self.assertEqual(panel.phase.get(), '请选择')
        panel.attach(); self.assertEqual(e.plan, before)
        panel.phase.set('1'); panel.load_versions()
        self.assertEqual(panel.enemy_hash.get(), '未指定')
        self.assertGreater(len(panel.versions), 1)
        cached = next(key for key, row in panel.versions.items() if row['cached'])
        panel.enemy_hash.set(cached); panel.show_phase()
        self.assertIn('静态敌方', panel.details.get('1.0', 'end'))
        self.assertNotIn('source_records', panel.details.get('1.0', 'end'))
        self.assertNotIn('"raw"', panel.details.get('1.0', 'end'))
        self.assertIn('raw', panel.raw_data)
        panel.attach()
        self.assertEqual(e.plan['quest_reference']['enemy_hash'], cached)
        self.assertFalse(e.plan['quest_reference']['observed'])
        self.assertEqual(e.plan.get('quest_reentry'), before.get('quest_reentry'))
        with tempfile.TemporaryDirectory(dir=str(TEST_OUTPUT)) as folder:
            path = Path(folder)/'quest.json'
            with patch('plan_editor.filedialog.asksaveasfilename', return_value=str(path)):e.save()
            self.assertEqual(load_plan(path)['quest_reference'], e.plan['quest_reference'])
        panel.kind.set('状态 / Buff'); panel.query.set('MISS'); panel.search()
        self.assertGreater(len(panel.records), 0)
        panel.results.selection_set(0); panel.select()
        self.assertIn('非当前 Buff 实例', panel.details.get('1.0', 'end'))
        ref = deepcopy(e.plan['quest_reference']); panel.attach()
        self.assertEqual(e.plan['quest_reference'], ref)

    def test_external_calculator_buttons_only_open_requested_application(self):
        panel = self.editor.chaldea_panel
        with patch('chaldea_panel.webbrowser.open', return_value=True) as opened:
            panel.open_web(); opened.assert_called_once_with('https://chaldea.center/laplace', new=2)
        with patch('chaldea_panel.filedialog.askopenfilename', return_value=''):
            with patch('chaldea_panel.subprocess.Popen') as started:
                panel.open_local(); started.assert_not_called()


if __name__ == '__main__':
    unittest.main()
