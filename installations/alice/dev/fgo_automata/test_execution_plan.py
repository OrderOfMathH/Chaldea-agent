"""General plan traces: explicit synthetic observations and fake raw only."""
from copy import deepcopy
import json
from pathlib import Path
import tempfile
import threading
import unittest

from execution_plan import PlanBridge, plan_preflight, capability_matrix
from execution_service import GeneralPlanService
from execution_native import NativeStepRunner, OwnedBBCTransport, route_for, binding_for, SCENES
from execution_pages import bind_card_entities
from turn_plan import new_plan, make_group, save_plan
from script_input import digest
from support_policy import KEYS
from fake import stamp_observation, make_decision
from test_execution_native import Clock, Raw


def sample_plan(turns=2,party=3):
    p=new_plan(turns);p['party']=p['party'][:party]
    for i,m in enumerate(p['party']):m.update(display_name='Offline member '+str(i+1),is_support=i==party-1)
    p['support_conditions']={k:dict(mode='any',value=None) for k in KEYS}
    p['execution_scope']=dict(first_turn=1,last_turn=turns,on_success='stop')
    p['mystic_code']=dict(id=1,level=1,enabled=True)
    p['quest_reentry']=dict(enabled=False,quest_identity='SYNTHETIC-offline-quest',region='JP',
        max_reentries=None,max_support_refreshes=None,timeout_ms=180000)
    for i,t in enumerate(p['turns']):
        t['regular_actions']=[dict(action_id='skill-'+str(i),kind='skill',actor_ref='member1',skill=1,target_ref='member2')]
        t['sl_actions']=[]
        g=make_group('member1','BB')
        g['attack_sequence']=[dict(card_kind='np',owner_ref='member1',require_critical=None)]+[
            dict(card_kind='normal',owner_ref='member1',color='B',require_critical=False) for _ in range(2)]
        t['groups']=[g];t['result_requirements']=dict(require_break=False,break_target=None)
        t['editor_rules']=dict(success='下一回合' if i+1<turns else '停止',unknown='暂停核对')
        t['wave']=i+1;t['battle_turn']=1
    return p


def scope_for(p,first=1,last=None):
    return dict(first_turn=first,last_turn=last or len(p['turns']),plan_sha256=digest(p))


