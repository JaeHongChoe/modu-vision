import json
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest

from backend.api.v2 import decision_records as ledger
from backend.api.v2 import field_evidence as evidence
from backend.api.v2 import field_tally
from backend.api.v2.history_entries import timed
from backend.tests.drift_seed import WATCH_OFF


@pytest.fixture
def field_dir(tmp_path):
    from backend.api.v2 import store

    directory = store.v2_dir({"project_dir": tmp_path})
    directory.mkdir()
    return directory

# The stops of a model's own pass are the subject: with the value closed they would hold for the lock alone.
pytestmark = pytest.mark.usefixtures("opened_release")


def config(model="m", n=12, **extra):
    return evidence.configuration(model, dict(independentDefects=n, independentMisses=0,
        missRateUpper95=None, threshold=.8, reason="miss_bound_exceeded", **extra), {"fieldAuditPercent":100})


def opened(db, state=None, prefix="!", **facts):
    """A configuration whose gate is open on field evidence, the only thing that opens one: enough confirmed catches
    of defective parts, none missed. (A manager exception, a release and the starting mode open nothing, in any type.)"""
    base = dict(independentDefects=12, independentMisses=0, missRateUpper95=None, threshold=.8,
                reason="miss_bound_exceeded")
    cfg = evidence.configuration("m", dict(base, **facts), dict(state or {}, fieldAuditPercent=100))
    seed_catches(db, cfg, evidence.needed(0, 0, cfg["target"]), prefix)
    assert not evidence.permission(cfg, evidence.read(db, cfg["key"]))["reviewAllNormal"]
    return cfg


def inspect(db, cfg, ident, *, group=None, digest=None, visual=None, excluded=False, passed=False, score=None):
    assignment = evidence.assign(db, cfg, digest or ident, group, "run", visual, excluded, passed, photo_score=score)
    number, = db.execute("select count(*)+1 from mes.decisions").fetchone()
    item = dict(decisionId=ident, time=ident, modelId="m", reasons=[], photoHash=digest or ident,
                overrideHistory=[], fieldAssignment=assignment, runId="run", rowId=number)
    ledger.save(db, item)
    return item


def say(item, verdict, at, revision=None):
    """A person's decision as the product writes it: a good counts only where the whole history can be read. ``revision``:
    how many entries there are then, the earlier ones decisions that were taken back."""
    history = item.setdefault("overrideHistory", [])
    entry = dict(pid=item.get("rowId", 1), event="decision", previous=None, decision=verdict, actor="first", at=at)
    while revision and len(history) < revision - 1:
        history.append(dict(entry, event="undo", revision=len(history) + 1, decision=None))
    if verdict is None and history and history[-1]["decision"]:   # the person takes their last decision back
        entry.update(event="undo", previous=history[-1]["decision"], act=dict(kind="undo", target=len(history)))
    history.append(dict(entry, revision=len(history) + 1))
    if item.get("source") == "api":   # an entry of a line record names no photo, and a decision has no ``event``
        history[:] = [{key: value for key, value in entry.items() if key != "pid" and value != "decision"} for entry in history]
    item["humanVerdict"] = verdict
    if item.get("source"):   # a record of an inspection or of the line always holds its verdict
        item.setdefault("verdict", {"OK": "합격", "NG": "불합격"}[verdict])
    return item


def confirm(db, item, verdict):
    say(item, verdict, item["time"] if timed(item["time"]) else "2026-01-01T00:00:00Z")
    ledger.save(db, item)


def seed_catches(db, cfg, count, prefix="!"):
    for i in range(count):
        confirm(db, inspect(db, cfg, f"{prefix}{i:03}", group=("" if prefix == "!" else prefix) + f"part-{i}", score=.9), "NG")


def test_a_stored_exception_waives_nothing_not_even_the_saved_evaluation_minimum(tmp_path):
    from backend.api.v2 import designation

    release = dict(modelId="m", enabled=True, reason="저장 평가 확인", ruleRevision=0)
    state = dict(photoLabels=[], activeModelId="m", autoPassMinimumDefects=40, autoPassException=release, **WATCH_OFF)
    stored = dict(split="test", defects=35, missed=0, missedLocations=0)
    facts = dict(threshold=.6, dense=True, reason="miss_bound_exceeded", missRateUpper95=None)
    cfg = evidence.configuration("m", facts, state)
    assert designation.pass_criterion(state, "m", stored)["rule"] == "held"
    assert designation.pass_criterion(state, "m", dict(stored, defects=40))["rule"] == "stored_evaluation"
    # Include the previously frozen layout too. Reopening a pending run must not
    # restore the authority the old recipe gave a stored-evaluation exception.
    legacy = dict(cfg, managerException=release, override=dict(release, reason="miss_bound_exceeded",
                  threshold=.6, independentMisses=0, independentDefects=0, missRateTarget=.05))
    for item in (cfg, legacy, evidence.current_controls(legacy, state, enforce_designation=True, stream="run")):
        for defects in (0, 96):
            gate = evidence.permission(item, dict(evidence.empty(), caught=defects))
            assert gate["reviewAllNormal"] and not gate["autoOkOverride"] and not gate["verified"]
        verified = evidence.permission(item, dict(evidence.empty(), caught=97))
        assert verified["verified"] and not verified["reviewAllNormal"] and not verified["autoOkOverride"]
    with ledger.connection(tmp_path) as db:
        assignment = inspect(db, cfg, "candidate", passed=True)["fieldAssignment"]
    assert assignment["stream"] == "held" and not assignment["automaticPass"]


def test_a_deleted_legacy_run_preserves_blocked_counts_but_never_suggests_reopening(tmp_path, field_dir, monkeypatch):
    from backend.api.v2 import designation, field_evidence, report_tables, routing_forecast, store

    monkeypatch.setattr(field_evidence, "excluded_inputs", lambda *_: (set(), set(), True))
    project = {"task": "detection", "project_dir": str(tmp_path)}
    monkeypatch.setattr(store, "job_entry", lambda _, model: dict(id=model, kind="training"))
    facts = dict(independentDefects=12, independentMisses=0, missRateUpper95=None, threshold=.8,
                 reason="miss_bound_exceeded")
    state = {"archivedInspections": {"run": {"at": "old"}}}
    with ledger.connection(field_dir) as db:
        cfg = config()
        inspect(db, cfg, "a")
        newer = inspect(db, cfg, "b", score=.9)
        newer["runId"] = "available"
        confirm(db, newer, "NG")

    def read():
        return evidence.apply(project, "m", state, facts)

    monkeypatch.setattr(report_tables, "model_rows", lambda *_: ({}, {}, None, {"automaticPassSuspended": True}, [], False))
    monkeypatch.setattr(store, "read_state", lambda *_: state)
    monkeypatch.setattr(designation, "stored_pass_facts", lambda *_: {"split": "test", "defects": 30, "missed": 0})
    monkeypatch.setattr(routing_forecast, "field_gate", lambda *_: read())
    assert "finish_pass_candidates" in routing_forecast.forecast(None, project, "m")["fastest"]
    state["archivedInspections"]["run"].update(deletedAt="deleted")
    field = read()["fieldEvidence"]
    assert field["waitingForReview"]["runId"] == "run" and not field["caught"]
    assert field["deletedReview"]
    forecast = routing_forecast.forecast(None, project, "m")
    assert forecast["held"] and forecast["field"]["deletedReview"] and not forecast["fastest"]
    # The flag is a view of the current deletion receipt. No summary changes on a read.
    state["archivedInspections"] = {}
    assert not read()["fieldEvidence"].get("deletedReview")


def test_a_deleted_run_whose_passes_wait_for_a_second_person_names_that_cause(tmp_path, field_dir, monkeypatch):
    """S334. The unconfirmed photos of the deleted inspection are passes that wait since the two-person check is on."""
    monkeypatch.setattr(evidence, "excluded_inputs", lambda *_: (set(), set(), True))
    project = {"project_dir": str(tmp_path)}
    facts = dict(independentDefects=12, independentMisses=0, missRateUpper95=None, threshold=.8,
                 reason="miss_bound_exceeded")
    state = {"archivedInspections": {"run": {"at": "old", "deletedAt": "deleted"}}}
    with ledger.connection(field_dir) as db:
        cfg = config()
        for ident, person in (("run-1", "one"), ("run-2", None), ("other-1", "one")):
            item = dict(inspect(db, cfg, ident, score=.9), source="run", runId=ident.partition("-")[0], rowId=int(ident[-1]),
                        verdict="재검")
            if person:
                item.update(verdict="합격", humanVerdict="OK", overrideHistory=[
                    dict(at="2026-01-01T00:00:00Z", event="decision", previous=None, decision="OK", actor=person, revision=1,
                         pid=int(ident[-1]))])
            ledger.save(db, item)
    monkeypatch.setattr(evidence, "_deleted_review", lambda *_: True)
    read = lambda: evidence.apply(project, "m", state, facts)["fieldEvidence"]  # noqa: E731
    assert "deletedSecondChecks" not in read()
    state["secondCheckPercent"] = 100
    assert read()["deletedSecondChecks"] == 1


