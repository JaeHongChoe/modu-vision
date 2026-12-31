"""What a page or a running inspection says of a model whose good class changed is what the doors say of its photos.

R376: a new evaluation with the labels of today. R375: the model report and the forecast. R374: a live inspection that runs
while a rename changes which classes of its model count as good. R387: a project that is asked for its good label, two
candidates of one comparison, and a model of an earlier format. Site, stand-ins and changes as in
``test_model_without_the_good_class_2026_12_26``."""
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from backend.tests.model_fixture import write_model
from backend.tests.test_api_v2 import save_good_label
from backend.api.v2 import field_evidence, inspection, model_manifests, report_tables, store, training_options
from backend.engine.getitune_runtime import Classifier
from backend.tests.test_crosscheck_paths import until
from backend.tests.test_crosscheck_verdict import terminal
from backend.tests.test_earlier_good_name_by_a_photo_2026_12_26 import (  # noqa: F401
    CRACK, DOORS, GOOD, MODEL, OLD, SCRATCH, site,
)
from backend.tests.test_model_without_the_good_class_2026_12_26 import earlier_rename, never_learned, two_names

ASKED = ("REVIEW", "normal_label_changed")
CHANGES = pytest.mark.parametrize("change", [lambda place, patch: never_learned(place, patch, None), lambda place, patch: two_names(place)],
                                  ids=["no good class", "two good classes"])


def line_for(good):
    """The pass line that a training of now writes."""
    return dict(passGate=dict(cutoff=.5, normalClass=good))


def model(place):
    return f"{place.base}/models/{MODEL}"


def single(place):
    said = place.api.post(model(place) + "/predict", files=dict(file=("part.png", place.picture(), "image/png")))
    said = said.raise_for_status().json()
    return said["verdict"], said.get("reason")


# ---------------------------------------------------------------- a new evaluation (R376)

def evaluated(place):
    return place.api.post(model(place) + "/evaluations").raise_for_status().json()


def calls(metrics):
    """What the evaluation says for each answer of the model."""
    found = {}
    for row in metrics["photos"]:
        found.setdefault(row["prediction"], set()).add(row["verdict"])
    return found


@CHANGES
def test_a_new_evaluation_sends_every_photo_of_such_a_model_to_a_person(site, monkeypatch, change):  # noqa: F811
    place = site(OLD)
    place.train(**line_for(OLD))
    change(place, monkeypatch)
    monkeypatch.setattr(Classifier, "predict", lambda self, image: (CRACK, .99))
    assert single(place) == ASKED
    report = evaluated(place)
    metrics = report["metrics"]
    assert metrics["review"] == metrics["total"] == len(metrics["photos"]) == 50
    assert set.union(*calls(metrics).values()) == {"REVIEW"}
    # Nobody can tell which of its answers mean good: how many defects it misses is not measured, and never 0.
    assert metrics.get("missed") is None and {row.get("missed") for row in metrics["photos"]} == {None}
    assert report["rankingAllowed"] is False
    stored, = place.api.get(model(place) + "/evaluations").raise_for_status().json()
    assert stored["rankingAllowed"] is False and stored["metrics"]["review"] == 50


@pytest.mark.parametrize("record", [dict(passGate=None), line_for(CRACK)], ids=["no record", "another class"])
def test_the_good_answers_of_a_model_with_another_record_are_held_and_its_rejects_stay(site, record):  # noqa: F811
    place = site(GOOD)
    place.train(missed=CRACK, **record)
    report = evaluated(place)
    metrics = report["metrics"]
    assert calls(metrics) == {GOOD: {"REVIEW"}, CRACK: {"NG"}, SCRATCH: {"NG"}}
    assert metrics["missed"] == 2 and report["rankingAllowed"] is False


