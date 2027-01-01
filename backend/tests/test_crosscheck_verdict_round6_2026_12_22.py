"""Sixth independent review. Only an unsafe observation can satisfy a strict expected failure."""
from __future__ import annotations

import json
import multiprocessing
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import datetime, timedelta
from threading import Barrier
from types import SimpleNamespace

import pytest

from backend.api.v2 import access, carried, decision_records, inspection, live_copies, review_claims, store
from backend.tests.photo_shown import keep_line_photo, look_line, settled_line
from backend.tests.test_api_v2 import png
from backend.tests.test_carried_decisions import as_an_earlier_release_answered, ledger, photo, run_id, three_runs
from backend.tests.test_crosscheck_paths import until, watching  # noqa: F401
from backend.tests.test_crosscheck_verdict import (
    allow_exception, decide, held_pass, passed, stand_in, stored_evaluation_pass, terminal, upload,  # noqa: F401
)
from backend.tests.test_crosscheck_verdict_round5_2026_12_22 import finding, first_pass, percent
from backend.tests.test_crosscheck_verdict_second_2026_12_19 import (
    check, line, reviewers, undo,  # noqa: F401
)
from backend.tests.test_team_server import team  # noqa: F401
from backend.tests.test_verdict_enumeration import STATED, _as_an_earlier_version_left_it
from backend.tests.test_verdict_settlement_2026_12_20 import settle

# The stops of a model's own pass are the subject: with the value closed they would hold for the lock alone.
pytestmark = pytest.mark.usefixtures("opened_release")


def receipt(project, run):
    return inspection.home(project) / run_id(run) / "run.sqlite"


def _restart(project, *, upgrade=False, service=False):
    # A normal start has no in-memory request for a full rebuild. Preserve the on-disk change marks.
    assert carried.idle(30)
    key = str(store.v2_dir(project))
    for cache in (carried._built, carried._dirty, carried._stale):
        cache.discard(key)
    if upgrade:
        with decision_records.connection(store.v2_dir(project)) as db:
            db.execute("update mes.carry_index set version=version-1 where id=1")
    if service:
        job = carried.start_check(project)
        if job:
            job.join(45)
            assert not job.is_alive()
    carried.ensure(project)


def vote(other, base, run, verdict, revision=1):
    """The inspector's own verdict, which is stored as the second opinion. The photo is an ordinary re-check for them
    (ruling of 2026-12-23): they open it and decide it; one that reads as a reject, by changing it. A pass that waits has
    for them the number of a photo nobody decided (R195)."""
    row = photo(other, run)
    shown = row["decisionRevision"]
    assert shown == (0 if (row["decision"], row["verdict"], revision) == (None, "REVIEW", 1) else revision), row
    decide(other, run, terminal(other, run), 1, verdict, shown, override=row["decision"] is None and row["verdict"] != "REVIEW",
           visibleMs=700).raise_for_status()
    return f"second/inspection/{run_id(run)}-1/{revision}"


def later(api, base, name="renamed.png"):
    run = upload(api, base, [name])
    terminal(api, run)
    return run


def infer(api, base):
    key = api.post(base + "/inference-keys", json={"name": "검사"}).raise_for_status().json()["key"]

    def send(request, name="renamed.png", part=None):
        return api.post(base + "/models/operating/infer", files={"file": (name, png(dot=0), "image/png")},
                        headers={"Authorization": "Bearer " + key, "Idempotency-Key": request},
                        params={"partId": part} if part else {}).raise_for_status().json()
    return send


def trail(at):
    return dict(secondCheckPercent=0, accessHistory=[
        dict(event=access.PERCENT_EVENT, at=at, previous=0, current=100),
        dict(event=access.PERCENT_EVENT, at=at, previous=100, current=0)])


STAMP = "2026-12-20T01:00:00+00:00"


# R6-1: its scenario is removed by C3 (off or on, read from the present setting; no history of rates). Kept (adjusted by the worker, listed in the report), asserting the
# new safe outcome: turning the check off is a recorded
# manager's act after which one person's pass is final; a broken time on that record changes nothing, and turning
# the check on again stops the pass at once.
@pytest.mark.parametrize("time", [None, "invalid"], ids=["missing", "unreadable"])
def test_broken_lowering_time(reviewers, time):
    api, _, base, project = reviewers
    run, _ = first_pass(api, base)
    percent(api, base, 100)
    assert not passed(api, run)
    percent(api, base, 0)
    assert passed(api, run) == 1
    with store.transaction(project) as state:
        event = state["accessHistory"][-1]
        assert event["event"] == access.PERCENT_EVENT and (event["previous"], event["current"]) == (100, 0)
        if time is None:
            del event["at"]
        else:
            event["at"] = time
    _restart(project)
    assert passed(api, run) == 1 and ledger(api, base)[run_id(run) + "-1"]["verdict"] == "합격"
    percent(api, base, 100)
    check(not passed(api, run), ledger(api, base)[run_id(run) + "-1"]["verdict"])


# R6-2: its scenario is removed by C3. Kept (adjusted by the worker, listed in the report), asserting the
# new safe outcome: the instant of the change is never compared with the decision;
# after the check is turned off the pass is final, and turning it on again stops it.
def test_change_at_indistinguishable_instant(reviewers, monkeypatch):
    api, _, base, project = reviewers
    percent(api, base, 100)
    run, _ = first_pass(api, base)
    assert not passed(api, run)
    instant = datetime.fromisoformat(store_time := ledger(api, base)[run_id(run) + "-1"]["overrideHistory"][0]["at"])

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return instant.astimezone(tz)

    with monkeypatch.context() as patch:
        patch.setattr(access, "datetime", Clock)
        percent(api, base, 0)
    assert store.read_state(project)["accessHistory"][-1]["at"] == store_time
    assert passed(api, run) == 1
    percent(api, base, 100)
    check(not passed(api, run), "다시 켠 뒤 합격")


# R6-3: its scenario is removed by C3 (no draw, no history of rates). Kept (adjusted by the worker, listed in the report), asserting the
# new safe outcome: the present setting alone is read, the same by an old and a
# fresh reader, whatever the history says; a value other than 0 reads as on.
def test_corrected_entries_and_fresh_reader_agree():
    state = trail(STAMP)
    high, low = state["accessHistory"]
    for value in (0, 100):
        high["current"] = low["previous"] = value
        fresh = json.loads(json.dumps(state))
        assert review_claims.percent(state) == review_claims.percent(fresh) == 0
    for stored, read in ((0, 0), (100, 100), (50, 100), (1, 100), (None, 100), ("0", 100), (0.0, 100), (True, 100)):
        check(review_claims.percent(dict(state, secondCheckPercent=stored)) == read, (stored, read))
    assert review_claims.percent({}) == 0


