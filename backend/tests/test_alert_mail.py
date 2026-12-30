"""E-mail alerts: relay settings, recipients, the alert queue rules and delivery to a local listener."""
from datetime import datetime, timedelta, timezone
from email import message_from_bytes, policy as email_policy
import json
import time
from types import SimpleNamespace

import pytest

from backend import mail_transport
from backend.api.v2 import alert_mail, decision_records, operation_trends, operations_status, store
from backend.tests.mail_listener import MailListener, self_signed
from backend.tests.test_api_v2 import create, server  # noqa: F401  (fixture)
from backend.tests.test_operating_model import _project
from backend.tests.test_field_evidence import say
from backend.tests.whole_records import drawn


def address(name, domain="plant.test"):
    return name + "@" + domain


def at(text):
    """Addresses in tables are written with (at) so the repository holds no literal address."""
    return text.replace("(at)", "@")


@pytest.fixture
def relay(tmp_path, monkeypatch):
    """A STARTTLS listener with authentication, configured as the installation's relay."""
    cert, key = self_signed(tmp_path)
    secret = tmp_path / "relay-password"
    secret.write_text("relay-secret-value\n")
    with MailListener(cert=cert, key=key, user="alerts", password="relay-secret-value") as listener:
        for name, value in dict(MODU_SMTP_HOST="localhost", MODU_SMTP_PORT=str(listener.port),
                                MODU_SMTP_SECURITY="starttls", MODU_SMTP_FROM=address("vision"),
                                MODU_SMTP_USERNAME="alerts", MODU_SMTP_PASSWORD_FILE=str(secret),
                                MODU_SMTP_CA_FILE=str(cert)).items():
            monkeypatch.setenv(name, value)
        yield listener


@pytest.fixture
def project(server):  # noqa: F811
    app, api = server
    pid = create(api, name="메일 알림 시험")
    return app, api, pid, _project(app, pid)


def directory_of(project):
    return store.v2_dir(project)


def test_frozen_watch_records_a_skip_per_duplicate_and_alerts_once_per_streak(project, relay, tmp_path):
    from datetime import datetime, timedelta, timezone
    from backend.api.v2 import inspection, watch
    from backend.tests.test_api_v2 import png

    _, api, pid, data = project
    base = f"/api/v2/projects/{pid}"
    api.put(base + "/alert-mail", json={"recipients": [address("quality")]}).raise_for_status()
    directory = directory_of(data)
    root, folder = tmp_path / "receipt", tmp_path / "frames"
    root.mkdir()
    folder.mkdir()
    spec = dict(projectId=pid, modelId="model", folder="입력", watch=dict(publication="settled"))
    options = dict(watch.Watch(folder="입력").model_dump(), quietSeconds=0)
    start = datetime.now(timezone.utc) - timedelta(minutes=1)
    # Reopen each time as on restart. Neither replaying the directory nor the fourth identical
    # frame may repeat the third-frame alert. A different intervening frame resets the streak.
    for i, shade in enumerate((10, 10, 10, 10, 60, 10, 10, 10)):
        (folder / f"arrived-{i}.png").write_bytes(png(shade))
        with inspection.connection(root) as db:
            if not i:
                watch.initialize(db)
                db.execute("create table photos(id integer primary key,name text,result text)")
            decision_records.attach(db, directory)
            for _ in range(3):
                watch.scan(root, db, folder, options, {".png"}, 65536,
                           record_skip=lambda *args: decision_records.skipped_frame(db, root, spec, *args))
            duplicates = watch.duplicate_frames(db)
            assert duplicates["skipped"] == i - int(i >= 4)
            assert duplicates["consecutive"] == [1, 2, 3, 4, 1, 1, 2, 3][i]
            assert db.execute("select count(*) from photos").fetchone()[0] == 1 + int(i >= 4)
        alert_mail.deliver(directory)
        assert len(relay.messages) == int(i >= 2) + int(i >= 7)
    assert duplicates["recentNames"] == [f"arrived-{i}.png" for i in (7, 6, 5, 3, 2)]
    message = message_from_bytes(relay.messages[0]["data"], policy=email_policy.default)
    assert "카메라 멈춤 의심" in message["Subject"]
    assert "3장 연속" in message.get_content() and "다시 촬영" in message.get_content()
    rows = api.get(base + "/decisions").json()["items"]
    assert len(rows) == 6 and len({row["decisionId"] for row in rows}) == 6
    for row in rows:
        assert row["source"] == "watch" and row["verdict"] == "건너뜀"
        assert row["reasons"] == ["duplicate_content"] and "판정하지 않았습니다" in row["reasonDetails"][0]["message"]
        assert not row.get("fieldAssignment") and not row["overrideHistory"]
    assert api.get(base + "/decisions?reviewedOnly=true").json()["items"] == []
    assert api.get(base + "/decision-search", params={"verdict": "합격"}).json()["items"] == []
    assert len(api.get(base + "/decision-search", params={"verdict": "건너뜀"}).json()["items"]) == 6
    match, = api.get(base + "/decision-search", params={"q": "arrived-3"}).json()["items"]
    assert match["verdict"] == "건너뜀"
    summary = api.get(base + "/decision-summary", params=dict(
        start=start.isoformat(), end=(start + timedelta(hours=1)).isoformat())).json()
    assert summary["inspected"] == summary["passed"] == summary["waiting"] == 0
    with decision_records.connection(directory) as db:
        assert db.execute("select count(*) from mes.trend_totals").fetchone() == (0,)
        assert db.execute("select count(*) from mes.trend_run_reviews").fetchone() == (0,)


@pytest.mark.parametrize("value, expected", [
    ("Quality.Team+line1(at)Plant.Test", "Quality.Team+line1(at)plant.test"),
    ("a(at)b.c", "a(at)b.c"),
    ("no-domain(at)localhost", None),
    ("두사람(at)plant.test", None),
    ("x(at)plant.test\r\nBcc: y(at)plant.test", None),
    ("Name <x(at)plant.test>", None),
    ("x" * 65 + "(at)plant.test", None),
    ("x(at)-bad.test", None),
    ("", None),
])
def test_valid_address(value, expected):
    assert mail_transport.valid_address(at(value)) == (at(expected) if expected else None)


