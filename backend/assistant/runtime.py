"""Single-listener run executor. Only session-authenticated ASGI calls reach product routes."""

import asyncio
import hashlib
import json
import re
import sqlite3
import time
from contextlib import closing
from urllib.parse import quote
from uuid import uuid4

import httpx
from fastapi import HTTPException

from backend.api.v2.decision_reasons import MESSAGES

from .catalogue import catalogue
from .provider import BudgetExceeded, MODELS, OpenAIProvider
from .route_policy import APPROVAL_FIELDS
from .tool_help import AREAS, HELP, PROVIDER_NAMES, ROUTE_NAMES, TOOL_AREA, provider_schema

TITLES = dict(
    reindex_photos="사진 전체 재색인",
    bulk_move="선택 사진 이름표 변경",
    reserve_import="가져오기 준비",
    verify_photos="사진 무결성 검사",
    project_models="완료한 모델 목록",
    training_catalogue="학습 모델·설정 보기",
    compare_models="같은 사진으로 모델 비교",
    search_models="예산 내 후보 학습·검증",
    activate_model="사용할 모델 선택",
    training_estimate="예상 학습 시간",
    candidate_training_estimate="후보 설정의 예상 학습 시간",
    training_preflight="학습 전 메모리 확인",
    describe_model="모델 이름과 메모 변경",
    undo_inspection="재검 사진 확정 되돌리기",
    mask_labelme="LabelMe 영역 표시 내보내기",
    photo_preview="확대 미리보기",
    v2_capabilities="샘플 프로젝트 지원 확인",
    list_projects="프로젝트 목록",
    create_project="프로젝트 만들기",
    get_project="프로젝트 확인",
    patch_project="프로젝트 설정 변경",
    delete_project="프로젝트 삭제",
    import_photos="사진 가져오기",
    import_labels="이름표 파일 미리보기 및 가져오기",
    import_labels_folder="등록 폴더에서 이름표 미리보기 및 가져오기",
    export_labels="프로젝트 이름표 내려받기",
    delete_model="모델 파일 삭제",
    project_disk_usage="프로젝트 디스크 사용량",
    server_disk_usage="서버 디스크 사용량",
    archive_inspection="검사 작업 보관",
    inspection_archive_status="검사 보관 상태",
    delete_inspection="보관 검사 삭제",
    artifact_audit="산출물 변경 기록 확인",
    retention_settings="모델 보관 설정 확인",
    set_retention="모델 자동 보관 설정 변경",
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
    cancel_job="작업 취소",
    start_watch="폴더 감시 시작", watch_control="폴더 감시 일시 정지·재개",
    revoke_inference_key="생산 라인 API 키 회수", decisions="생산 판정 기록 조회",
    inspection_folders="등록 폴더 확인", inspect_uploaded="첨부 사진 검사",
    inspect_folder="등록 폴더 검사", list_inspections="검사 목록 확인",
    inspection_status="검사 진행 확인", cancel_inspection="검사 중지",
    server_gpus="서버 GPU 사용 상태 확인", set_gpu_settings="학습 GPU와 동시 실행 수 설정",
    review_region="검사 영역 판정",
    inspection_results="사진별 검사 결과 확인", inspection_image="검사 사진 확인",
    review_inspection="재검 사진 판정 확정", inspection_csv="검사표 내려받기",
    copy_inspection="판정별 폴더에 사진 복사", download_model_package="모델 패키지 내려받기",
    model_results="검사 결과 확인",
    model_photo="학습 당시 사진 보기",
    model_evaluations="추가 평가 이력 확인",
    reevaluate="현재 이름표로 다시 평가",
    create_model_report="모델 결과 보고서 생성",
    create_inspection_report="현장 검사 보고서 생성",
    report_status="보고서 생성 상태 확인",
    download_report="보고서 파일 내려받기",
    predict="새 사진 판정",
    get_mask="결함 마스크 조회",
    mask_overlay="분할 결과 이미지 조회",
    put_annotation="검토 결과 저장",
    detection_original="원본 확인",
    get_prelabel_calibration="사전 박스 예산 확인",
    start_prelabel="사전 박스 보정 또는 생성",
    get_prelabel_photo="사진별 사전 박스와 검수 이력 조회",
    review_prelabel="사전 박스 검수 기록",
    anomaly_heatmap="이상 영역 확인",
    anomaly_auto_ok="자동 양품 통과 예외 변경",
    enhancement_catalogue="화질 개선 방법과 설치 상태 확인",
    get_recipe="프로젝트 화질 개선 설정 확인",
    set_recipe="다음 학습의 화질 개선 전처리 설정",
    preview_enhancement="원본과 파생 사진 미리보기",
    paired_training="사진 쌍 복원 학습",
    audit_enhancement="동결 검증·시험 사진의 보정 전후 판정 비교",
    home_summary="시작 화면 요약",
    photo_counts="사진과 이름표 수 확인",
    get_gpu_settings="GPU 허용 범위와 동시 작업 수 확인",
    server_queue="서버 작업 대기열",
    list_inference_keys="생산 라인 키 목록",
    webhook_state="결정 통보 상태",
    list_registered_folders="서버에 등록된 폴더",
    create_reader="형식 규칙을 갖춘 문자 읽기 모델 생성",
    propose="문자 읽기 영역 제안",
    transcript="문자 전사 상태 확인",
    accept="사람이 작성한 문자 전사 채택",
    fine_tune="문자 읽기 추가 학습",
    get_region_draft="문자 영역 초안 조회",
    put_region_draft="문자 영역 초안 저장",
    delete_region_draft="문자 영역 초안 삭제",
    crop="부품 축 정렬 사진 생성",
    converted_labels="회전 박스 미리보기",
    generate_synthetic_preview="인공 결함 미리보기 생성",
    synthetic_asset="인공 결함 미리보기 조회",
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
    configure="결정 통보 주소 변경",
    drift_report="현장 데이터 변화 확인",
    drift_thresholds="현장 변화 경보 기준 변경",
    send_candidate="현장 사진을 학습 후보로 보내기",
    field_summary="현장 학습 후보 요약",
    freeze_holdout="현장 검증 사진 고정",
    compare_field="고정 현장 사진에서 모델 비교",
    review_queue="내 검토 대기열 확인",
    get_field_settings="현장 표본과 미검증 합격 설정 조회",
    field_settings="현장 표본과 미검증 합격 설정 변경",
    confirm_line="라인 검사 판정 확정 또는 되돌림",
    get_review_settings="두 사람 확인 비율 보기",
    review_settings="교차 검토 비율 변경",
    flag_expert="전문가 검토 요청",
    disagreements="교차 검토 불일치 조회",
    review_action="검토 대기열 항목 처리",
    result_heatmap="모델 판정 근거 이미지 확인",
    label_queue="라벨링 우선순위 조회",
)
DOWNLOADS = {"download_model_package", "inspection_csv", "mask_labelme", "export_labels", "download_report"}


