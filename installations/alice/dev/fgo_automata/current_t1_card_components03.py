"""Native-sized component search, not native availability acceptance.

Uses old complete two-word badge glyphs at uniform template scales; does NOT
stretch the 4:3 reference frame or reuse its physical slot geometry. Native
physical rectangles come from the current original FastCard reader only.
"""
from copy import deepcopy
import time
import cv2,numpy as np
from card_skill03_v1 import glyph_evidence,word_features,hand04
from card_order_marker03_v1 import CardOrderMarker03

class NativeCardComponents03:
    def __init__(self):
        self.order=CardOrderMarker03();self.unable=hand04.UnableMarkerCandidates04()
        self.bank=[]
        for scale in (.5,.6,.7,.8,.9,1.):
            refs={k:cv2.resize(v,None,fx=scale,fy=scale,interpolation=cv2.INTER_AREA) for k,v in self.order.refs.items()}
            self.bank.append((scale,refs))

    def analyze(self,rgb,fast,*,frame_id,frame_sha256):
        start=time.perf_counter();result=dict(status='unknown',native_acceptance=False,
            frame_id=frame_id,frame_sha256=frame_sha256,cards=[],hits=[],selectable=None,
            reason='component_search_not_complete_native_hand_state',independent_tests=0)
        if rgb.shape[:2]!=(1440,2560):return dict(result,status='unsupported',reason='exact_native_size_required')
        cards=fast.get('cards',[])
        if not fast.get('card_page_candidate') or len(cards)!=5 or sorted(c['slot'] for c in cards)!=[1,2,3,4,5]:
            return dict(result,reason='current_complete_five_color_ROIs_and_Back_required')
        im=cv2.cvtColor(rgb,cv2.COLOR_RGB2BGR)
        e1=self.order.meta['entries']['first']['source_roi_original_xywh']
        e2=self.order.meta['entries']['attack']['source_roi_original_xywh']
        for card in cards:
            x1,y1,x2,y2=card['xyxy'];region=im[y1:y2,x1:x2];hits=[]
            for scale,refs in self.bank:
                ref=refs['first'];h,w=ref.shape[:2]
                if h>region.shape[0] or w>region.shape[1]:continue
                _,score,_,(x,y)=cv2.minMaxLoc(cv2.matchTemplate(region,ref,cv2.TM_CCOEFF_NORMED))
                if score<.80:continue
                first=glyph_evidence(ref,region[y:y+h,x:x+w],mode='bright',radius=1,threshold=.95)
                if first['present'] is not True:continue
                ax=x1+x+round((e2[0]-e1[0])*scale);ay=y1+y+round((e2[1]-e1[1])*scale)
                ah,aw=refs['attack'].shape[:2]
                if not(x1<=ax-3 and y1<=ay-3 and ax+aw+3<=x2 and ay+ah+3<=y2):continue
                area=im[ay-3:ay+ah+3,ax-3:ax+aw+3]
                _,asc,_,(dx,dy)=cv2.minMaxLoc(cv2.matchTemplate(area,refs['attack'],cv2.TM_CCOEFF_NORMED))
                attack=glyph_evidence(refs['attack'],area[dy:dy+ah,dx:dx+aw],mode='otsu',radius=1,threshold=.95,bands=3)
                px,py=ax-3+dx,ay-3+dy
                features=word_features(self.order.refs['attack'],im[py-8:py+ah+10,px-8:px+aw+10],scale,[8,8])
                if asc>=.80 and (attack['present'] is True or features['present'] is True):
                    hits.append(dict(slot=card['slot'],order=1,scale=scale,first=first,attack=attack,features=features,
                        first_roi_xywh=[x1+x,y1+y,w,h],attack_roi_xywh=[px,py,aw,ah]))
            unable=self.unable.analyze_roi(rgb,[x1,y1,x2-x1,y2-y1])
            result['hits'].extend(hits)
            result['cards'].append(dict(slot=card['slot'],observation_instance=f"{frame_id}:{card['slot']}",
                roi_original_xyxy=deepcopy(card['xyxy']),selection_state='unknown',selected_order=None,
                disabled=None,selectable=None,entity_id=None,unable_resource_candidates=unable,
                reason='JP_disable_rendering_and_positive_preinput_selectability_unvalidated'))
        # At most one unique first badge; conflicting physical slots abstain.
        selected={h['slot'] for h in result['hits']}
        if len(selected)==1:
            row=next(c for c in result['cards'] if c['slot']==next(iter(selected)))
            row.update(selection_state='selected_appearance_candidate',selected_order=1,
                reason='current_complete_two_word_badge_not_original_input_acceptance')
        if len(selected)>1:result['reason']='conflicting_first_badges'
        result['algorithm_ms']=(time.perf_counter()-start)*1000
        return result