def test_the_evaluation_of_a_sound_model_is_as_before(site):  # noqa: F811
    place = site(GOOD)
    place.train(missed=CRACK, **line_for(GOOD))
    report = evaluated(place)
    metrics = report["metrics"]
    assert metrics["missed"] == 2 and report["rankingAllowed"] is True
    assert calls(metrics)[CRACK] == calls(metrics)[SCRATCH] == {"NG"}
    assert all("foreignGood" not in item for item in (report, metrics))


@pytest.mark.parametrize("change", ["no good class", "two good classes"])
@pytest.mark.parametrize("record", [dict(passGate=None), line_for(GOOD)], ids=["no record", "pass line"])
def test_a_comparison_reads_the_labels_of_the_training(site, monkeypatch, change, record):  # noqa: F811
    place = site(GOOD)
    place.train(**record)
    request = SimpleNamespace(app=place.api.app.state.core, state=SimpleNamespace(), headers={})
    score = lambda: training_options._score(  # noqa: E731
        request, place.project, [MODEL], "test", model_manifests.model_state(place.project, MODEL), comparison=True)["models"][0]
    before = score()
    if change == "no good class":
        never_learned(place, monkeypatch, None)
    else:
        place.move(CRACK)
        place.api.delete(place.base + "/labels", params=dict(label=SCRATCH)).raise_for_status()
        earlier_rename(place, GOOD, SCRATCH, good=True)
    assert score() == before
    assert calls(before) == {GOOD: {"REVIEW" if record["passGate"] else "OK"}, CRACK: {"NG"}, SCRATCH: {"NG"}} and before["missed"] == 0


# ---------------------------------------------------------------- a project that is asked for its good label (R387)

REQUIRED = ("REVIEW", "normal_label_required")


def ask(place):
    with store.transaction(place.project) as state:
        store.ask_for_good_label(state, "양품 이름표를 다시 지정합니다.")


def test_a_new_evaluation_without_a_good_label_sends_every_photo_to_a_person(site, monkeypatch):  # noqa: F811
    place = site(OLD)
    place.train(**line_for(OLD))
    monkeypatch.setattr(Classifier, "predict", lambda self, image: (CRACK, .99))
    before = evaluated(place)
    ask(place)
    assert single(place) == REQUIRED
    report = evaluated(place)
    metrics = report["metrics"]
    assert metrics["review"] == metrics["total"] == 50 and set.union(*calls(metrics).values()) == {"REVIEW"}
    assert metrics.get("missed") is None and {row.get("missed") for row in metrics["photos"]} == {None}
    assert report["rankingAllowed"] is False
    save_good_label(place.api, place.base, OLD).raise_for_status()
    assert single(place) == ("NG", None)
    report = evaluated(place)
    assert calls(report["metrics"]) == calls(before["metrics"]) and report["rankingAllowed"] is before["rankingAllowed"] is True


# ---------------------------------------------------------------- two candidates of one comparison (R387)

@pytest.mark.parametrize("evidence", [True, False], ids=["field evidence", "no field evidence"])
@pytest.mark.parametrize("record, good", [(dict(passGate=None), "OK"), (line_for(GOOD), "REVIEW")], ids=["no record", "pass line"])
def test_stored_answers_and_answers_of_now_are_compared_by_one_rule(site, monkeypatch, record, good, evidence):  # noqa: F811
    """The answers of a model are kept with its evaluation, or it is asked again."""
    from PIL import Image
    place = site(GOOD)
    place.train(**record)
    if not evidence:
        monkeypatch.setattr(field_evidence, "read", place.count)
    request = SimpleNamespace(app=place.api.app.state.core, state=SimpleNamespace(), headers={})
    pixels = lambda photo: Image.open(store.photo_path(place.project, photo)).convert("RGB").tobytes()  # noqa: E731
    truth = {pixels(photo): photo["label"] for photo in place.state()["photos"].values()}
    seen = []

    def predict(self, image):
        seen.append(truth[image.convert("RGB").tobytes()])
        return seen[-1], .99
    monkeypatch.setattr(Classifier, "predict", predict)

    def score(*, stored, comparison):
        state = model_manifests.model_state(place.project, MODEL)
        if not stored:
            del state["jobs"][MODEL]["evaluation"]
        seen.clear()
        metrics = training_options._score(request, place.project, [MODEL], "test", state, comparison=comparison)["models"][0]
        assert len(seen) == (0 if stored else 50)
        return metrics

    counts = ("total", "missed", "falseRejects", "flaggedGood", "review", "wrong")
    kept, now = score(stored=True, comparison=True), score(stored=False, comparison=True)
    assert calls(now) == calls(kept) == {GOOD: {good}, CRACK: {"NG"}, SCRATCH: {"NG"}}
    assert [now[k] for k in counts] == [kept[k] for k in counts]
    assert (now["missed"], now["wrong"], now["review"]) == (0, 0, 0 if good == "OK" else 6)
    if record["passGate"]:
        return
    # A new evaluation is no comparison: there both are held, as at the doors.
    for metrics in score(stored=True, comparison=False), score(stored=False, comparison=False):
        assert calls(metrics)[GOOD] == {"REVIEW"} and metrics["foreignGood"] is True


