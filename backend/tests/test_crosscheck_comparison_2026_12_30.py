"""Hand-built counterexamples to the customer journey. No installation or network."""
import hashlib
import json
import sqlite3
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

import pytest

from scripts.acceptance import customer_api as life

P = "/projects/p"
M = P + "/models/m"
R = P + "/inspections/r"
WEBHOOK, STATUS, ADMIN = life.NOTICES


class Accepted(AssertionError):
    """Only silence from the completed check is an expected failure."""


def gap(number):
    return pytest.mark.xfail(strict=True, reason=number, raises=Accepted)


def refuse(errors):
    if not errors:
        raise Accepted("the comparison reported no difference")


def blob(value):
    return (value if isinstance(value, str) else json.dumps(value)).encode()


@pytest.fixture
def compare(tmp_path, monkeypatch):
    """Use the real snapshot dispatch, status, normalization and final difference filters."""
    before = tmp_path / "before"
    before.mkdir()
    (tmp_path / "base").write_text(P)
    for name, value in dict(events=[], sorted={}).items():
        (before / name).write_bytes(blob(value))
    for key, value in dict(root=tmp_path, verify_passes=lambda copies: None, service=lambda: None,
                           expected_copies=dict, step="compare").items():
        monkeypatch.setattr(life, key, value, raising=False)

    def read(old, new, *, step="compare", running=None):
        errors = []
        answers = {"/projects": dict(items=[]), **old, **new}
        (before / "urls").write_bytes(blob(["/api/v2" + path for path in old]))
        for i, body in enumerate(old.values()):
            (before / str(i)).write_bytes(blob(body))
            (before / f"{i}.status").write_text("200")

        def http(url, timeout):
            return SimpleNamespace(status_code=200, content=blob(answers[url.removeprefix("/api/v2")]))

        for key, value in dict(step=step, api=SimpleNamespace(origin="", http=SimpleNamespace(get=http)),
                               get=answers.__getitem__, service=lambda: running, fail=errors.append).items():
            monkeypatch.setattr(life, key, value, raising=False)
        life.snapshot("before", False)
        return errors
    return read


# A
@gap("G1")
def test_first_csv_verdict_is_still_pass(compare):
    path = P + "/decisions?format=csv"
    reason = life.STOP["message"]
    old = "판정,사유,사유 상세\n합격,모델이 합격으로 판정했습니다.,모델이 합격으로 판정했습니다.\n"
    new = ("판정,사유,사유 상세,당시 판정,지금 합격으로 내보내지 않는 이유,판정\n"
           f"합격,{reason},{reason},합격,{reason},재검\n")
    refuse(compare({path: old}, {path: new}))


@gap("G2")
@pytest.mark.parametrize("gate", ["automaticPass", "line"])
def test_capabilities_must_close_both_gates(compare, gate):
    path = P + "/operations-status"
    old = {"/capabilities": {"sampleProject": True}, path: dict(lineKeys=[])}
    refuse(compare(old, {"/capabilities": dict(sampleProject=True, **{gate: dict(offered=True)})}))


@gap("G2")
@pytest.mark.parametrize("path, extra", [
    ("/home", dict(automaticPassHeld=False, passAuthority="verified")),
    (M + "/designation-preview", dict(passCriterion=dict(rule="stored_evaluation"))),
    (M + "/calibration", dict(held=False, before=dict(opened=dict(defectPassed=1)))),
    (M + "/results", dict(operatingEvidence=dict(status="open", verified=True))),
])
def test_new_lock_fields_are_not_free_additions(compare, path, extra):
    def body(values):
        return dict(items=[dict(projectId="p", **values)]) if path == "/home" else values
    refuse(compare({path: body({})}, {path: body(extra)}))


@gap("G3")
def test_operations_enables_an_exception_beside_held(compare):
    path = P + "/operations-status"
    old = dict(lineKeys=[], passCriterion=dict(rule="held", exceptionEnabled=False))
    new = dict(lineKeys=[], passCriterion=dict(rule="held", exceptionEnabled=True))
    refuse(compare({path: old}, {path: new}))


