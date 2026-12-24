"""카드에 적은 결과는 저장한 뒤의 기록과 같고, 카드를 만든 뒤 바뀐 내용은 저장하지 않습니다."""

import hashlib
import json
import time
from pathlib import Path

import pytest

from backend.api.v2 import decision_records, photo_pages, project_removal, store
from backend.tests.assistant_every_tool import Everything
from backend.tests.photo_shown import look_line
from backend.tests.test_api_v2 import png, wait as wait_job
from backend.tests.test_api_v2_prelabel import prelabel_project  # noqa: F401
from backend.tests.test_assistant_approval_delivery import second_window, submit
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
            assert saved(ident) == before
            continue
        view = card["target"]["review"]
        assert view["standing"] == SHORT[now]
        end = finish(client, rid, card, **({} if action is None else dict(visibleMs=900)))
        assert end["state"] == "done", end["events"][-1]
        after = saved(ident)
        assert listed(ident) == after["verdict"]
        waits = (after.get("lineSecondCheck") or {}).get("state") == "pending"
        if view.get("needsTwoPeople"):
            # Only photos that two people confirmed become a pass. What this record will be is not forecast.
            assert action == "OK" and percent and not {"outcome", "waitsForSecond"} & view.keys(), view
            assert after["verdict"] != "합격", (view, after)
        else:
            told = view["outcome"]
            assert told["verdict"] == SHORT[after["verdict"]], (told, after)
            assert (told["secondCheck"] == "pending") == waits == view.get("waitsForSecond", False), (told, after)
            # With the check on, one person's pass is one only over the machine's own answer of pass.
            assert action != "OK" or not percent or before["verdict"] == "합격", (view, before)
        shown = [event["result"] for event in end["events"] if event["type"] == "result" and event.get("result")][-1]
        assert shown["standing"] == SHORT[after["verdict"]] and (shown.get("secondCheck") == "pending") == waits
        compared += 1
    assert compared >= 2


def test_with_the_check_on_one_card_alone_tells_a_pass(session):  # noqa: F811
    """두 사람 확인을 켠 동안 합격 카드는 두 사람이 필요하다고만 말합니다. 장비가 스스로 합격으로 답한 라인 기록만 예외입니다.
    한 사람이 확인해도 합격 그대로이므로 카드도 기록한 뒤의 판정을 말합니다."""
    app, client = session
    pid, base, project = goodbad(app.state.core, client, "합격 카드 두 가지")
    client.put(base + "/review/settings", json=dict(secondCheckPercent=100)).raise_for_status()
    told = {}
    for number, answer in enumerate(SHORT):
        line_record(project, pid, f"{number}" * 32, answer, 40 + number)
        rid, card = propose(session, pid, "confirm_line", decision_id=f"{number}" * 32, body=dict(revision=0, verdict="OK"))
        assert finish(client, rid, card, visibleMs=900)["state"] == "done"
        now, = [r["verdict"] for r in client.get(base + "/decisions").json()["items"] if r["decisionId"] == f"{number}" * 32]
        view = card["target"]["review"]
        told[answer] = view.get("needsTwoPeople"), view.get("outcome"), now
    assert told == {"합격": (None, dict(verdict="OK", secondCheck=None), "합격"),
                    "불합격": (True, None, "불합격"), "재검": (True, None, "재검")}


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
        if action == "OK" and percent:
            assert view["needsTwoPeople"] is True and not {"outcome", "waitsForSecond"} & view.keys(), view
            told = "REVIEW"   # the other tests of the sentence: ``test_a_pass_through_the_assistant_…``
        else:
            assert "needsTwoPeople" not in view
            told = view["outcome"]["verdict"] if action else "REVIEW" if view["reviewAfterUndo"] else view["initial"]
        end = finish(client, rid, card, **(dict(visibleMs=900) if action else {}))
        assert end["state"] == "done", end["events"][-1]
        row, = [r for r in client.get(run + "/photos").json()["items"] if r["id"] == photo]
        assert told == ("REVIEW" if row.get("needsReview") else row["decision"] or row["verdict"]), (told, row)
        compared += 1
    assert compared


