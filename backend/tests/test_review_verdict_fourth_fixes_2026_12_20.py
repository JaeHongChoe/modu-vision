"""Fixes of the fourth verdict review (docs/rebuild/review-verdict-fourth-2026-12-19.md) beyond its own
reproductions: RV4-5 where the earlier version's data still names what the line pass repeated, what the
widened enumeration found (RV4-6), and X2 on the same evidence."""
from __future__ import annotations

import json

import pytest

from backend.api.v2 import carried, decision_records, inspection, store
from backend.tests.test_api_v2 import png, server  # noqa: F401  (fixture)
from backend.tests.test_carried_decisions import as_an_earlier_release_answered, photo, run_id
from backend.tests.test_crosscheck_verdict import stored_evaluation_pass  # noqa: F401  (autouse fixture)
from backend.tests.test_crosscheck_verdict import decide, goodbad, held_pass, passed, stand_in, terminal, upload
from backend.tests.test_review_verdict_fourth_2026_12_19 import restart, stored
from backend.tests.test_team_server import login, team  # noqa: F401  (fixture)

# The stops of a model's own pass and the pass path of the line are the subject; the product releases neither yet.
pytestmark = pytest.mark.usefixtures("line_passes", "opened_release")


def test_rv4_5_an_earlier_versions_confirmed_line_repeat_is_linked_again_from_its_first_answer(team, monkeypatch):  # noqa: F811
    app, api = team
    api.headers.update(login(api, "admin"))
    _, base, project = goodbad(app.state.core, api, "이전 판에서 확정한 이어받은 라인 합격의 연결")
    stand_in(monkeypatch, held_pass)
    run = upload(api, base, ["part.png"])
    summary = terminal(api, run)
    assert decide(api, run, summary, 1, "OK", 0).status_code == 200          # a person passes the picture
    key = api.post(base + "/inference-keys", json={"name": "검사 라인"}).json()["key"]
    with monkeypatch.context() as earlier:
        # C1 (round 6; adjusted by the worker): the line pass is answered as an earlier release answered it.
        as_an_earlier_release_answered(earlier)
        answer = api.post(base + "/models/operating/infer", files={"file": ("part.png", png(dot=0), "image/png")},
                          headers={"Authorization": "Bearer " + key, "Idempotency-Key": "part-0"}).json()
    assert answer["verdict"] == "합격" and answer["decisionSourceRun"] == run_id(run), answer
    identifier = answer["decisionId"]
    # As the earlier version left the record after one person confirmed the pass (RV4-5): no link to what it
    # repeated, no line_copies row. The first answer kept for the request key still names it.
    with decision_records.connection(store.v2_dir(project)) as db:
        body = stored(project, identifier)
        body["overrideHistory"] = [dict(actor="bob", at="2026-12-10T00:01:00+00:00", revision=1, decision="OK",
                                        previous=None)]
        for name in ("initialCarriedDecision", "legacyState", "lineSecondCheck"):
            body.pop(name, None)
        body.update(verdict="합격", reasons=["operator_decision"], humanVerdict="OK", carriedDecision=None,
                    decisionSourceRun=None, initialVerdict="합격", initialReasons=["operator_decision"])
        db.execute("update mes.decisions set body=? where id=?", (json.dumps(body), identifier))
        db.execute("delete from mes.line_copies where id=?", (identifier,))
        db.execute("delete from mes.line_words where id=?", (identifier,))
        db.execute("delete from mes.carry_index")
    restart(project)
    carried.ensure(project)   # the first start of this version
    record = stored(project, identifier)
    # C1 (round 6; adjusted by the worker): no pass is carried, and a confirmation of a repeat follows the repeat
    # (verdicts rule 5): the upgrade ends the record before it would link it again (before C1 it was linked again
    # and stayed a pass while its original stood).
    assert (record["verdict"], record["reasons"]) == ("재검", ["carried_pass_ended"]), {
        key: record.get(key) for key in ("verdict", "reasons", "humanVerdict", "sourceDecisionChanged",
                                         "initialReasons", "initialCarriedDecision", "carriedDecision")}
    # The original decision is rejected: the confirmed repeat is taken back with it.
    revision = photo(api, run)["decisionRevision"]
    assert decide(api, run, summary, 1, "NG", revision, override=True).status_code == 200
    carried.idle(30)
    record = stored(project, identifier)
    assert record["verdict"] != "합격", (record["verdict"], record["reasons"])
    resent = api.post(base + "/models/operating/infer", files={"file": ("part.png", png(dot=0), "image/png")},
                      headers={"Authorization": "Bearer " + key, "Idempotency-Key": "part-0"}).json()
    assert resent["verdict"] != "합격", resent


