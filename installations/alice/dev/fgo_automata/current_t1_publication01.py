"""Synchronous producer wiring on the existing owner; no capture or acceptance."""
from copy import deepcopy
import hashlib,json
from pathlib import Path
from execution_native import require
from native_observation import binding_from_state

VERSION='current-t1-publication01-20261105-6'
APP=Path(__file__).resolve().parent
PINS={'current_t1_fields03.py': '50b6ba5e0765949ec0e05f61657553238499c4d4b38282ed28efd384075c5852', 'current_t1_adapter03.py': 'fa4dd2520f0a8d090c9961b7fe9a70f12291cbdbca76acd41e48e495e4452c2c', 'current_t1_card_components03.py': '30da281496ea93f7a72c2a60ba570b824a8988a428ce5c632476fe436f9c4420', 'recognition/current_t1_fields03/manifest.json': 'cbb7c953fe2a0d4ad607562fc78fb5a8a62618aa95fba916dd14877d3e1970d6'}


def requires_strict_results(plan):
    turns=plan['turns']
    scope=plan['execution_scope']
    return any(t['result_requirements'].get('require_break') and all(
        len(g['attack_sequence'])==3 and all(c.get('card_kind')=='normal' and c.get('require_critical') is True
        for c in g['attack_sequence']) for g in t['groups']) and t['groups']
        for t in turns[scope['first_turn']-1:scope['last_turn']])


def reader(runtime):
    require(all(hashlib.sha256((APP/p).read_bytes()).hexdigest()==v for p,v in PINS.items()),
        'current_T1_fixed_producer_changed')
    if not getattr(runtime,'_current_t1_reader',None):
        from current_t1_fields03 import CurrentT1Fields03
        runtime._current_t1_reader=CurrentT1Fields03(damage=requires_strict_results(runtime._check()['handoff']['plan']))
    return runtime._current_t1_reader


def close(runtime):
    item=getattr(runtime,'_current_t1_reader',None)
    if item:item.close();runtime._current_t1_reader=None


def _header(runtime,frame,state):
    attachment=state.get('collector_binding')
    require(attachment and runtime.bridge.monitor_directory and
        attachment['directory']==str(Path(runtime.bridge.monitor_directory).resolve()),
        'current_T1_existing_monitor_required')
    ident=attachment['identity']
    require(ident['device_session_id']==runtime.session.session_id and ident['generation']==runtime.generation,
        'current_T1_collector_owner_changed')
    # Same collector identity is not a new battle identity. bind_monitor is
    # idempotent; the envelope ALWAYS takes the current Store context below.
    if not state.get('pending_operation'):runtime.bridge.bind_monitor(deepcopy(ident))
    require(runtime._check()==state,'current_T1_attachment_changed_during_publication')
    with runtime.bridge.store.connect() as db:
        rows=[json.loads(r[0]) for r in db.execute("SELECT body FROM events WHERE body LIKE '%owned_runtime_attached%' ORDER BY seq DESC")]
    attached=next((r for r in rows if r.get('event')=='owned_runtime_attached' and r.get('owner')==runtime.session.lease.owner),None)
    require(attached is not None,'current_T1_owner_start_receipt_required')
    start=attached['clock'];captured=frame['capture_started'];published=frame['consumer_readable'];now=runtime.session.clock()
    require(all(start[k]==captured[k]==now[k] for k in ('host_id','boot_id','domain_id','unit')) and
        start['now_ms']<=captured['now_ms'],'current_T1_lifecycle_clock_changed')
    return dict(binding=binding_from_state(state),
        clock=dict(**{k:captured[k] for k in ('host_id','boot_id','domain_id','source','unit')},
            captured_ms=captured['now_ms'],published_ms=published['now_ms'],unix_ms=captured['unix_ms']),
        lifecycle=dict(ident,status='running',started_ms=start['now_ms'],heartbeat_ms=now['now_ms'],ended_ms=None),
        frame=dict(frame_id=frame['frame_id'],sequence=frame['capture_generation'],sha256=frame['sha256'],
            relative_path=frame['frame_id']+'.png',width=frame['resolution'][0],height=frame['resolution'][1],
            evidence_kind='synthetic_test_double' if frame['source']=='synthetic_test_double' else 'real_capture'))