def test_deleted_audit_obeys_original_deadline_even_after_a_threshold_change(tmp_path, field_dir, monkeypatch):
    monkeypatch.setattr(evidence, "excluded_inputs", lambda *_: (set(), set(), True))
    project = {"project_dir": str(tmp_path)}
    state = {"archivedInspections": {"run": {"deletedAt": "old"}}}
    with ledger.connection(field_dir) as db:
        cfg = opened(db)
        active = inspect(db, cfg, "run-1", passed=True)
        assert active["fieldAssignment"]["stream"] == "audit"
        assert evidence.pending_run_review(db, "run", state)
        assert not evidence.pending_run_review(db, "run", dict(state, jobs={"m": {"deletedAt": "old"}}))
    for threshold in (.8, .7):
        def current():
            return evidence.apply(project, "m", state, dict(threshold=threshold, missRateUpper95=None))
        monkeypatch.setattr(evidence.time, "time", lambda: active["fieldAssignment"]["auditDeadline"] - 1)
        assert current()["fieldEvidence"]["deletedReview"]
        assert current()["reason"] != "overdue_audit"
        monkeypatch.setattr(evidence.time, "time", lambda: active["fieldAssignment"]["auditDeadline"])
        assert current()["reason"] == "overdue_audit"
        assert current()["fieldEvidence"]["deletedReview"]


def test_blocked_catch_points_to_earlier_pending_review(tmp_path):
    cfg = config()
    with ledger.connection(tmp_path) as db:
        older = inspect(db, cfg, "a")
        newer = inspect(db, cfg, "b", score=.9)
        confirm(db, newer, "NG")
        totals = evidence.read(db, cfg["key"])
        assert totals["caught"] == 0
        assert totals["waitingForReview"] == {"runId": "run", "rowId": 1, "decisionId": "a", "returnedFor": None, "heldCaught": 1}
        confirm(db, older, "OK")
        totals = evidence.read(db, cfg["key"])
        assert totals["caught"] == 1 and totals["waitingForReview"] is None


def _second_verdict(db, item, state, truth="NG", revision=1):
    item.update(source="watch", rowId=1, time="2026-01-01T00:00:00Z", humanVerdict=truth,
                verdict="불합격" if truth == "NG" else "합격")
    history = item["overrideHistory"]
    said = dict(pid=1, event="decision", actor="first", revision=revision, previous=None, decision=truth, at="2026-01-01T00:00:00Z")
    while len(history) < revision - 1:   # the number of an entry is its place
        history.append(dict(said, event="undo", revision=len(history) + 1, previous=truth, decision=None))
    history.append(said)
    ledger.save(db, item, field_state=state)


def _second_state(**changes):
    # J2 (fx-verdict-6, 118fc10ac): an agreement is stored with the value agreed with; one without a verdict of its
    # own is no agreement. The agreement here is stored as the product stores it now.
    key = "second/inspection/run-1/1"
    opinion = dict(id=key, item=key, kind="second", source="inspection", firstReviewer="first",
                   run="run", photoId="1", who="second", action="agree", decision="NG", verdict="NG",
                   at="2026-01-01T00:01:00Z")
    return dict(secondCheckPercent=100, reviewResults={key: dict(opinion, **changes)})


def _line_catches(db, cfg, count):
    for i in range(count):
        row = inspect(db, cfg, f"!{i:03}", group=f"part-{i}", score=.9)
        # As the line writes it: sent to a person first, and received before the photo under test.
        row.update(source="api", initialVerdict="재검", time=f"2025-12-31T00:{i // 60:02}:{i % 60:02}Z")
        confirm(db, row, "NG")


def test_pending_review_tracks_each_live_model_and_is_cleared_on_withdrawal(tmp_path):
    cfg = config("m")
    state = dict(secondCheckPercent=100, jobs={"old": {"deletedAt": "old"}, "m": {}},
                 archivedInspections={"run": {"deletedAt": "old"}})
    with ledger.connection(tmp_path) as db:
        db.execute("create table withdrawn_records(pid integer primary key, body text)")
        for digest in ("run-2", "run-3"):
            old = inspect(db, config("old"), digest)
            old.update(source="watch", modelId="old")
            ledger.save(db, old)
        assert not evidence.pending_run_review(db, "run", state)
        receipt = inspect(db, cfg, "run-1")
        _second_verdict(db, receipt, state)
        assert evidence.pending_run_review(db, "run", state)
        assert evidence._deleted_review(db, "m", cfg["key"], evidence.read(db, cfg["key"]), state)
        before = ledger.withdraw_prediction(db, "run", 1, "NG", dict(modelInputIssue="legacy_model_inputs",
                                                                    needsReview=True))
        evidence.recount_withdrawals(db, {cfg["key"]: before})
        assert not db.execute("select 1 from mes.field_checks").fetchone()
        assert not evidence.pending_run_review(db, "run", state)
        assert not evidence.sync_reviews(db, state, verify=True)


def test_second_check_holds_the_last_catch_until_agreement_and_rechecks_after_restart(tmp_path):
    cfg = config(n=30)
    state = dict(secondCheckPercent=100)
    with ledger.connection(tmp_path) as db:
        _line_catches(db, cfg, 96)
        decision = inspect(db, cfg, "run-1")
        _second_verdict(db, decision, state)
        field = evidence.read(db, cfg["key"])
        assert field["caught"] == 96 and field["secondChecksPending"] == 1
        assert evidence.permission(cfg, field)["reviewAllNormal"]
        assert not db.execute("select 1 from mes.field_notices").fetchall()

    with ledger.connection(tmp_path) as db:
        for invalid in (_second_state(who="first"), _second_state(action="disagree"), _second_state(decision="OK")):
            evidence.sync_reviews(db, invalid)
            assert evidence.read(db, cfg["key"])["caught"] == 96
        approved = _second_state()
        evidence.sync_reviews(db, approved)
        field = evidence.read(db, cfg["key"])
        assert field["caught"] == 97 and not field.get("secondChecksPending")
        assert not evidence.permission(cfg, field)["reviewAllNormal"]
        # A correction is an independent revision, even with the same verdict and photo.
        _second_verdict(db, decision, approved, revision=3)
        assert evidence.read(db, cfg["key"])["caught"] == 96
        assert evidence.permission(cfg, evidence.read(db, cfg["key"]))["reviewAllNormal"]


def test_reopening_legacy_review_cache_keeps_the_audit_clock_and_miss_stop(tmp_path):
    cfg = config(n=30)
    state = dict(secondCheckPercent=100)
    with ledger.connection(tmp_path) as db:
        _line_catches(db, cfg, 97)
        decision = inspect(db, cfg, "run-1", passed=True)
        a = decision["fieldAssignment"]
        assert a["stream"] == "audit"
        a["assignedAt"] = 0
        a["auditDeadline"] = 1
        _second_verdict(db, decision, {}, "OK")
        before = evidence.read(db, cfg["key"])
        assert before["confirmedGood"] == 1 and before["auditPending"] == 0
        original = db.execute("select body from mes.decisions where id='run-1'").fetchone()
    with ledger.connection(tmp_path) as db:
        evidence.sync_reviews(db, state)
        after = evidence.read(db, cfg["key"])
        assert after["confirmedGood"] == after["auditGood"] == 0
        assert after["auditPending"] == after["secondChecksPending"] == 1
        assert evidence.permission(cfg, after)["reason"] == "overdue_audit"
        assert evidence.stop_notice(db, "m", .05, "overdue_audit")["decisionId"] == "run-1"
        assert db.execute("select body from mes.decisions where id='run-1'").fetchone() == original
        _second_verdict(db, decision, state, revision=2)
        after = evidence.read(db, cfg["key"])
        assert after["observedPassMiss"] and after["auditMissed"] == after["missed"] == 1
        assert after["pendingDeadline"] == 1
        assert evidence.permission(cfg, after, at=0)["reason"] == "confirmed_pass_miss"


