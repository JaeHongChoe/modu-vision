"""The third part of the generated cases of ``test_history_entries_2026_12_24``: a file of its own, because the hosted lane
shares out whole files among its processes."""
from copy import deepcopy

import pytest

from backend.tests.test_crosscheck_verdict import stored_evaluation_pass  # noqa: F401
from backend.tests.test_crosscheck_verdict_second_2026_12_19 import reviewers  # noqa: F401
from backend.tests.test_history_entries_2026_12_24 import ABSENT, BESIDE, CASES, PAGES, STORIES, every_sample, every_value, put, seen, write
from backend.tests.test_record_recovery_2026_12_23 import key, stored
from backend.tests.test_settled_agreement_2026_12_23 import plant  # noqa: F401
from backend.tests.test_team_server import team  # noqa: F401


@pytest.mark.parametrize("story, index, setting", CASES[16:22])
def test_every_value_in_every_entry_reads_the_same_everywhere(plant, story, index, setting):  # noqa: F811
    every_value(plant, story, index, setting)


@pytest.mark.xfail(strict=True, raises=AssertionError, reason="S154: where the pass of one inspection rests on the good of another whose "
                   "record does not support it, the list holds it, and the sums and the search count it by its stored word")
@pytest.mark.parametrize("name, value, expected", [("revision", -1, PAGES["another record"][1]), ("act", ABSENT, BESIDE)],
                         ids=["nobody can read it", "its author never said good"])
def test_the_sums_say_what_the_list_says_of_a_pass_that_rests_on_another_record(plant, name, value, expected):  # noqa: F811
    third, change = STORIES["another record"][0](plant)[0]
    row = deepcopy(stored(plant.project, key(change)))
    before = seen(plant, third)[3:]
    put(row["overrideHistory"][0], name, value)
    write(plant.project, change, row)
    after = seen(plant, third)[3:]
    if before != PAGES["another record"][0] or after[:2] != expected[:2]:
        pytest.fail(f"not the sums: {before}, {after}")   # the mark is for the sums alone
    assert after == expected


@pytest.mark.parametrize("setting", [100, 0])
def test_every_value_in_the_assignment_reads_the_same_everywhere(plant, setting):  # noqa: F811
    every_sample(plant, setting)
