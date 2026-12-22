"""Which folder a copy of an inspected photo belongs in: the one decision behind the sorted copy a person asks
for and the live copy of a watch. Whoever picks up the pass folder treats every file there as good, so a photo
goes there only while a decision made now on the same facts would be a pass.

``copy_verdict`` takes the folder that the photo's stored result says and answers the one its copy goes to. A
pass is asked every condition in ``CONDITIONS``; the first that objects sends the copy to the re-check folder
and names its reason. A further condition is one more function in that tuple, and what it reads of the project
one more field of ``Moment``: neither the callers nor their arguments change."""
from __future__ import annotations

from dataclasses import dataclass, field

from . import drift_watch, inspection_region, review_claims

PASS, REVIEW = "합격", "재검"
SECOND_CHECK_PENDING = "second_check_pending"


@dataclass(frozen=True)
class Moment:
    """What the conditions read besides the photo itself, taken at one moment (``moment``). Two equal moments
    give the same answer for the same photo: a copy that takes long compares them before it is published."""
    recipe: dict          # what the inspection ran with (``inspection.photo_recipe``)
    state: dict | None    # the project's settings as they are now; None: there is no project to ask, or see ``unreadable``
    waiting: frozenset    # the photos whose pass waits for its second person
    live: bool            # a watch's own copy; False: the sorted copy a person asked for
    unreadable: bool = False   # there is a project and its settings cannot be read: no pass is copied
    gate: object = field(default=None, compare=False)   # the drift watch's store, held for a commit (``drift_gate``)


def moment(db, project, run_id, recipe, *, live, photo_ids=None, gate=None):
    """``photo_ids``: only these photos will be asked about (None: any photo of the inspection)."""
    state = inspection_region.live(project) if project is not None else None
    waiting = (review_claims.unconfirmed_passes(db, state, run_id, photo_ids)
               if state is not None and recipe.get("mode") != "sorting" else ())
    return Moment(recipe=recipe, state=state, waiting=frozenset(waiting), live=live,
                  unreadable=project is not None and state is None, gate=gate)


def automatic(item, facts):
    """The pass is the model's own, or a decision repeated from an earlier inspection: nobody passed this photo."""
    return not item.get("decision") or bool(facts.get("sourceRun"))


def second_person(item, facts, now):
    return SECOND_CHECK_PENDING if item.get("decision") == "OK" and item["id"] in now.waiting else None


def drift(item, facts, now):
    """Asked with what was read when the photo arrived (``driftSeen``); a photo without it is not passed on."""
    if not automatic(item, facts):
        return None
    model = now.recipe.get("modelId")
    reason = drift_watch.closed(now.state, model, drift_watch.input_of(now.recipe), item.get("driftSeen"), gate=now.gate)
    # A sorted copy holds passes that were given while the input was open. Whoever released the hold or designated the
    # model again has decided about them; a restore or another ledger has not.
    if reason == drift_watch.COLLECTING and not now.live and not drift_watch.restarted(now.state, model):
        return None
    return reason


def region(item, facts, now):
    """A pass judged under another inspection region than the one in force, or while something is hidden from the model."""
    return inspection_region.outlived_pass(item, facts, now.state, now.recipe.get("mode"))


# Each: (item, facts, now) -> the reason why this pass is not copied as one, or None. ``item`` is the photo with its
# result (``inspection.checked_result``), ``facts`` its evidence (at least ``sourceRun``), ``now`` the ``Moment``.
CONDITIONS = (second_person, region, drift)


def copy_verdict(label, item, facts, now):
    """``(label, reason)``: the folder the copy goes to, and why it is not the one the result says (None: it is).
    ``label`` is the folder of the stored result. Only a pass of a pass/fail inspection is ever changed."""
    if label != PASS or now.recipe.get("mode") == "sorting":
        return label, None
    if now.unreadable:
        return REVIEW, inspection_region.UNREADABLE_REASON
    if now.state is None:
        return label, None
    reason = next((found for condition in CONDITIONS if (found := condition(item, facts, now))), None)
    return (REVIEW, reason) if reason else (label, None)
