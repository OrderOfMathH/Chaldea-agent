"""Bounded same-owner grant transfer from the original committed enter handoff.

No capture, entity creation, entry replay, lifecycle grant or second executor.
"""
from copy import deepcopy
from repeat_entry01 import is_entry
import json
from legacy import digest
from execution_timing import valid_clock

VERSION='t1-policy-trial06-20261104-1'
CLOCK=('host_id','boot_id','domain_id','unit')
BATTLE_LEAVES=('master_menu','master_menu_close','skill','skill_confirm','special_option','target','swap_skill','swap_out','swap_in','swap_confirm',
    'attack_open','card_1','card_2','card_3','inspect_cards','back_from_cards')

def stamp(bridge):
    return bridge.store.stop_file.stat().st_mtime_ns if bridge.store.stop_file.exists() else None

def record(service,task_id,runtime,scope,grants):
    """Called only after existing validate_scope in prepare_local_grants."""
    b=runtime.bridge
    if b.store.directory.resolve()!=service.path(task_id).resolve():raise ValueError('entry_transfer_store_mismatch')
    original=runtime._check()
    a=grants['trial'];row=dict(schema='automata-entry-trial-envelope06-1',owner_scope=deepcopy(scope),
        authorization=deepcopy(a),task_id=task_id,stop_stamp=stamp(b),
        before_generations={k:original[k] for k in ('party_generation','card_generation')})
    row['sha256']=digest(row)
    with runtime.session.mutex,b.store.transaction() as db:
        s=runtime._check();prior=s.get('entry_trial_envelope06')
        if prior and prior!=row:raise ValueError('entry_transfer_envelope_immutable')
        if not prior:s['entry_trial_envelope06']=row;b.store.save(db,s);b.store.event(db,'entry_trial_envelope_saved',envelope=row)
    return row

