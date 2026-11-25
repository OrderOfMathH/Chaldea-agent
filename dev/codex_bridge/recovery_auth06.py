"""Local-only bounded recovery authority. Original Store/installers/journals only.

No device/model calls, worker, cursor, entity book or remote runtime parameter.
01 consumes the reviewed installer hooks; absent consumers fail before intent.
"""
from copy import deepcopy
import math
from legacy import digest
from execution_timing import valid_clock

VERSION='t1-recovery-auth06-20261105-1'
SCHEMA='automata-t1-recovery-request06-1'
CEILING='automata-t1-recovery-ceiling06-1'
CLOCK=('host_id','boot_id','domain_id','unit')
NAV=('recovery_continue',)
REENTRY=('open_battle_menu','choose_retreat','confirm_retreat','open_same_quest',
    'refresh_support','select_support','enter_quest','support_details','support_return',
    'support_scroll','support_skill_panel')
COSTS=('ap','entries','retreats','refills','quartz','command_spells')
POLICY=('confidence','stable_frames','stable_ms','max_gap_ms','max_age_ms','deadline_ms','exit_timeout_ms','close_not_after_ms')
# Reviewed code-side measurement registry. No request boolean can add a record.
# No actual window was accepted in this engineering task.
ACCEPTED_TIMING06={}

def require(ok,why):
    if not ok:raise ValueError(why)
def finite(x):return type(x) in (int,float) and math.isfinite(x)
def stamp(b):return b.store.stop_file.stat().st_mtime_ns if b.store.stop_file.exists() else None
def units(c):
    result=dict(max_inputs=0,close=0,launch=0,support_refreshes=0,**{k:0 for k in COSTS})
    life=c.get('lifecycle')
    if life:
        for k in ('close','launch'):result[k]=life[k]
    for kind in ('navigation','reentry'):
        a=c.get(kind)
        if a:
            result['max_inputs']+=a['max_inputs'];result['support_refreshes']+=a['leaf_limits'].get('refresh_support',0)
            for k in COSTS:result[k]+=a['costs'][k]
    return result

def timing(policy,basis,now,expires,*,production=False,probe=False):
    require(isinstance(policy,dict) and set(policy)==set(POLICY),'recovery_exact_local_timing_policy_required')
    require(all(finite(v) for v in policy.values()),'recovery_timing_nonfinite_or_boolean')
    require(.95<=policy['confidence']<=1 and type(policy['stable_frames']) is int and 2<=policy['stable_frames']<=100,
        'recovery_timing_confidence_or_frames')
    require(0<policy['stable_ms']<policy['deadline_ms']<=120000 and 0<policy['max_gap_ms']<=1500 and
        0<policy['max_age_ms']<=1500 and 0<policy['exit_timeout_ms']<=30000 and
        now['now_ms']<policy['close_not_after_ms']<=expires,'recovery_timing_bounds')
    require(isinstance(basis,dict) and set(basis)=={'kind','reference','fields'} and
        basis['kind'] in ('bounded_calibration','accepted_measurement') and
        isinstance(basis['reference'],str) and basis['reference'].strip() and
        isinstance(basis['fields'],dict) and set(basis['fields'])==set(POLICY),'recovery_timing_provenance_required')
    for key,ref in basis['fields'].items():
        require(isinstance(ref,dict) and set(ref)=={'value','unit','source_ref'} and ref['value']==policy[key] and
            ref['unit']==('ratio' if key=='confidence' else 'frames' if key=='stable_frames' else 'ms') and
            isinstance(ref['source_ref'],str) and ref['source_ref'].strip(),'recovery_timing_field_source:'+key)
    accepted=(basis['kind']=='accepted_measurement' and ACCEPTED_TIMING06.get(basis['reference'])==
        dict(policy=policy,basis=basis,clock={k:now[k] for k in CLOCK}))
    if production and not probe:require(accepted,'recovery_actual_window_acceptance_missing')
    return dict(config_valid=True,actual_window_accepted=accepted)

