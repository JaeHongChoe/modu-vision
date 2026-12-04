"""Destination policy contracts use mock interfaces and DNS only."""
import socket

import pytest

from backend import webhook_transport as transport
from backend.tests.test_team_server import login, team


@pytest.mark.parametrize("address", ["127.0.0.1", "::1", "169.254.2.1", "ff02::1", "10.0.0.9", "::ffff:127.0.0.1"])
def test_forbidden_even_for_listed_name(monkeypatch, address):
    monkeypatch.setenv("MODU_WEBHOOK_ALLOWLIST", "mes.test")
    monkeypatch.setattr(transport, "local_addresses", lambda: {transport.ip_address("10.0.0.9")})
    monkeypatch.setattr(socket, "getaddrinfo", lambda *args, **kwargs: [(0, 0, 0, "", (address, 443))])
    with pytest.raises(transport.DestinationError) as exc:
        transport.destination("https://mes.test/path")
    assert exc.value.code == "destination_forbidden"


def test_private_receiver_requires_install_permission(monkeypatch):
    monkeypatch.setattr(transport, "local_addresses", set)
    monkeypatch.setenv("MODU_WEBHOOK_ALLOWLIST", "")
    with pytest.raises(transport.DestinationError) as exc:
        transport.destination("https://10.12.0.7/")
    assert exc.value.code == "destination_not_allowed"
    monkeypatch.setenv("MODU_WEBHOOK_ALLOWLIST", "10.12.0.7/32")
    assert str(transport.destination("https://10.12.0.7/")[1]) == "10.12.0.7"


def test_delivery_deadline_includes_resolver_startup(monkeypatch, tmp_path):
    # Controlled helper remains blocked before it can return any DNS answers.
    import sys
    import time
    helper = tmp_path / "blocked.py"
    helper.write_text("import time\ntime.sleep(60)\n", encoding="utf-8")
    monkeypatch.setattr(transport, "_DELIVERY_HELPER", [sys.executable, str(helper)])
    monkeypatch.setattr(transport, "DELIVERY_SECONDS", 0.2)
    start = time.monotonic()
    with pytest.raises(transport.urllib3.exceptions.TimeoutError):
        transport.post("https://mes.test", b"{}", {})
    assert time.monotonic() - start < 3


def test_webhook_configuration_distinguishes_destination_refusals(team, monkeypatch):
    _, client = team
    admin = login(client, "admin")
    project = client.post("/api/v2/projects", headers=admin, json={
        "name": "Webhook receiver", "task": "classification",
    }).json()
    path = "/api/v2/projects/" + project["id"] + "/decision-webhook"
    monkeypatch.setattr(transport, "local_addresses", set)
    monkeypatch.setenv("MODU_WEBHOOK_ALLOWLIST", "")

    def resolve(host, *args, **kwargs):
        if host == "missing.test":
            raise socket.gaierror
        ip = {"private.test": "10.0.0.7", "local.test": "127.0.0.1"}[host]
        return [(0, 0, 0, "", (ip, 443))]

    monkeypatch.setattr(socket, "getaddrinfo", resolve)
    cases = {
        "http://private.test": "invalid_url",
        "https://private.test": "destination_not_allowed",
        "https://local.test": "destination_forbidden",
        "https://missing.test": "destination_unresolved",
    }
    for url, code in cases.items():
        response = client.put(path, headers=admin, json={"url": url})
        assert response.status_code == 422
        assert response.json()["code"] == code
    member = login(client, "member")
    assert client.put(path, headers=member, json={"url": "https://private.test"}).status_code == 403
