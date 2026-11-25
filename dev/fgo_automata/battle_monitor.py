"""Temporal result evidence over one dispatched attack; no device operations.

Normalized observations are NOT raw YOLO boxes. A validated fusion adapter or
manual annotation must establish identity, completion and explicit negatives.
All timestamps use the same monotonic millisecond clock within one session.
"""
from copy import deepcopy
import math

from card_rules import evaluate_result


def number(value):
    return type(value) in (int, float) and math.isfinite(value)


def confirmed(fact, threshold, kind=bool):
    if not isinstance(fact, dict):
        return None
    value, confidence = fact.get('value'), fact.get('confidence')
    if type(value) is not kind or not number(confidence) or not threshold <= confidence <= 1:
        return None
    if kind is int and value < 0:
        return None
    if not isinstance(fact.get('evidence_id'), str) or not fact['evidence_id']:
        return None
    return value


def requirements_from_turn(turn, group_id):
    """Reuse saved attack order and independent result requirements, no defaults."""
    group = next(g for g in turn['groups'] if g['group_id'] == group_id)
    sequence = group['attack_sequence']
    if len(sequence) != 3:
        raise ValueError('完整三位置攻击顺序待确认')
    critical = []
    for card in sequence:
        if card['card_kind'] == 'np':
            critical.append(False)
        elif card['card_kind'] == 'normal' and type(card.get('require_critical')) is bool:
            critical.append(card['require_critical'])
        else:
            raise ValueError('暴击要求待确认')
    result = turn['result_requirements']
    if type(result.get('require_break')) is not bool:
        raise ValueError('Break要求待确认')
    if result['require_break'] and result.get('break_target') not in ('enemy1','enemy2','enemy3'):
        raise ValueError('Break目标待确认')
    return dict(group_id=group_id, required_critical=critical,
                break_required=result['require_break'], break_target=result.get('break_target'),
                break_detection=result.get('break_detection', 'bar_count'))