# ---------------------------------------------------------------- the model report and the forecast (R375)

def train_for_report(place, kind):
    if kind == "patch":
        place.move(CRACK)  # Patch classification learns a single defect class.
    place.train(**line_for(OLD))
    if kind != "patch":
        return
    root = Path(place.project["models_dir"]) / MODEL
    (root / "classifier.onnx").rename(root / "patch.onnx")
    write_model(root, "patch", classes=[OLD, CRACK], normalClasses=[OLD], patchSize=64, stride=64)
    rows = []
    for photo in place.state()["photos"].values():
        defect = photo["label"] != OLD
        rows.append(dict(name=photo["file"], truth=photo["label"], prediction=photo["label"], split="test", confidence=.99,
                         score=.99 if defect else .01, defective=defect, candidates=[],
                         verdict="NG" if defect else "REVIEW", verdictAtThreshold="NG" if defect else "OK"))
    (root / "patch-results.json").write_text(json.dumps(rows), encoding="utf-8")
    from backend.tests.evaluation_record import measured_files
    with store.edit_job(place.project, MODEL) as entry:
        entry.pop("evaluation")
        entry.update(measured_files(root))


def forecast(place):
    return place.api.get(model(place) + "/routing-forecast").raise_for_status().json()


def report(place):
    job = place.api.post(model(place) + "/reports").raise_for_status().json()
    view = lambda: place.api.get(f"{place.base}/report-jobs/{job['id']}").raise_for_status().json()  # noqa: E731
    until(lambda: view()["state"] in ("completed", "failed", "aborted"), 60)
    assert view()["state"] == "completed", view()
    return place.api.get(f"{place.base}/report-jobs/{job['id']}/html").raise_for_status().text


def report_rows(place):
    return report_tables.model_rows(
        SimpleNamespace(app=place.api.app.state.core, state=SimpleNamespace(scoped_project=place.project), headers={},
                        path_params=dict(project_id=place.project["id"]), query_params={}), place.project, MODEL)


@pytest.mark.parametrize("kind", ["patch", "classifier"])
def test_the_report_and_the_forecast_know_that_every_photo_is_asked(site, monkeypatch, kind):  # noqa: F811
    place = site(OLD)
    train_for_report(place, kind)
    asked = lambda: report_rows(place)  # noqa: E731
    assert "NG" in {row["verdict"] for row in asked()[4]}
    assert forecast(place)["evaluation"]["rejected"] == 44
    never_learned(place, monkeypatch, None)
    *_, policy, rows, known = asked()
    assert known and len(rows) == 50 and {(row["verdict"], row["reason"]) for row in rows} == {ASKED}
    assert policy["automaticPassSuspended"] is True and policy["fieldReason"] == "normal_label_changed"
    told = forecast(place)
    assert (told["held"], told["holdReason"], told.get("evaluation"), told.get("daily")) == (True, "normal_label_changed", None, None)
    html = report(place)
    assert "<td>사람이 확인할 사진</td><td>50</td>" in html
    assert "학습 당시와 양품 이름표가 달라 판정 기준을 적용할 수 없습니다." in html
    # The defects that such a model lets go are not measured, and no 0 says otherwise.
    assert "<td>자동 합격 보류 전 판정에서 합격한 불량 사진</td><td>미측정</td>" in html


