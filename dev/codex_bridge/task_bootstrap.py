"""05 -> original 01 launcher. No DeviceSession factory or model invocation."""
from copy import deepcopy
import json
import hashlib
import math
import os
from pathlib import Path
import subprocess
import uuid
from clock_contract import read_clock
from legacy import ROOT
from monitor_reader import load_json
from task_service import TaskService,DEFAULT_ROOT
from owner_selection import SCOPE_SCHEMA as SCHEMA,RECOVERY_SCOPE_SCHEMA,select_owner

LOCAL_PERMISSIONS=('supervised_t1_local','supervised_support_local','supervised_team_local','supervised_entry_local')
SUPPORT_LEAVES=('support_details','support_return','support_scroll','support_skill_panel','select_support','refresh_support')


def task_root(value=None):return Path(value or os.environ.get('CHALDEA_TASK_ROOT') or DEFAULT_ROOT).resolve()
def write(path,value):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    tmp=path.with_name(path.name+'.'+uuid.uuid4().hex+'.tmp')
    tmp.write_text(json.dumps(value,ensure_ascii=False,indent=2),encoding='utf-8');os.replace(tmp,path)


def reject_other_independent_grant(service,reference):
    from s1_grant import require_separate_authorization
    require_separate_authorization(reference)
    # Older scopes can cite either the original message or a call below it.
    message=reference.strip().removeprefix('00/').split('/',1)[0]
    try:ref='00/'+str(uuid.UUID(message))
    except ValueError:return
    from independent_s0_admission import _grant_key
    from registration import operator_s0_time_source
    key=_grant_key(ref)
    with service.registry.connect() as db:
        from first_inspect_owner import reject_other_use
        reject_other_use(service,db,ref)
        from current_entry_grant import dedicated
        if any(dedicated(service,db,reference)):raise ValueError('current_entry_authorization_requires_original_task')
        reserved=db.execute('SELECT run_key FROM tasks WHERE id=? AND run_key IN (?,?)',
            (key[:32],'s0-'+key,'s1-'+key)).fetchone()
    if reserved:
        stage=reserved[0].split('-',1)[0]
        raise ValueError(f'independent_{stage}_authorization_requires_original_task')
    source=service.s0_time_source or operator_s0_time_source(service.directory,independent_only=True)
    grant=source.verified_grant(ref) if source else None
    if isinstance(grant,dict):
        for stage in ('s0','s1'):
            if grant.get('schema')==f'automata-independent-{stage}-grant-1':
                raise ValueError(f'independent_{stage}_authorization_requires_original_task')


