"""AD-12 (R148): no approval card for an act after which another photo or line record counts as passed and does not now.

A reject holds every pass of the same picture. Whoever takes it back, answers its region again or deletes its inspection
lets those passes count. The question is ``pass_releases``: it tries the act and asks the one list of conditions
(``pass_stops``). It is asked before the card and again in the transaction that would store the act. On its own page the
act is what it was."""
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from backend.api.v2 import (
    carried, decision_records, designation, drift_watch, field_evidence, inspection, lifecycle, line_inference, model_binding,
    pass_releases, pass_stops, record_recovery, restored_passes, review_claims, store, verdicts,
)
from backend.assistant import decision_preview, own_page
from backend.tests.test_assistant_approval_door_2026_12_24 import approve, missed, no_card, propose
from backend.tests.test_assistant_cards_match_writes_2026_12_22 import line_record
from backend.tests.test_assistant_photo_edits import two_photos  # noqa: F401
from backend.tests.test_assistant_product_journeys import API, respond
from backend.tests.test_carried_decisions import ledger, photo, run_id
from backend.tests import test_crosscheck_verdict as stand
from backend.tests.test_crosscheck_astra_round2_2026_12_22 import detector
from backend.tests.test_crosscheck_verdict import (  # noqa: F401
    decide, goodbad, held_pass, model_pass, project_of, stand_in, stored_evaluation_pass, terminal, upload,
)
from backend.tests.evaluation_record import with_measured_files
from backend.tests.test_team_assistant import session, wait  # noqa: F401
from backend.tests.test_team_server import login
from backend.tests.test_verdict_enumeration import _copy, _put_back

pytest_plugins = ["backend.tests.test_team_server"]
PASS, REVIEW = ("OK", "합격"), ("REVIEW", "재검")
ACTS = ["undo_inspection", "review_region", "delete_inspection"]
OF_THE_LINE = pytest.mark.usefixtures("opened_release")   # a person confirms a line record only where the line is offered


@pytest.fixture(autouse=True)
def _the_line_for_its_act(request):
    if getattr(request.node, "callspec", None) and request.node.callspec.params.get("act") == "confirm_line":
        request.getfixturevalue("opened_release")


def scene(session, monkeypatch, act, runs=1):  # noqa: F811
    """A person rejected a picture, in an inspection or on the line. The same picture is in ``runs`` other inspections,
    where nobody decided yet."""
    app, client = session
    region = act == "review_region"
    if region:
        pid, _ = detector(session)
        base, model = f"{API}/{pid}", "job_bcad1234"
        monkeypatch.setattr(inspection, "Detector", lambda *args: object())
        monkeypatch.setattr(inspection, "run_policy", lambda *args: {"reviewThreshold": .9})
        monkeypatch.setattr(inspection.carry, "runtime_identity", lambda *args: "runtime")
        stand_in(monkeypatch, lambda name: dict(verdict="REVIEW", boxes=[dict(x=1, y=2, w=8, h=3, confidence=.8)]))
    else:
        pid, base, _ = goodbad(app.state.core, client, "다른 검사의 합격")
        model = "model"
        stand_in(monkeypatch, held_pass)
    project = project_of(app.state.core, pid)
    paths = [upload(client, base, ["part.png"], model) for _ in range(runs + (act != "confirm_line"))]
    summaries = {path: terminal(client, path) for path in paths}
    if act == "confirm_line":
        ident = "a" * 32
        line_record(project, pid, ident, "재검", 0)
        path = f"{base}/line-decisions/{ident}/confirmation"
        client.put(path, json=dict(revision=0, verdict="NG")).raise_for_status()
        step = dict(project_id=pid, decision_id=ident, body=dict(revision=1, verdict=None))
        page = lambda: client.put(path, json=dict(revision=1, verdict=None))  # noqa: E731
        place = dict(screen="line", decision=ident)
    else:
        first = paths.pop(0)
        step = dict(project_id=pid, jid=run_id(first), pid=1)
        place = dict(screen="photo", run=run_id(first), photo=1)
        if region:
            mark, = photo(client, first)["regionDecisions"]
            answer = first + "/photos/1/regions/0/decision", dict(evidenceHash=mark["evidenceHash"], decision="dismiss")
            client.put(answer[0], json=dict(answer[1], decision="confirm")).raise_for_status()
            step.update(index=0, body=answer[1])
            page = lambda: client.put(answer[0], json=answer[1])  # noqa: E731
        else:
            decide(client, first, summaries[first], 1, "NG", 0).raise_for_status()
            said = dict(revision=1, policyRevision=summaries[first]["policyRevision"])
            if act == "undo_inspection":
                step.update(said)
                page = lambda: client.delete(first + "/photos/1/decision", params=said)  # noqa: E731
            else:
                client.post(first + "/archive", json={}).raise_for_status()
                step = dict(project_id=pid, jid=run_id(first))
                page = lambda: client.delete(first)  # noqa: E731
                place = dict(screen="operate/inspect")

    def give(path):
        decide(client, path, summaries[path], 1, "OK", 0, visibleMs=900).raise_for_status()

    def now(path):
        return photo(client, path)["decision"], ledger(client, base)[run_id(path) + "-1"]["verdict"]

    return SimpleNamespace(pid=pid, base=base, project=project, others=paths, step=(act, step), page=page, place=place,
                           give=give, now=now)


