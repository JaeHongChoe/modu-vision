"""Whose name it was: the one place where the names of then become the labels of now.

Stored evaluations, models and kept records name classes as the labels were called at that time. ``labelRenames`` logs
what happened to the names since: ``[old, new]`` a rename, ``[name, None]`` a deletion, ``[None, name]`` a new label with
a name that was in use before. A name that such a record knows for one label is never given to another, so a name says
whose it was, and a rename alone changes no count, no miss and no verdict (R186). ``store.label_key`` says whether two
names are the same; where two labels of an old project look the same, the exact spelling says which one is meant: a name
known exactly for one label is that label's before any other spelling is compared (``theirs``). That holds for a deleted
label too, also after another label took the name it was deleted under (R305).

Whether two names mean the same for a verdict is asked of ``meaning`` alone (R571)."""
import json
import sqlite3
from collections import Counter
from contextlib import contextmanager
from contextvars import ContextVar
from functools import lru_cache
from pathlib import Path

from backend.contracts.josa import particle
from . import model_description, store
from .errors import ApiV2Error

RESULTS = ("frozenResults", "evaluation", "evaluations", "comparisonScores", "resultSummary")
ONE = ("truth", "prediction", "label", "cls")
VERDICTS = ("OK", "NG", "REVIEW")
MANY = ("labels", "classes", "maskClasses", "perClass", "defectPixels")


_reader = ContextVar("label_history_reader", default=None)


@contextmanager
def one_reading():
    """Share a reading within one request. A changed log, even in the same list, always has another key."""
    read = lru_cache(maxsize=64)(_history)
    token = _reader.set(read)
    try:
        yield
    finally:
        _reader.reset(token)
        read.cache_clear()


def history(state):
    """Read-only result. The settings may have been loaded several times during one request."""
    log = state.get("labelRenames") or ()
    read = _reader.get()
    return read(tuple(map(tuple, log))) if read and log else _history(log)


def _history(log):
    """The earlier names of every label, the latest first; the labels that were deleted, under their last name; and, for
    each deleted label whose last name another label has by now, the names that stay its own."""
    earlier, gone, apart = {}, set(), []

    def take(label):
        names = _names(earlier, gone, label)
        earlier.pop(_logged(earlier, gone, label), None)
        return names

    def had(label):
        """A label was called this until now. Earlier versions let a photo bring one, without an entry, that has an earlier
        name of another label."""
        for others in earlier.values():
            if label in others:
                others.remove(label)

    def leave(label):
        """Another label is called this now. What the deleted one was called before stays with the deleted one."""
        gone.discard(label)
        if names := earlier.pop(label, None):
            apart.append(names)

    for old, new in log:
        if new is None:
            had(old)
            gone.add(old)
            continue
        if old is None:  # The deleted label is back, with its names.
            back = store.named(gone, new)
            names = [] if back is None else [back, *take(back)]
        else:
            had(old)
            back = old if old in earlier else store.named(gone, old)
            names = [old, *take(old)]
        gone.discard(back)
        leave(new)
        for others in (*earlier.values(), *apart):
            if new in others:
                others.remove(new)
        earlier[new] = [name for name in dict.fromkeys(names) if name != new]
    return earlier, gone, [names for names in apart if names]


def _logged(earlier, gone, label):
    """The spelling under which the log has this label. Another spelling is this label only if it was deleted: earlier
    versions did not log that it came back. A label that is still there under that spelling is another one."""
    return label if label in earlier else store.named([name for name in earlier if name in gone], label)


def _names(earlier, gone, label):
    logged = _logged(earlier, gone, label)
    return [*([] if logged in (None, label) else [logged]), *earlier.get(logged, [])]


def earlier_names(state, label):
    """The earlier names of this label, the latest first."""
    return _names(*history(state)[:2], label) if label else []


def names_of(state, label):
    """The label with every earlier name of its own."""
    good = store.normal_label(state)
    names = [*earlier_names(state, label), *(state.get("normal_aliases") or [] if good and good == label else [])]
    return list(dict.fromkeys([label, *(unshared(state, names) if good == label else names)]))


