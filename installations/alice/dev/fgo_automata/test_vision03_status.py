from copy import deepcopy
from pathlib import Path
import tempfile
import unittest
from PIL import Image
import numpy as np

from vision03_status import (AppearanceMatcher,checked_ref,sha,indexed_window,scope_conflicts,
    reviewed_event_candidates,consume_v3,target_layout_candidates,original_frame)

APP=Path(__file__).resolve().parent


class AppearanceTests(unittest.TestCase):
    def setUp(self):
        import json
        p=json.loads((APP/'plans/enemy-outcome-examples/fsr-hive-appearance.json').read_text(encoding='utf-8'))
        self.state=p['status_rules']['rules'][0]['condition']['state'];self.matcher=AppearanceMatcher(self.state,sizes=(44,))

    def test_clean_reference_positive_and_raw_confidence_only(self):
        image=Image.new('RGB',(180,90),(8,18,28));icon=Image.open(self.state['asset_ref']).convert('RGBA');image.paste(icon,(50,20),icon)
        r=self.matcher.predict(np.array(image),[0,0,180,90]);self.assertEqual(r['presence'],'present')
        self.assertIsNone(r['confidence']);self.assertFalse(r['search_complete']);self.assertFalse(r['device_dispatch'])

    def test_miss_never_absent(self):
        r=self.matcher.predict(np.zeros((90,180,3),dtype=np.uint8),[0,0,180,90])
        self.assertIsNone(r['presence']);self.assertFalse(r['search_complete'])

    def test_occlusion_prevents_assertion_even_matching_icon(self):
        image=Image.new('RGB',(180,90));icon=Image.open(self.state['asset_ref']).convert('RGBA');image.paste(icon,(50,20),icon)
        r=self.matcher.predict(np.array(image),[0,0,180,90],occluded=True);self.assertIsNone(r['presence'])

    def test_same_icon_on_other_enemy_outside_target_roi_is_not_target_match(self):
        image=Image.new('RGB',(240,90),(8,18,28));icon=Image.open(self.state['asset_ref']).convert('RGBA');image.paste(icon,(170,20),icon)
        r=self.matcher.predict(np.array(image),[0,0,120,90]);self.assertIsNone(r['presence'])

    def test_asset_hash_revision_selector_fail_closed(self):
        for change in [dict(asset_sha256='0'*64),dict(asset_revision=None),dict(kind='definition'),dict(appearance_id='unknown')]:
            with self.subTest(change=change),self.assertRaises(ValueError):AppearanceMatcher(dict(self.state,**change))

    def test_bad_roi_or_scale_rejected(self):
        for box in [[-1,0,10,10],[0,0,0,10],[0,0,1000,10],[1.5,0,10,10]]:
            with self.subTest(box=box),self.assertRaises(ValueError):self.matcher.predict(np.zeros((90,180,3),dtype=np.uint8),box)
        for sizes in [(),(0,),tuple(range(100))]:
            with self.subTest(sizes=sizes),self.assertRaises(ValueError):AppearanceMatcher(self.state,sizes=sizes)


