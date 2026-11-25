"""Synthetic current-owner contracts only; no real device/model calls."""
from copy import deepcopy
import unittest
from unittest.mock import patch
from pathlib import Path
import test_device_session as devices
from test_execution_owned_runtime import LifecycleFake
from test_enemy_outcomes import fixture,evidence
from test_enemy_retirement import target_evidence
from enemy_targets import bind_plan
from execution_plan import PlanBridge
from execution_owned_runtime import OwnedRuntime
from execution_results import candidate_review
from device_session import DeviceError
from script_input import digest
from status_rules import GATE_KEYS


class ResultsTests(unittest.TestCase):
    setUp=devices.DeviceTests.setUp
    now=devices.DeviceTests.now
    session=devices.DeviceTests.session

    def build(self,plan=None,mode='offline'):
        self.p=plan or fixture()
        r=self.p['status_rules']['rules'][0]
        r['requirements'].update(max_age_ms=1500,decision_deadline_ms=5000)
        r['recovery'].update(max_elapsed_ms=1000,already_effective_action_refs=[])
        self.p=bind_plan(self.p)
        self.fake=LifecycleFake();self.s=self.session();self.s.connect()
        self.b=PlanBridge(self.root/'bridge');self.scope=dict(first_turn=1,last_turn=1,plan_sha256=digest(self.p))
        self.b.initialize_plan(self.p,self.scope,result_review_only=True)
        self.r=OwnedRuntime(self.b,self.s,self.scope,mode=mode)
        self.bind()
        self.f=self.r.capture('initial')
        self.a,self.z,old=evidence(self.p)
        cp=r['checkpoint'];kind=cp['event']['kind'];stamp=self.f['capture_started']['now_ms']
        self.cp=dict(checkpoint_id=cp['checkpoint_id'],event_id='current-event',event_kind=kind,
            phase=cp['phase'],stage='settled_event',event_ms=stamp-1,
            event_start_ms=stamp-25,event_end_ms=stamp-1,**{
                k:self.a['binding'][k] for k in ('enemy_action_id','actor_enemy_ref','actor_enemy_entity_id','enemy_action_ref','np_ref')})
        context,clock,now=self.r.results()._frame_context(self.state(),self.f,self.cp)
        for e in (self.a,self.z):
            e['clock']=clock
            e['binding'].update({k:v for k,v in context.items() if k not in ('stage','party_entities','enemy_entities','event_start_ms','event_end_ms')})
            e['sampling'].update(frame_id=self.f['frame_id'],frame_sha256=self.f['sha256'],captured_ms=stamp,
                published_ms=self.f['consumer_readable']['now_ms'],algorithm_revision='SYNTHETIC:contract',evidence_id='SYNTHETIC:observation')
        for n in self.a.get('enemy_np_events',[]):
            n.update({k:self.a['binding'][k] for k in ('event_id','attempt_id')})
            n.update(start_ms=stamp-25,end_ms=stamp-1)
        return self.r

    def state(self):
        with self.b.store.connect() as db:return self.b.store.state(db)

    def bind(self):
        s=self.state();rule=self.p['status_rules']['rules'][0];event=rule['checkpoint']['event']
        self.r.bind_event(dict(event_id='current-event',kind=event['kind'],action_refs=['cast'],
            turn_id=self.p['turns'][0]['turn_id'],layout_id='fsr-16:9',scene='offline-event',
            entities={'member1':'entity-guard','member2':'entity-caster','member3':'entity-reserve',
                      'foe-a':'entity-foe-a','foe-b':'entity-foe-b'},
            identity_generation=s['party_generation'],party_generation=s['party_generation'],
            card_generation=s['card_generation'],collector_generation=self.r.generation))

    def run_result(self,source='offline_fixture',request_id='check',rows=None,legacy=None):
        return self.r.evaluate_checkpoint(request_id=request_id,frame=self.f,checkpoint=self.cp,
            evidence_rows=rows if rows is not None else [dict(rule_id='rule',evidence=self.a)],
            legacy_checks=legacy,source=source)

    def fail_np(self):self.a['enemy_np_events'][0]['recipients']=[dict(member_ref='member1',entity_id='entity-guard')]

    def test_valid_fixture_pass_journals_no_input_or_cursor(self):
        self.build();n=len(self.fake.calls);result=self.run_result()
        self.assertEqual(result['gate']['outcome'],'pass',result)
        self.assertEqual(self.state()['cursor'],0);self.assertFalse(result['cursor_advanced'])
        self.assertEqual(n,len(self.fake.calls))

    def test_positive_failure_pauses_without_close_or_retry(self):
        self.build();self.fail_np();self.a['enemy_np_events'][0]['recipient_coverage']='partial'
        result=self.run_result();self.assertEqual(result['gate']['outcome'],'fail',result)
        s=self.state();self.assertEqual(s['phase'],'paused');self.assertIsNone(s['retry'])
        self.assertEqual(self.r.result_close(checkpoint_key=result['checkpoint_key'],rule_id='rule')['status'],'unsupported')
        self.assertFalse(any('control' in c for c in self.fake.calls))

    def test_candidate_flag_and_production_never_upgraded(self):
        self.build(mode='production')
        self.fail_np();self.a['verified']=True
        result=self.run_result();self.assertEqual(result['gate']['outcome'],'unknown')
        self.assertFalse(result['execution_eligible'])

    def test_default_candidate_even_correct_facts_unknown(self):
        self.build();self.assertEqual(self.run_result(source='candidate')['gate']['outcome'],'unknown')

    def test_clothing_or_hp_not_direct_recipient(self):
        self.build();self.fail_np();self.a['enemy_np_events'][0]['recipient_proof']='clothing_appearance'
        self.assertEqual(self.run_result()['gate']['outcome'],'unknown')

    def test_incomplete_exclusion_stays_unknown(self):
        self.build();self.a['enemy_np_events'][0]['recipient_coverage']='partial'
        self.assertEqual(self.run_result()['gate']['outcome'],'unknown')

    def test_wrong_entity_clock_or_np_instance_unknown(self):
        self.build();self.a['enemy_np_events'][0]['recipients'][0]['entity_id']='wrong'
        self.assertEqual(self.run_result()['gate']['outcome'],'unknown')

    def test_archer_np_not_iori_event(self):
        self.build();self.a['enemy_np_events'][0]['actor_enemy_ref']='foe-a'
        self.assertEqual(self.run_result()['gate']['outcome'],'unknown')

    def test_early_positive_is_not_settled_formal_failure(self):
        self.build();self.fail_np();self.cp['stage']='early_local'
        result=self.run_result();self.assertEqual(result['gate']['outcome'],'unknown')
        self.assertIn('early_v3_validation_unsupported',result['gate']['reasons'])

    def test_frame_hash_no_media_clock_relabel(self):
        self.build();self.a['sampling']['frame_sha256']='a'*64
        self.assertEqual(self.run_result()['gate']['outcome'],'unknown')

    def test_late_frame_stop_and_attempt_rejected(self):
        self.build();self.ms+=2000
        with self.assertRaisesRegex(DeviceError,'expired'):self.run_result()
        self.r.stop()
        with self.assertRaisesRegex(DeviceError,'stopped'):self.run_result()

    def test_conflicting_facts_not_last_writer_wins(self):
        self.build();other=deepcopy(self.a);other['enemy_np_events'][0]['recipients']=[dict(member_ref='member1',entity_id='entity-guard')]
        rows=[dict(rule_id='rule',evidence=x) for x in (self.a,other)]
        result=self.run_result(rows=rows);self.assertEqual(result['gate']['outcome'],'unknown')

    def test_duplicate_exact_idempotent_conflict_refused(self):
        self.build();first=self.run_result();second=self.run_result();self.assertEqual(first,second)
        self.fail_np()
        self.assertEqual(self.run_result()['error'],'result_request_conflict')
        self.assertEqual(self.run_result(request_id='other')['error'],'checkpoint_already_recorded_reconcile')
        self.assertTrue(self.state()['result_pause_latched'])

    def test_recovery_preview_reads_player_actions_and_no_close(self):
        self.build();self.fail_np();result=self.run_result();now=self.ms
        preview=self.r.result_recovery_preview(request_id='recovery',checkpoint_key=result['checkpoint_key'],rule_id='rule',
            window=dict(recoverable=True,earliest_proven_ms=now-10,latest_rollback_ms=now+500))
        self.assertEqual(preview['status'],'offline_proposal_only',preview)
        self.assertEqual(preview['proposal']['perturbation']['action_refs'],['perturb'])
        self.assertEqual(preview['close_status'],'unsupported');self.assertEqual(self.state()['used_actions'],[])

    def test_unaccepted_or_late_window_blocks(self):
        self.build();self.fail_np();result=self.run_result()
        p=self.r.result_recovery_preview(request_id='r',checkpoint_key=result['checkpoint_key'],rule_id='rule',window=dict(recoverable=True))
        self.assertEqual(p['status'],'blocked');self.assertIsNone(p['proposal'])

    def test_review_task_cannot_prepare_or_commit_or_next(self):
        self.build();result=self.run_result()
        with self.assertRaisesRegex(ValueError,'cannot_execute'):self.b._next(self.state())
        with self.assertRaisesRegex(ValueError,'cannot_execute'):self.r.prepare_native_intent('x')
        with self.assertRaisesRegex(ValueError,'cannot_commit'):self.b.confirm_effect('x',{})

    def test_candidate_ingestion_retains_raw_unknown_and_no_context_patch(self):
        self.build();payload=dict(rule_id='rule',evidence=self.a);before=deepcopy(payload)
        result=self.r.ingest_result_candidates(request_id='candidate',candidates=[payload])
        self.assertEqual(result['outcome'],'unknown');self.assertEqual(payload,before)
        self.assertEqual(result,self.r.ingest_result_candidates(request_id='candidate',candidates=[payload]))

    def test_target_focus_and_skill_dialog_independent(self):
        self.build();e,_=target_evidence(self.p,'attack')
        e['binding'].update({k:self.a['binding'][k] for k in ('plan_sha256','attempt_id','collector_generation','identity_generation','event_id')})
        e['clock']=self.a['clock'];e['sampling']=deepcopy(self.a['sampling'])
        result=self.r.review_enemy_selection(frame=self.f,selection_id='attack',evidence=e,checkpoint=self.cp,source='offline_fixture')
        self.assertEqual(result['outcome'],'pass',result)
        e['focus_entity_id']='entity-foe-a'
        result=self.r.review_enemy_selection(frame=self.f,selection_id='attack',evidence=e,checkpoint=self.cp,source='offline_fixture')
        self.assertEqual(result['outcome'],'fail');self.assertFalse(result['execution_eligible'])
        skill,_=target_evidence(self.p,'skill')
        skill['binding'].update({k:e['binding'][k] for k in ('plan_sha256','attempt_id','collector_generation','identity_generation','event_id')})
        skill['sampling']=deepcopy(e['sampling']);skill['clock']=deepcopy(e['clock'])
        skill['focus_entity_id']='entity-foe-b'
        result=self.r.review_enemy_selection(frame=self.f,selection_id='skill',evidence=skill,checkpoint=self.cp,source='offline_fixture')
        self.assertEqual(result['outcome'],'pass')  # dialog selects foe-a, focus remains foe-b

    def test_original_close_validator_rejects_new_semantic_reason(self):
        from critical_close import LocalCloseController
        from test_critical_pipeline import CTX
        self.build();self.fail_np();result=self.run_result()
        controller=LocalCloseController(self.root/'close',self.s.adapter,CTX,
            clock=lambda:self.now()['now_ms'],owner_guard=lambda:self.s.lease.held(),dry_run=True)
        out=self.r.result_close(checkpoint_key=result['checkpoint_key'],rule_id='rule',controller=controller)
        self.assertEqual(out['legacy_validation']['status'],'rejected')
        self.assertEqual(out['legacy_validation']['reason'],'context_mismatch')
        self.assertFalse(any('control' in c for c in self.fake.calls))

    def test_pending_budget_and_replayed_skill_block(self):
        p=fixture();p['status_rules']['rules'][0]['recovery']['budget']['mode']='pending'
        p['status_rules']['rules'][0]['recovery']['budget']['limit']=None
        self.build(p);self.fail_np();result=self.run_result()
        out=self.r.result_recovery_preview(request_id='r',checkpoint_key=result['checkpoint_key'],rule_id='rule',
            window=dict(recoverable=True,earliest_proven_ms=self.ms,latest_rollback_ms=self.ms+500))
        self.assertIn('retry_budget_pending',out['reasons'])
        self.assertEqual(self.state()['result_recovery_domains']['rule']['attempts_used'],0)

    def test_same_result_limit_counts_once_and_stops(self):
        p=fixture();p['status_rules']['rules'][0]['recovery']['budget']['same_result_limit']=1
        self.build(p);self.fail_np();result=self.run_result();self.run_result()
        self.assertEqual(self.state()['result_recovery_domains']['rule']['same_result_count'],1)
        out=self.r.result_recovery_preview(request_id='r',checkpoint_key=result['checkpoint_key'],rule_id='rule',
            window=dict(recoverable=True,earliest_proven_ms=self.ms,latest_rollback_ms=self.ms+500))
        self.assertIn('same_result_stop_or_pending_budget',out['reasons'])

    def test_four_domains_cannot_be_substituted(self):
        from execution_results import DOMAINS
        self.assertEqual(set(DOMAINS.values()),{'after_skill','after_player_attack','after_break_trigger','after_enemy_action'})
        p=fixture();p['status_rules']['rules'][0]['recovery']['domain']='after_skill'
        self.build(p);self.fail_np();result=self.run_result()
        out=self.r.result_recovery_preview(request_id='r',checkpoint_key=result['checkpoint_key'],rule_id='rule',
            window=dict(recoverable=True,earliest_proven_ms=self.ms,latest_rollback_ms=self.ms+500))
        self.assertIn('recovery_domain_not_trigger_domain',out['reasons'])

    def test_wrong_recovery_checkpoint_does_not_launch_or_replay(self):
        self.build();self.fail_np();result=self.run_result();n=len(self.fake.calls)
        with self.assertRaisesRegex(DeviceError,'not_configured_checkpoint'):
            self.r.reconcile_result_recovery(checkpoint_key=result['checkpoint_key'],rule_id='rule',frame=self.f,
                before={},after={},progress_before={},progress_after={})
        self.assertEqual(n,len(self.fake.calls));self.assertEqual(self.state()['used_actions'],[])

    def attack_case(self,missing_extra):
        p=fixture('enemy_defeated');t=p['turns'][0];rule=p['status_rules']['rules'][0]
        rule['checkpoint'].update(phase='player_attack_end',event=dict(kind='after_player_attack',attack_id=None))
        t['result_requirements']=dict(require_break=True,break_target='enemy2')
        group=t['groups'][0]
        group['attack_sequence']=[dict(card_kind='normal',owner_ref='member1',color='B',require_critical=True),
            dict(card_kind='np',owner_ref='member1',require_critical=None),
            dict(card_kind='normal',owner_ref='member1',color='B',require_critical=True)]
        self.build(p)
        # Rebind the SAME current group explicitly; no default card order.
        ev=deepcopy(self.r.event);ev['action_refs'].append(group['group_id']);self.r.bind_event(ev)
        self.f=self.r.capture('attack-end')
        stamp=self.f['capture_started']['now_ms']
        self.cp.update(group_id=group['group_id'],attack_id='attack1',event_ms=stamp-1,
                       card_entities=['physical-B1','physical-NP','physical-B2'],break_entity_id='entity-foe-b')
        context,clock,_=self.r.results()._frame_context(self.state(),self.f,self.cp)
        self.a['binding'].update({k:v for k,v in context.items() if k not in ('stage','party_entities','enemy_entities','group_id','card_entities','break_entity_id','event_start_ms','event_end_ms')})
        self.a['sampling'].update(captured_ms=stamp,published_ms=self.f['consumer_readable']['now_ms'],frame_id=self.f['frame_id'],frame_sha256=self.f['sha256'])
        self.a['enemy_outcomes']=[dict(enemy_ref='foe-b',entity_id='entity-foe-b',event_id='current-event',
            attempt_id=self.state()['quest_attempt_id'],result='defeated',proof_kind='final_defeat_resolution',all_gauges_resolved=True)]
        gate_binding={k:context[k] for k in GATE_KEYS};turn=t['turn_id'];gid=group['group_id']
        checks=[]
        for ident,proof in [(f'critical:{gid}:0','actual_card_critical'),(f'critical:{gid}:2','actual_card_critical'),
                            ('break:'+turn,'break_resolution'),('attack_end:'+turn,'attack_resolution'),('extra_resolution:'+turn,'extra_resolution')]:
            index=0 if ident.endswith(':0') else 2
            checks.append(dict(check_id=ident,outcome='pass',proof_kind=proof,gate_binding=gate_binding,
                sampling=deepcopy(self.a['sampling']),attack_id='attack1',actor_ref='member1',
                card_entity_id=self.cp['card_entities'][index],target_entity_id='entity-foe-b'))
        return self.run_result(legacy=checks[:-1] if missing_extra else checks),turn

    def test_attack_requires_two_criticals_defeat_break_and_both_end_checks(self):
        result,turn=self.attack_case(True)
        self.assertEqual(result['gate']['outcome'],'unknown',result)
        self.assertEqual(len(result['gate']['required_checks']),6)
        self.assertEqual(result['gate']['required_checks']['rule'],'pass',result)
        self.assertEqual(result['gate']['required_checks']['extra_resolution:'+turn],'unknown')

    def test_all_six_requirements_pass_no_implicit_cursor_advance(self):
        result,turn=self.attack_case(False)
        self.assertEqual(result['gate']['outcome'],'pass',result)
        self.assertEqual(self.state()['cursor'],0)
        self.assertEqual(len(result['gate']['required_checks']),6)

    def test_unregistered_baseline_cannot_promote_media_or_old_frame(self):
        self.build();packet=dict(rule_id='rule',evidence=self.a,baseline=self.z)
        self.assertEqual(self.run_result(rows=[packet])['gate']['outcome'],'unknown')

    def test_full_offline_recovery_uses_original_owner_and_comparator(self):
        from test_execution_owned_runtime import OwnedTests
        self.build();self.fail_np();result=self.run_result()
        # Explicit synthetic checkpoint: saved BEFORE the lifecycle leaves.
        class Harness:
            state=self.state
        self.h=Harness()
        before=OwnedTests.checkpoint(self,self.f)
        before['checkpoint_ref']=self.p['status_rules']['rules'][0]['recovery']['checkpoint_ref']
        saved=self.r.record_recovery_checkpoint(self.f,before)
        self.r.lifecycle('c','close',OwnedTests.closed());self.r.lifecycle('l','launch',OwnedTests.launched())
        self.bind();frame=self.r.capture('restored')
        after=deepcopy(before);s=self.state()
        after.update(frame_id=frame['frame_id'],captured_ms=frame['capture_started']['now_ms'],
            party_generation=s['party_generation'],card_generation=s['card_generation'])
        out=self.r.reconcile_result_recovery(checkpoint_key=result['checkpoint_key'],rule_id='rule',
            frame=frame,before=before,after=after,progress_before=saved['progress'],progress_after=saved['progress'])
        self.assertTrue(out['verified']);self.assertEqual(out['resume_status'],'unsupported')
        self.assertFalse(out['automatic_resume']);self.assertTrue(self.state()['owned_runtime']['recovery_required'])

    def test_service_review_entry_does_not_relax_start_task(self):
        from execution_service import GeneralPlanService
        from turn_plan import save_plan
        p=fixture();path=self.root/'review-plan.json';save_plan(p,path)
        api=GeneralPlanService(self.root/'tasks');scope=dict(first_turn=1,last_turn=1,plan_sha256=digest(p))
        report=api.preflight(path,scope)
        original=api.start_task(path,scope,report['binding'])
        self.assertFalse(original['task_created'])
        made=api.start_result_review(path,scope,report['binding'])
        self.assertTrue(made['progress']['result_review_only']);self.assertFalse(made['execution_eligible'])
        self.assertEqual(api.result_capabilities()['v3_close'],'unsupported')
        self.assertEqual(api.stop_task(made['task_id'])['status'],'stop_latched')


if __name__=='__main__':unittest.main()