def validate_ceiling(c,now,expires,*,production=False):
    require(isinstance(c,dict) and set(c)=={'schema','lifecycle','navigation','reentry','post_enter'} and
        c['schema']==CEILING and c['post_enter']=='pause_reconcile_no_transfer','recovery_ceiling_schema')
    require(any(c[k] for k in ('lifecycle','navigation','reentry')),'recovery_empty_authority')
    a=c['lifecycle']
    if a:
        require(isinstance(a,dict) and set(a)=={'close','launch','failure_branch','stop_at','local_timing_policy','timing_basis'} and
            type(a['close']) is int and 0<a['close']<=100 and type(a['launch']) is int and 0<=a['launch']<=a['close'] and
            a['failure_branch'] in ('critical','break','either','probe') and a['stop_at'] in ('absence','launch','reconciled'),
            'recovery_lifecycle_shape')
        require(a['stop_at']=='absence' or a['launch']>0,'recovery_launch_not_authorized')
        timing(a['local_timing_policy'],a['timing_basis'],now,expires,production=production,probe=a['failure_branch']=='probe')
    for kind,leaves in (('navigation',NAV),('reentry',REENTRY)):
        a=c[kind]
        if a is None:continue
        require(isinstance(a,dict) and set(a)=={'max_inputs','leaf_limits','costs','initial_scene','stop_at'} and
            type(a['max_inputs']) is int and 0<a['max_inputs']<=100 and
            isinstance(a['leaf_limits'],dict) and a['leaf_limits'] and not set(a['leaf_limits'])-set(leaves) and
            all(type(v)is int and 0<v<=100 for v in a['leaf_limits'].values()),'recovery_navigation_bounds')
        require(isinstance(a['costs'],dict) and set(a['costs'])==set(COSTS) and
            all(type(v)is int and 0<=v<=10000 for v in a['costs'].values()) and
            not any(a['costs'][k] for k in ('refills','quartz','command_spells')),'recovery_resource_scope_unsupported')
        require(a['stop_at']=={'kind':'scope_success'},'recovery_stop_contract')
        if kind=='navigation':
            require(a['initial_scene']=='continue_battle' and not any(a['costs'].values()) and c['lifecycle'] and
                c['lifecycle']['stop_at']=='reconciled','recovery_continue_requires_lifecycle_reconcile')
        else:
            require(a['initial_scene'] in ('battle_cards','battle_attack_marker') and
                a['costs']['entries']<=1 and a['leaf_limits'].get('enter_quest',0)<=1 and
                bool(a['costs']['entries'])==bool(a['leaf_limits'].get('enter_quest')) and
                a['costs']['retreats']<=1 and a['leaf_limits'].get('confirm_retreat',0)<=1 and
                bool(a['costs']['retreats'])==bool(a['leaf_limits'].get('confirm_retreat')),'recovery_single_reentry_bounds')
    return c

def record_launch(service,task_id,runtime,scope):
    c=scope['local_execution'].get('recovery_authority')
    if c is None:return
    row=dict(scope=deepcopy(scope),sha256=digest(scope))
    with runtime.session.mutex,runtime.bridge.store.transaction() as db:
        s=runtime._check();prior=s.get('recovery_launch06')
        require(prior is None or prior==row,'recovery_launch_immutable')
        if prior is None:
            s['recovery_launch06']=row;runtime.bridge.store.save(db,s)
            runtime.bridge.store.event(db,'recovery_launch_ceiling06',receipt=row)

