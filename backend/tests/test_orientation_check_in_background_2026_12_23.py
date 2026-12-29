"""The check of an older model's photos keeps nobody waiting, and a model whose training alone was turned is told as one.

``turned_training``: its evaluation read every photo upright and meets the criterion. Two of its training photos were
learned as they lie in their files, so its figures stand and it passes nothing. Every screen that shows the figures, or
asks for something that would open the passes, has to say so.
"""
from datetime import datetime, timezone
import json
from pathlib import Path
import shutil
import threading
import time
from types import SimpleNamespace
import zipfile

from fastapi.testclient import TestClient
import pytest

from backend.api.v2 import (designation, evaluation_orientation as orientation, model_manifests, report_tables,
                            routes, store, stored_results)
from backend.assistant.runtime import evaluation_summary
from backend.engine import project_archive
from backend.main import create_app
from backend.tests import test_evaluation_orientation_2026_12_22 as earlier
from backend.tests.test_api_v2 import create, server  # noqa: F401
from backend.tests.test_crosscheck_verdict import model_pass, passed, project_of, rows, stand_in, terminal, upload
from backend.tests.test_evaluation_orientation_2026_12_22 import (no_samples, prepared, rule, started,  # noqa: F401
                                                                  verified)
from backend.tests.test_model_input_orientation_2026_12_22 import EVALUATED, fast_model_from_before
from backend.tests.test_v2_evaluation_charts import MODEL, seeded  # noqa: F401

PHOTOS = len(earlier.TEST) + len(earlier.VALIDATION) + 6
BOUND = 20   # seconds; a start waits 30 at most (local launcher, container)
LEARNED = dict(status="affected", photos=2, unread=0)


@pytest.fixture
def slow(monkeypatch):
    """The reading of the photos stands still until ``free`` is set. ``seen`` has every photo it was asked to read."""
    free, seen, real = threading.Event(), [], orientation._recorded

    def recorded(data, digest, *rest):
        seen.append(digest)
        assert free.wait(120)
        return real(data, digest, *rest)

    monkeypatch.setattr(orientation, "_recorded", recorded)
    yield SimpleNamespace(free=free, seen=seen)
    free.set()
    assert orientation.idle(60)


@pytest.fixture
def reads(monkeypatch):
    seen, real = [], orientation._recorded
    monkeypatch.setattr(orientation, "_recorded", lambda data, digest, *rest: seen.append(digest) or real(
        data, digest, *rest))
    return seen


@pytest.fixture
def finished(monkeypatch):
    """The models here are records without an engine, so nothing asks a training engine about them."""
    monkeypatch.setattr(routes, "_model", lambda request, project, model_id, *, kind=None, require_files=True: routes.require_model_kind(
        project, model_id, kind=kind))


def fetch(api, url):
    reply = api.get(url)
    reply.raise_for_status()
    return reply.json()


# ---------------------------------------------------------------- nobody waits for the check

@pytest.mark.usefixtures("opened_release")
def test_a_start_and_an_opening_answer_while_the_photos_are_still_read(tmp_path, slow, verified, finished,  # noqa: F811
                                                                       monkeypatch):
    folder = str(tmp_path / "projects")
    before = create_app(project_dir=folder)
    pid = create(TestClient(before, headers={"X-Vision-Token": before.state.api_token}), "이전 모델")
    project = project_of(before, pid)
    fast_model_from_before(project)
    no_samples(project)
    app = create_app(project_dir=folder)
    base = f"/api/v2/projects/{pid}"
    url = f"{base}/models/{MODEL}"
    begun = time.monotonic()
    with TestClient(app, headers={"X-Vision-Token": app.state.api_token}) as api:
        api.get("/health").raise_for_status()
        first = time.monotonic() - begun
        begun = time.monotonic()
        api.post("/api/project/open", json=dict(project_dir=str(project["project_dir"]))).raise_for_status()
        opened = time.monotonic() - begun
        assert first < BOUND and opened < BOUND, (first, opened)
        assert not orientation.idle(0), "the check goes on in the background"

        # Not checked: no figure anywhere, no pass, and a person reads that the check runs.
        listed, = (m for m in fetch(api, base + "/models")["items"] if m["id"] == MODEL)
        assert all(not metric or metric.get("missed") is None and metric.get("wrong") is None
                   and metric.get("correct") is None for metric in listed["metrics"].values()), listed["metrics"]
        preview, forecast = fetch(api, url + "/designation-preview"), fetch(api, url + "/routing-forecast")
        assert preview["candidate"] is None and not forecast.get("evaluation") and forecast["held"]
        for facts in (fetch(api, url + "/results")["evaluationOrientation"], listed["evaluationRequired"],
                      preview["candidateReevaluation"], forecast["evaluationOrientation"],
                      preview["candidateTrainingOrientation"], forecast["trainingOrientation"]):
            assert facts["checking"] is True and facts["status"] == "unknown", facts
        assert rule(project) == "held"
        stand_in(monkeypatch, model_pass)
        run = upload(api, base, ["part.png"], model=MODEL)
        terminal(api, run)
        assert passed(api, run) == 0

        slow.free.set()
        assert orientation.idle(60)
        assert rule(project) == "stored_evaluation"
        assert "evaluationOrientation" not in fetch(api, url + "/results")
        # Another part: one that was held once is confirmed by a person whenever it comes again.
        sent = api.post(f"{url}/inspections/upload", files=[
            ("files", ("7731.png", earlier.photo_bytes(200, None, "PNG"), "image/png"))])
        sent.raise_for_status()
        run = f"{base}/inspections/{sent.json()['id']}"
        terminal(api, run)
        assert rows(api, run)["7731.png"][0] == "OK", rows(api, run)


