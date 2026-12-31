"""Keep one evaluation for the bytes and roles it measured."""
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import threading
import time
from types import SimpleNamespace

import pytest

from backend.api.v2 import (designation, evaluation_jobs, field_evidence, localization_gate, model_binding,
                            routes, store, training_options)
from backend.api.v2.errors import ApiV2Error, NotKnownYet
from backend.engine import getitune_adapter, model_files, segmentation_runtime, training_files
from backend.engine.getitune_detection import Detector
from backend.tests.test_earlier_good_name_by_a_photo_2026_12_26 import OLD, SCRATCH, site, MODEL as CLASSIFIER  # noqa: F401
from backend.tests.test_line_prerequisites_2026_12_22 import infer, line_key, recorded
from backend.tests.stored_result_models import two, HARMED, WHOLE  # noqa: F401
from backend.tests.test_api_v2 import server  # noqa: F401
from backend.tests.test_evaluation_orientation_2026_12_22 import prepared, seeded  # noqa: F401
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


def test_a_comparison_kept_by_an_earlier_version_is_counted_anew(two, monkeypatch):
    """It named no missed defect of a classifier without a pass line. The list of models names them since the update."""
    _, _, here = two("classification")
    asked = []
    # A kept comparison is used again only while it is whole, so this one has what every answer has.
    monkeypatch.setattr(training_options, "_score", lambda *a, **_kw: asked.append(a[2]) or dict(
        split="val", splitDigest="0" * 64, models=[dict(modelId=WHOLE, missed=3)]))
    training_options.compare(None, here, [WHOLE])
    with store.edit_job(here, WHOLE) as entry:
        (key, scores), = entry["comparisonScores"].items()
        earlier = key.replace("-scored-v3", "-scored-v2")
        entry["comparisonScores"] = {earlier: dict(scores, models=[dict(modelId=WHOLE, missed=0)])}
    assert earlier != key
    training_options.compare(None, here, [WHOLE])
    assert asked == [[WHOLE], [WHOLE]]
    assert store.job_entry(here, WHOLE)["comparisonScores"][key]["models"][0]["missed"] == 3
    training_options.compare(None, here, [WHOLE])
    assert len(asked) == 2   # what this version counted is used again


@pytest.mark.parametrize("refused", ["the second is not ready", "it knows no photos", "it saw other photos", "it cannot be scored"])
def test_a_refused_comparison_stores_nothing(two, monkeypatch, refused):
    """R183. The scores of the first model were stored before the second one was asked."""
    _, _, here = two("classification")

    def score(_request, _project, models, *_a, **_kw):
        if refused == "it cannot be scored" and models == [HARMED]:
            raise ApiV2Error(409, "model_not_ready", "")
        return {"models": [dict(modelId=models[0])]}

    monkeypatch.setattr(training_options, "_score", score)
    if refused == "the second is not ready":
        ready = routes._model

        def lookup(request, project, model_id, *, kind=None, require_files=True):
            if model_id == HARMED:
                raise ApiV2Error(409, "model_not_ready", "")
            return ready(request, project, model_id, kind=kind, require_files=require_files)
        monkeypatch.setattr(routes, "_model", lookup)
    elif refused == "it knows no photos":
        with store.edit_job(here, HARMED) as entry:
            entry.pop("manifestDigest")
    elif refused == "it saw other photos":
        cohort, asked = training_options.comparison_cohort, []

        def fewer(state, split=None):
            asked.append(split)
            selected, photos = cohort(state, split)
            return selected, photos if len(asked) == 1 else dict(list(photos.items())[1:])
        monkeypatch.setattr(training_options, "comparison_cohort", fewer)
    with pytest.raises(ApiV2Error) as answer:
        training_options.compare(None, here, [WHOLE, HARMED])
    assert answer.value.code == ("different_split" if refused.startswith("it knows") or refused.startswith("it saw") else "model_not_ready")
    assert not any(store.job_entry(here, model).get("comparisonScores") for model in (WHOLE, HARMED))


