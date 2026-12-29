"""The functions that answered after a save until 2026-12-29, unchanged: the measure for the ones that answer now
(test_label_save_same_answers_2026_12_29.py). They look at every photo and at every row of every input record.

Taken from ``evidence_units``, ``model_manifests``, ``store``, ``detection``, ``segmentation``, ``anomaly`` and ``routes``. Only
the names of the modules in front of a few calls are new, and ``_projection`` keeps a record without the shared cache.
"""
import hashlib
import threading
from collections import defaultdict
from typing import Dict, NamedTuple
from weakref import WeakValueDictionary

import numpy as np

from backend.api.v2 import anomaly, detection, duplicate_labels, segmentation, splits, store
from backend.api.v2.duplicate_labels import UPRIGHT, picture
from backend.api.v2.errors import ApiV2Error
from backend.api.v2.model_manifests import (_compared_rows, _good_in_force, _good_keys, _marks, _name, _stamp, criterion,
                                            digest_bytes, directory, encoded, read, reevaluation_inputs, truth)
from backend.api.v2.store import SPLIT_SEED

_read = {}


def _projection(project, digest):
    key = project["project_dir"], digest, _stamp(directory(project, digest) / "manifest.json")
    if key not in _read:
        _read[key] = _read_cohort(project["project_dir"], digest)
    return _read[key]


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
    from backend.api.v2 import missed_evidence
    if missed_evidence.flag(photo, "carried"):
        return True
    if task == "detection":
        return bool(photo.get("boxes"))
    if task == "segmentation":
        return bool(photo.get("defectPixels") or photo.get("maskClasses"))
    if task == "anomaly":
        return photo.get("label") == "defect"
    from backend.api.v2 import store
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
    from backend.api.v2 import store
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
    from backend.api.v2 import missed_evidence
    task, good, answers = project["task"], _good(project["task"], state), {}
    misses = missed_evidence.load(project, state, db, stored=True)

    def ask(pid):
        if pid not in answers:
            photo = state["photos"].get(pid)
            answers[pid] = bool(photo) and (_defect(task, photo, good) or bool(misses.records and misses.of(pid, photo)))
        return answers[pid]
    return ask


def compare_units(project, state, digests, read, db=None):
    """Keep in ``state`` what ``counted`` reads, for each training input in ``digests``. ``read(digest)`` gives its ``Trained``
    or raises. An input that cannot be read is None: it speaks for nothing."""
    from backend.api.v2.errors import ApiV2Error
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


def compare_later(project, state, db, memo):
    """Check complete later measurements when the catalogue changes, never by opening photos on a list."""
    from backend.api.v2 import missed_evidence
    evidence = None
    for job in state["jobs"].values():
        if job.get("deletedAt") or not job.get("manifestDigest") or not isinstance(job.get("evaluations"), list):
            continue
        for item in job["evaluations"]:
            if (not isinstance(item, dict) or item.get("partial") is not False or not item.get("readUpright")
                    or item.get("trainingManifestDigest") != job["manifestDigest"] or not item.get("modelFiles")
                    or not isinstance(item.get("manifestDigest"), str)):
                continue
            try:
                trained = _projection(project, job["manifestDigest"])
                measured = _projection(project, item["manifestDigest"])
                if not measured.measured or (project["task"] == "classification" and
                                             measured.normal_names != _good_keys(state, store.normal_names(state))):
                    continue
                if evidence is None:
                    evidence = missed_evidence.load(project, state, db, stored=True)
                included, excluded, _ = reevaluation_inputs(project, job, trained.test, state, evidence)
                if (included and excluded == item.get("exclusions") and item.get("evaluated") == len(included)
                        and all(p.get("sha256") for p in included.values())
                        and _compared_rows(included, memo) == measured.measured):
                    state["evaluationInputs"][item["manifestDigest"]] = dict(
                        region=measured.region, criterion=criterion(measured.settings, item["modelId"]))
            except (ApiV2Error, OSError, ValueError, KeyError, TypeError, AttributeError):
                continue


class _Cohort(NamedTuple):
    rows: dict
    signature: str
    start: int
    explicit: bool
    good: list
    labels: list
    region: str
    test: dict
    measured: dict | None
    normal_names: list | None
    settings: dict
    trained: object


_shared_rows = WeakValueDictionary()


_cohort_lock = threading.Lock()


class _Row:
    __slots__ = ("sha", "marks", "carried", "test", "__weakref__")

    def __init__(self, sha, marks, carried, test):
        self.sha, self.marks, self.carried, self.test = sha, marks, carried, test


