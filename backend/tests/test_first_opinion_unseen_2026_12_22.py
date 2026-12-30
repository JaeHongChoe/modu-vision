"""A waiting first opinion: one verdict and one set of numbers for every reader, and what was said only for those who
can no longer decide second on the record (``first_said`` compares every read route of a project)."""
import csv
import io
import json
import time

import pytest

from backend.api.v2 import inspection, report_tables, routing_forecast, field_evidence
from backend.tests.first_said import differences, only_what_was_said, show_first_opinions
from backend.tests.photo_shown import look, look_line
from backend.tests.test_api_v2 import png, server  # noqa: F401  (fixture)
from backend.tests.test_crosscheck_verdict import decide, held_pass, model_pass, terminal, upload
from backend.tests.test_review_claude_guard_2026_12_22 import (
    OPEN_TOTALS, RUN_QUERIES, collecting_evidence, first_opinion, line_records, selected_run)  # noqa: F401  (fixture)
from backend.tests.test_review_pace_2026_12_20 import act
from backend.tests.test_team_server import login, team  # noqa: F401  (fixture)

QUERIES = ("/decisions?format=csv", "/decisions?format=jsonl", "/decisions?verdict=재검", "/decisions?verdict=합격",
           "/decision-search?q=part", "/decision-search?q=part&verdict=재검", "/decision-search?q=part&verdict=합격",
           "/decision-search?q=a", "/decision-search?q=a&verdict=재검", "/decision-search?q=a&verdict=불합격",
           "/decision-search?q=a&held=true", "/decision-search?q=part&held=true",
           "/review?kind=line", "/review?kind=line&summary=true", "/review?summary=true", "/review?includeClaimed=true",
           "/inspections?archive=all", *(path for paths in OPEN_TOTALS.values() for path in paths))


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("kept", [True, False], ids=["photo", "part"])
@pytest.mark.parametrize("reader", ["inspector", "manager"])
def test_a_first_pass_of_a_line_photo_reads_as_a_recheck_without_what_was_said(line_records, reader, kept):
    app, api, by, put, first_pass, _ = line_records
    base, decision = put(kept)
    keep = api.post(base + "/inference-keys", json=dict(name="다른 라인")).json()["key"]
    for part in ("part-8", "part-9"):  # others in re-check, so that order and filters have something to tell
        api.post(base + "/models/operating/infer", files={"file": ("part.png", png(int(part[-1])), "image/png")},
                 params=dict(partId=part), headers={"Authorization": "Bearer " + keep, "Idempotency-Key": part}
                 ).raise_for_status()
    first, second = ("member", "admin") if reader == "manager" else ("admin", "member")
    by(first)
    first_pass(base, decision, kept)
    by(second)
    if reader == "manager":  # a manager can decide second only while holding the record
        item, = [i for i in api.get(base + "/review").json()["items"] if i["id"] == "line/" + decision]
        act(api, base, item, "claim").raise_for_status()
    only_what_was_said(differences(app, api, base, QUERIES, decision_id=decision), "actor", "lineSecondCheck{}", "initialVerdict")


@pytest.mark.parametrize("verdict", ["OK", "NG"])
@pytest.mark.parametrize("reader", ["inspector", "manager"])
@pytest.mark.parametrize("photo,model", [("a.png", held_pass), ("a.png", model_pass), ("ng.png", model_pass)],
                         ids=["review", "collecting", "model-reject"])
def test_a_first_opinion_changes_no_verdict_or_number_by_who_reads(team, monkeypatch, photo, model, reader, verdict):
    """Whoever can still decide second reads the current verdict and the numbers everybody reads, also those of a miss
    that is charged at once. The name, the opinion, its time and memo and that it waits are left out."""
    app, api = team
    if (photo, model) == ("a.png", model_pass):
        collecting_evidence(monkeypatch)
    api.headers.update(login(api, "admin"))
    base, run, summary = selected_run(app, api, monkeypatch, "첫 의견", photo=photo, model=model)
    first_opinion(api, base, run, summary, verdict, reader, override=photo == "ng.png")
    found = differences(app, api, base, (*QUERIES, *RUN_QUERIES), jid=run.rsplit("/", 1)[1])
    only_what_was_said(found, "decision", "reviewer", "reviewedAt", "secondCheck", "humanVerdict")