def scored(here, task, monkeypatch, *, another):
    """Scoring a candidate of a search first makes the stored evaluation that it has not had yet."""
    root = Path(here["models_dir"]) / WHOLE
    evidence = root / model_files.EVIDENCE[task]
    body = evidence.read_bytes()
    evidence.unlink()

    def score(*_a, **_kw):
        evidence.write_bytes(body)
        if another:
            (root / "exchanged.onnx").write_bytes(b"replacement")
        return {"models": [None if "bound" in _kw else dict(modelId=WHOLE)]}

    monkeypatch.setattr(training_options, "_score", score)
    return root


@pytest.mark.parametrize("task", ["segmentation", "detection", "anomaly"])
@pytest.mark.parametrize("another", [False, True], ids=["evaluation only", "another file too"])
def test_the_first_comparison_of_a_candidate_makes_its_evaluation(two, monkeypatch, task, another):
    _, _, here = two(task)
    scored(here, task, monkeypatch, another=another)
    if another:
        with pytest.raises(ApiV2Error) as refused:
            training_options.compare(None, here, [WHOLE])
        assert refused.value.code == "evaluation_files_changed"
        assert not store.job_entry(here, WHOLE).get("comparisonScores")
        return
    assert training_options.compare(None, here, [WHOLE])["models"]
    # The score names the files without the evaluation, so it is not kept. The next one is.
    assert not store.job_entry(here, WHOLE).get("comparisonScores")
    training_options.compare(None, here, [WHOLE])
    assert len(store.job_entry(here, WHOLE)["comparisonScores"]) == 1


@pytest.mark.parametrize("task", ["segmentation", "detection", "anomaly"])
@pytest.mark.parametrize("another", [False, True], ids=["evaluation only", "another file too"])
def test_the_first_new_evaluation_of_a_candidate_makes_its_stored_one(two, monkeypatch, task, another):
    _, _, here = two(task, with_test=True)
    root = scored(here, task, monkeypatch, another=another)
    request = SimpleNamespace(headers={}, state=SimpleNamespace())
    if another:
        with pytest.raises(ApiV2Error) as refused:
            routes._reevaluate(request, here, WHOLE)
        assert refused.value.code == "evaluation_files_changed" and not store.job_entry(here, WHOLE).get("evaluations")
        return
    report = routes._reevaluate(request, here, WHOLE)
    assert report[model_binding.EVALUATED] == model_files.fingerprint(root)


def test_no_candidate_zero_after_a_role_change(two, monkeypatch):
    from backend.api.v2 import classification_assessment
    _, _, here = two("classification")
    state = store.read_state(here)
    state.update(normal_label="NG")
    state["jobs"]["search"] = dict(kind="search", candidates=[dict(jobId=WHOLE, validation=dict(missed=0))])
    monkeypatch.setattr(classification_assessment, "read", lambda *_a, **_kw: None)
    record = designation.classification_training(here, state, WHOLE, state["jobs"][WHOLE])
    assert record["validationMissed"] is None


@pytest.mark.usefixtures("opened_release")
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


@pytest.mark.usefixtures("opened_release")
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
    assert not any(preview.get(k) for k in ("candidate", "candidateTraining", "candidateTest", "candidatePhotos"))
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


@pytest.mark.usefixtures("opened_release")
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
            assert answer["verdict"] == "재검" and "timeout" not in answer["reasons"]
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


