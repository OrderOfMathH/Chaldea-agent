"""03 temporal candidates on the original owner journal, never source acceptance."""
from copy import deepcopy
from pathlib import Path
import json,hashlib
from current_t1_fields03 import put,digest
from t1_component_events03 import component_frame,event_fields,recovery_frame,recovery_fields,close_observations,recovery_candidates
from t1_event_evidence03 import get,boss_change,timeline,master_equipment,skill_effect,swap_effect,skill_page_ack,basic_attack_result,card_page_ack

VERSION='current-t1-events01-3'


def execution_observation_gaps(frame):
    """Only called after original verified projection; never manufactures fusion."""
    result=frame.get('attack_result') or {};missing=[]
    if any(v is False for v in result.get('actual_critical',[])) and not frame.get('critical_observation'):
        missing.extend(['per_hit_phase_actor_entity_confidence','visible_damage_region',
            'validated_negative_id_and_complete_unoccluded_coverage'])
    if result.get('break_observed') is False and not frame.get('completion_observation'):
        missing.extend(['complete_attack_Extra_coverage','current_phase_and_recovery_window'])
    return dict(status='blocked' if missing else 'no_failure_conversion_requested',missing=missing,
        critical_observation=None,completion_observation=None)


def attack_candidates(frames,operation,cards,*,before,max_gap_ms,model):
    baseline=get(before,'enemy.binding_id') if before else None
    observed=(get(f,'enemy.binding_id') for f in frames)
    changed=baseline is not None and any(value is not None and value!=baseline for value in observed)
    result=event_fields(frames,operation,cards,before_boss=None if changed else before,
                        max_gap_ms=max_gap_ms,expected_damage_sha256=model)
    # A positive popup can precede the stable final HUD. Absence is never fail.
    result['break_evidence_frames']=[]
    if changed:
        reason='conflicting_observed_enemy_identity_in_attack_window'
        result['reasons'].append(reason)
        result['execution_conversion']=dict(critical_observation=None,completion_observation=None,
                                           accepted=False,reasons=[reason])
        return result
    if before is not None and frames and not timeline(frames,max_gap_ms=max_gap_ms):
        last=frames[-1]
        for f in frames:
            proof=boss_change(before,f)
            if (f.get('operation_id')==operation.get('operation_id') and proof['break_observed'] is True and
                    get(before,'enemy.bar_index')==0 and get(last,'enemy.count')==1 and
                    get(f,'enemy.binding_id')==get(last,'enemy.binding_id') and get(last,'enemy.bar_index')==1):
                result['break_evidence_frames'].append(f['frame_id'])
        if result['break_evidence_frames']:
            result['first_break']=True
            if 'enemy' in result['fields']:result['fields']['enemy']['break_observed']=True
    observations=close_observations(frames,operation,cards,max_gap_ms=max_gap_ms,expected_damage_sha256=model)
    for name in ('critical_observation','completion_observation'):
        if observations[name] is not None:result['fields'][name]=observations[name]
    result['execution_conversion']=observations
    return result


def _history(runtime,packet,*,strict_attack=None):
    """Read original owner publications and hash only selected result-window files."""
    with runtime.bridge.store.connect() as db:
        records=[json.loads(r[0]) for r in db.execute(
            "SELECT body FROM events WHERE body LIKE '%current_T1_candidate_published%' ORDER BY seq")]
    scope_keys=('session_id','plan_sha256','quest_attempt_id','wave','turn')
    scope={k:packet['context'][k] for k in scope_keys}
    candidates=[]
    for row in records:
        if row.get('event')!='current_T1_candidate_published' or row.get('owner')!=runtime.session.lease.owner:continue
        p=row.get('candidate_packet');e=row.get('candidate_envelope')
        if not p or not e or not row.get('source_proof'):continue
        fid=p['frame']['frame_id']
        if fid==packet['frame']['frame_id'] or any(p['context'].get(k)!=scope[k] for k in scope_keys):continue
        pixel=p['diagnostics'].get('calibrated_pixel')
        candidate=dict(frame_id=fid,context=p['context'],operation_id=pixel.get('operation_id') if pixel else None,
            captured_ms=pixel.get('clock',{}).get('captured_ms') if pixel else e.get('clock',{}).get('captured_ms'),
            publication=(p,e,pixel))
        # Keep metadata consistency checks for every row capable of belonging to the attack.
        if strict_attack and (fid==strict_attack['first_frame_id'] or candidate['operation_id']==strict_attack['operation_id']):
            if (p['context']!=e['binding'] or (pixel is not None and
                    (pixel.get('clock')!=e['clock'] or pixel.get('lifecycle')!=e['lifecycle']))):
                raise ValueError('original_event_history_clock_or_binding_changed')
        candidates.append(candidate)
    if strict_attack:
        from result_history_selection import select_result_candidates
        candidates=select_result_candidates(candidates,scope=scope,current_frame_id=packet['frame']['frame_id'],**strict_attack)
    history=[];directory=Path(runtime.bridge.monitor_directory).resolve()
    for candidate in candidates:
        p,e,pixel=candidate['publication']
        if p.get('version')!=packet.get('version') or p['resources_sha256']!=packet['resources_sha256']:
            raise ValueError('original_event_history_reader_changed')
        path=directory/e['frame']['relative_path']
        if path.resolve().parent!=directory or hashlib.sha256(path.read_bytes()).hexdigest()!=e['frame']['sha256']:
            raise ValueError('original_event_history_pixels_changed')
        if p['frame']!={k:e['frame'][k] for k in p['frame']} or p['context']!=e['binding']:
            raise ValueError('original_event_history_binding_changed')
        if pixel is not None:
            if pixel.get('clock')!=e['clock'] or pixel.get('lifecycle')!=e['lifecycle']:
                raise ValueError('original_event_history_clock_changed')
            history.append((p,e))
    return history


