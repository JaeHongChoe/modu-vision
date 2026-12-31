"""Stored records that are damaged, missing or older than the ledger (J4, J9, J10, J11, J14), and the orders next to them.

The rule: a pass stands only on what can be shown now. What is missing, unreadable, older than the ledger or cannot be
linked to its picture weighs like a reject of that photo until a person has decided, and a reject is never replaced by
older data. For each finding: the same damage on the side of the pass, damage that arrives between two comparisons, two
damaged records of one photo, and a comparison that is interrupted and taken up again."""
from __future__ import annotations

import json
import re
import shutil
import sqlite3
import time

import pytest

from backend.api.v2 import carried, decision_records, field_evidence, inspection, operation_trends, record_recovery, store
from backend.api.v2.decision_reasons import MESSAGES
from backend.tests.photo_shown import settled_line
from backend.tests.test_carried_decisions import ledger, photo, run_id, trends
from backend.tests.test_crosscheck_verdict import decide, terminal, upload
from backend.tests.test_crosscheck_verdict_round5_2026_12_22 import first_pass, percent
from backend.tests.test_crosscheck_verdict_round6_2026_12_22 import _restart, later, receipt
from backend.tests.test_crosscheck_verdict_second_2026_12_19 import line, reviewers  # noqa: F401  (fixtures)
from backend.tests.test_one_verdict_at_every_exit import Case, region_confirmed
from backend.tests.test_team_server import team  # noqa: F401  (fixture)
from backend.tests.test_verdict_enumeration import STATED, _copy, _put_back

GOOD = dict(visibleMs=700, override=True)


def key(run, pid=1):
    return f"{run_id(run)}-{pid}"


def book(project):
    return decision_records.connection(store.v2_dir(project))


def stored(project, identifier):
    with book(project) as db:
        row = db.execute("select body from mes.decisions where id=?", (identifier,)).fetchone()
    return json.loads(row[0]) if row else None


def damage(project, identifier, *, index=False, facts=False):
    """The row of the ledger is cut off, as a full disk or a bad block leaves it. Written past the ledger's own
    indexes, which would refuse it. ``index``, ``facts``: what else is lost of the same photo."""
    path = store.v2_dir(project) / decision_records.FILE
    with sqlite3.connect(path) as db:
        for name, in db.execute("select name from sqlite_master where type='index' and tbl_name='decisions' "
                                "and sql like '%json%'").fetchall():
            db.execute(f'drop index "{name}"')
        assert db.execute("update decisions set body=substr(body,1,length(body)/2) where id=?", (identifier,)).rowcount == 1
    db.close()
    lose(project, identifier, row=False, index=index, facts=facts)


def lose(project, identifier, *, row=True, index=False, facts=False):
    run, _, pid = identifier.rpartition("-")
    db = sqlite3.connect(store.v2_dir(project) / decision_records.FILE)
    with db:
        if row:
            assert db.execute("delete from decisions where id=?", (identifier,)).rowcount == 1
        if index:
            db.execute("delete from photo_decisions where run=? and pid=?", (run, pid))
            db.execute("delete from photo_disputes where run=? and pid=?", (run, pid))
        if facts:
            db.execute("delete from trend_facts where id=?", (identifier,))
    db.close()


def damage_live(project, identifier):
    """The same under the ledger's indexes while the server runs: a trailing comma, which SQLite reads and no strict
    reader does."""
    if sqlite3.sqlite_version_info < (3, 42, 0):
        pytest.skip("This SQLite version rejects trailing commas at write time")
    with book(project) as db:
        assert db.execute("update mes.decisions set body=substr(body,1,length(body)-1)||',}' where id=?", (identifier,)).rowcount == 1
        assert not db.execute("select json_valid(body) from mes.decisions where id=?", (identifier,)).fetchone()[0]


def interrupted(project, monkeypatch, where, *, one=False, **how):
    """The comparison stops at ``where`` (the disk fails), and is taken up by the next start. ``one``: it stops in one
    inspection only; the project opens and that inspection is read again at the next start."""
    def stop(*args, **kwargs):
        raise OSError("the disk failed")

    with monkeypatch.context() as broken:
        broken.setattr(*where, stop)
        if one:
            _restart(project, **how)
            with book(project) as db:
                assert db.execute("select count(*) from mes.unread_runs").fetchone()[0]
        else:
            with pytest.raises(OSError):
                _restart(project, **how)
            assert not carried.ready(project)
    _restart(project)


def get_after_comparison(api, path):
    """Retry only a read refused while the server compares records. Never replay a decision."""
    deadline = time.monotonic() + 30
    while True:
        response = api.get(path)
        if response.status_code == 200:
            return response
        assert response.status_code == 503 and response.json().get("code") == carried.CHECK_RUNNING, (
            path, response.status_code, response.text)
        assert time.monotonic() < deadline, f"Comparison still running after 30s: {path} {response.text}"
        time.sleep(.05)


def photo_after_comparison(api, run, pid):
    items = get_after_comparison(api, run + "/photos").json()["items"]
    return next(row for row in items if row["id"] == pid)


def is_recheck(api, base, run, reason, pid=1):
    row, record = photo_after_comparison(api, run, pid), ledger(api, base)[key(run, pid)]
    assert "OK" not in (row["decision"], row["verdict"]), row
    assert record["verdict"] == "재검", record
    said = row.get("returnedFor") or (row.get("handoutStop") or {}).get("code") or row.get("reasonCode")
    assert said == reason, row
    detail, = record["reasonDetails"]
    assert detail == dict(code=reason, message=MESSAGES[reason])
    return row


def is_reject(api, base, run, pid=1):
    assert (photo_after_comparison(api, run, pid)["decision"], ledger(api, base)[key(run, pid)]["verdict"]) == ("NG", "불합격")


def is_pass(api, base, run, pid=1):
    assert (photo_after_comparison(api, run, pid)["decision"], ledger(api, base)[key(run, pid)]["verdict"]) == ("OK", "합격")


def answer(client, run, verdict, pid=1, **extra):
    row = photo(client, run, pid)
    said = dict(GOOD) if verdict == "OK" else dict(override=True)
    return decide(client, run, client.get(run).json(), pid, verdict, row["decisionRevision"], **{**said, **extra})


def pair(reviewers):
    """One picture in two inspections: a person rejects it in the first, the second waits."""
    api, other, base, project = reviewers
    first, second = later(api, base, "first.png"), later(api, base)
    decide(other, first, terminal(other, first), 1, "NG", 0).raise_for_status()
    return first, second


# ------------------------------------------------------------------ J4: an inspection file older than the ledger

