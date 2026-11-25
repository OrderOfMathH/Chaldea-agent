from copy import deepcopy
import hashlib
import json
from pathlib import Path
import tempfile
import unittest

from turn_plan import validate,save_plan,load_plan,review_plan,make_group
from script_input import digest,confirm_imported_draft,import_confirmation_valid
from execution_handoff import build_request,preflight,offline_review
from status_rules import evaluate_rule,required_checks,checkpoint_gate,upgrade_to_v2
from enemy_targets import (new_enemy_draft,add_enemy,edit_enemy,remove_enemy,copy_enemy,copy_selections,
    references,EnemyReferenceError,bind_plan,diagnostics,resolve_selection,selection_for)
from test_status_rules import fixture,evidence,CLOCK

ROOT=Path(__file__).parent


def selection(p,ident,purpose,enemy,kind,action=None,group=None):
    return dict(selection_id=ident,turn_id=p['turns'][0]['turn_id'],wave=1,appearance_id='initial',purpose=purpose,
        enemy_ref=enemy,effect_scope='focus_only' if purpose=='attack' else 'single',interaction='selection_dialog' if purpose=='skill' else 'current_focus',policy='explicit',
        scope=dict(kind=kind,action_ref=action,group_ref=group,rule_ref=None),
        at=dict(kind='before_action' if purpose=='skill' else 'turn_start' if kind=='turn' else 'before_attack',action_ref=action))


def enemy_plan(same_name=False):
    p=fixture();p.pop('status_rules')
    p['turns'][0]['regular_actions'][0]['target_ref']=None
    p=new_enemy_draft(p,1,'initial');p=add_enemy(p,'second',1,'initial')
    for ident,e in zip(['foe-a','foe-b'],p['enemy_targets']['enemies']):
        e.update(enemy_id=ident,display_name='same' if same_name else ident)
    g=make_group('member1','QAB');g['attack_sequence']=[dict(card_kind='normal',owner_ref='member1',color=c,require_critical=False) for c in 'QAB']
    p['turns'][0]['groups']=[g]
    p['enemy_targets']['selections']=[selection(p,'attack','attack','foe-b','turn'),selection(p,'skill','skill','foe-a','skill',action='cast')]
    return bind_plan(p)


def target_evidence(p,selection_id='attack'):
    s=next(s for s in p['enemy_targets']['selections'] if s['selection_id']==selection_id)
    ev=dict(schema_version='automata-target-evidence-1',binding=dict(plan_sha256=digest(p),plan_id=p['plan_id'],revision=p['revision'],
        selection_id=selection_id,turn_id=s['turn_id'],wave=1,battle_turn=1,appearance_id='initial',event_id='target-event',
        attempt_id='current-attempt',collector_generation='collector1',identity_generation=0),clock=deepcopy(CLOCK),
        sampling=dict(captured_ms=1000,published_ms=1001,frame_id='synthetic-target-frame',frame_sha256='b'*64,roi=[0,0,100,100],
            coverage='complete',settled=True,stable_frames=1,algorithm_revision='OFFLINE-only',evidence_id='target-evidence'),
        roster_complete=True,enemies=[dict(enemy_ref=e['enemy_id'],wave=1,appearance_id='initial',entity_id='entity-'+e['enemy_id'],screen_position=i+1,selectable=True) for i,e in enumerate(p['enemy_targets']['enemies'])],
        focus_entity_id='entity-foe-b',dialog_entity_id='entity-foe-a')
    ctx={k:ev['binding'][k] for k in ('plan_sha256','attempt_id','collector_generation','identity_generation','turn_id','event_id')}
    ctx.update(max_age_ms=100,enemy_entities={e['enemy_ref']:e['entity_id'] for e in ev['enemies']})
    return ev,ctx


def target_run(p,ident='attack',ev=None,ctx=None):
    e,c=target_evidence(p,ident)
    return resolve_selection(p,ident,ev or e,ctx or c,now_ms=1005,clock=CLOCK,mode='offline_fixture')


