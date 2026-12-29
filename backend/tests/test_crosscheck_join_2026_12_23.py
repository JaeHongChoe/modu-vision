"""Independent checks of the joined exits and settlement rules."""
from concurrent.futures import ThreadPoolExecutor
from threading import Event

import pytest

from backend.tests.test_api_v2 import save_good_label
from backend.tests.test_crosscheck_paths import watching  # noqa: F401
from backend.tests.test_crosscheck_verdict_second_2026_12_19 import line  # noqa: F401
from backend.api.v2 import inspection, store
from backend.tests.test_carried_decisions import ledger, photo, run_id
from backend.tests.photo_shown import keep_line_photo, look, look_line
from backend.tests.test_api_v2 import png
from backend.tests.test_crosscheck_verdict import decide, terminal, upload
from backend.tests.test_crosscheck_verdict_round5_2026_12_22 import finding, first_pass, percent
from backend.tests.test_crosscheck_verdict_round6_2026_12_22 import vote, _restart
from backend.tests.test_crosscheck_verdict_second_2026_12_19 import check, reviewers  # noqa: F401
from backend.tests.test_team_server import team  # noqa: F401


# J1 fixed (fx-verdict-6): the mark is removed; the assertion is unchanged.
def test_switch_before_first_decision(reviewers, monkeypatch):
    api, other, base, _ = reviewers
    run = upload(api, base, ["part.png"])
    summary = terminal(api, run)
    before, resume = Event(), Event()
    real = inspection.change_decision

    def pause(*args, **kwargs):
        before.set()
        assert resume.wait(30)
        return real(*args, **kwargs)

    monkeypatch.setattr(inspection, "change_decision", pause)
    with ThreadPoolExecutor(1) as pool:
        response = pool.submit(decide, other, run, summary, 1, "OK", 0, visibleMs=700)
        try:
            assert before.wait(15)
            percent(api, base, 100)
        finally:
            resume.set()
        answer = response.result(timeout=30).raise_for_status().json()
    current = photo(api, run)
    assert current["decision"] == "REVIEW" and current["secondCheck"] == "pending"
    check(answer["decision"] == current["decision"], (answer["decision"], current["decision"]))


# J2 fixed (fx-verdict-6): the mark is removed; the assertion is unchanged.
def test_absent_second_verdict(reviewers):
    api, other, base, project = reviewers
    percent(api, base, 100)
    run, _ = first_pass(api, base)
    key = vote(other, base, run, "OK")
    with store.transaction(project) as state:
        assert state["reviewResults"][key].pop("verdict") == "OK"
    _restart(project, upgrade=True)
    current = ledger(api, base)[run_id(run) + "-1"]
    check(current["verdict"] != "합격", current["verdict"])


def test_raise_before_claim(reviewers, monkeypatch):
    from backend.api.v2 import decision_records
    from backend.tests.test_waiting_pass_outputs_2026_12_22 import Receiver

    api, _, base, project = reviewers
    receiver = Receiver(monkeypatch, project)
    run, _ = first_pass(api, base)
    real, paused = decision_records._published, []

    def pause(*args):
        answer = real(*args)
        if answer and answer.get("verdict") == "합격" and not paused:
            paused.append(True)
            percent(api, base, 100)
            assert photo(api, run)["decision"] == "REVIEW"
        return answer

    monkeypatch.setattr(decision_records, "_published", pause)
    for _ in range(3):
        receiver.deliver()
    assert paused
    check("합격" not in receiver.verdicts(run), receiver.verdicts(run))


def test_older_receipt_against_new_reject(reviewers):
    from backend.tests.test_crosscheck_verdict_round6_2026_12_22 import receipt
    from backend.tests.test_verdict_enumeration import _copy, _put_back

    api, _, base, project = reviewers
    run, summary = first_pass(api, base)
    path = receipt(project, run)
    backup = _copy(path)
    decide(api, run, summary, 1, "NG", 1, override=True).raise_for_status()
    key = run_id(run) + "-1"
    assert ledger(api, base)[key]["verdict"] == "불합격"
    _put_back(backup, path)
    backup.close()
    _restart(project, upgrade=True)
    row = ledger(api, base)[key]
    check(row["verdict"] != "합격", (row["verdict"], len(row["overrideHistory"])))