def test_j4_an_older_file_brings_the_reject_back_whole_and_its_author_can_change_it(reviewers):
    api, _, base, project = reviewers
    run, summary = first_pass(api, base)
    backup = _copy(receipt(project, run))
    decide(api, run, summary, 1, "NG", 1, override=True).raise_for_status()
    before = stored(project, key(run))["overrideHistory"]
    _put_back(backup, receipt(project, run))
    _restart(project)
    is_reject(api, base, run)
    said = [(entry["decision"], entry["actor"], entry["at"]) for entry in stored(project, key(run))["overrideHistory"]]
    assert said == [(entry["decision"], entry["actor"], entry["at"]) for entry in before]
    _restart(project, upgrade=True)
    assert len(stored(project, key(run))["overrideHistory"]) == 2, "added once"
    answer(api, run, "OK").raise_for_status()
    is_pass(api, base, run)


def test_j4_what_was_given_on_a_card_of_the_assistant_says_so_after_the_recovery(reviewers, monkeypatch):
    """The decision and the answer to a region."""
    case = Case(reviewers, monkeypatch).by_person_with_region()
    backup = _copy(receipt(case.project, case.run))
    with monkeypatch.context() as card:
        card.setattr(inspection.shown, "by_assistant", lambda request: {"viaAssistant": True})
        region_confirmed(case)
        answer(case.api, case.run, "NG").raise_for_status()
    before = stored(case.project, case.id)
    assert before["overrideHistory"][-1]["viaAssistant"] and before["regionHistory"][-1]["viaAssistant"]
    _put_back(backup, receipt(case.project, case.run))
    _restart(case.project)
    after = stored(case.project, case.id)
    for history in ("overrideHistory", "regionHistory"):
        assert [entry.get("viaAssistant") for entry in after[history]] == [entry.get("viaAssistant") for entry in before[history]]
    assert after["regionDecisions"][0]["viaAssistant"] is True
    assert photo(case.api, case.run)["viaAssistant"] is True


def test_j4_a_pass_the_older_file_does_not_know_waits_for_a_person(reviewers):
    api, _, base, project = reviewers
    run = upload(api, base, ["part.png"])
    summary = terminal(api, run)
    backup = _copy(receipt(project, run))
    decide(api, run, summary, 1, "OK", 0, visibleMs=700).raise_for_status()
    _put_back(backup, receipt(project, run))
    _restart(project)
    is_recheck(api, base, run, "record_behind")
    assert trends(api, base)["passed"] == 0
    answer(api, run, "OK").raise_for_status()
    is_pass(api, base, run)


def test_j4_two_histories_that_part_keep_the_reject_of_either(reviewers):
    """The older file was put back and used without the ledger: a person passed there what another had rejected."""
    api, other, base, project = reviewers
    run = upload(api, base, ["part.png"])
    summary = terminal(api, run)
    older = _copy(receipt(project, run))
    before = _copy(store.v2_dir(project) / decision_records.FILE)
    decide(other, run, summary, 1, "NG", 0).raise_for_status()
    rejected = _copy(store.v2_dir(project) / decision_records.FILE)
    _put_back(older, receipt(project, run))
    _put_back(before, store.v2_dir(project) / decision_records.FILE)
    _restart(project)
    decide(api, run, summary, 1, "OK", 0, visibleMs=700).raise_for_status()
    _put_back(rejected, store.v2_dir(project) / decision_records.FILE)
    _restart(project)
    row = photo(api, run)
    assert "OK" not in (row["decision"], row["verdict"]) and ledger(api, base)[key(run)]["verdict"] != "합격", row


def test_j4_a_file_put_back_while_the_server_runs_lets_nothing_out_and_takes_no_answer(reviewers):
    api, _, base, project = reviewers
    run, summary = first_pass(api, base)
    backup = _copy(receipt(project, run))
    decide(api, run, summary, 1, "NG", 1, override=True).raise_for_status()
    _put_back(backup, receipt(project, run))
    row = photo(api, run)
    assert row["decision"] == "REVIEW" and row["handoutStop"]["code"] == "record_behind"
    refused = decide(api, run, summary, 1, "NG", 1, override=True)
    # The reading above asked for the comparison: it is still running (503), or it is done and the photo has moved on (409).
    said = refused.json()
    if refused.status_code == 503:
        assert said["code"] in ("records_differ", carried.CHECK_RUNNING) and "대조" in said["message"], said
    else:
        assert (refused.status_code, said["code"]) == (409, "revision_conflict"), said
    assert carried.idle(30)
    is_reject(api, base, run)   # without a restart
    _restart(project)
    is_reject(api, base, run)


@pytest.mark.parametrize("index", (False, True))
def test_j4_an_older_file_and_a_damaged_row_of_the_same_photo(index, reviewers):
    api, _, base, project = reviewers
    run, summary = first_pass(api, base)
    backup = _copy(receipt(project, run))
    decide(api, run, summary, 1, "NG", 1, override=True).raise_for_status()
    _put_back(backup, receipt(project, run))
    damage(project, key(run), index=index)
    _restart(project)
    is_reject(api, base, run)


def test_j4_an_older_file_and_nothing_left_of_the_reject(reviewers):
    """The row, the index and the trends of the photo are lost with it: only that the file is not the last one is known."""
    api, _, base, project = reviewers
    run, summary = first_pass(api, base)
    backup = _copy(receipt(project, run))
    decide(api, run, summary, 1, "NG", 1, override=True).raise_for_status()
    _put_back(backup, receipt(project, run))
    damage(project, key(run), index=True, facts=True)
    _restart(project)
    is_recheck(api, base, run, "record_behind")


def test_j4_a_region_confirmed_as_a_defect_adds_no_reject_of_nobody(reviewers, monkeypatch):
    """The index numbers such a reject by the answer to the region: the inspection is not behind it."""
    case = Case(reviewers, monkeypatch).by_person_with_region()
    region_confirmed(case)
    before = stored(case.project, case.id)
    for upgrade in (False, True):
        damage(case.project, case.id)
        _restart(case.project, upgrade=False)
        if upgrade:
            _restart(case.project, upgrade=True)
        after = stored(case.project, case.id)
        assert len(after["overrideHistory"]) == len(before["overrideHistory"]) and after["verdict"] == before["verdict"]


def test_j4_interrupted(reviewers, monkeypatch):
    api, _, base, project = reviewers
    run, summary = first_pass(api, base)
    backup = _copy(receipt(project, run))
    decide(api, run, summary, 1, "NG", 1, override=True).raise_for_status()
    _put_back(backup, receipt(project, run))
    interrupted(project, monkeypatch, (carried, "_records"), one=True, upgrade=True)
    is_reject(api, base, run)
    assert len(stored(project, key(run))["overrideHistory"]) == 2


# ------------------------------------------------------------------ J9: the ledger lacks what the inspection holds