def present(state, name, labels=None):
    """A recorded class under its present name. Renames made before they were logged leave the old name."""
    labels = store.all_labels(state) if labels is None else labels
    if not name or name in labels:
        return name
    good = store.normal_label(state)
    owners = [(label, label) for label in (*labels, good) if label]
    owners += [(alias, good) for alias in good_aliases(dict(state, photos={}, labels=labels))]
    earlier, gone, apart = history(state)
    owners += [(name, name) for name in {*gone, *sum(apart, [])}]  # A deleted label stays apart from one that only looks like it.
    owners += [(old, label) for label, names in earlier.items() for old in names]
    return next((label for known, label in owners if known == name),
                next((label for known, label in owners if store.same_label(known, name)), name))


def unshared(state, names):
    """Those of the names of the good label that no other label has, or had by the log, whatever the capitals (R349). A name
    that another label had once never means the good label again, also after that label was renamed or deleted."""
    good = store.normal_label(state)
    if not names or not good:
        return []
    earlier, gone, _ = history(state)
    own = state.get("normal_label"), _logged(earlier, gone, good)  # Its own name, as it was recorded and as the log has it.
    taken = {store.role_key(name) for name in theirs(state, good, own)}
    return [name for name in names if store.role_key(name) not in taken]


def good_aliases(state):
    """The earlier names of the good label that still mean it."""
    return unshared(state, state.get("normal_aliases") or [])


def end(state, names):
    """These earlier names of the good label are another label's from now on. The log says so for each that it does not know as
    another label's yet, so that a later choice of the good label does not bring it back. Reads no photo."""
    earlier, gone, apart = history(state)
    known, good = {*gone, *sum(apart, [])}, store.role_key(state["normal_label"])
    for label, older in earlier.items():
        if store.role_key(label) != good:
            known.update((label, *older))
    if new := [[None, name] for name in names if name not in known]:
        state["labelRenames"] = [*(state.get("labelRenames") or []), *new]


def of_others(state, names=None):
    """Those of the names that are like the good label, or like an earlier name of its own, in all but the capitals, and were
    another label's. ``names`` None: all that the log knows. A frozen policy has no log and keeps them itself."""
    good = store.normal_names(state) or []
    wanted = {store.role_key(name) for name in good}
    known = {*theirs(state, store.normal_label(state)), *(state.get("namesOfOthers") or ())}
    return {name for name in (known if names is None else known & set(names)) if name not in good and store.role_key(name) in wanted}


def apart(state):
    """The names that look like the good label, or like an earlier name of its own, and are another label's: a project of an
    earlier version can hold the good label twice, in two spellings of the same letters. The one that was named is good."""
    good = store.normal_names(state)
    if not good:
        return frozenset()
    like = {store.label_key(name) for name in good}
    known = {*store.all_labels(state), *theirs(state, store.normal_label(state)), *(state.get("namesOfOthers") or ())}
    return frozenset(name for name in known.difference(good) if store.label_key(name) in like)


def called_good(name, good, others):
    """The one answer to "does this class of a model, or this name from outside, mean the good label", for the verdict and
    for the evaluation. ``good``: ``store.normal_names``; ``others``: ``apart``. One of the good names means it exactly.
    Another spelling means it too, but not where the project has or had another label of the same letters: nobody can tell
    then which of them it is, and what is not known to be good passes nothing."""
    if name in good or name in others:
        return name in good
    key = store.label_key(name)
    return any(store.label_key(own) == key for own in good) and all(store.label_key(other) != key for other in others)


def is_good(state, label):
    """Whether this name is the good label of today itself, not one that only looks like it."""
    good = store.normal_label(state)
    return bool(good and label) and called_good(label, [good], apart(state))


def meaning(name, others=frozenset()):
    """The one answer to "do these two names mean the same": names with equal answers do. They are one name in whatever
    Unicode form or case (``store.label_key``), but for the names in ``others`` (``apart``): those only look like the good
    one. No label has the character that sets them apart (``store.clean_label``)."""
    key = store.label_key(name)
    return key + "\0" if name in others else key


