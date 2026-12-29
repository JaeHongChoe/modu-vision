"""Where the kept line photos and the rule on first opinions meet (rc-guard-1 joined with ft-lineorig-1): nobody who must
not know learns from an answer that a pass waits, and no photo of the line is read under the lock every answer takes."""
import pytest

from backend.api.v2 import line_inference, line_originals
from backend.tests.test_api_v2 import png, server  # noqa: F401  (fixture)
from backend.tests.test_crosscheck_lineorig_2026_12_22 import member_of
from backend.tests.test_crosscheck_verdict import decide, model_pass, stand_in, terminal, upload
from backend.tests.test_line_originals import fresh, line  # noqa: F401  (fixtures)
from backend.tests.test_open_totals_2026_12_23 import three  # noqa: F401  (fixture)
from backend.tests.test_team_server import team  # noqa: F401  (fixture)


def test_a_waiting_pass_is_sent_as_an_example_like_a_photo_nobody_decided(three):  # noqa: F811
    """The record is compared again under the lock, as it was read: compared as it is sent, without the first opinion, it
    would always be another one, and the refusal would tell that somebody decided."""
    api, base, run, by, first, _ = three
    first(1, "OK")
    by("member", "inspector")
    rows = {row["id"]: row for row in api.get(run + "/photos").raise_for_status().json()["items"]}
    said = []
    for pid in (1, 2):
        answer = api.post(base + "/field/candidates", json=dict(
            decisionId=f"{run.rsplit('/', 1)[1]}-{pid}", decisionRevision=rows[pid]["decisionRevision"], flagged=True))
        assert answer.status_code == 200 and "admin" not in answer.text, answer.text
        body = answer.json()
        entry, = body["provenance"]
        said.append((body["proposedLabel"], body["pendingReview"],
                     {key: value for key, value in entry.items() if key not in ("decisionId", "sentAt")}))
    assert said[0] == said[1] and said[0][0] == "REVIEW", said


def percent(api, base, value):
    api.put(base + "/review/settings", json=dict(secondCheckPercent=value)).raise_for_status()


def revision(api, run, pid):
    return next(row["decisionRevision"] for row in api.get(run + "/photos").raise_for_status().json()["items"] if row["id"] == pid)


def propose(api, base, run, pid, flagged=True):
    """The whole answer, without what differs between any two photos."""
    answer = api.post(base + "/field/candidates", json=dict(
        decisionId=f"{run.rsplit('/', 1)[1]}-{pid}", decisionRevision=revision(api, run, pid), flagged=flagged))
    assert answer.status_code == 200, answer.text
    body = answer.json()
    assert body.pop("photoId")
    for entry in body["provenance"]:
        assert entry.pop("decisionId") and entry.pop("sentAt")
    return body


@pytest.mark.parametrize("sender", ["admin", "member"])
def test_a_proposal_that_is_the_waiting_pass_reads_as_one_of_a_photo_nobody_decided(three, sender):  # noqa: F811
    """R273. The check is turned on after a person's pass was sent: that proposal is the opinion that waits now. Sent by
    the reader it is the one they send again, and a photo nobody decided has it once."""
    api, base, run, by, first, _ = three
    by("member", "inspector")
    by("admin")
    percent(api, base, 0)
    first(1, "OK")
    by(sender)
    known = propose(api, base, run, 1, flagged=False)["provenance"][0]
    assert (known["decision"], known["reviewer"], known["flagged"]) == ("OK", "admin", False)
    propose(api, base, run, 2)
    by("admin")
    percent(api, base, 100)
    by("member")
    waits, nobody = propose(api, base, run, 1), propose(api, base, run, 2)
    assert waits == nobody and len(waits["provenance"]) == (2 if sender == "admin" else 1), (waits, nobody)


def test_the_models_reject_that_a_waiting_pass_changed_is_told_by_no_proposal(three, monkeypatch):  # noqa: F811
    """The photo reads re-check. The older proposal reads, key by key, like the one this reader sends."""
    api, base, _, by, _, _ = three
    by("member", "inspector")
    by("admin")
    percent(api, base, 0)
    stand_in(monkeypatch, model_pass)
    run = upload(api, base, ["ng.png"])
    decide(api, run, terminal(api, run), 1, "OK", 0, override=True).raise_for_status()
    assert propose(api, base, run, 1, flagged=False)["provenance"][0]["modelDecision"] == "NG"
    percent(api, base, 100)
    by("member")
    older, own = propose(api, base, run, 1)["provenance"]
    assert dict(older, sentBy=None) == dict(own, sentBy=None) and own["decision"] == "REVIEW" and own["modelDecision"] is None


