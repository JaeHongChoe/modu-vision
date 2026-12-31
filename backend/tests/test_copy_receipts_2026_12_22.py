"""Where the copy of a pass is, for whoever counts copies: the folder itself is asked, and one that cannot be asked is
not counted as empty. The receipt of the inspection follows the file."""
import os
import sqlite3

import pytest

from backend.api.v2 import decision_records, inspection, live_copies
from backend.tests.test_crosscheck_allowed_folders_2026_12_20 import isolated, local, shared  # noqa: F401  (fixtures)
from backend.tests.test_crosscheck_allowed_folders_round2_2026_12_22 import (  # noqa: F401  (fixtures)
    line, reject, sorted_pass, status_of_copy,
)
from backend.tests.test_crosscheck_paths import shade, until
from backend.tests.test_crosscheck_verdict import stored_evaluation_pass  # noqa: F401  (autouse fixture)
from backend.tests.test_pass_copy_place_2026_12_22 import receipt, staged


def counted(project, run):
    name = run.split("/")[-1]
    return live_copies.to_move(project, [f"{name}-1", f"{name}-2"], into_pass_folder=False)


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("case,state,still_there", [
    ("moved", ("moved", None), 0),
    ("taken on", ("missing", "not_in_pass_folder"), 0),
    ("pass folder away", ("missing", "pass_folder_missing"), None),   # not known
    ("output away", None, None),
])
def test_a_count_of_passes_in_the_folder_follows_the_copy_and_not_its_receipt(sorted_pass, case, state, still_there):  # noqa: F811
    api, project, run, share, _, _, copy = sorted_pass
    assert counted(project, run) == 1
    if case == "taken on":
        copy.unlink()
    elif case == "pass folder away":
        os.rename(copy.parent, share / "elsewhere")
    elif case == "output away":
        os.rename(share / "out", share / "elsewhere")
    reject(api, run, project)
    found = status_of_copy(project)
    assert found == state if state else found[0] == "failed", found
    assert counted(project, run) == still_there
    assert receipt(project, run) == (1, "불합격" if case == "moved" else "합격", None)  # it says where the file was seen last


def test_a_receipt_of_an_earlier_version_stays_unknown_and_is_listed(tmp_path):
    with decision_records.connection(tmp_path):
        pass
    with sqlite3.connect(":memory:") as db:
        db.execute("attach database ? as mes", (str(tmp_path / decision_records.FILE),))
        db.execute("create table snapshots(pid integer primary key, digest text, copied integer default 0)")
        db.executemany("insert into snapshots(pid,copied) values(?,?)", [(1, 1), (2, 0), (3, 1), (4, 1), (5, 0)])
        assert live_copies._unlisted(db, "run") == {1, 3, 4}
        live_copies.run_columns(db)
        # An empty label means that nothing was copied. An old receipt does not say that, so it is never given one.
        assert db.execute(f"select distinct {','.join(live_copies._RECEIPT)} from snapshots"
                          ).fetchall() == [(None,) * len(live_copies._RECEIPT)]
        live_copies.copied(db, 3, "", None)
        live_copies.copied(db, 4, "재검", "d.png")
        db.execute("update snapshots set copiedLabel='합격',copiedStage='.staged' where pid=5")   # planned, and the ledger was lost
        assert live_copies._unlisted(db, "run") == {1, 5}


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("stopped", [False, True])
def test_the_project_is_asked_after_the_copy_is_staged_and_before_it_appears(line, monkeypatch, stopped):  # noqa: F811
    _, project, run, share, _, _ = line
    asked, whole = [], inspection.watch_copy_label

    def look(*args, **kwargs):
        asked.append((len(staged(share)), len(list((share / "out" / "합격").glob("*.png")))))
        return "재검" if stopped else whole(*args, **kwargs)

    monkeypatch.setattr(inspection, "watch_copy_label", look)
    (share / "in" / "part.png").write_bytes(shade(200))
    until(lambda: receipt(project, run)[0] == 1)
    label = "재검" if stopped else "합격"
    # Once to choose the folder and once more under the locks of the publication (C5). A pass is asked about a third time
    # after its plan was stored, in the reservation that holds until the rename is done (AC1 of the cross-check of
    # 2026-12-23), and again when it goes on record, after its file has appeared.
    assert asked == [(1, 0), (1, 0)] + ([] if stopped else [(1, 0), (0, 1)]) and receipt(project, run) == (1, label, None)
    assert [path.parent.name for path in (share / "out").glob("*/*.png")] == [label]
    assert counted(project, run) == int(not stopped)


def test_two_connections_that_add_the_receipt_columns_at_once_both_go_on(tmp_path, monkeypatch):
    """The watch and a decision can both meet a run of an earlier version. Neither stops on the other's column."""
    with sqlite3.connect(tmp_path / "run.sqlite") as db:
        db.execute("create table snapshots(pid integer primary key, digest text, copied integer default 0)")
        db.commit()
        seen = live_copies._receipt_columns(db)
        live_copies.run_columns(db)
        monkeypatch.setattr(live_copies, "_receipt_columns", lambda db: seen)   # read before the other one wrote
        live_copies.run_columns(db)
        columns = [row[1] for row in db.execute("pragma table_info(snapshots)")]
    assert len(columns) == len(set(columns)) and set(live_copies._RECEIPT) <= set(columns)
