"""The dedicated S1 host owns one admission, one selection and its first Team observation."""
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import threading

from clock_contract import read_clock
from device_session import command, OwnedAdbTransport
from execution_trial import install, reserve
from quest_reentry import ReentrySession, contract
from reentry_native import ReentryNativeAdapter
from s1_dispatch_window import check_dispatch_window
from s1_owner_claim import claim
from store import Store
from support_s0_host01 import DOMAINS, bind, check_task, in_window, need


def event(runtime, operation, scene):
    state=runtime._check()
    runtime.bind_event(dict(event_id=operation+':'+scene,kind='entry_navigation',action_refs=[],turn_id=None,
        layout_id='support_to_team',scene=scene,entities={},identity_generation=state['party_generation'],
        party_generation=state['party_generation'],card_generation=state['card_generation'],
        collector_generation=runtime.generation))


def install_grant(runtime, grant, scope):
    session=runtime.session
    install(runtime,dict(schema='automata-supervised-trial-1',task_binding=runtime.task_binding,scope=runtime.scope,
        owner=session.lease.owner,device=session.binding,clock={k:session.clock()[k] for k in ('host_id','boot_id','domain_id','unit')},
        expires_ms=scope['expires']['now_ms'],operator='00',authorization_ref=grant['authorization_ref'],
        evidence_kind='supervised_real' if runtime.mode=='production' else 'offline_fixture',
        leaf_limits={'select_support':1},max_inputs=1,action_refs=[],initial_scene='support_list',
        stop_at=dict(kind='after_effect',action_ref='select_support'),
        costs=dict(ap=0,entries=0,retreats=0,refills=0,quartz=0,command_spells=0)))


def capture_support(runtime, plan, policy, operation, reader, pins):
    from home_navigation01 import captured_pixels
    from support_native_overlap01 import verify_unpublished_source, verified_source_after_publication
    def pixels(path,fid):
        generation=operation+':'+fid
        report=reader.analyze(path,plan,list_generation=generation,support_snapshot=policy)
        return dict(reader_pins=pins,role='support_list',pixels=dict(report=report,list_generation=generation))
    pixels.source_probe=lambda frame:verify_unpublished_source(runtime.session,frame)
    raw=runtime.capture(operation+':support',_local_pixels=pixels)
    source=verified_source_after_publication(runtime,raw,runtime.validate_frame(raw))
    need(source['original_sha256']==raw['sha256'],'s1_support_source_changed')
    bundle,_=captured_pixels(raw,pins,'support_list')
    need(bundle['list_generation']==operation+':'+raw['frame_id'],'s1_generation_changed')
    return raw,bundle['report']


def retained(frame):
    # The complete native frame sidecar stays with the original session.
    return {k:deepcopy(v) for k,v in frame.items() if k!='local_pixel_analysis'}


