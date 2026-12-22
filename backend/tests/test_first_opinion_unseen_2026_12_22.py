"""Nothing a possible second person can read changes because a first opinion was given.

Every read route of a project is read twice, then somebody else gives the first opinion, and everything is read again
by the same person. Answers are compared value by value, with their status, order, times and version headers. A value
that already differs between the first two readings (a clock, free disk space) says nothing and is left out.
"""
import json
import re

import pytest

from backend.api.v2 import decision_records, inspection, report_tables, routing_forecast, field_evidence, store
from backend.tests.photo_shown import look, look_line
from backend.tests.test_api_v2 import png, server  # noqa: F401  (fixture)
from backend.tests.test_crosscheck_review_guard_2026_12_20 import require
from backend.tests.test_crosscheck_verdict import decide, held_pass, model_pass, project_of, stand_in, terminal, upload
from backend.tests.test_review_claude_guard_2026_12_22 import (
    OPEN_TOTALS, RUN_QUERIES, collecting_evidence, line_records, same_answers, selected_run)  # noqa: F401  (fixture)
from backend.tests.test_review_claude_guard_2026_12_22 import comparable, read_everything
from backend.tests.test_review_pace_2026_12_20 import act, period
from backend.tests.test_team_server import login, team  # noqa: F401  (fixture)

QUERIES = ("/decisions?format=csv", "/decisions?format=jsonl", "/decisions?verdict=재검", "/decisions?verdict=합격",
           "/decision-search?q=part", "/decision-search?q=part&verdict=재검", "/decision-search?q=part&verdict=합격",
           "/decision-search?q=a", "/decision-search?q=a&verdict=재검", "/decision-search?q=a&verdict=불합격",
           "/decision-search?q=a&held=true", "/decision-search?q=part&held=true",
           "/review?kind=line", "/review?kind=line&summary=true", "/review?summary=true", "/review?includeClaimed=true",
           "/inspections?archive=all", *(path for paths in OPEN_TOTALS.values() for path in paths))


def leaves(value, at=""):
    if isinstance(value, dict):
        for key, item in value.items():
            yield from leaves(item, f"{at}.{key}")
        yield at + "{}", len(value)
    elif isinstance(value, list):
        for index, item in enumerate(value):
            yield from leaves(item, f"{at}[{index}]")
        yield at + "[]", len(value)
    else:
        yield at, value


def read_all(app, api, base, queries, **names):
    project = base.rsplit("/", 1)[1]
    names = dict(dict(project_id=project, pid="1", model_id="model", jid="x"), **names)
    urls = {base + re.sub(r"\{(\w+)\}", lambda m: names[m[1]], query): None for query in (*QUERIES, *queries)}
    urls["/api/v2/home"] = urls["/api/v2/projects"] = None
    for path, methods in app.state.core.openapi()["paths"].items():
        if "get" in methods and "{project_id}" in path:
            needed = {q["name"] for q in methods["get"].get("parameters", []) if q["in"] == "query" and q.get("required")}
            urls[re.sub(r"\{(\w+)\}", lambda m: names.get(m[1], "x"), path)] = period() if needed & {"start", "end"} else None
    found = {}
    for url, params in urls.items():
        answer = api.get(url, params=params)
        try:
            body = dict(leaves(json.loads(answer.text)))
        except ValueError:
            body = dict(enumerate(answer.text.splitlines()))
        found[url.replace(project, "PROJECT")] = dict(body, status=answer.status_code, **{
            name: answer.headers.get(name) for name in ("etag", "content-disposition", "x-total-count")})
    return found


def changed(one, two, three):
    """What differs in the last reading although it was steady before."""
    return [(url, key, one[url].get(key), three[url].get(key))
            for url in one for key in sorted({*one[url], *three[url]}, key=str)
            if one[url].get(key) == two[url].get(key) != three[url].get(key)]


