"""02 original synthetic tests, applied to the integrated pure join module."""
import unittest,copy,json
from card_appearance_join import observed_front_join,fast_bindings_for_observed_front,join_fast_candidates
from execution_pages import bind_card_entities
from card_rules import match_groups
class CardJoinTests(unittest.TestCase):
    def data(self):
        # Different member IDs and slot order; explicitly synthetic observations.
        ids=[505500,605200,1001800,205400,106500,1102200]
        self.cont=dict(party_slots={m:i+1 for i,m in enumerate('abcdef')},front={'a':1,'b':2,'c':3},
            source_team_report=dict(scene='team_confirmation',slots=[dict(slot=i+1,atlas_id=a) for i,a in enumerate(ids)]))
        self.marker=dict(frame_id='synthetic-only',frame_sha256='a'*64,scene='battle_cards',
            front_appearances=[dict(front_slot=i+1,appearance_atlas_id=a) for i,a in enumerate(ids[:3])])
        self.fast=dict(frame_id='synthetic-only',frame_sha256='a'*64,card_page_candidate=True,cards=[dict(slot=i+1,color=c,owner='appearance-505500',selectable=None)
            for i,c in enumerate('QABAA')])
        self.aliases={x:str(x) for x in ids}

    def test_observed_identity_not_plan_or_card_slot(self):
        self.data();rows=join_fast_candidates(self.fast,self.cont,self.marker)['cards']
        self.assertEqual([c['owner'] for c in rows],['a']*5)
        self.assertTrue(all(c['selectable'] is None and c['entity_id'] is None for c in rows))
        self.assertEqual(len(join_fast_candidates(self.fast,self.cont,self.marker)['unknown']),5)

    def test_dynamic_front_banks_instead_of_fixed_elizabeth(self):
        self.data();b=fast_bindings_for_observed_front(self.cont,self.marker,self.aliases)
        self.assertEqual({r['asset_id'] for r in b},{'505500','605200','1001800'})
        self.assertNotIn('1102200',{r['asset_id'] for r in b})

    def test_missing_current_name_never_fills_from_team_or_bank(self):
        self.data();self.marker['front_appearances'][0]['appearance_atlas_id']=None
        with self.assertRaisesRegex(ValueError,'unknown_or_changed'):join_fast_candidates(self.fast,self.cont,self.marker)

    def test_changed_or_duplicate_appearance_abstains(self):
        self.data();self.marker['front_appearances'][0]['appearance_atlas_id']=1102200
        with self.assertRaises(ValueError):observed_front_join(self.cont,self.marker)
        self.data();self.cont['source_team_report']['slots'][1]['atlas_id']=505500
        self.marker['front_appearances'][1]['appearance_atlas_id']=505500
        with self.assertRaisesRegex(ValueError,'ambiguous'):observed_front_join(self.cont,self.marker)

    def test_unknown_owner_color_selectability_remain_unknown(self):
        self.data();self.fast['cards'][0].update(owner='appearance-1102200',color=None)
        row=join_fast_candidates(self.fast,self.cont,self.marker)['cards'][0]
        self.assertIsNone(row['owner']);self.assertIsNone(row['color']);self.assertIsNone(row['selectable'])

    def test_caller_boolean_cannot_claim_observed_selectability(self):
        self.data();self.fast['cards'][0]['selectable']=True
        self.assertIsNone(join_fast_candidates(self.fast,self.cont,self.marker)['cards'][0]['selectable'])

    def test_old_frame_or_wrong_scene_cannot_join(self):
        self.data();self.fast['frame_sha256']='b'*64
        with self.assertRaisesRegex(ValueError,'same_source_frame'):join_fast_candidates(self.fast,self.cont,self.marker)
        self.data();self.marker['scene']='battle_attack_marker'
        with self.assertRaisesRegex(ValueError,'card_scene_unknown'):join_fast_candidates(self.fast,self.cont,self.marker)

    def test_qab_priority_baa_two_different_slots(self):
        self.data();rows=join_fast_candidates(self.fast,self.cont,self.marker)['cards']
        # Synthetic selectable truths solely exercise the existing group matcher;
        # this is NOT an image or production selectability test.
        for c in rows:c['selectable']=True
        groups=[dict(group_id='qab',owner_ref='a',required_counts={'Q':1,'A':1,'B':1}),
            dict(group_id='baa',owner_ref='a',required_counts={'B':1,'A':2})]
        self.assertEqual(match_groups(rows,groups)['selected'],'qab')
        rows[0]['color']='B';self.assertEqual(match_groups(rows,groups)['selected'],'baa')
        rows[3]['color']='Q';rows[4]['color']='Q';rows[1]['color']='B'
        self.assertEqual(match_groups(rows,groups)['status'],'missing')

    def reviewed_frame(self):
        self.data();rows=join_fast_candidates(self.fast,self.cont,self.marker)['cards']
        for c in rows:c['selectable']=True
        return dict(frame_id='synthetic-reviewed',card_evidence_frame='synthetic-reviewed',scene='battle_cards',
            session_id='synthetic-session',plan_sha256='b'*64,quest_attempt_id='synthetic-attempt',wave=1,turn=1,
            party_generation=1,card_generation=1,party_slots=self.cont['party_slots'],front=self.cont['front'],cards=rows)

    def test_existing_binder_unknown_selectable_blocks(self):
        f=self.reviewed_frame();f['cards'][0]['selectable']=None
        with self.assertRaisesRegex(ValueError,'availability_unknown'):bind_card_entities(f)

    def test_existing_binder_distinct_entities_and_new_deal(self):
        f=self.reviewed_frame();a=bind_card_entities(f)
        self.assertEqual(len({c['entity_id'] for c in a['cards']}),5)
        f['card_generation']+=1;b=bind_card_entities(f)
        self.assertTrue({c['entity_id'] for c in a['cards']}.isdisjoint(c['entity_id'] for c in b['cards']))
        # A foreign ID or a changed hand within the claimed old epoch is refused.
        bad=copy.deepcopy(a);bad['cards'][0]['entity_id']='foreign'
        with self.assertRaises(ValueError):bind_card_entities(bad)
        bad=copy.deepcopy(a);bad['cards'][0]['color']='B'
        with self.assertRaisesRegex(ValueError,'layout_or_entity_changed'):bind_card_entities(bad,a)

    def test_duplicates_and_missing_asset_alias_are_not_accepted(self):
        self.data();self.fast['cards'][1]['slot']=1
        with self.assertRaises(ValueError):join_fast_candidates(self.fast,self.cont,self.marker)
        with self.assertRaises(ValueError):fast_bindings_for_observed_front(self.cont,self.marker,{})

if __name__=='__main__':
    r=unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(CardJoinTests))
    (HERE/'tests-summary.json').write_text(json.dumps(dict(tests=r.testsRun,failures=len(r.failures),errors=len(r.errors),
        synthetic_only=True,device_connections=0,current_store_access=False,production_ready=False),indent=2)+'\n',encoding='utf8')
    sys.exit(0 if r.wasSuccessful() else 1)
