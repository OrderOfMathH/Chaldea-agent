"""New targeted tests only; fixtures below are synthetic, not game evidence."""
from copy import deepcopy
from pathlib import Path
import unittest
from PIL import Image
import numpy as np

from vision03_event_gaps import (PixelReferences,NPVisualTrack,identity_delta,image_transition,
    skill_effect_cues,canonical,original_roi,attach_event_gaps,saber_status_search)

APP=Path(__file__).resolve().parent


def frame(n,t=None,source='SYNTHETIC'):
    return dict(frame_id=source+':'+str(n),source_sha256=source,frame_index=n,pts_seconds=str(n/60 if t is None else t))


def hit(label):return dict(matches=[dict(label=label)])
EMPTY=dict(matches=[])
PANELS=dict(enemy_name_count_candidate=0)
CUES=dict(red_cutin_candidate=True,hit_effect_candidate=True)


class NPTrackTests(unittest.TestCase):
    def setUp(self):self.track=NPVisualTrack()

    def begin(self,actor='fsr-iori'):
        return self.track.feed(frame(0,0),hit(actor),EMPTY,EMPTY,dict(red_cutin_candidate=False,hit_effect_candidate=False),PANELS)

    def test_title_does_not_assign_victim(self):
        r=self.begin();self.assertEqual(r['actor_candidate'],'fsr-iori');self.assertEqual(r['affected_member_candidates'],[])
        self.assertIsNone(r['event_complete'])

    def test_actor_and_cutin_required_not_just_victim_or_HP(self):
        self.begin();r=self.track.feed(frame(1),EMPTY,EMPTY,hit('fsr-bx'),CUES,PANELS)
        self.assertEqual(r['affected_member_candidates'],[]);self.assertIsNone(r['local_BX_failure_candidate'])

    def test_BX_positive_local_failure_candidate_only(self):
        self.begin();r=self.track.feed(frame(1),EMPTY,hit('fsr-iori'),hit('fsr-bx'),CUES,PANELS)
        self.assertTrue(r['local_BX_failure_candidate']);self.assertEqual(r['recipient_coverage'],'unknown');self.assertFalse(r['runtime_accepted'])

    def test_Merlin_positive_never_proves_BX_exclusion(self):
        self.begin();r=self.track.feed(frame(1),EMPTY,hit('fsr-iori'),hit('fsr-merlin'),CUES,PANELS)
        self.assertEqual(r['affected_member_candidates'],['fsr-merlin']);self.assertIsNone(r['local_BX_failure_candidate']);self.assertIsNone(r['event_complete'])

    def test_no_NP_failure_from_target_camera_or_no_hit_effect(self):
        self.begin();r=self.track.feed(frame(1),EMPTY,hit('fsr-iori'),hit('fsr-bx'),dict(red_cutin_candidate=False,hit_effect_candidate=True),PANELS)
        self.assertEqual(r['affected_member_candidates'],[])

    def test_Archer_np_cannot_be_merged_into_Iori(self):
        self.begin();self.track.feed(frame(1),hit('fsr-archer'),EMPTY,EMPTY,dict(red_cutin_candidate=False,hit_effect_candidate=False),PANELS)
        r=self.track.feed(frame(2),EMPTY,hit('fsr-iori'),hit('fsr-bx'),CUES,PANELS)
        self.assertEqual(r['actor_candidate'],'fsr-archer');self.assertIsNone(r['local_BX_failure_candidate'])

    def test_later_normal_attack_without_red_cutin_does_not_backfill_NP(self):
        self.begin();r=self.track.feed(frame(1),EMPTY,hit('fsr-iori'),hit('fsr-bx'),dict(red_cutin_candidate=False,hit_effect_candidate=True),PANELS)
        self.assertEqual(r['affected_member_candidates'],[])

    def test_adjacent_actor_carry_keeps_duplicate_PTS_distinct(self):
        self.begin();self.track.feed(frame(1,1),EMPTY,hit('fsr-iori'),EMPTY,CUES,PANELS)
        r=self.track.feed(frame(2,1),EMPTY,EMPTY,hit('fsr-bx'),CUES,PANELS)
        self.assertTrue(r['local_BX_failure_candidate']);self.assertEqual(r['adjacent_actor_evidence_frame']['frame_index'],1)

    def test_sparse_actor_cannot_be_carried(self):
        self.begin();self.track.feed(frame(1,1),EMPTY,hit('fsr-iori'),EMPTY,CUES,PANELS)
        r=self.track.feed(frame(5,1.1),EMPTY,EMPTY,hit('fsr-bx'),CUES,PANELS)
        self.assertEqual(r['affected_member_candidates'],[])

    def test_wrong_source_timeback_and_timeout_invalidate(self):
        for f in [frame(1,1,source='OTHER'),frame(0,0),frame(1000,20)]:
            self.track=NPVisualTrack();self.begin();r=self.track.feed(f,EMPTY,hit('fsr-iori'),hit('fsr-bx'),CUES,PANELS)
            self.assertIsNone(r['actor_candidate']);self.assertIsNone(r['local_BX_failure_candidate'])

    def test_conflicting_native_titles_unknown(self):
        self.begin();r=self.track.feed(frame(1),dict(matches=[dict(label='fsr-iori'),dict(label='fsr-archer')]),EMPTY,EMPTY,CUES,PANELS)
        self.assertEqual(r['reason'],'conflicting_NP_titles');self.assertIsNone(r['actor_candidate'])

    def test_HUD_return_is_only_interval_hint(self):
        self.begin();self.track.feed(frame(1),EMPTY,hit('fsr-iori'),hit('fsr-merlin'),CUES,PANELS)
        r=self.track.feed(frame(2),EMPTY,EMPTY,EMPTY,dict(red_cutin_candidate=False,hit_effect_candidate=False),dict(enemy_name_count_candidate=2))
        self.assertEqual(r['end_interval_candidate'],[1,2]);self.assertIsNone(r['event_complete'])


