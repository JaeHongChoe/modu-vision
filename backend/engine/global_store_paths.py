"""Opt-in owned offline generation paths; ordinary installations retain defaults."""
from contextlib import contextmanager
import json,os
import math
import re
import hashlib
from pathlib import Path
from backend.engine.migration_guard import maintenance_guard

OWNER_FILE='.global-migration-owner.json'
POINTER_FILE='global-active.json'
SUPPORTED_SCOPES={'ledger':'jobs/ledger.sqlite3','leases':'resource_leases.sqlite3','profiles':'compute_profiles.json',
                  'accounts':'auth/accounts.sqlite','context':'projects/.context.sqlite3',
                  'local_journals':'local_jobs','remote_journals':'remote_jobs'}

def _hex(value,size):return isinstance(value,str) and len(value)==size and all(c in '0123456789abcdef' for c in value)

def validate_owner(data):
    if not isinstance(data,dict) or data.get('schema_version')!=1 or not _hex(data.get('installation_id'),32) or data.get('scopes')!=SUPPORTED_SCOPES:
        raise ValueError('Unsupported owned global descriptor; exact declared current scope paths are required')



def owned_root(path):
    path=Path(path).expanduser().absolute()
    for root in (path,*path.parents):
        marker=root/OWNER_FILE
        if marker.is_symlink():raise ValueError('Global maintenance ownership cannot follow links')
        if marker.is_file():
            if any(p.is_symlink() for p in (root,*root.parents,marker)):
                raise ValueError('Global maintenance ownership cannot follow links')
            data=json.loads(marker.read_bytes());validate_owner(data);identity=data.get('root_identity')
            st=root.stat()
            if identity!={'path':str(root.resolve()),'device':st.st_dev,'inode':st.st_ino}:
                raise ValueError('Global installation ownership differs from original directory')
            for name in ('.global-generations','.global-migrations','migration_admission.lock',POINTER_FILE,
                         'application-active.json','application-update-pending.json','.application-updates','.application-generations',
                         '.application-writer-epochs', '.application-runtime-homes',
                         '.application-writer-archives', '.application-writer-closures'):
                if (root/name).is_symlink():raise ValueError('Global control paths cannot follow links')
            return root.resolve(),data
    return None,None


def _validate_adoptions(value,installation_id):
    fields={'job_id','lease_owner','attempt_fence','attempt_number','owner_pid','owner_created_at',
        'owner_command_sha256','spec_sha256','output_dir','reserved','uncertain'}
    if (not isinstance(value,dict) or set(value)!={'protocol_version','installation_id','workers'}
            or type(value['protocol_version']) is not int or value['protocol_version'] not in (1,2,3)
            or value['installation_id']!=installation_id or not isinstance(value['workers'],list)
            or not 1<=len(value['workers'])<=1000):raise ValueError('Invalid live adoption descriptor')
    seen=set()
    for row in value['workers']:
        expected=fields
        if value['protocol_version'] in (2,3):
            kind=row.get('worker_kind') if isinstance(row,dict) else None
            kinds={'local_basic','remote_training'}|({'local_specialist'} if value['protocol_version']==3 else set())
            if kind not in kinds:raise ValueError('Invalid live control worker kind')
            expected=fields|{'worker_kind'}
            if kind=='remote_training':
                expected|={'remote_profile_sha256','remote_handle_sha256'}
                if any(not isinstance(row.get(key),str) or not re.fullmatch('[a-f0-9]{64}',row[key])
                       for key in ('remote_profile_sha256','remote_handle_sha256')):
                    raise ValueError('Invalid remote live launch binding')
            if kind=='local_specialist':
                expected|={'native_control_sha256'}
                if not isinstance(row.get('native_control_sha256'),str) or not re.fullmatch('[a-f0-9]{64}',row['native_control_sha256']):
                    raise ValueError('Invalid native live closure binding')
        native=value['protocol_version']==3 and isinstance(row,dict) and row.get('worker_kind')=='local_specialist'
        if (not isinstance(row,dict) or set(row)!=expected or not isinstance(row.get('job_id'),str)
                or not re.fullmatch(r'[a-f0-9]{32}' if native else r'job_[A-Za-z0-9_-]{1,123}',row['job_id']) or row['job_id'] in seen
                or not isinstance(row['lease_owner'],str) or not 1<=len(row['lease_owner'])<=256
                or any(type(row[key]) is not int or row[key]<1 for key in ('attempt_fence','attempt_number','owner_pid'))
                or type(row['owner_created_at']) not in (int,float) or not math.isfinite(row['owner_created_at']) or row['owner_created_at']<=0
                or any(not isinstance(row[key],str) or not re.fullmatch('[a-f0-9]{64}',row[key]) for key in ('owner_command_sha256','spec_sha256'))
                or not isinstance(row['output_dir'],str) or not Path(row['output_dir']).is_absolute()
                or any(type(row[key]) is not bool for key in ('reserved','uncertain'))):
            raise ValueError('Invalid live adoption worker binding')
        seen.add(row['job_id'])