@pytest.mark.parametrize("kept", [True, False], ids=["photo", "part"])
@pytest.mark.parametrize("reader", ["inspector", "viewer", "labeller", "manager"])
def test_a_first_pass_of_a_line_photo_changes_nothing(line_records, monkeypatch, reader, kept):
    app, api, by, put, first_pass, _ = line_records
    base, decision = put(kept)
    keep = api.post(base + "/inference-keys", json=dict(name="다른 라인")).json()["key"]
    for part in ("part-8", "part-9"):  # others in re-check, so that order and filters have something to tell
        api.post(base + "/models/operating/infer", files={"file": ("part.png", png(int(part[-1])), "image/png")},
                 params=dict(partId=part), headers={"Authorization": "Bearer " + keep, "Idempotency-Key": part}
                 ).raise_for_status()
    if reader in ("viewer", "labeller"):
        member = next(u["id"] for u in app.state.accounts.users() if u["username"] == "member")
        api.put(base + "/access/assignment", json=dict(userId=member, role=reader)).raise_for_status()
    first, second = ("member", "admin") if reader == "manager" else ("admin", "member")

    def claim(action):
        if reader == "manager":  # a manager is the second person only while holding the record
            item, = [i for i in api.get(base + "/review?includeClaimed=true").json()["items"] if i["id"] == "line/" + decision]
            act(api, base, item, action).raise_for_status()

    by(second)
    claim("claim")
    one, two = (read_all(app, api, base, (), decision_id=decision) for _ in range(2))
    assert sum(answer["status"] == 200 for answer in one.values()) >= 40, len(one)
    claim("release")
    by(first)
    first_pass(base, decision, kept)
    by(second)
    claim("claim")
    three = read_all(app, api, base, (), decision_id=decision)
    told = [entry for entry in changed(one, two, three) if not CLAIMING.search(f"{entry[0]} {entry[1]}")]
    require(not told, told)


# The manager's own claim, taken again after the first opinion, carries its own time.
CLAIMING = re.compile(r"claimedAt|claimExpiresAt|/access .*history")


@pytest.mark.parametrize("verdict", ["OK", "NG"])
@pytest.mark.parametrize("reader", ["inspector", "viewer", "labeller"])
@pytest.mark.parametrize("photo,model", [("a.png", held_pass), ("a.png", model_pass)], ids=["review", "collecting"])
def test_a_first_opinion_on_an_inspected_photo_changes_nothing(team, monkeypatch, photo, model, reader, verdict):
    """Whoever could be asked reads the photo as one nobody decided: no list, count, number or time moves."""
    app, api = team
    if model is model_pass:
        collecting_evidence(monkeypatch)
    api.headers.update(login(api, "admin"))
    base, run, summary = selected_run(app, api, monkeypatch, "첫 의견", photo=photo, model=model)
    if reader != "inspector":
        member = next(u["id"] for u in app.state.accounts.users() if u["username"] == "member")
        api.put(base + "/access/assignment", json=dict(userId=member, role=reader)).raise_for_status()
    names, queries = dict(jid=run.rsplit("/", 1)[1]), RUN_QUERIES
    api.headers.update(login(api, "member"))
    one, two = (read_all(app, api, base, queries, **names) for _ in range(2))
    api.headers.update(login(api, "admin"))
    look(api, run, 1)
    decide(api, run, summary, 1, verdict, 0, visibleMs=617).raise_for_status()
    api.headers.update(login(api, "member"))
    three = read_all(app, api, base, queries, **names)
    told = [entry for entry in changed(one, two, three) if not MOVES.search(f"{entry[0]} {entry[1]}")]
    require(not told, told)


# A claim the reader could take moves with each request; the disk use of the other inspection files and the free space
# of the machine do as well.
MOVES = re.compile(r"claimExpiresAt")


def test_a_pass_an_undo_does_not_bring_back_leaves_an_open_photo_for_a_hidden_reader(team, monkeypatch):
    """The first person passes, changes it to a reject and takes the change back. No undo brings a pass back (C2): the
    photo is a re-check for everyone, and what the inspector answers is a first opinion that waits."""
    app, api = team
    api.headers.update(login(api, "admin"))
    base, run, summary = selected_run(app, api, monkeypatch, "되돌린 변경")
    look(api, run, 1)
    decide(api, run, summary, 1, "OK", 0).raise_for_status()
    decide(api, run, summary, 1, "NG", 1, override=True).raise_for_status()
    api.delete(f"{run}/photos/1/decision", params=dict(
        revision=2, policyRevision=summary["policyRevision"])).raise_for_status()
    assert api.get(run).json()["counts"] == {"REVIEW": 1}
    api.headers.update(login(api, "member"))
    row, = api.get(run + "/photos").json()["items"]
    assert row["decision"] is None and api.get(run).json()["reviewCount"] == 1
    assert [item["photoId"] for item in api.get(base + "/review").json()["items"]] == ["1"]
    decide(api, run, summary, 1, "OK", row["decisionRevision"]).raise_for_status()
    api.headers.update(login(api, "admin"))
    assert api.get(run).json()["counts"] == {"REVIEW": 1}
    assert api.get(run).json()["secondChecks"] == dict(pending=1, agreed=0, disagreed=0, unmatched=0)


