"""Safety and timing semantics; fakes here do not count as MuMu SL acceptance."""
from copy import deepcopy
import json
from pathlib import Path
import tempfile
import threading
import unittest

from critical_monitor import PerCardCriticalMonitor, verify_recovery
from critical_close import LocalCloseController


CTX=dict(session_id='s',attempt_id='a',wave=3,turn=3,started_ms=1000)


def observation(value=False, stamp=1100, frame='f1', **kwargs):
    o=dict(CTX, schema_version='critical-observation-1',frame_id=frame,captured_ms=stamp,
           position=1,actor_id='Louhi',phase='player_attack',source='verified_fusion',
           binding_evidence_id='selected-card-proof',value=value,confidence=.99,
           damage_region_visible=True,evidence_id='damage1',
           proof_kind='critical_damage_popup' if value else 'validated_noncritical_damage',
           negative_validation_id='independent-negative-evaluation',
           coverage=dict(complete=True,occluded=False,max_gap_ms=33))
    o.update(kwargs)
    return o


class CardEvidenceTests(unittest.TestCase):
    def setUp(self):self.monitor=PerCardCriticalMonitor(CTX,['Louhi']*3,[True]*3)
    def test_early_failure_does_not_wait_for_third_or_extra(self):
        result=self.monitor.feed(observation(),1110)
        self.assertEqual(result['actual_critical'],[False,None,None])
        self.assertEqual(result['close_request']['position'],1)
    def test_multi_hit_same_card_and_one_request(self):
        self.assertIsNotNone(self.monitor.feed(observation(),1110)['close_request'])
        self.assertIsNone(self.monitor.feed(observation(stamp=1120,frame='hit2'),1130)['close_request'])
        self.assertEqual(self.monitor.actual,[False,None,None])
    def test_missing_gold_and_popup_are_unknown(self):
        for value,proof in [(False,'popup_absent'),(False,'red_damage'),(None,'gold_absent')]:
            self.monitor.feed(observation(value=value,stamp=1100,proof_kind=proof),1110)
        self.assertEqual(self.monitor.actual,[None]*3)
    def test_experimental_boxes_cannot_confirm_negative(self):
        r=self.monitor.feed(observation(source='experimental_vision'),1110)
        self.assertEqual(r['reason'],'experimental_evidence_only')
        self.assertIsNone(r['close_request'])
    def test_wrong_actor_and_unbound_position(self):
        for i,extras in enumerate([dict(actor_id='Alice'),dict(position=4),dict(binding_evidence_id=None)]):
            self.monitor.feed(observation(stamp=1100+i,frame=str(i),**extras),1110+i)
        self.assertEqual(self.monitor.actual,[None]*3)
    def test_expiry_and_context_change(self):
        self.assertEqual(self.monitor.feed(observation(),1500)['reason'],'expired_or_future')
        self.assertEqual(self.monitor.feed(observation(turn=4),1510)['reason'],'context_mismatch')
        self.assertEqual(self.monitor.actual,[None]*3)
    def test_occlusion_and_gap_block_negative(self):
        self.monitor.feed(observation(coverage=dict(complete=True,occluded=True,max_gap_ms=20)),1110)
        self.monitor.feed(observation(stamp=1120,frame='2',coverage=dict(complete=True,occluded=False,max_gap_ms=150)),1130)
        self.assertEqual(self.monitor.actual,[None]*3)
    def test_conflict_is_unknown_and_stops_further_dispatch(self):
        self.monitor.feed(observation(value=True),1110)
        r=self.monitor.feed(observation(stamp=1120,frame='2'),1130)
        self.assertEqual(r['reason'],'conflicting_card_evidence')
        self.assertEqual(r['actual_critical'],[None]*3)
        self.assertIsNone(r['close_request'])
    def test_stop_enemy_phase_and_reordered_result(self):
        self.assertEqual(self.monitor.feed(observation(phase='enemy_action'),1110)['reason'],
                         'recovery_window_closed_or_unknown')
        self.assertIsNone(self.monitor.feed(observation(stamp=1120,frame='2'),1130)['close_request'])
    def test_nonrequired_negative_does_not_close(self):
        m=PerCardCriticalMonitor(CTX,['Louhi']*3,[False]*3)
        self.assertIsNone(m.feed(observation(),1110)['close_request'])
    def test_attempt_deadline_rejects_even_fresh_frame(self):
        m=PerCardCriticalMonitor(CTX,['Louhi']*3,[True]*3,deadline_ms=200)
        self.assertEqual(m.feed(observation(stamp=1200),1210)['reason'],'attempt_deadline')


