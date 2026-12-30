"""One damaged byte in the ledger file keeps no other notice from its receiver (``unread_notices``, ``notice_follow``)."""
from __future__ import annotations

import json
import sqlite3
import time
from types import SimpleNamespace

import pytest

from backend.api.v2 import alert_mail, decision_records, notice_follow, store
from backend.tests.test_alert_mail import address, project, relay  # noqa: F401  (fixtures)
from backend.tests.test_api_v2 import server  # noqa: F401  (fixture)
from backend.tests.test_carried_decisions import ledger
from backend.tests.test_crosscheck_verdict import terminal, upload
from backend.tests.test_crosscheck_verdict_second_2026_12_19 import line, reviewers  # noqa: F401  (fixtures)
from backend.tests.test_notice_follow_2026_12_23 import PERSON, announced, drain, told, waiting
from backend.tests.test_one_verdict_at_every_exit import PASS, REJECT, REVIEW, Case
from backend.tests.test_record_recovery_2026_12_23 import answer, damage_live, key, spoil
from backend.tests.test_team_server import team  # noqa: F401  (fixture)

DAMAGE = dict(
    cut=lambda raw: raw[:len(raw) // 2],
    byte=lambda raw: raw.replace(b'"', b"\xff", 1),
    name=lambda raw: raw.replace(b'"name": "', b'"name": "\xff', 1),
    number=lambda raw: raw.replace(b'"decisionId": "', b'"decisionId": "x', 1),
    field=lambda raw: raw.replace(b'"decisionId"', b'"decisionIe"', 1),
)


def photos(reviewers, monkeypatch, count):
    """An inspection of different pictures, whose first notices are all with the receiver."""
    monkeypatch.setattr(notice_follow, "ROLL_SECONDS", 0)
    case = Case(reviewers, monkeypatch)
    case.run = upload(case.api, case.base, [f"part-{number}.png" for number in range(count)])
    terminal(case.api, case.run)
    drain(case)
    return case


def say(case, pid, verdict):
    answer(case.api, case.run, verdict, pid, visibleMs=700).raise_for_status()


def heard(case, pid):
    return told(SimpleNamespace(receiver=case.receiver, record_id=key(case.run, pid)))


def spoiled(directory, table, oid, damage):
    """Damage the stored text of one entry. Returns the bytes that are stored then."""
    with decision_records.connection(directory) as db:
        raw, = db.execute(f"select cast(body as blob) from mes.{table} where id=?", (oid,)).fetchone()
        assert damage(raw) != raw
        db.execute(f"update mes.{table} set body=cast(? as text),due=0 where id=?", (damage(raw), oid))
        db.execute(f"update mes.{table} set due=0")
    return damage(raw)


def kept(directory, oid, channel="webhook"):
    with decision_records.connection(directory) as db:
        return db.execute("select cast(body as blob) from mes.unread_notices where id=? and channel=?", (oid, channel)).fetchone()[0]


def queued(case):
    with decision_records.connection(case.receiver.directory) as db:
        return [oid for oid, in db.execute("select id from mes.outbox order by id")]


def overview(case):
    return case.api.get(case.base + "/operations-status").raise_for_status().json()["unreadNotices"]


def lose_field(project, identifier):
    """The record is still JSON, and what it says of its origin is gone."""
    with decision_records.connection(store.v2_dir(project)) as db:
        assert db.execute("""update mes.decisions set body=replace(body,'"source"','"sourcf"') where id=?""", (identifier,)).rowcount


def one_byte(project, identifier):
    """One byte of the file itself is another one: no statement of SQLite has seen the row, and its indexes are as before."""
    path = store.v2_dir(project) / decision_records.FILE
    with sqlite3.connect(path) as db:
        db.execute("pragma wal_checkpoint(truncate)")
    db.close()
    data, valid = path.read_bytes(), None
    for field in (b'"decisionId": "' + identifier.encode(), b'"rowId": ' + identifier.rpartition("-")[2].encode() + b","):
        assert field not in data or path.write_bytes(data.replace(field, b"x" + field[1:]))
        with sqlite3.connect(path) as db:
            valid = db.execute("select id from decisions where not json_valid(body)").fetchall()
        db.close()
        if valid == [(identifier,)]:
            return
        path.write_bytes(data)
    pytest.fail(f"the row was not found in the file: {valid}")


def test_a_change_of_the_setting_ends_although_one_told_record_cannot_be_read(reviewers, monkeypatch):  # noqa: F811
    """The warning before it counts, the others are corrected, and the one message to people names all of them."""
    case = photos(reviewers, monkeypatch, 3)
    for pid in (1, 2, 3):
        say(case, pid, "OK")
    case.receiver.deliver(due=True)
    drain(case)
    before = [len(heard(case, pid)) for pid in (1, 2, 3)]
    monkeypatch.setattr(notice_follow, "ROLL_SECONDS", 3600)   # only the change looks at the damaged one
    one_byte(case.project, key(case.run, 2))
    asked = case.api.get(case.base + "/review/settings/raise", params=dict(percent=100)).raise_for_status().json()
    assert asked["notices"] == 2, asked
    waiting(case)
    drain(case)
    assert [heard(case, pid)[n:] for pid, n in zip((1, 2, 3), before)] == [[REVIEW]] * 3
    with decision_records.connection(case.receiver.directory) as db:
        assert db.execute("select done,ended from mes.notice_changes order by at desc limit 1").fetchone() == (1, 3)


@pytest.mark.parametrize("damage", (one_byte, damage_live, lose_field), ids=("a byte", "no JSON", "a field"))
def test_a_told_pass_whose_record_is_damaged_is_corrected_and_the_others_are_compared(reviewers, monkeypatch, caplog, damage):  # noqa: F811
    case = photos(reviewers, monkeypatch, 3)
    for pid in (1, 2, 3):
        say(case, pid, "OK")
    case.receiver.deliver(due=True)
    drain(case)
    assert [heard(case, pid)[-1] for pid in (1, 2, 3)] == [PASS] * 3
    before = [len(heard(case, pid)) for pid in (1, 2, 3)]
    damage(case.project, key(case.run, 2))
    say(case, 3, "NG")
    with decision_records.connection(case.receiver.directory) as db:
        db.execute("update mes.outbox set due=0")
    drain(case)
    # A record that cannot be read at all is written again from its inspection as soon as somebody meets it, and is told as it is.
    now = REVIEW if damage is lose_field else PASS
    assert [heard(case, pid)[n:] for pid, n in zip((1, 2, 3), before)] == [[], [now], [REJECT]]
    drain(case)
    assert len([r for r in caplog.records if "cannot be read; its receiver" in r.getMessage()]) == (damage is lose_field)


def test_a_told_pass_whose_record_is_no_text_is_told_what_the_comparison_makes_of_it(reviewers, monkeypatch):  # noqa: F811
    """Its text is no UTF-8: the project is compared again, and the inspection still shows the pass."""
    case = photos(reviewers, monkeypatch, 2)
    for pid in (1, 2):
        say(case, pid, "OK")
    case.receiver.deliver(due=True)
    drain(case)
    spoil(case.project, key(case.run))
    say(case, 2, "NG")
    with decision_records.connection(case.receiver.directory) as db:
        db.execute("update mes.outbox set due=0")
    drain(case)
    listed = ledger(case.api, case.base)
    assert (listed[key(case.run)]["verdict"], listed[key(case.run, 2)]["verdict"]) == (PASS, REJECT)
    drain(case)
    assert (heard(case, 1)[-1], heard(case, 2)[-1]) == (PASS, REJECT)


@pytest.mark.usefixtures("opened_release")
def test_a_note_of_what_was_told_that_is_damaged_loses_no_correction(reviewers, line, monkeypatch):  # noqa: F811
    monkeypatch.setattr(notice_follow, "ROLL_SECONDS", 0)
    case = PERSON(reviewers, line, monkeypatch)
    before = announced(case)
    with decision_records.connection(case.receiver.directory) as db:
        db.execute("update mes.notice_told set verdict=cast(x'ed95ffea' as text)")
    waiting(case)
    drain(case)
    assert told(case, before) == [REVIEW]


@pytest.mark.parametrize("damage", DAMAGE)
def test_a_damaged_notice_lets_the_reject_behind_it_leave_and_its_verdict_is_told_anew(reviewers, monkeypatch, damage):  # noqa: F811
    case = photos(reviewers, monkeypatch, 2)
    before = [len(heard(case, pid)) for pid in (1, 2)]
    say(case, 1, "NG")
    time.sleep(.002)   # two notices of one millisecond have one number
    say(case, 2, "NG")
    first, second = queued(case)
    raw = spoiled(case.receiver.directory, "outbox", first, DAMAGE[damage])
    case.receiver.deliver()   # one round
    assert heard(case, 2)[before[1]:] == [REJECT]
    drain(case)
    assert [heard(case, pid)[n:] for pid, n in zip((1, 2), before)] == [[REJECT], [REJECT]]
    assert kept(case.receiver.directory, first) == raw   # its bytes stay, and the delivery record names it
    assert (first, "notice_rewritten", "decision") in {(oid, error, kind) for oid, _, _, error, kind in case.receiver.attempts()}
    assert overview(case) is None


def test_a_damaged_notice_whose_record_cannot_be_read_either_is_named_until_it_is_confirmed(reviewers, monkeypatch):  # noqa: F811
    case = photos(reviewers, monkeypatch, 2)
    say(case, 1, "NG")
    time.sleep(.002)
    say(case, 2, "NG")
    first, _ = queued(case)
    raw = spoiled(case.receiver.directory, "outbox", first, DAMAGE["cut"])
    damage_live(case.project, key(case.run))
    case.receiver.deliver()
    assert heard(case, 2)[-1] == REJECT
    named = overview(case)
    assert named["count"] == 1 and named["items"][0].items() >= dict(
        deliveryId=first, channel="webhook", decisionId=key(case.run), type=None).items()
    assert (first, "notice_unreadable") in {(oid, error) for oid, _, _, error, _ in case.receiver.attempts()}
    done = case.api.post(case.base + "/operations-status/upgrade-notices/acknowledge",
                         json=dict(items=named["items"])).raise_for_status().json()
    assert done == dict(acknowledged=1) and overview(case) is None and kept(case.receiver.directory, first) == raw


def test_a_damaged_notice_that_a_newer_one_replaced_is_told_once(reviewers, monkeypatch):  # noqa: F811
    case = photos(reviewers, monkeypatch, 1)
    before = len(heard(case, 1))
    say(case, 1, "OK")
    time.sleep(.002)
    say(case, 1, "NG")
    first, _ = queued(case)
    spoiled(case.receiver.directory, "outbox", first, lambda raw: raw[:-1])
    drain(case)
    assert heard(case, 1)[before:] == [REJECT] and overview(case) is None


@pytest.mark.parametrize("waits", ("first try", "retried", "expired", "given up", "no receiver"))
def test_a_damaged_alert_is_named_and_stops_neither_the_queue_nor_a_page(reviewers, monkeypatch, waits):  # noqa: F811
    case = photos(reviewers, monkeypatch, 1)
    directory, alert = case.receiver.directory, json.dumps(dict(type="backup_failed", project="p", time="2026-12-23T00:00:00+00:00"))
    before = len(heard(case, 1))
    with decision_records.connection(directory) as db:
        oid = db.execute("insert into mes.outbox(body) values(?)", (alert[:-1],)).lastrowid
        if waits in ("retried", "expired", "given up"):
            since = time.time() - (decision_records.ALERT_RETRY_WINDOW + 60 if waits == "expired" else 7200)
            db.execute("insert into mes.alert_first_failure values(?,?)", (oid, since))
        if waits == "given up":
            db.execute("""insert into mes.failed_alerts select id,'backup_failed',body,'2026-12-23T00:00:00+00:00',10
                          from mes.outbox where id=?""", (oid,))
            db.execute("delete from mes.outbox where id=?", (oid,))
        if waits == "no receiver":
            db.execute("delete from mes.hook")
    say(case, 1, "NG")
    assert case.api.get(case.base + "/operations-status").status_code == 200
    unavailable = case.api.get("/api/v2/server/admin-summary").raise_for_status().json()["alerts"]["unavailableProjects"]
    assert unavailable == []
    if waits == "no receiver":   # saving an address asks every entry of the queue what it is
        monkeypatch.setattr(decision_records.webhook_transport, "destination", lambda url: url)
        case.api.put(case.base + "/decision-webhook", json=dict(url="https://receiver.test/hook")).raise_for_status()
    else:
        with decision_records.connection(directory) as db:
            db.execute("update mes.outbox set due=0")
        drain(case)
        assert heard(case, 1)[before:] == [REJECT]
    named, = overview(case)["items"]
    assert (named["deliveryId"], named["type"], named["decisionId"]) == (oid, "backup_failed", None)
    assert kept(directory, oid) == alert[:-1].encode()
    with decision_records.connection(directory) as db:
        assert not db.execute("select 1 from mes.outbox where id=? union select 1 from mes.failed_alerts where id=?", (oid, oid)).fetchone()


def alerts(directory, *bodies):
    with decision_records.connection(directory) as db:
        return [db.execute("insert into mes.mail_outbox(body) values(?)", (json.dumps(
            dict(type=kind, project="p", time="2026-12-23T00:00:00+00:00", message="확인하십시오.")),)).lastrowid for kind in bodies]


@pytest.mark.parametrize("expired", (False, True), ids=("first try", "expired"))
@pytest.mark.parametrize("damage", ("cut", "byte"))
def test_a_damaged_mail_is_named_and_the_next_one_leaves_in_the_same_round(project, relay, damage, expired):  # noqa: F811
    _, api, pid, data = project
    base, directory = f"/api/v2/projects/{pid}", store.v2_dir(data)
    api.put(base + "/alert-mail", json=dict(recipients=[address("quality")])).raise_for_status()
    first, second = alerts(directory, "backup_failed", "low_disk_space")
    raw = spoiled(directory, "mail_outbox", first, DAMAGE[damage])
    if expired:
        with decision_records.connection(directory) as db:
            db.execute("insert into mes.mail_first_failure values(?,?)", (first, time.time() - decision_records.ALERT_RETRY_WINDOW - 60))
    alert_mail.deliver(directory)   # one round
    assert len(relay.messages) == 1
    attempts = {a["deliveryId"]: a for a in api.get(base + "/alert-mail").raise_for_status().json()["attempts"]}
    assert (attempts[first]["result"], attempts[first]["error"]) == ("failed", "notice_unreadable")
    assert attempts[second]["result"] == "sent"
    named = api.get(base + "/operations-status").raise_for_status().json()["unreadNotices"]
    assert [(n["deliveryId"], n["channel"]) for n in named["items"]] == [(first, "mail")] and kept(directory, first, "mail") == raw


def test_addresses_that_cannot_be_read_keep_the_alert_until_they_are_saved_again(project, relay):  # noqa: F811
    _, api, pid, data = project
    base, directory = f"/api/v2/projects/{pid}", store.v2_dir(data)
    api.put(base + "/alert-mail", json=dict(recipients=[address("quality")])).raise_for_status()
    oid, = alerts(directory, "backup_failed")
    with decision_records.connection(directory) as db:
        db.execute("update mes.mail_route set recipients=cast(substr(cast(recipients as blob),1,4)||x'ff' as text)")
    alert_mail.deliver(directory)
    state = api.get(base + "/alert-mail").raise_for_status().json()
    assert (state["enabled"], state["recipients"], state["pendingCount"]) == (False, [], 1)
    assert (state["attempts"][0]["deliveryId"], state["attempts"][0]["error"]) == (oid, "recipients_unreadable")
    api.put(base + "/alert-mail", json=dict(recipients=[address("quality")])).raise_for_status()
    with decision_records.connection(directory) as db:
        db.execute("update mes.mail_outbox set due=0")
    alert_mail.deliver(directory)
    assert len(relay.messages) == 1


def test_only_the_notices_on_the_page_are_confirmed(reviewers):
    api, _, base, project = reviewers
    path = base + "/operations-status"
    with decision_records.connection(store.v2_dir(project)) as db:
        db.executemany("insert into mes.unread_notices(channel,id,at,owed) values('mail',?,?,1)",
                       [(n, f"2026-01-01T00:00:{n:02d}Z") for n in range(21)])
    page = api.get(path).raise_for_status().json()["unreadNotices"]
    assert page["count"] == 21 and len(page["items"]) == 20
    shown = [dict(channel=item["channel"], deliveryId=item["deliveryId"], foundAt=item["foundAt"]) for item in page["items"]]
    with decision_records.connection(store.v2_dir(project)) as db:
        db.execute("insert into mes.unread_notices(channel,id,at,owed) values('webhook',?,'2026-01-02T00:00:00Z',1)",
                   (shown[0]["deliveryId"],))
        db.execute("update mes.unread_notices set at='2026-01-03T00:00:00Z' where channel='mail' and id=?",
                   (shown[1]["deliveryId"],))
    ack = path + "/upgrade-notices/acknowledge"
    assert api.post(ack, json=dict(items=shown)).raise_for_status().json() == {"acknowledged": 1}
    remaining = api.get(path).raise_for_status().json()["unreadNotices"]
    assert remaining and remaining["count"] == 3
    assert {item["channel"] for item in remaining["items"]} == {"mail", "webhook"}
    assert api.post(ack, json=dict(items=shown)).raise_for_status().json() == {"acknowledged": 0}
    assert api.post(ack).raise_for_status().json() == {"acknowledged": 0}
