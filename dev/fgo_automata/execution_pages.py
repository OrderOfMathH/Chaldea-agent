"""Action/page evidence rules. No device, scheduler or trust promotion.

Card snapshots retain their actual source frame. Only a verified local producer
may call build_card_snapshot; structural validation alone is not visual proof.
Times use the caller's explicitly identical clock domain, never auto-converted.
"""
from copy import deepcopy
import hashlib
import json
import math

CONTEXT = ('session_id', 'plan_sha256', 'quest_attempt_id', 'wave', 'turn',
           'party_generation', 'card_generation')
SNAPSHOT_TTL = 30.0


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def finite(value):
    return type(value) in (int, float) and math.isfinite(value)


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False,
                                    separators=(',', ':'), allow_nan=False).encode('utf-8')).hexdigest()


def identity(frame):
    slots = frame.get('party_slots')
    require(isinstance(slots, dict) and 1 <= len(slots) <= 6 and
            all(type(v) is int for v in slots.values()) and sorted(slots.values()) == list(range(1, len(slots)+1)),
            'party_identity_unknown')
    require(frame.get('front') == {k:v for k,v in slots.items() if v <= 3}, 'front_party_disagree')


def current_cards(frame, snapshot=None, require_entities=True):
    """Visible five-card page. NP is intentionally independent."""
    require(frame.get('scene') == 'battle_cards', 'current_card_page_required')
    cards = frame.get('cards')
    require(isinstance(cards, list) and len(cards) == 5, 'five_cards_required')
    require(all(isinstance(c, dict) and type(c.get('slot')) is int for c in cards) and
            sorted(c['slot'] for c in cards) == [1,2,3,4,5], 'card_slots_not_unique')
    identity(frame)
    require(frame.get('frame_id') and frame.get('card_evidence_frame') == frame['frame_id'],
            'cards_not_current_frame')
    for c in cards:
        require(c.get('owner') in frame['front'] and c.get('color') in ('Q','A','B') and
                type(c.get('selectable')) is bool, 'card_identity_or_availability_unknown')
    if require_entities:
        entities = [c.get('entity_id') for c in cards]
        require(all(isinstance(e,str) and e for e in entities) and len(set(entities)) == 5,
                'physical_card_entities_not_unique')
    if snapshot:
        require(all(frame.get(k) == snapshot.get(k) for k in CONTEXT), 'card_snapshot_context_changed')
        old = {c['slot']:c for c in snapshot['cards']}
        require(all(all(c.get(k) == old[c['slot']].get(k) for k in ('owner','color','entity_id')) for c in cards),
                'card_layout_or_entity_changed_without_generation')
    return cards


def entity_id(context, slot):
    require(type(slot) is int and 1 <= slot <= 5 and all(k in context for k in CONTEXT),
            'entity_context_missing')
    return 'card-' + digest(dict(context={k:context[k] for k in CONTEXT}, slot=slot))[:32]


def bind_card_entities(frame, previous=None):
    """Bind verified slot observations, not an OCR or YOLO prediction of an ID."""
    result = deepcopy(frame)
    current_cards(result, require_entities=False)
    for card in result['cards']:
        expected = entity_id(result, card['slot'])
        require(card.get('entity_id') in (None, expected), 'foreign_card_entity_id')
        card['entity_id'] = expected
    current_cards(result, previous)
    return result


def attack_count(state):
    return (state.get('retry') or {}).get('attempt_count', 0)


def build_card_snapshot(frame, state, now, verification_id, entity_source='01_local'):
    require(isinstance(verification_id,str) and verification_id, 'card_verification_required')
    require(all(frame.get(k) == state.get(k) for k in CONTEXT), 'card_snapshot_context_changed')
    require(frame.get('clock_domain') and finite(frame.get('captured_at')) and
            0 <= now-frame['captured_at'] <= 1.5, 'card_snapshot_capture_stale')
    require(not frame.get('selected_entities'), 'card_gate_requires_unselected_hand')
    prior = state.get('card_snapshot')
    same_deal = prior and all(prior.get(k) == frame.get(k) for k in CONTEXT)
    require(entity_source in ('01_local','06_verified'), 'card_entity_source_unknown')
    if entity_source == '06_verified':
        # IDs are opaque values from 06's accepted local ledger, not a second
        # ID allocation. Caller must have independently validated that ledger.
        bound=deepcopy(frame)
        current_cards(bound, prior if same_deal else None)
    else:
        bound = bind_card_entities(frame, prior if same_deal else None)
    require(all(c['selectable'] is True for c in bound['cards']), 'card_gate_unavailable_or_unknown')
    snap = {k:deepcopy(bound[k]) for k in CONTEXT + (
        'frame_id','captured_at','clock_domain','party_slots','front','cards')}
    snap.update(schema_version='automata-card-snapshot-1', verification_id=verification_id, entity_source=entity_source,
        expires_at=frame['captured_at']+SNAPSHOT_TTL,
        used_actions_sha256=digest(state.get('used_actions', [])), attack_count=attack_count(state))
    snap['sha256'] = digest(snap)
    return snap


