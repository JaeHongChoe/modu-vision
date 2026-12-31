"""Independent review of the verdict-safety fixes (docs/rebuild/review-verdict-fixes-2026-12-18.md).

Each test reproduces one finding of that review (RV-1 to RV-13). They were written as strict expected
failures; the findings are fixed, so they are ordinary tests now. Inference is the only thing replaced by
a stand-in; the inspection worker, carried-decision index, review, live copies, backup and restore and the
line routes run as shipped. The product rule decides every doubt: a defective part is never answered or
stored as a pass; extra review is acceptable.
"""
from __future__ import annotations

import io
import json
import sqlite3
import subprocess
import sys
import threading
import time
from contextlib import contextmanager
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from backend import team_upgrade_precheck
from backend.api.v2 import carried, inspection, live_copies, operation_trends
from backend.tests import opened_precheck
from backend.tests.line_photos import lose_all
from backend.tests.photo_shown import keep_line_photo, look_line
from backend.tests.test_api_v2 import png, server  # noqa: F401  (fixture)
from backend.tests.test_carried_decisions import (
    as_an_earlier_release_answered, earlier_runs, forget_index, ledger, legacy, other, photo, run_id, three_runs, trends)
from backend.tests.test_crosscheck_paths import line_pass, returns, sent_by_the_only_line, stop, until, watching  # noqa: F401  (fixture)
from backend.tests.test_crosscheck_verdict import stored_evaluation_pass  # noqa: F401  (autouse fixture)
from backend.tests.test_crosscheck_verdict import (
    allow_exception, decide, disagree, goodbad, held_pass, model_pass, passed, stand_in, terminal, upload)
from backend.tests.test_team_server import login, team  # noqa: F401  (fixture)

# The stops of a model's own pass and the pass path of the line are the subject; the product releases neither yet.
pytestmark = pytest.mark.usefixtures("line_passes", "opened_release")


# ------------------------------------------------------------------ RV-1: restore of a backup taken while people work

@pytest.mark.parametrize("where", ["copy", "original"])
def test_a_reject_made_while_a_backup_runs_still_holds_after_the_restore(tmp_path, monkeypatch, where):
    from backend import team_restore
    from backend.main import create_app

    def site(root):
        monkeypatch.setenv("VISION_AI_STUDIO_USER_DATA_DIR", str(root / "state"))
        app = create_app(project_dir=str(root / "projects"))
        return app, TestClient(app, headers={"X-Vision-Token": app.state.api_token})

    stand_in(monkeypatch, held_pass)
    root = tmp_path / "site"
    archive = tmp_path / "backup.tar.gz"
    app, client = site(root)
    with client as api:
        _, base, _ = goodbad(app, api, "백업 중의 불합격 " + where)
        first = upload(api, base, ["part.png"])
        summary = terminal(api, first)
        assert decide(api, first, summary, 1, "OK", 0).status_code == 200
        second = None
        if where == "copy":
            second = upload(api, base, ["part.png"])
            terminal(api, second)
            # C1 (round 6; adjusted by the worker): the person's pass is not repeated, the photo waits for a person
            # (before C1: a repeated pass, which the person then rejected).
            assert passed(api, second) == 0 and photo(api, second)["decision"] is None
        scrubbed, made = team_restore._scrubbed_copy, []

        @contextmanager
        def ledger_then_a_decision(path, statements, folder, prefix):
            with scrubbed(path, statements, folder, prefix) as copied:
                yield copied
            if path.name == "line-decisions.sqlite" and not made:
                # A person keeps working while the backup runs. The project's decision ledger (and the index
                # in it) is already in the archive; the inspection folders are archived after it.
                if where == "copy":
                    made.append(decide(api, second, api.get(second).json(), 1, "NG", 0).status_code)
                else:
                    made.append(decide(api, first, summary, 1, "NG", 1, override=True).status_code)

        monkeypatch.setattr(team_restore, "_scrubbed_copy", ledger_then_a_decision)
        team_restore.backup(root, archive)
        assert made == [200]
    until(lambda: not inspection._workers, 30)
    restored = tmp_path / "restored"
    team_restore.restore(restored, archive)
    app, client = site(restored)
    with client as api:
        rejected = second if where == "copy" else first
        assert photo(api, rejected)["decision"] == "NG"  # the restored inspection holds the person's reject
        # The same photo is inspected again after the restore, twice. A person rejected it, so it is no pass,
        # and each inspection finishes normally. The index is read from the restored inspections, so the
        # outcome is the one the people's decisions give: the reject is repeated, wherever it was given.
        results = []
        for _ in range(2):
            later = upload(api, base, ["part.png"])
            began = time.monotonic()
            finished = terminal(api, later)
            results.append((later.rsplit("/", 1)[1], finished["state"], round(time.monotonic() - began, 1)))
        for later, state, took in results:
            assert state in ("completed", "needs_review"), results
            row = photo(api, f"{base}/inspections/{later}")
            assert passed(api, f"{base}/inspections/{later}") == 0, row
            # The pass the rejected photo had repeated came before that reject: its photo went back to a person at
            # the start, and the reject is the one decision left to repeat.
            assert row["decision"] == "NG" and row["decisionSourceRun"] == run_id(rejected), row
            assert took < 10, results
    until(lambda: not inspection._workers, 30)


# ------------------------------------------------------------------ RV-2: a disagreement erases the reject everywhere else

def test_after_two_people_disagree_over_a_reject_a_new_inspection_does_not_pass_the_photo(server, monkeypatch):  # noqa: F811
    app, api = server
    _, base, _ = goodbad(app, api, "다른 의견 뒤의 새 검사")
    stand_in(monkeypatch, model_pass)
    assert allow_exception(api, base).status_code == 200  # the model may pass by itself (manager's exception)
    api.put(base + "/review/settings", json={"secondCheckPercent": 100}).raise_for_status()
    first = upload(api, base, ["part.png"])
    summary = terminal(api, first)
    again = upload(api, base, ["part.png"])  # the same photo inspected a second time before anyone looked
    terminal(api, again)
    assert passed(api, first) == 1 and passed(api, again) == 1  # the model's automatic passes
    with monkeypatch.context() as person:
        person.setattr(inspection, "actor", lambda request: "first")
        assert decide(api, first, summary, 1, "NG", 0, override=True).status_code == 200  # first person: defect
    disagree(api, base, vote="OK")  # second person: not a defect
    assert photo(api, first)["decision"] is None and photo(api, first)["needsReview"]  # V-6: the photo itself waits
    # Nobody has settled it. One person called the part defective; a new inspection must not pass it by itself.
    later = upload(api, base, ["part.png"])
    terminal(api, later)
    assert passed(api, later) == 0, photo(api, later)


# ------------------------------------------------------------------ RV-3: a line resend and a reject recorded elsewhere

def test_line_resend_does_not_answer_pass_after_a_person_rejected_the_same_photo(team, monkeypatch):  # noqa: F811
    app, api = team
    api.headers.update(login(api, "admin"))
    _, base, project = goodbad(app.state.core, api, "재전송과 검사의 불합격")
    stand_in(monkeypatch, model_pass)
    data = png(dot=0)
    first = line_pass(project, monkeypatch, data, "part-1")
    assert first["verdict"] == "합격" and first["fieldAssignment"]["automaticPass"]
    # The same picture is inspected in a folder inspection and a person rejects it there.
    run = upload(api, base, ["part.png"])  # png(dot=0): the same pixels as the line photo
    summary = terminal(api, run)
    assert decide(api, run, summary, 1, "NG", 0, override=True).status_code == 200
    key = api.post(base + "/inference-keys", json={"name": "검사 라인"}).json()["key"]
    sent_by_the_only_line(project)

    def send(request_key):
        return api.post(base + "/models/operating/infer", files={"file": ("part.png", data, "image/png")},
                        headers={"Authorization": "Bearer " + key, "Idempotency-Key": request_key})

    fresh = send("part-2")
    assert fresh.status_code == 200 and fresh.json()["verdict"] != "합격", fresh.text  # a new request is held
    # The first reply was lost and the line sends the same request again.
    resent = send("part-1")
    assert resent.status_code == 409 or resent.json()["verdict"] != "합격", resent.json()


# ------------------------------------------------------------------ RV-4: the upgrade count after an interruption

class PowerCut(Exception):
    pass


def test_an_upgrade_interrupted_after_the_index_is_written_still_reports_what_it_returned(server, monkeypatch):  # noqa: F811
    app, api = server
    _, base, project = goodbad(app, api, "중단된 갱신")
    stand_in(monkeypatch, held_pass)
    # C1 (round 6; adjusted by the worker): the repeats are made as an earlier release made them.
    first, _, copies = earlier_runs(api, base, monkeypatch)
    with monkeypatch.context() as earlier:  # the earlier version did not tell the repeats
        earlier.setattr(carried, "reindex", lambda *args, **kwargs: None)
        earlier.setattr(carried, "flush", lambda *args, **kwargs: 0)
        assert decide(api, first, api.get(first).json(), 1, "NG", 1, override=True).status_code == 200
    legacy(project, first)
    forget_index(project)
    with monkeypatch.context() as cut:
        # The server stops after the new index is committed and before the stale copies are returned.
        def stopped(*args, **kwargs):
            raise PowerCut()
        cut.setattr(carried, "flush", stopped)
        with pytest.raises(PowerCut):
            carried.ensure(project)
    carried._built.clear()  # the service starts again
    status = api.get(base + "/operations-status").json()
    assert [passed(api, run) for run in copies] == [0, 0]  # both copies are returned: the safety part holds
    assert (status["returnedInheritedDecisions"] or {}).get("count") == 2, status["returnedInheritedDecisions"]


# ------------------------------------------------------------------ RV-5: the precheck misses an undone original