@gap("G3")
def test_designation_erases_a_miss(compare):
    path = M + "/designation-preview"
    old = dict(candidateTraining=dict(validationMissed=1, evaluation=dict(split="val", missed=1)))
    new = dict(candidateTraining=dict(validationMissed=0, evaluation=dict(split="val", missed=1)))
    refuse(compare({path: old}, {path: new}))


def records(monkeypatch):
    run = dict(id="r", displayName="검사", processed=1, counts=dict(OK=1), createdAt="2026-12-30T04:00:00Z")
    photo = dict(id=1, name="a.png", verdict="OK", decision=None, decisionRevision=0)
    old = {P + "/inspections": dict(items=[run]), R + "/photos": dict(items=[photo])}
    monkeypatch.setattr(life, "published", old.get)
    return life.Records("p")


@gap("G4")
def test_review_entry_now_claims_a_decision(monkeypatch):
    row = dict(id="inspection/r-1", kind="inspection", photoId="1", photoName="a.png",
               run="r", runDisplayName="검사", decision="OK", earlierPass=False)
    records(monkeypatch)
    old, new = dict(items=[], counts=dict(inspection=0)), dict(items=[row], counts=dict(inspection=1))
    kept, wrong = life.closed_release(life.PROJECT + "/review", "/api/v2" + P + "/review", old, new)
    refuse(wrong or list(life.changes(old, kept)))


@gap("G5")
def test_no_point_for_the_missed_defect(compare):
    path = M + "/evaluation-charts"
    preview = dict(photos=[dict(defective=True, predicted="OK", score=.99)], normalLabels=["OK"],
                   currentThreshold=.6, currentDefectThreshold=.6, automaticPassHeld=True, sweep=[])
    refuse(compare({path: dict(preview=preview)}, {path: dict(preview=dict(preview, notShown=life.NOT_SHOWN))}))


@gap("G6")
def test_yield_is_not_a_boolean(compare):
    path = P + "/operation-trends"
    row = dict(passed=1, failed=0, pending=0, candidates=0, yieldRate=1., yieldHigh=1.)
    refuse(compare({path: dict(days=[], totals=row)}, {path: dict(days=[], totals=dict(row, yieldRate=True))}))


@gap("G6")
def test_sample_is_not_a_boolean(compare):
    path = M + "/routing-forecast"
    old = dict(held=False, field=dict(met=True, needed=None), stored=dict(missed=0),
               evaluation=dict(photos=1, passed=1, review=0, reviewGood=0, reviewDefects=0, rejected=0))
    new = dict(held=True, notShown=life.NOT_SHOWN, field=dict(met=False, needed=None),
               stored=dict(missed=0, minimum=None, needed=None),
               evaluation=dict(photos=1, passed=0, review=1, reviewGood=1, reviewDefects=0, rejected=0,
                               rejectSample=False, toPerson=1, personShare=1., personShareLow=.025, personShareHigh=1.))
    refuse(compare({path: old}, {path: new}))


@gap("G7")
def test_unavailable_recipe_offers_weights(compare):
    path = P + "/training/catalogue"
    default = dict(model="frozen_resnet18", engineAvailable=True, defaults={}, pretrainedChoices=[True])
    other = dict(model="efficientnet_b0", engineAvailable=False, pretrainedAvailable=False, defaults=dict(pretrained=False), pretrainedChoices=[False])
    old = dict(default=default["model"], models=[default, other])
    new = dict(old, models=[default, dict(other, pretrainedChoices=[False, True], defaults=dict(pretrained=True))])
    refuse(compare({path: old}, {path: new}))


@gap("G8")
def test_an_explanation_needs_an_availability_flag(monkeypatch):
    monkeypatch.setattr(life, "step", "compare", raising=False)
    refuse(not life.explained(life.MODEL + "/explanations/photos/*", blob(dict(code="explanation_unavailable")),
                              blob(dict(available="false", mapUrl=True))))


@pytest.mark.parametrize("value", ["false", 0, None, False])
def test_open_home_must_be_held_as_true(compare, value):
    item = dict(projectId="p", automaticPassHeld=False, passAuthority="verified")
    assert compare({"/home": dict(items=[item])}, {"/home": dict(items=[dict(item, automaticPassHeld=value, passAuthority=None)])})