def active_generation(root):
    root=Path(root);pointer=root/POINTER_FILE
    if pointer.is_symlink():raise ValueError('Global active pointer cannot be linked')
    if not pointer.exists():return None
    record=json.loads(pointer.read_bytes());owner=json.loads((root/OWNER_FILE).read_bytes())
    identifier=record.get('generation_id')
    if (record.get('schema_version')!=1 or type(record.get('fence')) is not int or record['fence']<1
            or not _hex(record.get('sealed_sha256'),64)
            or record.get('installation_id')!=owner.get('installation_id') or not isinstance(identifier,str)
            or len(identifier)!=32 or any(c not in '0123456789abcdef' for c in identifier)):
        raise ValueError('Invalid owned global generation pointer')
    generation=root/'.global-generations'/identifier
    if any(p.is_symlink() for p in (generation,generation.parent)) or not generation.is_dir():
        raise ValueError('Global generation is missing or linked')
    seal=generation/'.global-generation.json'
    if seal.is_symlink():raise ValueError('Global generation seal is linked')
    data=json.loads(seal.read_bytes())
    if data.get('schema_version')!=1 or data.get('installation_id')!=record['installation_id'] or data.get('generation_id')!=identifier:
        raise ValueError('Global generation ownership is invalid')
    if data.get('sealed_sha256')!=record.get('sealed_sha256'):raise ValueError('Global generation seal differs from pointer')
    adoption=data.get('live_adoptions')
    if adoption is not None:
        _validate_adoptions(adoption,record['installation_id'])
        bound=hashlib.sha256(json.dumps(adoption,sort_keys=True,separators=(',',':')).encode()).hexdigest()
        if record.get('live_adoptions_sha256')!=bound:
            raise ValueError('Live control adoption differs from its published pointer')
    elif record.get('live_adoptions_sha256') is not None:
        raise ValueError('Live control adoption seal is missing')
    return generation,record


def resolve_store_path(path):
    path=Path(path).expanduser().absolute();root,owner=owned_root(path)
    if root is None:return path
    _validate_committed_attachment(root, owner)
    _check_cutover_journals(root)
    relative=path.relative_to(root).as_posix()
    declared=(relative in owner['scopes'].values() or any(path.is_relative_to(root/owner['scopes'][key]) for key in ('local_journals','remote_journals')))
    if declared and any(p.is_symlink() for p in (path,*path.parents) if p==root or p.is_relative_to(root)):
        raise ValueError('Declared global control paths cannot follow links')
    active=active_generation(root)
    if not active:return path
    if not declared:return path
    return active[0]/relative


def _assert_current_store(root,owner,path):
    path=Path(path).absolute();relative=path.relative_to(root)
    active=active_generation(root)
    scopes=set(owner['scopes'].values())
    declared=(relative.as_posix() in scopes or any(path.is_relative_to(root/owner['scopes'][key]) for key in ('local_journals','remote_journals')))
    if declared and active:
        raise ValueError('Global generation changed; restart this store before accessing it')
    if relative.parts and relative.parts[0]=='.global-generations':
        if not active or not path.is_relative_to(active[0]):
            raise ValueError('This store belongs to a retired global generation; restart required')


@contextmanager
def store_admission(path,*,exclusive=False,wait=False):
    root,owner=owned_root(path)
    if root is None:
        yield
    else:
        with maintenance_guard(root,exclusive=exclusive,wait=wait):
            _validate_committed_attachment(root, owner)
            _check_cutover_journals(root)
            _assert_current_store(root,owner,path)
            yield


def configured_admission_root():
    value=os.environ.get('VISION_AI_STUDIO_USER_DATA_DIR')
    if not value:return None
    root,_=owned_root(Path(value))
    return root


def _validate_committed_attachment(root, owner):
    if (root / 'application-update-pending.json').exists():
        raise ValueError('Legacy application update is unfinished. Restore a committed backup before opening this store.')
    pointer = root / 'application-active.json'
    if pointer.exists():
        data = json.loads(pointer.read_bytes())
        current = active_generation(root)
        if (not isinstance(data, dict) or set(data) != {'schema_version', 'installation_id', 'update_id', 'application_generation', 'database_pointer'}
                or type(data['schema_version']) is not int or data['schema_version'] != 1
                or data['installation_id'] != owner['installation_id'] or not _hex(data['update_id'], 32)
                or data['application_generation'] != data['update_id'] or current is None or data['database_pointer'] != current[1]):
            raise ValueError('Legacy application and database generations disagree. Restore a committed backup.')


def _check_cutover_journals(root):
    directory = root / '.global-migrations'
    if directory.exists():
        for entry in directory.iterdir():
            journal = entry / 'journal.json'
            message = 'Legacy store cutover is unfinished. Restore a committed backup before starting the server.'
            if entry.is_symlink() or not entry.is_dir() or journal.is_symlink() or not journal.is_file() or not (root / POINTER_FILE).is_file():
                raise ValueError(message)
            try:
                record = json.loads(journal.read_bytes())
            except (OSError, ValueError) as exc:
                raise ValueError(message) from exc
            if not isinstance(record, dict) or record.get('status') not in ('applied', 'restored'):
                raise ValueError(message)


@contextmanager
def startup_admission():
    root=configured_admission_root()
    if root is None:yield
    else:
        with store_admission(root):yield


def validate_startup_scopes(project_dir,shared_auth_dir):
    root=configured_admission_root()
    if root is None:return
    _,owner=owned_root(root);scopes=owner['scopes']
    actual={'context':Path(project_dir).absolute()/'.context.sqlite3',
            'accounts':Path(shared_auth_dir).absolute()/'accounts.sqlite' if shared_auth_dir else None,
            'ledger':root/'jobs/ledger.sqlite3','profiles':root/'compute_profiles.json',
            'leases':Path(os.environ.get('VISION_RESOURCE_LEASE_DB') or root/'resource_leases.sqlite3').absolute()}
    if any(value!=root/scopes[key] for key,value in actual.items()):
        raise ValueError('Owned global startup scopes differ from declared installation; no partial attachment')
    for value in actual.values():
        resolve_store_path(value)
