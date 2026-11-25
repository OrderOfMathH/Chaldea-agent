"""Receive the current party on a separately declared instance-1 first entry."""
import json
from pathlib import Path

from current_entry_grant import resolve
from current_team_declaration import FIRST_OWNER_FRAME,resolve_declaration
from current_entry_stage_owner import stage_owner
from execution_entry_reconcile import DEVICE_KEYS
from execution_native import require
from execution_pages import digest
from execution_timing import CLOCK,valid_clock
from registration import same


def observation_binding(cap,receipt,frame):
    binding=cap.get('binding') or {}
    owner=binding.get('owner') or {};session=binding.get('device_session_id')
    device=binding.get('device_binding')
    return (isinstance(owner,dict) and all(isinstance(owner.get(k),str) and owner[k].strip() for k in ('owner_id','lease_id'))
            and same(owner,receipt.get('owner'))
            and ('owner' not in frame or same(frame['owner'],owner)) and isinstance(session,str) and bool(session.strip())
            and session==owner.get('device_session_id')==receipt.get('device_session_id')==frame.get('device_session_id')
            and isinstance(device,dict) and bool(device) and same(device,frame.get('binding')))


def observation_time(receipt,frame):
    start=frame.get('capture_started');end=receipt.get('consumed_at');elapsed=receipt.get('elapsed_ms')
    return (valid_clock(start) and valid_clock(end) and same(start,receipt.get('capture_started'))
            and isinstance(start.get('source'),str) and bool(start['source'].strip())
            and all(end.get(k)==start[k] for k in (*CLOCK,'source','unit'))
            and all(receipt['owner'].get(k)==start[k] for k in CLOCK)
            and type(elapsed) is int and 0<=elapsed==end['now_ms']-start['now_ms']<=1500)


def original(service, kind, request):
    if kind=='returned_selection':
        from s1_effect_source import original as returned
        i=service.inspect_s1_support(request)
        r=returned(i,dict(request_id=request,operation_id=i['s1_attempt']['operation_id']))
        frame=r['initial_post_frame']
        receipt=dict(kind=kind,operation_id=r['operation_id'],native_return=r['native_receipt'],
                     previous_status=i['status'],effect_confirmed=None)
    elif kind=='current_team_observation':
        i=service.inspect_s0_observation(request)
        cap=i['s0_capture'] or {};c=cap.get('consumption') or {};frame=cap.get('frame') or {}
        grant=i['s0_observation'];device=frame.get('binding') or {};identity=device.get('instance_identity') or []
        fid=frame.get('frame_id');sha=frame.get('sha256');ref=grant.get('s1_effect_review')
        require(i['status']=='completed' and not i['stop_latched'] and cap.get('owner_released') is True
                and cap.get('status')=='consumed' and c.get('scene')=='team_confirmation'
                and i['request_id']==i.get('original_request_id',request)==request
                and c.get('request_id')==cap.get('request_id')==request and c.get('scope_id')==cap.get('scope_id')==grant['scope_id']
                and isinstance(fid,str) and fid and c.get('frame_id')==fid and isinstance(sha,str) and len(sha)==64
                and c.get('original_sha256')==sha and observation_binding(cap,c,frame)
                and len(identity)>=3 and str(identity[0])==str(device.get('instance'))==grant['device_binding']['instance']=='1'
                and same(identity[2],grant['device_binding']['created_timestamp'])
                and isinstance(ref,dict) and same(ref,c.get('source_ref')) and observation_time(c,frame)
                and same(c.get('current_pixels'),dict(slot=4,servant_id=205400,is_support=True,craft_essence_id=9402100,mlb=True))
                and 'effect_confirmed' in (c.get('attribution') or {}) and c['attribution']['effect_confirmed'] is None,'original_current_team_receipt_required')
        receipt=dict(kind=kind,consumption=c,effect_confirmed=None)
    else:raise ValueError('current_team_source_kind_required')
    require(frame['source']=='mumu_native_raw_lossless_png','original_device_frame_required')
    reference=dict(task_id=i['task_id'],request_id=request,frame_id=frame['frame_id'],sha256=frame['sha256'])
    return reference,frame,receipt