# The draw this test read is removed by C3 (adjusted by the worker, listed in the report): a history of any length,
# with any times, does not change what the setting says.
def test_same_second_distinct_instants_and_truncated_history():
    t = datetime.fromisoformat(STAMP)
    state = trail((t + timedelta(microseconds=2)).isoformat())
    state["accessHistory"][0]["at"] = (t + timedelta(microseconds=1)).isoformat()
    assert review_claims.percent(state) == 0 and review_claims.percent(dict(state, secondCheckPercent=100)) == 100
    for first in (STAMP, None, "invalid"):
        cut = dict(accessHistory=[dict(event="assign", at=first)] * access.HISTORY_LIMIT, secondCheckPercent=100)
        assert review_claims.checking(cut) and not review_claims.checking(dict(cut, secondCheckPercent=0))


def write_zero(project, pipe):
    # A separate interpreter, its own project lock, the same catalogue. Pause after the settings read.
    from backend.api.v2 import review_queue

    def pause(*_):
        pipe.send("read")
        assert pipe.poll(60) and pipe.recv() == "continue"

    request = SimpleNamespace(state=SimpleNamespace(scoped_project=project), path_params={"project_id": project["id"]})
    token = store.check_before_update.set(pause)
    try:
        # C5 (R6-4): the store refuses a save made from a read older than the raise. Adjusted by the worker: the
        # reviewer's child expected its stale save to go through; now the refusal itself is asserted.
        review_queue.review_settings(project["id"], request, review_queue.SettingsChange(secondCheckPercent=0))
    except store.ApiV2Error as error:
        assert (error.status, error.code) == (409, "project_changed"), error.code
    else:
        raise AssertionError("a settings save from a read before the raise was written")
    finally:
        store.check_before_update.reset(token)


# R6-4: fixed by C5 (a version check in the store) at this head; the strict mark is removed and the test stands as written.
def test_two_settings_writers(reviewers):
    from importlib import import_module
    from pathlib import Path

    api, _, base, project = reviewers
    run, _ = first_pass(api, base)
    ctx = multiprocessing.get_context("spawn")
    parent, child = ctx.Pipe()
    # pytest may import this module as tests.*. A new interpreter starts at the repository root.
    worker = import_module("backend.tests." + Path(__file__).stem)
    writer = ctx.Process(target=worker.write_zero, args=(project, child))
    writer.start()
    try:
        assert parent.poll(60) and parent.recv() == "read"
        percent(api, base, 100)
        assert not passed(api, run)
    finally:
        parent.send("continue")
        writer.join(70)
        parent.close()
        child.close()
    assert writer.exitcode == 0
    _restart(project)
    check(not passed(api, run), "인상 저장 뒤 대기하던 사진이 동의 없이 합격")


# R6-5: fixed by C3 (consent: two accounts after trimming) at this head; the strict mark is removed and the test stands as written.
def test_folder_agreement_needs_distinct_accounts(reviewers):
    api, other, base, project = reviewers
    percent(api, base, 100)
    run, _ = first_pass(api, base)
    key = vote(other, base, run, "OK")
    assert passed(api, run) == 1
    with store.transaction(project) as state:
        result = state["reviewResults"][key]
        result["who"] = result["firstReviewer"] + " "
    _restart(project, upgrade=True)
    check(not passed(api, run), photo(api, run).get("secondCheck"))


# R6-6: fixed by C3 (consent: the second verdict equals the first) at this head; the strict mark is removed and the test stands as written.
def test_conflicting_opinion_in_an_old_agreement(reviewers, line):
    api, _, base, project = reviewers
    with decision_records.connection(store.v2_dir(project)) as db:
        item = json.loads(db.execute("select body from mes.decisions where id='line-pass'").fetchone()[0])
        item.pop("fieldAssignment", None)
        item.update(verdict="재검", overrideHistory=[
            dict(revision=1, actor="A", decision="OK", secondCheck="pending", at=item["time"]),
            dict(revision=2, actor="B", decision="NG", secondCheck="agreed", at=item["time"]),
        ])
        db.execute("update mes.decisions set body=? where id='line-pass'", (json.dumps(item),))
    _restart(project, upgrade=True)
    current = ledger(api, base)["line-pass"]
    check(current["verdict"] != "합격", (current["verdict"], current["overrideHistory"]))


# R6-7: fixed by C5 (per-verdict files follow their record) at this head; the strict mark is removed and the test stands as written.
@pytest.mark.parametrize("change", ["raise", "undo", "reject"])
def test_published_pass_follows_original(watching, monkeypatch, change):
    api, base, project, _, _, copies = watching
    stand_in(monkeypatch, held_pass)
    run, summary = first_pass(api, base)
    api.post(run + "/copy", json={"folder": "sorted"}).raise_for_status()
    assert len(list(copies.folder.glob("*/합격/*"))) == 1
    if change == "raise":
        percent(api, base, 100)
    elif change == "undo":
        undo(api, run, summary, 1).raise_for_status()
    else:
        decide(api, run, summary, 1, "NG", 1, override=True).raise_for_status()
    _restart(project, upgrade=True)
    live_copies.settle(project, retry=True, wait=None)
    assert not passed(api, run)
    check(not list(copies.folder.glob("*/합격/*")), change)


# R6-8: its scenario is removed by C1 (no pass is carried; three_runs now asserts the later inspections wait). Kept (adjusted by the worker, listed in the report), asserting the
# new safe outcome: after the raise and a
# restart the first waits for its second person and no later inspection is a pass.
def test_restart_between_raise_and_recall(reviewers):
    api, _, base, project = reviewers
    first, _, copies = three_runs(api, base)
    # Restore the committed catalogue image at this exact boundary, before any follow-up writes.
    with store.transaction(project) as state:
        access.audit(state, SimpleNamespace(state=SimpleNamespace()), access.PERCENT_EVENT, previous=0, current=100)
        state["secondCheckPercent"] = 100
    _restart(project, service=True)
    assert not passed(api, first)
    check(not any(passed(api, run) for run in copies), [passed(api, run) for run in copies])


