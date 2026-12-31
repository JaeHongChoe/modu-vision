"""카드에 적은 결과는 저장한 뒤의 기록과 같고, 카드를 만든 뒤 바뀐 내용은 저장하지 않습니다."""

import hashlib
import json
import sqlite3
import threading
import time
from contextlib import closing
from pathlib import Path

import pytest

from backend.assistant import records_preparing
from backend.api.v2 import carried, decision_records, drift_gate, evaluation_newness, photo_pages, project_removal, store
from backend.tests.assistant_every_tool import Everything
from backend.tests.photo_shown import look_line
from backend.tests.test_api_v2 import png, wait as wait_job
from backend.tests.test_api_v2_prelabel import prelabel_project  # noqa: F401
from backend.tests.test_assistant_approval_delivery import second_window, submit
from backend.tests.test_assistant_product_journeys import start_journey
from backend.tests.test_crosscheck_astra_round2_2026_12_22 import server  # noqa: F401
from backend.tests.test_crosscheck_review_guard_2026_12_20 import assign
from backend.tests.test_crosscheck_verdict import goodbad, project_of
from backend.tests.test_record_recovery_2026_12_23 import spoil
from backend.tests.test_review_claude_astra_fix_2026_12_22 import finish, interleaved, propose
from backend.tests.test_review_pace_2026_12_20 import decide, held_run
from backend.tests.test_team_assistant import session, wait  # noqa: F401
from backend.tests.test_team_server import login

pytest_plugins = ["backend.tests.test_team_server"]
SHORT = {"합격": "OK", "불합격": "NG", "재검": "REVIEW"}


def line_record(project, pid, ident, verdict, dot):
    data = png(dot=dot)
    digest = hashlib.sha256(data).hexdigest()
    with decision_records.connection(store.v2_dir(project)) as db:
        db.execute("create table if not exists mes.field_images(digest text primary key, data blob not null)")
        db.execute("insert into mes.field_images values(?,?)", (digest, data))
        decision_records.save(db, dict(
            decisionId=ident, source="api", project=pid, time="2026-12-10T00:00:00+00:00", modelId="model",
            modelVersion=None, policyVersion=None, name="part.png", photoHash=digest, overrideHistory=[],
            policy=dict(reviewThreshold=.5),   # a pass always says by which rule
            regions=[], reasons=[], verdict=verdict, fieldImageAvailable=True,
            modelVerdict={"합격": "OK", "불합격": "NG"}.get(verdict, "REVIEW")))


