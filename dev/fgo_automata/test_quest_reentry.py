"""Local semantic replay; no emulator or game input."""
from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest

from support_policy import KEYS, freeze_support, match_support, select_support
from quest_reentry import ReentrySession, contract
from turn_plan import new_plan, make_group, save_plan, load_plan


def fixture_plan(strict=False):
    p=new_plan(1)
    p['title']='SYNTHETIC retreat/reentry fixture, not game instructions'
    p['party']=[dict(party_member_id='member%d'%i,display_name='fixture%d'%i,initial_slot=i,
        is_support=i==2,data_ref=dict(svt_id=100000+i,region='JP')) for i in range(1,4)]
    p['support_conditions']={key:dict(mode='any',value=None) for key in KEYS}
    if strict:
        for key,value in [('servant_id',100002),('craft_essence_id',200001),('mlb',True)]:
            p['support_conditions'][key]=dict(mode='eq',value=value)
        p['support_conditions']['skill2']=dict(mode='min',value=10)
    p['quest_reentry']=dict(enabled=True,quest_identity='fixture-quest-not-real',region='JP',
        max_reentries=1,max_support_refreshes=0,timeout_ms=180000)
    g=make_group('member1','BB')
    g['attack_sequence']=[dict(owner_ref='member1',card_kind='normal',color=c,require_critical=False) for c in 'BBA']
    p['turns'][0]['groups']=[g];p['turns'][0]['result_requirements']['require_break']=False
    return p


def row(row_id='good',**changes):
    values=dict(servant_id=100002,craft_essence_id=200001,mlb=True,skill2=10)
    values.update(changes)
    return dict(row_id=row_id,selectable=True,values=values,
        field_evidence_ids={k:'SYNTHETIC-'+k for k in values},
        id_namespaces=dict(servant_id='atlas_svt_id',craft_essence_id='atlas_equip_id'))


class FakeAdapter:
    evidence_kind='test_double'
    capabilities=('back_from_cards','open_battle_menu','choose_retreat','confirm_retreat',
                  'open_same_quest','refresh_support','select_support','enter_quest')
    def __init__(self):self.calls=[];self.fail=False
    def dispatch(self,action):
        self.calls.append(deepcopy(action))
        if self.fail:raise RuntimeError('uncertain test dispatch')
        return dict(scheduled=True,effect_confirmed=False)


class SupportTests(unittest.TestCase):
    def test_all_any_does_not_infer_hidden_conditions(self):
        snap=freeze_support(fixture_plan())
        self.assertEqual(match_support(snap,dict(row_id='any',selectable=True))['status'],'match')
    def test_strict_mlb_skill_and_namespaces(self):
        snap=freeze_support(fixture_plan(True))
        self.assertEqual(match_support(snap,row())['status'],'match')
        for changes in [dict(mlb=False),dict(skill2=9),dict(craft_essence_id=9),dict(servant_id=8)]:
            self.assertEqual(match_support(snap,row(**changes))['status'],'mismatch')
        bad=row();bad['id_namespaces']['servant_id']='bbc_click_code'
        self.assertEqual(match_support(snap,bad)['status'],'unknown')
    def test_missing_false_and_zero_are_not_any(self):
        snap=freeze_support(fixture_plan(True))
        for value in (None,0):self.assertEqual(match_support(snap,row(mlb=value))['status'],'unknown')
        r=row();r['field_evidence_ids'].pop('mlb')
        self.assertEqual(match_support(snap,r)['status'],'unknown')
    def test_unknown_or_future_requirement_not_silently_dropped(self):
        p=fixture_plan();p['support_conditions'].pop('skill1')
        self.assertTrue(freeze_support(p)['blockers'])
        p=fixture_plan();p['support_conditions']['future_requirement']=dict(mode='eq',value='x')
        self.assertEqual(match_support(freeze_support(p),row())['status'],'unknown')
    def test_policy_immutable_and_detects_corruption(self):
        p=fixture_plan(True);s=freeze_support(p)
        p['support_conditions']['skill2']['value']=1
        self.assertEqual(s['conditions']['skill2']['value'],10)
        s['conditions']['skill2']['value']=1
        with self.assertRaises(ValueError):match_support(s,row())


class ReentryTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.plan=fixture_plan(True);self.adapter=FakeAdapter();self.now=1000
        self.context=dict(run_id='SYNTHETIC',quest_attempt_id='old',identity_generation=0)
        self.session=ReentrySession.create(self.plan,self.context,Path(self.temp.name)/'run',self.now)
        self.counter=0
    def frame(self,scene='battle_cards',**extra):
        self.now+=100;self.counter+=1
        f=dict(self.session.state['context'],source='manual_annotation',frame_id='f%d'%self.counter,
            captured_ms=self.now,plan_sha256=self.session.state['contract']['plan_sha256'],
            quest_identity=self.plan['quest_reentry']['quest_identity'],region='JP',scene=scene,wave=1,turn=1,
            cards=[dict(slot=i+1,owner='member1',color=c) for i,c in enumerate('QAAAA')])
        f.update(extra);return f
    def observe(self,scene='battle_cards',**extra):
        f=self.frame(scene,**extra);return self.session.observe(f,self.now)
    def dispatch(self,result):
        return self.session.dispatch_once(result['action']['action_id'],self.adapter,self.now+1)
    def reach_support(self):
        r=self.observe();self.dispatch(r)
        for scene in ('battle_command','battle_menu','retreat_confirmation','quest_list'):
            r=self.observe(scene,dialog_kind='active_quest_retreat');self.dispatch(r)
        return self.observe('support_list',list_generation='list1',support_rows=[row('bad',skill2=1),row()])
    def party(self):
        return [dict(party_member_id=m['party_member_id'],slot=m['initial_slot'],svt_id=m['data_ref']['svt_id']) for m in self.plan['party']]
    def test_complete_reentry_keeps_policy_resets_attempt_and_requires_new_cards(self):
        initial=self.session.state['contract']['support_snapshot']['sha256']
        r=self.reach_support();self.assertEqual(r['action']['target']['row_id'],'good');self.dispatch(r)
        r=self.observe('team_confirmation',selected_support=row(),party=self.party());self.dispatch(r)
        r=self.observe('battle_command',party=self.party())
        self.assertEqual(r['reason'],'reentered_waiting_for_new_attempt_cards')
        self.assertEqual(r['reentry_count'],1);self.assertNotEqual(r['context']['quest_attempt_id'],'old')
        self.assertEqual(r['context']['identity_generation'],1)
        self.assertEqual(r['support_policy_sha256'],initial)
        self.assertEqual(self.session.state['game_dispatch_count'],0)
        self.assertEqual([a['kind'] for a in self.adapter.calls],list(FakeAdapter.capabilities[:5])+['select_support','enter_quest'])
        # Missing cards on the next fresh attempt must respect the same bound.
        self.assertEqual(self.observe()['reason'],'reentry_budget_exhausted')
    def test_available_and_unknown_never_retreat(self):
        cards=[dict(slot=i+1,owner='member1',color=c) for i,c in enumerate('BBAAA')]
        r=self.observe(cards=cards);self.assertIsNone(r['action']);self.assertEqual(r['reason'],'cards_available_no_retreat')
        cards[0]['owner']=None
        self.assertEqual(self.observe(cards=cards)['reason'],'card_identity_or_colour_unknown')
        self.assertEqual(self.adapter.calls,[])
    def test_no_matching_support_never_picks_first(self):
        r=self.reach_support();self.assertEqual(r['action']['kind'],'select_support')
        # Separate run, stop at support with no matching row.
        self.session.state['pending']=None;self.session.state['phase']='support'
        r=self.observe('support_list',list_generation='list2',support_rows=[row('bad',mlb=False)])
        self.assertEqual(r['reason'],'no_matching_support_do_not_relax')
        self.assertEqual(self.session.state['contract']['support_snapshot']['conditions']['mlb']['value'],True)
    def test_selected_support_and_team_rechecked_before_enter(self):
        r=self.reach_support();self.dispatch(r)
        r=self.observe('team_confirmation',selected_support=row(mlb=False),party=self.party())
        self.assertEqual(r['reason'],'selected_support_not_verified')
        self.assertNotIn('enter_quest',[a['kind'] for a in self.adapter.calls])
    def test_wrong_quest_stale_and_old_attempt_do_not_request_action(self):
        for change in (dict(quest_identity='other'),dict(captured_ms=-3000),dict(quest_attempt_id='other'),dict(source='fast_card_candidate')):
            f=self.frame(**change);r=self.session.observe(f,self.now)
            self.assertEqual(r['reason'],'rejected_unbound_or_stale_frame');self.assertIsNone(r['action'])
    def test_ambiguous_dispatch_and_process_restart_do_not_retry(self):
        r=self.observe();self.adapter.fail=True;self.dispatch(r)
        self.session.dispatch_once(r['action']['action_id'],self.adapter,self.now+2)
        self.assertEqual(len(self.adapter.calls),1)
        restored=ReentrySession.load_for_review(self.session.directory)
        self.assertEqual(restored.state['phase'],'paused')
        self.assertEqual(restored.state['pending']['dispatch_state'],'uncertain')
    def test_stop_before_retreat_confirmation_blocks_dispatch(self):
        r=self.observe();self.dispatch(r)
        r=self.observe('battle_command');self.dispatch(r)
        r=self.observe('battle_menu');self.dispatch(r)
        r=self.observe('retreat_confirmation',dialog_kind='active_quest_retreat')
        self.session.stop();self.dispatch(r)
        self.assertNotIn('confirm_retreat',[a['kind'] for a in self.adapter.calls])
    def test_old_preview_and_unaccepted_adapter_never_dispatch(self):
        r=self.observe()
        self.assertEqual(self.session.dispatch_once(r['action']['action_id'],object(),self.now+1)['reason'],'adapter_capability_not_accepted')
        self.assertEqual(self.session.dispatch_once(r['action']['action_id'],self.adapter,self.now+1600)['reason'],'expired_before_dispatch')
        self.assertEqual(self.adapter.calls,[])
    def test_config_roundtrip_and_legacy_optional(self):
        path=Path(self.temp.name)/'plan.json';save_plan(self.plan,path)
        self.assertEqual(load_plan(path),self.plan)
        p=fixture_plan();p.pop('quest_reentry')
        self.assertFalse(contract(p)['settings']['enabled'])
    def test_all_any_complete_replay_still_checks_actual_roster(self):
        p=fixture_plan();p['quest_reentry']['quest_identity']=self.plan['quest_reentry']['quest_identity']
        self.session=ReentrySession.create(p,self.context,Path(self.temp.name)/'any',1000)
        r=self.reach_support();self.assertEqual(r['action']['target']['row_id'],'bad');self.dispatch(r)
        party=self.party();party[1]['svt_id']=999
        r=self.observe('team_confirmation',selected_support=row('bad',skill2=1),party=party)
        self.assertEqual(r['reason'],'team_identity_or_slots_changed')
    def test_refresh_requires_new_generation_and_has_bound(self):
        self.plan['quest_reentry']['max_support_refreshes']=1
        self.session=ReentrySession.create(self.plan,self.context,Path(self.temp.name)/'refresh',1000)
        r=self.reach_support()
        self.session.state['phase']='support';self.session.state['pending']=None
        r=self.observe('support_list',list_generation='old',support_rows=[row('bad',skill2=1)])
        self.assertEqual(r['action']['kind'],'refresh_support');self.dispatch(r)
        r=self.observe('support_list',list_generation='old',support_rows=[row()])
        self.assertEqual(r['reason'],'awaiting_new_support_list_generation')
        r=self.observe('support_list',list_generation='new',support_rows=[row('bad',skill2=1)])
        self.assertEqual(r['reason'],'no_matching_support_do_not_relax')
        self.assertEqual(self.session.state['support_refresh_count'],1)
    def test_unrequested_ap_refill_and_deadline_pause(self):
        r=self.observe();self.dispatch(r)
        self.assertEqual(self.observe('ap_refill')['reason'],'unrequested_or_unknown_screen')
        self.session=ReentrySession.create(self.plan,self.context,Path(self.temp.name)/'deadline',self.now)
        r=self.observe();self.dispatch(r)
        self.now+=180000
        self.assertEqual(self.observe('battle_command')['reason'],'reentry_deadline')

    def test_unlimited_counts_refresh_progress_match_and_stop(self):
        self.plan['quest_reentry'].update(max_reentries=None,max_support_refreshes=None)
        self.session=ReentrySession.create(self.plan,self.context,Path(self.temp.name)/'unlimited',1000)
        self.session.state['retreat_count']=1000
        r=self.reach_support();self.assertEqual(r['action']['kind'],'select_support')
        self.session.state['phase']='support';self.session.state['pending']=None
        for index in range(23):
            # Valid refresh progress over a total time longer than 180 seconds.
            self.now+=9000
            r=self.observe('support_list',list_generation='g%d'%index,support_rows=[row('bad',skill2=1)])
            self.assertEqual(r['action']['kind'],'refresh_support');self.dispatch(r)
        self.now+=9000
        r=self.observe('support_list',list_generation='matched',support_rows=[row()])
        self.assertEqual(r['action']['kind'],'select_support')
        self.assertEqual(self.session.state['support_refresh_count'],23)
        self.assertEqual(self.session.state['contract']['settings']['max_reentries'],None)
        calls=len(self.adapter.calls);self.session.stop()
        self.assertEqual(self.observe()['phase'],'stopped');self.assertEqual(len(self.adapter.calls),calls)

    def test_unlimited_refresh_stall_still_times_out(self):
        self.plan['quest_reentry'].update(max_reentries=None,max_support_refreshes=None)
        self.session=ReentrySession.create(self.plan,self.context,Path(self.temp.name)/'unlimited-stall',1000)
        r=self.reach_support();self.session.state['phase']='support';self.session.state['pending']=None
        r=self.observe('support_list',list_generation='g0',support_rows=[row('bad',skill2=1)]);self.dispatch(r)
        self.now+=180001
        self.assertEqual(self.observe('support_list',list_generation='g0',support_rows=[row()])['reason'],'reentry_deadline')
    def test_changed_original_plan_does_not_mutate_starting_support(self):
        self.plan['support_conditions']['skill2']['value']=1
        self.assertEqual(self.session.state['contract']['support_snapshot']['conditions']['skill2']['value'],10)
        self.assertNotEqual(contract(self.plan)['support_snapshot']['sha256'],self.session.state['contract']['support_snapshot']['sha256'])
    def test_cannot_dispatch_same_ticket_twice_or_accept_cache_as_effect(self):
        f=self.frame();r=self.session.observe(f,self.now);self.dispatch(r)
        self.session.dispatch_once(r['action']['action_id'],self.adapter,self.now+2)
        self.assertEqual(len(self.adapter.calls),1)
        self.assertEqual(self.session.observe(f,self.now+3)['reason'],'duplicate_or_reordered_frame')
    def test_any_available_group_prevents_retreat(self):
        group=make_group('member1','AA')
        self.plan['turns'][0]['groups'].append(group)
        self.session=ReentrySession.create(self.plan,self.context,Path(self.temp.name)/'two-groups',1000)
        r=self.observe();self.assertEqual(r['reason'],'cards_available_no_retreat');self.assertIsNone(r['action'])
    def test_deadline_also_checked_immediately_before_dispatch(self):
        self.plan['quest_reentry']['timeout_ms']=1000
        self.session=ReentrySession.create(self.plan,self.context,Path(self.temp.name)/'short-deadline',1000)
        r=self.observe()
        r=self.session.dispatch_once(r['action']['action_id'],self.adapter,self.now+1001)
        self.assertEqual(r['reason'],'reentry_deadline_before_dispatch');self.assertEqual(self.adapter.calls,[])
    def test_missing_handoff_recomputes_policy_does_not_trust_extra_payload(self):
        from execution_handoff import build_request,preflight,offline_review
        from execution_contract import contract_text
        request=build_request(self.plan)
        request['quest_reentry']['support_snapshot']['conditions']['skill2']['value']=1
        obs=dict(source='manual_annotation',scene='battle_attack_marker',wave=1,turn=1,
            captured_at_unix=100,plan_sha256=request['plan_sha256'],front={'member1':1,'member2':2,'member3':3},
            cards=[dict(slot=i+1,owner='member1',color=c) for i,c in enumerate('QAAAA')])
        result=preflight(request,obs,now=101)
        self.assertEqual(result['status'],'retreat_required_not_dispatched')
        self.assertEqual(result['quest_reentry']['support_snapshot']['conditions']['skill2']['value'],10)
        self.assertIn('不放宽条件',contract_text(offline_review(request)))


