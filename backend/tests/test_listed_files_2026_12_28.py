"""A list must not open weights even on the first request after a server restart."""
from collections import OrderedDict
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import threading

import pytest

from backend.api.v2 import evaluation_jobs, listed_files, localization_gate, model_binding, routes
from backend.engine import model_files
from backend.tests.stored_result_models import TASKS, WHOLE, FILES, two  # noqa: F401
from backend.tests.test_a_lost_evaluation_starts_one_job_2026_12_25 import (  # noqa: F401  (started is a fixture)
    designated, on_the_pages, read_through, started)
from backend.tests.test_api_v2 import server  # noqa: F401
from backend.tests.test_evaluation_proves_its_photos_2026_12_25 import trainings  # noqa: F401


def finished():
    # A sentinel behind every model the list has queued so far.
    listed_files._reader.submit(lambda: None).result(timeout=15)


@pytest.mark.parametrize("task", TASKS)
def test_lists_never_read_weights_and_learn_of_replacement(two, task, monkeypatch):  # noqa: F811
    api, base, project = two(task)
    root = Path(project["models_dir"]) / WHOLE
    graph, = root.glob("*.onnx")
    graph.write_bytes(b"replacement")
    finished()
    monkeypatch.setattr(model_files, "_names", {})
    monkeypatch.setattr(model_files, "_digests", OrderedDict())
    reads, original, digest = [], Path.open, model_files.digests

    def opened(path, *args, **kwargs):
        if path.suffix in model_files.WEIGHTS and root.parent in path.parents:
            reads.append((path.name, threading.current_thread().name))
        return original(path, *args, **kwargs)

    def compared(path):
        if Path(path).parent == root.parent:
            reads.append(("digests of " + Path(path).name, threading.current_thread().name))
        return digest(path)

    monkeypatch.setattr(Path, "open", opened)
    monkeypatch.setattr(model_files, "digests", compared)

    def get(url, key, value):
        return next(row for row in api.get(url).raise_for_status().json()["items"] if row[key] == value)

    get("/api/v2/home", "projectId", project["id"])
    get(base + "/models", "id", WHOLE)
    finished()
    assert get("/api/v2/home", "projectId", project["id"])["nextAction"] == "review_model"
    assert get(base + "/models", "id", WHOLE)["modelUse"]["name"] == "평가 미측정"
    finished()
    assert reads and all(thread.startswith("listed-files") for _, thread in reads), reads
    # The replaced model, once. The files of the other one are older than the note of the server, which says enough.
    assert [name for name, _ in reads if name.startswith("digests")] == [f"digests of {WHOLE}"]
    assert {name for name, _ in reads if not name.startswith("digests")} == {graph.name}


@pytest.mark.skipif(os.name == "nt", reason="no change time")
def test_unchanged_since_record_does_not_start_a_read(tmp_path, monkeypatch):
    (tmp_path / "graph.onnx").write_bytes(b"weights")
    monkeypatch.setattr(listed_files._reader, "submit", lambda *_: pytest.fail("queued"))
    with listed_files.listing():
        assert listed_files.digests(tmp_path, (datetime.now(timezone.utc) + timedelta(seconds=1)).isoformat()) is None


def test_no_repeated_reads_of_an_unreadable_model(tmp_path, monkeypatch):
    graph = tmp_path / "graph.onnx"
    graph.write_bytes(b"weights")
    reads = []
    monkeypatch.setattr(model_files, "digests", lambda root: reads.append(root))
    for _ in range(3):
        with listed_files.listing():
            assert listed_files.digests(tmp_path) is None
        finished()
    assert reads == [tmp_path]
    graph.write_bytes(b"other weights")
    with listed_files.listing():
        listed_files.digests(tmp_path)
    finished()
    assert reads == [tmp_path, tmp_path]


def test_digest_store_drops_just_the_oldest(tmp_path, monkeypatch):
    assert model_files.DIGEST_LIMIT >= 1000
    monkeypatch.setattr(model_files, "DIGEST_LIMIT", 3)
    monkeypatch.setattr(model_files, "_digests", OrderedDict())
    monkeypatch.setattr(model_files, "_settled", lambda _: True)
    files = [tmp_path / str(i) for i in range(4)]
    for path in files:
        path.write_bytes(b"weights")
        model_files.file_digest(path)
    assert [bool(model_files.kept_digest(path)) for path in files] == [False, True, True, True]


@pytest.mark.parametrize("task", ["detection", "segmentation"])
def test_damaged_evaluation_is_not_a_measurement_of_poor_recall(two, task):  # noqa: F811
    _, _, project = two(task)
    (model_binding.folder(project, WHOLE) / FILES[task]).write_bytes(b"{")
    config = dict(key=json.dumps([WHOLE, .5, None, "spatial-v2"]), baseReason="miss_bound_exceeded")
    assert localization_gate.with_refusal(project, config)["baseReason"] == routes.MISSING_EVALUATION["reason"]


def test_work_that_a_list_starts_reads_the_files_itself(two):  # noqa: F811
    _, _, project = two("detection")
    with listed_files.listing():
        assert evaluation_jobs.behind_the_page().run(listed_files.active) is False
        assert evaluation_jobs.run(project, "results", listed_files.active) is False
        assert listed_files.active()


def test_a_kept_evaluation_is_awaited_and_not_made_again(trainings, monkeypatch, started):  # noqa: F811
    """After a restart no digest is known. The first page then says neither "held" nor "none", and starts no job."""
    with on_the_pages(trainings, monkeypatch, "detection") as there:
        designated(there, with_evaluation=False)
        assert read_through(there).status_code == 200
        done = [len(made) for made in started]
        monkeypatch.setattr(model_files, "_names", {})
        monkeypatch.setattr(model_files, "_digests", OrderedDict())
        monkeypatch.setattr(listed_files, "_readings", OrderedDict())

        def hold():
            row, = (row for row in there.api.get("/api/v2/home").raise_for_status().json()["items"]
                    if row["projectId"] == there.project["id"])
            return row["automaticPassHeld"], row["automaticPassUnknown"]

        assert hold() == (None, True)
        finished()
        assert hold() == (True, False)
        assert [len(made) for made in started] == done
