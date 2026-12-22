"""Third security review C, branch fx-evalinput-1: what repeated map requests do to the access history.

Run in a copy of the branch; without its code the file is skipped. The test states the safe behaviour last."""
import json

import pytest

pytest.importorskip("backend.api.v2.explanation_access", reason="the branch fx-evalinput-1 is not merged here")

from backend.api.v2 import photo_pages, store  # noqa: E402
from backend.tests.test_crosscheck_explain_round2_2026_12_22 import local_cache, same_photo  # noqa: E402,F401
from backend.tests.test_crosscheck_verdict import project_of  # noqa: E402
from backend.tests.test_team_server import team  # noqa: E402,F401

LIMIT = 10000


def test_repeated_map_requests_keep_the_role_changes_on_record(same_photo, team):  # noqa: F811
    app, _ = team
    other, _, _, _, predict, upload, _ = same_photo
    project = project_of(app.state.core, predict.split("/models/")[0].rsplit("/", 1)[1])

    def history():
        return store.metadata(project)[0].get("accessHistory", [])

    def send():
        answer = other.post(predict, files=upload)
        if answer.status_code != 200 or not answer.json().get("heatmapUrl"):
            pytest.fail(f"no map was given: {answer.status_code}")

    before = len(history())
    send()
    send()
    if len(history()) != before + 2:
        pytest.fail("the same photo, person and model were not noted once per request")
    # What 9,999 more of these requests leave behind, written at once: the role change is the oldest entry.
    note = history()[-1]
    with store.project_lock(project), photo_pages.connection(project) as db:
        current, _ = photo_pages.metadata(db)
        current["accessHistory"] = [dict(note, event="review_marker_role_changed")] + [note] * (LIMIT - 1)
        db.execute("UPDATE meta SET body=?", (json.dumps(current),))
    send()
    assert any(entry["event"] == "review_marker_role_changed" for entry in history())
