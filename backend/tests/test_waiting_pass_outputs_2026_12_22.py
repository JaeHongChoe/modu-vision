"""A pass that waits for its second person leaves the product as a re-check, in every output: the decision notice
(also the one that waited in the retry queue), the search, the figures, the evaluation list, the label export and
the assistant. The cross-check of round five found the outputs that still said pass (R5-3, 4, 5, 9, 13, 16)."""
from __future__ import annotations

import csv
import io
import json
import sqlite3
import time
import zipfile
from contextlib import closing

import pytest

from backend.api.v2 import decision_records, drift, inspection, store
from backend.assistant.own_page import OwnPage
from backend.tests.test_api_v2 import png, server  # noqa: F401  (fixture)
from backend.tests.test_carried_decisions import ledger, photo, run_id, trends
from backend.tests.test_crosscheck_paths import watching  # noqa: F401  (fixture)
from backend.tests.test_crosscheck_verdict import (
    decide, goodbad, held_pass, passed, stand_in, stored_evaluation_pass, terminal, upload,  # noqa: F401
)
from backend.tests.test_crosscheck_verdict_second_2026_12_19 import line, reviewers, undo  # noqa: F401
from backend.tests.test_review_verdict_fixes_2026_12_18 import other_photo
from backend.tests.test_team_server import team  # noqa: F401  (fixture)
from backend.tests.test_verdict_enumeration import STATED

# The stops of a model's own pass are the subject: with the value closed they would hold for the lock alone.
pytestmark = pytest.mark.usefixtures("opened_release")

WAITS = ["second_check_pending"]


def percent(api, base, value, **more):
    api.put(base + "/review/settings", json={"secondCheckPercent": value, **more}).raise_for_status()


def first_pass(api, base, *, name="part.png"):
    run = upload(api, base, [name])
    summary = terminal(api, run)
    decide(api, run, summary, 1, "OK", 0, visibleMs=600).raise_for_status()
    return run, summary


def second_person(client, base, run, verdict="OK"):
    """The other person's own verdict on the first one's decision. An inspector is not told that one was given: they
    open the photo and decide it like any other (review guard, G7); a photo that reads as a reject, by changing it."""
    row, = [item for item in client.get(run + "/photos").raise_for_status().json()["items"] if item["id"] == 1]
    answer = decide(client, run, client.get(run).raise_for_status().json(), 1, verdict, row["decisionRevision"],
                    visibleMs=600, override=row["verdict"] != "REVIEW")
    assert answer.status_code == 200, answer.text


PERSONAL = {"actor", "reviewer", "by", "note", "visibleMs", "firstReviewer", "firstReviewedAt", "reviewers", "user", "who",
            "restored", "act", "regionHistory", "partCheck", "exceptionReason"}


def personal(value):
    """The fields of a notice, at any depth, that say who did something, what they wrote or how long they looked."""
    if isinstance(value, dict):
        return {key for key in value if key in PERSONAL}.union(*map(personal, value.values()))
    return set().union(*map(personal, value)) if isinstance(value, list) else set()


class Receiver:
    """The transport boundary: nothing is sent. ``status`` is what the receiver answers."""

    def __init__(self, monkeypatch, project):
        self.directory, self.status, self.sent, self.numbers = store.v2_dir(project), 204, [], []
        monkeypatch.setattr(decision_records.webhook_transport, "post", self.post)
        with decision_records.connection(self.directory) as db:
            db.execute("insert into mes.hook values (1, '', '')")

    def post(self, url, payload, headers):
        notice = json.loads(payload)
        assert not personal(notice), notice
        self.sent.append(notice)
        self.numbers.append(headers["X-Modu-Delivery-Id"])
        return self.status

    def deliver(self, *, due=False):
        if due:   # the wait before a retry is over
            with decision_records.connection(self.directory) as db:
                db.execute("update mes.outbox set due=0")
        decision_records.deliver(self.directory)

    def queued(self):
        with decision_records.connection(self.directory) as db:
            return [json.loads(b) for b, in db.execute("select body from mes.outbox order by id")]

    def attempts(self):
        with decision_records.connection(self.directory) as db:
            return db.execute("select outbox_id,attempt,http_status,error,kind from mes.delivery_attempts order by id").fetchall()

    def verdicts(self, run):
        return [n["verdict"] for n in self.sent if n.get("decisionId") == run_id(run) + "-1"]


@pytest.fixture
def receiver(reviewers, monkeypatch):
    return Receiver(monkeypatch, reviewers[3])


