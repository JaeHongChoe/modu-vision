"""Configure immutable pretrained readers. Calibration uses accepted reference transcriptions."""

import hashlib
import json
import os
import shutil
import tempfile
import uuid
import zipfile
from collections.abc import Callable
from contextvars import ContextVar
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, Request
from fastapi.responses import FileResponse
from .one_press import Receipt
from pydantic import BaseModel, ConfigDict, Field
from starlette.background import BackgroundTask

from backend.assistant.catalogue import policy
from backend.engine import model_files
from . import routes, store
from .display_names import model_number, model_reference
from .errors import ApiV2Error
from .response_models import OCRReading, json_response

router = APIRouter()
ENGINE = "korean_PP-OCRv5_mobile_rec"


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class TextRule(Strict):
    expected: str | None = Field(None, min_length=1, max_length=256)
    allowed: str | None = Field(None, min_length=1, max_length=512)
    length: int | None = Field(None, ge=1, le=256)
    pattern: str | None = Field(None, min_length=1, max_length=256)
    checksum: Literal["luhn"] | None = None


class ReadingRegion(Strict):
    box: tuple[int, int, int, int] | None = None
    rule: TextRule = Field(default_factory=TextRule)


class CalibrationPhoto(Strict):
    photoId: str
    texts: list[str] = Field(min_length=1, max_length=64)


class Reader(Strict):
    referencePhotoId: str
    detector: Literal["mobile", "server"] = "mobile"
    recognizer: Literal["mobile", "server"] = "mobile"
    enhanced: bool = True
    automatic: bool = False
    regions: list[ReadingRegion] = Field(min_length=1, max_length=64)
    transcriptModelId: str | None = None
    calibration: list[CalibrationPhoto] = Field(default_factory=list, max_length=256)


class ReaderRegion(ReadingRegion):
    threshold: float | None


class ReaderCalibration(BaseModel):
    fit: int
    audit: int
    candidate: float | None
    minimum: float
    correctlyReadViolations: int
    requiredAuditPasses: int
    auditPassed: int
    auditWrong: int
    enabled: bool


class ReaderResponse(Receipt):
    model_config = ConfigDict(extra="allow")
    modelId: str
    policyVersion: int
    detector: Literal["mobile", "server"]
    recognizer: Literal["mobile", "server"]
    provider: str
    enhanced: bool
    automatic: bool
    referencePhotoId: str
    size: tuple[int, int]
    regions: list[ReaderRegion]
    threshold: float | None
    calibration: list[ReaderCalibration] | None = None
    calibrationPhotos: list[str] | None = None
    parent: str | None = None
    metrics: dict | None = None
    splitDigest: str | None = None


class OCRModelResults(ReaderResponse):
    modelDisplayName: str | None = None
    task: Literal["text_reading"]
    trainingOptions: dict | None = None
    splitCounts: dict[str, int] | None = None
    deletedAt: str | None = None
    cleanupPending: bool = False


class TranscriptResponse(BaseModel):
    revision: int
    draft: list[str] | None
    accepted: list[str] | None
    trainingTexts: list[str] | None = None


class OCRProposals(BaseModel):
    photoId: str
    proposals: list[OCRReading]
    processingError: str | None


def provider():
    return os.environ.get("MODU_OCR_PROVIDER", "CPUExecutionProvider")


def assets():
    path = os.environ.get("MODU_OCR_WEIGHTS")
    if not path:
        raise ApiV2Error(409, "ocr_engine_unavailable", "문자 읽기 모델을 설치하십시오.")
    return Path(path)


def read(project, model):
    return model_files.settings(Path(project["models_dir"]) / model / "recipe.json")


def installed_pair(detector, recognizer):
    from backend.engine.ocr_runtime import files

    return bool(os.getenv("MODU_OCR_WEIGHTS") and all(
        (assets() / name).is_file() for name in files(detector, recognizer)
    ))


def training_engine():
    python = os.getenv("MODU_OCR_TRAIN_PYTHON")
    return python if python and Path(python).is_file() else None


