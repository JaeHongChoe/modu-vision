"""What had to be decided where the assistant's cards met the joint tree.

- One damaged byte in the decision ledger ends no card: the text is set aside in every way the ledger is opened for a card.
- A reject through a card by somebody from whom first opinions are hidden is stored as what the card said, whether or not
  somebody passed the photo before them.
- A re-evaluation through a card, of a model whose folder is gone, stores no evaluation that names its files."""
import json
import shutil

import pytest

from backend.api.v2 import decision_records, inspection, model_binding, record_recovery, store
from backend.api.v2.decision_reasons import NEVER_OPENS
from backend.assistant import own_page
from backend.tests.assistant_every_tool import call_every
from backend.tests.photo_shown import look
from backend.tests.test_assistant_approval_door_2026_12_24 import approve, propose
from backend.tests.test_assistant_product_journeys import respond
from backend.tests.test_carried_decisions import photo, run_id
from backend.tests.test_crosscheck_review_guard_2026_12_20 import assign
from backend.tests.test_crosscheck_verdict import decide, goodbad, held_pass, stand_in, terminal, upload
from backend.tests.test_first_card_after_training_2026_12_24 import first_card
from backend.tests.test_team_assistant import session, wait  # noqa: F401
from backend.tests.test_team_server import login

pytest_plugins = ["backend.tests.test_team_server"]


@pytest.fixture
def inspected(session, monkeypatch):  # noqa: F811
    """One inspected photo that the model leaves to a person."""
    app, client = session
    pid, base, project = goodbad(app.state.core, client, "합류한 뒤의 카드")
    stand_in(monkeypatch, held_pass)
    run = upload(client, base, ["part.png"], "model")
    return session, client, pid, base, project, run, terminal(client, run)


def reject(pid, run, summary, revision):
    return "review_inspection", dict(project_id=pid, jid=run_id(run), pid=1, body=dict(
        decision="NG", revision=revision, policyRevision=summary["policyRevision"]))


@pytest.mark.parametrize("shape", ["as it is", "of an earlier version"])
def test_one_damaged_byte_ends_no_card(inspected, shape):
    session, client, pid, base, project, run, summary = inspected
    directory = store.v2_dir(project)
    with decision_records.connection(directory) as db:
        db.execute("insert into mes.decisions(id,body) values('damaged',cast(? as text))", (b'{"name": "\xff"}',))
        if shape != "as it is":   # the card then reads a private copy, brought to the shape of this version
            index, = db.execute("""select name from mes.sqlite_master where type='index' and tbl_name='decisions'
                                   and sql is not null limit 1""").fetchone()
            db.execute(f"drop index mes.{index}")
        db.commit()
    with decision_records.preview_connection(directory) as db:
        bodies = dict(db.execute("select id,body from mes.decisions"))
    assert record_recovery.readable(bodies["damaged"]) is None and record_recovery.readable(bodies[run_id(run) + "-1"])
    rid, card = propose(session, pid, "이 사진을 불합격으로 기록하십시오.", reject(pid, run, summary, 0))
    assert card["type"] == "approval", card
    approve(session, rid, card)
    assert photo(client, run)["decision"] == "NG"


@pytest.mark.parametrize("first", [None, "OK"])
def test_a_reject_by_a_hidden_reader_is_stored_as_its_card_said(inspected, first):
    """A pass has no card, whoever was first. A reject has the same card for every photo, and over a pass that waits it is
    the second person's opinion: the photo is a re-check and both opinions stay in the history."""
    session, client, pid, base, project, run, summary = inspected
    assign(session[0], client, base)
    client.put(base + "/review/settings", json=dict(secondCheckPercent=100)).raise_for_status()
    if first:
        look(client, run, 1)
        decide(client, run, summary, 1, first, 0, visibleMs=900).raise_for_status()
    client.headers.update(login(client, "member"))
    row = photo(client, run)
    look(client, run, 1)
    name, args = reject(pid, run, summary, row["decisionRevision"])
    rid, end = propose(session, pid, "합격으로 기록하십시오.", (name, dict(args, body=dict(args["body"], decision="OK"))))
    assert (end["type"], end["reason"]) == ("error", own_page.REASON), end
    rid, card = propose(session, pid, "불합격으로 기록하십시오.", (name, args))
    assert card["type"] == "approval", card
    view = card["target"]["review"]
    assert view["reviewIfPassWaits"] is True and view["outcome"] == dict(verdict="NG", secondCheck=None), view
    approve(session, rid, card)
    client.headers.update(login(client, "admin"))
    with decision_records.connection(store.v2_dir(project)) as db:
        record = json.loads(db.execute("select body from mes.decisions where id=?", (run_id(run) + "-1",)).fetchone()[0])
    assert record["verdict"] == ("재검" if first else "불합격")
    said = [entry.get("actor") for entry in record["overrideHistory"]]
    assert said == (["admin", "member"] if first else ["member"]), record["overrideHistory"]


