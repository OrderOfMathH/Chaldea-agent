"""Resume the same initial settlement episode at an initial zero-input boundary.

The old owner, STOP and costs remain in its Store. No entry ticket, observed
page or successful effect is synthesized. The new owner must see the page.
"""
from copy import deepcopy
import hashlib,json,uuid
from execution_native import require
from execution_pages import digest
from execution_plan import PlanBridge
from execution_battle_continue import PROGRESS,_readonly_captures
from execution_timing import CLOCK
from store import Store,encode

KIND='unstarted_settlement'


def review(service,task_id):
    bridge=service._bridge(task_id)
    with bridge.store.connect() as db:
        s=bridge.store.state(db);bridge._check_plan(s)
        require(bridge.store.stop_file.exists() and s['phase']=='stopped','unstarted_settlement_stopped_parent_required')
        require(s['cursor']==0 and not s['used_actions'] and
            not s.get('pending_operation') and not s.get('t1_lifecycle_trial') and
            not s.get('game_actions') and not s.get('native_v2_dispatches') and not s.get('t1_recovery') and
            not s.get('observation') and not s.get('native_v2_observation') and not s.get('battle_entry_handoff'),
            'unstarted_settlement_has_progress_or_ticket')
        require(db.execute('SELECT count(*) FROM operations').fetchone()[0]==0,'unstarted_settlement_has_operation_or_frame')
        events=[json.loads(r[0]) for r in db.execute('SELECT body FROM events ORDER BY seq')]
    owned=s.get('owned_runtime') or {}
    require(owned.get('owner') and not owned.get('pending') and not owned.get('reconciliation_required') and
        not any(e['event'] in ('trial_leaf_reserved','t1_lifecycle_intent','native_step_intent','native_step_dispatched') for e in events),
        'unstarted_settlement_not_zero_dispatch')
    trial_state=s.get('supervised_trial') or {}
    require(not trial_state.get('used') and not trial_state.get('requests') and not trial_state.get('leaves') and
        not any(trial_state.get('costs_used',{}).values()),'unstarted_settlement_not_zero_dispatch')
    _readonly_captures(bridge.store,s,events)
    frame_count=len(owned.get('requests',{}))
    log=[json.loads(r) for r in (bridge.store.directory/'owner01/events.jsonl').read_bytes().splitlines()]
    connected=next(e for e in log if e['event']=='connected')
    require(connected['owner']==owned['owner'] and all(all(e['clock'][k]==owned['owner'][k] for k in CLOCK) for e in log),
        'unstarted_settlement_owner_or_clock_changed')
    with service.registry.connect() as db:row=service._row(db,task_id)
    launch=json.loads((bridge.store.directory/'owner-scope.json').read_bytes())
    trial=launch['local_execution']['trial'];startup=row.get('startup') or {}
    require(startup.get('owner_released') is True and not startup.get('device_connected') and
        startup.get('owner')==owned['owner'] and trial['initial_scene']=='battle_result' and
        trial['leaf_limits']=={'settlement_next':1} and trial['max_inputs']==1 and
        not any(trial['costs'].values()),'unstarted_settlement_initial_owner_scope_required')
    from settlement_navigation01 import completed_parent
    source=completed_parent(service,task_id,s)
    result=dict(kind=KIND,task_id=task_id,progress={k:deepcopy(s.get(k)) for k in PROGRESS},
        previous_settlement=source,device=deepcopy(connected['binding']),clock=deepcopy(log[-1]['clock']),
        stop_mtime_ns=bridge.store.stop_file.stat().st_mtime_ns,reason=startup.get('reason'),
        input_dispatched=False,captures=frame_count,entry_created=bool(s.get('entry_session_path')),costs_refunded=False)
    if s.get('entry_session_path'):
        from pathlib import Path
        entry=json.loads((Path(s['entry_session_path'])/'state.json').read_bytes())
        require(entry.get('phase')=='settlement' and entry.get('pending') is None and
            entry.get('initial_entry') is True and entry.get('owned_runtime_required') is True and
            entry.get('previous_settlement')==source and entry.get('context')==dict(run_id=s['session_id'],
                quest_attempt_id=s['quest_attempt_id'],identity_generation=s['party_generation']) and
            all(entry.get(k,0)==0 for k in ('entry_count','reentry_count','retreat_count','game_dispatch_count','semantic_dispatch_count')),
            'unstarted_settlement_entry_changed')
        result['entry_state']=entry
    return result


def inherited_source(service,task_id,state):
    proof=state['unstarted_settlement'];parent_id=proof['task_id']
    require(review(service,parent_id)==proof and state.get('continuation_parent')==
        dict(task_id=parent_id,kind=KIND,receipt_sha256=digest(proof)) and
        {k:state.get(k) for k in PROGRESS}==proof['progress'],'unstarted_settlement_parent_changed')
    return deepcopy(proof['previous_settlement'])