@pytest.mark.usefixtures("opened_release")   # a line record is decided on a card only where the line is offered
@pytest.mark.parametrize("percent", [0, 100])
@pytest.mark.parametrize("first", [None, "OK", "NG"])
def test_line_card_tells_the_verdict_that_the_record_will_have(session, percent, first):  # noqa: F811
    """처음 답한 판정, 앞선 사람의 의견, 두 사람 확인의 켜짐과 꺼짐, 요청한 동작을 모두 조합합니다."""
    app, client = session
    pid, base, project = goodbad(app.state.core, client, "라인 카드")
    assign(app, client, base)
    client.put(base + "/review/settings", json=dict(secondCheckPercent=percent)).raise_for_status()
    cases, compared = [], 0
    for answer in SHORT:
        for action in ("OK", "NG", None):
            ident = hashlib.sha256(f"{answer}/{action}".encode()).hexdigest()[:32]
            line_record(project, pid, ident, answer, 40 + len(cases))
            cases.append((ident, action))
    if first:
        client.headers.update(login(client, "member"))
        for ident, _ in cases:
            look_line(client, base, ident)
            client.put(f"{base}/line-decisions/{ident}/confirmation",
                       json=dict(revision=0, verdict=first, visibleMs=900)).raise_for_status()
        client.headers.update(login(client, "admin"))

    def saved(ident):
        with decision_records.preview_connection(store.v2_dir(project)) as db:
            return json.loads(db.execute("select body from mes.decisions where id=?", (ident,)).fetchone()[0])

    def listed(ident):
        """목록이 말하는 지금 판정입니다. 멈춘 합격은 저장된 말이 합격이어도 재검입니다."""
        return next(row for row in client.get(base + "/decisions").json()["items"] if row["decisionId"] == ident)["verdict"]

    for ident, action in cases:
        before, now = saved(ident), listed(ident)
        rid, card = propose(session, pid, "confirm_line", decision_id=ident,
                            body=dict(revision=int(bool(first)), verdict=action))
        if card["type"] == "error":
            assert card["status"] in (409, 412), card
            assert (card.get("reason") == "assistant_own_page") is (action == "OK"), card   # R148: a pass has no card
            assert saved(ident) == before
            continue
        view = card["target"]["review"]
        assert view["standing"] == SHORT[now]
        end = finish(client, rid, card, **({} if action is None else dict(visibleMs=900)))
        assert end["state"] == "done", end["events"][-1]
        after = saved(ident)
        assert listed(ident) == after["verdict"]
        waits = (after.get("lineSecondCheck") or {}).get("state") == "pending"
        told = view["outcome"]
        assert action != "OK" and told["verdict"] == SHORT[after["verdict"]], (told, after)
        assert (told["secondCheck"] == "pending") == waits == view.get("waitsForSecond", False), (told, after)
        # No card leaves a pass that did not stand before (R148).
        assert told["verdict"] != "OK" or now == "합격", (view, before)
        shown = [event["result"] for event in end["events"] if event["type"] == "result" and event.get("result")][-1]
        assert shown["standing"] == SHORT[after["verdict"]] and (shown.get("secondCheck") == "pending") == waits
        compared += 1
    assert compared >= 2


@pytest.mark.parametrize("percent", [0, 100])
@pytest.mark.parametrize(("first", "actions"), [(None, ("OK", "NG")), ("OK", ("NG", None)), ("NG", ("OK", None))])
def test_photo_card_tells_the_verdict_that_the_photo_will_have(session, monkeypatch, percent, first, actions):  # noqa: F811
    app, client = session
    names = [f"{i}.png" for i in range(len(actions))]
    pid, base, run, summary, rows = held_run(app.state.core, client, monkeypatch, "사진 카드", names)
    client.put(base + "/review/settings", json=dict(secondCheckPercent=percent)).raise_for_status()
    compared = 0
    for name, action in zip(names, actions, strict=True):
        photo = rows[name]["id"]
        if first:
            decide(client, run, summary, photo, first, 0, visibleMs=900).raise_for_status()
        target = dict(jid=run.split("/")[-1], pid=photo)
        now = dict(revision=int(bool(first)), policyRevision=summary["policyRevision"])
        rid, card = propose(session, pid, "undo_inspection", **target, **now) if action is None else propose(
            session, pid, "review_inspection", **target, body=dict(decision=action, override=bool(first), **now))
        if card["type"] == "error":
            assert card["status"] == 409, card
            assert (card.get("reason") == "assistant_own_page") is (action == "OK"), card   # R148: a pass has no card
            continue
        view = card["target"]["review"]
        assert action != "OK" and "needsTwoPeople" not in view, view
        told = view["outcome"]["verdict"] if action else "REVIEW" if view["reviewAfterUndo"] else view["initial"]
        assert told != "OK", view
        end = finish(client, rid, card, **(dict(visibleMs=900) if action else {}))
        assert end["state"] == "done", end["events"][-1]
        row, = [r for r in client.get(run + "/photos").json()["items"] if r["id"] == photo]
        assert told == ("REVIEW" if row.get("needsReview") else row["decision"] or row["verdict"]), (told, row)
        compared += 1
    assert compared


