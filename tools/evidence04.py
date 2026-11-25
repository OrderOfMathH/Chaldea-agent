"""Offline-only 04 evidence preparation. No device/ADB/collector imports.

init creates missing-video inventory, templates and synthetic examples.
index/extract read only an explicitly supplied local video. check/window never
promote annotations or timestamps into live observations or dispatch actions.
"""
import argparse
from collections import defaultdict
from fractions import Fraction
import hashlib
import json
import math
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[1]
APP=ROOT/'dev/fgo_automata'
VERSION='sampling04-annotation-1'
EVENTS={'after_skill_effect':'skill_resolution','after_player_attack':'player_attack_end',
        'after_break_trigger':'break_resolution','after_enemy_action':'enemy_action_end',
        'next_player_turn':'player_turn_start'}
OPS={'present','absent','retained','not_added','not_increased','compare_stacks','compare_value',
     'effect_succeeded','member_retired','member_not_in_front','member_in_front','member_entered_front',
     'member_alive','member_actionable','frontline_matches','actual_critical','break_confirmed','target_selected'}
SPLITS={'train','validation','independent_test','regression','unassigned'}
SCOPE=['attempt_id','collector_generation','identity_generation','formation_generation','wave','appearance_id']


def read(path):
    def pairs(items):
        result={}
        for key,value in items:
            if key in result:raise ValueError('duplicate_json_key:'+key)
            result[key]=value
        return result
    def bad(value):raise ValueError('nonfinite_json:'+value)
    return json.loads(Path(path).read_text(encoding='utf-8-sig'),object_pairs_hook=pairs,parse_constant=bad)


def sha(path):
    h=hashlib.sha256()
    with Path(path).open('rb') as stream:
        for chunk in iter(lambda:stream.read(8*1024*1024),b''):h.update(chunk)
    return h.hexdigest()


def save(path,value):
    path=Path(path)
    if path.exists():raise FileExistsError('preserve_existing_output:'+str(path))
    path.write_text(json.dumps(value,ensure_ascii=False,indent=2,allow_nan=False),encoding='utf-8')


def new_directory(path):
    path=Path(path).resolve();path.mkdir(parents=True,exist_ok=False);return path


def ref(path):
    path=Path(path).resolve()
    return dict(path=str(path),sha256=sha(path),bytes=path.stat().st_size)


def finite(value):return type(value) in (int,float) and math.isfinite(value)


def valid_sha(value):return isinstance(value,str) and len(value)==64 and all(c in '0123456789abcdef' for c in value.lower())


def check_ref(value):
    return isinstance(value,dict) and valid_sha(value.get('sha256')) and Path(value.get('path','')).is_file() and sha(value['path'])==value['sha256'].lower()


def index_video(video,output):
    import av
    video=Path(video).resolve()
    if not video.is_file():raise FileNotFoundError(video)
    source=ref(video);out=new_directory(output);rows=[]
    with av.open(str(video)) as container:
        stream=container.streams.video[0]
        stream_index=stream.index
        for number,frame in enumerate(container.decode(stream)):
            base=frame.time_base
            rows.append(dict(frame_index=number,pts=frame.pts,dts=frame.dts,
                time_base=[base.numerator,base.denominator] if base else None,
                pts_seconds=str(Fraction(frame.pts)*base) if frame.pts is not None and base else None,
                width=frame.width,height=frame.height,key_frame=bool(frame.key_frame)))
    if sha(video)!=source['sha256']:raise ValueError('source_changed_during_index')
    result=dict(schema_version='sampling04-video-index-1',source=source,stream_index=stream_index,
        frames=rows,frame_count=len(rows),index_order='decoder presentation order, zero based; original PTS retained',
        nominal_fps_used=False,game_actions=0)
    save(out/'index.json',result);return result