def keep_aliases(state):
    """The good label is about to change: what only its own list says about its earlier names goes into the log."""
    good = store.normal_label(state)
    logged = earlier_names(state, good)
    missing = [name for name in good_aliases(state) if name not in (good, *logged)]
    if good and missing:
        # Misses, undo and requests keep an offset in this log. Never shift an existing entry.
        chain = [*reversed(missing), good]
        if state.get("labelRenames"):
            chain.insert(0, good)
        state.setdefault("labelRenames", []).extend(map(list, zip(chain, chain[1:])))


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


def known(project, state, db=None, had=None):
    """Every name that a stored evaluation, a model, a kept record or a proposal of the project uses for a class.
    ``had``: see ``proposed``."""
    from . import photo_pages
    if db is None:
        with photo_pages.connection(project) as opened:
            return known(project, state, opened, had)
    found = set()
    for model, job in (state["jobs"] or photo_pages.records(db, "jobs")).items():
        _named([job.get(key) for key in RESULTS], found)
        try:
            _named(model_description.optional(Path(project["models_dir"]) / model / "model_meta.json"), found)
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
    return found | proposed(project, state, db, had)


def proposed(project, state, db, had=None):
    """The labels that photos wait to be confirmed with. The pass or reject of an inspection is no label, unless its
    record says that the inspection sorted into labels. ``had``: for a new label, the names (``store.label_key``) that
    the log knows for another one. Photos that came with any other name wait for the very label that is being made."""
    from . import field_learning
    rows = db.execute("SELECT id, digest, json_extract(body,'$.labelSource'), json_extract(body,'$.pendingLabel') "
                      "FROM photos WHERE json_extract(body,'$.pendingLabel') IS NOT NULL").fetchall()
    found = {name for _, _, source, name in rows
             if (name not in VERDICTS if source == "field" else had is None or store.label_key(name) in had)}
    # A renamed import waits under its present name, but its earlier names still belong to it.
    waiting = {name for _, _, source, name in rows if source != "field"}
    earlier, _, _ = history(state)
    found.update(old for name in waiting for old in earlier.get(name, ()))
    verdicts = [dict(id=pid, labelSource=source, pendingLabel=name) for pid, _, source, name in rows
                if source == "field" and name not in found]
    field_learning.annotate_pending(project, state, verdicts, {pid: dict(sha256=digest) for pid, digest, _, _ in rows})
    return found | {item["pendingLabel"] for item in verdicts if item.get("pendingSorting")}


def theirs(state, label=None, new=()):
    """Every name that the log, the list of today or the good label's own list knows for another label than ``label``. A
    deleted label is one too, but for a new label (None): that may be the deleted one, back under its last name. ``new``:
    names that the act in progress has listed already."""
    earlier, gone, apart = history(state)
    good, found = store.normal_label(state), set(sum(apart, []))
    for other in {*store.all_labels(state), *earlier, *gone, good} - {label, None, *new}:
        found.update(earlier.get(other, ()), (state.get("normal_aliases") or ()) if other == good else ())
        if label is not None or other not in gone:
            found.add(other)
    return found


def folded(state, name):
    """The label that a name from outside means: one with exactly this name, or else one whose name is the same in another
    spelling. A name that another label had exactly in this spelling is not folded into the one that only looks like it."""
    found = store.find_label(state, name)
    return name if found is None or name in theirs(state, found) else found