def _read_cohort(project_dir, digest):
    """A compact projection of an immutable input. The stamp also detects damage or replacement."""
    from backend.api.v2 import inspection_region, missed_evidence
    from backend.api.v2.model_description import catalogue_labels

    manifest = read({"project_dir": project_dir}, digest)
    frozen = manifest["state"]
    measured = (manifest.get("options") or {}).get("evaluationOf")
    rows, test, signatures = {}, {}, {}
    # An old project could have two distinct classes with the same comparison key.
    # Follow their exact spelling through renames before comparing today's labels.
    spelled = {row["label"] for row in frozen["photos"].values() if row.get("label")}
    twins = len({_name(label) for label in spelled}) != len(spelled)
    labels = sorted(spelled.union(catalogue_labels(frozen)))   # those without a photo too, as ``store.all_labels``
    for pid, original in (() if measured else frozen["photos"].items()):
        if original.get("split") not in ("val", "test"):
            continue
        identity = None
        if original.get("split") == "test":
            identity = {key: original.get(key) for key, _ in missed_evidence.PICTURE_KEYS}
        old = missed_evidence.present(original)
        marks = _marks(old) if old is not None else None
        if twins and marks and old.get("label"):
            marks["originalLabel"] = old["label"]
        sha = original.get("sha256")
        carried = missed_evidence.flag(original, "carried")
        signature = signatures[pid] = digest_bytes(encoded([sha, marks, carried, identity]))
        with _cohort_lock:
            row = _shared_rows.get(signature)
            if row is None:
                row = _shared_rows[signature] = _Row(sha, marks, carried, identity)
        rows[pid] = row
        if identity is not None:
            test[pid] = row.test
    return _Cohort(rows, digest_bytes(encoded(signatures)), len(frozen.get("labelRenames") or ()),
                   store.explicit_roles(frozen), _good_in_force(frozen, labels), labels,
                   inspection_region.digest_of(frozen.get(inspection_region.APPLIED)), test,
                   _compared_rows(frozen["photos"]) if measured else None,
                   _good_keys(frozen, store.normal_names(frozen)) if measured else None,
                   {k: v for k, v in frozen.items() if k in ("review_threshold", "missRateTarget", "autoOkOverride",
                                                             "calibrations")} if measured else {},
                   None if measured else Trained(manifest))


def _same_marks(old, photo, spatial):
    """Most catalogue writes keep the exact annotation. Ignore reordered boxes and reviewer metadata too."""
    if spatial and (old.get("reviewed") != photo.get("reviewed")
                    or old.get("defectPixels") != photo.get("defectPixels")):
        return False
    return (old.get("label") == photo.get("label") and old.get("boxes") == photo.get("boxes")
            and old.get("maskClasses") == photo.get("maskClasses") and old.get("maskPng") == photo.get("maskPng")
            and old.get("labelmeShapes") == photo.get("labelmeShapes")
            and old.get("acceptedText") == photo.get("acceptedText")) or truth(old) == truth(photo)


def compare_inputs(project, state, db=None):
    """Compare each distinct validation/test cohort once on a catalogue write, never on the line.

    A rename follows the same class. Unconfirmed edits still have their original marks.
    No model file or photo is opened. Only the digest and annotations of a named photo count.
    Which of its test photos are independent evidence is asked at the same time (``evidence_units``).
    """
    from backend.api.v2 import missed_evidence
    digests = {job["manifestDigest"] for job in state["jobs"].values()
               if job.get("kind") == "training" and not job.get("deletedAt")
               and isinstance(job.get("manifestDigest"), str)}
    if not digests:
        state.pop("evaluationInputs", None)
        state.pop(KEY, None)
        return
    photos = state["photos"]
    if state.get("labelRequests"):
        from backend.api.v2.label_requests import original_photos
        photos = original_photos(project, state)
    names = store.all_labels(state)

    hashes = {p.get("sha256") for p in photos.values()}
    spatial = project["task"] in ("detection", "segmentation")
    compared, memo = {}, {}
    renamed_state = dict(state, labelRenames=[(_name(old), _name(new)) for old, new in state.get("labelRenames") or ()])
    compared_names = [_name(name) for name in names]

    def matches(digest):
        try:
            cohort = _projection(project, digest)
            start, region = cohort.start, cohort.region
            if project["task"] == "classification" and (cohort.explicit or state.get("normal_label") or store.explicit_roles(state)):
                good, labels = ([missed_evidence.present_name(state, name, names, renames=start) for name in found]
                                for found in (cohort.good, cohort.labels))
                if {_name(name) for name in good} != {_name(name) for name in _good_in_force(state, labels)}:
                    return dict(change="good", photos=0)
            key = (cohort.signature, start)
            if key in compared:
                return compared[key] or region
            gone = exchanged = labels = unread = 0
            renaming = len(state.get("labelRenames") or ()) != start
            for pid, row in cohort.rows.items():
                sha, old, carried = row.sha, row.marks, row.carried
                photo = photos.get(pid)
                if carried:
                    if photo is not None or not sha or sha in hashes:
                        exchanged += 1
                    continue
                if not photo:
                    gone += 1
                    continue
                if not sha or not photo.get("sha256"):
                    unread += 1
                    continue
                if sha != photo["sha256"]:
                    exchanged += 1
                    continue
                if old is None:
                    if missed_evidence.confirmed(project, photo):
                        labels += 1
                    continue
                if renaming and "originalLabel" in old:
                    old = dict(old, label=_name(missed_evidence.present_name(state, old["originalLabel"], names, renames=start)))
                elif renaming:
                    old = missed_evidence.renamed(renamed_state, dict(old, renames=start), compared_names)
                if not _same_marks(old, _marks(photo, memo), spatial):
                    labels += 1
            for reason, n in (("unreadable", unread), ("gone", gone), ("photos", exchanged), ("labels", labels)):
                if n:
                    compared[key] = dict(change=reason, photos=n)
                    return compared[key]
            compared[key] = None
            # A region edit can update settings alone. The live digest is compared on each reading.
            return region
        except (ApiV2Error, OSError, ValueError, KeyError, TypeError, AttributeError):
            return dict(change="unreadable", photos=0)

    state["evaluationInputs"] = {digest: matches(digest) for digest in digests}
    compare_units(project, state, digests, lambda digest: _projection(project, digest).trained, db)
    compare_later(project, state, db, memo)


