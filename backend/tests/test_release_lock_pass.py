"""T8 and T9 of docs/rebuild/design-release-locks-2026-12-23.md, on the values this release ships with: no photo passes
by the model alone on any path, a photo that is a re-check for another reason keeps that reason, and the lock hides no
miss and no work. ``opened_release`` is named only where the same facts are compared with the opened values."""
from __future__ import annotations

import io
import json
import os
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace
import zipfile

import pytest

from backend import release_gate
from backend.api.v2 import (
    decision_records, designation, field_evidence, inspection, inspection_region, localization_gate, ocr_family,
    pass_invariant, store,
)
from backend.api.v2.decision_reasons import MESSAGES, reason_message
from backend.engine import ocr_runtime
from backend.tests import test_crosscheck_verdict as stand
from backend.tests import test_hold_reasons_across_paths as paths
from backend.tests import test_one_verdict_at_every_exit as exits
from backend.tests import test_single_photo_door_2026_12_25 as doors
from backend.tests.test_api_v2 import create, png, server  # noqa: F401  (fixture)
from backend.tests.test_crosscheck_verdict import goodbad, model_pass, stand_in, stored_evaluation_pass, terminal  # noqa: F401
from backend.tests.test_crosscheck_verdict_second_2026_12_19 import reviewers  # noqa: F401  (fixture)
from backend.tests.test_field_evidence import config, confirm, inspect, seed_catches
from backend.tests.test_hold_reasons_across_paths import camera_root  # noqa: F401  (fixture)
from backend.tests.test_names_of_deleted_labels_2026_12_25 import site  # noqa: F401  (fixture)
from backend.tests.test_team_server import team  # noqa: F401  (fixture)

CODE = "automatic_pass_not_offered"
SENTENCE = "이번 버전은 자동 합격을 열지 않습니다. 합격 후보는 사람이 확인합니다."
HELD = "pass_candidate_held"
TASKS = ("classification", "detection", "segmentation", "anomaly", "text_reading", "image_enhancement")


@pytest.fixture
def values(monkeypatch):
    """``values(True)`` opens automatic pass for the comparison within one test; the test ends as shipped."""
    def put(opened):
        monkeypatch.setattr(release_gate, "AUTOMATIC_PASS", opened)
    put(False)
    return put


# ---------------------------------------------------------------- T8: the invariant itself

@pytest.mark.parametrize("task", TASKS)
def test_no_type_passes_on_the_models_word_and_a_failure_keeps_its_reason(task, values):
    bare = dict(verdict="OK", reason=None)   # no field assignment, no criterion, no setting of any kind
    assert pass_invariant.enforce(dict(bare), task) == dict(verdict="REVIEW", reason=HELD, heldModelGood=True)
    verified = dict(bare, fieldAssignment=dict(passAuthority="verified"), passCriterion=dict(rule="stored_evaluation"))
    assert pass_invariant.enforce(dict(verified), task)["verdict"] == "REVIEW"
    for failure in pass_invariant.FAILURES:
        assert pass_invariant.enforce(dict(verdict="OK", reason=failure), task) == dict(verdict="REVIEW", reason=failure)
    for untouched in (dict(verdict="NG", reason=None), dict(verdict="REVIEW", reason="low_confidence"), dict(verdict=None, reason=None)):
        assert pass_invariant.enforce(dict(untouched), task) == untouched
    line = pass_invariant.enforce_line(dict(verdict="합격", reasons=["OK"], fieldAssignment=dict(automaticPass=True)), task)
    assert (line["verdict"], line["reasons"], line["fieldAssignment"]["automaticPass"]) == ("재검", [HELD], False)
    values(True)
    assert pass_invariant.enforce(dict(bare), task) == bare


# ---------------------------------------------------------------- T8: the paths

EVIDENCE = dict(field_evidence.empty(), caught=500)


