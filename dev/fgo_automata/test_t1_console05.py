from copy import deepcopy
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT.parent/'codex_bridge'))
from editor_gateway import review
from task_service import TaskService,independent_stop
from turn_plan import load_plan,save_reviewed_plan
from editor_task_view import plan_summary,differences,state_label,task_text

COPY=ROOT/'plans/alice-max-t1-independent-test-20261029.json'
BASE=ROOT/'plans/alice-max-t1-test-1.0.json'

class ConsoleTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name);self.service=TaskService(self.root/'tasks')
        self.plan=load_plan(COPY)
    def submit(self,intent,req='one',budget=None):
        return review(COPY,1,1,self.root/req,intent,self.service.directory,budget)
    def test_production_actual_blocking_api(self):
        r=self.submit('request_start');self.assertFalse(r['task_created'])
        self.assertIn('TaskService.start_task',r['actual_calls']);self.assertTrue(r['blockers'])
        self.assertEqual(r['task_id'],self.submit('request_start','two')['task_id'])
    def test_review_not_game(self):
        r=self.submit('review_task');state=self.service.task_status(r['task_id'])
        self.assertIn('审阅',state_label(state));self.assertEqual(state['mode'],'offline_review')
        self.assertEqual(state['game_actions'],0)
    def test_trial_requires_explicit_budget(self):
        with self.assertRaisesRegex(ValueError,'budget_required'):self.submit('trial')
    def test_trial_inert_idempotent_stop_restart(self):
        budget=dict(max_inputs=1,close=0,launch=0,entries=0,retreats=0,support_refreshes=0,
                    ap=0,refills=0,quartz=0,command_spells=0,timeout_ms=1000)
        r=self.submit('trial',budget=budget);task=r['task_id']
        self.assertTrue(r['task_created']);self.assertIn('等待现场',state_label(r['task']))
        self.assertEqual(self.submit('trial','two',budget)['task_id'],task)
        frozen=Path(r['task']['frozen_path']).read_bytes()
        independent_stop(self.service.directory,task)
        restarted=TaskService(self.service.directory).task_status(task)
        self.assertEqual(state_label(restarted),'已停止');self.assertEqual(restarted['game_actions'],0)
        self.assertEqual(Path(restarted['frozen_path']).read_bytes(),frozen)
    def test_reviewed_save_reload_diff_frozen_original(self):
        p=deepcopy(self.plan);p['revision']+=1;p['title']+=' 离线另存'
        dest=self.root/'copy.json';save_reviewed_plan(p,dest)
        self.assertEqual(load_plan(dest),p);self.assertTrue(differences(self.plan,p))
        self.assertEqual(hashlib.sha256(BASE.read_bytes()).hexdigest(),'d78d065d224f5e471be220a6a82ef05586fab8a840c9cf80461e35b2b4fc3b38')
    def test_summary_all_strategy_and_unknowns(self):
        text=plan_summary(self.plan)
        self.assertIn('10常规动作',text);self.assertEqual(text.count('★实际暴击'),6)
        self.assertIn('observe_front_only_no_T2_actions',text)
        r=self.submit('request_start');state=self.service.task_status(r['task_id'])
        self.assertIn('未知 / 尚无服务观测',task_text(state))
    def test_pause_persistent_without_resume(self):
        task=self.submit('review_task')['task_id'];self.service.pause_at_boundary(task)
        self.assertEqual(TaskService(self.service.directory).task_status(task)['status'],'paused')
        self.assertFalse(self.service.reconcile(task)['resumed'])

if __name__=='__main__':unittest.main()
