"""A pass says that a person saw the photo, so it rests on the server's own record (``backend.api.v2.shown``).

The photo was sent to that account and at least 0.4 s went by. The time the page reports stands for nothing of that, and
a pass reported under 0.4 s is refused as well (``pass_too_fast``). For an inspected photo there is no other basis. The
first pass of a line record has one: the statement that the part itself was checked, with a note.
"""
import csv
import io

import httpx
import pytest

from backend.api.v2 import inspection, shown, store
from backend.tests.photo_shown import look, look_line, records, store_of, waited
from backend.tests.test_api_v2 import png
from backend.tests.test_crosscheck_paths import line_pass
from backend.tests.test_crosscheck_review_guard_2026_12_20 import assign
from backend.tests.test_crosscheck_verdict import decide, goodbad, model_pass, project_of, stand_in
from backend.tests.test_review_pace_2026_12_20 import act, actions, held_run, line_history, second_item
from backend.tests.test_team_server import login, team  # noqa: F401  (fixture)

NOTE = "부품 표면을 직접 확인했습니다."
STATED = dict(partChecked=True, note=NOTE)
NOT_HERE = "part_check_not_for_photos"


def refused(reply, code="photo_not_shown"):
    assert reply.status_code == 422 and reply.json()["code"] == code, reply.text
    return reply.json()["message"]


@pytest.fixture
def run(team, monkeypatch):  # noqa: F811
    app, api = team
    api.headers.update(login(api, "admin"))
    pid, base, path, summary, rows = held_run(app.state.core, api, monkeypatch, "사진 표시 기록", ["a.png", "b.png"])
    assign(app, api, base)
    return app, api, pid, base, path, summary


def test_a_pass_counts_from_the_moment_the_server_sent_the_photo(run):
    app, api, pid, base, path, summary = run
    project = project_of(app.state.core, pid)
    for times in ({}, dict(visibleMs=5000)):
        message = refused(decide(api, path, summary, 1, "OK", 0, **times, seen=False))
    assert "사진을 연 기록" in message
    api.get(f"{path}/photos/1/view/base.jpg").raise_for_status()
    refused(decide(api, path, summary, 1, "OK", 0, visibleMs=5000, seen=False))
    row = api.get(path + "/photos").json()["items"][0]
    assert row["decision"] is None and row["decisionRevision"] == 0
    assert [a for a in actions(project, path, 1) if a[0]] == []
    jid = path.rsplit("/", 1)[1]
    waited(api, pid, shown.inspected(jid, 1), .5)
    # Sent long enough ago. A photo that was fetched ahead and drawn for too short a time is refused all the same.
    for short in (0, 399):
        refused(decide(api, path, summary, 1, "OK", 0, visibleMs=short, seen=False), "pass_too_fast")
    assert [a for a in actions(project, path, 1) if a[0]] == []
    decide(api, path, summary, 1, "OK", 0, visibleMs=400, seen=False).raise_for_status()
    # The neighbour was never opened.
    refused(decide(api, path, summary, 2, "OK", 0, seen=False))
    decide(api, path, summary, 2, "NG", 0).raise_for_status()  # a reject is the safe side


def test_opening_the_photo_again_does_not_restart_the_time(run):
    app, api, pid, _, path, summary = run
    look(api, path, 1)
    before = records(api, pid)
    for part in ("image", "view/base.jpg"):
        api.get(f"{path}/photos/1/{part}").raise_for_status()
    assert records(api, pid) == before
    decide(api, path, summary, 1, "OK", 0, seen=False).raise_for_status()


def test_the_record_belongs_to_the_account_that_received_the_photo(run):
    app, api, _, _, path, summary = run
    look(api, path, 1)
    api.headers.update(login(api, "member"))
    refused(decide(api, path, summary, 1, "OK", 0, visibleMs=900, seen=False))
    look(api, path, 1)
    decide(api, path, summary, 1, "OK", 0, seen=False).raise_for_status()


@pytest.mark.parametrize("part", ["image?size=256", "image?size=1023", "view", "view/0/0/0.jpg", "explanation"])
def test_a_thumbnail_a_tile_or_the_photo_facts_are_not_the_photo(run, part):
    app, api, pid, _, path, summary = run
    api.get(f"{path}/photos/1/{part}")
    assert records(api, pid) == {}
    refused(decide(api, path, summary, 1, "OK", 0, seen=False))


