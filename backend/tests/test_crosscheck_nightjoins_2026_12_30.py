"""Cross-check the joined release with synthetic photos and a real decision ledger."""
from concurrent.futures import ThreadPoolExecutor
import sqlite3
from contextlib import closing
from threading import Barrier

import pytest

from backend import release_gate
from backend.api.v2 import drift_gate, drift_watch as watch, inspection, operation_trends, store
from backend.tests.test_api_v2 import server  # noqa: F401
from backend.tests.test_crosscheck_verdict import decide, look, stored_evaluation_pass, terminal, upload  # noqa: F401
from backend.tests.test_crosscheck_verdict_second_2026_12_19 import reviewers, undo  # noqa: F401
from backend.tests.test_drift_idle_2026_12_30 import idle  # noqa: F401
from backend.tests.test_drift_watch import _operating_project
from backend.tests.test_one_verdict_at_every_exit import (
    Case, day_count, followed, percent, photo_example, proposed_label, second_person, summary_count,
)
from backend.tests.test_team_server import team  # noqa: F401


def search_bucket(case):
    result = []
    for word in ("합격", "재검", "불합격"):
        page = case.api.get(case.base + "/decision-search", params={"verdict": word}).raise_for_status().json()
        for row in page["items"]:
            if row["decisionId"] == case.id:
                assert row["verdict"] == word
                result.append(word)
    return result


def test_legacy_model_pass_when_release_closes(reviewers, monkeypatch):
    assert not release_gate.automatic_pass() and not release_gate.line()
    with monkeypatch.context() as old:
        old.setattr(release_gate, "AUTOMATIC_PASS", True)
        case = Case(reviewers, monkeypatch).automatic()
        assert search_bucket(case) == ["합격"]
        assert photo_example(case) == proposed_label(case) == "합격"
    assert proposed_label(case) == "재검"
    assert search_bucket(case) == ["재검"]
    assert summary_count(case) == day_count(case) == "재검"
    answer = case.api.post(case.base + "/field/candidates",
                           json=dict(decisionId=case.id, decisionRevision=0, flagged=True))
    assert answer.status_code == 409 and answer.json()["code"] == "pass_stopped"


def test_good_proposal_then_two_required_and_a_reject(reviewers, monkeypatch):
    case = Case(reviewers, monkeypatch).by_person()
    assert photo_example(case) == proposed_label(case) == "합격"
    percent(case.api, case.base, 100)
    assert proposed_label(case) == "재검"
    second_person(case.other, case.base, case.run, "NG")
    assert proposed_label(case) == "재검"
    assert search_bucket(case) in (["재검"], ["불합격"])


@pytest.mark.parametrize("next_step", ["same", "undo", "distinct"])
def test_one_or_two_people(reviewers, monkeypatch, next_step):
    case = Case(reviewers, monkeypatch)
    percent(case.api, case.base, 100)
    case.by_person()
    assert search_bucket(case) == ["재검"]
    if next_step == "undo":
        undo(case.api, case.run, case.summary, 1).raise_for_status()
        second_person(case.other, case.base, case.run)
    elif next_step == "same":
        again = decide(case.api, case.run, case.summary, 1, "OK", 1, visibleMs=700, override=True)
        assert again.status_code in (200, 409)
    else:
        second_person(case.other, case.base, case.run)
    expected = "합격" if next_step == "distinct" else "재검"
    assert search_bucket(case) == [expected]
    assert summary_count(case) == day_count(case) == expected


@pytest.mark.parametrize("race", [False, True])
def test_reject_waits_but_never_becomes_good(reviewers, monkeypatch, race):
    case = Case(reviewers, monkeypatch)
    percent(case.api, case.base, 100)
    case.run = upload(case.api, case.base, ["part.png"])
    summary = terminal(case.api, case.run)
    look(case.other, case.run, 1)
    start = Barrier(2)

    def answer(client, word):
        start.wait(timeout=10)
        return decide(client, case.run, summary, 1, word, 0, seen=False, visibleMs=700)

    if race:
        with ThreadPoolExecutor(max_workers=2) as pool:
            a = pool.submit(answer, case.api, "NG")
            b = pool.submit(answer, case.other, "OK")
            codes = [a.result().status_code, b.result().status_code]
        assert 200 in codes and set(codes) <= {200, 409}
    else:
        decide(case.api, case.run, summary, 1, "NG", 0).raise_for_status()
        assert search_bucket(case) == ["불합격"]
        assert case.api.get(case.run).json()["secondChecks"]["pending"] == 1
        second_person(case.other, case.base, case.run)
    assert search_bucket(case) in (["불합격"], ["재검"])
    assert case.api.get(case.run).json()["counts"].get("OK", 0) == 0


