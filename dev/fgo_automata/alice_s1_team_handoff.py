"""Bind a completed independent S1 selection to a separately admitted player's first entry."""
import argparse
from contextlib import contextmanager
from tempfile import mkdtemp
from shutil import rmtree
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import sys

if __name__=='__main__':
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'codex_bridge'))

from execution_entry_reconcile import DEVICE_KEYS
from execution_native import require
from execution_pages import digest
from execution_trial import normal_entry_authority
from s1_handoff_source import validate_source


def _source(service,db,task_id,request):
    src=service._row(db,task_id)
    require(src['request_id']==request and not (service.path(task_id)/'STOP').exists(),'s1_source_stopped_or_wrong_request')
    return validate_source(src)


def register(service, destination, source_request, authority_id):
    """Register only ancestry. Native input still requires the destination trial and original AP authority."""
    inspected=service.inspect_s1_support(source_request)
    src_id=inspected['task_id']
    require(inspected['original_request_id']==source_request and src_id!=destination,'original_distinct_s1_task_required')
    authority=service.normal_quest_entry_authority(destination,authority_id)
    require(authority['permission']=='normal_quest_entry' and authority['existing_ap_only'] is True and
            authority['ap_cost_may_be_unknown'] is True and
            all(authority[k] is False for k in ('quartz_allowed','command_spells_allowed','apple_input_granted')),
            'destination_existing_ap_authority_required')
    with service.registry.transaction() as db:
        row=service._row(db,destination);src=service._row(db,src_id)
        source=_source(service,db,src_id,source_request)
        require(row['mode']=='trial' and row['binding']==src['binding'] and row['run_family']!=src['run_family']
                and authority['run_family']==row['run_family'] and authority['authorization_ref']!=src['s1_support']['authorization_ref'],
                'independent_destination_scope_or_authority_changed')
        marker=dict(source_task_id=src_id,source_request=source_request,operation_id=source['operation_id'],
            source_team_sha256=source['team_frame']['sha256'],source_row_sha256=source['support_frame']['sha256'],
            authority_id=authority_id,target_task_id=destination)
        existing=row.get('independent_s1_source')
        if existing is not None:
            require(existing==marker,'target_already_bound_to_other_selection')
            return deepcopy(existing)
        require(not row.get('owner_launch_claimed') and not row.get('requires_reconciliation') and
                row['status'] not in ('stopped','failed','completed') and not (service.path(destination)/'STOP').exists(),
                'fresh_independent_target_required')
        require(not db.execute("""SELECT 1 FROM tasks
            WHERE json_extract(body,'$.independent_s1_source.operation_id')=?""",(marker['operation_id'],)).fetchone(),
                's1_selection_already_assigned_to_another_target')
        row['independent_s1_source']=marker;service._save(db,row)
    return deepcopy(marker)


def prepare(runtime):
    """Read the target registry before first capture; no side effects for other tasks."""
    from task_service import TaskService
    from execution_entry_reconcile import load_reader
    service=TaskService(runtime.bridge.store.directory.parent.parent)
    state=runtime._check();tid=state['task_id']
    with service.registry.connect() as db:
        target=service._row(db,tid);marker=target.get('independent_s1_source')
        current=target.get('independent_current_team')
        if not (marker or current):return
        if not current:source=_source(service,db,marker['source_task_id'],marker['source_request'])
    if current:
        from current_team_entry01 import verify,FIRST_OWNER_FRAME,stage_owner
        require(not marker,'ambiguous_first_entry_source')
        marker,source=verify(service,tid,current['source_kind'],current['observation']['request_id'],current['declaration_ref'],current['authority_id'])
        require(marker==current,'current_team_declaration_or_source_changed')
        if marker['source_kind']==FIRST_OWNER_FRAME:
            require(runtime.session.capture_generation==0,'current_entry_owner_already_captured')
            source['entry_stage_owner']=stage_owner(runtime.session,target['current_entry']['device_binding'])
    if not current:require(marker['target_task_id']==tid and marker['operation_id']==source['operation_id'] and
            marker['source_team_sha256']==source['team_frame']['sha256'] and
            marker['source_row_sha256']==source['support_frame']['sha256'],'s1_source_record_changed')
    grant=state['supervised_trial']['authorization']
    normal=normal_entry_authority(runtime,grant,remaining=True)
    require(normal and normal['authorization_id']==marker['authority_id'] and grant['initial_scene']=='team_confirmation'
            and grant['leaf_limits'].get('enter_quest') and grant['costs']['refills']==0,'destination_trial_or_authority_changed')
    decl=state.get('player_entry_declaration') or {};d=decl.get('declaration') or {}
    require(decl.get('sha256')==digest(d) and d.get('task_binding')==runtime.task_binding and
            d.get('entry_mode')=='player_selected_initial' and d.get('region')=='JP' and d.get('allow_apples') is False
            and d.get('quest_label')==state['handoff']['plan']['quest_reentry']['quest_identity'],
            'destination_player_route_declaration_required')
    if current:
        require(d.get('authorization_ref')==target['current_entry']['authorization_ref'],'current_target_quest_grant_changed')
        from owned_task_loop import load_native_support
        load_native_support()
        runtime._current_team_service=service
    for frame in (() if current else (source['support_frame'],source['team_frame'])):
        path=Path(frame['original_path']).resolve()
        require(path.is_relative_to((service.path(marker['source_task_id'])/'owner01').resolve()) and
                sha256(path.read_bytes()).hexdigest()==frame['sha256'],'s1_source_pixels_changed')
    load_reader('select_support')  # Load fixed Team templates before timing the destination capture.
    runtime._s1_handoff=(deepcopy(marker),source,decl['sha256'])