def test_a_photo_sent_to_the_model_is_not_a_photo_a_person_saw(run):
    app, api, pid, _, path, summary = run
    import asyncio

    async def fetch(target):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(target), base_url=str(api.base_url),
                                     headers=api.headers, cookies=api.cookies) as client:
            return await client.get(f"{path}/photos/1/image", headers={"modu.assistant": "false"})

    assert asyncio.run(fetch(shown.assistant_app(app))).status_code == 200
    assert records(api, pid) == {}
    assert asyncio.run(fetch(app)).status_code == 200  # the same request from the person's own client counts
    assert len(records(api, pid)) == 1


def test_a_copy_the_browser_already_has_is_never_the_photo(run):
    """A 304 says that the server sent nothing. It counts for nobody, not even for the account that has the copy."""
    app, api, pid, _, path, summary = run
    first = api.get(f"{path}/photos/1/view/base.jpg")
    assert first.headers["cache-control"] in ("private, no-cache", "no-store")
    api.headers.update(login(api, "member"))
    for part in ("view/base.jpg", "image"):
        tag = first.headers["etag"] if part == "view/base.jpg" else api.get(
            f"{path}/photos/2/image").headers["etag"]
        again = api.get(f"{path}/photos/{1 if part == 'view/base.jpg' else 2}/{part}", headers={"If-None-Match": tag})
        assert again.status_code == 304 and not again.content
    jid = path.rsplit("/", 1)[1]
    assert set(records(api, pid)) == {(shown.inspected(jid, 1), "admin"), (shown.inspected(jid, 2), "member")}
    waited(api, pid, shown.inspected(jid, 1), 60)
    refused(decide(api, path, summary, 1, "OK", 0, seen=False))


def test_a_transfer_that_ended_early_is_not_the_photo(run):
    """The connection closes while the photo is being sent. What the server sends then goes nowhere, without error."""
    import asyncio

    app, api, pid, _, path, summary = run
    headers = [(b"host", b"x"), *((k.lower().encode(), v.encode()) for k, v in api.headers.items() if k != "host"),
               (b"cookie", "; ".join(f"{k}={v}" for k, v in api.cookies.items()).encode())]
    scope = dict(type="http", asgi={"version": "3.0"}, http_version="1.1", method="GET", scheme=api.base_url.scheme,
                 path=f"{path}/photos/1/image", raw_path=f"{path}/photos/1/image".encode(), query_string=b"",
                 root_path="", headers=headers, client=("127.0.0.1", 1), server=("127.0.0.1", 80))

    async def fetch(closes):
        closed, asked, got = asyncio.Event(), [], []

        async def receive():
            if not asked:
                asked.append(1)
                return dict(type="http.request", body=b"", more_body=False)
            await closed.wait()
            return dict(type="http.disconnect")

        async def send(message):
            got.append(message)
            if closes and message.get("body"):
                closed.set()

        await app(scope, receive, send)
        return got

    got = asyncio.run(fetch(True))
    assert got[0]["status"] == 200 and records(api, pid) == {}
    asyncio.run(fetch(False))
    assert len(records(api, pid)) == 1


def test_a_photo_opened_before_the_server_restarted_is_opened_again(run, monkeypatch):
    """The clock of the pass rule means nothing across a restart, so a record of an earlier start is no record."""
    app, api, pid, _, path, summary = run
    look(api, path, 1, 2)
    monkeypatch.setattr(shown, "START", "another start")
    refused(decide(api, path, summary, 1, "OK", 0, seen=False))
    look(api, path, 1)
    decide(api, path, summary, 1, "OK", 0, seen=False).raise_for_status()
    refused(decide(api, path, summary, 2, "OK", 0, seen=False))


@pytest.mark.parametrize("moved", [3600, -3600])
def test_the_time_does_not_follow_the_calendar_clock(run, monkeypatch, moved):
    import time

    app, api, pid, _, path, summary = run
    real = time.time
    api.get(f"{path}/photos/1/image").raise_for_status()
    monkeypatch.setattr(time, "time", lambda: real() + moved)
    refused(decide(api, path, summary, 1, "OK", 0, seen=False))
    time.sleep(shown.MIN_SHOWN + .05)
    decide(api, path, summary, 1, "OK", 0, seen=False).raise_for_status()