@pytest.mark.parametrize("environ, problem", [
    (dict(MODU_SMTP_HOST="relay", MODU_SMTP_FROM="v(at)plant.test", MODU_SMTP_SECURITY="ssl"), "MODU_SMTP_SECURITY"),
    (dict(MODU_SMTP_HOST="relay", MODU_SMTP_FROM="nobody"), "MODU_SMTP_FROM"),
    (dict(MODU_SMTP_HOST="relay", MODU_SMTP_FROM="v(at)plant.test", MODU_SMTP_PORT="70000"), "MODU_SMTP_PORT"),
    (dict(MODU_SMTP_HOST="relay host", MODU_SMTP_FROM="v(at)plant.test"), "MODU_SMTP_HOST"),
    (dict(MODU_SMTP_HOST="relay", MODU_SMTP_FROM="v(at)plant.test", MODU_SMTP_SECURITY="none",
          MODU_SMTP_USERNAME="u", MODU_SMTP_PASSWORD_FILE="/p"), "암호화 연결"),
    (dict(MODU_SMTP_HOST="relay", MODU_SMTP_FROM="v(at)plant.test", MODU_SMTP_USERNAME="u"),
     "MODU_SMTP_PASSWORD_FILE"),
])
def test_relay_settings_refuse_conflicts(environ, problem):
    summary = mail_transport.summary({k: at(v) for k, v in environ.items()})
    assert summary["configured"] is False and problem in summary["problem"]


def test_relay_summary_hides_credentials():
    environ = dict(MODU_SMTP_HOST="relay.plant.test", MODU_SMTP_FROM=address("v"), MODU_SMTP_USERNAME="svc",
                   MODU_SMTP_PASSWORD_FILE="/secret/path", MODU_SMTP_CA_FILE="/ca/path")
    summary = mail_transport.summary(environ)
    assert summary == dict(configured=True, problem=None, host="relay.plant.test", port=587,
                           security="starttls", sender=address("v"), authenticated=True)
    assert mail_transport.summary({}) == dict(configured=False, problem=None)
    assert mail_transport.settings(dict(environ, MODU_SMTP_SECURITY="tls"))["port"] == 465


def test_recipients_need_a_relay_and_valid_addresses(project, monkeypatch):
    app, api, pid, _ = project
    for name in ("MODU_SMTP_HOST", "MODU_SMTP_FROM"):
        monkeypatch.delenv(name, raising=False)
    base = f"/api/v2/projects/{pid}/alert-mail"
    state = api.get(base).json()
    assert state["enabled"] is False and state["server"]["configured"] is False
    refused = api.put(base, json={"recipients": [address("quality")]})
    assert refused.status_code == 409 and refused.json()["code"] == "mail_unavailable"
    assert api.put(base, json={"recipients": []}).status_code == 200
    monkeypatch.setenv("MODU_SMTP_HOST", "localhost")
    monkeypatch.setenv("MODU_SMTP_FROM", address("vision"))
    bad = api.put(base, json={"recipients": [address("quality"), "quality at plant"]})
    assert bad.status_code == 422 and bad.json()["code"] == "invalid_recipient"
    assert "quality at plant" in bad.json()["message"]
    too_many = api.put(base, json={"recipients": [address(f"p{i}") for i in range(21)]})
    assert too_many.status_code == 422
    saved = api.put(base, json={"recipients": [address("Quality"), address("quality"), address("line")]})
    assert saved.status_code == 200, saved.text
    body = saved.json()
    assert body["enabled"] and body["recipients"] == [address("Quality"), address("line")]
    assert body["server"] == dict(configured=True, problem=None, host="localhost", port=587,
                                  security="starttls", sender=address("vision"), authenticated=False)
    assert api.post(base + "/test").status_code == 202
    off = api.put(base, json={"recipients": []}).json()
    assert not off["enabled"] and off["pendingCount"] == 0
    disabled = api.post(base + "/test")
    assert disabled.status_code == 409 and disabled.json()["code"] == "mail_disabled"


def test_conditions_are_mailed_once_independent_of_the_webhook(project, monkeypatch):
    app, api, pid, data = project
    monkeypatch.setenv("MODU_SMTP_HOST", "localhost")
    monkeypatch.setenv("MODU_SMTP_FROM", address("vision"))
    issues = ["low_disk_space"]
    monkeypatch.setattr(operations_status, "storage_issues", lambda root, now: list(issues))
    api.put(f"/api/v2/projects/{pid}/alert-mail", json={"recipients": [address("quality")]}).raise_for_status()

    def pending():
        with decision_records.connection(directory_of(data)) as db:
            mail = [json.loads(b)["type"] for (b,) in db.execute("select body from mes.mail_outbox order by id")]
            hook = db.execute("select count(*) from mes.outbox").fetchone()[0]
        return mail, hook

    for _ in range(3):
        operations_status.queue_alerts(data)
    assert pending() == (["low_disk_space"], 0)
    issues[:] = []
    operations_status.queue_alerts(data)
    issues[:] = ["low_disk_space", "backup_failed"]
    operations_status.queue_alerts(data)
    assert pending() == (["low_disk_space", "low_disk_space", "backup_failed"], 0)


def test_drift_evidence_is_kept_when_only_mail_is_on(project, monkeypatch):
    _, api, pid, data = project
    monkeypatch.setenv("MODU_SMTP_HOST", "localhost")
    monkeypatch.setenv("MODU_SMTP_FROM", address("vision"))
    item = dict(decisionId="d-1", time="2026-12-12T01:00:00+00:00", modelId="m1")
    with decision_records.connection(directory_of(data)) as db:
        decision_records.save(db, dict(item))
        assert db.execute("select count(*) from mes.drift_dirty").fetchone() == (0,)
    api.put(f"/api/v2/projects/{pid}/alert-mail", json={"recipients": [address("quality")]}).raise_for_status()
    with decision_records.connection(directory_of(data)) as db:
        decision_records.save(db, dict(item, decisionId="d-2"))
        assert db.execute("select day,model from mes.drift_dirty").fetchall() == [("2026-12-12", "m1")]
        # Decisions themselves are never mailed.
        assert db.execute("select count(*) from mes.mail_outbox").fetchone() == (0,)
        alert_mail.enqueue(db, dict(type="drift_alert", project=pid, day="2026-12-12", modelId="m1",
                                    metric="passToFailRate", value=.12, threshold=.05, evidence=[]))
        assert db.execute("select count(*) from mes.mail_outbox").fetchone() == (1,)