def test_an_inventory_is_not_a_change(prepared):
    from backend.tests.test_evaluation_orientation_2026_12_22 import model_from_before, started
    from backend.api.v2 import listed_files
    from backend.tests.test_v2_evaluation_charts import MODEL as name

    api, project, base = prepared
    model_from_before(project)
    started(project)
    path = f"{base}/models/{name}"
    result = api.get(path + "/results").raise_for_status().json()
    assert result["evaluationFiles"]["status"] == "noted" and not result.get("evaluationRequired")
    api.get(base + "/models").raise_for_status()
    listed_files._reader.submit(lambda: None).result(timeout=10)
    listed, = api.get(base + "/models").raise_for_status().json()["items"]
    assert not listed.get("evaluationRequired") and listed["metrics"]["test"]["correct"] == result["correct"]
    assert not api.get(path + "/designation-preview").raise_for_status().json()["reasonRequired"]
    assert designation.operating_criterion(project, store.read_state(project), name)["rule"] == "held"


@pytest.mark.parametrize("carried", [True, False])
def test_new_training_with_a_recorded_miss_is_current(site, carried):
    from backend.api.v2 import model_manifests
    place = site(OLD)
    place.train()
    state = place.state()
    pid, row = next((k, v) for k, v in state["photos"].items() if v.get("label") == OLD)
    row.update(label=SCRATCH, split="test", recordedMiss=dict(count=1, reason="removed" if carried else "good",
               **(dict(carried=True) if carried else dict(present=dict(label=OLD)))))
    digest = model_manifests.freeze(place.project, state, {})
    with store.transaction(place.project) as live:
        live["jobs"][CLASSIFIER]["manifestDigest"] = digest
        if carried:
            live["photos"].pop(pid)
    now = place.state()
    assert not model_manifests.inputs_changed(now, now["jobs"][CLASSIFIER])
    with store.transaction(place.project) as live:
        live["photos"][pid] = dict(row, label=SCRATCH)
    now = place.state()
    assert model_manifests.inputs_changed(now, now["jobs"][CLASSIFIER])


def test_new_evaluation_expires_only_when_its_own_inputs_change(site, monkeypatch):
    from backend.engine.getitune_runtime import Classifier
    from backend.api.v2 import listed_files
    place = site(OLD)
    place.train()
    model = place.base + "/models/" + CLASSIFIER
    monkeypatch.setattr(Classifier, "predict", lambda *_: (OLD, .99))
    with store.transaction(place.project) as state:
        pid = next(k for k, row in state["photos"].items() if row["label"] == SCRATCH)
        state["photos"][pid]["label"] = OLD
    result = lambda: place.api.get(model + "/results").raise_for_status().json()
    assert result()["evaluationRequired"]["status"] == "inputs"
    fresh = place.api.post(model + "/evaluations").raise_for_status().json()
    assert not fresh["partial"]
    from backend.api.v2 import model_manifests
    snapshot = place.state()
    model_manifests.compare_inputs(place.project, snapshot)
    with monkeypatch.context() as patch:
        patch.setattr(model_manifests, "read", lambda *_: pytest.fail("unchanged inputs read again"))
        model_manifests.compare_inputs(place.project, snapshot)
    current = result()
    assert not current.get("evaluationRequired")
    assert current["currentEvaluation"]["id"] == fresh["id"]
    from backend.assistant.runtime import evaluation_summary
    from backend.tests.test_every_page_answers_as_the_doors_2026_12_26 import report
    assert not evaluation_summary(current).get("reevaluationRequired")
    assert "현재 기준으로 다시 평가" in report(place)
    assert not place.api.get(model + "/routing-forecast").raise_for_status().json().get("evaluationOrientation")
    assert not place.api.get(model + "/evaluation-charts").raise_for_status().json().get("evaluationOrientation")
    place.api.get(place.base + "/models").raise_for_status()
    listed_files._reader.submit(lambda: None).result(timeout=10)
    item, = place.api.get(place.base + "/models").raise_for_status().json()["items"]
    assert item["currentEvaluation"]["id"] == fresh["id"] and not item.get("evaluationRequired")
    home = place.api.get("/api/v2/home").raise_for_status().json()["items"]
    assert next(row for row in home if row["projectId"] == place.project["id"])["currentEvaluation"]["id"] == fresh["id"]
    preview = place.api.get(model + "/designation-preview").raise_for_status().json()
    assert not preview.get("candidateReevaluation") and preview["passCriterion"]["rule"] == "held"
    with store.transaction(place.project) as state:
        state["photos"][pid]["sha256"] = "0" * 64
    assert not result().get("currentEvaluation") and result()["evaluationRequired"]["status"] == "inputs"


