"""Synthetic motion boundaries only: no actual list swipe has been supplied."""
from pathlib import Path
import tempfile,unittest
import cv2
from support_vision import read_image
from test_main_interlude_list03_v1 import AFTER
from main_interlude_scroll03_v1 import main_interlude_scroll_candidate

class InterludeScrollTests(unittest.TestCase):
    def variant(self,content=True,thumb=True,reverse=False):
        im=read_image(AFTER)
        if content:
            im[190:1000,1300:2436]=im[390:1200,1300:2436].copy();im[1000:1200,1300:2436]=255
        if thumb:
            source=im[180:680,2474:2554].copy();im[180:1180,2474:2554]=150;im[240:740,2474:2554]=source
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'explicit-synthetic-scroll.png';p.write_bytes(cv2.imencode('.png',im)[1].tobytes())
            return main_interlude_scroll_candidate(p,AFTER) if reverse else main_interlude_scroll_candidate(AFTER,p)
    def test_synthetic_content_plus_thumb_positive_only_candidate(self):
        r=self.variant();self.assertTrue(r['scroll_effect_candidate']);self.assertFalse(r['accepted'])
        self.assertEqual(r['thumb_delta_y'],30);self.assertLess(r['content_motion']['median_displacement_xy'][1],-90)
    def test_same_and_reverse_unknown(self):
        self.assertIsNone(main_interlude_scroll_candidate(AFTER,AFTER)['scroll_effect_candidate'])
        self.assertIsNone(self.variant(reverse=True)['scroll_effect_candidate'])
    def test_content_only_or_thumb_only_unknown(self):
        self.assertIsNone(self.variant(thumb=False)['scroll_effect_candidate'])
        self.assertIsNone(self.variant(content=False)['scroll_effect_candidate'])

if __name__=='__main__':unittest.main()