def test_a_reject_through_the_assistant_is_the_second_opinion_on_a_waiting_pass(session, monkeypatch):  # noqa: F811
    """앞선 판정을 가린 프로젝트에서 검사자의 불합격 카드를 끝까지 승인합니다. 카드는 누가 먼저 합격으로 확인했는지와 관계없이 같고,
    먼저 확인한 사람이 있으면 두 의견이 갈린 재검이, 없으면 불합격이 됩니다. 합격은 카드가 없습니다(R148)."""
    app, client = session
    names = [f"{name}.png" for name in ("nobody", "against")]
    pid, base, run, summary, rows = held_run(app.state.core, client, monkeypatch, "두 사람의 의견", names)
    assign(app, client, base)
    client.put(base + "/review/settings", json=dict(secondCheckPercent=100, secondCheckBlind=True)).raise_for_status()
    photos = {name.split(".")[0]: rows[name]["id"] for name in names}
    decide(client, run, summary, photos["against"], "OK", 0, visibleMs=900).raise_for_status()

    def reject(name, revision):
        client.headers.update(login(client, "member"))
        rid, card = propose(session, pid, "review_inspection", jid=run.split("/")[-1], pid=photos[name], body=dict(
            decision="NG", override=False, revision=revision, policyRevision=summary["policyRevision"]))
        end = finish(client, rid, card, visibleMs=900)
        assert end["state"] == "done", end["events"][-1]
        shown = [event["result"] for event in end["events"] if event["type"] == "result" and event.get("result")][-1]
        client.headers.update(login(client, "admin"))
        ident = f"{run.split('/')[-1]}-{photos[name]}"
        listed, = [r for r in client.get(base + "/decisions").json()["items"] if r["decisionId"] == ident]
        assert SHORT[listed["verdict"]] == shown["standing"], (listed, shown)   # told as it was recorded
        return card["target"]["review"], listed["verdict"]

    nobody, alone = reject("nobody", 0)
    # The number of the photo is 0 for the second person as well: a 1 would tell that somebody has answered.
    against, second = reject("against", 0)
    assert (alone, second) == ("불합격", "재검")
    own_number = {"photoName"}
    assert {k: v for k, v in nobody.items() if k not in own_number} == {k: v for k, v in against.items() if k not in own_number}
    results = store.metadata(project_of(app.state.core, pid))[0].get("reviewResults", {})
    said = {key.split("/")[2].rpartition("-")[2]: (value["action"], value["who"]) for key, value in results.items()}
    assert said == {str(photos["against"]): ("disagree", "member")}


@pytest.mark.parametrize("cut", (False, True), ids=("in a name", "cut off"))
def test_one_damaged_byte_in_the_ledger_ends_no_card(session, monkeypatch, cut):  # noqa: F811
    """원장의 한 기록에 UTF-8이 아닌 바이트가 있어도 다른 사진의 카드는 그대로 나옵니다. 파일을 그대로 읽을 때와
    사본을 만들 때 모두 해당하며, 손상된 기록은 읽을 수 없는 기록으로 남습니다."""
    app, client = session
    pid, _, run, summary, rows = held_run(app.state.core, client, monkeypatch, "손상된 바이트", ["1.png", "2.png"])
    project, jid = project_of(app.state.core, pid), run.split("/")[-1]
    sound, damaged = (f"{jid}-{rows[name]['id']}" for name in ("1.png", "2.png"))
    # The server puts such a row aside as soon as it meets it. It is damaged here on a copy of the ledger, so that the
    # reading is asked before that.
    here = store.v2_dir(project)
    kept = dict(project_dir=str(here.parent / "damaged"))
    store.v2_dir(kept).mkdir(parents=True)
    with decision_records.connection(here) as db:
        db.commit()
        db.execute("vacuum mes into ?", (str(store.v2_dir(kept) / decision_records.FILE),))
    spoil(kept, damaged, cut=cut)
    for private in (False, True):
        with decision_records.preview_connection(store.v2_dir(kept), private=private) as db:
            found = {ident: decision_records.record_recovery.readable(body) for ident, body in db.execute(
                "select id, body from mes.decisions")}
            assert found[sound]["decisionId"] == sound and found[damaged] is None, (private, found)
    spoil(project, damaged, cut=cut)
    # The running server compares the project again as soon as it meets the record, and answers 503 until that is done: to
    # the card, and to the run that a person approves. The pages are asked until it met the record and compared them all.
    until, waited = time.monotonic() + 60, []
    while True:
        answer = client.get(f"/api/v2/projects/{pid}/decisions")
        with decision_records.connection(here) as db:
            aside = db.execute("select count(*) from mes.damaged_decisions").fetchone()[0]
        if answer.status_code == 200 and aside and carried.ready(project):
            break
        waited.append((answer.status_code, aside, answer.text[:300]))
        assert time.monotonic() < until, waited[-3:]
        time.sleep(.2)
    rid, card = propose(session, pid, "review_inspection", jid=jid, pid=rows["1.png"]["id"], body=dict(
        decision="NG", override=False, revision=0, policyRevision=summary["policyRevision"]))
    assert card["type"] == "approval", (card, waited)
    ended = finish(client, rid, card, visibleMs=900)
    assert ended["state"] == "done", (ended, waited)