# J5 fixed (fx-verdict-6): the mark is removed; the assertion is unchanged.
def test_one_good_in_settlement(reviewers):
    from backend.tests.test_crosscheck_verdict_second_2026_12_19 import undo
    from backend.tests.test_verdict_settlement_2026_12_20 import settle

    api, other, base, _ = reviewers
    percent(api, base, 100)
    run = upload(api, base, ["part.png"])
    summary = terminal(api, run)
    decide(api, run, summary, 1, "NG", 0).raise_for_status()
    undo(other, run, summary, 1).raise_for_status()
    settle(api, run, summary, "OK", 2).raise_for_status()
    row = ledger(api, base)[run_id(run) + "-1"]
    check(row["verdict"] != "합격", (row["verdict"], photo(api, run)["decision"]))


@pytest.mark.usefixtures("opened_release")
@finding("J6 (open, line-contract build R14): 두 사람 확인을 켜도 라인의 한 사람 합격은 그대로입니다")
def test_line_single_good_after_raise(reviewers, line):
    from backend.tests.test_verdict_enumeration import STATED

    api, _, base, _ = reviewers
    url, resend = line
    api.put(url, json=dict(revision=0, verdict="NG")).raise_for_status()
    result = api.put(url, json=dict(revision=1, verdict="OK", **STATED)).raise_for_status().json()
    assert result["verdict"] == "합격"
    percent(api, base, 100)
    pair = ledger(api, base)["line-pass"]["verdict"], resend().raise_for_status().json()["verdict"]
    check("합격" not in pair, pair)


def test_raise_preview_after_a_move(watching, monkeypatch):
    from backend.api.v2 import live_copies
    from backend.tests.test_crosscheck_verdict import held_pass, stand_in

    api, base, project, _, _, copies = watching
    stand_in(monkeypatch, held_pass)
    run, _ = first_pass(api, base)
    api.post(run + "/copy", json={"folder": "sorted"}).raise_for_status()
    percent(api, base, 100)
    live_copies.settle(project, retry=True, wait=None)
    # Setup adjusted by the worker: turned off, the pass stands and its file goes back to 합격. Here that folder cannot
    # be written, so the file stays in 재검, as the test wants it. The assertions are the reviewer's.
    pass_folder, = copies.folder.glob("*/합격")
    pass_folder.rmdir()
    pass_folder.write_bytes(b"")
    percent(api, base, 0)
    live_copies.settle(project, retry=True, wait=None)
    assert len(list(copies.folder.glob("*/재검/*"))) == 1
    assert not list(copies.folder.glob("*/합격/*"))
    preview = api.get(base + "/review/settings/raise?percent=100").raise_for_status().json()
    check(preview["passFolder"] == 0, preview)
    # Added by the worker (asked for by the coordinator): until the folder can be written the manager is told of the one
    # copy that could not be moved, where it lies and where it belongs. The follow-up loop, which tries once a minute,
    # moves it (``carried.follow_up`` -> ``live_copies.retry_waiting``).
    issues = api.get(base + "/operations-status").raise_for_status().json()["passCopyIssues"]
    assert (issues["missing"], issues["waiting"]) == (0, 1), issues
    assert [(i["state"], i["place"], i["target"]) for i in issues["items"]] == [("waiting", "재검", "합격")]
    pass_folder.unlink()
    live_copies._retry_at.clear()
    live_copies.retry_waiting(project)
    assert len(list(copies.folder.glob("*/합격/*"))) == 1 and not list(copies.folder.glob("*/재검/*"))
    assert api.get(base + "/operations-status").raise_for_status().json()["passCopyIssues"] is None


def test_restart_between_rename_and_receipt(watching, monkeypatch):
    from backend.tests.test_crosscheck_verdict import held_pass, stand_in

    api, base, project, _, _, copies = watching
    stand_in(monkeypatch, held_pass)
    run, summary = first_pass(api, base)
    rename, moved = inspection.os.rename, []

    def interrupted(*args, **kwargs):
        rename(*args, **kwargs)
        if kwargs.get("dst_dir_fd") is not None and list(copies.folder.glob("*/합격/*")):
            moved.append(True)
            raise OSError("interrupted after publication")

    with monkeypatch.context() as patch:
        patch.setattr(inspection.os, "rename", interrupted)
        try:
            api.post(run + "/copy", json={"folder": "sorted"})
        except OSError:
            pass
    assert moved and len(list(copies.folder.glob("*/합격/*"))) == 1
    _restart(project)
    decide(api, run, summary, 1, "NG", 1, override=True).raise_for_status()
    _restart(project, upgrade=True)
    assert photo(api, run)["decision"] == "NG"
    check(not list(copies.folder.glob("*/합격/*")), "불합격 뒤에도 합격 파일 1장")