@pytest.mark.parametrize("kind", ["patch", "classifier"])
def test_the_report_and_the_forecast_of_a_project_without_a_good_label(site, kind):  # noqa: F811
    place = site(OLD)
    train_for_report(place, kind)
    ask(place)
    *_, rows, known = report_rows(place)
    assert known and len(rows) == 50 and {(row["verdict"], row["reason"]) for row in rows} == {REQUIRED}
    told = forecast(place)
    assert (told["held"], told.get("evaluation"), told.get("daily")) == (True, None, None)
    html = report(place)
    assert "<td>사람이 확인할 사진</td><td>50</td>" in html and "학습 당시와" not in html
    assert "양품 이름표가 정해지지 않아 사람이 판정을 확인합니다." in html
    assert "<td>자동 합격 보류 전 판정에서 합격한 불량 사진</td><td>미측정</td>" in html


def test_a_model_of_an_earlier_format_is_known_by_the_classes_of_its_evaluation(site, monkeypatch):  # noqa: F811
    """It has a checkpoint and no file with its classes. The doors read them from the checkpoint."""
    from backend.engine import trainer
    place = site(OLD)
    place.train()
    root = Path(place.project["models_dir"]) / MODEL
    (root / "classifier.onnx").rename(root / "best_model.pt")
    (root / "model_meta.json").unlink()
    monkeypatch.setattr(trainer, "infer", lambda *a, **kw: SimpleNamespace(
        metadata=dict(classes=[OLD, SCRATCH, CRACK]), predictions=dict(predicted_class=CRACK, confidence=.99)))
    assert single(place) == ("NG", None)
    assert "NG" in {row["verdict"] for row in report_rows(place)[4]}
    place.rename(CRACK, "흠집")
    earlier_rename(place, OLD, CRACK, good=True)   # the model learned "균열" as a defect: two of its classes are good by their names now
    assert single(place) == ASKED
    assert {(row["verdict"], row["reason"]) for row in report_rows(place)[4]} == {ASKED}
    assert forecast(place).get("evaluation") is None


# ---------------------------------------------------------------- a live inspection that runs (R374)

class Watch:
    def __init__(self, place):
        self.place, self.count = place, 0
        sent = place.api.post(model(place) + "/inspections/watch", json=dict(folder="cam", quietSeconds=.1))
        self.run = f"{place.base}/inspections/{sent.raise_for_status().json()['id']}"

    def photo(self):
        """The next photo of the folder, and what it says."""
        self.count += 1
        name = f"live-{self.count}.png"
        (self.place.inbox / name).write_bytes(self.place.picture())
        until(lambda: (view := self.view()).get("processed") == self.count or view.get("error") or view.get("watchError"), 60)
        row, = [row for row in self.place.api.get(self.run + "/photos").json()["items"] if row["name"] == name]
        return row["verdict"], row["reasonCode"]

    def view(self):
        # A record held longer than a page waits is answered 503 with a time to ask again, and the page asks again.
        # A test machine whose disk stands still for some seconds gives that answer too.
        for _ in range(12):
            told = self.place.api.get(self.run)
            if told.status_code != 503 or told.json()["code"] != "record_file_in_use":
                break
        return told.raise_for_status().json()

    def switches(self):
        return [entry["normalChanged"] for entry in self.view().get("modelSwitches") or []]

    def stop(self):
        self.place.api.post(self.run + "/cancel")
        until(lambda: not inspection._workers, 60)


