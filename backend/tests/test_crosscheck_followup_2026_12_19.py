"""Follow-up of the cross-check review after the real-data fixes were merged (2026-12-19).

- An undo is a moment at which a result becomes a pass again: the pass invariant of the task type is asked
  there too, next to the carried-decision rules. The stricter one wins.
- The first start after an upgrade or a restore reads every inspection again. The service starts without
  waiting for a long reading; the project answers "not ready" with its progress until it is done.
- A line record whose kept photo cannot be read is decided exactly like one whose photo was not kept.

Inference is the only thing replaced by a stand-in.
"""
from __future__ import annotations

import json
import threading

import pytest

from backend.api.v2 import carried, decision_records, inspection, line_inference, store
from backend.tests.line_photos import damage, lose
from backend.tests.test_api_v2 import png, server  # noqa: F401  (fixture)
from backend.tests.test_carried_decisions import forget_index, ledger, photo, run_id, three_runs
from backend.tests.test_crosscheck_paths import line_pass, listed, two_people, until  # noqa: F401  (fixture)
from backend.tests.test_crosscheck_verdict import stored_evaluation_pass  # noqa: F401  (autouse fixture)
from backend.tests.test_crosscheck_verdict import (
    allow_exception, decide, goodbad, held_pass, model_pass, passed, stand_in, terminal, upload)
from backend.tests.test_review_verdict_fixes_2026_12_18 import closing_connection
from backend.tests.test_team_server import login, team  # noqa: F401  (fixture)

pytestmark = pytest.mark.usefixtures("line_passes")  # the pass path, which the product does not release yet


# ------------------------------------------------------------------ both rules at an undo, the stricter one winning

@pytest.mark.usefixtures("opened_release")
def test_a_line_undo_does_not_bring_back_a_pass_the_pass_invariant_does_not_allow(team, monkeypatch):  # noqa: F811
    app, api = team
    api.headers.update(login(api, "admin"))
    _, base, project = goodbad(app.state.core, api, "라인 되돌리기와 합격 불변식")
    stand_in(monkeypatch, model_pass)
    line_pass(project, monkeypatch, png(dot=1), "part-1")  # an automatic pass with its field assignment

    def stored():
        with decision_records.connection(store.v2_dir(project)) as db:
            return json.loads(db.execute("select body from mes.decisions where id='line-pass'").fetchone()[0])

    def confirm(revision, verdict, **statement):
        return api.put(base + "/line-decisions/line-pass/confirmation", json=dict(revision=revision, verdict=verdict, **statement))

    # A pass this version gave: confirming it and taking that back never leaves the automatic pass it was
    # (verdicts rule 4). The record waits for a person; its first answer stays on file as it was.
    # The list holds that pass now, so a good on it rests on the part itself (R15).
    assert ledger(api, base)["line-pass"]["verdict"] == "재검" and confirm(0, "OK").json()["code"] == "part_check_required"
    assert confirm(0, "OK", partChecked=True, note="부품을 직접 확인했습니다.").status_code == 200
    back = confirm(1, None)
    assert back.status_code == 200 and (back.json()["verdict"], back.json()["reasons"]) == ("재검", ["REVIEW"]), back.text
    record = stored()
    assert (record["initialVerdict"], record["humanVerdict"]) == ("합격", None)
    # Whether the first answer was an automatic pass is a fact of that answer; what stands now is the verdict.
    assert record["fieldAssignment"]["automaticPass"] is True
    # The same record as an earlier version stored it: passed under a manager's release. Nothing a person
    # does and takes back brings that pass back either.
    record["fieldAssignment"]["passAuthority"] = "manager_release"
    with decision_records.connection(store.v2_dir(project)) as db:
        db.execute("update mes.decisions set body=? where id='line-pass'", (json.dumps(record),))
    # It waits for a person among the records without a photo, and later undos come back here.
    waiting, = [item for item in api.get(base + "/review", params=dict(kind="line")).json()["items"]
                if item["id"] == "line/line-pass"]
    assert waiting["photoAvailable"] is False and waiting["reason"] == "REVIEW"
    assert confirm(2, "OK").status_code == 422  # no photo: a pass needs the statement that the part was checked
    assert confirm(2, "OK", partChecked=True, note="부품을 직접 확인했습니다.").status_code == 200
    back = confirm(3, None)
    assert back.status_code == 200 and back.json()["verdict"] == "재검", back.text


