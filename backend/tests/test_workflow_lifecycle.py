import json
from pathlib import Path
import pytest


def test_evaluation_snapshots_are_immutable_and_group_only_real_metadata(tmp_path):
    from backend.engine.evaluation_history import EvaluationHistory, grouped_errors
    history = EvaluationHistory(tmp_path)
    payload = {'job_id': 'job_one', 'task': 'classification', 'test_predictions': [
        {'file_path': '/source/a.png', 'ground_truth': 'OK', 'prediction': 'NG', 'product': 'part-A', 'lot': 'lot-1'},
        {'file_path': '/source/b.png', 'ground_truth': 'OK', 'prediction': 'OK'},
    ]}
    first = history.append(payload, {'dataset_fingerprint': 'v1:a', 'checkpoint_sha256': 'a'*64})
    payload['test_predictions'][0]['prediction'] = 'OK'
    second = history.append(payload, {'dataset_fingerprint': 'v1:a', 'checkpoint_sha256': 'a'*64})
    assert first['evaluation_id'] != second['evaluation_id']
    assert history.get(first['evaluation_id'])['result']['test_predictions'][0]['prediction'] == 'NG'
    assert grouped_errors(history.get(first['evaluation_id'])['result']['test_predictions'])['product']['part-A']['errors'] == 1
    path = tmp_path / (first['evaluation_id'] + '.json')
    path.write_text('{}')
    with pytest.raises(ValueError, match='integrity'):
        history.get(first['evaluation_id'])


def test_comparison_cancel_and_recovery_are_durable(tmp_path):
    from backend.engine.evaluation_history import ComparisonJobs
    jobs = ComparisonJobs(tmp_path / 'jobs.sqlite3')
    job = jobs.create({'source_dataset_path': '/source', 'full_test': True})
    jobs.start(job['job_id'], 30)
    jobs.progress(job['job_id'], 7)
    assert ComparisonJobs(tmp_path / 'jobs.sqlite3').get(job['job_id'])['completed_images'] == 7
    jobs.cancel(job['job_id'])
    assert jobs.cancelled(job['job_id'])
    jobs.finish(job['job_id'], 'cancelled')
    assert jobs.get(job['job_id'])['status'] == 'cancelled'


def test_shared_resource_leases_exclude_other_process_and_keep_uncertain_remote(tmp_path):
    from backend.engine.shared_scheduler import ResourceLeases
    first = ResourceLeases(tmp_path / 'leases.sqlite3', owner='process-a', lease_seconds=.01)
    second = ResourceLeases(tmp_path / 'leases.sqlite3', owner='process-b', lease_seconds=.01)
    assert first.acquire('job_a', 'server:22', '0', remote=True)
    assert not second.acquire('job_b', 'server:22', '0', remote=True)
    assert second.acquire('job_c', 'server:22', '1', remote=True)
    first.mark_uncertain('job_a')
    first.release('job_a', terminal=False)
    assert not second.acquire('job_b', 'server:22', 'all', remote=True)
    first.release('job_a', terminal=True)
    second.release('job_c', terminal=True)
    assert second.acquire('job_b', 'server:22', 'all', remote=True)


def test_runtime_device_unavailable_is_error_not_cpu_fallback(monkeypatch):
    from backend.engine.runtime_device import resolve_runtime_device
    import torch
    monkeypatch.setattr(torch.cuda,'is_available',lambda:False)
    with pytest.raises(ValueError,match='unavailable'):resolve_runtime_device('cuda')
    assert str(resolve_runtime_device('cpu'))=='cpu'


def test_remote_warmstart_pins_parent_hash_and_signature(tmp_path):
    from backend.engine.warm_start import WarmStartParent, portable_parent, restore_portable_parent
    import hashlib
    import torch
    checkpoint=tmp_path/'parent.pt'
    torch.save({'task':'classification','backbone':'resnet18','classes':['OK','NG'],'model_state_dict':{'weight':torch.zeros(2,3)}},checkpoint)
    parent=WarmStartParent('job_parent',checkpoint,hashlib.sha256(checkpoint.read_bytes()).hexdigest(),'classification','classification:resnet18',('OK','NG'),'v1:source')
    envelope=portable_parent(parent,tmp_path/'transfer')
    restored=restore_portable_parent(tmp_path/'transfer',envelope,'classification')
    assert restored.lineage()==parent.lineage()
    (tmp_path/'transfer'/'parent.pt').write_bytes(b'tamper')
    with pytest.raises(ValueError,match='hash'):restore_portable_parent(tmp_path/'transfer',envelope,'classification')


