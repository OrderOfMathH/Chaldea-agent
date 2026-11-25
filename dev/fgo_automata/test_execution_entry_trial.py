"""Same owner entry and trial fault branches; simulated fields only."""
from copy import deepcopy
import unittest
from unittest.mock import patch
import test_execution_t1_v2 as battle
from execution_trial import LEAVES
from device_session import DeviceError
from execution_service import GeneralPlanService
from test_execution_plan import scope_for


class EntryTrialTests(unittest.TestCase):
    setUp=battle.T1V2Tests.setUp
    now=battle.T1V2Tests.now
    session=battle.T1V2Tests.session
    build=battle.T1V2Tests.build
    bind=battle.T1V2Tests.bind
    frame=battle.T1V2Tests.frame
    request=battle.T1V2Tests.request
    dispatch=battle.T1V2Tests.dispatch
    effect=battle.T1V2Tests.effect
    tearDown=battle.preserve

    def authorization(self,initial='battle_attack_marker'):
        now=self.s.clock()
        return dict(schema='automata-supervised-trial-1',task_binding=deepcopy(self.r.task_binding),scope=deepcopy(self.r.scope),
            owner=deepcopy(self.s.lease.owner),device=deepcopy(self.s.binding),
            clock={k:now.get(k) for k in ('host_id','boot_id','domain_id','unit')},expires_ms=now['now_ms']+100000,
            authorization_ref='SYNTHETIC-not-user-permission',operator='offline-test',evidence_kind='offline_fixture',
            leaf_limits={k:20 for k in LEAVES},max_inputs=100,action_refs=self.event['action_refs'],
            costs=dict(ap=40,entries=1,retreats=1,refills=0,quartz=0,command_spells=0),
            initial_scene=initial,stop_at=dict(kind='scope_success'))

    def good(self):
        values={k:v['value'] for k,v in self.plan['support_conditions'].items() if v['mode']!='any'}
        return dict(row_id='row1',candidate_id='synthetic-friend-one',selectable=True,values=values,
            field_evidence_ids={k:'synthetic-'+k for k in values},
            id_namespaces=dict(servant_id='atlas_svt_id',craft_essence_id='atlas_equip_id'))

    def nav(self,scene,role=None,**extra):
        quest=self.plan['quest_reentry']['quest_identity']
        fields=dict(quest_identity=quest,region='JP',wave=1,turn=1,list_generation='list-1',support_rows=[self.good()],
            selected_support=self.good(),ap_current=100,ap_cost=40,
            party=[dict(party_member_id=m['party_member_id'],slot=m['initial_slot'],svt_id=m['data_ref']['svt_id']) for m in self.plan['party']])
        fields.update(extra);f=self.frame(scene=scene,changes=fields)
        f['quest_anchor']=dict(frame_id=f['frame_id'],evidence_id='synthetic-quest-text',text='synthetic-title')
        if role:
            binding=dict(quest_identity=quest)
            if role in ('select_support','refresh_support','support_details','support_return','support_scroll','support_skill_panel'):binding['list_generation']=f['list_generation']
            if role=='support_skill_panel':binding.update(from_panel='append',to_panel='owned')
            if role in ('select_support','support_details'):binding.update(row_id='row1',candidate_id=self.good()['candidate_id'])
            if role in ('enter_quest','support_return'):binding['candidate_id']=self.good()['candidate_id']
            f['controls']=[dict(role=role,binding=binding,frame_id=f['frame_id'],evidence_id='synthetic-nav',enabled=True,rect=[10,20,30,40])]
            if role=='support_details':f['controls'][0]['gesture']=dict(kind='long_press',start=[20.,30.],end=[20.,30.],duration_ms=600)
        return f

    def start_entry(self):
        self.r.begin_entry(self.nav('support_list'),initial=True)

    def declaration(self):
        return dict(schema='automata-player-entry-declaration-1',task_binding=deepcopy(self.r.task_binding),
            authorization_ref='SYNTHETIC-player-selected-first-entry',operator='offline-test',
            quest_label='player selected quest',entry_mode='player_selected_initial',region='JP',allow_apples=True)

    def test_navigation_context_has_no_fake_battle_entities_and_cannot_attack(self):
        self.build();e=dict(self.event,kind='entry_navigation',scene='support_list',turn_id=None,entities={},action_refs=[])
        self.r.bind_event(e);raw=self.r.capture('navigation-frame')
        self.assertEqual(raw['runtime_event']['entities'],{})
        f=self.r.native_frame(raw,None,dict(scene='support_list'))
        with self.assertRaisesRegex(ValueError,'navigation_is_not_battle'):
            self.r.request_native('no-attack-from-navigation',f,'inspect_cards')
        with self.assertRaisesRegex(DeviceError,'cannot_claim_battle'):
            self.r.bind_event(dict(e,entities={'member1':'invented'}))
        self.assertEqual(self.h.state()['cursor'],0)
        self.assertFalse(any('tap' in c or 'swipe' in c for c in self.fake.calls))

    def test_player_chosen_initial_quest_is_declaration_not_visual_or_input_grant(self):
        self.build();row=self.r.declare_entry(self.declaration())
        self.assertFalse(row['quest_identity_visually_verified']);self.assertFalse(row['budget_changed'])
        self.assertIsNone(self.r.trial_status())
        self.r.begin_entry(self.nav('support_list',quest_identity=None),initial=True)
        self.assertEqual(self.r.entry_session.state['initial_route_declaration']['declaration_sha256'],row['sha256'])
        self.assertFalse(self.r.entry_session.state['initial_route_declaration']['visual_verified'])
        out=self.r.observe_entry(self.nav('support_list','select_support',quest_identity=None))
        self.assertEqual(out['action']['kind'],'select_support')
        self.assertEqual(self.r.declare_entry(self.declaration()),row)
        with self.assertRaisesRegex(ValueError,'immutable'):
            self.r.declare_entry(dict(self.declaration(),quest_label='different'))

    def test_declaration_does_not_override_conflicting_quest_or_allow_refill_leaf(self):
        self.build();self.r.declare_entry(self.declaration());self.start_entry()
        out=self.r.observe_entry(self.nav('support_list',quest_identity='actual-other-quest'))
        self.assertEqual(out['reason'],'rejected_unbound_or_stale_frame')
        auth=self.authorization();auth['costs']['refills']=1
        with self.assertRaisesRegex(ValueError,'explicit_costs'):
            self.r.authorize_trial(auth)
        self.r.entry_session.state['initial_entry']=False
        out=self.r.observe_entry(self.nav('support_list',quest_identity=None))
        self.assertEqual(out['reason'],'rejected_unbound_or_stale_frame')

    def test_entry_declaration_cannot_reset_started_battle_or_stop(self):
        self.build();battle.T1V2Tests.gate(self)
        op=self.dispatch(self.request())
        self.r.check_effect(op['operation_id'],self.effect(op))
        with self.assertRaisesRegex(ValueError,'cannot_reset_progress'):
            self.r.declare_entry(self.declaration())
        self.r.stop()
        with self.assertRaises(DeviceError):self.r.declare_entry(self.declaration())

    def select(self):
        out=self.r.observe_entry(self.nav('support_list','select_support'))
        self.assertEqual(out['action']['kind'],'select_support')
        return out

    def test_initial_support_team_entry_no_fake_retreat_and_new_attempt(self):
        self.build();old=self.r.task_binding['quest_attempt_id'];self.start_entry();entry=self.r.entry_session
        out=self.select();self.r.dispatch_entry(out['action']['action_id'])
        out=self.r.observe_entry(self.nav('team_confirmation','enter_quest'));self.r.dispatch_entry(out['action']['action_id'])
        out=self.r.observe_entry(self.nav('battle_command'))
        self.assertNotEqual(self.r.task_binding['quest_attempt_id'],old)
        self.assertEqual((entry.state['retreat_count'],entry.state['reentry_count'],entry.state['entry_count']),(0,0,1))
        self.assertEqual(self.h.state()['cursor'],0);self.assertIsNone(self.r.event)
        self.assertEqual(sum('tap' in c for c in self.fake.calls),2)

    def test_strict_support_mismatch_refresh_not_default_first(self):
        self.build();self.start_entry();bad=self.good();bad['values']['np_level']=1
        # Choose the actual NP key in the frozen policy, no weakened condition.
        key=next(k for k in bad['values'] if 'np' in k or '宝具' in k)
        bad['values'][key]=1
        f=self.nav('support_list','refresh_support',support_rows=[bad])
        out=self.r.observe_entry(f);self.assertEqual(out['action']['kind'],'refresh_support')
        self.r.dispatch_entry(out['action']['action_id'])
        out=self.r.observe_entry(self.nav('support_list',list_generation='list-1'))
        self.assertEqual(out['reason'],'awaiting_new_support_list_generation')
        out=self.r.observe_entry(self.nav('support_list','select_support',list_generation='list-2'))
        self.assertEqual(out['action']['kind'],'select_support')

    def test_refresh_or_new_capture_invalidates_old_row(self):
        self.build();self.start_entry();out=self.select()
        self.r._entry_frame['list_generation']='changed'
        result=self.r.dispatch_entry(out['action']['action_id'])
        self.assertIn('list_changed',result['reason']);self.assertFalse(any('tap' in c for c in self.fake.calls))

    def test_explicit_same_candidate_rebind_replaces_only_undispatched_row(self):
        self.build();self.start_entry();old=self.select();row=dict(self.good(),row_id='moved-row')
        f=self.nav('support_list','select_support',list_generation='list-2',support_rows=[row])
        f['controls'][0]['binding']['row_id']='moved-row'
        new=self.r.rebind_entry_support(f)
        self.assertNotEqual(old['action']['action_id'],new['action']['action_id'])
        with self.assertRaisesRegex(ValueError,'ticket_required'):self.r.dispatch_entry(old['action']['action_id'])
        self.r.dispatch_entry(new['action']['action_id']);self.assertEqual(sum('tap' in c for c in self.fake.calls),1)

    def test_wrong_borrowed_support_and_insufficient_ap_pause(self):
        self.build();self.start_entry();out=self.select();self.r.dispatch_entry(out['action']['action_id'])
        out=self.r.observe_entry(self.nav('team_confirmation',ap_current=1))
        self.assertEqual(out['reason'],'ap_unknown_or_insufficient_no_refill')
        self.assertEqual(sum('tap' in c for c in self.fake.calls),1)

    def test_other_borrowed_candidate_is_not_same_support(self):
        self.build();self.start_entry();out=self.select();self.r.dispatch_entry(out['action']['action_id'])
        other=dict(self.good(),candidate_id='synthetic-other-friend')
        out=self.r.observe_entry(self.nav('team_confirmation',selected_support=other))
        self.assertEqual(out['reason'],'borrowed_candidate_changed')
        self.assertEqual(sum('tap' in c for c in self.fake.calls),1)

    def test_details_return_new_generation_no_cross_candidate_merge(self):
        self.build();self.start_entry();row=self.good();row['values']['servant_id']=None
        f=self.nav('support_list','support_details',support_rows=[row])
        f['support_inspection']=dict(row_id='row1',candidate_id=row['candidate_id'],frame_id=f['frame_id'])
        out=self.r.observe_entry(f);self.assertEqual(out['action']['kind'],'support_details')
        self.r.dispatch_entry(out['action']['action_id'])
        f=self.nav('support_details','support_return')
        f['support_detail']=dict(candidate_id='synthetic-other-friend',frame_id=f['frame_id'])
        out=self.r.observe_entry(f);self.assertEqual(out['reason'],'support_detail_identity_unknown')
        self.assertEqual(sum('swipe' in c for c in self.fake.calls),1)
        self.assertFalse(any('tap' in c for c in self.fake.calls))

    def test_detail_missing_long_press_gesture_rejects_without_tap(self):
        self.build();self.start_entry();row=self.good();row['values']['servant_id']=None
        f=self.nav('support_list','support_details',support_rows=[row]);f['controls'][0].pop('gesture')
        f['support_inspection']=dict(row_id='row1',candidate_id=row['candidate_id'],frame_id=f['frame_id'])
        out=self.r.observe_entry(f);out=self.r.dispatch_entry(out['action']['action_id'])
        self.assertIn('long_press',out['reason'])
        self.assertFalse(any('tap' in c or 'swipe' in c for c in self.fake.calls))

    def test_panel_switch_needs_new_generation_and_observed_owned_effect(self):
        self.build();self.start_entry();row=self.good();row['values']['skill1']=None
        f=self.nav('support_list','support_skill_panel',support_rows=[row],support_panel='append')
        f['support_panel_request']=dict(frame_id=f['frame_id'],to_panel='owned')
        out=self.r.observe_entry(f);self.assertEqual(out['action']['kind'],'support_skill_panel')
        self.r.dispatch_entry(out['action']['action_id'])
        out=self.r.observe_entry(self.nav('support_list',support_rows=[row],support_panel='owned'))
        self.assertEqual(out['reason'],'awaiting_new_support_list_generation')
        out=self.r.observe_entry(self.nav('support_list',support_rows=[row],support_panel='append',list_generation='new-panel'))
        self.assertEqual(out['reason'],'awaiting_verified_support_panel_effect')
        self.assertEqual(sum('tap' in c for c in self.fake.calls),1)

    def test_bounded_scroll_uses_owned_adb_swipe_new_list_required(self):
        self.build();self.start_entry();bad=self.good();bad['values']['servant_id']=1
        f=self.nav('support_list','support_scroll',support_rows=[bad],support_scroll_available=True)
        f['controls'][0]['gesture']=dict(start=[20.0,30.0],end=[20,100],duration_ms=200)
        out=self.r.observe_entry(f);self.r.dispatch_entry(out['action']['action_id'])
        calls=[c for c in self.fake.calls if 'swipe' in c]
        self.assertEqual(len(calls),1);self.assertEqual(calls[0][-8:],['-d','2','swipe','20','30','20','100','200'])
        out=self.r.observe_entry(self.nav('support_list'))
        self.assertEqual(out['reason'],'awaiting_new_support_list_generation')

    def test_trial_ap_cost_prevents_entry_without_refill_or_second_tap(self):
        self.build();auth=self.authorization('support_list');auth['costs']['ap']=0
        self.r.authorize_trial(auth);self.start_entry();out=self.select();self.r.dispatch_entry(out['action']['action_id'])
        out=self.r.observe_entry(self.nav('team_confirmation','enter_quest'))
        result=self.r.dispatch_entry(out['action']['action_id'])
        self.assertIn('trial_cost_exceeded:ap',result['reason'])
        self.assertEqual(sum('tap' in c for c in self.fake.calls),1)

    def test_wrong_quest_or_initial_battle_no_input(self):
        self.build()
        with self.assertRaisesRegex(ValueError,'cannot_exit'):self.r.begin_entry(self.nav('battle_command'),initial=True)
        self.start_entry();out=self.r.observe_entry(self.nav('support_list',quest_identity='different quest'))
        self.assertEqual(out['reason'],'rejected_unbound_or_stale_frame');self.assertFalse(any('tap' in c for c in self.fake.calls))

    def test_trial_budget_persisted_before_dispatch_no_reset(self):
        self.build();auth=self.authorization();auth['max_inputs']=1
        self.r.authorize_trial(auth);op=self.dispatch(self.request('inspect_cards'))
        self.r.check_effect(op['operation_id'],self.effect(op))
        self.assertEqual(self.r.trial_status()['used'],1)
        same=self.r.authorize_trial(auth);self.assertEqual(same['used'],1)
        with self.assertRaisesRegex(ValueError,'no_budget_reset'):self.r.authorize_trial(dict(auth,max_inputs=2))
        op=self.request('back_from_cards','battle_cards');out=self.r.native_step(self.frame(op))
        self.assertEqual(out['status'],'uncertain');self.assertEqual(sum('tap' in c for c in self.fake.calls),1)

    def test_trial_source_device_scope_deadline_stop(self):
        self.build();a=self.authorization()
        for change in [dict(evidence_kind='supervised_real'),dict(task_binding={}),dict(expires_ms=0),dict(costs={})]:
            with self.assertRaises(ValueError):self.r.authorize_trial(dict(a,**change))
        self.r.authorize_trial(a);self.r.stop()
        with self.assertRaises(DeviceError):self.r.authorize_trial(a)

    def test_durable_intent_delay_cannot_use_expired_frame_at_input(self):
        import execution_trial
        self.build();self.r.authorize_trial(self.authorization());op=self.request('inspect_cards');f=self.frame(op)
        original=execution_trial.reserve
        def slow(*args,**kw):
            original(*args,**kw);self.ms+=1501
        with patch.object(execution_trial,'reserve',slow):out=self.r.native_step(f)
        self.assertEqual(out['status'],'uncertain');self.assertFalse(any('tap' in c for c in self.fake.calls))
        self.assertEqual(self.r.trial_status()['used'],1)

    def test_after_effect_and_single_leaf_stop_are_enforced(self):
        self.build();a=self.authorization();a['stop_at']=dict(kind='after_effect',action_ref='inspect_cards')
        self.r.authorize_trial(a);op=self.dispatch(self.request('inspect_cards'))
        result=self.r.check_effect(op['operation_id'],self.effect(op))
        self.assertEqual(result['phase'],'paused');self.assertEqual(self.h.state()['reason'],'supervised_effect_stop')
        with self.assertRaisesRegex(ValueError,'not_actionable'):self.request('back_from_cards','battle_cards')

    def test_single_leaf_stop_does_not_run_next_target(self):
        self.build();a=self.authorization();a['stop_at']=dict(kind='first_leaf')
        self.r.authorize_trial(a);op=self.request('inspect_cards');out=self.r.native_step(self.frame(op))
        self.assertEqual(out['status'],'returned');self.assertEqual(self.h.state()['phase'],'paused')
        self.assertIsNotNone(self.h.state()['pending_operation'])
        self.assertEqual(sum('tap' in c for c in self.fake.calls),1)

    def test_real_trial_task_is_not_fake_or_global_production_start(self):
        self.build();service=GeneralPlanService(self.root/'service');scope=scope_for(self.plan)
        pre=service.preflight(battle.T1,scope)
        out=service.start_trial(battle.T1,scope,pre['binding']);self.assertTrue(out['task_created'])
        self.assertEqual(service.task_status(out['task_id'])['mode'],'supervised_trial')
        self.assertEqual(service.start_task(battle.T1,scope,pre['binding'])['status'],'unsupported')


if __name__=='__main__':unittest.main()
