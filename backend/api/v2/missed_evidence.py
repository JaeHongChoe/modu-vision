"""The record of defects a model would have passed, kept apart from what the photo's label says today.

When an evaluation or a comparison finds such a photo, the fact is appended here: the picture content, the truth at
that time (the label, and the region for boxes and masks), the model, the evaluation and its cut-off. Nobody edits
the record: the tables refuse UPDATE and DELETE, and no route writes them on a person's request.

Until two different people settle that picture as good, it counts as a defect in every later evaluation and stays in
the denominator, whatever its present label, the role of that label, an exclusion, a deletion or a new photo number
with the same content. The agreement of two people is itself a row here (``settled``), so a later rename cannot lose
it. Marks two people corrected together (``truth``) replace the recorded region.

``scan`` appends from every catalogue commit that writes a model's results. What is a miss under today's good label is in
the record, whichever model found it: a change of the good label reads every stored result again, before it takes the
project (``reads_first``), and appends what was found in its own commit. ``load`` reads the record. ``overlay`` gives the
photos as evaluations, training and exports must see them.

One result, or one row of the record, that cannot be interpreted holds its own name and stops nothing else: no save, no
list, no evaluation and no start (``name_it``). It counts on the strict side: a miss whose marks cannot be read stays a
miss, an agreement whose two people cannot be read ends nothing, and a model with a result nobody can read is named with
every new evaluation.
"""
import base64
import hashlib
import io
import json
import logging
import os
import re
import sqlite3
import threading
import time
from collections import Counter
from contextvars import ContextVar
from functools import lru_cache, wraps
from pathlib import Path

from . import label_names, result_agreement, store
from .errors import ApiV2Error, storage_full
from .result_agreement import answered, photo_of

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
ODD = (AttributeError, IndexError, KeyError, TypeError, ValueError)  # as decision_records.ODD: a record of another form
CHUNK = 20  # Results read between two commits after a start.
TRY_AGAIN = "잠시 뒤 다시 시도하십시오. 같은 문제가 계속되면 서버 관리자에게 문의하십시오."
_named = set()
_late = {}  # Projects whose results are read again after this start (``start_reading``), by the folder of their catalogue.
_ahead = ContextVar("missed_evidence_ahead", default=None)  # What the act in progress has read (``reads_first``).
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


def name_it(project, what):
    """A record that cannot be interpreted is in the log once, with its project where the caller knows it."""
    where = Path(project["project_dir"]).name if project else "-"
    if (where, what) not in _named and len(_named) < 1000:
        _named.add((where, what))
        logging.getLogger(__name__).warning("Project %s: %s cannot be interpreted. It is held and everything else goes on",
                                            where, what, exc_info=True)


def or_unknown(project, model_id, read, unknown=None):
    """What ``read`` says of a model, or ``unknown`` if its stored results cannot be interpreted. For a page that has other
    models or projects to show too: it never fails because of one of them."""
    try:
        return read()
    except (OSError, *ODD):
        name_it(project, f"a stored result of model {model_id}")
        return unknown


def rows_of(db, table, columns, rest="", values=()):
    """Rows whose texts are read as bytes. SQLite refuses a whole reading for one text that is not UTF-8. A key comes back
    with the unreadable characters replaced, and so matches nothing; ``body`` comes back as bytes, which ``json.loads``
    refuses with one of ``ODD``."""
    read = ",".join(f"CASE typeof({name}) WHEN 'text' THEN CAST({name} AS BLOB) ELSE {name} END" for name in columns)
    for row in db.execute(f"SELECT {read} FROM {table} {rest}", values):
        yield tuple(value.decode("utf-8", "replace") if isinstance(value, bytes) and column != "body" else value
                    for column, value in zip(columns, row))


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


def _good_names(meta):
    """The good label of today with its earlier names, as the mark of a reading keeps it; "" while there is none."""
    recorded = meta.get("normal_label")
    return _encoded(sorted({store.role_key(name) for name in (recorded, *meta.get("normal_aliases", []))})) if recorded else ""


def _covers(project, stamp, outside):
    """The results marked with ``stamp`` were read under conditions that show every miss of today's. A miss needs a
    prediction with the good label, so a good label that is cleared, or that loses an earlier name, adds none."""
    read = stamp.partition("|")[2]
    try:
        return read == outside or project["task"] == "classification" and (
            not outside or set(json.loads(outside)) <= set(json.loads(read)))
    except ODD:
        return False


def _outside(project, model_id, meta):
    """What a result depends on besides the job row: the detector's files, the cut-off in force, or the good label."""
    if project["task"] == "classification":
        return _good_names(meta)
    if project["task"] == "detection":
        stats = []
        for path in _detection_files(project, model_id):
            info = path.stat()
            stats.append([path.name, info.st_mtime_ns, info.st_size])
        return json.dumps(stats) if stats else ""
    return repr(meta.get("review_threshold"))


def _region(row):
    keys = ("x", "y", "w", "h")
    return {k: float(row[k]) for k in keys} if all(isinstance(row.get(k), (int, float)) for k in keys) else None


@lru_cache(maxsize=8)
def _detector_file(path, changed, size):
    """The stored evaluation of a detector. Callers only read it."""
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _is_defect(task, row):
    """What the evaluation says about the photo; one that does not say it cannot be read."""
    if task == "detection":
        return row.get("defective") is True  # Its misses are in ``mistakes``.
    if task == "anomaly":
        return {"good": False, "defect": True}[row["label"]]
    if type(row["defective"]) is not bool:
        raise ValueError("defective")
    return row["defective"]


