"""Acceptance review: the server clock jumps forward and back during a session, a sample check and an alert retry.

A clock that jumps forward makes waits end early; that direction fails safe here (a session ends, an audit is
overdue, a retry runs at once). A clock that jumps back used to make every wall-clock limit run that much longer:
a session outlived its limits, an overdue sample check stayed open and automatic passes continued, and a failed
delivery to the line system waited out the jump before its next attempt. Each case below jumps the clock both ways.
"""
import json

import pytest

from backend.api.v2 import decision_records as ledger
from backend.api.v2 import field_evidence as evidence
from backend.engine.shared_accounts import AccountStore, SessionUnavailable
from backend.tests.test_field_evidence import config, confirm, inspect, seed_catches

START = 1_800_000_000.0
PASSWORD = "fixture-password-123"


def test_a_session_ends_when_the_clock_jumps_past_its_limit_or_back_behind_its_last_use(tmp_path):
    store = AccountStore(tmp_path / "accounts.sqlite")
    clock = [START]
    store.now = lambda: clock[0]
    store.bootstrap("admin", PASSWORD)

    def session():
        return store.login("admin", PASSWORD, ttl_seconds=3600, absolute_seconds=8 * 3600)["token"]

    token = session()
    clock[0] += 9 * 3600  # forward past the absolute limit
    with pytest.raises(SessionUnavailable) as ended:
        store.authenticate(token)
    assert ended.value.reason == "absolute"

    token = session()
    clock[0] -= 60  # a small correction keeps the session
    assert store.authenticate(token)["username"] == "admin"
    clock[0] -= 86400  # a day back: the stored limits would now run a day longer
    with pytest.raises(SessionUnavailable) as ended:
        store.authenticate(token)
    assert ended.value.reason == "ended"
    assert store.authenticate(session())["username"] == "admin"  # signing in again works on the new clock


@pytest.mark.usefixtures("opened_release")
def test_a_sample_check_deadline_is_overdue_when_the_clock_jumps_either_way(tmp_path):
    import time

    cfg = config(n=58)
    with ledger.connection(tmp_path) as db:
        seed_catches(db, cfg, 96)
        confirm(db, inspect(db, cfg, "000"), "NG")
        assert not evidence.permission(cfg, evidence.read(db, cfg["key"]))["reviewAllNormal"]
        pending = inspect(db, cfg, "001", passed=True)  # an automatic pass drawn for a human sample check
        assert pending["fieldAssignment"]["stream"] == "audit"
        totals = evidence.read(db, cfg["key"])
    deadline, now = totals["pendingDeadline"], time.time()
    assert deadline and deadline > now
    assert not evidence.permission(cfg, totals, at=now)["reviewAllNormal"]
    forward = evidence.permission(cfg, totals, at=deadline + 1)
    assert forward["reason"] == "overdue_audit" and forward["reviewAllNormal"]
    back = evidence.permission(cfg, totals, at=now - 3 * 86400)
    assert back["reason"] == "overdue_audit" and back["reviewAllNormal"], back


@pytest.fixture
def clock(monkeypatch):
    now = [START]
    monkeypatch.setattr(ledger.time, "time", lambda: now[0])
    return now


def test_a_failed_delivery_to_the_line_system_is_retried_after_the_clock_jumps_either_way(tmp_path, clock,
                                                                                        monkeypatch):
    from backend import webhook_transport

    answers, sent = [500, 200, 500, 200], []

    def post(url, payload, headers):
        sent.append(json.loads(payload)["decisionId"])
        return answers[len(sent) - 1]

    monkeypatch.setattr(webhook_transport, "post", post)
    with ledger.connection(tmp_path) as db:
        db.execute("insert into mes.hook values(1,?,?)", ("https://203.0.113.10/mes", "signing-key"))
        ledger.save(db, dict(decisionId="back", time="2027-01-15T00:00:00+00:00", reasons=[]))
    ledger._deliver_one(tmp_path)  # fails: the next attempt is due in two seconds
    clock[0] -= 86400  # a day back
    ledger._deliver_one(tmp_path)
    assert sent == ["back", "back"], sent

    with ledger.connection(tmp_path) as db:
        ledger.save(db, dict(decisionId="forward", time="2027-01-15T00:00:01+00:00", reasons=[]))
    ledger._deliver_one(tmp_path)
    clock[0] += 10 * 86400  # ten days forward
    ledger._deliver_one(tmp_path)
    assert sent[2:] == ["forward", "forward"], sent
    with ledger.connection(tmp_path) as db:
        assert db.execute("select count(*) from mes.outbox").fetchone() == (0,)


def test_an_alert_retry_round_is_not_held_back_by_a_clock_that_went_back(tmp_path, clock):
    from backend.api.v2 import alert_mail

    with ledger.connection(tmp_path) as db:
        db.execute("insert into mes.hook values(1,?,?)", ("https://203.0.113.10/mes", "signing-key"))
        body = json.dumps({"type": "disk_nearly_full", "time": "2027-01-15T00:00:00+00:00"})
        db.execute("insert into mes.failed_alerts values(?,?,?,?,?)", (7, "disk_nearly_full", body,
                                                                       "2027-01-15T00:00:00+00:00", 3))
        db.execute("insert into mes.alert_first_failure values(?,?)", (7, START - 7200))
        db.execute("insert into mes.alert_round_start values(?,?)", (7, START))
        ledger.readmit_alerts(db, START + 600)  # the hourly round is not due yet
        assert db.execute("select count(*) from mes.outbox").fetchone() == (0,)
        ledger.readmit_alerts(db, START - 3 * 3600)  # three hours back: the round started "in the future"
        assert db.execute("select id from mes.outbox").fetchall() == [(7,)]
        # The mail copy of the same round follows the same rule.
        db.execute("insert into mes.mail_route values(1,?,?,?)", (json.dumps(["ops@example.invalid"]), "admin", None))
        db.execute("insert into mes.mail_failed values(?,?,?,?,?)", (8, "disk_nearly_full", body,
                                                                     "2027-01-15T00:00:00+00:00", 3))
        db.execute("insert into mes.mail_first_failure values(?,?)", (8, START - 7200))
        db.execute("insert into mes.mail_round_start values(?,?)", (8, START))
        alert_mail.readmit(db, START - 3 * 3600)
        assert db.execute("select id from mes.mail_outbox").fetchall() == [(8,)]
