"""Targeted source, identity/slot and per-page gates; no live/old88 replay."""
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import sys
import unittest

APP=Path(__file__).parent
sys.path.insert(0,str(APP.parents[1]))
from tools.build_t1_team_handoff02 import source_plan,action_table,build_report,OUT,FROZEN,COPY_SHA
from step_preflight import check_step
from execution_pages import skill_effect,current_cards
from execution_native import cards_and_np
from card_rules import evaluate_result


def slots(plan):return {m['party_member_id']:m['initial_slot'] for m in plan['party']}


class TeamHandoffTests(unittest.TestCase):
    def setUp(self):self.p=source_plan();self.t=self.p['turns'][0]

    def test_frozen_plan_and_explicit_case_confirmation_are_the_authority(self):
        manual=json.loads((OUT/'manual-team-read.json').read_text(encoding='utf-8'))
        r=build_report(manual)
        self.assertEqual(r['correct_case_formation_confirmation']['effect'],'no_plan_change')
        self.assertIn('保留原计划站位',r['correct_case_formation_confirmation']['value'])
        self.assertEqual(r['slot_restore_target'],{str(i):'member'+str(i) for i in range(1,7)})
        self.assertEqual([d['slot'] for d in r['differences']],[1,2])
        self.assertTrue(all(d['actual_member_ref'] is None for d in r['differences']))
        self.assertFalse(r['team_identity_accepted']);self.assertFalse(r['execution_eligible'])
        self.assertFalse(r['pending_from_coordinator']['resend_allowed'])

    def test_ten_stable_actions_targets_and_only_one_identity_swap(self):
        table=action_table(self.p);self.assertEqual(len(table),10)
        self.assertEqual([r['action_id'] for r in table],[a['action_id'] for a in self.t['regular_actions']])
        self.assertEqual([(r['actor_ref'],r['skill'],r['target_ref']) for r in table[:3]],
            [('member1',3,'member2'),('member1',2,'member2'),('member1',1,'member2')])
        swap=table[3];self.assertEqual((swap['out_ref'],swap['in_ref'],swap['planned_out_slot'],swap['planned_in_slot']),('member1','member6',1,6))
        self.assertEqual([(r['actor_ref'],r['skill'],r['target_ref']) for r in table[4:]],
            [('member6',2,None),('member6',3,'member2'),('member6',1,None),('member2',1,None),('member2',2,None),('member3',1,None)])
        self.assertTrue(all(r['observed_actor_slot'] is None for r in table))
        self.assertEqual(sum(r['kind']=='swap' for r in table),1)

    def test_step_identity_binding_on_swapped_slots_does_not_rename_members(self):
        a=self.t['regular_actions'][0];observed=slots(self.p);observed['member1'],observed['member2']=2,1
        f=dict(scene='battle_attack_marker',party_slots=observed,front={m:s for m,s in observed.items() if s<=3},
            skill_available={a['action_id']:True},target_semantics={a['action_id']:True})
        r=check_step(self.p,a,f);self.assertEqual(r['blockers'],[])
        self.assertEqual((r['action']['actor_ref'],r['action']['observed_front_slot'],r['action']['target_ref'],r['action']['observed_target_slot']),
            ('member1',2,'member2',1))
        # This is a unit gate only, NOT permission to bypass C's initial-map check.
        self.assertEqual(slots(self.p)['member1'],1);self.assertEqual(slots(self.p)['member2'],2)

    def test_current_C_rejects_changed_initial_party_without_dispatch(self):
        import test_execution_entry_trial as harness
        case=harness.EntryTrialTests('test_navigation_context_has_no_fake_battle_entities_and_cannot_attack')
        case.setUp()
        try:
            case.build();observed=slots(self.p);observed.update(member1=2,member2=1)
            f=case.frame(changes=dict(party_slots=observed,front={m:s for m,s in observed.items() if s<=3}))
            with self.assertRaisesRegex(ValueError,'v2_initial_party_mismatch'):case.r.observe_native(f)
            self.assertEqual(case.h.state()['cursor'],0)
            self.assertFalse(any('tap' in c or 'swipe' in c for c in case.fake.calls))
        finally:case.doCleanups()

    def test_ordinary_skill_gate_needs_no_invisible_cards_np_ap_or_CE(self):
        a=self.t['regular_actions'][0];s=slots(self.p)
        f=dict(scene='battle_attack_marker',party_slots=s,front={m:v for m,v in s.items() if v<=3},
            skill_available={a['action_id']:True},target_semantics={a['action_id']:True})
        self.assertEqual(check_step(self.p,a,f)['blockers'],[])
        f['skill_available'][a['action_id']]=None
        self.assertIn('skill_availability_unknown_or_unavailable',check_step(self.p,a,f)['blockers'])
        f['target_semantics'][a['action_id']]=None
        f['skill_available'][a['action_id']]=True
        self.assertEqual(check_step(self.p,a,f)['blockers'],[])

    def test_skill_effect_requires_real_target_and_cooldown_without_Buff_or_NP(self):
        a=self.t['regular_actions'][0];fid='SYNTHETIC-after'
        op=dict(kind='skill',source_action_id=a['action_id'],semantic=a)
        after=dict(scene='battle_attack_marker',frame_id=fid,party_slots=slots(self.p),
            front={m:v for m,v in slots(self.p).items() if v<=3},
            field_evidence=dict(party_slots=fid,skills=fid),skill_available={a['action_id']:False},cooldowns={a['action_id']:5},
            target_effects={a['action_id']:dict(member='member2',frame_id=fid,evidence_id='SYNTHETIC-target')})
        before=dict(party_slots=slots(self.p))
        self.assertTrue(skill_effect(op,before,after)['semantic_effect_verified'])
        after['target_effects'][a['action_id']]['member']='member1'
        with self.assertRaisesRegex(ValueError,'target_effect_unproven'):skill_effect(op,before,after)

    def test_swap_effect_only_swaps_named_identities_and_invalid_poststate_rejected(self):
        a=self.t['regular_actions'][3];before=dict(party_slots=slots(self.p));fid='SYNTHETIC-swap'
        s=slots(self.p);s['member1'],s['member6']=s['member6'],s['member1']
        after=dict(scene='battle_attack_marker',frame_id=fid,party_slots=s,field_evidence=dict(party_slots=fid,skills=fid),
            front={m:v for m,v in s.items() if v<=3},
            skill_available={a['action_id']:False},cooldowns={a['action_id']:5})
        op=dict(kind='swap',source_action_id=a['action_id'],semantic=a)
        self.assertTrue(skill_effect(op,before,after)['semantic_effect_verified'])
        after['party_slots']=slots(self.p)
        after['front']={m:v for m,v in after['party_slots'].items() if v<=3}
        with self.assertRaisesRegex(ValueError,'identity_effect_mismatch'):skill_effect(op,before,after)

    def test_normal_hand_entity_check_and_current_generic_NP_overrequirement_separate(self):
        s=slots(self.p);fid='SYNTHETIC-hand'
        f=dict(scene='battle_cards',frame_id=fid,party_slots=s,front={m:v for m,v in s.items() if v<=3},card_evidence_frame=fid,
            cards=[dict(slot=i+1,entity_id='SYNTHETIC-card'+str(i),owner='member2',color=c,selectable=True) for i,c in enumerate('BAAQQ')])
        self.assertEqual(len(current_cards(f)),5)
        with self.assertRaisesRegex(ValueError,'observed_np_unknown'):cards_and_np(f)
        f.update(np={m:0 for m in f['front']},np_evidence_frame=fid);cards_and_np(f)
        f['cards'][2]['entity_id']=f['cards'][1]['entity_id']
        with self.assertRaisesRegex(ValueError,'physical_card_entities_not_unique'):current_cards(f)

    def test_result_noBreak_not_final_while_Extra_in_progress_and_crit_independent(self):
        req=[True,True,True]
        self.assertEqual(evaluate_result(req,[True]*3,True,False,False),'unknown')
        self.assertEqual(evaluate_result(req,[True]*3,True,False,True),'failed')
        self.assertEqual(evaluate_result(req,[True,False,True],True,True,True),'failed')
        self.assertEqual(evaluate_result(req,[True,None,True],True,True,True),'unknown')
        self.assertEqual(evaluate_result(req,[True]*3,True,True,True),'passed')

    def test_new_matrix_does_not_add_T2_cards_retirement_or_relaxed_support_gates(self):
        r=build_report(json.loads((OUT/'manual-team-read.json').read_text(encoding='utf-8')))
        phases={row['stage']:row for row in r['phase_matrix']}
        self.assertEqual(len(phases),7)
        self.assertIn('NP5',phases['attack_hand']['never_require'])
        self.assertTrue(any('NP5' in x for x in phases['team_before_entry']['never_require']))
        self.assertTrue(any('T2 card' in x for x in phases['T2_readonly']['never_require']))
        self.assertNotIn('status_rules',self.p);self.assertEqual(self.p['execution_scope']['on_success'],'stop')
        self.assertEqual(hashlib.sha256((APP/'plans/alice-max-t1-test-1.0.json').read_bytes()).hexdigest(),FROZEN)
        self.assertEqual(hashlib.sha256((APP/'plans/alice-max-t1-independent-test-20261029.json').read_bytes()).hexdigest(),COPY_SHA)


if __name__=='__main__':unittest.main()
