"""01 routing only: mocked pure03 consumer, never a device or visual acceptance."""
import unittest
from types import SimpleNamespace
from unittest.mock import Mock,patch
from owned_team_loop import formation_projection,formation_effect

class NativeTeamConsumerTests(unittest.TestCase):
    def test_native_routes_to_separate_fixed_projection_without_adb_fallback(self):
        api=SimpleNamespace(project_native_formation=Mock(return_value={'fixture':'native'}))
        pins={'code_sha256':'sealed03','assets_sha256':'same-frozen-assets'}
        with patch('owned_team_loop.native_projection',return_value=(api,{'code_sha256':'native-pin'})), \
                patch('team_formation03_v1.project_owned_formation') as old:
            r=formation_projection('runtime',{'source':'mumu_native_raw_lossless_png'},'reader',pins,'team_swap_slots')
            self.assertEqual(r,{'fixture':'native'});old.assert_not_called()
            self.assertEqual(api.project_native_formation.call_args.kwargs['expected_code_sha256'],'native-pin')
            api.project_native_formation.side_effect=ValueError('source_invalid')
            with self.assertRaisesRegex(ValueError,'source_invalid'):
                formation_projection('runtime',{'source':'mumu_native_raw_lossless_png'},'reader',pins,'team_swap_slots')
            old.assert_not_called()

    def test_native_effect_rejects_bad_original_source_before_pixels_or_commit(self):
        runtime=SimpleNamespace(validate_frame=Mock(),_check=Mock(return_value={}),session=object())
        vision=object();pins={'code_sha256':'fixture'}
        api=SimpleNamespace(native_source_evidence=Mock(side_effect=ValueError('raw_changed')))
        with patch('execution_entry_reconcile.load_reader',return_value=(vision,pins)), \
                patch('owned_team_loop.native_projection',return_value=(api,{'code_sha256':'fixture'})), \
                patch('execution_entry_reconcile.preparation_report') as pixels:
            with self.assertRaisesRegex(ValueError,'raw_changed'):
                formation_effect(runtime,{'source':'mumu_native_raw_lossless_png'},vision,pins,'team_swap_slots')
            pixels.assert_not_called()

if __name__=='__main__':unittest.main()