@pytest.fixture
def comparing(monkeypatch):
    """Holds the comparison of a project open from the moment it is owed until ``go`` is set."""
    compare, go = carried._compare, threading.Event()
    go.set()   # the project is made and compared as always before
    monkeypatch.setattr(carried, "_compare", lambda *a: (go.wait(60), compare(*a))[1])

    def owed(project):
        go.clear()
        carried.ask_again(store.v2_dir(project), "text")
    yield owed, go
    go.set()


def test_an_approval_while_the_records_are_compared_says_so_and_changes_nothing(session, monkeypatch, comparing):  # noqa: F811
    """승인하는 동안 서버가 프로젝트의 기록을 대조하고 있으면 실행은 그 이유와 다시 요청하라는 안내로 끝나고, 아무것도 바뀌지 않습니다.
    대조가 끝난 뒤 같은 요청은 그대로 처리됩니다."""
    app, client = session
    pid, _, run, summary, rows = held_run(app.state.core, client, monkeypatch, "대조 중 승인", ["1.png"])
    project, photo_id = project_of(app.state.core, pid), rows["1.png"]["id"]
    owed, go = comparing

    def ask():
        return propose(session, pid, "review_inspection", jid=run.split("/")[-1], pid=photo_id, body=dict(
            decision="NG", override=False, revision=0, policyRevision=summary["policyRevision"]))
    before = client.get(run + "/photos").raise_for_status().json()["items"]
    rid, card = ask()
    owed(project)
    ended = finish(client, rid, card, visibleMs=900)
    last = ended["events"][-1]
    assert ended["state"] == "failed", ended
    assert {k: last.get(k) for k in ("type", "status", "reason", "tool", "text")} == dict(
        type="error", status=503, reason="assistant_records_preparing", tool="review_inspection", text=records_preparing.MESSAGE)
    assert not any(event["type"] == "final" for event in ended["events"])
    go.set()
    until = time.monotonic() + 60
    while not carried.ready(project):
        client.get(f"/api/v2/projects/{pid}/decisions")
        assert time.monotonic() < until
        time.sleep(.05)
    assert client.get(run + "/photos").raise_for_status().json()["items"] == before and before[0]["decision"] is None
    rid, card = ask()   # the same request again
    assert finish(client, rid, card, visibleMs=900)["state"] == "done"
    row, = client.get(run + "/photos").raise_for_status().json()["items"]
    assert row["decision"] == "NG", row