DEFAULT = dict(
    model=MODELS[0], steps=24, tokens=120000, seconds=1800, allow_filenames=False
)
INSPECTION_VERDICTS = {"합격": "OK", "불합격": "NG", "재검": "REVIEW"}
REASON_CODES = MESSAGES.keys() | {
    "processing_failed", "region_count_changed", "reference_size_changed", "ocr_engine_error",
    "learned_enhancement_requires_review", "confirmed_field_photos_at_least_10",
}


def reject(status=409, detail="현재 요청을 수행할 수 없습니다."):
    raise HTTPException(status, detail)


ROLE_NAMES = {
    "viewer": "보기 전용", "inspector": "검사자", "labeller": "라벨 담당자",
    "manager": "프로젝트 관리자", "team": "팀 구성원", "admin": "서버 관리자",
}
ACTION_NAMES = {
    "read": "조회", "label": "라벨링", "inspect": "검사 판정", "review": "검토",
    "operate": "프로젝트 운영·모델 학습", "manage": "프로젝트 관리", "admin": "서버 관리",
}


def approval_target(name, args):
    fields = APPROVAL_FIELDS.get(name)
    if fields is None:
        reject(403)
    target = {key: args.get(key) for key in fields}
    if any(
        type(v) is not int and (not isinstance(v, str) or not 0 < len(v) <= 128)
        for v in target.values()
    ):
        reject(422)
    body = args.get("body", {})
    if not isinstance(body, dict) or set(body) & target.keys():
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
            reject(422)
    if name == "start_watch":
        from backend.api.v2.watch import Watch
        from pydantic import ValidationError

        try:
            body = Watch.model_validate(body).model_dump(exclude_none=True)
        except ValidationError:
            reject(422)
    if name == "anomaly_auto_ok":
        from backend.api.v2.routes import AutoOkBody
        from pydantic import ValidationError

        try:
            body = AutoOkBody.model_validate(body, strict=True).model_dump()
        except ValidationError:
            reject(422)
    if len(json.dumps(body).encode()) > 65536:
        reject(422)
    return {**target, **body}


