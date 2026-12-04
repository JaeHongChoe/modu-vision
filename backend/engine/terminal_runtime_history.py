"""Validate ended recovery journals without acquiring worker authority.

Only an original owned installation with current control schemas is supported.
Live/uncertain sessions still require their own ownership protocol. Remote
records are archival only: no connection, launch, signal or lease is created.
"""
import hashlib
import json
import math
from pathlib import Path, PurePosixPath
import re
import sqlite3
from backend.engine.migration_inventory import bounded_file_bytes, bounded_file_digest, bounded_file_snapshot

TERMINAL = {'completed', 'failed', 'aborted'}
MAX_JSON_BYTES = 1024 * 1024


def _unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError('Duplicate runtime history key')
        result[key] = value
    return result


def _file(root, path):
    path = Path(path).absolute()
    if (not path.is_relative_to(root) or not path.resolve().is_relative_to(root)
            or any(p.is_symlink() for p in (path, *path.parents)) or not path.is_file()):
        raise ValueError('Runtime history must stay in the unlinked original installation')
    return path


def _read(root, path):
    path = _file(root, path)
    raw = bounded_file_bytes(path, max_bytes=MAX_JSON_BYTES)
    value = json.loads(raw, object_pairs_hook=_unique)
    if not isinstance(value, dict):
        raise ValueError('Runtime history must be a JSON object')
    return value, raw


def validate_local(root, scopes, path, journal):
    """Read-only, current-schema local exit/spec/copy proof; not live adoption."""
    root = Path(root).absolute()
    identifier = journal.get('job_id')
    if (not isinstance(identifier, str) or not re.fullmatch(r'job_[A-Za-z0-9_-]{1,123}', identifier)
            or Path(path).name != identifier + '.json' or journal.get('protocol_version') != 1
            or journal.get('status') not in TERMINAL or journal.get('worker_exit_confirmed') is not True):
        raise ValueError('Only exact confirmed ended current local runtime journals can migrate')
    token = journal.get('owner_token')
    created = journal.get('owner_created_at')
    if (not isinstance(token, str) or not re.fullmatch('[0-9a-f]{32}', token)
            or type(journal.get('owner_pid')) is not int or journal['owner_pid'] < 1
            or journal.get('owner_session') != journal['owner_pid']
            or type(created) not in (float, int) or not math.isfinite(created) or created <= 0
            or not isinstance(journal.get('owner_username'), str) or not journal['owner_username']):
        raise ValueError('Local runtime history lacks original session ownership proof')
    output = Path(journal['output_dir']).absolute()
    spec_path = _file(root, journal['spec_path'])
    if spec_path != output / 'local_spec.json':
        raise ValueError('Runtime launch specification differs from its original output')
    spec, raw = _read(root, spec_path)
    if hashlib.sha256(raw).hexdigest() != journal.get('spec_sha256'):
        raise ValueError('Runtime history launch specification changed')
    if (spec.get('protocol_version') != 1 or spec.get('job_id') != identifier
            or spec.get('output_dir') != str(output)
            or spec.get('lease_path') != str(root / scopes['leases'])
            or not isinstance(spec.get('lease_owner'), str) or not spec['lease_owner']
            or spec.get('task') != journal.get('task') or spec.get('preset') != journal.get('preset')):
        raise ValueError('Runtime history specification belongs to another job or lease store')
    _, run_raw = _read(root, output / 'local_job.json')
    _, index_raw = _read(root, path)
    if index_raw != run_raw:
        raise ValueError('Runtime recovery index differs from the original run-local journal')
    from backend.engine.local_training_worker import _liveness
    if _liveness(journal) is not False:
        raise ValueError('Runtime session is live or uncertain; migration cannot adopt it as ended')


