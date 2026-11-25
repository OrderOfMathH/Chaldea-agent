"""Per-card critical evidence, independent of whole-chain/Extra Break checks.

Only manually reviewed or validated fusion observations may confirm results.
Experimental detections and colour candidates remain unknown. No device API.
"""
from copy import deepcopy
from battle_monitor import number


KEYS = ('session_id', 'attempt_id', 'wave', 'turn')


class PerCardCriticalMonitor:
    def __init__(self, context, actors, required, max_age_ms=300, max_gap_ms=100, deadline_ms=45000):
        if (any(not isinstance(context.get(k),str) or not context[k] for k in ('session_id','attempt_id')) or
                any(type(context.get(k)) is not int or context[k]<1 for k in ('wave','turn')) or
                not number(context.get('started_ms')) or
                len(actors) != 3 or any(not isinstance(a, str) or not a for a in actors) or
                len(required) != 3 or any(type(r) is not bool for r in required) or
                not number(max_age_ms) or max_age_ms <= 0 or
                not number(max_gap_ms) or max_gap_ms <= 0 or
                not number(deadline_ms) or not 0<deadline_ms<=120000):
            raise ValueError('Explicit attempt, three actor bindings/requirements and timing required')
        self.context = deepcopy(context)
        self.actors, self.required = list(actors), list(required)
        self.max_age_ms, self.max_gap_ms = max_age_ms, max_gap_ms
        self.deadline_ms = deadline_ms
        self.actual = [None] * 3
        self.last_time = self.last_now = None
        self.seen = set()
        self.emitted = self.stopped = False
        self.conflicts = set()

    def stop(self):
        self.stopped = True

    def result(self, reason, event=None):
        return dict(actual_critical=list(self.actual), reason=reason,
                    close_request=event, executable=False)

    def feed(self, observation, now_ms):
        if self.stopped:
            return self.result('stopped')
        if (not number(now_ms) or now_ms < self.context['started_ms'] or
                (self.last_now is not None and now_ms < self.last_now)):
            self.stop()
            return self.result('clock_mismatch')
        self.last_now = now_ms
        if now_ms-self.context['started_ms'] >= self.deadline_ms:
            self.stop()
            return self.result('attempt_deadline')
        o = observation
        if not isinstance(o, dict) or o.get('schema_version') != 'critical-observation-1':
            return self.result('invalid_schema')
        if any(o.get(k) != self.context[k] for k in KEYS):
            return self.result('context_mismatch')
        stamp, fid = o.get('captured_ms'), o.get('frame_id')
        if (not number(stamp) or not self.context['started_ms'] < stamp <= now_ms or
                now_ms - stamp > self.max_age_ms):
            return self.result('expired_or_future')
        if not isinstance(fid, str) or not fid or fid in self.seen:
            return self.result('duplicate_frame')
        if self.last_time is not None and stamp <= self.last_time:
            return self.result('reordered_frame')
        self.seen.add(fid)
        self.last_time = stamp
        if o.get('phase') in ('enemy_action', 'turn_advanced', 'quest_result'):
            self.stop()
            return self.result('recovery_window_closed_or_unknown')
        if o.get('source') not in ('manual_annotation', 'verified_fusion'):
            return self.result('experimental_evidence_only')
        position = o.get('position')
        if (type(position) is not int or not 1 <= position <= 3 or
                o.get('actor_id') != self.actors[position - 1] or
                not isinstance(o.get('binding_evidence_id'),str) or not o['binding_evidence_id'] or
                o.get('phase') != 'player_attack'):
            return self.result('unbound_actor_card_or_phase')
        index = position - 1
        value = o.get('value')
        if (type(value) is not bool or not number(o.get('confidence')) or
                not .95 <= o['confidence'] <= 1 or
                not isinstance(o.get('evidence_id'),str) or not o['evidence_id'] or
                o.get('damage_region_visible') is not True):
            return self.result('unknown_or_occluded')
        # An absent popup/gold colour is never a negative proof.
        if value is True and o.get('proof_kind') != 'critical_damage_popup':
            return self.result('missing_positive_proof')
        if value is False:
            coverage = o.get('coverage', {})
            if (o.get('proof_kind') != 'validated_noncritical_damage' or
                    not isinstance(o.get('negative_validation_id'),str) or not o['negative_validation_id'] or
                    coverage.get('complete') is not True or
                    coverage.get('occluded') is not False or
                    not number(coverage.get('max_gap_ms')) or
                    not 0 <= coverage['max_gap_ms'] <= self.max_gap_ms):
                return self.result('negative_not_validated')
        if index in self.conflicts:
            return self.result('conflicting_card_evidence')
        if self.actual[index] is not None and self.actual[index] != value:
            self.actual[index] = None
            self.conflicts.add(index)
            self.stop()
            return self.result('conflicting_card_evidence')
        self.actual[index] = value  # Multiple hits update this position, never advance it.
        if value is False and self.required[index] and not self.emitted:
            self.emitted = True
            event = dict(schema_version='critical-close-request-1', **deepcopy(self.context))
            event.update(position=position, actor_id=self.actors[index],
                         reason='confirmed_required_noncritical', phase='player_attack',
                         captured_ms=stamp, requested_ms=now_ms, evidence_id=o['evidence_id'],
                         source=o['source'], value=False)
            return self.result('early_critical_failure', event)
        return self.result('card_evidence_recorded')


def verify_recovery(before, after, now_ms, max_age_ms=3000):
    """Compare reviewed checkpoints; never replay skills or equate launch with SL.

    cards is a five-card identity multiset, not a screen-slot mapping. Used skill,
    cooldown and effect snapshots must be complete; unknown is not an empty list.
    """
    fields = ('quest_identity', 'wave', 'turn', 'party', 'used_skills', 'cooldowns', 'effects', 'cards')
    for checkpoint in (before, after):
        if (not isinstance(checkpoint, dict) or
                checkpoint.get('source') not in ('manual_annotation', 'verified_fusion') or
                checkpoint.get('phase') != 'player_command' or
                not checkpoint.get('evidence_id') or checkpoint.get('complete') is not True or
                any(checkpoint.get(k) is None for k in fields)):
            return dict(verified=False, reason='checkpoint_incomplete', replay_allowed=False)
        if (not isinstance(checkpoint['quest_identity'],str) or not checkpoint['quest_identity'] or
                any(type(checkpoint[k]) is not int or checkpoint[k] < 1 for k in ('wave','turn')) or
                not isinstance(checkpoint['party'], list) or len(checkpoint['party']) not in (3,6) or
                not isinstance(checkpoint['cards'], list) or len(checkpoint['cards']) != 5 or
                any(not isinstance(x,str) or not x for x in checkpoint['cards']) or
                not isinstance(checkpoint['used_skills'], list) or
                not isinstance(checkpoint['cooldowns'], dict) or not isinstance(checkpoint['effects'], list)):
            return dict(verified=False, reason='checkpoint_invalid', replay_allowed=False)
    stamp = after.get('captured_ms')
    if not number(now_ms) or not number(stamp) or not 0 <= now_ms - stamp <= max_age_ms:
        return dict(verified=False, reason='stale_recovery', replay_allowed=False)
    if not before.get('session_id') or before.get('session_id') != after.get('session_id'):
        return dict(verified=False, reason='session_mismatch', replay_allowed=False)
    different = [key for key in fields if key != 'cards' and before[key] != after[key]]
    if sorted(before['cards']) != sorted(after['cards']): different.append('cards')
    return dict(verified=not different, reason='checkpoint_matches' if not different else 'checkpoint_changed',
                mismatched_fields=different, replay_allowed=False)
