"""Check the project type and the optional engines before showing or using an approval."""

from fastapi import HTTPException
import httpx
from pydantic import ValidationError

from .approval_values import UNAVAILABLE

DRAFT_WRITES = {"put_region_draft", "delete_region_draft"}
READING = DRAFT_WRITES | {"create_reader", "fine_tune", "accept"}
SMART = {"start_embeddings", "create_smart_proposal", "propagate_smart_prompt"}
NEEDED = READING | SMART | {"set_recipe", "audit_enhancement", "paired_training"}
SMART_TASK = "불량 위치 검출 또는 불량 영역 분할 프로젝트를 여십시오."
SMART_ENGINE = "스마트 라벨 엔진을 사용할 수 없습니다. 관리자에게 설치 상태를 확인해 달라고 요청하십시오."
INACTIVE = "진행 중인 특징 계산을 찾을 수 없습니다. 현재 프로젝트와 작업 번호, 처리 상태를 확인하십시오."
UNKNOWN = "특징 계산 결과를 확인할 수 없습니다. 다시 요청하기 전에 작업 상태를 조회하십시오."
READING_TASK = "문자 읽기 프로젝트를 여십시오."
READING_ENGINE = "선택한 문자 읽기 모델이 설치되지 않았습니다."
READING_TRAINING = "문자 읽기 추가 학습 환경이 설치되지 않았습니다."
READING_DRAFT_CHANGED = "문자 영역 초안이 바뀌었거나 만료되었습니다. 최신 초안을 확인한 뒤 다시 요청하십시오."
RESTORATION_ENGINE = "사진 복원 학습 환경이 설치되지 않았습니다."
RESTORATION_TASK = "사진 복원, 분류, 불량 위치 검출 또는 불량 영역 분할 프로젝트를 여십시오."
RECIPE_TASK = "분류, 불량 위치 검출 또는 불량 영역 분할 프로젝트를 여십시오."
RECIPE_SIZE = "불량 위치 검출과 불량 영역 분할은 원본 크기를 유지해야 합니다."
ERRORS = {
    SMART_TASK: "assistant_smart_task",
    SMART_ENGINE: "assistant_smart_engine",
    INACTIVE: "assistant_embedding_inactive",
    UNKNOWN: "assistant_embedding_unknown",
    READING_TASK: "assistant_reading_task",
    READING_DRAFT_CHANGED: "assistant_reading_draft_changed",
    READING_ENGINE: "assistant_reading_engine",
    READING_TRAINING: "assistant_reading_training",
    RESTORATION_ENGINE: "assistant_restoration_engine",
    RESTORATION_TASK: "assistant_restoration_task",
    RECIPE_TASK: "assistant_recipe_task",
    RECIPE_SIZE: "assistant_recipe_size",
}


async def draft_change(run, base, name, args):
    """Drafts are private and revisioned separately from the project's ETag."""
    from backend.api.v2.region_drafts import RegionDraftResponse, RegionDraftUpdate

    deleting = name == "delete_region_draft"
    try:
        response = await run["client"].get(base + "/ocr/region-draft")
        if not response.is_success:
            raise HTTPException(422, UNAVAILABLE)
        current = RegionDraftResponse.model_validate_json(response.content)
        update = None if deleting else RegionDraftUpdate.model_validate(args["body"])
    except (httpx.RequestError, ValidationError, KeyError):
        raise HTTPException(422, UNAVAILABLE) from None
    revision = args.get("revision") if deleting else update.revision
    old = current.draft
    if revision != current.revision or (deleting and old is None):
        raise HTTPException(409, READING_DRAFT_CHANGED)
    if old is None:
        lines = ["이 계정에 저장된 문자 영역 초안이 없습니다."]
    else:
        lines = [f"이 계정의 기존 초안 · 영역 {len(old.regions)}개 · 정답 사진 {len(old.calibration)}장"]
    if deleting:
        lines.append("초안의 영역과 정답을 모두 삭제합니다. 이미 만든 리더는 그대로입니다.")
    else:
        new = update.draft
        lines.append(f"저장할 초안 · 영역 {len(new.regions)}개 · 정답 사진 {len(new.calibration)}장")
        if old and old.calibration and old.calibration != new.calibration:
            lines.append("초안 전체를 바꾸므로 새 초안에 포함하지 않은 기존 정답은 사라집니다.")
        lines.append("초안을 저장해도 운영 리더는 바뀌지 않습니다.")
    return {"writeChange": {"lines": lines}}


