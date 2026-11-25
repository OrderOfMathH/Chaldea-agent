"""Offline contract/fault checks; every publication here is synthetic."""
from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from contract_examples import examples,SAMPLE
from observation_contract import inspect_envelope,ENVELOPE,IDENTITY,validate_shape
from adapter_contract import review_exchange,REQUEST,RECEIPT,EFFECT
from monitor_reader import read_monitor,load_json
from core import Bridge,Rejected
from fake import fixture,make_decision
from legacy import digest


class ObservationTests(unittest.TestCase):
    def setUp(self):
        self.x=examples();self.e=self.x['envelope'];self.binding=deepcopy(self.e['binding'])
        self.now=dict(self.e['clock'],now_ms=1100)
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name)
        (self.root/'synthetic-frame.bin').write_bytes(SAMPLE)

    def review(self,**kw):
        return inspect_envelope(self.e,self.binding,self.x['identity'],self.now,**kw)

    def publish(self):
        (self.root/'observation.json').write_text(json.dumps(self.e),encoding='utf-8')

    def read(self,**kw):
        self.publish()
        return read_monitor(self.root,self.binding,self.x['identity'],now=self.now,**kw)

    def registry(self):
        for f in self.e['fields'].values():
            if f['status']!='unknown':f.update(status='verified',verified_by='SYNTHETIC-verifier')
        return {'SYNTHETIC-03':dict(adapter_sha256='4'*64,verifier_id='SYNTHETIC-verifier',
            acceptance_evidence_sha256='7'*64,evidence_kind='synthetic_test_double',fields=list(self.e['fields']))}

    def test_shape_and_candidate_are_separate_from_execution(self):
        validate_shape(self.e,ENVELOPE);r=self.read()
        self.assertEqual(r['frame_age_ms'],100);self.assertEqual(r['publication_latency_ms'],20)
        self.assertTrue(r['fresh']);self.assertFalse(r['live_observation']);self.assertIsNone(r['verified_observation'])
        self.assertFalse(r['device_dispatch']);self.assertFalse(r['verified_for_execution'])

    def test_every_binding_and_collector_identity_is_exact(self):
        for group,values in [('binding',self.binding),('lifecycle',self.x['identity'])]:
            for k,v in values.items():
                saved=self.e[group][k];self.e[group][k]=(v+1 if type(v) is int else 'a'*64 if k=='plan_sha256' else 'wrong')
                with self.subTest(group=group,key=k):self.assertFalse(self.review()['fresh'])
                self.e[group][k]=saved

    def test_unknown_wave_turn_phase_stay_null(self):
        for k in ('wave','turn','phase'):self.binding[k]=self.e['binding'][k]=None
        r=self.review();self.assertIsNone(r['binding']['wave']);self.assertIsNone(r['verified_observation'])

    def test_observed_wave_turn_cannot_be_substituted_by_plan_context(self):
        registry=self.registry()
        for k in ('wave','turn'):
            for value in (None,2):
                self.e['fields']['battle_context']['value'][k]=value
                r=self.review(accepted_sources=registry)
                self.assertIsNone(r['verified_observation'])
                self.assertTrue(r['field_review']['battle_context']['reasons'])
            self.e['fields']['battle_context']['value'][k]=1

    def test_no_attachment_cannot_become_live(self):
        self.assertFalse(inspect_envelope(self.e,self.binding,None,self.now)['fresh'])

    def test_wrong_host_boot_domain_source_never_reports_latency(self):
        for k in ('host_id','boot_id','domain_id','source'):
            old=self.now[k];self.now[k]='other'
            with self.subTest(key=k):
                r=self.review();self.assertIn('boot_or_clock_domain_mismatch',r['blockers'])
                self.assertIsNone(r['frame_age_ms']);self.assertIsNone(r['publication_latency_ms'])
            self.now[k]=old

    def test_future_negative_clock_order_and_missing_clock(self):
        self.now['now_ms']=500;r=self.review();self.assertIsNone(r['frame_age_ms']);self.assertFalse(r['fresh'])
        self.now['domain_id']=None;self.assertIn('local_boot_clock_unavailable',self.review()['blockers'])

    def test_expired_frame_and_heartbeat(self):
        self.now['now_ms']=5000;r=self.review()
        self.assertEqual(r['frame_age_ms'],4000);self.assertIn('frame_expired',r['blockers'])
        self.assertIn('collector_heartbeat_expired',r['blockers'])

    def test_stopped_lifecycle_and_terminal_files(self):
        self.e['lifecycle']['status']='stopped';self.assertFalse(self.read()['fresh'])
        self.e['lifecycle']['status']='running';self.e['lifecycle']['ended_ms']=1050;self.assertFalse(self.read()['fresh'])
        self.e['lifecycle']['ended_ms']=None
        for name in ('STOP','result.json'):
            p=self.root/name;p.write_text('{}');self.assertFalse(self.read()['fresh']);p.unlink()

    def test_duplicate_read_idempotent_but_modified_same_frame_rejected(self):
        prev=self.review()['next_watermark'];r=self.review(previous=prev)
        self.assertTrue(r['fresh']);self.assertFalse(r['is_new_frame'])
        self.e['fields']['scene']['value']='different'
        self.assertIn('out_of_order_or_conflicting_frame',self.review(previous=prev)['blockers'])

    def test_out_of_order_sequence_time_and_reused_frame(self):
        prev=self.review()['next_watermark']
        self.e['frame']['sequence']=2
        self.assertFalse(self.review(previous=prev)['fresh'])
        self.e['clock']['captured_ms']=1010
        self.assertIn('frame_id_reused',self.review(previous=prev)['blockers'])

    def test_collector_restart_requires_explicit_rebinding(self):
        prev=self.review()['next_watermark'];self.e['lifecycle']['generation']=2
        self.assertIn('collector_changed_without_explicit_binding',self.review(previous=prev)['blockers'])

    def test_claimed_verified_needs_independent_acceptance(self):
        registry=self.registry();r=self.review()
        self.assertIsNone(r['verified_observation'])
        self.assertIn('source_not_independently_accepted',r['field_review']['cards']['reasons'])
        r=self.review(accepted_sources=registry);self.assertEqual(r['layer'],'verified_observation')
        self.assertFalse(r['verified_for_execution']);self.assertFalse(r['device_dispatch'])
        self.e['frame']['evidence_kind']='real_capture'
        self.assertIsNone(self.review(accepted_sources=registry)['verified_observation'])

    def test_wrong_field_frame_hash_or_producer_blocks_verification(self):
        registry=self.registry()
        for k,value in [('frame_id','wrong'),('frame_sha256','a'*64),('producer_id','wrong')]:
            ev=self.e['fields']['cards']['evidence'][0];old=ev[k];ev[k]=value
            self.assertIsNone(self.review(accepted_sources=registry)['verified_observation']);ev[k]=old

    def test_unknown_and_zero_damage_are_preserved(self):
        self.e['fields']['attack_result'].update(status='candidate',value=dict(operation_id='op',group_id='g',slots=[1,2,3],
            enemy_binding_id='boss',attack_finished=None,extra_finished=None,actual_critical=[True,None,False],damage=[0,0,0]))
        validate_shape(self.e,ENVELOPE);r=self.review()
        self.assertEqual(self.e['fields']['attack_result']['value']['actual_critical'],[True,None,False])
        self.assertEqual(r['field_review']['enemy']['status'],'unknown')

    def test_sample_missing_corrupt_or_traversal_is_not_accepted(self):
        (self.root/'synthetic-frame.bin').write_bytes(b'corrupt');self.assertFalse(self.read()['fresh'])
        self.e['frame']['relative_path']='../secret'
        with self.assertRaises(ValueError):self.read()

    def test_invalid_envelope_never_falls_back_to_legacy(self):
        (self.root/'latest.json').write_text('{"schema_version":"vision-preview-1"}')
        self.e['schema_version']='unrecognized'
        with self.assertRaises(ValueError):self.read()

    def test_nan_duplicate_keys_oversized_field_rejected(self):
        for raw in (b'{"a":NaN}',b'{"a":1,"a":2}'):
            with self.assertRaises(ValueError):load_json(raw)
        self.e['clock']['captured_ms']=float('nan');self.assertFalse(self.review()['fresh'])

    def test_duplicate_party_and_card_slots_not_verified(self):
        registry=self.registry();self.e['fields']['party_slots']['value']['member1']=2
        self.assertIsNone(self.review(accepted_sources=registry)['verified_observation'])
        self.e['fields']['party_slots']['value']['member1']=1
        self.e['fields']['cards']['value'][0]['slot']=2
        self.assertIsNone(self.review(accepted_sources=registry)['verified_observation'])


class SharedCoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name)
        self.monitor=self.root/'monitor';self.monitor.mkdir();self.b=Bridge(self.root/'session',monitor_directory=self.monitor)
        self.b.initialize();self.x=examples();self.b.bind_monitor(self.x['identity'])
        self.s=self.b.get_state();self.e=self.x['envelope']
        self.e['binding']={k:self.s[k] for k in ('session_id','plan_sha256','quest_attempt_id','wave','turn','phase','state_version','card_generation')}
        self.e['binding']['identity_generation']=self.s['party_generation']
        (self.monitor/'synthetic-frame.bin').write_bytes(SAMPLE)
        (self.monitor/'observation.json').write_text(json.dumps(self.e))
        self.patcher=patch('clock_contract.read_clock',return_value=dict(self.e['clock'],now_ms=1100))
        self.patcher.start();self.addCleanup(self.patcher.stop)

    def test_reader_and_separate_core_share_watermark_not_execution_observation(self):
        self.assertTrue(self.b.read_monitor()['is_new_frame'])
        other=Bridge(self.root/'session',monitor_directory=self.monitor)
        self.assertFalse(other.read_monitor()['is_new_frame'])
        self.assertIsNone(other.get_state()['observation'])
        self.assertEqual(other.get_state()['live_battle_context'],dict(wave=None,turn=None,scene=None))
        self.assertEqual(other.get_state()['state_version'],self.s['state_version'])
        self.assertEqual(other.preview_next_step()['allowed_actions'],[])
        events=other.get_events()['events'];self.assertEqual(sum(e['event']=='candidate_frame_read' for e in events),1)

    def test_local_binding_is_idempotent_and_foreign_directory_is_blocked(self):
        self.assertEqual(self.b.bind_monitor(self.x['identity'])['state_version'],self.s['state_version'])
        other=self.root/'other';other.mkdir()
        (other/'observation.json').write_text(json.dumps(self.e));(other/'synthetic-frame.bin').write_bytes(SAMPLE)
        r=Bridge(self.root/'session',monitor_directory=other).read_monitor()
        self.assertIn('collector_directory_mismatch',r['blockers']);self.assertFalse(r['fresh'])

    def test_changed_collector_invalidates_previous_decision(self):
        with self.b.store.connect() as db:state=self.b.store.state(db)
        self.b.ingest_fake_observation(fixture(state));decision=make_decision(self.b.preview_next_step())
        self.x['identity']['generation']+=1;self.b.bind_monitor(self.x['identity'])
        with self.assertRaises(Rejected):self.b.submit_decision(decision)

    def test_pending_action_or_stop_cannot_rebind_collector(self):
        with self.b.store.connect() as db:state=self.b.store.state(db)
        self.b.ingest_fake_observation(fixture(state));self.b.submit_decision(make_decision(self.b.preview_next_step()))
        with self.assertRaises(Rejected):self.b.bind_monitor(self.x['identity'])
        self.b.stop_session()
        with self.assertRaises(Rejected):self.b.bind_monitor(self.x['identity'])
        self.assertFalse(self.b.read_monitor()['fresh'])

    def test_real_candidate_cannot_seed_or_enable_fake_core(self):
        self.e['frame']['evidence_kind']='real_capture'
        (self.monitor/'observation.json').write_text(json.dumps(self.e))
        r=self.b.read_monitor();self.assertFalse(r['live_observation']);self.assertTrue(r['current_capture_candidate'])
        self.assertIsNone(r['verified_observation']);self.assertFalse(r['verified_for_execution'])
        with self.assertRaises(Rejected):self.b.ingest_fake_observation(self.e)
        self.assertEqual(self.b.preview_next_step()['allowed_actions'],[])