def test_waiting_for_a_read_is_not_a_change(site, monkeypatch):
    from backend.api.v2 import listed_files
    place = site(OLD)
    place.train()
    monkeypatch.setattr(model_files, "kept_digest", lambda *_: None)
    monkeypatch.setattr(listed_files, "_earlier", lambda *_: False)
    ready = threading.Event()
    blocked = listed_files._reader.submit(ready.wait, 20)
    def read():
        return place.api.get(place.base + "/models").raise_for_status().json()["items"][0]
    try:
        pending = read()["evaluationRequired"]
        assert pending["checking"] and not pending["canReevaluate"]
    finally:
        ready.set()
        blocked.result(timeout=10)
    listed_files._reader.submit(lambda: None).result(timeout=10)
    assert not read().get("evaluationRequired")


@pytest.mark.usefixtures("opened_release")
def test_a_page_cannot_occupy_either_line(product, monkeypatch):
    from backend.tests.test_weak_model_no_pass_2026_12_25 import GOOD, RAISED
    place, other = product("detection", GOOD), product("detection", GOOD)
    key = line_key(place.api, place.base, "검사")
    second = line_key(other.api, other.base, "검사")
    with store.transaction(place.project) as state:
        state["review_threshold"] = RAISED
    started, release = threading.Event(), threading.Event()
    evaluate = Detector.evaluate

    def waiting(self, cutoff):
        started.set()
        assert release.wait(20)
        return evaluate(self, cutoff)

    defect = (store.v2_dir(place.project) / "eval" / "0.png").read_bytes()
    monkeypatch.setattr(Detector, "evaluate", waiting)
    with ThreadPoolExecutor(2) as pool:
        page = pool.submit(place.api.get, place.model + "/results")
        try:
            assert started.wait(10)
            def ask(who, token, photo):
                return infer(who.api, who.base, token, photo, timeoutSeconds=1.).raise_for_status().json()
            rejected = ask(place, key, defect)
            assert rejected["verdict"] == "불합격", rejected.get("reasons")
            held = ask(place, key, place.photo())
            assert held["verdict"] == "재검" and "timeout" not in held["reasons"]
            assert ask(other, second, defect)["verdict"] == "불합격"
        finally:
            release.set()
        page.result(timeout=15).raise_for_status()


@pytest.mark.usefixtures("opened_release")
def test_a_missing_photo_keeps_the_reject_on_the_line(product, monkeypatch):
    from backend.tests.test_weak_model_no_pass_2026_12_25 import GOOD, RAISED
    place = product("detection", GOOD)
    key = line_key(place.api, place.base, "검사")
    with store.transaction(place.project) as state:
        state["review_threshold"] = RAISED
    calls = []

    def missing(self, cutoff):
        calls.append(cutoff)
        raise training_files.MissingPicture("검증 사진을 찾지 못했습니다.")

    monkeypatch.setattr(Detector, "evaluate", missing)
    photo = (store.v2_dir(place.project) / "eval" / "0.png").read_bytes()
    for _ in range(2):
        answer = infer(place.api, place.base, key, photo, timeoutSeconds=1.).raise_for_status().json()
        assert answer["verdict"] == "불합격", answer["reasons"]
    assert calls == [RAISED]


def test_name_the_changed_labels(site):
    place = site(OLD)
    place.train()
    with store.transaction(place.project) as state:
        for row in [p for p in state["photos"].values() if p["label"] == SCRATCH][:3]:
            row["label"] = OLD
    result = place.api.get(place.base + "/models/" + CLASSIFIER + "/results").raise_for_status().json()
    change = result["evaluationRequired"]
    assert change["change"] == "labels" and change["photos"] == 3