def material(service,task_id,runtime):
    b=runtime.bridge;s=runtime._check();now=runtime.session.clock()
    if b.store.directory.resolve()!=service.path(task_id).resolve():raise ValueError('entry_transfer_store_mismatch')
    e=s.get('entry_trial_envelope06') or {};h=s.get('battle_entry_handoff') or {};old=s.get('completed_trial') or {}
    if (e.get('sha256')!=digest({k:v for k,v in e.items() if k!='sha256'}) or not e.get('authorization') or
            old.get('authorization')!=e['authorization'] or old.get('sha256')!=digest(e['authorization'])):
        raise ValueError('entry_transfer_original_envelope_required')
    a=e['authorization'];scope=e['owner_scope'];effect=h.get('entry_effect') or {};action=effect.get('action') or {}
    if a.get('stop_at') not in ({'kind':'scope_success'},{'kind':'first_leaf'}):
        raise ValueError('entry_transfer_original_stop_point_forbids_continuation')
    with service.registry.connect() as db:t=service._row(db,task_id)
    from t1_policy06 import plan
    plan(service,task_id)
    if (scope['binding']!=t['binding'] or scope['budget']!=t['frozen_budget'] or scope['run_generation']!=t.get('run_generation',0) or
            a['scope']!=runtime.scope or scope['root']!=str(service.directory) or scope['task_id']!=task_id):
        raise ValueError('entry_transfer_frozen_run_scope_changed')
    if (stamp(b)!=e['stop_stamp'] or stamp(b) is not None or s['phase'] in ('stopped','paused','uncertain','succeeded') or
            s.get('pending_operation') or s.get('owned_runtime',{}).get('pending')):raise ValueError('entry_transfer_STOP_or_unresolved')
    if any(r.get('status') in ('intent','dispatched','uncertain') for r in s.get('owned_runtime',{}).get('requests',{}).values()):
        raise ValueError('entry_transfer_unresolved_owner_request')
    if (not valid_clock(now) or a['clock']!={k:now[k] for k in CLOCK} or
            not scope['issued']['now_ms']<=now['now_ms']<min(a['expires_ms'],scope['expires']['now_ms']) or
            any(scope['expires'][k]!=now[k] for k in CLOCK)):raise ValueError('entry_transfer_expired_or_clock_changed')
    if (a['owner']!=runtime.session.lease.owner or a['device']!=runtime.session.binding or
            h.get('owner')!=a['owner'] or h.get('device')!=a['device'] or h.get('scope')!=runtime.scope or
            h.get('device_session_id')!=runtime.session.session_id or
            h.get('collector_generation')!=runtime.generation or runtime.generation!=runtime.session.lifecycle_generation):
        raise ValueError('entry_transfer_owner_or_lease_changed')
    if (h.get('status')!='prepared' or h.get('before_task')!=a['task_binding'] or
            h.get('after_context')!={k:s[k] for k in ('session_id','plan_sha256','quest_attempt_id','party_generation','card_generation','wave','turn','turn_id')} or
            any(a['task_binding'][k]!=s[k] for k in ('session_id','plan_sha256')) or
            a['task_binding']['quest_attempt_id']==s['quest_attempt_id'] or runtime.task_binding!={k:s[k] for k in a['task_binding']} or
            any(s[k]!=e['before_generations'][k]+1 for k in ('party_generation','card_generation')) or
            s.get('cursor')!=0 or s.get('used_actions')!=[]):raise ValueError('entry_transfer_attempt_or_generation_changed')
    from execution_entry_reconcile import completed_enter_proof
    reviewed=completed_enter_proof(s)
    if a['stop_at']=={'kind':'first_leaf'} and not reviewed:
        raise ValueError('entry_transfer_original_stop_point_forbids_continuation')
    if reviewed:
        cp=s['continuation_checkpoint'];parent=reviewed['source_task_id']
        _,_,parent_state,receipt=service._verified_entry_receipt(parent,cp['request_id'])
        if (receipt!=cp or reviewed['action']!=action or old.get('used')!=0 or old.get('requests') or old.get('leaves') or
                any(old.get('costs_used',{}).values()) or any(a['costs'].values()) or set(a['leaf_limits'])-set(BATTLE_LEAVES)):
            raise ValueError('entry_transfer_reviewed_parent_or_current_grant_changed')
        prior=parent_state.get('supervised_trial') or {}
        if prior.get('requests',{}).get(action.get('action_id'),{}).get('role')!=action.get('kind'):
            raise ValueError('entry_transfer_original_parent_enter_reservation_required')
    if (not is_entry(action) or action.get('dispatch_state')!='awaiting_effect' or
            effect.get('effect_verified') is not True or effect.get('after_context')!=h['after_context'] or
            effect.get('frame_id')!=h.get('source_frame_id') or
            (not reviewed and old.get('requests',{}).get(action.get('action_id'),{}).get('role')!=action.get('kind'))):
        raise ValueError('entry_transfer_verified_enter_required')
    with b.store.connect() as db:
        events=[json.loads(x[0]) for x in db.execute('SELECT body FROM events')]
        if sum(x.get('event')=='battle_entry_handoff' and x.get('handoff')==h for x in events)!=1:
            raise ValueError('entry_transfer_original_handoff_journal_required')
        if not any(x.get('event')=='supervised_trial_installed' and x.get('trial',{}).get('authorization')==a for x in events):
            raise ValueError('entry_transfer_original_trial_journal_required')
        requests=old.get('requests',{});leaves_used={};costs_used={k:0 for k in a['costs']}
        for key,value in requests.items():
            matches=[x for x in events if x.get('event')=='trial_leaf_reserved' and x.get('request_id')==key]
            if len(matches)!=1 or matches[0]['receipt']['role']!=value['role']:
                raise ValueError('entry_transfer_reservation_journal_changed')
            role=value['role'];leaves_used[role]=leaves_used.get(role,0)+1
            for name,cost in matches[0]['costs'].items():costs_used[name]+=cost
        if (type(old.get('used')) is not int or old['used']!=len(requests) or old['used']>a['max_inputs'] or
                leaves_used!=old.get('leaves') or costs_used!=old.get('costs_used') or
                any(v>a['leaf_limits'].get(k,0) for k,v in leaves_used.items())):
            raise ValueError('entry_transfer_original_accounting_changed')
        if any(json.loads(x[0]).get('status') in ('intent','dispatched','returned','uncertain') for x in db.execute('SELECT body FROM operations')):
            raise ValueError('entry_transfer_unresolved_operation')
    shared=service.family_budget(task_id);remaining=shared['remaining']
    if not remaining['timeout_ms']:raise ValueError('entry_transfer_family_time_exhausted')
    n=min(a['max_inputs']-old['used'],remaining['max_inputs'])
    leaves={k:min(v-old.get('leaves',{}).get(k,0),n) for k,v in a['leaf_limits'].items() if k in BATTLE_LEAVES and v>old.get('leaves',{}).get(k,0)}
    if n<=0 or not leaves:raise ValueError('entry_transfer_input_budget_exhausted')
    # Only battle leaves: no new entry/resource/lifecycle entitlement transferred.
    grant=dict(deepcopy(a),task_binding=deepcopy(runtime.task_binding),max_inputs=n,leaf_limits=leaves,
        costs={k:0 for k in a['costs']},initial_scene='battle_attack_marker')
    grant.pop('normal_entry_authorization',None)
    grant.pop('apple_refill',None)
    for key in ('ap','entries','retreats','refills','quartz','command_spells'):
        if old['costs_used'].get(key,0)>a['costs'][key]:raise ValueError('entry_transfer_original_cost_overrun')
    return s,dict(envelope_sha256=e['sha256'],handoff_sha256=digest(h),completed_trial_sha256=digest(old),
        run_family=t['run_family'],binding=t['binding'],budget=shared,authorization=grant,
        after_context=h['after_context'],stop_stamp=e['stop_stamp'])

