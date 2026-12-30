"""R741: a waiting receipt alone cannot tell which side of the rename met a writer."""
from contextlib import closing
import sqlite3
from threading import get_ident

import pytest

from backend.api.v2 import decision_records, inspection, live_copies, record_wait, store
from backend.tests.test_copy_folders_follow_2026_12_23 import (
    PASS, REVIEW, finish_retry, floor, stored_evaluation_pass, team,  # noqa: F401
)


@pytest.mark.parametrize("kind", ["watch", "sorted"])
@pytest.mark.parametrize("when", ["before", "after"])
def test_a_blocked_copy_is_reconciled_in_the_next_round(floor, monkeypatch, kind, when):  # noqa: F811
    part = floor.copied(kind)
    floor.say(part, "OK")
    floor.check(part, PASS)
    directory = store.v2_dir(floor.project)
    root = inspection.home(floor.project) / part.id
    before = when == "before"
    path = directory / decision_records.FILE if before else root / "run.sqlite"
    step = "_settle_file" if before else "_replaced"
    original = getattr(live_copies, step)
    refused = []

    def held(project, row, *args, **kwargs):
        if row["run"] != part.id:
            return original(project, row, *args, **kwargs)
        with closing(sqlite3.connect(path)) as writer, monkeypatch.context() as patch:
            writer.execute("begin exclusive")
            # Force the mover's budget to expire here. Do not shorten a page's wait.
            if before:
                seconds, owner = record_wait.seconds, get_ident()
                patch.setattr(record_wait, "seconds",
                              lambda folder, limit: 0 if get_ident() == owner else seconds(folder, limit))
            else:
                patch.setattr(live_copies._asking, "read_until", 0)
            try:
                return original(project, row, *args, **kwargs)
            except sqlite3.OperationalError as exc:
                refused.append(exc.sqlite_errorcode)
                raise

    with monkeypatch.context() as patch:
        patch.setattr(live_copies, step, held)
        floor.say(part, None)
        live_copies.settle(floor.project, wait=None, join=True)
    assert refused and set(refused) == {sqlite3.SQLITE_BUSY}
    assert floor.said(part) == REVIEW
    assert floor.files(part.run) == [(part.pid, PASS if before else REVIEW)]
    assert floor.issues() == (0, 1, [("waiting", PASS, REVIEW)])
    issues = floor.api.get(floor.base + "/operations-status").raise_for_status().json()["passCopyIssues"]
    assert issues["inPassFolder"] == 1
    # Advance just this project's due time. Use the service loop's selection,
    # without another decision, a manual move, or a full comparison at startup.
    live_copies._retry_at.pop(str(directory), None)
    finish_retry(floor.project)
    floor.check(part, REVIEW)
