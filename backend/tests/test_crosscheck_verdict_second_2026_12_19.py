"""Independent verdict checks against HTTP, inspection files and the decision ledger."""
from __future__ import annotations

import json
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from threading import Event

import pytest

from backend.api.v2 import carried, decision_records, inspection, line_inference, review_claims, store
from backend.tests.test_api_v2 import png, server  # noqa: F401
from backend.tests.test_carried_decisions import earlier_runs, forget_index, ledger, photo, run_id, three_runs
from backend.tests.test_crosscheck_paths import line_pass, sent_by_the_only_line
from backend.tests.test_crosscheck_verdict import (
    decide, goodbad, held_pass, model_pass, passed, stand_in, terminal, upload,
)
from backend.tests.test_team_server import login, team  # noqa: F401
from backend.tests.test_verdict_enumeration import STATED, _copy, _people, _put_back, _restart

# The stops of a model's own pass are the subject: with the value closed they would hold for the lock alone.
pytestmark = pytest.mark.usefixtures("opened_release")


class Unsafe(AssertionError):
    """Only a failed product check can satisfy an expected failure."""


def finding(reason):
    """The finding a test reproduced. Each was an expected failure until the fix; the test now guards it."""
    def keep(test):
        test.finding = reason
        return test
    return keep


def check(condition, detail):
    if not condition:
        raise Unsafe(str(detail))


def undo(api, run, summary, revision):
    return api.delete(run + "/photos/1/decision",
                      params=dict(revision=revision, policyRevision=summary["policyRevision"]))


def surfaces(api, base, run):
    row = photo(api, run)
    summary = api.get(run).raise_for_status().json()
    record = ledger(api, base)[run_id(run) + "-1"]
    queued = any(item.get("run") == run_id(run) and str(item.get("photoId")) == "1"
                 for item in api.get(base + "/review").raise_for_status().json()["items"])
    return (row["decision"], row["needsReview"], summary["counts"].get("OK", 0),
            summary["reviewCount"], record["verdict"], queued)


@pytest.fixture
def reviewers(team, monkeypatch):
    app, api = team
    api.headers.update(login(api, "admin"))
    _, base, project = goodbad(app.state.core, api, "판정 교차 확인")
    people = _people(app, api, base, monkeypatch)
    stand_in(monkeypatch, held_pass)
    try:
        yield api, people["member"], base, project
    finally:
        people["member"].close()


@finding("X1 직접 정정으로 다른 사람의 불합격을 덮습니다")
def test_explicit_override_does_not_cancel_another_reject(reviewers):
    api, other, base, project = reviewers
    run = upload(api, base, ["part.png"])
    summary = terminal(api, run)
    decide(other, run, summary, 1, "NG", 0).raise_for_status()
    response = decide(api, run, summary, 1, "OK", 1, override=True)
    assert response.status_code in (200, 409)
    _restart(project)
    view = surfaces(api, base, run)
    check(view[2] == 0 and view[4] != "합격", view)


@finding("X2 되돌리기가 같은 사진에 남아 있는 불합격을 무시합니다")
@pytest.mark.parametrize("same_run", [False, True], ids=["other-run", "same-run"])
def test_restoring_a_pass_respects_identical_reject(reviewers, same_run):
    api, other, base, project = reviewers
    if same_run:
        files = [("files", (name, png(dot=0), "image/png")) for name in ("a.png", "b.png")]
        sent = api.post(base + "/models/model/inspections/upload", files=files).raise_for_status()
        run = second = base + "/inspections/" + sent.json()["id"]
        target = 2
    else:
        run = upload(api, base, ["part.png"])
        terminal(api, run)
        second = upload(api, base, ["part.png"])
        target = 1
    summary, later = terminal(api, run), terminal(api, second)
    decide(api, run, summary, 1, "OK", 0).raise_for_status()
    decide(api, run, summary, 1, "NG", 1, override=True).raise_for_status()
    decide(other, second, later, target, "NG", 0).raise_for_status()
    undo(api, run, summary, 2).raise_for_status()
    _restart(project)
    assert photo(api, second, target)["decision"] == "NG"
    view = surfaces(api, base, run)
    check(view[2] == 0 and view[4] != "합격", view)