def test_what_a_pass_that_waits_changes_in_the_answer_for_a_photo_the_model_rejected(three, monkeypatch):  # noqa: F811
    """Sent by the second person while nobody decided it, and while one person's pass waits. The two differ in the current
    verdict, which every reader is told (the photo reads re-check now), and in nothing else."""
    api, base, _, by, _, _ = three
    by("member", "inspector")
    by("admin")
    percent(api, base, 0)   # while the check is on, a person looks at the model's own rejects as well (below)
    stand_in(monkeypatch, model_pass)
    run = upload(api, base, ["ng.png", "ng2.png"])
    terminal(api, run)
    percent(api, base, 100)
    summary = terminal(api, run)
    by("member")
    nobody = propose(api, base, run, 2)
    by("admin")
    decide(api, run, summary, 1, "OK", 0, override=True).raise_for_status()
    by("member")
    waits = propose(api, base, run, 1)
    (alone,), (entry,) = nobody.pop("provenance"), waits.pop("provenance")
    differs = {key: (alone[key], entry[key]) for key in alone if alone[key] != entry[key]}
    assert differs == dict(decision=("NG", "REVIEW"), modelDecision=("NG", None)) and alone.keys() == entry.keys()
    assert (nobody, waits) == tuple(dict(proposedLabel=label, pendingReview=True) for label in ("NG", "REVIEW"))


def test_a_pass_that_waits_changes_nothing_in_the_answer_for_a_reject_that_a_person_looks_at(three, monkeypatch):  # noqa: F811
    """The check was on while the photos were judged: the model's reject waits for a person before anybody decided it."""
    api, base, _, by, _, _ = three
    by("member", "inspector")
    by("admin")
    stand_in(monkeypatch, model_pass)
    run = upload(api, base, ["ng.png", "ng2.png"])
    summary = terminal(api, run)
    decide(api, run, summary, 1, "OK", 0, override=True).raise_for_status()
    by("member")
    waits, nobody = propose(api, base, run, 1), propose(api, base, run, 2)
    assert waits == nobody and nobody["proposedLabel"] == "REVIEW" and nobody["pendingReview"]


def test_a_proposal_of_an_earlier_decision_reads_the_same_whether_or_not_a_pass_waits(three):  # noqa: F811
    """R273. The pass of two people was sent and then taken back. A new pass waits, and is settled."""
    api, base, run, by, first, _ = three
    summary = api.get(run).json()
    first(1, "OK")
    by("member", "inspector")
    decide(api, run, summary, 1, "OK", revision(api, run, 1)).raise_for_status()
    by("admin")
    propose(api, base, run, 1, flagged=False)
    api.delete(run + "/photos/1/decision", params=dict(
        revision=revision(api, run, 1), policyRevision=summary["policyRevision"])).raise_for_status()
    by("member")
    before = propose(api, base, run, 1)
    old, own = before["provenance"]
    assert (old["decision"], old["reviewer"]) == ("OK", "admin")
    assert own == propose(api, base, run, 2)["provenance"][0]
    by("admin")
    decide(api, run, summary, 1, "OK", revision(api, run, 1)).raise_for_status()
    by("member")
    assert propose(api, base, run, 1) == before
    decide(api, run, summary, 1, "OK", revision(api, run, 1)).raise_for_status()
    after = propose(api, base, run, 1)["provenance"]
    assert after[:2] == before["provenance"] and (after[2]["decision"], after[2]["reviewer"]) == ("OK", "admin")


def test_a_second_check_named_by_its_number_is_unknown_whether_or_not_a_pass_waits(three):  # noqa: F811
    api, base, run, by, first, _ = three
    first(1, "OK")
    by("member", "inspector")
    answers = [api.post(base + "/review/actions", json=dict(
        item=f"second/inspection/{run.rsplit('/', 1)[1]}-{pid}/1", action="claim")) for pid in (1, 2, 9)]
    assert {(answer.status_code, answer.text) for answer in answers} == {(404, answers[2].text)}, answers[0].text


@pytest.mark.usefixtures("opened_release")
def test_no_photo_of_the_line_is_read_when_an_item_is_taken(line, team, monkeypatch):  # noqa: F811
    """Taking an item, and the question before it whether this person's list has the number, hold the project's lock."""
    item = line.send(png(66))
    assert line_originals.drain()
    line.api.put(line.base + "/review/settings", json=dict(secondCheckPercent=100)).raise_for_status()
    member = member_of(line, team, "inspector")
    real, read = line_inference._photo_fault, []

    def fault(data, digest):
        read.append(digest)
        return real(data, digest)

    monkeypatch.setattr(line_inference, "_photo_fault", fault)
    line_inference._readable.clear()   # what was read before is remembered, and would hide a second reading
    act = line.base + "/review/actions"
    assert member.post(act, json=dict(item="second/inspection/none-1/1", action="claim")).status_code == 404
    assert member.post(act, json=dict(item="line/" + item["decisionId"], action="claim")).status_code == 200
    assert not read
    assert [row["id"] for row in member.get(line.base + "/review").raise_for_status().json()["items"]] == [
        "line/" + item["decisionId"]]
    assert read   # the list itself does look
