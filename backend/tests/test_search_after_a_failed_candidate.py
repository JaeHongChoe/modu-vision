"""An automatic search tries its other candidates, and never offers a model that tells nothing apart (S151, R161)."""
from types import SimpleNamespace

import pytest

from backend.api.v2 import search_jobs, store, training_preparation
from backend.api.v2.automatic_training import winner
from backend.engine.training_rounds import FROM_WEIGHTS_EXIT, NOTHING_LEARNED
from backend.tests.test_api_v2 import create, server  # noqa: F401
from backend.tests.test_automatic_training_restart import _project, _search

NOTHING = f"RuntimeError: getitune 학습 엔진이 오류로 끝났습니다 (종료 코드 {FROM_WEIGHTS_EXIT})."
SENTENCE = NOTHING_LEARNED[FROM_WEIGHTS_EXIT]


def metrics(missed, rejected, defects=9, goods=18, **extra):
    return dict(missed=missed, rejectedGoods=rejected, defects=defects, goods=goods, flaggedGood=rejected,
                falseRejects=rejected, review=0, wrong=missed + rejected, photoIdsHash="val", total=defects + goods, **extra)


def run(server, monkeypatch, *ends, automatic=True):  # noqa: F811
    """Run a search whose candidates end as given: an error text, or the counts of its validation."""
    app, api = server
    project = _project(app, create(api, "후보 탐색"))
    jid = _search(project, [dict(options={}, state="queued", jobId=None) for _ in ends], automatic=automatic,
                  last_state="queued", runs=0)
    started = []

    def dispatch(request, project, db, child, prepare, **kwargs):
        started.append(child)
        from backend.api.v2 import photo_pages
        state = {"jobs": {}}
        store.add_job(state, child, "training", searchId=jid)
        photo_pages.insert_jobs(db, state["jobs"])
        return dict(inputReference="photos")

    def ended(request, project, child, entry=None):
        end = ends[started.index(child)]
        return dict(state="failed", error=end) if isinstance(end, str) else dict(state="done")

    def compare(request, project, models, split, policy):
        end = ends[started.index(models[0])]
        if isinstance(end, Exception):
            raise end
        return dict(models=[dict(end, modelId=models[0])])

    monkeypatch.setattr(training_preparation, "dispatch", dispatch)
    monkeypatch.setattr(search_jobs, "child_view", ended)
    monkeypatch.setattr(search_jobs, "stop_child", lambda *args: None)
    monkeypatch.setattr(search_jobs.time, "sleep", lambda seconds: None)
    monkeypatch.setattr("backend.api.v2.training_options.compare", compare)
    search_jobs.run(SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace())), project, jid)
    entry = store.job_entry(project, jid)
    chosen = entry.get("selectedModelId")
    return entry, started, started.index(chosen) if chosen else None


@pytest.mark.parametrize("ends, chosen", [
    ((NOTHING, metrics(2, 3)), 1),
    ((RuntimeError("no memory"), metrics(2, 3)), 1),
    ((NOTHING, NOTHING, metrics(2, 3), metrics(3, 0)), 2),
    # Two candidates that ended well, and that say the same to every photo.
    ((metrics(0, 18), metrics(2, 3)), 1),
    ((metrics(9, 0), metrics(0, 18), metrics(4, 1)), 2),
    # The first candidate stays the baseline where it learned something.
    ((metrics(2, 3), metrics(1, 9)), 0),
    ((metrics(2, 3), NOTHING), 0),
], ids=["the first learned nothing", "the first could not be scored", "two failed", "the first rejects everything",
        "only the last learned", "a trade-off keeps the baseline", "the second learned nothing"])
def test_an_automatic_search_chooses_among_the_candidates_that_learned(server, monkeypatch, ends, chosen):  # noqa: F811
    entry, started, selected = run(server, monkeypatch, *ends)
    assert len(started) == len(ends)
    assert (entry["last_state"], selected) == ("done", chosen)
    for row in entry["candidates"]:
        if row["state"] == "failed" and row.get("validation"):
            assert row["error"] == SENTENCE


@pytest.mark.parametrize("ends", [(NOTHING, NOTHING), (metrics(0, 18), metrics(9, 2)), (NOTHING, metrics(0, 18))])
def test_a_search_in_which_nothing_was_learned_says_so(server, monkeypatch, ends):  # noqa: F811
    entry, _, selected = run(server, monkeypatch, *ends)
    assert entry["last_state"] == "failed" and selected is None
    view = search_jobs.view({"id": "p", "task": "classification"}, "search", entry)
    from backend.api.v2.training_history import explain
    assert explain(view["error"]) == {"code": "nothing_learned", "detail": SENTENCE}
    assert [c["failure"]["code"] for c in view["candidates"]] == ["nothing_learned"] * 2


def test_a_manual_search_goes_on_after_a_candidate_that_learned_nothing_and_stops_at_an_error(server, monkeypatch):  # noqa: F811
    entry, _, selected = run(server, monkeypatch, NOTHING, metrics(2, 3), metrics(0, 18), automatic=False)
    assert (entry["last_state"], selected) == ("done", 1)
    assert [row["state"] for row in entry["candidates"]] == ["failed", "done", "failed"]


def test_a_manual_search_stops_at_an_error(server, monkeypatch):  # noqa: F811
    entry, started, _ = run(server, monkeypatch, "CUDA error", metrics(2, 3), automatic=False)
    assert entry["last_state"] == "failed" and entry["error"] == "CUDA error" and len(started) == 1


@pytest.mark.parametrize("counts, nothing", [
    (dict(metrics(0, 18)), True),
    (dict(metrics(9, 0)), True),
    (dict(metrics(0, 1, goods=1)), False),
    # Detection and segmentation: a defect marked where it is has been learned.
    (dict(metrics(0, 18, locationHits=2)), False),
    (dict(metrics(9, 0, locationHits=0)), True),
    # Kinds without a good label, and scores of an earlier version, carry no such counts.
    (dict(missed=None, wrong=9), False),
    (dict(missed=0, falseRejects=18), False),
])
def test_which_counts_say_that_nothing_was_learned(counts, nothing):
    assert search_jobs.learned_nothing(counts) is nothing


def test_the_winner_without_its_baseline_misses_the_fewest_defects():
    rows = [dict(state="done", validation=metrics(*counts)) for counts in ((3, 0), (1, 9), (1, 4))]
    assert winner(rows) is rows[0]                    # with the first candidate as baseline, no trade-off
    assert winner(rows, baseline=False) is rows[2]
    assert winner(rows[:1], baseline=False) is rows[0]
