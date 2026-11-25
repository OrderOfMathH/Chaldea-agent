"""JP support-refresh modal candidates from local Mash/Maa templates.

No capture, fixed click point, waiting, retry or error-as-success behavior.
The two source template sizes differ, so each has an explicit reference width.
"""
from pathlib import Path
import hashlib,json
import cv2,numpy as np
from t1_pixel_evidence03 import sha

ASSETS=Path(__file__).resolve().parent/'recognition/support_refresh03_candidate'
SCENE='support_refresh_confirmation'


class SupportRefreshPixels03:
    def __init__(self):
        self.assets_path=ASSETS/'manifest.json';self.assets_sha256=sha(self.assets_path)
        self.meta=json.loads(self.assets_path.read_bytes());self.refs={}
        for key,item in self.meta['assets'].items():
            self.refs[key]=cv2.imdecode(np.frombuffer((ASSETS/item['file']).read_bytes(),np.uint8),cv2.IMREAD_COLOR)

    def _match(self,image,key):
        item=self.meta['assets'][key];height,width=image.shape[:2]
        x,y,w,h=item['search_region_normalized_xywh']
        roi=[round(x*width),round(y*height),round((x+w)*width),round((y+h)*height)]
        region=image[roi[1]:roi[3],roi[0]:roi[2]]
        ref=cv2.resize(self.refs[key],None,fx=width/item['reference_width'],
                       fy=width/item['reference_width'],interpolation=cv2.INTER_AREA)
        gray=cv2.cvtColor(region,cv2.COLOR_BGR2GRAY);template=cv2.cvtColor(ref,cv2.COLOR_BGR2GRAY)
        scores=cv2.matchTemplate(gray,template,cv2.TM_CCOEFF_NORMED)
        scores=np.nan_to_num(scores,nan=-1.,posinf=-1.,neginf=-1.)
        _,score,_,(left,top)=cv2.minMaxLoc(scores);rh,rw=ref.shape[:2]
        rect=[roi[0]+left,roi[1]+top,roi[0]+left+rw,roi[1]+top+rh]
        # A second disjoint affirmative label cannot supply one definite control.
        scores[max(0,top-rh+1):min(scores.shape[0],top+rh),
               max(0,left-rw+1):min(scores.shape[1],left+rw)]=-1.
        second=float(scores.max());unique=score>=item['minimum'] and second<item['minimum']
        return dict(value=True if unique else None,score=float(score),second_score=second,
            minimum=item['minimum'],rect=rect if unique else None,search_roi_original_xyxy=roi,
            method='unique_positive_template_at_explicit_scale',reference_asset=item['file'],
            reason='positive_unique_template' if unique else 'missing_or_multiple_template_matches')

    def analyze(self,path,frame_id=None):
        raw=Path(path).read_bytes();hashed=hashlib.sha256(raw).hexdigest()
        image=cv2.imdecode(np.frombuffer(raw,np.uint8),cv2.IMREAD_COLOR)
        if image is None:raise ValueError('support_refresh_image_unreadable')
        height,width=image.shape[:2]
        if width<640 or abs(width/height-16/9)>.012:
            raise ValueError('support_refresh_full_16x9_frame_required')
        frame_id=frame_id or hashed;evidence={}
        for key in self.refs:
            evidence[key]=dict(self._match(image,key),frame_id=frame_id,frame_sha256=hashed)
        modal=all(evidence[key]['value'] is True for key in ('modal_title','confirm_yes'))
        scene=SCENE if modal else None;control=None
        evidence['scene']=dict(value=scene,frame_id=frame_id,frame_sha256=hashed,
            method='same_frame_refresh_title_and_unique_affirmative_label',requires=['modal_title','confirm_yes'])
        if modal:
            control=dict(value=True,role='confirm_support_refresh',rect=evidence['confirm_yes']['rect'],
                frame_id=frame_id,frame_sha256=hashed,evidence=evidence['confirm_yes'],accepted=False)
        return dict(scene=scene,frame_id=frame_id,frame_sha256=hashed,resolution=[width,height],
            confirm_control=control,evidence=evidence,assets_sha256=self.assets_sha256,
            accepted=False,native_validated=False,device_dispatch=False)
