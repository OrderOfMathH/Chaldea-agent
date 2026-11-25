"""Original authenticated 06 lease, injected owner only; no device."""
import time,unittest
import test_task_session as fixtures

class LocalLeaseTests(unittest.TestCase):
    def test_original_keepalive_survives_lease_and_STOP_still_wins(self):
        f=fixtures.SessionTests();f.setUp();self.addCleanup(f.doCleanups)
        client=f.start(lease=600)
        with client.keepalive():
            time.sleep(1.1)
            self.assertEqual(client.call('health')['phase'],'active')
            client.call('stop',{'task_id':f.task_id})
            time.sleep(.25)
            self.assertEqual(client.call('health')['phase'],'stopped')

if __name__=='__main__':unittest.main()
