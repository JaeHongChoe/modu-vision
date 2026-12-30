"""Which defects among the test photos of a model are independent evidence, and how many units they are.

Two questions, both asked of the project as it is today and of the record of the training, whichever says more:

- Does a test photo belong together with a photo that the model learned from or was selected with, or that an earlier model
  handed down? Then it is no evidence, however late that became known. A miss on it stays a miss.
- Do several test photos show one part? Then they are one unit.

Together means what the division means (``splits.part_groups``): the same file, the same picture or the same part key.

``compare`` answers once for each write of the photos, beside ``model_manifests.compare_inputs``, and keeps the answer in the
settings (``KEY``). The line and the pages only read it (``counted``). Nothing of a training or an evaluation is changed.
"""
import hashlib
from collections import defaultdict

import numpy as np

from . import label_names, store
from .duplicate_labels import UPRIGHT, picture
from .errors import ApiV2Error

KEY = "evidenceUnits"
NAMED = 3    # Photos that a sentence names.
LINKS = 20   # Photos of a group that are remembered, to see that one of them left the project.


def token(kind, value):
    """What ties photos together, as a number: equal for equal names, in every process (``input_index`` keeps them)."""
    return int.from_bytes(hashlib.blake2b(f"{kind}\0{value}".encode("utf-8", "surrogatepass"), digest_size=8).digest(), "little", signed=True)


def _names(sha, pixel, part):
    return [pair for pair in (("file", sha), ("picture", pixel), ("part", part)) if pair[1]]


def _tokens(sha, pixel, part):
    return tuple(token(*pair) for pair in _names(sha, pixel, part))


def tokens(state, photo):
    return _tokens(photo.get("sha256"), picture(state, photo), photo.get("groupKey"))


def packed(rows):
    return np.unique(np.fromiter((token for row in rows for token in row), np.int64))


def _defect(task, photo, good):
    """A defect by the record of the training. Without a known good label every photo counts, which only lowers a number."""
    from . import missed_evidence
    if missed_evidence.flag(photo, "carried"):
        return True
    if task == "detection":
        return bool(photo.get("boxes"))
    if task == "segmentation":
        return bool(photo.get("defectPixels") or photo.get("maskClasses"))
    if task == "anomaly":
        return photo.get("label") == "defect"
    names, others = good
    return label_names.meaning(photo["label"], others) not in names if photo.get("label") else False


class Trained:
    """What the input of a training says of itself, read once with it (``input_index``)."""

    __slots__ = ("test", "learned", "parent", "earlier")

    def __init__(self, manifest):
        task, frozen, inherited = manifest.get("task"), manifest["state"], manifest.get("inheritedInputs") or {}
        good = _good(task, frozen)
        # {photo: (what ties it, whether it is a defect)}
        self.test = {pid: (tokens(frozen, photo), _defect(task, photo, good))
                     for pid, photo in frozen["photos"].items() if photo.get("split") == "test"}
        rows = [photo for photo in frozen["photos"].values() if photo.get("split") in ("train", "val")]
        self.learned = packed(tokens(frozen, photo) for photo in (*rows, *(inherited.get("learned") or ())))
        advanced = ((manifest.get("options") or {}).get("config_overrides") or {}).get("advanced") or {}
        # An input from before the learned photos were handed down names the earlier model, and all its photos without
        # their sides. Those stand in where the record of that model cannot be read any more.
        self.parent = None if "learned" in inherited else inherited.get("modelId") or advanced.get("warmStart")
        self.earlier = packed([[token("file", sha) for sha in inherited.get("hashes") or ()],
                               [token("part", key) for key in inherited.get("groups") or ()]])


class _Links:
    """Photos that belong together: a union of names, where every name is its own group until something ties it."""

    def __init__(self, base=None):
        self.parent, self.seen, self.base = {}, {}, base

    def root(self, name):
        if self.base:
            name = self.base.root(name)
        parent = self.parent
        while (up := parent.get(name, name)) != name:
            parent[name] = name = parent.get(up, up)
        return name

    def join(self, one, other):
        one, other = self.root(one), self.root(other)
        if one != other:
            self.parent[other] = one

    def add(self, name, ties):
        for tie in ties:
            first = self.base.seen.get(tie) if self.base else None
            if first is None:
                first = self.seen.setdefault(tie, name)
            if first != name:
                self.join(first, name)


def _live(state):
    """The groups of the photos in the project, and what ties each photo."""
    ties = {pid: tokens(state, photo) for pid, photo in state["photos"].items()}
    # A photo that left the project may have been read upright since. Its picture still ties it to the others.
    seen = {number for row in ties.values() for number in row}
    for sha, pixel in ((state.get(UPRIGHT) or {}).get("hashes") or {}).items():
        if token("file", sha) not in seen:
            ties["file:" + sha] = _tokens(sha, pixel, None)
    return _grouped(ties)