def test_j9_a_pass_the_ledger_lost_is_none_until_it_is_restored(reviewers):
    api, _, base, project = reviewers
    run, _ = first_pass(api, base)
    before = trends(api, base)
    lose(project, key(run))
    row = photo(api, run)
    assert row["decision"] == "REVIEW" and row["handoutStop"]["code"] == "record_behind"
    _restart(project)
    is_pass(api, base, run)   # the inspection is the one the ledger last followed: nothing is older than anything
    assert trends(api, base) == before


@pytest.mark.parametrize("facts", (False, True))
def test_j9_the_row_and_its_index_are_both_lost(facts, reviewers):
    api, _, base, project = reviewers
    first, second = pair(reviewers)
    lose(project, key(first), index=not facts, facts=facts)
    _restart(project)
    is_reject(api, base, first)
    answer(api, second, "OK").raise_for_status()
    assert photo(api, second)["decision"] == "REVIEW" and ledger(api, base)[key(second)]["verdict"] == "재검"


def test_j9_an_older_ledger_gets_the_later_reject(reviewers):
    api, _, base, project = reviewers
    run, summary = first_pass(api, base)
    older = _copy(store.v2_dir(project) / decision_records.FILE)
    decide(api, run, summary, 1, "NG", 1, override=True).raise_for_status()
    _put_back(older, store.v2_dir(project) / decision_records.FILE)
    _restart(project)
    is_reject(api, base, run)


def test_j9_interrupted(reviewers, monkeypatch):
    api, _, base, project = reviewers
    first, _ = pair(reviewers)
    before = trends(api, base)
    lose(project, key(first))
    interrupted(project, monkeypatch, (carried, "_place"), one=True)
    is_reject(api, base, first)
    assert trends(api, base) == before


# ------------------------------------------------------------------ J10: a repeated pass whose inspection is gone

def test_j10_a_repeated_reject_whose_file_is_gone_stays_a_reject(reviewers):
    api, other, base, project = reviewers
    first, _ = pair(reviewers)
    again = later(api, base, "again.png")
    record = stored(project, key(again))
    assert record["verdict"] == "불합격" and record["decisionSourceRun"], record
    (receipt(project, again)).rename(receipt(project, again).with_name("saved.sqlite"))
    _restart(project, upgrade=True)
    assert stored(project, key(again))["verdict"] == "불합격"
    is_reject(api, base, first)


def test_j10_a_pass_whose_file_disappears_between_two_starts_is_none_until_it_is_back(reviewers):
    api, _, base, project = reviewers
    run, _ = first_pass(api, base)
    path = receipt(project, run)
    path.rename(path.with_name("saved.sqlite"))
    record = ledger(api, base)[key(run)]
    assert record["verdict"] == "재검" and record["reasonDetails"][0]["code"] == "inspection_unavailable"
    _restart(project)
    assert ledger(api, base)[key(run)]["reasonDetails"][0]["message"] == MESSAGES["inspection_unavailable"]
    path.with_name("saved.sqlite").rename(path)
    _restart(project)
    is_pass(api, base, run)


def test_j10_the_file_and_the_row_of_a_repeated_pass_are_both_lost(reviewers, monkeypatch):
    case = Case(reviewers, monkeypatch).repeated()
    (case.root / "run.sqlite").rename(case.root / "saved.sqlite")
    damage(case.project, case.id)
    _restart(case.project)
    assert stored(case.project, case.id)["verdict"] == "재검"
    totals = trends(case.api, case.base)
    assert totals["passed"] == 0 or totals["passed"] == case.original_passes, totals
    (case.root / "saved.sqlite").rename(case.root / "run.sqlite")
    _restart(case.project)
    assert photo(case.api, case.run)["returnedFor"] == "carried_pass_ended"
    assert stored(case.project, case.id)["verdict"] == "재검"
    assert carried.unlinked_rejects(case.project) is None


def test_j10_interrupted_and_the_file_comes_back(reviewers, monkeypatch):
    case = Case(reviewers, monkeypatch).repeated()
    (case.root / "run.sqlite").rename(case.root / "saved.sqlite")
    interrupted(case.project, monkeypatch, (carried, "rebuild"), upgrade=True)
    assert stored(case.project, case.id)["verdict"] == "재검"
    totals = trends(case.api, case.base)
    assert (totals["passed"], totals["pending"]) == (case.original_passes, 1), totals
    (case.root / "saved.sqlite").rename(case.root / "run.sqlite")
    _restart(case.project)
    assert photo(case.api, case.run)["returnedFor"] == "carried_pass_ended"
    assert trends(case.api, case.base) == totals


# ------------------------------------------------------------------ J11: a reject that lost its picture

def strip(project, run, *, original=False, book_too=False):
    """The evidence no longer says which picture it was; ``original``: the photo is gone as well; ``book_too``: and
    the ledger's copy of the identity."""
    with inspection.connection(inspection.home(project) / run_id(run)) as db:
        db.execute("update evidence set details=json_remove(details,'$.pixels')")
        db.commit()
    if original:
        (inspection.home(project) / run_id(run) / "1").rename(inspection.home(project) / run_id(run) / "1.saved")
    if book_too:
        with book(project) as db:
            db.execute("update mes.decisions set body=json_remove(body,'$.pixels') where id=?", (key(run),))
            db.execute("update mes.photo_decisions set pixels=null where run=?", (run_id(run),))


def test_j11_the_pass_lost_its_picture_instead(reviewers):
    api, _, base, project = reviewers
    _, second = pair(reviewers)
    strip(project, second)
    _restart(project)
    answer(api, second, "OK").raise_for_status()
    assert photo(api, second)["decision"] == "REVIEW" and ledger(api, base)[key(second)]["verdict"] == "재검"


def test_j11_the_ledger_still_knows_the_picture(reviewers):
    api, _, base, project = reviewers
    first, second = pair(reviewers)
    strip(project, first, original=True)
    _restart(project, upgrade=True)
    assert carried.unlinked_rejects(project) is None
    answer(api, second, "OK").raise_for_status()
    assert photo(api, second)["decision"] == "REVIEW"


def unlinked(reviewers):
    api, other, base, project = reviewers
    first, second = pair(reviewers)
    strip(project, first, original=True, book_too=True)
    _restart(project, upgrade=True)
    answer(api, second, "OK").raise_for_status()
    is_recheck(api, base, second, "unlinked_reject")
    held = api.get(base + "/operations-status").raise_for_status().json()["unlinkedRejects"]
    item, = held["items"]
    assert (held["count"], item["run"], item["photoId"], item["name"], item["why"], item["openable"]) == (
        1, run_id(first), 1, "first.png", "picture", True)
    return first, second


