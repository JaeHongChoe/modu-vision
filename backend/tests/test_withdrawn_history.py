"""A damaged signature on a later pass cannot hide a withdrawn line pass."""
import pytest

from backend.api.v2 import decision_records, store
from backend.tests.test_line_confirmation_join_2026_12_24 import (
    in_list, project, started_again, stored, told_and_taken_back, withdrawn,
)
from backend.tests.test_review_claude_guard_2026_12_22 import line_records  # noqa: F401
from backend.tests.test_team_server import team  # noqa: F401

pytestmark = pytest.mark.usefixtures("opened_release")


@pytest.mark.usefixtures("line_passes")
@pytest.mark.parametrize("field", ["at", "actor"])
def test_a_withdrawn_pass_with_a_damaged_signature_stays_listed(line_records, field):  # noqa: F811
    app, api, *_ = line_records
    base, decision, people, passed, listed = told_and_taken_back(line_records, 0, "capture_unproven")
    passed(people[0], 1)
    assert withdrawn(api, base) is None
    source = project(app, base)
    with decision_records.connection(store.v2_dir(source)) as db:
        db.execute("update mes.decisions set body=json_remove(body,?) where id=?",
                   ("$.overrideHistory[#-1]." + field, decision))
    started_again(source)
    row = stored(source, decision)
    assert (row["verdict"], row["reasons"]) == ("재검", ["legacy_history"])
    assert in_list(api, base, decision)
    assert withdrawn(api, base) == listed