def _pixel(packet,model):
    pixel=packet['diagnostics'].get('calibrated_pixel')
    component=packet['diagnostics'].get('result_components')
    result=component_frame(component,pixel,expected_damage_sha256=model) if component else deepcopy(pixel)
    if result is None:return None
    if (result['frame_id']!=packet['frame']['frame_id'] or result['frame_sha256']!=packet['frame']['sha256'] or
            result['context']!=packet['context']):raise ValueError('temporal_packet_pixel_binding_changed')
    # These are the same producer's original identity/selection joins, not new
    # observations or a second entity ledger. Keep the field evidence attached.
    for name,key in (('party_slots','party_slots'),('selected_members','selected_member')):
        field=packet['fields'].get(name) or {};value=field.get('value');evidence=field.get('evidence') or []
        if field.get('status')!='candidate' or value is None:continue
        if not evidence or any(e.get('frame_id')!=result['frame_id'] or e.get('frame_sha256')!=result['frame_sha256'] for e in evidence):
            raise ValueError('temporal_join_field_not_same_frame:'+name)
        if name=='party_slots':
            sources=packet['diagnostics']
            original=sources.get('original_card_page_party')
            source=original or sources.get('original_action_party')
            if source and (original or source.get('basis')=='original_bound_party_and_current_front'):
                basis='original_returned_card_open' if original else 'original_bound_party_and_current_front'
                if (source.get('basis')!=basis or source.get('current_pixels') is not False or
                        source['party_slots']!=value or source['current_frame_id']!=result['frame_id']):
                    raise ValueError('temporal_original_party_fact_changed')
                result.setdefault('semantic_facts',{})['party_slots']=dict(basis=basis,value=deepcopy(value),
                    evidence=deepcopy(evidence),source=deepcopy(source))
                continue
        if name=='selected_members':
            if not isinstance(value,list):continue
            if len(value)==2 and get(result,'swap.window') is True:key='swap.selected_members'
            elif len(value)==1:value=value[0]
            else:continue
        if get(result,key) is not None and get(result,key)!=value:raise ValueError('temporal_join_field_conflict:'+name)
        result['values'][key]=deepcopy(value)
        result['evidence'][key]=dict(deepcopy(evidence[0]),original_field=name,original_evidence=deepcopy(evidence))
    # Event facts are explicit semantic joins, not new values in raw pixel output.
    for name,basis in (('controls','current_observed_controls'),('mystic_code','current_original_entry')):
        field=packet['fields'].get(name) or {};value=field.get('value');evidence=field.get('evidence') or []
        if field.get('status')!='candidate' or value is None:continue
        if not evidence or any(e.get('frame_id')!=result['frame_id'] or e.get('frame_sha256')!=result['frame_sha256'] for e in evidence):
            raise ValueError('temporal_semantic_field_not_same_frame:'+name)
        source=packet['diagnostics'].get('original_entry_master') if name=='mystic_code' else None
        if name=='mystic_code':
            if not source:continue
            if source.get('basis')!=basis or source.get('current_pixels') is not False or source['value']!={k:value[k] for k in ('id','level')}:
                raise ValueError('temporal_original_master_fact_changed')
        result.setdefault('semantic_facts',{})[name]=dict(basis=basis,value=deepcopy(value),
            evidence=deepcopy(evidence),source=deepcopy(source))
    mapped=packet['diagnostics'].get('calibrated_owned_join',packet['diagnostics'].get('calibrated_join',{}))
    actor=mapped.get('attack_actor_member')
    if actor is not None and get(result,'attack.actor_atlas_id') is not None:
        if get(result,'attack.actor') not in (None,actor):raise ValueError('actual_attack_actor_alias_conflict')
        result['values']['attack.actor']=actor
        result['evidence']['attack.actor']=dict(deepcopy(result['evidence']['attack.actor_atlas_id']),method='actual_atlas_to_unique_roster_alias')
    member=mapped.get('effect_target_member')
    if member is not None and get(result,'effect.target_atlas_id') is not None:
        result['values']['effect.target_member']=member
        result['evidence']['effect.target_member']=dict(deepcopy(result['evidence']['effect.target_atlas_id']),
            method='original_mapper_actual_target_atlas_to_unique_member')
    return result