@pytest.mark.parametrize("suffix", ["/photos", "/rows"])
def test_same_model_pass_still_fails(compare, suffix):
    old = {R + suffix: dict(items=[dict(verdict="OK", decision=None, decisionRevision=0)])}
    assert compare(old, old)


def test_even_an_empty_file_cannot_drop_the_only_pass(compare):
    path = P + "/decisions?format=jsonl"
    old = blob(dict(verdict="합격", reasons=["OK"])).decode()
    assert compare({path: old}, {path: ""})


def test_policy_disagrees_with_the_active_models_photos(monkeypatch):
    chart = dict(preview=dict(photos=[dict(defective=True, predicted="OK", score=.9)],
                              normalLabels=["OK"], currentDefectThreshold=.6))
    monkeypatch.setattr(life, "published", {P: dict(activeModelId="m"), M + "/evaluation-charts": chart}.get)
    evidence = life.evaluated("p")
    assert evidence.missed(.6) == 1
    bad = dict(counts=dict(evidence.counts(.6), missed=0), effectiveThreshold=.6, reason=None)
    assert life.policy_says(bad, evidence) is None
    assert life.spelt(("items", 2, "counts")) == ".items[].counts"
    assert life.at(dict(items=[]), ("items", 2, "counts")) is life.ABSENT


# B
def queue(**extra):
    return dict(address=True, last=1, waiting=[[1, "decision", 0, "a"]], failed=[], retried=[], attempts=[]) | extra


def attempt(number=1, count=1):
    return [number, "2026-12-30T01:00:00Z", count, 204, None, "decision"]


@gap("G9")
def test_restore_keeps_the_wrong_verdict_in_the_queue(tmp_path, monkeypatch):
    monkeypatch.setattr(life, "root", tmp_path, raising=False)
    monkeypatch.setattr(life, "step", "backup", raising=False)
    (tmp_path / "base").write_text(P)
    ledger = tmp_path / "data/projects/p/v2/line-decisions.sqlite"
    ledger.parent.mkdir(parents=True)
    db = sqlite3.connect(ledger)
    try:
        db.executescript("""
            create table hook(url);
            create table outbox(id integer primary key autoincrement, body, attempts);
            create table failed_alerts(id,type);
            create table alert_first_failure(id);
            create table delivery_attempts(id,outbox_id,at,attempt,http_status,error,kind);
        """)
        db.execute("insert into outbox(body,attempts) values(?,0)", (json.dumps(dict(decisionId="a", verdict="불합격")),))
        db.commit()
        life.keep_notices("before", tmp_path / "data")
        backup = json.loads((tmp_path / "before.notices").read_text())
        db.execute("update outbox set body=?", (json.dumps(dict(decisionId="a", verdict="합격")),))
        db.commit()
    finally:
        db.close()
    refuse(life.notices_follow(backup, life.queue_of(ledger), []))


@gap("G9")
def test_waiting_number_changes_decision():
    refuse(life.notices_follow(queue(), queue(waiting=[[1, "decision", 0, "b"]]), []))


@gap("G10")
def test_unrelated_summary_cannot_replace_a_decision():
    old = queue()
    now = queue(last=2, waiting=[[2, "passes_changed", 0, None]])
    refuse(life.notices_follow(old, now, [dict(type="passes_changed", delivery="2", ended=0, standing=0)]))


@gap("G10")
def test_failed_instead_of_attempted():
    refuse(life.notices_follow(queue(), queue(waiting=[], failed=[[1, "drift_alert"]]), []))


@gap("G10")
def test_waiting_attempt_count_has_no_corresponding_attempt():
    refuse(life.notices_follow(queue(), queue(waiting=[[1, "decision", 8, "a"]]), []))


@gap("G10")
def test_new_number_skips_first_attempt():
    refuse(not life.continued([], [attempt(2, 8)]))


