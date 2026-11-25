"""Consume 06's reference-only request/receipt/effect contract, no new schema.

This is an offline/local semantic reviewer. It neither promotes candidate
observations nor enables 06's fake-only worker. Monotonic ms stay in that
contract; legacy synthetic Unix seconds are not converted or compared here.
"""
from copy import deepcopy
from pathlib import Path
import sys

from execution_native import require
from execution_pages import skill_effect
from script_input import digest


def review_effect_exchange(request, receipt, effect, before, after, allowed_action, owner, now_ms):
    bridge_dir = str(Path(__file__).resolve().parents[1]/'codex_bridge')
    if bridge_dir not in sys.path:
        sys.path.insert(0,bridge_dir)
    from adapter_contract import review_exchange
    result = review_exchange(request,receipt,effect,allowed_action,owner,now_ms)
    result['semantic_blockers'] = []
    result['live_dispatch_enabled'] = False
    if not result['correlation_valid']:
        return result
    try:
        require(digest(after) == effect['post_observation_sha256'], 'post_observation_hash_mismatch')
        require(after.get('frame_id') == effect['post_frame']['frame_id'], 'post_observation_frame_mismatch')
        require(before.get('frame_id') == request['pre_frame']['frame_id'], 'pre_observation_frame_mismatch')
        require(after.get('battle_context') == dict(wave=request['binding']['wave'],turn=request['binding']['turn']),
                'observed_wave_turn_unknown_or_changed')
        require(effect['field_evidence_ids'] and set(effect['field_evidence_ids']).issubset(
                set(after.get('verified_field_evidence_ids',[]))), 'effect_fields_not_in_observation')
        kind = allowed_action['kind']
        if kind in ('skill','sl_skill','swap'):
            skill_effect(allowed_action, before, after)
            aid = allowed_action['source_action_id']
            require(after.get('skill_available',{}).get(aid) is False and
                    type(after.get('cooldowns',{}).get(aid)) is int and after['cooldowns'][aid]>0,
                    'skill_cooldown_not_observed')
            if kind == 'swap':
                expected = deepcopy(before['party_slots']);a = allowed_action['semantic']
                expected[a['out_ref']],expected[a['in_ref']] = expected[a['in_ref']],expected[a['out_ref']]
                require(after.get('party_slots') == expected, 'swap_identity_not_observed')
            else:
                require(after.get('party_slots') == before.get('party_slots'), 'unannounced_identity_change')
            target = allowed_action.get('semantic',{}).get('target_ref')
            if target:
                require(after.get('target_effects',{}).get(aid,{}).get('member') == target and
                        after['target_effects'][aid].get('evidence_id') in effect['field_evidence_ids'],
                        'target_effect_unproven')
        else:
            raise ValueError('semantic_verifier_pending:'+kind)
        result['semantic_effect_verified'] = True
        # reference_only remains true even when a synthetic semantic review passes.
    except (ValueError,KeyError,TypeError) as exc:
        result['semantic_blockers'].append(str(exc))
    return result
