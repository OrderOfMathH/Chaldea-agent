import ast
from copy import deepcopy
import json
import os
from pathlib import Path
import tempfile
import tkinter as tk
import unittest
from unittest.mock import patch
from loadout import choose_master
from master_skill_panel import target_mode, build_master_action, validate_master_change, preview_master_change
from plan_builders import planned_front, planned_positions
from plan_editor import PlanEditor
from test_visual_workbench import button, widgets
from turn_plan import new_plan,load_plan,save_plan

ROOT=Path(__file__).parent
BASE=ROOT/'plans/alice-max-t1-test-1.0.json'
RECORDS={r['id']:r for r in json.loads((ROOT/'catalog/atlas-local.json').read_text(encoding='utf-8'))['mystic_codes']}


def sample(count=2,code=210):
    p=new_plan(count);p['party']=deepcopy(load_plan(BASE)['party'])
    return choose_master(p,RECORDS[code],True,10)


class MasterModelTests(unittest.TestCase):
    def test_catalog_target_types_and_list_order_not_zero_raw_num(self):
        swap_codes=[]
        for r in RECORDS.values():
            self.assertEqual([s['display_order'] for s in r['skills']],[1,2,3])
            self.assertEqual([s['number'] for s in r['skills']],[0,0,0])
            for s in r['skills']:self.assertNotEqual(target_mode(s),'unknown')
            if any(target_mode(s)=='swap' for s in r['skills']):swap_codes.append(r['id'])
        self.assertEqual(swap_codes,[20,210,440])
        self.assertEqual(target_mode(dict(functions=[dict(funcTargetType='newRule')])),'unknown')

    def test_normal_group_single_enemy_and_missing_target(self):
        p=sample();a=build_master_action(p,0,RECORDS[210],1)
        self.assertEqual((a['actor_ref'],a['skill'],a['target_ref']),('master',1,None))
        self.assertEqual(a['master_skill_ref']['skill_id'],980073)
        with self.assertRaises(ValueError):build_master_action(p,0,RECORDS[210],1,'member1')
        for missing in [None,'member4']:
            with self.assertRaises(ValueError):build_master_action(p,0,RECORDS[210],2,missing)
        self.assertEqual(build_master_action(p,0,RECORDS[210],2,'member1')['target_ref'],'member1')
        p=sample(code=20)
        with self.assertRaises(ValueError):build_master_action(p,0,RECORDS[20],2)
        self.assertEqual(build_master_action(p,0,RECORDS[20],2,'enemy2')['target_ref'],'enemy2')

    def test_swap_uses_current_positions_across_turns_and_edit_prefix(self):
        p=sample();a=build_master_action(p,0,RECORDS[210],3,out='member1',inc='member6')
        p['turns'][0]['regular_actions'].append(a)
        self.assertEqual(planned_front(p,0),['member6','member2','member3'])
        self.assertEqual(planned_positions(p,0,0)[1],'member1')
        self.assertEqual(planned_positions(p,1)[6],'member1')
        with self.assertRaises(ValueError):build_master_action(p,1,RECORDS[210],3,out='member1',inc='member4')
        b=build_master_action(p,1,RECORDS[210],3,out='member6',inc='member4')
        p['turns'][1]['regular_actions'].append(b)
        self.assertEqual(planned_front(p,1),['member4','member2','member3'])
        with self.assertRaises(ValueError):build_master_action(p,0,RECORDS[210],3,out='member2',inc='member4',index=0)

    def test_disabled_stale_changed_outfit_are_explicitly_rejected(self):
        p=sample();p['mystic_code']['enabled']=False
        with self.assertRaises(ValueError):build_master_action(p,0,RECORDS[210],1)
        p=sample();p['mystic_code']['source_sha256']='stale'
        with self.assertRaises(ValueError):build_master_action(p,0,RECORDS[210],1)
        p=sample();p['turns'][0]['regular_actions'].append(build_master_action(p,0,RECORDS[210],3,out='member1',inc='member6'))
        with self.assertRaises(ValueError):validate_master_change(p,RECORDS[1],True)
        with self.assertRaises(ValueError):validate_master_change(p,RECORDS[210],False)
        validate_master_change(p,RECORDS[210],True)

    def test_python36_syntax(self):
        ast.parse((ROOT/'master_skill_panel.py').read_text(encoding='utf-8'),feature_version=(3,6))

    def test_swap_outfit_change_rebinds_legacy_and_bound_without_touching_source(self):
        for code in (20,440):
            p=load_plan(BASE);before=deepcopy(p)
            q,conflicts=preview_master_change(p,RECORDS[code],True,10)
            self.assertEqual(p,before);self.assertEqual(conflicts,[])
            swap=q['turns'][0]['regular_actions'][3]
            self.assertEqual(swap['master_skill_ref']['mystic_code_id'],code)
            self.assertEqual(swap['action_id'],p['turns'][0]['regular_actions'][3]['action_id'])
            self.assertEqual(planned_front(q,0),planned_front(p,0))
            self.assertEqual(q['turns'][0]['groups'],p['turns'][0]['groups'])
            r,conflicts=preview_master_change(q,RECORDS[210],True,10)
            self.assertEqual(conflicts,[]);self.assertEqual(r['turns'][0]['regular_actions'][3]['master_skill_ref']['mystic_code_id'],210)

    def test_outfit_preview_lists_normal_skill_conflicts_including_inactive_sl(self):
        p=sample();a=build_master_action(p,0,RECORDS[210],2,'member2')
        p['turns'][0]['regular_actions']=[a]
        p['turns'][1]['sl_actions']=[dict(a,action_id='inactive-sl')]
        p['inactive_turns']=[p['turns'].pop()];before=deepcopy(p)
        q,conflicts=preview_master_change(p,RECORDS[440],True,10)
        self.assertEqual(len(conflicts),2);self.assertIn('暂存 T2 SL',conflicts[1])
        self.assertEqual(p,before);self.assertEqual(q['turns'][0]['regular_actions'],[])
        with self.assertRaisesRegex(ValueError,'普通御主技能'):validate_master_change(p,RECORDS[440],True)

    def test_original_execution_review_keeps_master_skills_unsupported(self):
        from execution_plan import plan_preflight
        p=sample();p['turns'][0]['regular_actions'].append(build_master_action(p,0,RECORDS[210],2,'member2'))
        report=plan_preflight(p,dict(first_turn=1,last_turn=2))
        self.assertIn('master_skill_unsupported',[d['code'] for d in report['diagnostics']])
        self.assertFalse(report['production_ready']);self.assertFalse(report['device_dispatch'])


