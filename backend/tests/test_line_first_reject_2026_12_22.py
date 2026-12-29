"""A line record whose FIRST ANSWER is 불합격 is 불합격 at every exit for ever (ruling of 2026-12-22). What people do with it
changes opinions and evidence only; the part is inspected again with a new request.

The rule is in the derivation (``verdicts.line`` rule 9, ``carried.line_word``)."""
from __future__ import annotations

import json

import pytest

from backend.api.v2 import carried, decision_records, field_evidence, store
from backend.tests.test_api_v2 import png
from backend.tests.test_crosscheck_verdict import decide, stand_in, terminal, upload
from backend.tests.test_crosscheck_verdict_second_2026_12_19 import (  # noqa: F401
    _restart, check, line, reviewers,
)
from backend.tests.test_line_answers_2026_12_22 import outputs, sender, vote  # noqa: F401  (fixture)
from backend.tests.test_line_prerequisites_2026_12_22 import (  # noqa: F401
    infer as send_photo, line_key, own_pass, recorded,
)
from backend.tests.test_team_server import team  # noqa: F401  (fixture)

pytestmark = pytest.mark.usefixtures("opened_release")

@pytest.mark.usefixtures("line_passes")
@pytest.mark.parametrize("restart", [False, True], ids=["running", "restarted"])
@pytest.mark.parametrize("capture", [None, "unproven"], ids=["plain", "capture"])
@pytest.mark.parametrize("start", ["model", "person"])
@pytest.mark.parametrize("acts", [
    pytest.param(["OK"], id="one pass"),
    pytest.param(["OK", "other OK"], id="two passes"),
    pytest.param(["other NG", "OK", "settled OK"], id="settled as good"),
    pytest.param(["NG", None], id="reject undone"),
])
def test_a_first_answer_of_reject_is_repeated_whatever_people_do_later(request, reviewers, monkeypatch, acts, start,  # noqa: F811
                                                                       capture, restart):
    api, other, base, project = reviewers
    if start == "person":
        run = upload(api, base, ["part.png"])
        done = decide(other, run, terminal(api, run), 1, "NG", 0)  # the same picture, in an inspection
        assert done.status_code == 200, done.text
        key, data = line_key(api, base, "라인"), png(dot=0)

        def infer(name, *, data, **params):
            return send_photo(api, base, key, data, request=name, **params)
    else:
        infer = request.getfixturevalue("sender")[3]
        stand_in(monkeypatch, lambda _: dict(prediction="NG", confidence=.99, verdict="NG"))
        monkeypatch.setattr(field_evidence, "reject_sampled", lambda *_: False)
        data = png(dot=5)
    more = {"capture": capture} if capture else {}
    first = infer("part", data=data, **more).raise_for_status().json()
    assert first["verdict"] == "불합격", first["reasons"]
    assert bool(recorded(project, first).get("carriedDecision")) == (start == "person"), first
    if start == "person":
        # This project keeps no field evidence, so its rejects have no photo to decide on; with the photo people can act.
        with decision_records.connection(store.v2_dir(project)) as db:
            item = recorded(project, first)
            carried.keep_line_photo(db, item, data)
            db.execute("update mes.decisions set body=? where id=?",
                       (json.dumps(dict(item, fieldImageAvailable=True)), item["decisionId"]))
    if "other OK" in acts:
        api.put(base + "/review/settings", json={"secondCheckPercent": 100}).raise_for_status()
    url = f"{base}/line-decisions/{first['decisionId']}"
    for revision, act in enumerate(acts):
        if act == "settled OK":
            done = api.put(url + "/settlement", json=dict(revision=revision, verdict="OK", reason="부품을 다시 확인했습니다."))
        else:
            who = other if act and act.startswith("other") else api
            verdict = act and act.split()[-1]
            done = vote(who, base, first, verdict, revision)
        assert done.status_code == 200, (act, done.text[:300])
    if restart:
        _restart(project)
    again = infer("part", data=data, **more).raise_for_status().json()
    shown = (again["verdict"], again["reasons"], recorded(project, first)["verdict"], *outputs(api, base, first["decisionId"]))
    check(shown == ("불합격", first["reasons"], "불합격", "불합격", "불합격"), shown)
    check((again.get("changedAfterFirstReply") or {}).get("firstVerdict", again["verdict"]) == again["verdict"], again)


def rewritten(project, first, *, key=None, **values):
    """The record as an earlier version left it: ``None`` removes a value. ``key`` also rewrites the copy kept with the request."""
    def changed(item, news):
        item = dict(item, **news)
        return json.dumps({name: value for name, value in item.items() if value is not None or name not in news})
    with decision_records.connection(store.v2_dir(project)) as db:
        db.execute("update mes.decisions set body=? where id=?", (changed(recorded(project, first), values), first["decisionId"]))
        if key is not None:
            copy, = db.execute("select decision from mes.line_requests where key like '%part'").fetchone()
            db.execute("update mes.line_requests set decision=? where key like '%part'", (changed(json.loads(copy), key),))


def side_by_side(api, base, project, first, again):
    """The answer of the resend, the stored record, the listing and the CSV."""
    return (again["verdict"], recorded(project, first)["verdict"], *outputs(api, base, first["decisionId"]))


