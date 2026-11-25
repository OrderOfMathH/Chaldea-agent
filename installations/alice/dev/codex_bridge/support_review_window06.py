"""Append-only, conservatively charged read-only Support review windows.

The historical request stays immutable. Only this persisted reservation may
explain its budget delta; neither a caller flag nor a changed total is accepted.
"""
from copy import deepcopy
import json
from pathlib import Path
from legacy import digest
from store import Store, encode

SCHEMA='automata-current-support-window06-1'
TABLE='support_review_windows'


def _row(service,request_id):
    with service.registry.connect() as db:
        if not db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name=?",(TABLE,)).fetchone():return None
        r=db.execute('SELECT body FROM '+TABLE+' WHERE id=?',(request_id,)).fetchone()
    return json.loads(r[0]) if r else None


def accounting(service,parent):
    """Identify original contributing journals, not just a fungible sum."""
    from task_runs import family_rows
    with service.registry.connect() as db:
        t=service._row(db,parent);rows=family_rows(db,t['run_family'])
    result={}
    for row in rows:
        with service._bridge(row['task_id']).store.connect() as db:
            charges=[json.loads(v[0]) for v in db.execute('SELECT body FROM events ORDER BY seq')
                     if json.loads(v[0]).get('event') in ('trial_leaf_reserved','t1_lifecycle_intent')]
        if row.get('session_reserved_ms',0) or charges or row['task_id']==parent:
            result[row['task_id']]=dict(run_family=row['run_family'],binding=row['binding'],
                frozen_budget=row['frozen_budget'],run_generation=row.get('run_generation',0),
                session_reserved_ms=row.get('session_reserved_ms',0),charges=charges,
                entry_poststate_scopes=row.get('entry_poststate_scopes',{}),
                current_support_windows=row.get('current_support_windows',{}))
    return result


def historical_budget(service,current_request_id,historical_request):
    record=_row(service,current_request_id)
    if record is None:return None
    basis=record['basis'];scope=basis['scope'];parent=scope['task_id']
    req=service.entry_reconciliation_request(parent,current_request_id)
    if (record.get('basis_sha256')!=digest(basis) or basis['request_sha256']!=digest(req) or
            req.get('historical_request_id')!=historical_request['request_id'] or
            basis['historical_request_sha256']!=digest(historical_request) or
            scope['request_id']!=current_request_id or
            digest(basis['budget_before'])!=historical_request['family_budget_sha256']):
        raise ValueError('support_review_window_reference_changed')
    expected=deepcopy(basis['budget_before']);duration=basis['reserved_ms']
    expected['used']['timeout_ms']+=duration
    expected['remaining']['timeout_ms']=max(0,expected['total']['timeout_ms']-expected['used']['timeout_ms'])
    ledger=deepcopy(basis['ledger_before'])
    ledger[parent]['session_reserved_ms']+=duration
    ledger[parent]['current_support_windows'][scope['window_id']]=basis['reservation']
    if expected!=basis['budget_after'] or ledger!=basis['ledger_after']:
        raise ValueError('support_review_window_budget_or_journal_changed')
    from continuation_successor06 import committed_exists
    if service.family_budget(parent)!=expected or accounting(service,parent)!=ledger or committed_exists(service,parent):
        from continuation_successor06 import audit_delta
        audit_delta(service,parent,current_request_id,expected,ledger)
    if record['status'] not in ('reserved','claimed','closed'):
        raise ValueError('support_review_window_status_invalid')
    return deepcopy(basis['budget_before'])


def validate_scope(service,parent,request,scope,now):
    from execution_timing import valid_clock,CLOCK
    from current_support06 import CONTRACT
    keys={'schema','window_id','root','task_id','request_id','binding','operator','authorization_ref',
          'issued','expires','max_frames','device_config'}
    if not isinstance(scope,dict) or set(scope)!=keys or scope['schema']!=SCHEMA:
        raise ValueError('support_review_window_scope_shape')
    if (not isinstance(scope['window_id'],str) or not scope['window_id'].isalnum() or len(scope['window_id'])>64 or
            scope['task_id']!=parent or Path(scope['root']).resolve()!=service.directory or
            request.get('registration_kind')!=CONTRACT or scope['request_id']!=request['request_id'] or
            scope['binding']!=request['binding'] or scope['operator']!=request['operator'] or
            scope['authorization_ref']!=request['authorization_ref'] or type(scope['max_frames']) is not int or scope['max_frames']!=1):
        raise ValueError('support_review_window_binding_changed')
    clocks=[scope['issued'],scope['expires'],now]
    if not all(valid_clock(c) and all(c[k]==now[k] for k in CLOCK) for c in clocks):
        raise ValueError('support_review_window_clock_changed')
    duration=scope['expires']['now_ms']-scope['issued']['now_ms']
    if not 0<duration<=60000 or not scope['issued']['now_ms']<=now['now_ms']<scope['expires']['now_ms']:
        raise ValueError('support_review_window_expired')
    c=scope['device_config']
    if (not isinstance(c,dict) or set(c)!={'install','instance','command_timeout_seconds','binding_query','capture_encoding'} or
            not isinstance(c['install'],str) or not c['install'].strip() or type(c['instance']) is not int or c['instance']<0 or
            c['command_timeout_seconds']!=5 or c['binding_query'] not in ('bundled_v1','bundled_host_vm_v1') or
            c['capture_encoding'] not in ('adb_raw_rgba_v1','adb_raw_gzip_v1','mumu_native_rgba_v1')):
        raise ValueError('support_review_window_device_config_invalid')
    return duration


