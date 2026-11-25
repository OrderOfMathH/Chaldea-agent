"""Per-run policy selection, not matching evidence or an input authorization."""
from copy import deepcopy
import json,hashlib
from legacy import digest
from store import Store
from support_policy import freeze_support,validate_snapshot
from execution_timing import valid_clock

VERSION='t1-policy-trial06-20261104-1'
CLOCK=('host_id','boot_id','domain_id','unit')

def plan(service,task_id):
    with service.registry.connect() as db:t=service._row(db,task_id)
    raw=(service.path(task_id)/'frozen-plan.json').read_bytes();p=json.loads(raw)
    if hashlib.sha256(raw).hexdigest()!=t['binding']['file_sha256'] or digest(p)!=t['binding']['plan_sha256']:
        raise ValueError('support_policy_frozen_plan_changed')
    return t,p

def select(service,task_id,request_id,mode,user_source,overrides,issued,expires):
    if mode not in ('strict','explicit_temporary'):raise ValueError('support_policy_mode_required')
    if not isinstance(request_id,str) or not request_id.strip():raise ValueError('support_policy_request_id_required')
    if (not isinstance(user_source,dict) or set(user_source)!={'kind','text','reference','run_generation'} or
            user_source['kind']!='current_user_choice' or not all(isinstance(user_source[k],str) and user_source[k].strip() for k in ('text','reference'))):
        raise ValueError('support_policy_current_user_source_required')
    if (not valid_clock(issued) or not valid_clock(expires) or any(issued[k]!=expires[k] for k in CLOCK) or
            not 0<expires['now_ms']-issued['now_ms']<=600000):raise ValueError('support_policy_bounded_clock_required')
    with Store(service.directory/'session-host').owner():
        from task_runs import require_released_owner_lineage
        host=service.directory/'session-host/state.json'
        if host.exists():require_released_owner_lineage(service,task_id,json.loads(host.read_bytes()))
        t,p=plan(service,task_id);base=freeze_support(p);effective=deepcopy(p)
        if user_source['run_generation']!=t.get('run_generation',0):raise ValueError('support_policy_wrong_run')
        allowed=sorted(set(base['conditions'])-{'servant_id'})
        if not isinstance(overrides,dict) or set(overrides)-set(allowed):raise ValueError('support_policy_override_field_forbidden')
        if mode=='strict' and overrides:raise ValueError('strict_policy_cannot_override')
        if mode=='explicit_temporary' and not overrides:raise ValueError('temporary_policy_explicit_overrides_required')
        # Only explicitly selected relaxations; no identity/party/skill/SL changes.
        if any(v!={'mode':'any','value':None} for v in overrides.values()):raise ValueError('support_policy_only_explicit_any_supported')
        effective['support_conditions'].update(deepcopy(overrides));snap=freeze_support(effective);validate_snapshot(snap)
        if snap['blockers']:raise ValueError('support_policy_configuration_unknown')
        diff={k:dict(before=base['conditions'][k],after=v) for k,v in overrides.items() if base['conditions'][k]!=v}
        row=dict(schema='automata-run-support-policy06-1',version=VERSION,request_id=request_id,mode=mode,
            task_id=task_id,run_family=t.get('run_family'),run_generation=t.get('run_generation',0),binding=t['binding'],
            user_source=deepcopy(user_source),allowed_override_fields=allowed,overrides=deepcopy(overrides),diff=diff,
            issued=deepcopy(issued),expires=deepcopy(expires),snapshot=snap,base_policy_sha256=base['sha256'],
            input_granted=False,visual_verified=False)
        row['sha256']=digest(row)
        b=service._bridge(task_id)
        with b.store.owner(),b.store.transaction() as db:
            s=b.store.state(db);b._check_plan(s);old=s.get('support_policy06')
            if old:
                if old!=row:raise ValueError('support_policy_immutable_id_or_choice_conflict')
                return deepcopy(old)
            s['support_policy06']=row;b.store.save(db,s);b.store.event(db,'run_support_policy_selected',policy=row)
        return row

def status(service,task_id,now=None):
    t,p=plan(service,task_id);b=service._bridge(task_id)
    with b.store.connect() as db:s=b.store.state(db)
    row=s.get('support_policy06');reason=None
    if not row:reason='support_policy_choice_required_before_borrow'
    elif (row.get('sha256')!=digest({k:v for k,v in row.items() if k!='sha256'}) or row['binding']!=t['binding'] or
            row['task_id']!=task_id or row['run_generation']!=t.get('run_generation',0) or row['run_family']!=t.get('run_family')):reason='support_policy_binding_changed'
    elif now is None:reason='support_policy_current_clock_not_checked'
    elif not valid_clock(now) or any(now[k]!=row['issued'][k] for k in CLOCK):reason='support_policy_clock_changed'
    elif not row['issued']['now_ms']<=now['now_ms']<row['expires']['now_ms']:reason='support_policy_expired'
    return dict(schema='automata-run-support-status06-1',mode=row.get('mode') if row else None,
        request_id=row.get('request_id') if row else None,source=row.get('user_source') if row else None,
        diff=row.get('diff') if row else None,expires=row.get('expires') if row else None,
        invalidation_reason=reason,borrow_blocked=reason is not None,observation_blocked=False,
        visual_verified=False,input_granted=False)

def resolve(service,task_id,reference,now):
    view=status(service,task_id,now)
    if view['borrow_blocked']:raise ValueError(view['invalidation_reason'])
    if reference!={'schema':'automata-run-support-reference06-1','request_id':view['request_id']}:
        raise ValueError('support_policy_scope_reference_mismatch')
    with service._bridge(task_id).store.connect() as db:row=service._bridge(task_id).store.state(db)['support_policy06']
    return deepcopy(row)

def effective(runtime):
    """01 candidate consumer: original matcher uses this exact frozen snapshot."""
    from task_service import TaskService
    s=runtime._check();task_id=s['task_id'];service=TaskService(runtime.bridge.store.directory.parent.parent)
    selected=s.get('support_policy06')
    if not selected:raise ValueError('support_policy_choice_required_before_borrow')
    row=resolve(service,task_id,dict(schema='automata-run-support-reference06-1',request_id=selected['request_id']),runtime.session.clock())
    if s.get('temporary_support_policy'):raise ValueError('old_temporary_support_cannot_be_reused')
    return row['snapshot']
