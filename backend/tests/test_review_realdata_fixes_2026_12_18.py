"""Tests of the fixes for the independent review of the real-data cross-check fixes (2026-12-18).

They began as strict-xfail reproductions of R1 to R12 and S1 to S6 (docs/rebuild/review-realdata-fixes-2026-12-18.md) and are
ordinary tests now. Each states what the product must do under the rule "a defective part must never pass; extra
review is acceptable".

A setup step that does not hold raises ``Harness`` (not an assertion), so a broken setup shows up as an error and
never as a pass.
"""
import io
import json
import time
from pathlib import Path

import pytest
from PIL import Image

from backend.api.v2 import designation, exception_policy, field_evidence as evidence, inspection, store
from backend.api.v2 import progress_estimate as pe
from backend.tests.evaluation_record import with_measured_files
from backend.tests.test_api_v2 import (create, installed_optional_task_engines, png, server,  # noqa: F401  (fixtures)
                                       wait)
from backend.tests.test_operating_model import _project, mark_designated


class Harness(RuntimeError):
    """The reproduction's own setup did not hold."""


def must(condition, message):
    if not condition:
        raise Harness(str(message))


def _designated(app, api, name, task, model, **job):
    pid = create(api, name, task)
    project = _project(app, pid)
    (Path(project["models_dir"]) / model).mkdir(parents=True)
    with store.transaction(project) as state:
        store.add_job(state, model, "training", last_state="done", **job)
    mark_designated(app.state.project_dir, pid, model)
    return pid, project


def _facts(defects, missed, locations=None):
    return dict(split="test", total=defects * 2, defects=defects, missed=missed, overcalls=0, missedLocations=locations)


def _stored_exception(model):
    """What an earlier version wrote for a manager's written exception (still the stored shape)."""
    return dict(modelId=model, enabled=True, reason="이전 버전에서 허용", writtenReason="이전 버전에서 허용",
                actor="manager", at=1.0, ruleRevision=0, regionDigest=None)


def _terminal(api, run):
    for _ in range(400):
        data = api.get(run).json()
        if data.get("state") in ("completed", "aborted", "failed"):
            return data
        time.sleep(0.02)
    raise Harness(data)


# --- R1: a stored exception still passes photos where no field assignment exists -------------------------------------

def test_a_stored_exception_never_passes_a_text_reading_photo(server, tmp_path, monkeypatch,
                                                              installed_optional_task_engines):  # noqa: F811
    app, api = server
    model = "job_reader"
    pid, project = _designated(app, api, "문자 읽기 저장 예외", "text_reading", model, ocr=True)
    base = f"/api/v2/projects/{pid}"
    source = tmp_path / "input"
    source.mkdir()
    for name in ("a.png", "b.png"):
        (source / name).write_bytes(png(40, 3))
    folders = tmp_path / "folders.json"
    folders.write_text(json.dumps({"input": {"camera": str(source)}, "output": {}}), encoding="utf-8")
    monkeypatch.setenv("MODU_INSPECTION_FOLDERS", str(folders))
    monkeypatch.setenv("MODU_INSPECTION_ROOTS", str(source))
    monkeypatch.setattr(inspection.routes, "_model", lambda *args, **kwargs: {})
    monkeypatch.setattr(inspection.routes, "_predict", lambda *args, **kwargs: dict(
        readings=[dict(text="A1", confidence=.99)], confidence=.99, verdict="OK"))

    def verdicts():
        submitted = api.post(f"{base}/models/{model}/inspections/folder", json={"folder": "camera"})
        must(submitted.status_code == 202, submitted.text)
        run = f"{base}/inspections/{submitted.json()['id']}"
        summary = _terminal(api, run)
        must(summary["state"] == "completed" and summary["processed"] == 2, summary)
        return sorted(item["verdict"] for item in api.get(run + "/photos").json()["items"])

    # Control: without any stored release the pass candidates are held for a person.
    must(verdicts() == ["REVIEW", "REVIEW"], "control: a text-reading pass candidate is held without an exception")
    # A project that reaches the running server with a release written by an earlier version (the withdrawal runs
    # only at start-up, in migrate_all; a project restored or opened later, or one whose migration raised, keeps it).
    with store.transaction(project) as state:
        state["autoPassException"] = _stored_exception(model)
    must(exception_policy.refusal(project)[0] == "exception_unavailable", "text reading has no exception")
    assert "OK" not in verdicts(), "a stored manager exception passed text-reading photos automatically"


# --- R2, R3, R8: no model type has an exception (the decision of 2026-12-18) ----------------------------------------

@pytest.mark.parametrize("task", ["detection", "segmentation"])
def test_upgrade_turns_off_a_stored_spatial_exception_and_counts_it(server, monkeypatch, task):
    """An exception an earlier version stored for a detection or segmentation model is turned off, whatever the saved
    evaluation says (R2 case 1: it used to survive when the evaluation had missed a defect), and counted."""
    app, api = server
    model = "job_stale_detector"
    pid, project = _designated(app, api, "검출 저장 예외", task, model)
    for facts in (_facts(12, 2), _facts(40, 0), None):
        monkeypatch.setattr(designation, "stored_pass_facts", lambda *args, facts=facts, **kw: dict(facts) if facts else None)
        with store.transaction(project) as state:
            state["autoPassException"] = _stored_exception(model)
            state.pop("exceptionWithdrawal", None)
        designation.initialize_pass_policy(project)
        before = api.get(f"/api/v2/projects/{pid}/operations-status").json()["passCriterion"]
        assert before["rule"] != "manager_exception", before        # a stored exception is not read at all
        assert designation.reconcile_pass_policy(project) is True
        assert designation.reconcile_pass_policy(project) is False      # idempotent
        state = store.read_state(project)
        assert "autoPassException" not in state and state["exceptionWithdrawal"]["releases"] == 1
        status = api.get(f"/api/v2/projects/{pid}/operations-status").json()
        assert status["exceptionWithdrawal"]["releasesWithdrawn"] == 1, status["exceptionWithdrawal"]
        criterion = status["passCriterion"]
        assert criterion["exceptionAvailable"] is False and criterion["exceptionEnabled"] is False
        assert criterion["rule"] == ("stored_evaluation" if facts and facts["defects"] >= 30 and not facts["missed"] else "held")


