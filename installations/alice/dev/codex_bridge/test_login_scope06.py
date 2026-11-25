"""Offline notification contract checks; no current task or pixels modified."""
from copy import deepcopy
import unittest
from unittest.mock import patch
import jsonschema
from test_team_normal_entry06 import TeamEntryTests
from test_entry_continuation06 import ContinuationTests
from task_bootstrap import validate_local_execution,write
from task_service import entry_effect_contract
from task_schemas import TEAM_EXECUTION
from legacy import digest

class LoginScopeTests(unittest.TestCase):
    def setUp(self):
        self.f=TeamEntryTests();self.f.setUp();self.addCleanup(self.f.doCleanups)
        self.s=self.f.s;self.t=dict(self.f.t,continuation_parent={'offline':True});self.g=self.f.g
        self.g.update(permission='supervised_team_local');self.g['device_config']['capture_encoding']='mumu_native_rgba_v1'
        local=self.g['local_execution'];local.update(team_edits=[{'kind':'dismiss_login_bonus'}],post_edit_frames=2,stop_at='login_notice_dismissed_then_observe')
        local['trial'].update(max_inputs=1,leaf_limits={'dismiss_login_bonus':1},initial_scene='login_bonus_popup',stop_at={'kind':'after_effect','action_ref':'dismiss_login_bonus'})
        local['trial']['costs']['entries']=0;local['entry']['allow_apples']=False
    def check(self):return validate_local_execution(self.s,self.t,self.g)
    def test_exact_free_notice_scope_and_schema(self):
        self.assertTrue(self.check()['valid']);jsonschema.validate(self.g['local_execution'],TEAM_EXECUTION)
    def test_scope_rejects_second_input_resource_or_other_leaf(self):
        original=deepcopy(self.g)
        changes=[('input',2),('cost',1),('leaf','recovery_continue'),('encoding','adb_raw_gzip_v1'),('scene','team_confirmation')]
        for key,value in changes:
            self.g=deepcopy(original);l=self.g['local_execution']
            if key=='input':l['trial']['max_inputs']=value
            elif key=='cost':l['trial']['costs']['ap']=value
            elif key=='leaf':l['trial']['leaf_limits']={value:1}
            elif key=='encoding':self.g['device_config']['capture_encoding']=value
            else:l['trial']['initial_scene']=value
            with self.subTest(key=key),self.assertRaises(ValueError):self.check()
    def test_login_interruption_requires_returned_confirmation(self):
        for role,status in [('team_swap_slots','awaiting_effect'),('team_confirm_formation','uncertain')]:
            with self.assertRaises(ValueError):entry_effect_contract(dict(kind=role,dispatch_state=status),'login_interruption')

class LoginContinuationTests(unittest.TestCase):
    def setUp(self):
        self.f=ContinuationTests();self.f.setUp();self.addCleanup(self.f.doCleanups);f=self.f
        f.pending.update(kind='team_confirm_formation',after_scene='team_confirmation',next_phase='team')
        write(f.entry_folder/'state.json',f.entry)
        f.request=lambda:f.s.request_entry_effect_reconciliation(f.parent,'effect-1',f.pending['action_id'],digest(f.pending),'offline','synthetic-authority',review_kind='login_interruption')
        self.r=f.commit_fixture();self.r.update(outcome='login_interruption_verified')
        self.r['evidence'].update(source='owned_verified_login_interruption',review_sha256='offline-login-review')
        self.r['verified_checkpoint']['entry_state'].update(phase='entry_interrupted',interrupted_pending=deepcopy(f.pending),interruption=dict(kind='cumulative_login_bonus',review_sha256='offline-login-review',formation_effect_verified=False,input_retry_allowed=False))
        self.save()
    def save(self):
        f=self.f
        with f.b.store.transaction() as db:
            st=f.b.store.state(db);st['entry_effect_reconciliations']['effect-1']=self.r;f.b.store.save(db,st)
    def test_checkpoint_preserves_old_ticket_STOP_and_generation(self):
        f=self.f;before=f.b.get_state()
        with patch.object(f.s.executor,'start_entry_continuation',side_effect=f.initializer_fixture):
            r=f.create();self.assertTrue(r['task_created']);self.assertEqual(r['target_task_id'],f.create()['target_task_id'])
        after=f.s._bridge(r['target_task_id']).get_state()
        for key in ('session_id','quest_attempt_id','cursor','used_actions','party_generation','card_generation','game_actions'):self.assertEqual(before[key],after[key])
        self.assertTrue(f.b.store.stop_file.exists())
        with self.assertRaisesRegex(ValueError,'review_kind_conflict'):
            f.s.request_entry_effect_reconciliation(f.parent,'effect-1',f.pending['action_id'],digest(f.pending),'offline','synthetic-authority')
    def test_missing_old_ticket_or_fake_team_effect_rejected(self):
        original=deepcopy(self.r)
        for change in ('missing','outcome'):
            self.r=deepcopy(original)
            if change=='missing':self.r['verified_checkpoint']['entry_state'].pop('interrupted_pending')
            else:self.r['outcome']='team_preparation_verified'
            self.save()
            with self.assertRaises(ValueError):self.f.create()

if __name__=='__main__':unittest.main()