def catalogue():
    models = []
    for rec, model, use in [
        ("mobile", ENGINE, "한글·영문·숫자"),
        ("server", "PP-OCRv5_server_rec", "영문·중문·일문·숫자"),
    ]:
        choices = {det: installed_pair(det, rec) for det in ("mobile", "server")}
        models.append(
            dict(
                id=model,
                engine="PaddleOCR",
                model=model,
                engineAvailable=any(choices.values()),
                trainable=rec == "mobile" and bool(training_engine()),
                typicalUse=use,
                pretrainedAvailable=any(choices.values()),
                pretrainedChoices=[True],
                ranges={"epochs": [1, 30]} if rec == "mobile" else {},
                warmStart=rec == "mobile",
                codeLicence=dict(
                    status="approved",
                    name="Apache-2.0",
                    source="https://github.com/PaddlePaddle/PaddleOCR/blob/main/LICENSE",
                ),
                weightLicence=dict(
                    status="approved",
                    name="Apache-2.0",
                    source=f"https://huggingface.co/PaddlePaddle/{model}_onnx",
                ),
                defaults=dict(recognizer=rec, detector="mobile", enhanced=True),
                detectors=choices,
                augmentationLevels=None,
            )
        )
    return dict(task="text_reading", default=ENGINE, models=models)


@router.post(
    "/projects/{project_id}/ocr/readers",
    status_code=201,
    responses=json_response(ReaderResponse, 201),
    openapi_extra=policy("write", Reader),
)
def create_reader(project_id: str, request: Request, body: Reader):
    project = routes._project(request)
    from . import one_press
    return one_press.project_job(
        request, project, "reader", body.model_dump(mode="json"),
        lambda fields: _new_reader(request, project, body, fields),
        lambda jid, entry: dict(modelId=jid, **read(project, jid)))