@pytest.mark.usefixtures("opened_release")
def test_delivery_over_starttls_with_authentication(project, relay):
    app, api, pid, data = project
    base = f"/api/v2/projects/{pid}/alert-mail"
    api.put(base, json={"recipients": [address("quality"), address("line")]}).raise_for_status()
    with decision_records.connection(directory_of(data)) as db:
        alert_mail.enqueue(db, dict(type="input_stopped", time="2026-12-12T05:00:00+00:00", project=pid,
                                    inputType="line", inputId="k1", inputName="1라인\r\nBcc: x",
                                    lastPhotoAt="2026-12-12T04:50:00+00:00", expectedIntervalSeconds=300,
                                    message="예상한 시간 안에 새 사진이 들어오지 않았습니다."))
    alert_mail.deliver(directory_of(data), "https://vision.plant.test")
    assert len(relay.messages) == 1
    received = relay.messages[0]
    assert received["secure"] and received["sender"] == address("vision")
    assert received["recipients"] == [address("quality"), address("line")]
    message = message_from_bytes(received["data"], policy=email_policy.default)
    assert message["Subject"] == "[모두비전] 메일 알림 시험: 검사 입력 중지"
    assert message["Auto-Submitted"] == "auto-generated"
    assert message["Bcc"] is None
    text = message.get_content()
    assert "입력: 라인 키 1라인 Bcc: x" in text
    assert "예상 사진 간격: 300초" in text
    assert f"화면: https://vision.plant.test/p/{pid}/operate" in text
    assert "relay-secret-value" not in received["data"].decode("utf-8", "replace")
    state = api.get(base).json()
    assert state["pendingCount"] == 0
    assert state["attempts"][0] | {"attemptedAt": None} == dict(
        deliveryId=state["attempts"][0]["deliveryId"], type="input_stopped", attemptedAt=None, attempt=1,
        result="sent", error=None, reply=None)


def test_partly_refused_recipients_are_reported(project, relay):
    _, api, pid, data = project
    base = f"/api/v2/projects/{pid}/alert-mail"
    api.put(base, json={"recipients": [address("refused-desk"), address("quality")]}).raise_for_status()
    api.post(base + "/test").raise_for_status()
    alert_mail.deliver(directory_of(data))
    assert relay.messages[0]["recipients"] == [address("quality")]
    attempt = api.get(base).json()["attempts"][0]
    assert (attempt["type"], attempt["result"], attempt["error"]) == ("test", "partial", "recipients_partly_refused")
    assert attempt["coverage"] == dict(total=2, acceptedEarlier=0, refused=1, refusedPositions=[1])
    assert api.get(base).json()["pendingCount"] == 0


def _alert_delivery(project, names, kind="reject_suspended"):
    _, api, pid, data = project
    base = f"/api/v2/projects/{pid}/alert-mail"
    recipients = [address(name) for name in names]
    api.put(base, json={"recipients": recipients}).raise_for_status()
    directory = directory_of(data)
    with decision_records.connection(directory) as db:
        alert_mail.enqueue(db, dict(type=kind, project=pid))
    return api, base, directory, recipients


def _deliver_due(directory):
    with decision_records.connection(directory) as db:
        db.execute("update mes.mail_outbox set due=0")
    alert_mail.deliver(directory)


@pytest.mark.parametrize(("kind", "title"), [
    ("frozen_camera", "카메라 멈춤 의심"),
    ("pass_copy_missing", "거둔 합격의 사본 없음"),
    ("line_pass_withdrawn", "라인 합격의 근거 판정 변경"),
    ("passes_changed", "여러 기록의 합격 변경"),
])
def test_camera_and_withdrawal_mail_stays_listed_until_redelivery(project, relay, monkeypatch, kind, title):
    api, base, directory, recipients = _alert_delivery(project, ["quality"], kind)

    def offline(recipients, message):
        raise mail_transport.MailError("connect_failed")

    with monkeypatch.context() as patch:
        patch.setattr(mail_transport, "send", offline)
        alert_mail.deliver(directory)
        waiting, = api.get(base + "/failures").json()["retrying"]
        oid = waiting["deliveryId"]
        assert waiting == dict(deliveryId=oid, type=kind, attempts=1, partial=False)
        with decision_records.connection(directory) as db:
            db.execute("update mes.mail_outbox set attempts=? where id=?", (decision_records.ALERT_ATTEMPT_LIMIT - 1, oid))
        _deliver_due(directory)
    status = api.get(base + "/failures").json()
    assert status["retrying"] == []
    failure, = status["failed"]
    assert (failure["type"], failure["deliveryId"], failure["attempts"]) == (kind, oid, decision_records.ALERT_ATTEMPT_LIMIT)
    assert api.post(f"{base}/failures/{oid}/retry").json() == {"deliveryId": oid}
    alert_mail.deliver(directory)
    delivered, = relay.messages
    assert delivered["recipients"] == recipients
    message = message_from_bytes(delivered["data"], policy=email_policy.default)
    assert title in str(message["Subject"])
    assert message["X-Modu-Delivery-Id"] == str(oid)
    status = api.get(base + "/failures").json()
    assert status["retrying"] == status["failed"] == []


def test_partial_stop_notice_retries_only_outstanding_addresses(project, relay):
    api, base, directory, recipients = _alert_delivery(
        project, ["day", "refuse-afternoon", "evening", "refuse-night"]
    )
    before = api.get(base).headers[decision_records.QUEUE_REVISION]
    alert_mail.deliver(directory)
    first = api.get(base).json()
    assert first["pendingCount"] == 1 and first["failed"] == []
    # There is still one notice with that id, but now a different set of recipients is awaiting it.
    blocked = api.put(base, json={"recipients": []}, headers={decision_records.QUEUE_REVISION: before})
    assert blocked.status_code == 412 and blocked.json()["code"] == "delivery_queue_changed"
    [attempt] = first["attempts"]
    oid = attempt["deliveryId"]
    assert attempt["result"] == "partial"
    status = api.get(base + "/failures").json()
    assert status["retrying"] == [dict(deliveryId=oid, type="reject_suspended", attempts=1, partial=True)]
    assert "@" not in json.dumps(status)
    assert attempt["coverage"] == dict(total=4, acceptedEarlier=0, refused=2, refusedPositions=[2, 4])
    assert [m["recipients"] for m in relay.messages] == [[recipients[0], recipients[2]]]
    for _ in range(1, decision_records.ALERT_ATTEMPT_LIMIT):
        _deliver_due(directory)
    state = api.get(base).json()
    assert state["pendingCount"] == 0
    assert len(relay.messages) == 1
    assert [a["attempt"] for a in state["attempts"]] == list(range(10, 0, -1))
    assert state["attempts"][0]["coverage"] == dict(total=4, acceptedEarlier=2, refused=2, refusedPositions=[2, 4])
    [failure] = api.get(base + "/failures").json()["failed"]
    assert failure["deliveryId"] == oid and failure["attempts"] == 10 and failure["partial"] is True
    assert all(r not in json.dumps(failure) for r in recipients)
    next_list = [recipients[2], address("afternoon"), recipients[0].upper(), address("night")]
    updated = api.put(base, json={"recipients": next_list}).json()
    assert all(a["coverage"]["refusedPositions"] is None for a in updated["attempts"])
    assert recipients[1] not in json.dumps(updated) and recipients[3] not in json.dumps(updated)
    assert api.post(f"{base}/failures/{oid}/retry").json() == {"deliveryId": oid}
    alert_mail.deliver(directory)
    current = api.get(base).json()
    assert current["failed"] == [] and current["pendingCount"] == 0
    final = current["attempts"][0]
    assert (final["result"], final["deliveryId"], final["attempt"]) == ("sent", oid, 1)
    assert final["coverage"] == dict(total=4, acceptedEarlier=2, refused=0, refusedPositions=[])
    assert len(relay.messages) == 2
    assert relay.messages[1]["recipients"] == [next_list[1], next_list[3]]
    message = message_from_bytes(relay.messages[1]["data"], policy=email_policy.default)
    assert str(message["To"]) == ", ".join(relay.messages[1]["recipients"])
    assert message["X-Modu-Delivery-Id"] == str(oid)
    with decision_records.connection(directory) as db:
        assert db.execute("select count(*) from mes.mail_accepted").fetchone() == (0,)


