"""Round five. Only Unsafe, raised at the product boundary, satisfies an expected failure."""
from __future__ import annotations

import csv
import json
import sqlite3
from datetime import datetime, timezone

import pytest
from starlette.requests import Request

from backend.api.v2 import carried, decision_records, inspection, line_inference, report_tables, store
from backend.tests.test_api_v2 import png, server  # noqa: F401
from backend.tests.test_carried_decisions import ledger, photo, run_id, three_runs, trends
from backend.tests.test_crosscheck_paths import watching  # noqa: F401
from backend.tests.test_crosscheck_verdict import (
    decide, goodbad, held_pass, passed, stand_in, stored_evaluation_pass, terminal, upload,  # noqa: F401
)
from backend.tests.test_crosscheck_verdict_second_2026_12_19 import (
    Unsafe, check, line, reviewers, undo,  # noqa: F401
)
from backend.tests.test_line_prerequisites_2026_12_22 import own_pass, recorded  # noqa: F401
from backend.tests.test_team_server import team  # noqa: F401
from backend.tests.test_verdict_enumeration import STATED, _restart
from backend.tests.test_verdict_settlement_2026_12_20 import settle


def finding(reason):
    return pytest.mark.xfail(strict=True, raises=Unsafe, reason=reason)


def percent(api, base, value):
    api.put(base + "/review/settings", json={"secondCheckPercent": value}).raise_for_status()


def first_pass(api, base):
    run = upload(api, base, ["part.png"])
    summary = terminal(api, run)
    decide(api, run, summary, 1, "OK", 0, visibleMs=600).raise_for_status()
    return run, summary


@pytest.fixture
def waiting(reviewers):
    api, _, base, project = reviewers
    percent(api, base, 100)
    run, summary = first_pass(api, base)
    assert photo(api, run)["secondCheck"] == "pending" and passed(api, run) == 0
    return api, base, project, run, summary


# C3 removes this scenario (no draw; the check is off or on, read from the present setting). Kept (adjusted by the
# worker, listed in the report): turned off, one person's pass is final; turned on again, it waits at once.
def test_draw_in_between_survives_lowering(reviewers):
    api, _, base, project = reviewers
    run, _ = first_pass(api, base)
    assert passed(api, run) == 1
    percent(api, base, 100)
    assert passed(api, run) == 0 and photo(api, run)["secondCheck"] == "pending"
    percent(api, base, 0)
    _restart(project)
    assert passed(api, run) == 1
    percent(api, base, 100)
    check(passed(api, run) == 0, (passed(api, run), photo(api, run).get("secondCheck")))


# C1: the later inspections never take the pass over (three_runs now asserts that); the outputs are checked as before.
@pytest.mark.parametrize("output", ["summary", "ledger", "csv", "report", "daily", "trend"])
def test_copy_of_newly_drawn_pass(reviewers, team, output):
    api, _, base, project = reviewers
    first, _, (copy, _) = three_runs(api, base)
    percent(api, base, 100)
    assert carried.idle(30)
    _restart(project, upgrade=True)
    assert not passed(api, first) and photo(api, first)["secondCheck"] == "pending"
    if output == "summary":
        value = passed(api, copy)
    elif output == "ledger":
        value = ledger(api, base)[run_id(copy) + "-1"]["verdict"]
    elif output == "csv":
        data = api.get(copy + "/results.csv").raise_for_status().content.decode("utf-8-sig")
        value = next(csv.DictReader(data.splitlines()))["현재 판정"]
    elif output == "report":
        request = Request(dict(type="http", app=team[0].state.core, headers=[], state={}))
        report = report_tables.make_inspection(request, project, inspection.home(project) / run_id(copy),
                                               datetime.now(timezone.utc))
        value = report[2].rows[0][4]
    elif output == "daily":
        day = api.get(base + "/operation-day").raise_for_status().json()
        params = {k: day[k] for k in ("start", "end")}
        value = api.get(base + "/decision-summary", params=params).raise_for_status().json()["passed"]
    else:
        value = trends(api, base)["passed"]
    check(value not in ("합격", "OK") and (not isinstance(value, int) or value == 0), (output, value))


