"""Common first-use preparation and same-job reopen inventory."""
import re
import sqlite3
from pathlib import Path
from typing import Literal
from fastapi import APIRouter,HTTPException,Request
from pydantic import BaseModel,ConfigDict,Field
from backend.api.routes_project import get_current_project
from backend.engine.training_workspace import model_readiness,import_pretrained_weight,imported_weight

router=APIRouter(prefix='/api/training-workspace',tags=['training-workspace'])

class ReadinessRequest(BaseModel):
    model_config=ConfigDict(extra='forbid')
    task:str
    model:str
    device:Literal['auto','cpu','mps','cuda']='cpu'
    pretrained_checkpoint:str|None=None
    compute_profile_id:str|None=None
    preset:Literal['fast','precision']='fast'
    config_overrides:dict=Field(default_factory=dict)
    family_dataset_path:str|None=None
    warm_start_job_id:str|None=None

_HANGUL=re.compile('[가-힣]')
# The step-3 card shows every action below as the person's next step: a Korean reason and what to do, never an internal
# English message (a detection project with no saved split raised the loader's 'images_dir and annotation_file must be
# specified for DetectionDataset' here). A Korean refusal is kept as it is.
DATA_UNREADABLE='저장된 학습·검증 분할을 읽지 못했습니다. 1단계에서 이미지 폴더를 확인하고 분할을 저장한 뒤 다시 확인하세요.'
PARENT_UNCHECKED='이어 학습할 이전 모델이나 학습 데이터를 확인하지 못했습니다. 이전 모델 선택을 해제하거나 1단계에서 데이터를 다시 확인하세요.'
SERVER_RUNTIME_UNCHECKED='선택한 서버의 학습 실행 환경을 확인하지 못했습니다. 서버 관리에서 연결과 필요한 패키지를 확인하세요.'
SERVER_WEIGHTS_UNCHECKED='서버의 사전학습 가중치를 확인하지 못했습니다. 서버 연결과 캐시 폴더를 확인하세요.'

def readable_action(exc,fallback,detail=False):
    """`detail` keeps a library's own words (a missing package, a server path) after the Korean sentence, as the other
    refusals do; a local loader message is left out, since it names nothing the person can act on."""
    message=str(exc.detail) if isinstance(exc,HTTPException) else str(exc)
    if _HANGUL.search(message):return message
    return f'{fallback} ({message})' if detail and message else fallback


def input_readiness(project,task):
    if not project.get('source_dataset_dir') or task not in {'classification','segmentation','detection','anomaly'}:
        return None,[]
    from backend.engine.dataset_loaders import inspect_dataset,_classification_split_assignments
    from backend.engine.team_data import training_readiness
    try:
        review=training_readiness(project,Path(project['source_dataset_dir']))
        source=Path(project['source_dataset_dir']).resolve()
        assignments=_classification_split_assignments(source)
        if assignments is not None:
            from backend.engine.grouped_dataset_views import source_image_paths
            available={str(path) for path in source_image_paths(source,task)}
            missing=set(assignments)-available
            if missing:raise ValueError('저장된 분할의 원본 이미지가 없습니다. 데이터·분할을 다시 확인하세요.')
            counts={part:sum(partition==part for partition in assignments.values()) for part in ('train','val','test')}
        else:
            counts=dict(inspect_dataset(source,task).split_counts)
        actions=[] if review['ready'] else list(review['blockers'])
        if counts.get('train',0)==0:actions.append('현재 검수 정책·분할에서 학습 이미지가 없습니다. 학습 분할의 라벨을 검수하세요.')
        if counts.get('val',0)==0:actions.append('현재 검수 정책·분할에서 검증 이미지가 없습니다. 검증 분할의 라벨을 검수하세요.')
        return {'split_counts':counts,'review_eligibility_sha256':review['eligibility_sha256']},actions
    except (ValueError,OSError,RuntimeError) as exc:
        return {'split_counts':{}},[readable_action(exc,DATA_UNREADABLE)]

