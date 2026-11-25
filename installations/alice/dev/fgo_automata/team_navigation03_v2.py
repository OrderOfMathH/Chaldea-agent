"""Original team reader plus stable SUPPORT ink and selected-row pixel linkage.

Offline candidates only. The original 01 review owns clocks, STOP and acceptance.
No capture, input, Store access, plan-filled identity or prior-field promotion.
"""
from copy import deepcopy
from functools import lru_cache
import json
from pathlib import Path
import time
import cv2
import numpy as np
import team_navigation03_v1 as base
from team_navigation03_v1 import sha, bind_observed_party
from support_vision import read_image, crop
from support_navigation03_v3 import SupportNavigation03

APP=Path(__file__).resolve().parent
ASSETS=APP/'recognition/team_navigation03_v2'
VERSION='team-navigation03-2'
BASE_PIN='568470a499609e691ad6729f95fbca3aa3f388a2a89ad4db021c7a7efadeea15'
SUPPORT_PIN='860954baba831b383be2530180a063d35dff722116308a88a8b16876eb9ff595'
SUPPORT_ASSETS_PIN='016919e1fd7eb00cc6debc27f6dc35450f0129da1bd0492dc443bed8d554c5bc'

def support_red(image):
    b,g,r=cv2.split(image.astype('float32'))
    return np.maximum(r-np.maximum(g,b),0)


class TeamNavigation03(base.TeamNavigation03):
    def __init__(self):
        if sha(base.__file__)!=BASE_PIN:raise ValueError('frozen_team_reader_changed')
        super().__init__()
        from basic_faces03 import references
        self.refs.extend(references(self.sift))
        self.base_assets_sha256=self.assets_sha256
        self.delta=json.loads((ASSETS/'manifest.json').read_text(encoding='utf8'))
        if self.base_assets_sha256!=self.delta['base_manifest_sha256']:
            raise ValueError('frozen_team_assets_changed')
        self.assets_sha256=sha(ASSETS/'manifest.json')
        entry=self.delta['native_support_reference'];path=ASSETS/entry['file']
        if sha(path)!=entry['sha256']:raise ValueError('native_support_ink_asset_changed')
        self.ink=read_image(path)
        self.red_ink=support_red(self.ink)

    def template(self,im,key,box,minimum=.985):
        old=super().template(im,key,box,minimum)
        if key!='support_mark' or old['value']:return old
        region=crop(im,box);entry=self.delta['native_support_reference']
        scores=cv2.matchTemplate(support_red(region),self.red_ink,cv2.TM_CCOEFF_NORMED)
        scores[~np.isfinite(scores)]=-1
        _,score,_,(x,y)=cv2.minMaxLoc(scores);h,w=self.ink.shape[:2]
        delta=np.abs(crop(region,[x,y,w,h]).astype('float32')-self.ink.astype('float32'))
        error=float(delta.mean())
        present=score>=entry['minimum_feature_ncc'] and error<=entry['maximum_color_error']
        return dict(score=score,box=[box[0]+x,box[1]+y,w,h],color_error=error,
            value=True if present else None,method='complete_plus_SUPPORT_native_red_opponent',
            minimum_feature_ncc=entry['minimum_feature_ncc'],
            reference_sha256=entry['sha256'],old_full_rectangle=old)

    def analyze(self,path):
        report=super().analyze(path)
        from basic_faces03 import ASSETS as face_assets,VERSION as face_version
        report.update(version=VERSION,base_assets_sha256=self.base_assets_sha256,
                      additional_face_version=face_version,additional_face_assets_sha256=sha(face_assets/'manifest.json'),
                      current_clock=None,execution_eligible=False)
        return report


