"""One-time repair for installations that treated MPF large thumbnails as second views."""
from contextlib import closing
import hashlib
import json
import sqlite3

from PIL import Image, ImageOps

from . import model_manifests, store, stored_values
from .errors import ApiV2Error
from .original_input import require_original
from .photo_format import camera_previews


def _verified(root, path, digest, *, pixels=None):
    """True for an intact preview, False for another accepted photo, None for insufficient proof."""
    try:
        if not path.is_relative_to(root) or path.resolve() != path or not path.is_file():
            return None
        with path.open("rb") as stream:
            if digest is not None:
                if hashlib.file_digest(stream, "sha256").hexdigest() != digest:
                    return None
                stream.seek(0)
            with Image.open(stream) as image:
                require_original(image)
                if pixels:
                    from .inspection_evidence import digest as evidence_digest
                    rgb = ImageOps.exif_transpose(image).convert("RGB")
                    if evidence_digest([rgb.size, hashlib.sha256(rgb.tobytes()).hexdigest()]) != pixels:
                        return None
                return camera_previews(image)
    except (ApiV2Error, OSError, SyntaxError, ValueError, Image.DecompressionBombError):
        return None


def _photos(db, project, *, excluded):
    from .photo_work import excluded_dir, stored_name

    root = store.v2_dir(project)
    if excluded:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='excluded_photos'").fetchone():
            return
        rows = db.execute("SELECT id,body FROM excluded_photos WHERE json_extract(body,'$.inputIssue')='multiple_frames'")
        table = "excluded_photos"
    else:
        rows = db.execute("""SELECT id,body FROM photos INDEXED BY photo_input_issues
                             WHERE json_extract(body,'$.inputIssue') IS NOT NULL
                             AND json_extract(body,'$.inputIssue')='multiple_frames'""")
        table = "photos"
    while batch := rows.fetchmany(256):
        restored = []
        for pid, raw in batch:
            photo = json.loads(raw)
            digest = photo.get("sha256")
            if excluded:
                path = excluded_dir(project) / stored_name(pid, photo)
            else:
                path = store.photo_path(project, photo)
                if digest:
                    try:
                        sealed = model_manifests.object_path(project, digest)
                    except (ApiV2Error, TypeError):
                        continue
                    if sealed.is_file():
                        path = sealed
            if _verified(root, path, digest):
                restored.append((pid,))
        db.executemany(f"UPDATE {table} SET body=json_remove(body,'$.inputIssue') WHERE id=?", restored)


def _models(db, project):
    root = store.v2_dir(project)
    checked = {}

    def check(sha):
        if not isinstance(sha, str):
            return None
        if sha not in checked:
            checked[sha] = _verified(root, model_manifests.object_path(project, sha), sha)
        return checked[sha]

    def only_previews(model):
        """Check every sealed dependency, including models saved before inherited hashes existed."""
        found = False
        visited = set()
        while model and model not in visited:
            visited.add(model)
            row = db.execute("""SELECT json_extract(body,'$.manifestDigest') FROM jobs
                                WHERE id=? AND json_extract(body,'$.kind')='training'""", (model,)).fetchone()
            if not row or not row[0]:
                return False
            manifest = model_manifests.read(project, row[0])
            inherited = manifest.get("inheritedInputs") or {}
            config = (manifest.get("options") or {}).get("config_overrides") or {}
            photos = manifest["state"]["photos"]
            hashes = inherited.get("hashes", [])
            if not photos or not isinstance(hashes, list):
                return False
            for photo in photos.values():
                preview = check(photo.get("sha256"))
                if preview is None:
                    return False
                found |= preview
            for sha in hashes:
                preview = check(sha)
                if preview is None:
                    return False
                found |= preview
            # A complete frozen set survives deletion of the parent. Older snapshots
            # require the original parent and every generation of its own warm start.
            if hashes and inherited.get("known") is True:
                return found
            model = inherited.get("modelId") or (config.get("advanced") or {}).get("warmStart")
        return found and not model

    for model, in db.execute("""SELECT id FROM jobs INDEXED BY model_input_issues
                                WHERE json_extract(body,'$.inputFormatBlocked')=1""").fetchall():
        try:
            if only_previews(model):
                db.execute("INSERT INTO repaired_preview_models VALUES(?)", (model,))
                db.execute("UPDATE jobs SET body=json_remove(body,'$.inputFormatBlocked') WHERE id=?", (model,))
        except (ApiV2Error, OSError, ValueError, TypeError, KeyError, AttributeError):
            # An absent, malformed or changed manifest cannot release a model.
            continue


def catalogue(db, project):
    db.execute("CREATE TABLE repaired_preview_models(id TEXT PRIMARY KEY)")
    _photos(db, project, excluded=False)
    _photos(db, project, excluded=True)
    _models(db, project)


def _catalogue_holds(root):
    path = root.parent.parent / "catalog.sqlite"
    if not path.is_file() or path.is_symlink():
        return None
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=30)) as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name='repaired_preview_models'").fetchone():
            return None
        blocked = {mid for mid, in db.execute("SELECT id FROM jobs WHERE json_extract(body,'$.inputFormatBlocked')=1")}
        repaired = {mid for mid, in db.execute("SELECT id FROM repaired_preview_models")}
        meta = json.loads(db.execute("SELECT body FROM meta WHERE id=1").fetchone()[0])
        return blocked, repaired, meta.get("archivedInspections", {})


