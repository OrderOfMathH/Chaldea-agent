"""Identity-join tests; synthetic controls are NOT native modal validation."""
from copy import deepcopy
from pathlib import Path
import hashlib,unittest
import numpy as np
from PIL import Image
from target_face_pixels03 import TargetFacePixels03
from basic_faces03 import ASSETS


def read(path):
    with Image.open(path) as im:return np.array(im.convert('RGB'))


def pixel(image,domain,rois):
    sha=hashlib.sha256(image.tobytes()).hexdigest()
    result=dict(frame_id='offline-'+sha,frame_sha256=sha,size=list(image.shape[1::-1]),domain=domain,
        context={},values={'scene':'target_selection','target.window':True},evidence={})
    for slot,roi in enumerate(rois,1):
        result['values'].update({f'target.{slot}.enabled':True,f'target.{slot}.control':True})
    for key,value in result['values'].items():
        slot=int(key.split('.')[1]) if key.count('.')==2 else None
        result['evidence'][key]=dict(value=value,frame_id=result['frame_id'],frame_sha256=sha,
            roi_original_xyxy=rois[slot-1] if slot else [0,0,1,1],evidence_id='explicit-unit-fixture-'+key)
    return result


class TargetFacePixelsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.reader=TargetFacePixels03()

    def fixture(self):
        image=np.zeros((144,432,3),np.uint8);rois=[]
        for index,name in enumerate(('f_4043001.png','f_4038500.png','f_4059002.png')):
            face=read(ASSETS/name);h,w=face.shape[:2];x=index*144
            image[:h,x:x+w]=face;rois.append([x,0,x+w,h])
        return image,pixel(image,'synthetic',rois)

    def test_current_distinct_faces_bind_without_expected_member_or_slot(self):
        image,p=self.fixture();r=self.reader.analyze_rgb(image,pixel=p)
        self.assertEqual([r['values'][f'target.{i}.atlas_id'] for i in (1,2,3)],[404300,403800,405900])
        self.assertTrue(r['values']['target.complete']);self.assertEqual(r['domain'],'synthetic')
        swapped=image.copy();swapped[:,:144]=image[:,288:432];swapped[:,288:432]=image[:,:144]
        r=self.reader.analyze_rgb(swapped,pixel=pixel(swapped,'synthetic',[p['evidence'][f'target.{i}.control']['roi_original_xyxy'] for i in (1,2,3)]))
        self.assertEqual([r['values'][f'target.{i}.atlas_id'] for i in (1,2,3)],[405900,403800,404300])

    def test_hidden_duplicate_unavailable_and_stale_buttons_never_complete(self):
        for case in ('hidden','duplicate','disabled','stale'):
            image,p=self.fixture()
            if case=='hidden':image[:,288:]=0
            if case=='duplicate':image[:,288:]=image[:,:144]
            if case=='disabled':p['values']['target.3.enabled']=False
            if case=='stale':p['evidence']['target.3.control']['frame_id']='older'
            r=self.reader.analyze_rgb(image,pixel=p)
            self.assertIsNone(r['values']['target.complete'])

    def test_missing_modal_positive_has_no_fallback(self):
        image,p=self.fixture()
        for key,value in (('scene','battle_attack_marker'),('target.window',None)):
            bad=deepcopy(p);bad['values'][key]=value
            self.assertEqual(self.reader.analyze_rgb(image,pixel=bad)['values'],{})
        p['domain']='native'
        with self.assertRaisesRegex(ValueError,'2560x1440'):self.reader.analyze_rgb(image,pixel=p)

    def test_real_small_historical_target_preserves_uncertain_third_face(self):
        app=ASSETS.parents[1]
        image=read(app/'evidence/basicpath01/video/f1215.png')
        p=pixel(image,'historical_scaled_video',[[654,190,719,267],[825,190,890,267],[989,190,1054,267]])
        r=self.reader.analyze_rgb(image,pixel=p)
        self.assertEqual([r['values'][f'target.{i}.atlas_id'] for i in (1,2,3)],[404300,403800,None])
        self.assertIsNone(r['values']['target.complete'])


if __name__=='__main__':unittest.main()
