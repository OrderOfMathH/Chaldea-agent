from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time
import unittest

from core import Bridge,Rejected,BIND
from fake import FakeExecutor,fixture,stamp_observation,make_decision
from legacy import PLAN,FILE_SHA256,freeze_support,select_support,digest
from schemas import validate_decision


class BridgeTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.b=Bridge(self.tmp.name); self.b.initialize(); self.seed()

    def raw(self):
        with self.b.store.connect() as db: return self.b.store.state(db)

    def seed(self,change=None):
        s=self.raw(); obs=fixture(s) if not s['observation'] else stamp_observation(s,s['observation'])
        if change: change(obs)
        return self.b.ingest_fake_observation(obs)

    def decision(self): return make_decision(self.b.preview_next_step())

    def step(self,executor=None):
        op=self.b.submit_decision(self.decision()); result=self.b.run_pending(executor or FakeExecutor())
        return result

    def regular(self):
        for _ in range(10): self.assertEqual(self.step()['status'],'effect_confirmed')

    def test_fixed_original_baseline_and_hash(self):
        self.assertEqual(hashlib.sha256(PLAN.read_bytes()).hexdigest(),FILE_SHA256)
        p=self.raw()['handoff']['plan']
        self.assertEqual(p['support_conditions']['relation']['mode'],'any')
        self.assertEqual(p['support_conditions']['servant_level']['mode'],'any')
        self.assertEqual(p['support_conditions']['np_level'],dict(mode='eq',value=5))
        self.assertIsNone(p['quest_reentry']['max_reentries'])
        self.assertIsNone(p['quest_reentry']['max_support_refreshes'])
        self.assertEqual(self.raw()['plan_sha256'],digest(p))
        self.assertEqual(self.b.validate_plan()['configuration_pending'],[])

    def test_full_synthetic_t1_stops_before_t2(self):
        self.regular(); self.step()
        s=self.b.get_state(); self.assertEqual(s['phase'],'succeeded')
        self.assertEqual(s['fake_dispatches'],11); self.assertEqual(s['game_actions'],0)
        self.assertEqual(self.b.preview_next_step()['allowed_actions'],[])

    def test_old_context_each_field_rejected_without_dispatch(self):
        for k in BIND:
            d=self.decision(); v=d['context'][k]
            d['context'][k]=v+1 if type(v) in (int,float) else v+'wrong'
            with self.subTest(field=k), self.assertRaises((ValueError,Rejected)): self.b.submit_decision(d)
        self.assertEqual(self.b.get_state()['fake_dispatches'],0)

    def test_old_decision_after_new_observation(self):
        d=self.decision(); self.seed()
        with self.assertRaises(Rejected): self.b.submit_decision(d)

    def test_stale_frame_blocks_preview_and_submit(self):
        d=self.decision(); self.b.clock=lambda:time.time()+10
        self.assertFalse(self.b.preview_next_step()['allowed_actions'])
        with self.assertRaises(Rejected): self.b.submit_decision(d)

    def test_future_nan_and_duplicate_frames(self):
        s=self.raw()
        for stamp in (time.time()+10,float('nan'),float('inf'),True):
            obs=stamp_observation(s,s['observation']); obs['captured_at']=stamp
            with self.subTest(stamp=stamp),self.assertRaises(Rejected): self.b.ingest_fake_observation(obs)
        with self.assertRaises(Rejected): self.b.ingest_fake_observation(s['observation'])

    def test_mismatched_observation_context(self):
        s=self.raw()
        for key in ('plan_sha256','session_id','quest_attempt_id','wave','turn','party_generation','card_generation'):
            obs=stamp_observation(s,s['observation']); obs[key]='wrong'
            with self.subTest(key=key),self.assertRaises(Rejected): self.b.ingest_fake_observation(obs)

    def test_duplicate_request_same_operation_even_after_completion(self):
        d=self.decision(); one=self.b.submit_decision(d); two=Bridge(self.tmp.name).submit_decision(d)
        self.assertEqual(one['operation_id'],two['operation_id'])
        self.b.run_pending(FakeExecutor()); three=self.b.submit_decision(d)
        self.assertEqual(three['status'],'effect_confirmed'); self.assertEqual(self.raw()['fake_dispatches'],1)

    def test_idempotency_conflict(self):
        d=self.decision(); self.b.submit_decision(d); d['action_id']='changed'
        with self.assertRaises(Rejected): self.b.submit_decision(d)

    def test_parallel_front_ends_share_intent(self):
        d=self.decision()
        with ThreadPoolExecutor(2) as pool:
            results=list(pool.map(lambda _:Bridge(self.tmp.name).submit_decision(d),range(2)))
        self.assertEqual(results[0]['operation_id'],results[1]['operation_id'])
        self.b.run_pending(FakeExecutor()); self.b.run_pending(FakeExecutor())
        self.assertEqual(self.raw()['fake_dispatches'],1)

    def test_single_worker_cross_process_lock(self):
        code="from store import Store\nimport sys\nwith Store(sys.argv[1]).owner(): print('acquired')"
        with self.b.store.owner():
            r=subprocess.run([sys.executable,'-c',code,self.tmp.name],cwd=Path(__file__).parent,capture_output=True)
        self.assertNotEqual(r.returncode,0)
        self.assertNotIn(b'acquired',r.stdout)

    def test_native_receipt_not_effect(self):
        result=self.step(FakeExecutor(fault='no_effect'))
        self.assertEqual(result['status'],'uncertain'); self.assertEqual(self.raw()['cursor'],0)
        self.assertTrue(result['native_return']['scheduled']); self.assertIsNone(result['effect'])

    def test_lost_reply_restart_no_resend_and_reconcile(self):
        e=FakeExecutor(fault='lost_reply'); result=self.step(e)
        self.assertEqual(result['status'],'uncertain')
        b2=Bridge(self.tmp.name); other=FakeExecutor(); b2.run_pending(other)
        self.assertEqual(other.calls,[]); self.assertEqual(b2.get_state()['cursor'],0)
        result=b2.confirm_effect(result['operation_id'],e.last_effect,reconciliation=True)
        self.assertEqual(result['status'],'effect_confirmed'); self.assertEqual(b2.get_state()['cursor'],1)
        self.assertEqual(b2.get_state()['fake_dispatches'],1)

    def test_dispatched_crash_recovery_never_resends(self):
        op=self.b.submit_decision(self.decision())
        with self.b.store.transaction() as db:
            op['status']='dispatched'; op['dispatched_at']=time.time(); self.b.store.save_operation(db,op)
        e=FakeExecutor(); out=Bridge(self.tmp.name).run_pending(e)
        self.assertEqual(e.calls,[]); self.assertEqual(out['status'],'uncertain')

    def test_wrong_and_late_receipts(self):
        result=self.step(FakeExecutor(fault='wrong_reply'))
        self.assertEqual(result['status'],'uncertain')
        self.assertEqual(self.raw()['cursor'],0)
        with self.assertRaises(Rejected): self.b.confirm_effect('other',{})

    def test_model_timeout_cancels_queued_action(self):
        self.b.submit_decision(self.decision()); self.b.model_timeout(); e=FakeExecutor()
        self.assertEqual(self.b.run_pending(e)['status'],'cancelled'); self.assertEqual(e.calls,[])

    def test_decision_deadline_cancels_queued_action(self):
        self.b.submit_decision(self.decision()); self.b.clock=lambda:time.time()+10; e=FakeExecutor()
        self.assertEqual(self.b.run_pending(e)['status'],'cancelled'); self.assertEqual(e.calls,[])

    def test_stop_without_model_and_without_database(self):
        with self.b.store.transaction() as db:
            start=time.monotonic(); self.b.stop_session()
            self.assertLess(time.monotonic()-start,.3)
        self.assertEqual(Bridge(self.tmp.name).get_state()['phase'],'stopped')
        self.assertFalse(self.b.preview_next_step()['allowed_actions'])

    def test_stop_queued_action(self):
        self.b.submit_decision(self.decision()); self.b.stop_session(); e=FakeExecutor()
        self.assertEqual(self.b.run_pending(e)['status'],'cancelled'); self.assertEqual(e.calls,[])

    def test_stop_during_native_work_does_not_advance_or_retract(self):
        self.b.submit_decision(self.decision()); e=FakeExecutor(delay=.2)
        t=threading.Thread(target=lambda:self.b.run_pending(e)); t.start()
        deadline=time.monotonic()+2
        while not e.calls and time.monotonic()<deadline: time.sleep(.001)
        self.assertTrue(e.calls); self.b.stop_session(); t.join(3)
        self.assertFalse(t.is_alive()); self.assertEqual(self.raw()['cursor'],0)
        self.assertEqual(self.b.get_state()['phase'],'stopped'); self.assertEqual(len(e.calls),1)

    def test_swap_rebinds_only_after_effect(self):
        for _ in range(3): self.step()
        before=self.raw(); self.assertEqual(before['observation']['front']['member1'],1)
        self.step(); after=self.raw()
        self.assertEqual(after['party_generation'],1); self.assertEqual(after['card_generation'],1)
        self.assertEqual(after['observation']['front']['member6'],1)
        nxt=self.b.preview_next_step()['allowed_actions'][0]['action']
        self.assertEqual(nxt['semantic']['actor_ref'],'member6')
        self.assertEqual(nxt['semantic']['observed_front_slot'],1)

    def test_bad_swap_does_not_advance(self):
        for _ in range(3): self.step()
        self.assertEqual(self.step(FakeExecutor(fault='wrong_swap'))['status'],'uncertain')
        self.assertEqual(self.raw()['cursor'],3); self.assertEqual(self.raw()['party_generation'],0)

    def test_unknown_cards_no_action(self):
        self.seed(lambda o:o['cards'][0].update(owner=None))
        self.assertFalse(self.b.preview_next_step()['allowed_actions']); self.assertEqual(self.raw()['fake_dispatches'],0)

    def test_partial_cards_no_action(self):
        self.seed(lambda o:o.update(cards=o['cards'][:4]))
        self.assertFalse(self.b.preview_next_step()['allowed_actions'])

    def test_missing_all_groups_requires_existing_reentry(self):
        self.seed(lambda o:[c.update(color='B') for c in o['cards']])
        p=self.b.preview_next_step(); self.assertFalse(p['allowed_actions'])
        self.assertIn('local_reentry_required_missing_cards',p['blockers'])

    def test_unknown_skill_and_target_block(self):
        aid=self.raw()['handoff']['plan']['turns'][0]['regular_actions'][0]['action_id']
        self.seed(lambda o:o['skill_available'].update({aid:None}))
        self.assertFalse(self.b.preview_next_step()['allowed_actions'])
        self.seed(lambda o:(o['skill_available'].update({aid:True}),o['target_semantics'].update({aid:None})))
        self.assertFalse(self.b.preview_next_step()['allowed_actions'])

    def test_unknown_result_pauses_not_failed(self):
        self.regular(); self.step(FakeExecutor(outcome='unknown'))
        self.assertEqual(self.raw()['phase'],'paused')
        self.assertEqual(self.raw()['retry']['sl_count'],0)

    def test_zero_damage_can_still_pass(self):
        self.regular(); op=self.step(FakeExecutor(outcome='passed'))
        self.assertEqual(op['effect']['result']['damage'],[0,0,0]); self.assertEqual(self.raw()['phase'],'succeeded')

    def test_retry_groups_before_sl_and_no_regular_replay_after_restart(self):
        self.regular(); used=self.raw()['used_actions'][:]
        first=self.b.preview_next_step()['allowed_actions'][0]['action']['group_id']
        self.step(FakeExecutor(outcome='failed')); self.step()  # restore
        self.b=Bridge(self.tmp.name)
        second=self.b.preview_next_step()['allowed_actions'][0]['action']['group_id']
        self.assertNotEqual(first,second); self.assertEqual(self.raw()['cursor'],10)
        self.step(FakeExecutor(outcome='failed')); self.step()  # restore -> first SL
        a=self.b.preview_next_step()['allowed_actions'][0]['action']
        self.assertEqual(a['kind'],'sl_skill'); self.assertEqual(a['semantic']['actor_ref'],'member2')
        self.assertEqual(a['semantic']['skill'],3); self.step()
        self.assertEqual(self.raw()['used_actions'][:10],used)
        self.assertEqual(self.b.preview_next_step()['allowed_actions'][0]['action']['group_id'],first)

    def test_exhaustion_preserves_sl_order_and_requests_reentry(self):
        self.regular(); kinds=[]
        for _ in range(30):
            p=self.b.preview_next_step()
            if not p['allowed_actions']:break
            a=p['allowed_actions'][0]['action']; kinds.append(a)
            self.step(FakeExecutor(outcome='failed') if a['kind']=='attack' else FakeExecutor())
        sl=[a['semantic'] for a in kinds if a['kind']=='sl_skill']
        self.assertEqual([(a['actor_ref'],a['skill']) for a in sl],[('member2',3),('member3',2)])
        self.assertEqual(len([a for a in kinds if a['kind']=='attack']),6)
        self.assertEqual(self.raw()['phase'],'reentry_required'); self.assertEqual(self.raw()['cursor'],10)

    def test_restore_requires_hp_np_cooldowns_and_identity(self):
        self.regular(); self.step(FakeExecutor(outcome='failed'))
        self.assertEqual(self.step(FakeExecutor(fault='bad_restore'))['status'],'uncertain')
        self.assertEqual(self.raw()['cursor'],10)

    def test_no_match_support_does_not_select_first_or_relax(self):
        snap=freeze_support(self.raw()['handoff']['plan']); context=dict(run_id='test',quest_attempt_id='test',identity_generation=0)
        listing=dict(context,source='manual_annotation',scene='support_list',frame_id='f',list_generation='l',captured_ms=10,
                     support_rows=[dict(row_id='wrong',selectable=True,values={'np_level':4},field_evidence_ids={'np_level':'f'})])
        r=select_support(snap,listing,context,10)
        self.assertEqual(r['status'],'no_match'); self.assertIsNone(r['selected'])
        listing['support_rows'][0]['values']={}
        self.assertEqual(select_support(snap,listing,context,10)['status'],'unknown')

    def test_arbitrary_action_fields_and_forged_permission_rejected(self):
        for key,value in [('action',{'kind':'skill','skill':9}),('allow_live',True),('coordinate',[1,2])]:
            d=self.decision(); d[key]=value
            with self.subTest(key=key),self.assertRaises(ValueError): validate_decision(d)
        with self.assertRaises(Rejected): self.b.run_pending(object())

    def test_evidence_path_traversal_denied(self):
        for path in ('../../auth.json','C:/secret','sl_acceptance/../secret'):
            with self.assertRaises(Rejected): self.b.get_evidence(path)

    def test_snapshot_cannot_mutate_saved_plan(self):
        snap=self.b.load_plan_snapshot(); snap['handoff']['plan']['title']='modified'
        self.assertNotEqual(self.raw()['handoff']['plan'].get('title'),'modified')

    def test_event_pagination_preserves_order(self):
        self.step(); all_events=self.b.get_events(0,100)['events']; collected=[]; after=0
        while True:
            page=self.b.get_events(after,2)
            if not page['events']:break
            collected+=page['events']; after=page['next_cursor']
        self.assertEqual(collected,all_events)
        self.assertEqual([e['event'] for e in all_events][-4:],['intent','dispatched','returned','effect_confirmed'])

    def test_stop_cli_works_with_database_locked(self):
        with self.b.store.transaction():
            p=subprocess.run([sys.executable,str(Path(__file__).parent/'stop.py'),'--session',self.tmp.name],
                             capture_output=True,timeout=2)
        self.assertEqual(p.returncode,0);self.assertTrue(self.b.store.stop_file.exists())

    def test_no_unverified_real_frame_trust_promotion(self):
        s=self.raw();o=stamp_observation(s,s['observation']);o['evidence_kind']='verified_adapter'
        with self.assertRaises(Rejected):self.b.ingest_fake_observation(o)
        self.assertEqual(self.raw()['state_version'],s['state_version'])

    def test_effect_frame_before_dispatch_never_advances(self):
        e=FakeExecutor(fault='lost_reply');op=self.step(e);effect=e.last_effect
        effect['observation']['captured_at']=op['dispatched_at']-.01
        with self.assertRaises(Rejected):self.b.confirm_effect(op['operation_id'],effect,reconciliation=True)
        self.assertEqual(self.raw()['cursor'],0)

    def test_effect_context_must_match_attempt(self):
        e=FakeExecutor(fault='lost_reply');op=self.step(e);effect=e.last_effect
        effect['observation']['quest_attempt_id']='other'
        with self.assertRaises(Rejected):self.b.confirm_effect(op['operation_id'],effect,reconciliation=True)

    def test_state_operation_event_and_observation_schemas(self):
        from jsonschema import validate
        from schemas import STATE,OPERATION,EVENT,OBSERVATION
        validate(self.b.get_state(),STATE);validate(self.raw()['observation'],OBSERVATION)
        validate(self.step(),OPERATION)
        for event in self.b.get_events()['events']:validate(event,EVENT)

    def test_process_crash_keeps_dispatch_intent_for_reconciliation(self):
        self.b.submit_decision(self.decision())
        code="""from core import Bridge
import os,sys,time
b=Bridge(sys.argv[1])
with b.store.transaction() as db:
 s=b.store.state(db);o=b.store.operation(db,operation_id=s['pending_operation'])
 o.update(status='dispatched',dispatched_at=time.time());b.store.save_operation(db,o)
 b.store.event(db,'simulated_process_crash_after_dispatch')
os._exit(7)
"""
        p=subprocess.run([sys.executable,'-c',code,self.tmp.name],cwd=Path(__file__).parent,capture_output=True)
        self.assertEqual(p.returncode,7);e=FakeExecutor()
        self.assertEqual(self.b.run_pending(e)['status'],'uncertain');self.assertEqual(e.calls,[])


class MonitorReaderTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name)
        self.data=dict(schema_version='vision-preview-1',captured_ms=time.monotonic()*1000,expired=False,
                       source='yolo_boxes_unverified',frame_id=1,actual_critical=[None,None,None])

    def read(self):
        from monitor_reader import read_monitor
        (self.root/'latest.json').write_text(json.dumps(self.data),encoding='utf-8')
        return read_monitor(self.root)

    def test_fresh_candidate_still_never_executable(self):
        r=self.read();self.assertEqual(r['status'],'legacy_unbound')
        self.assertIsNone(r['frame_age_ms']);self.assertIsNone(r['publication_latency_ms'])
        self.assertFalse(r['live_observation'])
        self.assertFalse(r['verified_for_execution']);self.assertFalse(r['device_dispatch'])

    def test_finished_stale_and_clock_reset_are_not_live(self):
        (self.root/'result.json').write_text('{}');self.assertFalse(self.read()['live_observation'])
        (self.root/'result.json').unlink();self.data['captured_ms']-=10000
        self.assertFalse(self.read()['live_observation'])
        self.data['captured_ms']=time.monotonic()*1000+1000000
        self.assertFalse(self.read()['live_observation'])

    def test_sample_hash_correspondence_and_traversal(self):
        raw=b'SYNTHETIC-NOT-A-REAL-IMAGE';(self.root/'frame.png').write_bytes(raw)
        self.data['sample']=dict(path='frame.png',sha256=hashlib.sha256(raw).hexdigest())
        self.assertTrue(self.read()['sample_hash_matches'])
        self.data['sample']['path']='../outside'
        with self.assertRaises(ValueError):self.read()


if __name__=='__main__':unittest.main(verbosity=2)
