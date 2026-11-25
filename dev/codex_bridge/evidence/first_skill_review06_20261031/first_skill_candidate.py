"""Narrow offline pixel candidates, never controls or a native observation.

Reuse the original SkillPageReader white mask. No owner/Store/clock/context
creation. Explicit full-image ROIs are REVIEWED search regions, not click boxes.
No positive availability or target-effect promotion is implemented.
"""
from pathlib import Path
from io import BytesIO
import hashlib
import json
import sys
import cv2
import numpy as np
from PIL import Image

OUT=Path(__file__).resolve().parent
ROOT=OUT.parents[3]
sys.path.insert(0,str(ROOT/'dev/fgo_automata'))
from vision03_skill import white_mask,trim

def sha(b): return hashlib.sha256(b).hexdigest()

def rect(rgb,box):
    if (not isinstance(box,(list,tuple)) or len(box)!=4 or
            any(type(x)is not int for x in box)):
        raise ValueError('explicit_integer_source_roi_required')
    x,y,u,v=box
    if not 0<=x<u<=rgb.shape[1] or not 0<=y<v<=rgb.shape[0]:
        raise ValueError('roi_out_of_frame')
    return rgb[y:v,x:u]

class Reader:
    def __init__(self):
        raw=(OUT/'assets.json').read_bytes()
        self.manifest=json.loads(raw);self.asset_sha=sha(raw);self.refs={}
        for e in self.manifest['entries']:
            p=(OUT/e['file']).resolve()
            if p.parent!=OUT or sha(p.read_bytes())!=e['sha256']:
                raise ValueError('asset_integrity')
            self.refs[e['role']]=np.array(Image.open(p).convert('RGB'))

    def match(self,rgb,role,box,*,binary=False,threshold=.96):
        roi=rect(rgb,box);ref=self.refs[role]
        # A short, explicit scale set is development-only, not native calibration.
        target=white_mask(roi) if binary else cv2.cvtColor(roi,cv2.COLOR_RGB2GRAY)
        original=white_mask(ref) if binary else cv2.cvtColor(ref,cv2.COLOR_RGB2GRAY)
        best={'score':None,'rect_xyxy':None,'present':None}
        for scale in (.85,.9,.95,1.,1.05,1.1):
            template=cv2.resize(original,None,fx=scale,fy=scale,
                interpolation=cv2.INTER_NEAREST if binary else cv2.INTER_AREA)
            h,w=template.shape
            if h>=target.shape[0] or w>=target.shape[1] or template.std()<.01:continue
            m=cv2.matchTemplate(target,template,cv2.TM_CCOEFF_NORMED)
            _,score,_,(x,y)=cv2.minMaxLoc(m)
            # Clipped/edge contacts do not establish a complete glyph/portrait.
            if not (x>0 and y>0 and x+w<target.shape[1] and y+h<target.shape[0]):continue
            got=target[y:y+h,x:x+w]
            overlap=float(((got>0)&(template>0)).sum()/max(1,((got>0)|(template>0)).sum())) if binary else None
            if not np.isfinite(score):continue
            if best['score'] is None or score>best['score']:
                best=dict(score=float(score),mask_iou=overlap,scale=scale,
                    rect_xyxy=[box[0]+x,box[1]+y,box[0]+x+w,box[1]+y+h],
                    present=True if score>=threshold and (not binary or overlap>=.85) else None)
        return dict(best,threshold=threshold,confidence=None,role=role)

    def image(self,path):
        p=Path(path);raw=p.read_bytes()
        with Image.open(BytesIO(raw)) as im:rgb=np.array(im.convert('RGB'))
        return rgb,dict(path=str(p.resolve()),sha256=sha(raw),size=[rgb.shape[1],rgb.shape[0]])

    def cooldown(self,path,skill_roi):
        rgb,source=self.image(path)
        hit=self.match(rgb,'cooldown6',skill_roi,binary=True,threshold=.94)
        digit=self.digit6(rgb,skill_roi)
        # Only full positive 'ato 6' from this font is supported; other digits abstain.
        value=6 if hit['present'] is True and digit['value']==6 else None
        return dict(kind='physical_skill_cooldown_candidate',source=source,
            roi=list(skill_roi),cooldown_candidate=value,
            cooldown_digit_candidate=digit['value'],digit_diagnostic=digit,
            available_candidate=False if value is not None else None,
            positive_ready_candidate=None,owner=None,source_action_id=None,
            diagnostic=hit,**self.boundary())

    def digit6(self,rgb,box):
        """One complete CD-font 6 candidate. It alone does NOT prove cooldown."""
        refmask=white_mask(self.refs['digit6'])
        _,labels,stats,_=cv2.connectedComponentsWithStats(refmask,8)
        index=max(range(1,len(stats)),key=lambda i:stats[i][4])
        reference=trim((labels==index).astype('uint8'))
        mask=white_mask(rect(rgb,box))
        _,labels,stats,_=cv2.connectedComponentsWithStats(mask,8)
        parts=[]
        for i,(x,y,w,h,area) in enumerate(stats[1:],1):
            # Fixed development font scale. A different native font stays unknown.
            if not (28<=h<=48 and 5<=w<=40):continue
            clipped=(x==0 or y==0 or x+w==mask.shape[1] or y+h==mask.shape[0])
            target=(labels[y:y+h,x:x+w]==i)
            ref=cv2.resize(reference,(int(w),int(h)),interpolation=cv2.INTER_NEAREST)>0
            ratio=min(w/h,reference.shape[1]/reference.shape[0])/max(w/h,reference.shape[1]/reference.shape[0])
            iou=float((ref&target).sum()/max(1,(ref|target).sum()))
            kernel=np.ones((3,3),np.uint8)
            a=float((target & (cv2.dilate(ref.astype('uint8'),kernel)>0)).sum()/max(1,target.sum()))
            b=float((ref & (cv2.dilate(target.astype('uint8'),kernel)>0)).sum()/max(1,ref.sum()))
            score=min(a,b)
            parts.append(dict(rect_xyxy=[int(x+box[0]),int(y+box[1]),int(x+w+box[0]),int(y+h+box[1])],
                score=score,exact_iou=iou,aspect_ratio_similarity=float(ratio),clipped=bool(clipped)))
        # Reject a second digit or an edge component resembling a partial number.
        candidates=[p for p in parts if not p['clipped']]
        valid=len(parts)==len(candidates)==1 and candidates[0]['score']>=.97 and candidates[0]['aspect_ratio_similarity']>=.90
        return dict(value=6 if valid else None,parts=parts,threshold=.97,contour_tolerance_px=1,
            supported_digits=[6],reason='complete_digit_only_not_skill_or_effect')

    def target(self,path,panel_roi,portrait_rois):
        rgb,source=self.image(path)
        if len(portrait_rois)!=3:raise ValueError('three_explicit_portrait_search_regions_required')
        header=self.match(rgb,'target_header',panel_roi,binary=True,threshold=.96)
        close=self.match(rgb,'target_close',panel_roi,threshold=.96)
        faces=[self.match(rgb,'alice_face',b,threshold=.96) for b in portrait_rois]
        matches=[i+1 for i,f in enumerate(faces) if f['present'] is True]
        dialog=header['present'] is True and close['present'] is True
        unique=dialog and len(matches)==1
        return dict(kind='target_dialog_pixel_candidate',source=source,
            target_dialog_candidate=True if dialog else None,
            alice_appearance_slot=matches[0] if unique else None,
            appearance_atlas_id=505500 if unique else None,
            runtime_target_member=None,selected_member=None,enabled=None,
            previous_step_effect=None,target_effects=None,
            diagnostics=dict(header=header,close=close,portraits=faces),**self.boundary())

    def boundary(self):
        return dict(asset_manifest_sha256=self.asset_sha,clock=None,
            verified_for_execution=False,accepted=False,device_dispatch=False,
            controls=[],reason='offline_pixels_only_native_calibration_and_owner_binding_missing')