def validate_scope(service,task_id,scope,now=None):
    from execution_timing import valid_clock,CLOCK
    now=now or read_clock()
    with service.registry.connect() as db:t=service._row(db,task_id)
    required={'schema','root','task_id','binding','budget','run_generation','device_config','operator',
        'user_authorization_ref','permission','max_frames','issued','expires','runtime_event','collector'}
    independent=t['mode'] in ('s0_observation','s1_support')
    if independent:
        required.add('s0_scope_id' if t['mode']=='s0_observation' else 's1_scope_id')
    if isinstance(scope,dict) and scope.get('permission') in LOCAL_PERMISSIONS:required.add('local_execution')
    if not isinstance(scope,dict) or set(scope)!=required or scope.get('schema') not in (SCHEMA,RECOVERY_SCOPE_SCHEMA):raise ValueError('launch_scope_shape')
    if scope['schema']==RECOVERY_SCOPE_SCHEMA and scope.get('permission')!='supervised_t1_local':raise ValueError('recovery_scope_T1_only')
    if (Path(scope['root']).resolve()!=service.directory or scope['task_id']!=task_id or
        scope['binding']!=t['binding'] or scope['budget']!=t['frozen_budget'] or
        scope['run_generation']!=t.get('run_generation',0)):raise ValueError('launch_scope_frozen_binding_changed')
    from first_inspect_owner import requested as first_inspect_requested
    first_inspect=first_inspect_requested(scope)
    if t['mode']=='current_entry' and scope['permission']!='supervised_entry_local' and not first_inspect:
        raise ValueError('current_entry_owner_only')
    if not independent and t['mode'] not in ('trial','current_entry'):raise ValueError('launch_requires_original_supervised_trial')
    raw=(service.path(task_id)/'frozen-plan.json').read_bytes()
    from legacy import digest
    plan=load_json(raw)
    if (hashlib.sha256(raw).hexdigest()!=t['binding']['file_sha256'] or digest(plan)!=t['binding']['plan_sha256'] or
        plan.get('revision')!=t['binding']['revision']):raise ValueError('frozen_plan_changed')
    if (t['binding']['plan_id']!=plan['plan_id'] or
        t['binding']['scope']['first_turn']!=1 or t['binding']['scope']['last_turn']!=1):
        raise ValueError('bootstrap_bound_first_turn_scope_required')
    if scope['permission']=='select_support_once' and t['mode']!='s1_support':
        raise ValueError('independent_s1_task_required')
    if scope['permission'] not in ('connect_observe_only','capture_calibration_only','select_support_once',*LOCAL_PERMISSIONS):
        raise ValueError('launch_action_scope_not_implemented')
    if scope['permission']=='capture_calibration_only' and (
        scope['runtime_event'] is not None or scope['collector'] is not None or
        scope['max_frames'] != 1 or not isinstance(scope['device_config'],dict) or
        scope['device_config'].get('binding_query')!='bundled_v1'):
        raise ValueError('calibration_one_frame_bundled_no_fabricated_context')
    if not all(isinstance(scope[k],str) and scope[k].strip() for k in ('operator','user_authorization_ref')):
        raise ValueError('current_explicit_scope_reference_required')
    if first_inspect:
        from first_inspect_owner import authorize
        authorize(service,t,scope)
    elif t['mode']=='current_entry':
        g=t['current_entry']
        if (scope['user_authorization_ref']!=g['authorization_ref'] or scope['operator']!=g['operator']
                or scope['device_config']['instance']!=1):raise ValueError('current_entry_owner_binding_changed')
        from current_entry_grant import authorize
        with service.registry.connect() as db:
            authorize(service,db,t,g['normal_entry_authority_id'],1,scope['operator'],scope['user_authorization_ref'])
    elif not independent:
        reject_other_independent_grant(service,scope['user_authorization_ref'])
    frame_limit=2000 if scope['permission']=='supervised_t1_local' else (60 if scope['permission'] in LOCAL_PERMISSIONS else 3)
    if type(scope['max_frames']) is not int or not 0<=scope['max_frames']<=frame_limit:raise ValueError('bounded_read_frames_required')
    clocks=[scope['issued'],scope['expires'],now]
    if not all(valid_clock(c) for c in clocks) or any(any(c[k]!=now[k] for k in CLOCK) for c in clocks):
        raise ValueError('launch_scope_clock_changed')
    start,end,current=[c['now_ms'] for c in clocks]
    deadline=600000 if scope['permission']=='supervised_t1_local' else (90000 if scope['permission'] in LOCAL_PERMISSIONS else 60000)
    if not start<=current<end or not 0<end-start<=deadline:raise ValueError('launch_scope_expired_or_unbounded')
    config=scope['device_config']
    if t['mode']=='s0_observation':
        grant=t['s0_observation']
        if (scope['permission']!='capture_calibration_only' or scope['s0_scope_id']!=grant['scope_id']
            or scope['user_authorization_ref']!=grant['authorization_ref']
            or not isinstance(config,dict) or str(config.get('instance'))!=grant['device_binding']['instance']
            or config.get('capture_encoding')!='mumu_native_rgba_v1'
            or end-start>grant['budget']['timeout_ms']):
            raise ValueError('independent_s0_launch_scope_changed')
    if t['mode']=='s1_support':
        grant=t['s1_support']
        if (scope['permission']!='select_support_once' or scope['s1_scope_id']!=grant['scope_id']
            or scope['user_authorization_ref']!=grant['authorization_ref']
            or scope['max_frames']!=2 or scope['collector'] is not None or scope['runtime_event'] is not None
            or not isinstance(config,dict) or str(config.get('instance'))!=grant['device_binding']['instance']
            or config.get('binding_query')!='bundled_v1' or config.get('capture_encoding')!='mumu_native_rgba_v1'
            or end-start>grant['budget']['timeout_ms']):
            raise ValueError('independent_s1_launch_scope_changed')
    restart=t.get('fresh_after_abandoned_skill')
    if restart is not None and config.get('instance')!=restart['instance']:
        raise ValueError('abandoned_skill_new_instance_changed')
    if restart is not None and not t.get('continuation_kind'):
        trial=(scope.get('local_execution') or {}).get('trial') or {}
        if (scope['permission']!='supervised_t1_local' or
                scope['user_authorization_ref']!=restart['authorization_ref'] or
                trial.get('initial_scene')!='support_list' or trial.get('costs',{}).get('entries')!=1):
            raise ValueError('abandoned_skill_new_support_entry_scope_required')
    if (not isinstance(config,dict) or set(config)-{'install','instance','command_timeout_seconds','binding_query','capture_encoding'} or
        not isinstance(config.get('install'),str) or not config['install'].strip() or type(config.get('instance')) is not int or config['instance']<0):
        raise ValueError('explicit_01_device_config_required')
    timeout=config.get('command_timeout_seconds',15)
    if type(timeout) not in (int,float) or not math.isfinite(timeout) or not 1<=timeout<=15:raise ValueError('bounded_device_timeout_required')
    if config.get('binding_query','serial_v1') not in ('serial_v1','bundled_v1','bundled_host_vm_v1'):raise ValueError('binding_query_invalid')
    if config.get('capture_encoding','adb_png') not in ('adb_png','adb_raw_rgba_v1','adb_raw_gzip_v1','mumu_native_rgba_v1'):raise ValueError('capture_encoding_invalid')
    if not all((Path(config['install'])/'nx_main'/name).is_file() for name in ('adb.exe','MuMuManager.exe')):
        raise ValueError('original_01_installation_files_missing')
    if (service.path(task_id)/'STOP').exists() or t['status'] in ('completed','failed','stopped'):
        raise ValueError('task_stopped_new_run_generation_required')
    if t.get('pause_requested') or t.get('requires_reconciliation'):raise ValueError('task_reconciliation_required')
    if scope['collector'] is not None and (not isinstance(scope['collector'],dict) or set(scope['collector'])!={'directory','identity'}):
        raise ValueError('existing_collector_contract_required')
    if scope['permission'] in LOCAL_PERMISSIONS:
        validate_local_execution(service,t,scope)
        if first_inspect:
            budget=t['execution_budget'] if t.get('owner_launch_claimed') else service.family_budget(task_id)['remaining']
            if end-current>budget['timeout_ms']:raise ValueError('family_session_time_budget_exhausted')
        import task_owner_host
        support=scope['permission']=='supervised_support_local'
        marker='LOCAL_SUPPORT_SCOPE_SCHEMA' if support else 'LOCAL_T1_SCOPE_SCHEMA'
        expected='automata-supervised-support-local-1' if support else 'automata-supervised-t1-local-1'
        if scope['permission']=='supervised_team_local':marker,expected='LOCAL_TEAM_SCOPE_SCHEMA','automata-supervised-team-local-1'
        if scope['permission']=='supervised_entry_local':marker,expected='LOCAL_ENTRY_SCOPE_SCHEMA','automata-supervised-entry-local-1'
        if getattr(task_owner_host,marker,None)!=expected:
            raise ValueError('01_local_team_scope_consumer_missing' if scope['permission']=='supervised_team_local' else ('01_local_support_scope_consumer_missing' if support else '01_local_T1_scope_consumer_missing'))
    return t,scope['expires']['now_ms']-now['now_ms']


