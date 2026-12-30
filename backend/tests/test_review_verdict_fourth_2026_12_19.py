"""Fourth independent review of the verdict path (docs/rebuild/review-verdict-fourth-2026-12-19.md).

Each test reproduces one finding (RV4-n) of that review and is expected to fail, strictly, on its last product
assertion until the finding is fixed. Setup steps raise ``Setup`` (not an AssertionError), so a broken setup
is reported as an error instead of passing as an expected failure. Inference is replaced by a stand-in as in
the other verdict tests. RV4-1 to RV4-4 were also found by the parallel cross-check
(docs/rebuild/crosscheck-verdict-second-2026-12-19.md) and are kept here as independent reproductions.
"""
from __future__ import annotations

import json
import sqlite3
from contextlib import closing

import pytest
from fastapi.testclient import TestClient

from backend.api.v2 import carried, decision_records, inspection, store
from backend.tests.test_api_v2 import png, server  # noqa: F401  (fixture)
from backend.tests.test_carried_decisions import earlier_runs, ledger, photo, run_id, three_runs
from backend.tests.test_crosscheck_paths import line_pass, sent_by_the_only_line
from backend.tests.test_crosscheck_verdict import stored_evaluation_pass  # noqa: F401  (autouse fixture)
from backend.tests.test_crosscheck_verdict import (
    allow_exception,
    decide,
    goodbad,
    held_pass,
    model_pass,
    passed,
    stand_in,
    terminal,
    upload,
)
from backend.tests.test_review_verdict_fixes_2026_12_18 import index_rows
from backend.tests.test_team_server import login, team  # noqa: F401  (fixture)

# The stops of a model's own pass and the pass path of the line are the subject; the product releases neither yet.
pytestmark = pytest.mark.usefixtures("line_passes", "opened_release")

def xfail(test):
    """Each test was a strict expected failure until its finding was fixed; it now guards the fix."""
    return test


class Setup(RuntimeError):
    """The test could not build the situation it reproduces."""


def must(condition, detail=""):
    if not condition:
        raise Setup(str(detail))


def restart(project, *, version=None):
    """Nothing in memory survives a start. ``version``: the ledger as an earlier version left it."""
    for name in ("_dirty", "_built", "_checking", "_stale", "_open"):
        getattr(carried, name).clear()
    if version is not None:
        with decision_records.connection(store.v2_dir(project)) as db:
            db.execute("update mes.carry_index set version=? where id=1", (version,))


def stored(project, decision):
    with decision_records.connection(store.v2_dir(project)) as db:
        return json.loads(db.execute("select body from mes.decisions where id=?", (decision,)).fetchone()[0])


# ------------------------------------------------------------------ RV4-1 (same as X6)

@xfail
def test_rv4_1_an_inspection_the_start_check_cannot_read_keeps_its_rejects_in_force(server, monkeypatch):  # noqa: F811
    app, api = server
    _, base, project = goodbad(app, api, "RV4-1 읽지 못한 검사의 불합격")
    stand_in(monkeypatch, model_pass)
    must(allow_exception(api, base).status_code == 200)  # the stored evaluation lets the model pass by itself
    first = upload(api, base, ["part.png"])
    summary = terminal(api, first)
    must(passed(api, first) == 1)
    must(decide(api, first, summary, 1, "NG", 0, override=True).status_code == 200)  # a person rejects the part
    rejects = index_rows(project, "photo_decisions", f"run='{run_id(first)}'")
    must([row[4] for row in rejects] == ["NG"], rejects)  # a new inspection of this picture is held for a person
    # The first start after the upgrade reads every inspection again. Another program (a backup, a virus scanner)
    # holds the inspection's file locked for longer than the check waits (30 seconds).
    restart(project, version=carried.VERSION - 1)
    with closing(sqlite3.connect(inspection.home(project) / run_id(first) / "run.sqlite", timeout=1)) as other:
        other.execute("begin exclusive")
        with pytest.raises(sqlite3.OperationalError, match="locked"):
            carried.ensure(project)
        assert not carried.ready(project)
        assert index_rows(project, "photo_decisions", f"run='{run_id(first)}'") == rejects
        other.rollback()
    # The next comparison succeeds in the same service run. The earlier reject still stands.
    carried.ensure(project)
    assert carried.ready(project)
    later = upload(api, base, ["part.png"])
    terminal(api, later)
    assert passed(api, later) == 0, photo(api, later)


