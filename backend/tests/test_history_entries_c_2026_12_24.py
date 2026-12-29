"""The third part of the generated cases of ``test_history_entries_2026_12_24``: a file of its own, because the hosted lane
shares out whole files among its processes."""
from copy import deepcopy

import pytest

from backend.tests.test_carried_decisions import ledger
from backend.tests.test_crosscheck_verdict import stored_evaluation_pass  # noqa: F401
from backend.tests.test_crosscheck_verdict_second_2026_12_19 import reviewers  # noqa: F401
from backend.tests.test_history_entries_2026_12_24 import ABSENT, CASES, PAGES, STORIES, every_sample, every_value, put, seen, write
from backend.tests.test_record_recovery_2026_12_23 import key, stored
from backend.tests.test_settled_agreement_2026_12_23 import plant  # noqa: F401
from backend.tests.test_team_server import team  # noqa: F401


@pytest.mark.parametrize("story, index, setting", CASES[16:22])
def test_every_value_in_every_entry_reads_the_same_everywhere(plant, story, index, setting):  # noqa: F811
    every_value(plant, story, index, setting)


@pytest.mark.parametrize("name, value", [("revision", -1), ("act", ABSENT)],
                         ids=["nobody can read it", "its author never said good"])
def test_the_sums_say_what_the_list_says_of_a_pass_that_rests_on_another_record(plant, name, value):  # noqa: F811
    third, change = STORIES["another record"][0](plant)[0]
    row = deepcopy(stored(plant.project, key(change)))
    before = seen(plant, third)[3:]
    put(row["overrideHistory"][0], name, value)
    write(plant.project, change, row)
    after = seen(plant, third)[3:]
    listed = [ledger(plant.manager, plant.base)[key(place)]["verdict"] for place in (third, change)]
    # The author's reject stands again, and it is one of the picture: the list holds the pass of either inspection.
    assert before == PAGES["another record"][0] and listed == ["재검", "재검"], (before, listed)
    assert after == PAGES["another record"][1], after


@pytest.mark.parametrize("setting", [100, 0])
def test_every_value_in_the_assignment_reads_the_same_everywhere(plant, setting):  # noqa: F811
    every_sample(plant, setting)
