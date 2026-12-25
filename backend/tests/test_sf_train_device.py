"""A training names the device it really runs on from its start, for every model family, and its receipt keeps it (S155)."""
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from backend.engine.training_status import _StatusWriter, _TrainingStatusCallback
from backend.tests.test_training_status_observation import status_job  # noqa: F401


def named(client, record):
    answer = client.get("/api/training/status", params={"job_id": record.job_id})
    assert answer.status_code == 200, answer.text
    return answer.json()["device_name"]


def started(record, device):
    """What the training process writes when it starts (getitune_adapter.train calls this for every family)."""
    writer = _StatusWriter(Path(record.output_dir), record.job_id)
    _TrainingStatusCallback(writer).on_training_start({"epochs": 1, "device": device})
    return writer


@pytest.mark.parametrize("task", ["classification", "detection", "segmentation", "anomaly"])
@pytest.mark.parametrize("device", ["cuda:1", "cpu"])
def test_a_running_training_reports_the_device_of_its_own_process(status_job, task, device):  # noqa: F811
    client, _, record = status_job
    record.status, record.task = "running", task
    assert named(client, record) is None  # its process has said nothing yet: unknown, not the requested device
    _StatusWriter(Path(record.output_dir), record.job_id)
    assert named(client, record) is None
    started(record, device)
    assert named(client, record) == device


@pytest.mark.parametrize("change", [{"job_id": "job_other"}, {"device": "/dev/secret"}, {"device": 3}])
def test_a_status_of_another_job_or_an_unknown_device_is_not_reported(status_job, change):  # noqa: F811
    client, _, record = status_job
    record.status = "running"
    path = started(record, "cuda:0").path
    path.write_text(json.dumps({**json.loads(path.read_text(encoding="utf-8")), **change}), encoding="utf-8")
    assert named(client, record) is None
    path.write_text("[", encoding="utf-8")
    assert named(client, record) is None


def test_a_training_inside_the_server_process_reports_its_trainer(status_job):  # noqa: F811
    client, _, record = status_job
    record.status, record.trainer = "running", SimpleNamespace(device="cpu")
    assert named(client, record) == "cpu"


@pytest.mark.parametrize("metadata", [None, {"engine": "rfdetr_obb"}])
def test_the_receipt_keeps_the_device_where_the_model_file_does_not(status_job, metadata):  # noqa: F811
    """Anomaly detection writes no model_meta.json and the rotated-box engine writes one without a device."""
    client, routes, record = status_job
    started(record, "cuda:0")
    root = Path(record.output_dir)
    if metadata is not None:
        (root / "model_meta.json").write_text(json.dumps(metadata), encoding="utf-8")
    record.status = "completed"
    routes._write_job_receipt(record)
    assert json.loads((root / "job_receipt.json").read_text(encoding="utf-8"))["device"] == "cuda:0"
    (root / "status.json").unlink()
    assert named(client, record) == "cuda:0"


def test_a_training_finished_before_receipts_kept_the_device_is_read_from_its_status(status_job):  # noqa: F811
    client, _, record = status_job
    started(record, "cuda:0")
    record.status = "completed"
    (Path(record.output_dir) / "job_receipt.json").write_text(json.dumps({"job_id": record.job_id}), encoding="utf-8")
    assert named(client, record) == "cuda:0"