def test_j11_a_reject_nobody_can_link_holds_every_pass_until_its_author_decides_again(reviewers):
    api, other, base, project = reviewers
    first, second = unlinked(reviewers)
    is_reject(api, base, first)
    # While the photo is gone nobody can open it, and no statement stands in its place (``shown.refuse_part``).
    assert answer(other, first, "OK").json()["code"] == "photo_not_shown"
    assert answer(other, first, "OK", **STATED).json()["code"] == "part_check_not_for_photos"
    assert api.get(base + "/operations-status").raise_for_status().json()["unlinkedRejects"]["count"] == 1
    root = inspection.home(project) / run_id(first)
    (root / "1.saved").rename(root / "1")
    answer(other, first, "OK").raise_for_status()
    assert api.get(base + "/operations-status").raise_for_status().json()["unlinkedRejects"] is None
    is_pass(api, base, second)


def test_j11_the_original_comes_back(reviewers):
    api, _, base, project = reviewers
    first, second = unlinked(reviewers)
    root = inspection.home(project) / run_id(first)
    (root / "1.saved").rename(root / "1")
    _restart(project)
    assert carried.unlinked_rejects(project) is None
    row = photo(api, second)
    assert row["decision"] == "REVIEW" and "conflicting_decisions" in (row.get("returnedFor"), row.get("reasonCode")), row


def test_j11_the_inspection_of_an_unlinked_reject_is_deleted(reviewers):
    api, _, base, project = reviewers
    first, second = unlinked(reviewers)
    api.post(first + "/archive").raise_for_status()
    counts = dict(unidentified=1, fileNames=0, pictures=0)
    assert api.get(base + "/removal-holds", params={"run": run_id(first)}).json() == counts
    api.delete(first).raise_for_status()
    event = api.get(base + "/artifact-audit").json()["items"][-1]
    assert event["endedRejectHolds"] == counts and event["actor"]
    is_pass(api, base, second)
    _restart(project)
    is_pass(api, base, second)
    assert carried.unlinked_rejects(project) is None


def test_j11_the_picture_is_lost_while_the_server_runs(reviewers):
    api, _, base, project = reviewers
    first, second = pair(reviewers)
    strip(project, first)
    answer(api, second, "OK").raise_for_status()
    assert photo(api, second)["decision"] == "REVIEW"
    _restart(project)
    assert photo(api, second)["decision"] == "REVIEW" and carried.unlinked_rejects(project) is None


def test_j11_interrupted(reviewers, monkeypatch):
    api, _, base, project = reviewers
    first, second = pair(reviewers)
    strip(project, first)
    interrupted(project, monkeypatch, (carried, "_records"), one=True, upgrade=True)
    answer(api, second, "OK").raise_for_status()
    assert photo(api, second)["decision"] == "REVIEW" and ledger(api, base)[key(second)]["verdict"] == "재검"


# ------------------------------------------------------------------ J14: a row that is no JSON

def test_j14_a_damaged_pass_is_written_again_from_its_inspection_and_its_text_is_kept(reviewers):
    api, _, base, project = reviewers
    run, _ = first_pass(api, base)
    before = trends(api, base)
    damage(project, key(run))
    _restart(project)
    is_pass(api, base, run)
    assert trends(api, base) == before
    with book(project) as db:
        (body, restored), = db.execute("select body,restored from mes.damaged_decisions").fetchall()
    assert record_recovery.readable(body) is None and restored


@pytest.mark.parametrize("facts", (False, True))
def test_j14_both_rows_of_one_picture_are_damaged(facts, reviewers):
    api, _, base, project = reviewers
    first, second = pair(reviewers)
    answer(api, second, "OK").raise_for_status()
    for run in (first, second):
        damage(project, key(run), index=True, facts=facts)
    _restart(project)
    is_reject(api, base, first)
    assert photo(api, second)["decision"] == "REVIEW" and ledger(api, base)[key(second)]["verdict"] == "재검"


def test_j14_a_row_damaged_while_the_server_runs_is_no_pass(reviewers):
    api, _, base, project = reviewers
    run, _ = first_pass(api, base)
    damage_live(project, key(run))
    row = photo(api, run)
    assert row["decision"] == "REVIEW" and row["handoutStop"]["code"] == "record_behind"
    _restart(project)
    is_pass(api, base, run)


def test_j14_the_row_is_damaged_and_the_inspection_is_gone(reviewers):
    """Nothing says any more what was decided: no pass leaves, and the project says which record it is."""
    api, _, base, project = reviewers
    first, second = pair(reviewers)
    elsewhere = upload(api, base, ["one.png", "two.png"])
    decide(api, elsewhere, terminal(api, elsewhere), 2, "OK", 0, visibleMs=700).raise_for_status()
    is_pass(api, base, elsewhere, 2)
    damage(project, key(first), index=True, facts=True)
    path = receipt(project, first)
    path.rename(path.with_name("saved.sqlite"))
    _restart(project)
    is_recheck(api, base, elsewhere, "unlinked_reject", 2)
    item, = api.get(base + "/operations-status").raise_for_status().json()["unlinkedRejects"]["items"]
    assert (item["run"], item["why"], item["openable"]) == (run_id(first), "record", False)
    path.with_name("saved.sqlite").rename(path)
    _restart(project)
    is_reject(api, base, first)
    is_pass(api, base, elsewhere, 2)


def test_j14_interrupted(reviewers, monkeypatch):
    """The row was put aside, then the disk failed: the next start still knows that it has to be read again."""
    api, _, base, project = reviewers
    first, second = pair(reviewers)
    damage(project, key(first), index=True)
    interrupted(project, monkeypatch, (carried, "rebuild"))
    is_reject(api, base, first)
    answer(api, second, "OK").raise_for_status()
    assert photo(api, second)["decision"] == "REVIEW"


@pytest.mark.usefixtures("opened_release")
def test_j14_a_damaged_line_pass_is_the_answer_kept_for_its_request(reviewers, line):
    api, _, base, project = reviewers
    damage(project, "line-pass")
    _restart(project)
    assert ledger(api, base)["line-pass"]["verdict"] == "합격"
    assert line[1]().raise_for_status().json()["verdict"] == "합격"


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("facts", (False, True))
def test_j14_a_damaged_line_reject_keeps_its_weight(facts, reviewers, line):
    api, other, base, project = reviewers
    url, send = line
    other.put(url, json=dict(revision=0, verdict="NG")).raise_for_status()
    damage(project, "line-pass", facts=facts)
    _restart(project)
    record = ledger(api, base)["line-pass"]
    assert record["verdict"] == "불합격" and record["overrideHistory"][0]["actor"] is None
    assert send().raise_for_status().json()["verdict"] != "합격"
    run = upload(api, base, ["part.png"])
    decide(api, run, terminal(api, run), 1, "OK", 0, visibleMs=700, override=True).raise_for_status()
    assert photo(api, run)["decision"] != "OK"