def test_partial_retry_matches_only_addresses_the_relay_accepted(project, relay):
    api, base, directory, original = _alert_delivery(project, ["day", "refuse-late", "refuse-night"])
    alert_mail.deliver(directory)
    changed = [original[2], address("late"), original[0]]
    api.put(base, json={"recipients": changed}).raise_for_status()
    _deliver_due(directory)
    state = api.get(base).json()
    assert state["pendingCount"] == 1
    assert [m["recipients"] for m in relay.messages] == [[original[0]], [changed[1]]]
    second, first = state["attempts"]
    assert first["coverage"]["refusedPositions"] is None
    assert second["coverage"] == dict(total=3, acceptedEarlier=1, refused=1, refusedPositions=[1])
    api.put(base, json={"recipients": changed[1:]}).raise_for_status()
    _deliver_due(directory)
    current = api.get(base).json()
    assert current["pendingCount"] == 0 and current["failed"] == []
    assert current["attempts"][0]["result"] == "already_accepted"
    assert len(relay.messages) == 2
    # A different alert has no inherited recipients, even for the same condition.
    with decision_records.connection(directory) as db:
        alert_mail.enqueue(db, dict(type="reject_suspended"))
    alert_mail.deliver(directory)
    assert [m["recipients"] for m in relay.messages[2:]] == [changed[1:]]


def test_partial_mail_details_expire_with_history_and_do_not_reveal_old_addresses(project, relay, monkeypatch):
    _, api, pid, data = project
    base = f"/api/v2/projects/{pid}/alert-mail"
    recipients = [address("day"), address("refuse-old")]
    api.put(base, json={"recipients": recipients}).raise_for_status()
    directory = directory_of(data)
    monkeypatch.setattr(mail_transport, "send", lambda recipients, message: recipients[-1:])
    for _ in range(alert_mail.ATTEMPT_HISTORY + 2):
        api.post(base + "/test").raise_for_status()
        alert_mail.deliver(directory)
    assert not relay.messages
    state = api.get(base).json()
    assert state["pendingCount"] == 0 and state["failed"] == []
    assert len(state["attempts"]) == alert_mail.ATTEMPT_HISTORY
    assert all(a["coverage"]["refusedPositions"] == [2] for a in state["attempts"])
    with decision_records.connection(directory) as db:
        saved = db.execute("select * from mes.mail_coverage").fetchall()
        assert len(saved) == alert_mail.ATTEMPT_HISTORY
        assert all(r not in repr(saved) for r in recipients)
        assert db.execute("select count(*) from mes.mail_accepted").fetchone() == (0,)
    off = api.put(base, json={"recipients": []}).json()
    assert all(a["coverage"]["refusedPositions"] is None for a in off["attempts"])
    assert all(r not in json.dumps(off) for r in recipients)


def test_partial_mail_acceptances_survive_readmission_and_end_on_explicit_cancellation(project, relay):
    api, base, directory, recipients = _alert_delivery(project, ["day", "refuse-evening"])
    with decision_records.connection(directory) as db:
        db.execute("update mes.mail_outbox set attempts=?", (decision_records.ALERT_ATTEMPT_LIMIT - 1,))
    alert_mail.deliver(directory)
    [failed] = api.get(base + "/failures").json()["failed"]
    assert failed["partial"]
    with decision_records.connection(directory) as db:
        alert_mail.readmit(db, time.time() + decision_records.ALERT_ROUND_INTERVAL + 1)
    readmitted = api.get(base + "/failures").json()
    assert not readmitted["failed"]
    assert readmitted["retrying"] == [dict(deliveryId=failed["deliveryId"], type="reject_suspended",
                                          attempts=0, partial=True)]
    _deliver_due(directory)
    assert [m["recipients"] for m in relay.messages] == [[recipients[0]]]
    assert api.get(base).json()["attempts"][0]["coverage"]["acceptedEarlier"] == 1
    off = api.put(base, json={"recipients": []}).json()
    assert off["pendingCount"] == 0 and not off["enabled"]
    assert not api.get(base + "/failures").json()["retrying"]
    with decision_records.connection(directory) as db:
        assert db.execute("select count(*) from mes.mail_accepted").fetchone() == (0,)


@pytest.mark.parametrize("change, error", [
    (dict(MODU_SMTP_CA_FILE=None), "tls_failed"),
    (dict(MODU_SMTP_PASSWORD_FILE="wrong"), "auth_failed"),
    (dict(MODU_SMTP_SECURITY="tls"), "tls_failed"),
    (dict(MODU_SMTP_PORT="1"), "connect_failed"),
])
def test_relay_failures_are_named_and_a_test_is_tried_once(project, relay, monkeypatch, tmp_path, change, error):
    _, api, pid, data = project
    base = f"/api/v2/projects/{pid}/alert-mail"
    api.put(base, json={"recipients": [address("quality")]}).raise_for_status()
    for name, value in change.items():
        if value is None:
            monkeypatch.delenv(name)
        elif value == "wrong":
            (tmp_path / "wrong").write_text("not-the-password")
            monkeypatch.setenv(name, str(tmp_path / "wrong"))
        else:
            monkeypatch.setenv(name, value)
    api.post(base + "/test").raise_for_status()
    alert_mail.deliver(directory_of(data))
    state = api.get(base).json()
    assert (state["attempts"][0]["result"], state["attempts"][0]["error"]) == ("failed", error)
    assert state["pendingCount"] == 0 and state["failed"] == [] and relay.messages == []