def _grouped(ties):
    links = _Links()
    for name, own in ties.items():
        links.add(name, own)
    groups = defaultdict(list)
    for name in {*links.parent, *links.parent.values()}:
        groups[links.root(name)].append(name)
    return links, ties, groups


def _good(task, state):
    """What the names of the good label mean, and the names that only look like one of them (``label_names.apart``)."""
    if task != "classification":
        return frozenset(), frozenset()
    others = label_names.apart(state)
    return {label_names.meaning(name, others) for name in store.normal_names(state) or ()}, others


def _entries(state, live, called_defect, trained, learned, kept):
    """The groups of one model that say more than one photo, one unit: ``dict(photos, out, by)``.

    ``kept``: the entries of the last answer that hang on a photo which has left the project since. Taking a photo away
    does not take away what was known of it. One that comes back answers for itself again."""
    links, ties, groups = live
    own = _Links(links)
    for pid, (frozen, _) in trained.test.items():
        own.add(pid, frozen)
    for entry in kept:
        for pid in entry["photos"][1:]:
            own.join(entry["photos"][0], pid)
    # An evaluation that was taken again counts what is a defect by now: by its label, or by a recorded miss.
    defects = defaultdict(list)
    for pid, (_, defect) in trained.test.items():
        if defect or called_defect(pid):
            defects[own.root(pid)].append(pid)
    everyone = defaultdict(set)
    for root, names in groups.items():
        if own.root(root) in defects:
            everyone[own.root(root)].update(names)
    for pid in trained.test:
        if (root := own.root(pid)) in defects:
            everyone[root].add(pid)
    numbers, owners = [], []
    for root in defects:
        for name in everyone[root]:
            found = (*ties.get(name, ()), *(trained.test[name][0] if name in trained.test else ()))
            numbers.extend(found)
            owners.extend([(root, name)] * len(found))
    numbers = np.array(numbers, np.int64)
    hit = np.zeros(len(numbers), bool)
    for part in learned:
        hit |= np.isin(numbers, part)
    met = [owners[at] for at in np.flatnonzero(hit)]
    out, from_training = {root for root, _ in met}, {name for _, name in met}
    out.update(own.root(entry["photos"][0]) for entry in kept if entry["out"])
    gone = defaultdict(set)
    for entry in kept:
        gone[own.root(entry["photos"][0])].update(pid for pid in entry["by"] if pid not in state["photos"])
    entries = []
    for root in defects:
        photos = sorted(defects[root])
        if root not in out and len(photos) < 2:
            continue
        # Those the model learned from come first: the tie hangs on them.
        others = sorted((name for name in everyone[root] if name not in trained.test and name in state["photos"]),
                        key=lambda name: (name not in from_training, name))
        entries.append(dict(photos=photos, out=root in out, by=[*sorted(gone[root]), *others][:LINKS]))
    return entries


def _called_defects(project, state, db, read=None):
    """``ask(pid)``: is this photo of the project a defect today, by its label or by a recorded miss? ``read`` gives the
    record of misses."""
    from . import missed_evidence
    task, good, answers, misses = project["task"], _good(project["task"], state), {}, []

    def recorded(pid, photo):
        if not misses:
            misses.append(read() if read else missed_evidence.load(project, state, db, stored=True))
        return bool(misses[0].records and misses[0].of(pid, photo))

    def ask(pid):
        if pid not in answers:
            photo = state["photos"].get(pid)
            answers[pid] = bool(photo) and (_defect(task, photo, good) or recorded(pid, photo))
        return answers[pid]
    return ask


ODD = (ApiV2Error, OSError, ValueError, KeyError, TypeError, AttributeError)


def handed_down(jobs, digest, read):
    """What a model learned from, and the models before it: ``(record, ties of each, digests)``. A digest of None: that one
    cannot be read, and what the later model wrote down of it stands in."""
    first = trained = read(digest)
    parts, chain, seen = [trained.learned], [digest], set()
    while trained.parent and trained.parent not in seen:
        seen.add(trained.parent)
        try:
            chain.append((jobs.get(trained.parent) or {})["manifestDigest"])
            earlier = read(chain[-1])
            parts.append(earlier.learned)
        except ODD:
            chain[len(seen):] = [None]
            parts.append(trained.earlier)
            break
        trained = earlier
    return first, parts, chain


def _left(state, entries):
    """The entries that hang on a photo which has left the project (``_entries``: ``kept``)."""
    return [entry for entry in entries if any(pid not in state["photos"] for pid in entry["by"])]


def _named(state, groups):
    photos = state["photos"]
    chosen = [pid for entry in groups if entry["out"] for pid in entry["photos"]]
    if hasattr(photos, "load"):
        photos.load(chosen)
    return sorted(str(photo.get("name") or photo.get("file") or pid) for pid in chosen if (photo := photos.get(pid)))[:NAMED]


