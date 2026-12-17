"""Inspect old catalogue records without modifying the source installation."""

import json
import os
from pathlib import Path
import re
import sqlite3
import sys
import unicodedata


def readable_review(text):
    """Shared with administration. This precheck must also run from stdin before the upgrade."""
    # Whitespace, format controls, combining marks and the blank Hangul and braille fillers
    # do not make a readable entry on their own. Keep ordinary accents and multi-script names.
    return isinstance(text, str) and any(
        unicodedata.category(ch)[0] in "LNPS" and ch not in "\u115f\u1160\u2800\u3164\uffa0" for ch in text
    )


def weight_approved(cache, digest):
    path = cache / f"{digest}.approval.json"
    try:
        receipt = json.loads(path.read_text(encoding="utf-8")) if not path.is_symlink() else {}
        note = receipt.get("licenceNote")
        return receipt.get("sha256") == digest and readable_review(note)
    except (OSError, ValueError, AttributeError):
        return False


def records_unapproved_weights(project_dir, model_id, cache):
    if not re.fullmatch(r"[A-Za-z0-9_-]+", model_id):
        return True
    model = project_dir / "models" / model_id / "model_meta.json"
    if model.is_symlink() or model.parent.is_symlink():
        return True
    try:
        metadata = json.loads(model.read_text(encoding="utf-8"))
        digest = metadata.get("initialWeightsSha256")
        if not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest):
            return True
        return metadata.get("pretrained") is not True or not weight_approved(cache, digest)
    except (OSError, ValueError, TypeError, AttributeError):
        return True


def implicit_goodbad(state):
    """Only an old good/bad project still using the implicit, name-based rule."""
    return (state.get("variant") == "goodbad" and "explicit_roles" not in state
            and not state.get("normal_label") and not state.get("normalRevision")
            and not state.get("normalLabelCleared") and not state.get("normalLabelRequired"))


def affected(data, cache, *, normal_checks=None):
    for directory in sorted((data / "projects").glob("*")):
        catalogue = directory / "v2" / "catalog.sqlite"
        legacy = directory / "v2" / "state.json"
        if any(p.is_symlink() for p in (directory, directory / "v2", catalogue, legacy)):
            continue
        if not legacy.is_file():
            continue
        manifest = directory / "project.json"
        if manifest.is_symlink():
            continue
        project = json.loads(manifest.read_text(encoding="utf-8"))
        if project["task"] not in ("detection", "segmentation") and not (
                normal_checks is not None and project["task"] == "classification"):
            continue
        if catalogue.is_file():
            with sqlite3.connect(f"{catalogue.resolve().as_uri()}?mode=ro", uri=True) as db:
                row = db.execute("select body from meta where id=1").fetchone()
                state = json.loads(row[0]) if row else {}
        else:
            state = json.loads(legacy.read_text(encoding="utf-8"))
        if project["task"] == "classification":
            if implicit_goodbad(state):
                normal_checks.append(directory)
            continue
        model = state.get("activeModelId")
        if model and records_unapproved_weights(directory, model, cache):
            yield directory, model


if __name__ == "__main__":
    data = Path(sys.argv[1])
    cache = Path(os.environ.get("PRETRAINED_WEIGHTS_CACHE_DIR") or data / "state/getitune-weights")
    normal_checks = []
    rows = list(affected(data, cache, normal_checks=normal_checks))
    for directory in normal_checks:
        print(f"업그레이드 시 정상 이름표 확인 예정 | {directory.name} | "
              "기존 이름에서 하나로 정해지면 기록합니다. 그 외에는 라인 검사를 중지하고 사진을 재검으로 보냅니다.",
              file=sys.stderr)
    for directory, model in rows:
        print(f"업그레이드 시 운영 모델 지정 해제 예정 | {directory.name} | {model}", file=sys.stderr)
    if rows and "--ack-pretrained-removal" not in sys.argv[2:]:
        print("지정 해제 대상을 확인한 뒤 --ack-pretrained-removal 옵션으로 다시 실행하십시오.", file=sys.stderr)
        sys.exit(3)
