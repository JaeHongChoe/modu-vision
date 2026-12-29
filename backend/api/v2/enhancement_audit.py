"""Run paired verdict comparisons on the model's frozen labelled photo cohort."""

import hashlib
from pathlib import Path
from typing import Literal
from time import monotonic

from fastapi import Request
from pydantic import BaseModel

from backend.assistant.catalogue import policy
from backend.engine.enhancement_runtime import Processor, LEARNED
from . import missed_evidence, model_manifests, model_timing, routes, store, training_options
from .enhancement import BASE, router, resolve, INSPECTION_TASKS
from .enhancement_options import EnhancementRecipe, ResolvedEnhancementRecipe, Strict
from .errors import ApiV2Error


class EnhancementVerdictCounts(BaseModel):
    total: int = 0
    defects: int = 0
    missed: int = 0
    falseRejects: int = 0
    review: int = 0
    meanMs: float = 0


class EnhancementVerdictChange(BaseModel):
    photoId: str
    before: Literal["OK", "NG", "REVIEW"]
    after: Literal["OK", "NG", "REVIEW"]
    defective: bool
    missedBefore: bool = False
    missedAfter: bool = False


class EnhancementComparison(BaseModel):
    before: EnhancementVerdictCounts
    after: EnhancementVerdictCounts
    changed: int
    newMisses: int
    recoveredMisses: int
    changes: list[EnhancementVerdictChange]


class EnhancementAuditResponse(Strict):
    modelId: str
    splitDigest: str
    recipe: ResolvedEnhancementRecipe
    validation: EnhancementComparison
    test: EnhancementComparison
    warmupPerMethod: int = 0
    device: model_timing.TimingDevice | None = None
    photoSize: model_timing.PhotoSize | None = None
    photoSizesVary: bool | None = None
    recommended: bool
    reason: str


def runtime_pair(project, model_id):
    task = project["task"]
    root = Path(project["models_dir"]) / model_id
    if task == "classification":
        from backend.engine.getitune_runtime import Classifier
        return Classifier(root), Classifier(root)
    if task == "detection":
        from backend.engine.getitune_detection import Detector
        return Detector(project, model_id), Detector(project, model_id)
    from backend.engine.segmentation_runtime import Segmenter
    return Segmenter(root), Segmenter(root)


def cohort(project, model_id, state):
    from .verdict import project_normal_classes
    from backend.api.routes_evaluation import _evaluation_class_semantics

    entry = state["jobs"][model_id]
    task = project["task"]
    # A recorded miss stays a defect here too, whatever its label or the role of its label says today.
    counted = missed_evidence.overlay(project, state)
    digest = training_options.split_digest(missed_evidence.trainable(project, counted))
    if entry.get("splitDigest") != digest:
        raise ApiV2Error(409, "enhancement_split_changed", "모델의 동결 분할과 현재 사진·이름표가 다릅니다.")
    base, alternative = runtime_pair(project, model_id)
    normals = set()
    if task == "classification":
        meta = base.metadata
        roles = _evaluation_class_semantics(meta, task)["roles"]
        normals = project_normal_classes(meta["classes"], state, roles)
        if not normals:
            raise ApiV2Error(422, "normal_label_required",
                             "놓친 불량과 과검출을 비교하려면 양품과 불량을 판정하는 모델이 필요합니다.")
    photos = {k: [] for k in ("val", "test")}
    for photo_id, photo in counted["photos"].items():
        split = photo.get("split")
        if split not in photos:
            continue
        if task == "classification":
            if photo["label"] not in meta["classes"] and not photo.get(missed_evidence.FLAG):
                continue
            defective = photo["label"] not in normals or bool(photo.get(missed_evidence.FLAG))
        else:
            if not photo.get("reviewed"):
                continue
            defective = bool(photo.get("boxes") if task == "detection" else photo.get("defectPixels"))
        photos[split].append((photo_id, photo, defective))
    if any(not any(b for _, _, b in rows) or not any(not b for _, _, b in rows) for rows in photos.values()):
        raise ApiV2Error(422, "enhancement_audit_labels", "검증·시험에 각각 양품과 불량 사진이 필요합니다.")
    return digest, base, alternative, photos, normals


def compare(run, rows, *, task, normals=()):
    before, after = EnhancementVerdictCounts(), EnhancementVerdictCounts()
    changes = []
    new_misses = recovered_misses = 0
    for photo_id, photo, defective in rows:
        decisions, misses = [], []
        for counts, enabled in ((before, False), (after, True)):
            start = monotonic()
            result = run(photo, enabled)
            if not training_options._scorable(task, result):
                raise ValueError("사진을 평가하지 못했습니다.")
            decision = result.get("verdict")
            missed = defective and training_options.pass_candidate(result, task, normals)
            if decision not in {"OK", "NG", "REVIEW"}:
                raise ValueError("양품·불량·재검 판정이 필요합니다.")
            counts.meanMs += (monotonic() - start) * 1000
            counts.total += 1
            counts.defects += defective
            counts.missed += missed
            counts.falseRejects += not defective and decision == "NG"
            counts.review += decision == "REVIEW"
            decisions.append(decision)
            misses.append(missed)
        if decisions[0] != decisions[1] or misses[0] != misses[1]:
            changes.append(EnhancementVerdictChange(
                photoId=photo_id, before=decisions[0], after=decisions[1], defective=defective,
                missedBefore=misses[0], missedAfter=misses[1]))
        # A held misclassification newly allowed to pass is unsafe even if both predictions were good.
        released = defective and decisions[0] != "OK" and decisions[1] == "OK"
        new_misses += (not misses[0] and misses[1]) or released
        recovered_misses += misses[0] and not misses[1]
    for counts in (before, after):
        counts.meanMs = round(counts.meanMs / counts.total, 3)
    return EnhancementComparison(before=before, after=after, changed=len(changes), changes=changes,
                      newMisses=new_misses, recoveredMisses=recovered_misses)