def active_target_proof(runtime):
    """The verified current owner may open/return its equipment inspection under the existing trial."""
    handoff=getattr(runtime,'_s1_handoff',None)
    if handoff is None:return False
    marker,source,decl=handoff
    entry=getattr(runtime,'entry_session',None)
    state=runtime._check();row=state.get('s1_team_received') or {}
    return bool(entry and row.get('marker')==marker and row.get('target_binding')==runtime.task_binding
                and row.get('target_owner')==runtime.session.lease.owner and row.get('entry_context')==entry.state['context']
                and row.get('declaration_sha256')==decl==(state.get('player_entry_declaration') or {}).get('sha256')
                and entry.state.get('initial_entry') is True and (
                    entry.state.get('confirmed_current_team')==marker and entry.state.get('last_support') is None
                    if marker.get('route')=='player_confirmed_current_team' else entry.state.get('last_support')==source['selection'])
                and (state.get('supervised_trial') or {}).get('authorization',{}).get('normal_entry_authorization',{}).get(
                    'authorization_id')==marker['authority_id'])


def current_link(runtime,raw,report):
    """Reread the original portrait against the current Team and independently verify the equipment."""
    from instance1_s1_vision01 import team_fields
    from team_navigation03_v2 import portrait_link,bind_observed_party
    from alice_s1_team_equipment import read_linked_slot
    from owned_task_loop import load_native_support
    from support_policy import match_support,freeze_support
    marker,source,_=runtime._s1_handoff
    if marker.get('route')=='player_confirmed_current_team':
        from current_team_entry01 import current_link as read_current
        return read_current(runtime,raw,report)
    current=runtime.validate_frame(raw)
    old=source['team_frame'];sel=source['selection'];before=source['support_frame']
    require(raw['device_session_id']==runtime.session.session_id and raw['owner']==runtime.session.lease.owner and
            raw['device_session_id']!=old['device_session_id'] and raw['binding']==runtime.session.binding and
            all(raw['binding'][k]==old['binding'][k] for k in DEVICE_KEYS) and
            all(raw['capture_started'][k]==old['capture_started'][k] for k in ('host_id','boot_id','domain_id','source','unit')) and
            raw['capture_started']['now_ms']>old['capture_started']['now_ms'],'s1_handoff_device_or_scene_clock_changed')
    require(report.get('frame_sha256')==raw['sha256'] and report.get('scene')=='team_confirmation'
            and Path(report['source_path']).resolve()==Path(raw['original_path']).resolve(),'current_team_pixels_required')
    plan=runtime._state()['handoff']['plan']
    party=bind_observed_party(report,plan)
    require(party['party'] and not party['conflicts'] and match_support(freeze_support(plan),sel)['status']=='match',
            'current_frozen_party_or_support_changed')
    link=portrait_link(before['original_path'],raw['original_path'],sel,report['slots'])
    require(link.get('before_sha256')==before['sha256'] and link.get('after_sha256')==raw['sha256'],'current_portrait_source_mismatch')
    fields=team_fields(report,link,sel['values'])
    require(fields['slot']==source['team']['slot'],'current_SUPPORT_slot_changed')
    _,reader,_=load_native_support()
    equipment=read_linked_slot(current,report,link,before['sha256'],reader.reader)
    require(equipment.get('craft_essence_id')==9402100 and type(equipment['craft_essence_id']) is int and
            equipment.get('mlb') is True,'current_SUPPORT_equipment_unknown_or_changed')
    visible=dict(servant_id=fields['current_pixels']['servant_id'],craft_essence_id=9402100,mlb=True)
    selected=dict(row_id=sel['row_id'],candidate_id=sel['candidate_id'],selectable=True,values=visible,
        id_namespaces=sel['id_namespaces'],field_evidence_ids={k:raw['sha256'] for k in visible})
    runtime.validate_frame(raw)
    return dict(status='candidate',action_id=source['operation_id'],selected_support=selected,team_slot=fields['slot'],
        source_frame_sha256=before['sha256'],portrait_link=link,current_team_frame_id=raw['frame_id'],current_team_sha256=raw['sha256'],
        team_equipment=equipment,source_task_id=marker['source_task_id'],target_task_id=marker['target_task_id'],
        policy_at_selection=dict(row=sel,source_frame_id=before['frame_id'],select_action_id=source['operation_id'],
            semantics='past_same_row_NP_and_skill_values'),accepted=False,current_clock=None)