def test_a_missing_photo_costs_one_look_and_not_a_second_reading(prepared, reads):  # noqa: F811
    _, project, _ = prepared
    photos = fast_model_from_before(project)
    pid = "p_" + "a" * 31 + "0"
    frozen, original = earlier.frozen(project, pid), model_manifests.object_path(project, photos[pid]["sha256"])
    data = original.read_bytes()
    frozen.unlink()
    original.unlink()
    unknown = dict(status="unknown", photos=0, unread=1)
    assert started(project)["evaluationOrientation"]["training"] == unknown
    assert len(reads) == len(set(reads)) == PHOTOS - 1
    reads.clear()
    assert started(project)["evaluationOrientation"]["training"] == unknown
    assert reads == [], "a second start reads no photo that was read before"

    # The photo is back: it alone is read, and nothing is kept once every model is settled.
    frozen.write_bytes(data)
    assert started(project)["evaluationOrientation"]["training"]["status"] == "unaffected"
    assert reads == [photos[pid]["sha256"]] and orientation.stands(project, MODEL)
    assert not (store.v2_dir(project) / orientation.LOOKED).exists()


def test_a_stop_in_the_middle_goes_on_where_it_was(prepared, monkeypatch, tmp_path):  # noqa: F811
    _, project, _ = prepared
    fast_model_from_before(project)
    seen, real, at = [], orientation._recorded, threading.Event()

    def recorded(data, digest, *rest):
        seen.append(digest)
        if len(seen) == 10:
            at.set()
            deadline = time.monotonic() + 60
            while not orientation._running[1].is_set() and time.monotonic() < deadline:
                time.sleep(.01)
        return real(data, digest, *rest)

    monkeypatch.setattr(orientation, "_recorded", recorded)
    designation.reconcile_pass_policy(project)
    assert at.wait(60)
    assert orientation.idle(60, drop=True)
    assert len(seen) == 10 and "evaluationOrientation" not in store.job_entry(project, MODEL)
    # A backup is taken at any time, also while this file grows. It is not part of one.
    archive = project_archive.create_archive(project, tmp_path / "backup")["archive_path"]
    with zipfile.ZipFile(archive) as saved:
        assert "project/v2/state.json" in saved.namelist()
        assert not [name for name in saved.namelist() if name.endswith(orientation.LOOKED)]
    with (store.v2_dir(project) / orientation.LOOKED).open("a") as file:
        file.write('["cut off')   # what a stop in the middle of a line leaves
    assert started(project)["evaluationOrientation"]["status"] == "unaffected"
    assert len(seen) == len(set(seen)) == PHOTOS


def test_a_photo_that_changed_is_another_photo(prepared, reads):  # noqa: F811
    """What was kept belongs to one file. Another content in its place is read, and proves nothing."""
    _, project, _ = prepared
    fast_model_from_before(project)
    lost, changed = ("p_" + "a" * 31 + digit for digit in "01")
    path = earlier.frozen(project, lost)
    path.unlink()
    path.write_bytes(b"not a photo")
    assert started(project)["evaluationOrientation"]["training"]["unread"] == 1
    reads.clear()
    path = earlier.frozen(project, changed)
    path.unlink()
    path.write_bytes(b"not a photo either")
    assert started(project)["evaluationOrientation"]["training"] == dict(status="unknown", photos=0, unread=2)
    assert len(reads) == 1