def _with_field_evidence(monkeypatch, project):
    """The model has a rule of field evidence, and the evidence shows the miss rate within the target."""
    facts = dict(threshold=.5, dense=True, reason="miss_bound_exceeded", missRateUpper95=None, independentDefects=30,
                 independentMisses=0)
    state = dict(store.metadata(project)[0], fieldAuditPercent=0)
    monkeypatch.setattr(field_evidence, "DEFAULT_AUDIT_PERCENT", 0)
    monkeypatch.setattr(field_evidence, "read", lambda db, key: dict(EVIDENCE))
    monkeypatch.setattr(field_evidence, "excluded_inputs", lambda *_: (set(), set(), True))
    monkeypatch.setattr(localization_gate, "current", lambda *_: dict(
        threshold=.5, reviewAllNormal=False, reason=None, fieldConfig=field_evidence.configuration(paths.MODEL, facts, state)))
    # Its own evaluation found enough of the defects as well (``test_weak_model_no_pass_2026_12_25.py`` is about one that did not).
    monkeypatch.setattr(localization_gate, "with_refusal", lambda project, config: config)


def _notices(project, monkeypatch):
    receiver = exits.Receiver(monkeypatch, project)
    with decision_records.connection(receiver.directory) as db:
        (ident, raw), = db.execute("select id,body from mes.decisions").fetchall()
        db.execute("delete from mes.outbox")
    decision_records.announce(receiver.directory, ident)
    receiver.deliver(due=True)
    return json.loads(raw), [n for n in receiver.sent if n.get("decisionId") == ident]


@pytest.mark.parametrize("source", ("upload", "folder", "watch"))
@pytest.mark.parametrize("evidence", (False, True), ids=("no field evidence", "verified field evidence"))
@pytest.mark.parametrize("region_changed", (False, True), ids=("", "region changed"))
def test_a_pass_of_the_model_is_a_recheck_at_the_record_the_list_the_file_and_the_notice(
        server, camera_root, monkeypatch, values, source, evidence, region_changed):  # noqa: F811
    """An uploaded photo, a one-time inspection of a folder and a live one. The stored evaluation is met, and with
    field evidence every condition a pass had is met: only the lock is in the way, and where something else is as well,
    that is the reason."""
    app, api, pid, project = paths._prepare(server, monkeypatch, camera_root, False, region_changed)
    if evidence:
        _with_field_evidence(monkeypatch, project)
    verdict, why = paths._inspect(app, api, pid, project, source, camera_root, monkeypatch)
    expected = inspection_region.CHANGED_REASON if region_changed else HELD
    assert (verdict, why) == ("재검", expected)
    record, sent = _notices(project, monkeypatch)
    assert (record["verdict"], record["reasons"], record["modelWouldPass"]) == ("재검", [expected], True)
    if evidence:
        assignment = record["fieldAssignment"]
        assert (assignment["automaticPass"], assignment["reason"], assignment["passAuthority"]) == (False, CODE, "held")
    if not region_changed:
        assert [detail["message"] for detail in record["reasonDetails"]] == [SENTENCE]
    base = f"/api/v2/projects/{pid}"
    row, = api.get(base + "/decisions").raise_for_status().json()["items"]
    assert (row["verdict"], row["reasons"]) == ("재검", [expected]) and "합격" not in (row.get("recordedVerdict"),)
    assert api.get(base + "/decision-search", params=dict(verdict="합격")).raise_for_status().json()["items"] == []
    assert ("합격" in {cell for line in api.get(base + "/decisions?format=csv").text.splitlines() for cell in line.split(",")}) is False
    assert [n["verdict"] for n in sent] == ["재검"]