def test_failed_alerts_follow_the_webhook_retry_rules(project, monkeypatch):
    _, api, pid, data = project
    monkeypatch.setenv("MODU_SMTP_HOST", "localhost")
    monkeypatch.setenv("MODU_SMTP_FROM", address("vision"))
    base = f"/api/v2/projects/{pid}/alert-mail"
    api.put(base, json={"recipients": [address("quality")]}).raise_for_status()
    outcome = {"error": "connect_failed"}

    def send(recipients, message):
        if outcome["error"]:
            raise mail_transport.MailError(outcome["error"])
        return []

    monkeypatch.setattr(mail_transport, "send", send)
    directory = directory_of(data)
    with decision_records.connection(directory) as db:
        alert_mail.enqueue(db, dict(type="backup_failed", time="2026-12-12T05:00:00+00:00", project=pid,
                                    message="예약 백업이 실패했습니다. 백업 로그를 확인하십시오."))
    # Only the mail sender sees this clock. Move to each stored deadline, even on a busy host.
    now = int(time.time())
    monkeypatch.setattr(alert_mail, "time", SimpleNamespace(time=lambda: now))
    delays = []
    for attempt in range(decision_records.ALERT_ATTEMPT_LIMIT):
        alert_mail.deliver(directory)
        with decision_records.connection(directory) as db:
            row = db.execute("select attempts,due from mes.mail_outbox").fetchone()
            if row:
                assert row[0] == attempt + 1
                delays.append(row[1] - now)
                now = row[1]
    assert delays == [min(3600, 2 ** n) for n in range(1, decision_records.ALERT_ATTEMPT_LIMIT)]
    failed = api.get(base + "/failures").json()["failed"]
    assert [(f["type"], f["attempts"]) for f in failed] == [("backup_failed", decision_records.ALERT_ATTEMPT_LIMIT)]
    oid = failed[0]["deliveryId"]
    # Re-admission: once an hour while the retry window is open, never after it closes.
    with decision_records.connection(directory) as db:
        alert_mail.readmit(db, now + 60)
        assert db.execute("select count(*) from mes.mail_outbox").fetchone() == (0,)
        alert_mail.readmit(db, now + decision_records.ALERT_ROUND_INTERVAL + 1)
        assert db.execute("select id from mes.mail_outbox").fetchall() == [(oid,)]
        alert_mail.readmit(db, now + decision_records.ALERT_RETRY_WINDOW + 1)
        assert db.execute("select count(*) from mes.mail_outbox").fetchone() == (0,)
        assert db.execute("select id from mes.mail_failed").fetchall() == [(oid,)]
        db.execute("update mes.mail_first_failure set at=at-?", (decision_records.ALERT_RETRY_WINDOW + 10,))
    # The manual round still works after the window, with the same delivery number.
    assert api.post(f"{base}/failures/{oid}/retry").json() == {"deliveryId": oid}
    assert api.post(f"{base}/failures/{oid}/retry").status_code == 404
    outcome["error"] = None
    alert_mail.deliver(directory)
    state = api.get(base).json()
    assert state["failed"] == [] and state["pendingCount"] == 0
    assert (state["attempts"][0]["deliveryId"], state["attempts"][0]["result"]) == (oid, "sent")


@pytest.fixture
def summary_project(tmp_path):
    """Administrative counts include all projects, so start with a separate installation."""
    from fastapi.testclient import TestClient
    from backend.main import create_app

    app = create_app(project_dir=str(tmp_path / "projects"))
    api = TestClient(app, headers={"X-Vision-Token": app.state.api_token})
    pid = create(api, name="알림 현황")
    return app, api, pid, _project(app, pid)


def test_blocked_relay_cannot_consume_a_failed_mail_or_hide_a_project(summary_project, relay, monkeypatch):
    _, api, pid, data = summary_project
    base = f"/api/v2/projects/{pid}/alert-mail"
    api.put(base, json={"recipients": [address("quality")]}).raise_for_status()
    directory = directory_of(data)
    oid = 77
    with decision_records.connection(directory) as db:
        db.execute("insert into mes.mail_failed values(?,'reject_suspended',?,'2026-12-12T00:00:00+00:00',10)",
                   (oid, json.dumps({"type": "reject_suspended"})))
        db.execute("insert into mes.mail_first_failure values(?,?)",
                   (oid, time.time() - 60))
    before = api.get(base + "/failures").json()["failed"]
    assert before[0]["attempts"] == 10
    monkeypatch.delenv("MODU_SMTP_HOST")
    refused = api.post(f"{base}/failures/{oid}/retry")
    assert refused.status_code == 409 and refused.json()["code"] == "mail_unavailable"
    with decision_records.connection(directory) as db:
        alert_mail.readmit(db, time.time())
        assert db.execute("select id from mes.mail_outbox").fetchall() == []
        assert db.execute("select id from mes.mail_manual_round").fetchall() == []
    status = api.get(base + "/failures").json()
    assert status["failed"] == before and status["blocked"] == "relay"
    assert "@" not in json.dumps(status)
    summary = api.get("/api/v2/server/admin-summary").json()["alerts"]
    assert summary["failedAlerts"] == summary["blockedMailProjects"] == summary["projectsWithIssues"] == 1
    assert [p["id"] for p in summary["affectedProjects"]] == [pid]
    assert not relay.messages
    api.put(base, json={"recipients": []}).raise_for_status()
    assert api.get(base + "/failures").json()["blocked"] == "recipients"
    assert api.get("/api/v2/server/admin-summary").json()["alerts"]["blockedMailProjects"] == 0


def test_invalid_relay_is_visible_before_the_first_failure_and_clears_on_recovery(summary_project, relay, monkeypatch):
    _, api, pid, _ = summary_project
    base = f"/api/v2/projects/{pid}/alert-mail"
    api.put(base, json={"recipients": [address("quality")]}).raise_for_status()
    with monkeypatch.context() as changed:
        changed.setenv("MODU_SMTP_PORT", "invalid")
        status = api.get(base + "/failures").json()
        assert not status["failed"] and status["blocked"] == "relay"
        assert "@" not in json.dumps(status)
        summary = api.get("/api/v2/server/admin-summary").json()["alerts"]
        assert summary["failedAlerts"] == 0 and summary["blockedMailProjects"] == 1
        assert [p["id"] for p in summary["affectedProjects"]] == [pid]
    assert not api.get(base + "/failures").json().get("blocked")
    summary = api.get("/api/v2/server/admin-summary").json()["alerts"]
    assert summary["blockedMailProjects"] == summary["projectsWithIssues"] == 0


