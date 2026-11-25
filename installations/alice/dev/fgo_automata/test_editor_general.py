from copy import deepcopy
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile
import time
import tkinter as tk
import unittest
from unittest.mock import patch
from editor_document import edit_turns, duplicate, issues
from plan_editor import PlanEditor
from turn_plan import new_plan, load_plan, save_plan, make_group
from plan_builders import skill_action
from test_visual_workbench import button,widgets

ROOT=Path(__file__).parent
BASE=ROOT/'plans/alice-max-t1-test-1.0.json'


class DocumentTests(unittest.TestCase):
    def test_stable_ids_wave_and_reference_block(self):
        p=new_plan(2);p['turns'][0]['wave']=2
        p['turns'][0]['regular_actions']=[skill_action('member1',1)]
        p['turns'][0]['groups']=[make_group('member1','AA')]
        q,i=edit_turns(p,0,'duplicate')
        self.assertEqual([t['turn'] for t in q['turns']],[1,2,3])
        self.assertEqual(q['turns'][1]['wave'],2)
        self.assertNotEqual(q['turns'][0]['regular_actions'][0]['action_id'],q['turns'][1]['regular_actions'][0]['action_id'])
        r,j=edit_turns(q,1,'move',2)
        self.assertEqual(r['turns'][2]['turn_id'],q['turns'][1]['turn_id'])
        self.assertEqual(r['turns'][2]['groups'][0]['gate_order'],'AA')
        p['turns'][0]['groups'][0]['target_turn']=2
        with self.assertRaisesRegex(ValueError,'target_turn'):edit_turns(p,0,'move',1)

    def test_frozen_scope_rejected_and_extensions_reported(self):
        p=load_plan(BASE)
        with self.assertRaisesRegex(ValueError,'execution_scope'):edit_turns(p,0,'duplicate')
        self.assertTrue(any('单Boss自动目标' in r['message'] and r['layer']=='现场核验' for r in issues(p)))
        p['turns'][0]['editor_rules']={'success':'停止','hp_compare':'不高于','hp_value':'100'}
        self.assertTrue(any(r['layer']=='执行支持' for r in issues(p)))

    def test_actual_service_blocks_custom_plan_and_never_seeds_fake(self):
        with tempfile.TemporaryDirectory() as folder:
            f=Path(folder);p=new_plan(2);save_plan(p,f/'new.json')
            proc=subprocess.run([str(ROOT.parent/'codex_bridge/.venv/Scripts/python.exe'),str(ROOT/'editor_service.py'),
                '--saved',str(f/'new.json'),'--first','1','--last','2','--directory',str(f/'review'),'--intent','request_start'],capture_output=True,timeout=30,
                env=dict(os.environ,CHALDEA_TASK_ROOT=str(f/'task-service')))
            self.assertEqual(proc.returncode,0,proc.stderr)
            report=json.loads((f/'review/preflight.json').read_text(encoding='utf-8'))
            self.assertEqual(report['status'],'blocked');self.assertFalse(report['task_created'])
            self.assertIn('GeneralPlanService.preflight',report['actual_calls'])
            self.assertNotIn('bridge_fixed_baseline_only',[b['code'] for b in report['blockers']])
            self.assertIn('native_v2_input_effect_not_accepted',[b['code'] for b in report['blockers']])
            self.assertTrue(report['request_record_created']);self.assertFalse(report['execution_session_created'])
            import sqlite3
            db=Path(report['session_directory'])/'bridge.sqlite3';conn=sqlite3.connect(str(db))
            self.assertEqual(conn.execute('SELECT COUNT(*) FROM state').fetchone()[0],0);conn.close()