@pytest.mark.usefixtures("opened_release")
def test_j14_a_damaged_line_record_whose_picture_is_not_known_can_be_answered(reviewers, line):
    api, other, base, project = reviewers
    url, send = line
    run = upload(api, base, ["one.png", "two.png"])   # the second is another picture than that of the line
    decide(api, run, terminal(api, run), 2, "OK", 0, visibleMs=700).raise_for_status()
    other.put(url, json=dict(revision=0, verdict="NG")).raise_for_status()
    with book(project) as db:
        db.execute("delete from mes.line_words")
    damage(project, "line-pass", facts=True)
    _restart(project)
    record = ledger(api, base)["line-pass"]
    assert record["verdict"] == "재검" and record["reasonDetails"][0]["code"] == "record_damaged", record
    item, = api.get(base + "/operations-status").raise_for_status().json()["unlinkedRejects"]["items"]
    assert (item["decisionId"], item["run"], item["why"], item["openable"]) == ("line-pass", None, "line", True)
    assert photo(api, run, 2)["decision"] == "REVIEW" and send().raise_for_status().json()["verdict"] != "합격"
    api.put(url, json=dict(revision=0, verdict="OK", **STATED)).raise_for_status()
    assert carried.unlinked_rejects(project) is None
    is_pass(api, base, run, 2)


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("ends", ("the ledger is restored", "a person checks the part"))
def test_j14_a_damaged_line_record_nothing_is_known_of_holds_until(ends, reviewers, line):
    api, _, base, project = reviewers
    run, _ = first_pass(api, base)
    path = store.v2_dir(project) / decision_records.FILE
    with book(project) as db:
        db.execute("delete from mes.line_words")
        db.execute("delete from mes.line_requests")
        db.execute("delete from mes.trend_facts where id='line-pass'")
    kept = _copy(path)
    damage_live(project, "line-pass")
    for _ in range(2):
        _restart(project)
        is_recheck(api, base, run, "unlinked_reject")
        item, = api.get(base + "/operations-status").raise_for_status().json()["unlinkedRejects"]["items"]
        assert (item["decisionId"], item["why"], item["openable"]) == ("line-pass", "line", True)
    if ends == "the ledger is restored":
        _put_back(kept, path)
    else:
        api.put(line[0], json=dict(revision=0, verdict="OK", **STATED)).raise_for_status()
        assert stored(project, "line-pass")["verdict"] == "재검"   # nobody can say what the line was told: it is no pass
    _restart(project)
    is_pass(api, base, run)


def test_a_damaged_record_never_opens_a_report_to_the_second_person(reviewers):
    """A report says who decided what: whoever may be the second person of a waiting pass does not get it. A row that
    cannot be read may be such a pass."""
    api, other, base, project = reviewers
    run, _ = first_pass(api, base)
    job = api.post(run + "/reports").raise_for_status().json()
    for _ in range(600):
        job = api.get(f"{base}/report-jobs/{job['id']}").raise_for_status().json()
        if job["state"] == "completed":
            break
        time.sleep(.05)
    url = job["downloadUrls"]["html"]

    def asks():
        assert api.get(url).status_code == 200   # the manager directs the work and is nobody's second person here
        answer = other.get(url)
        return answer.status_code, answer.json()["code"] if answer.status_code != 200 else None
    assert asks() == (200, None)
    percent(api, base, 100)
    assert asks() == (403, "report_photos_open")
    damage_live(project, key(run))
    assert asks() == (403, "decision_unreadable")
    percent(api, base, 0)
    assert asks() == (403, "decision_unreadable")   # which kind of record it is cannot be told either
    _restart(project)   # the start puts a readable row in its place
    assert asks() == (200, None)


# ------------------------------------------------------------------ a row whose text is no UTF-8

def spoil(project, identifier, *, cut=False, table="decisions", column="body", key="id"):
    """One byte that no UTF-8 has, as a damaged page leaves it. In a name SQLite still reads the row as valid JSON
    (``cut``: the text also ends there), and Python cannot read the column at all. Returns the bytes that are stored.

    The indexes over the ledger stay as they are, as they do beside a damaged page. SQLite refuses to index a text that is cut
    off, so the row is written while this connection does not know them, in one transaction and with their entries put back:
    a running server that finds them gone would make them again, before this row is written or over it."""
    path = store.v2_dir(project) / decision_records.FILE
    db = sqlite3.connect(path, timeout=30)
    over_json = "type='index' and tbl_name='decisions' and sql like '%json%'"
    with db:
        db.execute("begin immediate")
        if cut:
            shape = db.execute("pragma schema_version").fetchone()
            db.execute("pragma writable_schema=on")
            indexes = db.execute(f"select rowid,type,name,tbl_name,rootpage,sql from sqlite_master where {over_json}").fetchall()
            db.execute(f"delete from sqlite_master where {over_json}")
            db.execute("pragma writable_schema=reset")
        raw, = db.execute(f"select cast({column} as blob) from {table} where {key}=?", (identifier,)).fetchone()
        at = re.search(rb'"name": ?"', raw).end()   # SQLite's own ``json_set`` writes no space
        spoiled = raw[:at] + b"\xff" + (b"" if cut else raw[at:])
        db.execute(f"update {table} set {column}=cast(? as text) where {key}=?", (spoiled, identifier))
        assert bool(db.execute(f"select json_valid({column}) from {table} where {key}=?", (identifier,)).fetchone()[0]) is not cut
        with pytest.raises(sqlite3.OperationalError):
            db.execute(f"select {column} from {table} where {key}=?", (identifier,)).fetchone()
        if cut:
            db.execute("pragma writable_schema=on")
            db.executemany("insert into sqlite_master(rowid,type,name,tbl_name,rootpage,sql) values(?,?,?,?,?,?)", indexes)
            assert indexes and db.execute("pragma schema_version").fetchone() == shape
    db.close()
    return spoiled


def kept_bytes(project, identifier):
    with book(project) as db:
        return db.execute("select cast(body as blob) from mes.damaged_decisions where id=?", (identifier,)).fetchone()[0]


def two_passes(reviewers):
    """An inspection of two different pictures, both good by a person."""
    api, _, base, _ = reviewers
    run = upload(api, base, ["one.png", "two.png"])
    for pid in (1, 2):
        decide(api, run, terminal(api, run), pid, "OK", 0, visibleMs=700).raise_for_status()
        is_pass(api, base, run, pid)
    return run


