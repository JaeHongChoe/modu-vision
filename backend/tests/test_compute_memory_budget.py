"""A previous SSH worker's memory reservation survives local-only startup."""
from backend.api.routes_training import TrainingJobManager, reconcile_job_ledger
from backend.engine.shared_scheduler import ResourceLeases


def test_restart_preserves_remote_worker_memory_budget(tmp_path, monkeypatch):
    monkeypatch.setenv("VISION_AI_STUDIO_USER_DATA_DIR", str(tmp_path / "data"))
    manager = TrainingJobManager()
    leases = manager._leases
    leases.configure_devices("ssh:host:22", [{"selector":"0", "uuid":"GPU-a", "memory_mb":1024}])
    assert leases.acquire("old-worker", "ssh:host:22", "0", remote=True,
                          memory_budget_mb=768, allow_sharing=True)
    before = leases.list()
    try:
        reconcile_job_ledger(manager)
        assert leases.list() == before
        other = ResourceLeases(leases.path, owner="other")
        assert not other.acquire("another-job", "ssh:host:22", "0", remote=True,
                                 memory_budget_mb=512, allow_sharing=True)
    finally:
        manager.detach_all_for_shutdown()