@pytest.fixture
def running(site, monkeypatch):  # noqa: F811
    place = site(OLD)
    place.train(**line_for(OLD))
    place.move(CRACK)
    place.api.delete(place.base + "/labels", params=dict(label=SCRATCH)).raise_for_status()
    monkeypatch.setattr(Classifier, "predict", lambda self, image: (CRACK, .99))
    watch = Watch(place)
    try:
        yield watch
    finally:
        watch.stop()


def test_a_running_live_inspection_follows_a_rename_to_the_name_of_a_defect_class(running):
    place = running.place
    assert running.photo() == ("NG", None)
    revision = place.state().get("normalRevision", 0)
    earlier_rename(place, OLD, SCRATCH, good=True)   # the model learned "긁힘" as a defect: two of its classes are good by their names now
    assert place.state().get("normalRevision", 0) == revision
    assert single(place) == ASKED and running.photo() == ASKED
    assert running.switches() == [True]
    place.rename(SCRATCH, OLD)   # taken back: "긁힘" is an earlier name of the good label now, and stays one
    assert single(place) == ASKED and running.photo() == ASKED
    # Both classes are still good by name. A rename alone makes no switch (see the next case).
    assert running.switches() == [True]
    refused = place.api.post(place.base + "/labels", json=dict(name=SCRATCH))
    assert (refused.status_code, refused.json()["code"]) == (409, "label_name_used")
    assert single(place) == ASKED and running.photo() == ASKED
    with store.transaction(place.project) as state:
        state["labels"].append(SCRATCH)  # only an earlier version could have made this a label of its own
    assert single(place) == ("NG", None) and running.photo() == ("NG", None)


def test_a_rename_that_leaves_the_classes_of_the_model_alone_costs_nothing(running):
    place = running.place
    assert running.photo() == ("NG", None)
    place.rename(OLD, GOOD)
    assert single(place) == ("NG", None) and running.photo() == ("NG", None)
    place.rename(CRACK, "흠집")
    assert running.photo() == ("NG", None)
    assert running.switches() == []


def test_a_photo_that_is_judged_while_the_rename_happens_goes_to_a_person(site, monkeypatch):  # noqa: F811
    place = site(OLD)
    place.train(**line_for(OLD))
    place.move(CRACK)
    place.api.delete(place.base + "/labels", params=dict(label=SCRATCH)).raise_for_status()
    renamed = []

    def predict(self, image):
        if not renamed:
            renamed.append(earlier_rename(place, OLD, SCRATCH, good=True))
        return CRACK, .99
    monkeypatch.setattr(Classifier, "predict", predict)
    sent = place.api.post(model(place) + "/inspections/upload", files=[("files", ("part.png", place.picture(), "image/png"))])
    run = f"{place.base}/inspections/{sent.raise_for_status().json()['id']}"
    terminal(place.api, run)
    row, = place.api.get(run + "/photos").json()["items"]
    assert (row["verdict"], row["reasonCode"]) == ASKED


# ---------------------------------------------------------------- the preview of the threshold (R373)

@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("record, held", [(dict(passGate=None), True), ({}, False)], ids=["no record", "record of now"])
def test_the_preview_of_the_threshold_holds_what_the_doors_hold(site, monkeypatch, record, held):  # noqa: F811
    place = site(GOOD)
    place.train(**record)
    preview = place.api.get(model(place) + "/evaluation-charts").raise_for_status().json()["preview"]
    # A record that names no good class is held for the same reason as one that names another (S498).
    assert (preview["adjustable"], preview["fixedReason"]) == ((False, "normal_label_changed") if held else (True, None))
    now = next(point for point in preview["sweep"] if point["threshold"] == preview["currentThreshold"])
    assert (now["held"]["review"], now["opened"]["review"]) == (6, 0)   # its six good photos
    assert not held or preview["automaticPassHeld"] is True
    monkeypatch.setattr(Classifier, "predict", lambda self, image: (GOOD, .99))
    assert place.answers() == dict.fromkeys(DOORS, ASKED if held else ("OK", None))