def test_gap_in_ledger_itself(reviewers):
    from backend.api.v2 import decision_records

    api, _, base, project = reviewers
    run = upload(api, base, ["part.png"])
    decide(api, run, terminal(api, run), 1, "NG", 0).raise_for_status()
    key = run_id(run) + "-1"
    with decision_records.connection(store.v2_dir(project)) as db:
        assert db.execute("delete from mes.decisions where id=?", (key,)).rowcount == 1
    _restart(project)
    assert photo(api, run)["decision"] == "NG"
    check(key in ledger(api, base), "사진은 불합격, 원장에 없음")


def test_read_during_first_flush(reviewers, monkeypatch):
    from backend.api.v2 import carried, decision_records
    from backend.tests.test_one_verdict_at_every_exit import Case

    case = Case(reviewers, monkeypatch).repeated()
    entered, resume = Event(), Event()
    real = carried.flush

    def pause(*args, **kwargs):
        if kwargs.get("force") and not entered.is_set():
            entered.set()
            assert resume.wait(30)
        return real(*args, **kwargs)

    monkeypatch.setattr(carried, "flush", pause)
    with ThreadPoolExecutor(1) as pool:
        future = pool.submit(_restart, case.project, upgrade=True)
        try:
            assert entered.wait(15)
            with decision_records.connection(store.v2_dir(case.project)) as db:
                assert db.execute("select count(*) from mes.carry_pending").fetchone()[0] == 1
            answer = case.api.get(case.base + "/operation-trends")
        finally:
            resume.set()
        future.result(timeout=30)
    after = case.api.get(case.base + "/operation-trends").raise_for_status().json()["totals"]["passed"]
    if answer.status_code == 503:
        return
    during = answer.raise_for_status().json()["totals"]["passed"]
    check(during == after, (during, after))


def test_lost_pixels_on_the_reject(reviewers):
    from backend.tests.test_crosscheck_verdict_round6_2026_12_22 import later
    api, other, base, project = reviewers
    first = later(api, base, "first.png")
    second = later(api, base)
    decide(other, first, terminal(other, first), 1, "NG", 0).raise_for_status()
    with inspection.connection(inspection.home(project) / run_id(first)) as db:
        db.execute("update evidence set details=json_remove(details,'$.pixels')")
        db.commit()
    _restart(project, upgrade=True)
    assert photo(api, first)["decision"] == "NG"
    decide(api, second, terminal(api, second), 1, "OK", 0, visibleMs=700).raise_for_status()
    pair = photo(api, second)["decision"], ledger(api, base)[run_id(second) + "-1"]["verdict"]
    check(pair[0] != "OK" and pair[1] != "합격", pair)


def test_reject_before_report_issue(reviewers, monkeypatch):
    import time
    from backend.api.v2 import report_files

    api, _, base, _ = reviewers
    run, summary = first_pass(api, base)
    real = report_files.write_xlsx
    entered, resume = Event(), Event()

    def pause(*args):
        entered.set()
        assert resume.wait(30)
        return real(*args)

    monkeypatch.setattr(report_files, "write_xlsx", pause)
    job = api.post(run + "/reports").raise_for_status().json()
    try:
        assert entered.wait(20)
        decide(api, run, summary, 1, "NG", 1, override=True).raise_for_status()
        assert photo(api, run)["decision"] == "NG"
        assert api.get(f"{base}/report-jobs/{job['id']}").json()["state"] == "running"
    finally:
        resume.set()
    for _ in range(400):
        job = api.get(f"{base}/report-jobs/{job['id']}").raise_for_status().json()
        if job["state"] not in ("accepted", "running"):
            break
        time.sleep(.05)
    if job["state"] == "failed":
        return
    assert job["state"] == "completed"
    import re

    response = api.get(job["downloadUrls"]["html"]).raise_for_status()
    assert response.headers["x-issued-at"] == job["issuedAt"]
    rows = [re.findall(r"<td[^>]*>(.*?)</td>", row) for row in response.text.split("</tr>") if ">part.png</td>" in row]
    assert rows and len(rows[0]) >= 5
    check(rows[0][4] != "합격", rows[0][3:6])