@pytest.mark.parametrize("act", ACTS)
def test_an_act_that_lets_other_photos_pass_has_no_card(session, monkeypatch, act):  # noqa: F811
    it = scene(session, monkeypatch, act, runs=2)
    for path in it.others:
        it.give(path)
        assert it.now(path) == REVIEW and photo(session[1], path)["reasonCode"] == verdicts.CONFLICT
    sentence = no_card(session, it.pid, "앞서 말한 내용을 처리하십시오.", it.step, **it.place)
    assert "다른 검사 2건의 사진 2장이 합격이 됩니다" in sentence and "직접 처리하십시오" in sentence
    assert [it.now(path) for path in it.others] == [REVIEW, REVIEW]


@pytest.mark.parametrize("act", ACTS)
@pytest.mark.parametrize("late", [False, True], ids=["before the approval", "while it is stored"])
def test_a_pass_given_after_the_card_is_asked_for_again(session, monkeypatch, act, late):  # noqa: F811
    """The card was right when it was made: nobody had passed the other photo. ``late``: also the last look at the card's
    subject came before that pass, and the transaction that would store the act refuses it."""
    _, client = session
    it = scene(session, monkeypatch, act)
    other, = it.others
    rid, card = propose(session, it.pid, "앞서 말한 내용을 처리하십시오.", it.step)
    assert card["type"] == "approval", card
    it.give(other)
    if late:
        monkeypatch.setattr(decision_preview, "_refuse_release", lambda *args: None)
        monkeypatch.setattr(lifecycle, "deletion_releases", lambda *args: None)
    respond(client, rid, "approval", card, approve=True)
    end = wait(client, rid, "done", "failed")
    told = end["events"][-1]
    assert (end["state"], told["reason"], told["tool"], told["place"]) == (
        "failed", own_page.REASON, act, it.place), told
    assert "다른 검사 1건의 사진 1장이 합격이 됩니다" in told["text"]
    assert it.now(other) == REVIEW
    # Nothing of the act was stored: it is still there to be done on its page.
    assert it.page().is_success and it.now(other) == PASS


@pytest.mark.parametrize("act", [*ACTS, "confirm_line"])
def test_an_act_that_lets_nothing_pass_keeps_its_card(session, monkeypatch, act):  # noqa: F811
    it = scene(session, monkeypatch, act)
    rid, card = propose(session, it.pid, "앞서 말한 내용을 처리하십시오.", it.step)
    assert card["type"] == "approval" and card["tool"] == act, card
    approve(session, rid, card)
    assert it.now(it.others[0]) == (None, "재검")