def test_precheck_counts_stored_copies_of_an_undone_decision(server, monkeypatch):  # noqa: F811
    app, api = server
    _, base, project = goodbad(app, api, "이전 판의 취소")
    stand_in(monkeypatch, held_pass)
    # C1 (round 6; adjusted by the worker): the repeats are made as an earlier release made them.
    first, summary, copies = earlier_runs(api, base, monkeypatch)
    with monkeypatch.context() as earlier:  # the earlier version did not tell the repeats
        earlier.setattr(carried, "reindex", lambda *args, **kwargs: None)
        earlier.setattr(carried, "flush", lambda *args, **kwargs: 0)
        undone = api.delete(first + "/photos/1/decision",
                            params={"revision": 1, "policyRevision": summary["policyRevision"]})
        assert undone.status_code == 200, undone.text
    forget_index(project)
    estimate = len(team_upgrade_precheck.unsupported_copies(
        team_upgrade_precheck.inspection_rows(Path(project["project_dir"]))))
    status = api.get(base + "/operations-status").json()
    assert status["returnedInheritedDecisions"]["count"] == 2  # the server returns both copies
    assert [passed(api, run) for run in copies] == [0, 0]
    assert estimate == 2, estimate  # the precheck announced the same number


# ------------------------------------------------------------------ RV-6: a hung output folder holds the project

HANG = 4


def test_a_hung_output_folder_does_not_hold_up_other_decisions_in_the_project(watching, monkeypatch):
    api, base, project, start, drop, copies = watching
    assert allow_exception(api, base).status_code == 200
    run = start()
    drop("a.png", 200)
    drop("b.png", 210)
    until(lambda: copies() == {"합격": ["a.png", "b.png"]})
    stop(api, run)
    summary = api.get(run).json()
    ids = {p["name"]: p["id"] for p in api.get(run + "/photos").json()["items"]}
    opened = live_copies._output

    @contextmanager
    def hung(project, folder):
        time.sleep(HANG)  # a network folder that stops answering (opening it blocks)
        with opened(project, folder) as found:
            yield found

    monkeypatch.setattr(live_copies, "_output", hung)
    answers = []
    first = threading.Thread(target=lambda: answers.append(
        decide(api, run, summary, ids["a.png"], "NG", 0, override=True).status_code))
    first.start()
    time.sleep(.5)
    began = time.monotonic()
    other = decide(api, run, summary, ids["b.png"], "NG", 0, override=True)
    took = time.monotonic() - began
    first.join()
    assert answers == [200] and other.status_code == 200
    # Both rejects are stored. Another reviewer's decision does not wait for the first one's folder.
    assert took < 2, f"the second decision took {took:.1f} s"


# ------------------------------------------------------------------ RV-7: a line pass repeated from a reversed decision

def test_a_line_pass_repeated_from_a_reversed_decision_is_not_left_counted_as_a_pass(team, monkeypatch):  # noqa: F811
    app, api = team
    api.headers.update(login(api, "admin"))
    _, base, _ = goodbad(app.state.core, api, "라인의 이어받은 합격과 집계")
    stand_in(monkeypatch, held_pass)
    first = upload(api, base, ["part.png"])
    summary = terminal(api, first)
    assert decide(api, first, summary, 1, "OK", 0).status_code == 200
    key = api.post(base + "/inference-keys", json={"name": "검사 라인"}).json()["key"]
    answer = api.post(base + "/models/operating/infer", files={"file": ("part.png", png(dot=0), "image/png")},
                      headers={"Authorization": "Bearer " + key, "Idempotency-Key": "part-1"}).json()
    # C1 (round 6; adjusted by the worker): the line is not answered with the person's pass. Its answer is the
    # held model pass, a re-check (before C1: a repeated 합격 that the reversal below had to take back).
    assert answer["verdict"] == "재검" and answer.get("carriedDecision") is None, answer
    before = trends(api, base)
    assert before["passed"] == 1, before  # the inspection's pass only
    assert decide(api, first, summary, 1, "NG", 1, override=True).status_code == 200
    totals, record = trends(api, base), ledger(api, base)[answer["decisionId"]]
    assert totals["passed"] == 0 and record["verdict"] != "합격", (totals, record["verdict"], record["reasons"])


# ------------------------------------------------------------------ RV-8: a repeat that could not be returned at once

def test_a_repeat_that_could_not_be_returned_at_once_does_not_stay_a_pass(server, monkeypatch):  # noqa: F811
    app, api = server
    _, base, project = goodbad(app, api, "곧바로 되돌리지 못한 복사본")
    stand_in(monkeypatch, held_pass)
    first, summary, copies = three_runs(api, base)
    # Someone is reading one of the repeating inspections (a results download holds an open read of it).
    reader = sqlite3.connect(inspection.home(project) / run_id(copies[0]) / "run.sqlite", timeout=1)
    try:
        reader.execute("begin")
        reader.execute("select count(*) from photos").fetchone()
        try:
            changed = decide(api, first, summary, 1, "NG", 1, override=True).status_code
        except Exception as exc:  # the test client re-raises the server's error
            changed = repr(exc)
    finally:
        reader.rollback()
        reader.close()
    assert photo(api, first)["decision"] == "NG"  # the reversal itself is saved
    # The service goes on without a restart: a status page, another photo inspected and decided.
    api.get(base + "/operations-status").raise_for_status()
    kept = other(api, base)
    assert decide(api, kept, terminal(api, kept), 1, "OK", 0).status_code == 200
    assert [passed(api, run) for run in copies] == [0, 0], changed


# ------------------------------------------------------------------ RV-9: a stop between the move and its record

def test_a_stop_between_the_move_and_its_record_does_not_report_the_copy_missing(watching, monkeypatch):
    api, base, project, start, drop, copies = watching
    assert allow_exception(api, base).status_code == 200
    run = start()
    drop("a.png", 200)
    until(lambda: copies() == {"합격": ["a.png"]})
    stop(api, run)
    move = live_copies._move

    def moved_then_stopped(project, row, known_pass):
        move(project, row, known_pass)
        raise PowerCut()  # the file is in the reject folder; the record still says it is waiting

    with monkeypatch.context() as cut:
        cut.setattr(live_copies, "_move", moved_then_stopped)
        try:
            decide(api, run, api.get(run).json(), 1, "NG", 0, override=True)
        except PowerCut:
            pass
    assert copies() == {"불합격": ["a.png"]}   # adjusted: a reject is in 불합격
    live_copies._retry_at.clear()
    live_copies.retry_waiting(project)  # the server's own retry after the restart
    assert returns(project) == [("a.png", "sorted", "moved", "decision_changed")], returns(project)
    assert api.get(base + "/operations-status").json()["passCopyIssues"] is None


# ------------------------------------------------------------------ RV-11: the stored copy name is used unchecked

def test_a_copy_name_that_is_not_a_plain_file_name_is_not_recorded_as_moved(watching):
    api, base, project, start, drop, copies = watching
    assert allow_exception(api, base).status_code == 200
    run = start()
    drop("a.png", 200)
    until(lambda: copies() == {"합격": ["a.png"]})
    stop(api, run)
    outside = copies.folder.parent / "outside.png"  # a file next to the output folder, not inside it
    outside.write_bytes(b"x")
    with inspection.connection(inspection.home(project) / run.rsplit("/", 1)[1]) as db:
        db.execute("update snapshots set copiedName='../../outside.png'")  # a damaged or altered receipt
    assert decide(api, run, api.get(run).json(), 1, "NG", 0, override=True).status_code == 200
    assert outside.read_bytes() == b"x"  # nothing outside the folder changed (this part holds)
    # The pass copy is still in the pass folder: that must not be recorded as moved.
    assert copies() != {"합격": ["a.png"]} or returns(project)[0][2] != "moved", (copies(), returns(project))


# ------------------------------------------------------------------ RV-10: the file-name lookup reads every decision on that name

def test_the_latest_decision_on_a_file_name_is_found_without_reading_every_decision_on_it(tmp_path, monkeypatch):
    from backend.api.v2 import decision_records
    (tmp_path / "v2").mkdir()
    with decision_records.connection(tmp_path / "v2") as db:
        db.execute("insert into mes.carry_index values(1,?,0,0,null)", (carried.VERSION,))
        # A camera that always writes the same file name; 10,000 photos decided by people over time.
        db.executemany("insert into mes.photo_decisions values(?,?,?,?,?,?,?,?,?)",
                       [(f"r{i}", 1, f"px{i}", "image.jpg", "OK", i + 1, 0, 0, f"fp{i}") for i in range(10_000)])
        read, row = [], carried._row
        monkeypatch.setattr(carried, "_row", lambda values: read.append(1) or row(values))
        found = carried.standing(db, "new", "image.jpg", trial=False, sorting=False, fingerprint="new")
    assert found["kind"] is None
    assert len(read) < 100, f"{len(read)} decisions read for one photo"


# ------------------------------------------------------------------ RV-13: a pass withdrawn by the upgrade check

def test_a_pass_withdrawn_by_the_upgrade_input_check_leaves_the_pass_folder(watching):
    api, base, project, start, drop, copies = watching
    assert allow_exception(api, base).status_code == 200
    run = start()
    drop("a.png", 200)
    until(lambda: copies() == {"합격": ["a.png"]})
    stop(api, run)
    root = inspection.home(project) / run.rsplit("/", 1)[1]
    # The receipt as an earlier version left it: it had accepted a 16-bit original, had not checked stored
    # inputs yet, and did not record where the copy went.
    original = io.BytesIO()
    Image.new("I;16", (32, 32)).save(original, "PNG")
    (root / "1").write_bytes(original.getvalue())
    with inspection.connection(root) as db:
        db.execute("drop index invalidated_input_ids")
        db.execute("update snapshots set copiedLabel=null,copiedName=null")
    with decision_records.connection(store.v2_dir(project)) as db:
        db.execute("delete from mes.copy_files")   # nor did it keep a list of the copied files
    api.get(run + "/photos").raise_for_status()  # opening the receipt runs the check
    status = api.get(run).json()
    assert status["counts"].get("OK", 0) == 0, status["counts"]  # the pass is withdrawn inside the inspection
    live_copies._retry_at.clear()
    live_copies.retry_waiting(project)
    assert copies() != {"합격": ["a.png"]}, (copies(), returns(project))


# ================================================================== added with the fixes
# The tests above are the reviewer's reproductions. The ones below pin the decisions taken for the fixes.

from backend.api.v2 import alert_mail, decision_records, store  # noqa: E402
from backend.tests.test_alert_mail import address  # noqa: E402


def index_rows(project, table, where="1=1"):
    with decision_records.connection(store.v2_dir(project)) as db:
        return [tuple(row) for row in db.execute(f"select * from mes.{table} where {where}")]


