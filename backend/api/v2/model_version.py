"""Bind an approved start or designation to the model file that the approver's card was about."""

import hashlib
import json
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path

from backend.engine.checkpoint_paths import trusted_job_dir

from .errors import ApiV2Error

# The tools whose effect depends on the model file itself.
TOOLS = frozenset({"inspect_folder", "inspect_uploaded", "start_watch", "start_prelabel", "activate_model"})
CHANGED = "확인한 뒤 모델 파일이 바뀌어 실행하지 않았습니다. 모델을 다시 확인한 뒤 요청하십시오."
# Files that decide a prediction. Results, previews and conversion caches in the same folder do not.
WEIGHTS = frozenset({".onnx", ".xml", ".bin", ".pt", ".pth", ".ckpt", ".safetensors", ".npz", ".npy"})
RECIPES = frozenset({"model_meta.json", "patchcore-input.json"})

_reviewed = ContextVar("reviewed_model_version", default=None)


def requested(args):
    """The model that a tool call names."""
    return args.get("model_id") or (args.get("body") or {}).get("modelId")


def version(project, model_id):
    """Changes when a model file is replaced. A model is written once, so its files are compared, not read."""
    folder = trusted_job_dir(model_id, project_models_dir=project.get("models_dir")) if model_id else None
    own = Path(project["models_dir"]) / model_id if folder is None and model_id and project.get("models_dir") else None
    if own is not None and own.is_dir() and not own.is_symlink():
        folder = own
    rows = []
    if folder:
        for path in sorted(folder.iterdir()):
            if (path.suffix in WEIGHTS or path.name in RECIPES) and path.is_file():
                info = path.stat()
                rows.append((path.name, info.st_size, info.st_mtime_ns, info.st_ino))
    return hashlib.sha256(json.dumps([model_id, rows]).encode()).hexdigest()


@contextmanager
def guard(reviewed):
    token = _reviewed.set(reviewed)
    try:
        yield
    finally:
        _reviewed.reset(token)


def require(project, model_id):
    """Called under the project lock by the route that starts the work or saves the designation."""
    expected = _reviewed.get()
    if expected is not None and expected != version(project, model_id):
        raise ApiV2Error(412, "model_changed", CHANGED)