def validate_local_execution(service,task,scope):
    """Semantic request only. 01 builds owner-bound grants after connection."""
    from execution_trial import LEAVES
    from legacy import digest
    local=scope['local_execution']
    if isinstance(local,dict) and 'temporary_support' in local:
        raise ValueError('legacy_temporary_support_requires_current_policy_selection')
    support=scope['permission']=='supervised_support_local'
    team=scope['permission']=='supervised_team_local'
    first_entry=scope['permission']=='supervised_entry_local'
    plan=load_json((service.path(task['task_id'])/'frozen-plan.json').read_bytes())
    keys={'trial','lifecycle','entry','support_policy','ap_amendment_id','stop_at'}
    if scope.get('schema')==RECOVERY_SCOPE_SCHEMA:keys.add('recovery_authority')
    if scope['permission']=='supervised_t1_local' and isinstance(local,dict) and 'normal_entry' in local:keys.add('normal_entry')
    if first_entry:keys.add('normal_entry')
    if support:keys.add('post_select_frames')
    if team:keys.update(('team_edits','post_edit_frames'))
    if not isinstance(local,dict) or set(local)!=keys:
        raise ValueError('local_execution_shape')
    stop='support_selected_then_observe_team' if support else 'T1_success_then_observe_T2_no_input'
    if not support and not team and plan['turns'][0]['result_requirements'].get('require_settlement'):
        stop='battle_settlement_stop_no_repeat'
    if team:stop='team_layout_corrected_then_observe'
    if first_entry:stop='enter_quest_then_capture_once'
    preparation=team and local.get('team_edits') in ([{'kind':'team_change_formation'}],[{'kind':'team_open_master_equipment'}])
    notice=team and local.get('team_edits')==[{'kind':'dismiss_login_bonus'}]
    home=team and local.get('team_edits') in ([{'kind':'home_list_scroll'}],[{'kind':'home_open_main_interlude'}],[{'kind':'main_interlude_list_scroll'}],[{'kind':'home_open_crown'}])
    if preparation:stop='team_preparation_opened_then_observe'
    if notice:stop='login_notice_dismissed_then_observe'
    if home:stop={'home_list_scroll':'home_list_scrolled_then_observe','home_open_main_interlude':'home_entry_opened_then_observe','home_open_crown':'home_entry_opened_then_observe','main_interlude_list_scroll':'main_interlude_scrolled_then_observe'}[local['team_edits'][0]['kind']]
    if local['stop_at']!=stop:raise ValueError('local_support_stop_required' if support else 'local_T1_stop_required')
    trial=local['trial'];keys={'max_inputs','leaf_limits','costs','action_refs','initial_scene','stop_at'}
    if scope['permission']=='supervised_t1_local' and isinstance(trial,dict) and 'apple_refill' in trial:keys.add('apple_refill')
    if not isinstance(trial,dict) or set(trial)!=keys:raise ValueError('local_trial_shape')
    shared=service.family_budget(task['task_id']);remaining=shared['remaining']
    # Revalidating an installed scope must not charge its ceiling a second
    # time after each leaf. Dispatch still reserves against the original trial
    # counters and family journal. Only the identical persisted owner scope
    # can use the launch-time ceiling; a new/changed scope cannot reclaim it.
    if task.get('startup') or task.get('owner_launch_claimed'):
        startup=task.get('startup')
        if not isinstance(startup,dict) or not startup.get('scope_sha256'):
            raise ValueError('installed_local_scope_record_missing')
        try:
            raw=(service.path(task['task_id'])/'owner-scope.json').read_bytes()
            installed=load_json(raw)
        except (OSError,ValueError) as exc:
            raise ValueError('installed_local_scope_record_invalid') from exc
        if hashlib.sha256(raw).hexdigest()!=startup['scope_sha256']:
            raise ValueError('installed_local_scope_record_changed')
        if installed!=scope:
            raise ValueError('installed_local_scope_changed')
        if task.get('owner_launch_claimed'):
            remaining=task['execution_budget']
    if type(trial['max_inputs']) is not int or not 0<trial['max_inputs']<=min(100,remaining['max_inputs']):raise ValueError('local_input_budget_exceeded')
    leaves=trial['leaf_limits']
    if not isinstance(leaves,dict) or not leaves or any(k not in LEAVES or type(v) is not int or not 0<v<=100 for k,v in leaves.items()):
        raise ValueError('local_leaf_not_implemented_or_unbounded')
    if leaves.get('refresh_support',0)>remaining['support_refreshes']:raise ValueError('local_refresh_budget_exceeded')
    normal=None
    if 'normal_entry' in local:
        if not isinstance(local['normal_entry'],dict) or set(local['normal_entry'])!={'authorization_id'}:raise ValueError('normal_entry_authority_reference_required')
        normal=service.normal_quest_entry_authority(task['task_id'],local['normal_entry']['authorization_id'])
        import execution_trial
        if getattr(execution_trial,'NORMAL_ENTRY_COST_SCHEMA',None)!='automata-normal-entry-cost01-1':raise ValueError('01_normal_entry_cost_consumer_missing')
        if not leaves.get('enter_quest') or leaves['enter_quest']>normal['max_entries']:raise ValueError('normal_entry_authority_leaf_limit_exceeded')
    costs=trial['costs']
    if not isinstance(costs,dict) or set(costs)!={'ap','entries','retreats','refills','quartz','command_spells'} or any(
        type(v) is not int or v<0 or (not (k=='ap' and v==0) and (remaining[k] is None or v>remaining[k]))
        for k,v in costs.items()) or any(costs[k] for k in ('quartz','command_spells')):
        raise ValueError('local_cost_budget_exceeded')
    if normal is not None and (costs['entries']<1 or costs['entries']>normal['max_entries']):raise ValueError('normal_entry_authority_cost_limit_exceeded')
    if costs['refills']:
        import execution_trial
        if getattr(execution_trial,'RESOURCE_REFILL_SCHEMA',None)!='automata-apple-refill-1':raise ValueError('01_apple_consumer_contract_missing')
        from apple_refill01 import policy
        policy(trial)
        if local['entry'].get('allow_apples') is not True:raise ValueError('explicit_apple_entry_permission_required')
    elif 'apple_refill' in trial:raise ValueError('zero_refill_scope_cannot_set_apple_policy')
    last=shared['ap_amendments'][-1]['id'] if shared['ap_amendments'] else None
    if local['ap_amendment_id']!=last:raise ValueError('local_cost_amendment_changed')
    refs={a['action_id'] for t in plan['turns'] for a in t['regular_actions']+t['sl_actions']}|{g['group_id'] for t in plan['turns'] for g in t['groups']}
    if not isinstance(trial['action_refs'],list) or not all(isinstance(x,str) for x in trial['action_refs']) or not set(trial['action_refs'])<=refs:raise ValueError('local_action_outside_frozen_plan')
    if not isinstance(trial['initial_scene'],str) or not trial['initial_scene'] or not isinstance(trial['stop_at'],dict) or trial['stop_at'].get('kind') not in ('scope_success','after_effect','after_capture','first_leaf'):raise ValueError('local_trial_stop_required')
    stop=trial['stop_at']
    if stop['kind']=='after_capture' and (set(stop)!={'kind','action_ref','max_frames'} or stop['action_ref'] not in ('enter_quest','dismiss_support_expired','title_touch','refresh_support','confirm_support_refresh','settlement_next','decline_friend_request','repeat_quest','select_apple','confirm_apple') or
            type(stop['max_frames']) is not int or not 1<=stop['max_frames']<=12 or leaves.get(stop['action_ref'])!=1):
        raise ValueError('local_enter_capture_stop_required')
    life=local['lifecycle']
    if not isinstance(life,dict) or set(life)!={'close','launch','failure_branch','stop_at'} or any(type(life[k]) is not int or not 0<=life[k]<=min(100,remaining[k]) for k in ('close','launch')) or life['failure_branch'] not in ('critical','break','either','probe') or life['stop_at'] not in ('absence','launch','reconciled'):
        raise ValueError('local_lifecycle_budget_or_branch_invalid')
    if life['close'] or life['launch']:raise ValueError('local_lifecycle_use_independent_scope_v2_timing_required')
    if scope.get('schema')==RECOVERY_SCOPE_SCHEMA:
        from recovery_auth06 import validate_ceiling,units
        c=validate_ceiling(local['recovery_authority'],scope['issued'],scope['expires']['now_ms'])
        wanted=units(c);wanted['max_inputs']+=trial['max_inputs']
        wanted['support_refreshes']+=leaves.get('refresh_support',0)
        for k,v in costs.items():wanted[k]+=v
        if any(v and (remaining[k] is None or v>remaining[k]) for k,v in wanted.items()):raise ValueError('recovery_launch_aggregate_budget_exceeded')
        if c.get('reentry') and c['reentry']['leaf_limits'].get('select_support') and local.get('support_policy') is None:
            raise ValueError('support_policy_choice_required_before_reborrow')
    entry=local['entry']
    if not isinstance(entry,dict) or set(entry)!={'quest_label','entry_mode','region','allow_apples'} or not entry['quest_label'] or entry['entry_mode']!='player_selected_initial' or entry['region']!='JP' or type(entry['allow_apples']) is not bool:
        raise ValueError('local_player_entry_declaration_invalid')
    from t1_policy06 import resolve
    if local.get('support_policy') is not None:
        resolve(service,task['task_id'],local['support_policy'],scope['issued'])
    elif leaves.get('select_support'):
        raise ValueError('support_policy_choice_required_before_borrow')
    if support:
        if set(leaves)-set(SUPPORT_LEAVES) or leaves.get('select_support',0)>1:raise ValueError('support_only_navigation_leaves_required')
        if any(costs.values()) or life['close'] or life['launch']:raise ValueError('support_no_entry_lifecycle_or_resource_costs')
        if trial['action_refs'] or trial['initial_scene']!='support_list' or trial['stop_at']!={'kind':'after_effect','action_ref':'select_support'}:
            raise ValueError('support_trial_select_effect_stop_required')
        if entry['allow_apples']:raise ValueError('support_scope_no_apple_permission')
        count=local['post_select_frames']
        if type(count) is not int or not 1<=count<=3 or scope['max_frames']<count:raise ValueError('support_post_selection_1_to_3_frames_required')
    if first_entry:
        marker=task.get('independent_current_team') or task.get('independent_s1_source') or {}
        roles={'team_open_master_equipment':1,'team_return_master_equipment':1,'enter_quest':1}
        device=scope['device_config']
        if (marker.get('target_task_id')!=task['task_id'] or not normal or marker.get('authority_id')!=normal['authorization_id']
              or scope['binding']['file_sha256']!='ca54cfe5fec1f8ee16a43a3e97162b4d26ebff031900471889e7d4070bd7873c'
              or device.get('instance')!=1 or device.get('capture_encoding')!='mumu_native_rgba_v1'
              or entry['quest_label']!=plan['quest_reentry']['quest_identity'] or entry['allow_apples'] or local['support_policy'] is not None
              or trial['initial_scene']!='team_confirmation' or trial['max_inputs']!=3 or trial['action_refs']
              or leaves!=roles or costs!={'ap':0,'entries':1,'retreats':0,'refills':0,'quartz':0,'command_spells':0}
              or trial['stop_at']!={'kind':'after_capture','action_ref':'enter_quest','max_frames':1}):
            raise ValueError('independent_team_to_one_normal_entry_scope_required')
    if team:
        import execution_trial
        team_leaves=getattr(execution_trial,'ENTRY_NAVIGATION_LEAVES' if home else ('ENTRY_NOTICE_LEAVES' if notice else ('TEAM_PREPARATION_LEAVES' if preparation else 'TEAM_EDIT_LEAVES')),())
        valid_names={'home_list_scroll','home_open_main_interlude','main_interlude_list_scroll','home_open_crown'} if home else ({'dismiss_login_bonus'} if notice else ({'team_change_formation','team_open_master_equipment','team_return_master_equipment'} if preparation else {x for x in team_leaves if isinstance(x,str) and x.startswith('team_')}))
        if not team_leaves or not set(team_leaves)<=set(LEAVES) or not set(team_leaves)<=valid_names:raise ValueError('01_team_preparation_leaves_missing' if preparation else '01_team_edit_leaves_missing')
        if not task.get('continuation_parent'):raise ValueError('team_edit_requires_verified_entry_continuation')
        if set(leaves)-set(team_leaves) or any(costs.values()) or life['close'] or life['launch'] or entry['allow_apples']:
            raise ValueError('team_edit_only_no_entry_or_costs')
        if not preparation and not notice and not home and local['team_edits']!=[{'kind':'swap_slots','slots':[1,2]}]:raise ValueError('team_edit_only_confirmed_slot_1_2_swap')
        if (preparation or notice or home) and (set(leaves)!={local['team_edits'][0]['kind']} or any(v>1 for v in leaves.values())):
            raise ValueError('team_preparation_single_open_only')
        if (notice or home) and (trial['max_inputs']!=1 or scope['device_config']['capture_encoding']!='mumu_native_rgba_v1'):
            raise ValueError('single_native_login_notice_scope_required')
        initial_scene=('main_interlude_list' if local['team_edits'][0]['kind']=='main_interlude_list_scroll' else 'home') if home else ('login_bonus_popup' if notice else ('team_confirmation' if preparation else 'team_formation_configuration'))
        if trial['action_refs'] or trial['initial_scene']!=initial_scene or trial['stop_at'].get('kind')!='after_effect' or trial['stop_at'].get('action_ref') not in leaves:
            raise ValueError('team_edit_effect_stop_required')
        count=local['post_edit_frames']
        if type(count) is not int or not 1<=count<=3 or scope['max_frames']<count:raise ValueError('team_edit_post_frames_required')
    return dict(valid=True,shared_budget=shared,local_scope_sha256=digest(local),input_granted=False)


