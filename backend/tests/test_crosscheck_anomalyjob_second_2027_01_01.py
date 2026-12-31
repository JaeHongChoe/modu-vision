"""Second reading. Distinguish the result of a check from the absence of a warning."""
import json
from types import SimpleNamespace

import numpy as np
import pytest
from PIL import Image

from backend import release_gate, upgrade_comparison
from backend.api.v2 import line_answers, model_binding, pass_stops
from backend.engine import finished_model
from backend.tests import test_one_verdict_at_every_exit as exits
from backend.tests.test_api_v2 import server  # noqa: F401
from backend.tests.test_acceptance_guards_2026_12_30 import HELD_ROW, whole
from backend.tests.test_crosscheck_comparison_2026_12_30 import P, R, compare  # noqa: F401
from backend.tests.test_crosscheck_verdict import stored_evaluation_pass  # noqa: F401
from backend.tests.test_crosscheck_verdict_second_2026_12_19 import reviewers  # noqa: F401
from backend.tests.test_learning_check_holds_passes_2026_12_31 import CODE, SENTENCE, filed, folder, mark  # noqa: F401
from backend.tests.test_team_server import team  # noqa: F401
from backend.tests.test_weak_model_no_pass_2026_12_25 import GOOD, product  # noqa: F401
from scripts.acceptance import customer_api as life


def test_both_reasons_survived_the_join():
    names = [entry.name for entry in pass_stops.CONDITIONS]
    assert names.index("learning_check") < names.index("line") < names.index("completion_signal") < names.index("release")
    assert {CODE, "no_completion_signal"} <= upgrade_comparison.TOLD


class UncheckedPass(AssertionError):
    pass


def failed_check(root, monkeypatch):
    def unavailable(*args):
        raise MemoryError

    with monkeypatch.context() as fault:
        fault.setattr(finished_model, "counts", unavailable)
        finished_model.require_learned(root, "detection", {})
    assert (root / finished_model.CHECK_FAILED).is_file()


def exercise(doors, opened):
    sent = doors.api.post(doors.model + "/inspections/upload", files=[("files", ("a.png", doors.photo(), "image/png"))])
    said, why = filed(doors, sent)
    verdict, reason = said["photo"], why["photo"]
    single_reason = "unverified_empty_detection" if not opened and reason == "pass_candidate_held" else reason
    assert doors.single() == (verdict, single_reason)
    word = {"OK": "합격", "REVIEW": "재검"}[verdict]
    assert said["counts"] == {verdict: 1} and said["waiting"] == int(verdict == "REVIEW"), said
    assert said["table"][1] == said["ledger"] == word, said
    assert doors.arrives(doors.watch()) == ({(verdict, reason)}, {word})
    if opened:
        line = doors.line()
        assert line == ("재검", reason or line_answers.PASS_NOT_RELEASED), line
    else:
        response = doors.api.post(doors.base + "/inference-keys", json={"name": "검사 라인"})
        assert (response.status_code, response.json()["code"]) == (403, "line_not_offered")
    return verdict, reason


BAD = pytest.mark.xfail(strict=True, raises=UncheckedPass, reason="AJ4. An absent warning stands for a completed check")


@pytest.mark.parametrize("state,opened", [
    ("checked", False), ("checked", True), ("failed", False), ("failed", True),
    ("legacy", False), pytest.param("legacy", True, marks=BAD),
    ("bypassed", False), pytest.param("bypassed", True, marks=BAD),
    ("lost", False), pytest.param("lost", True, marks=BAD),
    ("dangling", False), pytest.param("dangling", True, marks=BAD),
])
def test_a_new_photo(product, request, monkeypatch, state, opened):  # noqa: F811
    """The fixture writes a detector and a measured evaluation, without calling the end check."""
    if opened:
        request.getfixturevalue("opened_release")
    assert release_gate.line() == release_gate.automatic_pass() == opened
    doors = product("detection", GOOD)
    # This fixture ordinarily opens a third, independent value. Only open the two release locks.
    monkeypatch.setattr(line_answers, "PASS_RELEASED", False)
    doors.confirmed()
    warning = mark(doors)
    assert not warning.exists()
    if state == "checked":
        finished_model.require_learned(warning.parent, "detection", {})
        assert not warning.exists()
    elif state == "bypassed":
        # The effect of the journey fixture, scoped to the one call.
        with monkeypatch.context() as bypass:
            bypass.setattr(finished_model, "require_learned", lambda *a: None)
            finished_model.require_learned(warning.parent, "detection", {})
    elif state != "legacy":
        failed_check(warning.parent, monkeypatch)
        if state in ("lost", "dangling"):
            warning.unlink()
        if state == "dangling":
            warning.symlink_to("missing")
    verdict, reason = exercise(doors, opened)
    if state == "checked" and opened:
        assert (verdict, reason) == ("OK", None)
    elif state == "failed":
        assert (verdict, reason) == ("REVIEW", CODE)
    elif verdict == "OK" and opened:
        raise UncheckedPass(state)
    else:
        assert verdict == "REVIEW"
        if not opened:
            assert reason == "pass_candidate_held"


