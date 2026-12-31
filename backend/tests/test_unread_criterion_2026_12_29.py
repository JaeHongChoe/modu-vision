"""An inspection whose model cannot tell what its passes rest on, because its record does not open at that moment: nothing
of this model passes then, and the inspection asks again while it goes on."""
import json
import sqlite3
from contextlib import closing

import pytest

from backend.api.v2 import inspection
from backend.api.v2.errors import NotKnownYet
from backend.tests.test_api_v2 import server  # noqa: F401  (fixture)
from backend.tests.test_crosscheck_verdict import (  # noqa: F401  (stored_evaluation_pass is a fixture)
    _STORED_EVALUATION_PASSES, goodbad, model_pass, rows, stand_in, stored_evaluation_pass, terminal, upload,
)

pytestmark = pytest.mark.usefixtures("opened_release")

CRITERION = dict(reviewThreshold=.8, normalLabel="OK", automaticPassSuspended=False,
                 passCriterion=dict(rule="stored_evaluation"))
BUSY = OSError(24, "Too many open files")
HELD, PASS, REJECT = ("REVIEW", "pass_candidate_held", None), ("OK", None, None), ("NG", None, None)


def inspected(server, monkeypatch, *answers):  # noqa: F811
    """One inspection by an operating model whose evaluation lets it pass by itself. ``answers``: what comes of reading its
    criterion, one after the other, and the last one from then on."""
    app, api = server
    _, base, project = goodbad(app, api, "검사 기준")
    stand_in(monkeypatch, model_pass)
    _STORED_EVALUATION_PASSES["on"] = True
    asked = []

    def criterion(_, model, state):
        asked.append(model)
        answer = answers[min(len(asked), len(answers)) - 1]
        if isinstance(answer, Exception):
            raise answer
        return dict(answer)

    monkeypatch.setattr(inspection, "policy_view", criterion)
    run = upload(api, base, ["1.png", "2.png", "ng.png"])
    terminal(api, run)
    with closing(sqlite3.connect(inspection.home(project) / run.rsplit("/", 1)[1] / "run.sqlite")) as db:
        kept = json.loads(db.execute("select spec from run").fetchone()[0])
    return rows(api, run), len(asked), kept


def test_a_model_whose_criterion_is_read_passes(server, monkeypatch):  # noqa: F811
    found, asked, kept = inspected(server, monkeypatch, CRITERION)
    assert found == {"1.png": PASS, "2.png": PASS, "ng.png": REJECT}
    assert asked == 1 and kept["policy"] == CRITERION and "policyPending" not in kept


@pytest.mark.parametrize("answers", [[BUSY], [ValueError("damaged"), NotKnownYet(None)]], ids=["never", "not known yet"])
def test_nothing_passes_while_the_criterion_cannot_be_read(server, monkeypatch, answers):  # noqa: F811
    found, asked, kept = inspected(server, monkeypatch, *answers)
    assert found == {"1.png": HELD, "2.png": HELD, "ng.png": REJECT}
    assert asked == 2   # at the start and with the first photo; then only after some seconds
    assert kept["policy"] is None and kept["policyPending"]


def test_the_criterion_is_asked_for_again_while_photos_come(server, monkeypatch):  # noqa: F811
    found, asked, kept = inspected(server, monkeypatch, BUSY, CRITERION)
    assert found == {"1.png": PASS, "2.png": PASS, "ng.png": REJECT}
    assert asked == 2 and kept["policy"] == CRITERION and "policyPending" not in kept
