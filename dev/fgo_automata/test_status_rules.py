from copy import deepcopy
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest

from turn_plan import new_plan,save_plan,load_plan,validate,review_plan,make_group
from plan_semantics import PlanValidationError,editor_diagnostics
from script_input import digest
from execution_handoff import build_request,preflight,offline_review
from status_rules import (schema,bind_plan,diagnostics,evaluate_rule,combine,checkpoint_gate,required_checks,recovery_preview)

ROOT=Path(__file__).parent
sys.path.insert(0,str(ROOT.parents[1]))
from tools.build_status_rule_drafts import draft

CLOCK=dict(host_id='offline-host',boot_id='offline-boot',domain='synthetic-ms',unit='ms')
GATE=dict(plan_sha256='a'*64,turn_id='offline-turn',wave=1,battle_turn=1,phase='player_attack_end',
    checkpoint_id='end',event_id='attack1',attempt_id='attempt1',collector_generation='collector1',identity_generation=0)


def fixture(op='present'):
    p=new_plan(1);p['title']='OFFLINE status fixture, not a real strategy'
    p['party']=p['party'][:2]
    for name,m in zip(['guard','caster'],p['party']):m.update(display_name=name,is_support=False)
    t=p['turns'][0];t['regular_actions']=[dict(action_id='cast',kind='skill',actor_ref='member2',skill=1,target_ref='member1')]
    t['sl_actions']=[dict(action_id='perturb',kind='skill',actor_ref='member2',skill=2,target_ref=None)]
    t['result_requirements']=dict(require_break=False,break_target=None)
    state=dict(kind='definition',provider='synthetic',region='TEST',catalog_revision='offline-1',definition_id=777,instance_ref=None)
    rule=dict(rule_id='rule',enabled=True,intent='synthetic condition',
        checkpoint=dict(checkpoint_id='post',turn_id=t['turn_id'],wave=1,battle_turn=1,phase='skill_resolution',
            event=dict(kind='after_skill_effect',action_ref='cast',operation_id=None)),
        target=dict(side='ally',role_ref='member1',entity_ref=None),
        condition=dict(condition_id='c1',op=op,state=state,effect_ref='effect1',metric='stacks',compare='gte',value=1),
        requirements=dict(baseline_checkpoint_id='pre',max_age_ms=100,baseline_max_age_ms=300,min_frames=1,
            coverage='complete',settled_required=True,decision_deadline_ms=50),
        recovery=dict(domain='after_skill',checkpoint_ref='restore-before-skill',window_status='verified',window_evidence_ref='OFFLINE-window',
            max_elapsed_ms=30,already_effective_action_refs=['cast'],retained_state_refs=[],replay_action_refs=[],
            perturbation=dict(kind='configured_actions',action_refs=['perturb'],group_refs=[]),
            budget=dict(mode='limited',limit=2,same_result_limit=3),repeat_changes_result='unknown'),
        branches={'pass':'continue','fail':'configured_sl','unknown':'pause'})
    p['status_rules']=dict(schema_version='automata-status-rules-1',plan_binding=None,rules=[rule])
    return bind_plan(p)


def evidence(p,presence='present',checkpoint='post'):
    r=p['status_rules']['rules'][0];cp=r['checkpoint']
    return dict(schema_version='automata-status-evidence-1',
        binding=dict(plan_sha256=digest(p),plan_id=p['plan_id'],revision=p['revision'],checkpoint_id=checkpoint,
            turn_id=cp['turn_id'],wave=1,battle_turn=1,phase=cp['phase'],event_kind=cp['event']['kind'],
            event_id='event1',event_ms=995 if checkpoint=='post' else 895,operation_id='operation1',action_ref='cast',attempt_id='attempt1',collector_generation='collector1',identity_generation=0),
        target=dict(side='ally',role_ref='member1',entity_id='entity-guard'),clock=deepcopy(CLOCK),
        sampling=dict(captured_ms=1000 if checkpoint=='post' else 900,published_ms=1001 if checkpoint=='post' else 901,
            frame_id='frame-'+checkpoint,frame_sha256='a'*64,roi=[0,0,10,10],coverage='complete',settled=True,
            stable_frames=2,algorithm_revision='OFFLINE-1',evidence_id='evidence-'+checkpoint),
        facts=[dict(condition_id='c1',state_ref=deepcopy(r['condition'].get('state')),proof_kind='state_instance' if presence=='present' else 'complete_search',
            presence=presence,instance_ids=['instance1'] if presence=='present' else [],stacks=1 if presence=='present' else 0,value=10)])


