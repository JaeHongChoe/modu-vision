"""Responses and persisted facts of the production gateway contract, without training."""
import json

import pytest

from backend.api.v2 import decision_records, line_inference, store
from backend.tests.test_crosscheck_line_server_2026_12_22 import good, ledger, line_site, team  # noqa: F401
from backend.tests.test_team_server import login


class Finding(AssertionError):
    pass


def finding(reason):
    return pytest.mark.xfail(strict=True, raises=Finding, reason=reason)


@finding("R1: a line response passes despite the gateway's unproven capture")
@pytest.mark.parametrize("stage", ["first", "replay", "restart"])
def test_no_pass_on_wire(line_site, monkeypatch, stage):
    send, project, _ = line_site
    monkeypatch.setattr(line_inference, "evaluate", good)
    first = send("once", capture="unproven").raise_for_status().json()
    if stage == "restart":
        monkeypatch.setattr(line_inference, "_PROCESS_INSTANCE", "after-restart")
    reply = first if stage == "first" else send("once", capture="unproven").raise_for_status().json()
    item, = ledger(project)
    assert reply["decisionId"] == first["decisionId"] == item["decisionId"]
    if reply["verdict"] == "합격":
        raise Finding(stage)


@finding("R2: a line photo loses its capture qualification before field accounting")
def test_line_photo_keeps_its_origin(line_site, monkeypatch):
    send, project, _ = line_site
    monkeypatch.setattr(line_inference, "evaluate", good)
    answer = send("origin", capture="unproven").raise_for_status().json()
    item, = ledger(project)
    assert item["decisionId"] == answer["decisionId"] and item["source"] == "api"
    if item.get("capture") != "unproven":
        raise Finding("capture")


@pytest.fixture
def settled(line_site, team, monkeypatch):
    send, project, _ = line_site
    _, api = team

    def review(*_):
        return dict(verdict="재검", modelVerdict="REVIEW", fieldScoreValid=True, reasons=["low_confidence"])

    monkeypatch.setattr(line_inference, "evaluate", review)
    first = send("confirm", capture="unproven").raise_for_status().json()
    home = store.v2_dir(project)
    sent = []

    def transport(url, data, headers):
        sent.append(json.loads(data))
        return 200

    monkeypatch.setattr(decision_records.webhook_transport, "post", transport)
    with decision_records.connection(home) as db:
        db.execute("insert into mes.hook values(1, 'local', 'fixture')")

    def decide(verdict, channel):
        api.headers.update(login(api, "admin"))
        url = f"/api/v2/projects/{first['project']}/line-decisions/{first['decisionId']}/confirmation"
        api.put(url, json=dict(revision=0, verdict=verdict, visibleMs=2345)).raise_for_status()
        api.cookies.clear()
        if channel == "replay":
            message = send("confirm", capture="unproven").raise_for_status().json()
        else:
            decision_records.deliver(home)
            message, = sent
        assert message["decisionId"] == first["decisionId"]
        return message

    return decide


@finding("R3: the line receives a person's decision history")
@pytest.mark.parametrize("channel", ["replay", "notice"])
def test_confirmation_stays_on_server(settled, channel):
    message = settled("NG", channel)
    assert message["verdict"] == "불합격"
    if message.get("overrideHistory") or message.get("humanVerdict"):
        raise Finding(channel)


@finding("R1: a person's OK escapes on a line record")
@pytest.mark.parametrize("channel", ["replay", "notice"])
def test_a_person_cannot_release_a_line_pass(settled, channel):
    if settled("OK", channel)["verdict"] == "합격":
        raise Finding(channel)
