"""Trial-control tests; synthetic inputs do not count as game/SL acceptance."""
import importlib.util
import json
import os
from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

import numpy as np
from PIL import Image

from damage_trial import TrialDamageFusion,digit_features
from trial_recording import SegmentedTrialRecording

ROOT=Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location('bbq_trial',ROOT.parents[1]/'tools/bbq_supervised_trial.py')
worker=importlib.util.module_from_spec(spec);spec.loader.exec_module(worker)


class DamageFusionTests(unittest.TestCase):
    def setUp(self):
        self.rgb=np.asarray(Image.open(ROOT/'evidence/qab_latency_20261020/review-vf1285.png').convert('RGB'))
        self.normal=dict(label='normal_damage_number',confidence=.95,xyxy=[337,343,529,400])
        self.banner=dict(position=1,score=.99)
        self.fusion=TrialDamageFusion()

    def feed(self,n,detections=None,banner=None,age=20):
        return self.fusion.feed(n,1000+n*50,1000+n*50+age,self.rgb,
            [self.normal] if detections is None else detections,self.banner if banner is None else banner)

    def test_explicit_normal_two_fresh_frames_after_binding_emit_once(self):
        self.assertIsNone(self.feed(1)['close_candidate'])
        self.assertIsNone(self.feed(2)['close_candidate'])
        result=self.feed(3)
        self.assertEqual(result['close_candidate']['position'],1)
        self.assertEqual(result['actual_critical'],[False,None,None])
        self.assertIsNone(self.feed(4)['close_candidate'])

    def test_missing_popup_and_boxes_remains_unknown(self):
        for n in range(1,8):r=self.feed(n,[])
        self.assertEqual(r['actual_critical'],[None]*3)
        self.assertIsNone(r['close_candidate'])

    def test_unknown_banner_stale_and_extra_never_close(self):
        self.assertIsNone(self.feed(1,banner=dict(position=None))['close_candidate'])
        self.assertIsNone(self.feed(2,age=400)['close_candidate'])
        self.assertIsNone(self.feed(3,banner=dict(position=None,extra=True))['close_candidate'])
        self.assertIsNone(self.feed(4)['close_candidate'])

    def test_wrong_ordinal_order_abstains(self):
        self.feed(1,banner=dict(position=3));r=self.feed(2,banner=dict(position=3))
        self.assertEqual(r['reason'],'ordinal_order_conflict')
        self.assertIsNone(r['close_candidate'])

    def test_hud_and_gold_are_not_blue_digit_evidence(self):
        self.assertFalse(digit_features(self.rgb,[200,650,400,700])['accepted'])
        gold=np.zeros((720,1280,3),dtype=np.uint8);gold[343:400,337:529]=[220,170,25]
        self.assertFalse(digit_features(gold,[337,343,529,400])['accepted'])

    def test_conflicting_popup_and_normal_halts(self):
        positive=dict(label='critical_damage_popup',confidence=.95,xyxy=[700,400,820,430])
        self.feed(1,[]);r=self.feed(2,[positive,self.normal])
        self.assertEqual(r['reason'],'positive_negative_conflict')
        self.assertIsNone(r['close_candidate'])

    def test_real_single_blue_zero_accepts_and_critical_zero_rejects(self):
        base=ROOT/'evidence/bbq_sl_20261021/review'
        blue=np.asarray(Image.open(base/'source-3104.png').convert('RGB'))
        golden=np.asarray(Image.open(base/'source-3126.png').convert('RGB'))
        self.assertTrue(digit_features(blue,[615,294,662,350])['accepted'])
        self.assertFalse(digit_features(golden,[523,329,571,383])['accepted'])
        background=np.zeros((720,1280,3),np.uint8);background[:]=[0,80,240]
        self.assertFalse(digit_features(background,[615,294,662,350])['accepted'])

    def test_zero_negative_emits_on_second_card_without_third_or_extra(self):
        base=ROOT/'evidence/bbq_sl_20261021/review'
        rgb=np.asarray(Image.open(base/'source-3104.png').convert('RGB'))
        positive=dict(label='critical_damage_popup',confidence=.95,xyxy=[397,193,531,231])
        normal=dict(label='normal_damage_number',confidence=.95,xyxy=[615,294,662,350])
        f=TrialDamageFusion()
        f.feed(1,1000,1020,rgb,[],dict(position=1))
        self.assertEqual(f.feed(2,1050,1070,rgb,[positive],dict(position=1))['actual_critical'][0],True)
        f.feed(3,1100,1120,rgb,[normal],dict(position=2))
        self.assertIsNone(f.feed(4,1150,1170,rgb,[normal],dict(position=2))['close_candidate'])
        result=f.feed(5,1200,1220,rgb,[normal],dict(position=2))
        self.assertEqual(result['close_candidate']['position'],2)
        self.assertEqual(result['actual_critical'],[True,False,None])

    def test_unobserved_card_is_reported_but_never_fabricates_failure(self):
        self.feed(1,[]);self.feed(2,[])
        self.feed(3,[],dict(position=2));result=self.feed(4,[],dict(position=2))
        self.assertEqual(result['missed_required_positions'],[1])
        self.assertIsNone(result['close_candidate'])