def test_the_forecast_hides_a_miss_that_waits_for_its_second_person(team, monkeypatch):
    app, api = team
    collecting_evidence(monkeypatch)
    api.headers.update(login(api, "admin"))
    base, run, summary = selected_run(app, api, monkeypatch, "예측", model=model_pass)
    policy = inspection.run_policy(None, None, None)
    monkeypatch.setattr(report_tables, "model_rows", lambda *_: ({}, {}, {}, policy, [], False))
    facts = dict(threshold=.8, missRateUpper95=None, reason="miss_bound_exceeded")
    monkeypatch.setattr(routing_forecast, "field_gate", lambda p, m, s: field_evidence.apply(p, m, s, facts))
    monkeypatch.setattr("backend.api.v2.routes._model", lambda *_: None)
    url = base + "/models/model/routing-forecast"
    seen = {}
    for moment in ("before", "after"):
        for name in ("admin", "member"):
            api.headers.update(login(api, name))
            answer = api.get(url)
            answer.raise_for_status()
            seen[moment, name] = answer.json()
        if moment == "before":
            api.headers.update(login(api, "admin"))
            look(api, run, 1)
            decide(api, run, summary, 1, "NG", 0, visibleMs=617).raise_for_status()
    assert (seen["before", "admin"]["field"]["missed"], seen["after", "admin"]["field"]["missed"]) == (0, 1)
    require(seen["before", "member"] == seen["after", "member"], seen)
    assert seen["after", "member"]["field"] is None  # unknown, not zero


def test_a_deleted_inspection_keeps_the_first_opinion_hidden(team, monkeypatch):
    app, api = team
    answers = {}
    for verdict in (None, "OK", "NG"):
        api.headers.update(login(api, "admin"))
        base, run, summary = selected_run(app, api, monkeypatch, "같은 이름")
        if verdict:
            look(api, run, 1)
            decide(api, run, summary, 1, verdict, 0, visibleMs=617).raise_for_status()
        api.post(run + "/archive").raise_for_status()
        api.delete(run).raise_for_status()
        kept, = api.get(base + "/inspections?archive=deleted").json()["items"]
        # A manager still reads the record as it was: a pass nobody confirmed was a re-check.
        assert kept["counts"] == {"NG" if verdict == "NG" else "REVIEW": 1}
        api.headers.update(login(api, "member"))
        answers[verdict] = {path: comparable(api.get(base + path), base.rsplit("/", 1)[1])
                            for path in ("/inspections?archive=deleted", "/inspections?archive=all", "/decisions")}
        assert '"counts":{"REVIEW":1}' in answers[verdict]["/inspections?archive=deleted"][1], answers[verdict]
    # The record of the photo is gone too: nothing tells whether its verdict waited, so none is counted.
    with decision_records.connection(store.v2_dir(project_of(app.state.core, base.rsplit("/", 1)[1]))) as db:
        db.execute("delete from mes.decisions where json_extract(body,'$.runId')=?", (run.rsplit("/", 1)[1],))
        db.commit()
    unknown, = api.get(base + "/inspections?archive=deleted").json()["items"]
    require((unknown["counts"], unknown.get("countsHidden")) == ({}, True), unknown)
    require(answers["OK"] == answers["NG"], answers)
    require(answers[None]["/inspections?archive=deleted"] == answers["OK"]["/inspections?archive=deleted"], answers)


# ------------------------------------------------------------------ three ways another cross-check reproduced


def test_a_first_pass_does_not_drop_the_record_from_a_filtered_search(line_records):
    app, api, by, put, first_pass, _ = line_records
    base, decision = put(True)

    def found(**params):
        answer = api.get(base + "/decision-search", params=dict(q="part.png", **params))
        answer.raise_for_status()
        return [row["decisionId"] for row in answer.json()["items"] if row["verdict"] == "재검"]

    by("admin")
    first_pass(base, decision, True)
    by("member")
    require(found() == found(verdict="재검") == [decision], (found(), found(verdict="재검")))