def prepare_local_grants(service,task_id,runtime,scope):
    """01-only handoff after connect. Builds declarations from actual owner/Store."""
    t,_=validate_scope(service,task_id,scope,runtime.session.clock())
    if scope['permission'] not in LOCAL_PERMISSIONS:raise ValueError('supervised_local_scope_required')
    if runtime.bridge.store.path.resolve()!=(service.path(task_id)/'bridge.sqlite3').resolve() or runtime.scope!=t['binding']['scope']:
        raise ValueError('local_runtime_store_scope_mismatch')
    state=runtime._check()
    if any(state[k]!=v for k,v in runtime.task_binding.items()):raise ValueError('local_runtime_binding_changed')
    from support_policy import freeze_support
    now=runtime.session.clock();local=scope['local_execution'];clock={k:now[k] for k in ('host_id','boot_id','domain_id','unit')}
    common=dict(task_binding=deepcopy(runtime.task_binding),scope=deepcopy(runtime.scope),operator=scope['operator'],
        authorization_ref=scope['user_authorization_ref'])
    from t1_policy06 import resolve
    policy=resolve(service,task_id,local['support_policy'],now) if local.get('support_policy') else None
    if policy and policy['expires']['now_ms']<scope['expires']['now_ms']:
        raise ValueError('support_policy_expires_before_scope')
    temp=None  # No implicit old debug policy, including in strict mode.
    entry=dict(local['entry'],schema='automata-player-entry-declaration-1',task_binding=common['task_binding'],
        operator=common['operator'],authorization_ref=common['authorization_ref'])
    trial=dict(common,**deepcopy(local['trial']),schema='automata-supervised-trial-1',owner=deepcopy(runtime.session.lease.owner),
        device=deepcopy(runtime.session.binding),clock=clock,expires_ms=scope['expires']['now_ms'],
        evidence_kind='offline_fixture' if runtime.mode=='offline' else 'supervised_real')
    life=local['lifecycle']
    lifecycle=dict(common,schema='automata-t1-lifecycle-trial-1',owner=trial['owner'],device=trial['device'],clock=clock,
        expires_ms=trial['expires_ms'],evidence_kind=trial['evidence_kind'],limits={k:life[k] for k in ('close','launch')},
        failure_branch=life['failure_branch'],stop_at=life['stop_at'])
    navigation_only=scope['permission'] in ('supervised_support_local','supervised_team_local')
    grants=dict(support_policy=policy,temporary_support=temp,entry=entry,trial=trial,lifecycle=None if navigation_only else lifecycle,
        local_only=True,remote_t1_call_allowed=False,T2_inputs_allowed=False,visual_acceptance_changed=False,
        permission=scope['permission'],stop_at=local['stop_at'],post_select_frames=local.get('post_select_frames'),
        enter_quest_allowed=not navigation_only,post_edit_frames=local.get('post_edit_frames'),team_edits=deepcopy(local.get('team_edits')),
        normal_entry_authorization=service.normal_quest_entry_authority(task_id,local['normal_entry']['authorization_id']) if 'normal_entry' in local else None)
    if scope.get('schema')==RECOVERY_SCOPE_SCHEMA:
        from recovery_auth06 import record_launch
        record_launch(service,task_id,runtime,scope)
        grants['recovery_authority']=deepcopy(local['recovery_authority'])
        # Independent lifecycle is installed at its original pre-card checkpoint.
        grants['lifecycle']=None
    state=runtime._check()
    from execution_entry_reconcile import completed_enter_proof
    completed_enter=completed_enter_proof(state) if getattr(runtime,'entry_session',None) else None
    if trial['leaf_limits'].get('enter_quest') or completed_enter:
        if grants['normal_entry_authorization'] is not None:
            grants['trial']['normal_entry_authorization']=deepcopy(grants['normal_entry_authorization'])
        from entry_trial06 import record
        record(service,task_id,runtime,scope,grants)
    return grants


