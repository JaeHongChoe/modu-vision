"""The assistant's approval card as a second door: is an act approved on a card as safe as the same act on its page?

The rows are those of docs/rebuild/assistant-approval-door-2026-12-24.md. What lets parts pass is decided on its own page
only (R148): for a pass, a designation, a release and a looser pass rule there is no card, and the run ends with a
sentence and the place (AD-1, AD-2, AD-4, AD-7, AD-8). The same holds for a photo that a model wrongly called good
(AD-6) and for every act for which the page makes a person type a reason (AD-15).
"""
import ast
import inspect
import json
import textwrap
from pathlib import Path

import pytest

from backend import release_gate
from backend.api.v2 import decision_records, designation, label_requests, review_claims, routes, store, verdict
from backend.assistant import decision_preview, own_page, project_creation, tool_help
from backend.assistant.runtime import Runtime
from backend.assistant.catalogue import catalogue
from backend.tests.photo_shown import look
from backend.tests.test_api_v2 import anomaly_engine_installed, save_good_label, server  # noqa: F401
from backend.tests.test_assistant_cards_match_writes_2026_12_22 import line_record
from backend.tests.test_assistant_decision_preview import inspection_project  # noqa: F401
from backend.tests.test_assistant_photo_edits import two_photos  # noqa: F401
from backend.tests.test_assistant_product_journeys import API, respond, start_journey
from backend.tests.test_crosscheck_astra_round2_2026_12_22 import detector
from backend.tests.test_crosscheck_verdict import goodbad, project_of
from backend.tests.test_review_claude_astra_fix_2026_12_22 import designation_facts
from backend.tests.test_review_pace_2026_12_20 import decide, held_run
from backend.tests.test_team_assistant import BASE, session, wait  # noqa: F401
from backend.tests.test_team_server import login

pytest_plugins = ["backend.tests.test_team_server"]


def new_project(client, **body):
    """A project of any task. No case here trains, so the optional engine of the anomaly task is stated as installed."""
    with anomaly_engine_installed():
        return client.post(API, json=body).raise_for_status().json()["id"]

# What the provider writes by itself. Nobody typed it, in the request or in an answer.
INVENTED = "현장에서 여러 번 확인했으므로 문제가 없습니다."


def propose(session, project, prompt, *steps):  # noqa: F811
    """The last event that the person sees: a card, or the refusal that came instead of it."""
    rid, _ = start_journey(session, prompt, [*steps, ("final", {"text": "결과를 확인하십시오."})], project=project)
    return rid, wait(session[1], rid, "approval", "failed", "done")["events"][-1]


def no_card(session, project, prompt, *steps, **place):  # noqa: F811
    """The run ends without having asked for any approval, and says where a person does it. Returns the sentence."""
    rid, end = propose(session, project, prompt, *steps)
    events = session[1].get(f"{BASE}/runs/{rid}/events").json()["events"]
    assert not [event for event in events if event["type"] == "approval"], events
    assert tuple(end.get(key) for key in ("type", "status", "reason", "tool", "place")) == (
        "error", 409, own_page.REASON, steps[-1][0], place), end
    return end["text"]


def approve(session, rid, card):  # noqa: F811
    respond(session[1], rid, "approval", card, approve=True)
    end = wait(session[1], rid, "done", "failed")
    assert end["state"] == "done", end["events"][-1]


def missed(session, project, ids):  # noqa: F811
    """The first photo is good, the second a defect that a finished model called good."""
    app, client = session
    base = f"{API}/{project}"
    for pid, label in zip(ids, ["OK", "NG"]):
        client.patch(f"{base}/photos/{pid}", json=dict(label=label, revision=0)).raise_for_status()
    save_good_label(client, base, "OK").raise_for_status()
    directory = project_of(app.state.core, project)
    with store.transaction(directory) as state:
        store.add_job(state, "model", "training", last_state="done", validationOnly=True)
        state["jobs"]["model"]["frozenResults"] = dict(
            mistakes=[dict(photo=dict(id=ids[-1]), prediction="OK", truth="NG")])
    return directory


# ---------------------------------------------------------------- R148: a pass is given on the review screen

def test_there_is_no_card_for_a_pass_of_a_photo(session, inspection_project):  # noqa: F811
    """AD-1, AD-2: the page says that the photo was rejected before and draws the places the model marked."""
    _, client = session
    args, path, policy = inspection_project
    said = dict(revision=0, policyRevision=policy)
    place = dict(screen="photo", run=args["jid"], photo=1)

    def ask(**body):
        return no_card(session, args["project_id"], "사진을 합격으로 판정하십시오.", (
            "review_inspection", dict(args, body=dict(decision="OK", **body))), **place)

    sentence = ask()
    assert sentence == own_page.photo_pass(args["jid"], 1, "점검용.png").detail
    assert "‘점검용.png’" in sentence and "검토 화면에서" in sentence
    client.post(path + "/photos/1/decision", json=dict(decision="NG", **said)).raise_for_status()
    client.delete(path + "/photos/1/decision", params=dict(said, revision=1)).raise_for_status()
    row, = client.get(path + "/photos").json()["items"]
    assert row["rejectedBefore"] is True and row["decision"] is None   # the page asks a second time and says why
    look(client, path, 1)
    assert ask(override=True, revision=2, policyRevision=policy) == sentence
    row, = client.get(path + "/photos").json()["items"]
    assert row["decision"] is None and row["decisionRevision"] == 2


