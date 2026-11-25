"""Bounded operator authorization in the ORIGINAL task Store, not acceptance.

No connection, worker, retry or lifecycle actions. Human-reviewed exact pixels
are a separate supervised source; they never enter the 03 accepted registry.
"""
from copy import deepcopy
from execution_native import require
from execution_pages import digest, finite

from recovery_auth06 import (SCHEMA as RECOVERY_AUTH06_SCHEMA, install_guard, selected_row,
    save_trial, select as recovery_select, reserve_guard, serialized)

TEAM_PREPARATION_LEAVES=('team_change_formation','team_open_master_equipment','team_return_master_equipment')
TEAM_EDIT_LEAVES=TEAM_PREPARATION_LEAVES+('team_swap_slots','team_confirm_formation')
ENTRY_NOTICE_LEAVES=('dismiss_login_bonus',)
ENTRY_NAVIGATION_LEAVES=('home_list_scroll','home_open_main_interlude','main_interlude_list_scroll','home_open_crown')
NORMAL_ENTRY_COST_SCHEMA='automata-normal-entry-cost01-1'
RESOURCE_REFILL_SCHEMA='automata-apple-refill-1'
from apple_refill01 import LEAVES as APPLE_LEAVES,policy as apple_policy

def normal_entry_authority(runtime, authorization, *, remaining=False):
    """Resolve permission in the original 06 registry, never a caller boolean."""
    wanted=authorization.get('normal_entry_authorization')
    if wanted is None:return None
    from task_service import TaskService
    service=TaskService(runtime.bridge.store.directory.parent.parent)
    task_id=runtime._state()['task_id']
    actual=service.normal_quest_entry_authority(task_id,wanted.get('authorization_id'))
    require(wanted==actual and actual.get('permission')=='normal_quest_entry' and
        actual.get('existing_ap_only') is True and actual.get('ap_cost_may_be_unknown') is True and
        all(actual.get(k) is False for k in ('quartz_allowed','command_spells_allowed','apple_input_granted')),
        'normal_entry_registry_authority_mismatch')
    require(0<authorization['costs']['entries']<=actual['max_entries'] and
        0<authorization['leaf_limits'].get('enter_quest',0)<=actual['max_entries'],
        'normal_entry_authority_limit_exceeded')
    if remaining:
        from task_runs import family_rows
        from store import Store
        shared=service.family_budget(task_id)
        require(shared['remaining']['entries']>0,'normal_entry_family_entries_exhausted')
        with service.registry.connect() as db:rows=family_rows(db,actual['run_family'])
        used=set()
        for row in rows:
            original=Store(service.path(row['task_id']))
            with original.connect() as db:
                s=original.state(db)
                import json
                reservations={event.get('request_id') for event in (json.loads(e[0]) for e in
                    db.execute("SELECT body FROM events WHERE json_type(body)!='object' OR json_type(body,'$.event') IS NULL OR json_extract(body,'$.event')='trial_leaf_reserved'"))
                    if event.get('event')=='trial_leaf_reserved'}
                for action,cost in s.get('normal_entry_costs',{}).items():
                    if action in reservations and cost.get('authorization_id')==actual['authorization_id']:used.add(action)
        require(len(used)<actual['max_entries'],'normal_entry_authority_consumed')
    return actual

LEAVES = ('master_menu','master_menu_close','skill','skill_confirm','special_option','target','swap_skill','swap_out',
          'swap_in','swap_confirm','attack_open','card_1','card_2','card_3',
          'inspect_cards','back_from_cards','open_battle_menu','choose_retreat',
          'confirm_retreat','open_same_quest','refresh_support','select_support',
          'enter_quest','dismiss_support_expired','title_touch','confirm_support_refresh','support_details','support_return','support_scroll','support_skill_panel','recovery_continue')+TEAM_EDIT_LEAVES+ENTRY_NOTICE_LEAVES+ENTRY_NAVIGATION_LEAVES+APPLE_LEAVES+('settlement_next','decline_friend_request','repeat_quest')


