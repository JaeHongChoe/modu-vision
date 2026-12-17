"""Acceptance review: a training worker caught exiting while the server starts does not hold the device.

A process that is exiting can read as neither alive nor gone for a moment (Linux releases its memory, and with it the
environment that marks the worker, before it becomes a zombie). Recovery took one such reading as final: it kept the
device reserved for an operator to release, and every later training waited. It now looks again for the same bounded
time the attached monitor allows; a worker that stays unknown still keeps the device reserved. The reading is made
here; the power-cut sweeps have not met it.
"""
import hashlib
import json

from backend.api import routes_training
from backend.tests.test_local_training_process import local_data  # noqa: F401


def test_a_worker_that_reads_as_unknown_for_a_moment_is_recovered_as_exited(local_data, monkeypatch):
    from backend.engine import local_training_worker as worker
    from backend.engine.shared_scheduler import ResourceLeases

    source, output = local_data
    output.mkdir()
    manager = routes_training.TrainingJobManager()
    leases = ResourceLeases(manager._leases.path, owner="cut-server", lease_seconds=-1)
    job_id = "job_exiting_at_start"
    assert leases.acquire(job_id, "local-compute", "all")
    spec = {"protocol_version": 1, "job_id": job_id, "task": "classification", "preset": "fast",
            "dataset_path": str(source), "output_dir": str(output), "lease_path": str(leases.path),
            "lease_owner": leases.owner}
    spec_path = output / "local_spec.json"
    spec_path.write_text(json.dumps(spec))
    worker._save({"protocol_version": 1, "job_id": job_id, "task": "classification", "preset": "fast",
                  "status": "running", "output_dir": str(output), "spec_path": str(spec_path),
                  "spec_sha256": hashlib.sha256(spec_path.read_bytes()).hexdigest(), "owner_pid": 99999999,
                  "owner_created_at": 0., "owner_command_sha256": "absent", "optimizer_resume": False})
    answers = iter([None, None, None])
    monkeypatch.setattr(worker, "_liveness", lambda journal: next(answers, False))
    worker.recover_local_jobs(manager)
    record = manager.get_job(job_id)
    assert record.status != "disconnected"
    if record.thread is not None:
        record.thread.join(5)
    assert record.status == "interrupted", record.status
    assert not manager._leases.list(), manager._leases.list()