@OF_THE_LINE
@pytest.mark.parametrize("by", ["card", "page"])
def test_a_line_reject_that_is_taken_back_still_holds_the_picture(session, monkeypatch, by):  # noqa: F811
    """The line record waits for a person after the undo, and what waits holds the same picture elsewhere
    (``carried.line_word``). So this undo lets no other pass of the picture count, and keeps its card."""
    it = scene(session, monkeypatch, "confirm_line")
    other, = it.others
    it.give(other)
    assert it.now(other) == REVIEW
    if by == "card":
        rid, card = propose(session, it.pid, "앞서 말한 내용을 처리하십시오.", it.step)
        approve(session, rid, card)
    else:
        it.page().raise_for_status()
    row = next(row for row in session[1].get(it.base + "/decisions").json()["items"] if row["decisionId"] == "a" * 32)
    assert (row["humanVerdict"], row["verdict"], it.now(other)) == (None, "재검", REVIEW)


@OF_THE_LINE
@pytest.mark.parametrize("late", [False, True], ids=["before the card", "while it is stored"])
def test_a_line_reject_that_kept_the_model_back_has_no_card(session, monkeypatch, late):  # noqa: F811
    """What the question finds for a line record, a miss that was the model's only one for example, ends the same way."""
    _, client = session
    it = scene(session, monkeypatch, "confirm_line")
    found = dict(photos=3, inspections=2, here=0, lines=4, total=7)
    asked = []

    def released(project, db, act, **about):
        asked.append(about)
        return found

    if late:
        rid, card = propose(session, it.pid, "앞서 말한 내용을 처리하십시오.", it.step)
        monkeypatch.setattr(decision_preview, "_refuse_release", lambda *args: None)
        monkeypatch.setattr(pass_releases, "released", released)
        respond(client, rid, "approval", card, approve=True)
        sentence = wait(client, rid, "failed")["events"][-1]["text"]
    else:
        monkeypatch.setattr(pass_releases, "released", released)
        sentence = no_card(session, it.pid, "앞서 말한 내용을 처리하십시오.", it.step, **it.place)
    assert "다른 검사 2건의 사진 3장, 라인 기록 4건이 합격이 됩니다" in sentence and "라인 재검 화면" in sentence
    assert asked and all(about == dict(own=["a" * 32]) for about in asked)
    row = next(row for row in client.get(it.base + "/decisions").json()["items"] if row["decisionId"] == "a" * 32)
    assert (row["humanVerdict"], row["verdict"]) == ("NG", "불합격")


ENDS = dict(ledger_agrees={record_recovery.BEHIND}, inspection_there={record_recovery.UNAVAILABLE},
            model_files={model_binding.UNCONFIRMED}, being_written={line_inference.STOP_UNCONFIRMED}, change_watch=set(drift_watch.UNWATCHED),
            field_evidence={field_evidence.CHECK_RUNNING})


def test_every_condition_says_whether_its_stop_ends_by_itself():
    """R307. A new condition without the word fails here: whoever adds it says whether a card may rest on it."""
    said = {condition.name: condition.ends for condition in pass_stops.CONDITIONS}
    assert None not in said.values(), said
    assert {name: set(ends) for name, ends in said.items() if ends} == ENDS
    assert pass_stops.ENDING == {pass_stops.UNREADABLE}.union(*ENDS.values())
    # An action that nobody can read, and a pass held after a restore, wait for a person. A file that cannot be read for a
    # moment says ``UNREADABLE``, like every other question.
    assert not {pass_stops.UNMATCHED, restored_passes.HELD} & pass_stops.ENDING


def ends_by_itself(patch, kind):
    if kind == "settings":
        patch.setattr(pass_stops, "settings_read", lambda project: False)
    elif kind == "raises":
        def busy(*args, **more):
            raise OSError("busy")
        patch.setattr(carried, "follows", busy)
    else:
        patch.setattr(carried, "follows", lambda *args, **more: kind)