def test_new_training_records_exact_version_labelset_and_checkpoint_binding(tmp_path,monkeypatch):
    import torch
    from PIL import Image
    from fastapi.testclient import TestClient
    from backend.main import create_app
    from backend.api import routes_training
    monkeypatch.setenv('VISION_AI_STUDIO_USER_DATA_DIR',str(tmp_path/'user'))
    monkeypatch.chdir(tmp_path)
    manager=routes_training.TrainingJobManager(local_execution='embedded');monkeypatch.setattr(routes_training,'training_job_manager',manager)
    class Trainer:
        def __init__(self,**kwargs):self.output=Path(kwargs['output_dir'])
        def train(self,job_id):
            torch.save({'task':'classification','classes':['OK','NG'],'backbone':'resnet18','model_state_dict':{'weight':torch.zeros(2,3)}},self.output/'best_model.pt')
            (self.output/'model_meta.json').write_text(json.dumps({'task':'classification','classes':['OK','NG'],'backbone':'resnet18'}))
            return {'status':'completed'}
    monkeypatch.setattr(routes_training,'UnifiedAutoMLTrainer',Trainer)
    source=tmp_path/'source'
    for split in ['train','val']:
        for label in ['OK','NG']:
            folder=source/split/label;folder.mkdir(parents=True);Image.new('RGB',(16,16)).save(folder/'one.png')
    app=create_app(project_dir=str(tmp_path/'registry'));client=TestClient(app,headers={'X-Vision-Token':app.state.api_token})
    project=client.post('/api/project/create',json={'name':'Bound training','task':'classification'}).json()
    client.put('/api/project/update',json={'source_dataset_dir':str(source)})
    response=client.post('/api/training/start',json={'task':'classification','dataset_path':str(source),'device':'cpu'})
    assert response.status_code==200,response.text
    payload=response.json();record=manager.get_job(payload['job_id']);record.thread.join()
    assert record.status=='completed'
    binding=payload['training_provenance']
    assert binding['dataset_version_id'].startswith('v_')
    assert binding['labelset_id']=='default'
    assert len(binding['split_sha256'])==64
    output=Path(project['models_dir'])/payload['job_id']
    assert json.loads((output/'job_receipt.json').read_text())['training_provenance']==binding
    assert json.loads((output/'model_meta.json').read_text())['training_provenance']==binding
    assert torch.load(output/'best_model.pt',weights_only=True)['training_provenance']==binding


def test_unknown_ground_truth_never_counts_as_fabricated_error():
    from backend.engine.evaluation_history import grouped_errors
    result=grouped_errors([{'product':'part-A','candidate':{'verdict':'OK'},'ground_truth_verdict':None}])
    assert result['product']['part-A']['errors']==0
    assert result['product']['part-A']['unknown_truth']==1


def test_grouped_binary_metrics_use_actual_class_semantics_and_preserve_class_errors():
    from backend.engine.evaluation_history import grouped_errors
    rows = [
        {'product':'part-A','ground_truth':'Scratch','predicted_class':'OK','is_correct':False},
        {'product':'part-A','ground_truth':'정상','predicted_class':'Scratch','is_correct':False},
        {'product':'part-A','ground_truth':'Scratch','predicted_class':'Dent','is_correct':False},
        {'product':'part-A','ground_truth':'scratch','predicted_class':'normal','is_correct':False},
        {'product':'part-A','ground_truth':'normal','predicted_class':'scratch','is_correct':False},
    ]
    counts = grouped_errors(rows, task='classification')['product']['part-A']
    assert counts == {'samples':5,'errors':5,'misses':2,'overkill':2,'unknown_truth':0}
    comparison = grouped_errors([
        {'product':'part-A','ground_truth':'background','ground_truth_verdict':'OK','candidate':{'verdict':'OK'}},
        {'product':'part-A','ground_truth':'Scratch','ground_truth_verdict':None,'candidate':{'verdict':'NG'}},
    ], task='segmentation')['product']['part-A']
    assert comparison == {'samples':2,'errors':0,'misses':0,'overkill':0,'unknown_truth':1}


def test_ocr_grouped_errors_do_not_treat_transcript_as_binary_verdict(tmp_path):
    from backend.engine.evaluation_history import EvaluationHistory
    rows = [{'product':'part-A','ground_truth':'NG','predicted_class':'OK'}]
    history = EvaluationHistory(tmp_path)
    record = history.append({'task':'ocr','test_predictions':rows}, {'task':'ocr'})
    assert record['grouped_errors']['product']['part-A'] == {
        'samples':1,'errors':1,'misses':0,'overkill':0,'unknown_truth':0,
    }