@pytest.mark.parametrize("evidence", (False, True), ids=("no field evidence", "verified field evidence"))
def test_the_same_photo_passes_when_the_value_is_open(server, camera_root, monkeypatch, values, evidence):  # noqa: F811
    """What makes the test above say something: the lock alone holds these photos."""
    values(True)
    app, api, pid, project = paths._prepare(server, monkeypatch, camera_root, False, False)
    if evidence:
        _with_field_evidence(monkeypatch, project)
    assert paths._inspect(app, api, pid, project, "upload", camera_root, monkeypatch) == ("합격", None)


def test_the_copies_of_a_photo_the_lock_held_go_to_the_recheck_folder(reviewers, monkeypatch):  # noqa: F811
    case = exits.Case(reviewers, monkeypatch).automatic()
    row, = case.api.get(case.run + "/photos").raise_for_status().json()["items"]
    assert (row["verdict"], row["reason"]) == ("REVIEW", HELD) and not row.get("handoutStop")
    assert exits.sorted_folder(case) == exits.live_folder(case) == exits.notice(case) == "재검"
    counts = case.api.get(case.run).raise_for_status().json()["counts"]
    assert (counts.get("OK", 0), counts.get("REVIEW", 0)) == (0, 1)
    # A person's pass is a pass at every one of them.
    stand.decide(case.api, case.run, case.summary, 1, "OK", 0, visibleMs=600).raise_for_status()
    assert exits.sorted_folder(case) == exits.live_folder(case) == exits.notice(case) == "합격"


def test_a_photo_that_was_a_recheck_keeps_its_own_reason(server, monkeypatch, values):  # noqa: F811
    """The same photos on both values: only the one that passed when open says ``pass_candidate_held`` now."""
    app, api = server
    answers = {
        "good.png": dict(prediction="OK", confidence=.99, verdict="OK"),
        "unsure.png": dict(prediction="OK", confidence=.5, verdict="REVIEW", heldModelGood=False),
        "failed.png": dict(prediction="OK", confidence=.99, verdict="OK", processingError="processing_failed",
                           reason="processing_failed"),
        "box.png": dict(prediction="OK", confidence=.99, verdict="REVIEW", reason="box_limit", heldModelGood=False),
        "bad.png": dict(prediction="NG", confidence=.99, verdict="NG"),
    }
    found = {}
    for opened in (True, False):
        values(opened)
        _, base, _ = goodbad(app, api, f"잠금 전후의 이유 {opened}")
        stand._STORED_EVALUATION_PASSES["on"] = True
        stand_in(monkeypatch, lambda name: answers[name])
        run = stand.upload(api, base, list(answers))
        terminal(api, run)
        found[opened] = {name: (verdict, reason) for name, (verdict, reason, _) in stand.rows(api, run).items()}
    assert found[True]["good.png"][0] == "OK" and found[False]["good.png"] == ("REVIEW", HELD)
    assert {**found[True], "good.png": None} == {**found[False], "good.png": None}


# ---------------------------------------------------------------- T8: a single photo, and what only evaluates

@pytest.mark.parametrize("task,answer,reason", [
    ("classification", dict(prediction="OK", confidence=.99, verdict="REVIEW", heldModelGood=True), HELD),
    ("classification", dict(prediction="OK", confidence=.99, verdict="OK", heldModelGood=False), "trial_run"),
    ("detection", dict(boxes=[], verdict="OK", reason=None), "trial_run"),
    ("segmentation", dict(regions=[], verdict="OK", reason=None), "trial_run"),
    ("anomaly", dict(score=.1, regions=[], verdict="OK", reason=None), "trial_run"),
    ("text_reading", dict(readings=[], verdict="OK", reason=None), "trial_run"),
    ("detection", dict(boxes=[], verdict="REVIEW", reason="unverified_empty_detection"), "unverified_empty_detection"),
    ("classification", dict(prediction="OK", confidence=.4, verdict="REVIEW", heldModelGood=False), "low_confidence"),
    ("text_reading", dict(readings=[], verdict="REVIEW", reason="ocr_engine_error", processingError="ocr_engine_error"),
     "ocr_engine_error"),
])
def test_a_single_photo_of_a_model_that_is_not_in_operation_is_no_pass(server, tmp_path, monkeypatch, task, answer, reason):  # noqa: F811
    app, api = server
    for name in ocr_runtime.files("mobile", "mobile"):   # the reader counts as installed
        (tmp_path / name).touch()
    monkeypatch.setenv("MODU_OCR_WEIGHTS", str(tmp_path))
    pid = create(api, "한 장 " + task, task)
    project = paths._project(app, pid)
    with store.transaction(project) as state:
        store.add_job(state, "m", "training", last_state="done", **(dict(ocr=True) if task == "text_reading" else {}))
    paths.stand_in_weights(project, "m")
    base = "/api/v2/projects/" + pid
    monkeypatch.setattr(inspection.routes, "_predict", lambda *_, **kw: dict(modelId="m", name="part.png", **answer))
    said = api.post(base + "/models/m/predict", files={"file": ("part.png", png())}).raise_for_status().json()
    assert (said["verdict"], said.get("reason")) == ("REVIEW", reason)


