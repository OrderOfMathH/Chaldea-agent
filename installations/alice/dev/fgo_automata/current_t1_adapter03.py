"""Synchronous fixed producer for the ORIGINAL attached monitor. No collector.

Does not bind/rebind Store, accept a source, pin native fields, create entities,
or dispatch. File replay and owned production deliberately have different APIs.
"""
from copy import deepcopy
from pathlib import Path
import json,os,hashlib
from current_t1_fields03 import CurrentT1Fields03,VERSION,MANIFEST,check_pins,sha,plan_actions
from contract_v2 import ENVELOPE_V2
from observation_contract import validate_shape,inspect_envelope,check_watermark
from native_observation import binding_from_state
from current_t1_events01 import join_owned_events

VERIFIER_ID='current-t1-fixed-recompute03-6'
BASIC_SUPPORT_FIELDS=('scene','support_list','support_tracks')


def verify_basic_support_packet(reader,path,packet,plan,list_generation):
    """Independent fixed reread before the existing registry can accept fields.

    No permission/registry mutation. This checks the actual producer output,
    current row pixels, and the same-row evidence validator, not caller labels.
    The returned names are only eligible for the separately reviewed registry.
    """
    _fixed(reader)
    if packet['stage']!='support' or plan.get('plan_id')!='bbc-basic-np-np-q-20261105':return []
    fresh=reader.analyze(path,frame_id=packet['frame']['frame_id'],stage='support',
        roster=plan['party'],context=packet['context'],plan=plan,list_generation=list_generation)
    for name in BASIC_SUPPORT_FIELDS:
        if fresh['fields'][name]!=packet['fields'][name]:raise ValueError('basic_support_pixel_recompute_changed:'+name)
    rows=fresh['diagnostics']['support_fields']
    if fresh['fields']['scene']['value']!='support_list':return []
    # The first page may initialize the existing entry list generation. It
    # can prove the scene, never a selectable row without that generation.
    if not list_generation:return ['scene']
    if not rows or not any(r['selectable'] is True for r in rows):return ['scene']
    return list(BASIC_SUPPORT_FIELDS)


def verified_registered_fields(reader,path,result,plan,list_generation,acceptance,*,
                               runtime=None,frame=None,capture=None,operation_id=None):
    """Apply registered fields to the original owned producer's current result.

    Kept explicit so 04 can test the full producer/verifier/binder without
    injecting native_frame. An empty production registry still grants nothing.
    """
    e=deepcopy(result['envelope'])
    if (acceptance.get('adapter_sha256')!=sha(__file__) or acceptance.get('verifier_id')!=VERIFIER_ID or
        not acceptance.get('acceptance_evidence_sha256') or acceptance.get('evidence_kind')!=e['frame']['evidence_kind']):return e
    stage=result['packet']['stage']
    if stage=='support':
        eligible=verify_basic_support_packet(reader,path,result['packet'],plan,list_generation)
    else:
        # A Support scene acceptance must not admit a Team/detail/battle scene.
        # Each additional stage needs its own reviewed fields in the same registry.
        eligible=[name for name in acceptance.get('stage_fields',{}).get(stage,[])
                  if name in acceptance.get('fields',[])]
        if eligible:
            if runtime is None or frame is None or capture is None:
                raise ValueError('registered_stage_requires_owned_production')
            _require_owned(runtime)
            # _produce_locked already checked the original bytes, fixed reader
            # and state/event before and after inference under the owner mutex.
            # Repeating that same algorithm does not add independent evidence.
            eligible=[name for name in eligible if e['fields'][name]['status']=='candidate'
                      and e['fields'][name]['value'] is not None]
    for name in eligible:
        if name in acceptance.get('fields',[]):e['fields'][name].update(status='verified',verified_by=VERIFIER_ID)
    return e

def _require_owned(runtime):
    from execution_owned_runtime import OwnedRuntime
    if type(runtime) is not OwnedRuntime or runtime.mode!='production':
        raise ValueError('original_production_owner_required')