def check_catalogue(project, db, meta, jobs):
    """Bring an earlier catalogue or a newly registered training up to date.

    A training can have started from a snapshot older than the last edit, so
    compare it with the catalogue being committed, not its own input.
    """
    from backend.api.v2 import photo_pages
    if project["task"] not in ("classification", "anomaly", "detection", "segmentation"):
        return
    answers, units = ({} if not isinstance(meta.get(key), dict) else meta[key] for key in ("evaluationInputs", KEY))
    missing = {mid: job for mid, job in jobs.items() if job.get("kind") == "training" and not job.get("deletedAt")
               and isinstance(job.get("manifestDigest"), str) and not (job["manifestDigest"] in answers and job["manifestDigest"] in units)}
    if missing:
        snapshot = dict(meta, jobs=missing, photos=photo_pages.records(db, "photos"))
        compare_inputs(project, snapshot, db)
        meta["evaluationInputs"] = {**answers, **snapshot["evaluationInputs"]}
        meta[KEY] = {**units, **snapshot[KEY]}


def _training_input(photo):
    # A later reader recognizing an unsupported format is not a file or label edit. Neither is the mark that a model
    # missed this photo.
    if "inputIssue" not in photo and "recordedMiss" not in photo:
        return photo
    return {key: value for key, value in photo.items() if key not in ("inputIssue", "recordedMiss")}


def _matches_baseline(photo, digest):
    photo = _training_input(photo)
    if digest_bytes(encoded(photo)) == digest:
        return True
    # Duplicate checks can add a pixel digest after training. Require the exact
    # old record (including the source digest) without just that new field.
    return bool(photo.get("sha256") and photo.get("pixelSha256")
                and digest_bytes(encoded({k: v for k, v in photo.items() if k != "pixelSha256"})) == digest)


def changes(project, state, active):
    result = []
    for model, job in state["jobs"].items():
        running = job.get("kind") == "training" and job.get("last_state", "queued") in ("queued", "starting", "running", "stopping")
        ref = job.get("manifestDigest") or job.get("inputReference")
        if not (running or model == active) or not ref:
            continue
        if job.get("manifestDigest"):
            manifest = read(project, ref)
        else:
            from backend.api.v2.training_preparation import recorded
            manifest = {"state": recorded(project, ref)}
        current = state["photos"]
        # Hash-only baselines cannot identify the changed field. Preserve the full
        # edited list, even when only the training/evaluation assignment changed.
        split_only = None
        if "editBaseline" in manifest:
            frozen = manifest["editBaseline"]
            edited = sorted(pid for pid in current.keys() & frozen.keys()
                            if not _matches_baseline(current[pid], frozen[pid]))
        else:
            frozen = manifest["state"]["photos"]
            edited = []
            split_only = 0
            for pid in current.keys() & frozen.keys():
                before = _training_input(frozen[pid])
                after = _training_input(current[pid])
                if ("pixelSha256" not in before and after.get("pixelSha256")
                        and before.get("sha256") and before["sha256"] == after.get("sha256")):
                    after = {k: v for k, v in after.items() if k != "pixelSha256"}
                if after == before:
                    continue
                edited.append(pid)
                if {**after, "split": None} == {**before, "split": None}:
                    split_only += 1
            edited.sort()
        added = sorted(current.keys() - frozen.keys())
        from backend.api.v2.missed_evidence import flag
        removed = sorted(pid for pid in frozen.keys() - current.keys()
                         if not ("editBaseline" not in manifest and flag(frozen[pid], "carried")))
        result.append(dict(modelId=model, manifestDigest=ref, running=running,
                           active=model == active, added=added, removed=removed, edited=edited,
                           splitOnlyCount=split_only, count=len(added) + len(removed) + len(edited)))
    return result