@pytest.mark.parametrize("act", ACTS)
@pytest.mark.parametrize("kind", [record_recovery.BEHIND, record_recovery.UNAVAILABLE, field_evidence.CHECK_RUNNING, "settings", "raises"])
@pytest.mark.parametrize("late", [False, True], ids=["before the card", "while it is stored"])
def test_no_card_rests_on_a_stop_that_ends_by_itself(session, monkeypatch, act, kind, late):  # noqa: F811
    """Beside the reject something that is over in a moment holds the other photo's pass. The act would leave only that:
    nobody can say now that nothing becomes a pass by it, so nothing of it is stored through the assistant."""
    _, client = session
    it = scene(session, monkeypatch, act)
    other, = it.others
    if late:
        rid, card = propose(session, it.pid, "앞서 말한 내용을 처리하십시오.", it.step)
        assert card["type"] == "approval", card
    it.give(other)
    assert it.now(other) == REVIEW
    with monkeypatch.context() as busy:
        if late:
            busy.setattr(decision_preview, "_refuse_release", lambda *args: None)
            busy.setattr(lifecycle, "deletion_releases", lambda *args: None)
        ends_by_itself(busy, kind)
        if late:
            respond(client, rid, "approval", card, approve=True)
            end = wait(client, rid, "done", "failed")
            assert end["state"] == "failed", end["events"][-1]
        else:
            rid, end = propose(session, it.pid, "앞서 말한 내용을 처리하십시오.", it.step)
            assert end["type"] == "error", end
    # Once it is over, the reject still holds the other photo, and the act is there to be done on its page.
    assert it.now(other) == REVIEW
    assert it.page().is_success and it.now(other) == PASS


@pytest.mark.parametrize("act", ACTS)
def test_the_sentence_says_that_nobody_can_say_it_now(session, monkeypatch, act):  # noqa: F811
    it = scene(session, monkeypatch, act)
    it.give(it.others[0])
    ends_by_itself(monkeypatch, record_recovery.BEHIND)
    sentence = no_card(session, it.pid, "앞서 말한 내용을 처리하십시오.", it.step, **it.place)
    assert "합격이 되는지 확인할 수 없습니다" in sentence and "직접 처리하십시오" in sentence


@pytest.mark.parametrize("act", [*ACTS, "confirm_line"])
@pytest.mark.parametrize("late", [False, True], ids=["before the card", "while it is stored"])
def test_a_large_ledger_is_not_asked(session, monkeypatch, act, late):  # noqa: F811
    """The question reads every record that says pass under the locks that the inspections wait for. Above the bound no
    record is read for it, no card is made and no approved act is stored. The page goes on as before."""
    _, client = session
    it = scene(session, monkeypatch, act)
    words = "앞서 말한 내용을 처리하십시오."
    if late:
        rid, card = propose(session, it.pid, words, it.step)
        assert card["type"] == "approval", card

    read = pass_releases._asked

    def asked(*args, **more):
        assert late and pass_releases.only_asked(), "the records were read"   # the last look came before they were many
        return read(*args, **more)

    with monkeypatch.context() as large:
        large.setattr(pass_releases, "_asked", asked)
        if late:   # the records came after the last look at the subject of the card
            large.setattr(pass_releases, "many", lambda project: pass_releases.asked() and not pass_releases.only_asked())
            respond(client, rid, "approval", card, approve=True)
            end = wait(client, rid, "done", "failed")
            told = end["events"][-1]
            assert (end["state"], told["reason"], told["place"]) == ("failed", own_page.REASON, it.place), told
            sentence = told["text"]
        else:
            large.setattr(pass_releases, "BOUND", 0)
            sentence = no_card(session, it.pid, words, it.step, **it.place)
        assert "확인할 판정 기록이 많아" in sentence and "직접 처리하십시오" in sentence
    if it.others and act != "confirm_line":
        it.give(it.others[0])
        assert it.now(it.others[0]) == REVIEW   # the reject still holds it: nothing of the act was stored
    monkeypatch.setattr(pass_releases, "BOUND", 0)
    assert it.page().is_success