@pytest.mark.parametrize("cut", (False, True), ids=("in a name", "cut off"))
def test_a_row_that_is_no_text_is_put_aside_and_stops_nothing_else(reviewers, cut):
    api, _, base, project = reviewers
    run = two_passes(reviewers)
    elsewhere = api.post("/api/v2/projects", json=dict(name="다른 프로젝트", task="classification")).raise_for_status().json()["id"]
    before = trends(api, base)
    spoiled = spoil(project, key(run), cut=cut)
    _restart(project)
    assert carried.ready(project)
    is_pass(api, base, run, 2)
    is_pass(api, base, run)   # written again from its inspection, like every row that cannot be read
    assert trends(api, base) == before and kept_bytes(project, key(run)) == spoiled
    listed = api.get("/api/v2/projects").raise_for_status().json()["items"]
    assert {base.rsplit("/", 1)[1], elsewhere} <= {item["id"] for item in listed}
    _restart(project)         # what was kept is read by nobody as text
    is_pass(api, base, run)


@pytest.mark.parametrize("cut", (False, True), ids=("in a name", "cut off"))
def test_a_row_that_is_no_text_and_whose_inspection_is_gone_is_no_pass(reviewers, cut):
    api, _, base, project = reviewers
    run = two_passes(reviewers)
    other = later(api, base, "third.png")
    with book(project) as db:   # its time too, as on one damaged page
        db.execute("update mes.decisions set at=cast(x'32ff' as text) where id=?", (key(run),))
    spoil(project, key(run), cut=cut)
    path = receipt(project, run)
    path.rename(path.with_name("saved.sqlite"))
    _restart(project)
    assert ledger(api, base)[key(run)]["verdict"] == "재검"
    with book(project) as db:
        assert db.execute("select count(*) from mes.decisions where at like '20__-__-__T%'").fetchone() == (3,)
    assert photo(api, other)["id"]   # the project answers
    path.with_name("saved.sqlite").rename(path)
    _restart(project)
    is_pass(api, base, run)


@pytest.mark.usefixtures("opened_release")
def test_a_key_that_is_no_text(reviewers, line):
    """The record knows its key. Where that is lost too, it stands as a re-check somebody can answer, and holds."""
    api, _, base, project = reviewers
    run = two_passes(reviewers)
    with book(project) as db:
        count, = db.execute("select count(*) from mes.decisions").fetchone()
    for identifier, body in ((key(run), ""), ("line-pass", ",body=cast(substr(cast(body as blob),2)||x'ff' as text)")):
        with book(project) as db:
            for name, in db.execute("select name from mes.sqlite_master where type='index' and tbl_name='decisions' "
                                    "and sql like '%json%'").fetchall():
                db.execute(f'drop index mes."{name}"')
            db.execute(f"update mes.decisions set id=cast(cast(id as blob)||x'ff' as text){body} where id=?", (identifier,))
    _restart(project)
    with book(project) as db:
        records = {identifier: json.loads(body) for identifier, body in db.execute("select id,body from mes.decisions")}
    assert len(records) == count and records[key(run, 2)]["verdict"] and records[key(run)]
    odd, = (record for name, record in records.items() if name.startswith("unreadable-"))
    assert odd["verdict"] == "재검"
    is_recheck(api, base, run, "unlinked_reject", 2)


def test_a_reject_that_is_no_text_keeps_its_weight(reviewers):
    api, _, base, project = reviewers
    first, second = pair(reviewers)
    spoil(project, key(first))
    _restart(project)
    is_reject(api, base, first)
    answer(api, second, "OK").raise_for_status()
    assert photo(api, second)["decision"] == "REVIEW"


def test_a_row_that_becomes_no_text_while_the_server_runs(reviewers):
    """Whoever meets it first gets no pass from it, and the next request has the project compared again."""
    api, _, base, project = reviewers
    run = two_passes(reviewers)
    totals = trends(api, base)
    spoiled = spoil(project, key(run))
    first = photo(api, run)
    assert first["decision"] == "REVIEW" and first["handoutStop"]["code"] in ("record_behind", "record_unmatched"), first
    assert photo_after_comparison(api, run, 2)["decision"] == "OK"
    for path in ("/decisions?limit=1000", "/review", "/operations-status", "/operation-trends?days=2", "/decision-search?q=one"):
        get_after_comparison(api, base + path).raise_for_status()
    is_pass(api, base, run)
    is_pass(api, base, run, 2)
    assert trends(api, base) == totals and kept_bytes(project, key(run)) == spoiled


@pytest.mark.usefixtures("opened_release")
def test_a_line_record_that_is_no_text_is_the_answer_kept_for_its_request(reviewers, line):
    api, _, base, project = reviewers
    spoil(project, "line-pass")
    _restart(project)
    assert ledger(api, base)["line-pass"]["verdict"] == "합격"
    assert line[1]().raise_for_status().json()["verdict"] == "합격"


@pytest.mark.usefixtures("opened_release")
def test_a_line_record_and_its_kept_answer_are_both_no_text(reviewers, line):
    api, _, base, project = reviewers
    spoil(project, "line-pass")
    with book(project) as db:
        (request,), = db.execute("select key from mes.line_requests").fetchall()
    spoil(project, request, table="line_requests", column="decision", key="key")
    _restart(project)
    assert ledger(api, base)["line-pass"]["verdict"] == "재검"
    try:
        again = line[1]()
    except ValueError:
        return   # what the line was told cannot be read any more: the request fails, as with any such text
    assert again.status_code != 200 or again.json()["verdict"] != "합격"


# ------------------------------------------------------------------ R467, R468: a damaged line record and all the others

DAMAGE = {   # of the same length, as a bad block leaves it: what was written, and what stands there now
    "in the name": (rb'"name": "part.png"', b'"name": "p\xffrt.png"'),
    "in the verdict": (rb'"verdict": "..', b'"verdict": "\xff\xfe'),
    "in the sample": (rb'"bundle": "[0-9a-f]', b'"bundle": "\xff'),
    "no record": (rb'"overrideHistory": \[', b'"overrideHistory"x ['),
}


def bad_block(project, kind, identifier="line-pass"):
    """The bytes of the file itself are changed: the indexes of the ledger keep what they knew of the row."""
    path = store.v2_dir(project) / decision_records.FILE
    db = sqlite3.connect(path)
    body, = db.execute("select cast(body as blob) from decisions where id=?", (identifier,)).fetchone()
    db.close()
    was, now = DAMAGE[kind]
    found = re.search(was, body)
    assert len(found[0]) == len(now)
    before = body[max(0, found.start() - 12):found.start()]
    path.write_bytes(path.read_bytes().replace(before + found[0], before + now))
    db = sqlite3.connect(path)
    spoiled, = db.execute("select cast(body as blob) from decisions where id=?", (identifier,)).fetchone()
    db.close()
    assert spoiled != body and len(spoiled) == len(body)
    return spoiled


def known_nowhere_else(project):
    """As an earlier version left a line record: without the answer of its request and without its picture."""
    with book(project) as db:
        db.execute("delete from mes.line_requests")
        db.execute("delete from mes.line_words")