def test_the_pass_goes_out_once_when_the_second_person_agrees(reviewers, receiver):
    api, other, base, project = reviewers
    percent(api, base, 100)
    run, _ = first_pass(api, base)
    for _ in range(3):
        receiver.deliver()
    waiting = [n for n in receiver.sent if n["decisionId"] == run_id(run) + "-1"]
    assert waiting and {n["verdict"] for n in waiting} == {"재검"}
    assert waiting[-1]["humanVerdict"] is None and waiting[-1]["reasons"] == WAITS
    receiver.sent.clear()
    second_person(other, base, run)
    assert passed(api, run) == 1
    for _ in range(3):
        receiver.deliver()
    assert receiver.verdicts(run) == ["합격"] and receiver.sent[0]["humanVerdict"] == "OK"
    assert not receiver.queued()


def test_a_stop_between_the_queued_notice_and_the_agreement_sends_no_pass(reviewers, receiver):
    """The notice is queued before the agreement is committed. Without the commit it says what stands: a re-check."""
    api, _, base, project = reviewers
    percent(api, base, 100)
    run, _ = first_pass(api, base)
    receiver.deliver()
    receiver.sent.clear()
    decision_records.announce(receiver.directory, run_id(run) + "-1")
    receiver.deliver()
    assert receiver.verdicts(run) == ["재검"]


def test_a_second_persons_reject_never_sends_a_pass(reviewers, receiver):
    api, other, base, project = reviewers
    percent(api, base, 100)
    run, _ = first_pass(api, base)
    second_person(other, base, run, "NG")
    for _ in range(4):
        receiver.deliver()
    assert receiver.verdicts(run) and "합격" not in receiver.verdicts(run)


def test_a_queued_pass_is_rendered_again_from_what_stands_when_it_is_retried(reviewers, receiver):
    """A settled pass whose receiver was away. Before the retry the percentage draws it: it waits now."""
    api, _, base, project = reviewers
    run, _ = first_pass(api, base)
    receiver.status = 503
    receiver.deliver()
    assert receiver.verdicts(run)[-1] == "합격"
    assert [n["verdict"] for n in receiver.queued()][-1] == "합격"   # what was stored when it was queued
    percent(api, base, 100)
    assert photo(api, run)["secondCheck"] == "pending"
    receiver.sent.clear()
    receiver.status = 204
    receiver.deliver(due=True)
    assert receiver.verdicts(run) == ["재검"] and receiver.sent[0]["reasons"] == WAITS
    assert not receiver.queued()


def test_a_queued_pass_does_not_arrive_after_the_reject_that_replaced_it(reviewers, receiver):
    api, _, base, project = reviewers
    run, summary = first_pass(api, base)
    receiver.status = 503
    receiver.deliver()
    decide(api, run, summary, 1, "NG", 1, override=True).raise_for_status()
    receiver.sent.clear()
    receiver.status = 204
    for _ in range(3):
        receiver.deliver(due=True)
    assert receiver.verdicts(run) == ["불합격"]
    # The earlier notice was not sent, and the delivery record says why.
    dropped = [row for row in receiver.attempts() if row[3] == "superseded"]
    assert dropped and all(row[2] is None and row[4] == "decision" for row in dropped)
    shown = api.get(base + "/decision-webhook").raise_for_status().json()
    assert "superseded" in [a["error"] for a in shown["attempts"]] and shown["pendingCount"] == 0


def inspected_photo(directory, run):
    """The inspection file that a person's pass stands on, with its one photo."""
    folder = directory / "inspections" / run
    folder.mkdir(parents=True)
    with closing(sqlite3.connect(folder / "run.sqlite")) as db, db:
        db.execute("create table run(spec text)")
        db.execute("insert into run values(?)", (json.dumps(dict(mode="inspection", modelId="model", classes=["NG", "OK"])),))
        db.execute("create table photos(id integer primary key,name text,result text,decision text,reviewer text,reviewedAt text)")
        db.execute("insert into photos values(1,'part.png',?,'OK','first','2026-01-01T00:00:00+00:00')",
                   (json.dumps(dict(verdict="REVIEW", reason="low_confidence")),))


def around(path):
    """A project around a ledger of its own: a pass is only sent when its project can be asked."""
    project = dict(id="p", task="classification", project_dir=str(path))
    (path / "project.json").write_text(json.dumps(dict(id="p", task="classification")), encoding="utf-8")
    store.init_project(project)
    with store.transaction(project) as state:
        store.add_job(state, "model", "training", last_state="done")
    return store.v2_dir(project)


