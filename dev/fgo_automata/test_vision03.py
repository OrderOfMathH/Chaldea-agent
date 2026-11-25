"""Offline boundary tests; synthetic cases are never independent game evidence."""
from copy import deepcopy
import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT=Path(__file__).parent
sys.path.insert(0,str(ROOT.parent))
from vision03_candidates import CandidateFrame, temporal_candidates, damage_candidates, numeral_candidate, bar_palette_candidate, attack_end_candidates
from vision03_evaluation import split_audit, legacy_catalog, binding_metrics, detection_metrics


class DatasetTests(unittest.TestCase):
    def sample(self,family='a',split='train',sha='a'):
        return dict(sample_id='sample',battle_family=family,split=split,sha256=sha)

    def test_adjacent_frames_and_sl_cannot_cross_splits(self):
        self.assertFalse(split_audit([self.sample(),self.sample(split='validation',sha='b')])['valid'])

    def test_different_filenames_cannot_hide_identical_images(self):
        self.assertFalse(split_audit([self.sample(),self.sample(family='b',split='independent_test')])['valid'])

    def test_trained_battle_reassignment_does_not_create_test(self):
        result=split_audit([self.sample(split='independent_test')],['a'])
        self.assertFalse(result['valid']);self.assertFalse(result['independent_test_available'])

    def test_missing_lineage_and_empty_dataset_do_not_pass_independence(self):
        self.assertFalse(split_audit([dict(sample_id='lost')])['valid'])
        self.assertFalse(split_audit([])['independent_test_available'])

    def test_legacy_hashes_and_all_three_battles_are_regression(self):
        catalog=legacy_catalog(ROOT)
        self.assertEqual(len(catalog['model_training_families']),3)
        self.assertEqual(len(catalog['samples']),32)
        self.assertTrue(split_audit(catalog['samples'],catalog['model_training_families'])['valid'])
        self.assertTrue(all(s['split']=='regression' for s in catalog['samples']))

    def test_duplicate_detection_is_not_two_matches(self):
        box=dict(label='critical',confidence=.9,xyxy=[1,1,10,10])
        result=detection_metrics([dict(boxes=[[0,1,1,10,10]],detections=[box,box])],['critical'])
        row=result['classes']['critical'];self.assertEqual(row['matched'],1)
        self.assertEqual(row['unlabelled_prediction'],1);self.assertIsNone(row['precision'])

    def test_wrong_card_and_unknown_do_not_inflate_accuracy(self):
        result=binding_metrics([dict(actual_critical=True,ordinal=1,actual_critical_candidate=True,ordinal_candidate=2),
                                dict(actual_critical=False,ordinal=2,actual_critical_candidate=None,conflict=True)])
        self.assertEqual(result['wrong_ordinal'],1);self.assertEqual(result['unknown_rate'],.5)
        self.assertEqual(result['conflict_rate'],.5);self.assertIsNone(result['conditional_bound_accuracy'])
        self.assertIsNone(binding_metrics([])['unknown_rate'])


