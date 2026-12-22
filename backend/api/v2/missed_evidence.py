"""The record of defects a model would have passed, kept apart from what the photo's label says today.

When an evaluation or a comparison finds such a photo, the fact is appended here: the picture content, the truth at
that time (the label, and the region for boxes and masks), the model, the evaluation and its cut-off. Nobody edits
the record: the tables refuse UPDATE and DELETE, and no route writes them on a person's request.

Until two different people settle that picture as good, it counts as a defect in every later evaluation and stays in
the denominator, whatever its present label, the role of that label, an exclusion, a deletion or a new photo number
with the same content. The agreement of two people is itself a row here (``settled``), so a later rename cannot lose
it. Marks two people corrected together (``truth``) replace the recorded region.

``scan`` appends from every catalogue commit that writes a model's results. ``load`` reads the record. ``overlay``
gives the photos as evaluations, training and exports must see them.
"""
import base64
import hashlib
import io
import json
import os
import sqlite3
import time
from collections import Counter
from functools import lru_cache
from pathlib import Path

from . import store
from .errors import ApiV2Error

SUPPORTED = ("classification", "anomaly", "detection", "segmentation")
TRUTH = ("label", "boxes", "maskClasses", "maskPng", "defectPixels", "labelmeShapes", "reviewed", "reviewedBy",
         "reviewedAt")
DROPPED = ("labelCorrections", "smartProposal", "smartSeed", "ocrTranscripts", "recordedMiss")
FLAG = "recordedMiss"
RESULTS = ("frozenResults", "evaluation", "evaluations", "comparisonScores")
DETECTION_FILES = ("detection_evaluation.json", "detection_evaluation_override.json")
# A recorded region is still marked when a present box overlaps it this much, or this share of a mask region is
# still painted. Smaller corrections of the outline stay ordinary work.
MIN_OVERLAP = .5
SCHEMA = (
    """CREATE TABLE IF NOT EXISTS missed_truths(digest TEXT PRIMARY KEY, body TEXT NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS missed_defects(
        seq INTEGER PRIMARY KEY, kind TEXT NOT NULL, sha256 TEXT, pixels TEXT, photo TEXT NOT NULL, model TEXT NOT NULL,
        source TEXT NOT NULL, truth TEXT NOT NULL, at REAL NOT NULL, body TEXT NOT NULL,
        UNIQUE(kind, photo, model, source))""",
    *(f"""CREATE TRIGGER IF NOT EXISTS {table}_{verb.lower()} BEFORE {verb} ON {table}
          BEGIN SELECT RAISE(ABORT, 'the record of missed defects is append-only'); END"""
      for table in ("missed_truths", "missed_defects") for verb in ("UPDATE", "DELETE")),
    # Which results were already read, so an unchanged model costs one comparison. Not evidence.
    """CREATE TABLE IF NOT EXISTS missed_scans(job TEXT PRIMARY KEY, stamp TEXT NOT NULL, live INTEGER NOT NULL)""",
)


def _ready(db):
    return db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='missed_scans'").fetchone() is not None


def _create(db):
    for statement in SCHEMA:
        db.execute(statement)