def portrait_link(before_path,after_path,row,slots):
    """Compare the actual selected portrait to all current slots, no new bank."""
    start=time.perf_counter()
    before=read_image(before_path);after=read_image(after_path)
    result=dict(status='unknown',reason='portrait_geometry_or_competition_unknown',
                accepted=False,independent_test_battles=0,scores=[])
    if before.shape[:2]!=(1440,2560) or after.shape[:2]!=(1440,2560):
        return dict(result,reason='portrait_link_layout_unsupported')
    # Only face interior: no class/level, stars, CE or row-name text.
    x,y,w,h=row['box'];roi=[x+36,y+38,140,85]
    source_box=[round(v*2) for v in roi];source=crop(before,source_box)
    if source is None or w!=1185 or h!=184:return result
    sift=cv2.SIFT_create();matcher=cv2.BFMatcher()
    kp,des=sift.detectAndCompute(cv2.cvtColor(source,cv2.COLOR_BGR2GRAY),None)
    if des is None:return dict(result,reason='selected_face_features_missing')
    for slot in slots:
        target_box=[round(v*2) for v in slot['roi']];target=crop(after,target_box)
        tk,td=sift.detectAndCompute(cv2.cvtColor(target,cv2.COLOR_BGR2GRAY),None)
        good=[]
        if td is not None and len(td)>1:
            for pair in matcher.knnMatch(des,td,k=2):
                if len(pair)==2 and pair[0].distance<.7*pair[1].distance:good.append(pair[0])
        # SIFT orientation duplicates do not count as independent physical points.
        unique={}
        for match in sorted(good,key=lambda m:m.distance):
            a=tuple(round(v,1) for v in kp[match.queryIdx].pt)
            b=tuple(round(v,1) for v in tk[match.trainIdx].pt)
            if a not in unique and b not in [p[0] for p in unique.values()]:unique[a]=(b,match)
        good=[v[1] for v in unique.values()]
        item=dict(slot=slot['slot'],source_roi_xywh=source_box,target_roi_xywh=target_box,
                  matches=len(good),inliers=0,geometry=False)
        if len(good)>=4:
            a=np.float32([kp[m.queryIdx].pt for m in good]);b=np.float32([tk[m.trainIdx].pt for m in good])
            matrix,mask=cv2.estimateAffinePartial2D(a,b,method=cv2.RANSAC,ransacReprojThreshold=3)
            if matrix is not None and mask is not None:
                valid=mask.ravel().astype(bool);n=int(valid.sum())
                scale=float(np.hypot(matrix[0,0],matrix[1,0]));angle=float(np.degrees(np.arctan2(matrix[1,0],matrix[0,0])))
                extent=np.ptp(a[valid],axis=0) if n else np.zeros(2)
                error=float(np.linalg.norm(a[valid]@matrix[:,:2].T+matrix[:,2]-b[valid],axis=1).mean()) if n else None
                item.update(inliers=n,matrix=matrix.tolist(),scale=scale,rotation_deg=angle,
                            source_span_xy=extent.tolist(),reprojection_error=error,
                            geometry=bool(n>=12 and 1.2<=scale<=1.6 and abs(angle)<=3 and
                                extent[0]>=source.shape[1]*.35 and extent[1]>=source.shape[0]*.35 and error<=3))
        result['scores'].append(item)
    ranked=sorted(result['scores'],key=lambda r:r['inliers'],reverse=True)
    if len(ranked)>1 and ranked[0]['geometry'] and ranked[0]['inliers']-ranked[1]['inliers']>=8:
        result.update(status='candidate',reason='selected_original_face_to_unique_current_slot',
                      slot=ranked[0]['slot'],proof=ranked[0])
    result.update(before_sha256=sha(before_path),after_sha256=sha(after_path),
                  algorithm_ms=(time.perf_counter()-start)*1000)
    return result