def reader_change(run, project, body, models=()):
    from backend.api.v2.display_names import model_number

    lines = [f"영역 {len(body['regions'])}개로 리더를 만듭니다."]
    if active := project.get("activeModelId"):
        lines.append(f"운영 리더 {model_number(active, models)}의 지정은 유지됩니다.")
    elif run["access"].get("canDesignate"):
        lines.append("운영 리더가 없어 새 리더를 운영 리더로 지정합니다.")
    else:
        lines.append("지정 권한이 없어 새 리더를 만들기만 합니다.")
    return {"writeChange": {"lines": lines}}


def embedding_status(data, jid=None):
    if (not isinstance(data, dict) or not isinstance(data.get("id"), str)
            or not data["id"] or (jid is not None and data["id"] != jid)
            or data.get("state") not in ("running", "stopped", "done", "failed")
            or type(data.get("total")) is not int or type(data.get("completed")) is not int
            or not 0 <= data["completed"] <= data["total"]
            or (data["state"] == "done" and data["completed"] != data["total"])):
        raise HTTPException(422, UNKNOWN)
    return {k: data[k] for k in ("id", "state", "completed", "total")}


async def embedding_change(run, base, name, target, project):
    if name == "start_embeddings":
        total = project.get("photoCount")
        if type(total) is not int or total < 0:
            raise HTTPException(422, UNAVAILABLE)
        lines = [f"프로젝트 사진 {total:,}장의 스마트 라벨 특징을 미리 계산합니다.",
                 "기존 이름표는 바뀌지 않습니다. 접수한 뒤 진행 상태를 따로 확인하십시오."]
    else:
        jid = target["jid"]
        if not isinstance(jid, str) or len(jid) != 32 or not all(c in "0123456789abcdef" for c in jid):
            raise HTTPException(422, INACTIVE)
        response = await run["client"].get(f"{base}/smart-embedding-jobs/{jid}")
        if not response.is_success:
            raise HTTPException(422 if response.status_code == 404 else response.status_code, INACTIVE)
        state = embedding_status(response.json(), jid)
        if state["state"] != "running":
            raise HTTPException(422, INACTIVE)
        # Progress can change during review. Bind the operation to the job ID, state and total.
        lines = [f"사진 {state['total']:,}장의 특징 계산을 중지하도록 요청합니다.",
                 "이미 계산한 특징은 지우지 않습니다. 중지 요청을 접수한 뒤 종료 여부를 확인하십시오."]
    return {"writeChange": {"lines": lines}}


def check(name, task, args):
    if name in SMART:
        from backend.api.v2.label_drafts import sam_installed

        if task not in ("detection", "segmentation"):
            raise HTTPException(422, SMART_TASK)
        if not sam_installed():
            raise HTTPException(409, SMART_ENGINE)
        return
    if name in READING:
        if task != "text_reading":
            raise HTTPException(422, READING_TASK)
        if name == "create_reader":
            from backend.api.v2.ocr_family import Reader, installed_pair

            try:
                reader = Reader.model_validate(args["body"])
            except (KeyError, ValidationError):
                raise HTTPException(422, UNAVAILABLE) from None
            if not installed_pair(reader.detector, reader.recognizer):
                raise HTTPException(409, READING_ENGINE)
        if name == "fine_tune":
            from backend.api.v2.ocr_family import training_engine

            if not training_engine():
                raise HTTPException(409, READING_TRAINING)
        return

    from backend.api.v2.enhancement import INSPECTION_TASKS, TASK, EnhancementRecipe, engine

    if name == "paired_training":
        if task not in INSPECTION_TASKS | {TASK}:
            raise HTTPException(422, RESTORATION_TASK)
        if not engine():
            raise HTTPException(409, RESTORATION_ENGINE)
    elif name in {"set_recipe", "audit_enhancement"}:
        if task not in INSPECTION_TASKS:
            raise HTTPException(422, RECIPE_TASK)
        body = args.get("body")
        raw = body if name == "audit_enhancement" else (body or {}).get("recipe")
        if raw is not None and task != "classification":
            try:
                spec = EnhancementRecipe.model_validate(raw).resolved()
            except ValidationError:
                raise HTTPException(422, UNAVAILABLE) from None
            if spec["scale"] != 1:
                raise HTTPException(422, RECIPE_SIZE)
