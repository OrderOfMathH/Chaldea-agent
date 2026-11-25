from copy import deepcopy
import json
from pathlib import Path
import tempfile
import tkinter as tk
import unittest
from unittest.mock import patch

from script_input import analyze, apply_review, resolve_record, InputIssue, digest, EXAMPLE,confirm_imported_draft
from execution_handoff import build_request, read_request, preflight, write_request
from visual_model import read_catalog, video_sample
from turn_plan import new_plan, save_plan, load_plan
from plan_editor import PlanEditor

ROOT = Path(__file__).parent
TEXT = '''标题：识别测试
总回合：1
T1 Wave1
技能：从者2 技能1 → 从者3；从者3 2 → 无目标
配卡：从者2 QAB 或 BAA
出卡1：从者2 Q暴击 > 从者2 A不要求 > 从者2 B暴击
出卡2：从者2 B暴击 > 从者2 A不要求 > 从者2 A不要求
SL：从者1 2 → 无目标；从者1 3 → 从者2
Break：敌方1
'''


class ScriptInputTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.catalog = read_catalog(ROOT)

    def setUp(self):
        self.base = video_sample(self.catalog)

    def test_order_targets_critical_and_source_roundtrip(self):
        before = deepcopy(self.base); result = analyze(TEXT, self.catalog, self.base)
        self.assertEqual(result['errors'], [])
        self.assertEqual(self.base, before)
        plan = apply_review(result, self.base); turn = plan['turns'][0]
        self.assertEqual([s['actor_ref'] for s in turn['regular_actions']], ['member2','member3'])
        self.assertEqual(turn['regular_actions'][0]['target_ref'], 'member3')
        self.assertEqual([g['gate_order'] for g in turn['groups']], ['QAB','BAA'])
        self.assertFalse(turn['groups'][0]['attack_sequence'][1]['require_critical'])
        self.assertEqual([s['skill'] for s in turn['sl_actions']], [2,3])
        self.assertEqual(turn['result_requirements']['break_target'], 'enemy1')
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'剧本.json'; save_plan(plan,path)
            self.assertEqual(load_plan(path),plan)

    def test_atlas_and_bbc_aliases_exact_only(self):
        record = resolve_record('#505500', self.catalog)
        self.assertEqual(record['svt_id'],505500)
        self.assertEqual(resolve_record('久远寺有珠',self.catalog)['svt_id'],505500)
        one=deepcopy(record);two=deepcopy(record);two['svt_id']=999999
        one['aliases']=two['aliases']=['测试歧义']
        with self.assertRaises(InputIssue): resolve_record('测试歧义',{1:one,2:two})

    def test_duplicate_named_party_requires_member_id(self):
        self.base['party'][0].update(display_name=self.base['party'][1]['display_name'],
                                    data_ref=deepcopy(self.base['party'][1]['data_ref']))
        result=analyze(TEXT.replace('从者2 技能1','久远寺有珠 技能1'),self.catalog,self.base)
        self.assertTrue(result['errors']); self.assertFalse(result['can_apply'])

    def test_unknown_text_not_silently_dropped_or_executed(self):
        result=analyze(TEXT+'随便用两个技能\n__import__("os").system("calc")', self.catalog,self.base)
        self.assertEqual(len(result['errors']),2)
        with self.assertRaises(ValueError): apply_review(result,self.base)

    def test_targets_and_crit_unknown_are_not_false(self):
        result=analyze(TEXT.replace('从者2 技能1 → 从者3','从者2 技能1').replace('Q暴击','Q'),self.catalog,self.base)
        self.assertFalse(result['can_apply'])
        self.assertIsNone(result['plan']['turns'][0]['groups'][0]['attack_sequence'][0]['require_critical'])
        self.assertIn('目标',result['errors'][0]['message'])

    def test_changed_plan_requires_fresh_review(self):
        result=analyze(TEXT,self.catalog,self.base); self.base['title']='changed'
        with self.assertRaises(ValueError): apply_review(result,self.base)

    def test_four_turn_gate_aa_does_not_invent_np(self):
        result=analyze('总回合：4\nT4 Wave1\n配卡：从者2 AA',self.catalog,self.base)
        self.assertTrue(result['can_apply']); self.assertEqual(len(result['plan']['turns']),4)
        turn=result['plan']['turns'][3]
        self.assertIsNone(turn['regular_actions']); self.assertIsNone(turn['sl_actions'])
        self.assertEqual(turn['groups'][0]['attack_sequence'],[])

    def test_formation_import_has_no_inferred_support_or_ascension(self):
        result=analyze(EXAMPLE,self.catalog,new_plan(1))
        self.assertTrue(result['can_apply'],result['errors'])
        m=result['plan']['party'][0]
        self.assertEqual(m['data_ref']['svt_id'],505500)
        self.assertIsNone(m['is_support']); self.assertIsNone(m['data_ref']['display_ascension'])

    def test_json_support_and_native_rejection(self):
        self.assertTrue(analyze(json.dumps(self.base),self.catalog)['can_apply'])
        self.assertFalse(analyze('{"battleSim":{}}',self.catalog)['can_apply'])

    def test_bad_wave_and_conflicting_counts_are_reported(self):
        for text in ['总回合：1\nT1 Wave0','总回合：1\n总回合：2\nT1']:
            result=analyze(text,self.catalog,self.base)
            self.assertFalse(result['can_apply'])


class HandoffTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls): cls.catalog=read_catalog(ROOT)

    def setUp(self):
        self.base=video_sample(self.catalog)
        self.plan=confirm_imported_draft(apply_review(analyze(TEXT,self.catalog,self.base),self.base))
        self.request=build_request(self.plan)
        self.obs=dict(source='manual_annotation',scene='battle_attack_marker',wave=1,turn=1,
            captured_at_unix=100,plan_sha256=self.request['plan_sha256'],
            front={'member1':1,'member2':2,'member3':3}, cards=[
                dict(slot=i+1,owner='member2',color=c) for i,c in enumerate('QAABB')])

    def test_unique_attack_cards_and_semantic_skill_targets(self):
        result=preflight(self.request,self.obs,now=102)
        self.assertEqual(result['status'],'ready_for_adapter_validation',result['blockers'])
        self.assertFalse(result['device_dispatch'])
        self.assertEqual(result['steps'][0]['observed_target_slot'],3)
        self.assertEqual([c['observed_card_slot'] for c in result['attack']],[1,2,4])
        self.assertTrue(result['reobserve_after_regular_actions'])

    def test_stale_unknown_wrong_turn_and_plan_are_blocked(self):
        for change in [dict(captured_at_unix=20),dict(source='bbc_template_candidate'),dict(turn=2),dict(plan_sha256='bad'),dict(front={})]:
            obs=dict(self.obs,**change); result=preflight(self.request,obs,now=102)
            self.assertEqual(result['status'],'pause'); self.assertEqual(result['steps'],[])

    def test_missing_cards_requests_retreat_without_dispatch(self):
        self.obs['cards']=[dict(slot=i+1,owner='member3',color='B') for i in range(5)]
        result=preflight(self.request,self.obs,now=102)
        self.assertEqual(result['status'],'retreat_required_not_dispatched')
        self.assertFalse(result['device_dispatch'])

    def test_np_requires_observed_availability(self):
        g=self.plan['turns'][0]['groups'][0]
        g.update(gate_order='AA',required_counts={'A':2},attack_sequence=[
            dict(card_kind='np',owner_ref='member2')]+[
            dict(card_kind='normal',owner_ref='member2',color='A',require_critical=False) for _ in range(2)])
        self.plan=confirm_imported_draft(self.plan)
        self.request=build_request(self.plan); self.obs['plan_sha256']=self.request['plan_sha256']
        self.assertEqual(preflight(self.request,self.obs,now=102)['status'],'pause')
        self.obs['np_available']={'member2':True}
        self.assertEqual(preflight(self.request,self.obs,now=102)['attack'][0]['observed_np_slot'],2)

    def test_tampered_request_rejected_and_snapshot_is_independent(self):
        self.plan['title']='change'; self.assertNotEqual(digest(self.plan),self.request['plan_sha256'])
        self.request['plan']['title']='tampered'
        with self.assertRaises(ValueError): preflight(self.request,self.obs,now=102)

    def test_unconfigured_future_turn_does_not_authorize_it_or_block_current(self):
        from turn_plan import resize_turns
        resize_turns(self.plan,2);self.plan['turns'][1]['regular_actions']=None
        self.plan=confirm_imported_draft(self.plan)
        self.request=build_request(self.plan);self.obs['plan_sha256']=self.request['plan_sha256']
        self.assertEqual(preflight(self.request,self.obs,now=102)['status'],'ready_for_adapter_validation')
        self.obs['turn']=2
        self.assertEqual(preflight(self.request,self.obs,index=1,now=102)['status'],'pause')

    def test_request_atomic_export_and_validation(self):
        with tempfile.TemporaryDirectory() as folder:
            path=write_request(self.request,folder)
            self.assertEqual(read_request(path),self.request)
            self.assertEqual(list(Path(folder).glob('*.tmp')),[])
            self.request['plan_sha256']='bad'
            with self.assertRaises(ValueError): write_request(self.request,folder)


class ScriptPanelTests(unittest.TestCase):
    def setUp(self):
        self.root=tk.Tk();self.root.withdraw()
        self.editor=PlanEditor(self.root,ROOT,video_sample(read_catalog(ROOT)))
        self.panel=self.editor.script_panel

    def tearDown(self):
        self.root.update_idletasks()
        self.root.destroy()

    def test_real_panel_analyze_apply_and_refresh(self):
        self.panel.input.insert('1.0',TEXT);self.panel.analyze()
        self.assertEqual(str(self.panel.apply_button.cget('state')),'normal')
        self.panel.apply()
        self.assertEqual(self.editor.plan['title'],'识别测试')
        self.assertEqual(self.editor.visual.timeline.size(),2)
        self.assertEqual(self.editor.plan['script_input']['review_status'],'applied_by_player')

    def test_text_edits_invalidate_old_review(self):
        self.panel.input.insert('1.0',TEXT);self.panel.analyze()
        self.panel.input.insert('end','\n不支持的动作')
        with patch.object(self.editor,'error') as error:
            self.panel.apply();self.assertTrue(error.called)

    def test_handoff_creates_snapshot_not_device_actions(self):
        self.panel.input.insert('1.0',TEXT);self.panel.analyze();self.panel.apply()
        with tempfile.TemporaryDirectory() as folder:
            self.editor.root=Path(folder);self.panel.handoff()
            path=next((Path(folder)/'outbox').glob('*.json'));request=read_request(path)
            self.assertFalse(request['device_dispatch'])
            self.assertEqual(request['plan']['title'],'识别测试')
            output = self.panel.output.get('1.0', 'end')
            self.assertIn('离线执行核对', output)
            self.assertIn('member2 技能1 → member3', output)


if __name__=='__main__':unittest.main()
