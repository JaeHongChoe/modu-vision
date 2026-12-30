"""An evaluation opens the automatic pass only for what it really measured (R458, R459, R460, R463, R465)."""
import json
import time
from pathlib import Path

import pytest

from backend.engine.segmentation_runtime import assessment
from backend.api.v2 import designation, evaluation_orientation as orientation, model_manifests, store
from backend.tests import test_evaluation_orientation_2026_12_22 as earlier
from backend.tests import test_model_input_orientation_2026_12_22 as inputs
from backend.tests.test_api_v2 import server  # noqa: F401
from backend.tests.test_certifying_cohort_2026_12_22 import STATE, stored
from backend.tests.test_evaluation_orientation_2026_12_22 import prepared, started  # noqa: F401
from backend.tests.test_v2_evaluation_charts import MODEL, seeded  # noqa: F401
from backend.tests.test_weak_model_no_pass_2026_12_25 import product  # noqa: F401


def report_figure(doors, label):
    """What the workbook of the model report says beside this label. Its rows are taken from the tables themselves."""
    from datetime import datetime, timezone
    from types import SimpleNamespace

    from backend.api.v2 import report_tables

    request = SimpleNamespace(app=doors.team.state.core, state=SimpleNamespace(scoped_project=doors.project), headers={},
                              query_params={}, path_params=dict(project_id=doors.project["id"]))
    info = report_tables.make_model(request, doors.project, MODEL, datetime.now(timezone.utc))[0]
    value, = (row[1] for row in info.rows if row[0] == label)
    return value


@pytest.mark.parametrize("measured_at", [.5, .9])
def test_the_page_the_report_the_forecast_and_the_pass_count_the_same_located_defects(product, measured_at):  # noqa: F811
    """Thirty defects are marked with 95%, ten with 80%. At 90% those ten places are not found, whichever criterion the
    training counted with: an area below the criterion was counted as found while the photo itself went to a person."""
    doors = product("segmentation", [.95] * 30 + [.8] * 10)
    with store.edit_job(doors.project, MODEL) as entry:
        kept = entry["frozenResults"]
        kept.update(assessment(kept["photos"], measured_at))
    assert doors.api.get(doors.model + "/results").raise_for_status().json()["threshold"] == measured_at

    for in_use, unlocated in ((.5, 0), (.8, 0), (.9, 10)):
        doors.api.patch(doors.base, json={"reviewThreshold": in_use}).raise_for_status()
        state = store.read_state(doors.project)
        behind = designation.stored_pass_facts(doors.project, state, MODEL)
        page = doors.api.get(doors.model + "/results").raise_for_status().json()["evaluationFacts"]
        forecast = doors.api.get(doors.model + "/routing-forecast").raise_for_status().json()["stored"]
        said = dict(behind=behind["missedLocations"], page=page["missedLocations"], forecast=forecast["missedLocations"],
                    report=report_figure(doors, "위치를 찾지 못한 불량 사진"))
        assert said == dict.fromkeys(said, unlocated), (in_use, said)
        missed = dict(behind=behind["missed"], page=page["missed"], forecast=forecast["missed"],
                      report=report_figure(doors, "놓친 불량"))
        assert missed == dict.fromkeys(missed, 0), (in_use, missed)
        rule = designation.model_criterion(doors.project, state, MODEL, behind)["rule"]
        assert rule == ("held" if unlocated else "stored_evaluation")


def test_a_validation_defect_whose_area_stays_below_the_criterion_closes_the_pass(tmp_path, monkeypatch):
    """The part that chose the model is counted the same way."""
    def row(pid, split, sure):
        return dict(photoId=pid, split=split, defective=True, score=sure,
                    verdictAtThreshold="NG" if sure >= .9 else "REVIEW",
                    foundRegions=[dict(cls="pit", confidence=sure)], perClass={"pit": dict(found=1, missed=0)})
    result = dict(threshold=.9, splitCounts=dict(val=10, test=30),
                  photos=[*(row(f"v{i}", "val", .8 if i < 2 else .95) for i in range(10)),
                          *(row(f"t{i}", "test", .95) for i in range(30))])
    criterion = stored(tmp_path, monkeypatch, "segmentation", result, state=dict(STATE, review_threshold=.9))
    assert criterion["facts"].get("selectionMissed", 0) == 2 and criterion["facts"]["missedLocations"] == 0
    assert criterion["rule"] == "held"