def test_webhook_retry_after_reject(tmp_path, monkeypatch):
    """X21 of the line PC cross-check: the pass fails, its correction is sent, then the pass is due again."""
    tmp_path = around(tmp_path)
    sent = []

    def post(url, data, headers):
        sent.append(json.loads(data))
        return 503 if len(sent) == 1 else 200

    monkeypatch.setattr(decision_records.webhook_transport, "post", post)
    said = dict(pid=1, revision=1, event="decision", previous=None, decision="OK", actor="first", at="2026-01-01T00:00:00+00:00")
    item = dict(decisionId="one-1", runId="one", rowId=1, source="run", time="2026-01-01T00:00:00+00:00", verdict="합격",
                humanVerdict="OK", pixels="p", overrideHistory=[said])   # a person's pass is only sent with who gave it
    inspected_photo(tmp_path, "one")   # a pass is only sent while its photo can be read
    with decision_records.connection(tmp_path) as db:
        db.execute("insert into mes.hook values(1,'','')")
        decision_records.save(db, item)
    decision_records.deliver(tmp_path)
    with decision_records.connection(tmp_path) as db:
        decision_records.save(db, dict(item, verdict="불합격", humanVerdict="NG",
                                       overrideHistory=[said, dict(said, revision=2, previous="OK", decision="NG")]))
        db.execute("update mes.outbox set due=? where attempts=1", (time.time() + 30,))
    decision_records.deliver(tmp_path)
    with decision_records.connection(tmp_path) as db:
        db.execute("update mes.outbox set due=0")
    decision_records.deliver(tmp_path)
    assert [n["verdict"] for n in sent] == ["합격", "불합격"]   # the old pass is not sent again, as anything
    assert sent[0]["noticeRevision"] < sent[1]["noticeRevision"]
    with decision_records.connection(tmp_path) as db:
        assert db.execute("select error from mes.delivery_attempts order by id desc").fetchone()[0] == "superseded"
        assert not db.execute("select 1 from mes.outbox").fetchone()


def test_no_number_leaves_the_queue_without_an_attempt_that_says_why(reviewers, receiver):
    """Two notices of one decision wait. A later one alone does not take the earlier one's place: each number that is gone was
    delivered, or has an attempt that says that it was superseded."""
    api, _, base, project = reviewers
    run, summary = first_pass(api, base)
    receiver.status = 503
    receiver.deliver()
    decide(api, run, summary, 1, "NG", 1, override=True).raise_for_status()

    def numbers():
        with decision_records.connection(receiver.directory) as db:
            return {row[0] for row in db.execute("select id from mes.outbox")}
    known, left = numbers(), {}
    assert len(known) > 1
    for status in (503, 204, 204, 204):
        receiver.status = status
        receiver.deliver(due=True)
        known |= numbers()
        gone = known - numbers()
        left = {number: [row for row in receiver.attempts() if row[0] == number and (row[2] == 204 or row[3] == "superseded")] for number in gone}
        assert all(len(rows) == 1 for rows in left.values()), left
    assert known == left.keys() and {row[3] for rows in left.values() for row in rows} == {None, "superseded"}


def test_a_notice_whose_answer_was_lost_waits_and_is_sent_again_under_its_number(reviewers, receiver, monkeypatch):
    """That the receiver has it proves nothing to the server: the row stays until an answer says so."""
    api, _, base, _ = reviewers
    run, summary = first_pass(api, base)
    decide(api, run, summary, 1, "NG", 1, override=True).raise_for_status()
    post = receiver.post

    def lost(*args):
        post(*args)
        raise TimeoutError
    monkeypatch.setattr(decision_records.webhook_transport, "post", lost)
    receiver.deliver(due=True)
    number, sent = receiver.numbers[-1], receiver.sent[-1]
    with decision_records.connection(receiver.directory) as db:
        assert db.execute("select attempts from mes.outbox where id=?", (int(number),)).fetchone()[0] >= 1
    monkeypatch.setattr(decision_records.webhook_transport, "post", post)
    receiver.deliver(due=True)
    assert receiver.numbers[-1] == number and receiver.sent[-1] == sent and not receiver.queued()


def test_a_correction_after_the_pass_left_has_a_higher_revision(reviewers, receiver, monkeypatch):
    """A reject confirmed while the pass is on the wire: nothing holds the project meanwhile (the reject is saved
    before the receiver answers), and the correction that follows outranks the pass."""
    api, _, base, project = reviewers
    run, summary = first_pass(api, base)
    did, post = run_id(run) + "-1", receiver.post

    def slow(url, payload, headers):
        if json.loads(payload).get("verdict") == "합격":
            decide(api, run, summary, 1, "NG", 1, override=True).raise_for_status()
        return post(url, payload, headers)

    monkeypatch.setattr(decision_records.webhook_transport, "post", slow)
    for _ in range(4):
        receiver.deliver()
    sent = [n for n in receiver.sent if n["decisionId"] == did]
    assert [n["verdict"] for n in sent] == ["합격", "불합격"]
    assert sent[0]["noticeRevision"] < sent[1]["noticeRevision"]
    assert max(sent, key=lambda n: n["noticeRevision"])["verdict"] == "불합격"


def test_one_revision_never_says_two_things(reviewers, receiver):
    """The receiver may have taken a pass whose answer was lost. The retry says re-check, so it outranks it; a
    retry that says the same keeps its revision."""
    api, _, base, _ = reviewers
    first_pass(api, base)
    receiver.status = 503
    receiver.deliver()
    receiver.deliver(due=True)
    percent(api, base, 100)
    receiver.deliver(due=True)
    one, two, three = [n for n in receiver.sent if n["verdict"] in ("합격", "재검")][-3:]
    assert [n["verdict"] for n in (one, two, three)] == ["합격", "합격", "재검"]
    assert one["noticeRevision"] == two["noticeRevision"] < three["noticeRevision"]