def test_two_label_saves_do_not_parse_the_same_manifest(site, monkeypatch):
    from backend.api.v2 import model_manifests
    place = site(OLD)
    place.train()
    calls, read = [], model_manifests.read
    def count(project, digest):
        calls.append(digest)
        return read(project, digest)
    monkeypatch.setattr(model_manifests, "read", count)
    now = place.state()
    model_manifests.compare_inputs(place.project, now)
    model_manifests.compare_inputs(place.project, now)
    assert len(calls) <= 1


def test_a_get_of_known_detector_counts_never_edits_the_job(two, monkeypatch):
    api, base, project = two("detection")
    root = Path(project["models_dir"]) / WHOLE
    measured = json.loads((root / "detection_evaluation.json").read_bytes())
    measured.update(confidenceThreshold=.7, evaluatedAt="2026-12-29T01:00:00+00:00")
    monkeypatch.setattr(Detector, "evaluate", lambda self, cutoff: dict(measured, measuredWith=self.identity()))
    with store.transaction(project) as state:
        state["review_threshold"] = .7
    Detector(project, WHOLE).saved_evaluation(.7)
    before = store.job_entry(project, WHOLE)
    result = api.get(f"{base}/models/{WHOLE}/results").raise_for_status().json()
    assert result["confidenceThreshold"] == .7
    assert before == store.job_entry(project, WHOLE)


def test_a_new_test_counts_at_the_present_cutoff(site):
    from backend.api.v2 import listed_files, model_manifests, evaluation_orientation
    from backend.tests.test_every_page_answers_as_the_doors_2026_12_26 import report
    place = site(OLD)
    with store.transaction(place.project) as state:
        state["review_threshold"] = 1.
    place.train()
    model = place.base + "/models/" + CLASSIFIER
    with store.transaction(place.project) as state:
        state.update(review_threshold=.8, missRateTarget=.02)
        next(p for p in state["photos"].values() if p["label"] == OLD)["label"] = SCRATCH
    fresh = place.api.post(model + "/evaluations").raise_for_status().json()
    frozen = model_manifests.read(place.project, fresh["manifestDigest"])["state"]
    assert frozen["review_threshold"] == .8 and frozen["missRateTarget"] == .02
    assert fresh["metrics"]["missed"] == 1 and fresh["passThreshold"] == .8

    def pages():
        result = place.api.get(model + "/results").raise_for_status().json()
        place.api.get(place.base + "/models").raise_for_status()
        listed_files._reader.submit(lambda: None).result(timeout=10)
        item, = place.api.get(place.base + "/models").raise_for_status().json()["items"]
        home = place.api.get("/api/v2/home").raise_for_status().json()["items"]
        return result, item, next(row for row in home if row["projectId"] == place.project["id"])
    for row in pages():
        assert row["currentEvaluation"]["metrics"]["missed"] == 1
    preview = lambda: place.api.get(model + "/designation-preview").raise_for_status().json()
    assert preview()["candidate"]["missed"] == 1
    assert "현재 기준으로 다시 평가" in report(place)
    with store.transaction(place.project) as state:
        state["review_threshold"] = 1.
    result, item, home = pages()
    assert all(not row.get("currentEvaluation") for row in (result, item, home))
    for reason in (item["evaluationRequired"], result["evaluationRequired"], preview()["candidateReevaluation"]):
        assert reason["change"] == "criterion" and reason["canReevaluate"]
        assert evaluation_orientation.sentence(reason) == "다시 평가한 뒤 판정 기준이 바뀌었습니다."
    assert "다시 평가한 뒤 판정 기준이 바뀌었습니다." in report(place)
    second = place.api.post(model + "/evaluations").raise_for_status().json()
    assert second["metrics"]["missed"] == 0
    with store.transaction(place.project) as state:
        state["missRateTarget"] = .01
    assert pages()[0]["evaluationRequired"]["change"] == "criterion"


