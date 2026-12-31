"""오늘 leaves the server by the same way as the first page, says of a preparation that failed that it failed, and asks about the
files of the model without holding the ledger. The watch over changes looks again after a time, whatever the files say."""
import threading
import time
from types import SimpleNamespace

import pytest

from backend import release_gate
from backend.api.v2 import (
    at_rest, decision_records as ledger, drift_watch, held_now, model_binding, operation_trends as trends, record_wait, review_claims,
    review_queue, shared_cards, store, unstarted,
)
from backend.tests import test_one_verdict_at_every_exit as exits
from backend.tests.test_crosscheck_listwaits_2026_12_30 import UNCONFIRMED, make, queue, unnamed_files, warned, whole  # noqa: F401
from backend.tests.test_crosscheck_verdict import held_pass, model_pass, stored_evaluation_pass  # noqa: F401
from backend.tests.test_crosscheck_verdict_second_2026_12_19 import reviewers  # noqa: F401
from backend.tests.test_drift_join_2026_12_23 import server  # noqa: F401
from backend.tests.test_held_numbers_2026_12_30 import grow
from backend.tests.test_queue_scale_2026_12_29 import files, photo, plant, write  # noqa: F401
from backend.tests.test_team_server import team  # noqa: F401

TODAY = dict(summary=True, includeOtherProjects=True)


@pytest.fixture
def shipped(make):  # noqa: F811
    case = make()
    case.monkeypatch.setattr(release_gate, "AUTOMATIC_PASS", False)
    return case


# ------------------------------------------------------------------ one computation, one way out

def test_pages_of_one_person_that_ask_together_take_one_answer(plant, monkeypatch):  # noqa: F811
    """The first is computed for whoever asked before it began. All who come meanwhile share the next one."""
    files(plant, 1)
    write(plant, [photo(1, "재검")])
    whole(plant.project)
    read, went, go = review_queue._today, [], threading.Event()

    def reads(*args):
        went.append(1)
        if len(went) == 1:
            assert go.wait(60)
        return read(*args)

    monkeypatch.setattr(review_queue, "_today", reads)
    monkeypatch.setattr(review_queue, "WAIT_SECONDS", 60)
    answers = []
    with plant.api as api:
        ask = lambda: answers.append(api.get(plant.base + "/review", params=TODAY).raise_for_status().json())  # noqa: E731
        pages = [threading.Thread(target=ask) for _ in range(5)]
        pages[0].start()
        while not went:
            time.sleep(.01)
        for page in pages[1:]:
            page.start()
        end = time.monotonic() + 30
        while len(shared_cards._guard._waiters) < 4 and time.monotonic() < end:
            time.sleep(.01)
        go.set()
        for page in pages:
            page.join(60)
    assert len(answers) == 5 and all(answer == answers[0] for answer in answers)
    assert len(went) == 2


def test_a_right_that_changes_while_today_is_computed_is_followed(plant, monkeypatch):  # noqa: F811
    """What was read with the earlier rights goes to nobody, not to who computed it either."""
    files(plant, 1)
    write(plant, [photo(1, "재검")])
    whole(plant.project)
    rights, went = ["before"], []
    monkeypatch.setattr(shared_cards, "_rights", lambda actor, project: rights[0])
    monkeypatch.setattr(shared_cards, "_as_text", lambda settings, actor: rights[0])   # what the settings say that were read for it
    read = review_queue._today

    def reads(*args):
        found = read(*args)
        went.append(rights[0])
        rights[0] = "after"
        return found

    monkeypatch.setattr(review_queue, "_today", reads)
    plant.api.get(plant.base + "/review", params=TODAY).raise_for_status()
    assert went == ["before", "after"]


