"""Bounded FSR visual gaps: status geometry, appearance tracks, NP hit cues.

Uses pixels and explicitly sourced same-battle reference crops. Never reads 04
verdicts as predictions, derives recipients from HP, or grants runtime trust.
"""
from copy import deepcopy
from fractions import Fraction
from pathlib import Path
from time import perf_counter
import math

from vision03_status import sha,read,checked_ref,rect

VERSION='vision03-event-gaps-1'


def canonical(image):
    from PIL import Image
    import numpy as np
    if image.width*9!=image.height*16:raise ValueError('explicit_16_9_profile_required')
    return np.array(image.convert('RGB').resize((1280,720),Image.Resampling.LANCZOS))


class PixelReferences:
    """Named glyphs and local sprite features; reference names are calibration.

    Actual frame matching receives no annotation/plan/expected character. A
    donor match is reported as calibration smoke, never held-out accuracy.
    """
    def __init__(self,manifest_path):
        import cv2
        import numpy as np
        from PIL import Image
        self.manifest=read(manifest_path);self.manifest_sha256=sha(manifest_path)
        self.rows=[];self.colors={};self.orb=cv2.ORB_create(nfeatures=800,edgeThreshold=8,fastThreshold=10)
        for r in self.manifest['templates']:
            rgb=np.array(Image.open(checked_ref(r['file'])).convert('RGB'));gray=cv2.cvtColor(rgb,cv2.COLOR_RGB2GRAY)
            kp,desc=self.orb.detectAndCompute(gray,None)
            self.colors[r['template_id']]=rgb
            self.rows.append((r,gray,kp,desc))

    def glyphs(self,rgb,kind,search_roi,minimum=.86):
        import cv2
        import numpy as np
        started=perf_counter();search=cv2.cvtColor(rect(rgb,search_roi),cv2.COLOR_RGB2GRAY);found=[];scores=[]
        for r,t,_,_ in self.rows:
            if r['kind']!=kind:continue
            best=None;local=[]
            for scale in (.9,1.,1.1):
                z=cv2.resize(t,None,fx=scale,fy=scale,interpolation=cv2.INTER_AREA);h,w=z.shape
                if h>search.shape[0] or w>search.shape[1] or np.std(z)<5:continue
                corr=cv2.matchTemplate(search,z,cv2.TM_CCOEFF_NORMED);corr[~np.isfinite(corr)]=-1
                _,v,_,pt=cv2.minMaxLoc(corr)
                if best is None or v>best['raw_score']:
                    best=dict(label=r['label'],template_id=r['template_id'],raw_score=float(v),
                        canonical_roi=[search_roi[0]+pt[0],search_roi[1]+pt[1],w,h],donor=r['source'],reference_kind=kind)
                if kind in ('enemy_name','ally_name'):
                    work=corr.copy()
                    for _ in range(6):
                        _,score,_,point=cv2.minMaxLoc(work)
                        if score<minimum:break
                        local.append(dict(label=r['label'],template_id=r['template_id'],raw_score=float(score),
                            canonical_roi=[search_roi[0]+point[0],search_roi[1]+point[1],w,h],donor=r['source'],reference_kind=kind))
                        xx,yy=point;work[max(0,yy-h):yy+h+1,max(0,xx-int(w*.7)):xx+int(w*.7)+1]=-1
            if best:
                scores.append(best)
                if kind in ('enemy_name','ally_name'):
                    kept=[]
                    for item in sorted(local,key=lambda x:-x['raw_score']):
                        box=item['canonical_roi']
                        if not any(abs(box[0]-q['canonical_roi'][0])<max(box[2],q['canonical_roi'][2])*.7 and abs(box[1]-q['canonical_roi'][1])<max(box[3],q['canonical_roi'][3]) for q in kept):kept.append(item)
                    found.extend(kept)
                elif best['raw_score']>=minimum:found.append(best)
        return dict(matches=found,competition=scores,threshold=minimum,confidence=None,
            algorithm_ms=(perf_counter()-started)*1000,manifest_sha256=self.manifest_sha256)

    def sprite_parts(self,rgb,kind,search_roi):
        import cv2
        import numpy as np
        started=perf_counter();patch=rect(rgb,search_roi);gray=cv2.cvtColor(patch,cv2.COLOR_RGB2GRAY)
        target_kp,target_desc=self.orb.detectAndCompute(gray,None);found=[];diagnostics=[]
        for r,t,kp,desc in self.rows:
            if r['kind']!=kind:continue
            item=dict(label=r['label'],template_id=r['template_id'],ratio_matches=0,inliers=0,canonical_roi=None,
                raw_inlier_fraction=None,reason='insufficient_local_features',donor=r['source'])
            if desc is not None and target_desc is not None and len(kp)>=8 and len(target_kp)>=8:
                pairs=cv2.BFMatcher(cv2.NORM_HAMMING).knnMatch(desc,target_desc,k=2)
                good=[a for pair in pairs if len(pair)==2 for a,b in [pair] if a.distance<.72*b.distance]
                item['ratio_matches']=len(good)
                if len(good)>=8:
                    src=np.float32([kp[m.queryIdx].pt for m in good]);dst=np.float32([target_kp[m.trainIdx].pt for m in good])
                    matrix,mask=cv2.estimateAffinePartial2D(src,dst,method=cv2.RANSAC,ransacReprojThreshold=3,maxIters=1000)
                    if matrix is not None and mask is not None:
                        n=int(mask.sum());scale=float(math.hypot(matrix[0,0],matrix[1,0]));rotation=math.degrees(math.atan2(matrix[1,0],matrix[0,0]))
                        corners=np.array([[0,0,1],[t.shape[1],t.shape[0],1]],dtype=float)@matrix.T
                        x,y=corners.min(axis=0);z,w=corners.max(axis=0)
                        item.update(inliers=n,raw_inlier_fraction=n/len(good),scale=scale,rotation=rotation,
                            canonical_roi=[float(x+search_roi[0]),float(y+search_roi[1]),float(z-x),float(w-y)])
                        good_geometry=(.65<=scale<=1.55 and abs(rotation)<=20 and x>=-5 and y>=-5 and z<=patch.shape[1]+5 and w<=patch.shape[0]+5)
                        if n>=8 and n/len(good)>=.5 and good_geometry:item['reason']='local_sprite_features_candidate';found.append(item)
                        else:item['reason']='feature_geometry_or_consensus_rejected'
            diagnostics.append(item)
        labels={x['label'] for x in found}
        return dict(matches=found if len(labels)<=1 else [],conflict=len(labels)>1,diagnostics=diagnostics,
            confidence=None,algorithm_ms=(perf_counter()-started)*1000,manifest_sha256=self.manifest_sha256)

    def costume_patches(self,rgb,search_roi):
        """Small clean costume patches supplement sparse ORB. No damage glyphs.

        Per-label competition, grayscale structure AND RGB agreement required.
        Exact donor matches are explicitly smoke, never evaluation accuracy.
        """
        import cv2
        import numpy as np
        started=perf_counter();region=rect(rgb,search_roi);gray=cv2.cvtColor(region,cv2.COLOR_RGB2GRAY);best={}
        for r,t,_,_ in self.rows:
            if r['kind']!='victim_part':continue
            source=self.colors[r['template_id']]
            for scale in (.8,.9,1.,1.1,1.2):
                color=cv2.resize(source,None,fx=scale,fy=scale,interpolation=cv2.INTER_AREA);z=cv2.cvtColor(color,cv2.COLOR_RGB2GRAY)
                h,w=z.shape
                if h>gray.shape[0] or w>gray.shape[1] or np.std(z)<8:continue
                _,v,_,pt=cv2.minMaxLoc(cv2.matchTemplate(gray,z,cv2.TM_CCOEFF_NORMED))
                target=region[pt[1]:pt[1]+h,pt[0]:pt[0]+w].astype(float).reshape(-1);a=color.astype(float).reshape(-1)
                cosine=float(np.dot(a,target)/max(1,np.linalg.norm(a)*np.linalg.norm(target)))
                row=dict(label=r['label'],template_id=r['template_id'],structure_score=float(v),color_score=cosine,
                    canonical_roi=[pt[0]+search_roi[0],pt[1]+search_roi[1],w,h],donor=r['source'])
                if r['label'] not in best or v>best[r['label']]['structure_score']:best[r['label']]=row
        ranked=sorted(best.values(),key=lambda x:-x['structure_score'])
        accepted=[]
        if ranked and ranked[0]['structure_score']>=.90 and ranked[0]['color_score']>=.94 and (len(ranked)==1 or ranked[0]['structure_score']-ranked[1]['structure_score']>=.05):accepted=[ranked[0]]
        return dict(matches=accepted,competition=ranked,confidence=None,algorithm_ms=(perf_counter()-started)*1000,
            reason='clean_costume_local_candidate' if accepted else 'costume_occluded_or_reference_insufficient')