@pytest.mark.usefixtures("opened_release")
def test_an_inspection_undo_does_not_bring_back_a_pass_the_pass_invariant_does_not_allow(server, monkeypatch):  # noqa: F811
    app, api = server
    _, base, project = goodbad(app, api, "검사 되돌리기와 합격 불변식")
    stand_in(monkeypatch, model_pass)
    assert allow_exception(api, base).status_code == 200  # the stored evaluation lets the model pass by itself
    run = upload(api, base, ["a.png", "b.png"])
    summary = terminal(api, run)
    assert passed(api, run) == 2
    # Photo 2 as an earlier version stored it: passed under a manager's exception.
    with closing_connection(inspection.home(project) / run_id(run) / "run.sqlite") as db:
        result = json.loads(db.execute("select result from photos where id=2").fetchone()[0])
        result["passCriterion"] = dict(result.get("passCriterion") or {}, rule="manager_exception", reason="저장 평가 확인")
        db.execute("update photos set result=? where id=2", (json.dumps(result),))
        db.commit()
    for pid in (1, 2):
        assert decide(api, run, summary, pid, "OK", 0, override=True).status_code == 200  # a person confirms
        undone = api.delete(f"{run}/photos/{pid}/decision", params=dict(
            revision=photo(api, run, pid)["decisionRevision"], policyRevision=summary["policyRevision"]))
        assert undone.status_code == 200, undone.text  # ... and takes that back
    first, second = photo(api, run, 1), photo(api, run, 2)
    # After a person acted neither photo falls back to the model's automatic pass (verdicts rule 4): this
    # version's pass and the one the pass invariant no longer allows both wait for a person.
    assert first["decision"] is None and first["needsReview"] and first["returnedFor"] == "decision_undone", first
    assert second["decision"] is None and second["needsReview"], second
    assert passed(api, run) == 0


# ------------------------------------------------------------------ the check after an upgrade: not ready, with progress

def test_a_long_check_at_start_answers_not_ready_with_progress_and_resumes_when_done(server, monkeypatch):  # noqa: F811
    app, api = server
    pid, base, project = goodbad(app, api, "시작 확인 중에는 준비되지 않음")
    # Made before the wait is shortened below: its own first request waits for its (empty) check as in service.
    _, other_base, _ = goodbad(app, api, "확인 중이 아닌 프로젝트")
    stand_in(monkeypatch, held_pass)
    first, summary, copies = three_runs(api, base)
    forget_index(project)  # what an upgrade or a restore leaves: an index that does not follow the inspections
    gate, entered = threading.Event(), threading.Event()
    reread = carried._reread

    def slow(found, root, state):
        if found["id"] == project["id"]:
            entered.set()
            assert gate.wait(60)
        return reread(found, root, state)

    resumed = []
    resume = inspection.resume_inspections
    monkeypatch.setattr(carried, "_reread", slow)
    monkeypatch.setattr(carried, "START_WAIT_SECONDS", .2)
    monkeypatch.setattr(inspection, "resume_inspections", lambda app, request, found: (
        resumed.append((found["id"], gate.is_set())), resume(app, request, found))[1])
    try:
        inspection.recover_watches(app)  # the service starts, and does not wait for this project
        assert entered.wait(10)
        assert [row for row in resumed if row[0] == pid] == []  # its inspections do not resume yet
        assert carried.checking(project) == dict(done=0, total=3)
        for refused in (api.get(base), api.get(base + "/review"), api.get(first), api.get(base + "/decisions"),
                        api.post(base + "/models/model/inspections/upload", files=[("files", ("p.png", png(dot=9), "image/png"))]),
                        decide(api, first, summary, 1, "NG", 1, override=True)):
            assert refused.status_code == 503 and refused.json()["code"] == "upgrade_check_running", refused.text
            assert refused.json()["details"] == dict(done=0, total=3)
            assert "업그레이드 확인" in refused.json()["message"] and "0/3" in refused.json()["message"]
        # The one request of the project that answers: how far the check is.
        assert api.get(base + "/start-check").json() == dict(running=True, done=0, total=3)
        # Today names the project instead of showing its queue as empty.
        today = api.get(other_base + "/review", params=dict(summary=True, includeOtherProjects=True))
        assert today.status_code == 200 and today.json()["unavailable"].get(pid) == "upgrade_check_running", today.text
    finally:
        gate.set()
    until(lambda: not api.get(base + "/start-check").json()["running"], 30)
    until(lambda: [row for row in resumed if row[0] == pid] == [(pid, True)], 30)  # resumed once, after the check
    assert api.get(base + "/start-check").json() == dict(running=False, done=None, total=None)
    assert api.get(base).status_code == 200 and carried.checking(project) is None
    again = upload(api, base, ["part.png"])
    terminal(api, again)
    # C1 (round 6; adjusted by the worker): the person's pass is not repeated; the new inspection waits for a
    # person (before C1: a repeated pass naming the first inspection).
    assert passed(api, again) == 0 and photo(api, again)["decision"] is None
    assert photo(api, again)["decisionSourceRun"] is None


