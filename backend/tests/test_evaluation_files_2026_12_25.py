"""An evaluation counts only for the model files that it measured (R196).

The one question is ``model_binding.evaluation_files``. Its answer rests on a record that is written when a training is
taken into the model's record. The evaluation itself names its files where the engine wrote them beside it
(``model_files.measuring``); otherwise the server notes the files of that moment.
"""
import hashlib
import json
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from backend.api.v2 import designation, evaluation_orientation, inspection, model_binding, routes, store
from backend.api.v2.errors import ApiV2Error
from backend.engine import model_files
from backend.tests.evaluation_record import with_measured_files
from backend.tests.test_api_v2 import create, imported, server  # noqa: F401
from backend.tests.test_crosscheck_explain_2026_12_20 import project_of
from backend.tests.test_getitune_journey import ENGINE, live_daemon
from backend.tests.learnable_photos import SMALL_RECIPE, imported_learnable
from backend.tests.test_model_identity_after_a_move_2026_12_24 import opened
from backend.tests.test_evaluation_orientation_2026_12_22 import model_from_before, prepared  # noqa: F401
from backend.tests.test_v2_evaluation_charts import MODEL, seeded  # noqa: F401

NAME = "job_" + "e" * 32
FINISHED = "2026-12-20T03:00:00+00:00"
WEIGHTS = dict(classification="classifier.onnx", anomaly="patchcore.onnx", detection="detector.onnx",
               segmentation="segmenter.onnx")


def folder(project, task, content=b"weights"):
    root = Path(project["models_dir"]) / NAME
    root.mkdir(parents=True, exist_ok=True)
    (root / WEIGHTS[task]).write_bytes(content)
    (root / "model_meta.json").write_text("{}")
    return root


@pytest.fixture
def trained(server, monkeypatch):  # noqa: F811
    """A worker ready to publish its terminal state. No page has to look at the job."""
    app, api = server

    def make(task):
        pid = create(api, task=task)
        project = project_of(app, pid)
        with store.transaction(project) as state:
            store.add_job(state, NAME, "training", last_state="running", validationOnly=True)
        monkeypatch.setattr(routes, "_training_view", lambda *_: dict(
            id=NAME, projectId=pid, kind="training", state="done", stage="done", engineStage="completed"))
        monkeypatch.setattr(routes, "_job_times", lambda *_: dict(
            createdAt=FINISHED, startedAt=FINISHED, finishedAt=FINISHED, elapsedSeconds=None))

        def finish():
            assert routes.record_training(inspection.project_request(app, project), project, NAME)
            return store.job_entry(project, NAME)
        return project, finish
    return make


def answer(project, entry=None):
    return model_binding.evaluation_files(project, NAME, entry or store.job_entry(project, NAME))


def test_reading_progress_does_not_note_the_files(trained, server):  # noqa: F811
    project, finish = trained("classification")
    root = folder(project, "classification")
    server[1].get(f"/api/v2/projects/{project['id']}/jobs/{NAME}").raise_for_status()
    assert model_binding.NOTED not in store.job_entry(project, NAME)
    (root / WEIGHTS["classification"]).write_bytes(b"final weights")
    assert finish()[model_binding.NOTED]["files"] == model_files.digests(root)


def finished_without_a_page(project, job):
    deadline = time.monotonic() + 600
    while (entry := store.job_entry(project, job)).get("last_state") not in ("done", "failed", "stopped"):
        assert time.monotonic() < deadline
        time.sleep(.1)
    assert entry["last_state"] == "done"
    return entry


def test_earlier_engine_publishes_its_evaluation_without_a_page(server):  # noqa: F811
    app, api = server
    pid = create(api)
    imported(api, pid, per_label=6)
    project = project_of(app, pid)
    job = api.post(f"/api/v2/projects/{pid}/training", json={"speed": "fast"}).raise_for_status().json()["id"]
    entry = finished_without_a_page(project, job)
    root = Path(project["models_dir"]) / job
    assert entry[model_binding.NOTED]["files"] == model_files.digests(root)
    assert entry["evaluation"][evaluation_orientation.READ] is True
    assert model_binding.evaluation_files(project, job, entry).same is True