def detect_panel_candidates(rgb,refs):
    """Actual name glyph matches and bar-pixel rectangles, not configured rows."""
    import cv2
    import numpy as np
    enemies=refs.glyphs(rgb,'enemy_name',[0,8,980,42],minimum=.84)
    allies=refs.glyphs(rgb,'ally_name',[0,686,1000,32],minimum=.84)
    top=rgb[25:62,:970];hsv=cv2.cvtColor(top,cv2.COLOR_RGB2HSV)
    mask=((hsv[:,:,1]>130)&(hsv[:,:,2]>75)&((hsv[:,:,0]<12)|(hsv[:,:,0]>130))).astype('uint8')
    mask=cv2.morphologyEx(mask,cv2.MORPH_CLOSE,np.ones((3,9),np.uint8))
    contours,_=cv2.findContours(mask,cv2.RETR_EXTERNAL,cv2.CHAIN_APPROX_SIMPLE)
    bars=[]
    for c in contours:
        x,y,w,h=cv2.boundingRect(c)
        if 60<=w<=210 and 4<=h<=30:bars.append([x,y+25,w,h])
    return dict(enemy_names=enemies,ally_names=allies,bar_components=sorted(bars),
        enemy_name_count_candidate=len(enemies['matches']),actual_enemy_count=None,roster_complete=False,
        runtime_entities=None,selectability=None,focus=None,identity_generation=None,
        identity_conflicts=[label for label in {x['label'] for x in enemies['matches']} if sum(x['label']==label for x in enemies['matches'])>1])


