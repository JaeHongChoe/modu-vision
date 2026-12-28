"""Keep one evaluation for the bytes and roles it measured."""
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import threading
import time

import pytest

from backend.api.v2 import (designation, evaluation_jobs, field_evidence, localization_gate, model_binding,
                            routes, store, training_options)
from backend.api.v2.errors import ApiV2Error, NotKnownYet
from backend.engine import getitune_adapter, model_files, segmentation_runtime, training_files
from backend.engine.getitune_detection import Detector
from backend.tests.test_earlier_good_name_by_a_photo_2026_12_26 import OLD, SCRATCH, site, MODEL as CLASSIFIER  # noqa: F401
from backend.tests.test_line_prerequisites_2026_12_22 import infer, line_key, recorded
from backend.tests.stored_result_models import two, WHOLE  # noqa: F401
from backend.tests.test_api_v2 import server  # noqa: F401
from backend.tests.test_weak_model_no_pass_2026_12_25 import product  # noqa: F401
from backend.tests.test_detector_measurement_2026_12_23 import project, MODEL, folder  # noqa: F401


@pytest.mark.parametrize("task", ["detection", "segmentation"])
def test_a_new_confirmed_defect_holds_a_spatial_model(two, task):
    _, _, here = two(task, frozen=False)
    with store.transaction(here) as state:
        state["labels"].append("new")
        row = next(iter(state["photos"].values()))
        if task == "detection":
            row["boxes"][0]["cls"] = "new"
        else:
            row.update(maskClasses=["new"], defectPixels={"new": 121})
    current = store.metadata(here)[0]
    assert localization_gate.current(here, WHOLE, current)["reason"] == "label_added_after_training"
    assert designation.model_criterion(here, current, WHOLE, None)["reason"] == "label_added_after_training"


def test_hold_keeps_the_scored_rule():
    facts = dict(effectiveThreshold=.8, normalLabel="good", missRateUpper95=None)
    usual = field_evidence.configuration(MODEL, facts, {})
    held = field_evidence.configuration(MODEL, dict(facts, reason="label_added_after_training"), {})
    assert held and held["key"] == usual["key"]
    assert field_evidence.permission(held, dict(field_evidence.empty(), caught=999))["reviewAllNormal"]


def test_anomaly_threshold_while_the_job_runs(two, monkeypatch):
    _, _, here = two("anomaly", frozen=False)
    root = Path(here["models_dir"]) / WHOLE
    (root / "validation-only.json").write_bytes((root / "anomaly-results.json").read_bytes())
    state = store.read_state(here)
    expected = routes._roles(here, state)["reviewThreshold"]
    monkeypatch.setattr(routes, "_anomaly_data", lambda *_: (_ for _ in ()).throw(NotKnownYet(None)))
    assert expected is not None and routes._roles(here, state)["reviewThreshold"] == expected


def test_only_one_measurement_even_when_a_photo_asks(project, monkeypatch):
    files = model_binding.load(project, MODEL)
    calls, start, evaluate = [], threading.Barrier(4), Detector.evaluate

    def watch(self, cutoff):
        calls.append(cutoff)
        time.sleep(.1)
        return evaluate(self, cutoff)

    def ask(_):
        start.wait(5)
        return Detector(project, MODEL).saved_evaluation(.4)["defectivePhotos"]

    monkeypatch.setattr(Detector, "evaluate", watch)
    with ThreadPoolExecutor(4) as pool:
        assert list(pool.map(ask, range(4))) == [35] * 4
    with model_files.using(files):
        assert Detector(project, MODEL).saved_evaluation(.4)["defectivePhotos"] == 35
    assert calls == [.4]