@pytest.mark.usefixtures("real_watch")
def test_idle_switch_then_failed_look(server, idle, monkeypatch):
    app, api = server
    _, project, directory = _operating_project(app, api)
    with store.transaction(project) as state:
        state.pop(watch.REFERENCE)
    did = idle(directory, seconds=35)
    assert len(did["looks"]) == 1 and did["renewed"]
    with store.transaction(project) as state:
        store.add_job(state, "replacement", "training", last_state="done")
        state["activeModelId"] = "replacement"
    idle(directory, seconds=3)
    assert len(did["looks"]) == 2 and drift_gate.read(directory)["look"]["model"] == "replacement"
    assert watch.unwatched(store.metadata(project)[0], "replacement", watch.RUN) == watch.NO_REFERENCE

    def broken(*args):
        raise OSError("synthetic read failure")

    with monkeypatch.context() as failing:
        failing.setattr(watch, "evaluate_inputs", broken)
        with pytest.raises(OSError, match="synthetic"):
            watch.tick(directory, force=True)
    assert not drift_gate.looking(drift_gate.read(directory))
    idle(directory, seconds=3)
    assert len(did["looks"]) == 3 and not drift_gate.read(directory)["confirmed"]


@pytest.mark.parametrize("word, expected", [("NG", "불합격"), ("OK", "재검")])
def test_legacy_entry_without_action(reviewers, monkeypatch, word, expected):
    case = Case(reviewers, monkeypatch)
    percent(case.api, case.base, 100)
    case.run = upload(case.api, case.base, ["part.png"])
    summary = terminal(case.api, case.run)
    decide(case.api, case.run, summary, 1, word, 0, visibleMs=700).raise_for_status()
    with inspection.connection(case.root) as db:
        assert db.execute("delete from decision_actions where pid=1 and revision=1").rowcount == 1
    case.record(lambda row: row["overrideHistory"][0].pop("act"))
    followed(case)
    assert search_bucket(case) == [expected]
    assert case.api.get(case.run).json()["counts"].get("OK", 0) == 0


def test_search_switch_counts_each_candidate_once():
    with closing(sqlite3.connect(":memory:")) as db:
        db.executescript("""
            attach ':memory:' as mes;
            create table mes.trend_facts(id text, final text, human text);
            create table mes.trend_lookup(id text, check_q int, dirty int);
            create temp table held_models(id text);
            insert into mes.trend_lookup values ('1',0,1),('dirty',null,1);
            insert into held_models values ('1'),('held');
        """)
        db.executemany("insert into mes.trend_facts values (?,?,?)",
                       ((str(i), "R", None) for i in range(4998)))
        assert operation_trends._few_that_wait(db)
        assert db.execute("select count(*) from temp.can_wait").fetchone() == (5000,)
        db.execute("insert into mes.trend_facts values ('human','P','OK')")
        assert not operation_trends._few_that_wait(db)


@pytest.mark.usefixtures("real_watch")
def test_failure_closes_even_a_confirmed_input(server, monkeypatch):
    app, api = server
    _, project, directory = _operating_project(app, api)
    from backend.tests.drift_seed import confirm_inputs
    state = store.metadata(project)[0]
    confirm_inputs(state, "active", watch.RUN)
    assert watch.unwatched(state, "active", watch.RUN) is None

    def broken(*args):
        raise OSError("no reading")

    monkeypatch.setattr(watch, "evaluate_inputs", broken)
    with pytest.raises(OSError, match="no reading"):
        watch.tick(directory, force=True)
    assert watch.unwatched(state, "active", watch.RUN) == watch.FAILED


@pytest.mark.parametrize("step", ["reinstall", "compare", "return"])
def test_preview_changed_count_still_differs(monkeypatch, step):
    from scripts.acceptance import customer_api as comparison

    monkeypatch.setattr(comparison, "step", step, raising=False)
    group = comparison.PROJECT + "/evaluation-sheet-preview"
    before = dict(countedAt="t", inputs=dict(previewId="a", modelId="m"), misses=dict(missed=None))
    after = dict(countedAt="u", inputs=dict(previewId="b", modelId="n"), misses=dict(missed=0))
    assert comparison.expected(group) == {".selection.end", ".countedAt", ".inputs.previewId"}
    assert set(comparison.changes(before, after)) - comparison.expected(group) == {
        ".misses.missed", ".inputs.modelId"}


def test_counts_on_both_sides_of_the_limits():
    from backend.api.v2 import operations_status, review_counts
    for at, expected in [(59, False), (60, True), (61, True)]:
        result = operations_status.input_status("r", "m", "m", 1, 1, 60, "running", now=1 + at)
        assert result["inputStopped"] is expected
    for state in ("paused", "stopped"):
        row = operations_status.input_status("r", "m", "m", 1, 1, 60, state, now=100)
        assert row["state"] == state and row["inputStopped"] is False
    for n, low in [(0, None), (1, None), (19, None), (20, .95), (1001, 1000 / 1001)]:
        candidate = min(n, 1)
        result = review_counts.rates(n, n - candidate, 0, candidate, n, candidate)
        assert result["yieldRate"] == low
        assert result["yieldHigh"] == (1 if low is not None else None)
        assert result["reviewRate"] == (1 if n else None)


