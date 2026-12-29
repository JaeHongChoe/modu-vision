"""A photo on which people disagree has one reason of its own at every exit, for every reader, whoever recorded the
difference and with the two-person check on or off (S88, S339); it has an entry of its own on Today, which is not offered
to the person who made the difference (S87); the page behind a number on Today counts what Today counts (S443); and what
a first person said is shown as what it is in the files (S59)."""
import csv
import io
import json

import pytest

from backend.api.v2 import decision_records, pass_stops, review_queue, store, verdicts
from backend.api.v2.decision_reasons import reason_message
from backend.tests.test_carried_decisions import run_id
from backend.tests.test_crosscheck_verdict import stored_evaluation_pass  # noqa: F401  (fixture)
from backend.tests.test_crosscheck_verdict_second_2026_12_19 import reviewers  # noqa: F401  (fixture)
from backend.tests.test_one_verdict_at_every_exit import _change, percent, shift  # noqa: F401  (fixture)
from backend.tests.test_team_server import team  # noqa: F401  (fixture)

WORDS = reason_message("opinions_differ")


def _csv(data, photo="part-0.png"):
    return next(row for row in csv.DictReader(io.StringIO(data.decode("utf-8-sig"))) if row["사진"] == photo)


def _photo(api, case):
    return api.get(case.run + "/photos").raise_for_status().json()["items"][0]


def _record(api, case):
    did = f"{run_id(case.run)}-1"
    return next(row for row in api.get(case.base + "/decisions").raise_for_status().json()["items"] if row["decisionId"] == did)


def _rows(api, base, **query):
    return api.get(base + "/review", params=query).raise_for_status().json()["items"]


def _exits(api, case):
    """The words with which each exit gives this photo back, as one reader gets them."""
    photo = _photo(api, case)
    page, = api.get(case.run + "/photos", params=dict(after=0, limit=1)).raise_for_status().json()["items"]   # as the page asks
    record = _record(api, case)
    found, = api.get(case.base + "/decision-search", params=dict(q=photo["name"])).raise_for_status().json()["items"]
    return dict(list=photo["reasonMessage"], page=page["reasonMessage"],
                record=[detail["message"] for detail in record["reasonDetails"]][-1],
                search=[detail["message"] for detail in found["reasonDetails"]][-1],
                records=_csv(api.get(case.base + "/decisions", params=dict(format="csv")).content)["사유"].split(" / ")[-1],
                results=_csv(api.get(case.run + "/results.csv").content)["재검토 사유"])


@pytest.mark.parametrize("on,first,second", [(100, "OK", "NG"), (100, "NG", "OK"), (0, "NG", "OK")])
def test_one_reason_at_every_exit_and_for_every_reader(on, first, second, shift):  # noqa: F811
    case, people = shift
    percent(case.api, case.base, on)
    _change(people["first inspector"], case.run, 1, first).raise_for_status()
    _change(people["second inspector"], case.run, 1, second).raise_for_status()
    for name, api in people.items():
        assert set(_exits(api, case).values()) == {WORDS}, (name, _exits(api, case))
    assert _photo(case.api, case)["needsReview"]


def test_without_the_check_a_reject_after_a_pass_is_a_reject(shift):  # noqa: F811
    """Nobody waits for anybody then: the photo does not wait, and it is no pass for any reader."""
    case, people = shift
    percent(case.api, case.base, 0)
    _change(people["first inspector"], case.run, 1, "OK").raise_for_status()
    _change(people["second inspector"], case.run, 1, "NG").raise_for_status()
    assert {_photo(api, case)["decision"] for api in people.values()} == {"NG"}


