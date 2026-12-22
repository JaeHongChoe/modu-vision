"""카드에 적은 결과는 저장한 뒤의 기록과 같고, 카드를 만든 뒤 바뀐 내용은 저장하지 않습니다."""

import hashlib
import json
from pathlib import Path

import pytest

from backend.api.v2 import decision_records, photo_pages, project_removal, store
from backend.tests.assistant_every_tool import Everything
from backend.tests.test_api_v2 import png, wait as wait_job
from backend.tests.test_api_v2_prelabel import prelabel_project  # noqa: F401
from backend.tests.test_assistant_approval_delivery import second_window, submit
from backend.tests.test_crosscheck_astra_round2_2026_12_22 import server  # noqa: F401
from backend.tests.test_crosscheck_review_guard_2026_12_20 import assign
from backend.tests.test_crosscheck_verdict import goodbad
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
            modelVersion=None, policyVersion=None, name="part.png", photoHash=digest, overrideHistory=[], policy={},
            regions=[], reasons=[], verdict=verdict, fieldImageAvailable=True))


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
        assert told["verdict"] == SHORT[after["verdict"]], (told, after)
        assert (told["secondCheck"] == "pending") == waits == view.get("waitsForSecond", False), (told, after)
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
            continue
        view = card["target"]["review"]
        told = view["outcome"]["verdict"] if action else "REVIEW" if view["reviewAfterUndo"] else view["initial"]
        end = finish(client, rid, card, **(dict(visibleMs=900) if action else {}))
        assert end["state"] == "done", end["events"][-1]
        row, = [r for r in client.get(run + "/photos").json()["items"] if r["id"] == photo]
        assert told == ("REVIEW" if row.get("needsReview") else row["decision"] or row["verdict"]), (told, row)
        compared += 1
    assert compared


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
    assert (end["events"][-1]["status"], end["events"][-1]["text"]) == (412, project_removal.CHANGED)
    assert Path(it.project["project_dir"]).is_dir()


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