def current(service,task_id,r):
    require(r.bridge.store.directory.resolve()==service.path(task_id).resolve(),'recovery_store_root_mismatch')
    require(r.session.lease.held() is True,'recovery_owner_lock_lost')
    require(r.generation==r.session.lifecycle_generation,'recovery_collector_generation_changed')
    if r.mode!='offline':
        from execution_owned_runtime import OwnedRuntime
        require(type(r) is OwnedRuntime and r.session.runtime_holder is r,'recovery_original_owner_runtime_required')
    s=r._check();now=r.session.clock()
    require(valid_clock(now) and stamp(r.bridge) is None and s['phase'] not in ('stopped','paused','uncertain','succeeded'),
        'recovery_STOP_or_unsettled')
    owned=s.get('owned_runtime',{})
    require(not owned.get('pending') and not owned.get('reconciliation_required') and
        not any(x.get('status') in ('intent','dispatched','uncertain') for x in owned.get('requests',{}).values()),
        'recovery_unresolved_owner_operation')
    with r.bridge.store.connect() as db:
        import json
        unresolved=[json.loads(x[0]) for x in db.execute('SELECT body FROM operations')
            if json.loads(x[0]).get('status') in ('intent','dispatched','returned','uncertain')]
    require(all(x['operation_id']==s.get('pending_operation') and x['status']!='uncertain' for x in unresolved),
        'recovery_unresolved_other_operation')
    with service.registry.connect() as db:t=service._row(db,task_id)
    require(t['status'] not in ('completed','failed','stopped') and not t.get('requires_reconciliation') and
        not t.get('pause_requested'),'recovery_task_not_active')
    from t1_policy06 import plan
    plan(service,task_id)
    launch=s.get('recovery_launch06')
    require(launch and launch['sha256']==digest(launch['scope']),'recovery_launch_ceiling_missing')
    scope=launch['scope']
    require(scope['binding']==t['binding'] and scope['budget']==t['frozen_budget'] and
        scope['run_generation']==t.get('run_generation',0) and scope['task_id']==task_id and
        scope['root']==str(service.directory) and r.scope==t['binding']['scope'],'recovery_frozen_scope_changed')
    require(all(scope['issued'][k]==scope['expires'][k]==now[k] for k in CLOCK) and
        scope['issued']['now_ms']<=now['now_ms']<scope['expires']['now_ms'],'recovery_scope_expired_or_clock')
    require(r.task_binding=={k:s[k] for k in ('session_id','plan_sha256','quest_attempt_id')},'recovery_attempt_binding')
    context=dict(task_id=task_id,run_family=t['run_family'],binding=t['binding'],run_generation=t.get('run_generation',0),
        task_binding=deepcopy(r.task_binding),scope=deepcopy(r.scope),owner=deepcopy(r.session.lease.owner),
        device=deepcopy(r.session.binding),device_session_id=r.session.session_id,
        collector_generation=r.generation,party_generation=s['party_generation'],card_generation=s['card_generation'],
        clock={k:now[k] for k in CLOCK},stop_stamp=stamp(r.bridge),launch_sha256=launch['sha256'])
    from task_runs import family_rows
    with service.registry.connect() as db:family=family_rows(db,t['run_family'])
    context['family_stop_stamps']={x['task_id']:((service.path(x['task_id'])/'STOP').stat().st_mtime_ns
        if (service.path(x['task_id'])/'STOP').exists() else None) for x in family}
    return s,t,scope,context,now

def checkpoint(r,s,purpose):
    if purpose=='recovery':
        op=r.bridge.get_operation(s.get('pending_operation')) if s.get('pending_operation') else None
        require(op and op['action']['kind']=='attack' and op['status'] in ('intent','dispatched') and
            [x['role'] for x in op.get('native_steps',[])] in ([],['attack_open']),'recovery_original_pre_card_operation_required')
        require(all(x.get('card_kind')=='normal' and x.get('require_critical') is True for x in op['action']['semantic']) and
            len(op['action']['semantic'])==3,'recovery_original_three_critical_cards_required')
        ref=dict(kind='pre_attack',operation_id=op['operation_id'],action_sha256=digest(op['action']))
    else:
        require(purpose=='reentry' and s['phase']=='reentry_required' and not s.get('pending_operation') and
            s.get('reason') in ('local_reentry_required_missing_cards','local_reentry_required_exhausted'),
            'recovery_original_reentry_checkpoint_required')
        ref=dict(kind='reentry',reason=s['reason'],state_version=s['state_version'])
    ref.update(cursor=s['cursor'],used_actions_sha256=digest(s['used_actions']),retry_sha256=digest(s['retry']))
    return ref

