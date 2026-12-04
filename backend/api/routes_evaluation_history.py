"""Project-scoped immutable evaluation history for every model family."""
from pathlib import Path
from typing import Literal
import re
import json
from fastapi import APIRouter, Request, HTTPException
from pydantic import BaseModel
from backend.api.routes_project import get_current_project
from backend.api.routes_model_comparisons import _scope, _fingerprint, _sha256
from backend.api.routes_evaluation import run_or_load_evaluation
from backend.engine.evaluation_history import EvaluationHistory

router=APIRouter(prefix='/api/evaluation',tags=['evaluation-history'])
HistoryTask=Literal['classification','detection','segmentation','anomaly',]
class ReevaluateRequest(BaseModel):
    source_dataset_path:str
    task:HistoryTask
    job_id:str
    dataset_path:str|None=None


def history_store(project):return EvaluationHistory(Path(project['project_dir'])/'reports'/'evaluations')


def history_scope(request,source_dataset_path,task):
    project=get_current_project(request)
    source=Path(source_dataset_path).expanduser().resolve()
    if not source.is_dir() or not project.get('source_dataset_dir') or source!=Path(project['source_dataset_dir']).resolve():
        raise HTTPException(409,'Evaluation source differs from active project')
    return project,source


@router.post('/reevaluate')
def reevaluate(payload:ReevaluateRequest,request:Request):
    project,source=history_scope(request,payload.source_dataset_path,payload.task)
    from backend.api.routes_model_comparisons import _model
    model = _model(project, source, payload.task, payload.job_id)
    if model is None: raise HTTPException(409, 'Reevaluation requires a completed source-bound model in the active project')
    from backend.api import routes_dataset
    fingerprint = _fingerprint(source)
    dataset = source
    if (payload.task in ('detection','segmentation') and routes_dataset._paired_labelme_images(source)
            and not routes_dataset._read_split_manifest(source)):
        import uuid
        dataset = Path(project['reports_dir']) / 'reevaluation_inputs' / uuid.uuid4().hex
        assignments = routes_dataset._read_split_manifest(source)
        from backend.engine.annotation_storage import scoped_annotation_root
        if payload.task == 'detection':
            from backend.engine.labelme_detection_preparation import prepare_labelme_detection as prepare
        else:
            from backend.engine.labelme_preparation import prepare_labelme_segmentation as prepare
        prepare(source,dataset,image_size=256,assignments=assignments,require_complete_assignments=bool(assignments),annotation_root=scoped_annotation_root(routes_dataset.STUDIO_ANNOTATIONS_DIR))
    if _fingerprint(source) != fingerprint: raise HTTPException(409, 'Evaluation source changed during preparation')
    return run_or_load_evaluation(job_id=payload.job_id,dataset_path=str(dataset),force_recompute=True,source_dataset_path=str(source),source_task=payload.task,allow_source_revision=True)

@router.get('/history')
def history(request:Request,source_dataset_path:str,task:HistoryTask,job_id:str|None=None,product:str|None=None,lot:str|None=None,labelset_id:str|None=None):
    project,source=history_scope(request,source_dataset_path,task)
    from backend.engine.project_labelsets import load_labelsets
    if labelset_id and labelset_id not in {row['id'] for row in load_labelsets(Path(project['project_dir']))['labelsets']}:raise HTTPException(404,'Label set not found in this project')
    try:items=[row for row in history_store(project).list(job_id,labelset_id) if row['binding']['source_dataset_path']==str(source) and row['result']['task']==task]
    except ValueError as exc:raise HTTPException(409,str(exc))
    if product is not None or lot is not None:
        items=[row for row in items if any((product is None or sample.get('product')==product) and (lot is None or sample.get('lot')==lot) for sample in row['result'].get('test_predictions',[]))]
    return {'items':items,'total':len(items)}

@router.get('/history/{evaluation_id}')
def read_history(evaluation_id:str,request:Request,source_dataset_path:str,task:HistoryTask):
    project,source=history_scope(request,source_dataset_path,task)
    try:row=history_store(project).get(evaluation_id)
    except FileNotFoundError:raise HTTPException(404,'Evaluation history not found')
    except ValueError as exc:raise HTTPException(409,str(exc))
    if row['binding']['source_dataset_path']!=str(source) or row['result']['task']!=task:raise HTTPException(404,'Evaluation belongs to another source/task')
    return row


@router.get('/history/{evaluation_id}/evidence-image')
def evaluation_image(evaluation_id:str, request:Request, source_dataset_path:str, task:HistoryTask, image_path:str):
    record = read_history(evaluation_id, request, source_dataset_path, task)
    rows = [row for row in record['result'].get('test_predictions', []) if row.get('file_path') == image_path]
    if len(rows) != 1:
        raise HTTPException(404, 'Image does not identify exactly one saved evaluation sample')
    expected = rows[0].get('image_sha256')
    if not isinstance(expected, str) or not re.fullmatch('[0-9a-f]{64}', expected):
        raise HTTPException(409, 'This saved evaluation has no captured source image hash')
    from backend.engine.evidence_image import verified_preview
    try:
        preview = verified_preview(image_path, Path(record['binding']['source_dataset_path']), expected)
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    return {'evaluation_id': evaluation_id, **preview}
