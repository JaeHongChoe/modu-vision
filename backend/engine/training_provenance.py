"""Binding for new jobs to verified immutable label/split/source manifests."""
from pathlib import Path
import hashlib
import json
import os
import tempfile
from backend.engine.source_text import SourceTextError, read_source_text


def bind_training_version(project, source, supplied_version=None):
    from backend.api.routes_dataset_versions import _snapshot,_read_manifest,_verify,_require_active_labelset
    from backend.engine.team_data import training_binding
    # Register the exact review eligibility before a fresh snapshot. Legacy
    # supplied versions are verified first so reading policy cannot invalidate
    # their original editable-file manifest as a side effect.
    team_binding=training_binding(project,source) if supplied_version is None else None
    if supplied_version is None:
        supplied_version=_snapshot(project,source,'Training input','Immutable version bound to a new training job','snapshot')['id']
    directory,manifest=_read_manifest(project,supplied_version)
    _require_active_labelset(project,manifest)
    verification=_verify(project,directory,manifest)
    if verification.get('status')!='verified' or verification.get('editable_changed_files'):
        from fastapi import HTTPException
        raise HTTPException(409,'Training dataset version does not match active source, labels, and split')
    if team_binding is None:team_binding=training_binding(project,source)
    receipt=directory/'team-data.json'
    if receipt.is_symlink():raise ValueError('Team-data training receipt cannot be linked')
    if receipt.exists():
        previous=json.loads(receipt.read_text(encoding='utf-8'))
        if previous!=team_binding and not _bound_before_gold(previous,team_binding):
            raise ValueError('Team-data policy differs from the selected training version; create a new version')
        # Return the accepted frozen body without rewriting immutable receipt bytes.
        team_binding=previous
    else:
        with tempfile.NamedTemporaryFile('w',encoding='utf-8',dir=directory,prefix='team-data-',delete=False) as handle:
            json.dump(team_binding,handle,ensure_ascii=False,indent=2);handle.flush();os.fsync(handle.fileno());temporary=Path(handle.name)
        try:os.replace(temporary,receipt)
        finally:temporary.unlink(missing_ok=True)
    team_digest=hashlib.sha256(json.dumps(team_binding,sort_keys=True,ensure_ascii=False,separators=(',',':')).encode()).hexdigest()
    split_rows=[row['sha256'] for row in manifest['files'] if row['origin']=='split']
    # Folder partitions and patch manifests are also exact split evidence.
    split_digest = split_rows[0] if len(split_rows)==1 else hashlib.sha256(json.dumps(
        [{key: row[key] for key in ('origin','relative_path','sha256')} for row in manifest['files']],
        sort_keys=True,separators=(',',':')).encode()).hexdigest()
    return {'dataset_version_id':manifest['id'],'labelset_id':manifest.get('labelset_id','default'),
            'dataset_fingerprint':manifest['dataset_fingerprint'],'manifest_sha256':manifest['content_digest'],
            'split_sha256':split_digest, 'split_binding': 'saved_manifest' if split_rows else 'versioned_dataset_layout','version_dir':str(directory),
            'team_data':team_binding,'team_data_sha256':team_digest}


def _valid_gold_receipt(gold):
    if not isinstance(gold,dict) or set(gold)!={'include_gold_in_training','gold_images','gold_set_sha256'}:
        return False
    count=gold['gold_images'];digest=gold['gold_set_sha256']
    return (isinstance(gold['include_gold_in_training'],bool) and type(count) is int and count>=0
            and isinstance(digest,str) and len(digest)==64 and all(char in '0123456789abcdef' for char in digest)
            and (count!=0 or digest==hashlib.sha256(b'[]').hexdigest()))


def _default_empty_gold(gold):
    return _valid_gold_receipt(gold) and gold['gold_images']==0 and gold['include_gold_in_training'] is False


