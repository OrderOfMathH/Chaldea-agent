"""Exact visible HOME Main Interlude title and unobscured button portion only."""
from copy import deepcopy
from pathlib import Path
import json,time
import cv2
import login_bonus03_v1 as base
from home_navigation03_v1 import HomeNavigation03
from support_vision import read_image
from support_policy import digest

APP=Path(__file__).resolve().parent
ASSETS=APP/'recognition/home_main_interlude03_v1'
VERSION='home-main-interlude03-1'
ROLE='home_open_main_interlude'
PURPOSE='one_home_open_main_interlude_zero_resources'
sha=base.sha
HOME_PIN='03b1ce2ae0c28dd11a7ebe49706cc0de772df0ab460aecc5129f192c9215445f'
HOME_ASSETS_PIN='13c9fb51b00b9756e991232d8cbec30ae93f43c3b62d9526dffccee0982adf8d'

class MainInterludeHome03(base.LoginBonus03):
    def __init__(self):
        if sha(APP/'home_navigation03_v1.py')!=HOME_PIN:raise ValueError('frozen_home_reader_changed')
        self.home=HomeNavigation03()
        if self.home.assets_sha256!=HOME_ASSETS_PIN:raise ValueError('frozen_home_assets_changed')
        self.assets_sha256=sha(ASSETS/'manifest.json');self.meta=json.loads((ASSETS/'manifest.json').read_text(encoding='utf-8'));self.refs={}
        for k,e in self.meta['entries'].items():
            p=ASSETS/e['file']
            if sha(p)!=e['sha256']:raise ValueError('main_interlude_asset_changed')
            self.refs[k]=read_image(p)

    def analyze(self,path,*,frame_id=None):
        started=time.perf_counter();home=self.home.analyze(path,frame_id=frame_id)
        raw=read_image(path);h,w=raw.shape[:2];im=cv2.resize(raw,(1280,720),interpolation=cv2.INTER_AREA)
        hits={k:self.match(im,k,[b[0]-4,b[1]-4,b[2]+8,b[3]+8])
              for k,e in self.meta['entries'].items() for b in [e['source_roi_xywh_1280']]}
        present=home['scene']=='home' and all(x['present'] is True for x in hits.values())
        sx=w/1280;sy=h/720
        def original(b):return [round(v*s) for v,s in zip(b,(sx,sy,sx,sy))]
        safe=original(self.meta['safe_control_xywh_1280']);x,y,bw,bh=safe
        report=dict(version=VERSION,frame_id=home['frame_id'],frame_sha256=home['frame_sha256'],resolution=[w,h],
            source_path=str(Path(path).resolve()),scene=home['scene'],home_title=None,
            home_anchors=deepcopy(home['home_anchors']),stable_ui_rois_original_xywh=deepcopy(home['stable_ui_rois_original_xywh']),
            scrollbar=deepcopy(home['scrollbar']),list_viewport=deepcopy(home['list_viewport']),
            title=hits['title'],button_face=hits['button_face'],assets_sha256=self.assets_sha256,
            title_roi_original_xywh=original(hits['title']['box']) if hits['title']['box'] else None,
            button_roi_original_xywh=original(hits['button_face']['box']) if hits['button_face']['box'] else None,
            controls=[],target_entry=dict(status='candidate' if present else 'unknown',kind='main_interlude_list_entry',
                quest_id=None,spot_id=None,reason='exact_visible_menu_title_only_not_Ooku_quest'),
            quest=None,team=None,ap_current=None,inventory=None,parent_confirm_verified=False,
            accepted=False,device_dispatch=False,production_accepted=False,source_calibration_only=True,independent_tests=0,
            expected_poststate='observe_actual_main_interlude_list_or_unknown_then_pause')
        if present:
            report['controls']=[dict(role=ROLE,caption='メイン・インタールード',binding=None,frame_id=report['frame_id'],
                evidence_id=digest(dict(frame=report['frame_sha256'],title=hits['title'],body=hits['button_face'],safe_roi=safe,assets=self.assets_sha256)),
                enabled=True,rect=[x,y,x+bw,y+bh],title_roi_original_xywh=report['title_roi_original_xywh'],
                button_roi_original_xywh=report['button_roi_original_xywh'],unobscured_control_roi_original_xywh=safe,
                purpose=PURPOSE,max_inputs=1,resource_cost=0,accepted=False)]
        if sha(path)!=report['frame_sha256']:raise ValueError('main_interlude_original_mutated')
        report['algorithm_ms']=(time.perf_counter()-started)*1000
        return report
