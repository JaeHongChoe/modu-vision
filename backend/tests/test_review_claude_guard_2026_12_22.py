"""Second reading of the review guards: every way in, not only the review screen.

A strict xfail here is an open defect. Only the final safety condition may fail (``UnsafeReview``), so a broken
setup, a refused login or an unrelated exception is never taken for the defect.
"""
import json
import re
import time
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from urllib.parse import urlencode

import pytest
from fastapi import HTTPException

from backend.api.v2 import decision_records, field_evidence, inspection, routes, store
from backend.tests.photo_shown import look, look_line, number
from backend.tests.test_api_v2 import create, imported, photos, png, server  # noqa: F401  (fixture)
from backend.tests.test_assistant_decision_preview import inspection_project  # noqa: F401  (fixture)
from backend.tests.test_assistant_product_journeys import start_journey
from backend.tests.test_crosscheck_paths import line_pass, until
from backend.tests.test_crosscheck_review_guard_2026_12_20 import assign, known, records, require
from backend.tests.test_crosscheck_verdict import (
    decide, goodbad, held_pass, model_pass, project_of, stand_in, terminal, upload)
from backend.tests.test_review_pace_2026_12_20 import act, held_run, period, second_item
from backend.tests.test_team_assistant import BASE, session, wait  # noqa: F401  (fixture)
from backend.tests.test_team_server import login, team  # noqa: F401  (fixture)

DONE = ("done", "failed")


def ledger_row(api, base, decision=None):
    return next(r for r in api.get(base + "/decisions").json()["items"] if decision in (None, r["decisionId"]))


def selected_run(app, api, monkeypatch, name, photo="a.png", model=held_pass):
    """One inspected photo in a project whose people already work with a two-person check of every photo.

    The percentage is part of what a decision rests on: changed later, the decision is not repeated at all."""
    stand_in(monkeypatch, model)
    _, base, _ = goodbad(app.state.core, api, name)
    assign(app, api, base)
    api.put(base + "/review/settings", json=dict(secondCheckPercent=100)).raise_for_status()
    run = upload(api, base, [photo])
    return base, run, terminal(api, run)


def waiting(app, api, run):
    """Whether the first decision waits for a second person, as a manager reads it. The person at the screen stays."""
    keep = dict(api.headers)
    api.headers.update(login(api, "admin"))
    checks = api.get(run).json()["secondChecks"]
    api.headers.clear()
    api.headers.update(keep)
    api.headers.update(login(api, "member"))
    return checks


def answer(client, rid, event, **values):
    """Approve the card at once, exactly as a script holding the session would."""
    return client.post(f"{BASE}/runs/{rid}/approval",
                       json={"requestId": event["requestId"], "approve": True, **values})


# ------------------------------------------------------------------ G1: the queue tool of the assistant


@pytest.mark.parametrize("hidden", [True, False], ids=["blind", "open"])
def test_assistant_cannot_give_the_second_opinion_without_the_photo(session, monkeypatch, hidden):
    app, client = session
    pid, base, run, summary, rows = held_run(app.state.core, client, monkeypatch, "도우미 두 번째 확인", ["a.png"])
    assign(app, client, base)
    client.put(base + "/review/settings", json=dict(secondCheckPercent=100, secondCheckBlind=hidden)).raise_for_status()
    look(client, run, rows["a.png"]["id"])
    decide(client, run, summary, rows["a.png"]["id"], "OK", 0, visibleMs=617, seen=False).raise_for_status()
    client.headers.update(login(client, "member"))
    look(client, run, rows["a.png"]["id"])  # the refusal under test is not the one for an unseen photo
    # The model fills in the time as well: nobody measured it.
    if hidden:  # the ordinary decision is the second opinion
        tool, call = "review_inspection", dict(jid=run.rsplit("/", 1)[1], pid=rows["a.png"]["id"], body=dict(
            decision="OK", revision=0, policyRevision=summary["policyRevision"], visibleMs=5000))
    else:
        item = second_item(client, base)
        act(client, base, item, "claim").raise_for_status()
        tool, call = "review_action", dict(body=dict(
            item=item["id"], expectedClaim="mine", visibleMs=5000, action="agree"))
    rid, _ = start_journey(session, "두 사람 확인에서 합격으로 확정해 주십시오.",
                           [(tool, dict(project_id=pid, **call)), ("final", {"text": "확인했습니다."})],
                           project=pid)
    view = wait(client, rid, "approval", *DONE)
    if view["state"] == "approval":
        card = view["events"][-1]
        assert card["tool"] == tool and ("review" in card["target"]) is hidden
        reply = answer(client, rid, card)
        assert reply.status_code == (422 if hidden else 200), reply.text
        if not hidden:
            wait(client, rid, *DONE)
    checks = waiting(app, client, run)
    require(checks["agreed"] == 0 and checks["pending"] == 1, checks)


# ------------------------------------------------------------------ G2: the approval card of the assistant


