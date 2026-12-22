"""Regression probes for the integration rehearsal. Only the final discrepancy may satisfy an xfail."""
from datetime import datetime, timezone
import json
from types import SimpleNamespace

import pytest

from backend.api.v2 import (
    copy_verdict, decision_records, drift, drift_watch, field_evidence, inspection,
    inspection_region, line_answers, line_inference, model_binding, operation_trends, routes, store,
)
from backend.tests.test_api_v2 import server  # noqa: F401
from backend.tests.test_crosscheck_verdict import decide, terminal, upload
from backend.tests.test_crosscheck_verdict_second_2026_12_19 import line, reviewers  # noqa: F401
from backend.tests.test_field_evidence import config
from backend.tests.test_line_answers_2026_12_22 import sender  # noqa: F401
from backend.tests.test_line_capture_evidence import seen
from backend.tests.test_line_prerequisites_2026_12_22 import own_pass  # noqa: F401
from backend.tests.test_team_server import team  # noqa: F401


class Discrepancy(AssertionError):
    pass


def finding(merge):
    return pytest.mark.xfail(strict=True, raises=Discrepancy, reason=merge)


def expect(value, wanted):
    if value != wanted:
        raise Discrepancy((value, wanted))


@finding("bd4e411eb rc-perf-1 and fx-linehard-1")
def test_latched_model_change_stops_resend(sender):
    _, _, project, infer, _ = sender
    first = infer("repeat").raise_for_status().json()
    assert first["verdict"] == "합격"
    with store.transaction(project) as state:
        model = state["activeModelId"]
        state[model_binding.KEY] = dict(modelId=model, digest="a" * 64, changedAt=first["time"])
    assert model_binding.pass_stop(store.metadata(project)[0], dict(modelId=model), "b" * 64) == model_binding.REASON
    expect(infer("repeat").raise_for_status().json()["verdict"], "재검")


@finding("bd4e411eb rc-perf-1 and fx-verdictout-1")
def test_latched_model_change_stops_sorted_copy():
    state = dict(activeModelId="m", driftWatchSettings=dict(holdAt="off"),
                 modelFiles=dict(modelId="m", digest="a" * 64, changedAt="changed"))
    recipe = dict(mode="inspection", modelId="m", designationRevision=1)
    item = dict(id=1, verdict="OK", driftSeen=drift_watch.arrival(state), modelFingerprint="a" * 64)
    assert model_binding.pass_stop(state, {**recipe, **item}, "b" * 64) == model_binding.REASON
    now = copy_verdict.Moment(recipe, state, frozenset(), live=False)
    expect(copy_verdict.copy_verdict("합격", item, {}, now)[0], "재검")


def notice(tmp_path, monkeypatch, source):
    state = {}
    monkeypatch.setattr(store, "metadata", lambda project: (state, {}))
    row = dict(decisionId="run-1", source=source, runId="run", rowId=1, modelId="m",
               time=datetime.now(timezone.utc).isoformat(), policy={}, modelVerdict="OK",
               humanVerdict=None, verdict="합격", reasons=["OK"], overrideHistory=[],
               intake=drift_watch.intake("m", source, drift_watch.arrival(state)))
    with decision_records.connection(tmp_path) as db:
        decision_records.save(db, row)
    assert decision_records._published(tmp_path, row)["verdict"] == "합격"
    return state, row


@finding("4c40667b2 rc-drift-1 and fx-verdictout-1")
def test_watch_notice_after_hold(tmp_path, monkeypatch):
    state, row = notice(tmp_path, monkeypatch, "watch")
    drift_watch.place(state, "m")
    assert drift_watch.closed_since_intake(state, row) == "drift_hold"
    sent = decision_records._published(tmp_path, row)
    expect(bool(sent and sent["verdict"] == "합격"), False)


@finding("a84d8b238 ft-regionalign-1 and fx-verdictout-1")
def test_run_notice_after_mask(tmp_path, monkeypatch):
    state, row = notice(tmp_path, monkeypatch, "run")
    state[inspection_region.KEY] = dict(exclude=[dict(kind="rect", points=[[0, 0], [.5, .5]], handling="mask")])
    assert inspection_region.outlived_record(row, state) == inspection_region.HIDDEN_REASON
    sent = decision_records._published(tmp_path, row)
    expect(bool(sent and sent["verdict"] == "합격"), False)


