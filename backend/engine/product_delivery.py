"""Persisted delivery inventories and truthful device/installation evidence."""
from __future__ import annotations

import base64
import hashlib
import importlib.util
import json
import os
import platform
import re
import sqlite3
import sys
import time
import uuid
from pathlib import Path

from backend.engine.runtime_process_control import atomic_private_json, runtime_state_lock
from backend.engine.flow_package_runtime import verify_flow_package, _sha256


def _root(project):
    root=Path(project['project_dir']).expanduser()
    if root.is_symlink() or not root.is_dir():raise ValueError('Open an existing project')
    return root.resolve()


def _scope(project):
    source=project.get('source_dataset_dir')
    return {'project_id':project['id'],'source_dataset_path':str(Path(source).resolve()) if source else None,'task':project.get('task')}


def _preference_key(project):
    return hashlib.sha256(str(project.get('_delivery_account_id','local-desktop')).encode()).hexdigest()

def _storage(project):
    root=_root(project)/'delivery'
    if root.is_symlink():raise ValueError('Delivery storage cannot be linked')
    root.mkdir(exist_ok=True)
    for name in ('library.json','operator_reviews.sqlite3','hardware.json','diagnostics.json'):
        if (root/name).is_symlink():raise ValueError('Delivery records cannot be linked')
    return root


def _journal(project):
    path=_storage(project)/'library.json'
    if not path.exists():return {'schema_version':1,'packages':{},'selection':None}
    value=json.loads(path.read_text(encoding='utf-8'))
    if value.get('schema_version')!=1:raise ValueError('Unsupported delivery inventory version')
    return value


def _owned_package(project,path):
    root=_root(project)/'exports'/'flows';candidate=Path(path).expanduser()
    if any(p.is_symlink() for p in (candidate,*candidate.parents)):raise ValueError('Package storage cannot be linked')
    if not candidate.is_dir() or not candidate.resolve().is_relative_to(root):raise ValueError('Package must belong to this project')
    return candidate.resolve()

def record_package(project,path,*,version_id=None,recipe_task=None,parity=None):
    package=_owned_package(project,path);verify_flow_package(package)
    identifier=hashlib.sha256(package.relative_to(_root(project)).as_posix().encode()).hexdigest()[:32]
    root=_storage(project)
    with runtime_state_lock(root):
        journal=_journal(project)
        journal['packages'][identifier]={**_scope(project),'package_id':identifier,'relative_path':package.relative_to(_root(project)).as_posix(),
            'manifest_sha256':_sha256(package/'manifest.json'),'version_id':version_id,'recipe_task':recipe_task or project.get('task'),
            'parity':parity or {'status':'not_run'},'recorded_at':time.time()}
        atomic_private_json(root/'library.json',journal)
    return identifier


def _legacy_binding(project,package,pipeline):
    from backend.engine.flowchart_engine import FlowchartPipeline
    source=_scope(project)['source_dataset_path'];directory=_root(project)/'flowcharts'/'versions'
    if directory.is_symlink() or (directory.exists() and not directory.is_dir()):return None
    if directory.is_dir():
        for path in sorted(directory.glob('*.json')):
            if path.is_symlink():continue
            try:
                row=json.loads(path.read_text(encoding='utf-8'))
                if row.get('source_dataset_path')==source and FlowchartPipeline.model_validate(row['pipeline'])==pipeline:
                    return {'version_id':row.get('version_id'),'recipe_task':row.get('recipe_task'),**_scope(project)}
            except (ValueError,KeyError,OSError):continue
    elif directory.parent.is_symlink() or (directory.parent.exists() and not directory.parent.is_dir()):return None
    converted=package/'openvino_models.json'
    if converted.is_file() and not converted.is_symlink():
        receipt=json.loads(converted.read_text(encoding='utf-8')).get('input_receipt',{})
        if receipt.get('source_dataset_path')==source:return {**_scope(project),'version_id':None,'recipe_task':project.get('task')}
    return None

