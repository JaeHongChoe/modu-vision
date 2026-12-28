"""Which folder a copy of an inspected photo belongs in: the one decision behind the sorted copy a person asks
for and the live copy of a watch. Whoever picks up the pass folder treats every file there as good, so a photo
goes there only while a decision made now on the same facts would be a pass.

``copy_verdict`` takes the folder that the photo's stored result says and answers the one its copy goes to. A pass is
asked every condition of ``pass_stops.CONDITIONS``, the one list of every way a pass leaves; the first that objects
sends the copy to the re-check folder and names its reason. A copy has no condition of its own."""
from __future__ import annotations

from dataclasses import dataclass

from . import pass_stops, photo_history, review_claims, store

PASS, REVIEW = "합격", "재검"


@dataclass(frozen=True)
class Moment:
    """What the conditions read besides the photo itself, taken at one moment (``moment``)."""
    run: str              # the inspection
    recipe: dict          # what it ran with (``inspection.photo_recipe``)
    state: dict | None    # the project's settings as they are now; None: there is no project to ask, and no pass
    waiting: frozenset    # the photos whose pass waits for its second person
    stops: pass_stops.Stops | None
    unread: frozenset = frozenset()   # the photos with an action nobody can read (``photo_history.unreadable``)


def moment(db, project, run_id, recipe, *, ledger, photo_ids=None, gate=None):
    """``ledger``: a connection with the decision ledger attached (``db`` itself, when it has it reserved).
    ``photo_ids``: only these photos will be asked about (None: any photo of the inspection). ``gate``: the open store
    of the drift watch, at the last check before the copy is published (``pass_stops.Stops``)."""
    state = store.metadata(project)[0] if project is not None else None
    waiting = (review_claims.unconfirmed_passes(db, state, run_id, photo_ids)
               if state is not None and recipe.get("mode") != "sorting" else ())
    return Moment(run=run_id, recipe=recipe, state=state, waiting=frozenset(waiting),
                  unread=frozenset(photo_history.unreadable(db, photo_ids)),
                  stops=pass_stops.Stops(project, state, ledger, gate) if state is not None else None)


def copy_verdict(label, item, facts, now):
    """``(label, reason)``: the folder the copy goes to, and why it is not the one the result says (None: it is).
    ``label`` is the folder of the stored result, ``item`` the photo with its result (``inspection.checked_result``),
    ``facts`` its evidence (``sourceRun``, ``pixels``). Only a pass of a pass/fail inspection is ever changed."""
    if label != PASS or now.recipe.get("mode") == "sorting":
        return label, None
    reason = (pass_stops.UNREADABLE if now.state is None   # what cannot be asked is not "nothing in the way"
              else pass_stops.UNMATCHED if item["id"] in now.unread
              else now.stops.photo(now.recipe, item, facts, now.run, waiting=item["id"] in now.waiting))
    return pass_stops.current(label, reason), reason