def with_photos(project, digest, result):
    """The stored result with the photo of every row. The one form without them is a patch classification of an earlier
    version; the training input frozen with the model says which photo has the label and the file name of the row."""
    if project["task"] == "classification" and result.get("family") == "patch" and not all(
            photo_of(row) for key in ("photos", "mistakes") for row in result.get(key) or ()):
        from .patch_family import evaluation_photos
        return evaluation_photos(project, digest, result)
    return result


def _missed_later(row):
    """Whether a later evaluation says that the model missed this photo."""
    if type(row["photoId"]) is not str or type(row.get("missed")) not in (bool, type(None)):
        raise ValueError("row")
    return row.get("missed")


def _found(project, model_id, job, meta, odd, *, only_form=False):
    """Every photo a stored result counted as defective and the model would have passed. A row, or a whole result, that
    cannot be interpreted, or whose parts contradict each other, is named in ``odd``; the others are read. ``only_form``:
    the caller wants ``odd``, which depends neither on the good label nor on the photos of the training."""
    from . import verdict
    from .anomaly import verdict as distance_verdict

    def each(what, rows, read):
        try:
            rows = list(rows() or ())
        except ODD:
            odd.append(what)
            return
        for row in rows:
            try:
                fact = read(row)
            except ODD:
                odd.append(what)
                continue
            if fact and isinstance(fact["photo"], str):
                yield fact
            elif fact:
                odd.append(what)  # A missed defect, and nobody can say of which photo.

    task = project["task"]
    trained = job.get("manifestDigest")
    state = None if only_form else frozen_state(project, trained)
    # The good class the model was trained with, if it had one, and the one of today: what the result page counts as a
    # miss under today's good label is a miss, whichever class was good before (R169).
    readings = [names for names in (store.normal_names(roles) for roles in (state, meta) if roles is not None)
                if names is not None] if task == "classification" else []
    good = ["good"] if task == "anomaly" else next(iter(readings), [])
    common = dict(manifest=trained, good=good, regions=None, label=None)

    def normal(names, *classes):
        return verdict.normal_classes(classes, names, None, fallback_unmatched=False)

    results = [("training", job.get(key)) for key in ("frozenResults", "evaluation")]
    if task == "detection":
        for path in _detection_files(project, model_id):
            try:
                info = path.stat()
                results.append(("training", _detector_file(str(path), info.st_mtime_ns, info.st_size)))
            except (OSError, ValueError):
                odd.append(path.name)  # The result screen refuses the same file. The other results still count.
    cutoff = meta.get("review_threshold")
    for source, result in results:
        if not isinstance(result, dict):
            if result is not None:
                odd.append(source)
            continue
        if task == "detection":
            source = f"cutoff:{result.get('confidenceThreshold')}"
        facts = dict(common, source=source, cutoff=result.get("confidenceThreshold", result.get("threshold")))
        try:
            result = with_photos(project, trained, result)
            result_agreement.check(task, result)
        except (ApiV2Error, OSError, *ODD):
            odd.append(source)

        def mistake(row):
            pid = photo_of(row)
            if task == "classification":
                if result_agreement.unanswered(result, row):
                    return None
                truth, prediction = answered(row)
                for names in readings:
                    if normal(names, prediction, truth) == {prediction}:
                        return dict(facts, photo=pid, label=truth, good=sorted({*names, prediction}))
            elif task == "detection" and row.get("missed"):
                regions = [_region(box) for box in row["missed"]]
                return dict(facts, photo=pid, regions=regions if all(regions) else None)

        def flagged():
            # A photo already counted by this record stays a defect even if its label became the good one.
            known = {pid for pid, photo in state["photos"].items() if photo.get(FLAG)}
            return [row for row in result.get("predictionRows") or () if row.get("photoId") in known] if known else ()

        def passed(row):
            if any(normal(names, row["prediction"]) for names in readings):
                return dict(facts, photo=row["photoId"])

        def judged(row):
            if not _is_defect(task, row):
                return None
            if "OK" in (row.get("verdictAtThreshold"), row.get("verdict")):
                return dict(facts, photo=row.get("photoId"))
            if cutoff is not None and task in ("anomaly", "segmentation") and result.get("policyVersion") != 3:
                # The cut-off chosen since then is applied to the stored scores.
                score = row.get("score")
                at_cutoff = distance_verdict(score, cutoff) if task == "anomaly" else (
                    verdict.detection_verdict([dict(confidence=score)] if score else [], cutoff)
                    if isinstance(score, (int, float)) else None)
                if at_cutoff == "OK":
                    return dict(facts, photo=row.get("photoId"), source=f"cutoff:{cutoff}", cutoff=cutoff)

        if not (only_form and task == "classification"):  # ``check`` has asked each of them.
            yield from each(source, lambda: result.get("mistakes"), mistake)
        if task == "classification":
            yield from each(source, lambda: result.get("predictionRows"), lambda row: answered(row) and None)
        if task == "classification" and state is not None:
            yield from each(source, flagged, passed)
        yield from each(source, lambda: result.get("photos"), judged)

    def compared():
        return [(key, saved, row) for key, saved in (job.get("comparisonScores") or {}).items()
                for model in (saved or {}).get("models") or [] for row in model.get("photos") or []]

    def comparison(item):
        key, saved, row = item
        if row.get("missed") is True:
            criterion = saved.get("classificationCriterion", saved.get("reviewThresholdOverride"))
            return dict(common, photo=row.get("photoId"), cutoff=criterion,
                        source=f"comparison:{key}:{hashlib.sha256(_encoded(criterion).encode()).hexdigest()[:12]}")

    yield from each("comparisonScores", compared, comparison)
    evaluations = job.get("evaluations") or []
    if not isinstance(evaluations, list):
        odd.append("evaluations")
        evaluations = []
    for index, item in enumerate(evaluations):
        def evaluated(row):
            if _missed_later(row):
                return dict(common, photo=row.get("photoId"), source=f"evaluation:{item.get('id') or index}",
                            manifest=item.get("manifestDigest") or trained, cutoff=None)

        yield from each(f"evaluation {index + 1}", lambda: (item.get("metrics") or {}).get("photos"), evaluated)


