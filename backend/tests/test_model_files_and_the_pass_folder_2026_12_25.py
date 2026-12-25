"""The program's own change of a model's files and a file that becomes visible in a pass folder exclude each other."""
from pathlib import Path
import threading

import pytest

from backend.api.routes_project import _load_project_unfenced
from backend.api.v2 import decision_records, model_binding, store
from backend.engine.artifact_retention import ArtifactRetention
from backend.tests.test_api_v2 import create, server  # noqa: F401


@pytest.fixture
def project(server):  # noqa: F811
    app, api = server
    pid = create(api)
    folder, = Path(app.state.project_dir).glob(f"*-{pid}")
    found = _load_project_unfenced(folder)
    with decision_records.connection(store.v2_dir(found)):
        pass   # the ledger is there, as after the first decision
    return found


def aside(work):
    thread = threading.Thread(target=work, daemon=True)
    thread.start()
    return thread


@pytest.mark.parametrize("step", ["taken away", "put back"])
def test_the_files_of_a_model_stay_while_a_pass_becomes_visible(project, step):
    folder = model_binding.folder(project, "job_1")
    folder.mkdir(parents=True)
    (folder / "weights.bin").write_bytes(b"weights")
    kept = ArtifactRetention(project["project_dir"], changing=lambda: model_binding.changing(project))

    def take():
        return kept.move_to_trash(["models/job_1"], project=project, retention_days=0)["trashed"][0]["trash_id"]

    trash = take() if step == "put back" else None
    before = folder.exists()
    with decision_records.connection(store.v2_dir(project)) as publishing:
        publishing.commit()
        publishing.execute("begin immediate")   # what a publication holds from its last look to its rename
        moving = aside(take if trash is None else lambda: kept.restore_trash(trash))
        moving.join(1)
        assert moving.is_alive() and folder.exists() == before
        publishing.rollback()
    moving.join(20)
    assert not moving.is_alive() and folder.exists() != before


def test_a_publication_waits_while_the_files_change(project):
    looked = threading.Event()

    def publish():
        with decision_records.connection(store.v2_dir(project)) as db:
            db.commit()
            db.execute("begin immediate")
            looked.set()
            db.rollback()

    with model_binding.changing(project):
        publishing = aside(publish)
        assert not looked.wait(1)
    assert looked.wait(20)
    publishing.join(20)
