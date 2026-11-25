"""Injected SDK/clock only; does not load MuMu, issue real input or change plans."""
from copy import deepcopy
import hashlib,json,threading,unittest
from pathlib import Path
from unittest.mock import patch
import test_owned_native_capture as native
from device_session import DeviceError
from home_navigation01 import captured_pixels,capture_current,LIST_ROLE


class CaptureOverlapTests(unittest.TestCase):
    setUp=native.NativeCaptureTests.setUp
    session=native.NativeCaptureTests.session
    now=native.NativeCaptureTests.now
    native=native.NativeCaptureTests.native

    def test_pixel_work_overlaps_full_guard_but_publication_waits(self):
        s=self.native();original=s._guard;started=threading.Event();read=threading.Event();done=threading.Event();n=[0]
        def guard():
            n[0]+=1
            if n[0]==2:
                started.set();self.assertTrue(read.wait(2));self.assertIsNone(s.last_frame)
            value=original()
            if n[0]==2:done.set()
            return value
        def pixels(path,frame_id):
            self.assertTrue(started.wait(2));self.assertFalse(done.is_set())
            self.assertIsNone(s.last_frame);read.set()
            return dict(frame_id=frame_id,sha=hashlib.sha256(Path(path).read_bytes()).hexdigest())
        with patch.object(s,'_guard',side_effect=guard):f=s.capture(_local_pixels=pixels)
        self.assertTrue(done.is_set());self.assertEqual(n[0],2)
        self.assertEqual(f['local_pixel_analysis']['sha256'],f['sha256'])
        self.assertEqual(f['local_pixel_analysis']['report']['sha'],f['sha256'])
        self.assertLessEqual(f['local_pixel_analysis']['recognition_completed']['now_ms'],f['published']['now_ms'])
        self.assertFalse(f['valid_for_execution']);self.assertFalse(f['local_pixel_analysis']['accepted'])
        self.assertFalse(any('screencap' in x or 'input' in x for x in self.fake.calls))
        spans=s.last_capture_profile['spans']
        self.assertEqual(sum(x['name']=='capture_post_guard' for x in spans),1)
        self.assertEqual(sum(x['name']=='unpublished_local_pixel_analysis' for x in spans),1)

    def test_guard_failure_discards_completed_pixels(self):
        s=self.native();original=s._guard;n=[0];read=threading.Event()
        def guard():
            n[0]+=1
            if n[0]==2:
                self.assertTrue(read.wait(2));raise DeviceError('binding_changed')
            return original()
        def pixels(*args):read.set();return {'scene':'SYNTHETIC'}
        with patch.object(s,'_guard',side_effect=guard):
            with self.assertRaisesRegex(DeviceError,'binding_changed'):s.capture(_local_pixels=pixels)
        self.assertIsNone(s.last_frame)
        self.assertFalse(any(json.loads(x)['event']=='capture_published' for x in (s.directory/'events.jsonl').read_text().splitlines()))

    def test_reader_failure_joins_guard_without_publication(self):
        s=self.native();original=s._guard;n=[0];done=threading.Event()
        def guard():
            n[0]+=1;value=original()
            if n[0]==2:done.set()
            return value
        def pixels(*args):raise ValueError('pixel_failure')
        with patch.object(s,'_guard',side_effect=guard):
            with self.assertRaisesRegex(ValueError,'pixel_failure'):s.capture(_local_pixels=pixels)
        self.assertTrue(done.is_set());self.assertIsNone(s.last_frame)

    def test_STOP_or_lost_lease_during_local_read_refuses(self):
        for change in ('stop','lease'):
            with self.subTest(change=change):
                s=self.native()
                def pixels(*args):
                    if change=='stop':s.stop()
                    else:s.lease.path.unlink()
                    return {}
                with self.assertRaises(Exception):s.capture(_local_pixels=pixels)
                self.assertIsNone(s.last_frame);s.disconnect()

    def test_local_read_cannot_issue_device_command_or_mutate_png(self):
        s=self.native()
        def pixels(*args):s._command([s.adapter.adb,'input','tap','0','0'])
        with self.assertRaisesRegex(DeviceError,'cannot_command'):s.capture(_local_pixels=pixels)
        self.assertFalse(any('tap' in x for x in self.fake.calls));s.disconnect()
        s=self.native()
        def mutate(path,*args):Path(path).write_bytes(b'changed');return {}
        with self.assertRaisesRegex(DeviceError,'original_changed'):s.capture(_local_pixels=mutate)
        self.assertIsNone(s.last_frame)

    def test_fixed_reader_api_and_wrong_pin_frame_clock_rejected(self):
        class Reader:
            def analyze(self,path,frame_id):return {'frame_id':frame_id,'scene':'candidate'}
        reader=Reader();pins={'code':'SYNTHETIC'};s=self.native()
        class Runtime:
            def capture(self,request_id,**kwargs):return s.capture(**kwargs)
        with patch('home_navigation01.load_reader',return_value=(reader,pins)):
            f=capture_current(Runtime(),'offline',reader,pins,LIST_ROLE)
            with self.assertRaisesRegex(ValueError,'fixed_current_reader'):capture_current(Runtime(),'offline',object(),pins,LIST_ROLE)
        f['consumer_readable']=s.clock()
        r,t=captured_pixels(f,pins,LIST_ROLE);self.assertEqual(r['frame_id'],f['frame_id'])
        self.assertEqual(t['source'],'unpublished_original_png')
        for field in ('frame','sha','pins','clock','accepted'):
            bad=deepcopy(f);a=bad['local_pixel_analysis']
            if field=='frame':a['frame_id']='old'
            if field=='sha':a['sha256']='old'
            if field=='pins':a['report']['reader_pins']={}
            if field=='clock':a['available_unpublished']['now_ms']=f['published']['now_ms']+1
            if field=='accepted':a['accepted']=True
            with self.subTest(field=field):
                with self.assertRaises(ValueError):captured_pixels(bad,pins,LIST_ROLE)

    def test_non_native_path_does_not_accept_overlap(self):
        s=self.session();s.connect()
        with self.assertRaisesRegex(DeviceError,'requires_native'):s.capture(_local_pixels=lambda *args:{})


if __name__=='__main__':unittest.main()