def run(p,e=None,b=None,**kw):
    return evaluate_rule(p,'rule',e if e is not None else evidence(p),b,now_ms=1005,clock=CLOCK,mode='offline_fixture',**kw)


def recovery_context(p,decision):
    return dict(plan_sha256=digest(p),rule_id='rule',attempt_id='attempt1',collector_generation='collector1',identity_generation=0,
        trigger_checkpoint_id=decision['binding']['checkpoint_id'],event_id=decision['binding']['event_id'],failure_evidence_id=decision['evidence_id'],target_entity_id='entity-guard',
        domain='after_skill',checkpoint_ref='restore-before-skill',recoverable=True,elapsed_ms=10,now_ms=1005,clock=deepcopy(CLOCK),
        attempts_used=0,same_result_count=0,applied_action_refs=['cast'],stopped=False)


class StatusContractTests(unittest.TestCase):
    def test_old_plan_bytes_hash_and_stop_remain_unchanged(self):
        path=ROOT/'plans/alice-max-t1-test-1.0.json';raw=path.read_bytes()
        self.assertEqual(hashlib.sha256(raw).hexdigest(),'d78d065d224f5e471be220a6a82ef05586fab8a840c9cf80461e35b2b4fc3b38')
        p=load_plan(path);before=deepcopy(p);self.assertNotIn('status_rules',p)
        self.assertEqual(review_plan(p)['turns'][0]['transition']['on_success'],'stop')
        self.assertNotIn('status_rules_contract',build_request(p))
        with tempfile.TemporaryDirectory() as d:
            copy=Path(d)/'copy.json';save_plan(p,copy);self.assertEqual(copy.read_bytes(),raw)
        self.assertEqual(p,before)

    def test_abc_are_preserved_pending_hypotheses_not_inherited_strategy(self):
        import jsonschema
        validator=jsonschema.Draft202012Validator(schema())
        for case in 'ABC':
            p=draft(case);self.assertEqual(list(validator.iter_errors(p['status_rules'])),[])
            validate(p);r=review_plan(p)
            self.assertTrue(r['draft_saveable']);self.assertFalse(r['configuration_complete'])
            self.assertEqual(r['executor_support']['status'],'blocked')
            self.assertIsNone(p['turns'][0]['sl_actions']);self.assertNotIn('quest_reentry',p)
            self.assertEqual(p['status_rules']['rules'][0]['recovery']['budget']['mode'],'pending')
            self.assertFalse(p['status_rules']['source']['game_mechanism_verified'])
            request=build_request(p);self.assertIn('status_rules_contract',request)
            self.assertEqual(preflight(request,None)['status'],'pause')
            self.assertIn('status_rules_contract',offline_review(request))
            with tempfile.TemporaryDirectory() as d:
                f=Path(d)/'draft.json';save_plan(p,f);self.assertEqual(load_plan(f),p)

    def test_bad_fields_duplicate_ids_and_atomic_save_have_specific_locations(self):
        p=fixture();p['status_rules']['rules'][0]['requirements']['max_age_ms']=-1
        with self.assertRaises(PlanValidationError) as exc:validate(p)
        self.assertTrue(any(d['path']=='status_rules.rules[0].requirements.max_age_ms' for d in exc.exception.diagnostics))
        q=fixture();q['status_rules']['rules'].append(deepcopy(q['status_rules']['rules'][0]))
        self.assertTrue(any(d['code']=='status_rule_id' for d in review_plan(q)['diagnostics']))
        q=fixture();q['status_rules']['schema_version']='future-2'
        self.assertFalse(review_plan(q)['draft_saveable'])
        q=fixture();q['status_rules']['rules']=None
        self.assertFalse(review_plan(q)['draft_saveable'])
        with tempfile.TemporaryDirectory() as d:
            f=Path(d)/'safe.json';save_plan(fixture(),f);raw=f.read_bytes()
            with self.assertRaises(ValueError):save_plan(p,f)
            self.assertEqual(f.read_bytes(),raw)

    def test_filled_data_still_blocks_01_consumer_and_direct_handoff(self):
        from execution_plan import plan_preflight
        p=fixture();request=build_request(p);self.assertEqual(diagnostics(p,'configuration'),[])
        d=next(x for x in request['plan_review']['diagnostics'] if x['code']=='status_rules_consumer_pending')
        self.assertEqual(d['rule_id'],'rule');self.assertEqual(d['turn_id'],p['turns'][0]['turn_id'])
        self.assertEqual(d['tab'],'状态条件（05待接）')
        scope=dict(first_turn=1,last_turn=1,plan_sha256=digest(p))
        r=plan_preflight(p,scope)
        self.assertTrue(any(x['code']=='status_rules_consumer_pending' for x in r['diagnostics']))
        self.assertFalse(r.get('device_dispatch',False))
        self.assertTrue(any(x.get('rule_id')=='rule' for x in editor_diagnostics(p)))

    def test_skill_rule_must_reference_action_in_its_own_turn(self):
        p=fixture();t=deepcopy(p['turns'][0]);t.update(turn_id='later',turn=2,battle_turn=2)
        t['regular_actions']=[dict(t['regular_actions'][0],action_id='later-cast')];t['sl_actions']=[]
        p['turns'].append(t);p['status_rules']['rules'][0]['checkpoint']['event']['action_ref']='later-cast';p=bind_plan(p)
        self.assertTrue(any(x['path'].endswith('event.action_ref') for x in diagnostics(p,'configuration')))
        e=evidence(p);e['binding']['action_ref']='later-cast'
        self.assertEqual(run(p,e)['outcome'],'unknown')

    def test_edit_invalidates_status_plan_binding_and_unknown_operator_stays_draft(self):
        p=fixture();p['title']='edited';self.assertTrue(any(d['code']=='status_plan_binding' for d in diagnostics(p,'configuration')))
        self.assertEqual(run(p)['outcome'],'unknown')
        p=fixture('future-condition');self.assertTrue(review_plan(p)['draft_saveable'])
        self.assertEqual(run(p)['outcome'],'unknown')
        self.assertEqual(preflight(build_request(p),None)['status'],'pause')


