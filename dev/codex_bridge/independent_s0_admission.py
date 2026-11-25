"""Admit one inert managed task per original operator message and verify its frozen grant."""
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import UUID

from alice_owner_install import FILE_SHA, PLAN_ID
from execution_plan import PlanBridge
from legacy import digest
from registration import same
from s0_grant import validate_grant
from s1_grant import require_separate_authorization, validate_s1_grant
from store import encode
from t1_admission import LIMITS
from turn_plan import load_plan


def _grant_key(ref,stage='s0'):
    # One original 00 message, independent of its API or request identifiers.
    if not isinstance(ref,str) or not ref.startswith('00/'):
        raise ValueError(stage+'_original_message_ref_required')
    message=ref[3:]
    try:
        if str(UUID(message))!=message:raise ValueError
    except ValueError:
        raise ValueError(stage+'_original_message_ref_required') from None
    return digest(dict(authorization_ref=ref))


def _initialize(service,task_id,grant,binding,raw,stage):
    event_name=f'independent_{stage}_admitted'
    readonly=stage=='s0'
    task_mode='offline_fake_only' if readonly else 'supervised_trial'
    folder=service.path(task_id)
    marker=dict(task_id=task_id,plan_sha256=binding['plan_sha256'])
    if not folder.exists():
        folder.parent.mkdir(parents=True,exist_ok=True)
        with TemporaryDirectory(dir=folder.parent,prefix=f'{stage}-init-') as temp:
            staged=Path(temp)/'ready'
            bridge=PlanBridge(staged,clock=service.clock)
            plan_file=staged/'frozen-plan.json'
            plan_file.write_bytes(raw)
            bridge.initialize_plan(load_plan(plan_file),binding['scope'],FILE_SHA,
                                   result_review_only=readonly,task_mode=task_mode)
            with bridge.store.transaction() as db:
                state=bridge.store.state(db)
                state.update(task_id=task_id,saved_binding=binding)
                bridge.store.save(db,state)
                bridge.store.event(db,event_name,task_id=task_id,grant=grant)
            (staged/'task-marker.json').write_text(encode(marker),encoding='utf-8')
            staged.rename(folder)
        return
    # The directory can already be published if the registry commit was interrupted.
    # Resume only that exact initialized task. Never reset a STOP or an original journal.
    if ((folder/'STOP').exists() or (folder/'frozen-plan.json').read_bytes()!=raw or
        json.loads((folder/'task-marker.json').read_bytes())!=marker):
        raise ValueError(f'incomplete_or_changed_{stage}_task')
    bridge=service.executor._bridge(task_id)
    with bridge.store.connect() as db:
        state=bridge.store.state(db)
        if stage in ('s1','current_entry'):
            events=[r[0] for r in db.execute("SELECT json_extract(body,'$.event') FROM events ORDER BY seq")]
            if events!=['general_plan_bound',event_name]:
                raise ValueError(stage+'_orphan_has_runtime_history')
        original=[json.loads(row[0]) for row in db.execute(
            "SELECT body FROM events WHERE json_extract(body,'$.event')=?",(event_name,))]
    if (state.get('task_id')!=task_id or not same(state.get('saved_binding'),binding) or
        state.get('result_review_only',False) is not readonly or state.get('mode')!=task_mode or
        len(original)!=1 or not same(original[0].get('grant'),grant)):
        raise ValueError(f'incomplete_or_changed_{stage}_task')


def admit(service,saved,scope,expected,request_id,authorization_ref,device_binding,budget,*,support=False,current_entry=False):
    stage,mode=('s1','s1_support') if support else ('s0','s0_observation')
    if current_entry:stage=mode='current_entry'
    if not isinstance(request_id,str) or not request_id.strip() or len(request_id)>128:
        raise ValueError('request_id_required')
    if not support:
        require_separate_authorization(authorization_ref)
    grant_id=_grant_key(authorization_ref,stage)
    checked=service.executor.preflight(saved,scope,expected)
    if checked.get('status')!='offline_ready' or not same(checked.get('binding'),expected):
        raise ValueError(f'{stage}_saved_binding_changed')
    expected=checked['binding']
    raw=Path(saved).read_bytes()
    if (expected['file_sha256']!=FILE_SHA or hashlib.sha256(raw).hexdigest()!=FILE_SHA or expected['plan_id']!=PLAN_ID or
        not same(scope,dict(first_turn=1,last_turn=1,plan_sha256=expected['plan_sha256']))):
        raise ValueError(f'{stage}_frozen_first_turn_required')
    key=stage+'-'+grant_id
    task_id=grant_id[:32]
    if current_entry:
        from current_entry_identity import identity
        keys={k:expected[k] for k in ('file_sha256','plan_sha256','scope')}
        ident=identity(authorization_ref,keys,device_binding,budget)
        key,task_id=ident['scope_id'],ident['task_id']
    with service.registry.transaction() as db:
        if current_entry:
            from current_entry_grant import resolve
            grant=resolve(service,authorization_ref,expected,device_binding,budget,json.loads(raw),ident)
        elif support:
            grant=validate_s1_grant(service.s0_time_source,authorization_ref,FILE_SHA,device_binding,budget,
                                    LIMITS,json.loads(raw)['support_conditions'])
        else:
            grant=validate_grant(service.s0_time_source,authorization_ref,FILE_SHA,device_binding,budget,LIMITS)
        scope_grant=dict(grant,scope_id=key)
        old=db.execute('SELECT fingerprint,task_id FROM starts WHERE request_id=?',(request_id,)).fetchone()
        if old and old!=(key,task_id):raise ValueError('start_idempotency_conflict')
        prior=db.execute('SELECT id,body FROM tasks WHERE run_key=?',(key,)).fetchone()
        if prior:
            task=json.loads(prior[1])
            if (prior[0]!=task_id or not same(task.get(mode),scope_grant)
                or not same(task.get('binding'),expected)):
                raise ValueError(f'{stage}_registered_grant_conflict')
        else:
            if old or db.execute('SELECT 1 FROM tasks WHERE id=?',(task_id,)).fetchone():
                raise ValueError(f'{stage}_task_identity_conflict')
            _initialize(service,task_id,scope_grant,expected,raw,stage)
            now=service.clock()
            family=digest(dict(mode=mode,file_sha256=FILE_SHA,device_binding=grant['device_binding'],
                               authorization_ref=authorization_ref))
            task=dict(task_id=task_id,request_id=request_id,mode=mode,status=stage+'_waiting_owner',
                binding=expected,frozen_path=str(service.path(task_id)/'frozen-plan.json'),frozen_budget=grant['budget'],
                preflight=checked,device_id=None,execution_session_created=True,execution_enabled=False,
                task_created=True,request_record_created=True,checkpoint=None,model_invocation=None,
                created_at=now,updated_at=now,pause_requested=False,requires_reconciliation=False,device_dispatch=False,
                game_actions=0,run_family=family,run_generation=0,previous_task_id=None,session_reserved_ms=0)
            task[mode]=scope_grant
            db.execute('INSERT INTO tasks VALUES(?,?,?)',(task_id,key,encode(task)))
        db.execute('INSERT OR IGNORE INTO starts VALUES(?,?,?)',(request_id,key,task_id))
    return service.task_status(task_id)