def install(runtime, authorization):
    normal_entry_authority(runtime,authorization,remaining=not runtime._state().get('supervised_trial'))
    with runtime.session.mutex, runtime.bridge.store.transaction() as db:
        s=runtime._check();a=deepcopy(authorization);now=runtime.session.clock()
        if a.get('recovery_authority06'):install_guard(runtime,a,a['recovery_kind06'])
        require(not s.get('result_review_only'), 'review_task_cannot_authorize_input')
        require(a.get('schema')=='automata-supervised-trial-1', 'trial_schema_required')
        require(a.get('task_binding')==runtime.task_binding and a.get('scope')==runtime.scope,
                'trial_plan_attempt_scope_mismatch')
        require(a.get('owner')==runtime.session.lease.owner and a.get('device')==runtime.session.binding,
                'trial_actual_device_owner_mismatch')
        require(a.get('clock')=={k:now.get(k) for k in ('host_id','boot_id','domain_id','unit')}, 'trial_clock_mismatch')
        require(finite(a.get('expires_ms')) and now['now_ms']<a['expires_ms']<=now['now_ms']+600000,
                'trial_expiry_required_max_10_minutes')
        require(isinstance(a.get('authorization_ref'),str) and a['authorization_ref'].strip() and
                isinstance(a.get('operator'),str) and a['operator'].strip(), 'explicit_operator_authorization_required')
        require(a.get('evidence_kind')==('offline_fixture' if runtime.mode=='offline' else 'supervised_real'),
                'trial_source_mismatch')
        limits=a.get('leaf_limits',{})
        require(bool(limits) and all(k in LEAVES and type(v) is int and 0<v<=100 for k,v in limits.items()),
                'trial_bounded_implemented_leaves_required')
        require(type(a.get('max_inputs')) is int and 0<a['max_inputs']<=100, 'trial_input_limit_required')
        ids={x['action_id'] for t in s['handoff']['plan']['turns'] for key in ('regular_actions','sl_actions') for x in t[key]}
        ids|={g['group_id'] for t in s['handoff']['plan']['turns'] for g in t['groups']}
        require(isinstance(a.get('action_refs'),list) and all(x in ids for x in a['action_refs']), 'trial_action_refs_invalid')
        costs=a.get('costs',{})
        require(set(costs)=={'ap','entries','retreats','refills','quartz','command_spells'} and
                all(type(v) is int and v>=0 for v in costs.values()) and
                all(costs[k]==0 for k in ('quartz','command_spells')), 'trial_explicit_costs_required')
        if costs['refills']:apple_policy(a)
        else:require('apple_refill' not in a,'zero_refill_scope_cannot_set_apple_policy')
        stop=a.get('stop_at') or {}
        require(isinstance(stop,dict) and stop.get('kind') in ('after_effect','after_capture','first_leaf','scope_success') and
                a.get('initial_scene'), 'trial_scene_stop_point_required')
        if stop['kind']=='after_effect':
            require(stop.get('action_ref') in a['action_refs']+list(LEAVES), 'trial_stop_action_required')
        if stop['kind']=='after_capture':
            require(set(stop)=={'kind','action_ref','max_frames'} and stop['action_ref'] in ('enter_quest','dismiss_support_expired','title_touch','refresh_support','confirm_support_refresh','settlement_next','decline_friend_request','repeat_quest','select_apple','confirm_apple') and
                type(stop['max_frames']) is int and 1<=stop['max_frames']<=12 and limits.get(stop['action_ref'])==1,
                'trial_enter_capture_stop_required')
        prior=selected_row(s,a)
        if prior:
            require(prior['authorization']==a, 'trial_immutable_no_budget_reset')
            return deepcopy(prior)
        row=dict(authorization=a,sha256=digest(a),used=0,leaves={},costs_used={k:0 for k in costs},requests={})
        save_trial(s,a,row);runtime.bridge.store.save(db,s)
        runtime.bridge.store.event(db,'supervised_trial_installed',trial=row,clock=now,production_accepted=False)
        return deepcopy(row)