def test_a_damaged_or_blocked_store_refuses_the_pass_and_still_shows_the_photo(run):
    app, api, pid, _, path, summary = run
    look(api, path, 1)
    file = store_of(api, pid)
    file.write_bytes(b"not a database, longer than the header of one" * 40)
    refused(decide(api, path, summary, 1, "OK", 0, seen=False))
    api.get(f"{path}/photos/1/image").raise_for_status()  # starts again
    assert len(records(api, pid)) == 1
    file.unlink()
    file.mkdir()
    api.get(f"{path}/photos/2/image").raise_for_status()
    refused(decide(api, path, summary, 2, "OK", 0, seen=False))


def test_a_record_ahead_of_the_clock_is_replaced(run):
    app, api, pid, _, path, summary = run
    look(api, path, 1)
    waited(api, pid, shown.inspected(path.rsplit("/", 1)[1], 1), -3600)
    refused(decide(api, path, summary, 1, "OK", 0, seen=False))
    look(api, path, 1)
    decide(api, path, summary, 1, "OK", 0, seen=False).raise_for_status()


def undecided(app, api, pid, path, photo=1):
    row = next(r for r in api.get(path + "/photos").json()["items"] if r["id"] == photo)
    assert row["decision"] is None and row["decisionRevision"] == 0 and row.get("partCheck") is None, row
    assert [a for a in actions(project_of(app.state.core, pid), path, photo) if a[0]] == []


@pytest.mark.parametrize("allowed", [True, False], ids=["allowed-for-lines", "off"])
@pytest.mark.parametrize("sent", [False, True], ids=["never-sent", "sent"])
def test_the_statement_never_stands_in_place_of_an_inspected_photo(run, sent, allowed):
    """No screen offers it there. It is refused by a name of its own and never read as a pass on the photo."""
    app, api, pid, base, path, summary = run
    api.put(base + "/review/settings", json=dict(secondCheckPercent=0, partCheckAllowed=allowed)).raise_for_status()
    if sent:
        look(api, path, 1)
    for body in (STATED, dict(partChecked=True), dict(partChecked=True, note="."), dict(note=NOTE)):
        for verdict in ("OK", "NG"):
            assert "사진을 열어" in refused(decide(api, path, summary, 1, verdict, 0, **body, seen=False), NOT_HERE)
    undecided(app, api, pid, path)
    if not sent:
        refused(decide(api, path, summary, 1, "OK", 0, seen=False))
        look(api, path, 1)
    # The same pass without the statement is taken as before, also with the fields as a client may leave them.
    row = decide(api, path, summary, 1, "OK", 0, partChecked=False, note="", seen=False).raise_for_status().json()
    assert (row["decision"], row["decisionRevision"], row.get("partCheck")) == ("OK", 1, None)


@pytest.mark.parametrize("sent", [False, True], ids=["never-sent", "sent"])
@pytest.mark.parametrize("hidden", [True, False], ids=["blind", "open"])
def test_the_second_check_takes_no_statement(run, sent, hidden):
    """The list of second checks and the ordinary review, for a first pass (open) and a first reject (blind)."""
    app, api, _, base, path, summary = run
    api.put(base + "/review/settings", json=dict(secondCheckPercent=100, secondCheckBlind=hidden)).raise_for_status()
    decide(api, path, summary, 1, "NG" if hidden else "OK", 0).raise_for_status()
    api.headers.update(login(api, "member"))
    item = second_item(api, base)
    act(api, base, item, "claim").raise_for_status()
    if sent:
        look(api, path, 1)
    answer = dict(action="decide", verdict="OK") if hidden else dict(action="agree")
    refused(act(api, base, item, **answer, partChecked=True, note=NOTE), NOT_HERE)
    for override in (False, True):
        refused(decide(api, path, summary, 1, "OK", 1, override=override, **STATED, seen=False), NOT_HERE)
    assert checks(api, path) == (1, 0)
    api.headers.update(login(api, "member"))
    if not sent:
        refused(act(api, base, item, **answer))
        look(api, path, 1)
    act(api, base, item, **answer).raise_for_status()   # the note of an opinion is no statement: ``Action.note`` stays
    state = store.read_state(project_of(app.state.core, run[2]))
    assert all("partChecked" not in result for result in state["reviewResults"].values())


