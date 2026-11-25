"""Offline status/action candidates attached to the original CandidateFrame.

No device, training, downloads, clock creation or recovery. Scores are raw
template correlations, not probabilities. Annotation routing never creates a
runtime identity, event completion, or a complete recipient/absence assertion.
"""
from collections import Counter
from copy import deepcopy
from fractions import Fraction
import hashlib
import json
import math
from pathlib import Path
from time import perf_counter

from vision03_candidates import CandidateFrame,digest

VERSION='vision03-status-v3-1'
APP=Path(__file__).resolve().parent


def sha(path):
    h=hashlib.sha256()
    with Path(path).open('rb') as f:
        for b in iter(lambda:f.read(8*1024*1024),b''):h.update(b)
    return h.hexdigest()


def read(path):return json.loads(Path(path).read_text(encoding='utf-8-sig'))


def checked_ref(r):
    if not isinstance(r,dict) or not r.get('path') or not r.get('sha256') or sha(r['path'])!=r['sha256']:
        raise ValueError('reference_missing_or_hash_changed')
    return Path(r['path'])


def rect(rgb,xywh):
    h,w=rgb.shape[:2]
    if not isinstance(xywh,(list,tuple)) or len(xywh)!=4 or any(type(x) is not int for x in xywh):raise ValueError('explicit_integer_xywh_required')
    x,y,a,b=xywh
    if min(x,y)<0 or min(a,b)<1 or x+a>w or y+b>h:raise ValueError('roi_outside_original_frame')
    return rgb[y:y+b,x:x+a]


class AppearanceMatcher:
    """Clean RGBA reference, masked RGB correlation plus absolute pixel error.

    Explicit original-pixel sizes/ROI only. Missing hits NEVER prove absence.
    Limits keep accidental full-screen/million-scale searches out of this API.
    """
    def __init__(self,selector,sizes=tuple(range(28,49,2)),minimum=.975,maximum_error=.105):
        import cv2
        import numpy as np
        from PIL import Image
        self.selector=deepcopy(selector)
        if selector.get('kind')!='visual_appearance' or selector.get('appearance_id')!='bufficon_334':raise ValueError('explicit_supported_visual_selector_required')
        if sha(selector['asset_ref'])!=selector['asset_sha256'] or not selector.get('asset_revision'):raise ValueError('appearance_asset_or_revision_changed')
        if not sizes or len(sizes)>32 or any(type(n) is not int or not 12<=n<=128 for n in sizes):raise ValueError('bounded_icon_sizes_required')
        if not .8<=minimum<=1 or not 0<maximum_error<.5:raise ValueError('explicit_template_limits_required')
        self.minimum=minimum;self.maximum_error=maximum_error
        a=np.array(Image.open(selector['asset_ref']).convert('RGBA'))
        self.templates=[]
        for n in sizes:
            t=cv2.resize(a[:,:,:3],(n,n),interpolation=cv2.INTER_AREA)
            mask=(cv2.resize(a[:,:,3],(n,n))>220).astype('uint8')
            if mask.sum()<30:raise ValueError('empty_reference_alpha_mask')
            self.templates.append((t,mask,cv2.cvtColor(t,cv2.COLOR_RGB2GRAY)))

    def predict(self,rgb,roi_xywh,occluded=None):
        import cv2
        import numpy as np
        started=perf_counter();search=rect(rgb,roi_xywh)
        if search.shape[0]*search.shape[1]>750000:raise ValueError('explicit_small_status_roi_required')
        options=[];gray=cv2.cvtColor(search,cv2.COLOR_RGB2GRAY)
        for t,mask,tgray in self.templates:
            h,w=t.shape[:2]
            if search.shape[0]<h or search.shape[1]<w:continue
            # Cheap grayscale localization first, then exact RGB/alpha verification
            # of the winning patch. Avoid an expensive masked RGB scan per size.
            corr=cv2.matchTemplate(gray,tgray,cv2.TM_CCOEFF_NORMED)
            corr[~np.isfinite(corr)]=-1
            _,v,_,pt=cv2.minMaxLoc(corr)
            cut=search[pt[1]:pt[1]+h,pt[0]:pt[0]+w]
            a=cut[mask>0].astype(float).reshape(-1);b=t[mask>0].astype(float).reshape(-1)
            color_score=float(np.dot(a,b)/max(1,np.linalg.norm(a)*np.linalg.norm(b)))
            error=float(np.mean(np.abs(a-b))/255)
            options.append(dict(raw_score=color_score,localization_score=float(v),mean_absolute_error=error,
                rect_xywh=[roi_xywh[0]+pt[0],roi_xywh[1]+pt[1],w,h]))
        ranked=sorted(options,key=lambda r:(-r['raw_score'],r['mean_absolute_error']))
        passing=[r for r in ranked if r['raw_score']>=self.minimum and r['mean_absolute_error']<=self.maximum_error]
        hit=passing[0] if passing and occluded is not True else None
        return dict(appearance_id=self.selector['appearance_id'],state_ref=deepcopy(self.selector),presence='present' if hit else None,
            proof_kind='appearance_match' if hit else None,match=hit,best=ranked[0] if ranked else None,
            search_roi_xywh=list(roi_xywh),search_complete=False,occluded=occluded,confidence=None,
            reason='clean_icon_candidate' if hit else 'occluded' if occluded is True else 'no_match_is_not_reliable_absence',
            threshold=self.minimum,maximum_error=self.maximum_error,threshold_independently_validated=False,
            inference_ms=(perf_counter()-started)*1000,device_dispatch=False)