def test_a_record_of_an_earlier_version_is_read_with_the_new_word(shift):  # noqa: F811
    case, people = shift
    _change(people["first inspector"], case.run, 1, "NG").raise_for_status()
    _change(people["second inspector"], case.run, 1).raise_for_status()
    did = f"{run_id(case.run)}-1"
    with decision_records.connection(store.v2_dir(case.project)) as db:
        body = json.loads(db.execute("select body from mes.decisions where id=?", (did,)).fetchone()[0])
        assert body["reasons"] == ["changed_evidence", verdicts.DISPUTED]
        old = json.dumps(dict(body, reasons=["changed_evidence"]), ensure_ascii=False)
        db.execute("update mes.decisions set body=? where id=?", (old, did))
        db.commit()
    record = _record(case.api, case)
    assert [detail["message"] for detail in record["reasonDetails"]][-1] == WORDS
    item, = [row for row in _rows(case.api, case.base) if row["kind"] == "blocked"]
    assert (item["reason"], item["disputed"]) == (verdicts.DISPUTED, True)
    with decision_records.connection(store.v2_dir(case.project)) as db:   # read, not rewritten
        assert db.execute("select body from mes.decisions where id=?", (did,)).fetchone()[0] == old


@pytest.mark.parametrize("on", [0, 100])
def test_the_disputed_photo_is_an_entry_of_its_own_and_not_offered_to_who_disagreed(on, shift):  # noqa: F811
    case, people = shift
    percent(case.api, case.base, on)
    _change(people["first inspector"], case.run, 1, "NG").raise_for_status()
    _change(people["second inspector"], case.run, 1).raise_for_status()
    for name in ("manager", "first inspector"):
        item, = [row for row in _rows(people[name], case.base, summary="true", includeOtherProjects="true") if row["kind"] == "blocked"]
        assert (item["disputed"], item["reasonText"], item["photoId"]) == (True, WORDS, "1"), (name, item)
        assert "raised" not in item
    for query in ({}, dict(summary="true", includeOtherProjects="true")):
        assert not any(row.get("disputed") for row in _rows(people["second inspector"], case.base, **query)), query


def test_a_difference_that_nobody_else_can_end_stays_with_its_author(shift):  # noqa: F811
    """A photo that waits is named to at least one person who can end it. Somebody else is asked first; once every other
    account has left or may only look, the author reads what is left to do. (One enabled administrator there always is.)"""
    case, people = shift
    manager = people["manager"]
    _change(people["first inspector"], case.run, 1, "NG").raise_for_status()
    _change(manager, case.run, 1).raise_for_status()
    listed = lambda: [[(row["photoId"], row["reasonText"], row["nobodyElse"])  # noqa: E731
                       for row in _rows(manager, case.base, **query) if row.get("disputed")]
                      for query in ({}, dict(summary="true", includeOtherProjects="true"))]
    assert listed() == [[], []]
    accounts = manager.app.state.accounts
    users = {user["username"]: user["id"] for user in accounts.users()}
    for name, user in users.items():
        if name not in ("admin", "looker"):
            accounts.set_disabled(user, True, users["admin"])
    assert listed() == [[("1", review_queue.NOBODY_ELSE, True)]] * 2
    _change(manager, case.run, 1, "NG", reason="긁힘입니다.").raise_for_status()
    assert listed() == [[], []]


def test_a_photo_sent_back_by_nobodys_difference_is_no_disputed_one(shift):  # noqa: F811
    case, people = shift
    percent(case.api, case.base, 0)
    _change(people["first inspector"], case.run, 1, "OK").raise_for_status()
    _change(people["first inspector"], case.run, 1).raise_for_status()   # their own word, taken back
    photo = _photo(case.api, case)
    assert photo["reasonMessage"] != WORDS
    assert not any(row.get("disputed") for row in _rows(case.api, case.base))


