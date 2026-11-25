import ctypes
import json
from pathlib import Path
import struct
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import numpy as np

from live_monitor import LiveMonitor,LatestFrameQueue,replace_shared
from live_panel import MonitorPanel
from mumu_capture import decode_adb_raw,NativeMuMuCapture
from mumu_lifecycle import PACKAGE


class Source:
    def __init__(self):self.connected=False;self.closed=False;self.count=0
    def connect(self):self.connected=True;return self.metadata()
    def capture(self):self.count+=1;return np.zeros((24,32,3),dtype=np.uint8)
    def metadata(self):return dict(closed=self.closed)
    def close(self):self.closed=True


class Detector:
    def __init__(self):self.calls=0;self.cancel=None
    def predict(self,image):
        self.calls+=1
        if self.cancel:self.cancel.set()
        return dict(source='yolo_boxes_unverified',weights_sha256='test-only',
            detections=[dict(label='attack_button',confidence=.99,xyxy=[0,0,10,10])])


class LiveTests(unittest.TestCase):
    def test_card_panel_can_launch_without_yolo_weights(self):
        import tkinter as tk
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);python=root/'.venv-vision/Scripts/python.exe'
            python.parent.mkdir(parents=True);python.touch()
            master=tk.Tk();master.withdraw()
            panel=MonitorPanel(master,root=root);panel.cards_only.set(True)
            panel.card_bindings.set('reviewed-front.json')
            try:
                with patch('live_panel.subprocess.Popen') as launch:
                    panel.start()
                    args=launch.call_args[0][0]
                    self.assertIn('--cards-only',args)
                    self.assertEqual(args[args.index('--card-bindings')+1],'reviewed-front.json')
                    self.assertFalse((root/'probe.lock').exists())
            finally:
                if panel.timer:panel.after_cancel(panel.timer)
                master.destroy()

    def test_windows_publication_retries_are_bounded(self):
        with patch('live_monitor.Path.replace',side_effect=[PermissionError(),PermissionError(),None]) as replace:
            with patch('live_monitor.time.sleep'):
                replace_shared('temporary','target')
            self.assertEqual(replace.call_count,3)
        with patch('live_monitor.Path.replace',side_effect=PermissionError()) as replace:
            with patch('live_monitor.time.sleep'):
                with self.assertRaises(PermissionError):replace_shared('temporary','target')
            self.assertEqual(replace.call_count,9)

    def test_latest_queue_keeps_only_newest(self):
        q=LatestFrameQueue()
        for i in range(20):q.put(i)
        self.assertEqual(q.get(),19);self.assertEqual(q.dropped,19)

    def test_duration_cleanup_evidence_and_no_verified_fusion(self):
        with tempfile.TemporaryDirectory() as directory:
            s=Source();m=LiveMonitor(directory,s,Detector(),duration=.15,fps=20)
            result=m.run();self.assertEqual(result['outcome'],'duration_complete')
            self.assertTrue(s.closed);self.assertGreater(result['processed'],0)
            self.assertFalse((Path(directory)/'probe.lock').exists())
            data=json.loads((m.directory/'latest.json').read_text(encoding='utf-8'))
            self.assertEqual(data['source'],'yolo_boxes_unverified')
            self.assertEqual(data['battle_result'],'unknown');self.assertFalse(data['sl_allowed'])
            self.assertIsNone(data['break_observed']);self.assertEqual(data['phase'],'unknown')
            self.assertTrue((m.directory/'preview.jpg').exists())

    def test_preexisting_stop_does_not_connect(self):
        with tempfile.TemporaryDirectory() as directory:
            run=Path(directory)/'run';run.mkdir();(run/'STOP').touch()
            source=Source();m=LiveMonitor(directory,source,Detector(),run,duration=.1)
            self.assertEqual(m.run()['outcome'],'stopped');self.assertFalse(source.connected)

    def test_owned_lock_is_preserved(self):
        with tempfile.TemporaryDirectory() as directory:
            lock=Path(directory)/'probe.lock';lock.write_text('other-session')
            source=Source();result=LiveMonitor(directory,source,Detector(),duration=.1).run()
            self.assertEqual(result['outcome'],'failed');self.assertEqual(lock.read_text(),'other-session')
            self.assertFalse(source.connected)

    def test_stop_during_prediction_drops_result(self):
        with tempfile.TemporaryDirectory() as directory:
            detector=Detector();source=Source();m=LiveMonitor(directory,source,detector,duration=1)
            detector.cancel=m.cancel;result=m.run()
            self.assertEqual(result['outcome'],'stopped');self.assertEqual(result['processed'],0)
            self.assertFalse((m.directory/'latest.json').exists());self.assertTrue(source.closed)

    def test_stale_frame_skips_inference_and_saved_limit(self):
        with tempfile.TemporaryDirectory() as directory:
            detector=Detector();m=LiveMonitor(directory,Source(),detector,save_max=1)
            item=dict(frame_id=1,captured_ms=time.monotonic()*1000-2000,capture_ms=20,image=np.zeros((24,32,3),dtype=np.uint8))
            m.process(item);self.assertEqual(detector.calls,0);self.assertEqual(m.stale,1)
            for index in (2,3):
                item.update(frame_id=index,captured_ms=time.monotonic()*1000);(m.directory/'snapshot.request').touch();m.process(item)
            self.assertEqual(len(list(m.directory.glob('frame-*.png'))),1)
            self.assertFalse((m.directory/'snapshot.request').exists())
            latest=json.loads((m.directory/'latest.json').read_text(encoding='utf-8'))
            self.assertEqual(latest['snapshot_rejected'],'sample_limit_reached')

    def test_parent_cleans_only_its_exited_child_lock(self):
        with tempfile.TemporaryDirectory() as directory:
            panel=object.__new__(MonitorPanel);panel.root=Path(directory)
            panel.process=SimpleNamespace(pid=42,poll=lambda:0)
            lock=Path(directory)/'probe.lock';lock.write_text(json.dumps(dict(pid=41)))
            self.assertFalse(panel.cleanup_terminated_child_lock());self.assertTrue(lock.exists())
            lock.write_text(json.dumps(dict(pid=42)))
            self.assertTrue(panel.cleanup_terminated_child_lock());self.assertFalse(lock.exists())

    def test_break_candidates_stay_bound_to_current_frame_without_enabling_sl(self):
        class BreakDetector:
            def predict(self, image):
                return dict(source='break_template_unverified', candidates=[dict(
                    present=True, xyxy=[1, 1, 12, 8], target_ref=None,
                    target_binding_verified=False)], break_observed=None, sl_allowed=False)
        with tempfile.TemporaryDirectory() as directory:
            monitor = LiveMonitor(directory, Source(), Detector(), break_detector=BreakDetector())
            item = dict(frame_id=42, captured_ms=time.monotonic()*1000, capture_ms=1,
                        image=np.zeros((24,32,3),dtype=np.uint8))
            monitor.process(item)
            latest = json.loads((monitor.directory/'latest.json').read_text(encoding='utf-8'))
            self.assertEqual(latest['frame_id'], 42)
            self.assertTrue(latest['break_popup_candidates']['candidates'][0]['present'])
            self.assertFalse(latest['sl_allowed']);self.assertIsNone(latest['break_observed'])

    def test_cards_use_same_frame_and_expire_after_publication(self):
        class Cards:
            def predict(self,image):
                return dict(source='fast_cards_unverified',weights_sha256='fixture',detections=[],
                            reason='synthetic test',card_page_candidate=True,cards=[])
        with tempfile.TemporaryDirectory() as directory:
            monitor=LiveMonitor(directory,Source(),Cards(),max_age_ms=500)
            item=dict(frame_id=72,captured_ms=time.monotonic()*1000,capture_ms=0,
                      image=np.zeros((24,32,3),dtype=np.uint8))
            monitor.process(item)
            output=json.loads((monitor.directory/'latest.json').read_text(encoding='utf-8'))
            self.assertEqual(output['card_candidates']['frame_id'],72)
            self.assertTrue(output['card_candidates']['usable_for_preview'])
            self.assertFalse(output['executable']);self.assertFalse(output['sl_allowed'])
            now=time.monotonic()
            item.update(frame_id=73,captured_ms=now*1000)
            with patch('live_monitor.time.monotonic',side_effect=[now,now,now+.01,now+1,now+1,now+1]):
                monitor.process(item)
            output=json.loads((monitor.directory/'latest.json').read_text(encoding='utf-8'))
            self.assertEqual(output['card_candidates']['frame_id'],73)
            self.assertFalse(output['card_candidates']['usable_for_preview'])
            self.assertEqual(output['screen_candidate'],'unknown')