class ReviewWordMatcher:
    """Supplement old Break gold mask with explicitly sourced replay templates.

    Donor frames are calibration/smoke only, excluded from regression metrics.
    Red/transparent text must not be interpreted as a new HP phase or attack end.
    """
    def __init__(self,manifest_path,minimum=.88):
        import cv2
        import numpy as np
        from PIL import Image
        self.manifest=read(manifest_path);self.manifest_sha256=sha(manifest_path);self.minimum=minimum;self.templates=[]
        for r in self.manifest['templates']:
            t=cv2.cvtColor(np.array(Image.open(checked_ref(r['file'])).convert('RGB')),cv2.COLOR_RGB2GRAY)
            self.templates.append((r,t))

    def predict(self,rgb,roi_xywh):
        import cv2
        from PIL import Image
        import numpy as np
        started=perf_counter();region=cv2.cvtColor(rect(rgb,roi_xywh),cv2.COLOR_RGB2GRAY);candidates=[]
        for r,t in self.templates:
            for scale in (.85,.925,1.,1.075,1.15):
                resized=cv2.resize(t,None,fx=scale,fy=scale,interpolation=cv2.INTER_AREA)
                h,w=resized.shape
                if h>region.shape[0] or w>region.shape[1]:continue
                _,v,_,pt=cv2.minMaxLoc(cv2.matchTemplate(region,resized,cv2.TM_CCOEFF_NORMED))
                candidates.append(dict(raw_score=float(v),template_id=r['template_id'],
                    xywh=[roi_xywh[0]+pt[0],roi_xywh[1]+pt[1],w,h],donor_frame_index=r['source']['frame_index']))
        best=max(candidates,key=lambda r:r['raw_score']) if candidates else None
        return dict(present=True if best and best['raw_score']>=self.minimum else None,best=best,
            reason='replay_word_candidate' if best and best['raw_score']>=self.minimum else 'no_popup_is_not_non_Break',
            threshold=self.minimum,confidence=None,template_manifest_sha256=self.manifest_sha256,
            inference_ms=(perf_counter()-started)*1000,break_observed=None,no_break_confirmed=None,attack_end=None,extra_end=None)


def consume_v3(plan,rule_id,evidence,baseline=None,context=None,clock=None,now_ms=None,mode='candidate'):
    """Use 02 evaluator unchanged. Caller's current scope is independent input.

    Explicit offline_fixture tests may exercise truth tables. Actual replay has
    no host clock/current context; candidate mode always retains unknown.
    """
    from status_rules import evaluate_rule
    if (plan.get('status_rules') or {}).get('schema_version')!='automata-status-rules-3':
        raise ValueError('explicit_v3_plan_required_no_automatic_upgrade')
    if evidence.get('schema_version')!='automata-status-evidence-3':raise ValueError('formal_v3_evidence_required')
    return evaluate_rule(plan,rule_id,evidence,baseline=baseline,context=context,clock=clock,now_ms=now_ms,mode=mode)


