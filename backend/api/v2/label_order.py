"""The order of the kinds of a classification project: the order in which they were created.

A person sorts photos with number keys, and a number means a place in this order. An alphabetical order moves every
later key when somebody adds a kind, so a defect is stored under another name than the one the person pressed for.

The order is a table of the catalogue, written in the same commit as the photos and counts. A kind keeps its place
when its photos move and when it is renamed; a new kind goes to the end. A project from an earlier version keeps the
order its board showed until now: an update must not move a key either.
"""
import json

SCHEMA = "CREATE TABLE IF NOT EXISTS label_order(place INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE)"


def _listed(db, counted):
    """The kinds in ``counted`` in their order. An upload adds a kind to the counts without writing the table."""
    saved = ()
    if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='label_order'").fetchone():
        saved = [name for name, in db.execute("SELECT name FROM label_order ORDER BY place")]
    return list(dict.fromkeys([*(name for name in saved if name in counted), *counted]))


def keep(db, state, counts):
    """Called inside every catalogue commit, while the row of the last commit can still be read."""
    if "labels" not in counts:
        return
    row = db.execute("SELECT counts FROM meta").fetchone()
    names, order = counts["labels"], []
    before = _listed(db, json.loads(row[0]).get("labels") or {}) if row else []
    for name in before:
        if name not in names:
            for old, new in state.get("labelRenames") or ():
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
