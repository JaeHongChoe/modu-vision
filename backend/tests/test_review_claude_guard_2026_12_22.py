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

from backend.api.v2 import carried, decision_records, field_evidence, inspection, routes, store
from backend.tests.first_said import differences, only_what_was_said, show_first_opinions
from backend.tests.photo_shown import look, look_line
from backend.tests.test_api_v2 import create, imported, photos, png, server  # noqa: F401  (fixture)
from backend.tests.test_assistant_decision_preview import inspection_project  # noqa: F401  (fixture)
from backend.tests.test_assistant_product_journeys import start_journey
from backend.tests.test_crosscheck_paths import line_pass, until
from backend.tests.test_crosscheck_review_guard_2026_12_20 import assign, require
from backend.tests.test_crosscheck_verdict import (
    decide, goodbad, held_pass, model_pass, project_of, stand_in, terminal, upload)
from backend.tests.test_review_pace_2026_12_20 import act, held_run, second_item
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
            decision="OK", revision=1, policyRevision=summary["policyRevision"], visibleMs=5000))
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
def test_assistant_pass_has_no_card_whatever_time_the_model_names(session, inspection_project, claimed):  # noqa: F811
    """R148: a pass is given on the review screen only, so no card is there to be open for any time."""
    _, client = session
    args, path, _ = inspection_project
    look(client, path, 1)
    times = {} if claimed is None else dict(visibleMs=claimed)
    rid, _ = start_journey(session, "합격으로 확정하십시오.", [
        ("review_inspection", dict(args, body=dict(decision="OK", **times))), ("final", {"text": "확정했습니다."})],
        project=args["project_id"])
    events = wait(client, rid, "approval", *DONE)["events"]
    assert events[-1]["reason"] == "assistant_own_page" and all(event["type"] != "approval" for event in events), events
    row = client.get(path + "/photos").json()["items"][0]
    history = ledger_row(client, path.split("/inspections/")[0]).get("overrideHistory")
    require(row["decision"] is None and not history, (row["decision"], history))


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
        reply = decide(api, run, summary, photo, "OK", 0, **times, seen=False)   # the number that they are shown (R195)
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
        assert row["decision"] == "NG" and row["reviewer"] is None  # everybody's verdict, and nobody's name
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
        # The assistant gives no card for an area of a photo that waits for this person: it names the screen instead.
        with pytest.raises(HTTPException) as refused:
            decision_preview(app.state.core, user, "review_region", target)
        assert refused.value.status_code == 409 and "admin" not in str(refused.value.detail), refused.value.detail
        seen = [dict(decision=word) for word in ("confirm", "불량 확인") if word in str(refused.value.detail)]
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


# The six cases of G5 and G5b (a verdict that waits for its second person, repeated in a later inspection) are closed by
# ``carried.apply`` and live without their marks in ``test_review_guard_carry_2026_12_22.py``.


def comparable(response, project):
    """The answer without what differs between any two projects: identifiers, digests and times. A count
    stays: it must not differ."""
    text = response.text.replace(project, "PROJECT")
    text = re.sub(r"\d{4}-\d\d-\d\d[T ]\d\d:\d\d(:\d\d(\.\d+)?)?([+-]\d\d:\d\d|Z)?", "TIME", text)
    text = re.sub(r"[0-9a-f]{64}|[0-9a-f]{32}|\b[0-9a-f]{16}\b|\b[0-9a-f]{12}\b", "ID", text)
    text = re.sub(r'"freeBytes":\d+', '"freeBytes":0', text)  # the disk of the test machine
    return response.status_code, re.sub(r"\b1[78]\d{8}(\.\d+)?", "SECONDS", text)


RUN_QUERIES = ("/review?kind=second", "/inspections/{jid}/photos?awaitingSecond=true",
               "/inspections/{jid}/photos?changedAfter=0", "/inspections/{jid}/photos?order=defect",
               "/inspections/{jid}/photos?current=true&verdict=REVIEW")


