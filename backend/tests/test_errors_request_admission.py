"""Real fresh create_app middleware/Storage writes, not a synthetic route."""
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace
import pytest

def files(root):
    return {str(p.relative_to(root)):hashlib.sha256(p.read_bytes()).hexdigest()
            for p in root.rglob('*') if p.is_file()}

@pytest.fixture
def original_app(tmp_path,monkeypatch):
    from backend import main
    from fastapi.testclient import TestClient
    # The health control exercises the real route without querying a GPU.
    monkeypatch.setattr(main,'get_device',lambda:'cpu')
    monkeypatch.setattr(main,'get_device_info',lambda dev:SimpleNamespace(device_type='cpu',device_name='Owned source test CPU',is_accelerated=False,torch_version='controlled'))
    root=tmp_path/'fresh-projects';app=main.create_app(project_dir=str(root))
    client=TestClient(app)
    # Deliberately do not enter lifespan: startup tasks are a separate gate.
    try:yield root,app,client
    finally:client.close()

def test_actual_errors_GET_creates_project(original_app):
    root,app,client=original_app
    before=files(root)
    assert not (root/'default_project').exists()
    with app.state.context_registry._db() as db:assert db.execute('SELECT COUNT(*) FROM projects').fetchone()[0]==0
    response=client.get('/api/errors',headers={'x-vision-token':app.state.api_token})
    assert response.status_code==200 and response.json()['errors']
    created=files(root);assert created!=before
    assert (root/'default_project/project.json').is_file()
    assert app.state.current_project['project_dir']==str(root/'default_project')
    with app.state.context_registry._db() as db:assert db.execute('SELECT COUNT(*) FROM projects').fetchone()[0]==1

def test_actual_error_catalog_body_is_preserved(original_app):
    from fastapi.encoders import jsonable_encoder
    from backend.utils.error_catalog import get_all_errors,get_error
    root,app,client=original_app
    headers={'x-vision-token':app.state.api_token}
    response=client.get('/api/errors',headers=headers)
    assert response.status_code==200 and response.json()==jsonable_encoder({'errors':list(get_all_errors().values())})
    item=client.get('/api/errors/ERR_001',headers=headers)
    assert item.status_code==200 and item.json()==jsonable_encoder(get_error('ERR_001'))

def test_real_health_control_has_no_project_Storage_writes(original_app):
    root,app,client=original_app
    before=files(root)
    response=client.get('/health')
    assert response.status_code==200 and response.json()['status']=='ok'
    assert files(root)==before and not (root/'default_project').exists()