def test_offline_recheck_and_restart_restore_review_eligibility_without_duplicate_notifications(tmp_path):
    import sqlite3
    import subprocess
    import sys
    from contextlib import closing
    from backend.api.v2 import field_reviews, store

    project = dict(project_dir=tmp_path, task="classification")
    directory = store.v2_dir(project)
    directory.mkdir()
    state = dict(store._empty_state(), secondCheckPercent=100)
    store.write_state(project, state)
    cfg = config(n=30)
    with ledger.connection(directory) as db:
        _line_catches(db, cfg, 96)
        item = inspect(db, cfg, "run-1")
        _second_verdict(db, item, state)
        assert evidence.read(db, cfg["key"])["caught"] == 96

    # Simulate a crash between the catalog and ledger commits.
    approval = dict(state, **_second_state())
    store.write_state(project, approval)
    with ledger.connection(directory) as db:
        field_reviews.ensure_current(db, project, approval)
        field_reviews.ensure_current(db, project, state)
        summary = evidence.read(db, cfg["key"])
        assert summary["caught"] == 97 and summary["lastChange"] == "2026-01-01T00:01:00Z"
        assert not db.execute("select 1 from mes.field_notices").fetchone()
        db.execute("delete from mes.field_checks")

    def replay(*flags):
        return subprocess.run([sys.executable, "scripts/rebuild/recompute_field_evidence.py", str(directory), *flags],
                              capture_output=True, text=True, timeout=60)

    result = replay()
    assert result.returncode == 1 and "1 mismatches" in result.stdout, result.stderr
    with closing(sqlite3.connect(directory / ledger.FILE)) as db:
        assert not db.execute("select 1 from field_checks").fetchone()
    assert replay("--repair").returncode == 0
    assert replay().returncode == 0
    with ledger.connection(directory) as db:
        assert evidence.read(db, cfg["key"]) == summary
        assert db.execute("select count(*) from mes.field_checks").fetchone()[0] == 1
        assert not db.execute("select 1 from mes.field_notices").fetchone()


def test_pending_second_check_blocks_a_later_catch_without_replaying_a_receipt(tmp_path):
    cfg = config(n=30)
    with ledger.connection(tmp_path) as db:
        _line_catches(db, cfg, 95)
        decision = inspect(db, cfg, "run-1")
        _second_verdict(db, decision, dict(secondCheckPercent=100))
        following = inspect(db, cfg, "run-2")
        following.update(source="api", initialVerdict="재검", time="2026-01-01T00:00:01Z")
        confirm(db, following, "NG")
        field = evidence.read(db, cfg["key"])
        assert field["caught"] == 95 and field["secondChecksPending"] == 1
        assert field["waitingForReview"] == dict(runId="run", rowId=1, decisionId="run-1", secondCheck=True,
                                                 returnedFor=None, heldCaught=1)
        db.execute("insert into mes.field_review_state values(1,'100/old') on conflict(slot) do update set version='100/old'")
        # One agreement completes two parts. Only the gate transition is new.
        prior = db.execute("select count(*) from mes.outbox").fetchone()[0]
        state = _second_state()
        opinion = next(iter(state["reviewResults"].values()))
        db.execute("insert into mes.hook values(1,null,null)")
        for _ in range(2):
            evidence.sync_reviews(db, state, previous="100/old", opinion=opinion)
        assert evidence.read(db, cfg["key"])["caught"] == 97
        assert db.execute("select count(*) from mes.outbox").fetchone()[0] == prior + 1
        event, = db.execute("select body from mes.field_notices").fetchone()
        assert json.loads(event)["type"] == "field_gate_opened"
        assert json.loads(event)["time"] == opinion["at"]


def test_partial_copy_cannot_supply_an_independent_catch(tmp_path):
    cfg = config()
    with ledger.connection(tmp_path) as db:
        row = inspect(db, cfg, "copy", score=.9)
        row["carriedDecision"] = dict(sourceRun="prior", decision="NG")
        confirm(db, row, "NG")
        field = evidence.read(db, cfg["key"])
        assert field["caught"] == 0
        assert evidence.summarize_reentry(list(evidence.assignments(db, cfg["key"])), 0)["caught"] == 0
        row["carriedDecision"] = None
        confirm(db, row, "NG")
        assert evidence.read(db, cfg["key"])["caught"] == 1


def test_legacy_partial_copy_recount_keeps_an_automatic_pass_miss(tmp_path):
    with ledger.connection(tmp_path) as db:
        cfg = opened(db, onlyGoodCalibration=True)
        seeded = evidence.read(db, cfg["key"])["caught"]
        for key, passed in (("caught", False), ("miss", True)):
            confirm(db, inspect(db, cfg, key, passed=passed), "NG")
        before = evidence.read(db, cfg["key"])
        assert before["caught"] == seeded + 1 and before["missed"] == 1 and before["observedPassMiss"]
        notices = db.execute("select body from mes.field_notices").fetchall()
        db.execute("""update mes.decisions set body=json_set(body,
            '$.carriedDecision',json_object('sourceRun','old','decision','NG'))""")
        db.execute("drop table mes.field_repairs")
    with ledger.connection(tmp_path) as db:
        after = evidence.read(db, cfg["key"])
        assert after["caught"] == 0 and after["missed"] == 1 and after["observedPassMiss"]
        assert evidence.permission(cfg, after)["reviewAllNormal"]
        assert db.execute("select body from mes.field_notices").fetchall() == notices
        assert not db.in_transaction
        db.execute("begin immediate")
        assert db.in_transaction


def test_bundles_exclusion_revisions_and_recompute(tmp_path):
    cfg = config()
    with ledger.connection(tmp_path) as db:
        for ident, group, visual in (("a","LOT-1",None), ("b","LOT-1",None), ("c",None,"0000"),
                                     ("d",None,"0001"), ("e","training",None)):
            row = inspect(db, cfg, ident, group=group, visual=visual, excluded=ident=="e")
            confirm(db, row, "NG")
        assert evidence.read(db, cfg["key"])["caught"] == 2
        assert evidence.read(db, cfg["key"])["approximateUnits"]
        confirm(db, row, None)
        assert evidence.read(db, config("other")["key"]) == evidence.empty()
        different_cutoff = evidence.configuration("m", dict(threshold=.75, missRateUpper95=None), {})
        assert evidence.read(db, different_cutoff["key"]) == evidence.empty()
        assert evidence.read(db, cfg["key"]) == evidence.summarize(evidence.assignments(db, cfg["key"]))


def test_audit_miss_notice_close_and_reopen(tmp_path):
    cfg = config(n=58)
    with ledger.connection(tmp_path) as db:
        db.execute("insert into mes.hook values(1,'unused','test')")
        seed_catches(db, cfg, 96)
        confirm(db, inspect(db, cfg, "000"), "NG")
        assert not evidence.permission(cfg, evidence.read(db,cfg["key"]))["reviewAllNormal"]
        miss = inspect(db, cfg, "001", passed=True)
        assert miss["fieldAssignment"]["stream"] == "audit"
        confirm(db, miss, "NG")
        from backend.api.v2.home_summary import miss_source
        assert miss_source(db, miss) == "audit"
        assert evidence.permission(cfg, evidence.read(db,cfg["key"]))["reviewAllNormal"]
        assert db.execute("select count(*) from mes.outbox where json_extract(body,'$.type')='field_pass_miss'").fetchone()[0] == 1
        for i in range(2, 43):
            confirm(db, inspect(db, cfg, f"{i:03}"), "NG")
        s = evidence.read(db,cfg["key"])
        assert s["auditMissed"] == 1 and s["auditCaught"] == 41
        assert not evidence.permission(cfg,s)["reviewAllNormal"]
        notices = [json.loads(row[0]) for row in db.execute("select body from mes.field_notices order by id")]
        assert [n["type"] for n in notices] == ["field_gate_opened", "field_pass_miss", "field_gate_opened"]
        assert notices[0]["runId"] == "run" and notices[0]["rowId"] == "97"
        assert not notices[0]["goodOnlyUnverified"] and not notices[1]["goodOnlyFirstMiss"]
        assert notices[2]["previousGate"]["reviewAllNormal"] and not notices[2]["gate"]["reviewAllNormal"]
        assert db.execute("select count(*) from mes.outbox where json_extract(body,'$.type')='field_gate_opened'").fetchone()[0] == 2
        confirm(db, miss, "OK")
        assert evidence.read(db, cfg["key"])["auditMissed"] == 0
        confirm(db, miss, None)
        assert evidence.read(db, cfg["key"]) == evidence.summarize(evidence.assignments(db, cfg["key"]))