def extract(index_path,output,indices=None,pts_start=None,pts_end=None,roi=None,max_frames=100):
    import av
    index=read(index_path)
    if index.get('schema_version')!='sampling04-video-index-1':raise ValueError('index_schema')
    if not check_ref(index['source']):raise ValueError('source_hash_changed')
    if not 1<=max_frames<=2000:raise ValueError('bounded_extract_required')
    if indices is not None:
        if pts_start is not None or pts_end is not None:raise ValueError('choose_indices_or_pts_range')
        wanted=set(indices)
        if not wanted or any(type(i) is not int or i<0 or i>=len(index['frames']) for i in wanted):raise ValueError('frame_index_range')
    else:
        if pts_start is None or pts_end is None:raise ValueError('explicit_pts_range_or_indices_required')
        start,end=Fraction(pts_start),Fraction(pts_end)
        if end<start:raise ValueError('pts_range_reversed')
        wanted={r['frame_index'] for r in index['frames'] if r['pts_seconds'] is not None and start<=Fraction(r['pts_seconds'])<=end}
    if not wanted or len(wanted)>max_frames:raise ValueError('empty_or_over_budget_extract')
    out=new_directory(output);rows=[]
    with av.open(index['source']['path']) as container:
        stream=container.streams[index['stream_index']]
        for number,frame in enumerate(container.decode(stream)):
            if number not in wanted:continue
            original=index['frames'][number]
            base=frame.time_base
            if frame.pts!=original['pts'] or [base.numerator,base.denominator]!=original['time_base']:
                raise ValueError('decoded_frame_pts_changed')
            image=frame.to_image().convert('RGB');path=out/('frame-%06d.png'%number);image.save(path)
            item=dict(frame_id=index['source']['sha256'][:16]+':'+str(number),frame_index=number,
                pts=original['pts'],time_base=original['time_base'],pts_seconds=original['pts_seconds'],
                width=image.width,height=image.height,image=ref(path),source_sha256=index['source']['sha256'],
                transform='full decoded video frame -> RGB PNG; upstream video pixels may already be compressed/resampled',
                device_coordinate_calibration=False,roi=None)
            if roi is not None:
                x,y,w,h=roi
                if any(type(v) is not int for v in roi) or not (x>=0 and y>=0 and w>0 and h>0 and x+w<=image.width and y+h<=image.height):
                    raise ValueError('roi_xywh_outside_original_frame')
                crop=out/('roi-%06d.png'%number);image.crop((x,y,x+w,y+h)).save(crop)
                item['roi']=dict(rect_xywh=roi,image=ref(crop),parent_image_sha256=item['image']['sha256'],
                    purpose='annotation_only',device_coordinate_calibration=False)
            rows.append(item)
            if len(rows)==len(wanted):break
    if len(rows)!=len(wanted) or sha(index['source']['path'])!=index['source']['sha256']:
        raise ValueError('source_changed_or_selected_frames_missing')
    result=dict(schema_version='sampling04-extraction-1',index_ref=ref(index_path),source=index['source'],frames=rows,
        family_assignment=None,split='unassigned',game_actions=0)
    save(out/'frames.json',result);return result


def empty_package():
    return dict(schema_version=VERSION,evidence_scope='annotation_only',sources=[],frames=[],events=[],
        identities=[],labels=[],user_statements=[],recovery_trials=[],contract_packages=[],
        lineage_reviews=[],training_families=[],family_aliases={},execution_eligible=False,device_dispatch=False)


def attach_extraction(package,extraction_path,source_id):
    from copy import deepcopy
    result=deepcopy(package);data=read(extraction_path)
    if data.get('schema_version')!='sampling04-extraction-1' or not check_ref(data.get('source')) or not check_ref(data.get('index_ref')):
        raise ValueError('extraction_source_or_index_hash')
    matches=[s for s in result['sources'] if s.get('source_id')==source_id]
    if len(matches)!=1:raise ValueError('explicit_unique_inventory_source_required')
    source=matches[0]
    if source.get('availability')!='missing':raise ValueError('source_already_attached_preserve_prior_package')
    source.update(availability='available',file=data['source'],role='retained_video',index_ref=data['index_ref'],complete_video_read=True)
    for raw in data['frames']:
        row=deepcopy(raw);row.update(source_id=source_id,index_ref=data['index_ref'],observation_kind='video_frame',rois=[])
        crop=row.pop('roi',None)
        if crop:row['rois']=[dict(crop,roi_id=row['frame_id']+':roi',role='unassigned_annotation_roi')]
        result['frames'].append(row)
    return result


def tri_gate(values,operator='all'):
    if not values:return 'unknown'
    if any(v not in ('pass','fail','unknown') for v in values):raise ValueError('three_values_required')
    if operator=='all':return 'fail' if 'fail' in values else 'unknown' if 'unknown' in values else 'pass'
    if operator=='any':return 'pass' if 'pass' in values else 'unknown' if 'unknown' in values else 'fail'
    raise ValueError('all_or_any_required')


