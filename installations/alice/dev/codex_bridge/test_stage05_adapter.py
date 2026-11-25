"""06 consumes actual 01/02/03 APIs; injected device, no subprocess or network."""
from copy import deepcopy
import json
from pathlib import Path
from unittest.mock import patch
import unittest
from task_service import TaskService
from task_model_host import run_checkpoint
from test_execution_results import ResultsTests
from test_execution_owned_runtime import LifecycleFake
from test_enemy_outcomes import fixture,evidence
from enemy_targets import bind_plan
from script_input import digest


class AdapterTests(ResultsTests):
    # Reuse 01 fixture builders/assertions, but do not collect inherited tests.
    def build(self,plan=None,mode='offline'):
        self.p=plan or fixture();rule=self.p['status_rules']['rules'][0]
        rule['requirements'].update(max_age_ms=1500,decision_deadline_ms=5000)
        rule['recovery'].update(max_elapsed_ms=1000,already_effective_action_refs=[])
        self.p=bind_plan(self.p);self.saved=self.root/'saved.json'
        self.saved.write_text(json.dumps(self.p),encoding='utf-8')
        self.service=TaskService(self.root/'service');self.scope=dict(first_turn=1,last_turn=1,plan_sha256=digest(self.p))
        self.expected=self.service.preflight(self.saved,self.scope)['binding']
        task=self.service.start_result_review(self.saved,self.scope,self.expected,'review')
        self.task_id=task['task_id'];self.fake=LifecycleFake();self.s=self.session();self.s.connect()
        self.r=self.service.executor.attach_owned_runtime(self.task_id,self.s,self.scope,mode=mode)
        self.b=self.r.bridge;self.service.bind_stage05_handle(self.task_id,self.r)
        self.bind();self.f=self.r.capture('initial')
        self.a,self.z,_=evidence(self.p);cp=rule['checkpoint'];stamp=self.f['capture_started']['now_ms']
        self.cp=dict(checkpoint_id=cp['checkpoint_id'],event_id='current-event',event_kind=cp['event']['kind'],
            phase=cp['phase'],stage='settled_event',event_ms=stamp-1,event_start_ms=stamp-25,event_end_ms=stamp-1,
            **{k:self.a['binding'][k] for k in ('enemy_action_id','actor_enemy_ref','actor_enemy_entity_id','enemy_action_ref','np_ref')})
        context,clock,_=self.r.results()._frame_context(self.state(),self.f,self.cp)
        for e in (self.a,self.z):
            e['clock']=clock;e['binding'].update({k:v for k,v in context.items() if k not in ('stage','party_entities','enemy_entities','event_start_ms','event_end_ms')})
            e['sampling'].update(frame_id=self.f['frame_id'],frame_sha256=self.f['sha256'],captured_ms=stamp,
                published_ms=self.f['consumer_readable']['now_ms'],algorithm_revision='SYNTHETIC:contract',evidence_id='SYNTHETIC:observation')
        for e in self.a.get('enemy_np_events',[]):
            e.update({k:self.a['binding'][k] for k in ('event_id','attempt_id')});e.update(start_ms=stamp-25,end_ms=stamp-1)
        return self.r

    def evaluate(self,source='offline_fixture',request_id='result',rows=None,legacy=None):
        reply=self.service.stage05_call(self.task_id,'evaluate_checkpoint',request_id=request_id,frame=self.f,
            checkpoint=self.cp,evidence_rows=rows if rows is not None else [dict(rule_id='rule',evidence=self.a)],
            legacy_checks=legacy,source=source)
        self.assertEqual(reply['status'],'returned',reply);return reply['result']

    def run_result(self,source='offline_fixture',request_id='result',rows=None,legacy=None):
        return self.evaluate(source,request_id,rows,legacy)

    def test_adapter_full_binding_gate_and_revalidation_no_advance(self):
        self.build();n=len(self.fake.calls);result=self.evaluate();self.assertEqual(result['gate']['outcome'],'pass')
        cp=self.service.open_checkpoint(self.task_id,result_key=result['checkpoint_key']);view=cp['feedback']
        self.assertEqual(view['context']['binding'],self.expected)
        self.assertEqual(view['context']['runtime_event']['entities'],self.r.event['entities'])
        self.assertIsNone(view['layers']['verified_facts']);self.assertTrue(view['layers']['offline_assertions'])
        self.service.apply_checkpoint_decision(self.task_id,dict(checkpoint_id=cp['checkpoint_id'],choice='continue_local'),'synthetic_process')
        self.assertEqual(self.state()['cursor'],0);self.assertEqual(len(self.fake.calls),n)
        with self.assertRaises(ValueError):self.service.queue_local_next(self.task_id)

    def test_candidate_unknown_only_pause_stop_no_context_patch(self):
        self.build();before=deepcopy(self.a);result=self.evaluate('candidate');self.assertEqual(result['gate']['outcome'],'unknown')
        cp=self.service.open_checkpoint(self.task_id,result_key=result['checkpoint_key'])
        self.assertEqual(cp['allowed_choices'],['pause','stop']);self.assertEqual(self.a,before)
        with self.assertRaises(ValueError):self.service.apply_checkpoint_decision(self.task_id,dict(checkpoint_id=cp['checkpoint_id'],choice='continue_local'),'synthetic_process')
        self.assertEqual(self.state()['cursor'],0)

    def test_late_exact_duplicate_reply_is_not_fresh_permission(self):
        self.build();result=self.evaluate();cp=self.service.open_checkpoint(self.task_id,result_key=result['checkpoint_key'])
        self.ms+=2000;self.assertEqual(self.evaluate(),result)  # 01 idempotency returns the original receipt.
        with self.assertRaises(Exception):self.service.apply_checkpoint_decision(self.task_id,dict(checkpoint_id=cp['checkpoint_id'],choice='continue_local'),'synthetic_process')
        self.assertTrue(self.service.task_status(self.task_id)['pause_requested']);self.assertEqual(self.state()['cursor'],0)

    def test_old_attempt_rejected(self):
        self.build();result=self.evaluate();cp=self.service.open_checkpoint(self.task_id,result_key=result['checkpoint_key'])
        with self.b.store.transaction() as db:
            s=self.b.store.state(db);s['quest_attempt_id']='other';self.b.store.save(db,s)
        with self.assertRaises(Exception):self.service.apply_checkpoint_decision(self.task_id,dict(checkpoint_id=cp['checkpoint_id'],choice='continue_local'),'synthetic_process')

    def test_frozen_plan_change_invalidates_confirmation(self):
        self.build();result=self.evaluate();cp=self.service.open_checkpoint(self.task_id,result_key=result['checkpoint_key'])
        Path(self.service.task_status(self.task_id)['frozen_path']).write_text('{}')
        with self.assertRaises(Exception):self.service.apply_checkpoint_decision(self.task_id,dict(checkpoint_id=cp['checkpoint_id'],choice='continue_local'),'synthetic_process')

    def test_entity_change_rejected(self):
        self.build();result=self.evaluate();cp=self.service.open_checkpoint(self.task_id,result_key=result['checkpoint_key'])
        self.r.event['entities']['member1']='other'
        with self.assertRaises(Exception):self.service.apply_checkpoint_decision(self.task_id,dict(checkpoint_id=cp['checkpoint_id'],choice='continue_local'),'synthetic_process')

    def test_clock_change_rejected(self):
        self.build();result=self.evaluate();cp=self.service.open_checkpoint(self.task_id,result_key=result['checkpoint_key'])
        self.s.lease.owner['domain_id']='9'*64
        with self.assertRaises(Exception):self.service.apply_checkpoint_decision(self.task_id,dict(checkpoint_id=cp['checkpoint_id'],choice='continue_local'),'synthetic_process')

    def test_generation_changed_and_missing_frame_pause(self):
        self.build()
        with self.b.store.transaction() as db:s=self.b.store.state(db);s['card_generation']+=1;self.b.store.save(db,s)
        reply=self.service.stage05_call(self.task_id,'evaluate_checkpoint',request_id='bad',frame=self.f,
            checkpoint=self.cp,evidence_rows=[dict(rule_id='rule',evidence=self.a)])
        self.assertNotEqual(reply['status'],'returned');self.assertTrue(self.service.task_status(self.task_id)['pause_requested'])

    def test_result_content_changed_invalidates_model_confirmation(self):
        self.build();result=self.evaluate();cp=self.service.open_checkpoint(self.task_id,result_key=result['checkpoint_key'])
        with self.b.store.transaction() as db:
            s=self.b.store.state(db);s['result_checkpoints'][result['checkpoint_key']]['audit_note']='changed';self.b.store.save(db,s)
        with self.assertRaisesRegex(ValueError,'evidence_changed'):
            self.service.apply_checkpoint_decision(self.task_id,dict(checkpoint_id=cp['checkpoint_id'],choice='continue_local'),'synthetic_process')

    def test_unknown_fake_provider_obeys_allowlist_and_no_true_model(self):
        self.build();r=self.evaluate('candidate');self.service.open_checkpoint(self.task_id,result_key=r['checkpoint_key'])
        n=len(self.fake.calls);result=run_checkpoint(self.service,self.task_id,'synthetic_process',timeout=5)
        self.assertEqual(result['status'],'completed',result);self.assertEqual(result['answer']['choice'],'pause')
        self.assertFalse(result['actual_model_call']);self.assertEqual(len(self.fake.calls),n)

    def test_real_api_fault_duplicate_stop_and_handle_lifetime(self):
        self.build();r=self.evaluate();self.assertEqual(self.evaluate(),r)
        self.assertEqual(len(self.state()['result_checkpoints']),1)
        reopened=TaskService(self.service.directory)
        with self.assertRaises(ValueError):reopened.stage05_call(self.task_id,'evaluate_checkpoint')
        cp=self.service.open_checkpoint(self.task_id,result_key=r['checkpoint_key']);n=len(self.fake.calls)
        self.service.stop_task(self.task_id);self.assertTrue(self.s.cancel.is_set())
        with self.assertRaises(Exception):self.service.apply_checkpoint_decision(self.task_id,dict(checkpoint_id=cp['checkpoint_id'],choice='continue_local'),'synthetic_process')
        self.assertEqual(len(self.fake.calls),n)

    def test_fail_only_configured_recovery_preview_no_close_tools(self):
        self.build();self.fail_np();r=self.evaluate();self.assertEqual(r['gate']['outcome'],'fail')
        n=len(self.fake.calls)
        reply=self.service.stage05_call(self.task_id,'result_recovery_preview',request_id='preview',
            checkpoint_key=r['checkpoint_key'],rule_id='rule',window=dict(recoverable=False,earliest_proven_ms=1,latest_rollback_ms=2))
        self.assertEqual(reply['status'],'returned');self.assertEqual(len(self.fake.calls),n)
        for method in ('lifecycle','capture','result_close','native_step','shell','touch','make_sl'):
            with self.assertRaises(ValueError):self.service.stage05_call(self.task_id,method)
        self.assertEqual(self.state()['result_recovery_domains']['rule']['attempts_used'],0)

    def test_explicit_review_dedupe_and_production_blocked(self):
        self.build();again=self.service.start_result_review(self.saved,self.scope,self.expected,'review-again')
        self.assertEqual(again['task_id'],self.task_id);self.assertFalse(again['task_created'])
        prod=self.service.start_task(self.saved,self.scope,self.expected,'production',device_id='instance:0')
        self.assertFalse(prod['task_created']);self.assertFalse(prod['execution_session_created'])
        self.assertNotIn('BBC',json.dumps(prod['blockers'],ensure_ascii=False))

    def test_all_six_checks_revalidated_but_review_still_cannot_execute(self):
        result,_=self.attack_case(False);self.assertEqual(len(result['gate']['required_checks']),6)
        cp=self.service.open_checkpoint(self.task_id,result_key=result['checkpoint_key'])
        self.assertIn('continue_local',cp['allowed_choices'])
        self.service.apply_checkpoint_decision(self.task_id,dict(checkpoint_id=cp['checkpoint_id'],choice='continue_local'),'synthetic_process')
        self.assertEqual(self.state()['cursor'],0)
        with self.assertRaises(ValueError):self.service.queue_local_next(self.task_id)

    def test_missing_extra_cannot_be_approved(self):
        result,_=self.attack_case(True);cp=self.service.open_checkpoint(self.task_id,result_key=result['checkpoint_key'])
        self.assertEqual(cp['allowed_choices'],['pause','stop'])
        with self.assertRaises(ValueError):self.service.apply_checkpoint_decision(self.task_id,dict(checkpoint_id=cp['checkpoint_id'],choice='continue_local'),'synthetic_process')

    def test_request_conflict_freezes_original_result_and_pending_unchanged(self):
        self.build();original=self.evaluate();self.fail_np()
        reply=self.service.stage05_call(self.task_id,'evaluate_checkpoint',request_id='result',frame=self.f,
            checkpoint=self.cp,evidence_rows=[dict(rule_id='rule',evidence=self.a)],source='offline_fixture')
        self.assertEqual(reply['result']['status'],'blocked')
        self.assertEqual(self.state()['result_checkpoints'][original['checkpoint_key']],original)
        self.assertTrue(self.state()['result_pause_latched']);self.assertEqual(self.state()['cursor'],0)

    def test_early_signal_not_formal_failure(self):
        self.build();self.fail_np();self.cp['stage']='early_local';r=self.evaluate()
        self.assertEqual(r['gate']['outcome'],'unknown')
        self.assertEqual(self.service.open_checkpoint(self.task_id,result_key=r['checkpoint_key'])['allowed_choices'],['pause','stop'])


# Do not rerun the 28 tests inherited from 01: only these new adapter cases.
def load_tests(loader,tests,pattern):
    suite=unittest.TestSuite()
    for name in AdapterTests.__dict__:
        if name.startswith('test_'):suite.addTest(AdapterTests(name))
    return suite
