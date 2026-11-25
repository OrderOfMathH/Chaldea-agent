"""Original command/session, in-memory child processes only. No device calls."""
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile
import threading
from types import SimpleNamespace
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

import mumu_lifecycle as transport
from device_session import DeviceSession, DeviceError


class Child:
    def __init__(self, args, *, stdout, stderr, **kwargs):
        self.args=args; self.label=args[-1]; self.returncode=None
        self.pid={'left':101,'right':202}.get(self.label,303)
        self.out,self.err=stdout,stderr
        self.ready=threading.Event(); self.done=threading.Event()
        self.code=0; self.killed=False; self.waits=[]

    def write(self):
        self.out.write(self.label.encode()); self.out.flush()
        self.err.write(b'notice'); self.err.flush(); self.ready.set()

    def poll(self):
        if not self.ready.is_set(): self.write()
        if self.done.is_set(): self.returncode=self.code
        return self.returncode

    def wait(self, timeout=None):
        self.waits.append(timeout)
        if not self.done.wait(min(timeout or 0,.01)):
            raise subprocess.TimeoutExpired(self.args,timeout)
        self.returncode=self.code
        return self.returncode

    def kill(self):
        self.killed=True; self.code=-9; self.done.set()


class PipeChild:
    def __init__(self,args,**kwargs):
        self.args=args;self.pid=404;self.returncode=None;self.killed=False
        self.calls=[];self.timeout='timeout' in args;self.exit_before_timeout='exited' in args

    def __enter__(self):return self
    def __exit__(self,*a):return False
    def poll(self):
        if self.exit_before_timeout:self.returncode=0
        return self.returncode
    def kill(self):self.killed=True;self.returncode=-9
    def wait(self,*a,**k):return self.returncode
    def communicate(self,timeout=None):
        self.calls.append(timeout)
        if self.timeout and not self.killed:
            raise subprocess.TimeoutExpired(self.args,timeout,output=b'partial',stderr=b'error')
        self.returncode=-9 if self.killed else (7 if 'nonzero' in self.args else 0)
        return b'\x00binary\xff',b''