def counted(project):
    """What the count of the only rule says of misses and of photos that wait, and whether it lets a pass out."""
    with book(project) as db:
        (rule,), = db.execute("select key from mes.field_summary").fetchall()
        found = field_evidence.read(db, rule)
        (gate,), = db.execute("select gate from mes.field_policy").fetchall()
    return bool(found["observedPassMiss"]), found["auditPending"], json.loads(gate)["reviewAllNormal"]


PAGES = ("/decisions?limit=1000", "/review", "/operations-status", "/operation-trends?days=2", "/decision-search?q=part",
         "/line-decisions/line-pass/photo")


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("word", (None, "NG", "OK"))
@pytest.mark.parametrize("kind", DAMAGE)
def test_r467_one_damaged_line_record_stops_nothing_else(reviewers, line, kind, word):
    """No start could compare the ledger any more, and every page and the line were refused (503)."""
    api, _, base, project = reviewers
    url, send = line
    percent(api, base, 0)
    if word:
        api.put(url, json=dict(revision=0, verdict=word)).raise_for_status()
    was = stored(project, "line-pass")
    known_nowhere_else(project)
    asked = {page: api.get(base + page).status_code for page in PAGES
             if kind != "no record" or not page.endswith("/photo")}   # nothing says any more which photo it was
    spoiled = bad_block(project, kind)
    for how in ({}, {}, dict(upgrade=True, service=True)):
        _restart(project, **how)
        assert carried.ready(project)
        for page, code in asked.items():
            assert (get_after_comparison(api, base + page) if code == 200 else api.get(base + page)).status_code == code, page
    assert kept_bytes(project, "line-pass") == spoiled
    record = stored(project, "line-pass")
    assert (record["verdict"], record["humanVerdict"]) == (("불합격", "NG") if word == "NG" else ("재검", None))
    assert record["name"] == was["name"]   # the trends know it too
    if kind != "no record":   # what no byte is missing from still says which photo it is
        assert (record["photoHash"], record["modelId"]) == (was["photoHash"], was["modelId"])
    assert send("another").raise_for_status().json()["verdict"] in ("합격", "재검")
    api.put(url, json=dict(revision=len(record["overrideHistory"]), verdict="OK", **STATED)).raise_for_status()
    assert stored(project, "line-pass")["verdict"] == "재검"   # nobody can say what the line was told


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("elsewhere", (True, False), ids=("its answer was kept", "known nowhere else"))
@pytest.mark.parametrize("kind", DAMAGE)
def test_r468_a_confirmed_miss_stays_in_the_count_after_its_record_was_damaged(reviewers, line, kind, elsewhere):
    """The re-check that took the place of the record had no sample assignment, so its rule forgot the miss and the automatic
    pass was open again."""
    api, other, base, project = reviewers
    url, _ = line
    percent(api, base, 0)
    other.put(url, json=dict(revision=0, verdict="NG")).raise_for_status()
    assert counted(project) == (True, 0, True)
    if not elsewhere:
        known_nowhere_else(project)
    bad_block(project, kind)
    for how in ({}, dict(upgrade=True, service=True)):
        _restart(project, **how)
        record = stored(project, "line-pass")
        assert (record["verdict"], record["humanVerdict"]) == ("불합격", "NG")
        assert counted(project) == (True, 0, True)


def another_miss(project, other, base):
    """A second photo that the same rule let pass, and that somebody rejected."""
    with book(project) as db:
        record = stored(project, "line-pass")
        record.update(decisionId="line-second", name="second.png", photoHash="b" * 64)
        record.pop("fieldImageAvailable", None)
        record["fieldAssignment"].update(bundle="b" * 64, group="second", linkedBundles=[])
        db.execute("begin immediate")
        decision_records.save(db, record)
    other.put(base + "/line-decisions/line-second/confirmation", json=dict(revision=0, verdict="NG")).raise_for_status()


def misses(project):
    """How many misses the count of the only rule holds, and whether it says that one of its passes was a miss."""
    with book(project) as db:
        (rule,), = db.execute("select key from mes.field_summary").fetchall()
        found = field_evidence.read(db, rule)
    return found["missed"], bool(found["observedPassMiss"])


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("beside", (False, True), ids=("alone", "beside another miss"))
@pytest.mark.parametrize("settled", ("NG", "OK"))
@pytest.mark.parametrize("finder", ("the manager", "somebody else"))
@pytest.mark.parametrize("record", ("whole", "its answer was kept", "known nowhere else"))
def test_r468_a_disagreement_about_a_damaged_record_is_settled_like_any_other(reviewers, line, record, finder, settled, beside):
    """Settled as a defect the miss counts. Settled as good it is gone when the manager who settles found the defect. The
    reject of somebody else is not ended by one person's good (``opinions``): that miss goes when its author says good too.
    The same at once and after a start, for a damaged record and a whole one, and never for the miss of another photo."""
    api, other, base, project = reviewers
    url, _ = line
    percent(api, base, 0)
    if beside:
        another_miss(project, other, base)
    first, then = (api, other) if finder == "the manager" else (other, api)
    first.put(url, json=dict(revision=0, verdict="NG")).raise_for_status()
    if record == "known nowhere else":
        known_nowhere_else(project)
    if record != "whole":
        bad_block(project, "in the sample")
    _restart(project)
    then.put(url, json=dict(revision=1, verdict="OK", **STATED)).raise_for_status()
    assert stored(project, "line-pass")["reasons"] == ["conflicting_decisions"]
    assert misses(project) == (1 + beside, True)
    _restart(project)
    settled_line(api, url, 2, settled).raise_for_status()
    stands = settled == "NG" or finder == "somebody else"
    for _ in range(2):
        assert misses(project) == (stands + beside, stands or beside)
        _restart(project)
    if settled == "OK" and stands:
        other.put(url, json=dict(revision=3, verdict="OK", **STATED)).raise_for_status()
        for _ in range(2):
            assert misses(project) == (int(beside), beside)
            _restart(project)


@pytest.mark.usefixtures("opened_release")
def test_r468_a_photo_of_the_sample_goes_on_waiting_after_its_record_was_damaged(reviewers, line):
    api, _, base, project = reviewers
    url, _ = line
    percent(api, base, 0)
    with book(project) as db:
        record = stored(project, "line-pass")
        record["fieldAssignment"].update(stream="audit")
        db.execute("begin immediate")
        decision_records.save(db, record)
    assert counted(project)[1] == 1
    known_nowhere_else(project)
    bad_block(project, "no record")
    _restart(project)
    assert counted(project)[1] == 1
    api.put(url, json=dict(revision=0, verdict="OK", **STATED)).raise_for_status()
    assert counted(project)[1] == 0 and stored(project, "line-pass")["fieldAssignment"] is None


