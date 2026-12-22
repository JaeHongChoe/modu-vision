"""The one rule of a second person's view (``reader_view.visible``) and the fact stored with a second opinion
(``access.unaware``), each on its own, and the exits that no other file compares before and after a first opinion."""
import sqlite3
from contextlib import closing
from types import SimpleNamespace

import pytest

from backend.api.v2 import access, decision_records, live_copies, reader_view, review_claims, store
from backend.api.v2.reader_view import PENDING, SETTLED, Entry, visible
from backend.tests.test_api_v2 import server  # noqa: F401  (fixture)
from backend.tests.test_crosscheck_verdict import decide, project_of, terminal, upload
from backend.tests.test_review_claude_guard_2026_12_22 import selected_run
from backend.tests.test_team_server import login, team  # noqa: F401  (fixture)


def entry(rev, actor, mark=None, event="decision", decision="NG"):
    return Entry(rev, event, None, decision, actor, f"2026-01-01T00:00:{rev:02d}", mark)


def weigh(item):
    if item.mark == "waits":
        return PENDING, None
    return (SETTLED, item.at) if item.mark == "settled" else (None, None)


@pytest.mark.parametrize("history,shown", [
    ([], []),
    ([entry(1, "first", "waits")], []),
    ([entry(1, "reader", "waits")], [1]),                                             # the own waiting opinion
    ([entry(1, "server"), entry(2, "first", "waits")], [1]),
    ([entry(1, "first", "settled"), entry(2, "first", "waits")], [1]),
    ([entry(1, "first", "waits"), entry(2, "first", event="undo", decision=None)], []),  # taken back stays hidden
    ([entry(1, "first", "waits"), entry(2, "third", event="note")], []),              # whatever follows it, too
    ([entry(1, "first", "waits"), entry(2, "server", event="hold")], [2]),            # what the server did is told
    ([entry(1, "first", "waits"), entry(2, "reader", "waits")], [2]),
    ([entry(1, "first", "waits"), entry(2, "first", event="undo"), entry(3, "third", "settled")], [1, 2, 3]),
    ([entry(1, "first", "waits"), entry(2, "third", "settled"), entry(3, "first", "waits")], [1, 2]),
])
def test_what_a_hidden_reader_sees_of_a_history(history, shown):
    kept, hidden, times = visible(history, "reader", weigh)
    assert [item.rev for item in kept] == shown
    assert sorted(item.rev for item in [*kept, *hidden]) == [item.rev for item in history]
    settled = max((item.rev for item in history if item.mark == "settled"), default=0)
    # What was hidden first is known only since the decision that settled it.
    late = {item.rev for item in history if item.rev < settled and item.actor != "reader" and item.mark != "settled"}
    assert set(times) == late and all(at == entry(settled, "").at for at in times.values())


READER = dict(id="r", username="reader", administrator=False)
FIRST = "2026-01-10T00:00:00+00:00"
BEFORE, AFTER = "2026-01-05T00:00:00+00:00", "2026-01-15T00:00:00+00:00"


def given(*history, seen=None, kind="inspection", roles="inspector", **state):
    state = dict(dict(secondCheckPercent=100, projectRoles={"r": roles}, accessHistory=[
        dict(event="assign", userId="r", role="inspector", at="2026-01-01T00:00:00+00:00"), *history]), **state)
    first = Entry(1, "decision", None, "NG", "first", FIRST)
    seen = seen or SimpleNamespace(hidden=[first], kept=[], waiting=first)
    return access.unaware(state, READER, seen, "run-1", kind=kind)


def test_a_second_opinion_given_without_the_first_is_recorded_as_such():
    assert given() is True
    assert given(kind=None) is True
    assert given(dict(event="assign", userId="r", role="manager", at="2026-01-02T00:00:00+00:00"),
                 dict(event="assign", userId="r", role="inspector", at=BEFORE)) is True
    assert given(dict(event="assign", userId="other", role="manager", at=AFTER)) is True
    assert given(dict(event="second_check_percent", previous=0, percent=100, at=BEFORE)) is True


def own(at):
    first = Entry(1, "decision", None, "NG", "first", FIRST)
    return SimpleNamespace(hidden=[first], kept=[Entry(2, "decision", None, "OK", "reader", at)], waiting=first)


@pytest.mark.parametrize("case", [
    dict(roles="manager"),
    dict(history=[dict(event="assign", userId="r", role="manager", at=BEFORE),
                  dict(event="assign", userId="r", role="inspector", at=AFTER)]),
    dict(history=[dict(event="assign", userId="r", role="manager", at=AFTER),
                  dict(event="assign", userId="r", role="inspector", at="2026-01-16T00:00:00+00:00")]),
    dict(history=[dict(event="second_check_blind", at=AFTER)]),
    dict(history=[dict(event="transfer_ownership", previous="reader", owner="other", at=AFTER)]),
    dict(history=[dict(event="second_check_percent", previous=0, percent=100, at=AFTER)]),
    dict(secondCheckBlind=False),
    dict(seen=own(AFTER)),
    dict(seen=SimpleNamespace(hidden=[], kept=[], waiting=None)),
], ids=["manager", "manager then", "manager between", "setting changed", "owner between", "drawn later", "not hidden",
        "answered before", "nothing hidden"])
def test_a_second_opinion_that_could_know_the_first_is_not_recorded_as_given_without_it(case):
    assert given(*case.pop("history", ()), **case) is False


