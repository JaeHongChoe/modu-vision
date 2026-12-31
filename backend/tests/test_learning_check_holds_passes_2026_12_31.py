"""A model whose learning nobody could check passes no photo by itself (AJ1), and who sets that check aside in a test."""
import ast
import csv
import io
from pathlib import Path

import pytest

from backend import release_gate
from backend.api.v2 import field_evidence, inspection, pass_progress, pass_stops, store
from backend.api.v2.decision_reasons import MESSAGES
from backend.engine import finished_model
from backend.tests.test_acceptance_guards_2026_12_30 import HELD_ROW, whole
from backend.tests.test_crosscheck_comparison_2026_12_30 import P, R, compare  # noqa: F401
from backend.tests.test_crosscheck_verdict import rows
from backend.tests.test_v2_evaluation_charts import MODEL
from backend.tests.test_weak_model_no_pass_2026_12_25 import GOOD, product  # noqa: F401
from scripts.acceptance import customer_api as life

CODE = "learning_check_failed"
SENTENCE = "이 모델은 학습 성과를 자동으로 확인하지 못했습니다. 다시 학습하여 확인될 때까지 합격 후보는 사람이 확인합니다."


def mark(doors):
    return Path(doors.project["models_dir"]) / MODEL / finished_model.CHECK_FAILED


def filed(doors, sent):
    """One uploaded inspection: what its list, its counts, its table and the ledger say."""
    run = doors.base + "/inspections/" + sent.raise_for_status().json()["id"]
    doors.finished(sent)
    item = next(iter(rows(doors.api, run).values()))
    summary = doors.api.get(run).raise_for_status().json()
    table = next(csv.DictReader(io.StringIO(doors.api.get(run + "/results.csv").raise_for_status().content.decode("utf-8-sig"))))
    record = next(row for row in doors.api.get(doors.base + "/decisions?limit=1000").raise_for_status().json()["items"]
                  if row["decisionId"].startswith(run.rpartition("/")[2]))
    said = dict(photo=item[0], counts=summary["counts"], waiting=summary["reviewCount"], held=summary.get("heldModelGoodCount"),
                table=(table["자동 판정"], table["현재 판정"]), ledger=record["verdict"], stop=record.get("handoutStop"))
    return said, dict(photo=item[1], table=table["사유"], ledger=(record["reasons"], [d["message"] for d in record["reasonDetails"]]))


@pytest.mark.parametrize("task", ["detection", "segmentation"])
@pytest.mark.parametrize("evidence", [True, False], ids=["enough evidence", "no evidence"])
def test_with_the_lock_closed_only_the_named_reason_changes(product, task, evidence):  # noqa: F811
    """The release as it ships: no pass before, none after, and no count and no folder is another one."""
    assert not release_gate.automatic_pass()
    doors = product(task, GOOD)
    if evidence:
        doors.confirmed()
    send = lambda: doors.api.post(doors.model + "/inspections/upload", files=[("files", ("a.png", doors.photo(), "image/png"))])  # noqa: E731
    before, why = filed(doors, send())
    single, answers = doors.single(), doors.arrives(doors.watch())
    assert why["photo"] == "pass_candidate_held" and before["photo"] == single[0] == "REVIEW"
    mark(doors).touch()
    after, reason = filed(doors, send())
    assert after == before
    assert reason == dict(photo=CODE, table=SENTENCE, ledger=([CODE], [SENTENCE]))
    assert doors.single() == ("REVIEW", CODE)
    for path in doors.out.rglob("*.png"):
        path.unlink()
    marked, folders = doors.arrives(doors.watch())
    assert {verdict for verdict, _ in marked} == {verdict for verdict, _ in answers[0]} == {"REVIEW"}
    assert folders == answers[1] == {"재검"}


