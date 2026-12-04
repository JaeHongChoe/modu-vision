"""Open an existing desktop store after a stopped-server upgrade."""
import json

import pytest

from backend.engine.global_store_paths import OWNER_FILE, POINTER_FILE, SUPPORTED_SCOPES, startup_admission
from backend.engine.job_store import JobStore


@pytest.fixture
def committed_store(tmp_path, monkeypatch):
    root = tmp_path.resolve()
    monkeypatch.setenv('VISION_AI_STUDIO_USER_DATA_DIR', str(root))
    stat = root.stat()
    installation = '1' * 32
    generation_id = '2' * 32
    owner = {'schema_version': 1, 'installation_id': installation, 'scopes': SUPPORTED_SCOPES,
             'root_identity': {'path': str(root), 'device': stat.st_dev, 'inode': stat.st_ino}}
    pointer = {'schema_version': 1, 'installation_id': installation, 'generation_id': generation_id,
               'sealed_sha256': 'f' * 64, 'fence': 1}
    generation = root / '.global-generations' / generation_id
    generation.mkdir(parents=True)
    journal = root / '.global-migrations' / generation_id / 'journal.json'
    journal.parent.mkdir(parents=True)
    for path, value in [(root / OWNER_FILE, owner), (generation / '.global-generation.json', pointer),
                        (root / POINTER_FILE, pointer), (journal, {'status': 'applied'}),
                        (root / 'application-active.json', {'schema_version': 1, 'installation_id': installation,
                         'update_id': generation_id, 'application_generation': generation_id, 'database_pointer': pointer})]:
        path.write_text(json.dumps(value), encoding='utf-8')
    return root, generation, journal


def test_existing_store_opens_committed_database(committed_store):
    root, generation, _ = committed_store
    relative = SUPPORTED_SCOPES['ledger']
    with startup_admission():
        store = JobStore(root / relative)
    assert store.path == generation / relative and store.path.is_file()
    assert not (root / relative).exists()


@pytest.mark.parametrize('state', ['prepared', 'restoring', 'pending_application', 'mismatched_pointer', 'missing_pointer'])
def test_unfinished_cutover_refuses_before_ledger_creation(committed_store, state):
    root, generation, journal = committed_store
    if state == 'missing_pointer':
        (root / POINTER_FILE).unlink()
        (root / 'application-active.json').unlink()
    elif state == 'pending_application':
        (root / 'application-update-pending.json').write_text('{}', encoding='utf-8')
    elif state == 'mismatched_pointer':
        path = root / 'application-active.json'
        pointer = json.loads(path.read_bytes())
        pointer['database_pointer']['fence'] += 1
        path.write_text(json.dumps(pointer), encoding='utf-8')
    else:
        journal.write_text(json.dumps({'status': state}), encoding='utf-8')
    with pytest.raises(ValueError, match='Restore a committed backup'):
        with startup_admission():
            JobStore(root / SUPPORTED_SCOPES['ledger'])
    assert not (generation / SUPPORTED_SCOPES['ledger']).exists()
