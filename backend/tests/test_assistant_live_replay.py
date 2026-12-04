import asyncio

import pytest

from backend.assistant.provider import KEY_ENV
from backend.tests.assistant_live_replay import LiveReplay


def test_replay_stops_when_provider_changes_an_approved_target(monkeypatch):
    expected = ("start_training", {"project_id": "00000001", "body": {"speed": "fast"}})

    class Script:
        async def turn(self, context, tools, limit):
            return expected, 1

    monkeypatch.setenv(KEY_ENV, "fixture")
    replay = LiveReplay(Script())

    async def provider(context, tools, limit):
        assert context["fixture_replay"]["arguments"] == expected[1]
        return ("start_training", {**expected[1], "project_id": "00000002"}), 23

    monkeypatch.setattr(replay.provider, "turn", provider)
    with pytest.raises(ValueError, match="departed"):
        asyncio.run(replay.turn({}, [], 1_000))
