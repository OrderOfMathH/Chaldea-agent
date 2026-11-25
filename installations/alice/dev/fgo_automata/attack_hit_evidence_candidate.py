"""Decide whether one returned physical card's attack was actually critical.

Pure, standard-library-only helper (Python 3.10). The caller has already bound
every sample to one original returned physical card (verified
attempt/generation, attack operation, normal-card ordinal, actor, current
frame and damage-model evidence). Entity binding, duration, Extra and same-Boss
first Break are handled elsewhere and are out of scope here.

Each sample is a mapping with these keys:

* ``observed_color``: ``"Q"``, ``"A"``, ``"B"`` or ``None`` (unknown)
* ``damage_class``: ``"critical"``, ``"normal"`` or ``None``
* ``critical_text``: ``True``, ``False`` or ``None``
* ``noncritical_positive``: ``True``, ``False`` or ``None``

Rules:

* A sample whose own fields contradict each other makes the card result
  ``None``. That covers both positive claims at once (``critical_text`` and
  ``noncritical_positive`` both ``True``) and text/class disagreement
  (``critical_text is True`` with ``"normal"`` damage, or
  ``noncritical_positive is True`` with ``"critical"`` damage). This applies
  whatever the sample's color is.
* A known color that differs from ``expected_color`` makes the card result
  ``None``.
* An unknown color cannot establish either outcome.
* A sample with the matching color supports ``True`` only when
  ``critical_text is True``, ``damage_class == "critical"`` and
  ``noncritical_positive is not True``.
* A sample with the matching color supports ``False`` only when
  ``noncritical_positive is True``, ``damage_class == "normal"`` and
  ``critical_text is not True``.
* A false or missing text flag, a predicted crit percentage, or absent damage
  never establishes a negative.
* Reliable samples pointing opposite ways make the card result ``None``.
* Unclassified samples with no contradiction cannot erase a reliable result.
* With no reliable aligned evidence, the result is ``None``.

Samples are only read. They are never changed, reordered or added to.
"""

from collections.abc import Mapping
from typing import Any, Iterable, Optional

__all__ = ["VALID_COLORS", "actual_critical_for_card"]

VALID_COLORS = frozenset({"Q", "A", "B"})

_CRITICAL = "critical"
_NORMAL = "normal"


def _is_valid_color(value: Any) -> bool:
    return isinstance(value, str) and value in VALID_COLORS


def _damage_is(sample: Mapping, expected: str) -> bool:
    damage = sample.get("damage_class")
    return isinstance(damage, str) and damage == expected


def _is_contradictory(sample: Mapping) -> bool:
    """Return True if one sample's own fields disagree with each other."""
    critical_text = sample.get("critical_text")
    noncritical_positive = sample.get("noncritical_positive")
    if critical_text is True and noncritical_positive is True:
        return True
    if critical_text is True and _damage_is(sample, _NORMAL):
        return True
    if noncritical_positive is True and _damage_is(sample, _CRITICAL):
        return True
    return False


def _sample_outcome(sample: Mapping) -> Optional[bool]:
    """Classify a matching-color, non-contradictory sample.

    Returns True or False for reliable evidence, or None if unclassified.
    """
    critical_text = sample.get("critical_text")
    noncritical_positive = sample.get("noncritical_positive")
    if (
        critical_text is True
        and _damage_is(sample, _CRITICAL)
        and noncritical_positive is not True
    ):
        return True
    if (
        noncritical_positive is True
        and _damage_is(sample, _NORMAL)
        and critical_text is not True
    ):
        return False
    return None


def actual_critical_for_card(
    expected_color: Any, samples: Optional[Iterable[Mapping]]
) -> Optional[bool]:
    """Return True, False or None for the card's actual critical result.

    ``expected_color`` is the color of the original returned card. ``samples``
    are the evidence rows the caller has already aligned to that card.
    """
    if not _is_valid_color(expected_color):
        return None
    if samples is None or isinstance(samples, (str, bytes, Mapping)):
        return None

    saw_true = False
    saw_false = False
    for sample in samples:
        if not isinstance(sample, Mapping):
            # Malformed rows carry no usable evidence and no contradiction.
            continue
        if _is_contradictory(sample):
            return None
        color = sample.get("observed_color")
        if not _is_valid_color(color):
            # Unknown color: cannot establish either outcome.
            continue
        if color != expected_color:
            # Known conflicting color: alignment is not trustworthy.
            return None
        outcome = _sample_outcome(sample)
        if outcome is True:
            saw_true = True
        elif outcome is False:
            saw_false = True

    if saw_true and saw_false:
        return None
    if saw_true:
        return True
    if saw_false:
        return False
    return None