@finding("X3 사본에 합격을 다시 누르면 원본 불합격이 전파되지 않습니다")
def test_reconfirmed_inspection_copy_follows_original(reviewers):
    api, other, base, project = reviewers
    first, summary, (copy, control) = three_runs(api, base)
    result = decide(other, copy, terminal(api, copy), 1, "OK", 1)
    assert result.status_code in (200, 409)
    decide(api, first, summary, 1, "NG", 1, override=True).raise_for_status()
    assert carried.idle(30)
    _restart(project)
    assert passed(api, control) == 0
    view = surfaces(api, base, copy)
    check(view[2] == 0 and view[4] != "합격", view)


@pytest.fixture
def line(reviewers, monkeypatch, line_passes):
    """The pass path of the line route, which the product does not release yet (``line_passes``, backend/conftest.py)."""
    api, other, base, project = reviewers
    data = png(dot=0)
    initial = line_pass(project, monkeypatch, data, "request")
    assert initial["verdict"] == "합격"
    key = api.post(base + "/inference-keys", json={"name": "검사 라인"}).raise_for_status().json()["key"]
    sent_by_the_only_line(project)

    def send(request="request"):
        return api.post(base + "/models/operating/infer", files={"file": ("part.png", data, "image/png")},
                        headers={"Authorization": "Bearer " + key, "Idempotency-Key": request})

    assert send().raise_for_status().json()["verdict"] == "합격"
    return base + "/line-decisions/line-pass/confirmation", send


@finding("X4 라인에서 철회되지 않은 불합격 뒤 합격을 내보냅니다")
def test_line_reject_not_undone_by_a_different_reviewers_pass(reviewers, line):
    api, other, base, project = reviewers
    url, send = line
    other.put(url, json=dict(revision=0, verdict="NG")).raise_for_status()
    result = api.put(url, json=dict(revision=1, verdict="OK", **STATED))
    assert result.status_code in (200, 409)
    _restart(project)
    resent = send().raise_for_status().json()
    check(resent["verdict"] != "합격", (resent["verdict"], resent["reasons"]))


@finding("X5 모델 합격에 확인을 한 번 누르면 재전송에서 같은 사진의 불합격을 보지 않습니다")
def test_resend_of_confirmed_automatic_pass_sees_later_reject(reviewers, line):
    api, other, base, project = reviewers
    url, send = line
    api.put(base + "/review/settings", json={"secondCheckPercent": 100}).raise_for_status()
    # The list holds the model's pass now, so a good on it rests on the part itself (R15).
    assert ledger(api, base)["line-pass"]["verdict"] == "재검"
    api.put(url, json=dict(revision=0, verdict="OK", **STATED)).raise_for_status()
    run = upload(api, base, ["part.png"])
    decide(other, run, terminal(api, run), 1, "NG", 0, override=True).raise_for_status()
    _restart(project)
    resent = send().raise_for_status().json()
    check(resent["verdict"] != "합격", (resent["verdict"], resent["reasons"]))


@finding("X6 업그레이드에서 원본을 읽지 못해도 합격 사본이 남습니다")
def test_failed_source_read_is_not_evidence_of_a_standing_pass(server, monkeypatch):  # noqa: F811
    app, api = server
    _, base, project = goodbad(app, api, "원본 읽기 중단")
    stand_in(monkeypatch, held_pass)
    first, summary, copies = three_runs(api, base)
    path = store.v2_dir(project) / decision_records.FILE
    with_backup = _copy(path)
    copy_files = [inspection.home(project) / run_id(run) / "run.sqlite" for run in copies]
    backups = [_copy(file) for file in copy_files]
    decide(api, first, summary, 1, "NG", 1, override=True).raise_for_status()
    # Restore a ledger taken before the reversal, keeping the current inspection of the original.
    assert carried.idle(30)
    _put_back(with_backup, path)
    with_backup.close()
    for file, backup in zip(copy_files, backups):
        _put_back(backup, file)
        backup.close()
    forget_index(project)
    reread = carried._reread
    missed = []

    def interrupt(found, root, state):
        if root.name == run_id(first):
            missed.append(root.name)
            raise sqlite3.OperationalError("interrupted")
        return reread(found, root, state)

    with monkeypatch.context() as patch:
        patch.setattr(carried, "_reread", interrupt)
        carried.ensure(project)
    assert missed
    records = ledger(api, base)
    check(all(records[run_id(copy) + "-1"]["verdict"] != "합격" for copy in copies), "합격 사본")


