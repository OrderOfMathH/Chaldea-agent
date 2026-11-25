"""02 shared contract tests. Offline fixtures never authorize game inputs."""
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import tempfile
import unittest

from turn_plan import new_plan,make_group,save_plan,load_plan,validate,review_plan,migrate_with_report,preview_turn,retry_for_turn
from script_input import digest,analyze,apply_review,confirm_imported_draft,import_confirmation_valid
from execution_handoff import build_request,preflight,write_request,read_request,offline_review
from execution_contract import contract_text
from plan_semantics import PlanValidationError,transition
from party_loadout import FIELDS
from card_rules import match_groups,evaluate_result

ROOT=Path(__file__).parent
BASE=ROOT/'plans/alice-max-t1-test-1.0.json'
FROZEN='d78d065d224f5e471be220a6a82ef05586fab8a840c9cf80461e35b2b4fc3b38'


def fixture():
    p=new_plan(3);p['title']='OFFLINE 02 four-member / three-turn semantic fixture'
    p['party']=p['party'][:4]
    for i,m in enumerate(p['party']):
        m.update(display_name=['前卫','辅助','输出','后备'][i],is_support=i==1,
                 data_ref=dict(provider='offline_fixture',svt_id=100+i))
    p['support_conditions']={k:dict(mode='any',value=None) for k,_,_ in FIELDS}
    p['support_conditions'].update(skill1=dict(mode='eq',value=10),skill2=dict(mode='eq',value=10),
        skill3=dict(mode='eq',value=10),craft_essence_id=dict(mode='eq',value=9402100),mlb=dict(mode='eq',value=True))
    p['quest_reentry']=dict(enabled=True,quest_identity='OFFLINE-NOT-A-REAL-QUEST',region='JP',
        max_reentries=None,max_support_refreshes=None,timeout_ms=180000)
    p['execution_scope']=dict(first_turn=1,last_turn=3,on_success='stop')
    for i,t in enumerate(p['turns']):
        t.update(wave=1 if i<2 else 2,battle_turn=[1,2,1][i])
        t['editor_rules']=dict(success='下一回合' if i<2 else '停止',unknown='暂停核对')
        t['result_requirements']=dict(require_break=False,break_target=None)
        g=make_group('member3','BB' if i==0 else 'AA')
        g['attack_sequence']=[dict(card_kind='np',owner_ref='member1')]+[
            dict(card_kind='normal',owner_ref='member3',color=c,require_critical=bool(n==0))
            for n,c in enumerate(g['gate_order'])]
        t['groups']=[g]
    p['turns'][0]['regular_actions']=[dict(action_id='first-main',kind='skill',actor_ref='member1',skill=1,target_ref='member3')]
    p['turns'][0]['sl_actions']=[dict(action_id='first-sl',kind='skill',actor_ref='member1',skill=2,target_ref=None)]
    p['turns'][1]['regular_actions']=[dict(action_id='second-swap',kind='swap',out_ref='member2',in_ref='member4')]
    validate(p);return p