def _bound_before_gold(previous,current):
    """A version bound before gold images had a policy (E05) has no 'gold' in its receipt. It still matches while no gold
    image is set aside under the default policy, which is what it was bound under; any gold image needs a new version."""
    return (isinstance(previous,dict) and 'gold' not in previous and _default_empty_gold(current.get('gold'))
            and previous=={key:value for key,value in current.items() if key!='gold'})


def persist_model_binding(output,binding,*,checkpoint=True):
    if not binding:return
    output=Path(output)
    model=output/'best_model.pt'
    if checkpoint and model.is_file() and not model.is_symlink():
        import torch
        payload=torch.load(model,map_location='cpu',weights_only=True)
        if not isinstance(payload,dict):raise ValueError('Training checkpoint cannot accept verified provenance')
        if payload.get('training_provenance')!=binding:
            payload['training_provenance']=binding
            with tempfile.NamedTemporaryFile(dir=output,prefix='bound-checkpoint-',suffix='.pt',delete=False) as writer:temporary=Path(writer.name)
            try:torch.save(payload,temporary);os.replace(temporary,model)
            finally:temporary.unlink(missing_ok=True)
    metadata=output/'model_meta.json'
    if metadata.is_file() and not metadata.is_symlink():
        original=json.loads(metadata.read_text(encoding='utf-8'));payload=dict(original);payload['training_provenance']=binding
        if model.is_file() and not model.is_symlink():
            from backend.api.routes_dataset_versions import _file_hash
            payload['checkpoint_sha256']=_file_hash(model)
        if payload!=original:
            temporary=metadata.with_suffix('.tmp');temporary.write_text(json.dumps(payload),encoding='utf-8');os.replace(temporary,metadata)


def validate_training_binding(binding):
    if not binding:return
    if binding.get('family_task') or binding.get('family_inputs'):
        from backend.engine.model_tasks import removed_family_message
        raise ValueError(removed_family_message(binding.get('family_task') or '준비된 특수 모델'))
    directory=Path(binding['version_dir'])
    if binding.get('team_data'):
        receipt=directory/'team-data.json'
        if receipt.is_symlink() or not receipt.is_file():raise ValueError('Team-data training receipt is unavailable')
        frozen=json.loads(receipt.read_text(encoding='utf-8'))
        digest=hashlib.sha256(json.dumps(frozen,sort_keys=True,ensure_ascii=False,separators=(',',':')).encode()).hexdigest()
        if frozen!=binding['team_data'] or digest!=binding.get('team_data_sha256'):
            raise ValueError('Team-data training receipt changed')
        if not binding.get('archive_restored_from_manifest_sha256'):
            from backend.engine.team_data import training_binding
            from backend.engine.project_labelsets import labelset_root
            project_root=directory.parent.parent
            configuration=json.loads((project_root/'project.json').read_text(encoding='utf-8'))
            configured_set=configuration.get('active_labelset_id','default')
            selected_set=frozen['scope']['labelset_id']
            if configuration.get('id')!=frozen['scope']['project_id']:
                raise ValueError('Team-data project identity changed during training')
            # Folder/JSON workspaces retain independently prepared labelsets and
            # validate a staging preparation before publishing its active pointer.
            # Desktop workspaces still require their currently selected labelset.
            independent_engine=configuration.get('engine_task') in {
                'classification','detection','segmentation','anomaly',

            }
            if configured_set!=selected_set and not independent_engine:
                raise ValueError('Team-data active labelset changed during training')
            configuration.update(project_dir=str(project_root),active_labelset_id=selected_set,
                                 annotations_dir=str(labelset_root(project_root,selected_set)))
            current=training_binding(configuration,Path(frozen['scope']['source']))
            if any(current[key]!=frozen[key] for key in ('book_sha256','policy_sha256','eligibility_sha256')):
                raise ValueError('Team-data guidance, review policy or eligible cohort changed during training')
            if 'gold' in frozen:
                gold_matches=(_valid_gold_receipt(frozen['gold']) and _valid_gold_receipt(current.get('gold'))
                              and frozen['gold']==current['gold'])
            else:
                # Both absent retains the legitimate producer contract before E05.
                gold_matches='gold' not in current or _default_empty_gold(current['gold'])
            if not gold_matches:
                raise ValueError('Team-data gold policy or set changed during training')
    manifest=json.loads((directory/'manifest.json').read_text(encoding='utf-8'))
    from backend.api.routes_dataset_versions import _manifest_digest, _file_hash, _safe_backup_path
    if manifest.get('content_digest')!=binding['manifest_sha256'] or _manifest_digest(manifest)!=binding['manifest_sha256']:
        raise ValueError('Bound training version manifest changed')
    for row in manifest['files']:
        if row['kind']=='image':
            if _file_hash(Path(row['source_path']),allow_symlink=True)!=row['sha256']:raise ValueError('Training source image changed from bound version')
        elif _file_hash(_safe_backup_path(directory,row))!=row['sha256']:
            raise ValueError('Bound label/split backup changed')
        elif (row['origin']=='source'
              and row['source_path'] not in binding.get('frozen_source_labels',[])
              and _file_hash(Path(row['source_path']),allow_symlink=True)!=row['sha256']):
            raise ValueError('Training source labels changed from bound version')