@pytest.mark.skipif(not ENGINE or not Path(ENGINE).is_file(), reason="isolated product engine required")
def test_training_publishes_all_evidence_without_a_progress_or_results_page(tmp_path):
    from backend.engine.getitune_runtime import Classifier

    with live_daemon(tmp_path) as start:
        api, _ = start()
        pid = create(api)
        imported_learnable(api, pid)
        project = opened(tmp_path, pid)
        job = api.post(f"/api/v2/projects/{pid}/training", json={"speed": "fast", "advanced": SMALL_RECIPE}).json()["id"]
        entry = finished_without_a_page(project, job)
        root = Path(project["models_dir"]) / job
        assert (root / "validation_scores.json").is_file() and Classifier.scores_read_upright(root)
        assert entry[model_binding.NOTED]["files"] == model_files.digests(root)
        assert entry["evaluation"][evaluation_orientation.READ] is True
        measured = entry["evaluation"][model_binding.EVALUATED]
        assert measured and measured == model_files.fingerprint(root)


@pytest.mark.parametrize("task", WEIGHTS)
def test_the_worker_notes_the_files_at_completion(trained, task):
    project, finish = trained(task)
    root = folder(project, task)
    noted = finish()[model_binding.NOTED]
    assert noted["origin"] == "training" and noted["finishedAt"] == FINISHED < noted["at"]
    assert set(noted["files"]) == {WEIGHTS[task], "model_meta.json"}
    assert answer(project) == (True, "training", noted["at"])
    (root / WEIGHTS[task]).write_bytes(b"other bytes, same name")
    assert answer(project).same is False
    # A second delivery of the completion event never writes over the record.
    with store.edit_job(project, NAME) as entry:
        entry["last_state"] = "running"
    assert finish()[model_binding.NOTED] == noted
    (root / WEIGHTS[task]).write_bytes(b"weights")
    assert answer(project).same is True


@pytest.mark.parametrize("task", WEIGHTS)
def test_an_evaluation_names_its_own_files_even_when_they_changed_before_the_first_look(trained, task):
    project, finish = trained(task)
    root = folder(project, task)
    measured = measure(root)
    (root / WEIGHTS[task]).write_bytes(b"changed overnight, before anybody opened the page")
    noted = finish()[model_binding.NOTED]
    assert noted["origin"] == "evaluation"
    assert noted["files"][WEIGHTS[task]] == measured[WEIGHTS[task]] != model_files.digests(root)[WEIGHTS[task]]
    assert answer(project).same is False
    (root / WEIGHTS[task]).write_bytes(b"weights")
    assert answer(project)[:2] == (True, "evaluation")


def test_a_training_without_readable_files_has_no_record(trained):
    project, finish = trained("detection")
    assert model_binding.NOTED not in finish()
    folder(project, "detection")
    assert answer(project) == (None, None, None)


def test_an_evaluation_added_later_is_no_change_and_is_noted_from_then_on(trained):
    """An older kind of candidate gets its stored evaluation on first use (``model_binding._finish``)."""
    project, finish = trained("anomaly")
    root = folder(project, "anomaly")
    finish()
    measure(root, evidence="anomaly-results.json")
    assert answer(project).same is True
    (root / "anomaly-results.json").write_text('[{"split": "val"}]')
    assert answer(project).same is False


def test_other_files_in_the_folder_are_a_change(trained):
    project, finish = trained("segmentation")
    root = folder(project, "segmentation")
    finish()
    (root / "enhancer.onnx").write_bytes(b"one more")
    assert answer(project).same is False


@pytest.mark.parametrize("own,same", [("present", True), ("0" * 64, False), (None, None)])
def test_what_the_evaluation_of_a_classifier_says_itself_comes_first(trained, own, same):
    project, finish = trained("classification")
    root = folder(project, "classification")
    entry = finish()
    own = model_files.fingerprint(root) if own == "present" else own
    entry["evaluation"] = dict(modelFiles=own, evaluatedAt=FINISHED)
    assert answer(project, entry) == (same, "evaluation" if own else None, FINISHED if own else None)