def _source(runtime,frame,png):
    from support_native_overlap01 import verified_source_after_publication
    return verified_source_after_publication(runtime,frame,png)

def _fixed(reader):
    check_pins()
    if type(reader) is not CurrentT1Fields03 or reader.resources_sha256!=sha(MANIFEST):
        raise ValueError('fixed_T1_reader_required')

def _snapshot(runtime,frame,capture,*,after_processing=False):
    from alice_t1_vision import validate_owner_projection
    png,state=runtime._validated_frame(frame)
    event=deepcopy(runtime.event)
    validate_owner_projection(frame,capture)
    if capture['binding']!=binding_from_state(state):raise ValueError('exact_current_battle_binding_required')
    if event!=frame['runtime_event'] or event.get('layout_id')!='alice-t1-jp-16x9-v1':
        raise ValueError('original_T1_event_required')
    attachment=state.get('collector_binding')
    directory=Path(runtime.bridge.monitor_directory).resolve() if runtime.bridge.monitor_directory else None
    if not attachment or attachment['directory']!=str(directory) or not directory.is_dir():
        raise ValueError('existing_original_monitor_attachment_required')
    from plan_semantics import frame_max_age_ms
    now=runtime.session.clock();checked=deepcopy(capture)
    # The initial header remains strict. After synchronous recognition, this
    # still-owned call is current collector activity, not a younger screenshot.
    if after_processing:checked['lifecycle']['heartbeat_ms']=now['now_ms']
    review=inspect_envelope(dict(checked,schema_version='automata-observation-envelope-2',
        producer=dict(module='03',producer_id=VERSION,adapter_sha256=sha(__file__)),
        fields={k:dict(status='unknown',value=None,evidence=[],verified_by=None)
                for k in ENVELOPE_V2['properties']['fields']['properties']}),
        binding_from_state(state),attachment['identity'],now,required_fields=('scene',),max_age_ms=frame_max_age_ms(state['handoff']['plan']))
    if not review['fresh']:raise ValueError('original_header_rejected:'+','.join(review['blockers']))
    if (directory/'STOP').exists() or (directory/'result.json').exists():raise ValueError('collector_finished')
    return png,state,event,directory

def _produce_locked(runtime,frame,reader,*,capture,stage,operation_id=None):
    _require_owned(runtime);_fixed(reader)
    png,state,event,directory=_snapshot(runtime,frame,capture)
    source=_source(runtime,frame,png)
    generation=None
    if stage=='support':
        from execution_entry import vision_generation
        generation=vision_generation(runtime)
    packet=reader.analyze(frame['original_path'],frame_id=frame['frame_id'],stage=stage,
        roster=state['handoff']['plan']['party'],context=deepcopy(capture['binding']),
        actions=plan_actions(state['handoff']['plan']),plan=state['handoff']['plan'],list_generation=generation)
    if packet['status']=='unsupported':raise ValueError(packet['reason'])
    reader.join_original_continuity(runtime,frame,packet,operation_id)
    pixel=packet['diagnostics'].get('calibrated_pixel')
    if pixel is not None:
        # Original owner metadata, not optical text or caller verified flags.
        pixel['clock']=deepcopy(capture['clock'])
        pixel['lifecycle']=deepcopy(capture['lifecycle'])
        pixel['operation_id']=operation_id or state.get('pending_operation')
        pixel['source_domain']='original_owner_candidate_not_accepted'
    join_owned_events(runtime,frame,packet,capture=capture,stage=stage)
    # Recheck after inference. No archived timestamp is renewed; the header keeps
    # consumer_readable exactly because original verified_native_frame checks it.
    _,after,after_event,_=_snapshot(runtime,frame,capture,after_processing=True)
    if after!=state or after_event!=event:raise ValueError('context_changed_during_recognition')
    if stage=='support' and generation!=vision_generation(runtime):raise ValueError('entry_list_generation_changed_during_recognition')
    if any(packet['frame'][k]!=capture['frame'][k] for k in packet['frame']):
        raise ValueError('pixel_header_mismatch')
    envelope=dict(deepcopy(capture),schema_version='automata-observation-envelope-2',
        producer=dict(module='03',producer_id=VERSION,adapter_sha256=sha(__file__)),fields=deepcopy(packet['fields']))
    if any(f['status']=='verified' or f['verified_by'] is not None for f in envelope['fields'].values()):
        raise ValueError('producer_cannot_accept_fields')
    validate_shape(envelope,ENVELOPE_V2)
    return dict(envelope=envelope,packet=packet,source_proof=source,completed_clock=runtime.session.clock(),
        acceptance=False,device_dispatch=False,registry_changed=False),directory,state

