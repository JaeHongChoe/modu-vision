"""Read a kept pass using the same history and second opinions as the inspection."""
from contextlib import closing
from pathlib import Path
import sqlite3

from . import opinions


def in_inspection(db, run, pid, state, spec, tables=None):
    from . import inspection, inspection_evidence, photo_history

    details, whole = inspection_evidence.stored(db, pid)
    row = photo_history.row_of(db, pid)
    if not whole or row.get("verdict") is None:
        return None
    recipe = inspection.photo_recipe(db, spec, pid)
    history = photo_history.History(db, pid, row, details, recipe, tables=tables)
    if history.damaged:
        return None
    events = opinions.with_agreements(history.actions(), run, pid, state, recipe.get("trial"))
    return opinions.read(opinions.from_fold(events)).defect_counts


def _read(record, state, photo):
    """Whether a defect opinion stands, and whether the inspection itself supplied the answer."""
    if photo is not None and record.get("source") != "api":
        path, run, pid = photo
        with closing(sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True)) as db:
            tables = {row[0] for row in db.execute("select name from sqlite_master where type='table'")}
            if "photos" in tables:
                from . import stored_values

                return in_inspection(db, run, pid, state, stored_values.run_spec(db), tables), True
        # A receipt alone can identify a photo from before the source field. A damaged photos table never comes here.
        if "source" not in record:
            record = dict(record, source="run")
    return opinions.defect_opinion_stands(record, state), False


_UNREADABLE = (KeyError, ValueError, TypeError, AttributeError, IndexError, sqlite3.Error, OSError)


def stands(record, state, photo=None):
    """None means the history could not be read. A line record has only its ledger row."""
    try:
        return _read(record, state, photo)[0]
    except _UNREADABLE:
        return None


def copy_reason(record, state, defect, *, inspected):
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
    if inspected:
        from . import decision_records

        held = decision_records.pass_held(record, state)
        if held is not None:
            return "alone" if decision_records.SECOND_CHECK_PENDING in held else "unclear"
    return None


def withdrawal(record, state, photo=None):
    try:
        defect, inspected = _read(record, state, photo)
        return copy_reason(record, state, defect, inspected=inspected)
    except _UNREADABLE:
        return "unclear"
