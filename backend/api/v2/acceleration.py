"""Accelerated inspection runtimes (TensorRT, OpenVINO): a measurement of speed and of differing answers.

**No verdict comes from an accelerated runtime in this version.** The reference runtime judges folder inspections,
watched folders, line requests and single photos. What is here measures, for one model on this server, how much faster
the other runtime is and where its answers differ, and keeps the reports.

The measurement runs every evaluation photo of the model (held-out test photos, otherwise validation photos) through
both runtimes with the operating criterion of that moment and compares the photo verdicts. For up to ``FIRST_ANSWERS``
photos, defects first, the first answers of newly opened sessions are compared as well, because that is what a line
request gets. The outcome is ``refused`` when any photo becomes more lenient (불합격 → 재검 or 합격, 재검 → 합격, or the
model alone would now pass), when its defect score moves toward a pass by more than the tolerance, when either runtime
fails a photo, when fewer than 90 % of evaluation photos can be compared, or when any run of the pass escaped to
another runtime. ``passed`` means that these photos showed none of this. It is not a permission: how far an answer may
move on photos nobody compared is not known.

An approval that an earlier version wrote next to the graph (``acceleration.json``) is shown with the reason why it is
not applied, and can be removed.
"""
from collections import Counter
from contextlib import closing
from datetime import datetime, timezone
from functools import lru_cache
import hashlib
import io
import json
import logging
import math
import sqlite3
import statistics
import threading
import time
import uuid
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, Request
from .one_press import Receipt
from pydantic import BaseModel

from backend.assistant.catalogue import policy
from backend.engine import inspection_session as runtime_session, model_files
from . import access, inspection, model_manifests, read_form, routes, store
from .errors import ApiV2Error, not_found

router = APIRouter(prefix="/projects/{project_id}/models/{model_id}/acceleration")
Runtime = Literal["tensorrt", "openvino"]
SUPPORTED_TASKS = ("classification", "detection", "segmentation", "anomaly")
CRITERION_KEYS = ("review_threshold", "normal_label", "normal_aliases", "missRateTarget", "targetReviewShare",
                  "directionEnabled", "inspectionRegion", "normalRevision", "autoOkOverride", "autoPassException")
TOLERANCE = 0.001
MIN_COVERAGE = 0.9
EXAMPLES = 30
FIRST_ANSWERS = 100  # photos, defects first, that are also judged with new sessions
NOT_APPLIED = "measurement_only"  # why an approval of an earlier version decides nothing
SEVERITY = {"NG": 2, "REVIEW": 1, "OK": 0}
_lock = threading.Lock()
_running = {}
log = logging.getLogger(__name__)
access.ROUTES.update(acceleration_status="read", acceleration_check="read", start_acceleration_check="operate",
                     cancel_acceleration_check="operate", set_acceleration="manage")
# The assistant may read the reports; starting, cancelling and removing stay with the people on the screen.
from backend.assistant import route_policy  # noqa: E402
route_policy.EXCLUSIONS.update(
    start_acceleration_check="동등성 확인은 서버의 처리 장치를 오래 쓰므로 작업자가 화면에서 직접 시작합니다.",
    cancel_acceleration_check="진행 중인 동등성 확인은 작업자가 화면에서 직접 취소합니다.",
    set_acceleration="이전 버전에서 남은 가속 실행 적용 기록은 프로젝트 담당자가 화면에서 직접 지웁니다.",
)


# ---------------------------------------------------------------- response models

class Device(BaseModel):
    """The processor a runtime uses. The GPU's hardware identifier stays in the applied record."""
    kind: Literal["cpu", "gpu"]
    name: str | None = None
    cores: int | None = None
    index: int | None = None


class RuntimeOption(BaseModel):
    id: Runtime
    available: bool
    reason: str | None = None
    device: Device


class CheckCounts(BaseModel):
    compared: int = 0
    same: int = 0
    stricter: int = 0
    lenient: int = 0
    modelLenient: int = 0
    labelChanged: int = 0
    regionCountChanged: int = 0
    referenceFailed: int = 0
    acceleratedFailed: int = 0
    scoreShiftExceeded: int = 0


class CheckExample(BaseModel):
    photoId: str
    name: str | None = None
    truth: str | None = None
    kind: str
    referenceVerdict: str | None = None
    acceleratedVerdict: str | None = None
    referenceScore: float | None = None
    acceleratedScore: float | None = None
    referenceLabel: str | None = None
    acceleratedLabel: str | None = None


class Timing(BaseModel):
    medianMs: float | None = None
    p95Ms: float | None = None
    inferenceMs: float | None = None
    prepareMs: float | None = None


class CheckReport(Receipt):
    id: str
    modelId: str
    runtime: Runtime
    state: Literal["running", "passed", "refused", "failed", "cancelled"]
    startedAt: str
    finishedAt: str | None = None
    requestedBy: str
    split: str | None = None
    total: int = 0
    done: int = 0
    unavailable: int = 0
    reasons: list[str] = []
    counts: CheckCounts = CheckCounts()
    maxPassShift: float | None = None
    maxAbsShift: float | None = None
    tolerance: float = TOLERANCE
    examples: list[CheckExample] = []
    reference: Timing = Timing()
    accelerated: Timing = Timing()
    speedup: float | None = None
    referenceRuntime: str
    referenceDevice: Device
    device: Device
    versions: dict[str, str]
    photoSize: list[int] | None = None
    comparisonMode: Literal["sorting", "classification", "anomaly", "detection", "segmentation", "patch"] | None = None
    threshold: float | None = None
    defectThreshold: float | None = None
    error: str | None = None
    current: bool = False


