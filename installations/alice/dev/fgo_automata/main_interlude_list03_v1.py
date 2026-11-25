"""Main Interlude list anchors and one list swipe; no quest/tap inference."""
from pathlib import Path
import json,time
import cv2
import numpy as np
import login_bonus03_v1 as base
from support_vision import read_image,crop
from support_policy import digest

APP=Path(__file__).resolve().parent;ASSETS=APP/'recognition/main_interlude_list03_v1'
VERSION='main-interlude-list03-1';ROLE='main_interlude_list_scroll'
PURPOSE='one_main_interlude_list_scroll_zero_resources';sha=base.sha

class MainInterludeList03(base.LoginBonus03):
    def __init__(self):
        if sha(APP/'login_bonus03_v1.py')!='78c00a097f8656a81b9bfa25f766384b837e09a7189bf38ef1562e0ce7648ca0':
            raise ValueError('frozen_match_helper_changed')
        self.assets_sha256=sha(ASSETS/'manifest.json');self.meta=json.loads((ASSETS/'manifest.json').read_text(encoding='utf-8'));self.refs={}
        for k,e in self.meta['entries'].items():
            p=ASSETS/e['file']
            if sha(p)!=e['sha256']:raise ValueError('main_interlude_list_asset_changed')
            self.refs[k]=read_image(p)

    def headings(self,im):
        # Repeated labels move with the list; do not freeze a particular row.
        area=[650,90,568,510];region=crop(im,area);found=[]
        for key in ('heading_brown','heading_white','heading_gold'):
            ref=self.refs[key];h,w=ref.shape[:2];scores=cv2.matchTemplate(region,ref,cv2.TM_CCOEFF_NORMED)
            for _ in range(5):
                _,score,_,(x,y)=cv2.minMaxLoc(scores)
                if score<.985:break
                error=float(np.abs(region[y:y+h,x:x+w].astype('float32')-ref.astype('float32')).mean())
                if error<=10 and not any(abs(y+area[1]-f['box'][1])<20 for f in found):
                    found.append(dict(template=key,score=score,color_error=error,present=True,box=[x+area[0],y+area[1],w,h]))
                scores[max(0,y-h):y+h,max(0,x-w):x+w]=-1
        return sorted(found,key=lambda r:r['box'][1])

    def analyze(self,path,*,frame_id=None):
        started=time.perf_counter();hashed=sha(path);raw=read_image(path);h,w=raw.shape[:2]
        if abs(w/h-16/9)>.012 or w<640:raise ValueError('main_interlude_list_full_16x9_required')
        im=cv2.resize(raw,(1280,720),interpolation=cv2.INTER_AREA)
        anchors={k:self.match(im,k,[b[0]-4,b[1]-4,b[2]+8,b[3]+8])
            for k in ('close','menu') for b in [self.meta['entries'][k]['source_roi_xywh_1280']]}
        headings=self.headings(im)
        track=[1237,90,40,500];hsv=cv2.cvtColor(crop(im,track),cv2.COLOR_BGR2HSV)
        mask=((hsv[:,:,1]<65)&(hsv[:,:,2]>220)).astype('uint8')
        _,_,stats,_=cv2.connectedComponentsWithStats(mask,8)
        thumbs=[list(map(int,s[:4])) for s in stats[1:] if 12<=s[2]<=30 and 40<=s[3]<=250 and s[4]>500]
        thumb=None
        if len(thumbs)==1:
            x,y,bw,bh=thumbs[0];thumb=[x+track[0],y+track[1],bw,bh]
        present=all(a['present'] is True for a in anchors.values()) and len(headings)>=2 and thumb is not None
        sx=w/1280;sy=h/720
        def original(b):return [round(v*s) for v,s in zip(b,(sx,sy,sx,sy))]
        viewport=[650,280,568,320];x,y,bw,bh=original(viewport)
        result=dict(version=VERSION,frame_id=frame_id or hashed,frame_sha256=hashed,resolution=[w,h],
            source_path=str(Path(path).resolve()),assets_sha256=self.assets_sha256,
            scene='main_interlude_list' if present else None,list_anchors=anchors,list_headings=headings,
            stable_ui_rois_original_xywh={k:original(a['box']) if a['box'] else None for k,a in anchors.items()},
            scrollbar=dict(status='candidate' if thumb else 'unknown',box=thumb,coordinate_space='1280x720_xywh'),
            list_viewport=dict(box=viewport,original_xywh=original(viewport),coordinate_space='1280x720_xywh'),
            target_entry=dict(status='unknown',quest_id=None,control=None,reason='Ooku_entry_not_recognized_not_reliable_absence'),
            controls=[],quest=None,team=None,ap_current=None,inventory=None,parent_confirm_verified=False,
            accepted=False,production_accepted=False,device_dispatch=False,source_calibration_only=True,independent_tests=0,
            expected_poststate='observe_and_pause_no_repeat_or_tap')
        if present and thumb[1]+thumb[3]<575:
            result['controls']=[dict(role=ROLE,binding=None,frame_id=result['frame_id'],enabled=True,accepted=False,
                rect=[x,y,x+bw,y+bh],gesture=dict(start=[round(1195*sx),round(580*sy)],end=[round(1195*sx),round(350*sy)],duration_ms=300),
                viewport_roi_original_xywh=original(viewport),purpose=PURPOSE,input_semantics='swipe_only_never_tap',max_inputs=1,resource_cost=0,
                evidence_id=digest(dict(frame=hashed,anchors=anchors,headings=headings,thumb=thumb,assets=self.assets_sha256)))]
        if sha(path)!=hashed:raise ValueError('main_interlude_list_source_changed')
        result['algorithm_ms']=(time.perf_counter()-started)*1000
        return result

def home_to_main_interlude_candidate(before,after):
    valid=(before.get('version')=='home-main-interlude03-1' and before.get('scene')=='home'
        and len(before.get('controls',[]))==1 and before['controls'][0]['role']=='home_open_main_interlude'
        and after.get('version')==VERSION and after.get('scene')=='main_interlude_list'
        and all(after.get('list_anchors',{}).get(k,{}).get('present') is True for k in ('close','menu'))
        and len(after.get('list_headings',[]))>=2 and after.get('scrollbar',{}).get('status')=='candidate'
        and before.get('frame_sha256')!=after.get('frame_sha256'))
    return dict(status='candidate' if valid else 'unknown',main_interlude_open_effect_candidate=True if valid else None,
        before_frame_sha256=before.get('frame_sha256'),after_frame_sha256=after.get('frame_sha256'),
        from_scene='home',to_scene='main_interlude_list',quest=None,parent_confirm_verified=False,accepted=False,
        reason='requires_original_returned_tap_and_clock_binding_not_parent_confirm_or_Ooku')