class StatusEvaluationTests(unittest.TestCase):
    def test_candidate_cannot_self_certify_or_request_game_input(self):
        p=fixture();e=evidence(p);e['verified']=True
        r=evaluate_rule(p,'rule',e,now_ms=1005,clock=CLOCK)
        self.assertEqual(r['outcome'],'unknown');self.assertFalse(r['execution_eligible']);self.assertFalse(r['device_dispatch'])

    def test_present_absent_no_icon_and_visibility(self):
        p=fixture('absent');e=evidence(p,'absent')
        self.assertEqual(run(p,e)['outcome'],'pass')
        e['sampling']['coverage']='partial';e['sampling']['stable_frames']=100
        self.assertEqual(run(p,e)['outcome'],'unknown')
        e=evidence(p);self.assertEqual(run(p,e)['outcome'],'fail')
        e['facts']=[];self.assertEqual(run(p,e)['outcome'],'unknown')
        e=evidence(p,'absent');e['facts'][0]['proof_kind']='icon_not_detected'
        self.assertEqual(run(p,e)['outcome'],'unknown')

    def test_conflicts_and_shared_icon_are_unknown(self):
        p=fixture();e=evidence(p);e['facts'].append(dict(e['facts'][0],presence='absent'))
        self.assertEqual(run(p,e)['outcome'],'unknown')
        e=evidence(p,'absent');e['facts'][0]['instance_ids']=['contradictory-instance']
        self.assertEqual(run(p,e)['outcome'],'unknown')
        e=evidence(p);e['facts'][0]['state_ref']['definition_id']=888
        self.assertEqual(run(p,e)['outcome'],'unknown')
        e=evidence(p);e['facts'][0]['state_ref'].update(kind='candidate',definition_id=None,candidates=[{'id':777},{'id':888}])
        self.assertEqual(run(p,e)['outcome'],'unknown')

    def test_retention_compares_instances_and_does_not_infer_cause(self):
        p=fixture('retained');before=evidence(p,checkpoint='pre');after=evidence(p)
        self.assertEqual(run(p,after,before)['outcome'],'pass')
        after['facts'][0]['instance_ids']=['another-instance']
        r=run(p,after,before);self.assertEqual(r['outcome'],'fail');self.assertEqual(r['mechanism_attribution'],'not_inferred')
        before['binding']['attempt_id']='old-attempt';self.assertEqual(run(p,after,before)['outcome'],'unknown')

    def test_baseline_must_precede_event_not_merely_latest_image(self):
        p=fixture('retained');before=evidence(p,checkpoint='pre');after=evidence(p)
        before['sampling'].update(captured_ms=998,published_ms=999)
        self.assertEqual(run(p,after,before)['outcome'],'unknown')

    def test_current_skill_gate_does_not_wait_for_later_skill_rules(self):
        p=fixture();r=deepcopy(p['status_rules']['rules'][0]);r['rule_id']='later-rule'
        r['checkpoint']['checkpoint_id']='post-later';r['checkpoint']['event']['action_ref']='later-cast'
        p['status_rules']['rules'].append(r)
        p['turns'][0]['regular_actions'].append(dict(p['turns'][0]['regular_actions'][0],action_id='later-cast'))
        p=bind_plan(p);tid=p['turns'][0]['turn_id']
        self.assertEqual(required_checks(p,tid,'after_skill_effect',checkpoint_id='post',action_ref='cast'),['rule'])
        self.assertIn('skill_checkpoint_binding_pending',required_checks(p,tid,'after_skill_effect'))

    def test_not_added_differs_from_not_increased(self):
        p=fixture('not_added');before=evidence(p,checkpoint='pre');after=evidence(p)
        after['facts'][0]['stacks']=2
        self.assertEqual(run(p,after,before)['outcome'],'pass')
        p['status_rules']['rules'][0]['condition']['op']='not_increased';p=bind_plan(p)
        before=evidence(p,checkpoint='pre');after=evidence(p);after['facts'][0]['stacks']=2
        self.assertEqual(run(p,after,before)['outcome'],'fail')
        p=fixture('not_added');before=evidence(p,checkpoint='pre');after=evidence(p);after['facts'][0]['instance_ids'].append('new-instance')
        self.assertEqual(run(p,after,before)['outcome'],'fail')
        before['facts'][0]['presence']='unknown';self.assertEqual(run(p,after,before)['outcome'],'unknown')

    def test_clock_event_break_phase_and_generation_mismatches_are_unknown(self):
        p=fixture();base=evidence(p)
        changes=[('binding','phase','enemy_action_end'),('binding','event_kind','after_break_trigger'),
                 ('binding','action_ref','another'),('binding','event_ms',700),('sampling','captured_ms',800),('sampling','settled',False),('clock','boot_id','old')]
        for key,field,value in changes:
            e=deepcopy(base);e[key][field]=value
            self.assertEqual(run(p,e)['outcome'],'unknown',(key,field))
        p=fixture('retained');before=evidence(p,checkpoint='pre');before['binding']['identity_generation']=1
        self.assertEqual(run(p,evidence(p),before)['outcome'],'unknown')

    def test_value_and_stacks_comparisons(self):
        for op in ('compare_stacks','compare_value'):
            p=fixture(op);self.assertEqual(run(p)['outcome'],'pass')
            p['status_rules']['rules'][0]['condition']['value']=100;p=bind_plan(p)
            self.assertEqual(run(p)['outcome'],'fail')

    def test_multi_effect_skill_partial_failure_and_no_miss_not_success(self):
        p=fixture();r=p['status_rules']['rules'][0]
        r['condition']=dict(condition_id='effects',op='all',children=[
            dict(condition_id='fx1',op='effect_succeeded',effect_ref='effect1'),
            dict(condition_id='fx2',op='effect_succeeded',effect_ref='effect2')])
        p=bind_plan(p);e=evidence(p)
        e['facts']=[dict(condition_id='fx1',proof_kind='effect_outcome',effect_ref='effect1',effect_result='success'),
                    dict(condition_id='fx2',proof_kind='effect_outcome',effect_ref='effect2',effect_result='failure')]
        result=run(p,e);self.assertEqual(result['outcome'],'fail')
        self.assertEqual([x['outcome'] for x in result['conditions'][:2]],['pass','fail'])
        e['facts'][1].pop('effect_result');e['facts'][1]['miss_seen']=False
        self.assertEqual(run(p,e)['outcome'],'unknown')
        e['facts'][1]['effect_result']='success';self.assertEqual(run(p,e)['outcome'],'pass')

    def test_three_value_all_any_and_independent_attack_requirements(self):
        self.assertEqual(combine([]),'unknown')
        for a in ('pass','fail','unknown'):
            for b in ('pass','fail','unknown'):
                self.assertEqual(combine([a,b]),'fail' if 'fail' in (a,b) else 'unknown' if 'unknown' in (a,b) else 'pass')
                self.assertEqual(combine([a,b],'any'),'pass' if 'pass' in (a,b) else 'unknown' if 'unknown' in (a,b) else 'fail')
        p=fixture();t=p['turns'][0];t['result_requirements']['require_break']=True
        g=make_group('member1','QAB');g['attack_sequence']=[dict(card_kind='normal',owner_ref='member1',color=c,require_critical=True) for c in 'QAB'];t['groups']=[g]
        ids=required_checks(p,t['turn_id'],'after_player_attack',g['group_id'])
        self.assertIn('break:'+t['turn_id'],ids);self.assertEqual(len([x for x in ids if x.startswith('critical:')]),3)
        rows=[dict(check_id=x,outcome='pass',evidence_scope='offline_fixture',gate_binding=deepcopy(GATE)) for x in ids]
        self.assertEqual(checkpoint_gate(ids,rows,GATE)['outcome'],'pass')
        rows[0]['outcome']='fail';self.assertEqual(checkpoint_gate(ids,rows,GATE)['outcome'],'fail')
        self.assertEqual(checkpoint_gate(ids,[],GATE)['outcome'],'unknown')

    def test_reliable_baseline_and_no_new_state_need_complete_coverage(self):
        p=fixture('not_added');p['status_rules']['rules'][0]['requirements']['coverage']='partial';p=bind_plan(p)
        before=evidence(p,checkpoint='pre');after=evidence(p)
        before['sampling']['coverage']='partial';before['sampling']['stable_frames']=100
        self.assertEqual(run(p,after,before)['outcome'],'unknown')
        before['sampling']['coverage']='complete';after['sampling']['coverage']='partial'
        self.assertEqual(run(p,after,before)['outcome'],'unknown')
        after['sampling']['coverage']='complete';after['facts'][0]['instance_ids']=None
        self.assertEqual(run(p,after,before)['outcome'],'unknown')

    def test_break_immediate_enemy_end_attack_end_and_next_player_turn_are_distinct(self):
        from status_rules import EVENT_PHASES
        for kind,phase in EVENT_PHASES.items():
            p=fixture();cp=p['status_rules']['rules'][0]['checkpoint'];cp['event']['kind']=kind;cp['phase']=phase;p=bind_plan(p)
            e=evidence(p);e['binding']['event_kind']=kind
            for key in ('attack_id','break_id','enemy_action_id'):e['binding'][key]='offline-'+key
            self.assertEqual(run(p,e)['outcome'],'pass',kind)
            e['binding']['phase']='another-phase';self.assertEqual(run(p,e)['outcome'],'unknown')

    def test_evidence_schema_and_freshness_cannot_be_repaired_by_flags(self):
        import jsonschema
        es=json.loads((ROOT/'schemas/status-evidence-1.schema.json').read_text(encoding='utf-8'))
        p=fixture();e=evidence(p);jsonschema.Draft202012Validator(es).validate(e)
        for update in [dict(captured_ms=1006),dict(published_ms=999),dict(frame_sha256='wrong'),dict(roi=None)]:
            q=deepcopy(e);q['sampling'].update(update);q.update(verified=True,confidence=1.0)
            self.assertEqual(run(p,q)['outcome'],'unknown')
        e['binding']['identity_generation']=True
        self.assertEqual(run(p,e)['outcome'],'unknown')
        rs=json.loads((ROOT/'schemas/status-check-result-1.schema.json').read_text(encoding='utf-8'))
        jsonschema.Draft202012Validator(rs).validate(run(p,e))

    def test_stage_gate_keeps_conflicts_unknown_and_definite_failure_independent(self):
        def row(key,value):return dict(check_id=key,outcome=value,evidence_scope='offline_fixture',gate_binding=deepcopy(GATE))
        ids=['state','break','critical']
        values=[row('state','pass'),row('state','fail'),row('break','pass'),row('critical','pass')]
        self.assertEqual(checkpoint_gate(ids,values,GATE)['outcome'],'unknown')
        values[-1]['outcome']='fail'
        self.assertEqual(checkpoint_gate(ids,values,GATE)['outcome'],'fail')
        values=[row(k,'pass') for k in ids];values[0]['evidence_scope']='candidate'
        self.assertFalse(checkpoint_gate(ids,values,GATE)['may_advance_offline'])
        values=[row(k,'pass') for k in ids];values[0]['gate_binding']['attempt_id']='before-SL'
        self.assertEqual(checkpoint_gate(ids,values,GATE)['outcome'],'unknown')