def device_matches(runtime,s,a):
    """Follow original completed lifecycle receipts, without changing the grant.

    A supplemental trial rotates after each restored attack. Its previous PID /
    display proof remains in the original history; ordinary T1 keeps its original
    device binding, expiry and used budget. No caller-provided rebind is accepted.
    """
    current=deepcopy(a['device'])
    for old in s.get('lifecycle_history06',[]):
        auth=old['authorization']
        if auth['device']!=current:continue
        require(old['sha256']==digest(auth) and all(auth[k]==a[k] for k in
            ('task_binding','scope','owner','clock')),'trial_lifecycle_history_binding_changed')
        from execution_t1_recovery import IDENTITY
        rebound=old.get('rebound_device')
        require(rebound and all(current[k]==rebound[k] for k in IDENTITY),'trial_lifecycle_history_identity_changed')
        launches=[(key,row) for key,row in old['requests'].items() if key.endswith(':launch') and
            row.get('status')=='returned' and row.get('receipt',{}).get('binding')==rebound and
            row['receipt'].get('status')=='app_present_observed']
        require(len(launches)==1,'trial_lifecycle_history_launch_missing')
        key,launch=launches[0];restore_id=key[:-7];closed=old['requests'].get(restore_id+':close',{})
        restore=runtime.bridge.get_operation(restore_id)
        require(closed.get('status')=='returned' and closed.get('receipt',{}).get('status')=='app_closed_observed' and
            closed['receipt']['binding'].get('app_pids')==[] and restore and restore['status']=='effect_confirmed',
            'trial_lifecycle_history_restore_uncommitted')
        current=deepcopy(rebound)
    if current==runtime.session.binding:return True
    active=s.get('t1_lifecycle_trial') or {};auth=active.get('authorization') or {}
    return (active.get('rebound_device')==runtime.session.binding and auth.get('device')==current and
        all(auth.get(k)==a[k] for k in ('task_binding','scope','owner','clock')))


def check(runtime, role=None, action_ref=None):
    s=runtime._check();row=recovery_select(runtime,role) if role else s.get('supervised_trial');require(row is not None,'supervised_trial_required')
    a=row['authorization'];now=runtime.session.clock()
    require(row['sha256']==digest(a),'trial_changed')
    device_ok=device_matches(runtime,s,a)
    require(a['task_binding']==runtime.task_binding and a['scope']==runtime.scope and
            a['owner']==runtime.session.lease.owner and device_ok,'trial_binding_changed')
    require(a['clock']=={k:now.get(k) for k in ('host_id','boot_id','domain_id','unit')} and
            now['now_ms']<=a['expires_ms'],'trial_expired_or_clock_changed')
    if role:
        require(role in a['leaf_limits'] and row['leaves'].get(role,0)<a['leaf_limits'][role] and
                row['used']<a['max_inputs'],'trial_leaf_budget_exhausted_or_not_authorized')
    if action_ref:require(action_ref in a['action_refs'],'trial_action_not_authorized')
    return row


