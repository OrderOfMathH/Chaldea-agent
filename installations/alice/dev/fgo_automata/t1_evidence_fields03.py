"""Current visual facts for the original G4/G5 consumers; no accepted observations.

These are diagnostics on the original calibrated_pixel, not an alternate schema,
entity allocator, model confidence calibration, or lifecycle validator.
"""
from copy import deepcopy
from pathlib import Path
from t1_event_evidence03 import get

VERSION='t1-evidence-fields03-2'


def support_pair(before,path_before,after,path_after,*,before_frame,after_frame,max_gap_ms):
    """Exact full-row correspondence only; never a stable friend or borrow proof."""
    import hashlib
    from support_vision import read_image,crop
    reasons=[]
    if type(max_gap_ms)is not int or max_gap_ms<=0:raise ValueError('explicit_support_pair_window_required')
    for report,path,frame in ((before,path_before,before_frame),(after,path_after,after_frame)):
        if hashlib.sha256(Path(path).read_bytes()).hexdigest()!=report['frame_sha256'] or frame['sha256']!=report['frame_sha256']:
            raise ValueError('support_pair_wrong_original_pixels')
        if report.get('scene')!='support_list':reasons.append('support_page_unknown')
    if not before.get('list_generation') or before['list_generation']!=after.get('list_generation'):reasons.append('list_generation_changed_or_missing')
    if before_frame['frame_id']==after_frame['frame_id']:reasons.append('same_frame_not_temporal_evidence')
    if not before_frame.get('binding') or before_frame['binding']!=after_frame.get('binding'):reasons.append('owner_attempt_binding_missing_or_changed')
    life,other=before_frame.get('lifecycle',{}),after_frame.get('lifecycle',{})
    if any(life.get(k) is None or life.get(k)!=other.get(k) for k in
            ('collector_id','capture_session_id','generation','device_session_id')):
        reasons.append('collector_missing_or_changed')
    if any(x.get('status')!='running' or x.get('ended_ms') is not None for x in (life,other)):
        reasons.append('collector_not_running')
    c,d=before_frame.get('clock',{}),after_frame.get('clock',{})
    keys=('host_id','boot_id','domain_id','source','unit')
    if any(c.get(k) is None or c.get(k)!=d.get(k) for k in keys):reasons.append('clock_domain_missing_or_changed')
    a,b=c.get('captured_ms'),d.get('captured_ms')
    if type(a) not in (int,float) or type(b) not in (int,float) or not 0<b-a<=max_gap_ms:reasons.append('pair_time_missing_or_gap')
    def hashes(report,path):
        im=read_image(path);out=[]
        for row in report['support_rows']:
            roi=[int(v*2) for v in row['box']];patch=crop(im,roi)
            if patch is None:raise ValueError('incomplete_support_row')
            out.append(dict(row_id=row['row_id'],appearance_sha256=hashlib.sha256(patch.tobytes()).hexdigest(),roi_native_xywh=roi))
        return out
    old,new=hashes(before,path_before),hashes(after,path_after)
    keys_old=[x['appearance_sha256'] for x in old];keys_new=[x['appearance_sha256'] for x in new]
    if not old or len(set(keys_old))!=len(keys_old) or len(set(keys_new))!=len(keys_new) or set(keys_old)!=set(keys_new):
        reasons.append('full_rows_changed_hidden_or_ambiguous')
    rows=[]
    if not reasons:
        rows=[dict(row_id=x['row_id'],appearance_sha256=x['appearance_sha256'],
            track_key='row-'+hashlib.sha256((after['list_generation']+x['appearance_sha256']).encode()).hexdigest()) for x in new]
    return dict(support_tracks=dict(list_generation=after.get('list_generation'),rows=rows) if not reasons else None,
        reasons=reasons,row_pixels=new,accepted=False,selectable=None,borrow_success=None,
        identity_scope='unchanged_full_row_within_original_generation_not_persistent_friend')


