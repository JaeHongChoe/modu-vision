"""Read preparation and continuation prerequisites without creating a job/version."""
from pathlib import Path





def resolve_training_input(project,task,supplied=None):
    configured=project.get('source_dataset_dir')
    if not configured:raise ValueError('Select the active project original source first')
    source=Path(configured).expanduser().resolve()
    if not source.is_dir():raise ValueError('Active project original source is unavailable')
    requested=Path(supplied or source).expanduser();dataset=requested.resolve()
    from backend.engine.model_tasks import REMOVED_TRAINING_FAMILIES, removed_family_message
    if task in REMOVED_TRAINING_FAMILIES:
        raise ValueError(removed_family_message(task))
    if dataset!=source:raise ValueError('Training input must match the active project source')
    return dataset


def resolve_training_parent(project,identifier,task,dataset,preset,options):
    if not identifier:return None
    source=project['source_dataset_dir']
    from backend.engine.warm_start import resolve_warm_start_parent,architecture_for,training_classes,other_labelset_parent,OTHER_LABELSET_PARENT
    parent=resolve_warm_start_parent(identifier,project['models_dir'],source,task,architecture_for(task,preset,options))
    if parent.classes!=training_classes(task,dataset):raise ValueError('Parent classes differ from the prepared input')
    if other_labelset_parent(Path(project['models_dir'])/identifier,project.get('active_labelset_id')):raise ValueError(OTHER_LABELSET_PARENT)
    return parent


def remote_weight_readiness(probe,task,model,options,checkpoint=None,parent=None):
    """File/hash availability is distinct from loading or approving model quality."""
    if parent:return {'state':'parent_verified','sha256':parent.checkpoint_sha256,'content_verified':False}
    required=model.startswith(('dinov3_','yolo')) or model in {'padim','patchcore','resnet18','convnext_tiny','efficientnet_b0','fasterrcnn'}
    if not required or options.get('pretrained') is False:return {'state':'not_required','content_verified':False}
    if checkpoint:
        from backend.engine.model_backbones import _verified_weights
        path,digest=_verified_weights(checkpoint,options.get('pretrained_sha256'))
        if path.is_symlink() or path.stat().st_size==0:raise ValueError('Pretrained weights require a regular nonempty file')
        return {'state':'transfer_ready','filename':path.name,'sha256':digest,'content_verified':False}
    weights=(probe.get('checks') or {}).get('pretrained_weights') or {}
    key='resnet18' if model in {'padim','patchcore'} else model
    if model=='fasterrcnn':key='fasterrcnn_mobilenet_v3_large_fpn' if options.get('preset','fast')=='fast' else 'fasterrcnn_resnet50_fpn_v2'
    row=weights.get(key) or {}
    if row.get('ok'):return {'state':'server_file_available','filename':row.get('file'),'sha256':row.get('sha256'),'content_verified':False}
    return {'state':'missing','content_verified':False}
