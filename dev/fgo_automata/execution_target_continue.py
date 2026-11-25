"""Original returned M2S1/target or LilithS3/option, then its one remaining leaf.

The old skill operation stays pending in its stopped parent. A new operation
owns only the remaining target input and references the actual old preframe
and returned skill step. The target record names remain unchanged.
"""
from copy import deepcopy
from types import SimpleNamespace
import json
from execution_native import require,BIND,observed_skill_route
from execution_pages import digest
from execution_entry_reconcile import current_frame
from execution_timing import CLOCK
from native_observation import binding_from_state
from execution_inspect_reconcile import load_reader

SCHEMA='automata-target-poststate-readonly-1'
SELECTIONS={
    'target':dict(tag='target',cursor=2,scene='target_selection',stage='target',
        action=dict(action_id='basic-skill-03',kind='skill',actor_ref='member2',skill=1,target_ref='member1')),
    'special_option':dict(tag='option',cursor=5,scene='special_option_selection',stage='skill',
        action=dict(action_id='basic-skill-06',kind='skill',actor_ref='member3',skill=3,target_ref=None,editor_special_option='不付与即死')),
    'master_skill':dict(tag='master',cursor=6,scene='master_menu',stage='skill',
        action=dict(action_id='basic-skill-07',kind='skill',actor_ref='master',skill=1,target_ref=None)),
    'master_close':dict(tag='master_close',cursor=6,scene='master_menu',stage='skill',
        action=dict(action_id='basic-skill-07',kind='skill',actor_ref='master',skill=1,target_ref=None)),
}


def prefix_matches(operation,role):
    if role=='master_skill':
        base=[['master_menu','skill'],['master_menu','skill','skill_post_tap'],['master_menu','skill','skill_confirm']]
        return operation.get('native_route') in base+[r+['master_menu','master_menu_close'] for r in base]
    return observed_skill_route(operation,SELECTIONS[role]['scene'])==['skill',role]


def original(bridge,state=None,*,role='target'):
    from execution_plan import _turn
    with bridge.store.connect() as db:
        s=state or bridge.store.state(db);bridge._check_plan(s)
        op=bridge.store.operation(db,operation_id=s.get('pending_operation')) if s.get('pending_operation') else None
        events=[json.loads(r[0]) for r in db.execute('SELECT body FROM events ORDER BY seq')]
    require(bridge.store.stop_file.exists() and s['phase']=='stopped','target_review_stopped_parent_required')
    spec=SELECTIONS[role]
    require(s['handoff']['plan']['plan_id']=='bbc-basic-np-np-q-20261105' and s['cursor']==spec['cursor'] and
        not (s.get('owned_runtime') or {}).get('pending'),'target_review_basic_third_skill_only')
    action=_turn(s)['regular_actions'][spec['cursor']]
    if role=='master_close':return master_close_original(s,op,action,events)
    require(action==spec['action'] and
        op and op['action']['kind']=='skill' and op['action'].get('source_action_id')==action['action_id'] and
        all(op['action']['semantic'].get(k)==v for k,v in action.items()) and
        op['status']=='dispatched' and not op.get('native_v2_commit') and
        len(op.get('native_steps',[]))==1 and prefix_matches(op,role),
        'target_review_original_skill_prefix_required')
    step=op['native_steps'][0];pre=op.get('pre_observation') or {}
    actual=step.get('receipt',{}).get('actual_device_dispatch')
    expected_role='master_menu' if role=='master_skill' else 'skill'
    expected_binding=(dict(mystic_code=pre.get('mystic_code'),skill=None) if role=='master_skill' else
        dict(actor=action['actor_ref'],skill=action['skill'],slot=pre['party_slots'].get(action['actor_ref'])))
    require(step.get('role')==expected_role and step.get('status')=='returned' and
        (actual is True or s['mode']=='offline_fake_only' and actual is False) and
        type(step.get('dispatched_ms')) in (int,float) and type(step.get('returned_ms')) in (int,float) and
        step['dispatched_ms']<=step['returned_ms'] and step['frame_id']==pre.get('frame_id') and
        pre.get('scene')=='battle_attack_marker' and pre.get('field_evidence',{}).get('party_slots')==pre['frame_id'] and
        step.get('binding')==expected_binding and
        all(op['context'].get(k)==s.get(k) for k in BIND),'target_review_original_context_or_return_changed')
    dispatched=[e for e in events if e.get('event')=='native_v2_dispatched']
    returned=[e for e in events if e.get('event')=='native_v2_returned' and e.get('operation_id')==op['operation_id']]
    require(dispatched and dispatched[-1]['operation_id']==op['operation_id'] and len(returned)==1 and
        returned[0]['step']==step,'target_review_original_return_journal_required')
    return deepcopy(op),deepcopy(pre['owned_frame'])