def test_a_reject_and_its_undo_keep_their_cards(session, inspection_project):  # noqa: F811
    _, client = session
    args, path, policy = inspection_project
    rid, card = propose(session, args["project_id"], "불합격으로 판정하십시오.", (
        "review_inspection", dict(args, body=dict(decision="NG"))))
    approve(session, rid, card)
    rid, card = propose(session, args["project_id"], "판정을 되돌리십시오.", (
        "undo_inspection", dict(args, revision=1, policyRevision=policy)))
    approve(session, rid, card)
    row, = client.get(path + "/photos").json()["items"]
    assert row["decision"] is None and row["decisionRevision"] == 2


@pytest.mark.parametrize("percent", [0, 100])
def test_the_sentence_does_not_tell_that_a_pass_waits(session, monkeypatch, percent):  # noqa: F811
    """The first and the second person, before and after somebody passed the photo, get the same words."""
    app, client = session
    pid, base, run, summary, rows = held_run(app.state.core, client, monkeypatch, "합격 요청", ["a.png"])
    client.put(base + "/review/settings", json=dict(secondCheckPercent=percent)).raise_for_status()
    member = next(user["id"] for user in app.state.accounts.users() if user["username"] == "member")
    client.put(base + "/access/assignment", json=dict(userId=member, role="inspector")).raise_for_status()
    jid, photo = run.split("/")[-1], rows["a.png"]["id"]
    said = set()
    for first in (False, True):
        client.headers.update(login(client, "admin"))
        if first:
            decide(client, run, summary, photo, "OK", 0, visibleMs=900).raise_for_status()
        for who in ("admin", "member"):
            client.headers.update(login(client, who))
            for revision in (0, 1):
                said.add(no_card(session, pid, "합격으로 판정하십시오.", ("review_inspection", dict(
                    project_id=pid, jid=jid, pid=photo, body=dict(
                        decision="OK", revision=revision, policyRevision=summary["policyRevision"]))),
                    screen="photo", run=jid, photo=photo))
    assert len(said) == 1


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("answer", ["합격", "불합격", "재검"])
def test_there_is_no_card_for_a_pass_of_a_line_record(session, answer):  # noqa: F811
    app, client = session
    pid, base, project = goodbad(app.state.core, client, "라인 합격")
    line_record(project, pid, "a" * 32, answer, 41)
    sentence = no_card(session, pid, "라인 기록을 합격으로 확정하십시오.", (
        "confirm_line", dict(project_id=pid, decision_id="a" * 32, body=dict(revision=0, verdict="OK"))),
        screen="line", decision="a" * 32)
    assert "‘part.png’" in sentence and "사진을 확인" in sentence
    rid, card = propose(session, pid, "라인 기록을 불합격으로 확정하십시오.", (
        "confirm_line", dict(project_id=pid, decision_id="a" * 32, body=dict(revision=0, verdict="NG"))))
    if answer != "불합격":
        approve(session, rid, card)
    row, = client.get(base + "/decisions").json()["items"]
    assert row["verdict"] == "불합격"


@pytest.mark.parametrize("verdict", ["OK", "NG", None])
@pytest.mark.parametrize("known", [True, False])
def test_there_is_no_card_for_a_line_record_while_the_line_is_not_offered(session, verdict, known):  # noqa: F811
    """R602. The confirmation answers 403, so no person is asked for one. The sentence tells nobody whether the record exists."""
    app, client = session
    pid, _, project = goodbad(app.state.core, client, "제공하지 않는 라인")
    line_record(project, pid, "a" * 32, "재검", 41)
    ident = ("a" if known else "c") * 32
    rid, end = propose(session, pid, "라인 기록을 확정하십시오.", (
        "confirm_line", dict(project_id=pid, decision_id=ident, body=dict(revision=0, verdict=verdict))))
    events = client.get(f"{BASE}/runs/{rid}/events").json()["events"]
    assert not [event for event in events if event["type"] == "approval"], events
    assert tuple(end.get(key) for key in ("type", "status", "reason", "tool", "text")) == (
        "error", 403, release_gate.LINE_CODE, "confirm_line", release_gate.LINE_MESSAGE), end


@pytest.mark.usefixtures("opened_release")
def test_a_line_record_without_its_photo_names_the_part(session):  # noqa: F811
    app, client = session
    pid, _, project = goodbad(app.state.core, client, "사진 없는 라인 기록")
    line_record(project, pid, "b" * 32, "재검", 42)
    with decision_records.connection(store.v2_dir(project)) as db:
        db.execute("delete from mes.field_images")
        db.execute("update mes.decisions set body=json_set(body,'$.fieldImageAvailable',json('false'),"
                   "'$.fieldAssignment',json('{\"stream\":\"audit\"}'))")
    assert "부품을 확인" in no_card(session, pid, "합격으로 확정하십시오.", (
        "confirm_line", dict(project_id=pid, decision_id="b" * 32, body=dict(revision=0, verdict="OK"))),
        screen="line", decision="b" * 32)


