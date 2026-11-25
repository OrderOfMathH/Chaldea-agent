"""R1/R3 tests: real 03 archived outputs; explicit synthetic contract fixtures."""
from copy import deepcopy
import json
from pathlib import Path
import socket
import tempfile
import threading
import time
import unittest
from unittest.mock import patch
from contract_examples import examples
from contract_v2 import ENVELOPE_V2,upgrade_envelope
from observation_contract import ENVELOPE,validate_shape,inspect_envelope
from entity_binding import bind_entities
from candidate_reader import read_candidates
from native_observation import binding_from_state,review_timing,project_native
from host_transport import ReadOnlyHostClient,LocalJSONChannel
from legacy import ROOT,digest
from core import Bridge

ARCHIVE=ROOT/'dev/fgo_automata/evidence/vision03_20261024'


def accepted_fixture():
    x=examples();e=upgrade_envelope(x['envelope'])
    registry={'SYNTHETIC-03':dict(adapter_sha256='4'*64,verifier_id='SYNTHETIC-verifier',
        acceptance_evidence_sha256='7'*64,evidence_kind='synthetic_test_double',fields=list(e['fields']))}
    for f in e['fields'].values():
        if f['value'] is not None:f.update(status='verified',verified_by='SYNTHETIC-verifier')
    def review():
        r=inspect_envelope(e,e['binding'],x['identity'],dict(e['clock'],now_ms=1100),accepted_sources=registry)
        r.update(candidate=deepcopy(e),publication_sha256=digest(e));return r
    return x,e,review


class MigrationIdentityTests(unittest.TestCase):
    def test_v1_v2_migration_adds_only_unknowns(self):
        e=examples()['envelope'];v2=upgrade_envelope(e);validate_shape(e,ENVELOPE);validate_shape(v2,ENVELOPE_V2)
        self.assertEqual(v2['clock'],e['clock']);self.assertEqual(v2['binding'],e['binding'])
        self.assertTrue(all(c['entity_id'] is None for c in v2['fields']['cards']['value']))
        self.assertIsNone(v2['fields']['controls']['value'])
        self.assertEqual(upgrade_envelope(v2),v2)

    def test_sender_entity_ids_are_not_authority(self):
        x,e,review=accepted_fixture()
        for c in e['fields']['cards']['value']:c['entity_id']='forged-same-id'
        r=bind_entities(e,review());ids=[c['entity_id'] for c in r['cards']]
        self.assertEqual(len(set(ids)),5);self.assertNotIn('forged-same-id',ids)
        e['fields']['cards']['status']='candidate'
        self.assertIsNone(bind_entities(e,review(),r['book'])['cards'])

    def test_confirmed_same_deal_retains_entities_and_selection_does_not_reassign(self):
        x,e,review=accepted_fixture();first=bind_entities(e,review());book=first['book']
        e['frame']['frame_id']='next';e['frame']['sequence']+=1
        for f in e['fields'].values():
            for ev in f['evidence']:ev['frame_id']='next'
        e['fields']['cards']['value'][0]['selectable']=False
        second=bind_entities(e,review(),book)
        self.assertEqual([c['entity_id'] for c in first['cards']],[c['entity_id'] for c in second['cards']])

    def test_swap_death_restore_new_attempt_and_collector_restart_invalidate(self):
        for group,key in [('binding','identity_generation'),('binding','card_generation'),('binding','quest_attempt_id'),
                          ('binding','wave'),('binding','turn'),('lifecycle','capture_session_id'),('clock','boot_id')]:
            x,e,review=accepted_fixture();old=bind_entities(e,review())
            # Same source acceptance for fixture only; new scope must mint new opaque IDs.
            e[group][key]=e[group][key]+1 if type(e[group][key]) is int else '9'*64
            current=review();current['fresh']=True
            new=bind_entities(e,current,old['book'])
            self.assertTrue(set(c['entity_id'] for c in old['cards']).isdisjoint(c['entity_id'] for c in new['cards']))

    def test_changed_attributes_without_generation_never_rebind_silently(self):
        x,e,review=accepted_fixture();old=bind_entities(e,review())
        e['fields']['cards']['value'][0]['color']='B'
        r=bind_entities(e,review(),old['book']);self.assertIsNone(r['cards'])
        self.assertIn('deal_changed_without_generation_bump',r['blockers'])

    def support(self):
        x,e,review=accepted_fixture()
        evidence=deepcopy(e['fields']['cards']['evidence'])
        for key,val in [('support_list',dict(list_generation='list-1',rows=[dict(row_id='frame1-row1',candidate_id='forged',
                            selectable=True,values={'np_level':5},field_evidence_ids={'np_level':evidence[0]['evidence_id']})])),
                        ('support_tracks',dict(list_generation='list-1',rows=[dict(row_id='frame1-row1',track_key='track-A',appearance_sha256='a'*64)]))]:
            e['fields'][key]=dict(status='verified',value=val,evidence=evidence,verified_by='SYNTHETIC-verifier')
        return e,review

    def test_support_identity_uses_verified_track_not_row_position(self):
        e,review=self.support();a=bind_entities(e,review());ident=a['support_list']['rows'][0]['candidate_id']
        self.assertNotEqual(ident,'forged')
        e['fields']['support_list']['value']['rows'][0]['row_id']='frame2-row3'
        e['fields']['support_tracks']['value']['rows'][0]['row_id']='frame2-row3'
        b=bind_entities(e,review(),a['book']);self.assertEqual(b['support_list']['rows'][0]['candidate_id'],ident)
        for name in ('support_list','support_tracks'):e['fields'][name]['value']['list_generation']='list-2'
        self.assertNotEqual(bind_entities(e,review(),b['book'])['support_list']['rows'][0]['candidate_id'],ident)

    def test_support_no_tracker_or_changed_content_is_unknown(self):
        e,review=self.support();a=bind_entities(e,review())
        e['fields']['support_list']['value']['rows'][0]['values']['np_level']=1
        self.assertIsNone(bind_entities(e,review(),a['book'])['support_list'])
        e['fields']['support_tracks']['status']='candidate'
        self.assertIsNone(bind_entities(e,review(),a['book'])['support_list'])


