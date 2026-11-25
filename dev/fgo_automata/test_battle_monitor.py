from copy import deepcopy
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest

from battle_monitor import ResultMonitor, requirements_from_turn
from card_rules import RetryCursor
from monitor_replay import replay
from turn_plan import new_plan,make_group
from yolo_detector import normalize_boxes,LocalYoloDetector


def fact(value, confidence=0.99, evidence='reviewed-frame'):
    return dict(value=value,confidence=confidence,evidence_id=evidence)


def setup(required=None,break_required=True):
    context=dict(session_id='offline-session',attempt_id='attempt-1',wave=1,turn=1,started_ms=100)
    requirements=dict(group_id='QAB',required_critical=required or [False,False,False],
                      break_required=break_required,break_target='enemy1')
    baseline=dict(context,source='manual_annotation',phase='pre_attack',captured_ms=50,
                  enemies={'enemy1':fact(2)})
    # Synthetic replay policy only: not calibrated for MuMu capture/inference.
    policy=dict(confidence=0.85,stable_frames=3,stable_ms=200,max_gap_ms=300,
                max_age_ms=400,deadline_ms=3000)
    return context,requirements,baseline,policy


def frame(stamp=200,bars=2,complete=True,extra=True,critical=None):
    return dict(schema_version='battle-frame-1',source='manual_annotation',session_id='offline-session',
                attempt_id='attempt-1',wave=1,turn=1,frame_id='frame-%s'%stamp,captured_ms=stamp,
                phase='post_player_attack' if complete and extra else 'player_attack',
                completion=dict(chain_resolved=fact(complete),extra_resolved=fact(extra)),
                enemies={'enemy1':fact(bars)},critical=critical or [None,None,None])


def settle(monitor,bars=2,critical=None):
    for stamp in (200,300,400):
        result=monitor.feed(frame(stamp,bars,critical=critical),stamp+10)
    return result


