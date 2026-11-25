import copy
import io
import json
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import unittest
import zlib

from device_session import DeviceSession, DeviceError, OwnedAdbTransport, capabilities, physical_displays, app_display, png_size, PACKAGE

BOOT = '79882ae6-eae2-475a-856f-2e45913666b9'
ACTIVITY = 'Display #2 (activities):\n  mResumedActivity: ActivityRecord{abc u0 '+PACKAGE+'/Main t1}'
DISPLAY = 'Display 0:\n mPrimaryDisplayDevice=screen(local:100)\nDisplay 2:\n mPrimaryDisplayDevice=game(local:202)'


class FakeDevice:
    def __init__(self):
        self.calls = []; self.boot = BOOT; self.manager_boot = BOOT
        self.activity = ACTIVITY; self.display = DISPLAY; self.state = b'device'
        self.size = (1920, 1080); self.on_capture = None; self.on_tap = None

    def __call__(self, args, timeout=5):
        a = [str(x) for x in args]; self.calls.append(a)
        if 'info' in a:
            return json.dumps({'2': dict(index=2, pid=44, created_timestamp=100,
                is_android_started=True, adb_host_ip='127.0.0.1', adb_port=16448)}).encode()
        if '--cmd' in a: return (self.manager_boot+'\n').encode()
        if 'connect' in a: return b'connected'
        if 'get-state' in a: return self.state
        if 'get-current-user' in a: return b'0'
        if 'packages' in a: return ('package:'+PACKAGE).encode()
        if 'cat' in a: return self.boot.encode()
        if 'activities' in a: return self.activity.encode()
        if 'display' in a: return self.display.encode()
        if 'ps' in a: return ('PID NAME\n88 '+PACKAGE).encode()
        if 'screencap' in a:
            if self.on_capture: self.on_capture()
            def chunk(kind, data):
                return struct.pack('>I',len(data))+kind+data+struct.pack('>I',zlib.crc32(kind+data)&0xffffffff)
            w,h=self.size
            return (b'\x89PNG\r\n\x1a\n'+chunk(b'IHDR',struct.pack('>II',w,h)+bytes([8,2,0,0,0]))+
                    chunk(b'IDAT',zlib.compress((b'\0'+b'\0'*(w*3))*h))+chunk(b'IEND',b''))
        if 'tap' in a or 'swipe' in a:
            if self.on_tap: self.on_tap()
            return b''
        raise AssertionError(a)


class DeviceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name); (self.root/'nx_main').mkdir()
        for name in ('adb.exe','MuMuManager.exe'): (self.root/'nx_main'/name).touch()
        self.fake = FakeDevice(); self.conflicts = []; self.ms = 1000
        self.config = dict(install=str(self.root), instance=2)
        self.counter = 0

    def now(self):
        self.ms += 1
        return dict(host_id='a'*64, boot_id='b'*64, domain_id='c'*64, unit='ms',
                    now_ms=self.ms, unix_ms=1793000000000+self.ms, error=None)

    def session(self, **kwargs):
        self.counter += 1
        s = DeviceSession(kwargs.pop('config',self.config), self.root/('run'+str(self.counter)),
            'test', runner=self.fake, conflicts=lambda: self.conflicts, clock_source=self.now,
            lease_root=self.root/'owner', **kwargs)
        self.addCleanup(s.disconnect); return s

    def test_continuous_owner_capture_and_disconnect(self):
        s=self.session(); s.connect(); f=s.capture(); g=s.capture()
        self.assertTrue(s.lease.held()); self.assertNotEqual(f['frame_id'], g['frame_id'])
        self.assertEqual(g['resolution'], [1920,1080]); self.assertFalse(g['valid_for_execution'])
        self.assertEqual(g['capture_started']['unit'],'ms')
        self.assertTrue(g['capture_completed']['now_ms']>=g['capture_started']['now_ms'])
        self.assertEqual([c[-2:] for c in self.fake.calls if 'screencap' in c], [['-d','202']]*2)
        self.assertEqual(Path(g['original_path']).read_bytes()[:8],b'\x89PNG\r\n\x1a\n')
        s.disconnect(); self.assertFalse(s.lease.held()); self.assertIsNone(s.last_frame)

    def test_enumeration_reserves_same_owner(self):
        s=self.session(); self.assertIn('2',s.enumerate()); self.assertTrue(s.lease.held()); s.connect()

    def test_conflicting_bbc_no_device_command(self):
        self.conflicts.append(42); s=self.session()
        with self.assertRaisesRegex(DeviceError,'external_bbc_owner'): s.connect()
        self.assertEqual(self.fake.calls,[])

    def test_existing_owner_not_stolen(self):
        s=self.session(); s.connect(); t=self.session()
        before=(self.root/'owner/probe.lock').read_bytes()
        with self.assertRaisesRegex(DeviceError,'device_lease_conflict'): t.connect()
        self.assertEqual((self.root/'owner/probe.lock').read_bytes(),before); self.assertTrue(s.lease.held())

    def test_backend_explicit_unsupported(self):
        for backend in ['bbc_compat','native','auto']:
            with self.assertRaisesRegex(DeviceError,'backend_not_implemented'):
                self.session(config=dict(self.config, backend=backend))
        self.assertFalse(capabilities('bbc_compat')['production_ready'])
        self.assertEqual(self.fake.calls,[])

    def test_instance_not_inferred(self):
        for value in [None,True,-1,'2']:
            with self.assertRaisesRegex(DeviceError,'explicit_instance_required'):
                self.session(config=dict(self.config,instance=value))

    def test_wrong_serial_no_fallback(self):
        s=self.session(config=dict(self.config,serial='127.0.0.1:9999'))
        with self.assertRaisesRegex(DeviceError,'serial_instance_mismatch'):s.connect()

    def test_boot_alias_mismatch(self):
        self.fake.manager_boot='00000000-0000-0000-0000-000000000000'; s=self.session()
        with self.assertRaisesRegex(DeviceError,'serial_boot_mismatch'):s.connect()

    def test_reboot_invalidates_frame(self):
        s=self.session();s.connect();s.capture()
        self.fake.boot=self.fake.manager_boot='00000000-0000-0000-0000-000000000000'
        with self.assertRaisesRegex(DeviceError,'binding_changed'):s.capture()
        self.assertIsNone(s.last_frame);self.assertEqual(s.phase,'faulted')

    def test_disconnect_invalidates_no_retry(self):
        s=self.session();s.connect();s.capture();self.fake.state=b'offline'
        n=len(self.fake.calls)
        with self.assertRaisesRegex(DeviceError,'adb_disconnected'):s.capture()
        self.assertEqual(len(self.fake.calls)-n,2);self.assertIsNone(s.last_frame)

    def test_stop_rejects_late_capture(self):
        s=self.session();s.connect();self.fake.on_capture=s.stop
        with self.assertRaisesRegex(DeviceError,'stopped'):s.capture()
        self.assertEqual(list(s.directory.glob('*.png')),[])

    def test_stop_file(self):
        s=self.session();s.connect();(s.directory/'STOP').touch()
        with self.assertRaisesRegex(DeviceError,'stopped'):s.inspect()

    def test_resolution_change_invalidates(self):
        s=self.session();s.connect();s.capture();self.fake.size=(1080,1920)
        with self.assertRaisesRegex(DeviceError,'resolution_changed'):s.capture()
        self.assertIsNone(s.last_frame)

    def test_display_unknown_never_default_zero(self):
        self.fake.activity='unknown';s=self.session();s.connect()
        with self.assertRaisesRegex(DeviceError,'app_display_unknown'):s.capture()
        self.assertFalse(any('screencap' in c for c in self.fake.calls))

    def test_display_config_does_not_override_observation(self):
        s=self.session(config=dict(self.config,display_id=0))
        with self.assertRaisesRegex(DeviceError,'app_display_unconfirmed'):s.connect()

    def test_live_input_gate_before_dispatch(self):
        s=self.session();s.connect();t=OwnedAdbTransport(s,[1920,1080]);called=[]
        with self.assertRaisesRegex(DeviceError,'independent_input_acceptance'):
            t.touch_once([1,2],{},lambda:called.append(1))
        self.assertEqual(called,[]);self.assertFalse(any('tap' in c for c in self.fake.calls))

    def test_offline_input_contract_and_display(self):
        s=self.session();s.connect();t=OwnedAdbTransport(s,[1920,1080],synthetic=True);called=[]
        value=t.touch_once([1,2],dict(source='synthetic_test_double',resolution=[1920,1080]),lambda:called.append(1))
        self.assertEqual(value['kind'],'native_call_returned');self.assertFalse(value['effect_confirmed'])
        self.assertEqual(called,[1]);self.assertEqual(self.fake.calls[-1][-6:],['input','-d','2','tap','1','2'])

    def test_timeout_not_redispatched(self):
        s=self.session();s.connect();t=OwnedAdbTransport(s,[1920,1080],synthetic=True)
        def timeout(): raise subprocess.TimeoutExpired('adb',5)
        self.fake.on_tap=timeout
        for _ in range(2):
            with self.assertRaisesRegex(DeviceError,'input_uncertain'):
                t.touch_once([1,2],dict(source='synthetic_test_double',resolution=[1920,1080]),lambda:None)
        self.assertEqual(sum('tap' in c for c in self.fake.calls),1)

    def test_stop_at_dispatch_callback_no_input(self):
        s=self.session();s.connect();t=OwnedAdbTransport(s,[1920,1080],synthetic=True)
        with self.assertRaisesRegex(DeviceError,'stopped'):
            t.touch_once([1,2],dict(source='synthetic_test_double',resolution=[1920,1080]),s.stop)
        self.assertFalse(any('tap' in c for c in self.fake.calls))

    def test_foreign_lock_preserved_on_disconnect(self):
        s=self.session();s.connect();s.lease.path.write_text('foreign')
        s.disconnect();self.assertEqual(s.lease.path.read_text(),'foreign')

    def test_parsers_never_map_neighbor(self):
        self.assertEqual(physical_displays(DISPLAY),{0:100,2:202})
        self.assertNotIn(3,physical_displays(DISPLAY))
        self.assertEqual(app_display(ACTIVITY),2);self.assertIsNone(app_display('Display #0\nunknown'))
        self.assertEqual(app_display(ACTIVITY+'\nDisplay #3\n ResumedActivity: '+PACKAGE+'/Main'),2)

    def test_json_service_duplicate_and_unknown_methods(self):
        sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'tools'))
        from standalone_device import serve
        s=self.session();sink=io.StringIO()
        source=io.StringIO('\n'.join(json.dumps(dict(id=i,method=m)) for i,m in [('a','connect'),('b','capture'),('b','capture'),('c','tap')])+'\n')
        serve(s,2,source,sink)
        rows=[json.loads(x) for x in sink.getvalue().splitlines()]
        self.assertEqual(rows[2]['result']['error'],'duplicate_request_rejected')
        self.assertEqual(rows[3]['result']['error'],'method_unsupported')
        self.assertFalse(s.lease.held());self.assertEqual(sum('screencap' in c for c in self.fake.calls),1)

    def test_native_runner_uses_adb_receipt_and_original_cursor(self):
        from test_execution_native import Harness
        from execution_native import NativeStepRunner
        s=self.session();s.connect()
        h=Harness(self.root/'bridge')
        h.runner=NativeStepRunner(h.b,OwnedAdbTransport(s,[2560,1440],synthetic=True))
        before=h.state()['cursor'];op=h.dispatch_route()
        self.assertEqual(h.state()['cursor'],before)
        h.runner.confirm_effect(op['operation_id'],h.effect(op))
        self.assertEqual(h.state()['cursor'],before+1)
        self.assertTrue(any('tap' in c for c in self.fake.calls))

    def test_png_corruption_or_truncation_rejected(self):
        data=self.fake(['screencap'])
        for bad in [data[:24],data[:-1],data[:20]+b'bad'+data[23:]]:
            with self.assertRaises(DeviceError):png_size(bad)

    def test_lost_owner_rejects_commands(self):
        s=self.session();s.connect();s.lease.path.write_text('foreign');n=len(self.fake.calls)
        with self.assertRaisesRegex(DeviceError,'owner_lost'):s.capture()
        self.assertEqual(len(self.fake.calls),n)

    def test_new_bbc_owner_mid_session(self):
        s=self.session();s.connect();self.conflicts.append(43);n=len(self.fake.calls)
        with self.assertRaisesRegex(DeviceError,'external_bbc_owner'):s.capture()
        self.assertEqual(len(self.fake.calls),n)

    def test_backend_neutral_production_still_closed(self):
        from execution_plan import PRODUCTION_BLOCKERS
        from execution_service import GeneralPlanService
        self.assertIn('owned_device_runtime_not_accepted',PRODUCTION_BLOCKERS)
        self.assertIn('native_v2_input_effect_not_accepted',PRODUCTION_BLOCKERS)
        c=capabilities()
        self.assertEqual(c['input_leaf_implemented'],['tap','swipe'])
        self.assertTrue(c['native_v2_journal'])
        self.assertNotIn('swipe',c['unsupported'])
        self.assertFalse(c['input_accepted'])
        self.assertEqual(capabilities('bbc_compat')['input_leaf_implemented'],[])
        from execution_plan import capability_matrix
        self.assertTrue(capability_matrix()['scoped_trial_adapter_available'])
        self.assertFalse(capability_matrix()['live_adapter_available'])
        self.assertFalse(GeneralPlanService(self.root/'tasks').device_capabilities()['input_enabled'])

    def test_real_activity_regression_global_summary(self):
        root=Path(__file__).parent/'evidence/standalone_device01_20261027/live-readonly-02'
        self.assertEqual(app_display((root/'activities.txt').read_text(encoding='utf-8')),2)
        self.assertEqual(physical_displays((root/'displays.txt').read_text(encoding='utf-8'))[2],4619827767814508545)

    def test_timeout_is_structured_and_releases_lease(self):
        s=self.session()
        def fail(args,timeout=5):raise subprocess.TimeoutExpired('adb',timeout)
        s.runner=fail
        with self.assertRaisesRegex(DeviceError,'device_command_timeout'):s.connect()
        self.assertFalse(s.lease.held())

    def test_disconnect_releases_owner_if_evidence_disk_fails(self):
        s=self.session();s.connect()
        def fail(*args,**kwargs):raise OSError('disk full')
        s._log=fail
        status=s.disconnect()
        self.assertFalse(s.lease.held());self.assertTrue(status['cleanup_errors'])


if __name__ == '__main__': unittest.main(verbosity=2)