@pytest.mark.parametrize("threshold,word", [(None, "OK"), (.5, "OK")], ids=["names no criterion", "contradicts its score"])
def test_a_recorded_miss_is_not_counted_away(threshold, word):
    from backend.api.v2 import localization_gate

    row = dict(photoId="a", split="test", defective=True, score=.95, verdictAtThreshold=word,
               foundRegions=[], perClass={"pit": dict(found=0, missed=1)})
    counted = localization_gate.counted_at(dict(photos=[row], threshold=threshold), .6)
    assert designation.summarize(dict(task="segmentation"), {}, counted)["missed"] == 1


# ---------------------------------------------------------------- R459: the check reads the evaluation that the pass reads

def inputs_known(project):
    """The product compares the photos of an evaluation with the catalogue when it writes the model. These records were
    exchanged beside it."""
    with store.transaction(project) as state:
        model_manifests.compare_inputs(project, state)


def fast_model(project, **turned):
    photos = inputs.fast_model_from_before(project, **turned)
    inputs_known(project)
    return photos


def kept_results_only(project, turned=(), **said):
    """A model whose record has the kept results and no ``evaluation``, and whose frozen photos include one without a part."""
    photos = earlier.model_from_before(project, turned=turned)
    loose = inputs.add(project, photos, "no-part.png", earlier.photo_bytes(210, None, "PNG"), "", None)
    model_manifests.preserve(project, loose, source=store.photo_path(project, loose))
    digest = model_manifests.freeze(project, dict(photos=photos, labels=["NG", "OK"], normal_label="OK"), {})
    source = model_manifests.directory(project, digest) / "photos"
    for photo in photos.values():
        staged = source / store.photo_folder(photo) / photo["file"]
        if staged.exists():   # A photo without a part is named by the record and was given to no model.
            staged.unlink()
            staged.hardlink_to(model_manifests.object_path(project, photo["sha256"]))
    digest = earlier.recorded_as_before(project, digest)
    with store.edit_job(project, MODEL) as entry:
        results = {key: value for key, value in entry.pop("evaluation").items() if key != "predictionRows"}
        results.update(said)
        entry.update(manifestDigest=digest, frozenSource=str(model_manifests.directory(project, digest) / "photos"),
                     photos={f"{store.photo_folder(photo)}/{photo['file']}": pid for pid, photo in photos.items()},
                     frozenResults={key: value for key, value in results.items() if value is not None})
    inputs_known(project)


@pytest.fixture
def scores_known(monkeypatch):
    """Only the evaluation itself is open."""
    from backend.engine.getitune_runtime import Classifier
    monkeypatch.setattr(Classifier, "scores_read_upright", staticmethod(lambda _root: True))


def test_the_check_finds_the_turned_photos_of_an_evaluation_that_is_only_in_the_kept_results(prepared, scores_known):  # noqa: F811
    _, project, _ = prepared
    kept_results_only(project, earlier.TURNED_TEST)
    kept = started(project)[orientation.KEY]
    assert (kept["status"], kept["photos"], kept["unread"]) == ("affected", len(earlier.TURNED_TEST), 0)
    assert kept["evaluatedAt"] == "2026-12-01T00:00:00"
    assert not orientation.stands(project, MODEL) and earlier.rule(project) == "held"
    told = orientation.required(project, MODEL)
    assert (told["status"], told["photos"], told["evaluatedAt"]) == ("affected", 2, "2026-12-01T00:00:00")


@pytest.mark.parametrize("total", [34, None])
def test_an_evaluation_that_does_not_say_what_it_measured_is_unknown_with_its_number_of_photos(prepared, scores_known, total):  # noqa: F811
    """No part and no rows: the photo without a part is not what it measured, and the confusion still says how many."""
    _, project, _ = prepared
    kept_results_only(project, split=None, total=total)
    kept = started(project)[orientation.KEY]
    assert (kept["status"], kept["photos"], kept["unread"]) == ("unknown", 0, 34)
    assert not orientation.stands(project, MODEL)
    told = orientation.required(project, MODEL)
    assert told["status"] == "unknown" and told["unread"] == 34 and "34장" in orientation.sentence(told)


def test_an_evaluation_of_more_photos_than_its_part_holds_is_not_proven(prepared, scores_known):  # noqa: F811
    _, project, _ = prepared
    more = len(earlier.TEST) + 5
    kept_results_only(project, total=more, correct=more, confusion=dict(labels=["NG", "OK"], cells=[[31, 0], [0, more - 31]]))
    kept = started(project)[orientation.KEY]
    assert (kept["status"], kept["unread"]) == ("unknown", 5) and not orientation.stands(project, MODEL)