def test_people_with_the_same_rights_share_what_does_not_differ_between_them(shipped):
    """The administrator and somebody who becomes one ask for the same work: it is counted once. As soon as one of them claims the photo
    the two see different work, and each gets their own."""
    case, read, counted = shipped, review_queue._read_queue, []
    case.monkeypatch.setattr(release_gate, "LINE", False)   # as this release ships: nothing is kept while a line is answered
    clock = at_rest.now
    case.monkeypatch.setattr(at_rest, "now", lambda: clock() + 3 * 10**9)   # the files were left alone for three seconds
    case.monkeypatch.setattr(shared_cards, "_rights", lambda actor, project: "the same")

    def reads(project, *args, **kwargs):
        counted.append(project["id"])
        return read(project, *args, **kwargs)

    case.monkeypatch.setattr(review_queue, "_read_queue", reads)
    shared_cards.forget()
    # The watch over changes writes to its store while it looks. What it says decides nothing here.
    case.monkeypatch.setattr(drift_watch, "speaks", lambda directory: True)
    today = lambda api: api.get(case.base + "/review", params=TODAY).raise_for_status().json()["items"]  # noqa: E731
    mine, = today(case.api)
    until(lambda: counted.clear() or [today(case.api), today(case.other)] and not counted)   # nothing is written any more
    assert today(case.other) == [mine] and not counted

    case.api.post(case.base + "/review/actions", json=dict(item=mine["id"], action="claim")).raise_for_status()
    row, = today(case.api)
    assert row["claimedBy"] and row["id"] == mine["id"]
    assert today(case.other) == []
    row, = today(case.api)
    assert row["claimedBy"]


def test_the_end_of_a_claim_ends_an_answer():
    note = shared_cards._Note()
    token = shared_cards._note.set(note)
    try:
        at = review_claims.utc_now()
        state = dict(reviewClaims={"inspection/r-1": dict(owner="u", at=at.isoformat())})
        assert review_claims.active_claim(state, "inspection/r-1", at)
        assert note.personal and note.until == pytest.approx((at + review_claims.CLAIM_TTL).timestamp())
    finally:
        shared_cards._note.reset(token)


def test_today_has_places_and_a_walk_of_its_own():
    room = lambda path, query=b"": _room(dict(type="http", path=path, query_string=query, headers=[]))  # noqa: E731
    today = room("/api/v2/projects/p/review", b"summary=true&includeOtherProjects=true")
    assert today and today == room("/api/v2/projects/q/review", b"summary=true&includeOtherProjects=true")
    assert len({today, room("/api/v2/home"), room("/api/v2/projects")}) == 3
    assert room("/api/v2/projects/p/review") is None
    assert shared_cards.today_walk is not shared_cards._walks


def _room(scope):
    with record_wait.reading(scope) as page:
        return page.room


# ------------------------------------------------------------------ a preparation that failed

def test_the_cause_reaches_the_page_of_the_operation_and_an_attempt_that_succeeds_ends_it(plant, monkeypatch):  # noqa: F811
    files(plant, 1, 2, 3)
    write(plant, [photo(n, "재검") for n in (1, 2, 3)])
    whole(plant.project)
    folder = plant.directory.parent
    with ledger.connection(plant.directory) as db:
        db.execute("update mes.trend_lookup_fill set last=0,done=0")
        db.execute("create trigger mes.no_room before update on trend_lookup_fill begin select raise(abort,'no room'); end")
        db.commit()
    monkeypatch.setattr(trends, "FILL_CHUNK", 2)   # so that no request fills it by itself
    monkeypatch.setattr(trends, "FILL_SECONDS", .3)
    monkeypatch.setattr(trends, "RESCAN_SECONDS", .1)
    monkeypatch.setattr(review_queue.carried, "checking", lambda _: None)
    monkeypatch.setattr(review_queue.pass_stops, "starting", lambda _: False)

    def said():
        today = plant.api.get(plant.base + "/review", params=TODAY).raise_for_status().json()["unavailable"].get(plant.project["id"])
        listed = plant.api.get(plant.base + "/review")
        search = plant.api.get(plant.base + "/decision-search", params=dict(verdict="재검"))
        home = plant.api.get("/api/v2/home").raise_for_status().json()
        return (today, listed.json().get("code"), search.json().get("code"),
                [row["projectId"] for row in home["uncounted"]], [row["projectId"] for row in home["stoppedProjects"]])

    def named():
        status = plant.api.get(plant.base + "/operations-status").raise_for_status().json()
        return [row["step"] for row in status["backgroundFailures"]]

    mine = plant.project["id"]
    assert said() == ("records_preparing", "records_preparing", "records_preparing", [mine], [])
    stop = threading.Event()
    app = SimpleNamespace(state=SimpleNamespace(inspection_shutdown=stop, project_dir=folder.parent))
    thread = trends.start_filling(app)
    try:
        until(lambda: unstarted.step_failed(plant.directory, trends.FILLING))
        assert said() == ("unavailable", "storage_unavailable", "storage_unavailable", [], [mine])
        assert named() == ["이전 결정 기록 정리"]
        with ledger.connection(plant.directory) as db:
            db.execute("drop trigger mes.no_room")
            db.commit()
        until(lambda: not unstarted.step_failed(plant.directory, trends.FILLING))
        until(lambda: said() == (None, None, None, [], []))
        assert named() == []
    finally:
        stop.set()
        thread.join(30)
        unstarted.works(plant.directory, trends.FILLING)