def compare(project, state, digests, read, db=None, chains=None):
    """Keep in ``state`` what ``counted`` reads, for each training input in ``digests``. ``read(digest)`` gives its record
    (``input_index.Input``) or raises. An input that cannot be read is None: it speaks for nothing. ``chains`` is told which
    records each answer rests on."""
    before = state.get(KEY) if isinstance(state.get(KEY), dict) else {}
    jobs = state.get("jobs") or {}
    live, called_defect, known, answers = None, None, {}, {}
    for digest in sorted(digests):
        try:
            trained, learned, chain = handed_down(jobs, digest, read)
            if chains is not None:
                chains[digest] = chain
            if not trained.tested:
                answers[digest] = dict(groups=[], names=[])
                continue
            kept = _left(state, (before.get(digest) or {}).get("groups") or ())
            key = trained.evidence, tuple(hashlib.sha256(part).digest() for part in learned), repr(kept)
            if key not in known:
                live = live or _live(state)
                called_defect = called_defect or _called_defects(project, state, db)
                known[key] = _entries(state, live, called_defect, trained, learned, kept)
            answers[digest] = dict(groups=known[key], names=_named(state, known[key]))
        except ODD:
            answers[digest] = None
    state[KEY] = answers


# ---------------------------------------------------------------- after a few photos changed

REACH = 20_000   # Photos that hang together with the changed ones. Beyond it everything is compared anew.


class Around:
    """What the photos of the catalogue are tied to today, asked for a few photos or ties at a time."""

    def __init__(self, state, db):
        self.db, self.upright = db, (state.get(UPRIGHT) or {}).get("hashes") or {}
        self._turned = None
        self.ties, self._holders = {}, {}   # {name: its ties}, {tie: names}

    def _rows(self, column, values):
        import json
        from .photo_pages import PIXELS
        return self.db.execute(
            f"SELECT id,digest,{PIXELS},json_extract(body,'$.groupKey') FROM photos WHERE {column} IN (SELECT value FROM json_each(?))",
            (json.dumps(list(values)),)).fetchall()

    def _take(self, rows):
        for pid, sha, pixel, part in rows:
            self.ties[pid] = _names(sha, self.upright.get(sha) or pixel, part)

    def look(self, names):
        """Learn the ties of these names. A photo that is not in the project has none."""
        new = [name for name in names if name not in self.ties]
        self._take(self._rows("id", new))
        for name in new:
            self.ties.setdefault(name, None)

    def holders(self, ties):
        from .photo_pages import PIXELS
        new = {tie for tie in ties if tie not in self._holders}
        if self._turned is None:
            self._turned = defaultdict(list)
            for sha, pixel in self.upright.items():
                self._turned[pixel].append(sha)
        for sha in [sha for kind, pixel in list(new) if kind == "picture" for sha in self._turned.get(pixel, ())]:
            if ("file", sha) not in self._holders:
                new.add(("file", sha))
        for tie in new:
            self._holders[tie] = set()
        for kind, column in (("file", "digest"), ("picture", PIXELS), ("part", "json_extract(body,'$.groupKey')")):
            asked = {value for own, value in new if own == kind}
            if asked:
                rows = self._rows(column, asked)
                self._take(rows)
                for pid, *_ in rows:
                    for tie in self.ties[pid]:
                        if tie in new:
                            self._holders[tie].add(pid)
        for kind, sha in new:
            if kind == "file" and not self._holders[kind, sha] and sha in self.upright:
                name = "file:" + sha   # it left the project, and its picture still ties it to the others
                self.ties[name] = _names(sha, self.upright[sha], None)
                self._holders[kind, sha].add(name)
        for tie in new:
            if tie[0] == "picture":
                for sha in self._turned.get(tie[1], ()):
                    self._holders[tie].update(self._holders["file", sha])
        return {name for tie in ties for name in self._holders[tie]}


def _among(numbers, sorted_ones):
    """Those of ``numbers`` that are in a table of ``packed``."""
    at = np.searchsorted(sorted_ones, numbers)
    inside = at < len(sorted_ones)
    inside[inside] = sorted_ones[at[inside]] == numbers[inside]
    return numbers[inside]


class _Part:
    """A few of the tested photos of a record."""

    def __init__(self, trained, rows):
        self.test = {trained.pid(at): trained.evidence_of(row) for row in sorted(rows)
                     for at in (int(trained.tables["tested"][row]),)}