@pytest.mark.parametrize("task", ["detection", "segmentation", "anomaly", "classification"])
def test_an_exception_is_refused_in_every_type_whatever_the_evaluation_shows(server, monkeypatch, task):
    """R2 case 2 and R3: the exception cannot be allowed for a clean evaluation, for one that missed a defect, for one
    that did not find defect locations, or for none at all. There is no evidence that would allow it."""
    app, api = server
    model = "job_no_exception"
    pid, project = _designated(app, api, "예외 거부", task, model)
    base = f"/api/v2/projects/{pid}"
    shown = {}
    monkeypatch.setattr(designation, "stored_pass_facts", lambda *args, **kwargs: dict(shown) if shown else None)
    code = "exception_miss_bound_exceeded" if task == "classification" else "exception_unavailable"
    for facts in (_facts(40, 0), _facts(12, 2), _facts(40, 0, locations=7), None):
        shown.clear()
        shown.update(facts or {})
        status = api.get(base + "/operations-status").json()
        assert status["passCriterion"]["exceptionAvailable"] is False and status["passCriterion"]["exceptionNotice"]
        for answer in (
            api.put(base + "/pass-criterion", json=dict(
                expectedModelId=model, expectedRevision=status["passCriterionRevision"], allowException=True,
                reason="평가를 확인했습니다.", confirmation="자동 합격 허용")),
            api.put(base + "/operations-status/pass-criterion", json=dict(
                expectedModelId=model, expectedRevision=status["passCriterionRevision"], allowException=True,
                reason="평가를 확인했습니다.", confirmation="자동 합격 허용")),
        ):
            assert answer.status_code == 409 and answer.json()["code"] == code, (task, facts, answer.text)
    assert "autoPassException" not in store.read_state(project)


# --- R4: the miss-rate target is never looser than the shipped default ----------------------------------------------

def test_a_miss_rate_target_looser_than_the_default_is_refused_and_a_stricter_one_is_free(server):
    _, api = server
    pid = create(api, "목표 완화 거부", "classification")
    base = f"/api/v2/projects/{pid}"
    loose = api.patch(base, json={"missRateTarget": .5})
    assert loose.status_code == 422 and loose.json()["code"] == "miss_rate_target_too_loose", loose.text
    assert api.patch(base, json={"missRateTarget": .0501}).status_code == 422
    assert api.patch(base, json={"missRateTarget": .02}).json()["missRateTarget"] == .02
    assert api.patch(base, json={"missRateTarget": .05}).json()["missRateTarget"] == .05
    created = api.post("/api/v2/projects", json=dict(name="느슨한 목표로 만들기", task="classification", missRateTarget=.3))
    assert created.status_code == 422 and created.json()["code"] == "miss_rate_target_too_loose"


@pytest.mark.usefixtures("opened_release")
def test_a_looser_target_stored_earlier_is_never_in_force_is_reset_on_upgrade_and_closes_the_gate(server, tmp_path):
    app, api = server
    model = "job_loose_target"
    pid, project = _designated(app, api, "저장된 느슨한 목표", "classification", model)
    with store.transaction(project) as state:
        state["missRateTarget"] = .5
    state = store.read_state(project)
    assert store.miss_rate_target(state) == .05                  # not in force even before the reset runs
    held = dict(independentDefects=3, independentMisses=0, missRateUpper95=.63, threshold=.9, effectiveThreshold=.9,
                reason="miss_bound_exceeded", normalLabel="OK")
    config = evidence.configuration(model, held, state)
    assert config["target"] == .05
    assert evidence.permission(config, dict(evidence.empty(), caught=7))["reviewAllNormal"]      # 7 catches: only .5 allows
    assert not evidence.permission(config, dict(evidence.empty(), caught=97))["reviewAllNormal"]

    # A gate that was persisted open on the looser target is closed by the reset.
    from backend.api.v2 import decision_records as ledger
    directory = store.v2_dir(project)
    with ledger.connection(directory) as db:
        loose = dict(config, target=.5)
        evidence.persist_policy(db, loose, dict(evidence.empty(), caught=7))
        assert json.loads(db.execute("select gate from mes.field_policy where key=?", (config["key"],)).fetchone()[0])[
            "reviewAllNormal"] is False
    assert designation.reset_loose_miss_target(project) == .5
    assert designation.reset_loose_miss_target(project) is None           # idempotent
    state = store.read_state(project)
    assert "missRateTarget" not in state and state["missTargetReset"]["previous"] == .5
    with ledger.connection(directory) as db:
        gate = json.loads(db.execute("select gate from mes.field_policy where key=?", (config["key"],)).fetchone()[0])
    assert gate["reviewAllNormal"] is True, gate
    status = api.get(f"/api/v2/projects/{pid}/operations-status").json()
    assert status["missTargetReset"]["previousTarget"] == .5 and status["missTargetReset"]["target"] == .05, status


# --- R5: the candidate search starts scratch detection models without the confirmation, and refuses it when given ---

