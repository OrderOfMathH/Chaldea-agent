"""One visible Ooku banner on the frozen Main Interlude v3 list. No input."""
from pathlib import Path
import json,time
import cv2
import numpy as np
import login_bonus03_v1 as base
from main_interlude_list03_v3 import MainInterludeList03
from support_vision import read_image
from support_policy import digest

APP=Path(__file__).resolve().parent
ASSETS=APP/'recognition/ooku_entry03_v1'
VERSION='ooku-entry03-1';ROLE='main_interlude_open_ooku'
PURPOSE='one_main_interlude_open_ooku_zero_resources'
sha=base.sha
LIST_PIN='f28db23d55679f2d6d37be4a638299f31109a6d3947c19b6f28479978899cca1'
LIST_ASSETS_PIN='4fad3d1d9b3b5ef5ddc2ef43c2f83d08bfbdece46ef152babcdf682e1fe997c8'

class OokuEntry03(base.LoginBonus03):
    def __init__(self):
        if sha(APP/'main_interlude_list03_v3.py')!=LIST_PIN:raise ValueError('frozen_list_v3_changed')
        self.list_reader=MainInterludeList03()
        if self.list_reader.assets_sha256!=LIST_ASSETS_PIN:raise ValueError('frozen_list_v3_assets_changed')
        self.assets_sha256=sha(ASSETS/'manifest.json')
        self.meta=json.loads((ASSETS/'manifest.json').read_text(encoding='utf-8'));self.refs={}
        for k,e in self.meta['entries'].items():
            p=ASSETS/e['file']
            if sha(p)!=e['sha256']:raise ValueError('ooku_asset_changed')
            self.refs[k]=read_image(p)

    def analyze(self,path,*,frame_id=None):
        started=time.perf_counter();page=self.list_reader.analyze(path,frame_id=frame_id)
        raw=read_image(path);h,w=raw.shape[:2]
        im=cv2.resize(raw,(1280,720),interpolation=cv2.INTER_AREA)
        # Search the SAME references across list positions. Never append a new
        # bank for each frame or use the original y coordinate as scene truth.
        hits={}
        for k,e in self.meta['entries'].items():
            b=e['source_roi_xywh_1280'];ref=self.refs[k];rh,rw=ref.shape[:2]
            x0=b[0]-4;y0=90;region=im[y0:610,x0:b[0]+b[2]+4]
            scores=cv2.matchTemplate(region,ref,cv2.TM_CCOEFF_NORMED)
            _,score,_,(xx,yy)=cv2.minMaxLoc(scores);patch=region[yy:yy+rh,xx:xx+rw]
            errors=np.abs(patch.astype('float32')-ref.astype('float32'))
            tile_errors=[float(t.mean()) for t in np.array_split(errors,8,axis=0)]
            error=float(errors.mean());x=xx+x0;y=yy+y0
            present=score>=.985 and error<=10 and max(tile_errors)<=16 and abs(x-b[0])<=2
            # More than one full matching location is ambiguous, not a second
            # opportunity to choose whichever happens to match the plan.
            scores[max(0,yy-rh):yy+rh,max(0,xx-rw):xx+rw]=-1
            duplicate=float(scores.max())>=.985
            hits[k]=dict(score=score,box=[x,y,rw,rh],color_error=error,color_tile_errors=tile_errors,
                duplicate_candidate=duplicate,present=True if present and not duplicate else None,
                search_roi_xywh_1280=[x0,y0,region.shape[1],region.shape[0]])
        shifts=[[hits[k]['box'][i]-self.meta['entries'][k]['source_roi_xywh_1280'][i] for i in (0,1)] if hits[k]['box'] else [999,999] for k in hits]
        aligned=all(max(d[i] for d in shifts)-min(d[i] for d in shifts)<=2 for i in (0,1))
        # A specific complete Japanese banner is independent page evidence.
        # Keep the frozen generic report UNKNOWN if its two-heading gate fails.
        anchors=(all(page['list_anchors'][k]['present'] is True for k in ('close','menu'))
            and page['scrollbar']['status']=='candidate' and len(page['list_headings'])>=1)
        present=anchors and all(r['present'] is True for r in hits.values()) and aligned
        sx=w/1280;sy=h/720
        def original(b):return [round(v*s) for v,s in zip(b,(sx,sy,sx,sy))]
        dx,dy=shifts[-1];b=self.meta['safe_control_xywh_1280'];safe=original([b[0]+dx,b[1]+dy,b[2],b[3]])
        rois={k:original(v['box']) if v['box'] else None for k,v in hits.items()};x,y,bw,bh=safe
        result=dict(version=VERSION,frame_id=page['frame_id'],frame_sha256=page['frame_sha256'],source_path=page['source_path'],
            resolution=[w,h],scene='main_interlude_list' if present else page['scene'],list_report=page,assets_sha256=self.assets_sha256,
            scene_basis='specific_complete_ooku_title_and_body_plus_close_menu_thumb_and_one_generic_heading' if present else 'frozen_generic_v3_only',
            title_hits=hits,title_and_body_aligned=aligned,rois_original_xywh=rois,controls=[],
            target_entry=dict(status='candidate' if present else 'unknown',kind='ooku_main_interlude_banner',
                caption='徳川廻天迷宮 大奥' if present else None,quest_id=None,spot_id=None,
                reason='complete_title_and_same_banner_body' if present else 'title_body_or_list_not_proven_not_reliable_absence'),
            quest=None,parent_confirm_verified=False,accepted=False,production_accepted=False,device_dispatch=False,
            source_calibration_only=True,independent_tests=0,
            expected_poststate='observe_actual_opened_page_unknown_until_separately_verified')
        for key in ('list_anchors','list_headings','scrollbar','list_viewport','stable_ui_rois_original_xywh'):
            result[key]=page[key]
        if present:
            result['controls']=[dict(role=ROLE,caption='徳川廻天迷宮 大奥',binding=None,frame_id=result['frame_id'],
                enabled=True,accepted=False,rect=[x,y,x+bw,y+bh],purpose=PURPOSE,max_inputs=1,resource_cost=0,
                input_semantics='single_tap_only',title_rois_original_xywh={k:v for k,v in rois.items() if k.startswith('title_')},
                button_roi_original_xywh=rois['banner_body'],unobscured_control_roi_original_xywh=safe,
                evidence_id=digest(dict(frame=result['frame_sha256'],title_and_body=hits,safe=safe,assets=self.assets_sha256)))]
        if sha(path)!=result['frame_sha256']:raise ValueError('ooku_original_mutated')
        result['algorithm_ms']=(time.perf_counter()-started)*1000
        return result