@pytest.mark.parametrize("percent", [0, 100])
def test_taking_a_reject_back_is_no_pass(session, monkeypatch, percent):  # noqa: F811
    """A photo that a person passed, somebody rejected and that reject taken back is a re-check: its undo keeps a card.
    The card says what the photo will be."""
    app, client = session
    pid, base, run, summary, rows = held_run(app.state.core, client, monkeypatch, "불합격 되돌리기", ["a.png"])
    client.put(base + "/review/settings", json=dict(secondCheckPercent=percent)).raise_for_status()
    photo, policy = rows["a.png"]["id"], summary["policyRevision"]
    decide(client, run, summary, photo, "OK", 0, visibleMs=900).raise_for_status()
    decide(client, run, summary, photo, "NG", 1, override=True).raise_for_status()
    rid, card = propose(session, pid, "판정을 되돌리십시오.", ("undo_inspection", dict(
        project_id=pid, jid=run.split("/")[-1], pid=photo, revision=2, policyRevision=policy)))
    assert card["type"] == "approval" and card["target"]["review"]["reviewAfterUndo"] is True, card
    approve(session, rid, card)
    row, = client.get(run + "/photos").json()["items"]
    assert row["decision"] is None and row["needsReview"] is True


def test_an_undo_that_would_leave_a_pass_has_no_card_either(session, inspection_project, monkeypatch):  # noqa: F811
    """No rule of today leaves one. The card asks what stands after the undo all the same, and so finds a later rule."""
    _, client = session
    args, path, policy = inspection_project
    client.post(path + "/photos/1/decision", json=dict(
        decision="NG", revision=0, policyRevision=policy)).raise_for_status()
    real = decision_preview._inspection_after
    monkeypatch.setattr(decision_preview, "_inspection_after", lambda *a, **k: (
        lambda meta, out, waits: (meta, dict(out, decision="OK", needsReview=False), False))(*real(*a, **k)))
    no_card(session, args["project_id"], "판정을 되돌리십시오.", (
        "undo_inspection", dict(args, revision=1, policyRevision=policy)), screen="photo", run=args["jid"], photo=1)


@pytest.mark.parametrize("answer", ["confirm", "dismiss"])
def test_no_answer_to_a_region_brings_a_pass_back(session, inspection_project, answer):  # noqa: F811
    _, client = session
    args, path, _ = inspection_project
    region = client.get(path + "/photos").json()["items"][0]["regionDecisions"][0]
    rid, card = propose(session, args["project_id"], "영역을 확인하십시오.", (
        "review_region", dict(args, index=0, body=dict(evidenceHash=region["evidenceHash"], decision=answer))))
    approve(session, rid, card)
    row, = client.get(path + "/photos").json()["items"]
    assert row["decision"] != "OK" and (row.get("needsReview") or row["verdict"] != "OK"), row


# ---------------------------------------------------------------- R148: other acts with the same effect

def test_the_two_person_check_is_not_turned_off_over_waiting_passes(session, monkeypatch):  # noqa: F811
    app, client = session
    pid, base, run, summary, rows = held_run(app.state.core, client, monkeypatch, "두 사람 확인 끄기", ["a.png"])
    client.put(base + "/review/settings", json=dict(secondCheckPercent=100)).raise_for_status()
    off = ("review_settings", dict(project_id=pid, body=dict(secondCheckPercent=0)))
    # Nothing waits, and every later pass would stand on one person's word (AD-14).
    assert "합격이 쉬워집니다" in no_card(session, pid, "두 사람 확인을 끄십시오.", off, screen="settings#second-check")
    decide(client, run, summary, rows["a.png"]["id"], "OK", 0, visibleMs=900).raise_for_status()
    assert "1장" in no_card(session, pid, "두 사람 확인을 끄십시오.", off, screen="settings#second-check")
    assert client.get(base + "/review/settings").json()["secondCheckPercent"] == 100


def test_an_inspection_whose_reject_holds_other_passes_is_not_deleted_here(session, monkeypatch):  # noqa: F811
    app, client = session
    pid, base, run, _, _ = held_run(app.state.core, client, monkeypatch, "검사 삭제", ["a.png"])
    jid = run.split("/")[-1]
    client.post(run + "/archive", json={}).raise_for_status()
    remove = ("delete_inspection", dict(project_id=pid, jid=jid))
    _, card = propose(session, pid, "검사를 삭제하십시오.", remove)
    assert card["type"] == "approval", card
    with decision_records.connection(store.v2_dir(project_of(app.state.core, pid))) as db:
        db.execute("insert into mes.unlinked_words values(?,?,1,'other.png','picture','2026-12-24T00:00:00+00:00')",
                   (f"{jid}-1", jid))
    no_card(session, pid, "검사를 삭제하십시오.", remove, screen="operate/inspect")
    assert client.get(run).status_code == 200


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("held", [False, True])
def test_naming_the_normal_label_has_no_card_and_brings_no_held_pass_back(session, monkeypatch, held):  # noqa: F811
    """The upgrade could not tell the normal label, so the model's earlier passes of the line are re-checks. The page
    names it; the results of the model get a meaning by the name (AD-14), so there is no card. The earlier passes stay
    re-checks: they were given before the name, which is a number they are compared by (``line_basis``)."""
    app, client = session
    pid, base, project = goodbad(app.state.core, client, "양품 이름표 확인")
    monkeypatch.setattr(designation, "stored_pass_facts", lambda *args: dict(missed=0, defects=100, total=200))
    if held:
        line_record(project, pid, "c" * 32, "합격", 43)
        with decision_records.connection(store.v2_dir(project)) as db:   # as a record of today names what judged it
            db.execute("update mes.decisions set body=json_set(body,'$.lineKey',json('{\"id\":\"key\"}'),'$.normalRevision',?)",
                       (store.metadata(project)[0].get("normalRevision", 0),))
    with store.transaction(project) as state:
        state.update(normal_label=None, normalLabelRequired=True)
    choose = ("patch_project", dict(project_id=pid, body=dict(normalLabel="OK")))
    if held:
        assert client.get(base + "/decisions").json()["items"][0]["verdict"] == "재검"
    no_card(session, pid, "양품 이름표를 OK로 정하십시오.", choose, screen="data")
    save_good_label(client, base, "OK").raise_for_status()
    if held:
        row = client.get(base + "/decisions").json()["items"][0]
        assert (row["verdict"], row["reasons"]) == ("재검", ["normal_label_changed"])