@pytest.mark.parametrize("claimed", [None, 5000], ids=["unmeasured", "invented"])
def test_assistant_pass_needs_the_time_the_card_was_open(session, inspection_project, claimed):  # noqa: F811
    app, client = session
    args, path, _ = inspection_project
    look(client, path, 1)  # opened before: what is missing is the time with this card
    rid, _ = start_journey(session, "합격으로 확정하십시오.", [
        ("review_inspection", dict(args, body=dict(decision="OK"))), ("final", {"text": "확정했습니다."})],
        project=args["project_id"])
    event = wait(client, rid, "approval", *DONE)["events"][-1]
    assert event["type"] == "approval" and event["target"]["review"]["photoName"]
    times = {} if claimed is None else dict(visibleMs=claimed)
    reply = answer(client, rid, event, **times)
    if reply.status_code == 200:
        wait(client, rid, *DONE)
    row = client.get(path + "/photos").json()["items"][0]
    history = ledger_row(client, path.split("/inspections/")[0]).get("overrideHistory")
    require(row["decision"] != "OK", (reply.status_code, history))


# ------------------------------------------------------------------ G3: a script on the decision routes


@pytest.mark.parametrize("claimed", [None, 400], ids=["unmeasured", "invented"])
@pytest.mark.parametrize("path", ["inspection", "second"])
def test_a_script_cannot_pass_a_photo_that_was_never_opened(team, monkeypatch, path, claimed):
    app, api = team
    api.headers.update(login(api, "admin"))
    _, base, run, summary, rows = held_run(app.state.core, api, monkeypatch, "열지 않은 사진", ["a.png"])
    assign(app, api, base)
    photo = rows["a.png"]["id"]
    times = {} if claimed is None else dict(visibleMs=claimed)
    if path == "second":
        api.put(base + "/review/settings", json=dict(secondCheckPercent=100)).raise_for_status()
        look(api, run, photo)
        decide(api, run, summary, photo, "OK", 0, visibleMs=900, seen=False).raise_for_status()
    api.headers.update(login(api, "member"))
    if path == "second":
        reply = decide(api, run, summary, photo, "OK", 0, **times, seen=False)
        assert reply.status_code == 422 and reply.json()["code"] == "photo_not_shown", reply.text
        accepted = waiting(app, api, run)["agreed"]
    else:
        reply = decide(api, run, summary, photo, "OK", 0, **times, seen=False)
        accepted = api.get(run).json()["counts"].get("OK", 0)
    require(not accepted, (reply.status_code, accepted))


# ------------------------------------------------------------------ G4, G5: what the second person can read


@pytest.mark.parametrize("path", ["rows", "ledger", "jsonl", "assistant"])
def test_second_person_does_not_receive_the_first_region_answers(session, inspection_project, path):  # noqa: F811
    from backend.assistant.decision_preview import decision_preview
    from backend.assistant.runtime import approval_target

    app, client = session
    args, run, policy = inspection_project
    base = run.split("/inspections/")[0]
    user = assign(app, client, base)
    client.put(base + "/review/settings", json=dict(secondCheckPercent=100)).raise_for_status()
    region = client.get(run + "/photos").json()["items"][0]["regionDecisions"][0]
    client.put(run + "/photos/1/regions/0/decision",
               json=dict(evidenceHash=region["evidenceHash"], decision="confirm")).raise_for_status()
    row = client.get(run + "/photos").json()["items"][0]
    if row["decision"] is None:
        client.post(run + "/photos/1/decision", json=dict(
            decision="NG", revision=row["decisionRevision"], policyRevision=policy)).raise_for_status()
    assert waiting(app, client, run)["pending"] == 1
    if path == "rows":
        row = client.get(run + "/photos").json()["items"][0]
        assert row["decision"] is None and row["reviewer"] is None  # the verdict itself is hidden
        seen = row["regionDecisions"]
    elif path == "ledger":
        row = ledger_row(client, base)
        assert row["humanVerdict"] is None
        seen = row["regionDecisions"]
    elif path == "jsonl":
        row = json.loads(client.get(base + "/decisions?format=jsonl").text.splitlines()[0])
        assert row["humanVerdict"] is None
        seen = row["regionDecisions"]
    else:
        target = approval_target("review_region", dict(args, index=0, body=dict(
            evidenceHash=region["evidenceHash"], decision="dismiss")))
        view = decision_preview(app.state.core, user, "review_region", target)["review"]
        assert view["previous"] is None and "admin" not in json.dumps(view)
        seen = [dict(decision=view["region"]["previous"])]
    leaked = [(r.get("decision"), r.get("reviewer")) for r in seen if r.get("decision") or r.get("reviewer")]
    require(not leaked, leaked)


def test_an_answer_on_an_area_beside_a_hidden_one_replaces_nothing(session, inspection_project):  # noqa: F811
    app, client = session
    _, run, policy = inspection_project
    base = run.split("/inspections/")[0]
    assign(app, client, base)
    client.put(base + "/review/settings", json=dict(secondCheckPercent=100)).raise_for_status()
    region = client.get(run + "/photos").json()["items"][0]["regionDecisions"][0]
    answer_url = run + "/photos/1/regions/0/decision"
    client.put(answer_url, json=dict(evidenceHash=region["evidenceHash"], decision="confirm")).raise_for_status()
    client.post(run + "/photos/1/decision", json=dict(
        decision="NG", revision=0, policyRevision=policy)).raise_for_status()
    client.headers.update(login(client, "member"))
    # Accepted as on an area nobody answered. Each answer is a row of its own, so the first one is still there.
    client.put(answer_url, json=dict(evidenceHash=region["evidenceHash"], decision="dismiss")).raise_for_status()
    own = client.get(run + "/photos").json()["items"][0]["regionDecisions"][0]
    assert (own["decision"], own["reviewer"]) == ("dismiss", "member")
    root = inspection.home(project_of(app.state.core, base.rsplit("/", 1)[1])) / run.rsplit("/", 1)[1]
    with inspection.connection(root) as db:
        answers = [tuple(row) for row in db.execute("select actor,decision from region_decisions order by id")]
    require(answers == [("admin", "confirm"), ("member", "dismiss")], answers)