class EditorTests(unittest.TestCase):
    def setUp(self):
        self.task_tmp=tempfile.TemporaryDirectory();self.addCleanup(self.task_tmp.cleanup)
        self.offline=patch.dict(os.environ,{'FGO_UI_OFFLINE':'1','CHALDEA_TASK_ROOT':self.task_tmp.name});self.offline.start()
        self.win=tk.Tk();self.win.withdraw();self.plan=load_plan(BASE);self.raw=BASE.read_bytes()
        self.e=PlanEditor(self.win,ROOT,self.plan)

    def tearDown(self):
        self.win.destroy();self.offline.stop();self.assertEqual(BASE.read_bytes(),self.raw)

    def test_baseline_commit_and_unchanged_action_and_group_are_lossless(self):
        e=self.e;e.commit();self.assertEqual(e.plan,self.plan)
        e.edit_item('regular_actions',0)
        button(e,'保存动作').invoke();self.assertEqual(e.plan,self.plan)
        e.edit_group(0,deepcopy(e.plan['turns'][0]['groups'][0]));button(e,'保存本组').invoke()
        self.assertEqual(e.plan,self.plan)
        with tempfile.TemporaryDirectory() as folder:
            target=Path(folder)/'same.json'
            with patch('plan_editor.filedialog.asksaveasfilename',return_value=str(target)):self.assertTrue(e.save())
            self.assertEqual(load_plan(target),self.plan)

    def test_copy_paste_undo_redo_and_unknown_extension_kept(self):
        e=self.e;e.lists['regular_actions'].selection_set(0);e.copy_item('regular_actions',True)
        self.assertEqual(len(e.plan['turns'][0]['regular_actions']),11)
        self.assertEqual(e.plan['turns'][0]['regular_actions'][-1]['source'],'S09_T1_image')
        e.undo(-1);self.assertEqual(e.plan,self.plan)
        e.undo(1);self.assertEqual(len(e.plan['turns'][0]['regular_actions']),11)
        e.undo(-1);e.plan['turns'][0]['result_requirements']['future']={'unknown':None}
        e.commit();self.assertEqual(e.plan['turns'][0]['result_requirements']['future'],{'unknown':None})

    def test_new_graphic_document_turns_and_save_revision(self):
        e=self.e;d=e.new_document();d['title'].set('离线示例');d['members'].set('3');d['count'].set('2');d['apply']()
        self.assertEqual(len(e.plan['party']),3);self.assertEqual(len(e.plan['turns']),2)
        self.assertTrue(any('member1' in r['message'] and '助战身份' in r['message'] for r in issues(e.plan)))
        e.turn_operation('duplicate');self.assertEqual(len(e.plan['turns']),3)
        e.turn_operation('up');self.assertEqual(e.index,0)
        e.undo(-1);self.assertEqual(e.index,1)
        e.run_panel.inspect();self.assertTrue(e.run_panel.table.get_children())

    def test_service_rejects_unsaved_and_original_cannot_be_overwritten(self):
        e=self.e
        with patch.object(e,'error') as error:
            e.run_panel.preflight();self.assertIn('先保存',str(error.call_args))
        with patch('plan_editor.filedialog.asksaveasfilename',return_value=str(BASE)),patch.object(e,'error') as error:
            self.assertFalse(e.save());self.assertIn('冻结基准',str(error.call_args))

    def test_preflight_binds_immutable_saved_snapshot_and_reset_clears_report(self):
        e=self.e
        with tempfile.TemporaryDirectory() as folder:
            target=Path(folder)/'saved.json'
            with patch('plan_editor.filedialog.asksaveasfilename',return_value=str(target)):e.save()
            e.run_panel.preflight('request_start');review=e.run_panel.folder
            self.assertIsNotNone(e.run_panel.process)
            e.plan['title']='下一版本'
            until=time.monotonic()+15
            while e.run_panel.process is not None and time.monotonic()<until:
                self.win.update();time.sleep(.02)
            report=e.run_panel.report
            self.assertIsNotNone(report)
            self.assertEqual(report['status'],'blocked');self.assertFalse(report['task_created'])
            self.assertEqual(load_plan(review/'saved-snapshot.json')['title'],self.plan['title'])
            self.assertNotEqual(load_plan(review/'saved-snapshot.json')['title'],e.plan['title'])
            e.run_panel.reset_document()
            self.assertIsNone(e.run_panel.report);self.assertIsNone(e.run_panel.folder)
        # Never silently adjust extension references through the count spinbox.
        e.plan.pop('execution_scope',None);e.plan['turns'][0]['next_turn_id']='future-id'
        e.count_var.set('2')
        with patch.object(e,'error') as error:e.resize();self.assertIn('next_turn_id',str(error.call_args))

    def test_run_panel_task_status_pause_reconcile_and_independent_stop(self):
        e=self.e
        with tempfile.TemporaryDirectory() as folder:
            with patch('plan_editor.filedialog.asksaveasfilename',return_value=str(Path(folder)/'saved.json')):e.save()
            def wait():
                until=time.monotonic()+15
                while e.run_panel.process is not None and time.monotonic()<until:
                    self.win.update();time.sleep(.02)
                self.assertIsNone(e.run_panel.process)
            e.run_panel.preflight('request_start');wait();r=e.run_panel.report
            self.assertTrue(r['task_id']);self.assertFalse(r['task_created'])
            e.run_panel.task_control('pause');wait()
            value=json.loads((e.run_panel.folder/'task-status.json').read_text(encoding='utf-8'))
            self.assertTrue(value['pause_requested']);self.assertEqual(value['status'],'paused')
            e.run_panel.task_control('reconcile');wait()
            value=json.loads((e.run_panel.folder/'task-status.json').read_text(encoding='utf-8'))
            self.assertFalse(value['resumed'])
            e.run_panel.stop()
            self.assertTrue((Path(r['task_root'])/'tasks'/r['task_id']/'STOP').exists())


if __name__=='__main__':unittest.main()
