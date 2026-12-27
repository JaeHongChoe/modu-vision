"""
backend/api/routes_flowchart.py

Multi-Model Chaining & Flowchart Pipeline Execution:
Enables visual assembly of multi-stage vision AI inspection:
  [Input Image] -> [Stage 1: Detection / ROI Crop] -> [Stage 2: Defect Inspection / Anomaly] -> [Stage 3: Rule Decision] -> [Output]
"""

from __future__ import annotations

from backend.contracts.josa import particle

from contextlib import suppress
import json
import hashlib
import logging
import math
import os
import pickle
from pathlib import Path
import re
import tempfile
import threading
import time
import uuid
from typing import Any, Dict, List, Literal, Optional
import urllib.parse

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, Field, ConfigDict
import torch

from backend.api.routes_evaluation import _matches_source_dataset, _resolve_job_artifacts
from backend.engine.data_changes import DATA_CHANGED_PREFIX
from backend.api.routes_training import training_job_manager
from backend.api.routes_project import get_current_project
from backend.engine.annotation_storage import request_shared_scope
from backend.engine.flowchart_engine import (
    CropInspectionResult,
    FlowEdge,
    FlowNode,
    FlowNodeData,
    FlowchartEngine,
    FlowchartExecutionResult,
    FlowchartExecutionStep,
    FlowchartPipeline,
    FlowchartRunRequest,
    FlowchartPartialCancelled,
    partial_run_scope,
    get_conditional_inspection_flowchart,
    get_default_flowchart,
    get_five_model_chain_flowchart,
    get_fixed_roi_flowchart,
    get_single_detection_flowchart,
    get_single_segmentation_flowchart,
    ordered_linear_nodes,
    safe_crop_roi,
    debug_ancestor_ids,
    verified_checkpoint_scope,
)
from backend.utils.error_catalog import format_error_response
from backend.engine.checkpoint_paths import is_job_id, trusted_checkpoint
from backend.engine.flow_provenance import pipeline_sha256
from backend.engine.model_tasks import flow_model_task, valid_flow_job
from backend.engine.flow_workspace import catalog_class_vocabulary
from backend.engine.flow_class_validation import validate_recorded_flow_classes


logger = logging.getLogger("vision_ai_studio.routes_flowchart")

router = APIRouter(prefix="/api/flowchart", tags=["flowchart"])

# Both draft states return 404 to the client.
NO_DRAFT_DETAIL = 'No draft for this project, source and labelset'
SUPERSEDED_DRAFT_DETAIL = 'A newer saved flow supersedes this draft'

FLOWCHARTS_DIR = Path("./projects/flowcharts")
with suppress(OSError):  # read-only for the team service; saving creates it where it is used
    FLOWCHARTS_DIR.mkdir(parents=True, exist_ok=True)
DEFAULT_PIPELINE_FILE = FLOWCHARTS_DIR / "pipeline.json"

# Persistent cached engine instance for rapid warm execution
_ENGINE = FlowchartEngine()
_CPU_ENGINE = FlowchartEngine(device='cpu')
from backend.engine.flow_debug_cache import DebugRunCache, local_debug_run
_DEBUG_RUN_CACHE = DebugRunCache()
_FLOW_SAVE_LOCK = threading.RLock()


InspectionTask = Literal["anomaly", "segmentation", "classification", ]
PipelineTask = Literal["detection", "anomaly", "segmentation", "classification", "mixed"]


class FlowExecutionResourcesRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    device_slots: int = Field(ge=1, le=8, strict=True)
    device: Optional[Literal['cpu']] = None


@router.get('/execution-resources')
def execution_resources(device: Optional[Literal['cpu']] = None, *, request: Request = None):
    selected = _CPU_ENGINE if device == 'cpu' else _ENGINE
    return selected.execution_resources()


@router.put('/execution-resources')
def configure_execution_resources(req: FlowExecutionResourcesRequest):
    try:
        return (_CPU_ENGINE if req.device == 'cpu' else _ENGINE).configure_execution_resources(device_slots=req.device_slots, device=req.device)
    except RuntimeError as exc:
        raise HTTPException(409, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


def _local_execution_engine(device):
    # One CPU instance owns the global gate and tracks in-flight local requests.
    # Cached models are keyed by verified checkpoint path and file identity.
    return _CPU_ENGINE if torch.device(device).type == 'cpu' else FlowchartEngine(device=device)


def _recipe_file(
    task: PipelineTask, source_dataset_path: Optional[str] = None,
    project_dir: Optional[Path] = None,
) -> Path:
    base = (project_dir / "flowcharts" / "pipeline.json") if project_dir else DEFAULT_PIPELINE_FILE
    if not source_dataset_path:
        return base.with_name(f"pipeline_{task}.json")
    source = Path(source_dataset_path).expanduser().resolve()
    if not source.is_dir():
        raise HTTPException(status_code=422, detail="플로우를 저장하거나 불러오려면 먼저 실제로 있는 데이터셋 폴더를 고르세요.")
    source_key = hashlib.sha256(str(source).encode("utf-8")).hexdigest()[:16]
    return base.with_name(f"pipeline_{task}_{source_key}.json")


def _project_dir(request: Optional[Request]) -> Optional[Path]:
    if request is None:
        return None
    project = get_current_project(request)
    return Path(project["project_dir"]).resolve()


def _legacy_owner(project_dir: Path) -> bool:
    """Give old global flow files to one active project on first migration."""
    claim = DEFAULT_PIPELINE_FILE.parent / ".legacy_flowchart_owner.json"
    if not claim.is_file():
        if not any(DEFAULT_PIPELINE_FILE.parent.glob("pipeline*.json")):
            return False
        claim.parent.mkdir(parents=True, exist_ok=True)
        try:
            fd = os.open(claim, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        except FileExistsError:
            pass
        else:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                json.dump({"project_dir": str(project_dir)}, handle)
    try:
        owner = json.loads(claim.read_text(encoding="utf-8"))
        return owner.get("project_dir") == str(project_dir)
    except (OSError, ValueError, AttributeError):
        return False


def _write_json(path: Path, value: Dict[str, Any]) -> None:
    temporary_path: Optional[Path] = None
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=path.parent,
            prefix=f".{path.name}.", suffix=".tmp", delete=False,
        ) as handle:
            temporary_path = Path(handle.name)
            json.dump(value, handle, indent=2, ensure_ascii=False)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary_path, path)
    finally:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)


def _write_pipeline(path: Path, pipeline: FlowchartPipeline) -> None:
    _write_json(path, pipeline.model_dump())


def _restore_flow_file(path: Path, previous: Optional[bytes]) -> None:
    """Restore an atomic JSON file after a multi-file save fails."""
    if previous is None:
        path.unlink(missing_ok=True)
        return
    temporary_path: Optional[Path] = None
    try:
        with tempfile.NamedTemporaryFile(mode="wb", dir=path.parent,
                                         prefix=f".{path.name}.", suffix=".rollback", delete=False) as handle:
            temporary_path = Path(handle.name)
            handle.write(previous)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary_path, path)
    finally:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)


def _version_dir(project_dir: Optional[Path]) -> Path:
    base = (project_dir / "flowcharts") if project_dir else DEFAULT_PIPELINE_FILE.parent
    return base / "versions"


def _active_flow_file(project_dir: Path) -> Path:
    return project_dir / "flowcharts" / "active.json"


