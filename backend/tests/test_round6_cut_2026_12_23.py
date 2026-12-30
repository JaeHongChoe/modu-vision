"""The round-6 cut (C1 to C5): the cases that hold the rulings on the worker's interim report.

C1: no pass is carried. C2: an undo never brings a pass back. C3: the two-person check is off or every pass.
C5: the store counts every save (R6-4), a raise stores its follow-up with the setting (R6-9), a per-verdict copy
is an export of its moment whose files follow their record (R6-7), and every start compares the ledger with the
index of decisions (R6-18). Inference is the only thing replaced by a stand-in.
"""
from __future__ import annotations

import json
import time

import pytest

from backend.api.v2 import carried, decision_records, live_copies, photo_pages, second_check_raise, store
from backend.api.v2.errors import ApiV2Error
from backend.tests.test_api_v2 import server  # noqa: F401  (fixture)
from backend.tests.test_carried_decisions import ledger, photo, run_id
from backend.tests.test_crosscheck_paths import watching  # noqa: F401  (fixture)
from backend.tests.test_crosscheck_verdict import decide, goodbad, held_pass, passed, stand_in, terminal, upload
from backend.tests.test_crosscheck_verdict_round5_2026_12_22 import first_pass, percent
from backend.tests.test_crosscheck_verdict_round6_2026_12_22 import _restart
from backend.tests.test_crosscheck_verdict_second_2026_12_19 import undo

# The stops of a model's own pass are the subject: with the value closed they would hold for the lock alone.
pytestmark = pytest.mark.usefixtures("opened_release")


@pytest.mark.parametrize("first, then", [("NG", "OK"), ("OK", "NG")])
def test_history_and_photo_name_the_same_word_after_an_undo(server, monkeypatch, first, then):  # noqa: F811
    """Ruling 1, with the undo rule of 2026-12-23: what a person said before the action they took back is history, so
    neither their earlier reject nor their earlier pass returns. The photo waits for a person, and no decision in the
    record's history is marked as standing."""
    app, api = server
    _, base, _ = goodbad(app, api, "되돌린 뒤의 기록")
    stand_in(monkeypatch, held_pass)
    run = upload(api, base, ["part.png"])
    summary = terminal(api, run)
    assert decide(api, run, summary, 1, first, 0).status_code == 200
    assert decide(api, run, summary, 1, then, 1, override=True).status_code == 200
    undo(api, run, summary, 2).raise_for_status()
    row = photo(api, run)
    record = ledger(api, base)[f"{run_id(run)}-1"]
    standing = [(e["event"], e["decision"], e["revision"]) for e in record["overrideHistory"] if e.get("stands")]
    assert record["verdict"] == "재검", record
    assert row["decision"] is None and passed(api, run) == 0 and standing == [], (row, standing)


def test_a_state_without_the_second_persons_entry_reads_as_waiting():
    """Ruling 5. With the check on, a person's decision whose second person's entry is missing from the state
    waits (``needs_second_check``); a stored rate between 1 and 99 reads as on (C3)."""
    entry = dict(pid=1, event="decision", decision="OK", revision=1, actor="first", at="2026-12-23T00:00:00+00:00")
    row = dict(source="run", runId="r1", rowId=1, humanVerdict="OK", overrideHistory=[entry])
    for state in ({"secondCheckPercent": 100}, {"secondCheckPercent": 100, "reviewResults": {}},
                  {"secondCheckPercent": 37}, {"secondCheckPercent": 100, "reviewResults": []}):
        assert decision_records.needs_second_check(row, state), state
        assert decision_records.current_check(row, state) in ("pending", "unmatched"), state
    assert not decision_records.needs_second_check(row, {"secondCheckPercent": 0})
    assert not decision_records.needs_second_check(row, {})


def test_a_save_from_an_older_read_is_refused_and_any_other_save_is_counted(server):  # noqa: F811
    """R6-4. The store itself checks the revision a save was read at, whichever code writes the project's
    settings: a body written back from an older read is refused; a change made in place is counted."""
    app, api = server
    _, base, project = goodbad(app, api, "저장 차례")
    with photo_pages.connection(project) as db:
        old = db.execute("select body from meta where id=1").fetchone()[0]
    before = json.loads(old).get(photo_pages.REVISION) or 0
    percent(api, base, 100)   # another save in between
    with photo_pages.connection(project) as db:
        now = json.loads(db.execute("select body from meta where id=1").fetchone()[0])[photo_pages.REVISION]
    assert now > before
    with pytest.raises(ApiV2Error) as refused:
        with photo_pages.connection(project) as db:
            db.execute("update meta set body=? where id=1", (old,))
    assert (refused.value.status, refused.value.code) == (409, "project_changed")
    assert store.metadata(project)[0]["secondCheckPercent"] == 100
    with photo_pages.connection(project) as db:
        db.execute("update meta set body=json_set(body,'$.secondCheckBlind',json('false')) where id=1")
    with photo_pages.connection(project) as db:
        body = json.loads(db.execute("select body from meta where id=1").fetchone()[0])
    assert body[photo_pages.REVISION] == now + 1 and body["secondCheckBlind"] is False