def package_library(project):
    root=_root(project);directory=root/'exports'/'flows';journal=_journal(project);rows=[];scope=_scope(project)
    if directory.is_symlink():raise ValueError('Package inventory cannot follow linked storage')
    if directory.is_dir():
        for package in sorted(directory.iterdir(),key=lambda p:p.name):
            if package.is_symlink() or not package.is_dir() or package.name.startswith('.'):continue
            identifier=hashlib.sha256(package.relative_to(root).as_posix().encode()).hexdigest()[:32]
            saved=journal['packages'].get(identifier,{});row={'package_id':identifier,'name':package.name,'package_path':str(package),
                'integrity':'failed','scope_matches':False,'parity':saved.get('parity',{'status':'not_run'}),'optimization_jobs':[]}
            try:
                pipeline,_=verify_flow_package(package);manifest=json.loads((package / 'manifest.json').read_text(encoding='utf-8'));digest=_sha256(package/'manifest.json')
                binding=saved or _legacy_binding(project,package,pipeline) or {}
                matches=all(binding.get(key)==value for key,value in scope.items())
                if saved and saved['manifest_sha256']!=digest:raise ValueError('Package manifest differs from the saved inventory receipt')
                row.update(integrity='verified',scope_matches=matches,manifest_sha256=digest,pipeline_id=pipeline.id,
                    version_id=binding.get('version_id'),recipe_task=binding.get('recipe_task'),created_at=manifest.get('created_at'),
                    models=manifest['models'],runtime=manifest.get('runtime',{}),approval_present=bool(manifest.get('release')),
                    total_files=len(manifest['files'])+1)
                if not matches:row['error']='Package source or project binding needs confirmation from its saved flow'
            except (ValueError,OSError,KeyError,TypeError) as exc:row['error']=str(exc)
            rows.append(row)
    jobs=root/'exports'/'optimization_jobs'
    if jobs.is_dir() and not jobs.is_symlink():
        for file in jobs.glob('*.json'):
            if file.is_symlink():continue
            try:
                job=json.loads(file.read_text(encoding='utf-8'));selected=job.get('options',{}).get('package_dir')
                for row in rows:
                    if selected==row['package_path']:row['optimization_jobs'].append({'job_id':job['job_id'],'status':job['status']})
            except (OSError,ValueError,KeyError):continue
    selected=journal.get('selections',{}).get(_preference_key(project))
    if selected is None and not project.get('_delivery_account_id'):selected=journal.get('selection')
    selected_id=selected.get('package_id') if selected and selected.get('scope')==scope else None
    return {'packages':rows,'selected_package_id':selected_id,'scope':scope}


def select_package(project,identifier):
    row=next((r for r in package_library(project)['packages'] if r['package_id']==identifier),None)
    if row is None:raise ValueError('Package not found in this project')
    if row['integrity']!='verified':raise ValueError(row.get('error','Package checksum failed'))
    if not row['scope_matches']:raise ValueError('Package scope does not match this active project source')
    root=_storage(project)
    with runtime_state_lock(root):
        journal=_journal(project);journal.setdefault('selections',{})[_preference_key(project)]={'package_id':identifier,'scope':_scope(project),'manifest_sha256':row['manifest_sha256']}
        atomic_private_json(root/'library.json',journal)
    return row


def redact_diagnostics(value):
    if isinstance(value,dict):return {str(k):('[REDACTED]' if re.search(r'token|password|secret|authorization|credential|api[_-]?key|access[_-]?key|private[_-]?key|cookie|ssh_target|(?:^|_)path$|(?:^|_)dir$',str(k),re.I) else redact_diagnostics(v)) for k,v in value.items()}
    if isinstance(value,list):return [redact_diagnostics(v) for v in value]
    if isinstance(value,str):
        # Endpoint paths/hosts may themselves contain private identities or keys.
        # Scrub complete URLs even when malformed or embedded in an error text.
        value=re.sub(r'(?i)\b(?:https?|wss?|ssh)://[^\s<>"\']+', '[URL]',value)
        value=re.sub(r'-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----[\s\S]*', '[REDACTED]',value)
        value=re.sub(r'\b(?:gh[pousr]_[A-Za-z0-9_]{24,}|github_pat_[A-Za-z0-9_]{40,}|sk-(?:proj-)?[A-Za-z0-9_-]{24,}|AKIA[0-9A-Z]{16})\b', '[REDACTED]',value)
        value=re.sub(r'(?i)(bearer\s+|(?:token|password|secret)\s*[:=]\s*)[^\s,;]+',r'\1[REDACTED]',value)
        value=re.sub(r'\b(?:10(?:\.\d{1,3}){3}|192\.168(?:\.\d{1,3}){2}|172\.(?:1[6-9]|2\d|3[01])(?:\.\d{1,3}){2})\b', '[PRIVATE_ADDRESS]',value)
        value=re.sub(r'\b[A-Za-z0-9_.+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b', '[CONTACT]',value)
        return re.sub(r'(?:[A-Za-z]:[\\/]|/)[^\s<>"\']+', '[PATH]',value)
    return value


