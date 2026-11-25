"""Read-only review of an original initial or post-eight basic card inspection.

This commits that operation through the original effect function. It does not
attach an executor, accept a monitor producer, renew an intent, or remove STOP.
"""
from copy import deepcopy
from types import SimpleNamespace
from execution_native import require, BIND
from execution_pages import digest, current_cards, bind_card_entities
from execution_entry_reconcile import current_frame
from execution_timing import CLOCK
from native_observation import binding_from_state

SCHEMA='automata-inspect-poststate-readonly-1'
_READER=None


def load_reader():
    global _READER
    from current_t1_fields03 import CurrentT1Fields03
    from current_t1_adapter03 import _fixed
    if _READER is None:
        _READER=CurrentT1Fields03(damage=False)
        for name in ('battle','calibrated_pixels','basic_battle_pixels','np_digits','native_command_cards','native_np_cards','target_faces','settlement_pixels'):
            _READER._reader(name)
    _fixed(_READER)
    return _READER


def original(bridge,state=None,*,new_request=False):
    with bridge.store.connect() as db:
        s=state or bridge.store.state(db);bridge._check_plan(s)
        op=bridge.store.operation(db,operation_id=s.get('pending_operation')) if s.get('pending_operation') else None
        events=[__import__('json').loads(r[0]) for r in db.execute('SELECT body FROM events ORDER BY seq')]
    require(bridge.store.stop_file.exists() and s['phase']=='stopped','inspect_review_stopped_parent_required')
    from execution_plan import _turn
    turn=_turn(s);actions=turn['regular_actions']
    initial=s['cursor']==0 and not s['used_actions']
    post_eight=(s['handoff']['plan']['plan_id']=='bbc-basic-np-np-q-20261105' and
        s['turn_index']==0 and s['wave']==s['turn']==1 and not turn['sl_actions'] and
        len(actions)==8 and all(a['kind']=='skill' for a in actions) and
        s['cursor']==8 and s['used_actions']==[a['action_id'] for a in actions])
    six=new_request and initial and len(s['handoff']['plan']['party'])==6
    require(((initial or post_eight) and len(s['handoff']['plan']['party'])==3 or six) and
        not s.get('t1_recovery') and not s.get('owned_runtime',{}).get('pending'),
        'inspect_review_initial_or_post_eight_basic_boundary_required')
    require(op and op['action']['kind']=='inspect_cards' and op['status']=='returned' and
        not op.get('native_v2_commit') and op.get('native_route')==['inspect_cards'] and
        len(op.get('native_steps',[]))==1,'inspect_review_original_returned_open_required')
    step=op['native_steps'][0];pre=op.get('pre_observation') or {}
    require(step['role']=='inspect_cards' and step['status']=='returned' and
        type(step.get('returned_ms')) in (int,float) and step['frame_id']==pre.get('frame_id') and
        pre.get('scene')=='battle_attack_marker' and pre.get('field_evidence',{}).get('party_slots')==pre.get('frame_id') and
        all(op['context'].get(k)==s.get(k) for k in BIND),'inspect_review_original_context_or_party_changed')
    dispatched=[e for e in events if e.get('event')=='native_v2_dispatched']
    returned=[e for e in events if e.get('event')=='native_v2_returned' and e.get('operation_id')==op['operation_id']]
    require(dispatched and dispatched[-1]['operation_id']==op['operation_id'] and
        dispatched[-1]['step']['step_id']==step['step_id'] and len(returned)==1 and returned[0]['step']==step,
        'inspect_review_original_return_journal_required')
    if new_request:
        sent=[e for e in dispatched if e.get('operation_id')==op['operation_id']]
        require(len(sent)==1 and events.index(sent[0])<events.index(returned[0]) and
                sent[0]['step'].get('dispatched_ms')==step.get('dispatched_ms') and
                returned[0].get('effect_confirmed') is False,'inspect_review_unique_ordered_dispatch_return_required')
    if six:
        from alice_inspect_post_source01 import six_source
        six_source(bridge,s,op)
    return deepcopy(op),deepcopy(pre['owned_frame'])