def until(true, seconds=60):
    end = time.monotonic() + seconds
    while not true():
        assert time.monotonic() < end, "it did not happen"
        time.sleep(.05)


# ------------------------------------------------------------------ the files of the model

def test_a_decision_while_the_files_are_read_is_seen_before_the_warning_is_given(shipped):
    """The only photo with files that nobody can confirm is decided while they are read: the list asks for nothing any more."""
    case = shipped
    unnamed_files(case)
    assert warned(case) == UNCONFIRMED
    read, decided = model_binding.fingerprint, []

    def reads(*args):
        if not decided:
            decided.append(1)
            with ledger.connection(store.v2_dir(case.project)) as db:
                db.execute("delete from mes.trend_waiting where id=?", (case.id,))
                db.commit()
        return read(*args)

    case.monkeypatch.setattr(model_binding, "fingerprint", reads)
    assert "modelWarnings" not in queue(case) and decided


def test_what_an_earlier_inspection_says_is_read_again_only_after_a_change(shipped):
    case = shipped
    exits.without_model_files(case)
    case.record(lambda row: row.pop("passBasis"))
    whole(case.project)
    clock, asked, kept = at_rest.now, [], held_now.pass_stops.Stops._kept
    case.monkeypatch.setattr(at_rest, "now", lambda: clock() + 3 * 10**9)   # the files were left alone for three seconds
    held_now._in_inspections.clear()

    def reads(stops, run, pid):
        asked.append(pid)
        return kept(stops, run, pid)

    case.monkeypatch.setattr(held_now.pass_stops.Stops, "_kept", reads)
    assert [queue(case)["modelWarnings"] for _ in range(3)] == [{case.project["id"]: UNCONFIRMED}] * 3
    # The first time one photo speaks for its inspection. Then only the photo that waits is read, to say that it is this one.
    assert len(asked) == 4


def test_no_photo_leaves_the_list_with_a_record_of_an_earlier_version(shipped):
    case = shipped
    grow(case, 2, 4)
    before = sorted(item["id"] for item in queue(case)["items"])
    exits.without_model_files(case)
    case.record(lambda row: row.pop("passBasis"))
    whole(case.project)
    assert warned(case) == UNCONFIRMED
    assert sorted(item["id"] for item in queue(case)["items"]) == before and len(before) == 3


# ------------------------------------------------------------------ the bound of the watch

def test_the_watch_looks_again_after_a_time_whatever_the_files_say(make, monkeypatch):  # noqa: F811
    case = make(held_pass)
    directory, key = store.v2_dir(case.project), str(store.v2_dir(case.project))
    monkeypatch.setattr(drift_watch, "THROTTLE", 0)
    clock = at_rest.now
    monkeypatch.setattr(at_rest, "now", lambda: clock() + 3 * 10**9)
    for _ in range(3):
        drift_watch.tick(directory)
    begun, rest = time.monotonic(), drift_watch._REST[key]
    marks = at_rest.records(directory)
    assert 59 < rest[3] - begun < 121 and drift_watch._still(directory, marks, begun)
    signature, looks = drift_watch._signature, []
    monkeypatch.setattr(drift_watch, "_signature", lambda *args: looks.append(1) or signature(*args))
    drift_watch.tick(directory)
    assert not looks
    drift_watch._REST[key] = *rest[:3], time.monotonic()   # its time is over, and no file says anything else
    assert drift_watch.speaks(directory)   # what it said holds until the look is done
    drift_watch.tick(directory)
    assert looks == [1] and drift_watch._REST[key][3] > time.monotonic() + 59
    assert drift_watch.speaks(directory)
