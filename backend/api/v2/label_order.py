"""The order of the kinds of a classification project: the order in which they were created.

A person sorts photos with number keys, and a number means a place in this order. An alphabetical order moves every
later key when somebody adds a kind, so a defect is stored under another name than the one the person pressed for.

The order is a table of the catalogue, written in the same commit as the photos and counts. A kind keeps its place
when its photos move and when it is renamed; a new kind goes to the end. A project from an earlier version keeps the
order its board showed until now: an update must not move a key either. That order is written once, as a step of the
catalogue's upgrade (``photo_pages.repair``): every connection passes it before it reads or writes anything.
"""
import json
import re

SCHEMA = "CREATE TABLE IF NOT EXISTS label_order(place INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE)"


def _saved(db):
    return db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='label_order'").fetchone() is not None


def shown_before(counted):
    """The kinds as the board of an earlier version showed them. It walked an object of the browser, which gives the names
    that are an index of an array first, by their value: digits only, no zero in front, below 2^32 - 1. All other names
    follow as they are stored."""
    index = [name for name in counted if re.fullmatch("0|[1-9][0-9]{0,9}", name) and int(name) < 2**32 - 1]
    return list(dict.fromkeys([*sorted(index, key=int), *counted]))


def ready(db):
    """Whether the order is written, or the project has no kinds of photos. A project of this version has it from its
    first commit on."""
    return _saved(db) or not db.execute("SELECT 1 FROM meta WHERE json_type(counts,'$.labels')='object'").fetchone()


def make(db):
    """Write the order that the board of the earlier version showed."""
    names = shown_before(json.loads(db.execute("SELECT counts FROM meta").fetchone()[0])["labels"])
    db.execute(SCHEMA)
    db.executemany("INSERT INTO label_order VALUES(?,?)", enumerate(names))


def _listed(db, counted):
    """The kinds in ``counted`` in their order. An upload adds a kind to the counts without writing the table."""
    if not _saved(db):
        return shown_before(counted)
    saved = [name for name, in db.execute("SELECT name FROM label_order ORDER BY place")]
    return list(dict.fromkeys([*(name for name in saved if name in counted), *counted]))


def keep(db, state, counts):
    """Called inside every catalogue commit, while the row of the last commit can still be read."""
    if "labels" not in counts:
        return
    row = db.execute("SELECT counts, json_array_length(body,'$.labelRenames') FROM meta").fetchone()
    names, order = counts["labels"], []
    # Only what this commit adds to the log happened to the kinds of the last commit. An earlier deletion or rename of the
    # same name was another kind's: a name can be used again.
    log = (state.get("labelRenames") or ())[row[1] or 0:] if row else ()
    # Without a row this is the catalogue of a project whose version had none: it has kinds, and a new project has not yet.
    before = _listed(db, json.loads(row[0]).get("labels") or {}) if row else shown_before(names)
    for name in before:
        if name not in names:
            for old, new in log:
                if name == old:
                    name = new
                    if name is None:
                        break
        if name in names and name not in order:
            order.append(name)
    # Kinds that arrive in one commit: the ones created by name first, then folder names as the counts list them.
    order = list(dict.fromkeys([*order, *(name for name in state.get("labels", []) if name in names), *names]))
    db.execute(SCHEMA)
    if order != [name for name, in db.execute("SELECT name FROM label_order ORDER BY place")]:
        db.execute("DELETE FROM label_order")
        db.executemany("INSERT INTO label_order VALUES(?,?)", enumerate(order))


def view(db, project, counts):
    """The counts the board reads, with ``labelOrder``, the kinds in the order they were created, and
    ``importedLabels``, the number of photos per imported label that nobody has confirmed yet. The order is a list:
    in a browser the names "2" and "10" come first in every object, whatever the order in which they were sent."""
    if project["task"] != "classification":
        return counts
    imported = db.execute(
        """SELECT json_extract(body,'$.pendingLabel') AS name, count(*) FROM photos
           WHERE label IS NULL AND json_extract(body,'$.pendingLabel') IS NOT NULL
             AND coalesce(json_extract(body,'$.labelSource'),'')!='field'
           GROUP BY name ORDER BY count(*) DESC, name""")
    return dict(counts, labelOrder=_listed(db, counts.get("labels") or {}), importedLabels=dict(imported.fetchall()))