def test_failed_cutoff_waits_for_a_changed_input(project, monkeypatch):
    files = model_binding.load(project, MODEL)
    calls = []
    path = store.v2_dir(project) / "gone.png"

    def missing(self, cutoff):
        calls.append(cutoff)
        training_files.recipe(project["project_dir"], dict(rows=[[str(path), [], "val"]]), ["val"])
        raise AssertionError("restored")

    monkeypatch.setattr(Detector, "evaluate", missing)
    for _ in range(3):
        with model_files.using(files):
            assert not localization_gate.measured_counts(project, MODEL, .4)
    assert calls == [.4]
    path.write_bytes(b"back")
    with pytest.raises(AssertionError, match="restored"):
        Detector(project, MODEL).saved_evaluation(.4)


@pytest.mark.parametrize("task", ["anomaly", "segmentation", "patch", "detection", "oriented"])
@pytest.mark.parametrize("when", ["before", "during", "after"])
def test_measured_bytes(project, monkeypatch, task, when):
    root = folder(project)
    graph = root / "detector.onnx"
    target = root / dict(anomaly="anomaly-results.json", segmentation="segmentation-results.json",
                         patch="patch-results.json", detection="detection_evaluation.json",
                         oriented="detection_evaluation.json")[task]

    def exchange():
        graph.write_bytes(b"replacement")

    def score(*args):
        if when == "during":
            exchange()
        return []

    def run():
        if task == "anomaly":
            monkeypatch.setattr(getitune_adapter, "_anomaly_rows", score)
            getitune_adapter.anomaly_evidence(root, None, [], None)
        elif task == "segmentation":
            monkeypatch.setattr(segmentation_runtime, "_rows", score)
            segmentation_runtime.evaluate(root, {}, None)
        elif task == "patch":
            from backend.api.v2 import patch_family
            monkeypatch.setattr(patch_family, "read", lambda *args: {"rows": []} if args[-1].startswith("get") else [])
            monkeypatch.setattr(patch_family.patch_runtime, "evaluate", score)
            monkeypatch.setattr(patch_family, "_test_is_open", lambda *_: True)
            patch_family._evaluate_test(project, root, MODEL)
        else:
            if task == "oriented":
                meta = root / "model_meta.json"
                meta.write_text(json.dumps(dict(json.loads(meta.read_bytes()), recipe="rfdetr_nano_obb")))
            evaluate = Detector.evaluate

            def measured(*args):
                result = evaluate(*args)
                score()
                return result

            monkeypatch.setattr(Detector, "evaluate", measured)
            Detector(project, MODEL).saved_evaluation()

    if when == "during":
        with pytest.raises(ApiV2Error, match="평가 중"):
            run()
        assert not target.exists() and not (root / model_files.MEASURED).exists()
    else:
        if when == "before":
            exchange()
        run()
        assert target.exists() and model_files.measured(root) == model_files.digests(root)
        if when == "after":
            exchange()
            assert not model_files.agree(model_files.measured(root), model_files.digests(root))


def test_a_new_measurement_replaces_the_displayed_counts(two, monkeypatch):
    api, base, here = two("detection")
    root = Path(here["models_dir"]) / WHOLE
    measurement = json.loads((root / "detection_evaluation.json").read_bytes())
    measurement.update(confidenceThreshold=.7, evaluatedAt="2026-12-29T01:00:00+00:00")
    monkeypatch.setattr(Detector, "evaluate", lambda self, cutoff: dict(measurement, measuredWith=self.identity()))
    with store.transaction(here) as state:
        state["review_threshold"] = .7
    result = api.get(f"{base}/models/{WHOLE}/results").raise_for_status().json()
    kept = store.job_entry(here, WHOLE)["frozenResults"]
    assert kept["confidenceThreshold"] == result["confidenceThreshold"] == .7
    assert kept["evaluatedAt"] == measurement["evaluatedAt"]


def test_the_comparison_key_names_the_good_role(two, monkeypatch):
    _, _, here = two("classification")
    monkeypatch.setattr(training_options, "_score", lambda *_a, **_kw: {"models": [dict(modelId=WHOLE)]})
    training_options.compare(None, here, [WHOLE])
    keys = set(store.job_entry(here, WHOLE)["comparisonScores"])
    with store.transaction(here) as state:
        state.update(normal_label="NG", normalRevision=2)
    training_options.compare(None, here, [WHOLE])
    assert set(store.job_entry(here, WHOLE)["comparisonScores"]) > keys


