"""Local screenshots and synthetic policy cases only; no device access."""
import ast
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import shutil
import tempfile
import tkinter as tk
import unittest

from party_loadout import FIELDS,EXTRA_FIELDS,validate_condition
from support_policy import KEYS,freeze_support,match_support,match_support_requirements,select_support,validate_snapshot
from turn_plan import new_plan,save_plan,load_plan
from plan_editor import PlanEditor
from loadout_dialogs import support_dialog
from test_visual_workbench import button

ROOT=Path(__file__).parent
DATA=ROOT.parents[1]/'research/external_automation_20261019/mash-app/sidecar/cv-code/tests/test_data/screenshots'


def policy(np_level=5):
    p=new_plan(1);p['party'][0]['is_support']=True
    p['support_conditions']={k:dict(mode='any',value=None) for k in KEYS}
    p['support_conditions']['np_level']=dict(mode='min',value=np_level)
    return p


def evidence(**values):
    return dict(row_id='row',selectable=True,values=values,
        field_evidence_ids={k:'evidence-'+k for k in values},
        id_namespaces=dict(servant_id='atlas_svt_id',craft_essence_id='atlas_equip_id',
                           ce_slot2_id='atlas_equip_id',ce_slot3_id='atlas_equip_id'))


class StrictSupportTests(unittest.TestCase):
    def test_np5_never_accepts_np4_unknown_or_unproven_value(self):
        s=freeze_support(policy())
        for lv in range(1,5):self.assertEqual(match_support(s,evidence(np_level=lv))['status'],'mismatch')
        self.assertEqual(match_support(s,evidence(np_level=5))['status'],'match')
        self.assertEqual(match_support(s,evidence())['status'],'unknown')
        row=evidence(np_level=5);row['field_evidence_ids']={}
        self.assertEqual(match_support(s,row)['status'],'unknown')
        row=evidence(np_level=5);row['selectable']=None
        self.assertEqual(match_support_requirements(s,row)['status'],'match')
        self.assertEqual(match_support(s,row)['status'],'unknown')
        self.assertIsNone(row['selectable'])

    def test_slots_are_not_interchangeable_and_mlb_is_independent(self):
        p=policy();p['support_conditions'].update(ce_slot2_id=dict(mode='eq',value=9400480),
            ce_slot3_id=dict(mode='eq',value=9400340),ce_slot2_mlb=dict(mode='eq',value=True))
        s=freeze_support(p);validate_snapshot(s)
        self.assertEqual(match_support(s,evidence(np_level=5,ce_slot2_id=9400340,ce_slot3_id=9400480,ce_slot2_mlb=True))['status'],'mismatch')
        row=evidence(np_level=5,ce_slot2_id=9400480,ce_slot3_id=9400340)
        self.assertEqual(match_support(s,row)['status'],'unknown')
        row['values']['ce_slot2_mlb']=True;row['field_evidence_ids']['ce_slot2_mlb']='star'
        self.assertEqual(match_support(s,row)['status'],'match')
        row['id_namespaces']['ce_slot2_id']='bbc_code'
        self.assertEqual(match_support(s,row)['status'],'unknown')

    def test_append_cannot_borrow_active_skill_evidence(self):
        p=policy();p['support_conditions']['append2']=dict(mode='min',value=10)
        s=freeze_support(p)
        self.assertEqual(match_support(s,evidence(np_level=5,skill2=10))['status'],'unknown')
        self.assertEqual(match_support(s,evidence(np_level=5,append2=10))['status'],'match')
        for value in (0,11,True):
            with self.assertRaises(ValueError):validate_condition('append2',dict(mode='min',value=value))

    def test_old_snapshot_and_new_fields_roundtrip_without_touching_turns(self):
        p=policy();original=deepcopy(p['turns']);old=freeze_support(p)
        self.assertEqual(set(old['conditions']),set(KEYS));validate_snapshot(old)
        p['support_conditions']['ce_slot3_mlb']=dict(mode='unknown',value=None)
        p['future_field']={'value':None}
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'plan.json';save_plan(p,path);loaded=load_plan(path)
        self.assertEqual(p,loaded);self.assertEqual(loaded['turns'],original)
        self.assertTrue(freeze_support(loaded)['blockers'])
        p['support_conditions']['not_implemented']=dict(mode='eq',value=1)
        self.assertTrue(any('not_implemented' in x for x in freeze_support(p)['blockers']))

    def test_friend_and_stale_generation_do_not_relax(self):
        p=policy();p['support_conditions']['relation']=dict(mode='eq',value='friend');s=freeze_support(p)
        self.assertEqual(match_support(s,evidence(np_level=5,relation='follow'))['status'],'mismatch')
        self.assertEqual(match_support(s,evidence(np_level=5))['status'],'unknown')
        listing=dict(source='verified_adapter',scene='support_list',frame_id='f',captured_ms=10,
                     list_generation='old',run_id='r',support_rows=[evidence(np_level=5,relation='friend')])
        self.assertEqual(select_support(s,listing,{'run_id':'r','list_generation':'new'},11)['status'],'unknown')
        self.assertEqual(select_support(s,listing,{'run_id':'r'},2000)['status'],'unknown')

    def test_runtime_python36_syntax(self):
        for name in ['support_vision','support_vision_panel','support_mash_cv','support_policy','party_loadout','loadout_dialogs']:
            ast.parse((ROOT/(name+'.py')).read_text(encoding='utf-8'),feature_version=(3,6))


class SupportScreenshotTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from support_vision import SupportVision
        cls.reader=SupportVision(ROOT)
        cls.negative=cls.reader.analyze(DATA/'support_score_grand_jp_9_15_5_8.png',policy())
        cls.positive=cls.reader.analyze(DATA/'support_score_grand_jp_31_16_0_16.png',policy())

    def test_real_jp_np3_and_np2_rejected_np5_allowed_only_as_candidate(self):
        self.assertEqual([r['values']['np_level'] for r in self.negative['support_rows']],[3,2])
        self.assertEqual([r['status'] for r in self.negative['evaluations']],['mismatch','mismatch'])
        self.assertEqual([r['values']['np_level'] for r in self.positive['support_rows']],[3,5])
        self.assertEqual(self.positive['evaluations'][1]['status'],'match')
        self.assertFalse(self.positive['execution_ready']);self.assertFalse(self.positive['device_dispatch'])
        self.assertEqual(select_support(freeze_support(policy()),self.positive,{},self.positive['captured_ms'])['status'],'unknown')
        self.assertTrue(all(r['selectable'] is None for r in self.positive['support_rows']))

    def test_each_evidence_is_bound_to_frame_row_and_region(self):
        r=self.positive
        for row in r['support_rows']:
            for key,eid in row['field_evidence_ids'].items():
                ev=r['evidence'][eid];self.assertEqual(ev['frame_id'],r['frame_id'])
                self.assertEqual(ev['row_id'],row['row_id']);self.assertEqual(ev['field'],key)
                self.assertEqual(ev['list_generation'],r['list_generation']);self.assertEqual(len(ev['box']),4)

    def test_wrong_page_occlusion_and_bad_aspect_remain_unknown(self):
        from support_vision import cv2,np,read_image
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'black.png';ok,raw=cv2.imencode('.png',np.zeros((720,1280,3),dtype=np.uint8));path.write_bytes(raw.tobytes())
            self.assertEqual(self.reader.analyze(path,policy())['scene'],'unknown')
            image=cv2.resize(read_image(DATA/'support_score_grand_jp_31_16_0_16.png'),(1280,720))
            # Hide only the second row NP line; preserve scene and other rows.
            box=self.positive['support_rows'][1]['regions']['np_level'];x,y,w,h=map(int,box);image[y:y+h,x:x+w]=0
            ok,raw=cv2.imencode('.png',image);path.write_bytes(raw.tobytes())
            result=self.reader.analyze(path,policy());self.assertNotIn('np_level',result['support_rows'][1]['values'])
            self.assertEqual(result['evaluations'][1]['status'],'unknown')
            ok,raw=cv2.imencode('.png',image[:300,:300]);path.write_bytes(raw.tobytes())
            with self.assertRaises(ValueError):self.reader.analyze(path,policy())

    def test_weak_skill_fallback_does_not_misread_ten_as_one(self):
        r=self.reader.analyze(DATA/'support_score_grand_jp_14_16_62_16.png',policy())
        second=r['support_rows'][1]
        self.assertNotIn('skill2',second['values'])
        self.assertEqual(second['diagnostics']['skill2']['raw_candidate'],1)
        self.assertIn('不放行',second['diagnostics']['skill2']['reason'])

    def test_np_template_levels_one_through_five_and_blank(self):
        from support_vision import cv2,np
        for level in range(1,6):
            template=self.reader.template('np/%d'%level)
            image=np.zeros((57,490,3),dtype=np.uint8);h,w=template.shape[:2];image[8:8+h,100:100+w]=template
            self.assertEqual(self.reader.np_level(image)['value'],level)
        self.assertIsNone(self.reader.np_level(np.zeros((57,490,3),dtype=np.uint8))['value'])

    def test_mlb_positive_absence_is_not_false_or_cross_slot(self):
        row=self.negative['support_rows'][1]
        self.assertTrue(row['values']['mlb']);self.assertNotIn('ce_slot2_mlb',row['values'])
        self.assertTrue(row['values']['ce_slot3_mlb'])

    def test_real_np5_black_grail_mlb_and_wrong_slot(self):
        p=policy();p['support_conditions'].update(craft_essence_id=dict(mode='eq',value=9400480),mlb=dict(mode='eq',value=True))
        image=DATA/'support_score_grand_jp_31_16_0_16.png'
        r=self.reader.analyze(image,p)
        self.assertEqual(r['support_rows'][1]['values']['craft_essence_id'],9400480)
        self.assertEqual(r['evaluations'][1]['status'],'match')
        p['support_conditions']['ce_slot2_id']=dict(mode='eq',value=9400480)
        r=self.reader.analyze(image,p)
        self.assertNotEqual(r['evaluations'][1]['status'],'match')
        self.assertIn('ce_slot2_id',r['evaluations'][1]['unknown_fields'])

    def test_reference_label_is_scoped_and_hash_checked(self):
        from support_vision import SupportVision,save_reference_label
        with tempfile.TemporaryDirectory() as folder:
            target=Path(folder);shutil.copytree(ROOT/'recognition/support',target/'recognition/support')
            image=DATA/'support_score_grand_jp_31_16_0_16.png'
            row=self.positive['support_rows'][1]
            entry=save_reference_label(image,self.positive,row['row_id'],'servant_level',106,target)
            v=SupportVision(target);result=v.analyze(image,policy())
            self.assertEqual(result['support_rows'][1]['values']['servant_level'],106)
            path=target/'recognition/support'/entry['file'];path.write_bytes(b'changed')
            result=v.analyze(image,policy());self.assertNotIn('servant_level',result['support_rows'][1]['values'])
            with self.assertRaises(ValueError):save_reference_label(DATA/'support_select.png',self.positive,row['row_id'],'servant_level',106,target)


class SupportDialogTests(unittest.TestCase):
    def test_shortcut_and_slot_requirements_save_reload(self):
        root=tk.Tk();root.withdraw()
        try:
            editor=PlanEditor(root,ROOT,policy());d=support_dialog(editor.visual)
            button(d['window'],'必须五宝').invoke()
            self.assertEqual(d['rows']['np_level'][0].get(),'至少');self.assertEqual(d['rows']['np_level'][1].get(),'5')
            d['extra_enabled'].set(True)
            for key,_,_ in EXTRA_FIELDS:d['rows'][key][0].set('不限')
            d['rows']['ce_slot2_id'][0].set('指定');d['rows']['ce_slot2_id'][1].set('9400480')
            d['rows']['append2'][0].set('至少');d['rows']['append2'][1].set('10')
            d['apply']()
            self.assertEqual(editor.plan['support_conditions']['ce_slot2_id']['value'],9400480)
            with tempfile.TemporaryDirectory() as folder:
                path=Path(folder)/'plan.json';save_plan(editor.plan,path);self.assertEqual(load_plan(path),editor.plan)
        finally:root.destroy()


if __name__=='__main__':unittest.main()