def collecting_evidence(monkeypatch):
    """The model's passes are held while people confirm photos for the evidence that opens the automatic pass."""
    from backend.api.v2 import designation, model_manifests
    from backend.tests.test_field_evidence import config

    facts = dict(split="test", defects=30, missed=0)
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
@pytest.mark.parametrize("verdict", ["OK", "NG"])
def test_a_miss_is_charged_at_once_and_read_by_everybody(team, monkeypatch, second, verdict):
    """A first reject of a photo the model would pass counts as a miss at once, before the second person agrees, and
    whoever may be the second person reads the same count. Every other route: ``test_first_opinion_unseen``."""
    app, api = team
    collecting_evidence(monkeypatch)
    api.headers.update(login(api, "admin"))
    base, run, summary = selected_run(app, api, monkeypatch, "놓친 불량", model=model_pass)
    first_opinion(api, base, run, summary, verdict, second)
    with decision_records.connection(store.v2_dir(project_of(app.state.core, base.rsplit("/", 1)[1]))) as db:
        charged = [json.loads(body)["missed"] for (body,) in db.execute("select body from mes.field_summary")]
    assert charged == [int(verdict == "NG")], charged
    counts = api.get(run).json()["counts"]
    assert counts == {"NG" if verdict == "NG" else "REVIEW": 1}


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
@pytest.mark.parametrize("verdict", ["OK", "NG"])
def test_a_live_inspection_leaves_out_only_what_was_said(camera, team, monkeypatch, second, verdict):
    app, api = team
    api.headers.update(login(api, "admin"))
    stand_in(monkeypatch, held_pass)
    _, base, _ = goodbad(app.state.core, api, "실시간 검사의 첫 의견")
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
    api.headers.update(login(api, "admin" if second == "manager" else "member"))
    only_what_was_said(differences(app, api, base, RUN_QUERIES, jid=run.rsplit("/", 1)[1]), "decision", "reviewer", "secondCheck")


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


@pytest.mark.parametrize("first", ["OK", "NG"])
def test_a_total_is_the_same_whether_or_not_first_opinions_are_displayed(team, monkeypatch, first):
    """A total is one for all: the person who may be asked next gets the figures everybody gets. A report, which says who
    decided what, is refused to them as long as first opinions are hidden (section 12 of the joined branch)."""
    app, api = team
    api.headers.update(login(api, "admin"))
    base, run, summary = selected_run(app, api, monkeypatch, "한 가지 집계")
    decide(api, run, summary, 1, first, 0).raise_for_status()
    api.headers.update(login(api, "member"))
    hidden = figures(api, base, run)
    opened = {path for path, (status, _) in hidden.items() if status in (200, 202)}
    assert opened >= {"/operation-trends?days=7", "/drift", "/field", "/reject-safety", "/models/model/calibration",
                      *OPEN_TOTALS["decision_summary"]}, hidden
    reports = {path for path in hidden if "report" in path}
    refused = {path for path in reports if hidden[path][0] == 403 and "report_photos_open" in hidden[path][1]}
    # A reject waits for a second person as well: what was said about it is as hidden as a pass.
    assert refused == {path for path in reports if path.endswith("/reports")} and len(refused) == 2, hidden
    assert {hidden[path][0] for path in reports - refused} == {404}, hidden   # there is no report of that number
    # What is left is about the role or about a file that does not exist, never about a waiting photo.
    assert {status for path, (status, _) in hidden.items() if path not in opened} <= {403, 404}, hidden
    show_first_opinions(app, base, True)
    shown = figures(api, base, run)
    require({path: shown[path] for path in shown if path not in reports} ==
            {path: hidden[path] for path in hidden if path not in reports}, hidden)
    assert shown["/inspections/{jid}/reports"][0] == 202 and "report_photos_open" not in str(shown), shown


