"""Original 01 launcher workflow, holding ONE original DeviceSession/runtime.

Initial deployable scope is bounded connect/observe, never an input grant.
Unknown fields stop this local loop; no synthetic frame or model fallback.
"""
from copy import deepcopy
from repeat_entry01 import is_repeat_select
from pathlib import Path
import sys
import hashlib
import threading
import uuid

APP=Path(__file__).resolve().parent
sys.path.insert(0,str(APP.parent/'codex_bridge'))
from task_service import TaskService
from task_bootstrap import validate_scope,write
from task_session import SessionHost,SessionClient,serve_existing_owner,READ_T1
from contextlib import nullcontext
from execution_entry_reconcile import open_detail_reader_scope
from task_runs import family_rows,usage
from monitor_reader import load_json

LOCAL_T1_SCOPE_SCHEMA='automata-supervised-t1-local-1'
LOCAL_SUPPORT_SCOPE_SCHEMA='automata-supervised-support-local-1'
LOCAL_ENTRY_SCOPE_SCHEMA='automata-supervised-entry-local-1'
LOCAL_TEAM_SCOPE_SCHEMA='automata-supervised-team-local-1'
ENTRY_POSTSTATE_SCOPE_SCHEMA='automata-entry-poststate-readonly-1'


def observe_existing_child(request_file, *, session_factory=None, fixture_reader=None):
    """One formally charged S0 review before executor attachment; no game runtime.

    Reuses the original host lock, device factory, review and attach_entry.
    A consumed checkpoint is attached only to this read-only holder. Paused
    task state stays paused; no NativeStepRunner/trial/input is constructed.
    """
    from store import Store
    from types import SimpleNamespace
    from clock_contract import read_clock
    from execution_entry_continue import review_existing_child_support, attach_entry
    request=load_json(Path(request_file).read_bytes())
    if set(request)!={'root','request'}:raise ValueError('child_support_launch_shape')
    q=request['request'];ident=q['request_id']
    if not isinstance(ident,str) or not ident.isalnum() or len(ident)>32:
        raise ValueError('child_support_short_id_required')
    directory=Path(request['root'])/'tasks'/q['child_task_id']/('s0-'+ident)
    if len(str(directory.resolve()/'device'/'capture-intent.json'))>240:
        raise ValueError('child_support_evidence_path_too_long')
    if session_factory is None and fixture_reader is not None:
        raise ValueError('fixture_reader_forbidden_on_device')
    from registration import operator_s0_time_source
    service=TaskService(request['root'],s0_time_source=operator_s0_time_source(request['root']))
    service.inspect_entry_continuation(q['continuation_id'])
    reservation=service.reserve_child_support_observation(q)
    # Same-ID/lost replies never reconnect, even if the first caller failed
    # between reservation and claim. Explicit inspection is the only retry.
    marker=directory/'owner-intent.json'
    with Store(service.directory/'session-host').owner():
        value=service.inspect_child_support_observation(ident)
        if value['status']!='reserved' or value['settlement'] is not None or marker.exists():
            return dict(status='inspect_only',observation=value,device_dispatch=False)
        directory.mkdir(parents=True,exist_ok=True)
        with marker.open('x',encoding='utf8') as f:
            __import__('json').dump(dict(request_id=ident,request=q,automatic_retry=False),f)
        session=None;timer=None;outcome='failed';claim_id=None
        try:
            if session_factory is None:
                from launcher import open_device_session
                c=q['device_config']
                session_factory=lambda:open_device_session(c['install'],c['instance'],
                    command_timeout_seconds=c['command_timeout_seconds'],binding_query=c['binding_query'],
                    capture_encoding=c['capture_encoding'],directory=directory/'device',deadline=q['expires'])
            session=session_factory()
            seconds=(q['expires']['now_ms']-session.clock()['now_ms'])/1000
            if seconds<=0:raise ValueError('observation_expired_before_review')
            timer=threading.Timer(seconds,session.stop);timer.daemon=True;timer.start()
            review_existing_child_support(service,ident,session,fixture_reader=fixture_reader)
            bridge=service._bridge(q['child_task_id'])
            with bridge.store.connect() as db:state=bridge.store.state(db)
            holder=SimpleNamespace(session=session,bridge=bridge)
            attach_entry(holder,state,s0_service=service)
            outcome='committed'
            return dict(status='readonly_support_checkpoint_attached',request_id=ident,
                entry_phase=holder.entry_session.state['phase'],input_granted=False,
                task_remains_paused=True,automatic_resume=False)
        finally:
            if timer:timer.cancel()
            try:
                if session:
                    try:session.stop()
                    finally:session.disconnect()
            finally:
                # Inspect only: a lost review/commit/consume reply never repeats
                # capture or construction. Settlement retains the reservation.
                value=service.inspect_child_support_observation(ident)
                claim_id=(value.get('claim') or {}).get('device_session_id')
                ended=session.clock() if session else read_clock()
                service.settle_child_support_observation(ident,claim_id,outcome,ended)