def indexed_window(window,index):
    """Verify every source ordinal, including duplicate PTS. Not semantic truth."""
    if window.get('source',{}).get('sha256')!=index.get('source',{}).get('sha256'):return dict(valid=False,reason='source_sha_mismatch')
    rows=window.get('frames') or []
    if not rows:return dict(valid=False,reason='empty_window')
    lo,hi=rows[0].get('frame_index'),rows[-1].get('frame_index')
    if type(lo) is not int or type(hi) is not int or lo<0 or hi>=len(index['frames']):return dict(valid=False,reason='index_out_of_range')
    if [r.get('frame_index') for r in rows]!=list(range(lo,hi+1)):return dict(valid=False,reason='missing_or_duplicate_ordinal')
    for row in rows:
        original=index['frames'][row['frame_index']]
        if any(row.get(k)!=original.get(k) for k in ('pts','time_base','pts_seconds')):return dict(valid=False,reason='pts_or_time_base_mismatch')
    same=Counter((r['pts'],tuple(r['time_base'])) for r in rows)
    return dict(valid=True,first_frame_index=lo,last_frame_index=hi,decoded_source_frames=len(rows),
        duplicate_pts_groups=sum(n>1 for n in same.values()),semantic_recipient_coverage='unknown',
        status_search_coverage='unknown',lifecycle_coverage='unknown',runtime_clock_verified=False)


def original_frame(anchor,index):
    p=checked_ref(anchor['image']);n=anchor['frame_index']
    if not 0<=n<len(index['frames']):raise ValueError('frame_index_out_of_range')
    row=index['frames'][n]
    if anchor['source_sha256']!=index['source']['sha256'] or any(anchor.get(k)!=row.get(k) for k in ('pts','time_base')):
        raise ValueError('original_frame_lineage_mismatch')
    return dict(frame_id=anchor['source_sha256'][:16]+':'+str(n),frame_index=n,source_sha256=anchor['source_sha256'],
        image=deepcopy(anchor['image']),pts=anchor['pts'],time_base=anchor['time_base'],pts_seconds=row['pts_seconds'],
        width=row['width'],height=row['height'],clock_domain='original_video_pts',host_clock=None)


def scope_conflicts(expected,observed):
    keys=('source_sha256','annotation_attempt_id','wave','appearance_id','actor_enemy_ref','enemy_action_ref','np_ref')
    return [k for k in keys if expected.get(k) is not None and expected.get(k)!=observed.get(k)]


def reviewed_event_candidates(item,scope,coverage):
    """04 visible facts stay source-attributed manual/machine review candidates.

    This path is NOT a visual detector. It never changes player-confirmation,
    fills victims from plan requirements, or interprets HP/aim as receipt.
    """
    category=item['category'];rid=item['review_id']
    out=dict(review_id=rid,category=category,origin='04_review_replay_not_detector',
        candidate_outcome='unknown',reason='insufficient_event_or_semantic_coverage',
        recipients=None,aim_entities=None,enemy_outcome=None,all_gauges_resolved=None,
        retirement=None,actual_entry=None,attack_end=None,extra_end=None,
        actor_enemy_ref=scope.get('actor_enemy_ref'),enemy_action_ref=scope.get('enemy_action_ref'),np_ref=scope.get('np_ref'),
        semantic_recipient_coverage='unknown',lifecycle_complete=False,source_temporal_coverage=coverage.get('valid',False),
        player_confirmation=item.get('player_confirmation'),runtime_accepted=False)
    if category=='np_victim_exclusion' and scope.get('actor_enemy_ref')!='fsr-iori':
        out['reason']='wrong_or_unknown_actor_no_recipient_association';return out
    if category=='np_victim_exclusion' and rid=='L2-Iori-NP-BX':
        out.update(recipients=['fsr-bx'],candidate_outcome='fail',reason='04_direct_BX_received_this_Iori_NP_candidate')
    elif category=='np_victim_exclusion' and rid=='L2-Iori-NP-Merlin':
        out.update(recipients=['fsr-merlin'],reason='Merlin_positive_does_not_prove_complete_BX_exclusion')
    elif category=='enemy_defeated':
        out.update(enemy_outcome='defeated',all_gauges_resolved=True,reason='04_gold_disappearance_drops_and_roster_transition_candidate_pending_attack_settlement')
    elif category=='break_vs_attack_end':
        out.update(reason='Break_and_Extra_end_are_separate_04_interval_candidates',attack_end='interval_candidate',extra_end='interval_candidate')
    elif category=='member_retired':out.update(retirement='candidate',reason='04_HP0_disappearance_empty_slot_chain_not_independent_lifecycle_validation')
    elif category=='front_entry':out.update(actual_entry='visible_candidate',reason='04_actual_new_front_visible_reserve_baseline_pending')
    elif category=='member_entered_front':out.update(reason='no_actual_replacement_evidence_do_not_fill_predicted_member')
    return out