def party_plan(op=None):
    base=fixture();rule=deepcopy(base['status_rules']['rules'][0]);p=enemy_plan()
    p['party'].append(dict(party_member_id='member3',display_name='reserve (SYNTHETIC)',initial_slot=4))
    cp=rule['checkpoint'];cp.update(turn_id=p['turns'][0]['turn_id'],phase='enemy_action_end')
    cp['event']=dict(kind='after_enemy_action',enemy_action_id=None,actor_enemy_ref='foe-b',victim_ref='member1',enemy_action_ref='synthetic-np')
    conditions=[dict(condition_id='retired',op='member_retired',member_ref='member1',cause=dict(mode='any_confirmed')),
                dict(condition_id='entered',op='member_entered_front',member_ref='member3',entry_kind='reserve_replacement',slot_policy='exact',slot=1)]
    rule['condition']=dict(condition_id='formation',op='all',children=conditions)
    if op:rule['condition']=dict(condition_id='one',op=op,member_ref='member1',cause=dict(mode='any_confirmed'))
    rule['recovery']['domain']='after_enemy_action'
    p['status_rules']=dict(schema_version='automata-status-rules-2',plan_binding=None,rules=[rule])
    return bind_plan(p)


def party_evidence(p):
    after=evidence(p);before=evidence(p,checkpoint='pre')
    for e in (after,before):
        e['schema_version']='automata-status-evidence-2';e['party_complete']=True;e['formation_generation']=0 if e is before else 1
        e['binding'].update(enemy_action_id='synthetic-enemy-operation',actor_enemy_ref='foe-b',actor_enemy_entity_id='entity-foe-b',
            victim_ref='member1',victim_entity_id='entity-guard',enemy_action_ref='synthetic-np')
        e['party_entities']=[dict(member_ref='member1',entity_id='entity-guard',zone='front',slot=1,life='alive',actionable=True,retirement='not_retired'),
            dict(member_ref='member2',entity_id='entity-caster',zone='front',slot=2,life='alive',actionable=True,retirement='not_retired'),
            dict(member_ref='member3',entity_id='entity-reserve',zone='back',slot=None,life='alive',actionable=False,retirement='not_retired')]
    after['party_entities'][0].update(zone='retired',slot=None,life='dead',actionable=False,retirement='confirmed')
    after['party_entities'][2].update(zone='front',slot=1,actionable=True,entry=dict(confirmed=True,kind='reserve_replacement',from_zone='back',event_id='event1'))
    ctx={k:after['binding'][k] for k in ('plan_sha256','attempt_id','collector_generation','identity_generation','event_id')}
    ctx.update(party_entities={r['member_ref']:r['entity_id'] for r in before['party_entities']},enemy_entities={'foe-b':'entity-foe-b'})
    return after,before,ctx


def party_run(p,after=None,before=None,ctx=None):
    a,b,c=party_evidence(p)
    return evaluate_rule(p,'rule',after or a,before or b,now_ms=1005,clock=CLOCK,mode='offline_fixture',context=ctx or c)