@pytest.mark.parametrize("role", ["inspector", "viewer", "labeller", "manager"])
def test_no_total_is_refused_while_a_photo_waits_for_its_second_person(team, monkeypatch, role):
    """For every role that may read it, a total opens whether nothing waits, a pass waits or the reader holds the
    second check, and whatever the setting is."""
    app, api = team
    api.headers.update(login(api, "admin"))
    base, run, summary = selected_run(app, api, monkeypatch, "열린 집계")
    member = next(u["id"] for u in app.state.accounts.users() if u["username"] == "member")
    totals = [base + path for method, path in FIGURES
              if method == "get" and "report-jobs" not in path] + [base + path for path in OPEN_TOTALS["decision_summary"]]

    def opened():
        api.headers.update(login(api, "member"))
        assert {url: api.get(url).status_code for url in totals} == dict.fromkeys(totals, 200)
        api.headers.update(login(api, "admin"))

    api.put(base + "/access/assignment", json=dict(userId=member, role=role)).raise_for_status()
    opened()
    decide(api, run, summary, 1, "OK", 0).raise_for_status()
    opened()
    if role == "manager":
        api.headers.update(login(api, "member"))
        act(api, base, second_item(api, base), "claim").raise_for_status()
        opened()
    for change in (dict(secondCheckPercent=0), dict(secondCheckPercent=100, secondCheckBlind=False)):
        api.put(base + "/review/settings", json=change).raise_for_status()
        opened()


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
                db.execute("insert or replace into mes.line_copies values(?,?,null,null,'OK',?,?,?)",
                           (decision, "", carried.WITHDRAWN, "source_decision_changed", body["time"]))
                db.commit()
        return base, decision

    def confirm(base, decision, **body):
        return api.put(f"{base}/line-decisions/{decision}/confirmation", json=body)

    def first_pass(base, decision, kept):
        look_line(api, base, decision)
        passed = confirm(base, decision, revision=0, verdict="OK",
                         **({} if kept else dict(partChecked=True, note="보관함의 부품을 확인했습니다.")))
        passed.raise_for_status()
        assert passed.json()["reasons"] == ["second_check_pending"]
        return passed.json()

    return app, api, by, put, first_pass, confirm


OPEN_TOTALS = {"operation_trends": [f"/operation-trends?days={days}" for days in (1, 7, 90)],
               "drift_report": [f"/drift?days={days}" for days in (1, 7, 90)],
               "decision_summary": ["/decision-summary?" + urlencode(dict(
                   start=(datetime.now(timezone.utc) - timedelta(hours=23)).isoformat(),
                   end=(datetime.now(timezone.utc) + timedelta(hours=1)).isoformat()))]}


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("kept", [True, False], ids=["photo", "part"])
def test_a_total_counts_a_waiting_line_pass_as_undecided(line_records, kept):
    """Every total and file counts a line record that waits for its second person like one nobody decided, for an
    inspector and for the administrator. None is refused."""
    app, api, by, put, first_pass, confirm = line_records
    totals = {}
    for passed in (True, False):
        base, decision = put(kept)
        by("admin")
        if passed:
            first_pass(base, decision, kept)
        project = base.rsplit("/", 1)[1]
        for name in ("admin", "member"):
            by(name)
            totals[passed, name] = {path: comparable(api.get(base + path), project)
                                    for paths in OPEN_TOTALS.values() for path in paths}
            assert {status for status, _ in totals[passed, name].values()} == {200}, totals[passed, name]
    require(totals[True, "member"] == totals[True, "admin"], totals)
    waits = json.loads(totals[True, "member"]["/operation-trends?days=7"][1])
    nobody = json.loads(totals[False, "member"]["/operation-trends?days=7"][1])
    assert [day.get("final") for day in waits["days"]] == [day.get("final") for day in nobody["days"]], (waits, nobody)


@pytest.mark.usefixtures("opened_release")
def test_the_decision_number_of_a_line_photo_is_the_stored_count(line_records):
    app, api, by, put, first_pass, confirm = line_records
    base, decision = put(True)

    def given():
        item, = [i for i in api.get(base + "/review?kind=line").json()["items"] if i["id"] == "line/" + decision]
        return item["revision"]

    by("member")
    assert given() == 0
    by("admin")
    saved = first_pass(base, decision, True)
    assert saved["revision"] == len(saved["overrideHistory"]) == 1
    by("member")
    assert given() == 1
    for stale in (0, 2):
        refused = confirm(base, decision, revision=stale, verdict="NG")
        assert refused.status_code == 409 and refused.json()["code"] == "revision_conflict", refused.text
    confirm(base, decision, revision=1, verdict="NG").raise_for_status()
    by("admin")
    assert ledger_row(api, base, decision)["overrideHistory"][-1]["event"] == "disagreement"


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("kept", [True, False], ids=["photo", "part"])
def test_no_refusal_tells_that_a_line_photo_was_passed(line_records, kept):
    """What the second person can try without deciding anything is answered alike for both records, each with the
    number the queue gives: no refusal names a first person or says that one passed the part."""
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
        now = int(passed)
        tries = [dict(revision=now + ahead, verdict=verdict) for ahead in (0, 1, 2) for verdict in ("OK", None)]
        tries += [dict(revision=now + ahead, verdict="NG") for ahead in (1, 2)]  # the current number is this person's to give
        tries += [dict(revision=now, verdict="OK", note="확인함"), dict(revision=now, verdict="OK", partChecked=True)]
        replies = [confirm(base, decision, **body) for body in tries]
        assert all(reply.status_code in (409, 422) for reply in replies), [reply.text for reply in replies]
        answers[passed] = [reply.json() for reply in replies] + [
            card(base, decision, verdict, revision) for verdict in ("OK", "NG", None) for revision in (now, now + 1)]
        assert "admin" not in str(answers[passed]), answers[passed]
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
    # A reject counts at once for every reader; who gave it, and when, is not told.
    require(row["decision"] == "NG" and row["reviewer"] is None and row["reviewedAt"] is None and not row.get("secondCheck"), row)