# X7 두 사람 확인 대기 중인 합격을 라인으로 보냅니다. 합격은 다른 기록으로 이어지지 않으므로(C1) 설정을 끈 뒤에도 나가지
# 않습니다. 두 사람 확인은 끄거나 모든 합격에 적용합니다(C3). 중간 비율은 저장되지 않거나 전체로 읽습니다.
@finding("X7 두 사람 확인 대기 중인 합격을 라인으로 보냅니다")
@pytest.mark.parametrize("later", [100, 40, 0])
def test_pending_inspection_is_not_line_authority(reviewers, line, monkeypatch, later):
    from backend.tests.test_review_verdict_fixes_2026_12_18 import carried_line_pass

    api, _, base, project = reviewers
    api.put(base + "/review/settings", json={"secondCheckPercent": 100}).raise_for_status()
    run = upload(api, base, ["part.png"])
    decide(api, run, terminal(api, run), 1, "OK", 0).raise_for_status()
    assert photo(api, run)["secondCheck"] == "pending"
    changed = api.put(base + "/review/settings", json={"secondCheckPercent": later})
    if later == 40:
        assert changed.status_code == 422 or review_claims.percent(store.read_state(project)) == 100, changed.text
        assert photo(api, run)["secondCheck"] == "pending"
    else:
        changed.raise_for_status()
    result = carried_line_pass(project, monkeypatch, run, png(dot=0), "pending-source")
    if later:
        check(result["verdict"] != "합격", (result["verdict"], result["reasons"]))
    # The helper writes the record as an earlier version did, which carried passes: whoever reads it now gets no pass.
    listed = ledger(api, base)["pending-source"]
    check(listed["verdict"] == "재검", (listed["verdict"], listed["reasons"]))


def enable_scoring(monkeypatch, project):
    from backend.api.v2 import field_evidence
    from backend.tests.test_field_evidence import config
    from backend.tests.test_operating_model import judged_by

    stand_in(monkeypatch, model_pass)
    spec = inspection.freeze_policy(project, "model")
    spec["modelFingerprint"] = judged_by(project, "model")["modelFingerprint"]  # as prepare_line_model says it
    spec["policy"].update(fieldConfig=config("model"), automaticPassSuspended=False)
    monkeypatch.setattr(line_inference, "prepare_line_model", lambda *args: (spec, None, "runtime"))
    # One in twenty of the model's own passes is drawn for a person (``audit_sample``); no test here is about that draw.
    monkeypatch.setattr(field_evidence, "DEFAULT_AUDIT_PERCENT", 0)


@finding("X8 추론 후 저장 전의 불합격을 첫 라인 응답이 놓칩니다")
def test_reject_between_line_scoring_and_commit(reviewers, line, monkeypatch):
    api, other, base, project = reviewers
    _, send = line
    run = upload(api, base, ["part.png"])
    summary = terminal(api, run)
    enable_scoring(monkeypatch, project)
    ready, release = Event(), Event()
    real = line_inference.record_line

    def pause(project, item, *args, **kwargs):
        assert item["verdict"] == "합격", item["reasons"]
        ready.set()
        assert release.wait(30)
        return real(project, item, *args, **kwargs)

    monkeypatch.setattr(line_inference, "record_line", pause)
    with ThreadPoolExecutor(max_workers=1) as pool:
        sending = pool.submit(send, "next")
        try:
            if not ready.wait(15):
                pytest.fail(f"Scoring did not finish: {sending.result().status_code}")
            decide(other, run, summary, 1, "NG", 0, override=True).raise_for_status()
        finally:
            release.set()
        answer = sending.result().raise_for_status().json()
    replay = send("next").raise_for_status().json()
    assert replay["verdict"] != "합격"
    check(answer["verdict"] != "합격", (answer["verdict"], replay["verdict"]))


@finding("X9 검사 파일이 없는 프로젝트에서는 라인 기록 대조 중에도 응답합니다")
def test_line_only_upgrade_blocks_reads(reviewers, line, monkeypatch):
    api, _, base, project = reviewers
    forget_index(project)
    ready, release = Event(), Event()
    real = carried._relines

    def paused(*args):
        ready.set()
        assert release.wait(30)
        return real(*args)

    monkeypatch.setattr(carried, "_relines", paused)
    thread = carried.start_check(project, wait=0)
    try:
        assert ready.wait(15)
        result = api.get(base + "/decisions")
        assert thread.is_alive()
        check(result.status_code == 503 and result.json()["code"] == "upgrade_check_running",
              result.status_code)
    finally:
        release.set()
        thread.join(30)
        assert not thread.is_alive()