def timing_context(photos):
    sizes = set()
    for rows in photos.values():
        for _, photo, _ in rows:
            width, height = photo.get("width"), photo.get("height")
            if not all(type(n) is int and n > 0 for n in (width, height)):
                return {}
            sizes.add((width, height))
    if len(sizes) == 1:
        width, height = sizes.pop()
        return dict(photoSizesVary=False, photoSize=dict(width=width, height=height))
    return dict(photoSizesVary=True) if sizes else {}


def recommend(validation, test, learned):
    rows = (validation, test)
    if any(row.after.missed > row.before.missed for row in rows):
        return False, "missed_defects_increased"
    if any(row.newMisses for row in rows):
        return False, "new_missed_defects"
    if learned:
        return False, "learned_enhancement_requires_review"
    metrics = ("missed", "falseRejects", "review")
    changes = [getattr(row.after, key) - getattr(row.before, key) for row in rows for key in metrics]
    if any(change > 0 for change in changes) or not any(change < 0 for change in changes):
        return False, "no_consistent_benefit"
    return True, "frozen_cohort_improved"


@router.post(BASE + "/models/{model_id}/enhancement/audit", response_model=EnhancementAuditResponse, response_model_exclude_unset=True,
             openapi_extra=policy("compute", EnhancementRecipe))
def audit_enhancement(project_id: str, model_id: str, request: Request, body: EnhancementRecipe):
    project = routes._project(request)
    if project["task"] not in INSPECTION_TASKS:
        raise ApiV2Error(422, "unsupported_task", "이 프로젝트는 판정 비교를 지원하지 않습니다.")
    with store.project_lock(project):
        routes._model(request, project, model_id)
        state = store.read_state(project)
        root = Path(project["models_dir"]) / model_id
        if (root / "patch.onnx").exists():
            raise ApiV2Error(422, "unsupported_model", "일반 분류·검출·분할 모델을 선택하십시오.")
        spec, graph = resolve(project, body)
        if spec["scale"] != 1 and project["task"] != "classification":
            raise ApiV2Error(422, "enhancement_geometry", "검출과 분할은 원본 크기를 유지해야 합니다.")
        try:
            digest, base, alternative, photos, normals = cohort(project, model_id, state)
            if spec["method"] == "restoration":
                from .enhancement import check_held_out
                check_held_out(project, state, spec)
            base.enhancement = None
            alternative.enhancement = Processor(spec, graph)

            def run(photo, enabled):
                # Verify the bytes used in both runs match the labelled original.
                # A recorded miss can have another folder than its photo: read its kept original.
                path = (model_manifests.object_path(project, photo["sha256"]) if photo.get(missed_evidence.FLAG)
                        and photo.get("sha256") else store.photo_path(project, photo))
                data = path.read_bytes()
                if hashlib.sha256(data).hexdigest() != photo["sha256"]:
                    raise ValueError("동결 분할의 사진 파일이 바뀌었습니다.")
                return routes._predict(request, project, model_id, data, photo["file"],
                                       policy_state=state, runtime=alternative if enabled else base,
                                       audit=True)

            # Prepare both lazy sessions on the same validation photo. Re-run
            # that photo in the measured cohort, leaving test photos untouched
            # until both methods have been prepared and validation has finished.
            warmup = photos["val"][:1]
            compare(run, warmup, task=project["task"], normals=normals)
            validation = compare(run, photos["val"], task=project["task"], normals=normals)
            test = compare(run, photos["test"], task=project["task"], normals=normals)
            # Only a completed comparison exposes the scores. Keep this separate
            # from the original evaluation and its release evidence.
            if state["jobs"][model_id].get("testPhotosUsedForEnhancement") is not True:
                with store.edit_job(project, model_id) as entry:
                    entry["testPhotosUsedForEnhancement"] = True
        except (OSError, ValueError, RuntimeError, KeyError) as exc:
            raise ApiV2Error(409, "enhancement_audit_failed", "동결 분할에서 판정 비교를 완료하지 못했습니다.") from exc
    recommended, reason = recommend(validation, test, spec["method"] in LEARNED)
    return dict(modelId=model_id, splitDigest=digest, recipe=spec, validation=validation,
                test=test, recommended=recommended, reason=reason, warmupPerMethod=len(warmup),
                device=model_timing.device(), **timing_context(photos))