def test_revisions_go_on_after_the_ledger_was_restored(tmp_path, monkeypatch):
    """A restored ledger has lost the last revisions. The next one still outranks what the receiver has."""
    monkeypatch.setattr(decision_records.webhook_transport, "post", lambda *args: 204)
    with decision_records.connection(tmp_path) as db:
        db.execute("insert into mes.hook values(1,'','')")
        first = decision_records._new_revision(db, "one")
        second = decision_records._new_revision(db, "one")
        assert second > first
        db.execute("delete from mes.decision_revisions")
    time.sleep(.01)
    with decision_records.connection(tmp_path) as db:
        assert decision_records._new_revision(db, "one") > second


def test_an_outbox_of_an_earlier_version_is_ordered_too(tmp_path, monkeypatch):
    """Its rows have no revision and its table no column for one. One notice goes out, with what stands."""
    import sqlite3

    sent = []
    monkeypatch.setattr(decision_records.webhook_transport, "post",
                        lambda url, data, headers: sent.append(json.loads(data)) or 204)
    old, new = (dict(decisionId="one", time="2026-01-01T00:00:00+00:00", verdict=v) for v in ("합격", "불합격"))
    db = sqlite3.connect(tmp_path / decision_records.FILE)
    with db:
        db.execute("create table decisions(id text primary key, at text, body text)")
        db.execute("create table hook(id integer primary key, url text, secret text)")
        db.execute("create table outbox(id integer primary key autoincrement, body text, attempts integer default 0, "
                   "due real default 0)")
        db.execute("insert into hook values(1,'','')")
        db.execute("insert into decisions values('one',?,?)", (new["time"], json.dumps(new, ensure_ascii=False)))
        db.executemany("insert into outbox(body) values(?)", [(json.dumps(b, ensure_ascii=False),) for b in (old, new)])
    db.close()
    for _ in range(3):
        decision_records.deliver(tmp_path)
    assert [n["verdict"] for n in sent] == ["불합격"] and sent[0]["noticeRevision"]


def test_a_line_pass_goes_out_only_as_a_resend_would_be_answered(reviewers, line, receiver, monkeypatch):
    """The notice of a line pass asks ``line_inference.current_answer``: what makes a resend a re-check makes the
    notice one, also when nothing was stored for it."""
    from backend.api.v2 import line_inference

    api, _, base, _ = reviewers
    with decision_records.connection(receiver.directory) as db:
        db.execute("delete from mes.outbox")
    decision_records.announce(receiver.directory, "line-pass")
    asked = []

    def unconfirmed(project, first, **_):
        asked.append(first["decisionId"])
        return dict(first, verdict="재검", reasons=["answer_unconfirmed"], reasonDetails=[])

    with monkeypatch.context() as patch:
        patch.setattr(line_inference, "current_answer", unconfirmed)
        receiver.deliver()
    assert asked == ["line-pass"]
    assert [(n["verdict"], n["reasons"]) for n in receiver.sent] == [("재검", ["answer_unconfirmed"])]


def test_a_line_pass_is_not_notified_while_a_resend_of_it_is_refused(reviewers, line, receiver, monkeypatch):
    """A resend of the model's own pass is refused once a new request could not pass automatically. The notice
    that is retried then says re-check, under a higher revision than the pass that may have arrived."""
    from backend.api.v2 import line_inference

    _, send = line
    with decision_records.connection(receiver.directory) as db:
        db.execute("delete from mes.outbox")
    decision_records.announce(receiver.directory, "line-pass")
    receiver.status = 503
    receiver.deliver()
    monkeypatch.setattr(line_inference, "automatic_pass_held", lambda *args: "pass_candidate_held")
    refused = send().raise_for_status().json()
    assert (refused["verdict"], refused["reasons"]) == ("재검", ["pass_candidate_held"])
    receiver.status = 204
    receiver.deliver(due=True)
    one, two = receiver.sent
    assert (one["verdict"], two["verdict"], two["reasons"]) == ("합격", "재검", ["pass_candidate_held"])
    assert one["noticeRevision"] < two["noticeRevision"]


def test_an_automatic_line_pass_under_no_hold_is_notified_as_a_pass(reviewers, line, receiver):
    """Guarantee for the merge with the drift watch: with nothing held, the notice says 합격, at the first attempt
    and at a retry."""
    with decision_records.connection(receiver.directory) as db:
        db.execute("delete from mes.outbox")
    decision_records.announce(receiver.directory, "line-pass")
    receiver.status = 503
    receiver.deliver()
    receiver.status = 204
    receiver.deliver(due=True)
    assert [n["verdict"] for n in receiver.sent if n.get("decisionId") == "line-pass"] == ["합격", "합격"]