def unique_target(observation,logical_ref):
    enemies=observation.get('enemies',[])
    if observation.get('roster_complete') is not True or observation.get('settled') is not True:
        return dict(result='unknown',extra_target_click=None)
    if len(enemies)!=1:return dict(result='unknown',extra_target_click=None,reason='requires_explicit_multi_target_evidence')
    row=enemies[0]
    if row.get('selectable') is not True or not row.get('entity_id') or row.get('logical_enemy_ref')!=logical_ref:
        return dict(result='unknown',extra_target_click=None)
    return dict(result='pass',extra_target_click=False,scope='offline_unique_roster_annotation_only')


def same_context(before,after,formation=False):
    keys=['attempt_id','collector_generation','identity_generation','wave','appearance_id']
    if formation:keys.append('formation_generation')
    return all(before.get(k) is not None and before.get(k)==after.get(k) for k in keys)


def delta(a,b,clocks):
    if not a or not b:return dict(value_ms=None,reason='missing_point')
    if a.get('clock_id')!=b.get('clock_id'):return dict(value_ms=None,reason='clock_domain_mismatch')
    clock=clocks.get(a.get('clock_id'))
    if not clock:return dict(value_ms=None,reason='clock_identity_missing')
    if clock.get('kind')=='host_monotonic':
        if clock.get('unit')!='ms' or not all(clock.get(k) for k in ('host_id','boot_id','domain_id')):
            return dict(value_ms=None,reason='host_boot_domain_missing')
        if not finite(a.get('value')) or not finite(b.get('value')):return dict(value_ms=None,reason='invalid_time')
        value=b['value']-a['value']
    elif clock.get('kind')=='video_pts':
        base=clock.get('time_base')
        if not base or len(base)!=2 or any(type(n) is not int or n<=0 for n in base) or not clock.get('source_sha256'):
            return dict(value_ms=None,reason='video_clock_missing')
        if type(a.get('value')) is not int or type(b.get('value')) is not int:return dict(value_ms=None,reason='pts_must_be_integer')
        value=float((b['value']-a['value'])*Fraction(*base)*1000)
    else:return dict(value_ms=None,reason='unsupported_clock')
    return dict(value_ms=value if value>=0 else None,reason=None if value>=0 else 'reversed_time')


def recovery_report(trial):
    clocks={c['clock_id']:c for c in trial.get('clocks',[])}
    points=trial.get('points',{})
    pairs={'event_to_reliable_failure':('event','earliest_reliable_failure'),
        'capture_duration':('capture_started','capture_completed'),
        'capture_to_publication':('capture_started','published'),
        'publication_to_decision':('published','decision'),
        'failure_to_close_request':('earliest_reliable_failure','close_requested'),
        'close_request_to_return':('close_requested','close_returned'),
        'close_request_to_first_absence_upper_bound':('close_requested','process_first_absent'),
        'last_present_to_first_absent_interval':('process_last_present','process_first_absent'),
        'close_request_to_persist':('close_requested','persisted'),
        'failure_to_latest_recoverable_boundary':('earliest_reliable_failure','latest_recoverable_boundary'),
        'recovery_read_duration':('recovery_started','recovery_completed')}
    measures={key:delta(points.get(a),points.get(b),clocks) for key,(a,b) in pairs.items()}
    absence=trial.get('process_absence',{})
    if (absence.get('query_succeeded') is not True or absence.get('process_exists') is not False or not absence.get('package') or not absence.get('device_boot_id')
        or (trial.get('evidence_scope')!='synthetic_fixture' and not check_ref(absence.get('log_ref')))):
        measures['close_request_to_first_absence_upper_bound']=dict(value_ms=None,reason='process_absence_not_proved')
        measures['last_present_to_first_absent_interval']=dict(value_ms=None,reason='process_absence_not_proved')
    if trial.get('reliable_failure') is not True:
        for key in ('event_to_reliable_failure','failure_to_close_request','failure_to_latest_recoverable_boundary'):
            measures[key]=dict(value_ms=None,reason='failure_reliability_unknown')
    recovered=trial.get('recovered',{})
    blockers=[]
    for key in ('checkpoint_id','attempt_id','actual_party','actual_states','already_effective_action_refs','pending_action_refs'):
        if recovered.get(key) is None:blockers.append('recovered.'+key)
    if set(recovered.get('already_effective_action_refs') or []) & set(recovered.get('replay_action_refs') or []):
        blockers.append('replay_of_already_effective_action')
    if trial.get('window_validation')!='independently_accepted':blockers.append('recovery_window_not_accepted')
    if len(clocks)!=len(trial.get('clocks',[])):blockers.append('duplicate_clock_id')
    return dict(schema_version='sampling04-window-report-1',evidence_scope='offline_annotation',measures=measures,
        recovery_blockers=blockers,window_accepted=False,execution_eligible=False,device_dispatch=False,
        note='Absence is first successful absent query upper bound, not exact exit time. PTS never subtracted from host ms.')