def test_good_only_modes_and_unsampled_miss(tmp_path):
    cfg = config(n=0, onlyGoodCalibration=True)
    assert evidence.permission(cfg, evidence.empty())["reviewAllNormal"]
    # The starting mode does not open the gate either: only evidence does.
    cfg = evidence.current_controls(cfg, {"goodOnlyStartingMode": "pass_while_unverified"}, stream="run")
    assert evidence.permission(cfg, evidence.empty())["reviewAllNormal"]
    with ledger.connection(tmp_path) as db:
        cfg = opened(db, onlyGoodCalibration=True)
        row = inspect(db, dict(cfg, percent=0), "001", passed=True)
        assert row["fieldAssignment"]["automaticPass"]
        confirm(db, row, "NG")
        s = evidence.read(db, cfg["key"])
        assert s["unsampledConfirmations"] == 1 and s["missed"] == 1
        assert evidence.permission(cfg,s)["reviewAllNormal"]
        notice = json.loads(db.execute("select body from mes.field_notices order by id desc limit 1").fetchone()[0])
        # The "passing while unverified" start no longer exists, so the notice never claims it.
        assert notice["type"] == "field_pass_miss" and not notice["goodOnlyUnverified"] and not notice["goodOnlyFirstMiss"]
        confirm(db, row, None)
        confirm(db, row, "NG")
        notices = [json.loads(row[0]) for row in db.execute("select body from mes.field_notices order by id")]
        assert [n["type"] for n in notices] == ["field_gate_opened", "field_pass_miss", "field_gate_opened", "field_pass_miss"]
        assert not notices[-1]["goodOnlyFirstMiss"]


def test_reviewer_revision_race(tmp_path, field_dir, monkeypatch):
    from types import SimpleNamespace
    from backend.api.v2 import line_inference as line
    from backend.api.v2.errors import ApiV2Error
    cfg = config()
    with ledger.connection(field_dir) as db:
        row = inspect(db, cfg, "a")
        row.update(source="api", verdict="재검")
        ledger.save(db, row)
    monkeypatch.setattr(line.routes, "_project", lambda request: {"project_dir": tmp_path})
    monkeypatch.setattr(line.store, "metadata", lambda project: ({}, {}))
    barrier = Barrier(2)
    def decide(user):
        req = SimpleNamespace(state=SimpleNamespace(team_actor=dict(id=user, username=user, administrator=True)))
        barrier.wait()
        try:
            line.confirm_line("p", "a", line.LineConfirmation(revision=0, verdict="NG"), req)
            return 200
        except ApiV2Error as exc:
            return exc.status
    with ThreadPoolExecutor(2) as pool:
        assert sorted(pool.map(decide, ["a","b"])) == [200,409]
    with ledger.connection(field_dir) as db:
        assert evidence.read(db, cfg["key"])["caught"] == 1


def test_frozen_membership_and_unfinished_reviews(tmp_path, monkeypatch):
    from backend.api.v2 import model_manifests
    monkeypatch.setattr(model_manifests, "model_state", lambda p,m: {"photos":{
        "train":{"sha256":"a"*64, "groupKey":"LOT-8"}, "calibration":{"sha256":"b"*64}
    }})
    hashes, groups, known = evidence.excluded_inputs({}, "m")
    assert known and hashes == {"a"*64, "b"*64} and groups == {"LOT-8"}
    cfg = config(n=58)
    with ledger.connection(tmp_path) as db:
        seed_catches(db, cfg, 96)
        for ident, digest, group in (("1","a"*64,"other"), ("2","other","LOT-8")):
            confirm(db, inspect(db, cfg, ident, digest=digest, group=group,
                               excluded=digest in hashes or group in groups), "NG")
        first = inspect(db, cfg, "3", passed=True)
        confirm(db, inspect(db, cfg, "4"), "NG")
        assert evidence.permission(cfg, evidence.read(db,cfg["key"]))["reviewAllNormal"]
        confirm(db, first, "OK")
        assert not evidence.permission(cfg, evidence.read(db,cfg["key"]))["reviewAllNormal"]


def test_notice_even_when_permission_stays_open(tmp_path):
    cfg = config(n=200)
    with ledger.connection(tmp_path) as db:
        seed_catches(db, cfg, 200)
        db.execute("delete from mes.field_notices")
        item = inspect(db, cfg, "1", passed=True)
        confirm(db, item, "NG")
        state = evidence.permission(cfg, evidence.read(db,cfg["key"]))
        assert not state["reviewAllNormal"]
        assert db.execute("select count(*) from mes.field_notices").fetchone()[0] == 1


def test_line_review_routing_and_recompute_command(team, monkeypatch):
    import hashlib
    import subprocess
    import sys
    from backend.api.v2 import line_inference, model_manifests, store
    from backend.tests.test_api_v2 import png
    from backend.tests.test_team_server import login
    from backend.tests.test_api_v2_lifecycle import routes_project

    app, api = team
    admin = login(api, "admin")
    project_id = api.post("/api/v2/projects", headers=admin, json={"name":"field", "task":"classification"}).json()["id"]
    project = routes_project(next(app.state.core.state.project_dir.glob(f"*-{project_id}")))
    path = "/api/v2/projects/" + project_id
    with store.transaction(project) as state:
        store.add_job(state, "model", "training", last_state="done")
        state["activeModelId"] = "model"
        state["designationHistory"] = [{"modelId": "model"}]  # 운영 모델로 지정한 모델
        state["fieldAuditPercent"] = 100  # every automatic reject is sampled for a person
    image = png()
    monkeypatch.setattr(model_manifests, "model_state", lambda *args: {"photos":{"train":{
        "sha256":hashlib.sha256(image).hexdigest(), "groupKey":"train-lot"}}})
    cfg = config("model", n=58)
    monkeypatch.setattr(line_inference, "evaluate", lambda *args: dict(
        fieldScoreValid=True, modelVerdict="NG", wouldPass=False, score=.99, policy={"fieldConfig":cfg},
        verdict="불합격", reasons=["NG"]))
    with ledger.connection(store.v2_dir(project)) as db:
        seed_catches(db, cfg, 96)
    auth = {"Authorization": "Bearer " + api.post(path+"/inference-keys", headers=admin, json={"name": "검사 라인"}).json()["key"]}
    for digest_reused, group, data in ((True, "new", image), (False, "second", png(90))):
        api.cookies.clear()
        response = api.post(path+"/models/model/infer", params={"partId": group}, headers=auth,
                            files={"file":("line.png", data, "image/png")})
        assert response.status_code == 200, response.text
        record = response.json()
        assert record["verdict"] == "재검" and record["reasons"] == ["reject_sample"]
        assert record["fieldAssignment"]["stream"] == "rejected" and record["fieldAssignment"]["sampled"]
        assert record["fieldAssignment"]["excluded"] == digest_reused
        admin = login(api, "admin")
        pending = next(row for row in api.get(path+"/review").json()["items"] if row["kind"]=="line")
        assert api.get(pending["originalUrl"]).headers["content-type"] == "image/png"
        confirm_url = path+"/line-decisions/"+record["decisionId"]+"/confirmation"
        assert api.put(confirm_url, headers=admin, json={"revision":0, "verdict":"NG"}).status_code == 200
        assert api.put(confirm_url, headers=admin, json={"revision":0, "verdict":"OK"}).status_code == 409
    directory = store.v2_dir(project)
    with ledger.connection(directory) as db:
        assert evidence.read(db, cfg["key"])["caught"] == 97
        notice = json.loads(db.execute("select body from mes.field_notices").fetchone()[0])
        assert notice["type"] == "field_gate_opened"
        assert notice["lineDecisionId"] == record["decisionId"]
        assert notice["runId"] is None and notice["rowId"] is None
    result = subprocess.run([sys.executable, "scripts/rebuild/recompute_field_evidence.py", str(directory)],
                            capture_output=True, text=True, timeout=60)
    assert result.returncode == 0 and "0 mismatches" in result.stdout, result.stderr