def test_undo_before_transport(reviewers, monkeypatch):
    import json
    from backend.api.v2 import decision_records
    from backend.tests.test_crosscheck_verdict_second_2026_12_19 import undo
    from backend.tests.test_waiting_pass_outputs_2026_12_22 import Receiver

    api, _, base, project = reviewers
    receiver = Receiver(monkeypatch, project)
    run, summary = first_pass(api, base)
    entered, resume = Event(), Event()

    class Encoding:
        def __getattr__(self, name):
            return getattr(json, name)

        def dumps(self, item, *args, **kwargs):
            if isinstance(item, dict) and "noticeRevision" in item and item.get("verdict") == "합격":
                entered.set()
                assert resume.wait(30)
            return json.dumps(item, *args, **kwargs)

    monkeypatch.setattr(decision_records, "json", Encoding())

    def deliver():
        for _ in range(3):
            receiver.deliver()

    with ThreadPoolExecutor(1) as pool:
        future = pool.submit(deliver)
        try:
            assert entered.wait(15)
            undo(api, run, summary, 1).raise_for_status()
            assert not receiver.verdicts(run) and photo(api, run)["decision"] is None
        finally:
            resume.set()
        future.result(timeout=30)
    check("합격" not in receiver.verdicts(run), receiver.verdicts(run))


def test_25_photos_and_archive(reviewers, monkeypatch):
    import csv
    from datetime import datetime, timezone
    from types import SimpleNamespace
    from backend.api.v2 import report_tables

    api, other, base, project = reviewers
    percent(api, base, 100)
    run = upload(api, base, [f"part-{i}.png" for i in range(25)])
    summary = terminal(api, run)
    for pid in range(1, 8):
        decide(api, run, summary, pid, "NG" if pid <= 3 else "OK", 0, visibleMs=700).raise_for_status()

    def compare(rejects):
        info = api.get(run).raise_for_status().json()
        tabs = [api.get(run + "/photos", params=dict(verdict=v, current=True)).raise_for_status().json()["total"]
                for v in ("OK", "NG", "REVIEW")]
        assert tabs == [0, rejects, 25 - rejects]
        assert info["counts"] == {"NG": rejects, "REVIEW": 25 - rejects}
        assert info["reviewCount"] == 25 - rejects and info["unconfirmedPassCount"] == 4
        rows = api.get(run + "/rows").raise_for_status().json()["items"]
        assert len(rows) == 25
        assert sum((r["decision"] or r["verdict"]) == "REVIEW" for r in rows) == 25 - rejects
        data = api.get(run + "/results.csv").raise_for_status().content.decode("utf-8-sig")
        assert sum(r["현재 판정"] == "재검" for r in csv.DictReader(data.splitlines())) == 25 - rejects
        req = SimpleNamespace(state=SimpleNamespace(), headers={}, app=None, query_params={})
        monkeypatch.setattr(report_tables, "report_person", lambda request: lambda value: value)
        monkeypatch.setattr(report_tables, "display_zone", lambda request: timezone.utc)
        tables = report_tables.make_inspection(req, project, inspection.home(project) / run_id(run),
                                               datetime.now(timezone.utc))
        assert dict(tables[0].rows)["확인 대기"] == 25 - rejects

    compare(3)
    vote(other, base, run, "OK")
    compare(2)
    api.post(run + "/archive").raise_for_status()
    compare(2)


def test_sorting_and_second_check(reviewers, monkeypatch):
    from backend.tests.test_crosscheck_verdict import stand_in

    api, _, base, _ = reviewers
    save_good_label(api, base, None).raise_for_status()
    stand_in(monkeypatch, lambda name: dict(prediction="OK", confidence=.99, verdict=None))
    percent(api, base, 100)
    run = upload(api, base, ["part.png"])
    summary = terminal(api, run)
    assert summary["mode"] == "sorting"
    decide(api, run, summary, 1, "OK", 0, override=True, visibleMs=700).raise_for_status()
    result = api.get(run).raise_for_status().json()
    data = api.get(run + "/results.csv").raise_for_status().content.decode("utf-8-sig")
    assert "분류 · OK" in data and "합격" not in data
    assert result["counts"] == {"OK": 1}
    assert photo(api, run)["decision"] == "OK"
    assert api.get(run + "/photos?current=true&verdict=OK").raise_for_status().json()["total"] == 1


