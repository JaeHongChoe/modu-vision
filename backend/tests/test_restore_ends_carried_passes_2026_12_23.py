"""A backup can hold a pass that an earlier version carried from one record to another. No pass is carried any more
(C1), so the first start after the restore shows each of them as a re-check with the reason ``carried_pass_ended``.
The backup, the restore and both servers are the real ones; only the model's answer is a stand-in."""
from contextlib import closing
import json
import sqlite3

import pytest

from backend import team_restore
from backend.api.v2 import carried, decision_records, store
from backend.tests.test_carried_decisions import as_an_earlier_release_answered, ledger, photo, run_id
from backend.tests.test_crosscheck_verdict import decide, goodbad, held_pass, passed, stand_in, terminal, upload
from backend.tests.test_crosscheck_verdict_round6_2026_12_22 import infer
from backend.tests.test_server_care_2026_12_22 import ORIGIN, backed_up, server, signed_in, units  # noqa: F401

pytestmark = pytest.mark.usefixtures("opened_release")


def stored(root, project, *wanted):
    """What the ledger file of a data folder says, read without the server."""
    path = next((root / "projects").glob(f"*{project['id']}/v2")) / decision_records.FILE
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        rows = {key: json.loads(body) for key, body in db.execute("select id,body from decisions")}
        followed = db.execute("select count(*) from carry_runs").fetchone()[0]
    return [rows[key]["verdict"] for key in wanted], followed


# The ledger's version says which release compared it last. "present": even a backup that claims to be compared by this
# release is read again, because a restore trusts nothing that is derived from the inspections.
@pytest.mark.parametrize("compared_by", ["earlier", "present"])
def test_the_first_start_after_a_restore_ends_the_passes_an_earlier_version_carried(server, monkeypatch, tmp_path,  # noqa: F811
                                                                                    compared_by):
    from backend.team_server import make_app

    app, admin, data = server
    pid, base, project = goodbad(app.state.core, admin, "이어받은 합격이 든 백업")
    stand_in(monkeypatch, held_pass)
    with monkeypatch.context() as earlier:
        as_an_earlier_release_answered(earlier)
        first = upload(admin, base, ["part.png"])
        decide(admin, first, terminal(admin, first), 1, "OK", 0).raise_for_status()
        copy = upload(admin, base, ["part.png"])
        terminal(admin, copy)
        line = infer(admin, base)("the-part", "part.png")
        assert passed(admin, copy) == 1 and photo(admin, copy)["decisionSourceRun"] == run_id(first)
        assert line["verdict"] == "합격" and line["decisionSourceRun"] == run_id(first)
        assert carried.idle(30)
    own, repeat, answer = run_id(first) + "-1", run_id(copy) + "-1", line["decisionId"]
    with decision_records.connection(store.v2_dir(project)) as db:
        saved = json.loads(db.execute("select body from mes.decisions where id=?", (answer,)).fetchone()[0])
        assert saved["carriedDecision"]["sourceRun"] == run_id(first)
    if compared_by == "earlier":
        with decision_records.connection(store.v2_dir(project)) as db:
            db.execute("update mes.carry_index set version=version-1 where id=1")
    made = backed_up(data)

    target = tmp_path / "restored"
    team_restore.restore(target, made)
    # The restore itself changes no verdict. It takes away what says that the records were compared.
    assert stored(data, project, own, repeat, answer) == (["합격", "합격", "합격"], 2)
    assert stored(target, project, own, repeat, answer) == (["합격", "합격", "합격"], 0)

    dist = tmp_path / "dist"
    monkeypatch.setenv("VISION_AI_STUDIO_USER_DATA_DIR", str(target / "state"))  # as the restored service has it
    again = signed_in(make_app(target, dist, ORIGIN), "admin")
    records = ledger(again, base)
    # A photo also says that its evidence changed; the reason comes after that.
    assert (records[repeat]["verdict"], records[repeat]["reasons"][-1]) == ("재검", "carried_pass_ended")
    assert (records[answer]["verdict"], records[answer]["reasons"]) == ("재검", ["carried_pass_ended"])
    row = photo(again, copy)
    assert passed(again, copy) == 0 and row["needsReview"] and row["returnedFor"] == "carried_pass_ended", row
    # The pass a person gave to that photo itself is not a carried one.
    assert records[own]["verdict"] == "합격" and passed(again, first) == 1
    status = again.get(base + "/operations-status").raise_for_status().json()
    assert status["returnedInheritedDecisions"]["count"] == 1
    assert carried.idle(30)
    assert stored(target, project, own, repeat, answer) == (["합격", "재검", "재검"], 2)