@pytest.mark.parametrize("meanwhile", (None, "another region"))
def test_a_single_photo_of_the_operating_model_says_why(site, monkeypatch, meanwhile):  # noqa: F811
    """Everything a pass needs is met. Only the lock holds the photo, or the region that changed while the model ran: that
    reads as it does where the release is open."""
    from backend.engine.getitune_runtime import Classifier
    place = site(doors.NFC, doors.NFD, missed=0)

    def judged(self, image):
        if meanwhile:
            doors.change(place.project, {inspection_region.KEY: doors.REGION})
        return doors.NFC, .99
    monkeypatch.setattr(Classifier, "predict", judged)

    def ask(opened):
        doors.change(place.project, {inspection_region.KEY: None})
        monkeypatch.setattr(release_gate, "AUTOMATIC_PASS", opened)
        said = place.api.post(f"{place.base}/models/{doors.MODEL}/predict",
                              files=dict(file=("part.png", place.picture(), "image/png"))).raise_for_status().json()
        return said["verdict"], said.get("reason"), said["heldModelGood"]

    before, now = ask(True), ask(False)
    assert now == (before if meanwhile else ("REVIEW", HELD, True))
    assert before[0] == ("REVIEW" if meanwhile else "OK") and reason_message(HELD) == SENTENCE


def test_an_evaluation_keeps_the_models_own_word():
    """The scores an evaluation counts misses with are not made re-checks: ``_predict`` has no lock, only its exit to a
    person has one (``routes.predict``, above), and an inspection has the invariant."""
    import ast
    import inspect as source

    from backend.api.v2 import acceleration, enhancement_audit, field_learning, routes, training_options

    for evaluates in (acceleration, enhancement_audit, field_learning, training_options):
        named = {node.attr for node in ast.walk(ast.parse(source.getsource(evaluates))) if isinstance(node, ast.Attribute)}
        assert "enforce" not in named, evaluates.__name__
        # ... and none of them saves a decision, queues a notice or makes a copy.
        assert not named & {"run_record", "queue_notice", "announce", "sorted_copy", "copy_watch_results", "record_line"}, evaluates.__name__
    assert "enforce" not in {node.attr for node in ast.walk(ast.parse(source.getsource(routes._predict)))
                             if isinstance(node, ast.Attribute)}


# ---------------------------------------------------------------- T8: the text-reading package

STUB = '''
import numpy as np
def get_available_providers(): return ["CPUExecutionProvider"]
class SessionOptions: pass
class InferenceSession:
    def __init__(self, *args, **kw): pass
    def get_providers(self): return ["CPUExecutionProvider"]
    def run(self, _, feeds):   # reads the letter A with certainty
        probs = np.zeros((1, 1, 3), dtype=np.float32); probs[0, 0, 1] = 1.
        return [probs]
'''