class EarlierApproval(BaseModel):
    """An approval an earlier version gave. It decides nothing: ``reason`` says why."""
    runtime: str
    checkId: str | None = None
    appliedAt: str | None = None
    appliedBy: str | None = None
    reason: str = NOT_APPLIED


class AccelerationEvent(BaseModel):
    at: str
    actor: str
    action: Literal["applied", "released"]
    runtime: Runtime | None
    checkId: str | None = None
    stricter: int | None = None


class InspectionDevice(BaseModel):
    device: str
    reason: str | None = None
    message: str
    fix: str | None = None
    gpuName: str | None = None
    since: str | None = None
    checkedAt: str | None = None


class RuntimeInstall(BaseModel):
    """How a server administrator installs a missing runtime: terms first, then the exact commands."""
    id: Runtime
    installed: bool
    licence: str
    licenceUrl: str
    acceptanceRequired: bool
    commands: list[str] = []
    blockedReason: str | None = None


# Optional accelerated runtimes are never bundled; deploy/install-runtime fetches them with their terms shown.
RUNTIME_TERMS = {
    "tensorrt": ("NVIDIA TensorRT 소프트웨어 사용권 계약(독점, 재배포 제한)",
                 "https://docs.nvidia.com/deeplearning/tensorrt/latest/reference/sla.html", True),
    "openvino": ("ONNX Runtime MIT, Intel OpenVINO Apache-2.0",
                 "https://github.com/intel/onnxruntime/blob/main/LICENSE", False),
}


def install_guide(*, can_manage=True):
    root = Path(__file__).resolve().parents[3]
    gpu = runtime_session.gpu_index() is not None
    guide = []
    for name in runtime_session.RUNTIMES:
        reason = runtime_session.availability(name)
        licence, url, accept = RUNTIME_TERMS[name]
        blocked = None
        if name == "tensorrt" and not gpu:
            blocked = "gpu_inspection_required"
        elif name == "openvino" and gpu:
            blocked = "gpu_inspection_active"
        elif name == "openvino" and "onnxruntime-gpu" in runtime_session.versions():
            # The installer checks the installed distribution, even after a CPU fallback.
            blocked = "gpu_runtime_installed"
        commands = [] if not can_manage or reason != "not_installed" or blocked else [
            f"cd {root}", f"deploy/install-runtime {name}", "deploy/teamctl restart"]
        guide.append(dict(id=name, installed=reason != "not_installed", licence=licence, licenceUrl=url,
                          acceptanceRequired=accept, commands=commands, blockedReason=blocked))
    return guide


def shown_device(device):
    """A page names the threads that the service may use. The record of a check keeps the processors of the machine,
    which tell one machine from another and are compared later."""
    from .model_timing import usable_cores
    return dict(device, cores=usable_cores()) if device["kind"] == "cpu" else device


def inspection_device_view():
    from backend import inspection_device

    if fallback := inspection_device.fallback():
        return dict(device="cpu", **fallback)
    record = inspection_device.read()
    if record and record.get("device") != runtime_session.reference_name():
        record = None  # written by another start; the running server's setting wins
    if record is None:
        name = runtime_session.reference_name()
        return dict(device=name, message="검사 판정은 " + ("CPU" if name == "cpu" else name) + "에서 실행합니다.")
    return {k: record.get(k) for k in ("device", "reason", "message", "fix", "gpuName", "checkedAt")}


class SessionReuse(BaseModel):
    """Whether an inspection keeps one session for many photos (``reused``) or opens one for each photo.

    ``not_shown``: the construction of the model does not show that an answer is independent of the photos before.
    ``insufficient``: the check compared no defect photo or no good photo, or a photo it used has changed since."""
    state: Literal["reused", "differs", "not_shown", "insufficient", "unchecked", "checking", "always_fresh"]
    refused: list[str] = []
    """Operators that are not known to be free of state; ``graph`` or ``engine`` when it is not about an operator."""
    photos: int = 0
    defects: int = 0
    goods: int = 0
    differing: int = 0
    checkedAt: str | None = None


class AccelerationView(BaseModel):
    modelId: str
    task: str
    operating: bool
    supported: bool
    unsupportedReason: str | None = None
    evaluationPhotos: int
    split: str | None = None
    referenceRuntime: str
    referenceDevice: Device
    runtimes: list[RuntimeOption]
    earlierApproval: EarlierApproval | None = None
    running: CheckReport | None = None
    checks: list[CheckReport] = []
    events: list[AccelerationEvent] = []
    inspection: InspectionDevice | None = None
    install: list[RuntimeInstall] = []
    sessionReuse: SessionReuse | None = None


class CheckRequest(BaseModel):
    runtime: Runtime


class ApplyRequest(BaseModel):
    """``runtime`` null removes the approval of an earlier version. A runtime is refused in this version."""
    runtime: Runtime | None
    checkId: str | None = None
    expectedRuntime: str | None = None
    expectedCheckId: str | None = None


# ---------------------------------------------------------------- persistence