@pytest.mark.parametrize("change", [None, "before", "during"])
def test_an_evaluation_of_the_earlier_engine_rests_on_the_record_of_its_training(
        server, trained, monkeypatch, tmp_path, change):  # noqa: F811
    """That engine opens its files by itself and may hand back a result that it kept."""
    from backend.api import routes_evaluation
    from backend.engine import getitune_runtime

    project, finish = trained("classification")
    root = folder(project, "classification")
    noted = finish()[model_binding.NOTED]
    with store.edit_job(project, NAME) as entry:
        entry["frozenSource"] = str(tmp_path)

    def other_bytes():
        (root / WEIGHTS["classification"]).write_bytes(b"other bytes, same name")

    def evaluated(**_):
        if change == "during":
            other_bytes()
        return dict(metrics=dict(evaluated_split="test"), evaluated_at=FINISHED, test_predictions=[])

    monkeypatch.setattr(getitune_runtime, "classifier", lambda *_: None)
    monkeypatch.setattr(routes_evaluation, "run_or_load_evaluation", evaluated)
    if change == "before":
        other_bytes()
    if change == "during":
        from backend.api.v2.errors import ApiV2Error
        with pytest.raises(ApiV2Error, match="평가 중"):
            routes._evaluate(SimpleNamespace(app=server[0]), project, NAME)
        assert "evaluation" not in store.job_entry(project, NAME)
        return
    routes._evaluate(SimpleNamespace(app=server[0]), project, NAME)
    assert answer(project) == ((None, None, None) if change else (True, "training", noted["at"]))
    other_bytes()
    assert not answer(project).same


# ---------------------------------------------------------------- what an evaluation writes beside itself

def measure(root, change=None, evidence="patch-results.json", adds=False):
    with model_files.measuring(root, evidence, adds=adds) as written:
        if change:
            change()
        (root / evidence).write_text("[]")
        written()
    return model_files.measured(root)


def test_the_receipt_of_a_finished_training_changes_no_file_that_was_measured(tmp_path):
    """The engine writes the origin of the training before its evaluation. The end of the training repeats it."""
    from backend.api.routes_training import JobRecord, _write_job_receipt
    from backend.engine.training_provenance import persist_model_binding

    (tmp_path / "segmenter.onnx").write_bytes(b"weights")
    (tmp_path / "model_meta.json").write_text('{"classes": ["배경", "긁힘"]}', encoding="utf-8")
    origin = dict(dataset_version_id="v1", version_dir=str(tmp_path / "version"))
    persist_model_binding(tmp_path, origin)
    measure(tmp_path, evidence="segmentation-results.json")
    _write_job_receipt(JobRecord("job", "segmentation", "fast", str(tmp_path), str(tmp_path), "completed",
                                 dataset_binding=origin))
    assert json.loads((tmp_path / "model_meta.json").read_text(encoding="utf-8"))["training_provenance"] == origin
    assert model_files.agree(model_files.measured(tmp_path), model_files.digests(tmp_path))


def test_the_files_are_final_when_the_worker_reports_the_end(tmp_path, monkeypatch):
    """From that report on the server notes the files, also while the worker still writes its receipt."""
    import signal

    from backend.engine import getitune_adapter, local_training_worker, training_provenance, training_status

    root = tmp_path / "run"
    root.mkdir()

    def train(*_):
        (root / "classifier.onnx").write_bytes(b"weights")
        (root / "model_meta.json").write_text("{}")
        return dict(status="completed")

    monkeypatch.setattr(signal, "signal", lambda *_: None)  # the worker installs handlers meant for its own process
    monkeypatch.setattr(getitune_adapter, "train", train)
    monkeypatch.setattr(training_provenance, "validate_training_binding", lambda *_: None)
    update, reported = training_status._StatusWriter.update, []

    def report(writer, **changes):
        if changes.get("status") == "completed":
            reported.append(model_files.digests(root))
        return update(writer, **changes)

    monkeypatch.setattr(training_status._StatusWriter, "update", report)
    spec = dict(protocol_version=1, output_dir=str(root), job_id="job_end", task="classification", preset="fast",
                dataset_path=str(tmp_path), lease_path=str(tmp_path / "leases.sqlite3"), lease_owner="test",
                config_overrides=dict(engine="getitune"), dataset_binding=dict(dataset_version_id="v1"))
    (root / "basic_spec.json").write_text(json.dumps(spec), encoding="utf-8")
    assert local_training_worker.execute_basic(root / "basic_spec.json")["status"] == "completed"
    assert json.loads((root / "model_meta.json").read_text())["training_provenance"] == dict(dataset_version_id="v1")
    assert (root / "job_receipt.json").is_file() and reported == [model_files.digests(root)]