def test_a_person_decides_a_line_record_whose_earlier_history_cannot_be_read(team, monkeypatch):  # noqa: F811
    """X10, found by the enumeration (RV4-6): the record waits for a person, and that person's decision is
    taken and answered. The entry that cannot be read is shown as such and kept as it was."""
    from backend.tests.test_crosscheck_paths import line_pass
    from backend.tests.test_crosscheck_verdict import model_pass

    app, api = team
    api.headers.update(login(api, "admin"))
    _, base, project = goodbad(app.state.core, api, "읽을 수 없는 이전 이력의 라인 기록")
    stand_in(monkeypatch, model_pass)
    item = line_pass(project, monkeypatch, png(dot=3), "part-unreadable")
    assert item["verdict"] == "합격", item
    with decision_records.connection(store.v2_dir(project)) as db:
        body = stored(project, "line-pass")
        body["overrideHistory"] = [None]
        db.execute("update mes.decisions set body=? where id='line-pass'", (json.dumps(body),))
    restart(project, version=carried.VERSION - 1)
    carried.ensure(project)
    held = next(r for r in api.get(base + "/decisions", params=dict(limit=1000)).json()["items"] if r["decisionId"] == "line-pass")
    assert held["verdict"] == "재검" and held["overrideHistory"] == [{"event": "unreadable"}], held
    decided = api.put(base + "/line-decisions/line-pass/confirmation", json=dict(revision=1, verdict="NG"))
    assert decided.status_code == 200, decided.text
    assert decided.json()["verdict"] == "불합격" and decided.json()["overrideHistory"][0] == {"event": "unreadable"}, decided.text
    assert stored(project, "line-pass")["overrideHistory"][0] is None   # the record keeps the entry as it was


def test_a_second_person_disagrees_with_a_pass_an_undo_brought_back(team, monkeypatch):  # noqa: F811
    """RV4-7, found by the enumeration at depth four (RV4-6): the pass that stands again is offered to a second
    person, and that person's disagreement with it is taken (it names the decision it was shown)."""
    from backend.tests.test_verdict_enumeration import _people

    app, api = team
    api.headers.update(login(api, "admin"))
    _, base, project = goodbad(app.state.core, api, "되돌리기로 돌아온 합격에 대한 다른 의견")
    clients = _people(app, api, base, monkeypatch)
    stand_in(monkeypatch, held_pass)
    assert api.put(base + "/review/settings", json={"secondCheckPercent": 100}).is_success
    run = upload(api, base, ["part.png"])
    summary = terminal(api, run)
    assert decide(api, run, summary, 1, "OK", 0).status_code == 200
    assert decide(api, run, summary, 1, "NG", 1, override=True).status_code == 200
    undone = api.delete(f"{run}/photos/1/decision", params=dict(revision=2, policyRevision=summary["policyRevision"]))
    assert undone.status_code == 200, undone.text
    # C2 (round 6; adjusted by the worker): an undo never brings a pass back, so there is no pass for a second
    # person to disagree with (before C2 the pass stood again and was offered to one). The photo waits for a
    # person in the queue and is no pass.
    queue = clients["member"].get(base + "/review", params=dict(limit=500)).json()["items"]
    assert not [item for item in queue if item["kind"] == "second" and item.get("run") == run_id(run)], queue
    assert any(item.get("run") == run_id(run) for item in queue), queue
    shown = photo(api, run)
    assert shown["decision"] is None and shown["needsReview"] and passed(api, run) == 0, shown