# ------------------------------------------------------------------ RV-1, RV-12: the index is derived data

def test_an_index_that_disagrees_with_an_inspection_holds_the_photo_and_is_read_again(server, monkeypatch):  # noqa: F811
    app, api = server
    _, base, project = goodbad(app, api, "검사 기록과 어긋난 색인")
    stand_in(monkeypatch, held_pass)
    first = upload(api, base, ["part.png"])
    summary = terminal(api, first)
    assert decide(api, first, summary, 1, "OK", 0).status_code == 200
    with monkeypatch.context() as outdated:  # the index misses the reversal (as a restored or damaged one would)
        outdated.setattr(carried, "reindex", lambda *args, **kwargs: None)
        outdated.setattr(carried, "flush", lambda *args, **kwargs: 0)
        assert decide(api, first, summary, 1, "NG", 1, override=True).status_code == 200
    assert index_rows(project, "photo_decisions")[0][4] == "OK"
    read, worker = [], threading.local()
    rebuild, apply = carried.rebuild, carried.apply

    def applying(*args):
        worker.writes = True   # in the middle of the worker's own transaction on the ledger
        try:
            return apply(*args)
        finally:
            worker.writes = False

    monkeypatch.setattr(carried, "apply", applying)
    monkeypatch.setattr(carried, "rebuild", lambda project, **how: read.append(getattr(worker, "writes", False))
                        or rebuild(project, **how))
    later = upload(api, base, ["part.png"])
    finished = terminal(api, later)
    row = photo(api, later)
    # Nothing is repeated on the word of an index the inspection contradicts, and the inspection finishes.
    assert finished["state"] in ("completed", "needs_review") and passed(api, later) == 0
    assert row["decision"] is None and row["needsReview"] and row["returnedFor"] == "source_decision_changed", row
    # Read again from the inspections before the next request is answered, never in the worker's own transaction.
    assert read == [False]
    again = upload(api, base, ["part.png"])
    assert terminal(api, again)["state"] in ("completed", "needs_review") and passed(api, again) == 0
    assert read == [False]  # once
    assert index_rows(project, "photo_decisions", f"run='{run_id(first)}'")[0][4] == "NG"


def test_every_start_reads_the_index_from_the_inspections_before_requests_are_served(server, monkeypatch):  # noqa: F811
    app, api = server
    _, base, project = goodbad(app, api, "시작할 때 다시 읽는 색인")
    stand_in(monkeypatch, held_pass)
    # C1 (round 6; adjusted by the worker): no pass is repeated, so the repeats read back here are of a reject.
    first = upload(api, base, ["part.png"])
    assert decide(api, first, terminal(api, first), 1, "NG", 0).status_code == 200
    copies = []
    for _ in range(2):
        copies.append(upload(api, base, ["part.png"]))
        terminal(api, copies[-1])
        assert photo(api, copies[-1])["decisionSourceRun"] == run_id(first)
    # What a backup taken mid-decision leaves behind: an index that knows nothing of the inspections.
    forget_index(project)
    read = []
    rebuild = carried.rebuild
    monkeypatch.setattr(carried, "rebuild",  # counted for this project only: the server holds other tests' too
                        lambda found, **how: read.extend([1] * (found["id"] == project["id"])) or rebuild(found, **how))
    inspection.recover_watches(app)  # the service starts
    assert read == [1]
    assert {row[0] for row in index_rows(project, "photo_copies")} == {run_id(run) for run in copies}
    again = upload(api, base, ["part.png"])  # the first request after the start pays nothing for it
    terminal(api, again)
    assert read == [1] and photo(api, again)["decision"] == "NG" and photo(api, again)["decisionSourceRun"] == run_id(first)


# ------------------------------------------------------------------ RV-2: a decision in dispute

def test_a_disputed_decision_returns_its_repeats_and_weighs_until_a_person_settles_it(server, monkeypatch):  # noqa: F811
    app, api = server
    _, base, project = goodbad(app, api, "다른 의견이 난 합격의 복사본")
    stand_in(monkeypatch, held_pass)
    with monkeypatch.context() as person:
        person.setattr(inspection, "actor", lambda request: "first")
        first, summary, copies = three_runs(api, base)  # a person's pass and two repeats of it
    api.put(base + "/review/settings", json={"secondCheckPercent": 100}).raise_for_status()
    disagree(api, base, vote="NG")  # a second person does not agree with that pass
    assert photo(api, first)["decision"] is None and photo(api, first)["needsReview"]
    # The pass is not forgotten: it stands in the index as disputed, and nothing repeats it any more.
    assert [row[4] for row in index_rows(project, "photo_decisions")] == ["OK"]
    assert index_rows(project, "photo_disputes") == [(run_id(first), 1)]
    for run in copies:
        # C1 (round 6; adjusted by the worker): the later inspections never repeated the pass; they wait for a
        # person on their own (before C1 they were returned here with conflicting_decisions).
        row = photo(api, run)
        assert passed(api, run) == 0 and row["decision"] is None and row["verdict"] == "REVIEW", row
    carried._built.clear()  # the service starts again: the dispute is read back from the inspection
    later = upload(api, base, ["part.png"])
    terminal(api, later)
    assert passed(api, later) == 0 and photo(api, later)["returnedFor"] == "conflicting_decisions"
    assert index_rows(project, "photo_disputes") == [(run_id(first), 1)]
    estimate = team_upgrade_precheck.unsupported_copies(
        team_upgrade_precheck.inspection_rows(Path(project["project_dir"])))
    assert estimate == []  # nothing is left repeating it, and the precheck reads the same
    # A person decides the photo again. That settles it and is repeated from then on.
    current = api.get(first).json()
    revision = photo(api, first)["decisionRevision"]
    assert decide(api, first, current, 1, "NG", revision, override=True).status_code == 200
    assert index_rows(project, "photo_disputes") == []
    settled = upload(api, base, ["part.png"])
    terminal(api, settled)
    row = photo(api, settled)
    assert passed(api, settled) == 0 and (row["decision"] == "NG" or row["needsReview"]), row


def test_precheck_counts_a_repeat_of_a_decision_left_in_dispute(server, monkeypatch):  # noqa: F811
    app, api = server
    _, base, project = goodbad(app, api, "이전 판의 다른 의견")
    stand_in(monkeypatch, held_pass)
    with monkeypatch.context() as person:
        person.setattr(inspection, "actor", lambda request: "first")
        # C1 (round 6; adjusted by the worker): the repeats are made as an earlier release made them.
        first, summary, copies = earlier_runs(api, base, monkeypatch)
    with monkeypatch.context() as earlier:  # the earlier version did not tell the repeats
        from backend.api.v2 import second_check_raise

        earlier.setattr(second_check_raise, "follow", lambda *args, **kwargs: (0, 0, 0))   # nor of a raise
        api.put(base + "/review/settings", json={"secondCheckPercent": 100}).raise_for_status()
        earlier.setattr(carried, "reindex", lambda *args, **kwargs: None)
        earlier.setattr(carried, "flush", lambda *args, **kwargs: 0)
        disagree(api, base, vote="NG")
    forget_index(project)
    estimate = team_upgrade_precheck.unsupported_copies(
        team_upgrade_precheck.inspection_rows(Path(project["project_dir"])))
    # C1: a repeat of a pass ends in any case (before C1: conflicting_decisions, for the dispute).
    assert sorted(estimate) == sorted((run_id(run), 1, "carried_pass_ended") for run in copies)
    status = api.get(base + "/operations-status").json()
    assert status["returnedInheritedDecisions"]["count"] == 2  # the server returns the same two
    assert [passed(api, run) for run in copies] == [0, 0]


# ------------------------------------------------------------------ RV-7: a line pass whose basis changed

def test_a_withdrawn_line_pass_waits_for_a_person_is_announced_and_leaves_the_sent_answer_alone(team, monkeypatch):  # noqa: F811
    app, api = team
    api.headers.update(login(api, "admin"))
    _, base, project = goodbad(app.state.core, api, "근거가 바뀐 라인 합격")
    stand_in(monkeypatch, held_pass)
    first = upload(api, base, ["part.png"])
    summary = terminal(api, first)
    assert decide(api, first, summary, 1, "OK", 0).status_code == 200
    with decision_records.connection(store.v2_dir(project)) as db:  # a webhook receiver and a mail recipient exist
        db.execute("insert into mes.hook values(1,'http://127.0.0.1:9/hook','secret')")
        alert_mail.schema(db)
        db.execute("insert into mes.mail_route values(1,?,'admin','2026-12-18T00:00:00+00:00')",
                   (json.dumps([address("quality")]),))
    key = api.post(base + "/inference-keys", json={"name": "검사 라인"}).json()["key"]

    def send(request_key="part-1"):
        return api.post(base + "/models/operating/infer", files={"file": ("part.png", png(dot=0), "image/png")},
                        headers={"Authorization": "Bearer " + key, "Idempotency-Key": request_key})

    with monkeypatch.context() as earlier:
        # C1 (round 6; adjusted by the worker): no pass is carried now. The line pass is answered as an earlier
        # release answered it; what follows is this release's handling of such a record.
        as_an_earlier_release_answered(earlier)
        answer = send().json()
    assert answer["verdict"] == "합격" and answer["decisionSourceRun"] == run_id(first)
    assert api.get(base + "/operations-status").json()["withdrawnLinePasses"] is None
    assert decide(api, first, summary, 1, "NG", 1, override=True).status_code == 200
    record = ledger(api, base)[answer["decisionId"]]
    # C1 (round 6): a carried pass ends whatever its original says (before C1: source_decision_changed).
    assert record["verdict"] == "재검" and record["reasons"] == ["carried_pass_ended"], record
    assert record["carriedDecision"] is None
    assert record["sourceDecisionChanged"]["carriedDecision"]["sourceRun"] == run_id(first)
    totals = trends(api, base)
    assert (totals["passed"], totals["failed"], totals["pending"]) == (0, 1, 1), totals
    status = api.get(base + "/operations-status").json()["withdrawnLinePasses"]
    assert status["count"] == 1 and status["items"][0]["decisionId"] == answer["decisionId"], status
    assert status["items"][0]["reviewable"] and status["items"][0]["reason"] == "carried_pass_ended"
    with decision_records.connection(store.v2_dir(project)) as db:
        sent = [json.loads(body) for body, in db.execute("select body from mes.outbox")]
        mailed = [json.loads(body) for body, in db.execute("select body from mes.mail_outbox")]
        cached = json.loads(db.execute("select decision from mes.line_requests where key='part-1'").fetchone()[0])
    notices = [body for body in sent if body.get("type") == "line_pass_withdrawn"]
    assert len(notices) == 1 and notices[0]["decisionId"] == answer["decisionId"], sent
    assert [body["decisionId"] for body in mailed if body["type"] == "line_pass_withdrawn"] == [answer["decisionId"]]
    assert cached["verdict"] == "합격"  # the answer the line received is kept as it was sent
    # The line sends the same request again: it is answered re-check with the reason, never as a pass (2026-12-22: a line
    # needs no error path to send a part to re-check).
    resent = send()
    assert resent.status_code == 200, resent.text
    assert (resent.json()["verdict"], resent.json()["reasons"]) == ("재검", ["source_decision_changed"]), resent.text
    # It is in the review queue with its photo, and a person's decision settles it.
    item, = [entry for entry in api.get(base + "/review").json()["items"] if answer["decisionId"] in entry["id"]]
    assert item["kind"] == "line"
    assert api.get(base + f"/line-decisions/{answer['decisionId']}/photo").status_code == 200
    confirmed = api.put(base + f"/line-decisions/{answer['decisionId']}/confirmation",
                        json={"revision": 0, "verdict": "NG"})
    assert confirmed.status_code == 200 and confirmed.json()["verdict"] == "불합격", confirmed.text
    assert api.get(base + "/operations-status").json()["withdrawnLinePasses"] is None
    again = send()
    assert again.status_code == 200 and again.json()["verdict"] == "불합격"
    assert again.json()["changedAfterFirstReply"]["firstVerdict"] == "합격"
    # Taking that decision back does not bring the pass back: the record waits for a person again.
    undone = api.put(base + f"/line-decisions/{answer['decisionId']}/confirmation",
                     json={"revision": 1, "verdict": None})
    assert undone.status_code == 200 and undone.json()["verdict"] == "재검", undone.text
    assert api.get(base + "/operations-status").json()["withdrawnLinePasses"]["count"] == 1