def _new_reader(request, project, body, fields):
    from backend.engine import ocr_runtime as engine
    if project["task"] != "text_reading":
        raise ApiV2Error(422, "wrong_task", "문자 읽기 프로젝트를 선택하십시오.")
    if body.transcriptModelId:
        routes.require_model_kind(project, body.transcriptModelId, kind="ocr")
    directory = assets()
    try:
        engine.load(directory, provider(), body.detector, body.recognizer)
    except Exception as exc:
        raise ApiV2Error(
            409, "ocr_engine_unavailable", "문자 읽기 모델 설치를 확인하십시오."
        ) from exc
    state = store.read_state(project)
    reference = routes._photo(project, state, body.referencePhotoId)
    w, h = reference["width"], reference["height"]
    for region in body.regions:
        box = region.box
        if not (
            box is None
            if body.automatic
            else box and 0 <= box[0] < box[2] <= w and 0 <= box[1] < box[3] <= h
        ):
            raise ApiV2Error(
                422, "invalid_region", "참조 사진의 영역 좌표를 확인하십시오."
            )
    recipe = dict(
        policyVersion=3,
        detector=body.detector,
        recognizer=body.recognizer,
        enhanced=body.enhanced,
        provider=provider(),
        referencePhotoId=body.referencePhotoId,
        size=[w, h],
        automatic=body.automatic,
        regions=[r.model_dump() for r in body.regions],
        threshold=None,
    )
    confirmed, seen = [], set()
    evidence = {body.referencePhotoId: reference}
    samples = list(body.calibration)
    if body.transcriptModelId:
        if samples:
            raise ApiV2Error(
                422,
                "invalid_calibration",
                "확정 전사 또는 직접 입력 중 한 가지를 선택하십시오.",
            )
        routes._model(request, project, body.transcriptModelId, kind="ocr")
        previous = read(project, body.transcriptModelId)
        if (
            previous["automatic"] != body.automatic
            or previous["size"] != [w, h]
            or [r["box"] for r in previous["regions"]]
            != [list(r.box) if r.box else None for r in body.regions]
            or (body.automatic and previous.get("detector", "mobile") != body.detector)
        ):
            raise ApiV2Error(
                422, "different_regions", "확정 전사와 같은 판독 영역을 선택하십시오."
            )
        for pid, photo in state["photos"].items():
            texts = (
                photo.get("ocrTranscripts", {})
                .get(body.transcriptModelId, {})
                .get("accepted")
            )
            if texts:
                samples.append(CalibrationPhoto(photoId=pid, texts=texts))
                if len(samples) > 256:
                    raise ApiV2Error(422, "invalid_calibration", "보정 사진은 최대 256장입니다.")
    for sample in samples:
        photo = routes._photo(project, state, sample.photoId)
        evidence[sample.photoId] = photo
        if (
            photo["sha256"] in seen
            or len(sample.texts) != len(body.regions)
            or not all(0 < len(text) <= 256 for text in sample.texts)
        ):
            raise ApiV2Error(
                422,
                "invalid_calibration",
                "고유 사진마다 모든 영역의 정답을 입력하십시오.",
            )
        seen.add(photo["sha256"])
        try:
            with store.photo_path(project, photo).open("rb") as file:
                data = file.read(routes.MAX_FILE_BYTES + 1)
        except OSError as exc:
            raise ApiV2Error(409, "photo_integrity", "보정 사진의 원본을 확인하십시오.") from exc
        if len(data) > routes.MAX_FILE_BYTES or hashlib.sha256(data).hexdigest() != photo["sha256"]:
            raise ApiV2Error(409, "photo_integrity", "보정 사진의 원본을 확인하십시오.")
        result = engine.predict(data, recipe, directory, provider())
        rows = result["readings"]
        if result["reason"] or len(rows) != len(sample.texts):
            rows = [None] * len(sample.texts)
        confirmed.append((photo["sha256"], list(zip(sample.texts, rows))))
    from backend.engine.ocr_calibration import calibrate

    confirmed.sort(key=lambda r: r[0])
    answers = [items for _, items in confirmed]
    recipe["calibration"] = calibrate(recipe["regions"], answers[::2], answers[1::2])
    recipe["calibrationPhotos"] = sorted(seen)
    limits = [r["threshold"] for r in recipe["regions"]]
    recipe["threshold"] = max(limits) if all(t is not None for t in limits) else None
    model = "job_ocr_" + uuid.uuid4().hex
    root = Path(project["models_dir"]) / model
    root.mkdir()
    try:
        (root / "recipe.json").write_text(
            json.dumps(recipe, ensure_ascii=False), encoding="utf-8"
        )
        (root / "model_meta.json").write_text(
            json.dumps(
                dict(
                    recipe=ENGINE
                    if body.recognizer == "mobile"
                    else "PP-OCRv5_server_rec",
                    task="text_reading",
                )
            ),
            encoding="utf-8",
        )
        with store.transaction(project) as fresh:
            routes._check_approval_revision(request, fresh)
            if any(
                (current := fresh["photos"].get(pid)) is None
                or current["sha256"] != original["sha256"]
                or (body.transcriptModelId and
                    current.get("ocrTranscripts", {}).get(body.transcriptModelId, {}).get("accepted") !=
                    original.get("ocrTranscripts", {}).get(body.transcriptModelId, {}).get("accepted"))
                for pid, original in evidence.items()
            ):
                raise ApiV2Error(409, "calibration_changed", "보정 사진과 확정 전사를 다시 확인하십시오.")
            from . import designation, model_binding
            store.add_job(fresh, model, "training", last_state="done", ocr=True, **fields)
            for sample in body.calibration:
                fresh["photos"][sample.photoId].setdefault("ocrTranscripts", {})[model] = dict(
                    revision=1, draft=sample.texts, accepted=None, trainingTexts=sample.texts
                )
            designate = not fresh.get("activeModelId") and designation.can_designate(
                fresh, getattr(request.state, "team_actor", None)
            )
            expected = request.headers.get("x-mv-designate-reader")
            if expected is not None and expected != ("1" if designate else "0"):
                raise ApiV2Error(412, "revision_changed", "운영 리더 지정 상태나 지정 권한이 바뀌어 리더를 만들지 않았습니다.")
            if designate:
                designation.record_designation(project, fresh, request, model, origin="reader",
                                               files=model_binding.identity(project, model))
    except BaseException:
        shutil.rmtree(root)
        raise
    return dict(modelId=model, **recipe)