def test_an_automatic_line_pass_under_a_hold_is_never_notified_as_a_pass(reviewers, line, receiver):
    """The other half: while the drift watch holds the model, the queued notice of its pass says 재검 and why."""
    from backend.tests.test_drift_hold_paths import hold

    _, _, _, project = reviewers
    with decision_records.connection(receiver.directory) as db:
        db.execute("delete from mes.outbox")
    decision_records.announce(receiver.directory, "line-pass")
    hold(project)
    receiver.deliver()
    assert [(n["verdict"], n["reasons"]) for n in receiver.sent if n.get("decisionId") == "line-pass"] == [
        ("재검", ["drift_hold"])]


def test_the_folder_of_a_copy_is_one_decision_that_takes_further_conditions(monkeypatch):
    """Guarantee for the branches that add a condition: a named entry of ``pass_stops.CONDITIONS`` decides for both
    kinds of copy, a pass is the only folder that is changed, and a sorted class is never asked."""
    from backend.api.v2 import copy_verdict, pass_stops

    class Stops:
        """The question as a copy asks it, with the conditions of the list that need no project."""
        def photo(self, recipe, item, details, run, *, waiting, unread):
            by = "repeated" if details.get("sourceRun") else "person" if item["decision"] else "own"
            given = pass_stops.Pass("photo", by, waiting=waiting)
            return "a stop" if by != "person" else next((found for condition in pass_stops.CONDITIONS if (
                condition.name in ("second_person", "a later one")) and (found := condition.ask(self, given))), None)

    def now(mode="inspection", **more):
        return copy_verdict.Moment(**{**dict(run="run", recipe=dict(mode=mode, modelId="model"), state={},
                                             waiting=frozenset(), stops=Stops()), **more})

    photo, own = dict(id=1, decision="OK", verdict="REVIEW"), dict(id=1, decision=None, verdict="OK")
    decide_copy = copy_verdict.copy_verdict
    assert decide_copy("합격", photo, {}, now()) == ("합격", None)
    assert decide_copy("합격", photo, {}, now(waiting=frozenset([1]))) == ("재검", "second_check_pending")
    assert decide_copy("합격", own, {}, now()) == ("재검", "a stop")
    assert decide_copy("합격", photo, dict(sourceRun="earlier"), now()) == ("재검", "a stop")
    monkeypatch.setattr(pass_stops, "CONDITIONS", (*pass_stops.CONDITIONS, pass_stops.Condition(
        "a later one", frozenset([("photo", "person")]), lambda stops, given: "region")))
    assert decide_copy("합격", photo, {}, now()) == ("재검", "region")
    assert decide_copy("불합격", photo, {}, now()) == ("불합격", None)
    assert decide_copy("합격", photo, {}, now("sorting")) == ("합격", None)
    # No project to ask is no pass: what cannot be asked is not "nothing in the way".
    assert decide_copy("합격", photo, {}, now(state=None, stops=None)) == ("재검", pass_stops.UNREADABLE)


def test_listings_read_a_line_pass_through_the_derivation_of_a_resend(reviewers, line, monkeypatch):
    """A state that ``verdicts.line`` gives a stored line pass reaches the decision list and its files."""
    from backend.api.v2 import verdicts

    api, _, base, _ = reviewers
    assert ledger(api, base)["line-pass"]["verdict"] == "합격"
    real = verdicts.line

    def unconfirmed(item, **facts):
        out = real(item, **facts)
        return dict(out, verdict="재검", reasons=["answer_unconfirmed"]) if out["verdict"] == "합격" else out

    monkeypatch.setattr(verdicts, "line", unconfirmed)
    row = ledger(api, base)["line-pass"]
    assert (row["verdict"], row["reasons"]) == ("재검", ["answer_unconfirmed"])
    monkeypatch.setattr(verdicts, "line", lambda item, **facts: dict(unconfirmed(item, **facts), reasons=[]))
    assert ledger(api, base)["line-pass"]["verdict"] == "재검"   # also when it gives no reason
    text = api.get(base + "/decisions", params={"format": "csv"}).raise_for_status().text
    row, = [row for row in csv.DictReader(io.StringIO(text.removeprefix("\ufeff"))) if row["판정 번호"] == "line-pass"]
    assert [heading for heading, cell in row.items() if cell == "합격"] == ["당시 판정"]   # nowhere but in the history


def test_a_queued_pass_without_a_record_is_dropped_and_a_reject_is_still_sent(server, monkeypatch):
    app, api = server
    _, base, project = goodbad(app, api, "기록이 없는 통보")
    receiver = Receiver(monkeypatch, project)
    with decision_records.connection(receiver.directory) as db:
        for did, verdict in (("gone-1", "합격"), ("gone-2", "불합격")):
            db.execute("insert into mes.outbox(body) values(?)",
                       (json.dumps(dict(decisionId=did, verdict=verdict, humanVerdict="OK")),))
    for _ in range(3):
        receiver.deliver()
    assert [n["verdict"] for n in receiver.sent] == ["불합격"]
    assert ("record_missing", "decision") in [(row[3], row[4]) for row in receiver.attempts()]
    assert not receiver.queued()


