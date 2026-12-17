"""Carry the server's label preview to human approval without disclosing file or class names."""

import json
import os
from pathlib import Path
import sqlite3

from fastapi import HTTPException, Request
from pydantic import ValidationError

from .operation_preview import AMBIGUOUS_FOLDER


INVALID_LABEL_OPTIONS = "이름표의 파일 형식과 확인 상태를 다시 지정하십시오."
STALE_LABEL_PREVIEW = "이름표 미리보기와 적용할 자료가 다릅니다. 같은 자료와 확인 상태로 다시 미리 보십시오."


LABEL_FOLDER_UNAVAILABLE = "이름표를 가져올 서버 폴더를 확인할 수 없습니다. 사진과 이름표 파일을 직접 첨부하십시오."


def check_label_folder(core, name):
    """Require a live, accessible registration pointing to the same label source.

    The folder exchange currently resolves the installation file. Never use a
    deleted or remapped registration, or expose a path or inode to the caller.
    """
    from backend.api.v2.errors import ApiV2Error
    from backend.api.v2.folder_labels import FolderLabels
    from backend.api.v2.inspection_folders import registered, registry

    try:
        request = Request({"type": "http", "app": core})
        with registry(request) as db, registered(request, "input", name, db=db) as (path, fd):
            config = Path(os.environ["MODU_INSPECTION_FOLDERS"])
            expected = json.loads(config.read_text(encoding="utf-8"))["input"][name]
            if Path(expected) != path:
                raise ValueError
            info = os.fstat(fd)
            row = db.execute("select * from folders where name=?", (name,)).fetchone()
            if "name" in FolderLabels(db).issues(row):
                raise HTTPException(409, AMBIGUOUS_FOLDER)
            return row["id"], info.st_dev, info.st_ino
    except (ApiV2Error, KeyError, ValueError, TypeError, OSError, sqlite3.Error):
        raise HTTPException(409, LABEL_FOLDER_UNAVAILABLE) from None


def label_folder_title(body):
    if isinstance(body, dict) and body.get("previewToken"):
        return "등록 폴더의 이름표 적용"
    return "등록 폴더의 이름표 미리보기"


def validated_options(name, value):
    from backend.api.v2.label_exchange import LabelImport, StagedLabelApply

    schema = StagedLabelApply if name == "import_staged_labels" else LabelImport
    try:
        options = schema.model_validate(value, strict=True)
    except ValidationError:
        raise HTTPException(422, INVALID_LABEL_OPTIONS) from None
    if name == "import_labels_folder":
        if not options.folder:
            raise HTTPException(422, INVALID_LABEL_OPTIONS)
    elif options.folder is not None:
        raise HTTPException(422, INVALID_LABEL_OPTIONS)
    if name == "import_labels" and options.previewToken is not None:
        raise HTTPException(422, INVALID_LABEL_OPTIONS)
    return options.model_dump(mode="json")


def _scope(project, options):
    return (project, options["format"], options["folder"], options["reviewed"],
            options["firstCornerAtHead"], options["mapping"])


def label_result(run, options, raw):
    from backend.api.v2.label_exchange import LabelPreview

    preview = LabelPreview.model_validate(raw["preview"], strict=True)
    numbers = dict(
        photos=preview.photos, matchedPhotos=preview.matchedPhotos,
        emptyPhotos=len(preview.emptyLabels), duplicatePhotos=len(preview.duplicatePhotos),
        unmatchedFiles=len(preview.unmatchedFiles), mergedClasses=len(preview.classCollisions),
        clipped=preview.boxesClipped, dropped=preview.boxesDropped,
    )
    previews = run.setdefault("label_previews", {})
    job = raw.get("job")
    result = {"labelPreview": numbers, "reviewed": options["reviewed"], "applied": job is not None}
    if job is None:
        previews[preview.previewToken] = (_scope(run["project"], options), numbers)
    else:
        previews.pop(preview.previewToken, None)
        report = job.get("import") or {}
        if type(report.get("added")) is int:
            result["added"] = report["added"]
        if isinstance(report.get("skipped"), list):
            result["skippedCount"] = len(report["skipped"])
    return result


def label_target(run, target):
    token = target.get("previewToken")
    if token is None:
        return {"applying": False}
    saved = run.get("label_previews", {}).get(token)
    if not saved or saved[0] != _scope(run["project"], target):
        raise HTTPException(409, STALE_LABEL_PREVIEW)
    return {"applying": True, "labelPreview": saved[1]}