def _package(server, tmp_path, monkeypatch, **recipe):  # noqa: F811
    """The package the server hands out for a reader of one place, unpacked; the model files are stand-ins."""
    for name in ocr_runtime.files("mobile", "mobile"):
        (tmp_path / name).write_bytes(name.encode())
    (tmp_path / "rec.yml").write_text("PostProcess:\n  character_dict: [A]\n", encoding="utf-8")
    monkeypatch.setattr(ocr_family, "assets", lambda: tmp_path)
    monkeypatch.setattr(ocr_runtime, "load", lambda *args: (None, None, None))
    monkeypatch.setattr(ocr_family.store, "job_entry", lambda *args: {})
    monkeypatch.setattr(ocr_family, "read", lambda *args: dict(
        automatic=False, size=[8, 8], regions=[dict(box=[0, 0, 8, 8], rule=dict(expected="A"))], threshold=.5,
        policyVersion=3, provider="CPUExecutionProvider", **recipe))
    monkeypatch.setattr(ocr_family, "model_reference", lambda *args: "문자 모델")
    answer = ocr_family.package(dict(models_dir=str(tmp_path)), "job_reader")
    folder = tmp_path / "unpacked"
    with zipfile.ZipFile(answer.path) as archive:
        archive.extractall(folder)
    os.unlink(answer.path)
    return folder


def _run(folder, picture, **changes):
    """The unpacked package as its reader runs it: ``python predict.py photo`` in a process of its own."""
    import hashlib

    stub = folder.parent / "stub"
    stub.mkdir(exist_ok=True)
    (stub / "onnxruntime.py").write_text(STUB, encoding="utf-8")
    code = (folder / "predict.py").read_text(encoding="utf-8")
    for name, digest in ocr_runtime.ASSETS.items():   # the stand-ins are not the pinned model files
        code = code.replace(digest, hashlib.sha256((folder / name).read_bytes()).hexdigest())
    (folder / "predict.py").write_text(code, encoding="utf-8")
    recipe = json.loads((folder / "recipe.json").read_text(encoding="utf-8"))
    kept = {key: value for key, value in dict(recipe, **changes).items() if value != "missing"}
    (folder / "recipe.json").write_text(json.dumps(kept), encoding="utf-8")
    photo = folder.parent / "photo.png"
    photo.write_bytes(picture)
    done = subprocess.run([sys.executable, str(folder / "predict.py"), str(photo)], capture_output=True, text=True,
                          env=dict(os.environ, PYTHONPATH=str(stub)), timeout=60)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def _square():
    from PIL import Image

    out = io.BytesIO()
    Image.new("RGB", (8, 8), "white").save(out, "PNG")
    return out.getvalue()


def test_the_text_reading_package_answers_no_final_pass(server, tmp_path, monkeypatch):  # noqa: F811
    folder = _package(server, tmp_path, monkeypatch)
    assert json.loads((folder / "recipe.json").read_text(encoding="utf-8"))["suspendOK"] is True
    guide = (folder / "README.txt").read_text(encoding="utf-8")
    assert "이번 버전의 묶음은 합격을 내지 않습니다. 모든 위치가 맞아도 verdict는 REVIEW입니다." in guide and "OK(합격)" not in guide
    opened = _run(folder, _square(), suspendOK=False)
    assert (opened["verdict"], opened["reason"], [r["verdict"] for r in opened["readings"]]) == ("OK", None, ["OK"])
    for value in (True, "missing", None, 0, "false"):
        held = _run(folder, _square(), suspendOK=value)
        assert held == dict(opened, verdict="REVIEW", reason=CODE), value
    wrong = _run(folder, _square(), suspendOK=True, regions=[dict(box=[0, 0, 8, 8], rule=dict(expected="B"))])
    assert (wrong["verdict"], wrong["reason"]) == ("NG", None)
    assert _run(folder, b"no picture")["processingError"] == "ocr_engine_error"
    assert release_gate.AUTOMATIC_PASS_CODE == CODE


