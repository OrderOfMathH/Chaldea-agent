"""Producer-side consistency check for a proposed six-member party map after a swap.

This module is intentionally pure: it only reads its arguments, never mutates
them, never creates or returns observed evidence, never consumes a clock,
never advances a generation and never commits anything. Generation updates and
old entity invalidation belong to the original commit/rebind owners, which are
neither implemented nor simulated here.
"""

PARTY_SIZE = 6
EXPECTED_SLOTS = frozenset(range(1, PARTY_SIZE + 1))
FRONT_SLOTS = frozenset((1, 2, 3))
REAR_SLOTS = frozenset((4, 5, 6))


def _check_party_map(name, party):
    """Validate a six-member map of member ID -> strictly built-in int slot."""
    if not isinstance(party, dict):
        raise ValueError(f"{name} must be a dict")
    if len(party) != PARTY_SIZE:
        raise ValueError(
            f"{name} must contain exactly {PARTY_SIZE} members, got {len(party)}"
        )
    for member, slot in party.items():
        # Strictly built-in int: rejects bool, IntEnum and other int subclasses.
        if type(slot) is not int:
            raise ValueError(
                f"{name} slot for {member!r} must be a built-in int, "
                f"got {type(slot).__name__}"
            )
    slots = list(party.values())
    if len(set(slots)) != len(slots):
        raise ValueError(f"{name} contains duplicate slots")
    if set(slots) != EXPECTED_SLOTS:
        raise ValueError(f"{name} slots must be a permutation of 1..{PARTY_SIZE}")


def _is_member_of(member, party):
    try:
        return member in party
    except TypeError:
        return False


def validate_swap_party_change(before, observed, outgoing, incoming):
    """Check that ``observed`` differs from ``before`` only by swapping
    ``outgoing`` (front slot 1..3) with ``incoming`` (rear slot 4..6).

    Returns None on success; raises ValueError with a concise message on any
    mismatch. Arguments are only read, never modified.
    """
    _check_party_map("before", before)
    _check_party_map("observed", observed)

    if set(before) != set(observed):
        raise ValueError("before and observed must contain the same member IDs")

    if not _is_member_of(outgoing, before):
        raise ValueError("outgoing member is not in the party")
    if not _is_member_of(incoming, before):
        raise ValueError("incoming member is not in the party")
    if outgoing == incoming:
        raise ValueError("outgoing and incoming must be different members")

    out_slot = before[outgoing]
    in_slot = before[incoming]
    if out_slot not in FRONT_SLOTS:
        raise ValueError("outgoing member must be in slots 1..3 before the swap")
    if in_slot not in REAR_SLOTS:
        raise ValueError("incoming member must be in slots 4..6 before the swap")

    if observed[outgoing] != in_slot:
        raise ValueError("outgoing member did not move to the incoming slot")
    if observed[incoming] != out_slot:
        raise ValueError("incoming member did not move to the outgoing slot")

    for member, slot in before.items():
        if member == outgoing or member == incoming:
            continue
        if observed[member] != slot:
            raise ValueError(f"unexpected slot change for member {member!r}")

    return None
