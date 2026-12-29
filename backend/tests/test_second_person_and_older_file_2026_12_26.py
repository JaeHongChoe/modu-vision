"""The check by two people and an inspection file that came back older, on one photo. Each has cases of its own; here a photo has
both: a reject whose agreement the catalogue alone keeps, and a pass that is held for two reasons at once."""
import shutil

import pytest
from fastapi.testclient import TestClient

from backend.api.v2 import carried, decision_records, store
from backend.tests.test_copy_folders_follow_2026_12_23 import PASS, REVIEW
from backend.tests.test_crosscheck_verdict import stored_evaluation_pass  # noqa: F401  (autouse fixture)
from backend.tests.test_crosscheck_verdict_round5_2026_12_22 import percent
from backend.tests.test_older_file_loses_no_reject_2026_12_25 import (
    TWO, again, another_picture, asked, at_home, passes, rejected, said_of,
)
from backend.tests.test_older_inspection_file_2026_12_25 import NAMES, older, second, undone  # noqa: F401  (older: fixture)
from backend.tests.test_one_project_stops_no_start_2026_12_23 import plant  # noqa: F401  (fixture)
from backend.tests.test_record_recovery_2026_12_23 import answer
from backend.tests.test_team_server import ORIGIN, PASSWORD, login, team  # noqa: F401  (team: fixture)


def third(older):  # noqa: F811
    """Another inspector beside the member."""
    accounts = older.plant.app.state.accounts
    accounts.create_user("third", PASSWORD)
    who = next(user["id"] for user in accounts.users() if user["username"] == "third")
    older.client.put(older.part.base + "/access/assignment", json=dict(userId=who, role="inspector")).raise_for_status()
    client = TestClient(older.plant.app, base_url=ORIGIN)
    client.headers.update(login(client, "third"))
    return client


@pytest.mark.usefixtures("opened_release")
def test_a_reject_that_the_second_person_agreed_with_holds_its_picture_when_the_photo_is_judged_again(older):  # noqa: F811
    """The first person took the reject back, and the photo is at its model's re-check: only the catalogue says that somebody
    else rejected it as well. The file comes back from before the photo was judged, so ``first_record`` writes its row."""
    member, other = second(older), third(older)
    percent(older.client, older.part.base, 100)
    older.model.verdict = "REVIEW"
    older.folder()
    rejected(older, member)
    answer(other, older.run, "NG", 2).raise_for_status()
    undone(member, older)
    assert carried.idle(30)

    def row():
        with decision_records.connection(store.v2_dir(older.part.project)) as db:
            return [tuple(found) for found in db.execute(
                """select decision,exists(select 1 from mes.photo_disputes x where x.run=p.run and x.pid=p.pid)
                   from mes.photo_decisions p where run=? and pid=2""", (older.name,))]
    assert row() == [(carried.HELD_WORD, 1)] and older.record()["humanVerdict"] is None
    older.plant.restarted(lambda: shutil.copy(older.older, older.file))
    older.judged_again(len(NAMES), completed=True)
    assert row() == [(carried.HELD_WORD, 1)] and older.record()["humanVerdict"] is None
    older.model.verdict = "OK"
    percent(older.client, older.part.base, 0)
    said, run = again(older, TWO)
    assert said == (REVIEW, "REVIEW")
    answer(older.client, run, "OK").raise_for_status()
    assert carried.idle(30) and said_of(older, run) == (REVIEW, "REVIEW")
    assert passes(older, 77)   # a picture nobody spoke about


@pytest.mark.parametrize("check", (0, 100), ids=("check off", "check on"))
def test_a_pass_that_waits_for_two_reasons_is_counted_once(older, check):  # noqa: F811
    """The second person agreed with the reject that the first one gave up for a good, and a third person rejected the same
    picture under a photo number that has another one now."""
    member, other = second(older), third(older)
    older.folder()
    rejected(older, member)
    another_picture(older)
    percent(older.client, older.part.base, check)
    before = at_home(older, older.client)   # (the check lets another pass of the project wait as well)
    percent(older.client, older.part.base, 100)
    _, run = again(older, TWO)
    for client, word in ((older.client, "NG"), (other, "NG"), (older.client, "OK")):
        answer(client, run, word).raise_for_status()
        assert carried.idle(30)
    percent(older.client, older.part.base, check)
    for client in (older.client, other, member):   # the page, the list of inspections, 운영 현황 and 오늘
        told = asked(older, client, run)
        assert (told["counts"], told["waiting"], told["lists"], told["home"]) == ({"REVIEW": 1}, 1, (1, 0), before + 1), told
        assert told["others"] is None and told["today"] <= 1, told
    assert asked(older, member, run)["today"] == 1
    if check:
        return
    answer(other, run, "OK").raise_for_status()   # one reason ends, and the photo waits for the other one alone
    assert carried.idle(30)
    told = asked(older, older.client, run)
    assert (told["counts"], told["waiting"], told["others"], told["home"]) == ({"REVIEW": 1}, 1, 1, before + 1), told
    answer(member, run, "OK").raise_for_status()
    assert carried.idle(30) and said_of(older, run) == (PASS, "OK")
    told = asked(older, older.client, run)
    assert (told["counts"], told["waiting"], told["others"], told["home"]) == ({"OK": 1}, 0, None, before), told