def test_what_an_earlier_version_said_without_reading_the_kept_results_is_asked_again(prepared, scores_known):  # noqa: F811
    _, project, _ = prepared
    kept_results_only(project, earlier.TURNED_TEST, evaluatedAt=None)
    with store.edit_job(project, MODEL) as entry:
        entry[orientation.KEY] = dict(status="unaffected", photos=0, unread=0, evaluatedAt=None, checkedAt="2026-12-24T00:00:00")
    assert not orientation.stands(project, MODEL)
    assert started(project)[orientation.KEY]["status"] == "affected"


def test_kept_results_of_upright_photos_stand_and_are_checked_once(prepared, scores_known, monkeypatch):  # noqa: F811
    _, project, _ = prepared
    kept_results_only(project)
    assert started(project)[orientation.KEY]["status"] == "unaffected" and orientation.stands(project, MODEL)
    monkeypatch.setattr(orientation, "_examine", lambda *_: pytest.fail("checked again"))
    started(project)
    assert orientation.stands(project, MODEL)


# ---------------------------------------------------------------- R460: what the running check leaves open, and what it does not

def test_only_what_nobody_examined_yet_is_supposed_to_be_upright(prepared):  # noqa: F811
    """The passes themselves: ``test_notice_follow_2026_12_23``, ``test_a_pass_that_ended_leaves_while_the_orientation_check_runs``."""
    _, project, _ = prepared
    fast_model(project, turned=2)
    assert not orientation.stands(project, MODEL)
    with orientation.but_for_the_check():
        assert orientation.supposing() and orientation.stands(project, MODEL)
    started(project)   # it finds that the model learned from turned photos
    with orientation.but_for_the_check():
        assert not orientation.stands(project, MODEL)
    assert not orientation.supposing()


# ---------------------------------------------------------------- R463: "still checking" ends

def due_again(project):
    """The loop that follows the project comes by after the time is over."""
    from backend.api.v2 import unstarted

    known = orientation._again.get(str(project["project_dir"]))
    if known:
        known["at"] = time.monotonic()
    orientation.ask_again(unstarted.project_of(Path(project["project_dir"])))
    return bool(known)


@pytest.fixture
def settings_file(monkeypatch):
    """``model_meta.json`` of a model as the check reads it: held open by another program, or not."""
    import sys

    from backend.api.v2 import model_description

    real, state = model_description.file, dict(held=False, asked=0)

    def file(path, *args, **known):
        if Path(path).name == "model_meta.json" and sys._getframe(1).f_code.co_name == "_learned_as_stored":
            state["asked"] += 1
            if state["held"]:
                raise OSError("held open")
        return real(path, *args, **known)

    monkeypatch.setattr(model_description, "file", file)
    return state


def test_a_settings_file_that_could_not_be_read_once_is_no_check_without_an_end(prepared, settings_file):  # noqa: F811
    _, project, _ = prepared
    fast_model(project)
    settings_file["held"] = True
    kept = started(project)[orientation.KEY]
    assert kept["status"] == "unknown" and not orientation.checking(project)
    told = orientation.required(project, MODEL)
    assert not told.get("checking") and told["unread"] == len(earlier.TEST)
    assert "확인하지 못했습니다" in orientation.sentence(told)

    settings_file["held"] = False
    learned = orientation.training(project, MODEL)
    assert not learned.get("checking") and orientation.training_sentence(learned) != orientation.CHECKING
    assert not orientation.stands(project, MODEL)
    # It is asked again without a restart, and not before its time.
    from backend.api.v2 import unstarted
    orientation.ask_again(unstarted.project_of(Path(project["project_dir"])))
    assert not orientation.checking(project)
    assert due_again(project) and orientation.idle(60)
    assert orientation.stands(project, MODEL) and orientation.required(project, MODEL) is None
    assert not due_again(project), "everything is known"


def test_what_stays_unreadable_is_asked_less_and_less_often(prepared, settings_file):  # noqa: F811
    _, project, _ = prepared
    fast_model(project)
    settings_file["held"] = True
    started(project)
    waits = []
    for _ in range(9):
        waits.append(orientation._again[str(project["project_dir"])]["wait"])
        due_again(project)
        assert orientation.idle(60)
    assert waits == [60, 120, 240, 480, 960, 1920, 3600, 3600, 3600]


def test_checking_is_said_while_a_check_waits_or_runs(prepared, monkeypatch):  # noqa: F811
    from threading import Event

    _, project, _ = prepared
    fast_model(project)

    def told():
        return [facts.get("checking", False) for facts in (orientation.required(project, MODEL),
                                                           orientation.training(project, MODEL))]

    free, entered, real, schedule = Event(), Event(), orientation.check_project, orientation.schedule
    monkeypatch.setattr(orientation, "schedule", lambda *_, **__: None)
    designation.reconcile_pass_policy(project)
    assert told() == [False, False]

    def slow(*args):
        entered.set()
        assert free.wait(60)
        return real(*args)

    monkeypatch.setattr(orientation, "check_project", slow)
    schedule(project)
    try:
        assert entered.wait(20)
        assert told() == [True, True]
    finally:
        free.set()
    assert orientation.idle(60) and orientation.stands(project, MODEL)


