"""One small ordinal bank in each caller-supplied NP ROI; no action or identity.

References retain full visible 1st/2nd Attack badges from the existing f1620
video. Fixed viewport scaling only; no whole-screen phase or plan-order fill.
"""
from copy import deepcopy
from pathlib import Path
import hashlib,json
import cv2,numpy as np
from t1_pixel_evidence03 import crop,template_score

ASSETS=Path(__file__).resolve().parent/'recognition/np_order_badges03'


class NPOrderBadges03:
    def __init__(self,assets=ASSETS):
        assets=Path(assets)
        self.meta=json.loads((assets/'manifest.json').read_text(encoding='utf8'));self.refs={}
        for entry in self.meta['entries']:
            im=cv2.imdecode(np.frombuffer((assets/entry['file']).read_bytes(),np.uint8),cv2.IMREAD_COLOR)
            if im is None:raise ValueError('NP_badge_asset_decode_failed')
            self.refs[entry['order']]=cv2.cvtColor(im,cv2.COLOR_BGR2RGB)
        self.native_refs={order:cv2.resize(im,None,fx=2560/681,fy=2560/681,interpolation=cv2.INTER_CUBIC)
            for order,im in self.refs.items()}
        self.native_orders=set()
        self.native_variants={}
        for entry in self.meta.get('native_entries',[]):
            im=cv2.imdecode(np.frombuffer((assets/entry['file']).read_bytes(),np.uint8),cv2.IMREAD_COLOR)
            if im is None:raise ValueError('NP_native_badge_asset_decode_failed')
            ref=cv2.cvtColor(im,cv2.COLOR_BGR2RGB);order=entry['order']
            if order in self.native_orders:self.native_variants.setdefault(order,[]).append(ref)
            else:self.native_refs[order]=ref
            self.native_orders.add(order)

    def analyze_rgb(self,rgb,*,np_rois,frame_id,frame_sha256,context):
        if not isinstance(rgb,np.ndarray) or rgb.dtype!=np.uint8 or rgb.shape!=(1440,2560,3):
            raise ValueError('NP_badges_original_2560x1440_RGB_required')
        return self._read(rgb,self.native_refs,np_rois,frame_id,frame_sha256,context,'native')

    def analyze_reference_rgb(self,rgb,*,np_rois,frame_id,frame_sha256,context):
        if rgb.shape!=(383,681,3) or rgb.dtype!=np.uint8:raise ValueError('historical_681x383_RGB_required')
        return self._read(rgb,self.refs,np_rois,frame_id,frame_sha256,context,'historical_scaled_video')

    def _read(self,rgb,refs,np_rois,frame_id,frame_sha256,context,domain):
        if not isinstance(np_rois,dict) or set(np_rois)!={1,2,3}:raise ValueError('three_current_NP_ROIs_required')
        result=dict(frame_id=frame_id,frame_sha256=frame_sha256,context=deepcopy(context),domain=domain,
            values={},evidence={},slots=[],accepted=False,native_positive_validated=False)
        for slot,roi in sorted(np_rois.items()):
            region=crop(rgb,roi);hits=[]
            for order,ref in refs.items():
                variants=self.native_variants.get(order,[]) if domain=='native' else []
                best=max((template_score(region,image) for image in [ref,*variants]),key=lambda hit:hit['score'])
                hits.append(dict(best,order=order))
            hits.sort(key=lambda h:h['score'],reverse=True);best=hits[0];margin=best['score']-hits[1]['score']
            known=best['score']>=.97 and best['mae'] is not None and best['mae']<=15 and margin>=.03
            order=best['order'] if known else None
            result['slots'].append(dict(slot=slot,order=order,best=best,margin=margin,hits=hits,
                reason='complete_current_ordinal_badge' if known else 'no_complete_positive_badge_not_unselected'))
            if known:
                key=f'np_card.{slot}.order';x,y,x2,y2=best['rect'];absolute=[roi[0]+x,roi[1]+y,roi[0]+x2,roi[1]+y2]
                result['values'][key]=order
                result['evidence'][key]=dict(value=order,frame_id=frame_id,frame_sha256=frame_sha256,
                    evidence_id=hashlib.sha256((frame_sha256+key+str(order)).encode()).hexdigest(),
                    roi_original_xyxy=absolute,best=best,margin=margin,method='complete_ordinal_Attack_badge',
                    calibration_domain='native_saved_pixels' if domain=='native' and order in self.native_orders else 'historical_scaled_video',current_identity_supplied=False)
        return result


def merge_badge_orders(pixel,badges):
    """Selected overlay explicitly supersedes clear order0; other state is owned elsewhere."""
    if any(pixel.get(k)!=badges.get(k) for k in ('frame_id','frame_sha256')):raise ValueError('NP_badge_frame_changed')
    for key,value in badges['values'].items():
        old=pixel['values'].get(key)
        if old not in (None,0,value):
            pixel['values'][key]=None
            pixel['evidence'][key]=dict(value=None,reason='conflicting_positive_NP_ordinals',
                prior=deepcopy(pixel['evidence'].get(key)),badge=deepcopy(badges['evidence'][key]))
        else:
            evidence=deepcopy(badges['evidence'][key])
            if old==0:evidence['superseded_positive_unselected']=deepcopy(pixel['evidence'].get(key))
            pixel['values'][key]=value;pixel['evidence'][key]=evidence
    return pixel
