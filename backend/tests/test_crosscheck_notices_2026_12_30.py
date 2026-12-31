"""Independent reading of the repairs of 2026-12-30: one notice at a time (R661), the renewal of a session (R664) and the
order in which an input is confirmed (R672, R688). Report: docs/rebuild/crosscheck-notices-2026-12-30.md."""
from __future__ import annotations

import contextlib
import json
import os
import sqlite3
import threading
import time
from collections import Counter
from contextlib import closing
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from backend.api.v2 import carried, classification_gate, decision_records, drift_gate, drift_watch, inspection, pass_stops, photo_history, project_removal, store
from backend.api.v2.errors import ApiV2Error
from backend.engine.getitune_runtime import Classifier
from backend.tests import (
    drift_seed, test_assistant_reads_change_nothing_2026_12_22 as reads,
    test_crosscheck_held_2026_12_28 as reader, test_crosscheck_merge_proof_2026_12_29 as proof, test_edge_labels_2026_12_27 as edges,
    test_unreadable_action_2026_12_25 as unread,
)
from backend.tests import test_one_verdict_at_every_exit as exits
from backend.tests.assistant_every_tool import BASE, call_every
from backend.tests.test_api_v2 import create
from backend.tests.test_crosscheck_verdict import (  # noqa: F401  (autouse fixture)
    decide, goodbad, stored_evaluation_pass, terminal, upload,
)
from backend.tests.test_crosscheck_verdict_second_2026_12_19 import reviewers  # noqa: F401  (fixture)
from backend.tests.test_earlier_good_name_by_a_photo_2026_12_26 import MODEL, OLD, site  # noqa: F401  (fixture)
from backend.tests.test_edge_labels_2026_12_27 import confirmed_line  # noqa: F401  (fixture)
from backend.tests.test_line_prerequisites_2026_12_22 import infer, line_key
from backend.tests.test_record_recovery_2026_12_23 import spoil
from backend.tests.test_restored_passes_2026_12_24 import (  # noqa: F401  (fixtures)
    backed_up, case as restorable, drain, passed_by_a_person, restored,
)
from backend.tests.test_secondcheck_undo_2026_12_24 import UNMATCHED, Unread, set_action
from backend.tests.test_team_assistant import session  # noqa: F401  (fixture)
from backend.tests.test_team_server import ORIGIN, login, team  # noqa: F401  (fixture)
from backend.tests.test_unreadable_action_2026_12_25 import another_process, first_read, started_again
from backend.tests.test_waiting_pass_outputs_2026_12_22 import Receiver, percent

try:  # not every copy of the tree holds this file; where it is absent its one case below is skipped
    from backend.tests import test_crosscheck_assistant_merge_2026_12_29 as merged
except ImportError:
    merged = None

PASS, REVIEW = exits.PASS, exits.REVIEW


class Finding(Exception):
    """What the product did instead. Nothing else may make a case an expected failure."""


def told(case):
    return [n for n in case.receiver.sent if n.get("decisionId") == case.id]


# ------------------------------------------------------------------ A. one notice at a time

def test_a_mark_without_work_does_not_keep_the_recheck(reviewers, monkeypatch):  # noqa: F811
    """The thread that compares could not start when a page named the photo. A later start, for another project, succeeds."""
    case = Unread(reviewers, monkeypatch).made("newest", "off")
    assert carried.idle(30)

    class NoThread:
        def __init__(self, **facts):
            pass

        def is_alive(self):
            return False

        def start(self):
            raise RuntimeError("can't start new thread")

    with monkeypatch.context() as patch:
        patch.setattr(carried, "_worker", None)
        patch.setattr(carried, "threading", SimpleNamespace(**{**vars(threading), "Thread": NoThread}))
        with inspection.connection(case.root) as db:
            assert photo_history.unreadable(db, [1]) == {1}
    _, _, other = goodbad(case.api.app.state.core, case.api, "다른 프로젝트")
    carried._later(other, False)
    assert carried.idle(30)
    exits.notice(case)
    for _ in range(5):
        assert carried.idle(30)
        case.receiver.deliver(due=True)
    waited = [n["verdict"] for n in told(case)]
    # The control: only the mark was in the way.
    carried._later(case.project, False)
    assert carried.idle(30)
    case.receiver.deliver(due=True)
    if [n["verdict"] for n in told(case)][-1:] != [REVIEW]:
        pytest.fail("something else than the mark was in the way")
    if waited != [REVIEW]:
        raise Finding(waited)


@pytest.mark.parametrize("release", ["shipped", "opened_release"])
@pytest.mark.parametrize("compared", ["not yet", "not yet, notice not deferred", "failed"])
def test_an_inspection_deleted_before_its_comparison_tells_no_pass(reviewers, monkeypatch, compared, release, request):  # noqa: F811
    """``not deferred``: the notice leaves as it did before the repair of R661. ``failed``: the re-check was told before."""
    if release == "opened_release":
        request.getfixturevalue(release)
    case = Unread(reviewers, monkeypatch).made("newest", "off")
    case.api.post(case.run + "/archive").raise_for_status()
    if compared == "failed":
        def fails(*given):
            raise ValueError("cannot write this inspection")

        with monkeypatch.context() as patch:
            patch.setattr(carried, "_as_it_reads", fails)
            exits.notice(case)
            if not carried.idle(30):
                pytest.fail("the comparison did not end")
        case.receiver.deliver(due=True)
        if [n["verdict"] for n in told(case)] != [REVIEW]:
            pytest.fail("the re-check was not told first")
        case.api.delete(case.run).raise_for_status()
    else:
        if compared != "not yet":
            monkeypatch.setattr(carried, "comparing_action", lambda *given: False)
        with first_read(monkeypatch):   # the comparison waits for the lock that the deletion holds
            exits.notice(case)
            case.api.delete(case.run).raise_for_status()
    for _ in range(3):
        case.receiver.deliver(due=True)
    said = [(n["verdict"], n["noticeRevision"]) for n in told(case)]
    if PASS in [verdict for verdict, _ in said]:
        raise Finding(compared, said)
    assert [(n["verdict"], n["reasons"]) for n in told(case)] == [(REVIEW, ["changed_evidence", UNMATCHED])]
    assert not case.receiver.queued()
    assert exits.day_count(case) == REVIEW
    rows = case.api.get(case.base + "/decisions").raise_for_status().json()["items"]
    assert [row["verdict"] for row in rows if row["decisionId"] == case.id] == [REVIEW]
    assert not case.api.get(case.base + "/review").raise_for_status().json()["items"]


def test_a_file_in_use_does_not_keep_the_recheck(reviewers, monkeypatch):  # noqa: F811
    """The loops of the service run as shipped while somebody else writes in the file of the inspection for a minute."""
    case = Unread(reviewers, monkeypatch).made("newest", "off")
    assert carried.idle(30)
    core = case.api.app.state.core
    with closing(sqlite3.connect(case.root / "run.sqlite", isolation_level=None)) as holder:
        holder.execute("begin immediate")
        decision_records.announce(case.receiver.directory, case.id)
        begun = time.monotonic()
        carried.follow_up(core)
        decision_records.dispatch(core)
        try:
            while not told(case) and time.monotonic() - begun < 60:
                time.sleep(.1)
            took = time.monotonic() - begun
        finally:
            holder.execute("rollback")
            core.state.inspection_shutdown.set()
            for thread in core.state.inspection_threads:
                thread.join(30)
    print("SECONDS UNTIL THE RECHECK", round(took, 1), [n["verdict"] for n in told(case)])
    assert [n["verdict"] for n in told(case)][:1] == [REVIEW] and took < 60


@pytest.mark.parametrize("release", ["shipped", "opened"])
def test_after_a_failed_comparison_the_next_word_has_a_higher_number(reviewers, monkeypatch, request, release):  # noqa: F811
    if release == "opened":
        request.getfixturevalue("opened_release")
    case = Unread(reviewers, monkeypatch).made("newest", "off")

    def fails(*given):
        raise ValueError("cannot write this inspection")

    with monkeypatch.context() as patch:
        patch.setattr(carried, "_as_it_reads", fails)
        exits.notice(case)
        assert carried.idle(30)
        case.receiver.deliver(due=True)
    another_process(case)
    assert started_again(case)
    for _ in range(3):
        case.receiver.deliver(due=True)
    said = told(case)
    assert {n["verdict"] for n in said} == {REVIEW} and not case.receiver.queued()
    numbers = [n["noticeRevision"] for n in said]
    assert numbers == sorted(set(numbers)) and said[-1]["reasons"] == ["changed_evidence", UNMATCHED], said


