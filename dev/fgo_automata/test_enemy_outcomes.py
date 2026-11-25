from copy import deepcopy
import hashlib
import json
from pathlib import Path
import tempfile
import unittest

from enemy_outcomes import configured_sl_action_refs,set_rule_sl_actions
from enemy_targets import bind_plan,references,remove_enemy,EnemyReferenceError
from status_rules import (upgrade_to_v3,evaluate_rule,diagnostics,schema,required_checks,checkpoint_gate)
from test_enemy_retirement import party_plan,party_evidence
from test_status_rules import CLOCK,GATE
from script_input import digest,confirm_imported_draft,import_confirmation_valid
from turn_plan import validate,load_plan,save_plan,review_plan
from execution_handoff import build_request,preflight,offline_review

ROOT=Path(__file__).parent


def fixture(op='enemy_np_victim_excluded'):
    p=upgrade_to_v3(party_plan());r=p['status_rules']['rules'][0]
    r['target']=dict(side='enemy',role_ref='foe-b',entity_ref=None)
    r['checkpoint']['event'].update(np_ref='SYNTHETIC-np',victim_ref=None)
    r['condition']=dict(condition_id='outcome',op=op,enemy_ref='foe-b',member_refs=['member1'])
    return bind_plan(p)


def evidence(p):
    a,z,ctx=party_evidence(p)
    for e in (a,z):
        e['schema_version']='automata-status-evidence-3';e['target']=dict(side='enemy',role_ref='foe-b',entity_id='entity-foe-b')
        e['binding'].update(np_ref='SYNTHETIC-np',victim_ref=None,victim_entity_id=None)
    b=a['binding'];ctx.update({k:b[k] for k in ('enemy_action_id','actor_enemy_ref','actor_enemy_entity_id','enemy_action_ref','np_ref')})
    ctx.update(event_start_ms=970,event_end_ms=995)
    np={k:b[k] for k in ('enemy_action_id','actor_enemy_ref','actor_enemy_entity_id','enemy_action_ref','np_ref','event_id','attempt_id')}
    np.update(start_ms=970,end_ms=995,effect_scope='single',event_complete=True,recipient_coverage='complete',
              coverage_evidence_refs=['SYNTHETIC-complete-interval'],
              recipient_proof='direct_received_event',recipients=[dict(member_ref='member2',entity_id='entity-caster')],
              aim_entities=[dict(member_ref='member1',entity_id='entity-guard')])
    a['enemy_np_events']=[np]
    return a,z,ctx


def run(p,a=None,z=None,ctx=None,mode='offline_fixture'):
    aa,zz,cc=evidence(p)
    return evaluate_rule(p,'rule',a if a is not None else aa,z if z is not None else zz,
        now_ms=1005,clock=CLOCK,context=ctx if ctx is not None else cc,mode=mode)


