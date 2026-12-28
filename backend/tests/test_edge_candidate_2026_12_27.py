"""When only a damaged assignment named the part, its photo cannot be a training candidate."""
import json

import pytest

from backend.api.v2 import decision_records, store
from backend.tests.photo_shown import look_line
from backend.tests.test_crosscheck_verdict_round5_2026_12_22 import percent
from backend.tests.test_crosscheck_verdict_second_2026_12_19 import line, reviewers  # noqa: F401
from backend.tests.test_team_server import team  # noqa: F401
from backend.tests.test_unmatched_records_2026_12_23 import line_record, room  # noqa: F401


@pytest.mark.parametrize("lost", [True, False])
def test_part_lost_or_never_sent(room, reviewers, line, lost):
    api, _, base, project = reviewers
    url, _ = line
    percent(api, base, 0)
    body = dict(line_record(project), fieldImageAvailable=True)
    assert not body.get("partId")
    if lost:
        body["fieldAssignment"].update(approximate=False, group="part")
        del body["fieldAssignment"]["key"]
    with decision_records.connection(store.v2_dir(project)) as db:
        db.execute("update mes.decisions set body=? where id='line-pass'", (json.dumps(body),))
    look_line(api, base, "line-pass")
    api.put(url, json=dict(revision=0, verdict="NG")).raise_for_status()
    saved = line_record(project)
    assert bool(saved["overrideHistory"][-1]["act"].get("sampleUnreadable")) == lost
    result = api.post(base + "/field/candidates", json=dict(decisionId="line-pass", decisionRevision=1, flagged=True))
    if lost:
        assert (result.status_code, result.json().get("code")) == (409, "part_unnumbered")
    else:
        result.raise_for_status()