class FlowDraftSaveRequest(BaseModel):
    pipeline: FlowchartPipeline
    context: Dict[str, Any]
    # The active version the editor started from ("none": there was none), so a save of the restored draft is checked
    # against it (E04); not given by older editors.
    base_version_id: Optional[str] = None


def _valid_expected_version(value: Optional[str]) -> bool:
    return value is None or value == "none" or (isinstance(value, str) and re.fullmatch(r"[0-9a-f]{32}", value) is not None)


def _stale(expected_version_id: Optional[str], parent_version: Optional[str]) -> bool:
    """Whether a change based on ``expected_version_id`` ("none": no active version) was overtaken by another."""
    return expected_version_id is not None and expected_version_id != (parent_version or "none")


def _draft_context(project: dict) -> dict:
    source = project.get("source_dataset_dir")
    return {"project_id": project["id"],
            "source_dataset_path": str(Path(source).expanduser().resolve()) if source else None,
            "labelset_id": project.get("active_labelset_id", "default")}


def _draft_file(project: dict, context: dict) -> Path:
    labelset = context["labelset_id"]
    if not isinstance(labelset, str) or not re.fullmatch(r"[A-Za-z0-9_-]+", labelset):
        raise HTTPException(status_code=422, detail="임시 저장본의 라벨 목록이 올바르지 않습니다.")
    source_key = hashlib.sha256(context["source_dataset_path"].encode()).hexdigest()[:16] if context["source_dataset_path"] else "no_source"
    return Path(project["project_dir"]) / "flowcharts" / "drafts" / labelset / source_key / "draft.json"


def _draft_active_version(project: dict, context: dict, checksum: str) -> Optional[str]:
    pointer = _active_flow_file(Path(project["project_dir"]))
    if not pointer.is_file():
        return None
    try:
        active = json.loads(pointer.read_text(encoding='utf-8'))
        version_file = _version_dir(Path(project["project_dir"])) / f"{active['version_id']}.json"
        if (active.get("project_id") != context["project_id"]
                or active.get("source_dataset_path") != context["source_dataset_path"]
                or active.get("labelset_id", "default") != context["labelset_id"]):
            return None
        version = json.loads(version_file.read_text(encoding='utf-8'))
        pipeline = FlowchartPipeline.model_validate(version["pipeline"])
        result = active["version_id"] if pipeline_sha256(pipeline) == checksum else None
        return result
    except (OSError, ValueError, KeyError, TypeError):
        return None


@router.put("/draft")
def save_flow_draft(req: FlowDraftSaveRequest, request: Request) -> dict:
    """Save an editable graph without resolving models or activating a version."""
    with _FLOW_SAVE_LOCK:
        project = get_current_project(request)
        context = _draft_context(project)
        if req.context != context:
            raise HTTPException(status_code=409, detail="임시 저장본의 프로젝트, 데이터셋 또는 라벨 목록이 바뀌었습니다. 플로우를 다시 연 뒤 시도하세요.")
        identifiers = [node.id for node in req.pipeline.nodes]
        edge_ids = [edge.id for edge in req.pipeline.edges]
        if (len(set(identifiers)) != len(identifiers) or len(set(edge_ids)) != len(edge_ids)
                or any(edge.source not in identifiers or edge.target not in identifiers for edge in req.pipeline.edges)):
            raise HTTPException(status_code=422, detail="임시 저장본의 노드/연결선 식별자가 올바르지 않습니다.")
        if not _valid_expected_version(req.base_version_id):
            raise HTTPException(status_code=422, detail="base_version_id는 저장된 플로우 버전 id이거나 비어 있어야 합니다.")
        checksum = pipeline_sha256(req.pipeline)
        record = {"version": 1, "context": context, "draft_sha256": checksum,
                  "saved_at_ns": time.time_ns(), "pipeline": req.pipeline.model_dump(), "base_version_id": req.base_version_id}
        _write_json(_draft_file(project, context), record)
        return {**record, "active_version_id": _draft_active_version(project, context, checksum)}


@router.get("/draft")
def get_flow_draft(request: Request) -> dict:
    with _FLOW_SAVE_LOCK:
        project = get_current_project(request)
        context = _draft_context(project)
        file = _draft_file(project, context)
        if not file.is_file():
            raise HTTPException(status_code=404, detail=NO_DRAFT_DETAIL)
        try:
            record = json.loads(file.read_text(encoding='utf-8'))
            pipeline = FlowchartPipeline.model_validate(record["pipeline"])
            checksum = pipeline_sha256(pipeline)
            if record.get("context") != context or record.get("draft_sha256") != checksum:
                raise ValueError("Draft context or hash differs")
            active_file = _active_flow_file(Path(project["project_dir"]))
            # A later explicit save/activation supersedes an earlier draft.
            if active_file.is_file():
                active = json.loads(active_file.read_text(encoding='utf-8'))
                if (active.get("activated_at_ns", 0) > record.get("saved_at_ns", 0)
                        and active.get("source_dataset_path") == context["source_dataset_path"]
                        and active.get("labelset_id", "default") == context["labelset_id"]
                        and _draft_active_version(project, context, checksum) is None):
                    raise HTTPException(status_code=404, detail=SUPERSEDED_DRAFT_DETAIL)
            return {**record, "pipeline": pipeline.model_dump(), "base_version_id": record.get("base_version_id"),
                    "active_version_id": _draft_active_version(project, context, checksum)}
        except (OSError, ValueError, KeyError, TypeError) as exc:
            raise HTTPException(status_code=409, detail=f"저장된 임시 저장본이 올바르지 않습니다: {exc}") from exc


def _save_version(
    pipeline: FlowchartPipeline, task: PipelineTask,
    source_dataset_path: Optional[str], project_dir: Optional[Path],
) -> str:
    version_id = uuid.uuid4().hex
    source = str(Path(source_dataset_path).expanduser().resolve()) if source_dataset_path else None
    _write_json(_version_dir(project_dir) / f"{version_id}.json", {
        "version_id": version_id,
        "saved_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "saved_at_ns": time.time_ns(),
        "recipe_task": task,
        "source_dataset_path": source,
        "pipeline": pipeline.model_dump(),
    })
    return version_id


def _pipeline_matches_recipe(pipeline: FlowchartPipeline, task: PipelineTask) -> bool:
    detectors = [node for node in pipeline.nodes if node.data.node_type == "detection_crop"]
    inspections = [node for node in pipeline.nodes if node.data.node_type == "inspection"]
    inspection_tasks = {node.data.task for node in inspections}
    if task == "mixed":
        return len(inspection_tasks) > 1 or bool(detectors and inspections)
    if task == "detection":
        return bool(detectors)
    return bool(inspections) and all(node.data.task == task for node in inspections)


def _inferred_recipe(pipeline: FlowchartPipeline) -> PipelineTask:
    inspections = [node for node in pipeline.nodes if node.data.node_type == "inspection"]
    if len({node.data.task for node in inspections}) > 1:
        return "mixed"
    if inspections:
        task = inspections[0].data.task
        if task in ("anomaly", "segmentation", "classification",  ):
            return task
    if any(node.data.node_type == "detection_crop" for node in pipeline.nodes):
        return "detection"
    raise ValueError("Pipeline has no supported model task.")


