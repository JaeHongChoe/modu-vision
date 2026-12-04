"""Explicit execution hardware is independent of verified model training location."""
from pathlib import Path
from types import SimpleNamespace

import pytest
import torch
from fastapi import HTTPException

from backend.api import routes_flowchart as routes
from backend.engine.flowchart_engine import FlowNode, FlowNodeData, FlowEdge, FlowchartRunRequest, get_single_segmentation_flowchart


def mixed_models(tmp_path, monkeypatch):
    image = tmp_path / "image.png"
    image.write_bytes(b"verified route fixture")
    project = {"id": "project", "project_dir": str(tmp_path), "models_dir": str(tmp_path / "models"), "source_dataset_dir": str(tmp_path)}
    monkeypatch.setattr(routes, "get_current_project", lambda request: project)
    local = tmp_path / "models" / "job_local_detection" / "best_model.pt"
    remote = tmp_path / "models" / "job_123_abcdef" / "best_model.pt"
    for file, task in ((local, "detection"), (remote, "segmentation")):
        file.parent.mkdir(parents=True)
        torch.save({"task": task, "model_state_dict": {}}, file)
    monkeypatch.setattr(routes, "trusted_checkpoint", lambda job, **kwargs: local if job=="job_local_detection" else remote)
    monkeypatch.setattr(routes, "_matches_source_dataset", lambda *args: True)
    monkeypatch.setattr(routes.training_job_manager, "get_job", lambda job: None)
    pipeline = get_single_segmentation_flowchart("job_123_abcdef")
    input_node = next(node for node in pipeline.nodes if node.data.node_type == "input")
    inspect = next(node for node in pipeline.nodes if node.data.node_type == "inspection")
    pipeline.nodes.append(FlowNode(id="enhance", position={"x": 320, "y": 320}, data=FlowNodeData(
        label="Detector", node_type="detection_crop", task="detection", model_job_id="job_local_detection")))
    pipeline.edges = [edge for edge in pipeline.edges if edge.source != input_node.id]
    pipeline.edges.extend([FlowEdge(id="enhance-in", source=input_node.id, target="enhance"),
                           FlowEdge(id="enhance-out", source="enhance", target=inspect.id)])
    return image, project, pipeline, local, remote


def test_explicit_local_cpu_runs_verified_mixed_location_models(tmp_path, monkeypatch):
    image, project, pipeline, local, remote = mixed_models(tmp_path, monkeypatch)
    calls = []
    class Engine:
        def __init__(self, *, device): calls.append(str(device))
        def execute(self, **kwargs):
            from backend.engine.flowchart_engine import _VERIFIED_CHECKPOINTS
            assert _VERIFIED_CHECKPOINTS.get() == {("job_local_detection", "detection"): local.resolve(), ("job_123_abcdef", "segmentation"): remote.resolve()}
            return {"status": "success", "final_verdict": "REVIEW"}
    monkeypatch.setattr(routes, "FlowchartEngine", Engine)
    monkeypatch.setattr(routes, "_CPU_ENGINE", Engine(device='cpu'))
    result = routes.run_flowchart(FlowchartRunRequest(image_path=str(image), pipeline=pipeline,
        execution_target="local", device="cpu"), SimpleNamespace())
    assert calls == ["cpu"]
    assert result["execution_target"] == "local"
    assert result["execution_device"] == "cpu"


def test_unavailable_requested_local_device_fails_without_fallback(tmp_path, monkeypatch):
    image, _, pipeline, _, _ = mixed_models(tmp_path, monkeypatch)
    monkeypatch.setattr(torch.cuda, "is_available", lambda: False)
    monkeypatch.setattr(routes, "FlowchartEngine", lambda **kwargs: pytest.fail("Unavailable GPU silently fell back"))
    with pytest.raises(HTTPException) as error:
        routes.run_flowchart(FlowchartRunRequest(image_path=str(image), pipeline=pipeline,
            execution_target="local", device="cuda"), SimpleNamespace())
    assert error.value.status_code == 422






def test_execution_request_project_guard_rejects_stale_project_before_model_loading(tmp_path, monkeypatch):
    image, _, pipeline, _, _ = mixed_models(tmp_path, monkeypatch)
    monkeypatch.setattr(routes, 'trusted_checkpoint', lambda *args, **kwargs: pytest.fail('Stale project model loaded'))
    with pytest.raises(HTTPException) as error:
        routes.run_flowchart(FlowchartRunRequest(image_path=str(image), pipeline=pipeline,
            execution_target='local', device='cpu', project_id='other-project'), SimpleNamespace())
    assert error.value.status_code == 409


def test_saved_mixed_flow_version_counts_detection_as_a_model(tmp_path, monkeypatch):
    import json
    _, project, pipeline, _, _ = mixed_models(tmp_path, monkeypatch)
    pipeline.nodes.append(FlowNode(id='roi', position={'x':320,'y':160}, data=FlowNodeData(
        label='Source ROI', node_type='fixed_roi', params={'bbox':[0,0,512,512]})))
    versions = routes._version_dir(Path(project['project_dir']))
    versions.mkdir(parents=True, exist_ok=True)
    (versions / ('d'*32+'.json')).write_text(json.dumps({
        'version_id':'d'*32,'recipe_task':'mixed','source_dataset_path':str(tmp_path),
        'saved_at':'2026-09-30T12:00:00Z','pipeline':pipeline.model_dump(),
    }))
    rows = routes.list_saved_pipelines(str(tmp_path), SimpleNamespace())['pipelines']
    assert len(rows) == 1
    assert rows[0]['node_count'] == 6
    assert rows[0]['model_count'] == 2


@pytest.mark.parametrize("journal,profile", [(True, None), (False, "former-ssh-target")])
def test_historical_remote_model_cannot_run_as_local(tmp_path, journal, profile):
    import json
    from backend.engine.checkpoint_paths import trusted_checkpoint
    root = tmp_path / "models"
    job = root / "job_previous"
    job.mkdir(parents=True)
    (job / "best_model.pt").write_bytes(b"historical checkpoint")
    (job / "job_receipt.json").write_text(json.dumps({"status":"completed","compute_profile_id":profile}))
    if journal:
        (job / "remote_job.json").write_text("{}")
    assert trusted_checkpoint(job.name, project_models_dir=root) is None