def test_a_stop_of_the_server_while_the_notice_waits_loses_nothing(reviewers, monkeypatch):  # noqa: F811
    case = Unread(reviewers, monkeypatch).made("newest", "off")
    assert carried.idle(30)
    with carried._work, monkeypatch.context() as patch:
        def named(key, run, pids):   # the server stops before the background gets to it
            carried._named.setdefault(key, {}).setdefault(run, set()).update(pids)
        # A real pending comparison has a task as well as a name. A bare name is the separate W2 case.
        patch.setattr(carried, "_tasks", carried.deque([(case.project, False)]))
        patch.setattr(carried, "_name", named)
        patch.setattr(carried, "_worker", threading.current_thread())
        exits.notice(case)
        assert not told(case) and case.receiver.queued() and (case.root / carried.OWED).exists()
    another_process(case)
    assert started_again(case)
    for _ in range(3):
        case.receiver.deliver(due=True)
    assert [(n["verdict"], n["reasons"]) for n in told(case)] == [(REVIEW, ["changed_evidence", UNMATCHED])]
    assert not case.receiver.queued()


# ------------------------------------------------------------------ B. the renewal of a session

def _row(accounts):
    with accounts._db() as db:
        return tuple(db.execute("select last_seen,expires,absolute_expires from sessions order by rowid desc limit 1").fetchone())


def test_no_run_renews_a_session_past_its_absolute_limit(session, monkeypatch):  # noqa: F811
    app, client = session
    accounts, pid = app.state.accounts, create(client, "조회")
    _, _, limit = _row(accounts)
    with accounts._db() as db:   # a person who worked all day
        db.execute("update sessions set expires=absolute_expires")
    clock = [limit - 10]
    monkeypatch.setattr(accounts, "now", lambda: clock[0])
    call_every(session, pid, [])
    assert _row(accounts) == (limit - 10, limit, limit)
    clock[0] = limit + 1
    assert client.post(BASE + "/runs", json=dict(message="조회", project=pid, handles=[])).status_code == 401
    assert _row(accounts) == (limit - 10, limit, limit)


@pytest.mark.parametrize("back,status", [(200, 405), (400, 401)])
def test_a_clock_set_back_renews_nothing(session, monkeypatch, back, status):  # noqa: F811
    app, client = session
    accounts = app.state.accounts
    before = _row(accounts)
    monkeypatch.setattr(accounts, "now", lambda: before[0] - back)
    assert client.patch("/api/session/none", json={}).status_code == status   # 405: signed in, and no such route
    assert _row(accounts) == before


def test_a_disabled_member_starts_and_renews_nothing(session):  # noqa: F811
    app, client = session
    accounts = app.state.accounts
    client.headers.update(login(client, "member"))
    member = next(user for user in accounts.users() if user["username"] == "member")
    admin = next(user for user in accounts.users() if user["username"] == "admin")
    accounts.set_disabled(member["id"], True, admin["id"])
    assert client.post(BASE + "/runs", json=dict(message="조회", handles=[])).status_code == 401


# ------------------------------------------------------------------ C. the order in which an input is confirmed

@pytest.fixture
def unconfirmed(site, monkeypatch, opened_release, line_passes, real_watch):  # noqa: F811
    """The line of the shared fixture ``confirmed_line`` under the shipped watch, with its loop: nobody confirmed a window."""
    place = site(OLD)
    place.train()
    with store.transaction(place.project) as state:
        state[drift_watch.REFERENCE] = drift_seed.baseline(MODEL)
    monkeypatch.setattr(Classifier, "predict", lambda *_: (OLD, .99))
    return SimpleNamespace(place=place, key=line_key(place.api, place.base, "검사"), receiver=Receiver(monkeypatch, place.project))


def ask(it, request):
    return infer(it.place.api, it.place.base, it.key, it.place.picture(), request=request).raise_for_status().json()


def test_the_first_photos_of_a_line_pass_nowhere_before_a_window(unconfirmed):
    answers = [ask(unconfirmed, f"r{i}") for i in range(3)]
    print("FIRST PHOTOS", answers[0]["reasons"], answers[0]["reasonDetails"])
    assert {a["verdict"] for a in answers} == {REVIEW}
    unconfirmed.receiver.deliver(due=True)
    assert PASS not in [n.get("verdict") for n in unconfirmed.receiver.sent]


def test_a_confirmation_lost_while_a_photo_is_scored_holds_it(unconfirmed, monkeypatch):
    place, stream = unconfirmed.place, drift_watch.LINE + unconfirmed.key["id"]
    monkeypatch.setattr(drift_watch, "tick", lambda *args, **kwargs: None)
    drift_seed.confirm_inputs(store.metadata(place.project)[0], MODEL, stream)
    assert ask(unconfirmed, "open")["verdict"] == PASS

    def lost(*_):
        with closing(sqlite3.connect(store.v2_dir(place.project) / drift_gate.FILE)) as db, db:
            db.execute("update look set failed=1")
        return OLD, .99

    monkeypatch.setattr(Classifier, "predict", lost)
    answer = ask(unconfirmed, "closed")
    assert (answer["verdict"], answer["reasons"]) == (REVIEW, [drift_watch.FAILED])


# ------------------------------------------------------------------ C and E. do the changed cases still fail on the fault?

@pytest.mark.parametrize("ask_again", [
    lambda given, patch, folders: reader.test_f4_unlearned_defect_label_does_not_hold_line_resend_or_pass_copies(given, patch, folders),
    lambda given, patch, folders: edges.test_unlearned_label_holds_pass(given, patch),
    pytest.param(lambda given, patch, folders: merged.test_last_new_defect_photo(given, "patch_photo"),
                 marks=pytest.mark.skipif(merged is None, reason="the file of that case is not in this copy of the tree")),
    lambda given, patch, folders: proof.test_a_key_that_was_refused_stays_refused_after_the_label_is_gone(given),
], ids=["F4", "edge labels", "last photo", "refused key"])
def test_a_changed_case_fails_when_a_new_defect_label_holds_nothing(confirmed_line, monkeypatch, tmp_path_factory, ask_again):  # noqa: F811
    """The fault these cases were written for, put back: a label the model never learned stops no pass."""
    monkeypatch.setattr(classification_gate, "unlearned_defect", lambda *args, **more: False)
    with pytest.raises(AssertionError) as failed:
        ask_again(confirmed_line, monkeypatch, tmp_path_factory)
    print("FAILS WITH", str(failed.value)[:300])


@pytest.mark.parametrize("case,always", [("test_delivery_first_tells_the_whole_recheck_once", False),
                                         ("test_the_original_notice_survives_a_failed_comparison", True)])
def test_the_new_cases_of_the_notice_fail_without_their_rule(reviewers, monkeypatch, case, always):  # noqa: F811
    monkeypatch.setattr(carried, "comparing_action", lambda *given: always)
    with pytest.raises(AssertionError):
        getattr(unread, case)(reviewers, monkeypatch)


def test_the_new_case_of_the_session_fails_without_a_renewal(session, monkeypatch):  # noqa: F811
    accounts = session[0].state.accounts
    clock = [accounts.now()]
    monkeypatch.setattr(accounts, "now", lambda: clock[0])
    monkeypatch.setattr(accounts, "touch", lambda *args, **more: None)
    with pytest.raises(AssertionError):
        reads.test_starting_a_read_renews_only_the_session_after_a_minute(clock, session)


# ------------------------------------------------------------------ D. second reading: deletion, refusal, the five seconds

def damaged(case):
    set_action(case.project, case.run, 1, 1, "{")