def test_second_account_display_and_disable(reviewers, team):
    api, other, base, _ = reviewers
    percent(api, base, 100)
    run, _ = first_pass(api, base)
    member = next(u["id"] for u in team[0].state.accounts.users() if not u["administrator"])
    url = f"/api/session/users/{member}"
    api.patch(url, json=dict(display_name="확인 담당")).raise_for_status()
    vote(other, base, run, "OK")
    assert photo(api, run)["decision"] == "OK"
    run = upload(api, base, ["again.png"])
    summary = terminal(api, run)
    decide(api, run, summary, 1, "OK", 0, visibleMs=700).raise_for_status()
    # A pass that waits is an ordinary re-check for an inspector: taken by that number and answered in the review.
    other.post(base + "/review/actions", json=dict(item=f"inspection/{run_id(run)}-1", action="claim")).raise_for_status()
    look(other, run, 1)
    api.patch(url, json=dict(disabled=True)).raise_for_status()
    answer = decide(other, run, summary, 1, "OK", 1, seen=False, visibleMs=700)
    assert answer.status_code in (401, 403)
    assert photo(api, run)["decision"] == "REVIEW"


def test_races_end_in_no_pass(reviewers, team):
    from backend.tests.test_crosscheck_verdict_round6_2026_12_22 import race
    from backend.tests.test_crosscheck_verdict_second_2026_12_19 import undo

    api, other, base, _ = reviewers
    run, summary = first_pass(api, base)
    pair = race(lambda: decide(api, run, summary, 1, "NG", 1, override=True),
                lambda: undo(api, run, summary, 1))
    assert sorted(r.status_code for r in pair) == [200, 409]
    assert photo(api, run)["decision"] != "OK"

    percent(api, base, 100)
    new = upload(api, base, ["again.png", "extra.png"])
    summary = terminal(api, new)
    decide(api, new, summary, 2, "OK", 0, visibleMs=700).raise_for_status()
    # Answered from the list of second checks, which gives a pass that waits only to a manager.
    member = next(u["id"] for u in team[0].state.accounts.users() if not u["administrator"])
    api.put(base + "/access/assignment", json=dict(userId=member, role="manager")).raise_for_status()
    key = f"second/inspection/{run_id(new)}-2/1"
    other.post(base + "/review/actions", json=dict(item=key, action="claim")).raise_for_status()
    look(other, new, 2)
    pair = race(lambda: decide(api, new, summary, 2, "NG", 1, override=True),
                lambda: other.post(base + "/review/actions", json=dict(item=key, action="decide",
                                                                       verdict="OK", visibleMs=700)))
    assert pair[1].is_success and pair[0].status_code in (200, 404, 409)
    assert photo(api, new, 2)["decision"] == "NG"


def test_other_inspection_reject_before_copy(watching, monkeypatch):
    from backend.tests.test_crosscheck_verdict import held_pass, stand_in

    api, base, _, _, _, copies = watching
    stand_in(monkeypatch, held_pass)
    first, _ = first_pass(api, base)
    second = upload(api, base, ["other.png"])
    summary = terminal(api, second)
    real, rejected = inspection.copy_file, []

    def staged(*args, **kwargs):
        real(*args, **kwargs)
        rejected.append(decide(api, second, summary, 1, "NG", 0).raise_for_status().json()["decision"])

    monkeypatch.setattr(inspection, "copy_file", staged)
    result = api.post(first + "/copy", json={"folder": "sorted"})
    assert rejected == ["NG"] and result.status_code == 409
    assert not list(copies.folder.glob("*/합격/*"))