@lru_cache(maxsize=2)
def _source_report(path,png_sha,generation,plan_json,policy_json):
    # A cached result is always keyed by actual immutable bytes and generation.
    # This is a historical reference, never a current-frame/time cache.
    if sha(path)!=png_sha:raise ValueError('selection_source_changed')
    policy=json.loads(policy_json)
    if policy['conditions'].get('servant_id',{}).get('value')==405900:
        from support_fields03_v4 import SupportFields03
        reader=SupportFields03()
    else:reader=SupportNavigation03()
    return reader.analyze(path,json.loads(plan_json),list_generation=generation,support_snapshot=policy)


def prepare_selection_reference(entry):
    """01 may preload the immutable selected list BEFORE its next capture.

    This does not review/accept the Team poststate, write Store or renew clocks.
    selection_continuity repeats all ticket, SHA and frame checks afterwards.
    """
    pending=entry.state.get('pending') or {}
    if pending.get('kind')!='select_support' or pending.get('dispatch_state')!='awaiting_effect':
        raise ValueError('original_returned_selection_required')
    fid=pending['frame_id'];generation=pending.get('target',{}).get('list_generation')
    if Path(fid).name!=fid or not isinstance(generation,str) or not generation.startswith('entry:'):
        raise ValueError('original_entry_frame_and_generation_required')
    if sha(APP/'support_navigation03_v3.py')!=SUPPORT_PIN:raise ValueError('frozen_support_reader_changed')
    if sha(APP/'recognition/support_navigation03/releases/v3/manifest.json')!=SUPPORT_ASSETS_PIN:
        raise ValueError('frozen_support_assets_changed')
    path=entry.directory.parent/'owner01'/(fid+'.png')
    return deepcopy(_source_report(str(path.resolve()),sha(path),generation,
        json.dumps(entry.state['plan'],sort_keys=True,ensure_ascii=False),
        json.dumps(entry.state['contract']['support_snapshot'],sort_keys=True,ensure_ascii=False)))


def bound_selection_row(entry,source,row):
    """Read the ORIGINAL verified projection, not another identity store.

    A frame-local binder ID differs from the pixel occurrence ID. Its durable
    publication must predate the original dispatch and match that exact row.
    Read-only SQLite; never registers/updates a candidate or renews a frame.
    """
    import sqlite3
    pending=entry.state['pending'];chosen=entry.state['last_support'];hits=[]
    path=entry.directory.parent/'bridge.sqlite3'
    with sqlite3.connect(path.resolve().as_uri()+'?mode=ro',uri=True) as db:
        db.execute('PRAGMA query_only=ON')
        for (raw,) in db.execute('SELECT body FROM events'):
            e=json.loads(raw)
            if e.get('event')!='native_verified_projection':continue
            f=e['frame'];listing=f.get('support_list')
            if f.get('frame_id')!=source['frame_id'] or not listing:continue
            if (any(f.get('owned_frame',{}).get(k)!=source.get(k) for k in
                    ('frame_id','sha256','capture_started','binding','resolution','original_path')) or
                listing['list_generation']!=pending['target']['list_generation'] or
                f.get('clock',{}).get('published_ms',float('inf'))>pending['dispatch_ms']):
                raise ValueError('selected_bound_source_changed')
            for bound in listing['rows']:
                if bound['row_id']==row['row_id']:hits.append(bound)
    if len(hits)!=1 or hits[0]['candidate_id']!=chosen['candidate_id'] or hits[0]['values']!=chosen['values']:
        raise ValueError('selected_original_bound_row_required')
    if any(row['values'].get(k)!=v for k,v in hits[0]['values'].items()) or hits[0]['selectable'] is not True:
        raise ValueError('selected_bound_pixels_changed')
    return hits[0]