def task_record(record):
    """Execution controls and saved model selection use separate exact identities."""
    launch=record.launch_spec or {}
    return {'kind':'training','job_id':record.job_id,'execution_job_id':record.job_id,
        'model_id':launch.get('local_model_id',record.job_id),'task':record.task,'status':record.status,'phase':record.phase,
        'source_dataset_path':record.source_dataset_path,'dataset_path':(record.dataset_binding or {}).get('family_dataset_path') or launch.get('family_dataset_path') or record.dataset_path,
        'training_provenance':record.dataset_binding or {},'compute_profile_id':record.remote_profile_id,
        'current_epoch':record.current_epoch,'total_epochs':record.total_epochs,'error':record.error}

@router.post('/readiness')
def readiness(body:ReadinessRequest,request:Request):
    project=get_current_project(request)
    from backend.engine.model_catalog import model_family_catalog
    family=next((row for row in model_family_catalog()['families'] if row['task']==body.task),None)
    allowed=set(family['architectures']) if family else set()
    if body.task=='anomaly':allowed.update(('dinov3_vits16','dinov3_vitb16','dinov3_vitl16'))
    if body.model not in allowed:raise HTTPException(422,'이 작업 종류에서 지원하지 않는 모델입니다. 모델 목록에서 지원하는 모델을 고르세요.')
    actual_model=body.config_overrides.get('anomaly_backbone','dinov3_vits16') if body.task=='anomaly' and body.model=='dino_synthetic' else body.model
    checkpoint=body.pretrained_checkpoint or body.config_overrides.get('pretrained_checkpoint') or imported_weight(project,body.task,actual_model)
    inputs,input_actions=input_readiness(project,body.task)
    if body.compute_profile_id:
        raise HTTPException(422, 'SSH 원격 학습은 지원하지 않습니다. 원격 프로필을 해제하고 다시 학습하세요.')
    # 'auto' is what local training does without a device: CUDA, then Apple MPS, then CPU. Report that device (F-20).
    device=body.device
    if device=='auto':
        from backend.engine.device import get_device
        resolved=get_device('auto');device='cuda' if resolved.type=='cuda' else resolved.type
    result=model_readiness(body.task,actual_model,device,checkpoint)
    result['runtime']['auto']=body.device=='auto'
    from backend.engine.model_execution import resolve_training_input,resolve_training_parent
    try:
        if body.family_dataset_path or body.warm_start_job_id:
            dataset=resolve_training_input(project,body.task,body.family_dataset_path)
            result['prepared_dataset_path']=str(dataset)
            parent=resolve_training_parent(project,body.warm_start_job_id,body.task,dataset,body.preset,body.config_overrides)
            if parent:
                result['weights']={'state':'parent_verified','sha256':parent.checkpoint_sha256,'content_verified':False}
                result['next_actions']=[action for action in result['next_actions'] if action!='import_official_weights']
                result['ready']=result['runtime']['available'] and not result['dependencies']['missing']
    except (ValueError,OSError,RuntimeError,HTTPException) as exc:
        result['ready']=False;result['next_actions'].append(readable_action(exc,PARENT_UNCHECKED,detail=True))
    if input_actions:
        result['ready']=False;result['next_actions'].extend(input_actions)
    return {**result,'selected_checkpoint_path':checkpoint,'target':{'kind':'local','id':None},'training_started':False,'input':inputs}

@router.get('/readiness')
def readiness_read(request:Request,task:str,model:str,device:Literal['auto','cpu','mps','cuda']='auto',preset:Literal['fast','precision']='fast',pretrained_checkpoint:str|None=None):
    """The same read-only local check as POST, for the step-3 card to run by itself without counting as a write (A5)."""
    return readiness(ReadinessRequest(task=task,model=model,device=device,preset=preset,pretrained_checkpoint=pretrained_checkpoint),request)

