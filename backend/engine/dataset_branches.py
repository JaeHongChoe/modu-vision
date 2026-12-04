"""Storage for reviewed edits adopted into a versioned dataset branch."""
import copy
import hashlib
import json
import os
import re
from pathlib import Path

from backend.engine import dataset_metadata as dm
from backend.engine.dataset_loaders import SUPPORTED_IMAGE_EXTENSIONS
from backend.engine.image_truth import digest
from backend.engine.heldout_splits import normalized_assignments

COPY_LIMIT_BYTES = 2 * 1024**3
TRACKED_EXTENSIONS = SUPPORTED_IMAGE_EXTENSIONS | {'.json','.txt','.xml','.csv','.yaml','.yml'}


def _scope(project):
    source = project.get('source_dataset_dir')
    if not source or not Path(source).is_dir() or Path(source).is_symlink(): raise ValueError('Select an unlinked active project source')
    return {'project_id':project['id'],'source_dataset_path':str(Path(source).resolve()),
            'task':project['task'],'labelset_id':project.get('active_labelset_id','default')}


def _owned(project, path):
    root = Path(project['project_dir']).resolve(); path = Path(path)
    if not path.resolve().is_relative_to(root): raise ValueError('Intake storage is outside the project')
    for candidate in (path,*path.parents):
        if candidate == root: break
        if candidate.is_symlink(): raise ValueError('Intake storage cannot contain symbolic links')
    return path


def _root(project):
    root = _owned(project,Path(project['dataset_dir'])/'capture_intake'); root.mkdir(parents=True,exist_ok=True)
    return root


def _index(project):
    path = _owned(project,_root(project)/'index.json')
    return json.loads(path.read_text(encoding='utf-8')) if path.is_file() else {'schema_version':1,'candidates':{},'versions':[]}


def _files(project):
    source = Path(project['source_dataset_dir']).resolve(); project_root = Path(project['project_dir']).resolve()
    rows = []
    for directory, names, files in os.walk(source,followlinks=False):
        names[:] = sorted(name for name in names if not name.startswith('.') and (Path(directory)/name).resolve()!=project_root)
        for name in sorted(files):
            path=Path(directory)/name
            if name.startswith('.') or path.suffix.lower() not in TRACKED_EXTENSIONS: continue
            if path.is_symlink() or not path.resolve().is_relative_to(source): raise ValueError('Source dataset cannot contain linked tracked files')
            rows.append({'relative_path':path.relative_to(source).as_posix(),'sha256':dm._hash(path),'size':path.stat().st_size})
    return rows


def _split(project):
    source=Path(project['source_dataset_dir']).resolve();key=hashlib.sha256(str(source).encode()).hexdigest()
    path=Path(project['dataset_dir'])/'splits'/f'{key}.json'
    if path.is_symlink() or not path.is_file(): raise ValueError('Save a fixed split before registering service captures')
    record=json.loads(path.read_text(encoding='utf-8'))
    if record.get('folder_path')!=str(source) or not isinstance(record.get('assignments'),dict): raise ValueError('Saved split source changed')
    record={**record,'assignments':normalized_assignments(source,record['assignments'])}
    if not any(part=='test' for part in record['assignments'].values()): raise ValueError('A fixed held-out test split is required for intake')
    return path,record


def _source_binding(project):
    split,_=_split(project)
    from backend.engine.grouped_dataset_views import source_image_paths
    source=Path(project['source_dataset_dir']).resolve(); rows=source_image_paths(source,project['task'],include_unused=True)
    labels=[]
    for image in rows:
        labels.append({'relative_path':image.relative_to(source).as_posix(),
                       'annotation_sha256':dm._annotation_hash(project['project_dir'],source,image,project['annotations_dir']),
                       'mask_sha256':dm._mask_hash(project['project_dir'],source,image,project['annotations_dir'])})
    with dm.metadata_transaction(project['project_dir'],source,project['annotations_dir']) as ledger:
        policy=copy.deepcopy(ledger.get('team_data',{}))
    return {'source_files_sha256':digest(_files(project)),'split_sha256':dm._hash(split),'labels_sha256':digest(labels),'policy_sha256':digest(policy)}


def _fixed_cohorts(project):
    from backend.engine.flow_evaluation import list_evidence
    rows = [{'cohort_id':row['cohort_id'],'cohort_sha256':row['record_sha256'],'input_sha256':row['input_sha256'],
             'truth_sha256':row['truth_sha256'],'scope':row['scope']} for row in list_evidence(project,'cohorts')]
    source=Path(project['source_dataset_dir'])
    if source.parent.parent.resolve()==(_root(project)/'versions').resolve():
        ancestor=read_version(project,source.parent.name)
        for row in ancestor.get('fixed_cohorts',[]):
            if not any(current['cohort_id']==row['cohort_id'] for current in rows):rows.append(copy.deepcopy(row))
    return rows


def read_version(project,identifier):
    if not re.fullmatch(r'intake_[0-9a-f]{32}',identifier):raise ValueError('Invalid intake version identifier')
    directory=_owned(project,_root(project)/'versions'/identifier);path=_owned(project,directory/'record.json')
    if not path.is_file():raise ValueError('Intake version is unavailable')
    record=json.loads(path.read_text(encoding='utf-8'));body={key:value for key,value in record.items() if key!='record_sha256'}
    if digest(body)!=record.get('record_sha256') or record['scope']['project_id']!=project['id']:raise ValueError('Intake version record changed')
    if record.get('kind') != 'derived-edits':
        raise ValueError('This dataset branch depends on retired service capture intake')
    source=_owned(project,Path(record['source_dataset_path']))
    for row in [*record['base_files'],*record['adopted']]:
        if dm._hash(source/row['relative_path'])!=row.get('sha256',row.get('source_sha256')):raise ValueError('Intake version source bytes changed')
    return record


def parent_source(project, identifier):
    """Verify the recorded parent before an explicit UI source selection.

    This does not activate either source, restore files, or copy declarations.
    Returning to a changed parent needs fresh review instead of silently reusing
    the adoption record's original image, label, split or review-policy evidence.
    """
    record = read_version(project, identifier)
    if str(Path(project.get('source_dataset_dir') or '').resolve()) != record['source_dataset_path']:
        raise ValueError('Active intake source changed; select this version before returning to its parent')
    parent = {**project, 'source_dataset_dir': record['parent_source_dataset_path']}
    if _scope(parent) != record['scope']:
        raise ValueError('Parent source/task/labelset scope changed')
    if _source_binding(parent) != record['parent_source_binding']:
        raise ValueError('Parent source, labels, split or review policy changed after adoption')
    return {'version_id': identifier, 'source_dataset_path': record['parent_source_dataset_path'],
            'parent_source_binding': record['parent_source_binding'], 'activated': False}


def list_versions(project):
    rows=[]
    for identifier in _index(project)['versions']:
        try:rows.append(read_version(project,identifier))
        except (ValueError,OSError):continue
    return {'versions':sorted(rows,key=lambda row:row['created_at'],reverse=True),'total':len(rows)}