class AdapterTests(unittest.TestCase):
    def setUp(self):self.x=examples();self.r=self.x['request'];self.reply=self.x['receipt'];self.effect=self.x['effect']
    def review(self):return review_exchange(self.r,self.reply,self.effect,self.r['action'],self.r['owner'],1100)

    def test_reference_exchange_only_confirms_correlation(self):
        for name,schema in [('request',REQUEST),('receipt',RECEIPT),('effect',EFFECT)]:validate_shape(self.x[name],schema)
        r=self.review();self.assertTrue(r['correlation_valid']);self.assertFalse(r['effect_confirmed'])
        self.assertFalse(r['device_dispatch']);self.assertFalse(r['semantic_effect_verified'])

    def test_missing_reply_effect_does_not_authorize_resend(self):
        self.reply['status']='unknown';self.effect=None;r=self.review()
        self.assertFalse(r['correlation_valid']);self.assertIn('never_blind_resend',r['recovery_policy'])

    def test_every_receipt_id_owner_and_request_hash_is_checked(self):
        for k,value in [('operation_id','wrong'),('action_id','wrong'),('idempotency_key','wrong'),('request_sha256','a'*64)]:
            old=self.reply[k];self.reply[k]=value;self.assertFalse(self.review()['correlation_valid']);self.reply[k]=old
        self.reply['owner']['lease_generation']=2;self.assertFalse(self.review()['correlation_valid'])

    def test_action_not_allowed_and_model_timeout_are_blocked(self):
        r=review_exchange(self.r,self.reply,self.effect,{'kind':'attack'},self.r['owner'],1100)
        self.assertFalse(r['correlation_valid'])
        self.assertFalse(review_exchange(self.r,self.reply,self.effect,self.r['action'],self.r['owner'],3000)['correlation_valid'])

    def test_old_effect_frame_wrong_attempt_and_predicted_source_rejected(self):
        self.effect['post_frame']['captured_ms']=1001;self.assertFalse(self.review()['correlation_valid'])
        self.effect['post_frame']['captured_ms']=1050
        self.effect['post_binding']['quest_attempt_id']='wrong';self.assertFalse(self.review()['correlation_valid'])
        self.effect['source']='plan_prediction'
        with self.assertRaises(ValueError):self.review()

    def test_swap_and_restore_invalidate_identity_and_cards(self):
        for kind in ('swap','restore'):
            self.r['action']['kind']=kind
            self.reply['request_sha256']=self.effect['request_sha256']=digest(self.r)
            self.effect['post_binding'].update(identity_generation=0,card_generation=0)
            self.assertFalse(self.review()['correlation_valid'])
            self.effect['post_binding'].update(identity_generation=1,card_generation=1)
            if kind=='restore':
                self.assertFalse(self.review()['correlation_valid']);self.effect['checkpoint_sha256']='8'*64
            self.assertTrue(self.review()['correlation_valid'])

    def test_raw_bbc_scheduled_is_not_effect_acknowledgement(self):
        self.reply.update(native_command='start_battle',native_return={'success':True,'start_status':'scheduled'})
        r=self.review();self.assertEqual(r['native_review']['status'],'scheduled')
        self.assertFalse(r['native_review']['request_id_supported']);self.assertFalse(r['effect_confirmed'])


if __name__=='__main__':unittest.main(verbosity=2)
