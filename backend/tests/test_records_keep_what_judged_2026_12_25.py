"""What judged a photo stays with its record: the model files (``modelFingerprint``) and the designation. Every path of this
branch that writes a record anew keeps them: a person's act and its undo, the first start after an update, and a ledger that
is made again from the inspections. Without them the pass would become a re-check (``model_files_unconfirmed``)."""
import json
from types import SimpleNamespace

import pytest

from backend.api.v2 import carried, decision_records, inspection, store
from backend.tests import test_crosscheck_verdict as stand
from backend.tests.test_carried_decisions import ledger, photo
from backend.tests.test_crosscheck_verdict import stored_evaluation_pass  # noqa: F401  (autouse fixture)
from backend.tests.test_crosscheck_verdict_round6_2026_12_22 import _restart
from backend.tests.test_crosscheck_verdict_second_2026_12_19 import reviewers  # noqa: F401
from backend.tests.test_line_dispute_2026_12_24 import Line
from backend.tests.test_one_verdict_at_every_exit import Case
from backend.tests.test_team_server import team  # noqa: F401  (fixture)

pytestmark = pytest.mark.usefixtures("opened_release")

PASS, REVIEW, REJECT = "합격", "재검", "불합격"
FILES = "f" * 64


@pytest.fixture
def case(reviewers, monkeypatch):  # noqa: F811
    return Case(reviewers, monkeypatch)


def judged(case, name):
    """All that the stored record says of its judging."""
    with decision_records.connection(store.v2_dir(case.project)) as db:
        record = json.loads(db.execute("select body from mes.decisions where id=?", (name,)).fetchone()[0])
    return {key: record.get(key) for key in ("modelFingerprint", "designationRevision", "passBasis", "receivedAt")}


def the_ledger_is_lost(project):
    assert carried.idle(30)
    path = store.v2_dir(project) / decision_records.FILE
    for file in path.parent.glob(path.name + "*"):
        file.unlink()
    _restart(project)


def test_a_photo_keeps_what_judged_it(case):
    case.automatic()
    verdict = lambda: ledger(case.api, case.base)[case.id]["verdict"]  # noqa: E731
    first = judged(case, case.id)
    assert first["passBasis"]["modelFingerprint"] and first["passBasis"]["designationRevision"] is not None
    assert first["passBasis"]["receivedAt"] == first["receivedAt"] and verdict() == PASS

    def kept(expected):
        assert judged(case, case.id) == first and verdict() == expected
        _restart(case.project, upgrade=True, service=True)
        assert judged(case, case.id) == first and verdict() == expected

    kept(PASS)
    row = photo(case.api, case.run)
    stand.decide(case.api, case.run, case.summary, 1, "NG", row["decisionRevision"], override=True).raise_for_status()
    kept(REJECT)
    case.api.delete(case.run + "/photos/1/decision", params=dict(
        revision=photo(case.api, case.run)["decisionRevision"], policyRevision=case.summary["policyRevision"])).raise_for_status()
    kept(verdict())   # what the undo gives is the matter of other tests
    the_ledger_is_lost(case.project)
    kept(verdict())


def test_a_line_record_keeps_what_judged_it(case):
    with case.monkeypatch.context() as patch:
        real = inspection.freeze_policy
        patch.setattr(inspection, "freeze_policy", lambda *args, **more: dict(real(*args, **more), modelFingerprint=FILES))
        line = Line(SimpleNamespace(manager=case.api, first=case.api, second=case.other, base=case.base, project=case.project,
                                    monkeypatch=case.monkeypatch))
    first = judged(case, line.id)
    assert first["modelFingerprint"] == FILES and first["designationRevision"] is not None
    for story in ((), (("first", "OK"),), (("first", None),), (("second", "NG"),)):
        line.tell(*story)
        assert judged(case, line.id) == first
        _restart(case.project, upgrade=True, service=True)
        assert judged(case, line.id) == first
