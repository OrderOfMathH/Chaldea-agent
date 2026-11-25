"""Player input helpers; positional buttons bind stable member identities."""
import uuid
from turn_plan import validate, make_group


def planned_positions(plan, turn_index, action_limit=None):
    """Configured slots after a turn, or before its action at action_limit."""
    validate(plan)
    if not 0<=turn_index<len(plan['turns']):raise ValueError('回合超出计划范围')
    positions = {p['initial_slot']: p['party_member_id'] for p in plan['party']
                 if p.get('initial_slot') is not None}
    for index,turn in enumerate(plan['turns'][:turn_index+1]):
        if turn['regular_actions'] is None:
            raise ValueError('前序技能未知，不能推算站位')
        actions=turn['regular_actions']
        if index==turn_index and action_limit is not None:
            if not 0<=action_limit<=len(actions):raise ValueError('动作位置超出当前回合')
            actions=actions[:action_limit]
        for action in actions:
            if action['kind'] == 'swap':
                reverse = {v: k for k, v in positions.items()}
                a, b = reverse.get(action['out_ref']), reverse.get(action['in_ref'])
                if a not in (1, 2, 3) or b not in (4, 5, 6):
                    raise ValueError('换出必须在前排、换入必须在后排；请核对已配置换人')
                positions[a], positions[b] = positions[b], positions[a]
    return positions


def planned_front(plan, turn_index):
    positions=planned_positions(plan,turn_index)
    return [positions.get(i) for i in (1, 2, 3)]


def skill_action(actor, number, target=None):
    return dict(action_id=uuid.uuid4().hex, kind='skill', actor_ref=actor,
                skill=number, target_ref=target)


def np_bb_group(owner):
    group = make_group(owner, 'BB')
    group['attack_sequence'] = [dict(card_kind='np', owner_ref=owner)] + [
        dict(card_kind='normal', owner_ref=owner, color='B', require_critical=False)
        for _ in range(2)]
    return group