def evidence_fields(pixel,roster):
    def leaf(key):
        value=get(pixel,key)
        return dict(value=deepcopy(value),provenance=deepcopy(pixel.get('evidence',{}).get(key)),
            reason=None if value is not None else 'positive_calibrated_visual_fact_missing')
    def member(atlas):
        names=[r['party_member_id'] for r in roster if atlas is not None and (r.get('data_ref') or {}).get('svt_id')==atlas]
        return names[0] if len(names)==1 else None
    visible=[];skills=[];effects=[];unknown_effects=[]
    # Hidden slots remain absent. A future positively observed rear member may
    # use the same leaf contract; no initial_slot or plan HP is substituted.
    for slot in (1,2,3,4,5,6):
        who=member(get(pixel,f'ally.{slot}.atlas_id'))
        if who is None:continue
        visible.append(dict(member=who,slot=slot,identity=leaf(f'ally.{slot}.atlas_id'),
            hp=leaf(f'ally.{slot}.hp'),np=leaf(f'ally.{slot}.np')))
        for number in (1,2,3):
            stem=f'skill.{slot}.{number}'
            skills.append(dict(member=who,slot=slot,skill=number,
                cooldown=leaf(stem+'.cooldown'),ready=leaf(stem+'.ready'),enabled=leaf(stem+'.enabled')))
        icons=leaf(f'ally.{slot}.buffs');semantic=leaf(f'ally.{slot}.buff_facts')
        content=semantic['value']
        complete=get(pixel,'buffs.complete') is True and icons['value'] is not None
        # A positively complete empty visual strip is distinct from no match.
        if complete and icons['value']==[]:content=[]
        elif not (complete and isinstance(content,list) and content and all(
                isinstance(x,dict) and type(x.get('buff_id')) is int and
                type(x.get('stacks')) is int and x['stacks']>=0 and
                type(x.get('turns')) is int and x['turns']>=0 for x in content)):
            content=None
        if content is None:unknown_effects.append(who)
        effects.append(dict(member=who,content=deepcopy(content),visual_icons=icons['value'],
            provenance=dict(icons=icons['provenance'],semantic=semantic['provenance'],complete=leaf('buffs.complete'))))
    hit={name:leaf(key) for name,key in {
        'phase':'battle.phase','position':'attack.ordinal','actor_atlas_id':'attack.actor_atlas_id',
        'color':'attack.color','kind':'attack.kind','card_start':'attack.card_start','card_end':'attack.card_end',
        'critical_text':'attack.critical_text','damage_class':'attack.damage_class',
        'noncritical_positive':'attack.noncritical_positive','damage_region_visible':'attack.damage_region_visible'}.items()}
    hit.update(fusion_confidence=None,negative_validation_id=None,coverage=None,
        reason='fusion_negative_and_window_calibration_not_accepted',card_entity_id=None)
    return dict(version=VERSION,frame_id=pixel['frame_id'],frame_sha256=pixel['frame_sha256'],
        context=deepcopy(pixel['context']),domain=pixel.get('domain'),size=pixel.get('size'),accepted=False,
        hit=hit,completion=dict(phase=leaf('battle.phase'),chain_resolved=leaf('attack.complete'),extra_resolved=leaf('extra.complete')),
        boss={name:leaf(key) for name,key in {'atlas_id':'enemy.atlas_id','slot':'enemy.slot','count':'enemy.count',
            'hp':'enemy.hp','remaining_bars':'enemy.remaining_bars','bar_index':'enemy.bar_index','break_popup':'enemy.break_popup'}.items()},
        recovery=dict(visible_members=visible,visible_skills=skills,quest_identity=leaf('quest.identity'),
            effects=effects,effects_unknown_members=unknown_effects,
            hidden_slots=[s for s in range(1,7) if s not in [v['slot'] for v in visible]],complete=False,observed_used_skills=None,
            reason='visible_front_only;hidden_party_HP_NP_require_original_continuity_scope'))


def archival_coverage(samples,*,start_index,end_index,fps):
    """Audit decoded archive index/PTS facts, never certify a live window policy.

    Each sample carries source SHA, family, frame_index, pts_ms, and a positive
    visibility fact. Manual visibility must be labelled by the caller separately.
    """
    import math
    if type(fps) not in (int,float) or not math.isfinite(fps) or fps<=0:raise ValueError('original_fps_required')
    if type(start_index)is not int or type(end_index)is not int or end_index<start_index:raise ValueError('original_index_range_required')
    if not samples:return dict(complete=None,reason='no_decoded_samples',max_gap_ms=None,live_policy=False)
    source=samples[0]['source_sha256'];family=samples[0]['family']
    if not source or not family or any(s['source_sha256']!=source or s['family']!=family for s in samples):
        raise ValueError('different_archive_source_or_family')
    indices=[s['frame_index'] for s in samples];pts=[s.get('pts_ms') for s in samples]
    if any(type(i)is not int for i in indices) or indices!=sorted(set(indices)):raise ValueError('duplicate_or_unordered_frame_index')
    if any(type(t) not in (int,float) or not math.isfinite(t) for t in pts):
        return dict(complete=None,reason='original_PTS_missing_no_index_retimestamp',max_gap_ms=None,live_policy=False)
    if any(b<=a for a,b in zip(pts,pts[1:])):raise ValueError('PTS_not_increasing')
    missing=(indices[0]!=start_index or indices[-1]!=end_index or any(b!=a+1 for a,b in zip(indices,indices[1:])))
    gaps=[b-a for a,b in zip(pts,pts[1:])]
    visible=all(s.get('damage_region_visible') is True for s in samples)
    cadence=all(abs(g-1000/fps)<=max(1,1000/fps*.05) for g in gaps)
    return dict(complete=True if not missing and visible and cadence else None,source_sha256=source,family=family,
        indices=indices,pts_ms=pts,max_gap_ms=max(gaps) if gaps else None,missing_indices=missing,
        occluded=True if any(s.get('damage_region_visible') is False for s in samples) else False if visible else None,
        reason='decoded_archive_coverage_only' if not missing and visible and cadence else 'gap_visibility_or_cadence_unknown',
        live_policy=False,negative_validation_id=None)