def test_a_second_person_who_takes_a_disagreement_back_is_asked_again(team, monkeypatch):  # noqa: F811
    """Found by the enumeration at depth four: a second person disagrees with a pass and takes the disagreement
    back. The pass stands again with nobody's agreement, so it waits for a second person again: it is offered in
    the queue, shown as waiting and not counted as a pass, and a disagreement with it is taken once more."""
    from backend.tests.test_verdict_enumeration import _people

    app, api = team
    api.headers.update(login(api, "admin"))
    _, base, project = goodbad(app.state.core, api, "거둔 다른 의견")
    clients = _people(app, api, base, monkeypatch)
    stand_in(monkeypatch, held_pass)
    assert api.put(base + "/review/settings", json={"secondCheckPercent": 100}).is_success
    run = upload(api, base, ["part.png"])
    summary = terminal(api, run)
    assert decide(api, run, summary, 1, "OK", 0).status_code == 200

    def disagree():
        # An inspector is offered an ordinary re-check, and the ordinary answer is stored as the second opinion.
        items = [item for item in clients["member"].get(base + "/review", params=dict(limit=500)).json()["items"]
                 if item.get("run") == run_id(run)]
        assert [item["kind"] for item in items] == ["inspection"], items
        row = photo(clients["member"], run)
        # (No memo: a decision on an inspected photo takes none, ``shown.refuse_part``.)
        answer = decide(clients["member"], run, summary, 1, "NG", row["decisionRevision"])
        assert answer.status_code == 200, answer.text
        assert photo(api, run)["disputedOpinion"] == "NG"

    disagree()
    shown = photo(clients["member"], run)
    undone = clients["member"].delete(f"{run}/photos/1/decision", params=dict(
        revision=shown["decisionRevision"], policyRevision=summary["policyRevision"]))
    assert undone.status_code == 200, undone.text
    shown = photo(api, run)
    # C2 (round 6; adjusted by the worker): the undo of the disagreement does not bring the pass back (before C2
    # the pass stood again and waited for a second person). The photo waits for a person, is no pass and is
    # shown as a re-check in the second person's record list.
    assert shown["decision"] is None and shown["needsReview"], shown
    assert passed(api, run) == 0
    record = next(row for row in clients["member"].get(base + "/decisions").json()["items"]
                  if row["decisionId"] == f"{run_id(run)}-1")
    assert record["verdict"] == "재검", record


def test_x2_a_pass_an_undo_brings_back_is_held_while_a_reject_on_the_same_evidence_stands(server, monkeypatch):  # noqa: F811
    """X2 (pinned by the mutation pass): the same picture is inspected twice by the same model, so another
    person's reject in the second inspection is a reject on the same evidence (``carried.standing`` says
    ``carry`` of an NG). A pass that an undo brings back in the first is held all the same (verdicts rule 6,
    ``verdicts.against_pass``, the one test the line paths use as well)."""
    app, api = server
    _, base, project = goodbad(app, api, "같은 근거의 불합격과 되돌리기")
    stand_in(monkeypatch, held_pass)
    first = upload(api, base, ["part.png"])
    first_summary = terminal(api, first)
    second = upload(api, base, ["part.png"])
    second_summary = terminal(api, second)

    def as_person(name, run, summary, verdict):
        with monkeypatch.context() as acting:
            acting.setattr(inspection, "actor", lambda request: name)
            revision = photo(api, run)["decisionRevision"]
            if verdict is None:
                return api.delete(f"{run}/photos/1/decision",
                                  params=dict(revision=revision, policyRevision=summary["policyRevision"]))
            return decide(api, run, summary, 1, verdict, revision, override=True)

    assert as_person("bob", second, second_summary, "NG").status_code == 200
    assert as_person("alice", first, first_summary, "OK").status_code == 200
    assert as_person("alice", first, first_summary, "NG").status_code == 200
    undone = as_person("alice", first, first_summary, None)
    assert undone.status_code == 200, undone.text
    shown = photo(api, first)
    assert passed(api, first) == 0 and shown["needsReview"], shown   # bob's reject stands on the same picture
