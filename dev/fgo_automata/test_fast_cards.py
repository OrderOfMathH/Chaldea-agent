"""Run in .venv-vision; real archived frames plus explicit synthetic negatives."""
import json
import importlib.util
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image,ImageDraw
from fast_cards import FastCardDetector,load_bindings

ROOT=Path(__file__).parent
BINDINGS=[dict(party_member_id='saber',asset_id='100100'),dict(party_member_id='lancer',asset_id='302000')]


@unittest.skipUnless(importlib.util.find_spec('cv2'), 'Requires isolated vision runtime')
class FastCardTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.detector=FastCardDetector(bindings=BINDINGS)
        with Image.open(ROOT/'evidence/bbq_sl_20261021/before-cards.png') as im:
            cls.frame=im.convert('RGB').crop((0,40,960,580))

    @classmethod
    def tearDownClass(cls):cls.detector.close()

    def test_real_five_cards_and_no_action_authority(self):
        result=self.detector.predict(self.frame)
        self.assertEqual([c['color'] for c in result['cards']],list('BQBBQ'))
        self.assertEqual([c['owner'] for c in result['cards']],['saber','lancer','lancer','saber','saber'])
        self.assertFalse(result['executable']);self.assertFalse(result['sl_allowed'])
        self.assertTrue(all(c['selectable'] is None and c['actual_critical'] is None for c in result['cards']))

    def test_no_template_io_after_initialization(self):
        with patch('fast_cards.Path.read_bytes',side_effect=AssertionError('per-frame file read')):
            self.assertEqual(len(self.detector.predict(self.frame)['cards']),5)

    def test_unknown_portrait_never_borrows_previous_frame(self):
        self.detector.predict(self.frame)
        frame=self.frame.copy();draw=ImageDraw.Draw(frame)
        draw.rectangle((0,263,191,410),fill='black')
        result=self.detector.predict(frame)
        self.assertIsNone(result['cards'][0]['owner'])

    def test_blank_and_wrong_viewport_do_not_emit_cards(self):
        for image in (Image.new('RGB',(1280,720)),Image.new('RGB',(912,553))):
            result=self.detector.predict(image)
            self.assertFalse(result['card_page_candidate']);self.assertEqual(result['cards'],[])

    def test_real_skill_screen_does_not_emit_cards(self):
        with Image.open(ROOT/'evidence/bbq_sl_20261021/user-restored-native.png') as image:
            self.assertFalse(self.detector.predict(image)['card_page_candidate'])

    def test_colors_only_never_invents_identity(self):
        detector=FastCardDetector()
        try:
            result=detector.predict(self.frame)
            self.assertEqual([c['color'] for c in result['cards']],list('BQBBQ'))
            self.assertTrue(all(c['owner'] is None for c in result['cards']))
        finally:detector.close()

    def test_duplicate_servants_remain_ambiguous(self):
        detector=FastCardDetector(bindings=[dict(party_member_id=m,asset_id='100100') for m in ('own','support')])
        try:self.assertTrue(all(c['owner'] is None for c in detector.predict(self.frame)['cards']))
        finally:detector.close()

    def test_reference_and_fast_have_same_slots(self):
        reference=FastCardDetector(bindings=BINDINGS,working_width=1280,workers=1)
        try:
            slow=reference.predict(self.frame)['cards'];fast=self.detector.predict(self.frame)['cards']
            self.assertEqual([(c['slot'],c['color'],c['owner']) for c in slow],
                             [(c['slot'],c['color'],c['owner']) for c in fast])
        finally:reference.close()

    def test_binding_schema_does_not_accept_old_stale_front_file(self):
        with self.assertRaises(ValueError):load_bindings(ROOT/'observer_bindings.json')
        self.assertEqual(load_bindings(None),[])
        with self.assertRaises(ValueError):FastCardDetector(bindings=[dict(party_member_id='a',asset_id='../100100')])

    def test_old_player_group_order_preserved(self):
        from card_rules import match_groups
        cards=self.detector.predict(self.frame)['cards']
        groups=[dict(group_id='first',owner_ref='saber',required_counts={'B':1,'Q':1}),
                dict(group_id='second',owner_ref='saber',required_counts={'B':2})]
        results=match_groups(cards,groups)
        self.assertEqual([r['group_id'] for r in results['groups']],['first','second'])
        self.assertEqual([r['status'] for r in results['groups']],['available','available'])
        self.assertEqual(results['selected'],'first')


if __name__=='__main__':unittest.main()
