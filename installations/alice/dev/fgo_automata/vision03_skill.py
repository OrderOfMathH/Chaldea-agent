"""JP battle HUD and cooldown-marker candidates from one immutable image.

No device/OCR service/YOLO/download. Reuses retained BBC/Mash templates; their
source provenance does NOT establish independent evaluation or asset rights.
All coordinates describe a normalized 1280x720 VIEWPORT, never device clicks.
"""
from io import BytesIO
import hashlib
import json
from pathlib import Path
import time

import cv2
import numpy as np
from PIL import Image

APP=Path(__file__).resolve().parent
ROOT=APP.parents[1]
VERSION='vision03-jp-skill-1'


def sha(data):return hashlib.sha256(data).hexdigest()


def crop(image,box):
    x1,y1,x2,y2=box
    return image[y1:y2,x1:x2]


def white_mask(rgb):
    hsv=cv2.cvtColor(rgb,cv2.COLOR_RGB2HSV)
    return ((hsv[:,:,1]<100)&(hsv[:,:,2]>170)).astype('uint8')


def trim(mask):
    ys,xs=np.where(mask)
    if len(xs)<3:return None
    return mask[ys.min():ys.max()+1,xs.min():xs.max()+1]


class SkillPageReader:
    def __init__(self):
        bbc=APP/'runtime/BBchannel/assets/battle/JP'
        mash=ROOT/'research/external_automation_20261019/mash-app/sidecar/cv-code/tests/test_data/templates'
        paths=dict(attack=bbc/'attack.png',back=bbc/'back.png',cooldown=bbc/'incd.png',menu=bbc/'fight_menu_button.png',
                   battle_label=mash/'text_battle_label.png',turn_label=mash/'text_turn_label.png')
        self.templates={};self.assets=[]
        for key,path in paths.items():
            data=path.read_bytes()
            with Image.open(BytesIO(data)) as im:self.templates[key]=np.array(im.convert('RGB'))
            self.assets.append(dict(key=key,path=str(path.relative_to(ROOT)),sha256=sha(data)))
        bank=APP/'recognition/skill_jp_v1'
        self.manifest=json.loads((bank/'manifest.json').read_text(encoding='utf-8'))
        self.digits={}
        for entry in self.manifest['entries']:
            path=(bank/entry['file']).resolve()
            if bank.resolve() not in path.parents:raise ValueError('Template path escape')
            data=path.read_bytes()
            if sha(data)!=entry['sha256']:raise ValueError('Template hash mismatch')
            with Image.open(BytesIO(data)) as im:rgb=np.array(im.convert('RGB'))
            key=entry['key'];self.templates[key]=rgb
            if key.startswith('glyph'):
                binary=white_mask(rgb)
                _,labels,stats,_=cv2.connectedComponentsWithStats(binary,8)
                candidates=[(int(s[4]),i) for i,s in enumerate(stats[1:],1) if s[3]>=12]
                if not candidates:raise ValueError('No complete glyph in reference')
                _,index=max(candidates)
                self.digits[int(key[5:])]=trim((labels==index).astype('uint8'))
            self.assets.append(dict(key=key,path=str(path.relative_to(ROOT)),sha256=sha(data)))
        self.template_sha256=sha(json.dumps(self.assets,sort_keys=True).encode())

    def match(self,rgb,key,box,scales,threshold=.82):
        roi=cv2.cvtColor(crop(rgb,box),cv2.COLOR_RGB2GRAY)
        template=cv2.cvtColor(self.templates[key],cv2.COLOR_RGB2GRAY)
        best=dict(score=-1.,box=None)
        for scale in scales:
            ref=cv2.resize(template,None,fx=scale,fy=scale,interpolation=cv2.INTER_AREA)
            h,w=ref.shape
            if h>roi.shape[0] or w>roi.shape[1] or np.std(ref)<2:continue
            matrix=cv2.matchTemplate(roi,ref,cv2.TM_CCOEFF_NORMED)
            _,value,_,(x,y)=cv2.minMaxLoc(matrix)
            if np.isfinite(value) and value>best['score']:
                best=dict(score=float(value),box=[box[0]+x,box[1]+y,box[0]+x+w,box[1]+y+h],scale=scale)
        return dict(best,present=True if best['score']>=threshold else None,threshold=threshold)

    def number(self,rgb,box,wave=False):
        mask=white_mask(crop(rgb,box))
        count,_,stats,_=cv2.connectedComponentsWithStats(mask,8)
        parts=[]
        for x,y,w,h,area in stats[1:]:
            if h<12 or area<6 or w<3:continue
            glyph=mask[y:y+h,x:x+w];scores={}
            for digit,ref in self.digits.items():
                ratio=min(w/h,ref.shape[1]/ref.shape[0])/max(w/h,ref.shape[1]/ref.shape[0])
                resized=cv2.resize(ref,(int(w),int(h)),interpolation=cv2.INTER_NEAREST)>0
                target=glyph>0
                scores[digit]=float((target&resized).sum()/max(1,(target|resized).sum()))*ratio
            ranked=sorted(scores,key=scores.get,reverse=True);a,b=ranked[:2]
            digit=a if scores[a]>=.65 and scores[a]-scores[b]>=.08 else None
            clipped=x==0 or y==0 or x+w==mask.shape[1] or y+h==mask.shape[0]
            ys,xs=np.where(glyph)
            slope=float(np.polyfit(ys,xs,1)[0]) if len(set(ys))>1 else 0
            slash=(.2<w/h<.65 and slope<-.2 and scores[a]<.75)
            parts.append(dict(box=[int(x+box[0]),int(y+box[1]),int(x+w+box[0]),int(y+h+box[1])],
                              digit=None if clipped else digit,slash=bool(slash),clipped=bool(clipped),scores=scores))
        parts.sort(key=lambda p:p['box'][0])
        value=total=None
        if wave:
            if len(parts)==3 and parts[1]['slash'] and not any(p['clipped'] for p in parts):
                a,b=parts[0]['digit'],parts[2]['digit']
                if a is not None and b is not None and 1<=a<=b<=9:value,total=a,b
        elif 1<=len(parts)<=2 and all(p['digit'] is not None for p in parts):
            digits=[p['digit'] for p in parts]
            if digits[0]!=0:value=int(''.join(map(str,digits)))
        return dict(value=value,total=total,parts=parts,roi=box,confidence=None,
                    reason='complete_glyph_candidate' if value is not None else 'missing_clipped_or_ambiguous_digits')

    def predict_path(self,path,viewport=None,request_id=None,region='JP',frame_id=None):
        path=Path(path);data=path.read_bytes()
        if len(data)>32*1024*1024:raise ValueError('Oversized image')
        with Image.open(BytesIO(data)) as im:
            width,height=im.size
            if width*height>16*1024*1024:raise ValueError('Oversized image dimensions')
            if viewport is None:viewport=[0,0,width,height]
            if len(viewport)!=4 or any(type(v)is not int for v in viewport):raise ValueError('Explicit viewport required')
            x1,y1,x2,y2=viewport
            if not 0<=x1<x2<=width or not 0<=y1<y2<=height:raise ValueError('Viewport outside image')
            image=im.convert('RGB').crop(viewport)
            if abs(image.width/image.height-16/9)>.012 or image.width<640:raise ValueError('Reviewed full 16:9 viewport required')
            rgb=np.array(image.resize((1280,720),Image.Resampling.LANCZOS))
        started=time.perf_counter()
        result=dict(schema_version=VERSION,request_id=request_id,region=region,
            frame=dict(frame_id=frame_id or sha(data),sha256=sha(data),source_path=str(path.resolve()),width=width,height=height,
                       viewport=viewport,normalized_size=[1280,720]),
            producer=dict(id=VERSION,code_sha256=sha(Path(__file__).read_bytes()),template_sha256=self.template_sha256),
            scene=None,wave=None,turn=None,front_identity=[None]*3,skills=[],diagnostics={},
            device_dispatch=False,verified_for_execution=False,clock=None)
        if region!='JP':result['reason']='unsupported_region';return result
        markers={
            'battle':self.match(rgb,'battle_label',[760,0,930,60],[.45,.50,.55]),
            'turn':self.match(rgb,'turn_label',[760,60,880,125],[.45,.50,.55]),
            'attack':self.match(rgb,'attack',[1030,540,1260,715],[.60,.667,.73,1.0],threshold=.70),
            'menu':self.match(rgb,'menu',[1090,110,1280,310],[.60,.667,.73],threshold=.85),
            'back':self.match(rgb,'back',[1080,635,1280,720],[.60,.667,.73,1.0]),
        }
        result['diagnostics']['markers']=markers
        if markers['back']['present']:result['scene']='command_cards'
        elif markers['attack']['present'] and markers['menu']['present'] and markers['battle']['present']:result['scene']='battle_skill_page'
        wave=self.number(rgb,[875,0,946,46],wave=True)
        unit=self.match(rgb,'turn_unit',[890,75,1035,115],[1.0],threshold=.85)
        turn=self.number(rgb,[875,75,unit['box'][0],112]) if unit['present'] and unit['box'][0]>880 else dict(value=None,reason='turn_suffix_unknown')
        if markers['battle']['present']:result['wave']=wave['value']
        if markers['turn']['present']:result['turn']=turn['value']
        result['diagnostics'].update(wave=wave,turn=turn,turn_unit=unit,
            supported_glyphs=self.manifest['supported_glyphs'],unsupported_glyphs=self.manifest['unsupported_glyphs'])
        if result['scene']=='battle_skill_page':
            for front in range(3):
                for skill in range(3):
                    x=38+front*318+skill*88
                    box=[x,588,x+75,631]
                    hit=self.match(rgb,'cooldown',box,[.50,.60,.667,.75,.85,1.0],threshold=.85)
                    result['skills'].append(dict(front_slot=front+1,skill_slot=skill+1,owner=None,
                        cooldown_marker=hit['present'],available=False if hit['present'] else None,cooldown=None,
                        source_action_id=None,roi=box,match=hit,
                        reason='positive_cooldown_text' if hit['present'] else 'absence_does_not_prove_ready'))
        result['reason']='single_frame_candidates_only'
        result['inference_ms']=(time.perf_counter()-started)*1000
        return result