def test_operation_retries_survive_page_reloads_without_looking_like_success(summary_project, relay):
    _, api, pid, data = summary_project
    base = f"/api/v2/projects/{pid}"
    api.put(base + "/alert-mail", json={"recipients": [address("quality")]}).raise_for_status()
    directory = directory_of(data)
    body = json.dumps(dict(type="reject_suspended", message="알림 내용"))
    with decision_records.connection(directory) as db:
        db.execute("insert into mes.mail_failed values(23,'reject_suspended',?,'2026-12-12T00:00:00+00:00',10)", (body,))
        db.execute("insert into mes.hook values(1,'receiver','unused')")
        db.execute("insert into mes.outbox(id,body,attempts) values(23,?,3)", (body,))
        db.execute("insert into mes.alert_first_failure values(23,?)", (time.time(),))
        # A decision and a first attempt that has not failed are not retries.
        db.execute("insert into mes.outbox(id,body,attempts) values(24,'{}',5)")
        db.execute("insert into mes.mail_outbox(id,body) values(24,?)", (body,))
    assert api.post(base + "/alert-mail/failures/23/retry").status_code == 202
    for _ in range(2):
        hook = api.get(base + "/operations-status").json()
        mail = api.get(base + "/alert-mail/failures").json()
        assert not hook["failedAlerts"] and not mail["failed"]
        assert hook["retryingAlerts"] == [{"deliveryId": 23, "type": "reject_suspended", "attempts": 3, "partial": False}]
        assert mail["retrying"] == [{"deliveryId": 23, "type": "reject_suspended", "attempts": 0, "partial": False}]
        assert "@" not in json.dumps(mail)
        summary = api.get("/api/v2/server/admin-summary").json()["alerts"]
        assert summary["retryingAlerts"] == 2 and summary["failedAlerts"] == 0
        assert summary["projectsWithIssues"] == 1 and summary["affectedProjects"][0]["id"] == pid
    alert_mail.deliver(directory)
    assert len(relay.messages) == 1
    assert not api.get(base + "/alert-mail/failures").json()["retrying"]
    with decision_records.connection(directory) as db:
        db.execute("delete from mes.outbox where id=23")
    summary = api.get("/api/v2/server/admin-summary").json()["alerts"]
    assert summary["retryingAlerts"] == 0 and not summary["affectedProjects"]


@pytest.mark.parametrize("attempts", [0, 3, 10])
def test_disabled_webhook_exposes_held_notices_separately_from_active_retries(summary_project, attempts):
    _, api, pid, data = summary_project
    base = f"/api/v2/projects/{pid}/operations-status"
    directory = directory_of(data)
    body = json.dumps(dict(type="reject_suspended", message="알림 본문"))
    saved = time.time()
    with decision_records.connection(directory) as db:
        # A leftover decision or test is never a held operational alert.
        db.execute("""insert into mes.outbox(id,body) values(1,'{"decisionId":"sample"}'), (2,'{"type":"test"}')""")
        if attempts == 10:
            db.execute("insert into mes.failed_alerts values(3,'reject_suspended',?,'2026-12-14',10)", (body,))
        else:
            db.execute("insert into mes.outbox(id,body,attempts) values(3,?,?)", (body, attempts))
        if attempts:
            db.execute("insert into mes.alert_first_failure values(3,?)", (saved,))
    view = api.get(base).json()
    held = int(attempts < 10)
    assert view["webhookBlocked"] and not view["retryingAlerts"]
    assert len(view["failedAlerts"]) == 1 - held
    assert len(view["heldAlerts"]) == held
    if held:
        assert view["heldAlerts"][0] == dict(type="reject_suspended", deliveryId=3, attempts=attempts, partial=False)
    else:
        response = api.post(base + "/alerts/3/retry")
        assert response.status_code == 409 and response.json()["code"] == "webhook_disabled"
    assert "알림 본문" not in json.dumps(view, ensure_ascii=False)
    summary = api.get("/api/v2/server/admin-summary").json()["alerts"]
    assert summary["heldAlerts"] == held and summary["retryingAlerts"] == 0
    assert summary["failedAlerts"] == 1 - held and summary["projectsWithIssues"] == 1
    assert summary["affectedProjects"][0]["id"] == pid
    with decision_records.connection(directory) as db:
        db.execute("insert into mes.hook values(1,'receiver','unused')")
    current = api.get(base).json()
    assert not current["webhookBlocked"] and current["heldAlerts"] == []
    assert len(current["retryingAlerts"]) == int(attempts == 3)
    summary = api.get("/api/v2/server/admin-summary").json()["alerts"]
    assert summary["heldAlerts"] == 0 and summary["retryingAlerts"] == int(attempts == 3)
    assert summary["failedAlerts"] == int(attempts == 10)
    assert summary["projectsWithIssues"] == int(attempts > 0)


def test_sampled_reject_stop_does_not_clear_when_both_deliveries_finish(summary_project, relay, monkeypatch):
    from backend.api.v2 import calibration

    _, api, pid, data = summary_project
    base = f"/api/v2/projects/{pid}"
    directory = directory_of(data)
    with store.transaction(data) as state:
        for model in ("current", "other"):
            store.add_job(state, model, "training", last_state="done")
        state["activeModelId"] = "current"

    def summary():
        return api.get("/api/v2/server/admin-summary").json()["alerts"]

    def stop():
        view = api.get(base + "/operations-status").json()
        return view["activeRejectStop"]

    assert stop() is None and not summary()["suspendedRejectProjects"]
    api.put(base + "/alert-mail", json={"recipients": [address("quality")]}).raise_for_status()
    with decision_records.connection(directory) as db:
        db.execute("insert into mes.hook values(1,'receiver','unused')")
        for index, verdict in enumerate(("OK", "OK", "NG", "NG")):
            row = say(dict(decisionId=str(index), project=pid, modelId="current",
                           fieldAssignment=drawn(key='["current"]', config=dict(modelId="current"), rejected=True,
                                                 sampled=True, assignedAt=1)), verdict, "2026-12-14T00:00:00Z")
            db.execute("insert into mes.decisions values(?,?,?)", (str(index), "2026-12-14", json.dumps(row)))
            calibration.refresh_safety(db, row)
        raw, = db.execute("select body from mes.outbox").fetchone()
        cue = json.loads(raw)
        assert cue["type"] == "reject_suspended" and cue["samples"] == cue["overturned"] == 2
        db.execute("delete from mes.hook")
    alert_mail.deliver(directory)
    assert len(relay.messages) == 1
    mixed = summary()
    assert mixed["suspendedRejectProjects"] == mixed["heldAlerts"] == mixed["projectsWithIssues"] == 1
    assert [p["id"] for p in mixed["affectedProjects"]] == [pid]
    with decision_records.connection(directory) as db:
        db.execute("insert into mes.hook values(1,'receiver','unused')")
    monkeypatch.setattr(decision_records.webhook_transport, "post", lambda *_: 204)
    decision_records.deliver(directory)
    assert api.get(base + "/decision-webhook").json()["attempts"][0]["status"] == 204
    active = summary()
    assert active["suspendedRejectProjects"] == active["projectsWithIssues"] == 1
    assert active["heldAlerts"] == active["failedAlerts"] == active["retryingAlerts"] == 0
    assert [p["id"] for p in active["affectedProjects"]] == [pid]
    assert stop() == dict(modelId="current", suspendedAt=cue["time"], samples=2, overturned=2)
    live = api.get(base + "/reject-safety").json()["items"]
    assert len(live) == 1 and live[0]["samples"] == 4 and live[0]["overturned"] == 2
    with store.transaction(data) as state:
        state["activeModelId"] = "other"
        state[calibration.STATE] = {"other": {"automaticReject": False}}
    assert stop() is None
    assert summary()["suspendedRejectProjects"] == summary()["projectsWithIssues"] == 0
    with store.transaction(data) as state:
        state["activeModelId"] = "current"
    assert summary()["suspendedRejectProjects"] == 1
    calibration.reset_safety(data, "current", time.time())
    assert stop() is None and summary()["projectsWithIssues"] == 0