def resolve_aliases(r, value):
    aliases = {v: k for k, v in r["labels"].items()}

    def decode(item):
        if isinstance(item, dict):
            return {key: decode(val) for key, val in item.items()}
        if isinstance(item, list):
            return [decode(val) for val in item]
        return aliases.get(item, item) if isinstance(item, str) else item

    return decode(value)


class Runtime:
    def __init__(self, core, folder):
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.folder = folder
        spec = core.openapi()
        self.entries = catalogue(spec)
        for name, entry in self.entries.items():
            operation = spec["paths"][entry["path"]][entry["method"].lower()]
            entry["title"] = TITLES.get(name) or operation.get("summary") or entry["id"]
            content = operation.get("responses", {}).get("200", {}).get("content", {})
            entry["imageResponse"] = any(kind.startswith("image/") for kind in content)
        self.tasks = {}
        self.provider = None
        with self.db() as db:
            db.executescript("""
              CREATE TABLE IF NOT EXISTS runs(id PRIMARY KEY, actor, project, state, message);
              CREATE TABLE IF NOT EXISTS events(run_id, seq INTEGER, event TEXT, PRIMARY KEY(run_id,seq));
              CREATE TABLE IF NOT EXISTS uploads(id PRIMARY KEY, actor, project, purpose, mime, expires, content BLOB, run_id TEXT, session_hash TEXT);
              CREATE TABLE IF NOT EXISTS settings(id PRIMARY KEY, config, secret);

            """)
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
        return (json.loads(row[0]), row[1]) if row else (DEFAULT.copy(), None)

    def event(self, r, kind, text, **info):
        event = dict(type=kind, text=text, timestamp=time.time(), usage=r.get("usage",0), **{k:v for k,v in info.items() if k != "usage"})
        r["last"] = event
        r["seq"] = r.get("seq", 0) + 1
        with self.db() as db:
            db.execute(
                "INSERT INTO runs VALUES(?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET project=excluded.project,state=excluded.state",
                (r["id"], r["actor"], r["project"], r["state"], r["message"]),
            )
            if kind == "progress":
                db.execute("""DELETE FROM events WHERE run_id=? AND json_extract(event,'$.type')='progress'
                           AND json_extract(event,'$.progressId')=?""",(r["id"],info["progressId"]))
            db.execute(
                "INSERT INTO events VALUES(?,?,?)",
                (r["id"], r["seq"], json.dumps(event)),
            )
            db.commit()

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
            elif k in ("nextCursor","id") and type(v) is int:
                out[k]=v
            elif k=="counts" and obj.get("mode") in ("sorting","inspection") and isinstance(v,dict):
                out[k]={(self.alias(r,key) if obj["mode"]=="sorting" else key):count for key,count in v.items()}
            elif k == "nextCursor" and isinstance(v,str) and re.fullmatch(r"[0-9a-zA-Z~_.+-]{1,128}",v):
                out[k] = v
            elif k == "comparability" and isinstance(v, str) and v in {"same_manifest", "same_photos", "not_comparable"}:
                out[k] = v
            elif k == "previewToken" and isinstance(v, str) and re.fullmatch(r"[a-f0-9]{64}", v):
                out[k] = v
            elif k == "verdict" and isinstance(v, str) and v in INSPECTION_VERDICTS:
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
            elif k in ("perClass", "boxesPerClass", "labelsPerClass") and isinstance(v, dict):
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
                out[k] = [self.compact(r, item) for item in v[:100]]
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
        return out

    def alias(self, r, label):
        if label not in r["labels"]:
            r["labels"][label] = "label_" + uuid4().hex[:12]
        return r["labels"][label]

    async def invoke(self, r, name, args):
        op = self.entries[name]
        summary = {
            "operationId": op["id"],
            "fields": sorted(set(args) & op["schema"]["properties"].keys()),
            "argumentsDigest": hashlib.sha256(
                json.dumps(args, sort_keys=True).encode()
            ).hexdigest(),
            "usage": r["usage"],
            "actor": r["actor"],
        }
        if name not in {"get_job", "inspection_status"}:
            self.event(r, "call", self.entries[name]["title"] + " 작업을 요청했습니다.", **summary)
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
        path, args = op["path"], resolve_aliases(r, args)
        for key in re.findall(r"\{(\w+)\}", path):
            value = args.pop(key)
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
        kw = {"json": body} if body is not None else {}
        if name == "import_labels":
            options = args.get("options")
            if not isinstance(options, dict) or {"previewToken", "folder"} & options.keys():
                reject(422)
            args["options"] = json.dumps(options)
        if "handle" in op["schema"]["properties"]:
            handle = args.pop("handle")
            if handle not in r["handles"]:
                reject(403)
            with self.db() as db:
                row = db.execute(
                    "SELECT mime,content FROM uploads WHERE id=? AND run_id=? AND actor=? AND purpose=? AND expires>? AND (project IS NULL OR project=?)",
                    (handle, r["id"], r["actor"], name, time.time(), r["project"]),
                ).fetchone()
            if not row:
                reject(404)
            kw.update(content=row[1], headers={"Content-Type": row[0]})
            if name == "import_photos":
                kw["headers"]["Idempotency-Key"] = r["id"] + "-" + handle
        if name == "get_project":
            kw["headers"] = {"x-mv-approval-preview": "1"}
        if name == "configure":
            previous_url = r.pop("approved_previous_url")
            kw["headers"] = {"x-mv-webhook-previous": hashlib.sha256((previous_url or "").encode()).hexdigest()}
        if op["approval"]:
            revision = r.pop("approved_revision")
            if revision and name != "patch_project":
                kw.setdefault("headers", {})["If-Match"] = revision
        download = name in DOWNLOADS or (
            name == "decisions" and args.get("format") in {"csv", "jsonl"}
        )
        if download:
            from urllib.parse import urlencode

            async with r["client"].stream(op["method"], path, params=args, **kw) as response:
                if not response.is_success:
                    reject(response.status_code)
            query = urlencode(args)
            self.event(r, "result", op["title"],
                       result={"downloadUrl": path + ("?" + query if query else "")},
                       **summary)
            return {"downloadReady": True}
        from backend.member_allowances import staged_replay
        replay = staged_replay.set(op["risk"] == "upload")
        try:
            response = await r["client"].request(op["method"], path, params=args, **kw)
        finally:
            staged_replay.reset(replay)
        if not response.is_success:
            reject(response.status_code)
        if name == "get_project":
            r["revision"] = response.headers["etag"]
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
                    "INSERT INTO uploads VALUES(?,?,?,?,?,?,?,?,?)",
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
            raw = {} if response.status_code == 204 else response.json()
            if name == "get_project":
                r["project_name"] = raw.get("name")
                r["access"] = raw["access"]
            if name in {"list_projects", "home_summary"} and r["project"]:
                key = "id" if name == "list_projects" else "projectId"
                raw = {"items": [p for p in raw["items"] if p[key] == r["project"]]}
            result = self.compact(r, {"items": raw} if name == "model_evaluations" else raw)
            if name in {"review_queue", "disagreements"}:
                result["items"] = [
                    {**self.compact(r, item), "item": item.get("id") or item["item"],
                     "claimed": bool(item.get("claimedBy"))}
                    for item in raw.get("items", [])[:100]
                ]
                if "counts" in raw:
                    result["counts"] = raw["counts"]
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
        if name == "create_project":
            r["project"] = result["id"]
        if name == "delete_project":
            r["project_deleted"] = True
            r["access"] = {**r["access"], "actions": []}
        display = {alias: label for label, alias in r["labels"].items()}
        if not op["imageResponse"] and isinstance(raw, dict):
            for photo in [raw.get("photo", {}), *raw.get("items", [])[:100], *raw.get("mistakes", [])[:100]]:
                if isinstance(photo,dict) and photo.get("name"):
                    pid = photo.get("photoId") or photo.get("id", "")
                    if isinstance(pid,str) and pid.startswith("p_"):
                        display[pid] = photo["name"]
        if name in {"get_job", "inspection_status"}:
            self.event(r,"progress","작업 진행 상태", progressId=result.get("id"), result=result, **summary)
        else:
            self.event(r,"result",self.entries[name]["title"] + " 작업을 마쳤습니다.",
                       result=result,displayNames=display, **summary)
        return result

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
                parameters=provider_schema(e["schema"]),
                strict=False,
            )
            for n, e in self.entries.items()
            if self.visible(r, n) and (not staged or n in visible)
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
        purposes = [name for name in self.upload_purposes() if self.visible(r, name)]
        if purposes:
            tools.append(dict(type="function", name="request_files",
                              description="Pause for a user-selected file upload and return a server-only handle.",
                              parameters=dict(type="object", properties=dict(purpose=dict(type="string",
                              enum=[PROVIDER_NAMES.get(name, name) for name in purposes])), required=["purpose"])))
        if staged:
            areas = {
                key: [PROVIDER_NAMES.get(name, name) for name in names if self.visible(r, name)]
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

    def visible(self, r, name):
        entry = self.entries.get(name)
        if entry is None or (entry["role"] == "admin" and not r["admin"]):
            return False
        # Without a project, the caller can browse or create one. The
        # project response supplies the effective actions once scoped.
        action = entry.get("action")
        return not action or action in self.actions(r, entry)

    def actions(self, r, entry):
        from backend.api.v2.access import allowed_actions

        if "{project_id}" in entry["path"] and "access" in r:
            return r["access"]["actions"]
        return allowed_actions("admin" if r["admin"] else "team")

    def permission_detail(self, r, name):
        entry = self.entries[name]
        role = r.get("access", {}).get("role", "admin" if r["admin"] else "team")
        action = "admin" if entry["role"] == "admin" else entry.get("action")
        return f"{ROLE_NAMES[role]} 권한으로는 {entry['title']} 작업을 할 수 없습니다. {ACTION_NAMES.get(action, '추가')} 권한이 필요합니다."

    async def refresh_access(self, r):
        if r.get("project") and not r.get("project_deleted"):
            response = await r["client"].get(f"/api/v2/projects/{quote(r['project'], safe='')}")
            if not response.is_success:
                reject(response.status_code)
            r["access"] = response.json()["access"]

    def provider_context(self, r):
        ctx = {key: r[key] for key in ("message", "project", "handles", "history")}
        if "access" in r:
            ctx["access"] = r["access"]
        return ctx

    async def sensitive_target(self, r, name, target):
        base = f"/api/v2/projects/{quote(r['project'], safe='')}"
        if name in {"set_access", "assign_role"}:
            params = {"preview": target["mode"]} if name == "set_access" else {}
            response = await r["client"].get(base + "/access", params=params)
            if not response.is_success:
                reject(response.status_code)
            snapshot = response.json()
            users = {user["userId"]: user for user in snapshot["users"]}
            if name == "assign_role":
                user = users.get(target["userId"])
                if not user:
                    reject(404)
                return {"username": user["username"], "previousRole": user["role"],
                        "nextRole": ("admin" if user["role"] == "admin" else target["role"]
                                     or ("team" if snapshot["mode"] == "team" else None))}
            if sorted(target["losingAccess"]) != snapshot["losingAccess"]:
                reject(409, "접근 권한을 잃는 사용자를 다시 확인하십시오.")
            gained = [user["username"] for user in users.values()
                      if user["role"] is None and target["mode"] == "team"]
            return {
                "losingUsers": sorted(users[uid]["username"] for uid in snapshot["losingAccess"]),
                "gainingUsers": sorted(gained),
            }
        if name == "configure":
            response = await r["client"].get(base + "/decision-webhook")
            if not response.is_success:
                reject(response.status_code)
            previous = response.json()["url"]
            if target["url"] and not previous:
                reject(409, "먼저 관리자 화면에서 통보 주소와 서명 키를 설정하십시오.")
            return {"previousUrl": previous}
        return {}

    def upload_purposes(self):
        return tuple(name for name, entry in self.entries.items() if "handle" in entry["schema"]["properties"])

    async def action(self, r, name, args):
        name = ROUTE_NAMES.get(name, name)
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
            await self.refresh_access(r)
            if not self.visible(r, purpose):
                reject(403, self.permission_detail(r, purpose))
            handles = await self.pause(r,"files","사용할 사진을 첨부하십시오.",purpose=purpose)
            r["history"].append(dict(tool=name,result=handles))
            return handles
        if name not in self.entries or not isinstance(args, dict):
            reject(422)
        op = self.entries[name]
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
            # Use the same resolved values for the human-only preview and the route invocation.
            target = approval_target(name, resolve_aliases(r, args))
            project_args = {"project_id": args["project_id"]} if "project_id" in args else None
            preview = await self.invoke(r, "get_project", project_args) if project_args else {}
            revision = r["revision"] if project_args else None
            if project_args and r.get("project_name"):
                target["projectName"] = r["project_name"]
            if name == "set_gpu_settings":
                target["scope"] = "설치 서버 전체"
                target["current"] = await self.invoke(r, "get_gpu_settings", {})
            sensitive = await self.sensitive_target(r, name, target) if project_args else {}
            target.update(sensitive)
            digest = hashlib.sha256(
                json.dumps([r["id"], name, args, revision, target], sort_keys=True).encode()
            ).hexdigest()
            approved = await self.pause(
                r,
                "approval",
                self.entries[name]["title"] + " 작업을 승인하시겠습니까?",
                target=target,
                tool=name,
                projectPhotoCount=preview.get("photoCount"),
                projectModelCount=preview.get("modelCount"),
                recoverable=False if name.startswith("delete") else None,
                digest=digest,
            )
            if not approved or r.pop("grant", None) != (approved, digest):
                reject(403)
            if project_args:
                await self.invoke(r, "get_project", project_args)
                if not self.visible(r, name):
                    reject(403, self.permission_detail(r, name))
                if (r["revision"] != revision or r.get("project_name") != target.get("projectName")
                        or await self.sensitive_target(r, name, target) != sensitive):
                    reject(412)
            if name == "set_gpu_settings":
                if await self.invoke(r, "get_gpu_settings", {}) != target["current"]:
                    reject(412)
            r["approved_revision"] = revision
            if name == "configure":
                r["approved_previous_url"] = target["previousUrl"]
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

    async def loop(self, r):
        try:
            async with asyncio.timeout(r["cfg"]["seconds"]):
                if getattr(r["provider"], "subscription", False):
                    await self.refresh_access(r)
                    await r["provider"].run(self, r)
                    return
                if r["project"]:
                    project = await self.step(
                        r, "get_project", {"project_id": r["project"]}
                    )
                    await self.step(
                        r, "list_photos", {"project_id": r["project"], "limit": 1}
                    )
                    if project.get("latestModelId"):
                        await self.step(
                            r,
                            "model_results",
                            {
                                "project_id": r["project"],
                                "model_id": project["latestModelId"],
                            },
                        )
                for _ in range(r["cfg"]["steps"]):
                    if not (await r["client"].get("/api/session/me")).is_success:
                        reject(401)
                    await self.refresh_access(r)
                    ctx = self.provider_context(r)
                    tools = self.tools(r, staged=True)
                    limit = r["cfg"]["tokens"] - r["usage"]
                    if limit <= 0:
                        break
                    (name, args), usage = await r["provider"].turn(ctx, tools, limit)
                    r["usage"] += usage
                    if r["usage"] > r["cfg"]["tokens"]:
                        break
                    if name == "final":
                        r["state"] = "done"
                        self.event(r, "final", args["text"], usage=r["usage"])
                        return
                    if name == "ask_user":
                        answer = await self.pause(r, "question", args["text"])
                        r["history"].append(
                            {"question": args["text"], "answer": answer}
                        )
                        continue
                    if isinstance(r["provider"], OpenAIProvider) and name not in {tool["name"] for tool in tools}:
                        route_name = ROUTE_NAMES.get(name, name)
                        if route_name not in self.entries:
                            reject(403)
                        if not self.visible(r, route_name):
                            await self.step(r, route_name, args)
                        r["history"].append(dict(tool=name, result={
                            "code": "select_tool_area", "area": TOOL_AREA[route_name],
                        }))
                        continue
                    await self.action(r, name, args)
                r["state"] = "budget"
                self.event(r, "final", "관리자가 설정한 실행 한도에 도달했습니다.")
        except asyncio.CancelledError:
            r["state"] = "cancelled"
            self.event(
                r,
                "final",
                "도우미 실행을 중단했습니다. 이미 접수한 작업은 작업 화면에서 확인하십시오.",
            )
        except (TimeoutError, BudgetExceeded):
            r["state"] = "budget"
            self.event(r, "final", "관리자가 설정한 실행 한도에 도달했습니다.")
        except Exception as exc:
            r["state"] = "failed"
            status = getattr(exc, "status_code", None)
            self.event(
                r,
                "error",
                exc.detail if isinstance(exc, HTTPException) and exc.detail != "현재 요청을 수행할 수 없습니다."
                else "이 작업에 필요한 권한이 없거나 승인이 거부되었습니다." if status == 403
                else "요청을 수행할 수 없어 중단했습니다.",
                status=status,
            )
        finally:
            await r["client"].aclose()
            self.tasks.pop(r["id"], None)
            with self.db() as db:
                db.execute(
                    "DELETE FROM uploads WHERE run_id=? OR expires<=?",
                    (r["id"], time.time()),
                )
                db.commit()

    async def step(self, r, name, args):
        try:
            result = await self.invoke(r, name, dict(args))
        except BaseException as exc:
            self.event(
                r,
                "result",
                self.entries[name]["title"] + " 작업을 마치지 못했습니다.",
                operationId=self.entries[name]["id"],
                status=getattr(exc, "status_code", None),
                actor=r["actor"],
                usage=r["usage"],
            )
            raise
        record = dict(tool=PROVIDER_NAMES.get(name, name), result=result)
        if name in {"get_job", "inspection_status"} and r["history"] and r["history"][-1].get("tool") == name:
            r["history"][-1] = record
        else:
            r["history"].append(record)
        return result

    async def pause(self, r, state, text, **kw):
        r["state"] = state
        r["wait"] = asyncio.get_running_loop().create_future()
        self.event(r, state, text, requestId=uuid4().hex, **kw)
        r["pending_event"] = r["last"]
        result = await r["wait"]
        r["state"] = "running"
        return result