# ------------------------------------------------------------------ RV-8: what a busy inspection leaves behind

def test_an_inspection_whose_repeat_is_not_returned_yet_is_not_shown_and_the_wait_is_reported(server, monkeypatch):  # noqa: F811
    app, api = server
    _, base, project = goodbad(app, api, "되돌림을 기다리는 검사")
    stand_in(monkeypatch, held_pass)
    # C1 (round 6; adjusted by the worker): the repeats are made as an earlier release made them.
    first, summary, copies = earlier_runs(api, base, monkeypatch)
    before = trends(api, base)
    assert before["passed"] == 3
    reader = sqlite3.connect(inspection.home(project) / run_id(copies[0]) / "run.sqlite", timeout=1)
    try:
        reader.execute("begin")
        reader.execute("select count(*) from photos").fetchone()
        began = time.monotonic()
        changed = decide(api, first, summary, 1, "NG", 1, override=True)
        took = time.monotonic() - began
        # The decision is saved and answered as saved; it did not wait out the busy inspection.
        assert changed.status_code == 200 and changed.json()["decision"] == "NG", changed.text
        assert took < 10, took
        # Every repeat stopped being a pass in that same transaction, the blocked one included.
        totals = trends(api, base)
        assert (totals["passed"], totals["failed"], totals["pending"]) == (0, 1, 2), totals
        records = ledger(api, base)
        assert [records[f"{run_id(run)}-1"]["verdict"] for run in copies] == ["재검", "재검"]
        assert passed(api, copies[1]) == 0  # the one that could be written is returned
        # The server goes on trying to correct the busy inspection and holds the ledger while it waits. A page waits five
        # seconds for that at most, then it is told to ask again.
        status = None

        def reported():
            nonlocal status
            answer = api.get(base + "/operations-status")
            if answer.status_code == 503:
                assert answer.json()["code"] == "record_file_in_use", answer.text
                return False
            status = answer.raise_for_status().json()
            return True

        until(reported)
        assert status["pendingInheritedReturns"] == 1
        # The inspection that could not be corrected yet is not shown as it was: a clear answer, not a pass.
        shown = api.get(copies[0])
        assert shown.status_code == 503 and shown.json()["code"] == "decision_change_pending", shown.text
    finally:
        reader.rollback()
        reader.close()
    assert passed(api, copies[0]) == 0  # the next read returns it first
    assert api.get(base + "/operations-status").json()["pendingInheritedReturns"] is None


def test_a_decision_that_cannot_get_the_stores_is_refused_with_a_reason_and_not_saved(server, monkeypatch):  # noqa: F811
    app, api = server
    _, base, project = goodbad(app, api, "사용 중인 판정 기록")
    stand_in(monkeypatch, held_pass)
    first, summary, copies = three_runs(api, base)
    with monkeypatch.context() as busy:
        def locked(db, root):
            raise sqlite3.OperationalError("database is locked")
        busy.setattr(decision_records, "begin_run_write", locked)
        refused = decide(api, first, summary, 1, "NG", 1, override=True)
        ordinary = decide(api, copies[0], api.get(copies[0]).json(), 1, "NG", 0)
    for answer in (refused, ordinary):
        assert answer.status_code == 503 and answer.json()["code"] == "decision_store_busy", answer.text
    # C1 (round 6; adjusted by the worker): the later inspections wait for a person (before C1: repeated passes).
    assert photo(api, first)["decision"] == "OK" and [passed(api, run) for run in copies] == [0, 0]
    assert [photo(api, run)["decision"] for run in copies] == [None, None]


# ------------------------------------------------------------------ RV-6: a folder that does not answer

def test_a_move_that_runs_out_of_time_is_recorded_as_waiting_and_finished_by_the_retry(watching, monkeypatch):
    api, base, project, start, drop, copies = watching
    assert allow_exception(api, base).status_code == 200
    run = start()
    drop("a.png", 200)
    until(lambda: copies() == {"합격": ["a.png"]})
    stop(api, run)
    opened, released, limit = live_copies._output, threading.Event(), live_copies.MOVE_SECONDS

    @contextmanager
    def hung(project, folder):
        released.wait(20)  # the folder does not answer until it is released
        with opened(project, folder) as found:
            yield found

    monkeypatch.setattr(live_copies, "_output", hung)
    monkeypatch.setattr(live_copies, "MOVE_SECONDS", .3)
    began = time.monotonic()
    assert decide(api, run, api.get(run).json(), 1, "NG", 0, override=True).status_code == 200
    assert time.monotonic() - began < 5
    until(lambda: returns(project) == [("a.png", "sorted", "failed", "decision_changed")])
    issues = api.get(base + "/operations-status").json()["passCopyIssues"]
    assert (issues["missing"], issues["waiting"]) == (0, 1), issues
    # While the folder is still stuck, a retry neither blocks nor starts a second move into it.
    live_copies._retry_at.clear()
    began = time.monotonic()
    live_copies.retry_waiting(project)
    assert time.monotonic() - began < 2 and copies() == {"합격": ["a.png"]}
    released.set()  # the folder answers again; the move that was stuck in it now completes
    until(lambda: copies() == {"불합격": ["a.png"]})   # adjusted: a reject is in 불합격
    until(lambda: not any(move.is_alive() for move in live_copies._stuck.values()))  # it ends after the flush of the drive
    # The short limit is for the folder that does not answer. A folder that answers may take longer on a busy machine.
    monkeypatch.setattr(live_copies, "MOVE_SECONDS", limit)
    live_copies._retry_at.clear()
    live_copies.retry_waiting(project)
    assert returns(project) == [("a.png", "sorted", "moved", "decision_changed")]
    assert api.get(base + "/operations-status").json()["passCopyIssues"] is None


# ------------------------------------------------------------------ what a stopped server still opens

def test_a_server_that_has_stopped_leaves_no_loop_opening_project_stores(tmp_path, monkeypatch):
    """The one failure of the full run (test_migration_sqlite_lifetime, which fails when any other thread
    opens a database while it runs; the order of tests is shuffled on every run).

    The delivery loop was not waited for when the server stopped, and it went on through the rest of the
    projects, opening each one's ledger, while the next test was already running."""
    from backend.main import create_app
    monkeypatch.setenv("VISION_AI_STUDIO_USER_DATA_DIR", str(tmp_path / "state"))
    app = create_app(project_dir=str(tmp_path / "projects"))
    entered = threading.Event()
    deliver = decision_records.deliver

    def slow(directory):
        entered.set()
        time.sleep(.4)
        return deliver(directory)

    monkeypatch.setattr(decision_records, "deliver", slow)
    before = set(threading.enumerate())
    with TestClient(app, headers={"X-Vision-Token": app.state.api_token}) as api:
        for index in range(4):
            _, _, project = goodbad(app, api, f"멈춘 서버 {index}")
            with decision_records.connection(store.v2_dir(project)):
                pass  # the project has a ledger for the loops to visit
        mine = set(threading.enumerate()) - before
        entered.clear()
        assert entered.wait(10)  # stopped in the middle of a pass over the projects
    opened = []
    connect = sqlite3.connect

    def tracked(*args, **kwargs):
        if threading.current_thread() in mine:
            opened.append(threading.current_thread().name)
        return connect(*args, **kwargs)

    monkeypatch.setattr(sqlite3, "connect", tracked)
    time.sleep(1.5)
    assert opened == []
    loops = {"InspectionWebhook", "AlertMail", "DecisionFollowUp", "InspectionCopyRetention", "DriftWatch"}
    assert not [thread.name for thread in mine if thread.is_alive() and thread.name in loops]


# ================================================================== second pass of the review (after the fixes)
# Written as strict expected failures (RV2-1 to RV2-8); the findings are fixed, so they are ordinary tests now.

from datetime import datetime, timezone  # noqa: E402
import hashlib  # noqa: E402


