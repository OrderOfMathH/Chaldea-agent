"""All devices below are injected byte-producing fixtures; no device subprocess."""
from copy import deepcopy
import json
from pathlib import Path
import subprocess
import threading
import unittest
from unittest.mock import patch

import test_device_session as device_tests
from test_device_session import FakeDevice, PACKAGE
from test_execution_plan import GeneralHarness, scope_for
from execution_owned_runtime import OwnedRuntime, capabilities
from device_session import DeviceError
from execution_native import binding_for, SCENES, route_for


class LifecycleFake(FakeDevice):
    def __init__(self):
        super().__init__();self.pids=['88'];self.on_app=None;self.bad_ps=False

    def __call__(self,args,timeout=5):
        a=[str(x) for x in args]
        if 'ps' in a:
            self.calls.append(a)
            if self.bad_ps: return b'permission denied'
            return ('PID NAME\n'+'\n'.join(p+' '+PACKAGE for p in self.pids)).encode()
        if 'control' in a:
            self.calls.append(a)
            if self.on_app: self.on_app()
            action=a[a.index('app')+1]
            if action=='close': self.pids=[];self.activity=''
            else:
                self.pids=['99'];self.activity='Display #3 (activities):\n mResumedActivity: '+PACKAGE+'/Main'
                self.display='Display 3:\n mPrimaryDisplayDevice=game(local:303)'
            return b'{"errcode":0}'
        return super().__call__(args,timeout)