def request(service,task_id,request_id,operation_id,expected_operation_sha256,operator,authorization_ref):
    from store import Store
    require(all(isinstance(v,str) and v.strip() for v in
        (request_id,operation_id,expected_operation_sha256,operator,authorization_ref)),
        'explicit_inspect_review_reference_required')
    with Store(service.directory/'session-host').owner():
        service._require_released_entry_owner(task_id);bridge=service._bridge(task_id)
        with bridge.store.owner(),bridge.store.transaction() as db:
            s=bridge.store.state(db);rows=s.setdefault('inspect_effect_requests',{})
            if request_id in rows:
                old=rows[request_id]
                require(all(old[k]==v for k,v in dict(operation_id=operation_id,operation_sha256=expected_operation_sha256,
                    operator=operator,authorization_ref=authorization_ref).items()),'inspect_review_request_conflict')
                return deepcopy(old)
            op,_=original(bridge,s,new_request=True)
            require(op['operation_id']==operation_id and digest(op)==expected_operation_sha256,'inspect_review_operation_changed')
            value=dict(request_id=request_id,task_id=task_id,operation_id=operation_id,operation_sha256=digest(op),
                original_operation=op,operator=operator,authorization_ref=authorization_ref)
            if len(s['handoff']['plan']['party'])==6:
                from alice_inspect_post_source01 import check_task_binding,released_owner,stop_identity
                check_task_binding(service,task_id,s)
                value.update(original_owner_release=released_owner(service,task_id),parent_stop=stop_identity(bridge))
            rows[request_id]=value;bridge.store.save(db,s)
            bridge.store.event(db,'inspect_effect_review_requested',request=value)
            return deepcopy(value)


def get_request(bridge,request_id):
    with bridge.store.connect() as db:s=bridge.store.state(db)
    value=s.get('inspect_effect_requests',{}).get(request_id)
    require(value is not None,'inspect_review_request_missing')
    return deepcopy(value)


def read_packet(bridge,session,raw,s,op):
    reader=load_reader();plan=s['handoff']['plan']
    from current_t1_fields03 import plan_actions
    packet=reader.analyze(raw['original_path'],frame_id=raw['frame_id'],stage='inspect',roster=plan['party'],
        context=binding_from_state(s),actions=plan_actions(plan),plan=plan)
    # The fixed join reads the real original returned operation, not plan slots.
    holder=SimpleNamespace(bridge=bridge,session=session,entry_session=None,_check=lambda:deepcopy(s))
    reader.join_original_continuity(holder,raw,packet,op['operation_id'])
    return packet


