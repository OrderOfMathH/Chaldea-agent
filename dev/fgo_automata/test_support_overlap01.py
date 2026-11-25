"""Scheduling adapter tests; retained pixels and synthetic owners only."""
from copy import deepcopy
from unittest.mock import patch
import unittest
import test_support_native_projection03_v1 as fixture
import support_native_overlap01 as module
import support_native_projection03_v2 as frozen
from owned_task_loop import load_native_support


class SupportOverlapTests(unittest.TestCase):
    def setUp(self):
        self.x=fixture.NativeSupportTests();self.rt,self.f,self.p=self.x.fixture()
        _,self.reader,self.pins=load_native_support()
        self.report=self.reader.analyze(self.f['original_path'],self.rt._check()['handoff']['plan'],
            list_generation='synthetic-current-list',support_snapshot=self.p)
        clock=self.f['capture_started'];self.f['published']=dict(clock,now_ms=2)
        self.f['local_pixel_analysis']=dict(accepted=False,publication_pending_full_guard=True,frame_id=self.f['frame_id'],
            sha256=self.f['sha256'],available_unpublished=dict(clock,now_ms=1),recognition_completed=dict(clock,now_ms=2),
            report=dict(reader_pins=self.pins,role='support_list',pixels=dict(report=self.report,
                list_generation='synthetic-current-list',policy_sha256=self.p['sha256'],plan_sha256='p')))
    def project(self,frame=None,adapter=module):
        with (patch('execution_trial.check'),patch('support_debug_scope.effective',return_value=self.p),
                patch.object(adapter,'native_source_evidence',return_value=dict(explicit_synthetic_source=True))):
            return adapter.project_native_support(self.rt,frame or self.f,self.reader,
                expected_code_sha256=adapter.sha(adapter.__file__),expected_assets_sha256=self.reader.assets_sha256)
    def test_same_projection_as_frozen03_without_second_pixel_call(self):
        original=deepcopy(self.f);original.pop('local_pixel_analysis')
        expected=self.project(original,adapter=frozen)
        with patch.object(self.reader,'analyze',side_effect=AssertionError('must not analyze twice')):
            actual=self.project()
        # These are two actual offline invocations; their durations differ.
        actual['algorithm_report'].pop('elapsed_ms');expected['algorithm_report'].pop('elapsed_ms')
        for key in ('support_rows','controls','algorithm_report','list_generation','support_route','binding','clock','source_evidence'):
            self.assertEqual(actual[key],expected[key],key)
        self.assertFalse(actual['production_accepted'])
    def test_generation_policy_plan_hash_and_clock_refuse(self):
        for key in ('list_generation','policy_sha256','plan_sha256','sha256','reader','clock'):
            f=deepcopy(self.f);candidate=f['local_pixel_analysis']
            if key in ('list_generation','policy_sha256','plan_sha256'):candidate['report']['pixels'][key]='wrong'
            elif key=='sha256':candidate['sha256']='wrong'
            elif key=='reader':candidate['report']['reader_pins']['reader_code_sha256']='wrong'
            else:candidate['recognition_completed']['now_ms']=3
            with self.subTest(key=key),self.assertRaises(ValueError):self.project(f)
    def test_STOP_and_expired_current_owner_reject_before_candidate(self):
        for reason in ('STOP','owned_frame_expired'):
            self.rt.validate_frame.side_effect=ValueError(reason)
            with self.subTest(reason=reason),self.assertRaisesRegex(ValueError,reason):self.project()
    def test_missing_generation_never_mints_selection(self):
        self.rt.entry_session=None;f=deepcopy(self.f);b=f['local_pixel_analysis']['report']['pixels'];b['list_generation']=None
        b['report']=self.reader.analyze(f['original_path'],self.rt._check()['handoff']['plan'],list_generation=None,support_snapshot=self.p)
        out=self.project(f);self.assertEqual(out['support_rows'],[]);self.assertEqual(out['controls'],[])


if __name__=='__main__':unittest.main()