def carried_line_pass(project, monkeypatch, first, data, decision_id):
    """A line answer, under open field evidence, that passed the part by repeating the person's pass in ``first``."""
    from backend.api.v2 import designation, field_evidence, line_inference, model_manifests
    from backend.tests.test_field_evidence import config, seed_catches
    from backend.tests.test_operating_model import judged_by

    cfg = config("model")
    monkeypatch.setattr(designation, "stored_pass_facts", lambda *_: {"split": "test", "defects": 30, "missed": 0})
    monkeypatch.setattr(model_manifests, "model_state", lambda *args: {"photos": {"t": {"sha256": "a" * 64}}})
    monkeypatch.setattr(field_evidence, "DEFAULT_AUDIT_PERCENT", 0)
    with decision_records.connection(store.v2_dir(project)) as db:
        seed_catches(db, cfg, 97)
    source, = index_rows(project, "photo_decisions", f"run='{run_id(first)}'")
    digest = hashlib.sha256(data).hexdigest()
    item = dict(decisionId=decision_id, source="api", project=project["id"],
                time=datetime.now(timezone.utc).isoformat(), modelId="model", modelVersion=None, policyVersion=None,
                name="part.png", photoHash=digest, overrideHistory=[], policy=dict(fieldConfig=cfg), regions=[],
                reasons=["operator_decision"], verdict="합격", fieldScoreValid=True, wouldPass=True,
                modelVerdict="OK", score=.99, decisionSourceRun=run_id(first),
                carriedDecision=dict(sourceRun=run_id(first), decision="OK", reviewer=None, reviewedAt=None),
                carriedCheck=dict(pixels=source[2], fingerprint=source[8], name="part.png"),
                **judged_by(project, "model"))
    state = store.metadata(project)[0]
    line_inference.record_line(project, item, data=data, normal_revision=state.get("normalRevision", 0),
                               rule_revision=state.get("passRuleRevision", 0),
                               region_revision=line_inference._region_revision(state), wait_limit=None, deadline=None,
                               answering=False)
    return item


# ------------------------------------------------------------------ RV2-1: an undone confirmation of a carried line pass

def test_a_carried_line_pass_whose_confirmation_was_undone_is_withdrawn_when_its_source_changes(team, monkeypatch):  # noqa: F811
    app, api = team
    api.headers.update(login(api, "admin"))
    _, base, project = goodbad(app.state.core, api, "확인을 되돌린 라인 합격")
    stand_in(monkeypatch, held_pass)
    first = upload(api, base, ["part.png"])
    summary = terminal(api, first)
    assert decide(api, first, summary, 1, "OK", 0).status_code == 200
    with monkeypatch.context() as earlier:
        # C1 (round 6; adjusted by the worker): no pass is carried now. The line pass is recorded as an earlier
        # release recorded it.
        earlier.setattr(carried, "carries_pass", lambda decision, sorting: False)
        item = carried_line_pass(project, monkeypatch, first, png(dot=0), "line-carried")
    assert item["verdict"] == "합격" and item["carriedDecision"]["sourceRun"] == run_id(first), item["reasons"]
    assert index_rows(project, "line_copies")[0][5] == "carried"  # tracked as a repeat of that decision
    # C1: the upgraded service starts and ends the carried pass before anyone acts on it.
    carried._built.clear()
    carried.ensure(project)
    ended = ledger(api, base)["line-carried"]
    assert ended["verdict"] == "재검" and ended["reasons"] == ["carried_pass_ended"], ended
    # Someone confirms the line record and takes the confirmation back (a slip of the hand, or a second look).
    url = base + "/line-decisions/line-carried/confirmation"
    revision = len(ended["overrideHistory"])
    keep_line_photo(project, "line-carried", png(dot=0))
    look_line(api, base, "line-carried")
    assert api.put(url, json={"revision": revision, "verdict": "OK"}).status_code == 200
    undone = api.put(url, json={"revision": revision + 1, "verdict": None})
    # C2 (round 6): an undo never brings a pass back (before C2: the carried pass again).
    assert undone.status_code == 200 and undone.json()["verdict"] == "재검", undone.text
    # The person who made the original decision now rejects the part.
    assert decide(api, first, summary, 1, "NG", 1, override=True).status_code == 200
    record = ledger(api, base)["line-carried"]
    withdrawn = api.get(base + "/operations-status").json()["withdrawnLinePasses"]
    assert record["verdict"] != "합격" or withdrawn, (record["verdict"], record["reasons"], index_rows(project, "line_copies"))


# ------------------------------------------------------------------ RV2-2: the inspection list during a pending return

def test_the_inspection_list_does_not_count_a_repeat_still_waiting_to_be_returned_as_a_pass(server, monkeypatch):  # noqa: F811
    app, api = server
    _, base, project = goodbad(app, api, "목록의 되돌림 대기")
    stand_in(monkeypatch, held_pass)
    # C1 (round 6; adjusted by the worker): the repeats are made as an earlier release made them.
    first, summary, copies = earlier_runs(api, base, monkeypatch)
    reader = sqlite3.connect(inspection.home(project) / run_id(copies[0]) / "run.sqlite", timeout=1)
    try:
        reader.execute("begin")
        reader.execute("select count(*) from photos").fetchone()  # e.g. a long results download of that inspection
        assert decide(api, first, summary, 1, "NG", 1, override=True).status_code == 200
        assert api.get(copies[0]).status_code == 503  # the inspection itself is not shown (this part holds)
        # The return can still be updating the index. Only this refusal is temporary.
        listing = api.get(base + "/inspections")
        until = time.monotonic() + operation_trends.FILL_SECONDS
        while listing.status_code == 503 and listing.json().get("code") == "records_preparing":
            left = until - time.monotonic()
            if left <= 0:
                break
            time.sleep(min(left, operation_trends.FILL_PAUSE))
            listing = api.get(base + "/inspections")
        assert listing.status_code == 200, listing.text
        listed = {entry["id"]: entry for entry in listing.json()["items"]}
        counts = listed[run_id(copies[0])]["counts"]
        assert counts.get("OK", 0) == 0, counts
    finally:
        reader.rollback()
        reader.close()


# ------------------------------------------------------------------ RV2-3: a carried line pass recorded before this version

def test_a_carried_line_pass_from_before_the_upgrade_is_not_left_a_pass_when_its_original_is_reversed(team, monkeypatch):  # noqa: F811
    app, api = team
    api.headers.update(login(api, "admin"))
    _, base, project = goodbad(app.state.core, api, "이전 판의 라인 합격")
    stand_in(monkeypatch, held_pass)
    first = upload(api, base, ["part.png"])
    summary = terminal(api, first)
    assert decide(api, first, summary, 1, "OK", 0).status_code == 200
    key = api.post(base + "/inference-keys", json={"name": "검사 라인"}).json()["key"]
    with monkeypatch.context() as earlier:
        # C1 (round 6; adjusted by the worker): the line pass is answered as an earlier release answered it.
        as_an_earlier_release_answered(earlier)
        answer = api.post(base + "/models/operating/infer", files={"file": ("part.png", png(dot=0), "image/png")},
                          headers={"Authorization": "Bearer " + key, "Idempotency-Key": "part-1"}).json()
    assert answer["verdict"] == "합격" and answer["decisionSourceRun"] == run_id(first)
    # What an installation of the earlier version holds: the record names the original inspection, the person
    # and the time of the decision, but nothing tracks it as a repeat.
    lose_all(project)
    with decision_records.connection(store.v2_dir(project)) as db:
        db.execute("delete from mes.line_copies")
    carried._built.clear()  # the upgraded service starts
    carried.ensure(project)
    # C1: the upgrade itself ends the carried pass, before the original changes.
    ended = ledger(api, base)[answer["decisionId"]]
    assert ended["verdict"] == "재검" and ended["reasons"] == ["carried_pass_ended"], ended
    assert decide(api, first, summary, 1, "NG", 1, override=True).status_code == 200
    record = ledger(api, base)[answer["decisionId"]]
    withdrawn = api.get(base + "/operations-status").json()["withdrawnLinePasses"]
    assert record["verdict"] != "합격" or withdrawn, (record["verdict"], record["carriedDecision"])


# ------------------------------------------------------------------ RV2-4: the resend says review, the record still says pass

def test_a_resend_answered_review_because_of_a_reject_is_not_counted_as_a_pass(team, monkeypatch):  # noqa: F811
    app, api = team
    api.headers.update(login(api, "admin"))
    _, base, project = goodbad(app.state.core, api, "재전송은 재검, 기록은 합격")
    stand_in(monkeypatch, model_pass)
    data = png(dot=0)
    first = line_pass(project, monkeypatch, data, "part-1")
    assert first["verdict"] == "합격" and first["fieldAssignment"]["automaticPass"]
    run = upload(api, base, ["part.png"])  # the same pixels, inspected in a folder inspection
    summary = terminal(api, run)
    assert decide(api, run, summary, 1, "NG", 0, override=True).status_code == 200  # a person: defective
    key = api.post(base + "/inference-keys", json={"name": "검사 라인"}).json()["key"]
    sent_by_the_only_line(project)
    resent = api.post(base + "/models/operating/infer", files={"file": ("part.png", data, "image/png")},
                      headers={"Authorization": "Bearer " + key, "Idempotency-Key": "part-1"})
    assert resent.status_code == 200 and resent.json()["verdict"] == "재검", resent.text  # the line is told: review
    record = ledger(api, base)["line-pass"]
    assert record["verdict"] != "합격", (record["verdict"], record["reasons"])


# ------------------------------------------------------------------ RV2-5: the decision record after a restore

