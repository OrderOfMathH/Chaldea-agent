"""Native JP card pixels; original party/entity binding stays with the caller.

FastCard supplies independently sourced appearance/color matches. The current
clear-card bank is deliberately limited to reviewed appearance/color pairs;
an unknown overlay, new art or new pair remains unknown. No device capability.
"""
from copy import deepcopy
from pathlib import Path
import hashlib,json,time
import cv2,numpy as np
from PIL import Image
from fast_cards import FastCardDetector
from t1_pixel_evidence03 import crop,template_score

ASSETS=Path(__file__).resolve().parent/'recognition/native_command_cards03'
VERSION='native-command-cards03-1'


def turn_shape(rgb):
    gray=cv2.cvtColor(rgb,cv2.COLOR_RGB2GRAY)
    return cv2.normalize(gray,None,0,255,cv2.NORM_MINMAX)


class NativeCommandCards03:
    def __init__(self,assets=ASSETS):
        self.assets=Path(assets)
        raw=(self.assets/'manifest.json').read_bytes()
        self.meta=json.loads(raw);self.digest=hashlib.sha256(raw).hexdigest()
        self.refs={};self.masks={}
        for entry in self.meta['patterns']:
            with Image.open(self.assets/entry['file']) as im:self.refs[entry['key']]=np.array(im.convert('RGB'))
            if entry.get('mask_file'):
                with Image.open(self.assets/entry['mask_file']) as im:self.masks[entry['key']]=(np.array(im.convert('L'))>0).astype(np.uint8)
        self.turn_components={}
        for name,spec in self.meta['turn_components'].items():
            with Image.open(self.assets/spec['mask_file']) as im:mask=(np.array(im.convert('L'))>0).astype(np.uint8)
            refs=[]
            for entry in spec['references']:
                with Image.open(self.assets/entry['file']) as im:refs.append((entry['file'],turn_shape(np.array(im.convert('RGB'))*mask[:,:,None])))
            self.turn_components[name]=(spec,mask,refs)
        self.fast=FastCardDetector(assets=self.assets,bindings=[dict(party_member_id=str(i),asset_id=str(i))
            for i in self.meta['appearance_ids']],workers=1)

    def close(self):self.fast.close()

    def analyze_rgb(self,rgb,*,frame_id,frame_sha256,context):
        start=time.perf_counter()
        if not isinstance(rgb,np.ndarray) or rgb.shape!=(1440,2560,3) or rgb.dtype!=np.uint8:
            raise ValueError('native_command_cards_requires_original_2560x1440_RGB_uint8')
        result=dict(version=VERSION,frame_id=frame_id,frame_sha256=frame_sha256,size=[2560,1440],domain='native',
            context=deepcopy(context),calibration_sha256=self.digest,values={},evidence={},profiles=[],
            accepted=False,reason='page_anchors_unknown',code_implemented=True)
        def put(key,value,roi,method,**details):
            eid=hashlib.sha256(json.dumps([frame_id,frame_sha256,key,roi,self.digest],separators=(',',':')).encode()).hexdigest()
            result['values'][key]=value
            result['evidence'][key]=dict(value=value,frame_id=frame_id,frame_sha256=frame_sha256,
                evidence_id=eid,profile=VERSION,roi_original_xyxy=roi,method=method,**details)
        def pattern(entry,roi=None):
            roi=roi or entry['roi'];region=crop(rgb,roi);ref=self.refs[entry['key']]
            mask=self.masks.get(entry['key'])
            if mask is not None:
                if region.shape[:2]!=mask.shape:raise ValueError('native_card_glyph_mask_ROI_mismatch')
                region=region*mask[:,:,None];ref=ref*mask[:,:,None]
            hit=template_score(region,ref)
            hit['positive']=hit['score']>=.97 and hit['mae'] is not None and hit['mae']<=15
            if hit['rect']:
                x,y,x2,y2=hit['rect'];hit['roi_original_xyxy']=[x+roi[0],y+roi[1],x2+roi[0],y2+roi[1]]
            return hit
        patterns={p['key']:p for p in self.meta['patterns']}
        fast=self.fast.predict(Image.fromarray(rgb));result['fast']=fast
        back=pattern(patterns['back']);result['back']=back
        cards=fast.get('cards',[])
        page=(back['positive'] and fast['card_page_candidate'] and len(cards)==5 and all(c['color'] in ('B','A','Q') for c in cards))
        if not page:
            result['algorithm_ms']=(time.perf_counter()-start)*1000
            return result
        put('scene','battle_cards',back['roi_original_xyxy'],'native_Back_and_five_independent_color_ribbons')
        put('cards.back.control',True,back['roi_original_xyxy'],'positive_undimmed_Back',match=back)
        for key in ('wave','turn'):
            entry=patterns[key]
            if key=='turn':
                parts={}
                for name,(spec,mask,refs) in self.turn_components.items():
                    region=turn_shape(crop(rgb,spec['roi'])*mask[:,:,None])
                    best=max((dict(template_score(region,ref),reference=file) for file,ref in refs),key=lambda h:h['score'])
                    best['positive']=best['score']>=.97 and best['mae'] is not None and best['mae']<=15
                    best['roi_original_xyxy']=spec['roi'];parts[name]=best
                hit=dict(positive=all(p['positive'] for p in parts.values()),parts=parts,
                    score=min(p['score'] for p in parts.values()),method='independent_TURN_label_and_digit_with_immediate_unit_boundary')
            else:hit=pattern(entry)
            put('battle.'+key,entry['value'] if hit['positive'] else None,entry['roi'],
                'independent_TURN_label_and_digit_with_immediate_unit_boundary' if key=='turn' else 'complete_current_label_and_number_pattern',match=hit)
        complete=True;selection_complete=True
        for card in cards:
            slot=card['slot'];stem=f'card.{slot}';owner=card['owner'];color=card['color']
            identity=int(owner) if owner is not None else None
            put(stem+'.atlas_id',identity,card['xyxy'],'independent_JP_command_portrait_bank',
                scores=card['owner_scores'],resource=card['portrait_path'])
            put(stem+'.color',color,card['xyxy'],'independent_JP_color_ribbon_bank',scores=card['color_scores'])
            candidates=[p for p in self.meta['patterns'] if p.get('atlas_id')==identity and p.get('color')==color]
            roi=[60+(slot-1)*512,810,440+(slot-1)*512,1240]
            hits=[dict(pattern(entry,roi),reference=entry['key']) for entry in candidates]
            hits.sort(key=lambda h:h['score'],reverse=True)
            state=hits[0] if hits else None
            clear=bool(state and state['positive'])
            # Positive full clear portrait/ribbon appearance, including the
            # ordinal/disable overlay area. Absence of a badge is not evidence.
            state_roi=state['roi_original_xyxy'] if clear else roi
            for suffix,value in (('enabled',True),('disabled',False),('order',0),('control',True)):
                put(stem+'.'+suffix,value if clear else None,state_roi,
                    'positive_complete_clear_unselected_card_pattern',match=state,
                    scope='reviewed_current_appearance_color_pairs_only')
            complete=complete and identity is not None and color in ('B','A','Q')
            selection_complete=selection_complete and clear
        put('cards.complete',True if complete else None,[0,700,2560,1290],'five_independent_portrait_and_color_pairs')
        put('cards.selection_complete',True if complete and selection_complete else None,[0,810,2560,1240],
            'five_positive_complete_clear_unselected_patterns_NP_checked_separately')
        result['reason']='pixel_candidates'
        result['algorithm_ms']=(time.perf_counter()-start)*1000
        return result