def route(runtime,state,*,entry=False):
    """Processing intent from original operations, never a claim about pixels.

    Only inspect_cards may supply the inspect continuity ID. Restore and swap
    keep their own operation in the original context and evidence diagnostics.
    """
    opid=state.get('pending_operation')
    op=runtime.bridge.get_operation(opid) if opid else None
    recovery=state.get('t1_recovery') or {}
    if (op and op['action']['kind']=='restore') or (recovery.get('failure') and not recovery.get('commit')):
        return 'recovery',None
    if entry:
        session=getattr(runtime,'entry_session',None)
        e=session.state if session else {}
        pending=e.get('pending') or {}
        if pending.get('dispatch_state')=='awaiting_effect':
            scene=pending.get('after_scene')
            stages={'support_list':'support','support_details':'support',
                'team_confirmation':'team','team_formation_configuration':'formation',
                'team_master_equipment_details':'master_detail','battle_command':'battle'}
            if scene in stages:return stages[scene],None
        phases={'support':'support','details':'support','team':'team','verify_start':'battle'}
        if e.get('phase') in phases:return phases[e['phase']],None
        if e.get('phase')=='team_preparation':
            # The original bound event selects a reader, never supplies scene truth.
            scene=e.get('preparation_scene') or (runtime.event or {}).get('scene')
            if scene=='team_master_equipment_details':return 'master_detail',None
            if scene=='team_formation_configuration':return 'formation',None
        # No original list generation yet: Support reader emits diagnostic only.
        if session is None:return 'support',None
        return None,None
    if not op and (state.get('battle_continuation_checkpoint') or {}).get('remaining_attack'):
        return 'inspect',None
    if not op and (state.get('battle_continuation_checkpoint') or {}).get('remaining_target') and state['cursor']==2:
        return 'target',None
    if not op and (state.get('battle_continuation_checkpoint') or {}).get('remaining_option') and state['cursor']==5:
        return 'skill',None
    if not op and (state.get('battle_continuation_checkpoint') or {}).get('remaining_master_close') and state['cursor']==6:
        return 'skill',None
    if not op and (state.get('battle_continuation_checkpoint') or {}).get('remaining_master') and state['cursor']==6:
        return 'skill',None
    if op:
        kind=op['action']['kind'];steps=op.get('native_steps',[]);roles=op.get('native_route',[])
        role=roles[len(steps)] if len(steps)<len(roles) else None
        if kind=='inspect_cards':return 'inspect',opid
        if kind=='swap':return 'swap',None
        if kind=='attack':return ('result' if op['status']=='returned' else 'inspect'),None
        if role=='target':return 'target',None
        if kind in ('skill','sl_skill'):return 'skill',None
    return 'battle',None


def publish(runtime,frame,*,entry=False):
    """Fixed03 candidate -> original publication -> original monitor consumer.

    Entry navigation already has an intent event with no battle entities.
    Publishing its current frame BEFORE entry verification breaks the event /
    publication dependency cycle. After commit, a NEW capture uses new context.
    No verified status, accepted registry entry or new device is manufactured.
    """
    from current_t1_adapter03 import publish_owned,verify_owned
    from monitor_reader import bounded_read,load_json,read_monitor
    with runtime.session.mutex:
        _,state=runtime._validated_frame(frame)
        require(runtime.mode=='production','current_T1_publication_requires_production_owner')
        if not state.get('collector_binding') or not runtime.bridge.monitor_directory:
            return dict(status='blocked',reason='native_collector_directory_unbound',published=False)
        stage,inspection=route(runtime,state,entry=entry)
        if stage is None:
            return dict(status='blocked',reason='current_T1_entry_reader_route_unsupported',published=False)
        vision=reader(runtime);header=_header(runtime,frame,state)
        path=Path(runtime.bridge.monitor_directory)/'observation.json'
        prior=load_json(bounded_read(path,2*1024*1024)) if path.exists() else None
        duplicate=bool(prior and prior.get('frame',{}).get('frame_id')==frame['frame_id'])
        if duplicate:
            require(prior['binding']==header['binding'] and prior['frame']==header['frame'],
                'current_T1_duplicate_context_changed')
            saved={k:deepcopy(prior[k]) for k in ('binding','clock','lifecycle','frame')}
            verify_owned(runtime,frame,vision,prior,capture=saved,stage=stage,operation_id=inspection)
            publication_sha=hashlib.sha256(path.read_bytes()).hexdigest()
        else:
            result=publish_owned(runtime,frame,vision,capture=header,stage=stage,operation_id=inspection)
            publication_sha=result['publication_sha256']
        _,current=runtime._validated_frame(frame)
        from plan_semantics import frame_max_age_ms
        # Candidate acceptance is an independent original registry decision.
        review=read_monitor(runtime.bridge.monitor_directory,binding_from_state(current),
            state['collector_binding']['identity'],state.get('collector_watermark'),runtime.session.clock(),
            required_fields=['scene'] if entry else ['scene','battle_context','party_slots'],max_age_ms=frame_max_age_ms(current['handoff']['plan']))
        verified_names=[name for name,item in review['field_review'].items() if item['status']=='verified']
        receipt=dict(version=VERSION,status='published_verified_fields' if verified_names else 'published_candidate',published=True,stage=stage,
            route_is_intent_not_scene=True,inspect_operation_id=inspection,
            frame_id=frame['frame_id'],publication_sha256=publication_sha,duplicate=duplicate,
            binding=header['binding'],fresh=review['fresh'],verified_for_execution=review['verified_for_execution'],
            field_review=review['field_review'],verified_fields=verified_names,blockers=review['blockers'],device_dispatch=False)
        # Retain actual candidate pixels/ROI/algorithm evidence next to original
        # operation references. No restore/swap ID is sent as inspect continuity,
        # and no dictionary assembled here is an accepted temporal effect.
        pending=state.get('pending_operation');recovery=state.get('t1_recovery') or {}
        refs={k:v for k,v in dict(pending_operation=pending,attack_id=recovery.get('attack_id'),
            restore_id=recovery.get('restore_id')).items() if v}
        receipt['operation_refs']=refs
        receipt['original_operation_sha256']={k:hashlib.sha256(json.dumps(runtime.bridge.get_operation(v),
            sort_keys=True,allow_nan=False).encode()).hexdigest() for k,v in refs.items()}
        # Do not mutate state_version while this frame is being consumed.
        if not duplicate:
            runtime._journal('current_T1_candidate_published',receipt=receipt,
                candidate_packet=result['packet'],candidate_envelope=result['envelope'],
                source_proof=result['source_proof'],verified_fields=verified_names,acceptance=False)
        return receipt