def _reached(around, trained, entries, names, ties):
    """Every photo that hangs together with ``names`` or ``ties``, in the project or in the record. None: too many."""
    of = defaultdict(list)
    for entry in entries:
        for pid in entry["photos"]:
            of[pid].append(entry)
    reached, seen, new, open_ties = set(), set(), set(names), set(ties)
    while new or open_ties:
        reached |= new
        if len(reached) > REACH:
            return None
        around.look(new)
        places = trained.places(new)
        for name in new:
            open_ties.update(around.ties.get(name) or ())
            if (row := places.get(name)) is not None:
                open_ties.update(trained.ties_of(row, around.ties.get(name) or ()))
        found = {pid for name in new for entry in of.get(name, ()) for pid in entry["photos"]}
        open_ties -= seen
        seen |= open_ties
        found |= around.holders(open_ties)
        found.update(trained.pid(int(trained.tables["tested"][row])) for row in trained.tied([token(*tie) for tie in open_ties]))
        new, open_ties = found - reached, set()
    return reached


def follow(project, state, digest, read, before, around, called_defect, changed, ties):
    """The answer for one record after the photos ``changed``: the groups that hang together with one of them, or with one
    of ``ties`` (what tied a changed photo until now), are answered anew by ``_entries``, and the others stay. None: too much
    hangs together."""
    trained, learned, _ = handed_down(state.get("jobs") or {}, digest, read)
    if not trained.tested:
        return dict(groups=[], names=[])
    old = before["groups"]
    touched = [entry for entry in old if not changed.isdisjoint(entry["photos"]) or not changed.isdisjoint(entry["by"])]
    names = {*changed, *(pid for entry in touched for pid in (*entry["photos"], *entry["by"]))}
    reached = _reached(around, trained, old, names, ties)
    if reached is None:
        return None
    rows = list(trained.places(reached).values())
    own = [entry for entry in old if not reached.isdisjoint(entry["photos"])]
    stay = [entry for entry in old if reached.isdisjoint(entry["photos"])]
    new = []
    if rows:
        around.look({pid for entry in own for pid in entry["by"]})
        there = dict(photos={name for name, tied in around.ties.items() if tied is not None and not name.startswith("file:")})
        live = _grouped({name: tuple(token(*tie) for tie in around.ties[name])
                         for name in reached if around.ties.get(name) is not None})
        part = _Part(trained, rows)
        numbers = np.unique(np.fromiter((number for own_ties in (*live[1].values(), *(row for row, _ in part.test.values()))
                                         for number in own_ties), np.int64))
        new = _entries(there, live, called_defect, part, [_among(numbers, tied) for tied in learned],
                       _left(there, own))
    if not own and not new:
        return before
    places = trained.places({pid for entry in (*stay, *new) for pid in entry["photos"]})
    groups = sorted([*stay, *new], key=lambda entry: min(places[pid] for pid in entry["photos"]))
    if not any(entry["out"] for entry in (*own, *new)):
        return dict(groups=groups, names=before["names"])
    return dict(groups=groups, names=_named(state, groups))


def unsettled(photos, before, after):
    """The photos whose groups ``compare`` may answer in another way next time, though no photo changes: a group that hangs on
    a photo which has left the project is made from the answer before it (``_entries``: ``kept``). As soon as the same answer
    comes out twice, it stays."""
    key = lambda entry: (tuple(entry["photos"]), entry["out"], tuple(entry["by"]))
    old, new = ({key(entry): entry for entry in (found or {}).get("groups") or ()} for found in (before, after))
    other = [*(old[own] for own in old.keys() - new.keys()), *(new[own] for own in new.keys() - old.keys())]
    if not any(pid not in photos for entry in other for pid in entry["by"]):
        return []
    return sorted({pid for entry in other for pid in entry["photos"]})


def answer(state, entry):
    """The kept answer for the model of this job, or None when there is none."""
    answers = state.get(KEY)
    found = answers.get(entry.get("manifestDigest")) if isinstance(answers, dict) else None
    return found if isinstance(found, dict) and isinstance(found.get("groups"), list) else None


def left_out(state, entry):
    """The defects among the test photos that are no independent evidence."""
    found = answer(state, entry)
    return [pid for group in found["groups"] if group["out"] for pid in group["photos"]] if found else []


def counted(state, entry, facts, *, strict=False):
    """``facts`` with ``leftOut`` (photos that are no evidence, and ``leftOutNames``) and ``units``, each only where it says
    something else than the number of photos. ``strict``: None when nobody can say, as for an input that cannot be read."""
    if not facts or facts.get("split") != "test" or not entry.get("manifestDigest"):
        return facts
    found = answer(state, entry)
    if found is None:
        return None if strict else facts
    out = min(facts["defects"], sum(len(group["photos"]) for group in found["groups"] if group["out"]))
    again = sum(len(group["photos"]) - 1 for group in found["groups"] if not group["out"])
    units = max(0, facts["defects"] - out - again)
    if units == facts["defects"]:
        return facts
    return dict(facts, units=units, **(dict(leftOut=out, leftOutNames=found["names"]) if out else {}))