@open_detail_reader_scope()
def capture_entry_poststate(scope_file, *, session_factory=None, fixture_reader=None):
    """Read-only reconciliation over the original owner factory/host OS lock.

    This cannot attach an executor to a stopped task. The prior STOP, entry
    ticket, effect and cursor remain untouched. A new scope consumes the SAME
    family's time ledger before connecting; duplicate scopes never recapture.
    """
    import json
    from store import Store
    from execution_timing import valid_clock,CLOCK
    from clock_contract import read_clock
    from execution_native import require
    scope=load_json(Path(scope_file).read_bytes())
    from execution_attack_continue import SCHEMA as ATTACK_PREFIX_SCHEMA
    from execution_attack_reconcile import SCHEMA as ATTACK_SCHEMA
    from execution_inspect_reconcile import SCHEMA as INSPECT_SCHEMA
    from execution_skill_reconcile import SCHEMA as SKILL_SCHEMA
    from execution_target_continue import SCHEMA as TARGET_SCHEMA
    from execution_option_continue import SCHEMA as OPTION_SCHEMA
    from execution_master_menu_continue import SCHEMA as MASTER_SCHEMA
    from execution_master_close_continue import SCHEMA as MASTER_CLOSE_SCHEMA
    attack_prefix=scope.get('schema')==ATTACK_PREFIX_SCHEMA
    attack_effect=scope.get('schema')==ATTACK_SCHEMA
    inspect_effect=scope.get('schema')==INSPECT_SCHEMA
    skill_effect=scope.get('schema')==SKILL_SCHEMA
    target_effect=scope.get('schema')==TARGET_SCHEMA
    option_effect=scope.get('schema')==OPTION_SCHEMA
    master_effect=scope.get('schema')==MASTER_SCHEMA
    master_close=scope.get('schema')==MASTER_CLOSE_SCHEMA
    operation_effect=attack_prefix or attack_effect or inspect_effect or skill_effect or target_effect or option_effect or master_effect or master_close
    if attack_prefix:import execution_attack_continue as operation_review
    elif attack_effect:import execution_attack_reconcile as operation_review
    elif master_close:import execution_master_close_continue as operation_review
    elif master_effect:import execution_master_menu_continue as operation_review
    elif option_effect:import execution_option_continue as operation_review
    elif target_effect:import execution_target_continue as operation_review
    elif skill_effect:import execution_skill_reconcile as operation_review
    elif inspect_effect:import execution_inspect_reconcile as operation_review
    target_id=scope.get('operation_id' if operation_effect else 'action_id')
    target_sha=scope.get('operation_sha256' if operation_effect else 'entry_sha256')
    keys={'schema','scope_id','root','task_id','binding','device_config',
        'operator','authorization_ref','issued','expires','max_frames'}
    keys.update(('operation_id','operation_sha256') if operation_effect else ('action_id','entry_sha256'))
    reconcile=scope.get('reconciliation_request_id')
    if reconcile:keys.add('reconciliation_request_id')
    require(set(scope)==keys and scope['schema'] in (ENTRY_POSTSTATE_SCOPE_SCHEMA,INSPECT_SCHEMA,SKILL_SCHEMA,TARGET_SCHEMA,OPTION_SCHEMA,MASTER_SCHEMA,MASTER_CLOSE_SCHEMA,ATTACK_SCHEMA,ATTACK_PREFIX_SCHEMA),'entry_readonly_scope_shape')
    require(not operation_effect or reconcile,'operation_formal_request_required')
    require(all(isinstance(scope[k],str) and scope[k].strip() for k in ('scope_id','operator','authorization_ref')),'explicit_readonly_scope_required')
    require(scope['scope_id'].isalnum() and len(scope['scope_id'])<=64,'readonly_scope_id_invalid')
    require(type(scope['max_frames']) is int and 1<=scope['max_frames']<=3,'readonly_1_to_3_frames_required')
    config=scope['device_config']
    require(set(config)=={'install','instance','command_timeout_seconds','binding_query','capture_encoding'} and
        type(config['instance']) is int and config['instance']>=0 and config['binding_query'] in ('bundled_v1','bundled_host_vm_v1') and
        config['capture_encoding'] in ('adb_raw_rgba_v1','adb_raw_gzip_v1','mumu_native_rgba_v1') and config['command_timeout_seconds']==5,'readonly_device_config_invalid')
    service=TaskService(scope['root']);task_id=scope['task_id'];bridge=service._bridge(task_id)
    if reconcile:
        if operation_effect:
            request=operation_review.get_request(bridge,reconcile)
        else:request=service.entry_reconciliation_request(task_id,reconcile)
        require(request['operation_id' if operation_effect else 'action_id']==target_id and request['operator']==scope['operator'] and
            request['authorization_ref']==scope['authorization_ref'],'entry_effect_request_scope_changed')
        if session_factory is None:
            require(fixture_reader is None,'fixture_reader_forbidden_on_device')
            if operation_effect:
                operation_review.load_reader()
            elif request.get('review_kind') in ('apple_interruption','apple_selected','apple_confirmed'):
                from apple_entry_review01 import load_reader as load_apple_reader
                load_apple_reader(request['review_kind'])
            elif request.get('review_kind')=='support_expired':
                from execution_entry_reconcile import load_reader
                load_reader('support_expired')
            elif request.get('review_kind') in ('player_support_restore','title_support','support_search_boundary','support_refresh_confirmed','repeat_support'):
                from execution_player_restore import load_reader
                load_reader()
            elif request.get('review_kind')=='crown_open':
                from home_navigation01 import load_reader,CROWN_ROLE
                load_reader(CROWN_ROLE)
            elif request.get('review_kind') in ('main_interlude_open','main_interlude_scroll'):
                from home_navigation01 import load_reader,LIST_ROLE,OPEN_ROLE,load_main_scroll_verifier
                load_reader(LIST_ROLE)
                if request['review_kind']=='main_interlude_open':load_reader(OPEN_ROLE)
                else:load_main_scroll_verifier()
            elif request.get('review_kind','effect')=='home_scroll':
                from home_navigation01 import load_reader,load_scroll_verifier
                load_reader();load_scroll_verifier()
            elif request.get('review_kind','effect')=='notice_home':
                from login_interruption01 import load_reader
                load_reader(request['original_pending']['target']['popup_kind'])
                from home_navigation01 import load_reader as home_reader
                home_reader()
            elif request.get('review_kind','effect') in ('login_interruption','notice_transition'):
                from login_interruption01 import load_reader
                if request['review_kind']=='notice_transition':
                    from notice_contract01 import next_kind
                    kind=request['original_pending']['target']['popup_kind']
                    with bridge.store.connect() as db:notice_state=bridge.store.state(db)
                    entry=json.loads((Path(notice_state['entry_session_path'])/'state.json').read_bytes())
                    load_reader(kind);load_reader(next_kind(kind,entry))
                else:
                    from notice_contract01 import interruption_kind
                    load_reader(interruption_kind(request['original_pending']))
            else:
                from execution_entry_reconcile import load_reader
                load_reader('enter_quest' if is_repeat_select(request['original_pending']) else request['original_pending']['kind'])  # Fixed features BEFORE capture.
            if config['capture_encoding']=='mumu_native_rgba_v1':
                from owned_team_loop import native_projection
                native_projection()
    owner=None;timer=None;result=None;completed=False;watch_done=threading.Event();watcher=None
    with Store(service.directory/'session-host').owner():
        health=load_json((service.directory/'session-host/state.json').read_bytes())
        require(health.get('task_id')==task_id and health.get('phase')=='stopped' and health.get('owner_released') is True and
            health.get('lease_held') is False and health.get('device_connected') is False,'prior_owner_not_released')
        with bridge.store.connect() as db:
            state=bridge.store.state(db);bridge._check_plan(state)
        require(bridge.store.stop_file.exists() and state['phase']=='stopped','stopped_task_readonly_only')
        stop_stat=bridge.store.stop_file.stat()
        stop_signature=(stop_stat.st_mtime_ns,stop_stat.st_ctime_ns)
        if operation_effect:
            operation,expected=operation_review.original(bridge,state)
            from execution_pages import digest
            require(operation==request['original_operation'] and operation['operation_id']==target_id and
                digest(operation)==target_sha,'inspect_review_operation_changed')
            prior=state.get('local_execution_receipt',{})
        else:
            raw=(Path(state['entry_session_path'])/'state.json').read_bytes();entry=load_json(raw);pending=entry.get('pending')
        search_boundary=bool(reconcile and request.get('review_kind')=='support_search_boundary')
        if search_boundary and not operation_effect:
            from execution_entry_reconcile import support_search_boundary
            pending=support_search_boundary(bridge,state,entry)
            require(pending==request.get('historical_action'),'support_search_historical_action_changed')
        if not operation_effect:
            require(hashlib.sha256(raw).hexdigest()==scope['entry_sha256'] and pending and pending['action_id']==scope['action_id'] and
            (search_boundary or reconcile and request.get('review_kind') in ('apple_interruption','apple_selected','apple_confirmed') or pending['kind'] in ('select_support','settlement_next','decline_friend_request','repeat_quest','select_apple','confirm_apple','open_same_quest','refresh_support','confirm_support_refresh','enter_quest','dismiss_support_expired','title_touch','team_change_formation','team_open_master_equipment','team_return_master_equipment','team_swap_slots','team_confirm_formation','dismiss_login_bonus','home_list_scroll','home_open_main_interlude','main_interlude_list_scroll','home_open_crown')) and
            (search_boundary or pending['dispatch_state']=='awaiting_effect'),'exact_returned_selection_required')
        prior=state.get('local_execution_receipt',{})
        if not operation_effect:
            from execution_entry_reconcile import entry_poststate_reference
            with bridge.store.connect() as history:prior=entry_poststate_reference(history,state,pending)
        selection_capture=not operation_effect and pending['kind']=='select_support' and prior.get('event')=='local_frame_consumed'
        if not operation_effect:post_event='entry_navigation_after_input_captured' if is_repeat_select(pending) or pending['kind'] in ('settlement_next','decline_friend_request','repeat_quest','select_apple','confirm_apple','open_same_quest','refresh_support','confirm_support_refresh','enter_quest','dismiss_support_expired','title_touch','home_list_scroll','home_open_main_interlude','main_interlude_list_scroll','home_open_crown') else ('entry_notice_after_input_captured' if pending['kind']=='dismiss_login_bonus' else ('support_after_input_captured' if pending['kind']=='select_support' else 'team_after_input_captured'))
        if selection_capture:
            from execution_entry_reconcile import selection_capture_reference
            expected=selection_capture_reference(bridge,state,entry)
        elif not search_boundary and not operation_effect:
            require(prior.get('event')==post_event and prior.get('effect_verified') is False and
                prior['action']['action_id']==pending['action_id'],'original_poststate_and_ticket_required')
        if search_boundary:
            from execution_entry_reconcile import support_search_reference
            expected=support_search_reference(state,entry)
        elif not selection_capture and not operation_effect:expected=prior['frame']
        require(config['instance']==expected['binding']['instance'],'readonly_instance_changed')
        if reconcile and not operation_effect and session_factory is None and pending['kind']=='select_support' and not is_repeat_select(pending):
            # Pure historical-reference preparation only. No current frame,
            # owner or visual truth is minted; fresh review still follows.
            from types import SimpleNamespace
            from execution_entry_reconcile import prepare_selection_reference
            prepare_selection_reference(SimpleNamespace(directory=Path(state['entry_session_path']),state=entry))
        restored_notice=False
        if reconcile and not operation_effect and request.get('review_kind')=='player_support_restore':
            from execution_player_restore import notice_action,declaration
            restored_notice=notice_action(pending)
            if restored_notice:
                with bridge.store.connect() as history:declaration(history,state,entry,request)
        shared=service.family_budget(task_id)
        now=read_clock();clocks=[scope['issued'],scope['expires'],now]
        require(all(valid_clock(c) and all(c[k]==now[k] for k in CLOCK) for c in clocks),'readonly_clock_changed')
        if not restored_notice:
            require(all(expected['capture_started'][k]==now[k] for k in CLOCK),'prior_host_boot_or_domain_changed')
        duration=scope['expires']['now_ms']-scope['issued']['now_ms']
        require(0<duration<=60000 and scope['issued']['now_ms']<=now['now_ms']<scope['expires']['now_ms'],'readonly_scope_expired')
        with service.registry.transaction() as db:
            task=service._row(db,task_id)
            require(task['binding']==scope['binding'],'readonly_plan_binding_changed')
            rows=family_rows(db,task['run_family'])
            require(max(t.get('run_generation',0) for t in rows)==task['run_generation'],'readonly_prior_generation_superseded')
            reservations=task.setdefault('entry_poststate_scopes',{})
            if scope['scope_id'] in reservations:
                require(reservations[scope['scope_id']]['scope']==scope,'readonly_scope_id_conflict')
                return dict(status='already_reserved_no_automatic_reconnect',scope_id=scope['scope_id'])
            require(duration<=shared['remaining']['timeout_ms'],'family_session_time_budget_exhausted')
            reservations[scope['scope_id']]=dict(scope=deepcopy(scope),reserved_ms=duration,status='reserved_no_retry')
            task['session_reserved_ms']+=duration;service._save(db,task)
        directory=service.path(task_id)/('owner01-poststate-'+scope['scope_id'])
        if session_factory is None:
            from launcher import open_device_session
            session_factory=open_device_session
        try:
            publish(service,task_id,'entry_readonly_connecting','pending_effect_no_input_grant',read_only=True)
            owner=session_factory(**config,directory=directory,deadline=scope['expires'])
            def renewed_stop():
                try:
                    st=bridge.store.stop_file.stat()
                    return (st.st_mtime_ns,st.st_ctime_ns)!=stop_signature
                except OSError:return True
            def watch_stop():
                while not watch_done.wait(.05):
                    if renewed_stop():owner.stop();return
            watcher=threading.Thread(target=watch_stop,daemon=True);watcher.start()
            timer=threading.Timer(max(.001,(scope['expires']['now_ms']-read_clock()['now_ms'])/1000),owner.stop)
            timer.daemon=True;timer.start()
            if restored_notice:
                from execution_entry_reconcile import current_support_reference
                expected=current_support_reference(owner,expected,request)
            from execution_entry_reconcile import same_review_binding
            require(same_review_binding(expected['binding'],owner.binding,
                request.get('restored_process') if reconcile and not operation_effect else None),'readonly_device_binding_changed')
            publish(service,task_id,'entry_readonly_capturing','no_executor_or_input_grant',read_only=True,
                device_connected=True,owner_released=False,readonly_owner=deepcopy(owner.lease.owner),readonly_directory=str(directory))
            grant=dict(schema='automata-capture-probe-scope-1',authorization_id=scope['scope_id'],
                user_authorization_ref=scope['authorization_ref'],owner_id=owner.owner_id,session_id=owner.session_id,
                lease_id=owner.lease.owner['lease_id'],instance=config['instance'],binding=deepcopy(owner.binding),
                binding_query=config['binding_query'],capture_encoding=owner.capture_encoding,read_only=True,game_actions=0,lifecycle_actions=0,
                issued=scope['issued'],expires=scope['expires'],max_frames=scope['max_frames'])
            result=owner.capture_probe(grant)
            require(not renewed_stop(),'new_STOP_during_readonly_scope')
            require(all(x['frame']['resolution']==expected['resolution'] for x in result.get('frames',[])),'readonly_resolution_changed')
            result.update(scope_id=scope['scope_id'],task_id=task_id,action_id=target_id,
                prior_entry_sha256=target_sha,effect_verified=False,executor_attached=False,
                input_allowed=False,correlation_only=True,old_STOP_preserved=bridge.store.stop_file.exists())
            write(directory/'result.json',result)
            with bridge.store.transaction() as db:
                current=bridge.store.state(db)
                unchanged=(current.get('pending_operation')==target_id and bridge.store.operation(db,operation_id=target_id)==operation) if operation_effect else (Path(current['entry_session_path'])/'state.json').read_bytes()==raw
                current_prior=current.get('local_execution_receipt') if operation_effect else entry_poststate_reference(db,current,pending)
                require(current.get('local_execution_receipt')==state.get('local_execution_receipt') and
                    current_prior==prior and unchanged,'pending_entry_changed_during_readonly')
                current.setdefault('attack_prefix_readonly_poststates' if attack_prefix else 'attack_readonly_poststates' if attack_effect else 'master_close_readonly_poststates' if master_close else 'master_readonly_poststates' if master_effect else 'option_readonly_poststates' if option_effect else 'target_readonly_poststates' if target_effect else 'skill_readonly_poststates' if skill_effect else 'inspect_readonly_poststates' if inspect_effect else 'entry_readonly_poststates',{})[scope['scope_id']]=result
                bridge.store.save(db,current);bridge.store.event(db,'attack_prefix_readonly_poststate_captured' if attack_prefix else 'attack_readonly_poststate_captured' if attack_effect else 'master_close_readonly_poststate_captured' if master_close else 'master_readonly_poststate_captured' if master_effect else 'option_readonly_poststate_captured' if option_effect else 'target_readonly_poststate_captured' if target_effect else 'skill_readonly_poststate_captured' if skill_effect else 'inspect_readonly_poststate_captured' if inspect_effect else 'entry_readonly_poststate_captured',result=result)
            if operation_effect:
                require(result['frames'] and result['frames'][-1]['fresh_at_readable'],'effect_review_fresh_frame_required')
                require(not renewed_stop(),'new_STOP_before_effect_commit')
                review=operation_review.review_and_commit(bridge,owner,result['frames'][-1]['frame'],reconcile,scope['expires'],fixture_reader=fixture_reader)
                committed=review['effect_committed'] if attack_prefix or attack_effect or skill_effect or target_effect or option_effect or master_effect or master_close else True
                result['attack_prefix_review' if attack_prefix else 'attack_review' if attack_effect else 'master_close_review' if master_close else 'master_review' if master_effect else 'option_review' if option_effect else 'target_review' if target_effect else 'skill_review' if skill_effect else 'inspect_review']=review
                result.update(effect_verified=committed,effect_committed=committed,correlation_only=not committed)
                write(directory/'result.json',result)
            elif reconcile:
                from execution_entry_reconcile import review_selection,commit_selection,SCHEMA
                require(result['frames'] and result['frames'][-1]['fresh_at_readable'],'effect_review_fresh_frame_required')
                review_scope=dict(schema=SCHEMA,review_id=reconcile,task_binding=request['task_binding'],scope=scope['binding']['scope'],
                    action_id=scope['action_id'],entry_sha256=scope['entry_sha256'],operator=scope['operator'],
                    authorization_ref=scope['authorization_ref'],expires=scope['expires'])
                # A bounded continuity sequence never makes its first frame
                # current again. Only the actual last publication is reviewed.
                review=review_selection(bridge,owner,result['frames'][-1]['frame'],review_scope,fixture_reader=fixture_reader)
                result['selection_review']=dict(review_id=reconcile,status=review['status'],blockers=review['blockers'],sha256=review['sha256'])
                if review['status'] in ('effect_verified','entry_rejected_verified','interruption_verified','notice_transition_verified','home_verified','home_scroll_verified','main_interlude_open_verified','main_interlude_scroll_verified','crown_open_verified','player_support_restore_verified','title_support_verified','support_search_verified'):
                    require(not renewed_stop(),'new_STOP_before_effect_commit')
                    detail_owner=owner if pending['kind']=='team_open_master_equipment' and entry.get('confirmed_current_team') else None
                    commit_selection(bridge,reconcile,session=detail_owner)
                    if detail_owner is not None:result['effect_publication_returned']=detail_owner.clock()
                    interrupted=review['status']=='interruption_verified'
                    result.update(effect_verified=not interrupted,correlation_only=False,effect_committed=not interrupted,
                        interruption_recorded=interrupted,effect_domain='home_navigation' if review['status'] in ('home_scroll_verified','main_interlude_open_verified','main_interlude_scroll_verified','crown_open_verified') else ('login_notice' if review['status'] in ('notice_transition_verified','home_verified') else ('interruption_only' if interrupted else 'entry')))
                    if review['status']=='player_support_restore_verified':
                        result.update(effect_verified=False,effect_committed=False,
                            player_restoration_verified=True,restoration_checkpoint_committed=True,
                            effect_domain='player_restoration_only_not_original_action_effect')
                    if review['status']=='entry_rejected_verified':
                        result.update(effect_verified=False,effect_committed=False,entry_rejection_verified=True,
                            rejection_checkpoint_committed=True,effect_domain='support_expiry_rejection_not_battle_entry')
                    if review['status']=='title_support_verified':
                        result.update(effect_verified=False,effect_committed=False,current_support_verified=True,
                            current_support_checkpoint_committed=True,intermediate_navigation_observed=False,
                            effect_domain='current_support_only_after_returned_title')
                    if review['status']=='support_search_verified':
                        result.update(effect_verified=False,effect_committed=False,current_support_verified=True,
                            current_support_checkpoint_committed=True,scroll_movement_verified=False,
                            effect_domain='current_support_only_after_recorded_search')
                write(directory/'result.json',result)
            completed=True
            return result
        except Exception as exc:
            write(directory/'failure.json',dict(status='blocked',error=type(exc).__name__,reason=str(exc),
                effect_verified=False,input_allowed=False,automatic_retry=False))
            raise
        finally:
            if timer:timer.cancel()
            watch_done.set()
            if watcher:watcher.join(.2)
            if owner:owner.disconnect()
            publish(service,task_id,'stopped','entry_poststate_readonly_finished' if completed else 'entry_poststate_readonly_failed',
                owner_released=True,read_only=True,device_connected=False,game_execution_ready=False,
                poststate_result_path=str(directory/'result.json') if result else None)