def appearance_v3_evidence(plan,rule,packet,match,trace):
    """Emit formal v3 candidate with null runtime scope/host times, never invent.

    The formal evaluator will reject it for execution. Raw positive appearance
    and source mapping are useful independently from runtime event acceptance.
    """
    from script_input import digest as plan_digest
    from status_rules import evaluate_rule
    cp=rule['checkpoint'];event=cp['event'];target=rule['target'];f=packet['frame']
    binding=dict(plan_sha256=plan_digest(plan),plan_id=plan['plan_id'],revision=plan['revision'],
        checkpoint_id=cp.get('checkpoint_id'),turn_id=cp['turn_id'],wave=cp.get('wave'),battle_turn=cp.get('battle_turn'),
        phase=cp['phase'],event_kind=event['kind'],event_id=None,event_ms=None,attempt_id=None,collector_generation=None,
        identity_generation=None,enemy_action_id=None,actor_enemy_ref=event.get('actor_enemy_ref'),
        actor_enemy_entity_id=None,enemy_action_ref=event.get('enemy_action_ref'),np_ref=event.get('np_ref'))
    evidence=dict(schema_version='automata-status-evidence-3',binding=binding,
        target=dict(side=target['side'],role_ref=target['role_ref'],entity_id=None),
        clock=dict(host_id=None,boot_id=None,domain=None,unit='ms'),
        sampling=dict(captured_ms=None,published_ms=None,frame_id=f['frame_id'],frame_sha256=f['sha256'],
            roi=match['search_roi_xywh'],coverage='partial',settled=None,stable_frames=None,
            algorithm_revision=VERSION+':'+sha(__file__),evidence_id=digest([f['sha256'],rule['rule_id'],VERSION])),
        facts=[dict(condition_id=rule['condition']['condition_id'],state_ref=deepcopy(rule['condition']['state']),
            presence=match['presence'],proof_kind=match['proof_kind'],search_complete=False,occluded=match['occluded'])],
        source_trace=deepcopy(trace),evidence_scope='unverified_candidate',execution_eligible=False,device_dispatch=False)
    check=consume_v3(plan,rule['rule_id'],evidence,mode='candidate')
    return dict(evidence=evidence,formal_result=check)