@pytest.mark.parametrize("change", ["raise", "undo", "reject"])
def test_exported_pass_file_is_counted_and_moved_to_recheck(watching, monkeypatch, change):  # noqa: F811
    """Ruling 4 (R6-7). The per-verdict copy is an export of its moment. The raise preview counts its pass
    files, and a file follows its record when the record changes: it is moved to the copy's folder of the verdict
    that stands now, not removed. Without a restart. (Adjusted: a reject is in 불합격; it was 재검.)"""
    api, base, project, _, _, copies = watching
    stand_in(monkeypatch, held_pass)
    run, summary = first_pass(api, base)
    api.post(run + "/copy", json={"folder": "sorted"}).raise_for_status()
    exported, = copies.folder.glob("*/합격/*")
    data = exported.read_bytes()
    preview = api.get(base + "/review/settings/raise?percent=100").raise_for_status().json()
    assert preview["waiting"] == 1 and preview["passFolder"] == 1, preview
    if change == "raise":
        percent(api, base, 100)
    elif change == "undo":
        undo(api, run, summary, 1).raise_for_status()
    else:
        decide(api, run, summary, 1, "NG", 1, override=True).raise_for_status()
    assert carried.idle(30)
    live_copies.settle(project, retry=True, wait=None)
    assert not passed(api, run)
    assert not list(copies.folder.glob("*/합격/*"))
    moved = [p for p in copies.folder.glob("*/*/*") if p.is_file()]
    assert [p.parent.name for p in moved] == ["불합격" if change == "reject" else "재검"]
    assert [p.read_bytes() for p in moved] == [data] and moved[0].parent.parent == exported.parent.parent, moved


def test_a_stored_follow_up_is_finished_after_a_restart(watching, monkeypatch):  # noqa: F811
    """R6-9. The follow-up of turning the check on is stored with the setting. A process that stopped after the
    save and before the follow-up finishes it at its next start: the pass file leaves the pass folder."""
    api, base, project, _, _, copies = watching
    stand_in(monkeypatch, held_pass)
    run, _ = first_pass(api, base)
    api.post(run + "/copy", json={"folder": "sorted"}).raise_for_status()
    with monkeypatch.context() as stopped:
        stopped.setattr(second_check_raise, "follow", lambda *args, **kwargs: 0)
        percent(api, base, 100)
    assert store.metadata(project)[0].get(second_check_raise.FOLLOW)
    assert len(list(copies.folder.glob("*/합격/*"))) == 1
    _restart(project)
    assert not list(copies.folder.glob("*/합격/*")) and len(list(copies.folder.glob("*/재검/*"))) == 1
    assert not store.metadata(project)[0].get(second_check_raise.FOLLOW)
    assert not passed(api, run)


SIZE = 100_000


def test_start_compares_ledger_and_index_in_one_pass_at_100000_person_decisions(tmp_path):
    """R6-18. Every start compares the person's decisions in the ledger with the index of decisions
    (``carried.index_gaps``). Measured at 100,000 person decisions; three of them are missing from the index
    or stand there with another word, and one belongs to a deleted inspection."""
    (tmp_path / "v2").mkdir()
    with decision_records.connection(tmp_path / "v2") as db:
        db.execute("begin")
        bodies, index = [], []
        for i in range(SIZE):
            run, pid = f"r{i // 10}", i % 10 + 1
            verdict = "NG" if i % 7 == 0 else "OK"
            bodies.append((f"{run}-{pid}", "2026-12-23T00:00:00+00:00", json.dumps(dict(
                source="run", runId=run, rowId=pid, humanVerdict=verdict,
                verdict="불합격" if verdict == "NG" else "합격",
                overrideHistory=[dict(event="decision", decision=verdict, actor="first", at="2026-12-23T00:00:00+00:00", revision=1)]))))
            if i not in (5, 70_001, 99_999, 42):
                index.append((run, pid, f"p{i}", f"{i}.png", verdict, i, 0, 0, None))
            elif i == 70_001:
                index.append((run, pid, f"p{i}", f"{i}.png", "NG" if verdict == "OK" else "OK", i, 0, 0, None))
        db.executemany("insert into mes.decisions values(?,?,?)", bodies)
        db.executemany("insert into mes.photo_decisions values(?,?,?,?,?,?,?,?,?)", index)
        db.execute("commit")
        started = time.perf_counter()
        gaps = carried.index_gaps(db, deleted={"r4"})
        took = time.perf_counter() - started
    print(f"index_gaps over {SIZE} person decisions: {took:.3f} s")
    assert gaps == {"r0", "r7000", "r9999"}
    assert took < 20, took