def _ready_detection(api, name, monkeypatch):
    # A stand-in training engine, so that the answer does not depend on MODU_GETITUNE_PYTHON being set on this machine:
    # the start checks (confirmation included) run the same everywhere and nothing is trained.
    from backend.api.v2 import routes

    monkeypatch.setattr(routes, "_getitune_device", lambda *args, **kwargs: "cpu")
    pid = create(api, name, "detection")
    base = f"/api/v2/projects/{pid}"
    files = [("files", (f"{i}.png", png(30 + i, i), "image/png")) for i in range(12)]
    upload = api.post(base + "/imports", files=files)
    must(upload.status_code == 202, upload.text)
    must(wait(api, pid, upload.json()["id"])["state"] == "done", "import")
    api.post(base + "/labels", json={"name": "pit"}).raise_for_status()
    for i, photo in enumerate(api.get(base + "/photos").json()["items"]):
        boxes = [dict(id="one", cls="pit", x=3, y=3, w=20, h=20)] if i % 2 else []
        api.put(f"{base}/photos/{photo['id']}/annotation",
                json=dict(revision=0, reviewed=True, boxes=boxes)).raise_for_status()
    must(api.get(base + "/training/estimate").json()["designationBlocker"],
         "an approved pretrained file is registered here: nothing to confirm")
    control = api.post(base + "/training", json={"speed": "fast"})
    must(control.status_code == 409 and control.json()["code"] == "confirmation_required", control.text)
    return base


def _stop_at_submit(monkeypatch):
    """Stop the search right after the start checks (the confirmation gate is the last of them), before a job is made."""
    from backend.api.v2 import routes
    from backend.api.v2.errors import ApiV2Error

    def stop(*args, **kwargs):
        raise ApiV2Error(409, "stopped_by_test", "시험이 학습 시작 전에 멈췄습니다.")

    monkeypatch.setattr(routes, "_refuse_while_busy", stop)


def test_the_candidate_search_also_asks_for_the_pretrained_confirmation(server, monkeypatch):
    _, api = server
    base = _ready_detection(api, "후보 시험 확인 없음", monkeypatch)
    _stop_at_submit(monkeypatch)
    answer = api.post(base + "/training/search", json={"maxRuns": 2})
    assert answer.json().get("code") == "confirmation_required", (answer.status_code, answer.json().get("code"))


def test_the_candidate_search_accepts_the_confirmation_the_screen_sends(server, monkeypatch):
    _, api = server
    base = _ready_detection(api, "후보 시험 확인 전송", monkeypatch)
    _stop_at_submit(monkeypatch)
    # web/src/api/http/index.ts startSearch posts the whole input, confirmations included, when it is not automatic.
    answer = api.post(base + "/training/search", json={"maxRuns": 2, "confirmations": ["pretrained_required"]})
    assert answer.json().get("code") == "stopped_by_test", (answer.status_code, answer.text[:200])


# --- R6: the same picture saved again is not seen as the same photo --------------------------------------------------

def _resaved(data):
    """The same pixels in a different file (what a viewer or a copy tool writes when it saves a photo again)."""
    with Image.open(io.BytesIO(data)) as image:
        buffer = io.BytesIO()
        image.save(buffer, "PNG", compress_level=1)
    must(buffer.getvalue() != data, "the re-saved file must differ in bytes")
    with Image.open(io.BytesIO(data)) as first, Image.open(io.BytesIO(buffer.getvalue())) as second:
        must(first.tobytes() == second.tobytes(), "the re-saved file must keep the pixels")
    return buffer.getvalue()


def test_the_same_pixels_saved_again_under_two_class_names_block_the_training(server):
    _, api = server
    pid = create(api, "다시 저장한 모순 이름표")
    base = f"/api/v2/projects/{pid}"
    entries = [("OK", f"ok-{i}.png", png(dot=i)) for i in range(10)]
    entries += [("NG", f"ng-{i}.png", png(dot=100 + i)) for i in range(5)]
    entries.append(("OK", "ng-resaved.png", _resaved(png(dot=100))))      # the pixels of ng-0.png, named under OK
    files = [("files", (name, data, "image/png")) for _, name, data in entries]
    paths = [f"data/{label}/{name}" for label, name, _ in entries]
    job = api.post(base + "/imports", files=files, data={"relativePaths": paths})
    must(job.status_code == 202, job.text)
    must(wait(api, pid, job.json()["id"])["state"] == "done", "import")
    must(len(api.get(base + "/photos").json()["items"]) == 16, "all sixteen photos are in the project")
    answer = api.post(base + "/training/preflight", json={"speed": "fast"})
    assert answer.status_code == 409 and answer.json()["code"] == "conflicting_duplicates", answer.status_code


# --- R7: the remaining time is thrown away at every epoch boundary ---------------------------------------------------

def _classification_reports(epochs, batches):
    """(epoch, step) as the status file holds them for the classification trainer: every batch report names the
    epoch under way (1-based) and the batch (1-based); the epoch-end report keeps both."""
    for epoch in range(1, epochs + 1):
        for step in range(1, batches + 1):
            yield epoch, step
        yield epoch, batches           # on_epoch_end: current_epoch stays, current_step is not reset


def test_training_progress_never_goes_backwards_and_keeps_its_pace_across_epochs():
    epochs, batches = 5, 20
    fractions = [pe.fraction_of(dict(epochs=epochs, epoch=epoch, step=step, steps=batches))
                 for epoch, step in _classification_reports(epochs, batches)]
    backwards = [(round(a, 3), round(b, 3)) for a, b in zip(fractions, fractions[1:]) if b < a - 1e-9]
    key = ("review", "r7")
    pe.forget(key)
    bases = []
    for second, (epoch, step) in enumerate(_classification_reports(epochs, batches)):
        view = dict(state="running", stage="training", elapsedSeconds=float(second), epoch=epoch, epochs=epochs,
                    step=step, steps=batches)
        bases.append(pe.training(view, None, key=key, now=float(second))["basis"])
    pe.forget(key)
    must("pace" in bases, "a steady one-second step gives a paced estimate at some point")
    first = bases.index("pace")
    lost = [index for index in range(first, len(bases) - batches) if bases[index] != "pace"]
    assert not backwards, backwards[:3]
    assert not lost, f"the paced estimate was dropped {len(lost)} times after it was first given"