class CandidateTests(unittest.TestCase):
    def setUp(self):
        from PIL import Image
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.path=Path(self.temp.name)/'synthetic.png';Image.new('RGB',(1280,720)).save(self.path)
        self.capture=json.loads((ROOT.parent/'codex_bridge/examples/envelope.json').read_text(encoding='utf-8'))
        self.context=self.capture['binding']
        self.frame=CandidateFrame(self.path,self.context,frame_id='SYNTHETIC-new-frame')
        self.raw=dict(card_page_candidate=True,assets_sha256='a'*64,
            frame_sha256=self.frame.packet['frame']['sha256'],
            cards=[dict(slot=i,color='B',owner='alice') for i in range(1,6)])
        self.reviews={i:dict(frame_sha256=self.frame.packet['frame']['sha256'],visibility='clear',ascension_resolved=True) for i in range(1,6)}

    def cards(self,bank=None,reviews=None):
        return self.frame.cards(self.raw,bank or self.context,{'alice':'member1'},reviews)

    def test_no_review_means_identity_unknown_and_no_party_inference(self):
        result=self.cards()
        self.assertTrue(all(c['owner'] is None and c['selectable'] is None for c in result['fields']['cards']['value']))
        self.assertIsNone(result['fields']['party_slots']['value'])
        self.assertIsNone(result['fields']['battle_context']['value'])

    def test_generation_change_invalidates_reviewed_identity(self):
        old=dict(self.context,identity_generation=self.context['identity_generation']+1)
        result=self.cards(old,self.reviews)
        self.assertTrue(all(c['owner'] is None for c in result['fields']['cards']['value']))

    def test_card_generation_attempt_and_session_also_invalidate(self):
        for key,value in [('card_generation',999),('session_id','other'),('quest_attempt_id','other')]:
            with self.subTest(key=key):
                result=self.cards(dict(self.context,**{key:value}),self.reviews)
                self.assertIsNone(result['fields']['cards']['value'][0]['owner'])

    def test_occlusion_seal_and_ascension_do_not_gain_selectability(self):
        for visibility in ('occluded','sealed','unknown'):
            reviews=deepcopy(self.reviews);reviews[1]['visibility']=visibility
            result=self.cards(reviews=reviews)['fields']['cards']['value']
            self.assertIsNone(result[0]['owner']);self.assertIsNone(result[0]['color'])
            self.assertIsNone(result[1]['selectable'])
        reviews=deepcopy(self.reviews);reviews[1]['ascension_resolved']=False
        self.assertIsNone(self.cards(reviews=reviews)['fields']['cards']['value'][0]['owner'])

    def test_old_frame_review_and_duplicate_owner_mapping_abstain(self):
        reviews=deepcopy(self.reviews);reviews[1]['frame_sha256']='f'*64
        self.assertIsNone(self.cards(reviews=reviews)['fields']['cards']['value'][0]['owner'])
        result=self.frame.cards(self.raw,self.context,{'alice':'member1','support_alice':'member1'},self.reviews)
        self.assertIsNone(result['fields']['cards']['value'][0]['owner'])
        self.raw['frame_sha256']='b'*64
        self.assertTrue(all(c['color'] is None for c in self.cards(reviews=self.reviews)['fields']['cards']['value']))

    def test_output_validates_unchanged_06_schema_without_promotion(self):
        from codex_bridge.observation_contract import ACCEPTED_VISUAL_SOURCES
        self.cards(reviews=self.reviews)
        capture={k:deepcopy(self.capture[k]) for k in ('frame','binding','clock','lifecycle')}
        capture['frame'].update({k:self.frame.packet['frame'][k] for k in ('frame_id','sha256','width','height')})
        capture['frame']['relative_path']='synthetic.png'
        result=self.frame.envelope(capture)
        self.assertEqual(result['fields']['cards']['value'][0]['owner'],'member1')
        self.assertTrue(all(f['status']!='verified' for f in result['fields'].values()))
        self.assertEqual(ACCEPTED_VISUAL_SOURCES,{})
        self.assertEqual(result['clock'],self.capture['clock'])
        self.frame.packet['fields']['cards']['status']='verified'
        with self.assertRaises(ValueError):self.frame.envelope(capture)

    def test_no_implicit_current_clock_or_wrong_capture_frame(self):
        with self.assertRaises(KeyError): self.frame.envelope({})
        capture={k:deepcopy(self.capture[k]) for k in ('frame','binding','clock','lifecycle')}
        with self.assertRaises(ValueError): self.frame.envelope(capture)
        self.assertIsNone(self.frame.packet['clock'])

    def support_report(self):
        sha=self.frame.packet['frame']['sha256'];fid='upstream-frame'
        values=dict(np_level=5,servant_level=90)
        return dict(frame_sha256=sha,frame_id=fid,list_generation='g',scene='support_list',region='JP',support_rows=[dict(row_id='row',box=[24,200,1185,184],
            values=values,field_evidence_ids={k:k for k in values},diagnostics={})],
            evidence={k:dict(frame_id=fid,row_id='row',field=k,list_generation='g',value=v,method='reviewed_reference') for k,v in values.items()})

    def test_np_alone_and_two_digit_label_are_not_full_support_match(self):
        packet=self.frame.support(self.support_report(),'g')
        row=packet['fields']['support_list']['value']['rows'][0]
        self.assertEqual(row['values'],{'np_level':5});self.assertIsNone(row['selectable'])
        self.assertIsNone(packet['diagnostics']['support_list']['row']['fields']['relation']['value'])

    def test_support_old_generation_conflict_wrong_evidence_and_clipping(self):
        for mutation in ('generation','conflict','frame','clip'):
            raw=self.support_report()
            if mutation=='generation':raw['list_generation']='old'
            if mutation=='conflict':raw['support_rows'][0]['diagnostics']['np_level']={'conflict':'two readers'}
            if mutation=='frame':raw['evidence']['np_level']['frame_id']='old'
            if mutation=='clip':raw['support_rows'][0]['box'][1]=700
            packet=self.frame.support(raw,'g')
            self.assertNotIn('np_level',packet['fields']['support_list']['value']['rows'][0]['values'])