# ------------------------------------------------------------------ G8: other doors to the open defect B2
# B2: the ordinary decision route replaces a hidden first reject. Its fix belongs to that route. These tests ask
# whether another answer that hides the first verdict leads an honest person to the same loss.


def first_rejects(app, api, monkeypatch, name):
    """The model rejects, the administrator confirms the reject and the member is the second person."""
    base, run, summary = selected_run(app, api, monkeypatch, name, photo="ng.png", model=model_pass)
    decide(api, run, summary, 1, "NG", 0, override=True, visibleMs=617).raise_for_status()
    api.headers.update(login(api, "member"))
    row, = api.get(run + "/photos").json()["items"]
    assert row["decision"] == "NG" and row["reviewer"] is None and not row.get("secondCheck") and row["decisionRevision"] == 1
    return base, run, summary


@pytest.mark.parametrize("way", ["queue", "a change"])
def test_second_check_pass_disputes_the_hidden_reject(team, monkeypatch, way):
    """``queue`` is what the screen sends. ``a change``: a screen opened by an earlier version, or a script."""
    app, api = team
    api.headers.update(login(api, "admin"))
    base, run, summary = first_rejects(app, api, monkeypatch, "두 번째 확인의 합격")
    if way == "queue":
        look(api, run, 1)
        item = second_item(api, base)
        for step in (dict(action="claim"), dict(action="decide", verdict="OK", visibleMs=700)):
            act(api, base, item, **step).raise_for_status()
    else:
        decide(api, run, summary, 1, "OK", 1, override=True, visibleMs=700).raise_for_status()
    status = api.get(run).json()
    assert not status["counts"].get("OK") and status["reviewCount"] == 1
    api.headers.update(login(api, "admin"))  # the list of disagreements is the manager's
    assert len(api.get(base + "/review/disagreements").json()["items"]) == 1


@pytest.mark.usefixtures("opened_release")
@pytest.mark.usefixtures("line_passes")   # a pass of the line, which the product does not release yet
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
    # The reject stands and the pass is another opinion beside it: a disagreement, which nobody's second check settles.
    assert (row["verdict"], row["reasons"]) == ("재검", ["conflicting_decisions"]), row


def test_assistant_pass_does_not_replace_the_hidden_reject(session, monkeypatch):
    app, client = session
    base, run, summary = first_rejects(app, client, monkeypatch, "도우미의 합격")
    pid, jid = base.rsplit("/", 1)[1], run.rsplit("/", 1)[1]
    body = dict(decision="OK", override=True, revision=1, policyRevision=summary["policyRevision"])
    rid, _ = start_journey(session, "합격으로 확정하십시오.", [
        ("review_inspection", dict(project_id=pid, jid=jid, pid=1, body=body)),
        ("final", {"text": "확정했습니다."})], project=pid)
    view = wait(client, rid, "approval", *DONE)
    if view["state"] == "approval":
        card = view["events"][-1]
        # The reject is everybody's verdict (ruling of 08:14): the card says that it is changed and not whose it was.
        assert card["target"]["review"]["previous"] == "NG" and "admin" not in json.dumps(card["target"]["review"])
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