# (tool, setting, the value in force, easier values, stricter value, the page that changes it)
CHECK, TARGETS = "settings#second-check", "settings#pass-targets"
DIRECTIONS = [
    ("patch_project", "missRateTarget", .02, (.021, .05, None), .01, TARGETS),
    ("patch_project", "targetReviewShare", .3, (.29, 0, None), .4, TARGETS),
    ("review_settings", "secondCheckPercent", 100, (0,), None, CHECK),
    ("review_settings", "secondCheckPercent", 0, (), 100, CHECK),
    ("review_settings", "secondCheckBlind", True, (False,), None, CHECK),
    ("review_settings", "secondCheckBlind", False, (), True, CHECK),
    ("review_settings", "partCheckAllowed", False, (True,), None, CHECK),
    ("review_settings", "partCheckAllowed", True, (), False, CHECK),
    ("field_settings", "fieldAuditPercent", 20, (19, 1), 21, TARGETS),
    ("field_settings", "fieldPendingHours", 24, (25, 168), 23, TARGETS),
    ("drift_thresholds", "reviewRate", .1, (.11,), .09, "operate/drift"),
    ("drift_thresholds", "passToFailRate", .01, (.02,), .005, "operate/drift"),
    ("drift_thresholds", "inputRelativeChange", .2, (.25,), .1, "operate/drift"),
]


def test_every_setting_of_the_table_has_a_row():
    from backend.assistant.settings_preview import EASIER

    assert {row[1] for row in DIRECTIONS} == EASIER.keys()


# Only the field settings travel inside another tool, so only they have a second case. ``easier`` is named by its row.
@pytest.mark.parametrize(("nested", "tool", "key", "now", "easier", "stricter", "screen"), [
    pytest.param(nested, *row, id=f"{nested}-{row[0]}-{row[1]}-{row[2]}-easier{at}-{row[4]}-{row[5]}")
    for nested in (False, True) for at, row in enumerate(DIRECTIONS) if not nested or row[0] == "field_settings"])
def test_a_card_moves_a_setting_only_to_where_a_pass_is_harder(  # noqa: F811
        session, tool, key, now, easier, stricter, screen, nested):
    """AD-14. ``nested``: the same setting inside the change of the targets (``patch_project.fieldSettings``)."""
    _, client = session
    base = f"{API}/" + (pid := client.post(API, json=dict(name="설정 방향")).json()["id"])
    path = {"patch_project": "", "review_settings": "/review/settings", "field_settings": "/review/field-settings",
            "drift_thresholds": "/drift/thresholds"}[tool]

    def current():
        found = client.get(base + ("/drift" if tool == "drift_thresholds" else path)).json()
        return found["thresholds"] if tool == "drift_thresholds" else found

    def change(value):
        old = current()
        extra = (dict(revision=old["revision"]) if tool == "drift_thresholds" else
                 dict(secondCheckPercent=old["secondCheckPercent"]) if tool == "review_settings" else
                 dict(fieldAuditPercent=old["fieldAuditPercent"], goodOnlyStartingMode="hold_until_verified")
                 if tool == "field_settings" else {})
        return dict(extra, **{key: value})

    def step(value):
        body = change(value)
        if nested:
            full = {k: current()[k] for k in ("fieldAuditPercent", "fieldPendingHours", "goodOnlyStartingMode")}
            body = dict(targetReviewShare=.5, fieldSettings=dict(full, **{key: value}, expected=full))
        return "patch_project" if nested else tool, dict(project_id=pid, body=body)

    client.request("PUT" if path else "PATCH", base + path, json=change(now)).raise_for_status()
    for value in easier:
        sentence = no_card(session, pid, "설정을 바꾸십시오.", step(value), screen=screen)
        assert "합격이 쉬워집니다" in sentence and "직접 바꾸십시오" in sentence
        assert current()[key] == now
    if stricter is not None:
        rid, card = propose(session, pid, "설정을 바꾸십시오.", step(stricter))
        approve(session, rid, card)
        assert current()[key] == stricter


