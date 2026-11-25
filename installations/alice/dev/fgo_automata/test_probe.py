import json
from pathlib import Path
import tempfile
import threading
import time
import unittest

from probe_core import ProbeSession


class FakeAdapter:
    def __init__(self, fail=None):
        self.fail = fail
        self.closed = False
        self.captures = 0

    def connect(self):
        if self.fail == 'connect':
            raise RuntimeError('injected connection failure')

    def capture(self):
        self.captures += 1
        if self.fail == 'capture':
            raise RuntimeError('injected capture failure')
        return b'frame'

    def close(self):
        self.closed = True
        if self.fail == 'close':
            raise RuntimeError('injected cleanup failure')

    def metadata(self):
        return {'closed': self.closed}


class SessionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def session(self, adapter, **kwargs):
        return ProbeSession(self.tmp.name, lambda: adapter, lambda frame: {'state': 'unknown'},
                            lambda frame: (frame, {}), **kwargs)

    def test_bounded_success_and_reconnect(self):
        for _ in range(2):
            a = FakeAdapter()
            s = self.session(a, frames=2, interval=0.05)
            self.assertEqual(s.run()['outcome'], 'completed')
            self.assertEqual(a.captures, 2)
            self.assertTrue(a.closed)
            self.assertFalse((Path(self.tmp.name) / 'probe.lock').exists())

    def test_failures_always_close_and_record(self):
        for failure in ['connect', 'capture', 'close']:
            a = FakeAdapter(failure)
            s = self.session(a, frames=1)
            self.assertEqual(s.run()['outcome'], 'cleanup_failed' if failure == 'close' else 'failed')
            self.assertTrue(a.closed)
            self.assertTrue((s.directory / 'result.json').exists())

    def test_stop_during_capture_drops_frame_and_prevents_next(self):
        entered, release = threading.Event(), threading.Event()
        a = FakeAdapter()
        def capture():
            a.captures += 1
            entered.set()
            release.wait(2)
            return b'frame'
        a.capture = capture
        s = self.session(a, frames=3)
        t = threading.Thread(target=s.run)
        t.start()
        self.assertTrue(entered.wait(1))
        s.request_stop()
        release.set()
        t.join(2)
        self.assertFalse(t.is_alive())
        self.assertEqual(s.result['outcome'], 'stop_requested')
        self.assertEqual(s.result['frames_saved'], 0)
        self.assertEqual(a.captures, 1)
        self.assertTrue(a.closed)

    def test_stop_file_prevents_connection(self):
        a = FakeAdapter()
        s = self.session(a)
        s.stop_file.touch()
        self.assertEqual(s.run()['outcome'], 'stop_requested')
        self.assertEqual(a.captures, 0)

    def test_existing_lock_is_not_deleted(self):
        lock = Path(self.tmp.name) / 'probe.lock'
        lock.write_text('other session')
        s = self.session(FakeAdapter())
        self.assertEqual(s.run()['outcome'], 'failed')
        self.assertEqual(lock.read_text(), 'other session')

    def test_classifier_failure_preserves_captured_evidence(self):
        a = FakeAdapter()
        s = self.session(a, frames=1)
        def fail(frame):
            raise RuntimeError('injected recognition failure')
        s.classifier = fail
        self.assertEqual(s.run()['outcome'], 'failed')
        self.assertEqual(s.result['frames_saved'], 1)
        self.assertTrue((s.directory / 'frame-000.png').exists())
        self.assertTrue(a.closed)

    def test_timeout_stops_without_additional_capture(self):
        a = FakeAdapter()
        s = self.session(a, frames=3, interval=1, deadline=0.03)
        self.assertEqual(s.run()['outcome'], 'deadline')
        self.assertLessEqual(a.captures, 1)
        self.assertTrue(a.closed)


if __name__ == '__main__':
    unittest.main(verbosity=2)
