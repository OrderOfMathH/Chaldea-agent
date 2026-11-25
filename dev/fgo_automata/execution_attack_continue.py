"""Original returned NP prefix, current ordinal proof, then only remaining cards.

The old operation and its deadline remain historical. Each explicitly authorized
child owns its own remaining inputs. Old entity IDs are never current-owner IDs.
"""
from copy import deepcopy
import json
from execution_native import require,BIND
from execution_pages import digest,current_cards
from execution_entry_reconcile import current_frame
from execution_timing import CLOCK
from execution_inspect_reconcile import load_reader,read_packet

SCHEMA='automata-attack-prefix-poststate-readonly-1'
ROUTE=['card_1','card_2','card_3']
FIELDS=('scene','battle_context','party_slots','cards','np_cards','card_selection','np')


def semantic(binding):return {k:binding[k] for k in ('kind','owner','slot')}


def prefix(operation):
    proof=operation.get('attack_continuation')
    if not proof:return []
    old=proof['original_operation'];prior=card_bindings(old)
    mapped=operation.get('attack_prefix_bindings') or []
    require(proof.get('review_id') and proof.get('parent_task_id') and operation['action']==old['action'] and
        operation['context']==old['context'] and operation.get('native_route')==ROUTE[len(prior):] and
        [semantic(c) for c in mapped]==[semantic(c) for c in prior] and
        len(mapped) in (1,2) and all(c.get('entity_id') for c in mapped),
        'attack_prefix_source_or_mapping_changed')
    page(proof['reviewed_frame'],old,entities=False)
    return deepcopy(mapped)


def card_bindings(operation):
    return prefix(operation)+[deepcopy(s['binding']) for s in operation.get('native_steps',[]) if s['role'].startswith('card_')]


def original(bridge,state=None):
    from execution_plan import _turn
    with bridge.store.connect() as db:
        s=state or bridge.store.state(db);bridge._check_plan(s)
        op=bridge.store.operation(db,operation_id=s.get('pending_operation')) if s.get('pending_operation') else None
        events=[json.loads(r[0]) for r in db.execute('SELECT body FROM events ORDER BY seq')]
    actions=_turn(s)['regular_actions']
    require(bridge.store.stop_file.exists() and s['phase']=='stopped' and
        s['handoff']['plan']['plan_id']=='bbc-basic-np-np-q-20261105' and s['cursor']==8 and
        s['used_actions']==[a['action_id'] for a in actions] and s['wave']==s['turn']==1 and
        not (s.get('owned_runtime') or {}).get('pending'), 'attack_prefix_stopped_eight_skill_boundary_required')
    require(op and op['action']['kind']=='attack' and op['status']=='dispatched' and not op.get('native_v2_commit') and
        op.get('attack_origin_scene')=='battle_cards' and op.get('attack_inspection_id') and
        all(op['context'].get(k)==s.get(k) for k in BIND),'attack_prefix_original_attack_required')
    group=next((g for g in _turn(s)['groups'] if g['group_id']==op['action']['group_id']),None)
    intents=[e for e in events if e.get('event')=='native_v2_intent' and e.get('operation_id')==op['operation_id']]
    require(group and op['action']['semantic']==group['attack_sequence'] and len(intents)==1 and
        intents[0]['action']==op['action'],'attack_prefix_original_group_changed')
    inherited=prefix(op);steps=op.get('native_steps') or [];bindings=card_bindings(op)
    require(len(bindings) in (1,2) and steps and op['native_route']==ROUTE[len(inherited):] and
        [x['role'] for x in steps]==op['native_route'][:len(steps)] and
        [semantic(b) for b in bindings]==[dict(kind='np',owner='member1',slot=1),dict(kind='np',owner='member3',slot=3)][:len(bindings)],
        'attack_prefix_returned_np_order_required')
    pre=op['pre_observation'];prior=pre['clock']['captured_ms']
    for step in steps:
        require(step['status']=='returned' and
            (step.get('receipt',{}).get('actual_device_dispatch') is True or
             s['mode']=='offline_fake_only' and step.get('receipt',{}).get('actual_device_dispatch') is False) and
            prior<=step['dispatched_ms']<=step['returned_ms']<=op['native_timing']['deadline_ms'],
            'attack_prefix_returned_receipt_required')
        prior=step['returned_ms']
    returned=[e['step'] for e in events if e.get('event')=='native_v2_returned' and e.get('operation_id')==op['operation_id']]
    require(returned==steps and steps[0]['frame_id']==pre['frame_id'] and
        pre['field_evidence'].get('party_slots')==pre['frame_id'],'attack_prefix_original_journal_or_party_changed')
    return deepcopy(op),deepcopy(pre['owned_frame'])