def _db(project):
    db = read_form.connect(store.v2_dir(project) / "acceleration.sqlite")
    db.execute("CREATE TABLE IF NOT EXISTS checks(id TEXT PRIMARY KEY, model TEXT, started REAL, body TEXT)")
    db.execute("CREATE TABLE IF NOT EXISTS events(at REAL, model TEXT, body TEXT)")
    if not db.execute("SELECT 1 FROM sqlite_master WHERE name='checks_deleted'").fetchone():
        # Every change of a check gives the store a new random revision in its own transaction, whoever writes it
        # (_check_problem). Random, so that a store put back from a backup never repeats one.
        with db:
            db.execute("CREATE TABLE IF NOT EXISTS checks_revision(n INTEGER NOT NULL)")
            db.execute("INSERT INTO checks_revision SELECT random() WHERE NOT EXISTS(SELECT 1 FROM checks_revision)")
            for event in ("insert", "update", "delete"):
                db.execute(f"""CREATE TRIGGER IF NOT EXISTS checks_{event}{'' if event == 'insert' else 'd'}
                    AFTER {event} ON checks BEGIN UPDATE checks_revision SET n=random(); END""")
    return closing(db)


def _save(project, report):
    with _db(project) as db:
        db.execute("INSERT OR REPLACE INTO checks VALUES(?,?,?,?)",
                   (report["id"], report["modelId"], time.time(), json.dumps(report, ensure_ascii=False)))
        db.commit()


def _checks(project, model_id, limit=10):
    with _db(project) as db:
        rows = db.execute("SELECT body FROM checks WHERE model=? ORDER BY started DESC LIMIT ?", (model_id, limit))
        reports = [json.loads(row[0]) for row in rows]
    for report in reports:
        if report["state"] == "running" and report["id"] not in _running:
            report.update(state="failed", error="server_restarted")
    return reports


def _check(project, model_id, check_id):
    active = _running.get(check_id)
    if active and active["project"] == project["id"] and active["report"]["modelId"] == model_id:
        # Publish the final outcome only after it is durable.
        return dict(active["report"], state="running")
    with _db(project) as db:
        row = db.execute("SELECT body FROM checks WHERE id=? AND model=?", (check_id, model_id)).fetchone()
    if not row:
        raise not_found("동등성 확인")
    report = json.loads(row[0])
    if report["state"] == "running":
        report.update(state="failed", error="server_restarted")
    return report


def _event(project, model_id, actor, action, runtime, check_id, **facts):
    body = dict(at=_now(), actor=actor, action=action, runtime=runtime, checkId=check_id, **facts)
    with _db(project) as db:
        db.execute("INSERT INTO events VALUES(?,?,?)", (time.time(), model_id, json.dumps(body, ensure_ascii=False)))
        db.commit()


def _events(project, model_id):
    with _db(project) as db:
        rows = db.execute("SELECT body FROM events WHERE model=? ORDER BY at DESC LIMIT 20", (model_id,))
        return [json.loads(row[0]) for row in rows]


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


# ---------------------------------------------------------------- what binds a check and an applied runtime

def _catalog(project):
    return store.v2_dir(project) / "catalog.sqlite"


def criterion_digest(state, model_id=None):
    """Bind the gate and input the runtime actually saw, including this model's calibration and rollbacks."""
    keys = {key: state.get(key) for key in CRITERION_KEYS}
    # Earlier versions could count two failures as a match or miss a changed sorting label under a review hold.
    keys["equivalenceVersion"] = 3
    keys["explicit_roles"] = store.explicit_roles(state)
    keys["calibration"] = (state.get("calibrations") or {}).get(model_id)
    keys["calibrationRevision"] = next((item.get("id") for item in reversed(state.get("calibrationHistory") or [])
                                        if item.get("modelId") == model_id), None)
    keys.update({key: value for key, value in state.items()
                 if "threshold" in key.lower() and key not in ("driftThresholds",) and key not in keys})
    return hashlib.sha256(json.dumps(keys, sort_keys=True, default=str).encode()).hexdigest()


_criteria = {}  # (catalog, model) -> (the stored record, its digest)


@lru_cache(maxsize=256)
def _checked_runtime(path, model_id, runtime, check_id, revision, running):
    """Inspect later evidence in write order, including checks outside the ten shown on screen."""
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=5)) as db:
        rows = db.execute("""
            SELECT id, json_extract(body, '$.state') FROM checks
            WHERE model=? AND json_extract(body, '$.runtime')=?
              AND (id=? OR json_extract(body, '$.state') IN ('refused','failed','running'))
            ORDER BY rowid DESC
        """, (model_id, runtime, check_id))
        if revision is not None and _checks_revision(db) != revision:
            raise sqlite3.OperationalError("the checks changed while they were read")
        superseded = False
        for saved_id, state in rows:
            if saved_id == check_id:
                if state != "passed":
                    return "check_unreadable"
                return "check_superseded" if superseded else None
            if state != "running" or saved_id not in running:
                superseded = True
    return "check_unreadable"


def _checks_revision(db):
    if not db.execute("SELECT 1 FROM sqlite_master WHERE name='checks_deleted'").fetchone():
        return None
    return db.execute("SELECT n FROM checks_revision").fetchone()[0]


def _check_problem(catalog, model_id, runtime, check_id):
    """The answer is kept under the revision stored with the checks, never under the times or size of the file. A
    store of an earlier version has no revision: it is read every time."""
    path = catalog.with_name("acceleration.sqlite")
    running = tuple(_running)
    try:
        with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=5)) as db:
            revision = _checks_revision(db)
        look = _checked_runtime if revision is not None else _checked_runtime.__wrapped__
        return look(path, model_id, runtime, check_id, revision, running)
    except (TypeError, OSError, ValueError, sqlite3.Error):
        return "check_unreadable"