class ReentryEditorTests(unittest.TestCase):
    def test_existing_editor_apply_reload_and_handoff_snapshot(self):
        import tkinter as tk
        from plan_editor import PlanEditor
        from execution_handoff import build_request
        root=tk.Tk();root.withdraw()
        try:
            p=fixture_plan(True);editor=PlanEditor(root,Path(__file__).parent,p)
            panel=editor.reentry_panel
            self.assertEqual(panel.quest.get(),p['quest_reentry']['quest_identity'])
            panel.limit.set('2');panel.apply()
            self.assertEqual(editor.plan['quest_reentry']['max_reentries'],2)
            self.assertEqual(editor.plan['support_conditions'],p['support_conditions'])
            request=build_request(editor.plan)
            self.assertFalse(request['device_dispatch'])
            self.assertEqual(request['quest_reentry']['support_snapshot']['conditions'],p['support_conditions'])
            panel.quest.set('unapplied');panel.reload()
            self.assertEqual(panel.quest.get(),p['quest_reentry']['quest_identity'])
            panel.limit.set('不限');panel.refreshes.set('不限');panel.apply();panel.reload()
            self.assertIsNone(editor.plan['quest_reentry']['max_reentries'])
            self.assertIsNone(editor.plan['quest_reentry']['max_support_refreshes'])
            self.assertEqual((panel.limit.get(),panel.refreshes.get()),('不限','不限'))
            from execution_handoff import offline_review
            from execution_contract import contract_text
            self.assertIn('重进次数=不限',contract_text(offline_review(build_request(editor.plan))))
        finally:root.destroy()


if __name__=='__main__':unittest.main()
