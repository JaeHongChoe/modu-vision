"""Correction loss belongs to the approval, including one issued by the assistant. Shipped release."""
from contextlib import closing, contextmanager
import json
import sqlite3
import threading

import pytest

from backend.api.v2 import (
    approval_revision, carried, decision_records, drift_watch, field_evidence, ledger_mark, operation_trends,
    project_removal, store, unstarted,
)
from backend.tests import test_one_verdict_at_every_exit as exits
from backend.tests.test_assistant_decision_preview import pending
from backend.tests.test_assistant_project_removal import removal
from backend.tests.test_crosscheck_notices_2026_12_30 import (
    approved, broken, damaged, owed_without_receiver, recorded, seen_before, spoil, told,
)
from backend.tests.test_crosscheck_verdict import stored_evaluation_pass  # noqa: F401
from backend.tests.test_crosscheck_verdict_second_2026_12_19 import reviewers  # noqa: F401
from backend.tests.test_team_assistant import session, wait  # noqa: F401
from backend.tests.test_team_server import team  # noqa: F401


def fields(row):
    return {k: row[k] for k in ("undeliveredCorrections", "correctionIds", "correctionMessage")}


def confirm(case, seen):
    return approved(case, expectedName=seen["name"], expectedPhotos=seen["photos"],
                    expectedModels=seen["models"], expectedExcluded=seen["excluded"],
                    expectedHolds=json.dumps(seen["holds"]),
                    expectedUndeliveredCorrections=json.dumps(seen["undeliveredCorrections"]),
                    expectedCorrectionIds=json.dumps(seen["correctionIds"], separators=(",", ":")))


@pytest.mark.parametrize("fault", ["missing", "stopped", "record", "count", "inspection", "mixed"])
def test_known_delivery_and_unknown_loss(reviewers, monkeypatch, fault):
    case = exits.Case(reviewers, monkeypatch).by_person()
    assert exits.notice(case) == exits.PASS and carried.idle(30)
    if fault in ("missing", "stopped"):
        for path in case.receiver.directory.glob(decision_records.FILE + "*"):
            path.unlink()
        if fault == "stopped":
            (case.receiver.directory / decision_records.FILE).write_bytes(b"damaged" * 1000)
            unstarted.failed(case.receiver.directory.parent, case.project, ledger_mark.EmptyLedger())
            assert case.api.get(case.base).status_code == 503
    elif fault == "record":
        spoil(case.project, case.id)
    elif fault == "count":
        def unavailable(*args):
            raise OSError("unavailable")
        monkeypatch.setattr(decision_records, "_corrections", unavailable)
    else:
        if fault == "mixed":
            with decision_records.connection(case.receiver.directory) as db:
                db.execute("insert into mes.notice_pass_due values('missing-row')")
        broken(case)
    seen = seen_before(case)
    if fault != "inspection":
        assert seen["undeliveredCorrections"] is None
        assert "확인할 수 없습니다" in seen["correctionMessage"]
        assert approved(case).status_code == 409 and case.root.exists()
    else:
        assert seen["undeliveredCorrections"] == 0
    if fault == "mixed":
        case.receiver.status = 503
        refused = confirm(case, seen)
        assert refused.status_code == 409 and refused.json()["code"] == "corrections_pending"
        assert case.root.exists()
        case.receiver.status = 200
        with decision_records.connection(case.receiver.directory) as db:
            db.execute("update mes.outbox set due=0")
    answer = confirm(case, seen)
    assert answer.status_code == 200, answer.text
    assert fields(seen) == fields(answer.json()["removed"]) == fields(recorded(case))
    if fault == "inspection":
        assert [n["verdict"] for n in told(case)] == [exits.PASS, exits.REVIEW]
    if fault == "mixed":
        assert [n["verdict"] for n in told(case)] == [exits.PASS, exits.REVIEW, exits.REVIEW]
        assert case.receiver.numbers[-1] == case.receiver.numbers[-2]


@pytest.fixture
def manual_sender(monkeypatch):
    # Start the real assistant, but leave delivery to the test receiver and the
    # approval itself. A periodic sender must not race the controlled deliveries.
    monkeypatch.setattr(decision_records, "dispatch", lambda app: None)