def _project_record(db, old, latest, details, decision, changed):
    """Update only the searchable projection. Never replay a release, a second check or a webhook."""
    from . import field_evidence
    from . import operation_trends
    from .decision_reasons import reason_details

    config = field_evidence.assigned(old).get("config")
    if details.get("modelInputIssue"):
        restored = dict(latest, fieldAssignment=None)
        reasons = ["legacy_model_inputs" if details["needsReview"] else "legacy_model_reviewed"]
        restored.update(reasons=reasons, reasonDetails=reason_details(reasons))
    elif changed:
        # A later decision (including a retraction) takes precedence over the snapshot.
        # A closure made without model evidence must not start contributing to release.
        restored = dict(old, overrideHistory=latest.get("overrideHistory", []), fieldAssignment=None,
                        humanVerdict=decision, verdict=latest["verdict"], modelWouldPass=None,
                        decisionSourceRun=None, carriedDecision=None)
        reasons = ["operator_decision" if decision else "changed_evidence"]
        restored.update(reasons=reasons, reasonDetails=reason_details(reasons))
    else:
        restored = old
    db.execute("UPDATE mes.decisions SET body=? WHERE id=?",
               (json.dumps(restored, ensure_ascii=False), restored["decisionId"]))
    operation_trends.record(db, restored)
    return config


def receipts(db, root, stored):
    """Repair only previously withdrawn inputs, in the transaction that updates counts and trends."""
    from . import inspection, inspection_evidence, photo_history
    from .inspection_counts import INVALIDATED

    affected = {}
    if db.execute("SELECT 1 FROM sqlite_master WHERE name='preview_repairs'").fetchone():
        return affected
    db.execute("CREATE TABLE preview_repairs(pid INTEGER PRIMARY KEY)")
    if not db.execute(f"SELECT 1 FROM ({INVALIDATED}) LIMIT 1").fetchone():
        return affected
    catalogue_state = _catalogue_holds(root)
    if catalogue_state is None:
        return affected
    blocked, repaired, archives = catalogue_state
    spec = stored_values.run_spec(db)
    rows = db.execute(f"""SELECT p.id,p.decision,e.details,w.body FROM photos p
                          JOIN evidence e ON e.pid=p.id LEFT JOIN withdrawn_records w ON w.pid=p.id
                          WHERE p.id IN ({INVALIDATED})""")
    while batch := rows.fetchmany(256):
        for pid, decision, raw, snapshot in batch:
            details, whole = inspection_evidence.interpreted(raw)
            if not whole:
                continue   # nothing can be restored from it
            issue = details.get("inputIssue")
            model = inspection.photo_recipe(db, spec, pid).get("modelId")
            if issue not in (None, "multiple_frames") or (details.get("modelInputIssue") and model not in repaired):
                continue
            did = f"{root.name}-{pid}"
            old = json.loads(snapshot) if snapshot else {}
            if old and (old.get("decisionId") != did or old.get("modelId") != model):
                continue
            digest = old.get("photoHash")
            if not digest and not details.get("pixels"):
                continue  # No identity linking today's file to this inspection.
            preview = _verified(root, root / str(pid), digest, pixels=None if digest else details["pixels"])
            if preview is None or (issue and not preview):
                continue
            previous = db.execute("SELECT body FROM mes.decisions WHERE id=?", (did,)).fetchone() if stored else None
            latest = json.loads(previous[0]) if previous else {}
            if latest and (not old or latest.get("photoHash") != old.get("photoHash")):
                continue
            if inspection_evidence.deleted_source(archives, details.get("sourceRun"), details.get("regions", [])):
                continue
            changed = bool(old and latest and (old.get("overrideHistory") != latest.get("overrideHistory")
                                               or decision != old.get("humanVerdict")))
            if changed and latest.get("humanVerdict") != decision:
                continue
            details.pop("inputIssue", None)
            if model in blocked:
                # The photo hold masked a second, genuine model hold on the old installation.
                details["modelInputIssue"] = True
            else:
                details.pop("modelInputIssue", None)
                prior_hold = "changed_evidence" in stored_values.reason_codes(old.get("reasons"))
                on_undo = changed or prior_hold or bool(details.get("previousDecision"))
                details.update(needsReview=(prior_hold and not changed) or (on_undo and not decision),
                               blockOnUndo=on_undo)
                details["inputHold"] = details["needsReview"]   # the hold is a fact the derivation reads
            db.execute("UPDATE evidence SET details=? WHERE pid=?", (json.dumps(details), pid))
            if photo_history.has_history(db, pid):
                # What stands on a photo people acted on is derived from its history over the repaired facts.
                history = photo_history.History(db, pid, photo_history.row_of(db, pid), details,
                                                inspection.photo_recipe(db, spec, pid))
                history.keep_frozen()
                details = photo_history.write(db, pid, history.derive(), details)
            db.execute("INSERT INTO preview_repairs VALUES(?)", (pid,))
            if latest:
                config = _project_record(db, old, latest, details, decision, changed)
                if config:
                    affected[config["key"]] = config
    return affected