def effect_frame(s,op,raw,packet,session):
    require(packet['frame']['frame_id']==raw['frame_id'] and packet['frame']['sha256']==raw['sha256'],
        'inspect_review_pixel_frame_changed')
    required=('scene','battle_context','party_slots','cards','card_selection','np')
    # At post-eight the visible NP buttons are part of the charged hand. Keep
    # their actual values; a charge number is not a selectable button.
    np_row=packet['fields'].get('np_cards') or {}
    if s['cursor']==8 or (np_row.get('status')=='candidate' and np_row.get('value') is not None):
        required+=('np_cards',)
    values={}
    for name in required:
        row=packet['fields'].get(name) or {}
        require(row.get('status')=='candidate' and row.get('value') is not None and row.get('evidence') and
            all(e.get('frame_id')==raw['frame_id'] and e.get('frame_sha256')==raw['sha256'] for e in row['evidence']),
            'inspect_review_current_field_unknown:'+name)
        values[name]=deepcopy(row['value'])
    require(values['scene']=='battle_cards' and values['battle_context']==dict(wave=s['wave'],turn=s['turn']) and
        values['party_slots']==op['pre_observation']['party_slots'],'inspect_review_current_battle_changed')
    require(values['card_selection']==[],'inspect_review_hand_selected_or_unknown')
    stamp=raw['capture_started'];owned=dict(deepcopy(raw),owner=deepcopy(session.lease.owner),
        runtime_event=deepcopy(op['runtime_event']))
    clock={k:stamp.get(k) for k in ('host_id','boot_id','domain_id','source','unit')}
    clock.update(captured_ms=stamp['now_ms'],published_ms=raw['published']['now_ms'])
    frame=dict(values,schema_version='automata-native-observation-2',source='fixed_readonly_inspect_effect',
        operation_id=op['operation_id'],binding=binding_from_state(s),clock=clock,frame_id=raw['frame_id'],
        resolution=raw['resolution'],owned_frame=owned,selected_entities=[],
        front={m:p for m,p in values['party_slots'].items() if p<=3},
        field_evidence={k:raw['frame_id'] for k in required+('selected_entities',)},
        card_evidence_frame=raw['frame_id'],np_evidence_frame=raw['frame_id'])
    # The original 01 binder allocates entities only after the five current
    # identities/colors/availability have passed this explicit effect review.
    for k in BIND:frame[k]=s[k]
    for card in frame['cards']:card['entity_id']=None
    frame=bind_card_entities(frame);current_cards(frame)
    return frame


def review_and_commit(bridge,session,raw,request_id,expires,*,fixture_reader=None):
    from execution_native_v2 import commit_effect
    from plan_semantics import frame_max_age_ms
    with session.mutex,bridge.store.owner(),bridge.store.transaction() as db:
        s=bridge.store.state(db);request=get_request(bridge,request_id);op,expected=original(bridge,s)
        require(op==request['original_operation'],'inspect_review_original_operation_changed')
        limit=frame_max_age_ms(s['handoff']['plan'])
        validate=lambda frame:current_frame(session,frame,expected,max_age_ms=limit)
        now,live=validate(raw)
        require(s['mode']==('supervised_trial' if live else 'offline_fake_only'),'inspect_review_evidence_mode_mismatch')
        require(all(expires[k]==now[k] for k in CLOCK) and
            now['now_ms']<expires['now_ms'] and raw['capture_started']['now_ms']>op['native_steps'][0]['returned_ms'],
            'inspect_review_window_or_order_changed')
        if live:
            require(fixture_reader is None,'fixture_reader_forbidden_on_device')
            packet=read_packet(bridge,session,raw,s,op)
        else:
            require(callable(fixture_reader),'explicit_offline_inspect_reader_required')
            packet=fixture_reader(bridge,session,raw,s,op)
        frame=effect_frame(s,op,raw,packet,session);validate(raw)
        saved={k:deepcopy(s.get(k)) for k in ('phase','reason','pause_requested')}
        def validate_effect_source(owned):
            require(owned==frame['owned_frame'],'inspect_review_effect_source_changed')
            return validate(raw)
        runtime=SimpleNamespace(session=session,validate_frame=validate_effect_source)
        # The existing effect function computes the actual card-policy verdict
        # and snapshot. Only its resumable phase is retained in the receipt;
        # this historical task remains stopped with its original reason.
        s.update(phase='regular',pause_requested=False)
        receipt=commit_effect(db,SimpleNamespace(bridge=bridge),runtime,s,op,frame)
        s.update(saved)
        result=dict(status='inspect_effect_committed',request_id=request_id,operation_id=op['operation_id'],
            frame_id=raw['frame_id'],receipt=receipt,evidence_kind='real_capture' if live else 'synthetic_test_double',
            packet=packet,old_STOP_preserved=True,registry_acceptance_changed=False,input_granted=False)
        s.setdefault('inspect_effect_reviews',{})[request_id]=result
        bridge.store.save(db,s);bridge.store.event(db,'inspect_effect_reconciled',review=result)
        return deepcopy(result)
