"""S1 owner claim: reserve exactly one select_support attempt inside the registry transaction."""
import hashlib
from support_s0_host01 import check_task, in_window


def _int(v):
    return type(v) is int  # exact int; rejects bool


def _inst(v):
    return (_int(v) and v == 1) or v == '1'


def _refuse(ok, why):
    if not ok:
        raise ValueError('s1 owner claim refused: ' + why)


def claim(service, task_id, scope, clock):
    with service.registry.transaction() as db:
        task = service._row(db, task_id)
        if task is None or task.get('s1_attempt') is not None:
            return None
        grant, budget, now = task.get('s1_support') or {}, scope.get('budget') or {}, clock()
        check_task(service, task)
        in_window(scope, now)
        dev, bind = scope.get('device_config') or {}, grant.get('device_binding') or {}
        t0, t1 = (scope.get('issued') or {}).get('now_ms'), (scope.get('expires') or {}).get('now_ms')
        sid, auth, tmo = scope.get('s1_scope_id'), scope.get('user_authorization_ref'), budget.get('timeout_ms')
        n = now.get('now_ms') if isinstance(now, dict) else None
        _refuse(scope.get('permission') == 'select_support_once' and scope.get('max_frames') == 2, 'scope')
        _refuse(_inst(dev.get('instance')) and dev.get('capture_encoding') == 'mumu_native_rgba_v1', 'device')
        _refuse(_inst(bind.get('instance')) and _int(bind.get('created_timestamp'))
                and bind['created_timestamp'] > 0, 'device binding')
        _refuse(isinstance(sid, str) and sid != '' and grant.get('scope_id') == sid and bool(auth)
                and grant.get('authorization_ref') == auth, 'grant binding')
        _refuse(task.get('mode') == 's1_support' and task.get('status') == 's1_waiting_owner'
                and not task.get('owner_launch_claimed') and not task.get('session_reserved_ms')
                and not task.get('stop_requested'), 'task state')
        _refuse(grant.get('action') == 'select_support' and grant.get('stop_at') == 'team'
                and grant.get('max_frame_age_ms') == 1500, 'grant scope')
        _refuse(bool(budget) and task.get('frozen_budget') == budget == grant.get('budget'), 'budget binding')
        _refuse(_int(tmo) and 0 < tmo <= 30000 and _int(budget.get('max_inputs')) and budget['max_inputs'] == 1
                and all(_int(v) and v == 0 for k, v in budget.items() if k not in ('timeout_ms', 'max_inputs')),
                'budget')
        _refuse(_int(t0) and _int(t1) and _int(n) and 0 < t1 - t0 <= tmo and t0 <= n < t1, 'window/expiry')
        _refuse(db.execute('SELECT 1 FROM device_tasks LIMIT 1').fetchone() is None, 'active device task')
        op = hashlib.sha256((str(task_id) + '|' + sid + '|select_support').encode('utf-8')).hexdigest()
        task['owner_launch_claimed'], task['session_reserved_ms'] = True, tmo
        task['s1_attempt'] = {'status': 'reserved', 'scope_id': sid, 'request_id': task['request_id'],
                              'authorization_ref': auth, 'automatic_retry': False, 'reserved_at': now,
                              'operation_id': op, 'input_reserved': False}
        service._save(db, task)
        return task
