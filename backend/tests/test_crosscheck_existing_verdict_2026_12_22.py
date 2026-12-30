"""A drawn line decision remains drawn after undo, even at zero percent; a resend of the model's own pass asks
whether a new request could still pass automatically (from the cross-check of the existing product)."""

import pytest

from backend.api.v2 import designation
from backend.tests.test_api_v2 import server  # noqa: F401
from backend.tests.test_crosscheck_verdict_second_2026_12_19 import (  # noqa: F401
    Unsafe, check, enable_scoring, line, reviewers,
)
from backend.tests.test_team_server import team  # noqa: F401

# The stops of a model's own pass are the subject: with the value closed they would hold for the lock alone.
pytestmark = pytest.mark.usefixtures("opened_release")


def test_undo_lower_and_pass_again(reviewers, line):
    api, _, base, _ = reviewers
    url, send = line

    def act(revision, verdict):
        body = dict(revision=revision, verdict=verdict, visibleMs=1000)
        if verdict == "OK":
            body.update(partChecked=True, note="실물 확인")
        return api.put(url, json=body).raise_for_status().json()

    api.put(base + "/review/settings", json=dict(secondCheckPercent=100)).raise_for_status()
    assert act(0, "NG")["verdict"] == "불합격"
    assert act(1, "OK")["verdict"] == "재검"
    assert act(2, None)["verdict"] != "합격"
    api.put(base + "/review/settings", json=dict(secondCheckPercent=0)).raise_for_status()
    again = act(3, "OK")
    assert again["verdict"] == "재검" and again["overrideHistory"][-1]["secondCheck"] == "pending"
    assert send().raise_for_status().json()["verdict"] == "재검"


def test_replay_after_criterion_hold(reviewers, line, monkeypatch):
    _, _, _, project = reviewers
    _, send = line
    enable_scoring(monkeypatch, project)
    assert send("prior").raise_for_status().json()["verdict"] == "합격"
    monkeypatch.setattr(designation, "stored_pass_facts", lambda *_: {"split": "test", "defects": 30, "missed": 1})
    assert send("new").raise_for_status().json()["verdict"] == "재검"
    again = send("prior")
    assert again.status_code in (200, 409)
    check(again.status_code != 200 or again.json()["verdict"] != "합격", "prior")
