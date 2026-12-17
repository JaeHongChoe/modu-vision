"""Read-only setup checks and persisted task inventory; never submit or download."""
from importlib.util import find_spec
import json
from pathlib import Path



def _package_available(name):
    try:return find_spec(name) is not None
    except (ImportError,ValueError):return False


def _cached_weights(model):
    if model.startswith('dinov3_') and _package_available('huggingface_hub'):
        from huggingface_hub import try_to_load_from_cache
        from backend.engine.model_backbones import DINO_MODELS
        if model not in DINO_MODELS:return None
        value=try_to_load_from_cache(f'timm/{DINO_MODELS[model]}','model.safetensors')
        return Path(value) if isinstance(value,str) else None
    if model.startswith('yolo'):
        import torch
        return Path(torch.hub.get_dir())/'checkpoints'/f'{model}.pt'
    if model in ('resnet18','convnext_tiny','efficientnet_b0','padim','patchcore','fasterrcnn'):
        import torch
        key={'padim':'resnet18','patchcore':'resnet18','fasterrcnn':'fasterrcnn'}.get(model,model)
        return next((Path(torch.hub.get_dir())/'checkpoints').glob(f'{key}*.pth'),None)
    return None


def model_readiness(task,model,device='cpu',checkpoint=None):
    dependencies=['torch','PIL']
    if model.startswith('dinov3_'):dependencies+=['timm','safetensors','huggingface_hub']
    if model.startswith('yolo'):dependencies+=['ultralytics']
    missing=[name for name in dependencies if not _package_available(name)]
    runtime={'device':device,'available':False,'reason':''}
    try:
        from backend.engine.runtime_device import resolve_runtime_device
        runtime['device']=str(resolve_runtime_device(device));runtime['available']=True
    except (ValueError,RuntimeError,ImportError) as exc:runtime['reason']=str(exc)
    required=model.startswith(('dinov3_','yolo')) or model in ('resnet18','convnext_tiny','efficientnet_b0','padim','patchcore','fasterrcnn')
    path=Path(checkpoint).expanduser() if checkpoint else _cached_weights(model) if required else None
    exists=False;digest=None;unreadable=False
    if path is not None:
        try:
            before=path.stat()
            exists=path.is_file() and before.st_size>0
            if exists:
                from backend.engine.model_backbones import checkpoint_sha256
                digest=checkpoint_sha256(path)
                after=path.stat()
                if (before.st_ino,before.st_size,before.st_mtime_ns)!=(after.st_ino,after.st_size,after.st_mtime_ns):
                    unreadable=True;digest=None;exists=False
        except FileNotFoundError:pass
        except OSError:unreadable=True;digest=None;exists=False
    weights={'required':required,'state':'file_available' if exists else 'missing' if required else 'not_required',
             'filename':path.name if exists else None,'content_verified':False,'sha256':digest,
             'origin':'explicit_file' if checkpoint else 'cached_file' if path is not None else None}
    if unreadable:weights['state']='unreadable'
    if exists and checkpoint:
        from backend.engine.weights_format import weights_file_problem
        problem=weights_file_problem(path)
        if problem:weights.update({'state':'wrong_format','problem':problem});unreadable=True
    return {'task':task,'model':model,'ready':not missing and runtime['available'] and not unreadable and (not required or exists),
            'dependencies':{'required':dependencies,'missing':missing},'runtime':runtime,'weights':weights,
            'execution_verified':False,'quality_approved':False,
            'next_actions':(['install_dependencies'] if missing else [])+(['choose_device'] if not runtime['available'] else [])+(['import_official_weights'] if (required and not exists) or unreadable else [])}




def _weight_registry(project):
    models=Path(project['models_dir'])
    if models.is_symlink() or models.resolve()!=Path(project['project_dir']).resolve()/'models':raise ValueError('Invalid project weight storage')
    root=models/'pretrained'
    if root.is_symlink():raise ValueError('Weight imports cannot use linked storage')
    return root,root/'imports.json'


def imported_weight(project,task,model):
    from backend.engine.model_backbones import checkpoint_sha256
    root,registry=_weight_registry(project)
    if not registry.is_file() or registry.is_symlink():return None
    try:
        row=json.loads(registry.read_text(encoding='utf-8')).get(task+':'+model)
        if not isinstance(row,dict):return None
        path=Path(row['pretrained_checkpoint'])
        if path.is_symlink() or not path.is_file() or not path.resolve().is_relative_to(root.resolve()):return None
        return str(path) if checkpoint_sha256(path)==row['sha256'] else None
    except (ValueError,OSError,KeyError,TypeError):return None


SAFE_FORMAT_ONLY=('사전학습 가중치는 safetensors 형식(.safetensors)만 가져올 수 있습니다. .pt·.pth 파일은 읽을 때 '
                  '코드가 실행될 수 있어 받지 않습니다. 공식 배포처의 .safetensors 파일을 지정하십시오.')


def import_pretrained_weight(project,task,model,supplied,expected_sha256=None):
    import os,re,shutil,uuid
    source=Path(supplied).expanduser()
    if source.is_symlink() or not source.is_file() or source.stat().st_size==0:raise ValueError('Choose a regular nonempty pretrained file')
    # Only the safetensors format is imported: a pickled .pt/.pth file runs code when it is read (torch.load, and
    # CVE-2026-24747 even with weights_only=True below torch 2.10), and an imported file is read by training.
    from backend.engine.weights_format import sniff_weights_format
    if source.suffix.lower()!='.safetensors' or sniff_weights_format(source)!='safetensors':
        raise ValueError(SAFE_FORMAT_ONLY)
    if not re.fullmatch(r'[a-z0-9_]+',task) or not re.fullmatch(r'[a-z0-9_]+',model):raise ValueError('Invalid model import identity')
    from backend.engine.model_backbones import checkpoint_sha256
    digest=checkpoint_sha256(source)
    if expected_sha256 and (not re.fullmatch('[0-9a-f]{64}',expected_sha256.lower()) or digest!=expected_sha256.lower()):raise ValueError('Pretrained checksum differs from the expected SHA256')
    root,registry=_weight_registry(project);root.mkdir(parents=True,exist_ok=True)
    target=root/(model+'_'+digest+source.suffix.lower())
    if target.is_symlink():raise ValueError('Imported target cannot be linked')
    temporary=root/('.import_'+uuid.uuid4().hex)
    try:
        shutil.copyfile(source,temporary)
        if checkpoint_sha256(temporary)!=digest:raise ValueError('Pretrained file changed during import')
        os.replace(temporary,target)
    finally:temporary.unlink(missing_ok=True)
    if registry.is_symlink():raise ValueError('Import registry cannot be linked')
    records=json.loads(registry.read_text(encoding='utf-8')) if registry.is_file() else {}
    row={'task':task,'model':model,'pretrained_checkpoint':str(target),'sha256':digest,
         'official_hash_compared':bool(expected_sha256),'content_verified':False,'execution_verified':False}
    records[task+':'+model]=row
    from backend.engine.flow_workspace import atomic_json
    atomic_json(registry,records)
    return row