def assign_splits(state: dict) -> bool:
    """Give every labeled photo without a split one, deterministically; see ``splits`` for the rules.

    A default draw keeps the split a photo has. Custom shares redraw photos that no training used yet.
    One that an earlier training recorded elsewhere is left as it is found, so that
    the training start can say so. Returns whether anything changed."""
    from backend.api.v2 import splits

    kept = splits.record(state)
    changed = False
    custom = splits.chosen("classification", state)
    assigned = splits.assign("classification", state["photos"], kept, state=state, sticky=not custom,
                             **(custom or dict(seed=SPLIT_SEED)))
    for pid, split in assigned.items():
        photo = state["photos"][pid]
        if photo.get("split") in splits.SPLITS and photo.get("sha256") in kept:
            continue
        if photo.get("split") != split:
            photo["split"] = split
            changed = True
    return changed


def detection_counts(state):
    classes = dict.fromkeys(state.get("labels", []), 0)
    verified = dict.fromkeys(classes, 0)
    photos = state["photos"].values()
    reviewed = sum(p.get("reviewed", False) for p in photos)
    for photo in photos:
        for box in photo.get("boxes", []):
            classes[box["cls"]] += 1
            if photo.get("reviewed"):
                verified[box["cls"]] += 1
    return dict(
        total=len(photos),
        reviewed=reviewed,
        boxesPerClass=classes,
        reviewedBoxesPerClass=verified,
        train=sum(p.get("reviewed") and p.get("split") == "train" for p in photos),
        val=sum(p.get("reviewed") and p.get("split") == "val" for p in photos),
        **detection.readiness_counts(reviewed, verified),
    )


def segmentation_counts(state):
    photos = state["photos"].values()
    checked = [p for p in photos if p.get("reviewed")]
    totals = {
        c: sum(c in p.get("defectPixels", {}) for p in checked)
        for c in state.get("labels", [])
    }
    defects = sum(bool(p.get("defectPixels")) for p in checked)
    return dict(
        total=len(photos),
        roleCounts=dict(good=len(checked) - defects, defect=defects, unreviewed=len(photos) - len(checked)),
        reviewed=len(checked),
        photosPerClass=totals,
        **{
            s: sum(p.get("split") == s for p in checked)
            for s in ("train", "val", "test")
        },
        **segmentation.readiness(len(checked), totals),
    )


def partitions(photos, kept=None, *, state=None):
    """Defects are only measured (half validation, half test); good photos are learned, calibrated on and tested."""
    custom = splits.chosen("anomaly", state) if state else None
    return splits.assign("anomaly", photos, kept or {}, state=state, **(custom or {}))


def anomaly_counts(photos, kept=None, *, state=None):
    assignments = partitions(photos, kept, state=state)
    train = sum(s == "train" for s in assignments.values())
    held_good = sum(
        s == "val" and photos[p]["label"] == "good" for p, s in assignments.items()
    )
    defects = sum(p["label"] == "defect" for p in photos.values())
    return anomaly.readiness_counts(len(photos),train,held_good,defects)


def duplicates(state: dict) -> Dict[str, str]:
    """{photo id: id of the first photo with identical bytes or identical pixels (duplicate_labels)}."""
    result = {}
    for ids in duplicate_labels.same_pictures(state):
        result.update({pid: ids[0] for pid in ids[1:]})
    return result


def counts(state: dict, project=None) -> dict:
    if project and project["task"] == "segmentation":
        return segmentation_counts(state)
    if project and project["task"] == "anomaly":
        return anomaly_counts(state["photos"], splits.record(state), state=state)
    if project and project["task"] == "detection":
        return detection_counts(state)
    photos = state["photos"].values()
    labels: Dict[str, int] = {name: 0 for name in state.get("labels", [])}
    for photo in photos:
        if photo["label"]:
            labels[photo["label"]] = labels.get(photo["label"], 0) + 1
    split = {name: sum(1 for p in photos if p["label"] and p.get("split") == name) for name in ("train", "val", "test")}
    return {"total": len(state["photos"]), **split, "unlabeled": sum(1 for p in photos if not p["label"]),
            "labels": dict(sorted(labels.items(), key=lambda item: item[0].casefold()))}
