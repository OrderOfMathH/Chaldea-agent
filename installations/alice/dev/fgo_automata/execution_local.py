"""Local result/recovery integration; reuses existing monitors and retry cursor.

No model callback, threads, device constructor or second persistent battle state.
The owner feeds normalized evidence and supplies the existing close controller.
"""
from copy import deepcopy
from critical_monitor import PerCardCriticalMonitor, verify_recovery
from battle_monitor import ResultMonitor
from execution_native import require, finite, cards_and_np


def recovery_review(before, after, now_ms, progress_before, progress_after):
    """Stricter wrapper: legacy verify_recovery plus HP/NP/progress/generations."""
    review = verify_recovery(before, after, now_ms)
    if not review['verified']:
        return review
    for key in ('plan_sha256', 'quest_attempt_id', 'hp', 'np', 'party_slots'):
        if before.get(key) is None or after.get(key) != before[key]:
            return dict(verified=False, reason='recovery_mismatch:'+key, replay_allowed=False)
    if (not all(isinstance(before[key], dict) and before[key] for key in ('hp','np','party_slots')) or
            set(before['hp']) != set(before['np']) or
            not set(before['party_slots']).issubset(before['hp']) or any(
            not finite(v) or v < 0 for key in ('hp', 'np') for v in before[key].values())):
        return dict(verified=False, reason='recovery_hp_np_unknown', replay_allowed=False)
    for key in ('party_generation', 'card_generation'):
        if type(before.get(key)) is not int or type(after.get(key)) is not int or after.get(key) != before[key]+1:
            return dict(verified=False, reason='recovery_generation_not_invalidated', replay_allowed=False)
    if (not isinstance(progress_before, dict) or not all(k in progress_before for k in ('cursor','used_actions','retry'))
            or progress_after != progress_before):
        return dict(verified=False, reason='recovery_progress_changed', replay_allowed=False)
    return dict(verified=True, reason='same_turn_recovery_verified', replay_allowed=False,
                require_new_card_binding=True, ordinary_skill_cursor=progress_before['cursor'])


def single_boss_requirements(turn, group_id, observed_boss):
    """Bind runtime enemy slot; leave the user's null plan break_target intact."""
    require(observed_boss.get('count') == 1 and observed_boss.get('binding_id') and
            observed_boss.get('slot') in ('enemy1','enemy2','enemy3') and observed_boss.get('evidence_id'),
            'unique_boss_not_observed')
    group = next(g for g in turn['groups'] if g['group_id'] == group_id)
    return dict(group_id=group_id, required_critical=[c['require_critical'] if c['card_kind']=='normal' else False
                                                   for c in group['attack_sequence']],
                break_required=turn['result_requirements']['require_break'], break_target=observed_boss['slot'],
                break_detection=turn['result_requirements'].get('break_detection','bar_count'))


class LocalAttackObserver:
    """Immediate negative goes to close locally; Break waits for chain + Extra.

    The close controller's separate recognition/window acceptance gates remain.
    This class returns outcome evidence; only the owner may journal/acknowledge
    the original RetryCursor. Unknown and model timeout never choose an SL skill.
    """
    def __init__(self, context, actors, requirements, baseline, policy, close_controller, stopped):
        self.critical = PerCardCriticalMonitor(context, actors, requirements['required_critical'],
                                              max_age_ms=policy['max_age_ms'])
        self.result = ResultMonitor(context, requirements, baseline, policy)
        self.close, self.stopped = close_controller, stopped
        self.closed = False
        self.context = deepcopy(context)
        self.boss_binding = baseline.get('enemy_binding_id')

    def feed_critical(self, observation, now_ms):
        if self.stopped():
            self.critical.stop()
        value = self.critical.feed(observation, now_ms)
        request = value['close_request']
        if request and not self.closed and not self.stopped():
            # Synchronous local entry, no chat or model decision round trip.
            self.closed = True
            value['close_result'] = self.close.request(request)
        return value

    def feed_completion(self, frame, now_ms):
        if self.stopped():
            return self.result.tick(now_ms, stopped=True)
        if self.closed:
            return dict(status='unknown', reason='early_failure_recovery_pending')
        if self.boss_binding and frame.get('enemy_binding_id') != self.boss_binding:
            return dict(status='unknown', reason='enemy_binding_changed')
        value = self.result.feed(frame, now_ms)
        if value.get('reason') == 'required_break_not_observed' and not self.closed:
            require(self.boss_binding and frame.get('enemy_binding_id') == self.boss_binding,
                    'break_close_enemy_binding_unknown')
            request = dict(self.context, schema_version='battle-close-request-1',
                captured_ms=frame['captured_ms'], requested_ms=now_ms, source=frame['source'],
                reason='confirmed_required_no_break', phase='post_player_attack', value=False,
                evidence_id=value['frame_id'], enemy_binding_id=self.boss_binding,
                chain_resolved=True, extra_resolved=True)
            self.closed = True
            value['close_request'] = request
            value['close_result'] = self.close.request(request)
        return value


def acknowledge_local_failure(bridge, operation_id, evidence):
    """Durable early failure receipt without pretending attack/Extra completed.

    Input is produced by LocalAttackObserver, never exposed as a model tool.
    No observer/device is started here; consumes the same pending attack op.
    """
    require(evidence.get('reason') == 'early_critical_failure' and evidence.get('close_request'),
            'confirmed_early_failure_required')
    request = evidence['close_request']; close = evidence.get('close_result', {})
    require(close.get('status') in ('dry_run','process_absent_observed'), 'close_outcome_uncertain')
    with bridge.store.transaction() as db:
        s = bridge.store.state(db); bridge._sync_stop(db,s)
        require(s['phase'] != 'stopped' and s['pending_operation'] == operation_id, 'attack_not_pending')
        op = bridge.store.operation(db,operation_id=operation_id)
        require(op['action']['kind'] == 'attack' and op['status'] in ('dispatched','returned'), 'attack_not_dispatched')
        require(close['status']!='dry_run' or s['mode']=='offline_fake_only','dry_run_is_not_game_closed')
        require(request['session_id'] == s['session_id'] and request['attempt_id'] == operation_id and
                request['wave'] == s['wave'] and request['turn'] == s['turn'], 'early_failure_context_changed')
        position = request.get('position'); sequence = op['action']['semantic']
        require(type(position) is int and 1 <= position <= 3 and
                sequence[position-1]['owner_ref'] == request.get('actor_id') and
                sequence[position-1]['require_critical'] is True and request.get('value') is False,
                'early_failure_card_binding_changed')
        cur = bridge._retry(s,None); cur.acknowledge('attack','failed')
        next_phase='paused' if s['phase']=='paused' else ('reentry_required' if cur.phase=='retreat_required' else 'retry')
        if s.get('plan_consumer')=='01-general-1':
            from plan_semantics import transition
            if transition(s['handoff']['plan'],s['turn_index'])['on_failure']=='pause':next_phase='paused'
        s.update(retry=deepcopy(cur.__dict__), pending_operation=None,
                 phase=next_phase,
                 state_version=s['state_version']+1, reason='local_early_failure_restore_required')
        op.update(status='effect_confirmed', effect=dict(kind='early_failure', attack_finished=False,
                  evidence=deepcopy(evidence)))
        bridge.store.save_operation(db,op); bridge.store.save(db,s)
        bridge.store.event(db,'local_early_failure',operation_id=operation_id,attack_finished=False,
                           request_to_dispatch_ms=close.get('request_to_dispatch_ms'),
                           same_turn_recovered=False)
    return bridge.get_state()
