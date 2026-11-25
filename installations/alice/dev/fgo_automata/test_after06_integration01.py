"""Explicit fixture sources; actual setup/entry/effect/transfer and host recovery."""
from copy import deepcopy
from unittest.mock import patch
from types import SimpleNamespace
from test_current_t1_route01 import RouteTests,PLAN
from test_execution_t1_recovery import T1RecoveryTests as Recovery
from task_service import TaskService
from task_bootstrap import prepare_local_grants,scope_template
from turn_plan import load_plan
from script_input import digest
from execution_owned_runtime import OwnedRuntime
from test_execution_owned_runtime import LifecycleFake
from device_session import DeviceError
import owned_task_loop as host


class IntegrationTests(RouteTests):
    def setUp(self):
        import hashlib
        import test_offline_card_skill01 as base
        self.root=base.OUTPUT/hashlib.sha256(self._testMethodName.encode()).hexdigest()[:5]
        self.root.mkdir();(self.root/'nx_main').mkdir()
        for n in ('adb.exe','MuMuManager.exe'):(self.root/'nx_main'/n).touch()
        self.config=dict(install=str(self.root),instance=2);self.conflicts=[];self.counter=0
        self.ms=1000;self.timeline=[];self.latency=1300;self.build()

    def policy_setup(self,mode='strict',borrow=True,restored=False,fail_bind=False):
        # Replace only the test's initially empty offline runtime with a new,
        # fully isolated original TaskService trial; no real path is involved.
        self.s.disconnect();self.fake=LifecycleFake();self.fake.size=(2560,1440)
        self.s=self.session();self.s.connect();self.service=TaskService(self.root/'policy-tasks')
        scope=dict(first_turn=1,last_turn=1,plan_sha256=digest(self.plan))
        binding=self.service.executor.preflight(PLAN,scope)['binding']
        budget=dict(max_inputs=60,timeout_ms=60000,close=0,launch=0,entries=1,retreats=0,
            support_refreshes=0,ap=40,refills=0,quartz=0,command_spells=0)
        t=self.service.start_t1_trial(PLAN,scope,binding,'fixture',budget);self.tid=t['task_id']
        bridge=self.service._bridge(self.tid)
        with bridge.store.transaction() as db:
            state=bridge.store.state(db);state['mode']='offline_fake_only';bridge.store.save(db,state)
        self.h=SimpleNamespace(b=bridge,state=lambda: self.r._state(),plan=self.plan)
        self.r=OwnedRuntime(bridge,self.s,scope,mode='offline');self.bind()
        with patch('task_bootstrap.read_clock',side_effect=self.now):self.scope06=scope_template(self.service,self.tid)
        now=self.now();self.scope06.update(issued=now,expires=dict(now,now_ms=self.ms+50000),
            permission='supervised_t1_local',operator='fixture',user_authorization_ref='SYNTHETIC',max_frames=20)
        self.scope06['device_config']['install']=str(self.root)
        limits=dict(enter_quest=1,skill=9,target=5,inspect_cards=2)
        if borrow:limits['select_support']=1
        self.scope06['local_execution']=dict(support_policy=None,
            trial=dict(max_inputs=20,leaf_limits=limits,costs=dict(ap=40,entries=1,retreats=0,refills=0,quartz=0,command_spells=0),
                action_refs=self.event['action_refs'],initial_scene='support_list',stop_at={'kind':'scope_success'}),
            lifecycle=dict(close=0,launch=0,failure_branch='either',stop_at='reconciled'),
            entry=dict(quest_label='fixture',entry_mode='player_selected_initial',region='JP',allow_apples=False),
            ap_amendment_id=None,stop_at='T1_success_then_observe_T2_no_input')
        if restored:self.r.begin_entry(self.nav('support_list'),initial=True)
        if mode:
            overrides={} if mode=='strict' else {'np_level':{'mode':'any','value':None}}
            self.service.select_support_policy(self.tid,'policy',mode,
                dict(kind='current_user_choice',text='SYNTHETIC '+mode,reference='fixture',run_generation=0),
                overrides,now,self.scope06['expires'])
            self.scope06['local_execution']['support_policy']=dict(schema='automata-run-support-reference06-1',request_id='policy')
        grants=prepare_local_grants(self.service,self.tid,self.r,self.scope06)
        self.assertIsNone(grants['temporary_support'])
        if fail_bind:
            with patch.object(self.r.entry_session,'save',side_effect=TimeoutError('synthetic save reply lost')):
                with self.assertRaises(TimeoutError):host.setup(self.r,grants)
            with self.assertRaisesRegex(ValueError,'uncertain'):host.setup(self.r,grants)
            return grants
        host.setup(self.r,grants)
        directory=self.root/'monitor';directory.mkdir();bridge.monitor_directory=str(directory)
        bridge.bind_monitor(dict(collector_id='fixture',capture_session_id=self.s.session_id,device_session_id=self.s.session_id,generation=self.r.generation))
        return grants

    def enter_transfer(self,mode='strict'):
        self.policy_setup(mode);self.start_to_battle()
        s=self.h.state();self.assertIsNone(self.r.event);self.assertTrue(s['battle_entry_handoff']['entry_effect']['effect_verified'])
        self.assertIsNone(host.capture_context_reason(self.r));return self.h.state()

    def test_after06_strict_setup_actual_entry_transfer(self):
        s=self.enter_transfer();self.assertNotIn('temporary_support_policy',s)
        self.assertEqual(s['entry_trial_transfer06']['status'],'installed')
        self.assertEqual(s['completed_trial']['used'],2);self.assertEqual(s['supervised_trial']['authorization']['max_inputs'],18)
        self.assertNotIn('enter_quest',s['supervised_trial']['authorization']['leaf_limits'])
        self.assertFalse(s.get('t1_lifecycle_trial'));n=self.count()
        self.assertIsNone(host.capture_context_reason(self.r));self.assertEqual(n,self.count())

    def test_after06_temporary_setup_real_consumer(self):
        s=self.enter_transfer('explicit_temporary')
        self.assertEqual(s['support_policy06']['mode'],'explicit_temporary')

    def test_after06_B3_cannot_expand_recovery_or_reentry_grants(self):
        from execution_trial import check
        s=self.enter_transfer();trial=s['supervised_trial']['authorization']
        for role in ('recovery_continue','confirm_retreat','open_same_quest','enter_quest'):
            with self.assertRaisesRegex(ValueError,'not_authorized'):check(self.r,role)
        extra=deepcopy(trial);extra['leaf_limits']['recovery_continue']=1
        with self.assertRaisesRegex(ValueError,'immutable'):self.r.authorize_trial(extra)
        self.assertEqual(self.h.state()['supervised_trial']['authorization'],trial)
        self.assertFalse(self.h.state().get('t1_lifecycle_trial'))

    def test_after06_missing_policy_only_blocks_borrow(self):
        self.policy_setup(None,False);self.assertEqual(self.count(),0)
        with self.assertRaisesRegex(ValueError,'choice_required'):
            host.setup(self.r,dict(support_policy=None,trial={'leaf_limits':{'select_support':1}}))

    def test_after06_transfer_lost_reply_inspects_no_reinstall(self):
        self.policy_setup();self.start_to_battle();original=self.r.authorize_trial;calls=[]
        def lost(a):calls.append(1);original(a);raise TimeoutError('synthetic installed reply lost')
        with patch.object(self.r,'authorize_trial',side_effect=lost):
            self.assertEqual(host.capture_context_reason(self.r),'battle_trial_transfer_uncertain_reconcile_only')
            self.assertIsNone(host.capture_context_reason(self.r))
        self.assertEqual(len(calls),1)

    def test_after06_transfer_wrong_attempt_STOP(self):
        self.policy_setup();self.start_to_battle()
        with self.h.b.store.transaction() as db:
            s=self.h.b.store.state(db);s['battle_entry_handoff']['after_context']['quest_attempt_id']='foreign';self.h.b.store.save(db,s)
        with self.assertRaises(Exception):host.capture_context_reason(self.r)
        self.r.stop()
        with self.assertRaises(Exception):host.capture_context_reason(self.r)
        self.assertEqual(self.count(),2)

    def test_after06_restored_support_policy_persists_once(self):
        from execution_entry import bind_run_support_policy
        grants=self.policy_setup('explicit_temporary',restored=True)
        before=deepcopy(self.r.entry_session.state)
        a=bind_run_support_policy(self.r,grants['support_policy'])
        self.assertEqual(a['status'],'bound');self.assertEqual(before,self.r.entry_session.state)
        self.assertIsNone(before['pending']);self.assertIsNone(before['last_support'])
        from quest_reentry import ReentrySession
        reloaded=ReentrySession.load_for_review(self.r.entry_session.directory)
        self.assertEqual(reloaded.state['contract'],before['contract'])
        self.assertEqual(reloaded.state['phase'],'paused') # reload is review, never automatic run

    def test_after06_restored_support_uncertain_no_rebind(self):
        self.policy_setup('explicit_temporary',restored=True,fail_bind=True)
        self.assertEqual(self.h.state()['run_support_binding01']['status'],'uncertain')
        self.assertEqual(self.count(),0)

    def test_after06_expiry_and_lost_lease(self):
        self.policy_setup();self.start_to_battle();self.ms+=60000
        with self.assertRaises(Exception):host.capture_context_reason(self.r)
        with patch.object(self.s,'_check',side_effect=RuntimeError('fixture lease lost')):
            with self.assertRaisesRegex(RuntimeError,'lease lost'):host.capture_context_reason(self.r)
        self.assertEqual(self.count(),2)

    complete_fields=Recovery.complete_fields
    negative=Recovery.negative

    def recovery_attack(self,stop='reconciled',cycles=2):
        self.drive(stop_at_cursor=10)
        # Original inspect after regular skills; host chooses original attack.
        self.inspect();op=self.consume(self.frame(scene='battle_cards'))
        now=self.now();policy=dict(confidence=.95,stable_frames=2,stable_ms=10,max_gap_ms=1000,
            max_age_ms=1500,deadline_ms=120000,exit_timeout_ms=1000,close_not_after_ms=self.ms+250000)
        a=dict(schema='automata-t1-lifecycle-trial-1',task_binding=deepcopy(self.r.task_binding),scope=self.r.scope,
            owner=self.s.lease.owner,device=deepcopy(self.s.binding),clock={k:now[k] for k in ('host_id','boot_id','domain_id','unit')},
            expires_ms=self.ms+300000,operator='fixture',authorization_ref='SYNTHETIC',evidence_kind='offline_fixture',
            limits=dict(close=cycles,launch=cycles),stop_at=stop,failure_branch='either',local_timing_policy=policy)
        self.r.authorize_t1_recovery(a)
        while op['status']!='returned':
            visible=op
            if not op.get('native_steps'):visible=dict(op,native_route=['card_1','card_2','card_3'])
            f=self.complete_fields(self.frame(visible));op=host.consume_native(self.r,f)['result']
        return op

    def test_after06_host_failure_launch_navigation_commit_once(self):
        op=self.recovery_attack();before=deepcopy(self.h.state()['used_actions'])
        result=host.consume_native(self.r,self.negative(op));self.assertEqual(result['stage'],'local_recovery_observation')
        self.assertEqual(self.h.state()['t1_lifecycle_trial']['used']['close'],1)
        self.assertIsNone(host.capture_context_reason(self.r));self.assertEqual(self.r.event['entities'],{})
        row=self.h.state()['t1_recovery'];f=self.complete_fields(self.frame(scene='continue_battle'),restore=True);f['operation_id']=row['restore_id']
        f['controls']=[dict(role='recovery_continue',binding={'quest_identity':f['quest_identity'],'operation_id':row['restore_id']},
            frame_id=f['frame_id'],enabled=True,evidence_id='synthetic',rect=[10,20,30,40])]
        self.assertEqual(host.consume_native(self.r,f)['stage'],'recovery_continue');n=self.count()
        with self.assertRaisesRegex(DeviceError,'device_frame_invalidated'):host.consume_native(self.r,f)
        fresh=self.complete_fields(self.frame(scene='continue_battle'),restore=True);fresh['operation_id']=row['restore_id']
        self.assertFalse(host.consume_native(self.r,fresh)['game_input']);self.assertEqual(n,self.count())
        f=self.complete_fields(self.frame(scene='battle_cards'),restore=True);f['operation_id']=row['restore_id']
        out=host.consume_native(self.r,f);self.assertEqual(out['result']['status'],'restore_effect_committed')
        self.assertEqual(self.h.state()['used_actions'],before);self.assertEqual(self.h.state()['retry']['restart_count'],1)
        self.assertEqual(self.r.commit_t1_recovery(row['restore_id'],f),out['result'])
        next_op=self.next_host_attack()
        self.assertEqual(next_op['action']['group_id'],self.plan['turns'][0]['groups'][1]['group_id'])
        self.assertEqual(self.h.state()['used_actions'],before)

    def next_host_attack(self):
        for _ in range(40):
            self.assertIsNone(host.capture_context_reason(self.r));s=self.h.state()
            op=self.h.b.get_operation(s['pending_operation']) if s['pending_operation'] else None
            if op and op['action']['kind']=='attack' and op['status']=='returned':return op
            if op and op['status']=='returned':f=self.effect(op)
            elif op:
                visible=op
                if op['action']['kind']=='attack' and not op.get('native_steps') and op.get('attack_origin_scene')=='battle_cards':
                    visible=dict(op,native_route=['card_1','card_2','card_3'])
                f=self.frame(visible)
            else:f=self.frame(scene=(s.get('native_v2_observation') or {}).get('scene','battle_attack_marker'))
            if op and op['action']['kind']=='attack':f=self.complete_fields(f)
            host.consume_native(self.r,f)
        self.fail('bounded host did not reach next attack')

    def test_after06_host_exhaustion_original_SL_order_reentry(self):
        op=self.recovery_attack(cycles=5);regular=deepcopy(self.h.state()['used_actions']);groups=[]
        for i in range(6):
            groups.append(op['action']['group_id']);host.consume_native(self.r,self.negative(op))
            if i==5:break
            self.assertIsNone(host.capture_context_reason(self.r));row=self.h.state()['t1_recovery']
            f=self.complete_fields(self.frame(scene='battle_cards'),restore=True);f['operation_id']=row['restore_id']
            self.assertEqual(host.consume_native(self.r,f)['result']['status'],'restore_effect_committed')
            op=self.next_host_attack()
        s=self.h.state();self.assertEqual(s['phase'],'reentry_required')
        self.assertEqual(groups,[g['group_id'] for g in self.plan['turns'][0]['groups']]*3)
        self.assertEqual(s['used_actions'],regular+[a['action_id'] for a in self.plan['turns'][0]['sl_actions']])
        self.assertEqual((s['retry']['attempt_count'],s['retry']['restart_count'],s['retry']['sl_count']),(6,5,2))
        self.assertEqual(s['t1_lifecycle_trial']['used'],dict(close=5,launch=5))
        result=host.consume_native(self.r,self.frame(scene='battle_cards'))
        self.assertEqual(result['stage'],'reentry_begin')
        self.assertEqual(self.r.entry_session.state['phase'],'watching')

    def test_after06_host_timeout_does_not_relaunch_or_retry(self):
        import subprocess
        op=self.recovery_attack()
        def timeout():raise subprocess.TimeoutExpired('synthetic-close',1)
        self.fake.on_app=timeout;host.consume_native(self.r,self.negative(op))
        self.assertEqual(self.h.state()['phase'],'uncertain');n=len(self.fake.calls)
        with self.assertRaisesRegex(DeviceError,'fault_reconcile'):host.capture_context_reason(self.r)
        with self.assertRaises(DeviceError):host.consume_native(self.r,self.negative(op))
        self.assertEqual(self.h.state()['t1_lifecycle_trial']['used'],dict(close=1,launch=0))
        self.assertFalse(any('control' in c for c in self.fake.calls[n:]))

    def test_after06_host_saved_state_and_STOP_no_commit(self):
        op=self.recovery_attack();host.consume_native(self.r,self.negative(op));host.capture_context_reason(self.r)
        row=self.h.state()['t1_recovery'];f=self.complete_fields(self.frame(scene='battle_cards'),restore=True)
        f['operation_id']=row['restore_id'];f['enemy']['hp']-=1
        out=host.consume_native(self.r,f);self.assertEqual(out['result']['status'],'blocked')
        self.assertEqual(self.h.state()['retry']['restart_count'],0)
        self.r.stop();n=self.count()
        with self.assertRaises(Exception):host.capture_context_reason(self.r)
        self.assertEqual(n,self.count())

    def test_after06_missing_cards_original_owned_retreat_and_reentry(self):
        self.colors='QQQBB';self.drive();old=self.h.state()['quest_attempt_id']
        host.consume_native(self.r,self.nav('battle_cards'))
        policy=self.r.entry_session.state['contract']['support_snapshot']
        for scene,role in [('battle_cards','back_from_cards'),('battle_command','open_battle_menu'),
                ('battle_menu','choose_retreat'),('retreat_confirmation','confirm_retreat'),
                ('quest_list','open_same_quest'),('support_list','select_support'),('team_confirmation','enter_quest')]:
            f=self.nav(scene,role,dialog_kind='active_quest_retreat')
            n=self.count()
            result=host.consume_native(self.r,f)
            self.assertEqual(self.r.entry_session.state['pending']['kind'],role,result)
            self.assertEqual(self.count(),n+1)
        f=self.nav('battle_command');projection=deepcopy(f);projection['scene']='battle_attack_marker'
        projection['controls']=[dict(role='inspect_cards',binding={'purpose':'card_gate'},frame_id=f['frame_id'],
            enabled=True,evidence_id='synthetic-layout',rect=[10,20,30,40])]
        projection['field_evidence']['controls']=projection['field_evidence']['scene']=f['frame_id']
        f['battle_rebind_projection']=projection;host.consume_native(self.r,f)
        self.assertNotEqual(old,self.h.state()['quest_attempt_id']);self.assertEqual(self.h.state()['cursor'],0)
        self.assertEqual(self.h.state()['used_actions'],[]);self.assertEqual(self.count(),8) # inspect plus seven leaves
        self.assertEqual(self.h.state()['entry_progress']['support_policy_sha256'],policy['sha256'])
        self.assertIsNone(host.capture_context_reason(self.r))

    def test_after06_armed_success_still_uses_original_result_gates(self):
        op=self.recovery_attack()
        # Both observations are explicit fixture truth of this newly captured
        # frame, not retimed historical evidence or a production producer.
        o=deepcopy(self.negative(op,value=True)['critical_observation'])
        f=self.effect(op);o.update(frame_id=f['frame_id'],captured_ms=f['clock']['captured_ms'])
        f['critical_observation']=o;f['field_evidence']['critical_observation']=f['frame_id']
        result=host.consume_native(self.r,f);self.assertEqual(result['result']['outcome'],'passed')
        self.assertEqual(self.h.state()['phase'],'succeeded');self.assertEqual(self.h.state()['t1_lifecycle_trial']['used']['close'],0)

    def test_after06_recovery_rebind_lost_reply_stays_stopped(self):
        op=self.recovery_attack();host.consume_native(self.r,self.negative(op));host.capture_context_reason(self.r)
        row=self.h.state()['t1_recovery'];f=self.complete_fields(self.frame(scene='battle_cards'),restore=True);f['operation_id']=row['restore_id']
        original=self.r.bind_event;calls=[]
        def lost(event):calls.append(event);original(event);raise TimeoutError('synthetic event reply lost')
        with patch.object(self.r,'bind_event',side_effect=lost):
            with self.assertRaises(TimeoutError):host.consume_native(self.r,f)
            self.assertEqual(host.capture_context_reason(self.r),'recovery_event_rebind_uncertain_reconcile_only')
        self.assertEqual(len(calls),1);self.assertEqual(self.h.state()['retry']['restart_count'],1)

    def test_after06_host_break_waits_Extra_and_stable_complete_evidence(self):
        op=self.recovery_attack();self.latency=100  # Simulated cadence only, NOT a capture benchmark.
        def completion(extra):
            f=self.frame(op);row=self.h.state()['t1_recovery'];fact=lambda value:dict(value=value,confidence=1,evidence_id='synthetic')
            f['completion_observation']=dict(row['context'],schema_version='battle-frame-1',source='manual_annotation',
                frame_id=f['frame_id'],captured_ms=f['clock']['captured_ms'],phase='post_player_attack',
                enemy_binding_id='synthetic-boss',coverage=dict(complete=True,occluded=False),critical=[fact(True)]*3,
                completion=dict(chain_resolved=fact(True),extra_resolved=fact(extra)),enemies={'enemy1':fact(2)})
            f['field_evidence']['completion_observation']=f['frame_id'];return f
        for _ in range(2):host.consume_native(self.r,completion(False))
        self.assertEqual(self.h.state()['t1_lifecycle_trial']['used']['close'],0)
        host.consume_native(self.r,completion(True));self.assertEqual(self.h.state()['t1_lifecycle_trial']['used']['close'],0)
        host.consume_native(self.r,completion(True));self.assertEqual(self.h.state()['t1_lifecycle_trial']['used']['close'],1)

    def test_after06_host_unknown_and_absence_stop(self):
        op=self.recovery_attack(stop='absence')
        host.consume_native(self.r,self.negative(op,value=None));self.assertEqual(self.h.state()['t1_lifecycle_trial']['used']['close'],0)
        host.consume_native(self.r,self.negative(op));self.assertEqual(host.capture_context_reason(self.r),'recovery_trial_stops_at_absence')
        self.assertEqual(self.h.state()['t1_lifecycle_trial']['used']['launch'],0)
