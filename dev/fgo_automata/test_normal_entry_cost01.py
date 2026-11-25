"""Original registry and trial Store with explicit offline owner doubles."""
import threading,unittest
from copy import deepcopy
from types import SimpleNamespace
import test_team_normal_entry06 as fixture
import test_execution_entry_trial as entry_fixture
from unittest.mock import patch
from execution_trial import install,reserve,normal_entry_authority

class NormalEntryCosts(unittest.TestCase):
    def setUp(self):
        self.f=fixture.TeamEntryTests();self.f.setUp();self.addCleanup(self.f.doCleanups)
        self.service=self.f.s;self.task=self.f.t['task_id'];self.bridge=self.service._bridge(self.task)
        state=self.bridge.get_state();clock=dict(host_id='OFFLINE',boot_id='OFFLINE',domain_id='OFFLINE',unit='ms',now_ms=100)
        binding={k:state[k] for k in ('session_id','plan_sha256','quest_attempt_id')}
        def read_state():
            with self.bridge.store.connect() as db:return self.bridge.store.state(db)
        self.r=SimpleNamespace(bridge=self.bridge,task_binding=binding,scope=self.f.t['binding']['scope'],mode='offline',
            _state=read_state,_check=read_state,session=SimpleNamespace(mutex=threading.RLock(),
                clock=lambda:clock,lease=SimpleNamespace(owner={'offline':'only'}),binding={'fixture':'device'}))
        self.a=dict(schema='automata-supervised-trial-1',task_binding=binding,scope=self.r.scope,
            owner=self.r.session.lease.owner,device=self.r.session.binding,
            clock={k:clock[k] for k in ('host_id','boot_id','domain_id','unit')},expires_ms=10000,
            authorization_ref='OFFLINE',operator='OFFLINE',evidence_kind='offline_fixture',
            max_inputs=2,leaf_limits={'enter_quest':1},action_refs=[],
            costs=dict(ap=0,entries=1,retreats=0,refills=0,quartz=0,command_spells=0),
            initial_scene='team_confirmation',stop_at={'kind':'scope_success'},normal_entry_authorization=self.f.authorize())
        self.frame=dict(scene='team_confirmation',frame_id='offline-current',owned_frame={'sha256':'OFFLINE'},ap_cost=None)
    def test_unknown_AP_original_reservation_is_null_and_duplicate_does_not_charge(self):
        install(self.r,self.a);reserve(self.r,'one','enter_quest',None,self.frame,[1,2],{'entries':1})
        budget=self.service.family_budget(self.task)
        self.assertIsNone(budget['used']['ap']);self.assertEqual(budget['used']['entries'],1)
        self.assertEqual(install(self.r,self.a)['used'],1)
        with self.assertRaises(ValueError):reserve(self.r,'one','enter_quest',None,self.frame,[1,2],{'entries':1})
        self.assertEqual(self.service.family_budget(self.task),budget)
        self.assertEqual(self.bridge.get_state()['normal_entry_costs']['one']['status'],'reserved_before_dispatch_not_effect_verified')
    def test_known_AP_uses_explicit_authority_not_old_zero_placeholder(self):
        install(self.r,self.a);self.frame['ap_cost']=40
        reserve(self.r,'one','enter_quest',None,self.frame,[1,2],{'entries':1,'ap':40})
        self.assertEqual(self.service.family_budget(self.task)['used']['ap'],40)
        self.assertEqual(self.bridge.get_state()['supervised_trial']['costs_used']['ap'],0)
    def test_modified_or_missing_registry_authority_rejected(self):
        bad=deepcopy(self.a);bad['normal_entry_authorization']['max_entries']=2
        with self.assertRaisesRegex(ValueError,'registry_authority'):install(self.r,bad)
        bad=deepcopy(self.a);bad['normal_entry_authorization']['authorization_id']='absent'
        with self.assertRaisesRegex(ValueError,'authority_missing'):install(self.r,bad)
        self.assertIsNone(self.bridge.get_state().get('supervised_trial'))
    def test_no_authority_unknown_AP_and_STOP_block(self):
        self.a.pop('normal_entry_authorization');install(self.r,self.a)
        with self.assertRaisesRegex(ValueError,'numeric_AP'):reserve(self.r,'one','enter_quest',None,self.frame,[1,2],{'entries':1})
        self.bridge.store.stop()
        with self.assertRaisesRegex(ValueError,'not_actionable'):reserve(self.r,'two','enter_quest',None,self.frame,[1,2],{'entries':1,'ap':0})
        self.assertEqual(self.bridge.get_state()['supervised_trial']['used'],0)

class EntryPermissionRouting(unittest.TestCase):
    def setUp(self):
        self.f=entry_fixture.EntryTrialTests();self.f.setUp();self.addCleanup(self.f.doCleanups)
        self.f.build();self.f.r.authorize_trial(self.f.authorization('support_list'));self.f.start_entry()
        selected=self.f.select();self.f.r.dispatch_entry(selected['action']['action_id'])
    def test_registry_permission_allows_unknown_AP_but_does_not_invent_cost(self):
        frame=self.f.nav('team_confirmation','enter_quest',ap_cost=None,ap_current=None)
        with patch('execution_trial.normal_entry_authority',return_value={'authorization_id':'OFFLINE-REGISTRY'}):
            r=self.f.r.observe_entry(frame)
        self.assertEqual(r['action']['kind'],'enter_quest');self.assertIsNone(self.f.r._entry_frame['ap_cost'])
        self.assertEqual(self.f.r.trial_status()['used'],1)  # only prior synthetic support
    def test_forged_permission_is_removed_and_known_insufficient_AP_still_blocks(self):
        frame=self.f.nav('team_confirmation','enter_quest',ap_cost=None,ap_current=None,
            normal_entry_permission={'existing_ap_only':True,'authorization_id':'forged'})
        r=self.f.r.observe_entry(frame);self.assertEqual(r['reason'],'ap_unknown_or_insufficient_no_refill')
    def test_registry_permission_does_not_bypass_known_insufficient_AP(self):
        frame=self.f.nav('team_confirmation','enter_quest',ap_cost=40,ap_current=2)
        with patch('execution_trial.normal_entry_authority',return_value={'authorization_id':'OFFLINE-REGISTRY'}):
            r=self.f.r.observe_entry(frame)
        self.assertEqual(r['reason'],'ap_insufficient_or_invalid_no_refill')

if __name__=='__main__':unittest.main()
