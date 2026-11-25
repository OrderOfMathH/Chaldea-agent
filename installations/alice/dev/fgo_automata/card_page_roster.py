"""Pure validation of a card-page front view against prior verified party slots.

The ``party_slots`` mapping is prior evidence that was verified independently
before the card page opened. This module only checks that all the evidence is
consistent. It never fills in values, rewrites inputs, infers missing members
or swaps, and never treats the mapping as something observed right now.
"""
from collections.abc import Mapping, Sequence

KINDS = ("ally", "np_card")
PARTY_SIZES = (3, 6)
FRONT_SLOTS = (1, 2, 3)


def _is_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


def _check_member_id(mid):
    if mid is None or isinstance(mid, bool):
        raise ValueError(f"invalid member id {mid!r}")
    try:
        hash(mid)
    except TypeError:
        raise ValueError(f"unhashable member id {mid!r}") from None


def validate_card_page_roster(party_slots, roster, visible_front):
    """Return None if the evidence is consistent. Otherwise raise ValueError.

    party_slots: mapping member_id -> slot (strict int, covering exactly 1..N).
    roster: sequence of records like
        {"party_member_id": id, "data_ref": {"svt_id": appearance_id}}.
        The order of the records says nothing about slots.
    visible_front: sparse mapping (kind, slot) -> appearance id or None,
        with kind in KINDS and slot in 1..3. A None value or a missing key
        means unknown.
    """
    if not isinstance(party_slots, Mapping):
        raise ValueError("party_slots must be a mapping")
    n = len(party_slots)
    if n not in PARTY_SIZES:
        raise ValueError(f"party must have exactly 3 or 6 members, got {n}")
    for mid, slot in party_slots.items():
        _check_member_id(mid)
        if type(slot) is not int:
            raise ValueError(f"slot for member {mid!r} must be an int, got {slot!r}")
    if sorted(party_slots.values()) != list(range(1, n + 1)):
        raise ValueError(f"slots must cover exactly 1..{n} once each")

    if not isinstance(roster, Sequence) or isinstance(roster, (str, bytes, bytearray)):
        raise ValueError("roster must be a sequence of records")
    appearance = {}
    for rec in roster:
        if not isinstance(rec, Mapping):
            raise ValueError(f"roster record must be a mapping, got {rec!r}")
        mid = rec.get("party_member_id")
        _check_member_id(mid)
        if mid in appearance:
            raise ValueError(f"duplicate roster member {mid!r}")
        ref = rec.get("data_ref")
        if not isinstance(ref, Mapping) or not _is_int(ref.get("svt_id")):
            raise ValueError(f"roster member {mid!r} has no valid data_ref.svt_id")
        appearance[mid] = ref["svt_id"]
    if len(appearance) not in PARTY_SIZES:
        raise ValueError(f"roster must have exactly 3 or 6 members, got {len(appearance)}")
    if set(appearance) != set(party_slots):
        raise ValueError("roster members differ from party_slots members")

    if not isinstance(visible_front, Mapping):
        raise ValueError("visible_front must be a mapping")
    checks = []
    for key, seen in visible_front.items():
        if not (isinstance(key, tuple) and len(key) == 2 and isinstance(key[0], str)
                and key[0] in KINDS and type(key[1]) is int and key[1] in FRONT_SLOTS):
            raise ValueError(f"invalid visible_front key {key!r}")
        if seen is not None and not _is_int(seen):
            raise ValueError(f"invalid visible appearance id {seen!r} at {key!r}")
        checks.append((key, seen))

    member_at = {slot: mid for mid, slot in party_slots.items()}
    for (kind, slot), seen in checks:
        if seen is None:
            continue  # unknown, never filled in
        mid = member_at[slot]
        if seen != appearance[mid]:
            raise ValueError(
                f"{kind} slot {slot} shows appearance {seen}, but member {mid!r} "
                f"in that slot has appearance {appearance[mid]}")
    return None
