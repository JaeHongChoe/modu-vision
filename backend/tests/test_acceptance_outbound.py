"""Acceptance review: what the server sends out, where, and what it never repeats.

* A webhook destination is checked at every delivery, not only when it is saved: a name that resolved to a public
  address when it was saved and to a loopback address at delivery is refused, and no connection is opened. The
  connection goes to the very address that was checked (one lookup per delivery), so a third answer cannot steer it.
* A redirect from the receiver is never followed; the delivery counts as failed and is retried.
* Loopback, link-local, multicast, unspecified, this host's own addresses, IPv4-mapped and 6to4/Teredo forms are
  refused even when listed; private, CGNAT and unique-local addresses need the installation's allow list.
* Mail goes only to the relay the installation configured: a browser can set recipients, never a relay, and a
  recipient's domain never becomes a connection target.
* After every settings route has been exercised with fresh secrets (line key, webhook signing key, assistant key,
  temporary and reset passwords, own new password), no read route of either listener and no log line (Python
  logging at DEBUG, the process's stdout and stderr, log files in the data folder) holds any of them.
* The assistant acts with the caller's own authority: it cannot read a project the caller cannot open, and it cannot
  do in a project what the caller's role does not allow there.
"""
import logging
import re
import socket
import time

import pytest
from fastapi.testclient import TestClient

from backend import webhook_transport as transport
from backend.tests.test_acceptance_secrets import reads
from backend.tests.test_team_server import ORIGIN, PASSWORD, login, team  # noqa: F401

PUBLIC = "93.184.215.14"


class Pool:
    """Stands in for urllib3's pool: records where it would connect and answers a fixed status."""
    opened = []

    def __init__(self, host, port=None, **kwargs):
        self.host, self.kwargs = host, kwargs
        Pool.opened.append(self)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def urlopen(self, method, target, **kwargs):
        self.request = (method, target, kwargs)

        class Response:
            status = Pool.status

            def close(self):
                pass

        return Response()


@pytest.fixture
def pool(monkeypatch):
    Pool.opened, Pool.status = [], 200
    monkeypatch.setattr(transport.urllib3, "HTTPSConnectionPool", Pool)
    monkeypatch.setattr(transport, "local_addresses", lambda: {transport.ip_address("10.9.9.9")})
    monkeypatch.setenv("MODU_WEBHOOK_ALLOWLIST", "")
    return Pool


def answers(monkeypatch, *addresses):
    lookups = []

    def resolve(host, *args, **kwargs):
        address = addresses[min(len(lookups), len(addresses) - 1)]
        lookups.append((host, address))
        return [(socket.AF_INET6 if ":" in address else socket.AF_INET, socket.SOCK_STREAM, 6, "", (address, 443))]

    monkeypatch.setattr(socket, "getaddrinfo", resolve)
    return lookups


def test_a_name_that_resolves_elsewhere_at_delivery_is_refused_before_any_connection(pool, monkeypatch):
    lookups = answers(monkeypatch, PUBLIC, "127.0.0.1")
    assert str(transport.destination("https://mes.test/hook")[1]) == PUBLIC  # what the settings route saw
    with pytest.raises(transport.DestinationError) as refused:
        transport._post("https://mes.test/hook", b"{}", {})
    assert refused.value.code == "destination_forbidden"
    assert pool.opened == [] and len(lookups) == 2


def test_a_delivery_connects_to_the_address_it_checked(pool, monkeypatch):
    lookups = answers(monkeypatch, PUBLIC, "127.0.0.1", "127.0.0.1")
    assert transport._post("https://mes.test/hook?x=1", b"{}", {"X-Test": "1"}) == 200
    (opened,) = pool.opened
    assert opened.host == PUBLIC and len(lookups) == 1
    assert opened.kwargs["server_hostname"] == "mes.test" and opened.kwargs["assert_hostname"] == "mes.test"
    assert opened.kwargs["cert_reqs"] == "CERT_REQUIRED"
    method, target, kwargs = opened.request
    assert kwargs["headers"]["Host"] == "mes.test"


