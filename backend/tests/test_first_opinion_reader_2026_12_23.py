"""Who is not shown what a first person said (``access.plain_reader``, ``access.blind_reader``), the fact stored with a
second opinion (``access.unaware``), and that the verdict and every number stay the same for every reader."""
from contextlib import closing
import json
import sqlite3

import pytest

from backend.api.v2 import access, decision_records, field_learning, live_copies, store
from backend.tests.test_api_v2 import server  # noqa: F401  (fixture)
from backend.tests.test_crosscheck_verdict import decide, project_of, terminal, upload
from backend.tests.test_record_recovery_2026_12_23 import damage_live
from backend.tests.test_review_claude_guard_2026_12_22 import line_records, selected_run  # noqa: F401  (fixture)
from backend.tests.test_review_pace_2026_12_20 import act
from backend.tests.test_team_server import login, team  # noqa: F401  (fixture)


READER = dict(id="r", username="reader", administrator=False)
FIRST = "2026-01-10T00:00:00+00:00"
BEFORE, AFTER = "2026-01-05T00:00:00+00:00", "2026-01-15T00:00:00+00:00"


@pytest.mark.parametrize("role,shown", [("team", "ordinary"), ("inspector", "ordinary"), ("manager", "all"),
                                        ("viewer", "all"), ("labeller", "all")])
def test_only_an_account_that_decides_reads_a_waiting_photo_as_an_ordinary_one(role, shown):
    state = dict(secondCheckPercent=100, projectRoles={"r": role})
    assert access.plain_reader(state, READER) == ("reader" if shown == "ordinary" else None)
    assert access.plain_reader(dict(state, secondCheckPercent=0), READER) is None      # nothing waits
    assert access.plain_reader(dict(state, secondCheckBlind=False), READER) is None    # the project shows it
    assert access.plain_reader(state, dict(READER, administrator=True)) is None
    assert access.plain_reader(state, None) is None                                    # an installation of one person


def given(*history, actions=(), roles="inspector", **state):
    state = dict(dict(secondCheckPercent=100, projectRoles={"r": roles}, accessHistory=[
        dict(event="assign", userId="r", role="inspector", at="2026-01-01T00:00:00+00:00"), *history]), **state)
    first = dict(actor="first", at=FIRST)
    return access.unaware(state, READER, first, [first, *actions])


def test_a_second_opinion_given_without_the_first_is_recorded_as_such():
    assert given() is True
    assert given(dict(event="assign", userId="r", role="manager", at="2026-01-02T00:00:00+00:00"),
                 dict(event="assign", userId="r", role="inspector", at=BEFORE)) is True
    assert given(dict(event="assign", userId="other", role="manager", at=AFTER)) is True
    assert given(dict(event="second_check_percent", previous=0, percent=100, at=BEFORE)) is True


def own(at):
    return [dict(actor="reader", at=at)]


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
    dict(actions=own(AFTER)),
    dict(actions=[dict(actor="third", at=BEFORE)]),
], ids=["manager", "manager then", "manager between", "setting changed", "owner between", "check turned on later", "not hidden",
        "answered before", "someone else before"])
def test_a_second_opinion_that_could_know_the_first_is_not_recorded_as_given_without_it(case):
    assert given(*case.pop("history", ()), **case) is False


def test_an_answer_before_the_first_opinion_does_not_count_against_it():
    assert given(actions=own(BEFORE)) is True


def test_a_shortened_record_of_access_changes_proves_nothing(monkeypatch):
    monkeypatch.setattr(access, "HISTORY_LIMIT", 1)
    late = [dict(event="assign", userId="other", role="viewer", at=AFTER)]
    assert given(accessHistory=late) is False
    assert given(accessHistory=[dict(late[0], at=BEFORE)]) is True


def test_a_percentage_of_an_earlier_version_reads_as_a_check_that_was_on():
    """The check is off or covers every pass (C3): a stored 30 already asked for a second person of every decision."""
    for previous in (30, 100, 0):
        changed = dict(event="second_check_percent", previous=previous, percent=100, at=AFTER)
        assert given(changed) is (previous != 0)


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


def test_every_reader_reads_the_same_copies_to_put_right(first_opinion):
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
    listed = issues()
    assert listed["missing"] == 1
    by("member")
    assert issues() == listed


def test_a_waiting_pass_is_the_same_recheck_for_everybody_and_only_what_was_said_differs(first_opinion):
    """What the first person said stands beside it for a manager and in a project that shows first opinions."""
    _, api, base, run, by, give, _ = first_opinion
    give()

    def read():
        row, = api.get(run + "/photos").raise_for_status().json()["items"]
        return row["verdict"], row["decision"], row.get("recordedVerdict"), row["reviewer"], row["decisionRevision"]

    told = read()
    assert told[:3] == ("REVIEW", "REVIEW", "OK") and told[3] and told[4] == 1
    by("member")
    assert read() == ("REVIEW", None, None, None, 0)   # the number too is that of a photo nobody decided (R195)
    by("admin")
    api.put(base + "/review/settings", json=dict(secondCheckPercent=100, secondCheckBlind=False)).raise_for_status()
    by("member")
    assert read() == told