def test_the_text_reading_package_of_a_release_that_opens_passes_gives_none_either(server, tmp_path, monkeypatch, values):  # noqa: F811
    """As every other package (``packages.py``): what leaves the server has no person who looks at a re-check."""
    values(True)
    folder = _package(server, tmp_path, monkeypatch)
    assert json.loads((folder / "recipe.json").read_text(encoding="utf-8"))["suspendOK"] is True
    assert "OK(합격)" not in (folder / "README.txt").read_text(encoding="utf-8")


# ---------------------------------------------------------------- T9: the gate

VERIFIED = dict(field_evidence.empty(), caught=500)


@pytest.mark.parametrize("change,field,reason", [
    ({}, VERIFIED, None),
    ({}, field_evidence.empty(), "miss_bound_exceeded"),
    (dict(storedPassHeld=True), VERIFIED, "stored_evaluation_required"),
    (dict(driftHeld=True), VERIFIED, "drift_hold"),
    (dict(designationMismatch=True), VERIFIED, "model_not_designated"),
    (dict(inputsKnown=False), VERIFIED, "unverifiable_inputs"),
    (dict(reentryAt=5.), VERIFIED, field_evidence.REENTRY_REASON),
    ({}, dict(VERIFIED, pendingDeadline=1.), "overdue_audit"),
    ({}, dict(VERIFIED, observedPassMiss=True, missed=1), "unmeasured_pass_miss"),
])
def test_the_lock_fills_only_an_empty_reason_of_the_gate(change, field, reason, values):
    settings = dict(config(), **change)
    locked = field_evidence.permission(settings, field, at=1e9)
    values(True)
    opened = field_evidence.permission(settings, field, at=1e9)
    assert opened["reason"] == reason
    if reason:
        assert locked == opened
        return
    assert opened["verified"] and not opened["reviewAllNormal"]
    assert locked == dict(opened, reason=CODE, reviewAllNormal=True, verified=False, additionalZeroMissDefectsNeeded=None)
    assert field_evidence.held_by_release_only(locked) and not field_evidence.held_on_evidence(locked)


@pytest.mark.parametrize("facts", (dict(reason=None, reviewAllNormal=False), None), ids=("no field rule", "gate of the field evidence"))
@pytest.mark.parametrize("criterion,reason", [
    (dict(rule="stored_evaluation"), CODE),
    (dict(rule="held"), "stored_evaluation_required"),
    (dict(rule="stored_evaluation", regionHold=inspection_region.CHANGED_REASON), inspection_region.CHANGED_REASON),
])
def test_the_gate_that_is_shown_names_the_evaluation_and_the_region_before_the_lock(facts, criterion, reason, values):
    facts = facts or field_evidence.permission(config(), VERIFIED)
    shown = designation.describe_field_policy(facts, criterion)
    assert (shown["reason"], shown["reviewAllNormal"], shown["verified"]) == (reason, True, False)
    values(True)
    if reason == CODE:
        assert not designation.describe_field_policy(dict(reason=None, reviewAllNormal=False), criterion)["reviewAllNormal"]


def test_the_sentence_of_a_held_candidate(values):
    assert MESSAGES[CODE] == SENTENCE
    assert reason_message(HELD) == reason_message(HELD, dict(reason=CODE)) == SENTENCE
    assert reason_message(HELD, dict(reason="miss_bound_exceeded")) == MESSAGES["miss_bound_exceeded"] + " " + SENTENCE
    assert reason_message("low_confidence") == MESSAGES["low_confidence"]
    values(True)
    assert reason_message(HELD) == MESSAGES[HELD] != SENTENCE


# ---------------------------------------------------------------- T9: the same work on both values

