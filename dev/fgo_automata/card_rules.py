"""02 card requirements, independent of BBC transport; Python 3.6 compatible.

owner is a stable party member id, never a screen/front slot. None is unknown.
Matching returns evidence only, never permission to touch the game.
"""
from itertools import permutations
from collections import Counter


def match_groups(cards, groups):
    if len(cards) != 5 or sorted(c['slot'] for c in cards) != [1, 2, 3, 4, 5]:
        raise ValueError('Exactly five distinct screen slots required')
    for card in cards:
        if card.get('color') not in (None, 'Q', 'A', 'B'):
            raise ValueError('Invalid observed color')
    ids, results = set(), []
    for group in groups:
        gid, owner = group['group_id'], group['owner_ref']
        if not gid or gid in ids or not isinstance(owner, str) or not owner:
            raise ValueError('Unique group id and stable owner required')
        ids.add(gid)
        counts = group['required_counts']
        if not counts or any(k not in 'QAB' or len(k) != 1 or
                             type(v) is not int or v < 1 for k, v in counts.items()):
            raise ValueError('Invalid required counts')
        colors = [k for k in 'QAB' for _ in range(counts.get(k, 0))]
        if len(colors) > 5:
            raise ValueError('Too many normal cards')
        order = group.get('attack_order')
        if order is not None:
            if any(c.get('card_kind') != 'normal' or
                   (c.get('require_critical') is not None and
                    type(c.get('require_critical')) is not bool) for c in order):
                raise ValueError('Unsupported attack specification')
            colors = [c['color'] for c in order]
            if Counter(colors) != Counter(counts):
                raise ValueError('Gate and normal attack order disagree')
        certain, possible = None, False
        for chosen in permutations(sorted(cards, key=lambda c: c['slot']), len(colors)):
            if all(c.get('owner') in (None, owner) and c.get('color') in (None, color)
                   for c, color in zip(chosen, colors)):
                possible = True
                if all(c.get('owner') == owner and c.get('color') == color
                       for c, color in zip(chosen, colors)):
                    certain = [c['slot'] for c in chosen]
                    break
        results.append({'group_id': gid, 'status': 'available' if certain else
                        ('unknown' if possible else 'missing'), 'slots': certain,
                        'attack_complete': order is not None and len(order) == 3 and
                        all(type(c.get('require_critical')) is bool for c in order)})
    # An unresolved earlier group must not silently lose player priority.
    first = next((r for r in results if r['status'] != 'missing'), None)
    return {'groups': results, 'selected': first['group_id'] if first and
            first['status'] == 'available' else None,
            'status': first['status'] if first else 'missing'}


def evaluate_result(required_critical, actual_critical, break_required,
                    break_observed, attack_finished):
    if len(required_critical) != len(actual_critical):
        raise ValueError('Per-card result alignment required')
    values = list(required_critical) + list(actual_critical) + [break_observed]
    if any(v is not None and type(v) is not bool for v in values):
        raise ValueError('Results must be bool or unknown')
    if type(break_required) is not bool or type(attack_finished) is not bool:
        raise ValueError('Explicit completion and Break requirement required')
    if not attack_finished or any(v is None for v in required_critical):
        return 'unknown'
    checks = [actual for required, actual in zip(required_critical, actual_critical) if required]
    if break_required:
        checks.append(break_observed)
    if any(v is False for v in checks):
        return 'failed'
    return 'unknown' if any(v is None for v in checks) else 'passed'


class RetryCursor:
    """In-memory scheduling only. Dispatch/persistence/recovery are NOT implemented.

An acknowledged restore is required between attempts. Never increments SL count
on restart, never repeats an acknowledged skill, and freezes on unknown outcomes.
"""
    def __init__(self, group_ids, skill_ids):
        if not group_ids or len(set(group_ids)) != len(group_ids) or len(set(skill_ids)) != len(skill_ids):
            raise ValueError('Nonempty unique groups and unique skills required')
        self.groups, self.skills = list(group_ids), list(skill_ids)
        self.group_index = self.sl_count = self.attempt_count = self.restart_count = 0
        self.phase = 'attack'

    def next_action(self):
        if self.phase == 'attack':
            return ('attack', self.groups[self.group_index])
        if self.phase == 'skill':
            return ('skill', self.skills[self.sl_count])
        return (self.phase, None)

    def acknowledge(self, action, outcome):
        if action != self.phase or self.phase not in ('attack', 'restore', 'skill'):
            raise ValueError('Unexpected acknowledgement')
        if outcome not in ('passed', 'failed', 'unknown'):
            raise ValueError('Invalid outcome')
        if action == 'attack':
            self.attempt_count += 1
        if outcome == 'unknown' or (action != 'attack' and outcome == 'failed'):
            self.phase = 'pause'
        elif action == 'attack':
            if outcome == 'passed':
                self.phase = 'done'
            else:
                self.group_index += 1
                self.phase = ('retreat_required' if self.group_index == len(self.groups)
                              and self.sl_count == len(self.skills) else 'restore')
        elif action == 'restore':
            self.restart_count += 1
            self.phase = 'skill' if self.group_index == len(self.groups) else 'attack'
        elif action == 'skill':
            self.sl_count += 1
            self.group_index = 0
            self.phase = 'attack'