class MasterPanelTests(unittest.TestCase):
    def setUp(self):
        self.raw=BASE.read_bytes();self.env=patch.dict(os.environ,{'FGO_UI_OFFLINE':'1'});self.env.start()
        self.win=tk.Tk();self.win.withdraw();self.e=PlanEditor(self.win,ROOT,sample())

    def tearDown(self):
        self.win.update_idletasks();self.win.destroy();self.env.stop();self.assertEqual(BASE.read_bytes(),self.raw)

    def labels(self):return [w.cget('text') for w in self.e.visual.skills_box.winfo_children()]

    def test_click_swap_refresh_target_identity_undo_redo_and_roundtrip(self):
        e=self.e;panel=e.visual.master_skills
        self.assertEqual(len(panel.buttons),3)
        d=panel.open(3);d['out'].set('member1');d['inc'].set('member6');d['apply']()
        self.assertIn('终结的伊丽莎白',self.labels()[0]);self.assertEqual(planned_front(e.plan,0)[0],'member6')
        d=panel.open(2);self.assertNotIn('member1',[w.cget('value') for w in widgets(d['window']) if w.winfo_class()=='TRadiobutton'])
        d['target'].set('member6');d['apply']()
        self.assertEqual(e.plan['turns'][0]['regular_actions'][-1]['target_ref'],'member6')
        e.undo(-1);e.undo(-1);self.assertIn('蛇女房',self.labels()[0])
        e.undo(1);e.undo(1);self.assertIn('终结的伊丽莎白',self.labels()[0])
        with tempfile.TemporaryDirectory() as folder:
            target=Path(folder)/'master.json'
            with patch('plan_editor.filedialog.asksaveasfilename',return_value=str(target)):self.assertTrue(e.save())
            snapshot=deepcopy(e.plan)
            with patch('plan_editor.filedialog.askopenfilename',return_value=str(target)):e.open()
            self.assertEqual(e.plan,snapshot);self.assertIn('终结的伊丽莎白',self.labels()[0])
            self.assertEqual(load_plan(target),snapshot)

    def test_legacy_swap_unchanged_edit_preserves_entire_original(self):
        e=self.e;original=load_plan(BASE);e.plan=deepcopy(original);e.index=0;e.title_var.set(original['title']);e.refresh_turns()
        self.assertEqual(e.plan,original)
        index=next(i for i,a in enumerate(original['turns'][0]['regular_actions']) if a['kind']=='swap')
        d=e.edit_item('regular_actions',index)
        self.assertEqual(d['positions'][1],'member1')
        d['apply']();self.assertEqual(e.plan,original)

    def test_actual_button_group_skill_and_outfit_switch_refresh(self):
        e=self.e;panel=e.visual.master_skills;panel.buttons[1].invoke()
        button(e,'追加御主技能').invoke()
        self.assertEqual(e.plan['turns'][0]['regular_actions'][0]['actor_ref'],'master')
        e.undo(-1)
        e.visual.choose_master_code(list(RECORDS.values()))
        dialog=next(w for w in e.winfo_children() if isinstance(w,tk.Toplevel))
        combo=next(w for w in widgets(dialog) if w.winfo_class()=='TCombobox')
        combo.set(next(v for v in combo.cget('values') if v.startswith('1 · ')))
        button(dialog,'保存御主礼装').invoke()
        self.assertEqual(e.plan['mystic_code']['id'],1)
        self.assertIn('応急手当',panel.buttons[1].cget('text'))
        with patch.object(e,'error') as error:panel.open_swap();self.assertIn('没有换人技能',str(error.call_args))

    def test_switch_440_real_controls_cancel_confirm_undo_and_edit_swap(self):
        e=self.e;panel=e.visual.master_skills
        d=panel.open(3);d['out'].set('member1');d['inc'].set('member6');d['apply']()
        panel.buttons[1].invoke();button(e,'追加御主技能').invoke();before=deepcopy(e.plan)
        e.visual.choose_master_code(list(RECORDS.values()))
        dialog=next(w for w in e.winfo_children() if isinstance(w,tk.Toplevel))
        combo=next(w for w in widgets(dialog) if w.winfo_class()=='TCombobox')
        combo.set(next(v for v in combo.cget('values') if v.startswith('440 · ')))
        with patch('visual_workbench.messagebox.askyesno',return_value=False):button(dialog,'保存御主礼装').invoke()
        self.assertEqual(e.plan,before)
        with patch('visual_workbench.messagebox.askyesno',return_value=True):button(dialog,'保存御主礼装').invoke()
        self.assertEqual(e.plan['mystic_code']['id'],440)
        self.assertEqual(len(e.plan['turns'][0]['regular_actions']),1)
        self.assertIn('応急支援',panel.buttons[1].cget('text'))
        d=e.edit_item('regular_actions',0);d['apply']()
        e.undo(-1);self.assertEqual(e.plan,before)


if __name__=='__main__':unittest.main()
