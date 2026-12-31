"""Acceptance review: a secret handed out once is never returned by a later read.

The line key, the webhook signing key and the assistant key are planted, then every GET
the team listener mounts is called. The response must not contain the secret.
"""
import re

import pytest

from backend.tests.test_team_server import login, team  # noqa: F401

pytestmark = pytest.mark.usefixtures("opened_release")


def reads(app):
    def walk(routes):
        for route in routes:
            if hasattr(route, "effective_candidates"):
                yield from walk(route.effective_candidates())
                continue
            original = getattr(route, "original_route", route)
            path = getattr(route, "path", "") or ""
            for method in getattr(original, "methods", ()) or ():
                if method == "GET" and path.startswith("/api/"):
                    yield path

    return list(walk(app.routes))


def test_issued_secrets_never_come_back_on_a_read(team, monkeypatch):
    app, client = team
    monkeypatch.setenv("MODU_WEBHOOK_ALLOWLIST", "203.0.113.10/32")
    monkeypatch.setenv("MODU_SMTP_HOST", "relay.mail.test")
    monkeypatch.setenv("MODU_SMTP_FROM", "alerts@mail.test")
    admin = login(client, "admin")
    project = client.post("/api/v2/projects", headers=admin,
                          json={"name": "secrets", "task": "classification"}).json()["id"]
    issued = client.post(f"/api/v2/projects/{project}/inference-keys", headers=admin,
                         json={"name": "라인"}).json()
    line_key = issued["key"]
    configured = client.put(f"/api/v2/projects/{project}/decision-webhook", headers=admin,
                            json={"url": "https://203.0.113.10/mes"})
    assert configured.status_code == 200, configured.text
    signing = configured.json().get("secret")
    assert signing
    assistant = client.put("/api/v2/assistant/settings", headers=admin,
                           json={"provider": "openai", "key": "sk-acceptance-secret-value"})
    leaked = []
    secrets = {"line": line_key, "signing": signing}
    if assistant.status_code == 200 and "sk-acceptance-secret-value" not in assistant.text:
        secrets["assistant"] = "sk-acceptance-secret-value"
    for template in reads(app):
        path = re.sub(r"\{[^}]+\}", project, template)
        response = client.get(path, headers=admin)
        for name, secret in secrets.items():
            if secret and secret in response.text:
                leaked.append((name, template))
    assert not leaked, leaked
    # The issuing response was the one place the line key appears.
    listed = client.get(f"/api/v2/projects/{project}/inference-keys", headers=admin).text
    assert line_key not in listed
    state = client.get(f"/api/v2/projects/{project}/decision-webhook", headers=admin).text
    assert signing not in state