def _single_inspection_template(inspection_task: InspectionTask, job_id: Optional[str] = None) -> FlowchartPipeline:
    pipeline = get_single_segmentation_flowchart(job_id=job_id)
    if inspection_task == "segmentation":
        return pipeline
    labels = {
        "classification": ("원본 이미지 분류 검사", "전체 이미지 분류"),
        "anomaly": ("원본 이미지 이상 탐지", "전체 이미지 이상 탐지"),

    }
    pipeline.id = f"single_{inspection_task}"
    labels.update({})
    pipeline.name, inspection_label = labels[inspection_task]
    pipeline.description = "전체 이미지 검사 -> OK/NG/REVIEW 판정 -> 로컬 미리보기"
    inspection = next(node for node in pipeline.nodes if node.data.node_type == "inspection")
    inspection.data.task = inspection_task
    inspection.data.label = inspection_label
    inspection.data.params = {}
    return pipeline


@router.get("/pipeline")
def get_pipeline(
    inspection_task: PipelineTask = "segmentation", source_dataset_path: Optional[str] = None,
    request: Request = None,
) -> FlowchartPipeline:
    """Load this project's saved flow, importing a legacy global file once."""
    with _FLOW_SAVE_LOCK:
        return _get_pipeline_unlocked(inspection_task, source_dataset_path, request)


def _get_pipeline_unlocked(
    inspection_task: PipelineTask, source_dataset_path: Optional[str], request: Request,
) -> FlowchartPipeline:
    project_dir = _project_dir(request)
    scoped_files = [_recipe_file(inspection_task, source_dataset_path, project_dir)]
    legacy_files = [_recipe_file(inspection_task, source_dataset_path)]
    if source_dataset_path:
        scoped_files.append(_recipe_file(inspection_task, project_dir=project_dir))
        legacy_files.append(_recipe_file(inspection_task))
    scoped_files.append((project_dir / "flowcharts" / "pipeline.json") if project_dir else DEFAULT_PIPELINE_FILE)
    legacy_files.append(DEFAULT_PIPELINE_FILE)
    candidates = list(zip(scoped_files, scoped_files))
    if project_dir and _legacy_owner(project_dir):
        candidates.extend(zip(legacy_files, scoped_files))
    for path, migration_target in candidates:
        if not path.is_file():
            continue
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
            pipeline = FlowchartPipeline.model_validate(data)
            ordered_linear_nodes(pipeline)
            if path.name == "pipeline.json" and inspection_task == "detection" and any(
                node.data.node_type == "inspection" for node in pipeline.nodes
            ):
                # An old shared ROI graph is not the new detector-only default.
                continue
            if _pipeline_matches_recipe(pipeline, inspection_task):
                if path != migration_target:
                    _write_pipeline(migration_target, pipeline)
                    project = get_current_project(request) if project_dir is not None else None
                    source = (
                        str(Path(source_dataset_path).expanduser().resolve())
                        if source_dataset_path else project.get("source_dataset_dir") if project else None
                    )
                    version_id = _save_version(pipeline, inspection_task, source, project_dir)
                    if project_dir is not None:
                        if source == project.get("source_dataset_dir"):
                            _write_json(_active_flow_file(project_dir), {
                                "version_id": version_id,
                                "project_id": project["id"],
                                "recipe_task": inspection_task,
                                "source_dataset_path": source,
                            })
                return pipeline
            if path.name != "pipeline.json":
                raise ValueError("Saved flowchart task does not match its recipe file.")
        except Exception as e:
            logger.exception("Could not read saved pipeline: %s", e)
            raise HTTPException(status_code=409, detail=f"저장된 플로우가 올바르지 않습니다: {e}") from e
    if inspection_task == "detection":
        return get_single_detection_flowchart()
    if inspection_task == "mixed":
        return get_default_flowchart()
    return _single_inspection_template(inspection_task)


@router.get("/pipeline/active", response_model=FlowchartPipeline)
def get_active_pipeline(source_dataset_path: Optional[str] = None, request: Request = None) -> FlowchartPipeline:
    """Reopen the active saved graph only for its owning project and source."""
    with _FLOW_SAVE_LOCK:
        return _get_active_pipeline_unlocked(source_dataset_path, request)


def _get_active_pipeline_unlocked(
    source_dataset_path: Optional[str], request: Request,
) -> FlowchartPipeline:
    if request is None:
        raise HTTPException(status_code=404, detail="이 프로젝트에 적용 중인 플로우가 없습니다. 플로우를 저장한 뒤 적용하세요.")
    project = get_current_project(request)
    project_dir = Path(project["project_dir"])
    active_file = _active_flow_file(project_dir)
    if not active_file.is_file():
        raise HTTPException(status_code=404, detail="이 프로젝트에 적용 중인 플로우가 없습니다. 플로우를 저장한 뒤 적용하세요.")
    try:
        active = json.loads(active_file.read_text(encoding="utf-8"))
        selected_source = project.get("source_dataset_dir")
        requested_source = (
            str(Path(source_dataset_path).expanduser().resolve())
            if source_dataset_path is not None else selected_source
        )
        if (active.get("project_id") != project["id"]
                or active.get("source_dataset_path") != selected_source
                or requested_source != selected_source):
            raise HTTPException(status_code=404, detail="이 프로젝트와 데이터셋에 적용 중인 플로우가 없습니다. 플로우를 저장한 뒤 적용하세요.")
        return get_saved_pipeline_version(active["version_id"], request=request)
    except HTTPException:
        raise
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise HTTPException(status_code=409, detail=f"적용 중인 플로우 기록이 올바르지 않습니다: {exc}") from exc


@router.get("/templates/single-detection")
def get_single_detection_template(job_id: Optional[str] = None) -> FlowchartPipeline:
    """Create a detector-only defect inspection flow."""
    return get_single_detection_flowchart(job_id=job_id)


@router.get("/templates/single-segmentation")
def get_single_segmentation_template(
    job_id: Optional[str] = None,
    inspection_task: InspectionTask = "segmentation",
    *, request: Request = None,
) -> FlowchartPipeline:
    """Create a full-image inspection flow without changing the saved graph."""
    return _single_inspection_template(inspection_task, job_id=job_id)


@router.get("/templates/detector-roi")
def get_detector_roi_template(
    inspection_task: InspectionTask = "segmentation",
) -> FlowchartPipeline:
    """Create the other linear graph supported by the execution engine."""
    pipeline = get_default_flowchart()
    pipeline.id = "detector_roi"
    pipeline.name = "검출 ROI 후 결함 검사"
    for node in pipeline.nodes:
        if node.data.node_type == "inspection":
            node.data.task = inspection_task
            node.data.label = "ROI 결함 검사"
            node.data.model_job_id = None
        elif node.data.node_type == "detection_crop":
            node.data.model_job_id = None
    return pipeline


@router.get("/templates/fixed-roi")
def get_fixed_roi_template(
    inspection_task: InspectionTask = "segmentation", job_id: Optional[str] = None,
) -> FlowchartPipeline:
    """Start an editable source-pixel ROI → inspection graph."""
    return get_fixed_roi_flowchart(inspection_task=inspection_task, job_id=job_id)


@router.get("/templates/five-model-chain")
def get_five_model_chain_template() -> FlowchartPipeline:
    return get_five_model_chain_flowchart()


@router.get("/templates/conditional-inspection")
def get_conditional_inspection_template() -> FlowchartPipeline:
    return get_conditional_inspection_flowchart()


class FlowchartModelReference(BaseModel):
    job_id: str
    task: Literal["detection", "anomaly", "segmentation", "classification", ]


class FlowchartModelVerificationRequest(BaseModel):
    source_dataset_path: str
    models: List[FlowchartModelReference] = Field(min_length=1, max_length=24)