@serialized
def reserve(runtime, request_id, role, action_ref, frame, point, costs=None):
    """Durable BEFORE the native boundary. Ambiguous returns consume the budget."""
    current=check(runtime,role,action_ref)
    if role in APPLE_LEAVES:
        apple_policy(current['authorization'])
        require((costs or {})==({'refills':1} if role=='confirm_apple' else {}),'apple_exact_reserved_cost_required')
    from repeat_entry01 import is_repeat_select
    repeat=(role=='select_support' and is_repeat_select(runtime.entry_session.state.get('pending')))
    normal=normal_entry_authority(runtime,current['authorization'],remaining=True) if role=='enter_quest' or repeat else None
    with runtime.bridge.store.transaction() as db:
        s=runtime.bridge.store.state(db);runtime.bridge._sync_stop(db,s)
        require(s['phase'] not in ('stopped','paused','uncertain','succeeded'),'trial_task_not_actionable')
        reserve_guard(runtime,current['authorization'],role,costs)
        row=selected_row(s,current['authorization']);require(request_id not in row['requests'],'trial_request_already_reserved_no_retry')
        if row['used']==0:
            a=row['authorization'];scene=frame.get('scene')
            # The original entry adapter names the visible skill page
            # battle_command; v2 names the same page battle_attack_marker.
            alias=(a.get('recovery_kind06')=='reentry' and role=='open_battle_menu' and
                a['initial_scene']=='battle_attack_marker' and scene=='battle_command')
            require(scene==a['initial_scene'] or alias,'trial_initial_scene_changed')
        costs=deepcopy(costs or {})
        if (role=='enter_quest' or repeat) and normal is None:
            require(type(costs.get('ap')) is int and costs['ap']>=0,'normal_entry_authority_or_numeric_AP_required')
        if normal:
            require(costs.get('entries')==1 and set(costs)<= {'entries','ap'},'normal_entry_exact_cost_kind_required')
            ap=frame.get('ap_cost')
            require(ap is None or (type(ap)is int and ap>=0),'normal_entry_AP_invalid')
            require('ap' not in costs or costs['ap']==ap,'normal_entry_AP_receipt_disagrees_with_frame')
            # AP0 in the old trial is a numeric placeholder for this explicit
            # authority. Null remains unknown; neither is fabricated as paid 0.
            costs.pop('ap',None)
            s.setdefault('normal_entry_costs',{})[request_id]=dict(schema=NORMAL_ENTRY_COST_SCHEMA,
                action_id=request_id,authorization_id=normal['authorization_id'],actual_ap_cost=ap,
                frame_id=frame['frame_id'],source_sha256=frame['owned_frame']['sha256'],
                clock=runtime.session.clock(),evidence_kind=current['authorization']['evidence_kind'],
                status='reserved_before_dispatch_not_effect_verified')
        for key,value in costs.items():
            require(type(value) is int and value>=0 and key in row['costs_used'] and
                    row['costs_used'][key]+value<=row['authorization']['costs'][key],'trial_cost_exceeded:'+key)
        row['used']+=1;row['leaves'][role]=row['leaves'].get(role,0)+1
        for key,value in costs.items():row['costs_used'][key]+=value
        row['requests'][request_id]=dict(role=role,action_ref=action_ref,point=point,
            frame_id=frame['frame_id'],status='reserved',clock=runtime.session.clock())
        runtime.bridge.store.save(db,s);runtime.bridge.store.event(db,'trial_leaf_reserved',request_id=request_id,
            receipt=row['requests'][request_id],costs=costs)


def supervised_frame(runtime, frame, operation_id, review):
    """Exact-pixel human review, explicitly NOT automated visual acceptance.

    Review may be prepared on a retained original PNG. The current publication
    must independently be fresh and byte-identical; no timestamp is restamped.
    Every observation needs its own review, including selection/effect frames.
    """
    check(runtime);runtime.validate_frame(frame)
    require(runtime.mode=='production' and frame['source']!='synthetic_test_double','supervised_real_frame_required')
    require(review.get('schema')=='automata-supervised-pixel-review-1' and review.get('operator') and
            review.get('review_ref') and review.get('trial_sha256')==runtime._state()['supervised_trial']['sha256'],
            'operator_pixel_review_required')
    require(review.get('png_sha256')==frame['sha256'] and review.get('resolution')==frame['resolution'],
            'review_pixels_changed')
    require(review.get('task_binding')==runtime.task_binding and review.get('event')==frame['runtime_event'],
            'review_event_or_attempt_changed')
    fields=deepcopy(review.get('fields',{}))
    require(set(fields)==set(review.get('reviewed_fields',[])) and fields.get('scene') not in (None,'unknown'),
            'every_supervised_field_requires_review')
    # Source-frame references are local evidence references, not invented values.
    def bind(value):
        if value=='$current_frame':return frame['frame_id']
        if isinstance(value,dict):return {k:bind(v) for k,v in value.items()}
        if isinstance(value,list):return [bind(v) for v in value]
        return value
    value=runtime._make_native_frame(frame,operation_id,bind(fields),'supervised_pixel_review')
    value['supervised_review_sha256']=digest(review)
    runtime._pin_native(value)
    runtime._journal('supervised_pixels_reviewed',review=review,frame_id=frame['frame_id'])
    return value