def later_notices(case):
    """Everything that is still to come, with the comparison at rest between the rounds."""
    for _ in range(4):
        assert carried.idle(30)
        case.receiver.deliver(due=True)
    return [(n["verdict"], n["noticeRevision"]) for n in told(case)]


@pytest.mark.parametrize("looked", ["no page", "the page of the deletion"])
@pytest.mark.parametrize("before", ["queued", "received"])
def test_an_inspection_deleted_before_anybody_met_the_photo_leaves_no_pass(reviewers, monkeypatch, before, looked):  # noqa: F811
    """No exit read the photo, so no name waits for the comparison. The deletion is the last chance to read its history."""
    case = exits.Case(reviewers, monkeypatch).by_person()
    if before == "received" and exits.notice(case) != PASS:
        pytest.fail("the pass was not told first")
    assert carried.idle(30)
    damaged(case)
    case.api.post(case.run + "/archive").raise_for_status()
    params = {}
    if looked != "no page":
        params = dict(expectedReviewCount=case.api.get(case.run).raise_for_status().json()["reviewCount"])
    answer = case.api.delete(case.run, params=params)
    print("DELETED", before, looked, params, answer.status_code)
    answer.raise_for_status()
    said = later_notices(case)
    rows = case.api.get(case.base + "/decisions").raise_for_status().json()["items"]
    ledger = [row["verdict"] for row in rows if row["decisionId"] == case.id]
    counted = exits.day_count(case)
    print("LEFT", said, ledger, counted)
    if said[-1:] and said[-1][0] == PASS or ledger != [REVIEW] or counted != REVIEW:
        raise Finding(before, looked, said, ledger, counted)
    assert [verdict for verdict, _ in said][-1:] == [REVIEW]


@pytest.mark.parametrize("limit", [100, 0])
@pytest.mark.parametrize("stop", [False, True])
def test_a_refused_project_deletion_leaves_one_last_word(reviewers, monkeypatch, limit, stop):  # noqa: F811
    """``limit`` 0: the way of an inspection with more than a hundred such photos. Refused, compared later, told once."""
    monkeypatch.setattr(carried, "REMOVAL_COMPARE_LIMIT", limit)
    case = exits.Case(reviewers, monkeypatch).by_person()
    assert exits.notice(case) == PASS
    damaged(case)
    with first_read(monkeypatch):
        with inspection.connection(case.root) as db:
            assert photo_history.unreadable(db, [1]) == {1}
        case.receiver.status = 503
        assert case.api.delete(case.base).status_code == 409
        case.receiver.status = 204
    if stop:
        another_process(case)
        started_again(case)
    said = later_notices(case)
    words = {(n["verdict"], tuple(n["reasons"])) for n in told(case)[1:]}
    print("REFUSED THEN TOLD", limit, stop, said, words)
    assert words == {(REVIEW, ("changed_evidence", UNMATCHED))} and not case.receiver.queued()
    assert exits.day_count(case) == REVIEW
    case.api.delete(case.base).raise_for_status()


@pytest.mark.parametrize("limit", [100, 0])
def test_an_inspection_deleted_after_a_restart_is_settled(reviewers, monkeypatch, limit):  # noqa: F811
    """Only the file beside the inspection still names the photo."""
    monkeypatch.setattr(carried, "REMOVAL_COMPARE_LIMIT", limit)
    case = exits.Case(reviewers, monkeypatch).by_person()
    assert exits.notice(case) == PASS
    damaged(case)
    case.api.post(case.run + "/archive").raise_for_status()

    def fails(*given):
        raise ValueError("cannot write this inspection")

    with monkeypatch.context() as patch:
        patch.setattr(carried, "_as_it_reads", fails)
        with inspection.connection(case.root) as db:
            photo_history.unreadable(db, [1])
        assert carried.idle(30)
    another_process(case)
    assert (case.root / carried.OWED).exists() and not carried._found
    case.api.delete(case.run).raise_for_status()
    said = later_notices(case)
    assert [verdict for verdict, _ in said] == [PASS, REVIEW] and said[1][1] > said[0][1]
    assert exits.day_count(case) == REVIEW and not case.receiver.queued()


def test_a_project_with_a_photo_nobody_met_is_deleted_at_the_first_approval(reviewers, monkeypatch):  # noqa: F811
    """The receiver answers. Only the comparison has not come yet."""
    case = exits.Case(reviewers, monkeypatch).by_person()
    assert exits.notice(case) == PASS
    assert carried.idle(30)
    damaged(case)
    first = case.api.delete(case.base)
    print("FIRST", first.status_code, first.text[:400], [n["verdict"] for n in told(case)])
    if first.status_code == 409:
        assert carried.idle(30)
        second = case.api.delete(case.base)
        print("SECOND", second.status_code, [n["verdict"] for n in told(case)])
        assert second.status_code == 200 and [n["verdict"] for n in told(case)][-1] == REVIEW
        raise Finding(first.json()["message"])
    first.raise_for_status()
    assert [n["verdict"] for n in told(case)] == [PASS, REVIEW]


def test_the_number_of_undelivered_corrections_stays_with_the_deletion(reviewers, monkeypatch):  # noqa: F811
    case = exits.Case(reviewers, monkeypatch).by_person()
    assert exits.notice(case) == PASS
    case.receiver.status = 503
    decide(case.api, case.run, case.summary, 1, "NG", 1, override=True).raise_for_status()
    refused = case.api.delete(case.base)
    assert (refused.status_code, refused.json()["code"], refused.json()["details"]) == (409, "corrections_pending", dict(count=1))
    case.api.put(case.base + "/decision-webhook", json=dict(url=None)).raise_for_status()
    answer = case.api.delete(case.base).raise_for_status().json()
    assert answer["removed"]["undeliveredCorrections"] == 1
    root = store.v2_dir(case.project).parent.parent
    line = json.loads((root / project_removal.RECORD).read_text(encoding="utf-8").splitlines()[-1])
    print("RECORD", sorted(line))
    if "undeliveredCorrections" not in line:
        raise Finding(sorted(line))


def test_the_sentence_of_the_five_seconds_names_the_comparison(reviewers, monkeypatch):  # noqa: F811
    case = Unread(reviewers, monkeypatch).made("newest", "off")
    with first_read(monkeypatch):
        assert exits.notice(case) is None
        held = case.api.get(case.base + "/operations-status").raise_for_status().json().get("heldNotices")
    print("HELD", held)
    assert held is None or held["count"] == 1
    if held and held["message"] == decision_records.NOTICES_HELD:
        raise Finding(held)


def test_only_who_may_delete_the_project_learns_of_its_corrections(team, reviewers, monkeypatch):  # noqa: F811
    case = exits.Case(reviewers, monkeypatch).by_person()
    assert exits.notice(case) == PASS
    case.receiver.status = 503
    decide(case.api, case.run, case.summary, 1, "NG", 1, override=True).raise_for_status()
    app, sent = team[0], len(case.receiver.sent)
    user = next(u["id"] for u in app.state.accounts.users() if u["username"] == "member")
    for role in ("labeller", "inspector", "viewer"):
        case.api.put(case.base + "/access/assignment", json=dict(userId=user, role=role)).raise_for_status()
        refused = case.other.delete(case.base)
        print("RIGHTS", role, refused.status_code, refused.text[:200])
        assert refused.status_code == 403 and "corrections" not in refused.text and "정정" not in refused.text
        off = case.other.put(case.base + "/decision-webhook", json=dict(url=None))
        assert off.status_code == 403
    assert len(case.receiver.sent) == sent   # nor does the attempt send anything
    case.api.put(case.base + "/access/assignment", json=dict(userId=user, role="manager")).raise_for_status()
    assert case.other.delete(case.base).json()["code"] == "corrections_pending"
    # Who is refused can open the way out alone.
    case.other.put(case.base + "/decision-webhook", json=dict(url=None)).raise_for_status()
    case.other.delete(case.base).raise_for_status()