from backend.tests.test_team_server import team


def test_older_anomaly_cutoff_accepts_prospective_evidence():
    from backend.api.v2 import anomaly
    # This recipe had no calibration defects but a genuine held-out defect.
    rows = [dict(photoId=str(i), split="val", label="good", score=v) for i,v in enumerate((.1,.2,.3))]
    rows.append(dict(photoId="bad", split="test", label="defect", score=.9))
    original = anomaly.assessment(rows, {}, "model", .1)
    facts = anomaly.assessment(rows, {}, "model", .1, field_gate=True)
    assert facts["passThreshold"] == original["passThreshold"]
    cfg = evidence.configuration("model", facts, {})
    assert cfg["validationDefects"] == 1 and cfg["validationMisses"] == 0
    assert evidence.permission(cfg, evidence.empty())["reviewAllNormal"]
    assert not evidence.permission(cfg, dict(evidence.empty(), caught=97))["reviewAllNormal"]


def test_dense_pass_uses_prospective_confirmations_and_localization(tmp_path, field_dir, monkeypatch):
    from backend.api.v2 import localization_gate
    from backend.engine.training_recipes import YOLOX_TINY_SHA256
    import json
    project = {"project_dir": str(tmp_path), "models_dir":str(tmp_path), "task": "detection"}
    folder = tmp_path / "m"
    folder.mkdir()
    metadata = folder / "model_meta.json"
    metadata.write_text(json.dumps(dict(classes=["defect"], recipe="yolox_tiny", pretrained=True, initialWeightsSha256=YOLOX_TINY_SHA256)), encoding="utf-8")
    # The gate takes the evaluation now, not the counts alone: it asks of it whether the model may inspect (R289).
    good = dict(perClass={"defect": {"found": 90, "missed": 10}})
    monkeypatch.setattr(evidence, "excluded_inputs", lambda *args: (set(), set(), True))
    initial = localization_gate.policy(project, "m", {"photoLabels": []}, good)
    assert initial["reviewAllNormal"] and initial["independentDefects"] == 0
    cfg = initial["fieldConfig"]
    assert cfg["dense"]
    with ledger.connection(field_dir) as db:
        for i in range(59):
            confirm(db, inspect(db, evidence.configuration("m", dict(
                threshold=.6, missRateUpper95=None, independentDefects=0,
                independentMisses=0, reason="miss_bound_exceeded"), {}), f"{i:03}", group=f"group-{i}"), "NG")
    assert localization_gate.policy(project, "m", {"photoLabels": []}, good)["reviewAllNormal"]
    with ledger.connection(field_dir) as db:
        seed_catches(db, cfg, 97)
    assert not localization_gate.policy(project, "m", {"photoLabels": []}, good)["reviewAllNormal"]
    assert localization_gate.policy(project, "m", {"photoLabels": [], "review_threshold": .8}, good)["reviewAllNormal"]
    bad = localization_gate.policy(project, "m", {"photoLabels": []}, dict(perClass={"defect": {"found": 1, "missed": 9}}))
    assert bad["reviewAllNormal"] and bad["reason"] == "insufficient_localization"
    metadata.write_text(json.dumps(dict(classes=["defect"], recipe="yolox_tiny", pretrained=False)), encoding="utf-8")
    scratch = localization_gate.policy(project, "m", {"photoLabels": []}, good)
    assert scratch["reviewAllNormal"] and scratch["reason"] == "scratch_initialization"
    record = dict(enabled=True, reason="scratch_initialization", threshold=.6, modelId="m",
                  independentDefects=59, independentMisses=0, missRateTarget=.05)
    # A manager release cannot invent a miss bound the model never recorded.
    assert localization_gate.policy(project, "m", {"photoLabels": [], "autoOkOverride":record}, good)["reviewAllNormal"]
    assert localization_gate.policy(project, "m", {"photoLabels": [], "autoOkOverride":record}, {})["reviewAllNormal"]


def test_a_rotated_detector_is_held_for_its_kind_and_a_scratch_model_for_its_missing_file(tmp_path, monkeypatch):
    import json
    from backend.api.v2 import designation, localization_gate, store
    from backend.engine import rfdetr_fit

    monkeypatch.setattr(store, "v2_dir", lambda project: tmp_path)
    monkeypatch.setattr(evidence, "excluded_inputs", lambda *args: (set(), set(), True))
    project = {"project_dir": str(tmp_path), "models_dir": str(tmp_path), "task": "detection"}
    good = dict(perClass={"defect": {"found": 90, "missed": 10}}, defectivePhotos=100, photosWithMatchedDefect=90)
    rotated = rfdetr_fit.record(dict(classes=["part"], advanced={}), 300)
    assert rotated["pretrained"] and rotated["initialWeightsSha256"]
    for name, meta, reason in (("rotated", rotated, "rotated_pass_not_offered"),
                               ("scratch", dict(classes=["defect"], recipe="yolox_tiny", pretrained=False), "scratch_initialization"),
                               ("turned", dict(classes=["defect"], recipe="oriented_yolox_tiny", pretrained=False), "scratch_initialization")):
        (tmp_path / name).mkdir()
        (tmp_path / name / "model_meta.json").write_text(json.dumps(meta), encoding="utf-8")
        facts = localization_gate.policy(project, name, {"photoLabels": []}, good)
        assert facts["reviewAllNormal"] and facts["reason"] == reason
        # Evidence that opens another detector does not open this one, and neither does an exception.
        with ledger.connection(tmp_path) as db:
            seed_catches(db, facts["fieldConfig"], 97)
        released = dict(autoOkOverride=dict(enabled=True, reason=reason, threshold=.6, modelId=name))
        for state in ({}, released):
            again = localization_gate.policy(project, name, dict(state, photoLabels=[]), good)
            assert again["reviewAllNormal"] and again["reason"] == reason
        moved = designation.describe_field_policy(again, dict(rule="held", regionHold="inspection_region_changed"))
        assert moved["reason"] == reason


def test_dense_empty_predictions_are_valid_field_observations():
    for task, key in (("detection", "boxes"), ("segmentation", "regions")):
        assert evidence.score_valid({key: []}, {"task": task})
        assert not evidence.score_valid({key: [], "processingError": "failed"}, {"task": task})
        assert not evidence.score_valid({key: [{"confidence": None}]}, {"task": task})


def test_sequential_bound_and_pending_sample_timeout(tmp_path, monkeypatch):
    cfg = config(n=1000, onlyGoodCalibration=True)
    assert evidence.permission(cfg, evidence.empty())["additionalZeroMissDefectsNeeded"] == 97
    with ledger.connection(tmp_path) as db:
        seed_catches(db, cfg, 97)
        clock = [1_000_000.]
        monkeypatch.setattr(evidence.time, "time", lambda: clock[0])
        sample = inspect(db, cfg, "a")
        assert sample["fieldAssignment"]["stream"] == "audit"
        clock[0] += 86400
        for ident in ("b", "c"):
            row = inspect(db, dict(cfg, mode="pass_while_unverified", pendingHours=168), ident, passed=True)
            assert row["fieldAssignment"]["suspended"] and not row["fieldAssignment"]["automaticPass"]
        confirm(db, sample, "OK")
        assert not evidence.permission(cfg, evidence.read(db, cfg["key"]))["reviewAllNormal"]
        assert evidence.read(db, cfg["key"]) == evidence.summarize(evidence.assignments(db, cfg["key"]))

def test_tighter_target_refreshes_stored_policy_and_preserves_passes(tmp_path, field_dir):
    project = {"project_dir": tmp_path}
    cfg = config(n=0)
    with ledger.connection(field_dir) as db:
        seed_catches(db, cfg, 97)
        row = inspect(db, dict(cfg, percent=0), "old", passed=True)
        assert row["fieldAssignment"]["automaticPass"]
    assert evidence.change_target(project, {"missRateTarget": .02}) == ["old"]
    with ledger.connection(field_dir) as db:
        recorded = json.loads(db.execute("select gate from mes.field_policy").fetchone()[0])
        tightened = evidence.current_controls(cfg, {"missRateTarget": .02}, stream="run")
        assert recorded == evidence.permission(tightened, evidence.summarize(evidence.assignments(db, cfg["key"])))
        assert inspect(db, tightened, "remaining", passed=True)["fieldAssignment"]["suspended"]


