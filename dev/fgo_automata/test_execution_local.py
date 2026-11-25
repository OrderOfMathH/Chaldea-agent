from copy import deepcopy
from pathlib import Path
import tempfile
import threading
import unittest

from execution_local import LocalAttackObserver, recovery_review, single_boss_requirements, acknowledge_local_failure
from critical_close import LocalCloseController
from card_rules import RetryCursor
from test_critical_pipeline import observation, CTX, FakeLifecycle
import test_critical_pipeline
from test_battle_monitor import setup, frame, fact
from test_execution_native import Harness
from fake import FakeExecutor


class LocalTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.time=[1110];self.cancel=threading.Event();self.lifecycle=FakeLifecycle(self.time)
        self.close=LocalCloseController(self.tmp.name,self.lifecycle,CTX,clock=lambda:self.time[0])

    def observer(self):
        ctx=deepcopy(CTX);p=setup()[3];p.update(deadline_ms=45000,stable_ms=20,stable_frames=2)
        req=dict(group_id='QAB',required_critical=[True]*3,break_required=True,break_target='enemy1')
        baseline=dict(ctx,phase='pre_attack',source='manual_annotation',captured_ms=990,
                      enemies={'enemy1':fact(2)},enemy_binding_id='boss-one')
        return LocalAttackObserver(ctx,['Louhi']*3,req,baseline,p,self.close,self.cancel.is_set)

    def completion(self,stamp,bars=2,complete=True,extra=True):
        f=frame(stamp,bars,complete,extra,[fact(True)]*3)
        f.update({k:CTX[k] for k in ('session_id','attempt_id','wave','turn')})
        f['enemy_binding_id']='boss-one'
        return f

    def test_early_failure_closes_locally_once_before_third_and_extra(self):
        observer=self.observer();r=observer.feed_critical(observation(),1110)
        self.assertEqual(r['close_result']['status'],'dry_run')
        self.assertEqual(r['actual_critical'],[False,None,None])
        self.assertIsNone(observer.feed_critical(observation(stamp=1120,frame='hit2'),1130)['close_request'])
        self.assertEqual(observer.feed_completion(self.completion(1140),1140)['reason'],'early_failure_recovery_pending')

    def test_unknown_zero_or_expired_no_close(self):
        observer=self.observer()
        for stamp,value,proof in [(1100,None,'blue_zero'),(1120,False,'popup_absent')]:
            r=observer.feed_critical(observation(value,stamp,str(stamp),proof_kind=proof),stamp+10)
            self.assertIsNone(r['close_request'])
        self.assertIsNone(observer.feed_critical(observation(stamp=1130,frame='stale'),2000)['close_request'])
        self.assertFalse(self.close.used)

    def test_break_failure_waits_extra_and_same_boss_stable_evidence(self):
        observer=self.observer()
        r=observer.feed_completion(self.completion(1100,extra=False),1110)
        self.assertEqual(r['status'],'observing');self.assertFalse(self.close.used)
        r=observer.feed_completion(self.completion(1120),1130);self.assertEqual(r['status'],'observing')
        self.time[0]=1160;r=observer.feed_completion(self.completion(1150),1160)
        self.assertEqual(r['reason'],'required_break_not_observed');self.assertEqual(r['close_result']['status'],'dry_run')
        self.assertEqual(r['close_request']['schema_version'],'battle-close-request-1')

    def test_boss_changed_or_stop_prevents_close(self):
        observer=self.observer();f=self.completion(1100);f['enemy_binding_id']='other'
        self.assertEqual(observer.feed_completion(f,1110)['status'],'unknown')
        self.cancel.set();self.assertIsNone(observer.feed_critical(observation(),1110)['close_request'])
        self.assertFalse(self.close.used)

    def test_existing_device_owner_close_preserves_its_lock_and_stop_channel(self):
        (Path(self.tmp.name)/'probe.lock').write_text('existing-owner')
        close=LocalCloseController(self.tmp.name,self.lifecycle,CTX,clock=lambda:self.time[0],dry_run=False,
            gates=dict(recognition_accepted=True,close_window_accepted=True),owner_guard=lambda:True,
            stop_check=self.cancel.is_set)
        request=self.observer().critical.feed(observation(),1110)['close_request']
        result=close.request(request)
        self.assertEqual(result['status'],'process_absent_observed')
        self.assertEqual(self.lifecycle.calls,['close'])
        self.assertEqual((Path(self.tmp.name)/'probe.lock').read_text(),'existing-owner')
        self.assertEqual(close.request(request)['reason'],'already_requested')
        self.assertEqual(result['request_to_dispatch_ms'],0)  # fake clock, NOT a measured game latency

    def test_owner_lost_and_external_stop_do_not_close(self):
        request=self.observer().critical.feed(observation(),1110)['close_request']
        close=LocalCloseController(self.tmp.name,self.lifecycle,CTX,clock=lambda:self.time[0],dry_run=False,
            gates=dict(recognition_accepted=True,close_window_accepted=True),owner_guard=lambda:False)
        self.assertEqual(close.request(request)['status'],'failed');self.assertEqual(self.lifecycle.calls,[])
        self.cancel.set();self.close.stop_check=self.cancel.is_set
        self.assertEqual(self.close.request(request)['reason'],'stopped')

    def test_recovery_compares_hp_np_cooldown_identities_generations_and_progress(self):
        before=test_critical_pipeline.RecoveryTests().checkpoint()
        before.update(plan_sha256='p',quest_attempt_id='q',hp={'Louhi':10000},np={'Louhi':60},
                      party_slots={'Louhi':1},party_generation=4,card_generation=6)
        after=deepcopy(before);after.update(party_generation=5,card_generation=7)
        progress=dict(cursor=10,used_actions=['skill1'],retry={'phase':'restore'})
        self.assertTrue(recovery_review(before,after,1110,progress,progress)['verified'])
        for key in ('hp','np','cooldowns','party_slots','party_generation','quest_attempt_id'):
            bad=deepcopy(after);bad[key]=None
            self.assertFalse(recovery_review(before,bad,1110,progress,progress)['verified'],key)
        self.assertFalse(recovery_review(before,after,1110,progress,dict(progress,cursor=0))['verified'])
        self.assertFalse(recovery_review(before,after,1110,progress,progress)['replay_allowed'])

    def test_early_failure_advances_same_persistent_retry_once_and_no_regular_replay(self):
        h=Harness(Path(self.tmp.name)/'bridge')
        for _ in range(10):h.step()
        op=h.dispatch_route();s=h.state();a=op['action']
        evidence=dict(reason='early_critical_failure',close_request=dict(session_id=s['session_id'],
            attempt_id=op['operation_id'],wave=1,turn=1,position=1,actor_id=a['semantic'][0]['owner_ref'],value=False),
            close_result=dict(status='dry_run'))
        after=acknowledge_local_failure(h.b,op['operation_id'],evidence)
        self.assertEqual(after['cursor'],10);self.assertEqual(after['retry']['attempt_count'],1)
        self.assertEqual(after['retry']['phase'],'restore');self.assertEqual(after['retry']['sl_count'],0)
        with self.assertRaises(ValueError):acknowledge_local_failure(h.b,op['operation_id'],evidence)

    def test_retry_uses_all_groups_before_named_sl_and_stops_after_t1(self):
        h=Harness(Path(self.tmp.name)/'retry')
        for _ in range(10):h.step()
        order=[]
        for _ in range(30):
            s=h.state();preview=h.b.preview_next_step()
            if not preview['allowed_actions']:break
            action=preview['allowed_actions'][0]['action'];order.append((action['kind'],action.get('group_id'),action.get('source_action_id')))
            if action['kind']=='restore':
                h.b.submit_decision(__import__('fake').make_decision(preview));h.clock.tick()
                h.b.clock=h.clock.tick
                h.b.run_pending(FakeExecutor())
                h.b.clock=h.clock
                # Synthetic restore must also re-observe 01's entity evidence.
                s=h.state();h.clock.tick();o=__import__('fake').stamp_observation(s,s['observation'],h.clock)
                h.b.ingest_fake_observation(__import__('test_execution_native').enriched(o))
                h.reobserve_cards()
            else:h.step('failed')
        attacks=[x[1] for x in order if x[0]=='attack']
        groups=[g['group_id'] for g in h.state()['handoff']['plan']['turns'][0]['groups']]
        self.assertEqual(attacks,groups*3)
        sl=[x[2] for x in order if x[0]=='sl_skill']
        self.assertEqual(sl,[a['action_id'] for a in h.state()['handoff']['plan']['turns'][0]['sl_actions']])
        self.assertEqual(h.state()['phase'],'reentry_required');self.assertEqual(h.state()['cursor'],10)


if __name__=='__main__':unittest.main()