class EnemyOutcomeTests(unittest.TestCase):
    def test_explicit_upgrade_no_default_migration_or_old_op_promotion(self):
        p=party_plan();old=deepcopy(p);q=upgrade_to_v3(p)
        self.assertEqual(p,old);self.assertEqual(q['status_rules']['rules'],p['status_rules']['rules'])
        self.assertTrue(diagnostics(q,'configuration'))
        p['status_rules']['rules'][0]['condition']=dict(condition_id='c',op='enemy_defeated',enemy_ref='foe-b')
        self.assertTrue(any(d['path'].endswith('.op') for d in diagnostics(bind_plan(p),'configuration')))

    def test_excluded_pass_and_hit_fail_regardless_damage_or_aim(self):
        p=fixture();self.assertEqual(run(p)['outcome'],'pass')
        a,z,c=evidence(p);f=a['enemy_np_events'][0]
        f['recipients']=[dict(member_ref='member1',entity_id='entity-guard',damage=0,hp_delta=0,immune=True)]
        self.assertEqual(run(p,a,z,c)['outcome'],'fail')
        f['recipients']=[];f['recipient_proof']='hp_unchanged'
        self.assertEqual(run(p,a,z,c)['outcome'],'unknown')

    def test_inclusion_positive_partial_and_negative_complete(self):
        p=fixture('enemy_np_victim_included');a,z,c=evidence(p);f=a['enemy_np_events'][0]
        self.assertEqual(run(p,a,z,c)['outcome'],'fail')
        f['recipient_coverage']='partial';self.assertEqual(run(p,a,z,c)['outcome'],'unknown')
        f['recipients']=[dict(member_ref='member1',entity_id='entity-guard')]
        self.assertEqual(run(p,a,z,c)['outcome'],'pass')

    def test_exclusion_needs_full_event_and_coverage(self):
        p=fixture()
        for field,value in [('event_complete',None),('recipient_coverage','partial'),('start_ms',None),('effect_scope','all'),('coverage_evidence_refs',[])]:
            a,z,c=evidence(p);a['enemy_np_events'][0][field]=value
            with self.subTest(field=field):self.assertEqual(run(p,a,z,c)['outcome'],'unknown')

    def test_missing_np_actor_current_entity_or_timing_unknown(self):
        p=fixture()
        for key in ('actor_enemy_ref','actor_enemy_entity_id','enemy_action_ref','np_ref','enemy_action_id','event_end_ms'):
            a,z,c=evidence(p);c.pop(key)
            with self.subTest(key=key):self.assertEqual(run(p,a,z,c)['outcome'],'unknown')
        a,z,c=evidence(p);c['enemy_entities']['foe-b']='other';self.assertEqual(run(p,a,z,c)['outcome'],'unknown')
        a,z,c=evidence(p);a['binding']['attempt_id']='old';self.assertEqual(run(p,a,z,c)['outcome'],'unknown')

    def test_other_np_not_merged_same_turn_and_conflict_unknown(self):
        p=fixture();a,z,c=evidence(p);other=deepcopy(a['enemy_np_events'][0])
        other.update(enemy_action_id='other-np',actor_enemy_ref='foe-a',recipients=[dict(member_ref='member1',entity_id='entity-guard')])
        a['enemy_np_events'].append(other);self.assertEqual(run(p,a,z,c)['outcome'],'pass')
        other['enemy_action_id']=a['binding']['enemy_action_id'];self.assertEqual(run(p,a,z,c)['outcome'],'unknown')

    def test_recipient_set_null_empty_duplicate_and_impostor(self):
        p=fixture()
        for value,expected in [(None,'unknown'),([],'pass'),([dict(member_ref='member2',entity_id='fake')],'unknown')]:
            a,z,c=evidence(p);a['enemy_np_events'][0]['recipients']=value
            self.assertEqual(run(p,a,z,c)['outcome'],expected)
        a,z,c=evidence(p);a['enemy_np_events'][0]['recipients']*=2;self.assertEqual(run(p,a,z,c)['outcome'],'unknown')
        for value in (None,[]):
            q=deepcopy(p);q['status_rules']['rules'][0]['condition']['member_refs']=value;q=bind_plan(q)
            self.assertEqual(run(q)['outcome'],'unknown');self.assertTrue(diagnostics(q,'configuration'))

    def test_final_defeat_not_break_or_hp_zero(self):
        p=fixture('enemy_defeated');a,z,c=evidence(p)
        f=dict(enemy_ref='foe-b',entity_id='entity-foe-b',event_id='event1',attempt_id='attempt1',
               result='defeated',proof_kind='final_defeat_resolution',all_gauges_resolved=True)
        a['enemy_outcomes']=[f];self.assertEqual(run(p,a,z,c)['outcome'],'pass')
        for change in [dict(proof_kind='break'),dict(proof_kind='hp_zero'),dict(all_gauges_resolved=None),dict(entity_id='fake')]:
            a['enemy_outcomes']=[dict(f,**change)]
            self.assertEqual(run(p,a,z,c)['outcome'],'unknown')
        a['enemy_outcomes']=[dict(f,result='not_defeated')];self.assertEqual(run(p,a,z,c)['outcome'],'fail')
        a['enemy_outcomes']=[f,dict(f,result='not_defeated')];self.assertEqual(run(p,a,z,c)['outcome'],'unknown')

    def test_appearance_no_unique_buff_id_needed(self):
        p=fixture('appearance_absent');r=p['status_rules']['rules'][0]
        r['condition']['state']=dict(kind='visual_appearance',appearance_id='bufficon_334',asset_sha256='a'*64,asset_revision='synthetic')
        p=bind_plan(p);a,z,c=evidence(p)
        f=dict(condition_id='outcome',state_ref=deepcopy(r['condition']['state']),presence='absent',proof_kind='appearance_complete_search',search_complete=True,occluded=False)
        a['facts']=[f];self.assertEqual(run(p,a,z,c)['outcome'],'pass')
        f.update(presence='present',proof_kind='appearance_match');self.assertEqual(run(p,a,z,c)['outcome'],'fail')
        f.update(presence='absent',proof_kind='appearance_complete_search',search_complete=False)
        self.assertEqual(run(p,a,z,c)['outcome'],'unknown')
        f.update(search_complete=True,occluded=True);self.assertEqual(run(p,a,z,c)['outcome'],'unknown')
        f.update(occluded=False);a['facts'].append(dict(f,presence='present',proof_kind='appearance_match'))
        self.assertEqual(run(p,a,z,c)['outcome'],'unknown')

    def test_appearance_wrong_icon_unsettled_or_unspecified_skill_unknown(self):
        p=fixture('appearance_present');r=p['status_rules']['rules'][0]
        r['condition']['state']=dict(kind='visual_appearance',appearance_id='hive',asset_sha256='a'*64,asset_revision='synthetic')
        p=bind_plan(p);a,z,c=evidence(p);a['facts']=[dict(condition_id='outcome',state_ref=dict(r['condition']['state'],asset_sha256='b'*64),presence='present',proof_kind='appearance_match',occluded=False)]
        self.assertEqual(run(p,a,z,c)['outcome'],'unknown')
        a['sampling']['settled']=False;self.assertEqual(run(p,a,z,c)['outcome'],'unknown')
        r=p['status_rules']['rules'][0];r['checkpoint']['event']['enemy_action_ref']=None;p=bind_plan(p)
        self.assertEqual(run(p)['outcome'],'unknown')

    def test_optional_no_retirement_not_implied_by_np_exclusion(self):
        p=fixture();a,z,c=evidence(p)
        # member1 is dead in this party fixture but was not the NP recipient.
        self.assertEqual(a['party_entities'][0]['life'],'dead')
        self.assertEqual(run(p,a,z,c)['outcome'],'pass')

    def test_forbidden_retirement_reuses_v2_and_requires_complete_lifecycle(self):
        p=upgrade_to_v3(party_plan());r=p['status_rules']['rules'][0]
        r['condition']=dict(condition_id='no-death',op='member_not_retired',member_ref='member1');p=bind_plan(p)
        a,z,c=party_evidence(p)
        for e in (a,z):e['schema_version']='automata-status-evidence-3'
        self.assertEqual(run(p,a,z,c)['outcome'],'fail')
        a['party_entities']=deepcopy(z['party_entities']);self.assertEqual(run(p,a,z,c)['outcome'],'unknown')
        a['party_entities'][0].update(lifecycle_complete=True,lifecycle_event_id='event1')
        self.assertEqual(run(p,a,z,c)['outcome'],'pass')
        a['party_entities'][0].update(life='unknown',hp=0,guts=True)
        self.assertEqual(run(p,a,z,c)['outcome'],'unknown')

    def test_any_retirement_and_entry_are_separate_v2_checks(self):
        p=upgrade_to_v3(party_plan());r=p['status_rules']['rules'][0]
        r['condition']['children'][0]=dict(condition_id='any-death',op='any',children=[dict(condition_id='d'+m,op='member_retired',member_ref=m,cause=dict(mode='any_confirmed')) for m in ('member1','member2')])
        p=bind_plan(p);a,z,c=party_evidence(p)
        for e in (a,z):e['schema_version']='automata-status-evidence-3'
        self.assertEqual(run(p,a,z,c)['outcome'],'pass')
        a['party_entities'][2]=deepcopy(z['party_entities'][2]);self.assertEqual(run(p,a,z,c)['outcome'],'fail')

    def test_save_review_import_and_scope_do_not_enable_production(self):
        from execution_plan import plan_preflight
        p=fixture();p['script_input']=dict(requires_user_confirmation=True,source_text='draft');p=bind_plan(p)
        self.assertFalse(import_confirmation_valid(p));q=confirm_imported_draft(p);self.assertTrue(import_confirmation_valid(q))
        q['status_rules']['rules'][0]['enabled']=False;self.assertFalse(import_confirmation_valid(q));q=bind_plan(q)
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'draft.json';save_plan(q,path);self.assertEqual(load_plan(path),q)
        report=review_plan(q,capabilities={'enemy_action_results_v3':True})
        self.assertTrue(report['draft_saveable']);self.assertFalse(report['execution_eligible'])
        self.assertTrue(any(d['code']=='enemy_outcome_consumer_pending' for d in report['diagnostics']))
        scope=dict(first_turn=1,last_turn=1,plan_sha256=digest(q));pre=plan_preflight(q,scope)
        self.assertTrue(any(d['code']=='enemy_outcome_consumer_pending' for d in pre['diagnostics']))
        req=build_request(q);self.assertIn('enemy_action_results_v3',req['required_capabilities'])
        self.assertEqual(req['status_rules_contract']['executor_support'],'unsupported')
        self.assertEqual(preflight(req,None)['status'],'pause');self.assertIn('status_rules_contract',offline_review(req))
        self.assertEqual(run(p,mode='candidate')['outcome'],'unknown')

    def test_errors_locate_leaf_and_delete_reference(self):
        p=fixture();p['status_rules']['rules'][0]['condition']['member_refs']=['not-in-party'];p=bind_plan(p)
        ds=diagnostics(p,'configuration');self.assertTrue(any(d['path'].endswith('.condition.member_refs') and d['turn_id']==p['turns'][0]['turn_id'] for d in ds))
        self.assertIn('status_rules.rules[0].condition.enemy_ref',references(p,'foe-b'))
        with self.assertRaises(EnemyReferenceError):remove_enemy(p,'foe-b')

    def test_np_configuration_must_identify_actor_action_and_members(self):
        p=fixture();r=p['status_rules']['rules'][0]
        for key in ('actor_enemy_ref','np_ref','enemy_action_ref'):
            q=deepcopy(p);q['status_rules']['rules'][0]['checkpoint']['event'][key]=None;q=bind_plan(q)
            self.assertTrue(diagnostics(q,'configuration'));self.assertEqual(run(q)['outcome'],'unknown')
        r['condition']['op']='unknown_future_op';p=bind_plan(p)
        self.assertTrue(diagnostics(p,'configuration'));self.assertEqual(run(p)['outcome'],'unknown')

    def test_examples_preserve_pending_and_original_fsr_attack(self):
        samples=ROOT/'plans/enemy-outcome-examples'
        for f in samples.glob('*.json'):
            p=load_plan(f);review=review_plan(p)
            self.assertTrue(review['draft_saveable']);self.assertFalse(review['configuration_complete'])
            self.assertFalse(review['execution_eligible']);self.assertFalse(import_confirmation_valid(p))
            self.assertTrue(all((r.get('recovery') or {}).get('budget',{}).get('mode')=='pending' for r in p['status_rules']['rules']))
        original=load_plan(ROOT/'evidence/fsr_learning2_20261028/review-03/fsr2-t3-plan-review.json')
        p=load_plan(samples/'fsr-original-no-bx.json');self.assertEqual(p['turns'],original['turns'])
        self.assertEqual(len(p['status_rules']['rules']),2)
        self.assertFalse(any(c.get('op','').startswith('member_') for c in [r['condition'] for r in p['status_rules']['rules']]))
        q=load_plan(samples/'fsr-hive-appearance.json');state=q['status_rules']['rules'][0]['condition']['state']
        self.assertNotIn('definition_id',state);self.assertEqual(hashlib.sha256(Path(state['asset_ref']).read_bytes()).hexdigest(),state['asset_sha256'])

    def test_independent_rules_same_event_need_both_and_conflicts_block(self):
        from status_rules import GATE_KEYS
        p=fixture();r=deepcopy(p['status_rules']['rules'][0]);r['rule_id']='optional-other-condition'
        p['status_rules']['rules'].append(r);p=bind_plan(p);a,z,c=evidence(p)
        good=run(p,a,z,c);bad=evaluate_rule(p,r['rule_id'],a,z,now_ms=1005,clock=CLOCK,context=c,mode='offline_fixture')
        bad['outcome']='fail'
        ids=required_checks(p,p['turns'][0]['turn_id'],'after_enemy_action')
        self.assertEqual(ids,['rule',r['rule_id']])
        binding={k:a['binding'][k] for k in GATE_KEYS}
        self.assertEqual(checkpoint_gate(ids,[good,bad],binding)['outcome'],'fail')
        self.assertEqual(checkpoint_gate(ids,[good],binding)['outcome'],'unknown')
        clash=dict(good,outcome='fail')
        self.assertEqual(checkpoint_gate(['rule'],[good,clash],binding)['outcome'],'unknown')

    def test_sl_action_refs_only_from_actual_turn_without_budget_inheritance(self):
        p=fixture();self.assertEqual(configured_sl_action_refs(p,p['turns'][0]['turn_id']),['perturb'])
        p['status_rules']['rules'][0]['recovery']['perturbation']['future_option']='preserve'
        p=set_rule_sl_actions(p,'rule',['perturb']);self.assertEqual(p['status_rules']['rules'][0]['recovery']['perturbation']['action_refs'],['perturb'])
        self.assertEqual(p['status_rules']['rules'][0]['recovery']['perturbation']['future_option'],'preserve')
        with self.assertRaises(ValueError):set_rule_sl_actions(p,'rule',['alice-skill3'])
        q=deepcopy(p);q['status_rules']['rules'][0]['recovery']['perturbation']['action_refs']=['cast'];q=bind_plan(q)
        self.assertTrue(any(d['path'].endswith('.recovery.perturbation.action_refs') for d in diagnostics(q,'configuration')))
        p['turns'][0]['sl_actions']=None;self.assertIsNone(configured_sl_action_refs(p,p['turns'][0]['turn_id']))
        q=set_rule_sl_actions(p,'rule',[]);self.assertEqual(q['status_rules']['rules'][0]['recovery']['perturbation']['action_refs'],[])
        p['turns'][0]['sl_actions']=[];self.assertEqual(configured_sl_action_refs(p,p['turns'][0]['turn_id']),[])

    def test_required_bnb_break_extra_and_each_rule_independent(self):
        f=ROOT/'evidence/fsr_learning2_20261028/review-03/fsr2-t3-plan-review.json';raw=f.read_bytes();p=load_plan(f);q=upgrade_to_v3(p)
        t=q['turns'][0];g=t['groups'][0];seq=g['attack_sequence']
        self.assertEqual([x.get('require_critical') for x in seq],[True,None,True])
        ids=required_checks(q,t['turn_id'],'after_player_attack',g['group_id'])
        for key in ('critical:'+g['group_id']+':0','critical:'+g['group_id']+':2','break:'+t['turn_id'],'extra_resolution:'+t['turn_id'],'fsr2-saber-defeated'):self.assertIn(key,ids)
        self.assertNotIn('critical:'+g['group_id']+':1',ids)
        binding=deepcopy(GATE);results=[dict(check_id=k,outcome='pass',evidence_scope='offline_fixture',gate_binding=binding) for k in ids]
        results[-1]['outcome']='fail';self.assertEqual(checkpoint_gate(ids,results,binding)['outcome'],'fail')
        self.assertEqual(f.read_bytes(),raw)

    def test_formal_schemas_and_malformed_node_types(self):
        import jsonschema
        p=fixture();a,z,c=evidence(p)
        for name,value in [('status-rules-3',p['status_rules']),('status-evidence-3',a)]:
            s=json.loads((ROOT/'schemas'/(name+'.schema.json')).read_text(encoding='utf-8'))
            jsonschema.Draft202012Validator.check_schema(s);self.assertEqual(list(jsonschema.Draft202012Validator(s).iter_errors(value)),[])
        a['enemy_np_events']=[None];self.assertEqual(run(p,a,z,c)['outcome'],'unknown')
        p['status_rules']['rules'][0]['condition']['member_refs']=42
        self.assertTrue(diagnostics(p,'structure'))


if __name__=='__main__':unittest.main()