def _entry_return(runtime,history,pixel):
    entry=getattr(runtime,'entry_session',None);pending=entry.state.get('pending') if entry else None
    if not pending or pending['kind']!='team_return_master_equipment':return None
    if pending['dispatch_state']!='awaiting_effect':return dict(reasons=['original_master_return_not_returned'])
    before=next((p['diagnostics']['calibrated_pixel'] for p,e in history if p['frame']['frame_id']==pending['frame_id']),None)
    if before is None:return dict(reasons=['original_master_detail_publication_missing'])
    rows=[json.loads(line) for line in (entry.directory/'events.jsonl').read_text(encoding='utf8').splitlines()]
    rows=[r for r in rows if r.get('event')=='dispatch_returned_effect_unverified' and r.get('action_id')==pending['action_id']]
    if len(rows)!=1:return dict(reasons=['original_master_return_receipt_missing_or_ambiguous'])
    receipt=rows[0]['receipt'];clock=before['clock']
    if receipt.get('clock_domain')!={k:clock[k] for k in ('host_id','boot_id','domain_id','source','unit')}:
        return dict(reasons=['original_master_return_clock_missing_or_changed'])
    context=before['context'];ticket=pending['context']
    if (ticket.get('run_id')!=context['session_id'] or ticket.get('quest_attempt_id')!=context['quest_attempt_id'] or
            ticket.get('identity_generation')!=context['identity_generation']):
        return dict(reasons=['original_master_return_ticket_context_changed'])
    step=dict(role=pending['kind'],status='returned',frame_id=pending['frame_id'],receipt=receipt,
        dispatched_ms=pending['dispatch_ms'],returned_ms=receipt.get('returned_ms'))
    op=dict(operation_id=pending['action_id'],context=context,native_route=[pending['kind']],native_steps=[step])
    return master_equipment(before,pixel,op)


