"""Carry the server's label preview to human approval without disclosing file or class names."""

import sqlite3

from fastapi import HTTPException, Request
from pydantic import ValidationError

from .operation_preview import AMBIGUOUS_FOLDER


INVALID_LABEL_OPTIONS = "이름표의 파일 형식과 확인 상태를 다시 지정하십시오."
STALE_LABEL_PREVIEW = "이름표 미리보기와 적용할 자료가 다릅니다. 같은 자료와 확인 상태로 다시 미리 보십시오."


LABEL_FOLDER_UNAVAILABLE = "이름표를 가져올 서버 폴더를 확인할 수 없습니다. 등록이 해제됐거나 폴더가 바뀌었는지 확인한 뒤 다시 미리 보십시오."


def check_label_folder(core, user, project_id, name):
    """Keep the import route's source revision private to this run."""
    from backend.api.v2.errors import ApiV2Error
    from backend.api.v2.inspection_folders import label_input
    from backend.api.v2.label_exchange import require_label_task

    request = Request({"type": "http", "app": core, "state": {"team_actor": user}})
    project = core.state.context_registry.local_project(project_id, request)
    try:
        require_label_task(project)
        with label_input(request, project, name, preview=True) as (_, revision):
            return revision
    except ApiV2Error as exc:
        if exc.code == "folder_ambiguous":
            raise HTTPException(409, AMBIGUOUS_FOLDER) from None
        if exc.status == 403 or exc.code == "unsupported_task":
            raise HTTPException(exc.status, exc.message) from None
        raise HTTPException(409, LABEL_FOLDER_UNAVAILABLE) from None
    except (KeyError, ValueError, TypeError, OSError, sqlite3.Error):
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
            options["firstCornerAtHead"], options["mapping"], options["reviewEmpty"], options["duplicatePolicy"],
            options["replaceExisting"], options["replaceConfirmed"], options["leaveOutFaulty"])


def label_result(run, options, raw):
    from backend.api.v2.label_exchange import LabelPreview

    preview = LabelPreview.model_validate(raw["preview"], strict=True)
    spellings = sum(source != existing and source not in options["mapping"]
                    for source, existing in preview.classCollisions.items())
    numbers = dict(
        photos=preview.photos, matchedPhotos=preview.matchedPhotos,
        eligiblePhotos=preview.eligiblePhotos, eligibleMatches=preview.eligibleMatches,
        emptyPhotos=len(preview.emptyLabels), duplicatePhotos=len(preview.duplicatePhotos),
        unmatchedFiles=len(preview.unmatchedFiles), mergedClasses=len(preview.classCollisions),
        clipped=preview.boxesClipped, dropped=preview.boxesDropped,
        # What happens to the photos the project has already.
        attached=preview.attachedPhotos, new=preview.newPhotos,
        keptConfirmed=len(preview.keptConfirmed), keptUnconfirmed=len(preview.keptUnconfirmed),
        replaced=len(preview.replacedPhotos), replacedConfirmed=preview.replacedConfirmed,
        cleared=len(preview.clearedPhotos), protected=len(preview.protectedPhotos),
        repeated=len(preview.repeatedPhotos) if options["duplicatePolicy"] == "attach" else 0,
        skippedCopies=len(preview.duplicatePhotos) if options["duplicatePolicy"] == "skip" else 0,
        addedCopies=len(preview.duplicatePhotos) if options["duplicatePolicy"] == "add" else 0,
        # Photos without a mark that this import stores as confirmed without a defect.
        confirmedEmpty=(len(preview.confirmedEmpty) + (len(preview.emptyRecords) if options["reviewEmpty"] else 0)
                        if options["reviewed"] else 0),
        # What the import screen asks a person before it stores anything. The card refuses instead.
        unknownNames=len(preview.newLabels) + spellings, faultyLines=preview.faultyTotal,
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