UNREAD_KINDS = ("training", "reevaluation", "comparison")  # The first one has the model's own files too.


def _number(value, *, missing=False):
    if not (missing and value is None or type(value) in (int, float)):
        raise ValueError("number")
    return value


def _counted(classes):
    for name in classes:
        for key in ("found", "missed"):
            _number(classes[name][key])


def _photo_rows(task, rows):
    for row in rows:
        _is_defect(task, row)
        if row["split"] not in ("train", "val", "test"):
            raise ValueError("split")
        _number(row["score"], missing=True)
        if task == "segmentation" and "perClass" in row:
            _counted(row["perClass"])
            result_agreement.segmented(row)


def _detector_scores(task, result):
    _counted(result.get("perClass") or {})
    for _, score, overflow in result.get("validationScores") or ():
        _number(score, missing=True)
        _number(overflow, missing=True)


def _class_scores(task, rows):
    for truth, prediction, score in rows:
        answered(dict(truth=truth, prediction=prediction))
        _number(score)


# What the training leaves beside the model, and what every reader of such a file relies on.
OWN_FILES = {"validation_scores.json": _class_scores, "segmentation-results.json": _photo_rows,
             "anomaly-results.json": _photo_rows, "patch-results.json": _photo_rows,
             **dict.fromkeys(DETECTION_FILES, _detector_scores)}


def _own_files(project, model_id, odd):
    """Name in ``odd`` each result file of the model that its readers could not use. A file that is not there is not named."""
    root = Path(project.get("models_dir") or "") / model_id
    for name, check in OWN_FILES.items():
        path = root / name
        try:
            if path.is_file() and not path.is_symlink():
                info = path.stat()
                check("patch" if name.startswith("patch") else project["task"],
                      _detector_file(str(path), info.st_mtime_ns, info.st_size))
        except (OSError, *ODD):
            odd.append(name)


def evaluation_shown(project, item, *, rows=True):
    """A later evaluation of a model as the pages show it, or None if it cannot be read. One whose misses can be counted
    and whose photos cannot be shown is shown without them. ``rows=False`` leaves the photos to the caller: ``unreadable``
    has asked each of them already, and a line asks that for every part."""
    from .inspection_region import history_record
    from .response_models import ManifestEvaluation
    try:
        shown = history_record(project, item)
        metrics = shown["metrics"]
        alone = dict(shown, metrics=dict(metrics, photos=None)) if isinstance(metrics, dict) else shown
        ManifestEvaluation.model_validate(alone)
        if not rows or alone is shown:
            return shown
        for row in metrics.get("photos") or ():
            _missed_later(row)
    except (OSError, *ODD):
        return None
    try:
        ManifestEvaluation.model_validate(shown)
        return shown
    except ODD:
        return alone


def unreadable(project, model_id, entry):
    """Which of this model's stored results have a part that cannot be interpreted. Nobody can say how many defects such a
    model missed: its numbers are unknown, never zero. Read from the results themselves, not from the marks of the last
    reading, so it holds whoever damaged them and whenever."""
    if project.get("task") not in SUPPORTED:
        return []
    odd = []
    try:
        for _ in _found(project, model_id, entry, {}, odd, only_form=True):
            pass
        if entry.get("resultSummary") and not entry.get("deletedAt"):  # The only result of some older models.
            for _ in _found(dict(project, models_dir=None), model_id, dict(
                    frozenResults=entry["resultSummary"], manifestDigest=entry.get("manifestDigest")), {}, odd, only_form=True):
                pass
    except (OSError, *ODD):
        odd.append("training")
    _own_files(project, model_id, odd)
    if "evaluations" not in odd:
        odd.extend("evaluation" for item in entry.get("evaluations") or () if evaluation_shown(project, item, rows=False) is None)
    kinds = {"reevaluation" if name.startswith("evaluation") else "comparison" if name == "comparisonScores" else "training"
             for name in odd}
    return [kind for kind in UNREAD_KINDS if kind in kinds]


def readable_rows(project, result):
    """The stored result without the rows that cannot be interpreted, for a page that shows the others."""
    def named(row):
        if project["task"] in ("detection", "segmentation") and not isinstance(row["photoId"], str):
            raise ValueError("photo")  # Its page draws the marks of the photo.

    checks = dict(mistakes=answered if project["task"] == "classification" else named,
                  photos=lambda row: (named(row), _is_defect(project["task"], row)))

    def kept(rows, check):
        for row in rows if isinstance(rows, list) else ():
            try:
                check(row)
            except ODD:
                continue
            yield row

    return {**result, **{key: list(kept(result[key], check)) for key, check in checks.items() if result.get(key) is not None}}


def _stored_photo(db, meta, pid):
    """The photo as the catalogue has it now, for results made before inputs were frozen."""
    row = db.execute("SELECT body FROM photos WHERE id=?", (pid,)).fetchone()
    if row is None and db.execute("SELECT 1 FROM sqlite_master WHERE name='excluded_photos'").fetchone():
        row = db.execute("SELECT body FROM excluded_photos WHERE id=?", (pid,)).fetchone()
    if row:
        return json.loads(row[0])
    digest = (meta.get("photoTombstones") or {}).get(pid)
    return dict(sha256=digest, label=None) if digest else None