class RecordingTests(unittest.TestCase):
    def test_segments_and_capacity_gate(self):
        with tempfile.TemporaryDirectory() as tmp:
            recorder=SegmentedTrialRecording(tmp,segment_seconds=.05)
            stamp=time.monotonic()*1000
            self.assertFalse(recorder.readiness(stamp)['ready'])
            for i in range(4):
                recorder.put(dict(frame_id=i,image=np.zeros((720,1280,3),np.uint8),
                    captured_ms=stamp+i*60,capture_ms=1))
            recorder.close()
            meta=recorder.metadata()
            self.assertIsNone(meta['recording_error'])
            self.assertEqual(meta['frames'],4)
            self.assertEqual(len(meta['segments']),4)
            self.assertTrue(recorder.readiness(stamp+200)['ready'])
            recorder.max_bytes=recorder.bytes_written()+1
            self.assertFalse(recorder.readiness(stamp+200)['ready'])


class FakeLifecycle:
    def __init__(self):self.calls=[]
    def app(self,action,before_dispatch):
        before_dispatch();self.calls.append(action);return dict(errcode=0)
    def state(self):return dict(pids=[],foreground_package=None)


class DispatchTests(unittest.TestCase):
    def test_confirmed_candidate_bypasses_preview_and_readiness_file_io(self):
        with tempfile.TemporaryDirectory() as tmp:
            trial=worker.Trial.__new__(worker.Trial)
            trial.directory=Path(tmp);trial.rows=1;trial.committed_ms=time.monotonic()*1000
            trial.cancel=threading.Event();trial.actual=[None]*3;trial.guard_at=time.monotonic()*1000
            trial.detector=type('Detector',(),dict(model=type('Model',(),dict(predict=lambda *a,**k:[None]))()))()
            trial.manifest=dict(names={0:'critical_damage_popup',1:'normal_damage_number'})
            trial.banner=type('Banner',(),dict(predict=lambda *a:dict(position=2)))()
            now=time.monotonic()*1000
            candidate=dict(position=2,captured_ms=now)
            judgement=dict(actual_critical=[True,False,None],close_candidate=candidate,reason='test')
            trial.fusion=type('Fusion',(),dict(feed=lambda *a:judgement))()
            calls=[];trial.log=lambda *a,**kw:calls.append('log')
            trial.close_once=lambda c:calls.append('close') or dict(status='process_absent_observed')
            with patch.object(worker,'normalize_boxes',return_value=[]),patch.object(worker,'atomic_json',side_effect=AssertionError('Nonessential I/O before close')):
                trial.process(dict(frame_id=5,captured_ms=now,capture_ms=1,resize_ms=1,image=np.zeros((720,1280,3),np.uint8)))
            self.assertIn('close',calls)
            self.assertTrue(trial.cancel.is_set())

    def test_same_owner_once_close_and_expired_or_stop_rejection(self):
        with tempfile.TemporaryDirectory() as tmp,patch.object(worker,'ROOT',Path(tmp)):
            root=Path(tmp);directory=root/'run';directory.mkdir()
            trial=worker.Trial.__new__(worker.Trial)
            trial.directory=directory;trial.cancel=threading.Event();trial.guard_cancel=threading.Event()
            trial.close_used=False;trial.guard_at=time.monotonic()*1000
            trial.recording=type('Recording',(),dict(error=None))()
            adapter=FakeLifecycle();trial.source=type('Source',(),dict(lifecycle=adapter))()
            lease=root/'probe.lock';lease.write_text(json.dumps(dict(pid=os.getpid(),run=str(directory.resolve()))))
            trial.lease_fd=1
            with self.assertRaises(RuntimeError):trial.close_once(dict(captured_ms=trial.guard_at-1000))
            self.assertEqual(adapter.calls,[])
            trial.cancel.set()
            with self.assertRaises(RuntimeError):trial.close_once(dict(captured_ms=trial.guard_at))
            trial.cancel.clear()
            result=trial.close_once(dict(captured_ms=time.monotonic()*1000,position=1))
            self.assertEqual(result['status'],'process_absent_observed')
            self.assertFalse(result['battle_restored'])
            with self.assertRaises(RuntimeError):trial.close_once(dict(captured_ms=time.monotonic()*1000))
            self.assertEqual(adapter.calls,['close'])


if __name__=='__main__':unittest.main()