@contextmanager
def staged_entry(store,attempt):
    """SQLite publishes the sole accepted session path. A partial directory cannot claim the attempt."""
    work=Path(mkdtemp(dir=store.directory,prefix='entry-'+attempt+'-'))
    path=work/'session'
    try:
        yield path
    except BaseException:
        with store.connect() as db:
            committed=store.state(db).get('entry_session_path')==str(path)
        if not committed:rmtree(work)
        raise


def receive(runtime,raw):
    from quest_reentry import ReentrySession
    from execution_entry_reconcile import load_reader
    from team_native_projection03_v1 import native_source_evidence
    from support_debug_scope import effective
    marker,source,decl=runtime._s1_handoff
    require(runtime.mode=='production' and raw['source']=='mumu_native_raw_lossless_png','current_owned_team_source_required')
    s=runtime._check()
    require(not getattr(runtime,'entry_session',None) and s['phase'] in ('awaiting_observation','regular')
            and s['cursor']==0 and not s['used_actions'] and not s['pending_operation'] and not s.get('s1_team_received'),
            's1_target_already_started')
    png=runtime.validate_frame(raw)
    if source.get('entry_stage_owner'):
        # The dedicated S2 owner validates the same captured bytes while its Team reader examines the PNG.
        from concurrent.futures import ThreadPoolExecutor
        import cv2
        reader,_=load_reader('select_support')
        threads=cv2.getNumThreads()
        cv2.setNumThreads(4)
        try:
            with ThreadPoolExecutor(max_workers=1) as worker:
                proof=worker.submit(native_source_evidence,runtime.session,raw,png)
                report=reader.analyze(raw['original_path'])
                source_sha=proof.result()['original_sha256']
        finally:cv2.setNumThreads(threads)
        require(source_sha==raw['sha256'],'s1_current_native_source_changed')
    else:
        require(native_source_evidence(runtime.session,raw,png)['original_sha256']==raw['sha256'],
                's1_current_native_source_changed')
        reader,_=load_reader('select_support')
        report=reader.analyze(raw['original_path'])
    link=current_link(runtime,raw,report)
    context=dict(run_id=s['session_id'],quest_attempt_id=s['quest_attempt_id'],identity_generation=s['party_generation'])
    current=marker.get('route')=='player_confirmed_current_team'
    with staged_entry(runtime.bridge.store,s['quest_attempt_id']) as path,runtime.bridge.store.transaction() as db:
        runtime.validate_frame(raw);now=runtime.session.clock()
        state=runtime.bridge.store.state(db)
        require(not state.get('s1_team_received') and not getattr(runtime,'entry_session',None),'s1_target_already_started')
        entry=ReentrySession.create(state['handoff']['plan'],context,path,now['now_ms'],support_snapshot=effective(runtime))
        require(not entry.state['contract']['blockers'],'s1_target_frozen_plan_blocked')
        entry.state.update(initial_entry=True,entry_count=0,phase='team',recovery_started_ms=now['now_ms'],
            last_support=None if current else deepcopy(source['selection']),owned_runtime_required=True,
            initial_route_declaration=dict(kind='player_selected_initial_entry',declaration_sha256=decl,visual_verified=False))
        if current:
            entry.state['confirmed_current_team']=deepcopy(marker)
            entry.record('declared_current_team_received',declaration_sha256=marker['declaration_sha256'],current_frame=raw['frame_id'])
        else:entry.record('independent_selection_received',source_task_id=marker['source_task_id'],operation_id=source['operation_id'])
        entry.save()
        runtime.validate_frame(raw)
        now=runtime.session.clock()
        require(0<=now['now_ms']-raw['capture_started']['now_ms']<=1500,'s1_target_team_consumer_expired')
        receipt=dict(marker=marker,target_binding=runtime.task_binding,target_owner=runtime.session.lease.owner,
            entry_context=context,declaration_sha256=decl,current_link=link,frame_id=raw['frame_id'],sha256=raw['sha256'],
            current_team_report=report,current_team_path=raw['original_path'],
            capture_started=raw['capture_started'],consumed_at=now,elapsed_ms=now['now_ms']-raw['capture_started']['now_ms'])
        if current:
            receipt.update(player_team_declaration=source['declaration'],effect_confirmed=None)
            if 'entry_stage_owner' in source:
                receipt.update(entry_stage_owner=source['entry_stage_owner'],prior_selection_attribution=None)
            else:receipt['historical_receipt']=source['receipt']
        else:receipt['source_native_receipt']=source['native_receipt']
        state.update(entry_trigger=state['reason'],phase='entry',reason='initial_entry',entry_session_path=str(path),
            s1_team_received=receipt)
        runtime.bridge.store.save(db,state)
        event='declared_current_team_received' if current else 'independent_s1_team_received'
        runtime.bridge.store.event(db,event,source_task_id=marker['source_task_id'],
            operation_id=source.get('operation_id'),current_frame=raw['frame_id'],input_count=0)
        if current:
            from current_team_entry01 import recheck
            recheck(runtime)
        runtime.validate_frame(raw)
    runtime.entry_session=entry
    return receipt