def installation_readiness(project):
    root=_root(project);manifest=root/'project.json';schema=1
    if manifest.is_symlink():raise ValueError('Project manifest cannot be linked')
    if manifest.exists():schema=json.loads(manifest.read_text(encoding='utf-8')).get('schema_version',1)
    dependencies={name:importlib.util.find_spec(name) is not None for name in ('torch','numpy','PIL','cv2','pydantic','httpx')}
    app_version=os.environ.get('VISION_AI_APP_VERSION') or None;version_source='desktop_process' if app_version else 'unavailable'
    package=Path(__file__).resolve().parents[2]/'package.json'
    if not app_version and package.is_file():
        app_version=json.loads(package.read_text(encoding='utf-8')).get('version');version_source='package_manifest'
    receipts=root/'.migrations'
    migrated=False
    if receipts.is_dir() and not receipts.is_symlink():
        for record in receipts.glob('*/receipt.json'):
            if record.is_symlink() or record.parent.is_symlink():continue
            try:migrated=migrated or json.loads(record.read_text(encoding='utf-8')).get('status')=='applied'
            except (OSError,ValueError):continue
    return {'app_version':app_version,'version_source':version_source,'host':{'os':platform.system(),'architecture':platform.machine(),'python':platform.python_version()},
        'project':{'schema_version':schema,'supported_schema_versions':[1],'compatible':type(schema)is int and schema==1,'migration_performed':migrated},
        'runtime_dependencies':dependencies,'python_supported':(3,10)<=sys.version_info[:2]<(3,14),
        'install':{'mode':'desktop_and_project_runtime','native_autostart_supported':platform.system() in ('Darwin','Linux','Windows'),'native_registration_verified':False,'signing_verified':False,'signing_status':'desktop_main_process_required'},
        'update':{'automatic_update_available':False,'actions':['Export a project archive before changing app versions','Check project schema and runtime dependencies before reopening'],
                  'compatibility_check_performed':True}}


def hardware_matrix(project,*,capabilities=None):
    if capabilities is None:
        from backend.api.routes_export import runtime_capabilities
        capabilities=runtime_capabilities()
    verified=[];root=_storage(project);path=root/'hardware.json'
    if path.exists():verified=json.loads(path.read_text(encoding='utf-8')).get('executions',[])
    devices=[{'device':d,'kind':'cuda' if d.startswith('cuda') else d,'configured':True} for d in capabilities['torch_devices']]
    devices += [{'device':'openvino:'+d,'kind':d.lower(),'configured':True} for d in capabilities['openvino'].get('devices',[])]
    for device,kind in [('MIG','mig'),('openvino:NPU','npu'),('linux-arm64','edge'),('cuda:0','cuda')]:
        if not any(r['device']==device for r in devices):devices.append({'device':device,'kind':kind,'configured':False})
    valid={row.get('manifest_sha256') for row in package_library(project)['packages'] if row['integrity']=='verified' and row['scope_matches']}
    for row in devices:
        evidence=[v for v in verified if v.get('scope')==_scope(project) and v.get('device')==row['device'] and v.get('manifest_sha256') in valid]
        row.update(live_verified=bool(evidence),approved=False,evidence=evidence,acceptance="target_execution_required")
    return {'devices':devices,'scope':_scope(project),'note':'Configuration is not target execution or operational approval'}


def record_execution(project,package,image,result,device):
    root=_storage(project)
    with runtime_state_lock(root):
        path=root/'hardware.json';journal=json.loads(path.read_text(encoding='utf-8')) if path.exists() else {'executions':[]}
        record={'scope':_scope(project),'device':device,'manifest_sha256':_sha256(Path(package)/'manifest.json'),
            'image_sha256':_sha256(Path(image)),'verdict':result.get('final_verdict'),'observed_at':time.time()}
        journal['executions'].append(record);journal['executions']=journal['executions'][-100:];atomic_private_json(path,journal)
    return record


def optimization_records(project):
    from backend.engine.runtime_optimization_jobs import read_job
    root=_root(project)/'exports'/'optimization_jobs';rows=[]
    if root.is_symlink() or not root.is_dir():return []
    for file in root.glob('*.json'):
        if file.is_symlink():continue
        try:
            row=read_job(project['project_dir'],file.stem);source=row.get('options',{}).get('input_receipt',{}).get('source_dataset_path')
            if source!=_scope(project)['source_dataset_path']:continue
            rows.append({**row,'kind':'runtime_optimization','source_dataset_path':source,'task':'flow','cancellable':row['status'] in ('queued','running'),
                         'cancel_endpoint':'/api/export/flow/optimization-jobs/'+row['job_id']+'/cancel'})
        except (ValueError,OSError,KeyError):continue
    return rows
