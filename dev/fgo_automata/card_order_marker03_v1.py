"""Historical first-selection animation candidate; no owner/entity/selectability."""
from pathlib import Path
import json,time
import cv2,numpy as np
from support_vision import read_image
from support_navigation03_v2 import sha

APP=Path(__file__).resolve().parent;ASSETS=APP/'recognition/card_order_marker03_v1'
VERSION='card-order-marker03-1';PROFILE='alice-reference-2880x2160'

class CardOrderMarker03:
    def __init__(self):
        self.assets_sha256=sha(ASSETS/'manifest.json');self.meta=json.loads((ASSETS/'manifest.json').read_text(encoding='utf-8'));self.refs={}
        for k,e in self.meta['entries'].items():
            p=ASSETS/e['file']
            if sha(p)!=e['sha256']:raise ValueError('card_order_asset_changed')
            self.refs[k]=read_image(p)

    def analyze(self,path,*,profile,frame_id=None):
        start=time.perf_counter();hsh=sha(path);im=read_image(path);h,w=im.shape[:2]
        r=dict(version=VERSION,profile=profile,frame_id=frame_id or hsh,frame_sha256=hsh,source_path=str(Path(path).resolve()),
            assets_sha256=self.assets_sha256,status='unsupported',selection_order=None,slot=None,owner=None,entity_id=None,
            selectable=None,selection_committed=None,hits=[],accepted=False,device_dispatch=False,independent_tests=0,current_clock=None)
        if profile!=PROFILE or (w,h)!=(2880,2160):r['reason']='current_native_layout_uncalibrated';return r
        area=im[1000:1700,100:2780];candidates=[]
        for scale in (.5,.6,.7,.8,.9,1.):
            ref=cv2.resize(self.refs['first'],None,fx=scale,fy=scale,interpolation=cv2.INTER_AREA)
            hh,ww=ref.shape[:2];scores=cv2.matchTemplate(area,ref,cv2.TM_CCOEFF_NORMED)
            _,score,_,(x,y)=cv2.minMaxLoc(scores)
            if score<.95:continue
            patch=area[y:y+hh,x:x+ww];error=float(np.abs(patch.astype(float)-ref).mean())
            if error>18:continue
            # Independently require the complete Attack word in the same badge.
            e1=self.meta['entries']['first']['source_roi_original_xywh'];e2=self.meta['entries']['attack']['source_roi_original_xywh']
            ax=100+x+round((e2[0]-e1[0])*scale);ay=1000+y+round((e2[1]-e1[1])*scale)
            a=cv2.resize(self.refs['attack'],None,fx=scale,fy=scale,interpolation=cv2.INTER_AREA);ah,aw=a.shape[:2]
            region=im[ay-3:ay+ah+3,ax-3:ax+aw+3]
            if region.shape[0]<ah or region.shape[1]<aw:continue
            _,asc,_,(xx,yy)=cv2.minMaxLoc(cv2.matchTemplate(region,a,cv2.TM_CCOEFF_NORMED))
            ae=float(np.abs(region[yy:yy+ah,xx:xx+aw].astype(float)-a).mean())
            if asc>=.95 and ae<=18:
                candidates.append(dict(scale=scale,first_score=score,first_color_error=error,attack_score=asc,attack_color_error=ae,
                    first_roi_original_xywh=[100+x,1000+y,ww,hh],attack_roi_original_xywh=[ax-3+xx,ay-3+yy,aw,ah]))
        r.update(status='candidate' if candidates else 'unknown',selection_order=1 if candidates else None,hits=candidates,
            reason='visible_first_Attack_animation_not_card_slot_or_native_input_receipt' if candidates else 'no_match_not_reliable_unselected_or_unselectable')
        if sha(path)!=hsh:raise ValueError('card_order_source_changed')
        r['algorithm_ms']=(time.perf_counter()-start)*1000;return r

    def compare(self,before_path,after_path,*,profile):
        before=self.analyze(before_path,profile=profile);after=self.analyze(after_path,profile=profile)
        return dict(version=VERSION,before=before,after=after,selection_order_candidate=after['selection_order'],
            onset_confirmed=None,accepted_input=None,selected_entity=None,other_cards_selectable=None,
            reason='positive_after_marker_with_before_diagnostic_no_reliable_absence_or_owner_journal',accepted=False)
