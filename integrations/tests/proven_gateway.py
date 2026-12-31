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
import time

import gateway
import receipts

STAND_IN = "stand-in for capture evidence (tests only)"


def evidence(self, part):
    return STAND_IN


def stand_in():
    """For a gateway in its own process. MODU_TEST_SLOW_RECORD="2:1.5": the disk takes 1.5 s for the record of part 2."""
    from modbus_trace import watch_registers
    watch_registers()
    gateway.Inspector.evidence = evidence
    slow = os.environ.get("MODU_TEST_SLOW_RECORD")
    if slow:
        (number, seconds), record = slow.split(":"), receipts.Receipts._record

        def standing(self, rows):
            if any(row[2] == int(number) and row[7] is None for row in rows):   # not decided yet
                time.sleep(float(seconds))
            return record(self, rows)
        receipts.Receipts._record = standing


if __name__ == "__main__":
    stand_in()
    sys.stderr.reconfigure(encoding="utf-8")
    gateway.configure_logging()
    asyncio.run(gateway.run(gateway.load(Path(sys.argv[1])), commissioning=os.environ.get(gateway.COMMISSIONING_ENV)))
else:
    import pytest

    @pytest.fixture
    def proven(monkeypatch):
        monkeypatch.setattr(gateway.Inspector, "evidence", evidence)
