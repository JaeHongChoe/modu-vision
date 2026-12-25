"""Two sentences of the manual that had no test of their own. ``administrator.md`` on the per-verdict copies an earlier version
made without noting where: the server moves no file it has no receipt of, at the update or later, and shows the pass folder
that no record knows. ``limits.md``, item 10: a reject taken over from another inspection ends with that reject. The other
sentences have theirs in the files that section 26 of ``docs/rebuild/verdictout-report-2026-12-23.md`` names."""
import pytest

from backend.api.v2 import carried, decision_records, inspection, live_copies, store
from backend.tests.test_carried_decisions import ledger, photo, run_id
from backend.tests.test_copy_folders_follow_2026_12_23 import PASS, REJECT, floor, folders  # noqa: F401  (fixture)
from backend.tests.test_crosscheck_verdict import (  # noqa: F401  (stored_evaluation_pass: autouse fixture)
    decide, held_pass, stand_in, stored_evaluation_pass, terminal, upload,
)
from backend.tests.test_crosscheck_verdict_round6_2026_12_22 import _restart
from backend.tests.test_crosscheck_verdict_second_2026_12_19 import reviewers  # noqa: F401  (fixture)
from backend.tests.test_join_copy_folders_2026_12_23 import a_start, findings
from backend.tests.test_team_server import team  # noqa: F401  (fixture)


def as_made_by_an_earlier_version(floor, part):  # noqa: F811
    """Neither the inspection nor the ledger says that this copy was made."""
    with inspection.connection(inspection.home(floor.project) / part.id) as db:
        db.execute("drop table export_copies")
        db.commit()
    with decision_records.connection(store.v2_dir(floor.project)) as db:
        db.execute("delete from mes.copy_files")


@pytest.mark.parametrize("named", [True, False], ids=["as the product names it", "renamed by a person"])
def test_a_per_verdict_copy_without_a_receipt_is_shown_and_never_moved(floor, named):  # noqa: F811
    part = floor.copied("sorted")
    floor.say(part, "OK")
    floor.check(part, PASS)
    as_made_by_an_earlier_version(floor, part)
    if not named:
        copy, = (path for path in floor.out.iterdir() if path.is_dir() and not path.name.startswith("."))
        copy.rename(floor.out / "보관")
    _restart(floor.project, upgrade=True)
    for word, record in ((None, PASS), ("NG", REJECT)):
        if word:
            floor.say(part, word)
        a_start(floor.project)
        live_copies.settle(floor.project, wait=None, join=True)
        assert floor.said(part) == record and folders(floor) == [PASS]
        shown = [(item["state"], item["run"], item["file"].rsplit("/", 1)[1]) for item in findings(floor)]
        assert shown == ([("unlisted", "", PASS)] if named else [])


@pytest.mark.parametrize("word", [None, "OK"], ids=["taken back", "changed to good"])
def test_a_reject_taken_over_from_another_inspection_ends_with_it_and_leaves_no_pass(reviewers, monkeypatch, word):  # noqa: F811
    api, _, base, project = reviewers
    stand_in(monkeypatch, held_pass)
    first = upload(api, base, ["part.png"])
    summary = terminal(api, first)
    decide(api, first, summary, 1, "NG", 0).raise_for_status()
    later = upload(api, base, ["part.png"])
    terminal(api, later)
    row = photo(api, later)
    assert (row["decision"], row["decisionSourceRun"]) == ("NG", run_id(first))
    if word:
        decide(api, first, summary, 1, word, 1, override=True, visibleMs=600).raise_for_status()
    else:
        api.delete(first + "/photos/1/decision", params=dict(revision=1, policyRevision=summary["policyRevision"])).raise_for_status()
    for start in (False, True):
        if start:
            _restart(project, upgrade=True, service=True)
        assert carried.idle(30)
        row = photo(api, later)
        assert (row["decision"], row["verdict"]) == (None, "REVIEW"), row
        assert ledger(api, base)[run_id(later) + "-1"]["verdict"] == "재검"