def test_a_pass_queued_as_a_recheck_is_a_pass_the_receiver_got(reviewers, monkeypatch):  # noqa: F811
    """The text of a notice is written when it leaves. A deletion must know every pass that left."""
    case = exits.Case(reviewers, monkeypatch)
    percent(case.api, case.base, 100)
    case.by_person()
    with decision_records.connection(case.receiver.directory) as db:
        queued = [json.loads(body)["verdict"] for body, in db.execute("select body from mes.outbox")]
    percent(case.api, case.base, 0)
    later_notices(case)
    verdicts = [n["verdict"] for n in told(case)]
    with decision_records.connection(case.receiver.directory) as db:
        due = db.execute("select count(*) from mes.notice_pass_due where id=?", (case.id,)).fetchone()[0]
    print("QUEUED AS", queued, "TOLD", verdicts, "RECEIPT", due)
    if verdicts[-1] != PASS:
        pytest.fail("no pass left")
    if not due:
        raise Finding(queued, verdicts)


def test_a_backup_from_before_the_deletion_tells_no_pass(restorable):
    """The only way to take a deletion back. The receiver has the re-check of the deletion."""
    case = restorable
    passed_by_a_person(case)
    drain(case)
    assert [n["verdict"] for n in told(case)] == [PASS]
    damaged(case)
    backed_up(case)
    with first_read(case.monkeypatch):
        with inspection.connection(case.root) as db:
            photo_history.unreadable(db, [1])
        case.api.post(case.run + "/archive").raise_for_status()
        case.api.delete(case.run).raise_for_status()
    later_notices(case)
    assert told(case)[-1]["verdict"] == REVIEW
    last, before = told(case)[-1]["noticeRevision"], restored(case)
    said = [(n["verdict"], n["noticeRevision"]) for n in case.receiver.sent[before:] if n.get("decisionId") == case.id]
    assert carried.idle(30)
    count = exits.day_count(case)
    rows = case.api.get(case.base + "/decisions").raise_for_status().json()["items"]
    ledger = [row["verdict"] for row in rows if row["decisionId"] == case.id]
    print("RESTORED", last, said, count, ledger)
    assert PASS not in [verdict for verdict, _ in said] and count == REVIEW
    assert ledger == [REVIEW]


@pytest.mark.parametrize("count", [1, 2000])
def test_how_long_a_project_deletion_asks_about_told_passes(reviewers, monkeypatch, count):  # noqa: F811
    """A measurement: every pass that was ever told is asked about, under the project's lock."""
    percent(reviewers[0], reviewers[2], 0)   # no copy of the photo is chosen for a second person
    case = exits.Case(reviewers, monkeypatch).by_person()
    assert exits.notice(case) == PASS
    with inspection.connection(case.root) as db:
        for table in ("photos", "evidence", "decisions", "decision_actions"):
            key, *rest = [r[1] for r in db.execute(f"pragma table_info({table})")]
            db.executemany(f"insert into {table} select ?,{','.join(rest)} from {table} where {key}=1",
                           ((n,) for n in range(2, count + 1)))
    with decision_records.connection(case.receiver.directory) as db:
        item = json.loads(db.execute("select body from mes.decisions where id=?", (case.id,)).fetchone()[0])
        for n in range(2, count + 1):
            key = f"{case.root.name}-{n}"
            db.execute("insert into mes.decisions values(?,?,?)", (key, item["time"], json.dumps(dict(item, decisionId=key, rowId=n))))
            db.execute("insert or ignore into mes.notice_pass_due values(?)", (key,))
    exits.followed(case)
    state = store.metadata(case.project)[0]
    with decision_records.connection(case.receiver.directory) as db:
        stops = pass_stops.Stops(case.project, state, db)
        with stops.originals():
            why = Counter(stops.reason(json.loads(body)) for body, in db.execute("select body from mes.decisions"))
    left = 0
    with store.project_lock(case.project):
        begun = time.monotonic()
        try:
            decision_records.settle_removal(case.project, {})
        except ApiV2Error as refused:   # copies of one photo do not all stay passes: the first second sends what it can
            assert refused.code == "corrections_pending"
            left = refused.details["count"]
        took = time.monotonic() - begun
    print("ASKED", count, round(took, 2), "s, load", os.getloadavg(), dict(why), "left", left)
    assert left <= count - why[None]


@pytest.mark.parametrize("repair", ["W1", "W2"])
def test_the_cases_of_w1_and_w2_fail_without_their_repair(reviewers, monkeypatch, request, repair):  # noqa: F811
    if repair == "W1":
        monkeypatch.setattr(carried, "settle_before_removal", lambda *given: set())
        with pytest.raises(Finding) as failed:
            test_an_inspection_deleted_before_its_comparison_tells_no_pass(reviewers, monkeypatch, "not yet", "shipped", request)
    else:   # as it was before: a name was enough, and the wait had no end
        def named(project, run, pid):
            key = carried._key(project)
            with carried._work:
                return bool(carried._worker and carried._worker.is_alive()
                            and (pid in carried._named.get(key, {}).get(run, ()) or pid in carried._comparing_named.get((key, run), ())))

        def waits(directory, oid, notice, until):
            with decision_records.connection(directory) as db:
                db.execute("update mes.outbox set due=? where id=?", (time.time() + decision_records.NOTICE_HOLD_SECONDS, oid))
            return True

        monkeypatch.setattr(carried, "comparing_action", named)
        monkeypatch.setattr(decision_records, "_waiting_action", waits)
        with pytest.raises(Finding) as failed:
            test_a_mark_without_work_does_not_keep_the_recheck(reviewers, monkeypatch)
    print("WITHOUT", repair, failed.value.args)


# ------------------------------------------------------------------ E. third reading: what the repairs of W3 to W7 let through

def owed_without_receiver(case):
    """The receiver has a pass, the notice is switched off, and a person rejects the photo."""
    case.by_person()
    assert exits.notice(case) == PASS
    case.api.put(case.base + "/decision-webhook", json=dict(url=None)).raise_for_status()
    decide(case.api, case.run, case.summary, 1, "NG", 1, override=True).raise_for_status()
    assert carried.idle(30)
    return case


def seen_before(case):
    return case.api.get(case.base + "/removal-holds?includeProject=true").raise_for_status().json()


def recorded(case):
    root = store.v2_dir(case.project).parent.parent
    return json.loads((root / project_removal.RECORD).read_text(encoding="utf-8").splitlines()[-1])


def approved(case, **params):
    """The answer of the deletion as the browser gets it: an error nobody handles is a 500."""
    with contextlib.closing(TestClient(case.api.app, base_url=ORIGIN, raise_server_exceptions=False)) as browser:
        browser.headers.update(case.api.headers)
        browser.cookies.update(case.api.cookies)
        return browser.delete(params.pop("path", case.base), params=params)


def broken(case):
    """The file of the inspection as a failed disk leaves it."""
    assert carried.idle(30)
    for name in ("run.sqlite-wal", "run.sqlite-shm"):
        (case.root / name).unlink(missing_ok=True)
    (case.root / "run.sqlite").write_bytes(b"damaged" * 1000)


@pytest.mark.parametrize("receiver", ["none", "answers"])
def test_a_project_with_a_broken_inspection_can_still_be_deleted(reviewers, monkeypatch, receiver):  # noqa: F811
    """As before the repair of W3. No pass was ever told, so nothing is owed to anybody."""
    case = exits.Case(reviewers, monkeypatch).by_person()
    with decision_records.connection(case.receiver.directory) as db:
        db.execute("delete from mes.outbox")
        db.execute("delete from mes.notice_pass_due")
        if receiver == "none":
            db.execute("delete from mes.hook")
    broken(case)
    before = seen_before(case)
    answer = approved(case)
    print("BROKEN PROJECT", receiver, before.get("undeliveredCorrections"), answer.status_code, answer.text[:300])
    if answer.status_code != 200:
        raise Finding(receiver, answer.status_code, answer.text[:300])
    assert not case.receiver.directory.parent.exists()


def test_a_broken_inspection_alone_is_refused_as_before(reviewers, monkeypatch):  # noqa: F811
    case = exits.Case(reviewers, monkeypatch).by_person()
    case.api.post(case.run + "/archive").raise_for_status()
    broken(case)
    answer = approved(case, path=case.run)
    assert (answer.status_code, answer.json()["code"]) == (503, "record_file_unreadable")