class EnemyContractTests(unittest.TestCase):
    def test_legacy_bytes_and_unique_boss_unchanged(self):
        f=ROOT/'plans/alice-max-t1-test-1.0.json';raw=f.read_bytes();p=load_plan(f)
        self.assertEqual(hashlib.sha256(raw).hexdigest(),'d78d065d224f5e471be220a6a82ef05586fab8a840c9cf80461e35b2b4fc3b38')
        self.assertNotIn('enemy_targets',p);self.assertEqual(review_plan(p)['turns'][0]['transition']['on_success'],'stop')
        self.assertEqual(p['scenario_review']['boss_targeting']['selection'],'game_auto')
        self.assertNotIn('enemy_targets_contract',build_request(p))
        with tempfile.TemporaryDirectory() as d:
            dest=Path(d)/'old.json';save_plan(p,dest);self.assertEqual(dest.read_bytes(),raw)

    def test_new_draft_default_one_is_only_configuration(self):
        p=fixture();p.pop('status_rules');q=new_enemy_draft(p)
        self.assertNotIn('enemy_targets',p);self.assertEqual(len(q['enemy_targets']['enemies']),1)
        self.assertIsNone(q['enemy_targets']['enemies'][0]['wave']);self.assertFalse(review_plan(q)['configuration_complete'])
        validate(q)

    def test_two_enemy_independent_scopes_and_full_attack(self):
        p=enemy_plan();validate(p);self.assertEqual(diagnostics(p,'configuration'),[])
        self.assertEqual(selection_for(p,p['turns'][0]['turn_id'],'skill',action_ref='cast')['enemy_ref'],'foe-a')
        self.assertEqual(selection_for(p,p['turns'][0]['turn_id'],'attack')['enemy_ref'],'foe-b')
        self.assertEqual(target_run(p)['outcome'],'pass');self.assertEqual(target_run(p,'skill')['outcome'],'pass')

    def test_same_name_same_reference_art_not_merged(self):
        p=enemy_plan(True)
        for e in p['enemy_targets']['enemies']:e['data_ref']=dict(provider='synthetic',region='TEST',record_id='same',revision='fixture')
        p=bind_plan(p);self.assertEqual(target_run(p)['entity_id'],'entity-foe-b')
        self.assertEqual(len(p['enemy_targets']['enemies']),2)

    def test_delete_enumerates_references_without_reassigning(self):
        p=enemy_plan();before=deepcopy(p);paths=references(p,'foe-a');self.assertTrue(paths)
        with self.assertRaises(EnemyReferenceError) as exc:remove_enemy(p,'foe-a')
        self.assertEqual(exc.exception.paths,paths);self.assertEqual(p,before)
        p['enemy_targets']['enemies']=p['enemy_targets']['enemies'][1:];p=bind_plan(p)
        self.assertTrue(any(d['code']=='enemy_reference_missing' for d in diagnostics(p,'configuration')))

    def test_enemy_copy_is_new_identity_no_reference_retarget(self):
        p=enemy_plan();q=copy_enemy(p,'foe-a')
        self.assertEqual(len(q['enemy_targets']['enemies']),3)
        self.assertNotIn(q['enemy_targets']['enemies'][-1]['enemy_id'],{'foe-a','foe-b'})
        self.assertEqual(q['enemy_targets']['selections'],p['enemy_targets']['selections'])
        self.assertTrue(any(d['code']=='enemy_plan_binding' for d in diagnostics(q,'configuration')))

    def test_wave_reinforcement_references_require_explicit_repair(self):
        p=enemy_plan();q=edit_enemy(p,'foe-a',wave=2,appearance_id='reinforcement');q=bind_plan(q)
        self.assertTrue(any(d['path'].endswith('enemy_ref') for d in diagnostics(q,'configuration')))
        e,c=target_evidence(p);e['enemies'][1]['appearance_id']='reinforcement'
        self.assertEqual(target_run(p,ev=e,ctx=c)['outcome'],'unknown')
        e,c=target_evidence(p);e['binding']['wave']=2
        self.assertEqual(target_run(p,ev=e,ctx=c)['outcome'],'unknown')

    def test_turn_copy_keeps_unknown_mappings_pending(self):
        p=enemy_plan();t=deepcopy(p['turns'][0]);t.update(turn_id='new-turn',turn=2,wave=2)
        t['regular_actions'][0]['action_id']='new-cast';t['sl_actions']=[];p['turns'].append(t)
        q=copy_selections(p,p['turns'][0]['turn_id'],'new-turn')
        copied=q['enemy_targets']['selections'][-1];self.assertIsNone(copied['scope']['action_ref'])
        self.assertNotEqual(copied['selection_id'],'skill');self.assertEqual(copied['enemy_ref'],'foe-a')
        self.assertTrue(diagnostics(bind_plan(q),'configuration'))

    def test_single_selection_type_and_legacy_ids_error_location(self):
        p=enemy_plan();p['enemy_targets']['selections'][0]['enemy_ref']=['foe-a','foe-b']
        r=review_plan(p);self.assertFalse(r['draft_saveable'])
        self.assertTrue(any(d['path']=='enemy_targets.selections[0].enemy_ref' for d in r['diagnostics']))
        p=enemy_plan();p['enemy_targets']['enemies'][0]['enemy_id']='enemy1'
        self.assertFalse(review_plan(p)['draft_saveable'])

    def test_order_unknown_skill_interaction_and_duplicate_scope_block(self):
        p=enemy_plan();p['enemy_targets']['selections'].reverse();p=bind_plan(p)
        self.assertTrue(any(d['path'].endswith('.at') for d in diagnostics(p,'configuration')))
        p=enemy_plan();p['enemy_targets']['selections'][1]['interaction']=None
        self.assertTrue(any(d['path'].endswith('.interaction') for d in diagnostics(p,'configuration')))
        p=enemy_plan();s=deepcopy(p['enemy_targets']['selections'][0]);s['selection_id']='conflict';p['enemy_targets']['selections'].insert(1,s)
        self.assertIsNone(selection_for(p,p['turns'][0]['turn_id'],'attack'))
        self.assertTrue(any('冲突目标' in d['message'] for d in diagnostics(p,'configuration')))

    def test_all_effect_does_not_change_attack_focus(self):
        p=enemy_plan();s=p['enemy_targets']['selections'][1];s.update(effect_scope='all',enemy_ref=None,interaction='no_target');p=bind_plan(p)
        self.assertEqual(diagnostics(p,'configuration'),[])
        self.assertEqual(selection_for(p,p['turns'][0]['turn_id'],'attack')['enemy_ref'],'foe-b')
        self.assertEqual(target_run(p,'skill')['outcome'],'pass')

    def test_ordered_skill_changes_and_attack_override_keep_scopes(self):
        p=enemy_plan();t=p['turns'][0];t['regular_actions'].append(dict(t['regular_actions'][0],action_id='cast2',skill=2))
        p['enemy_targets']['selections'].append(selection(p,'skill2','skill','foe-b','skill',action='cast2'))
        override=selection(p,'attack-once','attack','foe-a','attack',group=t['groups'][0]['group_id'])
        p['enemy_targets']['selections'].append(override);p=bind_plan(p)
        self.assertEqual(diagnostics(p,'configuration'),[])
        self.assertEqual(selection_for(p,t['turn_id'],'skill',action_ref='cast')['enemy_ref'],'foe-a')
        self.assertEqual(selection_for(p,t['turn_id'],'skill',action_ref='cast2')['enemy_ref'],'foe-b')
        self.assertEqual(selection_for(p,t['turn_id'],'attack',group_ref=t['groups'][0]['group_id'])['enemy_ref'],'foe-a')
        self.assertEqual(selection_for(p,t['turn_id'],'attack')['enemy_ref'],'foe-b')

    def test_break_and_state_targets_are_separate_references(self):
        p=enemy_plan();tid=p['turns'][0]['turn_id'];p['turns'][0]['result_requirements']['require_break']=True
        r=fixture()['status_rules'];r['rules'][0]['checkpoint']['turn_id']=tid
        r['rules'][0]['target']=dict(side='enemy',role_ref='foe-a',entity_ref=None);p['status_rules']=r
        for ident,purpose,enemy in [('break-target','break_check','foe-b'),('state-target','status_check','foe-a')]:
            s=selection(p,ident,purpose,enemy,'check');s.update(interaction='observe_only');s['at']=dict(kind='check',action_ref=None)
            if purpose=='status_check':s['scope']['rule_ref']='rule'
            p['enemy_targets']['selections'].append(s)
        p=bind_plan(p);self.assertEqual(diagnostics(p,'configuration'),[])
        self.assertTrue(any('status_rules.rules[0].target.role_ref'==path for path in references(p,'foe-a')))
        self.assertFalse(any('Break 要求或目标' in d['message'] for d in review_plan(p)['diagnostics']))

    def test_unknown_count_old_attempt_entity_and_position_conflicts(self):
        p=enemy_plan();e,c=target_evidence(p)
        e['roster_complete']=None;self.assertEqual(target_run(p,ev=e,ctx=c)['outcome'],'unknown')
        for field,value in [('attempt_id','old'),('identity_generation',1)]:
            e,c=target_evidence(p);e['binding'][field]=value;self.assertEqual(target_run(p,ev=e,ctx=c)['outcome'],'unknown')
        e,c=target_evidence(p);e['enemies'][1]['entity_id']='impostor'
        self.assertEqual(target_run(p,ev=e,ctx=c)['outcome'],'unknown')
        e,c=target_evidence(p);e['enemies'][1]['screen_position']=1
        self.assertEqual(target_run(p,ev=e,ctx=c)['outcome'],'unknown')
        e,c=target_evidence(p);e['focus_entity_id']='entity-foe-a'
        self.assertEqual(target_run(p,ev=e,ctx=c)['outcome'],'fail')

    def test_unique_policy_checks_observation_not_plan_count(self):
        p=enemy_plan();p['enemy_targets']['selections'][0]['policy']='game_auto_unique';p=bind_plan(p)
        self.assertEqual(target_run(p)['outcome'],'unknown')
        e,c=target_evidence(p);e['enemies']=e['enemies'][1:]
        self.assertEqual(target_run(p,ev=e,ctx=c)['outcome'],'pass')

    def test_import_confirmation_version_binding_and_edit_invalidation(self):
        p=enemy_plan();p['script_input']=dict(requires_user_confirmation=True,source_text='hypothesis',review_status='applied_by_player');p=bind_plan(p)
        q=confirm_imported_draft(p);self.assertFalse(import_confirmation_valid(p));self.assertTrue(import_confirmation_valid(q))
        self.assertEqual(diagnostics(q,'configuration'),[])
        q=edit_enemy(q,'foe-a',display_name='changed');self.assertFalse(import_confirmation_valid(q))
        self.assertTrue(any(d['code']=='enemy_plan_binding' for d in diagnostics(q,'configuration')))

    def test_new_contract_cannot_be_ignored_by_old_handoff_or_01(self):
        from execution_plan import plan_preflight
        p=enemy_plan();req=build_request(p);self.assertIn('enemy_targets_contract',offline_review(req))
        self.assertEqual(preflight(req,None)['status'],'pause')
        r=plan_preflight(p,dict(first_turn=1,last_turn=1,plan_sha256=digest(p)))
        self.assertTrue(any(d['code']=='enemy_targets_consumer_pending' for d in r['diagnostics']))
        self.assertEqual(resolve_selection(p,'attack',*target_evidence(p))['outcome'],'unknown')