def frozen_annotation_root(binding,source,output):
    if not binding:return None
    import shutil
    from backend.engine.annotation_storage import dataset_annotation_dir
    version=Path(binding['version_dir'])
    manifest=json.loads((version/'manifest.json').read_text(encoding='utf-8'))
    root=Path(output)/'bound_annotations'
    target=dataset_annotation_dir(source,root,use_scope=False)
    frozen=[]
    for row in manifest['files']:
        source_label=None
        if row['origin']=='studio':destination=target/row['relative_path']
        elif row['origin']=='studio_scoped':destination=target.parent/row['relative_path']
        elif row['origin']=='source' and row['kind']=='label' and Path(row['relative_path']).suffix.lower()=='.json':
            backup=version/row['snapshot_path']
            try:label=json.loads(read_source_text(backup))
            except SourceTextError:
                # A source label accepted on a different locale must not vanish
                # from the bound training view when this host cannot decode it.
                raise
            except (ValueError,UnicodeError):continue
            if not isinstance(label,dict) or not isinstance(label.get('shapes'),list):continue
            annotations=[]
            for shape in label['shapes']:
                if not isinstance(shape,dict):continue
                item=dict(shape)
                item['is_normal']=bool(shape.get('is_normal') or shape.get('flags',{}).get('is_normal'))
                points=shape.get('points',[])
                if shape.get('shape_type')=='rectangle' and len(points)==2:
                    (x1,y1),(x2,y2)=points
                    item.update(type='bbox',bbox=[min(x1,x2),min(y1,y2),max(x1,x2),max(y1,y2)])
                elif len(points)>=3:item.update(type='polygon',polygon=points)
                annotations.append(item)
            # Existing preparation reads Studio overlays as annotations. Preserve
            # every original shape beside the normalized view; the version backup
            # retains the exact original JSON bytes.
            source_label={**label,'annotations':annotations,'frozen_source_sha256':row['sha256']}
            relative=Path(row['relative_path'])
            destination=dataset_annotation_dir(Path(source)/relative.parent,root,use_scope=False)/relative.name
            frozen.append(row['source_path'])
        else:continue
        destination.parent.mkdir(parents=True,exist_ok=True)
        if source_label is None:shutil.copyfile(version/row['snapshot_path'],destination)
        else:destination.write_text(json.dumps(source_label,ensure_ascii=False),encoding='utf-8')
    binding['frozen_source_labels']=frozen
    return root