def test_the_three_counts_agree(reviewers, monkeypatch):  # noqa: F811
    case = owed_without_receiver(exits.Case(reviewers, monkeypatch))
    before = seen_before(case)["undeliveredCorrections"]
    removed = case.api.delete(case.base).raise_for_status().json()["removed"]["undeliveredCorrections"]
    assert (before, removed, recorded(case)["undeliveredCorrections"]) == (1, 1, 1)


def test_an_unreadable_record_is_not_counted_as_nothing_owed(reviewers, monkeypatch):  # noqa: F811
    case = owed_without_receiver(exits.Case(reviewers, monkeypatch))
    spoil(case.project, case.id)
    before = seen_before(case)["undeliveredCorrections"]
    answer = approved(case)
    after = answer.json()["removed"]["undeliveredCorrections"] if answer.status_code == 200 else None
    line = recorded(case)["undeliveredCorrections"] if answer.status_code == 200 else None
    print("SPOILED ROW", before, answer.status_code, after, line, answer.text[:200])
    if 0 in (before, after, line):
        raise Finding(before, after, line)


def test_a_lost_ledger_is_not_counted_as_nothing_owed(reviewers, monkeypatch):  # noqa: F811
    case = owed_without_receiver(exits.Case(reviewers, monkeypatch))
    for file in case.receiver.directory.glob(decision_records.FILE + "*"):
        file.unlink()
    before = seen_before(case)["undeliveredCorrections"]
    answer = approved(case)
    after = answer.json()["removed"]["undeliveredCorrections"] if answer.status_code == 200 else None
    line = recorded(case)["undeliveredCorrections"] if answer.status_code == 200 else None
    print("LOST LEDGER", before, answer.status_code, after, line, answer.text[:200])
    if 0 in (before, after, line):
        raise Finding(before, after, line)


def test_a_count_that_cannot_be_read_is_unknown_at_every_place(reviewers, monkeypatch):  # noqa: F811
    """The page says that the number is unknown and lets the person approve."""
    case = owed_without_receiver(exits.Case(reviewers, monkeypatch))

    def unavailable(*given):
        raise OSError("unavailable")

    monkeypatch.setattr(decision_records, "_corrections", unavailable)
    before = seen_before(case)["undeliveredCorrections"]
    answer = approved(case)
    print("UNKNOWN", before, answer.status_code, answer.text[:300])
    assert before is None
    if answer.status_code != 200:
        raise Finding(answer.status_code, answer.text[:300])
    assert answer.json()["removed"].get("undeliveredCorrections") is None and recorded(case)["undeliveredCorrections"] is None


def test_an_approval_holds_for_the_corrections_it_was_shown(reviewers, monkeypatch):  # noqa: F811
    """The preview says that nothing is lost. The notice is switched off before the approval arrives."""
    case = exits.Case(reviewers, monkeypatch).by_person()
    assert exits.notice(case) == PASS
    case.receiver.status = 503
    decide(case.api, case.run, case.summary, 1, "NG", 1, override=True).raise_for_status()
    seen = seen_before(case)
    case.api.put(case.base + "/decision-webhook", json=dict(url=None)).raise_for_status()
    answer = approved(case, expectedName=seen["name"], expectedPhotos=seen["photos"], expectedExcluded=seen["excluded"],
                      expectedModels=seen["models"], expectedHolds=json.dumps(seen["holds"]))
    print("APPROVED", seen["undeliveredCorrections"], answer.status_code, answer.text[:300])
    if answer.status_code == 200 and answer.json()["removed"]["undeliveredCorrections"] != seen["undeliveredCorrections"]:
        raise Finding(seen["undeliveredCorrections"], answer.json()["removed"]["undeliveredCorrections"])
    assert answer.status_code == 409


def test_the_card_of_the_assistant_names_the_corrections(reviewers, monkeypatch):  # noqa: F811
    from backend.assistant import project_deletion

    case = owed_without_receiver(exits.Case(reviewers, monkeypatch))
    shown = project_removal.preview(case.project).counts()
    raw = case.api.delete(case.base).raise_for_status().json()
    receipt = project_deletion.receipt(case.project["id"], raw)
    print("CARD", sorted(shown), receipt)
    if "undeliveredCorrections" not in shown and "undeliveredCorrections" not in receipt:
        raise Finding(sorted(shown), sorted(receipt))


def test_the_first_approval_through_the_assistant_stands(reviewers, monkeypatch):  # noqa: F811
    """``project_removal.reviewed_removal`` holds what the card showed. The settlement itself changes the ledger."""
    case = exits.Case(reviewers, monkeypatch).by_person()
    assert exits.notice(case) == PASS and carried.idle(30)
    damaged(case)
    with store.project_lock(case.project):
        token = project_removal.reviewed_removal.set(project_removal.preview(case.project))
        try:
            decision_records.settle_removal(case.project, {})
            try:
                with project_removal.guard_removal(case.project):
                    changed = None
            except ApiV2Error as refused:
                changed = (refused.code, refused.message)
        finally:
            project_removal.reviewed_removal.reset(token)
    print("THROUGH THE ASSISTANT", changed, [n["verdict"] for n in told(case)])
    if changed:
        raise Finding(*changed)


@pytest.mark.parametrize("receiver", ["on", "off"])
def test_the_preview_changes_and_plans_nothing(reviewers, monkeypatch, receiver):  # noqa: F811
    case = exits.Case(reviewers, monkeypatch).by_person()
    assert exits.notice(case) == PASS
    if receiver == "off":
        case.api.put(case.base + "/decision-webhook", json=dict(url=None)).raise_for_status()
    assert carried.idle(30)
    damaged(case)

    def kept():
        with closing(sqlite3.connect(case.receiver.directory / decision_records.FILE)) as ledger, \
                closing(sqlite3.connect(case.root / "run.sqlite")) as run:
            rows = [list(ledger.iterdump()), list(run.iterdump())]
        folder = case.receiver.directory.parent
        files = {str(path.relative_to(folder)): path.read_bytes() for path in folder.rglob("*")
                 if path.is_file() and not path.name.endswith(("-wal", "-shm")) and ".sqlite" not in path.name}
        return rows, files, len(case.receiver.sent), set(carried._found), list(carried._tasks), dict(carried._named)

    before = kept()
    assert [seen_before(case)["undeliveredCorrections"] for _ in range(3)] == [int(receiver == "off")] * 3
    assert kept() == before


@pytest.mark.parametrize("count", [2000, 20000])
def test_how_long_the_histories_of_a_healthy_inspection_take(reviewers, monkeypatch, count):  # noqa: F811
    """A measurement: every deletion reads every history of the inspection, under the project's lock."""
    case = exits.Case(reviewers, monkeypatch).by_person()
    with inspection.connection(case.root) as db:
        for table in ("photos", "evidence", "decisions", "decision_actions"):
            key, *rest = [r[1] for r in db.execute(f"pragma table_info({table})")]
            db.executemany(f"insert into {table} select ?,{','.join(rest)} from {table} where {key}=1",
                           ((n,) for n in range(2, count + 1)))
    with store.project_lock(case.project):
        begun = time.monotonic()
        assert carried.settle_before_removal(case.project, case.root, store.metadata(case.project)[0]) == set()
        print("HISTORIES", count, round(time.monotonic() - begun, 2), "s, load", os.getloadavg())


# ------------------------------------------------------------------ F. fourth reading: a way out, one number, the first approval

def _page(case, table):
    """The first page of a table as a failed disk leaves it."""
    file = case.receiver.directory / decision_records.FILE
    with closing(sqlite3.connect(file)) as db:
        db.execute("pragma wal_checkpoint(truncate)")
        size = db.execute("pragma page_size").fetchone()[0]
        page, = db.execute("select rootpage from sqlite_master where type='table' and name=?", (table,)).fetchone()
    for end in ("-wal", "-shm"):
        file.with_name(file.name + end).unlink(missing_ok=True)
    with open(file, "r+b") as stream:
        stream.seek((page - 1) * size)
        stream.write(b"\xee" * size)
    decision_records.forget(case.receiver.directory)


