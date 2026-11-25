"""Explicit inert trial/offline-T1 admission over the original 01 service."""
from copy import deepcopy
import hashlib
import json
from pathlib import Path
from legacy import digest
from store import encode

LIMITS={'max_inputs','close','launch','entries','retreats','support_refreshes','ap','refills','quartz','command_spells','timeout_ms'}


def check_budget(budget):
    if not isinstance(budget,dict) or set(budget)!=LIMITS:raise ValueError('explicit_t1_budget_required')
    if any(type(v) is not int or v<0 for v in budget.values()):raise ValueError('bounded_integer_budget_required')
    # Total engineering envelope; each C/D leaf grant retains its own smaller
    # limits. Admission is inert and never grants actions by these numbers.
    if not 0<budget['timeout_ms']<=1200000 or not 0<budget['max_inputs']<=200:raise ValueError('trial_budget_out_of_range')
    if any(budget[k]>100 for k in ('close','launch','entries','retreats','support_refreshes')):raise ValueError('trial_budget_out_of_range')
    if any(budget[k]!=0 for k in ('refills','quartz','command_spells')):raise ValueError('resource_replenishment_not_supported')


def admit(service,saved,scope,expected,request_id,budget,mode='trial',run_generation=0,previous_task_id=None,*,fresh_after_abandoned_skill=None):
    if mode not in ('trial','offline_t1'):raise ValueError('explicit_trial_or_offline_t1_required')
    check_budget(budget)
    if not isinstance(request_id,str) or not 1<=len(request_id)<=128:raise ValueError('request_id_required')
    check=service.executor.preflight(saved,scope,expected)
    if check.get('binding')!=expected:raise ValueError('saved_binding_changed')
    if check['status']!='offline_ready':return dict(check,task_created=False)
    raw=Path(saved).read_bytes()
    if hashlib.sha256(raw).hexdigest()!=expected['file_sha256']:raise ValueError('saved_binding_changed')
    if type(run_generation) is not int or run_generation<0:raise ValueError('explicit_run_generation_required')
    if bool(run_generation)!=bool(previous_task_id):raise ValueError('previous_run_required_for_new_generation')
    if fresh_after_abandoned_skill is not None and (not previous_task_id or mode!='trial'):
        raise ValueError('fresh_skill_restart_requires_prior_trial')
    family=digest(dict(mode=mode,binding={k:v for k,v in expected.items() if k!='saved_path'},budget=budget))
    key=family if run_generation==0 else digest(dict(family=family,run_generation=run_generation,previous=previous_task_id))
    with service.registry.transaction() as db:
        old=db.execute('SELECT fingerprint,task_id FROM starts WHERE request_id=?',(request_id,)).fetchone()
        if old and old[0]!=key:raise ValueError('start_idempotency_conflict')
        for (body,) in db.execute('SELECT body FROM tasks'):
            prior_task=json.loads(body)
            if (prior_task.get('mode')==mode and prior_task.get('frozen_budget') is not None and
                {k:v for k,v in prior_task['binding'].items() if k!='saved_path'}=={k:v for k,v in expected.items() if k!='saved_path'} and
                prior_task['frozen_budget']!=budget):raise ValueError('same_scope_budget_change_cannot_bypass_previous_run')
        same=db.execute('SELECT id FROM tasks WHERE run_key=? LIMIT 1',(key,)).fetchone()
        task_id=old[1] if old else same[0] if same else None
        if task_id and service._row(db,task_id).get('fresh_after_abandoned_skill')!=fresh_after_abandoned_skill:
            raise ValueError('fresh_skill_restart_request_conflict')
        if not task_id:
            from task_runs import family_rows,usage,assert_settled
            prior=family_rows(db,family)
            if run_generation:
                previous=service._row(db,previous_task_id)
                if previous.get('run_family')!=family or previous.get('run_generation',0)+1!=run_generation:
                    raise ValueError('new_run_must_keep_frozen_family_and_budget')
                if prior and max(r.get('run_generation',0) for r in prior)!=run_generation-1:
                    raise ValueError('new_run_must_follow_latest_generation')
                if fresh_after_abandoned_skill is None:assert_settled(service,previous)
                else:
                    from task_runs import verify_abandoned_skill
                    verify_abandoned_skill(service,previous,fresh_after_abandoned_skill)
                remaining=usage(service,prior,budget)['remaining']
                if not remaining['timeout_ms']:raise ValueError('family_time_budget_exhausted')
            # Only 01 initializes its state/cursor. No DeviceSession is allocated.
            created=(service.executor.start_trial(saved,scope,expected) if mode=='trial' else
                     service.executor.start_task(saved,scope,expected,mode='offline'))
            if not created.get('task_created'):return created
            task_id=created['task_id'];folder=service.path(task_id)
            (folder/'frozen-plan.json').write_bytes(raw)
            (folder/'task-marker.json').write_text(encode(dict(task_id=task_id,plan_sha256=expected['plan_sha256'])),encoding='utf-8')
            t=dict(task_id=task_id,request_id=request_id,mode=mode,status='trial_waiting_owner' if mode=='trial' else 'ready_offline',
                binding=deepcopy(expected),frozen_path=str(folder/'frozen-plan.json'),frozen_budget=deepcopy(budget),
                preflight=service.preflight(saved,scope,expected),device_id=None,execution_session_created=True,
                task_created=True,request_record_created=True,checkpoint=None,model_invocation=None,
                created_at=service.clock(),updated_at=service.clock(),pause_requested=False,
                requires_reconciliation=False,device_dispatch=False,game_actions=0,
                run_family=family,run_generation=run_generation,previous_task_id=previous_task_id,session_reserved_ms=0)
            if fresh_after_abandoned_skill is not None:t['fresh_after_abandoned_skill']=deepcopy(fresh_after_abandoned_skill)
            db.execute('INSERT INTO tasks VALUES(?,?,?)',(task_id,key,encode(t)))
        db.execute('INSERT OR IGNORE INTO starts VALUES(?,?,?)',(request_id,key,task_id))
    return service.task_status(task_id)