@pytest.mark.parametrize("query", [{}, dict(summary="true", includeOtherProjects="true")], ids=["page", "today"])
def test_the_second_check_of_a_reject_is_listed_apart_on_every_page(query, shift):  # noqa: F811
    """The number on Today is the number of the page behind it: both have to be able to leave the rejects out."""
    case, people = shift
    _change(people["first inspector"], case.run, 1, "NG").raise_for_status()
    for name in ("manager", "second inspector"):
        apart = [row["photoId"] for row in _rows(people[name], case.base, **query) if row.get("confirmsReject")]
        assert apart == ["1"], name
    counted = {rejects: sum(row["group"]["total"] for row in _rows(case.api, case.base, summary="true", kind="second",
                                                                   source="inspection", rejects=rejects))
               for rejects in ("true", "false")}
    assert counted == {"true": 1, "false": 9}


def test_an_item_whose_answer_is_on_its_way_is_not_offered_again(shift):  # noqa: F811
    case, people = shift
    for pid in (1, 2):
        _change(people["first inspector"], case.run, pid, "NG").raise_for_status()
    ask = dict(summary="true", kind="second", source="inspection", rejects="true")
    first, = _rows(case.api, case.base, **ask)
    case.api.post(case.base + "/review/actions", json=dict(item=first["id"], action="claim")).raise_for_status()
    again, = _rows(case.api, case.base, **ask)
    assert (again["id"], again["group"]["total"]) == (first["id"], 2)   # the one a person holds comes first
    following, = _rows(case.api, case.base, **ask, without=first["id"])
    assert following["id"] != first["id"] and following["group"]["total"] == 1


def test_the_files_show_what_the_first_person_said_while_the_pass_waits(shift):  # noqa: F811
    case, people = shift
    percent(case.api, case.base, 100)
    _change(people["first inspector"], case.run, 1, "OK").raise_for_status()
    row = _csv(case.api.get(case.run + "/results.csv").content)
    assert (row["수정 판정"], row["현재 판정"], row[pass_stops.RECORDED_HEADING]) == (
        "첫 판정: 합격 · 두 번째 확인 대기", "재검", "합격")
    unseen = _csv(people["second inspector"].get(case.run + "/results.csv").content)
    assert unseen["수정 판정"] == "" and "첫 판정" not in "".join(map(str, unseen.values()))


def test_the_photo_says_what_a_pass_would_record_and_whose_difference_it_is(shift):  # noqa: F811
    """S90 and S361: what the press records is known before it, and only who disagreed reads that it was them."""
    case, people = shift
    percent(case.api, case.base, 0)
    _change(people["first inspector"], case.run, 1, "NG").raise_for_status()
    _change(people["second inspector"], case.run, 1).raise_for_status()
    told = {name: (_photo(api, case).get("passRecords"), bool(_photo(api, case).get("differenceOwn")))
            for name, api in people.items()}
    assert told == {"manager": ("disagreement", False), "first inspector": (None, False),
                    "second inspector": ("disagreement", True), "viewer": ("disagreement", False)}
    answer = _change(people["second inspector"], case.run, 1, "OK").raise_for_status().json()
    assert (answer["disputedDecision"], answer["disputedOpinion"], answer["needsReview"]) == ("NG", "OK", True)
    assert _photo(people["second inspector"], case)["passRecords"] == "disagreement"
    answer = _change(people["first inspector"], case.run, 1, "OK").raise_for_status().json()   # their own reject: it decides
    assert answer["decision"] == "OK" and not answer.get("passRecords")


def test_who_agreed_is_named_to_those_who_manage(shift):  # noqa: F811
    """S206 b. Everybody else reads that somebody agreed, as before."""
    case, people = shift
    _change(people["first inspector"], case.run, 1, "OK").raise_for_status()
    assert all(not _photo(api, case).get("secondReviewer") for api in people.values())
    _change(people["second inspector"], case.run, 1, "OK").raise_for_status()
    named = {name: _photo(api, case).get("secondReviewer") for name, api in people.items()}
    assert named == {"manager": "member", "first inspector": None, "second inspector": None, "viewer": None}
    assert _photo(people["viewer"], case)["secondCheck"] == "agreed"