@pytest.mark.parametrize("sent", [False, True], ids=["never-sent", "sent"])
def test_a_settlement_takes_no_statement(run, sent):
    app, api, _, base, path, summary = run
    api.headers.update(login(api, "member"))
    decide(api, path, summary, 1, "NG", 0).raise_for_status()
    look(api, path, 1)
    decide(api, path, summary, 1, "OK", 1, override=True, seen=False).raise_for_status()
    decide(api, path, summary, 1, "NG", 2, override=True).raise_for_status()
    api.headers.update(login(api, "admin"))
    api.delete(path + "/photos/1/decision",
               params=dict(revision=3, policyRevision=summary["policyRevision"])).raise_for_status()   # disputes the reject
    if sent:
        look(api, path, 1)
    settle = lambda **more: api.post(path + "/photos/1/settlement", json=dict(  # noqa: E731
        decision="OK", reason="부품을 확인했습니다.", revision=4, policyRevision=summary["policyRevision"], **more))
    refused(settle(partChecked=True), NOT_HERE)
    assert api.get(path + "/photos").json()["items"][0]["decisionRevision"] == 4
    if not sent:
        refused(settle())
        look(api, path, 1)
    settle().raise_for_status()


def stored_before(app, pid, path, photo):
    """The pass on a photo as a build before this rule stored one that came with the statement."""
    project, jid = project_of(app.state.core, pid), path.rsplit("/", 1)[1]
    with inspection.connection(inspection.home(project) / jid) as db:
        changed = db.execute("""update decision_actions set body=json_set(body,'$.partChecked',json('true'),'$.note',?)
                                where pid=? and revision>0""", (NOTE, photo)).rowcount
        db.commit()
    assert changed == 1


def test_a_statement_stored_before_is_still_shown_as_that(run):
    app, api, pid, _, path, summary = run
    for photo in (1, 2):
        decide(api, path, summary, photo, "OK", 0).raise_for_status()
    stored_before(app, pid, path, 1)
    first, second = api.get(path + "/photos").json()["items"]
    assert (first["partCheck"]["by"], first["partCheck"]["note"]) == ("admin", NOTE) and second.get("partCheck") is None
    table = list(csv.DictReader(io.StringIO(api.get(path + "/results.csv").content.decode("utf-8-sig"))))
    assert [r["부품 직접 확인"] for r in table] == [NOTE, ""]
    decide(api, path, summary, 1, "NG", 1, override=True).raise_for_status()
    assert api.get(path + "/photos").json()["items"][0].get("partCheck") is None
    api.delete(path + "/photos/1/decision",
               params=dict(revision=2, policyRevision=summary["policyRevision"])).raise_for_status()
    row = api.get(path + "/photos").json()["items"][0]
    assert row["decision"] is None and row.get("partCheck") is None   # no undo brings a pass back (C2)


def test_a_project_can_switch_that_basis_off(run):
    """For line records (``test_a_line_record_without_a_photo``). The setting changes nothing for an inspected photo."""
    app, api, pid, base, path, summary = run
    settings = base + "/review/settings"
    assert api.get(settings).json()["partCheckAllowed"] is True
    assert api.put(settings, json=dict(secondCheckPercent=0, partCheckAllowed=False)).json()["partCheckAllowed"] is False
    assert api.put(settings, json=dict(secondCheckPercent=0)).json()["partCheckAllowed"] is False  # left as it is
    entry, = [e for e in store.read_state(project_of(app.state.core, pid))["accessHistory"]
              if e.get("event") == "part_check_allowed"]
    assert (entry["previous"], entry["current"]) == (True, False)
    look(api, path, 1)
    row = decide(api, path, summary, 1, "OK", 0, seen=False)
    row.raise_for_status()
    assert row.json().get("partCheck") is None  # the pass stands on the photo
    api.headers.update(login(api, "member"))
    assert api.put(settings, json=dict(secondCheckPercent=0, partCheckAllowed=True)).status_code == 403


