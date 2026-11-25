import unittest
from test_execution_entry_trial import EntryTrialTests as E
from owned_task_loop import consume_native,load_reader_pins
from device_session import DeviceError
from unittest.mock import patch
from test_support_debug_scope import TemporarySupportTests as T


class LocalTests(unittest.TestCase):
    setUp=E.setUp;tearDown=E.tearDown;now=E.now;session=E.session
    build=E.build;bind=E.bind;frame=E.frame;request=E.request;dispatch=E.dispatch;effect=E.effect
    nav=E.nav;good=E.good;authorization=E.authorization;start_entry=E.start_entry

    def test_fixed_reader_pins(self):self.assertEqual(load_reader_pins()['schema'],'automata-owned-reader-pins-1')

    def test_setup_support_scope_none_lifecycle(self):
        from owned_task_loop import setup
        from support_policy import freeze_support
        self.build()
        snapshot=freeze_support(self.plan)
        grants=dict(support_policy=dict(snapshot=snapshot),entry=E.declaration(self),
            trial=self.authorization('support_list'),lifecycle=None)
        with patch('t1_policy06.effective',return_value=snapshot):setup(self.r,grants)
        self.assertEqual(self.r.event['kind'],'entry_navigation')
        self.assertEqual(self.r.event['entities'],{})
        self.assertIsNone(self.h.state().get('t1_lifecycle_trial'))

    def test_policy_rechecked_at_leaf_boundary_before_budget(self):
        self.build();self.r.authorize_trial(self.authorization('support_list'));self.start_entry()
        out=self.r.observe_entry(self.nav('support_list','select_support'))
        from support_debug_scope import effective
        real=effective(self.r)
        with patch('support_debug_scope.effective',side_effect=[real,dict(sha256='expired')]):
            result=self.r.dispatch_entry(out['action']['action_id'])
        self.assertEqual(self.r.trial_status()['used'],0)
        self.assertFalse(any('tap' in c or 'swipe' in c for c in self.fake.calls))

    def test_support_rebind_rejects_expired_snapshot(self):
        self.build();self.r.declare_temporary_support(T.declaration(self));self.start_entry()
        f=self.nav('support_list')
        with patch('support_debug_scope.effective',return_value=dict(sha256='expired')):
            with self.assertRaisesRegex(ValueError,'effective_support_policy_changed'):self.r.rebind_entry_support(f)

    def test_selection_uses_original_ticket_and_waits_effect(self):
        self.build();self.r.authorize_trial(self.authorization('support_list'));self.start_entry()
        result=consume_native(self.r,self.nav('support_list','select_support'))
        self.assertEqual(result['result']['reason'],'awaiting_fresh_effect')
        self.assertEqual(self.r.entry_session.state['pending']['kind'],'select_support')
        self.assertEqual(self.r.trial_status()['used'],1)
        self.assertEqual(self.h.state()['cursor'],0)

    def test_bound_navigation_derivative_replaces_reader_pin_without_input(self):
        from execution_entry import vision_generation
        self.build();self.r.authorize_trial(self.authorization('support_list'));self.start_entry()
        f=self.nav('support_list','select_support',list_generation=vision_generation(self.r))
        self.r.mode='production';self.r._pin_native(f)
        with patch.object(self.r,'dispatch_entry',return_value={'offline_seam':'no_input'}) as dispatch:
            result=consume_native(self.r,f)
        dispatch.assert_called_once()
        self.assertEqual(result['stage'],'entry')
        self.assertEqual(self.r.native_publications[f['frame_id']]['source'],'verified_adapter')
        self.assertFalse(any('tap' in c for c in self.fake.calls))
        self.assertEqual(self.r.runner.transport.resolution,self.s.resolution)

    def test_geometry_review_preserves_ticket_and_rejects_any_input_evidence(self):
        import json
        from execution_entry import review_unissued_entry
        self.build();self.r.authorize_trial(self.authorization('support_list'));self.start_entry()
        out=self.r.observe_entry(self.nav('support_list','select_support'))
        self.r.runner.transport.resolution=[1,1]
        self.r.dispatch_entry(out['action']['action_id']);self.r.stop();self.s.disconnect()
        before=self.r.entry_session.state['pending'].copy()
        review=review_unissued_entry(self.h.b,self.s.directory,'OFFLINE test adjudication')
        self.assertFalse(review['input_dispatched']);self.assertEqual(before,self.r.entry_session.state['pending'])
        self.assertEqual(self.h.state()['supervised_trial']['used'],0)
        journal=self.s.directory/'events.jsonl';lines=journal.read_text(encoding='utf8').splitlines()
        lines.insert(-1,json.dumps(dict(event='input_dispatch')))
        journal.write_text('\n'.join(lines)+'\n',encoding='utf8')
        with self.assertRaisesRegex(ValueError,'unissued_owner_journal_changed'):
            review_unissued_entry(self.h.b,self.s.directory,'OFFLINE test refuses uncertain input')

    def test_unknown_search_one_refresh_and_no_fake_completed_list(self):
        self.build();self.r.authorize_trial(self.authorization('support_list'));self.start_entry()
        row=self.good();row['values']['servant_id']=None
        f=self.nav('support_list','refresh_support',support_rows=[row],
            support_search=dict(proposed_role='refresh_support',reliable_target_absence=None))
        out=consume_native(self.r,f)
        self.assertEqual(out['stage'],'entry_search');self.assertEqual(self.r.trial_status()['used'],1)
        pending=self.r.entry_session.state['pending'].copy()
        consume_native(self.r,self.nav('support_list'))
        self.assertEqual(self.r.entry_session.state['pending'],pending)
        self.assertEqual(self.r.entry_session.state['pending']['dispatch_state'],'awaiting_effect')
        self.assertEqual(sum('tap' in c for c in self.fake.calls),1)

    def test_unknown_without_search_proposal_cannot_refresh(self):
        self.build();self.r.authorize_trial(self.authorization('support_list'));self.start_entry()
        row=self.good();row['values']['servant_id']=None
        with self.assertRaisesRegex(ValueError,'explicit_search'):
            consume_native(self.r,self.nav('support_list','refresh_support',support_rows=[row]))
        self.assertEqual(self.r.trial_status()['used'],0)

    def test_stop_and_stale_cannot_consume(self):
        self.build();self.start_entry();f=self.nav('support_list','select_support');self.ms+=1501
        with self.assertRaisesRegex(DeviceError,'expired'):consume_native(self.r,f)
        self.r.stop()
        with self.assertRaises(DeviceError):consume_native(self.r,f)
        self.assertFalse(any('tap' in c for c in self.fake.calls))

    def test_apple_page_returns_unsupported_no_resource_action(self):
        self.build()
        with self.assertRaisesRegex(ValueError,'unsupported'):consume_native(self.r,self.nav('ap_refill'))
        self.assertFalse(any('tap' in c for c in self.fake.calls))

    def test_three_natural_poststates_do_not_dispatch_again(self):
        import threading
        from types import SimpleNamespace
        from unittest.mock import Mock
        from owned_task_loop import run
        self.build();self.r.authorize_trial(self.authorization('support_list'));self.start_entry()
        consume_native(self.r,self.nav('support_list','select_support'))
        host=SimpleNamespace(stopping=threading.Event(),phase='active',_pause=Mock())
        scope=dict(permission='supervised_support_local',max_frames=3,local_execution=dict(post_select_frames=3))
        with patch('task_bootstrap.prepare_local_grants',return_value={}),patch('task_bootstrap.validate_scope'),patch('owned_task_loop.setup'):
            run(self.r,host,None,'offline-task',scope,Mock())
        self.assertEqual(self.h.state()['local_execution_receipt']['post_frame_number'],3)
        self.assertEqual(self.r.entry_session.state['pending']['dispatch_state'],'awaiting_effect')
        self.assertEqual(sum('tap' in c for c in self.fake.calls),1)
        host._pause.assert_called_once_with('support_poststate_review_required',reconcile=True)

if __name__=='__main__':unittest.main()