def test_a_resend_derives_a_stored_recheck_as_well(sender):  # noqa: F811
    """A person rejected the part, and the stored verdict is an old 재검: every exit says what the history says."""
    api, base, project, infer, undelivered = sender
    first = infer("part").raise_for_status().json()
    undelivered("part", first["decisionId"]).raise_for_status()
    api.put(f"{base}/line-decisions/{first['decisionId']}/confirmation",
            json=dict(revision=0, verdict="NG", visibleMs=800)).raise_for_status()
    rewritten(project, first, verdict="재검", reasons=["low_confidence"], humanVerdict=None)
    again = infer("part").raise_for_status().json()
    check(side_by_side(api, base, project, first, again) == ("불합격",) * 4, side_by_side(api, base, project, first, again))
    check(again["reasons"] == ["operator_decision"], again["reasons"])


def rejected(sender, monkeypatch, acts):  # noqa: F811
    api, base, project, infer, _ = sender
    stand_in(monkeypatch, lambda _: dict(prediction="NG", confidence=.99, verdict="NG"))
    monkeypatch.setattr(field_evidence, "reject_sampled", lambda *_: False)  # a share of the rejects is drawn for a person
    first = infer("part").raise_for_status().json()
    assert first["verdict"] == "불합격", first["reasons"]
    for revision, verdict in enumerate(acts):
        vote(api, base, first, verdict, revision).raise_for_status()
    return api, base, project, infer, first


def test_a_good_on_a_rejected_part_is_stored_and_answered_as_an_opinion(sender, reviewers, monkeypatch):  # noqa: F811
    """No decision, no second person to wait for, and the person is told why the verdict stays."""
    reviewers[0].put(reviewers[2] + "/review/settings", json={"secondCheckPercent": 100}).raise_for_status()
    api, base, project, infer, first = rejected(sender, monkeypatch, [])
    told = vote(api, base, first, "OK").raise_for_status().json()
    check((told["verdict"], told["reasons"]) == ("불합격", first["reasons"]), told["reasons"])
    said = told["reasonDetails"][-1]["message"]
    check("사람 의견: 양품 (" in said and "라인에 불합격으로 답한 부품이므로 판정은 불합격입니다." in said, told["reasonDetails"])
    record = recorded(project, first)
    entry, = record["overrideHistory"]
    check((entry["event"], entry["decision"], entry["opinion"], entry.get("secondCheck")) == ("disagreement", None, "OK", None), entry)
    check(entry["act"] == dict(kind="disagree", verdict="NG", via="decide"), entry["act"])
    check(record["humanVerdict"] is None and not record.get("lineSecondCheck"), record["humanVerdict"])
    again = infer("part").raise_for_status().json()
    check("사람" not in json.dumps(again["reasonDetails"], ensure_ascii=False), "the line is told what a person said")


def test_a_reject_confirmed_and_withdrawn_that_is_stored_as_the_old_recheck_is_a_reject(sender, monkeypatch):  # noqa: F811
    api, base, project, infer, first = rejected(sender, monkeypatch, ["NG", None])
    rewritten(project, first, verdict="재검", reasons=["low_confidence"], humanVerdict=None)
    again = infer("part").raise_for_status().json()
    check(side_by_side(api, base, project, first, again) == ("불합격",) * 4, side_by_side(api, base, project, first, again))


def lost_first_answer(sender, monkeypatch, **key):  # noqa: F811
    """A record from before the first answer was kept: a person passed it, and the ledger does not say what the line heard."""
    api, base, project, infer, first = rejected(sender, monkeypatch, ["OK"])
    rewritten(project, first, key=key, initialVerdict=None, initialReasons=None, verdict="합격", humanVerdict="OK",
              reasons=["operator_decision"], overrideHistory=[dict(
                  actor="admin", at="2026-01-01T00:00:00+00:00", revision=1, decision="OK", previous=None,
                  act=dict(kind="decide", verdict="OK", pending=False))])  # that version stored a good as a decision
    return api, base, project, infer, first


def test_the_first_answer_kept_with_the_request_key_is_put_back_into_its_record(sender, monkeypatch):  # noqa: F811
    """Without it, taking the person's pass back would leave a pass that nobody and no model ever gave."""
    api, base, project, infer, first = lost_first_answer(sender, monkeypatch)
    infer("part").raise_for_status()
    check(recorded(project, first).get("initialVerdict") == "불합격", recorded(project, first).get("initialVerdict"))
    api.put(f"{base}/line-decisions/{first['decisionId']}/confirmation", json=dict(revision=1, verdict=None)).raise_for_status()
    again = infer("part").raise_for_status().json()
    check(side_by_side(api, base, project, first, again) == ("불합격",) * 4, side_by_side(api, base, project, first, again))


def test_a_first_answer_known_only_to_the_request_key_stays_a_reject(sender, monkeypatch):  # noqa: F811
    api, base, project, infer, first = lost_first_answer(sender, monkeypatch)
    again = infer("part").raise_for_status().json()
    check(side_by_side(api, base, project, first, again) == ("불합격",) * 4, side_by_side(api, base, project, first, again))


@pytest.mark.usefixtures("line_passes")
def test_a_first_answer_that_nobody_knows_is_never_repeated_as_a_pass(sender, monkeypatch):  # noqa: F811
    api, base, project, infer, first = lost_first_answer(
        sender, monkeypatch, verdict="합격", reasons=["operator_decision"], humanVerdict="OK",
        overrideHistory=[dict(actor="admin", at="2026-01-01T00:00:00+00:00", revision=1, decision="OK", previous=None)])
    for _ in range(2):
        again = infer("part").raise_for_status().json()
        check((again["verdict"], again["reasons"]) == ("재검", ["stop_unconfirmed"]), (again["verdict"], again["reasons"]))