@pytest.mark.parametrize("kind", ["off", "unknown", "settled", "ledger", "missing"])
def test_real_assistant_approval_and_delivery(manual_sender, session, reviewers, monkeypatch, kind):  # noqa: F811
    case = exits.Case(reviewers, monkeypatch)
    if kind == "settled":
        case.by_person()
        assert exits.notice(case) == exits.PASS and carried.idle(30)
        damaged(case)
    else:
        owed_without_receiver(case)
        if kind == "unknown":
            spoil(case.project, case.id)
        if kind in ("ledger", "missing"):
            for path in case.receiver.directory.glob(decision_records.FILE + "*"):
                path.unlink()
            if kind == "ledger":
                (case.receiver.directory / decision_records.FILE).write_bytes(b"damaged" * 1000)
    preview = seen_before(case)
    assert preview["undeliveredCorrections"] == {"off": 1, "settled": 0}.get(kind)
    rid, _, card = pending(session, "delete_project", dict(project_id=case.project["id"]))
    assert fields(card["target"]["removal"]) == fields(preview)
    reply = removal(session[1], rid, card)
    result = wait(session[1], rid, "done", "failed")
    assert result["state"] == "done", result["events"][-1]
    assert fields(reply["removal"]) == fields(preview) == fields(recorded(case))
    assert preview["correctionMessage"] in result["events"][-1]["text"]
    if kind == "settled":
        for row in (preview, card["target"]["removal"], reply["removal"], recorded(case)):
            assert (row["secondChecks"], row["undecided"]) == (0, 1)
        assert [n["verdict"] for n in told(case)] == [exits.PASS, exits.REVIEW]


@pytest.mark.parametrize("extra", [0, 1, 9])
def test_bounded_decision_list_and_stale_approval(reviewers, monkeypatch, extra):
    case = owed_without_receiver(exits.Case(reviewers, monkeypatch))
    first = seen_before(case)
    with decision_records.connection(case.receiver.directory) as db:
        row = db.execute("select at, body from mes.decisions where id=?", (case.id,)).fetchone()
        for n in range(extra):
            key = f"{case.root.name}-{n + 2}"
            db.execute("insert into mes.decisions values(?,?,?)",
                       (key, row[0], json.dumps(dict(json.loads(row[1]), decisionId=key, rowId=n + 2))))
            db.execute("insert into mes.notice_pass_due values(?)", (key,))
    if extra:
        changed = confirm(case, first)
        assert changed.status_code == 409 and changed.json()["code"] == "project_removal_changed"
        assert case.root.exists()
    seen = seen_before(case)
    assert seen["undeliveredCorrections"] == extra + 1
    n = min(extra + 1, decision_records.CORRECTION_EXAMPLES)
    assert len(seen["correctionIds"]) == n
    for key in seen["correctionIds"]:
        assert key in seen["correctionMessage"]
    if extra + 1 > n:
        assert f"외 {extra + 1 - n}건" in seen["correctionMessage"]
    expected = fields(seen)
    if extra + 1 > n:
        expected["correctionIds"] = sorted(f"{case.root.name}-{i}" for i in range(1, extra + 2))
        assert seen["allCorrectionIds"] == expected["correctionIds"]
    assert expected == fields(confirm(case, seen).raise_for_status().json()["removed"]) == fields(recorded(case))


@pytest.fixture
def controlled_index(manual_sender, monkeypatch):
    # The first full connection must happen where the test puts it. The real
    # index fill runs explicitly between the card and approval in the race case.
    monkeypatch.setattr(operation_trends, "start_filling", lambda app: None)
    tick = drift_watch.tick
    monkeypatch.setattr(drift_watch, "tick", lambda *a, **kw: None)
    monkeypatch.setattr(carried, "follow_up", lambda app: None)
    return tick


@pytest.mark.parametrize("route", ["assistant", "page"])
@pytest.mark.parametrize("table", ["absent", "between", "present"])
def test_unknown_across_receipt_upgrade(controlled_index, session, reviewers, monkeypatch, route, table):
    case = owed_without_receiver(exits.Case(reviewers, monkeypatch))
    directory = case.receiver.directory
    spoiled = spoil(case.project, case.id)

    def check_file(expected):
        with closing(sqlite3.connect(directory / decision_records.FILE)) as db:
            assert bool(db.execute("select 1 from sqlite_master where name='notice_corrections'").fetchone()) == expected
            assert db.execute("select cast(body as blob) from decisions where id=?", (case.id,)).fetchone() == (spoiled,)

    if table != "present":
        with closing(sqlite3.connect(directory / decision_records.FILE)) as db:
            db.execute("drop table notice_corrections")
        decision_records.forget(directory)
    seen = seen_before(case)
    assert seen["undeliveredCorrections"] is None and seen["correctionIds"] == []
    assert seen["unverifiedDecisionIds"] == [case.id]
    assert seen["secondChecks"] is None and seen["undecided"] is None
    if route == "assistant":
        rid, _, card = pending(session, "delete_project", dict(project_id=case.project["id"]))
        assert fields(card["target"]["removal"]) == fields(seen)
    check_file(table == "present")
    if table == "between":
        with decision_records.connection(directory) as db:
            assert db.execute("select id from mes.notice_corrections").fetchall() == [(case.id,)]
        check_file(True)
    if route == "assistant":
        reply = removal(session[1], rid, card)
        result = wait(session[1], rid, "done", "failed")
        assert result["state"] == "done", result["events"][-1]
        assert seen["correctionMessage"] in result["events"][-1]["text"]
        receipt = reply["removal"]
    else:
        receipt = confirm(case, seen).raise_for_status().json()["removed"]
    assert fields(receipt) == fields(seen) == fields(recorded(case))


