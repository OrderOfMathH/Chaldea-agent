"""Visible native NP cards; independent art identity, current clear ribbon, ordinal.

Only the reviewed Quick ribbons are calibrated. Hidden slots have no pixel
identity/state; the existing caller owns current gauge and prior party binding.
"""
from pathlib import Path
from copy import deepcopy
import hashlib,json,time
import cv2,numpy as np
from basic_faces03 import match_face
from t1_pixel_evidence03 import crop,template_score
from np_order_badges03 import NPOrderBadges03,merge_badge_orders

APP=Path(__file__).resolve().parent
ASSETS=APP/'recognition/native_np_cards03'
COMMAND_ASSETS=APP/'recognition/native_command_cards03/commands_JP'
BADGE_ASSETS=APP/'recognition/np_order_badges03'

def rgb_file(p):
    im=cv2.imdecode(np.frombuffer(Path(p).read_bytes(),np.uint8),cv2.IMREAD_UNCHANGED)
    if im is None:raise ValueError('native_NP_asset_decode_failed')
    return cv2.cvtColor(im,cv2.COLOR_BGRA2RGBA if im.shape[2]==4 else cv2.COLOR_BGR2RGB)

def green_mask(rgb):
    return cv2.inRange(cv2.cvtColor(rgb,cv2.COLOR_RGB2HSV),np.array([35,100,70]),np.array([90,255,255]))

def shape(rgb):return cv2.GaussianBlur(green_mask(rgb),(3,3),0)

class NativeNPCards03:
    def __init__(self,assets=ASSETS,command_assets=COMMAND_ASSETS,badge_assets=BADGE_ASSETS):
        self.assets=Path(assets);self.meta=json.loads((self.assets/'manifest.json').read_text(encoding='utf8'))
        self.patterns={p['atlas_id']:(p,rgb_file(self.assets/p['file'])) for p in self.meta['patterns']}
        self.shape_references={identity:[(entry['file'],ref)]+[(r['file'],rgb_file(self.assets/r['file'])) for r in entry.get('shape_references',[])]
            for identity,(entry,ref) in self.patterns.items()}
        self.brightness={}
        for identity,(entry,ref) in self.patterns.items():
            mask=green_mask(ref)>0
            references=[(entry['file'],ref)]+[(r['file'],rgb_file(self.assets/r['file'])) for r in entry.get('brightness_references',[])]
            self.brightness[identity]=[dict(reference=file,median=float(np.median(cv2.cvtColor(im,cv2.COLOR_RGB2HSV)[:,:,2][mask])))
                for file,im in references]
        self.sift=cv2.SIFT_create();self.matcher=cv2.BFMatcher();self.refs=[]
        for p in sorted(Path(command_assets).glob('*/*.png')):
            im=rgb_file(p);mask=((im[:,:,3]>128)*255).astype(np.uint8) if im.shape[2]==4 else None
            kp,des=self.sift.detectAndCompute(cv2.cvtColor(im[:,:,:3],cv2.COLOR_RGB2GRAY),mask)
            if des is not None:self.refs.append((dict(atlas_id=int(p.parent.name),file=str(p)),kp,des))
        if not self.refs:raise ValueError('native_NP_independent_command_art_missing')
        self.badges=NPOrderBadges03(assets=badge_assets)

    def analyze_rgb(self,rgb,*,frame_id,frame_sha256,context,card_page_visible):
        if not isinstance(rgb,np.ndarray) or rgb.shape!=(1440,2560,3) or rgb.dtype!=np.uint8:
            raise ValueError('native_NP_original_2560x1440_RGB_required')
        start=time.perf_counter();result=dict(frame_id=frame_id,frame_sha256=frame_sha256,context=deepcopy(context),values={},evidence={},slots=[],accepted=False,reason='current_card_page_not_confirmed')
        if card_page_visible is not True:return result
        rois={int(k):v for k,v in self.meta['np_rois'].items()}
        def put(key,value,roi,method,**details):
            result['values'][key]=value
            result['evidence'][key]=dict(value=value,frame_id=frame_id,frame_sha256=frame_sha256,
                evidence_id=hashlib.sha256((frame_sha256+key+str(value)).encode()).hexdigest(),
                roi_original_xyxy=roi,method=method,**details)
        for slot,roi in rois.items():
            identity=match_face(cv2.cvtColor(crop(rgb,roi),cv2.COLOR_RGB2BGR),self.sift,self.matcher,self.refs)
            who=identity['value'];record=dict(slot=slot,identity=identity);result['slots'].append(record)
            if who is None:continue
            stem=f'np_card.{slot}'
            if who not in self.patterns:continue
            entry,ref=self.patterns[who];r=entry['roi'];dx,dy=entry['search_padding']
            # Reference geometry is local to its reviewed NP slot. Identity at a
            # different slot remains known; its clear-state geometry is unknown.
            if not roi[0]<=r[0]<r[2]<=roi[2]:continue
            search=[r[0]-dx,r[1]-dy,r[2]+dx,r[3]+dy]
            hit=template_score(shape(crop(rgb,search)),shape(ref));patch=crop(crop(rgb,search),hit['rect'])
            mask=green_mask(ref)>0
            border=cv2.dilate(mask.astype(np.uint8),np.ones((3,3),np.uint8))
            localized=hit
            hit=max((dict(template_score(shape(patch)*border,shape(image)*border),shape_reference=file)
                for file,image in self.shape_references[who]),key=lambda h:h['score'])
            hit['rect']=localized['rect'];hit['localization']=localized
            hit['shape_region']='complete_reference_ribbon_plus_one_pixel_boundary_excludes_external_bonus_glow'
            current=float(np.median(cv2.cvtColor(patch,cv2.COLOR_RGB2HSV)[:,:,2][mask]))
            references=[dict(r,difference=abs(current-r['median'])) for r in self.brightness[who]]
            best=min(references,key=lambda r:r['difference'])
            hit['brightness_medians']=[best['median'],current];hit['brightness_difference']=best['difference']
            hit['brightness_references']=references;hit['brightness_reference']=best['reference'];record['clear']=hit
            clear=hit['score']>=.97 and hit['mae']<=15 and hit['brightness_difference']<=15
            x,y,x2,y2=hit['rect'];actual=[search[0]+x,search[1]+y,search[0]+x2,search[1]+y2]
            for suffix,value in (('enabled',True),('sealed',False),('order',0),('control',True)):
                put(stem+'.'+suffix,value if clear else None,actual,'positive_complete_clear_Quick_NP_ribbon_and_current_brightness',match=hit,
                    scope='reviewed_current_art_only_not_all_NP_cards')
        badges=self.badges.analyze_rgb(rgb,np_rois=rois,frame_id=frame_id,frame_sha256=frame_sha256,context=context)
        merge_badge_orders(result,badges);result['badges']=badges['slots']
        # A battlefield portrait inside this rectangle is not an NP card.
        # Publish its art identity only with this slot's positive card/ordinal.
        for row in result['slots']:
            slot=row['slot'];order=result['values'].get(f'np_card.{slot}.order');who=row['identity']['value']
            if who is not None and type(order) is int and order in (0,1,2,3):
                put(f'np_card.{slot}.atlas_id',who,rois[slot],'independent_JP_command_art_SIFT_RANSAC',match=row['identity'])
        result['algorithm_ms']=(time.perf_counter()-start)*1000;result['reason']='pixel_candidates'
        return result
