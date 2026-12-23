"""Where the line path and the joined verdict branch meet: the order of the reasons, and a second person's word in the
ordinary review, which is a stop on its way like any other reject (``line_stops``). The correction notices of a line
record are rows of the table in ``test_notice_follow_2026_12_23``."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

import pytest

from backend.api.v2 import pass_stops, review_queue, store
from backend.tests.test_crosscheck_verdict_second_2026_12_19 import reviewers  # noqa: F401  (fixture)
from backend.tests.test_line_prerequisites_2026_12_22 import announced, eventually
from backend.tests.test_second_opinion_in_review_2026_12_23 import REVIEW, Waiting
from backend.tests.test_team_server import team  # noqa: F401  (fixture)


def test_the_more_specific_reason_is_named_first():
    names = [condition.name for condition in pass_stops.CONDITIONS]
    assert names.index("inspection_region") < names.index("line_basis") < names.index("line")


@pytest.mark.parametrize("word,count", [("NG", 1), ("OK", 0)])
def test_a_second_persons_word_in_the_review_is_announced_before_it_waits(word, count, reviewers, monkeypatch):  # noqa: F811
    """It waits for the project's lock before it reaches the function that stores it. Until then the line must know."""
    case = Waiting(reviewers, monkeypatch)
    entered, real = [], review_queue.waiting_for

    def seen(*args):   # asked without the lock, right before it is taken
        entered.append(announced(case.project))
        return real(*args)

    monkeypatch.setattr(review_queue, "waiting_for", seen)
    with ThreadPoolExecutor(max_workers=1) as pool:
        with store.project_lock(case.project):
            answer = pool.submit(case.in_the_review, word)
            assert eventually(lambda: entered), "the second opinion was not asked for"
            assert entered[0] == count and announced(case.project) == count
        assert answer.result(60).status_code == 200, answer.result().text
    assert announced(case.project) == 0