def returned_master_prefix(op):
    prefix=['skill','master_menu'] if op.get('master_continuation') else ['master_menu','skill','master_menu']
    return (op.get('native_route')==prefix+['master_menu_close'] and
        [step['role'] for step in op.get('native_steps',[])]==prefix)


def master_close_original(state,op,action,events):
    require(action==SELECTIONS['master_close']['action'] and op and
        op['action']['kind']=='skill' and op['action'].get('source_action_id')==action['action_id'] and
        all(op['action']['semantic'].get(k)==v for k,v in action.items()) and op['status']=='dispatched' and
        not op.get('native_v2_commit') and returned_master_prefix(op) and
        op.get('master_continuation')==(state.get('battle_continuation_checkpoint') or {}).get('remaining_master') and
        all(op['context'].get(k)==state.get(k) for k in BIND),
        'master_close_original_returned_skill_and_reopen_required')
    pre=op['pre_observation'];steps=op['native_steps']
    if op.get('master_continuation'):master_page(pre,op['master_continuation']['original_operation'])
    else:require(pre.get('scene')=='battle_attack_marker' and pre.get('mystic_code')==dict(id=210,level=10)
        and pre.get('party_slots') and pre.get('field_evidence',{}).get('party_slots')==pre['frame_id'],
        'master_close_initial_battle_binding_required')
    prior=pre['clock']['captured_ms']
    for step in steps:
        binding=dict(actor='master',skill=1,slot=None) if step['role']=='skill' else dict(mystic_code=pre['mystic_code'],skill=None)
        require(step['status']=='returned' and step['binding']==binding and
            (step.get('receipt',{}).get('actual_device_dispatch') is True or state['mode']=='offline_fake_only' and
             step.get('receipt',{}).get('actual_device_dispatch') is False) and
            prior<=step['dispatched_ms']<=step['returned_ms'],'master_close_original_leaf_or_clock_changed')
        prior=step['returned_ms']
    require(steps[0]['frame_id']==pre['frame_id'] and len({step['frame_id'] for step in steps})==len(steps),
        'master_close_original_preframe_changed')
    returned=[e['step'] for e in events if e.get('event')=='native_v2_returned' and e.get('operation_id')==op['operation_id']]
    dispatched=[e for e in events if e.get('event')=='native_v2_dispatched']
    require(returned==steps and dispatched and dispatched[-1]['operation_id']==op['operation_id'],
        'master_close_original_return_journal_changed')
    return deepcopy(op),deepcopy(pre['owned_frame'])


def request(service,task_id,request_id,operation_id,expected_operation_sha256,operator,authorization_ref,*,role='target'):
    from store import Store
    tag=SELECTIONS[role]['tag']
    require(all(isinstance(v,str) and v.strip() for v in
        (request_id,operation_id,expected_operation_sha256,operator,authorization_ref)),'explicit_target_review_reference_required')
    with Store(service.directory/'session-host').owner():
        service._require_released_entry_owner(task_id);bridge=service._bridge(task_id)
        with bridge.store.owner(),bridge.store.transaction() as db:
            s=bridge.store.state(db);rows=s.setdefault(tag+'_skill_requests',{})
            if request_id in rows:
                old=rows[request_id]
                require(all(old[k]==v for k,v in dict(operation_id=operation_id,operation_sha256=expected_operation_sha256,
                    operator=operator,authorization_ref=authorization_ref).items()),'target_review_request_conflict')
                return deepcopy(old)
            op,_=original(bridge,s,role=role)
            require(op['operation_id']==operation_id and digest(op)==expected_operation_sha256,'target_review_operation_changed')
            value=dict(request_id=request_id,task_id=task_id,operation_id=operation_id,operation_sha256=digest(op),
                original_operation=op,operator=operator,authorization_ref=authorization_ref)
            rows[request_id]=value;bridge.store.save(db,s);bridge.store.event(db,tag+'_skill_review_requested',request=value)
            return deepcopy(value)


def get_request(bridge,request_id,*,role='target'):
    with bridge.store.connect() as db:s=bridge.store.state(db)
    value=s.get(SELECTIONS[role]['tag']+'_skill_requests',{}).get(request_id)
    require(value is not None,'target_review_request_missing');return deepcopy(value)


