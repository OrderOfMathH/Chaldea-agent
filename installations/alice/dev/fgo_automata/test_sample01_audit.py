from copy import deepcopy
from pathlib import Path
import tempfile
import unittest

from sample01_audit import build_sample,audit
from visual_model import read_catalog,read_master_catalog
from turn_plan import save_plan,load_plan,preview_turn,missing_fields
from card_rules import match_groups,RetryCursor,evaluate_result
from party_loadout import equipment_catalog
from support_policy import freeze_support,match_support
from execution_handoff import build_request,preflight

ROOT=Path(__file__).parent


class Sample01Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.catalog=read_catalog(ROOT)

    def setUp(self):self.plan=build_sample(self.catalog)

    def hand(self,colors,owner='member2'):
        return [dict(slot=i+1,color=c,owner=owner) for i,c in enumerate(colors)]

    def test_full_order_single_swap_and_stable_identity(self):
        t=self.plan['turns'][0];seq=t['regular_actions']
        self.assertEqual([(a['actor_ref'],a['skill']) for a in seq[:3]],[('member1',3),('member1',2),('member1',1)])
        self.assertEqual((seq[3]['out_ref'],seq[3]['in_ref']),('member1','member6'))
        self.assertEqual([(a['actor_ref'],a['skill']) for a in seq[4:]],
                         [('member6',2),('member6',3),('member6',1),('member2',1),('member2',2),('member3',1)])
        r=audit(self.plan);self.assertEqual(r['swap_count'],1);self.assertEqual(r['post_t1_front'],['member6','member2','member3'])

    def test_confirmed_decisive_battle_uniform_uses_existing_master_model(self):
        master=self.plan['mystic_code']
        self.assertEqual((master['id'],master['level'],master['enabled']),(210,10,True))
        self.assertIsNone(master['bbc_ref'])
        record=next(r for r in read_master_catalog(ROOT) if r['id']==210)
        third=next(s for s in record['skills'] if s['display_order']==3)
        self.assertEqual(third['skill_id'],980075)
        self.assertTrue(any(f['funcType']=='replaceMember' for f in third['functions']))
        swaps=[a for a in self.plan['turns'][0]['regular_actions'] if a['kind']=='swap']
        self.assertEqual(len(swaps),1)
        self.assertEqual((swaps[0]['master_skill'],swaps[0]['out_ref'],swaps[0]['in_ref']),
                         (3,'member1','member6'))

    def test_group_or_priority_colors_owners_and_distinct_cards(self):
        groups=self.plan['turns'][0]['groups']
        self.assertEqual([g['gate_order'] for g in groups],['QAB','BAA'])
        for colors,expected in [('QAABB',0),('QABBB',0),('BAABB',1)]:
            r=match_groups(self.hand(colors),groups);self.assertEqual(r['selected'],groups[expected]['group_id'])
        self.assertEqual(match_groups(self.hand('AAABB'),groups)['selected'],groups[1]['group_id'])
        self.assertEqual(match_groups(self.hand('QQAAA'),groups)['status'],'missing')
        self.assertEqual(match_groups(self.hand('QAABB','member3'),groups)['status'],'missing')
        cards=self.hand('QABBB');cards[1]['owner']=None
        self.assertEqual(match_groups(cards,groups)['status'],'unknown')
        r=match_groups(self.hand('BAABB'),groups)
        self.assertEqual(len(set(r['groups'][1]['slots'])),3)

    def test_retry_all_groups_before_skills_then_retreat(self):
        t=self.plan['turns'][0];cursor=RetryCursor([g['group_id'] for g in t['groups']],[a['action_id'] for a in t['sl_actions']])
        attacks=[];skills=[]
        for _ in range(30):
            action,value=cursor.next_action()
            if action=='attack':attacks.append(value);cursor.acknowledge(action,'failed')
            elif action=='restore':cursor.acknowledge(action,'passed')
            elif action=='skill':skills.append(value);cursor.acknowledge(action,'passed')
            else:break
        self.assertEqual(len(attacks),6);self.assertEqual(len(skills),2)
        self.assertEqual((cursor.sl_count,cursor.attempt_count,cursor.restart_count),(2,6,5))
        self.assertEqual(cursor.next_action()[0],'retreat_required')

    def test_crit_break_and_extra_are_independent(self):
        self.assertEqual(evaluate_result([True,False,False],[False,True,True],True,True,True),'failed')
        self.assertEqual(evaluate_result([False]*3,[True]*3,True,True,True),'passed')
        self.assertEqual(evaluate_result([False]*3,[True]*3,True,False,False),'unknown')
        self.assertEqual(evaluate_result([True,False,False],[None,False,False],True,True,True),'unknown')

    def test_corrected_sl_skills_and_injected_duplicate_check(self):
        t=self.plan['turns'][0];before=deepcopy(t)
        self.assertEqual([(a['actor_ref'],a['skill']) for a in t['sl_actions']],
                         [('member2',3),('member3',2)])
        r=audit(self.plan);self.assertEqual(r['sl_conflicts'],[]);self.assertEqual(t,before)
        # Deliberate invalid fixture: the generic duplicate check must still work.
        t['sl_actions'][0]['skill']=1;invalid=deepcopy(t)
        self.assertEqual(len(audit(self.plan)['sl_conflicts']),1);self.assertEqual(t,invalid)

    def test_t1_both_groups_require_each_critical_but_t2_stays_unknown(self):
        for group in self.plan['turns'][0]['groups']:
            required=[c['require_critical'] for c in group['attack_sequence']]
            self.assertEqual(required,[True,True,True])
            self.assertEqual(evaluate_result(required,[True]*3,True,True,True),'passed')
            self.assertEqual(evaluate_result(required,[True]*3,True,False,True),'failed')
            for position in range(3):
                actual=[True]*3;actual[position]=False
                self.assertEqual(evaluate_result(required,actual,True,True,True),'failed')
                actual[position]=None
                self.assertEqual(evaluate_result(required,actual,True,True,True),'unknown')
        self.assertNotIn('CRIT_T1',[f['id'] for f in audit(self.plan)['findings']])
        self.assertFalse(any(p.startswith('T1：') and '暴击勾选' in p for p in missing_fields(self.plan)))
        self.assertTrue(all(c.get('require_critical') is None for c in
                            self.plan['turns'][1]['groups'][0]['attack_sequence'] if c['card_kind']=='normal'))

    def test_support_np5_and_picture_are_available_but_live_borrow_not_claimed(self):
        p=self.plan;self.assertTrue(p['party'][3]['is_support'])
        self.assertEqual(p['support_conditions']['np_level'],dict(mode='eq',value=5))
        self.assertEqual(p['support_conditions']['servant_level']['mode'],'any')
        ref=p['party'][3]['data_ref'];self.assertEqual(ref['svt_id'],205400)
        self.assertTrue(any((ROOT/'catalog'/path).is_file() for path in self.catalog[205400]['faces'].values() if path))
        self.assertTrue(equipment_catalog(ROOT)['craft_essences'])
        # Synthetic field test explicitly marks all other conditions any. This
        # is not the user's saved CE policy or a real vision recognition result.
        for key in p['support_conditions']:
            if key not in ('servant_id','np_level','class_name','servant_level'):
                p['support_conditions'][key]=dict(mode='any',value=None)
        snap=freeze_support(p)
        def row(np):return dict(row_id='synthetic',selectable=True,
            values=dict(servant_id=205400,np_level=np,class_name='archer'),
            field_evidence_ids=dict(servant_id='manual-id',np_level='manual-np',class_name='manual-class'),
            id_namespaces=dict(servant_id='atlas_svt_id'))
        self.assertEqual(match_support(snap,row(5))['status'],'match')
        self.assertEqual(match_support(snap,row(4))['status'],'mismatch')
        self.assertEqual(match_support(snap,row(None))['status'],'unknown')

    def test_t2_npaa_confirmed_transition_and_pending_live_front_check(self):
        t=self.plan['turns'][1];g=t['groups'][0]
        self.assertEqual(g['gate_order'],'AA')
        self.assertEqual([(c['owner_ref'],c['card_kind']) for c in g['attack_sequence']],
                         [('member4','np'),('member2','normal'),('member2','normal')])
        review=self.plan['scenario_review'];transition=review['t2_transition']
        self.assertEqual(review['t2_expected_front'],['member4','member2','member3'])
        self.assertEqual((transition['retiring_ref'],transition['replacement_ref'],transition['mechanism']),
                         ('member6','member4','self_destruct'))
        self.assertEqual((transition['on_mismatch'],transition['on_unknown'],transition['extra_actions']),
                         ('pause','pause',[]))
        findings=audit(self.plan)['findings'];ids=[f['id'] for f in findings]
        self.assertNotIn('T2_TRANSITION',ids);self.assertIn('T2_FRONT_VERIFICATION',ids)
        self.assertEqual(next(f for f in findings if f['id']=='T2_FRONT_VERIFICATION')['kind'],'implementation_gap')
        # An older unconfirmed draft must keep its original confirmation warning.
        review['t2_transition_status']='retirement_or_replacement_mechanism_unconfirmed'
        self.assertIn('T2_TRANSITION',[f['id'] for f in audit(self.plan)['findings']])
        self.assertIsNone(self.plan['turns'][2]['regular_actions']);self.assertEqual(self.plan['turns'][2]['groups'],[])

    def test_support_mlb_max_skills_unlimited_counts_and_no_friend_requirement(self):
        conditions=self.plan['support_conditions']
        for key,value in [('skill1',10),('skill2',10),('skill3',10),('mlb',True),('craft_essence_id',9402100)]:
            self.assertEqual(conditions[key],dict(mode='eq',value=value))
        self.assertEqual(conditions['relation']['mode'],'any')
        p=deepcopy(self.plan);p['support_conditions']['ascension']=dict(mode='any',value=None)
        snap=freeze_support(p)
        values=dict(servant_id=205400,class_name='archer',np_level=5,craft_essence_id=9402100,
                    skill1=10,skill2=10,skill3=10,mlb=True)
        r=dict(row_id='synthetic',selectable=True,values=values,
               field_evidence_ids={k:'synthetic-'+k for k in values},
               id_namespaces=dict(servant_id='atlas_svt_id',craft_essence_id='atlas_equip_id'))
        self.assertEqual(match_support(snap,r)['status'],'match')
        for key,value in [('mlb',False),('skill1',9),('skill2',9),('skill3',9),('craft_essence_id',1)]:
            bad=deepcopy(r);bad['values'][key]=value
            self.assertEqual(match_support(snap,bad)['status'],'mismatch')
        self.assertIsNone(self.plan['quest_reentry']['max_reentries'])
        self.assertIsNone(self.plan['quest_reentry']['max_support_refreshes'])

    def test_roundtrip_handoff_stays_blocked_and_readable(self):
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'sample.json';save_plan(self.plan,path);self.assertEqual(load_plan(path),self.plan)
        request=build_request(self.plan);self.assertTrue(any('样本逐项核对' in p for p in request['configuration_pending']))
        r=preflight(request,None);self.assertEqual(r['status'],'pause');self.assertFalse(r['device_dispatch'])

    def test_single_boss_needs_no_manual_slot_but_still_needs_break_adapter(self):
        review=self.plan['scenario_review'];targeting=review['boss_targeting']
        self.assertEqual((targeting['enemy_count'],targeting['selection'],
                          targeting['manual_target_selection_required']),(1,'game_auto',False))
        self.assertIsNone(review['boss_screen_target'])
        report=audit(self.plan);ids=[f['id'] for f in report['findings']]
        self.assertNotIn('BOSS_BINDING',ids);self.assertIn('LIVE_SINGLE_ENEMY_BREAK',ids)
        self.assertIsNone(self.plan['turns'][0]['result_requirements']['break_target'])
        self.assertFalse(report['device_dispatch'])
        del review['boss_targeting']
        self.assertIn('BOSS_BINDING',[f['id'] for f in audit(self.plan)['findings']])

    def test_original_editor_loads_complete_t1_lists(self):
        import tkinter as tk
        from plan_editor import PlanEditor
        root=tk.Tk();root.withdraw()
        try:
            editor=PlanEditor(root,ROOT,self.plan)
            self.assertEqual(editor.lists['regular_actions'].size(),10)
            self.assertEqual(editor.lists['groups'].size(),2)
            self.assertEqual(editor.lists['sl_actions'].size(),2)
            self.assertEqual(editor.turn_list.size(),4)
            root.update_idletasks()
        finally:root.destroy()


if __name__=='__main__':unittest.main()