@pytest.mark.parametrize("verdict", ["OK", "NG"])
def test_the_ordinary_answer_of_a_hidden_reader_is_the_second_opinion_and_says_so(first_opinion, verdict):
    _, api, base, run, by, give, summary = first_opinion
    give()
    by("member")
    decide(api, run, summary, 1, verdict, 0).raise_for_status()   # with the number they are shown (R195)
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


@pytest.mark.usefixtures("opened_release")
def test_a_record_that_cannot_be_read_counts_as_one_that_waits_and_stops_no_page(line_records):  # noqa: F811
    """A manager holds the second check of a line pass whose record then cannot be read. What was said stays hidden
    from them, their reports stay closed, and every list goes on answering."""
    app, api, by, put, first_pass, _ = line_records
    base, decision = put(True)
    by("member")
    first_pass(base, decision, True)
    by("admin")
    act(api, base, dict(id="line/" + decision), "claim").raise_for_status()
    project = project_of(app.state.core, base.rsplit("/", 1)[1])
    state = store.metadata(project)[0]
    assert access.holds_second_check(project, state, "admin")
    damage_live(project, decision)
    assert access.holds_second_check(project, state, "admin")
    for path in ("/decisions?reviewedOnly=true", "/review", "/operations-status", "/operation-trends?days=7"):
        assert api.get(base + path).status_code == 200, path
    assert api.get(base + "/decisions?reviewedOnly=true").json()["items"] == []
    access.require_own_line_answer_first(project, state, decision, "admin")    # the route answers for the record itself
    event = dict(run="line", decisionId=decision, decision="OK", trial=False, sorting=False, modelDecision="OK",
                 reviewer="member", reviewedAt=AFTER, sentBy="member", flagged=False, sentAt=1.)
    shown, = field_learning._withheld(project, [event], state, "admin")
    # As a proposal of the photo reads that nobody decided (R273). It was three empty values, which no other one has.
    assert shown == dict(event, decision="REVIEW", reviewer=None, reviewedAt=None, flagged=True)


def test_a_stored_answer_that_cannot_be_read_keeps_no_other_photos_statement_back():
    """The statements about the part are read for a whole page of photos at once."""
    with closing(sqlite3.connect(":memory:")) as db:
        db.execute("create table decisions(pid, revision, event, actor, at)")
        db.execute("create table decision_actions(pid, revision, body)")
        said = json.dumps(dict(partChecked=True, note="부품을 확인했습니다."), ensure_ascii=False)
        for pid, body in ((1, "{"), (2, said)):
            db.execute("insert into decisions values(?,1,'decision','member',?)", (pid, AFTER))
            db.execute("insert into decision_actions values(?,1,?)", (pid, body))
        photo = dict(decision="OK", reviewer="member", reviewedAt=AFTER)
        assert decision_records.photo_part_checks(db, {1: photo, 2: photo}) == {
            2: dict(by="member", at=AFTER, note="부품을 확인했습니다.")}


def test_the_details_of_a_record_say_the_first_answer_except_to_whoever_may_not_know_of_a_person(first_opinion):
    """Why it went to a person is told beside what the person said. For a reader who is told of nobody, a first answer beside
    the verdict would tell them that somebody decided."""
    _, api, base, _, by, give, _ = first_opinion
    listed = lambda: api.get(base + "/decisions").raise_for_status().json()["items"]  # noqa: E731
    assert not any(row.get("firstAnswer") for row in listed())
    give()
    row, = [row for row in listed() if row["overrideHistory"]]
    assert row["firstAnswer"]["verdict"] in ("불합격", "재검") and row["firstAnswer"]["reasonDetails"]
    by("member")
    assert not any(row.get("firstAnswer") for row in listed())


def test_the_list_of_differing_opinions_names_both_verdicts_and_the_inspection(first_opinion):
    """The page links the photo and the inspection and shows both verdicts: they come with the list (S191)."""
    _, api, base, run, by, give, summary = first_opinion
    give()
    by("member")
    decide(api, run, summary, 1, "NG", 0).raise_for_status()
    by("admin")
    item, = api.get(base + "/review/disagreements").raise_for_status().json()["items"]
    assert (item["firstOpinion"], item["laterOpinion"]) == ("OK", "NG")
    assert item["run"] == run.rsplit("/", 1)[1] and item["runDisplayName"]