def page(frame,old,*,entities=True):
    """Complete current hand plus exact ordered prefix; no timing inference."""
    fid=frame['frame_id'];pre=old['pre_observation'];expected=[semantic(c) for c in card_bindings(old)]
    require(frame.get('scene')=='battle_cards' and frame.get('party_slots')==pre['party_slots'] and
        frame.get('battle_context')==dict(wave=old['context']['wave'],turn=old['context']['turn']) and
        all(frame.get('field_evidence',{}).get(k)==fid for k in FIELDS),'attack_prefix_current_fields_required')
    return current_hand(frame,old,entities=entities)


def current_hand(frame,old,*,entities=True):
    fid=frame['frame_id'];pre=old['pre_observation'];expected=[semantic(c) for c in card_bindings(old)]
    current_cards(frame,require_entities=entities)
    require([(c['slot'],c['owner'],c['color']) for c in frame['cards']]==
        [(c['slot'],c['owner'],c['color']) for c in pre['cards']], 'attack_prefix_current_hand_changed')
    np=frame.get('np_cards') or {};party=pre['party_slots']
    hidden=set(party)-set(np);charges=frame.get('np') or {}
    require(set(np)<=set(party) and {c['owner'] for c in expected}<=set(np) and
        all(type(charges.get(m)) is int and 0<=charges[m]<100 for m in hidden) and
        all(b.get('owner')==m and b.get('slot')==party[m] and
        b.get('frame_id')==fid and type(b.get('selectable')) is bool for m,b in np.items()),
        'attack_prefix_current_np_buttons_required')
    selection=frame.get('card_selection')
    if selection is None and entities:
        by_id={c['entity_id']:dict(kind='normal',owner=c['owner'],slot=c['slot']) for c in frame['cards']}
        by_id.update({c['entity_id']:dict(kind='np',owner=c['owner'],slot=c['slot']) for c in np.values()})
        selection=[by_id.get(e) for e in frame.get('selected_entities',[])]
    require(selection==expected,'attack_prefix_current_order_changed_or_unknown')
    mapped=[dict(e,entity_id=np[e['owner']].get('entity_id')) for e in expected]
    if entities:
        require(all(c['entity_id'] for c in mapped) and len({c['entity_id'] for c in mapped})==len(mapped) and
            frame.get('selected_entities')==[c['entity_id'] for c in mapped], 'attack_prefix_current_entities_changed')
    return mapped


def packet_frame(s,op,raw,packet):
    require(all(packet['frame'].get(k)==raw[k] for k in ('frame_id','sha256')),'attack_prefix_pixel_frame_changed')
    values={}
    for key in FIELDS:
        row=packet['fields'].get(key) or {}
        require(row.get('status')=='candidate' and row.get('value') is not None and row.get('evidence') and
            all(e.get('frame_id')==raw['frame_id'] and e.get('frame_sha256')==raw['sha256'] for e in row['evidence']),
            'attack_prefix_current_field_unknown:'+key)
        values[key]=deepcopy(row['value'])
    f=dict(values,frame_id=raw['frame_id'],field_evidence={k:raw['frame_id'] for k in FIELDS},
        card_evidence_frame=raw['frame_id'],front={m:p for m,p in values['party_slots'].items() if p<=3})
    page(f,op,entities=False);return f


def request(service,task_id,request_id,operation_id,expected_operation_sha256,operator,authorization_ref):
    from store import Store
    require(all(isinstance(v,str) and v.strip() for v in
        (request_id,operation_id,expected_operation_sha256,operator,authorization_ref)),'explicit_attack_prefix_review_required')
    with Store(service.directory/'session-host').owner():
        service._require_released_entry_owner(task_id);bridge=service._bridge(task_id)
        with bridge.store.owner(),bridge.store.transaction() as db:
            s=bridge.store.state(db);rows=s.setdefault('attack_prefix_requests',{})
            op,_=original(bridge,s)
            require(op['operation_id']==operation_id and digest(op)==expected_operation_sha256,'attack_prefix_operation_changed')
            value=dict(request_id=request_id,task_id=task_id,operation_id=operation_id,original_operation=op,
                operation_sha256=digest(op),operator=operator,authorization_ref=authorization_ref)
            if request_id in rows:
                require(rows[request_id]==value,'attack_prefix_request_conflict');return deepcopy(value)
            rows[request_id]=value;bridge.store.save(db,s);bridge.store.event(db,'attack_prefix_review_requested',request=value)
            return deepcopy(value)