def test_the_decision_record_of_a_reject_made_while_a_backup_runs_is_not_a_pass_after_the_restore(tmp_path, monkeypatch):
    from backend import team_restore
    from backend.main import create_app

    def site(root):
        monkeypatch.setenv("VISION_AI_STUDIO_USER_DATA_DIR", str(root / "state"))
        app = create_app(project_dir=str(root / "projects"))
        return app, TestClient(app, headers={"X-Vision-Token": app.state.api_token})

    stand_in(monkeypatch, held_pass)
    root, archive = tmp_path / "site", tmp_path / "backup.tar.gz"
    app, client = site(root)
    with client as api:
        _, base, _ = goodbad(app, api, "백업 중의 불합격 기록")
        first = upload(api, base, ["part.png"])
        summary = terminal(api, first)
        assert decide(api, first, summary, 1, "OK", 0).status_code == 200
        scrubbed, made = team_restore._scrubbed_copy, []

        @contextmanager
        def ledger_then_a_decision(path, statements, folder, prefix):
            with scrubbed(path, statements, folder, prefix) as copied:
                yield copied
            if path.name == "line-decisions.sqlite" and not made:
                made.append(decide(api, first, summary, 1, "NG", 1, override=True).status_code)

        monkeypatch.setattr(team_restore, "_scrubbed_copy", ledger_then_a_decision)
        team_restore.backup(root, archive)
        assert made == [200]
    until(lambda: not inspection._workers, 30)
    restored = tmp_path / "restored"
    team_restore.restore(restored, archive)
    app, client = site(restored)
    with client as api:
        assert photo(api, first)["decision"] == "NG"  # the restored inspection holds the person's reject
        record = ledger(api, base)[f"{run_id(first)}-1"]
        totals = trends(api, base)
        assert record["verdict"] != "합격" and totals["passed"] == 0, (record["verdict"], record.get("humanVerdict"), totals)
    until(lambda: not inspection._workers, 30)


# ------------------------------------------------------------------ RV2-6: undoing an override of a reject

def test_undoing_a_pass_that_overrode_a_reject_does_not_hand_the_photo_to_the_models_pass(server, monkeypatch):  # noqa: F811
    app, api = server
    _, base, _ = goodbad(app, api, "불합격을 번복한 합격의 되돌리기")
    stand_in(monkeypatch, model_pass)
    assert allow_exception(api, base).status_code == 200  # the model may pass by itself (manager's exception)
    run = upload(api, base, ["part.png"])
    summary = terminal(api, run)
    assert passed(api, run) == 1  # the model's own pass
    with monkeypatch.context() as person:
        person.setattr(inspection, "actor", lambda request: "first")
        assert decide(api, run, summary, 1, "NG", 0, override=True).status_code == 200  # a person: defective
    with monkeypatch.context() as person:
        person.setattr(inspection, "actor", lambda request: "second")
        assert decide(api, run, summary, 1, "OK", 1, override=True).status_code == 200  # another person: good
        undone = api.delete(f"{run}/photos/1/decision", params={"revision": photo(api, run)["decisionRevision"],
                                                                "policyRevision": summary["policyRevision"]})
        assert undone.status_code == 200, undone.text  # ... and takes that back
    later = upload(api, base, ["part.png"])
    terminal(api, later)
    # Nobody's pass stands any more, and a person called the part defective: neither inspection may pass it.
    assert (passed(api, run), passed(api, later)) == (0, 0), (photo(api, run), photo(api, later))


# ------------------------------------------------------------------ RV2-7: the decision waits for every repeat it returns

def test_a_decision_with_repeats_answers_without_rewriting_each_inspection_first(server, monkeypatch):  # noqa: F811
    app, api = server
    _, base, project = goodbad(app, api, "복사본을 기다리는 판정")
    stand_in(monkeypatch, held_pass)
    first, summary, copies = three_runs(api, base)
    rewrite = carried.return_to_review

    def slow(*args, **kwargs):
        time.sleep(1)  # one inspection file rewritten on a busy server (about 0.2 s each was measured)
        return rewrite(*args, **kwargs)

    monkeypatch.setattr(carried, "return_to_review", slow)
    began = time.monotonic()
    assert decide(api, first, summary, 1, "NG", 1, override=True).status_code == 200
    took = time.monotonic() - began
    # Each repeat is already marked in the decision's own transaction, and an inspection that still holds one is
    # not shown before it is returned: the rewriting need not happen while the person waits for the answer.
    until(lambda: [passed(api, run) for run in copies] == [0, 0], 30)
    assert took < 1.5, took


# ------------------------------------------------------------------ RV2-8: an inspection after the service began to stop

def test_an_inspection_writes_no_verdict_after_the_service_has_stopped(tmp_path, monkeypatch):
    from backend.main import create_app
    monkeypatch.setenv("VISION_AI_STUDIO_USER_DATA_DIR", str(tmp_path / "state"))
    app = create_app(project_dir=str(tmp_path / "projects"))

    entered, resume = threading.Event(), threading.Event()
    calls = []

    def slow(name):
        calls.append(name)
        if len(calls) == 3:
            entered.set()
            assert resume.wait(30)
        return model_pass(name)

    def scored():
        with closing_connection(root / "run.sqlite") as db:
            return db.execute("select count(*) from photos where result is not null").fetchone()[0]

    stand_in(monkeypatch, slow)
    root = None
    try:
        with TestClient(app, headers={"X-Vision-Token": app.state.api_token}) as api:
            _, base, project = goodbad(app, api, "멈춘 뒤의 검사")
            assert allow_exception(api, base).status_code == 200
            run = upload(api, base, [f"p{i}.png" for i in range(12)])
            root = inspection.home(project) / run_id(run)
            assert entered.wait(30), "the third photo never reached the model"
        at_stop = scored()
        assert at_stop == 2
    finally:
        resume.set()
        if root:
            until(lambda: root not in inspection._workers, 30)
    assert scored() == at_stop, (at_stop, scored())


@contextmanager
def closing_connection(path):
    db = sqlite3.connect(path)
    try:
        yield db
    finally:
        db.close()


# ================================================================== decisions on the second-pass findings

from backend.api.v2 import decision_records, store  # noqa: E402


def stored_derivatives(project):
    """Everything the server keeps that is derived from the inspections, as it is stored now."""
    with decision_records.connection(store.v2_dir(project)) as db:
        found = dict(
            decisions=set(db.execute("select run,pid,decision,pixels,trial,sorting from mes.photo_decisions")),
            disputes=set(db.execute("select run,pid from mes.photo_disputes")),
            repeats=set(db.execute("select run,pid,source_run,decision from mes.photo_copies")),
            queued=set(db.execute("select run,pid from mes.carry_pending")),
            records={identifier: (body["verdict"], body["humanVerdict"], len(body["overrideHistory"]),
                                  body["decisionSourceRun"])
                     for identifier, body in ((row[0], json.loads(row[1])) for row in
                                              db.execute("select id,body from mes.decisions where id like '%-%'"))},
            totals=tuple(db.execute("select coalesce(sum(total),0),coalesce(sum(pass),0),coalesce(sum(fail),0),"
                                    "coalesce(sum(pending),0) from mes.trend_totals").fetchone()),
            counts={})
    for root in sorted(inspection.home(project).glob("[!.]*")):
        with closing_connection(root / "run.sqlite") as db:
            found["counts"][root.name] = sorted(db.execute("select processed,bucket,pending,blocked,n from status_counts"))
    return found


def recounted_from_history(project):
    """The same stores, counted again from nothing but the photos, evidence and decision log of each inspection."""
    label = {"OK": "합격", "NG": "불합격"}
    found = dict(decisions=set(), disputes=set(), repeats=set(), queued=set(), records={}, counts={})
    for root in sorted(inspection.home(project).glob("[!.]*")):
        with closing_connection(root / "run.sqlite") as db:
            trial = int(bool(json.loads(db.execute("select spec from run").fetchone()[0]).get("trial")))
            logged = db.execute("select 1 from sqlite_master where name='decisions'").fetchone()
            for pid, decision, result, raw in db.execute(
                    "select id,decision,result,details from photos left join evidence on pid=id where result is not null"):
                details = json.loads(raw) if raw else {}
                events = db.execute("select count(*) from decisions where pid=?", (pid,)).fetchone()[0] if logged else 0
                held = bool(details.get("needsReview"))
                if decision is None and details.get("disagreedRevision"):
                    said, = db.execute("select previous from decisions where pid=? and revision=?",
                                       (pid, details["disagreedRevision"])).fetchone()
                    found["decisions"].add((root.name, pid, said, details.get("pixels"), trial, 0))
                    found["disputes"].add((root.name, pid))
                elif decision is not None and not held and details.get("sourceRun"):
                    found["repeats"].add((root.name, pid, details["sourceRun"], decision))
                elif decision is not None and not held:
                    found["decisions"].add((root.name, pid, decision, details.get("pixels"), trial, 0))
                word = "REVIEW" if held else decision or json.loads(result).get("verdict")
                found["records"][f"{root.name}-{pid}"] = (label.get(word, "재검"), decision, events, details.get("sourceRun"))
            found["counts"][root.name] = sorted(db.execute(
                "select processed,bucket,pending,blocked,count(*) from status_values group by 1,2,3,4"))
    verdicts = [record[0] for record in found["records"].values()]
    found["totals"] = (len(verdicts), verdicts.count("합격"), verdicts.count("불합격"), verdicts.count("재검"))
    return found