class RawCaptureTests(unittest.TestCase):
    def test_observed_android_header_and_rgb_order(self):
        rgba=bytes([255,0,0,255,0,0,255,255])
        for header in (struct.pack('<III',2,1,1),struct.pack('<IIII',2,1,1,1)):
            image=decode_adb_raw(header+rgba)
            self.assertEqual(image.tolist(),[[[255,0,0],[0,0,255]]])
        with self.assertRaises(ValueError):decode_adb_raw(struct.pack('<III',2,1,7)+rgba)
        with self.assertRaises(ValueError):decode_adb_raw(struct.pack('<III',2,1,1)+rgba+b'bad')


class Function:
    def __init__(self,func):self.func=func
    def __call__(self,*args):return self.func(*args)


class NativeCaptureTests(unittest.TestCase):
    def test_inspected_abi_orientation_copy_and_exactly_once_disconnect(self):
        with tempfile.TemporaryDirectory() as directory:
            sdk=Path(directory)/'nx_device/12.0/shell/sdk';sdk.mkdir(parents=True);(sdk/'external_renderer_ipc.dll').write_bytes(b'fake-not-loaded')
            calls=[]
            def capture(handle,display,size,width,height,pixels):
                width._obj.value=2;height._obj.value=2
                if pixels is not None:
                    for i,value in enumerate([255,0,0,255]*2+[0,0,255,255]*2):pixels[i]=value
                return 0
            lib=SimpleNamespace(nemu_connect=Function(lambda *a:1),nemu_disconnect=Function(lambda h:calls.append(h)),
                nemu_get_display_id=Function(lambda *a:2),nemu_capture_display=Function(capture))
            life=SimpleNamespace(connect=lambda:dict(index=0),state=lambda:dict(pids=['1'],foreground_package=PACKAGE))
            source=NativeMuMuCapture(directory,lifecycle=life,loader=lambda path:lib)
            source.connect();image=source.capture();self.assertEqual(image[0,0].tolist(),[0,0,255])
            source.pixels[8]=99;self.assertEqual(image[0,0].tolist(),[0,0,255])
            source.close();source.close();self.assertEqual(calls,[1]);self.assertEqual(source.disconnect_count,1)
            self.assertFalse(hasattr(source,'app'))
            with self.assertRaises(RuntimeError):source.capture()


if __name__=='__main__':unittest.main()