def produce_owned(runtime,frame,reader,*,capture,stage,operation_id=None):
    """Return original envelope-2; requires ORIGINAL owner/header, never captures."""
    with runtime.session.mutex:
        result,_,_=_produce_locked(runtime,frame,reader,capture=capture,stage=stage,operation_id=operation_id)
        return result

def verify_owned(runtime,frame,reader,envelope,*,capture,stage,operation_id=None):
    """Fixed recomputation, not an acceptance flag. No caller verification input."""
    fresh=produce_owned(runtime,frame,reader,capture=capture,stage=stage,operation_id=operation_id)
    from observation_contract import ACCEPTED_VISUAL_SOURCES
    from execution_entry import vision_generation
    expected=verified_registered_fields(reader,frame['original_path'],fresh,runtime._check()['handoff']['plan'],
        vision_generation(runtime) if stage=='support' else None,ACCEPTED_VISUAL_SOURCES.get(VERSION,{}),
        runtime=runtime,frame=frame,capture=capture,operation_id=operation_id)
    if expected!=envelope:raise ValueError('publication_differs_from_fixed_pixels_or_context')
    verified=[k for k,v in envelope['fields'].items() if v['status']=='verified']
    return dict(verifier_id=VERIFIER_ID,recomputed=True,accepted=False,device_dispatch=False,
        fields=[k for k,v in envelope['fields'].items() if v['status']=='candidate'],
        verified_fields=verified,reason='registered_fields_recomputed_not_whole_frame_acceptance' if verified else
        'independent_field_acceptance_not_installed')