def test_a_change_during_the_evaluation_names_no_file(tmp_path):
    weights = tmp_path / "patch.onnx"
    weights.write_bytes(b"one")
    assert measure(tmp_path, lambda: weights.write_bytes(b"two!")) == {}
    # The rows that were measured then stay in the result, so a later addition names no file either.
    assert measure(tmp_path, adds=True) == {}
    assert set(measure(tmp_path)) == {"patch.onnx"}, "a whole new result has none of them"


def test_an_addition_to_an_evaluation_of_other_files_names_no_file(tmp_path):
    weights = tmp_path / "patch.onnx"
    weights.write_bytes(b"one")
    assert set(measure(tmp_path)) == {"patch.onnx"}
    weights.write_bytes(b"two!")
    assert measure(tmp_path, adds=True) == {}


def test_an_evaluation_that_was_stopped_leaves_the_record_as_it_was(tmp_path):
    (tmp_path / "patch.onnx").write_bytes(b"one")
    with model_files.measuring(tmp_path, "patch-results.json"):
        pass
    assert model_files.measured(tmp_path) is None
    kept = measure(tmp_path)
    with model_files.measuring(tmp_path, "patch-results.json"):
        (tmp_path / "patch.onnx").write_bytes(b"two!")
    assert model_files.measured(tmp_path) == kept


@pytest.mark.parametrize("content", ["", "[]", '{"files": 3}', "{}"])
def test_a_damaged_record_beside_the_evaluation_names_no_file(tmp_path, content):
    (tmp_path / "patch.onnx").write_bytes(b"one")
    (tmp_path / model_files.MEASURED).write_text(content)
    assert model_files.measured(tmp_path) == {}
    assert not model_files.agree(model_files.measured(tmp_path), model_files.digests(tmp_path))


def test_a_link_in_the_place_of_the_record_is_not_followed(tmp_path):
    (tmp_path / "elsewhere.json").write_text(json.dumps(dict(files={"patch.onnx": "0"})))
    (tmp_path / model_files.MEASURED).symlink_to(tmp_path / "elsewhere.json")
    assert model_files.measured(tmp_path) == {}


# ---------------------------------------------------------------- models from before this version

def starts(project):
    """What a start of the server and every opening or restore of a project do."""
    designation.reconcile_pass_policy(project)
    return store.job_entry(project, NAME).get(model_binding.NOTED)


@pytest.fixture
def before(server):  # noqa: F811
    """The data of an earlier version: a finished model and no word about the files of its evaluation."""
    app, api = server

    def make(task="detection", operating=False, **entry):
        project = project_of(app, create(api, task=task))
        root = folder(project, task)
        with store.transaction(project) as state:
            state.pop(model_binding.NOTED_ONCE, None)
            store.add_job(state, NAME, "training", **{"last_state": "done", **entry})
            if operating:
                state["activeModelId"] = NAME
                model_binding.record(state, NAME, model_binding.identity(project, NAME), "designation")
        return project, root
    return make


@pytest.mark.parametrize("task", WEIGHTS)
def test_the_first_start_notes_the_files_once(before, task):
    project, root = before(task)
    noted = starts(project)
    assert noted["origin"] == "upgrade" and "finishedAt" not in noted
    assert store.metadata(project)[0][model_binding.NOTED_ONCE] == noted["at"]
    assert answer(project) == (True, "upgrade", noted["at"])
    (root / WEIGHTS[task]).write_bytes(b"changed after the first start")
    assert starts(project) == noted and answer(project)[:2] == (False, "upgrade")