def registered_model_output(models, journal):
    """The exact native specialist alias is the only alternate model namespace."""
    launch = journal.get('launch_spec') or {}
    alias = launch.get('local_model_id') if isinstance(launch, dict) else None
    if alias is None:
        return Path(models) / journal['job_id']
    if (journal.get('operation') != 'train'
            or journal.get('task') not in {'rotation', 'ocr', 'rotated_detection', 'enhancement', 'defect_gan'}
            or not isinstance(alias, str) or not re.fullmatch('[0-9a-f]{32}', alias)
            or journal.get('job_id') != 'job_' + alias):
        raise ValueError('Historical specialist and remote identity differ')
    return Path(models) / journal['task'] / alias


def journal_blockers(source_root, scopes, *, installation_root=None, live_jobs=frozenset(),live_remote_jobs=frozenset()):
    """Inspect every declared index file before a drained generation is copied."""
    from contextlib import closing, contextmanager
    from backend.engine.migration_inventory import owned_file_snapshot

    @contextmanager
    def _read_db(path):
        with owned_file_snapshot(path) as copy, closing(sqlite3.connect(copy.resolve().as_uri() + '?mode=ro', uri=True)) as db:
            yield db

    source_root = Path(source_root).absolute()
    original = Path(installation_root or source_root).absolute()
    errors = []
    entries=[]
    for kind in ('local','remote'):
        index=source_root/scopes[kind+'_journals']
        if not index.exists() and not index.is_symlink():continue
        if index.is_symlink() or not index.is_dir():
            errors.append('Runtime '+kind+' recovery index must be an unlinked directory');continue
        entries.extend((kind,path) for path in sorted(index.iterdir()))
    # The separate live migration validates these exact selected entries, specs,
    # processes, namespaces and fences before asking for terminal history.
    entries=[(kind,path) for kind,path in entries if not ((kind=='local' and path.stem in live_jobs)
        or (kind=='remote' and path.stem in live_remote_jobs))]
    if len(entries) > 1000:
        return errors + ['Runtime history exceeds the bounded 1000-journal conversion']
    if not entries:return errors
    try:
        with _read_db(source_root / scopes['ledger']) as db:
            db.row_factory = sqlite3.Row
            rows={}
            for _,path in entries:
                row=db.execute('SELECT * FROM jobs WHERE id=?',(path.stem,)).fetchone()
                if row is not None:rows[row['id']]=dict(row)
        with _read_db(source_root / scopes['context']) as db:
            locations=list(db.execute('SELECT scope_key,workspace_id,project_id,path FROM project_locations LIMIT 1001'))
        if len(locations)>1000:return errors+['Runtime history exceeds the bounded 1000-project conversion']
    except (OSError,ValueError,sqlite3.Error) as error:
        return errors+['Runtime history control stores are unavailable: '+str(error)]
    for kind,path in entries:
        try:
            journal, raw = _read(original, path)
            if kind == 'remote':
                raise ValueError('Remote worker exit cannot be confirmed')
            validate_local(original,scopes,path,journal)
            row = rows.get(journal['job_id'])
            if row is None or row['state'] != journal['status' if kind=='local' else 'state'] or row['output_dir'] != journal['output_dir']:
                raise ValueError('Runtime history lacks its exact terminal ledger record')
            output = Path(row['output_dir'])
            matches = [r for r in locations if output.is_relative_to(Path(r[3]))]
            if len(matches) != 1:
                raise ValueError('Runtime output lacks one original registered project')
            key, workspace, project_id, directory = matches[0]
            project, _ = _read(original, Path(directory) / 'project.json')
            if (project.get('id') != project_id or output != registered_model_output(project.get('models_dir', ''), journal)):
                raise ValueError('Runtime output differs from its original registered models')
            if row['source'] == 'legacy_migration':
                spec = json.loads(row['spec_json'], object_pairs_hook=_unique)
                if spec.get('legacy_sha256') != hashlib.sha256(raw).hexdigest():
                    raise ValueError('Runtime historical source changed after ledger import')
            if row['workspace_id'] != 'legacy' and (row['workspace_id'], row['project_key'], row['project_id']) != (workspace, key, project_id):
                raise ValueError('Runtime history namespace differs from its original project')
        except (ValueError, OSError, KeyError, TypeError) as exc:
            errors.append(path.name + ': ' + str(exc))
    return errors