class NativeClockTests(unittest.TestCase):
    def setUp(self):
        self.x,self.e,self.review=accepted_fixture();self.s=dict(self.e['binding'],party_generation=0)
        self.s.pop('identity_generation');self.op=dict(operation_id='op',context=deepcopy(self.s),status='intent',
            native_timing=dict(clock={k:self.e['clock'][k] for k in ('host_id','boot_id','domain_id','source','unit')},
                               created_ms=990,deadline_ms=1200))
        self.frame=project_native(self.review(),'op');self.now=dict(self.e['clock'],now_ms=1100)
    def check(self):return review_timing(self.s,self.op,self.frame,self.now)

    def test_same_boot_milliseconds_pass_without_unix_conversion(self):
        r=self.check();self.assertTrue(r['valid']);self.assertEqual(r['frame_age_ms'],100)
        self.assertNotIn('captured_at',self.frame);self.assertFalse(r['unix_conversion_performed'])
        self.assertEqual(self.frame['field_evidence']['skills'],self.e['frame']['frame_id'])
        self.assertNotIn('np_evidence_frame',self.frame)
    def test_missing_intent_epoch_unix_and_cross_boot_fail(self):
        self.op['native_timing']={};self.assertFalse(self.check()['valid'])
        self.setUp();self.frame['captured_at']=1.;self.assertIn('mixed_unix_and_monotonic_frame',self.check()['blockers'])
        self.setUp();self.now['boot_id']='9'*64;self.assertFalse(self.check()['valid']);self.assertIsNone(self.check()['frame_age_ms'])
    def test_model_timeout_state_change_and_future_frame_fail(self):
        self.now['now_ms']=1300;self.assertFalse(self.check()['valid'])
        self.setUp();self.s['state_version']+=1;self.assertFalse(self.check()['valid'])
        self.setUp();self.frame['clock']['captured_ms']=1300;self.assertFalse(self.check()['valid'])
    def test_legacy_return_seconds_not_accepted_for_reconciliation(self):
        self.op['native_steps']=[dict(status='returned',returned_at=1.)]
        self.assertFalse(self.check()['valid'])
        self.op['native_steps'][0].update(returned_ms=999,clock_domain=self.now['domain_id']);self.assertTrue(self.check()['valid'])


class ActualCandidateTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.b=Bridge(self.tmp.name,candidate_file=ARCHIVE/'card-candidates-0.json');self.b.initialize()
    def test_actual_03_card_packet_original_frame_to_state_and_blocked_preview(self):
        r=self.b.read_candidates();s=self.b.get_state();p=self.b.preview_next_step()
        self.assertTrue(r['original_frame_hash_matches']);self.assertIsNone(r['clock']);self.assertFalse(r['fresh'])
        self.assertIsNone(s['observation']);self.assertEqual(s['cursor'],0);self.assertEqual(s['state_version'],0)
        self.assertEqual(s['candidate_observation']['original_context']['session_id'],'OFFLINE')
        self.assertTrue(all(c['owner'] is None and c['selectable'] is None for c in r['fields']['cards']['value']))
        self.assertFalse(p['allowed_actions']);self.assertIn('historical_capture_clock_missing',p['candidate_blockers'])
        before=len(self.b.get_events()['events']);self.b.read_candidates();self.assertEqual(len(self.b.get_events()['events']),before)
    def test_actual_03_support_packet_has_no_fabricated_candidate_id(self):
        self.b.candidate_file=ARCHIVE/'support_select-candidates.json';r=self.b.read_candidates()
        rows=r['fields']['support_list']['value']['rows'];self.assertTrue(rows)
        self.assertTrue(all(not row.get('candidate_id') for row in rows));self.assertIsNone(r['frame_age_ms'])
    def test_native_entry_exists_but_unknown_and_fake_are_rejected(self):
        s=self.b.get_state();op=dict(operation_id='op',context=s,action={'kind':'skill'},status='intent')
        r=self.b.review_native_observation(s,op,{})
        self.assertFalse(r['observation_valid']);self.assertFalse(r['valid_for_execution'])
        self.assertFalse(self.b.validate_native_observation(s,op,{'source':'synthetic_test_double','verified':True}))


class HostTransportTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.b=Bridge(self.tmp.name);self.b.initialize()
        self.owner=examples()['request']['owner'];self.calls=[]
    def reply(self,req):
        self.calls.append(req)
        return dict(schema_version='automata-owned-host-response-1',request_id=req['request_id'],request_sha256=digest(req),
                    owner=self.owner,read_only=True,status='returned',payload={'scope':'synthetic_host'},device_actions=0)
    def client(self,fn=None):return ReadOnlyHostClient(self.b.store,fn or self.reply,self.owner,lambda:True)
    def test_read_only_return_and_shared_persistent_dedup(self):
        a=self.client().call('status',idempotency_key='once');b=self.client().call('status',idempotency_key='once')
        self.assertEqual(a,b);self.assertEqual(len(self.calls),1)
        with self.assertRaises(ValueError):self.client().call('get_effect',{'operation_id':'op'},'once')
    def test_lost_reply_reconnect_does_not_resend(self):
        def lost(req):self.calls.append(req);raise TimeoutError('lost')
        a=self.client(lost).call('status',idempotency_key='lost');b=self.client().call('status',idempotency_key='lost')
        self.assertEqual(a['status'],'uncertain');self.assertEqual(a,b);self.assertEqual(len(self.calls),1)
    def test_stop_bad_owner_and_input_methods_rejected(self):
        for method in ('touch','release','capture','launch','close','start_battle'):
            with self.assertRaises(ValueError):self.client().call(method)
        self.b.stop_session()
        with self.assertRaises(ValueError):self.client().call('status')
        self.assertEqual(self.calls,[])
    def test_wrong_echo_or_owner_remains_uncertain(self):
        def wrong(req):r=self.reply(req);r['request_id']='wrong';return r
        self.assertEqual(self.client(wrong).call('status')['status'],'uncertain')
    def test_actual_loopback_json_transport_without_device(self):
        listener=socket.socket();listener.bind(('127.0.0.1',0));listener.listen(1);self.addCleanup(listener.close)
        client=socket.create_connection(listener.getsockname());server,_=listener.accept()
        self.addCleanup(client.close);self.addCleanup(server.close)
        def serve():
            buf=b''
            while b'\n' not in buf:buf+=server.recv(65536)
            response=self.reply(json.loads(buf.decode('utf-8')))
            server.sendall(json.dumps(response).encode('utf-8')+b'\n')
        worker=threading.Thread(target=serve,daemon=True);worker.start()
        result=self.client(LocalJSONChannel(client)).call('status');worker.join(2)
        self.assertEqual(result['status'],'returned');self.assertEqual(len(self.calls),1)

    def test_loopback_timeout_poisoned_channel_does_not_retry(self):
        listener=socket.socket();listener.bind(('127.0.0.1',0));listener.listen(1);self.addCleanup(listener.close)
        client=socket.create_connection(listener.getsockname());server,_=listener.accept()
        self.addCleanup(client.close);self.addCleanup(server.close)
        channel=LocalJSONChannel(client,timeout=.05);c=self.client(channel)
        first=c.call('status',idempotency_key='timeout')
        self.assertEqual(first['status'],'uncertain');self.assertTrue(channel.poisoned)
        self.assertEqual(first,c.call('status',idempotency_key='timeout'))

    def test_01_endpoint_and_06_client_exchange_over_actual_loopback(self):
        from execution_host_readonly import OwnedReadOnlyEndpoint
        endpoint=OwnedReadOnlyEndpoint(self.owner,lambda:True,lambda:False,
            lambda:{'scope':'synthetic_owned_host'},lambda:None,
            lambda ident:{'operation_id':ident,'native_return':{'status':'returned'},'effect':None})
        for method,args,status in [('status',{},'returned'),('read_latest_publication',{},'unavailable'),
                                   ('get_receipt',{'operation_id':'op'},'returned'),
                                   ('get_effect',{'operation_id':'op'},'unavailable')]:
            with self.subTest(method=method):
                listener=socket.socket();listener.bind(('127.0.0.1',0));listener.listen(1)
                client=socket.create_connection(listener.getsockname());server,_=listener.accept()
                self.addCleanup(listener.close);self.addCleanup(client.close);self.addCleanup(server.close)
                worker=threading.Thread(target=endpoint.serve_one,args=(server,),daemon=True);worker.start()
                result=self.client(LocalJSONChannel(client)).call(method,args);worker.join(2)
                self.assertFalse(worker.is_alive());self.assertEqual(result['status'],'returned')
                self.assertEqual(result['response']['status'],status)
                self.assertEqual(result['response']['device_actions'],0)


class PageBridgeIntegrationTests(unittest.TestCase):
    def test_opt_in_page_effect_commits_without_fabricating_cards_then_requires_new_snapshot(self):
        from test_execution_native import Harness
        from test_execution_pages import skill_page_effect
        with tempfile.TemporaryDirectory() as directory:
            h=Harness(directory);h.b.enable_synthetic_pages();op=h.dispatch_route()
            effect=skill_page_effect(h,op)
            result=h.runner.confirm_effect(op['operation_id'],effect)
            self.assertEqual(result['status'],'effect_confirmed');self.assertEqual(h.state()['cursor'],1)
            self.assertNotIn('cards',h.state()['observation']);self.assertNotIn('np',h.state()['observation'])
            self.assertFalse(h.b.preview_next_step()['allowed_actions'])
            self.assertIn('post_skill_card_recheck_required',';'.join(h.b.preview_next_step()['blockers']))
            self.assertEqual(len(h.raw.calls),2);self.assertEqual(h.state()['game_actions'],0)

    def test_old_profile_does_not_silently_relax_corresponding_frame_checks(self):
        from test_execution_native import Harness
        from test_execution_pages import skill_page_effect
        with tempfile.TemporaryDirectory() as directory:
            h=Harness(directory);op=h.dispatch_route();effect=skill_page_effect(h,op)
            with self.assertRaisesRegex(ValueError,'missing_corresponding_field_evidence'):
                h.runner.confirm_effect(op['operation_id'],effect)
            self.assertEqual(h.state()['cursor'],0)


if __name__=='__main__':unittest.main(verbosity=2)
