"""A check that would remove most copies of an output folder at once removes none until an administrator confirms.

The server clock is the only thing that says a copy is over. When it runs ahead, every copy is over in the same check.
"""
import sys
import time
from types import SimpleNamespace

import pytest

from backend import server_settings
from backend.api.v2 import copy_records, inspection_retention as retention
from backend.tests.test_server_care_2026_12_22 import PASSWORD, audited, copied, server, units  # noqa: F401

pytestmark = pytest.mark.skipif(sys.platform != "linux", reason="Linux output filesystem required")
DAY = 86400


@pytest.fixture
def folder(copied, server, monkeypatch):  # noqa: F811
    """The registered output folder with as many recorded copies of an age as a test asks for, and no other."""
    app, admin, data = server
    for path in (copied.old, copied.new, copied.plain):
        path.unlink()
    with copy_records.connection(data) as db, db:
        db.execute("delete from copies")
    monkeypatch.setattr(retention, "check_now", lambda _: None)  # a test says itself when the check runs

    def add(name, count, days):
        paths = [copied.output / "합격" / f"{name}-{n}.png" for n in range(count)]
        for path in paths:
            path.write_bytes(b"x")
            copied.record(path, time.time() - days * DAY)
        return paths

    copied.add = add
    copied.period = lambda days=30, after=0: server_settings.save(data, retention.SETTING, days, "admin", after=after)
    copied.check = lambda: (copied.swept(), copied.report())[1]
    copied.report = lambda: admin.get("/api/v2/server/copy-reports").json()["items"][0]
    def confirm(count, password=PASSWORD, **other):
        """The answer of somebody who has just read the page. ``other``: what that person saw instead."""
        seen = copied.report()
        body = dict(folderId=seen["folderId"], name=seen["name"], until=(seen["question"] or {}).get("until", 0))
        return admin.post("/api/v2/server/copy-reports/confirm", json=body | dict(password=password, count=count) | other)

    copied.confirm = confirm
    # Only the check reads this clock; the session of the administrator would end with it.
    copied.clock = lambda days: monkeypatch.setattr(
        retention, "time", SimpleNamespace(**{**vars(time), "time": lambda: time.time() + days * DAY}))
    copied.audit = lambda: audited(app, "server.copy_removal")[-1]
    return copied


def there(paths):
    return sum(path.exists() for path in paths)


def test_most_copies_at_once_wait_for_the_administrator(folder):
    over, fresh = folder.add("over", 25, 40), folder.add("fresh", 10, 1)
    folder.period()
    report = folder.check()
    assert there(over) == 25 and report["removed"] == 0
    assert report["left"] == {"not_expired": 10, "unconfirmed": 25}
    question = report["question"]
    assert (question["count"], question["total"], question["confirmedAt"]) == (25, 35, None)
    assert abs(question["serverTime"] - time.time()) < 60 and abs(question["newestAt"] - (time.time() - DAY)) < 60
    assert folder.check()["question"]["count"] == 25 and there(over) == 25, "the next hour asks the same"

    assert folder.confirm(25, password="wrong").status_code == 403 and folder.audit()[0] == "denied"
    refused = folder.confirm(24)
    assert (refused.status_code, refused.json()["code"]) == (409, "copy_removal_changed") and "25장" in refused.json()["message"]
    assert folder.confirm(25, folderId="없는 등록").json()["code"] == "output_folder_not_found"
    assert folder.check()["question"] and there(over) == 25

    answered = folder.confirm(25)
    assert answered.status_code == 200, answered.text
    assert answered.json()["items"][0]["question"]["confirmedAt"]
    assert folder.audit() == ("allowed", dict(folder="보관", count=25))
    report = folder.check()
    assert (there(over), there(fresh), report["removed"], report["question"]) == (0, 10, 25, None)
    refused = folder.confirm(25)
    assert (refused.status_code, refused.json()["code"]) == (409, "copy_removal_not_waiting")


def test_an_answer_is_for_the_check_the_person_saw(folder):
    """R586: the same number of copies in a later check are not the same copies."""
    over = folder.add("over", 25, 40)
    folder.period()
    seen = folder.check()["question"]["until"]
    time.sleep(0.01)
    assert folder.check()["question"]["count"] == 25
    refused = folder.confirm(25, until=seen)
    assert (refused.status_code, refused.json()["code"]) == (409, "copy_removal_changed")
    assert folder.check()["question"]["confirmedAt"] is None and there(over) == 25
    assert folder.confirm(25).status_code == 200
    assert folder.check()["removed"] == 25 and not there(over)


