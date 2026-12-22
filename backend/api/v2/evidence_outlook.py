"""What it takes to open automatic pass, in numbers a person can plan with. Display only.

Nothing here decides a verdict, reads a file or feeds the gate. ``None`` means "not known" and is shown as such:
every missing, zero or impossible input gives ``None``, never a number.

No result is a bare number. Each says what it ``counts`` and what it ``assumes``; ``shown()`` hands a caller all of it
together, so that a number does not reach a screen without its conditions.

* ``needed_defects``: asks the gate's own function, ``sequential_gate.needed``, which ``field_evidence.permission``
  calls. There is no second formula here.
* ``parts_to_inspect``: how many parts pass by until that many defective ones have been met.
* ``field_count``: the defects the product counts as field evidence, or None where it counts none (no pass line).
* ``grouping``: confirmed photos, the parts they were joined into, and that field count, never merged into one.

The design that says where each number appears: docs/rebuild/design-recheck-guidance-2026-12-22.md.
"""
from __future__ import annotations

import math
from collections import Counter
from dataclasses import asdict, dataclass

from . import store
from .sequential_gate import needed
from .verdict import NO_VALID_CUTOFF

STRICTEST_TARGET = .001
"""The strictest target the project settings accept (routes.py). The loosest is ``store.DEFAULT_MISS_RATE_TARGET``."""
MOST = 10_000_000
"""More confirmed parts or photos than this is an input error, not a plan."""
RAREST = 1e-9
"""Below one counted defect in a billion parts the answer is not a plan either."""


@dataclass(frozen=True, kw_only=True)
class Result:
    counts: str
    """What the number is a number of."""
    assumes: tuple[str, ...]
    """What has to hold for it. A screen words each code; it may not drop one."""

    def __post_init__(self):
        if not self.counts or not self.assumes:
            raise ValueError("a number needs what it counts and what it assumes")

    def shown(self):
        return asdict(self)


@dataclass(frozen=True, kw_only=True)
class Needed(Result):
    defects: int
    counts: str = "defective_parts_confirmed_in_all"
    assumes: tuple[str, ...] = ("minimum_of_this_sequential_method", "separate_parts", "no_further_miss")


@dataclass(frozen=True, kw_only=True)
class Share(Result):
    value: float
    low: float
    high: float
    counts: str = "share_of_parts_on_record"
    assumes: tuple[str, ...] = ("separate_parts", "same_chance_for_every_part")


@dataclass(frozen=True, kw_only=True)
class Parts(Result):
    expected: int
    low: int
    high: int
    counts: str = "parts_passing_inspection"
    """Not the parts a person confirms, and not a date."""
    assumes: tuple[str, ...] = ("fixed_defect_rate", "fixed_confirmed_share", "separate_parts", "no_exclusion",
                                "no_duplicate", "no_miss")


@dataclass(frozen=True, kw_only=True)
class Grouping(Result):
    photos: int
    """Photos a person confirmed as defective."""
    parts: int
    """Parts after photos of the same number, the same file or a like look were joined."""
    largest: int
    """Confirmed defect photos in the part that holds the most of them. Good photos in it are not counted here."""
    field: int | None
    """Defects the product counts as field evidence after exclusions, stops and open reviews. None: not known."""
    counts: str = "photos_then_joined_parts_then_field_evidence"
    assumes: tuple[str, ...] = ("like_photos_without_a_number_are_one_part", "a_number_is_the_real_part_number")


def _count(value):
    return type(value) is int and 0 <= value <= MOST


def _share(value):
    """A share as a ``Share``, or None. A plain number is taken as exactly known."""
    if type(value) in (int, float):
        value = Share(value=value, low=value, high=value)
    if not isinstance(value, Share) or not all(
            type(v) in (int, float) and 0 < v <= 1 for v in (value.value, value.low, value.high)):
        return None
    return value if value.low <= value.value <= value.high else None


def needed_defects(target, misses=0):
    """Defective parts to confirm in all, the missed ones included, before the bound meets ``target``."""
    if type(target) is not float or not STRICTEST_TARGET <= target <= store.DEFAULT_MISS_RATE_TARGET or not _count(misses):
        return None
    return Needed(defects=misses + needed(misses, misses, target))


def observed(count, total):
    """The share ``count`` of ``total`` with its exact 95% interval. None when nothing was found: no rate is known."""
    if not _count(count) or not _count(total) or not 0 < count <= total:
        return None
    from .calibration import interval95
    low, high = interval95(count, total)
    return Share(value=count / total, low=low, high=high)


def parts_to_inspect(defects, defect_rate, confirmed_share):
    """Parts that pass by until ``defects`` more defective parts have been met and confirmed.

    ``defect_rate``: share of inspected parts that are defective. ``confirmed_share``: share of those defects a person
    confirms; 1 when automatic rejects are confirmed too, less when only re-checks are. Each is a number or the result
    of ``observed``. A rate observed as counted defective parts per inspected part already holds both: pass 1 then.

    ``low`` and ``high`` join the uncertainty of the two shares with the chance in which part is defective (2.5% on
    either side). They are taken at the far ends together, so the range is wide on purpose; do not call it a 95% range.
    """
    rate, share = _share(defect_rate), _share(confirmed_share)
    if not _count(defects) or not defects or rate is None or share is None or rate.low * share.low < RAREST:
        return None
    from scipy.stats import nbinom

    def inspected(tail, p):
        return defects + int(nbinom.ppf(tail, defects, p))
    return Parts(expected=math.ceil(defects / (rate.value * share.value) - 1e-9),
                 low=inspected(.025, rate.high * share.high), high=inspected(.975, rate.low * share.low))


def field_count(gate):
    """Defects the product counts as field evidence, from the facts ``routes._field_policy`` returns.

    A model without a pass line counts no field evidence at all, yet its facts carry ``independentDefects``: the
    defects of the validation photos. Only facts that went through ``field_evidence.apply`` hold a field count."""
    if not isinstance(gate, dict) or gate.get("reason") in NO_VALID_CUTOFF or not gate.get("fieldConfig"):
        return None
    count = gate.get("independentDefects") if "fieldEvidence" in gate else None
    return count if _count(count) else None


def grouping(confirmed, field=None):
    """Confirmed defect photos next to the parts they were joined into and the field evidence they became.

    ``confirmed``: (photo, part key) for each photo. ``field``: the product's own count (``field_count``). It is never
    worked out from the parts: a stopped project joined 250 photos into 201 parts and counted 7.

    A photo given twice is one photo. A photo without a part key, or with two, means the caller does not know how the
    photos were joined, so the answer is not known either."""
    if confirmed is None:
        return None
    part_of = {}
    for photo, part in confirmed:
        if not all(isinstance(name, str) and name.strip() for name in (photo, part)) or part_of.setdefault(photo, part) != part:
            return None
    sizes = Counter(part_of.values())
    if not sizes:
        return None
    return Grouping(photos=len(part_of), parts=len(sizes), largest=max(sizes.values()), field=field if _count(field) else None)
