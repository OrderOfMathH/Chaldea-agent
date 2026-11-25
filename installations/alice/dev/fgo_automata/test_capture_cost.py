"""Offline only: no host process scan, ADB, MuMu or new frame."""
import ast
import copy
import ctypes
import json
from pathlib import Path
import re
import shlex
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

from device_session import (DeviceSession, DeviceError, BINDING_SECTIONS,
    binding_script, parse_binding_bundle, bbc_processes, PACKAGE)
from test_device_session import FakeDevice, BOOT, ACTIVITY, DISPLAY


def bundle(nonce, values=None, rc=None):
    v=dict(boot_before=BOOT+'\n', boot_after=BOOT+'\n', activities=ACTIVITY,
        displays=DISPLAY, processes='PID NAME\n88 '+PACKAGE+'\n89 '+PACKAGE+':child\n')
    v.update(values or {})
    return ''.join('__AUTOMATA_%s_%s_BEGIN\n%s\n__AUTOMATA_%s_%s_END %s\n' %
        (nonce,k,v[k],nonce,k,(rc or {}).get(k,0)) for k,_ in BINDING_SECTIONS).encode()


class BundleDevice(FakeDevice):
    def __init__(self):
        super().__init__(); self.edit=None; self.on_bundle=None; self.ps='PID NAME\n88 '+PACKAGE
        self.bundle_calls=0

    def __call__(self,args,timeout=5):
        if 'exec-out' in args and 'sh' in args:
            self.calls.append([str(x) for x in args]); self.bundle_calls+=1
            script=args[-1]
            # Independently model AOSP exec-out's argument escaping boundary.
            self_remote='sh '+shlex.quote('-c')+' '+shlex.quote(script)
            assert shlex.split(self_remote)==['sh','-c',script]
            nonce=re.search('__AUTOMATA_([a-f0-9]{32})_', script)[1]
            if script != binding_script(nonce): raise AssertionError('script mutated')
            if self.on_bundle: self.on_bundle()
            raw=bundle(nonce,dict(boot_before=self.boot,boot_after=self.boot,
                activities=self.activity,displays=self.display,processes=self.ps))
            return self.edit(raw,nonce) if self.edit else raw
        return super().__call__(args,timeout)


class CaptureCostTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name); (self.root/'nx_main').mkdir()
        for name in ('adb.exe','MuMuManager.exe'): (self.root/'nx_main'/name).touch()
        self.fake=BundleDevice(); self.ms=1000; self.host='a'*64; self.index=0

    def now(self):
        self.ms+=1
        return dict(host_id=self.host,boot_id='b'*64,domain_id='c'*64,unit='ms',now_ms=self.ms,unix_ms=1793000000000+self.ms)

    def session(self, mode='bundled_v1'):
        self.index+=1
        s=DeviceSession(dict(install=str(self.root),instance=2,binding_query=mode),
            self.root/str(self.index),'offline',runner=self.fake,clock_source=self.now,
            conflicts=lambda:[],lease_root=self.root/'lease')
        self.addCleanup(s.disconnect); s.connect(); return s

    def scope(self,s,frames=1):
        issued=self.now()
        return dict(schema='automata-capture-probe-scope-1',authorization_id='d'*32,
            user_authorization_ref='OFFLINE fixture only; not a user grant',
            owner_id=s.owner_id,session_id=s.session_id,lease_id=s.lease.owner['lease_id'],
            instance=2,binding=copy.deepcopy(s.binding),read_only=True,game_actions=0,
            binding_query='bundled_v1',
            lifecycle_actions=0,issued=issued,expires=dict(issued,now_ms=issued['now_ms']+60000),
            max_frames=frames)

    def test_bundle_and_serial_binding_equal_four_vs_seven_commands(self):
        s=self.session('serial_v1'); initial=s.binding
        n=len(self.fake.calls); serial=s._guard(); self.assertEqual(len(self.fake.calls)-n,7)
        s.binding_query='bundled_v1'
        n=len(self.fake.calls); bundled=s._guard(); self.assertEqual(len(self.fake.calls)-n,4)
        self.assertEqual(initial,serial); self.assertEqual(serial,bundled)

    def test_all_binding_fields_and_child_process_retained(self):
        s=self.session(); self.fake.ps+='\n89 '+PACKAGE+':service'
        with self.assertRaisesRegex(DeviceError,'binding_changed'): s.capture()
        self.assertIsNone(s.last_frame)

    def test_post_capture_changes_fail_closed(self):
        for key,value in [('boot','00000000-0000-0000-0000-000000000000'),
            ('manager_boot','00000000-0000-0000-0000-000000000000'),('state',b'offline'),
            ('activity',ACTIVITY.replace(PACKAGE,'other.app')),('display',DISPLAY.replace('202','999')),
            ('ps','PID NAME\n99 '+PACKAGE)]:
            with self.subTest(key=key):
                self.fake=BundleDevice(); s=self.session()
                self.fake.on_capture=lambda k=key,v=value:setattr(self.fake,k,v)
                with self.assertRaises((DeviceError,RuntimeError)): s.capture()
                self.assertIsNone(s.last_frame); s.disconnect()

    def test_manager_instance_and_endpoint_changes_refused(self):
        for key,value in [('pid',77),('adb_port',16449),('created_timestamp',101)]:
            with self.subTest(key=key):
                self.fake=BundleDevice(); s=self.session(); original=s.runner; changed=[False]
                def runner(args,timeout=5):
                    raw=original(args,timeout)
                    if changed[0] and 'info' in args:
                        data=json.loads(raw); data['2'][key]=value
                        return json.dumps(data).encode()
                    return raw
                s.runner=runner; self.fake.on_capture=lambda:changed.__setitem__(0,True)
                with self.assertRaises((DeviceError,RuntimeError)): s.capture()
                self.assertIsNone(s.last_frame); s.disconnect()

    def test_timeout_does_not_fallback_or_retry(self):
        s=self.session(); before=self.fake.bundle_calls
        def fail(): raise subprocess.TimeoutExpired('offline',5)
        self.fake.on_bundle=fail
        with self.assertRaisesRegex(DeviceError,'device_command_timeout'): s.capture()
        self.assertEqual(self.fake.bundle_calls,before+1)
        self.assertEqual(s.last_capture_profile['spans'][-1]['name'],'durable_log')

    def test_stop_during_bundle_prevents_remaining_queries(self):
        s=self.session(); n=len(self.fake.calls); self.fake.on_bundle=s.stop
        with self.assertRaisesRegex(DeviceError,'stopped'): s.capture()
        self.assertLessEqual(len(self.fake.calls)-n,4); self.assertIsNone(s.last_frame)
        self.assertFalse(any('screencap' in x for x in self.fake.calls[n:]))

    def test_lost_lease_during_bundle_refused(self):
        s=self.session()
        self.fake.on_bundle=lambda:(self.root/'lease/probe.lock').write_text('{}')
        with self.assertRaisesRegex(DeviceError,'owner_lost'): s.capture()
        self.assertIsNone(s.last_frame)

    def test_bundle_invalid_ps_and_missing_section_no_fallback(self):
        for edit,code in [(lambda raw,n:raw.replace(b'PID NAME',b'permission denied'), 'process_query_parse_failed'),
            (lambda raw,n:raw[:-15],'binding_bundle_framing_failed')]:
            with self.subTest(code=code):
                self.fake=BundleDevice(); s=self.session(); self.fake.edit=edit
                with self.assertRaisesRegex(DeviceError,code): s.capture()
                s.disconnect()

    def test_successful_absence_has_bundle_receipt_not_manager_receipt(self):
        s=self.session(); self.fake.ps='PID NAME\n'; receipts=[]
        before=s.command_sequence
        s._observe_binding(process_receipt=lambda event,**kw:receipts.append((event,kw)))
        absent=receipts[-1]; self.assertEqual(absent[0],'process_absent')
        seq=int(absent[1]['command_receipt_ref'].rsplit('#',1)[1])
        events=[json.loads(x) for x in (s.directory/'events.jsonl').read_text(encoding='utf-8').splitlines()]
        req=next(x for x in events if x['event']=='command_requested' and x['sequence']==seq)
        self.assertIn('exec-out',req['argv']);self.assertIn('sh',req['argv'])

    def test_wrong_boot_cannot_issue_absence(self):
        s=self.session(); self.fake.ps='PID NAME\n'; self.fake.manager_boot='00000000-0000-0000-0000-000000000000'
        receipts=[]
        with self.assertRaisesRegex(DeviceError,'serial_boot_mismatch'):
            s._observe_binding(process_receipt=lambda event,**kw:receipts.append(event))
        self.assertNotIn('process_absent',receipts)

    def test_profile_hooks_include_real_boundaries_and_no_invented_encoding_time(self):
        s=self.session(); f=s.capture(); p=s.last_capture_profile
        names={x['name'] for x in p['spans']}
        self.assertTrue({'capture_pre_guard','capture_post_guard','host_process_conflict_check',
            'binding_observation','command_transport','command_stdout_hash','durable_log',
            'png_crc_framing','original_png_write','frame_sha256','frame_sidecar_write'} <= names)
        self.assertIsNone(p['png_encoding_ms']); self.assertIsNone(p['adb_transfer_only_ms'])
        self.assertEqual(p['source'],'synthetic_test_double')
        self.assertLess(f['capture_started']['now_ms'],f['capture_completed']['now_ms'])
        self.assertGreater(p['profile_receipt_completed']['now_ms'],f['published']['now_ms'])
        self.assertTrue(all(x['clock_valid'] for x in p['spans']))

    def test_host_domain_change_rejects_frame(self):
        s=self.session(); self.fake.on_capture=lambda:setattr(self,'host','f'*64)
        with self.assertRaisesRegex(DeviceError,'clock_domain_changed'): s.capture()
        self.assertIsNone(s.last_frame)

    def test_stop_during_final_profile_log_no_frame_returned(self):
        s=self.session(); original=s._log
        def log(event,**kw):
            original(event,**kw)
            if event=='capture_cost_profile': s.stop()
        s._log=log
        with self.assertRaisesRegex(DeviceError,'stopped'): s.capture()
        self.assertIsNone(s.last_frame)

    def test_probe_fresh_same_owner_scope_used_once(self):
        s=self.session('serial_v1'); scope=self.scope(s); r=s.capture_probe(scope)
        self.assertEqual(r['status'],'captured_readonly'); self.assertTrue(r['frames'][0]['fresh_at_readable'])
        self.assertEqual(s.binding_query,'serial_v1')
        self.assertEqual(r['frames'][0]['profile']['binding_query'],'bundled_v1')
        self.assertTrue(s.lease.held()); n=len(self.fake.calls)
        with self.assertRaisesRegex(DeviceError,'capture_scope_already_used'): s.capture_probe(scope)
        self.assertEqual(len(self.fake.calls),n)
        self.assertFalse(r['execution_accepted'])

    def test_probe_age_uses_start_stale_stops_after_one_and_drops_last_frame(self):
        s=self.session(); scope=self.scope(s,3)
        self.fake.on_capture=lambda:setattr(self,'ms',self.ms+1600)
        r=s.capture_probe(scope)
        self.assertEqual(r['stop_reason'],'frame_expired_at_consumer_readable')
        self.assertEqual(len(r['frames']),1); self.assertIsNone(s.last_frame)
        self.assertGreater(r['frames'][0]['capture_to_readable_ms'],1500)

    def test_invalid_scopes_issue_no_commands(self):
        s=self.session(); good=self.scope(s)
        cases=[None,dict(good,session_id='old'),dict(good,lease_id='old'),dict(good,binding={}),
            dict(good,read_only=False),dict(good,game_actions=1),dict(good,lifecycle_actions=1),
            dict(good,authorization_id='../bad'),dict(good,user_authorization_ref=''),
            dict(good,max_frames=4),dict(good,expires=dict(good['issued'],unit='s')),
            dict(good,binding_query='unguarded'),
            dict(good,expires=good['issued'])]
        n=len(self.fake.calls)
        for scope in cases:
            with self.subTest(scope=scope),self.assertRaises(DeviceError): s.capture_probe(scope)
        self.assertEqual(len(self.fake.calls),n)

    def test_probe_deadline_stops_before_command_and_no_retry(self):
        s=self.session(); scope=self.scope(s); scope['expires']['now_ms']=self.ms+100
        n=len(self.fake.calls); r=s.capture_probe(scope)
        self.assertEqual(r['stop_reason'],'capture_probe_deadline_insufficient')
        self.assertEqual(len(self.fake.calls),n)

    def test_probe_stop_no_subsequent_frame(self):
        s=self.session(); scope=self.scope(s,3); self.fake.on_capture=s.stop
        r=s.capture_probe(scope); self.assertEqual(r['stop_reason'],'stopped')
        self.assertEqual(sum('screencap' in a for a in self.fake.calls),1)

    def test_probe_durable_request_delay_cannot_dispatch_after_deadline(self):
        s=self.session(); scope=self.scope(s); original=s._log
        def log(event,**kw):
            original(event,**kw)
            if event=='command_requested': self.ms+=60000
        s._log=log; n=len(self.fake.calls)
        r=s.capture_probe(scope)
        self.assertEqual(r['status'],'blocked'); self.assertEqual(len(self.fake.calls),n)

    def test_probe_stop_during_completion_log_rejected(self):
        s=self.session(); scope=self.scope(s); original=s._log
        def log(event,**kw):
            original(event,**kw)
            if event=='capture_probe_completed': s.stop()
        s._log=log; r=s.capture_probe(scope)
        self.assertEqual(r['stop_reason'],'stopped'); self.assertEqual(r['status'],'blocked')
        self.assertIsNone(s.last_frame)

    def test_parallel_reads_join_all_three_and_journal_unique(self):
        s=self.session(); original=s.runner; barrier=threading.Barrier(3)
        def runner(args,timeout=5):
            if '--cmd' in args or 'get-state' in args or 'sh' in args:
                barrier.wait(timeout=2)
            return original(args,timeout)
        s.runner=runner; before=s.command_sequence
        s._guard();self.assertEqual(s.command_sequence-before,4)
        rows=[json.loads(x) for x in (s.directory/'events.jsonl').read_text(encoding='utf-8').splitlines()]
        ids=[x['sequence'] for x in rows if x['event']=='command_requested']
        self.assertEqual(len(ids),len(set(ids)))

    def test_initial_manager_boot_finishes_before_parallel_endpoint_reads(self):
        s=self.session();original=s.runner;s.binding=None;seen=[]
        def runner(args,timeout=5):
            if '--cmd' in args:seen.append('manager_boot')
            elif 'get-state' in args or 'sh' in args:
                self.assertIn('manager_boot',seen);seen.append('endpoint')
            return original(args,timeout)
        s.runner=runner;s._observe_binding()
        self.assertEqual(seen[0],'manager_boot');self.assertEqual(seen.count('manager_boot'),1)

    def test_parallel_manager_failure_cannot_publish_other_legs(self):
        s=self.session();original=s.runner
        def runner(args,timeout=5):
            if '--cmd' in args:raise subprocess.TimeoutExpired(args,timeout)
            return original(args,timeout)
        s.runner=runner;n=len(self.fake.calls)
        with self.assertRaisesRegex(DeviceError,'device_command_timeout'):s.capture()
        self.assertIsNone(s.last_frame)
        self.assertFalse(any('screencap' in x for x in self.fake.calls[n:]))

    def test_bound_info_joins_other_three_readonly_legs(self):
        s=self.session();original=s.runner;barrier=threading.Barrier(4)
        def runner(args,timeout=5):
            barrier.wait(timeout=2)
            return original(args,timeout)
        s.runner=runner;n=s.command_sequence
        s._guard();self.assertEqual(s.command_sequence-n,4)
        self.assertEqual([a[-1] for a in self.fake.calls if '--cmd' in a][-1],
            'exec-out cat /proc/sys/kernel/random/boot_id')

    def test_parallel_info_changed_endpoint_no_capture(self):
        s=self.session();original=s.runner
        def runner(args,timeout=5):
            raw=original(args,timeout)
            if 'info' in args:
                data=json.loads(raw);data['2']['adb_port']+=1
                return json.dumps(data).encode()
            return raw
        s.runner=runner;n=len(self.fake.calls)
        with self.assertRaisesRegex(DeviceError,'serial_instance_mismatch'):s.capture()
        self.assertIsNone(s.last_frame)
        self.assertFalse(any('screencap' in x for x in self.fake.calls[n:]))

    def test_parallel_info_timeout_no_capture(self):
        s=self.session();original=s.runner
        def runner(args,timeout=5):
            if 'info' in args:raise subprocess.TimeoutExpired(args,timeout)
            return original(args,timeout)
        s.runner=runner;n=len(self.fake.calls)
        with self.assertRaisesRegex(DeviceError,'device_command_timeout'):s.capture()
        self.assertIsNone(s.last_frame)
        self.assertFalse(any('screencap' in x for x in self.fake.calls[n:]))

    def test_legacy_r0_cannot_self_authorize_and_00_helper_unchanged(self):
        root=Path(__file__).resolve().parents[2]; sys.path.insert(0,str(root/'tools'))
        import run_alice_r0_04
        with self.assertRaisesRegex(DeviceError,'fresh_scope_and_existing_owner_required'):
            run_alice_r0_04.main(self.root/'should-not-exist',self.root)
        self.assertFalse((self.root/'should-not-exist').exists())
        def helper(path):
            tree=ast.parse(path.read_text(encoding='utf-8'))
            return ast.dump(next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='analyze_r0_frame'))
        self.assertEqual(helper(root/'tools/run_alice_r0_04.py'), helper(
            root/'dev/fgo_automata/evidence/capture_cost01_20261030/run_alice_r0_04.before.py.txt'))