def assess_training_geometry(metadata):
    """Assess the recorded loader contract, without inferring model quality."""
    if not isinstance(metadata.get('task'), str):
        return 'unknown', 'Recorded training task is missing or malformed', ['inspect_training_config']
    if metadata.get('task') not in ('detection', 'segmentation'):
        return 'unaffected', 'This task is outside the bbox/mask spatial augmentation defect', []
    config = metadata.get('training_config')
    config = config if isinstance(config, dict) else {}
    contract = metadata.get('augmentation_contract')
    contract = contract if isinstance(contract, dict) else {}
    profile = config.get('augmentation_profile')
    if profile in ('none', 'photometric'):
        return 'unaffected', 'Recorded augmentation profile does not transform target geometry', []
    if contract.get('target_sync') is True and type(contract.get('version')) is int and contract['version'] >= 1:
        return 'unaffected', 'Recorded loader contract synchronizes image and target geometry', []
    if profile == 'industrial' and (contract.get('target_sync') is False or contract.get('version') == 0):
        return 'affected', 'Spatial augmentation used an image-only target contract; quality impact is unmeasured', ['train_candidate', 'compare_fixed_cohort', 'evaluate_model', 'review_approval']
    return 'unknown', 'Recorded augmentation profile or target synchronization version is missing or ambiguous', ['inspect_training_config']


def _verify_historical_source(root, source, payload, metadata):
    """Labels may advance; the checkpoint's frozen images and backups may not."""
    from backend.api.routes_dataset_versions import _manifest_digest, _file_hash, _safe_backup_path
    original = payload.get('training_provenance')
    binding = metadata.get('training_provenance', original)
    if not isinstance(original, dict) or not isinstance(binding, dict):
        raise ValueError('Specialized label revision requires an immutable training binding')
    if binding.get('dataset_version_id') != original.get('dataset_version_id'):
        raise ValueError('Specialized training binding version changed')
    if (binding.get('manifest_sha256') != original.get('manifest_sha256')
            and binding.get('archive_restored_from_manifest_sha256') != original.get('manifest_sha256')):
        raise ValueError('Specialized training binding alias is invalid')
    requested_directory = Path(binding['version_dir'])
    directory = requested_directory.resolve()
    if (requested_directory.is_symlink() or (root.parent / 'versions').is_symlink()
            or not directory.is_relative_to(root.parent / 'versions')):
        raise ValueError('Specialized training binding leaves its owning project')
    manifest = json.loads((directory / 'manifest.json').read_text(encoding='utf-8'))
    if (manifest.get('id') != binding['dataset_version_id']
            or _manifest_digest(manifest) != binding['manifest_sha256']
            or manifest.get('content_digest') != binding['manifest_sha256']):
        raise ValueError('Specialized frozen training manifest changed')
    if Path(manifest['source_dataset_dir']).resolve() != Path(source).resolve():
        raise ValueError('Specialized original source lineage differs')
    for row in manifest['files']:
        if row['kind'] == 'image':
            if _file_hash(Path(row['source_path'])) != row['sha256']:
                raise ValueError('Specialized bound source image changed')
        elif _file_hash(_safe_backup_path(directory, row)) != row['sha256']:
            raise ValueError('Specialized frozen label/split backup changed')
    original_inputs = {(row['relative_path'], row['sha256']) for row in original.get('family_inputs', [])}
    current_inputs = {(row['relative_path'], row['sha256']) for row in binding.get('family_inputs', [])}
    if original_inputs != current_inputs:
        raise ValueError('Specialized frozen family input binding changed')
    for row in binding.get('family_inputs', []):
        backup = row.get('snapshot_path')
        if backup:
            path = Path(backup)
            if not path.resolve().is_relative_to(directory) or _file_hash(path) != row['sha256']:
                raise ValueError('Specialized frozen family manifest backup changed')
        elif _file_hash(Path(row['source_path'])) != row['sha256']:
            raise ValueError('Specialized original family image changed')


def require_training_source(project, requested):
    source=Path(requested).expanduser().resolve()
    configured=project.get('source_dataset_dir')
    if not configured or source!=Path(configured).expanduser().resolve():
        raise ValueError('Training dataset must be the active project source')
    return source