@pytest.mark.usefixtures("opened_release")
def test_with_the_lock_open_every_door_holds_the_candidate_until_the_model_is_trained_again(product):  # noqa: F811
    doors = product("detection", GOOD)
    doors.confirmed()
    assert doors.upload() == {("OK", None)} and doors.single() == ("OK", None)
    line = doors.line()
    mark(doors).touch()
    assert doors.upload() == {("REVIEW", CODE)} and doors.single() == ("REVIEW", CODE)
    if line[0] == "합격":   # the doors of the line are open in this release state
        assert doors.line() == ("재검", CODE)
    doors.confirmed(150)   # more evidence of the field does not open it
    assert doors.upload() == {("REVIEW", CODE)}
    mark(doors).unlink()
    assert doors.upload() == {("OK", None)}


def test_the_page_that_lists_the_conditions_of_a_pass_names_it(product):  # noqa: F811
    doors = product("detection", GOOD)
    state, gate = store.metadata(doors.project)[0], doors.gate()
    others = lambda: [row["reason"] for row in pass_progress.conditions(  # noqa: E731
        doors.project, MODEL, state, {}, gate, False)[0] if row["key"] == "other"]
    assert CODE not in others()
    mark(doors).touch()
    assert CODE in others()


@pytest.mark.parametrize("reason, said", [("pass_candidate_held", CODE), ("unverified_empty_detection", CODE), ("box_limit", "box_limit")])
def test_a_candidate_that_waits_for_evidence_names_the_check_and_another_answer_keeps_its_reason(product, reason, said):  # noqa: F811
    doors = product("detection", GOOD)
    mark(doors).touch()
    result = dict(boxes=[], verdict="REVIEW", reason=reason)
    inspection.hold_pass(result, doors.project, dict(modelId=MODEL), store.metadata(doors.project)[0], None, None)
    assert (result["verdict"], result["reason"]) == ("REVIEW", said)
    assert CODE in field_evidence.HELD_REASONS   # a kept record says by it that the model had found the photo good


def test_a_folder_that_cannot_be_read_is_no_model_without_a_mark(tmp_path):
    project = dict(models_dir=str(tmp_path))
    assert pass_stops.learning_unchecked(project, "gone") is None
    (tmp_path / "model").write_text("a file in the place of the folder")
    with pytest.raises(OSError):
        pass_stops.learning_unchecked(project, "model")


def test_it_stands_before_the_lock_and_before_every_question_about_evidence():
    names = [condition.name for condition in pass_stops.CONDITIONS]
    assert MESSAGES[CODE] == SENTENCE
    assert names.index("learning_check") < min(map(names.index, ("line", "stored_evaluation", "field_evidence", "release")))
    entry = pass_stops.CONDITIONS[names.index("learning_check")]
    assert entry.asked_of == {(source, pass_stops.OWN) for source in (pass_stops.LINE, pass_stops.PHOTO)}


# ---------------------------------------------------------------- the comparison of the customer journey

@pytest.fixture
def folder(tmp_path, monkeypatch):
    """The folder of model ``m`` in the data of the installation that the comparison reads."""
    monkeypatch.setenv("MV_DATA", str(tmp_path / "data"))
    folder = tmp_path / "data/projects/part-p/models/m"
    folder.mkdir(parents=True)
    return folder


@pytest.mark.parametrize("marked", [True, False])
def test_the_list_of_models_says_it_of_a_model_with_the_mark_only(compare, folder, marked):  # noqa: F811
    if marked:
        (folder / finished_model.CHECK_FAILED).touch()
    old = {P + "/models": dict(items=[dict(id="m", metrics={})])}
    for said in (True, False):
        errors = compare(old, {P + "/models": dict(items=[dict(id="m", metrics={}, learningCheckFailed=said)])})
        assert (errors == []) is (said is marked), errors


