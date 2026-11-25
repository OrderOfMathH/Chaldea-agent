"""Authorize the first Attack leaf on a reviewed instance-1 entry successor."""
from uuid import UUID

from alice_owner_install import FILE_SHA, PLAN_ID
from legacy import digest
from registration import operator_s0_time_source, same
from s1_grant import original_instance_created, require_separate_authorization

SCHEMA = 'automata-independent-first-inspect-grant-1'
def original_device():
    return dict(instance='1', created_timestamp=original_instance_created())
TRIAL = dict(max_inputs=1, leaf_limits={'inspect_cards': 1},
    costs=dict.fromkeys(('ap','entries','retreats','refills','quartz','command_spells'), 0),
    action_refs=[], initial_scene='battle_attack_marker', stop_at={'kind': 'first_leaf'})


def requested(scope):
    binding = scope['binding']
    local = scope.get('local_execution')
    return (scope['permission'] == 'supervised_t1_local' and binding['plan_id'] == PLAN_ID
        and binding['file_sha256'] == FILE_SHA and isinstance(local, dict)
        and same(local.get('trial'), TRIAL))


def grant(service, reference):
    source = service.s0_time_source or operator_s0_time_source(service.directory, grant_schema=SCHEMA)
    record = source.verified_grant(reference) if source else None
    return record if isinstance(record, dict) and record.get('schema') == SCHEMA else None


def reserved_child(db, reference):
    row = db.execute("SELECT id FROM tasks WHERE json_extract(body,'$.startup.first_inspect_ref')=?",
                     (reference,)).fetchone()
    return row[0] if row else None


def reject_other_use(service, db, reference):
    try:
        ref = '00/'+str(UUID(reference.strip().removeprefix('00/').split('/', 1)[0]))
    except ValueError:
        return
    if reserved_child(db, ref) or grant(service, ref):
        raise ValueError('first_inspect_authorization_requires_original_child')


def authorize(service, task, scope):
    reference = scope['user_authorization_ref']
    require_separate_authorization(reference)
    if not reference.startswith('00/') or reference != '00/'+str(UUID(reference[3:])):
        raise ValueError('first_inspect_original_grant_required')
    record = grant(service, reference)
    if not record:
        raise ValueError('first_inspect_original_grant_required')
    with service.registry.connect() as db:
        if reserved_child(db, reference) not in (None, task['task_id']):
            raise ValueError('first_inspect_authorization_requires_original_child')
    relation = task.get('continuation_parent') or {}
    parent_id = relation.get('task_id')
    if (not parent_id or parent_id == task['task_id'] or task.get('previous_task_id') != parent_id
            or task.get('continuation_kind') != 'verified_effect'):
        raise ValueError('first_inspect_reviewed_enter_child_required')
    expected = dict(schema=SCHEMA, authorization_ref=reference, operator=scope['operator'],
        parent_task_id=parent_id, child_task_id=task['task_id'], run_family=task['run_family'],
        continuation_parent=relation, device_binding=original_device(), binding=task['binding'], scope_sha256=digest(scope))
    if not same(record, expected):
        raise ValueError('first_inspect_operator_scope_or_parent_changed')
    local, device = scope['local_execution'], scope['device_config']
    if (not isinstance(device, dict) or not same(device.get('instance'), 1)
            or device.get('binding_query') != 'bundled_v1' or device.get('capture_encoding') != 'mumu_native_rgba_v1'
            or local.get('stop_at') != 'T1_success_then_observe_T2_no_input'
            or scope['collector'] is not None or scope['runtime_event'] is not None
            or not isinstance(local.get('entry'), dict) or local['entry'].get('allow_apples') is not False
            or not isinstance(local.get('lifecycle'), dict)
            or any(not same(local['lifecycle'].get(k), 0) for k in ('close','launch'))):
        raise ValueError('first_inspect_original_device_and_scope_required')
    from execution_entry_reconcile import completed_enter_proof
    request, parent, state, receipt = service._verified_entry_receipt(parent_id, relation['reconciliation_request_id'])
    _, child, entry = service._entry_snapshot(task['task_id'])
    if (task['binding'] != parent['binding'] or task['mode'] != parent['mode']
            or task['run_family'] != parent['run_family'] or task['run_generation'] != parent.get('run_generation',0)+1
            or task.get('current_entry') != parent.get('current_entry')
            or (task['mode'] == 'current_entry' and (task.get('current_entry') or {}).get('target_task_id') != parent_id)
            or reference in (request.get('authorization_ref'), (parent.get('current_entry') or {}).get('authorization_ref'))
            or child.get('continuation_parent') != relation or child.get('continuation_checkpoint') != receipt
            or relation.get('receipt_sha256') != digest(receipt) or request['action_id'] != relation['action_id']):
        raise ValueError('first_inspect_reviewed_enter_child_changed')
    review = state.get('entry_selection_reviews', {}).get(request['request_id'], {})
    if (review.get('sha256') != receipt['evidence'].get('review_sha256')
            or digest({k:v for k,v in review.items() if k != 'sha256'}) != review.get('sha256')):
        raise ValueError('first_inspect_original_entry_review_changed')
    proof = completed_enter_proof(child, entry) or {}
    action, report = proof.get('action', {}), proof.get('report', {})
    frame_device = proof.get('frame', {}).get('binding', {})
    identity = frame_device.get('instance_identity') or []
    reserved = (state.get('supervised_trial') or {}).get('requests', {}).get(relation['action_id'], {})
    if (state.get('mode') == 'offline_fake_only' or proof.get('evidence_kind') != 'supervised_current_pixels'
            or proof.get('source_task_id') != parent_id or reserved.get('role') != 'enter_quest'
            or action.get('kind') != 'enter_quest' or action.get('action_id') != relation['action_id']
            or action.get('dispatch_state') != 'awaiting_effect' or report.get('scene') != 'battle_attack_marker'
            or not same(report.get('battle_context'), {'wave': 1, 'turn': 1})
            or str(frame_device.get('instance')) != '1' or len(identity) != 3
            or str(identity[0]) != '1' or not same(identity[2], original_instance_created())):
        raise ValueError('first_inspect_original_instance_enter_effect_required')