def prepare(service,task_id,r,purpose):
    """No writes. Snapshot request from explicit frozen launch ceiling, no input."""
    with r.session.mutex:
        s,t,scope,ctx,now=current(service,task_id,r);cp=checkpoint(r,s,purpose)
        allocation=deepcopy(scope['local_execution']['recovery_authority'])
        if purpose=='recovery':
            allocation['reentry']=None
            require(allocation['lifecycle'] is not None,'recovery_lifecycle_not_requested')
            allocation['lifecycle']['close']=1
            allocation['lifecycle']['launch']=min(1,allocation['lifecycle']['launch'])
            if allocation['navigation']:
                allocation['navigation'].update(max_inputs=1,leaf_limits={'recovery_continue':1})
        else:allocation.update(lifecycle=None,navigation=None)
        validate_ceiling(allocation,now,scope['expires']['now_ms'],production=r.mode!='offline')
        budget=service.family_budget(task_id)
        return dict(schema=SCHEMA,purpose=purpose,context=ctx,checkpoint=cp,allocation=allocation,
            expected_family_budget_sha256=digest(budget),family_total=deepcopy(budget['total']),expires=deepcopy(scope['expires']),
            user_source={k:scope[k] for k in ('operator','user_authorization_ref')})

def outstanding(s):
    """Unspent capacities are NOT charges. Charges remain original journal events."""
    total=dict(max_inputs=0,close=0,launch=0,support_refreshes=0,**{k:0 for k in COSTS})
    for row in [s.get('supervised_trial'),*s.get('recovery_trials06',{}).values()]:
        if not row:continue
        a=row['authorization'];total['max_inputs']+=max(0,a['max_inputs']-row['used'])
        total['support_refreshes']+=max(0,a['leaf_limits'].get('refresh_support',0)-row['leaves'].get('refresh_support',0))
        for k in COSTS:total[k]+=max(0,a['costs'][k]-row['costs_used'][k])
    row=s.get('t1_lifecycle_trial')
    if row:
        for k in ('close','launch'):total[k]+=max(0,row['authorization']['limits'][k]-row['used'][k])
    return total

def grants(r,request,request_id):
    ctx=request['context'];base=dict(task_binding=ctx['task_binding'],scope=ctx['scope'],owner=ctx['owner'],device=ctx['device'],
        clock=ctx['clock'],expires_ms=request['expires']['now_ms'],operator=request['user_source']['operator'],
        authorization_ref=request['user_source']['user_authorization_ref'],
        evidence_kind='offline_fixture' if r.mode=='offline' else 'supervised_real',recovery_authority06=request_id)
    result={};c=request['allocation']
    for kind in ('navigation','reentry'):
        if c[kind]:result[kind]=dict(base,**deepcopy(c[kind]),schema='automata-supervised-trial-1',action_refs=[],recovery_kind06=kind)
    a=c['lifecycle']
    if a:
        result['lifecycle']=dict(base,schema='automata-t1-lifecycle-trial-1',limits={k:a[k] for k in ('close','launch')},
            **{k:deepcopy(a[k]) for k in ('failure_branch','stop_at','local_timing_policy','timing_basis')})
    return result