@router.get('/tasks')
def tasks(request:Request):
    project=get_current_project(request);models=Path(project['models_dir']);source=project.get('source_dataset_dir','');labelset=project.get('active_labelset_id','default')
    from backend.api import routes_training,routes_automated_training
    from backend.engine.shared_scheduler import shared_leases
    rows=[];errors=[]
    try:reserved={row['job_id'] for row in routes_training.training_job_manager._leases.list()}
    except (OSError,sqlite3.Error):reserved=None  # release is then never claimed
    records=routes_training.training_job_manager.list_jobs()
    known={record.job_id for record in records}
    # A restarted backend can have only the durable ledger for an interrupted
    # or failed preparation. Keep the same scoped ID; reading never relaunches it.
    records+= [record for record in routes_training._ledger_readback(request) if record.job_id not in known]
    for record in records:
        binding=record.dataset_binding or {}
        if not Path(record.output_dir).resolve().is_relative_to(models.resolve()) or record.source_dataset_path!=source or binding.get('labelset_id','default')!=labelset:continue
        rows.append({**task_record(record),'observation':routes_training._job_observation(record,reserved)})  # S1-04
    # Saved completion uses the existing hash/source verifier; reading does not launch work.
    for folder in models.glob('job_*'):
        if any(row.get('job_id')==folder.name for row in rows):continue
        record=routes_training._completed_receipt_record(folder.name,request)
        if record:rows.append({**task_record(record),'observation':routes_training._job_observation(record,reserved)})
    try:
        for row in routes_automated_training.jobs(request)['jobs']:
            if row.get('source_dataset_path')==source and (row.get('training_provenance') or {}).get('labelset_id','default')==labelset:rows.append({**row,'kind':'automated'})
    except (HTTPException,ValueError,OSError,KeyError) as exc:errors.append({'kind':'automated','message':str(exc)})
    try:
        from backend.api.routes_model_comparisons import task_center_comparisons
        rows.extend(task_center_comparisons(request, project, errors))
    except (HTTPException,ValueError,OSError,KeyError,sqlite3.Error) as exc:
        errors.append({'kind':'model_comparison','message':str(exc)})
    from backend.engine.labeling_tasks import list_jobs as labeling_jobs
    for row in labeling_jobs(project):
        if row.get('labelset_id','default')!=labelset:continue
        rows.append({**row,'kind':'labeling-batch' if row.get('kind')=='candidate_batch' else 'labeling-feature',
            'job_id':row['id'],'task':'labeling','source_dataset_path':row['source_dataset_dir'],
            'training_provenance':{'labelset_id':row.get('labelset_id','default')},'cancel_supported':True})
    try:
        from backend.api.routes_inspections import list_runs
        for row in list_runs(request,source_folder=source)['runs']:
            rows.append({**row,'kind':'inspection','job_id':row['run_id'],'source_dataset_path':row['source_folder'],
                'compute_profile_id':(row.get('execution_config') or {}).get('compute_profile_id'),
                'scope_kind':'project','cancel_supported':False,'status_url':'/api/inspections/runs/'+row['run_id']})
    except (HTTPException,ValueError,OSError,KeyError) as exc:errors.append({'kind':'inspection','message':str(exc)})
    try:
        from backend.engine.product_delivery import optimization_records,package_library
        for row in optimization_records(project):
            receipt=(row.get('options') or {}).get('input_receipt') or {}
            if receipt.get('source_dataset_path')!=source:continue
            rows.append({**row,'kind':'optimization','task':'runtime_optimization','source_dataset_path':source,
                'scope_kind':'project','cancel_supported':True,'status_url':'/api/export/flow/optimization-jobs/'+row['job_id']})
        for row in package_library(project)['packages']:
            if not row.get('scope_matches',False):continue
            rows.append({**row,'kind':'export','job_id':row['package_id'],'task':row.get('recipe_task','export'),
                'status':'completed' if row.get('integrity')=='verified' else 'unverified','source_dataset_path':source,
                'scope_kind':'project','cancel_supported':False})
    except (ImportError,HTTPException,ValueError,OSError,KeyError,TypeError) as exc:errors.append({'kind':'delivery','message':str(exc)})
    # E08: data jobs share the same ledger and task center, scoped to their creator/project.
    try:
        from backend.api.routes_dataset_imports import _scope, _jobs, _backup_jobs, _restore_jobs
        from backend.engine.job_store import ledger
        context, project_key, _ = _scope(request)
        store = ledger()
        records = store.active() + store.ended('dataset_import', project_key, ('completed', 'failed', 'aborted', 'interrupted')) + store.ended('project_backup', project_key, ('completed', 'failed', 'aborted', 'interrupted')) + store.ended('project_restore', project_key, ('completed', 'failed', 'aborted', 'interrupted'))
        for record in records:
            if record['project_key'] != project_key or record['actor_id'] != context.actor_id or record['kind'] not in ('dataset_import', 'project_backup', 'project_restore'):
                continue
            view = _jobs(request).view(record['id'], project_key) if record['kind'] == 'dataset_import' else (_restore_jobs() if record['kind']=='project_restore' else _backup_jobs()).view(record['id'], project_key, context.actor_id)
            if record['kind']=='project_backup':
                from backend.local_host.projects import native_backup_view
                view=native_backup_view(request,view)
            operation = view.get('operation', view)
            rows.append({**view, 'kind': record['kind'], 'status': view['state'], 'task': record['kind'],
                'scope_kind': 'project', 'source_dataset_path': source, 'phase': (view.get('progress') or {}).get('phase', view['state']),
                'data_operation': operation})
    except (ValueError, OSError, KeyError, sqlite3.Error) as exc:
        errors.append({'kind': 'data_operations', 'message': str(exc)})
    try:reservations=[{k:v for k,v in row.items() if k!='owner'} for row in shared_leases().list() if row.get('project_id')==project['id'] or any((item.get('job_id') or item.get('search_id'))==row['job_id'] for item in rows)]
    except (ValueError,OSError,sqlite3.Error) as exc:reservations=None;errors.append({'kind':'reservations','message':str(exc)})
    # The inventory envelope uses an empty string for no dataset; the stored source and row filters stay unchanged.
    return {'tasks':rows,'reservations':reservations,'errors':errors,'source_dataset_path':'' if source is None else source,'labelset_id':labelset}