class OldCount(AssertionError):
    pass


COUNT = pytest.mark.xfail(strict=True, raises=OldCount, reason="AJ10. An earlier pass is still counted after it is held")


@pytest.mark.parametrize("state,opened", [
    ("person", False), ("person", True), ("absent", False), ("absent", True),
    *((state, False) for state in ("failed", "legacy record", "unreadable", "folder gone")),
    *(pytest.param(state, True, marks=COUNT) for state in ("failed", "legacy record", "unreadable", "folder gone")),
])
def test_earlier_photo(reviewers, monkeypatch, request, opened, state):  # noqa: F811
    if opened:
        request.getfixturevalue("opened_release")
    case = exits.Case(reviewers, monkeypatch)
    with monkeypatch.context() as earlier:
        earlier.setattr(release_gate, "AUTOMATIC_PASS", True)
        earlier.setattr(release_gate, "LINE", True)
        if state == "person":
            case.by_person()
        else:
            case.automatic()
    reason = CODE
    if state in ("failed", "person", "legacy record"):
        exits.never_checked(case)
        if state == "legacy record":
            exits.without_model_files(case)
            reason = model_binding.UNCONFIRMED
        elif state == "person":
            reason = None
    elif state == "unreadable":
        warning = model_binding.folder(case.project, "model") / finished_model.CHECK_FAILED
        warning.symlink_to(warning.name)  # stat fails with ELOOP, independently of the account
        reason = pass_stops.UNREADABLE
    elif state == "folder gone":
        root = model_binding.folder(case.project, "model")
        root.rename(root.with_name("moved"))
        reason = model_binding.UNCONFIRMED
    else:
        reason = None if opened else "automatic_pass_not_offered"
    word = "합격" if reason is None else "재검"
    case.state, case.expected = state, (word, word, reason)
    assert {read.__name__: read(case) for read in exits.SHOWN} == {read.__name__: (word, reason) for read in exits.SHOWN}
    counted = exits.summary_count(case)
    wanted = {give.__name__: word for give in exits.HANDING_OUT}
    if state == "unreadable":
        wanted["notice"] = None
    assert {give.__name__: give(case) for give in exits.HANDING_OUT} == wanted
    if word == "재검" and counted == "합격":
        raise OldCount((state, reason))
    assert counted == word


class AnotherProject(AssertionError):
    pass


@pytest.mark.xfail(strict=True, raises=AnotherProject, reason="AJ5. The comparison searches all projects for a mark")
@pytest.mark.parametrize("answer", ["list", "notice", "photo"])
def test_no_other_project_can_supply_the_mark(compare, folder, monkeypatch, answer):  # noqa: F811
    other = folder.parents[2] / "other" / "models" / folder.name
    other.mkdir(parents=True)
    (other / finished_model.CHECK_FAILED).touch()
    assert not (folder / finished_model.CHECK_FAILED).exists()
    if answer == "list":
        old = {P + "/models": dict(items=[dict(id="m", metrics={})])}
        accepted = not compare(old, {P + "/models": dict(items=[dict(id="m", metrics={}, learningCheckFailed=True)])})
    elif answer == "notice":
        accepted = life.held_reasons([CODE], ["OK"], dict(projectId="p", modelId="m", reasons=["OK"]), {})
    else:
        row = dict(HELD_ROW, handoutStop=pass_stops.shown(CODE), reasonCode=CODE, reasonMessage=SENTENCE)
        monkeypatch.setattr(life, "get", {R: dict(modelId="m")}.__getitem__, raising=False)
        monkeypatch.setattr(life, "step", "continue", raising=False)
        accepted = not life.another_photo(whole(verdict="OK"), row, "/api/v2" + R + "/photos")
    if accepted:
        raise AnotherProject(answer)