def main():
    from task_service import TaskService
    from task_bootstrap import scope_template,validate_scope,write
    parser=argparse.ArgumentParser(description='Bind a completed independent S1 observation to an existing fresh entry task.')
    for arg in ('root','target-task','source-request','normal-entry-authority'):parser.add_argument('--'+arg,required=True)
    parser.add_argument('--source-kind',choices=('returned_selection','current_team_observation','target_owner_first_frame'))
    parser.add_argument('--current-team-declaration')
    parser.add_argument('--write-scope',type=Path)
    parser.add_argument('--install',type=Path)
    args=parser.parse_args()
    if bool(args.install)!=bool(args.write_scope):parser.error('--write-scope and --install must be supplied together')
    service=TaskService(args.root)
    if bool(args.source_kind)!=bool(args.current_team_declaration):parser.error('current source kind and declaration are required together')
    if args.source_kind:
        from current_team_entry01 import register_current
        result=register_current(service,args.target_task,args.source_kind,args.source_request,args.current_team_declaration,args.normal_entry_authority)
    else:result=register(service,args.target_task,args.source_request,args.normal_entry_authority)
    if args.write_scope:
        authority=service.normal_quest_entry_authority(args.target_task,args.normal_entry_authority)
        owner=scope_template(service,args.target_task)
        remaining=service.family_budget(args.target_task)['remaining']['timeout_ms']
        now=owner['issued']
        owner.update(permission='supervised_entry_local',operator=authority['operator'],
            user_authorization_ref=authority['authorization_ref'],max_frames=12,
            expires=dict(now,now_ms=now['now_ms']+min(90000,remaining)))
        owner['device_config'].update(install=str(args.install.resolve()),instance=1,binding_query='bundled_v1',
            capture_encoding='mumu_native_rgba_v1')
        plan=json.loads((service.path(args.target_task)/'frozen-plan.json').read_bytes())
        owner['local_execution']=dict(stop_at='enter_quest_then_capture_once',support_policy=None,ap_amendment_id=None,
            normal_entry=dict(authorization_id=args.normal_entry_authority),
            entry=dict(quest_label=plan['quest_reentry']['quest_identity'],entry_mode='player_selected_initial',region='JP',allow_apples=False),
            lifecycle=dict(close=0,launch=0,failure_branch='either',stop_at='reconciled'),
            trial=dict(max_inputs=3,initial_scene='team_confirmation',action_refs=[],
                leaf_limits=dict(team_open_master_equipment=1,team_return_master_equipment=1,enter_quest=1),
                costs=dict(ap=0,entries=1,retreats=0,refills=0,quartz=0,command_spells=0),
                stop_at=dict(kind='after_capture',action_ref='enter_quest',max_frames=1)))
        validate_scope(service,args.target_task,owner)
        write(args.write_scope,owner)
        result=dict(result,scope_file=str(args.write_scope.resolve()))
    print(json.dumps(result,ensure_ascii=False))

if __name__=='__main__':
    main()
