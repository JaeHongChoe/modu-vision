"""Read a kept pass using the same history and second opinions as the inspection."""
from contextlib import closing
from pathlib import Path
import sqlite3

from . import opinions


def in_inspection(db, run, pid, state, spec, tables=None, *, for_copy=True):
    from . import inspection, inspection_evidence, photo_history

    details, whole = inspection_evidence.stored(db, pid)
    row = photo_history.row_of(db, pid)
    if not whole or row.get("verdict") is None:
        return None
    recipe = inspection.photo_recipe(db, spec, pid)
    history = photo_history.History(db, pid, row, details, recipe, tables=tables)
    if history.damaged:
        return None
    events = opinions.with_agreements(history.actions(), run, pid, state, recipe.get("trial"), recipe.get("mode") == "sorting")
    defect = opinions.read(opinions.from_fold(events)).defect_counts
    # A return of the decision can leave no standing defect, but still require a fresh judgement.
    if for_copy and not defect and history.derive()["needsReview"]:
        return None
    return defect


def _read(record, state, photo, *, for_copy=False):
    """Whether a defect opinion stands, or None for a copy whose own history needs review."""
    if photo is not None and record.get("source") != "api":
        path, run, pid = photo
        with closing(sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True)) as db:
            tables = {row[0] for row in db.execute("select name from sqlite_master where type='table'")}
            if "photos" in tables:
                from . import stored_values

                return in_inspection(db, run, pid, state, stored_values.run_spec(db), tables, for_copy=for_copy)
        # A receipt alone can identify a photo from before the source field. A damaged photos table never comes here.
        if "source" not in record:
            record = dict(record, source="run")
    if "source" not in record:
        return None   # nothing says which photo or part the record is about, so an answer about it may be missing here
    return opinions.defect_opinion_stands(record, state)


_UNREADABLE = (KeyError, ValueError, TypeError, AttributeError, IndexError, sqlite3.Error, OSError)


def stands(record, state, photo=None):
    """None means the history could not be read. A line record has only its ledger row."""
    try:
        return _read(record, state, photo)
    except _UNREADABLE:
        return None


def copy_reason(record, state, defect):
    """What holds a kept pass at the exits. An answered dispute can end a defect opinion without completing
    the two-person check. The inspection and its ledger must both support handing out the file."""
    if defect is None:
        return "unclear"
    if defect:
        return "defect"
    if record.get("source") != "api" and state.get("reviewResults"):
        # Even an undo with no standing human verdict can have an unmatched answer. In that case the ledger's
        # check of a person's pass does not apply, but the unexplained answer still bars the model's pass.
        since = opinions.good_since_unclear(record, state)
        if since is not None and len(since) < 2:
            return "unclear"
    from . import decision_records

    held = decision_records.pass_held(record, state)
    if held is not None:
        return "alone" if decision_records.SECOND_CHECK_PENDING in held else "unclear"
    return None


def withdrawal(record, state, photo=None):
    try:
        return copy_reason(record, state, _read(record, state, photo, for_copy=True))
    except _UNREADABLE:
        return "unclear"
