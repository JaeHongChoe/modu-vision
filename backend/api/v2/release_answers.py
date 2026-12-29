"""What no answer of the server says while this release opens no automatic pass (``release_gate.automatic_pass``).

An answer never tells how much evidence is still missing, when it will be enough, or what would follow once automatic pass
were open: this release does not open it, so each of them is a promise that nobody keeps
(docs/rebuild/design-release-locks-2026-12-23.md, section 4). The confirmed and the missed defects, and how many photos a
person has to confirm each day, are facts and stay.

``public`` is the one function that empties such values, also in policies and sample assignments that an earlier release
stored. It is called where a value leaves the server. What is stored and what the server computes for itself keep them.
A field that may be missing is None or an empty list, a number that has to stand somewhere is None, and ``notShown`` beside
it says why."""
from __future__ import annotations

import re
from typing import Literal

from backend import release_gate

NotShown = Literal["automatic_pass_not_offered"]
"""The code of the release lock, beside the values that it keeps empty. Its sentence is in ``GET /capabilities``."""
FIELD = "notShown"
NEEDED = "additionalZeroMissDefectsNeeded"
CARRIERS = ("policy", "validationPolicy", "fieldAssignment", "passCriterion", "reentryEvidence")
"""The fields of a photo, a record or an inspection that hold a policy, a criterion or a sample assignment."""
_SHORT = ("too_few", "validation_only")   # reasons of ``designation.certification`` whose sentence names the number needed
_REQUIRED = re.compile(r"(?:이며)? 최소 [\d,]+(?:장|건)이 필요합니다\.| \(최소 [\d,]+장\)")   # the second: of earlier releases
_UNTIL = re.compile(r"\s*[^.]*(?:사진으로 채웁니다|모인 뒤 (?:다시|새로) 학습[^.]*)\.")


def closed():
    """Does this release open no automatic pass? Whoever builds an answer with such a value asks here."""
    return not release_gate.automatic_pass()


def said(opened, instead):
    """``opened``: a sentence that names a way to automatic pass. ``instead``: what is said of it while there is none."""
    return instead if closed() else opened


def without_minimum(notice):
    """The sentence about too few independent test defects without how many are needed and how they come together. It is
    kept with a designation, so it is read here and not only written differently from now on."""
    if not isinstance(notice, str):
        return notice
    return _UNTIL.sub("", _REQUIRED.sub(lambda found: "입니다." if found[0].startswith("이며") else "", notice)).strip()


def public(value):
    """``value`` as it may leave the server: a gate, a policy, a sample assignment, a pass criterion or anything that holds
    one, of today or stored by an earlier release. The same object when nothing in it has to go; never changed in place."""
    return _emptied(value) if closed() else value


def record(item):
    """A photo, a line record or an inspection as it may leave the server. Only what can hold such a value is looked at:
    the outlines of a photo have thousands of points."""
    if not closed():
        return item
    out = {key: new for key in CARRIERS if key in item and (new := _emptied(item[key])) is not item[key]}
    return {**item, **out} if out else item


def _emptied(value):
    if isinstance(value, list):
        rows = [_emptied(row) for row in value]
        return rows if any(new is not old for new, old in zip(rows, value)) else value
    if not isinstance(value, dict):
        return value
    out = {}
    for key, inner in value.items():
        if (new := _emptied(inner)) is not inner:
            out[key] = new
    if NEEDED in value:
        out.update({NEEDED: None, FIELD: release_gate.AUTOMATIC_PASS_CODE})
    if value.get("reason") in _SHORT and (notice := without_minimum(value.get("notice"))) != value.get("notice"):
        out["notice"] = notice
    return {**value, **out} if out else value