def request(service,task_id,request_id,r,req):
    require(isinstance(request_id,str) and 0<len(request_id)<=160,'recovery_request_id_required')
    require(isinstance(req,dict) and req.get('schema')==SCHEMA,'recovery_request_schema')
    with r.session.mutex:
        s=r._state();prior=s.get('recovery_requests06',{}).get(request_id)
        if prior:
            require(prior['request']==req,'recovery_request_id_conflict')
            return inspect(service,task_id,request_id,r)
        expected=prepare(service,task_id,r,req.get('purpose'))
        require(req==expected,'recovery_request_context_scope_budget_CAS')
        s,t,scope,ctx,now=current(service,task_id,r)
        import execution_trial,execution_t1_recovery
        require(getattr(execution_trial,'RECOVERY_AUTH06_SCHEMA',None)==SCHEMA and
            getattr(execution_t1_recovery,'RECOVERY_AUTH06_SCHEMA',None)==SCHEMA,'01_recovery_authority_consumer_missing')
        # No ambiguous prior install may be silently superseded.
        require(all(x['status']=='installed' for x in s.get('recovery_requests06',{}).values()),'recovery_prior_install_uncertain_inspect_only')
        used=units(req['allocation']);ceiling=units(scope['local_execution']['recovery_authority'])
        allocated={k:sum(units(x['request']['allocation'])[k] for x in s.get('recovery_requests06',{}).values()) for k in used}
        require(all(used[k]+allocated[k]<=ceiling[k] for k in used),'recovery_launch_allocation_exhausted')
        budget=service.family_budget(task_id);held=outstanding(s)
        require(budget['remaining']['timeout_ms']>0 and all(not used[k]+held[k] or (budget['remaining'][k] is not None and
            used[k]+held[k]<=budget['remaining'][k]) for k in used),'recovery_aggregate_budget_exceeded')
        base=s.get('supervised_trial')
        require(base is not None and base['authorization']['task_binding']==r.task_binding,'recovery_current_battle_grant_required')
        for kind in ('navigation','reentry'):
            a=req['allocation'][kind]
            if a:require(not set(a['leaf_limits'])&set(base['authorization']['leaf_limits']),'recovery_leaf_authority_conflict')
        built=grants(r,req,request_id)
        local=scope['local_execution']
        if 'reentry' in built and built['reentry']['leaf_limits'].get('select_support'):
            from t1_policy06 import resolve
            require(local.get('support_policy') is not None,'support_policy_choice_required_before_borrow')
            built['reentry']['support_policy06']=resolve(service,task_id,local['support_policy'],now)
        if 'reentry' in built and local.get('normal_entry'):
            built['reentry']['normal_entry_authorization']=service.normal_quest_entry_authority(task_id,local['normal_entry']['authorization_id'])
        row=dict(schema=SCHEMA,version=VERSION,request_id=request_id,request=deepcopy(req),grants=built,status='uncertain',
            automatic_retry=False,device_dispatch=False,visual_acceptance=False,original_battle_sha256=base['sha256'])
        with r.bridge.store.transaction() as db:
            saved=r._check();require(saved==s,'recovery_state_CAS')
            saved.setdefault('recovery_requests06',{})[request_id]=row;r.bridge.store.save(db,saved)
            r.bridge.store.event(db,'recovery_authority_intent06',receipt=row)
        # No dispatch. If an installer or reply fails, retain intent and inspect.
        try:
            for kind in ('lifecycle','navigation','reentry'):
                if kind in built:
                    (r.authorize_t1_recovery if kind=='lifecycle' else r.authorize_trial)(deepcopy(built[kind]))
        except Exception as exc:return dict(row,error=type(exc).__name__+':'+str(exc),reconciliation_required=True)
        return inspect(service,task_id,request_id,r)

def inspect(service,task_id,request_id,r):
    with r.session.mutex:
        s=r._state();row=s.get('recovery_requests06',{}).get(request_id)
        require(row is not None,'recovery_request_missing')
        try:
            _,_,_,ctx,now=current(service,task_id,r)
            require(ctx==row['request']['context'],'recovery_binding_changed_inspect_only')
            require(service.family_budget(task_id)['total']==row['request']['family_total'],'recovery_budget_ceiling_changed')
        except ValueError as exc:
            return dict(row,status='blocked',reason=str(exc),reconciliation_required=True,automatic_retry=False)
        installed={}
        for kind,a in row['grants'].items():
            actual=s.get('t1_lifecycle_trial') if kind=='lifecycle' else s.get('recovery_trials06',{}).get(request_id+':'+kind)
            installed[kind]=bool(actual and actual['authorization']==a and actual['sha256']==digest(a))
        if all(installed.values()) and row['status']=='uncertain':
            with r.bridge.store.transaction() as db:
                saved=r._check();row=deepcopy(row);row['status']='installed';saved['recovery_requests06'][request_id]=row
                r.bridge.store.save(db,saved);r.bridge.store.event(db,'recovery_authority_reconciled06',request_id=request_id)
        return dict(row,installed=installed,reconciliation_required=not all(installed.values()))