@pytest.mark.parametrize("hidden", [True, False], ids=["blind", "open"])
def test_the_second_person_has_only_the_photo(run, hidden):
    app, api, pid, base, path, summary = run
    api.put(base + "/review/settings", json=dict(secondCheckPercent=100, secondCheckBlind=hidden)).raise_for_status()
    decide(api, path, summary, 1, "OK", 0).raise_for_status()
    stored_before(app, pid, path, 1)
    api.headers.update(login(api, "member"))
    row = api.get(path + "/photos").json()["items"][0]
    header = api.get(path + "/results.csv").content.decode("utf-8-sig").splitlines()[0]
    assert (row.get("partCheck") is None) is hidden and ("부품 직접 확인" in header) is not hidden
    if hidden:  # an ordinary photo: this person is not told that theirs is the second opinion
        assert not api.get(base + "/review?kind=second").json()["items"]
        confirm = lambda **more: decide(api, path, summary, 1, "OK", row["decisionRevision"], seen=False, **more)  # noqa: E731
    else:
        item = second_item(api, base)
        act(api, base, item, "claim").raise_for_status()
        confirm = lambda **more: act(api, base, item, "agree", **more)  # noqa: E731
        # The ordinary route is no way around it either.
        refused(decide(api, path, summary, 1, "OK", 1, override=True, seen=False))
    refused(confirm(visibleMs=9000))
    assert checks(api, path) == (1, 0)
    api.headers.update(login(api, "member"))
    look(api, path, 1)
    refused(confirm(visibleMs=399), "pass_too_fast")
    assert checks(api, path) == (1, 0)
    api.headers.update(login(api, "member"))
    confirm().raise_for_status()
    assert checks(api, path) == (0, 1)


def checks(api, path):
    """How many second opinions wait and how many agreed, as a manager reads it."""
    api.headers.update(login(api, "admin"))
    found = api.get(path).json()["secondChecks"]
    return found["pending"], found["agreed"]


def test_a_statement_beside_a_waiting_pass_is_refused_as_on_a_photo_nobody_decided(run):
    """This person must not notice a difference between the two."""
    app, api, _, base, path, summary = run
    api.put(base + "/review/settings", json=dict(secondCheckPercent=100)).raise_for_status()
    look(api, path, 1)
    decide(api, path, summary, 1, "OK", 0, seen=False).raise_for_status()
    api.headers.update(login(api, "member"))
    rows = api.get(path + "/photos").json()["items"][:2]
    assert [row["decisionRevision"] for row in rows] == [0, 0]   # the number does not say either that somebody passed it
    answers = [decide(api, path, summary, row["id"], "OK", row["decisionRevision"], **STATED, seen=False) for row in rows]
    assert refused(answers[0], NOT_HERE) == refused(answers[1], NOT_HERE)
    assert api.get(path + "/photos").json()["items"][0]["decisionRevision"] == 0 and checks(api, path) == (1, 0)
    assert api.get(path + "/photos").json()["items"][0]["decisionRevision"] == 1   # as the manager reads it


@pytest.mark.parametrize("hidden", [True, False], ids=["blind", "open"])
def test_no_statement_takes_the_place_of_the_waiting_pass(run, hidden):
    """A passes and waits; B, who never opened the photo, states that the part was checked; A passes again. The
    statement once took the place of the waiting pass, and A's second pass then stood as the decision of two people."""
    app, api, _, base, path, summary = run
    api.put(base + "/review/settings", json=dict(secondCheckPercent=100, secondCheckBlind=hidden)).raise_for_status()
    waiting = lambda: {k: api.get(path + "/photos").json()["items"][0].get(k) for k in (  # noqa: E731
        "decision", "reviewer", "decisionRevision", "secondCheck", "partCheck", "recordedVerdict")}
    decide(api, path, summary, 1, "OK", 0).raise_for_status()
    stood = waiting()
    assert (stood["reviewer"], stood["decisionRevision"], stood["partCheck"]) == ("admin", 1, None)
    api.headers.update(login(api, "member"))
    for override in (False, True):
        refused(decide(api, path, summary, 1, "OK", 1, override=override, partChecked=True, note=".", seen=False), NOT_HERE)
    api.headers.update(login(api, "admin"))
    assert waiting() == stood and checks(api, path) == (1, 0)
    # The same person is never the second one, with the photo open too.
    again = decide(api, path, summary, 1, "OK", 1)
    assert again.status_code == 409 and again.json()["code"] == "already_decided", again.text
    assert waiting() == stood and checks(api, path) == (1, 0)
    # Sent as a change of their own verdict it is stored as theirs once more, and still waits for somebody else.
    decide(api, path, summary, 1, "OK", 1, override=True).raise_for_status()
    assert waiting() == dict(stood, decisionRevision=2) and checks(api, path) == (1, 0)