def observe(tmp_path, monkeypatch, backup, now, events):
    (tmp_path / "before.notices").write_bytes(blob(backup))
    (tmp_path / "received").write_text("".join(json.dumps(event) + "\n" for event in events))
    monkeypatch.setenv("MV_DATA", str(tmp_path))
    monkeypatch.setattr(life, "notices_in", lambda source: now)


@gap("G11")
@pytest.mark.parametrize("fault", ["twice", "no attempt", "wrong decision", "success still queued"])
def test_new_receipts_must_match_attempts(compare, tmp_path, monkeypatch, fault):
    events = [dict(delivery="1", decisionId="b" if fault == "wrong decision" else "a")]
    now = queue(waiting=queue()["waiting"] if fault == "success still queued" else [],
                attempts=[] if fault == "no attempt" else [attempt()])
    observe(tmp_path, monkeypatch, queue(), now, events * (2 if fault == "twice" else 1))
    refuse(compare({}, {}))


@gap("G12")
@pytest.mark.parametrize("address", [True, False])
def test_restore_still_offers_a_changed_receiver(compare, tmp_path, monkeypatch, address):
    path = P + "/decision-webhook"
    hook = dict(enabled=True, url="first", configuredBy="a", attempts=[], pendingCount=1)
    old = {path: hook}
    observe(tmp_path, monkeypatch, queue(address=False), queue(), [])
    assert not compare(old, {path: dict(hook, reentryRequired=False)})
    observe(tmp_path, monkeypatch, queue(address=False), queue(address=address), [])
    wrong = dict(hook, url="second", reentryRequired=True)
    refuse(compare(old, {path: wrong}, step="restore-1"))


@gap("G13")
def test_held_alert_is_not_named_or_counted(tmp_path, monkeypatch):
    monkeypatch.setattr(life, "root", tmp_path, raising=False)
    (tmp_path / "base").write_text(P)
    now = queue(address=False, waiting=[[1, "drift_alert", 0, None]])
    refuse(life.notices_told(ADMIN, dict(alerts=dict(projectIdsByAlert={})), now, now))


@gap("G13")
def test_already_delivered_history_inflates_pending_count():
    now = queue(last=2, waiting=[], attempts=[attempt(2)])
    item = dict(zip(("deliveryId", "attemptedAt", "attempt", "status", "error", "type"), attempt(2)))
    refuse(life.notices_told(WEBHOOK, dict(attempts=[item], pendingCount=1), now, now))


def test_frozen_queue_refuses_loss_and_attempts():
    old = queue(address=False)
    assert life.notices_follow(old, dict(old, waiting=[]), [])
    assert life.notices_follow(old, dict(old, attempts=[attempt()]), [])
    assert not life.continued([attempt()], [attempt(count=2), attempt()])


# C
def drift(day, **values):
    return dict(day=f"2026-12-{day}", volume=0, passToFail=0, alerts=[], verdictMix={}, reviewJudged=True) | values


def noon(monkeypatch, day):
    monkeypatch.setenv("MV_TIMEZONE", "UTC")
    monkeypatch.setattr(life, "clock", lambda: datetime.fromisoformat(f"2026-12-{day}T12:00:00+00:00"))


@gap("G14")
def test_answer_chooses_tomorrow_by_adding_a_zone(compare, monkeypatch):
    noon(monkeypatch, 29)
    path = P + "/drift"
    old = dict(days=[drift(28), drift(29)])
    new = dict(timeZone="Pacific/Kiritimati", days=[drift(29), drift(30)])
    refuse(compare({path: old}, {path: new}))


@gap("G14")
def test_yesterday_is_still_the_last_day_at_noon(compare, monkeypatch):
    noon(monkeypatch, 30)
    path = P + "/drift"
    old = {path: dict(timeZone="UTC", days=[drift(28), drift(29)])}
    refuse(compare(old, old))


@gap("G15")
def test_restore_clones_other_models_volume_into_empty_tomorrow(compare, monkeypatch):
    path = P + "/drift"
    noon(monkeypatch, 29)
    old = {path: dict(days=[drift(28), drift(29)])}
    update = dict(days=[drift(28, otherModels=4), drift(29, otherModels=0)], timeZone="UTC")
    assert not compare(old, {path: update})
    noon(monkeypatch, 30)
    restored = dict(days=[drift(29, otherModels=0), drift(30, otherModels=4)], timeZone="UTC")
    refuse(compare(old, {path: restored}, step="restore-1"))


