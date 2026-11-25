"""Candidate readonly terminal review for the basic returned three-card attack.

The saved terminal evidence stays under its actual owner. The fresh
settlement keeps the new readonly owner. No per-card hits, Extra, crits or
damage are inferred; the original basic settlement policy makes the verdict.
"""
from copy import deepcopy
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace
from execution_native import require,BIND
from execution_pages import digest
from execution_entry_reconcile import current_frame,DEVICE_KEYS
from execution_inspect_reconcile import load_reader
from execution_timing import CLOCK
from native_observation import binding_from_state
from t1_event_evidence03 import get

SCHEMA='automata-attack-poststate-readonly-1'


def original(bridge,state=None):
    from execution_plan import _turn
    with bridge.store.connect() as db:
        s=state or bridge.store.state(db);bridge._check_plan(s)
        op=bridge.store.operation(db,operation_id=s.get('pending_operation')) if s.get('pending_operation') else None
        events=[json.loads(r[0]) for r in db.execute('SELECT body FROM events ORDER BY seq')]
    require(bridge.store.stop_file.exists() and s['phase']=='stopped','attack_review_stopped_parent_required')
    turn=_turn(s);actions=turn['regular_actions'];policy=turn['result_requirements']
    require(s['handoff']['plan']['plan_id']=='bbc-basic-np-np-q-20261105' and len(s['handoff']['plan']['party'])==3 and
        s['turn_index']==0 and s['wave']==s['turn']==1 and not turn['sl_actions'] and len(actions)==8 and
        s['cursor']==8 and s['used_actions']==[a['action_id'] for a in actions] and
        policy.get('require_settlement') is True and policy.get('require_extra') is False and not policy['require_break'] and
        not s.get('t1_recovery') and not (s.get('owned_runtime') or {}).get('pending'),
        'attack_review_basic_terminal_policy_required')
    from execution_attack_continue import card_bindings,prefix,ROUTE
    inherited=prefix(op) if op else []
    require(op and op['action']['kind']=='attack' and op['status']=='returned' and not op.get('native_v2_commit') and
        op.get('native_route')==ROUTE[len(inherited):] and op.get('attack_origin_scene')=='battle_cards' and
        op.get('attack_inspection_id') and len(op.get('native_steps',[]))+len(inherited)==3 and
        not any(c.get('require_critical') for c in op['action']['semantic']) and
        all(op['context'].get(k)==s[k] for k in BIND),'attack_review_original_returned_three_cards_required')
    pre=op['pre_observation'];steps=op['native_steps'];last=pre['clock']['captured_ms'];entities=[b['entity_id'] for b in inherited]
    for index,step in enumerate(steps,len(inherited)+1):
        require(step['role']=='card_'+str(index) and step['status']=='returned' and
            step['receipt'].get('actual_device_dispatch') is True and
            type(step.get('dispatched_ms')) in (int,float) and type(step.get('returned_ms')) in (int,float) and
            last<=step['dispatched_ms']<=step['returned_ms'],'attack_review_card_return_or_order_changed')
        last=step['returned_ms'];entities.append(step['binding'].get('entity_id'))
    require(pre['scene']=='battle_cards' and steps[0]['frame_id']==pre['frame_id'] and
        all(entities) and len(set(entities))==3,'attack_review_original_card_entities_required')
    dispatched=[e for e in events if e['event']=='native_v2_dispatched']
    returned=[e for e in events if e['event']=='native_v2_returned' and e.get('operation_id')==op['operation_id']]
    require(len(dispatched)>=len(steps) and all(e['operation_id']==op['operation_id'] and e['step']['step_id']==step['step_id']
        for e,step in zip(dispatched[-len(steps):],steps)) and [e['step'] for e in returned]==steps,
        'attack_review_original_return_journal_required')
    return deepcopy(op),deepcopy(pre['owned_frame'])