def test_no_candidate_zero_after_a_role_change(two, monkeypatch):
    from backend.api.v2 import classification_assessment
    _, _, here = two("classification")
    state = store.read_state(here)
    state.update(normal_label="NG")
    state["jobs"]["search"] = dict(kind="search", candidates=[dict(jobId=WHOLE, validation=dict(missed=0))])
    monkeypatch.setattr(classification_assessment, "read", lambda *_a, **_kw: None)
    record = designation.classification_training(here, state, WHOLE, state["jobs"][WHOLE])
    assert record["validationMissed"] is None


@pytest.mark.parametrize("when", ["before", "during"])
def test_a_hold_keeps_the_miss_until_after_the_label_is_removed(site, line_passes, monkeypatch, when):
    from backend.api.v2 import decision_records, line_inference
    from backend.engine.getitune_runtime import Classifier
    from backend.tests.test_field_tally_2026_12_24 import acted
    place = site(OLD)
    place.train()
    monkeypatch.setattr(Classifier, "predict", lambda *_: (OLD, .99))
    api, base = place.api, place.base
    key = line_key(api, base, "검사")
    api.post(base + "/labels", json=dict(name="찍힘")).raise_for_status()
    if when == "before":
        place.move("찍힘")
    else:
        record = line_inference.record_line

        def new_label(*args, **kwargs):
            place.move("찍힘")
            return record(*args, **kwargs)

        monkeypatch.setattr(line_inference, "record_line", new_label)
    answer = infer(api, base, key, place.picture()).raise_for_status().json()
    assert (answer["verdict"], answer["reasons"]) == ("재검", ["label_added_after_training"])
    row = recorded(place.project, answer)
    assignment = row["fieldAssignment"]
    assert assignment["wouldPass"] and not assignment["automaticPass"]
    with decision_records.connection(store.v2_dir(place.project)) as db:
        decision_records.save(db, acted(row, "a", "NG"))
    with store.transaction(place.project) as state:
        for photo in state["photos"].values():
            if photo["label"] == "찍힘":
                photo["label"] = SCRATCH
    with decision_records.connection(store.v2_dir(place.project)) as db:
        assert place.count(db, assignment["key"])["missed"] == 1


@pytest.mark.parametrize("when", ["before", "during", "after"])
def test_classifier_measures_its_own_bundle(site, monkeypatch, when):
    from backend.api import routes_evaluation
    from backend.engine.getitune_runtime import Classifier
    place = site(OLD)
    place.train()
    project = place.project
    root = Path(project["models_dir"]) / CLASSIFIER

    def exchange():
        (root / "classifier.onnx").write_bytes(b"changed")

    def evaluate(*args, **kwargs):
        if when == "during":
            exchange()
        return dict(metrics=dict(evaluated_split="test"), evaluated_at="2026-12-29T01:00:00+00:00",
                    test_predictions=[])

    monkeypatch.setattr(routes_evaluation, "_matches_source_dataset", lambda *_: True)
    monkeypatch.setattr(Classifier, "evaluate", evaluate)
    with store.edit_job(project, CLASSIFIER) as entry:
        entry.pop("evaluation")
        entry["frozenSource"] = str(root)
    if when == "during":
        with pytest.raises(ApiV2Error, match="평가 중"):
            routes._evaluate(None, project, CLASSIFIER)
        assert "evaluation" not in store.job_entry(project, CLASSIFIER)
        return
    if when == "before":
        exchange()
    measured = routes._evaluate(None, project, CLASSIFIER)
    assert measured["modelFiles"] == model_files.fingerprint(root)
    if when == "after":
        exchange()
        assert measured["modelFiles"] != model_files.fingerprint(root)