@pytest.mark.parametrize("marked", [True, False])
def test_a_notice_and_a_photo_give_the_reason_of_a_model_with_the_mark_only(monkeypatch, folder, marked):
    if marked:
        (folder / finished_model.CHECK_FAILED).touch()
    kept = dict(modelId="m", reasons=["OK"])
    assert life.held_reasons([CODE], ["OK"], kept, {}) is marked
    assert not life.held_reasons([CODE], ["OK"], dict(kept, modelId="another"), {})
    assert not life.held_reasons([CODE], ["OK"], dict(reasons=["OK"]), {})   # no model is named
    stop = pass_stops.shown(CODE)
    row = dict(HELD_ROW, handoutStop=stop, reasonCode=CODE, reasonMessage=SENTENCE)
    monkeypatch.setattr(life, "get", {R: dict(modelId="m")}.__getitem__, raising=False)
    for step, right in (("continue", marked), ("compare", False)):   # a published pass has no digest: ``STOP`` names that first
        monkeypatch.setattr(life, "step", step, raising=False)
        assert life.another_photo(whole(verdict="OK"), row, "/api/v2" + R + "/photos") == (set() if right else {*life.WHY_NOW}), step


# ---------------------------------------------------------------- who trains without the check

FIXTURE = "unlearned_" + "is_kept"
SOURCE = "KEEP_" + "UNLEARNED"
# These journeys are about what comes after a training. A test about the check itself must not be here: it would be green
# without it. ``test_getitune_journey`` holds the fixture; the CUDA journeys ask for it by its name.
USERS = {
    "test_api_v2_detection.py": {"test_cpu_journey"},
    "test_assistant_product_journeys.py": {"test_draft_boxes_wait_for_human_then_train"},
    "test_certifying_cohort_2026_12_22.py": {
        "test_a_one_button_detection_training_stores_what_it_measured_on_its_test_photos"},
    "test_crosscheck_paths.py": {"test_real_model_passes_nothing_by_itself_and_repeats_only_a_standing_decision"},
    "test_getitune_cuda.py": {"test_cuda_journey"},
    "test_getitune_journey.py": {FIXTURE},
    "test_model_identity_after_a_move_2026_12_24.py": {"test_a_trained_model_judges_the_same_after_the_move"},
    "test_quality_real_data.py": {"test_detection_exports_recall_checkpoint_and_limited_evaluation"},
    "test_v2_oriented.py": {"test_oriented_worker_journey"},
    "test_v2_training_options.py": {"test_advanced_journey", "test_other_models"},
}


def users(source):
    """The functions of a test file that ask for the fixture, by an argument, a mark or its name, or that use its source.
    A use outside every function is told as the whole file."""
    tree = ast.parse(source)

    def names(node):
        for part in ast.walk(node):
            if isinstance(part, ast.arg):
                yield part.arg
            elif isinstance(part, ast.Name) and isinstance(part.ctx, ast.Load):
                yield part.id
            elif isinstance(part, ast.Attribute):
                yield part.attr
            elif isinstance(part, ast.Constant) and part.value == FIXTURE:
                yield FIXTURE

    found = set()
    for node in tree.body:
        inside = [part for part in ast.walk(node) if isinstance(part, (ast.FunctionDef, ast.AsyncFunctionDef))]
        for part in inside or [node]:
            if not {FIXTURE, SOURCE}.isdisjoint(names(part)):
                found.add(getattr(part, "name", "the whole file"))
    return found


def test_only_these_journeys_train_without_the_learning_check():
    asked = {path.name: users(path.read_text(encoding="utf-8")) for path in Path(__file__).parent.glob("test_*.py")
             if path != Path(__file__)}
    assert {name: found for name, found in asked.items() if found} == USERS


@pytest.mark.parametrize("source, found", [
    (f"def test_a({FIXTURE}): pass", {"test_a"}),
    (f"class TestIt:\n    def test_b(self, {FIXTURE}): pass", {"test_b"}),
    (f"def test_c(request): request.getfixturevalue('{FIXTURE}')", {"test_c"}),
    (f"@pytest.mark.usefixtures('{FIXTURE}')\ndef test_d(): pass", {"test_d"}),
    (f"pytestmark = pytest.mark.usefixtures('{FIXTURE}')", {"the whole file"}),
    (f"def test_e(site): site.write_text(journey.{SOURCE})", {"test_e"}),
    (f"from journey import {FIXTURE}\ndef test_f(): pass", set()),
])
def test_a_new_user_is_seen_however_it_asks(source, found):
    assert users(source) == found
