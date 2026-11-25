"""Managed service boundary tests. All input providers and actions are synthetic."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

from task_service import TaskService,independent_stop
from task_model_host import run_checkpoint
from legacy import ROOT,digest,PLAN
from test_execution_plan import sample_plan,scope_for,GeneralHarness
from test_execution_native import Clock,Raw
from execution_native import NativeStepRunner,OwnedBBCTransport


class Tasks(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name)
        self.saved=self.root/'saved.json';self.plan=sample_plan();self.saved.write_text(json.dumps(self.plan),encoding='utf-8')
        self.clock=Clock();self.s=TaskService(self.root/'service',clock=self.clock)
        self.scope=scope_for(self.plan);self.expected=self.s.preflight(self.saved,self.scope)['binding']

    def start(self,request='request1',mode='offline',device='offline:test'):
        return self.s.start_task(self.saved,self.scope,self.expected,request,device,mode=mode)

    def harness(self,task):
        h=GeneralHarness.__new__(GeneralHarness);h.plan=self.plan;h.clock=self.clock
        h.b=self.s._bridge(task['task_id']);h.raw=Raw(self.clock);h.cancel=threading.Event()
        h.runner=NativeStepRunner(h.b,OwnedBBCTransport(h.raw,lambda:True,h.cancel,[2560,1440],synthetic=True))
        h.b.ingest_fake_observation(h.observation());h.card_snapshot();return h

    def test_ui_saved_plan_production_preflight_has_actual_capabilities_and_no_fake_state(self):
        t=self.start(mode='production',device='mumu:instance0')
        self.assertEqual(t['status'],'blocked');self.assertFalse(t['task_created']);self.assertTrue(t['request_record_created'])
        self.assertFalse(t['execution_session_created']);self.assertIsNone(t['progress'])
        self.assertIn('native_v2_input_effect_not_accepted',[x['code'] for x in t['blockers']])
        self.assertNotIn('bridge_fixed_baseline_only',[x['code'] for x in t['blockers']])
        with sqlite3.connect(self.s.path(t['task_id'])/'bridge.sqlite3') as db:
            self.assertEqual(db.execute('SELECT count(*) FROM state').fetchone()[0],0)

    def test_same_request_and_same_saved_revision_across_paths_deduplicated(self):
        t=self.start();self.assertEqual(t['task_id'],self.start()['task_id'])
        other=self.root/'another-snapshot.json';other.write_bytes(self.saved.read_bytes())
        expected=dict(self.expected,saved_path=str(other))
        same=self.s.start_task(other,self.scope,expected,'new-click','offline:test',mode='offline')
        self.assertEqual(t['task_id'],same['task_id'])
        with self.s.registry.connect() as db:self.assertEqual(db.execute('SELECT count(*) FROM tasks').fetchone()[0],1)

    def test_conflicting_request_and_stale_file_rejected(self):
        self.start()
        with self.assertRaisesRegex(ValueError,'idempotency_conflict'):self.start(device='offline:other')
        self.plan['title']='edited';self.saved.write_text(json.dumps(self.plan),encoding='utf-8')
        out=self.s.start_task(self.saved,self.scope,self.expected,'changed','offline:other',mode='offline')
        self.assertFalse(out['request_record_created']);self.assertEqual(out['errors'][0]['code'],'saved_binding_changed')

    def test_edit_does_not_mutate_frozen_plan_or_run(self):
        t=self.start();h=self.harness(t);original=h.state()['plan_sha256']
        self.saved.write_text('{}',encoding='utf-8')
        self.assertEqual(h.b.get_state()['plan_sha256'],original)
        self.assertEqual(digest(json.loads(Path(t['frozen_path']).read_text(encoding='utf-8'))),original)

    def test_two_concurrent_start_requests_create_single_record(self):
        with ThreadPoolExecutor(2) as pool:rows=list(pool.map(lambda n:self.start('click'+str(n),mode='production'),[1,2]))
        self.assertEqual(rows[0]['task_id'],rows[1]['task_id'])

    def test_concurrent_offline_creation_initializes_only_once(self):
        with ThreadPoolExecutor(2) as pool:rows=list(pool.map(lambda n:self.start('click'+str(n)),[1,2]))
        self.assertEqual(rows[0]['task_id'],rows[1]['task_id'])
        state=self.s.task_status(rows[0]['task_id']);self.assertEqual(state['status'],'ready_offline')
        self.assertFalse(state['requires_reconciliation'])

    def test_initialization_crash_is_not_retried_by_duplicate_start(self):
        with patch('task_service.PlanBridge.initialize_plan',side_effect=RuntimeError('simulated_crash')):
            t=self.start()
        self.assertEqual(t['status'],'reconciliation_required')
        with patch('task_service.PlanBridge.initialize_plan') as initialize:
            self.assertEqual(self.start()['task_id'],t['task_id']);initialize.assert_not_called()

    def test_device_reserved_once_for_different_plans(self):
        a=self.start();self.plan['title']='another';self.saved.write_text(json.dumps(self.plan),encoding='utf-8')
        self.scope=scope_for(self.plan);self.expected=self.s.preflight(self.saved,self.scope)['binding']
        b=self.start('second');self.assertEqual(b['status'],'blocked');self.assertFalse(b['execution_session_created'])
        self.assertIn('device_task_busy',[x['code'] for x in b['blockers']])
        self.s.stop_task(a['task_id']);self.s.release_offline_reservation(a['task_id'])

    def test_offline_cannot_claim_real_device_or_production_authorization(self):
        with self.assertRaisesRegex(ValueError,'offline_device_namespace'):self.start(device='mumu:instance0')
        t=self.s.start_task(self.saved,self.scope,self.expected,'claimed','mumu:instance0',authorization={'verified':True},mode='production')
        self.assertFalse(t['task_created']);self.assertEqual(t['preflight']['authorization_review']['status'],'unverified')

    def test_pause_waits_for_actual_effect_then_boundary(self):
        t=self.start();h=self.harness(t);op=h.dispatch()
        state=self.s.pause_at_boundary(t['task_id']);self.assertTrue(state['progress']['pause_requested'])
        self.assertFalse(state['progress']['pause_acknowledged'])
        h.runner.confirm_effect(op['operation_id'],h.effect(op))
        state=self.s.task_status(t['task_id']);self.assertEqual(state['status'],'paused')
        self.assertEqual(state['progress']['cursor'],1);self.assertEqual(len(h.raw.calls),2)

    def test_independent_stop_ignores_locked_registry_and_task_sqlite(self):
        t=self.start();b=self.s._bridge(t['task_id'])
        with self.s.registry.transaction(),b.store.transaction():
            proc=subprocess.run([sys.executable,str(ROOT/'dev/codex_bridge/task_stop.py'),'--root',str(self.s.directory),
                '--task-id',t['task_id']],capture_output=True,timeout=5)
            self.assertEqual(proc.returncode,0,proc.stderr);self.assertTrue(b.store.stop_file.exists())
        self.assertEqual(self.s.task_status(t['task_id'])['status'],'stopped')

    def test_pending_reconcile_does_not_resend_or_clear_progress(self):
        t=self.start();h=self.harness(t);op=h.dispatch();before=len(h.raw.calls)
        result=self.s.reconcile(t['task_id']);self.assertFalse(result['resumed'])
        self.assertIn('operation_effect_reconciliation_required',result['blockers'])
        self.assertEqual(len(h.raw.calls),before);self.assertEqual(h.state()['cursor'],0)
        h.runner.confirm_effect(op['operation_id'],h.effect(op));self.assertEqual(self.s.task_status(t['task_id'])['progress']['cursor'],1)

    def test_events_cursor_persists_across_service_processes(self):
        t=self.start();first=self.s.events(t['task_id']);self.s.pause_at_boundary(t['task_id'])
        second=TaskService(self.s.directory).events(t['task_id'],first['next_cursor'])
        self.assertTrue(second['events']);self.assertTrue(all(x['seq']>first['next_cursor'] for x in second['events']))

    def test_checkpoint_waits_and_cannot_change_skill_or_bypass_state(self):
        t=self.start();h=self.harness(t);cp=self.s.open_checkpoint(t['task_id'])
        with self.assertRaisesRegex(ValueError,'checkpoint_pending'):self.s.queue_local_next(t['task_id'])
        d=dict(checkpoint_id=cp['checkpoint_id'],choice='continue_local')
        with self.assertRaises(ValueError):self.s.apply_checkpoint_decision(t['task_id'],dict(d,skill=3),'synthetic_process')
        h.b.ingest_fake_observation(h.observation())
        with self.assertRaisesRegex(ValueError,'state_changed'):self.s.apply_checkpoint_decision(t['task_id'],d,'synthetic_process')
        self.assertEqual(h.raw.calls,[])

    def test_checkpoint_feedback_comes_from_confirmed_effect_journal(self):
        t=self.start();h=self.harness(t);op=h.dispatch();effect=h.effect(op)
        h.runner.confirm_effect(op['operation_id'],effect)
        cp=self.s.open_checkpoint(t['task_id'],'after_confirmed_skill')
        self.assertEqual(cp['feedback']['operation_id'],op['operation_id'])
        self.assertEqual(cp['feedback']['operation_status'],'effect_confirmed')
        self.assertEqual(cp['feedback']['effect'],effect);self.assertEqual(cp['feedback']['cursor'],1)
        self.assertEqual(cp['feedback']['evidence_kind'],'synthetic_test_double')
        self.assertFalse(cp['feedback']['live_observation'])

    def test_model_continue_cannot_extend_old_frame_ticket(self):
        t=self.start();h=self.harness(t);cp=self.s.open_checkpoint(t['task_id'])
        self.s.apply_checkpoint_decision(t['task_id'],dict(checkpoint_id=cp['checkpoint_id'],choice='continue_local'),'synthetic_process')
        self.clock.value+=6  # Existing 01 test clock ticks are 10 ms; exceed the 5 s frame TTL.
        with self.assertRaises(ValueError):self.s.queue_local_next(t['task_id'])
        self.assertEqual(h.raw.calls,[])

    def test_successful_model_substitute_only_allows_fresh_local_queue_once(self):
        t=self.start();h=self.harness(t);self.s.open_checkpoint(t['task_id'])
        result=run_checkpoint(self.s,t['task_id'],'synthetic_process',timeout=5)
        self.assertEqual(result['status'],'completed',result);self.assertFalse(result['actual_model_call'])
        op=self.s.queue_local_next(t['task_id']);self.assertEqual(op['status'],'intent');self.assertEqual(h.raw.calls,[])
        with self.assertRaises(ValueError):self.s.queue_local_next(t['task_id'])
        with self.assertRaises(ValueError):run_checkpoint(self.s,t['task_id'],'synthetic_process')

    def test_model_timeout_crash_invalid_and_lost_host_never_dispatch(self):
        for behavior in ('timeout','crash','invalid'):
            with self.subTest(behavior=behavior):
                t=self.start('case-'+behavior,device='offline:'+behavior);h=self.harness(t);self.s.open_checkpoint(t['task_id'])
                r=run_checkpoint(self.s,t['task_id'],'synthetic_process',timeout=.3 if behavior=='timeout' else 5,synthetic_behavior=behavior)
                self.assertEqual(r['status'],'failed');self.assertEqual(h.raw.calls,[])
                self.assertTrue(self.s.task_status(t['task_id'])['requires_reconciliation'])
                with self.assertRaises(ValueError):self.s.queue_local_next(t['task_id'])
                with self.assertRaises(ValueError):run_checkpoint(self.s,t['task_id'],'synthetic_process')

    def test_model_call_requires_specific_grant_and_no_implicit_chat_lifetime(self):
        t=self.start();self.harness(t);self.s.open_checkpoint(t['task_id'])
        with patch('task_model_host.subprocess.Popen') as spawn:
            with self.assertRaisesRegex(ValueError,'grant_required'):run_checkpoint(self.s,t['task_id'],'codex')
            spawn.assert_not_called()
        with self.s.registry.transaction() as db:
            row=self.s._row(db,t['task_id']);row['model_invocation']=dict(invocation_id='old',checkpoint_id=row['checkpoint']['checkpoint_id'],status='running',deadline_at=self.clock()-1)
            self.s._save(db,row)
        state=self.s.task_status(t['task_id']);self.assertTrue(state['requires_reconciliation']);self.assertEqual(state['model_invocation']['status'],'expired')

    def test_stop_while_model_process_waits(self):
        t=self.start();h=self.harness(t);self.s.open_checkpoint(t['task_id'])
        with ThreadPoolExecutor(1) as pool:
            future=pool.submit(run_checkpoint,self.s,t['task_id'],'synthetic_process',None,5,'timeout')
            for _ in range(100):
                with self.s.registry.connect() as db:row=self.s._row(db,t['task_id'])
                if (row.get('model_invocation') or {}).get('process_started'):break
                time.sleep(.02)
            self.s.stop_task(t['task_id']);r=future.result(timeout=5)
        self.assertEqual(r['status'],'failed');self.assertEqual(h.raw.calls,[]);self.assertEqual(self.s.task_status(t['task_id'])['status'],'stopped')

    def test_tampered_snapshot_and_unknown_task_fail_closed(self):
        t=self.start();Path(t['frozen_path']).write_text('{}')
        self.assertTrue(self.s.task_status(t['task_id'])['requires_reconciliation'])
        with self.assertRaises(ValueError):self.s.queue_local_next(t['task_id'])
        with self.assertRaises(ValueError):self.s.task_status('../other')

    @unittest.skipUnless(os.name=='nt','Windows job-object lifecycle')
    def test_supervisor_hard_exit_reclaims_owned_model_child(self):
        import ctypes
        from ctypes import wintypes
        t=self.start();self.harness(t);self.s.open_checkpoint(t['task_id'])
        code="from task_service import TaskService; from task_model_host import run_checkpoint; import sys; run_checkpoint(TaskService(sys.argv[1]),sys.argv[2],'synthetic_process',timeout=30,synthetic_behavior='timeout')"
        proc=subprocess.Popen([sys.executable,'-c',code,str(self.s.directory),t['task_id']],cwd=str(ROOT/'dev/codex_bridge'),
                              stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,creationflags=subprocess.CREATE_NO_WINDOW)
        child=None;handle=None
        kernel=ctypes.WinDLL('kernel32',use_last_error=True)
        kernel.OpenProcess.argtypes=[wintypes.DWORD,wintypes.BOOL,wintypes.DWORD];kernel.OpenProcess.restype=wintypes.HANDLE
        kernel.WaitForSingleObject.argtypes=[wintypes.HANDLE,wintypes.DWORD];kernel.CloseHandle.argtypes=[wintypes.HANDLE]
        try:
            for _ in range(350):
                with self.s.registry.connect() as db:inv=self.s._row(db,t['task_id']).get('model_invocation') or {}
                if inv.get('process_started'):child=inv['pid'];break
                time.sleep(.03)
            self.assertIsNotNone(child,inv)
            handle=kernel.OpenProcess(0x100000,False,child);self.assertTrue(handle)
            proc.kill();proc.wait(timeout=5)
            self.assertEqual(kernel.WaitForSingleObject(handle,3000),0)
            with self.assertRaises(ValueError):self.s.queue_local_next(t['task_id'])
            self.assertFalse(self.s.reconcile(t['task_id'])['resumed'])
        finally:
            if proc.poll() is None:proc.kill();proc.wait()
            if handle:kernel.CloseHandle(handle)


if __name__=='__main__':unittest.main(verbosity=2)