class ResultMonitorTests(unittest.TestCase):
    def test_no_break_only_after_entire_chain_and_extra(self):
        m=ResultMonitor(*setup())
        for stamp in (120,140,160):
            self.assertEqual(m.feed(frame(stamp,complete=False),stamp)['status'],'observing')
        self.assertEqual(m.feed(frame(180,extra=False),180)['reason'],'chain_or_extra_unresolved')
        result=settle(m)
        self.assertEqual(result['status'],'failed')
        self.assertEqual(result['reason'],'required_break_not_observed')
        self.assertEqual(result['recommendation'],'retry_required')
        self.assertFalse(result['game_input_sent'])

    def test_bar_count_reduction_proves_break_without_text_marker(self):
        m=ResultMonitor(*setup());result=settle(m,bars=1)
        self.assertEqual(result['status'],'passed');self.assertTrue(result['break_observed'])

    def test_absent_or_low_confidence_target_never_means_no_break(self):
        for kind in ('absent','low'):
            m=ResultMonitor(*setup())
            for stamp in (200,300,400):
                f=frame(stamp);f['enemies']={} if kind=='absent' else {'enemy1':fact(2,0.3)}
                self.assertEqual(m.feed(f,stamp)['status'],'observing')
            self.assertEqual(m.tick(3100)['status'],'unknown')
            self.assertEqual(m.result['recommendation'],'pause')

    def test_other_enemy_break_is_not_target_break(self):
        m=ResultMonitor(*setup())
        for stamp in (200,300,400):
            f=frame(stamp);f['enemies']['enemy2']=fact(0)
            result=m.feed(f,stamp)
        self.assertEqual(result['status'],'failed')
        m=ResultMonitor(*setup());f=frame();f['enemies']['enemy1']=fact(3)
        self.assertEqual(m.feed(f,200)['status'],'unknown')

    def test_one_frame_flicker_and_gaps_restart_stability(self):
        m=ResultMonitor(*setup())
        self.assertEqual(m.feed(frame(200,1),200)['status'],'observing')
        self.assertEqual(m.feed(frame(300,2),300)['status'],'observing')
        self.assertEqual(m.feed(frame(800,2),800)['status'],'observing')
        self.assertEqual(m.feed(frame(900,2),900)['status'],'observing')
        self.assertEqual(m.feed(frame(1000,2),1000)['status'],'failed')

    def test_required_critical_is_latched_by_attack_position_and_checked_after_extra(self):
        m=ResultMonitor(*setup([True,False,False]))
        first=frame(150,complete=False,critical=[fact(False),None,None])
        self.assertEqual(m.feed(first,150)['status'],'observing')
        result=settle(m,1)
        self.assertEqual(result['reason'],'required_critical_failed')
        m=ResultMonitor(*setup([False,False,False]))
        self.assertEqual(settle(m,1,[fact(True),None,None])['status'],'passed')

    def test_unknown_critical_and_conflicts_pause_instead_of_sl(self):
        m=ResultMonitor(*setup([True,False,False]))
        self.assertEqual(settle(m,1)['status'],'observing')
        self.assertEqual(m.tick(3100)['recommendation'],'pause')
        m=ResultMonitor(*setup([True,False,False]))
        m.feed(frame(200,critical=[fact(True),None,None]),200)
        self.assertEqual(m.feed(frame(300,critical=[fact(False),None,None]),300)['status'],'unknown')

    def test_raw_boxes_wrong_context_stale_and_reordered_are_unknown(self):
        cases=[]
        f=frame();f['source']='yolo_boxes_unverified';cases.append((f,200))
        f=frame();f['attempt_id']='old-attempt';cases.append((f,200))
        f=frame();f['turn']=2;cases.append((f,200))
        cases.append((frame(),700))
        cases.append((frame(),199))
        for f,now in cases:
            result=ResultMonitor(*setup()).feed(f,now)
            self.assertEqual(result['status'],'unknown');self.assertEqual(result['recommendation'],'pause')
        m=ResultMonitor(*setup());m.feed(frame(),200)
        self.assertEqual(m.feed(frame(),210)['reason'],'duplicate_or_reordered_frame')

    def test_stop_deadline_and_terminal_are_sticky(self):
        m=ResultMonitor(*setup());self.assertEqual(m.tick(110,stopped=True)['reason'],'stop_requested')
        self.assertEqual(m.feed(frame(),200)['reason'],'stop_requested')
        m=ResultMonitor(*setup());self.assertEqual(m.tick(3100)['status'],'unknown')

    def test_enemy_action_or_missing_phase_never_closes_game_late(self):
        for phase in ('enemy_action','turn_advanced','quest_result',None):
            m=ResultMonitor(*setup());f=frame();f['phase']=phase
            result=m.feed(f,200)
            self.assertEqual(result['recommendation'],'pause')
            self.assertFalse(result['game_input_sent'])

    def test_malformed_fields_and_stale_baseline_do_not_evaluate_failure(self):
        for key in ('completion','enemies'):
            m=ResultMonitor(*setup());f=frame();f[key]=[]
            self.assertEqual(m.feed(f,200)['status'],'unknown')
        context,requirements,baseline,policy=setup();baseline['captured_ms']=-1000
        with self.assertRaises(ValueError):ResultMonitor(context,requirements,baseline,policy)

    def test_retry_bridge_preserves_group_priority_skill_order_and_counts(self):
        cursor=RetryCursor(['QAB','BAA'],['sl-skill-2'])
        m=ResultMonitor(*setup());settle(m)
        self.assertEqual(m.acknowledge_retry(cursor),('restore',None))
        self.assertEqual((cursor.attempt_count,cursor.restart_count,cursor.sl_count),(1,0,0))
        with self.assertRaises(ValueError):m.acknowledge_retry(cursor)
        cursor.acknowledge('restore','passed');self.assertEqual(cursor.next_action(),('attack','BAA'))
        context,requirements,baseline,policy=setup();requirements['group_id']='BAA'
        m=ResultMonitor(context,requirements,baseline,policy);settle(m)
        self.assertEqual(m.acknowledge_retry(cursor),('restore',None))
        cursor.acknowledge('restore','passed');self.assertEqual(cursor.next_action(),('skill','sl-skill-2'))
        cursor.acknowledge('skill','passed');self.assertEqual(cursor.next_action(),('attack','QAB'))

    def test_exhausted_or_unknown_never_requests_implicit_sl_skill(self):
        cursor=RetryCursor(['QAB'],[]);m=ResultMonitor(*setup());settle(m)
        self.assertEqual(m.acknowledge_retry(cursor),('retreat_required',None))
        cursor=RetryCursor(['QAB'],['specified']);m=ResultMonitor(*setup());m.tick(3100)
        self.assertEqual(m.acknowledge_retry(cursor),('pause',None))

    def test_reuses_saved_np_sequence_and_rejects_unknown_configuration(self):
        plan=new_plan(1);turn=plan['turns'][0];g=make_group('member1','BB');g['group_id']='QAB'
        g['attack_sequence']=[dict(card_kind='np',owner_ref='member1')]+[dict(card_kind='normal',color='B',owner_ref='member1',require_critical=True) for _ in range(2)]
        turn['groups']=[g];turn['result_requirements']=dict(require_break=True,break_target='enemy1')
        req=requirements_from_turn(turn,'QAB');self.assertEqual(req['required_critical'],[False,True,True])
        g['attack_sequence'][1]['require_critical']=None
        with self.assertRaises(ValueError):requirements_from_turn(turn,'QAB')

    def test_replay_logs_and_does_not_overwrite_evidence(self):
        context,requirements,baseline,policy=setup()
        source=dict(context=context,requirements=requirements,baseline=baseline,policy=policy,
                    frames=[dict(now_ms=t,frame=frame(t)) for t in (200,300,400)])
        with tempfile.TemporaryDirectory() as directory:
            src=Path(directory)/'input.json';dst=Path(directory)/'events.jsonl'
            src.write_text(json.dumps(source),encoding='utf-8')
            self.assertEqual(replay(src,dst)['status'],'failed')
            self.assertEqual(len(dst.read_text(encoding='utf-8').splitlines()),3)
            with self.assertRaises(FileExistsError):replay(src,dst)


class TensorFixture:
    def __init__(self,values):self.values=values
    def cpu(self):return self
    def tolist(self):return self.values


class YoloContractTests(unittest.TestCase):
    def test_documented_boxes_are_normalized_without_battle_inference(self):
        result=SimpleNamespace(names={0:'enemy_hp_panel'},boxes=SimpleNamespace(
            xyxy=TensorFixture([[10,20,100,60]]),conf=TensorFixture([0.97]),cls=TensorFixture([0.0])))
        self.assertEqual(normalize_boxes(result,{'0':'enemy_hp_panel'})[0]['label'],'enemy_hp_panel')
        result.boxes.xyxy=TensorFixture([[100,20,10,60]])
        with self.assertRaises(ValueError):normalize_boxes(result,{'0':'enemy_hp_panel'})

    def test_wrong_names_and_missing_weights_fail_before_loading_or_downloading(self):
        result=SimpleNamespace(names={0:'person'},boxes=None)
        with self.assertRaises(ValueError):normalize_boxes(result,{'0':'break_marker'})
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaises(ValueError):LocalYoloDetector(Path(directory)/'missing.pt',{})


if __name__=='__main__':unittest.main()