def _rows(db, project, meta, model_id, job, known, odd):
    """New record rows of one model. What cannot be interpreted is named in ``odd``."""
    seen = set(known)
    try:
        for fact in _found(project, model_id, job, meta, odd):
            pid, source = fact["photo"], fact["source"]
            if not isinstance(pid, str) or (pid, source) in seen:
                continue
            seen.add((pid, source))
            try:
                row = _row(db, project, meta, model_id, fact)
            except ODD:
                odd.append(source)
                continue
            if row:
                yield row
    except Exception as exc:
        # Not the form of a result, which is ``odd``. Whoever needs the record cannot go on without this one: name it.
        if isinstance(exc, ApiV2Error) or storage_full(exc, project.get("project_dir")):
            raise
        logging.getLogger(__name__).exception("Project %s: the results of model %s could not be read",
                                              Path(project["project_dir"]).name, model_id)
        raise ApiV2Error(503, "missed_results_unreadable",
                         f"{_named_models(project, {'jobs': {model_id: job}}, [model_id])}의 저장된 평가를 읽지 못해 놓친 불량을 "
                         f"확인하지 못했습니다. 확인하기 전에는 작업을 마칠 수 없습니다. {TRY_AGAIN}",
                         details={"modelIds": [model_id]}) from exc


def _row(db, project, meta, model_id, fact):
    pid, source = fact["photo"], fact["source"]
    state = frozen_state(project, fact["manifest"])
    photo = (state or {}).get("photos", {}).get(pid) or _stored_photo(db, meta, pid)
    if photo is None:
        return None
    truth = {k: v for k, v in photo.items() if k not in DROPPED}
    if fact["label"] and truth.get("label") != fact["label"] and state is None:
        truth["label"] = fact["label"]
    if project["task"] == "anomaly":
        truth["label"] = truth.get("label") or "defect"
    truth.setdefault("file", pid)
    return dict(kind="missed", sha256=truth.get("sha256"), pixels=truth.get("pixelSha256"), photo=pid, model=model_id,
                source=source, truth=truth, at=time.time(),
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
        except (ApiV2Error, OSError, *ODD):
            pass  # Reported as unreadable by the next evaluation, and still counted.


def _measured(project, job, outside):
    return (project.get("task") in SUPPORTED and job.get("kind") == "training"
            and (any(job.get(key) for key in RESULTS) or project["task"] == "detection" and bool(outside)))


def reading(project):
    """After an update the results of this project are being read again: more misses may be found."""
    return str(store.v2_dir(project)) in _late


def scan(db, project, meta, jobs, raw=None, late=False, failed=None):
    """Append what the results in ``jobs`` show. Called inside the commit that writes them or changes the good label.
    A commit leaves what is read after the start to that reading (``late``), and takes what ``reads_first`` has read."""
    if "task" not in project:
        # A caller that names only the folder cannot be judged here. Forget that these results were read, so that the
        # next reading of the record, which knows the task, reads them.
        if _ready(db):
            db.executemany("DELETE FROM missed_scans WHERE job=?", [(model_id,) for model_id in jobs])
        return
    ahead = _ahead.get().get(_good_names(meta), {}) if _ahead.get() and not late else {}
    # Written at the end: reading many results takes long, and nobody else can write to the catalogue meanwhile.
    read = list(_read(db, project, meta, jobs, raw, ahead, not late and reading(project), failed))
    if read and not _ready(db):
        _create(db)
    for model_id, stamp, rows, odd in read:
        for row in rows:
            _append(db, row)
        # ``live``: a part of these results cannot be interpreted. They are read again with every reading of the record,
        # and the reader is told so.
        db.execute("INSERT OR REPLACE INTO missed_scans(job,stamp,live) VALUES(?,?,?)", (model_id, stamp, int(odd)))


def _read(db, project, meta, jobs, raw, ahead, leave=False, failed=None):
    """``(model, mark, new rows, odd)`` of each result that is not read under these conditions yet. ``ahead`` has what
    was read already, or None for a model whose reading failed. ``leave``: only new results are read. ``failed`` is told
    a model whose reading raises, and the others go on."""
    meta = {**meta, "photos": {}}  # Only the settings are needed. Looking for a label among all photos takes long.
    ready = _ready(db)
    stamps = dict(rows_of(db, "missed_scans", ("job", "stamp"))) if ready else {}
    for model_id, job in jobs.items():
        try:
            outside = _outside(project, model_id, meta)
            if not _measured(project, job, outside):
                continue
        except (OSError, *ODD):
            name_it(project, f"the results of model {model_id}")  # Not marked as read: every reading tries it again.
            continue
        body = (raw or {}).get(model_id) or json.dumps(job)
        if project["task"] == "classification" and any(
                isinstance(job.get(key), dict) and job[key].get("family") == "patch" for key in RESULTS):
            body += "with_photos"  # Earlier versions marked these as read and passed over every row.
        digest = hashlib.blake2b(body.encode(), digest_size=16).hexdigest()
        stored, stamp = stamps.get(model_id, ""), f"{digest}|{outside}"
        if stored.partition("|")[0] == digest and (leave or _covers(project, stored, outside)
                                                   or ahead.get(model_id, stamp) is None):
            continue
        if (ahead.get(model_id) or ("",))[0] == stamp:
            _, rows, odd = ahead[model_id]
        else:
            known = list(rows_of(db, "missed_defects", ("photo", "source"), "WHERE model=? AND kind='missed'",
                                 (model_id,))) if ready else ()
            odd = []
            try:
                rows = list(_rows(db, project, meta, model_id, job, known, odd))
            except Exception:
                if failed is None:
                    raise
                failed(model_id)
                continue
        for row in rows:
            _keep_original(project, row["truth"])
        yield model_id, stamp, rows, bool(odd)


class ReadFirst(Exception):
    """The act needs every stored result read under the good label of ``meta``, and has the project locked."""

    def __init__(self, meta):
        super().__init__("the stored results have to be read first")
        self.meta = meta


def _unread(project, state):
    """The models of a classification project whose stored results were not read under the good label of ``state``."""
    from . import photo_pages
    good, found = _good_names(state), []
    with photo_pages.connection(project) as db:
        stamps = dict(rows_of(db, "missed_scans", ("job", "stamp"))) if _ready(db) else {}
    for model_id, job in state["jobs"].items():
        try:
            if _measured(project, job, good) and not (model_id in stamps and _covers(project, stamps[model_id], good)):
                found.append(model_id)
        except ODD:
            continue  # ``scan`` names it.
    return found


def require_read(project, state):
    """Called by an act of ``reads_first`` with the good label it finds and with the one it is about to save, before it
    writes anything. Nothing happens if every stored result was read under that label."""
    ahead = _ahead.get()
    if ahead is None or _good_names(state) in ahead or project["task"] != "classification" or reading(project):
        return
    if _unread(project, state):
        raise ReadFirst({key: value for key, value in state.items() if key not in ("photos", "jobs")})


def require_all_read(project, state):
    """Called after ``require_read`` and before anything is written by an act that takes the good label away. A miss under
    it is found only while it is in force: afterwards nobody would look for one in a result that was not read."""
    if project["task"] != "classification" or store.normal_names(state) is None:
        return
    if reading(project):
        raise ApiV2Error(409, "good_label_unread",
                         "저장된 모델 평가에서 놓친 불량을 다시 확인하고 있습니다. 확인이 끝날 때까지 양품 이름표 지정을 "
                         "해제할 수 없습니다. 잠시 뒤 다시 시도하십시오.")
    if left := _unread(project, state):
        raise ApiV2Error(409, "good_label_unread",
                         f"{_named_models(project, state, left)}의 저장된 평가를 읽지 못해 놓친 불량을 확인하지 못했습니다. 확인하기 "
                         f"전에는 양품 이름표 지정을 해제할 수 없습니다. {TRY_AGAIN}", details={"modelIds": left})


def _named_models(project, state, model_ids):
    """The first of these models as the screens name it, and how many more there are."""
    from .display_names import model_number, model_reference
    first = model_ids[0]
    name = f"모델 ‘{model_reference(project, first, entry=state['jobs'][first])}’({model_number(first)})"
    return name + (f" 외 {len(model_ids) - 1}개" if len(model_ids) > 1 else "")


def reads_first(act):
    """For an act that may change the good label. Reading every stored result can take many seconds, and whoever holds
    the project meanwhile stops the line and every save. So the act ends at ``require_read``, before it wrote anything;
    the results are read while nobody waits; and the act starts again and finds them read. What changed since then is
    read in its commit. A result whose reading failed stays marked as unread: the next reader of the record reads it."""
    @wraps(act)
    def run(request, project, *args):
        ahead = {}
        token = _ahead.set(ahead)
        try:
            while True:
                try:
                    return act(request, project, *args)
                except ReadFirst as need:
                    meta = need.meta
                ahead[_good_names(meta)] = _read_ahead(project, meta)
        finally:
            _ahead.reset(token)
    return run


def _read_ahead(project, meta):
    """``model -> (mark, rows, odd)`` under the good label of ``meta``, or None where the reading failed. What is unread
    under the good label in force is appended at once: a later choice counts it, and no later label shows it."""
    from . import photo_pages
    log, name, found = logging.getLogger(__name__), Path(project["project_dir"]).name, {}

    def failed(model_id):
        found[model_id] = None
        log.exception("Project %s: the results of model %s could not be read", name, model_id)

    with photo_pages.connection(project) as db:
        if _good_names(photo_pages.metadata(db)[0]) != _good_names(meta):
            raw, jobs = _stored_jobs(db, project)
            for model_id, *read in _read(db, project, meta, jobs, raw, {}, failed=failed):
                found[model_id] = read
            return found
    try:
        refresh(project, failed=failed)
    except Exception:
        log.exception("The record of missed defects of project %s was not brought up to date", name)
    return {}


def _stored_jobs(db, project):
    raw, jobs = {}, {}
    for jid, body in rows_of(db, "jobs", ("id", "body")):
        try:
            raw[jid] = body.decode("utf-8")
            jobs[jid] = json.loads(raw[jid])
        except ODD:
            name_it(project, f"the record of job {jid}")
    return raw, jobs


def refresh(project, *, start=False, stop=None, failed=None):
    """Bring the record up to date with every stored result: at start-up, and after a detector wrote its file.

    The mark of a reading names the good label it was made under. Earlier versions did not write it, so nothing tells a
    model that was read without a good label from one that was read with it: each model of a project that has a good
    label is read once more. That can take minutes in a large project, so a ``start`` leaves it to ``start_reading``."""
    from . import photo_pages
    if project.get("task") not in SUPPORTED:
        return
    with store.project_lock(project), photo_pages.connection(project) as db:
        if _ready(db):
            _create(db)  # Each table and each trigger that refuses changes is put back by itself if it is missing.
        meta, _ = photo_pages.metadata(db)
        raw, jobs = _stored_jobs(db, project)
        if start and project["task"] == "classification" and _ready(db):
            good = _good_names(meta)
            if any(not _covers(project, stamp, good) and jobs.get(jid) and _measured(project, jobs[jid], good)
                   for jid, stamp in rows_of(db, "missed_scans", ("job", "stamp"))):
                _late[str(store.v2_dir(project))] = project
                return
    names = list(jobs)
    for first in range(0, len(names), CHUNK):
        if stop is not None and stop.is_set():
            return
        with photo_pages.connection(project) as db:
            scan(db, project, meta, {name: jobs[name] for name in names[first:first + CHUNK]}, raw, True, failed)
    return _good_names(meta)


def refresh_at_start(project):
    """The step of a start. What it raises stops neither the other steps of this project nor another project: the next
    reading of the record reads the results (``load``)."""
    try:
        refresh(project, start=True)
    except Exception:
        logging.getLogger(__name__).exception("The record of missed defects of project %s was not brought up to date at the "
                                              "start", Path(project["project_dir"]).name)


def start_reading(app):
    """After a start: read what ``refresh`` left, away from the request path. Until a project is done, no change of one
    person makes a defect good in it (``label_requests``); whoever else needs its record reads the rest at once."""
    from . import decision_records
    if not _late:
        return None
    stop = app.state.inspection_shutdown

    def ended(project, good):
        """The good label may have been cleared or renamed meanwhile. Under the lock, so that no change falls between."""
        with store.project_lock(project):
            if stop.is_set() or _covers(project, "|" + good, _good_names(store.metadata(project)[0])):
                _late.pop(str(store.v2_dir(project)), None)
                return True

    def run():
        for key, project in list(_late.items()):
            try:
                while not ended(project, refresh(project, stop=stop)):
                    pass
            except Exception:
                logging.getLogger(__name__).exception("The record of missed defects of project %s was not brought up to date "
                                                      "after the start", Path(project["project_dir"]).name)
            finally:
                _late.pop(key, None)  # What is left is read with the next reading of the record (``load``).

    thread = threading.Thread(target=run, name="MissedDefects", daemon=True)
    thread.start()
    decision_records.background(app, thread)
    return thread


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
    def placed(self):
        """Every place that still has to be marked can be read."""
        return all(truth is not None or regions for truth, regions in self._marks())

    @property
    def _open(self):
        agreed = self.agreed if self.agreed and (not self.settled or self.agreed["at"] > self.settled["at"]) else None
        return [*([agreed] if agreed else []), *self.active]

    @property
    def truth(self):
        """What the picture shows according to the record: the marks two people agreed on, or the latest miss. Of a
        record whose marks cannot be read only the picture is known (``legible``)."""
        rows = [row for row in self._open if row["truth"] is not None]
        if not rows:
            return dict(file=self.last["photo"], name=self.last["photo"], sha256=self.last["sha256"], label=None)
        return max(rows, key=lambda row: (row["body"].get("truthAt", row["at"]), row["at"]))["truth"]

    @property
    def legible(self):
        """False: a defect, and nobody can read where or of which kind."""
        return any(row["truth"] is not None for row in self._open)

    @property
    def last(self):
        return self.active[-1]

    @property
    def good(self):
        return {store.label_key(name) for row in self.active for name in row["body"]["good"] or ()}

    @property
    def roles_known(self):
        """The class that was good when the model passed the photo can be read for every miss."""
        return all(row["body"]["good"] is not None for row in self.active)

    @property
    def evaluated_label(self):
        return (self.last["truth"] or {}).get("label")


class Evidence:
    def __init__(self):
        self.records, self.names = {}, {}
        self.unread = set()  # Models with a stored result that cannot be interpreted: their misses may be more.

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


def checked_marks(truth):
    """A stored label with its marks, of a form that evaluations can use; anything else raises one of ``ODD``."""
    if not all(isinstance(box["cls"], str) and _region(box) for box in truth.get("boxes") or []):
        raise ValueError("boxes")
    if not isinstance(truth.get("label"), (str, type(None))) or not isinstance(truth.get("defectPixels") or {}, dict):
        raise ValueError("label")
    return truth


def _facts_of(kind, body):
    """What is stored beside a miss, or who agreed."""
    from .verdicts import two_people
    facts = json.loads(body)
    if kind != "missed":
        if not two_people(facts["requestedBy"], facts["confirmedBy"]):
            raise ValueError("people")
        return facts
    regions = facts["regions"]
    if regions is not None and not (isinstance(regions, list) and all(_region(region) for region in regions)):
        raise ValueError("regions")
    return dict(facts, truthAt=float(facts["truthAt"]), good=[name for name in facts["good"] if store.label_key(name)])


def load(project, state, db=None, *, stored=False):
    """The record, after adding results that no commit has read yet (a detector's own file, an upgraded project).
    ``stored``: only what is in it already."""
    from . import photo_pages
    evidence = Evidence()
    if project.get("task") not in SUPPORTED:
        return evidence
    if db is None:
        with photo_pages.connection(project) as opened:
            return load(project, state, opened, stored=stored)
    from .approval_revision import previewing
    ready = _ready(db)
    scans = {job: (stamp, live) for job, stamp, live in rows_of(
        db, "missed_scans", ("job", "stamp", "live"))} if ready else {}
    unread, again = {}, {}
    for model_id, job in () if stored else state["jobs"].items():
        try:
            outside = _outside(project, model_id, state)
            if not _measured(project, job, outside):
                continue
        except (OSError, *ODD):
            evidence.unread.add(model_id)
            name_it(project, f"the results of model {model_id}")
            continue
        stamp, live = scans.get(model_id, (None, 0))
        if stamp is None or not _covers(project, stamp, outside):
            unread[model_id] = job
        elif live:
            again[model_id] = job
    if unread and not previewing.get() and _good_names(photo_pages.metadata(db)[0]) == _good_names(state):
        scan(db, project, state, unread, None, True)
        ready = _ready(db)
        marks = dict(rows_of(db, "missed_scans", ("job", "live"))) if ready else {}
        unread = {model_id: job for model_id, job in unread.items() if marks.get(model_id)}
    # Not stored: a preview, a good label that is not saved yet, and what cannot be interpreted.
    rows, meta = [], dict(state, photos={})
    for model_id, job in {**again, **unread}.items():
        known = rows_of(db, "missed_defects", ("photo", "source"), "WHERE model=?", (model_id,)) if ready else ()
        odd = []
        rows.extend(_rows(db, project, meta, model_id, job, known, odd))
        if odd:
            evidence.unread.add(model_id)
            name_it(project, f"model {model_id}: {', '.join(dict.fromkeys(odd))}")
    if ready:
        truths = {}
        for kind, sha, pixels, photo, model, source, truth, at, body in rows_of(
                db, "missed_defects", ("kind", "sha256", "pixels", "photo", "model", "source", "truth", "at", "body"),
                "ORDER BY seq"):
            if kind not in ("settled", "truth"):
                kind = "missed"  # A row that does not say so any more ends nothing.
            if truth not in truths:
                try:
                    (stored,), = rows_of(db, "missed_truths", ("body",), "WHERE digest=?", (truth,))
                    truths[truth] = checked_marks(json.loads(stored))
                except ODD:
                    truths[truth] = None
                    name_it(project, f"the marks of the missed defect on photo {photo}")
            row = dict(kind=kind, sha256=sha, pixels=pixels, photo=photo, model=model, source=source, truth=truths[truth], at=at)
            try:
                row["body"] = _facts_of(kind, body)
            except ODD:
                name_it(project, f"the {'missed defect' if kind == 'missed' else 'agreement of two people'} on photo {photo}")
                if kind != "missed":
                    continue  # Who agreed cannot be read: the miss stays.
                row["body"] = dict(cutoff=None, manifestDigest=None, regions=None, good=None, truthAt=at)
            if kind == "truth" and row["truth"] is None:
                continue
            evidence.add(row)
    for row in rows:
        evidence.add(row)
    return evidence


def hashes(project):
    """Contents whose original pixels must be kept, or None: a row does not say which any more, so none may be removed."""
    from . import photo_pages
    with photo_pages.connection(project) as db:
        found = {sha for sha, in rows_of(db, "missed_defects", ("sha256",), "WHERE sha256 IS NOT NULL")} if _ready(db) else set()
    if any(not isinstance(sha, str) or not re.fullmatch("[0-9a-f]{64}", sha) for sha in found):
        name_it(project, "the picture of a missed defect")
        return None
    return found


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
        if not record.roles_known:
            # Which class was good at that time cannot be read: only the recorded defect itself is certainly one.
            recorded = renamed(state, record.truth).get("label")
            return bool(recorded) and store.same_label(label, recorded)
        own = {store.label_key(name) for name in label_names.names_of(state, label)}  # Under any name it had, or has.
        return own.isdisjoint(record.good) and label not in verdict.project_normal_classes([label], state)
    if not record.placed:
        return False  # Whether the marks are still in the recorded place cannot be told: two people have to look.
    if task == "segmentation":
        return bool(photo.get("defectPixels")) and all(
            truth is not None and _masks_cover(truth, photo) for truth, _ in record._marks())
    boxes = photo.get("boxes") or []
    return bool(boxes) and all(any(_overlap(region, box) >= MIN_OVERLAP for box in boxes)
                               for truth, regions in record._marks() for region in regions or (truth or {}).get("boxes") or [])


# ---------------------------------------------------------------- the photos as evaluations must see them

def renamed(state, photo, names=None):
    """The marks of an older record with today's class names."""
    names = store.all_labels(state) if names is None else names
    name = lambda value: label_names.present(state, value, names)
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
    photo.update({key: truth[key] for key in TRUTH if key in truth}, reviewed=record.legible)
    photo.setdefault("label", None)
    photo.setdefault("boxes", [])
    names = state.setdefault("labels", [])
    names.extend(cls for cls in dict.fromkeys([*(box["cls"] for box in photo.get("boxes") or []),
                                               *(photo.get("maskClasses") or [])]) if cls not in names)


def recorded_label(project, state, record):
    """The label a new copy of a recorded picture arrives with: None (not labelled yet) if nobody can read which."""
    return renamed(state, record.truth).get("label") or ("defect" if project["task"] == "anomaly" else None)


def names_in_use(project, state):
    """Classes that an open record or an open request still needs: deleting one would leave its truth without a name."""
    from .label_requests import original_of, request_ids
    if project.get("task") not in SUPPORTED:
        return set()
    photos = [record.truth for record in load(project, state).unsettled()]
    photos.extend(filter(None, (original_of(project, identifier) for identifier in request_ids(state))))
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
            row["reviewed"] = record.legible  # Without readable marks it is no photo to learn from (``trainable``).
            row.setdefault("boxes", [])
        elif project["task"] == "anomaly":
            row["label"] = row.get("label") or "defect"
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
    readable = readable and (own or record.legible)
    row[FLAG] = dict(count=len(record.active), reason=None if own else _reason(project, photo),
                     # What the photo says today, so that the next evaluation can tell what changed since.
                     **({"present": {key: photo[key] for key in TRUTH if key in photo}}
                        if not own and photo is not None and confirmed(project, photo) else {}),
                     **({"carried": True} if carried else {}), **({} if readable else {"unreadable": True}),
                     **({} if own or record.legible else {"unknown": True}))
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


def good_example(photo, says_good, record=None):
    """The one rule for a photo that may show what good looks like: its label has the good role and no unsettled miss
    stands on it. ``record`` is the open record of the picture (``Evidence.of``); a photo from ``overlay`` carries the
    mark itself."""
    return bool(says_good) and not record and not photo.get(FLAG)


def trainable(project, state):
    """The photos a new model may learn from. A recorded miss whose class has the good role today would be learned as
    good: it is held out instead, like one that left the project (``left_out``). So is one whose marks nobody can read."""
    from . import verdict
    good = (verdict.project_normal_classes(store.all_labels(state), state)
            if project.get("task") == "classification" else ())
    photos = {pid: photo for pid, photo in state["photos"].items()
              if not (flag(photo, "unknown") or photo.get("label") in good and not good_example(photo, True))}
    return dict(state, photos=photos) if len(photos) < len(state["photos"]) else state


def still_missed(project, model_id, photo_ids, good=None):
    """Those of the photos that this model passed in the evaluation stored with it, and that nobody has settled since.
    ``good``: only what counts as passed under these names of the good label."""
    from . import photo_pages
    if not photo_ids:
        return set()
    with photo_pages.connection(project) as db:
        rows = rows_of(db, "missed_defects", ("photo",), "WHERE model=? AND kind='missed' AND source='training'",
                       (model_id,)) if _ready(db) else ()
        found = {photo for photo, in rows} & set(photo_ids)
        if not found:
            return found  # The usual case. The whole record is read only for a photo that has a miss of this model.
        # What is not read yet changes nothing here: it is a miss under today's good label, and the numbers count those.
        return found & {row["photo"] for record in load(project, {}, db, stored=True).unsettled() for row in record.active
                        if (row["model"], row["source"]) == (model_id, "training") and (
                            good is None or not row["body"]["good"]
                            or not good.isdisjoint(store.label_key(name) for name in row["body"]["good"]))}


def keep_misses(project, state, model_id, entry, facts, assessment=None):
    """The numbers of the evaluation stored with a model, with its unsettled misses in them.

    Its rows are read by class name under today's roles. A photo that the model passed while its class was a defect would
    count as good, and its miss would be gone, as soon as that class becomes the good one. Until the miss is settled the
    photo counts among the defects and among the missed ones, and not among the overcalls. ``state`` has the roles that
    ``facts`` were read under, and ``assessment`` is what they were read from, if it is one. The numbers of the training
    itself (``recorded_role_state``) do not grow by what is a miss only since another label became the good one. None, not
    known, if a stored result of the model cannot be read.
    """
    from .verdict import project_normal_classes
    if not facts:
        return facts
    if unreadable(project, model_id, entry):
        return None  # What cannot be read may hold more misses.
    if project.get("task") != "classification":
        return facts
    rows = {}
    for result in (entry.get(key) for key in ("evaluation", "frozenResults", "resultSummary")):
        if isinstance(result, dict) and result.get("split") == facts.get("split"):
            result = with_photos(project, entry.get("manifestDigest"), result)
            for row in (row for key in ("predictionRows", "mistakes", "photos") for row in result.get(key) or ()):
                if isinstance(row, dict) and row.get("truth") and row.get("prediction") and photo_of(row):
                    rows.setdefault(photo_of(row), row)
    good = project_normal_classes({row[key] for row in rows.values() for key in ("truth", "prediction")}, state)
    unseen = {pid for pid, row in rows.items() if row["truth"] in good or row["prediction"] not in good}
    trained = {store.label_key(name) for name in store.normal_names(state) or ()} if state.get("rolesOfTraining") else None
    missed = still_missed(project, model_id, unseen, trained)
    if not missed:
        return facts
    # A replay calls a photo an overcall only above its own cut-off for a defect.
    cutoff = assessment.policy["effectiveDefectThreshold"] if assessment else 0
    turned = [rows[pid] for pid in missed if rows[pid]["truth"] in good]
    overcalls = sum(row["prediction"] not in good and (row.get("confidence") or 0) >= cutoff for row in turned)
    facts = dict(facts, defects=facts["defects"] + len(turned), missed=facts["missed"] + len(missed))
    if facts.get("overcalls") is not None:
        facts["overcalls"] = None if facts["defects"] == facts["total"] else facts["overcalls"] - overcalls
    if facts.get("misclassifiedDefects") is not None:
        facts["misclassifiedDefects"] += len(missed)
    return facts


def mistake_kinds(project, model_id, entry, live, mistakes):
    """Which stored mistakes are passed defects: by the same rule as the numbers beside them (``keep_misses``). The good
    class of the training is asked only while the project has none."""
    from .verdict import project_normal_classes
    classes = {row[key] for row in mistakes for key in ("truth", "prediction") if row.get(key)}
    trained = frozen_state(project, entry.get("manifestDigest"))
    names = project_normal_classes(classes, live) or (project_normal_classes(classes, trained) if trained else None)
    if not names:
        return mistakes
    missed = still_missed(project, model_id, {photo_of(row) for row in mistakes})
    kinds = {(False, True): "missed", (True, False): "falseAlarm"}
    return [dict(row, kind="missed" if photo_of(row) in missed else
                 kinds.get((row.get("truth") in names, row.get("prediction") in names), "other"))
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