def verify(service,target,kind,request,ref,authority_id):
    with service.registry.connect() as db:row=service._row(db,target)
    require(row.get('mode')=='current_entry','independent_current_entry_admission_required')
    g=row['current_entry'];b=row['binding'];plan=json.loads((service.path(target)/'frozen-plan.json').read_bytes())
    resolve(service,g['authorization_ref'],b,g['device_binding'],row['frozen_budget'],plan,dict(task_id=target))
    a=service.normal_quest_entry_authority(target,authority_id)
    require(a['authorization_id']==g['normal_entry_authority_id'] and a['operator']==g['operator'] and
            a['authorization_ref']==g['authorization_ref'] and a['existing_ap_only'] is True and
            a['ap_cost_may_be_unknown'] is True and a['max_entries']==1 and
            all(a[k] is False for k in ('quartz_allowed','command_spells_allowed','apple_input_granted')),
            'current_entry_normal_authority_changed')
    if kind==FIRST_OWNER_FRAME:
        require(request==row['request_id'],'current_entry_original_target_request_required')
        obs=dict(kind=kind,request_id=request,task_id=target)
        frame=receipt=None
    else:
        obs,frame,receipt=original(service,kind,request)
        require(obs['task_id']!=target and frame['binding']['instance_identity'][2]==g['device_binding']['created_timestamp']
                and str(frame['binding']['instance'])=='1','current_entry_original_device_changed')
    expected=dict(target_task_id=target,run_family=row['run_family'],quest_label=g['quest_label'],
        current_team_observation=obs,normal_entry_authority_id=authority_id,operator=g['operator'],
        plan_file_sha256=b['file_sha256'],plan_sha256=b['plan_sha256'],subject=g['device_binding'])
    declaration=resolve_declaration(service,ref,expected)
    marker=dict(route='player_confirmed_current_team',target_task_id=target,source_task_id=obs['task_id'],
        observation=obs,source_kind=kind,declaration_ref=ref,declaration_sha256=digest(declaration),authority_id=authority_id)
    return marker,dict(team_frame=frame,receipt=receipt,declaration=declaration)


def register_current(service,target,kind,request,ref,authority_id):
    marker,_=verify(service,target,kind,request,ref,authority_id)
    with service.registry.transaction() as db:
        row=service._row(db,target)
        if row.get('independent_current_team'):
            require(row['independent_current_team']==marker,'current_team_target_binding_changed')
            return marker
        require(not row.get('independent_s1_source') and not row.get('owner_launch_claimed')
                and not row.get('requires_reconciliation') and not (service.path(target)/'STOP').exists()
                and row['status']=='current_entry_waiting_owner','current_entry_fresh_target_required')
        row['independent_current_team']=marker;service._save(db,row)
    return marker


def recheck(runtime):
    marker,source,_=runtime._s1_handoff
    service=runtime._current_team_service
    with service.registry.connect() as db:
        target=service._row(db,marker['target_task_id'])
    require(target.get('independent_current_team')==marker and not (service.path(target['task_id'])/'STOP').exists(),
            'current_team_target_stopped_or_changed')
    fresh,_=verify(service,target['task_id'],marker['source_kind'],marker['observation']['request_id'],
                   marker['declaration_ref'],marker['authority_id'])
    require(fresh==marker,'current_team_original_declaration_changed')
    if marker['source_kind']==FIRST_OWNER_FRAME:
        actual=stage_owner(runtime.session,target['current_entry']['device_binding'])
        saved=(runtime._state().get('s1_team_received') or {}).get('entry_stage_owner')
        require(same(actual,source['entry_stage_owner']) and (saved is None or same(actual,saved)),
                'current_entry_owner_changed_in_same_stage')