class CoverageTests(unittest.TestCase):
    def setUp(self):
        self.rows=[dict(frame_index=i,pts=t,time_base=[1,60],pts_seconds=str(t)+'/60',width=10,height=10) for i,t in enumerate([0,1,1,2])]
        self.index=dict(source={'sha256':'a'*64},frames=self.rows)
        self.window=dict(source={'sha256':'a'*64},frames=deepcopy(self.rows))

    def test_duplicate_pts_occurrences_are_retained(self):
        r=indexed_window(self.window,self.index);self.assertTrue(r['valid']);self.assertEqual(r['decoded_source_frames'],4)
        self.assertEqual(r['duplicate_pts_groups'],1);self.assertEqual(r['semantic_recipient_coverage'],'unknown')

    def test_missing_frame_not_hidden_by_timestamp_deduplication(self):
        self.window['frames'].pop(2);self.assertFalse(indexed_window(self.window,self.index)['valid'])

    def test_duplicate_index_and_wrong_source_fail(self):
        self.window['frames'][2]=deepcopy(self.window['frames'][1]);self.assertFalse(indexed_window(self.window,self.index)['valid'])
        self.window['source']['sha256']='b'*64;self.assertFalse(indexed_window(self.window,self.index)['valid'])

    def test_altered_pts_or_timebase_or_empty_refused(self):
        for key,val in [('pts',99),('time_base',[1,30]),('pts_seconds','999')]:
            w=deepcopy(self.window);w['frames'][1][key]=val;self.assertFalse(indexed_window(w,self.index)['valid'])
        self.window['frames']=[];self.assertFalse(indexed_window(self.window,self.index)['valid'])

    def test_wrong_actor_old_attempt_different_np_scope_conflicts(self):
        expected=dict(source_sha256='a',annotation_attempt_id='a2',actor_enemy_ref='iori',np_ref='chosen')
        for key in expected:
            actual=dict(expected);actual[key]='other';self.assertIn(key,scope_conflicts(expected,actual))

    def test_no_bx_from_hp_unchanged_or_aim_not_inferred(self):
        item=dict(review_id='unreviewed',category='np_victim_exclusion',player_confirmation='pending',hp_unchanged=True,aim='Merlin')
        r=reviewed_event_candidates(item,{},dict(valid=True));self.assertIsNone(r['recipients']);self.assertEqual(r['candidate_outcome'],'unknown')

    def test_merlin_positive_not_exclusion_and_no_mandatory_death(self):
        item=dict(review_id='L2-Iori-NP-Merlin',category='np_victim_exclusion',player_confirmation='pending')
        r=reviewed_event_candidates(item,dict(actor_enemy_ref='fsr-iori'),dict(valid=True))
        self.assertEqual(r['recipients'],['fsr-merlin']);self.assertEqual(r['candidate_outcome'],'unknown');self.assertIsNone(r['retirement'])

    def test_bx_positive_is_failure_candidate_not_lifecycle_requirement(self):
        r=reviewed_event_candidates(dict(review_id='L2-Iori-NP-BX',category='np_victim_exclusion'),dict(actor_enemy_ref='fsr-iori'),dict(valid=True))
        self.assertEqual(r['candidate_outcome'],'fail');self.assertIsNone(r['retirement']);self.assertFalse(r['runtime_accepted'])

    def test_wrong_actor_cannot_get_Iori_recipient_association(self):
        r=reviewed_event_candidates(dict(review_id='L2-Iori-NP-BX',category='np_victim_exclusion'),dict(actor_enemy_ref='fsr-archer'),dict(valid=True))
        self.assertEqual(r['candidate_outcome'],'unknown');self.assertIsNone(r['recipients'])

    def test_checked_ref_tampering_and_frame_index_lineage(self):
        with tempfile.TemporaryDirectory() as td:
            f=Path(td)/'frame.png';Image.new('RGB',(10,10)).save(f);r=dict(path=str(f),sha256=sha(f));checked_ref(r)
            a=dict(image=r,frame_index=1,pts=1,time_base=[1,60],source_sha256='a'*64)
            self.assertEqual(original_frame(a,self.index)['frame_index'],1)
            a['pts']=88
            with self.assertRaises(ValueError):original_frame(a,self.index)
            f.write_bytes(b'changed')
            with self.assertRaises(ValueError):checked_ref(r)

    def test_layout_six_distinct_names_do_not_create_runtime_identities(self):
        with tempfile.TemporaryDirectory() as td:
            f=Path(td)/'frame.png';Image.new('RGB',(600,80)).save(f)
            rows=[dict(logical_ref='enemy'+str(i),name_hint='same name',roi_xywh=[i*90,0,90,80]) for i in range(6)]
            r=target_layout_candidates(dict(image={'path':str(f)}),rows)
            self.assertIsNone(r['observed_enemy_count']);self.assertTrue(all(x['runtime_entity_id'] is None for x in r['enemies']))
            rows[1]['logical_ref']=rows[0]['logical_ref']
            with self.assertRaises(ValueError):target_layout_candidates(dict(image={'path':str(f)}),rows)