@pytest.mark.parametrize("counted_as, text, fact, sample", (
    ([("a rule", 1)], dict(stream="audit", config=dict(a=1), bundle="b"), None, dict(stream="audit", bundle="b", key="a rule")),
    ([("a rule", 1)], {}, None, dict(key="a rule")),
    ([("a rule", 1), ("another", 1)], {}, None, dict(key=None)),   # one of every rule of its model
    ([("a rule", 1), ("another", 0)], dict(key="of the text"), None, dict(key="a rule")),
    ([("a rule", 0)], dict(stream="audit"), None, None),           # neither a miss nor awaited
    ([], dict(stream="audit", bundle="b\ufffd"), None, dict(stream="audit")),
    ([], {}, None, None),
    ([], dict(stream="audit", key="k"), dict(final="P", human=None), dict(stream="audit", key="k")),   # its sample waited
    ([], dict(stream="audit", key="k"), dict(final="P", human="OK"), None),
    ([], dict(stream="unsampled", key="k"), dict(final="P", human=None), None),
    ([], dict(stream="unsampled", key="k"), dict(final="F", human="NG"), dict(stream="unsampled", key="k")),
))
def test_r468_what_is_left_of_a_sample_assignment(monkeypatch, counted_as, text, fact, sample):
    monkeypatch.setattr(record_recovery, "_counted", lambda db, identifier: counted_as)
    left = record_recovery._sample(None, "line", text, fact)
    assert left == sample and not field_evidence.complete(left)


def test_r467_the_damaged_receipt_of_a_skipped_file_stays_one_and_holds_nothing(reviewers):
    api, _, base, project = reviewers
    run, _ = first_pass(api, base)
    identifier = record_recovery.skip_key(run_id(run), 1)
    receipt = record_recovery.skip_record(identifier, run_id(run), record_recovery.now(), dict(model="model", name="again.png"),
                                          project["id"])
    with book(project) as db:
        db.execute("insert into mes.decisions values(?,?,?)",
                       (identifier, receipt["time"], json.dumps(receipt, ensure_ascii=False)))
        operation_trends.record(db, receipt)
    damage(project, identifier)
    for _ in range(2):
        _restart(project)
        left = stored(project, identifier)
        assert (left["verdict"], left["name"], left["source"], left["modelId"]) == ("건너뜀", "again.png", "watch", "model")
        assert carried.unlinked_rejects(project) is None
        is_pass(api, base, run)
        found = api.get(base + "/decision-search?q=again&verdict=건너뜀").raise_for_status().json()["items"]
        assert [row["decisionId"] for row in found] == [identifier]


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("lost", ("null", "x'ff00'"), ids=("no key", "a key that is no text"))
def test_r467_a_damaged_row_without_a_key_is_found_again(reviewers, line, lost):
    """The row knows its key when its text can be read. Else it stands as a re-check under a key of its own."""
    api, _, base, project = reviewers
    for text in ("body", "substr(body,1,length(body)/2)"):
        with sqlite3.connect(store.v2_dir(project) / decision_records.FILE) as db:
            for name, in db.execute("select name from sqlite_master where type='index' and tbl_name='decisions' "
                                    "and sql like '%json%'").fetchall():
                db.execute(f'drop index "{name}"')
            db.execute(f"update decisions set id={lost},body={text} where id='line-pass'")
        db.close()
        _restart(project)
        with book(project) as db:
            names = [name for name, in db.execute("select id from mes.decisions") if name[0] != "!"]
        if text == "body":
            assert names == ["line-pass"]
        else:
            assert len(names) == 1 and names[0].startswith("unreadable-")
        shown = get_after_comparison(api, base + "/decisions?limit=1000").raise_for_status().json()["items"]
        assert names[0] in {row["decisionId"] for row in shown}


def test_every_reason_of_this_module_says_what_a_person_can_do():
    for code in (record_recovery.BEHIND, record_recovery.DAMAGED, record_recovery.UNAVAILABLE, record_recovery.UNLINKED):
        assert MESSAGES[code].endswith(("하십시오.", "판정해야 합니다."))


@pytest.mark.parametrize("reasons, kind, word", [
    (["changed_evidence", "decision_undone"], "undo", "REVIEW"),
    (["changed_evidence", "record_behind"], "return", "REVIEW"),
    (["changed_evidence", "settlement_open"], "settle", "REVIEW"),
    (["changed_evidence", "region_defect"], None, "NG"),
    (["changed_evidence"], "disagree", "REVIEW"),
    (["changed_evidence"], "undo", "REVIEW"),            # an earlier version did not name it
    (["unsupported_depth"], "undo", "REVIEW"),           # the withdrawn input is named instead
    (["changed_evidence", "legacy_history"], "undo", None),
    (["changed_evidence", "source_decision_changed"], "undo", None),
    (["low_confidence"], "undo", None),                  # back at the model's own re-check
])
def test_the_ledger_alone_gives_a_photo_the_weight_its_inspection_gave_it(reasons, kind, word):
    """While an inspection cannot be read, a photo the index lost weighs as the ledger says: no taken back or disputed
    word is lost, and a re-check that no person's word holds adds none."""
    record = dict(verdict="재검", humanVerdict=None, name="part.png", reasons=reasons,
                  overrideHistory=[dict(act=dict(kind=kind))] if kind else [])
    own, disputes = record_recovery.word_in(record, "run", 1, "pixels")
    assert [row[4] for row in own] == ([word] if word else []) and disputes == ([("run", 1)] if word else [])


@pytest.mark.parametrize("name_only", [True, False])
def test_removal_counts_only_the_hold_that_ends(reviewers, name_only):
    api, _, base, project = reviewers
    first, _ = pair(reviewers)
    if name_only:
        strip(project, first, original=True, book_too=True)
    api.post(first + "/archive").raise_for_status()
    jid = run_id(first)
    counts = dict(unidentified=0, fileNames=int(name_only), pictures=0)
    assert api.get(base + "/removal-holds", params={"run": jid}).json() == counts
    assert api.get(base + "/removal-holds").json() == dict(counts, pictures=int(not name_only))
    api.delete(first).raise_for_status()
    assert api.get(base + "/artifact-audit").json()["items"][-1]["endedRejectHolds"] == counts
    with book(project) as db:
        word = carried.standing(db, None, "first.png", trial=False, sorting=False, deleted={jid})
        assert word["kind"] is None
        assert bool(db.execute("select 1 from mes.deleted_words where run=?", (jid,)).fetchone()) != name_only
    from pathlib import Path
    from backend.api.v2 import project_removal
    removal = api.get(base + "/removal-holds").raise_for_status().json()
    assert removal == dict(unidentified=0, fileNames=0, pictures=int(not name_only))
    api.delete(base).raise_for_status()
    log = Path(project["project_dir"]).parent / project_removal.RECORD
    row = json.loads(log.read_text(encoding="utf-8").splitlines()[-1])
    assert row["by"] and row["endedRejectHolds"] == removal