class ContractReviewTests(unittest.TestCase):
    def test_frozen_baseline_semantics_stop_and_ui_template_independence(self):
        raw=BASE.read_bytes();self.assertEqual(hashlib.sha256(raw).hexdigest(),FROZEN)
        p=load_plan(BASE);before=deepcopy(p);r=review_plan(p)
        self.assertTrue(r['draft_saveable']);self.assertTrue(r['configuration_complete'])
        self.assertEqual(r['turns'][0]['transition']['on_success'],'stop')
        self.assertEqual(r['field_match']['status'],'not_observed')
        self.assertEqual(r['execution_scope']['status'],'not_authorized')
        self.assertFalse(r['execution_eligible']);self.assertEqual(p,before)
        migrated=migrate_with_report(p);self.assertFalse(migrated['changed']);self.assertEqual(migrated['plan'],p)
        with tempfile.TemporaryDirectory() as d:
            f=Path(d)/'copy.json';save_plan(p,f);self.assertEqual(f.read_bytes(),raw)

    def test_multiturn_different_party_np_sequence_priority_and_scope(self):
        p=fixture();before=deepcopy(p)
        r=review_plan(p,allowed_scope=dict(first_turn=1,last_turn=3,plan_sha256=digest(p)))
        self.assertTrue(r['configuration_complete']);self.assertTrue(r['draft_saveable'])
        self.assertEqual([(t['ordinal'],t['wave'],t['battle_turn']) for t in r['turns']],[(1,1,1),(2,1,2),(3,2,1)])
        self.assertEqual([t['transition']['on_success'] for t in r['turns']],['next_turn','next_turn','stop'])
        self.assertEqual(r['turns'][0]['transition']['next_turn_id'],p['turns'][1]['turn_id'])
        self.assertEqual(r['executor_support']['status'],'blocked')
        self.assertEqual(r['execution_scope']['status'],'bound_range_only')
        request=build_request(p,dict(first_turn=2,last_turn=3))
        result=preflight(request,None,0);self.assertIn('当前回合不在本次交接范围内',result['blockers'])
        with tempfile.TemporaryDirectory() as d:
            path=write_request(request,d);self.assertEqual(read_request(path)['plan'],p)
        self.assertEqual(p,before)

    def test_error_paths_ids_tabs_and_multiple_failures(self):
        p=fixture();a=p['turns'][1]['regular_actions'][0];a['in_ref']='screen_slot_1'
        p['turns'][2]['groups'][0]['attack_sequence'][1]['owner_ref']='missing-member'
        with self.assertRaises(PlanValidationError) as caught:validate(p)
        rows=caught.exception.diagnostics
        swap=next(d for d in rows if d['path']=='turns[1].regular_actions[0].in_ref')
        self.assertEqual((swap['turn_index'],swap['action_id'],swap['tab']),(1,'second-swap','技能顺序'))
        self.assertTrue(any(d['path']=='turns[2].groups[0].attack_sequence[1].owner_ref' for d in rows))
        self.assertFalse(review_plan(p)['draft_saveable'])

    def test_unknown_actions_special_rules_and_conditions_survive_but_block_all_handoffs(self):
        p=fixture();t=p['turns'][0]
        t['regular_actions'].append(dict(action_id='future',kind='future-action',payload={'unknown':[1,2]}))
        t['sl_actions'][0]['editor_special_option']='manual-choice'
        t['result_requirements']['future_hp']={'threshold':100}
        before=deepcopy(p)
        with tempfile.TemporaryDirectory() as d:
            f=Path(d)/'draft.json';save_plan(p,f);self.assertEqual(load_plan(f),p)
        request=build_request(p);r=preflight(request,None)
        self.assertEqual(r['status'],'pause');self.assertFalse(r['device_dispatch'])
        self.assertEqual(r['steps'],[])
        codes={d['code'] for d in request['plan_review']['diagnostics']}
        self.assertTrue({'action_unsupported','special_option_unsupported','result_unsupported'}<=codes)
        contract=offline_review(request);self.assertIn('future-action',contract_text(contract))
        self.assertEqual(p,before)

    def test_empty_vs_unknown_and_no_implicit_success_branch(self):
        p=fixture();p['turns'][0]['regular_actions']=None
        r=review_plan(p);self.assertFalse(r['configuration_complete'])
        self.assertTrue(any(d['path']=='turns[0].regular_actions' for d in r['diagnostics']))
        p['turns'][0]['regular_actions']=[];p['turns'][0].pop('editor_rules')
        self.assertEqual(transition(p,0)['on_success'],'unspecified')
        self.assertTrue(any(d['code']=='success_unspecified' for d in review_plan(p)['diagnostics']))
        p['turns'][-1]['editor_rules']['success']='下一回合'
        self.assertTrue(any(d['code']=='next_turn_missing' for d in review_plan(p)['diagnostics']))

    def test_wave_local_turn_is_not_ordinal_and_scope_is_version_bound(self):
        p=fixture();cards=[dict(slot=i+1,owner='member3',color=c) for i,c in enumerate('AAQBB')]
        self.assertEqual(preview_turn(p,dict(source='manual_annotation',wave=2,turn=1,cards=cards),2)['status'],'available')
        with self.assertRaises(ValueError):preview_turn(p,dict(source='manual_annotation',wave=2,turn=3,cards=cards),2)
        bound=dict(first_turn=1,last_turn=3,plan_sha256=digest(p));p['title']='edited'
        self.assertTrue(any(d['code']=='scope_unbound' for d in review_plan(p,allowed_scope=bound)['diagnostics']))
        request=build_request(p,bound)
        self.assertEqual(request['requested_scope']['plan_sha256'],bound['plan_sha256'])
        self.assertEqual(preflight(request,None)['status'],'pause')
        self.assertTrue(any(d['code']=='scope_unbound' for d in preflight(request,None)['diagnostics']))
        self.assertEqual(review_plan(p,observation={'plan_sha256':'wrong'})['field_match']['status'],'not_verified')

    def test_retry_and_one_way_critical_reuse_existing_core(self):
        p=fixture();t=p['turns'][0];t.pop('editor_rules')
        alt=make_group('member3','AA');alt['attack_sequence']=deepcopy(p['turns'][2]['groups'][0]['attack_sequence']);t['groups'].append(alt)
        cards=[dict(slot=i+1,owner='member3',color=c) for i,c in enumerate('BAABQ')]
        match=preview_turn(p,dict(source='manual_annotation',wave=1,turn=1,cards=cards),0)
        self.assertEqual(match['selected'],t['groups'][0]['group_id'])
        cursor=retry_for_turn(p,0,match)
        cursor.acknowledge('attack','failed');cursor.acknowledge('restore','passed')
        self.assertEqual(cursor.next_action(),('attack',alt['group_id']))
        cursor.acknowledge('attack','failed');cursor.acknowledge('restore','passed')
        self.assertEqual(cursor.next_action(),('skill','first-sl'))
        cursor.acknowledge('skill','passed');self.assertEqual(cursor.sl_count,1)
        self.assertEqual(evaluate_result([True,False],[True,True],False,None,True),'passed')
        self.assertEqual(evaluate_result([True,False],[None,True],False,None,True),'unknown')

    def test_import_is_reviewable_draft_confirmation_is_explicit_and_invalidated(self):
        p=fixture();r=analyze(json.dumps(p),{})
        q=apply_review(r,p);self.assertFalse(import_confirmation_valid(q))
        self.assertFalse(review_plan(q)['configuration_complete'])
        q=confirm_imported_draft(q);self.assertTrue(import_confirmation_valid(q))
        self.assertTrue(review_plan(q)['configuration_complete'])
        q['turns'][0]['groups'][0]['attack_sequence'][1]['require_critical']=False
        self.assertFalse(import_confirmation_valid(q))
        self.assertEqual(preflight(build_request(q),None)['status'],'pause')

    def test_editor05_actual_file_roundtrip_preserves_extensions(self):
        p=load_plan(ROOT/'plans/offline-graphics-demo.json');before=deepcopy(p)
        report=review_plan(p);self.assertTrue(report['draft_saveable'])
        with tempfile.TemporaryDirectory() as d:
            f=Path(d)/'05.json';save_plan(p,f);self.assertEqual(load_plan(f),before)
        self.assertEqual(p,before)

    def test_hp_and_unknown_branch_errors_locate_05_controls_without_dropping_draft(self):
        from plan_semantics import editor_diagnostics
        p=fixture();p['turns'][1]['editor_rules'].update(hp_compare='不高于',hp_value='',hp_target='enemy2',unknown='继续')
        r=review_plan(p);self.assertTrue(r['draft_saveable']);self.assertFalse(r['configuration_complete'])
        hp=next(d for d in r['diagnostics'] if d['path']=='turns[1].editor_rules.hp_value')
        self.assertEqual((hp['control'],hp['tab'],hp['turn_id']),('hp_value','规则与范围',p['turns'][1]['turn_id']))
        self.assertEqual(r['turns'][1]['transition']['on_unknown'],'unsupported')
        self.assertTrue(any(d['index']==1 and d['semantic_layer']=='configuration' for d in editor_diagnostics(p)))

    def test_unknown_recovery_and_unbounded_support_contract_never_relax(self):
        p=fixture();p['recovery']['exhausted']='free_skill'
        r=review_plan(p)
        self.assertTrue(any(d['path']=='recovery.exhausted' for d in r['diagnostics']))
        strict=r['strict_support'];self.assertTrue(strict['conditions']['mlb']['value'])
        request=build_request(p)
        self.assertTrue(request['quest_reentry']['never_relax_support'])
        self.assertIsNone(request['quest_reentry']['settings']['max_reentries'])
        self.assertEqual(preflight(request,None)['status'],'pause')

    def test_duplicate_action_ids_and_bad_json_nodes_have_structured_errors(self):
        p=fixture();p['turns'][1]['regular_actions'][0]['action_id']='first-main'
        self.assertTrue(any(d['code']=='action_identity' for d in review_plan(p)['diagnostics']))
        for bad in [None,[],{'party':{},'turns':[]}]:
            r=review_plan(bad);self.assertFalse(r['draft_saveable'])
        p=fixture();p['turns'][1]=None
        self.assertFalse(review_plan(p)['draft_saveable'])

    def test_explicit_text_wave_turn_and_branches_are_drafts(self):
        p=fixture()
        result=analyze('总回合：3\nT3 Wave2 回合1\n成功：停止\n失败：暂停核对\n未知：暂停核对',{},p)
        self.assertTrue(result['can_apply'],result['errors'])
        applied=apply_review(result,p)
        self.assertEqual(applied['turns'][2]['battle_turn'],1)
        self.assertTrue(applied['script_input']['requires_user_confirmation'])
        self.assertEqual(transition(applied,2)['on_failure'],'pause')

    def test_empty_and_out_of_bound_requested_scope_cannot_authorize(self):
        p=fixture()
        for scope in [{},dict(first_turn=0,last_turn=2),dict(first_turn=1,last_turn=4)]:
            r=review_plan(p,allowed_scope=scope)
            self.assertEqual(r['execution_scope']['status'],'blocked')
            self.assertFalse(r['execution_eligible'])

    def test_future_draft_does_not_hide_selected_scope_completeness(self):
        p=fixture();p['turns'][2]['sl_actions']=None;p['turns'][0]['editor_rules']['success']='停止'
        r=review_plan(p,allowed_scope=dict(first_turn=1,last_turn=1,plan_sha256=digest(p)))
        self.assertFalse(r['configuration_complete'])
        self.assertTrue(r['configuration_complete_within_scope'])
        self.assertFalse(r['execution_eligible'])

    def test_next_turn_at_requested_boundary_is_neither_stop_nor_authorized_advance(self):
        p=fixture();r=review_plan(p,allowed_scope=dict(first_turn=1,last_turn=1,plan_sha256=digest(p)))
        self.assertTrue(any(d['code']=='next_outside_scope' for d in r['diagnostics']))
        self.assertEqual(r['turns'][0]['transition']['on_success'],'next_turn')
        self.assertEqual(r['execution_scope']['status'],'blocked')

    def test_one_member_front_is_observed_identity_not_inferred_initial_slot(self):
        p=new_plan(1);p['party']=p['party'][:1];p['party'][0]['display_name']='Solo'
        p['execution_scope']=dict(first_turn=1,last_turn=1,on_success='stop')
        t=p['turns'][0];t['result_requirements']=dict(require_break=False,break_target=None)
        g=make_group('member1','A');g['attack_sequence']=[dict(card_kind='normal',owner_ref='member1',color='A',require_critical=False) for _ in range(3)]
        t['groups']=[g];req=build_request(p)
        obs=dict(source='manual_annotation',scene='battle_attack_marker',wave=1,turn=1,
                 captured_at_unix=100,plan_sha256=digest(p),front={'member1':2},
                 cards=[dict(slot=i+1,owner='member1',color=c) for i,c in enumerate('AAAQB')])
        r=preflight(req,obs,now=101);self.assertEqual(r['status'],'ready_for_adapter_validation',r['blockers'])
        self.assertEqual([c['observed_card_slot'] for c in r['attack']],[1,2,3])
        self.assertEqual(p['party'][0]['initial_slot'],1);self.assertFalse(r['device_dispatch'])


if __name__=='__main__':unittest.main()