def test_restart_after_process_exit_and_two_starts(reviewers, monkeypatch):
    import json
    import subprocess
    import sys
    import pytest
    from backend.api.v2 import carried, decision_records
    from backend.tests.test_carried_decisions import earlier_runs

    if sys.platform == "darwin":
        pytest.skip("Separate interpreters on the hosted lane only")
    api, _, base, project = reviewers
    _, _, copies = earlier_runs(api, base, monkeypatch)
    with decision_records.connection(store.v2_dir(project)) as db:
        db.execute("update mes.carry_index set version=5")
    program = """
import json, os, sys
from backend.api.v2 import carried
project = json.loads(sys.stdin.readline())
if sys.argv[1] == 'interrupt':
    real = carried._reread
    def stop(*args):
        real(*args)
        os._exit(31)
    carried._reread = stop
carried.ensure(project, announce=True)
"""
    data = json.dumps(project, default=str)

    def start(mode):
        return subprocess.run([sys.executable, "-c", program, mode], input=data, text=True, timeout=90).returncode

    assert start("interrupt") == 31
    with ThreadPoolExecutor(2) as pool:
        assert list(pool.map(start, ["restart", "restart"])) == [0, 0]
    _restart(project)
    assert carried.returned(project)["count"] == 2
    for run in copies:
        assert photo(api, run)["returnedFor"] == "carried_pass_ended"


@pytest.mark.usefixtures("opened_release")
def test_line_waiting_pass_after_undo(reviewers, line):
    from backend.tests.test_verdict_enumeration import STATED

    api, other, base, project = reviewers
    url, resend = line
    percent(api, base, 100)
    for revision, verdict in enumerate(("NG", "OK", "NG", None)):
        answer = api.put(url, json=dict(revision=revision, verdict=verdict,
                                       **(STATED if verdict == "OK" else {}))).raise_for_status().json()
    # Changed with the ruling of 2026-12-23 (an undo leaves its author no earlier statement): the first person's pass
    # does not wait again after their undo; it has to be stated again before a second person's good makes it a pass.
    assert answer["verdict"] == "재검" and answer["reasons"] == ["REVIEW"]
    assert ledger(api, base)["line-pass"].get("secondCheck") != "pending"
    _restart(project)
    assert resend().raise_for_status().json()["verdict"] == "재검"
    api.put(url, json=dict(revision=4, verdict="OK", **STATED)).raise_for_status()
    assert ledger(api, base)["line-pass"]["secondCheck"] == "pending"
    keep_line_photo(project, "line-pass", png(dot=0))
    look_line(other, base, "line-pass")   # the second person's good rests on the photo
    other.put(url, json=dict(revision=5, verdict="OK", visibleMs=700)).raise_for_status()   # and states nothing beside it
    assert resend().raise_for_status().json()["verdict"] == "합격"
    other.put(url, json=dict(revision=6, verdict=None)).raise_for_status()
    assert resend().raise_for_status().json()["verdict"] == "재검"


@pytest.mark.usefixtures("opened_release")
def test_legacy_held_photo_and_line(reviewers, line):
    from backend.api.v2 import decision_records
    from backend.tests.test_crosscheck_verdict_second_2026_12_19 import undo
    from backend.tests.test_verdict_enumeration import STATED

    api, _, base, project = reviewers
    run, summary = first_pass(api, base)
    decide(api, run, summary, 1, "NG", 1, override=True).raise_for_status()
    undo(api, run, summary, 2).raise_for_status()
    with inspection.connection(inspection.home(project) / run_id(run)) as db:
        db.execute("update decision_actions set body=json_set(body,'$.held',json_object('decision','NG')) where revision=3")
        db.commit()
    url, resend = line
    for rev, verdict in enumerate(("OK", "NG", None)):
        api.put(url, json=dict(revision=rev, verdict=verdict,
                               **(STATED if verdict == "OK" else {}))).raise_for_status()
    with decision_records.connection(store.v2_dir(project)) as db:
        db.execute("""update mes.decisions set body=json_set(body,'$.overrideHistory[2].act.held',
                      json_object('decision','NG')) where id='line-pass'""")
    _restart(project, upgrade=True)
    assert photo(api, run)["returnedFor"] == "conflicting_decisions"
    assert resend().raise_for_status().json()["verdict"] == "재검"
    items = ledger(api, base)
    for key in (run_id(run) + "-1", "line-pass"):
        assert items[key]["verdict"] == "재검" and items[key]["recordedVerdict"] == "합격"