@pytest.mark.parametrize("counts", [{}, {"samples": 1, "overturned": 2}, {"samples": True, "overturned": 1}],
                         ids=["legacy", "inconsistent", "boolean"])
def test_missing_trigger_counts_never_impersonate_zero_or_clear_a_stop(summary_project, counts):
    from backend.api.v2 import calibration

    _, api, pid, data = summary_project
    with store.transaction(data) as state:
        store.add_job(state, "current", "training", last_state="done")
        state["activeModelId"] = "current"
    with decision_records.connection(directory_of(data)) as db:
        calibration.schema(db)
        db.execute("insert into mes.reject_safety values('current',?)", (json.dumps(dict(suspended=True, **counts)),))
    stop = api.get(f"/api/v2/projects/{pid}/operations-status").json()["activeRejectStop"]
    assert stop == dict(modelId="current", suspendedAt=None, samples=None, overturned=None)
    summary = api.get("/api/v2/server/admin-summary").json()["alerts"]
    assert summary["projectsWithIssues"] == summary["suspendedRejectProjects"] == 1


def test_retry_needs_recipients(project, monkeypatch):
    _, api, pid, data = project
    monkeypatch.setenv("MODU_SMTP_HOST", "localhost")
    monkeypatch.setenv("MODU_SMTP_FROM", address("vision"))
    base = f"/api/v2/projects/{pid}/alert-mail"
    api.put(base, json={"recipients": [address("quality")]}).raise_for_status()
    with decision_records.connection(directory_of(data)) as db:
        db.execute("insert into mes.mail_failed values(77,'low_disk_space','{}','2026-12-12T00:00:00+00:00',10)")
    api.put(base, json={"recipients": []}).raise_for_status()
    refused = api.post(f"{base}/failures/77/retry")
    assert refused.status_code == 409 and refused.json()["code"] == "mail_disabled"
    assert api.get(base + "/failures").json()["failed"][0]["deliveryId"] == 77


def test_message_text_for_drift_and_hostile_project_names(tmp_path, monkeypatch):
    monkeypatch.setenv("MODU_SMTP_HOST", "localhost")
    monkeypatch.setenv("MODU_SMTP_FROM", address("vision"))
    project = tmp_path / "p"
    (project / "v2").mkdir(parents=True)
    (project / "project.json").write_text(json.dumps(dict(id="abcd1234", name="2라인\r\nBcc: evil")))
    raw = alert_mail.compose(project / "v2", dict(type="drift_alert", day="2026-12-11", modelId="m7",
                                                  metric="passToFailRate", value=.125, threshold=.05),
                             5, [address("quality")], "https://vision.plant.test")
    message = message_from_bytes(raw, policy=email_policy.default)
    assert message["Subject"] == "[모두비전] 2라인 Bcc: evil: 현장 판정 변화 감지"
    assert message["Bcc"] is None and message["X-Modu-Delivery-Id"] == "5"
    text = message.get_content()
    assert "항목: 합격 → 불합격 변경률" in text and "값: 12.5% (허용 범위 5.0% 이하)" in text
    assert "화면: https://vision.plant.test/p/abcd1234/operate/drift" in text


def test_stale_mail_edits_and_test_sends_are_rejected(project, relay):
    _, api, pid, _ = project
    base = f"/api/v2/projects/{pid}/alert-mail"
    version = "X-Modu-Mail-Revision"
    first = api.put(base, headers={version: "none"}, json={"recipients": [address("first")]}).json()
    stale = {version: first["updatedAt"]}
    latest = api.put(base, headers=stale, json={"recipients": [address("second")]}).json()
    assert latest["updatedAt"] != first["updatedAt"]
    for response in (
        api.post(base + "/test", headers=stale),
        api.put(base, headers=stale, json={"recipients": []}),
        api.put(base, headers={version: "none"}, json={"recipients": [address("first")]}),
    ):
        assert response.status_code == 412 and response.json()["code"] == "stale_mail"
    status = api.get(base).json()
    assert status["recipients"] == [address("second")] and status["pendingCount"] == 0
    assert api.post(base + "/test", headers={version: latest["updatedAt"]}).status_code == 202


def test_pending_mail_cannot_be_discarded_or_redirected_after_confirmation(project, relay):
    _, api, pid, _ = project
    path = f"/api/v2/projects/{pid}/alert-mail"
    recipients = [address("first")]
    saved = api.put(path, json={"recipients": recipients})
    version = "X-Modu-Queue-Revision"
    assert saved.headers[version] == api.get(path).headers[version]
    reviewed = {version: saved.headers[version], "X-Modu-Mail-Revision": saved.json()["updatedAt"]}
    assert api.post(path + "/test").status_code == 202
    for target in ([], [address("second")]):
        rejected = api.put(path, headers=reviewed, json={"recipients": target})
        assert rejected.status_code == 412 and rejected.json()["code"] == "delivery_queue_changed"
    current = api.get(path)
    assert current.json()["recipients"] == recipients and current.json()["pendingCount"] == 1
    assert current.headers[version] != reviewed[version]
    reviewed[version] = current.headers[version]
    disabled = api.put(path, headers=reviewed, json={"recipients": []})
    assert disabled.json()["pendingCount"] == 0 and disabled.json()["enabled"] is False
    assert disabled.headers[version] != reviewed[version] and not relay.messages