def _encoded(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


@lru_cache(maxsize=4)
def _frozen(project_dir, digest):
    """The training or evaluation input a result was measured on. Callers only read it."""
    from . import model_manifests
    try:
        return model_manifests.read({"project_dir": project_dir}, digest)["state"]
    except (ApiV2Error, OSError, ValueError, KeyError, TypeError):
        return None


def frozen_state(project, digest):
    return _frozen(str(project["project_dir"]), digest) if digest else None


# ---------------------------------------------------------------- reading results

def _detection_files(project, model_id):
    """A changed cut-off is evaluated into a second file, which the next cut-off replaces."""
    root = Path(project.get("models_dir") or "") / model_id
    return [path for path in (root / name for name in DETECTION_FILES) if path.is_file() and not path.is_symlink()]


def _outside(project, model_id, meta):
    """What a result depends on besides the job row: the detector's files, or the cut-off in force."""
    if project["task"] == "detection":
        stats = []
        for path in _detection_files(project, model_id):
            info = path.stat()
            stats.append([path.name, info.st_mtime_ns, info.st_size])
        return json.dumps(stats) if stats else ""
    return "" if project["task"] == "classification" else repr(meta.get("review_threshold"))


def _region(row):
    keys = ("x", "y", "w", "h")
    return {k: float(row[k]) for k in keys} if all(isinstance(row.get(k), (int, float)) for k in keys) else None


def _found(project, model_id, job, meta):
    """Every photo a stored result counted as defective and the model would have passed."""
    from . import verdict
    from .anomaly import verdict as distance_verdict

    task = project["task"]
    trained = job.get("manifestDigest")
    state = frozen_state(project, trained)
    # Sorting has no good class. A later choice of one is applied to the old answers when they are read, not stored.
    roles, live = state, False
    if state is None or task == "classification" and store.normal_names(state) is None:
        roles, live = meta, state is not None
    good = ["good"] if task == "anomaly" else store.normal_names(roles) or [] if task == "classification" else []
    common = dict(manifest=trained, good=good, regions=None, label=None, live=False)

    results = [("training", job.get(key)) for key in ("frozenResults", "evaluation")]
    if task == "detection":
        for path in _detection_files(project, model_id):
            try:
                results.append(("training", json.loads(path.read_text(encoding="utf-8"))))
            except (OSError, ValueError):
                continue  # The result screen refuses the same file. The other results still count.
    cutoff = meta.get("review_threshold")
    for source, result in results:
        if not isinstance(result, dict):
            continue
        if task == "detection":
            source = f"cutoff:{result.get('confidenceThreshold')}"
        facts = dict(common, source=source, cutoff=result.get("confidenceThreshold", result.get("threshold")))
        for row in result.get("mistakes") or []:
            pid = row.get("photoId") or (row.get("photo") or {}).get("id")
            if task == "classification":
                prediction, truth = row.get("prediction"), row.get("truth")
                if prediction and truth:
                    names = verdict.project_normal_classes([prediction, truth], roles)
                    if prediction in names and truth not in names:
                        yield dict(facts, photo=pid, label=truth, live=live, good=sorted({*good, prediction}))
            elif task == "detection" and row.get("missed"):
                regions = [_region(box) for box in row["missed"]]
                yield dict(facts, photo=pid, regions=regions if all(regions) else None)
        if task == "classification" and state is not None:
            # A photo already counted by this record stays a defect even if its label became the good one.
            flagged = {pid for pid, photo in state["photos"].items() if photo.get(FLAG)}
            for row in result.get("predictionRows") or [] if flagged else ():
                if row.get("photoId") in flagged and row.get("prediction") in verdict.project_normal_classes(
                        [row["prediction"]], roles):
                    yield dict(facts, photo=row["photoId"])
        for row in result.get("photos") or []:
            defective = row.get("label") == "defect" if task == "anomaly" else row.get("defective") is True
            if not defective:
                continue
            if "OK" in (row.get("verdictAtThreshold"), row.get("verdict")):
                yield dict(facts, photo=row.get("photoId"))
            elif cutoff is not None and task in ("anomaly", "segmentation") and result.get("policyVersion") != 3:
                # The cut-off chosen since then is applied to the stored scores.
                score = row.get("score")
                at_cutoff = distance_verdict(score, cutoff) if task == "anomaly" else (
                    verdict.detection_verdict([dict(confidence=score)] if score else [], cutoff)
                    if isinstance(score, (int, float)) else None)
                if at_cutoff == "OK":
                    yield dict(facts, photo=row.get("photoId"), source=f"cutoff:{cutoff}", cutoff=cutoff)
    for key, saved in (job.get("comparisonScores") or {}).items():
        for model in (saved or {}).get("models") or []:
            for row in model.get("photos") or []:
                if row.get("missed") is True:
                    criterion = saved.get("classificationCriterion", saved.get("reviewThresholdOverride"))
                    yield dict(common, photo=row.get("photoId"), cutoff=criterion,
                               source=f"comparison:{key}:{hashlib.sha256(_encoded(criterion).encode()).hexdigest()[:12]}")
    for index, item in enumerate(job.get("evaluations") or []):
        metrics = item.get("metrics") or {}
        manifest = item.get("manifestDigest") or trained
        for row in metrics.get("photos") or []:
            if row.get("missed") is True:
                yield dict(common, photo=row.get("photoId"), source=f"evaluation:{item.get('id') or index}",
                           manifest=manifest, cutoff=None)


def _stored_photo(db, meta, pid):
    """The photo as the catalogue has it now, for results made before inputs were frozen."""
    row = db.execute("SELECT body FROM photos WHERE id=?", (pid,)).fetchone()
    if row is None and db.execute("SELECT 1 FROM sqlite_master WHERE name='excluded_photos'").fetchone():
        row = db.execute("SELECT body FROM excluded_photos WHERE id=?", (pid,)).fetchone()
    if row:
        return json.loads(row[0])
    digest = (meta.get("photoTombstones") or {}).get(pid)
    return dict(sha256=digest, label=None) if digest else None


def _rows(db, project, meta, model_id, job, known=()):
    """New record rows of one model. ``live`` rows depend on today's roles and are never stored."""
    seen = set(known)
    for fact in _found(project, model_id, job, meta):
        pid, source = fact["photo"], fact["source"]
        if not isinstance(pid, str) or (pid, source) in seen:
            continue
        seen.add((pid, source))
        state = frozen_state(project, fact["manifest"])
        photo = (state or {}).get("photos", {}).get(pid) or _stored_photo(db, meta, pid)
        if photo is None:
            continue
        truth = {k: v for k, v in photo.items() if k not in DROPPED}
        if fact["label"] and truth.get("label") != fact["label"] and state is None:
            truth["label"] = fact["label"]
        if project["task"] == "anomaly":
            truth["label"] = truth.get("label") or "defect"
        truth.setdefault("file", pid)
        yield dict(kind="missed", sha256=truth.get("sha256"), pixels=truth.get("pixelSha256"), photo=pid, model=model_id,
                   source=source, truth=truth, at=time.time(), live=fact["live"],
                   body=dict(cutoff=fact["cutoff"], manifestDigest=fact["manifest"], regions=fact["regions"],
                             good=fact["good"],
                             # When a person last said what this picture shows. A later agreement outweighs it.
                             truthAt=max(photo.get("reviewedAt") or 0, photo.get("added_at") or 0)))


def _append(db, row):
    truth = _encoded(row["truth"])
    digest = hashlib.sha256(truth.encode()).hexdigest()
    db.execute("INSERT OR IGNORE INTO missed_truths(digest,body) VALUES(?,?)", (digest, truth))
    db.execute("""INSERT OR IGNORE INTO missed_defects(kind,sha256,pixels,photo,model,source,truth,at,body)
                  VALUES(?,?,?,?,?,?,?,?,?)""",
               (row["kind"], row["sha256"], row["pixels"], row["photo"], row["model"], row["source"], digest, row["at"],
                json.dumps(row["body"], ensure_ascii=False)))


def _keep_original(project, truth):
    """The pixels must outlive an exclusion or a deletion. Results made before inputs were frozen have no copy yet."""
    from . import model_manifests
    if truth.get("sha256") and truth.get("file"):
        try:
            model_manifests.preserve(project, truth)
        except (ApiV2Error, OSError, KeyError):
            pass  # Reported as unreadable by the next evaluation, and still counted.


def _measured(project, job, outside):
    return (project.get("task") in SUPPORTED and job.get("kind") == "training"
            and (any(job.get(key) for key in RESULTS) or project["task"] == "detection" and bool(outside)))


def scan(db, project, meta, jobs, raw=None):
    """Append what the results in ``jobs`` show. Called inside the commit that writes them."""
    if "task" not in project:
        # A caller that names only the folder cannot be judged here. Forget that these results were read, so that the
        # next reading of the record, which knows the task, reads them.
        if _ready(db):
            db.executemany("DELETE FROM missed_scans WHERE job=?", [(model_id,) for model_id in jobs])
        return
    meta = {"photos": {}, **meta}  # The commit of a single job reads the settings without the photos.
    ready = None
    for model_id, job in jobs.items():
        outside = _outside(project, model_id, meta)
        if not _measured(project, job, outside):
            continue
        if ready is None:
            ready = _ready(db)
            stamps = dict(db.execute("SELECT job,stamp FROM missed_scans")) if ready else {}
        body = (raw or {}).get(model_id) or json.dumps(job)
        stamp = hashlib.blake2b(body.encode(), digest_size=16).hexdigest() + "|" + outside
        if stamps.get(model_id) == stamp:
            continue
        if not ready:
            _create(db)
            ready = True
        known = db.execute("SELECT photo,source FROM missed_defects WHERE model=? AND kind='missed'", (model_id,)).fetchall()
        live = False
        for row in _rows(db, project, meta, model_id, job, known):
            if row["live"]:
                live = True
            else:
                _append(db, row)
                _keep_original(project, row["truth"])
        db.execute("INSERT OR REPLACE INTO missed_scans(job,stamp,live) VALUES(?,?,?)", (model_id, stamp, int(live)))


def refresh(project):
    """Bring the record up to date with every stored result: at start-up, and after a detector wrote its file."""
    from . import photo_pages
    if project.get("task") not in SUPPORTED:
        return
    with store.project_lock(project), photo_pages.connection(project) as db:
        if _ready(db):
            _create(db)  # Each table and each trigger that refuses changes is put back by itself if it is missing.
        meta, _ = photo_pages.metadata(db)
        raw = {jid: body for jid, body in db.execute("SELECT id,body FROM jobs")}
        scan(db, project, meta, {jid: json.loads(body) for jid, body in raw.items()}, raw)


def agree(state, kind, photo_id, photo, request_id, asked, confirmed):
    """Two different people decided what this picture shows. Stored by ``settle`` in the same commit."""
    state.setdefault("missedAgreements", []).append(dict(
        kind=kind, sha256=photo.get("sha256"), pixels=photo.get("pixelSha256"), photo=photo_id, model="", source=request_id,
        truth={k: v for k, v in photo.items() if k not in DROPPED}, at=time.time(),
        body=dict(requestedBy=asked, confirmedBy=confirmed, requestId=request_id)))


def settle(db, state):
    agreements = state.pop("missedAgreements", None)
    if agreements:
        _create(db)
        for row in agreements:
            _append(db, row)


# ---------------------------------------------------------------- the record of one picture

class Record:
    """Everything recorded about one picture content."""

    def __init__(self):
        self.rows, self.settled, self.agreed = [], None, None

    def add(self, row):
        if row["kind"] == "missed":
            self.rows.append(row)
        elif row["kind"] == "settled":
            self.settled = row
        else:
            self.agreed = row

    @property
    def active(self):
        """Misses found on a truth that no agreement of two people has replaced since."""
        after = self.settled["at"] if self.settled else 0
        return [row for row in self.rows if not after or row["body"]["truthAt"] > after]

    def _marks(self):
        """``(truth, regions)`` pairs that still have to be marked."""
        agreed = self.agreed if self.agreed and (not self.settled or self.agreed["at"] > self.settled["at"]) else None
        rows = [row for row in self.active if not agreed or row["body"]["truthAt"] > agreed["at"]]
        return [*([(agreed["truth"], None)] if agreed else []), *((r["truth"], r["body"]["regions"]) for r in rows)]

    @property
    def truth(self):
        """What the picture shows according to the record: the marks two people agreed on, or the latest miss."""
        agreed = [self.agreed] if self.agreed and (not self.settled or self.agreed["at"] > self.settled["at"]) else []
        return max([*agreed, *self.active], key=lambda row: (row["body"].get("truthAt", row["at"]), row["at"]))["truth"]

    @property
    def last(self):
        return self.active[-1]

    @property
    def good(self):
        return {name.casefold() for row in self.active for name in row["body"]["good"]}

    @property
    def evaluated_label(self):
        return self.last["truth"].get("label")


class Evidence:
    def __init__(self):
        self.records, self.names = {}, {}

    def add(self, row):
        keys = [key for key in (row["sha256"], row["pixels"] and "pixels:" + row["pixels"], "photo:" + row["photo"]) if key]
        root = next((self.names[key] for key in keys if key in self.names), keys[0])
        self.names.update(dict.fromkeys(keys, root))
        self.records.setdefault(root, Record()).add(row)

    def of(self, photo_id, photo=None):
        """The open record of this picture, found by its content and by its photo number."""
        photo = photo or {}
        for key in (photo.get("sha256"), photo.get("pixelSha256") and "pixels:" + photo["pixelSha256"],
                    photo_id and "photo:" + photo_id):
            record = self.records.get(self.names.get(key)) if key else None
            if record and record.active:
                return record
        return None

    def unsettled(self):
        return [record for record in self.records.values() if record.active]


def load(project, state, db=None):
    """The record, after adding results that no commit has read yet (a detector's own file, an upgraded project)."""
    from . import photo_pages
    evidence = Evidence()
    if project.get("task") not in SUPPORTED:
        return evidence
    if db is None:
        with photo_pages.connection(project) as opened:
            return load(project, state, opened)
    from .approval_revision import previewing
    ready = _ready(db)
    scans = {job: (stamp, live) for job, stamp, live in db.execute("SELECT * FROM missed_scans")} if ready else {}
    rows = []
    for model_id, job in state["jobs"].items():
        outside = _outside(project, model_id, state)
        if not _measured(project, job, outside):
            continue
        stamp, live = scans.get(model_id, (None, 0))
        if live or stamp is None or stamp.partition("|")[2] != outside:
            if not live and not previewing.get():
                scan(db, project, state, {model_id: job})
                ready = ready or _ready(db)
                live = ready and (db.execute("SELECT live FROM missed_scans WHERE job=?", (model_id,)).fetchone() or [0])[0]
            if live or previewing.get():
                known = db.execute("SELECT photo,source FROM missed_defects WHERE model=?", (model_id,)) if ready else ()
                rows.extend(_rows(db, project, state, model_id, job, known))
    if ready:
        truths = {}
        for kind, sha, pixels, photo, model, source, truth, at, body in db.execute(
                "SELECT kind,sha256,pixels,photo,model,source,truth,at,body FROM missed_defects ORDER BY seq"):
            if truth not in truths:
                truths[truth] = json.loads(db.execute("SELECT body FROM missed_truths WHERE digest=?", (truth,)).fetchone()[0])
            evidence.add(dict(kind=kind, sha256=sha, pixels=pixels, photo=photo, model=model, source=source,
                              truth=truths[truth], at=at, body=json.loads(body)))
    for row in rows:
        evidence.add(row)
    return evidence


def hashes(project):
    """Contents whose original pixels must be kept."""
    from . import photo_pages
    with photo_pages.connection(project) as db:
        return {row[0] for row in db.execute("SELECT DISTINCT sha256 FROM missed_defects WHERE sha256 IS NOT NULL")} \
            if _ready(db) else set()


# ---------------------------------------------------------------- does the present label still show the defect

def _overlap(a, b):
    w = min(a["x"] + a["w"], b["x"] + b["w"]) - max(a["x"], b["x"])
    h = min(a["y"] + a["h"], b["y"] + b["h"]) - max(a["y"], b["y"])
    shared = max(0, w) * max(0, h)
    whole = a["w"] * a["h"] + b["w"] * b["h"] - shared
    return shared / whole if whole > 0 else 0


def _painted(photo):
    import numpy as np
    from PIL import Image
    if not photo.get("maskPng"):
        return None
    with Image.open(io.BytesIO(base64.b64decode(photo["maskPng"]))) as image:
        return np.asarray(image) > 0


def _masks_cover(truth, photo):
    if truth.get("maskPng") and truth["maskPng"] == photo.get("maskPng"):
        return True  # Unchanged marks need no decoding, which takes 0.1 s for a 12-megapixel mask.
    import cv2
    import numpy as np
    wanted, present = _painted(truth), _painted(photo)
    if wanted is None:
        return bool(photo.get("defectPixels"))
    if present is None or present.shape != wanted.shape:
        return False
    count, regions = cv2.connectedComponents(wanted.astype(np.uint8))
    return all(present[regions == n].mean() >= MIN_OVERLAP for n in range(1, count))


def confirmed(project, photo):
    """The photo carries a finished label, not a cleared one or a draft."""
    if project["task"] in ("classification", "anomaly"):
        return bool(photo.get("label"))
    return bool(photo.get("reviewed"))


def shows_defect(project, state, record, photo):
    """The photo's own label still says what the record says: defective, and in the recorded places."""
    task = project["task"]
    if not confirmed(project, photo):
        return False
    if task == "anomaly":
        return photo["label"] != "good"
    if task == "classification":
        from . import verdict
        label = photo["label"]
        return label.casefold() not in record.good and label not in verdict.project_normal_classes([label], state)
    if task == "segmentation":
        return bool(photo.get("defectPixels")) and all(_masks_cover(truth, photo) for truth, _ in record._marks())
    boxes = photo.get("boxes") or []
    return bool(boxes) and all(any(_overlap(region, box) >= MIN_OVERLAP for box in boxes)
                               for truth, regions in record._marks() for region in regions or truth.get("boxes") or [])


# ---------------------------------------------------------------- the photos as evaluations must see them

def present_name(state, name, names=None):
    """A recorded class under its present name. Renames made before they were logged leave the old name."""
    names = store.all_labels(state) if names is None else names
    if name in names:
        return name
    current = name
    for old, new in state.get("labelRenames") or []:
        if old == current:
            current = new
    return current if current in names else name


def renamed(state, photo):
    """The marks of an older record with today's class names."""
    names = store.all_labels(state)
    name = lambda value: present_name(state, value, names)
    photo = dict(photo)
    if photo.get("label"):
        photo["label"] = name(photo["label"])
    if photo.get("boxes"):
        photo["boxes"] = [dict(box, cls=name(box["cls"])) for box in photo["boxes"]]
    if photo.get("maskClasses"):
        photo["maskClasses"] = [name(cls) for cls in photo["maskClasses"]]
        pixels = Counter()
        for cls, count in (photo.get("defectPixels") or {}).items():
            pixels[name(cls)] += count
        photo["defectPixels"] = dict(pixels)
    return photo


def restore_marks(state, record, photo):
    """Give a new copy of a recorded picture the recorded marks instead of the ones it arrived with."""
    truth = renamed(state, record.truth)
    for key in TRUTH:
        photo.pop(key, None)
    photo.update({key: truth[key] for key in TRUTH if key in truth}, reviewed=True)
    photo.setdefault("label", None)
    names = state.setdefault("labels", [])
    names.extend(cls for cls in dict.fromkeys([*(box["cls"] for box in photo.get("boxes") or []),
                                               *(photo.get("maskClasses") or [])]) if cls not in names)


def names_in_use(project, state):
    """Classes that an open record or an open request still needs: deleting one would leave its truth without a name."""
    from .label_requests import open_requests, saved_original
    if project.get("task") not in SUPPORTED:
        return set()
    photos = [record.truth for record in load(project, state).unsettled()]
    photos.extend(saved_original(project, identifier) for identifier in open_requests(state))
    names = set()
    for photo in photos:
        photo = renamed(state, photo)
        names.update(filter(None, [photo.get("label")]), (box["cls"] for box in photo.get("boxes") or []),
                     photo.get("defectPixels") or {})
    return names


def _reason(project, photo):
    if photo is None:
        return "removed"
    if not confirmed(project, photo):
        return "unlabelled"
    if project["task"] in ("detection", "segmentation") and (photo.get("boxes") or photo.get("defectPixels")):
        return "moved"
    return "good"


def counted(project, state, record, photo_id, photo, *, carried=False):
    """The photo as evaluations count it, marked with why the record was used instead of the present label."""
    from .model_manifests import object_path
    own = photo is not None and shows_defect(project, state, record, photo)
    if own:
        row = dict(photo)  # Unchanged apart from the mark: the split digest of a trained model must still match.
    else:
        truth = renamed(state, record.truth)
        row = {k: v for k, v in (photo or truth).items() if k not in (*TRUTH, *DROPPED)}
        row.update({key: truth[key] for key in TRUTH if key in truth})
        if project["task"] in ("detection", "segmentation"):
            row["reviewed"] = True
        if row.get("label") and (photo is None or row["label"] != photo.get("label")):
            # The frozen copy is stored by label folder and file name: never on top of another photo.
            stem, suffix = os.path.splitext(row["file"])
            row.update(storageFolder=store.class_folder(row["label"]), file=f"{stem}-{photo_id[-8:]}{suffix}")
        for key in ("sha256", "width", "height", "name"):
            row.setdefault(key, record.truth.get(key))
        row.setdefault("revision", 0)
        row.setdefault("split", None)
    digest = row.get("sha256") or record.truth.get("sha256")
    try:
        readable = object_path(project, digest or "").is_file()
    except ApiV2Error:
        readable = False
    if not readable and photo is not None:
        _keep_original(project, photo)
        readable = bool(digest) and object_path(project, digest).is_file()
    row[FLAG] = dict(count=len(record.active), reason=None if own else _reason(project, photo),
                     # What the photo says today, so that the next evaluation can tell what changed since.
                     **({"present": {key: photo[key] for key in TRUTH if key in photo}}
                        if not own and photo is not None and confirmed(project, photo) else {}),
                     **({"carried": True} if carried else {}), **({} if readable else {"unreadable": True}))
    return row


def present(row):
    """What the label of an evaluated photo said at that time; None when it was not in the project or not finished."""
    flags = row.get(FLAG)
    if not flags:
        return row
    return flags.get("present") if flags.get("reason") else {k: v for k, v in row.items() if k != FLAG}


def flag(photo, key):
    return bool(((photo or {}).get(FLAG) or {}).get(key))


def overlay(project, state, db=None):
    """A copy of ``state`` for training and exports: marks being corrected are not truth yet, and a recorded miss
    stays a defect."""
    from .label_requests import original_photos
    if project.get("task") not in SUPPORTED:
        return state
    photos = original_photos(project, state)
    evidence = load(project, state, db)
    labels = list(state.get("labels") or [])
    for photo_id, photo in photos.items():
        record = evidence.of(photo_id, photo)
        if record:
            photos[photo_id] = row = counted(project, state, record, photo_id, photo)
            labels.extend(box["cls"] for box in row.get("boxes") or [] if box["cls"] not in labels)
            labels.extend(cls for cls in row.get("defectPixels") or {} if cls not in labels)
    return dict(state, photos=photos, **({"labels": labels} if labels or "labels" in state else {}))


def trainable(project, state):
    """The photos a new model may learn from. A recorded miss whose class has the good role today would be learned as
    good: it is held out instead, like one that left the project (``left_out``)."""
    from . import verdict
    if project.get("task") != "classification":
        return state
    photos = {pid: photo for pid, photo in state["photos"].items()
              if not (photo.get(FLAG) and photo.get("label")
                      and photo["label"] in verdict.project_normal_classes([photo["label"]], state))}
    return dict(state, photos=photos) if len(photos) < len(state["photos"]) else state


def mistake_kinds(project, entry, live, mistakes):
    """Which stored mistakes were passed defects, by the good class of that time and not by today's."""
    from .verdict import project_normal_classes
    trained = frozen_state(project, entry.get("manifestDigest"))
    roles = trained if trained is not None and store.normal_names(trained) is not None else live
    names = project_normal_classes({row[key] for row in mistakes for key in ("truth", "prediction") if row.get(key)}, roles)
    if not names:
        return mistakes
    kinds = {(False, True): "missed", (True, False): "falseAlarm"}
    return [dict(row, kind=kinds.get((row.get("truth") in names, row.get("prediction") in names), "other"))
            for row in mistakes]


def left_out(project, state):
    """Recorded misses whose photo is no longer in the project, or not in ``trainable``. A new model's input keeps them as held-out photos, so
    that its evaluations still count them; it does not learn from them."""
    evidence = load(project, state)
    present = {id(record) for pid, photo in state["photos"].items() if (record := evidence.of(pid, photo))}
    split = "test" if any(photo.get("split") == "test" for photo in state["photos"].values()) else "val"
    rows = {}
    for record in evidence.unsettled():
        photo_id = record.last["photo"]
        if id(record) in present or photo_id in state["photos"] or record.truth.get("sha256") in state.get("fieldHoldout", {}):
            continue
        rows[photo_id] = dict(counted(project, state, record, photo_id, None, carried=True), split=split)
    return rows
