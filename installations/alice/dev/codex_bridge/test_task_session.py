"""Cross-process 06 session -> ORIGINAL 01 T1 APIs, injected device only."""
from copy import deepcopy
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from task_service import TaskService
from task_session import SessionClient
from task_model_host import ProcessOwner
from legacy import ROOT,digest
from turn_plan import load_plan
from t1_admission import check_budget

BASE=Path(__file__).parent
COPY=ROOT/'dev/fgo_automata/plans/alice-max-t1-independent-test-20261029.json'
BUDGET=dict(max_inputs=100,close=1,launch=1,entries=0,retreats=0,support_refreshes=0,ap=0,refills=0,quartz=0,command_spells=0,timeout_ms=600000)
EVIDENCE_DIRECTORY=None


class SessionTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name)/'tasks';self.processes=[];self.logs=[];self.jobs=[]
        self.addCleanup(self.cleanup)

    def cleanup(self):
        for proc in self.processes:
            if proc.poll() is None:
                try:SessionClient(self.root).call('shutdown',timeout=1)
                except Exception:pass
                try:proc.wait(timeout=3)
                except subprocess.TimeoutExpired:proc.kill();proc.wait()
        for stream in self.logs:stream.close()
        for job in self.jobs:job.close()
        if EVIDENCE_DIRECTORY:
            out=Path(EVIDENCE_DIRECTORY)/self._testMethodName;out.mkdir(parents=True)
            mapping={}
            for index,path in enumerate(sorted(self.root.rglob('*'))):
                if path.is_file() and path.name!='endpoint.json':
                    target=f'{index:04d}'+path.suffix;shutil.copyfile(path,out/target);mapping[path.relative_to(self.root).as_posix()]=target
            (out/'archive-map.json').write_text(json.dumps(mapping,indent=2),encoding='utf-8')
        self.tmp.cleanup()

    def spawn(self,fixture=True,lease=5000):
        self.root.mkdir(parents=True,exist_ok=True);log=(self.root/('process-'+str(len(self.processes))+'.txt')).open('wb');self.logs.append(log)
        script=BASE/'t1_session_fixture.py' if fixture else BASE/'session_cli.py'
        args=[sys.executable,str(script),'--root',str(self.root)]+(['--lease-ms',str(lease)] if fixture else ['serve'])
        job=ProcessOwner();self.jobs.append(job)
        proc=subprocess.Popen(args,stdout=log,stderr=log,env=dict(os.environ,PYTHONUTF8='1',PYTHONIOENCODING='utf-8'),
                              creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0)|(4 if os.name=='nt' else 0))
        job.attach(proc);job.resume(proc)
        self.processes.append(proc);return proc

    def start(self,lease=5000):
        proc=self.spawn(lease=lease)
        for _ in range(200):
            if proc.poll() is not None:
                self.fail('host exited: '+(self.root/'process-0.txt').read_text(encoding='utf-8',errors='replace'))
            try:
                client=SessionClient(self.root);health=client.call('health')
                if health.get('phase')=='active':self.client=client;self.task_id=health['task_id'];return client
            except (OSError,ValueError):pass
            time.sleep(.03)
        self.fail('host did not start')

    def call(self,method,args=None,request=None):
        result=self.client.call(method,args,request)
        self.assertEqual(result.get('status'),'returned',result);return result['result']

    def t1(self,method,**args):
        reply=self.call('t1_call',dict(task_id=self.task_id,method=method,arguments=args))
        self.assertEqual(reply.get('status'),'returned',reply);return reply['result']

    def action(self,purpose='next',scene='battle_attack_marker'):
        f=self.call('fixture_frame',dict(scene=scene));op=self.t1('request_native',request_id='native-'+f['frame_id'],frame=f,purpose=purpose)
        while op['status']!='returned':
            frame=self.call('fixture_frame',dict(operation_id=op['operation_id']))
            op=self.t1('native_step',frame=frame)
        post=self.call('fixture_effect',dict(operation_id=op['operation_id']))
        receipt=self.t1('check_effect',operation_id=op['operation_id'],frame=post)
        return op,receipt,post

    def gate(self):
        self.action('inspect_cards');self.action('back_from_cards','battle_cards')

    def test_original_copy_ten_actions_effects_and_T1_success_over_ipc(self):
        self.start()
        with self.client.keepalive():
            for i in range(10):
                self.gate();op,receipt,post=self.action();self.assertEqual(receipt['cursor'],i+1)
                repeated=self.t1('check_effect',operation_id=op['operation_id'],frame=post);self.assertEqual(repeated,receipt)
            self.gate()
            contract=self.call('fixture_recovery_contract');self.t1('authorize_t1_recovery',authorization=contract['authorization'])
            frame=self.call('fixture_frame');op=self.t1('request_native',request_id='probe-intent',frame=frame)
            checkpoint=self.call('fixture_checkpoint',dict(operation_id=op['operation_id']))
            self.t1('arm_t1_recovery',operation_id=op['operation_id'],frame=checkpoint,policy=contract['policy'])
            self.assertEqual(self.t1('probe_t1_recovery',frame=checkpoint)['status'],'app_closed_observed')
            self.t1('launch_t1_recovery');recovered=self.call('fixture_recovered')
            restored=self.t1('commit_t1_recovery',operation_id=recovered['operation_id'],frame=recovered)
            self.assertEqual(restored['status'],'restore_effect_committed');self.assertEqual(restored['retry']['restart_count'],1)
            self.assertEqual(restored['retry']['attempt_count'],0);self.assertEqual(len(restored['used_actions']),10)
            self.assertEqual(self.t1('commit_t1_recovery',operation_id=recovered['operation_id'],frame=recovered),restored)
            self.gate();op,receipt,_=self.action();self.assertEqual(receipt['phase'],'succeeded')
            state=self.call('state',dict(task_id=self.task_id))
            self.assertEqual(state['status'],'completed');self.assertEqual(state['progress']['cursor'],10)
            self.assertEqual(state['binding']['plan_sha256'],digest(load_plan(COPY)))
            counters=self.call('fixture_counters');self.assertTrue(counters['lease_held'])
            self.assertNotEqual(self.client.call('health')['pid'],os.getpid())
            self.assertEqual(self.client.call('health')['pid'],self.client.endpoint['pid'])

    def test_actual_01_start_trial_inert_and_no_fake_fallback(self):
        service=TaskService(self.root);p=load_plan(COPY);scope=dict(first_turn=1,last_turn=1,plan_sha256=digest(p))
        pre=service.preflight(COPY,scope);self.assertTrue(pre['capabilities']['scoped_trial_adapter_available'])
        trial=service.start_t1_trial(COPY,scope,pre['binding'],'trial',BUDGET)
        self.assertTrue(trial['task_created']);self.assertEqual(trial['mode'],'trial')
        self.assertEqual(trial['progress']['mode'],'supervised_trial');self.assertFalse(trial['owner_handle_local'])
        self.assertEqual(service.start_t1_trial(COPY,scope,pre['binding'],'trial',BUDGET)['task_id'],trial['task_id'])
        prod=service.start_task(COPY,scope,pre['binding'],'prod');self.assertFalse(prod['task_created']);self.assertFalse(prod['execution_session_created'])

    def test_trial_budget_and_revision_are_frozen(self):
        service=TaskService(self.root);p=load_plan(COPY);scope=dict(first_turn=1,last_turn=1,plan_sha256=digest(p));pre=service.preflight(COPY,scope)
        t=service.start_t1_trial(COPY,scope,pre['binding'],'fixed',BUDGET)
        changed=dict(BUDGET,max_inputs=99)
        with self.assertRaisesRegex(ValueError,'idempotency_conflict'):service.start_t1_trial(COPY,scope,pre['binding'],'fixed',changed)
        with self.assertRaises(ValueError):check_budget(dict(BUDGET,close=None))
        saved=self.root/'edited.json';p['revision']+=1;saved.write_text(json.dumps(p),encoding='utf-8')
        with self.assertRaises(ValueError):service.start_t1_trial(saved,scope,pre['binding'],'edited',BUDGET)
        self.assertEqual(service.task_status(t['task_id'])['binding'],pre['binding'])

    def test_two_processes_cannot_host_second_owner(self):
        self.start();identity=self.call('fixture_counters');second=self.spawn();second.wait(timeout=5)
        self.assertNotEqual(second.returncode,0)
        self.assertEqual(self.call('fixture_counters')['device_session_id'],identity['device_session_id'])
        self.assertEqual(self.client.call('health')['pid'],self.client.endpoint['pid'])

    def test_disconnect_pauses_and_never_releases_for_replay(self):
        self.start(lease=300);time.sleep(.5)
        health=self.client.call('health');self.assertEqual(health['phase'],'reconciliation_required')
        before=self.call('state',dict(task_id=self.task_id))['progress']['cursor']
        result=self.client.call('t1_call',dict(task_id=self.task_id,method='request_native',arguments={}))
        self.assertEqual(result['status'],'blocked');self.assertEqual(self.call('state',dict(task_id=self.task_id))['progress']['cursor'],before)

    def test_crash_restart_never_recreates_python_handle_or_reissues_input(self):
        self.start();self.gate();f=self.call('fixture_frame');op=self.t1('request_native',request_id='pending',frame=f)
        self.jobs[0].terminate(self.processes[0]);self.spawn()
        for _ in range(100):
            time.sleep(.03)
            try:
                client=SessionClient(self.root);health=client.call('health')
                if health.get('phase')=='reconciliation_required':break
            except Exception:pass
        self.assertFalse(health['owner_attached']);state=client.call('state',dict(task_id=self.task_id))['result']
        self.assertEqual(state['progress']['pending_operation']['operation_id'],op['operation_id'])
        self.assertTrue(state['requires_reconciliation']);self.assertEqual(state['progress']['cursor'],0)

    def test_outer_request_duplicate_and_conflict_do_not_repeat_01(self):
        self.start();args=dict(task_id=self.task_id,method='trial_status',arguments={})
        a=self.client.call('t1_call',args,'once');b=self.client.call('t1_call',args,'once');self.assertEqual(a,b)
        bad=self.client.call('t1_call',dict(args,method='request_native'),'once');self.assertEqual(bad['status'],'blocked')
        self.assertEqual(self.client.call('health')['phase'],'reconciliation_required')

    def test_quota_interrupt_invalid_reply_and_STOP_bypass_model(self):
        self.start();self.call('checkpoint',dict(task_id=self.task_id))
        result=self.call('model_fixture',dict(behavior='quota',timeout=3))
        self.assertEqual(result['status'],'failed');self.assertIn('usage_limit',result['error'])
        state=self.call('state',dict(task_id=self.task_id));self.assertTrue(state['pause_requested'])
        self.assertEqual(state['progress']['cursor'],0);self.assertEqual(self.client.call('stop')['status'],'stop_latched')

    def test_no_shell_coordinates_or_model_SL_tools(self):
        self.start()
        result=self.client.call('t1_call',dict(task_id=self.task_id,method='feed_t1_recovery',arguments={}))
        self.assertEqual(result['status'],'blocked');self.assertEqual(result['error'],'t1_method_not_exposed')

    def test_lost_reply_never_reissues_native_intent(self):
        self.start();self.gate()
        reply=self.client.call('fixture_lost_intent',request_id='lost',timeout=.05)
        self.assertEqual(reply['status'],'uncertain')
        for _ in range(40):
            a=self.client.call('fixture_lost_intent',request_id='lost')
            if a['status']!='uncertain':break
            time.sleep(.05)
        b=self.client.call('fixture_lost_intent',request_id='lost')
        self.assertEqual(a,b);self.assertEqual(a['status'],'returned',a)
        state=self.call('state',dict(task_id=self.task_id));self.assertEqual(state['progress']['pending_operation']['operation_id'],a['result']['operation_id'])
        self.assertFalse(self.call('reconcile',dict(task_id=self.task_id))['resumed'])

    def test_model_invalid_output_pauses_before_any_input(self):
        self.start();self.call('checkpoint',dict(task_id=self.task_id))
        r=self.call('model_fixture',dict(behavior='invalid',timeout=3));self.assertEqual(r['status'],'failed')
        self.assertEqual(self.call('state',dict(task_id=self.task_id))['progress']['cursor'],0)

    def test_model_timeout_pauses_without_new_actions(self):
        self.start();self.call('checkpoint',dict(task_id=self.task_id))
        r=self.call('model_fixture',dict(behavior='timeout',timeout=.3));self.assertEqual(r['status'],'failed')
        self.assertIn('deadline',r['error']);self.assertTrue(self.call('state',dict(task_id=self.task_id))['requires_reconciliation'])

    def test_STOP_interrupts_inflight_model_without_actor_lock(self):
        self.start();self.call('checkpoint',dict(task_id=self.task_id))
        with ThreadPoolExecutor(1) as pool:
            future=pool.submit(self.client.call,'model_fixture',dict(behavior='timeout',timeout=3))
            time.sleep(.3);start=time.monotonic();stop=self.client.call('stop');elapsed=time.monotonic()-start
            self.assertEqual(stop['status'],'stop_latched');self.assertLess(elapsed,1)
            # read_clock may still be in its bounded OS boot query; STOP has
            # already returned and no model may be launched after that latch.
            result=future.result(timeout=10)
            if result['status']=='uncertain':
                state=self.call('state',dict(task_id=self.task_id));self.assertTrue(state['stop_latched'])
            else:self.assertEqual(result['result']['status'],'failed')

    def test_trial_cannot_escalate_frozen_budget(self):
        self.start();a=deepcopy(self.t1('trial_status')['authorization'])
        self.t1('authorize_trial',authorization=a)
        a['max_inputs']=101
        response=self.client.call('t1_call',dict(task_id=self.task_id,method='authorize_trial',arguments=dict(authorization=a)))
        self.assertEqual(response['status'],'blocked');self.assertIn('frozen',response['error'])

    def test_real_MCP_SDK_uses_same_host_and_immediate_STOP(self):
        self.start();out=self.root/'protocol';out.mkdir()
        with self.client.keepalive():
            proc=subprocess.run([str(BASE/'.venv/Scripts/python.exe'),str(BASE/'stage06_protocol.py'),
                '--root',str(self.root),'--task-id',self.task_id,'--output',str(out),'--session-host'],
                capture_output=True,timeout=25)
        self.assertEqual(proc.returncode,0,proc.stderr.decode('utf-8',errors='replace'))
        result=json.loads((out/'protocol-result.json').read_text(encoding='utf-8'));self.assertTrue(result['protocol_passed'])
        transcript=json.loads((out/'protocol-transcript.json').read_text(encoding='utf-8'))
        self.assertTrue(transcript[1]['result']['owner_handle_local'])
        self.assertEqual(self.client.call('health')['phase'],'stopped')

    def test_native_T1_receipt_reaches_stable_model_checkpoint_without_input(self):
        self.start();self.gate();op,receipt,_=self.action()
        cp=self.call('checkpoint',dict(task_id=self.task_id))
        self.assertTrue(cp['feedback']['native_v2_receipt']['receipt']['effect_confirmed'])
        self.assertIn('clock',cp['feedback']['native_v2_observation'])
        before=self.call('fixture_counters')['commands']
        model=self.call('model_fixture',dict(behavior='complete',timeout=5))
        self.assertEqual(model['status'],'completed');self.assertFalse(model['actual_model_call'])
        self.assertEqual(self.call('fixture_counters')['commands'],before)
        self.assertEqual(self.call('state',dict(task_id=self.task_id))['progress']['cursor'],1)


if __name__=='__main__':unittest.main(verbosity=2)