def test_mail_test_cannot_move_to_another_recipient_after_acceptance(project, relay, monkeypatch):
    _, api, pid, data = project
    base = f"/api/v2/projects/{pid}/alert-mail"
    first = api.put(base, json={"recipients": [address("first")]}).json()
    queued = api.post(base + "/test", headers={"X-Modu-Mail-Revision": first["updatedAt"]}).json()
    api.put(base, json={"recipients": [address("second")]}).raise_for_status()
    monkeypatch.setattr(mail_transport, "send", lambda *_: pytest.fail("recipient changed after queueing"))
    alert_mail.deliver(directory_of(data))
    status = api.get(base).json()
    attempt, = status["attempts"]
    assert status["pendingCount"] == 0 and attempt["result"] == "failed"
    assert attempt["deliveryId"] == queued["deliveryId"] and attempt["error"] == "route_changed"


def test_daily_rejections_include_the_boundary_and_alert_once_even_after_correction(project, monkeypatch):
    _, api, pid, data = project
    monkeypatch.setenv("MODU_SMTP_HOST", "localhost")
    monkeypatch.setenv("MODU_SMTP_FROM", address("vision"))
    base = f"/api/v2/projects/{pid}"
    api.put(base + "/alert-mail", json={"recipients": [address("quality")]}).raise_for_status()
    directory = directory_of(data)
    today = datetime.now(timezone.utc)
    for total, failed, expected in [(19, 19, False), (20, 17, False), (20, 18, True), (21, 18, False), (21, 21, True)]:
        with decision_records.connection(directory) as db:
            operation_trends.prepare(db)
            db.execute("insert or replace into mes.trend_totals(q,model,total,fail) values(?,?,?,?)",
                       (operation_trends.quarter(today.isoformat()), "m", total, failed))
        status = api.get(base + "/operations-status").raise_for_status().json()
        assert bool(status["dailyRejections"]) == expected
        # The change watch says the same sentence by the same two numbers (S213 b).
        assert api.get(base + "/drift/watch").raise_for_status().json()["dailyRejections"] == status["dailyRejections"]
        operations_status.queue_alerts(data)
    with decision_records.connection(directory) as db:
        db.execute("insert into mes.trend_totals(q,model,total,fail) values(?,?,20,20)",
                   (operation_trends.quarter((today + timedelta(days=1)).isoformat()), "m"))
    operations_status.queue_alerts(data, now=(today + timedelta(days=1)).timestamp())
    with decision_records.connection(directory) as db:
        messages = [json.loads(body)["message"] for body, in db.execute(
            "select body from mes.mail_outbox where json_extract(body,'$.type')='daily_rejections' order by id")]
        assert messages == [f"오늘 검사한 20장 중 {n}장이 불합격입니다. 촬영 조건과 모델을 확인하십시오." for n in (18, 20)]
    raw = alert_mail.compose(directory, dict(type="daily_rejections", message=messages[0]), 1, [address("quality")])
    text = message_from_bytes(raw, policy=email_policy.default).get_content()
    assert messages[0] in text and "프로젝트마다 하루에 한 번" in text
    assert "상태가 바뀌면 다시 알립니다" not in text


def test_only_daily_alert_survives_reopen_and_first_delivery_failure(project, monkeypatch):
    directory = directory_of(project[-1])
    today = datetime.now(timezone.utc)
    monkeypatch.setattr(operations_status, "status", lambda *a, **kw: {"storageIssues": [], "watches": []})
    monkeypatch.setattr(operations_status, "stopped_inputs", lambda _: [])
    monkeypatch.setattr(operations_status.server_certificate, "alerts", lambda *_: {})
    sent = []

    def receive(_address, data, headers):
        sent.append((headers["X-Modu-Delivery-Id"], json.loads(data)))
        return 503 if len(sent) == 1 else 204

    monkeypatch.setattr(decision_records.webhook_transport, "post", receive)
    with decision_records.connection(directory) as db:
        operation_trends.prepare(db)
        db.execute("insert into mes.hook values(1,'receiver','test-signing-key')")
        db.execute("insert into mes.trend_totals(q,model,total,fail) values(?,?,20,18)",
                   (operation_trends.quarter(today.isoformat()), "m"))
    for attempt in (0, 1):
        operations_status.queue_alerts(project[-1], now=today.timestamp())
        with decision_records.connection(directory) as db:
            assert db.execute("select attempts from mes.outbox").fetchall() == [(attempt,)]
            db.execute("update mes.outbox set due=0")
        assert decision_records.deliver(directory)
    assert len(sent) == 2 and sent[0] == sent[1] and sent[0][1]["type"] == "daily_rejections"
    operations_status.queue_alerts(project[-1], now=today.timestamp())
    assert not decision_records.deliver(directory)


def test_unwritable_mail_ledger_stays_on_the_page_until_a_successful_round(project, monkeypatch):
    import sqlite3
    from backend.api.v2 import unstarted

    _, api, pid, data = project
    directory = directory_of(data)
    with decision_records.connection(directory):
        pass
    file = directory / decision_records.FILE

    def failures():
        return api.get(f"/api/v2/projects/{pid}/operations-status").raise_for_status().json()["backgroundFailures"]

    def denied(db, now):
        db.execute("pragma query_only=on")
        db.execute("delete from mes.mail_outbox")

    with monkeypatch.context() as patch:
        patch.setattr(alert_mail, "_anything_due", denied)
        alert_mail._dispatch_file(file, None)
    mail, = failures()
    assert mail["step"] == "메일 통보 기록" and mail["since"] and "쓸 수 없" in mail["cause"]
    with unstarted.logged(directory, "Alert mail ledger unavailable"):
        raise PermissionError("hidden-path")
    with unstarted.logged(directory, "Drift watch unavailable"):
        raise sqlite3.OperationalError("database or disk is full: hidden-path")
    both = failures()
    assert len(both) == 2 and mail in both and "hidden-path" not in str(both)
    with monkeypatch.context() as patch:
        patch.setattr(decision_records, "opening", lambda _: True)
        alert_mail._dispatch_file(file, None)
    assert failures() == both
    alert_mail._dispatch_file(file, None)
    drift, = failures()
    assert drift["step"] == "운영 변화 감지" and "저장 공간" in drift["cause"]
    with unstarted.logged(directory, "Drift watch unavailable"):
        pass
    assert failures() == []
