"""Readback and cancellation preserve a historical SSH search with an unknown owner."""
import json

import pytest
from fastapi import HTTPException

from backend.api import routes_automated_training as search


@pytest.mark.parametrize("state", ["queued", "running", "stopping", "disconnected"])
def test_remote_search_is_reported_without_settling_the_trial(tmp_path, monkeypatch, state):
    identifier = "a" * 32
    root = tmp_path / "automated_training" / identifier
    root.mkdir(parents=True)
    path = root / "search.json"
    record = {"status": state, "task": "classification", "compute_profile_id": "old-server",
              "trials": [{"status": "running", "trial_id": "owned-trial"}]}
    path.write_text(json.dumps(record), encoding="utf-8")
    before = path.read_bytes()
    monkeypatch.setattr(search, "get_current_project", lambda _: {"models_dir": str(tmp_path)})
    assert search.job(identifier, None)["status"] == state
    with pytest.raises(HTTPException) as refusal:
        search.cancel(identifier, None)
    assert refusal.value.status_code == 409 and "예약을 유지" in refusal.value.detail
    assert path.read_bytes() == before
    assert list(root.iterdir()) == [path]