def with_recovery_authority(service,task_id,scope,ceiling,now=None):
    """Return a validated v2 COPY; no Store/grant/owner launch or time renewal.

    Caller supplies an already explicit T1 scope and bounded recovery ceiling.
    In particular this helper never fills in a clock, policy, budget or source.
    """
    if scope.get('schema') not in (SCHEMA,RECOVERY_SCOPE_SCHEMA):
        raise ValueError('launch_scope_shape')
    result=deepcopy(scope)
    result['schema']=RECOVERY_SCOPE_SCHEMA
    if not isinstance(result.get('local_execution'),dict):raise ValueError('local_execution_required')
    result['local_execution']['recovery_authority']=deepcopy(ceiling)
    validate_scope(service,task_id,result,now)
    return result


def scope_template(service,task_id):
    from execution_timing import valid_clock
    issued=read_clock()
    if not valid_clock(issued):
        raise ValueError('launch_scope_clock_unavailable:'+str(issued.get('error_detail') or issued.get('error') or 'invalid_host_clock'))
    with service.registry.connect() as db:t=service._row(db,task_id)
    result=dict(schema=SCHEMA,root=str(service.directory),task_id=task_id,binding=t['binding'],budget=t['frozen_budget'],
        run_generation=t.get('run_generation',0),device_config=dict(install='',instance=0,command_timeout_seconds=15,binding_query='serial_v1'),
        operator='',user_authorization_ref='',permission='connect_observe_only',max_frames=0,
        issued=issued,expires=None,runtime_event=None,collector=None)
    if t['mode'] in ('s0_observation','s1_support'):
        grant=t[t['mode']]
        result['user_authorization_ref']=grant['authorization_ref']
        if t['mode']=='s0_observation':
            result.update(s0_scope_id=grant['scope_id'],permission='capture_calibration_only',max_frames=1)
        else:
            result.update(s1_scope_id=grant['scope_id'],permission='select_support_once',max_frames=2)
        result['device_config'].update(instance=int(grant['device_binding']['instance']),
            binding_query='bundled_v1',capture_encoding='mumu_native_rgba_v1')
    return result