def _criterion_now(catalog, model_id):
    """The project record has no revision of its own, so it is read for every photo. Only its digest is kept, for
    exactly the text it was computed from."""
    key = (str(catalog), model_id)
    with closing(sqlite3.connect(catalog.as_uri() + "?mode=ro", uri=True, timeout=5)) as db:
        body = db.execute("SELECT body FROM meta").fetchone()[0]
    cached = _criteria.get(key)
    if cached and cached[0] == body:
        return cached[1]
    digest = criterion_digest(json.loads(body), model_id)
    _criteria[key] = (body, digest)
    return digest


def _criterion_problem(root, record):
    spec = record.get("criterion") or {}
    try:
        # The install that holds this graph owns its checks. A copied project can retain an
        # absolute path into the old install even while both copies are in service.
        if root.parent.name != "models":
            return "criterion_unreadable"
        catalog = root.parent.parent / "v2" / "catalog.sqlite"
        if _criterion_now(catalog, root.name) != spec.get("digest"):
            return "criterion_changed"
        return _check_problem(catalog, root.name, record["runtime"], record["checkId"])
    except (AttributeError, KeyError, TypeError, OSError, ValueError, sqlite3.Error):
        return "criterion_unreadable"


if _criterion_problem not in runtime_session.validators:
    runtime_session.validators.append(_criterion_problem)


def _graph_files(root):
    """Every file a session can read (an external tensor may have any name), and the recipe the check depends on."""
    names = runtime_session.loaded_names(root)
    if (root / "getitune-input.json").is_file() and not (root / "getitune-input.json").is_symlink():
        names.append("getitune-input.json")
    return {name: runtime_session.sha256(root / name) for name in names if not model_files.linked(root, root / name)}


def package_summary():
    """What the model package records about the server's runtime; informative only, the package checks locally."""
    return dict(serverRuntime=runtime_session.reference_name(), serverCheck=None, localCheckRequired=True,
                tolerance=TOLERANCE)


def package_readme(summary, *, sorting=False):
    """README.txt section for the optional accelerated runtime of the standalone predictor."""
    lines = ["7. 가속 실행 (선택)"]
    if sorting:
        lines.append("   서버에서 분류할 때 쓰는 실행 방식은 ONNX Runtime입니다.")
    else:
        lines.append("   서버는 이 모델을 기준 실행(ONNX Runtime)으로 판정합니다.")
    lines += [
        "   서버의 확인 결과는 이 컴퓨터에 적용되지 않습니다. 가속 실행을 쓰려면 이 컴퓨터에서 직접 확인하십시오.",
        "   (1) 가속 실행 패키지를 설치합니다. 예: python -m pip install onnxruntime-openvino",
        "       설치한 패키지가 requirements.txt의 onnxruntime을 대신하므로 별도 가상 환경을 권장합니다.",
        ("   (2) 여러 종류의 사진 10장 이상을 한 폴더에 모은 뒤 다음을 실행합니다." if sorting else
         "   (2) 불량 사진을 포함한 사진 10장 이상을 한 폴더에 모은 뒤 다음을 실행합니다."),
        "       python predict.py --check openvino 사진폴더",
        ("       모든 사진을 CPU와 가속 실행으로 각각 분류해 비교합니다. 고른 종류가 바뀐 사진," if sorting else
         "       모든 사진을 CPU와 가속 실행으로 각각 판정해 비교합니다. 불합격이 재검이나 합격으로 바뀐 사진,"),
        (f"       확신도가 허용 오차({summary['tolerance']})보다 더 낮아진 사진, 두 실행 중 하나라도 처리하지 못한" if sorting else
         f"       불량 점수가 허용 오차({summary['tolerance']})보다 합격 쪽으로 움직인 사진, 두 실행 중 하나라도 처리하지 못한"),
        "       사진이 한 장이라도 있으면 사용할 수 없으며 종료 코드 1을 돌려줍니다.",
        "       통과하면 runtime-check.json에 그래프, 판정 기준, 실행 프로그램 버전과 장치를 기록합니다.",
        "   (3) python predict.py --runtime openvino photo.jpg",
        "       결과의 runtime이 실제로 쓴 실행 방식입니다. 기록과 그래프·판정 기준·버전·장치가 하나라도 다르거나",
        "       실행에 실패하면 CPU로 판정하고 runtimeFallback에 까닭을 적습니다.",
        "       가속 실행의 결과에는 모델과 관계없이 trial=true와 trialNotice가 붙습니다. 현장 판정으로 쓰지 마십시오.",
        "   TensorRT는 --check tensorrt, --runtime tensorrt로 같은 방법을 씁니다. NVIDIA GPU와 TensorRT 설치가",
        "   필요하며 TensorRT는 NVIDIA 이용 조건을 따릅니다.",
        "",
    ]
    return lines


def fingerprint(project, model_id, runtime):
    root = Path(project["models_dir"]) / model_id
    with store.project_lock(project):
        state = store.metadata(project)[0]
    return dict(files=_graph_files(root), versions=runtime_session.versions(), device=runtime_session.device(runtime),
                criterion=criterion_digest(state, model_id))


# ---------------------------------------------------------------- the equivalence check

def _photos(project, model_id):
    state = model_manifests.model_state(project, model_id)
    photos = state.get("photos") or {}
    for split in ("test", "val"):
        chosen = {pid: p for pid, p in photos.items() if p.get("split") == split}
        if chosen:
            return split, chosen
    return None, {}