def prediction(project, model, data, name):
    from backend.engine.ocr_runtime import predict

    recipe = read(project, model)
    if recipe.get("digest"):
        recipe["tuned"] = str(Path(project["models_dir"]) / model / "tuned.onnx")
    result = predict(
        data, recipe, os.getenv("MODU_OCR_WEIGHTS", ""), recipe["provider"]
    )
    return dict(modelId=model, name=name, **result)


def _readme(project, model, files):

    roles = {"recipe.json": "읽을 위치와 판정 규칙", "predict.py": "사진 한 장을 읽는 예제",
             "tuned.onnx": "이 프로젝트 사진으로 조정한 인식 그래프", "Apache-2.0.txt": "Apache-2.0 이용 허락 전문",
             "requirements.txt": "필요한 Python 패키지", "README.txt": "이 안내"}
    width = max(map(len, files))
    return "\n".join([
        "문자 읽기 모델 묶음 사용 안내", "",
        f"모델: {model_reference(project, model)}", f"모델 번호: {model_number(model)}", "검사 유형: 문자 읽기", "",
        "이 묶음은 서버 없이 같은 읽기 위치와 판정 규칙으로 사진의 문자를 읽기 위한 것입니다.",
        "서버의 결정 기록과 사람 확인 절차는 들어 있지 않습니다.", "",
        "1. 준비", "   python -m pip install -r requirements.txt", "",
        "2. 읽기", "   python predict.py photo.jpg", "   결과는 한 줄의 JSON으로 표준 출력에 나옵니다.", "",
        "3. 결과 읽기",
        "   readings는 위치별로 읽은 글자와 confidence입니다.",
        "   verdict는 NG(불량), REVIEW(사람이 확인해야 함) 중 하나이며, reason에 까닭이 있습니다.",
        "   이번 버전의 묶음은 합격을 내지 않습니다. 모든 위치가 맞아도 verdict는 REVIEW입니다.",
        "   합격 후보의 reason은 automatic_pass_not_offered입니다.", "",
        "4. 들어 있는 파일",
        *(f"   {name.ljust(width)}  {roles.get(name, 'PP-OCRv5 검출·인식 모델 파일')}" for name in sorted(set(files))), "",
        "5. 이용 조건",
        "   PaddlePaddle PP-OCRv5 검출·인식 모델은 Apache-2.0입니다. Apache-2.0.txt를 확인하십시오.", "",
    ])


def package(project, model):
    from backend.engine import ocr_runtime

    directory = assets()
    try:
        recipe = read(project, model)
        recipe["suspendOK"] = True
        recipe["manifestDigest"] = store.job_entry(project, model).get("manifestDigest")
        det, rec = recipe.get("detector", "mobile"), recipe.get("recognizer", "mobile")
        tuned = (
            Path(project["models_dir"]) / model / "tuned.onnx"
            if recipe.get("digest")
            else None
        )
        ocr_runtime.load(
            directory, "CPUExecutionProvider", det, rec, tuned, recipe.get("digest")
        )
    except Exception as exc:
        raise ApiV2Error(
            409, "ocr_engine_unavailable", "문자 읽기 모델 설치를 확인하십시오."
        ) from exc
    with tempfile.NamedTemporaryFile(suffix=".zip", delete=False) as tmp:
        path = Path(tmp.name)
    try:
        with zipfile.ZipFile(path, "w") as archive:
            for name in ocr_runtime.files(det, rec):
                archive.write(directory / name, name)
            if tuned:
                from .package_privacy import write_graph
                if digest := write_graph(archive, tuned, "tuned.onnx"):
                    recipe["digest"] = digest
            archive.writestr("recipe.json", json.dumps(recipe, ensure_ascii=False))
            archive.write(ocr_runtime.__file__, "predict.py")
            archive.write(
                Path(__file__).resolve().parents[3]
                / "third_party/label-studio/LICENSE",
                "Apache-2.0.txt",
            )
            archive.writestr("README.txt", _readme(project, model, archive.namelist() + ["README.txt", "requirements.txt"]))
            archive.writestr(
                "requirements.txt",
                "onnxruntime\nnumpy\nPillow\nopencv-python-headless\nPyYAML\n",
            )
        return FileResponse(
            path,
            media_type="application/zip",
            filename=f"model-{model_number(model)}.zip",
            background=BackgroundTask(path.unlink, missing_ok=True),
        )
    except BaseException:
        path.unlink(missing_ok=True)
        raise