def test_damaged_validation_scores_are_reported_before_an_orientation_check(prepared):  # noqa: F811
    _, project, _ = prepared
    fast_model_from_before(project)
    (Path(project["models_dir"]) / MODEL / "validation_scores.json").write_text("{", encoding="utf-8")
    entry = started(project)
    assert "training" in stored_results.unread(project, MODEL, entry)
    assert orientation.required(project, MODEL) is None
    assert not orientation.stands(project, MODEL)


def test_a_check_that_fails_says_so_and_not_that_it_still_runs(prepared, monkeypatch):  # noqa: F811
    _, project, _ = prepared
    fast_model_from_before(project)

    def failed(*args):
        raise OSError("unavailable during the check")

    monkeypatch.setattr(orientation, "_examine", failed)
    record = started(project)["evaluationOrientation"]
    assert record["status"] == record["training"]["status"] == "unknown" and record["checkedAt"]
    assert "checking" not in orientation.required(project, MODEL)
    assert not orientation.stands(project, MODEL)


# ---------------------------------------------------------------- a model whose training alone was turned

@pytest.fixture
def turned_training(prepared):  # noqa: F811
    api, project, base = prepared
    fast_model_from_before(project, turned=2)
    started(project)
    assert orientation.required(project, MODEL) is None and not orientation.stands(project, MODEL)
    return api, project, f"{base}/models/{MODEL}"


def test_the_designation_preview_names_the_training_beside_figures_that_stand(turned_training):
    api, _, url = turned_training
    preview = fetch(api, url + "/designation-preview")
    assert preview["candidate"]["missed"] == 0 and preview["passCriterion"]["rule"] == "held"
    assert preview["candidateTrainingOrientation"] == LEARNED
    assert "candidateReevaluation" not in preview


def test_the_preview_names_the_training_of_the_current_model_too(turned_training, finished):
    api, project, url = turned_training
    newer = "job_trained_upright"
    shutil.copytree(Path(project["models_dir"]) / MODEL, Path(project["models_dir"]) / newer)
    entry = dict(store.job_entry(project, MODEL), inputPixels="upright")
    with store.transaction(project) as state:
        store.add_job(state, newer, "training")
        state["jobs"][newer].update({key: value for key, value in entry.items() if key != "kind"})
    preview = fetch(api, url.replace(MODEL, newer) + "/designation-preview")
    assert preview["currentModelId"] == MODEL and "candidateTrainingOrientation" not in preview
    assert preview["currentTrainingOrientation"]["photos"] == 2 and "currentReevaluation" not in preview
    assert preview["passCriterion"]["rule"] == "stored_evaluation", "the newer model learned from upright photos"


def test_the_forecast_names_the_training_and_asks_for_no_more_defects(turned_training):
    api, _, url = turned_training
    forecast = fetch(api, url + "/routing-forecast")
    assert forecast["held"] and forecast["trainingOrientation"]["photos"] == 2
    assert forecast["fastest"] == [] and not forecast.get("defectPhotosToAdd")
    assert not forecast.get("stored"), "an evaluation that stands is not reported as one without defects"
    assert forecast["evaluation"]["photos"] == len(earlier.TEST), "the workload is counted from figures that stand"


def report_of(app, project):
    request = SimpleNamespace(state=SimpleNamespace(scoped_project=project), app=app,
                              path_params={"project_id": project["id"]})
    return report_tables.make_model(request, project, MODEL, datetime.now(timezone.utc))


@pytest.mark.parametrize("evaluation", [(), EVALUATED])
def test_the_report_gives_the_training_as_the_reason(prepared, seeded, evaluation):  # noqa: F811
    _, project, _ = prepared
    fast_model_from_before(project, turned=2, evaluation=evaluation)
    started(project)
    report = report_of(seeded[0], project)
    cover, first = report.cover.rows(), dict(report[0].rows)
    sentence = orientation.training_sentence(LEARNED)
    assert "2장" in sentence and "다시 학습하십시오." in sentence and "이 모델의 자동 합격은 보류됩니다." in sentence
    assert first["학습 사진 방향"] == sentence
    assert any(sentence in str(value) for _, value in cover), cover
    assert dict(cover)["보류 사유"] == sentence
    assert "저장 평가의 자동 합격 기준을 충족하지 못했습니다." not in json.dumps(cover, ensure_ascii=False)
    # The figures are printed where they stand, and only there.
    assert first["놓친 불량"] == ("다시 평가 필요" if evaluation else 0)