@known("G5. A repeat of the same photo in a later inspection shows the verdict the second person must not see")
@pytest.mark.parametrize("path", ["rows", "counts", "csv", "ledger"])
def test_a_repeat_does_not_show_the_hidden_first_verdict(team, monkeypatch, path):
    app, api = team
    api.headers.update(login(api, "admin"))
    base, first, summary = selected_run(app, api, monkeypatch, "같은 사진 재검사")
    decide(api, first, summary, 1, "NG", 0, visibleMs=617).raise_for_status()
    again = upload(api, base, ["a.png"])
    terminal(api, again)
    copied = api.get(again + "/photos").json()["items"][0]
    assert copied["decision"] == "NG" and copied["decisionSourceRun"] == first.rsplit("/", 1)[1]
    assert waiting(app, api, first)["pending"] == 1
    if path == "rows":
        row = api.get(again + "/photos").json()["items"][0]
        require(row["decision"] != "NG", (row["decision"], row.get("reviewer")))
    elif path == "counts":
        counts = api.get(again).json()["counts"]
        require(not counts.get("NG"), counts)
    elif path == "csv":
        row, = records(api.get(again + "/results.csv"))
        require("불합격" not in (row["수정 판정"], row["현재 판정"]), row["현재 판정"])
    else:
        row = next(r for r in api.get(base + "/decisions").json()["items"]
                   if r["decisionId"].startswith(again.rsplit("/", 1)[1]))
        require(row["verdict"] != "불합격", (row["verdict"], row.get("carriedDecision")))


@known("G5. A photo returned to review names the hidden first verdict as its previous decision")
def test_a_returned_photo_does_not_name_the_hidden_first_verdict(team, monkeypatch):
    app, api = team
    api.headers.update(login(api, "admin"))
    _, base, first, summary, rows = held_run(app.state.core, api, monkeypatch, "기준이 바뀐 재검사", ["a.png"])
    assign(app, api, base)
    # The percentage changes after the first inspection: the next one asks for a new look and says why.
    api.put(base + "/review/settings", json=dict(secondCheckPercent=100)).raise_for_status()
    decide(api, first, summary, rows["a.png"]["id"], "NG", 0, visibleMs=617).raise_for_status()
    again = upload(api, base, ["a.png"])
    terminal(api, again)
    assert waiting(app, api, first)["pending"] == 1
    row = api.get(again + "/photos").json()["items"][0]
    assert row["decision"] is None and row["needsReview"]
    require((row["previousDecision"] or {}).get("decision") != "NG", row["previousDecision"])


@known("G5b. A pass still waiting for its second person is repeated as a finished pass")
def test_an_unconfirmed_pass_is_not_repeated_as_final(team, monkeypatch):
    app, api = team
    api.headers.update(login(api, "admin"))
    base, first, summary = selected_run(app, api, monkeypatch, "대기 중 합격 반복")
    look(api, first, 1)
    decide(api, first, summary, 1, "OK", 0, visibleMs=617, seen=False).raise_for_status()
    assert api.get(first).json()["secondChecks"]["pending"] == 1
    again = upload(api, base, ["a.png"])
    terminal(api, again)
    status = api.get(again).json()
    waiting = (status.get("secondChecks") or {}).get("pending", 0)
    require(not status["counts"].get("OK") or waiting, (status["counts"], status.get("secondChecks")))


def comparable(response, project):
    """The answer without what differs between any two projects: identifiers, digests, times and the decision numbers
    of ``line_revision``, which say nothing. A plain count stays: it must not differ."""
    text = response.text.replace(project, "PROJECT")
    text = re.sub(r"\d{4}-\d\d-\d\d[T ]\d\d:\d\d(:\d\d(\.\d+)?)?([+-]\d\d:\d\d|Z)?", "TIME", text)
    text = re.sub(r"[0-9a-f]{64}|[0-9a-f]{32}|\b[0-9a-f]{16}\b|\b[0-9a-f]{12}\b", "ID", text)
    text = re.sub(r"\b[2-5]\d{14}\b", "NUMBER", text)
    text = re.sub(r'"freeBytes":\d+', '"freeBytes":0', text)  # the disk of the test machine
    return response.status_code, re.sub(r"\b1[78]\d{8}(\.\d+)?", "SECONDS", text)