def check_package(package,verify_files=True):
    errors=[];pending=[]
    def error(path,reason):errors.append(dict(path=path,reason=reason))
    if package.get('schema_version')!=VERSION:error('schema_version','unsupported_annotation_version')
    if package.get('execution_eligible') is not False or package.get('device_dispatch') is not False:error('$','annotation_must_not_authorize_dispatch')
    sources=package.get('sources',[]);frames=package.get('frames',[])
    events=package.get('events',[]);identities=package.get('identities',[])
    for name in ('sources','frames','events','identities','labels','user_statements','recovery_trials','contract_packages','lineage_reviews'):
        if not isinstance(package.get(name),list):error(name,'list_required')
    if errors:return dict(valid=False,errors=errors,pending=pending,execution_eligible=False)
    aliases=package.get('family_aliases',{})
    def family(value):
        seen=set()
        while value in aliases and aliases[value]!=value:
            if value in seen:raise ValueError('family_alias_cycle')
            seen.add(value);value=aliases[value]
        return value
    by_source={};by_frame={};by_event={};by_identity={}
    family_splits=defaultdict(set);hash_groups=defaultdict(set);sl_groups=defaultdict(set);parents=[]
    trained={family(f) for f in package.get('training_families',[])}
    for i,source in enumerate(sources):
        path='sources[%d]'%i;sid=source.get('source_id')
        if not sid or sid in by_source:error(path,'duplicate_or_missing_source_id')
        by_source[sid]=source
        fam=family(source.get('battle_family'));split=source.get('split')
        if split not in SPLITS:error(path+'.split','unknown_split')
        if fam is None and split!='unassigned':error(path,'unresolved_family_must_be_unassigned')
        if fam is not None:family_splits[fam].add(split)
        if source.get('sl_series_id'):sl_groups[source['sl_series_id']].add((fam,split))
        if source.get('availability')=='missing':
            if source.get('file') is not None:error(path,'missing_source_cannot_claim_read_file')
            pending.append(path+':not_supplied');continue
        file=source.get('file',{})
        if not valid_sha(file.get('sha256')):error(path+'.file','source_sha256_required')
        elif verify_files and not check_ref(file):error(path+'.file','source_missing_or_hash_changed')
        hash_groups[file.get('sha256')].add((fam,split))
        for parent in source.get('parent_sha256',[]):parents.append((path,parent,fam,split))
        if source.get('role')=='layout_reference' and source.get('coordinate_calibration') is not False:error(path,'layout_reference_not_device_calibration')
        if source.get('role') in ('layout_reference','synthetic_test') and split in ('validation','independent_test'):error(path,'reference_or_synthetic_not_independent_battle')
        if fam in trained and split in ('validation','independent_test'):error(path,'model_ancestry_contamination')
        if split in ('validation','independent_test'):
            review=next((r for r in package['lineage_reviews'] if family(r.get('battle_family'))==fam),{})
            if not (review.get('reviewer') and review.get('partition')==split and review.get('sealed_before_review') is True and source.get('used_for_calibration') is False):
                error(path,'independence_review_and_seal_missing')
        if fam is None:pending.append(path+':family_unresolved')
    for fam,splits in family_splits.items():
        if len(splits)>1:error('sources','whole_battle_cross_split:'+str(fam))
    for key,groups in list(hash_groups.items())+list(sl_groups.items()):
        if len(groups)>1:error('sources','same_source_or_sl_series_cross_family_split:'+str(key))
    for path,parent,fam,split in parents:
        if parent not in hash_groups:pending.append(path+':unresolved_parent_source')
        elif any(group!=(fam,split) for group in hash_groups[parent]):error(path,'transcode_or_slice_cross_family_split')
    for i,frame in enumerate(frames):
        path='frames[%d]'%i;fid=frame.get('frame_id')
        if not fid or fid in by_frame:error(path,'duplicate_or_missing_frame_id')
        by_frame[fid]=frame
        if frame.get('source_id') not in by_source:error(path,'source_id_missing')
        source=by_source.get(frame.get('source_id'),{})
        if source.get('role')=='layout_reference' and frame.get('observation_kind')=='game_observation':error(path,'layout_cannot_be_runtime_observation')
        if type(frame.get('frame_index')) is not int or frame['frame_index']<0:error(path,'zero_based_decoded_frame_index_required')
        if verify_files and not check_ref(frame.get('image')):error(path+'.image','frame_sha256_mismatch')
        if verify_files and check_ref(frame.get('image')):
            from PIL import Image
            with Image.open(frame['image']['path']) as im:
                if list(im.size)!=[frame.get('width'),frame.get('height')]:error(path,'declared_dimensions_mismatch')
        if source.get('role')=='retained_video':
            index_ref=frame.get('index_ref')
            if not check_ref(index_ref):error(path,'original_video_index_reference_required')
            else:
                index=read(index_ref['path']);number=frame.get('frame_index')
                if index.get('source',{}).get('sha256')!=source.get('file',{}).get('sha256'):error(path,'index_source_hash_mismatch')
                if type(number) is int and 0<=number<len(index.get('frames',[])):
                    original=index['frames'][number]
                    if any(frame.get(k)!=original.get(k) for k in ('pts','time_base','width','height')):error(path,'pts_or_frame_mapping_modified')
                else:error(path,'frame_not_in_original_index')
        if frame.get('pts') is not None:
            if type(frame['pts']) is not int or not frame.get('time_base'):error(path,'raw_pts_time_base_required')
        else:pending.append(path+':pts_unknown')
        for j,roi in enumerate(frame.get('rois',[])):
            box=roi.get('rect_xywh');w,h=frame.get('width',0),frame.get('height',0)
            if not box or len(box)!=4 or any(type(v) is not int for v in box) or not (box[0]>=0 and box[1]>=0 and box[2]>0 and box[3]>0 and box[0]+box[2]<=w and box[1]+box[3]<=h):error(path+'.rois[%d]'%j,'roi_xywh_bounds')
            if roi.get('device_coordinate_calibration') is not False:error(path+'.rois[%d]'%j,'offline_roi_not_device_coordinate')
            if roi.get('image'):
                if roi.get('parent_image_sha256')!=frame.get('image',{}).get('sha256'):error(path,'crop_parent_hash_mismatch')
                if verify_files and not check_ref(roi['image']):error(path,'crop_hash_mismatch')
    for i,event in enumerate(events):
        path='events[%d]'%i;eid=event.get('event_id')
        if not eid or eid in by_event:error(path,'duplicate_or_missing_event_id')
        by_event[eid]=event
        if event.get('kind') not in EVENTS or EVENTS.get(event.get('kind'))!=event.get('phase'):error(path,'event_phase_mismatch')
        for fid in event.get('frame_ids',[]):
            if fid not in by_frame:error(path,'event_frame_missing')
        if not event.get('frame_ids'):pending.append(path+':event_boundary_without_frames')
    scopes={}
    for i,identity in enumerate(identities):
        path='identities[%d]'%i;iid=identity.get('observation_id')
        if not iid or iid in by_identity:error(path,'duplicate_or_missing_identity_observation')
        by_identity[iid]=identity
        if identity.get('frame_id') not in by_frame:error(path,'identity_frame_missing')
        enemies=identity.get('enemies',[])
        if identity.get('roster_complete') is True and not 1<=len(enemies)<=6:error(path,'current_roster_must_be_1_to_6')
        if identity.get('observed_enemy_count') is not None and identity.get('roster_complete') is True and identity['observed_enemy_count']!=len(enemies):error(path,'observed_count_not_configuration_count')
        ids=[r.get('entity_id') for r in enemies if r.get('entity_id')]
        if len(ids)!=len(set(ids)):error(path,'same_name_enemies_need_distinct_entities')
        logical=[r.get('logical_enemy_ref') for r in enemies if r.get('logical_enemy_ref')]
        if len(logical)!=len(set(logical)):error(path,'same_name_enemies_need_distinct_logical_ids')
        for row in enemies:
            # Display order/model ROI are ephemeral; no automatic identity assignment.
            if identity.get('roster_complete') is True and (row.get('logical_enemy_ref') is None or row.get('entity_id') is None):pending.append(path+':roster_identity_unknown')
            eid=row.get('entity_id');ctx=identity.get('context',{})
            scope=tuple(ctx.get(k) for k in ('attempt_id','collector_generation','identity_generation','wave','appearance_id'))
            if eid and eid in scopes and scopes[eid]!=scope:error(path,'runtime_entity_reused_after_scope_change')
            if eid:scopes[eid]=scope
    for i,label in enumerate(package.get('labels',[])):
        path='labels[%d]'%i;truth=label.get('truth');result=label.get('result')
        if type(truth) not in (bool,type(None)) or result!=('unknown' if truth is None else 'pass' if truth else 'fail'):error(path,'tristate_truth_result_mismatch')
        if label.get('predicate') not in OPS:error(path,'unsupported_label_predicate')
        if label.get('event_id') not in by_event:error(path,'label_event_missing')
        event=by_event.get(label.get('event_id'),{})
        if event.get('context') and label.get('context') and not same_context(event['context'],label['context']):error(path,'label_event_context_mismatch')
        ids=label.get('frame_ids',[])
        if any(fid not in by_frame for fid in ids):error(path,'label_frame_missing')
        if truth is not None and (not ids or label.get('observable') is not True or not label.get('basis')):error(path,'known_truth_requires_visible_evidence')
        if truth is not None and label.get('fact_origin')!='visible_observation':error(path,'prediction_or_user_explanation_not_actual_truth')
        proof=label.get('proof_kind');op=label.get('predicate')
        if proof in ('not_detected','no_miss','hp_zero_only','portrait_missing','prediction','hidden','zero_damage_only') and truth is not None:error(path,'insufficient_positive_or_negative_evidence')
        if op=='absent' and truth is True and (proof!='complete_search' or label.get('coverage')!='complete' or label.get('settled') is not True):error(path,'absence_requires_complete_settled_search')
        if op in ('retained','not_added','not_increased') and truth is not None:
            baseline=label.get('baseline');after=label.get('context',{})
            if not baseline or not label.get('target_entity_id') or not same_context(baseline.get('context',{}),after) or baseline.get('target_entity_id')!=label.get('target_entity_id'):
                error(path,'baseline_identity_or_generation_mismatch')
            if not baseline or baseline.get('before_event_confirmed') is not True or baseline.get('coverage')!='complete' or label.get('coverage')!='complete':error(path,'baseline_before_event_and_coverage_required')
            if op in ('retained','not_added') and truth is not None and not label.get('state_instances_reviewed'):error(path,'icon_is_not_state_instance')
        if op=='not_increased' and truth is not None and (label.get('metric') not in ('stacks','value') or not finite(label.get('before_value')) or not finite(label.get('after_value'))):error(path,'explicit_metric_and_values_required')
        if label.get('attributed_cause') not in (None,'unknown') and label.get('cause_proof')!='confirmed_event_evidence':error(path,'cause_not_established_by_state_disappearance')
        if op=='effect_succeeded' and truth is not None and (not label.get('effect_ref') or not label.get('operation_id') or not label.get('target_entity_id') or proof not in ('explicit_effect_success','explicit_effect_failure')):error(path,'effect_specific_operation_target_proof_required')
        if op=='member_retired' and truth is True:
            facts=label.get('party_fact',{})
            if not (facts.get('before_life')=='alive' and facts.get('life')=='dead' and facts.get('retirement')=='confirmed' and facts.get('zone')=='retired'):error(path,'hp0_guts_swap_not_confirmed_retirement')
        if op=='frontline_matches' and truth is not None and (not label.get('actual_frontline') or label.get('lineup_mode') not in ('exact','contains')):error(path,'actual_final_party_required_not_prediction')
        if op in ('member_in_front','member_entered_front') and truth is True:
            if label.get('slot_policy') not in ('any','exact'):error(path,'slot_policy_pending_is_not_any')
            if label.get('slot_policy')=='exact' and label.get('party_fact',{}).get('slot')!=label.get('required_slot'):error(path,'actual_front_slot_mismatch')
        if op=='member_entered_front' and truth is True:
            facts=label.get('party_fact',{})
            if not (facts.get('before_zone')=='back' and facts.get('zone')=='front' and facts.get('entry_confirmed') is True and facts.get('entry_event_id')==label.get('event_id')):error(path,'actual_entry_event_required')
            if label.get('required_entry_kind')=='reserve_replacement' and facts.get('entry_kind')!='reserve_replacement':error(path,'swap_or_retreat_not_reserve_replacement')
        if label.get('required_cause_mode')=='specified_event' and truth is True:
            cause=label.get('cause_binding',{})
            if not all(cause.get(k) for k in ('actor_enemy_ref','actor_enemy_entity_id','victim_ref','victim_entity_id','enemy_action_ref','event_id')) or cause.get('event_id')!=label.get('event_id'):error(path,'specified_death_cause_binding_required')
        if truth is None:pending.append(path+':truth_unknown')
    for i,contract in enumerate(package['contract_packages']):
        name=contract.get('schema_name')
        if name not in ('status-evidence-1','status-evidence-2','target-evidence-1'):error('contract_packages','unsupported_02_evidence_schema');continue
        sys.path.insert(0,str(APP))
        from status_rules import _schema_errors
        spec=read(APP/'schemas'/(name+'.schema.json'))
        for problem in _schema_errors(contract.get('payload'),spec,'$',spec):error('contract_packages[%d]'%i,str(problem))
    if not frames:pending.append('no_video_frames_annotated')
    return dict(schema_version='sampling04-validation-1',valid=not errors,errors=errors,pending=pending,
        independent_test_battles=len({family(s.get('battle_family')) for s in sources if s.get('split')=='independent_test'}) if not errors else 0,
        evidence_scope=package.get('evidence_scope'),execution_eligible=False,device_dispatch=False,
        game_actions=0,annotation_complete=not errors and not pending)


