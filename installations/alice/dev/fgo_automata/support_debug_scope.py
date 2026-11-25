"""Explicit temporary support relaxation, bound to one original task.

Never changes the saved plan, action/card/SL rules, visual truth or input grant.
The sole permitted debug policy is servant 205400 with all other fields any.
"""
from copy import deepcopy

from execution_native import require
from execution_timing import valid_clock
from support_policy import digest, freeze_support, validate_snapshot

SCHEMA = 'automata-temporary-support-policy-1'
MAX_TTL_MS = 600000
_CLOCK = ('host_id', 'boot_id', 'domain_id', 'unit')


def _active(state):
    require(state.get('phase') not in ('stopped', 'succeeded', 'uncertain', 'completed', 'failed'),
            'temporary_support_task_not_active')


def snapshot(plan):
    base = freeze_support(plan)
    require(not base['extra_conditions'], 'temporary_support_unknown_policy_extension')
    effective = deepcopy(plan)
    effective['support_conditions'] = {key: dict(mode='any', value=None)
        for key in base['conditions']}
    effective['support_conditions']['servant_id'] = dict(mode='eq', value=205400)
    result = freeze_support(effective)
    validate_snapshot(result)
    require(not result['blockers'], 'temporary_support_policy_conflicts_with_party')
    return result


def _row_snapshot(runtime, state, now):
    """Check a persisted declaration; never replace/renew it or fall back on TTL."""
    row = state['temporary_support_policy']
    require(isinstance(row, dict) and isinstance(row.get('declaration'), dict),
            'temporary_support_policy_changed')
    value = row['declaration']; base = freeze_support(state['handoff']['plan'])
    require(row.get('record_sha256') == digest({k:v for k,v in row.items() if k != 'record_sha256'}) and
        row.get('declaration_sha256') == digest(value) and row.get('snapshot') == snapshot(state['handoff']['plan']) and
        row.get('original_policy_sha256') == base['sha256'] and value.get('base_policy_sha256') == base['sha256'],
        'temporary_support_policy_changed')
    require(value.get('schema') == SCHEMA and type(value.get('servant_id')) is int and value['servant_id'] == 205400,
            'temporary_support_only_swimsuit_tiamat')
    anchor = value.get('task_binding') or {}
    # The immutable declaration anchors the initial attempt. Legitimate reentry
    # changes the current attempt through the original owner, not the task or TTL.
    require(anchor == row.get('installed_task_binding') and value.get('scope') == runtime.scope and
        all(anchor.get(k) == runtime.task_binding.get(k) for k in ('session_id', 'plan_sha256')),
        'temporary_support_scope_changed')
    require(valid_clock(now) and value.get('clock') == {k:now[k] for k in _CLOCK} and
        type(row.get('installed_ms')) in (int,float) and type(value.get('expires_ms')) is int and
        row['installed_ms'] <= now['now_ms'] < value['expires_ms'] <= row['installed_ms'] + MAX_TTL_MS,
        'temporary_support_expired_or_clock_changed')
    return deepcopy(row['snapshot'])


def install(runtime, declaration):
    with runtime.session.mutex, runtime.bridge.store.transaction() as db:
        state = runtime._check(); now = runtime.session.clock(); value = deepcopy(declaration)
        _active(state)
        require(isinstance(value, dict) and set(value) == {'schema', 'task_binding', 'scope',
            'base_policy_sha256', 'servant_id', 'operator', 'authorization_ref', 'clock', 'expires_ms'},
            'temporary_support_declaration_shape')
        require(value['schema'] == SCHEMA and value['servant_id'] == 205400 and
            type(value['servant_id']) is int, 'temporary_support_only_swimsuit_tiamat')
        require(value['task_binding'] == runtime.task_binding and value['scope'] == runtime.scope,
            'temporary_support_task_binding_changed')
        require(all(isinstance(value[k], str) and value[k].strip()
            for k in ('operator', 'authorization_ref')), 'temporary_support_explicit_authorization_required')
        require(valid_clock(now) and value['clock'] == {k: now[k] for k in _CLOCK} and
            type(value['expires_ms']) is int and now['now_ms'] < value['expires_ms'] <= now['now_ms']+MAX_TTL_MS,
            'temporary_support_bounded_clock_required')
        plan = state['handoff']['plan']; base = freeze_support(plan)
        require(value['base_policy_sha256'] == base['sha256'], 'temporary_support_base_policy_changed')
        prior = state.get('temporary_support_policy')
        if prior:
            require(prior['declaration'] == value, 'temporary_support_immutable_no_reset')
            _row_snapshot(runtime, state, now)
            return deepcopy(prior)
        from execution_player_restore import allow_policy_install
        restored=allow_policy_install(runtime,state)
        require(restored or (state['cursor'] == 0 and not state['used_actions'] and not state['pending_operation'] and
            not state.get('native_v2_dispatches') and not state.get('game_actions') and
            not (state.get('supervised_trial') or {}).get('used') and
            not state.get('entry_session_path') and not getattr(runtime, 'entry_session', None) and
            not (state.get('owned_runtime') or {}).get('pending') and
            state['phase'] in ('awaiting_observation', 'regular', 'paused')),
            'temporary_support_must_precede_entry_and_input')
        row = dict(declaration=value, declaration_sha256=digest(value), snapshot=snapshot(plan),
            original_policy_sha256=base['sha256'], temporary=True, saved_plan_changed=False,
            input_granted=False, visual_acceptance_changed=False, installed_ms=now['now_ms'],
            installed_task_binding=deepcopy(runtime.task_binding))
        row['record_sha256'] = digest(row)
        state['temporary_support_policy'] = row
        runtime.bridge.store.save(db, state)
        runtime.bridge.store.event(db, 'temporary_support_policy_installed', policy=row)
        return deepcopy(row)


def effective(runtime):
    with runtime.session.mutex:
        state = runtime._check(); _active(state)
        if state.get('support_policy06') is not None:
            from t1_policy06 import effective as run_policy
            return run_policy(runtime)
        if state.get('temporary_support_policy') is None:
            return freeze_support(state['handoff']['plan'])
        return _row_snapshot(runtime, state, runtime.session.clock())