def publish_owned(runtime,frame,reader,*,capture,stage,operation_id=None):
    """Atomic candidate in EXISTING attached directory; no new attachment/thread.

    Does not accept a prebuilt publication or output directory. Original owner
    must already have performed any new-attempt rebind. An old monitor frame is
    never relabelled as a new frame, even in the same device session.
    """
    with runtime.session.mutex:
        result,directory,state=_produce_locked(runtime,frame,reader,capture=capture,stage=stage,operation_id=operation_id)
        # Record synchronous producer activity without changing frame clocks.
        # Support still performs its existing row-qualification reread below.
        capture=deepcopy(capture)
        capture['lifecycle']['heartbeat_ms']=runtime.session.clock()['now_ms']
        result['envelope']['lifecycle']=deepcopy(capture['lifecycle'])
        pixel=result['packet']['diagnostics'].get('calibrated_pixel')
        if pixel is not None:pixel['lifecycle']=deepcopy(capture['lifecycle'])
        from observation_contract import ACCEPTED_VISUAL_SOURCES
        from execution_entry import vision_generation
        e=verified_registered_fields(reader,frame['original_path'],result,state['handoff']['plan'],
            vision_generation(runtime) if stage=='support' else None,ACCEPTED_VISUAL_SOURCES.get(VERSION,{}),
            runtime=runtime,frame=frame,capture=capture,operation_id=operation_id)
        # The same synchronous publisher has completed field registration.
        # Record that real activity without renewing the original frame clock.
        # Do this before watermark checks so a duplicate cannot be restamped.
        capture=deepcopy(capture)
        capture['lifecycle']['heartbeat_ms']=runtime.session.clock()['now_ms']
        e['lifecycle']=deepcopy(capture['lifecycle'])
        pixel=result['packet']['diagnostics'].get('calibrated_pixel')
        if pixel is not None:pixel['lifecycle']=deepcopy(e['lifecycle'])
        result['envelope']=e
        destination=directory/'observation.json'
        for path in (destination,directory/'latest.json'):
            if path.exists() and path.resolve().parent!=directory:raise ValueError('publication_symlink_forbidden')
        prior=destination if destination.exists() else directory/'latest.json'
        if prior.exists():
            from monitor_reader import bounded_read,load_json
            old=load_json(bounded_read(prior,2*1024*1024));validate_shape(old,ENVELOPE_V2)
            # A changed context requires a NEW frame; never re-stamp the old PNG.
            _,watermark,_=check_watermark(old,None)
            errors,_,_=check_watermark(e,watermark)
            if errors:raise ValueError('old_publication:'+','.join(errors))
            if old['binding']['session_id']!=e['binding']['session_id']:
                raise ValueError('monitor_session_reset_requires_original_owner')
        previous=state.get('collector_watermark')
        errors,_,_=check_watermark(e,previous)
        if errors:raise ValueError('original_watermark:'+','.join(errors))
        name=e['frame']['relative_path'];sample=directory/name
        if sample.resolve().parent!=directory or sample.name!=name:raise ValueError('sample_path_invalid')
        raw=Path(frame['original_path']).read_bytes()
        if hashlib.sha256(raw).hexdigest()!=e['frame']['sha256']:raise ValueError('pixels_changed_before_publish')
        if sample.exists() and sample.read_bytes()!=raw:raise ValueError('sample_name_conflict')
        # Exclusive sample creation. No old sample/STOP/Store is overwritten.
        if not sample.exists():
            with sample.open('xb') as stream:stream.write(raw)
        _,after,_,_=_snapshot(runtime,frame,capture)
        if after!=state:raise ValueError('context_changed_before_publish')
        encoded=json.dumps(e,ensure_ascii=False,allow_nan=False,indent=2).encode('utf8')
        if len(encoded)>2*1024*1024:raise ValueError('publication_too_large')
        temp=directory/('.candidate-'+e['frame']['sha256']+'.tmp')
        with temp.open('xb') as stream:stream.write(encoded)
        os.replace(temp,destination)
        return dict(result,publication_path=str(destination),publication_sha256=sha(destination))

def registration_candidate():
    """Review artifact only. Not a usable acceptance entry or registry mutation."""
    return dict(producer_id=VERSION,adapter_sha256=sha(__file__),resource_manifest_sha256=sha(MANIFEST),
        verifier_id=VERIFIER_ID,verifier_function='current_t1_adapter03.verify_owned',
        candidate_fields=['scene','battle_context','party_slots','cards','skills','controls','support_list','enemy',
            'mystic_code','previous_step_effect','target_effects','attack_result','selected_entities','selected_members','effects','hp','np',
            'support_tracks','critical_observation','completion_observation','quest_identity','observed_used_skills','cooldowns','recovery_complete',
            'np_cards','card_selection','special_options','option_effects','input_profile'],
        excluded_fields=[],
        partial_fields={'enemy':'Boss_requires_original_temporal_pixel_proof','support_list':'same_row_values_no_selectability_or_track',
            'attack_result':'no_local_close_observation_conversion_without_per_hit_window_acceptance'},
        calibrated_unaccepted_fields=['hp','np','effects','selected_members'],
        temporal_candidate_helpers='current_t1_events01.join_owned_events; original journal candidates, no source acceptance',
        acceptance_evidence_sha256=None,registration_eligible=False,
        reasons=['native_field_positive_negative_acceptance_incomplete','card_selectability_unknown',
                 'new_producer_pins_require_01_integration_and_04_field_acceptance'],accepted=False)