@pytest.mark.parametrize("trained", [False, True])
def test_a_good_label_is_named_by_a_card_only_before_there_is_a_result(session, trained):  # noqa: F811
    """AD-14. The first name keeps its card while nothing was trained. Another name, and the first one over a finished
    training, are chosen on the page of the photos. Taking the label away holds every pass, and keeps its card."""
    app, client = session
    pid = client.post(API, json=dict(name="양품 이름표")).json()["id"]
    base = f"{API}/{pid}"
    for label in ("OK", "NG"):
        client.post(base + "/labels", json=dict(name=label)).raise_for_status()
    if trained:
        with store.transaction(project_of(app.state.core, pid)) as state:
            store.add_job(state, "job_abcd1234", "training", last_state="done")

    def step(value):
        return "patch_project", dict(project_id=pid, body=dict(normalLabel=value))

    if trained:
        assert "양품 이름표" in no_card(session, pid, "양품 이름표를 OK로 정하십시오.", step("OK"), screen="data")
        save_good_label(client, base, "OK").raise_for_status()
    else:
        rid, card = propose(session, pid, "양품 이름표를 OK로 정하십시오.", step("OK"))
        approve(session, rid, card)
    assert client.get(base).json()["normalLabel"] == "OK"
    no_card(session, pid, "양품 이름표를 NG로 바꾸십시오.", step("NG"), screen="data")
    assert client.get(base).json()["normalLabel"] == "OK"
    rid, card = propose(session, pid, "양품 이름표를 지우십시오.", step(None))
    approve(session, rid, card)
    assert client.get(base).json()["normalLabel"] is None


# ---------------------------------------------------------------- R148: the operating model and the exception

def finished_model(session):  # noqa: F811
    pid, project = detector(session)
    with store.transaction(project) as state:
        store.add_job(state, "job_abcd1234", "training", last_state="done")
        state["jobs"]["job_abcd1234"]["created_at"] -= 60   # two models of one second are told apart by their numbers
    return pid, project, "job_abcd1234"


@pytest.mark.parametrize("missed", [0, 3])
def test_there_is_no_card_for_a_designation(session, monkeypatch, missed):  # noqa: F811
    """AD-4, AD-8: the page compares with the present model, and its reason is typed by a person."""
    pid, project, mid = finished_model(session)
    designation_facts(monkeypatch, dict(split="val", total=20, defects=10, missed=missed))
    before = store.read_state(project)
    sentence = no_card(session, pid, "새 모델을 운영 모델로 지정하십시오.", (
        "activate_model", dict(model_id=mid, project_id=pid, body=dict(reason=INVENTED))), screen="operate/model")
    assert "(학습 시작 " in sentence and "abcd12" not in sentence and "직접 지정하십시오" in sentence and mid not in sentence
    after = store.read_state(project)
    assert after["activeModelId"] == before["activeModelId"]
    assert after.get("designationHistory") == before.get("designationHistory")


RELEASE = dict(enabled=True, reason="miss_bound_exceeded", threshold=.5)


def test_a_release_of_the_exception_has_no_card_and_a_withdrawal_has_one(session):  # noqa: F811
    pid, project, mid = finished_model(session)
    for written in ({}, dict(writtenReason=INVENTED)):
        assert "(학습 시작 " in no_card(session, pid, "자동 합격 예외를 허용하십시오.", (
            "anomaly_auto_ok", dict(model_id=mid, project_id=pid, body=dict(RELEASE, **written))), screen="result")
    _, card = propose(session, pid, "자동 합격 예외를 해제하십시오.", (
        "anomaly_auto_ok", dict(model_id=mid, project_id=pid, body=dict(RELEASE, enabled=False))))
    assert card["type"] == "approval" and card["target"]["enabled"] is False, card


@pytest.mark.parametrize(("tool", "body"), [("activate_model", {}), ("anomaly_auto_ok", RELEASE)])
def test_a_model_that_is_not_there_is_not_named(session, tool, body):  # noqa: F811
    pid, _, _ = finished_model(session)
    _, end = propose(session, pid, "모델을 바꾸십시오.", (tool, dict(model_id="job_none0000", project_id=pid, body=body)))
    assert (end["type"], end["status"]) == ("error", 422) and end.get("place") is None, end


def test_the_tools_say_that_a_person_does_it_on_the_page():
    text = {name: line for area in tool_help.AREAS.values() for name, line in area.items()}
    for name in ("review_inspection", "confirm_line", "activate_model", "anomaly_auto_ok"):
        assert "Do not promise" in text[name], name
    for name in ("review_inspection", "confirm_line", "activate_model"):
        assert "a person" in text[name] and "link to" in text[name], name


# ---------------------------------------------------------------- AD-15: a person types the reason, on the page

@pytest.mark.parametrize("tool", ["patch_photo", "bulk_move"])
@pytest.mark.parametrize("reason", [None, "가", INVENTED, "조명 반사"])
def test_a_missed_defect_is_made_good_on_the_page_of_the_photos(session, two_photos, tool, reason):  # noqa: F811
    """AD-15, AD-6. One photo, or several with one among them: no card, whatever reason the call brings, also a piece
    of the request. The route's own words, and a link that selects the photos, the missed one first."""
    project, ids = two_photos
    directory = missed(session, project, ids)
    body = dict(label="OK", **({} if reason is None else dict(reason=reason)))
    target = (dict(project_id=project, body=dict(body, ids=ids)) if tool == "bulk_move"
              else dict(project_id=project, photo_id=ids[-1], body=body))
    rid, end = propose(session, project, "사진의 이름표를 OK로 변경하십시오. 조명 반사입니다.",
                       ("list_photos", dict(project_id=project, limit=2)), (tool, target))
    assert (end["type"], end["status"], end["reason"], end["tool"]) == ("error", 409, own_page.MISSED, tool), end
    assert end["place"] == dict(screen="data", photos=ids[::-1] if tool == "bulk_move" else ids[-1:])
    assert end["text"].startswith(label_requests.confirmation_required(ids).message), end["text"]
    events = session[1].get(f"{BASE}/runs/{rid}/events").json()["events"]
    assert not [event for event in events if event["type"] == "approval"], events
    assert store.read_state(directory)["photos"][ids[-1]]["label"] == "NG"