def test_an_ordinary_start_waits_for_the_check_and_never_answers_not_ready(server, monkeypatch):  # noqa: F811
    app, api = server
    pid, base, project = goodbad(app, api, "보통의 시작")
    stand_in(monkeypatch, held_pass)
    three_runs(api, base)
    forget_index(project)
    resumed = []
    resume = inspection.resume_inspections
    monkeypatch.setattr(inspection, "resume_inspections", lambda app, request, found: (
        resumed.append(found["id"]), resume(app, request, found))[1])
    inspection.recover_watches(app)
    # The check ended inside the start: the inspections resumed there and the first request is answered.
    assert resumed.count(pid) == 1 and carried.checking(project) is None
    assert api.get(base).status_code == 200
    assert api.get(base + "/start-check").json() == dict(running=False, done=None, total=None)


def test_a_check_an_inspection_starts_by_itself_never_answers_not_ready(server, monkeypatch):  # noqa: F811
    """Only the check of the service start closes the project. The first use of a project by a request or an
    inspection reads what it must and is waited for: a status read at that moment is answered."""
    app, api = server
    _, base, project = goodbad(app, api, "요청이 시작한 확인")
    stand_in(monkeypatch, held_pass)
    three_runs(api, base)
    forget_index(project)
    seen, reread = [], carried._reread

    def watched(found, root, state):
        if found["id"] == project["id"]:
            seen.append(carried.checking(project))
        return reread(found, root, state)

    monkeypatch.setattr(carried, "_reread", watched)
    run = upload(api, base, ["part.png"])  # its worker reads the inspections again before it judges
    terminal(api, run)
    assert seen and set(seen) == {None}, seen
    assert api.get(base).status_code == 200


def test_a_check_stopped_with_the_service_is_done_again_at_the_next_use(server, monkeypatch):  # noqa: F811
    app, api = server
    _, base, project = goodbad(app, api, "멈춘 확인은 다시 한다")
    stand_in(monkeypatch, held_pass)
    first, _, copies = three_runs(api, base)
    forget_index(project)
    read, reread = [], carried._reread
    monkeypatch.setattr(carried, "_reread", lambda found, root, state: (
        read.append(root.name) if found["id"] == project["id"] else None, reread(found, root, state))[1])
    stopping = iter([False, True])  # the service stops while the second inspection is about to be read
    with pytest.raises(carried.Stopped):
        carried.ensure(project, stop=lambda: next(stopping))
    assert len(read) == 1 and carried.checking(project) is None
    carried.ensure(project)  # nothing of the stopped reading counts: every inspection is read
    assert sorted(read[1:]) == sorted(run_id(run) for run in (first, *copies))
    assert api.get(base).status_code == 200


