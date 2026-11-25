import hashlib,os,tempfile,unittest
from pathlib import Path
from owned_frame_files import FrameFiles

@unittest.skipUnless(os.name=='nt','Windows kernel sharing contract')
class FrameFileTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name)
        self.p=self.root/'original.png';self.p.write_bytes(b'pixel-fixture')
        self.f=dict(frame_id='fixture-1',original_path=str(self.p),sha256=hashlib.sha256(self.p.read_bytes()).hexdigest())
    def test_kernel_denies_write_delete_rename_until_release(self):
        seal=FrameFiles(self.f);self.addCleanup(seal.close)
        for operation in (lambda:self.p.write_bytes(b'changed'),lambda:self.p.unlink(),lambda:self.p.rename(self.root/'renamed.png')):
            with self.assertRaises(OSError):operation()
        self.assertEqual(seal.read(self.f),self.p.read_bytes())
        seal.close();self.p.write_bytes(b'changed')
        with self.assertRaises(ValueError):seal.read(self.f)
    def test_existing_writer_rejected_and_bad_hash_never_cached(self):
        with self.p.open('r+b'):
            with self.assertRaises(OSError):FrameFiles(self.f)
        with self.assertRaises(ValueError):FrameFiles(dict(self.f,sha256='wrong'))
        self.p.write_bytes(b'can-write-after-failed-seal')
    def test_wrong_frame_or_provenance_cannot_reuse_seal(self):
        seal=FrameFiles(self.f);self.addCleanup(seal.close)
        for f in (dict(self.f,frame_id='old'),dict(self.f,sha256='wrong')):
            with self.assertRaises(ValueError):seal.read(f)

if __name__=='__main__':unittest.main()