class ResultMonitor:
    """Bounded, one-attempt accumulator. Thresholds are experimental policy.

    'failed' requests retry scheduling, never directly closes the application.
    A terminal result is sticky; a second scheduler acknowledgement is rejected.
    """
    def __init__(self, context, requirements, baseline, policy):
        self.context, self.requirements = deepcopy(context), deepcopy(requirements)
        self.baseline, self.policy = deepcopy(baseline), deepcopy(policy)
        if any(not isinstance(context.get(k), str) or not context[k]
               for k in ('session_id','attempt_id')):
            raise ValueError('Session and dispatched attempt identity required')
        if any(type(context.get(k)) is not int or context[k] < 1 for k in ('wave','turn')):
            raise ValueError('Wave and turn required')
        if not number(context.get('started_ms')):
            raise ValueError('Monotonic start required')
        required = requirements.get('required_critical')
        if not isinstance(required, list) or len(required) != 3 or any(type(x) is not bool for x in required):
            raise ValueError('Explicit three-position critical requirements required')
        if type(requirements.get('break_required')) is not bool or not requirements.get('group_id'):
            raise ValueError('Break requirement and group required')
        self.break_detection = requirements.get('break_detection', 'bar_count')
        if self.break_detection not in ('bar_count', 'icon_or_bar'):
            raise ValueError('Unknown Break detection policy')
        self.break_marker_id = None
        if not number(policy.get('confidence')) or not 0 < policy['confidence'] <= 1:
            raise ValueError('Confidence threshold required')
        if type(policy.get('stable_frames')) is not int or policy['stable_frames'] < 2:
            raise ValueError('At least two distinct stable frames required')
        for key in ('stable_ms','max_gap_ms','max_age_ms','deadline_ms'):
            if not number(policy.get(key)) or policy[key] <= 0:
                raise ValueError('Positive bounded timing policy required')
        if not policy['stable_ms'] < policy['deadline_ms']:
            raise ValueError('Stable interval must fit deadline')
        self.before = None
        if requirements['break_required']:
            target = requirements.get('break_target')
            if target not in ('enemy1','enemy2','enemy3') or not isinstance(baseline, dict):
                raise ValueError('Bound Break target and baseline required')
            if baseline.get('source') not in ('manual_annotation','verified_fusion'):
                raise ValueError('Raw detections cannot establish baseline')
            if any(baseline.get(k) != context[k] for k in ('session_id','attempt_id','wave','turn')) or baseline.get('phase') != 'pre_attack':
                raise ValueError('Baseline context mismatch')
            if not number(baseline.get('captured_ms')):
                raise ValueError('Baseline timestamp required')
            age = context['started_ms'] - baseline['captured_ms']
            if not 0 <= age <= policy['max_age_ms']:
                raise ValueError('Baseline is stale or from after dispatch')
            if not isinstance(baseline.get('enemies'), dict):
                raise ValueError('Baseline enemy bindings required')
            self.before = confirmed(baseline.get('enemies',{}).get(target),policy['confidence'],int)
            if self.before is None or self.before == 0:
                raise ValueError('Confirmed remaining Break bars required before attack')
        self.actual = [None, None, None]
        self.last_id = self.last_time = self.last_now = None
        self.stable_count = 0; self.stable_start = None; self.signature = None
        self.result = None; self.applied = False

    def finish(self, status, reason, frame_id=None, break_observed=None):
        self.result = dict(status=status, reason=reason,
            recommendation={'passed':'continue','failed':'retry_required','unknown':'pause'}[status],
            context=deepcopy(self.context), group_id=self.requirements['group_id'],
            actual_critical=list(self.actual), break_observed=break_observed,
            stable_frames=self.stable_count, frame_id=frame_id,
            break_marker_evidence_id=self.break_marker_id,
            executable=False, game_input_sent=False)
        return deepcopy(self.result)

    def pending(self, reason):
        return dict(status='observing',reason=reason,recommendation='wait',executable=False)

    def tick(self, now_ms, stopped=False):
        if self.result is not None:
            return deepcopy(self.result)
        if stopped:
            return self.finish('unknown','stop_requested')
        if not number(now_ms) or now_ms < self.context['started_ms'] or (self.last_now is not None and now_ms < self.last_now):
            return self.finish('unknown','clock_mismatch')
        self.last_now = now_ms
        if now_ms - self.context['started_ms'] >= self.policy['deadline_ms']:
            return self.finish('unknown','observation_deadline')
        return self.pending('awaiting_result_evidence')

    def reset_window(self):
        self.signature = self.stable_start = None; self.stable_count = 0

    def feed(self, frame, now_ms):
        state = self.tick(now_ms)
        if state['status'] != 'observing':
            return state
        if not isinstance(frame, dict) or frame.get('schema_version') != 'battle-frame-1':
            return self.finish('unknown','invalid_frame_schema')
        if frame.get('source') not in ('manual_annotation','verified_fusion'):
            return self.finish('unknown','unverified_fusion')
        if any(frame.get(k) != self.context[k] for k in ('session_id','attempt_id','wave','turn')):
            return self.finish('unknown','observation_context_changed')
        if frame.get('phase') in ('enemy_action','turn_advanced','quest_result'):
            return self.finish('unknown','recovery_timing_window_unverified')
        if frame.get('phase') not in ('player_attack','post_player_attack','unknown'):
            return self.finish('unknown','missing_battle_phase')
        if not isinstance(frame.get('completion'),dict) or not isinstance(frame.get('enemies'),dict):
            return self.finish('unknown','invalid_result_fields')
        fid, stamp = frame.get('frame_id'), frame.get('captured_ms')
        if not isinstance(fid, str) or not fid or not number(stamp):
            return self.finish('unknown','missing_frame_identity')
        if not self.context['started_ms'] < stamp <= now_ms or now_ms-stamp > self.policy['max_age_ms']:
            return self.finish('unknown','stale_or_future_frame',fid)
        if fid == self.last_id or (self.last_time is not None and stamp <= self.last_time):
            return self.finish('unknown','duplicate_or_reordered_frame',fid)
        if self.last_time is not None and stamp-self.last_time > self.policy['max_gap_ms']:
            self.reset_window()
        self.last_id, self.last_time = fid, stamp
        # Only the trusted fusion/manual frame format may supply a positive
        # marker bound to this enemy and this attempt. Absence/False is not a
        # negative result. Raw template candidates cannot reach this branch.
        if self.requirements['break_required'] and self.break_detection == 'icon_or_bar':
            markers = frame.get('break_markers', {})
            if not isinstance(markers, dict):
                return self.finish('unknown', 'invalid_break_marker_fields', fid)
            marker = markers.get(self.requirements['break_target'])
            if (frame['phase'] in ('player_attack', 'post_player_attack') and
                    confirmed(marker, self.policy['confidence']) is True and
                    marker.get('target_ref') == self.requirements['break_target'] and
                    marker.get('new_since_dispatch') is True):
                self.break_marker_id = marker['evidence_id']
        critical = frame.get('critical', [None]*3)
        if not isinstance(critical, list) or len(critical) != 3:
            return self.finish('unknown','unaligned_critical_results',fid)
        for index, fact in enumerate(critical):
            value = confirmed(fact,self.policy['confidence'])
            if value is not None:
                if self.actual[index] is not None and self.actual[index] != value:
                    return self.finish('unknown','conflicting_critical_results',fid)
                self.actual[index] = value
        completion = frame.get('completion') or {}
        if (frame['phase'] != 'post_player_attack' or
                confirmed(completion.get('chain_resolved'),self.policy['confidence']) is not True or
                confirmed(completion.get('extra_resolved'),self.policy['confidence']) is not True):
            self.reset_window()
            return self.pending('chain_or_extra_unresolved')
        after = None
        if self.requirements['break_required']:
            after = confirmed(frame.get('enemies',{}).get(self.requirements['break_target']),self.policy['confidence'],int)
            if after is None and self.break_marker_id is None:
                self.reset_window()
                return self.pending('break_target_not_readable')
            if after is not None and after > self.before:
                return self.finish('unknown','enemy_identity_or_bar_count_changed',fid)
            if self.break_marker_id is not None and after == self.before:
                return self.finish('unknown', 'conflicting_break_icon_and_bars', fid)
        signature = (after, self.break_marker_id is not None)
        if self.stable_start is None or signature != self.signature:
            self.signature, self.stable_start, self.stable_count = signature, stamp, 1
        else:
            self.stable_count += 1
        if self.stable_count < self.policy['stable_frames'] or stamp-self.stable_start < self.policy['stable_ms']:
            return self.pending('waiting_for_stable_post_attack_frames')
        observed = True if self.break_marker_id is not None else (after < self.before if after is not None else None)
        status = evaluate_result(self.requirements['required_critical'],self.actual,
                                 self.requirements['break_required'],observed,True)
        if status == 'unknown':
            return self.pending('required_critical_unresolved')
        reason = ('requirements_met' if status == 'passed' else
                  ('required_critical_failed' if any(r and a is False for r,a in
                    zip(self.requirements['required_critical'],self.actual)) else 'required_break_not_observed'))
        return self.finish(status,reason,fid,observed)

    def acknowledge_retry(self, cursor):
        """Update only the existing in-memory scheduler, at most once."""
        if self.result is None or self.applied:
            raise ValueError('Terminal result required and acknowledged only once')
        if cursor.next_action() != ('attack', self.requirements['group_id']):
            raise ValueError('Retry cursor is not at this attack group')
        cursor.acknowledge('attack',self.result['status'])
        self.applied = True
        return cursor.next_action()
