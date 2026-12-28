"""The record that a finished training of this version has, for tests that write a model and its evaluation by hand."""
from datetime import datetime, timezone
from pathlib import Path

from backend.api.v2 import model_binding, store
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


def named_by_the_engine(workspace, job, results):
    """After a real training: the engine wrote beside its evaluation which files it measured, those are the files of the
    model now, and the result page therefore has nothing to say about them. ``workspace`` holds ``projects``."""
    root, = Path(workspace).glob(f"projects/*/models/{job}")
    found, present = model_files.measured(root), model_files.digests(root) or {}
    other = {name for name in {*(found or {}), *present} if (found or {}).get(name) != present.get(name)}
    assert found and not other - set(model_files.EVIDENCE.values()), sorted(other)
    assert "evaluationFiles" not in results, results["evaluationFiles"]
