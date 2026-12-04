"""Opt-in benchmark: time one upload into an existing generated project."""

from pathlib import Path
import hashlib
import time

import pytest

from backend.api.v2 import store
from backend.tests.test_api_v2 import create, png, server, wait


@pytest.mark.parametrize("existing", [438, 5000])
@pytest.mark.parametrize("batch", [1, 25, 100])
def test_batch(server, existing, batch):
    app, api = server
    project_id = create(api)
    folder = next(Path(app.state.project_dir).glob(f"*-{project_id}"))
    project = dict(project_dir=str(folder), task="classification")
    images = store.photos_dir(project) / "OK"
    images.mkdir()
    with store.transaction(project) as state:
        for i in range(existing):
            data = png(dot=i)
            name = f"existing-{i}.png"
            (images / name).write_bytes(data)
            state["photos"][store.new_photo_id()] = dict(
                name=name,
                file=name,
                label="OK",
                split=None,
                sha256=hashlib.sha256(data).hexdigest(),
                added_at=i,
            )
    verification = api.post(f"/api/v2/projects/{project_id}/photos/verify")
    if verification.is_success:
        print("VERIFY", existing, verification.json(), flush=True)
    files = [("files", (f"new-{i}.png", png(dot=i), "image/png")) for i in range(batch)]
    start = time.monotonic()
    r = api.post(
        f"/api/v2/projects/{project_id}/imports", files=files, data={"label": "OK"}
    )
    assert r.status_code == 202, r.text
    assert wait(api, project_id, r.json()["id"], timeout=1200)["state"] == "done"
    print(
        f"BENCH existing={existing} batch={batch} seconds={time.monotonic() - start:.3f}",
        flush=True,
    )
    verified = api.post(f"/api/v2/projects/{project_id}/photos/verify")
    if verified.status_code == 200:
        print("VERIFY", existing + batch, verified.json(), flush=True)