def test_shared_lease_blocks_real_second_process(tmp_path):
    import subprocess
    import sys
    from backend.engine.shared_scheduler import ResourceLeases
    path=tmp_path/'leases.sqlite3';leases=ResourceLeases(path,owner='first')
    assert leases.acquire('job_a','test-server','0',remote=True)
    script="from backend.engine.shared_scheduler import ResourceLeases;import sys;print(ResourceLeases(sys.argv[1],owner='second').acquire('job_b','test-server','0',remote=True))"
    completed=subprocess.run([sys.executable,'-c',script,str(path)],capture_output=True,text=True,check=True)
    assert completed.stdout.strip()=='False'
    leases.release('job_a',terminal=True)




def test_gpu_lease_context_renews_while_running_and_releases_on_error(tmp_path, monkeypatch):
    from backend.engine.shared_scheduler import ResourceLeases,compute_lease_scope
    from types import SimpleNamespace
    import threading
    from backend.engine import shared_scheduler

    # Advance the lease clock explicitly. The heartbeat thread and database stay real.
    now = 100.0
    monkeypatch.setattr(shared_scheduler, 'time', SimpleNamespace(time=lambda: now))
    first=ResourceLeases(tmp_path/'leases.sqlite3',owner='first',lease_seconds=.06)
    second=ResourceLeases(tmp_path/'leases.sqlite3',owner='second',lease_seconds=.06)
    renewed = threading.Event()
    heartbeat = first.heartbeat

    def observe_renewal(job_id):
        updated = heartbeat(job_id)
        if updated and first.list()[0]['expires'] > 100.06:
            renewed.set()
        return updated

    monkeypatch.setattr(first, 'heartbeat', observe_renewal)
    with pytest.raises(RuntimeError,match='fixture failure'):
        with compute_lease_scope('family_a','cuda',leases=first):
            original_expiry = first.list()[0]['expires']
            now += .04
            assert renewed.wait(10)
            now += .04
            assert original_expiry < now < first.list()[0]['expires']
            assert not second.acquire('family_b','local-compute','all')
            raise RuntimeError('fixture failure')
    assert second.acquire('family_b','local-compute','all')


def test_binding_refreshes_family_checkpoint_hash_after_inserting_lineage(tmp_path):
    import torch,hashlib
    from backend.engine.training_provenance import persist_model_binding
    model=tmp_path/'best_model.pt';torch.save({'task':'ocr','model_state_dict':{}},model)
    old=hashlib.sha256(model.read_bytes()).hexdigest()
    (tmp_path/'model_meta.json').write_text(json.dumps({'task':'ocr','checkpoint_sha256':old}))
    persist_model_binding(tmp_path,{'dataset_version_id':'v_fixture'})
    meta=json.loads((tmp_path/'model_meta.json').read_text())
    assert meta['checkpoint_sha256']==hashlib.sha256(model.read_bytes()).hexdigest()!=old


def test_source_labelme_labels_are_frozen_before_preparation(tmp_path):
    from backend.main import create_app
    from fastapi.testclient import TestClient
    from backend.engine.training_provenance import bind_training_version,frozen_annotation_root
    from backend.engine.annotation_storage import dataset_annotation_dir
    from PIL import Image
    source=tmp_path/'source';source.mkdir();Image.new('RGB',(16,16)).save(source/'one.png')
    original={'imagePath':'one.png','imageWidth':16,'imageHeight':16,'shapes':[{'label':'old','shape_type':'rectangle','points':[[1,1],[8,8]]}]}
    (source/'one.json').write_text(json.dumps(original))
    app=create_app(project_dir=str(tmp_path/'registry'));client=TestClient(app,headers={'X-Vision-Token':app.state.api_token})
    client.post('/api/project/create',json={'name':'Frozen source labels','task':'detection'})
    project=client.put('/api/project/update',json={'source_dataset_dir':str(source)}).json()
    binding=bind_training_version(project,source)
    output=tmp_path/'job';output.mkdir()
    root=frozen_annotation_root(binding,source,output)
    copied=dataset_annotation_dir(source,root,use_scope=False)/'one.json'
    assert json.loads(copied.read_text())['shapes']==original['shapes']
    assert json.loads(copied.read_text())['annotations'][0]['bbox']==[1,1,8,8]
    (source/'one.json').write_text('{}')
    assert json.loads(copied.read_text())['shapes']==original['shapes']