def publish(service,task_id,state,reason=None,**details):
    with service.registry.transaction() as db:
        t=service._row(db,task_id);prior=t.get('startup') or {}
        prior.update(state=state,reason=reason,**details);t['startup']=prior;service._save(db,t)
    service._event(t,'owner_launch_state',state=state,reason=reason,**details)


def observe_once(runtime,reader):
    """01 capture -> 03 current entry generation -> original 06 trusted fields.

No diagnostic generation, no acceptance flag or hand-authored field values.
"""
    from execution_entry import vision_generation
    frame=runtime.capture('owner-loop-'+uuid.uuid4().hex)
    runtime.validate_frame(frame)  # capture START age; original 1500ms ceiling
    generation=vision_generation(runtime)
    candidate=runtime.recognize_t1(frame,reader,list_generation=generation)
    state=runtime._state();pending=state.get('pending_operation')
    native=runtime.verified_native_frame(frame,operation_id=pending,
        required_fields=['scene','quest_identity','region'] if not getattr(runtime,'entry_session',None) and not pending else None)
    if getattr(runtime,'entry_session',None):runtime.observe_entry(native)
    elif not pending and native.get('scene') in ('quest_list','support_list'):runtime.begin_entry(native,initial=True)
    # The existing 01 local observer alone handles critical/Break and sync close.
    if state.get('t1_recovery') and not state['t1_recovery'].get('failure'):
        for kind,field in (('critical','critical_observation'),('break','completion_observation')):
            if native.get(field):runtime.feed_t1_recovery(native,kind)
    return dict(frame_id=frame['frame_id'],candidate_only=candidate['accepted'] is False,
        entry_list_generation=generation,verified_fields=True,game_input_requested=False)