def test_retraining_excludes_aliases_of_reused_evidence(tmp_path, field_dir, monkeypatch):
    from backend.api.v2 import model_manifests
    project = {"project_dir": tmp_path}
    cfg = config(n=0)
    with ledger.connection(field_dir) as db:
        confirm(db, inspect(db, cfg, "1", digest="a"*64, group="part-one"), "NG")
        confirm(db, inspect(db, cfg, "2", digest="b"*64, group="part-one"), "NG")
    photos = {"train": {"sha256": "a"*64}}
    prior = evidence.prior_field_inputs(project, photos.values())
    monkeypatch.setattr(model_manifests, "model_state", lambda *args: dict(photos=photos, priorFieldEvidence=prior))
    hashes, groups, known = evidence.excluded_inputs(project, "retrained")
    assert known and hashes == {"a"*64, "b"*64} and groups == {"part-one"}
    assert prior[0]["key"] == cfg["key"]
    photos["calibration"] = {}
    assert not evidence.excluded_inputs(project, "retrained")[2]


def test_line_request_keys_do_not_define_parts(tmp_path):
    from datetime import datetime, timezone
    cfg = config(n=0)
    with ledger.connection(tmp_path) as db:
        for i, visual in enumerate(("0000", "0001")):
            digest = str(i)
            assignment = evidence.assign(db, cfg, digest, "request-" + digest, "line", visual,
                                         False, False, approximate=True)
            item = dict(decisionId=digest, time=datetime.now(timezone.utc).isoformat(), modelId="m",
                        fieldAssignment=assignment, photoHash=digest, overrideHistory=[])
            ledger.save(db, item)
            confirm(db, item, "NG")
        totals = evidence.read(db, cfg["key"])
        assert totals["caught"] == 1 and totals["approximateUnits"]


def test_human_pass_after_automatic_reject_removes_caught_defect(tmp_path):
    cfg = config()
    with ledger.connection(tmp_path) as db:
        row = inspect(db, cfg, "part", group="part", score=.95)
        row.update(modelVerdict="NG", verdict="불합격")
        confirm(db, row, "NG")
        assert evidence.read(db, cfg["key"])["caught"] == 1
        confirm(db, row, "OK")
        totals = evidence.read(db, cfg["key"])
        assert totals["caught"] == totals["missed"] == 0


def test_area_or_threshold_change_does_not_reset_stops(tmp_path, monkeypatch):
    state = dict(inspectionRegion=dict(include=[], outside="review", revision=2))
    unrelated = config("other")
    with ledger.connection(tmp_path) as db:
        start = opened(db)
        other = opened(db, state, prefix="~", threshold=.9)
        clock = [1_000_000.]
        monkeypatch.setattr(evidence.time, "time", lambda: clock[0])

        def gate(cfg):
            return evidence.permission(cfg, evidence.read(db, cfg["key"]))

        row = inspect(db, start, "1", passed=True)
        assert row["fieldAssignment"]["stream"] == "audit"
        assert not gate(other)["reviewAllNormal"]
        clock[0] -= evidence.CLOCK_SLACK
        assert not gate(other)["reviewAllNormal"]
        clock[0] -= 1
        assert gate(other)["reason"] == "overdue_audit" and gate(other)["reviewAllNormal"]
        assert evidence.stop_notice(db, "m", .05, "overdue_audit")["rowId"] == row["rowId"]
        assert gate(unrelated)["reason"] != "overdue_audit"
        clock[0] += evidence.CLOCK_SLACK + 1
        assert not gate(other)["reviewAllNormal"]
        clock[0] += 86400
        assert gate(other)["reason"] == "overdue_audit"
        assert evidence.stop_notice(db, "m", .05, "overdue_audit")["rowId"] == row["rowId"]
        assert gate(other)["reviewAllNormal"]
        assert gate(unrelated)["reason"] != "overdue_audit"
        confirm(db, row, "OK")
        assert not gate(other)["reviewAllNormal"]
        confirm(db, row, None)
        assert gate(other)["reason"] == "overdue_audit"
        confirm(db, row, "NG")
        assert gate(other)["reason"] == "confirmed_pass_miss"
        assert evidence.stop_notice(db, "m", .05, "confirmed_pass_miss")["decisionId"] == row["decisionId"]
        assert gate(other)["reviewAllNormal"] and not gate(other)["autoOkOverride"]
        assert gate(unrelated)["reason"] != "confirmed_pass_miss"
        # The miss weighs on this rule's own bound too: it would have passed the photo as well.
        assert (gate(other)["independentMisses"], gate(other)["independentDefects"]) == (1, 98)
        legacy = dict(other, managerException=None, override=dict(enabled=True, modelId="m",
            threshold=.9, reason="miss_bound_exceeded", independentDefects=0,
            independentMisses=0, missRateTarget=.05))
        assert gate(legacy)["reviewAllNormal"]
        # (Rows are ordered by their time, which these helpers set to the id: this one must sort after the catches.)
        assert inspect(db, other, "~~2", passed=True)["fieldAssignment"]["suspended"]
        confirm(db, row, "OK")
        assert not gate(other)["reviewAllNormal"]
        # An earlier release record neither opens nor closes anything: the gate is what its evidence says.
        assert not gate(legacy)["reviewAllNormal"]
        assert evidence.read(db, other["key"]) == evidence.summarize(evidence.assignments(db, other["key"]))


def test_unsampled_miss_stops_even_a_previously_verified_model(tmp_path):
    cfg = config()
    with ledger.connection(tmp_path) as db:
        seed_catches(db, cfg, 150)
        out = inspect(db, dict(cfg, percent=0), "x", passed=True)
        assert out["fieldAssignment"]["automaticPass"]
        confirm(db, out, "NG")
        data = evidence.read(db, cfg["key"])
        assert data["observedPassMiss"] and data["missed"] == 1   # every miss is in the bound, sampled or not
        gate = evidence.permission(cfg, data)
        assert gate["reviewAllNormal"] and not gate["verified"]
        assert gate["reason"] == "unmeasured_pass_miss"
        from backend.api.v2.home_summary import miss_source
        assert miss_source(db, out) == "automatic"
        assert evidence.stop_notice(db, "m", .05, "unmeasured_pass_miss")["rowId"] == out["rowId"]
        confirm(db, out, "OK")
        assert not evidence.stop_notice(db, "m", .05, "unmeasured_pass_miss")
        assert evidence.permission(cfg, evidence.read(db, cfg["key"]))["verified"]


def test_reapproval_cannot_override_legacy_miss_or_overdue_sample(tmp_path, field_dir, monkeypatch):
    import pytest
    from backend.api.v2.errors import ApiV2Error

    project = {"project_dir": tmp_path}
    with ledger.connection(field_dir) as db:
        cfg = opened(db)
        item = inspect(db, cfg, "original", passed=True)
        confirm(db, item, "NG")
        # simulate an earlier release that did not persist a separate stop or send a notice
        db.execute("delete from mes.field_notices")
        db.execute("update mes.field_summary set body=json_remove(body,'$.unmeasuredPassMiss')")
    with pytest.raises(ApiV2Error) as error:
        evidence.check_release(project, "m", {})
    assert error.value.status == 409 and error.value.code == "limitation_changed"
    evidence.check_release(project, "replacement", {})
    with ledger.connection(field_dir) as db:
        assert evidence.stop_notice(db, "m", .05, "confirmed_pass_miss")["rowId"] == item["rowId"]
        confirm(db, item, "OK")
    evidence.check_release(project, "m", {})
    with ledger.connection(field_dir) as db:
        confirm(db, item, None)
    monkeypatch.setattr(evidence.time, "time", lambda: item["fieldAssignment"]["auditDeadline"] + 1)
    with pytest.raises(ApiV2Error, match="기한"):
        evidence.check_release(project, "m", {})