def select_once(service, task, scope, runtime, plan, readers, fixture):
    from support_policy import match_support
    from instance1_s1_vision01 import select_row, read_team
    session=runtime.session
    tid=task['task_id']
    op=task['s1_attempt']['operation_id']
    grant=task['s1_support']
    binding=bind(session,grant['device_binding'])
    definition=contract(plan)
    policy=definition['support_snapshot']
    need(plan['support_conditions']==grant['support_conditions'],'s1_support_policy_changed')
    install_grant(runtime,grant,scope)
    event(runtime,op,'support_list')
    if fixture is None:
        raw,report=capture_support(runtime,plan,policy,op,*readers)
    else:
        raw=runtime.capture(op+':support')
        need(raw['source']=='synthetic_test_double','s1_fixture_frame_required')
        report=fixture.support(raw,op+':'+raw['frame_id'],policy)
    runtime.validate_frame(raw)
    generation=op+':'+raw['frame_id']
    selection=select_row(report,raw,generation)
    need(selection['frame_id']==raw['frame_id'] and selection['frame_sha256']==raw['sha256'] and
         selection['list_generation']==generation and match_support(policy,selection)['status']=='match',
         's1_frozen_support_no_match')
    quest=definition['settings']['quest_identity']
    target=dict(row_id=selection['row_id'],candidate_id=selection['candidate_id'],list_generation=generation)
    context=dict(run_id=runtime.task_binding['session_id'],quest_attempt_id=runtime.task_binding['quest_attempt_id'],
                 identity_generation=runtime.event['identity_generation'])
    ticket=dict(action_id=op,kind='select_support',policy_sha256=policy['sha256'],context=context,
                captured_ms=raw['capture_started']['now_ms'],quest_identity=quest,target=target)
    source='supervised_current_pixels' if fixture is None else 'synthetic_test_double'
    f=dict(**context,owned_frame=raw,resolution=raw['resolution'],frame_id=raw['frame_id'],region='JP',
           plan_sha256=definition['plan_sha256'],quest_identity=quest,captured_ms=ticket['captured_ms'],
           native_evidence_kind=source,source=source,scene='support_list',list_generation=generation,
           support_rows=[selection],controls=[dict(role='select_support',binding=dict(quest_identity=quest,**target),
           frame_id=raw['frame_id'],evidence_id=selection['selection_evidence_id'],enabled=True,rect=selection['rect'])])
    runtime._pin_native(f)
    entry=ReentrySession(service.path(tid),dict(plan=plan,contract=definition,pending=ticket,last_support=selection))
    runtime.entry_session=entry

    def current(t):
        check_task(service,t)
        need(t['s1_support']==grant and t['s1_attempt']['operation_id']==op and bind(session,grant['device_binding'])==binding,
             's1_grant_or_owner_changed')
        now=session.clock()
        in_window(scope,now)
        return now

    def window(t):
        now=current(t)
        a=t['s1_attempt']
        need(all(now[k]==raw['capture_started'][k] for k in DOMAINS),'s1_clock_domain_changed')
        check_dispatch_window(raw['capture_started']['now_ms'],now['now_ms'],scope['expires']['now_ms'],
            session.lease.owner['lease_id'],binding['owner']['lease_id'],generation,a['selection']['list_generation'])
        need(a['selection']==selection and a['ticket']==ticket,'s1_selection_or_ticket_changed')
        return now

    with service.registry.transaction() as db:
        t=service._row(db,tid)
        a=t['s1_attempt']
        need(a['status']=='reserved','s1_attempt_already_claimed')
        a.update(status='selection_intent',binding=binding,support_frame=retained(raw),selection=selection,ticket=ticket)
        a['intent_at']=window(t)
        service._save(db,t)
        window(t)

    def before(tkt,value,point):
        runtime.validate_frame(raw)
        with service.registry.transaction() as db:
            t=service._row(db,tid)
            a=t['s1_attempt']
            need(a['status']=='selection_intent' and a['ticket']==tkt,'s1_duplicate_input_reservation')
            window(t)
            reserve(runtime,op,'select_support',None,value,point)
            a.update(status='dispatch_reserved',input_reserved=True,point=[int(v) for v in point])
            service._save(db,t)
            window(t)
        runtime._input_permit=dict(frame_id=raw['frame_id'],point=[int(v) for v in point])

    def at_send(value,point,sequence):
        with service.registry.transaction() as db:
            t=service._row(db,tid)
            a=t['s1_attempt']
            need(a['status']=='dispatch_reserved' and a['point']==point and value['frame_id']==raw['frame_id'],
                 's1_native_dispatch_already_claimed')
            a.update(status='native_intent',command_sequence=sequence,native_intent_at=window(t))
            service._save(db,t)
            window(t)
        # Commit can itself take time. This sample is returned only with the native receipt.
        at=window(t)
        return dict(operation_id=op,at=at,elapsed_ms=at['now_ms']-raw['capture_started']['now_ms'])

    transport=OwnedAdbTransport(session,raw['resolution'],synthetic=fixture is not None,at_native_send=at_send)
    def verified(value,unused_ticket):
        runtime.validate_native_source(value)
        return True
    adapter=ReentryNativeAdapter(entry,transport,lambda:f,lambda:session.clock()['now_ms'],
        lambda:session.cancel.is_set() or (service.path(tid)/'STOP').exists(),verified,before)
    runtime._input_permit=dict(frame_id=raw['frame_id'],point=None)
    try:
        response=adapter.dispatch(ticket)
        returned=session.clock()
    finally:
        runtime._input_permit=None
    with service.registry.transaction() as db:
        t=service._row(db,tid)
        a=t['s1_attempt']
        cmd=response['native_command']
        need(a['status']=='native_intent' and cmd['sequence']==a['command_sequence'] and
             cmd['boundary']['operation_id']==op and response['kind']=='native_call_returned' and
             response['command_kind']=='tap' and response['actual_device_dispatch']==(fixture is None),
             's1_original_native_return_required')
        a.update(status='native_returned',native_receipt=response,native_returned_at=returned)
        if fixture is None:t['game_actions']=1
        service._save(db,t)
    # A successfully returned native call permits exactly one new Team observation.
    current(t)
    event(runtime,op,'team_confirmation')
    after=runtime.capture(op+':team')
    need(after['frame_id']!=raw['frame_id'] and after['device_session_id']==raw['device_session_id']==session.session_id and
         after['binding']==raw['binding']==session.binding and after['owner']==raw['owner']==binding['owner'] and
         all(after['capture_started'][k]==returned[k]==raw['capture_started'][k] for k in DOMAINS) and
         returned['now_ms']<=after['capture_started']['now_ms'],'s1_team_frame_not_after_original_return')
    with service.registry.transaction() as db:
        t=service._row(db,tid)
        a=t['s1_attempt']
        need(a['status']=='native_returned' and a['native_receipt']==response,'s1_team_operation_changed')
        a.update(status='team_reading',team_frame=retained(after))
        service._save(db,t)
    def team_binding(t):
        a=t['s1_attempt']
        need(a['operation_id']==op and a['team_frame']==retained(after) and a['native_receipt']==response,
             's1_team_binding_changed')

    def team_clock(t,committing=False):
        check_task(service,t,committing=committing)
        need(bind(session,grant['device_binding'])==binding,'s1_team_owner_changed')
        runtime.validate_frame(after)
        clock=session.clock()
        in_window(scope,clock)
        elapsed=clock['now_ms']-after['capture_started']['now_ms']
        need(all(clock[k]==after['capture_started'][k] for k in DOMAINS) and 0<=elapsed<=1500,'s1_team_frame_expired')
        return clock,elapsed

    team=None
    try:
        data=runtime.validate_frame(after)
        if fixture is None:
            from team_native_projection03_v1 import native_source_evidence
            need(native_source_evidence(session,after,data)['original_sha256']==after['sha256'],'s1_team_source_changed')
        else:
            need(after['source']=='synthetic_test_double','s1_fixture_frame_required')
        team=read_team(raw,after,selection,operation_id=op,dispatched_ms=cmd['boundary']['at']['now_ms'],
            native_returned_ms=returned['now_ms'])
        with service.registry.transaction() as db:
            t=service._row(db,tid);a=t['s1_attempt']
            team_binding(t)
            need((team.get('operation_id'),team.get('team_frame_id'),team.get('team_sha256'))==
                 (op,after['frame_id'],after['sha256']),'s1_team_reader_operation_or_frame_changed')
            need(a['status']=='team_reading' and team['status']=='observed',team.get('reason') or 's1_team_unknown')
            clock,elapsed=team_clock(t)
            a.update(status='team_observed',team=team,team_consumption=dict(operation_id=op,frame_id=after['frame_id'],
                sha256=after['sha256'],capture_started=after['capture_started'],consumed_at=clock,elapsed_ms=elapsed))
            t.update(status='completed')
            service._save(db,t)
            last,_=team_clock(t,committing=True)
            need(last['now_ms']>=clock['now_ms'],'s1_team_clock_reversed')
    except Exception as exc:
        with service.registry.transaction() as db:
            t=service._row(db,tid);team_binding(t);a=t['s1_attempt']
            need(a['status']=='team_reading','s1_team_already_final')
            a.update(status='team_unknown',team=team,failure=str(exc))
            t.update(status='stopped' if (service.path(tid)/'STOP').exists() else 'failed',requires_reconciliation=True)
            service._save(db,t)
    return deepcopy(a)


