"""Join existing Atlas face matches to positively observed target controls.

This reader supplies identity and coverage only. Page, button availability and
their original rectangles must already be observed by the calibrated reader.
It never uses the requested target or an expected party order as pixel truth.
"""
from copy import deepcopy
import hashlib,json
import cv2,numpy as np
from basic_faces03 import references,match_face
from t1_event_evidence03 import get
from t1_pixel_evidence03 import crop


class TargetFacePixels03:
    def __init__(self):
        self.sift=cv2.SIFT_create();self.matcher=cv2.BFMatcher();self.refs=references(self.sift)

    def analyze_rgb(self,rgb,*,pixel):
        if not isinstance(rgb,np.ndarray) or rgb.ndim!=3 or rgb.shape[2]!=3 or rgb.dtype!=np.uint8:
            raise ValueError('target_original_RGB_uint8_required')
        if list(rgb.shape[1::-1])!=pixel.get('size'):
            raise ValueError('target_original_pixel_geometry_changed')
        if pixel.get('domain')=='native' and pixel['size']!=[2560,1440]:
            raise ValueError('target_native_2560x1440_required')
        result={key:deepcopy(pixel[key]) for key in ('frame_id','frame_sha256','size','domain','context')}
        result.update(version='target-face-pixels03-1',values={},evidence={},accepted=False,
            reason='current_target_window_and_buttons_missing')
        if get(pixel,'scene')!='target_selection' or get(pixel,'target.window') is not True:return result
        bgr=cv2.cvtColor(rgb,cv2.COLOR_RGB2BGR);ids=[];rects=[]
        for slot in (1,2,3):
            stem=f'target.{slot}';control=pixel.get('evidence',{}).get(stem+'.control',{})
            roi=control.get('roi_original_xyxy')
            if get(pixel,stem+'.control') is not True or get(pixel,stem+'.enabled') is not True:
                continue
            matched=match_face(crop(bgr,roi),self.sift,self.matcher,self.refs)
            key=stem+'.atlas_id';value=matched['value']
            evidence=dict(matched,value=value,frame_id=pixel['frame_id'],frame_sha256=pixel['frame_sha256'],
                roi_original_xyxy=deepcopy(roi),method='existing_Atlas_face_SIFT_RANSAC_in_current_target_control',
                control_evidence_id=control.get('evidence_id'),evidence_id=hashlib.sha256(json.dumps(
                    [pixel['frame_id'],pixel['frame_sha256'],key,roi],separators=(',',':')).encode()).hexdigest())
            result['values'][key]=value;result['evidence'][key]=evidence;ids.append(value);rects.append(roi)
        complete=len(ids)==3 and all(type(i)is int for i in ids) and len(set(ids))==3
        result['values']['target.complete']=True if complete else None
        result['evidence']['target.complete']=dict(value=True if complete else None,
            frame_id=pixel['frame_id'],frame_sha256=pixel['frame_sha256'],method='three_unique_current_target_portraits',
            evidence_id=hashlib.sha256((pixel['frame_sha256']+'target.complete').encode()).hexdigest(),
            constituent_rois=deepcopy(rects),reason='complete' if complete else 'missing_or_duplicate_target_portraits')
        result['reason']='target_identity_candidates' if complete else 'target_identity_or_coverage_unknown'
        return result