@pytest.mark.parametrize("hidden", [False, True])
def test_a_retest_keeps_the_use_card_and_the_validation_warning(site, hidden):
    from backend.api.v2 import listed_files
    place = site(OLD)
    place.train()
    model = place.base + "/models/" + CLASSIFIER
    if hidden:
        with store.transaction(place.project) as state:
            store.add_job(state, "selection", "search", last_state="done",
                          candidates=[dict(jobId=CLASSIFIER, validation=dict(missed=1))])
    else:
        with store.transaction(place.project) as state:
            # The six photos that the model called good are now all known defects.
            for p in state["photos"].values():
                if p["label"] == OLD:
                    p["label"] = SCRATCH
                elif p["label"] != SCRATCH:
                    p["label"] = OLD
    fresh = place.api.post(model + "/evaluations").raise_for_status().json()
    assert not fresh["partial"]
    forecast = place.api.get(model + "/routing-forecast").raise_for_status().json()
    place.api.get(place.base + "/models").raise_for_status()   # the list has the files read behind its answer
    listed_files._reader.submit(lambda: None).result(timeout=30)
    item, = place.api.get(place.base + "/models").raise_for_status().json()["items"]
    assert forecast.get("modelUse") and item.get("modelUse") == forecast["modelUse"]
    preview = place.api.get(model + "/designation-preview").raise_for_status().json()
    assert not preview.get("candidateTraining") and preview["reasonRequired"]
    if hidden:
        assert fresh["metrics"]["missed"] == 0
        assert preview["warning"] == "missed_defects"
    else:
        assert fresh["metrics"]["missed"] == 6 and item["modelUse"]["code"] == "not_usable"
        assert item["modelUse"]["missed"] == 6


def test_sixty_trainings_keep_no_mask_in_the_memory_and_read_each_record_once(tmp_path, monkeypatch):
    from backend.api.v2 import input_index, model_manifests as manifests

    mask = "A" * 10240
    project = dict(project_dir=str(tmp_path), task="segmentation")
    entries = []
    for i in range(60):
        data = manifests.encoded(dict(task="segmentation", options=dict(number=i), state=dict(photos={"p": dict(
            split="test", sha256="id", maskPng=mask, labelmeShapes=[{"text": mask}], reviewed=True)})))
        entries.append(manifests.digest_bytes(data))
        folder = manifests.directory(project, entries[-1])
        folder.mkdir(parents=True)
        (folder / "manifest.json").write_bytes(data)
    reads, read = [], manifests.read
    monkeypatch.setattr(manifests, "read", lambda project, digest: reads.append(digest) or read(project, digest))
    for _ in range(2):
        groups = [manifests._projection(project, key) for key in entries]
    assert reads == entries
    assert mask not in repr(groups[0].row(0))
    assert mask not in repr(manifests._compared_rows(read(project, entries[0])["state"]["photos"]))
    assert all((manifests.directory(project, key) / input_index.NAME).stat().st_size < 4096 for key in entries)
    monkeypatch.setattr(input_index, "_CHECKED", 2)
    monkeypatch.setattr(input_index, "_checked", type(input_index._checked)())
    for key in entries[:3]:
        manifests._projection(project, key)
    assert len(input_index._checked) == 2 and len(reads) == len(entries)


def test_forecast_counts_saved_verdicts_after_a_correction_and_a_retest(site):
    place = site(OLD)
    place.train()
    model = place.base + "/models/" + CLASSIFIER
    forecast = lambda: place.api.get(model + "/routing-forecast").raise_for_status().json()
    before = forecast()["evaluation"]
    with store.transaction(place.project) as state:
        next(p for p in state["photos"].values() if p["label"] == OLD)["label"] = SCRATCH
    assert forecast()["evaluation"]["photos"] == before["photos"]
    fresh = place.api.post(model + "/evaluations").raise_for_status().json()
    now = forecast()
    assert now["held"]
    calls = [p["verdict"] for p in fresh["metrics"]["photos"]]
    for key, verdict in (("rejected", "NG"), ("review", "REVIEW"), ("passed", "OK")):
        assert now["evaluation"][key] == calls.count(verdict)
    with store.transaction(place.project) as state:
        state["review_threshold"] = .77
    assert not forecast().get("evaluation")


