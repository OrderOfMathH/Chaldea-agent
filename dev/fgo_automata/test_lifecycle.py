import json
from pathlib import Path
import tempfile
import threading
import unittest
from mumu_lifecycle import MuMuLifecycle, LifecycleSession, PACKAGE


class Fake:
    def __init__(self):
        self.running = True; self.actions = []; self.fail = False; self.cancel = None
    def connect(self): return {'instance': 0}
    def state(self): return dict(pids=['123'] if self.running else [], foreground_package=PACKAGE if self.running else 'launcher')
    def capture(self): return b'fake-png-test-only', [2560, 1440]
    def app(self, action, before_dispatch=None):
        if before_dispatch: before_dispatch()
        self.actions.append(action)
        if self.fail: raise RuntimeError('uncertain dispatch')
        self.running = action == 'launch'
        if self.cancel: self.cancel.set()
        return ''


class LifecycleTests(unittest.TestCase):
    def test_close_only_timing_is_separate_from_launch_and_recovery(self):
        with tempfile.TemporaryDirectory() as d:
            fake=Fake();session=LifecycleSession(d,fake,'close');result=session.run()
            self.assertEqual(fake.actions,['close'])
            self.assertEqual(result['outcome'],'app_closed_battle_unverified')
            timing=result['close_timing']
            self.assertLessEqual(timing['requested_ms'],timing['dispatch_ms'])
            self.assertLessEqual(timing['dispatch_ms'],timing['command_return_ms'])
            self.assertLessEqual(timing['command_return_ms'],timing['first_absent_observed_ms'])
            self.assertIsNone(timing['exact_process_exit_ms'])
            self.assertFalse(result['battle_restored'])

    def test_restart_and_no_battle_success_claim(self):
        with tempfile.TemporaryDirectory() as d:
            fake = Fake(); s = LifecycleSession(d, fake, 'restart'); r = s.run()
            self.assertEqual(fake.actions, ['close', 'launch'])
            self.assertEqual(r['outcome'], 'app_ready_battle_unverified')
            self.assertFalse(r['battle_restored']); self.assertEqual(r['sl_skill_count'], 0)
            self.assertFalse((Path(d)/'probe.lock').exists())
            events = [json.loads(x) for x in (s.directory/'events.jsonl').read_text().splitlines()]
            self.assertEqual([e['action'] for e in events if e['event']=='intent'], ['close','launch'])
    def test_open_foreground_does_not_restart(self):
        with tempfile.TemporaryDirectory() as d:
            fake = Fake(); LifecycleSession(d, fake, 'open').run()
            self.assertEqual(fake.actions, [])
    def test_uncertain_close_never_retried(self):
        with tempfile.TemporaryDirectory() as d:
            fake = Fake(); fake.fail = True
            r = LifecycleSession(d, fake, 'restart').run()
            self.assertEqual(fake.actions, ['close']); self.assertEqual(r['outcome'], 'failed')
    def test_stop_after_close_does_not_launch(self):
        with tempfile.TemporaryDirectory() as d:
            fake = Fake(); cancel = threading.Event(); fake.cancel = cancel
            r = LifecycleSession(d, fake, 'restart', cancel).run()
            self.assertEqual(fake.actions, ['close']); self.assertEqual(r['outcome'], 'failed')
    def test_existing_lock_not_removed(self):
        with tempfile.TemporaryDirectory() as d:
            lock = Path(d)/'probe.lock'; lock.write_text('other')
            fake = Fake(); LifecycleSession(d, fake, 'restart').run()
            self.assertEqual(fake.actions, []); self.assertEqual(lock.read_text(), 'other')
    def test_wrong_package_is_not_installation(self):
        def run(args):
            text = ' '.join(map(str,args))
            if 'info' in args:
                return json.dumps({'0':dict(index='0',is_android_started=True,adb_host_ip='127.0.0.1',adb_port=1,pid=2)}).encode()
            if 'get-state' in args: return b'device'
            if 'get-current-user' in args: return b'0'
            if 'packages' in args: return ('package:'+PACKAGE+'.en').encode()
            return b''
        with self.assertRaisesRegex(RuntimeError, 'not installed'):
            MuMuLifecycle('unused', runner=run).connect()
    def test_instance_change_rejected(self):
        counter = [0]
        def run(args):
            counter[0] += 1
            return json.dumps({'0':dict(index='0',is_android_started=True,adb_host_ip='127.0.0.1',adb_port=1,pid=counter[0])}).encode()
        a = MuMuLifecycle('unused', runner=run); a.info()
        with self.assertRaisesRegex(RuntimeError, 'changed'): a.info()

    def test_uptime_changes_do_not_change_instance(self):
        count=[0]
        def run(args):
            count[0]+=1
            return json.dumps({'0':dict(index='0',is_android_started=True,adb_host_ip='127.0.0.1',adb_port=1,pid=2,created_timestamp=100,launch_time=count[0])}).encode()
        a=MuMuLifecycle('unused',runner=run);a.info();a.info()

    def test_manager_json_error_and_success(self):
        replies=[b'{"errcode":1,"errmsg":"failed"}', b'{"errcode":0,"errmsg":""}']
        def run(args):
            if 'info' in args:
                return json.dumps({'0':dict(index='0',is_android_started=True,adb_host_ip='127.0.0.1',adb_port=1,pid=2)}).encode()
            return replies.pop(0)
        a=MuMuLifecycle('unused',runner=run)
        with self.assertRaisesRegex(RuntimeError,'rejected'): a.app('launch')
        self.assertEqual(a.app('launch')['errcode'],0)
