"""The record that a finished training of this version has, for tests that write a model and its evaluation by hand."""
import json
from datetime import datetime, timezone
from pathlib import Path

from backend.api.v2 import model_binding, model_manifests, photo_pages, store
from backend.engine import model_files


def measured_files(root):
    """What the server notes when it takes a training into the record (``model_binding.note_training``): after the files
    were written. A list need not read files that are older than this note."""
    root = Path(root)
    root.mkdir(parents=True, exist_ok=True)
    if not model_files.digests(root):
        (root / "weights.bin").write_bytes(b"a model file")
    at = datetime.now(timezone.utc).isoformat()
    return {model_binding.NOTED: dict(files=model_files.digests(root), origin="training", at=at, finishedAt=at)}


def with_measured_files(project, model):
    with store.edit_job(project, model) as entry:
        entry.update(measured_files(Path(project["models_dir"]) / model))


def with_compared_inputs(project, model):
    """Register the manifest of a hand-written job against the live catalogue, as training does."""
    with store.project_lock(project), photo_pages.connection(project) as db:
        meta, _ = photo_pages.metadata(db)
        model_manifests.check_catalogue(project, db, meta, {model: store.job_entry(project, model)})
        db.execute("UPDATE meta SET body=? WHERE id=1", (json.dumps(meta),))


def project_with_model(root, model, task="detection"):
    """A project on the disk with one finished training, for a test that gives the figures of the model itself."""
    project = dict(id="project", name="시험 프로젝트", task=task, project_dir=str(root), models_dir=str(Path(root) / "models"))
    store.init_project(project)
    with store.transaction(project) as state:
        store.add_job(state, model, "training", last_state="done")
    with_measured_files(project, model)
    return project


def named_by_the_engine(workspace, job, results):
    """After a real training: the engine wrote beside its evaluation which files it measured, those are the files of the
    model now, and the result page therefore has nothing to say about them. ``workspace`` holds ``projects``."""
    root, = Path(workspace).glob(f"projects/*/models/{job}")
    found, present = model_files.measured(root), model_files.digests(root) or {}
    other = {name for name in {*(found or {}), *present} if (found or {}).get(name) != present.get(name)}
    assert found and not other - set(model_files.EVIDENCE.values()), sorted(other)
    assert "evaluationFiles" not in results, results["evaluationFiles"]
