"""Source-time separation and refusal tests; synthetic joins only."""
from copy import deepcopy
import unittest
from unittest.mock import patch
import inspect_cards03_v1 as m
import test_card_appearance_join03 as original_tests

class InspectCardJoinTests(unittest.TestCase):
    def fixture(self):
        prior=original_tests.CardJoinTests();prior.data()
        pre=deepcopy(prior.marker);pre.update(frame_id='synthetic-preinspect',frame_sha256='b'*64,scene='battle_attack_marker')
        current=deepcopy(prior.marker)
        current['front_appearances']=[dict(front_slot=i,appearance_atlas_id=None) for i in (1,2,3)]
        proof=dict(preinspect_marker=pre,current_marker=current,initial_party_proof=prior.cont)
        return prior.fast,proof
    def test_current_faces_join_prior_names_without_faking_current_names(self):
        fast,proof=self.fixture();r=m._join_inspect_fast(fast,proof)
        self.assertEqual([c['owner'] for c in r['cards']],['a']*5)
        self.assertEqual(r['identity_name_source_frame'],'synthetic-preinspect')
        self.assertEqual(r['current_face_source_frame'],'synthetic-only');self.assertFalse(r['current_name_pixels_claimed'])
        self.assertTrue(all(f['appearance_atlas_id'] is None for f in proof['current_marker']['front_appearances']))
    def test_no_selectability_or_entities_and_old_face_frame_rejected(self):
        fast,proof=self.fixture();fast['cards'][0].update(selectable=True,entity_id='caller-fake')
        r=m._join_inspect_fast(fast,proof);self.assertIsNone(r['cards'][0]['selectable']);self.assertIsNone(r['cards'][0]['entity_id'])
        fast['frame_id']='synthetic-preinspect'
        with self.assertRaisesRegex(ValueError,'same_current'):m._join_inspect_fast(fast,proof)
    def test_unknown_preinspect_name_cannot_choose_bank_from_plan(self):
        fast,proof=self.fixture();proof['preinspect_marker']['front_appearances'][0]['appearance_atlas_id']=None
        with self.assertRaisesRegex(ValueError,'unknown_or_changed'):m._join_inspect_fast(fast,proof)

    def test_actual_fast_detector_old_pixels_explicit_synthetic_protocol(self):
        from pathlib import Path
        from types import SimpleNamespace
        from unittest.mock import Mock
        import threading
        path=Path(m.__file__).parent/'evidence/vision03_20261024/card-frame-0.png'
        frame=dict(frame_id='synthetic-protocol-historical-pixels',sha256=m.marker.sha(path),original_path=str(path))
        _,proof=self.fixture();reader=m.marker.BattleMarker03()
        try:
            proof['current_marker']=reader.analyze(path,frame_id=frame['frame_id'])
            rt=SimpleNamespace(session=SimpleNamespace(mutex=threading.RLock()),_check=lambda:{'synthetic':True},
                event={'kind':'synthetic'},validate_frame=Mock(),_pin_native=Mock())
            with patch.object(m,'inspect_card_continuity',return_value=proof):
                result=m.inspect_card_candidates(rt,frame,reader,inspect_operation_id='synthetic',expected_code_sha256=m.marker.sha(m.__file__))
            self.assertEqual(len(result['cards']),5);self.assertTrue(all(c['selectable'] is None and c['entity_id'] is None for c in result['cards']))
            self.assertFalse(result['pinned']);rt._pin_native.assert_not_called()
        finally:reader.close()

if __name__=='__main__':unittest.main()