@pytest.mark.usefixtures("opened_release")
@pytest.mark.usefixtures("line_passes")   # a pass of the line, which the product does not release yet
def test_a_line_record_without_a_photo(team, monkeypatch):  # noqa: F811
    app, api = team
    api.headers.update(login(api, "admin"))
    _, base, project = goodbad(app.state.core, api, "사진 없는 라인 기록")
    assign(app, api, base)
    stand_in(monkeypatch, model_pass)
    assert line_pass(project, monkeypatch, png(), "part")["verdict"] == "합격"
    api.put(base + "/review/settings", json=dict(secondCheckPercent=100)).raise_for_status()
    url = base + "/line-decisions/line-pass/confirmation"
    api.put(url, json=dict(revision=0, verdict="NG")).raise_for_status()
    refused(api.put(url, json=dict(revision=1, verdict="OK", visibleMs=9000)), "part_check_required")
    api.put(base + "/review/settings", json=dict(secondCheckPercent=100, partCheckAllowed=False)).raise_for_status()
    for body in ({}, dict(partChecked=True, note=NOTE)):
        refused(api.put(url, json=dict(revision=1, verdict="OK", **body)), "part_check_off")
    api.put(base + "/review/settings", json=dict(secondCheckPercent=100, partCheckAllowed=True)).raise_for_status()
    # The page sends how long its form was shown. A short time is refused; without the value nothing was measured.
    refused(api.put(url, json=dict(revision=1, verdict="OK", visibleMs=399, **STATED)), "pass_too_fast")
    api.put(url, json=dict(revision=1, verdict="OK", **STATED)).raise_for_status()
    assert "visibleMs" not in line_history(project)[-1]
    api.headers.update(login(api, "member"))
    revision = 2    # the number is everybody's; that a pass waits is not told
    refused(api.put(url, json=dict(revision=revision, verdict="OK", visibleMs=9000)), "part_check_required")
    assert len(line_history(project)) == 2
    # Nobody can show a second person this part, and a statement confirms nothing. That it is refused here and not
    # for a record nobody passed is X10 (G6); the trunk's switch for statements closes it.
    message = refused(api.put(url, json=dict(revision=revision, verdict="OK", partChecked=True, note=NOTE)))
    assert message == shown.NO_SECOND and "사진을 열" not in message   # there is none to open
    assert len(line_history(project)) == 2
    api.put(url, json=dict(revision=revision, verdict="NG")).raise_for_status()


# With a kept photo a statement is refused for everybody (``part_check_not_available``), so that half is closed.
@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("kept", [pytest.param(True, id="photo-kept"), pytest.param(False, id="photo-not-kept", marks=pytest.mark.xfail(
    strict=True, raises=AssertionError, reason=(
        "R32, turn 'first commit in which a line record can be a pass': whoever has spoken on a line record can use the "
        "statement about the part after another person's pass")))])
@pytest.mark.parametrize("first_step, hidden", [("reject", True), ("reject", False), ("undo", False)],
                         ids=["reject-blind", "reject-open", "undo-open"])