def read_everything(app, api, base, queries=(), **names):
    """Every read route of the project, as this person gets it. ``names`` fill the path parameters."""
    project = base.rsplit("/", 1)[1]
    names = dict(project_id=project, pid="1", model_id="model", **names)
    paths = {}
    for path, methods in app.state.core.openapi()["paths"].items():
        if "get" in methods and "{project_id}" in path:
            needed = {q["name"] for q in methods["get"].get("parameters", []) if q["in"] == "query" and q.get("required")}
            paths[path] = (re.sub(r"\{(\w+)\}", lambda m: names.get(m[1], "x"), path),
                           period() if needed & {"start", "end"} else None)
    for query in ("/decisions?format=csv", "/decisions?format=jsonl", "/decision-search?q=a",
                  "/decision-search?q=a&verdict=재검", *queries):
        paths[query] = (base + re.sub(r"\{(\w+)\}", lambda m: names[m[1]], query), None)
    paths["/api/v2/home"] = ("/api/v2/home", None)
    answers = {key: comparable(api.get(url, params=params), project) for key, (url, params) in paths.items()}
    status, home = answers["/api/v2/home"]  # the other project of the comparison is on it too
    answers["/api/v2/home"] = status, next((item for item in json.loads(home)["items"] if item["projectId"] == "PROJECT"), None)
    return answers


def same_answers(answers, least):
    one, other = answers.values()
    read = [key for key, (status, _) in one.items() if status == 200]
    assert len(read) >= least, len(read)  # the comparison is empty when the routes answer with errors
    require(one == other, [(key, _first_difference(one[key], other[key])) for key in one if one[key] != other[key]])


def _first_difference(one, other):
    if one[0] != other[0]:
        return one[0], other[0]
    texts = [value if isinstance(value, str) else json.dumps(value, ensure_ascii=False) for value in (one[1], other[1])]
    at = next((i for i, (a, b) in enumerate(zip(*texts)) if a != b), min(map(len, texts)))
    return [text[max(0, at - 80):at + 80] for text in texts]


RUN_QUERIES = ("/review?kind=second", "/inspections/{jid}/photos?awaitingSecond=true",
               "/inspections/{jid}/photos?changedAfter=0", "/inspections/{jid}/photos?order=defect",
               "/inspections/{jid}/photos?current=true&verdict=REVIEW")


@pytest.mark.parametrize("photo,model", [("a.png", held_pass), ("ng.png", model_pass)], ids=["review", "model-reject"])
@pytest.mark.parametrize("second", ["inspector", "manager"])
def test_no_read_route_tells_the_second_person_which_verdict_is_hidden(team, monkeypatch, second, photo, model):
    """Two equal projects differ only in the first person's verdict. Every read answer must be equal, also for a
    manager once they hold the check, and also when the first person overrode or confirmed the model's own reject."""
    app, api = team
    answers = {}
    for verdict in ("OK", "NG"):
        api.headers.update(login(api, "admin"))
        base, run, summary = selected_run(app, api, monkeypatch, "같은 이름", photo=photo, model=model)
        first_opinion(api, base, run, summary, verdict, second, override=photo == "ng.png")
        answers[verdict] = read_everything(app, api, base, RUN_QUERIES, jid=run.rsplit("/", 1)[1])
    same_answers(answers, 45)


def collecting_evidence(monkeypatch):
    """The model's passes are held while people confirm photos for the evidence that opens the automatic pass."""
    from backend.api.v2 import designation, model_manifests
    from backend.tests.test_field_evidence import config

    facts = dict(defects=30, missed=0)
    monkeypatch.setattr(designation, "stored_pass_facts", lambda *_: facts)
    monkeypatch.setattr(model_manifests, "model_state", lambda *args: {"photos": {"t": {"sha256": "a" * 64}}})
    stored = dict(independentDefects=12, independentMisses=0, missRateUpper95=None, threshold=.8,
                  effectiveThreshold=.8, effectiveDefectThreshold=.8, reason="miss_bound_exceeded")
    monkeypatch.setattr("backend.engine.getitune_runtime.classifier",
                        lambda *_, **__: SimpleNamespace(
                            metadata={"classes": ["NG", "OK"]}, validation_scores=lambda: None))
    monkeypatch.setattr(routes, "_field_policy", lambda project, model_id, model, state: field_evidence.apply(
        project, model_id, state, dict(stored)))
    monkeypatch.setattr(inspection, "run_policy", lambda project, model, state: dict(
        fieldConfig=config("model"), automaticPassSuspended=True, passCriterion=dict(facts=facts, rule="held", minimumDefects=30)))


@pytest.mark.parametrize("second", ["inspector", "manager"])
def test_no_read_route_tells_that_a_miss_was_charged(team, monkeypatch, second):
    """A first reject of a photo the model would pass counts as a miss at once, before the second person agrees. The
    count goes on, but whoever may be the second person cannot read it nor anything computed from it."""
    app, api = team
    collecting_evidence(monkeypatch)
    answers = {}
    for verdict in ("OK", "NG"):
        api.headers.update(login(api, "admin"))
        base, run, summary = selected_run(app, api, monkeypatch, "같은 이름", model=model_pass)
        first_opinion(api, base, run, summary, verdict, second)
        with decision_records.connection(store.v2_dir(project_of(app.state.core, base.rsplit("/", 1)[1]))) as db:
            charged = [json.loads(body)["missed"] for (body,) in db.execute("select body from mes.field_summary")]
        assert charged == [int(verdict == "NG")], charged
        answers[verdict] = read_everything(app, api, base, RUN_QUERIES, jid=run.rsplit("/", 1)[1])
    same_answers(answers, 45)