def test_a_notice_waits_while_the_records_are_being_checked(reviewers, receiver, monkeypatch):
    api, _, base, project = reviewers
    run, _ = first_pass(api, base)
    with monkeypatch.context() as upgrade:
        upgrade.setattr("backend.api.v2.carried.checking", lambda project: True)
        receiver.deliver()
        assert not receiver.sent and receiver.queued()
    receiver.deliver(due=True)
    assert receiver.verdicts(run)[-1] == "합격"


def test_search_pages_do_not_lose_or_repeat_a_waiting_pass(reviewers):
    api, other, base, _ = reviewers
    percent(api, base, 100)
    runs = [first_pass(api, base, name=f"part-{i}.png")[0] for i in range(3)]
    second_person(other, base, runs[1])
    ids = [run_id(run) + "-1" for run in runs]

    def search(client, verdict):
        found, after = [], None
        while True:
            params = dict(verdict=verdict, limit=1, **({"after": after} if after else {}))
            page = client.get(base + "/decision-search", params=params).raise_for_status().json()
            assert {row["verdict"] for row in page["items"]} <= {verdict}
            found += [row["decisionId"] for row in page["items"]]
            after = page["nextCursor"]
            if after is None:
                return found

    assert search(api, "합격") == [ids[1]]
    assert sorted(search(api, "재검")) == sorted([ids[0], ids[2]])
    # The second person does not know yet what the first one decided, and is not told through the search either.
    assert sorted(search(other, "재검")) == sorted([ids[0], ids[2]])
    assert not {ids[0], ids[2]} & set(search(other, "합격"))


def test_figures_count_a_held_pass_that_waits_as_open(reviewers):
    api, other, base, _ = reviewers
    percent(api, base, 100)
    run, _ = first_pass(api, base)
    day = api.get(base + "/operation-day").raise_for_status().json()

    def hold():
        return api.get(base + "/operation-trends").raise_for_status().json()["hold"]

    assert trends(api, base)["passed"] == 0
    before = hold()
    assert before["confirmedPass"] == 0 and before["open"] == before["held"] == 1, before
    assert api.get(base + "/decision-summary", params={k: day[k] for k in ("start", "end")}).json()["passed"] == 0
    second_person(other, base, run)
    after = hold()
    assert after["confirmedPass"] == 1 and after["open"] == 0 and trends(api, base)["passed"] == 1, after


def test_the_drift_report_reads_a_waiting_pass_as_a_review(reviewers):
    api, other, base, project = reviewers
    percent(api, base, 100)
    run, _ = first_pass(api, base)
    from datetime import datetime, timezone

    zone = drift.server_zone()
    today = datetime.now(timezone.utc).astimezone(zone).date()

    def row():
        with decision_records.connection(store.v2_dir(project)) as db:
            found, = drift.day_rows(db, today, "model", store.v2_dir(project), {}, zone, store.metadata(project)[0])
        return found["verdict"], found["humanVerdict"]

    assert row() == ("재검", None)
    second_person(other, base, run)
    assert row() == ("합격", "OK")


@pytest.mark.parametrize("verdict", ["OK", "NG"])
def test_the_evaluation_list_takes_a_decision_only_after_both_people(reviewers, verdict):
    api, other, base, project = reviewers
    percent(api, base, 100)
    run = upload(api, base, ["part.png"])
    summary = terminal(api, run)
    decide(api, run, summary, 1, verdict, 0, visibleMs=600).raise_for_status()
    did = run_id(run) + "-1"
    body = dict(decisionIds=[did], decisionRevisions={did: 1})
    refused = api.post(base + "/field/holdout", json=body)
    assert refused.status_code == 409 and refused.json()["code"] == "second_check_pending", refused.text
    assert refused.json()["message"] == "평가 목록 1번 사진은 두 사람 확인을 마친 뒤에 고정할 수 있습니다."
    assert not store.read_state(project).get("fieldHoldout")
    second_person(other, base, run, verdict)
    assert api.post(base + "/field/holdout", json=body).raise_for_status().json() == {"count": 1}
    truth, = store.read_state(project)["fieldHoldout"].values()
    assert truth["decision"] == verdict


def test_a_frozen_photo_drawn_afterwards_is_no_verified_truth(reviewers):
    api, other, base, project = reviewers
    run, _ = first_pass(api, base)
    did = run_id(run) + "-1"
    api.post(base + "/field/holdout", json=dict(decisionIds=[did], decisionRevisions={did: 1})).raise_for_status()

    def summary():
        return api.get(base + "/field").raise_for_status().json()["holdout"]

    before = summary()
    percent(api, base, 100)
    assert photo(api, run)["secondCheck"] == "pending"
    during = summary()
    assert during["unverified"] == before["unverified"] + 1, (before, during)
    second_person(other, base, run)
    assert summary() == before