def action_v3_evidence(plan,rule,trace,reviewed):
    """Formal NP/final-defeat/party candidate. No narrative ID as runtime ID."""
    from script_input import digest as plan_digest
    from status_rules import evaluate_rule
    cp=rule['checkpoint'];ev=cp['event'];target=rule['target'];first=trace[0] if trace else {}
    evidence=dict(schema_version='automata-status-evidence-3',
        binding=dict(plan_sha256=plan_digest(plan),plan_id=plan['plan_id'],revision=plan['revision'],
            checkpoint_id=cp.get('checkpoint_id'),turn_id=cp['turn_id'],wave=cp.get('wave'),battle_turn=cp.get('battle_turn'),
            phase=cp['phase'],event_kind=ev['kind'],event_id=None,event_ms=None,attempt_id=None,collector_generation=None,
            identity_generation=None,enemy_action_id=None,actor_enemy_ref=ev.get('actor_enemy_ref'),actor_enemy_entity_id=None,
            enemy_action_ref=ev.get('enemy_action_ref'),np_ref=ev.get('np_ref')),
        target=dict(side=target['side'],role_ref=target['role_ref'],entity_id=None),
        clock=dict(host_id=None,boot_id=None,domain=None,unit='ms'),
        sampling=dict(captured_ms=None,published_ms=None,frame_id=first.get('frame_id'),frame_sha256=first.get('image',{}).get('sha256'),
            roi=[0,0,first.get('width',1),first.get('height',1)],coverage='partial',settled=None,stable_frames=None,
            algorithm_revision=VERSION+':'+sha(__file__),evidence_id=digest([rule['rule_id'],trace,VERSION])),facts=[],
        source_trace=deepcopy(trace),evidence_scope='unverified_candidate',execution_eligible=False,device_dispatch=False)
    op=rule['condition']['op']
    if op=='enemy_defeated':
        evidence['enemy_outcomes']=[dict(enemy_ref=rule['condition']['enemy_ref'],entity_id=None,event_id=None,attempt_id=None,
            proof_kind='final_defeat_resolution' if reviewed.get('enemy_outcome')=='defeated' else None,
            result=reviewed.get('enemy_outcome'),all_gauges_resolved=reviewed.get('all_gauges_resolved'))]
    elif op in ('enemy_np_victim_excluded','enemy_np_victim_included'):
        b=evidence['binding'];row={k:b.get(k) for k in ('enemy_action_id','actor_enemy_ref','actor_enemy_entity_id','enemy_action_ref','np_ref','event_id','attempt_id')}
        row.update(start_ms=None,end_ms=None,effect_scope='single',event_complete=None,recipient_proof='direct_received_event' if reviewed.get('recipients') else None,
            recipient_coverage='partial',coverage_evidence_refs=[],recipients=None if reviewed.get('recipients') is None else
            [dict(member_ref=m,entity_id=None) for m in reviewed['recipients']],aim_entities=None)
        evidence['enemy_np_events']=[row]
    return dict(evidence=evidence,formal_result=consume_v3(plan,rule['rule_id'],evidence,mode='candidate'))


def attach_status(packet,match,trace,logical_target_ref,annotation_attempt_id):
    """Extend original packet diagnostics; preserve its established 06 fields."""
    result=deepcopy(packet)
    result['models']['status_v3']=dict(version=VERSION,adapter_sha256=sha(__file__),asset_sha256=match['state_ref']['asset_sha256'])
    result['diagnostics']['status_v3']=dict(appearance=deepcopy(match),source_trace=deepcopy(trace),
        logical_target_candidate=logical_target_ref,runtime_entity_id=None,annotation_attempt_id=annotation_attempt_id,
        actual_state_instance=None,stacks=None,value=None,verified_for_execution=False)
    return result


def target_layout_candidates(frame,rows):
    """Explicit ROI routing for 1..6 enemies, never configured roster as observed."""
    from PIL import Image
    import numpy as np
    rgb=np.array(Image.open(frame['image']['path']).convert('RGB'))
    if not 1<=len(rows)<=6:raise ValueError('one_to_six_explicit_candidate_rois_required')
    if len({r['logical_ref'] for r in rows})!=len(rows):raise ValueError('same_name_enemies_require_distinct_logical_refs')
    out=[]
    for row in rows:
        rect(rgb,row['roi_xywh'])
        out.append(dict(logical_ref_candidate=row['logical_ref'],name_hint=row.get('name_hint'),roi_xywh=row['roi_xywh'],
            name_origin='annotation_routing_not_OCR',runtime_entity_id=None,selectable=None,current_focus=None,confidence=None,
            observed_roster_complete=False,reason='runtime_identity_and_focus_not_independently_validated'))
    return dict(frame=deepcopy(frame),enemies=out,observed_enemy_count=None,model_positions=None,device_dispatch=False)
