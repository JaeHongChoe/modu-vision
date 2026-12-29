"""The model list may reuse only a complete answer from the same catalogue and files."""
import json
from pathlib import Path

import pytest

from backend.api.v2 import inspection_region, missed_evidence, model_binding, report_tables, store
from backend.tests.stored_result_models import WHOLE, two  # noqa: F401
from backend.tests.test_api_v2 import server  # noqa: F401


@pytest.fixture
def listed(two, monkeypatch):  # noqa: F811
    client, base, project = two("detection")
    calls, rows = [], report_tables.model_rows

    def watch(request, here, model, **kwargs):
        if model == WHOLE:
            assert not store.project_lock(here)._is_owned()
            calls.append(model)
        return rows(request, here, model, **kwargs)

    monkeypatch.setattr(report_tables, "model_rows", watch)

    def read(*, full=False):
        response = client.get(base + "/models")
        response.raise_for_status()
        item = next(item for item in response.json()["items"] if item["id"] == WHOLE)
        return item if full else item.get("modelUse")

    use = read()
    assert use["goodPassed"] == 6 and read() == use and len(calls) == 1
    return project, read, calls


@pytest.mark.parametrize("change", ["catalogue", "label", "criterion", "region", "misses", "stop"])
def test_change_before_next_list(listed, change):
    project, read, calls = listed
    with store.transaction(project) as state:
        if change == "catalogue":
            state["jobs"][WHOLE]["note"] = "다시 확인"
        if change == "label":
            state["normal_label"] = "양품"
        if change == "criterion":
            state["review_threshold"] = .5
        if change == "region":
            state[inspection_region.KEY] = inspection_region.empty(1)
        if change == "misses":
            photo_id, photo = next(iter(state["photos"].items()))
            missed_evidence.agree(state, "agreed", photo_id, photo, "request", "one", "two")
        if change == "stop":
            state[model_binding.KEY] = dict(modelId=WHOLE, changedAt="2026-12-27T00:00:00Z")
    answer = read()
    if change == "stop":
        assert answer is None
    else:
        assert len(calls) == 2


def test_score_file_without_catalogue_change(listed):
    project, read, calls = listed
    # Neither a cached answer nor a later score file can supply the missing file record.
    with store.edit_job(project, WHOLE) as entry:
        entry.pop(model_binding.NOTED)
    calls.clear()

    def unmeasured():
        item = read(full=True)
        notice = item["evaluationRequired"]
        assert (notice["status"], notice["photos"]) == ("files", 0)
        assert item["metrics"]["val"] == dict(total=36, correct=None, failed=None)
        assert item["modelUse"] is None

    unmeasured()
    assert not calls
    path = Path(project["models_dir"]) / WHOLE / "detection_evaluation.json"
    result = json.loads(path.read_bytes())
    for row in result["validationScores"]:
        if not row[0]:
            row[1] = .99
    path.write_text(json.dumps(result), encoding="utf-8")
    unmeasured()
    assert not calls


def test_changed_scores_of_a_recorded_model_do_not_judge_its_suitability(listed):
    from backend.tests.test_crosscheck_paths import until

    project, read, calls = listed
    assert read()["goodPassed"] == 6 and len(calls) == 1
    path = Path(project["models_dir"]) / WHOLE / "detection_evaluation.json"
    result = json.loads(path.read_bytes())
    for row in result["validationScores"]:
        if not row[0]:
            row[1] = .99
    path.write_text(json.dumps(result), encoding="utf-8")
    pending = read(full=True)
    assert pending["evaluationRequired"]["status"] == "files"
    assert pending["metrics"]["val"] == dict(total=36, correct=None, failed=None)
    until(lambda: (read() or {}).get("name") == "평가 미측정")
    assert read()["goodPassed"] is None


def test_waits_for_complete_rows(listed):
    project, read, calls = listed
    path = Path(project["models_dir"]) / WHOLE / "getitune-input.json"
    saved = path.read_bytes()
    path.write_text('{"rows":[]}', encoding="utf-8")
    for _ in range(2):
        assert (read() or {}).get("goodPassed") is None
    assert len(calls) == 3
    path.write_bytes(saved)
    assert read()["goodPassed"] == 6 and len(calls) == 4


@pytest.mark.parametrize("task", ["detection", "segmentation", "anomaly"])
def test_second_list_reuses_the_answer_even_if_the_first_froze_results(two, monkeypatch, task):  # noqa: F811
    client, base, project = two(task, frozen=False)
    calls, rows = [], report_tables.model_rows

    def watch(*args, **kwargs):
        calls.append(args[2])
        return rows(*args, **kwargs)

    monkeypatch.setattr(report_tables, "model_rows", watch)
    for _ in range(2):
        response = client.get(base + "/models")
        response.raise_for_status()
        whole = next(item for item in response.json()["items"] if item["id"] == WHOLE)
        # All anomaly scores of good photos tie at the cutoff. The model itself asks for review.
        assert whole["modelUse"]["goodPassed"] == (0 if task == "anomaly" else 6)
        assert calls.count(WHOLE) == 1