@pytest.mark.usefixtures("line_passes")   # a pass keeps no photo unless it was drawn
def test_r32_no_statement_after_another_persons_pass_on_a_line_record(team, monkeypatch, kept, first_step, hidden):  # noqa: F811
    """A passes and waits. B, who never opened the photo, rejects or takes the pass back and then states that the part was
    checked. B is not the second person any more at that moment, so the statement is taken today, and B's pass waits in
    place of A's. With a kept photo A's next pass is then final, though only A ever saw it."""
    from backend.api.v2 import line_inference
    app, api = team
    api.headers.update(login(api, "admin"))
    _, base, project = goodbad(app.state.core, api, "라인 두 사람")
    assign(app, api, base)
    stand_in(monkeypatch, model_pass)
    line_pass(project, monkeypatch, png(), "part")
    if kept:
        monkeypatch.setattr(line_inference, "confirmation_basis", lambda item: "photo")
        monkeypatch.setattr(line_inference, "_review_bytes", lambda db, item: png())
    api.put(base + "/review/settings", json=dict(secondCheckPercent=100, secondCheckBlind=hidden)).raise_for_status()

    def say(who, verdict, **more):
        api.headers.update(login(api, who))
        return api.put(base + "/line-decisions/line-pass/confirmation",
                       json=dict(revision=len(line_history(project)), verdict=verdict, **more))

    say("admin", "NG").raise_for_status()
    if kept:
        look_line(api, base, "line-pass")
    say("admin", "OK", **({} if kept else STATED)).raise_for_status()
    say("member", "NG" if first_step == "reject" else None).raise_for_status()
    before = len(line_history(project))
    stated = say("member", "OK", **STATED)
    if stated.status_code not in (200, 409, 422):
        stated.raise_for_status()
    after = len(line_history(project))   # counted here: the next decision of A adds its own entry
    if kept:
        last = say("admin", "OK")
        assert not (last.status_code == 200 and last.json()["verdict"] == "합격"), "final, and only one person saw the photo"
    assert stated.status_code != 200 and after == before, "the statement took the waiting place"


@pytest.mark.usefixtures("opened_release")
def test_a_line_photo_is_recorded_when_its_review_picture_is_sent(team, monkeypatch):  # noqa: F811
    from backend.api.v2 import line_inference
    app, api = team
    api.headers.update(login(api, "admin"))
    pid, base, project = goodbad(app.state.core, api, "라인 사진")
    stand_in(monkeypatch, model_pass)
    line_pass(project, monkeypatch, png(), "part")
    # The record's photo is kept and readable.
    monkeypatch.setattr(line_inference, "confirmation_basis", lambda item: "photo")
    monkeypatch.setattr(line_inference, "_review_bytes", lambda db, item: png())
    url = base + "/line-decisions/line-pass/confirmation"
    refused(api.put(url, json=dict(revision=0, verdict="OK", visibleMs=9000)))
    assert line_history(project) == []
    api.get(base + "/line-decisions/line-pass/photo").raise_for_status()
    refused(api.put(url, json=dict(revision=0, verdict="OK", visibleMs=9000)))
    look_line(api, base, "line-pass")
    refused(api.put(url, json=dict(revision=0, verdict="OK", visibleMs=399)), "pass_too_fast")
    assert line_history(project) == []
    api.put(url, json=dict(revision=0, verdict="OK")).raise_for_status()
    assert "partChecked" not in line_history(project)[-1]


def test_a_manager_is_blind_only_while_holding_the_check(team, monkeypatch):  # noqa: F811
    app, api = team
    api.headers.update(login(api, "admin"))
    _, base, path, summary, _ = held_run(app.state.core, api, monkeypatch, "담당자의 확인", ["a.png"])
    assign(app, api, base)
    api.put(base + "/review/settings", json=dict(secondCheckPercent=100)).raise_for_status()
    api.headers.update(login(api, "member"))
    decide(api, path, summary, 1, "NG", 0).raise_for_status()
    api.headers.update(login(api, "admin"))

    def told():
        row, = api.get(path + "/photos").json()["items"]
        record, = api.get(base + "/decisions").json()["items"]
        return (row["decision"], row["reviewer"], record["verdict"], api.get(path).json()["counts"].get("NG", 0),
                api.get(base + "/operation-trends?days=7").status_code)

    assert told() == ("NG", "member", "불합격", 1, 200)
    item = second_item(api, base)
    act(api, base, item, "claim").raise_for_status()
    assert told() == ("NG", None, "불합격", 1, 200)    # one verdict and one count for everybody; who gave it is left out
    act(api, base, item, "release").raise_for_status()
    assert told() == ("NG", "member", "불합격", 1, 200)
    act(api, base, item, "claim").raise_for_status()
    act(api, base, item, "decide", verdict="NG").raise_for_status()
    assert told() == ("NG", "member", "불합격", 1, 200)