def test_one_routine_rebuilds_every_derived_store_and_each_matches_a_recount_from_the_history(server, monkeypatch):  # noqa: F811
    from backend import team_restore

    app, api = server
    _, base, project = goodbad(app, api, "이력에서 다시 만든 파생 기록")
    stand_in(monkeypatch, held_pass)
    api.put(base + "/review/settings", json={"secondCheckPercent": 100}).raise_for_status()
    disputed = other_photo(api, base, 1)
    with monkeypatch.context() as person:
        person.setattr(inspection, "actor", lambda request: "first")
        assert decide(api, disputed, terminal(api, disputed), 1, "NG", 0).status_code == 200
    disagree(api, base, vote="OK")  # a second person disagrees: the photo waits, the reject stays in dispute
    api.put(base + "/review/settings", json={"secondCheckPercent": 0}).raise_for_status()
    first, summary, copies = three_runs(api, base)  # a person's pass and two repeats of it
    rejected = other_photo(api, base, 2)
    assert decide(api, rejected, terminal(api, rejected), 1, "NG", 0).status_code == 200
    waiting = other_photo(api, base, 3)
    terminal(api, waiting)
    assert stored_derivatives(project) == recounted_from_history(project)  # in step while the service runs
    ledger_file = store.v2_dir(project) / decision_records.FILE
    archived = ledger_file.read_bytes()  # a backup stores the ledger first ...
    # ... and people keep working before it stores the inspections: a reversal that returns both repeats, a
    # confirmation of one of them, an undo and a first decision.
    assert decide(api, first, summary, 1, "NG", 1, override=True).status_code == 200
    until(lambda: [passed(api, run) for run in copies] == [0, 0], 30)
    # C1 (round 6; adjusted by the worker): the later inspections never repeated the pass, so this is the first
    # decision on copies[0] (revision 0; before C1, a confirmation of its returned repeat at revision 2).
    assert decide(api, copies[0], api.get(copies[0]).json(), 1, "OK", 0).status_code == 200
    undone = api.delete(f"{rejected}/photos/1/decision",
                        params=dict(revision=1, policyRevision=api.get(rejected).json()["policyRevision"]))
    assert undone.status_code == 200, undone.text
    assert decide(api, waiting, api.get(waiting).json(), 1, "OK", 0).status_code == 200
    assert carried.idle(30)
    history = recounted_from_history(project)
    assert history["disputes"] and history["decisions"] and len(history["records"]) == 6
    assert stored_derivatives(project) == history
    # The restored installation: the older ledger beside the newer inspections. Restore removes the notes
    # that say which inspections the ledger follows.
    ledger_file.write_bytes(archived)
    team_restore._distrust_derived(Path(project["project_dir"]).parent.parent)
    stale = stored_derivatives(project)
    assert stale["records"] != history["records"] and stale["decisions"] != history["decisions"]
    assert stale["totals"] != history["totals"]
    carried._built.clear()  # the service starts: the same routine as after an upgrade and at every start
    carried.ensure(project)
    assert stored_derivatives(project) == recounted_from_history(project) == history
    totals, shown = trends(api, base), ledger(api, base)
    # A pass that may not leave now is listed as a re-check; the word the history gives stands beside it.
    assert {key: shown[key].get("recordedVerdict") or shown[key]["verdict"] for key in history["records"]} == {
        key: record[0] for key, record in history["records"].items()}
    held = {key: shown[key]["reasons"] for key in history["records"] if shown[key].get("recordedVerdict")}
    assert held == {run_id(copies[0]) + "-1": ["conflicting_decisions"]}   # confirmed while the original rejects it
    total, given, failed, pending = history["totals"]   # the sums count that pass as the list shows it
    assert (totals["total"], totals["passed"], totals["failed"], totals["pending"]) == (
        total, given - len(held), failed, pending + len(held))


def test_a_start_reads_again_only_the_inspections_whose_mark_the_ledger_does_not_follow(server, monkeypatch):  # noqa: F811
    app, api = server
    _, base, project = goodbad(app, api, "표식이 맞으면 다시 읽지 않음")
    stand_in(monkeypatch, held_pass)
    first, summary, copies = three_runs(api, base)
    read, reread = [], carried._reread
    monkeypatch.setattr(carried, "_reread", lambda project, root, state: (read.append(root.name), reread(project, root, state))[1])
    carried._built.clear()
    carried.ensure(project)  # a start after an orderly stop: every mark is the one the ledger follows
    assert read == []
    # A write to one inspection that the ledger did not take part in (another tool, an interrupted update).
    with closing_connection(inspection.home(project) / run_id(copies[0]) / "run.sqlite") as db:
        db.execute("update photos set decision=null,reviewer=null,reviewedAt=null where id=1")
        details = json.loads(db.execute("select details from evidence where pid=1").fetchone()[0])
        db.execute("update evidence set details=? where pid=1", (json.dumps(dict(details, sourceRun=None)),))
        db.commit()
    carried._built.clear()
    carried.ensure(project)
    assert read == [run_id(copies[0])]  # that one alone, and what was derived from it follows it again
    assert stored_derivatives(project) == recounted_from_history(project)
    assert index_rows(project, "photo_copies", f"run='{run_id(copies[0])}'") == []
    # An index known to disagree with an inspection is read again in full, whatever the marks say.
    carried.forget(project)
    carried.ensure(project)
    assert sorted(read[1:]) == sorted(run_id(run) for run in (first, *copies))


def test_an_undo_never_turns_another_persons_reject_into_the_models_pass(server, monkeypatch):  # noqa: F811
    app, api = server
    _, base, _ = goodbad(app, api, "다른 사람의 불합격을 되돌림")
    stand_in(monkeypatch, model_pass)
    assert allow_exception(api, base).status_code == 200
    run = upload(api, base, ["part.png"])
    summary = terminal(api, run)

    def undo(revision):
        return api.delete(f"{run}/photos/1/decision", params=dict(revision=revision, policyRevision=summary["policyRevision"]))

    with monkeypatch.context() as person:
        person.setattr(inspection, "actor", lambda request: "first")
        assert decide(api, run, summary, 1, "NG", 0, override=True).status_code == 200
        # Even the person's own slip: taking the reject back does not make the photo the model's pass again.
        assert undo(1).status_code == 200 and passed(api, run) == 0 and photo(api, run)["needsReview"]
        assert decide(api, run, summary, 1, "NG", 2).status_code == 200
    with monkeypatch.context() as person:
        person.setattr(inspection, "actor", lambda request: "second")
        assert decide(api, run, summary, 1, "OK", 3, override=True).status_code == 200
        restored = undo(4)  # takes the pass back: the first person's reject stands again, as theirs
        assert restored.status_code == 200, restored.text
        row = photo(api, run)
        assert (row["decision"], row["reviewer"], row["needsReview"]) == ("NG", "first", False), row
        taken = undo(5)  # ... and now takes the other person's reject away
        assert taken.status_code == 200, taken.text
    row = photo(api, run)
    assert row["decision"] is None and row["needsReview"] and passed(api, run) == 0, row
    later = upload(api, base, ["part.png"])
    terminal(api, later)
    assert passed(api, later) == 0, photo(api, later)  # the reject still weighs on the same picture elsewhere
    with monkeypatch.context() as person:
        person.setattr(inspection, "actor", lambda request: "third")
        # A third person's pass is one more disagreement with the first person's reject (verdicts rule 2) ...
        assert decide(api, run, summary, 1, "OK", 6).status_code == 200
        assert passed(api, run) == 0
        # ... and a manager settles it, with a reason.
        assert api.post(f"{run}/photos/1/settlement", json=dict(
            decision="OK", reason="부품을 다시 확인했습니다.", revision=7,
            policyRevision=summary["policyRevision"])).status_code == 200
        # Both good opinions are the same person's: the reject still counts until a fourth person says good too.
        assert passed(api, run) == 0 and photo(api, run)["returnedFor"] == "settlement_open"
        person.setattr(inspection, "actor", lambda request: "fourth")
        assert decide(api, run, summary, 1, "OK", 8).status_code == 200
    row = photo(api, run)
    assert (row["decision"], row["reviewer"], row["needsReview"]) == ("OK", "third", False) and passed(api, run) == 1, row


def test_a_reject_that_its_own_author_takes_back_leaves_the_photo_waiting_here_and_in_new_inspections(server, monkeypatch):  # noqa: F811
    app, api = server
    _, base, _ = goodbad(app, api, "자신의 불합격을 되돌림")
    stand_in(monkeypatch, model_pass)
    assert allow_exception(api, base).status_code == 200
    run = upload(api, base, ["part.png"])
    summary = terminal(api, run)
    assert passed(api, run) == 1  # the model's automatic pass under the exception

    def undo(revision):
        return api.delete(f"{run}/photos/1/decision", params=dict(revision=revision, policyRevision=summary["policyRevision"]))

    assert decide(api, run, summary, 1, "NG", 0, override=True).status_code == 200
    taken = undo(1)
    assert taken.status_code == 200, taken.text
    row = photo(api, run)
    assert row["decision"] is None and row["needsReview"] and passed(api, run) == 0, row
    later = upload(api, base, ["part.png"])  # the same picture, the same model and criterion
    terminal(api, later)
    assert passed(api, later) == 0 and photo(api, later)["needsReview"], photo(api, later)
    # A person passes it. Taking that pass back returns to waiting, never to the model's pass.
    assert decide(api, run, summary, 1, "OK", 2).status_code == 200 and passed(api, run) == 1
    assert undo(3).status_code == 200 and passed(api, run) == 0 and photo(api, run)["needsReview"]
    # The other direction is unchanged: a pass put over the model's reject and taken back is a reject again.
    stand_in(monkeypatch, lambda name: dict(prediction="NG", confidence=.99, verdict="NG"))
    rejected = other_photo(api, base, 7)
    status = terminal(api, rejected)
    assert decide(api, rejected, status, 1, "OK", 0, override=True).status_code == 200
    back = api.delete(f"{rejected}/photos/1/decision", params=dict(revision=1, policyRevision=status["policyRevision"]))
    assert back.status_code == 200 and not photo(api, rejected)["needsReview"], back.text
    assert api.get(rejected).json()["counts"] == {"NG": 1}


def test_the_approval_card_of_an_undo_is_told_what_the_undo_leaves():
    from backend.api.v2 import line_inference

    def record(first, history, **more):
        return dict(initialVerdict=first, overrideHistory=history, humanVerdict=history[-1]["decision"], **more)

    ng = dict(actor="first", at="2026-12-18T00:01:00+00:00", revision=1, decision="NG", previous=None)
    ok_over = dict(actor="second", at="2026-12-18T00:02:00+00:00", revision=2, decision="OK", previous="NG")
    assert line_inference.after_undo(record("합격", [ng]), "first") == "REVIEW"   # own reject of the model's pass
    assert line_inference.after_undo(record("합격", [ng]), "second") == "REVIEW"  # another person's reject
    assert line_inference.after_undo(record("합격", [ng, ok_over]), "second") == "NG"  # the reject stands again
    ok = dict(actor="first", at="2026-12-18T00:01:00+00:00", revision=1, decision="OK", previous=None)
    # After a person acted the model's own pass never answers again (verdicts rule 4), rejected or not.
    assert line_inference.after_undo(record("합격", [ok]), "first") == "REVIEW"
    assert line_inference.after_undo(record("불합격", [ok]), "first") == "NG"
    assert line_inference.after_undo(record("재검", [ok]), "first") == "REVIEW"
    carried_pass = record("합격", [ng], initialCarriedDecision=dict(decision="OK", sourceRun="a" * 32))
    assert line_inference.after_undo(carried_pass, "first") == "OK"      # a person's pass it repeated, if it still stands
    assert line_inference.after_undo(carried_pass, "second") == "REVIEW"