@pytest.mark.parametrize("edit", ["recovery", "amendment"])
def test_index_recovery_during_approval(controlled_index, session, reviewers, monkeypatch, edit):
    case = owed_without_receiver(exits.Case(reviewers, monkeypatch))
    directory = case.receiver.directory
    spoiled = spoil(case.project, case.id)
    if edit == "recovery":
        rid, _, card = pending(session, "delete_project", dict(project_id=case.project["id"]))
        seen = card["target"]["removal"]
        assert seen["undeliveredCorrections"] is None and seen["undecided"] is None
    operation_trends._fill_step(directory.parent, threading.Event(), {})
    carried.require_ready(case.project)
    with decision_records.connection(directory) as db:
        assert db.execute("select cast(body as blob) from mes.damaged_decisions where id=? and restored is not null",
                          (case.id,)).fetchone() == (spoiled,)
    if edit == "amendment":
        # A card that saw the repaired version must still notice an edit in place.
        rid, _, card = pending(session, "delete_project", dict(project_id=case.project["id"]))
        with decision_records.connection(directory) as db:
            db.execute("update mes.decisions set body=json_set(body,'$.fieldOpenedAt',?) where id=?",
                       ("2026-12-30T12:00:00Z", case.id))
    reply = removal(session[1], rid, card)
    result = wait(session[1], rid, "done", "failed")
    if edit == "amendment":
        assert result["events"][-1]["reason"] == "assistant_removal_changed" and case.root.exists()
    else:
        assert result["state"] == "done", result["events"][-1]
        assert fields(reply["removal"]) == fields(seen) == fields(recorded(case))


@pytest.mark.parametrize("error", [OSError, ValueError, sqlite3.DatabaseError])
def test_guard_reports_unavailable_read(session, monkeypatch, error):
    client = session[1]
    project = client.post("/api/v2/projects", json={"name": "삭제 내역 확인"}).raise_for_status().json()["id"]
    rid, _, card = pending(session, "delete_project", dict(project_id=project))
    read = project_removal._read

    @contextmanager
    def unavailable(project, *, preview):
        if not preview:
            raise error("cannot read")
        with read(project, preview=preview) as review:
            yield review

    monkeypatch.setattr(project_removal, "_read", unavailable)
    assert removal(client, rid, card) == {"accepted": True}
    event = wait(client, rid, "failed", "done")["events"][-1]
    assert (event["status"], event["reason"], event["text"]) == (
        422, "assistant_removal_unavailable", project_removal.UNAVAILABLE)
    assert client.get("/api/v2/projects/" + project).status_code == 200


def before_recount(directory):
    # The schema and upgrade marker before the first full opening on this release.
    with closing(sqlite3.connect(directory / decision_records.FILE)) as db, db:
        db.execute("drop table field_credit_recounts")
        db.execute("delete from field_repairs where name=?", (field_evidence.RECOUNT_REASON,))
        db.execute("drop table notice_corrections")
    decision_records.forget(directory)


def receipt_tables(directory, present):
    with closing(sqlite3.connect(directory / decision_records.FILE)) as db:
        assert db.execute("""select count(*) from sqlite_master where name in
                           ('field_credit_recounts','notice_corrections')""").fetchone()[0] == (2 if present else 0)
        if present:
            assert db.execute("select count(*) from field_credit_recounts where reason=?",
                              (field_evidence.RECOUNT_REASON,)).fetchone() == (1,)


def first_approval(session, case, card, rid, seen):
    reply = removal(session[1], rid, card)
    result = wait(session[1], rid, "done", "failed")
    assert result["state"] == "done", result["events"][-1]
    assert fields(card["target"]["removal"]) == fields(seen) == fields(reply["removal"]) == fields(recorded(case))
    assert seen["correctionMessage"] in result["events"][-1]["text"]


