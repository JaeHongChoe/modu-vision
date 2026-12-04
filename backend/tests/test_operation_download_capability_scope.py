"""Legacy SSH operation IDs cannot authorize artifact access or cancellation."""
from backend.tests.test_compute_job_api import clients


def test_stored_remote_operation_cannot_authorize_access_or_release(tmp_path, monkeypatch):
    monkeypatch.setenv("VISION_AI_STUDIO_USER_DATA_DIR", str(tmp_path / "data"))
    _, admin, viewer, project = clients(tmp_path)
    from backend.engine.shared_scheduler import shared_leases
    leases = shared_leases()
    operation = "op_" + "a" * 32
    assert leases.acquire(operation, "ssh:host:22", "all", remote=True, project_id=project["id"])
    before = leases.list()
    for client in (admin, viewer):
        response = client.get("/api/evaluation/remote-operations", params={"job_id":operation})
        assert response.status_code == 404
        response = client.post(f"/api/evaluation/remote-operations/{operation}/cancel", json={"job_id":operation})
        assert response.status_code in (403,404)
    assert leases.list() == before
