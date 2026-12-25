"""Not for the branch: the writer that never stops, twelve times (25 backups each)."""
import pytest

from backend.tests import test_backup_holds_what_it_lists_2026_12_25 as cases
from backend.tests.test_backup_holds_what_it_lists_2026_12_25 import *  # noqa: F401,F403
from backend.tests.test_backup_holds_what_it_lists_2026_12_25 import place  # noqa: F401

for name in [n for n in globals() if n.startswith("test_")]:
    del globals()[name]


@pytest.mark.parametrize("round_", range(12))
def test_again(place, monkeypatch, round_):  # noqa: F811
    cases.test_a_writer_that_never_stops_leaves_a_whole_backup_or_none(place, monkeypatch)
