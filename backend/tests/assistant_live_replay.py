"""Opt-in provider qualification for in-process synthetic test projects."""

import os

from backend.assistant.provider import KEY_ENV, MODELS, OpenAIProvider


class LiveReplay:
    """Require the actual provider to reproduce each bounded fixture operation."""

    def __init__(self, script):
        key = os.environ.get(KEY_ENV)
        if not key:
            raise RuntimeError(f"Set {KEY_ENV} in the server environment before live replay.")
        self.provider = OpenAIProvider(key, MODELS[0])
        self.script = script

    async def turn(self, context, tools, limit):
        (name, args), _ = await self.script.turn(context, tools, limit)
        if name == "final":
            directive = {
                "instruction": "Finish without tools and give the following fixture summary in Korean.",
                "summary": args["text"],
            }
        else:
            directive = {
                "instruction": "Replay the following single fixture call exactly using the advertised schema.",
                "name": name,
                "arguments": args,
            }
        (actual, arguments), tokens = await self.provider.turn(
            {**context, "fixture_replay": directive}, tools, limit
        )
        if actual != name or (actual != "final" and arguments != args):
            raise ValueError("Live provider departed from the bounded fixture replay.")
        return (actual, arguments), tokens
