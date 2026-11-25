"""04 offline semantic boundaries and real decode/PTS/crop tests; no devices."""
from copy import deepcopy
from fractions import Fraction
from pathlib import Path
import tempfile
import unittest

from evidence04 import (check_package,tri_gate,unique_target,same_context,delta,recovery_report,
    index_video,extract,attach_extraction,empty_package,read,save,ref)
from evidence04_examples import synthetic_package,window_example,context


class AnnotationBoundaries(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp=tempfile.TemporaryDirectory();cls.root=Path(cls.temp.name)
        cls.package=synthetic_package(cls.root)

    @classmethod
    def tearDownClass(cls):cls.temp.cleanup()

    def reasons(self,p):return [e['reason'] for e in check_package(p)['errors']]

    def mutate_label(self,name,**changes):
        p=deepcopy(self.package);row=next(l for l in p['labels'] if l['label_id']==name);row.update(changes);return p

    def test_formats_and_three_official_02_contracts(self):self.assertTrue(check_package(self.package)['valid'])

    def test_unknown_never_false_and_partial_failure_still_blocks(self):
        self.assertEqual(tri_gate(['pass','unknown']),'unknown')
        self.assertEqual(tri_gate(['pass','fail','unknown']),'fail')
        self.assertEqual(tri_gate([]),'unknown')
        self.assertEqual(tri_gate(['fail','unknown'],'any'),'unknown')

    def test_no_detection_cannot_prove_absence(self):
        self.assertIn('insufficient_positive_or_negative_evidence',self.reasons(self.mutate_label('B-not-detected',truth=True,result='pass')))

    def test_absence_requires_complete_search_and_settlement(self):
        p=self.mutate_label('B-reliable-absence',coverage='partial',settled=False)
        self.assertIn('absence_requires_complete_settled_search',self.reasons(p))

    def test_no_miss_cannot_prove_skill_success(self):
        self.assertIn('insufficient_positive_or_negative_evidence',self.reasons(self.mutate_label('C-no-MISS',truth=True,result='pass')))

    def test_each_effect_needs_operation_target_and_effect(self):
        self.assertIn('effect_specific_operation_target_proof_required',self.reasons(self.mutate_label('C-effect1',effect_ref=None)))

    def test_hp0_guts_and_portrait_loss_do_not_prove_death(self):
        self.assertIn('insufficient_positive_or_negative_evidence',self.reasons(self.mutate_label('D-hp0',truth=True,result='pass')))
        self.assertIn('hp0_guts_swap_not_confirmed_retirement',self.reasons(self.mutate_label('D-retired',party_fact=dict(life='alive',retirement='not_retired'))))

    def test_swap_cannot_be_reserve_replacement(self):
        p=deepcopy(self.package);row=next(l for l in p['labels'] if l['label_id']=='D-entry');row['party_fact']['entry_kind']='swap'
        self.assertIn('swap_or_retreat_not_reserve_replacement',self.reasons(p))

    def test_prediction_not_actual_frontline(self):
        self.assertIn('prediction_or_user_explanation_not_actual_truth',self.reasons(self.mutate_label('D-entry',fact_origin='prediction')))

    def test_unconfigured_slot_policy_not_any(self):
        self.assertIn('slot_policy_pending_is_not_any',self.reasons(self.mutate_label('D-entry',slot_policy='pending')))

    def test_specified_cause_needs_enemy_victim_event_binding(self):
        self.assertIn('specified_death_cause_binding_required',self.reasons(self.mutate_label('D-retired',required_cause_mode='specified_event')))

    def test_cause_not_inferred_from_disappearance(self):
        self.assertIn('cause_not_established_by_state_disappearance',self.reasons(self.mutate_label('A-retained',attributed_cause='natural_expiry')))

    def test_baseline_cannot_cross_attempt(self):
        p=deepcopy(self.package);p['labels'][0]['baseline']['context']['attempt_id']='SL-new'
        self.assertIn('baseline_identity_or_generation_mismatch',self.reasons(p))

    def test_shared_icon_does_not_identify_instances(self):
        self.assertIn('icon_is_not_state_instance',self.reasons(self.mutate_label('A-retained',state_instances_reviewed=False)))

    def test_current_counts_1_through_6_without_name_merging(self):
        for count in range(1,7):
            p=deepcopy(self.package);row=p['identities'][0];template=row['enemies'][0]
            row['enemies']=[dict(template,entity_id='SYNTHETIC-e'+str(i),logical_enemy_ref='SYNTHETIC-l'+str(i),
                top_bar=dict(row=1+i//3,column=1+i%3,display_index=i+1,roi_id='synthetic-topbar')) for i in range(count)]
            row['observed_enemy_count']=count
            self.assertTrue(check_package(p)['valid'],count)

    def test_duplicate_runtime_entity_rejected_for_same_names(self):
        p=deepcopy(self.package);p['identities'][0]['enemies'][1]['entity_id']=p['identities'][0]['enemies'][0]['entity_id']
        self.assertIn('same_name_enemies_need_distinct_entities',self.reasons(p))

    def test_sl_wave_and_reinforcement_invalidate_old_entities(self):
        for key,value in [('attempt_id','after-SL'),('wave',2),('appearance_id','reinforcement'),('identity_generation',2)]:
            p=deepcopy(self.package);new=deepcopy(p['identities'][0]);new['observation_id']='later';new['context'][key]=value;p['identities'].append(new)
            self.assertIn('runtime_entity_reused_after_scope_change',self.reasons(p))

    def test_unique_enemy_needs_complete_bound_selectable_entity(self):
        row=deepcopy(self.package['identities'][0]);row['enemies']=row['enemies'][:1]
        result=unique_target(row,'SYNTHETIC-foe-1');self.assertEqual(result['result'],'pass');self.assertFalse(result['extra_target_click'])
        row['roster_complete']=None;self.assertEqual(unique_target(row,'SYNTHETIC-foe-1')['result'],'unknown')

    def test_break_enemy_phase_not_enemy_turn_end(self):
        p=deepcopy(self.package);p['events'][2]['phase']='enemy_action_end'
        self.assertIn('event_phase_mismatch',self.reasons(p))

    def test_whole_battle_and_sl_series_cannot_cross_splits(self):
        p=deepcopy(self.package);s=dict(p['sources'][0],source_id='second',split='train');p['sources'].append(s)
        self.assertTrue(any('cross_split' in r or 'cross_family_split' in r for r in self.reasons(p)))

    def test_transcode_parent_cannot_escape_family(self):
        p=deepcopy(self.package);s=dict(p['sources'][0],source_id='transcoded',battle_family='renamed',sl_series_id=None,
            parent_sha256=[p['sources'][0]['file']['sha256']]);p['sources'].append(s)
        self.assertIn('transcode_or_slice_cross_family_split',self.reasons(p))

    def test_alias_and_ancestor_training_contamination(self):
        p=deepcopy(self.package);s=p['sources'][0];s['role']='retained_image';s['split']='independent_test';s['battle_family']='alias'
        p['family_aliases']={'alias':'canonical'};p['training_families']=['canonical']
        self.assertIn('model_ancestry_contamination',self.reasons(p))

    def test_layout_reference_cannot_be_coordinate_calibration_or_live(self):
        p=deepcopy(self.package);p['sources'][0].update(role='layout_reference',coordinate_calibration=True);p['frames'][0]['observation_kind']='game_observation'
        reasons=self.reasons(p);self.assertIn('layout_reference_not_device_calibration',reasons);self.assertIn('layout_cannot_be_runtime_observation',reasons)

    def test_no_executable_promotion(self):
        p=deepcopy(self.package);p['device_dispatch']=True
        self.assertIn('annotation_must_not_authorize_dispatch',self.reasons(p))


class TimingBoundaries(unittest.TestCase):
    def test_pts_and_host_ms_not_subtracted(self):
        report=recovery_report(window_example())
        self.assertIsNone(report['measures']['failure_to_close_request']['value_ms'])
        self.assertEqual(report['measures']['event_to_reliable_failure']['value_ms'],120)
        self.assertEqual(report['measures']['close_request_to_first_absence_upper_bound']['value_ms'],50)
        self.assertFalse(report['window_accepted'])

    def test_close_return_not_actual_exit(self):
        trial=window_example();trial['process_absence']['query_succeeded']=False
        report=recovery_report(trial)
        self.assertEqual(report['measures']['close_request_to_return']['value_ms'],30)
        self.assertIsNone(report['measures']['close_request_to_first_absence_upper_bound']['value_ms'])

    def test_real_process_absence_requires_log(self):
        trial=window_example();trial['evidence_scope']='annotation_only'
        self.assertIsNone(recovery_report(trial)['measures']['close_request_to_first_absence_upper_bound']['value_ms'])

    def test_missing_host_boot_and_negative_duration_rejected(self):
        clocks={'a':dict(kind='host_monotonic',unit='ms',host_id='h',boot_id=None,domain_id='d')}
        self.assertIsNone(delta(dict(clock_id='a',value=1),dict(clock_id='a',value=2),clocks)['value_ms'])
        clocks['a']['boot_id']='b'
        self.assertEqual(delta(dict(clock_id='a',value=3),dict(clock_id='a',value=2),clocks)['reason'],'reversed_time')

    def test_already_effective_action_cannot_be_replayed(self):
        trial=window_example();trial['recovered'].update(already_effective_action_refs=['skill1'],replay_action_refs=['skill1'])
        self.assertIn('replay_of_already_effective_action',recovery_report(trial)['recovery_blockers'])


class VideoPipeline(unittest.TestCase):
    def test_variable_pts_full_frame_crop_hash_and_tampering(self):
        import av
        from PIL import Image
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);video=root/'SYNTHETIC-vfr.mkv'
            with av.open(str(video),'w') as container:
                stream=container.add_stream('ffv1',rate=25);stream.width=64;stream.height=48;stream.pix_fmt='yuv420p'
                stream.codec_context.time_base=Fraction(1,1000)
                for n,pts in enumerate([0,40,160,360]):
                    frame=av.VideoFrame.from_image(Image.new('RGB',(64,48),(n*30,20,70)))
                    frame.pts=pts;frame.time_base=Fraction(1,1000)
                    for packet in stream.encode(frame):container.mux(packet)
                for packet in stream.encode():container.mux(packet)
            index=index_video(video,root/'index')
            self.assertEqual([Fraction(r['pts_seconds']) for r in index['frames']],[Fraction(n,1000) for n in [0,40,160,360]])
            extracted=extract(root/'index/index.json',root/'frames',pts_start='4/100',pts_end='16/100',roi=[1,2,16,12])
            self.assertEqual([r['frame_index'] for r in extracted['frames']],[1,2])
            with Image.open(extracted['frames'][0]['roi']['image']['path']) as crop:self.assertEqual(crop.size,(16,12))
            package=empty_package();package['sources']=[dict(source_id='FSR',availability='missing',file=None,battle_family=None,split='unassigned')]
            package=attach_extraction(package,root/'frames/frames.json','FSR')
            self.assertTrue(check_package(package)['valid'])
            package['frames'][0]['pts']+=1
            self.assertIn('pts_or_frame_mapping_modified',[e['reason'] for e in check_package(package)['errors']])
            with self.assertRaises(FileExistsError):index_video(video,root/'index')
            with self.assertRaises(ValueError):extract(root/'index/index.json',root/'badbudget',indices=[0,1],max_frames=1)
            with video.open('ab') as file:file.write(b'tampered')
            with self.assertRaises(ValueError):extract(root/'index/index.json',root/'tampered',indices=[0])


if __name__=='__main__':unittest.main(verbosity=2)