def read_packet(bridge,session,raw,s,op,*,role='target'):
    from current_t1_fields03 import plan_actions
    reader=load_reader();plan=s['handoff']['plan']
    packet=reader.analyze(raw['original_path'],frame_id=raw['frame_id'],stage=SELECTIONS[role]['stage'],roster=plan['party'],
        context=binding_from_state(s),actions=plan_actions(plan),plan=plan)
    holder=SimpleNamespace(bridge=bridge,session=session,entry_session=None,_check=lambda:deepcopy(s))
    reader.join_original_continuity(holder,raw,packet,op['operation_id'])
    return packet


def target_page(frame,party):
    fid=frame['frame_id'];controls=frame.get('controls') or []
    require(frame.get('scene')=='target_selection' and frame.get('party_slots')==party and
        all(frame.get('field_evidence',{}).get(k)==fid for k in ('scene','battle_context','party_slots','controls')),
        'target_current_complete_page_required')
    expected=[dict(member=m,slot=p) for m,p in party.items() if p in (1,2,3)]
    actual=[c for c in controls if c.get('role')=='target' and c.get('enabled') is True and c.get('frame_id')==fid and c.get('evidence_id')]
    require(len(actual)==3 and all(sum(c.get('binding')==binding for c in actual)==1 for binding in expected),
        'target_current_three_bound_controls_required')
    return frame


def option_page(frame,operation):
    fid=frame['frame_id'];aid=operation['action']['source_action_id']
    require(operation['action']['semantic'].get('actor_ref')=='member3' and aid=='basic-skill-06' and
        frame.get('scene')=='special_option_selection' and
        all(frame.get('field_evidence',{}).get(k)==fid for k in ('scene','special_options','controls')),
        'option_current_complete_page_required')
    value=(frame.get('special_options') or {}).get(aid) or {}
    require(value.get('option')=='不付与即死' and value.get('selectable') is True and
        value.get('frame_id')==fid and value.get('evidence_id'),'option_current_no_instant_death_required')
    controls=[c for c in frame.get('controls') or [] if c.get('role')=='special_option']
    require(len(controls)==1 and controls[0].get('binding')==dict(actor='member3',skill=3,option='不付与即死') and
        controls[0].get('enabled') is True and controls[0].get('frame_id')==fid and controls[0].get('evidence_id'),
        'option_current_bound_control_required')
    return frame


def selection_page(frame,operation,role):
    if role=='target':return target_page(frame,operation['pre_observation']['party_slots'])
    if role=='special_option':return option_page(frame,operation)
    if role=='master_close':return master_close_page(frame,operation)
    return master_page(frame,operation)


def master_page(frame,operation):
    fid=frame['frame_id'];aid=operation['action']['source_action_id']
    require(aid=='basic-skill-07' and frame.get('scene')=='master_menu' and
        {k:(frame.get('mystic_code') or {}).get(k) for k in ('id','level')}==operation['pre_observation'].get('mystic_code')==dict(id=210,level=10) and
        all(frame.get('field_evidence',{}).get(k)==fid for k in ('scene','skills','mystic_code','controls')),
        'master_current_menu_equipment_required')
    value=(frame.get('skills') or {}).get(aid) or {}
    # Native projections expose typed execution names; readonly packets keep skills rows.
    available=value.get('available') if value else (frame.get('skill_available') or {}).get(aid)
    cooldown=value.get('cooldown') if value else (frame.get('cooldowns') or {}).get(aid)
    require(available is True and cooldown in (None,0),'master_current_ready_required')
    controls=[c for c in frame.get('controls') or [] if c.get('role')=='skill' and
        c.get('binding')==dict(actor='master',skill=1,slot=None)]
    require(len(controls)==1 and controls[0].get('enabled') is True and controls[0].get('frame_id')==fid and
        controls[0].get('evidence_id'),'master_current_skill_control_required')
    return frame


