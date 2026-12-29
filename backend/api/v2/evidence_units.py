"""Which defects among the test photos of a model are independent evidence, and how many units they are.

Two questions, both asked of the project as it is today and of the record of the training, whichever says more:

- Does a test photo belong together with a photo that the model learned from or was selected with, or that an earlier model
  handed down? Then it is no evidence, however late that became known. A miss on it stays a miss.
- Do several test photos show one part? Then they are one unit.

Together means what the division means (``splits.part_groups``): the same file, the same picture or the same part key.

``compare`` answers once for each write of the photos, beside ``model_manifests.compare_inputs``, and keeps the answer in the
settings (``KEY``). The line and the pages only read it (``counted``). Nothing of a training or an evaluation is changed.
"""
from collections import defaultdict

import numpy as np

from .duplicate_labels import UPRIGHT, picture

KEY = "evidenceUnits"
NAMED = 3    # Photos that a sentence names.
LINKS = 20   # Photos of a group that are remembered, to see that one of them left the project.


def _tokens(sha, pixel, part):
    """What ties photos together, as numbers of this process: they are compared, never stored."""
    return tuple(hash(pair) for pair in (("file", sha), ("picture", pixel), ("part", part)) if pair[1])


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
    from . import store
    return store.label_key(photo["label"]) not in good if photo.get("label") else False


class Trained:
    """What the input of a training says of itself, read once with it (``model_manifests._read_cohort``)."""

    __slots__ = ("test", "learned", "parent", "earlier", "mark")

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
        self.earlier = packed([[hash(("file", sha)) for sha in inherited.get("hashes") or ()],
                               [hash(("part", key)) for key in inherited.get("groups") or ()]])
        self.mark = hash((tuple(self.test.items()), self.learned.tobytes()))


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
    links, ties = _Links(), {}
    for pid, photo in state["photos"].items():
        ties[pid] = tokens(state, photo)
        links.add(pid, ties[pid])
    # A photo that left the project may have been read upright since. Its picture still ties it to the others.
    for sha, pixel in ((state.get(UPRIGHT) or {}).get("hashes") or {}).items():
        if hash(("file", sha)) not in links.seen:
            ties["file:" + sha] = _tokens(sha, pixel, None)
            links.add("file:" + sha, ties["file:" + sha])
    groups = defaultdict(list)
    for name in {*links.parent, *links.parent.values()}:
        groups[links.root(name)].append(name)
    return links, ties, groups


def _good(task, state):
    from . import store
    return {store.label_key(name) for name in store.normal_names(state) or ()} if task == "classification" else ()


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


def _called_defects(project, state, db):
    """``ask(pid)``: is this photo of the project a defect today, by its label or by a recorded miss?"""
    from . import missed_evidence
    task, good, answers = project["task"], _good(project["task"], state), {}
    misses = missed_evidence.load(project, state, db, stored=True)

    def ask(pid):
        if pid not in answers:
            photo = state["photos"].get(pid)
            answers[pid] = bool(photo) and (_defect(task, photo, good) or bool(misses.records and misses.of(pid, photo)))
        return answers[pid]
    return ask


def compare(project, state, digests, read, db=None):
    """Keep in ``state`` what ``counted`` reads, for each training input in ``digests``. ``read(digest)`` gives its ``Trained``
    or raises. An input that cannot be read is None: it speaks for nothing."""
    from .errors import ApiV2Error
    odd = (ApiV2Error, OSError, ValueError, KeyError, TypeError, AttributeError)
    before = state.get(KEY) if isinstance(state.get(KEY), dict) else {}
    jobs = state.get("jobs") or {}
    live, called_defect, known, answers = None, None, {}, {}

    def handed_down(trained):
        parts, seen = [trained.learned], set()
        while trained.parent and trained.parent not in seen:
            seen.add(trained.parent)
            try:
                earlier = read((jobs.get(trained.parent) or {})["manifestDigest"])
            except odd:
                parts.append(trained.earlier)
                break
            trained = earlier
            parts.append(trained.learned)
        return parts

    for digest in sorted(digests):
        try:
            trained = read(digest)
            if not trained.test:
                answers[digest] = dict(groups=[], names=[])
                continue
            old = (before.get(digest) or {}).get("groups") or ()
            kept = [entry for entry in old if any(pid not in state["photos"] for pid in entry["by"])]
            learned = handed_down(trained)
            key = trained.mark, tuple(hash(part.tobytes()) for part in learned), repr(kept)
            if key not in known:
                live = live or _live(state)
                called_defect = called_defect or _called_defects(project, state, db)
                known[key] = _entries(state, live, called_defect, trained, learned, kept)
            groups = known[key]
            out = sorted((str(photo.get("name") or photo.get("file") or pid) for entry in groups if entry["out"]
                          for pid in entry["photos"] if (photo := state["photos"].get(pid))))
            answers[digest] = dict(groups=groups, names=out[:NAMED])
        except odd:
            answers[digest] = None
    state[KEY] = answers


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
