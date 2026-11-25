"""Original DeviceSession fake transport; host proof is explicitly a fixture."""
from copy import deepcopy
from unittest.mock import patch
import unittest
import json
from host_vm_binding import HostBindingError
import test_capture_cost as base
from device_session import DeviceError

class HostSessionTests(unittest.TestCase):
    def setUp(self):
        self.f=base.CaptureCostTests();self.f.setUp();self.addCleanup(self.f.doCleanups)
        self.proof=dict(schema='SYNTHETIC-host-proof-fixture',serial='127.0.0.1:16384',vm_generation=1)
    def fixture(self,install,instance,info):
        return dict(self.proof,serial='127.0.0.1:'+str(info['adb_port']))
    def test_explicit_mode_brackets_same_batch_and_never_Manager_adb(self):
        with patch('host_vm_binding.observe',side_effect=self.fixture) as proof:
            s=self.f.session('bundled_host_vm_v1');frame=s.capture()
            self.assertTrue(frame['binding']['host_vm_identity']);self.assertGreaterEqual(proof.call_count,6)
            self.assertFalse(any(a[0].endswith('MuMuManager.exe') and '--cmd' in a for a in self.f.fake.calls))
            self.assertTrue(list(s.directory.glob('host-vm-proof-*.json')))
            self.assertEqual(s.binding['android_boot_id'],self.f.fake.boot)
    def test_host_changed_mid_batch_or_query_failure_never_fallback(self):
        calls=[]
        def changing(*args):
            calls.append(1);return dict(self.fixture(*args),vm_generation=len(calls))
        with patch('host_vm_binding.observe',side_effect=changing):
            with self.assertRaisesRegex(DeviceError,'host_vm_binding_changed'):self.f.session('bundled_host_vm_v1')
        self.assertFalse(any('--cmd' in a for a in self.f.fake.calls))
    def test_changed_host_generation_after_connect_rejected(self):
        with patch('host_vm_binding.observe',side_effect=self.fixture):
            s=self.f.session('bundled_host_vm_v1');self.proof['vm_generation']=2
            with self.assertRaisesRegex(DeviceError,'binding_changed'):s.capture()
            self.assertIsNone(s.last_frame)
    def test_STOP_during_batch_and_switch_to_legacy_proof_rejected(self):
        with patch('host_vm_binding.observe',side_effect=self.fixture):
            s=self.f.session('bundled_host_vm_v1');scope=self.f.scope(s);scope['binding_query']='bundled_v1'
            with self.assertRaisesRegex(DeviceError,'cannot_switch'):s.capture_probe(scope)
            self.f.fake.on_bundle=s.cancel.set
            with self.assertRaisesRegex(DeviceError,'stopped'):s.capture()
            self.assertFalse(any('tap' in a for a in self.f.fake.calls))

    def test_no_manager_call_after_initial_binding_and_honest_proof(self):
        with patch('host_vm_binding.observe',side_effect=self.fixture) as observed:
            s=self.f.session('bundled_host_vm_v1')
            self.assertTrue(any('info' in a for a in self.f.fake.calls))
            original=deepcopy(s.binding);before=observed.call_count
            with patch.object(s.adapter,'info',side_effect=AssertionError('bound guard must not launch Manager')):
                frame=s.capture()
            self.assertEqual(observed.call_count-before,4)
            self.assertEqual(frame['binding'],original)
            records=[json.loads(p.read_text(encoding='utf8')) for p in s.directory.glob('host-vm-proof-*.json')]
            self.assertEqual(sum(r['kind']=='bound_manager_selector_fresh_host_VM_TCP_chain' for r in records),2)
            self.assertTrue(all(r.get('manager_info_source')=='connection_binding_selector_not_refreshed' for r in records if r['kind'].startswith('bound_')))

    def test_host_changes_after_guest_batch_rejected(self):
        with patch('host_vm_binding.observe',side_effect=self.fixture):
            s=self.f.session('bundled_host_vm_v1')
            self.f.fake.on_bundle=lambda:self.proof.update(vm_generation=999)
            with self.assertRaisesRegex(DeviceError,'host_vm_binding_changed_during_batch'):s.capture()
            self.assertIsNone(s.last_frame)

    def test_host_proof_failure_never_uses_old_proof(self):
        with patch('host_vm_binding.observe',side_effect=self.fixture):
            s=self.f.session('bundled_host_vm_v1')
        before=self.f.fake.bundle_calls
        with patch('host_vm_binding.observe',side_effect=HostBindingError('fixture_wrong_VM')):
            with self.assertRaisesRegex(HostBindingError,'fixture_wrong_VM'):s.capture()
        self.assertEqual(before,self.f.fake.bundle_calls)
        self.assertIsNone(s.last_frame)


if __name__=='__main__':unittest.main()