def master_close_page(frame,operation):
    from execution_master_observe import prior_party_frame
    fid=frame['frame_id'];aid=operation['action']['source_action_id'];party=prior_party_frame(operation)['party_slots']
    value=(frame.get('skills') or {}).get(aid) or {}
    available=value.get('available') if value else (frame.get('skill_available') or {}).get(aid)
    cd=value.get('cooldown') if value else (frame.get('cooldowns') or {}).get(aid)
    require(aid=='basic-skill-07' and frame.get('scene')=='master_menu' and frame.get('party_slots')==party and
        frame.get('battle_context')==dict(wave=operation['context']['wave'],turn=operation['context']['turn']) and
        {k:(frame.get('mystic_code') or {}).get(k) for k in ('id','level')}==dict(id=210,level=10) and
        all(frame.get('field_evidence',{}).get(k)==fid for k in ('scene','party_slots','battle_context','skills','mystic_code','controls')),
        'master_close_current_menu_and_party_required')
    require(available is False and type(cd)is int and cd>0,'master_close_current_positive_CD_required')
    controls=[c for c in frame.get('controls') or [] if c.get('role')=='master_menu_close']
    require(len(controls)==1 and controls[0].get('binding')==dict(mystic_code=dict(id=210,level=10),skill=None) and
        controls[0].get('enabled') is True and controls[0].get('frame_id')==fid and controls[0].get('evidence_id'),
        'master_close_current_control_required')
    return frame


def review_and_commit(bridge,session,raw,request_id,expires,*,fixture_reader=None,role='target'):
    from execution_battle_continue import PROGRESS
    from plan_semantics import frame_max_age_ms
    with session.mutex,bridge.store.owner(),bridge.store.transaction() as db:
        spec=SELECTIONS[role];tag=spec['tag']
        s=bridge.store.state(db);request=get_request(bridge,request_id,role=role);op,expected=original(bridge,s,role=role)
        require(op==request['original_operation'],'target_review_original_operation_changed')
        validate=lambda:current_frame(session,raw,expected,max_age_ms=frame_max_age_ms(s['handoff']['plan']))
        now,live=validate()
        require(s['mode']==('supervised_trial' if live else 'offline_fake_only'),'target_review_evidence_mode_mismatch')
        require(all(expires[k]==now[k] for k in CLOCK) and now['now_ms']<expires['now_ms'] and
            raw['capture_started']['now_ms']>op['native_steps'][-1]['returned_ms'],'target_review_window_or_order_changed')
        if live:
            require(fixture_reader is None,'fixture_reader_forbidden_on_device');packet=read_packet(bridge,session,raw,s,op,role=role)
        else:
            require(callable(fixture_reader),'explicit_offline_target_reader_required');packet=fixture_reader(bridge,session,raw,s,op)
        require(all(packet['frame'].get(k)==raw[k] for k in ('frame_id','sha256')),'target_review_pixel_frame_changed')
        values={};required=(('scene','battle_context','party_slots','controls') if role=='target' else
            ('scene','special_options','controls') if role=='special_option' else
            ('scene','skills','mystic_code','controls','party_slots','battle_context') if role=='master_close' else
            ('scene','skills','mystic_code','controls'))
        for name in required:
            row=packet['fields'][name]
            require(row['status']=='candidate' and row['value'] is not None and row['evidence'] and
                all(e.get('frame_id')==raw['frame_id'] and e.get('frame_sha256')==raw['sha256'] for e in row['evidence']),
                'target_review_current_field_unknown:'+name)
            values[name]=deepcopy(row['value'])
        frame=dict(values,frame_id=raw['frame_id'],field_evidence={k:raw['frame_id'] for k in required})
        selection_page(frame,op,role)
        if role=='target':require(frame['battle_context']==dict(wave=s['wave'],turn=s['turn']),'target_review_battle_changed')
        validate()
        result=dict(status=tag+'_page_verified',request_id=request_id,operation_id=op['operation_id'],
            original_operation=op,frame=frame,raw_frame=deepcopy(raw),read_owner=deepcopy(session.lease.owner),
            progress={k:deepcopy(s.get(k)) for k in PROGRESS},evidence_kind='real_capture' if live else 'synthetic_test_double',
            effect_committed=False,skill_effect_verified=role=='master_close',input_granted=False,old_STOP_preserved=True)
        s[tag+'_skill_review']=result
        bridge.store.save(db,s);bridge.store.event(db,tag+'_skill_page_reviewed',review=result)
        return deepcopy(result)