def saved_terminal(bridge,s,op,frame_id):
    """Read the original capture journal plus its original Store receipt."""
    before=op['pre_observation']['owned_frame']
    path=Path(before['original_path']).parent/'events.jsonl'
    events=[json.loads(line) for line in path.read_bytes().splitlines()]
    rows=[e for e in events if e['event']=='capture_published' and e['frame']['frame_id']==frame_id]
    require(len(rows)==1,'attack_review_saved_terminal_capture_missing_or_ambiguous')
    row=rows[0];raw=row['frame'];stamp=raw['capture_started'];clock=op['native_timing']['clock']
    require(row['session_id']==raw['device_session_id']==before['device_session_id']==op['owned_binding']['device_session_id'] and
        raw['lifecycle_generation']==before['lifecycle_generation'] and raw['resolution']==before['resolution'] and
        all(raw['binding'][k]==before['binding'][k] for k in DEVICE_KEYS) and
        all(stamp.get(k)==clock.get(k) for k in ('host_id','boot_id','domain_id','source','unit')) and
        op['native_steps'][-1]['returned_ms']<stamp['now_ms']<=raw['published']['now_ms']<=op['native_timing']['deadline_ms'],
        'attack_review_saved_terminal_original_owner_or_time_changed')
    receipt=dict(frame_id=frame_id,sha256=raw['sha256'])
    with bridge.store.connect() as db:
        journal=[json.loads(r[0]) for r in db.execute('SELECT body FROM events ORDER BY seq')]
    found=[e for e in journal if e['event']=='owned_receipt' and e.get('result')==receipt and e.get('error') is None]
    require(len(found)==1 and any(e['event']=='owned_intent' and e['request_id']==found[0]['request_id'] and
        e['kind']=='capture' for e in journal),'attack_review_saved_terminal_store_receipt_required')
    require(hashlib.sha256(Path(raw['original_path']).read_bytes()).hexdigest()==raw['sha256'],
        'attack_review_saved_terminal_png_changed')
    return deepcopy(raw)


def request(service,task_id,request_id,operation_id,expected_operation_sha256,operator,authorization_ref,terminal_frame_id):
    from store import Store
    require(all(isinstance(v,str) and v.strip() for v in (request_id,operation_id,expected_operation_sha256,
        operator,authorization_ref,terminal_frame_id)),'explicit_attack_review_reference_required')
    with Store(service.directory/'session-host').owner():
        service._require_released_entry_owner(task_id);bridge=service._bridge(task_id)
        with bridge.store.owner(),bridge.store.transaction() as db:
            s=bridge.store.state(db);rows=s.setdefault('attack_effect_requests',{})
            if request_id in rows:
                old=rows[request_id]
                require(all(old[k]==v for k,v in dict(operation_id=operation_id,operation_sha256=expected_operation_sha256,
                    operator=operator,authorization_ref=authorization_ref,terminal_frame_id=terminal_frame_id).items()),
                    'attack_review_request_conflict')
                return deepcopy(old)
            op,_=original(bridge,s)
            require(op['operation_id']==operation_id and digest(op)==expected_operation_sha256,'attack_review_operation_changed')
            raw=saved_terminal(bridge,s,op,terminal_frame_id)
            value=dict(request_id=request_id,task_id=task_id,operation_id=operation_id,operation_sha256=digest(op),
                original_operation=op,operator=operator,authorization_ref=authorization_ref,terminal_frame_id=terminal_frame_id,
                historical_terminal=raw)
            rows[request_id]=value;bridge.store.save(db,s);bridge.store.event(db,'attack_effect_review_requested',request=value)
            return deepcopy(value)


def get_request(bridge,request_id):
    with bridge.store.connect() as db:s=bridge.store.state(db)
    value=s.get('attack_effect_requests',{}).get(request_id)
    require(value is not None,'attack_review_request_missing');return deepcopy(value)


def read_packet(bridge,session,raw,s,op):
    from current_t1_fields03 import plan_actions
    plan=s['handoff']['plan']
    return load_reader().analyze(raw['original_path'],frame_id=raw['frame_id'],stage='result',
        roster=plan['party'],context=binding_from_state(s),actions=plan_actions(plan),plan=plan)


