"""Local compute inventory and reservation readback."""

from __future__ import annotations


from fastapi import APIRouter, HTTPException, Request
from pathlib import Path


router = APIRouter(prefix="/api/compute", tags=["compute"])


def _administrator(request):
    account=getattr(getattr(request,'state',None),'account_user',None)
    if account and not account['administrator']:raise HTTPException(403,'Server administrator permission required for compute inventory')


def _project(request):
    from backend.api.routes_project import get_current_project
    return get_current_project(request)


def _owned(record,project):
    return record is not None and Path(record.output_dir).resolve().is_relative_to(Path(project['models_dir']).resolve())


def _row(record):
    import sqlite3
    from backend.api.routes_training import _job_observation, training_job_manager
    try:
        reserved = {row['job_id'] for row in training_job_manager._leases.list()}
    except (OSError, sqlite3.Error):
        reserved = None
    launch=record.launch_spec or {}
    waiting=sorted((row for row in training_job_manager.list_jobs()
        if row.status=='queued' and row.remote_profile_id and (
            (launch.get('project_id') is not None and (row.launch_spec or {}).get('project_id')==launch['project_id'])
            or (launch.get('project_id') is None and Path(row.output_dir).parent==Path(record.output_dir).parent))),
        key=lambda row:(-(row.launch_spec or {}).get('priority',0),row.start_time,row.job_id))
    position=next((i for i,row in enumerate(waiting,1) if row.job_id==record.job_id),None)
    return {'job_id':record.job_id,'execution_job_id':record.job_id,'model_id':(record.launch_spec or {}).get('local_model_id',record.job_id),'task':record.task,'operation':(record.launch_spec or {}).get('operation','train'),
            'status':record.status,'phase':record.phase,'compute_profile_id':record.remote_profile_id,
            'current_epoch':record.current_epoch,'total_epochs':record.total_epochs,'current_step':record.current_step,
            'total_steps':record.total_steps,'metrics':record.metrics,'best_metric':record.best_metric,'error':record.error,
            'observation':_job_observation(record,reserved),
            'priority':launch.get('priority',0),'budget':{'max_runtime_s':launch['max_runtime_s']} if launch.get('max_runtime_s') is not None else {},
            'queue_position':position,'wait_reason':('device_reserved' if record.phase=='resource_reserved' else 'priority') if record.status=='queued' else None,
            'stop_reason':(record.result or {}).get('stop_reason'),
            'submitted_at':record.start_time,'dataset_path':(record.dataset_binding or {}).get('family_dataset_path') or (record.launch_spec or {}).get('family_dataset_path') or record.dataset_path,'source_dataset_path':record.source_dataset_path,'training_provenance':record.dataset_binding or {}}


@router.get("/reservations")
def reservations(request:Request=None):
    from backend.engine.shared_scheduler import shared_leases
    import time
    rows = shared_leases().list()
    account=getattr(getattr(request,'state',None),'account_user',None)
    if account:
        project=_project(request)
        rows=[{key:value for key,value in row.items() if key!='owner'} for row in rows if row.get('project_id')==project['id']]
    return {"reservations": [{**row, "expired": row["expires"] < time.time(), "requires_reconciliation": bool(row["remote"] and (row["uncertain"] or row["expires"] < time.time()))} for row in rows]}


@router.get('/capabilities')
def capabilities():
    from backend.engine.automated_trials import _RUNNERS
    return {'training_tasks': list(_RUNNERS), 'distributed_tasks': []}


@router.get('/devices')
def devices(request:Request):
    _administrator(request)
    from backend.engine.compute_inventory import device_inventory
    from backend.engine.shared_scheduler import shared_leases
    observed=device_inventory();leases=shared_leases()
    if observed['devices']:
        try:leases.configure_devices('local-compute',observed['devices'])
        except ValueError as exc:observed['prerequisite']=str(exc)
    return {'local':observed,'observed_remote':leases.devices()}


@router.get('/inputs')
def inputs(task:str,request:Request):
    project=_project(request);root=Path(project['dataset_dir'])
    names={}
    if task not in names:return {'inputs':[{'dataset_path':project.get('source_dataset_dir'),'name':'프로젝트 원본'}] if project.get('source_dataset_dir') else []}
    rows=[]
    if root.is_dir() and not root.is_symlink():
        for path in sorted(root.rglob(names[task])):
            if not path.is_symlink() and path.resolve().is_relative_to(root.resolve()):rows.append({'dataset_path':str(path.parent),'name':str(path.parent.relative_to(root))})
    return {'inputs':rows}


@router.get('/jobs')
def jobs(request:Request):
    from backend.api.routes_training import training_job_manager
    project=_project(request)
    return {'jobs':[_row(row) for row in training_job_manager.list_jobs() if _owned(row,project)]}


def _job(job_id,request):
    from backend.api.routes_training import training_job_manager
    record=training_job_manager.get_job(job_id)
    if not _owned(record,_project(request)):raise HTTPException(404,'Compute job not found in the active project')
    return record,training_job_manager


def _control_role(record,request):
    account=getattr(request.state,'account_user',None)
    if not account:return
    role=request.app.state.accounts.project_role(account['id'],_project(request)['id'])
    allowed={'owner','reviewer','trainer'}|({'labeler'} if (record.launch_spec or {}).get('operation')=='label' else set())
    if role not in allowed:raise HTTPException(403,'This project role cannot control this compute task')


@router.get('/jobs/{job_id}')
def job_status(job_id:str,request:Request):return _row(_job(job_id,request)[0])


@router.post('/jobs/{job_id}/cancel')
def cancel_job(job_id:str,request:Request):
    record,manager=_job(job_id,request)
    _control_role(record,request)
    disconnected=record.status=='disconnected'
    if record.remote_profile_id:
        raise HTTPException(409, '원격 작업 종료를 확인할 수 없어 예약을 유지합니다.')
    if not manager.abort_job(job_id):
        raise HTTPException(409, 'Compute job is already terminal')
    return _row(record)

@router.get('/jobs/{job_id}/results')
def job_results(job_id:str,request:Request):
    record,_=_job(job_id,request)
    if record.status!='completed':raise HTTPException(409,'Compute job has no completed verified results')
    from backend.engine.compute_label_results import verified_result
    return verified_result(record)[0]