def annotations(api, base, pid):
    with zipfile.ZipFile(io.BytesIO(api.get(base + "/label-exports/coco").raise_for_status().content)) as archive:
        record = json.loads(archive.read("annotations.json"))
    image, = [i for i in record["images"] if i["photoId"] == pid]
    names = {c["id"]: c["name"] for c in record["categories"]}
    return bool(image["reviewed"]), [names[a["category_id"]] for a in record["annotations"] if a["image_id"] == image["id"]]


def test_a_field_candidate_is_an_annotation_only_once_a_person_approved_it(reviewers):
    """The decision itself is settled (no second check): the label proposed from it still is nobody's label."""
    api, _, base, project = reviewers
    run, _ = first_pass(api, base)
    did = run_id(run) + "-1"
    sent = api.post(base + "/field/candidates", json=dict(decisionId=did, decisionRevision=1)).raise_for_status().json()
    assert sent["pendingReview"] and sent["proposedLabel"] == "OK"
    assert annotations(api, base, sent["photoId"]) == (False, [])
    revision = store.read_state(project)["photos"][sent["photoId"]].get("revision", 0)
    api.patch(base + "/photos/" + sent["photoId"], json=dict(label="OK", revision=revision)).raise_for_status()
    assert annotations(api, base, sent["photoId"]) == (True, ["OK"])


def test_a_waiting_pass_is_no_field_candidate(reviewers):
    api, other, base, _ = reviewers
    percent(api, base, 100)
    run, _ = first_pass(api, base)
    body = dict(decisionId=run_id(run) + "-1", decisionRevision=1)
    refused = api.post(base + "/field/candidates", json=body)
    assert refused.status_code == 409 and refused.json()["code"] == "second_check_pending", refused.text
    second_person(other, base, run)
    api.post(base + "/field/candidates", json=body).raise_for_status()


def test_the_summary_kept_of_a_deleted_inspection_does_not_say_pass(reviewers):
    api, _, base, _ = reviewers
    percent(api, base, 100)
    run, _ = first_pass(api, base)
    assert passed(api, run) == 0
    api.post(run + "/archive").raise_for_status()
    api.delete(run).raise_for_status()
    kept, = api.get(base + "/inspections", params={"archive": "deleted"}).raise_for_status().json()["items"]
    assert kept["id"] == run_id(run) and kept["counts"].get("OK", 0) == 0 and kept["counts"]["REVIEW"] == 1, kept
    assert kept.get("secondChecks") is None and kept["reviewCount"] == 1
    assert kept.get("unconfirmedPassCount") is None


def test_pausing_a_live_inspection_does_not_answer_with_the_waiting_pass(watching):
    """The answer replaces the summary on the screen, so it follows the same rule as the status."""
    from backend.tests.test_crosscheck_paths import until

    api, base, project, start, drop, copies = watching
    run = start()
    drop("part.png", 200)
    until(lambda: api.get(run).json()["processed"] == 1)
    percent(api, base, 100)
    decide(api, run, api.get(run).json(), 1, "OK", 0, override=True).raise_for_status()
    assert photo(api, run)["secondCheck"] == "pending"
    for action in ("pause", "resume"):
        answer = api.post(run + "/watch/" + action).raise_for_status().json()
        assert answer["counts"].get("OK", 0) == 0 and answer["counts"]["REVIEW"] == 1, answer["counts"]


def preview(core, tool, target, user=None):
    from backend.assistant.decision_preview import decision_preview

    return decision_preview(core, user, tool, target)["review"]


def target_of(base, run, summary, revision, **more):
    return dict(project_id=base.rsplit("/", 1)[1], jid=run_id(run), pid=1, revision=revision,
                policyRevision=summary["policyRevision"], **more)


def test_the_approval_card_says_what_the_server_does(server, monkeypatch):
    """Of an inspected photo: each card is compared with what the server left after the same request."""
    app, api = server
    _, base, _ = goodbad(app, api, "승인 내용과 결과")
    stand_in(monkeypatch, held_pass)
    for value in (0, 100):
        percent(api, base, value)
        run = other_photo(api, base, value + 1)   # a picture of its own: nothing else is said of it
        summary = terminal(api, run)
        asked = target_of(base, run, summary, 0, override=False, decision="OK", closureReason=None)
        with pytest.raises(OwnPage):   # R148: a pass has no card
            preview(app, "review_inspection", asked)
        decide(api, run, summary, 1, "OK", 0).raise_for_status()
        assert (photo(api, run).get("secondCheck") == "pending") is (value == 100)
        card = preview(app, "undo_inspection", target_of(base, run, summary, 1))
        assert "waitsForSecond" not in card   # nothing stands behind the first decision
        decide(api, run, summary, 1, "NG", 1, override=True).raise_for_status()
        card = preview(app, "undo_inspection", target_of(base, run, summary, 2))
        undo(api, run, summary, 2).raise_for_status()
        # No undo brings a pass back (C2), whatever the second check: a pass has to be stated again.
        assert passed(api, run) == 0 and photo(api, run)["needsReview"]
        assert card["reviewAfterUndo"] and "waitsForSecond" not in card, card