def project_candidates(result,context):
    """Project only directly observed fields to D59/06, leaving local IDs to 01.

    Identity/cooldown rows retain physical front_slot+skill_slot, NOT action IDs.
    A frame mutation between prediction and export is an error, not re-stamped.
    """
    from vision03_candidates import CandidateFrame
    frame=result['frame']
    candidate=CandidateFrame(frame['source_path'],context,frame_id=frame['frame_id'])
    if candidate.packet['frame']['sha256']!=frame['sha256']:raise ValueError('Predicted source frame changed')
    candidate.packet['models']['skill_page']=result['producer']
    def observed(key,value,known):
        ev=candidate.evidence(key,VERSION,result['producer']['template_sha256'])
        candidate.packet['fields'][key]=dict(status='candidate' if known else 'unknown',
            value=value,evidence=[ev] if known else [],verified_by=None)
    scene={'battle_skill_page':'battle_attack_marker','command_cards':'battle_cards'}.get(result['scene'])
    observed('scene',scene,scene is not None)
    observed('battle_context',dict(wave=result['wave'],turn=result['turn']),result['wave'] is not None or result['turn'] is not None)
    candidate.packet['diagnostics']['skill_page']=result
    candidate.packet['diagnostics']['cross_page_requirements']=[
        'front identities require current binding evidence, not plan positions',
        'physical skill slots must be bound locally by 01 before source_action_id use',
        'cooldown marker absence does not prove available',
        'target dialog/target effect/skill confirmation not recognized',
        'no same-frame five-card requirement on this page; retain original frame if using an accepted snapshot']
    return candidate