def selection_continuity(report,entry):
    """Drop-in for 01 pixel_report's original selection_continuity import.

    A current unique SUPPORT role AND Atlas identity AND the exact dispatched
    row's recomputed name/class/portrait must agree. No NP/CE/skills are copied.
    """
    start=time.perf_counter()
    unknown=dict(status='unknown',selected_support=None,accepted=False,current_clock=None,
                 reason='selection_pixel_link_not_proven')
    try:
        if report.get('version')!=VERSION or report.get('scene')!='team_confirmation':
            raise ValueError('current_v2_team_required')
        first=base.selection_continuity(report,entry)
        if first.get('selected_support') is None:return dict(unknown,reason=first['reason'])
        pending=entry.state['pending'];chosen=entry.state['last_support']
        generation=pending.get('target',{}).get('list_generation')
        if not isinstance(generation,str) or not generation.startswith('entry:'):
            raise ValueError('original_entry_generation_required')
        fid=pending['frame_id']
        if Path(fid).name!=fid:raise ValueError('original_frame_id_invalid')
        original=entry.directory.parent/'owner01'/(fid+'.json')
        source=json.loads(original.read_text(encoding='utf8'))
        before=original.with_suffix('.png');after=Path(report['source_path'])
        post=json.loads(after.with_suffix('.json').read_text(encoding='utf8'))
        if (source['frame_id']!=fid or source['sha256']!=sha(before) or
            Path(source['original_path']).resolve()!=before.resolve() or
            report['frame_sha256']!=sha(after) or post['sha256']!=report['frame_sha256'] or
            Path(post['original_path']).resolve()!=after.resolve()):
            raise ValueError('original_frame_bytes_or_path_changed')
        if source['capture_started']['now_ms']!=pending['captured_ms']:
            raise ValueError('selection_timestamp_changed')
        if not source['capture_started']['now_ms']<=pending['dispatch_ms']<post['capture_started']['now_ms']:
            raise ValueError('selection_poststate_order_changed')
        for key in ('host_id','boot_id','domain_id','source','unit'):
            if source['capture_started'][key]!=post['capture_started'][key]:raise ValueError('selection_clock_lineage_changed')
        for key in ('instance','serial','instance_identity','android_boot_id','package','app_pids',
                    'foreground_package','logical_display_id','physical_display_id'):
            if source['binding'][key]!=post['binding'][key]:raise ValueError('selection_device_lineage_changed')
        if pending['context']!=entry.state['context']:raise ValueError('entry_context_changed')
        events_path=entry.directory/'events.jsonl';events_bytes=events_path.read_bytes()
        events=[json.loads(line) for line in events_bytes.splitlines() if line]
        intents=[(i,e) for i,e in enumerate(events) if e.get('event')=='dispatch_intent' and e.get('action',{}).get('action_id')==pending['action_id']]
        returns=[(i,e) for i,e in enumerate(events) if e.get('event')=='dispatch_returned_effect_unverified' and e.get('action_id')==pending['action_id']]
        if len(intents)!=1 or len(returns)!=1 or intents[0][0]>=returns[0][0]:raise ValueError('original_single_receipt_required')
        intent=intents[0][1]['action']
        for key in ('action_id','kind','frame_id','captured_ms','context','target','dispatch_ms','policy_sha256'):
            if intent.get(key)!=pending.get(key):raise ValueError('original_intent_changed')
        if any(e.get('event') in ('dispatch_intent','action_requested') for e in events[returns[0][0]+1:]):
            raise ValueError('intervening_entry_action')
        if sha(APP/'support_navigation03_v3.py')!=SUPPORT_PIN:raise ValueError('frozen_support_reader_changed')
        before_report=prepare_selection_reference(entry)
        rows=[r for r in before_report['support_rows'] if r['row_id']==pending['target']['row_id']]
        if before_report['scene']!='support_list' or len(rows)!=1:raise ValueError('selected_original_row_missing')
        row=rows[0]
        wanted=chosen['values'].get('servant_id');wanted_class=chosen['values'].get('class_name')
        if (type(wanted)is not int or not wanted_class or row['row_id']!=chosen['row_id'] or
            row['values'].get('servant_id')!=wanted or row['values'].get('class_name')!=wanted_class):
            raise ValueError('selected_original_row_identity_or_generation_changed')
        if row.get('selectable') is not True:
            raise ValueError('selected_original_row_selectability_unproven')
        policy_at_selection=None
        if entry.state['plan']['plan_id']=='bbc-basic-np-np-q-20261105':
            original_bound=bound_selection_row(entry,source,row)
            policy_at_selection=dict(row=dict(deepcopy(original_bound),id_namespaces=deepcopy(row['id_namespaces'])),source_frame_id=fid,
                source_png_sha256=source['sha256'],select_action_id=pending['action_id'],
                observed_now=deepcopy(first['selected_support']['values']),
                semantics='selected_row_requirements_not_current_Team_NP_CE_skill_pixels')
        else:
            if row['candidate_id']!=chosen['candidate_id']:
                raise ValueError('selected_original_candidate_changed')
            if sum(r['values'].get('servant_id')==wanted for r in before_report['support_rows'])!=1:
                raise ValueError('same_identity_rows_ambiguous')
        link=portrait_link(before,after,row,report['slots'])
        if link['status']!='candidate' or link['slot']!=first['team_slot']:
            return dict(unknown,reason='selected_portrait_link_unknown',portrait_link=link)
        if events_path.read_bytes()!=events_bytes or sha(after)!=report['frame_sha256'] or sha(before)!=source['sha256']:
            raise ValueError('selection_sources_changed_during_read')
        return dict(first,reason='unique_SUPPORT_Atlas_identity_original_selected_row_and_portrait',
            version=VERSION,source_frame_id=fid,source_frame_sha256=source['sha256'],
            dispatched_list_generation=generation,portrait_link=link,
            selected_row_identity_evidence={k:deepcopy(row['diagnostics'][k]) for k in ('servant_id','class_name')},
            same_friend_name_proven=None,prior_fields_copied=[],policy_at_selection=policy_at_selection,current_clock=None,
            algorithm_ms=(time.perf_counter()-start)*1000)
    except (ValueError,KeyError,TypeError,OSError) as error:
        return dict(unknown,reason=str(error))


