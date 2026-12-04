"""Comparison target binding uses the production route and portable worker path."""
import json
import hashlib
from pathlib import Path
from types import SimpleNamespace

import pytest
from PIL import Image
from backend.api import routes_model_comparisons as routes
from backend.tests.test_model_comparisons import _client, _checkpoint

pytestmark = pytest.mark.usefixtures("isolated_comparison_dispatch")


@pytest.fixture
def comparison(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv('VISION_AI_STUDIO_USER_DATA_DIR', str(tmp_path/'userdata'))
    source=tmp_path/'source';folder=source/'test'/'OK';folder.mkdir(parents=True)
    Image.new('RGB',(32,32),'white').save(folder/'part.png')
    client=_client(tmp_path)
    project=client.post('/api/project/create',json={'name':'Target bound comparison','task':'classification'}).json()
    assert client.put('/api/project/update',json={'source_dataset_dir':str(source)}).status_code==200
    project['source_dataset_dir']=str(source)
    for job in ['job_incumbent','job_candidate']:
        _checkpoint(Path(project['models_dir'])/job,source,routes._fingerprint(source),0)
    payload={'source_dataset_path':str(source),'task':'classification','incumbent_job_id':'job_incumbent',
             'candidate_job_id':'job_candidate','full_test':True,'execution_target':'local_cpu',
             'compute_profile_id':None,'device':'cpu'}
    return client,project,source,payload,None


def test_legacy_cpu_idempotency_replay_stays_same_job_with_new_explicit_defaults(tmp_path):
    from backend.tests.test_comparison_durable_jobs import coordinator
    from backend.engine.job_store import JobConflict
    jobs,identifier,context,_=coordinator(tmp_path)
    legacy=json.loads(jobs.store.record(identifier)['spec_json'])['request']
    modern={**legacy,'execution_target':'local_cpu','compute_profile_id':None,'device':'cpu'}
    assert jobs.replay(context,'key','request',modern)['id']==identifier
    with pytest.raises(JobConflict):jobs.replay(context,'key','request',{**modern,'execution_target':'selected_compute','compute_profile_id':'server'})