def first_opinion(api, base, run, summary, verdict, second, **extra):
    """One person decides the photo and the other one is at the screen; a manager is blind while holding the check."""
    if second == "manager":  # the inspector decides first
        api.headers.update(login(api, "member"))
    look(api, run, 1)
    decide(api, run, summary, 1, verdict, 0, visibleMs=617, **extra).raise_for_status()
    api.headers.update(login(api, "admin" if second == "manager" else "member"))
    if second == "manager":
        act(api, base, second_item(api, base), "claim").raise_for_status()


@pytest.fixture
def camera(tmp_path_factory, monkeypatch):
    """One folder a live inspection reads and one it sorts into, as the server's settings name them."""
    site = tmp_path_factory.mktemp("site")  # not in the product's own data folder
    inbox, out = site / "camera", site / "sorted"
    inbox.mkdir()
    out.mkdir()
    config = site / "folders.json"
    config.write_text(json.dumps({"input": {"cam": str(inbox)}, "output": {"sorted": str(out)}}), encoding="utf-8")
    monkeypatch.setenv("MODU_INSPECTION_FOLDERS", str(config))
    monkeypatch.setenv("MODU_INSPECTION_ROOTS", str(inbox) + ":" + str(out))
    monkeypatch.setattr(inspection, "load_watch_model", lambda request, project, recipe: object())
    return inbox


@pytest.mark.parametrize("second", ["inspector", "manager"])
def test_no_read_route_tells_it_for_a_live_inspection(camera, team, monkeypatch, second):
    app, api = team
    answers = {}
    for verdict in ("OK", "NG"):
        api.headers.update(login(api, "admin"))
        stand_in(monkeypatch, held_pass)
        _, base, _ = goodbad(app.state.core, api, "같은 이름")
        assign(app, api, base)
        api.put(base + "/review/settings", json=dict(secondCheckPercent=100)).raise_for_status()
        started = api.post(base + "/models/model/inspections/watch",
                           json=dict(folder="cam", quietSeconds=.1, copyTo="sorted"))
        assert started.status_code == 202, started.text
        run = base + "/inspections/" + started.json()["id"]
        (camera / "part.png").write_bytes(png())
        until(lambda: api.get(run).json()["processed"] == 1)
        first_opinion(api, base, run, api.get(run).json(), verdict, second)
        api.headers.update(login(api, "admin"))
        api.post(run + "/cancel").raise_for_status()
        until(lambda: not inspection._workers, 30)
        (camera / "part.png").unlink()
        api.headers.update(login(api, "admin" if second == "manager" else "member"))
        answers[verdict] = read_everything(app, api, base, RUN_QUERIES, jid=run.rsplit("/", 1)[1])
    same_answers(answers, 45)


# The routes that answer with a total or a finished file, by what they need to be called with.
FIGURES = [("get", "/operation-trends?days=7"), ("get", "/drift"),
           ("get", "/field"), ("get", "/reject-safety"), ("get", "/models/model/calibration"),
           ("post", "/field/compare/model"), ("post", "/models/model/reports"),
           ("post", "/inspections/{jid}/reports"), ("get", "/report-jobs/{jid}/html"),
           ("get", "/report-jobs/{jid}/xlsx"), ("get", "/report-jobs/{jid}/csv")]


def figures(api, base, run):
    """Status and body of every total and file, as the person signed in now gets them."""
    project, jid = base.rsplit("/", 1)[1], run.rsplit("/", 1)[1]
    found = {path: comparable(getattr(api, method)(base + path.replace("{jid}", jid)), project) for method, path in FIGURES}
    return found | {path: comparable(api.get(base + path), project) for path in OPEN_TOTALS["decision_summary"]}


def test_a_refused_total_does_not_tell_that_a_photo_was_decided(team, monkeypatch):
    """Whoever may still be asked about an inspected photo gets the same status and the same words whether nobody
    decided it, or the first person passed or rejected it. Once two people settled it, the totals open."""
    app, api = team
    answers = {}
    for first in (None, "OK", "NG"):
        api.headers.update(login(api, "admin"))
        base, run, summary = selected_run(app, api, monkeypatch, "같은 이름")
        if first:
            decide(api, run, summary, 1, first, 0).raise_for_status()
        api.headers.update(login(api, "member"))
        answers[first] = figures(api, base, run)
        opened = {path for path, (status, _) in answers[first].items() if status == 200}
        assert opened == {"/operation-trends?days=7", "/drift"} | set(OPEN_TOTALS["decision_summary"]), answers[first]
        assert {status for path, (status, _) in answers[first].items() if path not in opened} == {403}, answers[first]
        # The others are not open to an inspector at all.
        assert sum("blind_second_check" in body for _, body in answers[first].values()) >= 6, answers[first]
    require(answers[None] == answers["OK"] == answers["NG"], answers)
    decide(api, run, summary, 1, "NG", 0).raise_for_status()
    settled = figures(api, base, run)
    assert not [path for path, (_, body) in settled.items() if "blind_second_check" in body], settled
    assert settled["/operation-trends?days=7"][0] == 200