def install_guard(r,a,kind):
    s=r._check();ident=a['recovery_authority06'];row=s.get('recovery_requests06',{}).get(ident)
    require(row and row['status']=='uncertain' and row['grants'].get(kind)==a,'recovery_original_service_intent_required')
    from task_service import TaskService
    service=TaskService(r.bridge.store.directory.parent.parent)
    _,_,_,ctx,_=current(service,s['task_id'],r)
    require(ctx==row['request']['context'],'recovery_installer_context_changed')
    return ident+':'+kind

def selected_row(s,a):
    if a.get('recovery_authority06'):
        return s.get('recovery_trials06',{}).get(a['recovery_authority06']+':'+a['recovery_kind06'])
    return s.get('supervised_trial')

def save_trial(s,a,row):
    if a.get('recovery_authority06'):s.setdefault('recovery_trials06',{})[a['recovery_authority06']+':'+a['recovery_kind06']]=row
    else:s['supervised_trial']=row

def select(r,role):
    s=r._check();matches=[]
    for x in s.get('recovery_trials06',{}).values():
        a=x['authorization'];req=s['recovery_requests06'][a['recovery_authority06']]['request'];cp=req['checkpoint']
        if role not in a['leaf_limits'] or a['task_binding']!=r.task_binding:continue
        if cp['kind']=='pre_attack' and cp['operation_id']!=(s.get('t1_recovery') or {}).get('attack_id'):continue
        matches.append(x)
    if not matches:return s.get('supervised_trial')
    # Multiple grants do not offer another retry path after uncertainty.
    require(len(matches)==1,'recovery_leaf_grant_conflict')
    gate(r,matches[0]['authorization'],role)
    return matches[0]

def gate(r,a,role=None):
    """Runs before the ORIGINAL reservation/dispatch, never grants from a frame."""
    if not a.get('recovery_authority06'):return
    from task_service import TaskService
    service=TaskService(r.bridge.store.directory.parent.parent)
    s,t,scope,ctx,now=current(service,r._state()['task_id'],r)
    row=s['recovery_requests06'][a['recovery_authority06']];req=row['request'];old=req['context'];cp=req['checkpoint']
    require(row['status']=='installed','recovery_install_uncertain_inspect_only')
    for k in ('task_id','run_family','binding','run_generation','task_binding','scope','owner','device_session_id','clock','stop_stamp','family_stop_stamps','launch_sha256'):
        require(ctx[k]==old[k],'recovery_binding_changed:'+k)
    require(now['now_ms']<req['expires']['now_ms'],'recovery_authority_expired')
    life=s.get('t1_lifecycle_trial') or {};recovery=s.get('t1_recovery') or {}
    generations=(ctx['party_generation'],ctx['card_generation']);original=(old['party_generation'],old['card_generation'])
    if cp['kind']=='pre_attack':
        op=r.bridge.get_operation(cp['operation_id'])
        require(op and digest(op['action'])==cp['action_sha256'],'recovery_attack_changed')
        require(not recovery or recovery.get('attack_id')==cp['operation_id'],'recovery_different_attack_checkpoint')
        require(not recovery.get('commit'),'recovery_checkpoint_already_committed')
        if recovery.get('close'):
            require(recovery['close'].get('status')=='app_closed_observed' and life.get('rebound_device')==r.session.binding and
                generations==tuple(v+1 for v in original),'recovery_generation_without_original_close_receipt')
            require(ctx['collector_generation']==old['collector_generation']+1+int(bool(recovery.get('launch'))),
                'recovery_collector_without_lifecycle_receipt')
        else:require(generations==original and ctx['device']==old['device'] and ctx['collector_generation']==old['collector_generation'],
            'recovery_preclose_binding_changed')
        if role=='recovery_continue':
            require(recovery.get('failure') and recovery.get('launch') and recovery.get('restore_id')==s.get('pending_operation') and
                s['phase']=='recovering','recovery_continue_without_original_launch')
    else:
        require(generations==original and ctx['device']==old['device'],'reentry_attempt_or_generation_changed')
        require(s.get('phase') in ('reentry_required','entry') and s.get('cursor')==cp['cursor'] and
            digest(s.get('used_actions'))==cp['used_actions_sha256'],'reentry_checkpoint_changed')
        if a.get('support_policy06'):
            from t1_policy06 import resolve
            require(resolve(service,s['task_id'],scope['local_execution']['support_policy'],now)==a['support_policy06'],
                'reentry_support_policy_changed')
    shared=service.family_budget(s['task_id'])
    require(shared['total']==req['family_total'],'recovery_budget_ceiling_changed')
    require(shared['remaining']['timeout_ms']>0,'recovery_family_time_exhausted')