def _body(case):
    """One byte of the stored decision, in the file itself: the indexes stay as they are."""
    file = case.receiver.directory / decision_records.FILE
    with closing(sqlite3.connect(file)) as db:
        db.execute("pragma wal_checkpoint(truncate)")
        body, = db.execute("select cast(body as blob) from decisions where id=?", (case.id,)).fetchone()
    data = file.read_bytes()
    if data.count(body[:200]) != 1:
        pytest.fail("the body is not in one piece")
    at = data.index(body[:200])
    with open(file, "r+b") as stream:
        stream.seek(at)
        stream.write(b"x")
    decision_records.forget(case.receiver.directory)


def _body_without_indexes(case):
    """The same in a ledger of a version that did not have the indexes over the text yet."""
    _body(case)
    with closing(sqlite3.connect(case.receiver.directory / decision_records.FILE)) as db, db:
        for name, in db.execute("select name from sqlite_master where type='index' and tbl_name='decisions' "
                                "and sql like '%json%'").fetchall():
            db.execute(f'drop index "{name}"')
    decision_records.forget(case.receiver.directory)


def _no_words_told(case):
    """The ledger of a version before ``notice_told``, with one row that is no UTF-8."""
    spoil(case.project, case.id)
    with closing(sqlite3.connect(case.receiver.directory / decision_records.FILE)) as db, db:
        db.execute("drop table notice_told")
    decision_records.forget(case.receiver.directory)


def _confirmed(case, seen):
    """What the page sends after its dialog."""
    return approved(case, expectedName=seen["name"], expectedPhotos=seen["photos"], expectedExcluded=seen["excluded"],
                    expectedModels=seen["models"], expectedHolds=json.dumps(seen["holds"]),
                    expectedUndeliveredCorrections=json.dumps(seen["undeliveredCorrections"]),
                    expectedCorrectionIds=json.dumps(seen["correctionIds"]))


def _card(session, case):  # noqa: F811
    from backend.tests.test_assistant_decision_preview import pending
    rid, _, card = pending(session, "delete_project", dict(project_id=case.project["id"]))
    return rid, card


def _approve(session, rid, card):  # noqa: F811
    from backend.tests.test_assistant_project_removal import removal
    from backend.tests.test_team_assistant import wait
    removal(session[1], rid, card)
    return wait(session[1], rid, "done", "failed")["events"][-1]


@pytest.fixture
def at_rest(monkeypatch):
    """What runs behind the requests runs where a case puts it. Returns the look of the watch."""
    from backend.api.v2 import operation_trends
    tick = drift_watch.tick
    monkeypatch.setattr(decision_records, "dispatch", lambda app: None)
    monkeypatch.setattr(operation_trends, "start_filling", lambda app: None)
    monkeypatch.setattr(drift_watch, "tick", lambda *given, **named: None)
    monkeypatch.setattr(carried, "follow_up", lambda app: None)
    return tick


@pytest.mark.parametrize("damage", ["body", *(
    pytest.param(name)
    for name, number in (("decisions", "W14"), ("notice_pass_due", "W14"), ("body, no index", "W14"),
                         ("earlier ledger", "W15")))])
def test_a_project_with_a_damaged_ledger_can_be_deleted(at_rest, reviewers, monkeypatch, damage):  # noqa: F811
    """No receiver is set, the preview says that the number is unknown, and the person approves exactly that."""
    case = owed_without_receiver(exits.Case(reviewers, monkeypatch))
    {"body": _body, "body, no index": _body_without_indexes, "earlier ledger": _no_words_told}.get(damage, lambda case: _page(case, damage))(case)
    said = []
    for _ in range(3):
        assert carried.idle(30)
        shown = case.api.get(case.base + "/removal-holds?includeProject=true")
        if shown.status_code != 200:
            said.append((shown.status_code, shown.json()["code"]))
            continue
        assert shown.json()["undeliveredCorrections"] is None
        answer = _confirmed(case, shown.json())
        if answer.status_code == 200:
            assert recorded(case)["undeliveredCorrections"] is None
            return
        said.append((answer.status_code, answer.json()["code"]))
    raise Finding(damage, said)


@pytest.mark.parametrize("table", ["outbox", "failed_alerts", "mail_outbox", "mail_route"])
def test_the_assistant_deletes_what_the_page_deletes(at_rest, session, reviewers, monkeypatch, table):  # noqa: F811
    from backend.tests.test_assistant_decision_preview import start_journey
    from backend.tests.test_team_assistant import wait
    case = owed_without_receiver(exits.Case(reviewers, monkeypatch))
    _page(case, table)
    target = dict(project_id=case.project["id"])
    rid, _ = start_journey(session, "삭제하십시오.", [("delete_project", target), ("final", {"text": "끝"})], project=target["project_id"])
    event = wait(session[1], rid, "approval", "failed")["events"][-1]
    _confirmed(case, seen_before(case)).raise_for_status()   # the control: the page is a way out
    if event["type"] != "approval":
        raise Finding(event["status"], event["reason"], event["text"])


def _one_undecided(case):
    with decision_records.connection(case.receiver.directory) as db:
        at, body = db.execute("select at, body from mes.decisions where id=?", (case.id,)).fetchone()
        key = f"{case.root.name}-2"
        row = dict(json.loads(body), decisionId=key, rowId=2, verdict=REVIEW, humanVerdict=None)
        db.execute("insert into mes.decisions values(?,?,?)", (key, at, json.dumps(row, ensure_ascii=False)))
    return key


def _restored_by_the_index(case):
    from backend.api.v2 import operation_trends
    operation_trends._fill_step(case.receiver.directory.parent, threading.Event(), {})
    carried.require_ready(case.project)


@pytest.mark.parametrize("way", ["assistant", "page"])
def test_open_work_that_was_not_shown_is_not_deleted_in_silence(at_rest, session, reviewers, monkeypatch, way):  # noqa: F811
    """``assistant``: the card says unknown, and at the approval one photo waits for a decision. ``page``: the dialog said
    that nothing is left. The deletion is refused with the new number, or its answer tells the person."""
    case = owed_without_receiver(exits.Case(reviewers, monkeypatch))
    if way == "assistant":
        _one_undecided(case)
        spoil(case.project, case.id)
        rid, card = _card(session, case)
        assert card["target"]["removal"]["undecided"] is None
        _restored_by_the_index(case)
        assert seen_before(case)["undecided"] == 1
        end = _approve(session, rid, card)
        if end.get("status") in (409, 412) or "재검" in end["text"]:
            return
    else:
        shown = seen_before(case)
        assert shown["undecided"] == 0
        _one_undecided(case)
        end = _confirmed(case, shown)
        if end.status_code == 409:
            return
        end = end.json()["removed"]
    raise Finding(way, recorded(case)["undecided"], end)


@pytest.mark.parametrize("change", ["$.verdict", "$.fieldOpenedAt"])
def test_a_restored_decision_that_is_changed_before_the_approval_is_noticed(at_rest, session, reviewers, monkeypatch, change):  # noqa: F811
    case = owed_without_receiver(exits.Case(reviewers, monkeypatch))
    spoil(case.project, case.id)
    rid, card = _card(session, case)
    _restored_by_the_index(case)
    with decision_records.connection(case.receiver.directory) as db:
        db.execute("update mes.decisions set body=json_set(body,?,?) where id=?",
                   (change, REVIEW if change == "$.verdict" else "2026-12-30T12:00:00Z", case.id))
    end = _approve(session, rid, card)
    if end.get("status") != 412:
        raise Finding(change, end["type"], recorded(case)["undecided"])