@finding("X10 이전 판의 읽을 수 없는 라인 행이 자동 합격으로 남습니다")
@pytest.mark.parametrize("field", [True, False], ids=["with-field", "no-field"])
def test_unreadable_history_in_pre_upgrade_backup(reviewers, line, field):
    _, _, _, project = reviewers
    path = store.v2_dir(project) / decision_records.FILE
    with decision_records.connection(store.v2_dir(project)) as db:
        raw = db.execute("select body from mes.decisions where id='line-pass'").fetchone()[0]
        old = json.loads(raw)
        if not field:
            old.pop("fieldAssignment", None)
        old["overrideHistory"] = [None]
        for key in ("initialVerdict", "initialReasons", "initialCarriedDecision", "legacyState"):
            old.pop(key, None)
        db.execute("update mes.decisions set body=? where id='line-pass'", (json.dumps(old),))
        db.execute("update mes.carry_index set version=3")
    def upgrade():
        try:
            _restart(project)
        except TypeError as exc:
            if not field or "not subscriptable" not in str(exc):
                raise
            return False
        return True

    backup = _copy(path)
    upgrade()
    _put_back(backup, path)
    backup.close()
    completed = upgrade()
    with decision_records.connection(store.v2_dir(project)) as db:
        row = json.loads(db.execute("select body from mes.decisions where id='line-pass'").fetchone()[0])
    check(completed and row["verdict"] != "합격", (completed, row["verdict"], row.get("legacyState")))


@finding("X12 불합격으로 바뀐 재전송의 자동 합격 표시가 남습니다")
def test_resend_reports_current_automatic_pass_flag(reviewers, line):
    api, _, base, _ = reviewers
    url, send = line
    api.put(url, json=dict(revision=0, verdict="NG")).raise_for_status()
    resent = send().raise_for_status().json()
    record = ledger(api, base)["line-pass"]
    assert resent["verdict"] == record["verdict"] == "불합격"
    check(resent["fieldAssignment"]["automaticPass"] == record["fieldAssignment"]["automaticPass"],
          (resent["verdict"], resent["fieldAssignment"]["automaticPass"], record["fieldAssignment"]["automaticPass"]))


@finding("X13 앞 판정을 복원하는 도우미 미리 보기가 거절됩니다")
def test_preview_undo_above_previous_decision(server, monkeypatch):  # noqa: F811
    from fastapi import HTTPException
    from backend.assistant.decision_preview import decision_preview

    app, api = server
    pid, base, _ = goodbad(app, api, "두 번째 판정 되돌리기")
    stand_in(monkeypatch, held_pass)
    run = upload(api, base, ["part.png"])
    summary = terminal(api, run)
    decide(api, run, summary, 1, "NG", 0).raise_for_status()
    decide(api, run, summary, 1, "OK", 1, override=True).raise_for_status()
    target = dict(project_id=pid, jid=run_id(run), pid=1, revision=2, policyRevision=summary["policyRevision"])
    try:
        preview = decision_preview(app, None, "undo_inspection", target)["review"]
    except HTTPException as exc:
        assert exc.status_code == 422 and isinstance(exc.__context__, TypeError)
        preview = {}
    actual = undo(api, run, summary, 2).raise_for_status().json()
    # Ruling of 2026-12-23: the undo leaves its author no earlier statement, their reject included (before: it stood
    # again). Nothing is decided then, and the card says so before.
    assert actual["decision"] is None and actual["verdict"] == "REVIEW", actual
    check(preview.get("initial") == "REVIEW" and preview.get("previous") == "OK" and preview.get("recordedAs") == "undo", preview)