@pytest.mark.parametrize("over,fresh", [(19, 0), (25, 25)], ids=["fewer than twenty", "no more than half"])
def test_a_usual_check_asks_nothing(folder, over, fresh):
    expired = folder.add("over", over, 40)
    folder.add("fresh", fresh, 1)
    folder.period()
    report = folder.check()
    assert not there(expired) and (report["removed"], report["question"]) == (over, None)


def test_the_answer_about_the_copies_that_are_there_is_the_confirmation_of_their_number(folder):
    over, fresh = folder.add("over", 25, 40), folder.add("fresh", 22, 1)
    saved = folder.save(days=30, includeEarlier=True, earlierCopies=47, countedAt=folder.view()["countedAt"])
    assert saved.status_code == 200, saved.text
    assert folder.save(days=30).status_code == 200, "the same period saved again keeps the answer"
    assert folder.check()["question"] is None and (there(over), there(fresh)) == (0, 22)
    # It was given for what was over that day. The clock running ahead is no part of it.
    folder.clock(60)
    assert folder.check()["question"]["count"] == 22 and there(fresh) == 22


def test_a_clock_that_ran_ahead_asks_about_a_few_copies_too_and_until_it_is_set_right(folder):
    copies = folder.add("fresh", 3, 1)
    folder.period()
    assert folder.check()["question"] is None
    folder.clock(366)
    assert folder.check()["question"]["count"] == 3
    assert folder.check()["question"]["count"] == 3 and there(copies) == 3, "an hour later the clock has not jumped again"
    away = folder.output.rename(folder.output.with_name("away"))
    assert folder.check()["error"], "a folder that cannot be read answers nothing"
    away.rename(folder.output)
    assert folder.check()["question"]["count"] == 3 and there(copies) == 3
    folder.clock(0)
    report = folder.check()
    assert (report["question"], report["left"], there(copies)) == (None, {"not_expired": 3}, 3)


def test_more_copies_than_were_confirmed_are_asked_about_again(folder):
    over = folder.add("over", 25, 40)
    folder.period()
    folder.check()
    assert folder.confirm(25).status_code == 200
    over += folder.add("more", 25, 41)
    assert folder.check()["question"]["count"] == 50 and there(over) == 50


def test_no_period_and_no_folder_have_no_question(folder):
    folder.add("over", 25, 40)
    folder.period()
    assert folder.check()["question"]
    folder.period(days=0)
    assert folder.confirm(25).json()["code"] == "copy_removal_not_waiting"
    assert folder.check()["question"] is None


def test_a_record_whose_file_is_gone_is_no_copy_that_would_stay(folder):
    """DR09: the share is taken of the copies that are there."""
    over, gone = folder.add("over", 25, 40), folder.add("gone", 40, 1)
    folder.period()
    for path in gone:
        path.unlink()
    question = folder.check()["question"]
    assert (question["count"], question["total"]) == (25, 25) and there(over) == 25


def test_the_copies_that_were_asked_about_wait_whatever_arrives_meanwhile(folder):
    """DR13: only the answer lets them go, or the clock when they are no longer over."""
    over = folder.add("over", 25, 40)
    folder.period()
    assert folder.check()["question"]["count"] == 25
    folder.add("fresh", 60, 1)
    question = folder.check()["question"]
    assert (question["count"], question["total"]) == (25, 85) and there(over) == 25
    over += folder.add("later", 5, 35)
    assert folder.check()["question"]["count"] == 30 and there(over) == 30
    assert folder.confirm(30).status_code == 200
    assert folder.check()["question"] is None and there(over) == 0


def test_a_copy_that_cannot_be_looked_at_counts_as_one_that_would_go(folder, monkeypatch):
    folder.add("over", 25, 40), folder.add("fresh", 24, 1)
    folder.period()
    whole = retention._there

    def refuses(fd, row):
        if "fresh" in row["path"]:
            raise PermissionError(row["path"])
        return whole(fd, row)
    monkeypatch.setattr(retention, "_there", refuses)
    assert folder.check()["question"]["count"] == 25