def reserve(service,parent,request_id,scope,expected_budget_sha256):
    from current_support06 import validate
    from clock_contract import read_clock
    with Store(service.directory/'session-host').owner():
        service._require_released_entry_owner(parent)
        b=service._bridge(parent)
        with b.store.owner():
            req=service.entry_reconciliation_request(parent,request_id)
            old=_row(service,request_id)
            if old:
                if old['basis']['scope']!=scope or digest(old['basis']['budget_before'])!=expected_budget_sha256:
                    raise ValueError('support_review_window_id_conflict')
                validate(service,req)
                return old   # lost reply never reserves/connects again, even after expiry
            duration=validate_scope(service,parent,req,scope,read_clock())
            validate(service,req)
            before=service.family_budget(parent);ledger=accounting(service,parent)
            if digest(before)!=expected_budget_sha256:raise ValueError('support_review_window_budget_CAS_changed')
            if duration>before['remaining']['timeout_ms']:raise ValueError('family_session_time_budget_exhausted')
            marker=dict(request_id=request_id,scope_sha256=digest(scope),reserved_ms=duration,
                        read_only=True,max_inputs=0,max_frames=1,automatic_retry=False)
            after=deepcopy(before);after['used']['timeout_ms']+=duration
            after['remaining']['timeout_ms']-=duration
            later=deepcopy(ledger);later[parent]['session_reserved_ms']+=duration
            if scope['window_id'] in later[parent]['current_support_windows']:
                raise ValueError('support_review_window_id_conflict')
            later[parent]['current_support_windows'][scope['window_id']]=marker
            basis=dict(scope=deepcopy(scope),request_sha256=digest(req),
                historical_request_sha256=req['historical_request_sha256'],reserved_ms=duration,
                budget_before=before,budget_after=after,ledger_before=ledger,ledger_after=later,reservation=marker)
            result=dict(schema='automata-support-review-window-receipt06-1',basis=basis,
                        basis_sha256=digest(basis),status='reserved',claim=None,settlement=None)
            with service.registry.transaction() as db:
                service._require_released_entry_owner(parent)
                task=service._row(db,parent)
                if service.family_budget(parent)!=before or accounting(service,parent)!=ledger:
                    raise ValueError('support_review_window_budget_CAS_changed')
                db.execute('CREATE TABLE IF NOT EXISTS '+TABLE+'(id TEXT PRIMARY KEY,body TEXT NOT NULL)')
                task.setdefault('current_support_windows',{})[scope['window_id']]=marker
                task['session_reserved_ms']=task.get('session_reserved_ms',0)+duration
                service._save(db,task)
                db.execute('INSERT INTO '+TABLE+' VALUES(?,?)',(request_id,encode(result)))
            return result


def inspect(service,parent,request_id):
    record=_row(service,request_id)
    if record is None or record['basis']['scope']['task_id']!=parent:
        raise ValueError('support_review_window_missing')
    req=service.entry_reconciliation_request(parent,request_id)
    from current_support06 import validate
    validate(service,req)
    return record


def claim_locked(service,parent,request_id,claim_id):
    """01 caller holds the original host lock through disconnect/settlement."""
    from clock_contract import read_clock
    record=inspect(service,parent,request_id);scope=record['basis']['scope']
    if record['status']!='reserved':raise ValueError('support_review_window_already_claimed_no_reconnect')
    req=service.entry_reconciliation_request(parent,request_id)
    now=read_clock();validate_scope(service,parent,req,scope,now)
    record.update(status='claimed',claim=dict(claim_id=claim_id,started=now))
    with service.registry.transaction() as db:
        previous=db.execute('SELECT body FROM '+TABLE+' WHERE id=?',(request_id,)).fetchone()
        if json.loads(previous[0])['status']!='reserved':raise ValueError('support_review_window_claim_conflict')
        db.execute('UPDATE '+TABLE+' SET body=? WHERE id=?',(encode(record),request_id))
    return record


def settle_locked(service,parent,request_id,claim_id,outcome,now):
    """Retain the entire reservation on success, failure or lost device reply."""
    from execution_timing import valid_clock,CLOCK
    if outcome not in ('review_committed','stopped','failed'):raise ValueError('support_review_window_outcome_invalid')
    with service.registry.transaction() as db:
        r=db.execute('SELECT body FROM '+TABLE+' WHERE id=?',(request_id,)).fetchone()
        if not r:raise ValueError('support_review_window_missing')
        record=json.loads(r[0]);claim=record.get('claim') or {}
        if record['basis']['scope']['task_id']!=parent or claim.get('claim_id')!=claim_id:
            raise ValueError('support_review_window_claim_changed')
        if record['status']=='closed':return record
        if (record['status']!='claimed' or not valid_clock(now) or
                any(now[k]!=claim['started'][k] for k in CLOCK) or now['now_ms']<claim['started']['now_ms']):
            raise ValueError('support_review_window_settlement_clock_changed')
        record.update(status='closed',settlement=dict(outcome=outcome,ended=now,
            elapsed_ms=now['now_ms']-claim['started']['now_ms'],charged_ms=record['basis']['reserved_ms'],
            refunded_ms=0,automatic_retry=False))
        db.execute('UPDATE '+TABLE+' SET body=? WHERE id=?',(encode(record),request_id))
    return record