class GeneralHarness:
    def __init__(self,directory,plan=None):
        self.clock=Clock();self.plan=plan or sample_plan();self.b=PlanBridge(directory,clock=self.clock)
        self.b.initialize_plan(self.plan,scope_for(self.plan))
        self.raw=Raw(self.clock);self.cancel=threading.Event()
        self.runner=NativeStepRunner(self.b,OwnedBBCTransport(self.raw,lambda:True,self.cancel,[2560,1440],synthetic=True))
        obs=self.observation();self.b.ingest_fake_observation(obs);self.card_snapshot()

    def state(self):
        with self.b.store.connect() as db:return self.b.store.state(db)

    def observation(self,state=None):
        s=state or self.state();self.clock.tick()
        old=s.get('observation') or {};slots=old.get('party_slots') or {m['party_member_id']:m['initial_slot'] for m in self.plan['party']}
        actions=[a for t in self.plan['turns'] for k in ('regular_actions','sl_actions') for a in t[k]]
        obs=dict(party_slots=deepcopy(slots),scene='battle_attack_marker',
            cards=[dict(slot=i+1,owner='member1',color=c,selectable=True) for i,c in enumerate('BBAAQ')],
            skill_available=deepcopy(old.get('skill_available',{a['action_id']:True for a in actions})),
            target_semantics={a['action_id']:True for a in actions},cooldowns=deepcopy(old.get('cooldowns',{})),
            mystic_code=dict(id=1,level=1),hp={k:10000 for k in slots},np={k:100 for k in slots},
            enemy=dict(count=1,binding_id='SYNTHETIC-boss',hp=10000),effects=[])
        obs=stamp_observation(s,obs,self.clock)
        obs.update(card_evidence_frame=obs['frame_id'],np_evidence_frame=obs['frame_id'])
        return bind_card_entities(dict(obs,scene='battle_cards')) | dict(scene='battle_attack_marker')

    def card_snapshot(self):
        f=self.observation();f.update(scene='battle_cards',clock_domain='bridge-wall-v1',source='synthetic_test_double')
        return self.runner.record_card_snapshot(f)

    def intent(self):return self.b.submit_decision(make_decision(self.runner.preview_next_step()))

    def frame(self,op):
        s=self.state();f=self.observation()
        f.update(schema_version='automata-native-1',clock_domain='bridge-wall-v1',source='synthetic_test_double',
            operation_id=op['operation_id'],resolution=[2560,1440],state_version=s['state_version'],phase=s['phase'],
            battle_context=dict(wave=s['wave'],turn=s['turn']),input_profile=dict(skill_confirmation=False,special_option=False))
        route=op.get('native_route') or route_for(op['action'],f['input_profile']);steps=op.get('native_steps',[])
        role=route[len(steps)];f['scene']=SCENES[role]
        f['selected_entities']=[x['binding']['entity_id'] for x in steps if x['role'].startswith('card_')]
        if steps:f['previous_step_effect']=dict(step_id=steps[-1]['step_id'],frame_id=f['frame_id'],confirmed=True,evidence_id='SYNTHETIC-ack')
        f['np_cards']={k:dict(slot=v,entity_id='SYNTHETIC-np-'+str(s['card_generation'])+'-'+k,
            frame_id=f['frame_id'],selectable=True) for k,v in f['front'].items()}
        if role=='swap_confirm':f['selected_members']=[op['action']['semantic'][k] for k in ('out_ref','in_ref')]
        binding=binding_for(op,role,f)
        f['controls']=[dict(role=role,binding=binding,frame_id=f['frame_id'],enabled=True,evidence_id='SYNTHETIC-control',rect=[100,200,140,240])]
        if f['scene']!='battle_cards':
            for k in ('cards','np','card_evidence_frame','np_evidence_frame'):f.pop(k,None)
            for k in ('cards','hp_np'):f['field_evidence'].pop(k,None)
        return f

    def dispatch(self):
        op=self.intent()
        while op['status']!='returned':op=self.runner.advance(self.frame(op))
        return op

    def effect(self,op,outcome='passed'):
        s=self.state();obs=self.observation();a=op['action']
        if a['kind'] in ('skill','sl_skill','swap'):
            aid=a['source_action_id'];obs['skill_available'][aid]=False;obs['cooldowns'][aid]=5
            if a['kind']=='swap':
                sem=a['semantic'];slots=obs['party_slots'];slots[sem['out_ref']],slots[sem['in_ref']]=slots[sem['in_ref']],slots[sem['out_ref']]
                obs=stamp_observation(s,obs,self.clock,1)
            target=a['semantic'].get('target_ref')
            if target:obs['target_effects']={aid:dict(member=target,frame_id=obs['frame_id'],evidence_id='SYNTHETIC-target')}
            for k in ('cards','np','card_evidence_frame','np_evidence_frame'):obs.pop(k,None)
            for k in ('cards','hp_np'):obs['field_evidence'].pop(k,None)
        effect=dict(operation_id=op['operation_id'],action_id=op['action_id'],confirmed=True,observation=obs)
        if a['kind']=='attack':effect['result']=dict(group_id=a['group_id'],slots=a['slots'],
            enemy_binding_id=obs['enemy']['binding_id'],attack_finished=True,extra_finished=True,
            actual_critical=[None, None if outcome=='unknown' else outcome=='passed',True],
            break_observed=None if outcome=='unknown' else outcome=='passed')
        return effect

    def step(self,outcome='passed'):
        op=self.dispatch();self.runner.confirm_effect(op['operation_id'],self.effect(op,outcome))
        return op

    def next_turn(self):
        s=self.state();n=s['next_turn'];candidate=deepcopy(s)
        candidate.update(wave=n['wave'],turn=n['battle_turn'],card_generation=s['card_generation']+1)
        self.b.ingest_fake_observation(self.observation(candidate));self.card_snapshot()


class GeneralPlanTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)

    def test_three_member_np_two_turn_plan_and_success_stop(self):
        h=GeneralHarness(self.tmp.name);h.step();self.assertEqual(h.state()['cursor'],1)
        self.assertNotIn('cards',h.state()['observation']);self.assertFalse(h.runner.preview_next_step()['allowed_actions'])
        h.card_snapshot();attack=h.step();self.assertEqual(attack['action']['slots'],[1,1,2])
        self.assertEqual(h.state()['phase'],'awaiting_turn_observation')
        self.assertFalse(h.runner.preview_next_step()['allowed_actions'])
        h.next_turn();self.assertEqual((h.state()['wave'],h.state()['turn'],h.state()['turn_index']),(2,1,1))
        h.step();h.card_snapshot();h.step()
        self.assertEqual(h.state()['phase'],'succeeded');self.assertEqual(len(h.raw.calls),12)
        self.assertEqual(h.state()['game_actions'],0)

    def test_foreign_plan_hash_and_modified_scope_rejected(self):
        h=GeneralHarness(self.tmp.name)
        with h.b.store.transaction() as db:
            s=h.b.store.state(db);s['requested_scope']['last_turn']=1;h.b.store.save(db,s)
        with self.assertRaisesRegex(ValueError,'binding_changed'):h.b.get_state()

    def test_timeout_unknown_target_and_stop_never_repeat(self):
        h=GeneralHarness(self.tmp.name);op=h.intent();op=h.runner.advance(h.frame(op));before=len(h.raw.calls)
        bad=h.frame(op);bad['controls']=[]
        with self.assertRaises(ValueError):h.runner.advance(bad)
        h.clock.value+=31
        with self.assertRaises(ValueError):h.runner.advance(h.frame(op))
        h.b.stop_session()
        with self.assertRaises(ValueError):h.runner.advance(h.frame(op))
        self.assertEqual(len(h.raw.calls),before);self.assertEqual(h.state()['cursor'],0)

    def test_pending_after_restart_requires_reconciliation(self):
        h=GeneralHarness(self.tmp.name);op=h.dispatch()
        restarted=PlanBridge(self.tmp.name,clock=h.clock)
        self.assertFalse(restarted.preview_next_step()['allowed_actions'])
        self.assertEqual(restarted.get_operation(op['operation_id'])['status'],'returned')
        self.assertEqual(len(h.raw.calls),2)
        h.runner.confirm_effect(op['operation_id'],h.effect(op))
        with self.assertRaises(ValueError):h.runner.confirm_effect(op['operation_id'],h.effect(op))
        self.assertEqual(h.state()['cursor'],1)

    def test_special_option_hp_enemy_master_and_future_action_structured_unsupported(self):
        for kind in ('special','hp','enemy','master','future'):
            p=sample_plan(1);a=p['turns'][0]['regular_actions'][0]
            if kind=='special':a['editor_special_option']='unmapped option'
            if kind=='hp':p['turns'][0]['editor_rules'].update(hp_compare='不高于',hp_target='enemy1',hp_value='100')
            if kind=='enemy':a['target_ref']='enemy1'
            if kind=='master':a['actor_ref']='master'
            if kind=='future':a['kind']='future_action'
            with self.subTest(kind=kind):
                r=plan_preflight(p,scope_for(p));self.assertEqual(r['status'],'unsupported');self.assertTrue(r['diagnostics'])

    def test_scope_truncation_unknown_and_no_default_t1(self):
        p=sample_plan();self.assertEqual(plan_preflight(p,scope_for(p,last=1))['status'],'blocked')
        p['turns'][0]['editor_rules']={}
        self.assertEqual(plan_preflight(p,scope_for(p))['status'],'blocked')

    def test_np_unknown_charge_and_entity_reuse_blocked(self):
        from execution_local import single_boss_requirements
        h=GeneralHarness(self.tmp.name);h.step();h.card_snapshot();op=h.intent();op=h.runner.advance(h.frame(op))
        requirements=single_boss_requirements(h.plan['turns'][0],op['action']['group_id'],
            dict(count=1,binding_id='SYNTHETIC-boss',slot='enemy1',evidence_id='SYNTHETIC-proof'))
        self.assertEqual(requirements['required_critical'],[False,False,False])
        f=h.frame(op);f['np']={}
        with self.assertRaisesRegex(ValueError,'np_charge'):h.runner.advance(f)
        self.assertEqual(len(h.raw.calls),3)

    def test_incomplete_attack_and_extra_unknown_pause(self):
        h=GeneralHarness(self.tmp.name);h.step();h.card_snapshot();op=h.dispatch();e=h.effect(op)
        e['result']['extra_finished']=None;h.runner.confirm_effect(op['operation_id'],e)
        self.assertEqual(h.state()['phase'],'paused');self.assertIsNone(h.state().get('next_turn'))

    def test_wrong_transition_attempt_or_generation_does_not_advance(self):
        h=GeneralHarness(self.tmp.name);h.step();h.card_snapshot();h.step()
        for mutate in ('turn','attempt','generation'):
            s=h.state();n=s['next_turn'];c=dict(s,wave=n['wave'],turn=n['battle_turn'],card_generation=s['card_generation']+1)
            o=h.observation(c)
            if mutate=='turn':o['turn']=99
            if mutate=='attempt':o['quest_attempt_id']='wrong'
            if mutate=='generation':o['card_generation']-=1
            with self.assertRaises(ValueError):h.b.ingest_fake_observation(o)
            self.assertEqual(h.state()['turn_index'],0)

    def test_task_binding_production_refusal_offline_status_pause_and_stop(self):
        p=sample_plan();path=Path(self.tmp.name)/'plan.json';save_plan(p,path)
        api=GeneralPlanService(Path(self.tmp.name)/'tasks');scope=scope_for(p)
        r=api.preflight(path,scope);self.assertEqual(r['status'],'offline_ready')
        no=api.start_task(path,scope,r['binding']);self.assertFalse(no['task_created']);self.assertEqual(no['status'],'unsupported')
        yes=api.start_task(path,scope,r['binding'],mode='offline');self.assertTrue(yes['task_created'])
        task=yes['task_id'];self.assertEqual(api.task_status(task)['binding'],r['binding'])
        self.assertTrue(api.pause_at_boundary(task)['pause_acknowledged'])
        self.assertEqual(api.stop_task(task)['status'],'stop_latched')
        self.assertTrue(api.task_status(task)['runner_stop_observed'])
        p['revision']+=1;save_plan(p,path)
        self.assertEqual(api.start_task(path,scope,r['binding'],mode='offline')['status'],'blocked')

    def test_swap_rebinds_four_member_party_then_fresh_next_actor(self):
        p=sample_plan(1,4);p['turns'][0]['regular_actions']=[
            dict(action_id='swap',kind='swap',out_ref='member3',in_ref='member4'),
            dict(action_id='after-swap',kind='skill',actor_ref='member4',skill=2,target_ref='member1')]
        h=GeneralHarness(self.tmp.name,p);old=deepcopy(h.state()['card_snapshot']);h.step()
        self.assertEqual(h.state()['observation']['front']['member4'],3)
        self.assertFalse(h.runner.preview_next_step()['allowed_actions'])
        h.card_snapshot();self.assertNotEqual(old['cards'][0]['entity_id'],h.state()['card_snapshot']['cards'][0]['entity_id'])
        op=h.intent();self.assertEqual(op['action']['semantic']['observed_front_slot'],3)

    def test_sl_restore_uses_existing_runner_preserves_skill_cursor(self):
        from execution_recovery import RecoveryStepRunner
        from test_execution_recovery import Lifecycle,checkpoint
        from fake import FakeExecutor
        from test_execution_native import enriched
        p=sample_plan(1);t=p['turns'][0]
        for card in t['groups'][0]['attack_sequence']:
            if card['card_kind']=='normal':card['require_critical']=True
        t['sl_actions']=[dict(action_id='sl',kind='skill',actor_ref='member2',skill=2,target_ref=None)]
        h=GeneralHarness(self.tmp.name,p);h.step();h.card_snapshot();h.step('failed')
        self.assertEqual(h.state()['retry']['phase'],'restore');before=checkpoint(h)
        op=h.intent();life=Lifecycle(h);runner=RecoveryStepRunner(h.b,life,lambda:True,lambda:h.clock()*1000)
        runner.launch_pending(before);self.assertEqual(life.calls,['launch'])
        h.clock.tick();_,effect=FakeExecutor().dispatch(op,h.state(),h.clock)
        effect['observation']=enriched(effect['observation']);obs=effect['observation']
        after=deepcopy(before);after.update({k:obs[k] for k in ('frame_id','party_generation','card_generation','hp','np','cooldowns','party_slots')})
        after['captured_ms']=h.clock()*1000
        wrong=deepcopy(after);wrong['hp']['member1']-=1
        with self.assertRaises(ValueError):runner.confirm_recovered(op['operation_id'],wrong,effect)
        runner.confirm_recovered(op['operation_id'],after,effect)
        self.assertEqual(h.state()['cursor'],1);self.assertEqual(h.state()['used_actions'],['skill-0'])
        h.card_snapshot();h.step();self.assertEqual(h.state()['used_actions'],['skill-0','sl'])
        self.assertFalse(h.runner.preview_next_step()['allowed_actions'])
        h.card_snapshot();self.assertEqual(h.runner.preview_next_step()['allowed_actions'][0]['action']['kind'],'attack')
        self.assertEqual(h.state()['retry']['sl_count'],1)

    def test_reentry_from_later_turn_restores_first_turn_not_old_cursor(self):
        from execution_reentry import begin_reentry,adopt_new_attempt
        from test_quest_reentry import FakeAdapter
        p=sample_plan();p['quest_reentry']['enabled']=True
        for i,m in enumerate(p['party']):m['data_ref']=dict(svt_id=800100+i)
        h=GeneralHarness(Path(self.tmp.name)/'run',p);h.step();h.card_snapshot();h.step();h.next_turn()
        with h.b.store.transaction() as db:
            s=h.b.store.state(db);s['card_generation']+=1;s['observation']['card_generation']=s['card_generation']
            s['observation']['cards']=[dict(c,color='A') for c in s['observation']['cards']];h.b.store.save(db,s)
        # Explicit missing-hand fixture, not the usual helper's BBAAQ hand.
        s=h.state();h.clock.tick();missing=stamp_observation(s,s['observation'],h.clock)
        missing.update(scene='battle_cards',clock_domain='bridge-wall-v1',source='synthetic_test_double',card_evidence_frame=missing['frame_id'])
        for c in missing['cards']:c.pop('entity_id',None)
        h.runner.record_card_snapshot(missing)
        r=begin_reentry(h.b,Path(self.tmp.name)/'reentry',1000000)
        row=dict(row_id='SYNTHETIC-row',candidate_id='SYNTHETIC-candidate',values={},selectable=True,
            field_evidence_ids={},id_namespaces={})
        party=[dict(party_member_id=m['party_member_id'],slot=m['initial_slot'],svt_id=m['data_ref']['svt_id']) for m in p['party']]
        ms=1000000
        scenes=('battle_cards','battle_command','battle_menu','retreat_confirmation','quest_list',
                'support_list','team_confirmation','battle_command')
        for i,scene in enumerate(scenes):
            ms+=100
            f=dict(r.state['context'],source='manual_annotation',frame_id='SYNTHETIC-reentry-'+str(i),captured_ms=ms,
                plan_sha256=r.state['contract']['plan_sha256'],quest_identity=p['quest_reentry']['quest_identity'],
                region='JP',scene=scene,wave=1 if i==7 else 2,turn=1,dialog_kind='active_quest_retreat',
                list_generation='SYNTHETIC-list',support_rows=[row],selected_support=row,party=party,
                cards=[dict(slot=j+1,owner='member1',color='A') for j in range(5)])
            result=r.observe(f,ms)
            if result['action']:r.dispatch_once(result['action']['action_id'],FakeAdapter(),ms+1)
        self.assertEqual(result['reason'],'reentered_waiting_for_new_attempt_cards')
        s=h.state();candidate=dict(s,quest_attempt_id=r.state['context']['quest_attempt_id'],wave=1,turn=1,
            party_generation=s['party_generation']+1,card_generation=s['card_generation']+1,observation=None)
        obs=h.observation(candidate);before=s['quest_attempt_id'];adopt_new_attempt(h.b,r,obs)
        s=h.state();self.assertNotEqual(s['quest_attempt_id'],before);self.assertEqual(s['turn_index'],0)
        self.assertEqual(s['cursor'],0);self.assertEqual(s['used_actions'],[]);self.assertIsNone(s['card_snapshot'])

    def test_pause_request_during_pending_skill_acknowledges_only_after_effect(self):
        h=GeneralHarness(self.tmp.name);op=h.dispatch()
        with h.b.store.transaction() as db:
            s=h.b.store.state(db);s['pause_requested']=True;h.b.store.save(db,s)
        self.assertEqual(h.state()['phase'],'regular')
        h.runner.confirm_effect(op['operation_id'],h.effect(op))
        self.assertEqual(h.state()['phase'],'paused');self.assertEqual(h.state()['cursor'],1)
        self.assertIsNone(h.state()['pending_operation']);self.assertEqual(len(h.raw.calls),2)

    def test_duplicate_decision_returns_same_operation_and_invalid_saved_plan_is_structured(self):
        h=GeneralHarness(self.tmp.name);decision=make_decision(h.runner.preview_next_step())
        first=h.b.submit_decision(decision);again=h.b.submit_decision(decision)
        self.assertEqual(first['operation_id'],again['operation_id']);self.assertEqual(h.raw.calls,[])
        invalid=Path(self.tmp.name)/'invalid.json';invalid.write_text('{}',encoding='utf-8')
        api=GeneralPlanService(Path(self.tmp.name)/'tasks')
        self.assertEqual(api.preflight(invalid,scope_for(h.plan))['status'],'blocked')

    def test_original_t1_binding_and_stop_scope_are_retained(self):
        import hashlib
        from turn_plan import load_plan
        path=Path(__file__).parent/'plans/alice-max-t1-test-1.0.json';raw=path.read_bytes();p=load_plan(path)
        self.assertEqual(hashlib.sha256(raw).hexdigest(),'d78d065d224f5e471be220a6a82ef05586fab8a840c9cf80461e35b2b4fc3b38')
        b=PlanBridge(self.tmp.name);b.initialize_plan(p,scope_for(p))
        self.assertEqual(b.get_state()['requested_scope']['last_turn'],1)
        self.assertEqual(b.load_plan_snapshot()['handoff']['plan'],p)
        self.assertEqual(plan_preflight(p,scope_for(p))['status'],'offline_ready')


if __name__=='__main__':unittest.main()