@pytest.mark.parametrize("tool", ["patch_photo", "bulk_move"])
def test_an_ordinary_label_change_keeps_its_card_and_no_reason(session, two_photos, tool):  # noqa: F811
    """No page asks for a reason here. The model's is neither on the card nor in the record under the person's name."""
    project, ids = two_photos
    directory = missed(session, project, ids)
    body = dict(label="NG", reason=INVENTED)   # a photo called good that is no missed defect
    target = (dict(project_id=project, body=dict(body, ids=ids[:1])) if tool == "bulk_move"
              else dict(project_id=project, photo_id=ids[0], body=body))
    rid, card = propose(session, project, "첫 번째 사진의 이름표를 NG로 변경하십시오.",
                        ("list_photos", dict(project_id=project, limit=2)), (tool, target))
    assert card["type"] == "approval" and INVENTED not in json.dumps(card, ensure_ascii=False), card
    approve(session, rid, card)
    photo = store.read_state(directory)["photos"][ids[0]]
    assert photo["label"] == "NG"
    correction, = photo["labelCorrections"]
    assert correction["viaAssistant"] is True and correction["reason"] == ""
    assert INVENTED not in json.dumps(correction, ensure_ascii=False)


@pytest.mark.parametrize("said", ["첫 번째 사진의 전문가 확인을 요청하십시오.", "전문가에게 물으십시오. " + INVENTED])
def test_a_question_to_an_expert_is_typed_beside_the_photo(session, two_photos, said):  # noqa: F811
    project, ids = two_photos
    sentence = no_card(session, project, said, (
        "flag_expert", dict(project_id=project, body=dict(photoId=ids[0], reason=INVENTED))), screen="data", open=ids[0])
    assert "이유를 적은 뒤 직접 요청하십시오" in sentence
    assert not review_claims.expert_requests(store.read_state(project_of(session[0].state.core, project)), ids[0])


def test_the_note_of_a_queue_act_is_not_the_models():
    """The page offers a note and requires none. The card is made without the one the model wrote."""
    body = dict(item="expert/p-1", action="resolve", note=INVENTED)
    assert project_creation.without_words("review_action", body) == dict(item="expert/p-1", action="resolve")
    assert project_creation.without_words("describe_model", dict(note="메모")) == dict(note="메모")


@pytest.mark.parametrize("nested", [False, True])
def test_the_reason_of_a_changed_setting_is_not_the_models(session, nested):  # noqa: F811
    """The page asks it of whoever makes a pass easier, which has no card. A stricter value is recorded without one."""
    app, client = session
    pid = client.post(API, json=dict(name="설정 사유")).json()["id"]
    now = client.get(f"{API}/{pid}/review/field-settings").raise_for_status().json()
    body = dict(now, fieldAuditPercent=now["fieldAuditPercent"] + 5, expected=now, reason=INVENTED)
    rid, card = propose(session, pid, "표본 확인 비율을 5%p 올리십시오.", (
        ("patch_project", dict(project_id=pid, body=dict(fieldSettings=body))) if nested else
        ("field_settings", dict(project_id=pid, body=body))))
    assert card["type"] == "approval" and INVENTED not in json.dumps(card, ensure_ascii=False), card
    approve(session, rid, card)
    assert client.get(f"{API}/{pid}/review/field-settings").json()["fieldAuditPercent"] == body["fieldAuditPercent"]
    assert INVENTED not in json.dumps(store.read_state(project_of(app.state.core, pid)), ensure_ascii=False)


# What a card may hold of the words that a page asks a person for. A new approval tool with such a field has to be put
# here, with the answer to the question of AD-15: does its page require it?
WORDS_OF_A_PERSON = {
    ("activate_model", "reason"): "no card (R148)",
    ("anomaly_auto_ok", "writtenReason"): "only for a release, which has no card (R148)",
    ("anomaly_auto_ok", "reason"): "one of the fixed codes of the evaluation",
    ("patch_photo", "reason"): "a missed defect has no card; otherwise left out",
    ("bulk_move", "reason"): "a missed defect has no card; otherwise left out",
    ("flag_expert", "reason"): "no card",
    ("review_inspection", "closureReason"): "no card",
    ("review_action", "note"): "not required; left out",
    ("field_settings", "reason"): "asked of whoever makes a pass easier, which has no card (AD-14); otherwise left out",
    ("patch_project", "reason"): "the same settings inside the project; left out",
    ("ask_label_confirmation", "reason"): "no card",
    ("review_action", "reasons"): "only with an opinion, which has no card",
    ("confirm_line", "note"): "only of a part checked by hand, which has no card",
    ("describe_model", "note"): "not required: the text itself is what is written, and the card shows it",
    ("create_snapshot", "note"): "not required: the text itself is what is written, and the card shows it",
    ("describe_model", "expectedNote"): "what stands now, compared and not stored",
    ("delete_model", "expectedNote"): "what stands now, compared and not stored",
    # A tick on the page, no words: the model cannot be designated. The card shows it among the values (``확인한 제한``).
    ("start_training", "confirmations"): "one fixed code",
    ("search_models", "confirmations"): "one fixed code",
}