# ------------------------------------------------------------------ a kept photo that cannot be read

@pytest.mark.usefixtures("opened_release")
def test_a_record_whose_kept_photo_cannot_be_read_is_decided_like_one_without_a_photo(two_people):  # noqa: F811
    api, base, project, send, by, confirm, queued, stored = two_people
    sent = send("k-1")
    decision = sent["decisionId"]
    assert sent["verdict"] == "재검"
    url = f"{base}/line-decisions/{decision}/confirmation"
    by("member")
    item, = queued(decision)
    assert item["originalUrl"] and "photoAvailable" not in item and api.get(item["originalUrl"]).status_code == 200
    by("admin")
    # The kept bytes are damaged (the same size: nothing but reading them tells).
    digest = stored(decision)["photoHash"]
    damage(project, digest)
    assert api.get(item["originalUrl"]).status_code == 409  # the review screen cannot show it
    item, = queued(decision)  # ... and the list says so from then on
    assert item["photoAvailable"] is False and item["photoUnreadable"] is True and "originalUrl" not in item
    assert item["automaticResult"] and item["reasonText"]
    assert item["lineSender"]["name"] == "검사 라인" and len(item["lineSender"]["id"]) == 32
    assert api.get(base + "/review", params=dict(kind="line", summary=True)).json()["counts"] == {"lineWithoutPhoto": 1}
    statement = dict(partChecked=True, note="부품을 꺼내 표면을 직접 확인했습니다.")
    by("member")
    # A pass needs the statement that the part itself was checked, and a note.
    refused = confirm(decision, 0, "OK")
    assert refused.status_code == 422 and refused.json()["code"] == "part_check_required", refused.text
    assert refused.json()["message"] == line_inference.PART_CHECK_UNREADABLE
    passed_once = api.put(url, json=dict(revision=0, verdict="OK", **statement))
    assert passed_once.status_code == 200, passed_once.text
    # The second-person rule holds as for any line pass: it waits for a different person.
    assert (passed_once.json()["verdict"], passed_once.json()["reasons"]) == ("재검", ["second_check_pending"])
    assert queued(decision) == []
    same = api.put(url, json=dict(revision=1, verdict="OK", **statement))
    assert same.status_code == 409 and same.json()["code"] == "second_check_same_person", same.text
    by("admin")
    item, = queued(decision)
    assert item["photoUnreadable"] is True
    # The photo cannot be shown to the second person, and a statement does not take its place.
    for stated in (dict(), statement):
        second = api.put(url, json=dict(revision=1, verdict="OK", **stated))
        assert second.status_code == 422, second.text
        assert second.json()["code"] == ("photo_not_shown" if stated else "part_check_required"), second.text
    # Audit: the decision says that the photo could not be read and carries the statement. The list and the CSV show it.
    events = stored(decision)["overrideHistory"]
    assert [(event["actor"], event["photoUnreadable"], event["partChecked"], event["note"]) for event in events] == [
        ("member", True, True, statement["note"])]
    verdict, _, csv_verdict, _ = listed(api, base, decision)
    assert (verdict, csv_verdict) == ("재검", "재검")
    shown, = [row for row in api.get(base + "/decisions", params=dict(limit=1000)).json()["items"] if row["decisionId"] == decision]
    assert shown["partCheck"]["note"] == statement["note"]


@pytest.mark.usefixtures("opened_release")
def test_a_reject_of_a_record_whose_kept_photo_cannot_be_read_is_one_action(two_people):  # noqa: F811
    api, base, project, send, by, confirm, queued, stored = two_people
    decision = send("k-1")["decisionId"]
    lose(project, stored(decision)["photoHash"])
    item, = queued(decision)
    assert item["photoAvailable"] is False and item["photoUnreadable"] is True
    by("member")
    rejected = confirm(decision, 0, "NG")
    assert rejected.status_code == 200 and rejected.json()["verdict"] == "불합격", rejected.text
    event, = stored(decision)["overrideHistory"]
    assert event["photoUnreadable"] is True and "partChecked" not in event
    assert queued(decision) == []