def test_an_answer_before_the_first_opinion_does_not_count_against_it():
    assert given(seen=own(BEFORE)) is True


def test_a_shortened_record_of_access_changes_proves_nothing(monkeypatch):
    monkeypatch.setattr(access, "HISTORY_LIMIT", 1)
    late = [dict(event="assign", userId="other", role="viewer", at=AFTER)]
    assert given(accessHistory=late) is False
    assert given(accessHistory=[dict(late[0], at=BEFORE)]) is True


def test_a_percentage_of_an_earlier_version_reads_as_a_check_that_was_on():
    """The check is off or covers every pass (C3): a stored 30 already asked for a second person of every decision."""
    for number in range(1, 40):
        first = Entry(number, "decision", None, "NG", "first", FIRST)
        for previous in (30, 100, 0):
            changed = dict(event="second_check_percent", previous=previous, percent=100, at=AFTER)
            assert given(changed, seen=SimpleNamespace(hidden=[first], kept=[], waiting=first)) is (previous != 0)


@pytest.fixture()
def first_opinion(team, monkeypatch):
    app, api = team
    api.headers.update(login(api, "admin"))
    base, run, summary = selected_run(app, api, monkeypatch, "출구")

    def by(name):
        api.headers.update(login(api, name))

    def give():
        by("admin")
        decide(api, run, summary, 1, "OK", 0).raise_for_status()
    return app, api, base, run, by, give, summary


def test_a_pass_copy_taken_back_is_listed_only_for_who_may_know_the_decision(first_opinion):
    app, api, base, run, by, give, _ = first_opinion
    give()
    project = project_of(app.state.core, base.rsplit("/", 1)[1])
    jid = run.rsplit("/", 1)[1]
    with decision_records.connection(store.v2_dir(project)) as db:
        names = [row[1] for row in db.execute("pragma mes.table_info(live_copy_returns)")]
        values = dict(run=jid, pid=1, name="a.png", photo="a.png", folder="합격", state=live_copies.MISSING, at=AFTER, upgrade=0)
        used = [name for name in names if name in values]
        db.execute(f"insert into mes.live_copy_returns({','.join(used)}) values({','.join('?' * len(used))})",
                   [values[name] for name in used])
        db.commit()
    issues = lambda: api.get(base + "/operations-status").raise_for_status().json()["passCopyIssues"]  # noqa: E731
    assert issues()["missing"] == 1
    by("member")
    assert issues() is None


def test_the_disk_use_an_inspector_reads_does_not_grow_with_a_decision(first_opinion):
    app, api, base, run, by, give, _ = first_opinion
    used = lambda: sum(api.get(base + "/disk-usage").raise_for_status().json()["bytes"].values())  # noqa: E731
    by("member")
    before = used()
    project = project_of(app.state.core, base.rsplit("/", 1)[1])
    path, = store.v2_dir(project).rglob(run.rsplit("/", 1)[1] + "/run.sqlite")
    with closing(sqlite3.connect(path)) as db, db:  # a store that grew by far more than one decision
        db.execute("create table filler(body blob)")
        db.execute("insert into filler values(zeroblob(3000000))")
    assert used() - before < 1_000_000
    by("admin")
    assert used() - before > 2_000_000


def test_the_view_is_not_used_where_nothing_is_hidden(first_opinion):
    """A manager and a project that shows first decisions read the stored record itself. A pass that waits for its
    second person is a re-check now, and what the first person said stands beside it."""
    _, api, base, run, by, give, _ = first_opinion
    give()

    def read():
        row, = api.get(run + "/photos").raise_for_status().json()["items"]
        return row["decision"], row.get("recordedVerdict"), row["decisionRevision"]

    assert read() == ("REVIEW", "OK", 1)
    by("member")
    assert read() == (None, None, 0)
    by("admin")
    api.put(base + "/review/settings", json=dict(secondCheckPercent=100, secondCheckBlind=False)).raise_for_status()
    by("member")
    assert read() == ("REVIEW", "OK", 1)


@pytest.mark.parametrize("verdict", ["OK", "NG"])
def test_the_ordinary_answer_of_a_hidden_reader_is_the_second_opinion_and_says_so(first_opinion, verdict):
    _, api, base, run, by, give, summary = first_opinion
    give()
    by("member")
    decide(api, run, summary, 1, verdict, 0).raise_for_status()
    by("admin")
    if verdict == "OK":
        assert api.get(run).json()["secondChecks"] == dict(pending=0, agreed=1, disagreed=0, unmatched=0)
        row, = api.get(run + "/photos").json()["items"]
        assert row["secondOpinionBasis"] == "hidden"
        return
    disputed, = api.get(base + "/review/disagreements").json()["items"]  # back to undecided, for a third look
    assert disputed["firstOpinionHidden"] is True, disputed
    assert api.get(run).json()["reviewCount"] == 1


def test_a_page_of_decisions_reads_the_project_state_as_often_as_one_row_does(first_opinion, monkeypatch):
    _, api, base, _, by, give, _ = first_opinion
    give()
    terminal(api, upload(api, base, ["b.png", "c.png", "d.png"]))
    read, calls = store.metadata, []
    monkeypatch.setattr(store, "metadata", lambda *args, **kwargs: calls.append(1) or read(*args, **kwargs))
    counts = []
    for limit in (1, 4):
        calls.clear()
        assert len(api.get(f"{base}/decisions?limit={limit}").raise_for_status().json()["items"]) == limit
        counts.append(len(calls))
    assert counts[0] == counts[1], counts