def test_a_note_that_was_taken_away_is_not_written_again(before):
    project, _ = before()
    starts(project)
    with store.edit_job(project, NAME) as entry:
        del entry[model_binding.NOTED]
    assert starts(project) is None and answer(project).same is None


def test_a_model_without_a_record_after_the_first_start_stays_without_one(before):
    """A new project has the marker from the beginning, and so has the data of this version that is restored."""
    project, _ = before()
    with store.transaction(project) as state:
        state[model_binding.NOTED_ONCE] = FINISHED
    assert starts(project) is None and answer(project).same is None


def test_a_new_project_has_no_model_from_before(server):  # noqa: F811
    app, api = server
    project = project_of(app, create(api, task="detection"))
    assert store.metadata(project)[0][model_binding.NOTED_ONCE]
    folder(project, "detection")
    with store.transaction(project) as state:
        store.add_job(state, NAME, "training", last_state="done")
    assert starts(project) is None


def test_data_of_an_earlier_version_that_is_restored_has_its_first_start_then(before):
    """The marker is a part of the data, so older data comes back without it."""
    project, root = before()
    older = store.read_state(project)
    first = starts(project)
    (root / "detector.onnx").write_bytes(b"trained again by the earlier version")
    store.write_state(project, dict(older, stateRevision=store.metadata(project)[0].get("stateRevision")))
    again = starts(project)
    assert again["origin"] == "upgrade" and again["files"] != first["files"] and answer(project).same is True


@pytest.mark.parametrize("moment", ["before the first start", "after it"])
def test_the_operating_model_is_noted_with_the_files_of_its_designation(before, moment):
    project, root = before(operating=True)
    designated = store.metadata(project)[0][model_binding.KEY]["files"]
    if moment == "after it":
        starts(project)
    (root / "detector.onnx").write_bytes(b"swapped behind the back of the server")
    assert starts(project)["files"] == designated and answer(project)[:2] == (False, "upgrade")
    with pytest.raises(model_binding.Changed):
        model_binding.load(project, NAME)


@pytest.mark.parametrize("entry", [
    dict(evaluatedFiles=dict(files={"detector.onnx": "0"}, origin="training", at=FINISHED)),
    dict(evaluation=dict(modelFiles="0" * 64)),
    dict(last_state="failed"), dict(deletedAt=FINISHED),
])
def test_a_record_that_exists_stays_and_an_unfinished_or_deleted_model_gets_none(before, entry):
    project, _ = before(**entry)
    assert starts(project) == entry.get(model_binding.NOTED)
    assert store.metadata(project)[0][model_binding.NOTED_ONCE]


def test_files_that_cannot_be_read_at_the_first_start_leave_no_note(before):
    project, root = before()
    (root / "detector.onnx").rename(root / "elsewhere")
    (root / "detector.onnx").symlink_to(root / "elsewhere")
    assert starts(project) is None
    (root / "detector.onnx").unlink()
    (root / "elsewhere").rename(root / "detector.onnx")
    assert starts(project) is None and answer(project).same is None


# ---------------------------------------------------------------- the designation, the evaluation page and the pass

@pytest.fixture
def finished(prepared):  # noqa: F811
    """A classifier whose stored evaluation has no miss, noted as a training of this version notes it. Not in operation."""
    api, project, base = prepared
    model_from_before(project)
    with store.transaction(project) as state:
        state.pop("activeModelId")
        state[model_binding.NOTED_ONCE] = FINISHED
        state["designationHistory"] = []
        state["jobs"][MODEL]["evaluation"]["readUpright"] = True
    root = Path(project["models_dir"]) / MODEL
    scores = (root / "validation_scores.json").read_bytes()
    (root / "validation-scores-upright.json").write_text(json.dumps(dict(sha256=hashlib.sha256(scores).hexdigest())))
    with_measured_files(project, MODEL)
    return api, project, root, f"{base}/models/{MODEL}"


def facts(project):
    return designation.stored_pass_facts(project, dict(store.read_state(project), activeModelId=MODEL), MODEL)


def preview_of(api, path):
    return api.get(path + "/designation-preview").raise_for_status().json()


