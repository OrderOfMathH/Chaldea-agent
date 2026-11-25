"""Versioned registration of an already committed historical swap.

No pixel overrides, effect replay, device, scope renewal or second initializer.
The original 01 audit rechecks its own files under the existing host/task locks.
"""
from copy import deepcopy
import hashlib
import json
from pathlib import Path
from legacy import digest
from store import Store,encode

VERSION='committed-entry06-20261104-1'
SCHEMA='automata-committed-entry-effect-request06-1'
CONTRACT='owned_live_formation_checkpoint_v1'
PROGRESS=('cursor','used_actions','retry','party_generation','card_generation','wave','turn',
          'turn_id','game_actions','native_v2_dispatches')

def sha(data):return hashlib.sha256(data).hexdigest()

def material(service,parent,t,s,entry,*,s0_history=False):
    from execution_entry_live import audit_saved_formation
    proof=audit_saved_formation(service.path(parent),s0_history=s0_history)['proof']
    if (proof.get('contract')!=CONTRACT or proof['action'].get('kind')!='team_swap_slots' or
            entry.get('pending') is not None or entry.get('phase')!='team_preparation'):
        raise ValueError('committed_swap_checkpoint_only')
    if s.get('pending_operation') or (s.get('owned_runtime') or {}).get('pending'):
        raise ValueError('committed_effect_unresolved_operation')
    if any(v.get('status') in ('intent','dispatched','uncertain') for v in
           ((s.get('owned_runtime') or {}).get('requests') or {}).values()):
        raise ValueError('committed_effect_unresolved_owner_request')
    with service._bridge(parent).store.connect() as db:
        if any(json.loads(row[0]).get('status') in ('intent','dispatched','returned','uncertain')
               for row in db.execute('SELECT body FROM operations')):
            raise ValueError('committed_effect_unresolved_operation')
    if (proof['verified_checkpoint']['entry_state']!=entry or
            t['binding']['plan_sha256']!=s['plan_sha256'] or not t.get('run_family')):
        raise ValueError('committed_effect_task_binding_changed')
    frozen=(service.path(parent)/'frozen-plan.json').read_bytes()
    if sha(frozen)!=t['binding']['file_sha256']:
        raise ValueError('committed_effect_frozen_file_changed')
    return proof

def validate(service,request,t,s,entry,*,current_support_request_id=None,s0_history=False):
    proof=material(service,request['parent_task_id'],t,s,entry,s0_history=s0_history)
    budget=service.family_budget(request['parent_task_id'])
    if current_support_request_id is not None:
        from support_review_window06 import historical_budget
        original=historical_budget(service,current_support_request_id,request)
        if original is not None:budget=original
    expected=dict(schema=SCHEMA,version=VERSION,registration_kind=CONTRACT,
        entry_sha256=proof['entry_sha256'],effect_receipt_sha256=proof['effect_receipt_sha256'],
        historical_audit_sha256=digest(proof),action_id=proof['action']['action_id'],
        pending_sha256=digest(proof['action']),original_pending=proof['action'],
        task_binding={k:s[k] for k in ('session_id','plan_sha256','quest_attempt_id')},
        cursor=s['cursor'],used_actions=s['used_actions'],retry=s['retry'],
        progress_sha256=digest({k:s.get(k) for k in PROGRESS}),
        family_budget_sha256=digest(budget),
        run_family=t['run_family'],binding=t['binding'],stop_mtime_ns=proof['stop_mtime_ns'],
        historical_checkpoint_only=True,current_scene=None,execution_authorized=False)
    if any(request.get(k)!=v for k,v in expected.items()):
        raise ValueError('committed_effect_request_snapshot_changed')
    return proof

def request(service,parent_task_id,request_id,expected_entry_sha256,expected_effect_receipt_sha256,operator,authorization_ref):
    if not all(isinstance(x,str) and x.strip() for x in (request_id,operator,authorization_ref)):
        raise ValueError('explicit_committed_effect_reference_required')
    for value in (expected_entry_sha256,expected_effect_receipt_sha256):
        if not isinstance(value,str) or len(value)!=64 or any(c not in '0123456789abcdef' for c in value):
            raise ValueError('committed_effect_sha256_required')
    with Store(service.directory/'session-host').owner():
        service._require_released_entry_owner(parent_task_id)
        bridge=service._bridge(parent_task_id)
        with bridge.store.owner():
            t,s,entry=service._entry_snapshot(parent_task_id)
            proof=material(service,parent_task_id,t,s,entry)
            if (proof['entry_sha256']!=expected_entry_sha256 or
                    proof['effect_receipt_sha256']!=expected_effect_receipt_sha256):
                raise ValueError('committed_effect_CAS_changed')
            value=dict(schema=SCHEMA,version=VERSION,registration_kind=CONTRACT,
                parent_task_id=parent_task_id,request_id=request_id,
                action_id=proof['action']['action_id'],pending_sha256=digest(proof['action']),
                original_pending=deepcopy(proof['action']),
                task_binding={k:s[k] for k in ('session_id','plan_sha256','quest_attempt_id')},
                entry_sha256=expected_entry_sha256,effect_receipt_sha256=expected_effect_receipt_sha256,
                historical_audit_sha256=digest(proof),progress_sha256=digest({k:s.get(k) for k in PROGRESS}),
                family_budget_sha256=digest(service.family_budget(parent_task_id)),
                cursor=s['cursor'],used_actions=deepcopy(s['used_actions']),retry=deepcopy(s['retry']),
                run_family=t['run_family'],binding=deepcopy(t['binding']),operator=operator,authorization_ref=authorization_ref,
                stop_mtime_ns=proof['stop_mtime_ns'],status='awaiting_original_01_registration',
                historical_checkpoint_only=True,current_scene=None,execution_authorized=False,
                STOP_preserved=True,device_dispatch=False)
            with service.registry.transaction() as db:
                service._require_released_entry_owner(parent_task_id)
                if (not bridge.store.stop_file.exists() or bridge.store.stop_file.stat().st_mtime_ns!=proof['stop_mtime_ns'] or
                        sha((Path(s['entry_session_path'])/'state.json').read_bytes())!=expected_entry_sha256):
                    raise ValueError('committed_effect_changed_before_persist')
                db.execute('CREATE TABLE IF NOT EXISTS entry_reconciliation_requests(id TEXT PRIMARY KEY,body TEXT NOT NULL)')
                old=db.execute('SELECT body FROM entry_reconciliation_requests WHERE id=?',(request_id,)).fetchone()
                if old:
                    old=json.loads(old[0])
                    if old!=value:raise ValueError('committed_effect_request_conflict')
                    return old
                db.execute('INSERT INTO entry_reconciliation_requests VALUES(?,?)',(request_id,encode(value)))
            service._event(t,'committed_entry_effect_reconciliation_requested',request=value)
            return value