def test_projection_uses_every_picture_key_of_the_miss_record(tmp_path, monkeypatch):
    from types import SimpleNamespace
    from backend.api.v2 import model_manifests, missed_evidence

    monkeypatch.setattr(missed_evidence, "PICTURE_KEYS", (*missed_evidence.PICTURE_KEYS, ("extraHash", "extra:")))
    row = dict(split="test", sha256="sha", extraHash="digest")
    monkeypatch.setattr(model_manifests, "read", lambda *_: dict(task="detection", state=dict(photos=dict(photo=row))))
    record = missed_evidence.Evidence()
    record.names["extra:digest"] = "root"
    record.records["root"] = SimpleNamespace(active=True)
    cohort = model_manifests._projection(dict(project_dir=str(tmp_path)), "1" * 64)
    assert record.of("photo", cohort.identity(cohort.tables["tested"][0])) is record.records["root"]


def test_no_training_cutoff_counts_a_defect_called_good_without_showing_a_pass_line(site):
    from backend.tests.test_every_page_answers_as_the_doors_2026_12_26 import CRACK, GOOD, evaluated

    place = site(GOOD)
    place.train(missed=CRACK, passGate=dict(normalClass=GOOD, cutoff=None))
    report = evaluated(place)
    assert report["metrics"]["missed"] == 2
    assert sum(row["missed"] for row in report["metrics"]["photos"]) == 2
    assert report.get("passThreshold") is None


def test_comparison_uses_the_same_label_key_for_names_and_spatial_marks():
    import unicodedata
    from backend.api.v2 import model_manifests as manifests

    def photo(name):
        return dict(label=name, boxes=[dict(cls=name, x=10)], maskClasses=[name],
                    labelmeShapes=[dict(label=name, points=[[1, 3]])], defectPixels={name: 10})

    before, after = photo("긁힘-A"), photo(unicodedata.normalize("NFD", "긁힘-a"))
    assert manifests.truth(before) == manifests.truth(after)
    assert manifests._marks(before) == manifests._marks(after)
    assert manifests._compared_rows({"p": before}) == manifests._compared_rows({"p": after})
    assert manifests._compared_rows({"p": before}) != manifests._compared_rows({"p": photo("깨짐")})


def test_spelling_alone_does_not_expire_a_test_frozen_with_original_names(site):
    import unicodedata
    from backend.tests.test_every_page_answers_as_the_doors_2026_12_26 import CRACK, evaluated, model

    place = site(OLD)
    place.train()
    measurement = evaluated(place)
    with store.transaction(place.project) as state:
        row = next(p for p in state["photos"].values() if p["label"] == CRACK)
        row["label"] = unicodedata.normalize("NFD", CRACK)
    result = place.api.get(model(place) + "/results").raise_for_status().json()
    assert result["currentEvaluation"]["id"] == measurement["id"]


def test_rotated_pass_is_unavailable_even_with_a_new_defect(project, monkeypatch):
    from backend.api.v2 import stored_results

    monkeypatch.setattr(stored_results, "described", lambda *_: dict(recipe="rfdetr_nano_obb", classes=["scratch"]))
    monkeypatch.setattr(model_binding, "other_files", lambda *_: False)
    monkeypatch.setattr(field_evidence, "apply", lambda project, model_id, state, facts: facts)
    answer = localization_gate.policy(project, MODEL, dict(photoLabels=["new"]), {})
    assert answer["reviewAllNormal"] and answer["reason"] == "rotated_pass_not_offered"