def _owner_command(service,task_id,scope,remaining):
    from alice_owner_install import PLAN_ID,FILE_SHA,registered_command
    request=service.path(task_id)/'owner-launch.json'
    python=ROOT/'dev/fgo_automata/.venv-vision/Scripts/python.exe'
    default=(str(ROOT),[str(python),str(ROOT/'dev/fgo_automata/launcher.py'),'--task-session',str(request)])

    def resolve_alice():
        nonlocal remaining
        from first_inspect_owner import requested
        factory=registered_command
        if requested(scope):
            from alice_owner_install import registered_first_inspect_command
            factory=registered_first_inspect_command
        command=factory(ROOT,python,request,remaining)
        # The factory check can outlast a grant or a STOP can arrive during the probe.
        _,remaining=validate_scope(service,task_id,scope)
        return command

    command=select_owner(scope['permission'],scope['binding'],default,PLAN_ID,FILE_SHA,resolve_alice)
    return command,remaining


def check_owner_scope(service,task_id,path):
    try:
        scope=load_json(Path(path).read_bytes())
        _,remaining=validate_scope(service,task_id,scope)
        _,remaining=_owner_command(service,task_id,scope,remaining)
        return dict(status='ready_to_request_original_owner',remaining_ms=remaining,
            permission=scope['permission'],deployment=diagnostics(service.directory,task_id),
            game_execution_ready=False,device_connected_by_check=False,model_started=False)
    except (OSError,ValueError) as exc:
        return dict(status='blocked',reason=str(exc),game_execution_ready=False,
            device_connected_by_check=False,model_started=False)