def run_selection(service,task_id,scope,*,session_factory=None,fixture_reader=None):
    from task_bootstrap import validate_scope
    from turn_plan import load_plan
    from owned_task_loop import load_native_support
    need((session_factory is None)==(fixture_reader is None),'s1_fixture_pair_required')
    folder=service.directory/'session-host'
    with Store(folder).owner():
        task,_=validate_scope(service,task_id,scope)
        need((task.get('startup') or {}).get('scope_sha256'),'s1_original_owner_request_required')
        if task.get('s1_attempt'):return dict(status='inspect_only',s1_attempt=task['s1_attempt'],device_dispatch=False)
        prior=folder/'state.json'
        if prior.exists():
            h=json.loads(prior.read_bytes())
            need(h.get('phase')=='stopped' and h.get('owner_released') is True and
                 all(h.get(k) is False for k in ('device_connected','owner_attached','lease_held')),'s1_prior_host_busy')
        path=Path(task['frozen_path'])
        need(hashlib.sha256(path.read_bytes()).hexdigest()==task['s1_support']['file_sha256'],'s1_frozen_file_changed')
        plan=load_plan(path)
        readers=load_native_support()[1:] if fixture_reader is None else None
        task=claim(service,task_id,scope,read_clock)
        need(task is not None,'s1_inspect_original_claim')
        session=None
        try:
            cfg=scope['device_config']
            if session_factory is None:
                from launcher import open_device_session
                session=open_device_session(cfg['install'],cfg['instance'],command_timeout_seconds=cfg.get('command_timeout_seconds',15),
                    capture_encoding=cfg['capture_encoding'],binding_query=cfg['binding_query'],directory=service.path(task_id)/'owner01',
                    deadline=scope['expires'],expected_created_timestamp=task['s1_support']['device_binding']['created_timestamp'])
            else:
                session=session_factory()
            need((session.runner is command)==(fixture_reader is None),'s1_fixture_on_live_device')
            bind(session,task['s1_support']['device_binding'])
            check_task(service,task)
            in_window(scope,session.clock())
            runtime=service.executor.attach_owned_runtime(task_id,session,task['binding']['scope'],
                mode='production' if fixture_reader is None else 'offline')
            done=threading.Event()
            def watch_stop():
                while not done.wait(.05):
                    if (service.path(task_id)/'STOP').exists() or session.clock()['now_ms']>=scope['expires']['now_ms']:
                        session.stop()
                        return
            watch=threading.Thread(target=watch_stop,daemon=True);watch.start()
            try:
                with session.mutex:return select_once(service,task,scope,runtime,plan,readers,fixture_reader)
            finally:
                done.set();watch.join()
        except Exception as exc:
            with service.registry.transaction() as db:
                t=service._row(db,task_id)
                t['s1_attempt'].update(failure=str(exc),ended_from=t['s1_attempt']['status'],status='stopped_unknown')
                t.update(status='stopped' if (service.path(task_id)/'STOP').exists() else 'failed',requires_reconciliation=True)
                service._save(db,t)
            raise
        finally:
            if session is not None:
                session.disconnect()
                with service.registry.transaction() as db:
                    t=service._row(db,task_id)
                    t['s1_attempt']['owner_released']=not session.lease.held()
                    service._save(db,t)
