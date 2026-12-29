"""An answer on a region is compared with the answer its page showed (W01 of the reading of the writes): a tab that still
shows a region without an answer takes back nothing that was confirmed since."""
from contextlib import closing
import sqlite3

import pytest

from backend.api.v2 import store
from backend.tests.test_api_v2 import server  # noqa: F401  (fixture)
from backend.tests.test_carried_decisions import photo
from backend.tests.test_crosscheck_verdict import decide, model_pass, stand_in, terminal, upload
from backend.tests.test_crosscheck_verdict_round5_2026_12_22 import percent
from backend.tests.test_crosscheck_verdict_second_2026_12_19 import reviewers  # noqa: F401  (fixture)
from backend.tests.test_team_server import team  # noqa: F401  (fixture)


@pytest.fixture
def region(reviewers, monkeypatch):  # noqa: F811
    api, other, base, project = reviewers
    box = dict(label="NG", x=4, y=4, width=8, height=8, confidence=.4)
    stand_in(monkeypatch, lambda name: dict(model_pass(name), boxes=[box]))
    run = upload(api, base, ["part.png"])
    summary = terminal(api, run)

    def answer(person, decision, **shown):
        at = photo(person, run)["regionDecisions"][0]
        return person.put(f"{run}/photos/1/regions/0/decision", json=dict(evidenceHash=at["evidenceHash"], decision=decision, **shown))

    def written():
        path = store.v2_dir(project) / "inspections" / run.rsplit("/", 1)[1] / "run.sqlite"
        with closing(sqlite3.connect(path)) as db:
            return [row[0] for row in db.execute("select decision from region_decisions order by rowid")]

    return dict(api=api, other=other, base=base, run=run, summary=summary, answer=answer, written=written)


def test_an_old_tab_does_not_take_back_a_confirmed_defect(region):
    api, answer = region["api"], region["answer"]
    answer(api, "confirm", expectedDecision=None).raise_for_status()
    late = answer(api, "dismiss", expectedDecision=None)
    assert (late.status_code, late.json()["code"], late.json()["details"]) == (409, "region_answer_changed", dict(decision="confirm"))
    now = photo(api, region["run"])["regionDecisions"][0]
    assert (now["decision"], now["ownDefect"], region["written"]()) == ("confirm", True, ["confirm"])
    # Asked again with the answer that is there now, the same person takes it back.
    answer(api, "dismiss", expectedDecision="confirm").raise_for_status()
    assert region["written"]() == ["confirm", "dismiss"]


def test_the_same_answer_sent_twice_is_one_answer(region):
    api, answer = region["api"], region["answer"]
    first, again = (answer(api, "confirm", expectedDecision=None) for _ in range(2))
    assert (first.status_code, again.status_code) == (200, 200)
    assert again.json()["regionDecisions"] == first.json()["regionDecisions"]
    assert region["written"]() == ["confirm"]


def test_another_person_who_saw_no_answer_is_asked_again(region):
    answer = region["answer"]
    answer(region["api"], "confirm", expectedDecision=None).raise_for_status()
    assert answer(region["other"], "confirm", expectedDecision=None).status_code == 409
    answer(region["other"], "confirm", expectedDecision="confirm").raise_for_status()   # their own word beside the first
    assert region["written"]() == ["confirm", "confirm"]


def test_a_request_without_the_field_is_taken_as_before(region):
    answer = region["answer"]
    answer(region["api"], "confirm").raise_for_status()
    answer(region["api"], "dismiss").raise_for_status()
    assert region["written"]() == ["confirm", "dismiss"]


@pytest.mark.parametrize("shown", [None, "confirm", "dismiss"])
def test_a_reader_who_owes_the_first_opinion_learns_nothing_from_a_refusal(region, shown):
    api, other, run = region["api"], region["other"], region["run"]
    percent(api, region["base"], 100)
    region["answer"](api, "dismiss", expectedDecision=None).raise_for_status()
    decide(api, run, region["summary"], 1, "OK", photo(api, run)["decisionRevision"], override=True, visibleMs=700).raise_for_status()
    seen = photo(other, run)
    assert seen["regionDecisions"][0]["decision"] is None and seen["reviewer"] is None
    assert region["answer"](other, "confirm", expectedDecision=shown).status_code == 200