def terminal_frame(s,op,raw,packet,terminal_raw,terminal_packet,session):
    pixels=[]
    for source,p in ((terminal_raw,terminal_packet),(raw,packet)):
        pixel=p.get('diagnostics',{}).get('calibrated_pixel')
        require(p['frame']['frame_id']==source['frame_id'] and p['frame']['sha256']==source['sha256'] and
            pixel is not None and pixel['frame_id']==source['frame_id'] and pixel['frame_sha256']==source['sha256'],
            'attack_review_pixel_source_changed')
        pixels.append(pixel)
    old,current=pixels;blockers=[]
    basis=('settlement' if get(old,'scene') in ('battle_result','quest_reward') and
        get(old,'settlement.visible') is True else 'finish_and_settlement' if get(old,'battle.finished') is True else None)
    if basis is None:blockers.append('saved_terminal_pixels_unknown')
    if get(current,'scene') not in ('battle_result','quest_reward') or get(current,'settlement.visible') is not True:
        blockers.append('current_settlement_pixels_unknown')
    if blockers:return None,dict(status='attack_effect_unknown',blockers=blockers)
    result=dict(operation_id=op['operation_id'],group_id=op['action']['group_id'],slots=op['action']['slots'],
        card_entities=[binding['entity_id'] for binding in __import__('execution_attack_continue').card_bindings(op)],enemy_binding_id=op.get('enemy_binding_id'),
        actual_critical=[None]*3,damage=[None]*3,break_observed=None,extra_finished=None,played_card_entities=None,
        attack_finished=True,battle_finished=True,settlement_observed=True)
    stamp=raw['capture_started'];owned=dict(deepcopy(raw),owner=deepcopy(session.lease.owner),runtime_event=deepcopy(op['runtime_event']))
    clock={k:stamp.get(k) for k in ('host_id','boot_id','domain_id','source','unit')}
    clock.update(captured_ms=stamp['now_ms'],published_ms=raw['published']['now_ms'])
    frame=dict(schema_version='automata-native-observation-2',source='fixed_readonly_attack_effect',
        operation_id=op['operation_id'],binding=binding_from_state(s),clock=clock,frame_id=raw['frame_id'],
        resolution=raw['resolution'],owned_frame=owned,scene=get(current,'scene'),attack_result=result,
        field_evidence=dict(scene=raw['frame_id'],attack_result=raw['frame_id']))
    for k in BIND:frame[k]=s[k]
    return frame,dict(status='attack_effect_verified',blockers=[],historical_terminal_frame_id=terminal_raw['frame_id'],
        current_settlement_frame_id=raw['frame_id'],current_party_observed=False,individual_attacks_observed=None,
        basis=basis,quest_cleared=True,
        attack_finished_basis=('original_three_returned_selections_then_saved_and_current_settlement' if basis=='settlement'
            else 'original_three_returned_selections_then_saved_Finish_and_current_settlement'))


def review_and_commit(bridge,session,raw,request_id,expires,*,fixture_reader=None):
    from execution_native_v2 import commit_effect
    from plan_semantics import frame_max_age_ms
    with session.mutex,bridge.store.owner(),bridge.store.transaction() as db:
        s=bridge.store.state(db);request=get_request(bridge,request_id);op,expected=original(bridge,s)
        require(op==request['original_operation'],'attack_review_original_operation_changed')
        terminal=saved_terminal(bridge,s,op,request['terminal_frame_id'])
        require(terminal==request['historical_terminal'],'attack_review_saved_terminal_changed')
        validate=lambda:current_frame(session,raw,expected,max_age_ms=frame_max_age_ms(s['handoff']['plan']))
        now,live=validate()
        require(s['mode']==('supervised_trial' if live else 'offline_fake_only'),'attack_review_evidence_mode_mismatch')
        require(all(expires[k]==now[k] for k in CLOCK) and now['now_ms']<expires['now_ms'] and
            raw['capture_started']['now_ms']>terminal['published']['now_ms'],'attack_review_window_or_order_changed')
        if live:
            require(fixture_reader is None,'fixture_reader_forbidden_on_device')
            from owned_team_loop import native_projection
            projection,_=native_projection();projection.native_source_evidence(session,terminal)
            read=read_packet
        else:
            require(callable(fixture_reader),'explicit_offline_attack_reader_required');read=fixture_reader
        old=read(bridge,session,terminal,s,op);packet=read(bridge,session,raw,s,op)
        frame,verdict=terminal_frame(s,op,raw,packet,terminal,old,session);validate()
        result=dict(verdict,request_id=request_id,operation_id=op['operation_id'],frame_id=raw['frame_id'],
            evidence_kind='real_capture' if live else 'synthetic_test_double',packet=packet,historical_terminal_packet=old,
            effect_committed=False,old_STOP_preserved=True,input_granted=False,automatic_retry=False,registry_acceptance_changed=False)
        if frame is not None:
            saved={k:deepcopy(s.get(k)) for k in ('phase','reason','pause_requested')}
            s.update(phase='regular',pause_requested=False)
            receipt=commit_effect(db,SimpleNamespace(bridge=bridge),SimpleNamespace(session=session),s,op,frame)
            s.update(saved);result.update(status='attack_effect_committed',effect_committed=True,receipt=receipt)
        s.setdefault('attack_effect_reviews',{})[request_id]=result
        bridge.store.save(db,s);bridge.store.event(db,'attack_effect_reconciled',review=result)
        return deepcopy(result)