@pytest.mark.parametrize("change", ["miss", "volume", "nonempty departure", "yield"])
def test_midnight_keeps_the_numbers_of_retained_days(monkeypatch, change):
    noon(monkeypatch, 30)
    group = life.PROJECT + ("/operation-trends" if change == "yield" else "/drift")
    first = drift(28, volume=int(change == "nonempty departure"))
    middle = drift(29, volume=3, passToFail=1)
    last = drift(30)
    if change == "yield":
        first, middle, last = [dict(day=row["day"], total=row["volume"], yieldRate=rate)
                               for row, rate in [(first, None), (middle, 1/3), (last, None)]]
    spoiled = {"miss": dict(passToFail=0), "volume": dict(volume=2), "yield": dict(yieldRate=1.)}.get(change, {})
    before, after = dict(days=[first, middle]), dict(days=[dict(middle, **spoiled), last])
    assert life.unlike_the_update(group, group, blob(before), blob(after))


@gap("G16")
def test_restore_replaces_an_unrelated_affected_project_name(compare):
    def admin(name):
        return dict(alerts=dict(copyNotices=0, projectIdsByAlert=dict(failedAlerts=["p"]),
                                projectsWithIssues=1, affectedProjects=[dict(id="p", name=name)]))
    path = "/server/admin-summary"
    old = {path: dict(alerts=dict(projectsWithIssues=0, affectedProjects=[]))}
    assert not compare(old, {path: admin("검사")})
    refuse(compare(old, {path: admin("다른 검사")}, step="restore-1"))


# D
@pytest.mark.parametrize("applied", [True, False])
@gap("G17")
def test_silent_admin_with_a_known_measurement(compare, applied):
    running = dict(held="applied" if applied else "unrestricted", program=not applied, data=True)
    old = {"/server/admin-summary": dict(alerts={})}
    refuse(compare(old, old, running=running))


@gap("G18")
def test_running_unit_cannot_be_read(compare, monkeypatch):
    def denied(*args, **kwargs):
        raise PermissionError

    monkeypatch.setattr(life.subprocess, "run", denied)
    running = original_service()
    path = "/server/admin-summary"
    refuse(compare({path: {}}, {path: dict(writeRestriction="unknown")}, running=running))


original_service = life.service


@gap("G19")
def test_program_subtree_is_writable_outside_the_data_folder(monkeypatch):
    shown = "MainPID=42\nEnvironment=MODU_SERVICE_WRITE_RESTRICTION=applied\n"
    mounts = ("1 0 8:1 / / ro - ext4 root rw\n"
              "2 1 8:1 / /data rw - ext4 root rw\n"
              "3 1 8:1 / /program/backend rw - ext4 root rw\n")
    monkeypatch.setenv("MV_DATA", "/data")
    monkeypatch.setattr(life.subprocess, "run", lambda *a, **kw: SimpleNamespace(stdout=shown))
    monkeypatch.setattr(Path, "cwd", lambda: Path("/program"))
    monkeypatch.setattr(Path, "read_text", lambda *a, **kw: mounts)
    running = life.service()
    assert life.writable(mounts, Path("/program/backend"))
    refuse(life.restriction_told(dict(writeRestriction="applied"), running))


@pytest.mark.parametrize("said", ["unknown", "disabled", "unrestricted", "false", 0, None])
def test_wrong_explicit_measurement_fails(said):
    assert life.restriction_told(dict(writeRestriction=said), dict(held="applied", program=False, data=True))


# E
@gap("G20")
@pytest.mark.parametrize("extra", ["OK", "REVIEW"])
def test_zero_bucket_cannot_gain_a_photo(compare, extra):
    run = dict(id="r", counts=dict(NG=1), processed=1, state="completed", reviewCount=0, needsReviewCount=0)
    old = {P + "/inspections": dict(items=[run]), R: run}
    refuse(compare(old, {R: dict(run, counts={"NG": 1, extra: 1})}))


