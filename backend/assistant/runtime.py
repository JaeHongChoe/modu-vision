"""Single-listener run executor. Only session-authenticated ASGI calls reach product routes."""

import asyncio
import hashlib
import json
import re
import sqlite3
import time
from contextlib import closing, nullcontext
from urllib.parse import quote
from uuid import uuid4

import httpx
from fastapi import HTTPException

from backend import release_gate
from backend.api.v2 import (approval_revision, line_keys, live_copies, model_version, pass_holds, pass_releases, photo_approval, photo_tags,
                            prelabel, project_removal, read_form)
from backend.api.v2.access import ACTION_DENIAL, CREATE_DENIAL, CREATING_ROUTES, PATCH_MANAGED_FIELDS
from backend.api.v2.decision_reasons import MESSAGES, NEVER_OPENS, NEVER_OPENS_BEFORE
from backend.api.v2.errors import ApiV2Error, storage_full
from backend.api.v2.store import clean_label, named

from .catalogue import catalogue
from .photo_edits import (
    DELETION_UNAVAILABLE, REVISION_ERRORS, RevisionError, checked_labels, deletion_body, import_counts,
)
from .replies import INVALID, UNCONFIRMED, InvalidReply, UnconfirmedAction, reply_for_display, require_text
from .local_provider import LocalProvider, LocalProviderError
from .provider import BudgetExceeded, MODELS, OpenAIProvider
from .route_policy import APPROVAL_FIELDS
from .usage import snapshot as usage_snapshot
from . import (
    approval_delivery, approval_values, collection_pages, decision_preview, intent, job_preview, operation_preview, own_page, photo_edits, project_deletion,
    comparison_preview, prelabel_preview, project_creation, review_preview, write_preview,
    records_preparing, settings_preview, task_preview, transcript_preview, trend_summary,
)
from .label_preview import (
    LABEL_FOLDER_UNAVAILABLE, STALE_LABEL_PREVIEW, label_folder_title,
    label_result, label_target, validated_options,
)
from .tool_help import AREAS, HELP, PROVIDER_NAMES, ROUTE_NAMES, TOOL_AREA, provider_schema

RECEIPT_TOOLS = {
    "create_project", "inspect_uploaded", "inspect_folder", "start_watch", "reevaluate",
    "start_training", "search_models", "start_prelabel", "create_reader", "fine_tune",
    "paired_training", "create_snapshot", "create_evaluation_sheet", "create_model_report",
    "create_inspection_report", "create_evaluation_sheet_report", "compare_models",
    "compare_field", "compare_unseen", "start_acceleration_check",
    "copy_inspection", "add_defect_reference", "measure_model_timing",
}
RECEIPT_UNKNOWN = "응답을 받지 못해 접수 여부를 확인하지 못했습니다. 작업 기록을 확인하십시오."
NORMAL_LABEL_MISSING = "양품 이름표를 찾을 수 없습니다. 사진과 이름표에서 등록된 이름표를 확인한 뒤 다시 요청하십시오."
DESTINATION_CHANGED = "도우미 연결이 바뀌었습니다. 처리한 단계와 요청을 보낼 곳을 확인한 뒤 다시 요청하십시오."
SAME_SETTINGS = "현재 설정과 같습니다. 바꿀 값이 없어 저장하지 않았습니다."
SETTING_UNAVAILABLE = "현재 프로젝트에서 확인할 수 없는 설정입니다. 프로젝트와 변경할 항목을 확인하십시오."
NOT_KNOWN = "not_known"   # what stands where a project has no numbers now: neither a zero nor an empty list
STORAGE_WARNING = "서버의 저장 공간이 부족합니다. 관리자에게 공간 확보를 요청하십시오. 이미 접수된 작업은 작업 화면에서 확인하십시오."


TITLES = dict(
    reindex_photos="사진 전체 재색인",
    bulk_move="선택 사진 이름표 변경",
    reserve_import="가져오기 준비",
    verify_photos="사진 원본 확인",
    project_models="완료한 모델 목록",
    training_catalogue="학습 모델·설정 보기",
    compare_models="같은 사진으로 모델 비교",
    search_models="여러 후보 모델 학습",
    activate_model="운영 모델 지정",
    designations="운영 모델 지정 이력",
    designation_preview="운영 모델 지정 전 확인",
    acceleration_status="검사 실행 가속 측정", acceleration_check="가속 실행 측정 결과",
    training_estimate="예상 학습 시간",
    training_history="프로젝트의 학습 기록",
    training_curves="학습 곡선(회차별 손실·검증 점수)", model_timing="모델의 한 장 처리 시간", measure_model_timing="모델 처리 시간 측정",
    candidate_training_estimate="후보 설정의 예상 학습 시간",
    training_preflight="학습 전 메모리 확인",
    describe_model="모델 이름과 메모 변경",
    undo_inspection="사진 확정 되돌리기",
    mask_labelme="LabelMe 영역 표시 내보내기",
    photo_preview="확대 미리보기",
    v2_capabilities="샘플 프로젝트 지원 확인",
    list_projects="프로젝트 목록",
    create_project="프로젝트 만들기",
    get_project="프로젝트 확인",
    patch_project="프로젝트 설정 변경",
    delete_project="프로젝트 삭제",
    import_photos="사진 가져오기",
    import_labels="이름표 파일 미리보기",
    label_import_folders="등록 폴더의 종류별 하위 폴더 확인",
    import_labels_folder="등록 폴더에서 이름표 미리보기 및 가져오기",
    export_labels="프로젝트 이름표 내려받기",
    delete_model="모델 파일 삭제",
    project_disk_usage="프로젝트 디스크 사용량",
    server_disk_usage="서버 디스크 사용량",
    archive_inspection="검사 보관",
    inspection_archive_status="검사 보관 상태",
    delete_inspection="보관한 검사 삭제",
    artifact_audit="모델과 결과 파일의 변경 기록 확인",
    retention_settings="모델 자동 정리 설정 확인",
    set_retention="모델 자동 정리 설정 변경",
    list_photos="사진·이름표 확인",
    photo_thumbnail="미리보기",
    patch_photo="사진 이름표 변경",
    delete_photo="사진 삭제",
    delete_photos="선택 사진 삭제",
    create_label="이름표 만들기",
    rename_label="이름표 변경",
    delete_label="이름표 삭제",
    start_training="모델 학습",
    get_job="작업 상태 확인",
    cancel_job="작업 중지",
    start_watch="실시간 검사 시작", watch_control="실시간 검사 일시 정지·다시 시작",
    revoke_inference_key="생산 라인 키 회수", decisions="결정 기록 확인",
    operation_day="서버의 검사 날짜 확인", decision_summary="하루 판정 집계 조회",
    inspection_folders="등록 폴더 확인", inspect_uploaded="첨부 사진 검사",
    inspect_folder="등록 폴더 검사", list_inspections="검사 목록 확인",
    inspection_status="검사 진행 확인", cancel_inspection="검사 중지",
    server_gpus="서버 GPU 사용 상태 확인", set_gpu_settings="학습 GPU와 동시 실행 수 설정",
    review_region="검사 영역 판정",
    inspection_results="사진별 검사 결과 확인", inspection_image="검사 사진 확인",
    review_inspection="재검 사진 판정 확정", inspection_csv="검사 결과 파일 내려받기",
    copy_inspection="판정별 폴더에 사진 복사", download_model_package="모델 패키지 내려받기",
    model_results="모델 평가 결과 확인",
    evaluation_charts="점수 분포와 판정 기준 미리 보기",
    routing_forecast="사람이 확인할 양",
    calibration_preview="첫날 기준 맞춤 확인",
    reject_safety="자동 불합격 중지 확인",
    model_photo="학습 당시 사진 보기",
    model_evaluations="추가 평가 이력 확인",
    missed_evaluation_photos="다시 평가한 사진의 놓친 불량과 오분류 확인",
    reevaluate="현재 기준으로 다시 평가",
    create_model_report="모델 결과 보고서 생성",
    create_inspection_report="현장 검사 보고서 생성",
    report_status="보고서 생성 상태 확인",
    download_report="보고서 파일 내려받기",
    predict="새 사진 판정",
    get_mask="불량 마스크 조회",
    mask_overlay="분할 결과 이미지 조회",
    put_annotation="사진의 박스 저장",
    detection_original="원본 확인",
    get_prelabel_calibration="사전 박스 제안 수 확인",
    start_prelabel="사전 박스 보정 또는 생성",
    get_prelabel_photo="사진별 사전 박스와 검수 이력 조회",
    review_prelabel="사전 박스 검수 기록",
    anomaly_heatmap="이상 영역 확인",
    anomaly_auto_ok="자동 합격 허용 변경",
    enhancement_catalogue="화질 개선 방법과 설치 상태 확인",
    get_recipe="프로젝트 화질 개선 설정 확인",
    set_recipe="다음 학습의 화질 개선 전처리 설정",
    preview_enhancement="원본과 파생 사진 미리보기",
    paired_training="사진 쌍 복원 학습",
    audit_enhancement="검증·시험 사진의 보정 전후 판정 비교",
    home_summary="시작 화면 요약",
    operations_status="운영 입력과 모델 상태 확인",
    list_pass_copies="확인할 합격 사본 목록 조회",
    photo_counts="사진과 이름표 수 확인",
    get_gpu_settings="GPU 허용 범위와 동시 작업 수 확인",
    server_queue="서버 작업 대기열",
    list_inference_keys="생산 라인 키 목록",
    webhook_state="통보(웹훅) 상태",
    alert_mail_state="메일 통보 상태",
    inspection_region="검사 영역과 운영 모델의 영역 평가 상태",
    alert_mail_failures="메일 통보 전송 실패 목록",
    list_registered_folders="서버에 등록된 폴더",
    create_reader="형식 규칙을 갖춘 문자 읽기 모델 생성",
    propose="문자 읽기 영역 제안",
    transcript="문자 전사 상태 확인",
    accept="문자 전사 확정",
    fine_tune="문자 읽기 추가 학습",
    get_region_draft="문자 영역 초안 조회",
    put_region_draft="문자 영역 초안 저장",
    delete_region_draft="문자 영역 초안 삭제",
    crop="부품 축 정렬 사진 생성",
    converted_labels="회전 박스 미리보기",
    generate_synthetic_preview="합성 불량 미리보기 만들기",
    synthetic_asset="합성 불량 미리보기 조회",
    import_staged_labels="미리 본 이름표 적용",
    create_smart_proposal="스마트 마스크 초안 생성",
    get_smart_proposal="스마트 마스크 초안 조회",
    propagate_smart_prompt="확정 마스크로 다른 사진의 초안 생성",
    start_embeddings="스마트 라벨 특징 계산 시작",
    embedding_status="스마트 라벨 특징 계산 진행 확인",
    cancel_embeddings="스마트 라벨 특징 계산 중지",
    project_access="프로젝트 접근 권한 조회",
    set_access="프로젝트 접근 범위 변경",
    assign_role="프로젝트 역할 변경",
    configure="통보(웹훅) 주소 변경",
    drift_report="현장 데이터 변화 확인",
    drift_watch_status="변화 감지 상태 확인",
    line_response="라인 응답 시간과 과부하 확인",
    drift_earlier_passes="보류 전에 합격한 사진 확인",
    operation_trends="운영 추이 확인", search_decisions="부품 번호·사진 이름으로 결정 기록 검색",
    drift_thresholds="변화 감지 허용 범위 변경",
    send_candidate="현장 사진을 학습 후보로 보내기",
    field_summary="현장 학습 후보 요약",
    freeze_holdout="현장 검증 사진 고정",
    compare_field="고정 현장 사진에서 모델 비교",
    review_queue="확인할 일 목록 확인",
    get_field_settings="표본 확인과 양품만으로 학습한 모델의 시작 설정 보기",
    field_settings="표본 확인과 양품만으로 학습한 모델의 시작 설정 변경",
    confirm_line="라인 검사 판정 확정 또는 되돌리기",
    get_review_settings="두 사람 확인 설정 보기",
    review_settings="두 사람 확인 설정 변경",
    flag_expert="전문가 확인 요청",
    disagreements="두 사람의 의견이 다른 사진 조회",
    review_action="확인할 일의 항목 처리",
    ask_label_confirmation="이름표 확인 요청",
    list_label_requests="이름표 확인 요청 목록",
    result_heatmap="모델 판정 근거 이미지 확인",
    label_queue="먼저 이름표를 붙일 사진 조회",
    photo_search="조건으로 사진 찾기",
    photo_facets="태그·촬영 정보별 사진 수",
    photo_selection_summary="고른 사진의 태그와 촬영 정보 확인",
    apply_photo_info="사진 태그·촬영 정보 지정",
    list_snapshots="저장한 시점 목록",
    create_snapshot="자료 시점 저장",
    snapshot_detail="저장한 시점과 지금 비교",
    delete_snapshot="저장한 시점 지우기",
    export_snapshot="저장한 시점 사진 목록 내려받기",
    assignable_people="사진을 맡을 수 있는 사람 조회",
    assign_photos="사진 맡기기",
    exclude_photos="사진 제외",
    restore_photos="제외한 사진 되돌리기",
    excluded_photos="제외한 사진 목록",
    excluded_thumbnail="제외한 사진 미리보기",
    purge_excluded="제외한 사진 영구 삭제",
    label_quality="이름표 일치 점수와 사람별 작업량 조회",
    defect_book="불량 정의서 조회",
)
NAMED = {"compare_models", "inspection_status", "watch_control", "cancel_inspection", "copy_inspection", "inspection_csv",
         "download_model_package", "mask_labelme", "export_snapshot"}
DOWNLOADS = {"download_model_package", "inspection_csv", "mask_labelme", "export_labels", "download_report",
             "export_snapshot"}


DEFAULT = dict(
    model=MODELS[0], steps=24, tokens=120000, seconds=1800, allow_filenames=False,
    # "local": an on-premises OpenAI-compatible server (local_provider.py). local_tools is the
    # tool-calling result of the last connection test (None until tested).
    provider="openai", local_url=None, local_model=None, local_ca=None, local_tools=None,
)
INSPECTION_VERDICTS = {"합격": "OK", "불합격": "NG", "재검": "REVIEW"}
REASON_CODES = MESSAGES.keys() | {
    "processing_failed", "region_count_changed", "reference_size_changed", "ocr_engine_error",
    "learned_enhancement_requires_review", "confirmed_field_photos_at_least_10",
}


def no_pass_reason(row):
    """Why the model of this photo or decision record never gives a pass (``decision_reasons.never_opens``), or None.
    A photo of an inspection names it; a record of the ledger has the sentence beside its codes."""
    if (named := row.get("passHoldReason")) in NEVER_OPENS:
        return named
    details = row.get("reasonDetails")
    said = [one.get("message") for one in details if isinstance(one, dict)] if isinstance(details, list) else []
    known = {**NEVER_OPENS_BEFORE, **{sentence: code for code, sentence in NEVER_OPENS.items()}}
    return next((known[sentence] for sentence in said if isinstance(sentence, str) and sentence in known), None)


