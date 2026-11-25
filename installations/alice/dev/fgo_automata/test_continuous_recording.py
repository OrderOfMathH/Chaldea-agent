"""Lossless evidence and queue-drop coverage; no game operations."""
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

import numpy as np

from continuous_recording import ContinuousRecorder
from live_monitor import LiveMonitor
from test_live_monitor import Source, Detector


class RecordingIntegrationTests(unittest.TestCase):
    def test_before_inference_all_frames_and_cleanup(self):
        class Recorder:
            def __init__(self):self.ids=[];self.closed=False
            def write(self,item):self.ids.append(item['frame_id'])
            def close(self):self.closed=True
            def metadata(self):return dict(frames=len(self.ids),closed=self.closed)
        with tempfile.TemporaryDirectory() as folder:
            recorder=Recorder();monitor=LiveMonitor(folder,Source(),Detector(),duration=.25,fps=30,recorder=recorder)
            result=monitor.run()
            self.assertEqual(recorder.ids,list(range(1,result['captured']+1)))
            self.assertTrue(recorder.closed)
    def test_recorder_failure_stops_capture_and_closes_source(self):
        class Recorder:
            def write(self,item):raise RuntimeError('storage capped')
            def close(self):pass
            def metadata(self):return {}
        with tempfile.TemporaryDirectory() as folder:
            source=Source();result=LiveMonitor(folder,source,Detector(),duration=.25,recorder=Recorder()).run()
            self.assertEqual(result['outcome'],'failed');self.assertIn('storage capped',result['error'])
            self.assertTrue(source.closed)


@unittest.skipUnless(importlib.util.find_spec('cv2') and importlib.util.find_spec('av'),'Requires isolated vision runtime')
class LosslessTests(unittest.TestCase):
    def test_decoded_pixels_timestamps_and_cap(self):
        import cv2
        with tempfile.TemporaryDirectory() as folder:
            r=ContinuousRecorder(folder,max_frames=2)
            random=np.random.default_rng(19)
            expected=[random.integers(0,256,(24,32,3),dtype=np.uint8) for _ in range(2)]
            for i,image in enumerate(expected):
                r.write(dict(image=image,frame_id=i+1,captured_ms=1000+i*187,capture_ms=15))
            with self.assertRaises(RuntimeError):
                r.write(dict(image=expected[0],frame_id=3,captured_ms=2000,capture_ms=15))
            r.close();c=cv2.VideoCapture(str(r.path))
            try:
                for rgb in expected:
                    ok,bgr=c.read();self.assertTrue(ok)
                    self.assertTrue(np.array_equal(cv2.cvtColor(bgr,cv2.COLOR_BGR2RGB),rgb))
                self.assertFalse(c.read()[0])
            finally:c.release()
            records=[json.loads(line) for line in (Path(folder)/'capture-times.jsonl').read_text().splitlines()]
            self.assertEqual(records[1]['source_gap_ms'],187)
            self.assertEqual(r.metadata()['max_capture_gap_ms'],187)


if __name__=='__main__':unittest.main()