def test_redesignation_keeps_stop_visible_and_reviews_new_arrivals(tmp_path):
    # A new confirmation period must not hide the miss in the previous rule.
    with ledger.connection(tmp_path) as db:
        start = dict(opened(db), percent=0)
        previous = inspect(db, start, "previous", passed=True)
        assert previous["fieldAssignment"]["automaticPass"]
        confirm(db, previous, "NG")
        current = dict(start, reentryAt=evidence.time.time())
        gate = evidence.permission(current, evidence.read(db, current["key"]))
        assert gate["reason"] == "unmeasured_pass_miss"
        assert gate["reviewAllNormal"] and not gate["autoOkOverride"]
        assert gate["reentryEvidence"]["caught"] == 0
        fresh = inspect(db, current, "fresh", passed=True)["fieldAssignment"]
        assert fresh["receivedAt"] >= current["reentryAt"]
        assert fresh["reason"] == "unmeasured_pass_miss"
        assert fresh["stream"] == "held" and not fresh["automaticPass"]
        assert evidence.requires_new_review(fresh)
        assert evidence.route("OK", fresh)["verdict"] == "REVIEW"
        confirm(db, previous, "OK")
        gate = evidence.permission(current, evidence.read(db, current["key"]))
        assert gate["reason"] == evidence.REENTRY_REASON
        assert gate["reviewAllNormal"] and not gate["autoOkOverride"]


def test_redesignation_never_masks_a_stop_from_another_cutoff():
    current = dict(config(), reentryAt=100)
    old = evidence.empty() | dict(observedPassMiss=True, missed=1, auditMissed=1)
    field = evidence.empty() | dict(_otherStops=[old])
    gate = evidence.permission(current, field, at=101)
    assert gate["reason"] == "confirmed_pass_miss"
    assert gate["closedAgainReason"] == "confirmed_pass_miss"
    assert gate["reviewAllNormal"] and not gate["autoOkOverride"]
    old["pendingDeadline"] = 102
    assert evidence.permission(current, field, at=102)["reason"] == "overdue_audit"
    old.update(pendingDeadline=None, observedPassMiss=False)
    assert evidence.permission(current, field, at=103)["reason"] == evidence.REENTRY_REASON

def test_repeated_pending_photos_do_not_recount_the_whole_inspection(tmp_path, monkeypatch):
    """Neither a second view nor a similarity bridge is a favorable observation."""
    cfg = config()
    with ledger.connection(tmp_path) as db:
        original = evidence._recount
        recounts = []

        whole = evidence._count_again

        def recount(*args):
            recounts.append(args[1])
            return whole(*args)

        monkeypatch.setattr(evidence, "_count_again", recount)

        def add(i, visual, *, rejected=False):
            ident = f"photo-{i:04d}"
            assignment = evidence.assign(db, cfg, ident, None, "run", visual, False,
                                         not rejected, rejected=rejected)
            row = dict(decisionId=ident, time=ident, modelId="m", photoHash=ident,
                       overrideHistory=[], fieldAssignment=assignment, runId="run", rowId=ident)
            ledger.save(db, row)
            assert evidence.read(db, cfg["key"]) == original(db, cfg["key"], cfg.get("reentryAt"))
            return row

        first = add(0, "0000")
        other = add(1, "00ff")
        assert other["fieldAssignment"]["newBundle"] and recounts == [cfg["key"]]   # the first photo of the rule
        recounts.clear()
        # A group takes at most BUNDLE_PHOTO_CAP photos (the real cap is on): these views fill the first one.
        for i in range(2, evidence.BUNDLE_PHOTO_CAP + 1):
            view = add(i, "000f", rejected=i % 2 == 0)
            a = view["fieldAssignment"]
            assert a["bundle"] == first["fieldAssignment"]["bundle"]
            assert a["linkedBundles"] == [other["fieldAssignment"]["bundle"]]
            assert a["stream"] == ("held" if i % 2 else "rejected")
        assert not recounts
        assert evidence.read(db, cfg["key"])["approximateUnits"]
        confirm(db, other, "NG")
        assert not recounts and evidence.read(db, cfg["key"])["missed"] == 1   # nor does a decision (R117)
        # The first photo that ties this bundle to the full one changes the count, whoever answers it (``add`` compares it with
        # the count of all records). The later photos of the bundle tie nothing new.
        tie = add(26, "000f", rejected=True)["fieldAssignment"]
        assert (tie["bundle"], tie["linkedBundles"]) == (other["fieldAssignment"]["bundle"], [first["fieldAssignment"]["bundle"]])
        assert add(27, "000f", rejected=True)["fieldAssignment"]["bundle"] == tie["bundle"]
        add(28, "000f")
        confirm(db, other, None)
        add(29, "000f")
        assert not recounts
        cfg["reentryAt"] = other["fieldAssignment"]["assignedAt"]
        add(30, "000f", rejected=True)
        assert evidence.read(db, cfg["key"])["reentryEvidence"]["since"] == cfg["reentryAt"]
        assert not recounts  # the first receipt of each unit also answers for the new date


def test_matching_keeps_exact_then_visual_priority_and_scope_after_index_upgrade(tmp_path):
    cfg = config()
    with ledger.connection(tmp_path) as db:
        first = inspect(db, cfg, "a", visual="0000")["fieldAssignment"]
        second = inspect(db, cfg, "b", group="part", visual="0000")["fieldAssignment"]
        third = inspect(db, cfg, "c", visual="ffff")["fieldAssignment"]
        assert first["bundle"] != second["bundle"] != third["bundle"]
        for name in ("field_candidates", "field_opened", "field_requires_replay"):
            db.execute("drop index if exists mes." + name)
    with ledger.connection(tmp_path) as db:
        exact = evidence.assign(db, cfg, "c", "part", "run", "0000", False, True, approximate=True)
        assert exact["bundle"] == second["bundle"]
        assert exact["linkedBundles"] == sorted([first["bundle"], third["bundle"]])
        # A committed digest wins over a visually similar earlier photograph.
        match = evidence.assign(db, cfg, "c", None, "run", "0000", False, True)
        assert match["bundle"] == third["bundle"] and match["linkedBundles"] == [first["bundle"]]
        foreign = evidence.assign(db, cfg, "different", None, "second-run", "0000", False, True)
        assert foreign["newBundle"] and not foreign["linkedBundles"]
        assert evidence.assign(db, cfg, "unique", None, "run", "001f", False, True)["newBundle"]
        assert evidence.assign(db, cfg, "a", None, "run", "ffff", True, True)["excluded"]
        excluded = inspect(db, cfg, "d", visual="0000", excluded=True)
        assert excluded["fieldAssignment"]["bundle"] == first["bundle"]
        confirm(db, excluded, "NG")
        assert evidence.read(db, cfg["key"]) == evidence.summarize(evidence.assignments(db, cfg["key"]))


def test_reject_during_hold_cannot_silently_reuse_older_evidence_after_redesignation(tmp_path):
    cfg = config()
    with ledger.connection(tmp_path) as db:
        inspect(db, cfg, "a", group="before")
        cfg = dict(cfg, reentryAt=evidence.time.time())
        fresh = inspect(db, cfg, "b", group="after")
        confirm(db, fresh, "NG")
        assert evidence.read(db, cfg["key"])["reentryEvidence"]["caught"] == 1
        linked = evidence.assign(db, cfg, "a", "after", "run", None, False, False, rejected=True)
        assert linked["stream"] == "rejected" and linked["linkedBundles"]
        ledger.save(db, dict(decisionId="c", time="c", modelId="m", photoHash="a",
                             overrideHistory=[], fieldAssignment=linked, runId="run", rowId="c"))
        totals = evidence.read(db, cfg["key"])
        assert totals["reentryEvidence"]["caught"] == 0
        assert totals == evidence._recount(db, cfg["key"], cfg["reentryAt"])

def test_new_folder_does_not_scan_unreviewed_photos_in_the_previous_one(tmp_path):
    """Compare SQLite work, not wall time or the wording of a specific query plan."""
    from backend.api.v2 import calibration
    cfg = config()
    with ledger.connection(tmp_path) as db:
        def instructions():
            ticks = 0

            def count():
                nonlocal ticks
                ticks += 1
                return 0

            db.set_progress_handler(count, 100)
            try:
                fresh = evidence.assign(db, cfg, "new", None, "new-run", "0000", False, True)
                assert fresh["newBundle"] and fresh["stream"] == "held"
                assert calibration.sampled_rejects(db, "m", 0) == (0, 0)
            finally:
                db.set_progress_handler(None, 0)
            return ticks

        inspect(db, cfg, "old", visual="0000")
        baseline = instructions()
        for i in range(250):
            inspect(db, cfg, f"old-{i:03}")
        # Allow several thousand extra VM steps for a different B-tree depth or
        # SQLite release. Even one full-table JSON scan is well beyond this.
        assert instructions() <= baseline + 20