@pytest.mark.parametrize("order", ["store unreadable", "history full", "caution told", "pixels", "notice delivered"])
def test_the_first_approval_stands_when_no_person_changed_anything(at_rest, session, reviewers, monkeypatch, order):  # noqa: F811
    from backend.api.v2 import duplicate_labels
    case = exits.Case(reviewers, monkeypatch).by_person()
    if order != "notice delivered":
        assert exits.notice(case) == PASS
    assert carried.idle(30)
    directory = case.receiver.directory
    at_rest(directory, force=True)
    model = store.metadata(case.project)[0]["activeModelId"]
    with store.transaction(case.project) as state:
        if order == "history full":
            state.update(driftHoldNumber=drift_watch.HISTORY_LIMIT, driftHoldHistory=[
                dict(event="placed", at=f"2026-12-01T00:{n // 60:02d}:{n % 60:02d}+00:00", modelId=model, level=2, measures=[])
                for n in range(drift_watch.HISTORY_LIMIT)])
        elif order == "caution told":
            state["driftNotices"] = [dict(eventId="a" * 32, type="drift_watch", project=case.project["id"], modelId=model,
                                          state="caution", level=1, time=drift_watch.now_iso(), photos=200, input="run",
                                          inputName=None, measure=None, inputSource=None)]
        elif order == "pixels":
            state.pop(duplicate_labels.UPRIGHT, None)
    if order == "history full":
        for file in directory.glob(decision_records.FILE + "*"):
            file.unlink()
        seen_before(case)   # the ledger is made again from the inspections
    rid, card = _card(session, case)
    if order == "store unreadable":
        for file in directory.glob(drift_gate.FILE + "-*"):
            file.unlink()
        (directory / drift_gate.FILE).write_bytes(b"damaged" * 1000)
    if order == "pixels":
        duplicate_labels.fill_pixel_hashes(case.project, threading.Event())
    elif order == "notice delivered":
        case.receiver.deliver(due=True)
        assert not case.receiver.queued()
    else:
        for _ in range(2):
            at_rest(directory, force=True)
    end = _approve(session, rid, card)
    if end.get("status") == 412:
        raise Finding(order, end["text"])
    assert end["type"] != "error", end


def test_what_a_start_prepares_does_not_change_the_card(tmp_path):
    """``input_answers.prepare_all`` keeps answers for the first save, one project after another, behind every start."""
    from backend.api.v2 import input_answers, photo_pages
    from backend.tests.label_save_sequences import Site
    from backend.tests.test_label_save_damage_2026_12_29 import saved
    site = Site(tmp_path, "classification", 3)
    site.train()
    saved(site)
    with photo_pages.connection(site.project) as db:
        input_answers.forget(db)
        db.commit()

    def card():
        with store.project_lock(site.project):
            return project_removal.preview(site.project)
    shown = card()
    assert shown.accepts(card())
    input_answers.prepare(site.project)
    now = card()
    if not shown.accepts(now):
        raise Finding([name for name in shown.__dataclass_fields__ if getattr(shown, name) != getattr(now, name)])


def test_the_six_named_parts_of_the_watch_stop_an_approval_by_their_name():
    """The three tools of the repair, and those whose card rests on the operating model."""
    from backend.api.v2 import approval_revision, routes
    before = dict(activeModelId="m", driftHoldNumber=0, driftWatchStart=dict(seq=1), driftWatch=dict(level=0))
    changes = dict(driftHold=dict(modelId="m"), driftHoldNumber=3, driftHoldHistory=[dict(event="released")],
                   driftWatchSettings=dict(holdAt="off"), driftReference=dict(modelId="m"), driftNotices=[dict(state="held")])
    assert changes.keys() == approval_revision.DRIFT.keys()
    for tool in ("delete_project", "start_training", "inspect_folder", "inspect_uploaded", "start_watch", "activate_model",
                 "reevaluate", "fine_tune", "set_recipe", "a tool added later"):
        with approval_revision.scope(tool, {}):
            shown = SimpleNamespace(headers={"if-match": approval_revision.revision(before)})
            routes._check_approval_revision(shown, dict(before, driftWatch=dict(level=2), driftWatchStart=dict(seq=9)))
            for key, value in changes.items():
                with pytest.raises(ApiV2Error) as refused:
                    routes._check_approval_revision(shown, dict(before, **{key: value}))
                assert refused.value.status == 412
                assert approval_revision.DRIFT[key] in refused.value.message and "그 밖" not in refused.value.message
            for cause in ("store", "restored", None):
                with pytest.raises(ApiV2Error):   # only the restart after another ledger is no change
                    routes._check_approval_revision(shown, dict(before, driftHoldHistory=[dict(event="restarted", cause=cause)]))
            for mark in ("driftHold", "driftHoldHistory", "driftWatchStart"):   # something was written and the number is gone
                unknown = {mark: [dict(event="placed")] if mark == "driftHoldHistory" else dict(modelId="m")}
                assert drift_watch.holds(unknown) is None
                assert approval_revision.changed(approval_revision.revision(unknown), approval_revision.revision(
                    dict(unknown, driftHoldNumber=0))) == [approval_revision.DRIFT["driftHoldNumber"]]


@pytest.mark.parametrize("receiver", ["off", "on"])
@pytest.mark.parametrize("form", ["OK", "NG", "REVIEW", "another word", "line", "line, person"])
def test_every_stored_form_is_counted_the_same_at_the_three_places(at_rest, reviewers, monkeypatch, form, receiver):  # noqa: F811
    case = owed_without_receiver(exits.Case(reviewers, monkeypatch))
    owed = case.id
    if form.startswith("line"):
        owed = "line-1"
        with decision_records.connection(case.receiver.directory) as db:
            at, body = db.execute("select at, body from mes.decisions where id=?", (case.id,)).fetchone()
            row = dict(json.loads(body), decisionId=owed, source="api", rowId=None, runId=None,
                       **(dict(verdict="불합격", humanVerdict="NG") if "person" in form else dict(verdict=REVIEW, humanVerdict=None)))
            db.execute("insert into mes.decisions values(?,?,?)", (owed, at, json.dumps(row, ensure_ascii=False)))
            db.execute("update mes.notice_pass_due set id=?", (owed,))
    else:
        case.record(lambda row: row.update(verdict=form))
    if receiver == "on":
        with decision_records.connection(case.receiver.directory) as db:
            db.execute("insert into mes.hook values (1,'','')")
    shown = seen_before(case)
    names = "undeliveredCorrections", "correctionIds", "correctionMessage", "secondChecks", "undecided"
    first = {name: shown[name] for name in names}
    removed = _confirmed(case, shown).raise_for_status().json()["removed"]
    assert first == {name: removed[name] for name in names} == {name: recorded(case)[name] for name in names}
    if form == "another word":
        assert first["undeliveredCorrections"] is None
    else:
        assert first["undeliveredCorrections"] == int(receiver == "off")
        assert first["correctionIds"] == ([owed] if receiver == "off" else [])
        assert len(told(case)) + sum(n.get("decisionId") == "line-1" for n in case.receiver.sent) == 1 + (receiver == "on")
    assert first["undecided"] == int(form in ("OK", "REVIEW", "line"))


@pytest.mark.parametrize("known", [True, False])
def test_the_recount_table_changes_no_number_of_the_preview(at_rest, reviewers, monkeypatch, known):  # noqa: F811
    from backend.tests.test_removal_notices import before_recount
    case = owed_without_receiver(exits.Case(reviewers, monkeypatch))
    _one_undecided(case)
    if not known:
        spoil(case.project, case.id)
    present = seen_before(case)
    before_recount(case.receiver.directory)
    assert seen_before(case) == present
    with decision_records.connection(case.receiver.directory):
        pass   # makes the table
    assert seen_before(case) == present
    assert (present["undeliveredCorrections"], present["undecided"]) == ((1, 1) if known else (None, None))


@pytest.mark.parametrize("form", ["NG", "REVIEW"])
def test_the_correction_of_a_removal_speaks_the_words_of_every_notice(at_rest, reviewers, monkeypatch, form):  # noqa: F811
    """A record of an earlier version keeps its spelling. The receiver knows 합격, 재검 and 불합격."""
    case = owed_without_receiver(exits.Case(reviewers, monkeypatch))
    case.record(lambda row: row.update(verdict=form))
    with decision_records.connection(case.receiver.directory) as db:
        db.execute("insert into mes.hook values (1,'','')")
    _confirmed(case, seen_before(case)).raise_for_status()
    first, last = told(case)
    assert first["verdict"] == PASS
    if last["verdict"] not in ("재검", "불합격"):
        raise Finding(last["verdict"])


# ------------------------------------------------------------------ G. fifth reading: one page of the ledger, the numbers that fell