def reserve_guard(r,a,role,costs):
    gate(r,a,role)
    # Shared budget is checked for BOTH original battle and supplemental leaves.
    from task_service import TaskService
    service=TaskService(r.bridge.store.directory.parent.parent);s=r._check()
    if not s.get('recovery_launch06'):return
    left=service.family_budget(s['task_id'])['remaining']
    require(left['max_inputs']>0 and left['timeout_ms']>0,'recovery_family_input_exhausted')
    if role=='refresh_support':require(left['support_refreshes']>0,'recovery_family_refresh_exhausted')
    for k,v in (costs or {}).items():require(left[k] is not None and v<=left[k],'recovery_family_cost_exceeded:'+k)

def lifecycle_install_guard(r,a,s):
    if not a.get('recovery_authority06'):return
    install_guard(r,a,'lifecycle')
    old=s.get('t1_lifecycle_trial')
    if old and old['authorization']!=a:
        require(old['authorization'].get('recovery_authority06') and (s.get('t1_recovery') or {}).get('commit') and
            all(x.get('status')=='returned' for x in old['requests'].values()),'recovery_existing_lifecycle_immutable')
        s.setdefault('lifecycle_history06',[]).append(deepcopy(old));s.pop('t1_lifecycle_trial')

def lifecycle_guard(r,action):
    s=r._check();a=s['t1_lifecycle_trial']['authorization'];gate(r,a)
    if not a.get('recovery_authority06'):return
    from task_service import TaskService
    left=TaskService(r.bridge.store.directory.parent.parent).family_budget(s['task_id'])['remaining']
    require(left[action]>0,'recovery_family_lifecycle_exhausted')

def consume_launch(service,task_id,r,purpose):
    """Same-process 01 checkpoint hook; no model, process or device calls."""
    if not r._state().get('recovery_launch06'):return None
    with r.session.mutex:
        s=r._check()
        cp=checkpoint(r,s,purpose)
        ident='recovery06:'+purpose+':'+digest(cp)
        if ident in s.get('recovery_requests06',{}):return inspect(service,task_id,ident,r)
        req=prepare(service,task_id,r,purpose)
        return request(service,task_id,ident,r,req)

def note_enter(r,s,handoff):
    """Only original verified enter effect can end the supplemental scope."""
    effect=handoff['entry_effect'];action=effect['action'];ident=action['action_id']
    matches=[(key,row) for key,row in s.get('recovery_trials06',{}).items() if ident in row['requests']]
    if not matches:return
    require(len(matches)==1 and action['kind']=='enter_quest' and effect['effect_verified'] is True and
        effect['after_context']==handoff['after_context'],'reentry_original_enter_effect_required')
    key,trial=matches[0];rid=trial['authorization']['recovery_authority06']
    require(trial['requests'][ident]['role']=='enter_quest','reentry_enter_reservation_required')
    receipt=dict(request_id=rid,entry_effect_sha256=digest(effect),after_context=deepcopy(handoff['after_context']),
        source_frame_id=effect['frame_id'],status='expired_after_verified_enter',automatic_transfer=False)
    s['recovery_post_enter06']=receipt;s['recovery_requests06'][rid]['status']='expired_after_enter'

def serialized(fn):
    from functools import wraps
    @wraps(fn)
    def wrapped(r,*a,**kw):
        with r.session.mutex:return fn(r,*a,**kw)
    return wrapped
