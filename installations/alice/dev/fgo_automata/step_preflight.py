"""Per-step observation gates, Python 3.6 compatible; no dispatch or trust promotion.

The old full-turn preflight remains conservative. A consumer may use this only
with a bound, fresh observation and a persisted cursor/effect journal of its own.
"""
from copy import deepcopy


def check_step(plan, action, observation, *, master_skill=False):
    blockers = []
    bound = deepcopy(action)
    ids = {m['party_member_id'] for m in plan['party']}
    master = action.get('kind') == 'skill' and action.get('actor_ref') == 'master'
    if master_skill and not master:
        return dict(blockers=['master_skill_stage_mismatch'], action=None)
    slots = observation.get('party_slots', {})
    front = {}
    if not master_skill:
        if (not isinstance(slots, dict) or set(slots) != ids or
                any(type(v) is not int for v in slots.values()) or
                sorted(slots.values()) != list(range(1, len(ids)+1))):
            return dict(blockers=['party_identity_unknown'], action=None)
        front = {k: v for k, v in slots.items() if v <= 3}
        if observation.get('front') != front:
            blockers.append('front_party_disagree')
    if observation.get('scene') != ('master_menu' if master_skill else 'battle_attack_marker'):
        blockers.append('skill_scene_unknown')
    # The menu is navigation. Its hidden skill becomes actionable only on the
    # next observed menu frame, within the same original native operation.
    if not master or master_skill:
        if observation.get('skill_available', {}).get(action['action_id']) is not True:
            blockers.append('skill_availability_unknown_or_unavailable')
    # Target/option semantics are bound by the validated plan. Their actual
    # controls and returned selection are checked on the corresponding page.
    if action['kind'] == 'swap':
        if slots.get(action['out_ref']) not in (1, 2, 3) or slots.get(action['in_ref']) not in (4, 5, 6):
            blockers.append('swap_identity_not_in_expected_area')
        if observation.get('mystic_code') != dict(id=plan['mystic_code']['id'], level=plan['mystic_code']['level']):
            blockers.append('observed_mystic_code_mismatch')
        bound.update(observed_out_slot=slots.get(action['out_ref']), observed_in_slot=slots.get(action['in_ref']))
    elif action['kind'] == 'skill':
        actor, target = action['actor_ref'], action.get('target_ref')
        if actor=='master':
            if (plan.get('mystic_code',{}).get('id')!=210 or action.get('skill')!=1 or target is not None or
                    observation.get('mystic_code')!={k:plan['mystic_code'][k] for k in ('id','level')}):
                blockers.append('master_skill_or_equipment_unverified')
        elif actor not in front:
            blockers.append('actor_not_observed_front')
        if action.get('editor_special_option'):
            from plan_semantics import special_option_supported
            if not special_option_supported(plan,action):blockers.append('special_option_unsupported')
        if target in ids and target not in front:
            blockers.append('target_not_observed_front')
        if target in ('enemy1', 'enemy2', 'enemy3') and observation.get('enemy_targets', {}).get(target) is not True:
            blockers.append('enemy_target_unknown')
        bound.update(observed_front_slot=front.get(actor), observed_target_slot=front.get(target))
    else:
        blockers.append('unsupported_step')
    return dict(blockers=blockers, action=bound if not blockers else None)
