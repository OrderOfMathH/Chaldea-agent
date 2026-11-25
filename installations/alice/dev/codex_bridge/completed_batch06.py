"""Explicit new-budget boundary after a completed, released prior batch.

The original admission/resource APIs own the new budget. This record only
explains the cross-family owner handoff; it does not grant input or copy costs.
"""
from copy import deepcopy
import json
from pathlib import Path
from store import Store
from execution_native import require


def old_facts(service,previous_id,completed_id):
    from task_runs import assert_settled
    with service.registry.connect() as db:
        previous=service._row(db,previous_id);completed=service._row(db,completed_id)
        family=[json.loads(r[0]) for r in db.execute('SELECT body FROM tasks')
            if json.loads(r[0]).get('run_family')==previous['run_family']]
    require(previous['run_family']==completed['run_family'] and
        previous['run_generation']==max(r['run_generation'] for r in family),'previous_batch_latest_task_required')
    assert_settled(service,previous)
    bridge=service._bridge(previous_id)
    with bridge.store.connect() as db:state=bridge.store.state(db)
    require(not (state.get('owned_runtime') or {}).get('pending'),'previous_batch_owned_operation_pending')
    if state.get('entry_session_path'):
        folder=Path(state['entry_session_path']).resolve()
        require(folder.is_relative_to(service.path(previous_id).resolve()),'owner_lineage_entry_path_changed')
        entry=json.loads((folder/'state.json').read_bytes())
        pending=entry.get('pending')
        if pending:
            # A formally reviewed immutable parent still keeps its old ticket.
            proofs=[r for r in state.get('entry_effect_reconciliations',{}).values()
                if r.get('original_pending')==pending and r.get('outcome') in
                    ('repeat_support_verified','settlement_page_changed_verified')]
            require(len(proofs)==1,'previous_batch_entry_effect_pending')
            _,_,_,receipt=service._verified_entry_receipt(previous_id,proofs[0]['request_id'])
            checkpoint=receipt['verified_checkpoint']['entry_state']
            require(checkpoint.get('phase')==('support' if proofs[0]['outcome']=='repeat_support_verified' else 'settlement') and
                checkpoint.get('pending') is None,'previous_batch_current_navigation_review_required')
    done=service._bridge(completed_id)
    with done.store.connect() as db:s=done.store.state(db)
    frame=s.get('native_v2_observation') or {};result=frame.get('attack_result') or {}
    op=done.get_operation(frame['operation_id']) if frame.get('operation_id') else None
    commit=(op or {}).get('native_v2_commit') or {};receipt=commit.get('receipt') or {}
    require(op and op['status']=='effect_confirmed' and op['action']['kind']=='attack' and
        receipt.get('phase')=='succeeded' and receipt.get('outcome')=='passed' and
        result.get('operation_id')==op['operation_id'] and result.get('settlement_observed') is True,
        'previous_batch_committed_settlement_required')
    return dict(previous_task_id=previous_id,completed_task_id=completed_id,old_family=previous['run_family'],
        operation_id=op['operation_id'],frame_id=frame['frame_id'])


def validate_source(service,row):
    origin=row['completed_batch_origin']
    require(row.get('run_generation')==0 and not row.get('previous_task_id') and
        row['task_id']==origin['new_task_id'] and row['run_family']==origin['new_family'] and
        row['run_family']!=origin['source']['old_family'],'completed_batch_new_family_required')
    current=old_facts(service,origin['source']['previous_task_id'],origin['source']['completed_task_id'])
    require(current==origin['source'],'completed_batch_source_changed')
    return deepcopy(origin)


def validate(service,row,host):
    origin=validate_source(service,row)
    require(host.get('phase')=='stopped' and host.get('owner_released') is True and
        not host.get('device_connected') and not host.get('lease_held') and not host.get('owner_attached'),
        'completed_batch_old_owner_not_released')
    require(host.get('task_id')==origin['source']['previous_task_id'],'completed_batch_host_task_changed')
    return origin


def register(service,new_task_id,previous_task_id,completed_task_id,operator,authorization_ref):
    require(all(isinstance(x,str) and x.strip() for x in (operator,authorization_ref)),
        'explicit_new_batch_authorization_required')
    with Store(service.directory/'session-host').owner():
        host=json.loads((service.directory/'session-host/state.json').read_bytes())
        source=old_facts(service,previous_task_id,completed_task_id)
        bridge=service._bridge(new_task_id)
        with bridge.store.connect() as db:
            state=bridge.store.state(db)
            require(state['cursor']==0 and not state['used_actions'] and not state.get('owned_runtime') and
                not state.get('pending_operation') and not state.get('entry_session_path') and
                db.execute('SELECT count(*) FROM operations').fetchone()[0]==0 and
                db.execute('SELECT count(*) FROM frames').fetchone()[0]==0,
                'new_batch_unstarted_task_required')
        with service.registry.transaction() as db:
            row=service._row(db,new_task_id)
            require(not row.get('startup') and not row.get('owner_launch_claimed'),'new_batch_already_started')
            value=dict(new_task_id=new_task_id,new_family=row['run_family'],source=source,
                operator=operator,authorization_ref=authorization_ref,new_frozen_budget=deepcopy(row['frozen_budget']),
                old_costs_preserved=True,input_granted=False,old_scene_is_not_new_visual_evidence=True)
            old=row.get('completed_batch_origin')
            require(old is None or old==value,'completed_batch_origin_conflict')
            row['completed_batch_origin']=value
            validate(service,row,host)
            service._save(db,row)
        return deepcopy(value)