def test_a_line_undo_restores_the_decision_before_it_and_never_drops_another_persons_reject(team, monkeypatch):  # noqa: F811
    app, api = team
    api.headers.update(login(api, "admin"))
    _, base, project = goodbad(app.state.core, api, "라인 기록의 되돌리기")
    stand_in(monkeypatch, model_pass)
    line_pass(project, monkeypatch, png(dot=0), "part-1")
    url = base + "/line-decisions/line-pass/confirmation"

    def confirm(person, revision, verdict):
        with monkeypatch.context() as acting:
            acting.setattr(inspection, "actor", lambda request: person)
            # No photo of this record was kept: a pass states that the part itself was checked.
            stated = dict(partChecked=True, note="부품을 직접 확인했습니다.") if verdict == "OK" else {}
            return api.put(url, json=dict(revision=revision, verdict=verdict, **stated))

    assert confirm("first", 0, "NG").json()["verdict"] == "불합격"
    # Another person's pass over a standing reject is a disagreement: the record waits with both decisions.
    disputed = confirm("second", 1, "OK")
    assert disputed.status_code == 200 and disputed.json()["verdict"] == "재검", disputed.text
    assert disputed.json()["reasons"] == ["conflicting_decisions"]
    restored = confirm("second", 2, None)  # the disagreement is taken back: the first person's reject stands again
    assert restored.status_code == 200 and restored.json()["verdict"] == "불합격", restored.text
    assert ledger(api, base)["line-pass"]["overrideHistory"][-1]["decision"] == "NG"
    dropped = confirm("second", 3, None)  # an undo of the other person's reject is a disagreement: no pass
    assert dropped.status_code == 200 and dropped.json()["verdict"] == "재검", dropped.text
    assert dropped.json()["reasons"] == ["conflicting_decisions"]
    # A third person's pass does not settle it either; only the reject's author or a manager's settlement does.
    assert confirm("third", 4, "OK").json()["verdict"] == "재검"
    again = confirm("third", 5, None)  # and no later undo brings the first answer back
    assert again.status_code == 200 and again.json()["verdict"] == "재검", again.text
    assert trends(api, base)["passed"] == 0


def test_the_upgrade_follows_withdraws_or_marks_unverified_each_line_pass_of_an_earlier_version(team, monkeypatch):  # noqa: F811
    app, api = team
    api.headers.update(login(api, "admin"))
    _, base, project = goodbad(app.state.core, api, "이전 판의 라인 합격 세 가지")
    stand_in(monkeypatch, held_pass)
    folder = Path(project["project_dir"])
    key = api.post(base + "/inference-keys", json={"name": "검사 라인"}).json()["key"]
    sources, answers = [], []
    for number in range(3):
        run = upload(api, base, [f"part{number}.png"]) if number == 0 else other_photo(api, base, number)
        summary = terminal(api, run)
        assert decide(api, run, summary, 1, "OK", 0).status_code == 200
        sources.append((run, summary))
        name, data = (("part0.png", png(dot=0)) if number == 0 else (f"other{number}.png", png(dot=10 + number)))
        with monkeypatch.context() as earlier:
            # C1 (round 6; adjusted by the worker): the line passes are answered as an earlier release answered them.
            as_an_earlier_release_answered(earlier)
            answer = api.post(base + "/models/operating/infer", files={"file": (name, data, "image/png")},
                              headers={"Authorization": "Bearer " + key, "Idempotency-Key": f"part-{number}"}).json()
        assert answer["verdict"] == "합격" and answer["decisionSourceRun"] == run_id(run), answer
        answers.append(answer["decisionId"])
    # What an installation of the earlier version holds: nothing follows these passes. Since then the second
    # one's original was reversed, and the third record no longer says who decided its original.
    lose_all(project)
    with decision_records.connection(store.v2_dir(project)) as db:
        db.execute("delete from mes.line_copies")
        db.execute("delete from mes.carry_lines")
        body = json.loads(db.execute("select body from mes.decisions where id=?", (answers[2],)).fetchone()[0])
        body["carriedDecision"].update(reviewer=None, reviewedAt=None)
        db.execute("update mes.decisions set body=? where id=?", (json.dumps(body, ensure_ascii=False), answers[2]))
    assert decide(api, sources[1][0], sources[1][1], 1, "NG", 1, override=True).status_code == 200
    left = ledger(api, base)[answers[1]]   # the earlier version left it a pass; no exit of this version says so
    assert (left["verdict"], left["recordedVerdict"]) == ("재검", "합격"), left
    # C1 (round 6): no pass is carried, so the upgrade withdraws all three (before C1 it followed the first,
    # withdrew the second and marked the third unverified). The administrator sees the count before upgrading.
    assert team_upgrade_precheck.line_passes(folder) == (0, 3, 0)
    assert [row for row in team_upgrade_precheck.line_passes_to_review(folder.parent.parent)] == [(folder, (0, 3, 0))]
    for _ in range(2):  # the upgrade step, and the same step again
        carried._built.clear()
        carried.ensure(project)
        records = ledger(api, base)
        assert [records[answer]["verdict"] for answer in answers] == ["재검", "재검", "재검"]
        assert [records[answer]["reasons"] for answer in answers] == [["carried_pass_ended"]] * 3
        assert team_upgrade_precheck.line_passes(folder) == (0, 0, 0)
    assert trends(api, base)["passed"] == 3 - 1  # three decided photos less the reversal; no line pass
    assert decide(api, sources[0][0], sources[0][1], 1, "NG", 1, override=True).status_code == 200
    assert ledger(api, base)[answers[0]]["verdict"] == "재검"
    # A withdrawn record without a kept photo can still be decided by the person who checked the part.
    settled = api.put(base + f"/line-decisions/{answers[2]}/confirmation", json={"revision": 0, "verdict": "NG"})
    assert settled.status_code == 200 and settled.json()["verdict"] == "불합격", settled.text
    assert api.get(base + "/operations-status").json()["withdrawnLinePasses"]["count"] == 2


@pytest.mark.parametrize("damage", (b'{"name": "\xff"}', b'{"source": "ap'), ids=("no UTF-8", "cut off"))
def test_one_damaged_record_does_not_hide_the_line_passes_from_the_upgrade_report(tmp_path, damage):
    """The report ran into the damaged row and said 0 for the whole project. Run as deploy/upgrade runs it, from stdin."""
    folder = tmp_path / "projects" / "part"
    (folder / "v2").mkdir(parents=True)
    repeated = dict(source="api", verdict="합격", humanVerdict=None, carriedDecision=dict(sourceRun="a"))
    unlinked = dict(source="api", verdict="합격", humanVerdict="OK", initialReasons=["operator_decision"], overrideHistory=[])
    alone = dict(source="api", verdict="합격", humanVerdict="OK", overrideHistory=[dict(decision="OK", act="confirm")])
    with sqlite3.connect(folder / "v2" / "line-decisions.sqlite") as db:
        db.execute("create table decisions(id text primary key,body text)")
        db.executemany("insert into decisions values(?,?)", [
            (name, json.dumps(record)) for name, record in dict(b=repeated, c=unlinked, d=alone).items()])
    with sqlite3.connect(folder / "v2" / "catalog.sqlite") as db:
        db.execute("create table meta(id integer primary key,body text)")
        db.execute("insert into meta values(1,?)", (json.dumps(dict(secondCheckPercent=100)),))

    def report():
        text = opened_precheck.script()
        ran = subprocess.run([sys.executable, "-", str(tmp_path)], input=text, capture_output=True, text=True,
                             encoding="utf-8", cwd=tmp_path, timeout=60)
        assert ran.returncode == 0, ran.stderr
        return ran.stderr.splitlines()

    assert team_upgrade_precheck.line_passes(folder) == (0, 2, 0)
    said, alone = report(), team_upgrade_precheck.single_person_line_passes(folder)
    assert alone and not any("읽을 수 없는 결정 기록" in line for line in said)
    with sqlite3.connect(folder / "v2" / "line-decisions.sqlite") as db:
        db.execute("insert into decisions values('a',cast(? as text))", (damage,))
        db.execute("insert into decisions values(cast(x'61ff' as text),cast(? as text))", (damage,))
    assert team_upgrade_precheck.line_passes(folder) == (0, 2, 0)
    assert team_upgrade_precheck.single_person_line_passes(folder) == alone
    line, = (line for line in report() if "읽을 수 없는 결정 기록" in line)
    assert "2건" in line and [other for other in report() if other != line] == said


def other_photo(api, base, number):
    sent = api.post(base + "/models/model/inspections/upload",
                    files=[("files", (f"other{number}.png", png(dot=10 + number), "image/png"))])
    assert sent.status_code == 202, sent.text
    return base + "/inspections/" + sent.json()["id"]


def test_an_inspection_left_unfinished_by_a_stop_is_finished_after_the_next_start(tmp_path, monkeypatch):
    from backend.main import create_app
    monkeypatch.setenv("VISION_AI_STUDIO_USER_DATA_DIR", str(tmp_path / "state"))

    def slow(name):
        time.sleep(.2)
        return model_pass(name)

    def judged_now():
        with closing_connection(inspection.home(project) / run_id(run) / "run.sqlite") as db:
            return db.execute("select count(*) from photos where result is not null").fetchone()[0]

    stand_in(monkeypatch, slow)
    app = create_app(project_dir=str(tmp_path / "projects"))
    with TestClient(app, headers={"X-Vision-Token": app.state.api_token}) as api:
        _, base, project = goodbad(app, api, "멈춤 뒤 이어서 검사")
        assert allow_exception(api, base).status_code == 200
        run = upload(api, base, [f"p{i}.png" for i in range(8)])
        until(lambda: judged_now() >= 1, 30)  # the service stops as soon as the first photo is judged
    until(lambda: not inspection._workers, 30)
    judged = judged_now()
    assert 0 < judged < 8  # stopped in the middle; the rest is unjudged, not passed
    time.sleep(1)
    assert judged_now() == judged  # and nothing is judged while the service is down

    app = create_app(project_dir=str(tmp_path / "projects"))
    with TestClient(app, headers={"X-Vision-Token": app.state.api_token}) as api:
        until(lambda: judged_now() == 8, 30)  # nobody has opened it: the start itself resumes it
        finished = terminal(api, run)
        assert finished["state"] == "completed" and finished["processed"] == 8, finished
    until(lambda: not inspection._workers, 30)
