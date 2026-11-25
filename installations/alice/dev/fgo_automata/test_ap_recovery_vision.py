"""Offline AP-row candidates from existing Mash screenshots; no device access."""
from pathlib import Path
import unittest

import cv2
import numpy as np

from ap_recovery_vision import read_ap_recovery_row

ROOT=Path(__file__).resolve().parents[2]
DATA=ROOT/'research/external_automation_20261019/mash-app/sidecar/cv-code/tests/test_data/screenshots'


def screenshot(name):
    image=cv2.imdecode(np.frombuffer((DATA/name).read_bytes(),np.uint8),cv2.IMREAD_COLOR)
    if image is None:raise ValueError('test_screenshot_decode_failed:'+name)
    return image


class ApRecoveryRowTests(unittest.TestCase):
    # Icon rectangles were measured by matching the original Mash item templates.
    # They locate the row only; this helper does not recognize item identity.
    cases=(('ap_recovery_cn_enabled_row.png',[669,313,154,166],True),
           ('ap_recovery_jp_disabled_row.png',[669,623,154,149],False))

    def test_native_screenshot_rows(self):
        for name,box,enabled in self.cases:
            with self.subTest(name=name):
                result=read_ap_recovery_row(screenshot(name),box)
                self.assertIs(result['enabled'],enabled)
                self.assertEqual(result['status'],'candidate')
                self.assertFalse(result['execution_ready'])
                self.assertFalse(result['device_dispatch'])
                self.assertEqual(result['enabled'],result['dark_fraction']<.55)

    def test_downscaled_screenshot_rows(self):
        for name,box,enabled in self.cases:
            with self.subTest(name=name):
                image=cv2.resize(screenshot(name),(1920,1080),interpolation=cv2.INTER_AREA)
                result=read_ap_recovery_row(image,[value*.75 for value in box])
                self.assertIs(result['enabled'],enabled)

    def test_invalid_images_raise(self):
        for image in (None,np.zeros((0,20,3),np.uint8),np.zeros((20,20),np.uint8),
                      np.zeros((20,20,4),np.uint8),np.zeros((20,20,3),np.float32)):
            with self.subTest(shape=getattr(image,'shape',None)):
                with self.assertRaisesRegex(ValueError,'ap_row_bgr_uint8_image_required'):
                    read_ap_recovery_row(image,[1,5,3,3])

    def test_invalid_icon_rectangles_raise(self):
        image=np.zeros((100,100,3),np.uint8)
        for box in (None,[],[1,2,3],[1,2,3,'4'],[True,2,3,4],
                    [1,float('nan'),3,4],[1,2,float('inf'),4],
                    [-1,2,3,4],[1,2,0,4],[99,20,2,4],[1,99,3,4]):
            with self.subTest(box=box):
                with self.assertRaisesRegex(ValueError,'ap_row_icon_rectangle_invalid'):
                    read_ap_recovery_row(image,box)

    def test_sampling_band_outside_image_raises_instead_of_clipping(self):
        image=np.zeros((100,100,3),np.uint8)
        for box in ([1,0,3,2],[1,98,3,2]):
            with self.subTest(box=box):
                with self.assertRaisesRegex(ValueError,'ap_row_sampling_rectangle_invalid'):
                    read_ap_recovery_row(image,box)

    def test_sampling_band_with_no_pixels_raises(self):
        with self.assertRaisesRegex(ValueError,'ap_row_sampling_rectangle_invalid'):
            read_ap_recovery_row(np.zeros((2,2,3),np.uint8),[0,.5,1,1])


if __name__=='__main__':unittest.main()