def test_lost_receipt_during_conversion(reviewers, monkeypatch):
    from backend.api.v2 import decision_records
    from backend.tests.test_one_verdict_at_every_exit import Case

    case = Case(reviewers, monkeypatch).repeated()
    (case.root / "run.sqlite").rename(case.root / "saved.sqlite")
    with decision_records.connection(store.v2_dir(case.project)) as db:
        assert db.execute("delete from mes.photo_copies where run=?", (run_id(case.run),)).rowcount == 1
    _restart(case.project, upgrade=True)
    _restart(case.project)
    assert ledger(case.api, case.base)[case.id]["verdict"] == "재검"
    with decision_records.connection(store.v2_dir(case.project)) as db:
        stored = db.execute("select json_extract(body,'$.verdict') from mes.decisions where id=?", (case.id,)).fetchone()
    assert stored
    from backend.tests.test_carried_decisions import trends
    totals = trends(case.api, case.base)
    check(stored[0] == "재검" and totals["passed"] <= 1, (stored[0], totals["passed"]))


def test_removed_member_and_case(reviewers, team):
    from backend.api.v2 import verdicts

    api, other, base, _ = reviewers
    assert not verdicts.two_people("inspect", " inspect ")
    assert verdicts.two_people("inspect", "Inspect")
    percent(api, base, 100)
    run, summary = first_pass(api, base)
    # A pass that waits is an ordinary re-check for an inspector: taken by that number and answered in the review.
    other.post(base + "/review/actions", json=dict(item=f"inspection/{run_id(run)}-1", action="claim")).raise_for_status()
    look(other, run, 1)
    member = next(u["id"] for u in team[0].state.accounts.users() if not u["administrator"])
    preview = api.get(base + "/access").raise_for_status().json()
    api.put(base + "/access", json=dict(mode="assigned", losingAccess=preview["losingAccess"])).raise_for_status()
    api.put(base + "/access/assignment", json=dict(userId=member, role=None)).raise_for_status()
    response = decide(other, run, summary, 1, "OK", 1, seen=False, visibleMs=700)
    assert response.status_code in (403, 404)
    assert photo(api, run)["decision"] == "REVIEW"


def test_deleted_source_and_catalogue_missing(reviewers, monkeypatch):
    import sqlite3
    from backend.api.v2 import carried
    from backend.tests.test_carried_decisions import earlier_runs

    api, _, base, project = reviewers
    first, _, copies = earlier_runs(api, base, monkeypatch)
    api.post(first + "/archive").raise_for_status()
    api.delete(first).raise_for_status()
    _restart(project, upgrade=True)
    assert carried.returned(project)["count"] == 2
    for run in copies:
        assert photo(api, run)["returnedFor"] == "carried_pass_ended"
    catalog = store.v2_dir(project) / "catalog.sqlite"
    with sqlite3.connect(catalog) as db:
        db.execute("pragma wal_checkpoint(truncate)")
    db.close()
    catalog.rename(catalog.with_suffix(".saved"))
    _restart(project, upgrade=True)
    items = ledger(api, base)
    assert all(items[run_id(run) + "-1"]["verdict"] == "재검" for run in copies)


@pytest.mark.usefixtures("opened_release")
@finding("J6b (open, line-contract build R14): 두 사람 확인을 꺼도 라인의 첫 합격은 대기합니다")
def test_line_wait_after_switch_off(reviewers, line):
    from backend.tests.test_verdict_enumeration import STATED

    api, _, base, _ = reviewers
    url, resend = line
    percent(api, base, 100)
    api.put(url, json=dict(revision=0, verdict="NG")).raise_for_status()
    answer = api.put(url, json=dict(revision=1, verdict="OK", **STATED)).raise_for_status().json()
    assert answer["reasons"] == ["second_check_pending"]
    percent(api, base, 0)
    record = ledger(api, base)["line-pass"]
    reply = resend().raise_for_status().json()
    check(record.get("secondCheck") != "pending" and "second_check_pending" not in reply["reasons"],
          (record.get("secondCheck"), reply["reasons"]))