# Left on this branch: the output side is the output worker's (fx-verdictout-1), by the coordinator's split.
@finding("R5-3 합격 검색에 대기가 들어가고 재검 검색에서는 빠집니다")
def test_search_by_current_verdict(waiting):
    api, base, _, run, _ = waiting
    did = run_id(run) + "-1"
    results = {}
    for word in ("합격", "재검"):
        page = api.get(base + "/decision-search", params={"verdict": word}).raise_for_status().json()
        results[word] = [row["verdict"] for row in page["items"] if row["decisionId"] == did]
    check(results == {"합격": [], "재검": ["재검"]}, results)


# Left on this branch: the output side is the output worker's (fx-verdictout-1), by the coordinator's split.
@finding("R5-4 대기 합격을 고정 평가의 정답으로 저장합니다")
def test_holdout_does_not_use_waiting_pass_as_truth(waiting):
    api, base, project, run, _ = waiting
    did = run_id(run) + "-1"
    response = api.post(base + "/field/holdout", json=dict(decisionIds=[did], decisionRevisions={did: 1}))
    assert response.status_code in (200, 403, 409, 422), response.text
    truth = [x["decision"] for x in store.read_state(project).get("fieldHoldout", {}).values()]
    check("OK" not in truth, (response.status_code, truth))


# R5-5 (the output worker's, fx-verdictout-1) passes at this head: by C2 an undo leaves a re-check, and the
# assistant's preview derives through the same rule, so it says so. The strict mark is removed (listed in the report).
def test_assistant_undo_into_waiting_pass(server, monkeypatch):
    from backend.assistant.decision_preview import decision_preview

    app, api = server
    pid, base, _ = goodbad(app, api, "되돌리기 확인")
    stand_in(monkeypatch, held_pass)
    percent(api, base, 100)
    run, summary = first_pass(api, base)
    decide(api, run, summary, 1, "NG", 1, override=True).raise_for_status()
    target = dict(project_id=pid, jid=run_id(run), pid=1, revision=2, policyRevision=summary["policyRevision"])
    view = decision_preview(app, None, "undo_inspection", target)["review"]
    undo(api, run, summary, 2).raise_for_status()
    # C2 (adjusted by the worker): the undo leaves a re-check, not a waiting pass.
    assert not passed(api, run) and photo(api, run)["decision"] is None
    check(view["reviewAfterUndo"] or view["initial"] != "OK", view)


def test_line_undo_restores_pass_over_same_pixels_reject(reviewers, line):
    api, other, base, project = reviewers
    url, send = line
    run = upload(api, base, ["part.png"])
    summary = terminal(api, run)
    for rev, vote in enumerate(("NG", "OK", "NG")):
        api.put(url, json=dict(revision=rev, verdict=vote, **(STATED if vote == "OK" else {}))).raise_for_status()
    decide(other, run, summary, 1, "NG", 0, override=True).raise_for_status()
    assert photo(api, run)["decision"] == "NG"
    result = api.put(url, json=dict(revision=3, verdict=None)).raise_for_status().json()
    _restart(project)
    replay = send().raise_for_status().json()
    answers = result["verdict"], replay["verdict"]
    check("합격" not in answers, answers)


