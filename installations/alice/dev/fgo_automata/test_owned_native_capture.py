"""SDK/owner fixtures only; never loads the actual DLL or controls MuMu."""
import io,hashlib,queue,unittest
from pathlib import Path
from unittest.mock import patch
from types import SimpleNamespace
from PIL import Image
from owned_native_capture import encode,OwnedNativeCapture
from mumu_capture import NativeCaptureLeaf
from test_device_session import DeviceTests
from device_session import DeviceError

class Leaf:
    def __init__(self,s):self.s=s;self.closed=False;self.after=None
    def capture(self):
        raw=bytes([11,88,199,255])*(32*18);path=self.s.directory/'fake-native.rgba';path.write_bytes(raw)
        if self.after:self.after()
        return raw,[32,18],dict(raw_original_path=str(path),dll_sha256='SYNTHETIC')
    def close(self,**kwargs):self.closed=True

class NativeCaptureTests(unittest.TestCase):
    setUp=DeviceTests.setUp;session=DeviceTests.session;now=DeviceTests.now
    def native(self):
        with patch('owned_native_capture.OwnedNativeCapture',Leaf):
            s=self.session(config=dict(self.config,capture_encoding='mumu_native_rgba_v1'));s.connect()
        return s
    def test_exact_color_rows_and_raw_hash_not_adb(self):
        raw=bytes([0,0,255,255,255,0,0,255]);png,meta=encode(raw,[1,2]);im=Image.open(io.BytesIO(png))
        self.assertEqual(im.getpixel((0,0)),(255,0,0));self.assertEqual(im.getpixel((0,1)),(0,0,255))
        self.assertEqual(meta['raw_sha256'],hashlib.sha256(raw).hexdigest());self.assertFalse(meta['original_adb_png'])
        self.assertIn('MuMu_SDK',meta['raw_hash_domain'])
        for size in ([2,2],[True,2],[0,2]):
            with self.assertRaises(ValueError):encode(raw,size)
    def test_same_owner_full_guards_and_no_second_adb_capture(self):
        s=self.native();before=len(self.fake.calls);f=s.capture();calls=self.fake.calls[before:]
        self.assertEqual(f['source'],'synthetic_test_double');self.assertEqual(f['capture_encoding'],'native_rgba_v1')
        self.assertFalse(any('screencap' in a for a in calls));self.assertEqual(sum('--cmd' in a for a in calls),2)
        with Image.open(f['original_path']) as im:self.assertEqual(im.size,(32,18))
        leaf=s._native_capture;s.disconnect()
        self.assertTrue(leaf.closed);self.assertFalse(s.lease.held())
    def test_STOP_after_raw_never_publishes(self):
        s=self.native();s._native_capture.after=s.stop
        with self.assertRaises(DeviceError):s.capture()
        self.assertIsNone(s.last_frame)
    def test_boot_change_after_raw_never_publishes(self):
        s=self.native();s._native_capture.after=lambda:setattr(self.fake,'boot','changed')
        with self.assertRaises(DeviceError):s.capture()
        self.assertIsNone(s.last_frame)
    def test_worker_reply_conflict_and_cancel_rejected(self):
        leaf=OwnedNativeCapture.__new__(OwnedNativeCapture);leaf.queue=queue.Queue()
        leaf.session=SimpleNamespace(command_timeout=.02,_check=lambda:None,_check_capture_deadline=lambda:None)
        leaf.queue.put(dict(request_id='old'))
        with self.assertRaisesRegex(RuntimeError,'leaf_failed'):leaf._receive('new')
        with self.assertRaisesRegex(RuntimeError,'timeout'):leaf._receive('new')
        def stop():raise RuntimeError('STOP')
        leaf.session._check=stop
        with self.assertRaisesRegex(RuntimeError,'STOP'):leaf._receive('new')
    def test_SDK_exact_display_and_geometry_before_buffer(self):
        leaf=NativeCaptureLeaf.__new__(NativeCaptureLeaf);leaf.closed=False;leaf.handle=1
        def capture(handle,display,size,w,h,pixels):
            w._obj.value=2;h._obj.value=2
            if size:
                for i in range(size):pixels[i]=i
            return 0
        leaf.lib=SimpleNamespace(nemu_get_display_id=lambda *a:2,nemu_capture_display=capture)
        with self.assertRaisesRegex(RuntimeError,'current_guarded_display'):leaf.capture(0)
        raw,size,display=leaf.capture(2);self.assertEqual((raw,size,display),(bytes(range(16)),[2,2],2))
        leaf.lib.nemu_capture_display=lambda *a:1
        with self.assertRaisesRegex(RuntimeError,'geometry_failed'):leaf.capture(2)

if __name__=='__main__':unittest.main()
