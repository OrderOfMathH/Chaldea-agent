"""Stable six-member party continuity join for live battle pages.

Some live battle pages only show the three FRONT portraits.  After an
operation that does not change the formation, the caller may still want to
carry the previously verified full six-member slot map forward.  This
module provides one narrow, pure helper for that:

    hold_party(prior_slots, roster, visible_slots, *,
               committed_kind, pending_kind, scene) -> dict

The caller has already validated the original confirmed operation/commit,
the attempt/wave/turn/generations, current frame provenance, the current
clock and the known pending state.  This helper only joins the already
verified prior map with the portraits seen on the current page.  It has no
authority to infer a new formation from a plan:

* ``prior_slots`` must be the complete verified ``member -> slot`` map.  When
  ``committed_kind == "swap"`` it must be the separately verified original
  POST-commit map, never a predicted swap.  It is used exactly as given.
* All three FRONT portraits (slots 1..3) must be visible and must equal the
  appearance of their prior occupant.  An unseen front is never synthesised.
* Any visible REAR portrait (slots 4..6) must equal the appearance of its
  prior occupant; rear slots without a visible value are reported as unknown.
* Duplicate appearances among roster members are rejected because portrait
  identity evidence alone cannot tell such members apart.
* Only the scenes ``battle_attack_marker``, ``target_selection`` and
  ``master_menu`` are accepted.  A pending swap (or any other
  formation-changing effect) is rejected so that the caller falls back to its
  original full-six proof path.

Every violation raises ``ValueError``.  The function performs no I/O, does not
mutate its inputs, allocates no clock and changes no state.  The returned
dictionary never contains a pixel/appearance value.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any, Dict, List, Optional, Union

__all__ = [
    "hold_party",
    "PARTY_SIZE",
    "FRONT_SLOTS",
    "REAR_SLOTS",
    "ALL_SLOTS",
    "ALLOWED_SCENES",
    "ALLOWED_COMMITTED_KINDS",
    "ALLOWED_PENDING_KINDS",
    "FORMATION_CHANGING_PENDING_KINDS",
]

MemberId = Union[str, int]

PARTY_SIZE = 6
FRONT_SLOTS = (1, 2, 3)
REAR_SLOTS = (4, 5, 6)
ALL_SLOTS = FRONT_SLOTS + REAR_SLOTS

ALLOWED_SCENES = frozenset({"battle_attack_marker", "target_selection", "master_menu"})

ALLOWED_COMMITTED_KINDS = frozenset(
    {"skill", "sl_skill", "inspect_cards", "back_from_cards", "swap", "bound_pre_observation"}
)

# ``None`` (no pending operation) is also allowed; it is handled separately.
ALLOWED_PENDING_KINDS = frozenset(
    {"skill", "sl_skill", "inspect_cards", "back_from_cards", "attack"}
)

# Known formation-changing pending effects.  These are rejected with a
# dedicated message; any other value outside the allow-list is rejected as
# unknown.  Both cases raise ValueError.
FORMATION_CHANGING_PENDING_KINDS = frozenset(
    {"swap", "order_change", "member_change", "formation_change"}
)


# ---------------------------------------------------------------------------
# Validation helpers
# ---------------------------------------------------------------------------

def _is_strict_int(value: Any) -> bool:
    """True only for native ``int`` (``bool`` and int subclasses excluded)."""
    return type(value) is int


def _check_member_id(member: Any, where: str) -> None:
    if type(member) is str:
        if not member:
            raise ValueError(f"{where}: member id must be a non-empty string")
        return
    if _is_strict_int(member):
        return
    raise ValueError(f"{where}: invalid member id {member!r}")


def _check_slot(slot: Any, where: str) -> None:
    if not _is_strict_int(slot):
        raise ValueError(f"{where}: slot must be a native int, got {slot!r}")
    if slot not in ALL_SLOTS:
        raise ValueError(f"{where}: slot {slot!r} outside 1..{PARTY_SIZE}")


def _check_appearance(value: Any, where: str) -> None:
    if not _is_strict_int(value):
        raise ValueError(f"{where}: appearance must be a native int, got {value!r}")
    if value <= 0:
        raise ValueError(f"{where}: appearance must be positive, got {value!r}")


def _check_scene(scene: Any) -> None:
    if type(scene) is not str or scene not in ALLOWED_SCENES:
        raise ValueError(f"scene {scene!r} is not an allowed continuity scene")


def _check_committed_kind(committed_kind: Any) -> None:
    if type(committed_kind) is not str or committed_kind not in ALLOWED_COMMITTED_KINDS:
        raise ValueError(f"committed_kind {committed_kind!r} is not allowed")


def _check_pending_kind(pending_kind: Any) -> None:
    if pending_kind is None:
        return
    if type(pending_kind) is not str:
        raise ValueError(f"pending_kind {pending_kind!r} is not a valid kind")
    if pending_kind in ALLOWED_PENDING_KINDS:
        return
    if pending_kind in FORMATION_CHANGING_PENDING_KINDS:
        raise ValueError(
            f"pending_kind {pending_kind!r} changes formation; "
            "use the full-six proof path"
        )
    raise ValueError(f"pending_kind {pending_kind!r} is unknown")


def _validate_prior_slots(prior_slots: Any) -> Dict[MemberId, int]:
    if not isinstance(prior_slots, Mapping):
        raise ValueError("prior_slots must be a mapping of member -> slot")
    if len(prior_slots) != PARTY_SIZE:
        raise ValueError(
            f"prior_slots must contain exactly {PARTY_SIZE} members, "
            f"got {len(prior_slots)}"
        )
    seen_slots = set()
    for member, slot in prior_slots.items():
        _check_member_id(member, "prior_slots")
        _check_slot(slot, f"prior_slots[{member!r}]")
        if slot in seen_slots:
            raise ValueError(f"prior_slots: slot {slot} assigned more than once")
        seen_slots.add(slot)
    if seen_slots != set(ALL_SLOTS):
        raise ValueError("prior_slots must cover slots 1..6 exactly")
    return {member: prior_slots[member] for member in prior_slots}


def _validate_roster(roster: Any, members: frozenset) -> Dict[MemberId, int]:
    if (
        not isinstance(roster, Sequence)
        or isinstance(roster, (str, bytes, bytearray))
    ):
        raise ValueError("roster must be a sequence of member records")
    appearance_by_member: Dict[MemberId, int] = {}
    member_by_appearance: Dict[int, MemberId] = {}
    for index, record in enumerate(roster):
        where = f"roster[{index}]"
        if not isinstance(record, Mapping):
            raise ValueError(f"{where}: record must be a mapping")
        if "party_member_id" not in record:
            raise ValueError(f"{where}: missing party_member_id")
        member = record["party_member_id"]
        _check_member_id(member, where)
        data_ref = record.get("data_ref")
        if not isinstance(data_ref, Mapping):
            raise ValueError(f"{where}: data_ref must be a mapping")
        if "svt_id" not in data_ref:
            raise ValueError(f"{where}: data_ref missing svt_id")
        appearance = data_ref["svt_id"]
        _check_appearance(appearance, f"{where}.data_ref.svt_id")
        if member in appearance_by_member:
            raise ValueError(f"{where}: duplicate party_member_id {member!r}")
        if appearance in member_by_appearance:
            raise ValueError(
                f"{where}: appearance {appearance} shared by members "
                f"{member_by_appearance[appearance]!r} and {member!r}; "
                "portrait identity is ambiguous"
            )
        appearance_by_member[member] = appearance
        member_by_appearance[appearance] = member
    if frozenset(appearance_by_member) != members:
        raise ValueError("roster members do not match prior_slots members")
    return appearance_by_member


def _validate_visible_slots(visible_slots: Any) -> Dict[int, Optional[int]]:
    if not isinstance(visible_slots, Mapping):
        raise ValueError("visible_slots must be a mapping of slot -> appearance")
    result: Dict[int, Optional[int]] = {}
    for slot, value in visible_slots.items():
        _check_slot(slot, "visible_slots")
        if value is not None:
            _check_appearance(value, f"visible_slots[{slot}]")
        result[slot] = value
    return result


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def hold_party(
    prior_slots: Mapping,
    roster: Sequence,
    visible_slots: Mapping,
    *,
    committed_kind: str,
    pending_kind: Optional[str],
    scene: str,
) -> dict:
    """Carry a verified six-member slot map across a non-formation operation.

    Returns a new dict::

        {
            "party_slots": {member: slot, ...},      # copy of prior_slots
            "current_pixels": False,
            "observed_front": {member: slot, ...},   # the 3 observed fronts
            "unknown_rear_slots": [slot, ...],       # rear slots not seen
        }

    ``party_slots`` and ``observed_front`` are ordered by slot and
    ``unknown_rear_slots`` is sorted ascending, so the output is
    deterministic regardless of input insertion order.

    Raises ValueError on any invalid input, disallowed scene/kind, missing or
    mismatched front portrait, mismatched visible rear portrait, or ambiguous
    (duplicate) roster appearances.
    """
    _check_scene(scene)
    _check_committed_kind(committed_kind)
    _check_pending_kind(pending_kind)

    slots = _validate_prior_slots(prior_slots)
    appearance_by_member = _validate_roster(roster, frozenset(slots))
    visible = _validate_visible_slots(visible_slots)

    occupant_by_slot = {slot: member for member, slot in slots.items()}

    observed_front: Dict[MemberId, int] = {}
    unknown_rear_slots: List[int] = []
    for slot in ALL_SLOTS:
        member = occupant_by_slot[slot]
        observed = visible.get(slot)
        if observed is None:
            if slot in FRONT_SLOTS:
                raise ValueError(
                    f"front slot {slot} has no visible portrait; "
                    "an unseen front is never synthesised"
                )
            unknown_rear_slots.append(slot)
            continue
        if observed != appearance_by_member[member]:
            position = "front" if slot in FRONT_SLOTS else "rear"
            raise ValueError(
                f"{position} slot {slot} portrait does not match the "
                f"verified occupant {member!r}"
            )
        if slot in FRONT_SLOTS:
            observed_front[member] = slot

    party_slots = {occupant_by_slot[slot]: slot for slot in ALL_SLOTS}
    return {
        "party_slots": party_slots,
        "current_pixels": False,
        "observed_front": observed_front,
        "unknown_rear_slots": unknown_rear_slots,
    }
