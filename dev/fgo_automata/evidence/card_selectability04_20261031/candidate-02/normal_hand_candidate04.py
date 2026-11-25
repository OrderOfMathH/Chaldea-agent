"""Bounded historical UI candidate. No runtime/device/Store or MASH imports.

Concept reference: MASH MIT commit 9813cd7f, check inability before face identity.
This implementation does not identify faces or create selectable=True. Normal
appearance, status-marker presence, order observations and source admission are
separate. It supports ONLY the declared reference-video profile.
"""
from pathlib import Path
import hashlib,json,sys,time
from concurrent.futures import ThreadPoolExecutor
import cv2
import numpy as np

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[4]
sys.path.insert(0,str(ROOT/'dev/fgo_automata'))
from card_order_marker03_v1 import CardOrderMarker03,PROFILE as ORDER_PROFILE
PROFILE='alice-reference-normal-hand-2880x2160-v1'
DESKTOP_PROFILE='historical-desktop-normal-hand-1104x661-v1'

def sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()
def rgb(path):
    im=cv2.imdecode(np.frombuffer(Path(path).read_bytes(),np.uint8),cv2.IMREAD_COLOR)
    if im is None:raise ValueError('unreadable_image')
    return cv2.cvtColor(im,cv2.COLOR_BGR2RGB)
def clip(im,box):
    x,y,w,h=box
    return im[y:y+h,x:x+w]
def finite_max(scores):
    scores=np.nan_to_num(scores,nan=-1,posinf=-1,neginf=-1)
    _,v,_,loc=cv2.minMaxLoc(scores)
    return float(v),loc

class UnableMarkerCandidates04:
    """Read resource icons only. No-match is unknown, never reliable absence."""
    def __init__(self):
        self.refs=[]
        sources=json.loads((HERE/'bank/sources.json').read_text(encoding='utf8'))
        for e in sources:
            p=HERE/'bank'/(e['name']+'.png')
            if sha(p)!=e['sha256']:raise ValueError('status_bank_changed')
            rgba=cv2.imdecode(np.frombuffer(p.read_bytes(),np.uint8),cv2.IMREAD_UNCHANGED)
            self.refs.append((e['name'],cv2.cvtColor(rgba[:,:,:3],cv2.COLOR_BGR2RGB),rgba[:,:,3]))
        self.scaled=[]
        for name,ref,alpha in self.refs:
            bank=[]
            for scale in (.75,1.,1.25,1.5,1.75,1.875,2.,2.5,3.,3.5,4.):
                tw=max(3,round(ref.shape[1]*scale*.5));th=max(3,round(ref.shape[0]*scale*.5))
                template=cv2.resize(ref,(tw,th),interpolation=cv2.INTER_AREA)
                mask=(cv2.resize(alpha,(tw,th),interpolation=cv2.INTER_AREA)>128).astype(np.uint8)*255
                bank.append((scale,template,mask))
            self.scaled.append((name,bank))

    def analyze_roi(self,im,box):
        # At half resolution the declared 1..4x asset scales cover the local
        # CN fixtures and reference-video overlays. This is not JP validation.
        region=cv2.resize(clip(im,box),None,fx=.5,fy=.5,interpolation=cv2.INTER_AREA)
        hits=[];best=[]
        for name,bank in self.scaled:
            candidates=[]
            for scale,template,mask in bank:
                th,tw=template.shape[:2]
                if th>region.shape[0] or tw>region.shape[1]:continue
                if not mask.any():continue
                score,(x,y)=finite_max(cv2.matchTemplate(region,template,cv2.TM_CCORR_NORMED,mask=mask))
                patch=region[y:y+th,x:x+tw];error=float(np.abs(patch.astype(float)-template).mean(axis=2)[mask>0].mean())
                c=dict(kind=name,score=score,color_mae=error,scale=scale,roi_original_xywh=[box[0]+x*2,box[1]+y*2,tw*2,th*2])
                candidates.append(c)
                if score>=.92 and error<=38:hits.append(c)
            if candidates:best.append(max(candidates,key=lambda x:x['score']))
        return dict(present=True if hits else None,hits=hits,best_per_kind=best,
            absence_verified=False,reason='positive_icon_candidate' if hits else 'no_match_is_unknown_not_absence')

