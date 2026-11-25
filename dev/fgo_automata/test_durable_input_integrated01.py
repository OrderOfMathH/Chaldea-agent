"""Review-only candidate tests. Injected runner; temporary Store/journal only."""
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import threading
import unittest
from types import SimpleNamespace
from unittest.mock import patch

APP=Path(__file__).resolve().parent
HERE=APP/'evidence/entry_continuation01_20261031/durable-input-integration'
ROOT=APP.parents[1]
sys.path.insert(0,str(ROOT/'dev/fgo_automata'))
sys.path.insert(0,str(ROOT/'dev/codex_bridge'))


def load(name):
    spec=importlib.util.spec_from_file_location(name,HERE/(name+'.py'))
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    return module


import device_session as C
assert Path(C.__file__).resolve()==APP/'device_session.py'
B=load('baseline_device_session')
PREFIX=['input_pre_guard_completed','input_intent','input_dispatch']
REAL_FSYNC=os.fsync


class Fixture:
    def __init__(self, root, module=C):
        self.module=module;self.root=root;root.mkdir()
        self.ms=1453;self.calls=[];self.durable=[];self.on_sync=None;self.on_run=None
        self.counter=0;self.closed=False
        with sqlite3.connect(root/'store.sqlite3') as db:
            db.execute('CREATE TABLE reserved(id INTEGER PRIMARY KEY)')
        s=module.DeviceSession.__new__(module.DeviceSession);self.s=s
        s.mutex=threading.RLock();s._command_journal_lock=threading.RLock()
        s.directory=root;s.session_id='offline-test';s.cancel=threading.Event()
        s.lease=SimpleNamespace(held=lambda:not self.closed)
        s.last_frame={};s.input_pending=False;s._capture_profile=None
        s.command_sequence=0;s.command_timeout=1;s._capture_probe_deadline=None
        s._next_dispatch_receipt=None;s.clock=self.clock;s.runner=self.runner
        s._guard=lambda:s._check()
        s.binding=dict(serial='offline:no-device',logical_display_id=2)
        s.adapter=SimpleNamespace(adb='OFFLINE_RUNNER_ONLY')
        s.runtime_holder=SimpleNamespace(_check=lambda:s._check(),_input_permit=None,
            validate_native_source=lambda f:None,
            bridge=SimpleNamespace(get_operation=lambda ident:dict(native_timing=dict(deadline_ms=1500))))
        self.frame=dict(frame_id='synthetic-1',source='synthetic_test_double',resolution=[100,100],
            owned_frame=dict(capture_started=dict(self.clock(),now_ms=0)))
        self.transport=module.OwnedAdbTransport(s,[100,100],synthetic=True)

    def clock(self):
        return dict(host_id='h',boot_id='b',domain_id='d',unit='ms',now_ms=self.ms)

    def events(self):
        p=self.root/'events.jsonl'
        return [json.loads(line) for line in p.read_text(encoding='utf-8').splitlines()] if p.exists() else []

    def fsync(self,fd):
        self.counter+=1
        if self.on_sync:self.on_sync(self.counter)
        REAL_FSYNC(fd)
        self.durable.append([e['event'] for e in self.events()])

    def reserve(self):
        with sqlite3.connect(self.root/'store.sqlite3') as db:
            db.execute('PRAGMA synchronous=FULL')
            db.execute('INSERT INTO reserved VALUES(1)')

    def runner(self,args,timeout):
        # Test command sink, never subprocess/ADB/SDK.
        assert self.durable and self.durable[-1][:3]==PREFIX
        assert 'command_requested' in self.durable[-1]
        with sqlite3.connect(self.root/'store.sqlite3') as db:
            assert db.execute('SELECT count(*) FROM reserved').fetchone()[0]==1
        self.calls.append(list(args))
        if self.on_run:self.on_run()
        return b''

    def call(self,callback=None):
        with patch.object(C.os,'fsync',self.fsync):
            return self.transport.touch_once([10,20],self.frame,callback or self.reserve)


class CandidateTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        self.f=Fixture(self.root/'candidate')

    def test_success_one_command_durable_prefix_and_store(self):
        f=self.f;r=f.call()
        self.assertEqual(len(f.calls),1);self.assertFalse(r['effect_confirmed'])
        self.assertEqual(f.durable[0],PREFIX)
        self.assertEqual(f.counter,4)  # input prefix, command intent/return, input return
        old=Fixture(self.root/'baseline',B);old.call()
        self.assertEqual(old.counter,6)
        self.assertEqual([e['event'] for e in f.events()],[e['event'] for e in old.events()])
        self.assertEqual([e['clock'] for e in f.events()],[e['clock'] for e in old.events()])

    def test_batch_fsync_failure_no_command_and_no_retry(self):
        f=self.f
        def fail(n):
            if n==1:raise OSError('injected-fsync-failure')
        f.on_sync=fail
        with self.assertRaisesRegex(OSError,'fsync'):f.call()
        self.assertTrue(f.s.input_pending);self.assertFalse(f.calls);self.assertEqual(f.durable,[])
        f.on_sync=None
        with self.assertRaisesRegex(C.DeviceError,'input_uncertain'):f.call()

    def test_callback_failure_flushes_existing_two_events(self):
        f=self.f
        def bad():f.reserve();raise ValueError('callback-failed')
        with self.assertRaisesRegex(ValueError,'callback-failed'):f.call(bad)
        self.assertEqual(f.durable,[PREFIX[:2]]);self.assertFalse(f.calls)

    def test_callback_failure_and_fsync_failure_fail_closed(self):
        f=self.f
        def bad():raise ValueError('callback-failed')
        def io(n):raise OSError('fsync-failed')
        f.on_sync=io
        with self.assertRaisesRegex(OSError,'fsync-failed'):f.call(bad)
        self.assertFalse(f.calls);self.assertTrue(f.s.input_pending)

    def test_stop_thread_does_not_wait_for_batch_lock(self):
        f=self.f;done=threading.Event()
        def callback():
            f.reserve()
            t=threading.Thread(target=lambda:(f.s.stop(),done.set()))
            t.start();self.assertTrue(done.wait(1));t.join(1)
        with self.assertRaisesRegex(C.DeviceError,'stopped'):f.call(callback)
        self.assertEqual(f.durable,[PREFIX[:2]]);self.assertFalse(f.calls)

    def test_batch_durability_consumes_ttl_no_command_requested(self):
        f=self.f;f.on_sync=lambda n:setattr(f,'ms',1515) if n==1 else None
        with self.assertRaisesRegex(C.DeviceError,'input_uncertain'):f.call()
        self.assertFalse(f.calls)
        self.assertNotIn('command_requested',[e['event'] for e in f.events()])
        self.assertEqual(f.events()[-1]['error'],'frame_expired_at_native_boundary')

    def test_command_requested_durability_expiry_blocks_runner(self):
        f=self.f;f.on_sync=lambda n:setattr(f,'ms',1515) if n==2 else None
        with self.assertRaisesRegex(C.DeviceError,'input_uncertain'):f.call()
        self.assertFalse(f.calls)
        self.assertIn('command_requested',[e['event'] for e in f.events()])
        self.assertEqual(f.events()[-2]['detail'],'frame_expired_at_native_boundary')
        old=Fixture(self.root/'baseline',B)
        old.on_sync=lambda n:setattr(old,'ms',1515) if n==4 else None
        old.call();self.assertEqual(len(old.calls),1)  # baseline reproduces late-input hole

    def test_dispatch_receipt_hook_expiry_blocks_runner(self):
        f=self.f;f.s._next_dispatch_receipt=lambda seq:setattr(f,'ms',1515)
        with self.assertRaisesRegex(C.DeviceError,'input_uncertain'):f.call()
        self.assertFalse(f.calls)

    def test_operation_deadline_after_command_log_blocks_runner(self):
        f=self.f;f.frame['operation_id']='synthetic-operation'
        f.s.runtime_holder.bridge.get_operation=lambda ident:dict(native_timing=dict(deadline_ms=1460))
        f.on_sync=lambda n:setattr(f,'ms',1470) if n==2 else None
        with self.assertRaisesRegex(C.DeviceError,'input_uncertain'):f.call()
        self.assertFalse(f.calls);self.assertEqual(f.events()[-2]['detail'],'intent_expired_at_native_boundary')

    def test_command_log_fsync_failure_never_calls_runner(self):
        f=self.f
        def fail(n):
            if n==2:raise OSError('command-log-fsync-failed')
        f.on_sync=fail
        with self.assertRaisesRegex(C.DeviceError,'input_uncertain'):f.call()
        self.assertFalse(f.calls)

    def test_nested_command_in_callback_rejected_before_intent(self):
        f=self.f
        def callback():f.s._command(['OFFLINE_FORBIDDEN_NESTED'])
        with self.assertRaisesRegex(C.DeviceError,'command_before_durable'):f.call(callback)
        self.assertFalse(f.calls);self.assertEqual(f.s.command_sequence,0)
        self.assertEqual(f.durable,[PREFIX[:2]])

    def test_permit_mismatch_flushes_no_command(self):
        f=self.f;f.transport.live=True
        f.s.runtime_holder._input_permit=dict(frame_id=f.frame['frame_id'],point=None)
        def callback():
            f.reserve();f.s.runtime_holder._input_permit=dict(frame_id='wrong',point=[10,20])
        with patch('execution_trial.check',return_value=None):
            with self.assertRaisesRegex(C.DeviceError,'permit_mismatch'):f.call(callback)
        self.assertFalse(f.calls);self.assertEqual(f.durable,[PREFIX[:2]])

    def test_native_timeout_one_attempt_no_retry(self):
        f=self.f
        def timeout():raise subprocess.TimeoutExpired('OFFLINE',1)
        f.on_run=timeout
        with self.assertRaisesRegex(C.DeviceError,'input_uncertain'):f.call()
        self.assertEqual(len(f.calls),1);self.assertTrue(f.s.input_pending)
        with self.assertRaisesRegex(C.DeviceError,'input_uncertain'):f.call()
        self.assertEqual(len(f.calls),1)

    def test_callback_reentrant_log_preserves_order(self):
        f=self.f
        def callback():f.reserve();f.s._log('offline_callback_note')
        # Runner assertion accepts the inserted note explicitly for this test.
        f.s.runner=lambda args,timeout:(f.calls.append(args) or b'')
        f.call(callback)
        self.assertEqual([e['event'] for e in f.events()][:4],PREFIX[:2]+['offline_callback_note',PREFIX[2]])
        self.assertEqual(len(f.calls),1)

    def test_stop_during_command_requested_fsync_blocks_runner(self):
        f=self.f;f.on_sync=lambda n:f.s.stop() if n==2 else None
        with self.assertRaisesRegex(C.DeviceError,'input_uncertain'):f.call()
        self.assertFalse(f.calls);self.assertEqual(f.events()[-2]['detail'],'stopped')

    def test_owner_loss_after_store_flushes_prefix_and_stops(self):
        f=self.f
        def callback():f.reserve();f.closed=True
        with self.assertRaisesRegex(C.DeviceError,'owner_lost'):f.call(callback)
        self.assertFalse(f.calls);self.assertEqual(f.durable,[PREFIX[:2]])

    def test_other_journal_thread_cannot_interleave_input_prefix(self):
        f=self.f;started=threading.Event();done=threading.Event();worker=[]
        def other():
            started.set();f.s._log('offline_other_thread');done.set()
        def callback():
            f.reserve();t=threading.Thread(target=other);worker.append(t);t.start()
            self.assertTrue(started.wait(1));self.assertFalse(done.wait(.02))
        f.call(callback)
        for t in worker:t.join(1)
        self.assertTrue(done.is_set());self.assertEqual([e['event'] for e in f.events()][:3],PREFIX)


if __name__=='__main__':
    label=sys.argv[1] if len(sys.argv)>1 else '02'
    assert label.isdigit()
    output=HERE/('tests-'+label+'.txt')
    with output.open('x',encoding='utf-8') as f:
        result=unittest.TextTestRunner(stream=f,verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(CandidateTests))
    report=dict(tests=result.testsRun,failures=len(result.failures),errors=len(result.errors),passed=result.wasSuccessful(),
                evidence='actual APP source plus injected clock/runner and temporary SQLite',device_calls=0,
                live_store_writes=0,production_source_integrated=True,
                actual_sha256=hashlib.sha256((ROOT/'dev/fgo_automata/device_session.py').read_bytes()).hexdigest())
    with (HERE/('tests-result-'+label+'.json')).open('x',encoding='utf-8') as f:json.dump(report,f,indent=2)
    print(json.dumps(report));sys.exit(0 if result.wasSuccessful() else 1)