@router.get(
    "/projects/{project_id}/photos/{photo_id}/ocr-proposals",
    responses=json_response(OCRProposals),
    openapi_extra=policy("read"),
)
def propose(
    project_id: str,
    photo_id: str,
    request: Request,
    detector: Literal["mobile", "server"] = "mobile",
    recognizer: Literal["mobile", "server"] = "mobile",
):
    from backend.engine import ocr_runtime

    project = routes._project(request)
    if project["task"] != "text_reading":
        raise ApiV2Error(422, "wrong_task", "문자 읽기 프로젝트를 선택하십시오.")
    photo = routes._photo(project, store.read_state(project), photo_id)
    result = ocr_runtime.predict(
        store.photo_path(project, photo).read_bytes(),
        {
            "automatic": True,
            "regions": [],
            "enhanced": True,
            "detector": detector,
            "recognizer": recognizer,
        },
        assets(),
        provider(),
    )
    return dict(
        photoId=photo_id,
        proposals=result["readings"],
        processingError=result.get("processingError"),
    )


class Transcription(Strict):
    texts: list[str] = Field(min_length=1, max_length=64)
    revision: int = Field(ge=0)


class Accept(Strict):
    revision: int = Field(gt=0)


def transcript_context(request, project, model_id, state, photo_id):
    if project["task"] != "text_reading":
        raise ApiV2Error(422, "wrong_task", "문자 읽기 프로젝트를 선택하십시오.")
    routes._model(request, project, model_id, kind="ocr")
    photo = routes._photo(project, state, photo_id)
    return photo.setdefault("ocrTranscripts", {})


TRANSCRIPT = "/projects/{project_id}/models/{model_id}/photos/{photo_id}/transcript"

# A local approval can pin the exact draft in addition to the public revision check.
check_before_accept: ContextVar[Callable[[str, str, str, dict], None] | None] = ContextVar(
    "check_before_accept", default=None
)


@router.get(TRANSCRIPT, responses=json_response(TranscriptResponse), openapi_extra=policy("read"))
def transcript(project_id: str, model_id: str, photo_id: str, request: Request):
    project = routes._project(request)
    records = transcript_context(
        request, project, model_id, store.read_state(project), photo_id
    )
    return records.get(model_id, dict(revision=0, draft=None, accepted=None))


@router.put(TRANSCRIPT, responses=json_response(TranscriptResponse), openapi_extra=policy("write", Transcription))
def correct(
    project_id: str, model_id: str, photo_id: str, request: Request, body: Transcription
):
    project = routes._project(request)
    with store.transaction(project) as state:
        records = transcript_context(request, project, model_id, state, photo_id)
        record = records.setdefault(
            model_id, dict(revision=0, draft=None, accepted=None)
        )
        if record["revision"] != body.revision:
            raise ApiV2Error(409, "revision_conflict", "최신 전사를 다시 여십시오.")
        if len(body.texts) != len(read(project, model_id)["regions"]) or not all(
            0 < len(t) <= 256 for t in body.texts
        ):
            raise ApiV2Error(
                422, "invalid_transcript", "각 영역의 전사를 입력하십시오."
            )
        record.update(revision=body.revision + 1, draft=body.texts)
        return dict(record)


@router.post(TRANSCRIPT + "/accept", responses=json_response(TranscriptResponse), openapi_extra=policy("write", Accept))
def accept(
    project_id: str, model_id: str, photo_id: str, request: Request, body: Accept
):
    project = routes._project(request)
    with store.transaction(project) as state:
        records = transcript_context(request, project, model_id, state, photo_id)
        record = records.get(model_id)
        if not record or record["revision"] != body.revision or record["draft"] is None:
            raise ApiV2Error(
                409, "revision_conflict", "확정할 전사를 다시 확인하십시오."
            )
        if check := check_before_accept.get():
            check(project_id, model_id, photo_id, record)
        record.update(revision=body.revision + 1, accepted=record["draft"], draft=None)
        return dict(record)