# ------------------------------------------------------------------ RV4-2 (same as X15; X9 shares the root)

@xfail
def test_rv4_2_a_project_that_only_takes_line_requests_is_checked_at_the_first_start_after_the_upgrade(
        tmp_path, monkeypatch):
    from backend.main import create_app

    app = create_app(project_dir=str(tmp_path / "projects"))
    app.state.device_preference = "cpu"
    api = TestClient(app, headers={"X-Vision-Token": app.state.api_token})
    _, base, project = goodbad(app, api, "RV4-2 라인 요청만 받는 프로젝트")
    stand_in(monkeypatch, model_pass)
    item = line_pass(project, monkeypatch, png(dot=7), "part-legacy")
    must(item["verdict"] == "합격", item)
    must(not inspection.home(project).exists(), "the project has no folder inspection")
    # As the earlier version (e22123650, ed1050b21) left the record after a person's reject and that person's undo:
    # its ``confirm_line`` wrote entries without an action and restored the first answer, the model's pass.
    with decision_records.connection(store.v2_dir(project)) as db:
        body = stored(project, "line-pass")
        body["overrideHistory"] = [
            dict(actor="alice", at="2026-12-10T00:01:00+00:00", revision=1, decision="NG", previous=None),
            dict(actor="alice", at="2026-12-10T00:02:00+00:00", revision=2, decision=None, previous="NG")]
        for key in ("initialCarriedDecision", "legacyState", "lineSecondCheck"):
            body.pop(key, None)
        body.update(verdict="합격", reasons=["OK"], humanVerdict=None, initialVerdict="합격", initialReasons=["OK"],
                    decisionSourceRun=None, carriedDecision=None)
        db.execute("update mes.decisions set body=? where id='line-pass'", (json.dumps(body),))
        db.execute("delete from mes.carry_index")
    restart(project)
    inspection.recover_watches(app)  # the service start: the upgrade check of every project
    try:
        records = ledger(api, base)
        queue = {entry["id"] for entry in api.get(base + "/review", params=dict(limit=500)).json()["items"]}
        must(api.get(base + "/decisions", params=dict(limit=10)).status_code == 200)
        # The record of an earlier version's undo waits for a person (crosscheck 12.6), as it does in a project
        # that also has folder inspections.
        assert records["line-pass"]["verdict"] == "재검" and "line/line-pass" in queue, (records["line-pass"]["verdict"], queue)
    finally:
        app.state.inspection_shutdown.set()


# ------------------------------------------------------------------ RV4-3 (same as X5, opposite order)