@pytest.mark.parametrize("verdict", ["OK", "NG"])
@pytest.mark.parametrize("reader", ["viewer", "labeller", "manager"])
def test_nothing_is_left_out_for_who_cannot_decide_second(team, monkeypatch, reader, verdict):
    """A viewer and a labeller decide on no inspected photo; a manager who holds no check offers no second opinion."""
    app, api = team
    api.headers.update(login(api, "admin"))
    base, run, summary = selected_run(app, api, monkeypatch, "첫 의견")
    member = next(u["id"] for u in app.state.accounts.users() if u["username"] == "member")
    api.put(base + "/access/assignment", json=dict(userId=member, role=reader)).raise_for_status()
    look(api, run, 1)
    decide(api, run, summary, 1, verdict, 0, visibleMs=617).raise_for_status()
    api.headers.update(login(api, "member"))
    row, = api.get(run + "/photos").json()["items"]
    assert row["reviewer"] == "admin" and row["secondCheck"] == "pending"
    assert differences(app, api, base, (*QUERIES, *RUN_QUERIES), jid=run.rsplit("/", 1)[1]) == []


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


def test_the_forecast_counts_a_miss_at_once_for_every_reader(team, monkeypatch):
    app, api = team
    collecting_evidence(monkeypatch)
    api.headers.update(login(api, "admin"))
    base, run, summary = selected_run(app, api, monkeypatch, "예측", model=model_pass)
    policy = inspection.run_policy(None, None, None)
    monkeypatch.setattr(report_tables, "model_rows", lambda *_: ({}, {}, {}, policy, [], False))
    facts = dict(threshold=.8, missRateUpper95=None, reason="miss_bound_exceeded")
    monkeypatch.setattr(routing_forecast, "field_gate", lambda p, m, s: field_evidence.apply(p, m, s, facts))
    monkeypatch.setattr("backend.api.v2.routes._model", lambda *_: None)
    seen = {}
    for moment in ("before", "after"):
        for name in ("admin", "member"):
            api.headers.update(login(api, name))
            seen[moment, name] = api.get(base + "/models/model/routing-forecast").raise_for_status().json()
        if moment == "before":
            api.headers.update(login(api, "admin"))
            look(api, run, 1)
            decide(api, run, summary, 1, "NG", 0, visibleMs=617).raise_for_status()
    for name in ("admin", "member"):
        assert (seen["before", name]["field"]["missed"], seen["after", name]["field"]["missed"]) == (0, 1)
    assert seen["after", "member"] == seen["after", "admin"]


def test_a_deleted_inspection_keeps_one_set_of_counts(team, monkeypatch):
    app, api = team
    for verdict in ("OK", "NG"):
        api.headers.update(login(api, "admin"))
        base, run, summary = selected_run(app, api, monkeypatch, "삭제한 검사")
        look(api, run, 1)
        decide(api, run, summary, 1, verdict, 0, visibleMs=617).raise_for_status()
        api.post(run + "/archive").raise_for_status()
        api.delete(run).raise_for_status()
        told, = api.get(base + "/inspections?archive=deleted").json()["items"]
        assert told["counts"] == {"NG" if verdict == "NG" else "REVIEW": 1}
        api.headers.update(login(api, "member"))
        kept, = api.get(base + "/inspections?archive=deleted").json()["items"]
        assert (kept["counts"], kept["reviewCount"]) == (told["counts"], told["reviewCount"])
        assert kept.get("secondChecks") is None and kept.get("unconfirmedPassCount") is None
        only_what_was_said(differences(app, api, base, QUERIES))


# ------------------------------------------------------------------ line records


@pytest.mark.usefixtures("opened_release")
def test_a_first_pass_is_found_as_a_recheck_and_keeps_a_reason(line_records):
    app, api, by, put, first_pass, _ = line_records
    base, decision = put(True)
    by("member")
    row, = api.get(base + "/decisions").json()["items"]
    before = row["reasons"]
    by("admin")
    first_pass(base, decision, True)
    by("member")
    found = [api.get(base + "/decision-search", params=dict(q="part.png", **params)).raise_for_status().json()["items"]
             for params in ({}, dict(verdict="재검"))]
    assert [[row["decisionId"] for row in items] for items in found] == [[decision]] * 2
    assert not api.get(base + "/decision-search", params=dict(q="part.png", verdict="합격")).json()["items"]
    row, = api.get(base + "/decisions").json()["items"]
    # The model's own reason stands; that somebody passed the part is not told.
    assert row["verdict"] == "재검" and row["reasons"] == before and before