@finding("8fd7874a4 rc-line-1 and fx-linehard-1")
def test_unproven_on_retry_revokes_favourable_evidence(tmp_path):
    project = dict(project_dir=str(tmp_path))
    directory = store.v2_dir(project)
    directory.mkdir()
    cfg = config()
    assert line_inference.reserve(project, "retry", "same") is None
    with decision_records.connection(directory) as db:
        rejected = seen(db, cfg, "r", "NG", passed=False, capture=None)
        rejected.update(verdict="불합격")
        decision_records.save(db, rejected)
        db.execute("update mes.line_requests set decision=? where key='retry'", (json.dumps(rejected),))
        assert field_evidence.read(db, cfg["key"])["caught"] == 1
    line_answers.mark_unproven(project, "retry")
    assert line_inference.reserve(project, "retry", "same")["capture"] == "unproven"
    with decision_records.connection(directory) as db:
        expect(field_evidence.read(db, cfg["key"])["caught"], 0)


@finding("6442e12c3 ft-resultcounts-1 and fx-verdict-6")
def test_percentage_round_trip_during_status_keeps_new_first_pass_hidden(reviewers):
    api, other, base, project = reviewers
    run = upload(api, base, ["review.png"])
    summary = terminal(api, run)
    # The reader's settings were captured at admission. The inspection has no human decision yet.
    request = SimpleNamespace(state=SimpleNamespace(inspection_check_state=store.metadata(project)[0],
                                                    review_reader="member"))
    api.put(base + "/review/settings", json=dict(secondCheckPercent=100)).raise_for_status()
    decide(api, run, summary, 1, "OK", 0, visibleMs=600).raise_for_status()
    api.put(base + "/review/settings", json=dict(secondCheckPercent=0)).raise_for_status()
    fresh = other.get(run).raise_for_status().json()
    assert fresh["counts"] == {"REVIEW": 1} and fresh["reviewCount"] == 1
    root = inspection.home(project) / run.rsplit("/", 1)[1]
    delayed, _ = inspection._status_at_one_moment(request, project, root)
    expect((delayed["counts"], delayed["reviewCount"]), (fresh["counts"], fresh["reviewCount"]))


@finding("4c40667b2 rc-drift-1 and fx-verdictout-1")
def test_waiting_pass_with_standing_miss_is_not_subtracted_twice(tmp_path, monkeypatch):
    project = dict(project_dir=str(tmp_path))
    directory = store.v2_dir(project)
    directory.mkdir()
    state = dict(secondCheckPercent=100, activeModelId="m")
    monkeypatch.setattr(routes, "_project", lambda request: project)
    monkeypatch.setattr(routes, "active_model", lambda *_: "m")
    monkeypatch.setattr(drift, "model_state", lambda project: state)
    monkeypatch.setattr(store, "metadata", lambda project: (state, {}))
    at = datetime.now(timezone.utc).isoformat()
    # A historical direct override changes the verdict, but one person's defect opinion still stands.
    first = dict(event="decision", pid=1, revision=1, actor="one", at=at, decision="NG")
    row = dict(decisionId="run-1", source="run", runId="run", rowId=1, time=at, modelId="m",
               modelVerdict="REVIEW", modelWouldPass=True, initialVerdict="재검", verdict="합격",
               humanVerdict="OK", overrideHistory=[first, dict(first, revision=2, actor="two", decision="OK")])
    assert field_evidence.missed_defect(row) and decision_records.current_check(row, state) == "pending"
    with decision_records.connection(directory) as db:
        decision_records.save(db, row)
    result = operation_trends.operation_trends("p", None, days=2)
    hold = result["hold"]
    assert hold["held"] == hold["confirmedFail"] == 1
    expect((hold["confirmedPass"], hold["open"]), (0, 0))


@finding("f8cea76d1 fx-linehard-1 and fx-verdictout-1")
def test_search_filters_by_the_verdict_it_displays(sender, monkeypatch):
    api, base, _, infer, _ = sender
    first = infer("lookup").raise_for_status().json()
    assert first["verdict"] == "합격"
    monkeypatch.setattr(line_inference, "_own_pass_held", lambda *args, **kwargs: "pass_candidate_held")

    def found(verdict):
        items = api.get(base + "/decision-search", params=dict(verdict=verdict)).raise_for_status().json()["items"]
        return [row["verdict"] for row in items if row["decisionId"] == first["decisionId"]]

    expect((found("합격"), found("재검")), ([], ["재검"]))