class TemporalTests(unittest.TestCase):
    def test_attack_return_requires_positive_ui_and_same_context(self):
        ctx=dict(session_id='s',quest_attempt_id='a',identity_generation=0,card_generation=0,operation_id='o',enemy_binding_id='e')
        before=dict(frame_id='a',sequence=1,sha256='a'*64);after=dict(frame_id='b',sequence=2,sha256='b'*64)
        ui=dict(detections=[dict(label='attack_button',confidence=.9,xyxy=[1000,500,1200,700])])
        result=attack_end_candidates({'extra':True},{},ui,before,after,ctx,ctx)
        self.assertTrue(result['extra_end_candidate']);self.assertIsNone(result['extra_finished'])
        for banner,boxes,other in [({},ui,ctx),({'extra':True},{'detections':[]},ctx),({'extra':True},ui,dict(ctx,identity_generation=1))]:
            self.assertIsNone(attack_end_candidates(banner,{},boxes,before,after,ctx,other)['attack_end_candidate'])
        self.assertIsNone(attack_end_candidates({'extra':True},{'extra':True},ui,before,after,ctx,ctx)['extra_end_candidate'])

    def test_conflicting_critical_and_blue_number_remain_unknown(self):
        from PIL import Image
        import numpy as np
        with Image.open(ROOT/'evidence/qab_latency_20261020/review-vf1285.png') as im:rgb=np.array(im.convert('RGB'))
        detections=[dict(label='normal_damage_number',confidence=.95,xyxy=[337,343,529,400]),
                    dict(label='critical_damage_popup',confidence=.95,xyxy=[700,400,820,430])]
        result=damage_candidates(rgb,{'detections':detections},{'position':3})
        self.assertTrue(result['conflict']);self.assertIsNone(result['actual_critical_candidate'])
        self.assertNotIn('close_candidate',result)

    def test_bar_color_is_not_phase_index_or_hp(self):
        import numpy as np
        image=np.zeros((50,100,3),dtype='uint8');image[:]=[200,0,200]
        result=bar_palette_candidate(image,[0,0,100,50])
        self.assertEqual(result['color_candidate'],'purple');self.assertIsNone(result['hp']);self.assertIsNone(result['bar_index'])
        image[:]=0
        self.assertIsNone(bar_palette_candidate(image,[0,0,100,50])['color_candidate'])

    def run_pair(self,present_before=None,present_after=True,changed=False):
        context=dict(session_id='s',quest_attempt_id='a',identity_generation=1,card_generation=2,operation_id='o',enemy_binding_id='candidate-boss')
        other=dict(context,operation_id='another') if changed else context
        a=dict(candidates=[dict(present=present_before,search_roi=[0,0,100,100])])
        b=dict(candidates=[dict(present=present_after,search_roi=[0,0,100,100])])
        return temporal_candidates(a,b,context,other,dict(frame_id='a',sequence=1,sha256='a'*64),dict(frame_id='b',sequence=2,sha256='b'*64))

    def test_new_popup_is_candidate_only_and_end_is_unknown(self):
        result=self.run_pair();self.assertTrue(result['break_onset_candidate'])
        for key in ('break_observed','hp','bar_index','attack_finished','extra_finished','no_break_confirmed'):
            self.assertIsNone(result[key])

    def test_missing_persistent_and_new_attack_cannot_prove_break(self):
        for args in [(None,None,False),(True,True,False),(None,True,True)]:
            result=self.run_pair(*args);self.assertIsNone(result['break_onset_candidate']);self.assertIsNone(result['no_break_confirmed'])

    def test_damage_missing_banner_and_extra_never_bind(self):
        import numpy as np
        rgb=np.zeros((720,1280,3),dtype='uint8')
        raw=dict(detections=[dict(label='critical_damage_popup',confidence=.99,xyxy=[400,200,500,240])])
        for banner in ({},{'position':1,'extra':True}):
            self.assertIsNone(damage_candidates(rgb,raw,banner)['actual_critical_candidate'])
        self.assertTrue(damage_candidates(rgb,raw,{'position':1})['actual_critical_candidate'])
        self.assertIsNone(damage_candidates(rgb,{'detections':[]},{'position':1})['actual_critical_candidate'])

    def test_whole_numerals_reject_partial_match_ties_and_clipping(self):
        import cv2
        import numpy as np
        def number(text):
            image=np.zeros((55,125),dtype='uint8');cv2.putText(image,text,(6,40),cv2.FONT_HERSHEY_SIMPLEX,1.2,255,2)
            return image
        refs={7:number('7'),70:number('70'),90:number('90'),100:number('100')}
        self.assertEqual(numeral_candidate(number('70'),refs)['value'],70)
        self.assertIsNone(numeral_candidate(number('70'),{7:refs[7],9:number('9')})['value'])
        self.assertIsNone(numeral_candidate(number('70'),{70:refs[70],90:refs[70]})['value'])
        clipped=number('70');clipped[0,10]=255
        self.assertEqual(numeral_candidate(clipped,refs)['reason'],'clipped_numeral')
        self.assertIsNone(numeral_candidate(number('70'),{70:refs[70]})['value'])


if __name__=='__main__':unittest.main()