@pytest.mark.usefixtures("opened_release")
def test_the_number_of_a_line_record_is_the_plain_count_for_everybody(line_records):
    """An inspector gets the number of the stored record with the queue, not the history it counts, and answers with it."""
    _, api, by, put, first_pass, confirm = line_records
    base, decision = put(True)
    by("admin")
    first_pass(base, decision, True)
    by("member")
    item, = api.get(base + "/review?kind=line").json()["items"]
    assert item["revision"] == 1
    row, = api.get(base + "/decisions").json()["items"]
    assert row["overrideHistory"] == []
    look_line(api, base, decision)
    agreed = confirm(base, decision, revision=1, verdict="OK")
    assert agreed.status_code == 200 and agreed.json()["verdict"] == "합격", agreed.text
    assert agreed.json()["revision"] == len(agreed.json()["overrideHistory"]) == 2


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("line", [False, True], ids=["inspection", "line"])
def test_taking_back_a_pass_of_somebody_else_that_waits_is_refused_and_leaves_no_trace(line_records, line):
    """``DELETE`` answers a possible second person as on a photo nobody decided (SB-rc-guard-1-1): neither the answer
    nor the history tells more than the verdict everybody reads."""
    app, api, by, put, first_pass, confirm = line_records
    base, decision = put(True)
    by("admin")
    if line:
        first_pass(base, decision, True)
    else:
        run = upload(api, base, ["a.png"])
        policy = terminal(api, run)["policyRevision"]
        look(api, run, 1)
        decide(api, run, api.get(run).json(), 1, "OK", 0).raise_for_status()
        api.delete(run + "/photos/1/decision", params=dict(revision=1, policyRevision=policy)).raise_for_status()
        undecided = api.delete(run + "/photos/1/decision", params=dict(revision=2, policyRevision=policy))
        decide(api, run, api.get(run).json(), 1, "OK", 2).raise_for_status()
    stored = api.get(base + "/decisions").json()
    by("member")
    refused = (confirm(base, decision, revision=1, verdict=None) if line else
               api.delete(run + "/photos/1/decision", params=dict(revision=2, policyRevision=policy)))   # as they are shown it
    assert refused.status_code == 409 and "admin" not in refused.text and "합격" not in refused.text, refused.text
    assert refused.json()["code"] == ("revision_conflict" if line else "no_decision")
    if not line:
        assert refused.json() == undecided.json()
    by("admin")
    assert api.get(base + "/decisions").json() == stored


# The fields that carry who gave an opinion, when, and how long the photo was on their screen (keys, and CSV columns).
WHO, WHEN, HOW_LONG = {"reviewer", "firstReviewer", "actor", "검토자"}, {"reviewedAt", "at", "검토 시각", "검토 시각(UTC)"}, {"visibleMs"}
# The columns of the decisions CSV with a time of the inspection or the model: to the minute it is that of the opinion too.
OTHER_TIMES = {"시각", "시각(UTC)", "모델", "모델 생성 시각", "모델 생성 시각(UTC)"}   # of the inspection and of the model


def table(answer):
    """The rows of a CSV answer by column, with the history as the list it is written from."""
    rows = list(csv.DictReader(io.StringIO(answer.content.decode("utf-8-sig"))))
    return [{key: json.loads(cell) if key == "판정 변경 이력" else cell for key, cell in row.items()} for row in rows]


def carried(answer):
    """``{(field, value)}`` of every such field of an answer that is not empty, wherever it stands. The same letters or
    digits inside an id, a link or another field are not looked at."""
    found = set()

    def walk(value):
        if isinstance(value, dict):
            for key, item in value.items():
                if key in WHO | WHEN | HOW_LONG and item not in (None, ""):
                    found.add((key, item if isinstance(item, (str, int)) else json.dumps(item, ensure_ascii=False)))
                walk(item)
        elif isinstance(value, list):
            for item in value:
                walk(item)

    walk(table(answer) if "csv" in answer.headers["content-type"] else answer.json())
    return found


@pytest.mark.usefixtures("opened_release")
def test_a_line_record_answers_an_undo_as_undecided_and_the_reject_of_the_same_person_is_an_objection(line_records):
    """An undo says "somebody has decided" when it is taken as an objection (``verdicts.undo_action``). So it is that only
    from who is shown the first opinion. The case for a photo is above; its reject is in ``test_first_opinion_reader``."""
    app, api, by, put, first_pass, confirm = line_records
    base, decision = put(True)
    by("member")
    undecided = confirm(base, decision, revision=0, verdict=None)
    by("admin")
    first_pass(base, decision, True)
    record = lambda: api.get(base + "/decisions").json()["items"][0]
    stored = record()
    assert stored["lineSecondCheck"]["state"] == "pending"
    by("member")
    refused = confirm(base, decision, revision=1, verdict=None)
    assert undecided.status_code == refused.status_code == 409 and refused.json() == undecided.json()
    by("admin")
    assert record() == stored
    by("member")
    assert confirm(base, decision, revision=1, verdict="NG").status_code == 200
    by("admin")
    said, told = record(), record()["overrideHistory"]
    assert said["verdict"] != "합격" and (said.get("lineSecondCheck") or {}).get("state") != "pending"
    assert (told[-1]["actor"], told[-1]["event"], told[-1]["secondCheck"]) == ("member", "disagreement", "disagreed"), told
    assert [entry["actor"] for entry in told] == ["admin", "member"]


