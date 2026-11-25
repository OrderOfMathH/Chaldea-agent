import importlib.util
import json
from pathlib import Path
import tempfile
import time
import unittest

import numpy as np

spec=importlib.util.spec_from_file_location('qab_trial',Path(__file__).resolve().parents[2]/'tools/qab_latency_monitor.py')
trial=importlib.util.module_from_spec(spec)
spec.loader.exec_module(trial)


class Detector:
    def predict(self,image):
        return dict(source='synthetic_test',weights_sha256='test',detections=[])


class QabTrialTests(unittest.TestCase):
    def test_permanent_bottom_critical_is_excluded(self):
        boxes=[dict(label='critical_damage_popup',xyxy=[200,650,400,680]),
               dict(label='critical_damage_popup',xyxy=[200,220,400,260])]
        self.assertEqual(trial.damage_popups(boxes),[boxes[1]])

    def test_no_popup_stays_unknown_and_unrecorded_blocks_commit(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)
            (root/'status.json').write_text(json.dumps(dict(phase='ready_readonly')))
            monitor=trial.FastCriticalMonitor(root,None,Detector(),directory=root)
            monitor.process(dict(frame_id=2,image=np.zeros((720,1280,3),dtype=np.uint8),
                                 captured_ms=time.monotonic()*1000,capture_ms=1))
            latest=json.loads((root/'latest.json').read_text(encoding='utf-8'))
            self.assertEqual(latest['actual_critical'],[None,None,None])
            self.assertFalse(latest['sl_allowed'])
            self.assertFalse(json.loads((root/'commit-readiness.json').read_text(encoding='utf-8'))['ready'])

    def test_stopped_observer_does_not_run_prediction(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);(root/'STOP').touch()
            monitor=trial.FastCriticalMonitor(root,None,Detector(),directory=root)
            monitor.process({})
            self.assertEqual(monitor.processed,0)