@xfail
def test_rv4_3_an_unstated_confirmation_of_a_line_pass_does_not_answer_pass_over_a_reject_of_the_same_photo(
        team, monkeypatch):  # noqa: F811
    app, api = team
    api.headers.update(login(api, "admin"))
    _, base, project = goodbad(app.state.core, api, "RV4-3 진술 없는 확정")
    stand_in(monkeypatch, held_pass)
    data = png(dot=0)
    first = line_pass(project, monkeypatch, data, "part-1")
    must(first["verdict"] == "합격" and first["fieldAssignment"]["automaticPass"], first)
    # A person rejects the same picture in a folder inspection. From now on a resend of the line request is
    # answered as a review (test_review_verdict_fixes_2026_12_18::test_line_resend_does_not_answer_pass_after_
    # a_person_rejected_the_same_photo).
    run = upload(api, base, ["part.png"])  # png(dot=0): the same pixels as the line photo
    summary = terminal(api, run)
    must(decide(api, run, summary, 1, "NG", 0).status_code == 200)
    # Another person confirms the line pass. No photo was kept. Without the statement that the part was checked it is
    # refused, since the pass is held now (R15), and with it no second person is asked.
    with monkeypatch.context() as acting:
        acting.setattr(inspection, "actor", lambda request: "bob")
        confirmed = api.put(base + "/line-decisions/line-pass/confirmation", json=dict(revision=0, verdict="OK"))
        assert (confirmed.status_code, confirmed.json().get("code")) == (422, "part_check_required"), confirmed.text
        confirmed = api.put(base + "/line-decisions/line-pass/confirmation", json=dict(
            revision=0, verdict="OK", partChecked=True, note="부품을 직접 확인했습니다."))
    must(confirmed.status_code == 200, confirmed.text)
    key = api.post(base + "/inference-keys", json={"name": "검사 라인"}).json()["key"]
    sent_by_the_only_line(project)
    resent = api.post(base + "/models/operating/infer", files={"file": ("part.png", data, "image/png")},
                      headers={"Authorization": "Bearer " + key, "Idempotency-Key": "part-1"})
    must(resent.status_code == 200, resent.text)
    assert resent.json()["verdict"] != "합격", (resent.json()["verdict"], resent.json()["reasons"])


# ------------------------------------------------------------------ RV4-4 (same as X3)

@xfail
def test_rv4_4_a_repeat_a_person_confirmed_is_taken_back_when_its_original_is_rejected(server, monkeypatch):  # noqa: F811
    app, api = server
    _, base, project = goodbad(app, api, "RV4-4 확정한 사본의 원래 판정 변경")
    stand_in(monkeypatch, held_pass)
    # C1 (round 6; adjusted by the worker): no pass is repeated now, so the repeats are made as an earlier release
    # made them: a person's pass in ``first``; two later inspections repeat it.
    first, summary, copies = earlier_runs(api, base, monkeypatch)
    copy, untouched = copies
    shown = photo(api, copy)
    must(shown["decisionSourceRun"] == run_id(first), shown)
    # Another person confirms the repeated pass on the copy.
    with monkeypatch.context() as acting:
        acting.setattr(inspection, "actor", lambda request: "bob")
        confirmed = decide(api, copy, terminal(api, copy), 1, "OK", shown["decisionRevision"])
    must(confirmed.status_code == 200, confirmed.text)
    # The original is rejected.
    must(decide(api, first, summary, 1, "NG", photo(api, first)["decisionRevision"], override=True).status_code == 200)
    carried.idle(30)
    must(passed(api, untouched) == 0, photo(api, untouched))   # the untouched repeat is taken back
    # Crosscheck 12.3 rule 5: a repeat stands only while its original stands, whatever a person confirmed on it.
    assert passed(api, copy) == 0, photo(api, copy)


# ------------------------------------------------------------------ RV4-5 (not in X1-X18)