def diagnostics(root=None,task_id=None,metadata=None):
    root=task_root(root);health=None;error=None
    endpoint=root/'session-host/endpoint.json'
    if endpoint.exists():
        from task_session import SessionClient
        reply=SessionClient(root).call('health',timeout=1)
        if reply.get('host_id') and reply.get('pid'):health=reply
        else:error='host_disconnected_reconcile_no_retry'
    if not task_id and health and health.get('task_id'):task_id=health['task_id']
    t=metadata
    if task_id and t is None:
        service=TaskService(root)
        with service.registry.connect() as db:t=service._row(db,task_id)
    startup=(t or {}).get('startup') or (t or {}).get('launch_diagnostic') or {}
    stopped=bool(task_id and (root/'tasks'/task_id/'STOP').exists())
    bound=bool(health and health.get('task_id')==task_id and health.get('owner_attached'))
    state=('no_task' if not task_id else 'waiting_scope')
    if health and health.get('phase')=='control_only':state='control_only'
    elif bound:state=startup.get('state','device_bound')
    elif error:state='disconnected_reconcile'
    elif startup:state=startup.get('state','not_connected')
    if health and task_id and health.get('task_id') not in (None,task_id):state='other_task_running'
    if stopped:state='stopped'
    return dict(schema='automata-task-deployment-status-1',root=str(root),state=state,task_id=task_id,
        endpoint_present=endpoint.exists(),host_reachable=health is not None,host=health,
        device_connected=bool(bound and health.get('device_connected')),owner_bound=bound,
        task_bound=bound,executing=False,stop_latched=stopped,reason=error or startup.get('reason'),
        detail=startup,automatic_resume=False,model_started=False)


