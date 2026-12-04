"""Readable defaults for saved models and inspection runs, including old records."""
from datetime import datetime, timezone
import json
from pathlib import Path

from backend.engine.checkpoint_paths import trusted_job_dir
from . import store

TASK_NAMES = {
    "classification": "사진 분류",
    "detection": "위치 검출",
    "segmentation": "영역 분할",
    "anomaly": "이상 영역 찾기",
    "text_reading": "문자 읽기",
    "image_enhancement": "화질 개선",
}


def timed_name(name, when):
    return f"{name} · {when:%Y-%m-%d %H:%M:%S} UTC" if when else name


def run_name(spec):
    folder = spec.get("folder")
    source = f"실시간 검사 · {folder}" if spec.get("watch") else f"폴더 검사 · {folder}" if folder else "사진 업로드 검사"
    when = datetime.fromisoformat(spec["createdAt"]) if spec.get("createdAt") else None
    return timed_name(source, when)


def model_name(task, entry, recipe=None):
    from .training_options import DISPLAY_NAMES

    recipe = recipe or entry.get("recipe") or (entry.get("enhancement") or {}).get("method")
    base = DISPLAY_NAMES.get(recipe) or ("ResNet-18" if recipe == "resnet18" else None)
    base = base or TASK_NAMES.get(task, "학습 모델")
    created = entry.get("created_at")
    return entry.get("displayName") or timed_name(base, datetime.fromtimestamp(created, timezone.utc) if created else None)


def model_reference(project, model_id, *, entry=None):
    if entry is None:
        entry = store.job_entry(project, model_id)
    recipe = None
    root = trusted_job_dir(model_id, project_models_dir=project["models_dir"])
    if root:
        for filename in ("model_meta.json", "patchcore-input.json"):
            meta = root / filename
            if meta.is_symlink():
                continue
            try:
                saved = json.loads(meta.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            recipe = saved.get("recipe") or saved.get("backbone")
            if recipe:
                break
    return model_name(project["task"], entry, recipe)