@pytest.mark.parametrize("gone", ["before the card", "before the approval"])
def test_a_reevaluation_without_the_files_of_the_model_stores_nothing_that_names_them(session, gone):  # noqa: F811
    """The folder of the model was removed by hand. Nobody measured its files, so no evaluation says which they were."""
    client, pid, project, rid, card = first_card(session, "reevaluate")
    model = card["target"]["model_id"]
    folder = model_binding.folder(project, model)
    assert folder.is_dir()

    def stored():
        entry = store.job_entry(project, model)
        return entry.get("evaluations", []), (entry.get("evaluation") or {}).get(model_binding.EVALUATED)

    before = stored()
    if gone == "before the card":
        respond(client, rid, "approval", card, approve=False)
        wait(client, rid, "done", "failed")
        shutil.rmtree(folder)
        rid, last = propose(session, pid, "지금 이름표로 다시 평가하십시오.", ("reevaluate", dict(project_id=pid, model_id=model)))
    else:
        shutil.rmtree(folder)
        last = card
    if last["type"] == "approval":
        respond(client, rid, "approval", last, approve=True)
        assert wait(client, rid, "done", "failed")["state"] == "failed"
    assert stored() == before and not folder.exists()


@pytest.mark.parametrize("cause", sorted(NEVER_OPENS))
def test_the_assistant_says_why_a_model_never_passes(inspected, monkeypatch, cause):
    """S492. The photo page names the reason of the model. The assistant got only the code that says a pass comes later."""
    session, client, pid, base, project, _, _ = inspected
    held = dict(verdict="REVIEW", reason="pass_candidate_held", prediction="OK", confidence=.99, heldModelGood=True)
    stand_in(monkeypatch, lambda name: dict(held))
    monkeypatch.setattr(inspection, "run_policy", lambda *args: dict(reviewThreshold=.8, normalLabel="OK", noCutoffReason=cause))
    run = upload(client, base, ["held.png"], "model")
    terminal(client, run)
    row = photo(client, run)
    assert (row["reasonCode"], row["passHoldReason"]) == ("pass_candidate_held", cause), row
    calls = call_every(session, pid, [("inspection_results", dict(project_id=pid, jid=run_id(run))),
                                      ("search_decisions", dict(project_id=pid, q="held.png"))])
    seen, = calls["inspection_results"]["result"]["items"]
    told = next(item for item in calls["search_decisions"]["result"]["items"] if "passHoldReason" in item)
    assert seen["reasonCode"] == cause and told["reasons"] == [cause], (seen, told)
    for item in (seen, told):
        assert item["reasonMessage"] == NEVER_OPENS[cause] and "pass_candidate_held" not in json.dumps(item)


@pytest.mark.parametrize("tool", ["send_candidate", "freeze_holdout"])
def test_a_field_card_needs_the_revision_of_each_decision(session, monkeypatch, tool):  # noqa: F811
    """The team server refuses the request without it, so nobody is asked to approve one."""
    app, api = session
    pid, base, _ = goodbad(app.state.core, api, "현장 판정")
    stand_in(monkeypatch, held_pass)
    run = upload(api, base, ["field.png"])
    decide(api, run, terminal(api, run), 1, "NG", 0).raise_for_status()
    identifier = run_id(run) + "-1"
    body = dict(decisionId=identifier) if tool == "send_candidate" else dict(decisionIds=[identifier])
    refused = api.post(base + ("/field/candidates" if tool == "send_candidate" else "/field/holdout"), json=body)
    assert (refused.status_code, refused.json()["code"]) == (409, "revision_required"), refused.text
    ask = "요청한 현장 사진을 처리하십시오."
    _, event = propose(session, pid, ask, (tool, dict(project_id=pid, body=body)))
    assert event["type"] == "error" and "결정 기록을 다시 조회" in event["text"], event
    body.update(dict(decisionRevision=1) if tool == "send_candidate" else dict(decisionRevisions={identifier: 1}))
    _, event = propose(session, pid, ask, (tool, dict(project_id=pid, body=body)))
    assert event["type"] == "approval", event
    assert event["target"]["cardPhotos"] == [dict(id=identifier, name="field.png", label="불합격")]
