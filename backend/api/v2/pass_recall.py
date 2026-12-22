"""Send a pass the drift watch no longer trusts to a person, through the photo's own decision history.

The one way in is an action of the server or of a manager in that history (``verdicts.RETURN``): what stands on the
photo is derived again, it waits in the review list, and every count follows. The model's result stays as it was.
Nothing here writes a verdict, and a photo a person has already decided is left alone.
"""
from datetime import datetime, timezone
import json

from . import decision_records, live_copies, photo_history, verdicts

HOLD, RECHECK = "drift_hold", "drift_recheck"


def send_back(project, db, root, pid, reason, actor=None, *, state, repeats=False):
    """Inside the run's write transaction (``decision_records.begin_run_write``), under the project lock.

    Returns whether an automatic pass (or, with ``repeats``, a repeated decision of pass) stopped being one."""
    from . import carried, inspection

    raw = db.execute("select decision,result from main.photos where id=?", (pid,)).fetchone()
    if raw is None or raw[1] is None:
        return False
    spec = json.loads(db.execute("select spec from main.run").fetchone()[0])
    recipe = inspection.photo_recipe(db, spec, pid)
    if recipe.get("trial") or recipe.get("mode") == "sorting":
        return False
    details = inspection.carry.read(db, pid)
    row = photo_history.row_of(db, pid)
    history = photo_history.History(db, pid, row, details, recipe)
    standing = history.derive()
    repeated = bool(standing["sourceRun"]) and standing["decision"] == "OK"
    if standing["needsReview"] or not (
            repeated and repeats or standing["decision"] is None and photo_history.model_verdict(row) == "OK"):
        return False
    previous = None
    if repeated:
        previous = dict(decision="OK", **{key: standing[key] for key in ("sourceRun", "sourcePhotoId", "sourceSorting")
                                          if standing.get(key) is not None})
    history.keep_frozen()
    history.carried_row()
    history.keep_base()
    revision = inspection.decision_revision(db, dict(id=pid)) + 1
    history.append(revision, "undo", raw[0], None, actor or "server", datetime.now(timezone.utc).isoformat(),
                   dict(kind=verdicts.RETURN, reason=reason, previous=previous, seq=carried.next_seq(db)))
    photo_history.write(db, pid, history.derive(), details)
    decision_records.run_record(db, root, project["id"], recipe, pid,
                                field_state=state if json.loads(raw[1]).get("fieldAssignment") else None)
    live_copies.take_back(project, db, root, pid, reason, actor)
    if repeated:
        db.execute("delete from mes.photo_copies where run=? and pid=?", (root.name, pid))
    return True