def observe_support_once(runtime,reader):
    """Current native pixels without a borrow grant or invented row generation."""
    from team_native_projection03_v1 import native_source_evidence
    frame=runtime.capture('support-read-'+uuid.uuid4().hex)
    result=dict(frame=frame,accepted=False,game_inputs=0,list_generation=None)
    try:
        runtime.validate_frame(frame)
        result['recognition_started']=runtime.session.clock()
        result['report']=reader.analyze(frame['original_path'],runtime._state()['handoff']['plan'],list_generation=None)
        result['recognition_completed']=runtime.session.clock()
        result['source_evidence']=native_source_evidence(runtime.session,frame)
        runtime.validate_frame(frame)
        result['verified_at']=runtime.session.clock()
        result['status']='current_diagnostic_only'
        return result
    except Exception as exc:
        result.update(status='blocked',reason=str(exc));raise
    finally:
        write(runtime.session.directory/'support-readonly.json',result)


def calibrate_once(runtime,scope):
    """Raw timing before battle/collector identities exist; no visual promotion."""
    s=runtime.session
    grant=dict(schema='automata-capture-probe-scope-1',authorization_id=uuid.uuid4().hex,
        user_authorization_ref=scope['user_authorization_ref'],owner_id=s.owner_id,
        session_id=s.session_id,lease_id=s.lease.owner['lease_id'],instance=s.binding['instance'],
        binding=deepcopy(s.binding),binding_query='bundled_v1',capture_encoding=s.capture_encoding,read_only=True,
        game_actions=0,lifecycle_actions=0,issued=scope['issued'],expires=scope['expires'],max_frames=1)
    reader=None
    if s.capture_encoding=='raw_rgba_v1':
        from support_navigation03 import SupportNavigation03
        reader=SupportNavigation03()
    result=s.capture_probe(grant)
    if s.capture_encoding=='raw_rgba_v1' and result.get('frames') and result['frames'][-1]['fresh_at_readable']:
        # Actual same-owner end-to-end READ cost, not a dispatch or a trusted
        # navigation projection. No event, entry generation or entity invented.
        frame=result['frames'][-1]['frame']
        began=s.clock()
        report=reader.analyze(frame['original_path'],runtime._state()['handoff']['plan'],list_generation=None)
        completed=s.clock()
        result['navigation_readonly']=dict(recognition_started=began,recognition_completed=completed,
            source='current_frame_diagnostic_only',report=report,guard=s.measure_input_guard(frame))
    write(s.directory/'calibration-result.json',result)
    with runtime.bridge.store.transaction() as db:
        state=runtime.bridge.store.state(db)
        state['capture_calibration']=deepcopy(result)
        runtime.bridge.store.save(db,state)
        runtime.bridge.store.event(db,'capture_calibration_result',result=result)
    return result