@pytest.mark.parametrize("wrong", [0, 2])
def test_nonzero_held_total_must_be_exact(monkeypatch, wrong):
    evidence = records(monkeypatch)
    assert len(evidence.held()) == 1 and not evidence.undone()
    run = dict(evidence.runs[0], state="completed", reviewCount=0, needsReviewCount=0)
    new = dict(run, reviewCount=1, counts=dict(REVIEW=wrong))
    assert life.closed_release(life.RUN, "/api/v2" + R, run, new)[1]


@gap("G21")
@pytest.mark.parametrize("move", [True, False])
def test_live_copy_check_accepts_a_model_pass(tmp_path, monkeypatch, move):
    """The independent re-read, including after the one-time snapshot already passed."""
    (tmp_path / "before").mkdir()
    (tmp_path / "before/urls").write_text("[]")
    (tmp_path / "copy").write_bytes(blob([R, "검사본"]))
    (tmp_path / "line/in").mkdir(parents=True)
    (tmp_path / "line/out/검사본/재검").mkdir(parents=True)
    rows, copies = [], {}
    for i in range(6):
        name = f"{i}.png"
        row = dict(id=i, name=name, decision=None, verdict="NG" if i else "OK", decisionRevision=0, needsReview=False)
        rows.append(row)
        data = bytes([i])
        (tmp_path / "line/in" / name).write_bytes(data)
        relative = f"검사본/{'불합격' if i else '합격'}/{i}-{name}"
        output = tmp_path / "line/out" / relative
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_bytes(data)
        copies[relative] = hashlib.sha256(data).hexdigest()
    (tmp_path / "before/copies").write_bytes(blob(copies))
    issues = dict(items=[dict(state="unlisted", folder="검사", file="검사본/합격")])
    answers = {R + "/photos": dict(items=rows), P + "/operations-status": dict(passCopyIssues=issues)}
    errors = []
    for name, value in dict(root=tmp_path, step="continue" if move else "compare",
                            get=answers.__getitem__, published=answers.get, fail=errors.append).items():
        monkeypatch.setattr(life, name, value, raising=False)
    if move:
        life.set_aside_unlisted_pass(P)
        assert life.expected_copies()["검사본/재검/0-0.png"] == hashlib.sha256(bytes([0])).hexdigest()
        assert not (tmp_path / "line/out/검사본/합격/0-0.png").exists()
    else:
        life.verify_passes()
    refuse(errors)


@gap("G22")
@pytest.mark.parametrize("notice", [True, "   ", "자동 합격이 가능합니다."])
def test_removed_proof_demands_an_explanation(compare, notice):
    path = M + "/designation-preview"
    old = dict(passCriterion=dict(rule="stored_evaluation", facts=dict(missed=1)))
    new = dict(passCriterion=dict(rule="held", facts=None, certification=dict(met=False, notice=notice)))
    refuse(compare({path: old}, {path: new}))


@gap("G23")
def test_impossible_sample_range(compare):
    path = M + "/routing-forecast"
    photos = dict(photos=10, passed=0, rejected=10, review=0, good=0, goodRejected=0, rejectSample=0,
                  toPerson=0, personShare=0., personShareLow=0., personShareHigh=.31)
    daily = dict(photos=100, toPerson=0, toPersonLow=0, toPersonHigh=31)
    old = dict(evaluation=photos, daily=daily, held=True, auditPercent=5)
    new = dict(old, notShown=life.NOT_SHOWN,
               evaluation=dict(photos, rejectSample=1, toPerson=1, personShare=.1, personShareLow=1.2, personShareHigh=1.1),
               daily=dict(daily, toPerson=10, toPersonLow=120, toPersonHigh=110))
    refuse(compare({path: old}, {path: new}))


def test_no_hold_without_proof_or_reason():
    old = dict(passCriterion=dict(facts=dict(missed=1)))
    assert not life.held_without_proof(old, dict(passCriterion=dict(rule="held", facts=None)))
    assert not life.alone(dict(verdict="OK", decision="OK"))
    assert life.taken_back(dict(decisionRevision=2))
