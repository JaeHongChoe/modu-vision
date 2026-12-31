"""Cross-check one fact at several read boundaries. Only an observed mismatch may xfail."""
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from backend.api.v2 import (
    decision_records, designation, field_evidence, inspection, pass_progress,
    report_tables, review_counts, routing_forecast, store,
)
from backend.tests.test_api_v2 import server  # noqa: F401
from backend.tests.test_carried_decisions import ledger, run_id, trends
from backend.tests.test_crosscheck_paths import today, two_people  # noqa: F401
from backend.tests.test_crosscheck_review_guard_2026_12_20 import assign, records
from backend.tests.test_crosscheck_verdict import (
    allow_exception, decide, disagree, goodbad, held_pass, model_pass, stand_in,
    stored_evaluation_pass, terminal, upload,  # noqa: F401
)
from backend.tests.test_pass_progress import MET, NOW, config, gate_of, record
from backend.tests.test_team_server import login, team  # noqa: F401
from backend.tests.test_verdict_settlement_2026_12_20 import settle


class CountMismatch(AssertionError):
    pass


def finding(reason):
    return pytest.mark.xfail(reason=reason, strict=True, raises=CountMismatch)


def compare(actual, expected):
    if actual != expected:
        raise CountMismatch(f"{actual!r} != {expected!r}")


def report(app, project, run):
    root = inspection.home(project) / run_id(run)
    return report_tables.make_inspection(SimpleNamespace(app=app), project, root, datetime.now(timezone.utc))


def waiting(info):
    return info["확인 대기"] if "확인 대기" in info else info["재검 대기"]


@pytest.fixture
def one(server, monkeypatch):
    app, api = server
    _, base, project = goodbad(app, api, "집계 대조")
    stand_in(monkeypatch, held_pass)
    run = upload(api, base, ["a.png"])
    summary = terminal(api, run)
    assert summary["reviewCount"] == 1
    return app, api, project, base, run, summary


@pytest.mark.parametrize("when", ["drawn", "raised"])
@pytest.mark.parametrize("surface", ["run", "filter", "today", "trend", "csv", "report", "ledger"])
def test_pending_pass(one, when, surface):
    app, api, project, base, run, summary = one
    settings = base + "/review/settings"
    api.put(settings, json={"secondCheckPercent": 100 if when == "drawn" else 0}).raise_for_status()
    decide(api, run, summary, 1, "OK", 0).raise_for_status()
    if when == "raised":
        assert trends(api, base)["passed"] == 1
        api.put(settings, json={"secondCheckPercent": 100}).raise_for_status()
    status = api.get(run).raise_for_status().json()
    assert status["secondChecks"]["pending"] == 1
    if surface == "run":
        compare((status["counts"], status["reviewCount"]), ({"REVIEW": 1}, 1))
    elif surface == "filter":
        compare(api.get(run + "/photos?current=true&verdict=OK").raise_for_status().json()["total"], 0)
    elif surface == "today":
        compare(today(api, base), dict(inspected=1, passed=0, failed=0, waiting=1))
    elif surface == "trend":
        counts = trends(api, base)
        compare((counts["passed"], counts["pending"], counts["yieldRate"]), (0, 1, None))
    elif surface == "csv":
        row, = records(api.get(run + "/results.csv"))
        assert row["두 사람 확인"] == "대기"
        compare(row["현재 판정"], "재검")
    elif surface == "report":
        tables = report(app, project, run)
        info = dict(tables[0].rows)
        assert "대기 1장" in info["현재 판정의 두 사람 확인"]
        compare(waiting(info), 1)
    else:
        compare(ledger(api, base)[run_id(run) + "-1"]["verdict"], "재검")


