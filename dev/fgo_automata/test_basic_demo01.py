"""No native visual acceptance: explicit pixel/device leaf fixtures only."""
from copy import deepcopy
import json
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import test_execution_t1_v2 as original
from turn_plan import load_plan
from execution_handoff import build_request
from execution_plan import PlanBridge,plan_preflight
from execution_native import route_for
from support_policy import freeze_support,match_support

PLAN=Path(__file__).parent/'plans/bbc-basic-np-np-q-20261105.draft.json'
OUT=None

class BasicTests(unittest.TestCase):
    setUp=original.T1V2Tests.setUp
    now=original.T1V2Tests.now
    session=original.T1V2Tests.session
    bind=original.T1V2Tests.bind
    request=original.T1V2Tests.request
    dispatch=original.T1V2Tests.dispatch
    gate=original.T1V2Tests.gate

    def build(self):
        self.fake=original.LifecycleFake();self.fake.size=(320,180)
        self.s=self.session();self.s.connect()
        self.plan=load_plan(PLAN)
        scope=original.scope_for(self.plan)
        if getattr(self,'service_trial',False):
            from task_service import TaskService
            self.service=TaskService(self.root/'service')
            checked=self.service.preflight(PLAN,scope)
            budget=dict(max_inputs=24,timeout_ms=60000,close=0,launch=0,entries=1,retreats=0,
                support_refreshes=0,ap=40,refills=0,quartz=0,command_spells=0)
            task=self.service.start_t1_trial(PLAN,scope,checked['binding'],'fixture-basic-trial',budget)
            self.tid=task['task_id'];bridge=self.service._bridge(self.tid)
            # Same original 06 trial shape, with ONLY its isolated execution
            # Store marked fake-only so the injected transport can never be live.
            with bridge.store.transaction() as db:
                state=bridge.store.state(db);state['mode']='offline_fake_only';bridge.store.save(db,state)
        else:
            bridge=PlanBridge(self.root/'bridge',clock=lambda:0);bridge.initialize_plan(self.plan,scope)
        def state():
            with bridge.store.connect() as db:return bridge.store.state(db)
        self.h=SimpleNamespace(b=bridge,state=state,plan=self.plan)
        self.r=original.OwnedRuntime(bridge,self.s,scope,mode='offline')
        self.sequence=0;self.colors=getattr(self,'test_colors','QABAA');self.bind()
        if getattr(self,'service_trial',False):self.setup_grants()
        return self.r

    def setup_grants(self):
        from task_bootstrap import scope_template,prepare_local_grants,validate_scope
        from owned_task_loop import setup
        import jsonschema
        import sys
        sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'tools'))
        from run_basic_demo01 import execution_scope
        from task_schemas import OWNER_SCOPE
        with patch('task_bootstrap.read_clock',side_effect=self.now):scope=scope_template(self.service,self.tid)
        now=self.now();scope.update(issued=now,expires=dict(now,now_ms=self.ms+50000),permission='supervised_t1_local',
            operator='offline-fixture',user_authorization_ref='SYNTHETIC-not-live-authorization',max_frames=50)
        scope['device_config']['install']=str(self.root)
        self.service.select_support_policy(self.tid,'fixture-policy','strict',dict(kind='current_user_choice',
            text='SYNTHETIC strict basic',reference='fixture-only',run_generation=0),{},now,scope['expires'])
        leaves=execution_scope(self.plan,dict(request_id='fixture-policy'),
            dict(authorization_id='offline-unused-normal-entry'),self.service.family_budget(self.tid)['remaining'])['trial']['leaf_limits']
        scope['local_execution']=dict(support_policy=dict(schema='automata-run-support-reference06-1',request_id='fixture-policy'),
            trial=dict(max_inputs=24,leaf_limits=leaves,
                costs=dict(ap=40,entries=1,retreats=0,refills=0,quartz=0,command_spells=0),action_refs=self.event['action_refs'],
                initial_scene='support_list',stop_at=dict(kind='scope_success')),
            lifecycle=dict(close=0,launch=0,failure_branch='either',stop_at='reconciled'),
            entry=dict(quest_label='fixture selected quest',entry_mode='player_selected_initial',region='JP',allow_apples=False),
            ap_amendment_id=None,stop_at='battle_settlement_stop_no_repeat')
        validate_scope(self.service,self.tid,scope,self.now())
        jsonschema.validate(scope,OWNER_SCOPE)
        grants=prepare_local_grants(self.service,self.tid,self.r,scope);setup(self.r,grants)
        self.assertIsNone(grants['temporary_support']);self.assertFalse(self.h.state().get('t1_lifecycle_trial'))
        directory=self.root/'monitor';directory.mkdir();self.h.b.monitor_directory=str(directory)
        self.h.b.bind_monitor(dict(collector_id='fixture',capture_session_id=self.s.session_id,
            device_session_id=self.s.session_id,generation=self.r.generation))
        self.scope06=scope

    def test_request_and_preflight(self):
        p=load_plan(PLAN);r=build_request(p,original.scope_for(p))
        self.assertNotIn('same_turn_restore',r['required_capabilities'])
        self.assertNotIn('critical_and_break_monitor',r['required_capabilities'])
        self.assertNotIn('quest_retreat_and_reentry',r['required_capabilities'])
        result=plan_preflight(p,r['requested_scope'])
        self.assertEqual(result['status'],'offline_ready',result['diagnostics'])

    def test_special_option_route(self):
        a=load_plan(PLAN)['turns'][0]['regular_actions'][5]
        self.assertEqual(route_for(dict(kind='skill',semantic=a),dict(skill_confirmation=False,special_option=True)),['skill','special_option'])

    def test_team_candidate_uses_actual_front_and_borrowed_Lilith_not_Alice_support(self):
        from test_execution_entry_trial import EntryTrialTests
        from team_navigation03_v1 import bind_observed_party,selection_continuity
        self.build();self.good=lambda:EntryTrialTests.good(self)
        self.nav=lambda *a,**kw:EntryTrialTests.nav(self,*a,**kw)
        self.r.begin_entry(self.nav('support_list'),initial=True)
        a=self.r.observe_entry(self.nav('support_list','select_support'))['action']
        self.r.dispatch_entry(a['action_id'])
        rows=[dict(slot=i+1,atlas_id=m['data_ref']['svt_id'],support=m['is_support']) for i,m in enumerate(self.plan['party'])]
        rows += [dict(slot=i,atlas_id=None,support=None) for i in (4,5,6)]
        report=dict(slots=rows,frame_sha256='fixture-current-Team')
        self.assertEqual(len(bind_observed_party(report,self.plan)['party']),3)
        self.assertIsNone(selection_continuity(report,self.r.entry_session)['selected_support'])
        # The real offline transport correctly records actual_device_dispatch=False.
        # Separate source-receipt fixture tests the native candidate join only;
        # it is never installed in the runtime Store or an acceptance registry.
        receipt_root=self.root/'source-receipt-fixture';receipt_root.mkdir()
        events=[json.loads(line) for line in (self.r.entry_session.directory/'events.jsonl').read_text(encoding='utf8').splitlines()]
        for event in events:
            if event.get('event')=='dispatch_returned_effect_unverified':
                event['receipt'].update(actual_device_dispatch=True,evidence_kind='explicit_isolated_source_leaf_fixture')
        (receipt_root/'events.jsonl').write_text('\n'.join(json.dumps(e) for e in events),encoding='utf8')
        entry=SimpleNamespace(state=deepcopy(self.r.entry_session.state),directory=receipt_root)
        joined=selection_continuity(report,entry)
        self.assertEqual(joined['selected_support']['values']['servant_id'],405900)
        self.assertIsNone(joined['selected_support']['values']['class_name'])
        self.assertEqual(match_support(freeze_support(self.plan),joined['selected_support'])['status'],'unknown')
        bad=deepcopy(report);bad['slots'][2]['atlas_id']=205400
        self.assertIsNone(selection_continuity(bad,entry)['selected_support'])
        bad=deepcopy(report);bad['slots'][1]['atlas_id']=None
        self.assertIsNone(bind_observed_party(bad,self.plan)['party'])

    def test_strict_support(self):
        frozen=freeze_support(load_plan(PLAN))
        row=dict(row_id='one',candidate_id='fixture-track',selectable=True,
            values={k:r['value'] for k,r in frozen['conditions'].items() if r['mode']=='eq'},
            field_evidence_ids={k:'same-row:'+k for k,r in frozen['conditions'].items() if r['mode']=='eq'},
            id_namespaces=frozen['id_namespaces'])
        self.assertEqual(match_support(frozen,row)['status'],'match')
        for k,v in [('class_name','archer'),('craft_essence_id',9402100),('mlb',False),('relation','stranger')]:
            bad=deepcopy(row);bad['values'][k]=v
            self.assertNotEqual(match_support(frozen,bad)['status'],'match')
        for k in row['values']:
            bad=deepcopy(row);bad['values'][k]=None
            self.assertEqual(match_support(frozen,bad)['status'],'unknown')

    def test_public_initial_support_team_entry_no_recovery(self):
        from test_execution_entry_trial import EntryTrialTests
        from owned_task_loop import capture_context_reason,consume_native
        self.build();self.fake.size=(2560,1440)
        self.good=lambda:EntryTrialTests.good(self)
        self.nav=lambda *a,**kw:EntryTrialTests.nav(self,*a,**kw)
        if not getattr(self,'service_trial',False):
            d=EntryTrialTests.declaration(self);d['allow_apples']=False
            self.r.declare_entry(d)
        old=self.r.task_binding['quest_attempt_id']
        self.r.begin_entry(self.nav('support_list',quest_identity=None),initial=True)
        e=self.r.entry_session
        self.assertFalse(e.state['contract']['settings']['enabled'])
        out=self.r.observe_entry(self.nav('support_list','select_support',quest_identity=None))
        self.assertEqual(out['action']['kind'],'select_support')
        self.r.dispatch_entry(out['action']['action_id'])
        out=self.r.observe_entry(self.nav('team_confirmation','enter_quest',quest_identity=None))
        self.assertEqual(out['action']['kind'],'enter_quest')
        self.r.dispatch_entry(out['action']['action_id'])
        f=self.nav('battle_command');projection=deepcopy(f);projection['scene']='battle_attack_marker'
        projection['controls']=[dict(role='inspect_cards',binding={'purpose':'card_gate'},
            frame_id=f['frame_id'],enabled=True,evidence_id='fixture-layout',rect=[10,20,30,40])]
        projection['field_evidence'].update(scene=f['frame_id'],controls=f['frame_id'])
        f['battle_rebind_projection']=projection
        self.r.observe_entry(f)
        self.assertNotEqual(self.r.task_binding['quest_attempt_id'],old)
        self.assertEqual((e.state['entry_count'],e.state['retreat_count'],e.state['reentry_count']),(1,0,0))
        self.assertEqual(sum('tap' in c for c in self.fake.calls),2)
        self.assertIsNone(self.r.event);self.assertEqual(self.h.state()['cursor'],0)
        self.assertNotIn('t1_recovery',self.h.state())
        if OUT:(OUT/'initial-entry-state.json').write_text(json.dumps(self.h.state(),ensure_ascii=False,indent=2),encoding='utf8')
        self.assertIsNone(capture_context_reason(self.r))
        self.assertEqual(self.r.call('rebind_after_entry')['result']['status'],'rebound')
        self.run_skills()
        op=self.dispatch(self.request('inspect_cards'));self.r.check_effect(op['operation_id'],self.effect(op))
        op=consume_native(self.r,self.frame(scene='battle_cards'))['result']
        while op['status']!='returned':op=consume_native(self.r,self.frame(op))['result']
        self.assertEqual(consume_native(self.r,self.effect(op))['result']['phase'],'succeeded')
        self.assertEqual(sum('tap' in c for c in self.fake.calls),19)
        if OUT:(OUT/'entry-through-settlement-state.json').write_text(json.dumps(self.h.state(),ensure_ascii=False,indent=2),encoding='utf8')

    def test_06_entry_grant_transfer_keeps_special_option_and_never_lifecycle(self):
        self.service_trial=True;self.test_card_owner='member3';self.test_colors='BABQA'
        self.test_public_initial_support_team_entry_no_recovery()
        state=self.h.state();self.assertEqual(state['entry_trial_transfer06']['status'],'installed')
        grant=state['supervised_trial']['authorization']
        self.assertEqual(grant['leaf_limits']['special_option'],1)
        self.assertNotIn('enter_quest',grant['leaf_limits']);self.assertNotIn('recovery_continue',grant['leaf_limits'])
        self.assertEqual(state['completed_trial']['used'],2)
        self.assertEqual(grant['max_inputs'],22)
        self.assertFalse(state.get('t1_lifecycle_trial'));self.assertEqual(state['cursor'],8)
        if OUT:
            import shutil
            shutil.copytree(self.h.b.store.directory,OUT/'06-transfer-store')
            (OUT/'06-transfer-final-state.json').write_text(json.dumps(state,ensure_ascii=False,indent=2),encoding='utf8')
            (OUT/'06-scope-fixture.json').write_text(json.dumps(self.scope06,ensure_ascii=False,indent=2),encoding='utf8')
            (OUT/'06-transport-fixture.json').write_text(json.dumps(dict(real_inputs=0,synthetic_inputs=19,
                commands=self.fake.calls),ensure_ascii=False,indent=2),encoding='utf8')

    def frame(self,op=None,scene='battle_attack_marker',changes=None):
        f=original.T1V2Tests.frame(self,None,scene,changes)
        if hasattr(self,'test_card_owner'):
            for c in f['cards']:c['owner']=self.test_card_owner
        f['np_cards']={m:dict(owner=m,slot=slot,selectable=True,entity_id='fixture-np-'+m,
            frame_id=f['frame_id'],order=0) for m,slot in f['front'].items()}
        if not op:return f
        # Same original runtime capture and clock, explicit visual leaf fixture.
        f['operation_id']=op['operation_id']
        a=op['action'];steps=op.get('native_steps',[])
        f['input_profile']['special_option']=bool(a.get('semantic',{}).get('editor_special_option')) if isinstance(a.get('semantic'),dict) else False
        route=op.get('native_route') or route_for(a,f['input_profile'])
        if not op.get('native_route') and op.get('attack_origin_scene')=='battle_cards':route=route[1:]
        if len(steps)<len(route):
            role=route[len(steps)];f['scene']=original.SCENES[role]
            if role=='skill' and a['semantic']['actor_ref']=='master':f['scene']='master_menu'
            f['selected_entities']=[x['binding']['entity_id'] for x in steps if x['role'].startswith('card_')]
            if role=='special_option':
                f['special_options']={a['source_action_id']:dict(option='不付与即死',selectable=True,frame_id=f['frame_id'],evidence_id='fixture-option-label')}
            bind=original.binding_for(op,role,f)
            f['controls']=[dict(role=role,binding=bind,frame_id=f['frame_id'],enabled=True,evidence_id='fixture-control',rect=[10,20,30,40])]
        if steps:f['previous_step_effect']=dict(step_id=steps[-1]['step_id'],frame_id=f['frame_id'],confirmed=True,evidence_id='fixture-return-effect')
        return f

    def effect(self,op):
        f=original.T1V2Tests.effect(self,op)
        option=op['action'].get('semantic',{}).get('editor_special_option') if isinstance(op['action'].get('semantic'),dict) else None
        if option:f['option_effects']={op['action']['source_action_id']:dict(option=option,frame_id=f['frame_id'],evidence_id='fixture-option-effect')}
        if op['action']['kind']=='attack':
            f['attack_result'].update(actual_critical=[None]*3,break_observed=None,extra_finished=None,
                battle_finished=True,settlement_observed=True,played_card_entities=None)
            f['scene']='quest_reward'
        return f

    def run_skills(self):
        from owned_task_loop import consume_native
        self.gate()
        for i,a in enumerate(self.plan['turns'][0]['regular_actions']):
            f=self.frame();f['input_profile']['special_option']=bool(a.get('editor_special_option'))
            op=consume_native(self.r,f)['result']
            self.assertEqual(op['action']['source_action_id'],a['action_id'])
            while op['status']!='returned':op=consume_native(self.r,self.frame(op))['result']
            f=self.effect(op);r=consume_native(self.r,f)['result']
            self.assertEqual(r['cursor'],i+1)
            self.assertEqual(self.r.check_effect(op['operation_id'],f),r)

    def test_public_eight_skills_np_np_q_settlement_stop(self):
        from owned_task_loop import consume_native
        self.build();self.run_skills()
        op=self.dispatch(self.request('inspect_cards'));self.r.check_effect(op['operation_id'],self.effect(op))
        op=consume_native(self.r,self.frame(scene='battle_cards'))['result']
        while op['status']!='returned':op=consume_native(self.r,self.frame(op))['result']
        self.assertEqual(op['native_route'],['card_1','card_2','card_3'])
        self.assertEqual([s['binding']['kind'] for s in op['native_steps']],['np','np','normal'])
        self.assertEqual([s['binding']['owner'] for s in op['native_steps']],['member1','member3','member2'])
        self.assertEqual(op['native_steps'][2]['binding']['color'],'Q')
        moving=self.frame(op,scene='battle_animation');moving['field_evidence']['scene']=moving['frame_id']
        before=self.h.state();self.ms+=2000
        self.assertEqual(consume_native(self.r,moving)['status'],'awaiting_observed_animation_end')
        self.assertEqual(self.h.state(),before)
        r=consume_native(self.r,self.effect(op))['result']
        self.assertEqual(r['phase'],'succeeded');self.assertEqual(self.h.state()['cursor'],8)
        self.assertNotIn('t1_recovery',self.h.state())
        self.assertEqual(self.h.state()['used_actions'],[a['action_id'] for a in self.plan['turns'][0]['regular_actions']])
        self.assertEqual(self.h.state()['native_v2_dispatches'],17)
        self.assertEqual(consume_native(self.r,{})['status'],'settlement_observed_stop')
        if OUT:
            import shutil
            shutil.copytree(self.h.b.store.directory,OUT/'eight-actions-store')
            (OUT/'eight-actions-state.json').write_text(json.dumps(self.h.state(),ensure_ascii=False,indent=2),encoding='utf8')
            (OUT/'attack-operation.json').write_text(json.dumps(op,ensure_ascii=False,indent=2),encoding='utf8')

    def test_missing_q_pauses_without_reentry(self):
        self.build();self.colors='BABAA'
        op=self.dispatch(self.request('inspect_cards'));r=self.r.check_effect(op['operation_id'],self.effect(op))
        self.assertEqual(r['phase'],'paused');self.assertEqual(self.h.state()['reason'],'plan_pause_missing_cards')
        self.assertEqual(self.h.state()['cursor'],0);self.assertFalse(self.h.state()['used_actions'])

    def test_05_load_06_request_binds_same_plan_without_starting_owner(self):
        import os
        from editor_service import review
        from task_service import TaskService
        directory=self.root/'editor';directory.mkdir()
        with patch.dict(os.environ,CHALDEA_TASK_ROOT=str(self.root/'service')):
            report=review(str(PLAN),1,1,directory)
        self.assertIn('GeneralPlanService.preflight',report['actual_calls'])
        self.assertEqual(report['binding']['plan_id'],load_plan(PLAN)['plan_id'])
        service=TaskService(self.root/'service',clock=lambda:0)
        p=load_plan(PLAN);scope=original.scope_for(p)
        checked=service.preflight(PLAN,scope)
        row=service.start_task(PLAN,scope,checked['binding'],'fixture-basic',device_id='offline:basic-demo',mode='offline')
        self.assertTrue(row['task_created'])
        b=PlanBridge(service.path(row['task_id']),clock=lambda:0)
        self.assertEqual(b.load_plan_snapshot()['handoff']['plan'],p)
        self.assertFalse(b.get_state()['game_actions'])

    def test_wrong_target_option_unknown_effect_do_not_commit(self):
        self.build();self.gate()
        for index in range(6):
            op=self.dispatch(self.request())
            if index in (2,5):
                f=self.effect(op);aid=op['action']['source_action_id']
                if index==2:f['target_effects'][aid]['member']='member3'
                else:f['option_effects'][aid]['option']='付与即死'
                with self.assertRaisesRegex(ValueError,'effect_unproven'):self.r.check_effect(op['operation_id'],f)
                self.assertEqual(self.h.state()['cursor'],index)
                unknown=self.effect(op);unknown['cooldowns'][aid]=None
                with self.assertRaisesRegex(ValueError,'cooldown'):self.r.check_effect(op['operation_id'],unknown)
            self.r.check_effect(op['operation_id'],self.effect(op))

    def test_np_unavailable_and_duplicate_selection_block_before_first_card(self):
        self.build();self.run_skills()
        op=self.dispatch(self.request('inspect_cards'));self.r.check_effect(op['operation_id'],self.effect(op))
        op=self.request(scene='battle_cards');count=self.h.state()['native_v2_dispatches']
        for defect in ('charge','seal','owner','duplicate','selected','page'):
            f=self.frame(op)
            if defect=='charge':f['np']['member3']=99
            if defect=='seal':f['np_cards']['member3']['selectable']=False
            if defect=='owner':f['np_cards']['member3']['owner']='member1'
            if defect=='duplicate':f['np_cards']['member3']['entity_id']=f['np_cards']['member1']['entity_id']
            if defect=='selected':f['selected_entities']=['old-selection']
            if defect=='page':f['scene']='battle_attack_marker'
            with self.assertRaises(ValueError,msg=defect):self.r.native_step(f)
            self.assertEqual(self.h.state()['native_v2_dispatches'],count)

    def test_unknown_hand_and_stop_no_input(self):
        self.build()
        op=self.dispatch(self.request('inspect_cards'));f=self.effect(op);f['cards'][0]['owner']=None
        r=self.r.check_effect(op['operation_id'],f)
        self.assertEqual(r['phase'],'paused');self.assertEqual(self.h.state()['cursor'],0)

    def test_four_leaf_route_and_settlement_unknown_pauses(self):
        self.test_card_owner='member1';self.test_colors='BABAQ'
        self.build();self.run_skills();self.gate()
        op=self.dispatch(self.request())
        self.assertEqual(op['native_route'],['attack_open','card_1','card_2','card_3'])
        self.assertEqual(op['action']['group_id'],'basic-q-member1');self.assertEqual(op['action']['slots'],[1,3,5])
        f=self.effect(op);f['attack_result']['settlement_observed']=None
        result=self.r.check_effect(op['operation_id'],f)
        self.assertEqual(result['phase'],'paused');self.assertEqual(result['outcome'],'unknown')
        self.assertNotIn('t1_recovery',self.h.state());self.assertEqual(self.h.state()['cursor'],8)

    def test_skills_cannot_reuse_expired_card_time_but_initial_gate_is_fact(self):
        self.build();self.gate();self.ms+=5000
        op=self.dispatch(self.request());self.r.check_effect(op['operation_id'],self.effect(op))
        self.assertEqual(self.h.state()['cursor'],1)
        self.assertIsNone(self.h.state()['native_v2_snapshot'])

    def test_UI_displays_special_option_without_rewriting_plan(self):
        from plan_editor import PlanEditor
        p=load_plan(PLAN);view=SimpleNamespace(plan=p,index=0,member_names=lambda:{m['party_member_id']:m['display_name'] for m in p['party']})
        self.assertIn('不付与即死',PlanEditor.describe_action(view,p['turns'][0]['regular_actions'][5]))


    def test_timeout_lost_reply_stop_and_expired_frame_do_not_repeat(self):
        self.build();self.gate();op=self.request()
        stale=self.frame(op);self.ms+=5001
        with self.assertRaisesRegex(original.DeviceError,'expired'):self.r.native_step(stale)
        count=self.h.state()['native_v2_dispatches']
        def lost():raise TimeoutError('fixture input may have happened')
        self.fake.on_tap=lost
        op=self.r.native_step(self.frame(op));self.assertEqual(op['status'],'uncertain')
        self.assertEqual(self.h.state()['native_v2_dispatches'],count+1)
        with self.assertRaises((ValueError,original.DeviceError)):self.r.native_step(stale)
        self.assertEqual(self.h.state()['cursor'],0)
        self.r.stop();self.assertTrue((self.h.b.store.directory/'STOP').exists())

    def test_saved_step_observe_policy_only_basic_and_every_input_needs_new_frame(self):
        from plan_semantics import frame_max_age_ms
        self.assertEqual(frame_max_age_ms(load_plan(original.T1)),1500)
        p=load_plan(PLAN);self.assertEqual(frame_max_age_ms(p),5000)
        bad=deepcopy(p);bad['turns'][0]['result_requirements']['require_break']=True
        with self.assertRaisesRegex(ValueError,'no_timed_failure'):frame_max_age_ms(bad)
        self.build();self.gate();op=self.request();f=self.frame(op)
        started=deepcopy(f['owned_frame']['capture_started']);self.ms+=2422
        result=self.r.native_step(f);self.assertEqual(result['status'],'returned')
        self.assertEqual(f['owned_frame']['capture_started'],started)
        with self.assertRaises((ValueError,original.DeviceError)):self.r.native_step(f)
        current=self.effect(result);self.r.check_effect(result['operation_id'],current)
        self.assertEqual(self.h.state()['cursor'],1)

    def test_original_T1_owner_still_rejects_1501ms(self):
        x=original.T1V2Tests();x.setUp();self.addCleanup(x.doCleanups);x.build()
        op=x.request('inspect_cards');f=x.frame(op);x.ms+=1501
        with self.assertRaisesRegex(original.DeviceError,'expired'):x.r.native_step(f)
        self.assertEqual(x.h.state().get('native_v2_dispatches',0),0)

