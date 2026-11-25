"""No owner/model: original temporary task Store and local contract checks."""
import unittest
from copy import deepcopy
from unittest.mock import patch
from test_task_bootstrap import BootstrapTests
from task_bootstrap import validate_local_execution,validate_scope
from store import Store

class ScopeTests(unittest.TestCase):
    def setUp(self):
        self.f=BootstrapTests();self.f.setUp();self.addCleanup(self.f.cleanup)
        self.s=self.f.service;self.t=self.f.trial();_,self.g=self.f.grant(self.t)
        self.g.update(permission='supervised_t1_local',max_frames=100)
        self.g['local_execution']=dict(trial=dict(max_inputs=2,leaf_limits={'support_details':1},
            costs=dict(ap=0,entries=0,retreats=0,refills=0,quartz=0,command_spells=0),action_refs=[],
            initial_scene='support_list',stop_at={'kind':'scope_success'}),
            lifecycle=dict(close=0,launch=0,failure_branch='either',stop_at='reconciled'),
            entry=dict(quest_label='player',entry_mode='player_selected_initial',region='JP',allow_apples=True),
            temporary_support=dict(servant_id=205400,other_conditions='any'),ap_amendment_id=None,
            stop_at='T1_success_then_observe_T2_no_input')
    def amend(self,ident='a',old_ap=0,ap=80,old_refills=0,refills=2):
        return self.s.amend_family_resources(self.t['task_id'],ident,old_ap,ap,old_refills,refills,'offline-test','synthetic-ref')
    def valid(self):return validate_local_execution(self.s,self.t,self.g)
    def test_amend_preserves_frozen_and_usage(self):
        before=self.s.family_budget(self.t['task_id']);a=self.amend();self.assertEqual(a,self.amend())
        after=self.s.task_status(self.t['task_id'])
        self.assertEqual(after['frozen_budget'],self.t['frozen_budget']);self.assertEqual(after['shared_budget']['used'],before['used'])
        self.assertEqual(after['shared_budget']['remaining']['ap'],80);self.assertEqual(after['shared_budget']['remaining']['refills'],2)
    def test_CAS_conflict_and_decrease_rejected(self):
        self.amend()
        for kwargs in [dict(ident='a',ap=100),dict(ident='b',ap=100),dict(ident='b',old_ap=80,ap=40)]:
            with self.assertRaises(ValueError):self.amend(**kwargs)
    def test_pending_blocks_amendment(self):
        b=self.s._bridge(self.t['task_id'])
        with b.store.transaction() as db:
            state=b.store.state(db);state['pending_operation']='unknown';b.store.save(db,state)
        with self.assertRaisesRegex(ValueError,'pending'):self.amend()
    def test_host_lock_blocks_amendment(self):
        with Store(self.s.directory/'session-host').owner():
            with self.assertRaises(OSError):self.amend()
    def test_local_explicit_budget_and_latest_amendment(self):
        self.assertTrue(self.valid()['valid']);self.g['local_execution']['trial']['costs']['ap']=1
        with self.assertRaises(ValueError):self.valid()
        self.amend()
        with self.assertRaisesRegex(ValueError,'amendment_changed'):self.valid()
        self.g['local_execution']['ap_amendment_id']='a';self.assertTrue(self.valid()['valid'])
    def test_quartz_and_invented_leaf_rejected(self):
        self.g['local_execution']['trial']['costs']['quartz']=1
        with self.assertRaises(ValueError):self.valid()
        self.g['local_execution']['trial']['costs']['quartz']=0
        self.g['local_execution']['trial']['leaf_limits']={'arbitrary_shell':1}
        with self.assertRaises(ValueError):self.valid()
    def test_apple_ceiling_is_not_consumer_acceptance(self):
        self.amend();self.g['local_execution']['ap_amendment_id']='a';self.g['local_execution']['trial']['costs']['refills']=1
        with patch('execution_trial.RESOURCE_REFILL_SCHEMA',None,create=True):
            with self.assertRaisesRegex(ValueError,'consumer_contract_missing'):self.valid()
    def test_native_host_consumer_required_and_encoding_exact(self):
        self.g['device_config']['capture_encoding']='adb_raw_rgba_v1'
        with patch('task_owner_host.LOCAL_T1_SCOPE_SCHEMA',None,create=True):
            with self.assertRaisesRegex(ValueError,'consumer_missing'):validate_scope(self.s,self.t['task_id'],self.g)
        with patch('task_owner_host.LOCAL_T1_SCOPE_SCHEMA','automata-supervised-t1-local-1',create=True):
            validate_scope(self.s,self.t['task_id'],self.g)
            self.g['device_config']['capture_encoding']='raw_rgba_v1'
            with self.assertRaisesRegex(ValueError,'encoding_invalid'):validate_scope(self.s,self.t['task_id'],self.g)
    def test_public_progress_unknown_not_prediction(self):
        progress=self.s.task_status(self.t['task_id'])['progress']
        self.assertIsNone(progress['temporary_support_policy']);self.assertIsNone(progress['player_entry_declaration'])
        self.assertIn('quest_attempt_id',progress['public_state_binding'])

    @patch('task_owner_host.LOCAL_T1_SCOPE_SCHEMA','automata-supervised-t1-local-1',create=True)
    def test_exact_native_encoding_only_and_old_encodings_preserved(self):
        for value in ('adb_png','adb_raw_rgba_v1','adb_raw_gzip_v1','mumu_native_rgba_v1'):
            self.g['device_config']['capture_encoding']=value
            validate_scope(self.s,self.t['task_id'],self.g)
            self.assertEqual(self.g['device_config']['capture_encoding'],value)
        for value in ('native_rgba_v1','mumu_native_raw_lossless_png','auto','fallback','mumu_native_rgba'):
            self.g['device_config']['capture_encoding']=value
            with self.subTest(value=value),self.assertRaisesRegex(ValueError,'encoding_invalid'):
                validate_scope(self.s,self.t['task_id'],self.g)

if __name__=='__main__':unittest.main()