def test_taking_back_a_reject_of_somebody_else_is_the_second_opinion_and_the_photo_a_recheck(team, monkeypatch):
    """A reject counts at once for every reader, so it is not hidden (ruling of 08:14, section 12 of the joined branch).
    What a second person takes back is stored as a different opinion, and nobody is named to them before or by it."""
    app, api = team
    api.headers.update(login(api, "admin"))
    base, run, summary = selected_run(app, api, monkeypatch, "불합격의 다른 의견")
    time.sleep(1.1)    # the second of the first opinion is no other time of the inspection
    decide(api, run, summary, 1, "NG", 0, visibleMs=617).raise_for_status()
    record, = api.get(base + "/decisions").json()["items"]
    at = record["overrideHistory"][0]["at"]
    history = {("actor", "admin"), ("at", at), ("visibleMs", 617)}
    places = {
        run + "/photos": {("reviewer", "admin"), ("reviewedAt", at)}, run + "/rows": {("reviewer", "admin"), ("reviewedAt", at)},
        run + "/results.csv": {("검토자", "admin"), *((column, at[:16].replace("T", " ")) for column in ("검토 시각", "검토 시각(UTC)"))},
        base + "/decisions": history, base + "/decisions?format=csv": history, base + "/decision-search?q=a": history,
        base + "/review": {("firstReviewer", "admin")}, base + "/review?kind=second": {("firstReviewer", "admin")}}
    # Where each answer says it: read by the administrator, who gave it, and by this same person once first opinions are
    # displayed (the queue asks only them, the time on the screen is told only to managers). These are the fields to be empty.
    told = {url: carried(api.get(url).raise_for_status()) for url in places}
    api.headers.update(login(api, "member"))
    show_first_opinions(app, base, True)
    assert {url: told[url] | carried(api.get(url).raise_for_status()) for url in places} == places
    show_first_opinions(app, base, False)
    before = [api.get(url).raise_for_status() for url in places]
    row, = before[0].json()["items"]
    assert (row["decision"], row["reviewer"], row["reviewedAt"], row.get("secondCheck")) == ("NG", None, None, None)
    assert before[3].json()["items"][0]["overrideHistory"] == [{"revision": 1}]
    (result,), (kept,) = table(before[2]), table(before[4])
    assert (result["검토자"], result["검토 시각"], result["검토 시각(UTC)"], kept["판정 변경 이력"]) == ("", "", "", [{"revision": 1}])
    item, = before[7].json()["items"]
    assert item["confirmsReject"] and item["blind"] and "decision" not in item
    undone = api.delete(run + "/photos/1/decision", params=dict(revision=1, policyRevision=summary["policyRevision"]))
    assert undone.status_code == 200, undone.text
    minute = at[:16].replace("T", " ")    # as a CSV writes a time
    for answer in (*before, undone):
        assert carried(answer) == set(), (answer.url, carried(answer))
        # Nor under any other name: who and when stand nowhere in the text. (The digits of 617 can stand in a random id.)
        assert not [word for word in ("admin", at[:19]) if word in answer.text], (answer.url, answer.text)
    for answer in (before[2], before[4]):
        named = [key for row in table(answer) for key, cell in row.items() if minute in str(cell) and key not in OTHER_TIMES]
        assert not named, (answer.url, named)
    for reader in ("member", "admin"):
        api.headers.update(login(api, reader))
        assert api.get(run).json()["counts"] == {"REVIEW": 1}
        row, = api.get(run + "/photos").json()["items"]
        assert (row["decision"], row["verdict"], row["returnedForDisagreement"]) == (None, "REVIEW", True), row
        record, = api.get(base + "/decisions").json()["items"]
        assert record["verdict"] == "재검" and [event["event"] for event in record["overrideHistory"]] == [
            "decision", "disagreement"], record


@pytest.mark.usefixtures("opened_release")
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