def test_two_reviewers_same_revision_and_resend_during_commit(reviewers, line, monkeypatch):
    api, other, base, project = reviewers
    url, send = line
    ready, release = Event(), Event()
    store_line = carried.store_line

    def pause(*args, **kwargs):
        stored = store_line(*args, **kwargs)
        ready.set()
        assert release.wait(30)
        return stored

    monkeypatch.setattr(carried, "store_line", pause)
    with ThreadPoolExecutor(max_workers=3) as pool:
        reject = pool.submit(other.put, url, json=dict(revision=0, verdict="NG"))
        try:
            assert ready.wait(15)
            accept = pool.submit(api.put, url, json=dict(revision=0, verdict="OK"))
            replay = pool.submit(send)
        finally:
            release.set()
        reject.result().raise_for_status()
        assert accept.result().status_code == 409
        assert replay.result().raise_for_status().json()["verdict"] != "합격"
    _restart(project)
    assert ledger(api, base)["line-pass"]["verdict"] == "불합격"


def test_interrupted_decision_rolls_back_and_upgrade_resumes(server, monkeypatch):  # noqa: F811
    app, api = server
    # C1 (round 6): no pass is carried. The copies are made as an earlier release made them (``earlier_runs``),
    # and the upgrade that is stopped and then resumed ends their passes (``carried_pass_ended``) whatever the
    # interrupted decision did. Before C1 the copies kept their pass after the rollback and were returned only
    # by the reversal (``source_decision_changed``).
    _, base, project = goodbad(app, api, "판정 저장 중단")
    stand_in(monkeypatch, held_pass)
    first, summary, copies = earlier_runs(api, base, monkeypatch)
    real = decision_records.run_record

    def interrupt(*args, **kwargs):
        real(*args, **kwargs)
        raise sqlite3.OperationalError("database is locked")

    with monkeypatch.context() as patch:
        patch.setattr(decision_records, "run_record", interrupt)
        result = decide(api, first, summary, 1, "NG", 1, override=True)
        assert result.status_code == 503 and result.json()["code"] == "decision_store_busy"
    assert carried.idle(30)
    forget_index(project)
    stops = iter([False, True])
    with pytest.raises(carried.Stopped):
        carried.ensure(project, announce=True, stop=lambda: next(stops))
    _restart(project)
    assert photo(api, first)["decisionRevision"] == 1 and photo(api, first)["decision"] == "OK"  # rolled back
    for copy in copies:
        assert surfaces(api, base, copy) == (None, True, 0, 1, "재검", True)
        assert photo(api, copy)["returnedFor"] == "carried_pass_ended"
        assert "합격은 이어받지 않으므로" in api.get(copy + "/results.csv").content.decode("utf-8-sig")
    decide(api, first, summary, 1, "NG", 1, override=True).raise_for_status()
    assert carried.idle(30)
    _restart(project)
    assert api.get(base + "/operations-status").json()["returnedInheritedDecisions"]["count"] == 2
    for copy in copies:
        assert surfaces(api, base, copy) == (None, True, 0, 1, "재검", True)


# X14 라인 자동 합격의 미검출을 현장 집계에서 놓칩니다: 놓침은 되돌린 뒤에도 셉니다(field_evidence.passed_automatically).
def test_automatic_line_pass_later_rejected_is_a_miss(reviewers, line):
    from backend.api.v2 import field_evidence

    api, _, _, project = reviewers
    url, send = line
    assignment = send().raise_for_status().json()["fieldAssignment"]
    assert assignment["automaticPass"] and assignment["stream"] == "unsampled"
    api.put(url, json=dict(revision=0, verdict="NG")).raise_for_status()
    _restart(project)
    with decision_records.connection(store.v2_dir(project)) as db:
        totals = field_evidence.read(db, assignment["key"])
    assert totals["unsampledDefects"] == 1
    gate = field_evidence.permission(assignment["config"], totals)
    check(totals["observedPassMiss"] and gate["reviewAllNormal"],
          (totals["observedPassMiss"], gate["reviewAllNormal"]))


