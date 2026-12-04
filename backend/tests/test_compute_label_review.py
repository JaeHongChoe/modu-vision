"""Completed historical label jobs retain read-only receipt verification."""
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace

from backend.api import routes_training
from backend.tests.test_label_candidate_api import workspace


def test_historical_label_results_check_the_receipt_and_preserve_originals(workspace, monkeypatch):
    client, project, source = workspace
    from backend.api import routes_compute
    client.app.include_router(routes_compute.router)
    output = Path(project['models_dir']) / 'job_label'
    output.mkdir()
    payload = {'job_id': 'job_label', 'input_manifest_sha256': 'b' * 64,
               'results': [], 'automatically_approved': False}
    result = output / 'label_results.json'
    result.write_text(json.dumps(payload), encoding='utf-8')
    receipt = {**payload, 'operation': 'label', 'artifacts': [{
        'path': 'outputs/label_results.json', 'size': result.stat().st_size,
        'sha256': hashlib.sha256(result.read_bytes()).hexdigest(),
    }]}
    (output / 'remote_artifacts.json').write_text(json.dumps(receipt), encoding='utf-8')
    record = SimpleNamespace(job_id='job_label', status='completed', output_dir=str(output),
                             launch_spec={'operation': 'label'})
    monkeypatch.setattr(routes_training.training_job_manager, 'get_job', lambda identifier: record)
    originals = {p.name: p.read_bytes() for p in source.iterdir() if p.is_file()}
    url = '/api/compute/jobs/job_label/results'
    assert client.get(url).json() == payload
    result.write_text('{}', encoding='utf-8')
    assert client.get(url).status_code == 409
    assert {p.name: p.read_bytes() for p in source.iterdir() if p.is_file()} == originals
