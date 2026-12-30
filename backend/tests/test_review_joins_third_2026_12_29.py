"""What a third pair of eyes saw after six branches were joined. Every open fault has one case, and each case fails
only at its own place."""
import ast
import json
from pathlib import Path
import threading

import pytest

from backend.api.v2 import upgrade_space
from backend.tests.test_crosscheck_allowed_folders_2026_12_20 import isolated, local, shared  # noqa: F401  (fixtures)
from backend.tests.test_crosscheck_allowed_folders_round2_2026_12_22 import line, sorted_pass  # noqa: F401  (fixtures)
from backend.tests.test_crosscheck_verdict import stored_evaluation_pass  # noqa: F401  (autouse fixture)
from backend.tests.test_one_press_one_thing_2026_12_29 import action  # noqa: F401  (fixture)
from scripts.ci import suite

ROOT = Path(__file__).resolve().parents[2]


class NowhereRun(AssertionError):
    pass


class OldAnswer(AssertionError):
    pass


class InternalRecord(AssertionError):
    pass


class NeverMeasured(AssertionError):
    pass


def _engine_switches(path):
    """The names of an engine switch that a file takes from another test and uses in a skip."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    taken = {name.asname or name.name for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)
             and (node.module or "").startswith("backend.tests.") for name in node.names if name.name in ("ENGINE", "ENGINES")}
    skips = [node for node in ast.walk(tree) if isinstance(node, ast.Call)
             and isinstance(node.func, ast.Attribute) and node.func.attr == "skipif"]
    return {name.id for call in skips for name in ast.walk(call) if isinstance(name, ast.Name) and name.id in taken}


@pytest.mark.xfail(strict=True, raises=NowhereRun, reason=(
    "Two files take the switch for the training engine from another test. The job without the engine skips their cases "
    "and the jobs with the engine never choose the files: nobody sees when an evaluation differs after a restore."))
def test_a_case_that_needs_the_engine_runs_in_a_job_that_has_it():
    needing = {path for path in suite.discover("backend") if _engine_switches(ROOT / path)}
    assert needing   # the two files exist
    missing = needing.difference(suite.discover("engine"), suite.discover("anomaly"))
    if missing:
        raise NowhereRun(sorted(missing))


@pytest.mark.xfail(strict=True, raises=OldAnswer, reason=(
    "A comparison is asked, the connection fails, a person corrects labels and presses again: the page shows the "
    "comparison from before the correction and does not say so."))
def test_a_comparison_pressed_again_after_a_correction_is_made_anew(action, monkeypatch):  # noqa: F811
    from types import SimpleNamespace
    from unittest.mock import Mock

    from backend.api.v2 import evaluation_jobs, training_options

    request, project = action
    now = {"labels": "before"}
    monkeypatch.setattr(training_options, "compare", Mock(side_effect=lambda *_a, **_k: dict(now)))
    run = evaluation_jobs.run
    monkeypatch.setattr(evaluation_jobs, "run", lambda *a, **kw: run(*a, **dict(kw, wait=10)))

    def compare():
        return training_options.compare_models(project["id"], request, SimpleNamespace(models=["base", "other"]))

    assert compare()["labels"] == "before"
    now["labels"] = "after"
    second = compare()
    if second["labels"] == "before":
        raise OldAnswer(second)
    assert second["labels"] == "after"


@pytest.mark.xfail(strict=True, raises=InternalRecord, reason=(
    "Every status of an inspection carries the server's own record of each copy, with the digests of the request. It "
    "grows with every copy, and no page uses it."))
@pytest.mark.usefixtures("opened_release")
def test_the_status_of_an_inspection_does_not_carry_the_record_of_its_copies(sorted_pass):  # noqa: F811
    api, _, run, _, *_ = sorted_pass
    before = api.get(run).raise_for_status().json()
    assert "copies" not in before
    copied = api.post(run + "/copy", json={"folder": before["ownOutput"]}, headers={"Idempotency-Key": "copy-once"})
    assert copied.status_code == 200, copied.text
    after = api.get(run).raise_for_status().json()
    if "copies" in after:
        assert "inputDigest" in json.dumps(after["copies"])
        raise InternalRecord(sorted(after["copies"]))


@pytest.mark.xfail(strict=True, raises=NeverMeasured, reason=(
    "When the server cannot start one more thread, the operation page fails once, and until a restart nobody is told "
    "how much space the folders left by a returned update take."))
def test_a_measurement_that_could_not_start_is_tried_again(tmp_path, monkeypatch):
    data = tmp_path / "data"
    data.mkdir()
    started = []

    class Full(threading.Thread):
        def start(self):
            raise RuntimeError("can't start new thread")

    class Counted(threading.Thread):
        def start(self):
            started.append(self)

    monkeypatch.setattr(upgrade_space.threading, "Thread", Full)
    try:
        upgrade_space.notice(data)
    except RuntimeError:
        pass
    monkeypatch.setattr(upgrade_space.threading, "Thread", Counted)
    try:
        upgrade_space.notice(data)
        if not started:
            raise NeverMeasured(data.name)
    finally:
        upgrade_space._active.discard(data)
