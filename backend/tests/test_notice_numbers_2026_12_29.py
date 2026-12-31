"""The number of notices in the one message about a change of a setting counts every notice queued for its records, whichever
round queued it, and there is no number where that cannot be counted (R66, ``notice_follow``)."""
import pytest

from backend.api.v2 import decision_records, notice_follow
from backend.tests.test_crosscheck_verdict_second_2026_12_19 import reviewers  # noqa: F401
from backend.tests.test_notice_follow_2026_12_23 import (
    OWN, PERSON, announced, drain, line, mails, many, percent, settings, team, with_mail,  # noqa: F401
)

pytestmark = pytest.mark.usefixtures("opened_release")


def spoken_about(case, *ids):
    """Somebody says something on the pictures of these records: the next round compares them (``notice_look``)."""
    with decision_records.connection(case.receiver.directory) as db:
        for identifier in ids:
            db.execute("insert or ignore into mes.notice_look select pixels from mes.notice_told where id=?", (identifier,))


def told_of(case, ids):
    return sorted(n["decisionId"] for n in case.receiver.sent if n.get("decisionId") in ids)


@pytest.fixture
def announce(reviewers, line, monkeypatch):  # noqa: F811
    def made(make, count, step=1):
        case = make(reviewers, line, monkeypatch)
        announced(case)
        ids = many(case, count)
        with_mail(case)
        monkeypatch.setattr(notice_follow, "STEP", step)
        drain(case)
        case.receiver.sent.clear()
        return case, ids
    return made


def the_message(case):
    message, = mails(case)
    shown = case.api.get(case.base + "/operations-status").raise_for_status().json()["passesChanged"][0]
    assert (shown["ended"], shown["notices"]) == (message["ended"], message.get("notices"))
    return message


@pytest.mark.parametrize("spoken", [0, 1, 3])
def test_the_number_counts_what_another_round_queued(announce, spoken):
    case, ids = announce(PERSON, 4)
    percent(case.api, case.base, 100)
    spoken_about(case, *ids[len(ids) - spoken:])
    drain(case)
    message = the_message(case)
    assert told_of(case, ids) == sorted(ids)
    assert (message["ended"], message["notices"]) == (4, 4)
    assert "합격이던 기록 4건이" in message["message"] and "4건은 통보 주소에 보냅니다" in message["message"]


@pytest.mark.parametrize("again", [False, True], ids=["one change of the settings", "what follows is stored after it"])
def test_a_change_that_one_round_compares_has_its_number(announce, monkeypatch, again):
    """The first round is the last one as well where the project has fewer passes than one round compares. The check by two
    persons moves the settings twice (``secondCheckFollow``): a round between the two leaves one message with its number."""
    from backend.api.v2 import second_check_raise

    case, ids = announce(PERSON, 4, 50)
    if again:
        follow = second_check_raise.follow
        monkeypatch.setattr(second_check_raise, "follow", lambda *args: (drain(case), follow(*args)))
    monkeypatch.setattr(notice_follow, "_evidence_follows", lambda *_: True)
    percent(case.api, case.base, 100)
    drain(case)
    message = the_message(case)
    assert told_of(case, ids) == sorted(ids)
    assert (message["ended"], message["notices"]) == (4, 4)


@pytest.mark.parametrize("spoken", [0, 2])
def test_a_change_of_another_setting_counts_them_too(announce, spoken):
    case, ids = announce(OWN, 4)
    settings(passRuleRevision=7)(case)
    spoken_about(case, *ids[len(ids) - spoken:])
    drain(case)
    message = the_message(case)
    assert told_of(case, ids) == sorted(ids)
    assert message["ended"] == 4 and "합격으로 통보한 기록 4건이 재검으로" in message["message"]


@pytest.mark.parametrize("started_again", [False, True])
def test_no_number_where_it_cannot_be_counted(announce, started_again):
    """The receiver holds the re-check of one record already. A server that saw the settings change knows whether that was
    said before; one that started since does not."""
    case, ids = announce(PERSON, 3)
    with decision_records.connection(case.receiver.directory) as db:
        db.execute("update mes.notice_told set verdict='재검',queued=1 where id=?", (ids[-1],))
    percent(case.api, case.base, 100)
    if started_again:
        notice_follow._seen.clear()
    drain(case)
    message = the_message(case)
    assert message["ended"] == 3 and "합격이던 기록 3건이" in message["message"]
    assert message.get("notices") == (None if started_again else 2)
    assert ("통보 주소에 보냅니다" in message["message"]) == (not started_again)