def test_a_photo_that_was_away_is_looked_for_again_without_a_restart(prepared):  # noqa: F811
    _, project, _ = prepared
    photos = fast_model(project)
    pid = "p_" + "a" * 31 + "0"
    copy, original = earlier.frozen(project, pid), model_manifests.object_path(project, photos[pid]["sha256"])
    data = original.read_bytes()
    copy.unlink()
    original.unlink()
    assert started(project)[orientation.KEY]["training"]["unread"] == 1
    copy.write_bytes(data)
    assert due_again(project) and orientation.idle(60)
    assert orientation.stands(project, MODEL)


# ---------------------------------------------------------------- R465: an evaluation made anew is compared with itself alone

EARLIER = {"names other files": {"model.onnx": "0" * 64}, "names none": {}}


def stored_evaluation(root, task):
    """Make the stored evaluation of the model in ``root`` as the product makes it. Only the answers are stand-ins."""
    from threading import Event

    from backend.engine import getitune_adapter, segmentation_runtime

    if task == "segmentation":
        segmentation_runtime.evaluate(root, dict(rows=[], classes=["background", "pit"]), Event())
    else:
        getitune_adapter.anomaly_evidence(root, root, [], Event())


@pytest.fixture
def answers(monkeypatch):
    from backend.engine import getitune_adapter, segmentation_runtime

    monkeypatch.setattr(segmentation_runtime, "_rows", lambda *_: [])
    monkeypatch.setattr(getitune_adapter, "_anomaly_rows", lambda *_: [])


@pytest.mark.parametrize("task", ["segmentation", "anomaly"])
@pytest.mark.parametrize("earlier_files", EARLIER.values(), ids=EARLIER)
def test_an_evaluation_made_anew_does_not_answer_for_the_one_it_replaces(tmp_path, answers, task, earlier_files):
    from backend.engine import model_files

    (tmp_path / "model.onnx").write_bytes(b"the files of now")
    (tmp_path / model_files.MEASURED).write_text(json.dumps(dict(files=earlier_files)))
    stored_evaluation(tmp_path, task)
    assert (tmp_path / model_files.EVIDENCE[task]).is_file()
    assert model_files.agree(model_files.measured(tmp_path), model_files.digests(tmp_path))


def test_test_answers_are_not_added_to_validation_answers_of_other_files(tmp_path, monkeypatch):
    from backend.api.v2 import patch_family
    from backend.api.v2.errors import ApiV2Error
    from backend.engine import model_files

    root = tmp_path / "m"
    root.mkdir()
    (root / "patch.onnx").write_bytes(b"the files of now")
    (root / "patch-results.json").write_text(json.dumps([dict(split="val")]))
    (root / "getitune-input.json").write_text(json.dumps(dict(rows=[])))
    (root / model_files.MEASURED).write_text(json.dumps(dict(files={"patch.onnx": "0" * 64})))
    monkeypatch.setattr(patch_family.training_files, "recipe", lambda *_: dict(rows=[]))
    monkeypatch.setattr(patch_family.patch_runtime, "evaluate", lambda *_: [dict(split="test")])
    monkeypatch.setattr(patch_family, "_test_is_open", lambda *_: True)
    with pytest.raises(ApiV2Error) as refused:
        patch_family._evaluate_test(dict(id="p", task="classification", project_dir=str(tmp_path)), root, "m")
    assert refused.value.code == "evaluation_files_changed"
    assert json.loads((root / "patch-results.json").read_text()) == [dict(split="val")]


def test_an_evaluation_beside_another_one_that_stays_answers_for_both(tmp_path, answers):
    """One record names the files of a folder. A part made with the files of now must not vouch for a result of other files."""
    from threading import Event

    from backend.api.v2.errors import ApiV2Error
    from backend.engine import model_files, segmentation_runtime

    (tmp_path / "model.onnx").write_bytes(b"the files of now")
    (tmp_path / "segmentation-results.json").write_text("[]")
    (tmp_path / model_files.MEASURED).write_text(json.dumps(dict(files={"model.onnx": "0" * 64})))
    with pytest.raises(ApiV2Error):
        segmentation_runtime.evaluate(tmp_path, dict(rows=[], classes=["background", "pit"]), Event(), validation_only=True)