def join_owned_events(runtime,frame,packet,*,capture,stage):
    """Called by BOTH original producer and independent fixed recomputation."""
    pixel=packet['diagnostics'].get('calibrated_pixel')
    if pixel is None:return
    if stage not in ('battle','inspect','skill','target','swap','result','recovery','master_detail','team','support'):return
    diagnostics=dict(version=VERSION,accepted=False,fields={},reasons=[])
    packet['diagnostics']['owned_events']=diagnostics
    if stage=='support':
        # The original pair reader is available, but requires an explicit
        # measured ordinary observation policy, independent of SL authority.
        from t1_evidence_fields03 import support_pair
        history=_history(runtime,packet);state=runtime._check()
        policy=(state.get('requested_scope') or {}).get('support_observation_policy')
        if not policy or not history:
            diagnostics['reasons'].append('original_support_pair_or_sampling_policy_missing');return
        from execution_native_v2 import attack_observation_policy
        policy=attack_observation_policy(policy)
        p,e=history[-1];before=p['diagnostics'].get('support');after=packet['diagnostics'].get('support')
        if not before or not after:diagnostics['reasons'].append('adjacent_support_publication_missing');return
        before_frame=dict(e['frame'],binding=e['binding'],clock=e['clock'],lifecycle=e['lifecycle'])
        after_frame=dict(capture['frame'],binding=capture['binding'],clock=capture['clock'],lifecycle=capture['lifecycle'])
        directory=Path(runtime.bridge.monitor_directory)
        proof=support_pair(before,directory/e['frame']['relative_path'],after,frame['original_path'],
            before_frame=before_frame,after_frame=after_frame,max_gap_ms=policy['max_gap_ms'])
        diagnostics['support_pair']=proof
        put(packet,'support_tracks',proof['support_tracks'],'original_adjacent_full_row_pair_not_selectability',proof)
        return
    if stage=='master_detail':
        if get(pixel,'scene')=='team_master_equipment_details':
            put(packet,'scene','team_master_equipment_details','calibrated_current_master_detail_page')
        if type(get(pixel,'master.id')) is int and type(get(pixel,'master.level')) is int and 1<=get(pixel,'master.level')<=10 and get(pixel,'master.equipped') is True:
            put(packet,'mystic_code',dict(id=get(pixel,'master.id'),level=get(pixel,'master.level'),order_change_ready=None),
                'detail_identity_only_requires_original_return_joint_effect')
            rect=pixel.get('evidence',{}).get('master.return.control',{}).get('roi_original_xyxy')
            entry=getattr(runtime,'entry_session',None)
            if (get(pixel,'scene')=='team_master_equipment_details' and pixel.get('domain')=='native' and
                    pixel.get('size')==[2560,1440] and get(pixel,'master.return.control') is True and entry and
                    isinstance(rect,list) and len(rect)==4 and all(type(x)is int for x in rect) and
                    0<=rect[0]<rect[2]<=2560 and 0<=rect[1]<rect[3]<=1440):
                binding=dict(quest_identity=entry.state['contract']['settings']['quest_identity'],
                    party_generation=packet['context']['identity_generation'],quest_attempt_id=packet['context']['quest_attempt_id'])
                put(packet,'controls',[dict(role='team_return_master_equipment',rect=rect,frame_id=pixel['frame_id'],
                    binding=binding,evidence_id=digest([pixel['frame_sha256'],rect,binding]),enabled=True)],
                    'positive_calibrated_master_return_control_not_support_return')
            else:diagnostics['reasons'].append('calibrated_master_return_control_or_entry_binding_missing')
        else:diagnostics['reasons'].append('calibrated_master_detail_identity_level_equipped_missing')
        return
    state=runtime._check();opid=state.get('pending_operation')
    pending=runtime.bridge.get_operation(opid) if opid else None
    strict_attack=None
    if stage=='result' and pending and pending['action']['kind']=='attack':
        requirements=state['handoff']['plan']['turns'][state['turn_index']]['result_requirements']
        if requirements.get('require_break') and pending.get('attack_observation_policy'):
            returned=(pending.get('native_steps') or [{}])[-1].get('returned_ms')
            first=(pending.get('pre_observation') or {}).get('frame_id')
            if type(returned) in (int,float) and first:
                strict_attack=dict(operation_id=opid,returned_ms=returned,first_frame_id=first)
    history=_history(runtime,packet,strict_attack=strict_attack) if strict_attack else _history(runtime,packet)
    if stage=='team':
        proof=_entry_return(runtime,history,pixel)
        if proof is not None:
            diagnostics['master_return']=proof
            put(packet,'mystic_code',proof.get('value'),'original_master_return_joint_candidate',proof)
        return
    if stage in ('battle','inspect','recovery'):
        with runtime.bridge.store.connect() as db:
            operations=[json.loads(x[0]) for x in db.execute('SELECT body FROM operations ORDER BY rowid')]
        # Discard previous attempts, not uncertain operations in this attempt.
        operations=[o for o in operations if o.get('context',{}).get('quest_attempt_id')==state['quest_attempt_id']]
        proof=recovery_candidates(pixel,packet['fields'],state['handoff']['plan']['party'],operations)
        diagnostics['checkpoint_projection']=proof
        for name,value in proof['fields'].items():put(packet,name,value,'same_frame_recovery_facts_and_original_operations',proof)
        if stage in ('battle','inspect') and not (pending and pending['action']['kind']=='attack'):return
    op=runtime.bridge.get_operation(opid) if opid else None
    if not op:diagnostics['reasons'].append('original_pending_operation_missing');return
    model=json.loads((Path(__file__).parent/'vision_models/damage-trial-20261021-v4/weights/best.manifest.json').read_text(encoding='utf8'))['weights_sha256']
    current=_pixel(packet,model);prior=[_pixel(p,model) for p,e in history]
    if stage=='inspect' and op['action']['kind']=='attack':
        before=next((p for p in prior if p['frame_id']==(op.get('pre_observation') or {}).get('frame_id')),None)
        field=packet['fields'].get('card_selection') or {}
        if before is None:diagnostics['reasons'].append('original_card_preframe_missing');return
        if field.get('status')!='candidate' or not field.get('evidence'):
            diagnostics['reasons'].append('current_selection_markers_unknown');return
        if any(e.get('frame_id')!=current['frame_id'] or e.get('frame_sha256')!=current['frame_sha256'] for e in field['evidence']):
            raise ValueError('card_selection_evidence_changed')
        diagnostics.update(card_page_ack(before,current,op,field['value']))
    elif stage=='result':
        requirements=state['handoff']['plan']['turns'][state['turn_index']]['result_requirements']
        if requirements.get('require_settlement') and not requirements.get('require_break') and not any(c.get('require_critical') for c in op['action']['semantic']):
            before=next((p for p in prior if p['frame_id']==(op.get('pre_observation') or {}).get('frame_id')),None)
            if before is None:diagnostics['reasons'].append('original_attack_preframe_missing');return
            proof=basic_attack_result(before,current,op,history=prior,settlement_sufficient=
                state['handoff']['plan']['plan_id']=='bbc-basic-np-np-q-20261105' and
                requirements.get('require_extra') is False);diagnostics.update(proof)
            for name,value in proof['fields'].items():put(packet,name,value,'original_selected_sequence_and_terminal_pixels_no_hit_claim',proof)
            return
        policy=op.get('attack_observation_policy')
        if policy is None:
            diagnostics['reasons'].append('original_attack_window_max_gap_policy_missing');return
        from execution_native_v2 import attack_observation_policy
        policy=attack_observation_policy(policy)
        op=deepcopy(op)
        if op.get('attack_inspection_id'):
            op['attack_inspection']=runtime.bridge.get_operation(op['attack_inspection_id'])
        cards=[deepcopy(s['binding']) for s in op.get('native_steps',[]) if s['role'].startswith('card_')]
        returned=(op.get('native_steps') or [{}])[-1].get('returned_ms')
        frames=[p for p in prior+[current] if p.get('operation_id')==opid and
            type(returned) in (int,float) and p['clock']['captured_ms']>returned]
        preid=(op.get('pre_observation') or {}).get('frame_id')
        before=next((p for p in prior if p['frame_id']==preid),None)
        diagnostics.update(attack_candidates(frames,op,cards,before=before,max_gap_ms=policy['max_gap_ms'],model=model))
    elif stage=='recovery':
        envelope=dict(deepcopy(capture),fields=packet['fields'])
        diagnostics['recovery_current']=recovery_frame(envelope,pixel)
        row=state.get('t1_recovery') or {}
        preid=(row.get('checkpoint') or {}).get('frame_id')
        if preid!=(row.get('frame') or {}).get('frame_id'):
            raise ValueError('original_recovery_checkpoint_frame_changed')
        before=next(((p,e) for p,e in history if p['frame']['frame_id']==preid),None)
        if before and row.get('launch'):
            from execution_t1_recovery import recovery_lifecycle_proof
            # Source authenticity is still reviewed later. The receipt audit
            # takes the original capture, not candidate visual values.
            native=dict(owned_frame=frame,collector=capture['lifecycle'],clock=capture['clock'])
            transition=recovery_lifecycle_proof(runtime,native)
            diagnostics['recovery_review']=recovery_fields(before[1],before[0]['diagnostics']['calibrated_pixel'],
                envelope,pixel,max_gap_ms=transition['deadline_ms']-before[1]['clock']['captured_ms'],lifecycle_transition=transition)
        else:diagnostics['reasons'].append('original_recovery_baseline_publication_or_timing_missing')
    elif op.get('native_steps'):
        steps=op['native_steps'];before=next((p for p in prior if p['frame_id']==steps[0]['frame_id']),None)
        window=next((p for p in prior if p['frame_id']==steps[-1]['frame_id']),None)
        if before is None:diagnostics['reasons'].append('original_action_preframe_publication_missing');return
        action=dict(op['action'].get('semantic') or {},action_id=op['action'].get('source_action_id'))
        if stage=='swap':
            if window is None:diagnostics['reasons'].append('original_swap_selection_publication_missing');return
            diagnostics['swap']=swap_effect(before,window,current,op,action)
            if diagnostics['swap']['party_slots'] is not None:diagnostics['fields']['party_slots']=diagnostics['swap']['party_slots']
        elif len(steps)<len(op.get('native_route') or []):diagnostics.update(skill_page_ack(before,current,op))
        else:diagnostics.update(skill_effect(before,window,current,op,action))
    for name,value in diagnostics['fields'].items():
        method=('original_bound_selection_command_and_positive_CD_not_buff_effect'
            if name in ('target_effects','option_effects') else 'original_operation_temporal_candidate')
        put(packet,name,value,method,diagnostics)
