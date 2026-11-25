"""03 integration proposal: pure candidate joins, no pin/registry/device API.

All inputs must come from 03's PRIVATE original_team_continuity call and the
same current marker report. This helper is not a way to accept caller fields.
It deliberately cannot establish card selectability or physical identities.
"""
from collections import defaultdict


def observed_front_join(continuity, marker):
    """Join source-pixel identities to current names; no plan/default slots."""
    slots=continuity.get('party_slots') or {};front=continuity.get('front') or {}
    if len(slots)!=6 or sorted(slots.values())!=[1,2,3,4,5,6] or front!={m:s for m,s in slots.items() if s<=3}:
        raise ValueError('original_verified_party_continuity_required')
    source=continuity.get('source_team_report') or {};rows=source.get('slots') or []
    if source.get('scene')!='team_confirmation' or len(rows)!=6 or sorted(r.get('slot',0) for r in rows)!=[1,2,3,4,5,6]:
        raise ValueError('original_six_team_appearance_pixels_required')
    by_slot={r['slot']:r.get('atlas_id') for r in rows}
    seen=marker.get('front_appearances') or []
    if len(seen)!=3 or sorted(r.get('front_slot',0) for r in seen)!=[1,2,3]:
        raise ValueError('current_three_front_appearances_required')
    # Current appearances are independently observed. A missing name never
    # falls back to the old team slot, plan roster or chosen card bank.
    for row in seen:
        if row.get('appearance_atlas_id') is None or row['appearance_atlas_id']!=by_slot.get(row['front_slot']):
            raise ValueError('current_front_unknown_or_changed')
    observed=defaultdict(list)
    for member,slot in front.items():
        observed[by_slot[slot]].append(member)
    if any(len(v)!=1 for v in observed.values()):raise ValueError('same_appearance_front_identity_ambiguous')
    return {appearance:members[0] for appearance,members in observed.items()}


def fast_bindings_for_observed_front(continuity,marker,reviewed_asset_aliases):
    """Asset aliases are explicit reviewed file-bank refs, NOT BBC action IDs."""
    members=observed_front_join(continuity,marker);bindings=[]
    for appearance in sorted(members):
        alias=reviewed_asset_aliases.get(appearance)
        if not isinstance(alias,str) or not alias.isdigit():raise ValueError('reviewed_front_card_bank_missing')
        bindings.append(dict(party_member_id='appearance-'+str(appearance),asset_id=alias))
    return bindings


def join_fast_candidates(fast,continuity,marker):
    """Return candidate values only. Never create selectable=True/entity IDs."""
    identities=observed_front_join(continuity,marker)
    if (not marker.get('frame_id') or not marker.get('frame_sha256') or
            fast.get('frame_id')!=marker['frame_id'] or fast.get('frame_sha256')!=marker['frame_sha256']):
        raise ValueError('same_source_frame_required')
    if marker.get('scene')!='battle_cards':raise ValueError('current_card_scene_unknown')
    if not fast.get('card_page_candidate'):raise ValueError('current_card_page_unknown')
    source=fast.get('cards') or []
    if len(source)!=5 or sorted(c.get('slot',0) for c in source)!=[1,2,3,4,5]:
        raise ValueError('five_distinct_screen_slots_required')
    aliases={'appearance-'+str(k):v for k,v in identities.items()}
    rows=[];unknown=[]
    for c in source:
        owner=aliases.get(c.get('owner'))
        color=c.get('color') if c.get('color') in ('Q','A','B') else None
        # This detector does not observe availability. Even a caller-inserted
        # boolean must not silently become an observation through this join.
        selectable=None
        rows.append(dict(slot=c['slot'],owner=owner,color=color,selectable=selectable,entity_id=None,
            appearance_owner=c.get('owner'),owner_status='candidate_from_observed_front' if owner else 'unknown'))
        for key,value in (('owner',owner),('color',color),('selectable',selectable)):
            if value is None:unknown.append(dict(slot=c['slot'],field=key))
    return dict(cards=rows,unknown=unknown,source='appearance_join_candidates_only',
        frame_id=marker.get('frame_id'),frame_sha256=marker.get('frame_sha256'),
        current_native_evidence=False,device_dispatch=False,
        physical_entity_binding='not_run_use_original_01_or_06_after_verified_deal_and_selectability')