def forget(project):
    with store.edit_job(project, MODEL) as entry:
        del entry[model_binding.NOTED]


def replace_weights(root, content=b"other bytes, same name"):
    (root / "classifier.onnx").write_bytes(content)


@pytest.fixture(params=["release locks closed", "release locks open"])
def locks(request):
    """No file, line or stored pass is opened by this version. The rule is the same when they are."""
    if request.param.endswith("open"):
        request.getfixturevalue("line_passes")


def test_an_evaluation_of_the_present_files_is_shown_without_a_word_about_files(finished, locks):
    api, project, _, path = finished
    preview = preview_of(api, path)
    assert preview["warning"] is None and not preview["reasonRequired"] and "candidateEvaluationFiles" not in preview
    assert facts(project)["missed"] == 0 and facts(project).files.origin == "training"
    assert "evaluationFiles" not in api.get(path + "/results").json()
    api.put(path + "/active", json={}).raise_for_status()


@pytest.mark.parametrize("record,status,warning,words", [
    ("of other files", "other", "evaluation_other_files", "지금의 모델 파일로 한 것이 아닙니다"),
    ("none", "unrecorded", "evaluation_files_unrecorded", "기록이 없습니다"),
])
def test_a_first_designation_on_an_evaluation_of_unknown_or_other_files_asks_why(finished, locks, record, status, warning, words):
    """The sequence of the review: a stored evaluation, other bytes under the same name, then a first designation."""
    api, project, root, path = finished
    replace_weights(root) if record == "of other files" else forget(project)
    preview = preview_of(api, path)
    assert preview["warning"] == warning and preview["reasonRequired"]
    assert preview["candidateEvaluationFiles"]["status"] == status
    assert preview["candidateEvaluationFiles"]["reevaluatedAt"] is None
    assert facts(project) is None and preview["passCriterion"].get("facts") is None
    assert api.get(path + "/results").json()["evaluationFiles"]["status"] == status
    refused = api.put(path + "/active", json={})
    assert refused.status_code == 422 and refused.json()["details"] == {"warning": warning}
    assert words in refused.json()["message"] and "다시 평가" in refused.json()["message"]
    api.put(path + "/active", json={"reason": "확인한 파일로 바꿈"}).raise_for_status()
    # In operation, the identity of the designation is fine, and still no pass rests on that evaluation.
    model_binding.load(project, MODEL)
    assert facts(project) is None
    assert api.get(path.rsplit("/models/", 1)[0] + "/designations").json()["items"][0]["warning"] == warning


@pytest.mark.parametrize("reason", [None, "운영 확인"])
def test_files_that_change_between_the_dialog_and_the_designation_are_refused(finished, monkeypatch, reason):
    api, project, root, path = finished
    identity = model_binding.identity

    def swapped(*args):
        replace_weights(root)
        return identity(*args)

    monkeypatch.setattr(model_binding, "identity", swapped)
    refused = api.put(path + "/active", json={"reason": reason} if reason else {})
    assert refused.status_code == 409 and refused.json()["code"] == "designation_changed"
    assert store.metadata(project)[0].get("activeModelId") is None


def evaluate_again(api, path, monkeypatch, failed=0):
    """A complete evaluation of the test photos with the files of this moment. ``failed`` photos could not be read."""
    calls = []

    def predict(request, project, model, data, name, **kwargs):
        calls.append(name)
        if len(calls) <= failed:
            raise ApiV2Error(422, "unreadable", "사진을 열 수 없습니다.")
        good = store.read_state(project)["photos"]
        label = next(photo["label"] for photo in good.values() if photo["name"] == name)
        return dict(prediction=label, confidence=.98, verdict="REVIEW" if label == "OK" else "NG",
                    heldModelGood=label == "OK")

    monkeypatch.setattr(routes, "_predict", predict)
    return api.post(path + "/evaluations", json={}).raise_for_status().json()