def _reject(db, cfg, ident, *, group=None, digest=None):
    """A photo the model rejects by its own rule while automatic pass is held."""
    assignment = evidence.assign(db, cfg, digest or ident, group, "run", None, False, False, rejected=True)
    assert assignment["stream"] == evidence.REJECTED_STREAM
    number, = db.execute("select count(*)+1 from mes.decisions").fetchone()
    item = dict(decisionId=ident, time=ident, modelId="m", reasons=[], verdict="불합격", photoHash=digest or ident,
                overrideHistory=[], fieldAssignment=assignment, runId="run", rowId=number)
    ledger.save(db, item)
    return item


def test_a_reject_nobody_answered_still_ties_the_parts_it_links(tmp_path):
    """One part photographed three times: the third photo has the number of the first and the bytes of the second. The
    links come from all photos; only then is it decided whose answer counts."""
    cfg = config()
    with ledger.connection(tmp_path) as db:
        def caught():
            data = evidence.read(db, cfg["key"])
            assert data["caught"] == evidence.summarize(evidence.assignments(db, cfg["key"]))["caught"]
            return data["caught"]

        confirm(db, _reject(db, cfg, "a", group="part-1"), "NG")
        confirm(db, _reject(db, cfg, "b", digest="same-bytes"), "NG")
        assert caught() == 2                      # nothing ties them yet
        link = _reject(db, cfg, "c", group="part-1", digest="same-bytes")
        assert caught() == 1                      # without an answer of its own
        confirm(db, link, "NG")
        assert caught() == 1
        confirm(db, link, None)
        assert caught() == 1


def _held_again(db):
    """Automatic pass was open and is held again: one of the catches turned out to be a good part."""
    cfg = opened(db)
    row = json.loads(db.execute("select body from mes.decisions order by at limit 1").fetchone()[0])
    confirm(db, row, "OK")
    cfg = dict(cfg, percent=0)
    gate = evidence.permission(cfg, evidence.read(db, cfg["key"]))
    assert gate["reviewAllNormal"]
    candidate = inspect(db, cfg, "a", group="part-a", passed=True)
    a = candidate["fieldAssignment"]
    assert (a["stream"], a["automaticPass"]) == ("unsampled", False)   # it goes to a person, outside the sample
    return cfg, candidate


def test_a_pass_candidate_that_waits_holds_later_catches_whatever_its_sampling_state(tmp_path):
    with ledger.connection(tmp_path) as db:
        cfg, candidate = _held_again(db)
        before = evidence.read(db, cfg["key"])["caught"]
        confirm(db, _reject(db, cfg, "b", group="part-b"), "NG")
        data = evidence.read(db, cfg["key"])
        assert data["caught"] == before and data["waitingForReview"]["decisionId"] == "a"
        assert evidence.permission(cfg, data)["reviewAllNormal"]
        assert evidence._required_photo(candidate["fieldAssignment"], "재검")   # so its photo and its run stay within reach
        confirm(db, candidate, "OK")
        assert evidence.read(db, cfg["key"])["caught"] == before + 1


def _store(db, ident, change, **fields):
    """What damage, or the very first version, left of a stored record."""
    row = json.loads(db.execute("select body from mes.decisions where id=?", (ident,)).fetchone()[0])
    change(row["fieldAssignment"])
    row.update(fields)
    db.execute("update mes.decisions set body=? where id=?", (json.dumps(row), ident))
    field_tally.drop(db, row["fieldAssignment"]["key"])   # written past the count, which keeps what it read of each record
    return row


@pytest.mark.parametrize("change, counted", [
    (lambda a: a.pop("automaticPass"), True),                  # the very first version did not write it
    (lambda a: a.update(automaticPass="yes"), False),
    (lambda a: a.pop("wouldPass"), False),
    (lambda a: a.pop("excluded"), False),
], ids=("no automaticPass", "automaticPass is a text", "no wouldPass", "no excluded"))
def test_a_waiting_candidate_with_a_damaged_assignment_is_kept_and_stops_no_other(tmp_path, change, counted):
    """One damaged record beside sound ones. Nothing raises, the photo stays within reach until a person has decided it, and it
    holds back the catches of the others until then: losing the assignment makes no rule more favorable (J6-4)."""
    with ledger.connection(tmp_path) as db:
        cfg, _ = _held_again(db)
        confirm(db, json.loads(db.execute("select body from mes.decisions where id='a'").fetchone()[0]), "OK")
        before = evidence.read(db, cfg["key"])["caught"]
        inspect(db, cfg, "b", group="part-b", passed=True)
        row = _store(db, "b", change, verdict="재검", runId="other", decisionId="other-1")
        db.execute("update mes.decisions set id='other-1' where id='b'")
        assert bool(evidence.assigned(row)) is counted
        assert evidence.pending_run_review(db, "other", {})
        confirm(db, _reject(db, cfg, "c", group="part-c"), "NG")
        data = evidence.read(db, cfg["key"])
        assert data == evidence._recount(db, cfg["key"], None)
        assert data["caught"] == before
        assert (data.get("waitingForReview") or {}).get("decisionId") == "other-1"
        db.execute("update mes.decisions set body=json_set(body,'$.verdict','합격') where id='other-1'")
        # A sound pass that nobody was asked about waits for nobody; one that cannot be read is held (``legible``).
        assert evidence.pending_run_review(db, "other", {}) is not counted


@pytest.mark.parametrize("damaged", [7, "[", {"a": 1}])
def test_the_links_of_a_damaged_photo_are_not_taken_for_counted_ones(tmp_path, damaged):
    """An unanswered reject ties two parts. Another photo of its bundle has something else in the place of its links."""
    cfg = config()
    with ledger.connection(tmp_path) as db:
        def caught():
            return evidence.read(db, cfg["key"])["caught"]

        confirm(db, _reject(db, cfg, "a", group="part-1"), "NG")
        confirm(db, _reject(db, cfg, "b", digest="same-bytes"), "NG")
        _reject(db, cfg, "c", group="part-1")
        _store(db, "c", lambda a: a.update(linkedBundles=damaged))
        assert caught() == 2
        link = _reject(db, cfg, "d", group="part-1", digest="same-bytes")
        assert link["fieldAssignment"]["linkedBundles"] and caught() == 1


def test_a_held_pass_candidate_confirmed_as_a_defect_is_a_miss_whatever_its_sampling_state(tmp_path):
    with ledger.connection(tmp_path) as db:
        cfg, candidate = _held_again(db)
        confirm(db, candidate, "NG")
        data = evidence.read(db, cfg["key"])
        assert data["missed"] == 1 and data["unsampledDefects"] == 1
        assert not data["observedPassMiss"]   # nobody was given a pass for it


def test_an_automatic_pass_does_not_wait_for_anybody(tmp_path):
    """Only what a person still has to look at holds back a catch; the open stream does not."""
    with ledger.connection(tmp_path) as db:
        cfg = dict(opened(db), percent=0)
        assert inspect(db, cfg, "a", group="part-a", passed=True)["fieldAssignment"]["automaticPass"]
        before = evidence.read(db, cfg["key"])["caught"]
        row = inspect(db, dict(cfg, percent=100), "b", group="part-b")
        assert row["fieldAssignment"]["stream"] == "audit"
        confirm(db, row, "NG")
        assert evidence.read(db, cfg["key"])["caught"] == before + 1


@pytest.mark.parametrize("opened", [False, True])
@pytest.mark.parametrize("kind", ["field_gate_opened", "field_gate_closed", "field_pass_miss"])
def test_a_notice_never_lowers_the_measured_misses(monkeypatch, opened, kind):
    """Whatever a release closes, and however the gate stood: what was counted stays as it was counted."""
    from backend import release_gate
    monkeypatch.setattr(release_gate, "AUTOMATIC_PASS", opened)
    for closed in (True, False):
        for reason in (None, "field_miss", "miss_bound_exceeded"):
            measured = dict(independentMisses=2, independentDefects=60, missRateUpper95=.1)
            gate = dict(measured, reviewAllNormal=closed, verified=not closed, reason=reason)
            told = evidence.notice_now(dict(type=kind, gate=gate, previousGate=dict(gate, independentMisses=1), message="m"))
            assert {key: told["gate"][key] for key in measured} == measured, (closed, reason)
            assert told["previousGate"]["independentMisses"] == 1
            assert opened or told["gate"]["reviewAllNormal"] is True