class BundleParserTests(unittest.TestCase):
    def test_framing_exit_codes_and_boot_failure(self):
        n='a'*32; valid=bundle(n)
        self.assertIn('processes',parse_binding_bundle(valid,n))
        for raw in [b'noise'+valid,valid+b'noise',valid+valid,valid.replace(b'_END 0',b'_END 1',1),
            bundle(n,{'boot_after':'00000000-0000-0000-0000-000000000000'}),
            bundle(n,{'activities':'__AUTOMATA_'+n}), valid.replace(b'PID NAME',b'\xff')]:
            with self.subTest(raw=raw[:50]),self.assertRaises(DeviceError): parse_binding_bundle(raw,n)

    def test_script_is_fixed_commands_and_strict_nonce(self):
        script=binding_script('a'*32)
        self.assertEqual(script.count('cat /proc/sys/kernel/random/boot_id'),2)
        self.assertIn('rc=$?',script)
        for n in ['','a;input tap 1 1','a'*33]:
            with self.assertRaises(DeviceError): binding_script(n)


class FakeWindows:
    def __init__(self, names=(),first_error=None,next_error=18,invalid=False,close=True):
        self.names=list(names); self.first_error=first_error; self.next_error=next_error
        self.invalid=invalid; self.close=close; self.closed=0; self.index=0
    def CreateToolhelp32Snapshot(self,flags,pid):
        assert (flags,pid)==(2,0)
        return ctypes.c_void_p(-1).value if self.invalid else 123
    def fill(self,ptr):
        ptr._obj.szExeFile=self.names[self.index]; ptr._obj.th32ProcessID=100+self.index
        assert ptr._obj.dwSize==ctypes.sizeof(ptr._obj)
        return True
    def Process32FirstW(self,handle,ptr):
        if self.first_error is not None:
            ctypes.set_last_error(self.first_error); return False
        return self.fill(ptr)
    def Process32NextW(self,handle,ptr):
        self.index+=1
        if self.index<len(self.names): return self.fill(ptr)
        ctypes.set_last_error(self.next_error); return False
    def CloseHandle(self,handle): self.closed+=1; return self.close


class HostProcessTests(unittest.TestCase):
    def test_native_enumeration_case_insensitive_and_closed(self):
        api=FakeWindows(['other.exe','BBchannel.EXE','bbchannel.exe'])
        self.assertEqual(bbc_processes(api),[101,102]); self.assertEqual(api.closed,1)
    def test_errors_never_become_no_conflict(self):
        for api in [FakeWindows(invalid=True),FakeWindows(first_error=5),
            FakeWindows(['other.exe'],next_error=5),FakeWindows(['other.exe'],close=False)]:
            with self.subTest(api=api),self.assertRaises(DeviceError): bbc_processes(api)
    def test_empty_conflicts_only_after_complete_scan(self):
        self.assertEqual(bbc_processes(FakeWindows(['System','other.exe'])),[])


if __name__=='__main__': unittest.main()