@pytest.mark.parametrize("first", ["OK", "NG"])
def test_blind_repeat(team, monkeypatch, first):
    app, api = team
    api.headers.update(login(api, "admin"))
    _, base, _ = goodbad(app.state.core, api, "같은 사진 독립 확인")
    assign(app, api, base)
    stand_in(monkeypatch, held_pass)
    api.put(base + "/review/settings", json={"secondCheckPercent": 100}).raise_for_status()
    run = upload(api, base, ["a.png"])
    decide(api, run, terminal(api, run), 1, first, 0).raise_for_status()
    repeat = upload(api, base, ["a.png"])
    terminal(api, repeat)
    api.headers.update(login(api, "member"))
    original = api.get(run).raise_for_status().json()
    # Ruling of 2026-12-23: the current verdict and every count are the same for every reader. A reject is a reject.
    # How many wait for a second person is told to those who direct the work, not to the one who judges (ruling of
    # the same day: the count would tell that somebody has decided already).
    assert original["counts"] == {"REVIEW" if first == "OK" else "NG": 1} and "secondChecks" not in original
    api.headers.update(login(api, "admin"))
    assert api.get(run).raise_for_status().json()["secondChecks"]["pending"] == 1
    # Nothing is repeated of a decision that waits for its second person: that photo is asked anew, for every reader.
    for who in ("member", "admin"):
        api.headers.update(login(api, who))
        assert api.get(repeat).raise_for_status().json()["counts"] == {"REVIEW": 1}


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("surface", ["sent", "unseen"])
def test_withdrawn_automatic_pass(server, monkeypatch, surface):
    app, api = server
    _, base, project = goodbad(app, api, "되돌린 판정")
    stand_in(monkeypatch, model_pass)
    allow_exception(api, base)
    run = upload(api, base, ["a.png"])
    summary = terminal(api, run)
    assert summary["counts"] == {"OK": 1} and trends(api, base)["routed"] == 0
    decide(api, run, summary, 1, "NG", 0, override=True).raise_for_status()
    api.delete(run + "/photos/1/decision", params=dict(
        revision=1, policyRevision=summary["policyRevision"])).raise_for_status()
    assert api.get(run).json()["counts"] == {"REVIEW": 1}
    tables = report(app, project, run)
    assert waiting(dict(tables[0].rows)) == 1
    if surface == "sent":
        compare((trends(api, base)["routed"], dict(tables[0].rows)["처음 재검"]), (0, 0))
    else:
        compare(tables.cover.kpis[3].value, "0장")


def test_unprocessed_never_contributes_a_verdict():
    counts = review_counts.inspected([(None, "OK", False), ("REVIEW", "REVIEW", False)])
    compare((counts["unprocessed"], counts["passed"], counts["waiting"], counts["sent"]), (2, 0, 0, 0))


def test_pace_excludes_the_whole_ineligible_part(tmp_path):
    cfg = config()
    with decision_records.connection(tmp_path) as db:
        record(db, cfg, "one", days=3, group="part", excluded=True, verdict="OK")
        record(db, cfg, "two", days=2, group="part")
        gate = field_evidence.summarize(list(field_evidence.assignments(db, cfg["key"])))
        rate, _ = pass_progress.confirmed_parts(db, cfg["key"], 0)
    assert gate["caught"] == 0
    assert rate == gate["caught"]


@pytest.mark.usefixtures("opened_release")
def test_write_between_forecast_and_progress(one, monkeypatch):
    _, _, project, _, _, _ = one
    state = store.read_state(project)
    gate = gate_of(config(state))
    monkeypatch.setattr(routing_forecast, "field_gate", lambda *_: gate)
    monkeypatch.setattr(report_tables, "model_rows", lambda *_: ({}, {}, {}, {}, [], False))
    snapshots = [MET, dict(MET, missed=1)]
    monkeypatch.setattr(designation, "stored_pass_facts", lambda *_: snapshots.pop(0))
    out = review_counts.model_outlook(None, project, "model")
    current = next(row for row in out["progress"]["conditions"] if row["key"] == "stored_missed")
    compare(out["stored"]["missed"], current["has"])


def test_pace_first_day_has_records():
    result = pass_progress.pace(0, .5, 97, True, False)
    assert result["status"] == "not_enough"
    compare(result["windowDays"] > 0 or result.get("hasRecords", False), True)


@pytest.mark.usefixtures("opened_release")
def test_line_wait_agree_and_disagree(two_people):
    api, base, _, send, by, confirm, _, _ = two_people
    for index, vote in enumerate(("OK", "NG")):
        ident = send(str(index), dot=index)["decisionId"]
        confirm(ident, 0, "OK").raise_for_status()
        assert trends(api, base)["pending"] == 1
        by("member")
        confirm(ident, 1, vote).raise_for_status()
        by("admin")
        counts = trends(api, base)
        assert (counts["passed"], counts["pending"], counts["total"]) == (1, index, index + 1)