def test_every_reason_of_an_approval_tool_is_answered(server):  # noqa: F811
    found = set()

    def walk(tool, schema):
        for key, value in (schema.get("properties") or {}).items():
            if any(word in key.lower() for word in ("reason", "note", "confirmation", "comment", "memo")):
                found.add((tool, key))
            for part in [value, value.get("items") or {}, *value.get("anyOf", [])]:
                if isinstance(part, dict):
                    walk(tool, part)

    for name, entry in catalogue(server[0].openapi()).items():
        if entry["approval"]:
            walk(name, entry["schema"])
    assert found == set(WORDS_OF_A_PERSON), found ^ set(WORDS_OF_A_PERSON)


# ---------------------------------------------------------------- which photos, and which rule

def test_the_card_of_a_bulk_change_names_its_photos(session, two_photos):  # noqa: F811
    project, ids = two_photos
    _, card = propose(session, project, "사진 두 장의 이름표를 재검토로 바꾸십시오.",
                      ("list_photos", dict(project_id=project, limit=2)),
                      ("bulk_move", dict(project_id=project, body=dict(ids=ids, label="재검토"))))
    assert card["type"] == "approval" and card["target"]["classChange"]["photoCount"] == 2, card
    assert set(card["target"]["ids"]) == set(card["target"]["photoNames"]) == set(ids)   # as the card of a deletion does
    assert set(card["target"]["photoNames"].values()) == {"first.png", "next.png"}


# (task, looser than .5, stricter than .5)
TASKS = [("classification", .4, .6), ("detection", .6, .4), ("segmentation", .6, .4), ("anomaly", .6, .4)]
REFUSED = ("classification", "detection")   # by the server; the other two are set on their result page


@pytest.mark.parametrize(("task", "looser", "stricter"), TASKS)
def test_the_route_refuses_a_looser_rule_where_no_page_offers_one(session, task, looser, stricter):  # noqa: F811
    _, client = session
    assert verdict.looser_threshold(task, .5, looser) and not verdict.looser_threshold(task, .5, stricter)
    assert not verdict.looser_threshold(task, .5, .5)
    url = f"{API}/" + new_project(client, name="판정 기준", task=task, reviewThreshold=.5)
    reply = client.patch(url, json=dict(reviewThreshold=looser, name="바꾼 이름"))
    if task in REFUSED:
        assert (reply.status_code, reply.json()["code"]) == (422, "looser_pass_rule"), reply.text
        now = client.get(url).json()
        assert (now["reviewThreshold"], now["name"]) == (.5, "판정 기준")   # nothing of the change is stored
        assert client.patch(url, json=dict(reviewThreshold=.5)).status_code == 200
    else:
        assert reply.status_code == 200, reply.text
        client.patch(url, json=dict(reviewThreshold=.5)).raise_for_status()
    assert client.patch(url, json=dict(reviewThreshold=stricter)).json()["reviewThreshold"] == stricter


@pytest.mark.parametrize(("task", "looser", "stricter"), TASKS)
def test_a_card_makes_the_rule_stricter_and_never_looser(session, task, looser, stricter):  # noqa: F811
    """AD-7. In every task the run names the result page, and the stricter value keeps its card."""
    _, client = session
    project = new_project(client, name="판정 기준", task=task, reviewThreshold=.5)

    def step(value):
        return "patch_project", dict(project_id=project, body=dict(reviewThreshold=value))

    sentence = no_card(session, project, f"판정 기준을 {looser}으로 바꾸십시오.", step(looser), screen="result")
    assert sentence == (routes.LOOSER_RULE if task in REFUSED else own_page.looser_rule().detail)
    assert client.get(f"{API}/{project}").json()["reviewThreshold"] == .5
    rid, card = propose(session, project, f"판정 기준을 {stricter}으로 바꾸십시오.", step(stricter))
    approve(session, rid, card)
    assert client.get(f"{API}/{project}").json()["reviewThreshold"] == stricter


@pytest.mark.parametrize(("task", "looser", "stricter"), TASKS)
def test_a_reset_is_measured_by_the_default_it_returns_to(session, monkeypatch, task, looser, stricter):  # noqa: F811
    _, client = session
    default = .5
    monkeypatch.setattr(routes, "default_review_threshold", lambda *args, **kw: default)
    for stored, easier in ((stricter, True), (looser, False)):
        made = new_project(client, name=f"초기화 {stored}", task=task, reviewThreshold=stored)
        reset = ("patch_project", dict(project_id=made, body=dict(reviewThreshold=None)))
        if easier:
            assert no_card(session, made, "판정 기준을 기본값으로 되돌리십시오.", reset, screen="result") == (
                routes.LOOSER_RESET if task in REFUSED else own_page.looser_rule().detail)
        else:
            _, card = propose(session, made, "판정 기준을 기본값으로 되돌리십시오.", reset)
            assert card["type"] == "approval", card
        reply = client.patch(f"{API}/{made}", json=dict(reviewThreshold=None))
        assert reply.status_code == (422 if easier and task in REFUSED else 200), reply.text


