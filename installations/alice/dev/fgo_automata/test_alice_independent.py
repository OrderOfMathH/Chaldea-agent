"""Saved-plan protection/persistence/semantic review only; no device tests."""
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT=Path(__file__).parent
sys.path.insert(0,str(ROOT.parents[1]))
from tools.prepare_alice_t1 import derive,prepare,BASE,FROZEN,IDENT
from turn_plan import save_plan,save_reviewed_plan,load_plan,review_plan,migrate_with_report,new_plan
from script_input import digest,confirm_imported_draft,import_confirmation_valid
from plan_readiness import saved_review_columns
from execution_owned_runtime import capabilities


class AliceIndependentTests(unittest.TestCase):
    def test_frozen_source_only_metadata_diff_and_stable_child_ids(self):
        source,p=derive();self.assertEqual(hashlib.sha256(BASE.read_bytes()).hexdigest(),FROZEN)
        self.assertEqual(p['plan_id'],IDENT);self.assertEqual(p['revision'],1)
        q=deepcopy(p);q.update(plan_id=source['plan_id'],title=source['title']);self.assertEqual(q,source)
        self.assertEqual(len(p['turns'][0]['regular_actions']),10)
        self.assertNotIn('enemy_targets',p);self.assertNotIn('status_rules',p)

    def test_original_write_guard_through_both_save_apis(self):
        source,p=derive();before=BASE.read_bytes()
        for value in (source,p):
            with self.assertRaisesRegex(ValueError,'只读'):save_plan(value,BASE)
        with self.assertRaises(ValueError):save_reviewed_plan(source,BASE)
        self.assertEqual(BASE.read_bytes(),before)

    def test_copy_roundtrip_provenance_and_pending_trial_without_live_calls(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'copy.json';out=Path(d)/'reports'
            with patch('subprocess.Popen',side_effect=AssertionError('no process launch')),patch('socket.create_connection',side_effect=AssertionError('no network')),patch('device_session.DeviceSession',side_effect=AssertionError('no owner')):
                r,proof=prepare(path,out)
            p=load_plan(path);source,expected=derive();self.assertEqual(p,expected)
            self.assertTrue(proof['source_untouched']);self.assertTrue(proof['confirmed_semantics_equal'])
            self.assertEqual(r['semantic_sha256'],digest(p));self.assertEqual(r['file_sha256'],hashlib.sha256(path.read_bytes()).hexdigest())
            self.assertTrue(r['roundtrip_equal']);self.assertFalse(r['execution_preflight']['production_ready'])
            self.assertEqual(r['observation_preflight']['status'],'pause')
            self.assertEqual(r['action_tables'][0][0]['action']['action_id'],p['turns'][0]['regular_actions'][0]['action_id'])
            proposal=json.loads((out/'trial-scope-proposal.json').read_text(encoding='utf-8'))
            self.assertIsNone(proposal['accepted_trial_limits']);self.assertFalse(proposal['game_authorization'])
            self.assertEqual(proposal['plan_policy_unchanged'],source['quest_reentry'])
            self.assertIsNone(p['quest_reentry']['max_reentries']);self.assertIsNone(p['quest_reentry']['max_support_refreshes'])
            self.assertFalse(migrate_with_report(p)['changed'])

    def test_confirmed_policy_cards_stop_and_observation_separate(self):
        source,p=derive();t=p['turns'][0]
        self.assertEqual([g['gate_order'] for g in t['groups']],['QAB','BAA'])
        self.assertEqual(t['groups'][1]['required_counts'],{'B':1,'A':2})
        self.assertTrue(all(c['card_kind']=='normal' and c['require_critical'] is True for g in t['groups'] for c in g['attack_sequence']))
        self.assertEqual([(a['actor_ref'],a['skill']) for a in t['sl_actions']],[('member2',3),('member3',2)])
        self.assertEqual(p['support_conditions'],source['support_conditions']);self.assertEqual(p['mystic_code']['id'],210)
        report=review_plan(p);self.assertTrue(report['configuration_complete']);self.assertEqual(report['turns'][0]['transition']['on_success'],'stop')
        post=saved_review_columns(p,report,capabilities())['post_stop_observation']
        self.assertEqual(post['expected_member_refs'],['member4','member2','member3'])
        self.assertFalse(post['required_for_T1_break_or_critical_success']);self.assertFalse(post['death_or_SL_rule_added'])

    def test_pending_paths_actual_fields_action_ids_and_columns(self):
        _,p=derive();ds=review_plan(p)['diagnostics'];paths={d['path'] for d in ds}
        self.assertTrue({'scenario_review.status','scenario_review.boss_screen_target','execution_scope.adapter_enforcement',
            'quest_reentry.quest_identity','party[0].recognition_ref','party[0].data_ref.combat_ascension',
            'party[0].data_ref.skill_selection_status','turns[0].result_requirements.break_target'}<=paths)
        for key in ('regular_actions','sl_actions'):
            for i,a in enumerate(p['turns'][0][key]):
                if a['kind']=='skill':
                    row=next(d for d in ds if d['path']=='turns[0].%s[%d].target_ref'%(key,i))
                    self.assertEqual(row['action_id'],a['action_id']);self.assertEqual(row['turn_id'],p['turns'][0]['turn_id']);self.assertEqual(row['layer'],'field_match')
        self.assertFalse(any(d['path']=='executable' for d in ds))
        cols=saved_review_columns(p,review_plan(p),capabilities())
        self.assertEqual(cols['player_configuration']['status'],'confirmed_as_recorded')
        self.assertEqual(cols['current_scene']['status'],'unknown')
        self.assertFalse(cols['unmeasured']['fields']['production_ready'])
        self.assertNotIn('v3_failure_close',cols['code_unsupported']['features']);self.assertFalse(cols['storage_marker']['blocks_draft_save'])

    def test_capability_updates_do_not_rewrite_policy_or_claim_live_acceptance(self):
        _,p=derive();before=deepcopy(p);review=review_plan(p)
        unsupported=dict(unsupported=['v2_attack_dispatch','runtime_NP_track','v3_failure_close'],
                         production_ready=False,input_accepted=False,lifecycle_accepted=False)
        supported=dict(unsupported=[],production_ready=False,input_accepted=False,lifecycle_accepted=False,
                       v2_effect_check='atomic_original_cursor_commit')
        old=saved_review_columns(p,review,unsupported)
        new=saved_review_columns(p,review,supported)
        self.assertEqual(old['code_unsupported']['features'],['v2_attack_dispatch'])
        self.assertEqual(new['code_unsupported']['features'],[])
        for columns in (old,new):
            self.assertEqual(columns['current_scene']['status'],'unknown')
            self.assertIsNone(columns['current_scene']['evidence'])
            self.assertFalse(columns['unmeasured']['fields']['production_ready'])
            self.assertIsNone(columns['post_stop_observation']['actual'])
        self.assertEqual(new['unmeasured']['fields']['v2_effect_check'],'atomic_original_cursor_commit')
        self.assertEqual(p,before)

    def test_executable_true_rejected_before_write(self):
        _,p=derive();p['executable']=True
        with tempfile.TemporaryDirectory() as d:
            f=Path(d)/'p.json'
            with self.assertRaises(ValueError):save_reviewed_plan(p,f)
            self.assertFalse(f.exists())

    def test_explicit_revision_invalid_edit_and_existing_identity_protection(self):
        _,p=derive()
        with tempfile.TemporaryDirectory() as d:
            f=Path(d)/'p.json';first=save_reviewed_plan(p,f)
            self.assertEqual(save_reviewed_plan(p,f)['file_sha256'],first['file_sha256'])
            q=deepcopy(p);q['title']='新审阅文字'
            with self.assertRaisesRegex(ValueError,'revision'):save_reviewed_plan(q,f)
            q['revision']=2;save_reviewed_plan(q,f);before=f.read_bytes()
            q['turns'][0]['regular_actions'][0]['actor_ref']='missing'
            with self.assertRaises(ValueError):save_reviewed_plan(q,f)
            self.assertEqual(f.read_bytes(),before)
            q=deepcopy(p);q['plan_id']='other'
            with self.assertRaisesRegex(ValueError,'plan_id'):save_reviewed_plan(q,f)

    def test_stale_scope_and_import_confirmation_not_automatically_repaired(self):
        _,p=derive();p['script_input']=dict(requires_user_confirmation=True,source_text='待审增量')
        with tempfile.TemporaryDirectory() as d:
            f=Path(d)/'p.json';r=save_reviewed_plan(p,f,dict(first_turn=1,last_turn=1,plan_sha256='0'*64))
            self.assertFalse(import_confirmation_valid(load_plan(f)))
            self.assertTrue(any(x['code']=='scope_unbound' for x in r['plan_review']['diagnostics']))
            q=confirm_imported_draft(p);q['revision']=2;save_reviewed_plan(q,f)
            self.assertFalse(import_confirmation_valid(load_plan(f)))

    def test_generic_entry_preserves_unknown_editable_draft(self):
        p=new_plan(2);p['turns'][0]['regular_actions']=None;p['future_metadata']={'keep':['unknown']}
        with tempfile.TemporaryDirectory() as d:
            f=Path(d)/'generic.json';r=save_reviewed_plan(p,f)
            self.assertEqual(load_plan(f),p);self.assertTrue(r['plan_review']['draft_saveable'])
            self.assertFalse(r['plan_review']['configuration_complete'])


if __name__=='__main__':unittest.main()
