"""Third security review, branch fx-verdictout-1: what a decision notice tells its receiver, and what the live copy
holds while it writes to the output folder.

A strict xfail is an open finding; its last assertion states the safe behaviour. Without the branch's code the file is
skipped. Nothing is sent: the transport is a stand-in. The report is
docs/rebuild/review-security-third-open-branches-2026-12-22.md.
"""
import json
import sqlite3
from contextlib import closing

import pytest

pytest.importorskip("backend.api.v2.copy_verdict")

from backend.api.v2 import decision_records, inspection, store  # noqa: E402
from backend.tests.test_api_v2 import server  # noqa: E402,F401  (fixture)
from backend.tests.test_crosscheck_paths import until, watching  # noqa: E402,F401  (fixture)
from backend.tests.test_crosscheck_verdict_second_2026_12_19 import reviewers  # noqa: E402,F401  (fixture)
from backend.tests.test_team_server import team  # noqa: E402,F401  (fixture)
from backend.tests.test_waiting_pass_outputs_2026_12_22 import (  # noqa: E402,F401  (fixture)
    first_pass, percent, receiver, second_person)


def test_a_notice_does_not_name_the_people_or_their_viewing_time(reviewers, receiver):  # noqa: F811
    api, other, base, _ = reviewers
    percent(api, base, 100)
    run, _ = first_pass(api, base)
    second_person(other, base, run)
    receiver.deliver()
    decided = [notice for notice in receiver.sent if notice.get("humanVerdict")]
    assert decided, receiver.sent
    told = {key for notice in decided for act in notice.get("overrideHistory") or []
            for key in ("actor", "note", "visibleMs") if act.get(key) is not None}
    assert not told, (sorted(told), json.dumps(decided[-1]["overrideHistory"], ensure_ascii=False))


@pytest.mark.xfail(strict=True, reason="SB-fx-verdictout-1-2: trunk task after group 3")
def test_the_ledger_is_free_while_the_output_folder_is_used(watching, monkeypatch):  # noqa: F811
    _, _, project, start, drop, copies = watching
    ledger, free, real = store.v2_dir(project) / decision_records.FILE, [], inspection.copy_photo_name

    def in_the_output_folder(*args):
        """Stands for a network folder that takes its time: can another request write a decision meanwhile?"""
        with closing(sqlite3.connect(ledger, timeout=.2, isolation_level=None)) as db:
            try:
                db.execute("begin immediate")
                db.execute("rollback")
                free.append(True)
            except sqlite3.OperationalError:
                free.append(False)
        return real(*args)

    monkeypatch.setattr(inspection, "copy_photo_name", in_the_output_folder)
    start()
    drop("part.png", 200)
    until(copies)
    assert free and all(free), free