def saber_status_search(rgb,enemy_names,matcher):
    """Search both visible status rows, bounded by matched native name panel.

    A grid at rendered capacity may hide icons. No stable image or empty local
    cell is accepted as a complete status list or as enemy-skill settlement.
    """
    import cv2
    import numpy as np
    matches=[r for r in enemy_names['matches'] if r['label']=='fsr-saber']
    if len(matches)!=1:return dict(presence=None,reason='saber_name_unlocated_or_ambiguous',search_complete=False,settled=None)
    x=matches[0]['canonical_roi'][0];left=round(x-80);roi=[left,98,242,53]
    if left<0 or left+242>rgb.shape[1]:return dict(presence=None,reason='status_region_clipped',search_complete=False,settled=None)
    region=rect(rgb,roi);edges=cv2.Canny(cv2.cvtColor(region,cv2.COLOR_RGB2GRAY),80,180)
    contours,_=cv2.findContours(edges,cv2.RETR_LIST,cv2.CHAIN_APPROX_SIMPLE)
    cells=[]
    for c in contours:
        xx,yy,w,h=cv2.boundingRect(c)
        if 16<=w<=27 and 16<=h<=27 and abs(w-h)<=5:
            if not any(abs(xx-a[0])<6 and abs(yy-a[1])<6 for a in cells):cells.append([xx,yy,w,h])
    touched=any(xx+w>=roi[2]-5 or yy+h>=roi[3]-2 for xx,yy,w,h in cells)
    first_row=sum(yy<27 for xx,yy,w,h in cells);second_row=sum(yy>=27 for xx,yy,w,h in cells)
    # The original icon matcher uses sizes in ORIGINAL pixels; canonical 720p
    # references use 18..32px icons and a distinct recorded calibration.
    m=matcher.predict(rgb,roi)
    return dict(presence=m['presence'],match=m,canonical_status_roi=roi,visible_square_candidates=cells,
        row_counts=[first_row,second_row],region_boundary_contact=touched,
        overflow_or_hidden_status='unknown',settled=None,search_complete=False,
        occlusion='unknown',reliable_absence=None,reason='visible_hive_candidate' if m['presence']=='present' else
            'rendered_rows_searched_but_settlement_overflow_visibility_not_proved')