def test_disagreement_and_settlement(one, monkeypatch):
    _, api, _, base, run, summary = one
    api.put(base + "/review/settings", json={"secondCheckPercent": 100}).raise_for_status()
    with monkeypatch.context() as person:
        person.setattr(inspection, "actor", lambda request: "first")
        decide(api, run, summary, 1, "OK", 0).raise_for_status()
    disagree(api, base, vote="NG")
    assert trends(api, base)["pending"] == 1
    row, = api.get(run + "/photos").json()["items"]
    with monkeypatch.context() as person:
        person.setattr(inspection, "actor", lambda request: "first")
        decide(api, run, summary, 1, "OK", row["decisionRevision"]).raise_for_status()
    # A pass over another person's standing reject is one more disagreement; a manager settles it.
    row, = api.get(run + "/photos").json()["items"]
    assert (trends(api, base)["passed"], trends(api, base)["pending"]) == (0, 1)
    # J5 (fx-verdict-6, 9b39f43d5): with the check on, a settlement is the settling person's one good beside first's.
    # This server has no sign-in, so its own token would settle, which names nobody and is no good; the manager who
    # settles is therefore named, as on a team server.
    with monkeypatch.context() as person:
        person.setattr(inspection, "actor", lambda request: "manager")
        settle(api, run, summary, "OK", row["decisionRevision"]).raise_for_status()
    counts = trends(api, base)
    assert (counts["passed"], counts["pending"]) == (1, 0)


def test_blind_field_miss(team, monkeypatch):
    app, api = team
    api.headers.update(login(api, "admin"))
    _, base, project = goodbad(app.state.core, api, "현장 근거 독립 확인")
    assign(app, api, base)
    stand_in(monkeypatch, held_pass)
    api.put(base + "/review/settings", json={"secondCheckPercent": 100}).raise_for_status()
    # A frozen classifier and a known training cohort. Use the actual evidence and second-check stores.
    facts = dict(threshold=.8, missRateUpper95=None, reason="miss_bound_exceeded")
    cfg = field_evidence.configuration("model", facts, store.read_state(project))
    policy = dict(fieldConfig=cfg, reviewThreshold=.8, normalLabel="OK", automaticPassSuspended=True)
    monkeypatch.setattr(inspection, "run_policy", lambda *_: policy)
    monkeypatch.setattr(field_evidence, "excluded_inputs", lambda *_: (set(), set(), True))
    monkeypatch.setattr(report_tables, "model_rows", lambda *_: ({}, {}, {}, policy, [], False))
    monkeypatch.setattr(routing_forecast, "field_gate", lambda p, m, s: field_evidence.apply(p, m, s, facts))
    run = upload(api, base, ["a.png"])
    summary = terminal(api, run)
    url = base + "/models/model/routing-forecast"
    assert api.get(url).raise_for_status().json()["progress"]["fieldMissed"] == 0
    decide(api, run, summary, 1, "NG", 0).raise_for_status()
    assert api.get(url).raise_for_status().json()["progress"]["fieldMissed"] == 1
    api.headers.update(login(api, "member"))
    # Ruling of 2026-12-23: every number is the same for every reader; only what was said is kept from the second person.
    assert api.get(run).json()["counts"] == {"NG": 1}
    assert api.get(base + "/operation-trends").status_code == 200
    assert api.get(url).raise_for_status().json()["progress"]["fieldMissed"] == 1


def test_blind_archived_summary(team, monkeypatch):
    """C10, and the ruling of 2026-12-23: a deleted inspection gives every reader the counts it gave before."""
    app, api = team
    api.headers.update(login(api, "admin"))
    _, base, _ = goodbad(app.state.core, api, "삭제 기록 독립 확인")
    assign(app, api, base)
    stand_in(monkeypatch, held_pass)
    api.put(base + "/review/settings", json={"secondCheckPercent": 100}).raise_for_status()
    run = upload(api, base, ["a.png"])
    decide(api, run, terminal(api, run), 1, "NG", 0).raise_for_status()
    api.post(run + "/archive").raise_for_status()
    api.headers.update(login(api, "member"))
    assert api.get(run).json()["counts"] == {"NG": 1}
    api.headers.update(login(api, "admin"))
    api.delete(run).raise_for_status()
    api.headers.update(login(api, "member"))
    rows = api.get(base + "/inspections?archive=deleted").raise_for_status().json()["items"]
    assert [row["counts"] for row in rows] == [{"NG": 1}]


