"""Candidate-only retained JP pictures; no current native acceptance or input."""
from pathlib import Path
import unittest
import cv2,numpy as np
from skill_state_pixels03 import (read_rgb,green_digit_bank,text_reference,
                                 read_cd_number,read_skill_state)

APP=Path(__file__).resolve().parent
ROOT=APP.parents[1]
ASSETS=APP/'recognition/skill_state03_candidate'


class SkillStatePixelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cv2.setNumThreads(1)
        cls.cd=cv2.resize(read_rgb(ASSETS/'samples/maa-jp-cd.png'),
                         (1280,720),interpolation=cv2.INTER_AREA)
        cls.bank=green_digit_bank(ASSETS/'digits')
        cls.label=text_reference(cls.cd[600:617,37:73])
        def historical(name):
            rgb=read_rgb(APP/'evidence/t1_simple_20261019'/name)
            return cv2.resize(rgb[40:552,1:911],(1280,720),interpolation=cv2.INTER_LANCZOS4)
        cls.before=historical('00-t1-before.png')
        cls.after=historical('06-alice-skill1-settled.png')
        cls.flash=historical('02-louhi-skill1-settled.png')
        cls.ready_roi=[124,542,202,619]
        cls.ready=cls.before[542:619,124:202]

    def read_cd(self,index):
        front,skill=divmod(index,3);offset=front*318+skill*88
        return read_skill_state(self.cd,page_visible=True,
            button_roi=[38+offset,544,113+offset,620],ready_templates=[self.ready],
            cd_label_roi=[34+offset,594,80+offset,622],cd_label_reference=self.label,
            cd_number_roi=[82+offset,585,117+offset,622],digit_bank=self.bank)

    def test_all_nine_retained_CD_digits_and_shared_prefix(self):
        expected=[1,5,2,1,5,2,2,1,2]
        for index,number in enumerate(expected):
            with self.subTest(index=index):
                value=self.read_cd(index)
                self.assertEqual(value['cooldown'],number,value)
                self.assertIs(value['ready'],False)
                self.assertIs(value['enabled'],False)
                self.assertIs(value['accepted'],False)

    def ready_state(self,rgb,page_visible=True,ready_templates=None):
        return read_skill_state(rgb,page_visible=page_visible,button_roi=self.ready_roi,
            ready_templates=[self.ready] if ready_templates is None else ready_templates,
            cd_label_roi=[124,594,168,620],cd_label_reference=self.label,
            cd_number_roi=[170,585,205,622],digit_bank=self.bank)

    def test_actual_ready_icon_persists_after_a_different_skill(self):
        for rgb in (self.before,self.after):
            value=self.ready_state(rgb)
            self.assertIs(value['ready'],True,value)
            self.assertIs(value['enabled'],True)
            self.assertIsNone(value['cooldown'])

    def test_absence_not_ready_and_dimmed_icon_unknown(self):
        for rgb in (np.zeros_like(self.before),(self.before.astype(float)*.4).astype('uint8'),self.flash):
            value=self.ready_state(rgb)
            self.assertIsNone(value['ready'],value)
            self.assertIsNone(value['enabled'])
        self.assertIsNone(self.ready_state(self.before,ready_templates=[])['ready'])

    def test_hidden_page_has_no_skill_state(self):
        result=self.ready_state(self.before,page_visible=False)
        self.assertEqual(result['reason'],'skill_page_not_visible')
        self.assertIsNone(result['ready'])
        self.assertIsNone(result['cooldown'])

    def test_clipped_unmatched_and_conflicting_digits_stay_unknown(self):
        region=self.cd[585:622,82:117]
        self.assertIsNone(read_cd_number(region[:10],self.bank)['value'])
        self.assertIsNone(read_cd_number(np.zeros_like(region),self.bank)['value'])
        bank=list(self.bank)
        bank[7]=(7,self.bank[1][1],self.bank[1][2])
        self.assertIsNone(read_cd_number(region,bank)['value'])

    def test_extra_unexplained_digit_ink_is_not_ignored(self):
        region=np.pad(self.cd[585:622,82:117],((0,0),(0,20),(0,0)))
        region[4:29,40:47]=255
        self.assertIsNone(read_cd_number(region,self.bank)['value'])


if __name__=='__main__':unittest.main()