def test_a_refused_total_forgets_a_deleted_inspection_and_other_projects_are_not_refused(team, monkeypatch):
    app, api = team
    api.headers.update(login(api, "admin"))
    base, run, _ = selected_run(app, api, monkeypatch, "지운 검사")
    trends = base + "/field"  # a total over the whole project; the operation figures are never refused
    assert api.get(base + "/operation-trends?days=7").status_code == 200
    api.headers.update(login(api, "member"))
    assert api.get(trends).status_code == 403
    api.headers.update(login(api, "admin"))
    assert api.get(trends).status_code == 200  # a manager who holds no second check
    settings = base + "/review/settings"
    # A decision drawn while the percentage was above 0 stays drawn, so lowering it to 0 opens nothing.
    for change, status in ((dict(secondCheckPercent=0), 403),
                           (dict(secondCheckPercent=100, secondCheckBlind=False), 200)):
        api.headers.update(login(api, "admin"))
        api.put(settings, json=change).raise_for_status()
        api.headers.update(login(api, "member"))
        assert api.get(trends).status_code == status, change
    api.headers.update(login(api, "admin"))
    api.put(settings, json=dict(secondCheckPercent=100, secondCheckBlind=True)).raise_for_status()
    api.post(run + "/archive").raise_for_status()
    api.delete(run).raise_for_status()
    api.headers.update(login(api, "member"))
    assert api.get(trends).status_code == 200


@pytest.fixture
def line_records(team, monkeypatch):
    """Projects of one name with one line photo in re-check. ``put`` starts one, ``first_pass`` passes its record."""
    app, api = team
    member = next(u["id"] for u in app.state.accounts.users() if u["username"] == "member")

    def by(name):
        api.headers.update(login(api, name))

    def put(kept):
        by("admin")
        _, base, project = goodbad(app.state.core, api, "같은 이름")
        stand_in(monkeypatch, held_pass)
        api.put(base + "/access/assignment", json=dict(userId=member, role="inspector")).raise_for_status()
        api.put(base + "/review/settings", json=dict(secondCheckPercent=100)).raise_for_status()
        key = api.post(base + "/inference-keys", json=dict(name="검사 라인")).json()["key"]
        sent = api.post(base + "/models/operating/infer", files={"file": ("part.png", png(), "image/png")},
                        params=dict(partId="부품 7"),
                        headers={"Authorization": "Bearer " + key, "Idempotency-Key": "part-1"})
        assert sent.status_code == 200 and sent.json()["verdict"] == "재검", sent.text
        decision = sent.json()["decisionId"]
        if not kept:  # a pass that was withdrawn, and its photo was not kept
            with decision_records.connection(store.v2_dir(project)) as db:
                body = json.loads(db.execute("select body from mes.decisions where id=?", (decision,)).fetchone()[0])
                body.pop("fieldImageAvailable", None)
                body.update(reasons=["source_decision_changed"],
                            sourceDecisionChanged=dict(reason="source_decision_changed", at=body["time"]))
                db.execute("update mes.decisions set body=? where id=?", (json.dumps(body, ensure_ascii=False), decision))
                db.commit()
        return base, decision

    def confirm(base, decision, **body):
        return api.put(f"{base}/line-decisions/{decision}/confirmation", json=body)

    def first_pass(base, decision, kept):
        look_line(api, base, decision)
        passed = confirm(base, decision, revision=number(decision, 0), verdict="OK",
                         **({} if kept else dict(partChecked=True, note="보관함의 부품을 확인했습니다.")))
        passed.raise_for_status()
        assert passed.json()["reasons"] == ["second_check_pending"]
        return passed.json()

    return app, api, by, put, first_pass, confirm


@pytest.mark.parametrize("kept", [True, False], ids=["photo", "part"])
@pytest.mark.parametrize("second", ["inspector", "manager"])
def test_no_read_route_tells_that_a_line_photo_was_passed(line_records, second, kept):
    """A line reject takes effect at once, so a line photo that waits for its second person was passed. For that
    person it must look like one nobody decided yet, in every answer."""
    app, api, by, put, first_pass, _ = line_records
    answers = {}
    for passed in (True, False):
        base, decision = put(kept)
        by("member" if second == "manager" else "admin")
        if passed:
            first_pass(base, decision, kept)
        by("admin" if second == "manager" else "member")
        item, = [i for i in api.get(base + "/review").json()["items"] if i["id"] == "line/" + decision]
        act(api, base, item, "claim").raise_for_status()
        answers[passed] = read_everything(app, api, base, ("/review?kind=line", "/review?kind=line&summary=true"),
                                          decision_id=decision, jid="x")
    same_answers(answers, 40)


OPEN_TOTALS = {"operation_trends": [f"/operation-trends?days={days}" for days in (1, 7, 90)],
               "drift_report": [f"/drift?days={days}" for days in (1, 7, 90)],
               "decision_summary": ["/decision-summary?" + urlencode(dict(
                   start=(datetime.now(timezone.utc) - timedelta(hours=23)).isoformat(),
                   end=(datetime.now(timezone.utc) + timedelta(hours=1)).isoformat()))]}