def ooku_scroll_candidate(before_path,after_path,*,before_frame_id=None,after_frame_id=None):
    """Original v3 motion criteria, specific Ooku after-page proof; no commit.

    This is NOT a successful frozen v3 replay. Its after scene may stay unknown
    in list_report; no caller-provided scene dict is promoted to pixels.
    """
    started=time.perf_counter();reader=OokuEntry03()
    before=reader.list_reader.analyze(before_path,frame_id=before_frame_id)
    after=reader.analyze(after_path,frame_id=after_frame_id)
    result=dict(version='ooku-entry03-scroll-1',status='unknown',scroll_effect_candidate=None,
        before=before,after=after,thumb_delta_y=None,content_motion=None,accepted=False,device_dispatch=False,
        generic_v3_after_scene=after['list_report']['scene'],quest=None,parent_confirm_verified=False,
        reason='requires_original_swipe_receipt_and_specific_ooku_after_page')
    if before['scene']=='main_interlude_list' and after['target_entry']['status']=='candidate' and before['resolution']==after['resolution']:
        b=before['scrollbar']['box'];a=after['scrollbar']['box'];delta=a[1]-b[1];result['thumb_delta_y']=delta
        images=[cv2.resize(read_image(p),(1280,720),interpolation=cv2.INTER_AREA) for p in (before_path,after_path)]
        orb=cv2.ORB_create(nfeatures=1400);mask=np.zeros((720,1280),np.uint8)
        mask[280:600,650:1218]=255;k1,d1=orb.detectAndCompute(images[0],mask)
        mask[:]=0;mask[95:600,650:1218]=255;k2,d2=orb.detectAndCompute(images[1],mask)
        motion=dict(status='unknown',before_roi_xywh=[650,280,568,320],after_search_roi_xywh=[650,95,568,505],coordinate_space='1280x720',matches=0)
        if d1 is not None and d2 is not None and len(d2)>=2:
            pairs=cv2.BFMatcher(cv2.NORM_HAMMING).knnMatch(d1,d2,k=2)
            matches=[p[0] for p in pairs if len(p)==2 and p[0].distance<.7*p[1].distance];motion['matches']=len(matches)
            if len(matches)>=20:
                s=np.float32([k1[m.queryIdx].pt for m in matches]);t=np.float32([k2[m.trainIdx].pt for m in matches])
                cv2.setRNGSeed(3);matrix,ins=cv2.estimateAffinePartial2D(s,t,method=cv2.RANSAC,ransacReprojThreshold=2)
                if matrix is not None and ins is not None:
                    selected=ins[:,0].astype(bool);count=int(selected.sum());span=np.ptp(s[selected],axis=0).tolist()
                    displacement=np.median(t[selected]-s[selected],axis=0).tolist()
                    ok=(count>=20 and count/len(matches)>=.6 and span[0]>=160 and span[1]>=40
                        and abs(matrix[0,0]-1)<=.01 and abs(matrix[0,1])<=.01
                        and abs(displacement[0])<=5 and -450<=displacement[1]<=-20)
                    motion.update(status='candidate' if ok else 'unknown',matrix=matrix.tolist(),inliers=count,
                        inlier_ratio=count/len(matches),source_span_xy=span,median_displacement_xy=displacement,
                        inlier_points_before_xy=s[selected].tolist(),inlier_points_after_xy=t[selected].tolist())
        result['content_motion']=motion
        if (delta>=10 and abs(a[0]-b[0])<=3 and abs(a[3]-b[3])<=5 and motion['status']=='candidate'
                and before['frame_sha256']!=after['frame_sha256']):
            result.update(status='candidate',scroll_effect_candidate=True)
    for p,r in ((before_path,before),(after_path,after)):
        if sha(p)!=r['frame_sha256']:raise ValueError('ooku_scroll_original_mutated')
    result['algorithm_ms']=(time.perf_counter()-started)*1000
    return result
