"""The gateway with a stand-in for the one fact no camera gives in this release: capture evidence.

The product passes no part (gateway.Inspector.evidence is always None), so no test could see whether a
pass is written to the wrong part, after the deadline or without the PLC's acceptance. The tests of that
path use the fixture ``proven`` or, for a gateway in its own process, run this file instead of
gateway.py. Nothing in the product imports it. What the product itself does with a pass of the model is
tested without it (test_no_pass.py).
"""
import asyncio
import os
from pathlib import Path
import sys

import gateway

STAND_IN = "stand-in for capture evidence (tests only)"


def evidence(self, part):
    return STAND_IN


if __name__ == "__main__":
    gateway.Inspector.evidence = evidence
    sys.stderr.reconfigure(encoding="utf-8")
    gateway.configure_logging()
    asyncio.run(gateway.run(gateway.load(Path(sys.argv[1])), commissioning=os.environ.get(gateway.COMMISSIONING_ENV)))
else:
    import pytest

    @pytest.fixture
    def proven(monkeypatch):
        monkeypatch.setattr(gateway.Inspector, "evidence", evidence)