def is_defect(project, photo, normal):
    """Whether an evaluation photo shows a defect. None when its label does not say."""
    if project["task"] == "detection":
        return bool(photo["boxes"]) if "boxes" in photo else None
    if project["task"] == "segmentation":
        return bool(photo["defectPixels"]) if "defectPixels" in photo else None
    if not photo.get("label"):
        return None
    return photo["label"] != "good" if project["task"] == "anomaly" else photo["label"] not in normal


def _located(project, photo):
    """``(path, bytes)`` of an evaluation photo, or None when it is not the recorded one any more."""
    digest = photo.get("sha256")
    candidates = []
    if digest:
        try:
            candidates.append(model_manifests.object_path(project, digest))
        except ApiV2Error:
            return None
    try:
        candidates.append(store.photo_path(project, photo))
    except (KeyError, ValueError, ApiV2Error):
        pass
    for path in candidates:
        if path.is_file() and not path.is_symlink():
            data = path.read_bytes()
            if not digest or hashlib.sha256(data).hexdigest() == digest:
                return path, data
    return None


def _read(project, photo):
    found = _located(project, photo)
    return found and found[1]


def _runtime(project, model_id):
    """A fresh runtime object, as the line API builds it; its sessions choose the forced runtime at every run."""
    return inspection.open_runtime(project, model_id)


def _normal(runtime, state):
    from backend.api.routes_evaluation import _evaluation_class_semantics
    from . import verdict
    meta = getattr(runtime, "metadata", None)
    if not isinstance(meta, dict) or not meta.get("classes"):
        return set(store.normal_names(state) or [])
    classes = [str(c) for c in meta["classes"]]
    roles = (_evaluation_class_semantics({**meta, "classes": classes}, "classification") or {}).get("roles")
    return set(verdict.project_normal_classes(classes, state, roles))


def defect_score(result, normal):
    """Higher means further from a pass, on every task; None when the photo was not read."""
    if inspection.failed(result):
        return None
    score = result.get("score")
    if "score" in result:
        return float(score) if type(score) in (int, float) else None
    regions = result.get("boxes", result.get("regions", result.get("candidates")))
    if isinstance(regions, list):
        values = [r.get("confidence") if isinstance(r, dict) else None for r in regions]
        if any(type(v) not in (int, float) or not 0 <= v <= 1 for v in values):
            return None
        return max(values, default=0.0)
    confidence = result.get("confidence")
    if result.get("prediction") is not None and type(confidence) in (int, float) and 0 <= confidence <= 1:
        return 1 - float(confidence) if str(result["prediction"]) in normal else float(confidence)
    return None


def _regions(result):
    regions = result.get("boxes", result.get("regions", result.get("candidates")))
    return len(regions) if isinstance(regions, list) else None


def compare(reference, accelerated, normal, spec):
    """Classify one photo: the kinds that refuse the runtime and the kinds that are only reported, plus the shift."""
    kinds = []
    rs, ac = defect_score(reference, normal), defect_score(accelerated, normal)
    if rs is None or not math.isfinite(rs):
        kinds.append("reference_failed")
        rs = None
    if ac is None or not math.isfinite(ac):
        kinds.append("accelerated_failed")
        ac = None
    if kinds:
        # A processing failure defaults to REVIEW. It isn't evidence of an equivalent verdict.
        return kinds, None, rs, ac
    from .inspection_region import before_hold
    reference, accelerated = before_hold(reference), before_hold(accelerated)
    rv, av = reference.get("verdict"), accelerated.get("verdict")
    if rv in SEVERITY and av in SEVERITY:
        if SEVERITY[av] < SEVERITY[rv]:
            kinds.append("lenient")
        elif SEVERITY[av] > SEVERITY[rv]:
            kinds.append("stricter")
    elif rv != av:
        kinds.append("lenient")
    would = lambda item: item.get("verdict") == "OK" or inspection.held_model_good(item, spec)
    if would(accelerated) and not would(reference) and "lenient" not in kinds:
        kinds.append("model_lenient")
    if reference.get("prediction") != accelerated.get("prediction"):
        kinds.append("label_changed")
        # A learned enhancement can put both results on REVIEW even in a sorting project.
        if (spec.get("mode") == "sorting" or rv is None and av is None) and "lenient" not in kinds:
            kinds.append("lenient")  # sorting: a different label is a different destination
    if _regions(reference) != _regions(accelerated):
        kinds.append("region_count_changed")
    shift = rs - ac
    threshold = accelerated.get("threshold") or reference.get("threshold") or 0
    tolerance = TOLERANCE * max(1.0, abs(rs), abs(threshold) if isinstance(threshold, (int, float)) else 0)
    if shift > tolerance:
        kinds.append("score_shift")
    return kinds, shift, rs, ac


REFUSING = {"reference_failed": "reference_failed", "accelerated_failed": "accelerated_failed", "lenient": "lenient_verdict",
            "model_lenient": "lenient_verdict", "score_shift": "score_shift"}
COUNTS = {"reference_failed": "referenceFailed", "lenient": "lenient", "model_lenient": "modelLenient", "stricter": "stricter",
          "label_changed": "labelChanged", "region_count_changed": "regionCountChanged",
          "accelerated_failed": "acceleratedFailed", "score_shift": "scoreShiftExceeded"}


def _percentile(values, share):
    if not values:
        return None
    if share == .5:
        return round(statistics.median(values), 2)
    ordered = sorted(values)
    return round(ordered[min(len(ordered) - 1, int(round(share * (len(ordered) - 1))))], 2)


