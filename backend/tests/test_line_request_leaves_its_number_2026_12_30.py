"""R693. A line request that arrived leaves its number and the photo's hash before the model runs, and ends as a record under
that number whatever happens to it: an answer, a resend, or a re-check when nobody sends it again."""
from __future__ import annotations

import hashlib
import json
import sqlite3

import pytest

from backend.api.v2 import decision_records, line_answers, line_inference, store
from backend.api.v2.errors import ApiV2Error
from backend.tests.test_api_v2 import png, server  # noqa: F401  (fixture)
from backend.tests.test_crosscheck_verdict_second_2026_12_19 import line, reviewers  # noqa: F401  (fixtures)
from backend.tests.test_line_answers_2026_12_22 import sender  # noqa: F401  (fixture)
from backend.tests.test_line_prerequisites_2026_12_22 import own_pass, recorded  # noqa: F401
from backend.tests.test_team_server import team  # noqa: F401  (fixture)

pytestmark = pytest.mark.usefixtures("opened_release")
PHOTO = png(dot=0)
HASH = hashlib.sha256(PHOTO).hexdigest()


def left(project, key):
    """What the ledger has of a request: (number, owner, answer, what arrived)."""
    with sqlite3.connect(store.v2_dir(project) / decision_records.FILE) as db:
        number, owner, answer, arrived = db.execute(
            "select decision_id,owner,decision,arrived from line_requests where key=?", (key,)).fetchone()
    return number, owner, answer and json.loads(answer), json.loads(arrived)


def stored(project, number):
    with sqlite3.connect(store.v2_dir(project) / decision_records.FILE) as db:
        row = db.execute("select body from decisions where id=?", (number,)).fetchone()
    return row and json.loads(row[0])


def locked(*_, **__):
    raise sqlite3.OperationalError("database is locked")


def test_the_number_and_the_hash_are_there_before_the_model_runs(sender, monkeypatch):  # noqa: F811
    _, _, project, infer, _ = sender
    evaluate, seen = line_inference._evaluate, []

    def looked(*args, **kwargs):
        seen.append(left(project, "part-1"))
        return evaluate(*args, **kwargs)

    monkeypatch.setattr(line_inference, "_evaluate", looked)
    answer = infer("part-1", data=PHOTO, partId="P-1").raise_for_status().json()
    (number, owner, none, arrived), = seen
    assert owner and none is None and number == arrived["decisionId"] == answer["decisionId"]
    assert (arrived["photoHash"], arrived["partId"], arrived["name"]) == (HASH, "P-1", "part.png")
    assert infer("part-1", data=PHOTO, partId="P-1").json()["decisionId"] == number   # a retry carries the same number


@pytest.mark.parametrize("stopped", [False, True], ids=["its record could not be written", "the process ended"])
def test_a_request_that_nobody_sends_again_becomes_a_recheck_under_its_number(sender, monkeypatch, stopped):  # noqa: F811
    api, base, project, infer, _ = sender
    with monkeypatch.context() as full:
        full.setattr(line_inference, "record_line", locked)
        answer = infer("part-2", data=PHOTO, partId="P-2")
    assert answer.status_code == 503 and answer.json()["code"] == "decision_pending"
    number, owner, none, _ = left(project, "part-2")
    assert answer.json()["details"]["decisionId"] == number and owner is None and none is None and stored(project, number) is None
    if stopped:
        with sqlite3.connect(store.v2_dir(project) / decision_records.FILE) as db:
            db.execute("update line_requests set owner='the process before' where key='part-2'")
    assert line_answers.recover(project) == 0   # the device may still send it again
    monkeypatch.setattr(line_answers, "UNANSWERED_SECONDS", -1)
    assert [line_answers.recover(project) for _ in range(2)] == [1, 0]
    record = stored(project, number)
    assert (record["verdict"], record["reasons"], record["photoHash"], record["partId"]) == ("재검", ["processing_failed"], HASH, "P-2")
    listed = {row["decisionId"]: row["verdict"] for row in api.get(base + "/decisions?limit=1000").raise_for_status().json()["items"]}
    assert listed[number] == "재검"
    late = infer("part-2", data=PHOTO, partId="P-2").raise_for_status().json()
    assert (late["decisionId"], late["verdict"]) == (number, "재검")


@pytest.mark.parametrize("again", [True, False], ids=["sent again", "never sent again"])
def test_a_key_that_could_not_be_freed_does_not_stay_taken(sender, monkeypatch, again):  # noqa: F811
    """The ledger is locked when the request ends as well: until now the key said ``decision_pending`` up to the next start."""
    _, _, project, infer, _ = sender
    release = line_answers.release_request

    def fails(*args):
        with monkeypatch.context() as full:
            full.setattr(decision_records, "connection", locked)
            return release(*args)

    with monkeypatch.context() as full:
        full.setattr(line_inference, "record_line", locked)
        full.setattr(line_answers, "release_request", fails)
        assert infer("part-3", data=PHOTO).status_code == 503
    number, owner, *_ = left(project, "part-3")
    assert owner == line_inference._PROCESS_INSTANCE
    if again:
        answer = infer("part-3", data=PHOTO).raise_for_status().json()
        assert answer["decisionId"] == number and not line_answers._unreleased
    assert line_answers.recover(project) == 0 and not line_answers._unreleased
    if not again:
        assert left(project, "part-3")[1] is None
        monkeypatch.setattr(line_answers, "UNANSWERED_SECONDS", -1)
        assert line_answers.recover(project) == 1 and stored(project, number)["photoHash"] == HASH


def test_a_request_that_is_being_judged_is_left_alone(sender, monkeypatch):  # noqa: F811
    _, _, project, infer, _ = sender
    evaluate, found = line_inference._evaluate, []
    monkeypatch.setattr(line_answers, "UNANSWERED_SECONDS", -1)

    def looked(*args, **kwargs):
        found.append(line_answers._unanswered(project))
        return evaluate(*args, **kwargs)

    monkeypatch.setattr(line_inference, "_evaluate", looked)
    answer = infer("part-4", data=PHOTO).raise_for_status().json()
    assert found == [0] and stored(project, answer["decisionId"])["reasons"] == answer["reasons"]


def test_a_failure_before_the_model_keeps_the_hash(sender, monkeypatch):  # noqa: F811
    """The path of the four records without one: the ledger was locked when the reject of an earlier try was looked for."""
    _, _, project, infer, _ = sender
    monkeypatch.setattr(line_answers, "found", locked)
    answer = infer("part-5", data=PHOTO).raise_for_status().json()
    assert (answer["verdict"], answer["reasons"], answer["photoHash"]) == ("재검", ["processing_failed"], HASH)
    assert stored(project, answer["decisionId"])["photoHash"] == HASH


def test_a_refusal_is_an_answer_and_leaves_no_recheck(sender, monkeypatch):  # noqa: F811
    _, _, project, infer, _ = sender

    def refused(*_, **__):
        raise ApiV2Error(409, "model_not_designated", "운영 모델을 지정한 뒤 사진을 다시 보내십시오.")

    with monkeypatch.context() as other:
        other.setattr(line_inference.routes, "require_model_kind", refused)
        assert infer("part-6", data=PHOTO).status_code == 409
    monkeypatch.setattr(line_answers, "UNANSWERED_SECONDS", -1)
    assert line_answers.recover(project) == 0
    number, *_ = left(project, "part-6")
    assert infer("part-6", data=PHOTO).raise_for_status().json()["decisionId"] == number   # judged now, under the same number
