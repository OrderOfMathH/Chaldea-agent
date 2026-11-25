"""Original entry consumer with synthetic fields and a fake device transport."""
import unittest
import test_owned_task_loop as fixtures
from device_session import DeviceError
from owned_task_loop import consume_native


class UnknownSupportRouteTests(unittest.TestCase):
    setUp=fixtures.LocalTests.setUp;tearDown=fixtures.LocalTests.tearDown
    now=fixtures.LocalTests.now;session=fixtures.LocalTests.session
    build=fixtures.LocalTests.build;bind=fixtures.LocalTests.bind
    frame=fixtures.LocalTests.frame;nav=fixtures.LocalTests.nav
    good=fixtures.LocalTests.good;authorization=fixtures.LocalTests.authorization
    start_entry=fixtures.LocalTests.start_entry

    def start(self):
        self.build()
        auth=self.authorization('support_list');auth['leaf_limits']={'select_support':1}
        self.r.authorize_trial(auth);self.start_entry()

    def proposed(self,value):
        row=self.good();row['values']['servant_id']=value
        return self.nav('support_list','refresh_support',support_rows=[row],
            support_search=dict(proposed_role='refresh_support',reliable_target_absence=None))

    def assert_no_dispatch(self):
        self.assertIsNone(self.r.entry_session.state['pending'])
        self.assertEqual(self.r.trial_status()['used'],0)
        self.assertFalse(any('tap' in c or 'swipe' in c for c in self.fake.calls))

    def test_unknown_without_navigation_stops_with_missing_field(self):
        self.start();out=consume_native(self.r,self.proposed(None))
        self.assertEqual(out['reason'],'support_unknown_navigation_not_authorized')
        self.assertIn('servant_id',out['unknown_fields'])
        self.assertEqual(out['outcome']['status'],'unknown')
        self.assert_no_dispatch()

    def test_known_mismatch_is_no_match_not_unknown(self):
        self.start();out=consume_native(self.r,self.proposed(self.good()['values']['servant_id']+1))
        self.assertEqual(out['reason'],'support_no_match_navigation_not_authorized')
        self.assertEqual(out['unknown_fields'],[])
        self.assertEqual(out['outcome']['status'],'no_match')
        self.assert_no_dispatch()

    def test_expired_observation_is_rejected_before_blocked_result(self):
        self.start();frame=self.proposed(None);self.ms+=1501
        with self.assertRaisesRegex(DeviceError,'expired'):consume_native(self.r,frame)
        self.assert_no_dispatch()

    def test_stop_is_rejected_before_blocked_result(self):
        self.start();frame=self.proposed(None);self.r.stop()
        with self.assertRaises(DeviceError):consume_native(self.r,frame)
        self.assertFalse(any('tap' in c or 'swipe' in c for c in self.fake.calls))


if __name__=='__main__':unittest.main()