def _run(request, project, model_id, check_id, cancel):
    report = _running[check_id]["report"]
    runtime_name = report["runtime"]
    try:
        with model_manifests.pin(project):
            _execute(request, project, model_id, report, runtime_name, cancel)
    except runtime_session.Unavailable as exc:
        report.update(state="refused", reasons=[exc.code])
    except Exception as exc:  # the report must end; the cause stays in the server log
        log.exception("Acceleration check %s failed", check_id)
        report.update(state="failed", error=type(exc).__name__)
    finally:
        report["finishedAt"] = _now()
        runtime_session.release(Path(project["models_dir"]) / model_id)
        try:
            _save(project, report)
        finally:
            with _lock:
                _running.pop(check_id, None)


def _comparison_conditions(project, model_id, spec):
    policy = spec.get("policy") or {}
    if (Path(project["models_dir"]) / model_id / "patch.onnx").is_file():
        mode = "patch"
    elif spec.get("mode") == "sorting":
        # The default project confidence threshold is not used when choosing a destination.
        return dict(comparisonMode="sorting", threshold=None, defectThreshold=None)
    else:
        mode = project["task"]
    return dict(comparisonMode=mode, threshold=policy.get("reviewThreshold", policy.get("threshold")),
                defectThreshold=policy.get("defectThreshold"))