class CoverageAndIdentityTests(unittest.TestCase):
    def test_duplicate_names_no_silent_last_entity_wins(self):
        a=dict(matches=[dict(label='same',canonical_roi=[0,0,50,10]),dict(label='same',canonical_roi=[100,0,50,10])])
        r=identity_delta(a,a);self.assertIsNone(r['new_name_candidates']);self.assertIsNone(r['member_retired'])

    def test_name_disappearance_and_new_front_are_not_death_or_replacement(self):
        a=dict(matches=[dict(label='merlin',canonical_roi=[0,0,50,10])]);b=dict(matches=[dict(label='new',canonical_roi=[100,0,50,10])])
        r=identity_delta(a,b);self.assertEqual(r['new_name_candidates'],['new']);self.assertEqual(r['missing_name_candidates'],['merlin'])
        self.assertIsNone(r['member_retired']);self.assertIsNone(r['reserve_entry']);self.assertIsNone(r['guts'])

    def test_stable_pixels_do_not_prove_skill_end(self):
        rgb=np.zeros((720,1280,3),np.uint8);r=image_transition(rgb,rgb,frame(1),frame(2),[0,0,50,50])
        self.assertTrue(r['stable_appearance_candidate']);self.assertIsNone(r['settled']);self.assertIsNone(r['event_end'])

    def test_source_change_invalidates_stability(self):
        rgb=np.zeros((720,1280,3),np.uint8);r=image_transition(rgb,rgb,frame(1),frame(2,source='OTHER'),[0,0,50,50])
        self.assertEqual(r['reason'],'source_or_frame_order_changed')

    def test_author_caption_band_does_not_feed_effect_feature(self):
        a=np.zeros((720,1280,3),np.uint8);b=a.copy();b[260:430]=[255,150,0]
        self.assertEqual(skill_effect_cues(a)['orange_effect_pixel_ratio'],skill_effect_cues(b)['orange_effect_pixel_ratio'])

    def test_unsupported_aspect_and_outside_ROI_rejected(self):
        with self.assertRaises(ValueError):canonical(Image.new('RGB',(100,100)))
        with self.assertRaises(ValueError):original_roi([0,0,1500,20],1920,1080)
        self.assertEqual(original_roi([250,98,242,53],1920,1080),[375,147,363,80])

    def test_wrong_frame_cannot_attach_to_original_packet(self):
        packet=dict(frame=dict(frame_id='a',sha256='x',width=1920,height=1080),diagnostics={},models={})
        prediction=dict(frame=dict(frame_id='b',image={'sha256':'x'},width=1920,height=1080))
        with self.assertRaises(ValueError):attach_event_gaps(packet,prediction)


class PixelReferenceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.refs=PixelReferences(APP/'evidence/fsr_recognition03_gaps_20261028/assets-04/manifest.json')

    def test_duplicate_enemy_name_glyphs_are_detected_as_ambiguous(self):
        r,t,_,_=next(x for x in self.refs.rows if x[0]['kind']=='enemy_name' and x[0]['label']=='fsr-saber')
        rgb=np.zeros((720,1280,3),np.uint8);color=self.refs.colors[r['template_id']]
        rgb[17:17+color.shape[0],100:100+color.shape[1]]=color;rgb[17:17+color.shape[0],400:400+color.shape[1]]=color
        result=self.refs.glyphs(rgb,'enemy_name',[0,8,980,42],minimum=.84)
        self.assertEqual(len([x for x in result['matches'] if x['label']=='fsr-saber']),2)

    def test_name_reorder_is_observed_from_pixels(self):
        r,_,_,_=next(x for x in self.refs.rows if x[0]['kind']=='enemy_name' and x[0]['label']=='fsr-iori')
        color=self.refs.colors[r['template_id']];a=np.zeros((720,1280,3),np.uint8);b=a.copy()
        a[17:17+color.shape[0],100:100+color.shape[1]]=color;b[17:17+color.shape[0],400:400+color.shape[1]]=color
        aa=self.refs.glyphs(a,'enemy_name',[0,8,980,42]);bb=self.refs.glyphs(b,'enemy_name',[0,8,980,42])
        self.assertIn('fsr-iori',identity_delta(aa,bb)['moved_names'])

    def test_ambiguous_saber_name_cannot_start_status_search(self):
        names=dict(matches=[dict(label='fsr-saber'),dict(label='fsr-saber')])
        r=saber_status_search(np.zeros((720,1280,3),np.uint8),names,None)
        self.assertIsNone(r['presence']);self.assertFalse(r['search_complete'])

    def test_empty_frame_no_title_or_costume_identity(self):
        rgb=np.zeros((720,1280,3),np.uint8)
        self.assertEqual(self.refs.glyphs(rgb,'np_title',[440,598,410,90])['matches'],[])
        self.assertEqual(self.refs.costume_patches(rgb,[0,130,540,570])['matches'],[])


if __name__=='__main__':unittest.main()