def standing_verdicts(shown, rows):
    """Give each inspection photo the verdict that stands: the person's decision before the model's word, and a
    re-check while that decision is withdrawn. The rows say re-check themselves for a pass that is none now
    (``inspection.current_verdicts``). A class of a sorting run may be named OK or NG: with a prediction only a pass
    or fail verdict is replaced."""
    for item, row in zip(shown, rows):
        # A photo judged as pass or fail names its good label; a photo of a sorting run has none.
        judged = row.get("verdict") in ("OK", "NG") or (row.get("verdict") == "REVIEW" and (
            not row.get("prediction") or row.get("appliedNormalLabel") is not None))
        if row.get("needsReview"):
            item["verdict"] = "REVIEW"
        elif row.get("closureReason"):
            item["verdict"] = "NG"
        elif judged and row.get("decision") in ("OK", "NG", "REVIEW"):
            item["verdict"] = row["decision"]


def reject(status=409, detail="현재 요청을 수행할 수 없습니다."):
    raise HTTPException(status, detail)


class GoodLabelUnread(HTTPException):
    """The good label stays. The sentence of the route says which evaluation is not read yet and what to do about it."""


class InspectionRefused(HTTPException):
    """The inspection route has refused the operating model at the saved threshold."""


def server_message(response):
    try:
        message = response.json().get("message")
    except (ValueError, AttributeError):
        return None
    return message if isinstance(message, str) and message.strip() else None


def card_changes(before, after):
    """Readable names of the approval card values that differ between the card and now."""
    from .approval_labels import FIELDS

    keys = sorted(k for k in before.keys() | after.keys() if before.get(k) != after.get(k))
    names = list(dict.fromkeys(FIELDS.get(k, "승인 카드에 표시한 값") for k in keys))
    return names or ["승인 카드에 표시한 값"]


INSPECTION_FILES_GONE = "검사할 사진을 다시 확인할 수 없습니다. 사진을 다시 첨부하십시오."
INSPECTION_MODEL_GONE = "이 프로젝트에 검사할 모델이 없습니다. 운영에서 사용할 모델을 확인하십시오."
KEY_CHANGED = "프로젝트나 라인 키의 설정 또는 회수 상태가 바뀌어 회수하지 않았습니다. 발급한 키를 다시 확인하십시오."
KEY_UNAVAILABLE = "이 프로젝트에서 회수할 수 있는 키를 찾지 못했습니다. 발급한 키에서 키의 이름과 회수 상태를 확인하십시오."
KEY_UNKNOWN = "회수 결과를 확인하지 못했습니다. 다시 요청하기 전에 발급한 키에서 회수 상태를 확인하십시오."
PROJECT_UNCONFIRMED = "승인한 프로젝트의 상태와 이름을 확인하지 못해 변경하지 않았습니다. 프로젝트를 다시 확인한 뒤 요청하십시오."
WEBHOOK_CHANGED = "통보 설정이나 전송 대기 내역이 바뀌었습니다. 수신 주소와 대기 건수를 확인한 뒤 다시 요청하십시오."
WEBHOOK_DISABLED = "이 프로젝트의 통보(웹훅)는 이미 꺼져 있습니다. 설정을 변경하지 않았습니다."
DECISION_UNREAD = "어느 판정을 사용할지 확인할 수 없습니다. 결정 기록을 다시 조회한 뒤 요청하십시오."
WEBHOOK_INVALID = "통보 주소를 저장하지 않았습니다. 인증 정보가 없는 HTTPS 수신 주소와 허용 목록을 확인하십시오."
WEBHOOK_MISSING = "먼저 프로젝트 설정에서 통보 주소와 서명 암호를 설정하십시오."
GPU_CHANGED = "학습 GPU 설정이 바뀌어 저장하지 않았습니다. 관리 → GPU에서 현재 설정을 확인하십시오."
GPU_CPU_ONLY = "이 서버는 CPU로 학습하므로 GPU 설정을 변경하지 않았습니다."
GPU_UNAVAILABLE = "학습에 사용할 GPU를 확인할 수 없어 설정을 변경하지 않았습니다. 관리 → GPU에서 장치 상태와 번호를 확인하십시오."


ROLE_NAMES = {
    "viewer": "보기 전용", "inspector": "검사자", "labeller": "라벨러",
    "manager": "프로젝트 담당자", "team": "팀원", "admin": "서버 관리자",
}
ACTION_NAMES = {
    "read": "조회", "label": "라벨링", "inspect": "검사 판정", "review": "검토",
    "export": "자료 내려받기", "operate": "프로젝트 운영·모델 학습", "manage": "프로젝트 관리", "admin": "서버 관리",
}


def approval_target(name, args):
    fields = APPROVAL_FIELDS.get(name)
    if fields is None:
        reject(403)
    target = {key: args.get(key) for key in fields}
    if name == "cancel_job":
        job_preview.validate(target, args)
    if name == "revoke_inference_key" and (
            not isinstance(target["kid"], str) or not re.fullmatch(r"[0-9a-f]{32}", target["kid"])):
        reject(422, KEY_UNAVAILABLE)
    if any(
        type(v) is not int and (not isinstance(v, str) or not 0 < len(v) <= 128)
        for v in target.values()
    ):
        reject(422)
    body = args.get("body", {})
    if not isinstance(body, dict) or set(body) & target.keys():
        reject(422)
    if name in decision_preview.DECISIONS:
        body = decision_preview.request_decision(name, args, target, body)
    if name in settings_preview.SETTINGS:
        body = settings_preview.request_settings(name, body)
    if name in {"delete_photo", "delete_photos"}:
        body = deletion_body(name, target, body)
    if name in photo_edits.CLASS_CHANGES:
        body = photo_edits.class_change_body(name, body)
    if name == "patch_project":
        from backend.api.v2.routes import ProjectPatchBody
        from pydantic import ValidationError

        if "variant" in body:
            reject(422)   # not in the catalogue
        try:
            body = ProjectPatchBody.model_validate(body, strict=True).model_dump(exclude_unset=True)
        except ValidationError:
            reject(422)
        if "name" in body:
            if not (body["name"] or "").strip():
                reject(422)
            body["name"] = body["name"].strip()
        if not body:
            reject(422)
    if name in {"set_access", "assign_role", "configure", "send_candidate"}:
        from backend.api.v2.access import AccessChange, Assignment
        from backend.api.v2.decision_records import Destination
        from backend.api.v2.field_learning import Send
        from pydantic import ValidationError

        schema = {"set_access": AccessChange, "assign_role": Assignment,
                  "configure": Destination, "send_candidate": Send}[name]
        try:
            body = schema.model_validate(body).model_dump(mode="json")
        except ValidationError:
            if name == "configure":
                reject(422, WEBHOOK_INVALID)
            reject(422)
    if name in {"send_candidate", "freeze_holdout"}:
        # The team server takes neither without the revision of each decision, so no card asks for one that would be refused.
        given = body if name == "send_candidate" else body.get("decisionRevisions")
        asked = ["decisionRevision"] if name == "send_candidate" else body.get("decisionIds")
        if not isinstance(asked, list) or not all(isinstance(one, str) for one in asked):
            reject(422)
        if not isinstance(given, dict) or any(given.get(one) is None for one in asked):
            reject(409, DECISION_UNREAD)
    if name == "configure" and body["url"] is not None:
        from urllib.parse import urlsplit
        parts = urlsplit(body["url"])
        if parts.scheme != "https" or not parts.hostname or parts.username is not None or parts.password is not None:
            reject(422, WEBHOOK_INVALID)
    if name in {"import_staged_labels", "import_labels_folder"}:
        body = validated_options(name, body)
    if name == "set_gpu_settings":
        from backend.api.v2.routes import GPUSettings
        from pydantic import ValidationError

        try:
            body = GPUSettings.model_validate(body, strict=True).model_dump()
        except ValidationError:
            reject(422)
        indices = body["allowedGpuIndices"] or []
        if len(set(indices)) != len(indices) or any(i < 0 for i in indices):
            reject(422)
    if name in operation_preview.OPERATIONS:
        body = operation_preview.request_operation(name, target, body)
    if name == "anomaly_auto_ok":
        from backend.api.v2.routes import AutoOkBody
        from pydantic import ValidationError

        try:
            body = AutoOkBody.model_validate(body, strict=True).model_dump(exclude_none=True)
        except ValidationError:
            reject(422)
    if name == "put_region_draft":
        # The complete new draft is in writeValues. The previous one stays private.
        body = {}
    elif name in write_preview.WRITES:
        body = write_preview.request_body(name, body)
    if len(json.dumps(body).encode()) > 65536:
        reject(422)
    return {**target, **body}


def evaluation_summary(raw):
    """Only aggregate counts from the recorded evaluation, independent of the current pass policy."""
    out = {}
    if isinstance(raw.get("mistakes"), list):
        out["mistakeCount"] = len(raw["mistakes"])
    if raw.get("task") in ("text_reading", "image_enhancement") or raw.get("restorationMetrics"):
        return out
    facts = raw.get("evaluationFacts")
    latest = raw.get("currentEvaluation") or {}
    if isinstance(latest, dict) and isinstance(latest.get("metrics"), dict):
        out.pop("mistakeCount", None)
        facts = dict(latest["metrics"], split="test")
    out["evaluationFacts"] = None
    notice = raw.get("evaluationOrientation") or {}
    if learned := notice.get("training"):
        # The figures below may stand. The model learned from turned photos all the same: only a new training helps.
        out["newTrainingRequired"] = {key: learned[key] for key in ("status", "photos", "unread", "checking") if key in learned}
    again = raw.get("evaluationRequired") or (notice if notice.get("status", "unaffected") != "unaffected" else None)
    if again:
        # The stored evaluation did not measure what inspection judges: say so, and give none of its counts.
        out.pop("mistakeCount", None)
        out["reevaluationRequired"] = {key: again[key] for key in (
            "status", "photos", "unread", "canReevaluate", "checking", "reevaluatedAt") if again.get(key) is not None}
        return out
    if not isinstance(facts, dict):
        return out
    defects, missed, total = (facts.get(key) for key in ("defects", "missed", "total"))
    if type(defects) is not int or type(missed) is not int or defects <= 0 or not 0 <= missed <= defects:
        return out
    if total is not None and (type(total) is not int or total < defects):
        return out
    saved = dict(defects=defects, missed=missed)
    if total is not None:
        saved["total"] = total
    if facts.get("split") in ("val", "test"):
        saved["split"] = facts["split"]
    errors = facts.get("misclassifiedDefects")
    if errors is not None:
        if type(errors) is not int or not missed <= errors <= defects:
            return out
        saved["misclassifiedDefects"] = errors
    locations = facts.get("missedLocations")
    if type(locations) is int and 0 <= locations <= defects:
        saved["missedLocations"] = locations
    overcalls = facts.get("overcalls")
    if type(overcalls) is int and overcalls >= 0 and (total is None or overcalls <= total - defects):
        saved["overcalls"] = overcalls
    out["evaluationFacts"] = saved
    return out


def resolve_aliases(r, value):
    aliases = {v: k for k, v in r["labels"].items()}
    regions = {v: k for k, v in r.get("region_aliases", {}).items()}

    def decode(item):
        if isinstance(item, dict):
            return {key: regions.get(val, val) if key == "evidenceHash" and isinstance(val, str)
                    else decode(val) for key, val in item.items()}
        if isinstance(item, list):
            return [decode(val) for val in item]
        return aliases.get(item, item) if isinstance(item, str) else item

    return decode(value)


def _model_names(value, found=None, depth=0):
    """Ids of models, runs and snapshots in a tool result mapped to the name the server already gave next to them."""
    found = {} if found is None else found
    if depth > 4 or len(found) >= 100:
        return found
    if isinstance(value, dict):
        for id_key, name_key in (("id", "displayName"), ("id", "name"), ("modelId", "modelDisplayName"),
                                 ("previousModelId", "previousModelDisplayName"),
                                 ("currentModelId", "currentModelDisplayName")):
            model, name = value.get(id_key), value.get(name_key)
            # A plain ``name`` belongs to a snapshot here. Photos are named by the caller, keys and people never.
            wanted = ("s_",) if name_key == "name" else ("job_",) if id_key != "id" else ("job_", "s_")
            run = (id_key, name_key) == ("id", "displayName") and isinstance(model, str) and re.fullmatch(r"[0-9a-f]{32}", model)
            if isinstance(model, str) and (run or model.startswith(wanted)) and isinstance(name, str) and name:
                found[model] = name
        for item in value.values():
            _model_names(item, found, depth + 1)
    elif isinstance(value, list):
        for item in value[:200]:
            _model_names(item, found, depth + 1)
    return found

