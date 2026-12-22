"""Keep old photos that were not read faithfully out of training, annotation and production."""

import json
import re

from . import store
from .errors import ApiV2Error
from .original_input import INPUT_GUIDANCE, stored_issue


MODEL_HOLD = ("학습 또는 평가에 원본을 온전히 읽을 수 없는 사진이 포함되어 이 모델을 사용할 수 없습니다. "
              "‘사진과 이름표’에서 형식을 확인한 뒤 이전 모델을 이어 쓰지 않고 다시 학습하십시오.")


def source_issue(project, photo):
    from .model_manifests import object_path

    digest = photo.get("sha256")
    source = object_path(project, digest) if digest and re.fullmatch(r"[0-9a-f]{64}", digest) else None
    if source is None or not source.is_file():
        source = store.photo_path(project, photo)
    if source.is_relative_to(store.v2_dir(project)) and source.resolve() == source:
        return stored_issue(source)
    return None


def _index_photos(db, project):
    rows = db.execute("SELECT id,body FROM photos ORDER BY rowid")
    while batch := rows.fetchmany(256):
        changed = []
        for pid, raw in batch:
            photo = json.loads(raw)
            if issue := source_issue(project, photo):
                changed.append((issue, pid))
        db.executemany("UPDATE photos SET body=json_set(body,'$.inputIssue',?) WHERE id=?", changed)
    db.execute("""CREATE INDEX photo_input_issues ON photos(added,id)
                  WHERE json_extract(body,'$.inputIssue') IS NOT NULL""")


def _index_models(db, project):
    """Use sealed originals, even for photos excluded, changed or deleted after training."""
    from . import model_manifests

    seen = {}
    blocked = set()
    parents = {}
    root = store.v2_dir(project)

    def unsupported(sha):
        if not isinstance(sha, str) or not re.fullmatch(r"[0-9a-f]{64}", sha):
            return False
        if sha not in seen:
            path = model_manifests.object_path(project, sha)
            seen[sha] = (path.is_relative_to(root) and path.resolve() == path and bool(stored_issue(path)))
        return seen[sha]

    rows = db.execute("""SELECT id,json_extract(body,'$.manifestDigest') FROM jobs
                         WHERE json_extract(body,'$.kind')='training'
                         AND json_extract(body,'$.deletedAt') IS NULL""")
    for model, digest in rows:
        if not isinstance(digest, str):
            continue
        try:
            manifest = model_manifests.read(project, digest)
        except (ApiV2Error, OSError, ValueError):
            # Other integrity checks own missing or corrupt manifests. This migration only
            # attributes known formats, never an inference from today's catalogue.
            continue
        inherited = manifest.get("inheritedInputs") or {}
        config = (manifest.get("options") or {}).get("config_overrides") or {}
        if parent := inherited.get("modelId") or (config.get("advanced") or {}).get("warmStart"):
            parents[model] = parent
        photos = manifest["state"]["photos"].values()
        if (any(unsupported(p.get("sha256")) for p in photos)
                or any(unsupported(sha) for sha in inherited.get("hashes", []))):
            blocked.add(model)
    # A parent may have its own, older parent. No ordering assumption on the jobs table.
    while children := {mid for mid, parent in parents.items() if parent in blocked} - blocked:
        blocked.update(children)
    db.executemany("UPDATE jobs SET body=json_set(body,'$.inputFormatBlocked',json('true')) WHERE id=?",
                   ((mid,) for mid in blocked))
    db.execute("""CREATE INDEX model_input_issues ON jobs(id)
                  WHERE json_extract(body,'$.inputFormatBlocked')=1""")


def _indexes(db):
    return {name for name, in db.execute("""SELECT name FROM sqlite_master WHERE
        (type='index' AND name IN ('photo_input_issues','model_input_issues'))
        OR (type='table' AND name='repaired_preview_models')""")}


def indexed(db):
    return len(_indexes(db)) == 3


def ensure_index(db, project):
    """Check headers once per legacy catalogue. New imports are checked before being indexed."""
    if indexed(db):
        return
    with store.project_lock(project):
        if indexed(db):
            return
        with db:
            db.execute("BEGIN IMMEDIATE")
            existing = _indexes(db)
            if "photo_input_issues" not in existing:
                _index_photos(db, project)
            if "model_input_issues" not in existing:
                _index_models(db, project)
            if "repaired_preview_models" not in existing:
                from .preview_repair import catalogue
                catalogue(db, project)


def require_usable(entry):
    if entry.get("inputFormatBlocked"):
        raise ApiV2Error(409, "legacy_model_inputs", MODEL_HOLD)


def summary(db, state, actor):
    from .access import can_delete_photo
    from .photo_tags import MAX_SELECTED

    rows = db.execute("""SELECT id,body FROM photos INDEXED BY photo_input_issues
                         WHERE json_extract(body,'$.inputIssue') IS NOT NULL ORDER BY added,id""")
    samples, eligible = [], []
    total = own = 0
    for pid, raw in rows:
        photo = json.loads(raw)
        total += 1
        if len(samples) < 20:
            samples.append(dict(id=pid, name=photo["file"], reason=photo["inputIssue"]))
        if can_delete_photo(state, actor, photo):
            own += 1
            if len(eligible) < MAX_SELECTED:
                eligible.append(pid)
    if total:
        return dict(inputIssues=dict(total=total, samples=samples, excludableCount=own, excludableIds=eligible))
    return {}


def training_guard(count):
    if count:
        raise ApiV2Error(422, "legacy_photo_format",
                         f"원본을 온전히 읽을 수 없는 사진이 {count:,}장 있습니다. "
                         "‘사진과 이름표’에서 해당 사진을 제외하고 형식을 바꾼 뒤 다시 추가하십시오.")


def require_catalogue(db):
    training_guard(db.execute("""SELECT count(*) FROM photos INDEXED BY photo_input_issues
                                 WHERE json_extract(body,'$.inputIssue') IS NOT NULL""").fetchone()[0])


def require_readable(photo):
    if issue := photo.get("inputIssue"):
        raise ApiV2Error(422, issue, INPUT_GUIDANCE[issue])
