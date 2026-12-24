"""The third part of the generated cases of ``test_history_entries_2026_12_24``: a file of its own, because the hosted lane
shares out whole files among its processes."""
import pytest

from backend.tests.test_crosscheck_verdict import stored_evaluation_pass  # noqa: F401
from backend.tests.test_crosscheck_verdict_second_2026_12_19 import reviewers  # noqa: F401
from backend.tests.test_history_entries_2026_12_24 import CASES, every_sample, every_value
from backend.tests.test_settled_agreement_2026_12_23 import plant  # noqa: F401
from backend.tests.test_team_server import team  # noqa: F401


@pytest.mark.parametrize("story, index, setting", CASES[16:22])
def test_every_value_in_every_entry_reads_the_same_everywhere(plant, story, index, setting):  # noqa: F811
    every_value(plant, story, index, setting)


@pytest.mark.parametrize("setting", [100, 0])
def test_every_value_in_the_assignment_reads_the_same_everywhere(plant, setting):  # noqa: F811
    every_sample(plant, setting)
