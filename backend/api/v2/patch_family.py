"""Project-facing evidence for the binary patch inspection family."""

import json
from pathlib import Path
from tempfile import NamedTemporaryFile

from backend.api.v2 import model_manifests, store
from backend.api.v2.errors import ApiV2Error
from backend.engine import model_files, patch_runtime, training_files


def read(root, filename):
    path = root / filename
    if root.is_symlink() or root.parent.is_symlink() or path.is_symlink():
        raise ApiV2Error(409, "model_not_ready", "모델 기록을 확인하십시오.")
    if filename == "model_meta.json":
        from . import model_description
        return model_description.file(path, required=True)
    return model_files.settings(path)


def restore_candidates(project, root, state, job, rows):
    """Older artifacts contain scalar scores. Rebuild only from the verified original photo."""
    import hashlib

    missing = [r for r in rows if "candidates" not in r and r.get("score") is not None]
    if not job.get("manifestDigest") or not missing or not (root / "patch.onnx").is_file():
        return False
    model = patch_runtime.load(root)
    changed = False
    for row in missing:
        pid = row.get("photoId") or job.get("photos", {}).get(f"{row.get('truth')}/{row['name']}")
        photo = state["photos"].get(pid)
        if not photo or not photo.get("sha256"):
            continue
        source = model_manifests.object_path(project, photo["sha256"])
        if not source.resolve().is_relative_to(store.v2_dir(project)) or not source.is_file():
            continue
        with source.open("rb") as stream:
            if hashlib.file_digest(stream, "sha256").hexdigest() != photo["sha256"]:
                continue
            stream.seek(0)
            fresh = model.predict(stream)
        if fresh.get("score") == row["score"] and fresh.get("verdict") == row["verdict"]:
            row.update(candidates=fresh["candidates"], heatmapKey=patch_runtime.save_overlay(root, fresh))
            changed = True
    return changed


def evaluation_photos(project, digest, result):
    """Use only the verified training snapshot, including for already frozen result rows."""
    from .missed_evidence import flag
    photos = model_manifests.read(project, digest)["state"]["photos"]
    by_label = {}
    if project["task"] == "classification":
        # Display labels can contain a slash. Do not split path strings or match bare file names.
        for pid, photo in photos.items():
            if flag(photo, "carried"):
                continue  # Never scored by the engine; a later photo may have the same name.
            key = (photo.get("label"), photo.get("file"))
            by_label[key] = pid if key not in by_label else None

    def found(row):
        pid = row.get("photoId") or by_label.get((row.get("truth"), row["name"]))
        source = photos.get(pid)
        if not source or source.get("file") != row["name"] or (
            project["task"] == "classification" and source.get("label") != row.get("truth")
        ):
            return dict(row, photoId=None)
        return dict(row, photoId=pid, width=source.get("width"), height=source.get("height"))

    return dict(result, **{key: list(map(found, result[key])) for key in ("photos", "mistakes") if result.get(key)})


def _test_is_open(project, root, model_id):
    """Whether the chosen candidate of a search still has no evaluation of its test photos.

    Search ranks candidates using validation only. Independent evidence is made for a later request, while the frozen
    split matches."""
    from .training_options import split_digest

    state = model_manifests.model_state(project, model_id)
    job = state["jobs"][model_id]
    return bool(job.get("manifestDigest") and job.get("validationOnly") and job["splitCounts"].get("test")
                and split_digest(state) == job.get("splitDigest")
                and not any(row["split"] == "test" for row in read(root, "patch-results.json")))


def _evaluate_test(project, root, model_id):
    """Other requests of the project do not wait: only the writing takes its lock."""
    with model_manifests.refusing():
        recipe = training_files.recipe(project["project_dir"], read(root, "getitune-input.json"), ("test",))
    for row in recipe["rows"]:
        sources = row[:2] if project["task"] == "segmentation" else row[:1]
        if not all(Path(p).resolve().is_relative_to(store.v2_dir(project).resolve()) for p in sources):
            raise ApiV2Error(409, "model_stale", "시험 사진 기록이 변경되었습니다.")
    with model_files.measuring(root, "patch-results.json", adds=True) as written:   # beside the validation rows
        with model_manifests.refusing():
            found = patch_runtime.evaluate(root, recipe, recipe["rows"])
        with store.project_lock(project):
            if _test_is_open(project, root, model_id):
                written(lambda: _write(root, [*read(root, "patch-results.json"), *found]))


def _write(root, rows):
    with NamedTemporaryFile(mode="w", encoding="utf-8", dir=root, delete=False) as file:
        json.dump(rows, file)
    Path(file.name).replace(root / "patch-results.json")


def results(project, model_id):
    from . import evaluation_jobs
    from . import stored_results
    from .training_options import split_digest

    stored_results.require(project, model_id, "patch-results.json")
    root = Path(project["models_dir"]) / model_id
    evaluation_jobs.evaluated(project, model_id, "test",
                              lambda: None if _test_is_open(project, root, model_id) else True,
                              lambda: _evaluate_test(project, root, model_id))
    with store.project_lock(project):
        state = model_manifests.model_state(project, model_id)
        job = state["jobs"][model_id]
        stale = split_digest(state) != job.get("splitDigest")
        rows = read(root, "patch-results.json")
        meta = read(root, "model_meta.json")
        if not stale and restore_candidates(project, root, state, job, rows):
            _write(root, rows)
    split = "test" if any(r["split"] == "test" for r in rows) else "val"
    photos = [r for r in rows if r["split"] == split]
    for row in photos:
        key = row.pop("heatmapKey", None)
        row["heatmapUrl"] = f"/api/v2/projects/{project['id']}/models/{model_id}/heatmaps/{key}" if key else None
    extra = {}
    if project["task"] == "classification":
        labels = meta["classes"]
        cells = [
            [
                sum(r["truth"] == t and r["prediction"] == p for r in photos)
                for p in labels
            ]
            for t in labels
        ]
        photos = evaluation_photos(project, job["manifestDigest"], dict(photos=photos))["photos"]
        mistakes = [
            dict(row, summary=f"정답 {row['truth']}, 예측 {row['prediction']}")
            for row in photos
            if row["truth"] != row["prediction"]
        ]
        extra.update(
            confusion=dict(labels=labels, cells=cells),
            correct=sum(cells[i][i] for i in range(len(labels))),
            mistakes=mistakes,
        )
    return dict(
        **extra,
        modelId=model_id,
        task=project["task"],
        family="patch",
        synthesis=meta.get("trainingOptions",{}).get("synthesis"),
        synthesisCounts=meta.get("synthesisCounts"),
        split=split,
        photos=photos,
        stale=stale,
        threshold=meta["threshold"],
        total=len(photos),
        usedForSelection=split == "val",
        passEvidence=dict(allowAutomaticPass=False),
        missed=sum(r["defective"] and r["verdict"] == "OK" for r in photos),
        falseRejects=sum(not r["defective"] and r["verdict"] == "NG" for r in photos),
        review=sum(r["verdict"] == "REVIEW" for r in photos),
        suspendOK=True,
    )
