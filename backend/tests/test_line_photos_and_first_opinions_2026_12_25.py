"""Where the kept line photos and the rule on first opinions meet (rc-guard-1 joined with ft-lineorig-1): nobody who must
not know learns from an answer that a pass waits, and no photo of the line is read under the lock every answer takes."""
import pytest

from backend.api.v2 import line_inference, line_originals
from backend.tests.test_api_v2 import png, server  # noqa: F401  (fixture)
from backend.tests.test_crosscheck_lineorig_2026_12_22 import member_of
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


def test_a_second_check_named_by_its_number_is_unknown_whether_or_not_a_pass_waits(three):  # noqa: F811
    api, base, run, by, first, _ = three
    first(1, "OK")
    by("member", "inspector")
    answers = [api.post(base + "/review/actions", json=dict(
        item=f"second/inspection/{run.rsplit('/', 1)[1]}-{pid}/1", action="claim")) for pid in (1, 2, 9)]
    assert {(answer.status_code, answer.text) for answer in answers} == {(404, answers[2].text)}, answers[0].text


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