def test_a_first_pass_does_not_change_whether_a_total_is_given(line_records):
    app, api, by, put, first_pass, _ = line_records
    base, decision = put(True)
    by("member")
    before = api.get(base + "/field")
    by("admin")
    first_pass(base, decision, True)
    by("member")
    after = api.get(base + "/field")
    require((before.status_code, before.text) == (after.status_code, after.text), (before.text, after.text))


def test_a_first_pass_does_not_empty_the_reasons(line_records):
    app, api, by, put, first_pass, _ = line_records
    base, decision = put(True)

    def reasons():
        by("member")
        row, = api.get(base + "/decisions").json()["items"]
        assert row["decisionId"] == decision and row["verdict"] == "재검"
        return row["reasons"]

    before = reasons()
    by("admin")
    first_pass(base, decision, True)
    assert before
    require(reasons() == before, (before, reasons()))


def test_the_number_of_a_line_record_counts_the_decisions_this_person_is_shown(line_records):
    """It is a plain count, with and without the two-person check, and a waiting pass does not move it: an inspector
    is given the same number for the record somebody passed as for one nobody decided, and answers with it."""
    _, api, by, put, first_pass, confirm = line_records
    base, decision = put(True)
    by("admin")
    first_pass(base, decision, True)
    by("member")
    assert [item["revision"] for item in api.get(base + "/review?kind=line").json()["items"]] == [0]
    look_line(api, base, decision)
    agreed = confirm(base, decision, revision=0, verdict="OK")
    assert agreed.status_code == 200 and agreed.json()["verdict"] == "합격", agreed.text
    assert agreed.json()["revision"] == len(agreed.json()["overrideHistory"]) == 2


def test_a_project_without_a_two_person_check_keeps_the_plain_count(line_records):
    """Integrations send 0 for a record nobody decided."""
    app, api, by, put, _, confirm = line_records
    base, decision = put(True)
    by("admin")
    with store.transaction(project_of(app.state.core, base.rsplit("/", 1)[1])) as state:
        state["secondCheckPercent"] = 0
        state["accessHistory"] = []  # never switched on
    by("member")
    item, = api.get(base + "/review?kind=line").json()["items"]
    assert item["revision"] == 0
    look_line(api, base, decision)
    confirm(base, decision, revision=0, verdict="OK").raise_for_status()


def test_who_still_has_a_second_opinion_to_give_settles_nothing_and_does_not_control_the_watch(line_records, monkeypatch):
    """An inspector is refused by role. A manager who holds a second check gives their own opinion first."""
    app, api, by, put, _, confirm = line_records
    base, decision = put(True)
    member = next(u["id"] for u in app.state.accounts.users() if u["username"] == "member")
    by("admin")
    run = upload(api, base, ["a.png"])
    terminal(api, run)
    why = dict(revision=1, reason="두 판정을 함께 보고 정리했습니다.")
    settle_photo, settle_line = dict(why, decision="NG", policyRevision=api.get(run).json()["policyRevision"]), dict(why, verdict="NG")
    by("member")
    for method, url, body in (("POST", run + "/photos/1/settlement", settle_photo), ("POST", run + "/watch/pause", None),
                              ("PUT", f"{base}/line-decisions/{decision}/settlement", settle_line)):
        refused = api.request(method, url, json=body)
        assert refused.status_code == 403 and refused.json()["code"] == "forbidden", (url, refused.text)
    by("admin")
    api.put(base + "/access/assignment", json=dict(userId=member, role="manager")).raise_for_status()
    look(api, run, 1)
    decide(api, run, api.get(run).json(), 1, "OK", 0).raise_for_status()
    look_line(api, base, decision)
    confirm(base, decision, revision=0, verdict="OK").raise_for_status()
    by("member")
    held, = [item for item in api.get(base + "/review").json()["items"] if item["kind"] == "second"]
    # A manager holds nothing yet: there is no disagreement to settle.
    for claim, code in ((False, "nothing_to_settle"), (True, "blind_second_check")):
        if claim:
            act(api, base, held, "claim").raise_for_status()
        photo = api.post(run + "/photos/1/settlement", json=dict(
            settle_photo, policyRevision=api.get(run).json()["policyRevision"]))
        line = api.put(f"{base}/line-decisions/{decision}/settlement", json=settle_line)
        assert [(answer.status_code, answer.json()["code"]) for answer in (photo, line)] == [(409, code)] * 2, (photo.text, line.text)