def image_transition(before,after,before_frame,after_frame,roi):
    import numpy as np
    if before.shape!=after.shape:return dict(candidate=None,reason='layout_changed')
    if before_frame['source_sha256']!=after_frame['source_sha256'] or after_frame['frame_index']<=before_frame['frame_index']:
        return dict(candidate=None,reason='source_or_frame_order_changed')
    a=rect(before,roi).astype(float);b=rect(after,roi).astype(float)
    mae=float(np.mean(np.abs(a-b))/255);gap=after_frame['frame_index']-before_frame['frame_index']
    return dict(mean_absolute_pixel_change=mae,source_frame_gap=gap,stable_appearance_candidate=mae<.025,
        settled=None,event_end=None,reason='appearance_stability_not_skill_completion',canonical_roi=roi)


def skill_effect_cues(rgb):
    import cv2
    import numpy as np
    # Burned-in Chinese author caption occupies y260..430 in this video.
    # Exclude the entire band even before it appears; never learn/read it.
    hsv=cv2.cvtColor(rect(rgb,[470,185,325,75]),cv2.COLOR_RGB2HSV)
    h,s,v=[hsv[:,:,i] for i in range(3)]
    orange=(h>=3)&(h<=35)&(s>130)&(v>160)
    ratio=float(np.mean(orange))
    return dict(effect_region=[470,185,325,75],excluded_author_caption_roi=[0,260,1280,170],
        orange_effect_pixel_ratio=ratio,effect_popup_candidate=ratio>.012,
        exact_skill_ref=None,skill_finished=None,reason='partial_native_effect_region_caption_excluded_not_skill_completion')


def hit_scene_cues(rgb):
    import cv2
    import numpy as np
    hsv=cv2.cvtColor(rgb,cv2.COLOR_RGB2HSV);h,s,v=[hsv[:,:,i] for i in range(3)]
    red=((h<10)|(h>170))&(s>150)&(v>80)
    warm=(h>=10)&(h<=43)&(s>130)&(v>160)
    red_top=float(np.mean(red[:180]));warm_left=float(np.mean(warm[180:680,:500]))
    return dict(red_cutin_candidate=red_top>.23,red_top_ratio=red_top,gold_hit_effect_left_ratio=warm_left,
        hit_effect_candidate=warm_left>.035,received_event_verified=False)


class NPVisualTrack:
    """One source-ordered visual NP interval; no caller's expected victim input.

    A sparse observation gap is recorded and never upgrades the victim set to
    complete. HUD return is an end INTERVAL hint, not an exact event timestamp.
    """
    def __init__(self):self.active=None;self.last=None;self.actor_last=None

    def feed(self,frame,title,actor_part,victim_parts,cues,panels):
        result=dict(event_candidate_id=None,actor_candidate=None,affected_member_candidates=[],
            aim_entities=None,recipient_coverage='unknown',event_complete=None,local_BX_failure_candidate=None,
            runtime_accepted=False,reason='no_visual_NP_event')
        if self.last and (frame['source_sha256']!=self.last['source_sha256'] or frame['frame_index']<=self.last['frame_index']):self.active=None;self.actor_last=None
        self.last=deepcopy(frame)
        labels={r['label'] for r in title['matches']}
        if len(labels)==1:
            actor=next(iter(labels))
            if not self.active or self.active['actor']!=actor or float(Fraction(frame['pts_seconds'])-Fraction(self.active['title']['pts_seconds']))>2:
                self.active=dict(actor=actor,title=deepcopy(frame),last_hit=None)
                self.actor_last=None
            result['reason']='native_NP_title_visual_candidate'
        elif len(labels)>1:self.active=None;result['reason']='conflicting_NP_titles';return result
        if not self.active:return result
        age=float(Fraction(frame['pts_seconds'])-Fraction(self.active['title']['pts_seconds']))
        if age<0 or age>16:self.active=None;result['reason']='visual_NP_interval_expired';return result
        result.update(event_candidate_id='video-NP:'+self.active['title']['frame_id'],actor_candidate=self.active['actor'],
            title_frame=self.active['title'],unobserved_source_frames=True)
        actor_ok=any(x['label']=='fsr-iori' for x in actor_part['matches'])
        if actor_ok:self.actor_last=deepcopy(frame)
        elif self.actor_last and 0<frame['frame_index']-self.actor_last['frame_index']<=2 and 0<=float(Fraction(frame['pts_seconds'])-Fraction(self.actor_last['pts_seconds']))<=.08:
            actor_ok=True;result['adjacent_actor_evidence_frame']=deepcopy(self.actor_last)
        if self.active['actor']=='fsr-iori' and cues['red_cutin_candidate'] and actor_ok and victim_parts['matches']:
            members=sorted({x['label'] for x in victim_parts['matches']})
            result.update(affected_member_candidates=members,reason='NP_title_actor_sprite_and_hit_cutin_local_appearance_candidate')
            if cues['hit_effect_candidate'] and 'fsr-bx' in members:result['local_BX_failure_candidate']=True
            self.active['last_hit']=deepcopy(frame)
        if self.active['last_hit'] and panels['enemy_name_count_candidate']>=2 and not cues['red_cutin_candidate']:
            result['end_interval_candidate']=[self.active['last_hit']['frame_index'],frame['frame_index']]
            result['reason']='HUD_return_after_hit_not_exact_complete_event'
        return result