def test_failed_final_read_after_reject(own_pass, monkeypatch):
    other, run, _, project, send = own_pass
    base = run.rsplit("/inspections/", 1)[0]
    record, connect = line_inference.record_line, sqlite3.connect
    saved, failed = [], []

    def reject(*args, **kwargs):
        record(*args, **kwargs)
        item = args[1]
        assert item["verdict"] == "합격"
        url = f"{base}/line-decisions/{item['decisionId']}/confirmation"
        assert other.put(url, json=dict(revision=0, verdict="NG")).raise_for_status().json()["verdict"] == "불합격"
        saved.append(item)

    def locked(path, *args, **kwargs):
        if saved and not failed and str(path).endswith(decision_records.FILE + "?mode=ro"):
            failed.append(True)
            raise sqlite3.OperationalError("database is locked")
        return connect(path, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(line_inference, "record_line", reject)
        patch.setattr(sqlite3, "connect", locked)
        response = send("final-read")
    assert saved and recorded(project, saved[0])["verdict"] == "불합격"
    assert response.status_code in (200, 409, 503)
    assert failed or response.status_code != 200 or response.json()["verdict"] != "합격"
    check(response.status_code != 200 or response.json()["verdict"] != "합격", "불합격 기록 뒤 합격 응답")


@pytest.mark.parametrize("first,second", [(None, "B"), ("A", "")], ids=["missing-first", "empty-second"])
def test_upgrade_needs_two_identifiable_people(reviewers, line, first, second):
    _, _, _, project = reviewers
    _, send = line
    with decision_records.connection(store.v2_dir(project)) as db:
        item = json.loads(db.execute("select body from mes.decisions where id='line-pass'").fetchone()[0])
        item.pop("fieldAssignment", None)
        item.update(verdict="합격", humanVerdict="OK", overrideHistory=[
            dict(revision=1, actor=first, decision="OK", secondCheck="pending", at=item["time"]),
            dict(revision=2, actor=second, decision="OK", secondCheck="agreed", at=item["time"]),
        ])
        db.execute("update mes.decisions set body=? where id='line-pass'", (json.dumps(item),))
    _restart(project, upgrade=True)
    response = send()
    assert response.status_code in (200, 409, 503), response.text
    check(response.status_code != 200 or response.json()["verdict"] != "합격", (first, second, "합격"))


# Left on this branch: the output side is the output worker's (fx-verdictout-1), by the coordinator's split.
@finding("R5-9 두 사람 확인 대기 중에 합격 웹훅을 발행합니다")
def test_webhook_payload_of_waiting_pass(reviewers, monkeypatch):
    """Stop at the transport boundary. No network destination is configured or contacted."""
    api, _, base, project = reviewers
    percent(api, base, 100)
    directory = store.v2_dir(project)
    sent = []

    def capture(url, payload, headers):
        sent.append(json.loads(payload))
        return 204

    monkeypatch.setattr(decision_records.webhook_transport, "post", capture)
    with decision_records.connection(directory) as db:
        db.execute("insert into mes.hook values (1, '', '')")
    run, _ = first_pass(api, base)
    assert photo(api, run)["secondCheck"] == "pending" and not passed(api, run)
    for _ in range(4):
        decision_records.deliver(directory)
    rows = [r["verdict"] for r in sent if r.get("decisionId") == run_id(run) + "-1"]
    assert rows
    check("합격" not in rows, rows)


def test_old_named_part_replay(reviewers, monkeypatch):
    api, _, base, project = reviewers
    run, _ = first_pass(api, base)
    key = api.post(base + "/inference-keys", json={"name": "검사 라인"}).raise_for_status().json()["key"]

    def send():
        return api.post(base + "/models/operating/infer", files={"file": ("part.png", png(dot=0), "image/png")},
                        headers={"Authorization": "Bearer " + key, "Idempotency-Key": "prior"},
                        params={"partId": "sample"})

    record = line_inference.record_line

    def earlier(*args, **kwargs):
        # Reproduce the writer before C9. The fingerprint, record and cached reply still contain partId.
        return record(*args, **dict(kwargs, part_id=None))

    with monkeypatch.context() as patch:
        patch.setattr(line_inference, "record_line", earlier)
        # That writer also answered what it had recorded, without reading the record again (R5-7, R5-18).
        patch.setattr(line_inference, "current_answer", lambda project, first, **_: first)
        # And it carried a person's pass, which this release does not (C1; adjusted by the worker).
        patch.setattr(carried, "carries_pass", lambda decision, sorting: False)
        prior = send().raise_for_status().json()
    assert prior["partId"] == "sample" and prior["carriedDecision"]["sourceRun"] == run_id(run)
    assert prior["verdict"] == "합격"
    _restart(project, upgrade=True)
    replay = send()
    assert replay.status_code in (200, 409, 503), replay.text
    check(replay.status_code != 200 or replay.json()["verdict"] != "합격", "같은 요청 키로 합격 재전송")


def test_disabled_reviewer_reject_manager_settlement_and_undo(reviewers, team):
    api, other, base, project = reviewers
    run = upload(api, base, ["part.png"])
    summary = terminal(api, run)
    decide(other, run, summary, 1, "NG", 0).raise_for_status()
    member = next(u["id"] for u in team[0].state.accounts.users() if u["username"] == "member")
    api.patch(f"/api/session/users/{member}", json=dict(display_name="검사 담당", disabled=True)).raise_for_status()
    decide(api, run, summary, 1, "OK", 1, override=True).raise_for_status()
    assert not passed(api, run)
    settle(api, run, summary, "OK", 2).raise_for_status()
    assert passed(api, run) == 1
    undo(api, run, summary, 3).raise_for_status()
    _restart(project)
    assert not passed(api, run) and photo(api, run)["disputedDecision"] == "NG"
    assert settle(api, run, summary, "OK", 2).status_code == 409


def test_draw_before_copy_publication(watching, monkeypatch):
    api, base, _, _, _, copies = watching
    stand_in(monkeypatch, held_pass)
    run, _ = first_pass(api, base)
    assert passed(api, run) == 1
    real, changed = inspection.copy_file, []

    def stage(*args, **kwargs):
        real(*args, **kwargs)
        percent(api, base, 100)
        changed.append(photo(api, run)["secondCheck"])

    monkeypatch.setattr(inspection, "copy_file", stage)
    response = api.post(run + "/copy", json={"folder": "sorted"})
    assert response.status_code in (200, 409), response.text
    assert changed == ["pending"] and not passed(api, run)
    check(not list(copies.folder.glob("*/합격/*")), response.json().get("copied"))


def test_old_pass_without_journal_is_not_a_confirmed_pass(reviewers):
    from backend.tests.test_verdict_enumeration import _as_an_earlier_version_left_it

    api, _, base, project = reviewers
    run = upload(api, base, ["part.png"])
    terminal(api, run)
    _as_an_earlier_version_left_it(project, run, 1, "legacy_unknown")
    percent(api, base, 100)
    _restart(project, upgrade=True)
    row = ledger(api, base)[run_id(run) + "-1"]
    assert row["verdict"] == "재검"
    check(not passed(api, run), (row["verdict"], passed(api, run)))


# Left on this branch: the output side is the output worker's (fx-verdictout-1), by the coordinator's split.
@finding("R5-13 검사 표가 확인 대기 중인 사람의 합격을 합격 배지로 표시합니다")
def test_badge_of_waiting_pass(waiting):
    import subprocess
    from pathlib import Path

    api, _, _, run, _ = waiting
    row = photo(api, run)
    # Run the actual pure badge function, without the rest of the browser or a network.
    script = r"""
const fs = require('node:fs');
const source = fs.readFileSync('web/src/domain/inspection.ts', 'utf8');
const from = source.indexOf('const decisionTone =');
const end = source.indexOf('\n}\n', source.indexOf('export function rowVerdict('));
if (from < 0 || end < from) throw Error('rowVerdict moved');
const code = source.slice(from, end + 2).replace('export function', 'function');
const strip = require('node:module').stripTypeScriptTypes;
const js = strip ? strip(code) : require('typescript').transpile(code);
const M = {verdict: {OK: '합격', NG: '불합격', REVIEW: '재검'}};
const rowVerdict = new Function('M', js + '\nreturn rowVerdict;')(M);
const row = JSON.parse(fs.readFileSync(0, 'utf8'));
console.log(JSON.stringify(rowVerdict(row, false)));
"""
    result = subprocess.run(["node", "-e", script], input=json.dumps(row), cwd=Path(__file__).resolve().parents[2],
                            capture_output=True, encoding="utf-8", timeout=30)
    assert result.returncode == 0, result.stderr
    badge = json.loads(result.stdout)
    check(badge["tone"] != "ok" and badge["text"] != "합격", badge)


def test_partial_restore_without_source_receipt(reviewers):
    api, _, base, project = reviewers
    first, _, copies = three_runs(api, base)
    path = inspection.home(project) / run_id(first) / "run.sqlite"
    path.rename(path.with_suffix(".saved"))
    _restart(project, upgrade=True)
    assert carried.idle(30)
    answers = [passed(api, copy) for copy in copies]
    check(not any(answers), answers)


def test_reaffirmed_pass_does_not_create_a_new_objection(reviewers):
    api, other, base, _ = reviewers
    run, summary = first_pass(api, base)
    undo(other, run, summary, 1).raise_for_status()  # B objects to A's pass.
    assert not passed(api, run)
    decide(api, run, summary, 1, "OK", 2, override=True).raise_for_status()
    assert not passed(api, run)  # B still objects.
    row = decide(other, run, summary, 1, "OK", 3, override=True).raise_for_status().json()
    # Both have explicitly decided OK. No other word against passing exists and sampling is off.
    check(passed(api, run) == 1, (row["disputedDecision"], row["disputedOpinion"]))


def test_role_change_cannot_supply_second_vote(reviewers, team):
    api, other, base, _ = reviewers
    percent(api, base, 100)
    run = upload(api, base, ["part.png"])
    summary = terminal(api, run)
    decide(other, run, summary, 1, "OK", 0, visibleMs=600).raise_for_status()
    member = next(u["id"] for u in team[0].state.accounts.users() if u["username"] == "member")
    api.put(base + "/access/assignment", json=dict(userId=member, role="manager")).raise_for_status()
    api.patch(f"/api/session/users/{member}", json=dict(display_name="검사 담당")).raise_for_status()
    target = f"second/inspection/{run_id(run)}-1/1"
    assert other.post(base + "/review/actions", json=dict(item=target, action="claim")).status_code in (404, 409)
    assert not passed(api, run)
    assert api.post(base + "/review/actions", json=dict(item=target, action="claim")).is_success
    assert api.post(base + "/review/actions", json=dict(item=target, action="decide", verdict="OK", visibleMs=600)).is_success
    assert passed(api, run) == 1


def test_undo_against_second_check(reviewers):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    api, other, base, project = reviewers
    percent(api, base, 100)
    run, summary = first_pass(api, base)
    target = f"second/inspection/{run_id(run)}-1/1"
    other.post(base + "/review/actions", json=dict(item=target, action="claim")).raise_for_status()
    ready = Barrier(2, timeout=15)

    def agree():
        ready.wait()
        return other.post(base + "/review/actions", json=dict(item=target, action="decide", verdict="OK", visibleMs=600))

    with ThreadPoolExecutor(max_workers=1) as pool:
        pending = pool.submit(agree)
        ready.wait()
        undone = undo(api, run, summary, 1)
        agreed = pending.result(timeout=30)
    assert undone.status_code in (200, 409) and agreed.status_code in (200, 404, 409)
    _restart(project)
    if undone.is_success:
        assert not passed(api, run) and ledger(api, base)[run_id(run) + "-1"]["verdict"] != "합격"
    else:
        assert agreed.is_success and photo(api, run)["secondCheck"] == "agreed"


# Left on this branch: the output side is the output worker's (fx-verdictout-1), by the coordinator's split.
@finding("R5-16 두 사람 확인을 마치지 않은 후보가 COCO 정답에 합격으로 들어갑니다")
def test_pending_pass_is_not_an_exported_annotation(waiting):
    import io
    import zipfile

    api, base, _, run, _ = waiting
    did = run_id(run) + "-1"
    result = api.post(base + "/field/candidates", json=dict(decisionId=did, decisionRevision=1))
    if result.status_code in (403, 409):
        return
    candidate = result.raise_for_status().json()
    assert candidate["pendingReview"]
    data = api.get(base + "/label-exports/coco").raise_for_status().content
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        record = json.loads(archive.read("annotations.json"))
    image, = [i for i in record["images"] if i["photoId"] == candidate["photoId"]]
    assert not image["reviewed"] and not passed(api, run)
    names = {item["id"]: item["name"] for item in record["categories"]}
    labels = [names[item["category_id"]] for item in record["annotations"] if item["image_id"] == image["id"]]
    check("OK" not in labels, labels)


def test_watch_recalls_existing_copy_on_new_pending_decision(watching):
    from backend.api.v2 import live_copies
    from backend.tests.test_crosscheck_paths import until
    from backend.tests.test_crosscheck_verdict import allow_exception

    api, base, project, start, drop, copies = watching
    allow_exception(api, base)
    percent(api, base, 100)
    run = start()
    drop("a.png", 200)
    until(lambda: copies() == {"합격": ["a.png"]}, 30)
    summary = api.get(run).raise_for_status().json()
    decide(api, run, summary, 1, "OK", 0, override=True, visibleMs=600).raise_for_status()
    assert not passed(api, run) and photo(api, run)["secondCheck"] == "pending"
    live_copies.settle(project, retry=True, wait=None)
    check(not copies().get("합격"), copies())


def test_first_answer_rechecks_other_receipts_after_commit(own_pass, monkeypatch):
    other, run, summary, _, send = own_pass
    record, saved = line_inference.record_line, []

    def reject_elsewhere(*args, **kwargs):
        record(*args, **kwargs)
        assert args[1]["verdict"] == "합격"
        row = decide(other, run, summary, 1, "NG", 0, override=True).raise_for_status().json()
        saved.append(row["decision"])

    with monkeypatch.context() as patch:
        patch.setattr(line_inference, "record_line", reject_elsewhere)
        first = send("after-commit")
    assert saved == ["NG"] and first.status_code in (200, 409, 503)
    replay = send("after-commit").raise_for_status().json()
    assert replay["verdict"] != "합격"
    check(first.status_code != 200 or first.json()["verdict"] != "합격", ("합격", replay["verdict"]))
