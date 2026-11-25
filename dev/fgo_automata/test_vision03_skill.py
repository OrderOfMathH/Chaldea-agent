"""Offline boundary and retained-frame regressions. Never device acceptance."""
from copy import deepcopy
import json
from pathlib import Path
import sys
import tempfile
import unittest

import numpy as np
from PIL import Image

from vision03_skill import ROOT,APP,SkillPageReader,project_candidates,cooldown_change
from vision03_skill_data import default_catalog,validate_catalog,local_path,metrics
sys.path[:0]=[str(ROOT/'dev'),str(ROOT/'dev/codex_bridge')]


class SkillVisionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.reader=SkillPageReader();cls.catalog=default_catalog()
        cls.rows={r['sample_id']:r for r in cls.catalog['samples']}
        cls.pred={sid:cls.reader.predict_path(local_path(row['image']),row['viewport'],sid,row['region'],row.get('frame_id')) for sid,row in cls.rows.items()}

    def test_retained_scene_and_hud(self):
        pred=self.pred['t1-before']
        self.assertEqual((pred['scene'],pred['wave'],pred['turn']),('battle_skill_page',1,1))
        self.assertEqual(pred['front_identity'],[None]*3)

    def test_positive_cooldown_does_not_bind_identity(self):
        row=self.pred['t1-after']['skills'][0]
        self.assertIs(row['cooldown_marker'],True)
        self.assertIs(row['available'],False)
        for key in ('owner','source_action_id','cooldown'):self.assertIsNone(row[key])

    def test_absence_never_means_ready(self):
        for row in self.pred['t1-before']['skills']:
            self.assertIsNone(row['cooldown_marker']);self.assertIsNone(row['available'])

    def test_animation_cannot_supply_skills(self):
        pred=self.pred['t1-animation']
        self.assertIsNone(pred['scene']);self.assertEqual(pred['skills'],[])

    def test_unassigned_04_animation_not_skill_page(self):
        for sid,pred in self.pred.items():
            if sid.startswith('04-'):
                self.assertIsNone(pred['scene']);self.assertEqual(pred['skills'],[])

    def test_partial_font_bank_abstains(self):
        self.assertEqual(self.reader.manifest['unsupported_glyphs'],[0,2,6,7,8,9])
        self.assertIsNone(self.pred['qab-page']['turn'])
        self.assertIsNone(self.pred['bbq-restored']['wave'])

    def test_clipped_and_empty_number(self):
        self.assertIsNone(self.reader.number(np.zeros((40,40,3),dtype='uint8'),[0,0,40,40])['value'])
        glyph=self.reader.digits[1]*255
        rgb=np.repeat(glyph[:,:,None],3,axis=2)
        self.assertIsNone(self.reader.number(rgb,[0,0,rgb.shape[1],rgb.shape[0]])['value'])

    def test_explicit_viewport_region(self):
        row=self.rows['t1-before'];path=local_path(row['image'])
        with self.assertRaises(ValueError):self.reader.predict_path(path)
        with self.assertRaises(ValueError):self.reader.predict_path(path,[-1,0,900,512])
        result=self.reader.predict_path(path,row['viewport'],region='CN')
        self.assertEqual(result['reason'],'unsupported_region');self.assertIsNone(result['scene'])

    def test_projection_does_not_fill_plan_values(self):
        packet=project_candidates(self.pred['t1-before'],{'wave':9,'turn':99,'member1':'plan-only'}).packet
        self.assertEqual(packet['fields']['battle_context']['value'],dict(wave=1,turn=1))
        self.assertEqual(packet['fields']['scene']['value'],'battle_attack_marker')
        for key in ('party_slots','cards','skills','np'):self.assertEqual(packet['fields'][key]['status'],'unknown')
        self.assertIsNone(packet['clock']);self.assertFalse(packet['verified_for_execution'])
        self.assertEqual(packet['models']['skill_page'],self.pred['t1-before']['producer'])

    def test_changed_source_rejected(self):
        pred=deepcopy(self.pred['t1-before']);pred['frame']['sha256']='0'*64
        with self.assertRaisesRegex(ValueError,'changed'):project_candidates(pred,{})

    def test_receipt_keeps_original_frame_clock_and_lifecycle(self):
        from codex_bridge.observation_contract import ENVELOPE,validate_shape
        row=self.rows['04-current-1'];ref=row['capture_ref']
        receipt=json.loads(local_path(ref['path']).read_text(encoding='utf-8'))[ref['index']]['receipt']
        packet=project_candidates(self.pred['04-current-1'],receipt['binding'])
        envelope=packet.envelope(receipt);validate_shape(envelope,ENVELOPE)
        for key in ('clock','frame','lifecycle','binding'):self.assertEqual(envelope[key],receipt[key])
        bad=deepcopy(receipt);bad['frame']['frame_id']='different-request'
        with self.assertRaises(ValueError):packet.envelope(bad)

    def test_bridge_actual_png_packet(self):
        from candidate_reader import read_candidates
        packet=project_candidates(self.pred['04-current-1'],{}).packet
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'packet.json';p.write_text(json.dumps(packet),encoding='utf-8')
            result=read_candidates(p,ROOT)
        self.assertEqual(result['status'],'historical_candidate');self.assertFalse(result['live_observation'])

    def test_v2_06_upgrade_keeps_unknown_controls_and_clock(self):
        from contract_v2 import upgrade_envelope,ENVELOPE_V2
        from observation_contract import validate_shape
        row=self.rows['04-current-1'];ref=row['capture_ref']
        receipt=json.loads(local_path(ref['path']).read_text(encoding='utf-8'))[ref['index']]['receipt']
        v1=project_candidates(self.pred['04-current-1'],receipt['binding']).envelope(receipt)
        v2=upgrade_envelope(v1);validate_shape(v2,ENVELOPE_V2)
        self.assertEqual(v2['clock'],receipt['clock'])
        for key in ('controls','target_effects','previous_step_effect','selected_entities'):
            self.assertEqual(v2['fields'][key]['status'],'unknown')

    def test_bridge_rejects_retained_jpeg_disguised_as_png(self):
        from candidate_reader import read_candidates
        packet=project_candidates(self.pred['t1-before'],{}).packet
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'packet.json';p.write_text(json.dumps(packet),encoding='utf-8')
            with self.assertRaisesRegex(ValueError,'png_header'):read_candidates(p,ROOT)

    def pair(self):
        before,after=self.pred['t1-before'],self.pred['t1-after']
        context=dict(session_id='offline',quest_attempt_id='t1',identity_generation=0,card_generation=0,operation_id='pair')
        order=dict(before_sha256=before['frame']['sha256'],after_sha256=after['frame']['sha256'],before_sequence=0,after_sequence=2,battle_family='T1-20261019-whole-battle')
        return before,after,context,order

    def test_pair_only_newly_detected_candidate(self):
        before,after,ctx,order=self.pair();result=cooldown_change(before,after,ctx,ctx,order)
        self.assertTrue(result['context_bound']);self.assertEqual(len(result['changes']),1)
        self.assertEqual(result['changes'][0]['skill_slot'],1)
        self.assertIsNone(result['changes'][0]['previous_available']);self.assertFalse(result['verified_effect'])

    def test_pair_requires_order_generation_wave_and_producer(self):
        before,after,ctx,order=self.pair()
        self.assertEqual(cooldown_change(before,after,ctx,ctx)['changes'],[])
        self.assertEqual(cooldown_change(after,before,ctx,ctx,order)['changes'],[])
        for key in ('identity_generation','card_generation','quest_attempt_id','operation_id'):
            different=dict(ctx);different[key]='changed'
            self.assertEqual(cooldown_change(before,after,ctx,different,order)['changes'],[])
        for key in ('wave','turn','producer'):
            different=deepcopy(after);different[key]=None
            self.assertEqual(cooldown_change(before,different,ctx,ctx,order)['changes'],[])

    def test_catalog_no_independent_promotion(self):
        audit=validate_catalog(self.catalog)
        self.assertEqual(audit['independent_battles'],0);self.assertEqual(audit['unassigned_frames'],4)
        for split in ('validation','independent_test'):
            bad=deepcopy(self.catalog);bad['samples'][0]['split']=split
            with self.assertRaises(ValueError):validate_catalog(bad)

    def test_renamed_family_rejected(self):
        bad=deepcopy(self.catalog);bad['samples'][1]['battle_family']='new-name'
        with self.assertRaisesRegex(ValueError,'ancestry renamed'):validate_catalog(bad)

    def test_bad_labels_and_hash_rejected(self):
        for key,value in [('sha256','0'*64),('sample_id',self.catalog['samples'][1]['sample_id'])]:
            bad=deepcopy(self.catalog);bad['samples'][0][key]=value
            with self.assertRaises(ValueError):validate_catalog(bad)
        bad=deepcopy(self.catalog);bad['samples'][0]['annotation']['labels']['turn']=True
        with self.assertRaises(ValueError):validate_catalog(bad)
        bad=deepcopy(self.catalog);bad['samples'][3]['annotation']['labels']['cooldown_marker'][0]=False
        with self.assertRaises(ValueError):validate_catalog(bad)

    def test_04_needs_family_review_not_new_capture_name(self):
        bad=deepcopy(self.catalog)
        for row in bad['samples']:
            if row['split']=='unassigned':row['split']='independent_test';row['battle_family']='claimed-new'
        with self.assertRaises(ValueError):validate_catalog(bad)

    def test_metrics_report_missing_positives_not_fake_ready(self):
        labels=dict(scene='battle_skill_page',wave=1,turn=1,cooldown_marker=[True,False]+[None]*7)
        pred=dict(scene=None,wave=None,turn=2,skills=[])
        result=metrics([dict(labels=labels,prediction=pred)])
        self.assertEqual(result['cooldown_marker']['missed'],1)
        self.assertEqual(result['cooldown_marker']['abstained_negative'],1)
        self.assertEqual(result['turn']['conflict'],1)
        self.assertIsNone(result['wave']['conditional_accuracy'])


if __name__=='__main__':unittest.main()