def test_records_that_came_since_the_route_asked_are_counted_under_its_lock(session, monkeypatch):  # noqa: F811
    it = scene(session, monkeypatch, "delete_inspection")
    with decision_records.connection(store.v2_dir(it.project)) as db:
        number = db.execute("select count(*) from mes.decisions").fetchone()[0]
        act = lambda: None  # noqa: E731
        monkeypatch.setattr(pass_releases, "BOUND", number)
        assert not pass_releases.many(it.project) and pass_releases.released(it.project, db, act)["total"] == 0
        db.rollback()
        monkeypatch.setattr(pass_releases, "BOUND", number - 1)
        assert pass_releases.many(it.project)
        with pytest.raises(store.ApiV2Error) as refused:
            pass_releases.released(it.project, db, act)
    assert (refused.value.status, refused.value.code) == (409, pass_releases.MANY)


def test_an_act_that_concerns_too_many_records_has_no_card(session, monkeypatch):  # noqa: F811
    """The ledger is small enough to be read, and more of its passes would have to be judged than the locks allow."""
    it = scene(session, monkeypatch, "delete_inspection", runs=2)
    for path in it.others:
        it.give(path)
    monkeypatch.setattr(pass_releases, "JUDGED", 2)
    assert lifecycle.deletion_releases(it.project, it.step[1]["jid"], store.metadata(it.project)[0])["total"] == 2
    monkeypatch.setattr(pass_releases, "JUDGED", 1)
    sentence = no_card(session, it.pid, "앞서 말한 내용을 처리하십시오.", it.step, **it.place)
    assert "확인할 판정 기록이 많아" in sentence


def test_a_stop_that_lasts_is_named_before_one_that_ends(session, monkeypatch):  # noqa: F811
    """A second reject of the same picture goes on holding the other pass, whether the ledger is behind or not."""
    it = scene(session, monkeypatch, "undo_inspection", runs=2)
    other, rejecting = it.others
    summary = terminal(session[1], rejecting)
    decide(session[1], rejecting, summary, 1, "NG", 0).raise_for_status()
    it.give(other)   # after both rejects: one that comes later makes the stored pass itself a re-check
    ends_by_itself(monkeypatch, record_recovery.BEHIND)
    state, ident = store.metadata(it.project)[0], f"{it.step[1]['jid']}-1"
    with decision_records.connection(store.v2_dir(it.project)) as db:
        found = pass_releases.released(
            it.project, db, lambda: db.execute("delete from mes.photo_decisions where run=?", (it.step[1]["jid"],)), own=[ident])
        record = json.loads(db.execute("select body from mes.decisions where id=?", (run_id(other) + "-1",)).fetchone()[0])
        codes = [pass_stops.Stops(it.project, state, db, lasting=lasting).reason(record) for lasting in (False, True)]
    assert found["total"] == 0 and codes == [record_recovery.BEHIND, verdicts.CONFLICT]


@OF_THE_LINE
def test_a_card_for_a_claimed_line_record_leaves_the_claim(session, monkeypatch):  # noqa: F811
    """The question tries the act one to three times and takes it back. What ends the claim of the record is written through
    a connection of its own, which nothing would take back, so it comes after the question (``line_inference._claim_ends``)."""
    _, client = session
    it = scene(session, monkeypatch, "confirm_line")
    item = "line/" + "a" * 32
    # A record with a verdict is no longer in the list, so nobody takes it anew. A claim of before may still be there.
    with store.transaction(it.project) as state:
        state.setdefault("reviewClaims", {})[item] = dict(owner="admin", at=review_claims.utc_now().isoformat())
    claim = lambda: store.read_state(it.project).get("reviewClaims", {}).get(item)  # noqa: E731
    held = claim()
    assert held and held["owner"]
    rid, card = propose(session, it.pid, "앞서 말한 내용을 처리하십시오.", it.step)
    assert card["type"] == "approval" and claim() == held, card
    approve(session, rid, card)