def test_restored_undo_preserves_the_waiting_count(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from backend import team_restore
    from backend.main import create_app

    def site(root):
        monkeypatch.setenv("VISION_AI_STUDIO_USER_DATA_DIR", str(root / "state"))
        app = create_app(project_dir=str(root / "projects"))
        return app, TestClient(app, headers={"X-Vision-Token": app.state.api_token})

    root, archive = tmp_path / "original", tmp_path / "backup.tar.gz"
    app, client = site(root)
    with client as api:
        _, base, _ = goodbad(app, api, "복원 집계")
        stand_in(monkeypatch, held_pass)
        run = upload(api, base, ["a.png"])
        summary = terminal(api, run)
        decide(api, run, summary, 1, "OK", 0).raise_for_status()
        api.delete(run + "/photos/1/decision", params=dict(
            revision=1, policyRevision=summary["policyRevision"])).raise_for_status()
        before = trends(api, base)
        assert before["passed"] == 0 and before["pending"] == 1
        team_restore.backup(root, archive)
    restored = tmp_path / "restored"
    team_restore.restore(restored, archive)
    _, client = site(restored)
    with client as api:
        assert api.get(run).raise_for_status().json()["counts"] == {"REVIEW": 1}
        assert trends(api, base) == before


def test_reentry_misses_need_a_denominator(monkeypatch):
    from backend.api.v2 import report_cover

    monkeypatch.setattr(designation, "stored_pass_facts", lambda *_: MET)
    state = {"activeModelId": "m"}
    gate = gate_of(dict(config(state), reentryAt=NOW.timestamp()))
    fresh = gate["reentryEvidence"]
    assert fresh["caught"] == 0 and "놓침 미측정" in report_cover.held_reason(
        field_evidence.REENTRY_REASON, fresh)
    rows, _, _ = pass_progress.conditions({"task": "classification"}, "m", state, {}, gate, True)
    row = next(r for r in rows if r["key"] == "reentry_missed")
    compare((row.get("has"), row["state"]), (None, "unmeasured"))


def test_assistant_keeps_second_check_pending(one):
    from backend.assistant.runtime import Runtime

    _, api, _, base, run, summary = one
    api.put(base + "/review/settings", json={"secondCheckPercent": 100}).raise_for_status()
    decide(api, run, summary, 1, "OK", 0).raise_for_status()
    status = api.get(run).raise_for_status().json()
    assert status["secondChecks"]["pending"] == 1
    fields = ("mode", "state", "processed", "total", "counts", "secondChecks", "reviewCount", "needsReviewCount")
    data = Runtime.compact(Runtime.__new__(Runtime), {}, {k: status[k] for k in fields})
    compare(data["reviewCount"] == 1 or (data.get("secondChecks") or {}).get("pending") == 1, True)


def test_raise_during_read(one, monkeypatch):
    _, api, project, base, run, summary = one
    # Before the write the pass stands and 0% require two people. After it the pass is pending.
    api.put(base + "/review/settings", json={"secondCheckPercent": 0}).raise_for_status()
    decide(api, run, summary, 1, "OK", 0).raise_for_status()
    before = api.get(run).raise_for_status().json()
    assert before["counts"] == {"OK": 1}
    original = inspection.status
    fired = False

    def change(root, **kwargs):
        nonlocal fired
        if not fired:
            fired = True
            api.put(base + "/review/settings", json={"secondCheckPercent": 100}).raise_for_status()
            # As the screen does it: a decision that stands is undone first, then the photo is decided anew.
            api.delete(run + "/photos/1/decision", params=dict(
                revision=1, policyRevision=summary["policyRevision"])).raise_for_status()
            decide(api, run, summary, 1, "NG", 2).raise_for_status()
        return original(root, **kwargs)

    with monkeypatch.context() as during:
        during.setattr(inspection, "status", change)
        reading = api.get(run).raise_for_status().json()
    after = api.get(run).raise_for_status().json()
    assert fired and after["secondChecks"]["pending"] == 1

    def version(r):
        return r["decisionVersion"], r["counts"], r.get("secondChecks")

    compare(version(reading) in (version(before), version(after)), True)


def test_running_and_unreadable(server, monkeypatch):
    from threading import Event

    app, api = server
    _, base, project = goodbad(app, api, "진행 중 집계")
    start, resume = Event(), Event()

    def answer(name):
        if name == "b.png":
            start.set()
            resume.wait(15)
            raise ValueError("invalid image")
        return held_pass(name)

    stand_in(monkeypatch, answer)
    run = upload(api, base, ["a.png", "b.png"])
    try:
        assert start.wait(10)
        status = api.get(run).raise_for_status().json()
        assert (status["total"], status["processed"], status["reviewCount"]) == (2, 1, 1)
        assert trends(api, base)["total"] == len(records(api.get(run + "/results.csv"))) == 1
    finally:
        resume.set()
    status = terminal(api, run)
    assert status["counts"] == {"REVIEW": 2}
    assert trends(api, base)["pending"] == len(records(api.get(run + "/results.csv"))) == 2
    assert waiting(dict(report(app, project, run)[0].rows)) == 2


def test_replaced_photo_does_not_reuse_the_pass(one):
    from backend.tests.test_api_v2 import png

    _, api, _, base, run, summary = one
    decide(api, run, summary, 1, "OK", 0).raise_for_status()
    sent = api.post(base + "/models/model/inspections/upload",
                    files={"files": ("a.png", png(dot=5), "image/png")}).raise_for_status()
    later = base + "/inspections/" + sent.json()["id"]
    assert terminal(api, later)["counts"] == {"REVIEW": 1}
    assert trends(api, base)["passed"] == trends(api, base)["pending"] == 1


@pytest.mark.usefixtures("opened_release")
def test_no_stored_evidence_is_not_zero(one, monkeypatch):
    _, _, project, _, _, _ = one
    monkeypatch.setattr(routing_forecast, "field_gate", lambda *_: {})
    monkeypatch.setattr(report_tables, "model_rows", lambda *_: ({}, {}, {}, {}, [], False))
    monkeypatch.setattr(designation, "stored_pass_facts", lambda *_: None)
    out = review_counts.model_outlook(None, project, "model")
    row = next(r for r in out["progress"]["conditions"] if r["key"] == "stored_missed")
    assert row["state"] == "unmeasured"
    compare((out.get("stored") or {}).get("missed"), None)


def test_pace_uses_the_receipt_boundary(tmp_path):
    from datetime import timedelta

    since = (NOW - timedelta(days=4)).timestamp()
    cfg = dict(config(), reentryAt=since)
    with decision_records.connection(tmp_path) as db:
        # Supply the old receipt before saving, so the stored tally sees the same record.
        record(db, cfg, "older", days=1, group="earlier", received=since - 1)
        rows = list(field_evidence.assignments(db, cfg["key"]))
        fresh = field_evidence.summarize_reentry(rows, since)
        rate, _ = pass_progress.confirmed_parts(db, cfg["key"], since)
    assert fresh["caught"] == 0
    compare(rate, 0)


@finding("open, the build that opens automatic pass, Part A: C12 합격선을 바꿨다가 되돌리면 이전 판정 기준의 유리한 수가 다시 표시됩니다")
def test_cutoff_round_trip_is_a_new_revision(tmp_path, monkeypatch):
    from backend.api.v2 import inspection_region

    state = {"activeModelId": "m", "passRuleRevision": 0}
    facts = dict(threshold=.8, missRateUpper95=None, reason="miss_bound_exceeded")
    initial = field_evidence.configuration("m", facts, state)
    monkeypatch.setattr(designation, "stored_pass_facts", lambda *_: MET)
    with decision_records.connection(tmp_path) as db:
        record(db, initial, "first", days=1, group="part")
        assert field_evidence.read(db, initial["key"])["caught"] == 1
        store.invalidate_pass_exceptions(state, "test", "합격선 변경")
        for changed in (
            field_evidence.configuration("m", dict(facts, threshold=.9), state),
            field_evidence.configuration("other", facts, state),
            field_evidence.configuration("m", facts, {**state, inspection_region.KEY: inspection_region.empty(1)}),
        ):
            assert field_evidence.read(db, changed["key"])["caught"] == 0
        store.invalidate_pass_exceptions(state, "test", "합격선 되돌림")
        restored = field_evidence.configuration("m", facts, state)
        assert restored["ruleRevision"] == 2
        gate = gate_of(restored, **field_evidence.read(db, restored["key"]))
        rows, _, _ = pass_progress.conditions({"task": "classification"}, "m", state, {}, gate, True)
        compare(next(row for row in rows if row["key"] == "field_defects")["has"], 0)


def test_report_waiting_label(one):
    app, _, project, _, run, _ = one
    info = dict(report(app, project, run)[0].rows)
    compare(info.get("확인 대기"), 1)


def test_only_the_summary_says_how_many_photos_wait(server, monkeypatch):
    app, api = server
    _, base, _ = goodbad(app, api, "확정 응답 순서")
    stand_in(monkeypatch, held_pass)
    run = upload(api, base, ["a.png", "b.png"])
    summary = terminal(api, run)
    first = decide(api, run, summary, 1, "OK", 0).raise_for_status().json()
    middle = api.get(run).raise_for_status().json()
    last = decide(api, run, summary, 2, "OK", 0).raise_for_status().json()
    end = api.get(run).raise_for_status().json()
    assert (middle["reviewCount"], end["reviewCount"]) == (1, 0)
    assert first["decisionRevision"] == last["decisionRevision"] == 1
    assert middle["decisionVersion"] < end["decisionVersion"]
    # C9: a response cannot be ordered against a summary (both carry revision 1), so the screen subtracts only what it
    # sent after the newest summary arrived (web/src/screens/inspection/useDecisions.ts, useDecisions.crosscheck.test.ts).


def test_unknown_truth_cannot_be_counted_as_reviewed_good():
    policy = dict(reviewThreshold=.3, defectThreshold=.8, automaticPassSuspended=True)
    saved = dict(split="test", photos=[dict(split="test", score=.5)])
    rows, known = report_tables.rows_for_model({"task": "anomaly"}, "m", saved, {}, {}, policy)
    if known:
        assert rows[0]["defective"] is None and rows[0]["verdict"] == "REVIEW"
        counts = review_counts.routed_counts(rows, True, 0)
        # Whether it is a good photo is not known: 0 would say that there is none (P4, result-facts-2026-12-30.md).
        compare((counts["good"], counts["reviewGood"], counts["reviewUnknown"], counts["review"]), (None, 0, 1, 1))


def test_passes_of_a_deleted_inspection_that_wait_are_counted_and_named_before_the_switch(server, monkeypatch):
    """S334. Turning the two-person check on makes re-checks of passes nobody can confirm: they lie in a deleted
    inspection. The preview says how many, and the trends count them as waiting there by the rule of the totals."""
    app, api = server
    _, base, project = goodbad(app, api, "삭제한 검사의 합격")
    stand_in(monkeypatch, held_pass)
    gone, kept = upload(api, base, ["a.png", "b.png"]), upload(api, base, ["c.png"])
    for run, photos in ((gone, (1, 2)), (kept, (1,))):
        summary = terminal(api, run)
        for photo in photos:
            decide(api, run, summary, photo, "OK", 0).raise_for_status()
    api.post(gone + "/archive").raise_for_status()
    api.delete(gone).raise_for_status()

    def switch(percent):
        api.put(base + "/review/settings", json={"secondCheckPercent": percent}).raise_for_status()

    def waits():
        body = api.get(base + "/operation-trends").raise_for_status().json()
        return body["totals"]["pending"], body["deletedPending"], body["openDeletedReviews"]

    preview = api.get(base + "/review/settings/raise?percent=100").raise_for_status().json()
    assert (preview["ended"], preview["deleted"]) == (3, 2)
    assert waits() == (0, 0, 0)
    switch(100)
    assert waits() == (3, 2, 2)
    # Seen from a year later they are outside the selected dates and still open.
    with decision_records.connection(store.v2_dir(project)) as db:
        db.execute("update mes.trend_facts set q='2020-01-01T00:00'")
    assert waits()[1:] == (0, 2)
    switch(0)
    assert waits() == (0, 0, 0)
