"""The ledger and the inspections are two files. A pass stands only while the ledger follows the file of its inspection
(``carried.follows``), and the start compares both by what people decided (``carried._lacks``, ``carried.index_gaps``). Both
have to stay quiet in ordinary work: a decision writes the two files in one step, yet they are read one after the other."""
import sqlite3
from contextlib import closing

import pytest

from backend.api.v2 import carried, decision_records, record_recovery, store
from backend.tests.test_carried_decisions import ledger, photo, run_id
from backend.tests.test_crosscheck_paths import until
from backend.tests.test_crosscheck_verdict_round5_2026_12_22 import first_pass
from backend.tests.test_crosscheck_verdict_round6_2026_12_22 import _restart
from backend.tests.test_crosscheck_verdict_second_2026_12_19 import reviewers  # noqa: F401
from backend.tests.test_record_recovery_2026_12_23 import key, lose
from backend.tests.test_team_server import team  # noqa: F401
from backend.tests.test_verdict_enumeration import _copy, _put_back

PASS, REVIEW, REJECT = "합격", "재검", "불합격"


def file_of(project, run):
    return store.v2_dir(project) / "inspections" / run_id(run) / "run.sqlite"


def follows(project, run, **how):
    with decision_records.connection(store.v2_dir(project)) as db:
        return carried.follows(project, run_id(run), db, **how)


def test_a_file_that_is_being_written_answers_carefully_and_asks_for_no_comparison(reviewers):  # noqa: F811
    api, _, base, project = reviewers
    run, _ = first_pass(api, base)
    with closing(sqlite3.connect(file_of(project, run))) as writer:
        writer.execute("begin exclusive")
        # It cannot be read now and nobody waits here, so its pass stands for nobody. A page waits after this and asks again
        # (``record_wait.later``).
        assert follows(project, run) == record_recovery.UNAVAILABLE and carried.ready(project)
        writer.rollback()
    assert follows(project, run) is None and ledger(api, base)[key(run)]["verdict"] == PASS


def test_a_decision_between_the_two_readings_is_looked_at_again(reviewers, monkeypatch):  # noqa: F811
    api, _, base, project = reviewers
    run, _ = first_pass(api, base)
    real, seen = carried._own_marks, []

    def earlier(db):
        """The first reading of the file is from before the decision that the ledger already has."""
        seen.append(1)
        mark, began, first = real(db)
        return ("before", began, first) if len(seen) == 1 else (mark, began, first)
    monkeypatch.setattr(carried, "_own_marks", earlier)
    assert follows(project, run, waits=(.01,)) is None and len(seen) == 2
    assert carried.ready(project) and not carried._behind.get(carried._key(project))


def test_a_ledger_that_was_put_back_is_compared_while_the_server_runs(reviewers):  # noqa: F811
    api, _, base, project = reviewers
    run, summary = first_pass(api, base)
    path = store.v2_dir(project) / decision_records.FILE
    saved = _copy(path)
    api.post(f"{run}/photos/1/decision", json=dict(decision="NG", revision=1, policyRevision=summary["policyRevision"],
                                                   override=True)).raise_for_status()
    _put_back(saved, path)
    saved.close()
    assert ledger(api, base)[key(run)]["verdict"] == REVIEW   # held at once
    until(lambda: ledger(api, base)[key(run)]["verdict"] == REJECT, 20)   # and read again without a restart
    assert follows(project, run) is None


def test_a_difference_that_stays_asks_for_one_comparison(reviewers, monkeypatch):  # noqa: F811
    api, _, base, project = reviewers
    run, _ = first_pass(api, base)
    with decision_records.connection(store.v2_dir(project)) as db:
        db.execute("update mes.carry_runs set mark='another' where run=?", (run_id(run),))
    assert follows(project, run) == record_recovery.BEHIND and not carried.ready(project)
    with carried._guard:
        carried._built.add(carried._key(project))   # it was compared, and the difference is still there
    assert follows(project, run) == record_recovery.BEHIND and carried.ready(project)


@pytest.mark.parametrize("lost", ["the ledger, the index and the trends", "the pixels of the index"])
def test_the_start_reads_only_the_inspection_that_differs(reviewers, monkeypatch, lost):  # noqa: F811
    api, _, base, project = reviewers
    runs = [first_pass(api, base)[0] for _ in range(3)]
    if "ledger" in lost:
        lose(project, key(runs[1]), index=True, facts=True)
    else:
        with decision_records.connection(store.v2_dir(project)) as db:
            db.execute("update mes.photo_decisions set pixels=? where run=?", ("0" * 64, run_id(runs[1])))
    real, read = carried._reread, []
    monkeypatch.setattr(carried, "_reread", lambda project, root, state: read.append(root.name) or real(project, root, state))
    _restart(project)
    assert read == [run_id(runs[1])]
    assert photo(api, runs[1])["decision"] == "OK" and ledger(api, base)[key(runs[1])]["verdict"] == PASS
    read.clear()
    _restart(project)
    assert read == []