def test_a_comparison_that_ended_before_the_approval_is_not_told(session, monkeypatch, comparing):  # noqa: F811
    app, client = session
    pid, _, run, summary, rows = held_run(app.state.core, client, monkeypatch, "승인 전 대조 완료", ["1.png"])
    project, (owed, go) = project_of(app.state.core, pid), comparing
    rid, card = propose(session, pid, "review_inspection", jid=run.split("/")[-1], pid=rows["1.png"]["id"], body=dict(
        decision="NG", override=False, revision=0, policyRevision=summary["policyRevision"]))
    owed(project)
    go.set()
    until = time.monotonic() + 60
    while not carried.ready(project):
        client.get(f"/api/v2/projects/{pid}/decisions")
        assert time.monotonic() < until
        time.sleep(.05)
    ended = finish(client, rid, card, visibleMs=900)
    assert ended["state"] == "done" and not any(event.get("reason") == records_preparing.REASON for event in ended["events"]), ended


def test_what_a_run_did_before_the_records_were_compared_is_not_denied(session, monkeypatch, comparing):  # noqa: F811
    """앞서 승인한 작업이 처리된 뒤에 기록 대조를 만나면, 바뀐 것이 없다고 말하지 않습니다."""
    app, client = session
    pid, _, run, summary, rows = held_run(app.state.core, client, monkeypatch, "앞선 작업 뒤 대조", ["1.png"])
    project, (owed, _) = project_of(app.state.core, pid), comparing
    invoke = app.state.assistant.invoke

    async def late(r, name, args):
        if name == "list_photos" and r.get("operation_requested"):   # each run also lists photos before its first act
            owed(project)
        return await invoke(r, name, args)
    monkeypatch.setattr(app.state.assistant, "invoke", late)
    rid, _ = start_journey(session, "불합격으로 확정한 뒤 사진을 보여 주십시오.", [
        ("review_inspection", dict(project_id=pid, jid=run.split("/")[-1], pid=rows["1.png"]["id"], body=dict(
            decision="NG", override=False, revision=0, policyRevision=summary["policyRevision"]))),
        ("list_photos", dict(project_id=pid, limit=1)), ("final", {"text": "결과를 확인하십시오."})], project=pid)
    ended = finish(client, rid, wait(client, rid, "approval", "failed")["events"][-1], visibleMs=900)
    last = ended["events"][-1]
    assert (ended["state"], last["reason"], last["text"]) == ("failed", records_preparing.REASON, records_preparing.AFTER_EARLIER), ended


def test_the_reasons_the_assistant_knows_are_those_the_server_gives():
    assert carried.CHECK_RUNNING in records_preparing.CODES


# ------------------------------------------------------------------------------------------------ project removal

def tag(it):
    it.peer.post(it.base + "/photo-organize/apply", json=dict(
        selection=dict(ids=[it.photo["id"]]), addTags=["재확인"])).raise_for_status()


def photo(it):
    reply = it.peer.post(it.base + "/imports", files=[("files", ("added.png", png(dot=51), "image/png"))])
    reply.raise_for_status()
    assert wait_job(it.peer, it.pid, reply.json()["id"])["state"] == "done"


def label(it):
    it.peer.post(it.base + "/labels", json=dict(name="chip")).raise_for_status()


def box(it):
    it.peer.put(f"{it.base}/photos/{it.photo['id']}/annotation",
                json=dict(revision=it.photo["revision"], reviewed=False, boxes=[])).raise_for_status()


def line_decision(it):
    line_record(it.project, it.pid, "e" * 32, "재검", 44)


def model(it):
    (it.models / "detector.onnx").write_bytes(b"another model")


def setting(it):
    it.peer.put(it.base + "/review/settings", json=dict(secondCheckPercent=100)).raise_for_status()


def model_name(it):
    it.peer.patch(f"{it.base}/models/{it.models.name}", json=dict(name="바꾼 이름")).raise_for_status()


def inspection(it):
    it.another_run(63)


def photo_verdict(it):
    it.peer.post(f"{it.base}/inspections/{it.run}/photos/1/decision", json=dict(
        decision="NG", revision=0, policyRevision=it.policy)).raise_for_status()


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("change", [tag, photo, label, box, line_decision, photo_verdict, inspection, model,
                                    model_name, setting], ids=lambda f: f.__name__)
