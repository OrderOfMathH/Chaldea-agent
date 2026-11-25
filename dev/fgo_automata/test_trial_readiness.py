import json
from pathlib import Path
import tempfile
import unittest

from trial_readiness import check_trial_ready


class TrialReadinessTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        (self.root/'status.json').write_text(json.dumps(dict(phase='ready_readonly')))
        (self.root/'latest.json').write_text(json.dumps(dict(frame_id=9, captured_ms=1000, expired=False)))
        (self.root/'capture-original.mkv').write_bytes(b'test-recording')
        (self.root/'capture-times.jsonl').write_text(json.dumps(dict(captured_ms=1020))+'\n')

    def tearDown(self):
        self.temp.cleanup()

    def test_fresh_recording_accepts(self):
        self.assertTrue(check_trial_ready(self.root, 1100)['ready'])

    def test_finished_recording_rejected_even_with_latest(self):
        (self.root/'result.json').write_text(json.dumps(dict(outcome='failed')))
        self.assertEqual(check_trial_ready(self.root, 1100)['reason'], 'observer_finished_or_stopped')

    def test_fresh_inference_cannot_hide_stopped_recording(self):
        (self.root/'capture-times.jsonl').write_text(json.dumps(dict(captured_ms=1))+'\n')
        self.assertEqual(check_trial_ready(self.root, 1100)['reason'], 'recording_not_fresh')

    def test_old_or_future_frame_rejected(self):
        self.assertFalse(check_trial_ready(self.root, 2000)['ready'])
        self.assertFalse(check_trial_ready(self.root, 990)['ready'])

    def test_no_sidecar_rejected(self):
        (self.root/'capture-times.jsonl').unlink()
        self.assertEqual(check_trial_ready(self.root, 1100)['reason'], 'recording_not_started')