@pytest.mark.parametrize("percent", [100, 0], ids=["drawn", "lowered-to-0"])
@pytest.mark.parametrize("kept", [True, False], ids=["photo", "part"])
def test_an_open_total_counts_a_waiting_line_pass_as_undecided(line_records, kept, percent):
    """A total stays open while a line record waits only if it is the same as for a record nobody decided. Every other
    total and file is refused, for both alike and also after the percentage was lowered, until two people settled it."""
    from backend.api.v2 import access

    app, api, by, put, first_pass, confirm = line_records
    assert set(OPEN_TOTALS) == access.LINE_BLIND_TOTALS  # a route added there has to be compared here
    opened, closed = {}, {}
    for passed in (True, False):
        base, decision = put(kept)
        by("admin")
        if passed:
            first_pass(base, decision, kept)
        if not percent:
            api.put(base + "/review/settings", json=dict(secondCheckPercent=0)).raise_for_status()
        by("member")
        project = base.rsplit("/", 1)[1]
        opened[passed] = {path: comparable(api.get(base + path), project)
                          for paths in OPEN_TOTALS.values() for path in paths}
        assert {status for status, _ in opened[passed].values()} == {200}, opened[passed]
        # The report of one inspection is not about a line record.
        closed[passed] = {path: answer for path, answer in figures(api, base, base + "/inspections/x").items()
                          if path.partition("?")[0] not in ("/operation-trends", "/drift", "/decision-summary",
                                                            "/inspections/{jid}/reports")}
        assert {status for status, _ in closed[passed].values()} == {403}, closed[passed]
        assert sum("blind_second_check" in body for _, body in closed[passed].values()) >= 6, closed[passed]
    require(opened[True] == opened[False], opened)
    require(closed[True] == closed[False], closed)
    # The last record was decided by nobody. A reject is final at once, and the files open.
    confirm(base, decision, revision=number(decision, 0), verdict="NG").raise_for_status()
    assert not [path for path, (_, body) in figures(api, base, base + "/inspections/x").items() if "blind_second_check" in body]


def test_the_decision_number_of_a_line_photo_does_not_move_with_a_hidden_pass(line_records):
    app, api, by, put, first_pass, confirm = line_records
    base, decision = put(True)

    def given():
        item, = [i for i in api.get(base + "/review?kind=line").json()["items"] if i["id"] == "line/" + decision]
        return item["revision"]

    assert given() == 0  # a manager who holds no second check
    by("member")
    before = given()
    assert before > 1 << 48 and before == given()
    by("admin")
    saved = first_pass(base, decision, True)
    assert saved["revision"] == len(saved["overrideHistory"]) == 1
    by("member")
    require(given() == before, (before, given()))
    # No plain count is taken for it: which one is refused would tell how often the record was decided.
    for stale in (0, 1, 2):
        refused = confirm(base, decision, revision=stale, verdict="NG")
        assert refused.status_code == 409 and refused.json()["code"] == "revision_conflict", refused.text
    confirm(base, decision, revision=before, verdict="NG").raise_for_status()
    by("admin")
    assert ledger_row(api, base, decision)["overrideHistory"][-1]["event"] == "disagreement"


@pytest.mark.parametrize("kept", [True, False], ids=["photo", "part"])
def test_no_refusal_tells_that_a_line_photo_was_passed(line_records, kept):
    """What the second person can try without deciding anything is answered alike for both records."""
    from backend.assistant import decision_preview
    from backend.assistant.runtime import approval_target

    app, api, by, put, first_pass, confirm = line_records
    person = next(dict(user, administrator=False) for user in app.state.accounts.users() if user["username"] == "member")

    def card(base, decision, verdict, revision):
        target = approval_target("confirm_line", dict(project_id=base.rsplit("/", 1)[1], decision_id=decision,
                                                      body=dict(revision=revision, verdict=verdict)))
        with pytest.raises(HTTPException) as refused:
            decision_preview.decision_preview(app.state.core, person, "confirm_line", target)
        return refused.value.status_code, refused.value.detail

    answers = {}
    for passed in (True, False):
        base, decision = put(kept)
        by("admin")
        if passed:
            first_pass(base, decision, kept)
        by("member")
        current = number(decision, 0)
        tries = [dict(revision=revision, verdict=verdict) for revision in (0, 1, 2) for verdict in ("OK", "NG", None)]
        tries += [dict(revision=current, verdict="OK"), dict(revision=current, verdict="OK", note="확인함"),
                  dict(revision=current, verdict="OK", partChecked=True), dict(revision=current, verdict=None)]
        replies = [confirm(base, decision, **body) for body in tries]
        assert all(reply.status_code in (409, 422) for reply in replies), [reply.text for reply in replies]
        answers[passed] = [reply.json() for reply in replies] + [
            card(base, decision, verdict, revision) for verdict in ("OK", "NG", None) for revision in (0, 1, current)]
    require(answers[True] == answers[False],
            [(one, other) for one, other in zip(*answers.values()) if one != other])


