"""A page of the screen is the state of the moment it was read (``docs/manual/limits.md``): none of its rows was
compared with later files than the others, and the next reading shows a change."""
import pytest

from backend.api.v2 import model_binding
from backend.tests import test_one_verdict_at_every_exit as exits
from backend.tests.test_api_v2 import server  # noqa: F401
from backend.tests.test_one_verdict_at_every_exit import reviewers, stored_evaluation_pass, team  # noqa: F401

pytestmark = pytest.mark.usefixtures("opened_release")

PAGES = {"photos": lambda case: case.run + "/photos", "decisions": lambda case: case.base + "/decisions",
         "search": lambda case: case.base + "/decision-search?q=png"}


@pytest.fixture(params=PAGES)
def page(request, reviewers, monkeypatch):  # noqa: F811
    exits.stand._STORED_EVALUATION_PASSES["on"] = True
    case = exits.Case(reviewers, monkeypatch)
    exits.stand_in(monkeypatch, exits.model_pass)
    case.run = exits.upload(case.api, case.base, [f"photo-{number}.png" for number in range(5)])
    assert exits.terminal(case.api, case.run)["counts"]["OK"] == 5

    def read():
        rows = case.api.get(PAGES[request.param](case)).raise_for_status().json()["items"]
        return [row["verdict"] in ("OK", exits.PASS) for row in rows]

    return case, read


def overtaken(case, monkeypatch):
    """The files of the model change right after a response compared them."""
    original, compared = model_binding.fingerprint, []

    def fingerprint(*args):
        found = original(*args)
        compared.append(found)
        if len(compared) == 1:
            exits.other_model_files(case)
        return found

    monkeypatch.setattr(model_binding, "fingerprint", fingerprint)
    return compared


def test_every_row_of_a_page_rests_on_the_files_that_were_compared_at_its_start(page, monkeypatch):
    case, read = page
    with monkeypatch.context() as patch:
        compared = overtaken(case, patch)
        assert read() == [True] * 5
    assert len(compared) == 1


def test_the_next_page_after_a_change_says_no_pass(page, monkeypatch):
    case, read = page
    with monkeypatch.context() as patch:
        overtaken(case, patch)
        read()
    assert read() == [False] * 5