@pytest.mark.parametrize("change", ["files", "contents", "truth", "good", "region", "upright"])
def test_one_answer_at_every_door(site, line_passes, monkeypatch, change):
    from backend.api.v2 import approval_revision, inspection_region
    from backend.engine.getitune_runtime import Classifier
    from backend.tests.test_every_page_answers_as_the_doors_2026_12_26 import report_rows
    place = site(OLD)
    place.train()
    api, base, project = place.api, place.base, place.project
    model = base + "/models/" + CLASSIFIER
    key = line_key(api, base, "검사")
    monkeypatch.setattr(Classifier, "predict", lambda *_: (OLD, .99))
    original = api.get(model + "/results").raise_for_status().json()
    assert original["evaluationFacts"]["missed"] == 0
    with store.transaction(project) as state:
        job = state["jobs"][CLASSIFIER]
        photo = next(row for row in state["photos"].values() if row["label"] == SCRATCH)
        if change == "files":
            (Path(project["models_dir"]) / CLASSIFIER / "classifier.onnx").write_bytes(b"changed")
        elif change == "contents":
            photo["sha256"] = "a" * 64
        elif change == "truth":
            photo["label"] = OLD
        elif change == "good":
            state.update(normal_label=SCRATCH, normalRevision=1)
        elif change == "region":
            state["inspectionRegion"] = dict(inspection_region.empty(1), include=[dict(kind="rect", points=[[0, 0], [.5, 1]])])
        else:
            job["evaluation"].pop("readUpright")
            job["evaluationOrientation"] = dict(status="affected", photos=1, unread=0,
                                                evaluatedAt=job["evaluation"]["evaluatedAt"])

    result = api.get(model + "/results").raise_for_status().json()
    assert result.get("evaluationRequired") or result.get("evaluationFiles")
    listing, = api.get(base + "/models").raise_for_status().json()["items"]
    assert not (listing.get("modelUse") or {}).get("goodPassed")
    assert all(m is None or m.get("correct") is None for m in listing["metrics"].values())
    home = next(item for item in api.get("/api/v2/home").raise_for_status().json()["items"]
                if item["projectId"] == project["id"])
    assert home["automaticPassHeld"] is True
    report, _, _, policy, _, _ = report_rows(place)
    assert not (report.get("modelUse") or {}).get("goodPassed")
    assert policy["automaticPassSuspended"]
    preview = api.get(model + "/designation-preview").raise_for_status().json()
    assert preview["reasonRequired"] and preview["passCriterion"]["rule"] == "held"
    assert designation.operating_criterion(project, place.state(), CLASSIFIER)["rule"] == "held"
    with approval_revision.scope("get_project", {}, preview=True):
        assistant = api.get(base, headers={"x-mv-approval-preview": "1"}).raise_for_status().json()
    assert assistant["validationPolicy"]["reviewAllNormal"]
    assert "OK" not in place.doors().values()
    assert infer(api, base, key, place.picture()).raise_for_status().json()["verdict"] != "합격"


def test_small_detector_without_an_evaluation_file_shows_only_the_last_measurement(two, monkeypatch):
    api, base, project = two("detection")
    root = Path(project["models_dir"]) / WHOLE
    source = root / "detection_evaluation.json"
    template = json.loads(source.read_bytes())
    source.unlink()
    bundle = model_files.read(root)
    with store.transaction(project) as state:
        model_binding.record(state, WHOLE, dict(digest=bundle.digest, files=bundle.digests), "upgrade")
    calls = []

    def measured(self, cutoff):
        calls.append(self.identity())
        return dict(template, evaluatedAt=f"2026-12-29T00:0{len(calls)}:00+00:00")

    monkeypatch.setattr(Detector, "evaluate", measured)
    for i in (1, 2):
        if i == 2:
            (root / "detector.onnx").write_bytes(b"different")
        result = api.get(f"{base}/models/{WHOLE}/results").raise_for_status().json()
        kept = evaluation_jobs.kept(project, WHOLE, .5)
        frozen = store.job_entry(project, WHOLE)["frozenResults"]
        assert frozen["evaluatedAt"] == kept["evaluatedAt"] == result["evaluatedAt"] == f"2026-12-29T00:0{i}:00+00:00"
    assert len(set(calls)) == 2
    assert designation.stored_pass_facts(project, store.metadata(project)[0], WHOLE) is None


