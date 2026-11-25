"""Focused boundary tests for the 04 wrapper; no device connection or input."""
from copy import deepcopy
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from sampling04_catalog import ODYSSEUS, ALIASES
from verify_sampling04 import audit_catalog, audit_label
import sampling04_capture as capture


def sample(name='a',family=ODYSSEUS,split='regression',image='a',video='v'):
    return dict(sample_id=name,battle_family=family,split=split,sha256=image,source_video_sha256=video)


class Boundaries(unittest.TestCase):
    def test_renamed_sl_battle_cannot_escape_training_ancestry(self):
        data=dict(samples=[sample(family='BBQ-20261021-whole-battle-including-SL',split='independent_test')],
                  model_training_families=['QAB-20261020-whole-battle'])
        result=audit_catalog(data)
        self.assertFalse(result['valid'])
        self.assertIn('model_training_contamination',[r['reason'] for r in result['problems']])

    def test_same_source_video_cannot_have_two_families(self):
        result=audit_catalog(dict(samples=[sample(),sample('b','new-family',image='b')],model_training_families=[]))
        self.assertIn('source_video_cross_family_or_split',[r['reason'] for r in result['problems']])

    def test_same_pixels_cannot_cross_splits(self):
        result=audit_catalog(dict(samples=[sample(),sample('b','new','train',video='other')],model_training_families=[]))
        self.assertIn('image_hash_cross_split',[r['reason'] for r in result['problems']])

    def test_neighbor_regression_does_not_inflate_independent_count(self):
        result=audit_catalog(dict(samples=[sample(),sample('b',image='b')],model_training_families=[ODYSSEUS]))
        self.assertTrue(result['valid']);self.assertEqual(result['independent_test_battles'],0)

    def test_unsealed_test_is_rejected_even_without_training_overlap(self):
        result=audit_catalog(dict(samples=[sample(split='independent_test')],model_training_families=[]))
        self.assertFalse(result['valid'])

    def test_obscured_hit_cannot_become_noncritical(self):
        label=dict(observable=False,damage_value=None,actual_critical=False,annotation_basis='occluded')
        self.assertIn('unobservable_must_remain_unknown',audit_label(label))
        label['actual_critical']=None
        self.assertEqual(audit_label(label),[])

    def test_zero_does_not_determine_critical_label(self):
        for critical,color in [(True,'gold with CRITICAL'),(False,'blue ordinary glyph')]:
            self.assertEqual(audit_label(dict(damage_value=0,actual_critical=critical,observable=True,annotation_basis=color)),[])

    def test_bad_bbox_and_absence_only_negative_rejected(self):
        label=dict(image=dict(size=[1280,720]),bbox_xyxy=[0,0,1281,720],actual_critical=False,
                   annotation_basis='absent CRITICAL only')
        self.assertEqual(set(audit_label(label)),{'bbox_outside_frame','absence_not_negative_evidence'})

    def test_existing_output_is_preserved_without_device_calls(self):
        with tempfile.TemporaryDirectory() as directory, patch.object(capture,'MuMuLifecycle') as device:
            path=Path(directory)/'sentinel';path.write_text('preserve')
            with self.assertRaises(FileExistsError):capture.capture_run(directory,'unused')
            device.assert_not_called();self.assertEqual(path.read_text(),'preserve')

    def test_readonly_wrapper_rejects_input_and_game_lifecycle(self):
        instance=object.__new__(capture.ReadOnlyLifecycle)
        with patch.object(capture.MuMuLifecycle,'shell') as parent:
            for args in [('input','tap','1','2'),('am','force-stop','com.aniplex.fategrandorder')]:
                with self.assertRaises(PermissionError):instance.shell(*args)
            with self.assertRaises(PermissionError):instance.app('launch')
            parent.assert_not_called()

    def test_conflicting_owner_aborts_before_connecting(self):
        clock=dict(host_id='h',boot_id='b',domain_id='d',now_ms=100,source='test',unit='ms')
        with tempfile.TemporaryDirectory() as directory, patch.object(capture,'read_clock',return_value=clock), \
             patch.object(capture,'inventory',return_value=dict(conflicts=[dict(pid=7)])), \
             patch.object(capture,'ReadOnlyLifecycle') as life,patch.object(capture,'DeviceLease') as lease:
            result=capture.capture_run(Path(directory)/'run','unused')
            self.assertEqual(result['frames'],[]);self.assertEqual(result['game_actions'],0)
            self.assertIn('ownership',result['error']);life.assert_not_called();lease.assert_not_called()


if __name__=='__main__':unittest.main(verbosity=2)