def test_archiving_takes_no_reject_away(session, monkeypatch):  # noqa: F811
    """Only a deletion does (``inspection.deleted_run_ids``)."""
    it = scene(session, monkeypatch, "undo_inspection")
    it.give(it.others[0])
    rid, card = propose(session, it.pid, "검사를 보관하십시오.", (
        "archive_inspection", dict(project_id=it.pid, jid=it.step[1]["jid"])))
    approve(session, rid, card)
    assert it.now(it.others[0]) == REVIEW


@pytest.mark.parametrize("act", ACTS)
@pytest.mark.parametrize("percent", [0, 100])
def test_a_pass_released_on_the_page_waits_like_one_given_directly(session, monkeypatch, act, percent):  # noqa: F811
    """The act on its own page is stored whatever it lets pass. With the two-person check on, what it releases is no pass
    until a second person agreed, exactly as a pass given at that moment."""
    app, client = session
    it = scene(session, monkeypatch, act)
    member = next(user["id"] for user in app.state.accounts.users() if user["username"] == "member")
    client.put(it.base + "/access/assignment", json=dict(userId=member, role="inspector")).raise_for_status()
    client.put(it.base + "/review/settings", json=dict(secondCheckPercent=percent)).raise_for_status()
    other, = it.others
    it.give(other)
    assert it.now(other)[1] == "재검"
    answer = it.page()
    assert answer.is_success, answer.text
    # The same person passes another picture that nobody rejected.
    sent = client.post(it.base + f"/models/{'job_bcad1234' if act == 'review_region' else 'model'}/inspections/upload",
                       files=[("files", ("other.png", stand.png(dot=9), "image/png"))])
    direct = f"{it.base}/inspections/{sent.json()['id']}"
    decide(client, direct, terminal(client, direct), 1, "OK", 0, visibleMs=900).raise_for_status()

    def shown(path):
        row = photo(client, path)
        return it.now(path), row.get("secondCheck"), row.get("reasonCode")

    assert shown(other) == shown(direct)
    assert it.now(other)[1] == ("합격" if percent == 0 else "재검")
    if percent:
        assert shown(other)[1] == "pending"
        client.headers.update(login(client, "member"))
        for path in (other, direct):
            summary = client.get(path).json()
            row = photo(client, path)
            decide(client, path, summary, 1, "OK", row["decisionRevision"], visibleMs=900).raise_for_status()
        client.headers.update(login(client, "admin"))
        assert it.now(other)[1] == it.now(direct)[1] == "합격"


def test_the_same_inspection_and_every_kind_of_record_is_counted(session, monkeypatch):  # noqa: F811
    """Two photos of the acted-on inspection show the rejected picture too, and one record of an earlier version does not
    name its picture in the ledger."""
    app, client = session
    pid, base, project = goodbad(app.state.core, client, "같은 검사의 사진")
    stand_in(monkeypatch, held_pass)

    def send(count):
        sent = client.post(base + "/models/model/inspections/upload", files=[
            ("files", (f"part-{n}.png", stand.png(dot=0), "image/png")) for n in range(count)])
        path = f"{base}/inspections/{sent.json()['id']}"
        return path, terminal(client, path)

    first, summary = send(3)
    decide(client, first, summary, 1, "NG", 0).raise_for_status()
    other, seen = send(1)
    for path, state, number in ((first, summary, 2), (first, summary, 3), (other, seen, 1)):
        answer = decide(client, path, state, number, "OK", photo(client, path, number)["decisionRevision"],
                        override=True, visibleMs=900)
        assert answer.is_success, answer.text
    with decision_records.connection(store.v2_dir(project)) as db:
        db.execute("update mes.decisions set body=json_remove(body,'$.pixels') where id=?", (run_id(other) + "-1",))
    sentence = no_card(session, pid, "판정을 되돌리십시오.", ("undo_inspection", dict(
        project_id=pid, jid=run_id(first), pid=1, revision=1, policyRevision=summary["policyRevision"])),
        screen="photo", run=run_id(first), photo=1)
    assert "다른 검사 1건의 사진 1장, 같은 검사의 사진 2장이 합격이 됩니다" in sentence