class FieldTests(unittest.TestCase):
    def test_original_entry_host_projects_declared_three_or_six_only(self):
        from test_entry_battle_consumer01 import EntryBattleConsumerTests
        from execution_pages import digest
        for path in (PLAN,original.T1):
            case=EntryBattleConsumerTests();case.fixture();plan=load_plan(path)
            case.state['handoff']=dict(plan=plan)
            baseline=case.state['entry_effect_baselines']['OFFLINE-enter']
            party=[dict(party_member_id=m['party_member_id'],slot=m['initial_slot'],svt_id=m['data_ref']['svt_id']) for m in plan['party']]
            baseline['payload']['observation']['party']=party;baseline['sha256']=digest(baseline['payload'])
            proof=case.value['party_continuity'];proof['party_slots']={m['party_member_id']:m['slot'] for m in party}
            proof['source_team_report']['slots']=[dict(slot=m['slot'],atlas_id=m['svt_id']) for m in party]
            # Only this narrow host projection fixture uses an original mock
            # context. The full entry/rebind/execution test uses DeviceSession.
            with patch('current_t1_publication01.publish',return_value=dict(status='fixture-unaccepted')):
                out=case.invoke()
                self.assertEqual(out['party'],party)
                self.assertFalse(out['production_accepted'])
                proof['party_slots'].pop(party[-1]['party_member_id'])
                with self.assertRaisesRegex(ValueError,'party_changed'):case.invoke()

    def pixel(self):
        from test_t1_gap03 import frame
        p=load_plan(PLAN);party={m['party_member_id']:m['initial_slot'] for m in p['party']}
        v={'scene':'battle_cards','cards.complete':True,'cards.selection_complete':True}
        ids={m['initial_slot']:m['data_ref']['svt_id'] for m in p['party']}
        for slot in (1,2,3):
            v.update({f'ally.{slot}.atlas_id':ids[slot],f'ally.{slot}.np':100,
                f'np_card.{slot}.atlas_id':ids[slot],f'np_card.{slot}.enabled':True,
                f'np_card.{slot}.sealed':False,f'np_card.{slot}.order':0,f'np_card.{slot}.control':True})
        for slot,c in enumerate('QABAA',1):
            v.update({f'card.{slot}.atlas_id':ids[2],f'card.{slot}.color':c,f'card.{slot}.order':0,
                f'card.{slot}.enabled':True,f'card.{slot}.disabled':False,f'card.{slot}.control':True})
        f=frame('basic-pixels',1000,v)
        for key,e in f['evidence'].items():e.update(evidence_id='fixture-'+key,roi_original_xyxy=[10,20,30,40])
        return p,party,f

    def test_original_producer_np_projection_and_binder_keeps_types_and_epoch(self):
        from current_t1_fields03 import put,check_pins
        from current_t1_native03 import calibrated_projection
        from contract_v2 import ENVELOPE_V2
        from observation_contract import validate_shape,inspect_envelope,ACCEPTED_VISUAL_SOURCES
        from entity_binding import bind_entities
        from native_observation import project_native
        from test_current_t1_fields03 import fixture
        p,party,pixel=self.pixel();values,_=calibrated_projection(pixel,party,p['party'],p['turns'][0]['regular_actions'])
        values['party_slots']=party
        r,f,s,h,clock=fixture(OUT/'field-chain')
        h['frame'].update(frame_id=pixel['frame_id'],sha256=pixel['frame_sha256'])
        packet=dict(frame=h['frame'],resources_sha256='9'*64,fields={},reasons={})
        for name in ENVELOPE_V2['properties']['fields']['properties']:packet['fields'][name]=dict(status='unknown',value=None,evidence=[],verified_by=None)
        for k,v in values.items():put(packet,k,v,'explicit_fixture_optical_leaf')
        e=dict(h,schema_version='automata-observation-envelope-2',producer=dict(module='03',producer_id='fixture-basic',adapter_sha256='7'*64),fields=packet['fields'])
        validate_shape(e,ENVELOPE_V2)
        # Local test-only registry argument. Production registry is unchanged.
        registry_before=deepcopy(ACCEPTED_VISUAL_SOURCES)
        review=inspect_envelope(e,h['binding'],{k:h['lifecycle'][k] for k in ('collector_id','capture_session_id','generation','device_session_id')},clock)
        self.assertFalse(any(v is not None for v in review['verified_fields'].values()))
        # Simulate ONLY independent field verification, then the real binder and projector.
        review.update(fresh=True,verified_fields=values,publication_sha256='8'*64,candidate=e,
            field_review={k:dict(status='verified',evidence=packet['fields'][k]['evidence']) for k in values})
        bound=bind_entities(e,review)
        projected=project_native(review,None,bound)
        self.assertEqual(projected['selected_entities'],[])
        self.assertTrue(projected['np_cards']['member1']['entity_id'].startswith('np-'))
        self.assertNotEqual(projected['np_cards']['member1']['entity_id'],projected['cards'][0]['entity_id'])
        self.assertEqual(len(projected['controls']),8)
        again=bind_entities(e,review,bound['book']);self.assertEqual(again['np_cards'],bound['np_cards'])
        other=deepcopy(e);other['binding']['card_generation']+=1
        self.assertNotEqual(bind_entities(other,review,bound['book'])['np_cards']['member1']['entity_id'],bound['np_cards']['member1']['entity_id'])
        self.assertEqual(ACCEPTED_VISUAL_SOURCES,registry_before);check_pins()
        (OUT/'field-projection.json').write_text(json.dumps(dict(candidate=e,projection=projected,evidence_kind='synthetic_verifier_leaf_not_native_acceptance'),ensure_ascii=False,indent=2),encoding='utf8')

    def test_saved_desktop_video_frame_never_native(self):
        from current_t1_fields03 import CurrentT1Fields03
        p=load_plan(PLAN)
        image=Path(__file__).parents[2]/'docs/reviews/2026-11-05-bbc-basic-video/frame-01440.png'
        with CurrentT1Fields03(damage=False) as reader:
            result=reader.analyze(image,frame_id='historical-video-only',stage='skill',roster=p['party'],context={},actions=p['turns'][0]['regular_actions'],plan=p)
        self.assertEqual(result['status'],'unsupported')
        self.assertEqual(result['reason'],'exact_native_geometry_required_no_reference_video_stretch')
        (OUT/'video-replay.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf8')

    def test_terminal_pixels_do_not_claim_skipped_hits_or_need_Extra_Break(self):
        from test_t1_gap03 import frame,op
        from t1_event_evidence03 import basic_attack_result,card_page_ack
        before=frame('before',10,{'scene':'battle_cards'});after=frame('after',100,{'scene':'quest_reward','settlement.visible':True})
        finish=frame('finish',80,{'scene':'battle_animation','battle.finished':True})
        action=dict(kind='attack',group_id='basic-q-member2',slots=[1,3,1],semantic=load_plan(PLAN)['turns'][0]['groups'][1]['attack_sequence'])
        operation=op(before,['card_1','card_2','card_3'],[11,21,31],['before','second','third'],action)
        operation.update(status='returned',attack_origin_scene='battle_cards',attack_inspection_id='original-inspect',
            native_timing=dict(created_ms=10,deadline_ms=120010))
        for step,kind,owner,slot in zip(operation['native_steps'],['np','np','normal'],['member1','member3','member2'],[1,3,1]):
            step['binding']=dict(kind=kind,owner=owner,slot=slot,entity_id='fixture-'+kind+owner)
        after['operation_id']=finish['operation_id']=operation['operation_id']
        result=basic_attack_result(before,after,operation,history=[finish])
        self.assertFalse(result['reasons']);self.assertIsNone(result['played_attacks'])
        self.assertEqual(result['fields']['attack_result']['actual_critical'],[None]*3)
        bad=deepcopy(after);bad['values']['settlement.visible']=None
        self.assertFalse(basic_attack_result(before,bad,operation,history=[finish])['fields'])
        self.assertFalse(basic_attack_result(before,after,operation)['fields'])
        bad=deepcopy(after);bad['values']['scene']='battle_cards'
        self.assertFalse(basic_attack_result(before,bad,operation,history=[finish])['fields'])
        partial=deepcopy(operation);partial['status']='dispatched';partial['native_steps']=partial['native_steps'][:1]
        page=frame('page',20,{'scene':'battle_cards'})
        selected=[dict(kind='np',owner='member1',slot=1)]
        self.assertTrue(card_page_ack(before,page,partial,selected)['fields'])
        self.assertFalse(card_page_ack(before,page,partial,[])['fields'])
        bad=deepcopy(partial);bad['native_steps'][0]['status']='uncertain'
        self.assertFalse(card_page_ack(before,page,bad,selected)['fields'])

    def test_front_three_not_guessed_rear_and_options_keep_unknown(self):
        from current_t1_fields03 import observed_members
        from current_t1_native03 import calibrated_projection
        p,party,pixel=self.pixel();rows=[dict(slot=m['initial_slot'],atlas_id=m['data_ref']['svt_id']) for m in p['party']]
        self.assertEqual(observed_members(rows,p['party']),party)
        rows[-1]['atlas_id']=None;self.assertIsNone(observed_members(rows,p['party']))
        pixel['values']['np_card.3.sealed']=None
        result,_=calibrated_projection(pixel,party,p['party'],p['turns'][0]['regular_actions'])
        self.assertIsNone(result['np_cards']['member3']['selectable'])
        self.assertNotIn('special_options',result)

    def test_actual_reader_and_continuity_recompute_with_optical_leaves_only(self):
        from PIL import Image
        from current_t1_fields03 import CurrentT1Fields03,sha
        p,party,pixel=self.pixel()
        file=OUT/'explicit-synthetic-native-size.png';Image.new('RGB',(2560,1440)).save(file)
        pixel['frame_sha256']=sha(file)
        for e in pixel['evidence'].values():e['frame_sha256']=pixel['frame_sha256']
        report=dict(scene='battle_cards',battle_context=dict(wave=1,turn=1),controls=[],skill_page={'skills':[]},front_appearances=[])
        battle=SimpleNamespace(analyze=lambda *a,**kw:deepcopy(report),card_page=SimpleNamespace(predict=lambda im:{'cards':[
            dict(slot=i,color=c) for i,c in enumerate('QABAA',1)]}))
        leaves=dict(battle=battle,card_state=SimpleNamespace(analyze=lambda *a,**kw:{}),
            calibrated_pixels=SimpleNamespace(read=lambda *a,**kw:deepcopy(pixel)))
        runtime=SimpleNamespace(_check=lambda:{'handoff':{'plan':p}})
        def produce(reader):
            packet=reader.analyze(file,frame_id=pixel['frame_id'],stage='inspect',roster=p['party'],context=pixel['context'],
                actions=p['turns'][0]['regular_actions'],plan=p)
            return reader.join_original_continuity(runtime,{},packet)
        with CurrentT1Fields03(damage=False) as reader,patch.object(reader,'_reader',side_effect=lambda name:leaves[name]):
            a=produce(reader);b=produce(reader)
        self.assertEqual(a['fields'],b['fields'])
        self.assertEqual(a['fields']['party_slots']['value'],party)
        self.assertEqual(a['fields']['np_cards']['value']['member3']['owner'],'member3')
        self.assertTrue(all(v['verified_by'] is None for v in a['fields'].values()))
        (OUT/'reader-composition.json').write_text(json.dumps(a,ensure_ascii=False,indent=2),encoding='utf8')

class AffectedTests(unittest.TestCase):
    def test_existing_T1_bootstrap_still_checks_frozen_scope_and_explicit_backend(self):
        from test_task_bootstrap import BootstrapTests
        case=BootstrapTests();case.setUp()
        try:case.test_explicit_host_vm_binding_scope_no_fallback()
        finally:case.doCleanups()

    def test_existing_NP_charge_and_reuse_contract(self):
        from test_execution_native import CardBindingTests
        CardBindingTests().test_np_requires_real_charge_selectability_and_unique_entity()

    def test_existing_normal_skill_temporal_join(self):
        from test_t1_gap03 import EventTests
        from t1_event_evidence03 import skill_effect
        b,w,a,o,action=EventTests().skill_fixture()
        self.assertFalse(skill_effect(b,w,a,o,action)['reasons'])


