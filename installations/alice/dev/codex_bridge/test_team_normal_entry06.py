"""Offline resource/semantic fixtures. No pixels, owner or input acceptance."""
from copy import deepcopy
import unittest
from unittest.mock import patch
import execution_trial
from task_bootstrap import validate_local_execution
from test_task_bootstrap import BootstrapTests,BUDGET


class TeamEntryTests(unittest.TestCase):
    def setUp(self):
        self.f=BootstrapTests();self.f.setUp();self.addCleanup(self.f.doCleanups)
        self.s=self.f.service;self.t=self.f.trial(budget=dict(BUDGET,entries=2));_,self.g=self.f.grant(self.t)
        self.g.update(permission='supervised_t1_local',max_frames=20)
        self.g['local_execution']=dict(trial=dict(max_inputs=10,leaf_limits={'enter_quest':1},
            costs=dict(ap=0,entries=1,retreats=0,refills=0,quartz=0,command_spells=0),action_refs=[],initial_scene='team_confirmation',stop_at={'kind':'scope_success'}),
            lifecycle=dict(close=0,launch=0,failure_branch='either',stop_at='reconciled'),
            entry=dict(quest_label='player',entry_mode='player_selected_initial',region='JP',allow_apples=True),
            temporary_support=dict(servant_id=205400,other_conditions='any'),ap_amendment_id=None,stop_at='T1_success_then_observe_T2_no_input')
    def authorize(self):return self.s.authorize_normal_quest_entry(self.t['task_id'],'normal-1',1,'offline','test-authority')
    def reserve_fixture(self,amount):
        b=self.s._bridge(self.t['task_id'])
        with b.store.transaction() as db:
            st=b.store.state(db);st['normal_entry_costs']={'entry-action':dict(schema='automata-normal-entry-cost01-1',action_id='entry-action',authorization_id='normal-1',actual_ap_cost=amount,evidence_kind='offline_fixture')};b.store.save(db,st)
            b.store.event(db,'trial_leaf_reserved',request_id='entry-action',receipt={'role':'enter_quest'},costs={'entries':1})
    def test_normal_entry_authority_is_bounded_idempotent_not_budget_reset(self):
        a=self.authorize();self.assertEqual(a,self.authorize());self.assertTrue(a['ap_cost_may_be_unknown'])
        self.assertEqual(self.s.task_status(self.t['task_id'])['frozen_budget']['ap'],0)
        with self.assertRaises(ValueError):self.s.authorize_normal_quest_entry(self.t['task_id'],'normal-1',2,'offline','test-authority')
    def test_unknown_cost_is_null_and_later_known_charge_not_zero(self):
        self.authorize();self.reserve_fixture(None);view=self.s.family_budget(self.t['task_id'])
        self.assertIsNone(view['used']['ap']);self.assertIsNone(view['remaining']['ap']);self.assertEqual(view['used']['entries'],1)
        b=self.s._bridge(self.t['task_id'])
        with b.store.transaction() as db:
            st=b.store.state(db);st['normal_entry_costs']['entry-action']['actual_ap_cost']=40;b.store.save(db,st)
        self.assertEqual(self.s.family_budget(self.t['task_id'])['used']['ap'],40)
    def test_entry_reservation_missing_cost_receipt_keeps_unknown(self):
        b=self.s._bridge(self.t['task_id'])
        with b.store.transaction() as db:b.store.event(db,'trial_leaf_reserved',request_id='no-cost-receipt',receipt={'role':'enter_quest'},costs={'entries':1})
        self.assertIsNone(self.s.family_budget(self.t['task_id'])['used']['ap'])
    def test_normal_scope_requires_actual_01_consumer(self):
        self.authorize();self.g['local_execution']['normal_entry']={'authorization_id':'normal-1'}
        with patch('execution_trial.NORMAL_ENTRY_COST_SCHEMA',None,create=True):
            with self.assertRaisesRegex(ValueError,'cost_consumer_missing'):validate_local_execution(self.s,self.t,self.g)
        with patch('execution_trial.NORMAL_ENTRY_COST_SCHEMA','automata-normal-entry-cost01-1',create=True):
            validate_local_execution(self.s,self.t,self.g)
    def test_team_scope_only_one_1_2_swap_on_verified_continuation(self):
        self.g['permission']='supervised_team_local';local=self.g['local_execution']
        local.update(stop_at='team_layout_corrected_then_observe',team_edits=[dict(kind='swap_slots',slots=[1,2])],post_edit_frames=2)
        local['trial'].update(leaf_limits={'team_fixture_confirm':1},initial_scene='team_formation_configuration',stop_at={'kind':'after_effect','action_ref':'team_fixture_confirm'})
        local['trial']['costs']['entries']=0;local['entry']['allow_apples']=False
        with patch('execution_trial.TEAM_EDIT_LEAVES',('team_fixture_confirm',),create=True),patch('execution_trial.LEAVES',execution_trial.LEAVES+('team_fixture_confirm',)):
            with self.assertRaisesRegex(ValueError,'verified_entry_continuation'):validate_local_execution(self.s,self.t,self.g)
            fixture_task=dict(self.t,continuation_parent={'test_only':True});validate_local_execution(self.s,fixture_task,self.g)
            local['team_edits'][0]['slots']=[1,4]
            with self.assertRaisesRegex(ValueError,'slot_1_2'):validate_local_execution(self.s,fixture_task,self.g)
    def test_team_preparation_is_not_battle_master_menu(self):
        self.g['permission']='supervised_team_local';local=self.g['local_execution']
        local.update(stop_at='team_preparation_opened_then_observe',team_edits=[{'kind':'team_change_formation'}],post_edit_frames=2)
        local['trial'].update(leaf_limits={'team_change_formation':1},stop_at={'kind':'after_effect','action_ref':'team_change_formation'})
        local['trial']['costs']['entries']=0;local['entry']['allow_apples']=False
        fixture_task=dict(self.t,continuation_parent={'test_only':True})
        with patch('execution_trial.TEAM_PREPARATION_LEAVES',('team_change_formation','team_open_master_equipment'),create=True),patch('execution_trial.LEAVES',execution_trial.LEAVES+('team_change_formation','team_open_master_equipment')):
            validate_local_execution(self.s,fixture_task,self.g)
            local['trial']['leaf_limits']={'master_menu':1}
            with self.assertRaises(ValueError):validate_local_execution(self.s,fixture_task,self.g)


if __name__=='__main__':unittest.main()
