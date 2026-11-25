"""Local support contract only. No DeviceSession, observation or game calls."""
from copy import deepcopy
import unittest
from types import SimpleNamespace
from unittest.mock import patch
import jsonschema
from task_bootstrap import validate_scope,validate_local_execution,prepare_local_grants
from task_schemas import OWNER_SCOPE
from test_local_scope06 import ScopeTests


class SupportScopeTests(unittest.TestCase):
    def setUp(self):
        self.f=ScopeTests();self.f.setUp();self.addCleanup(self.f.doCleanups)
        self.s,self.t,self.g=self.f.s,self.f.t,deepcopy(self.f.g)
        self.g.update(permission='supervised_support_local',max_frames=20)
        local=self.g['local_execution'];local.update(stop_at='support_selected_then_observe_team',post_select_frames=2)
        local['trial'].update(leaf_limits=dict(support_details=1,select_support=1),stop_at=dict(kind='after_effect',action_ref='select_support'))
        local['entry']['allow_apples']=False
    def valid(self):return validate_local_execution(self.s,self.t,self.g)
    def test_partial_marker_independent_of_full_T1(self):
        with patch('task_owner_host.LOCAL_T1_SCOPE_SCHEMA',None,create=True),patch('task_owner_host.LOCAL_SUPPORT_SCOPE_SCHEMA','automata-supervised-support-local-1',create=True):
            validate_scope(self.s,self.t['task_id'],self.g);jsonschema.validate(self.g,OWNER_SCOPE)
        with patch('task_owner_host.LOCAL_T1_SCOPE_SCHEMA','automata-supervised-t1-local-1',create=True),patch('task_owner_host.LOCAL_SUPPORT_SCOPE_SCHEMA',None,create=True):
            with self.assertRaisesRegex(ValueError,'support_scope_consumer_missing'):validate_scope(self.s,self.t['task_id'],self.g)
    def test_support_leaf_whitelist_and_no_repeat_selection(self):
        for leaf,value in [('enter_quest',1),('skill',1),('attack_open',1),('recovery_continue',1),('select_support',2)]:
            g=deepcopy(self.g);g['local_execution']['trial']['leaf_limits'][leaf]=value
            with self.assertRaises(ValueError):validate_local_execution(self.s,self.t,g)
    def test_forbid_lifecycle_and_all_resource_costs(self):
        for name in ('ap','entries','retreats','refills','quartz','command_spells'):
            g=deepcopy(self.g);g['local_execution']['trial']['costs'][name]=1
            with self.assertRaises(ValueError):validate_local_execution(self.s,self.t,g)
        for name in ('close','launch'):
            g=deepcopy(self.g);g['local_execution']['lifecycle'][name]=1
            with self.assertRaisesRegex(ValueError,'no_entry_lifecycle'):validate_local_execution(self.s,self.t,g)
    def test_exact_stop_and_natural_post_frame_limits(self):
        for n in (0,4,True,21):
            g=deepcopy(self.g);g['local_execution']['post_select_frames']=n
            with self.assertRaises(ValueError):validate_local_execution(self.s,self.t,g)
        self.g['local_execution']['trial']['stop_at']={'kind':'scope_success'}
        with self.assertRaisesRegex(ValueError,'select_effect_stop'):self.valid()
    def test_max_90_seconds_and_60_frames(self):
        with patch('task_owner_host.LOCAL_SUPPORT_SCOPE_SCHEMA','automata-supervised-support-local-1',create=True):
            self.g['expires']['now_ms']=self.g['issued']['now_ms']+90000
            validate_scope(self.s,self.t['task_id'],self.g)
            self.g['expires']['now_ms']+=1
            with self.assertRaisesRegex(ValueError,'unbounded'):validate_scope(self.s,self.t['task_id'],self.g)
            self.g['expires']['now_ms']-=1;self.g['max_frames']=61
            with self.assertRaisesRegex(ValueError,'frames'):validate_scope(self.s,self.t['task_id'],self.g)
    def test_ST0P_and_original_scope_rechecked(self):
        self.s.stop_task(self.t['task_id'])
        with self.assertRaisesRegex(ValueError,'stopped'):validate_scope(self.s,self.t['task_id'],self.g)
    def test_full_T1_scope_remains_separate(self):
        validate_local_execution(self.s,self.t,self.f.g)
        g=deepcopy(self.g);g['local_execution']['stop_at']='T1_success_then_observe_T2_no_input'
        with self.assertRaisesRegex(ValueError,'support_stop'):validate_local_execution(self.s,self.t,g)
    def test_prepare_partial_has_no_lifecycle_grant(self):
        bridge=self.s._bridge(self.t['task_id'])
        with bridge.store.connect() as db:state=bridge.store.state(db)
        # Explicit contract substitute; no DeviceSession is constructed/connected.
        runtime=SimpleNamespace(bridge=bridge,scope=self.t['binding']['scope'],mode='offline',
            task_binding={k:state[k] for k in ('session_id','plan_sha256','quest_attempt_id')},_check=lambda:state,
            session=SimpleNamespace(clock=self.f.f.c.now,lease=SimpleNamespace(owner={'offline_owner':'fixture'}),binding={'offline_device':'fixture'}))
        with patch('task_owner_host.LOCAL_SUPPORT_SCOPE_SCHEMA','automata-supervised-support-local-1',create=True):
            grants=prepare_local_grants(self.s,self.t['task_id'],runtime,self.g)
        self.assertIsNone(grants['lifecycle']);self.assertFalse(grants['enter_quest_allowed'])
        self.assertFalse(grants['remote_t1_call_allowed']);self.assertEqual(grants['post_select_frames'],2)
        self.assertEqual(grants['trial']['task_binding'],runtime.task_binding)


if __name__=='__main__':unittest.main()