def current_link(runtime,raw,report):
    from team_navigation03_v2 import bind_observed_party
    from s1_effect_pixels import normalized
    from alice_s1_team_equipment import equipment_pixels
    from owned_task_loop import load_native_support
    marker,source,_=runtime._s1_handoff
    recheck(runtime)
    png=runtime.validate_frame(raw);old=source['team_frame']
    require(raw['device_session_id']==runtime.session.session_id and raw['owner']==runtime.session.lease.owner
            and raw['binding']==runtime.session.binding,'current_team_owner_or_device_changed')
    if marker['source_kind']==FIRST_OWNER_FRAME:
        current=source['entry_stage_owner']
        received=runtime._state().get('s1_team_received')
        require(raw['source']=='mumu_native_raw_lossless_png' and raw['capture_encoding']=='native_rgba_v1' and
                type(raw['capture_generation']) is int and raw['capture_generation']==runtime.session.capture_generation and
                (received or raw['capture_generation']==1) and
                all(raw['capture_started'][k]==v for k,v in current['clock'].items()),'current_entry_first_native_frame_required')
    else:
        require(raw['device_session_id']!=old['device_session_id'] and all(raw['binding'][k]==old['binding'][k] for k in DEVICE_KEYS)
                and all(raw['capture_started'][k]==old['capture_started'][k] for k in ('host_id','boot_id','domain_id','source','unit'))
                and raw['capture_started']['now_ms']>old['capture_started']['now_ms'],'current_team_owner_or_device_changed')
    require(report.get('frame_sha256')==raw['sha256'] and report.get('resolution')==raw['resolution']
            and Path(report['source_path']).resolve()==Path(raw['original_path']).resolve()
            and report['scene']=='team_confirmation','current_team_original_pixels_required')
    party=bind_observed_party(report,runtime._state()['handoff']['plan'])
    rows=[r for r in report['slots'] if r.get('support') is True]
    require(len(party['party'] or [])==6 and not party['conflicts'] and sorted(r['slot'] for r in report['slots'])==list(range(1,7))
            and len(rows)==1 and rows[0]['slot']==4 and rows[0]['atlas_id']==205400,'current_team_party_or_support_changed')
    badge=rows[0]['support_evidence']
    require(badge['value'] is True and badge['box'],'current_support_marker_unknown')
    if marker['source_kind']==FIRST_OWNER_FRAME:
        # TeamNavigation03.template detects this badge only in this slot's 230x65 search region.
        x,y,w,h=badge['box'];left=max(0,rows[0]['roi'][0]-7)
        require(w>0 and h>0 and left<=x and x+w<=left+230 and 160<=y and y+h<=225,
                'current_support_marker_outside_same_slot')
    _,support,_=load_native_support()
    gear=equipment_pixels(normalized(png,raw['resolution']),badge['box'],support.reader)
    require(gear.get('craft_essence_id')==9402100 and gear.get('mlb') is True,'current_support_equipment_unknown')
    runtime.validate_frame(raw)
    values=dict(servant_id=205400,craft_essence_id=9402100,mlb=True)
    return dict(status='candidate',route=marker['route'],target_task_id=marker['target_task_id'],
        declaration_sha256=marker['declaration_sha256'],authority_id=marker['authority_id'],
        current_team_frame_id=raw['frame_id'],current_team_sha256=raw['sha256'],team_slot=4,
        selected_support=dict(candidate_id='team-slot-4:'+marker['declaration_sha256'],values=values,
            field_evidence_ids={k:raw['sha256'] for k in values}),team_equipment=gear,
        effect_confirmed=None,exclusive_continuity=None,accepted=False)


def matches(state,frame):
    marker=state['confirmed_current_team']
    link=frame.get('selection_continuity') or {};chosen=frame.get('selected_support') or {}
    raw=frame.get('owned_frame') or {};permission=frame.get('normal_entry_permission') or {}
    return (state.get('initial_entry') is True and state.get('last_support') is None and
        marker['route']==link.get('route')=='player_confirmed_current_team' and
        all(link.get(k)==marker[k] for k in ('target_task_id','declaration_sha256','authority_id')) and
        permission.get('authorization_id')==marker['authority_id'] and permission.get('existing_ap_only') is True and
        link.get('team_slot')==4 and link.get('current_team_frame_id')==frame['frame_id']==raw.get('frame_id') and
        link.get('current_team_sha256')==raw.get('sha256') and chosen==link.get('selected_support') and
        chosen.get('candidate_id')=='team-slot-4:'+marker['declaration_sha256'] and
        same(chosen.get('values'),dict(servant_id=205400,craft_essence_id=9402100,mlb=True)) and
        chosen.get('field_evidence_ids')=={k:raw['sha256'] for k in chosen['values']})
