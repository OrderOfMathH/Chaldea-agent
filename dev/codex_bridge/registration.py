"""Compare separately sourced records. The caller authenticates their origins."""
import json
from pathlib import Path


def operator_s0_time_source(task_root, *, independent_only=False, grant_schema=None):
    """Local operator handoff, outside the request, journal and task workspace."""
    directory=Path.home()/'.chaldea-automata'/'s0-operator'
    handoff=directory/'grants.json'
    if not handoff.is_file():
        return None

    def lookup(batch_id):
        record=json.loads(handoff.read_bytes())
        grant=record['grants'].get(batch_id)
        if grant_schema is not None and (not isinstance(grant,dict) or grant.get('schema')!=grant_schema):
            return None
        if independent_only and (not isinstance(grant,dict) or
                grant.get('schema') not in ('automata-independent-s0-grant-1','automata-independent-s1-grant-1')):
            return None
        if Path(record['task_root']).resolve()!=Path(task_root).resolve():
            raise ValueError('s0_operator_task_root_changed')
        return grant

    receipts={p.stem:p for p in (directory/'api-returns').glob('*.json')}
    return LocalS0TimeSource(lookup,receipts)


class LocalS0TimeSource:
    """Operator-installed authority lookup and retained original API returns.

    Paths and lookup belong to the trusted local registration caller; neither
    is taken from an observation request. Missing evidence stays unavailable.
    """
    def __init__(self, verified_grant, receipt_files):
        self.verified_grant=verified_grant
        self._files={key:Path(path).resolve() for key,path in receipt_files.items()}

    def saved_api_receipt(self, key):
        path=self._files.get(key)
        if path is None or not path.is_file():
            return None
        return json.loads(path.read_bytes())


def same(a,b):
    return json.dumps(a,sort_keys=True,allow_nan=False)==json.dumps(b,sort_keys=True,allow_nan=False)


def require_registration(row, proof):
    if not proof or not same(row,proof.get("api_receipt")) or not same(row,proof.get("committed_body")):
        raise ValueError("missing_committed_time_receipt")
    event=proof.get("event") or {}
    grant=proof.get("user_grant") or {}
    binding=proof.get("frozen_binding") or {}
    if (not binding.get("file_sha256") or grant.get("file_sha256")!=binding["file_sha256"] or
        not all(same(row.get(k),binding.get(k)) for k in ("plan_sha256","scope"))):
        raise ValueError("time_grant_frozen_file_changed")
    if (event.get("event")!="family_control_time_batch_added" or not same(event.get("batch"),row)
        or not event.get("task_id") or event["task_id"]!=grant.get("registration_task")
        or event.get("budget_refunded") is not False or event.get("scope_renewed") is not False):
        raise ValueError("missing_original_time_event")
    for field in ("batch_id","run_family","plan_sha256","scope","additional_ms","authorization_ref",
                  "operator","expected_total_ms","expected_used_ms"):
        if field not in row or not same(row[field],grant.get(field)):
            raise ValueError("time_grant_binding_changed")
    scope=grant.get("observation_scope")
    if (not row["authorization_ref"] or not isinstance(scope,dict) or not scope.get("child_task_id")
        or not same(scope.get("max_frames"),1) or not same(scope.get("max_inputs"),0)
        or not same(scope.get("lifecycle_actions"),0) or type(scope.get("timeout_ms")) is not int or
        not 0<scope["timeout_ms"]<=60000):
        raise ValueError("invalid_readonly_time_grant")
    return scope


def registration_evidence(service, proof, batches):
    """Join independently retained authority/return with the original registry and journals."""
    if len(batches)<=3:
        return None
    from task_runs import family_rows, CONTROL_TIME_BATCHES, CONTROL_TIME_S0_FAMILY
    from contextlib import closing
    import sqlite3
    task=proof["task"]
    family=task["run_family"]
    if family!=CONTROL_TIME_S0_FAMILY:
        raise ValueError("unexpected_S0_time_family")
    source=service.s0_time_source
    if source is None:
        raise ValueError("s0_verified_operator_source_required")
    with service.registry.connect() as db:
        records=db.execute("SELECT id, body FROM family_time_batches WHERE family=? ORDER BY rowid",(family,)).fetchall()
        members=family_rows(db,family)
    ids=[r[0] for r in records]
    bodies=[json.loads(r[1]) for r in records]
    if (ids!=[b["batch_id"] for b in batches] or not same(bodies,batches)
            or ids[:3]!=[spec[0] for spec in CONTROL_TIME_BATCHES]):
        raise ValueError("s0_time_registry_prefix_changed")
    # Journal seq values have only per-task meaning. Never sort different DBs by seq or stamp.
    events={}
    for member in members:
        ident=member["task_id"]
        journal=(service.path(ident)/"bridge.sqlite3").as_uri()+"?mode=ro"
        with closing(sqlite3.connect(journal,uri=True)) as db:
            db.execute("PRAGMA query_only=ON")
            entries=db.execute("SELECT body FROM events WHERE json_extract(body,'$.event')='family_control_time_batch_added'")
            for (raw,) in entries:
                event=json.loads(raw)
                key=event["batch"]["batch_id"]
                if key in events or event.get("task_id")!=ident or event.get("device_dispatch") is not False:
                    raise ValueError("s0_time_journal_duplicate_or_wrong_task")
                events[key]=event
    if set(events)!=set(ids):
        raise ValueError("missing_or_unmatched_original_time_event")
    legacy=[events[key]["batch"] for key in ids[:3]]
    registrations={}
    window_ids=set()
    for row in bodies[3:]:
        key=row["batch_id"]
        grant=source.verified_grant(key)
        if not grant:
            raise ValueError("s0_verified_operator_source_required")
        record=dict(user_grant=grant,api_receipt=source.saved_api_receipt(key),
                    committed_body=row,event=events[key],frozen_binding=task["binding"],
                    settled_window_ids=grant["settled_window_ids"])
        scope=require_registration(row,record)
        if (grant["registration_task"] not in (proof["parent"]["task_id"],task["task_id"])
                or scope["child_task_id"]!=task["task_id"]
                or not all(isinstance(scope.get(k),str) and scope[k].strip()
                           for k in ("request_id","operator","authorization_ref"))
                or scope["request_id"] in window_ids):
            raise ValueError("s0_time_observation_binding_changed")
        window_ids.add(scope["request_id"])
        registrations[key]=record
    return dict(legacy=legacy,registrations=registrations)