class Ledger:
    """One rule of field evidence over a series of photos and answers, with the clock and the draw fixed."""

    def __init__(self, directory, monkeypatch, values):
        self.monkeypatch, self.values, self.now, self.drawn = monkeypatch, values, 1_800_000_000., 0
        self.directory = directory
        self.directory.mkdir()
        monkeypatch.setattr(field_evidence, "time", SimpleNamespace(time=lambda: self.now))
        monkeypatch.setattr(field_evidence, "secrets", SimpleNamespace(token_hex=self.token))
        self.config = dict(config(), percent=50)
        with decision_records.connection(directory) as db:
            db.execute("insert into mes.hook values (1, '', '')")

    def token(self, size):
        self.drawn += 1
        return f"{self.drawn:0{size * 2}x}"

    def seed(self, count):
        with decision_records.connection(self.directory) as db:
            seed_catches(db, self.config, count)

    def work(self):
        """Forty candidates; every third is answered, two of the answers find a defect. Returns what each photo got."""
        routed = []
        with decision_records.connection(self.directory) as db:
            for number in range(40):
                self.now += 60
                item = inspect(db, self.config, f"p{number:03}", group=f"new-{number}", passed=True, score=.1)
                a = item["fieldAssignment"]
                routed.append((field_evidence.route("OK", a) or dict(verdict="OK"))["verdict"])
                if number % 3 == 0:
                    confirm(db, item, "NG" if number in (9, 21) else "OK")
        return routed

    def kept(self):
        with decision_records.connection(self.directory) as db:
            field = field_evidence.read(db, self.config["key"])
            rows = [json.loads(body) for body, in db.execute("select body from mes.decisions order by id")]
            return SimpleNamespace(
                field=field, gate=field_evidence.permission(self.config, field, at=self.now), rows=rows,
                draws={r["decisionId"]: tuple(r["fieldAssignment"][k] for k in ("seed", "draw", "stream", "auditDeadline"))
                       for r in rows},
                passes=[r["decisionId"] for r in rows if r["fieldAssignment"]["automaticPass"]],
                opened=[r["decisionId"] for r in rows if r.get("fieldOpenedAt")],
                units=db.execute("select * from mes.field_units").fetchall(),
                notices=[json.loads(b)["type"] for b, in db.execute("select body from mes.field_notices order by id")],
                queue=db.execute("select body from mes.outbox order by id").fetchall())


def _both(tmp_path, monkeypatch, values, *, seed, seeded_open):
    found = {}
    for opened in (True, False):
        with monkeypatch.context() as one:
            ledger = Ledger(tmp_path / str(opened), one, values)
            values(True if seeded_open else opened)
            ledger.seed(seed)
            values(opened)
            routed = ledger.work()
            found[opened] = ledger.kept()
            found[opened].routed = routed
    return found[True], found[False]


def _misses(kept):
    """Every miss a person confirmed. One outside the sample is counted among them and again as ``unsampledDefects``,
    where the rule was open: a held one draws no sample."""
    return kept.field["missed"]


NEEDED = field_evidence.needed(0, 0, config()["target"])


def test_a_rule_that_was_held_is_the_same_record_for_record(tmp_path, monkeypatch, values):
    opened, locked = _both(tmp_path, monkeypatch, values, seed=3, seeded_open=False)
    assert vars(locked) == vars(opened)
    assert set(locked.routed) == {"REVIEW"} and _misses(locked) == 2 and not locked.passes


def test_a_rule_opened_by_an_earlier_version_keeps_its_draw_and_every_candidate_goes_to_a_person(tmp_path, monkeypatch, values):
    opened, locked = _both(tmp_path, monkeypatch, values, seed=NEEDED, seeded_open=True)
    assert "OK" in opened.routed and opened.passes and locked.passes == []
    assert set(locked.routed) == {"REVIEW"}
    assert locked.draws == opened.draws and {stream for _, _, stream, _ in locked.draws.values()} >= {"audit", "unsampled"}
    assert any(deadline for _, _, _, deadline in locked.draws.values())
    assert _misses(locked) == _misses(opened) == 2
    assert locked.field["pendingDeadline"] == opened.field["pendingDeadline"]