def get_request(bridge,request_id):
    with bridge.store.connect() as db:s=bridge.store.state(db)
    value=s.get('attack_prefix_requests',{}).get(request_id)
    require(value is not None,'attack_prefix_request_missing');return deepcopy(value)


def review_and_commit(bridge,session,raw,request_id,expires,*,fixture_reader=None):
    from execution_battle_continue import PROGRESS
    from plan_semantics import frame_max_age_ms
    with session.mutex,bridge.store.owner(),bridge.store.transaction() as db:
        s=bridge.store.state(db);req=get_request(bridge,request_id);op,expected=original(bridge,s)
        require(op==req['original_operation'],'attack_prefix_review_operation_changed')
        validate=lambda:current_frame(session,raw,expected,max_age_ms=frame_max_age_ms(s['handoff']['plan']))
        now,live=validate()
        require(s['mode']==('supervised_trial' if live else 'offline_fake_only'),'attack_prefix_evidence_mode_changed')
        require(all(expires[k]==now[k] for k in CLOCK) and now['now_ms']<expires['now_ms'] and
            raw['capture_started']['now_ms']>op['native_steps'][-1]['returned_ms'],'attack_prefix_window_or_order_changed')
        if live:
            require(fixture_reader is None,'fixture_reader_forbidden_on_device');packet=read_packet(bridge,session,raw,s,op)
        else:
            require(callable(fixture_reader),'explicit_offline_attack_prefix_reader_required');packet=fixture_reader(bridge,session,raw,s,op)
        frame=packet_frame(s,op,raw,packet);validate()
        result=dict(status='attack_prefix_verified',request_id=request_id,operation_id=op['operation_id'],
            original_operation=op,frame=frame,raw_frame=deepcopy(raw),read_owner=deepcopy(session.lease.owner),
            progress={k:deepcopy(s.get(k)) for k in PROGRESS},old_deadline_expired=now['now_ms']>op['native_timing']['deadline_ms'],
            evidence_kind='real_capture' if live else 'synthetic_test_double',effect_committed=False,input_granted=False,old_STOP_preserved=True)
        s['attack_prefix_review']=result;bridge.store.save(db,s);bridge.store.event(db,'attack_prefix_reviewed',review=result)
        return deepcopy(result)


def checkpoint(bridge,s,operations):
    from execution_battle_continue import KIND,PROGRESS
    op,_=original(bridge,s);review=s['attack_prefix_review'];raw=review['raw_frame'];frame=review['frame']
    require(review['status']=='attack_prefix_verified' and review['original_operation']==op and
        review['progress']=={k:s.get(k) for k in PROGRESS},'attack_prefix_review_checkpoint_changed')
    page(frame,op,entities=False)
    committed=[o for o in operations if o['operation_id']!=op['operation_id']]
    require(all(o['status']=='effect_confirmed' and o.get('native_v2_commit',{}).get('receipt',{}).get('effect_confirmed') is True
        for o in committed),'attack_prefix_other_pending_operation')
    return dict(kind=KIND,stop_mtime_ns=bridge.store.stop_file.stat().st_mtime_ns,progress=deepcopy(review['progress']),
        resume_phase='regular',scene='battle_cards',party_slots=deepcopy(frame['party_slots']),event=deepcopy(op['runtime_event']),
        device=deepcopy(raw['binding']),clock=deepcopy(raw['capture_started']),historical_observation=None,
        historical_snapshot=deepcopy(s['native_v2_snapshot']),operations=committed,retired_unissued=[],input_granted=False,
        remaining_attack=dict(parent_task_id=s['task_id'],review_id=review['request_id'],original_operation=op,
            reviewed_frame=deepcopy(frame),reviewed_raw=deepcopy(raw)))


def action(runtime,s,frame):
    from execution_battle_continue import require_active
    require_active(runtime,s);old=s['battle_continuation_checkpoint']['remaining_attack']['original_operation']
    require(s['cursor']==8 and not s['pending_operation'] and all(old['context'].get(k)==s.get(k) for k in BIND),
        'attack_prefix_continuation_context_changed')
    page(frame,old);return deepcopy(old['action'])


def prepare_step(runtime,s,op,frame):
    proof=s['battle_continuation_checkpoint']['remaining_attack'];old=proof['original_operation']
    require(op.get('attack_continuation')==proof and op['action']==old['action'] and not op.get('native_steps') and
        op['operation_id']!=old['operation_id'],'attack_prefix_continuation_source_changed')
    mapped=page(frame,old)
    op.update(pre_observation=deepcopy(frame),native_steps=[],native_route=ROUTE[len(mapped):],
        attack_prefix_bindings=mapped,attack_entities={str(c['slot']):c['entity_id'] for c in frame['cards']})