def cooldown_change(before,after,context_before,context_after,pair_order=None):
    """Compare explicitly ordered offline frames; never verify a skill effect.

    pair_order is curated dataset order, NOT a live clock or device receipt.
    Missing order, identical frames and lifecycle changes all abstain.
    """
    keys=('session_id','quest_attempt_id','identity_generation','operation_id','card_generation')
    bound=all(k in context_before and k in context_after and context_before[k]==context_after[k] and context_after[k] is not None for k in keys)
    bound=bound and before['frame']['sha256']!=after['frame']['sha256']
    bound=bound and before['scene']==after['scene']=='battle_skill_page'
    bound=bound and all(before[k] is not None and before[k]==after[k] for k in ('wave','turn'))
    bound=bound and before['producer']==after['producer']
    order=pair_order or {}
    ordered=(order.get('before_sha256')==before['frame']['sha256'] and
             order.get('after_sha256')==after['frame']['sha256'] and
             type(order.get('before_sequence')) is int and type(order.get('after_sequence')) is int and
             order['before_sequence']<order['after_sequence'] and bool(order.get('battle_family')))
    bound=bound and ordered
    old={(s['front_slot'],s['skill_slot']):s for s in before['skills']}
    changes=[]
    for row in after['skills']:
        key=(row['front_slot'],row['skill_slot']);previous=old.get(key,{})
        if bound and row['cooldown_marker'] is True and previous.get('cooldown_marker') is not True:
            changes.append(dict(front_slot=key[0],skill_slot=key[1],newly_detected_marker_candidate=True,
                previous_marker=previous.get('cooldown_marker'),current_marker=True,owner=None,
                source_action_id=None,previous_available=None,skill_effect_confirmed=None))
    return dict(schema_version='vision03-cooldown-change-1',context_bound=bool(bound),changes=changes,
        before_frame=before['frame'],after_frame=after['frame'],producer=after['producer'],
        verified_effect=False,device_dispatch=False,clock=None,pair_order=order,
        reason='offline_pair_no_freshness_or_target_effect_claim')