# --- R8: the notice that refuses the exception sends the person to a step that cannot help -------------------------

def test_the_refusal_after_a_second_evaluation_does_not_ask_for_another_evaluation(server, monkeypatch):
    from backend.api.v2 import training_options

    app, api = server
    model = "job_evaluated_again"
    pid, project = _designated(app, api, "다시 평가한 모델", "detection", model)
    saved = dict(split="val", defectivePhotos=40, photosWithMatchedDefect=40, totalPhotos=80,
                 passEvidence=dict(falsePasses=0), validationPolicy=dict(counts=dict(rejected=0, total=80)))
    monkeypatch.setattr(training_options, "_saved_results", lambda *args, **kwargs: dict(saved))
    with_measured_files(project, model)
    state = store.read_state(project)
    facts = designation.stored_pass_facts(project, state, model)
    must(facts and facts["defects"] == 40 and facts["missed"] == 0, facts)
    with store.edit_job(project, model) as entry:
        entry["evaluations"] = [dict(id="again", modelId=model, evaluated=80, originalTotal=80, metrics=dict(missed=0))]
    must(designation.stored_pass_facts(project, store.read_state(project), model) is None, "facts after re-evaluation")
    notice = api.get(f"/api/v2/projects/{pid}/operations-status").json()["passCriterion"]["exceptionNotice"]
    assert "다시 평가하십시오" not in notice and "한 장도 없는" not in notice, notice


# --- R9: the group cap and the incremental evidence count disagree ----------------------------------------------------

def _sixth_look_alike(folder):
    """Five confirmed look-alike good parts, the catches that open the gate, then a sixth look-alike nobody has reviewed yet."""
    from backend.api.v2 import decision_records as ledger
    from backend.tests.test_field_evidence import confirm, inspect

    cfg = evidence.configuration("m", dict(independentDefects=12, independentMisses=0, missRateUpper95=None,
                                           threshold=.8, reason="miss_bound_exceeded"),
                                 {"fieldAuditPercent": 100, "missRateTarget": .5})
    needed = evidence.permission(cfg, evidence.empty())["additionalZeroMissDefectsNeeded"]
    folder.mkdir()
    with ledger.connection(folder) as db:
        def compared():
            stored, counted = evidence.read(db, cfg["key"]), evidence._recount(db, cfg["key"], cfg.get("reentryAt"))
            held = [evidence.permission(cfg, totals)["reviewAllNormal"] for totals in (stored, counted)]
            return dict(same=stored == counted, held=held, caught=[stored["caught"], counted["caught"]])

        for i in range(5):
            confirm(db, inspect(db, cfg, f"a{i}", visual="0000", passed=True), "OK")
        for i in range(needed):
            confirm(db, inspect(db, cfg, f"b{i:03}", group=f"part-{i}", score=.9), "NG")
        must(not evidence.permission(cfg, evidence.read(db, cfg["key"]))["reviewAllNormal"], "the gate opens")
        must(compared()["same"], "the stored summary equals a recount before the sixth photo")
        sixth = inspect(db, cfg, "c-sixth", visual="0000", passed=True)["fieldAssignment"]
        return sixth, compared()


@pytest.mark.usefixtures("opened_release")
def test_a_capped_group_keeps_the_stored_evidence_equal_to_a_recount(tmp_path, monkeypatch):
    # Control: without the cap the sixth photo joins its group, the summary is recounted and the gate is held.
    monkeypatch.setattr(evidence, "BUNDLE_PHOTO_CAP", 10**6)
    joined, uncapped = _sixth_look_alike(tmp_path / "uncapped")
    must(not joined["newBundle"] and uncapped == dict(same=True, held=[True, True], caught=[0, 0]), uncapped)
    monkeypatch.setattr(evidence, "BUNDLE_PHOTO_CAP", 5)
    sixth, capped = _sixth_look_alike(tmp_path / "capped")
    must(sixth["newBundle"] and sixth["linkedBundles"] and sixth["stream"] == "audit", sixth)
    assert capped["same"] and capped["held"] == [True, True], capped


@pytest.mark.usefixtures("opened_release")
def test_stored_evidence_equals_a_recount_after_every_step_with_the_cap_on(tmp_path):
    """The property behind R9: whatever the order of photos, look-alikes, confirmations and withdrawals, the stored
    summary is what a fresh recount of the records gives, and the gate it feeds is the same."""
    import random
    from backend.api.v2 import decision_records as ledger
    from backend.tests.test_field_evidence import confirm, inspect

    # The target is the default 5%: the walk starts with the gate already open on the confirmed catches it takes
    # (S5: with too few of them the gate never opened and the audit and unsampled streams were never walked).
    cfg = evidence.configuration("m", dict(independentDefects=12, independentMisses=0, missRateUpper95=None,
                                           threshold=.8, reason="miss_bound_exceeded"),
                                 {"fieldAuditPercent": 100})
    rows, chance = [], random.Random(20261218)
    needed = evidence.permission(cfg, evidence.empty())["additionalZeroMissDefectsNeeded"]
    with ledger.connection(tmp_path) as db:
        for i in range(needed):
            confirm(db, inspect(db, cfg, f"open{i:03}", group=f"open-{i}", score=.9), "NG")
        must(not evidence.permission(cfg, evidence.read(db, cfg["key"]))["reviewAllNormal"], "the gate is open")
        for step in range(120):
            ident = f"p{step:03}"
            look_alike = chance.random() < .6
            row = inspect(db, cfg, ident, group=None if look_alike else f"part-{step}",
                          visual="0000" if look_alike else f"{step:04x}", passed=chance.random() < .7,
                          score=.9)
            rows.append(row)
            if chance.random() < .5:
                target = chance.choice(rows)
                confirm(db, target, chance.choice(["NG", "OK", None]))
            stored, counted = evidence.read(db, cfg["key"]), evidence._recount(db, cfg["key"], cfg.get("reentryAt"))
            stored.pop("_otherStops", None)
            assert stored == counted, (step, stored, counted)
            assert (evidence.permission(cfg, stored)["reviewAllNormal"]
                    == evidence.permission(cfg, counted)["reviewAllNormal"])
        assert max(r["fieldAssignment"]["bundle"] and
                   db.execute("select n from mes.field_bundle_size where key=? and bundle=?",
                              (cfg["key"], r["fieldAssignment"]["bundle"])).fetchone()[0] for r in rows
                   ) <= evidence.BUNDLE_PHOTO_CAP


