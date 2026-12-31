"""One damaged root page at a time, through both approval routes in the shipped release."""
from contextlib import closing
import sqlite3

import pytest

from backend.api.v2 import decision_records
from backend.tests import test_crosscheck_notices_2026_12_30 as reading
from backend.tests import test_one_verdict_at_every_exit as exits
from backend.tests.test_crosscheck_notices_2026_12_30 import at_rest  # noqa: F401
from backend.tests.test_crosscheck_verdict import goodbad, held_pass, stand_in
from backend.tests.test_team_assistant import session  # noqa: F401
from backend.tests.test_team_server import team  # noqa: F401


def _remove(case, session, route):
    if route == "page":
        shown = reading.seen_before(case)
        response = reading._confirmed(case, shown)
        assert response.status_code < 500, response.status_code
        return shown, response.json().get("message") if response.status_code != 200 else None
    rid, card = reading._card(session, case)
    end = reading._approve(session, rid, card)
    assert end.get("status", 200) < 500, end.get("status")
    return card["target"]["removal"], end["text"] if end["type"] == "error" else None


@pytest.mark.parametrize("route", ["page", "assistant"])
@pytest.mark.parametrize("receiver", ["off", "on"])
def test_each_ledger_table(at_rest, session, monkeypatch, route, receiver):  # noqa: F811
    app, api = session
    stand_in(monkeypatch, held_pass)
    make = reading._owed_with_receiver if receiver == "on" else reading.owed_without_receiver
    failures = []
    tables = []
    # Discover the actual installed tables, including SQLite's sequence and tables
    # created on first use. A different project for every destructive approval.
    while True:
        _, base, project = goodbad(app.state.core, api, "삭제 확인")
        case = make(exits.Case((api, None, base, project), monkeypatch))
        if not tables:
            with closing(sqlite3.connect(case.receiver.directory / decision_records.FILE)) as db:
                tables = [row[0] for row in db.execute(
                    "select name from sqlite_master where type='table' and rootpage>0 order by name desc")]
            print(route, receiver, "tables", len(tables), flush=True)
        table = tables.pop()
        reading._page(case, table)
        try:
            shown, refusal = _remove(case, session, route)
            words = [n["verdict"] for n in reading.told(case)]
            assert words in ([exits.PASS], [exits.PASS, exits.REJECT]), words
            if refusal is not None:
                assert case.root.exists() and ("승인" in refusal or "해제" in refusal), refusal
                assert len(words) == 1, "already delivered"
                print(route, receiver, table, "refused", refusal, flush=True)
            else:
                assert not case.root.exists()
                record = reading.recorded(case)
                if len(words) == 1:
                    if table in ("notice_pass_due", "decisions", "hook"):
                        assert shown["undeliveredCorrections"] is record["undeliveredCorrections"] is None
                    else:
                        assert case.id in shown["correctionIds"] and case.id in record["correctionIds"]
                    assert receiver == "off" or not table.startswith("mail_"), "mail blocked a correction"
                else:
                    assert receiver == "on"
        except Exception as exc:
            failures.append((table, type(exc).__name__, str(exc)[:240]))
            print(route, receiver, failures[-1], flush=True)
        if not tables:
            break
    assert not failures, failures


def test_known_correction_survives_a_failure_after_the_preview(at_rest, session, monkeypatch):  # noqa: F811
    """An unexpected failure after a healthy preview cannot spend an unapproved correction."""
    app, api = session
    stand_in(monkeypatch, held_pass)
    _, base, project = goodbad(app.state.core, api, "정정 통보 확인")
    case = reading._owed_with_receiver(exits.Case((api, None, base, project), monkeypatch))
    shown = reading.seen_before(case)
    assert shown["undeliveredCorrections"] == 0 and not shown["correctionIds"]

    def unavailable(*args):
        raise sqlite3.DatabaseError("unavailable")

    with monkeypatch.context() as patch:
        patch.setattr(decision_records, "_queue_corrections", unavailable)
        refused = reading._confirmed(case, shown)
    assert refused.status_code == 409 and "서버 관리자" in refused.json()["message"]
    assert refused.json()["details"]["models"] == shown["models"] and case.root.exists()

    case.receiver.status = 503
    rid, card = reading._card(session, case)
    end = reading._approve(session, rid, card)
    answer = reading._confirmed(case, reading.seen_before(case))
    assert answer.json()["code"] == "corrections_pending"
    assert end["status"] == 409 and end["text"] == answer.json()["message"]