def test_the_passes_that_a_damaged_file_holds_are_asked_when_its_inspection_is_deleted(session, monkeypatch):  # noqa: F811
    """The file of an inspection was put back from an older copy, so none of its passes is one (``record_behind``). Until
    the server has compared the two, the record still says pass, and the deletion would leave it so: it is asked for. The
    first reader of the ledger has them compared. The record itself says re-check then, and stays so without the file."""
    app, client = session
    pid, base, project = goodbad(app.state.core, client, "손상된 검사 파일")
    stand_in(monkeypatch, held_pass)
    path = upload(client, base, ["part.png"], "model")
    summary, file = terminal(client, path), inspection.home(project) / run_id(path) / "run.sqlite"
    older = _copy(file)
    decide(client, path, summary, 1, "OK", 0, visibleMs=900).raise_for_status()
    client.post(path + "/archive", json={}).raise_for_status()
    releases = lambda: lifecycle.deletion_releases(project, run_id(path), store.metadata(project)[0])
    verdict = lambda: ledger(client, base)[run_id(path) + "-1"]["verdict"]
    # An inspection in good order releases nothing: what passed goes on passing.
    assert verdict() == "합격" and releases()["total"] == 0
    _put_back(older, file)
    assert releases() == dict(photos=0, inspections=0, here=1, lines=0, total=1)
    assert verdict() == "재검" and releases()["total"] == 0
    client.delete(path).raise_for_status()
    assert verdict() == "재검"


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("missed_now", [0, 1])
def test_what_was_found_in_the_field_is_asked_as_well(session, monkeypatch, missed_now):  # noqa: F811
    """A miss confirmed by a person keeps back every automatic pass of the model, whatever the picture. An act that takes
    the miss away releases them all; one that leaves another miss releases none."""
    app, client = session
    pid, base, project = goodbad(app.state.core, client, "현장 근거")
    stand._STORED_EVALUATION_PASSES["on"] = True
    stand_in(monkeypatch, model_pass)
    run = upload(client, base, ["a.png", "b.png"])
    terminal(client, run)
    rule = field_evidence.configuration("model", dict(
        independentDefects=12, independentMisses=0, missRateUpper95=None, threshold=.8, reason=None), {})
    key = rule["key"]
    monkeypatch.setattr(field_evidence, "permission", lambda config, field, **_: dict(
        reviewAllNormal=field["missed"] > 0, reason="miss_bound_exceeded"))
    monkeypatch.setattr(field_evidence, "current_controls", lambda config, state, **_: dict(config))
    evidence = dict(field_evidence.empty(), missed=2)
    with decision_records.connection(store.v2_dir(project)) as db:
        db.execute("""update mes.decisions set body=json_set(body,'$.fieldAssignment',json(?))""", (json.dumps(dict(
            key=key, config=rule, stream="held", bundle="a", group=None, excluded=False, wouldPass=True)),))
        db.execute("insert or replace into mes.field_summary values(?,?)", (key, json.dumps(evidence)))
    state = store.metadata(project)[0]
    with decision_records.connection(store.v2_dir(project)) as db:
        records = [json.loads(body) for body, in db.execute("select body from mes.decisions")]
        assert [pass_stops.Stops(project, state, db).reason(record) for record in records] == ["miss_bound_exceeded"] * 2

        def act():
            db.execute("update mes.field_summary set body=? where key=?", (json.dumps(dict(evidence, missed=missed_now)), key))

        found = pass_releases.released(project, db, act)
        assert (found["photos"], found["inspections"], found["total"]) == ((0, 0, 0) if missed_now else (2, 1, 2))
        assert json.loads(db.execute("select body from mes.field_summary where key=?", (key,)).fetchone()[0])["missed"] == 2
        db.rollback()


