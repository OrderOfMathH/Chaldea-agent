"""Explicit blue normal-damage evidence for a supervised one-attempt trial.

This is separate from production verified_fusion. No missing-popup negative,
no device API, and no claim that small same-battle calibration generalizes.
"""
import math
from pathlib import Path


def digit_features(rgb, box):
    import cv2
    import numpy as np
    x1,y1,x2,y2=[int(v) for v in box]
    if not (100 <= x1 < x2 <= 1150 and 140 <= y1 < y2 <= 550):
        return dict(accepted=False,reason='outside_damage_region')
    roi=rgb[y1:y2,x1:x2]
    hsv=cv2.cvtColor(roi,cv2.COLOR_RGB2HSV)
    h,s,v=[hsv[:,:,i] for i in range(3)]
    blue=(h>=95)&(h<=130)&(s>=120)&(v>=100)
    gold=(h>=15)&(h<=40)&(s>=90)&(v>=160)
    dark=v<=80
    ratios=dict(blue=float(np.mean(blue)),gold=float(np.mean(gold)),dark=float(np.mean(dark)))
    width,height=x2-x1,y2-y1
    shape_ok=18<=width<=300 and 18<=height<=100
    # A single zero is narrower than the old 60px cutoff. For narrow glyphs,
    # additionally require an enclosed blue stroke with dark outline support;
    # a blue background/effect fragment cannot pass just by being narrow.
    stroke_ok=True;stroke_pixels=0;outline_ratio=None
    if width<60:
        count,labels,components,_=cv2.connectedComponentsWithStats(blue.astype(np.uint8),8)
        stroke_ok=False
        for component in range(1,count):
            x,y,w,h,area=components[component]
            if area<40 or h<12 or w<5 or x<=0 or y<=0 or x+w>=width or y+h>=height:continue
            selected=(labels==component).astype(np.uint8)
            rim=(cv2.dilate(selected,np.ones((3,3),np.uint8))>0)&(selected==0)
            outline=float(np.mean(dark[rim])) if np.any(rim) else 0
            if outline>=.25:
                stroke_ok=True;stroke_pixels=int(area);outline_ratio=outline;break
    accepted=shape_ok and stroke_ok and ratios['blue']>=.12 and ratios['gold']<=.12 and ratios['dark']>=.08
    return dict(accepted=accepted,reason='explicit_detected_blue_digits' if accepted else 'digit_appearance_not_supported',
        single_digit=width<60,stroke_pixels=stroke_pixels,outline_ratio=outline_ratio,**ratios)


class AttackBanner:
    """Read ordinal text in a fixed reviewed 1280x720 HUD; unknown abstains."""
    def __init__(self, directory):
        import cv2
        from PIL import Image
        import numpy as np
        self.templates={}
        for n in (1,2,3,4):
            image=np.asarray(Image.open(Path(directory)/('ordinal-%d.png'%n)).convert('RGB'))
            self.templates[n]=cv2.cvtColor(image,cv2.COLOR_RGB2GRAY)

    def predict(self,rgb):
        import cv2
        if rgb.shape[:2]!=(720,1280):raise ValueError('Reviewed banner geometry required')
        search=cv2.cvtColor(rgb[582:620,478:616],cv2.COLOR_RGB2GRAY)
        scores={n:float(cv2.minMaxLoc(cv2.matchTemplate(search,t,cv2.TM_CCOEFF_NORMED))[1]) for n,t in self.templates.items()}
        ranked=sorted(scores,key=scores.get,reverse=True)
        n=ranked[0]
        # Text is white with a dark outline; effects can degrade matching. No
        # ordinal is inferred from elapsed time or from a damage event counter.
        accepted=scores[n]>=.83 and scores[n]-scores[ranked[1]]>=.018
        return dict(position=n if accepted and n<=3 else None,
                    extra=accepted and n==4,score=scores[n],scores=scores)