DEFAULT = verdict.DEFAULT_REVIEW_THRESHOLD
# (task, the stored value, what the model gives without it, is that easier?)
RESETS = [("classification", .95, .91, True), ("classification", .91, .91, False),
          ("detection", .1, .25, True), ("detection", .9, .25, False),
          ("segmentation", DEFAULT - .1, DEFAULT, True), ("segmentation", DEFAULT + .1, DEFAULT, False),
          ("anomaly", .2, .8, True), ("anomaly", .9, .8, False)]


def model_files(project, task, default):
    """The files that decide the threshold of a finished model, for each task as its training writes them."""
    from backend.tests.test_v2_evaluation_charts import MODEL, seed_classifier

    if task == "classification":
        seed_classifier(project, dict(classes=["NG", "OK"], passGate=dict(cutoff=default, normalClass="OK")))
        return MODEL
    mid = "job_abcd1234"
    root = Path(project["models_dir"]) / mid
    root.mkdir(parents=True)
    (root / "model_meta.json").write_text(json.dumps(dict(confidence=default)), encoding="utf-8")
    if task == "anomaly":
        rows = [dict(photoId="a", split="val", label="good", score=.1), dict(photoId="b", split="val", label="good", score=default),
                dict(photoId="c", split="val", label="defect", score=.9), dict(photoId="d", split="test", label="defect", score=.95)]
        (root / "anomaly-results.json").write_text(json.dumps(rows), encoding="utf-8")
        (root / "patchcore-input.json").write_text(json.dumps(dict(targetReviewShare=.1)), encoding="utf-8")
    with store.transaction(project) as state:
        store.add_job(state, mid, "training", last_state="done")
    return mid


@pytest.mark.parametrize(("task", "stored", "default", "easier"), RESETS)
def test_a_reset_names_the_value_that_will_be_in_force(session, monkeypatch, task, stored, default, easier):  # noqa: F811
    """AD-13. Every task, with the files of a trained model: the project, the refusal, the card and the saved project
    give the one value that the model has without the stored one."""
    app, client = session
    pid = new_project(client, name="기준 초기화", task=task, reviewThreshold=stored)
    project = project_of(app.state.core, pid)
    model_files(project, task, default)
    monkeypatch.setattr(routes, "_evaluate", lambda *args: dict(validationScores=[], defaultThreshold=default))
    before = client.get(f"{API}/{pid}").json()
    assert (before["reviewThreshold"], before["defaultReviewThreshold"]) == pytest.approx((stored, default))
    reset = ("patch_project", dict(project_id=pid, body=dict(reviewThreshold=None)))
    if easier:
        assert no_card(session, pid, "판정 기준을 기본값으로 되돌리십시오.", reset, screen="result") == (
            routes.LOOSER_RESET if task in REFUSED else own_page.looser_rule().detail)
        assert client.get(f"{API}/{pid}").json()["reviewThreshold"] == pytest.approx(stored)
        return
    rid, card = propose(session, pid, "판정 기준을 기본값으로 되돌리십시오.", reset)
    assert card["type"] == "approval", card
    assert card["target"]["previousProject"] == dict(reviewThreshold=pytest.approx(stored))
    assert card["target"]["reviewThreshold"] is None and card["target"]["defaultReviewThreshold"] == pytest.approx(default)
    row = next(row for row in card["writeValues"]["rows"] if row["path"] == "body.reviewThreshold")
    assert row["value"] == str(card["target"]["defaultReviewThreshold"])
    approve(session, rid, card)
    after = client.get(f"{API}/{pid}").json()
    assert (after["reviewThreshold"], after["defaultReviewThreshold"]) == pytest.approx((default, default))
    assert store.read_state(project).get("review_threshold") is None


def test_a_reset_to_a_value_that_nobody_knows_has_no_card(session):  # noqa: F811
    """AD-13. An anomaly project without a trained model has no default yet: no card can name what would be in force."""
    _, client = session
    pid = new_project(client, name="학습 전", task="anomaly", reviewThreshold=.2)
    assert client.get(f"{API}/{pid}").json()["defaultReviewThreshold"] is None
    no_card(session, pid, "판정 기준을 기본값으로 되돌리십시오.", (
        "patch_project", dict(project_id=pid, body=dict(reviewThreshold=None))), screen="result")


# ---------------------------------------------------------------- where the second person's word is given

def test_the_second_persons_word_is_refused_in_the_function_that_prepares_a_card(session, two_photos):  # noqa: F811
    """A later merge brings another refusal to the same place of ``sensitive_target``. Both have to stay: a side that is
    taken alone loses this one."""
    tree = ast.parse(textwrap.dedent(inspect.getsource(Runtime._sensitive_target)))
    assert [node for node in ast.walk(tree) if isinstance(node, ast.Attribute) and node.attr == "require_own_screen"]
    project, _ = two_photos
    for body in (dict(action="agree"), dict(action="disagree"), dict(action="decide", verdict="OK"),
                 dict(action="decide", verdict="NG")):
        rid, end = propose(session, project, "두 번째 확인을 기록하십시오.", ("review_action", dict(
            project_id=project, body=dict(body, item="second/inspection/" + "a" * 32 + "/1"))))
        assert (end["type"], end["status"], end["text"]) == ("error", 409, decision_preview.OWN_SCREEN_ONLY), end