def attach(runtime,state):
    from execution_entry_reconcile import DEVICE_KEYS
    proof=state['unstarted_settlement'];session=runtime.session
    require(all(session.binding[k]==proof['device'][k] for k in DEVICE_KEYS),'unstarted_settlement_device_changed')
    now=session.clock()
    require(all(now[k]==proof['clock'][k] for k in CLOCK),'unstarted_settlement_clock_changed')
    require({k:state.get(k) for k in PROGRESS}==proof['progress'],'unstarted_settlement_progress_changed')
    if proof.get('entry_created'):
        from pathlib import Path
        from quest_reentry import ReentrySession
        folder=Path(state['entry_session_path']);entry=json.loads((folder/'state.json').read_bytes())
        require(entry==proof['entry_state'],'unstarted_settlement_entry_changed')
        runtime.entry_session=ReentrySession(folder,entry)
    else:
        require(not state.get('entry_session_path'),'unstarted_settlement_entry_changed')
        runtime.entry_session=None


def create(service,parent_id,request_id,authorization_ref):
    require(all(isinstance(x,str) and x.strip() for x in (request_id,authorization_ref)),
        'unstarted_settlement_explicit_request_required')
    with Store(service.directory/'session-host').owner():
        service._require_released_entry_owner(parent_id)
        parent_bridge=service._bridge(parent_id)
        with parent_bridge.store.owner():
            proof=review(service,parent_id)
            with service.registry.transaction() as db:
                parent=service._row(db,parent_id)
                db.execute('CREATE TABLE IF NOT EXISTS entry_continuations(id TEXT PRIMARY KEY,parent TEXT UNIQUE NOT NULL,body TEXT NOT NULL)')
                old=db.execute('SELECT body FROM entry_continuations WHERE id=? OR parent=?',(request_id,parent_id)).fetchone()
                if old:
                    intent=json.loads(old[0])
                    require(intent.get('kind')==KIND and intent['parent_task_id']==parent_id and
                        intent['checkpoint']==proof and intent['authorization_ref']==authorization_ref,'continuation_request_conflict')
                    return dict(intent,retry_allowed=False)
                target_id=uuid.uuid4().hex
                intent=dict(kind=KIND,request_id=request_id,parent_task_id=parent_id,target_task_id=target_id,
                    authorization_ref=authorization_ref,checkpoint=proof,status='uncertain',task_created=False,device_dispatch=False)
                db.execute('INSERT INTO entry_continuations VALUES(?,?,?)',(request_id,parent_id,encode(intent)))
            with parent_bridge.store.connect() as db:state=parent_bridge.store.state(db)
            child=deepcopy(state)
            for key in ('owned_runtime','supervised_trial','player_entry_declaration','support_policy06','run_support_binding01','local_execution_receipt'):
                child.pop(key,None)
            for key in ('collector_binding','collector_watermark','frame_id','captured_at'):
                child[key]=None
            provenance=dict(task_id=parent_id,kind=KIND,receipt_sha256=digest(proof))
            child.update(task_id=target_id,continuation_parent=provenance,unstarted_settlement=proof,
                phase='entry' if proof.get('entry_created') else 'awaiting_observation',reason='unstarted_settlement_requires_current_page',pause_requested=False,
                state_version=state['state_version']+1)
            target=PlanBridge(service.path(target_id),clock=service.clock)
            if proof.get('entry_created'):
                folder=target.store.directory/('entry-'+state['quest_attempt_id']);folder.mkdir(exist_ok=True)
                (folder/'state.json').write_text(json.dumps(proof['entry_state'],ensure_ascii=False),encoding='utf8')
                child['entry_session_path']=str(folder)
            with target.store.transaction() as db:
                target.store.save(db,child)
                target.store.event(db,'unstarted_settlement_continued',receipt=proof,parent_STOP_preserved=True)
            raw=(service.path(parent_id)/'frozen-plan.json').read_bytes()
            require(hashlib.sha256(raw).hexdigest()==parent['binding']['file_sha256'],'continuation_frozen_plan_changed')
            (service.path(target_id)/'frozen-plan.json').write_bytes(raw)
            (service.path(target_id)/'task-marker.json').write_text(encode(dict(task_id=target_id,plan_sha256=parent['binding']['plan_sha256'])),encoding='utf8')
            metadata=dict(parent,task_id=target_id,request_id=request_id,run_generation=parent['run_generation']+1,
                previous_task_id=parent_id,continuation_parent=provenance,continuation_kind=KIND,status='trial_waiting_owner',
                pause_requested=False,requires_reconciliation=False,checkpoint=None,model_invocation=None,session_reserved_ms=0,
                frozen_path=str(service.path(target_id)/'frozen-plan.json'),created_at=service.clock(),updated_at=service.clock())
            for key in ('startup','owner_launch_claimed','execution_budget','launch_diagnostic','error','host_error','entry_poststate_scopes'):
                metadata.pop(key,None)
            with service.registry.transaction() as db:
                db.execute('INSERT INTO tasks VALUES(?,?,?)',(target_id,digest(provenance),encode(metadata)))
                intent.update(status='continuation_created',task_created=True,requires_current_owner_revalidation=True)
                db.execute('UPDATE entry_continuations SET body=? WHERE id=?',(encode(intent),request_id))
            return dict(intent,retry_allowed=False)