class OtherPatience(AssertionError):
    pass


@pytest.mark.xfail(strict=True, raises=OtherPatience, reason="AJ6. The unchanged GPU settings show 10 but request 15")
def test_unedited_settings_on_a_gpu_with_the_tiny_weights(server, monkeypatch):  # noqa: F811
    """The real catalogue and default plan with GPU availability simulated. No training is started."""
    from backend.api.v2 import routes, training_options
    from backend.engine import getitune_adapter, training_recipes
    from backend.tests.test_same_photos_same_input_2026_12_31 import uploaded

    app, api = server
    project, _ = uploaded(server, "detection", 0)
    monkeypatch.setattr(routes, "_getitune_device", lambda *_a, **_kw: "cuda:0")
    monkeypatch.setattr(training_options, "starts_from_file", lambda name: name == "yolox_tiny")
    monkeypatch.setattr(training_options, "detection_memory_fits", lambda *_: True)
    monkeypatch.setattr(training_recipes, "dense_pretrained_status", lambda *_: dict(used=True, reason=None))
    monkeypatch.setattr(training_recipes, "weight_state", lambda *a, **kw: "missing" if a[0] == "yolox_s" else "verified")
    catalog = api.get(f"/api/v2/projects/{project['id']}/training/catalogue").raise_for_status().json()
    entry = next(row for row in catalog["models"] if row["model"] == catalog["default"])
    assert entry["defaults"]["pretrained"] and entry["model"] == "yolox_tiny"
    _, defaults, options, _ = routes._training_preview(
        SimpleNamespace(app=app), project, routes.TrainingBody(speed="fast", advanced={}))
    assert options is None and defaults["pretrained"]
    recipe = dict(pretrained=True, epochs=defaults["epochs"])
    getitune_adapter.apply_automatic_setting(recipe, defaults["automatic_setting"])
    assert recipe["automaticSetting"]["model"] == entry["model"]
    if recipe["patience"] != entry["patienceWithWeights"]:
        raise OtherPatience((entry["patienceWithWeights"], recipe["patience"]))


class InvalidScore(AssertionError):
    pass


@pytest.mark.xfail(strict=True, raises=InvalidScore, reason="AJ7. A failed patch prediction counts as a detected defect")
def test_failed_patch_on_the_only_validation_defect(tmp_path, monkeypatch):
    from backend.engine import patch_runtime

    recipe = dict(task="classification", normal_classes=["good"], pretrained=True)
    meta = dict(task=recipe["task"], patchSize=128, stride=64, cellSize=16, threshold=.5,
                classes=["good", "bad"], normalClasses=["good"])
    model = patch_runtime.Runtime(tmp_path / "patch.onnx", meta)

    def predict(_, inputs):
        if inputs["tiles"].mean() > 0:
            raise MemoryError
        return [np.full((1, 1, 8, 8), .01, np.float32)]

    model.session = SimpleNamespace(run=predict)
    monkeypatch.setattr(patch_runtime, "load", lambda root: model)
    rows = []
    for name, color in (("bad", "white"), ("good", "black")):
        path = tmp_path / (name + ".png")
        Image.new("RGB", (128, 128), color).save(path)
        rows.append((str(path), name, "val"))
    try:
        evidence = patch_runtime.evaluate(tmp_path, recipe, rows)
    except MemoryError:
        return  # a failed training also offers no unchecked model
    assert evidence[1]["verdictAtThreshold"] == "OK"
    assert evidence[0]["score"] is None and evidence[0]["verdict"] == "REVIEW"
    (tmp_path / "patch-results.json").write_text(json.dumps(evidence))
    finished_model.require_learned(tmp_path, "classification", recipe)
    if not (tmp_path / finished_model.CHECK_FAILED).exists():
        raise InvalidScore(finished_model.counts(tmp_path, "classification", recipe))