@xfail
def test_rv4_5_a_repeated_line_pass_one_person_confirmed_before_the_upgrade_is_taken_back_when_its_original_changes(
        server, monkeypatch):  # noqa: F811
    from backend.api.v2 import line_inference
    from backend.tests.test_review_verdict_fixes_2026_12_18 import carried_line_pass

    app, api = server
    _, base, project = goodbad(app, api, "RV4-5 이전 판에서 확정한 이어받은 라인 합격")
    stand_in(monkeypatch, held_pass)
    first = upload(api, base, ["part.png"])
    summary = terminal(api, first)
    must(decide(api, first, summary, 1, "OK", 0).status_code == 200)          # a person passes the picture
    item = carried_line_pass(project, monkeypatch, first, png(dot=0), "line-carried")
    must(item["verdict"] == "합격" and item.get("carriedDecision"), item)       # the line is told pass on that decision
    # As the earlier version (e22123650, ed1050b21) left the record after one person confirmed the pass: its
    # ``confirm_line`` cleared ``carriedDecision`` and ``decisionSourceRun``, kept ``initialVerdict`` and
    # ``initialReasons`` only, and ``line_confirmed`` deleted the record's ``line_copies`` row.
    with decision_records.connection(store.v2_dir(project)) as db:
        body = stored(project, "line-carried")
        body["overrideHistory"] = [dict(actor="bob", at="2026-12-10T00:01:00+00:00", revision=1, decision="OK",
                                        previous=None)]
        for key in ("initialCarriedDecision", "legacyState", "lineSecondCheck"):
            body.pop(key, None)
        body.update(verdict="합격", reasons=["operator_decision"], humanVerdict="OK", carriedDecision=None,
                    decisionSourceRun=None, initialVerdict="합격", initialReasons=["operator_decision"])
        db.execute("update mes.decisions set body=? where id='line-carried'", (json.dumps(body),))
        db.execute("delete from mes.line_copies where id='line-carried'")
        db.execute("delete from mes.carry_index")
    restart(project)
    carried.ensure(project)   # the first start of this version
    # The original decision is rejected.
    must(decide(api, first, summary, 1, "NG", photo(api, first)["decisionRevision"], override=True).status_code == 200)
    carried.idle(30)
    answer = line_inference.current_answer(project, dict(decisionId="line-carried", verdict="합격",
                                                         reasons=["operator_decision"]))
    # Crosscheck 12.3 rule 5 (RV3-3): the repeat is taken back whatever one person confirmed on it.
    record = stored(project, "line-carried")
    assert record["verdict"] != "합격" and answer["verdict"] != "합격", (record["verdict"], answer["verdict"])


# ------------------------------------------------------------------ RV4-7 (not in X1-X18)

@xfail
def test_rv4_7_a_pass_an_undo_brings_back_keeps_its_second_person_check(team, monkeypatch):  # noqa: F811
    from backend.tests.test_verdict_enumeration import _people

    app, api = team
    api.headers.update(login(api, "admin"))
    _, base, project = goodbad(app.state.core, api, "RV4-7 되돌리기로 돌아온 합격의 두 사람 확인")
    clients = _people(app, api, base, monkeypatch)
    stand_in(monkeypatch, held_pass)
    # Every decision is checked. The first one is shown, so that the queue says a second opinion is wanted; with it
    # hidden see ``test_a_pass_an_undo_does_not_bring_back_leaves_an_open_photo_for_a_hidden_reader``.
    must(api.put(base + "/review/settings", json={"secondCheckPercent": 100, "secondCheckBlind": False}).is_success)
    run = upload(api, base, ["part.png"])
    summary = terminal(api, run)

    def second_checks():
        items = clients["member"].get(base + "/review", params=dict(limit=500)).json()["items"]
        return [item for item in items if item["kind"] == "second" and item.get("run") == run_id(run)
                and str(item.get("photoId")) == "1"]

    must(decide(api, run, summary, 1, "OK", 0).status_code == 200)      # the administrator passes the part
    must(second_checks(), "the pass waits for a second person")
    # Before anyone checked it, the same person changes it and takes that change back.
    must(decide(api, run, summary, 1, "NG", 1, override=True).status_code == 200)
    undone = api.delete(f"{run}/photos/1/decision", params=dict(revision=2, policyRevision=summary["policyRevision"]))
    must(undone.status_code == 200, undone.text)
    shown = photo(api, run)
    # C2 (round 6; adjusted by the worker): an undo never brings a pass back (before C2 the first pass stood again
    # and had to keep its second person's check). The photo waits for a person, who states a pass again.
    assert (shown["decision"], shown["needsReview"]) == (None, True), shown
    assert passed(api, run) == 0
    items = clients["member"].get(base + "/review", params=dict(limit=500)).json()["items"]
    assert any(item.get("run") == run_id(run) and str(item.get("photoId")) == "1" for item in items), items
