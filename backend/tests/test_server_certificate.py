"""The end of the certificate the server presents: the day count, the alert and the administrator's page."""
from datetime import datetime, timedelta, timezone
import json
import logging

import pytest

from backend.api.v2 import alert_mail, decision_records, notice_body, operations_status, server_certificate, store
from backend.tests.test_api_v2 import create, server  # noqa: F401  (fixture)
from backend.tests.test_operating_model import _project

NOW = datetime(2026, 12, 24, 3, tzinfo=timezone.utc)   # noon in Seoul


def write(path, ends, begins=None):
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import NameOID

    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "vision.test")])
    made = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
            .serial_number(x509.random_serial_number()).not_valid_before(begins or ends - timedelta(days=400))
            .not_valid_after(ends).sign(key, hashes.SHA256()))
    path.write_bytes(made.public_bytes(serialization.Encoding.PEM))
    return path


@pytest.fixture(autouse=True)
def served(monkeypatch):
    monkeypatch.setenv("MV_TIMEZONE", "Asia/Seoul")
    monkeypatch.setattr(server_certificate, "_served", server_certificate._Served())


@pytest.mark.parametrize("days, state, text", [
    (31, "valid", None),
    (30, "ending", "서버 인증서가 30일 뒤 만료됩니다(2027-01-23)."),
    (1, "ending", "서버 인증서가 1일 뒤 만료됩니다(2026-12-25)."),
    (0, "ending", "서버 인증서가 오늘 만료됩니다(2026-12-24)."),
    (-1, "ended", "서버 인증서가 만료되었습니다(2026-12-23)."),
])
def test_the_days_left_are_days_of_the_calendar(tmp_path, days, state, text):
    # An hour later or earlier on the day of the end changes nothing: the count follows the date a person reads.
    for hours in (1, 11):
        server_certificate.serve(write(tmp_path / "server.crt", NOW + timedelta(days=days, hours=hours)))
        found = server_certificate.status(NOW)
        assert (found.state, found.daysLeft) == (state, days)
        sent = server_certificate.alerts("p", NOW.timestamp())
        assert [body["message"] for _, body in sent.values()] == ([text] if text else [])


def test_it_has_ended_from_the_moment_of_the_end(tmp_path):
    server_certificate.serve(write(tmp_path / "server.crt", NOW))
    assert server_certificate.status(NOW - timedelta(seconds=1)).state == "ending"
    found = server_certificate.status(NOW)
    assert (found.state, found.daysLeft, found.endsOn) == ("ended", 0, "2026-12-24")


@pytest.mark.parametrize("content", [None, b"", b"no certificate", b"-----BEGIN CERTIFICATE-----\nAAAA\n-----END CERTIFICATE-----\n"])
def test_a_file_that_is_no_certificate_says_so_and_raises_nothing(tmp_path, caplog, content):
    path = tmp_path / "server.crt"
    if content is not None:
        path.write_bytes(content)
    with caplog.at_level(logging.WARNING):
        server_certificate.serve(path)
    assert server_certificate.status(NOW).model_dump() == dict(state="unreadable", daysLeft=None, endsOn=None)
    assert server_certificate.alerts("p", NOW.timestamp()) == {} and str(tmp_path) not in caplog.text


def test_the_first_certificate_of_a_chain_counts_and_a_proxy_has_none(tmp_path):
    own, issuer = (write(tmp_path / name, NOW + timedelta(days=days)) for name, days in (("own", 5), ("issuer", 900)))
    (tmp_path / "chain").write_bytes(own.read_bytes() + issuer.read_bytes())
    server_certificate.serve(tmp_path / "chain")
    assert server_certificate.status(NOW).daysLeft == 5
    # The former certificate is served until the service starts again.
    write(tmp_path / "chain", NOW + timedelta(days=365))
    assert server_certificate.status(NOW).daysLeft == 5
    server_certificate.serve(None)
    assert server_certificate.status(NOW).state == "none"


def test_one_alert_a_day_at_most_and_none_after_the_renewal(server, tmp_path, monkeypatch):  # noqa: F811
    app, api = server
    pid = create(api)
    data = _project(app, pid)
    monkeypatch.setenv("MODU_SMTP_HOST", "localhost")
    monkeypatch.setenv("MODU_SMTP_FROM", "vision" + "@" + "plant.test")
    monkeypatch.setattr(operations_status, "storage_issues", lambda root, now: [])
    api.put(f"/api/v2/projects/{pid}/alert-mail", json={"recipients": ["quality" + "@" + "plant.test"]}).raise_for_status()
    server_certificate.serve(write(tmp_path / "server.crt", NOW + timedelta(days=40, hours=2)))

    def bodies():
        with decision_records.connection(store.v2_dir(data)) as db:
            return [json.loads(body) for (body,) in db.execute("select body from mes.mail_outbox order by id")]

    days = {}
    for hour in range(0, 24 * 45, 3):
        moment = NOW + timedelta(hours=hour)
        before = len(bodies())
        operations_status.queue_alerts(data, now=moment.timestamp())
        if (new := len(bodies()) - before):
            day = moment.astimezone(server_certificate.server_zone()).date()
            days[day] = days.get(day, 0) + new
    assert set(days.values()) == {1}
    ends = (NOW + timedelta(days=40)).date()
    assert [(ends - day).days for day in days] == [30, 14, 7, 3, 1, 0, -1]
    sent = bodies()
    assert {body["type"] for body in sent} == {"certificate_ending"} and "만료되었습니다" in sent[-1]["message"]
    assert notice_body.alert(sent[0]) == sent[0]
    mail = alert_mail.compose(store.v2_dir(data), sent[0], 1, ["quality" + "@" + "plant.test"]).decode()
    assert mail and alert_mail.TITLES["certificate_ending"] == "서버 인증서 만료"

    server_certificate.serve(write(tmp_path / "server.crt", NOW + timedelta(days=500)))
    operations_status.queue_alerts(data, now=moment.timestamp())
    assert len(bodies()) == len(sent)


def test_the_page_asks_for_the_certificate_apart_from_the_summary(server, tmp_path):  # noqa: F811
    _, api = server
    assert api.get("/api/v2/server/certificate").json() == dict(state="none", daysLeft=None, endsOn=None)
    server_certificate.serve(tmp_path / "missing.crt")
    assert api.get("/api/v2/server/certificate").json()["state"] == "unreadable"
    assert api.get("/api/v2/server/admin-summary").status_code == 200
