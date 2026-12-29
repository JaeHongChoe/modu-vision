"""A person's decision is repeated only while every current human decision on the photo agrees.

The fixes for cross-check findings V-1 and V-2 (docs/rebuild/crosscheck-verdict-2026-12-17.md): changing
or undoing a decision returns every inspection that repeated it to review, conflicting decisions are never
repeated, data stored by an earlier version is corrected once on upgrade, and the line answers from the
current decisions only. Inference is the only thing replaced by a stand-in.
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
import subprocess
import sys
import time
from pathlib import Path

import pytest

from backend import team_upgrade_precheck
from backend.api.v2 import carried, decision_records, line_answers, line_inference, store
from backend.api.v2.decision_reasons import MESSAGES
from backend.tests.test_api_v2 import png, server  # noqa: F401  (fixture)
from backend.tests.test_crosscheck_verdict import (
    decide, goodbad, held_pass, passed, stand_in, terminal, upload)
from backend.tests.test_team_server import login, team  # noqa: F401  (fixture)

pytestmark = pytest.mark.usefixtures("line_passes")  # the pass path, which the product does not release yet


def photo(api, run, pid=1):
    return next(p for p in api.get(run + "/photos").json()["items"] if p["id"] == pid)


def trends(api, base):
    for _ in range(200):
        data = api.get(base + "/operation-trends?days=2").json()
        if not data.get("preparing"):
            return data["totals"]
        time.sleep(.05)
    raise AssertionError(data)


def ledger(api, base):
    return {r["decisionId"]: r for r in api.get(base + "/decisions?limit=1000").json()["items"]}


def run_id(run):
    return run.rsplit("/", 1)[1]


def other(api, base):
    """An inspection of a different photo (other pixels, another name)."""
    sent = api.post(base + "/models/model/inspections/upload",
                    files=[("files", ("other.png", png(dot=5), "image/png"))])
    assert sent.status_code == 202, sent.text
    return base + "/inspections/" + sent.json()["id"]


def three_runs(api, base):
    """One confirmed pass and two later inspections of the same photo. No pass is carried (C1, round 6): each
    later inspection has its own verdict, which with a held model pass waits for a person, and names no source.
    (Before C1 they repeated the pass; the tests built on that now assert this safe outcome.)"""
    first = upload(api, base, ["part.png"])
    summary = terminal(api, first)
    assert decide(api, first, summary, 1, "OK", 0).status_code == 200
    copies = []
    for _ in range(2):
        copies.append(upload(api, base, ["part.png"]))
        terminal(api, copies[-1])
        row = photo(api, copies[-1])
        assert passed(api, copies[-1]) == 0 and row["decision"] is None and row["decisionSourceRun"] is None, row
    return first, summary, copies


def test_reversal_returns_every_copy_and_corrects_records_counts_and_yield(server, monkeypatch):  # noqa: F811
    # C1: the later inspections never took the pass over, so reversing the first changes only the first. Kept,
    # asserting the safe outcome: the later inspections wait for a person before and after, and nothing is queued.
    app, api = server
    _, base, project = goodbad(app, api, "번복 뒤 복사본")
    stand_in(monkeypatch, held_pass)
    first, summary, copies = three_runs(api, base)
    before = trends(api, base)
    assert (before["passed"], before["failed"], before["pending"]) == (1, 0, 2), before
    assert decide(api, first, summary, 1, "NG", 1, override=True).status_code == 200
    after = trends(api, base)
    assert (after["passed"], after["failed"], after["pending"]) == (0, 1, 2)
    # Two pass candidates wait: one reject alone is no yield of 0 %.
    assert (after["candidates"], after["yieldRate"]) == (2, None)
    records = ledger(api, base)
    for run in copies:
        status = api.get(run).json()
        assert status["counts"].get("OK", 0) == 0 and status["reviewCount"] == 1
        row = photo(api, run)
        assert row["decision"] is None and row["decisionSourceRun"] is None and row["previousDecision"] is None
        assert records[f"{run_id(run)}-1"]["verdict"] == "재검"
    # The reviewer decides a waiting photo like any other.
    again = copies[0]
    assert decide(api, again, api.get(again).json(), 1, "NG", 0).status_code == 200
    assert photo(api, again)["decision"] == "NG"
    with decision_records.connection(store.v2_dir(project)) as db:
        assert db.execute("select count(*) from mes.carry_pending").fetchone()[0] == 0
        assert db.execute("select count(*) from mes.photo_copies").fetchone()[0] == 0
    assert trends(api, base)["passed"] == 0


def test_conflicting_decisions_return_copies_and_name_the_reject(server, monkeypatch):  # noqa: F811
    app, api = server
    _, base, _ = goodbad(app, api, "서로 다른 판정")
    stand_in(monkeypatch, held_pass)
    first, summary, (second, third) = three_runs(api, base)
    # A person looks at the photo waiting in the second inspection and rejects it there (C1: it had no repeated
    # pass to change, so this is its first decision). The first inspection still says pass: two people's
    # decisions on one photo now differ.
    assert decide(api, second, api.get(second).json(), 1, "NG", 0).status_code == 200
    row = photo(api, third)
    assert row["decision"] is None and row["verdict"] == "REVIEW", row  # it waited for a person and still does
    reject = dict(sourceRun=run_id(second), sourcePhotoId=1, sourceSorting=False, decision="NG")
    assert passed(api, third) == 0
    # The person who passed the first photo did not know of the defect: they are asked again, and it is no pass until
    # they have answered. What they decided stays in its history.
    assert carried.idle(30)
    row = photo(api, first)
    assert row["decision"] is None and row["needsReview"] and row["returnedFor"] == "conflicting_decisions"
    assert row["previousDecision"] == reject and passed(api, first) == 0
    fourth = upload(api, base, ["part.png"])
    terminal(api, fourth)
    row = photo(api, fourth)
    # Only the reject stands now (the first photo waits for its person's new answer): it is repeated, a pass never is.
    assert row["decision"] == "NG" and row["decisionSourceRun"] == run_id(second) and passed(api, fourth) == 0, row
    # The first inspection is corrected: everyone now says reject. The photo already waiting is not decided for the
    # reviewer.
    assert decide(api, first, summary, 1, "NG", photo(api, first)["decisionRevision"], override=True).status_code == 200
    assert photo(api, third)["verdict"] == "REVIEW" and photo(api, fourth)["decision"] == "NG"
    assert decide(api, third, api.get(third).json(), 1, "NG", 0).status_code == 200
    # With every hold closed and one word from the people, the reject is repeated again.
    fifth = upload(api, base, ["part.png"])
    terminal(api, fifth)
    row = photo(api, fifth)
    assert row["decision"] == "NG" and not row["needsReview"] and passed(api, fifth) == 0


def test_a_reject_given_by_mistake_on_a_repeat_is_corrected_with_one_answer(server, monkeypatch):  # noqa: F811
    """The reject sent the original back to a person as well. Its author's pass here is then their own decision: it
    stands at once, and falls when somebody rejects the picture after it."""
    app, api = server
    _, base, _ = goodbad(app, api, "반복 사진에서 고친 판정")
    stand_in(monkeypatch, held_pass)
    first, summary, (second, third) = three_runs(api, base)
    assert decide(api, second, api.get(second).json(), 1, "NG", 0).status_code == 200
    assert carried.idle(30) and passed(api, first) == passed(api, second) == passed(api, third) == 0
    assert decide(api, second, api.get(second).json(), 1, "OK", 1, override=True).status_code == 200
    assert carried.idle(30)
    row = photo(api, second)
    assert row["decision"] == "OK" and not row["needsReview"] and passed(api, second) == 1, row
    assert passed(api, first) == passed(api, third) == 0   # each waits for its own answer
    assert decide(api, first, summary, 1, "NG", photo(api, first)["decisionRevision"], override=True).status_code == 200
    assert carried.idle(30) and passed(api, second) == 0
    assert photo(api, second)["returnedFor"] == "conflicting_decisions"


def test_a_later_pass_does_not_lift_a_standing_reject(server, monkeypatch):  # noqa: F811
    app, api = server
    _, base, _ = goodbad(app, api, "불합격 뒤 합격")
    stand_in(monkeypatch, held_pass)
    first = upload(api, base, ["part.png"])
    assert decide(api, first, terminal(api, first), 1, "NG", 0).status_code == 200
    second = upload(api, base, ["part.png"])
    two = terminal(api, second)
    assert photo(api, second)["decision"] == "NG"  # the reject is repeated
    # Someone passes it in the second inspection without changing the first.
    assert decide(api, second, two, 1, "OK", 1).status_code == 200
    third = upload(api, base, ["part.png"])
    terminal(api, third)
    assert passed(api, third) == 0 and photo(api, third)["returnedFor"] == "conflicting_decisions"


def legacy(project, run):
    """Make a stored decision look as an earlier version left it: without its place in the order."""
    with sqlite3.connect(Path(project["project_dir"]) / "v2/inspections" / run_id(run) / "run.sqlite") as db:
        details = json.loads(db.execute("select details from evidence where pid=1").fetchone()[0])
        details.pop("decisionSeq", None)
        db.execute("update evidence set details=? where pid=1", (json.dumps(details),))


def forget_index(project):
    with decision_records.connection(store.v2_dir(project)) as db:
        for table in ("photo_decisions", "photo_copies", "carry_pending", "carry_runs", "carry_index"):
            db.execute(f"delete from mes.{table}")
    carried._built.clear()


def as_an_earlier_release_answered(earlier):
    """A line pass that repeats a person's pass, as releases before C1 answered it: no rule against it was asked, when the
    record was written or at the last look before the answer, and passes left the line route."""
    earlier.setattr(line_answers, "PASS_RELEASED", True)
    earlier.setattr(carried, "carries_pass", lambda decision, sorting: False)
    earlier.setattr(line_inference, "_pass_refused", lambda *_, **__: None)


def earlier_runs(api, base, monkeypatch):
    """``three_runs`` as an earlier release left it: the two later inspections repeated the person's pass
    (simulated by letting a pass be carried; C1, round 6, ended that)."""
    with monkeypatch.context() as earlier:
        earlier.setattr(carried, "carries_pass", lambda decision, sorting: False)
        first = upload(api, base, ["part.png"])
        summary = terminal(api, first)
        assert decide(api, first, summary, 1, "OK", 0).status_code == 200
        copies = []
        for _ in range(2):
            copies.append(upload(api, base, ["part.png"]))
            terminal(api, copies[-1])
            assert passed(api, copies[-1]) == 1 and photo(api, copies[-1])["decisionSourceRun"] == run_id(first)
    return first, summary, copies


def test_upgrade_returns_stale_stored_copies_once_and_reports_the_count(server, monkeypatch):  # noqa: F811
    # C1 (round 6): no pass is carried. At the upgrade every pass an earlier release carried becomes a re-check
    # (``carried_pass_ended``), the stale ones and the one whose original still stands (``kept_copy``; before
    # C1 it was left alone). The precheck counts all three, and the operation status reports them once.
    app, api = server
    _, base, project = goodbad(app, api, "이전 판의 이어받은 합격")
    stand_in(monkeypatch, held_pass)
    first, _, copies = earlier_runs(api, base, monkeypatch)
    kept = other(api, base)
    assert decide(api, kept, terminal(api, kept), 1, "OK", 0).status_code == 200
    with monkeypatch.context() as earlier:
        earlier.setattr(carried, "carries_pass", lambda decision, sorting: False)
        kept_copy = other(api, base)
        terminal(api, kept_copy)
        assert passed(api, kept_copy) == 1 and photo(api, kept_copy)["decisionSourceRun"] == run_id(kept)
        # The earlier version changed the original without telling the inspections that repeated it.
        earlier.setattr(carried, "reindex", lambda *args, **kwargs: None)
        earlier.setattr(carried, "flush", lambda *args, **kwargs: 0)
        assert decide(api, first, api.get(first).json(), 1, "NG", 1, override=True).status_code == 200
    assert [passed(api, run) for run in copies] == [1, 1]
    legacy(project, first)
    legacy(project, kept)
    forget_index(project)
    folder = Path(project["project_dir"])
    assert folder.parent.name == "projects"
    files = {p: hashlib.sha256(p.read_bytes()).hexdigest() for p in folder.rglob("*") if p.is_file()}
    script = Path(team_upgrade_precheck.__file__).read_text(encoding="utf-8")
    checked = subprocess.run([sys.executable, "-I", "-", str(folder.parent.parent)], input=script,
                             capture_output=True, text=True, timeout=60)
    assert checked.returncode == 0, checked.stderr
    lines = [text for text in checked.stderr.splitlines() if "이어받은 판정 재검 예정" in text and folder.name in text]
    assert len(lines) == 1, checked.stderr
    line, = lines
    assert "| 3장 |" in line
    assert {p: hashlib.sha256(p.read_bytes()).hexdigest() for p in folder.rglob("*") if p.is_file()} == files
    assert passed(api, copies[0]) == 0  # the first request already waits for the comparison
    status = api.get(base + "/operations-status").json()
    assert status["returnedInheritedDecisions"]["count"] == 3 and status["returnedInheritedDecisions"]["at"]
    # S60. Each of the three photos is named with its inspection.
    assert {(item["run"], item["photoId"], item["name"]) for item in status["returnedInheritedDecisions"]["items"]} == {
        *((run_id(run), 1, "part.png") for run in copies), (run_id(kept_copy), 1, "other.png")}
    for run in copies + [kept_copy]:
        row = photo(api, run)
        assert passed(api, run) == 0 and row["needsReview"] and row["returnedFor"] == "carried_pass_ended", row
    # The home screen gives the reason the inspection gives, and says that it is the reason of all of them.
    waiting, = [item for item in api.get(base + "/review", params=dict(summary="true")).json()["items"]
                if item["kind"] == "blocked"]
    assert (waiting["reason"], waiting["reasonText"]) == ("carried_pass_ended", MESSAGES["carried_pass_ended"]), waiting
    assert (waiting["group"]["total"], waiting["group"]["sameReason"]) == (3, True), waiting
    assert waiting["reasonText"] == row["reasonMessage"]
    totals = trends(api, base)
    assert (totals["passed"], totals["pending"]) == (1, 3)  # kept is a person's own pass; first is now a reject
    # A restart reads the stored index: nothing is counted or returned twice.
    carried._built.clear()
    assert api.get(base + "/operations-status").json()["returnedInheritedDecisions"]["count"] == 3
    # A new inspection of that photo passes nothing: it waits with the returned photos, naming the reject.
    later = upload(api, base, ["part.png"])
    terminal(api, later)
    row = photo(api, later)
    assert passed(api, later) == 0 and row["decision"] is None and row["needsReview"]
    assert row["previousDecision"]["decision"] == "NG" and row["previousDecision"]["sourceRun"] == run_id(first)


def test_upgrade_with_nothing_stale_reports_nothing(server, monkeypatch):  # noqa: F811
    # C1 (round 6): a carried pass is never "nothing stale" now (the upgrade test above returns one whose
    # original stands). The scenario stays with what is still carried, a reject: repeats of a reject that still
    # stands are left as they are, and nothing is reported.
    app, api = server
    _, base, project = goodbad(app, api, "이전 판의 온전한 판정")
    stand_in(monkeypatch, held_pass)
    first = upload(api, base, ["part.png"])
    assert decide(api, first, terminal(api, first), 1, "NG", 0).status_code == 200
    copies = []
    for _ in range(2):
        copies.append(upload(api, base, ["part.png"]))
        terminal(api, copies[-1])
    assert [photo(api, run)["decision"] for run in copies] == ["NG", "NG"]
    legacy(project, first)
    forget_index(project)
    assert team_upgrade_precheck.unsupported_copies(
        team_upgrade_precheck.inspection_rows(Path(project["project_dir"]))) == []
    assert api.get(base + "/operations-status").json().get("returnedInheritedDecisions") is None
    for run in copies:
        row = photo(api, run)
        assert row["decision"] == "NG" and row["decisionSourceRun"] == run_id(first) and not row["needsReview"], row


def test_precheck_applies_the_same_rule_as_the_server():
    def row(run, pid, decision, pixels="p", source=None, source_pid=None, **more):
        return dict(dict(run=run, pid=pid, decision=decision, pixels=pixels, source_run=source,
                         source_pid=source_pid, held=False, trial=False, sorting=False), **more)

    stale = team_upgrade_precheck.unsupported_copies
    ended = [("b", 1, "carried_pass_ended")]
    # C1 (round 6): a repeat of a pass is returned in any case, whatever its original says now (the server:
    # carried.supported and end_carried_passes). Before C1 the first and fourth of these were left alone.
    original = row("a", 1, "OK")
    assert stale([original, row("b", 1, "OK", source="a", source_pid=1)]) == ended
    assert stale([row("a", 1, "NG"), row("b", 1, "OK", source="a", source_pid=1)]) == ended
    assert stale([row("a", 1, None), row("b", 1, "OK", source="a", source_pid=1)]) == ended  # undone
    assert stale([original, row("b", 1, "OK", source="a")]) == ended
    assert stale([original, row("c", 4, "NG", trial=True), row("b", 1, "OK", source="a", source_pid=1)]) == ended
    # In sorting no category is a reject: every repeat there ends as a pass would.
    assert stale([row("a", 1, "OK", sorting=True), row("c", 4, "NG", sorting=True),
                  row("b", 1, "OK", source="a", source_pid=1, sorting=True)]) == ended
    assert stale([row("b", 1, "OK", source="gone", source_pid=1)]) == ended
    # A repeat of a reject stands while its original says the same and no other person's word on the pixels
    # differs. A copy stored before photo numbers were kept is matched by its pixels.
    reject = row("a", 1, "NG")
    assert stale([reject, row("b", 1, "NG", source="a", source_pid=1)]) == []
    assert stale([reject, row("b", 1, "NG", source="a")]) == []
    assert stale([original, row("b", 1, "NG", source="a", source_pid=1)]) == [("b", 1, "source_decision_changed")]
    assert stale([row("a", 1, None), row("b", 1, "NG", source="a", source_pid=1)]) == [
        ("b", 1, "source_decision_changed")]  # undone
    assert stale([original, row("b", 1, "NG", source="a")]) == [("b", 1, "source_decision_changed")]
    # Another person's pass on the same pixels in the same use is a conflict; a trial pass says nothing
    # about production.
    assert stale([reject, row("c", 4, "OK"), row("b", 1, "NG", source="a", source_pid=1)]) == [
        ("b", 1, "conflicting_decisions")]
    assert stale([reject, row("c", 4, "OK", trial=True), row("b", 1, "NG", source="a", source_pid=1)]) == []
    # An inspection that no longer exists cannot be compared; a photo already waiting is not counted.
    assert stale([row("b", 1, "NG", source="gone", source_pid=1)]) == []
    assert stale([original, row("b", 1, "NG", source="a", source_pid=1, held=True)]) == []
    assert stale([original, row("b", 1, "OK", source="a", source_pid=1, held=True)]) == []


def test_order_of_decisions_is_their_sequence_and_a_tie_is_a_reject(tmp_path):
    project = dict(project_dir=str(tmp_path), id="p")
    (tmp_path / "v2").mkdir()
    use = dict(trial=False, sorting=False)

    def decided(db, run, pixels, name, decision, **how):
        # What stands on the photo after a person's action, written to the index by the one rule (index_rows).
        how = dict(use, **how)
        seq = carried.next_seq(db)
        out = dict(decision=decision, needsReview=False, sourceRun=None, decisionSeq=seq, sorting=how["sorting"],
                   disputedDecision=None)
        carried.reindex(project, db, run, 1, name, out, dict(pixels=pixels, fingerprint="f-" + pixels),
                        trial=how["trial"])
        return seq

    with decision_records.connection(tmp_path / "v2") as db:
        db.execute("insert into mes.carry_index values(1,?,0,0,null)", (carried.VERSION,))
        assert carried.standing(db, "a", "x.png", fingerprint="f-a", **use)["kind"] is None
        assert decided(db, "r1", "a", "x.png", "OK") == 1
        found = carried.standing(db, "a", "x.png", fingerprint="f-a", **use)
        assert (found["kind"], found["decision"], found["row"]["run"]) == ("carry", "OK", "r1")
        # Other evidence for the same pixels (another model): nothing is repeated, nothing is held.
        assert carried.standing(db, "a", "x.png", fingerprint="other", **use)["kind"] is None
        # The same file name with different content was rejected later: the photo is held.
        assert decided(db, "r2", "b", "x.png", "NG") == 2
        found = carried.standing(db, "a", "x.png", fingerprint="f-a", **use)
        assert (found["kind"], found["row"]["run"]) == ("reject", "r2")
        # Someone then decides exactly these pixels again: that is the later word.
        assert decided(db, "r3", "a", "x.png", "OK") == 3
        assert carried.standing(db, "a", "x.png", fingerprint="f-a", **use)["kind"] == "carry"
        # A trial pass is not repeated in production, but a trial reject holds production.
        assert carried.standing(db, "a", "y.png", fingerprint="f-a", trial=True, sorting=False)["kind"] is None
        decided(db, "r4", "c", "z.png", "NG", trial=True)
        assert carried.standing(db, "c", "z.png", fingerprint="f-c", **use)["kind"] == "reject"
        # An undo removes the person's word.
        decided(db, "r4", "c", "z.png", None, trial=True)
        assert carried.standing(db, "c", "z.png", fingerprint="f-c", **use)["kind"] is None
        # Decisions stored before the order was kept have none: a reject among them wins.
        db.execute("insert into mes.photo_decisions values('old1',1,'d','w.png','OK',0,0,0,'f-d')")
        db.execute("insert into mes.photo_decisions values('old2',1,'e','w.png','NG',0,0,0,'f-e')")
        found = carried.standing(db, "d", "w.png", fingerprint="f-d", **use)
        assert (found["kind"], found["row"]["run"]) == ("reject", "old2")
        # A deleted inspection no longer speaks.
        assert carried.standing(db, "d", "w.png", fingerprint="f-d", deleted={"old2"}, **use)["kind"] == "carry"


@pytest.mark.usefixtures("opened_release")
def test_line_replay_of_a_carried_pass_is_refused_after_the_reversal(team, monkeypatch):  # noqa: F811
    app, api = team
    api.headers.update(login(api, "admin"))
    _, base, _ = goodbad(app.state.core, api, "라인 재전송")
    stand_in(monkeypatch, held_pass)
    first = upload(api, base, ["part.png"])
    summary = terminal(api, first)
    assert decide(api, first, summary, 1, "OK", 0).status_code == 200
    key = api.post(base + "/inference-keys", json={"name": "검사 라인"}).json()["key"]

    def line(request_key):
        return api.post(base + "/models/operating/infer", files={"file": ("part.png", png(dot=0), "image/png")},
                        headers={"Authorization": "Bearer " + key, "Idempotency-Key": request_key})

    # C1 (round 6): the line is not answered with the person's pass (before C1: 합격 carried from the first
    # inspection, and its replay was refused after the reversal). The answer is the model's held pass, a
    # re-check, and stays one when sent again, before and after the reversal.
    answer = line("part-1")
    assert answer.status_code == 200 and answer.json()["verdict"] == "재검", answer.text
    assert answer.json().get("carriedDecision") is None
    assert line("part-1").json() == answer.json()  # an honest replay
    assert decide(api, first, summary, 1, "NG", 1, override=True).status_code == 200
    again = line("part-1")
    assert again.status_code == 200 and again.json() == answer.json(), again.text
    fresh = line("part-2")
    assert fresh.status_code == 200 and fresh.json()["verdict"] == "불합격", fresh.text  # the reject is carried