class PartyResultTests(unittest.TestCase):
    def test_retirement_and_actual_reserve_entry_both_required(self):
        p=party_plan();self.assertEqual(party_run(p)['outcome'],'pass')
        after,before,ctx=party_evidence(p);after['party_entities'][2].update(zone='back',slot=None,entry=None)
        r=party_run(p,after,before,ctx);self.assertEqual(r['outcome'],'fail')
        self.assertEqual([c['outcome'] for c in r['conditions'][:2]],['pass','fail'])

    def test_wrong_replacement_and_wrong_slot_do_not_pass(self):
        p=party_plan();a,b,c=party_evidence(p);a['party_entities'][2].update(zone='back',slot=None,entry=None)
        self.assertEqual(party_run(p,a,b,c)['outcome'],'fail')
        a,b,c=party_evidence(p);a['party_entities'][2]['slot']=3
        self.assertEqual(party_run(p,a,b,c)['outcome'],'fail')

    def test_guts_hp_zero_portrait_disappearance_are_not_death(self):
        p=party_plan();a,b,c=party_evidence(p);a['party_entities'][0].update(zone='front',slot=3,life='alive',retirement='not_retired',hp=0,guts_seen=True)
        self.assertEqual(party_run(p,a,b,c)['outcome'],'fail')
        a,b,c=party_evidence(p);a['party_entities'][0].update(zone='unknown',life='unknown',retirement='unknown',portrait_seen=False,hp=0)
        self.assertEqual(party_run(p,a,b,c)['outcome'],'unknown')

    def test_final_absence_differs_from_death_and_entry(self):
        p=party_plan('member_not_in_front');a,b,c=party_evidence(p);a['party_entities'][0].update(zone='back',life='alive',retirement='not_retired')
        self.assertEqual(party_run(p,a,b,c)['outcome'],'pass')
        p=party_plan('member_retired');a,b,c=party_evidence(p);a['party_entities'][0].update(zone='back',life='alive',retirement='not_retired')
        self.assertEqual(party_run(p,a,b,c)['outcome'],'fail')
        p=party_plan();a,b,c=party_evidence(p);a['party_entities'][2]['entry']['kind']='swap'
        self.assertEqual(party_run(p,a,b,c)['outcome'],'fail')

    def test_specified_cause_is_separate_and_requires_actor_victim_binding(self):
        p=party_plan('member_retired');p['status_rules']['rules'][0]['condition']['cause']=dict(mode='specified_event',kind='enemy_np',enemy_ref='foe-b',action_ref='synthetic-np');p=bind_plan(p)
        a,b,c=party_evidence(p);a['party_entities'][0]['cause']=dict(confirmed=True,kind='enemy_np',enemy_ref='foe-b',enemy_entity_id='entity-foe-b',action_ref='synthetic-np',event_id='event1',victim_entity_id='entity-guard')
        self.assertEqual(party_run(p,a,b,c)['outcome'],'pass')
        a['party_entities'][0]['cause']['action_ref']='different-action';self.assertEqual(party_run(p,a,b,c)['outcome'],'fail')
        a['binding']['actor_enemy_entity_id']='different-enemy';self.assertEqual(party_run(p,a,b,c)['outcome'],'unknown')

    def test_old_attempt_wrong_entity_late_or_partial_evidence_rejected(self):
        p=party_plan()
        for where,key,val in [('binding','attempt_id','old'),('sampling','captured_ms',800),('sampling','coverage','partial')]:
            a,b,c=party_evidence(p);a[where][key]=val;self.assertEqual(party_run(p,a,b,c)['outcome'],'unknown')
        a,b,c=party_evidence(p);a['party_entities'][2]['entity_id']='different'
        self.assertEqual(party_run(p,a,b,c)['outcome'],'unknown')
        a,b,c=party_evidence(p);b['party_complete']=False;self.assertEqual(party_run(p,a,b,c)['outcome'],'unknown')
        self.assertEqual(evaluate_rule(p,'rule',a,b,now_ms=1005,clock=CLOCK,mode='offline_fixture')['outcome'],'unknown')

    def test_final_formation_alive_actionable_independent(self):
        for op,member in [('member_in_front','member3'),('member_alive','member3'),('member_actionable','member3')]:
            p=party_plan(op);p['status_rules']['rules'][0]['condition'].update(member_ref=member,slot_policy='any');p=bind_plan(p)
            self.assertEqual(party_run(p)['outcome'],'pass')
        p=party_plan();p['status_rules']['rules'][0]['condition']=dict(condition_id='lineup',op='frontline_matches',lineup_mode='exact',expected_members=[dict(member_ref='member2',slot=2),dict(member_ref='member3',slot=1)]);p=bind_plan(p)
        self.assertEqual(party_run(p)['outcome'],'pass')
        a,b,c=party_evidence(p);a['party_entities'][2]['life']='unknown'
        self.assertEqual(party_run(p,a,b,c)['outcome'],'pass') # lineup alone does not require survival

    def test_required_checks_and_unsupported_retirement_remain_shared(self):
        p=party_plan();tid=p['turns'][0]['turn_id'];ids=required_checks(p,tid,'after_enemy_action',checkpoint_id='post')
        self.assertEqual(ids,['rule']);r=party_run(p);self.assertEqual(checkpoint_gate(ids,[r],r['gate_binding'])['outcome'],'pass')
        req=build_request(p);self.assertIn('party_retirement_results_v2',req['required_capabilities'])
        self.assertEqual(req['status_rules_contract']['executor_support'],'unsupported')
        self.assertFalse(preflight(req,None)['device_dispatch'])

    def test_v1_unknown_predicate_does_not_silently_gain_new_semantics(self):
        p=fixture('member_retired');a=evidence(p)
        self.assertEqual(evaluate_rule(p,'rule',a,now_ms=1005,clock=CLOCK,mode='offline_fixture')['outcome'],'unknown')
        q=upgrade_to_v2(p);self.assertEqual(p['status_rules']['schema_version'],'automata-status-rules-1')
        self.assertEqual(q['status_rules']['schema_version'],'automata-status-rules-2')
        self.assertNotEqual(q['status_rules']['plan_binding']['semantic_sha256'],bind_plan(q)['status_rules']['plan_binding']['semantic_sha256'])

    def test_pending_slot_and_dead_before_event_stay_unknown(self):
        p=party_plan();p['status_rules']['rules'][0]['condition']['children'][1].update(slot_policy='pending',slot=None);p=bind_plan(p)
        self.assertEqual(party_run(p)['outcome'],'unknown')
        self.assertTrue(any(d['path'].endswith('slot_policy') for d in review_plan(p)['diagnostics']))
        p=party_plan('member_retired');a,b,c=party_evidence(p);b['party_entities'][0].update(life='dead',zone='retired',slot=None,retirement='confirmed')
        self.assertEqual(party_run(p,a,b,c)['outcome'],'unknown')

    def test_combined_v2_import_confirmation_avoids_self_hash_and_still_invalidates(self):
        p=party_plan();p['script_input']=dict(requires_user_confirmation=True,source_text='synthetic D',review_status='applied_by_player')
        p=bind_plan(p);q=confirm_imported_draft(p)
        self.assertTrue(import_confirmation_valid(q));self.assertEqual(diagnostics(q,'configuration'),[])
        from status_rules import diagnostics as state_diagnostics
        self.assertFalse(any(d['code']=='status_plan_binding' for d in state_diagnostics(q,'configuration')))
        q['status_rules']['rules'][0]['condition']['children'][1]['slot']=2
        self.assertFalse(import_confirmation_valid(q));self.assertTrue(any(d['code']=='status_plan_binding' for d in state_diagnostics(q,'configuration')))

    def test_formal_schemas_and_new_plan_roundtrip(self):
        import jsonschema
        for name in ('enemy-targets-1','target-evidence-1','status-rules-2','status-evidence-2'):
            s=json.loads((ROOT/('schemas/'+name+'.schema.json')).read_text(encoding='utf-8'));jsonschema.Draft202012Validator.check_schema(s)
        for p in (enemy_plan(),party_plan()):
            validate(p)
            with tempfile.TemporaryDirectory() as d:
                f=Path(d)/'new.json';save_plan(p,f);self.assertEqual(load_plan(f),p)
        p=party_plan();a,b,c=party_evidence(p)
        for name,value in [('status-rules-2',p['status_rules']),('status-evidence-2',a),('status-evidence-2',b),('enemy-targets-1',p['enemy_targets']),('target-evidence-1',target_evidence(enemy_plan())[0])]:
            s=json.loads((ROOT/('schemas/'+name+'.schema.json')).read_text(encoding='utf-8'));jsonschema.Draft202012Validator(s).validate(value)


if __name__=='__main__':unittest.main()
