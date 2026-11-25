"""Narrow synchronous routing helper for six-person battle-card-page evidence.

The caller has already established scene == battle_cards and roster size == 6.
All proof checks live in ``read_open`` and ``read_inspect``; this module only
joins their results, so it does not repeat or replace any of those checks.
"""

from typing import Any, Callable, Dict, Optional, Tuple


class CardPageRouteError(ValueError):
    """Raised when the explicit inspect route does not match the open proof."""


def _exact(a: Any, b: Any) -> bool:
    return type(a) is type(b) and a == b


def join_six_card_page(
    operation_id: Optional[str],
    read_open: Callable[[], Dict[str, Any]],
    read_inspect: Optional[Callable[[str], Dict[str, Any]]],
) -> Tuple[Dict[str, Any], Optional[Dict[str, Any]]]:
    """Return ``(proof, inspect_report_or_None)``.

    ``read_open`` is called exactly once and any exception propagates.
    With ``operation_id is None`` the inspect bank is never read.
    Otherwise the explicit ID must equal ``proof["operation_id"]`` before
    ``read_inspect`` is called once, and the report's
    ``continuity.party_slots`` must equal ``proof["party_slots"]``.
    Both objects are returned as-is (no copies, no edits, no fallback).
    """
    proof = read_open()
    if operation_id is None:
        return proof, None
    if not _exact(operation_id, proof["operation_id"]):
        raise CardPageRouteError("inspect operation_id does not match open proof")
    if read_inspect is None:
        # The initial-only bank is inapplicable on later explicit inspections.
        return proof, None
    report = read_inspect(operation_id)
    if not _exact(report["continuity"]["party_slots"], proof["party_slots"]):
        raise CardPageRouteError("inspect party_slots do not match open proof")
    return proof, report
