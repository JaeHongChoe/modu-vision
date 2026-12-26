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
        store.add_job(state, child, "training", **{k: v for k, v in kwargs.items() if k in ("searchId", "comparison")})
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
    for row in entry["candidates"]:
        # A dropped candidate has failed as a training as well: every door asks the training, not the search (R284).
        child = store.job_entry(project, row["jobId"]) if row["jobId"] else {}
        dropped = bool(row.get("validation") and row["state"] == "failed")
        assert child.get("learnedNothing", False) is dropped
        assert "comparison" not in child or row["state"] != "done"  # the answer makes it a model (R322)
        if dropped:
            assert (child["last_state"], child["error"]) == ("failed", row["error"])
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


def test_a_candidate_is_dropped_before_the_search_chooses(server, monkeypatch):  # noqa: F811
    """A person may stop the search between two candidates: the one that learned nothing is no model then either."""
    kept, seen = search_jobs.save, []

    def save(project, jid, entry):
        kept(project, jid, entry)
        first = entry["candidates"][0]
        if first.get("validation"):
            seen.append((entry["last_state"], first["state"], store.job_entry(project, first["jobId"])["last_state"]))

    monkeypatch.setattr(search_jobs, "save", save)
    run(server, monkeypatch, metrics(0, 18), metrics(2, 3))
    assert seen[0] == ("running", "failed", "failed")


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


def test_a_threshold_of_the_project_can_drop_what_the_training_kept(monkeypatch, tmp_path):
    """The check at the end of a training uses the model's own threshold, the comparison the one set for the project."""
    from PIL import Image

    from backend.api.v2 import model_manifests, model_timing, routes, training_options
    from backend.engine import patch_runtime
    from backend.engine.training_rounds import tells_nothing

    boxes = [dict(cls="pit", x=1, y=1, w=9, h=9)]
    image = tmp_path / "a.png"
    Image.new("RGB", (64, 64)).save(image)
    digest = model_manifests.digest_bytes(image.read_bytes())  # an evaluation compares every photo with it first
    photos = {pid: dict(name=pid, split="val", sha256=digest, label=None, boxes=found)
              for pid, found in dict(a=boxes, b=boxes, c=[], d=[]).items()}
    monkeypatch.setattr(model_manifests, "object_path", lambda *_: image)
    monkeypatch.setattr(model_timing, "record_comparison", lambda *args: {"medianMs": 1})
    monkeypatch.setattr(patch_runtime, "load", lambda *_: object())
    names = iter([])

    def predict(request, project, model, content, name, *args, policy_state, **kwargs):
        threshold = policy_state.get("review_threshold") or .5
        found = [dict(box, confidence=.7) for box in photos[next(names)]["boxes"] if threshold <= .7]
        return dict(verdict="NG" if found else "OK", boxes=found, threshold=threshold)

    monkeypatch.setattr(routes, "_predict", predict)
    project = dict(task="detection", project_dir=tmp_path, models_dir=tmp_path)

    def compared(threshold):
        nonlocal names
        names = iter(photos)
        state = dict(photos=photos, jobs={"m": {}}, review_threshold=threshold)
        return training_options._score(None, project, ["m"], "val", state, ranking_candidates=True)["models"][0]

    # What finished_model.counts sees of this model: both defects found, both good photos clean.
    assert not tells_nothing(dict(defects=2, goods=2, missed=0, rejected=0, placed=True))
    assert not search_jobs.learned_nothing(compared(None))
    assert search_jobs.learned_nothing(compared(.95))


@pytest.mark.parametrize("gone", [
    "이 모델의 서버 설정에서 요청한 사전학습 방식을 사용할 수 없습니다.",
    "RuntimeError: ‘분류 정밀형’ 모델의 사전 학습 파일이 없거나 손상되었습니다. 파일을 설치한 뒤 다시 학습하십시오.",
], ids=["when its turn came", "while the engine read it"])
def test_a_candidate_whose_file_went_away_ends_alone(server, monkeypatch, gone):  # noqa: F811
    """R385, row 29: the search goes on with the others, also the one that is not automatic."""
    entry, _, selected = run(server, monkeypatch, metrics(2, 3), gone, metrics(1, 3), automatic=False)
    assert (entry["last_state"], selected) == ("done", 2)
    assert [(row["state"], row.get("error")) for row in entry["candidates"]] == [("done", None), ("failed", gone), ("done", None)]