class NormalHandCandidate04:
    """analyze(current_path, previous_path=None, profile=PROFILE).

    Only real input paths/SHA are returned. No caller frame_id or identity;
    current native owner/epoch/op admission is deliberately not represented.
    """
    def __init__(self,profile=PROFILE):
        if profile not in (PROFILE,DESKTOP_PROFILE):raise ValueError('unsupported_profile')
        self.profile=profile
        self.bank=HERE/'bank';self.manifest=json.loads((self.bank/'normal-bank.json').read_text(encoding='utf8'))
        if profile==DESKTOP_PROFILE:self.manifest=json.loads((self.bank/'desktop-bank.json').read_text(encoding='utf8'))
        self.refs={}
        for name,e in self.manifest['entries'].items():
            p=self.bank/e['file']
            if sha(p)!=e['sha256']:raise ValueError('normal_bank_changed:'+name)
            self.refs[name]=rgb(p)
        self.unable=UnableMarkerCandidates04();self.order=CardOrderMarker03()
        self.pool=ThreadPoolExecutor(max_workers=16,thread_name_prefix='offline-card-candidate')
        self.order_scaled=[]
        for scale in (.5,.6,.7,.8,.9,1.):
            self.order_scaled.append((scale,cv2.resize(self.order.refs['first'],None,fx=scale,fy=scale,interpolation=cv2.INTER_AREA),
                cv2.resize(self.order.refs['attack'],None,fx=scale,fy=scale,interpolation=cv2.INTER_AREA)))

    def close(self):self.pool.shutdown(wait=True)
    def __enter__(self):return self
    def __exit__(self,*args):self.close()

    def order_scale(self,im,item):
        # Exact source algorithm/search area/threshold, using predecoded BGR.
        scale,ref,a=item;area=im[1000:1700,100:2780]
        hh,ww=ref.shape[:2];_,score,_,(x,y)=cv2.minMaxLoc(cv2.matchTemplate(area,ref,cv2.TM_CCOEFF_NORMED))
        if score<.95:return None
        error=float(np.abs(area[y:y+hh,x:x+ww].astype(float)-ref).mean())
        if error>18:return None
        e1=self.order.meta['entries']['first']['source_roi_original_xywh'];e2=self.order.meta['entries']['attack']['source_roi_original_xywh']
        ax=100+x+round((e2[0]-e1[0])*scale);ay=1000+y+round((e2[1]-e1[1])*scale);ah,aw=a.shape[:2]
        region=im[ay-3:ay+ah+3,ax-3:ax+aw+3]
        if region.shape[0]<ah or region.shape[1]<aw:return None
        _,asc,_,(xx,yy)=cv2.minMaxLoc(cv2.matchTemplate(region,a,cv2.TM_CCOEFF_NORMED))
        ae=float(np.abs(region[yy:yy+ah,xx:xx+aw].astype(float)-a).mean())
        if asc>=.95 and ae<=18:return dict(scale=scale,first_score=score,first_color_error=error,attack_score=asc,attack_color_error=ae,
            first_roi_original_xywh=[100+x,1000+y,ww,hh],attack_roi_original_xywh=[ax-3+xx,ay-3+yy,aw,ah])
        return None

    def feature(self,im,name,threshold=.97,max_error=12):
        spec=self.manifest['entries'][name];x,y,w,h=spec['roi_original_xywh'];pad=8
        if x<0 or y<0 or x+w>im.shape[1] or y+h>im.shape[0]:return dict(matched=False,reason='out_of_bounds')
        left=max(0,x-pad);top=max(self.manifest['viewport_original_xywh'][1],y-pad)
        area=im[top:min(im.shape[0],y+h+pad),left:min(im.shape[1],x+w+pad)];ref=self.refs[name]
        score,(dx,dy)=finite_max(cv2.matchTemplate(area,ref,cv2.TM_CCOEFF_NORMED))
        patch=area[dy:dy+h,dx:dx+w];error=float(np.abs(patch.astype(float)-ref).mean())
        return dict(matched=score>=threshold and error<=max_error,score=score,color_mae=error,
            roi_original_xywh=[left+dx,top+dy,w,h],threshold=threshold,max_color_mae=max_error)

    def analyze(self,current_path,*,previous_path=None,profile=None):
        profile=profile or self.profile
        start=time.perf_counter();current_path=Path(current_path);data=current_path.read_bytes();before_sha=hashlib.sha256(data).hexdigest()
        bgr=cv2.imdecode(np.frombuffer(data,np.uint8),cv2.IMREAD_COLOR)
        if bgr is None:raise ValueError('unreadable_image')
        im=cv2.cvtColor(bgr,cv2.COLOR_BGR2RGB)
        r=dict(schema='normal-hand-candidate04-1',source_path=str(current_path.resolve()),source_sha256=before_sha,
            profile=profile,status='unsupported',cards=[],selectable=None,
            production_source_admission='not_performed',initial_inspect_context=None,
            live_identity_binding='not_performed',reason='exact_reference_profile_required')
        if profile!=self.profile or list(im.shape[:2])!=self.manifest['image_height_width']:return r
        order_futures=[self.pool.submit(self.order_scale,bgr,item) for item in self.order_scaled] if im.shape[:2]==(2160,2880) else []
        feature_futures={n:self.pool.submit(self.feature,im,n) for n in self.refs}
        status_futures={}
        for i in range(1,6):
            x,y,w,h=self.manifest['entries'][f'c{i}_panel']['roi_original_xywh']
            status_futures[i]=self.pool.submit(self.unable.analyze_roi,im,[x,y+round(h*.3),w,round(h*.5)])
        scene_names=('scene_back','scene_speed','scene_turn')
        prior=None;prior_scene_ok=False;prior_panel_ok=False;temporal=[];previous_sha=None
        if previous_path:
            previous_path=Path(previous_path);data=previous_path.read_bytes();previous_sha=hashlib.sha256(data).hexdigest()
            prior=cv2.cvtColor(cv2.imdecode(np.frombuffer(data,np.uint8),cv2.IMREAD_COLOR),cv2.COLOR_BGR2RGB)
            r['previous_source']=dict(path=str(previous_path.resolve()),sha256=previous_sha)
            if prior.shape==im.shape:
                pf={n:self.pool.submit(self.feature,prior,n) for n in list(scene_names)+[f'c{i}_panel' for i in range(1,6)]}
                prior_scene_ok=all(pf[n].result()['matched'] for n in scene_names)
                prior_panel_ok=all(pf[f'c{i}_panel'].result()['matched'] for i in range(1,6))
                # Always join, including tasks after a short-circuiting all().
                for future in pf.values():future.result()
            else:prior=None
        scene={n:feature_futures[n].result() for n in scene_names}
        hits=[v for future in order_futures if (v:=future.result()) is not None]
        supported=bool(order_futures)
        order=dict(version='card-order-marker03-1',status=('candidate' if hits else 'unknown') if supported else 'unsupported',selection_order=1 if hits else None,
            reason=('visible_first_Attack_animation_not_card_slot_or_native_input_receipt' if hits else 'no_match_not_reliable_unselected_or_unselectable') if supported else 'current_native_layout_uncalibrated',
            hits=hits,frame_sha256=before_sha,source_path=str(current_path.resolve()))
        for slot in range(1,6):
            p=self.manifest['entries'][f'c{slot}_panel']['roi_original_xywh']
            # Status overlay evidence first, conceptually independent of face.
            x,y,w,h=p;status_box=[x,y+round(h*.3),w,round(h*.5)]
            inability=status_futures[slot].result()
            features={n:feature_futures[f'c{slot}_{n}'].result() for n in ('panel','frame_left','frame_top','ribbon','status_zone')}
            body=clip(im,p);hsv=cv2.cvtColor(body,cv2.COLOR_RGB2HSV)
            ref=cv2.cvtColor(self.refs[f'c{slot}_panel'],cv2.COLOR_RGB2HSV)
            sat=float((hsv[:,:,1]>90).mean());sat_ref=float((ref[:,:,1]>90).mean())
            normal_color=abs(sat-sat_ref)<=.06
            pair_error=None
            if prior is not None:pair_error=float(np.abs(body.astype(float)-clip(prior,p)).mean())
            stable=pair_error is not None and pair_error<=8
            temporal.append(stable)
            normal=all(f['matched'] for f in features.values()) and normal_color
            reasons=[]
            if inability['present'] is True:reasons.append('unable_marker_candidate')
            if not normal:reasons.append('normal_full_card_appearance_not_established')
            if not stable:reasons.append('pair_unstable_or_missing')
            if order['selection_order'] is not None:reasons.append('order_marker_present_in_hand')
            r['cards'].append(dict(screen_slot=slot,roi_original_xywh=p,features=features,
                normal_color=dict(matched=normal_color,saturated_fraction=sat,reference_fraction=sat_ref),
                normal_full_card_appearance_candidate=normal,unable_state=inability,
                pair_mae=pair_error,pair_stable_candidate=stable,selectable=None,
                owner_identification_attempted=False,reasons=reasons,
                confidence=dict(kind='uncalibrated_similarity_not_probability',minimum_feature_ncc=min(f.get('score',-1) for f in features.values()))))
        single=(all(v['matched'] for v in scene.values()) and
            all(c['normal_full_card_appearance_candidate'] and c['unable_state']['present'] is not True for c in r['cards']))
        combination=(single and prior_scene_ok and prior_panel_ok and
            all(c['normal_full_card_appearance_candidate'] and c['unable_state']['present'] is not True for c in r['cards']) and
            all(temporal) and order['selection_order'] is None and order['status']!='unsupported' and
            previous_path is not None and Path(previous_path).resolve()!=current_path.resolve() and previous_sha!=before_sha)
        r.update(status='normal_unselected_visual_candidate' if combination else 'unknown',
            reason='positive_scene_plus_five_normal_panels_plus_consistent_pair; native_context_and_disabled_coverage_unverified' if combination else 'positive_combination_incomplete_or_excluded',
            scene_anchors=scene,order_marker=order,previous_normal_hand_candidate=prior_panel_ok,
            single_frame_normal_hand_appearance_candidate=single,viewport_original_xywh=self.manifest['viewport_original_xywh'],
            five_distinct_physical_ROIs=True,normal_unselected_visual_combination=combination,
            no_order_absence_claim=True,disabled_absence_verified=False,
            missing_for_selectability=['native_initial_inspect_and_no_pending_selection','current_region_status_template_coverage','current_source_and_physical_card_binding'],
            algorithm_ms=(time.perf_counter()-start)*1000)
        if sha(current_path)!=before_sha:raise ValueError('source_changed')
        if previous_path is not None and sha(previous_path)!=previous_sha:raise ValueError('previous_source_changed')
        return r