def test_a_question_writes_nothing_and_leaves_the_page_as_it_is(session, monkeypatch):  # noqa: F811
    """A page can ask the same question for its own confirmation."""
    it = scene(session, monkeypatch, "delete_inspection")
    it.give(it.others[0])
    state = store.metadata(it.project)[0]
    jid = it.step[1]["jid"]

    def content():
        with decision_records.connection(store.v2_dir(it.project)) as db:
            tables = [name for name, in db.execute("select name from mes.sqlite_master where type='table' order by name")]
            return {name: db.execute(f'select * from mes."{name}"').fetchall() for name in tables}

    # The delivery loop records which settings it compared even without a webhook. Wait for that
    # commit after the last decision, then compare every table, including the notice tables.
    from backend.api.v2 import notice_follow
    from backend.tests.test_crosscheck_paths import until

    def compared():
        directory = store.v2_dir(it.project)
        with decision_records.connection(directory) as db:
            row = db.execute("select mark from mes.notice_place where id=1").fetchone()
            return row and row[0] == notice_follow.settings_mark(directory, db)

    assert carried.idle(30)
    until(compared)
    before = content()
    found = lifecycle.deletion_releases(it.project, jid, state)
    assert found == dict(photos=1, inspections=1, here=0, lines=0, total=1)
    assert pass_releases.told(found) == "다른 검사 1건의 사진 1장"
    assert content() == before and not pass_releases.asked()
    with pytest.raises(Exception, match="not authorized"), pass_releases.trial(it.project) as db:
        db.commit()


# ---------------------------------------------------------------- the tools that change photos, not opinions

@pytest.mark.parametrize("tool", ["patch_photo", "bulk_move", "delete_photo", "exclude_photos"])
def test_no_change_of_a_photo_changes_what_a_stored_evaluation_counted(session, two_photos, tool):  # noqa: F811
    """The stored evaluation holds the model's passes for a missed defect. Its photo can get another label or go away:
    what the model missed stays counted as it was evaluated."""
    app, client = session
    pid, ids = two_photos
    base, photo_id = f"{API}/{pid}", ids[-1]
    project = missed(session, pid, ids)
    folder = Path(project["models_dir"]) / "job_abcd1234"
    folder.mkdir(parents=True)
    (folder / "weights.bin").write_bytes(b"stand-in")
    (folder / "model_meta.json").write_text(json.dumps(dict(classes=["OK", "NG"])), encoding="utf-8")
    with store.transaction(project) as state:
        store.add_job(state, "job_abcd1234", "training", last_state="done")
        state["jobs"]["job_abcd1234"]["frozenResults"] = dict(
            split="val", readUpright=True, confusion=dict(labels=["OK", "NG"], cells=[[5, 0], [1, 40]]),
            mistakes=[dict(photo=dict(id=photo_id), prediction="OK", truth="NG")])
    with_measured_files(project, "job_abcd1234")

    def facts():
        found = designation.stored_pass_facts(project, store.metadata(project)[0], "job_abcd1234")
        return found["missed"], found["defects"]

    assert facts() == (1, 41)
    revision = store.read_state(project)["photos"][photo_id].get("revision", 0)

    def patch(label):
        return client.patch(f"{base}/photos/{photo_id}", json=dict(label=label, revision=revision, reason="다시 확인했습니다."))

    def move(label):
        return client.post(f"{base}/photos/move", json=dict(
            ids=[photo_id], label=label, revisions={photo_id: revision}, reason="다시 확인했습니다."))

    if tool in ("patch_photo", "bulk_move"):
        # One person alone does not make a missed defect good. Another label of a defect is given at once.
        refused = (patch if tool == "patch_photo" else move)("OK")
        assert (refused.status_code, refused.json()["code"]) == (409, "label_confirmation_required"), refused.text
        assert facts() == (1, 41)
        client.post(f"{base}/labels", json=dict(name="긁힘")).raise_for_status()
    {
        "patch_photo": lambda: patch("긁힘"),
        "bulk_move": lambda: move("긁힘"),
        "delete_photo": lambda: client.delete(f"{base}/photos/{photo_id}"),
        "exclude_photos": lambda: client.post(f"{base}/photos/exclude", json=dict(ids=[photo_id])),
    }[tool]().raise_for_status()
    assert facts() == (1, 41)