@pytest.mark.parametrize("record", ["of other files", "none"])
def test_a_complete_evaluation_of_the_present_files_takes_the_warning_away_and_gives_no_facts(
        finished, locks, monkeypatch, record):
    """Only the training's own evaluation opens a pass, so the other step, a new training, is for that."""
    api, project, root, path = finished
    replace_weights(root) if record == "of other files" else forget(project)
    assert not evaluate_again(api, path, monkeypatch)["partial"]
    preview = preview_of(api, path)
    assert preview["warning"] is None and not preview["reasonRequired"]
    assert preview["candidateEvaluationFiles"]["reevaluatedAt"]
    assert preview["passCriterion"].get("facts") is None
    assert facts(project) is None
    result = api.get(path + "/results").raise_for_status().json()
    assert result["evaluationFiles"]["reevaluatedAt"] and result["currentEvaluation"]
    assert not result.get("evaluationRequired")
    forecast = api.get(path + "/routing-forecast").raise_for_status().json()
    assert forecast["held"] and not forecast.get("evaluationOrientation")
    assert (forecast.get("modelUse") or {}).get("action") != "다시 평가하십시오."


def test_a_partial_evaluation_leaves_the_warning(finished, monkeypatch):
    api, project, root, path = finished
    replace_weights(root)
    assert evaluate_again(api, path, monkeypatch, failed=1)["partial"]
    assert preview_of(api, path)["warning"] == "evaluation_other_files"


def test_an_evaluation_again_of_files_that_changed_once_more_leaves_the_warning(finished, monkeypatch):
    api, project, root, path = finished
    replace_weights(root)
    evaluate_again(api, path, monkeypatch)
    replace_weights(root, b"and others again")
    assert preview_of(api, path)["warning"] == "evaluation_other_files" and facts(project) is None


def test_a_miss_is_named_first_and_the_files_beside_it(finished):
    api, project, root, path = finished
    replace_weights(root)
    with store.edit_job(project, MODEL) as entry:
        entry["evaluation"]["confusion"]["cells"] = [[30, 1], [0, 3]]
        row = entry["evaluation"]["predictionRows"][0]
        row["prediction"] = "OK"
        entry["evaluation"]["correct"] -= 1
        entry["evaluation"]["mistakes"] = [dict(row)]
    preview = preview_of(api, path)
    assert preview["warning"] == "missed_defects" and preview["candidateEvaluationFiles"]["status"] == "other"


def test_a_model_from_before_this_version_says_when_its_files_were_noted(prepared, locks):  # noqa: F811
    """Condition 3 of the decision: noted at the first start, not measured, and a person sees that. No reason is asked."""
    api, project, base = prepared
    model_from_before(project)
    with store.transaction(project) as state:
        state.pop("activeModelId")
        state["designationHistory"] = []
    designation.reconcile_pass_policy(project)
    # An upgrade notes the files first. Only the background check can clear the separate orientation warning.
    assert evaluation_orientation.idle(60) and evaluation_orientation.stands(project, MODEL)
    path, root = f"{base}/models/{MODEL}", Path(project["models_dir"]) / MODEL
    noted = store.job_entry(project, MODEL)[model_binding.NOTED]
    preview = preview_of(api, path)
    assert preview["warning"] is None and not preview["reasonRequired"]
    for shown in (preview["candidateEvaluationFiles"], api.get(path + "/results").json()["evaluationFiles"]):
        assert shown["status"] == "noted" and shown["notedAt"] == noted["at"]
    assert facts(project).files.origin == "upgrade"
    current = dict(store.read_state(project), activeModelId=MODEL)
    assert designation.model_criterion(project, current, MODEL, facts(project))["rule"] == "held"
    replace_weights(root)
    assert preview_of(api, path)["warning"] == "evaluation_other_files" and facts(project) is None


def test_the_operating_model_whose_files_changed_keeps_its_own_warning(finished):
    """The stop of the binding and its sentence stand (``model_files_changed``). The evaluation counts for no pass."""
    api, project, root, path = finished
    api.put(path + "/active", json={}).raise_for_status()
    assert facts(project)["missed"] == 0
    replace_weights(root)
    assert facts(project) is None
    with pytest.raises(model_binding.Changed):   # the next photo finds it
        model_binding.load(project, MODEL)
    preview = preview_of(api, path)
    assert preview["warning"] == "model_files_changed" and preview["candidateEvaluationFiles"]["status"] == "other"