# R6-9: fixed by C5 (the follow-up is stored with the setting) at this head; the strict mark is removed and the test stands as written.
def test_one_unreadable_watch_in_a_raise(watching, monkeypatch, tmp_path):
    api, base, project, start, drop, copies = watching
    allow_exception(api, base)
    runs, per_run = [], 8
    for i in range(3):
        run = start()
        runs.append(run)
        names = [f"sample{i}_{j}.png" for j in range(per_run)]
        for j, name in enumerate(names):
            drop(name, 140 + i * per_run + j)
        until(lambda: len(copies().get("합격", [])) == (i + 1) * per_run, 45)
        api.post(run + "/cancel").raise_for_status()
        summary = terminal(api, run)
        until(lambda: not inspection._workers, 30)
        for name in names:
            (tmp_path / "in" / name).unlink(missing_ok=True)
        for row in api.get(run + "/photos").json()["items"]:
            decide(api, run, summary, row["id"], "OK", row["decisionRevision"],
                   override=True, visibleMs=700).raise_for_status()
    assert len(copies()["합격"]) == 3 * per_run
    preview = api.get(base + "/review/settings/raise?percent=100").raise_for_status().json()
    assert preview["waiting"] == preview["passFolder"] == 3 * per_run
    paths = sorted(receipt(project, run).resolve().as_uri() + "?mode=ro" for run in runs)
    connect, attempts = sqlite3.connect, []

    def locked(path, *args, **kwargs):
        if str(path) in paths:
            attempts.append(paths.index(str(path)))
            if str(path) == paths[1]:
                raise sqlite3.OperationalError("database is locked")
        return connect(path, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(sqlite3, "connect", locked)
        percent(api, base, 100)
    assert 1 in attempts and not any(passed(api, run) for run in runs)
    live_copies.settle(project, retry=True, wait=None)
    check(not copies().get("합격"), (attempts, copies()))


# R6-10: fixed by C1 (no pass is carried) at this head; the strict mark is removed and the test stands as written.
def test_missing_ledger_entry(reviewers):
    api, _, base, project = reviewers
    percent(api, base, 100)
    first, _ = first_pass(api, base)
    with decision_records.connection(store.v2_dir(project)) as db:
        assert db.execute("delete from mes.decisions where id=?", (run_id(first) + "-1",)).rowcount == 1
    _restart(project)
    assert not passed(api, first)
    repeat = later(api, base)
    check(not passed(api, repeat), photo(api, repeat).get("decisionSourceRun"))


# R6-11: its scenario is removed by C1. Kept (adjusted by the worker, listed in the report), asserting the
# new safe outcome: no later inspection is a pass after the partial restore.
def test_partial_backup_without_source_or_index(reviewers):
    api, _, base, project = reviewers
    first, _, copies = three_runs(api, base)
    path = receipt(project, first)
    path.rename(path.with_suffix(".saved"))
    with decision_records.connection(store.v2_dir(project)) as db:
        for table in ("photo_decisions", "carry_runs"):
            assert db.execute(f"delete from mes.{table} where run=?", (run_id(first),)).rowcount == 1
    _restart(project, upgrade=True)
    assert carried.idle(30)
    counts = [passed(api, run) for run in copies]
    check(not any(counts), counts)


# R6-12: fixed by C5 (summary and ledger agree) at this head; the strict mark is removed and the test stands as written.
def test_legacy_without_journal_table(reviewers):
    api, _, base, project = reviewers
    run = later(api, base)
    _as_an_earlier_version_left_it(project, run, 1, "legacy_unknown")
    percent(api, base, 100)
    _restart(project, upgrade=True)
    assert ledger(api, base)[run_id(run) + "-1"]["verdict"] == "재검" and not passed(api, run)
    with closing(sqlite3.connect(receipt(project, run))) as db, db:
        db.execute("drop table decisions")
    _restart(project)
    assert ledger(api, base)[run_id(run) + "-1"]["verdict"] == "재검"
    check(not passed(api, run), passed(api, run))


# R6-13: fixed by C5 (summary and ledger agree) at this head; the strict mark is removed and the test stands as written.
def test_missing_journal_actor(reviewers):
    api, _, base, project = reviewers
    percent(api, base, 100)
    run, _ = first_pass(api, base)
    with closing(sqlite3.connect(receipt(project, run))) as db, db:
        assert db.execute("update decisions set actor='' where pid=1").rowcount == 1
    _restart(project)
    assert ledger(api, base)[run_id(run) + "-1"]["verdict"] == "재검"
    check(not passed(api, run), passed(api, run))


def seen_by_the_second(person, run, first):
    """The first verdict as the person sees it who can decide second (ruling of 2026-12-23): the current verdict like
    everybody, a reject at once and a pass as a re-check, but not who said it, when, or that somebody did."""
    row = photo(person, run)
    now = row["decision"] or row["verdict"]
    assert (now, row["reviewer"], row["reviewedAt"]) == ("REVIEW" if first == "OK" else "NG", None, None), row


# R6-14 (listed under C4). Ruling of 2026-12-23: the current verdict and every count are the same for every reader, so
# the numbers follow the first verdict for the second person as well; what was said stays hidden.
def test_blind_review_count(reviewers):
    api, other, base, _ = reviewers
    percent(api, base, 100)
    run, summary = first_pass(api, base)
    for revision, first in enumerate(("OK", "NG")):
        if first == "NG":
            decide(api, run, summary, 1, first, revision, override=True).raise_for_status()
        mine, theirs = (person.get(run).raise_for_status().json() for person in (api, other))
        assert theirs["counts"] == mine["counts"] == {"REVIEW" if first == "OK" else "NG": 1}
        assert theirs["reviewCount"] == mine["reviewCount"]
        seen_by_the_second(other, run, first)


# R6-15 (listed under C4): passes at this head. C2 removed the undo's look at other records, so an undo names
# no other record's decision; the strict mark is removed. The blind-leak class stays in Part B (R6-22, 27,
# 29, 30).
@pytest.mark.parametrize("first", ["OK", "NG"])
def test_other_undo_names_the_blind_decision(reviewers, first):
    api, other, base, _ = reviewers
    a, b = later(api, base), later(api, base)
    summary = terminal(other, b)
    decide(other, b, summary, 1, "OK", 0, visibleMs=700).raise_for_status()
    decide(other, b, summary, 1, "NG", 1, override=True).raise_for_status()
    percent(api, base, 100)
    decide(api, a, terminal(api, a), 1, first, 0, visibleMs=700).raise_for_status()
    seen_by_the_second(other, a, first)
    undo(other, b, summary, 2).raise_for_status()
    assert not passed(other, b)
    previous = photo(other, b).get("previousDecision") or {}
    check(previous.get("decision") != first or previous.get("sourceRun") != run_id(a), previous)


# R6-16: fixed by C2 (an undo never brings a pass back) at this head; the strict mark is removed and the test stands as written.
def test_restore_line_settlement_over_reject(reviewers, line):
    api, other, base, project = reviewers
    url, _ = line
    run = later(api, base)
    other.put(url, json=dict(revision=0, verdict="NG")).raise_for_status()
    api.put(url, json=dict(revision=1, verdict="OK", **STATED)).raise_for_status()
    settled_line(api, url, 2).raise_for_status()
    api.put(url, json=dict(revision=3, verdict="NG")).raise_for_status()
    decide(other, run, terminal(other, run), 1, "NG", 0, override=True).raise_for_status()
    answer = api.put(url, json=dict(revision=4, verdict=None)).raise_for_status().json()
    _restart(project)
    pair = answer["verdict"], ledger(api, base)["line-pass"]["verdict"]
    check("합격" not in pair, pair)


# R6-17: its scenario is removed by C1. Kept (adjusted by the worker, listed in the report), asserting the
# new safe outcome: the later inspection never takes the agreed pass over.
def test_new_pending_revision_of_an_agreed_source(reviewers):
    api, other, base, project = reviewers
    percent(api, base, 100)
    run, summary = first_pass(api, base)
    vote(other, base, run, "OK")
    assert passed(api, run) == 1
    repeat = later(api, base)
    assert not passed(api, repeat) and photo(api, repeat)["decisionSourceRun"] is None
    decide(api, run, summary, 1, "OK", 1, override=True, visibleMs=700).raise_for_status()
    assert not passed(api, run) and photo(api, run)["secondCheck"] == "pending"
    assert carried.idle(30)
    _restart(project)
    check(not passed(api, repeat), ledger(api, base)[run_id(repeat) + "-1"]["verdict"])


# R6-18: fixed by the comparison of index and ledger at start at this head; the strict mark is removed and the test stands as written.
def test_missing_reject_from_repeat_index(reviewers, monkeypatch):
    from backend.tests.test_crosscheck_verdict import model_pass

    api, _, base, project = reviewers
    allow_exception(api, base)
    stand_in(monkeypatch, model_pass)
    run = later(api, base, "a.png")
    assert passed(api, run)
    decide(api, run, terminal(api, run), 1, "NG", 0, override=True).raise_for_status()
    with decision_records.connection(store.v2_dir(project)) as db:
        assert db.execute("delete from mes.photo_decisions where run=?", (run_id(run),)).rowcount == 1
    _restart(project)
    assert ledger(api, base)[run_id(run) + "-1"]["verdict"] == "불합격"
    again = later(api, base)
    check(not passed(api, again), photo(api, again)["verdict"])


# R6-19: fixed by C2 (an undo never brings a pass back) at this head; the strict mark is removed and the test stands as written.
def test_line_undo_without_picture_index(reviewers, line):
    api, other, base, project = reviewers
    url, _ = line
    run = later(api, base)
    for rev, value in enumerate(["NG", "OK", "NG"]):
        api.put(url, json=dict(revision=rev, verdict=value, **(STATED if value == "OK" else {}))).raise_for_status()
    decide(other, run, terminal(other, run), 1, "NG", 0, override=True).raise_for_status()
    with decision_records.connection(store.v2_dir(project)) as db:
        assert db.execute("delete from mes.line_words where id='line-pass'").rowcount == 1
    _restart(project)
    answer = api.put(url, json=dict(revision=3, verdict=None)).raise_for_status().json()
    check(answer["verdict"] != "합격", answer["verdict"])


# R6-20: fixed by C2 (an undo never brings a pass back). The manager's settlement is their one good opinion, so the
# folder's photo is no pass before the undo either; after it, neither exit says one.
def test_undo_to_folder_settlement(reviewers):
    api, other, base, project = reviewers
    run = later(api, base)
    summary = terminal(api, run)
    percent(api, base, 100)
    decide(other, run, summary, 1, "NG", 0).raise_for_status()
    decide(api, run, summary, 1, "OK", 1, override=True, visibleMs=700).raise_for_status()
    settle(api, run, summary, "OK", 2).raise_for_status()
    assert passed(api, run) == 0
    decide(api, run, summary, 1, "NG", 3, override=True).raise_for_status()
    undo(api, run, summary, 4).raise_for_status()
    _restart(project)
    current = ledger(api, base)[run_id(run) + "-1"]["verdict"]
    check(not passed(api, run) and current != "합격", (passed(api, run), current))


# R6-21 (listed under C4): passes at this head for the same reason as R6-15 (C2); the strict mark is removed.
@pytest.mark.parametrize("first", ["OK", "NG"])
def test_line_undo_names_the_blind_decision(reviewers, line, first):
    api, other, base, _ = reviewers
    url, _ = line
    run = later(api, base)
    for rev, value in enumerate(["NG", "OK", "NG"]):
        other.put(url, json=dict(revision=rev, verdict=value, **(STATED if value == "OK" else {}))).raise_for_status()
    percent(api, base, 100)
    decide(api, run, terminal(api, run), 1, first, 0, override=True, visibleMs=700).raise_for_status()
    seen_by_the_second(other, run, first)
    result = other.put(url, json=dict(revision=3, verdict=None)).raise_for_status().json()
    assert result["verdict"] == "재검"
    evidence = [r["overrideHistory"][-1].get("act", {}).get("held", {})
                for r in (result, ledger(other, base)["line-pass"])]
    check(not any(e.get("sourceRun") == run_id(run) and e.get("decision") == first for e in evidence), evidence)


# R6-22: fixed by R308 (a reason that says that a first decision waits is not told to the second person).
def test_unrelated_frame_with_same_name(reviewers):
    api, other, base, _ = reviewers
    percent(api, base, 100)
    run, summary = first_pass(api, base)

    def different(dot):
        sent = api.post(base + "/models/model/inspections/upload",
                        files=[("files", ("part.png", png(dot=dot), "image/png"))]).raise_for_status()
        new = base + "/inspections/" + sent.json()["id"]
        terminal(api, new)
        row = photo(other, new)
        return row.get("returnedFor"), row.get("needsReview")

    after_ok = different(1)
    decide(api, run, summary, 1, "NG", 1, override=True).raise_for_status()
    seen_by_the_second(other, run, "NG")
    after_ng = different(2)
    check(after_ok == after_ng, (after_ok, after_ng))


# R6-23: fixed (the reason is in the response model). C1 ends the carried line pass first at the upgrade
# (``carried_pass_ended``, also in the model); the record an earlier release withdrew with
# ``same_photo_other_part`` is written as it left it. The earlier carry is made with the rule the earlier
# release had (adjusted by the worker, listed in the report).
def test_named_repeat_can_be_decided_after_upgrade(reviewers, monkeypatch):
    from fastapi.exceptions import ResponseValidationError

    api, _, base, project = reviewers
    run, _ = first_pass(api, base)
    with monkeypatch.context() as earlier:
        as_an_earlier_release_answered(earlier)
        item = infer(api, base)("old", "part.png")
    assert item["verdict"] == "합격" and item["decisionSourceRun"] == run_id(run)
    identifier = item["decisionId"]
    with decision_records.connection(store.v2_dir(project)) as db:
        db.execute("update mes.decisions set body=json_set(body,'$.partId','sample') where id=?", (identifier,))
    _restart(project, upgrade=True)
    stored = ledger(api, base)[identifier]
    assert stored["verdict"] == "재검" and stored["sourceDecisionChanged"]["reason"] == "carried_pass_ended"
    with decision_records.connection(store.v2_dir(project)) as db:
        db.execute("""update mes.decisions set body=json_set(body,'$.sourceDecisionChanged.reason',
                      'same_photo_other_part') where id=?""", (identifier,))
    assert ledger(api, base)[identifier]["sourceDecisionChanged"]["reason"] == "same_photo_other_part"
    try:
        response = api.put(f"{base}/line-decisions/{identifier}/confirmation", json=dict(revision=0, verdict="NG"))
    except ResponseValidationError as error:
        assert "same_photo_other_part" in str(error)
        response = None
    after = ledger(api, base)[identifier]["verdict"]
    check(response is not None and response.is_success and after == "불합격",
          (response.status_code if response is not None else "validation", after))


@pytest.mark.parametrize("first", ["OK", "NG"])
@pytest.mark.parametrize("state", ["pending", "disputed", "undone"])
def test_unsettled_folder_to_line_and_folder(reviewers, first, state):
    api, other, base, project = reviewers
    percent(api, base, 100)
    run = later(api, base, "part.png")
    summary = terminal(api, run)
    decide(api, run, summary, 1, first, 0, visibleMs=700).raise_for_status()
    _restart(project)
    if state == "disputed":
        vote(other, base, run, "NG" if first == "OK" else "OK")
    elif state == "undone":
        undo(api, run, summary, 1).raise_for_status()
    _restart(project)
    send = infer(api, base)
    for key, part in (("new", None), ("part", "other")):
        answer = send(key, part=part)
        assert answer["verdict"] == "재검" and not answer.get("carriedDecision")
    again = later(api, base)
    row = photo(other, again)
    assert not passed(api, again) and not row["decision"] and not row.get("decisionSourceRun")
    if state == "pending":
        # Whoever may be the second person is not told that a decision waits elsewhere (R308). The first person is.
        assert not row.get("previousDecision") and not row.get("returnedFor"), row
        assert photo(api, again).get("returnedFor") == "source_decision_waiting"


@pytest.mark.parametrize("state", ["pending", "disputed", "undone", "reject"])
def test_line_to_folder_and_another_part(reviewers, line, state):
    api, other, base, project = reviewers
    url, _ = line
    percent(api, base, 100)
    api.put(url, json=dict(revision=0, verdict="NG")).raise_for_status()
    if state != "reject":
        pending = api.put(url, json=dict(revision=1, verdict="OK", **STATED)).raise_for_status().json()
        assert pending["verdict"] == "재검"
    _restart(project)
    if state == "disputed":
        other.put(url, json=dict(revision=2, verdict="NG")).raise_for_status()
    if state == "undone":
        undo_result = api.put(url, json=dict(revision=2, verdict=None)).raise_for_status().json()
        # Ruling of 2026-12-23: the undo leaves its author no earlier statement, their reject included (before: it
        # stood again and needed an undo of its own).
        assert undo_result["verdict"] == "재검"
    _restart(project)
    again = later(api, base)
    assert not passed(api, again) and not photo(api, again).get("decisionSourceRun")
    answer = infer(api, base)("again", part="different")
    assert answer["verdict"] != "합격" and not answer.get("carriedDecision")


@pytest.mark.parametrize("agree", [True, False])
@pytest.mark.parametrize("where", ["folder", "line"])
def test_revival_over_rejection(reviewers, line, agree, where):
    api, other, base, project = reviewers
    url, _ = line
    first = later(api, base)
    conflict = later(api, base, "different.png")
    summary = terminal(api, first)
    percent(api, base, 100 if agree else 0)
    if where == "folder":
        decide(api, first, summary, 1, "OK", 0, override=True, visibleMs=700).raise_for_status()
        if agree:
            vote(other, base, first, "OK")
        assert passed(api, first) == 1
        decide(api, first, summary, 1, "NG", 1, override=True).raise_for_status()
    else:
        api.put(url, json=dict(revision=0, verdict="NG")).raise_for_status()
        api.put(url, json=dict(revision=1, verdict="OK", **STATED)).raise_for_status()
        if agree:
            keep_line_photo(project, "line-pass", png(dot=0))
            look_line(other, base, "line-pass")   # the second person opens the photo
            other.put(url, json=dict(revision=2, verdict="OK", visibleMs=700)).raise_for_status()   # and states nothing beside it
        api.put(url, json=dict(revision=2 + int(agree), verdict="NG")).raise_for_status()
    _restart(project)
    decide(other, conflict, terminal(other, conflict), 1, "NG", 0, override=True).raise_for_status()
    _restart(project)
    if where == "folder":
        undo(api, first, summary, 2).raise_for_status()
        _restart(project)
        assert not passed(api, first)
    else:
        result = api.put(url, json=dict(revision=3 + int(agree), verdict=None)).raise_for_status().json()
        _restart(project)
        assert result["verdict"] != "합격" and ledger(api, base)["line-pass"]["verdict"] != "합격"


def race(first, second):
    ready = Barrier(2, timeout=30)

    def run(call):
        ready.wait()
        return call()

    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(run, first)
        return run(second), future.result(timeout=45)


def test_concurrent_settings_and_decision(reviewers):
    api, _, base, project = reviewers
    run = later(api, base)
    summary = terminal(api, run)
    response, _ = race(lambda: percent(api, base, 100),
                       lambda: decide(api, run, summary, 1, "OK", 0, visibleMs=700))
    response.raise_for_status()
    _restart(project)
    assert not passed(api, run)
    race(lambda: percent(api, base, 0), lambda: percent(api, base, 100))
    _restart(project)
    # C3: the setting that was saved last is the one that is read, whichever it was.
    on = api.get(base + "/review/settings").raise_for_status().json()["secondCheckPercent"] == 100
    assert passed(api, run) == (0 if on else 1)


def test_settlement_and_dispute_same_revision(reviewers):
    api, other, base, project = reviewers
    run = later(api, base)
    summary = terminal(api, run)
    decide(other, run, summary, 1, "NG", 0).raise_for_status()
    decide(api, run, summary, 1, "OK", 1, override=True, visibleMs=700).raise_for_status()
    _restart(project)
    responses = race(lambda: settle(api, run, summary, "OK", 2),
                     lambda: decide(api, run, summary, 1, "OK", 2, override=True, visibleMs=700))
    assert sorted(response.status_code for response in responses) == [200, 409]
    _restart(project)
    assert photo(api, run)["decisionRevision"] == 3
    assert not passed(api, run)   # either way both good opinions are the manager's: the reject counts


# R6-24: fixed by the widened stop of the model's pass (ruling 2) at this head; the strict mark is removed and the test stands as written.
@pytest.mark.parametrize("share,first", [(0, "NG"), (100, "NG"), (100, "OK")])
def test_same_watch_repeated_pixels(watching, share, first):
    api, base, _, start, drop, copies = watching
    allow_exception(api, base)
    percent(api, base, share)
    run = start()
    drop("a.png", 200)
    until(lambda: copies() == {"합격": ["a.png"]}, 30)
    decide(api, run, api.get(run).json(), 1, first, 0, override=True, visibleMs=700).raise_for_status()
    # Adjusted: a reject is in 불합격; a pass that waits for its second person is in 재검.
    until(lambda: copies() == {"불합격" if first == "NG" else "재검": ["a.png"]}, 30)
    assert not passed(api, run)
    drop("b.png", 200, "second encoding")
    until(lambda: sum(map(len, copies().values())) == 2, 30)
    check(not passed(api, run) and not copies().get("합격"), (passed(api, run), copies()))


# R6-25: fixed by C5 (the last check and the publication are one step); the strict mark is removed. The decision arrives
# while the bytes are written: the name is given inside that one step, where no decision can be saved.
def test_watch_does_not_offer_even_a_transient_pass(watching, monkeypatch):
    import os

    api, base, _, start, drop, copies = watching
    allow_exception(api, base)
    percent(api, base, 100)
    run = start()
    write, rename = inspection.copy_file, os.replace
    saved, observed = [], []

    def decide_during_copy(*args):
        write(*args)
        if not saved:
            saved.append(decide(api, run, api.get(run).json(), 1, "OK", 0, override=True, visibleMs=700).status_code)

    def publish(src, dst, *args, **kwargs):
        result = rename(src, dst, *args, **kwargs)
        if saved and str(dst).endswith("-a.png"):
            observed.extend(copies().get("합격", []))
        return result

    monkeypatch.setattr(inspection, "copy_file", decide_during_copy)
    monkeypatch.setattr(os, "replace", publish)
    drop("a.png", 200)
    until(lambda: copies() == {"재검": ["a.png"]}, 30)
    assert saved == [200] and not passed(api, run)
    check(not observed, observed)


# R6-26: fixed by C5 (the setting is read after the records) at this head; the strict mark is removed and the test stands as written.
def test_read_across_raise_and_decision(reviewers, monkeypatch):
    from threading import Event

    api, other, base, _ = reviewers
    run = later(api, base)
    summary = terminal(api, run)
    entered, release = Event(), Event()
    real = inspection.status

    def pause(*args, **kwargs):
        if "tell_waiting" in kwargs and not entered.is_set():   # a person's request (the server's own readings do not say it)
            entered.set()
            assert release.wait(45)
        return real(*args, **kwargs)

    monkeypatch.setattr(inspection, "status", pause)
    with ThreadPoolExecutor(max_workers=1) as pool:
        read = pool.submit(other.get, run)
        try:
            assert entered.wait(30)
            percent(api, base, 100)
            decide(api, run, summary, 1, "OK", 0, visibleMs=700).raise_for_status()
        finally:
            release.set()
        seen = read.result(timeout=30).raise_for_status().json()
    assert not summary["counts"].get("OK") and not passed(api, run)
    check(not seen["counts"].get("OK"), seen["counts"])


# R6-27: closed by G7: while an account holds the second check, the first person's verdict, name and opinion are hidden
# from it whatever its role; the strict mark is removed and the test stands as written. The current verdict of the
# photo (불합격) is told to everybody (ruling of 2026-12-23).
def test_blind_assignee_with_management_access(reviewers):
    api, other, base, _ = reviewers
    percent(api, base, 100)
    run = later(api, base)
    decide(other, run, terminal(other, run), 1, "NG", 0).raise_for_status()
    item, = api.get(base + "/review?kind=second").raise_for_status().json()["items"]
    assert item["blind"] and "decision" not in item
    api.post(base + "/review/actions", json=dict(action="claim", item=item["id"])).raise_for_status()
    # Adjusted by the worker (ruling of 08:14: a reject is everybody's verdict at once): the photo reads as a reject, and
    # neither the photo nor the record says whose decision it is.
    row, record = photo(api, run), ledger(api, base)[run_id(run) + "-1"]
    assert (row["decision"], record["verdict"]) == ("NG", "불합격")
    values = row["reviewer"], row["reviewedAt"], record["humanVerdict"], record["overrideHistory"]
    check(values == (None, None, None, [{"revision": 1}]), values)


def test_truncated_history_and_legacy_index_upgrade(reviewers):
    api, _, base, project = reviewers
    run, _ = first_pass(api, base)
    with store.transaction(project) as state:
        state["accessHistory"] = [dict(event="assign", at="2099-12-30T00:00:00+00:00")] * access.HISTORY_LIMIT
    with closing(sqlite3.connect(receipt(project, run))) as db, db:
        db.execute("drop index decided_photo_ids")
    _restart(project, upgrade=True)
    # C3 (adjusted by the worker): the history is not read; with the check off one person's pass is final.
    assert passed(api, run) == 1
    assert ledger(api, base)[run_id(run) + "-1"]["verdict"] == "합격"
    repeat = later(api, base)
    assert not passed(api, repeat)
    answer = infer(api, base)("new")
    assert answer["verdict"] == "재검"


def test_undo_anothers_action_and_undo_again(reviewers, line):
    api, other, base, project = reviewers
    url, _ = line
    first, summary = first_pass(api, base)
    undo(other, first, summary, 1).raise_for_status()
    _restart(project)
    assert not passed(api, first)
    undo(other, first, summary, 2).raise_for_status()
    _restart(project)
    # C2 (adjusted by the worker): an undo never brings a pass back; the first waits for a person.
    assert not passed(api, first) and photo(api, first)["decision"] is None
    api.put(url, json=dict(revision=0, verdict="NG")).raise_for_status()
    result = other.put(url, json=dict(revision=1, verdict=None)).raise_for_status().json()
    assert result["verdict"] == "재검"
    _restart(project)
    result = other.put(url, json=dict(revision=2, verdict=None)).raise_for_status().json()
    assert result["verdict"] == "불합격"


def _under_both_first_votes(reviewers):
    """What an inspector who can decide second gets under two opposite first votes: the queue, the order of the rows
    and the photo they took. Every other statement about the two votes is asserted on the way."""
    api, other, base, _ = reviewers
    percent(api, base, 100)
    run = upload(api, base, ["a.png", "b.png"])
    summary = terminal(api, run)
    views, order = [], [r["id"] for r in other.get(run + "/rows?order=defect").raise_for_status().json()["items"]]
    for revision, pair in enumerate([("OK", "NG"), ("NG", "OK")]):
        for pid, verdict in enumerate(pair, 1):
            decide(api, run, summary, pid, verdict, revision, override=True, visibleMs=700).raise_for_status()
        # A photo that waits is an ordinary re-check for an inspector (ruling of 2026-12-23). One that a person rejected
        # reads as a reject at once and is listed for a second look, without who gave it.
        asked, = other.get(base + "/review?kind=second").raise_for_status().json()["items"]
        assert asked["photoId"] == str(pair.index("NG") + 1) and asked["blind"] and asked["confirmsReject"], asked
        assert not {"decision", "firstReviewer", "at"} & set(asked), asked
        queue = other.get(base + "/review?kind=inspection").raise_for_status().json()["items"]
        assert [item["photoId"] for item in queue] == [str(pair.index("OK") + 1)]
        assert all(not item.get("blind") and not item.get("decision") and not item.get("secondCheck") for item in queue)
        other.post(base + "/review/actions", json=dict(item=queue[0]["id"], action="claim")).raise_for_status()
        assert other.get(base + "/review?claimedOnly=true").status_code == 403
        visible = other.get(base + "/review?kind=inspection").raise_for_status().json()["items"]
        claimed = [r for r in visible if r.get("claimedBy")]
        assert len(claimed) == 1 and not claimed[0].get("decision")
        rows = other.get(run + "/rows?order=defect").raise_for_status().json()["items"]
        # The verdict of now is told to everybody (a reject at once), never who said it.
        assert {r["id"]: r.get("decision") for r in rows} == {pid: "NG" if v == "NG" else None for pid, v in enumerate(pair, 1)}
        # A pass on a photo nobody had decided does not move its number (R195). One after a reject ends what they knew.
        number = {pid: revision + 1 if v == "NG" or revision else 0 for pid, v in enumerate(pair, 1)}
        assert all(not r.get("reviewer") for r in rows) and {r["id"]: r["decisionRevision"] for r in rows} == number, rows
        assert all(not r.get("humanVerdict") and all(not e.get("decision") for e in r["overrideHistory"])
                   for r in ledger(other, base).values() if r.get("runId") == run_id(run))
        views.append(([r["photoId"] for r in queue], [r["id"] for r in rows], claimed[0]["photoId"]))
        other.post(base + "/review/actions", json=dict(item=queue[0]["id"], action="release")).raise_for_status()
        assert views[-1][1] == order   # no place tells what was said
    return views


def test_queue_claims_and_history_tell_nothing_said_under_both_first_votes(reviewers):
    assert len(_under_both_first_votes(reviewers)) == 2


def _read_by(api, base, run, pid):
    """Everything an inspector reads of one photo: its place in the queue and among the rows, its row and its record. Left
    out: the number of the photo, which everybody is told because an answer has to name it, and the addresses."""
    def shown(found):
        return [{key: value for key, value in one.items() if key not in ("decisionRevision", "revision") and not key.lower().endswith("url")}
                for one in found]
    get = lambda path: api.get(path).raise_for_status().json()["items"]  # noqa: E731
    place = lambda path, key, value: [r.get(key) for r in get(path)].index(value)  # noqa: E731
    return dict(places=[place(run + "/rows?order=defect", "id", pid), place(run + "/photos", "id", pid)] + (
                    [place(base + "/review", "photoId", str(pid))] if any(r.get("photoId") == str(pid) for r in get(base + "/review")) else []),
                queue=shown(r for r in get(base + "/review") if r.get("photoId") == str(pid)),
                rows=shown(r for path in ("/rows?order=defect", "/photos") for r in get(run + path) if r["id"] == pid),
                record=shown(r for r in get(base + "/decisions") if r["decisionId"] == f"{run_id(run)}-{pid}"))


# Part B (C4) as decided (2026-12-23): a reject is told to everybody at once, so the two lists differ by it and are not
# asked to be equal. What says nothing is the pass that waits (the next test).
def test_queue_order_claims_and_history_under_both_first_votes(reviewers):
    views = _under_both_first_votes(reviewers)
    assert [(queue, claimed) for queue, _, claimed in views] == [(["1"], "1"), (["2"], "2")]   # the pass, never the reject
    assert all(sorted(order) == [1, 2] for _, order, _ in views)   # the same as before anybody voted (above)


def test_a_pass_that_waits_reads_like_a_photo_nobody_has_decided(reviewers):
    """P7, R302. The other photo is rejected, which is told at once. The project holds no other inspection: a picture that
    waits elsewhere has a reason of its own before anybody decides it here."""
    api, other, base, _ = reviewers
    percent(api, base, 100)
    run = upload(api, base, ["c.png", "d.png"])
    summary = terminal(api, run)
    before = [_read_by(other, base, run, pid) for pid in (1, 2)]
    assert all(all(said.values()) for said in before)
    decide(api, run, summary, 1, "OK", 0, visibleMs=700).raise_for_status()
    assert [_read_by(other, base, run, pid) for pid in (1, 2)] == before   # the places too
    decide(api, run, summary, 2, "NG", 0).raise_for_status()
    waits, rejected = (_read_by(other, base, run, pid) for pid in (1, 2))
    assert {**waits, "places": None} == {**before[0], "places": None} and waits["places"][:2] == before[0]["places"][:2]
    assert rejected != before[1] and {row["decision"] for row in rejected["rows"]} == {"NG"}


# R6-28: its scenario is removed by C3 and C1. Kept (adjusted by the worker, listed in the report), asserting the
# new safe outcome: the history limit changes nothing, the first (check off)
# stays a pass, and no later inspection is one.
def test_history_limit_reaches_existing_repeats(reviewers):
    api, _, base, project = reviewers
    first, _, copies = three_runs(api, base)
    now = datetime.now().astimezone().isoformat()
    with store.transaction(project) as state:
        state["accessHistory"] = [dict(event="assign", at=now)] * (access.HISTORY_LIMIT - 1)
    assert passed(api, first)
    percent(api, base, 0)
    _restart(project)
    assert passed(api, first) == 1
    counts = [passed(api, repeat) for repeat in copies]
    check(not any(counts), counts)


# R6-29: the emptied entries are no longer sent (the history is empty for a person who can still decide second), so the
# strict mark is removed. The number of stored answers is still sent, because the answer has to name it: that something
# was stored can be read from it (limit, listed in the report).
def test_line_revision_before_second_opinion(reviewers, line):
    api, other, base, _ = reviewers
    url, _ = line
    percent(api, base, 100)
    api.put(url, json=dict(revision=0, verdict="NG")).raise_for_status()
    api.put(url, json=dict(revision=1, verdict="OK", **STATED)).raise_for_status()
    entry = ledger(other, base)["line-pass"]
    assert entry["verdict"] == "재검" and not entry.get("humanVerdict")
    queue = other.get(base + "/review?kind=line").raise_for_status().json()["items"]
    row, = [r for r in queue if r["id"] == "line/line-pass"]
    history = entry["overrideHistory"]
    # A positive revision and an entirely stripped history identify a line pass: only passes wait.
    check(not (row.get("revision", 0) and history and all(set(e) == {"revision"} for e in history)),
          (row.get("revision"), history))


def test_watch_pending_after_restart_and_second_disagreement(watching, monkeypatch):
    api, base, project, start, drop, copies = watching
    api.put(base + "/review/settings", json=dict(secondCheckPercent=100, secondCheckBlind=False)).raise_for_status()
    stand_in(monkeypatch, held_pass)
    with monkeypatch.context() as pause:
        pause.setattr(inspection, "copy_watch_results", lambda *a, **kw: None)
        run = start()
        drop("a.png", 200)
        until(lambda: api.get(run).json()["processed"] == 1, 30)
        with monkeypatch.context() as person:
            person.setattr(inspection, "actor", lambda request: "첫 검토자")
            decide(api, run, api.get(run).json(), 1, "OK", 0, visibleMs=700).raise_for_status()
        _restart(project)
        assert not passed(api, run)
    until(lambda: copies() == {"재검": ["a.png"]}, 30)
    item, = api.get(base + "/review?kind=second").raise_for_status().json()["items"]
    for action in ("claim", "disagree"):
        api.post(base + "/review/actions", json=dict(item=item["id"], action=action)).raise_for_status()
    _restart(project)
    assert not passed(api, run) and copies() == {"재검": ["a.png"]}


# R6-17 (line): its scenario is removed by C1. Kept (adjusted by the worker, listed in the report), asserting the
# new safe outcome: the line's first answer is the record's own verdict, never the
# agreed pass of the inspection.
def test_line_initial_answer_on_new_pending_revision(reviewers, monkeypatch):
    from backend.api.v2 import line_inference

    api, other, base, project = reviewers
    percent(api, base, 100)
    run, summary = first_pass(api, base)
    vote(other, base, run, "OK")
    send = infer(api, base)
    record, committed = line_inference.record_line, []

    def new_vote(*args, **kwargs):
        record(*args, **kwargs)
        item = args[1]
        assert item["verdict"] != "합격" and not item.get("carriedDecision")
        committed.append(item["decisionId"])
        decide(api, run, summary, 1, "OK", 1, override=True, visibleMs=700).raise_for_status()

    with monkeypatch.context() as patch:
        patch.setattr(line_inference, "record_line", new_vote)
        answer = send("repeat", name="part.png")
    assert len(committed) == 1 and not passed(api, run)
    pair = answer["verdict"], ledger(api, base)[committed[0]]["verdict"]
    check("합격" not in pair, pair)


@finding("Part B (C4): R6-30 비율을 올리면 원본은 가려지지만 먼저 만든 반복 검사에서 첫 불합격이 보입니다")
def test_repeat_of_newly_drawn_reject(reviewers):
    api, other, base, project = reviewers
    original = later(api, base)
    decide(api, original, terminal(api, original), 1, "NG", 0).raise_for_status()
    copy = later(api, base)
    assert photo(api, copy)["decisionSourceRun"] == run_id(original)
    percent(api, base, 100)
    _restart(project, upgrade=True)
    seen_by_the_second(other, original, "NG")
    row = photo(other, copy)
    check(row.get("decision") != "NG" and (row.get("previousDecision") or {}).get("decision") != "NG",
          (row.get("decision"), row.get("decisionSourceRun"), row.get("previousDecision")))


# R6-6: fixed by C3 (consent: the second verdict equals the first) at this head; the strict mark is removed and the test stands as written.
def test_folder_agreement_with_contradictory_second_vote(reviewers):
    api, other, base, project = reviewers
    percent(api, base, 100)
    run, _ = first_pass(api, base)
    key = vote(other, base, run, "OK")
    with store.transaction(project) as state:
        agreement = state["reviewResults"][key]
        assert agreement["verdict"] == "OK" and agreement["action"] == "agree"
        agreement["verdict"] = "NG"
    _restart(project, upgrade=True)
    check(not passed(api, run), photo(api, run).get("secondCheck"))


# C3 removes the scenario (no history of rates is read). Kept (adjusted by the worker, listed in the report): a
# restored history changes nothing while the check is off, and turning it on stops the pass.
def test_restored_access_history_same_endpoints(reviewers):
    from backend.tests.test_verdict_enumeration import _copy, _put_back

    api, _, base, project = reviewers
    run, _ = first_pass(api, base)
    percent(api, base, 100)
    percent(api, base, 0)
    with store.transaction(project) as state:
        access.audit(state, SimpleNamespace(state=SimpleNamespace()), "assign")
    catalog = store.v2_dir(project) / "catalog.sqlite"
    with closing(_copy(catalog)) as backup:
        with store.transaction(project) as state:
            for entry in state["accessHistory"]:
                if entry["event"] == access.PERCENT_EVENT:
                    entry.update(previous=0, current=0)
        assert passed(api, run)
        _put_back(backup, catalog)
    assert passed(api, run) == 1
    _restart(project)
    assert passed(api, run) == 1
    percent(api, base, 100)
    check(not passed(api, run), passed(api, run))