def test_the_second_person_is_blind_in_every_role(team, monkeypatch):
    app, api = team
    api.headers.update(login(api, "admin"))
    _, base, run, summary, rows = held_run(app.state.core, api, monkeypatch, "담당자의 두 번째 확인", ["a.png"])
    assign(app, api, base)
    api.put(base + "/review/settings", json=dict(secondCheckPercent=100)).raise_for_status()
    api.headers.update(login(api, "member"))
    decide(api, run, summary, rows["a.png"]["id"], "NG", 0, visibleMs=617).raise_for_status()
    api.headers.update(login(api, "admin"))
    item = second_item(api, base)
    assert item["blind"] and "decision" not in item
    act(api, base, item, "claim").raise_for_status()
    row = api.get(run + "/photos").json()["items"][0]
    require(row["decision"] is None and row["reviewer"] is None, (row["decision"], row["reviewer"]))


# ------------------------------------------------------------------ G8: other doors to the open defect B2
# B2: the ordinary decision route replaces a hidden first reject. Its fix belongs to that route. These tests ask
# whether another answer that hides the first verdict leads an honest person to the same loss.


def first_rejects(app, api, monkeypatch, name):
    """The model rejects, the administrator confirms the reject and the member is the second person."""
    base, run, summary = selected_run(app, api, monkeypatch, name, photo="ng.png", model=model_pass)
    decide(api, run, summary, 1, "NG", 0, override=True, visibleMs=617).raise_for_status()
    api.headers.update(login(api, "member"))
    row, = api.get(run + "/photos").json()["items"]
    assert row["verdict"] == "NG" and row["decision"] is None and not row.get("secondCheck") and row["decisionRevision"] == 0
    return base, run, summary


def test_second_check_pass_disputes_the_hidden_reject(team, monkeypatch):
    app, api = team
    api.headers.update(login(api, "admin"))
    base, run, summary = first_rejects(app, api, monkeypatch, "두 번째 확인의 합격")
    decide(api, run, summary, 1, "OK", 0, override=True, visibleMs=700).raise_for_status()
    status = api.get(run).json()
    assert not status["counts"].get("OK") and status["reviewCount"] == 1
    api.headers.update(login(api, "admin"))  # the list of disagreements is the manager's
    assert len(api.get(base + "/review/disagreements").json()["items"]) == 1


def test_line_pass_over_a_first_reject_still_waits(team, monkeypatch):
    app, api = team
    api.headers.update(login(api, "admin"))
    _, base, project = goodbad(app.state.core, api, "라인 불합격 뒤 합격")
    assign(app, api, base)
    stand_in(monkeypatch, model_pass)
    assert line_pass(project, monkeypatch, png(), "part")["verdict"] == "합격"
    api.put(base + "/review/settings", json=dict(secondCheckPercent=100)).raise_for_status()
    url = base + "/line-decisions/line-pass/confirmation"
    api.put(url, json=dict(revision=0, verdict="NG", visibleMs=617)).raise_for_status()
    api.headers.update(login(api, "member"))
    # A reject is not drawn, so it is not hidden: the member knows whose verdict is being changed.
    assert ledger_row(api, base, "line-pass")["humanVerdict"] == "NG"
    changed = api.put(url, json=dict(revision=1, verdict="OK", visibleMs=700, partChecked=True, note="표면을 확인함"))
    changed.raise_for_status()
    api.headers.update(login(api, "admin"))
    row = ledger_row(api, base, "line-pass")
    assert row["verdict"] == "재검" and row["secondCheck"] == "pending"


def test_assistant_pass_does_not_replace_the_hidden_reject(session, monkeypatch):
    app, client = session
    base, run, summary = first_rejects(app, client, monkeypatch, "도우미의 합격")
    pid, jid = base.rsplit("/", 1)[1], run.rsplit("/", 1)[1]
    body = dict(decision="OK", override=True, revision=0, policyRevision=summary["policyRevision"])
    rid, _ = start_journey(session, "합격으로 확정하십시오.", [
        ("review_inspection", dict(project_id=pid, jid=jid, pid=1, body=body)),
        ("final", {"text": "확정했습니다."})], project=pid)
    view = wait(client, rid, "approval", *DONE)
    if view["state"] == "approval":
        card = view["events"][-1]
        assert card["target"]["review"]["previous"] is None  # the card does not say a verdict is being replaced
        look(client, run, 1)
        time.sleep(1)
        answer(client, rid, card, visibleMs=700).raise_for_status()
        wait(client, rid, *DONE)
    client.headers.update(login(client, "admin"))
    status = client.get(run).json()
    disputes = client.get(base + "/review/disagreements").json()["items"]
    require(not status["counts"].get("OK") or disputes, (status["counts"], disputes))


# ------------------------------------------------------------------ G9: a correction reason that is thrown away


def test_the_reason_for_a_defect_turned_good_is_kept_in_every_project(server):
    app, api = server
    pid = create(api, "정상 참조 사유", task="anomaly")
    imported(api, pid, labels=("good", "defect"), per_label=2)
    photo = next(p for p in photos(api, pid)["items"] if p["label"] == "defect")
    reason = "표면의 반사광임을 확인했습니다."
    api.patch(f"/api/v2/projects/{pid}/photos/{photo['id']}", json=dict(
        label="good", revision=photo["revision"], reason=reason)).raise_for_status()
    saved = store.read_state(project_of(app, pid))["photos"][photo["id"]]
    assert saved["label"] == "good"
    require([e["reason"] for e in saved.get("labelCorrections", [])] == [reason], saved.get("labelCorrections"))