def _owed_with_receiver(case):
    """The receiver has a pass and answers. The reject that a person gave afterwards could not be delivered at first."""
    case.by_person()
    assert exits.notice(case) == PASS
    case.receiver.status = 503
    decide(case.api, case.run, case.summary, 1, "NG", 1, override=True).raise_for_status()
    assert carried.idle(30)
    case.receiver.status = 204
    return case


def _steps(case, rounds=3):
    """The dialog and its approval, as often as the page offers them. Returns the refusals."""
    said = []
    for _ in range(rounds):
        assert carried.idle(30)
        answer = _confirmed(case, seen_before(case))
        if answer.status_code == 200:
            break
        said.append((answer.status_code, answer.json()["code"] if "json" in answer.headers["content-type"] else None))
    return said


@pytest.mark.parametrize("table", ["outbox", "failed_alerts", "mail_outbox", "mail_route", "mail_failed", "mail_accepted"])
@pytest.mark.xfail(raises=Finding, strict=True, reason="W22")
def test_a_correction_the_server_knows_is_sent_or_named(at_rest, reviewers, monkeypatch, table):  # noqa: F811
    """The decision can be read and the receiver answers; only the page of a queue is damaged."""
    case = _owed_with_receiver(exits.Case(reviewers, monkeypatch))
    _page(case, table)
    shown = seen_before(case)
    _steps(case)
    if not case.receiver.directory.parent.exists():
        words = [n["verdict"] for n in told(case)]
        if words[-1] == PASS and case.id not in shown["correctionIds"]:
            raise Finding(table, words, shown["correctionMessage"], recorded(case)["correctionIds"])


@pytest.mark.parametrize("table", ["mail_outbox", "mail_route", "mail_failed", "mail_accepted"])
def test_the_dispatcher_sends_that_correction_from_the_same_ledger(at_rest, reviewers, monkeypatch, table):  # noqa: F811
    """The control of W22: a damaged mail table does not keep the notice from the receiver."""
    case = _owed_with_receiver(exits.Case(reviewers, monkeypatch))
    _page(case, table)
    decision_records.deliver(case.receiver.directory)
    assert [n["verdict"] for n in told(case)] == [PASS, "불합격"]


@pytest.mark.parametrize("receiver, table", [
    *(("off", name) for name in ("drift_fill", "ledger_identity", "live_copy_returns", "restored_numbers", "trend_lookup_fill")),
    *(("on", name) for name in ("alert_first_failure", "hook_revision"))])
@pytest.mark.xfail(raises=Finding, strict=True, reason="W23")
def test_one_damaged_page_of_the_ledger_leaves_a_way_out(at_rest, reviewers, monkeypatch, receiver, table):  # noqa: F811
    """Three approvals of what is shown, then the step that the refusal of a waiting correction names, then two more."""
    make = owed_without_receiver if receiver == "off" else _owed_with_receiver
    case = make(exits.Case(reviewers, monkeypatch))
    _page(case, table)
    said = _steps(case)
    if case.receiver.directory.parent.exists():
        with contextlib.closing(TestClient(case.api.app, base_url=ORIGIN, raise_server_exceptions=False)) as browser:
            browser.headers.update(case.api.headers)
            browser.cookies.update(case.api.cookies)
            said.append(("notice off", browser.put(case.base + "/decision-webhook", json=dict(url=None)).status_code))
        said += _steps(case, 2)
    if case.receiver.directory.parent.exists():
        raise Finding(receiver, table, said)


@pytest.mark.parametrize("table", ["decision_revisions", "manual_alert_round", "notice_told"])
@pytest.mark.xfail(raises=Finding, strict=True, reason="W24")
def test_a_settlement_that_fails_is_a_refusal_with_a_sentence(at_rest, reviewers, monkeypatch, table):  # noqa: F811
    case = _owed_with_receiver(exits.Case(reviewers, monkeypatch))
    _page(case, table)
    said = _steps(case, 1)
    if said and said[0][0] == 500:
        raise Finding(table, said)


@pytest.mark.xfail(raises=Finding, strict=True, reason="W25")
def test_a_smaller_number_of_other_corrections_is_shown_first(at_rest, reviewers, monkeypatch):  # noqa: F811
    """The dialog names photos 1 and 2. Before the approval both are a pass again, 3 (told as a pass) and 4 are rejected."""
    api, _, base, project = reviewers
    case = exits.Case(reviewers, monkeypatch)
    case.run = upload(api, base, ["a.png", "b.png", "c.png", "d.png"])
    case.summary = terminal(api, case.run)

    def say(photo, word, revision):
        decide(api, case.run, case.summary, photo, word, revision, override=revision > 0, visibleMs=600).raise_for_status()
    for photo in (1, 2, 3):
        say(photo, "OK", 0)
    for _ in range(4):
        case.receiver.deliver(due=True)
    assert Counter(n["verdict"] for n in case.receiver.sent)[PASS] == 3
    api.put(base + "/decision-webhook", json=dict(url=None)).raise_for_status()
    say(1, "NG", 1)
    say(2, "NG", 1)
    assert carried.idle(30)
    shown = seen_before(case)
    names = [f"{case.root.name}-{photo}" for photo in (1, 2, 3)]
    assert shown["correctionIds"] == names[:2]
    say(1, "OK", 2)
    say(2, "OK", 2)
    say(3, "NG", 1)
    say(4, "NG", 0)
    assert carried.idle(30)
    now = seen_before(case)
    assert now["correctionIds"] == names[2:]
    answer = _confirmed(case, shown)
    if answer.status_code == 200:
        raise Finding(shown["correctionIds"], answer.json()["removed"]["correctionIds"])
    assert answer.status_code == 409, answer.text


@pytest.mark.xfail(raises=Finding, strict=True, reason="W26")
def test_the_assistant_says_that_a_correction_waits(at_rest, session, reviewers, monkeypatch):  # noqa: F811
    case = _owed_with_receiver(exits.Case(reviewers, monkeypatch))
    case.receiver.status = 503
    rid, card = _card(session, case)
    end = _approve(session, rid, card)
    page = _confirmed(case, seen_before(case))
    assert page.json()["code"] == "corrections_pending" and "통보" in page.json()["message"]
    assert end["type"] == "error" and case.root.exists()
    if "통보" not in end["text"]:
        raise Finding(end["status"], end["text"])


@pytest.mark.xfail(raises=Finding, strict=True, reason="W27")
def test_a_queue_that_cannot_be_read_gives_a_card_that_can_be_approved(at_rest, session, reviewers, monkeypatch):  # noqa: F811
    """The rows of the queue are damaged and their number is not: nothing is owed, so no sentence says that something is
    unknown. ``web/src/assistant/removal.ts`` shows no approval for such a card."""
    case = exits.Case(reviewers, monkeypatch).by_person()
    assert exits.notice(case) == PASS and carried.idle(30)
    with decision_records.connection(case.receiver.directory) as db:
        db.execute("delete from mes.outbox")
        db.execute("insert into mes.outbox(body) values(?)", (json.dumps(dict(type="backup_failed", message="x" * 60)),))
    file = case.receiver.directory / decision_records.FILE
    with closing(sqlite3.connect(file)) as db:
        db.execute("pragma wal_checkpoint(truncate)")
        size, = db.execute("pragma page_size").fetchone()
        page, = db.execute("select rootpage from sqlite_master where name='outbox'").fetchone()
    for end in ("-wal", "-shm"):
        file.with_name(file.name + end).unlink(missing_ok=True)
    data, at = bytearray(file.read_bytes()), (page - 1) * size
    cells = int.from_bytes(data[at + 5:at + 7], "big")
    data[at + cells:at + size] = b"\xee" * (size - cells)
    file.write_bytes(data)
    decision_records.forget(case.receiver.directory)
    _, card = _card(session, case)
    removal = card["target"]["removal"]
    known = all(isinstance(removal[key], int) for key in ("decisions", "pending", "failed"))
    if not known and not removal["correctionMessage"]:
        raise Finding({key: removal[key] for key in ("decisions", "pending", "failed", "undeliveredCorrections", "correctionMessage")})