class RecoveryDomainTests(unittest.TestCase):
    def setUp(self):
        self.p=fixture();self.decision=run(self.p,evidence(self.p,'absent'))
        self.ctx=recovery_context(self.p,self.decision)
    def preview(self,p=None,c=None,d=None):
        return recovery_preview(p or self.p,'rule',d or self.decision,c or self.ctx,mode='offline_fixture')
    def test_explicit_offline_proposal_never_dispatches_or_guarantees_change(self):
        result=self.preview();self.assertEqual(result['status'],'offline_proposal_only')
        self.assertFalse(result['device_dispatch']);self.assertEqual(result['proposal']['repeat_changes_result'],'unknown')
        self.assertEqual(recovery_preview(self.p,'rule',self.decision,self.ctx)['status'],'blocked')
    def test_window_domain_applied_actions_and_stop(self):
        for key,value in [('domain','after_enemy_action'),('elapsed_ms',31),('recoverable',False),
                          ('applied_action_refs',['cast','perturb']),('stopped',True),('attempt_id','other')]:
            c=deepcopy(self.ctx);c[key]=value;self.assertEqual(self.preview(c=c)['status'],'blocked',key)
    def test_pending_unlimited_and_same_result_budgets_are_distinct(self):
        p=deepcopy(self.p);p['status_rules']['rules'][0]['recovery']['budget']['mode']='pending';p=bind_plan(p)
        decision=run(p,evidence(p,'absent'));ctx=recovery_context(p,decision)
        self.assertEqual(self.preview(p,ctx,decision)['status'],'blocked')
        p['status_rules']['rules'][0]['recovery']['budget'].update(mode='unlimited',limit=None);p=bind_plan(p)
        decision=run(p,evidence(p,'absent'));ctx=recovery_context(p,decision);ctx['attempts_used']=10000
        self.assertEqual(self.preview(p,ctx,decision)['status'],'offline_proposal_only')
        ctx['same_result_count']=3;self.assertEqual(self.preview(p,ctx,decision)['status'],'blocked')
    def test_enemy_action_cannot_be_replayed_by_card_group_cursor(self):
        p=deepcopy(self.p);rec=p['status_rules']['rules'][0]['recovery'];rec['domain']='after_enemy_action';rec['perturbation'].update(kind='retry_card_group',group_refs=['some-group'])
        p=bind_plan(p);decision=run(p,evidence(p,'absent'));ctx=recovery_context(p,decision);ctx['domain']='after_enemy_action'
        self.assertIn('enemy_event_is_not_card_retry',self.preview(p,ctx,decision)['reasons'])

    def test_pending_state_budget_does_not_inherit_quest_or_turn_sl(self):
        p=deepcopy(self.p);p['quest_reentry']=dict(enabled=True,quest_identity='OFFLINE',region='JP',max_reentries=None,max_support_refreshes=None,timeout_ms=180000)
        p['status_rules']['rules'][0]['recovery']['budget'].update(mode='pending',limit=None)
        p=bind_plan(p);d=run(p,evidence(p,'absent'));c=recovery_context(p,d)
        self.assertIn('retry_budget_pending',self.preview(p,c,d)['reasons'])
        p['status_rules']['rules'][0]['recovery']['perturbation']['action_refs']=None;p=bind_plan(p)
        self.assertTrue(any(x['path'].endswith('perturbation.action_refs') for x in diagnostics(p,'configuration')))

    def test_player_pause_branch_and_old_failure_cannot_be_changed_into_sl(self):
        p=deepcopy(self.p);p['status_rules']['rules'][0]['branches']['fail']='pause';p=bind_plan(p)
        d=run(p,evidence(p,'absent'));c=recovery_context(p,d)
        self.assertIn('configured_sl_branch_not_enabled',self.preview(p,c,d)['reasons'])
        c=deepcopy(self.ctx);c['failure_evidence_id']='other'
        self.assertEqual(self.preview(c=c)['status'],'blocked')
        c=deepcopy(self.ctx);c['clock']['boot_id']='another-boot'
        self.assertEqual(self.preview(c=c)['status'],'blocked')

    def test_missing_restore_point_unknown_actions_and_incomplete_progress_block(self):
        p=deepcopy(self.p);p['status_rules']['rules'][0]['recovery']['checkpoint_ref']=None;p=bind_plan(p)
        d=run(p,evidence(p,'absent'));c=recovery_context(p,d);c['checkpoint_ref']=None
        self.assertEqual(self.preview(p,c,d)['status'],'blocked')
        p=deepcopy(self.p);p['status_rules']['rules'][0]['recovery']['perturbation']['action_refs']=['unknown-action'];p=bind_plan(p)
        d=run(p,evidence(p,'absent'));c=recovery_context(p,d)
        self.assertIn('recovery_action_or_group_reference_unknown',self.preview(p,c,d)['reasons'])
        c=deepcopy(self.ctx);c['applied_action_refs']=[]
        self.assertIn('applied_action_progress_incomplete',self.preview(c=c)['reasons'])


if __name__=='__main__':unittest.main()