@pytest.mark.usefixtures("opened_release")
def test_upgrade_recounts_stored_evidence_and_closes_a_gate_that_no_longer_holds(tmp_path):
    """Evidence stored before the cap (or by the shortcut that skipped a recount) is rebuilt once; a gate open only on
    those figures closes, and the administrator is told how many."""
    from backend.api.v2 import decision_records as ledger
    from backend.tests.test_field_evidence import confirm, inspect

    cfg = evidence.configuration("m", dict(independentDefects=12, independentMisses=0, missRateUpper95=None,
                                           threshold=.8, reason="miss_bound_exceeded"),
                                 {"fieldAuditPercent": 100, "missRateTarget": .5})
    needed = evidence.permission(cfg, evidence.empty())["additionalZeroMissDefectsNeeded"]
    with ledger.connection(tmp_path) as db:
        for i in range(needed):
            confirm(db, inspect(db, cfg, f"b{i:03}", group=f"part-{i}", score=.9), "NG")
        assert not evidence.permission(cfg, evidence.read(db, cfg["key"]))["reviewAllNormal"]
        assert evidence.latest_recount(db) is None
        # A stored summary written before the cap: it counts a catch that the records do not support.
        stale = dict(evidence.read(db, cfg["key"]))
        stale.pop("_otherStops", None)
        honest = evidence._recount(db, cfg["key"], None)
        assert stale == honest
        # (The history says it too: a good that its own record does not support counts for nothing, the next test.)
        db.execute("update mes.decisions set body=json_set(body,'$.humanVerdict','OK','$.overrideHistory[0].decision','OK') where id in "
                   "(select id from mes.decisions order by id limit 3)")
        db.execute("delete from mes.field_repairs where name=?", (evidence.RECOUNT_REASON,))
        assert evidence.read(db, cfg["key"])["caught"] == needed
    # An upgrade is a new process: it has not yet prepared this ledger. (Within one process the tables of a ledger are
    # prepared once: decision_records._sure.)
    ledger._sure.clear()
    with ledger.connection(tmp_path) as db:
        assert evidence.read(db, cfg["key"])["caught"] == needed - 3
        assert evidence.permission(cfg, evidence.read(db, cfg["key"]))["reviewAllNormal"]
        recount = evidence.latest_recount(db)
        assert recount and recount["gatesClosed"] == 1 and recount["units"] >= 1
    # Once only: a second start-up neither recounts nor adds a record.
    ledger._sure.clear()
    with ledger.connection(tmp_path) as db:
        assert db.execute("select count(*) from mes.field_recounts").fetchone()[0] == 1


@pytest.mark.usefixtures("opened_release")
def test_a_good_without_a_history_stops_the_count_at_its_photo_until_somebody_decides_it_again(tmp_path):
    """The catches count in the order in which the photos came, up to the first one that waits. A good that its own record does
    not support waits like a photo nobody has looked at: the gate closes, the evidence names that photo, and one decision on it
    brings the catches behind it back."""
    from backend.api.v2 import decision_records as ledger
    from backend.tests.test_field_evidence import confirm, inspect

    cfg = evidence.configuration("m", dict(independentDefects=12, independentMisses=0, missRateUpper95=None,
                                           threshold=.8, reason="miss_bound_exceeded"),
                                 {"fieldAuditPercent": 100, "missRateTarget": .5})
    needed = evidence.permission(cfg, evidence.empty())["additionalZeroMissDefectsNeeded"]
    with ledger.connection(tmp_path) as db:
        rows = [inspect(db, cfg, f"b{i:03}", group=f"part-{i}", score=.9) for i in range(needed + 1)]
        for row in rows:
            confirm(db, row, "NG")
        assert evidence.read(db, cfg["key"])["caught"] == needed + 1
        db.execute("update mes.decisions set body=json_set(body,'$.humanVerdict','OK') where id=?", (rows[2]["decisionId"],))
        db.execute("delete from mes.field_repairs where name=?", (evidence.RECOUNT_REASON,))
    ledger._sure.clear()
    with ledger.connection(tmp_path) as db:
        found = evidence.read(db, cfg["key"])
        assert found["caught"] == 2 and found["confirmedGood"] == 0
        assert found["waitingForReview"]["decisionId"] == rows[2]["decisionId"]
        assert evidence.permission(cfg, found)["reviewAllNormal"] and evidence.latest_recount(db)["gatesClosed"] == 1
        rows[2]["overrideHistory"] = []
        confirm(db, rows[2], "OK")
        found = evidence.read(db, cfg["key"])
        assert found["caught"] == needed and found["confirmedGood"] == 1 and not found.get("waitingForReview")
        assert not evidence.permission(cfg, found)["reviewAllNormal"]


def test_the_administrator_is_shown_how_many_gates_the_upgrade_recount_closed(server):
    from backend.api.v2 import decision_records as ledger
    app, api = server
    pid, project = _designated(app, api, "재집계 안내", "classification", "job_recount_notice")
    base = f"/api/v2/projects/{pid}/operations-status"
    assert "fieldEvidenceRecount" not in api.get(base).json() or api.get(base).json()["fieldEvidenceRecount"] is None
    with ledger.connection(store.v2_dir(project)) as db:
        db.execute("insert into mes.field_recounts values(?,?,?,?)", (time.time(), 4, 2, evidence.RECOUNT_REASON))
    notice = api.get(base).json()["fieldEvidenceRecount"]
    assert notice["units"] == 4 and notice["gatesClosed"] == 2 and "2" in notice["message"], notice