def identity_delta(previous,current):
    """Pixel name matches disappearing/moving are NOT deaths or reserve entry."""
    for group in (previous,current):
        labels=[r['label'] for r in group.get('matches',[])]
        if len(labels)!=len(set(labels)):
            return dict(missing_name_candidates=None,new_name_candidates=None,moved_names=None,
                enemy_defeated=None,member_retired=None,guts=None,swap=None,reserve_entry=None,
                reason='duplicate_name_appearance_cannot_bind_entities')
    before={r['label']:r['canonical_roi'] for r in previous.get('matches',[])}
    after={r['label']:r['canonical_roi'] for r in current.get('matches',[])}
    return dict(missing_name_candidates=sorted(set(before)-set(after)),new_name_candidates=sorted(set(after)-set(before)),
        moved_names=[n for n in set(before)&set(after) if abs(before[n][0]-after[n][0])>25],
        enemy_defeated=None,member_retired=None,guts=None,swap=None,reserve_entry=None,
        reason='nameplate_pixels_only_lifecycle_and_runtime_binding_unknown')


def original_roi(canonical_roi,width,height):
    if width*9!=height*16:raise ValueError('explicit_16_9_profile_required')
    x,y,w,h=canonical_roi
    if not 0<=x<x+w<=1280 or not 0<=y<y+h<=720:raise ValueError('canonical_ROI_outside_frame')
    scale=width/1280
    return [round(x*scale),round(y*scale),round(w*scale),round(h*scale)]


def attach_event_gaps(packet,prediction):
    """Same CandidateFrame diagnostics only; reject cross-frame attachment."""
    f=prediction['frame'];p=packet['frame']
    if p['frame_id']!=f['frame_id'] or p['sha256']!=f['image']['sha256'] or [p['width'],p['height']]!=[f['width'],f['height']]:
        raise ValueError('candidate_frame_or_geometry_mismatch')
    out=deepcopy(packet)
    out['diagnostics']['event_gaps']=deepcopy({k:v for k,v in prediction.items() if k!='frame'})
    out['models']['event_gaps']=dict(version=VERSION,sha256=sha(__file__))
    return out


def v3_gap_candidates(hive_plan,combat_plan,packet,row):
    """Formal candidate shape alongside raw appearance; no fake receipt proof."""
    from vision03_status import appearance_v3_evidence,action_v3_evidence
    out=[];f=row['frame'];status=row.get('status_search')
    if status and status.get('match'):
        match=deepcopy(status['match'])
        match['search_roi_xywh']=original_roi(status['canonical_status_roi'],f['width'],f['height'])
        out.append(appearance_v3_evidence(hive_plan,hive_plan['status_rules']['rules'][0],packet,match,f))
    event=row['np_visual_track']
    if event.get('actor_candidate') or event.get('affected_member_candidates'):
        rule=next(r for r in combat_plan['status_rules']['rules'] if r['condition']['op']=='enemy_np_victim_excluded')
        # Body/sprite matches are weaker than verified direct_received_event.
        # Preserve them in diagnostics; do NOT assert recipients in formal v3.
        result=action_v3_evidence(combat_plan,rule,[f],dict(recipients=None))
        result['evidence']['visual_event_candidates']=deepcopy(event)
        out.append(result)
    return out