def test_removal_is_refused_after_any_change_of_the_project(session, prelabel_project, monkeypatch, change):  # noqa: F811
    app, client = session
    it = Everything(session, prelabel_project, monkeypatch)
    it.models = Path(it.project["models_dir"]) / it.model
    rid, card = propose(session, it.pid, "delete_project")
    assert card["type"] == "approval", card
    with second_window(client) as it.peer:
        seen = interleaved(app, monkeypatch, "delete_project", lambda: change(it))
        submit(client, rid, card).raise_for_status()
        end = wait(client, rid, "failed", "done")
    assert seen == ["delete_project"], end["events"][-1]
    # These changes reach the final removal check. The project starts with three
    # inspection re-checks and one line re-check, none waiting for a second person.
    undecided = {line_decision: 5, photo_verdict: 3, model: 4, tag: 4, inspection: 5}
    expected = project_removal.CHANGED
    if change in undecided:
        expected += f" 미전송 정정 통보 0건입니다. 두 번째 확인 대기 0장입니다. 판정하지 않은 재검 {undecided[change]}장입니다."
    assert (end["events"][-1]["status"], end["events"][-1]["text"]) == (412, expected)
    assert Path(it.project["project_dir"]).is_dir()


@pytest.mark.usefixtures("opened_release")
def test_what_the_server_writes_by_itself_refuses_no_removal(session, prelabel_project, monkeypatch):  # noqa: F811
    """The change watch keeps its last look every few seconds, and the pixels of inspected photos are read behind their
    answers. A project in operation could never be deleted with a card that compares these files."""
    app, client = session
    it = Everything(session, prelabel_project, monkeypatch)
    directory = store.v2_dir(it.project)

    def work():
        with drift_gate._write(directory) as db:
            db.execute("insert or replace into number(id,last) values(1,(select coalesce(max(last),0)+1 from number))")
        with closing(sqlite3.connect(directory / evaluation_newness.FILE)) as db, db:
            db.execute("create table later(id integer)")

    rid, card = propose(session, it.pid, "delete_project")
    seen = interleaved(app, monkeypatch, "delete_project", work)
    submit(client, rid, card).raise_for_status()
    end = wait(client, rid, "failed", "done")
    assert seen == ["delete_project"] and not Path(it.project["project_dir"]).exists(), end["events"][-1]


def test_removal_card_counts_from_the_list_that_the_deletion_walks(session, prelabel_project):  # noqa: F811
    client, pid, base, project, *_ = prelabel_project
    with photo_pages.preview_connection(project) as db:
        photos = db.execute("select count(*) from photos").fetchone()[0]
    rows = project_removal.inventory(project)
    root = Path(project["project_dir"])
    assert {name for name, *_ in rows} == {p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file()}
    rid, card = propose(session, pid, "delete_project")
    assert card["target"]["removal"]["photos"] == photos
    submit(client, rid, card).raise_for_status()
    wait(client, rid, "done", "failed")
    assert client.get(base).status_code == 404 and not root.exists()


def test_a_list_without_time_asks_to_read_again_without_suggesting_a_write(session, monkeypatch):  # noqa: F811
    from backend.api.v2 import routes
    from backend.api.v2.errors import page_not_in_time

    def late(*args):
        raise page_not_in_time()

    monkeypatch.setattr(routes, "_listed_projects", late)
    rid, _ = start_journey(session, "프로젝트 목록을 보여 주십시오.", [("list_projects", {})])
    last = wait(session[1], rid, "failed")["events"][-1]
    assert (last["status"], last["reason"]) == (503, "assistant_page_not_in_time")
    assert "바뀐 내용은 없습니다" in last["text"] and "잠시 뒤" in last["text"]
    assert "작업 기록" not in last["text"] and "정리" not in last["text"]