def _execute(request, project, model_id, report, runtime_name, cancel):
    split, photos = _photos(project, model_id)
    with store.project_lock(project):
        if report["fingerprint"]["criterion"] != criterion_digest(store.metadata(project)[0], model_id):
            report.update(state="refused", reasons=["criterion_changed"])
            return
        spec = inspection.freeze_policy(project, model_id)
    policy_state = spec["policyState"]
    report.update(split=split, total=len(photos), **_comparison_conditions(project, model_id, spec))
    if not photos:
        report.update(state="refused", reasons=["no_evaluation_photos"])
        return
    reason = runtime_session.availability(runtime_name)
    if reason:
        report.update(state="refused", reasons=[reason])
        return
    files = model_files.read(Path(project["models_dir"]) / model_id)
    if any(files.digests.get(name, digest) != digest for name, digest in report["fingerprint"]["files"].items()):
        report.update(state="refused", reasons=["model_files_changed"])
        return
    # The compared bytes are the ones named in the fingerprint, whatever happens in the folder during the check.
    runtime = model_files.bind(_runtime(project, model_id), files)
    normal = _normal(runtime, policy_state)
    counts, examples, shifts, absolute = Counter(), [], [], []
    times = {"reference": [], "accelerated": []}
    inference = {"reference": 0.0, "accelerated": 0.0}
    sizes, refusing = [], set()
    unavailable = 0
    # A line request, and an inspection without a reuse proof, judges every photo with the first answer of a new
    # session. Both runtimes are therefore also asked in new sessions, first answer against first answer. Defects
    # come first, because there a wrong first answer would be a missed part.
    order = sorted(photos.items(), key=lambda item: (is_defect(project, item[1], normal) is not True, item[0]))
    opened = 0

    def predict(data, name, forced):
        started = time.perf_counter()
        with runtime_session.forced(forced) as ledger:
            try:
                result = routes._predict(request, project, model_id, data, name, policy_state=policy_state,
                                         runtime=runtime)
            except ApiV2Error as exc:
                result = dict(verdict="REVIEW", processingError=exc.code)
            except (OSError, RuntimeError, ValueError) as exc:
                log.warning("Photo failed on %s during the acceleration check: %s", forced, exc)
                result = dict(verdict="REVIEW", processingError="processing_failed")
        return result, (time.perf_counter() - started) * 1000, ledger

    for pid, photo in order:
        if cancel.is_set():
            if refusing:
                report.update(state="refused", reasons=sorted(refusing))
            else:
                report.update(state="cancelled")
            return
        data = _read(project, photo)
        if data is None:
            unavailable += 1
            report.update(done=report["done"] + 1, unavailable=unavailable)
            continue
        name = photo.get("file") or pid
        try:
            from PIL import Image
            with Image.open(io.BytesIO(data)) as image:
                sizes.append(image.size)
        except (OSError, ValueError):
            pass
        first = None
        if opened < FIRST_ANSWERS:
            opened += 1
            model_files.bind(runtime, files)
            first_reference, *_ = predict(data, name, "reference")  # opened apart from the per-photo time
            first, prepared, ledger = predict(data, name, runtime_name)
            for key in ledger:
                if key[0] == "unavailable":
                    raise runtime_session.Unavailable(key[1])
                if key[0] == "run" and key[2] != runtime_name:
                    refusing.add("runtime_not_used")
            if report["accelerated"].get("prepareMs") is None:
                report["accelerated"]["prepareMs"] = round(prepared, 1)
        reference, ref_ms, ref_ledger = predict(data, name, "reference")
        accelerated, acc_ms, acc_ledger = predict(data, name, runtime_name)
        ledgers = Counter()
        for side, ledger, expected in (("reference", ref_ledger, "reference"), ("accelerated", acc_ledger, runtime_name)):
            for key, runs in ledger.items():
                if key[0] == "run":
                    ledgers[(key[1], side if key[2] == expected else "other")] += runs
                elif key[0] == "unavailable":
                    raise runtime_session.Unavailable(key[1])
        kinds, shift, rs, ac = compare(reference, accelerated, normal, spec)
        if first is not None:
            begun = compare(first_reference, first, normal, spec)
            if begun[0] and (not kinds or set(begun[0]) & set(REFUSING)):
                # the photo counts by its worse pair of answers
                reference, accelerated, (kinds, shift, rs, ac) = first_reference, first, begun
        if shift is not None:
            # Every photo must run the same graphs on both sides. Totals can hide opposite omissions.
            graphs = {graph for graph, _ in ledgers}
            if not graphs or any(ledgers[g, "other"] or ledgers[g, "reference"] != ledgers[g, "accelerated"]
                                 for g in graphs):
                refusing.add("runtime_not_used")
            counts["compared"] += 1
            if not kinds:
                counts["same"] += 1
            times["reference"].append(ref_ms)
            times["accelerated"].append(acc_ms)
            inference["reference"] += ref_ledger[("ms", "reference")]
            inference["accelerated"] += acc_ledger[("ms", runtime_name)]
            shifts.append(shift)
            absolute.append(abs(shift))
        for kind in kinds:
            counts[COUNTS[kind]] += 1
            if kind in REFUSING:
                refusing.add(REFUSING[kind])
        # A stricter verdict refuses nothing, so the report names every photo it concerns.
        if kinds and (len(examples) < EXAMPLES or "stricter" in kinds):
            primary = next((k for k in kinds if k in REFUSING), kinds[0])
            if rs is None and ac is None:
                primary = "both_failed"
            examples.append(dict(photoId=pid, name=name, truth=photo.get("label"), kind=primary,
                                 referenceVerdict=reference.get("verdict") if rs is not None else None,
                                 acceleratedVerdict=accelerated.get("verdict") if ac is not None else None,
                                 referenceScore=rs, acceleratedScore=ac,
                                 referenceLabel=reference.get("prediction"),
                                 acceleratedLabel=accelerated.get("prediction")))
        report.update(done=report["done"] + 1, counts=dict(CheckCounts(**counts).model_dump()), examples=examples,
                      maxPassShift=max(shifts, default=None), maxAbsShift=max(absolute, default=None))

    compared = counts["compared"]
    if not compared or compared / len(photos) < MIN_COVERAGE:
        refusing.add("photos_unavailable")
    reference_ms, accelerated_ms = statistics.median(times["reference"] or [0]), statistics.median(times["accelerated"] or [0])
    report.update(
        reference=dict(report["reference"], medianMs=_percentile(times["reference"], .5),
                       p95Ms=_percentile(times["reference"], .95),
                       inferenceMs=round(inference["reference"] / compared, 2) if compared else None),
        accelerated=dict(report["accelerated"], medianMs=_percentile(times["accelerated"], .5),
                         p95Ms=_percentile(times["accelerated"], .95),
                         inferenceMs=round(inference["accelerated"] / compared, 2) if compared else None),
        speedup=round(reference_ms / accelerated_ms, 2) if compared and accelerated_ms > 0 else None,
        photoSize=list(sorted(sizes, key=lambda s: s[0] * s[1])[len(sizes) // 2]) if sizes else None,
        reasons=sorted(refusing), state="refused" if refusing else "passed",
    )


# ---------------------------------------------------------------- endpoints

def _target(request, project_id, model_id):
    project = routes._project(request)
    routes._model(request, project, model_id)
    return project


def _supported(project, model_id):
    if project["task"] not in SUPPORTED_TASKS:
        return "unsupported_task"
    entry = store.job_entry(project, model_id)
    if entry.get("enhancementFit"):
        return "unsupported_task"
    root = Path(project["models_dir"]) / model_id
    if not root.is_dir() or not any(p.suffix == ".onnx" and p.is_file() for p in root.iterdir()):
        return "no_onnx_graph"
    return None


def _view_report(project, model_id, report, current_print):
    report = dict(report)
    report["current"] = bool(report["state"] == "passed" and current_print
                             and report.get("fingerprint") == current_print.get(report["runtime"])
                             and not runtime_session.availability(report["runtime"])
                             and not _check_problem(_catalog(project), model_id, report["runtime"], report["id"]))
    report.pop("fingerprint", None)
    report.pop("inputDigest", None)
    report.pop("requestDigest", None)
    return report


def _earlier_approval(root):
    record = runtime_session.read_record(root)
    if record is None or record.get("invalid"):
        return None
    return dict(runtime=str(record.get("runtime")), checkId=record.get("checkId"), appliedAt=record.get("appliedAt"),
                appliedBy=record.get("appliedBy"))


@router.get("", response_model=AccelerationView, openapi_extra=policy("read"))
def acceleration_status(project_id: str, model_id: str, request: Request):
    project = _target(request, project_id, model_id)
    root = Path(project["models_dir"]) / model_id
    unsupported = _supported(project, model_id)
    split, photos = _photos(project, model_id)
    with store.project_lock(project):
        state = store.metadata(project)[0]
    from . import session_reuse
    prints = {} if unsupported else {name: fingerprint(project, model_id, name) for name in runtime_session.RUNTIMES}
    assigned = access.role(state, getattr(request.state, "team_actor", None))
    checks = [_view_report(project, model_id, r, prints) for r in _checks(project, model_id)]
    running = next((_view_report(project, model_id, job["report"], prints) for job in list(_running.values())
                    if job["report"]["modelId"] == model_id and job["project"] == project["id"]), None)
    return dict(
        modelId=model_id, task=project["task"], operating=state.get("activeModelId") == model_id,
        supported=unsupported is None, unsupportedReason=unsupported, evaluationPhotos=len(photos), split=split,
        referenceRuntime=runtime_session.reference_name(),
        referenceDevice=shown_device(runtime_session.reference_device()),
        runtimes=[dict(id=name, available=(reason := runtime_session.availability(name)) is None, reason=reason,
                       device=shown_device(runtime_session.device(name))) for name in runtime_session.RUNTIMES],
        earlierApproval=_earlier_approval(root), running=running,
        checks=[c for c in checks if not running or c["id"] != running["id"]], events=_events(project, model_id),
        inspection=inspection_device_view(), install=install_guide(can_manage="manage" in access.allowed_actions(assigned)),
        sessionReuse=session_reuse.state(project, model_id))


@router.post("/checks", response_model=CheckReport, status_code=202, openapi_extra=policy("direct", CheckRequest))
def start_acceleration_check(project_id: str, model_id: str, request: Request, body: CheckRequest):
    project = _target(request, project_id, model_id)
    if (reason := _supported(project, model_id)):
        raise ApiV2Error(422, reason, "이 모델은 가속 실행을 지원하지 않습니다. ONNX 추론 그래프가 있는 검사 모델만 확인할 수 있습니다.")
    from . import one_press
    fields = one_press.stamp(request, "acceleration", [model_id, body.model_dump(mode="json")])
    with one_press.admission(fields.get("requestDigest")):
        return _begin_check(request, project, model_id, body, fields)


def _begin_check(request, project, model_id, body, fields):
    from . import one_press
    with _lock:
        if fields:
            with _db(project) as db:
                previous = one_press.existing(db, "checks", fields)
            if previous:
                return dict(_view_report(project, model_id, _check(project, model_id, previous[0]), None),
                            idempotentReplay=True)
        if _running:
            raise ApiV2Error(409, "acceleration_check_busy", "다른 동등성 확인이 진행 중입니다. 끝난 뒤 다시 시도하십시오.")
        check_id = "acc_" + uuid.uuid4().hex[:16]
        cancel = threading.Event()
        report = CheckReport(
            id=check_id, modelId=model_id, runtime=body.runtime, state="running", startedAt=_now(),
            requestedBy=inspection.actor(request), referenceRuntime=runtime_session.reference_name(),
            referenceDevice=runtime_session.reference_device(), device=runtime_session.device(body.runtime),
            versions=runtime_session.versions()).model_dump()
        report.update(fields)
        report["fingerprint"] = fingerprint(project, model_id, body.runtime)
        _running[check_id] = dict(report=report, cancel=cancel, project=project["id"])
    recorded = False
    try:
        _save(project, report)
        recorded = True
        threading.Thread(target=_run, args=(request, project, model_id, check_id, cancel),
                         name="acceleration-check", daemon=True).start()
    except Exception as exc:
        with _lock:
            _running.pop(check_id, None)
        if recorded:
            report.update(state="failed", finishedAt=_now(), error=type(exc).__name__)
            try:
                _save(project, report)
            except Exception:
                log.exception("Could not close acceleration check %s", check_id)
        raise ApiV2Error(503, "acceleration_start_failed",
                         "동등성 확인을 시작하지 못해 실행 자리를 비웠으니 다시 시도하십시오.") from exc
    return _view_report(project, model_id, report, None)


@router.get("/checks/{check_id}", response_model=CheckReport, openapi_extra=policy("read"))
def acceleration_check(project_id: str, model_id: str, check_id: str, request: Request):
    project = _target(request, project_id, model_id)
    report = _check(project, model_id, check_id)
    prints = {report["runtime"]: fingerprint(project, model_id, report["runtime"])}
    return _view_report(project, model_id, report, prints)


@router.post("/checks/{check_id}/cancel", response_model=CheckReport, openapi_extra=policy("direct"))
def cancel_acceleration_check(project_id: str, model_id: str, check_id: str, request: Request):
    project = _target(request, project_id, model_id)
    job = _running.get(check_id)
    if job is None or job["project"] != project["id"] or job["report"]["modelId"] != model_id:
        raise ApiV2Error(409, "acceleration_check_finished", "진행 중인 확인이 아닙니다.")
    job["cancel"].set()
    return _view_report(project, model_id, job["report"], None)


@router.put("", response_model=AccelerationView, openapi_extra=policy("write", ApplyRequest))
def set_acceleration(project_id: str, model_id: str, request: Request, body: ApplyRequest):
    """Removes the approval of an earlier version. No runtime can be applied in this version."""
    project = _target(request, project_id, model_id)
    if body.runtime is not None:
        raise ApiV2Error(409, NOT_APPLIED, "이번 버전에서는 가속 실행을 판정에 쓰지 않습니다. 모든 사진은 기준 실행으로 판정하며, "
                                           "동등성 확인 결과는 측정 기록으로만 남습니다.")
    root = Path(project["models_dir"]) / model_id
    with store.project_lock(project):
        record = runtime_session.read_record(root)
        current = {key: (record or {}).get(key) for key in ("runtime", "checkId")}
        if (("expectedRuntime" in body.model_fields_set and body.expectedRuntime != current["runtime"])
                or ("expectedCheckId" in body.model_fields_set and body.expectedCheckId != current["checkId"])):
            raise ApiV2Error(409, "acceleration_changed", "가속 적용 기록이 바뀌었습니다. 현재 기록을 다시 확인하십시오.",
                             details=current)
        if record is not None:
            (root / runtime_session.RECORD).unlink(missing_ok=True)
            _event(project, model_id, inspection.actor(request), "released", record.get("runtime"), record.get("checkId"))
    return acceleration_status(project_id, model_id, request)