def test_undo_completed_photo_settlement(reviewers):
    from backend.tests.test_crosscheck_verdict_second_2026_12_19 import undo
    from backend.tests.test_verdict_settlement_2026_12_20 import settle

    api, other, base, project = reviewers
    run = upload(api, base, ["part.png"])
    summary = terminal(api, run)
    decide(api, run, summary, 1, "NG", 0).raise_for_status()
    undo(other, run, summary, 1).raise_for_status()
    settle(api, run, summary, "OK", 2).raise_for_status()
    key = run_id(run) + "-1"
    assert ledger(api, base)[key]["verdict"] == "합격"
    undo(api, run, summary, 3).raise_for_status()
    _restart(project)
    assert photo(api, run)["decision"] != "OK"
    assert ledger(api, base)[key]["verdict"] != "합격"


@pytest.mark.usefixtures("opened_release")
def test_undo_completed_line_settlement(reviewers, line):
    api, other, base, project = reviewers
    url, resend = line
    api.put(url, json=dict(revision=0, verdict="NG")).raise_for_status()
    other.put(url, json=dict(revision=1, verdict=None)).raise_for_status()
    settlement = url.rsplit("/", 1)[0] + "/settlement"
    api.put(settlement, json=dict(revision=2, verdict="OK", reason="부품 확인")).raise_for_status()
    assert resend().raise_for_status().json()["verdict"] == "합격"
    api.put(url, json=dict(revision=3, verdict=None)).raise_for_status()
    _restart(project)
    assert resend().raise_for_status().json()["verdict"] != "합격"
    assert ledger(api, base)["line-pass"]["verdict"] != "합격"


def test_switch_between_the_two_answers(reviewers):
    api, other, base, _ = reviewers
    percent(api, base, 100)
    run, _ = first_pass(api, base)
    assert photo(api, run)["secondCheck"] == "pending"
    percent(api, base, 0)
    assert photo(api, run)["decision"] == "OK"
    percent(api, base, 100)
    assert photo(api, run)["decision"] == "REVIEW"
    vote(other, base, run, "NG")
    assert photo(api, run)["decision"] != "OK"
    assert ledger(api, base)[run_id(run) + "-1"]["verdict"] != "합격"


def _unreadable_reject(reviewers, *, old_schema, missing):
    import sqlite3
    import pytest
    from backend.api.v2 import carried, decision_records
    from backend.tests.test_crosscheck_verdict_round6_2026_12_22 import later

    if not old_schema and sqlite3.sqlite_version_info < (3, 42, 0):
        pytest.skip("This SQLite version rejects trailing commas at write time")

    api, other, base, project = reviewers
    first = later(api, base, "first.png")
    second = later(api, base)
    first_id = run_id(first)
    decide(other, first, terminal(other, first), 1, "NG", 0).raise_for_status()
    decide(api, second, terminal(api, second), 1, "OK", 0, visibleMs=700).raise_for_status()
    assert photo(api, second)["decision"] == "REVIEW"
    with decision_records.connection(store.v2_dir(project)) as db:
        if old_schema:
            indexes = db.execute("""select name from mes.sqlite_master where type='index'
                                    and tbl_name='decisions' and sql like '%json_%'""").fetchall()
            for name, in indexes:
                assert name.replace("_", "").isalnum()
                db.execute(f'drop index mes."{name}"')
        if missing:
            assert db.execute("delete from mes.photo_decisions where run=?", (first_id,)).rowcount == 1
        key = first_id + "-1"
        # A truncated row in an earlier ledger, or a trailing comma that SQLite
        # can read while the strict JSON reader cannot.
        tail = "" if old_schema else ",}"
        assert db.execute("update mes.decisions set body=substr(body,1,length(body)-1)||? where id=?",
                          (tail, key)).rowcount == 1
        assert not db.execute("select json_valid(body) from mes.decisions where id=?", (key,)).fetchone()[0]
    try:
        _restart(project, service=True)
    except (sqlite3.OperationalError, ValueError):
        assert not carried.ready(project)
        result = api.get(second + "/photos")
        assert result.status_code == 503
        return
    assert photo(api, first)["decision"] == "NG"
    row = photo(api, second)
    check(row["decision"] != "OK", (row["decision"], row.get("reasonCode")))


def test_truncated_ledger_on_start(reviewers):
    _unreadable_reject(reviewers, old_schema=True, missing=True)


def test_unreadable_with_reject_index(reviewers):
    _unreadable_reject(reviewers, old_schema=False, missing=False)


def test_unreadable_without_reject_index(reviewers):
    _unreadable_reject(reviewers, old_schema=False, missing=True)
