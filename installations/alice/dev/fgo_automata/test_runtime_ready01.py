"""Installed 01/03/06 public consumers. Device/vision doubles are test-only.

Must run with tools/verify_runtime_ready01.py: it seals process/network/write
boundaries BEFORE importing this module or constructing any service.
"""
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch
import json
from test_after06_integration01 import IntegrationTests
from test_execution_owned_runtime import LifecycleFake
import owned_task_loop as host
import current_t1_publication01 as publication


class ReadyTests(IntegrationTests):
    def formal_setup(self,mode='strict',cycles=5,stop='reconciled'):
        from task_bootstrap import prepare_local_grants,with_recovery_authority
        from task_service import TaskService
        import recovery_auth06 as auth
        original_start=TaskService.start_t1_trial
        original_policy=TaskService.select_support_policy
        def select(service,tid,request,mode,source,overrides,issued,expires):
            return original_policy(service,tid,request,mode,source,overrides,issued,dict(expires,now_ms=self.ms+500000))
        def start(service,plan,scope,binding,request,budget):
            budget=dict(budget,max_inputs=200,timeout_ms=600000,close=cycles,launch=cycles,
                entries=2,retreats=1,ap=80)
            return original_start(service,plan,scope,binding,request,budget)
        def grants(service,tid,r,scope):
            now=self.now();scope=deepcopy(scope);scope['expires']['now_ms']=self.ms+500000
            trial=scope['local_execution']['trial'];trial['max_inputs']=100
            trial['leaf_limits'].update(skill=12,target=10,master_menu=2,swap_skill=1,
                swap_out=1,swap_in=1,swap_confirm=1,inspect_cards=12,back_from_cards=12,
                attack_open=6,card_1=6,card_2=6,card_3=6)
            turn=self.plan['turns'][0]
            trial['action_refs']=[a['action_id'] for k in ('regular_actions','sl_actions') for a in turn[k]]+[g['group_id'] for g in turn['groups']]
            policy=dict(confidence=.95,stable_frames=2,stable_ms=10,max_gap_ms=1500,max_age_ms=1500,
                deadline_ms=120000,exit_timeout_ms=1000,close_not_after_ms=self.ms+450000)
            basis=dict(kind='bounded_calibration',reference='ISOLATED-not-real-measurement',fields={k:dict(value=v,
                unit='ratio' if k=='confidence' else 'frames' if k=='stable_frames' else 'ms',source_ref='fixture:'+k) for k,v in policy.items()})
            costs={k:0 for k in auth.COSTS}
            ceiling=dict(schema=auth.CEILING,lifecycle=dict(close=cycles,launch=cycles,
                failure_branch='either',stop_at=stop,local_timing_policy=policy,timing_basis=basis),
                navigation=(dict(max_inputs=cycles,leaf_limits={'recovery_continue':cycles},costs=costs,
                    initial_scene='continue_battle',stop_at={'kind':'scope_success'}) if stop=='reconciled' else None),
                reentry=dict(max_inputs=10,leaf_limits={k:1 for k in ('open_battle_menu','choose_retreat','confirm_retreat',
                    'open_same_quest','select_support','enter_quest')},costs=dict(costs,entries=1,retreats=1,ap=40),
                    initial_scene='battle_attack_marker',stop_at={'kind':'scope_success'}),post_enter='pause_reconcile_no_transfer')
            scope=with_recovery_authority(service,tid,scope,ceiling,now)
            self.formal_scope=deepcopy(scope)
            return prepare_local_grants(service,tid,r,scope)
        with patch.object(TaskService,'start_t1_trial',new=start),patch.object(TaskService,'select_support_policy',new=select),patch('test_after06_integration01.prepare_local_grants',side_effect=grants):
            self.policy_setup(mode)
        self.start_to_battle();self.assertIsNone(host.capture_context_reason(self.r))
        self.assertIn('recovery_launch06',self.h.state())

    def recovery_attack(self,stop='reconciled',cycles=5):
        self.formal_setup(cycles=cycles,stop=stop)
        self.drive(stop_at_cursor=10);self.inspect();op=self.consume(self.frame(scene='battle_cards'))
        self.pre_recovery_trial=deepcopy(self.h.state()['supervised_trial'])
        while op['status']!='returned':
            visible=op if op.get('native_steps') else dict(op,native_route=['card_1','card_2','card_3'])
            op=host.consume_native(self.r,self.complete_fields(self.frame(visible)))['result']
        self.assertEqual(self.h.state()['supervised_trial']['authorization'],self.pre_recovery_trial['authorization'])
        requests=self.h.state()['recovery_requests06'];self.assertEqual(len(requests),1)
        self.assertEqual(next(iter(requests.values()))['status'],'installed')
        return op

    def test_ready_formal_recovery_host_continue_commit(self):
        self.test_after06_host_failure_launch_navigation_commit_once()

    def test_ready_formal_timeout_no_relaunch(self):
        self.test_after06_host_timeout_does_not_relaunch_or_retry()

    def test_ready_formal_unknown_absence_stop(self):
        self.test_after06_host_unknown_and_absence_stop()

    def test_ready_formal_saved_state_STOP(self):
        self.test_after06_host_saved_state_and_STOP_no_commit()

    def test_ready_formal_exhaustion_original_groups_SL_and_reentry(self):
        # Six pre-attack grants, five actual close/launch uses. This is explicit
        # fixture capacity, not a player-policy default or a real budget edit.
        op=self.recovery_attack(cycles=6);regular=deepcopy(self.h.state()['used_actions']);groups=[]
        for i in range(6):
            groups.append(op['action']['group_id']);host.consume_native(self.r,self.negative(op))
            if i==5:break
            self.assertIsNone(host.capture_context_reason(self.r))
            row=self.h.state()['t1_recovery'];f=self.complete_fields(self.frame(scene='battle_cards'),restore=True)
            f['operation_id']=row['restore_id'];self.assertEqual(host.consume_native(self.r,f)['result']['status'],'restore_effect_committed')
            op=self.next_host_attack()
        s=self.h.state();self.assertEqual(groups,[g['group_id'] for g in self.plan['turns'][0]['groups']]*3)
        self.assertEqual(s['used_actions'],regular+[a['action_id'] for a in self.plan['turns'][0]['sl_actions']])
        self.assertEqual((s['retry']['attempt_count'],s['retry']['restart_count'],s['retry']['sl_count']),(6,5,2))
        self.assertEqual(self.service.family_budget(self.tid)['used']['close'],5)
        self.assertEqual(host.consume_native(self.r,self.frame(scene='battle_cards'))['stage'],'reentry_begin')
        self.assertEqual(self.r.entry_session.state['phase'],'watching')

    def test_ready_formal_missing_cards_actual_enter_expires(self):
        self.formal_setup();self.colors='QQQBB';self.drive();old=self.h.state()['quest_attempt_id']
        host.consume_native(self.r,self.nav('battle_cards'))
        for scene,role in [('battle_cards','back_from_cards'),('battle_command','open_battle_menu'),
                ('battle_menu','choose_retreat'),('retreat_confirmation','confirm_retreat'),
                ('quest_list','open_same_quest'),('support_list','select_support'),('team_confirmation','enter_quest')]:
            host.consume_native(self.r,self.nav(scene,role,dialog_kind='active_quest_retreat'))
            self.assertEqual(self.r.entry_session.state['pending']['kind'],role)
        host.consume_native(self.r,self.nav('battle_command'))
        s=self.h.state();self.assertNotEqual(old,s['quest_attempt_id']);self.assertEqual(s['used_actions'],[])
        self.assertIn('recovery_post_enter06',s)
        self.assertEqual(host.capture_context_reason(self.r),'reentry_scope_ended_reconcile_new_authority')
        self.assertTrue(s['battle_entry_handoff']['entry_effect']['effect_verified'])

    def test_ready_formal_install_lost_reply_inspect_and_production_timing(self):
        from owned_t1_recovery_loop import ensure_authority
        import recovery_auth06 as auth
        self.formal_setup();self.drive(stop_at_cursor=10);self.inspect()
        op=self.consume(self.frame(scene='battle_cards'));n=self.count()
        original=self.r.authorize_trial;calls=[]
        def lost(a):calls.append(a);original(a);raise TimeoutError('synthetic installed reply lost')
        with patch.object(self.r,'authorize_trial',side_effect=lost):
            with self.assertRaisesRegex(ValueError,'inspect_required'):ensure_authority(self.r,'recovery')
            result=ensure_authority(self.r,'recovery')
        self.assertEqual(result['status'],'installed');self.assertEqual(len(calls),1);self.assertEqual(n,self.count())
        a=self.formal_scope['local_execution']['recovery_authority']['lifecycle']
        self.assertEqual(auth.ACCEPTED_TIMING06,{})
        with self.assertRaisesRegex(ValueError,'actual_window_acceptance_missing'):
            auth.timing(a['local_timing_policy'],a['timing_basis'],self.now(),self.formal_scope['expires']['now_ms'],production=True)

    def pixel_support(self):
        # Actual original producer on stored pixels, only source/device doubled.
        raw=self.pixel_owner();self.r.mode='offline'
        self.r.begin_entry(self.nav('support_list'),initial=True)
        path=Path(__file__).parent/'evidence/b1_connection_repair_20261104/live-03/receipt.json'
        original=Path(json.loads(path.read_bytes())['frame']['original_path']).read_bytes()
        class Pixels(LifecycleFake):
            def __call__(self,args,timeout=5):
                if 'screencap' in args:self.calls.append(list(args));return original
                return super().__call__(args,timeout)
        self.fake=Pixels();self.s.runner=self.fake
        self.r.mode='production';self.ms+=10
        return self.r.capture('support-current-fixture')

    def test_ready_support_generation_real_adapter_duplicate(self):
        from execution_entry import vision_generation
        from current_t1_fields03 import plan_actions
        raw=self.pixel_support();generation=vision_generation(self.r)
        self.assertTrue(generation);vision=publication.reader(self.r);original=vision.analyze;seen=[]
        def analyze(*a,**kw):seen.append(deepcopy(kw));return original(*a,**kw)
        with patch('current_t1_adapter03._source',return_value={'synthetic_source_boundary':True}),patch.object(vision,'analyze',side_effect=analyze):
            a=publication.publish(self.r,raw,entry=True);b=publication.publish(self.r,raw,entry=True)
        self.assertEqual(a['stage'],'support');self.assertTrue(b['duplicate']);self.assertFalse(a['verified_for_execution'])
        self.assertEqual(seen[0]['list_generation'],generation)
        self.assertEqual(seen[0]['actions'],plan_actions(self.plan));self.assertEqual(len(seen[0]['actions']),12)
        envelope=json.loads((Path(self.h.b.monitor_directory)/'observation.json').read_bytes())
        self.assertEqual(envelope['fields']['scene']['value'],'support_list')
        self.assertEqual(envelope['fields']['support_list']['status'],'candidate')
        publication.close(self.r)

    def test_ready_support_generation_changes_during_actual_reader_rejected(self):
        from execution_entry import advance_vision_generation
        raw=self.pixel_support();vision=publication.reader(self.r);original=vision.analyze
        def analyze(*a,**kw):
            value=original(*a,**kw);advance_vision_generation(self.r.entry_session,'isolated-change');return value
        with patch('current_t1_adapter03._source',return_value={'synthetic_source_boundary':True}),patch.object(vision,'analyze',side_effect=analyze):
            with self.assertRaisesRegex(ValueError,'entry_list_generation_changed'):publication.publish(self.r,raw,entry=True)
        self.assertFalse((Path(self.h.b.monitor_directory)/'observation.json').exists());publication.close(self.r)

    def test_ready_recovery_route_uses_restore_not_inspect(self):
        op=self.recovery_attack();host.consume_native(self.r,self.negative(op));host.capture_context_reason(self.r)
        raw=self.r.capture('recovery-route-fixture');self.r.mode='production'
        vision=publication.reader(self.r);original=vision.analyze;seen=[]
        def analyze(*a,**kw):seen.append(deepcopy(kw));return original(*a,**kw)
        with patch('current_t1_adapter03._source',return_value={'synthetic_source_boundary':True}),patch.object(vision,'analyze',side_effect=analyze):
            value=self.r.project_current_battle_frame(raw)
        self.assertEqual(value['status'],'blocked');self.assertEqual(value['publication']['stage'],'recovery')
        self.assertIsNone(value['publication']['inspect_operation_id']);self.assertEqual(len(seen[0]['actions']),12)
        self.assertFalse(value['publication']['verified_for_execution']);self.r.mode='offline';publication.close(self.r)

    def test_ready_recovery_history_wrong_device_refused(self):
        self.test_ready_formal_recovery_host_continue_commit()
        from execution_trial import check
        check(self.r,'card_1',self.plan['turns'][0]['groups'][1]['group_id'])
        with self.h.b.store.transaction() as db:
            s=self.h.b.store.state(db);s['lifecycle_history06'][0]['rebound_device']['android_boot_id']='foreign'
            self.h.b.store.save(db,s)
        with self.assertRaisesRegex(ValueError,'history_identity_changed'):check(self.r,'card_1')

    def test_ready_entry_route_original_pending_after_scene(self):
        self.r.begin_entry(self.nav('support_list'),initial=True)
        self.assertEqual(publication.route(self.r,self.h.state(),entry=True),('support',None))
        a=self.r.observe_entry(self.nav('support_list','select_support'))['action'];self.r.dispatch_entry(a['action_id'])
        self.assertEqual(publication.route(self.r,self.h.state(),entry=True),('team',None))
        a=self.r.observe_entry(self.nav('team_confirmation','enter_quest'))['action'];self.r.dispatch_entry(a['action_id'])
        self.assertEqual(publication.route(self.r,self.h.state(),entry=True),('battle',None))

    def test_ready_host_support_keeps_entry_projection_separate(self):
        raw=self.pixel_support();sentinel={'accepted_entry_seam':'test-only'}
        # New producer is real code/pixels; only the old accepted entry visual
        # projection is a seam, to prove candidates do not overwrite its fields.
        with patch('current_t1_adapter03._source',return_value={'synthetic_source_boundary':True}),patch.object(host,'load_native_support',
                return_value=(lambda *a,**kw:sentinel,object(),dict(code_sha256='fixture',assets_sha256='fixture'))):
            result=host.project_support(self.r,raw,'mumu_native_rgba_v1',{})
        self.assertIs(result,sentinel)
        envelope=json.loads((Path(self.h.b.monitor_directory)/'observation.json').read_bytes())
        self.assertEqual(envelope['fields']['support_list']['status'],'candidate')
        self.assertEqual(self.r.native_publications,{})
        publication.close(self.r)

    def test_ready_no_entry_generation_is_diagnostic(self):
        raw=self.pixel_owner()
        with patch('current_t1_adapter03._source',return_value={'synthetic_source_boundary':True}):
            receipt=publication.publish(self.r,raw,entry=True)
        envelope=json.loads((Path(self.h.b.monitor_directory)/'observation.json').read_bytes())
        self.assertEqual(receipt['stage'],'support')
        self.assertEqual(envelope['fields']['support_list']['status'],'unknown')
        self.assertFalse(receipt['verified_for_execution']);publication.close(self.r)

    def test_ready_wrong_collector_before_close_dispatch_is_blocked(self):
        op=self.recovery_attack();f=self.negative(op)
        with self.h.b.store.transaction() as db:
            s=self.h.b.store.state(db);s['collector_binding']['identity']['generation']+=10
            self.h.b.store.save(db,s)
        before=len(self.fake.calls)
        result=host.consume_native(self.r,f)
        self.assertEqual(result['stage'],'local_recovery_observation')
        self.assertEqual(self.h.state()['t1_lifecycle_trial']['used'],dict(close=0,launch=0))
        self.assertFalse(any('control' in c for c in self.fake.calls[before:]))
        self.assertIn('recovery_collector_owner_changed',json.dumps(result))