@pytest.mark.parametrize("ledger", ["missing", "unknown", "readable"])
@pytest.mark.parametrize("table", ["absent", "between", "present"])
def test_first_approval_across_recount(controlled_index, session, reviewers, monkeypatch, ledger, table):
    case = owed_without_receiver(exits.Case(reviewers, monkeypatch))
    directory = case.receiver.directory
    if ledger == "missing":
        # The first request rebuilds the ledger from inspections. Its loss is
        # still outstanding when the watch takes its next look after the card.
        controlled_index(directory, force=True)
        for path in directory.glob(decision_records.FILE + "*"):
            path.unlink()
        assert seen_before(case)["undeliveredCorrections"] is None
        assert "loss" in ledger_mark.read(directory)
    elif ledger == "unknown":
        spoil(case.project, case.id)
    if table != "present":
        before_recount(directory)
    seen = seen_before(case)
    assert seen["undeliveredCorrections"] == (1 if ledger == "readable" else None)
    rid, _, card = pending(session, "delete_project", dict(project_id=case.project["id"]))
    receipt_tables(directory, table == "present")
    if table == "between":
        with decision_records.connection(directory) as db:
            assert field_evidence.removed_credits(db) is not None
        receipt_tables(directory, True)
    # For absent, leave the first full opening to the deletion itself.
    if ledger == "missing" and table != "absent":
        controlled_index(directory, force=True)
        controlled_index(directory, force=True)
        entries = drift_watch.history(store.metadata(case.project)[0])
        assert sum(e.get("event") == "restarted" and e.get("cause") == "ledger" for e in entries) == 1
    first_approval(session, case, card, rid, seen)


def test_first_open_after_upgrade_before_card(controlled_index, session, reviewers, monkeypatch):
    case = owed_without_receiver(exits.Case(reviewers, monkeypatch))
    directory = case.receiver.directory
    before_recount(directory)
    receipt_tables(directory, False)
    with decision_records.connection(directory) as db:
        assert field_evidence.removed_credits(db) == (0, 0)
    receipt_tables(directory, True)
    seen = seen_before(case)
    rid, _, card = pending(session, "delete_project", dict(project_id=case.project["id"]))
    with decision_records.connection(directory) as db:
        assert field_evidence.removed_credits(db) == (0, 0) and not db.total_changes
    first_approval(session, case, card, rid, seen)


@pytest.mark.parametrize("tool", ["delete_project", "start_training", "inspect_folder"])
def test_restart_keeps_the_card_but_a_real_hold_is_named(tool):
    initial = dict(driftWatch=dict(modelId="m", level=0))
    restarted = dict(driftWatchStart=dict(modelId="m", seq=1), driftHoldNumber=0,
                     driftHoldHistory=[dict(event="restarted", cause="ledger", modelId="m")])
    with approval_revision.scope(tool, {}):
        before = approval_revision.revision(initial)
        assert before == approval_revision.revision(restarted)
        for key, value in (("driftHold", {"modelId": "m"}), ("driftHoldNumber", 1),
                           ("driftHoldHistory", [{"event": "released"}]), ("driftWatchSettings", {"holdAt": "off"}),
                           ("driftReference", {"modelId": "m"}), ("driftNotices", [{"state": "held"}])):
            after = approval_revision.revision(dict(restarted, **{key: value}))
            assert approval_revision.changed(before, after) == [approval_revision.DRIFT[key]]
        assert before != approval_revision.revision(dict(restarted, futurePolicy=1))


def test_real_watch_setting_change_names_the_item(controlled_index, session, reviewers, monkeypatch):
    case = owed_without_receiver(exits.Case(reviewers, monkeypatch))
    rid, _, card = pending(session, "delete_project", dict(project_id=case.project["id"]))
    case.api.put(case.base + "/drift/watch/settings", json=dict(holdAt="caution", revision=0)).raise_for_status()
    removal(session[1], rid, card)
    result = wait(session[1], rid, "failed", "done")
    event = result["events"][-1]
    assert result["state"] == "failed" and event["status"] == 412 and case.root.exists()
    assert "변화 감지 보류 설정" in event["text"] and "그 밖의 프로젝트 설정" not in event["text"]