def main():
    parser=argparse.ArgumentParser(description=__doc__);sub=parser.add_subparsers(dest='command',required=True)
    p=sub.add_parser('init');p.add_argument('--output',required=True,type=Path)
    p=sub.add_parser('demo');p.add_argument('--output',required=True,type=Path)
    p=sub.add_parser('index');p.add_argument('--video',required=True,type=Path);p.add_argument('--output',required=True,type=Path)
    p=sub.add_parser('extract');p.add_argument('--index',required=True,type=Path);p.add_argument('--output',required=True,type=Path)
    p.add_argument('--indices');p.add_argument('--pts-start');p.add_argument('--pts-end');p.add_argument('--roi');p.add_argument('--max-frames',type=int,default=100)
    p=sub.add_parser('attach');p.add_argument('--package',required=True,type=Path);p.add_argument('--extraction',required=True,type=Path)
    p.add_argument('--source-id',required=True);p.add_argument('--output',required=True,type=Path)
    for name in ('check','window'):
        p=sub.add_parser(name);p.add_argument('--input',required=True,type=Path);p.add_argument('--output',required=True,type=Path)
    a=parser.parse_args()
    if a.command=='init':
        from evidence04_examples import initialize
        result=initialize(a.output)
    elif a.command=='demo':
        from evidence04_examples import demonstrate
        result=demonstrate(a.output)
    elif a.command=='index':result=index_video(a.video,a.output)
    elif a.command=='extract':
        result=extract(a.index,a.output,[int(n) for n in a.indices.split(',')] if a.indices else None,
            a.pts_start,a.pts_end,[int(n) for n in a.roi.split(',')] if a.roi else None,a.max_frames)
    elif a.command=='attach':result=attach_extraction(read(a.package),a.extraction,a.source_id);save(a.output,result)
    elif a.command=='check':result=check_package(read(a.input));save(a.output,result)
    else:result=recovery_report(read(a.input));save(a.output,result)
    print(json.dumps({k:result[k] for k in ('valid','frame_count','game_actions','execution_eligible','output') if k in result},ensure_ascii=False))
    if result.get('valid') is False:return 1
    return 0


if __name__=='__main__':sys.exit(main())
