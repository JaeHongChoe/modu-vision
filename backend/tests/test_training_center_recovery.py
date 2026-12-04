"""The common inventory must retain scoped ledger-only jobs after a restart."""
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from backend.main import create_app
from backend.engine.job_store import JobStore
from backend.api import routes_training


@pytest.mark.parametrize('source_kind',['unset','empty','path'])
def test_inventory_source_envelope_matches_renderer_without_changing_project(tmp_path,monkeypatch,source_kind):
    monkeypatch.setenv('VISION_AI_STUDIO_USER_DATA_DIR',str(tmp_path/'userData'))
    app=create_app(project_dir=str(tmp_path/'projects'))
    client=TestClient(app,headers={'X-Vision-Token':app.state.api_token})
    created=client.post('/api/project/create',json={'name':'Empty task center','task':'classification'})
    assert created.status_code==200,created.text
    project=created.json()
    assert project['source_dataset_dir'] is None
    expected_source=''
    stored_source=None
    if source_kind!='unset':
        if source_kind=='path':
            source=tmp_path/'local source 한글';source.mkdir()
            expected_source=str(source.resolve())
        stored_source=expected_source
        updated=client.put('/api/project/update',json={'source_dataset_dir':expected_source})
        assert updated.status_code==200,updated.text
    manifest=Path(project['project_dir'])/'project.json'
    before=manifest.read_bytes()

    response=client.get('/api/training-workspace/tasks')
    assert response.status_code==200,response.text
    inventory=response.json()
    assert inventory['source_dataset_path']==expected_source
    assert inventory['labelset_id']=='default'
    assert inventory['tasks']==[] and inventory['errors']==[] and inventory['reservations']==[]
    current=client.get('/api/project/current')
    assert current.status_code==200,current.text
    assert current.json()['id']==project['id']
    assert current.json()['source_dataset_dir']==stored_source
    assert manifest.read_bytes()==before


@pytest.mark.parametrize('task',['classification','segmentation','detection','anomaly',])
def test_common_inventory_reopens_ledger_only_failure_without_new_execution(tmp_path,monkeypatch,task):
    monkeypatch.setenv('VISION_AI_STUDIO_USER_DATA_DIR',str(tmp_path/'userData'))
    app=create_app(project_dir=str(tmp_path/'projects'))
    client=TestClient(app,headers={'X-Vision-Token':app.state.api_token})
    project=client.post('/api/project/create',json={'name':'Retained job','task':'classification'}).json()
    source=tmp_path/'source';source.mkdir()
    assert client.put('/api/project/update',json={'source_dataset_dir':str(source)}).status_code==200
    context=app.state.context_registry.context(project,None)
    store=JobStore(tmp_path/'owned-jobs.sqlite3')
    monkeypatch.setattr(routes_training,'job_ledger',lambda:store)
    monkeypatch.setattr(routes_training,'training_job_manager',routes_training.TrainingJobManager())
    ref=store.submit(context,app.state.context_registry.project_key(context),'training',
                     {'task':task,'dataset_path':str(source),'labelset_id':'default'},
                     job_id='job_retained',output_dir=str(Path(project['models_dir'])/'job_retained'))
    store.transition(ref.id,ref.revision,'fail',{'reason':'Controlled preparation failure'})
    before=store.record(ref.id)
    inventory=client.get('/api/training-workspace/tasks');assert inventory.status_code==200,inventory.text
    own=[row for row in inventory.json()['tasks'] if row['job_id']==ref.id]
    assert len(own)==1
    assert own[0]['task']==task and own[0]['status']=='failed'
    assert own[0]['execution_job_id']==ref.id and own[0]['model_id']==ref.id
    assert 'Controlled preparation failure' in own[0]['error']['message']
    assert store.record(ref.id)==before and not Path(before['output_dir']).exists()
    other=client.post('/api/project/create',json={'name':'Other project','task':'classification'}).json()
    assert other['id']!=project['id']
    assert client.put('/api/project/update',json={'source_dataset_dir':str(source)}).status_code==200
    assert not any(row['job_id']==ref.id for row in client.get('/api/training-workspace/tasks').json()['tasks'])


def test_ledger_readback_preserves_declared_labelset_without_rebinding_it():
    row={'id':'job_saved','spec_json':json.dumps({'task':'classification','dataset_path':'/source','labelset_id':'reviewed-v2'}),'output_dir':'/owned/models/job_saved'}
    record=routes_training._ledger_job_record(row,'failed','Preserved failure')
    assert record.dataset_binding=={'labelset_id':'reviewed-v2'}


def test_retired_native_jobs_stop_only_before_claim_and_report_the_other_owner(tmp_path, monkeypatch):
    from types import SimpleNamespace

    monkeypatch.setenv('VISION_AI_STUDIO_USER_DATA_DIR', str(tmp_path / 'userData'))
    app = create_app(project_dir=str(tmp_path / 'projects'))
    client = TestClient(app, headers={'X-Vision-Token': app.state.api_token})
    project = client.post('/api/project/create', json={'name': 'Native recovery'}).json()
    context = app.state.context_registry.context(project, None)
    key = app.state.context_registry.project_key(context)
    store = routes_training.job_ledger()
    def enqueue():
        ref = store.submit(context, key, 'specialist_training', {'task': 'rotation'},
                           output_dir=project['models_dir'])
        store.enqueue(ref.id, ref.revision)
        return ref.id

    waiting = enqueue()
    owned = enqueue()
    attempt = store.claim(owned, 'original-worker', lease_seconds=600)
    before = store.record(owned)
    routes_training.reconcile_job_ledger(SimpleNamespace(list_jobs=lambda: []))
    interrupted = client.get('/api/training/status', params={'job_id': waiting}).json()
    assert interrupted['status'] == 'interrupted'
    assert 'rotation' in interrupted['error']['message']
    for response in (client.get('/api/training/status', params={'job_id': owned}),
                     client.post('/api/training/stop', json={'job_id': owned})):
        assert response.status_code == 409, response.text
        assert '다른 백엔드 프로세스가 소유' in response.json()['detail']
    assert store.record(owned) == before
    assert store.attempts(owned)[0]['fencing_token'] == attempt.fencing_token
    assert store.cancel_intent(owned) is None