def checkpoint(bridge,s,operations,*,role='target'):
    from execution_battle_continue import KIND,PROGRESS
    spec=SELECTIONS[role];tag=spec['tag']
    op,_=original(bridge,s,role=role);review=s[tag+'_skill_review'];frame=review['frame'];raw=review['raw_frame']
    require(review['status']==tag+'_page_verified' and review['original_operation']==op and
        review['progress']=={k:s.get(k) for k in PROGRESS},'target_review_checkpoint_changed')
    selection_page(frame,op,role)
    committed=[o for o in operations if o['operation_id']!=op['operation_id']]
    require(all(o['status']=='effect_confirmed' and o.get('native_v2_commit',{}).get('receipt',{}).get('effect_confirmed') is True
        for o in committed),'target_other_pending_operation')
    from execution_master_observe import prior_party_frame
    party=prior_party_frame(op)['party_slots'] if role=='master_close' else op['pre_observation']['party_slots']
    result=dict(kind=KIND,stop_mtime_ns=bridge.store.stop_file.stat().st_mtime_ns,progress=deepcopy(review['progress']),
        resume_phase='regular',scene=spec['scene'],party_slots=deepcopy(party),
        event=deepcopy(op['runtime_event']),device=deepcopy(raw['binding']),clock=deepcopy(raw['capture_started']),
        historical_observation=None,historical_snapshot=None,operations=committed,retired_unissued=[],input_granted=False)
    result['remaining_'+tag]=dict(parent_task_id=s['task_id'],review_id=review['request_id'],original_operation=op,
        reviewed_frame=deepcopy(frame),reviewed_raw=deepcopy(raw))
    if role!='target':result['party_basis']='original_returned_'+('menu' if role=='master_skill' else 'skill')+'_preframe_not_current_portraits'
    if role=='master_close':result['party_basis']='current_menu_CD_and_same_party_after_original_returned_skill'
    return result


def action(runtime,s,frame,*,role='target'):
    from execution_battle_continue import require_active
    spec=SELECTIONS[role]
    require_active(runtime,s);proof=s['battle_continuation_checkpoint']['remaining_'+spec['tag']];old=proof['original_operation']
    require(s['cursor']==spec['cursor'] and s['pending_operation'] is None and
        all(old['context'].get(k)==s.get(k) for k in BIND),'target_continuation_context_changed')
    selection_page(frame,old,role)
    if role=='target':require(frame['battle_context']==dict(wave=s['wave'],turn=s['turn']),'target_continuation_battle_changed')
    return deepcopy(old['action'])


def prepare_step(runtime,s,op,frame,*,role='target'):
    tag=SELECTIONS[role]['tag'];proof=s['battle_continuation_checkpoint']['remaining_'+tag]
    require(op.get(tag+'_continuation')==proof and op['action']==proof['original_operation']['action'] and
        not op.get('native_steps') and op['operation_id']!=proof['original_operation']['operation_id'],
        'target_continuation_source_changed')
    selection_page(frame,proof['original_operation'],role)
    op['pre_observation']=deepcopy(frame);op['native_steps']=[]
    if role=='master_skill':
        from execution_native import route_for
        op['native_route']=route_for(op['action'],frame.get('input_profile'))[1:]
    else:op['native_route']=['master_menu_close' if role=='master_close' else role]


def effect_source(operation,before,*,role='target'):
    """Original prefix is attribution; only the new target uses this owner clock."""
    spec=SELECTIONS[role];proof=operation.get(spec['tag']+'_continuation') or {};old=proof.get('original_operation') or {};steps=old.get('native_steps') or []
    if role=='master_close':
        from execution_master_observe import prior_party_frame
        require(proof.get('review_id') and proof.get('parent_task_id') and old.get('status')=='dispatched' and
            operation.get('native_route')==['master_menu_close'] and operation['action']==old['action'] and
            operation['context']==old['context'] and returned_master_prefix(old) and all(s['status']=='returned' for s in steps),
            'master_close_original_prefix_changed')
        master_close_page(proof['reviewed_frame'],old)
        from t1_event_evidence03 import get
        require(get(before,'scene')=='master_menu','master_close_current_scene_changed')
        return prior_party_frame(old)['party_slots']
    remaining=(operation.get('native_route') in (['skill','master_menu','master_menu_close'],
        ['skill','skill_confirm','master_menu','master_menu_close']) if role=='master_skill' else operation.get('native_route')==[role])
    require(proof.get('review_id') and proof.get('parent_task_id') and old.get('status')=='dispatched' and
        remaining and operation['action']==old['action'] and operation['context']==old['context'] and len(steps)==1 and
        steps[0]['role']==('master_menu' if role=='master_skill' else 'skill') and steps[0]['status']=='returned' and
        prefix_matches(old,role), 'target_continuation_original_prefix_changed')
    party=old['pre_observation']['party_slots']
    from t1_event_evidence03 import get
    require(get(before,'scene')==spec['scene'],'selection_continuation_current_scene_changed')
    if role=='target':require(get(before,'party_slots')==party and
        proof['reviewed_frame']['party_slots']==party,'target_continuation_observed_party_changed')
    else:selection_page(proof['reviewed_frame'],old,role)
    return party