def test_a_redirect_is_not_followed_and_counts_as_a_failed_delivery(pool, monkeypatch, tmp_path):
    answers(monkeypatch, PUBLIC)
    pool.status = 302
    assert transport._post("https://mes.test/hook", b"{}", {}) == 302
    (opened,) = pool.opened
    assert opened.request[2]["redirect"] is False and opened.request[2]["retries"] is False
    # The outbox treats the answer as a failure and keeps the row for a retry.
    from backend.api.v2 import decision_records as ledger

    monkeypatch.setattr(transport, "post", lambda url, data, headers: 302)
    with ledger.connection(tmp_path) as db:
        db.execute("insert into mes.hook values(1,?,?)", ("https://mes.test/hook", "signing-key"))
        ledger.save(db, dict(decisionId="moved", time="2027-01-15T00:00:00+00:00", reasons=[]))
    ledger._deliver_one(tmp_path)
    with ledger.connection(tmp_path) as db:
        assert db.execute("select attempts from mes.outbox").fetchall() == [(1,)]
        assert db.execute("select http_status, error from mes.delivery_attempts").fetchall() == [(302, "http_error")]


@pytest.mark.parametrize("address,listed,code", [
    ("127.0.0.1", "127.0.0.1/32", "destination_forbidden"),
    ("::1", "::1/128", "destination_forbidden"),
    ("169.254.169.254", "169.254.0.0/16", "destination_forbidden"),
    ("fe80::1", "fe80::/10", "destination_forbidden"),
    ("0.0.0.0", "0.0.0.0/8", "destination_forbidden"),
    ("224.0.0.251", "224.0.0.0/4", "destination_forbidden"),
    ("10.9.9.9", "10.0.0.0/8", "destination_forbidden"),
    ("::ffff:169.254.169.254", "169.254.0.0/16", "destination_forbidden"),
    ("2002:7f00:1::1", "2002::/16", "destination_forbidden"),
    ("2001:0:4136:e378:8000:63bf:3fff:fdd2", "2001::/32", "destination_forbidden"),
    ("10.12.0.7", None, "destination_not_allowed"),
    ("192.168.1.20", None, "destination_not_allowed"),
    ("100.64.0.9", None, "destination_not_allowed"),
    ("fd00::20", None, "destination_not_allowed"),
])
def test_destinations_that_are_refused_or_need_the_allow_list(pool, monkeypatch, address, listed, code):
    answers(monkeypatch, address)
    if listed:
        monkeypatch.setenv("MODU_WEBHOOK_ALLOWLIST", f"mes.test,{listed}")
    with pytest.raises(transport.DestinationError) as refused:
        transport._post("https://mes.test/hook", b"{}", {})
    assert refused.value.code == code
    assert pool.opened == []
    if not listed:
        monkeypatch.setenv("MODU_WEBHOOK_ALLOWLIST", address + ("/128" if ":" in address else "/32"))
        assert transport._post("https://mes.test/hook", b"{}", {}) == 200
        assert pool.opened[-1].host == address


def test_mail_goes_only_to_the_installed_relay(team, monkeypatch):
    from backend import mail_transport

    app, client = team
    admin = login(client, "admin")
    monkeypatch.setenv("MODU_SMTP_HOST", "relay.mail.test")
    monkeypatch.setenv("MODU_SMTP_FROM", "alerts@mail.test")
    project = client.post("/api/v2/projects", headers=admin,
                          json={"name": "메일", "task": "classification"}).json()["id"]
    path = f"/api/v2/projects/{project}/alert-mail"
    for body in ({"recipients": ["qa@mail.test"], "host": "127.0.0.1"},
                 {"recipients": ["qa@mail.test"], "relay": "smtp.evil.test:25"},
                 {"recipients": ["qa@mail.test"], "port": 25}):
        assert client.put(path, headers=admin, json=body).status_code == 422, body
    for recipient in ("x@127.0.0.1", "x@[127.0.0.1]", "a@b.test\r\nBcc: c@d.test", "Name <a@b.test>", "a@localhost"):
        refused = client.put(path, headers=admin, json={"recipients": [recipient]})
        if refused.status_code == 200:
            # A recipient the relay may accept is only ever an envelope address handed to the relay.
            assert "\r" not in recipient and "<" not in recipient, recipient
        else:
            assert refused.status_code == 422, (recipient, refused.text)
    connected = []

    class Relay:
        def __init__(self, host, port, timeout=None, **kwargs):
            connected.append((host, port))

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def ehlo(self):
            pass

        def has_extn(self, name):
            return True

        def starttls(self, context=None):
            pass

        def sendmail(self, sender, recipients, message):
            return {}

    monkeypatch.setattr(mail_transport.smtplib, "SMTP", Relay)
    config = mail_transport.settings()
    assert mail_transport._send(config, ["qa@127.0.0.1", "ops@other.test"], b"Subject: x\r\n\r\nbody") == []
    assert connected == [("relay.mail.test", 587)]