class Runtime:
    def __init__(self, core, folder):
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.folder = folder
        self.core = core
        spec = core.openapi()
        self.entries = catalogue(spec)
        for name, entry in self.entries.items():
            operation = spec["paths"][entry["path"]][entry["method"].lower()]
            entry["title"] = TITLES.get(name) or operation.get("summary") or entry["id"]
            content = operation.get("responses", {}).get("200", {}).get("content", {})
            entry["imageResponse"] = any(kind.startswith("image/") for kind in content)
        self.tasks = {}
        self.unwritten_endings = {}
        self.provider = None
        with self.db() as db:
            db.executescript("""
              CREATE TABLE IF NOT EXISTS runs(id PRIMARY KEY, actor, project, state, message);
              CREATE TABLE IF NOT EXISTS events(run_id, seq INTEGER, event TEXT, PRIMARY KEY(run_id,seq));
              CREATE TABLE IF NOT EXISTS uploads(id PRIMARY KEY, actor, project, purpose, mime, expires, content BLOB, run_id TEXT, session_hash TEXT);
              CREATE TABLE IF NOT EXISTS settings(id PRIMARY KEY, config, secret);
              -- The on-premises key is kept like the external key: server-only, never returned.
              CREATE TABLE IF NOT EXISTS local_secret(id PRIMARY KEY, secret);
            """)
            db.execute("BEGIN IMMEDIATE")
            if "file_count" not in {column[1] for column in db.execute("PRAGMA table_info(uploads)")}:
                db.execute("ALTER TABLE uploads ADD COLUMN file_count INTEGER")
            for (rid,) in db.execute(
                "SELECT id FROM runs WHERE state IN ('running','approval','question','files')"
            ).fetchall():
                event = json.dumps(
                    {
                        "type": "final",
                        "text": "서버가 재시작되었습니다. 접수된 작업의 결과를 확인하십시오.",
                    }
                )
                db.execute(
                    "INSERT INTO events SELECT ?,COALESCE(MAX(seq),0)+1,? FROM events WHERE run_id=?",
                    (rid, event, rid),
                )
                db.execute("UPDATE runs SET state='interrupted' WHERE id=?", (rid,))
            db.commit()

    async def close(self):
        tasks = [r["task"] for r in self.tasks.values()]
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        if hasattr(self, "connections"):
            await self.connections.stop(None)

    def db(self):
        return closing(sqlite3.connect(self.folder / "assistant.sqlite"))

    def config(self):
        with self.db() as db:
            row = db.execute("SELECT config,secret FROM settings WHERE id=1").fetchone()
        return (dict(DEFAULT, **json.loads(row[0])), row[1]) if row else (DEFAULT.copy(), None)

    def local_secret(self):
        with self.db() as db:
            row = db.execute("SELECT secret FROM local_secret WHERE id=1").fetchone()
        return row[0] if row else None

    def recover_endings(self):
        """Retry only the terminal failure record. No provider request, decision or product action is replayed."""
        if not self.unwritten_endings:
            return
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            for rid, (seq, event) in self.unwritten_endings.items():
                if db.execute("""UPDATE runs SET state='failed' WHERE id=?
                                 AND state IN ('running','approval','question','files')""", (rid,)).rowcount:
                    db.execute("INSERT INTO events VALUES(?,?,?)", (rid, seq, json.dumps(event)))
            db.commit()
        self.unwritten_endings.clear()

    def event(self, r, kind, text, *, before_commit=None, **info):
        if kind == "final" and r["state"] == "done":
            text, info["replyKind"] = reply_for_display(text, attempted=r.get("operation_requested", False))
        event = dict(type=kind, text=text, timestamp=time.time(), **info)
        event.update(usage_snapshot(r))
        seq = r.get("seq", 0) + 1
        try:
            with self.db() as db:
                if before_commit is not None:
                    db.execute("BEGIN IMMEDIATE")
                    before_commit(db)
                db.execute(
                    "INSERT INTO runs VALUES(?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET project=excluded.project,state=excluded.state",
                    (r["id"], r["actor"], r["project"], r["state"], r["message"]),
                )
                if kind == "progress":
                    db.execute("""DELETE FROM events WHERE run_id=? AND json_extract(event,'$.type')='progress'
                               AND json_extract(event,'$.progressId')=?""",(r["id"],info["progressId"]))
                db.execute("INSERT INTO events VALUES(?,?,?)", (r["id"], seq, json.dumps(event)))
                db.commit()
        except (sqlite3.OperationalError, OSError) as exc:
            if kind not in ("final", "error") or r["id"] not in self.tasks or not storage_full(exc, self.folder):
                raise
            # The listener is still alive. Without the ending, a subsequent read would report
            # "running" or ask for a second approval after the corresponding task has exited.
            # Keep only a fixed notice. On restart the usual interrupted-run recovery applies.
            r["state"] = "failed"
            event = dict(type="error", timestamp=time.time(), text=STORAGE_WARNING,
                         status=507, reason="disk_nearly_full", **usage_snapshot(r))
            self.unwritten_endings[r["id"]] = (seq, event)
        r["last"] = event
        r["seq"] = seq

    def compact(self, r, obj):
        # Return only known fields. Source names/paths and free-form engine errors never leave the server.
        if not isinstance(obj, dict):
            return {}
        out = {}
        for k, v in obj.items():
            if k in ("val", "test") and type(v) is int:
                out[k] = v
            elif k in ("input","output","classes") and isinstance(v,list):
                out[k]=[self.alias(r,label) for label in v if isinstance(label,str)]
            elif k == "passCopyWarning" and isinstance(v, str):
                # Only the server's fixed sentences. A file name, a path or a free-form note stays here.
                if v in (live_copies.WITHDRAW_WARNING, live_copies.MISSING_WARNING, live_copies.REMOVE_WARNING):
                    out[k] = v
            elif k == "passCopyIssues" and isinstance(v, dict):
                out[k] = {name: v[name] for name in ("inPassFolder", "warnsPhoto") if type(v.get(name)) is int}
            elif k in ("inPassFolder", "warnsPhoto") and type(v) in (int, bool):
                out[k] = v
            elif k == "secondChecks" and isinstance(v, dict):
                # Without it a finished first round reads like a finished inspection.
                out[k] = {name: v[name] for name in ("pending", "agreed", "disagreed", "unmatched")
                          if type(v.get(name)) is int}
            elif k == "uncounted" and isinstance(v, list) and v:
                # Projects whose numbers are not known now. Without them an incomplete answer reads like an empty one.
                out[k] = [{"projectId": item["projectId"], "numbers": NOT_KNOWN} for item in v[:collection_pages.SIZE]
                          if isinstance(item, dict) and isinstance(item.get("projectId"), str)]
            elif k == "unavailable" and isinstance(v, dict) and v:
                out[k] = [{"projectId": project, "numbers": NOT_KNOWN} for project in list(v)[:collection_pages.SIZE] if isinstance(project, str)]
            elif k == "stoppedProjects" and isinstance(v, list) and v:
                # An inspection that cannot be read leaves the project its numbers, without the photos of that inspection.
                out[k] = [{**({"projectId": item["projectId"]} if isinstance(item.get("projectId"), str) else {}),
                           "numbers": "not_complete" if item.get("reason") == "inspections_unreadable" else NOT_KNOWN}
                          for item in v[:collection_pages.SIZE] if isinstance(item, dict)]
            elif k == "leftOut" and isinstance(v, dict) and v:
                # Photos that wait and are in no list and no number of the answer.
                out[k] = [{"projectId": project, **{name: number[name] for name in ("inspections", "photos") if type(number.get(name)) is int}}
                          for project, number in list(v.items())[:collection_pages.SIZE] if isinstance(number, dict)]
            elif k in ("nextCursor","id") and type(v) is int:
                out[k]=v
            elif k=="counts" and obj.get("mode") in ("sorting","inspection") and isinstance(v,dict):
                out[k]={(self.alias(r,key) if obj["mode"]=="sorting" else key):count for key,count in v.items()}
            elif k == "region" and isinstance(v, dict) and type(v.get("masked")) is bool:
                # Whether something is hidden decides if anything can pass. Drawings and their free text stay here.
                out[k] = {name: v[name] for name in ("revision", "masked", "whole") if type(v.get(name)) in (int, bool)}
            elif k == "regionDecisions" and isinstance(v, list):
                # Providers can refer to a region only by a run-local alias, without an image fingerprint.
                aliases = r.setdefault("region_aliases", {})
                out[k] = [
                    {"index": i, "decision": item.get("decision"),
                     "evidenceHash": aliases.setdefault(item["evidenceHash"], uuid4().hex + uuid4().hex)}
                    for i, item in enumerate(v[:100]) if isinstance(item, dict)
                    and isinstance(item.get("evidenceHash"), str)
                    and re.fullmatch("[a-f0-9]{64}", item["evidenceHash"])
                    and item.get("decision") in (None, "confirm", "dismiss")
                ]
            elif k == "overrideHistory" and obj.get("source") == "api" and isinstance(v, list):
                out["revision"] = len(v)
            elif k == "nextCursor" and isinstance(v,str) and re.fullmatch(r"[0-9a-zA-Z~_.+-]{1,128}",v):
                out[k] = v
            elif k == "comparability" and isinstance(v, str) and v in {"same_manifest", "same_photos", "not_comparable"}:
                out[k] = v
            elif k == "previewToken" and isinstance(v, str) and re.fullmatch(r"[a-f0-9]{64}", v):
                out[k] = v
            elif k == "secondCheck" and isinstance(v, str) and v in ("pending", "agreed", "disagreed", "unmatched"):
                out[k] = v
            elif k in ("verdict", "recordedVerdict") and isinstance(v, str) and v in INSPECTION_VERDICTS:
                out[k] = INSPECTION_VERDICTS[v]
            elif k in (
                "id",
                "decisionId",
                "projectId",
                "referencePhotoId",
                "runId",
                "sampleId",
                "proposalId",
                "model",
                "default",
                "nextAction",
                "photoId",
                "sourcePhotoId",
                "modelId",
                "method",
                "family",
                "latestModelId",
                "latestSearchId",
                "latestPrelabelJobId",
                "photoVersion",
                "certainty",
                "code",
                "searchId",
                "status",
                "policyRevision",
                "jobId",
                "selectedModelId",
                "activeModelId",
                "candidateId",
                "userId",
                "role",
                "action",
                "source",
                "metric",
                "day",
                "comparisonModelId",
                "mode",
                "state",
                "kind",
                "task",
                "verdict",
                "split",
                "stage",
                "detector",
                "recognizer",
                "recordedVerdict",
                "notShown",
            ):
                if isinstance(v, str) and re.fullmatch(r"[A-Za-z0-9_-]{1,100}", v):
                    out[k] = v
            elif k in (
                "prediction",
                "normalLabel",
                "label",
                "truth",
                "cls",
            ) and isinstance(v, str):
                out[k] = self.alias(r, v)
            elif k == "labels":
                if isinstance(v, list):
                    out[k] = [self.alias(r, label) for label in v]
                elif isinstance(v, dict):
                    out[k] = {
                        self.alias(r, label): count
                        for label, count in v.items()
                        if isinstance(count, int)
                    }
            elif k in (
                "counts",
                "latestJob",
                "photo",
                "progress",
                "summary",
                "defaults",
                "options",
                "draft",
                "preview",
                "job",
                "batch",
                "calibration",
                "counters",
                "metrics",
                "policy",
                "memory",
                "settings",
                "thresholds",
                "roleCounts",
                "scores",
                "val",
                "test",
                "validation",
                "validationPolicy",
                "selectedCounts",
                "restorationMetrics",
                "enhancement",
                "recipe",
                "before",
                "after",
            ):
                if isinstance(v, dict):
                    out[k] = self.compact(r, v)
                elif k == "draft" and isinstance(v, list):
                    out["hasDraftTranscript"] = bool(v)
            elif k == "accepted" and isinstance(v, list):
                out["hasAcceptedTranscript"] = bool(v)
            elif k in ("reason", "reasonCode", "processingError") and isinstance(v, str):
                if v in REASON_CODES:
                    out[k] = v
            elif k == "reasons" and isinstance(v, list):
                out[k] = [value for value in v[:32] if isinstance(value, str) and value in REASON_CODES]
            elif k in ("box", "splitRatios", "allowedGpuIndices") and isinstance(v, list):
                out[k] = [item for item in v[:32] if type(item) in (int, float)]
            elif k == "allowedGpuIndices" and v is None:
                out[k] = None
            elif k in ("perClass", "boxesPerClass", "photosPerClass", "labelsPerClass") and isinstance(v, dict):
                out[k] = {
                    self.alias(r, label): self.compact(r, count)
                    if isinstance(count, dict)
                    else count
                    for label, count in v.items()
                    if isinstance(count, (dict, int))
                }
            elif k in (
                "boxes",
                "warnings",
                "mistakes",
                "missed",
                "false",
                "proposals",
                "regions",
                "readings",
                "budgets",
                "history",
                "reasonDetails",
                "days",
                "alerts",
            ) and isinstance(v, list):
                out[k] = [self.compact(r, item) for item in v[:100]]
            elif k in ("items", "models", "candidates", "devices", "attempts") and isinstance(v, list):
                out[k] = [self.compact(r, item) for item in v[:collection_pages.SIZE]]
            elif k == "photoIds" and isinstance(v, list):
                out[k] = [pid for pid in v[:100] if isinstance(pid, str) and re.fullmatch(r"p_[a-f0-9]{32}", pid)]
            elif isinstance(v, (int, float)) and k in (
                "total",
                "correct",
                "accuracy",
                "legacyModel", "coverage", "partial", "originalTotal", "excluded", "rankingAllowed",
                "differentLabelPhotos", "differentLabels", "canReevaluate", "wholeStringAccuracy", "characterAccuracy",
                "evaluated",
                "confidence",
                "stale",
                "found",
                "missed",
                "false",
                "ready",
                "done",
                "count",
                "x",
                "y",
                "w",
                "h",
                "iouThreshold",
                "confidenceThreshold",
                "reviewCount",
                "unconfirmedPassCount",
                "trial",
                "decisionRevision",
                "reviewThreshold",
                "defectThreshold",
                "automaticPassSuspended",
                "availableBytes",
                "limitBytes",
                "estimatedBytes",
                "estimatedSeconds",
                "processingMs",
                "validationOnly",
                "changed",
                "newMisses",
                "recoveredMisses",
                "defects",
                "meanMs",
                "psnrDb",
                "ssim",
                "laplacianVariance",
                "recommended",
                "derived",
                "review",
                "modelReview",
                "recordedReview",
                "heldPasses",
                "falseRejects",
                "wrong",
                "runs",
                "maxRuns",
                "msPerPhoto",
                "sizeBytes",
                "step",
                "steps",
                "processed",
                "score",
                "photoCount",
                "modelCount",
                "calibrationGood",
                "train",
                "val",
                "test",
                "unlabeled",
                "epoch",
                "epochs",
                "totalPhotos",
                "completedPhotos",
                "validationPhotos",
                "defectivePhotos",
                "pointingRecall",
                "iou50Recall",
                "budget",
                "threshold",
                "certainThreshold",
                "falsePerPhoto",
                "medianProposals",
                "p90Proposals",
                "truncatedPhotos",
                "shown",
                "accepted",
                "edited",
                "rejected",
                "added",
                "activeMs",
                "usedForSelection",
                "revision",
                "reviewed",
                "width",
                "height",
                "needsReview",
                "awaitingReviewCount",
                "needsReviewCount",
                "reviewedCount",
                "secondCheckPercent",
                "sampleProject",
                "confirmed",
                "suggestRetraining",
                "reviewRate",
                "passToFailRate",
                "inputRelativeChange",
                "volume",
                "overrideRate",
                "passToFail",
                "failToPass",
                "value",
                "threshold",
                "uncertainty",
                "disagreement",
                "novelty",
                "diversity",
                "totalCandidates",
                "referencePhotos",
                "min",
                "median",
                "max",
                "flagged",
                "uploadedCount",
                "started",
                "pretrained",
                "trainable",
                "engineAvailable",
                "pretrainedAvailable",
                "warmStart",
                "inputSize",
                "batchSize",
                "patchSize",
                "stride",
                "patience",
                "seed",
                "learningRate",
                "policyVersion",
                "enabled",
                "photos",
                "pendingCount",
                "totalMiB",
                "freeMiB",
                "index",
                "logicalIndex",
                "maxConcurrentJobs",
                "gpuCount",
                "defaultConcurrency",
                "externalProcess",
                "deliveryId",
                "attempt",
                "status",
            ):
                out[k] = v
        if (never := no_pass_reason(obj)) is not None:
            # The general code would promise a pass once evidence is there. This model never gives one.
            for k in ("reason", "reasonCode"):
                if out.get(k) in ("pass_candidate_held", "low_confidence"):
                    out[k] = never
            if "reasons" in out:
                out["reasons"] = [never if code == "pass_candidate_held" else code for code in out["reasons"]]
            for detail in out.get("reasonDetails", []):
                if detail.get("code") == "pass_candidate_held":
                    detail["code"] = never
            out["passHoldReason"], out["reasonMessage"] = never, NEVER_OPENS[never]
        return out

    def alias(self, r, label):
        if label not in r["labels"]:
            r["labels"][label] = "label_" + uuid4().hex[:12]
        return r["labels"][label]

    async def invoke(self, r, name, args):
        op = self.entries[name]
        original_args = dict(args)
        title = label_folder_title(args.get("body")) if name == "import_labels_folder" else op["title"]
        summary = {
            "operationId": op["id"],
            "operationTitle": title,
            "fields": sorted(set(args) & op["schema"]["properties"].keys()),
            "argumentsDigest": hashlib.sha256(
                json.dumps(args, sort_keys=True).encode()
            ).hexdigest(),
            "usage": r["usage"],
            "actor": r["actor"],
        }
        if name not in {"get_job", "inspection_status"}:
            self.event(r, "call", title + " 작업을 요청했습니다.", **summary)
        if not self.visible(r, name):
            reject(403, self.permission_detail(r, name))
        if (
            set(args) - op["schema"]["properties"].keys()
            or set(op["schema"]["required"]) - args.keys()
        ):
            reject(422)
        if "project_id" in args and args["project_id"] != r["project"]:
            reject(403)
        if name == "create_project" and r["project"]:
            reject(403)
        photo_id = args.get("photo_id")
        # A reviewed call has already resolved every alias exactly once. Reinterpreting a
        # real name which happens to match another alias would change the approved value.
        path = op["path"]
        if not op["approval"]:
            args = resolve_aliases(r, args)
        run_id = args.get("jid")
        if name == "cancel_job":
            approved_job = r.pop("approved_job", None)
            if (not approved_job or args.get("project_id") != r["project"]
                    or args.get("job_id") != approved_job["id"]):
                reject(412, job_preview.CHANGED)
        asked = {**args} if name in NAMED else None
        path_args = {}
        for key in re.findall(r"\{(\w+)\}", path):
            value = args.pop(key)
            path_args[key] = value
            if key in {"pid", "index"} and type(value) is int:
                value=str(value)
            if (
                not isinstance(value, str)
                or value in ("", ".", "..")
                or re.search(r"[/\\%?#\x00-\x1f]", value)
            ):
                reject(422)
            path = path.replace("{" + key + "}", quote(value, safe=""))
        body = args.pop("body", None)
        if name in {"patch_photo", "bulk_move"}:
            body = checked_labels(r["history"], name, photo_id, body)
        kw = {"json": body} if body is not None else {}
        if name == "import_labels":
            options = args.get("options")
            if not isinstance(options, dict) or {"previewToken", "folder"} & options.keys():
                reject(422)
            options = validated_options(name, options)
            args["options"] = json.dumps(options)
        if "handle" in op["schema"]["properties"]:
            handle = args.pop("handle")
            path_args["handle"] = handle
            row = await asyncio.to_thread(self.upload_row, r, name, handle)
            kw.update(content=row[1], headers={"Content-Type": row[0]})
            if name == "import_photos":
                kw["headers"]["Idempotency-Key"] = r["id"] + "-" + handle
        if name == "get_project":
            kw["headers"] = {"x-mv-approval-preview": "1"}
        if name == "set_gpu_settings":
            kw["headers"] = {"X-Modu-Gpu-Previous": r.pop("approved_gpu_settings")}
        if name == "revoke_inference_key":
            kw["headers"] = {line_keys.KEY_REVISION: r.pop("reviewed_key")}
        if name == "configure":
            kw["headers"] = r.pop("reviewed_webhook")
        if name == "reindex_photos":
            kw["headers"] = {"X-Modu-Photo-Revision": r.pop("reviewed_reindex")}
        waiting = next_percent = None
        if name in settings_preview.SETTINGS:
            waiting = {key: r["reviewed_settings"].get(key) for key in ("waitingChecks", "checkChange")} if (
                name == "review_settings") else None
            next_percent = r["reviewed_settings"]["nextSettings"].get("secondCheckPercent")
            kw = settings_preview.write_options(name, r.pop("reviewed_settings"))
        revision = None
        if op["approval"]:
            revision = r.pop("approved_revision")
            if name == "patch_project":
                from backend.api.v2.routes import project_change_revision
                if not revision or not r.get("project_name"):
                    reject(412, PROJECT_UNCONFIRMED)
                kw["headers"] = {"x-mv-project-review": project_change_revision(revision, r["project_name"])}
                if "fieldSettings" in body:
                    kw["headers"]["If-Match"] = r.pop("approved_policy")
            elif revision:
                if name == "create_reader":
                    kw["headers"] = {"x-mv-designate-reader": "1" if r.pop("designate_reader") else "0"}
                kw.setdefault("headers", {})["If-Match"] = revision
                if name in {"start_watch", "inspect_folder", "inspect_uploaded"}:
                    # Use the same revision scope as the get_project approval preview.
                    kw["headers"]["x-mv-approval-preview"] = "1"
                if name in {"set_access", "assign_role"}:
                    kw["headers"]["x-mv-access-review"] = r.pop("reviewed_members")
        download = name in DOWNLOADS or (
            name in {"decisions", "line_response"} and args.get("format") in {"csv", "jsonl"}
        )
        if download:
            from urllib.parse import urlencode

            # Only whether the file can be had is checked here. The person's own click fetches it.
            while True:
                with approval_revision.scope("overview", {}, preview=True):
                    async with r["client"].stream(op["method"], path, params=args, **kw) as response:
                        if not response.is_success:
                            await response.aread()
                            if response.status_code == 403:   # why, as the page and every other call here says it
                                reject(403, server_message(response) or self.permission_detail(r, name))
                            records_preparing.refused_response(response)
                            reject(response.status_code)
                        if response.status_code != 202:
                            break
                await asyncio.sleep(3)   # a job makes the evaluation that the file needs: it is no file yet
            query = urlencode(args)
            self.event(r, "result", op["title"],
                       result={"downloadUrl": path + ("?" + query if query else "")},
                       displayNames=await self.names_of(r, name, asked), **summary)
            return {"downloadReady": True}
        collection_pages.bound(name, args, op["schema"], r.get("project"))
        from backend.member_allowances import staged_replay
        # Track dispatch, not success. A lost response must not be reported as proof of no change.
        preview = name == "import_labels" or (
            name in {"import_staged_labels", "import_labels_folder"}
            and not (isinstance(body, dict) and body.get("previewToken"))
        )
        operation = r.pop("reviewed_operation", None)
        reviewed_decision = r.pop("reviewed_decision", None)
        replay = staged_replay.set(op["risk"] == "upload")
        requested = r.get("operation_requested", False)
        try:
            # Only an approved call may change anything. Every other call reads as a card does (read_form): it
            # repairs, indexes and freezes nothing and starts no work. A card's own scope stays in force.
            reading = not op["approval"] and not approval_revision.scoped()
            with (approval_revision.scope(name, original_args) if op["approval"] else
                  approval_revision.scope("overview", {}, preview=True) if reading else nullcontext(),
                  photo_approval.guard(name, r.pop("approved_photos", None)) if name in photo_approval.TOOLS else nullcontext(),
                  settings_preview.guard_update(name, r.get("project"), revision, waiting, r.get("check_waiting"), next_percent),
                  settings_preview.guard_default(name, r.pop("reviewed_default", None), r.get("check_threshold")),
                  prelabel.guard_targets(r.pop("reviewed_targets", None) if name == "start_prelabel" else None),
                  project_deletion.dispatch(name, r, revision),
                  model_version.guard(r.pop("reviewed_model", None) if name in model_version.TOOLS else None),
                  operation_preview.guard_folders(name, operation),
                  operation_preview.guard_retirement(name, operation, revision),
                  transcript_preview.guard_save(name, r),
                  pass_releases.refusing() if op["approval"] else nullcontext(),
                  decision_preview.guard_save(name, reviewed_decision, kw, revision, r.get("check_rules"))):
                if op["approval"]:
                    payload = {**path_args, **args}
                    if "json" in kw:
                        payload["body"] = kw["json"]
                    reviewed = r.pop("approved_write", None)
                    if reviewed is None:
                        reject(412, approval_values.CHANGED)
                    reviewed.check(name, payload, r.get("pending_event"))
                    if name in RECEIPT_TOOLS and (card := (r.get("pending_event") or {}).get("requestId")):
                        kw.setdefault("headers", {})["Idempotency-Key"] = card
                    if name == "undo_inspection":
                        # The word of the card, whatever the model wrote or left out: the server records that or nothing.
                        args["records"] = reviewed_decision["review"]["recordedAs"]
                    if name in approval_values.SCREEN_MEASURED:
                        # The screen measures exposure while the card is open. Check every
                        # approved tool value first, then attach only that screen measurement.
                        measured = r.pop("approval_visible_ms", None)
                        if measured is not None:
                            kw["json"] = {**kw["json"], "visibleMs": measured}
                    if name in approval_delivery.ATTACHMENTS:
                        attachment = r.pop("reviewed_upload", None)
                        if not attachment:
                            reject(412, approval_delivery.FILES_CHANGED)
                        await asyncio.to_thread(attachment.check, name, kw)
                if op["method"] not in {"GET", "HEAD"} and op["risk"] != "read" and not preview:
                    r["operation_requested"] = True
                try:
                    response = await r["client"].request(op["method"], path, params=args, **kw)
                except httpx.RequestError:
                    if name == "cancel_job":
                        reject(422, job_preview.UNKNOWN)
                    if "Idempotency-Key" in kw.get("headers", {}):
                        reject(502, RECEIPT_UNKNOWN)
                    raise
            if "Idempotency-Key" in kw.get("headers", {}):
                # Only an explicit refusal settles the card. Never redispatch it on a gateway error.
                if response.status_code in (502, 503, 504) or response.is_success:
                    try:
                        answer = response.json()
                    except ValueError:
                        reject(502, RECEIPT_UNKNOWN)
                    if not response.is_success and not (isinstance(answer, dict) and answer.get("code")):
                        reject(502, RECEIPT_UNKNOWN)
            # A status read can also need storage. Forget stale progress, retry only a GET
            # within the original run deadline and leave the original submission alone.
            if (response.status_code == 507 and op["method"] == "GET"
                    and name in {"get_job", "inspection_status"}):
                job = path.rsplit("/", 1)[-1]
                self.event(r, "progress", "작업 상태를 확인할 수 없습니다.",
                           progressId=job, result={"id": job, "readProblem": "disk_nearly_full"}, **summary)
                while response.status_code == 507:
                    await asyncio.sleep(3)
                    response = await r["client"].request("GET", path, params=args, **kw)
        finally:
            staged_replay.reset(replay)
        if not response.is_success:
            try:
                records_preparing.refused_response(response)
            except records_preparing.RecordsPreparing:
                r["operation_requested"] = requested   # the refused request changed nothing
                raise
            if response.status_code == 409 and (code := response.json().get("code")) in (
                    pass_releases.CODE, pass_releases.UNSURE, pass_releases.MANY):
                # Somebody passed the other photo after the card was shown, or nobody can say now: nothing was stored.
                raise own_page.releases(name, path_args, response.json().get("details"), many=code == pass_releases.MANY)
            if response.status_code == 409 and response.json().get("code") == pass_holds.CODE:
                # The photos changed after the card was shown. Nothing was stored.
                raise own_page.model_hold(photo_edits.changed_photos(name, dict(path_args, body=body)), True)
            if name in photo_approval.TOOLS and response.status_code in (409, 422):
                code = response.json().get("code")
                if code in {"selection_changed", "assignment_changed", "invalid_person"}:
                    item = {"selection_changed": photo_approval.SELECTION, "assignment_changed": photo_approval.RESTORE,
                            "invalid_person": "담당자 권한"}[code]
                    reject(412, photo_approval.changed(item).message)
            if (name in {"inspect_folder", "inspect_uploaded", "start_watch"} and response.status_code == 409
                    and response.json().get("code") == "model_may_not_inspect"):
                raise InspectionRefused(409, server_message(response))
            if name == "patch_project" and response.status_code == 409 and response.json().get("code") == "policy_changed":
                reject(412, approval_revision.message(["자동 합격 기준"]))
            if name == "accept" and response.status_code in (404, 409, 412):
                reject(412, transcript_preview.CHANGED)
            if name in task_preview.DRAFT_WRITES and response.status_code == 409:
                reject(409, task_preview.READING_DRAFT_CHANGED)
            if name == "cancel_job":
                job_preview.check_error(response)
            if name == "cancel_embeddings" and response.status_code in (404, 409):
                reject(422, task_preview.INACTIVE)
            if name == "revoke_inference_key" and response.status_code in (404, 412):
                reject(412, KEY_CHANGED)
            if name == "delete_project" and response.status_code in (409, 412):
                problem = response.json()
                if problem.get("code") in ("corrections_pending", "correction_send_failed"):
                    reject(409, problem["message"])
                if problem.get("code") in ("project_removal_changed", "revision_changed") and problem.get("details"):
                    reject(412, project_removal.CHANGED + " " + project_removal.statement_text(problem["details"]))
                if response.status_code == 412:
                    reject(412, project_removal.CHANGED)
            if (name == "delete_project" and response.status_code == 422
                    and response.json().get("code") == "removal_unavailable"):
                reject(422, project_removal.UNAVAILABLE)
            if name in {"reindex_photos", "verify_photos"} and response.status_code in (409, 412, 422):
                photo_edits.photo_check_failed(response)
            if name in operation_preview.OPERATIONS and response.status_code in (404, 409, 412, 422):
                code = response.json().get("code")
                if (name == "copy_inspection" and response.status_code == 409
                        and code == "copy_originals_missing" and operation["inspection"]["processed"] > 0):
                    # The server rejected the whole staged copy. Keep the same single receipt
                    # as for a partial copy. step() stops before asking the provider to continue.
                    result = dict(runId=run_id, processed=operation["inspection"]["processed"], copiedCount=0)
                    self.event(r, "result", operation_preview.INCOMPLETE, result=result, **summary)
                    return result
                if code == "watch_input_in_use":
                    reject(422, operation_preview.BUSY)
                if code == "needs_review":
                    reject(422, operation_preview.REVIEW)
                if response.status_code in (404, 412) or code in {
                    "folder_changed", "job_finished", "run_active", "inspection_active", "inspection_not_archived",
                }:
                    reject(412, operation_preview.CHANGED)
                if name in operation_preview.FOLDERS and code and (
                        code.startswith("folder_") or code in {"not_a_folder", "overlapping_folders"}):
                    reject(422, operation_preview.FOLDER)
            if name in decision_preview.DECISIONS and response.status_code in (404, 409, 412):
                code = response.json().get("code")
                if code == "claimed":
                    reject(response.status_code, decision_preview.CLAIMED)
                if code == "photo_changed":
                    reject(422, decision_preview.IMAGE)
                reject(412, decision_preview.CHANGED)
            if name == "review_action" and response.status_code in (404, 409, 412):
                # Somebody else was faster than the approved call. Nothing was stored.
                reject(412, review_preview.HOLDER_CHANGED if response.json().get("code") in ("claimed", "review_claim_changed")
                       else review_preview.CHANGED)
            if response.status_code == 409:
                code = response.json().get("code")
                if name == "drift_thresholds" and code in {"revision_required", "revision_conflict"}:
                    reject(412, settings_preview.changed(name))
                if code in REVISION_ERRORS:
                    raise RevisionError(code)
            if name == "import_labels_folder" and response.status_code in (404, 409, 412, 422, 503):
                code = response.json().get("code", "")
                if code == "folder_ambiguous":
                    reject(409, operation_preview.AMBIGUOUS_FOLDER)
                if response.status_code == 404 or code.startswith("folder_") or code == "not_a_folder":
                    reject(409, LABEL_FOLDER_UNAVAILABLE)
            if name in {"import_staged_labels", "import_labels_folder"} and response.status_code == 409:
                if response.json().get("code") in {"preview_expired", "preview_changed"}:
                    reject(409, STALE_LABEL_PREVIEW)
            if name == "set_gpu_settings" and response.status_code == 409 and response.json().get("code") == "gpu_settings_changed":
                reject(409, GPU_CHANGED)
            if name in settings_preview.SETTINGS and (response.status_code == 412 or
                    response.status_code == 409 and response.json().get("code") in {"field_settings_changed", "retention_changed"}):
                reject(412, server_message(response) if response.status_code == 412 else settings_preview.changed(name))
            if name == "configure" and response.status_code == 412:
                reject(412, WEBHOOK_CHANGED)
            if name == "configure" and response.status_code == 422:
                reject(422, WEBHOOK_INVALID)
            if response.status_code == 409 and response.json().get("code") == "good_label_unread":
                raise GoodLabelUnread(409, server_message(response))
            if response.status_code == 403:
                reject(403, response.json().get("message", self.permission_detail(r, name)))
            if response.status_code == 409 and response.json().get("code") == "project_open_required":
                reject(409, read_form.OPEN_FIRST)
            if response.status_code == 412:
                # The route names the value that changed. Pass it on rather than a bare refusal.
                reject(412, server_message(response) or approval_revision.message([]))
            reject(response.status_code)
        if name == "get_project":
            r["revision"] = response.headers["etag"]
            r["policy_revision"] = response.headers.get("x-mv-policy-review")
        if op["imageResponse"]:
            handle = uuid4().hex
            image = httpx.Request(
                "POST",
                "https://local.invalid",
                files={
                    "file": (
                        "photo.jpg",
                        response.content,
                        response.headers["content-type"],
                    )
                },
            )
            with self.db() as db:
                db.execute(
                    "INSERT INTO uploads(id,actor,project,purpose,mime,expires,content,run_id,session_hash) VALUES(?,?,?,?,?,?,?,?,?)",
                    (
                        handle,
                        r["actor"],
                        r["project"],
                        "predict",
                        image.headers["Content-Type"],
                        time.time() + 3600,
                        image.read(),
                        r["id"],
                        r["session_hash"],
                    ),
                )
                db.commit()
            r["handles"][handle] = "predict"
            result = {"handle": handle}
            if photo_id:
                result["photoId"] = photo_id
        else:
            if name == "cancel_job":
                raw = job_preview.read_receipt(response, r["project"], approved_job)
            else:
                raw = {} if response.status_code == 204 else response.json()
            if name == "get_project":
                r["project_name"] = raw.get("name")
                r["project_created"] = raw.get("createdAt")
                r["access"] = raw["access"]
                # Human-only preview. Keep labels and free text out of provider context.
                r["project_labels"] = raw.get("labels", [])
                r["project_settings"] = {key: raw[key] for key in (
                    "name", "directionEnabled", "variant", "normalLabel",
                    "reviewThreshold", "targetReviewShare", "missRateTarget",
                ) if key in raw}
            if name in {"list_projects", "home_summary"} and r["project"]:
                key = "id" if name == "list_projects" else "projectId"
                # What is not known of this project stays with it. That there are others is not told.
                raw = {"items": [p for p in raw["items"] if p[key] == r["project"]],
                       **{mark: [p for p in raw[mark] if p["projectId"] == r["project"]]
                          for mark in ("uncounted", "stoppedProjects") if raw.get(mark)}}
            if name == "review_queue" and r["project"]:
                raw = dict(raw, **{mark: {project: said for project, said in raw[mark].items() if project == r["project"]}
                                   for mark in ("unavailable", "leftOut") if raw.get(mark)})
            if name == "operation_trends":
                result = trend_summary.summary(raw, lambda label: self.alias(r, label))
            elif name == "operation_day":
                result = {k: raw[k] for k in ("day", "start", "end")}
            elif name == "drift_watch_status":
                # Only typed measurements and event metadata. Keep notes, actors and release IDs private.
                result = {k: raw[k] for k in ("state", "modelId", "photos", "required", "window", "level",
                                               "recovered", "measures", "settings", "issues", "unscored")}
                result["hold"] = ({k: raw["hold"][k] for k in ("level", "measures", "placedAt", "photos")}
                                  if raw.get("hold") else None)
                result["history"] = [{k: e[k] for k in ("event", "at", "level")} for e in raw["history"]]
            elif name == "line_response":
                # The marks travel with the counts. A line is named like a label: its real name stays on the server.
                result = {k: raw[k] for k in ("state", "hours", "start", "end", "assumedSeconds", "withoutDeadline",
                                               "incomplete", "commissioning", "keyLimitPerMinute", "totals")}
                result["lines"] = [
                    {"line": self.alias(r, row["keyName"] or row["keyId"][:8]),
                     **{k: v for k, v in row.items() if k not in {"keyId", "keyName"}}} for row in raw["lines"][:100]]
            elif name == "drift_earlier_passes":
                # Which records, never the names of photos, parts, folders or line keys.
                result = dict(total=raw["total"], photos=[{k: p[k] for k in ("decisionId", "time")} for p in raw["photos"]])
            elif name == "drift_report":
                result = self.compact(r, {k: v for k, v in raw.items() if k != "timeZone"})
            else:
                result = self.compact(r, {"items": raw} if name == "model_evaluations" else raw)
            if name == "inspection_results":
                standing_verdicts(result.get("items", []), raw["items"])
            if name in ("review_inspection", "undo_inspection", "review_region"):
                standing_verdicts([result], [raw])
            if name == "reindex_photos":
                result = {"indexed": raw["indexed"]}
            if name in {"start_embeddings", "embedding_status", "cancel_embeddings"}:
                result = task_preview.embedding_status(raw, run_id)
            if name == "verify_photos":
                result = {"verified": raw["verified"]}
            if name == "copy_inspection":
                result["runId"] = run_id
                result["processed"] = operation["inspection"]["processed"]
                result["copiedCount"] = sum(raw["copied"].values())
                if raw.get("restoredHeld"):   # copied as re-checks: they wait for a person after a restore
                    result["restoredHeld"] = raw["restoredHeld"]
            if name in decision_preview.DECISIONS - {"review_region"}:
                result.update(decision_preview.standing(name, raw))
            if name == "confirm_line":
                result["undone"] = body["verdict"] is None
            elif name in decision_preview.DECISIONS or name == "inspection_results":
                result["runId"] = run_id
            if name in ("confirm_line", "undo_inspection", "review_inspection"):
                # What the server recorded: a pass that still waits for its second person is no pass yet. An
                # agreement or a reject needs no word here.
                waiting = ("pending" if "second_check_pending" in raw["reasons"] else None) if name == "confirm_line" else (
                    raw.get("secondCheck") if raw.get("recordedVerdict") == "OK" else None)
                result.pop("secondCheck", None)
                if waiting in ("pending", "unmatched"):
                    result["secondCheck"] = waiting
            if name in ("confirm_line", "undo_inspection", "review_inspection") and (reviewed_decision or {}).get(
                    "review", {}).get("recordedAs") == "disagreement":
                # What the person approved: someone else's decision was not taken back but disputed.
                result["recordedAs"] = "disagreement"
            if name == "undo_inspection" and (back := (reviewed_decision or {}).get("review", {}).get(decision_preview.TAKES_BACK)):
                # Only what the person had said themselves was taken back: their agreement, or their own opinion.
                result["tookBack"] = back
            if name == "review_region" and reviewed_decision and reviewed_decision["review"]["region"]["endsPass"]:
                result["passEnded"] = True
            if name in {"import_photos", "get_job"} and raw.get("kind") == "import":
                result.update(import_counts(raw))
            if name == "model_results":
                result.update(evaluation_summary(raw))
            if name == "compare_models":
                # A classification error is independent of the criterion. Only send aggregate
                # counts after the same cross-check as a single evaluation, never photo answers.
                for row, score in zip(result.get("models", []), raw.get("models", [])):
                    if score.get("wrong") is None or score.get("missed") is None:
                        continue
                    facts = evaluation_summary({"evaluationFacts": score})["evaluationFacts"]
                    if (row.get("modelId") == score.get("modelId") and not score.get("failed")
                            and facts and facts.get("total") == raw.get("total")
                            and "misclassifiedDefects" in facts):
                        row["misclassifiedDefects"] = facts["misclassifiedDefects"]
                    else:
                        row.pop("missed", None)
                        row.pop("defects", None)
                        row["misclassifiedDefects"] = None
            if name in {"import_labels", "import_staged_labels", "import_labels_folder"}:
                settings = options if name == "import_labels" else validated_options(name, body)
                result.update(label_result(r, settings, raw))
            if name in {"get_gpu_settings", "set_gpu_settings"}:
                # Truncating the device list here would change the approved value on large servers.
                result["allowedGpuIndices"] = raw["allowedGpuIndices"]
            if name in {"review_queue", "disagreements"}:
                result["items"] = [
                    {**self.compact(r, item), "item": item.get("id") or item["item"],
                     "claimed": bool(item.get("claimedBy"))}
                    for item in raw.get("items", [])[:collection_pages.SIZE]
                ]
                if "counts" in raw:
                    result["counts"] = raw["counts"]
            if name == "list_label_requests":
                # The reason, the people and the photo names stay on the server.
                result["items"] = [
                    {**self.compact(r, item), "missed": item["missed"], "mine": item["mine"],
                     "proposal": self.compact(r, item["proposal"])}
                    for item in raw["items"][:collection_pages.SIZE]
                ]
                if "totals" in raw:
                    result["totals"] = raw["totals"]
            collection_pages.check(name, args, raw, result, r.get("project"))
            if name == "review_action":
                result = {"item": raw["item"], "claimed": bool(raw["claimedBy"])}
            if name == "field_summary":
                result["byDecision"] = {
                    INSPECTION_VERDICTS.get(key, key): count
                    for key, count in raw["byDecision"].items()
                    if key in INSPECTION_VERDICTS or key in {"OK", "NG", "REVIEW", "unknown"}
                }
                result["byAgreement"] = {key: raw["byAgreement"].get(key, 0)
                                         for key in ("agree", "disagree", "unknown")}
            if name == "compare_field":
                result["correctByModel"] = {model: raw["correct"][model]
                                            for model in (raw["activeModelId"], raw["candidateId"])}
                result["total"] = len(raw["items"])
            if name == "project_access":
                result.update(
                    users=[{"userId": user["userId"], "role": user["role"]} for user in raw["users"]],
                    losingAccess=raw["losingAccess"],
                )
        if name == "revoke_inference_key":
            if not isinstance(raw, dict) or raw.get("revoked") is not True:
                reject(422, KEY_UNKNOWN)
            result = dict(id=path.rsplit("/", 1)[-1], revoked=True)
        if name == "create_project":
            r["project"] = result["id"]
        if name == "delete_project":
            receipt = project_deletion.receipt(r["project"], raw)
            r["removal_receipt"] = receipt
            result = dict(deleted=receipt["project"], recoverable=False,
                          **{key: value for key, value in receipt.items() if key != "project"})
            r["project_deleted"] = True
            r["access"] = {**r["access"], "actions": []}
        display = {alias: label for label, alias in r["labels"].items()}
        if not op["imageResponse"] and isinstance(raw, dict):
            for photo in [raw.get("photo", {}), *raw.get("items", [])[:100], *raw.get("mistakes", [])[:100]]:
                if isinstance(photo,dict) and photo.get("name"):
                    pid = photo.get("photoId") or photo.get("id", "")
                    if isinstance(pid,str) and pid.startswith("p_"):
                        display[pid] = photo["name"]
            display.update(_model_names(raw))
        display.update(await self.names_of(r, name, asked))
        # Keep the server's zone name and pending file count out of provider history.
        shown = result
        if name in {"operation_trends", "operation_day", "drift_report"}:
            shown = {**result, "timeZone": raw["timeZone"]}
        elif name in {"inspection_status", "watch_control", "cancel_inspection"} and raw.get("watch"):
            queue = raw.get("queueLength")
            shown = {**result, "queueLength": queue if type(queue) is int and queue >= 0 else None}
        if name in {"get_job", "inspection_status"}:
            self.event(r,"progress","작업 진행 상태", progressId=result.get("id"), result=shown, **summary)
        else:
            message = title + " 작업을 마쳤습니다."
            if name == "start_embeddings":
                message = "스마트 라벨 특징 계산 요청을 접수했습니다."
            elif name == "cancel_embeddings":
                message = "스마트 라벨 특징 계산 중지 요청을 접수했습니다."
            elif name == "embedding_status":
                message = "스마트 라벨 특징 계산 상태를 조회했습니다."
            if name == "cancel_job":
                message = {"stopping": "중지 요청을 접수했습니다.", "stopped": "작업을 중지했습니다.",
                           "failed": "작업에 실패했습니다."}[result["state"]]
            if name == "delete_project" and not result["complete"]:
                message = project_deletion.LEFTOVER
            if name == "copy_inspection" and result["copiedCount"] != result["processed"]:
                message = operation_preview.INCOMPLETE
            self.event(r, "result", message, result=shown, displayNames=display, **summary)
        return result

    async def names_of(self, r, name, args):
        """What the pages call the file, run or models of this call. For the person's screen, never for the provider."""
        if args is None or not r.get("card_names"):
            return {}
        try:
            names = await asyncio.to_thread(r["card_names"], name, args, {})
        except (HTTPException, ApiV2Error, OSError):
            return {}   # the result itself stands; the screen says that the name is not known
        return {ident: text for (_, ident), text in names.items()}

    def tools(self, r, *, staged=False):
        area = r.get("tool_area", "projects")
        visible = set(AREAS[area])
        if area == "projects":
            visible.update(("import_photos", "list_photos"))
        if area != "projects":
            visible.update(("get_project", "get_job"))
        tools = [
            dict(
                type="function",
                name=PROVIDER_NAMES.get(n, n),
                description=HELP.get(n, e["title"]),
                parameters=collection_pages.describe(n, provider_schema(e["schema"]), r.get("project")),
                strict=False,
            )
            for n, e in self.entries.items()
            if self.visible(r, n) and (not staged or n in visible) and not self.withheld(r, n)
        ]
        tools.append(
            dict(
                type="function",
                name="ask_user",
                description="Pause and ask the user for a choice or for a required fact.",
                parameters={
                    "type": "object",
                    "properties": {"text": {"type": "string"}},
                    "required": ["text"],
                },
            )
        )
        purposes = [name for name in self.upload_purposes() if self.visible(r, name) and not self.withheld(r, name)]
        if purposes:
            tools.append(dict(type="function", name="request_files",
                              description="Pause for a user-selected file upload and return a server-only handle.",
                              parameters=dict(type="object", properties=dict(purpose=dict(type="string",
                              enum=[PROVIDER_NAMES.get(name, name) for name in purposes])), required=["purpose"])))
        if staged:
            areas = {
                key: [PROVIDER_NAMES.get(name, name) for name in names
                      if self.visible(r, name) and not self.withheld(r, name)]
                for key, names in AREAS.items()
            }
            tools.append(dict(
                type="function", name="select_tool_area",
                description="Load definitions for one area: " + "; ".join(
                    key + " (" + ", ".join(names) + ")" for key, names in areas.items() if names
                ),
                parameters=dict(
                    type="object", properties={"area": {"type": "string", "enum": list(areas)}},
                    required=["area"], additionalProperties=False,
                ),
            ))
        return tools

    def withheld(self, r, name):
        """A read-only run has no tool that writes at all; it is not even offered to the provider."""
        return r.get("intent") == intent.READ_ONLY and name in self.entries and intent.writes(name, self.entries[name])

    def requires_creation(self, r, name):
        # Unscoped files can only be staged for a project the caller can create.
        return not r.get("project") and (
            name in CREATING_ROUTES or "handle" in self.entries[name]["schema"]["properties"]
        )

    def visible(self, r, name):
        entry = self.entries.get(name)
        if entry is None or (entry["role"] == "admin" and not r["admin"]):
            return False
        if name == "activate_model" and "access" in r:
            return r["access"]["canDesignate"]
        if r.get("can_create") is False and self.requires_creation(r, name):
            return False
        action = entry.get("action")
        return not action or action in self.actions(r, entry)

    def actions(self, r, entry):
        from backend.api.v2.access import allowed_actions

        if "{project_id}" in entry["path"] and "access" in r:
            return r["access"]["actions"]
        return allowed_actions("admin" if r["admin"] else "team")

    def permission_detail(self, r, name):
        if r.get("can_create") is False and self.requires_creation(r, name):
            return CREATE_DENIAL
        entry = self.entries[name]
        role = r.get("access", {}).get("role", "admin" if r["admin"] else "team")
        if name == "activate_model":
            return "운영 권한이 있는 프로젝트 소유자 또는 관리자만 지정할 수 있습니다."
        action = "admin" if entry["role"] == "admin" else entry.get("action")
        return f"{ROLE_NAMES[role]} 권한으로는 {entry['title']} 작업을 할 수 없습니다. {ACTION_NAMES.get(action, '추가')} 권한이 필요합니다."

    async def refresh_access(self, r):
        if not r.get("project") and "check_creation" in r:
            r["can_create"] = await asyncio.to_thread(r["check_creation"])
        elif r.get("project") and not r.get("project_deleted"):
            with approval_revision.scope("access", {}, preview=True):
                response = await r["client"].get(f"/api/v2/projects/{quote(r['project'], safe='')}",
                                                 headers={"x-mv-approval-preview": "1"})
            if not response.is_success:
                reject(response.status_code)
            r["access"] = response.json()["access"]

    def provider_context(self, r):
        if "check_destination" in r:
            r["check_destination"]()
        ctx = {key: r[key] for key in ("message", "project", "handles", "history")}
        if "access" in r:
            ctx["access"] = r["access"]
        return ctx

    async def approval_gpus(self, r, target):
        """Keep physical identifiers out of both the provider context and the approval event."""
        response = await r["client"].get("/api/v2/server/gpus")
        if response.status_code in (401, 403, 507):
            reject(response.status_code)
        if not response.is_success:
            reject(409, GPU_UNAVAILABLE)
        inventory = response.json()
        state = (inventory.get("training") or {}).get("state")
        if state == "cpu":
            reject(409, GPU_CPU_ONLY)
        visible = {d["index"]: d["uuid"] for d in inventory["devices"] if d["logicalIndex"] is not None}
        if state != "ok" or not visible or not set(target["allowedGpuIndices"] or []) <= visible.keys():
            reject(409, GPU_UNAVAILABLE)
        return visible

    async def sensitive_target(self, r, name, target, project, args=None):
        """What the card of this act says. An act that only the person's own page may do ends here (``own_page``)."""
        from .card_models import references

        found = await self._sensitive_target(r, name, target, project, args)
        if name == "create_reader":
            found["_sourceModel"] = project.get("activeModelId")
        if ids := references(args or {}, found):
            found["modelLines"] = await asyncio.to_thread(r["card_model_lines"], r["project"], ids)
        # The first call of an import only shows what it would do.
        if name in pass_holds.TOOLS and not (name.startswith("import_") and not args["body"].get("previewToken")):
            chosen = r["approved_photos"].ids if name in photo_approval.TOOLS else None
            await asyncio.to_thread(r["check_hold"], name, args, chosen)
        return found

    async def _sensitive_target(self, r, name, target, project, args=None):
        base = f"/api/v2/projects/{quote(r['project'], safe='')}"
        if name in task_preview.NEEDED:
            await asyncio.to_thread(task_preview.check, name, project.get("task"), args)
        if name == "review_action":
            if photo_edits.decides_label_request(args.get("body")):
                reject(403, photo_edits.LABEL_REQUEST_DECISION)
            decision_preview.require_own_screen(name, args)
            return await asyncio.to_thread(r["check_review_item"], r["project"], args["body"])
        if name == "flag_expert":
            asked = args["body"]
            raise own_page.expert_request(asked.get("photoId") if isinstance(asked, dict) else None)
        if name == "activate_model" or name == "anomaly_auto_ok" and target["enabled"]:
            # The model's own page decides (R148). A withdrawal of the exception ends passes, and keeps its card.
            shown = await asyncio.to_thread(r["model_name"], r["project"], args["model_id"])
            if shown is None:
                reject(422, approval_values.UNAVAILABLE)
            raise (own_page.designation if name == "activate_model" else own_page.release)(shown)
        if name == "delete_model" and target["model_id"] == project.get("activeModelId"):
            raise own_page.model_in_use()
        if name in model_version.TOOLS:
            found = await asyncio.to_thread(r["check_model"], r["project"], model_version.requested(args))
            if r.setdefault("reviewed_model", found) != found:
                reject(412, model_version.CHANGED)
        if name in {"start_embeddings", "cancel_embeddings"}:
            return await task_preview.embedding_change(r, base, name, target, project)
        if name == "accept":
            return await transcript_preview.preview(r, base, target)
        if name == "review_prelabel":
            return await prelabel_preview.preview(r, base, target, args)
        if name in task_preview.DRAFT_WRITES:
            return await task_preview.draft_change(r, base, name, args)
        if name == "create_reader":
            return task_preview.reader_change(r, project, args["body"])
        if name == "start_prelabel":
            return await self.prelabel_target(r, args["body"])
        if name in write_preview.WRITES or name in {"send_candidate", "freeze_holdout"}:
            return await self.write_target(r, name, args)
        if name in photo_edits.CLASS_CHANGES:
            return await asyncio.to_thread(r["check_class_change"], name, args)
        if name == "cancel_job":
            return await job_preview.preview(r, base, target)
        if name in decision_preview.DECISIONS:
            decided = await asyncio.to_thread(r["check_decision"], name, target)
            if decided["review"].get("blind"):
                # The card cannot say that it would replace someone's hidden verdict.
                reject(409, decision_preview.HIDDEN)
            return decided
        if name == "revoke_inference_key":
            key = await asyncio.to_thread(r["check_operation"], name, target)
            if not key or key["revoked"]:
                if "reviewed_key" in r:
                    reject(412, KEY_CHANGED)
                reject(422, KEY_UNAVAILABLE)
            revision = key["revision"]
            if r.setdefault("reviewed_key", revision) != revision:
                reject(412, KEY_CHANGED)
            return {"lineKey": {field: key[field] for field in ("name", "monitor", "revoked")}}
        if name in operation_preview.OPERATIONS and name != "inspect_folder":
            return await asyncio.to_thread(r["check_operation"], name, target)
        if name in settings_preview.SETTINGS:
            return await settings_preview.preview_settings(r, base, name, target, project)
        if name == "reindex_photos":
            return await photo_edits.reindex_preview(r, base, project)
        if name == "delete_project":
            review = await asyncio.to_thread(r["check_deletion"], name, target)
            shown = r.get("reviewed_removal", review)
            if not project_removal.accepts_statements(shown.counts(), review.counts()):
                before = {key for key, _ in shown.corrections.revisions}
                change = project_removal.additions(before, review.corrections)
                reject(412, project_removal.CHANGED + change + " " + project_removal.statement_text(review.counts()))
            if (not shown.accepts(review) or review.name != target.get("projectName")
                    or review.project_id != r["project"]):
                reject(412, project_removal.CHANGED)
            # Bind dispatch to any recovered rows we just checked. The card keeps
            # its original counts, including work that was unknown when shown.
            r["reviewed_removal"] = review
            return {"removal": shown.counts(), "projectCreatedAt": r.get("project_created")}
        if name in {"delete_photo", "delete_photos"}:
            return await asyncio.to_thread(r["check_deletion"], name, target)
        if name == "patch_project":
            if PATCH_MANAGED_FIELDS.intersection(target) and "manage" not in r["access"]["actions"]:
                reject(403, ACTION_DENIAL["manage"])
            if "fieldSettings" in target:
                settings = target["fieldSettings"]
                if (not settings or not settings.get("expected") or
                        args["body"].keys() - {"fieldSettings", "missRateTarget", "targetReviewShare"}):
                    reject(422, SETTING_UNAVAILABLE)
                actual = await settings_preview.current(run=r, base=base, name="field_settings")
                if settings["expected"] != actual:
                    reject(412, settings_preview.changed("field_settings", settings["expected"], actual))
                r["project_settings"]["fieldSettings"] = actual
            if PATCH_MANAGED_FIELDS.intersection(target) - r["project_settings"].keys():
                reject(422, SETTING_UNAVAILABLE)
            if target.get("normalLabel") is not None:
                try:
                    label = clean_label(target["normalLabel"])
                except ApiV2Error:
                    reject(422, NORMAL_LABEL_MISSING)
                # Show the spelling used by the route, including labels beyond the provider's summary.
                found = named(r["project_labels"], label)
                if found is None:
                    reject(422, NORMAL_LABEL_MISSING)
                target["normalLabel"] = found
                await self.write_target(r, name, dict(args, body={"normalLabel": found}))
            if {"reviewThreshold", "normalLabel"} & target.keys():
                await asyncio.to_thread(r["check_pass_rule"], r["project"], target)
            if "reviewThreshold" in target:
                known = {"body.reviewThreshold": await asyncio.to_thread(r["check_threshold"], r["project"], target)}
                if r.setdefault("known_defaults", known) != known:
                    reject(412, approval_revision.message([approval_revision.FIELDS["review_threshold"]]))
            previous = {key: value for key, value in r["project_settings"].items() if key in target}
            settings_preview.refuse_easier({**previous, **previous.get("fieldSettings", {})},
                                           {**target, **(target.get("fieldSettings") or {})})
            # A looser target of an earlier version is stored as it was and shown as the default: the card names the stored one.
            previous.update((key, value) for key, value in r.get("stored_settings", {}).items() if key in target)
            preview = {"previousProject": previous}
            if "reviewThreshold" in target and target["reviewThreshold"] is None:
                preview["defaultReviewThreshold"] = known["body.reviewThreshold"]   # the card names it (AD-13)
            return preview
        if name in {"import_staged_labels", "import_labels_folder"}:
            summary = label_target(r, target)
            if name == "import_labels_folder":
                folder = target["folder"]
                source = await asyncio.to_thread(r["check_label_source"], r["project"], folder)
                # Keep the registration stable before and after each approval and between both steps.
                if r.setdefault("label_folders", {}).setdefault(folder, source) != source:
                    reject(409, LABEL_FOLDER_UNAVAILABLE)
            return summary
        if name in {"inspect_uploaded", "inspect_folder"}:
            model = target["model_id"]
            if not isinstance(model, str) or not re.fullmatch(r"[a-zA-Z0-9_-]{1,100}", model):
                reject(422)
            info = {"trial": model != project.get("activeModelId")}
            if name == "inspect_uploaded":
                handle = target["handle"]
                if r["handles"].get(handle) != name:
                    reject(403)
                with self.db() as db:
                    row = db.execute(
                        """SELECT file_count FROM uploads WHERE id=? AND run_id=? AND actor=? AND session_hash=?
                           AND purpose=? AND expires>? AND (project IS NULL OR project=?)""",
                        (handle, r["id"], r["actor"], r["session_hash"], name, time.time(), r["project"]),
                    ).fetchone()
                if not row or type(row[0]) is not int or row[0] <= 0:
                    reject(409, INSPECTION_FILES_GONE)
                info["inspectionPhotoCount"] = row[0]
            # A trial with a previously trained model is valid. Never treat the first page as exhaustive.
            if info["trial"] and model != project.get("latestModelId"):
                offset = 0
                while True:
                    response = await r["client"].get(base + "/models", params={"limit": 100, "offset": offset})
                    if not response.is_success:
                        reject(response.status_code)
                    items = response.json()["items"]
                    if any(item["id"] == model for item in items):
                        break
                    if len(items) < 100:
                        reject(409, INSPECTION_MODEL_GONE)
                    offset += len(items)
            if name == "inspect_folder":
                info.update(await asyncio.to_thread(r["check_operation"], name, target))
            return info
        if name in {"set_access", "assign_role"}:
            from .access_preview import access_preview
            return await access_preview(r, base + "/access", name, target)
        if name == "configure":
            response = await r["client"].get(base + "/decision-webhook")
            if not response.is_success:
                reject(response.status_code)
            from backend.api.v2.decision_records import HOOK_REVISION, QUEUE_REVISION
            state = response.json()
            previous = state.get("url")
            if not previous:
                if "reviewed_webhook" in r:
                    reject(412, WEBHOOK_CHANGED)
                reject(409, WEBHOOK_MISSING if target["url"] else WEBHOOK_DISABLED)
            pending, failed = state.get("pendingCount"), state.get("failedCount")
            headers = {
                HOOK_REVISION: response.headers.get(HOOK_REVISION),
                QUEUE_REVISION: response.headers.get(QUEUE_REVISION),
                "x-mv-webhook-previous": hashlib.sha256(previous.encode()).hexdigest(),
            }
            if (not all(headers.values()) or any(type(n) is not int or n < 0 for n in (pending, failed))
                    or r.setdefault("reviewed_webhook", headers) != headers):
                reject(412, WEBHOOK_CHANGED)
            return {"previousUrl": previous, "pendingCount": pending, "failedCount": failed}
        return {}

    async def prelabel_target(self, r, body):
        """The photos this job would run on. The start compares them again under its own lock."""
        try:
            found = await asyncio.to_thread(r["check_prelabel"], r["project"], body)
        except ApiV2Error as exc:
            reject(exc.status, exc.message)
        if r.setdefault("reviewed_targets", found) != found:
            reject(412, prelabel.TARGETS_CHANGED)
        line = ("이름표가 확정된 검증 사진으로 사전 박스 기준을 계산합니다. 사진에 박스를 만들지 않습니다." if found is None
                else f"사전 박스를 만들 사진 · {found[0]:,}장")
        return {"writeChange": {"lines": [line]}}

    def upload_row(self, r, name, handle):
        if not isinstance(handle, str) or r["handles"].get(handle) != name:
            reject(403)
        with self.db() as db:
            row = db.execute(
                "SELECT mime,content,file_count FROM uploads WHERE id=? AND run_id=? AND actor=? AND purpose=? "
                "AND session_hash=? AND expires>? AND (project IS NULL OR project=?)",
                (handle, r["id"], r["actor"], name, r["session_hash"], time.time(), r["project"]),
            ).fetchone()
        if not row:
            if name == "inspect_uploaded":
                reject(409, INSPECTION_FILES_GONE)
            reject(404)
        return row

    async def write_target(self, r, name, args):
        """What a write without a card of its own will change (write_preview), read with the caller's access."""
        upload = r.get("reviewed_upload") if name == "import_photos" else None
        try:
            result = await asyncio.to_thread(r["check_write"], name, args, upload)
            if name in photo_approval.TOOLS:
                review = result.pop("_review")
                r.setdefault("approved_photos", review).check(review)
                selection = args["body"] if name == "exclude_photos" else args["body"].get("selection")
                if selection:
                    selection["selectionRevision"] = photo_tags.selection_revision(review.ids)
            return result
        except ApiV2Error as exc:
            reject(exc.status, exc.message)
        except HTTPException as exc:
            if name in photo_approval.TOOLS and "approved_photos" in r and exc.status_code in (404, 409, 422):
                item = photo_approval.RESTORE if r["approved_photos"].restore else photo_approval.SELECTION
                reject(412, photo_approval.changed(item).message)
            raise

    def upload_purposes(self):
        return tuple(name for name, entry in self.entries.items() if "handle" in entry["schema"]["properties"])

    async def action(self, r, name, args):
        name = ROUTE_NAMES.get(name, name)
        # Subscription tool calls also report errors to loop(), outside the normal provider turn.
        r["active_tool"] = name
        if name == "select_tool_area":
            area = args.get("area")
            if area not in AREAS:
                reject(422)
            r["tool_area"] = area
            r["history"].append(dict(tool=name, result={"area": area}))
            return {"area": area}
        if name == "request_files":
            purpose = ROUTE_NAMES.get(args.get("purpose"), args.get("purpose"))
            if purpose not in self.upload_purposes():
                reject(422)
            if r.get("intent") == intent.READ_ONLY and intent.writes(purpose, self.entries[purpose]):
                reject(403, intent.REFUSED)
            await self.refresh_access(r)
            if not self.visible(r, purpose):
                reject(403, self.permission_detail(r, purpose))
            instruction = {
                "predict": "판정할 사진 한 장을 첨부하십시오.",
                "crop": "축 정렬에 사용할 사진 한 장을 첨부하십시오.",
                "inspect_uploaded": "묶음 검사에 사용할 사진을 첨부하십시오.",
                "import_labels": "미리 볼 사진과 이름표 자료를 첨부하십시오.",
                "import_photos": "프로젝트에 넣을 사진을 첨부하십시오.",
            }
            handles = await self.pause(r, "files", instruction[purpose], purpose=purpose)
            r["history"].append(dict(tool=name,result=handles))
            return handles
        if name not in self.entries or not isinstance(args, dict):
            reject(422)
        op = self.entries[name]
        if r.get("intent") == intent.READ_ONLY and intent.writes(name, op, args.get("body")):
            # A question never changes data, whatever the provider proposes (owner decision, XS-4).
            reject(403, intent.REFUSED)
        await self.refresh_access(r)
        if not self.visible(r, name):
            await self.step(r, name, args)  # record denied call
        if op["approval"]:
            if (
                set(args) - op["schema"]["properties"].keys()
                or ("project_id" in args and args["project_id"] != r["project"])
            ):
                reject(403)
            if set(op["schema"]["required"]) - args.keys():
                reject(422)
            words = [r["message"], *r.get("user_answers", ())]
            if name == "create_project":
                args = dict(args, body=project_creation.prepare(args["body"], words))
            if name == "patch_project":
                args = dict(args, body=project_creation.prepare_edit(args["body"], words))
            if name in project_creation.OWN_WORDS:
                args = dict(args, body=project_creation.without_words(name, args.get("body")))
            # Use the same resolved values for the human-only preview and the route invocation.
            resolved = approval_values.canonical_body(name, resolve_aliases(r, args))
            if name in {"patch_photo", "bulk_move"}:
                # An unseen or stale photo is refused before anyone is asked to approve the change.
                resolved = dict(resolved, body=checked_labels(r["history"], name, args.get("photo_id"),
                                                              resolved.get("body")))
            target = approval_target(name, resolved)
            if name == "patch_project":
                # The page sends only what differs from the stored settings, so the card does as well.
                body, r["stored_settings"] = await asyncio.to_thread(r["changed_settings"], r["project"], resolved["body"])
                if not body:
                    reject(409, SAME_SETTINGS)
                resolved = dict(resolved, body=body)
                target = approval_target(name, resolved)
            if name in approval_delivery.ATTACHMENTS:
                r["reviewed_upload"] = await approval_delivery.Attachment.prepare(
                    name, *await asyncio.to_thread(self.upload_row, r, name, resolved.get("handle")))
            project_args = {"project_id": args["project_id"]} if "project_id" in args else None
            with approval_revision.scope(name, resolved, preview=True):
                preview = await self.invoke(r, "get_project", project_args) if project_args else {}
            if name in {"patch_photo", "bulk_move"}:
                resolved = dict(resolved, body=photo_edits.bind_destination(resolved["body"], r["project_settings"], r["project_labels"]))
                if resolved["body"].get("expectedNormal"):
                    target["destinationNormal"] = True
            if name == "patch_project" and "fieldSettings" in target:
                r["approved_policy"] = r["policy_revision"]
            revision = r["revision"] if project_args else None
            if name == "create_reader":
                r["designate_reader"] = not preview.get("activeModelId") and bool(r["access"].get("canDesignate"))
            if project_args and r.get("project_name"):
                target["projectName"] = r["project_name"]
            if name == "set_gpu_settings":
                devices = await self.approval_gpus(r, target)
                target["scope"] = "설치 서버 전체"
                target["current"] = await self.invoke(r, "get_gpu_settings", {})
            with approval_revision.scope(name, resolved, preview=True):
                sensitive = await self.sensitive_target(r, name, target, preview, resolved) if project_args else {}
            if name in write_preview.WRITES and not project_args:
                with approval_revision.scope(name, resolved, preview=True):
                    sensitive = await self.write_target(r, name, resolved)
            from .approval_loss import LOSS

            target.update(sensitive)
            if name == "compare_models" and target["comparisonSplit"] == "test" and comparison_preview.requests_validation(words):
                reject(422, comparison_preview.VALIDATION_ONLY)
            if name in {"set_access", "assign_role"}:
                project_creation.require_access_request(name, target, words)
            if name in {"rename_label", "delete_label"}:
                resolved = dict(resolved, label=target["label"])
            if name == "patch_project" and target.get("normalLabel") is not None:
                # sensitive_target selected the project's canonical spelling, which is what the route stores.
                resolved = dict(resolved, body={**resolved["body"], "normalLabel": target["normalLabel"]})
            if name == "watch_control" and target["action"] == "resume":
                resolved = dict(resolved, expectedStop=target["inspection"]["stopNumber"])
            if name == "delete_inspection" and resolved.get("cleanupOf") is None:
                resolved = dict(resolved, expectedReviewCount=target["inspection"]["reviewCount"])
            args = resolved
            names = await asyncio.to_thread(r["card_names"], name, resolved, target)
            reviewed = approval_values.ReviewedWrite.prepare(name, op["schema"], resolved, target, preview.get("task"),
                                                             r.get("known_defaults"), names)
            digest = hashlib.sha256(
                json.dumps([r["id"], name, args, revision, target, reviewed.fields], sort_keys=True).encode()
            ).hexdigest()
            title = label_folder_title(target) if name == "import_labels_folder" else self.entries[name]["title"]
            if name == "watch_control":
                title = "실시간 검사 일시 정지" if target["action"] == "pause" else "실시간 검사 다시 시작"
            approved = await self.pause(
                r,
                "approval",
                "이 작업을 중지하시겠습니까?" if name == "cancel_job" else title + " 작업을 승인하시겠습니까?",
                target=target,
                writeValues=reviewed.fields,
                tool=name,
                operationTitle=title,
                projectPhotoCount=preview.get("photoCount"),
                projectModelCount=preview.get("modelCount"),
                recoverable=False if LOSS[name] else None,
                loss=LOSS[name],
                digest=digest,
            )
            if not approved or r.pop("grant", None) != (approved, digest):
                reject(403)
            delivered = r.pop("pending_delivery", None)
            if name == "accept":
                if not delivered or delivered.transcript is None:
                    reject(412, transcript_preview.CHANGED)
                r["approved_transcript"] = delivered.transcript
            if project_args:
                try:
                    with approval_revision.scope(name, resolved, preview=True):
                        current = await self.invoke(r, "get_project", project_args)
                except HTTPException as exc:
                    # Only this read proves that no removal request has been dispatched.
                    if name == "delete_project" and exc.status_code == 401:
                        reject(401, project_deletion.EXPIRED)
                    raise
                if not self.visible(r, name):
                    reject(403, self.permission_detail(r, name))
                changed = r["revision"] != revision or r.get("project_name") != target.get("projectName")
                now = sensitive
                # Reindex compares the approved inventory under lock at write time. A second
                # preview would replace that revision with a fresh, unapproved one.
                # A changed archive revision can itself mean deletion. Only its receipt proves it.
                check_deleted = (name in operation_preview.RUNS or (name in decision_preview.DECISIONS and "jid" in target)
                                 or name in {"send_candidate", "freeze_holdout", "create_inspection_report", "review_action"})
                if (not changed or check_deleted) and name != "reindex_photos":
                    try:
                        with approval_revision.scope(name, resolved, preview=True):
                            now = await self.sensitive_target(r, name, target, current, resolved)
                        changed = changed or now != sensitive
                    except HTTPException as exc:
                        if name in operation_preview.OPERATIONS and exc.detail == operation_preview.UNAVAILABLE:
                            reject(412, operation_preview.CHANGED)
                        if name == "review_action" and exc.detail in review_preview.REASONS:
                            reject(412, review_preview.late(exc.detail))   # answered, withdrawn or taken since the card
                        if not changed or exc.detail == operation_preview.DELETED:
                            raise
                if name == "review_action" and (reason := review_preview.why(sensitive, now)):
                    reject(412, reason)
                if changed:
                    # Keep each tool's recovery code, but tell the reviewer exactly which
                    # dependencies moved even when the tool has a generic conflict notice.
                    names = approval_revision.changed(revision, r["revision"]) if r["revision"] != revision else []
                    if r.get("project_name") != target.get("projectName"):
                        names.append(approval_revision.NAME[1])
                    if names:
                        r["changed_items"] = names
                    if name == "review_prelabel":
                        reject(412, prelabel_preview.CHANGED)
                    if name == "cancel_job":
                        reject(412, job_preview.CHANGED)
                    if name == "revoke_inference_key":
                        reject(412, KEY_CHANGED)
                    if name == "delete_project":
                        reject(412, project_removal.CHANGED)
                    if name == "reindex_photos":
                        reject(412, photo_edits.REINDEX_CHANGED)
                    if name in operation_preview.OPERATIONS:
                        reject(412, operation_preview.CHANGED)
                    if name in decision_preview.DECISIONS:
                        reject(412, decision_preview.CHANGED)
                    if name in photo_edits.CLASS_CHANGES:
                        reject(412, photo_edits.CLASS_CHANGE_CHANGED)
                    if name == "create_reader" and now != sensitive:
                        reject(412, approval_revision.message(["운영 리더 지정 권한"]))
                    reject(412, approval_revision.message(names or card_changes(sensitive, now)))
            if name == "cancel_job":
                r["approved_job"] = target["job"]
            if name in operation_preview.FOLDERS or name in operation_preview.RETIRE:
                r["reviewed_operation"] = target
            if name == "import_labels_folder":
                r["reviewed_operation"] = {"inputRevision": r["label_folders"][target["folder"]]}
            if name in decision_preview.DECISIONS:
                r["reviewed_decision"] = target
            if name in settings_preview.SETTINGS:
                r["reviewed_settings"] = target
            if name == "set_gpu_settings":
                if await self.approval_gpus(r, target) != devices:
                    reject(412, GPU_CHANGED)
                previous = target["current"]
                if await self.invoke(r, "get_gpu_settings", {}) != previous:
                    reject(412, GPU_CHANGED)
                r["approved_gpu_settings"] = json.dumps(
                    [previous["allowedGpuIndices"], previous["maxConcurrentJobs"]], separators=(",", ":")
                )
            r["approved_revision"] = revision
            r["approved_write"] = reviewed
            r.pop("reviewed_default", None)
            if known := r.pop("known_defaults", None):
                r["reviewed_default"] = known, target
        with approval_revision.dispatching() if self.entries[name]["approval"] else nullcontext():
            result = await self.step(r, name, args)
        if name in ("start_training", "import_photos", "search_models", "start_prelabel"):
            while result["state"] in ("running", "queued", "stopping"):
                await asyncio.sleep(1)
                result = await self.step(
                    r,
                    "get_job",
                    dict(project_id=r["project"], job_id=result["id"]),
                )
        if name in ("inspect_folder", "inspect_uploaded"):
            scope = dict(project_id=r["project"], jid=result["id"])
            result = await self.step(r, "inspection_status", scope)
            while result["state"] in ("accepted", "running", "stopping"):
                await asyncio.sleep(1)
                result = await self.step(r, "inspection_status", scope)
        return result

    def finish_removal(self, r):
        r["state"] = "done"
        text = project_deletion.REMOVED if r["removal_receipt"]["complete"] else project_deletion.LEFTOVER
        text += " " + project_removal.statement_text(r["removal_receipt"])
        if warning := r["removal_receipt"]["correctionMessage"]:
            text += " " + warning
        self.event(r, "final", text, usage=r["usage"])

    async def loop(self, r):
        # Whatever this run asks the product is a reading, also what a card or a check asks beside the tools. Only the
        # dispatch of an approved call lifts it, for that call.
        approval_revision.previewing.set(True)
        try:
            async with asyncio.timeout(r["cfg"]["seconds"]):
                if getattr(r["provider"], "subscription", False):
                    await self.refresh_access(r)
                    await r["provider"].run(self, r)
                    return
                if r["project"]:
                    # Results are not a harmless project summary. Opening an automatic candidate's
                    # results can run its first held-out evaluation, even on a read-only question.
                    with approval_revision.scope("initial_overview", {}, preview=True):
                        await self.step(r, "get_project", {"project_id": r["project"]})
                        await self.step(r, "list_photos", {"project_id": r["project"], "limit": 1})
                for _ in range(r["cfg"]["steps"]):
                    session = await r["client"].get("/api/session/me")
                    if not session.is_success:
                        reject(507 if session.status_code == 507 else 401)
                    await self.refresh_access(r)
                    ctx = self.provider_context(r)
                    tools = self.tools(r, staged=True)
                    limit = r["cfg"]["tokens"] - r["usage"]
                    if limit <= 0:
                        break
                    with approval_revision.dispatching():
                        (name, args), usage = await r["provider"].turn(ctx, tools, limit)
                    r["usage"] += usage
                    r["usageSource"] = "estimated" if getattr(r["provider"], "estimated", False) else "reported"
                    if "check_destination" in r:
                        r["check_destination"]()
                    if r["usage"] > r["cfg"]["tokens"]:
                        break
                    if name in {"final", "ask_user"}:
                        require_text(args.get("text") if isinstance(args, dict) else None)
                    if name == "final":
                        r["state"] = "done"
                        self.event(r, "final", args["text"], usage=r["usage"],
                                   **({"toolless": True} if args.get("toolless") else {}))
                        return
                    if name == "ask_user":
                        answer = await self.pause(r, "question", args["text"])
                        r["history"].append(
                            {"question": args["text"], "answer": answer}
                        )
                        continue
                    if isinstance(r["provider"], (OpenAIProvider, LocalProvider)) and name not in {tool["name"] for tool in tools}:
                        route_name = ROUTE_NAMES.get(name, name)
                        if route_name not in self.entries:
                            reject(403)
                        if self.withheld(r, route_name):
                            # A read-only run never gets a hint towards a write tool.
                            reject(403, intent.REFUSED)
                        if not self.visible(r, route_name):
                            await self.step(r, route_name, args)
                        r["history"].append(dict(tool=name, result={
                            "code": "select_tool_area", "area": TOOL_AREA[route_name],
                        }))
                        continue
                    await self.action(r, name, args)
                    if r.get("removal_receipt"):
                        self.finish_removal(r)
                        return
                r["state"] = "budget"
                self.event(r, "final", "관리자가 정한 실행 한도에 도달해 멈췄습니다. 요청을 나누어 다시 보내십시오.")
        except asyncio.CancelledError:
            r["state"] = "cancelled"
            self.event(
                r,
                "final",
                "도우미 실행을 중단했습니다. 이미 접수한 작업은 작업 화면에서 확인하십시오.",
            )
        except (TimeoutError, BudgetExceeded):
            r["state"] = "budget"
            self.event(r, "final", "관리자가 정한 실행 한도에 도달해 멈췄습니다. 요청을 나누어 다시 보내십시오.")
        except UnconfirmedAction:
            r["state"] = "failed"
            self.event(r, "error", UNCONFIRMED, status=None, reason="assistant_unconfirmed_action")
        except InvalidReply:
            r["state"] = "failed"
            self.event(r, "error", INVALID, status=None, reason="assistant_reply_format")
        except LocalProviderError as exc:
            r["state"] = "failed"
            self.event(r, "error", exc.message, status=None, reason=exc.code)
        except Exception as exc:
            r["state"] = "failed"
            status = 507 if storage_full(exc, self.folder) else getattr(exc, "status_code", None)
            detail = getattr(exc, "detail", None)
            extra = {}
            if isinstance(exc, RevisionError):
                extra["reason"] = exc.code
            elif isinstance(exc, records_preparing.RecordsPreparing):
                extra.update(reason=records_preparing.REASON, tool=r.get("active_tool"))
                if r.get("operation_requested"):
                    exc.detail = records_preparing.AFTER_EARLIER
            elif isinstance(exc, GoodLabelUnread):
                extra["reason"] = "assistant_good_label_unread"
            elif isinstance(exc, own_page.OwnPage):
                extra.update(reason=exc.code, tool=r.get("active_tool"), place=exc.place)
            elif status == 507:
                extra["reason"] = "disk_nearly_full"
            elif status == 412 and detail == DESTINATION_CHANGED:
                extra["reason"] = "assistant_destination_changed"
            elif status == 401 and detail == project_deletion.EXPIRED:
                extra.update(reason="assistant_removal_session_expired", tool="delete_project")
            elif status == 412 and isinstance(detail, str) and detail.startswith(project_removal.CHANGED):
                extra.update(reason="assistant_removal_changed", tool="delete_project")
            elif status == 422 and detail == project_removal.UNAVAILABLE:
                extra.update(reason="assistant_removal_unavailable", tool="delete_project")
            elif status == 422 and detail == project_deletion.UNKNOWN:
                extra.update(reason="assistant_removal_unknown", tool="delete_project")
            elif status == 412 and detail == photo_edits.REINDEX_CHANGED:
                extra.update(reason="assistant_reindex_changed", tool=r.get("active_tool"))
            elif status in (409, 422) and detail == photo_edits.PHOTO_CHECK_FAILED:
                extra.update(reason="assistant_photo_check_failed", tool=r.get("active_tool"))
            elif status == 409 and detail == photo_edits.REINDEX_BUSY:
                extra.update(reason="assistant_reindex_busy", tool=r.get("active_tool"))
            elif status == 422 and detail == DELETION_UNAVAILABLE:
                extra["reason"] = "assistant_deletion_unavailable"
            elif detail == write_preview.LABEL_IN_USE:
                extra.update(reason="assistant_label_in_use", tool=r.get("active_tool"))
            elif detail == write_preview.LABEL_UNAVAILABLE:
                extra.update(reason="assistant_label_unavailable", tool=r.get("active_tool"))
            elif detail == project_creation.NOT_REQUESTED:
                extra.update(reason="assistant_option_not_requested", tool=r.get("active_tool"))
            elif detail == approval_delivery.FILES_CHANGED:
                extra.update(reason="assistant_files_changed", tool=r.get("active_tool"))
            elif detail == transcript_preview.UNAVAILABLE:
                extra.update(reason="assistant_transcript_unavailable", tool=r.get("active_tool"))
            elif detail == transcript_preview.CHANGED:
                extra.update(reason="assistant_transcript_changed", tool=r.get("active_tool"))
            elif detail in (prelabel_preview.TOO_MANY, prelabel_preview.UNFIT):
                extra.update(reason="assistant_drawing_unavailable", tool=r.get("active_tool"))
            elif detail in (prelabel_preview.UNAVAILABLE, prelabel_preview.CHANGED):
                extra.update(reason="assistant_prelabel_unavailable", tool="review_prelabel")
            elif status == 422 and detail == NORMAL_LABEL_MISSING:
                extra["reason"] = "assistant_normal_label_missing"
            elif status == 409 and detail == SAME_SETTINGS:
                extra.update(reason="assistant_same_settings", tool=r.get("active_tool"))
            elif status == 422 and detail == SETTING_UNAVAILABLE:
                extra["reason"] = "assistant_setting_unavailable"
            elif isinstance(detail, str) and detail in review_preview.REASONS:
                extra.update(reason="assistant_review_item", tool="review_action")
            elif isinstance(detail, str) and detail in comparison_preview.ERRORS:
                extra.update(reason=comparison_preview.ERRORS[detail], tool=r.get("active_tool"))
            elif isinstance(detail, str) and detail in task_preview.ERRORS:
                extra.update(reason=task_preview.ERRORS[detail], tool=r.get("active_tool"))
            elif status == 403 and detail == release_gate.LINE_MESSAGE:
                extra.update(reason=release_gate.LINE_CODE, tool=r.get("active_tool"))
            elif status == 403 and detail == CREATE_DENIAL:
                extra["reason"] = "project_creation_not_allowed"
            elif (status == 403 and not r.get("admin")
                  and self.entries.get(r.get("active_tool"), {}).get("role") == "admin"):
                extra["reason"] = "assistant_admin_required"
            elif status == 403 and detail == intent.REFUSED:
                extra["reason"] = "assistant_read_only_request"
            elif status == 409 and detail == LABEL_FOLDER_UNAVAILABLE:
                extra["reason"] = "label_folder_unavailable"
            elif status == 409 and detail == STALE_LABEL_PREVIEW:
                extra["reason"] = "label_preview_changed"
            elif status == 409 and detail == INSPECTION_FILES_GONE:
                extra["reason"] = "inspection_files_missing"
            elif isinstance(exc, InspectionRefused):
                extra["reason"] = "model_may_not_inspect"
            elif status == 409 and detail == INSPECTION_MODEL_GONE:
                extra["reason"] = "inspection_model_missing"
            elif status in (412, 422) and isinstance(detail, str) and detail in job_preview.ERRORS:
                extra.update(reason=job_preview.ERRORS[detail], tool="cancel_job")
            elif status in (409, 412, 422) and isinstance(detail, str) and detail in operation_preview.ERRORS:
                extra.update(reason=operation_preview.ERRORS[detail], tool=r.get("active_tool"))
            elif status in (409, 412) and detail == decision_preview.CLAIMED:
                extra.update(reason="assistant_decision_claimed", tool=r.get("active_tool"))
            elif status == 409 and detail == decision_preview.SECOND:
                extra.update(reason="assistant_decision_second_check", tool=r.get("active_tool"))
            elif status == 422 and detail == decision_preview.IMAGE:
                extra.update(reason="assistant_decision_image", tool=r.get("active_tool"))
            elif status in (422, 412) and detail in (
                decision_preview.CHANGED, decision_preview.UNAVAILABLE, decision_preview.BLOCKED
            ):
                reason = {decision_preview.CHANGED: "assistant_decision_changed",
                          decision_preview.UNAVAILABLE: "assistant_decision_unavailable",
                          decision_preview.BLOCKED: "assistant_decision_blocked"}[detail]
                extra.update(reason=reason, tool=r.get("active_tool"))
            elif status == 412 and r.get("active_tool") in settings_preview.SETTINGS:
                extra.update(reason="assistant_settings_changed", tool=r.get("active_tool"))
            elif status == 422 and detail == settings_preview.UNAVAILABLE:
                extra.update(reason="assistant_settings_incomplete", tool=r.get("active_tool"))
            elif status == 412 and detail == KEY_CHANGED:
                extra.update(reason="assistant_key_changed", tool="revoke_inference_key")
            elif status == 422 and detail in (KEY_UNAVAILABLE, KEY_UNKNOWN):
                reason = "assistant_key_unavailable" if detail == KEY_UNAVAILABLE else "assistant_key_unknown"
                extra.update(reason=reason, tool="revoke_inference_key")
            elif status == 409 and detail == read_form.OPEN_FIRST:
                extra["reason"] = "project_open_required"
            elif status == 412 and detail == WEBHOOK_CHANGED:
                extra["reason"] = "webhook_changed"
            elif status == 409 and detail == WEBHOOK_MISSING:
                extra["reason"] = "webhook_missing"
            elif status == 409 and detail == WEBHOOK_DISABLED:
                extra["reason"] = "webhook_disabled"
            elif status == 422 and detail == WEBHOOK_INVALID:
                extra["reason"] = "webhook_invalid"
            elif status in (409, 412) and detail == GPU_CHANGED:
                extra["reason"] = "gpu_settings_changed"
            elif status == 409 and detail == GPU_CPU_ONLY:
                extra["reason"] = "gpu_cpu_only"
            elif status == 409 and detail == GPU_UNAVAILABLE:
                extra["reason"] = "gpu_unavailable"
            self.event(
                r,
                "error",
                STORAGE_WARNING if status == 507
                else approval_revision.message(r["changed_items"]) if status == 412 and r.get("changed_items")
                else exc.detail if isinstance(exc, HTTPException) and exc.detail != "현재 요청을 수행할 수 없습니다."
                else "권한이 없거나 승인하지 않아 실행하지 않았습니다. 필요한 권한은 프로젝트 담당자에게 요청하십시오." if status == 403
                else "요청을 처리하지 못해 멈췄습니다. 작업 기록을 확인한 뒤 다시 요청하십시오.",
                status=status,
                **extra,
            )
        finally:
            await r["client"].aclose()
            self.tasks.pop(r["id"], None)
            try:
                with self.db() as db:
                    db.execute(
                        "DELETE FROM uploads WHERE run_id=? OR expires<=?",
                        (r["id"], time.time()),
                    )
                    db.commit()
            except (OSError, sqlite3.OperationalError) as exc:
                # Uploads bound to a run cannot be reused. Subsequent cleanup also removes expired ones.
                if not storage_full(exc, self.folder):
                    raise

    async def step(self, r, name, args):
        try:
            result = await self.invoke(r, name, dict(args))
        except BaseException as exc:
            unknown = name == "cancel_job" and isinstance(exc, HTTPException) and exc.detail == job_preview.UNKNOWN
            self.event(
                r,
                "result",
                job_preview.UNKNOWN if unknown else
                exc.detail if isinstance(exc, HTTPException) and exc.status_code == 502 and
                exc.detail == RECEIPT_UNKNOWN else
                self.entries[name]["title"] + " 작업을 마치지 못했습니다.",
                operationId=self.entries[name]["id"],
                **({"reason": job_preview.ERRORS[job_preview.UNKNOWN]} if unknown else {}),
                status=getattr(exc, "status_code", None),
                actor=r["actor"],
                usage=r["usage"],
            )
            raise
        if name == "copy_inspection" and result["copiedCount"] != result["processed"]:
            # Keep the one receipt with both counts. Do not request a conclusion or another operation.
            reject(409, operation_preview.INCOMPLETE)
        record = dict(tool=PROVIDER_NAMES.get(name, name), result=result)
        if name in {"get_job", "inspection_status"} and r["history"] and r["history"][-1].get("tool") == name:
            r["history"][-1] = record
        else:
            r["history"].append(record)
        return result

    async def pause(self, r, state, text, **kw):
        if state == "question":
            _, kind = reply_for_display(text, attempted=r.get("operation_requested", False))
            if kind == "unconfirmed":
                raise UnconfirmedAction()
        r["state"] = state
        r["wait"] = asyncio.get_running_loop().create_future()
        self.event(r, state, text, requestId=uuid4().hex, **kw)
        r["pending_event"] = r["last"]
        if state == "approval":
            r["pending_delivery"] = approval_delivery.Delivery.prepare(
                r["seq"], r["pending_event"], r.get("reviewed_upload"), r.get("reviewed_transcript"))
        result = await r["wait"]
        r["state"] = "running"
        return result