@router.post("/models/verify")
def verify_flowchart_models(request: FlowchartModelVerificationRequest, http_request: Request = None):
    """Verify every saved model against the selected source and its node task."""
    verified: List[str] = []
    for model in request.models:
        if model.job_id.startswith("geti:"):
            raise HTTPException(409, "Geti 모델 지원이 종료되었습니다. 검사 흐름에서 모델을 다시 연결하세요.")
        if not valid_flow_job(model.job_id, model.task):
            raise HTTPException(status_code=409, detail=f"모델 작업 ID가 올바르지 않습니다: {model.job_id}")
        try:
            _resolve_job_artifacts(
                model.job_id,
                source_dataset_path=request.source_dataset_path,
                source_task=model.task,
            )
        except (HTTPException, ValueError, OSError) as exc:
            inner = str(getattr(exc, "detail", exc))
            raise HTTPException(
                status_code=409,
                detail=inner if inner.startswith(DATA_CHANGED_PREFIX) else f"모델 {model.job_id}{particle(model.job_id, '은/는')} 선택한 데이터셋으로 학습을 끝낸 {model.task} 모델이 아닙니다. 학습을 먼저 끝내세요.",
            ) from exc
        verified.append(model.job_id)
    return {"verified_job_ids": verified}


def _catalog_model_settings(meta, checkpoint=None):
    from backend.engine.class_semantics import recorded_roles, class_semantics_record
    settings = {}
    defaults = meta.get('threshold_settings', {})
    if not isinstance(defaults, dict): defaults = {}
    for key in ('optimal_threshold','threshold','probability_threshold','size_threshold','min_defect_area_px'):
        value = meta.get(key, defaults.get(key))
        if type(value) in (int, float) and math.isfinite(value): settings[key] = value
    provenance = meta.get('training_provenance') or {}
    parent = meta.get('warm_start') or {}
    if not isinstance(provenance, dict): provenance = {}
    if not isinstance(parent, dict): parent = {}
    score_spec = None
    if meta.get('task') in ('anomaly', 'anomaly_detection'):
        from backend.engine.score_contract import checkpoint_score_spec, validate_score_spec
        score_spec = checkpoint_score_spec(checkpoint) if checkpoint is not None else (
            validate_score_spec(meta['score_spec']) if meta.get('score_spec') else None)
        if score_spec is not None:
            settings['threshold'] = score_spec['threshold']
    return {'threshold_settings': settings, 'score_spec': score_spec,
        **catalog_class_vocabulary(meta),
        'class_semantics': class_semantics_record(meta.get('classes', []), recorded_roles(meta)),
        'training_labelset_id': meta.get('training_labelset_id') or provenance.get('labelset_id'),
        'parent_job_id': meta.get('parent_job_id') or parent.get('parent_job_id')}


@router.get("/models/catalog")
def catalog_flowchart_models(source_dataset_path: str, request: Request = None):
    """List completed checkpoints whose dataset fingerprint still matches."""
    source = Path(source_dataset_path).expanduser().resolve()
    if not source.is_dir():
        raise HTTPException(status_code=422, detail="실제로 있는 데이터셋 폴더를 고르세요.")
    roots = []
    project = get_current_project(request) if request is not None else None
    if project:
        roots.append(Path(project["models_dir"]))
    if not request_shared_scope(): roots.append(Path.cwd() / "models")
    candidate_dirs = [path for root in roots if root.is_dir() for path in root.glob("job_*") if path.is_dir()]
    if not request_shared_scope():
        candidate_dirs.extend(path for path in (Path.cwd() / "projects").glob("job_*/models") if path.is_dir())
    models: List[Dict[str, Any]] = []
    seen: set[str] = set()
    for directory in candidate_dirs:
        job_id = directory.parent.name if directory.name == "models" else directory.name
        if job_id in seen or not is_job_id(job_id):
            continue
        try:
            output_dir, checkpoint, meta, task, _, _ = _resolve_job_artifacts(
                job_id, source_dataset_path=str(source),
            )
        except (HTTPException, OSError, ValueError):
            continue
        if output_dir.resolve() != directory.resolve() or task not in (
            "detection", "anomaly", "segmentation", "classification",
        ):
            continue
        try:
            score_settings = _catalog_model_settings(meta, checkpoint)
        except (OSError, ValueError, RuntimeError, KeyError, TypeError):
            continue
        seen.add(job_id)
        model_name = str(meta.get("model_name") or meta.get("backbone") or task)
        record = training_job_manager.get_job(job_id)
        best_metric = meta.get("best_metric")
        if not isinstance(best_metric, (int, float)):
            best_metric = record.best_metric if record else None
        models.append({
            "job_id": job_id,
            "task": task,
            "label": f"{model_name} · {job_id}",
            "preset": meta.get("preset") or (record.preset if record else None),
            "best_metric": best_metric,
            "created_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(checkpoint.stat().st_mtime)),
            "source_dataset_path": str(source),
            **score_settings,
        })
    for model in models:
        model['capabilities'] = {'role': 'inspection', 'task': model['task']}
    models.sort(key=lambda item: item["created_at"], reverse=True)
    return {"models": models, "total": len(models)}


def _save_class_model_metadata(node, project, source_dataset_path, request=None):
    """Resolve only model references used by class rules, without loading inference models."""
    job_id = node.data.model_job_id
    task = flow_model_task(node)
    if (job_id or "").startswith("geti:"):
        raise ValueError("Geti 모델 지원이 종료되었습니다. 검사 흐름에서 모델을 다시 연결하세요.")
    if not valid_flow_job(job_id, task):
        raise ValueError(f"Model node {node.id} has an invalid model job ID for its class rules.")
    try:
        checkpoint = trusted_checkpoint(job_id)
        if checkpoint is None:
            raise ValueError("The bound model checkpoint is unavailable")
        metadata_path = checkpoint.parent / "model_meta.json"
        if metadata_path.is_symlink():
            raise ValueError("The bound model metadata is symlinked")
        from backend.api.v2 import model_description
        metadata = model_description.checkpoint(metadata_path) if metadata_path.is_file() else {}
        if not isinstance(metadata, dict):
            raise ValueError("The bound model metadata must be an object")
        _, _, _, resolved_task, _, _ = _resolve_job_artifacts(
            job_id, source_dataset_path=source_dataset_path, source_task=task,
        )
        if resolved_task != task:
            raise ValueError("The bound model task differs from the class rule source")
        if not isinstance(metadata, dict) or metadata.get("task", task) != task:
            raise ValueError("The bound model class metadata task is incompatible")
    except (HTTPException, OSError, ValueError, RuntimeError, KeyError, TypeError, AttributeError, EOFError, pickle.UnpicklingError) as exc:
        raise ValueError(f"Model node {node.id} class rules need an available completed {task} model with valid metadata.") from exc
    return {"metadata": metadata, "task": task}


def _audit_change(project: Optional[dict], project_dir: Optional[Path], request: Optional[Request], *, action: str,
                  task: str, source: Optional[str], parent: Optional[str], parent_pipeline, pipeline: FlowchartPipeline,
                  version_id: str, reason: Optional[str]) -> Optional[dict]:
    """Record the inspection-rule change (E04) inside the caller's lock: a failure here undoes the change."""
    if project_dir is None or project is None:
        return None
    from backend.engine.config_audit import ConfigAuditStore, actor_from_request, observed_runtime_release
    from backend.engine.flow_provenance import semantic_delta
    return ConfigAuditStore(project_dir).append(
        actor=actor_from_request(request),
        subject={'kind': 'flow', 'project_id': project.get('id'), 'recipe_task': task, 'source_dataset_path': source,
                 'pipeline_id': pipeline.id},
        action=action, parent_revision=parent, next_revision=version_id,
        semantic_delta=semantic_delta(parent_pipeline, pipeline), reason=reason,
        observed_runtime_release=observed_runtime_release(project_dir))


