"""A pass says that a person saw the photo, so it rests on the server's own record (``backend.api.v2.shown``).

The photo was sent to that account and at least 0.4 s went by. A first pass has one other basis, the statement that
the part itself was checked, with a note; it is recorded and shown as that. A second person has only the photo.
"""
import csv
import io

import httpx
import pytest

from backend.api.v2 import shown, store
from backend.tests.photo_shown import look, look_line, number, records, store_of, waited
from backend.tests.test_api_v2 import png
from backend.tests.test_crosscheck_paths import line_pass
from backend.tests.test_crosscheck_review_guard_2026_12_20 import assign
from backend.tests.test_crosscheck_verdict import decide, goodbad, model_pass, project_of, stand_in
from backend.tests.test_review_pace_2026_12_20 import act, actions, held_run, line_history, second_item
from backend.tests.test_team_server import login, team  # noqa: F401  (fixture)

NOTE = "부품 표면을 직접 확인했습니다."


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
    decide(api, path, summary, 1, "OK", 0, visibleMs=0, seen=False).raise_for_status()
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


def test_a_browser_asks_again_so_the_next_account_on_the_same_computer_is_recorded(run):
    app, api, pid, _, path, _ = run
    first = api.get(f"{path}/photos/1/view/base.jpg")
    assert first.headers["cache-control"] in ("private, no-cache", "no-store")
    api.headers.update(login(api, "member"))
    again = api.get(f"{path}/photos/1/view/base.jpg", headers={"If-None-Match": first.headers["etag"]})
    assert again.status_code == 304 and not again.content
    assert {account for _, account in records(api, pid)} == {"admin", "member"}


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


def test_a_first_pass_on_the_part_itself_is_recorded_and_shown_as_that(run):
    app, api, pid, base, path, summary = run
    for body in (dict(partChecked=True), dict(partChecked=True, note="   "), dict(note=NOTE)):
        refused(decide(api, path, summary, 1, "OK", 0, **body, seen=False))
    saved = decide(api, path, summary, 1, "OK", 0, partChecked=True, note=NOTE, seen=False)
    saved.raise_for_status()
    row = api.get(path + "/photos").json()["items"][0]
    for answer in (saved.json(), row):
        assert (answer["partCheck"]["by"], answer["partCheck"]["note"]) == ("admin", NOTE)
    record = next(r for r in api.get(base + "/decisions").json()["items"] if r["decisionId"].endswith("-1"))
    assert record["partCheck"]["note"] == NOTE and record["overrideHistory"][-1]["partChecked"] is True
    table = list(csv.DictReader(io.StringIO(api.get(path + "/results.csv").content.decode("utf-8-sig"))))
    assert [r["부품 직접 확인"] for r in table] == [NOTE, ""]
    ledger = api.get(base + "/decisions?format=csv").content.decode("utf-8-sig")
    assert NOTE in ledger
    # A pass on the photo says nothing of the kind, and an undo that brings the first back shows its basis again.
    look(api, path, 2)
    decide(api, path, summary, 2, "OK", 0, seen=False).raise_for_status()
    assert api.get(path + "/photos").json()["items"][1].get("partCheck") is None
    decide(api, path, summary, 1, "NG", 1, override=True).raise_for_status()
    assert api.get(path + "/photos").json()["items"][0].get("partCheck") is None
    api.delete(path + "/photos/1/decision",
               params=dict(revision=2, policyRevision=summary["policyRevision"])).raise_for_status()
    row = api.get(path + "/photos").json()["items"][0]
    if row["decision"] == "OK":
        assert row["partCheck"]["note"] == NOTE


def test_a_project_can_switch_that_basis_off(run):
    app, api, pid, base, path, summary = run
    settings = base + "/review/settings"
    assert api.get(settings).json()["partCheckAllowed"] is True
    assert api.put(settings, json=dict(secondCheckPercent=0, partCheckAllowed=False)).json()["partCheckAllowed"] is False
    assert api.put(settings, json=dict(secondCheckPercent=0)).json()["partCheckAllowed"] is False  # left as it is
    entry, = [e for e in store.read_state(project_of(app.state.core, pid))["accessHistory"]
              if e.get("event") == "part_check_allowed"]
    assert (entry["previous"], entry["current"]) == (True, False)
    refused(decide(api, path, summary, 1, "OK", 0, partChecked=True, note=NOTE, seen=False), "part_check_off")
    look(api, path, 1)
    row = decide(api, path, summary, 1, "OK", 0, partChecked=True, note=NOTE, seen=False)
    row.raise_for_status()
    assert row.json().get("partCheck") is None  # the pass stands on the photo
    api.headers.update(login(api, "member"))
    assert api.put(settings, json=dict(secondCheckPercent=0, partCheckAllowed=True)).status_code == 403


@pytest.mark.parametrize("hidden", [True, False], ids=["blind", "open"])
def test_the_second_person_has_only_the_photo(run, hidden):
    app, api, _, base, path, summary = run
    api.put(base + "/review/settings", json=dict(secondCheckPercent=100, secondCheckBlind=hidden)).raise_for_status()
    decide(api, path, summary, 1, "OK", 0, partChecked=True, note=NOTE, seen=False).raise_for_status()
    api.headers.update(login(api, "member"))
    row = api.get(path + "/photos").json()["items"][0]
    header = api.get(path + "/results.csv").content.decode("utf-8-sig").splitlines()[0]
    assert (row.get("partCheck") is None) is hidden and ("부품 직접 확인" in header) is not hidden
    item = second_item(api, base)
    act(api, base, item, "claim").raise_for_status()
    opinion = dict(action="decide", verdict="OK") if hidden else dict(action="agree")
    refused(act(api, base, item, visibleMs=9000, **opinion))
    # The ordinary route is no way around it either.
    refused(decide(api, path, summary, 1, "OK", 1, override=True, partChecked=True, note=NOTE, seen=False))
    assert api.get(path).json()["secondChecks"]["pending"] == 1
    look(api, path, 1)
    act(api, base, item, **opinion).raise_for_status()
    assert api.get(path).json()["secondChecks"]["agreed"] == 1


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
    api.put(url, json=dict(revision=1, verdict="OK", partChecked=True, note=NOTE)).raise_for_status()
    api.headers.update(login(api, "member"))
    revision = number("line-pass", 2)
    refused(api.put(url, json=dict(revision=revision, verdict="OK", visibleMs=9000)), "part_check_required")
    # Nobody can show a second person this part, and the statement is no basis for the second pass.
    refused(api.put(url, json=dict(revision=revision, verdict="OK", partChecked=True, note=NOTE)))
    assert len(line_history(project)) == 2
    api.put(url, json=dict(revision=revision, verdict="NG")).raise_for_status()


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
        return (row["decision"], record["verdict"], api.get(path).json()["counts"].get("NG", 0),
                api.get(base + "/operation-trends?days=7").status_code)

    assert told() == ("NG", "불합격", 1, 200)
    item = second_item(api, base)
    act(api, base, item, "claim").raise_for_status()
    assert told() == (None, "재검", 0, 403)
    act(api, base, item, "release").raise_for_status()
    assert told() == ("NG", "불합격", 1, 200)
    act(api, base, item, "claim").raise_for_status()
    act(api, base, item, "decide", verdict="NG").raise_for_status()
    assert told() == ("NG", "불합격", 1, 200)