class OwnedTests(unittest.TestCase):
    setUp=device_tests.DeviceTests.setUp
    now=device_tests.DeviceTests.now
    session=device_tests.DeviceTests.session

    def build(self,mode='offline',plan=None):
        self.fake=LifecycleFake();s=self.session();s.connect()
        h=GeneralHarness(self.root/'bridge',plan)
        r=OwnedRuntime(h.b,s,scope_for(h.plan),mode=mode)
        self.h,self.r,self.s=h,r,s
        self.bind()
        return r

    def bind(self):
        state=self.h.state()
        self.event=dict(event_id='runtime-event-1',kind='skill',action_refs=[self.h.plan['turns'][0]['regular_actions'][0]['action_id']],
            turn_id=self.h.plan['turns'][0]['turn_id'],layout_id='fsr-16:9',scene='battle_attack_marker',
            entities={'member1':'observed-m1','member2':'observed-m2'},identity_generation=state['party_generation'],
            party_generation=state['party_generation'],card_generation=state['card_generation'],collector_generation=self.r.generation)
        self.r.bind_event(self.event)

    def frame(self,op,request='frame'):
        owned=self.r.capture(request)
        fields=self.h.observation()
        for k in ('schema_version','source','operation_id','binding','clock','frame_id','resolution','owned_frame','captured_at'):
            fields.pop(k,None)
        fields.update(input_profile=dict(skill_confirmation=False,special_option=False))
        f=self.r.native_frame(owned,op['operation_id'],fields)
        f['field_evidence']={k:f['frame_id'] for k in ('party_slots','skills')}
        steps=op.get('native_steps',[]);route=op.get('native_route') or route_for(op['action'],f['input_profile'])
        role=route[len(steps)]
        f['scene']=SCENES[role]
        if role=='swap_confirm':f['selected_members']=[op['action']['semantic'][k] for k in ('out_ref','in_ref')]
        f['controls']=[dict(role=role,binding=binding_for(op,role,f),frame_id=f['frame_id'],
            enabled=True,evidence_id='synthetic-control',rect=[10,20,30,40])]
        if steps: f['previous_step_effect']=dict(step_id=steps[-1]['step_id'],frame_id=f['frame_id'],confirmed=True,evidence_id='synthetic-ack')
        return f

    def prepare(self):
        op=self.h.intent();return self.r.prepare_native_intent(op['operation_id'])

    @staticmethod
    def closed():return dict(app_pids=[],foreground_package=None,logical_display_id=None,physical_display_id=None)
    @staticmethod
    def launched():return dict(app_pids=['99'],foreground_package=PACKAGE,logical_display_id=3,physical_display_id=303)

    def test_attach_no_connection_unique_and_scope(self):
        r=self.build();before=len(self.fake.calls)
        with self.assertRaisesRegex(DeviceError,'already_attached'):OwnedRuntime(self.h.b,self.s,scope_for(self.h.plan),mode='offline')
        self.assertEqual(len(self.fake.calls),before)
        self.assertTrue(self.s.lease.held());self.assertFalse(capabilities()['production_ready'])

    def test_capture_current_owner_original_hash_and_actual_readable_timing(self):
        r=self.build();f=r.capture('one');self.assertTrue(r.validate_frame(f))
        rows=[json.loads(x) for x in next(self.s.directory.glob('timing-*.jsonl')).read_text().splitlines()]
        self.assertEqual([x['stage'] for x in rows],['capture_requested','capture_started','capture_completed','published'])
        self.assertGreater(f['consumer_readable']['now_ms'],f['published']['now_ms'])
        self.assertEqual(f['owner'],self.s.lease.owner)
        with self.assertRaisesRegex(DeviceError,'duplicate'):r.capture('one')
        self.assertEqual(sum('screencap' in c for c in self.fake.calls),1)

    def test_missing_entity_layout_and_wrong_action_rejected(self):
        self.build()
        for changes in [dict(entities={}),dict(layout_id=None),dict(action_refs=['video-narrative-3']),dict(collector_generation=99)]:
            with self.assertRaises(DeviceError):self.r.bind_event(dict(self.event,**changes))

    def test_mutated_old_and_expired_frames_rejected(self):
        r=self.build();a=r.capture('a');b=r.capture('b')
        with self.assertRaisesRegex(DeviceError,'publication'):r.validate_frame(a)
        changed=deepcopy(b);changed['runtime_event']['entities']['member1']='guessed'
        with self.assertRaises(DeviceError):r.validate_frame(changed)
        self.ms+=1501
        with self.assertRaisesRegex(DeviceError,'expired'):r.validate_frame(b)
        with self.assertRaisesRegex(DeviceError,'freshness'):r.validate_frame(b,5000)

    def test_pixel_bytes_hash_tamper_rejected(self):
        r=self.build();f=r.capture('f');Path(f['original_path']).write_bytes(b'other')
        with self.assertRaisesRegex(DeviceError,'hash_changed'):r.validate_frame(f)

    def test_clock_domain_and_generation_rejected(self):
        r=self.build();f=r.capture('f')
        with self.h.b.store.transaction() as db:
            state=self.h.b.store.state(db);state['card_generation']+=1;self.h.b.store.save(db,state)
        with self.assertRaisesRegex(DeviceError,'generation_changed'):r.validate_frame(f)
        self.s.clock=lambda:dict(self.now(),domain_id='d'*64)
        with self.assertRaisesRegex(DeviceError,'clock_domain'):r.validate_frame(f)

    def test_stop_no_capture_and_no_reset(self):
        r=self.build();f=r.capture('f');r.stop();n=len(self.fake.calls)
        with self.assertRaisesRegex(DeviceError,'stopped'):r.capture('g')
        with self.assertRaises(DeviceError):r.validate_frame(f)
        self.assertEqual(len(self.fake.calls),n);self.assertFalse(r.reconciliation_status()['automatic_resume'])

    def test_lock_loss_invalidates_frame(self):
        r=self.build();f=r.capture('f');self.s.lease.path.write_text('other')
        with self.assertRaisesRegex(DeviceError,'owner_lost'):r.validate_frame(f)

    def test_production_input_and_lifecycle_no_dispatch(self):
        r=self.build('production');op=self.h.intent();n=len(self.fake.calls)
        with self.assertRaisesRegex(ValueError,'acceptance_pending'):r.prepare_native_intent(op['operation_id'])
        with self.assertRaisesRegex(DeviceError,'acceptance_pending'):r.lifecycle('c','close',self.closed())
        self.assertEqual(len(self.fake.calls),n)

    def test_same_owner_close_launch_expected_display_generations(self):
        r=self.build();f=r.capture('f');lease=deepcopy(self.s.lease.owner)
        out=r.lifecycle('close-1','close',self.closed());self.assertFalse(out['battle_restored'])
        self.assertEqual(self.s.phase,'app_closed')
        out=r.lifecycle('launch-1','launch',self.launched())
        self.assertEqual(self.s.binding['logical_display_id'],3)
        self.assertEqual(self.s.lease.owner,lease);self.assertEqual(r.generation,2)
        with self.assertRaises(DeviceError):r.validate_frame(f)
        with self.assertRaisesRegex(DeviceError,'not_bound'):r.capture('no-rebind')
        self.bind();new=r.capture('new');self.assertEqual(new['binding']['physical_display_id'],303)
        with self.assertRaisesRegex(DeviceError,'duplicate'):r.lifecycle('close-1','close',self.closed())
        self.assertEqual(sum('control' in c for c in self.fake.calls),2)

    def test_lifecycle_unexpected_boot_never_rebinds(self):
        r=self.build();f=r.capture('before');old=deepcopy(self.s.binding)
        def change(): self.fake.boot=self.fake.manager_boot='00000000-0000-0000-0000-000000000000'
        self.fake.on_app=change
        with self.assertRaisesRegex(DeviceError,'uncertain'):r.lifecycle('c','close',self.closed())
        self.assertEqual(self.s.binding,old)
        with self.assertRaisesRegex(DeviceError,'reconcile'):r.lifecycle('c2','close',self.closed())
        self.assertEqual(sum('control' in c for c in self.fake.calls),1)
        self.assertIsNone(r.timing_report(f['frame_id'])['stage_ms']['process_absent'])

    def test_lifecycle_timeout_and_stop_never_repeat(self):
        r=self.build()
        def timeout(): raise subprocess.TimeoutExpired('synthetic',5)
        self.fake.on_app=timeout
        with self.assertRaisesRegex(DeviceError,'uncertain'):r.lifecycle('c','close',self.closed())
        with self.assertRaises(DeviceError):r.lifecycle('d','close',self.closed())
        self.assertEqual(sum('control' in c for c in self.fake.calls),1)

    def test_lifecycle_stop_at_dispatch_boundary(self):
        r=self.build();self.fake.on_app=r.stop
        with self.assertRaisesRegex(DeviceError,'uncertain'):r.lifecycle('c','close',self.closed())
        self.assertTrue(self.s.cancel.is_set());self.assertIsNone(r.event)
        self.assertEqual(sum('control' in c for c in self.fake.calls),1)

    def test_failed_process_parse_not_absence(self):
        r=self.build();self.fake.bad_ps=True
        with self.assertRaisesRegex(DeviceError,'parse_failed'):r.lifecycle('c','close',self.closed())
        self.assertFalse(any('control' in c for c in self.fake.calls))
        self.assertTrue(self.h.state()['owned_runtime']['reconciliation_required'])

    def test_capture_and_close_command_mutex(self):
        r=self.build();started=threading.Event();release=threading.Event();errors=[]
        def wait():started.set();release.wait(2)
        self.fake.on_capture=wait
        def capture():
            try:r.capture('f')
            except Exception as exc:errors.append(str(exc))
        thread=threading.Thread(target=capture);thread.start();self.assertTrue(started.wait(2))
        self.assertFalse(self.s.mutex.acquire(blocking=False))
        release.set();thread.join(3);self.assertFalse(thread.is_alive());self.assertEqual(errors,[])

    def test_v2_intent_steps_receipts_effect_no_fake_progress(self):
        r=self.build();op=self.prepare();f=self.frame(op,'one');before=self.h.state()['cursor']
        op=r.native_step(f);self.assertEqual(op['status'],'dispatched')
        self.assertNotIn('dispatched_at',op['native_steps'][0])
        with self.assertRaises((ValueError,DeviceError)):r.native_step(f)
        f2=self.frame(op,'two');op=r.native_step(f2);self.assertEqual(op['status'],'returned')
        self.assertEqual(self.h.state()['cursor'],before)
        owned=r.capture('effect');fields=self.h.observation()
        for key in ('frame_id','captured_at','source','schema_version'):fields.pop(key,None)
        f3=r.native_frame(owned,op['operation_id'],fields)
        f3['field_evidence']={k:f3['frame_id'] for k in ('party_slots','skills')}
        f3['skill_available']['skill-0']=False;f3['cooldowns']['skill-0']=5
        f3['target_effects']={'skill-0':dict(member='member2',frame_id=f3['frame_id'],evidence_id='synthetic-target')}
        result=r.check_effect(op['operation_id'],f3)
        self.assertTrue(result['cursor_advanced']);self.assertTrue(result['effect_confirmed'])
        self.assertEqual(self.h.state()['used_actions'],['skill-0'])
        self.assertEqual(r.check_effect(op['operation_id'],f3),result)
        self.assertEqual(sum('tap' in c for c in self.fake.calls),2)

    def test_v2_deadline_cannot_reprepare_or_convert_seconds(self):
        r=self.build();op=self.prepare()
        with self.assertRaisesRegex(ValueError,'deadline_reset'):r.prepare_native_intent(op['operation_id'])
        f=self.frame(op);f['captured_at']=1000
        with self.assertRaisesRegex(ValueError,'mixed_unix'):r.native_step(f)
        self.assertFalse(any('tap' in c for c in self.fake.calls))

    def test_v2_timeout_no_replay(self):
        r=self.build();op=self.prepare();f=self.frame(op)
        def timeout():raise subprocess.TimeoutExpired('synthetic',5)
        self.fake.on_tap=timeout
        out=r.native_step(f);self.assertEqual(out['status'],'uncertain')
        with self.assertRaises(DeviceError):r.native_step(f)
        self.assertEqual(sum('tap' in c for c in self.fake.calls),1)

    def test_v2_card_snapshot_uses_original_store_and_ms(self):
        r=self.build();op=self.prepare();f=self.frame(op);f['scene']='battle_cards'
        f['card_evidence_frame']=f['frame_id']
        f['np_evidence_frame']=f['frame_id']
        snap=r.record_card_snapshot(f)
        self.assertEqual(snap,self.h.state()['native_v2_snapshot']);self.assertNotIn('captured_at',snap['clock'])

    def test_original03_called_on_current_png_not_video_time(self):
        from vision03_event_gaps import PixelReferences
        manifest=Path(__file__).parent/'evidence/fsr_recognition03_gaps_20261028/assets-04/manifest.json'
        refs=PixelReferences(manifest)
        r=self.build();f=r.capture('one');result=r.recognize(f,refs)
        self.assertEqual(result['frame_id'],f['frame_id']);self.assertTrue(result['first_call'])
        self.assertEqual(result['formal_result'],'unknown');self.assertFalse(result['execution_eligible'])
        self.assertNotEqual(result['original_png_sha256'],result['decoded_RGB_sha256'])
        self.assertIn('runtime_NP_track_unsupported',result['blockers'])
        self.assertNotIn('pts_seconds',result['context'])
        f=r.capture('two');self.assertFalse(r.recognize(f,refs)['first_call'])

    def test_scope_changes_reject_before_command(self):
        r=self.build();n=len(self.fake.calls)
        with self.h.b.store.transaction() as db:
            s=self.h.b.store.state(db);s['requested_scope']['last_turn']=99
            self.h.b.store.save(db,s)
        result=r.call('capture',request_id='wrong-scope')
        self.assertEqual(result['error'],'immutable_run_binding_changed')
        self.assertEqual(result['status'],'blocked')
        self.assertEqual(n,len(self.fake.calls))

    def test_attempt_changed_invalidates_frame(self):
        r=self.build();f=r.capture('before');n=len(self.fake.calls)
        with self.h.b.store.transaction() as db:
            s=self.h.b.store.state(db);s['quest_attempt_id']='new-attempt';self.h.b.store.save(db,s)
        with self.assertRaisesRegex(DeviceError,'task_binding_changed'):r.validate_frame(f)
        self.assertEqual(n,len(self.fake.calls));self.assertIsNone(r.event)

    def test_public_api_unsupported_has_no_dispatch(self):
        r=self.build('production');n=len(self.fake.calls)
        self.assertEqual(r.call('lifecycle',request_id='c',action='close',expected=self.closed())['status'],'unsupported')
        self.assertEqual(r.call('raw_shell',command='anything')['error'],'owned_method_unsupported')
        self.assertEqual(n,len(self.fake.calls))

    def test_service_retains_handle_and_stop_sets_device_latch(self):
        from execution_service import GeneralPlanService
        from test_execution_plan import sample_plan,scope_for
        from turn_plan import save_plan
        self.fake=LifecycleFake();s=self.session();s.connect()
        plan=sample_plan(1);path=self.root/'saved.json';save_plan(plan,path)
        api=GeneralPlanService(self.root/'tasks');scope=scope_for(plan)
        pre=api.preflight(path,scope);task=api.start_task(path,scope,pre['binding'],mode='offline')['task_id']
        runtime=api.attach_owned_runtime(task,s,scope,mode='offline');n=len(self.fake.calls)
        self.assertIsNotNone(api.task_status(task)['owned_runtime'])
        api.stop_task(task);self.assertTrue(s.cancel.is_set())
        self.assertEqual(runtime.call('capture',request_id='after-stop')['error'],'stopped')
        self.assertEqual(n,len(self.fake.calls))

    def test_lifecycle_external_bbc_appearing_does_not_dispatch(self):
        r=self.build();self.conflicts.append(55);n=len(self.fake.calls)
        with self.assertRaisesRegex(DeviceError,'external_bbc_owner'):r.lifecycle('close','close',self.closed())
        self.assertEqual(n,len(self.fake.calls))

    def test_explicit_display_pin_rebinds_only_after_controlled_launch(self):
        self.config['display_id']=2;r=self.build();r.capture('before')
        r.lifecycle('close','close',self.closed());r.lifecycle('launch','launch',self.launched())
        self.bind();f=r.capture('after')
        self.assertEqual(f['binding']['logical_display_id'],3)
        self.assertEqual(self.s.config['display_id'],2)

    def test_secondary_app_process_is_not_absence(self):
        r=self.build();r.capture('before');original=self.s.runner
        def remaining(args,timeout=5):
            if 'ps' in args and not self.fake.pids:
                return ('PID NAME\n123 '+PACKAGE+':worker').encode()
            return original(args,timeout)
        self.s.runner=remaining
        with self.assertRaisesRegex(DeviceError,'uncertain'):r.lifecycle('close','close',self.closed())
        report=r.timing_report(r.lifecycle_frame_id)
        self.assertIsNone(report['stage_ms']['process_absent'])

    def test_publication_stamp_matches_receipt_and_synthetic_stays_synthetic(self):
        r=self.build('production');f=r.capture('one')
        self.assertEqual(f['evidence_level'],'synthetic')
        self.assertEqual(r.timing_report(f['frame_id'])['stage_ms']['published'],f['consumer_readable']['now_ms'])
        stages=r.timing_report(f['frame_id'])['stage_ms']
        for key in ('capture_requested','capture_started','capture_completed'):
            self.assertEqual(stages[key],f[key]['now_ms'])

    def checkpoint(self,frame):
        s=self.h.state()
        return dict(source='manual_annotation',evidence_kind='synthetic_test_double',
            evidence_id='offline-checkpoint',complete=True,phase='player_command',
            frame_id=frame['frame_id'],captured_ms=frame['capture_started']['now_ms'],
            quest_identity='fixture-quest',party=['member1','member2','member3'],
            cards=['member1:Q','member1:A','member2:B','member2:B','member3:A'],
            used_skills=[],cooldowns={},effects=[],hp={'member1':100,'member2':100,'member3':100},
            np={'member1':0,'member2':0,'member3':0},party_slots={'member1':1,'member2':2,'member3':3},
            **{k:s[k] for k in ('session_id','plan_sha256','quest_attempt_id','party_generation','card_generation','wave','turn')})

    def recovery_pair(self):
        r=self.build();f=r.capture('before');before=self.checkpoint(f)
        saved=r.record_recovery_checkpoint(f,before)
        r.lifecycle('close','close',self.closed());r.lifecycle('launch','launch',self.launched())
        self.bind();after_frame=r.capture('after');after=self.checkpoint(after_frame)
        return r,after_frame,before,after,saved['progress']

    def test_recovery_bound_prestate_timing_and_no_cursor_commit(self):
        r,f,b,a,p=self.recovery_pair()
        result=r.recovery_review(f,b,a,p,p)
        self.assertTrue(result['verified']);self.assertFalse(result['execution_eligible'])
        self.assertFalse(result['automatic_resume']);self.assertFalse(result['replay_allowed'])
        self.assertEqual(self.h.state()['cursor'],p['cursor'])
        self.assertTrue(self.h.state()['owned_runtime']['recovery_required'])
        with self.assertRaisesRegex(ValueError,'recovery_resume_unsupported'):r.prepare_native_intent('anything')
        stages=r.timing_report(r.lifecycle_frame_id)['stage_ms']
        self.assertIsNotNone(stages['process_absent']);self.assertIsNotNone(stages['recovery_reconciled'])
        self.assertIsNone(stages['decision'])
        with self.assertRaisesRegex(DeviceError,'duplicate_recovery'):r.recovery_review(f,b,a,p,p)

    def test_recovery_changed_hp_stays_failed(self):
        r,f,b,a,p=self.recovery_pair();a['hp']['member2']=1
        result=r.recovery_review(f,b,a,p,p)
        self.assertFalse(result['verified']);self.assertFalse(result['automatic_resume'])

    def test_recovery_cannot_invent_prestate_or_progress_after_launch(self):
        r,f,b,a,p=self.recovery_pair();b['hp']['member2']=1
        with self.assertRaisesRegex(DeviceError,'persisted_recovery_checkpoint'):r.recovery_review(f,b,a,p,p)

    def test_recognition_exception_requires_reconciliation(self):
        r=self.build();f=r.capture('one')
        with patch('vision03_event_gaps.canonical',side_effect=RuntimeError('offline injected')):
            with self.assertRaisesRegex(RuntimeError,'offline injected'):r.recognize(f,None)
        with self.assertRaisesRegex(DeviceError,'reconciliation'):r.capture('again')

    def test_v2_swap_checks_selected_members_and_observed_effect(self):
        from test_execution_plan import sample_plan
        plan=sample_plan(1,4)
        plan['turns'][0]['regular_actions']=[dict(action_id='swap',kind='swap',out_ref='member3',in_ref='member4')]
        r=self.build(plan=plan);op=self.prepare()
        for i in range(5):
            f=self.frame(op,'swap-'+str(i))
            if i==4:
                bad=deepcopy(f);bad['selected_members']=['member1','member4']
                with self.assertRaisesRegex(ValueError,'swap_selection_mismatch'):r.native_step(bad)
            op=r.native_step(f)
        self.assertEqual(op['status'],'returned')
        owned=r.capture('swap-effect');fields=self.h.observation()
        for k in ('frame_id','captured_at','source','schema_version'):fields.pop(k,None)
        f=r.native_frame(owned,op['operation_id'],fields)
        f['field_evidence']={k:f['frame_id'] for k in ('party_slots','skills')}
        f['skill_available']['swap']=False;f['cooldowns']['swap']=10
        with self.assertRaisesRegex(ValueError,'identity_effect_mismatch'):r.check_effect(op['operation_id'],f)
        f['party_slots']['member3'],f['party_slots']['member4']=4,3
        f['front']={m:slot for m,slot in f['party_slots'].items() if slot<=3}
        result=r.check_effect(op['operation_id'],f)
        self.assertTrue(result['semantic_effect_verified']);self.assertTrue(result['cursor_advanced'])
        self.assertEqual(self.h.state()['party_generation'],1)


if __name__=='__main__':unittest.main()