# --- R10: a single-pass training gives no remaining time it cannot keep ----------------------------------------------

def test_a_single_pass_training_shows_elapsed_time_and_no_remaining_time():
    """Anomaly detection reads each photo once and then spends most of its time in a final stage that reports nothing
    (81% of a measured training). Its steps say nothing about the end, so no number is shown at any point: while it
    runs, and in the final stage, even when an earlier training of the same kind could supply a history."""
    history, steps, before_steps = 248.0, 28, 16
    key = ("review", "r10")
    pe.forget(key)
    seen = []
    for step in range(1, steps + 1):
        second = float(before_steps + step)
        view = dict(state="running", stage="training", elapsedSeconds=second, epoch=1, epochs=1, step=step, steps=steps)
        seen.append(pe.training(view, history, key=key, now=second, single_pass=True))
    second = float(before_steps + steps + 4)
    after = pe.training(dict(state="running", stage="finishing", elapsedSeconds=second, epoch=1, epochs=1, step=steps,
                             steps=steps), history, key=key, now=second, single_pass=True)
    pe.forget(key)
    assert {item["basis"] for item in seen} == {"unmeasured"} and all(item["remainingSeconds"] is None for item in seen)
    assert seen[-1]["elapsedSeconds"] == float(before_steps + steps)
    assert after["basis"] == "finishing" and after["remainingSeconds"] is None and after["elapsedSeconds"] == second
    # A queued job and a finished one keep their own answers.
    assert pe.training(dict(state="queued"), None, single_pass=True)["basis"] == "estimating"
    assert pe.training(dict(state="done", elapsedSeconds=3.), None, single_pass=True)["basis"] == "done"


# =====================================================================================================================
# Second pass (2026-12-18): what the review of the fixes above found (S1 to S6 in the second-pass section of
# docs/rebuild/review-realdata-fixes-2026-12-18.md). They began as strict-xfail reproductions and are ordinary tests now.
# =====================================================================================================================

def _status_code(api, path):
    """The HTTP status of a GET, with a server error the test client re-raises reported as 500."""
    try:
        return api.get(path).status_code
    except Exception as error:                      # noqa: BLE001  (what a browser sees as 500)
        return f"500 ({type(error).__name__})"


# --- S1: the operation status fails after a release is turned off where no operating model is designated --------------

def test_the_operation_status_answers_after_a_release_is_turned_off_without_an_operating_model(server):
    app, api = server
    pid = create(api, "운영 모델 없는 해제", "anomaly")
    project = _project(app, pid)
    path = f"/api/v2/projects/{pid}/operations-status"
    must(_status_code(api, path) == 200, "control: the status answers before anything is turned off")
    with store.transaction(project) as state:
        state["goodOnlyStartingMode"] = "pass_while_unverified"     # a starting mode an earlier version let a manager save
    must(designation.reconcile_pass_policy(project) is True, "the stored starting mode is turned off")
    stored = store.read_state(project)
    must(stored["goodOnlyStartingMode"] == "hold_until_verified" and stored["exceptionWithdrawal"]["releases"] == 1, stored)
    assert _status_code(api, path) == 200


# --- S2: a byte-identical copy of a photo that has no pixel hash is no longer recognized -------------------------------

def _import_named(api, pid, entries):
    files = [("files", (name, data, "image/png")) for _, name, data in entries]
    paths = [f"data/{label}/{name}" for label, name, _ in entries]
    job = api.post(f"/api/v2/projects/{pid}/imports", files=files, data={"relativePaths": paths})
    must(job.status_code == 202, job.text)
    must(wait(api, pid, job.json()["id"])["state"] == "done", "import")


def _copy_under_the_other_name(app, api, name, *, earlier_version):
    """Ten OK and five NG photos, then the very file of one NG photo imported again under OK."""
    pid = create(api, name)
    _import_named(api, pid, [("OK", f"ok-{i}.png", png(dot=i)) for i in range(10)]
                  + [("NG", f"ng-{i}.png", png(dot=100 + i)) for i in range(5)])
    if earlier_version:
        # What an earlier version stored for these photos: the hash of the file only. The same holds today for a
        # photo added by the re-index of the photo folder or by the sample project.
        with store.transaction(_project(app, pid)) as state:
            must(all("pixelSha256" in photo for photo in state["photos"].values()), "imports carry the pixel hash")
            for photo in state["photos"].values():
                photo.pop("pixelSha256")
    _import_named(api, pid, [("OK", "ng-copy.png", png(dot=100))])
    answer = api.post(f"/api/v2/projects/{pid}/training/preflight", json={"speed": "fast"})
    return answer.status_code, answer.json().get("code")


def test_a_copy_of_a_photo_stored_without_a_pixel_hash_still_blocks_the_training(server):
    app, api = server
    must(_copy_under_the_other_name(app, api, "같은 파일 모순 이름표", earlier_version=False)
         == (409, "conflicting_duplicates"), "control: two imports of this version are compared")
    answer = _copy_under_the_other_name(app, api, "이전 판 사진과 같은 파일", earlier_version=True)
    assert answer == (409, "conflicting_duplicates"), answer


# --- S3: the number of releases turned off is tied to the operating model of that moment ------------------------------