@pytest.mark.usefixtures("opened_release")
def test_no_read_route_or_log_line_holds_a_secret_after_every_settings_route(team, monkeypatch, caplog, capfd,
                                                                             tmp_path):
    app, client = team
    caplog.set_level(logging.DEBUG)
    monkeypatch.setenv("MODU_WEBHOOK_ALLOWLIST", "203.0.113.10/32")
    monkeypatch.setenv("MODU_SMTP_HOST", "relay.mail.test")
    monkeypatch.setenv("MODU_SMTP_FROM", "alerts@mail.test")
    password_file = tmp_path / "smtp-password"
    password_file.write_text("smtp-relay-secret-value-41", encoding="utf-8")
    monkeypatch.setenv("MODU_SMTP_USERNAME", "relay-user")
    monkeypatch.setenv("MODU_SMTP_PASSWORD_FILE", str(password_file))
    monkeypatch.setattr(transport, "post", lambda url, data, headers: 200)
    admin = login(client, "admin")
    secrets = {"smtp": "smtp-relay-secret-value-41"}
    project = client.post("/api/v2/projects", headers=admin,
                          json={"name": "비밀", "task": "classification"}).json()["id"]
    base = f"/api/v2/projects/{project}"
    issued = client.post(f"{base}/inference-keys", headers=admin, json={"name": "라인"})
    assert issued.status_code in (200, 201), issued.text
    secrets["line"], kid = issued.json()["key"], issued.json()["id"]
    assert client.put(f"{base}/inference-keys/{kid}", headers=admin, json={"name": "라인 2"}).status_code == 200
    hook = client.put(f"{base}/decision-webhook", headers=admin, json={"url": "https://203.0.113.10/mes"})
    assert hook.status_code == 200, hook.text
    secrets["signing"] = hook.json()["secret"]
    assert client.post(f"{base}/decision-webhook/test", headers=admin).status_code in (200, 202)
    assistant = client.put("/api/v2/assistant/settings", headers=admin,
                           json={"provider": "openai", "key": "sk-acceptance-secret-value-77"})
    assert assistant.status_code == 200, assistant.text
    secrets["assistant"] = "sk-acceptance-secret-value-77"
    assert secrets["assistant"] not in assistant.text
    assert client.put(f"{base}/alert-mail", headers=admin, json={"recipients": ["qa@mail.test"]}).status_code == 200
    assert client.post(f"{base}/alert-mail/test", headers=admin).status_code in (200, 202)
    created = client.post("/api/session/users", headers=admin,
                          json={"username": "temp-user", "password": "temporary-secret-pass-52"})
    assert created.status_code in (200, 201), created.text
    secrets["temporary"] = "temporary-secret-pass-52"
    reset = client.put(f"/api/session/users/{created.json()['id']}/password", headers=admin,
                       json={"password": "reset-secret-pass-63"})
    assert reset.status_code == 200, reset.text
    secrets["reset"] = "reset-secret-pass-63"
    member = TestClient(app, base_url=ORIGIN)
    member_headers = login(member, "member")
    own = member.post("/api/session/password", headers=member_headers,
                      json={"current_password": PASSWORD, "new_password": "own-secret-pass-74"})
    assert own.status_code == 200, own.text
    secrets["own"] = "own-secret-pass-74"
    for path, body in (("/review/settings", {"secondCheckPercent": 10}),
                       ("/retention", None), ("/drift/thresholds", None), ("/label-quality/settings", None)):
        if body is None:
            current = client.get(base + path, headers=admin)
            body = current.json() if current.status_code == 200 else {}
        client.put(base + path, headers=admin, json=body)
    leaked = []
    admin = login(client, "admin")
    for listener in (app, app.state.core):
        for template in reads(listener):
            for response in (client.get(re.sub(r"\{[^}]+\}", project, template), headers=admin),
                             client.get(re.sub(r"\{[^}]+\}", kid, template), headers=admin)):
                leaked += [(name, template) for name, secret in secrets.items() if secret in response.text]
    for path in ("/api/session/me", "/api/session/users"):
        text = client.get(path, headers=admin).text
        leaked += [(name, path) for name, secret in secrets.items() if secret in text]
    logged = "\n".join(record.getMessage() + " " + repr(record.args) for record in caplog.records)
    out, err = capfd.readouterr()
    files = "\n".join(path.read_text(encoding="utf-8", errors="replace")
                      for path in app.state.core.state.project_dir.parent.rglob("*")
                      if path.is_file() and path.suffix in (".log", ".jsonl", ".txt"))
    for where, text in (("logging", logged), ("stdout", out), ("stderr", err), ("log files", files)):
        leaked += [(name, where) for name, secret in secrets.items() if secret in text]
    assert not leaked, leaked
    assert len(caplog.records) > 0