@pytest.mark.parametrize("shown,current,allowed", [
    (None, None, True), (None, 0, True), (None, 1, False),
    (0, None, False), (1, None, False), (2, 1, True), (1, 2, False), (1, 1, True),
])
def test_three_removal_statements(shown, current, allowed):
    for key in ("undeliveredCorrections", "secondChecks", "undecided"):
        before = project_removal.statements(decision_records.CorrectionLoss(0), (0, 0))
        before[key] = shown
        now = {**before, key: current}
        assert project_removal.accepts_statements(before, now) == allowed


@pytest.mark.parametrize("damage", ["decisions", "notice_pass_due", "older", "outbox", "failed_alerts", "mail_outbox", "mail_route"])
def test_approve_unknown_from_both_previews(controlled_index, session, reviewers, monkeypatch, damage):
    """The approval goes through the assistant. The same project's page showed the same losses."""
    from backend.tests.test_crosscheck_notices_2026_12_30 import _no_words_told, _page

    case = owed_without_receiver(exits.Case(reviewers, monkeypatch))
    if damage == "older":
        _no_words_told(case)
    else:
        _page(case, damage)
    seen = seen_before(case)
    assert carried.idle(30)
    if damage == "older":
        assert case.api.get(case.base).status_code == 503
    rid, _, card = pending(session, "delete_project", dict(project_id=case.project["id"]))
    assert seen["undeliveredCorrections"] is None
    reply = removal(session[1], rid, card)
    result = wait(session[1], rid, "done", "failed")
    assert result["state"] == "done", result["events"][-1]
    line = recorded(case)
    assert line["unreadableParts"]
    event = next(e["result"] for e in result["events"] if "deleted" in e.get("result", {}))
    for key in ("secondChecks", "undecided", "undeliveredCorrections", "correctionMessage"):
        assert seen[key] == card["target"]["removal"][key] == reply["removal"][key] == event[key] == line[key]
    assert project_removal.statement_text(line) in result["events"][-1]["text"]


def test_open_work_requires_one_new_dialog(controlled_index, reviewers, monkeypatch):
    from backend.tests.test_crosscheck_notices_2026_12_30 import _one_undecided

    case = owed_without_receiver(exits.Case(reviewers, monkeypatch))
    shown = seen_before(case)
    _one_undecided(case)
    refusal = confirm(case, shown)
    assert refusal.status_code == 409
    fresh = refusal.json()["details"]
    assert fresh["undecided"] == 1
    receipt = confirm(case, fresh).raise_for_status().json()["removed"]
    for key in ("secondChecks", "undecided", "undeliveredCorrections"):
        assert fresh[key] == receipt[key] == recorded(case)[key]


def test_removal_counts_only_the_damaged_action_on_the_run_mode_read(reviewers, monkeypatch):
    from types import SimpleNamespace

    from backend.tests.test_secondcheck_undo_2026_12_24 import set_action

    api, _, base, project = reviewers
    case = SimpleNamespace(api=api, base=base, project=project)
    case.run = exits.upload(case.api, case.base, ["one.png", "two.png"])
    summary = exits.terminal(case.api, case.run)
    for pid in (1, 2):
        exits.stand.decide(case.api, case.run, summary, pid, "OK", 0, visibleMs=700).raise_for_status()
    assert carried.idle(30)
    set_action(case.project, case.run, 2, 1, "{")
    opened = []
    connect = sqlite3.connect

    def trace(path, *args, **kwargs):
        if exits.run_id(case.run) + "/run.sqlite" in str(path):
            opened.append(path)
        return connect(path, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(sqlite3, "connect", trace)
        assert project_removal.open_work(case.project) == (0, 1)
    assert len(opened) <= 2
    shown = seen_before(case)
    receipt = confirm(case, shown).raise_for_status().json()["removed"]
    for item in (shown, receipt, recorded(case)):
        assert (item["undeliveredCorrections"], item["secondChecks"], item["undecided"]) == (0, 0, 1)


def test_watch_rollover_keeps_material_history():
    state = dict(driftHoldNumber=1, driftHoldHistory=[dict(event="placed", number=n)
                                                     for n in range(drift_watch.HISTORY_LIMIT)])
    before = approval_revision.revision(state)
    for cause in ("store", "ledger", "store"):
        drift_watch._record(state, event="restarted", modelId="m", cause=cause, backupAt=None)
        assert approval_revision.revision(state) == before
    state["driftHoldHistory"][0]["number"] = -1
    assert approval_revision.revision(state) != before


def test_unrecognized_notice_verdict_never_passes():
    from backend.api.v2 import notice_body

    for word, expected in (("OK", "합격"), ("NG", "불합격"), ("REVIEW", "재검"), ("?", "재검")):
        assert notice_body.decision(dict(verdict=word))["verdict"] == expected