def test_the_number_of_releases_turned_off_stays_after_another_model_is_designated(server):
    app, api = server
    first, second = "job_before_upgrade", "job_after_upgrade"
    pid, project = _designated(app, api, "해제 수와 모델 변경", "classification", first)
    path = f"/api/v2/projects/{pid}/operations-status"
    with store.transaction(project) as state:
        state["autoPassException"] = _stored_exception(first)
    must(designation.reconcile_pass_policy(project) is True, "the stored exception is turned off")
    must((api.get(path).json().get("exceptionWithdrawal") or {}).get("releasesWithdrawn") == 1, "shown at first")
    (Path(project["models_dir"]) / second).mkdir(parents=True)
    with store.transaction(project) as state:
        store.add_job(state, second, "training", last_state="done")
    mark_designated(app.state.project_dir, pid, second)
    shown = (api.get(path).json().get("exceptionWithdrawal") or {}).get("releasesWithdrawn")
    assert shown == 1, shown


# --- S4: an interrupted reset of a loose target is never finished ------------------------------------------------------

@pytest.mark.usefixtures("opened_release")
def test_a_target_reset_that_was_interrupted_is_finished_by_the_next_run(server, monkeypatch):
    from backend.api.v2 import decision_records as ledger
    app, api = server
    model = "job_interrupted_reset"
    pid, project = _designated(app, api, "중단된 목표 되돌림", "classification", model)
    with store.transaction(project) as state:
        state["missRateTarget"] = .5
    held = dict(independentDefects=3, independentMisses=0, missRateUpper95=.63, threshold=.9, effectiveThreshold=.9,
                reason="miss_bound_exceeded", normalLabel="OK")
    config = evidence.configuration(model, held, store.read_state(project))
    directory = store.v2_dir(project)

    def stored_gate():
        with ledger.connection(directory) as db:
            return json.loads(db.execute("select gate from mes.field_policy where key=?", (config["key"],)).fetchone()[0])

    with ledger.connection(directory) as db:
        evidence.persist_policy(db, dict(config, target=.5), dict(evidence.empty(), caught=7))
    must(stored_gate()["reviewAllNormal"] is False, "the gate is stored open under the loose target")
    rewrite = evidence.change_target

    def interrupted(*args, **kwargs):
        raise RuntimeError("interrupted")

    monkeypatch.setattr(evidence, "change_target", interrupted)
    try:
        designation.reset_loose_miss_target(project)
        must(False, "the interruption reaches the caller")
    except RuntimeError:
        pass
    monkeypatch.setattr(evidence, "change_target", rewrite)
    designation.reconcile_pass_policy(project)                 # the next start-up
    must(store.miss_rate_target(store.read_state(project)) == .05, "the target in force is the default")
    assert stored_gate()["reviewAllNormal"] is True, "the gate stored under the loose target is still open"


# --- S5: the property test added for R9 never opens the gate ------------------------------------------------------------

@pytest.mark.usefixtures("opened_release")
def test_the_recount_property_walk_reaches_an_open_gate(tmp_path, monkeypatch):
    streams = []
    assign = evidence.assign

    def recording(*args, **kwargs):
        assignment = assign(*args, **kwargs)
        streams.append(assignment["stream"])
        return assignment

    monkeypatch.setattr(evidence, "assign", recording)
    test_stored_evidence_equals_a_recount_after_every_step_with_the_cap_on(tmp_path)
    must(len(streams) >= 100, len(streams))
    assert set(streams) - {"held"}, sorted(set(streams))


# --- S6: the reset of a loose target does not list what passed under it ---------------------------------------------

@pytest.mark.usefixtures("opened_release")
def test_the_reset_of_a_loose_target_lists_the_decisions_that_passed_under_it(server):
    from backend.api.v2 import decision_records as ledger
    from backend.tests.test_field_evidence import confirm, inspect

    app, api = server
    model = "job_passed_under_loose_target"
    pid, project = _designated(app, api, "느슨한 목표에서 합격한 판정", "classification", model)
    with store.transaction(project) as state:
        state["missRateTarget"] = .5
    held = dict(independentDefects=3, independentMisses=0, missRateUpper95=.63, threshold=.9, effectiveThreshold=.9,
                reason="miss_bound_exceeded", normalLabel="OK")
    # What the earlier version worked with: the stored target itself, and one photo in a hundred drawn for audit.
    loose = dict(evidence.configuration(model, held, store.read_state(project)), target=.5, percent=1)
    passed = []
    with ledger.connection(store.v2_dir(project)) as db:
        for i in range(7):
            confirm(db, inspect(db, loose, f"catch-{i}", group=f"part-{i}", score=.1), "NG")
        must(not evidence.permission(loose, evidence.read(db, loose["key"]))["reviewAllNormal"], "open at 50%")
        for i in range(12):
            row = inspect(db, loose, f"good-{i}", group=f"good-part-{i}", passed=True, score=.95)
            if row["fieldAssignment"]["automaticPass"]:
                passed.append(row["decisionId"])
    must(passed, "at least one photo passed automatically while the loose target was in force")
    must(designation.reset_loose_miss_target(project) == .5, "the loose target is reset")
    listed = api.get(f"/api/v2/projects/{pid}").json().get("passesBeforeTightening") or []
    assert set(passed) <= set(listed), (len(passed), listed)


# --- The stored-evaluation minimum never goes below 30 defect photos, for anyone -----------------------------------------

def _criterion_change(api, pid, **fields):
    return api.put(f"/api/v2/projects/{pid}/operations-status/pass-criterion",
                   json=dict(reason="시험", expectedModelId=None, expectedRevision="0" * 64, **fields))


def test_the_minimum_for_the_stored_evaluation_is_never_below_30_and_can_be_raised(server):
    app, api = server
    pid = create(api, "최소 장수 하한", "classification")
    for value in (29, 10, 1):
        answer = _criterion_change(api, pid, minimumDefects=value, confirmation="기준 완화")
        assert (answer.status_code, answer.json()["code"]) == (422, "minimum_below_floor"), (value, answer.text)
    assert designation.minimum_defects({}) == 30 and designation.minimum_defects({"autoPassMinimumDefects": 31}) == 31
    # A value stored earlier below the floor is read as the floor, before any upgrade has put it back.
    for stored in (1, 29, 0, -5, True, "5", 12.5):
        assert designation.minimum_defects({"autoPassMinimumDefects": stored}) == 30, stored