def test_older_sheet_and_reject_subtotal():
    from types import SimpleNamespace

    from backend.api.v2.report_evaluation import waiting_text
    sheet = SimpleNamespace(photos=SimpleNamespace(total=88), selection=SimpleNamespace(records=88),
                            load=SimpleNamespace(waiting=75))
    assert "자동 불합격" not in waiting_text(sheet)
    sheet.waitingRejected = 13
    assert "자동 불합격 13장 포함" in waiting_text(sheet)
    assert "확인 대기 75건" in waiting_text(sheet)


@pytest.mark.parametrize("units", [None, 1])
def test_old_notice_and_unchanged_sheet_rule(units):
    from backend.api.v2 import designation, release_answers
    old = dict(notice=designation.test_defects_missing(7, 1001, units),
               additionalZeroMissDefectsNeeded=994)
    sheet = dict(requiredParts=59, additionalParts=52)
    visible = release_answers.public(dict(policy=[old], evidence=sheet))
    policy, = visible["policy"]
    assert "7장" in policy["notice"] and "1,001" not in policy["notice"]
    assert "모인 뒤" not in policy["notice"] and policy["additionalZeroMissDefectsNeeded"] is None
    assert policy["notShown"] == release_gate.AUTOMATIC_PASS_CODE
    assert old["additionalZeroMissDefectsNeeded"] == 994 and visible["evidence"] == sheet


def test_queued_notice_is_history_not_a_new_opening():
    from backend.api.v2.field_evidence import notice_now
    old = dict(type="field_gate_opened", gate=dict(reviewAllNormal=False, verified=True),
               previousGate=dict(reviewAllNormal=True, additionalZeroMissDefectsNeeded=1))
    shown = notice_now(old)
    assert shown["history"] and shown["message"] == release_gate.AUTOMATIC_PASS_MESSAGE
    assert shown["gate"]["reviewAllNormal"] and not shown["gate"]["verified"]
    assert shown["previousGate"]["additionalZeroMissDefectsNeeded"] is None
    assert not old["gate"]["reviewAllNormal"]


def test_no_line_approval_preview():
    from fastapi import HTTPException

    from backend.assistant.decision_preview import decision_preview
    with pytest.raises(HTTPException) as exc:
        decision_preview(None, None, "confirm_line", {})
    assert (exc.value.status_code, exc.value.detail) == (403, release_gate.LINE_MESSAGE)


@pytest.mark.xfail(strict=True, reason="N5 검사 보고서의 가림 설명이 가림을 자동 합격을 막은 이유로 씁니다",
                   raises=AssertionError)
def test_masked_report_has_no_conditional_opening():
    from backend.api.v2 import inspection_region, report_cover

    region = dict(inspection_region.empty(1), outside="mask",
                  include=[dict(kind="rect", points=[[0, 0], [.5, .5]])])
    state = {inspection_region.KEY: region}
    note = report_cover.outlived_region({"policyState": state}, state)
    assert "가린 곳이 있어 자동 합격이 없습니다" not in note


@pytest.mark.xfail(strict=True, reason="N6 서명용 보고서에서 예외 허용 여부를 확인하라고 안내합니다",
                   raises=AssertionError)
def test_signature_does_not_offer_an_exception():
    from backend.api.v2 import report_cover

    cover = report_cover.Cover("검사", "1", "2026-12-30", [], [], release_gate.AUTOMATIC_PASS_MESSAGE, [], [])
    assert "예외 허용 여부" not in report_cover.html(cover)


def test_line_steps_available_in_this_release():
    from backend.api.v2 import line_keys
    base = "/api/v2/projects/p"
    assert line_keys.refused("POST", base + "/inference-keys")
    assert line_keys.refused("POST", base + "/models/m/infer")
    assert not line_keys.refused("GET", base + "/inference-keys")
    assert not line_keys.refused("DELETE", base + "/inference-keys/k")


def test_equal_totals_can_still_describe_different_evaluations():
    """N9 control. The recorded test and the validation that rules out this model have different denominators."""
    from backend.api.v2 import designation, model_use

    project = dict(task="anomaly")
    photos = []
    for split, defects in (("test", 5), ("val", 2)):
        for i in range(10):
            # A single defect scores as good in each split. Only validation also rejects one good.
            high = 0 < i < defects or (split == "val" and i == defects)
            photos.append(dict(split=split, label="defect" if i < defects else "good",
                               score=.9 if high else .1, verdictAtThreshold="NG" if high else "OK"))
    result = dict(photos=photos, split="test")
    recorded = designation.test_facts(project, {}, result)
    use = model_use.from_evaluation(project, result, dict(reviewThreshold=.4, defectThreshold=.7), [], False)
    assert (recorded["split"], recorded["total"], recorded["missed"], recorded["defects"]) == ("test", 10, 1, 5)
    assert (use["split"], use["total"], use["missed"], use["defects"]) == ("val", 10, 1, 2)
    assert use["code"] == "not_usable" and use["cells"]["goodRejected"] == 1