def test_an_open_page_cannot_restart_a_known_failure(project, monkeypatch):
    from types import SimpleNamespace
    now = [10.]
    monkeypatch.setattr(evaluation_jobs, "time", SimpleNamespace(monotonic=lambda: now[0]))
    calls = []
    path = store.v2_dir(project) / "removed.png"

    def missing(self, cutoff):
        calls.append(cutoff)
        training_files.recipe(project["project_dir"], dict(rows=[[str(path), [], "val"]]), ["val"])

    monkeypatch.setattr(Detector, "evaluate", missing)
    with evaluation_jobs.only_looking():
        with pytest.raises(training_files.MissingPicture):
            Detector(project, MODEL).saved_evaluation(.4)
        now[0] += 600
        with pytest.raises(NotKnownYet) as pending:
            Detector(project, MODEL).saved_evaluation(.4)
        assert pending.value.failed and calls == [.4]
        with pytest.raises(training_files.MissingPicture):
            evaluation_jobs.answered(lambda: Detector(project, MODEL).saved_evaluation(.4))
        assert calls == [.4, .4]


def test_a_line_does_not_wait_for_the_pages_measurement(product, monkeypatch):
    from backend.tests.test_weak_model_no_pass_2026_12_25 import GOOD, RAISED
    place = product("detection", GOOD)
    key = line_key(place.api, place.base, "검사")
    with store.transaction(place.project) as state:
        state["review_threshold"] = RAISED
    started, release = threading.Event(), threading.Event()
    calls, evaluate = [], Detector.evaluate

    def waiting(self, cutoff):
        calls.append(cutoff)
        started.set()
        assert release.wait(15)
        return evaluate(self, cutoff)

    monkeypatch.setattr(Detector, "evaluate", waiting)
    with ThreadPoolExecutor(2) as pool:
        page = pool.submit(place.api.get, place.model + "/results")
        try:
            assert started.wait(10)
            sent = pool.submit(infer, place.api, place.base, key, place.photo(), timeoutSeconds=.5)
            answer = sent.result(timeout=4).raise_for_status().json()
            assert answer["verdict"] == "재검" and "timeout" in answer["reasons"]
        finally:
            release.set()
        page.result(timeout=15).raise_for_status()
    assert calls == [RAISED]


def test_upgrade_rebuilds_the_field_index_once_for_a_held_miss(tmp_path, monkeypatch):
    from backend.api.v2 import decision_records
    from backend.tests.test_field_evidence import config, confirm, inspect
    from backend.tests.test_field_tally_2026_12_24 import same
    held = dict(config(), baseReason="label_added_after_training")
    with decision_records.connection(tmp_path) as db:
        item = inspect(db, held, "candidate", passed=True, score=.95)
        confirm(db, item, "NG")
        db.execute("delete from mes.field_repairs where name=?", (field_evidence.RECOUNT_REASON,))
        db.execute("insert or ignore into mes.field_repairs values('stored_evidence_recounted_line_rejects')")
        db.execute("update mes.field_summary set body=json_set(body,'$.missed',0)")
        calls, recount = [], field_evidence._count_again

        def rebuilding(*args):
            calls.append(args[1])
            return recount(*args)

        monkeypatch.setattr(field_evidence, "_count_again", rebuilding)
        field_evidence._recount_stored_evidence(db)
        field_evidence._recount_stored_evidence(db)
        assert calls == [held["key"]]
        assert field_evidence.read(db, held["key"])["missed"] == 1
        same(db, held["key"], None)
