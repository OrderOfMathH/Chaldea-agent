"""Deployment chain tests. Original 01 owner uses an injected byte runner only."""
from copy import deepcopy
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch,Mock
from task_service import TaskService
from task_bootstrap import diagnostics,scope_template,validate_scope,request_owner,write,check_owner_scope
from task_session import SessionHost,SessionClient
from t1_admission import check_budget
from legacy import ROOT,digest
from turn_plan import load_plan
from test_device_session import DeviceTests
import task_owner_host as owner

COPY=ROOT/'dev/fgo_automata/plans/alice-max-t1-independent-test-20261029.json'
BUDGET=dict(max_inputs=100,close=1,launch=1,entries=0,retreats=0,support_refreshes=0,ap=0,refills=0,quartz=0,command_spells=0,timeout_ms=600000)
ARCHIVE=None


class BootstrapTests(unittest.TestCase):
    def setUp(self):
        self.c=DeviceTests();self.c.setUp();self.root=self.c.root/'tasks';self.service=TaskService(self.root)
        self.addCleanup(self.cleanup);self.clock_patch=patch('task_bootstrap.read_clock',side_effect=self.c.now);self.clock_patch.start()
        self.plan=load_plan(COPY);self.scope=dict(first_turn=1,last_turn=1,plan_sha256=digest(self.plan))
        self.binding=self.service.executor.preflight(COPY,self.scope)['binding'];self.s=None

    def cleanup(self):
        self.clock_patch.stop()
        if self.s:self.s.disconnect()
        if ARCHIVE:
            out=Path(ARCHIVE)/self._testMethodName;out.mkdir(parents=True);mapping={}
            for i,p in enumerate(sorted(self.c.root.rglob('*'))):
                if p.is_file() and p.name!='endpoint.json':
                    target=str(i).zfill(4)+p.suffix;shutil.copyfile(p,out/target);mapping[p.relative_to(self.c.root).as_posix()]=target
            write(out/'archive-map.json',mapping)
        self.c.doCleanups()

    def trial(self,generation=0,previous=None,request=None,budget=None):
        return self.service.start_t1_trial(COPY,self.scope,self.binding,request or 'generation-'+str(generation),budget or BUDGET,
            run_generation=generation,previous_task_id=previous)

    def grant(self,t,event=None,frames=0):
        scope=scope_template(self.service,t['task_id']);scope.update(operator='offline-test',user_authorization_ref='synthetic-not-real-permission',
            device_config=dict(self.c.config),runtime_event=event,max_frames=frames)
        scope['expires']=dict(scope['issued'],now_ms=scope['issued']['now_ms']+50000)
        path=self.root/'scope.json';write(path,scope);return path,scope

    def request(self,t,event=None,frames=0):
        path,scope=self.grant(t,event,frames);req=self.root/'request.json'
        write(req,dict(root=str(self.root),task_id=t['task_id'],scope_file=str(path)));return req,scope

    def factory(self):
        self.s=self.c.session();self.s.connect();return self.s

    def event(self,t):
        s=self.service._bridge(t['task_id']).get_state()
        return dict(event_id='test-declared-event',kind='navigation',action_refs=[self.plan['turns'][0]['regular_actions'][0]['action_id']],
            turn_id=s['turn_id'],layout_id='alice-t1-jp-16x9-v1',scene='support_list',entities={'test':'fixture-entity'},
            identity_generation=s['party_generation'],party_generation=s['party_generation'],card_generation=s['card_generation'],collector_generation=0)

    def test_explicit_host_vm_binding_scope_no_fallback(self):
        import jsonschema
        from task_schemas import OWNER_SCOPE,ENTRY_EFFECT_REQUEST
        task=self.trial();_,scope=self.grant(task)
        scope['device_config']['binding_query']='bundled_host_vm_v1'
        validate_scope(self.service,task['task_id'],scope)
        jsonschema.validate(scope,OWNER_SCOPE)
        request=dict(parent_task_id=task['task_id'],request_id='offline-transition',action_id='offline-action',
            expected_pending_sha256='0'*64,operator='offline',authorization_ref='synthetic-only',review_kind='notice_transition')
        jsonschema.validate(request,ENTRY_EFFECT_REQUEST)
        scope['device_config']['binding_query']='auto'
        with self.assertRaisesRegex(ValueError,'binding_query_invalid'):validate_scope(self.service,task['task_id'],scope)
        with self.assertRaises(jsonschema.ValidationError):jsonschema.validate(scope,OWNER_SCOPE)

    def test_empty_and_control_only_never_executing(self):
        d=diagnostics(self.root);self.assertEqual(d['state'],'no_task');self.assertFalse(d['executing'])
        h=SessionHost(self.service).start();thread=threading.Thread(target=h.serve);thread.start()
        try:
            d=diagnostics(self.root);self.assertEqual(d['state'],'control_only');self.assertFalse(d['device_connected'])
        finally:SessionClient(self.root).call('shutdown');thread.join(3)

    def test_original_UI_start_without_scope_only_inert_trial(self):
        from editor_gateway import review
        with patch('task_bootstrap.subprocess.Popen') as spawn:
            r=review(COPY,1,1,self.root/'ui-request',intent='trial',task_root=self.root,budget=BUDGET)
        spawn.assert_not_called();self.assertTrue(r['task_created']);self.assertEqual(r['deployment']['state'],'waiting_scope')

    def test_original_UI_start_calls_original_launcher_with_exact_root(self):
        from editor_gateway import review
        t=self.trial();path,_=self.grant(t)
        with patch('task_bootstrap.subprocess.Popen',return_value=Mock(pid=123)) as spawn:
            r=review(COPY,1,1,self.root/'ui-request',intent='trial',task_root=self.root,budget=BUDGET,launch_scope=path)
        args=spawn.call_args.args[0];self.assertIn('--task-session',args);self.assertTrue(args[1].endswith('launcher.py'))
        req=json.loads(Path(args[-1]).read_text(encoding='utf-8'));self.assertEqual(req['root'],str(self.root));self.assertEqual(req['task_id'],t['task_id'])
        self.assertNotEqual(Path(req['scope_file']),path);self.assertEqual(Path(req['scope_file']).read_bytes(),path.read_bytes())
        self.assertTrue(r['task']['owner_launch']['process_started'])

    def test_launch_request_is_durable_and_not_spawned_twice(self):
        t=self.trial();path,_=self.grant(t)
        with patch('task_bootstrap.subprocess.Popen',return_value=Mock(pid=1)) as spawn:
            request_owner(self.service,t['task_id'],path);r=request_owner(self.service,t['task_id'],path)
        self.assertEqual(spawn.call_count,1);self.assertFalse(r['process_started'])

    def test_current_scope_rejects_confirmed_flag_old_clock_and_wrong_plan(self):
        t=self.trial();_,scope=self.grant(t)
        for mutate in (lambda x:x.update(confirmed=True),lambda x:x['issued'].update(domain_id='old'),
                       lambda x:x['binding'].update(plan_sha256='0'*64)):
            bad=deepcopy(scope);mutate(bad)
            with self.assertRaises(ValueError):validate_scope(self.service,t['task_id'],bad)

    def test_expired_scope_does_not_open_original_device(self):
        t=self.trial();req,scope=self.request(t);scope['expires']['now_ms']=0;write(self.root/'scope.json',scope)
        with patch('launcher.open_device_session') as factory:
            with self.assertRaises(ValueError):owner.run(req)
        factory.assert_not_called()

    def test_startup_check_is_read_only_and_reports_expiry(self):
        t=self.trial();path,scope=self.grant(t)
        with patch('launcher.open_device_session') as factory,patch('task_bootstrap.subprocess.Popen') as spawn:
            self.assertEqual(check_owner_scope(self.service,t['task_id'],path)['status'],'ready_to_request_original_owner')
            scope['expires']['now_ms']=0;write(path,scope)
            self.assertIn('expired',check_owner_scope(self.service,t['task_id'],path)['reason'])
        factory.assert_not_called();spawn.assert_not_called()

    def test_tampered_frozen_plan_blocks_before_connection(self):
        t=self.trial();req,_=self.request(t);(self.service.path(t['task_id'])/'frozen-plan.json').write_text('{}')
        with patch('launcher.open_device_session') as factory:
            with self.assertRaisesRegex(ValueError,'frozen_plan'):owner.run(req)
        factory.assert_not_called()

    def test_actual_launcher_workflow_keeps_one_original_owner_and_releases(self):
        t=self.trial();req,_=self.request(t)
        with patch('launcher.open_device_session',side_effect=lambda *a,**k:self.factory()) as factory:
            r=owner.run(req)
        self.assertEqual(factory.call_count,1);self.assertTrue(r['owner_released']);self.assertFalse(self.s.lease.held())
        state=self.service._bridge(t['task_id']).get_state();self.assertEqual(state['cursor'],0)
        self.assertIsNotNone(state['owned_runtime']);self.assertEqual(self.s.runtime_holder.task_binding['session_id'],state['session_id'])
        self.assertFalse(any('screencap' in call or 'tap' in call or 'swipe' in call for call in self.c.fake.calls))
        status=self.service.task_status(t['task_id']);self.assertIn('runtime_event_unbound',status['startup']['reason'])
        self.assertTrue((self.service.path(t['task_id'])/'STOP').exists())

    def test_real_IPC_health_binding_and_independent_STOP(self):
        t=self.trial();req,_=self.request(t,self.event(t),1);entered=threading.Event();release=threading.Event();errors=[]
        def observed(*args):entered.set();release.wait(4);return dict(test_only=True)
        def run():
            try:owner.run(req,session_factory=self.factory,reader_factory=lambda:None)
            except Exception as exc:errors.append(str(exc))
        with patch.object(owner,'observe_once',side_effect=observed):
            thread=threading.Thread(target=run);thread.start();self.assertTrue(entered.wait(3))
            client=SessionClient(self.root);health=client.call('health');self.assertTrue(health['lease_held']);self.assertTrue(health['device_connected'])
            self.assertEqual(health['owner_identity'],self.s.runtime_holder.task_binding)
            selected=diagnostics(self.root);self.assertEqual(selected['task_id'],t['task_id']);self.assertTrue(selected['owner_bound'])
            start=time.monotonic();self.assertEqual(client.call('stop')['status'],'stop_latched');self.assertLess(time.monotonic()-start,1)
            self.assertTrue(self.s.cancel.is_set());release.set();thread.join(5)
        self.assertFalse(errors,errors);self.assertFalse(self.s.lease.held())

    def test_new_launch_scope_cannot_authorize_input_or_second_collector(self):
        t=self.trial();req,_=self.request(t,self.event(t),1);entered=threading.Event();release=threading.Event()
        def observed(*args):entered.set();release.wait(4);return {}
        with patch.object(owner,'observe_once',side_effect=observed):
            thread=threading.Thread(target=lambda:owner.run(req,session_factory=self.factory,reader_factory=lambda:None));thread.start()
            self.assertTrue(entered.wait(3));client=SessionClient(self.root)
            for method in ('capture','declare_entry'):
                r=client.call('t1_call',dict(task_id=t['task_id'],method=method,arguments={}))
                self.assertEqual(r['status'],'blocked');self.assertIn('scope_disallows',r['error'])
            release.set();thread.join(5)

    def test_current_03_entry_generation_and_no_candidate_promotion(self):
        runtime=Mock();runtime.entry_session=None;runtime.task_binding=dict(session_id='s',quest_attempt_id='a')
        runtime.capture.return_value={'frame_id':'current'};runtime._state.return_value=dict(pending_operation=None)
        runtime.verified_native_frame.side_effect=ValueError('trusted_current_v2_fields_unavailable')
        with self.assertRaisesRegex(ValueError,'trusted_current'):owner.observe_once(runtime,object())
        self.assertIsNone(runtime.recognize_t1.call_args.kwargs['list_generation'])
        runtime.feed_t1_recovery.assert_not_called();runtime.begin_entry.assert_not_called()

    def test_current_entry_generation_passed_without_diagnostic_id(self):
        runtime=Mock();runtime.task_binding=dict(session_id='s',quest_attempt_id='a')
        runtime.entry_session.state=dict(context=dict(run_id='s',quest_attempt_id='a'),vision_list_generation='entry:real')
        runtime.capture.return_value={'frame_id':'current'};runtime._state.return_value=dict(pending_operation=None)
        runtime.verified_native_frame.side_effect=ValueError('trusted_fields_missing')
        with self.assertRaises(ValueError):owner.observe_once(runtime,object())
        self.assertEqual(runtime.recognize_t1.call_args.kwargs['list_generation'],'entry:real')

    def test_stale_capture_stops_before_recognition(self):
        runtime=Mock();runtime.capture.return_value={'frame_id':'old'};runtime.validate_frame.side_effect=ValueError('stale_owned_frame')
        with self.assertRaisesRegex(ValueError,'stale'):owner.observe_once(runtime,object())
        runtime.recognize_t1.assert_not_called()

    def test_new_generation_keeps_old_STOP_and_spent_budget(self):
        old=self.trial();self.service.stop_task(old['task_id'])
        store=self.service._bridge(old['task_id']).store
        with store.transaction() as db:
            for i in range(3):store.event(db,'trial_leaf_reserved',request_id='synthetic-'+str(i),receipt=dict(role='skill'),costs={})
        new=self.trial(1,old['task_id']);self.assertNotEqual(new['task_id'],old['task_id'])
        self.assertTrue(store.stop_file.exists());self.assertEqual(new['frozen_budget'],old['frozen_budget'])
        self.assertEqual(new['shared_budget']['used']['max_inputs'],3);self.assertEqual(new['shared_budget']['remaining']['max_inputs'],97)
        again=self.trial(1,old['task_id'],request='new-id');self.assertEqual(again['task_id'],new['task_id'])

    def test_new_generation_cannot_hide_pending_or_change_budget(self):
        old=self.trial();self.service.stop_task(old['task_id'])
        with self.assertRaisesRegex(ValueError,'bypass|keep_frozen'):self.trial(1,old['task_id'],budget=dict(BUDGET,max_inputs=99))
        b=self.service._bridge(old['task_id'])
        with b.store.transaction() as db:
            state=b.store.state(db);state['pending_operation']='uncertain';b.store.save(db,state)
        with self.assertRaisesRegex(ValueError,'unreconciled'):self.trial(1,old['task_id'])

    def test_stopped_generation_cannot_reconnect_or_clear_lock(self):
        t=self.trial();req,_=self.request(t);self.service.stop_task(t['task_id'])
        with patch('launcher.open_device_session') as factory:
            with self.assertRaisesRegex(ValueError,'new_run_generation'):owner.run(req)
        factory.assert_not_called()

    def test_closed_owner_allows_explicit_next_generation_only(self):
        old=self.trial();req,_=self.request(old);owner.run(req,session_factory=self.factory)
        new=self.trial(1,old['task_id']);req,_=self.request(new);owner.run(req,session_factory=self.factory)
        self.assertEqual(self.service.task_status(new['task_id'])['run_generation'],1)
        self.assertTrue((self.service.path(old['task_id'])/'STOP').exists())

    def test_real_public_launcher_in_child_with_SDK_and_one_owner(self):
        t=self.trial();req,_=self.request(t,self.event(t),1);base=Path(__file__).parent
        from editor_gateway import review
        real_spawn=subprocess.Popen;children=[]
        def injected_launcher(args,**kwargs):
            self.assertTrue(args[1].endswith('launcher.py'));self.assertEqual(args[2],'--task-session')
            process=real_spawn([sys.executable,str(base/'bootstrap01_fixture.py'),args[-1]],**kwargs)
            children.append(process);return process
        with patch('task_bootstrap.subprocess.Popen',side_effect=injected_launcher):
            response=review(COPY,1,1,self.root/'real-ui-start','trial',self.root,BUDGET,launch_scope=self.root/'scope.json')
        self.assertTrue(response['task']['owner_launch']['process_started']);proc=children[0]
        try:
            for _ in range(150):
                if proc.poll() is not None:self.fail('launcher exited before protocol')
                try:
                    client=SessionClient(self.root);health=client.call('health')
                    if health.get('owner_attached'):break
                except OSError:pass
                time.sleep(.02)
            self.assertTrue(health['lease_held']);self.assertNotEqual(health['pid'],os.getpid())
            out=self.root/'protocol';out.mkdir()
            with client.keepalive():
                result=subprocess.run([str(base/'.venv/Scripts/python.exe'),str(base/'stage06_protocol.py'),
                    '--root',str(self.root),'--task-id',t['task_id'],'--output',str(out),'--session-host'],capture_output=True,timeout=20)
            self.assertEqual(result.returncode,0,result.stderr.decode('utf-8',errors='replace'));proc.wait(5)
            proof=json.loads((self.root/'fixture-owner-proof.json').read_text())
            self.assertEqual(proof['factory_calls'],1);self.assertTrue(proof['leases_released'])
            self.assertTrue(json.loads((out/'protocol-result.json').read_text())['protocol_passed'])
        finally:
            if proc.poll() is None:proc.kill();proc.wait()

    def test_05_labels_do_not_call_empty_or_control_only_executing(self):
        from editor_task_view import state_label
        for name in ('no_task','control_only','waiting_scope','device_bound','expired','missing_trusted_fields'):
            self.assertNotIn('执行中',state_label(dict(deployment=dict(state=name))))


if __name__=='__main__':unittest.main(verbosity=2)