class TrialDamageFusion:
    def __init__(self, maximum_age_ms=250, maximum_gap_ms=150, minimum_confidence=.80):
        self.maximum_age_ms=maximum_age_ms;self.maximum_gap_ms=maximum_gap_ms
        self.minimum_confidence=minimum_confidence
        self.position=0;self.banner_position=None;self.banner_count=0
        self.previous_normal=None;self.normal_streak=0;self.actual=[None]*3
        self.emitted=False;self.stopped=False;self.last_frame=None
        self.missed_required_positions=set()

    def feed(self,frame_id,captured_ms,now_ms,rgb,detections,banner):
        result=dict(actual_critical=list(self.actual),close_candidate=None,reason='unknown',
            missed_required_positions=sorted(self.missed_required_positions))
        if self.stopped or self.emitted:return dict(result,reason='finished')
        if (self.last_frame is not None and frame_id<=self.last_frame) or not 0<=now_ms-captured_ms<=self.maximum_age_ms:
            self.normal_streak=0;self.previous_normal=None
            return dict(result,reason='stale_or_reordered')
        self.last_frame=frame_id
        if banner.get('extra'):
            self.stopped=True
            return dict(result,reason='extra_started')
        n=banner.get('position')
        if n is None:
            self.normal_streak=0;self.previous_normal=None
            return dict(result,reason='ordinal_unknown')
        if n==self.banner_position:self.banner_count+=1
        else:self.banner_position=n;self.banner_count=1
        if self.banner_count<2:return dict(result,reason='ordinal_needs_second_frame')
        if n<self.position or n>self.position+1:
            self.stopped=True
            return dict(result,reason='ordinal_order_conflict')
        if n!=self.position:
            if self.position and self.actual[self.position-1] is None:
                self.missed_required_positions.add(self.position)
                result['missed_required_positions']=sorted(self.missed_required_positions)
            self.position=n;self.normal_streak=0;self.previous_normal=None
        positives=[d for d in detections if d['label']=='critical_damage_popup' and d['confidence']>=self.minimum_confidence
                   and 100<=d['xyxy'][0]<d['xyxy'][2]<=1150 and 140<=d['xyxy'][1]<d['xyxy'][3]<=550]
        normals=[]
        for d in detections:
            if d['label']=='normal_damage_number' and d['confidence']>=self.minimum_confidence:
                appearance=digit_features(rgb,d['xyxy'])
                if appearance['accepted']:normals.append(dict(d,appearance=appearance))
        if positives and normals:
            self.stopped=True
            return dict(result,reason='positive_negative_conflict')
        if positives:
            if self.actual[n-1] is False:
                self.stopped=True;self.actual[n-1]=None
                return dict(result,reason='conflicting_card_result',actual_critical=list(self.actual))
            self.actual[n-1]=True;self.normal_streak=0;self.previous_normal=None
            return dict(result,reason='trial_critical_popup',actual_critical=list(self.actual))
        if not normals:
            self.normal_streak=0;self.previous_normal=None
            return dict(result,reason='no_supported_damage')
        if self.actual[n-1] is True:
            self.stopped=True;self.actual[n-1]=None
            return dict(result,reason='conflicting_card_result',actual_critical=list(self.actual))
        previous=self.previous_normal
        if previous is not None and 0<captured_ms-previous['captured_ms']<=self.maximum_gap_ms:
            self.normal_streak+=1
        else:self.normal_streak=1
        self.previous_normal=dict(frame_id=frame_id,captured_ms=captured_ms)
        if self.normal_streak<2:return dict(result,reason='normal_needs_second_frame')
        self.actual[n-1]=False;self.emitted=True
        return dict(result,reason='trial_explicit_normal_digits',actual_critical=list(self.actual),
            close_candidate=dict(position=n,frame_id=frame_id,captured_ms=captured_ms,
                proof='two_distinct_frames_detected_blue_normal_damage_digits',
                detections=normals,source='supervised_trial_yolo_digit_fusion',
                production_verified_fusion=False))