def others(project, state, names, label=None, db=None, *, restoring=False):
    """Those of the names that were another label's: ``label`` is the one being renamed, None is a new one. A label may
    take back its own earlier name, and that name in another spelling if no other label has or had it in any. Where no
    history says whose a known name was, it was another's."""
    def keys(values):
        return {store.label_key(value) for value in values}

    earlier, gone, _ = history(state)
    good, elsewhere = store.normal_label(state), theirs(state, label, names if label is None else ())
    if label is None:
        own, standing = gone, keys(set(store.all_labels(state)) - set(names))
        shared = {key for key, n in Counter(map(store.label_key, gone)).items() if n > 1} | keys(elsewhere)
    else:
        own, standing = {*names_of(state, label)} if label == good else {label, *earlier.get(label, ())}, set()
        shared = keys(elsewhere)
    mine, found, open_ = keys(own), [], []
    aliases = {store.role_key(alias) for alias in state.get("normal_aliases") or ()}
    for name in names:
        key = store.label_key(name)
        if label != good and store.role_key(name) in aliases:
            found.append(name)  # Two names can compare equal for a role even with distinct label keys.
        elif key in standing and name in {*elsewhere, *gone}:
            found.append(name)  # It looks like a label that is there, and was another's.
        elif name not in own and key in mine and key in shared:
            found.append(name)
        elif key not in mine:
            open_.append(name)
    # An excluded photo and the results that describe it are records of the very label we are restoring.
    # Without a rename log they do not show that anybody else owned its name.
    recorded = () if not open_ else elsewhere if restoring else known(
        project, state, db, keys(elsewhere) if label is None else None)
    taken = keys([*(state.get("normal_aliases") or []), *recorded]) if open_ else ()
    return [name for name in names if name in found or name in open_ and store.label_key(name) in taken]


def refuse_other(project, state, names, label=None, db=None):
    """No label takes a name that was another's. For an act with a field for the name."""
    if found := others(project, state, names, label, db):
        raise ApiV2Error(409, "label_name_used", f"‘{found[0]}’{particle(found[0], '은/는')} 다른 이름표가 쓰던 이름이므로 다른 이름을 입력하십시오.",
                         details={"label": found[0]})


SOURCES = dict(folder=("폴더", "다시 가져오십시오"), file=("이름표 파일의 종류", "다시 가져오십시오"),
               stored=("사진 폴더", "재색인을 다시 선택하십시오"))


def refuse_source(project, state, names, source, db=None):
    """The same rule for names that come with the photos (``SOURCES``). There is no field for a name: the folder, or the
    name in the label file, has to be changed, to today's name of its label where the history knows it."""
    found = others(project, state, names, db=db, restoring=source == "restore")
    if not found:
        return
    if source == "restore":
        name = found[0]
        raise ApiV2Error(409, "label_source_name_used",
                         f"다른 이름표에서 ‘{name}’ 이름을 쓴 적이 있어 선택한 사진을 되돌리지 않고 "
                         "‘제외한 사진’ 목록에 그대로 두었습니다.",
                         details={"names": [dict(name=value, label=None) for value in found]})
    what, again = SOURCES[source]
    labels = [label for label in store.all_labels(state) if label not in names]  # An import has listed the new ones.
    today = {name: label for name in found if (label := present(state, name, labels)) != name}
    if len(found) > 1:
        shown = [f"‘{name}’ → " + (f"‘{today[name]}’" if name in today else "다른 이름") for name in found[:5]]
        more = f" 외 {len(found) - 5}개" if len(found) > 5 else ""
        text = (f"{what}에 다른 이름표의 이전 이름이 있으므로 다음과 같이 이름을 바꾼 뒤 {again}"
                f" ({', '.join(shown)}{more}).")
    elif name := next(iter(today), None):
        text = (f"{what} ‘{name}’{particle(name, '은/는')} 이름표 ‘{today[name]}’의 이전 이름이므로 "
                f"‘{today[name]}’{particle(today[name], '으로/로')} 바꾼 뒤 {again}.")
    else:
        text = (f"{what} ‘{found[0]}’{particle(found[0], '은/는')} 다른 이름표가 쓰던 이름이므로 "
                f"다른 이름으로 바꾼 뒤 {again}.")
    raise ApiV2Error(409, "label_source_name_used", text,
                     details={"names": [dict(name=name, label=today.get(name)) for name in found]})


def add(project, state, names, db=None, source=None):
    """New labels with these names. The caller lists them. ``source``: where the names come from, if nobody typed them."""
    names = [name for name in dict.fromkeys(names) if name]
    if names:
        if source:
            refuse_source(project, state, names, source, db)
        else:
            refuse_other(project, state, names, db=db)
        used = {store.label_key(name) for entry in state.get("labelRenames") or () for name in entry if name}
        if again := [[None, name] for name in names if store.label_key(name) in used]:
            state.setdefault("labelRenames", []).extend(again)