class FakeLifecycle:
    def __init__(self, clock):self.calls=[];self.clock=clock;self.delay=0;self.cancel=None
    def app(self, action, before_dispatch=None):
        self.clock[0]+=self.delay
        if self.cancel:self.cancel.set()
        before_dispatch()
        self.calls.append(action);self.clock[0]+=20
        return {'errcode':0}
    def state(self):self.clock[0]+=10;return {'pids':[]}


class CloseTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name)
        self.clock=[1110];self.adapter=FakeLifecycle(self.clock)
        self.request=PerCardCriticalMonitor(CTX,['Louhi']*3,[True]*3).feed(observation(),1110)['close_request']
    def tearDown(self):self.temp.cleanup()
    def controller(self,**kw):
        return LocalCloseController(self.root,self.adapter,CTX,clock=lambda:self.clock[0],**kw)
    def test_default_dry_run_and_dedup(self):
        c=self.controller()
        self.assertEqual(c.request(self.request)['status'],'dry_run')
        self.assertEqual(c.request(self.request)['reason'],'already_requested')
        self.assertEqual(self.adapter.calls,[])
    def test_unaccepted_actual_close_is_rejected(self):
        self.assertEqual(self.controller(dry_run=False).request(self.request)['reason'],'acceptance_gates_open')
        self.assertEqual(self.adapter.calls,[])
    def test_injected_close_reports_timings_not_restore(self):
        c=self.controller(dry_run=False,gates=dict(recognition_accepted=True,close_window_accepted=True))
        r=c.request(self.request)
        self.assertEqual(r['status'],'process_absent_observed')
        self.assertEqual(r['request_to_absence_upper_bound_ms'],30)
        self.assertFalse(r['battle_restored'])
        self.assertEqual(self.adapter.calls,['close'])
        events=[json.loads(line)['event'] for line in c.log_path.read_text().splitlines()]
        self.assertEqual(events,['request_received','dispatch_prepared','command_return','process_poll','finished'])
    def test_expiry_during_instance_query_rejects(self):
        self.adapter.delay=500
        r=self.controller(dry_run=False,gates=dict(recognition_accepted=True,close_window_accepted=True)).request(self.request)
        self.assertEqual(r['status'],'failed');self.assertEqual(self.adapter.calls,[])
    def test_stop_during_instance_query_rejects(self):
        cancel=threading.Event();self.adapter.cancel=cancel
        self.controller(dry_run=False,gates=dict(recognition_accepted=True,close_window_accepted=True),cancel=cancel).request(self.request)
        self.assertEqual(self.adapter.calls,[])
    def test_durable_intent_blocks_second_controller(self):
        gates=dict(recognition_accepted=True,close_window_accepted=True)
        self.controller(dry_run=False,gates=gates).request(self.request)
        r=self.controller(dry_run=False,gates=gates).request(self.request)
        self.assertEqual(r['status'],'failed');self.assertEqual(self.adapter.calls,['close'])
    def test_stale_wrong_attempt_and_stop(self):
        self.clock[0]=1600
        self.assertEqual(self.controller().request(self.request)['reason'],'expired_or_future')
        self.request['attempt_id']='other'
        self.assertEqual(self.controller().request(self.request)['reason'],'context_mismatch')
        (self.root/'STOP').touch()
        self.assertEqual(self.controller().request(self.request)['reason'],'stopped')


class RecoveryTests(unittest.TestCase):
    def checkpoint(self):
        return dict(session_id='s',quest_identity='reviewed-quest',wave=3,turn=3,party=['Louhi','Alice','LancerArtoria'],
            used_skills=['Louhi1','Louhi3'],cooldowns={'Louhi2':0},effects=['reviewed-effect'],
            cards=['LouhiQ','LouhiB1','LouhiB2','AliceA','LancerQ'],source='manual_annotation',
            phase='player_command',complete=True,evidence_id='screenshot',captured_ms=1100)
    def test_launch_alone_is_not_recovery(self):
        self.assertFalse(verify_recovery(self.checkpoint(),dict(app_ready=True),1110)['verified'])
    def test_changed_skill_does_not_replay(self):
        before=self.checkpoint();after=deepcopy(before);after['used_skills'].append('Louhi2')
        r=verify_recovery(before,after,1110)
        self.assertEqual(r['mismatched_fields'],['used_skills']);self.assertFalse(r['replay_allowed'])
    def test_checkpoint_matches_but_no_skill_replay(self):
        r=verify_recovery(self.checkpoint(),self.checkpoint(),1110)
        self.assertTrue(r['verified']);self.assertFalse(r['replay_allowed'])


if __name__=='__main__':unittest.main()