def test_a_pass_through_the_assistant_stands_on_two_people(session, monkeypatch):  # noqa: F811
    """앞선 판정을 가린 프로젝트에서 카드를 끝까지 승인합니다. 검사자의 카드는 누가 먼저 합격으로 확인했는지와 관계없이 같고,
    두 사람이 확인한 사진만 합격이 됩니다."""
    app, client = session
    names = [f"{name}.png" for name in ("second", "nobody", "own", "against")]
    pid, base, run, summary, rows = held_run(app.state.core, client, monkeypatch, "두 사람의 합격", names)
    assign(app, client, base)
    client.put(base + "/review/settings", json=dict(secondCheckPercent=100, secondCheckBlind=True)).raise_for_status()
    photos = dict(zip(("second", "nobody", "own", "against"), (rows[name]["id"] for name in names), strict=True))
    for name in ("second", "own", "against"):
        decide(client, run, summary, photos[name], "OK", 0, visibleMs=900).raise_for_status()

    def approve(name, who, decision, revision, override=False):
        client.headers.update(login(client, who))
        rid, card = propose(session, pid, "review_inspection", jid=run.split("/")[-1], pid=photos[name], body=dict(
            decision=decision, override=override, revision=revision, policyRevision=summary["policyRevision"]))
        end = finish(client, rid, card, visibleMs=900)
        assert end["state"] == "done", end["events"][-1]
        shown = [event["result"] for event in end["events"] if event["type"] == "result" and event.get("result")][-1]
        client.headers.update(login(client, "admin"))
        row, = [r for r in client.get(run + "/photos").json()["items"] if r["id"] == photos[name]]
        ident = f"{run.split('/')[-1]}-{photos[name]}"
        listed, = [r for r in client.get(base + "/decisions").json()["items"] if r["decisionId"] == ident]
        with decision_records.preview_connection(store.v2_dir(project_of(app.state.core, pid))) as db:
            record = json.loads(db.execute("select body from mes.decisions where id=?", (ident,)).fetchone()[0])
        assert SHORT[listed["verdict"]] == shown["standing"], (listed, shown)   # told as it was recorded
        return card["target"]["review"], shown, row, listed["verdict"], {
            entry["actor"] for entry in record["overrideHistory"] if entry["decision"] == "OK"}

    def opinions():
        results = store.metadata(project_of(app.state.core, pid))[0].get("reviewResults", {})
        return {key.split("/")[2].rpartition("-")[2]: (value["action"], value["who"]) for key, value in results.items()}

    # Somebody else was first: the inspector's word is the second one, and the record is a pass of two people.
    second, shown, row, verdict, said = approve("second", "member", "OK", 1)
    assert (verdict, row["decision"], row["secondCheck"]) == ("합격", "OK", "agreed"), row
    assert said == {"admin"} and opinions() == {str(photos["second"]): ("agree", "member")}
    assert "secondCheck" not in shown
    # Nobody was: theirs is the first word, and the photo stays a re-check.
    nobody, shown, row, verdict, said = approve("nobody", "member", "OK", 0)
    assert (verdict, row["secondCheck"], shown["secondCheck"], said) == ("재검", "pending", "pending", {"member"}), row
    # The two cards say the same: the sentence, and nothing of what the photo will be.
    for view in (second, nobody):
        assert view["needsTwoPeople"] is True and not {"outcome", "waitsForSecond", "recordedAs"} & view.keys(), view
    own_number = {"photoName", "revision"}
    assert {k: v for k, v in second.items() if k not in own_number} == {k: v for k, v in nobody.items() if k not in own_number}
    # The first person approves it once more: one person, however often, is no pass.
    view, shown, row, verdict, said = approve("own", "admin", "OK", 1, override=True)
    assert view["needsTwoPeople"] is True and "outcome" not in view
    assert (verdict, row["secondCheck"], shown["secondCheck"], said) == ("재검", "pending", "pending", {"admin"}), row
    # The second person rejects: two opinions, no pass.
    _, shown, row, verdict, _ = approve("against", "member", "NG", 1)
    assert verdict == "재검" and shown["standing"] == "REVIEW", (shown, row)
    assert opinions()[str(photos["against"])] == ("disagree", "member")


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
    # The running server compares the project again as soon as it meets the record, and answers 503 until that is done.
    until, waited = time.monotonic() + 60, []
    while True:
        rid, card = propose(session, pid, "review_inspection", jid=jid, pid=rows["1.png"]["id"], body=dict(
            decision="NG", override=False, revision=0, policyRevision=summary["policyRevision"]))
        if card.get("status") != 503 or time.monotonic() > until:
            break
        answer = client.get(run)
        waited.append((answer.status_code, answer.text[:300]))
        time.sleep(1)
    assert card["type"] == "approval", (card, waited)
    assert finish(client, rid, card, visibleMs=900)["state"] == "done"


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
