"""Project-scoped package, setup, operator and support workflows."""
from pathlib import Path
import json
import time
import re
import httpx
from fastapi import APIRouter,HTTPException,Request,Query
from pydantic import BaseModel,ConfigDict,Field
from typing import Literal
from backend.api.routes_project import get_current_project
from backend.engine import product_delivery as delivery

router=APIRouter(prefix='/api/product-delivery',tags=['product-delivery'])


def project(request):
    selected=get_current_project(request);account=getattr(request.state,'account_user',None)
    return {**selected,'_delivery_account_id':account['id']} if account else selected


def role(request,allowed):
    account=getattr(request.state,'account_user',None)
    if account:
        selected=project(request);value=request.app.state.accounts.project_role(account['id'],selected['id'])
        if value not in allowed:raise HTTPException(403,'This project role cannot perform this delivery action')


def execute(action):
    try:return action()
    except (ValueError,OSError,KeyError,RuntimeError,TimeoutError,httpx.HTTPError) as exc:raise HTTPException(409,str(exc)) from exc


@router.get('/packages')
def packages(request:Request):return execute(lambda:delivery.package_library(project(request)))


@router.post('/packages/{identifier}/select')
def select(identifier:str,request:Request):return execute(lambda:delivery.select_package(project(request),identifier))


class ImageInput(BaseModel):
    model_config=ConfigDict(extra='forbid')
    image_path:str
    device:str='cpu'


def source_image(p,image_path):
    source=p.get('source_dataset_dir')
    if not source:raise ValueError('Select a project source first')
    image=Path(image_path).expanduser()
    if image.is_symlink() or not image.is_file() or not image.resolve().is_relative_to(Path(source).resolve()):raise ValueError('Image must belong to the active project source')
    return image.resolve()


@router.post('/packages/{identifier}/verify')
def verify(identifier:str,body:ImageInput,request:Request):
    role(request,{'owner','reviewer','trainer'})
    def action():
        p=project(request);row=delivery.select_package(p,identifier);image=source_image(p,body.image_path)
        from backend.engine.flow_package_runtime import run_flow_package
        result=run_flow_package(Path(row['package_path']),image,device=body.device,deadline_ms=30000,cpu_threads=1)
        if result.get('status') in ('timeout','error','failed'):raise ValueError('Package execution did not complete: '+str(result.get('status')))
        evidence=delivery.record_execution(p,row['package_path'],image,result,body.device)
        return {'result':result,'evidence':evidence}
    return execute(action)




@router.get('/installation')
def installation(request:Request):return execute(lambda:delivery.installation_readiness(project(request)))


@router.get('/hardware')
def hardware(request:Request):return execute(lambda:delivery.hardware_matrix(project(request)))


class DiagnosticsOptions(BaseModel):
    model_config=ConfigDict(extra='forbid')
    sections:list[Literal['installation','packages','hardware']]=Field(default_factory=lambda:['installation','packages','hardware'],min_length=1,max_length=3)


@router.post('/diagnostics')
def diagnostics(request:Request,body:DiagnosticsOptions|None=None):
    def action():
        p=project(request);sections=(body or DiagnosticsOptions()).sections
        report={'schema_version':1,'created_at':time.time(),'project_id':p['id'],'sections':sections}
        if 'installation' in sections:report['installation']=delivery.installation_readiness(p)
        if 'packages' in sections:report['packages']=[{key:row.get(key) for key in ('package_id','integrity','manifest_sha256','scope_matches','pipeline_id','error')} for row in delivery.package_library(p)['packages']]
        if 'hardware' in sections:report['hardware']=delivery.hardware_matrix(p)
        bundle=delivery.redact_diagnostics(report)
        from backend.engine.runtime_process_control import atomic_private_json
        atomic_private_json(delivery._storage(p)/'diagnostics.json',bundle)
        return {'filename':'vision-diagnostics.json','bundle':bundle,'redacted':True,'includes_source_images':False}
    return execute(action)