def test_the_report_of_a_model_that_is_not_checked_says_that(prepared, seeded, slow):  # noqa: F811
    _, project, _ = prepared
    fast_model_from_before(project)
    orientation.schedule(project)   # as every start and every opening does; the reading stands still in this case
    report = report_of(seeded[0], project)
    first = dict(report[0].rows)
    assert "데이터 변경" in first
    assert "이 보고서의 평가 수치는" not in str(report.cover.rows())
    assert first["놓친 불량"] == "방향 확인 중" and first["방향 확인 중"] == orientation.CHECKING


def test_the_assistant_gets_figures_that_stand_and_the_reason_of_the_hold(turned_training):
    api, _, url = turned_training
    summary = evaluation_summary(fetch(api, url + "/results"))
    assert summary["evaluationFacts"]["defects"] == 31 and summary["evaluationFacts"]["missed"] == 0
    assert summary["mistakeCount"] == 0 and "reevaluationRequired" not in summary
    assert {key: summary["newTrainingRequired"][key] for key in LEARNED} == LEARNED


def evaluated_again(project, metrics):
    """A complete evaluation of the test photos of today with the files of today, as the product keeps it."""
    from backend.api.v2 import model_binding
    from backend.tests.stored_answers import reevaluated
    live, trained = store.read_state(project), store.job_entry(project, MODEL)["manifestDigest"]
    tested = {pid: photo for pid, photo in live["photos"].items() if photo["split"] == "test"}
    digest = model_manifests.freeze(project, dict(live, photos=tested), {"evaluationOf": trained})
    with store.transaction(project) as state:   # This write compares the evaluation with the catalogue.
        state["jobs"][MODEL]["evaluations"] = [reevaluated(
            metrics, id="upright", modelId=MODEL, trainingManifestDigest=trained, manifestDigest=digest, evaluatedAt=1.8e9,
            readUpright=True, modelFiles=model_binding.fingerprint(project, MODEL))]


@pytest.mark.parametrize("again", [False, True])
def test_the_assistant_gets_no_figure_of_an_evaluation_that_does_not_stand(prepared, again):  # noqa: F811
    api, project, base = prepared
    fast_model_from_before(project, turned=2, evaluation=EVALUATED)
    started(project)
    if again:
        # Evaluated again since: the notice of the figures is gone, the stored ones do not come back with it.
        measured = dict(total=len(earlier.TEST), defects=31, missed=1)   # the stored evaluation has no miss
        evaluated_again(project, dict(modelId=MODEL, **measured))
    result = fetch(api, f"{base}/models/{MODEL}/results")
    summary = evaluation_summary(result)
    assert "mistakeCount" not in summary and summary["newTrainingRequired"]["photos"] == 2
    if again:
        assert result["evaluationOrientation"]["status"] == "unaffected" and "evaluationRequired" not in result
        assert result["currentEvaluation"]["metrics"] == measured
        assert summary["evaluationFacts"] == dict(measured, split="test") and "reevaluationRequired" not in summary
    else:
        assert result["evaluationOrientation"]["status"] == "affected" and result["evaluationRequired"]["photos"] == 2
        assert summary["evaluationFacts"] is None and summary["reevaluationRequired"]["photos"] == 2
        assert "reevaluatedAt" not in summary["reevaluationRequired"]


@pytest.mark.parametrize("evaluation", [(), EVALUATED])
def test_the_model_list_has_only_figures_that_stand(prepared, evaluation):  # noqa: F811
    api, project, base = prepared
    fast_model_from_before(project, turned=2, evaluation=evaluation)
    started(project)
    item, = (m for m in fetch(api, base + "/models")["items"] if m["id"] == MODEL)
    test, val = item["metrics"]["test"], item["metrics"]["val"]
    assert test["total"] == len(earlier.TEST) and val["total"] == len(earlier.VALIDATION)
    if evaluation:
        assert item["evaluationRequired"]["photos"] == 2
        assert all(value is None for metric in (test, val) for key, value in metric.items() if key != "total")
    else:
        assert "evaluationRequired" not in item or item["evaluationRequired"] is None
        assert test["missed"] == 0 and test["wrong"] == 0


