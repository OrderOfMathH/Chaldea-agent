"""Offline source routing tests; no device, current Store, or accepted fields."""
import unittest
from unittest.mock import Mock,patch
import owned_task_loop as loop


class NativeSupportHostTests(unittest.TestCase):
    def test_fixed_native_pins_load(self):
        fn,reader,pins=loop.load_native_support()
        self.assertEqual(fn.__module__,'support_native_projection03_v1')
        self.assertEqual(type(reader).__module__,'support_navigation03_v2')
        self.assertEqual(reader.assets_sha256,pins['assets_sha256'])

    def test_native_routes_exact_wrapper_no_legacy(self):
        fn=Mock(return_value={'synthetic':'result'});reader=object();pins={'code_sha256':'c','assets_sha256':'a'}
        with patch.object(loop,'load_native_support',return_value=(fn,reader,pins)),patch('support_navigation03.project_owned_support') as old:
            self.assertEqual(loop.project_support('runtime','frame','mumu_native_rgba_v1',{}),{'synthetic':'result'})
            fn.assert_called_once_with('runtime','frame',reader,expected_code_sha256='c',expected_assets_sha256='a')
            old.assert_not_called()

    def test_native_rejection_never_falls_back(self):
        fn=Mock(side_effect=ValueError('unknown_current_page'))
        with patch.object(loop,'load_native_support',return_value=(fn,object(),{'code_sha256':'c','assets_sha256':'a'})),patch('support_navigation03.project_owned_support') as old:
            with self.assertRaisesRegex(ValueError,'unknown_current_page'):loop.project_support(None,None,'mumu_native_rgba_v1',{})
            old.assert_not_called()

    def test_legacy_keeps_original_projection(self):
        for encoding in ('adb_raw_rgba_v1','adb_raw_gzip_v1','adb_png'):
            with self.subTest(encoding=encoding),patch.object(loop,'load_native_support') as native,patch('support_navigation03.project_owned_support',return_value='legacy') as old:
                self.assertEqual(loop.project_support('r','f',encoding,{'code_sha256':'c','assets_sha256':'a'}),'legacy')
                old.assert_called_once_with('r','f',expected_code_sha256='c',expected_assets_sha256='a');native.assert_not_called()

    def test_unknown_representation_rejected(self):
        with patch.object(loop,'load_native_support') as native,patch('support_navigation03.project_owned_support') as old:
            with self.assertRaisesRegex(ValueError,'representation_unsupported'):loop.project_support(None,None,'invented',{})
            native.assert_not_called();old.assert_not_called()
