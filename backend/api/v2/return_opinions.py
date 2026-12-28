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


def stands(record, state, photo=None):
    """None means the history could not be read. A line record has only its ledger row."""
    try:
        if photo is not None and record.get("source") != "api":
            path, run, pid = photo
            with closing(sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True)) as db:
                tables = {row[0] for row in db.execute("select name from sqlite_master where type='table'")}
                if "photos" in tables:
                    from . import stored_values

                    return in_inspection(db, run, pid, state, stored_values.run_spec(db), tables)
        return opinions.defect_opinion_stands(record, state)
    except (KeyError, ValueError, TypeError, AttributeError, IndexError, sqlite3.Error, OSError):
        return None