@pytest.mark.xfail(strict=True, raises=InvalidScore, reason="AJ8. Nonfinite logits count as the first class")
def test_nonfinite_classification(tmp_path):
    from backend.engine.getitune_runtime import Classifier

    model = Classifier.__new__(Classifier)
    model.root, model.enhancement = tmp_path, None
    model.metadata = dict(input_size=[8, 8], classes=["good", "bad"], mean=[0] * 3, std=[1] * 3)
    model.session = SimpleNamespace(get_inputs=lambda: [SimpleNamespace(name="x")],
                                    run=lambda _, data: [np.array([[np.nan, np.nan] if data["x"].mean() else [0., 4.]])])
    rows = []
    for label, color in (("good", "white"), ("bad", "black")):
        path = tmp_path / (label + ".png")
        Image.new("RGB", (8, 8), color).save(path)
        rows.append((str(path), label, "val"))
    try:
        model.save_validation_scores(rows)
    except ValueError:
        return
    recipe = dict(normal_classes=["good"], pretrained=True)
    assert np.isnan(model.validation_scores()[0][2])
    finished_model.require_learned(tmp_path, "classification", recipe)
    if not (tmp_path / finished_model.CHECK_FAILED).exists():
        raise InvalidScore(model.validation_scores())


@pytest.mark.xfail(strict=True, raises=InvalidScore, reason="AJ9. A nonfinite detector answer disappears as an empty frame")
def test_nonfinite_box_on_a_validation_photo(tmp_path):
    import onnx
    from onnx import helper, numpy_helper
    from backend.tests.test_finished_model import finished_detector

    # One box per photo. The bright photos still get a usable score, the dark ones get NaN.
    root = finished_detector(tmp_path, 1)
    path = root / "detector.onnx"
    model = onnx.load(path)
    graph = model.graph
    graph.initializer.extend([numpy_helper.from_array(np.array(.1, np.float32), "dark"),
                              numpy_helper.from_array(np.array(np.nan, np.float32), "invalid")])
    graph.node[1].output[0] = "normal"
    graph.node.insert(2, helper.make_node("Less", ["mean", "dark"], ["failed"]))
    graph.node.insert(3, helper.make_node("Where", ["failed", "invalid", "normal"], ["score"]))
    onnx.checker.check_model(model)
    onnx.save(model, path)
    recipe = dict(pretrained=False, validation_only=True)
    finished_model.require_learned(root, "detection", recipe)
    if not (root / finished_model.CHECK_FAILED).exists():
        row = finished_model.counts(root, "detection", recipe)
        assert row["goods"] == row["defects"] == 3 and row["rejected"] == row["missed"] == 0
        raise InvalidScore(row)


@pytest.mark.parametrize("kind", ["classification", "quick classification", "patch classification"])
def test_restore_recovers_the_order_in_the_real_manifest(server, tmp_path, monkeypatch, kind):  # noqa: F811
    """Move the path in the receipt and the saved list only. Use the actual frozen manifest, assignments and files."""
    from backend.api.v2 import automatic_training
    from backend.engine import checkpoint_paths
    from backend.engine.getitune_runtime import Classifier
    from backend.tests.test_same_photos_same_input_2026_12_31 import given, prepared, uploaded

    project, state = uploaded(server, kind, 1, names=True)
    source, options = prepared(project, state, kind)
    root = tmp_path / "job_moved"
    given(root, project, kind, source, options)
    path = root / "getitune-input.json"
    saved = json.loads(path.read_text())
    model = Classifier.__new__(Classifier)
    model.root, model.metadata = root, {"classes": saved["classes"]}
    model.predict = lambda image: ("good", .75)
    entry = dict(manifestDigest=source.parent.name, frozenSource=str(source))
    before = list(map(tuple, saved["rows"]))
    assert any(a[1:] == b[1:] and a[0] > b[0] for a, b in zip(before, before[1:]))
    old = str(tmp_path / "old" / source.relative_to(project["project_dir"]))
    path.write_text(json.dumps(saved).replace(str(source), old))
    monkeypatch.setattr(checkpoint_paths, "completed_job_receipt", lambda _: dict(
        source_dataset_path=old, dataset_fingerprint="earlier"))
    after = automatic_training.rows_after_a_move(project, model, entry)
    assert after == before
    if kind != "patch classification":
        direct = model.evaluate(source, project_dir=project["project_dir"])
        moved = model.evaluate(source, rows=after)
        for key in ("test_predictions", "confusion_matrix", "metrics"):
            assert moved[key] == direct[key]
