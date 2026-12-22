"""Two pass-side defects of the line request that must be gone before overlapping requests are allowed to wait
(the line concurrency design of 2026-12-22, section 2.1, defects A and B). Both are fixed: A by the commit-time
comparison in ``record_line`` (X8), B by answering re-check for any failure after scoring and by the pass invariant.

Only the prediction and the prepared model are stand-ins. Admission, scoring policy, the comparison with people's
decisions, ``record_line`` and both stores run as shipped. ``Unsafe`` is raised by the product check alone; a
situation that could not be built raises ``Setup`` and is never an expected failure.
"""
from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager

import pytest

from backend.api.v2 import decision_records, line_inference, line_keys, store
from backend.tests.test_api_v2 import png, server  # noqa: F401  (fixture)
from backend.tests.test_crosscheck_verdict import decide, terminal, upload
from backend.tests.test_crosscheck_verdict_second_2026_12_19 import (  # noqa: F401  (fixtures)
    check, enable_scoring, finding, line, reviewers,
)
from backend.tests.test_team_server import team  # noqa: F401  (fixture)

# Written for a pass by the model alone or an answer to the line, which this release ships closed.
pytestmark = pytest.mark.usefixtures("opened_release")


class Setup(RuntimeError):
    """The test could not build the situation it reproduces."""


def must(condition, detail=""):
    if not condition:
        raise Setup(str(detail))


def recorded(project, answer):
    with decision_records.connection(store.v2_dir(project)) as db:
        row = db.execute("select body from mes.decisions where id=?", (answer["decisionId"],)).fetchone()
    must(row, "the answer has no record")
    return json.loads(row[0])


def summary_of(item):
    return item["verdict"], item["reasons"], (item.get("fieldAssignment") or {}).get("automaticPass")


@pytest.fixture
def own_pass(reviewers, line, monkeypatch):  # noqa: F811
    """A project whose operating model passes this photo by itself: (client, second person, base, project, send)."""
    api, other, base, project = reviewers
    _, send = line
    run = upload(api, base, ["part.png"])  # the same pixels as the line photo, waiting for a person
    summary = terminal(api, run)
    enable_scoring(monkeypatch, project)
    # The control: with nobody's reject and no failure, the same request is the model's own automatic pass.
    control = send("control").raise_for_status().json()
    must(summary_of(control) == ("합격", ["OK"], True), summary_of(control))
    must(control["carriedDecision"] is None, control)
    return other, run, summary, project, send


@finding("결함 A(X8): 채점 뒤 기록 전에 저장된 사람의 불합격을 모델 자신의 합격이 놓칩니다")
def test_a_persons_reject_saved_before_the_record_commit_stops_the_models_own_pass(own_pass, monkeypatch):
    other, run, summary, project, send = own_pass
    real, scored = line_inference.record_line, []

    def reject_first(project, item, *args, **kwargs):
        # The last moment outside the record's own lock and transaction: scoring is over, nothing is recorded.
        if not scored:
            scored.append((item["verdict"], item.get("carriedDecision")))
            saved = decide(other, run, summary, 1, "NG", 0)
            must(saved.status_code == 200, saved.text)
        return real(project, item, *args, **kwargs)

    monkeypatch.setattr(line_inference, "record_line", reject_first)
    answer = send("during").raise_for_status().json()
    must(scored == [("합격", None)], scored)
    record = recorded(project, answer)
    # The reject is in force: the same photo under a new request key is not passed.
    later = send("after").raise_for_status().json()
    must(later["verdict"] != "합격", summary_of(later))
    check(answer["verdict"] != "합격" and record["verdict"] != "합격", (summary_of(answer), summary_of(record)))


@finding("결함 B: 채점 뒤 라인 키 저장소 쓰기가 실패하면 처리 실패 사유의 합격이 남습니다")
def test_a_key_store_failure_after_scoring_never_leaves_a_pass_with_a_failure_reason(own_pass, monkeypatch):
    _, _, _, project, send = own_pass
    evaluate, connect, scored, failed = line_inference.evaluate, line_keys.connect, [], []

    def score(*args):
        result = evaluate(*args)
        scored.append(result["verdict"])
        return result

    @contextmanager
    def locked_once(folder):
        # Whatever the request writes to the key store first after scoring meets a store that stayed locked.
        if scored and not failed:
            failed.append(True)
            raise sqlite3.OperationalError("database is locked")
        with connect(folder) as db:
            yield db

    monkeypatch.setattr(line_inference, "evaluate", score)
    monkeypatch.setattr(line_keys, "connect", locked_once)
    answer = send("locked").raise_for_status().json()
    must(scored == ["합격"] and failed, (scored, failed))
    record = recorded(project, answer)
    must(summary_of(record)[:2] == summary_of(answer)[:2], (summary_of(answer), summary_of(record)))
    # Either answer is right: the model's pass with its own reason (the key status is no part of the verdict), or a
    # review that names the failure. A pass that names a failure is neither.
    check(not (answer["verdict"] == "합격" and "processing_failed" in answer["reasons"]), summary_of(record))


def test_a_record_that_does_not_commit_gives_no_verdict_and_frees_its_request_key(own_pass, monkeypatch):
    """B, the record's own commit (the cross-check of the line design, 중대 4): a ledger that stays locked past its
    timeout gives no verdict, and the same request sent again in the same process is decided, not left pending."""
    _, _, _, project, send = own_pass
    real, failed = line_inference.record_line, []

    def locked_once(*args, **kwargs):
        if not failed:
            failed.append(True)
            raise sqlite3.OperationalError("database is locked")
        return real(*args, **kwargs)

    monkeypatch.setattr(line_inference, "record_line", locked_once)
    first = send("commit-locked")
    check(first.status_code == 503 and first.json()["code"] == "decision_pending", (first.status_code, first.text))
    again = send("commit-locked")
    check(again.status_code == 200, (again.status_code, again.text))
    answer = again.json()
    must(summary_of(recorded(project, answer))[:2] == summary_of(answer)[:2], summary_of(answer))


def test_a_persons_reject_between_the_record_commit_and_the_answer_is_what_the_answer_says(own_pass, monkeypatch):
    """The cross-check of the line design (중대 6): the answer is read once more after the commit, so a person's reject
    saved in between is answered, not the pass the request held in memory."""
    other, run, _, _, send = own_pass
    base = run.rsplit("/inspections/", 1)[0]
    real, rejected = line_inference.record_line, []

    def then_reject(project, item, *args, **kwargs):
        real(project, item, *args, **kwargs)
        if item["verdict"] == "합격" and not rejected:
            saved = other.put(f"{base}/line-decisions/{item['decisionId']}/confirmation",
                              json=dict(revision=0, verdict="NG"))
            must(saved.status_code == 200, saved.text)
            rejected.append(item["decisionId"])

    monkeypatch.setattr(line_inference, "record_line", then_reject)
    answer = send("rejected-before-answer").raise_for_status().json()
    must(rejected == [answer["decisionId"]], rejected)
    check(answer["verdict"] != "합격" and answer["changedAfterFirstReply"], summary_of(answer))
