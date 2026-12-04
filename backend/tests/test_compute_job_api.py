from pathlib import Path
import pytest
from fastapi.testclient import TestClient


def clients(tmp_path):
    from backend.main import create_app
    app=create_app(str(tmp_path/'projects'),str(tmp_path/'auth'))
    admin=TestClient(app,headers={'X-Vision-Token':app.state.api_token})
    admin.post('/api/accounts/bootstrap',json={'username':'admin','password':'long password 123'})
    admin.headers['Authorization']='Bearer '+admin.post('/api/accounts/login',json={'username':'admin','password':'long password 123'}).json()['token']
    project=admin.post('/api/project/create',json={'name':'A'}).json()
    created=admin.post('/api/accounts/users',json={'username':'viewer','password':'long password 456'}).json()
    admin.put('/api/accounts/projects/'+project['id']+'/members',json={'user_id':created['id'],'role':'viewer'})
    viewer=TestClient(app,headers={'Authorization':'Bearer '+admin.post('/api/accounts/login',json={'username':'viewer','password':'long password 456'}).json()['token'],'X-Vision-Project':project['id']})
    return app,admin,viewer,project


def test_shared_viewer_cannot_inspect_server_ssh_profiles_or_other_project_leases(tmp_path,monkeypatch):
    monkeypatch.setenv('VISION_AI_STUDIO_USER_DATA_DIR',str(tmp_path/'user'))
    app,admin,viewer,project=clients(tmp_path)
    from backend.engine.shared_scheduler import shared_leases
    leases=shared_leases();leases.acquire('foreign','host','0',remote=True,project_id='other')
    leases.acquire('own','host','1',remote=True,project_id=project['id'])
    assert viewer.get('/api/compute/profiles').status_code==404
    rows=viewer.get('/api/compute/reservations').json()['reservations']
    assert [row['job_id'] for row in rows]==['own']
    assert all('owner' not in row for row in rows)
    assert admin.get('/api/compute/profiles').status_code==404


def test_compute_api_exposes_real_family_and_distributed_contract(tmp_path,monkeypatch):
    monkeypatch.setenv('VISION_AI_STUDIO_USER_DATA_DIR',str(tmp_path/'user'))
    _,admin,viewer,project=clients(tmp_path)
    capabilities = admin.get('/api/compute/capabilities').json()
    assert set(capabilities['training_tasks']) == {'classification','detection','segmentation','anomaly'}
    assert capabilities['distributed_tasks'] == []
    assert admin.get('/api/compute/targets').status_code == 404
    assert admin.post('/api/compute/jobs', json={}).status_code == 405