class TransportDiagnosticsTests(unittest.TestCase):
    def setUp(self):
        # Keep all failed fixture logs for review; runner confines this temp root.
        self.root=Path(tempfile.mkdtemp(prefix='t-'))
        (self.root/'nx_main').mkdir()
        for name in ('adb.exe','MuMuManager.exe'): (self.root/'nx_main'/name).touch()
        self.children={}; self.lock=threading.Lock(); self.ms=1000; self.index=0
        self.addCleanup(patch.stopall)
        patch.object(transport,'MANAGER_WAIT_DIAGNOSTICS',True).start()
        patch.object(transport.subprocess,'Popen',self.spawn).start()
        patch.object(transport,'MANAGER_WAIT_RECEIPTS',[]).start()

    def spawn(self,args,**kwargs):
        child=Child(args,**kwargs)
        self.children[args[-1]]=child
        return child

    def clock(self):
        with self.lock: self.ms+=1; ms=self.ms
        return dict(host_id='a'*64,boot_id='b'*64,domain_id='c'*64,
            unit='ms',now_ms=ms,unix_ms=1793000000000+ms)

    def session(self):
        self.index+=1
        s=DeviceSession(dict(install=str(self.root),instance=2),self.root/str(self.index),
            'isolated',clock_source=self.clock,conflicts=lambda:[],lease_root=self.root/'lease')
        s.acquire(); self.addCleanup(s.disconnect)
        return s

    def rows(self,s):
        return [json.loads(x) for x in (s.directory/'events.jsonl').read_text(encoding='utf8').splitlines()]

    def wait_created(self,label):
        # Event wait bounded only in the test; never a production retry.
        for _ in range(1000):
            child=self.children.get(label)
            if child and child.ready.wait(.001): return child
            threading.Event().wait(.001)
        self.fail('fixture child not created: '+label)

    def test_success_receipts_belong_to_sequence_in_both_finish_orders(self):
        for order in (('right','left'),('left','right')):
            with self.subTest(order=order):
                self.children={}; s=self.session()
                with ThreadPoolExecutor(max_workers=2) as pool:
                    jobs={name:pool.submit(s._command,['MuMuManager.exe',name]) for name in ('left','right')}
                    children={name:self.wait_created(name) for name in jobs}
                    for name in order:
                        children[name].done.set()
                        self.assertEqual(jobs[name].result(2),name.encode())
                rows=self.rows(s); req={r['sequence']:r['argv'][-1] for r in rows if r['event']=='command_requested'}
                returned=[r for r in rows if r['event']=='command_returned']
                s.disconnect()
                self.assertEqual([req[r['sequence']] for r in returned],list(order))
                for row in returned:
                    receipt=row.get('host_wait_diagnostic')
                    self.assertIsNotNone(receipt,'success timing missing from sequence journal')
                    name=req[row['sequence']]
                    self.assertEqual(receipt['pid'],children[name].pid)
                    self.assertEqual(row['sha256'],hashlib.sha256(name.encode()).hexdigest())
                    self.assertLessEqual(receipt['process_create_started_ms'],receipt['process_create_completed_ms'])
                    self.assertLessEqual(receipt['stdout_first_observed_ms'],receipt['wrapper_exit_observed_ms'])
                    self.assertLessEqual(receipt['wrapper_exit_observed_ms'],receipt['command_returned_ms'])
                    self.assertIsNone(receipt['command_failed_ms'])
                # No additional durable command log/fsync point for diagnostics.
                self.assertEqual(len(rows),4)

    def test_nonzero_error_keeps_its_command_diagnostic(self):
        s=self.session()
        with ThreadPoolExecutor(max_workers=1) as pool:
            job=pool.submit(s._command,['MuMuManager.exe','left'])
            child=self.wait_created('left'); child.code=7; child.done.set()
            with self.assertRaisesRegex(RuntimeError,'Command failed'): job.result(2)
        row=next(r for r in self.rows(s) if r['event']=='command_error')
        receipt=row.get('host_wait_diagnostic')
        self.assertIsNotNone(receipt,'nonzero timing missing from sequence journal')
        self.assertEqual(receipt['exit_code'],7)
        self.assertIsNone(receipt['command_returned_ms'])
        self.assertIsNotNone(receipt['command_failed_ms'])

    def test_output_before_exit_never_returns_success(self):
        s=self.session()
        with ThreadPoolExecutor(max_workers=1) as pool:
            job=pool.submit(s._command,['MuMuManager.exe','left'])
            child=self.wait_created('left')
            self.assertFalse(job.done())
            self.assertFalse(any(r['event']=='command_returned' for r in self.rows(s)))
            child.done.set();self.assertEqual(job.result(2),b'left')

    def test_timeout_preserves_partial_and_never_retries(self):
        s=self.session();s.command_timeout=1
        with self.assertRaisesRegex(DeviceError,'device_command_timeout'):
            s._command(['MuMuManager.exe','left'])
        self.assertEqual(s.command_sequence,1);self.assertTrue(self.children['left'].killed)
        row=next(r for r in self.rows(s) if r['event']=='command_timeout')
        receipt=row['host_wait_diagnostic']
        self.assertEqual(Path(row['partial_output']['stdout']['path']).read_bytes(),b'left')
        self.assertIsNotNone(receipt['stdout_first_observed_ms'])
        self.assertIsNone(receipt['wrapper_exit_observed_ms'])
        self.assertIsNone(receipt['command_returned_ms'])
        self.assertIsNone(receipt['exit_code_before_timeout'])
        self.assertEqual(receipt['exit_code_after_termination'],-9)

    def test_stop_and_lost_lease_reject_inflight_result_without_retry(self):
        for reason in ('stopped','owner_lost'):
            with self.subTest(reason=reason):
                self.children={};s=self.session()
                with ThreadPoolExecutor(max_workers=1) as pool:
                    job=pool.submit(s._command,['MuMuManager.exe','left'])
                    child=self.wait_created('left')
                    if reason=='stopped':s.cancel.set()
                    else:s.lease.__exit__(None,None,None)
                    child.done.set()
                    with self.assertRaisesRegex(DeviceError,reason):job.result(2)
                with self.assertRaisesRegex(DeviceError,reason):s._command(['MuMuManager.exe','right'])
                self.assertEqual(s.command_sequence,1)
                self.assertEqual(len(self.children),1)
                self.assertEqual(next(r for r in self.rows(s) if r['event']=='command_returned')['host_wait_diagnostic']['pid'],101)
                s.disconnect()

    def test_creation_failure_unknown_stamps_and_no_retry(self):
        s=self.session()
        with patch.object(transport.subprocess,'Popen',side_effect=OSError('fixture create failed')) as popen:
            with self.assertRaisesRegex(OSError,'fixture create failed'):s._command(['MuMuManager.exe','left'])
        self.assertEqual(popen.call_count,1)
        receipt=next(r for r in self.rows(s) if r['event']=='command_error')['host_wait_diagnostic']
        self.assertIsNotNone(receipt['process_create_started_ms'])
        for name in ('process_create_completed_ms','stdout_first_observed_ms','wrapper_exit_observed_ms','command_returned_ms'):
            self.assertIsNone(receipt[name])

    def test_pipe_retains_communicate_binary_exit_and_timeout_contract(self):
        for kind in ('success','nonzero','timeout','timeout-exited'):
            with self.subTest(kind=kind):
                s=self.session();args=['adb.exe']+kind.split('-')
                child=PipeChild(args)
                with patch.object(transport.subprocess,'Popen',return_value=child):
                    if 'timeout' in kind:
                        with self.assertRaisesRegex(DeviceError,'device_command_timeout'):s._command(args)
                    elif kind=='nonzero':
                        with self.assertRaisesRegex(RuntimeError,'Command failed'):s._command(args)
                    else:self.assertEqual(s._command(args),b'\x00binary\xff')
                row=self.rows(s)[-1];receipt=row['host_wait_diagnostic']
                self.assertEqual(receipt['pid'],404)
                self.assertEqual(receipt['stdout_timing_kind'],'communicate_return_only_no_growth_poll')
                self.assertIn('not_windows_clock',receipt['time_basis'])
                if kind=='success':self.assertIsNone(receipt['stderr_first_observed_ms'])
                if 'timeout' in kind:
                    self.assertTrue(child.killed)
                    self.assertIsNone(receipt['command_returned_ms'])
                    self.assertEqual(receipt['exit_code_before_timeout'],0 if 'exited' in kind else None)
                self.assertEqual(s.command_sequence,1);s.disconnect()

    def test_pipe_create_failure_is_logged(self):
        s=self.session()
        with patch.object(transport.subprocess,'Popen',side_effect=OSError('pipe create failed')):
            with self.assertRaisesRegex(OSError,'pipe create failed'):s._command(['adb.exe','left'])
        receipt=self.rows(s)[-1]['host_wait_diagnostic']
        self.assertIsNone(receipt['process_create_completed_ms'])
        self.assertIsNotNone(receipt['command_failed_ms'])

    def test_global_last_receipt_cannot_replace_this_command(self):
        s=self.session();original=transport.file_command
        def poison(*a,**k):
            result=original(*a,**k)
            transport.MANAGER_WAIT_RECEIPTS.append(dict(pid=99999,exit_code=0))
            return result
        with patch.object(transport,'file_command',poison),ThreadPoolExecutor(max_workers=1) as pool:
            job=pool.submit(s._command,['MuMuManager.exe','left'])
            self.wait_created('left').done.set();self.assertEqual(job.result(2),b'left')
        self.assertEqual(self.rows(s)[-1]['host_wait_diagnostic']['pid'],101)
        self.assertEqual(transport.MANAGER_WAIT_RECEIPTS[-1]['pid'],99999)

    def test_controlled_timing_has_no_fixed_sleep_after_wrapper_exit(self):
        # Same input schedules both before/after; NOT a hardware benchmark.
        now=[10.0];s=self.session()
        def spawn(args,**kw):
            now[0]+=.012
            child=Child(args,**kw)
            child.write()
            child.done.set()
            self.children[args[-1]]=child
            return child
        with patch.object(transport,'time',SimpleNamespace(monotonic=lambda:now[0])),\
                patch.object(transport.subprocess,'Popen',spawn):
            self.assertEqual(s._command(['MuMuManager.exe','left']),b'left')
        receipt=self.rows(s)[-1]['host_wait_diagnostic']
        self.assertAlmostEqual(receipt['process_create_completed_ms'],12)
        self.assertAlmostEqual(receipt['wrapper_exit_observed_ms'],12)
        self.assertAlmostEqual(receipt['command_returned_ms'],12)
        self.assertEqual(self.children['left'].waits,[])

    def test_manager_diagnostics_disabled_keeps_explicit_final_observation(self):
        s=self.session()
        def spawn(args,**kw):
            child=Child(args,**kw);child.write();child.done.set();return child
        with patch.object(transport,'MANAGER_WAIT_DIAGNOSTICS',False),\
                patch.object(transport.subprocess,'Popen',spawn):
            self.assertEqual(s._command(['MuMuManager.exe','left']),b'left')
        receipt=self.rows(s)[-1]['host_wait_diagnostic']
        self.assertEqual(receipt['stdout_timing_kind'],'final_file_read_only_diagnostic_poll_disabled')
        self.assertEqual(receipt['exit_code'],0)

    def test_controlled_before_after_path_comparison(self):
        # Saved pre-fix product, not a second installed backend. Only this test
        # loads it, after the runner's process/network/file isolation boundary.
        baseline=Path(__file__).parent/'evidence/transport01/pre2/mumu_lifecycle.py'
        old=SimpleNamespace(__name__='offline_before_transport',__file__=str(baseline))
        exec(compile(baseline.read_text(encoding='utf8'),str(baseline),'exec'),old.__dict__)
        comparisons=[]
        for end_ms in (12,2250):
            row={'input_exit_at_ms':end_ms,'clock_kind':'controlled_python_monotonic_not_live','paths':{}}
            for name,module in (('before',old),('after',transport)):
                now=[0.0];children=[]
                def spawn(args,**kw):
                    now[0]=.012;child=Child(args,**kw);children.append(child)
                    def poll():
                        if now[0]>=min(.3,end_ms/1000) and not child.ready.is_set():child.write()
                        if now[0]>=end_ms/1000:child.returncode=0
                        return child.returncode
                    def wait(timeout=None):
                        child.waits.append(timeout)
                        now[0]=min(end_ms/1000,round(now[0]+timeout,9))
                        code=poll()
                        if code is None:raise subprocess.TimeoutExpired(args,timeout)
                        return code
                    child.poll=poll;child.wait=wait
                    return child
                with patch.object(module,'time',SimpleNamespace(monotonic=lambda:now[0])),\
                        patch.object(module.subprocess,'Popen',spawn):
                    self.assertEqual(module.command(['MuMuManager.exe','left'],timeout=5),b'left')
                row['paths'][name]=dict(return_ms=now[0]*1000,processes=len(children),wait_calls=len(children[0].waits))
            self.assertEqual(row['paths']['before'],row['paths']['after'])
            comparisons.append(row)
        (self.root/'path-comparison.json').write_text(json.dumps(comparisons,indent=2),encoding='utf8')


if __name__=='__main__': unittest.main()