def test_the_approval_card_of_a_line_photo_says_what_the_server_does(reviewers, line, team):
    api, other, base, project = reviewers
    url, _ = line
    core = team[0].state.core
    admin = next(user for user in team[0].state.accounts.users() if user["username"] == "admin")
    percent(api, base, 100)
    did = "line-pass"

    def card(revision, verdict):
        return preview(core, "confirm_line", dict(project_id=base.rsplit("/", 1)[1], decision_id=did,
                                                  revision=revision, verdict=verdict), admin)

    def stands():
        return ledger(api, base)[did]

    # A pass over an answer that already was a pass is not drawn: the photo is rejected first. The card never takes
    # a pass on a line photo that was not kept, so that one is stated on the review screen.
    api.put(url, json=dict(revision=0, verdict="NG")).raise_for_status()
    api.put(url, json=dict(revision=1, verdict="OK", **STATED)).raise_for_status()
    row = stands()
    assert row["verdict"] == "재검" and row["secondCheck"] == "pending", row
    said = card(2, "NG")
    assert "waitsForSecond" not in said
    api.put(url, json=dict(revision=2, verdict="NG")).raise_for_status()
    said = card(3, None)
    api.put(url, json=dict(revision=3, verdict=None)).raise_for_status()
    row = stands()
    # Ruling of 2026-12-23: after an undo the person has no statement on the photo. Their earlier pass does not wait for
    # a second person again (before: it did, and the card said so); it has to be stated again.
    assert "waitsForSecond" not in said and said["initial"] == "REVIEW", said
    assert row["verdict"] == "재검" and row.get("secondCheck") != "pending", row
    api.put(url, json=dict(revision=4, verdict="OK", **STATED)).raise_for_status()
    assert stands()["secondCheck"] == "pending"


def test_the_approval_card_of_a_line_undo_does_not_promise_a_pass_that_is_held(reviewers, line, team):
    """Rule 6 of ``verdicts``: the undo of a later reject brings no pass back, the second check off or on."""
    api, _, base, _ = reviewers
    url, _ = line
    admin = next(user for user in team[0].state.accounts.users() if user["username"] == "admin")
    api.put(url, json=dict(revision=0, verdict="NG")).raise_for_status()
    api.put(url, json=dict(revision=1, verdict="OK", **STATED)).raise_for_status()
    api.put(url, json=dict(revision=2, verdict="NG")).raise_for_status()

    def card():
        return preview(team[0].state.core, "confirm_line", dict(
            project_id=base.rsplit("/", 1)[1], decision_id="line-pass", revision=3, verdict=None), admin)

    assert card()["initial"] == "REVIEW"
    percent(api, base, 100)
    said = card()
    api.put(url, json=dict(revision=3, verdict=None)).raise_for_status()
    row = ledger(api, base)["line-pass"]
    assert (row["verdict"], said["initial"], said["recordedAs"]) == ("재검", "REVIEW", "undo"), (row, said)


def test_the_assistant_reads_out_the_verdict_that_stands():
    """``inspection_results`` as the assistant gets it: never the model's pass where a person's decision waits,
    was withdrawn or is a reject."""
    from backend.assistant.runtime import standing_verdicts

    rows = [
        dict(verdict="OK", decision=None),
        dict(verdict="REVIEW", decision="REVIEW", recordedVerdict="OK", secondCheck="pending"),   # as every photo is given
        dict(verdict="NG", decision="REVIEW", recordedVerdict="OK", secondCheck="unmatched"),
        dict(verdict="OK", decision="OK", secondCheck="agreed"),
        dict(verdict="OK", decision="NG"),
        dict(verdict="OK", decision="OK", needsReview=True),
        dict(verdict="REVIEW", decision="NG", closureReason="파손"),
        dict(verdict="REVIEW", decision="OK", prediction="OK"),   # a class named OK in a sorting run
        dict(verdict=None, decision="OK", prediction="OK"),
        dict(verdict="REVIEW", decision="OK", prediction="OK", appliedNormalLabel="OK"),   # judged as pass or fail
    ]
    shown = [{k: r[k] for k in ("verdict",) if r[k]} for r in rows]
    standing_verdicts(shown, rows)
    assert [r.get("verdict") for r in shown] == ["OK", "REVIEW", "REVIEW", "OK", "NG", "REVIEW", "NG", "REVIEW", None, "OK"]