def require_card_snapshot(snapshot, state, now, clock_domain):
    require(isinstance(snapshot,dict) and snapshot.get('schema_version') == 'automata-card-snapshot-1',
            'verified_card_snapshot_required')
    payload = {k:v for k,v in snapshot.items() if k != 'sha256'}
    require(snapshot.get('sha256') == digest(payload) and snapshot.get('verification_id'), 'card_snapshot_integrity')
    require(snapshot.get('clock_domain') == clock_domain, 'card_snapshot_clock_domain_changed')
    require(all(snapshot.get(k) == state.get(k) for k in CONTEXT), 'card_snapshot_context_changed')
    require(finite(snapshot.get('captured_at')) and finite(snapshot.get('expires_at')) and
            0 <= now-snapshot['captured_at'] <= SNAPSHOT_TTL and
            snapshot['captured_at'] < snapshot['expires_at'] <= snapshot['captured_at']+SNAPSHOT_TTL and
            now <= snapshot['expires_at'], 'card_snapshot_expired')
    require(snapshot.get('used_actions_sha256') == digest(state.get('used_actions', [])),
            'post_skill_card_recheck_required')
    require(snapshot.get('attack_count') == attack_count(state), 'post_attack_card_snapshot_invalid')
    observation = state.get('observation') or state
    require(snapshot['party_slots'] == observation.get('party_slots') and snapshot['front'] == observation.get('front'),
            'card_snapshot_identity_changed')
    return snapshot


def planning_state(state, now, clock_domain='bridge-wall-v1'):
    """Transient _next/_match input, NEVER persisted as a current observation."""
    snap = require_card_snapshot(state.get('card_snapshot'), state, now, clock_domain)
    result = deepcopy(state)
    obs = result['observation']
    obs['cards'] = deepcopy(snap['cards'])
    obs['card_evidence_frame'] = snap['frame_id']
    obs.setdefault('field_evidence', {})['cards'] = snap['frame_id']
    obs['card_snapshot'] = deepcopy(snap)
    obs['cards_visibility'] = 'snapshot_not_visible_on_current_page'
    return result


def np_ready(frame, member):
    require(frame.get('np_evidence_frame') == frame.get('frame_id') and frame.get('frame_id'),
            'np_not_current_frame')
    value = frame.get('np', {}).get(member)
    require(finite(value) and 100 <= value <= 500, 'np_charge_unknown_or_unavailable')
    require(member in frame.get('front', {}), 'np_owner_not_observed_front')
    return value


def skill_effect(action, before, after):
    """Semantic skill/swap effect on its own page; no invisible cards or NP."""
    require(action.get('kind') in ('skill','sl_skill','swap'), 'not_skill_effect')
    identity(after)
    scene=('master_menu' if action.get('source_action_id')=='basic-skill-07' and
        action.get('semantic',{}).get('actor_ref')=='master' else 'battle_attack_marker')
    require(after.get('scene') == scene and after.get('frame_id'), 'skill_effect_page_unknown')
    evidence = after.get('field_evidence', {})
    require(all(evidence.get(k) == after['frame_id'] for k in ('party_slots','skills')),
            'skill_effect_fields_not_current')
    aid = action['source_action_id']
    require(after.get('skill_available', {}).get(aid) is False and
            type(after.get('cooldowns', {}).get(aid)) is int and after['cooldowns'][aid] > 0,
            'skill_cooldown_not_observed')
    expected = deepcopy(before['party_slots'])
    if action['kind'] == 'swap':
        a = action['semantic']
        expected[a['out_ref']],expected[a['in_ref']] = expected[a['in_ref']],expected[a['out_ref']]
    require(after['party_slots'] == expected, 'skill_or_swap_identity_effect_mismatch')
    target = action['semantic'].get('target_ref')
    if target:
        proof = after.get('target_effects', {}).get(aid, {})
        require(proof.get('member') == target and proof.get('frame_id') == after['frame_id'] and proof.get('evidence_id'),
                'target_effect_unproven')
    option=action['semantic'].get('editor_special_option')
    if option:
        proof=after.get('option_effects',{}).get(aid,{})
        require(proof.get('option')==option and proof.get('frame_id')==after['frame_id'] and proof.get('evidence_id'),
                'special_option_effect_unproven')
    return dict(semantic_effect_verified=True, post_skill_card_recheck_required=True,
                effect_frame_id=after['frame_id'])
