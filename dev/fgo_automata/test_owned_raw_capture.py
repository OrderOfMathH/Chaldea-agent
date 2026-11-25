import hashlib
import io
import struct
import unittest
import gzip
import threading
from unittest.mock import patch
from pathlib import Path
from PIL import Image
from owned_raw_capture import decode,decompress,gzip_script,GZIP_FOOTER
from test_device_session import DeviceTests
from device_session import DeviceError


class RawTests(unittest.TestCase):
    setUp=DeviceTests.setUp
    session=DeviceTests.session
    now=DeviceTests.now

    def raw(self,w=32,h=18,fmt=1,space=1):
        return struct.pack('<IIII',w,h,fmt,space)+bytes([11,88,199,255])*(w*h)

    def test_lossless_rgb_and_provenance(self):
        for fmt in (1,2):
            raw=self.raw(fmt=fmt);png,size,meta=decode(raw)
            im=Image.open(io.BytesIO(png))
            self.assertEqual(im.getpixel((0,0)),(11,88,199))
            self.assertEqual(list(im.size),size)
            self.assertEqual(meta['raw_sha256'],hashlib.sha256(raw).hexdigest())
            self.assertEqual(meta['decoded_RGB_sha256'],hashlib.sha256(im.tobytes()).hexdigest())
            self.assertFalse(meta['original_adb_png'])

    def test_bad_header_stride_space_format(self):
        raw=self.raw()
        for bad in [raw[:12]+raw[16:],raw[:-1],raw+b'pad',self.raw(space=0),self.raw(space=2),self.raw(fmt=3),self.raw(w=0)]:
            with self.assertRaises(ValueError):decode(bad)

    def install_raw(self):
        s=self.session(config=dict(self.config,capture_encoding='raw_rgba_v1'));original=s.runner
        def run(args,timeout=5):
            if 'screencap' in args:
                self.assertNotIn('-p',args)
                self.fake.calls.append(args)
                if self.fake.on_capture:self.fake.on_capture()
                return self.raw()
            return original(args,timeout)
        s.runner=run;s.connect();return s

    def test_same_owner_capture_png_compatibility_and_raw_original(self):
        s=self.install_raw();f=s.capture()
        self.assertEqual(f['capture_encoding'],'raw_rgba_v1')
        self.assertEqual(Path(f['capture_provenance']['raw_original_path']).read_bytes(),self.raw())
        self.assertEqual(Image.open(f['original_path']).getpixel((1,1)),(11,88,199))
        self.assertEqual(f['source'],'synthetic_test_double')
        self.assertNotEqual(f['png_hash_domain'],'original_png_bytes_sha256')
        self.assertTrue(s.lease.held())

    def test_stop_after_transport_never_publishes(self):
        s=self.install_raw();self.fake.on_capture=s.stop
        with self.assertRaises(DeviceError):s.capture()
        self.assertIsNone(s.last_frame)

    def test_boot_change_after_transport_never_publishes(self):
        s=self.install_raw();self.fake.on_capture=lambda:setattr(self.fake,'boot','different')
        with self.assertRaises(DeviceError):s.capture()
        self.assertIsNone(s.last_frame)

    def test_unsupported_encoding_does_not_connect(self):
        with self.assertRaisesRegex(DeviceError,'encoding_unsupported'):
            self.session(config=dict(self.config,capture_encoding='auto'))
        self.assertEqual(self.fake.calls,[])

    def test_gzip_exact_raw_and_exit_footer_required(self):
        raw=self.raw();encoded=gzip.compress(raw+GZIP_FOOTER,compresslevel=1)
        self.assertEqual(decompress(encoded),raw)
        for broken in (encoded[:-2],encoded+b'tail',gzip.compress(raw),gzip.compress(raw+b'\n__AUTOMATA_CAPTURE_RC 1\n')):
            with self.assertRaises(ValueError):decompress(broken)
        for invalid in ('1;input tap 1 1',-1,True):
            with self.assertRaises(ValueError):gzip_script(invalid)

    def test_same_owner_gzip_frame_preserves_original_transport(self):
        s=self.session(config=dict(self.config,capture_encoding='adb_raw_gzip_v1'));original=s.runner
        encoded=gzip.compress(self.raw()+GZIP_FOOTER,compresslevel=1)
        def run(args,timeout=5):
            if args[-1]==gzip_script(202):
                self.fake.calls.append(args);return encoded
            return original(args,timeout)
        s.runner=run;s.connect();f=s.capture();p=f['capture_provenance']
        self.assertEqual(f['capture_encoding'],'raw_gzip_v1');self.assertEqual(Path(p['raw_original_path']).read_bytes(),self.raw())
        self.assertEqual(Path(p['transport_original_path']).read_bytes(),encoded)
        self.assertFalse(p['raw_transport_original']);self.assertEqual(p['remote_capture_exit_status'],0)
        self.assertEqual(Image.open(f['original_path']).getpixel((0,0)),(11,88,199))

    def test_codec_and_full_postguard_overlap_but_changed_binding_never_publishes(self):
        s=self.install_raw();gate=threading.Event();original=s._guard;calls=[0]
        def guard():
            calls[0]+=1
            if calls[0]==2:gate.set();self.fake.manager_boot='00000000-0000-0000-0000-000000000000'
            return original()
        def codec(raw):
            self.assertTrue(gate.wait(1),'postguard must overlap codec');return decode(raw)
        with patch.object(s,'_guard',guard),patch('owned_raw_capture.decode',codec):
            with self.assertRaises(DeviceError):s.capture()
        self.assertIsNone(s.last_frame);self.assertEqual(calls[0],2)


if __name__=='__main__':unittest.main()