def pixel_report(reader,frame,entry):
    """Exact 01 review_selection field shape, with the additional pixel link.

    01 must pin this version explicitly; merely changing its reader JSON while
    retaining the old v1 selection_continuity import does not use this link.
    The current-frame freshness/source guard remains outside, in original 01.
    """
    if type(reader) is not TeamNavigation03:raise ValueError('fixed_v2_team_reader_required')
    report=reader.analyze(frame['original_path'])
    if report['frame_sha256']!=frame['sha256']:raise ValueError('current_frame_sha_changed')
    continuity=selection_continuity(report,entry)
    supports=[r for r in report['slots'] if r.get('support') is True]
    row=supports[0] if len(supports)==1 else {}
    selected=continuity.get('selected_support') or {}
    return dict(source_png_sha256=report['frame_sha256'],scene=report['scene'],
        selected_support=dict(servant_id=row.get('atlas_id'),is_support=row.get('support'),slot=row.get('slot')),
        selection_link=dict(candidate_id=selected.get('candidate_id'),action_id=continuity.get('action_id'),
                            result='match' if selected else 'unknown',same_friend_name_proven=None),
        evidence=dict(
            scene=dict(current_png_sha256=report['frame_sha256'],roi=report['page'].get('box'),method='page_and_start_pixels'),
            selected_support=dict(current_png_sha256=report['frame_sha256'],roi=row.get('roi'),
                method=row.get('method'),support_badge=row.get('support_evidence')),
            selection_link=dict(current_png_sha256=report['frame_sha256'],roi=row.get('roi') if selected else None,
                method='original_selected_row_name_class_portrait_and_current_unique_SUPPORT',
                events_sha256=continuity.get('events_sha256'),portrait_link=continuity.get('portrait_link'))),
        team_report=report,selection_continuity=continuity,accepted=False,current_clock=None)