def _active_version(project_dir: Optional[Path]) -> tuple[Optional[str], Optional[FlowchartPipeline]]:
    """The active flow version and its graph (None, None when there is none or it cannot be read)."""
    if project_dir is None:
        return None, None
    try:
        active = json.loads((_active_flow_file(project_dir)).read_text(encoding="utf-8"))
        record = json.loads((_version_dir(project_dir) / f"{active['version_id']}.json").read_text(encoding="utf-8"))
        return active["version_id"], FlowchartPipeline.model_validate(record["pipeline"])
    except (OSError, ValueError, KeyError, TypeError):
        return None, None




@router.post("/pipeline")
def save_pipeline(
    pipeline: FlowchartPipeline, recipe_task: Optional[PipelineTask] = None,
    source_dataset_path: Optional[str] = None,
    request: Request = None,
    change_reason: Optional[str] = None,
    expected_version_id: Optional[str] = None,
):
    """Save a flow inside the active project without corrupting the prior file. The change is audited (actor from the
    session, the inspection-rule difference from the active version, the reason); with ``expected_version_id`` a save
    based on a version that is no longer active is refused, and a refused or failed save leaves no audit row."""
    if change_reason is not None and (not isinstance(change_reason, str) or len(change_reason) > 2000):
        raise HTTPException(status_code=422, detail="변경 사유는 2000자 이하의 글이어야 합니다.")
    if not _valid_expected_version(expected_version_id):
        raise HTTPException(status_code=422, detail="expected_version_id는 저장된 플로우 버전 id이거나 비어 있어야 합니다.")
    try:
        ordered_linear_nodes(pipeline)
        task = recipe_task or _inferred_recipe(pipeline)
        if not _pipeline_matches_recipe(pipeline, task):
            raise ValueError(f"Pipeline model tasks do not match the {task} recipe.")
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    project = get_current_project(request) if request is not None else None
    project_dir = Path(project["project_dir"]).resolve() if project else None
    project_source = project.get("source_dataset_dir") if project else None
    if source_dataset_path and project_source and str(Path(source_dataset_path).expanduser().resolve()) != project_source:
        raise HTTPException(status_code=409, detail="플로우의 데이터셋이 현재 프로젝트의 데이터셋과 다릅니다. 현재 데이터셋으로 플로우를 다시 만드세요.")
    effective_source = source_dataset_path or project_source
    try:
        validate_recorded_flow_classes(
            pipeline, lambda node: _save_class_model_metadata(node, project, effective_source, request),
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    target_path = _recipe_file(task, effective_source, project_dir)
    with _FLOW_SAVE_LOCK:
        version_id: Optional[str] = None
        active_path = _active_flow_file(project_dir) if project_dir is not None else None
        previous_recipe: Optional[bytes] = None
        previous_active: Optional[bytes] = None
        parent_version, parent_pipeline = _active_version(project_dir)
        if _stale(expected_version_id, parent_version):
            raise HTTPException(status_code=409, detail="이 플로우를 연 뒤 적용 중인 플로우가 바뀌었습니다. 플로우를 다시 연 뒤 저장하세요.")
        try:
            previous_recipe = target_path.read_bytes() if target_path.exists() else None
            previous_active = active_path.read_bytes() if active_path and active_path.exists() else None
            version_id = _save_version(pipeline, task, effective_source, project_dir)
            _write_pipeline(target_path, pipeline)
            if active_path is not None:
                _write_json(active_path, {
                    "version_id": version_id,
                    "project_id": project["id"],
                    "labelset_id": project.get("active_labelset_id", "default"),
                    "activated_at_ns": time.time_ns(),
                    "recipe_task": task,
                    "source_dataset_path": (
                        str(Path(effective_source).expanduser().resolve()) if effective_source else None
                    ),
                })
            change = _audit_change(project, project_dir, request, action="save", task=task,
                                   source=str(Path(effective_source).expanduser().resolve()) if effective_source else None,
                                   parent=parent_version, parent_pipeline=parent_pipeline, pipeline=pipeline,
                                   version_id=version_id, reason=change_reason)
            return {
                "status": "saved", "pipeline_id": pipeline.id,
                "node_count": len(pipeline.nodes), "recipe_task": task,
                "version_id": version_id,
                **({"change_id": change["change_id"], "layout_only": change["layout_only"]} if change else {}),
            }
        except Exception as e:
            logger.exception("Failed to save pipeline: %s", e)
            recovery_incomplete = False
            if version_id is not None:
                active_rollback_failed = False
                if active_path is not None:
                    try:
                        _restore_flow_file(active_path, previous_active)
                    except OSError:
                        active_rollback_failed = True
                        logger.exception("Could not roll back active flow file %s", active_path)
                # A failed rollback may leave active.json pointing at the newly
                # written version. Keep both its recipe and version in that case:
                # deleting the version would make the active flow unreadable.
                preserve_new_version = False
                if active_rollback_failed and active_path is not None:
                    try:
                        current_active = json.loads(active_path.read_text(encoding="utf-8"))
                        preserve_new_version = current_active.get("version_id") == version_id
                    except (OSError, ValueError, AttributeError):
                        preserve_new_version = True  # Unknown pointer: do not delete its possible target.
                if preserve_new_version:
                    recovery_incomplete = True
                    logger.error("Kept flow version %s because the active pointer could not be rolled back", version_id)
                else:
                    recipe_rollback_failed = False
                    try:
                        _restore_flow_file(target_path, previous_recipe)
                    except OSError:
                        recipe_rollback_failed = True
                        recovery_incomplete = True
                        logger.exception("Could not roll back flow recipe %s", target_path)
                    if recipe_rollback_failed:
                        logger.error("Kept flow version %s so the unrecovered recipe can be reopened", version_id)
                    else:
                        try:
                            (_version_dir(project_dir) / f"{version_id}.json").unlink(missing_ok=True)
                        except OSError:
                            recovery_incomplete = True
                            logger.exception("Could not remove incomplete flow version %s", version_id)
            details = f"Failed to save flowchart: {e}"
            if recovery_incomplete:
                details += "; recovery incomplete: reopen the active flow and inspect saved versions"
            error_detail = format_error_response("ERR_UNKNOWN", details=details)
            if recovery_incomplete:
                error_detail["recovery_incomplete"] = True
            raise HTTPException(
                status_code=500,
                detail=error_detail,
            ) from e


@router.get("/pipelines")
def list_saved_pipelines(source_dataset_path: Optional[str] = None, request: Request = None):
    """List immutable saved flow revisions from the active project."""
    with _FLOW_SAVE_LOCK:
        return _list_saved_pipelines_unlocked(source_dataset_path, request)


def _list_saved_pipelines_unlocked(source_dataset_path: Optional[str], request: Request):
    if source_dataset_path:
        source = Path(source_dataset_path).expanduser().resolve()
        if not source.is_dir():
            raise HTTPException(status_code=422, detail="실제로 있는 데이터셋 폴더를 고르세요.")
        source_filter = str(source)
    else:
        source_filter = None
    project = get_current_project(request) if request is not None else None
    project_dir = Path(project["project_dir"]).resolve() if project else None
    active_id: Optional[str] = None
    if project_dir is not None:
        active_file = _active_flow_file(project_dir)
        try:
            active = json.loads(active_file.read_text(encoding="utf-8"))
            if (active.get("project_id") == project["id"]
                    and active.get("source_dataset_path") == project.get("source_dataset_dir")):
                active_id = active.get("version_id")
        except (OSError, ValueError, AttributeError):
            pass
    rows: List[Dict[str, Any]] = []
    for path in _version_dir(project_dir).glob("*.json"):
        try:
            record = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(record, dict) or not isinstance(record.get("pipeline"), dict):
                continue
            if source_filter is not None and record.get("source_dataset_path") != source_filter:
                continue
            pipeline = FlowchartPipeline.model_validate(record["pipeline"])
            rows.append({
                "version_id": record["version_id"],
                "pipeline_id": pipeline.id,
                "pipeline_hash": pipeline_sha256(pipeline),
                "name": pipeline.name,
                "recipe_task": record["recipe_task"],
                "source_dataset_path": record.get("source_dataset_path"),
                "saved_at": record["saved_at"],
                "created_at": record["saved_at"],
                "saved_at_ns": record.get("saved_at_ns", path.stat().st_mtime_ns),
                "node_count": len(pipeline.nodes),
                "model_count": sum(
                    flow_model_task(node) is not None for node in pipeline.nodes
                ),
                "is_active": record["version_id"] == active_id,
            })
        except (OSError, ValueError, KeyError) as exc:
            logger.warning("Skipping invalid saved flow version %s: %s", path, exc)
    rows.sort(key=lambda row: row["saved_at_ns"], reverse=True)
    latest: set[tuple[str, Optional[str]]] = set()
    for row in rows:
        key = (row["recipe_task"], row["source_dataset_path"])
        row["is_latest"] = key not in latest
        latest.add(key)
        del row["saved_at_ns"]
    return {"pipelines": rows, "total": len(rows)}


@router.put("/pipelines/{version_id}/activate")
def activate_saved_pipeline_version(
    version_id: str, source_dataset_path: str, request: Request,
    change_reason: Optional[str] = None,
    expected_version_id: Optional[str] = None,
):
    """Make a saved revision the active flow for this project and dataset (audited like a save; with
    ``expected_version_id``, refused when the active flow changed since it was shown)."""
    if change_reason is not None and (not isinstance(change_reason, str) or len(change_reason) > 2000):
        raise HTTPException(status_code=422, detail="변경 사유는 2000자 이하의 글이어야 합니다.")
    if not _valid_expected_version(expected_version_id):
        raise HTTPException(status_code=422, detail="expected_version_id는 저장된 플로우 버전 id이거나 비어 있어야 합니다.")
    if not re.fullmatch(r"[0-9a-f]{32}", version_id):
        raise HTTPException(status_code=404, detail="플로우 버전을 찾을 수 없습니다.")
    project = get_current_project(request)
    project_dir = Path(project["project_dir"]).resolve()
    requested_source = str(Path(source_dataset_path).expanduser().resolve())
    with _FLOW_SAVE_LOCK:
        path = _version_dir(project_dir) / f"{version_id}.json"
        if not path.is_file():
            raise HTTPException(status_code=404, detail="플로우 버전을 찾을 수 없습니다.")
        if requested_source != project.get("source_dataset_dir"):
            raise HTTPException(status_code=409, detail="선택한 플로우의 데이터셋이 현재 프로젝트의 데이터셋과 다릅니다.")
        try:
            record = json.loads(path.read_text(encoding="utf-8"))
            if (record.get("version_id") != version_id
                    or record.get("source_dataset_path") != requested_source):
                raise ValueError("Saved flow version belongs to another dataset.")
            task = record.get("recipe_task")
            if task not in ("detection", "anomaly", "segmentation", "classification", "mixed"):
                raise ValueError(f"Saved flow recipe {task!r} is unsupported.")
            pipeline = FlowchartPipeline.model_validate(record["pipeline"])
            ordered_linear_nodes(pipeline)
            if not _pipeline_matches_recipe(pipeline, task):
                raise ValueError("Saved flow model tasks do not match its recipe.")
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
            raise HTTPException(status_code=409, detail=f"저장된 플로우 버전이 올바르지 않습니다: {exc}") from exc
        parent_version, parent_pipeline = _active_version(project_dir)
        if _stale(expected_version_id, parent_version):
            raise HTTPException(status_code=409, detail="이 플로우가 표시된 뒤 적용 중인 플로우가 바뀌었습니다. 플로우를 다시 연 뒤 적용하세요.")
        active_path = _active_flow_file(project_dir)
        previous_active = active_path.read_bytes() if active_path.exists() else None
        _write_json(active_path, {
            "version_id": version_id,
            "project_id": project["id"],
            "labelset_id": project.get("active_labelset_id", "default"),
            "activated_at_ns": time.time_ns(),
            "recipe_task": task,
            "source_dataset_path": requested_source,
        })
        try:
            _audit_change(project, project_dir, request, action="activate", task=task, source=requested_source,
                          parent=parent_version, parent_pipeline=parent_pipeline, pipeline=pipeline,
                          version_id=version_id, reason=change_reason)
        except Exception as exc:
            _restore_flow_file(active_path, previous_active)
            raise HTTPException(status_code=500, detail=f"플로우를 적용하지 못했습니다. 변경 내역을 기록할 수 없었습니다 ({exc}).") from exc
    return {"status": "active", "version_id": version_id, "pipeline": pipeline}


@router.get("/changes")
def list_configuration_changes(request: Request, limit: int = Query(100, ge=1, le=1000)):
    """The project's inspection-rule changes, newest first, whether the record is intact, and the runtime release
    running now (a saved change reaches inspection only through an applied and acknowledged release)."""
    from backend.engine.config_audit import ConfigAuditStore, runtime_release_status
    project_dir = Path(get_current_project(request)["project_dir"]).resolve()
    store = ConfigAuditStore(project_dir)
    with _FLOW_SAVE_LOCK:
        active_version, active_pipeline = _active_version(project_dir)
    changes = store.list(limit)
    integrity = store.verify()
    runtime = runtime_release_status(project_dir)
    result = {"changes": changes, "integrity": integrity, "active_version_id": active_version, "runtime": runtime}
    return result


@router.get("/pipeline/active-version")
def get_active_version_id(request: Request) -> dict:
    """The project's active flow version (None when there is none): the base an editor's save is checked against."""
    with _FLOW_SAVE_LOCK:
        version_id, _ = _active_version(Path(get_current_project(request)["project_dir"]).resolve())
    return {"version_id": version_id}


@router.get("/pipeline/active/record")
def get_active_pipeline_record(request: Request, source_dataset_path: Optional[str] = None) -> dict:
    """The active graph with its version id, read together (an editor's save base must be the version it shows)."""
    with _FLOW_SAVE_LOCK:
        pipeline = _get_active_pipeline_unlocked(source_dataset_path, request)
        version_id, _ = _active_version(Path(get_current_project(request)["project_dir"]).resolve())
    return {"version_id": version_id, "pipeline": pipeline}


@router.post("/pipeline/diff")
def preview_pipeline_change(pipeline: FlowchartPipeline, request: Request, expected_version_id: Optional[str] = None) -> dict:
    """The inspection-rule difference a save of ``pipeline`` would record (from the active version), shown before the
    reason is asked; ``stale`` when the active flow is no longer ``expected_version_id``."""
    from backend.engine.flow_provenance import semantic_delta
    if not _valid_expected_version(expected_version_id):
        raise HTTPException(status_code=422, detail="expected_version_id는 저장된 플로우 버전 id이거나 비어 있어야 합니다.")
    with _FLOW_SAVE_LOCK:
        parent_version, parent_pipeline = _active_version(Path(get_current_project(request)["project_dir"]).resolve())
    delta = semantic_delta(parent_pipeline, pipeline)
    return {"parent_revision": parent_version, "stale": _stale(expected_version_id, parent_version),
            "semantic_delta": delta, "layout_only": bool(delta.get("layout_only"))}


@router.get("/pipelines/{version_id}", response_model=FlowchartPipeline)
def get_saved_pipeline_version(version_id: str, request: Request = None) -> FlowchartPipeline:
    """Open one saved revision without changing the current recipe."""
    if not re.fullmatch(r"[0-9a-f]{32}", version_id):
        raise HTTPException(status_code=404, detail="플로우 버전을 찾을 수 없습니다.")
    with _FLOW_SAVE_LOCK:
        path = _version_dir(_project_dir(request)) / f"{version_id}.json"
        if not path.is_file():
            raise HTTPException(status_code=404, detail="플로우 버전을 찾을 수 없습니다.")
        try:
            record = json.loads(path.read_text(encoding="utf-8"))
            pipeline = FlowchartPipeline.model_validate(record["pipeline"])
            ordered_linear_nodes(pipeline)
            return pipeline
        except (OSError, ValueError, KeyError) as exc:
            raise HTTPException(status_code=409, detail=f"저장된 플로우 버전이 올바르지 않습니다: {exc}") from exc


@router.get("/sample-images")
def get_sample_images(request: Request = None):
    """
    Returns candidate inspection images from operational folders and datasets
    for the Flowchart Studio UI Image Picker (Feature F30).
    """
    candidates: List[Dict[str, Any]] = []
    seen_paths = set()

    if request is None:
        search_dirs = [Path("./datasets"), Path("./projects")]
    else:
        project = get_current_project(request)
        search_dirs = [
            Path(path) for path in (project.get("source_dataset_dir"), project.get("dataset_dir"))
            if path
        ]

    for sdir in search_dirs:
        if not sdir.exists():
            continue
        for ext in [".png", ".jpg", ".jpeg", ".bmp", ".tif", ".tiff", ".webp"]:
            for f in sdir.glob(f"*{ext}"):
                if f.name.startswith("."):
                    continue
                p_str = str(f.resolve())
                if p_str in seen_paths:
                    continue
                seen_paths.add(p_str)
                try:
                    stat = f.stat()
                    if stat.st_size == 0:
                        continue
                    candidates.append({
                        "name": f.name,
                        "file_path": p_str,
                        "thumbnail_url": f"/api/dataset/thumbnail/preview?file_path={urllib.parse.quote(p_str)}",
                        "source": "dataset",
                        "size_bytes": stat.st_size,
                    })
                except Exception:
                    continue
                if len(candidates) >= 50:
                    break
            if len(candidates) >= 50:
                break
        if len(candidates) >= 50:
            break

    return {"images": candidates, "total": len(candidates)}


def _project_calibrations(project):
    """Measurement nodes find the project's spatial calibrations by reference (E03); the images' camera and setup are
    not known to this run, so results record that the unit claim was not checked against them."""
    from contextlib import nullcontext, ExitStack
    from backend.engine.spatial_calibration import calibration_scope, project_calibration_store
    if not project:
        return nullcontext()
    from backend.engine.fixture_flow import fixture_scope, project_fixtures
    stack = ExitStack()
    stack.enter_context(calibration_scope(project_calibration_store(project).load))
    stack.enter_context(fixture_scope(project_fixtures(project).load))
    return stack


def _partial_owner(request, project):
    account = getattr(request.state, 'account_user', None)
    context = getattr(request.state, 'project_context', None)
    registry = getattr(request.app.state, 'context_registry', None)
    if (not isinstance(account, dict) or not isinstance(account.get('id'), str)
            or context is None or registry is None
            or context.actor_id != account['id'] or context.project_id != project['id']
            or context.workspace_id != registry.workspace_id):
        raise HTTPException(401, '로그인한 상태에서 프로젝트를 연 뒤 요청해야 합니다.')
    return (registry.workspace_id, account['id'], project['id'],
            str(Path(project['project_dir']).resolve()))


def _partial_binding(req, project):
    if (req.pipeline is None or req.execution_target != 'local' or req.device != 'cpu'
            or req.compute_profile_id is not None or not req.stop_node_id):
        raise HTTPException(422, '부분 검사는 이 컴퓨터의 CPU로 실행하도록 지정해서 준비하세요.')
    if req.project_id != project['id']:
        raise HTTPException(409, '이 부분 검사는 다른 프로젝트의 것입니다.')
    try:
        ordered_linear_nodes(req.pipeline)
        debug_ancestor_ids(req.pipeline, req.stop_node_id)
        selected = Path(req.image_path).expanduser().resolve(strict=True)
        roots = [Path(project[key]).expanduser().resolve()
                 for key in ('project_dir','dataset_dir','source_dataset_dir') if project.get(key)]
        if not any(selected.is_relative_to(root) for root in roots):
            raise ValueError('Partial inspection image is outside the original project')
        from backend.engine.flow_partial_runs import image_identity
        image, digest = image_identity(selected)
        if Path(image) != selected:
            raise ValueError('Partial inspection image path changed before hashing')
        from backend.engine.flow_provenance import semantic_sha256
        return {'semantic_sha256':semantic_sha256(req.pipeline),
                'image_path':image, 'image_sha256':digest, 'image_id':req.image_id,
                'stop_node_id':req.stop_node_id, 'execution_target':'local', 'device':'cpu',
                'project_source':{key:project.get(key) for key in (
                    'id','project_dir','models_dir','source_dataset_dir','active_labelset_id','task')}}
    except (OSError, TypeError, ValueError) as exc:
        raise HTTPException(422, str(exc)) from exc


@router.post('/partial-runs/prepare')
def prepare_partial_run(req: FlowchartRunRequest, request: Request):
    from backend.engine.flow_partial_runs import registry_for
    if req.partial_run_id is not None:
        raise HTTPException(422, '부분 검사 권한은 이 서버가 발급한 것만 쓸 수 있습니다.')
    project = get_current_project(request)
    return registry_for(request.app).prepare(_partial_owner(request, project), _partial_binding(req, project))


@router.get('/partial-runs/{run_id}')
def partial_run_terminal(run_id: str, request: Request):
    from backend.engine.flow_partial_runs import registry_for
    project = get_current_project(request)
    return registry_for(request.app).owned(run_id, _partial_owner(request, project)).snapshot()


@router.post('/partial-runs/{run_id}/cancel')
def cancel_partial_run(run_id: str, request: Request):
    from backend.engine.flow_partial_runs import registry_for
    project = get_current_project(request)
    return registry_for(request.app).owned(run_id, _partial_owner(request, project)).cancel()


def _run_prepared_partial(req, request):
    from backend.engine.flow_partial_runs import registry_for
    if request is None:
        raise HTTPException(401, '로그인한 상태에서 보낸 부분 검사 요청만 받을 수 있습니다.')
    project = get_current_project(request)
    row = registry_for(request.app).owned(req.partial_run_id, _partial_owner(request, project))
    row.consume(_partial_binding(req, project))
    try:
        cancellation = None
        with partial_run_scope(row):
            try:
                # Re-enter the unchanged original business path with no second
                # capability consumption. This returns only after all original
                # executor/engine/device/compute-lease finally paths unwind.
                result = run_flowchart(req.model_copy(update={'partial_run_id':None}), request)
            except FlowchartPartialCancelled as exc:
                cancellation = exc
        if cancellation is not None:
            return row.cancelled_after_unwind(cancellation)
        return row.finish(result, _partial_binding(req, get_current_project(request)))
    except BaseException as exc:
        # A real fault, including one concurrent with cancel, stays failed.
        row.failed_after_unwind(exc)
        raise


@router.post("/run")
def run_flowchart(req: FlowchartRunRequest, request: Request = None):
    """
    Runs either original-resolution tiled segmentation or detector ROI inspection.
    A local result image is returned as a bounded preview; excessive tile counts
    yield REVIEW without pretending that the source image was inspected.
    """
    if req.partial_run_id is not None:
        return _run_prepared_partial(req, request)
    try:
        project = get_current_project(request) if request is not None else None
        if req.project_id is not None and (not project or req.project_id != project["id"]):
            raise HTTPException(status_code=409, detail="요청을 받기 전에 프로젝트가 바뀌었습니다. 현재 프로젝트에서 다시 실행하세요.")
        if req.pipeline is not None:
            pipeline = req.pipeline
        elif request is not None:
            with _FLOW_SAVE_LOCK:
                active_file = _active_flow_file(Path(project["project_dir"]))
                if active_file.is_file():
                    active = json.loads(active_file.read_text(encoding="utf-8"))
                    source = project.get("source_dataset_dir")
                    if active.get("project_id") != project["id"] or active.get("source_dataset_path") != source:
                        raise HTTPException(status_code=409, detail="적용 중인 플로우가 다른 데이터셋의 것입니다. 현재 데이터셋의 플로우를 적용하세요.")
                    pipeline = get_saved_pipeline_version(active["version_id"], request=request)
                else:
                    pipeline = get_pipeline(
                        inspection_task=project["task"],
                        source_dataset_path=project.get("source_dataset_dir"),
                        request=request,
                    )
        else:
            pipeline = get_pipeline()
        try:
            ordered_nodes = ordered_linear_nodes(pipeline)
            debug_scope = debug_ancestor_ids(pipeline, req.stop_node_id)
            if req.stop_node_id and req.execution_target == "model_compute":
                raise HTTPException(422, "노드 디버그는 실행할 컴퓨터 또는 서버 프로필을 명시적으로 선택하세요.")
            ordered_nodes = [node for node in ordered_nodes if node.id in debug_scope]
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        if not req.image_path or not Path(req.image_path).is_file():
            raise HTTPException(status_code=422, detail="플로우를 실행하려면 먼저 실제로 있는 검사 이미지를 고르세요.")
        if project is not None:
            image=Path(req.image_path).expanduser().resolve()
            roots=[Path(project[key]).expanduser().resolve() for key in ('project_dir','dataset_dir','source_dataset_dir') if project.get(key)]
            if not any(image.is_relative_to(root) for root in roots):
                raise HTTPException(422,'검사 이미지는 현재 프로젝트 안이나 등록된 데이터셋 안에서 고르세요.')
            req.image_path=str(image)
        if req.compute_profile_id:
            raise HTTPException(422, 'SSH 원격 실행은 지원하지 않습니다.')
        verified_checkpoints: Dict[tuple[str, str], Path] = {}
        for node in ordered_nodes:
            if flow_model_task(node) is None:
                continue
            job_id = node.data.model_job_id
            if not job_id:
                raise HTTPException(status_code=409, detail=f"{node.data.label} 노드에 모델이 연결되어 있지 않습니다. 학습을 끝낸 모델을 고르세요.")
            if job_id.startswith("geti:"):
                raise HTTPException(409, "Geti 모델 지원이 종료되었습니다. 검사 흐름에서 모델을 다시 연결하세요.")
            known_job = training_job_manager.get_job(job_id)
            if known_job is not None and known_job.status != "completed":
                raise HTTPException(
                    status_code=409,
                    detail=f"{node.data.label} 노드의 모델 학습 상태가 {known_job.status}입니다. 학습이 끝난 뒤 다시 실행하세요.",
                )
            expected_task = flow_model_task(node)
            checkpoint = (
                trusted_checkpoint(job_id, project_models_dir=project["models_dir"])
                if project is not None else _ENGINE._resolve_checkpoint(job_id, expected_task)
            )
            if checkpoint is None:
                raise HTTPException(status_code=409, detail=f"{node.data.label} 노드의 학습한 모델을 찾을 수 없습니다.")
            if project is not None and not _matches_source_dataset(
                checkpoint.parent, project.get("source_dataset_dir"), expected_task,
            ):
                raise HTTPException(status_code=409, detail=f"{node.data.label} 노드의 모델이 현재 데이터셋으로 학습한 것이 아닙니다.")
            try:
                metadata = torch.load(checkpoint, map_location="cpu", weights_only=True)
                actual_task = str(metadata.get("task", "")).lower()
                if actual_task != expected_task or "model_state_dict" not in metadata:
                    raise ValueError(f"Expected {expected_task}, found {actual_task or 'unknown'}")
            except Exception as exc:
                raise HTTPException(status_code=409, detail=f"{node.data.label} 노드에 이 모델을 쓸 수 없습니다: {exc}") from exc
            if (checkpoint.parent / 'remote_job.json').exists():
                raise HTTPException(409, '이전 원격 모델의 출처를 확인할 수 없습니다.')
            verified_checkpoints[(job_id, expected_task)] = checkpoint.resolve()

        if req.execution_target == "local":
            from backend.engine.runtime_device import resolve_runtime_device
            from backend.engine.shared_scheduler import compute_lease_scope
            try:
                device = resolve_runtime_device(req.device)
            except ValueError as exc:
                raise HTTPException(status_code=422, detail=str(exc)) from exc
            try:
                with compute_lease_scope(f"flow_{uuid.uuid4().hex}", str(device)):
                    engine = _local_execution_engine(device)
                    with verified_checkpoint_scope(verified_checkpoints), _project_calibrations(project):
                        result = local_debug_run(_DEBUG_RUN_CACHE, engine, pipeline, req.image_path,
                            req.image_id, req.stop_node_id, project, verified_checkpoints)
            except ValueError as exc:
                raise HTTPException(status_code=409, detail=str(exc)) from exc
            return {**result, "execution_target": "local", "execution_device": str(device), "compute_profile_id": None}
        execution_engine = _ENGINE
        with verified_checkpoint_scope(verified_checkpoints), _project_calibrations(project):
            result = execution_engine.execute(
                pipeline=pipeline,
                image_path=req.image_path,
                image_id=req.image_id,
            )
        return {**result, "execution_target": "model_compute", "execution_device": str(execution_engine.device),
                "compute_profile_id": None}
    except FlowchartPartialCancelled:
        raise
    except HTTPException:
        raise
    except Exception as e:
        logger.exception("Error executing flowchart pipeline: %s", e)
        raise HTTPException(
            status_code=500,
            detail=format_error_response("ERR_UNKNOWN", details=f"Flowchart execution error: {e}"),
        )