def request_owner(service,task_id,grant_path):
    """Called by original 05 start route; only a complete explicit scope spawns 01."""
    if not grant_path:return dict(status='waiting_scope',deployment=diagnostics(service.directory,task_id),process_started=False)
    try:
        scope_bytes=Path(grant_path).read_bytes();scope=load_json(scope_bytes);task,remaining=validate_scope(service,task_id,scope)
    except (OSError,ValueError) as exc:
        with service.registry.transaction() as db:
            t=service._row(db,task_id);t['launch_diagnostic']=dict(state='expired' if 'expired' in str(exc) else 'waiting_scope',reason=str(exc));service._save(db,t)
        return dict(status='blocked',reason=str(exc),process_started=False,deployment=diagnostics(service.directory,task_id))
    def running(current):
        return dict(status='already_running' if current['task_bound'] else 'owner_host_busy',deployment=current,process_started=False)

    current=diagnostics(service.directory,task_id,task)
    if current['host_reachable']:return running(current)
    if task.get('startup'):
        return dict(status='launch_already_recorded_reconcile',process_started=False,deployment=current)
    try:
        (cwd,argv),_=_owner_command(service,task_id,scope,remaining)
        current=diagnostics(service.directory,task_id,task)
        if current['host_reachable']:return running(current)
    except (OSError,ValueError) as exc:
        return dict(status='blocked',reason=str(exc),process_started=False,deployment=current)
    with service.registry.transaction() as db:
        t=service._row(db,task_id)
        if t.get('startup'):return dict(status='launch_already_recorded_reconcile',process_started=False,deployment=current)
        t['startup']=dict(state='starting',reason='original_01_launcher_requested',grant_file=str(Path(grant_path).resolve()),
            scope_sha256=hashlib.sha256(scope_bytes).hexdigest(),automatic_retry=False)
        from first_inspect_owner import requested, reserved_child
        if requested(scope):
            ref=scope['user_authorization_ref']
            if reserved_child(db,ref) not in (None,task_id):
                return dict(status='blocked',reason='first_inspect_authorization_requires_original_child',process_started=False)
            t['startup']['first_inspect_ref']=ref
        service._save(db,t)
    frozen_scope=service.path(task_id)/'owner-scope.json'
    with frozen_scope.open('xb') as stream:stream.write(scope_bytes)
    request=service.path(task_id)/'owner-launch.json'
    write(request,dict(root=str(service.directory),task_id=task_id,scope_file=str(frozen_scope.resolve())))
    log=(service.path(task_id)/'owner-launch.log').open('ab')
    try:
        proc=subprocess.Popen(argv,cwd=cwd,
            stdout=log,stderr=log,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0),
            env=dict(os.environ,PYTHONUTF8='1',PYTHONIOENCODING='utf-8'))
    except Exception:
        with service.registry.transaction() as db:
            t=service._row(db,task_id);t['startup'].update(state='not_connected',reason='launcher_spawn_failed_no_retry');service._save(db,t)
        raise
    finally:log.close()
    return dict(status='launcher_requested',process_started=True,launcher_pid=proc.pid,
        note='launcher PID is not proof of a connected device; read authenticated health',request_file=str(request))