def test_upgrade_raises_a_stored_minimum_below_the_floor_and_tells_the_administrator(server):
    app, api = server
    model = "job_low_minimum"
    pid, project = _designated(app, api, "낮게 저장된 최소 장수", "classification", model)
    with store.transaction(project) as state:
        state["autoPassMinimumDefects"] = 1
    before = store.read_state(project)
    assert designation.pass_criterion(before, model, _facts(1, 0, 0))["rule"] == "held"      # one catch is not enough
    assert designation.pass_criterion(before, model, _facts(1, 0, 0))["minimumDefects"] == 30
    assert designation.reset_low_minimum(project) == 1
    assert designation.reset_low_minimum(project) is None                                      # safe to run again
    state = store.read_state(project)
    assert "autoPassMinimumDefects" not in state and state["minimumReset"]["previous"] == 1
    assert state["passRuleRevision"] == before.get("passRuleRevision", 0) + 1                    # approvals of the old rule expire
    notice = api.get(f"/api/v2/projects/{pid}/operations-status").json()["minimumReset"]
    assert (notice["previousMinimum"], notice["minimum"]) == (1, 30) and "30장" in notice["message"], notice
    # The same step runs at every start and finds nothing more to do.
    assert designation.reconcile_pass_policy(project) is False
    assert store.read_state(project)["passRuleRevision"] == state["passRuleRevision"]
    # A manager keeps the right to raise it.
    with store.transaction(project) as current:
        current["autoPassMinimumDefects"] = 45
    assert designation.reset_low_minimum(project) is None and designation.minimum_defects(store.read_state(project)) == 45


def test_the_notices_of_an_upgrade_stay_until_an_administrator_has_acknowledged_them(server):
    app, api = server
    model = "job_acknowledged_notices"
    pid, project = _designated(app, api, "업데이트 알림 확인", "classification", model)
    with store.transaction(project) as state:
        state["autoPassException"] = _stored_exception(model)
        state["missRateTarget"] = .5
        state["autoPassMinimumDefects"] = 3
    must(designation.reconcile_pass_policy(project) is True, "the stored releases and settings are put back")
    path = f"/api/v2/projects/{pid}/operations-status"
    shown = api.get(path).json()
    assert shown["exceptionWithdrawal"]["releasesWithdrawn"] == 1 and shown["missTargetReset"] and shown["minimumReset"], shown
    # Still shown after the operating model changes.
    second = "job_acknowledged_notices_next"
    (Path(project["models_dir"]) / second).mkdir(parents=True)
    with store.transaction(project) as state:
        store.add_job(state, second, "training", last_state="done")
    mark_designated(app.state.project_dir, pid, second)
    again = api.get(path).json()
    assert again["exceptionWithdrawal"] and again["missTargetReset"] and again["minimumReset"]
    done = api.post(path + "/upgrade-notices/acknowledge")
    assert done.status_code == 200 and done.json() == {"acknowledged": 3}, done.text
    gone = api.get(path).json()
    assert not gone["exceptionWithdrawal"] and not gone["missTargetReset"] and not gone["minimumReset"], gone
    assert api.post(path + "/upgrade-notices/acknowledge").json() == {"acknowledged": 0}
    assert [item["event"] for item in store.read_state(project)["accessHistory"]][-1] == "upgrade_notices_acknowledged"


def test_the_notice_of_a_release_turned_off_without_an_operating_model_names_no_model(server):
    app, api = server
    pid = create(api, "운영 모델 없는 해제 알림", "anomaly")
    project = _project(app, pid)
    with store.transaction(project) as state:
        state["goodOnlyStartingMode"] = "pass_while_unverified"
    must(designation.reconcile_pass_policy(project) is True, "the stored starting mode is turned off")
    notice = api.get(f"/api/v2/projects/{pid}/operations-status").json()["exceptionWithdrawal"]
    assert notice["modelId"] is None and notice["releasesWithdrawn"] == 1 and notice["heldOpenCount"] == 0, notice


def test_the_background_fill_gives_a_photo_its_pixel_hash_and_a_second_run_finds_nothing(server):
    from backend.api.v2 import duplicate_labels
    app, api = server
    pid = create(api, "화소 해시 채우기")
    _import_named(api, pid, [("OK", "a.png", png(dot=1)), ("NG", "b.png", png(dot=2))])
    project = _project(app, pid)
    with store.transaction(project) as state:
        for photo in state["photos"].values():
            photo.pop("pixelSha256")
    assert duplicate_labels.fill_pixel_hashes(project) == 2
    filled = store.read_state(project)["photos"]
    assert all(photo.get("pixelSha256") for photo in filled.values())
    assert duplicate_labels.fill_pixel_hashes(project) == 0
    # A file that no longer matches its record keeps the record as it is.
    with store.transaction(project) as state:
        photo = next(iter(state["photos"].values()))
        photo.pop("pixelSha256")
        photo["sha256"] = "0" * 64
    assert duplicate_labels.fill_pixel_hashes(project) == 0
    assert not next(iter(store.read_state(project)["photos"].values())).get("pixelSha256")


def test_miss_target_schema_uses_the_enforced_limit_for_new_and_existing_projects():
    from backend.api.v2.routes import ConfirmedProjectPatch, CreateProjectBody, ProjectPatchBody

    for model in (CreateProjectBody, ProjectPatchBody, ConfirmedProjectPatch):
        target = model.model_json_schema()["properties"]["missRateTarget"]
        number = next(field for field in target["anyOf"] if field["type"] == "number")
        assert number["maximum"] == store.DEFAULT_MISS_RATE_TARGET == .05
