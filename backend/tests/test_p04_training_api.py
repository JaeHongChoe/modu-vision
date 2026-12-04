import json
from pathlib import Path

from fastapi.testclient import TestClient



def client(tmp_path):
    from backend.main import create_app
    app = create_app(project_dir=str(tmp_path / 'projects'))
    return TestClient(app, headers={'X-Vision-Token': app.state.api_token})




def test_orphan_search_reopens_as_interrupted_and_cancel_is_terminal(tmp_path):
    from backend.engine.automated_trials import _write
    api=client(tmp_path);project=api.post('/api/project/create',json={'name':'Interrupted trials'}).json()
    root=Path(project['models_dir'])/'automated_training'
    for index,(file,status) in enumerate((('submission.json','queued'),('search.json','running'),('search.json','stopping'))):
        identifier=f'{index+1:032x}'
        trial_id=f'job_{index+100:032x}';candidate=Path(project['models_dir'])/trial_id;candidate.mkdir(parents=True)
        _write(root/identifier/file,{'search_id':identifier,'status':status,'task':'classification','mode':'search','owner_pid':999999,
            'source_dataset_path':'/source','dataset_path':'/owned','created_at':1,'trials':[{'trial_id':trial_id,'status':'running'}],'winner':None})
        reopened=api.get('/api/automated-training/jobs/'+identifier)
        assert reopened.status_code==200,reopened.text
        assert reopened.json()['status']=='interrupted'
        assert reopened.json()['trials'][0]['status']=='interrupted'
        assert json.loads((root/identifier/file).read_text())['status']=='interrupted'
        assert json.loads((candidate/'job_receipt.json').read_text())['status']=='interrupted'
        assert api.post('/api/automated-training/jobs/'+identifier+'/cancel').json()['status']=='interrupted'
    assert all(row['status']=='interrupted' for row in api.get('/api/automated-training/jobs').json()['jobs'])




def test_measured_trials_api_binds_snapshot_persists_winner_and_excludes_other_project(tmp_path, monkeypatch):
    from backend.tests.test_automated_trials import data, TinyProbe
    import backend.engine.trainer as trainer
    import backend.engine.exporter as exporter
    import torch
    monkeypatch.setattr(trainer, 'create_classification_model', lambda backbone, **kwargs: TinyProbe(backbone))
    def reconstruct(path):
        payload=torch.load(path,weights_only=True);model=TinyProbe(payload['backbone'])
        model.load_state_dict(payload['model_state_dict']);return model.eval(),payload,None
    monkeypatch.setattr(exporter,'load_checkpoint_and_reconstruct_model',reconstruct)
    api=client(tmp_path);api.post('/api/project/create',json={'name':'Trials'})
    source=tmp_path/'data';data(source);api.put('/api/project/update',json={'source_dataset_dir':str(source)})
    result=api.post('/api/automated-training/start',json={'task':'classification','dataset_path':str(source),'background':False,
        'epochs_per_trial':1,'budget':{'max_trials':2,'max_total_epochs':2,'max_seconds':60},
        'search_space':{'architectures':['dinov3_vits16','dinov3_vitb16'],'image_sizes':[32],'batch_sizes':[2]}})
    assert result.status_code==200,result.text
    saved=result.json();assert saved['status']=='completed' and saved['winner']
    assert saved['training_provenance']['dataset_version_id']
    assert api.get('/api/automated-training/jobs/'+saved['search_id']).json()['winner']['checkpoint_sha256']==saved['winner']['checkpoint_sha256']
    api.post('/api/project/create',json={'name':'Other'})
    assert api.get('/api/automated-training/jobs/'+saved['search_id']).status_code==404


def test_search_cancel_after_measured_callback_has_no_published_search_winner(tmp_path, monkeypatch):
    from backend.tests.test_automated_trials import data,TinyProbe
    from backend.engine.automated_trials import run_automated_training
    import backend.engine.trainer as trainer
    import backend.engine.exporter as exporter
    import threading,torch
    monkeypatch.setattr(trainer,'create_classification_model',lambda backbone,**kwargs:TinyProbe(backbone))
    monkeypatch.setattr(exporter,'load_checkpoint_and_reconstruct_model',lambda path:(TinyProbe('dinov3_vits16'),torch.load(path,weights_only=True),None))
    source=tmp_path/'data';data(source);event=threading.Event()
    def cancel_after_measurement(record):
        if record['trials'] and record['trials'][-1]['status']=='completed':event.set()
    result=run_automated_training(task='classification',dataset_path=source,models_dir=tmp_path/'models',mode='quick',epochs_per_trial=1,
        base_config={'image_size':32},cancel_event=event,on_progress=cancel_after_measurement)
    assert result['status']=='cancelled' and result['winner'] is None
