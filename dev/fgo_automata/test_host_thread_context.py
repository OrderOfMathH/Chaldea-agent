"""Local Python child only. No Manager, emulator, ADB or game access."""
import os,subprocess,sys,time,unittest
from pathlib import Path
import psutil
from host_thread_context import contexts

@unittest.skipUnless(os.name=='nt','Windows native diagnostic')
class ThreadContextTests(unittest.TestCase):
    def child(self):
        exe=getattr(sys,'_base_executable',sys.executable)
        p=subprocess.Popen([exe,'-c','import time; print("ready",flush=True); time.sleep(2)'],stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,stderr=subprocess.PIPE,creationflags=subprocess.CREATE_NO_WINDOW)
        self.addCleanup(lambda:p.kill() if p.poll() is None else None)
        self.addCleanup(p.stdout.close);self.addCleanup(p.stderr.close)
        self.assertEqual(p.stdout.readline().strip(),b'ready')
        return p,Path(exe).name
    def test_context_resume_and_exact_parent_only(self):
        p,name=self.child();rows=[];start=time.perf_counter()
        contexts(p.pid,os.getpid(),[t.id for t in psutil.Process(p.pid).threads()],rows.append,expected_name=name)
        good=[r for r in rows if r['event']=='thread_context']
        self.assertTrue(good,rows);self.assertTrue(good[0]['pc']['module']);self.assertEqual(good[0]['resume_return'],1)
        self.assertEqual(good[0]['stack_kind'],'address_scan_not_unwound')
        print({'local_fixture_only':True,'elapsed_ms':(time.perf_counter()-start)*1000,'contexts':rows},flush=True)
        self.assertEqual(p.wait(timeout=4),0)
    def test_wrong_parent_or_process_name_rejected_without_suspension(self):
        p,name=self.child()
        for parent,expected in [(os.getpid()+100000,name),(os.getpid(),'not-the-child.exe')]:
            with self.assertRaisesRegex(ValueError,'identity_changed'):contexts(p.pid,parent,[],lambda x:None,expected_name=expected)
        self.assertEqual(p.wait(timeout=4),0)

if __name__=='__main__':unittest.main()
