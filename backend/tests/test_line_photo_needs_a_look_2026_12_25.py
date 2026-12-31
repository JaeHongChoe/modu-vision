"""A pass on a line photo needs the kept photo and the server's own record that it was sent to this person. Where the kept
photo cannot be read any more, no earlier look stands for it: the person states that the part itself was checked."""
import pytest

from backend.api.v2 import line_originals
from backend.tests.line_photos import damage, lose
from backend.tests.photo_shown import look_line
from backend.tests.test_api_v2 import png
from backend.tests.test_crosscheck_lineorig_2026_12_22 import ledger
from backend.tests.test_line_originals import fresh, line, sha  # noqa: F401  (fixtures)
from backend.tests.test_team_server import team  # noqa: F401  (fixture)

pytestmark = pytest.mark.usefixtures("opened_release")

STATEMENT = dict(partChecked=True, note="부품을 꺼내 표면을 확인했습니다.")


def say(line, item, verdict="OK", revision=0, **more):
    return line.api.put(f"{line.base}/line-decisions/{item['decisionId']}/confirmation",
                        json=dict(revision=revision, verdict=verdict, visibleMs=800, **more))


def refused(line, item, code, **more):
    answer = say(line, item, **more)
    assert (answer.status_code, answer.json()["code"]) == (422, code), answer.text
    record = ledger(line, item)
    assert record["verdict"] == "재검" and not record["overrideHistory"]


@pytest.mark.parametrize("written", [False, True], ids=["still in memory", "on the disk"])
def test_a_kept_photo_passes_only_after_it_was_sent_to_the_person(line, monkeypatch, written):
    item = line.send(png(61))
    if written:
        assert line_originals.drain()
    refused(line, item, "photo_not_shown")
    line.original(item)   # what the page of the kept photos reads says that there is one; it sends none
    refused(line, item, "photo_not_shown")
    refused(line, item, "part_check_not_available", **STATEMENT)   # and a statement does not take its place
    look_line(line.api, line.base, item["decisionId"])
    passed = say(line, item).raise_for_status().json()
    assert passed["verdict"] == "합격" and not {"photoUnreadable", "partChecked"} & set(passed["overrideHistory"][-1])


@pytest.mark.parametrize("how", [damage, lose])
def test_a_look_does_not_outlive_the_photo(line, how):
    """The person saw the photo. Then it was damaged or lost, and nothing on the server shows what they saw."""
    item = line.send(png(62))
    look_line(line.api, line.base, item["decisionId"])
    how(line.project, sha(png(62)))
    refused(line, item, "part_check_required")
    passed = say(line, item, **STATEMENT).raise_for_status().json()
    act = passed["overrideHistory"][-1]
    assert passed["verdict"] == "합격" and (act["photoUnreadable"], act["partChecked"], act["note"]) == (
        True, True, STATEMENT["note"])


def test_a_look_at_a_photo_that_cannot_be_read_counts_for_nothing(line):
    """The photo comes back afterwards, as when a disk returns: it was never sent, so it has to be opened first."""
    data = png(63)
    item = line.send(data)
    damage(line.project, sha(data))
    look_line(line.api, line.base, item["decisionId"])
    damage(line.project, sha(data), data)
    refused(line, item, "photo_not_shown")
    look_line(line.api, line.base, item["decisionId"])
    assert say(line, item).raise_for_status().json()["verdict"] == "합격"


def test_a_reject_needs_neither(line):
    item = line.send(png(64))
    assert say(line, item, "NG").raise_for_status().json()["verdict"] == "불합격"
    other = line.send(png(65))
    lose(line.project, sha(png(65)))
    assert say(line, other, "NG").raise_for_status().json()["verdict"] == "불합격"