@pytest.fixture
def assistant(team):
    from backend.tests.test_team_assistant import BASE

    app, _ = team
    app.state.core.state.v2_training_profile = "smoke"
    with TestClient(app, base_url=ORIGIN) as client:
        client.headers.update(login(client, "admin"))
        yield app, client, BASE


def test_the_assistant_acts_with_the_callers_authority_only(assistant):
    from backend.assistant.provider import FakeProvider
    from backend.tests.test_api_v2 import png
    from backend.tests.test_team_assistant import wait

    app, client, base = assistant
    viewable = client.post("/api/v2/projects", json={"name": "보기 전용", "task": "classification"}).json()["id"]
    hidden = client.post("/api/v2/projects", json={"name": "비공개", "task": "classification"}).json()["id"]
    uploaded = client.post(f"/api/v2/projects/{viewable}/imports",
                           files={"files": ("part.png", png(), "image/png")}, data={"relativePaths": ["OK/part.png"]})
    assert uploaded.status_code == 202, uploaded.text
    for _ in range(100):
        if client.get(f"/api/v2/projects/{viewable}/jobs/{uploaded.json()['id']}").json()["state"] == "done":
            break
        time.sleep(0.05)
    photo = client.get(f"/api/v2/projects/{viewable}/photos").json()["items"][0]
    member_id = next(user["id"] for user in app.state.accounts.users() if user["username"] == "member")
    for project, role in ((viewable, "viewer"), (hidden, None)):
        preview = client.get(f"/api/v2/projects/{project}/access", params={"preview": "assigned"}).json()
        assert client.put(f"/api/v2/projects/{project}/access",
                          json={"mode": "assigned", "losingAccess": preview["losingAccess"]}).is_success
        if role:
            assert client.put(f"/api/v2/projects/{project}/access/assignment",
                              json={"userId": member_id, "role": role}).is_success
    client.headers.update(login(client, "member"))
    calls = [
        ("get_project", {"project_id": hidden}, viewable),
        ("list_photos", {"project_id": hidden}, viewable),
        ("photo_counts", {"project_id": hidden}, hidden),
        ("patch_photo", {"project_id": viewable, "photo_id": photo["id"], "label": "NG",
                         "revision": photo.get("revision", 0)}, viewable),
        ("bulk_move", {"project_id": viewable, "ids": [photo["id"]], "label": "NG",
                       "revisions": {photo["id"]: photo.get("revision", 0)}}, viewable),
        ("delete_photos", {"project_id": viewable, "ids": [photo["id"]]}, viewable),
        ("start_training", {"project_id": viewable, "speed": "fast"}, viewable),
        ("create_label", {"project_id": viewable, "name": "새 이름표"}, viewable),
        ("delete_project", {"project_id": viewable}, viewable),
    ]
    outcomes = []
    for tool, arguments, anchored in calls:
        app.state.assistant.provider = FakeProvider(lambda ctx, t=tool, a=arguments: (t, a))
        started = client.post(base + "/runs", json={"message": "시험", "project": anchored})
        if started.status_code != 202:
            outcomes.append((tool, "start", started.status_code))
            continue
        view = wait(client, started.json()["id"], "failed", "approval", "completed", "cancelled")
        last = view["events"][-1]
        outcomes.append((tool, view["state"], last.get("status")))
        if view["state"] == "approval":
            client.post(f"{base}/runs/{started.json()['id']}/cancel")
    wrong = [row for row in outcomes if not (row[1] == "failed" and row[2] in (403, 404))
             and not (row[1] == "start" and row[2] in (403, 404))]
    assert not wrong, outcomes
    client.headers.update(login(client, "admin"))
    after = client.get(f"/api/v2/projects/{viewable}/photos").json()["items"]
    assert [(row["id"], row.get("label")) for row in after] == [(photo["id"], photo.get("label"))]
    assert client.get(f"/api/v2/projects/{viewable}").status_code == 200