def run(request_path,*,session_factory=None,reader_factory=None):
    request=load_json(Path(request_path).read_bytes())
    if set(request)!={'root','task_id','scope_file'}:raise ValueError('owner_launch_request_shape')
    service=TaskService(request['root']);task_id=request['task_id']
    scope_bytes=Path(request['scope_file']).read_bytes();scope=load_json(scope_bytes)
    task,remaining_ms=validate_scope(service,task_id,scope)
    expected_sha=(task.get('startup') or {}).get('scope_sha256')
    if expected_sha and hashlib.sha256(scope_bytes).hexdigest()!=expected_sha:raise ValueError('frozen_launch_scope_changed')
    if task.get('mode')=='s1_support':
        from support_s1_host01 import run_selection
        return run_selection(service,task_id,scope,session_factory=session_factory,fixture_reader=reader_factory)
    if task.get('mode')=='s0_observation':
        from support_s0_host01 import run_observation
        return run_observation(service,task_id,scope,session_factory=session_factory,fixture_reader=reader_factory)
    host=SessionHost(service).start(next_task_id=task_id)
    session=None;timer=None;worker=None
    try:
        if host.phase=='reconciliation_required':raise ValueError('prior_host_requires_reconciliation')
        shared=service.family_budget(task_id)
        with service.registry.transaction() as db:
            t=service._row(db,task_id)
            if t.get('owner_launch_claimed'):raise ValueError('launch_already_claimed_no_automatic_reconnect')
            if t.get('run_family'):
                if remaining_ms>shared['remaining']['timeout_ms']:raise ValueError('family_session_time_budget_exhausted')
                execution_budget=deepcopy(shared['remaining']);execution_budget['timeout_ms']=remaining_ms
            else:raise ValueError('explicit_run_family_required')
            t.update(owner_launch_claimed=True,session_reserved_ms=remaining_ms,execution_budget=execution_budget)
            service._save(db,t)
        publish(service,task_id,'not_connected','acquiring_original_01_owner')
        if session_factory is None:
            from launcher import open_device_session
            from s1_grant import original_instance_created
            config=scope['device_config']
            session_factory=lambda:open_device_session(config['install'],config['instance'],
                command_timeout_seconds=config.get('command_timeout_seconds',15),
                capture_encoding=config.get('capture_encoding','png_v1'),
                binding_query=config.get('binding_query','serial_v1'),directory=service.path(task_id)/'owner01',
                deadline=scope['expires'],**({'expected_created_timestamp':original_instance_created()}
                    if scope['permission']=='supervised_entry_local' else {}))
        session=session_factory()  # The original 01 factory owns connect/lease.
        validate_scope(service,task_id,scope,session.clock())  # scope may expire during connect
        runtime=service.executor.attach_owned_runtime(task_id,session,task['binding']['scope'],mode='production')
        if scope['collector']:
            runtime.bridge.monitor_directory=scope['collector']['directory']
            runtime.bridge.bind_monitor(scope['collector']['identity'])
        elif scope['permission'] in ('supervised_t1_local','supervised_support_local','supervised_entry_local'):
            # The original synchronous publisher belongs to this connected
            # session. No pre-connect caller can know its actual session ID.
            directory=service.path(task_id)/'owner01'/'monitor'
            directory.mkdir(parents=True,exist_ok=True)
            runtime.bridge.monitor_directory=str(directory.resolve())
            runtime.bridge.bind_monitor(dict(collector_id='owned-current-pixels',
                capture_session_id=session.session_id,generation=runtime.generation,
                device_session_id=session.session_id))
        host.operator_methods=set(READ_T1)  # connect/observe scope grants NO remote input or second capture
        publish(service,task_id,'device_bound','awaiting_current_trusted_fields',owner=deepcopy(session.lease.owner),
            task_binding=deepcopy(runtime.task_binding),device_binding=deepcopy(session.binding),host_id=host.host_id,
            plan_scope=deepcopy(runtime.scope),permission=scope['permission'],model_started=False)

        def local_loop():
            try:
                if scope['permission']=='supervised_team_local':
                    from owned_team_loop import run as run_team
                    run_team(runtime,host,service,task_id,scope,publish)
                    return
                if scope['permission'] in ('supervised_t1_local','supervised_support_local','supervised_entry_local'):
                    from owned_task_loop import run as run_local
                    run_local(runtime,host,service,task_id,scope,publish)
                    return
                if scope['permission']=='capture_calibration_only':
                    result=calibrate_once(runtime,scope)
                    ok=(result['status']=='captured_readonly' and len(result['frames'])==1 and
                        result['frames'][0]['fresh_at_readable'])
                    guard=result.get('navigation_readonly',{}).get('guard')
                    if guard is not None and not guard['fresh_at_guard']:
                        ok=False;result['stop_reason']='capture_recognition_guard_expired'
                    publish(service,task_id,'calibration_passed' if ok else 'calibration_blocked',
                        result['stop_reason'],calibration_path=str(session.directory/'calibration-result.json'),
                        game_execution_ready=False)
                    host._pause('calibration_complete_no_action_grant' if ok else result['stop_reason'])
                    return
                if not scope['runtime_event']:
                    raise ValueError('runtime_event_unbound_no_context_fabrication')
                runtime.bind_event(scope['runtime_event']) # declaration, never visual truth
                support_read=scope['runtime_event']['kind']=='entry_navigation' and scope['runtime_event']['scene']=='support_list'
                if support_read:
                    from owned_task_loop import load_native_support
                    _,reader,_=load_native_support()
                elif reader_factory is None:
                    from alice_t1_vision import AliceT1Vision
                    reader=AliceT1Vision()
                else:reader=reader_factory()
                for _ in range(scope['max_frames']):
                    if host.stopping.is_set() or host.phase!='active':return
                    validate_scope(service,task_id,scope,session.clock())
                    result=observe_support_once(runtime,reader) if support_read else observe_once(runtime,reader)
                    publish(service,task_id,'waiting_action_scope','read_only_scope_no_input',observation=result)
                host._pause('bounded_observation_scope_finished')
            except Exception as exc:
                reason=str(exc);state='expired' if 'expired' in reason or 'stale' in reason else 'missing_trusted_fields'
                publish(service,task_id,state,reason)
                host._pause(reason,reconcile=True)
            finally:host.stopping.set()

        def ready(h):
            nonlocal timer,worker
            # Deadline/STOP work independently of model, actor and visual pipeline.
            def expire():
                session.stop();publish(service,task_id,'expired','launch_scope_deadline');h.stopping.set()
            seconds=max(.001,(scope['expires']['now_ms']-session.clock()['now_ms'])/1000)
            timer=threading.Timer(seconds,expire);timer.daemon=True;timer.start()
            worker=threading.Thread(target=local_loop,daemon=True);worker.start()
        # A local CLI schedule has no remote UI client keeping this original
        # host alive. Use its existing authenticated health protocol only while
        # the explicitly bounded local schedule runs; deadline/STOP still win.
        local=scope['permission'] in ('supervised_team_local','supervised_support_local','supervised_t1_local','supervised_entry_local') or bool(
            scope.get('runtime_event') and scope['runtime_event']['kind']=='entry_navigation')
        with SessionClient(service.directory).keepalive() if local else nullcontext():
            serve_existing_owner(service,task_id,runtime,host=host,on_ready=ready)
    except Exception as exc:
        # Connection can fail after several real queries but before the factory
        # returns its handle. Persist that distinction in the original Store.
        from device_session import DeviceError
        error=exc.receipt() if isinstance(exc,DeviceError) else dict(error=type(exc).__name__,detail=str(exc))
        service._event(task,'owner_launch_failed',error=error,automatic_retry=False,
            command_events=str(service.path(task_id)/'owner01/events.jsonl'))
        publish(service,task_id,'not_connected' if session is None else 'disconnected_reconcile',str(exc),
            error=error,connection_attempted=True)
        with service.registry.transaction() as db:
            failed=service._row(db,task_id)
            failed['requires_reconciliation']=True
            service._save(db,failed)
        service.pause_at_boundary(task_id)
        raise
    finally:
        if timer:timer.cancel()
        if session:session.stop()
        if worker:worker.join(20)  # original bounded command returns, then owner releases
        if session:session.disconnect()
        if host.owner_context:host.close()
        host.owner_released=True;host._publish()
        publish(service,task_id,'stopped',(service.task_status(task_id).get('startup') or {}).get('reason'),
            owner_released=True,device_connected=False)
    return dict(status='owner_session_stopped',task_id=task_id,owner_released=True,model_started=False)
