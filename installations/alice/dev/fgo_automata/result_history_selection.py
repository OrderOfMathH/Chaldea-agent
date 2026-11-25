"""Metadata-only candidate selection for result-history journals.

This is a cheap filter that runs before any expensive per-frame file checks
(hashing, clock, lifecycle and generation checks). It looks only at row
header metadata (``context``, ``operation_id``, ``frame_id`` and
``captured_ms``). It never touches any other row data, and it does no I/O.

The authoritative caller checks the current owner before it passes rows in.
Afterwards it revalidates every selected record: original SHA, clock,
lifecycle/state and current generation. It also appends the current frame
from a fresh admitted read and decides what to do when the pre-frame is
missing. So this helper does not fill those roles. It only drops rows that
metadata alone proves irrelevant, and it rejects relevant rows that are
malformed or ambiguous. It never relaxes validation.

Selection rules (only rows whose ``context`` exactly matches all five scope
keys are relevant; every other row is dropped based on header metadata alone):

* The row whose ``frame_id`` equals ``current_frame_id`` is always left out.
* The row whose ``frame_id`` equals ``first_frame_id`` (the original
  pre-attack frame) is kept even if its operation id differs or it was
  captured before the return. It still needs a valid capture time. If two
  rows claim this frame, a ``ValueError`` is raised.
* Any other row is kept only when its ``operation_id`` matches and its
  ``captured_ms`` is a finite int/float strictly greater than ``returned_ms``.
  If such a row has a missing or invalid capture time, a ``ValueError`` is
  raised.
* If two relevant rows (pre-frame or same operation) share a ``frame_id``,
  a ``ValueError`` is raised.

Rows come back as the original objects, in their original order. Kept rows
that are not monotonic are left as they are, so the authoritative timeline
can reject them.

A match means the type and the value are both equal. So ``True`` does not
match ``1``, and ``3.0`` does not match ``3``.
"""

from __future__ import annotations

import math
import re
from typing import Any

__all__ = ["SCOPE_KEYS", "select_result_candidates"]

SCOPE_KEYS = ("session_id", "plan_sha256", "quest_attempt_id", "wave", "turn")

_SHA256_RE = re.compile(r"[0-9a-f]{64}")
_MISSING: Any = object()


def _is_nonempty_str(value: Any) -> bool:
    return type(value) is str and value != ""


def _is_time(value: Any) -> bool:
    """True for a finite plain int or float. bool and other types are rejected."""
    if type(value) is int:
        return True
    if type(value) is float:
        return math.isfinite(value)
    return False


def _same(actual: Any, expected: Any) -> bool:
    """Exact match: identical type, then equal value (checks the type first)."""
    return type(actual) is type(expected) and actual == expected


def _is_nonneg_int(value: Any) -> bool:
    return type(value) is int and value >= 0


def _validate_scope(scope: Any) -> tuple[tuple[str, Any], ...]:
    if scope is _MISSING:
        raise ValueError("scope is required")
    if not isinstance(scope, dict):
        raise ValueError("scope must be a dict")
    keys = set(scope)
    missing = [k for k in SCOPE_KEYS if k not in keys]
    extra = sorted(repr(k) for k in keys if k not in SCOPE_KEYS)
    if missing or extra:
        raise ValueError(f"scope must have exactly {SCOPE_KEYS}; missing={missing} extra={extra}")
    if not _is_nonempty_str(scope["session_id"]):
        raise ValueError("scope.session_id must be a non-empty str")
    plan = scope["plan_sha256"]
    if type(plan) is not str or not _SHA256_RE.fullmatch(plan):
        raise ValueError("scope.plan_sha256 must be 64 lowercase hex characters")
    if not _is_nonempty_str(scope["quest_attempt_id"]):
        raise ValueError("scope.quest_attempt_id must be a non-empty str")
    if not _is_nonneg_int(scope["wave"]):
        raise ValueError("scope.wave must be a non-negative int")
    if not _is_nonneg_int(scope["turn"]):
        raise ValueError("scope.turn must be a non-negative int")
    return tuple((key, scope[key]) for key in SCOPE_KEYS)


def _scope_matches(context: Any, expected: tuple[tuple[str, Any], ...]) -> bool:
    if not isinstance(context, dict):
        return False
    for key, value in expected:
        if key not in context or not _same(context[key], value):
            return False
    return True


def select_result_candidates(
    rows: Any = _MISSING,
    *,
    operation_id: Any = _MISSING,
    returned_ms: Any = _MISSING,
    first_frame_id: Any = _MISSING,
    current_frame_id: Any = _MISSING,
    scope: Any = _MISSING,
) -> list:
    """Return the original candidate rows, in their original order.

    Every argument is required. A missing or invalid argument raises
    ``ValueError``. ``rows`` must be a list or tuple of dicts. The function
    never mutates, copies, sorts or reorders rows.
    """
    if rows is _MISSING:
        raise ValueError("rows is required")
    if not isinstance(rows, (list, tuple)):
        raise ValueError("rows must be a list or tuple of dicts")
    if not _is_nonempty_str(operation_id):
        raise ValueError("operation_id must be a non-empty str")
    if not _is_time(returned_ms):
        raise ValueError("returned_ms must be a finite int or float")
    if not _is_nonempty_str(first_frame_id):
        raise ValueError("first_frame_id must be a non-empty str")
    if not _is_nonempty_str(current_frame_id):
        raise ValueError("current_frame_id must be a non-empty str")
    if first_frame_id == current_frame_id:
        raise ValueError("first_frame_id and current_frame_id must differ")
    expected = _validate_scope(scope)

    selected: list = []
    seen_ids: set[str] = set()
    pre_index: int | None = None

    for index, row in enumerate(rows):
        if not isinstance(row, dict):
            raise ValueError(f"row {index} is not a dict")
        # Header-only discard: a scope mismatch means the row is irrelevant.
        if not _scope_matches(row.get("context"), expected):
            continue
        frame_id = row.get("frame_id")
        if _same(frame_id, current_frame_id):
            continue  # caller appends it from a fresh admitted read
        is_pre = _same(frame_id, first_frame_id)
        if not is_pre and not _same(row.get("operation_id"), operation_id):
            continue  # same scope but another operation: irrelevant
        if not _is_nonempty_str(frame_id):
            raise ValueError(f"row {index}: relevant row has missing/invalid frame_id")
        captured = row.get("captured_ms", _MISSING)
        if not _is_time(captured):
            raise ValueError(f"row {index} ({frame_id!r}): missing/invalid captured_ms")
        if is_pre and pre_index is not None:
            raise ValueError(
                f"rows {pre_index} and {index} both claim pre-frame {frame_id!r}"
            )
        if frame_id in seen_ids:
            raise ValueError(f"row {index}: duplicate relevant frame_id {frame_id!r}")
        seen_ids.add(frame_id)
        if is_pre:
            pre_index = index
            selected.append(row)
        elif captured > returned_ms:
            selected.append(row)
    return selected