@finding("X15 검사 폴더가 없는 라인 전용 프로젝트는 시작할 때 이전 판 기록을 건너뜁니다")
def test_line_only_start_checks_legacy_undo_before_listing(reviewers, team, line):  # noqa: F811
    api, _, base, project = reviewers
    app, _ = team
    home = inspection.home(project)
    if home.exists():
        home.rmdir()  # simulate an older installation with no inspection folder
    with decision_records.connection(store.v2_dir(project)) as db:
        raw = db.execute("select body from mes.decisions where id='line-pass'").fetchone()[0]
        old = json.loads(raw)
        old["overrideHistory"] = [
            dict(revision=1, event="decision", actor="first", decision="NG", at=old["time"]),
            dict(revision=2, event="undo", actor="first", decision=None, previous="NG", at=old["time"]),
        ]
        for key in ("initialVerdict", "initialReasons", "initialCarriedDecision", "legacyState"):
            old.pop(key, None)
        db.execute("update mes.decisions set body=? where id='line-pass'", (json.dumps(old),))
        db.execute("update mes.carry_index set version=3")
    carried._built.clear()
    inspection.recover_watches(app.state.core)
    before = ledger(api, base)["line-pass"]["verdict"]
    carried.ensure(project)
    after = ledger(api, base)["line-pass"]["verdict"]
    assert after == "재검"
    check(before == after, (before, after))


@finding("X16 이전 판에서 같은 사람이 동의한 행을 두 사람 확인으로 인정합니다")
def test_restored_agreement_needs_two_distinct_reviewers(reviewers, line):
    api, _, base, project = reviewers
    _, send = line
    api.put(base + "/review/settings", json={"secondCheckPercent": 100}).raise_for_status()
    with decision_records.connection(store.v2_dir(project)) as db:
        raw = db.execute("select body from mes.decisions where id='line-pass'").fetchone()[0]
        old = json.loads(raw)
        old.update(initialVerdict="재검", initialReasons=["REVIEW"], humanVerdict="OK")
        old["overrideHistory"] = [
            dict(revision=1, actor="first", decision="OK", secondCheck="pending", at=old["time"]),
            dict(revision=2, actor="first", decision="OK", secondCheck="agreed", at=old["time"]),
        ]
        db.execute("update mes.decisions set body=? where id='line-pass'", (json.dumps(old),))
        db.execute("update mes.carry_index set version=3")
    _restart(project)
    reply = send().raise_for_status().json()
    check(reply["verdict"] != "합격", (reply["verdict"], reply["reasons"]))


@finding("X17 두 사람 확인 대기 중인 사진을 집계와 내보내기에서 합격으로 표시합니다")
def test_unsettled_pass_is_not_exported_or_counted(reviewers, team):  # noqa: F811
    import csv
    from datetime import datetime, timezone

    from starlette.requests import Request
    from backend.api.v2 import report_tables
    from backend.tests.test_carried_decisions import trends

    api, _, base, project = reviewers
    api.put(base + "/review/settings", json={"secondCheckPercent": 100}).raise_for_status()
    run = upload(api, base, ["part.png"])
    decide(api, run, terminal(api, run), 1, "OK", 0).raise_for_status()
    assert photo(api, run)["secondCheck"] == "pending"
    data = api.get(run + "/results.csv").raise_for_status().content.decode("utf-8-sig")
    exported = next(csv.DictReader(data.splitlines()))["현재 판정"]
    day = api.get(base + "/operation-day").raise_for_status().json()
    counts = api.get(base + "/decision-summary", params={k: day[k] for k in ("start", "end")})
    daily = counts.raise_for_status().json()["passed"]
    request = Request(dict(type="http", app=team[0].state.core, headers=[], state={}))
    report = report_tables.make_inspection(request, project, inspection.home(project) / run_id(run),
                                           datetime.now(timezone.utc))
    reported = report[2].rows[0][4]
    totals = (daily, passed(api, run), trends(api, base)["passed"])
    check("합격" not in (exported, reported) and not any(totals), (exported, reported, totals))


@finding("X18 같은 사진을 새 요청 키로 보내면 라인 불합격 후에도 자동 합격합니다")
@pytest.mark.parametrize("taken_back", [False, True], ids=["reject", "undo"])
def test_new_key_does_not_reset_line_review(reviewers, line, monkeypatch, taken_back):
    api, _, _, project = reviewers
    url, send = line
    enable_scoring(monkeypatch, project)
    api.put(url, json=dict(revision=0, verdict="NG")).raise_for_status()
    if taken_back:
        api.put(url, json=dict(revision=1, verdict=None)).raise_for_status()
    original = send().raise_for_status().json()
    assert original["verdict"] != "합격"
    fresh = send("new-request").raise_for_status().json()
    assert fresh["photoHash"] == original["photoHash"]
    check(fresh["verdict"] != "합격", (original["verdict"], fresh["verdict"]))