def transfer(service,task_id,request_id,runtime):
    if not isinstance(request_id,str) or not request_id:raise ValueError('entry_transfer_request_id_required')
    with runtime.session.mutex:
        s,m=material(service,task_id,runtime);b=runtime.bridge;prior=s.get('entry_trial_transfer06')
        if prior:
            if prior['request_id']!=request_id or prior['material']!=m:raise ValueError('entry_transfer_id_or_snapshot_conflict')
            return inspect(service,task_id,request_id,runtime)
        if s.get('supervised_trial'):raise ValueError('entry_transfer_old_trial_cannot_reuse')
        row=dict(schema='automata-entry-trial-transfer06-1',version=VERSION,request_id=request_id,material=m,
            status='uncertain',automatic_retry=False,device_dispatch=False,lifecycle_transferred=False)
        with b.store.transaction() as db:
            state=b.store.state(db)
            if state.get('entry_trial_transfer06'):raise ValueError('entry_transfer_concurrent_request')
            state['entry_trial_transfer06']=row;b.store.save(db,state);b.store.event(db,'entry_trial_transfer_intent',receipt=row)
        # Persist uncertainty BEFORE the original 01 installer. No resend on error.
        try:runtime.authorize_trial(deepcopy(m['authorization']))
        except Exception as exc:return dict(row,error=type(exc).__name__+':'+str(exc))
        return inspect(service,task_id,request_id,runtime)

def inspect(service,task_id,request_id,runtime):
    with runtime.session.mutex:
        s,m=material(service,task_id,runtime);row=s.get('entry_trial_transfer06')
        if not row or row['request_id']!=request_id or row['material']!=m:raise ValueError('entry_transfer_reconcile_snapshot_changed')
        installed=s.get('supervised_trial')
        if not installed:return dict(row,reconciliation_required=True)
        if installed['authorization']!=m['authorization'] or installed['sha256']!=digest(m['authorization']):
            raise ValueError('entry_transfer_installed_grant_changed')
        if row['status']=='uncertain':
            with runtime.bridge.store.transaction() as db:
                state=runtime.bridge.store.state(db);row=dict(row,status='installed');state['entry_trial_transfer06']=row
                runtime.bridge.store.save(db,state);runtime.bridge.store.event(db,'entry_trial_transfer_reconciled',receipt=row)
        return deepcopy(row)
