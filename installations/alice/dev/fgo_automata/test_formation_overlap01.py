"""Explicit synthetic owner doubles: current formation routing, never a device."""
from copy import deepcopy
from unittest.mock import Mock,patch
import unittest
import test_team_prep_native03_v1 as prior
from owned_team_loop import current_native_formation,capture_formation,formation_pixels

class FormationOverlapTests(unittest.TestCase):
    def fixture(self):
        rt,frame=prior.NativePrepTests().runtime()
        vision=Mock();pins={'module':'synthetic_fixed_reader','code_sha256':'synthetic'}
        report=dict(frame_sha256=frame['sha256'],scene='team_formation_configuration',controls=[
            dict(role='team_swap_slots',frame_id=frame['frame_id'],binding=None,accepted=False)])
        return rt,frame,vision,pins,report

    def project(self,rt,f,v,p,report):
        with patch('execution_entry_reconcile.load_reader',return_value=(v,p)), \
             patch('owned_team_loop.native_projection'), \
             patch('support_native_overlap01.verified_source_after_publication',return_value={'synthetic':True}), \
             patch('owned_team_loop.formation_pixels',return_value=report),patch('execution_trial.check') as check:
            out=current_native_formation(rt,f,v,p,'team_swap_slots')
        return out,check

    def test_current_control_preserves_three_frame_checks_two_trial_checks_and_binding(self):
        rt,f,v,p,r=self.fixture();out,check=self.project(rt,f,v,p,r)
        self.assertEqual(rt.validate_frame.call_count,3);self.assertEqual(check.call_count,2)
        self.assertFalse(out['production_accepted']);self.assertEqual(rt._pin_native.call_count,1)
        self.assertEqual(out['clock']['captured_ms'],f['capture_started']['now_ms'])
        self.assertEqual(out['controls'][0]['binding']['quest_attempt_id'],rt.task_binding['quest_attempt_id'])

    def test_unknown_stale_pending_wrong_attempt_and_final_STOP_never_pin(self):
        for case in ('unknown','missing_control','old_sha','stale','pending','attempt','final_STOP'):
            rt,f,v,p,r=self.fixture()
            if case=='unknown':r['scene']=None
            if case=='missing_control':r['controls']=[]
            if case=='old_sha':r['frame_sha256']='old'
            if case=='stale':rt.validate_frame.side_effect=ValueError('stale')
            if case=='pending':rt.entry_session.state['pending']={'kind':'already_dispatched'}
            if case=='attempt':rt.entry_session.state['context']['quest_attempt_id']='another'
            if case=='final_STOP':rt.validate_frame.side_effect=[b'png',b'png',ValueError('STOP')]
            with self.subTest(case=case),self.assertRaises(ValueError):self.project(rt,f,v,p,r)
            rt._pin_native.assert_not_called()

    def test_capture_uses_original_owner_and_distinguishes_returned_team_pixels(self):
        rt,f,v,p,r=self.fixture();v.analyze_returned_team.return_value=r
        def capture(request_id,**kw):
            callback=kw['_local_pixels'];self.assertTrue(callable(callback.source_probe))
            return callback('synthetic.png','synthetic-frame')
        rt.capture=Mock(side_effect=capture)
        with patch('execution_entry_reconcile.load_reader',return_value=(v,p)):
            out=capture_formation(rt,'request',v,p,'team_confirm_formation',after=True)
        self.assertEqual(out['role'],'after:team_confirm_formation')
        rt.capture.assert_called_once();v.analyze_returned_team.assert_called_once_with('synthetic.png');v.analyze.assert_not_called()
        f['local_pixel_analysis']={}
        with self.assertRaisesRegex(ValueError,'candidate_unbound'):
            formation_pixels(f,v,p,'team_confirm_formation',after=False)

if __name__=='__main__':unittest.main()
