"""Read current CD for one original returned, targetless servant skill.

No executor is attached and no input is retried. Unknown or still-ready pixels
are saved as observations; only positive CD commits the existing operation.
"""
from copy import deepcopy
from types import SimpleNamespace
from execution_native import require,BIND,observed_skill_route
from execution_pages import digest,skill_effect
from execution_entry_reconcile import current_frame
from execution_timing import CLOCK
from native_observation import binding_from_state
from execution_inspect_reconcile import load_reader

SCHEMA='automata-skill-poststate-readonly-1'


def original(bridge,state=None):
    import json
    from execution_plan import _turn
    with bridge.store.connect() as db:
        s=state or bridge.store.state(db);bridge._check_plan(s)
        op=bridge.store.operation(db,operation_id=s.get('pending_operation')) if s.get('pending_operation') else None
        events=[json.loads(r[0]) for r in db.execute('SELECT body FROM events ORDER BY seq')]
    require(bridge.store.stop_file.exists() and s['phase']=='stopped','skill_review_stopped_parent_required')
    actions=_turn(s)['regular_actions'];index=s['cursor']
    require(len(s['handoff']['plan']['party'])==3 and index<len(actions) and not s.get('t1_recovery') and
        not (s.get('owned_runtime') or {}).get('pending'),'skill_review_basic_current_action_required')
    action=actions[index];semantic=(op or {}).get('action',{}).get('semantic') or {}
    require(op and op['action']['kind']=='skill' and op['action'].get('source_action_id')==action['action_id'] and
        all(semantic.get(k)==v for k,v in action.items()) and action['actor_ref']!='master' and
        not action.get('target_ref') and not action.get('editor_special_option') and
        action['action_id'] not in s['used_actions'] and not op.get('native_v2_commit') and
        ((op['status']=='dispatched' and op.get('native_route')==['skill','skill_post_tap']) or
         (op['status']=='returned' and op.get('native_route')==['skill'])) and
        len(op.get('native_steps',[]))==1,'skill_review_original_single_targetless_skill_required')
    step=op['native_steps'][0];pre=op.get('pre_observation') or {}
    require(step.get('role')=='skill' and step.get('status')=='returned' and
        step.get('receipt',{}).get('actual_device_dispatch') is True and
        type(step.get('dispatched_ms')) in (int,float) and type(step.get('returned_ms')) in (int,float) and
        step['dispatched_ms']<=step['returned_ms'] and step['frame_id']==pre.get('frame_id') and
        pre.get('scene')=='battle_attack_marker' and pre.get('field_evidence',{}).get('party_slots')==pre['frame_id'] and
        pre.get('skill_available',{}).get(action['action_id']) is True and
        step.get('binding')==dict(actor=action['actor_ref'],skill=action['skill'],slot=pre['party_slots'].get(action['actor_ref'])) and
        all(op['context'].get(k)==s.get(k) for k in BIND),'skill_review_original_context_or_return_changed')
    dispatched=[e for e in events if e.get('event')=='native_v2_dispatched']
    returned=[e for e in events if e.get('event')=='native_v2_returned' and e.get('operation_id')==op['operation_id']]
    require(dispatched and dispatched[-1]['operation_id']==op['operation_id'] and
        dispatched[-1]['step']['step_id']==step['step_id'] and len(returned)==1 and returned[0]['step']==step,
        'skill_review_original_return_journal_required')
    return deepcopy(op),deepcopy(pre['owned_frame'])


def request(service,task_id,request_id,operation_id,expected_operation_sha256,operator,authorization_ref):
    from store import Store
    require(all(isinstance(v,str) and v.strip() for v in
        (request_id,operation_id,expected_operation_sha256,operator,authorization_ref)),'explicit_skill_review_reference_required')
    with Store(service.directory/'session-host').owner():
        service._require_released_entry_owner(task_id);bridge=service._bridge(task_id)
        with bridge.store.owner(),bridge.store.transaction() as db:
            s=bridge.store.state(db);rows=s.setdefault('skill_effect_requests',{})
            if request_id in rows:
                old=rows[request_id]
                require(all(old[k]==v for k,v in dict(operation_id=operation_id,operation_sha256=expected_operation_sha256,
                    operator=operator,authorization_ref=authorization_ref).items()),'skill_review_request_conflict')
                return deepcopy(old)
            op,_=original(bridge,s)
            require(op['operation_id']==operation_id and digest(op)==expected_operation_sha256,'skill_review_operation_changed')
            value=dict(request_id=request_id,task_id=task_id,operation_id=operation_id,operation_sha256=digest(op),
                original_operation=op,operator=operator,authorization_ref=authorization_ref)
            rows[request_id]=value;bridge.store.save(db,s);bridge.store.event(db,'skill_effect_review_requested',request=value)
            return deepcopy(value)


def get_request(bridge,request_id):
    with bridge.store.connect() as db:s=bridge.store.state(db)
    value=s.get('skill_effect_requests',{}).get(request_id)
    require(value is not None,'skill_review_request_missing');return deepcopy(value)


def read_packet(bridge,session,raw,s,op):
    from current_t1_fields03 import plan_actions
    reader=load_reader();plan=s['handoff']['plan']
    packet=reader.analyze(raw['original_path'],frame_id=raw['frame_id'],stage='skill',roster=plan['party'],
        context=binding_from_state(s),actions=plan_actions(plan),plan=plan)
    holder=SimpleNamespace(bridge=bridge,session=session,entry_session=None,_check=lambda:deepcopy(s))
    reader.join_original_continuity(holder,raw,packet,op['operation_id'])
    return packet


