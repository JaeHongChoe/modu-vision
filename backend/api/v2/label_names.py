"""Whose name it was: the one place where the names of then become the labels of now.

Stored evaluations, models and kept records name classes as the labels were called at that time. ``labelRenames`` logs
what happened to the names since: ``[old, new]`` a rename, ``[name, None]`` a deletion, ``[None, name]`` a new label with
a name that was in use before. A name that such a record knows for one label is never given to another, so a name says
whose it was, and a rename alone changes no count, no miss and no verdict (R186)."""
import json
import sqlite3
from pathlib import Path

from . import store
from .errors import ApiV2Error

RESULTS = ("frozenResults", "evaluation", "evaluations", "comparisonScores", "resultSummary")
ONE = ("truth", "prediction", "label", "cls")
MANY = ("labels", "classes", "maskClasses", "perClass", "defectPixels")


def history(state):
    """The earlier names of every label, the latest first, and the labels that were deleted under their last name."""
    earlier, gone = {}, set()
    for old, new in state.get("labelRenames") or ():
        if new is None:
            gone.add(old)
            continue
        if old is None:
            names = earlier.pop(new, []) if new in gone else []  # The deleted label is back, with its names.
        else:
            names = [old, *earlier.pop(old, [])]
            earlier.pop(new, None)
            gone.discard(old)
        gone.discard(new)
        for others in earlier.values():
            if new in others:
                others.remove(new)
        earlier[new] = [name for name in names if name != new]
    return earlier, gone


def names_of(state, label):
    """The label with every earlier name of its own."""
    good = store.normal_label(state)
    aliases = state.get("normal_aliases") or [] if good and good == label else []
    return list(dict.fromkeys([label, *history(state)[0].get(label, []), *aliases]))


def present(state, name, labels=None):
    """A recorded class under its present name. Renames made before they were logged leave the old name."""
    if name in (store.all_labels(state) if labels is None else labels):
        return name
    if name in (state.get("normal_aliases") or []):
        return store.normal_label(state)
    return next((label for label, names in history(state)[0].items() if name in names), name)


def keep_aliases(state):
    """The good label is about to change: what only its own list says about its earlier names goes into the log."""
    good = store.normal_label(state)
    logged = history(state)[0].get(good, [])
    missing = [name for name in state.get("normal_aliases") or [] if name not in logged and name != good]
    if good and missing:
        chain = [*reversed(missing), (logged or [good])[-1]]
        state["labelRenames"] = [*map(list, zip(chain, chain[1:])), *(state.get("labelRenames") or [])]


def _named(value, found):
    if isinstance(value, dict):
        for key, item in value.items():
            if key in ONE and isinstance(item, str):
                found.add(item)
            elif key in MANY and isinstance(item, (dict, list)):
                found.update(name for name in item if isinstance(name, str))
            if isinstance(item, (dict, list)):
                _named(item, found)
    elif isinstance(value, list):
        for item in value:
            if isinstance(item, (dict, list)):
                _named(item, found)


def known(project, state, db=None):
    """Every name that a stored evaluation, a model or a kept record of the project uses for a class."""
    from . import photo_pages
    if db is None:
        with photo_pages.connection(project) as opened:
            return known(project, state, opened)
    found = set()
    for model, job in (state["jobs"] or photo_pages.records(db, "jobs")).items():
        _named([job.get(key) for key in RESULTS], found)
        try:
            _named(json.loads((Path(project["models_dir"]) / model / "model_meta.json").read_text(encoding="utf-8")), found)
        except (KeyError, OSError, ValueError):
            pass  # No model file, or one that no inspection can read either.
    for table in ("missed_truths", "label_requests", "excluded_photos"):
        try:
            rows = db.execute(f"SELECT CAST(body AS BLOB) FROM {table}").fetchall()
        except sqlite3.OperationalError:
            continue  # The project has no such record yet.
        for body, in rows:
            try:
                _named(json.loads(body), found)
            except (TypeError, ValueError):
                pass  # Its own reader names a record that cannot be interpreted.
    found.update((state.get("defectBook") or {}).get("classes") or ())
    return found


def refuse_other(project, state, names, label=None, db=None):
    """No label takes a name that was another's: ``label`` is the one being renamed, None is a new one. A label may take
    back its own earlier name. Where no history says whose a known name was, it was another's."""
    def keys(values):
        return {store.label_key(value) for value in values}

    own = keys(history(state)[1] if label is None else names_of(state, label))
    names = [name for name in names if store.label_key(name) not in own]
    if not names:
        return
    taken = keys([*(state.get("normal_aliases") or []), *known(project, state, db)])
    if name := next((name for name in names if store.label_key(name) in taken), None):
        raise ApiV2Error(409, "label_name_used", f"이 프로젝트에서 다른 이름표가 쓰던 이름입니다: {name}. 다른 이름을 입력하십시오.",
                         details={"label": name})


def add(project, state, names, db=None):
    """New labels with these names. The caller lists them."""
    names = [name for name in dict.fromkeys(names) if name]
    if names:
        refuse_other(project, state, names, db=db)
        used = {name for entry in state.get("labelRenames") or () for name in entry}
        if again := [[None, name] for name in names if name in used]:
            state.setdefault("labelRenames", []).extend(again)
