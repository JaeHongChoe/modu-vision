"""Describe the same frozen cohort as the comparison route, without scoring a photo."""

import re

from fastapi import HTTPException

NOT_COMPARABLE = "비교할 모델의 학습 기록이나 같은 사진 묶음을 확인할 수 없습니다."
VALIDATION_ONLY = "이 비교에는 따로 둔 시험 사진이 필요합니다. 검증 성적은 모델 목록에서 확인하십시오."
ERRORS = {NOT_COMPARABLE: "assistant_not_comparable", VALIDATION_ONLY: "assistant_validation_only"}


def requests_validation(words):
    """Do not substitute a test-set comparison for a request to use only validation data."""
    from .project_creation import plain

    return any(re.search(
        r"검증(?:용)?\s*(?:사진|데이터|자료|세트|묶음|성적|결과|점수)?(?:만|으로|로|끼리|\s*기준)|"
        r"(?:시험|테스트)(?:용)?\s*(?:사진|자료|데이터|세트)?(?:을|를|은|는)?\s*(?:사용하지|쓰지|빼고|제외|열지|없이)|"
        r"\b(?:validation[- ]only|only (?:the )?validation|(?:on|using|use) (?:the )?validation|without (?:the )?test)\b",
        plain(message), re.IGNORECASE,
    ) for message in words)


def preview_comparison(project, user, models):
    from backend.api.v2 import access, model_manifests, store
    from backend.api.v2.display_names import model_number, trained_models
    from backend.api.v2.errors import ApiV2Error
    from backend.api.v2.model_kind import require_model_kind
    from backend.api.v2.training_options import comparison_cohort, recorded_test_photo_uses

    if len(models) != len(set(models)) or project["task"] == "image_enhancement":
        raise HTTPException(422, NOT_COMPARABLE)
    reading = project["task"] == "text_reading"
    previous = []
    basis = None
    with store.project_lock(project):
        try:
            access.require_action(access.role(store.metadata(project)[0], user), "operate")
        except ApiV2Error as exc:
            raise HTTPException(exc.status, exc.message) from None
        try:
            jobs = {mid: require_model_kind(project, mid) for mid in models}
            for mid, entry in jobs.items():
                if entry.get("deletedAt") or entry.get("last_state") != "done":
                    raise HTTPException(422, NOT_COMPARABLE)
                if reading:
                    from backend.api.v2.ocr_learning import comparison_digest

                    digest = comparison_digest(jobs, mid)
                else:
                    digest = entry.get("manifestDigest")
                if not digest:
                    raise HTTPException(422, NOT_COMPARABLE)
                state = model_manifests.read(project, digest)["state"]
                split, photos = comparison_cohort(state, "test" if reading else None)
                current = (split, {pid: row["sha256"] for pid, row in photos.items()})
                if not photos or (basis is not None and current != basis):
                    raise HTTPException(422, NOT_COMPARABLE)
                basis = current
                if recorded_test_photo_uses(entry):
                    previous.append(mid)
        except (ApiV2Error, KeyError, OSError, ValueError):
            raise HTTPException(422, NOT_COMPARABLE) from None

    split, photos = basis
    among = trained_models(store.preview_state(project))
    numbers = ", ".join(model_number(mid, among) for mid in models)
    lines = [f"비교할 모델 번호 · {numbers}"]
    if split == "test":
        if reading:
            lines.append(f"같은 시험 사진 {len(photos):,}장의 저장된 문자 읽기 성적을 비교합니다.")
        else:
            lines.append(f"따로 둔 시험 사진 {len(photos):,}장으로 비교합니다. 비교 기록이 없으면 새로 평가해 저장합니다.")
        if previous:
            lines.append(f"이미 비교나 검사 영향 확인에 시험 사진을 쓴 모델 번호 · {', '.join(model_number(mid, among) for mid in previous)}")
        lines.append("시험 결과를 보고 모델이나 보정 방법을 고르거나 기준값을 바꾸면 같은 사진을 독립적인 최종 성능 근거로 다시 쓸 수 없습니다.")
    else:
        lines.extend([f"따로 둔 시험 사진이 없어 검증 사진 {len(photos):,}장으로 비교합니다.",
                      "모델을 고르는 데 쓴 검증 사진으로 최종 성능을 확인할 수 없습니다."])
    return {"comparisonSplit": split, "writeChange": {"lines": lines}}