def test_a_rule_that_would_open_now_records_no_opening_and_sends_no_word_of_one(tmp_path, monkeypatch, values):
    opened, locked = _both(tmp_path, monkeypatch, values, seed=NEEDED, seeded_open=False)
    assert "field_gate_opened" in opened.notices and opened.opened and opened.units[0][1] == 1
    assert "field_gate_opened" not in locked.notices and not locked.opened and locked.units[0][1] == 0
    assert not any("field_gate_opened" in body for body, in locked.queue)
    assert {stream for _, _, stream, _ in list(locked.draws.values())} == {"held"}
    assert _misses(locked) == _misses(opened) == 2
    assert set(locked.routed) == {"REVIEW"} and locked.passes == []


def test_a_miss_in_the_sample_stops_the_model_and_is_told_on_both_values(tmp_path, monkeypatch, values):
    found = []
    for opened in (True, False):
        with monkeypatch.context() as one:
            ledger = Ledger(tmp_path / str(opened), one, values)
            ledger.config["percent"] = 100
            values(True)
            ledger.seed(NEEDED)
            values(opened)
            with decision_records.connection(ledger.directory) as db:
                item = inspect(db, ledger.config, "p1", group="new", passed=True, score=.1)
                assert item["fieldAssignment"]["stream"] == "audit"
                confirm(db, item, "NG")
            kept = ledger.kept()
            found.append((kept.gate, kept.field, kept.notices))
    assert found[0] == found[1]
    assert found[1][0]["reason"] == "confirmed_pass_miss" and "field_pass_miss" in found[1][2]


def test_a_gate_opened_by_stale_figures_is_still_reported_as_closed(tmp_path, values):
    """The recount at the first start tells the administrator that stored figures were wrong. The lock neither hides
    that nor makes a correct figure look wrong."""
    for wrong in (True, False):
        directory = tmp_path / str(wrong)
        directory.mkdir()
        values(True)
        settings = config()
        with decision_records.connection(directory) as db:
            seed_catches(db, settings, 2 if wrong else NEEDED)
            if wrong:
                db.execute("update mes.field_summary set body=json_set(body,'$.caught',500)")
            db.execute("delete from mes.field_repairs where name=?", (field_evidence.RECOUNT_REASON,))
            db.execute("delete from mes.field_recounts")
            db.commit()
        values(False)
        with decision_records.connection(directory) as db:
            field_evidence._recount_stored_evidence(db)
            told = field_evidence.latest_recount(db)
        assert (told or {}).get("gatesClosed") == (1 if wrong else None)


def test_the_recount_command_reads_a_gate_of_an_earlier_version_as_no_damage(tmp_path, values):
    """The command runs in a process of its own, on the shipped values, over a gate an earlier version stored open."""
    def recount():
        found = subprocess.run([sys.executable, "scripts/rebuild/recompute_field_evidence.py", str(tmp_path)],
                               capture_output=True, text=True, timeout=60)
        return found.returncode, found.stdout.strip().splitlines()[-1]

    values(True)
    settings = config()
    with decision_records.connection(tmp_path) as db:
        seed_catches(db, settings, NEEDED)
        stored = json.loads(db.execute("select gate from mes.field_policy where key=?", (settings["key"],)).fetchone()[0])
    assert stored["verified"] and not stored["reviewAllNormal"]
    assert recount() == (0, "0 mismatches")
    with decision_records.connection(tmp_path) as db:   # a figure that is really wrong is still told
        db.execute("update mes.field_policy set gate=? where key=?",
                   (json.dumps(dict(stored, independentDefects=stored["independentDefects"] + 1)), settings["key"]))
    assert recount() == (1, "1 mismatches")