def effect_frame(s,op,raw,packet,session):
    require(packet['frame']['frame_id']==raw['frame_id'] and packet['frame']['sha256']==raw['sha256'],
        'skill_review_pixel_frame_changed')
    required=('scene','battle_context','party_slots','skills');values={};unknown=[]
    for name in required:
        row=packet['fields'][name]
        if row['status']!='candidate' or row['value'] is None or not row['evidence']:
            unknown.append('current_field_unknown:'+name);continue
        require(all(e.get('frame_id')==raw['frame_id'] and e.get('frame_sha256')==raw['sha256'] for e in row['evidence']),
            'skill_review_field_source_changed:'+name)
        values[name]=deepcopy(row['value'])
    if unknown:return None,dict(status='skill_effect_unknown',blockers=unknown)
    if (values['scene']!='battle_attack_marker' or values['battle_context']!=dict(wave=s['wave'],turn=s['turn']) or
            values['party_slots']!=op['pre_observation']['party_slots']):
        return None,dict(status='skill_effect_unknown',blockers=['current_skill_page_or_party_changed'])
    aid=op['action']['source_action_id'];value=values['skills'].get(aid) or {};cd=value.get('cooldown');ready=value.get('available')
    if ready is not False or type(cd)is not int or cd<=0:
        return None,dict(status='skill_effect_not_observed' if ready is True else 'skill_effect_unknown',
            blockers=['current_skill_ready_without_positive_CD' if ready is True else 'positive_skill_CD_unknown'],
            observed_skill=deepcopy(value),skill_not_applied_proven=False)
    stamp=raw['capture_started'];owned=dict(deepcopy(raw),owner=deepcopy(session.lease.owner),runtime_event=deepcopy(op['runtime_event']))
    clock={k:stamp.get(k) for k in ('host_id','boot_id','domain_id','source','unit')}
    clock.update(captured_ms=stamp['now_ms'],published_ms=raw['published']['now_ms'])
    frame=dict(values,schema_version='automata-native-observation-2',source='fixed_readonly_skill_effect',
        operation_id=op['operation_id'],binding=binding_from_state(s),clock=clock,frame_id=raw['frame_id'],
        resolution=raw['resolution'],owned_frame=owned,front={m:p for m,p in values['party_slots'].items() if p<=3},
        field_evidence={k:raw['frame_id'] for k in required},
        skill_available={k:v.get('available') for k,v in values['skills'].items()},
        cooldowns={k:v.get('cooldown') for k,v in values['skills'].items()})
    for k in BIND:frame[k]=s[k]
    skill_effect(op['action'],op['pre_observation'],frame)
    return frame,dict(status='skill_effect_verified',blockers=[],observed_skill=deepcopy(value))


def review_and_commit(bridge,session,raw,request_id,expires,*,fixture_reader=None):
    from execution_native_v2 import commit_effect
    from plan_semantics import frame_max_age_ms
    with session.mutex,bridge.store.owner(),bridge.store.transaction() as db:
        s=bridge.store.state(db);request=get_request(bridge,request_id);op,expected=original(bridge,s)
        require(op==request['original_operation'],'skill_review_original_operation_changed')
        validate=lambda:current_frame(session,raw,expected,max_age_ms=frame_max_age_ms(s['handoff']['plan']))
        now,live=validate()
        require(s['mode']==('supervised_trial' if live else 'offline_fake_only'),'skill_review_evidence_mode_mismatch')
        require(all(expires[k]==now[k] for k in CLOCK) and now['now_ms']<expires['now_ms'] and
            raw['capture_started']['now_ms']>op['native_steps'][0]['returned_ms'],'skill_review_window_or_order_changed')
        if live:
            require(fixture_reader is None,'fixture_reader_forbidden_on_device');packet=read_packet(bridge,session,raw,s,op)
        else:
            require(callable(fixture_reader),'explicit_offline_skill_reader_required');packet=fixture_reader(bridge,session,raw,s,op)
        frame,verdict=effect_frame(s,op,raw,packet,session);validate()
        result=dict(verdict,request_id=request_id,operation_id=op['operation_id'],frame_id=raw['frame_id'],
            evidence_kind='real_capture' if live else 'synthetic_test_double',packet=packet,effect_committed=False,
            old_STOP_preserved=True,input_granted=False,automatic_retry=False,registry_acceptance_changed=False)
        if frame is not None:
            route=observed_skill_route(op,frame['scene'])
            require(route==['skill'],'skill_review_additional_input_required')
            bridge.store.event(db,'skill_readonly_route_observed',operation_id=op['operation_id'],
                original_route=op['native_route'],observed_route=route,frame_id=raw['frame_id'],input_dispatched=False)
            op['native_route']=route
            saved={k:deepcopy(s.get(k)) for k in ('phase','reason','pause_requested')}
            s.update(phase='regular',pause_requested=False)
            receipt=commit_effect(db,SimpleNamespace(bridge=bridge),SimpleNamespace(session=session),s,op,frame)
            s.update(saved);result.update(status='skill_effect_committed',effect_committed=True,receipt=receipt)
        s.setdefault('skill_effect_reviews',{})[request_id]=result
        bridge.store.save(db,s);bridge.store.event(db,'skill_effect_reconciled',review=result)
        return deepcopy(result)