class WeightImportRequest(ReadinessRequest):
    expected_sha256:str|None=None

@router.post('/import-weights')
def import_weights(body:WeightImportRequest,request:Request):
    if not body.pretrained_checkpoint:raise HTTPException(422,'가져올 사전학습 가중치 파일이 없습니다. 파일을 고른 뒤 가져오기를 다시 누르세요.')
    readiness(body,request)
    try:return import_pretrained_weight(get_current_project(request),body.task,body.model,body.pretrained_checkpoint,body.expected_sha256)
    except (ValueError,OSError) as exc:raise HTTPException(422,str(exc)) from exc


class WeightPrefetchRequest(BaseModel):
    model_config=ConfigDict(extra='forbid')
    model:str

@router.post('/prefetch-weights')
def prefetch_weights(body:WeightPrefetchRequest,request:Request):
    """Start downloading the model's official weights now instead of during the first training (F-12/A5)."""
    get_current_project(request)
    from backend.engine.weights_prefetch import start_prefetch
    try:return start_prefetch(body.model)
    except ValueError as exc:raise HTTPException(422,str(exc)) from exc

@router.get('/prefetch-weights')
def prefetch_weights_status(model:str,request:Request):
    get_current_project(request)
    from backend.engine.weights_prefetch import prefetch_status
    return prefetch_status(model)