class FormalConsumerTests(unittest.TestCase):
    """Explicit official synthetic fixtures, never replayed video clocks."""
    def fixture(self,op='enemy_np_victim_excluded'):
        from test_enemy_outcomes import fixture,evidence
        from test_status_rules import CLOCK
        p=fixture(op);a,z,c=evidence(p);return p,a,z,c,CLOCK

    def run_fixture(self,p,a,z,c,clock):
        return consume_v3(p,'rule',a,baseline=z,context=c,clock=clock,now_ms=1005,mode='offline_fixture')

    def test_candidate_never_promoted_by_verified_flag(self):
        p,a,z,c,clock=self.fixture();a['verified']=True
        r=consume_v3(p,'rule',a,context=c,clock=clock,now_ms=1005)
        self.assertEqual(r['outcome'],'unknown');self.assertFalse(r['execution_eligible'])

    def test_formal_02_synthetic_exclusion_and_positive_zero_damage(self):
        p,a,z,c,clock=self.fixture();self.assertEqual(self.run_fixture(p,a,z,c,clock)['outcome'],'pass')
        a['enemy_np_events'][0]['recipients']=[dict(member_ref='member1',entity_id='entity-guard',damage=0,immune=True)]
        self.assertEqual(self.run_fixture(p,a,z,c,clock)['outcome'],'fail')

    def test_partial_victim_set_and_late_end_unknown(self):
        p,a,z,c,clock=self.fixture();a['enemy_np_events'][0]['recipient_coverage']='partial'
        self.assertEqual(self.run_fixture(p,a,z,c,clock)['outcome'],'unknown')
        p,a,z,c,clock=self.fixture();a['enemy_np_events'][0]['end_ms']=2000
        self.assertEqual(self.run_fixture(p,a,z,c,clock)['outcome'],'unknown')

    def test_old_attempt_wrong_actor_and_wrong_np_unknown(self):
        for key in ('attempt_id','actor_enemy_ref','np_ref'):
            p,a,z,c,clock=self.fixture();a['binding'][key]='other'
            with self.subTest(key=key):self.assertEqual(self.run_fixture(p,a,z,c,clock)['outcome'],'unknown')

    def test_missing_independent_current_context_unknown(self):
        p,a,z,c,clock=self.fixture();self.assertEqual(self.run_fixture(p,a,z,None,clock)['outcome'],'unknown')

    def test_hp0_is_not_final_defeat_or_break_completion(self):
        p,a,z,c,clock=self.fixture('enemy_defeated')
        a['enemy_outcomes']=[dict(enemy_ref='foe-b',entity_id='entity-foe-b',event_id='event1',attempt_id='attempt1',
            result='defeated',proof_kind='hp_zero',all_gauges_resolved=True)]
        self.assertEqual(self.run_fixture(p,a,z,c,clock)['outcome'],'unknown')

    def test_old_v2_plan_not_silently_upgraded(self):
        p,a,z,c,clock=self.fixture();p['status_rules']['schema_version']='automata-status-rules-2'
        with self.assertRaises(ValueError):consume_v3(p,'rule',a)

    def test_appearance_absence_needs_complete_search_not_miss(self):
        from enemy_targets import bind_plan
        p,a,z,c,clock=self.fixture('appearance_absent');r=p['status_rules']['rules'][0]
        r['condition']['state']=dict(kind='visual_appearance',appearance_id='bufficon_334',asset_sha256='a'*64,asset_revision='synthetic')
        p=bind_plan(p)
        from test_enemy_outcomes import evidence
        a,z,c=evidence(p)
        a['facts']=[dict(condition_id='outcome',state_ref=r['condition']['state'],presence='absent',proof_kind='appearance_complete_search',search_complete=True,occluded=False)]
        self.assertEqual(self.run_fixture(p,a,z,c,clock)['outcome'],'pass')
        a['facts'][0]['search_complete']=False
        self.assertEqual(self.run_fixture(p,a,z,c,clock)['outcome'],'unknown')
        a['facts'][0].update(presence='present',proof_kind='appearance_match')
        self.assertEqual(self.run_fixture(p,a,z,c,clock)['outcome'],'fail')

    def test_full_required_checks_keep_two_B_critical_and_extra_separate(self):
        from status_rules import required_checks,checkpoint_gate
        from test_status_rules import GATE
        import json
        p=json.loads((APP/'plans/enemy-outcome-examples/fsr-original-no-bx.json').read_text(encoding='utf-8'))
        t=p['turns'][0];g=t['groups'][0];ids=required_checks(p,t['turn_id'],'after_player_attack',group_id=g['group_id'])
        self.assertEqual(len(ids),6)
        self.assertIn('critical:'+g['group_id']+':0',ids);self.assertIn('critical:'+g['group_id']+':2',ids)
        self.assertNotIn('critical:'+g['group_id']+':1',ids)
        results=[dict(check_id=i,outcome='pass',evidence_scope='offline_fixture',gate_binding=deepcopy(GATE)) for i in ids]
        results[-1]['outcome']='fail'
        self.assertEqual(checkpoint_gate(ids,results,GATE)['outcome'],'fail')
        results[-1]['outcome']='pass';results=[r for r in results if not r['check_id'].startswith('extra_resolution:')]
        self.assertEqual(checkpoint_gate(ids,results,GATE)['outcome'],'unknown')

    def test_member_final_alive_does_not_supply_lifecycle_coverage(self):
        from test_enemy_retirement import party_plan,party_evidence
        from status_rules import upgrade_to_v3
        from enemy_targets import bind_plan
        from test_status_rules import CLOCK
        p=upgrade_to_v3(party_plan());r=p['status_rules']['rules'][0]
        r['condition']=dict(condition_id='no-death',op='member_not_retired',member_ref='member1');p=bind_plan(p)
        a,z,c=party_evidence(p)
        for e in (a,z):e['schema_version']='automata-status-evidence-3'
        a['party_entities']=deepcopy(z['party_entities'])
        self.assertEqual(self.run_fixture(p,a,z,c,CLOCK)['outcome'],'unknown')


if __name__=='__main__':unittest.main()