def test_reference_waits_for_the_same_models_check(prepared, seeded, slow, monkeypatch):  # noqa: F811
    from backend.api.v2 import drift_reference, drift_watch, inspection
    _, project, _ = prepared
    fast_model_from_before(project)
    orientation.schedule(project)
    rows = [dict(defective=False, prediction="OK", confidence=.95, verdictAtThreshold="OK")]
    monkeypatch.setattr(report_tables, "model_rows",
                        lambda *_: ({}, {}, {}, {"normalLabel": "OK"}, rows, True))
    request = inspection.project_request(seeded[0], project)
    reference = drift_reference.build(request, project, MODEL)
    assert reference["notes"] == ["orientation_check"] and not reference["score"] and not reference["calls"]
    with store.transaction(project) as state:
        state["activeModelId"] = MODEL
        drift_watch.designated(state, MODEL, reference)
    drift_reference.resume_if_waiting(request, project, reference)
    slow.free.set()
    assert orientation.idle(60)
    updated = store.metadata(project)[0][drift_watch.REFERENCE]
    assert updated["notes"] == [] and updated["score"]["m"] == updated["calls"]["m"] == 1


@pytest.mark.parametrize("first", ["inputs", "unproven"])
def test_a_reference_without_scores_says_why_and_is_built_again_when_that_is_settled(  # noqa: F811
        prepared, seeded, monkeypatch, first):
    from backend.api.v2 import drift_reference, drift_watch, inspection

    api, project, base = prepared
    fast_model_from_before(project)
    rows = [dict(defective=False, prediction="OK", confidence=.95, verdictAtThreshold="OK")]
    monkeypatch.setattr(report_tables, "model_rows", lambda *_: ({}, {}, {}, {"normalLabel": "OK"}, rows, True))
    facts = [dict(status="inputs", change="labels", photos=3, unread=0) if first == "inputs" else
             dict(status="unknown", photos=0, unread=2)]
    monkeypatch.setattr(orientation, "required", lambda *_, **__: facts[0])
    app, request = seeded[0], inspection.project_request(seeded[0], project)
    reference = drift_reference.build(request, project, MODEL)
    with store.transaction(project) as state:
        state["activeModelId"] = MODEL
        drift_watch.designated(state, MODEL, reference)

    def stored():
        return store.metadata(project)[0][drift_watch.REFERENCE]

    said = fetch(api, base + "/drift/watch")["reference"]["orientationNote"]
    assert said == ("평가한 뒤 사진 3장의 이름표가 바뀌었습니다. 그래서 점수와 판정 비율을 비교하지 않았습니다." if first == "inputs"
                    else "평가 사진 방향을 확인할 수 없어 점수와 판정 비율을 비교하지 않았습니다.")
    drift_reference.after_orientation(app, project)
    assert stored() == reference      # nothing is settled: what the inputs earned with it stays
    facts[0] = None
    drift_reference.resume_if_waiting(request, project, reference)
    assert orientation.idle(60)
    assert stored()["notes"] == [] and stored()["score"]["m"] == 1


def test_report_keeps_a_split_change_visible_while_orientation_is_open(prepared, seeded, slow, monkeypatch):  # noqa: F811
    from backend.api.v2 import report_first_page

    _, project, _ = prepared
    fast_model_from_before(project)
    orientation.schedule(project)
    changed = dict(word="있음", change=dict(count=2, added=0, removed=0, edited=2, splitOnly=2),
                   evaluated=0, again=None, changed=True)
    monkeypatch.setattr(report_first_page, "since_training", lambda *_: changed)
    report = report_of(seeded[0], project)
    first = dict(report[0].rows)
    assert first["데이터 변경"] == "있음" and first["놓친 불량"] == "방향 확인 중"
    assert "사진 2장의 학습·평가 배정만 바뀌었습니다." in dict(report.cover.rows())["학습 후 변경"]


def test_unread_training_orientation_names_retry_and_persistent_hold():
    sentence = orientation.training_sentence(dict(status="unknown", unread=2, photos=0))
    assert sentence == ("학습 사진 2장의 방향 정보를 확인하지 못했습니다. 원본을 열지 못한 사진은 서버가 자동으로 다시 확인합니다. "
                        "이 안내가 계속 남으면 다시 학습하십시오. 이 모델의 자동 합격은 보류됩니다.")
