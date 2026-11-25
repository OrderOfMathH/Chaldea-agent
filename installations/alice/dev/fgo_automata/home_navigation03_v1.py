"""Current JP home anchors and one list-only swipe proposal. No device input."""
from pathlib import Path
import json,time
import cv2
import numpy as np
import login_bonus03_v1 as base
from support_vision import read_image,crop
from support_policy import digest

APP=Path(__file__).resolve().parent
ASSETS=APP/'recognition/home_navigation03_v1'
VERSION='home-navigation03-1'
ROLE='home_list_scroll'
PURPOSE='one_home_list_scroll_zero_resources'
sha=base.sha

class HomeNavigation03(base.LoginBonus03):
    def __init__(self):
        if sha(APP/'login_bonus03_v1.py')!='d6460a3baf488aa434ffcfd632b1ae3fb6ddb9248ea997f97b760a59294a8b8a':
            raise ValueError('frozen_match_helper_changed')
        self.assets_sha256=sha(ASSETS/'manifest.json')
        self.meta=json.loads((ASSETS/'manifest.json').read_text(encoding='utf-8'));self.refs={}
        for k,e in self.meta['entries'].items():
            p=ASSETS/e['file']
            if sha(p)!=e['sha256']:raise ValueError('home_asset_changed')
            self.refs[k]=read_image(p)

    def analyze(self,path,*,frame_id=None):
        started=time.perf_counter();hashed=sha(path);raw=read_image(path);h,w=raw.shape[:2]
        if abs(w/h-16/9)>.012 or w<640:raise ValueError('home_full_16x9_required')
        im=cv2.resize(raw,(1280,720),interpolation=cv2.INTER_AREA)
        anchors={k:self.match(im,k,[b[0]-4,b[1]-4,b[2]+8,b[3]+8])
                 for k,e in self.meta['entries'].items() for b in [e['source_roi_xywh_1280']]}
        track=[1237,90,40,500];hsv=cv2.cvtColor(crop(im,track),cv2.COLOR_BGR2HSV)
        mask=((hsv[:,:,1]<65)&(hsv[:,:,2]>220)).astype('uint8')
        _,_,stats,_=cv2.connectedComponentsWithStats(mask,8)
        thumbs=[list(map(int,s[:4])) for s in stats[1:]
                if 12<=s[2]<=30 and 40<=s[3]<=250 and s[4]>500]
        thumb=None
        if len(thumbs)==1:
            x,y,bw,bh=thumbs[0];thumb=[x+track[0],y+track[1],bw,bh]
        home=all(a['present'] is True for a in anchors.values()) and thumb is not None
        # This is a source-calibrated scroll viewport, not a quest/button ROI.
        viewport=[650,280,568,320];gesture=dict(start=[1195,580],end=[1195,350],duration_ms=300)
        sx=w/1280;sy=h/720
        def original_box(b):return [round(v*s) for v,s in zip(b,(sx,sy,sx,sy))]
        def xyxy(b):
            x,y,bw,bh=original_box(b);return [x,y,x+bw,y+bh]
        scrollable=home and thumb[1]+thumb[3]<575
        report=dict(version=VERSION,frame_id=frame_id or hashed,frame_sha256=hashed,
            source_path=str(Path(path).resolve()),resolution=[w,h],assets_sha256=self.assets_sha256,
            scene='home' if home else None,home_title=None,home_anchors=anchors,
            stable_ui_rois_original_xywh={k:original_box(a['box']) if a['box'] else None for k,a in anchors.items()},
            scrollbar=dict(status='candidate' if thumb else 'unknown',box=thumb,coordinate_space='1280x720_xywh'),
            list_viewport=dict(box=viewport,original_xywh=original_box(viewport),coordinate_space='1280x720_xywh'),
            target_entry=dict(status='unknown',quest_id=None,control=None,reason='target_entry_not_recognized_no_quest_template_or_OCR'),
            controls=[],ap_current=None,ap_max=None,inventory=None,team=None,quest=None,
            parent_confirm_verified=False,accepted=False,device_dispatch=False,
            source_calibration_only=True,independent_test_battles=0,
            next_poststate='observe_and_pause_no_repeat_or_tap')
        if scrollable:
            report['controls']=[dict(role=ROLE,binding=None,enabled=True,frame_id=report['frame_id'],
                evidence_id=digest(dict(frame=hashed,anchors=anchors,thumb=thumb,viewport=viewport,assets=self.assets_sha256)),
                rect=xyxy(viewport),gesture=dict(start=[round(gesture['start'][0]*sx),round(gesture['start'][1]*sy)],
                    end=[round(gesture['end'][0]*sx),round(gesture['end'][1]*sy)],duration_ms=300),
                viewport_roi_original_xywh=original_box(viewport),accepted=False,
                purpose=PURPOSE,input_semantics='swipe_only_never_tap',max_inputs=1,resource_cost=0)]
        if sha(path)!=hashed:raise ValueError('home_frame_mutated')
        report['algorithm_ms']=(time.perf_counter()-started)*1000
        return report

def waxing_to_home_candidate(before,after,*,kind='waxing_moon_login_bonus'):
    if kind not in ('waxing_moon_login_bonus','consecutive_login_bonus','winter_countdown_login_bonus','winter_special_login_bonus','friend_points_notice'):raise ValueError('notice_home_kind_unsupported')
    valid=(before.get('scene')=='login_bonus_popup' and before.get('popup_kind')==kind
           and len(before.get('controls',[]))==1 and after.get('scene')=='home'
           and all(after.get('home_anchors',{}).get(k,{}).get('present') is True for k in ('notice','menu'))
           and after.get('scrollbar',{}).get('status')=='candidate'
           and before.get('frame_sha256')!=after.get('frame_sha256'))
    return dict(status='candidate' if valid else 'unknown',dismiss_effect_candidate=True if valid else None,
        fifth_dismiss_effect_candidate=True if valid and kind=='waxing_moon_login_bonus' else None,
        before_frame_sha256=before.get('frame_sha256'),after_frame_sha256=after.get('frame_sha256'),
        from_kind=kind,to_scene='home',home_observed=True if valid else None,
        parent_confirm_verified=False,quest_restored=None,team_restored=None,accepted=False,
        reason='requires_original_returned_receipt_and_clock_binding_not_parent_confirm_effect')
