"""Trigger-to-result latency, throughput and soak per protocol, through real sockets.

The whole line runs on loopback: the gateway as its own process, the PLC end of the chosen
protocol (our simulator, or a pymodbus / asyncua client when the gateway is the server), the
camera stand-in writing one frame per armed token into the spool, and the inference stub
answering at once. So the numbers are the gateway's own cycle (PLC poll, spool handshake,
HTTP round trip, status publish, ladder read) without model time. This is the gateway as shipped: a
reject reaches the PLC as a reject, a pass of the model as a recheck. Every reject the ladder consumes is
audited against the stub's record of that frame, every recheck must carry that record's decision number.

MODU_MEASURE_SECONDS sets the run length per protocol (default 2 s, so the normal suite
exercises the path); the ledger's measurement used 120 and the soak 7200. MODU_MEASURE_OUT
names a folder for one JSON summary per protocol.
"""
import asyncio
import json
import math
import os
from pathlib import Path
import platform
import random
import time

import pytest

from linesim import MODES, Ladder, Line, audit, decision_of

AUDIT_EVERY = 500


def percentile(values, fraction):
    """Nearest-rank percentile."""
    ordered = sorted(values)
    return ordered[max(0, math.ceil(fraction * len(ordered)) - 1)]


@pytest.mark.parametrize("mode", MODES)
def test_latency_throughput_and_soak(mode, tmp_path):
    seconds = float(os.environ.get("MODU_MEASURE_SECONDS", "2"))
    seed = int(os.environ.get("MODU_MEASURE_SEED", "20261214"))
    rng = random.Random(seed)
    wants = {}

    def plan(seq):
        return wants.get(seq, "pass"), "now"

    async def body():
        poll, watchdog, deadline = .01, .5, 1.0
        async with Line(mode, tmp_path, plan=plan, poll=poll, watchdog=watchdog, deadline=deadline) as line:
            await line.warm()
            load_before = os.getloadavg() if hasattr(os, "getloadavg") else ()
            latencies, wrong, lost = [], [], []
            cycles = rechecks = rejects = inspections = 0
            keys = set()
            started = time.monotonic()
            n = 0
            while time.monotonic() - started < seconds:
                seq = n % 65535 + 1
                n += 1
                wants[seq] = "reject" if rng.random() < .2 else "pass"
                entry = await line.ladder.cycle(seq)
                cycles += 1
                record = line.stub.by_decision().get(decision_of(entry["words"])) or {}
                if (entry["output"] == {"pass": "recheck", "reject": "reject"}[wants[seq]] and entry["words"][4] == 0
                        and record.get("model") == {"pass": "합격", "reject": "불합격"}[wants[seq]]):
                    latencies.append(entry["finished"] - entry["raised"])
                    rechecks += entry["output"] == "recheck"
                    rejects += entry["output"] == "reject"
                else:
                    # No fault is injected, so anything but this part's own inspection is a lost part.
                    lost.append((seq, entry["output"], entry["words"]))
                if len(line.ladder.outputs) >= AUDIT_EVERY:
                    wrong += audit(line.ladder.outputs, line.stub, line.camera)
                    line.ladder.outputs.clear()
                    with line.stub.lock:
                        inspections += len(line.stub.records)
                        keys.update(r["key"] for r in line.stub.records)
                        line.stub.records.clear()
                    line.camera.frames.clear()
            elapsed = time.monotonic() - started
            await asyncio.sleep(.2)
            wrong += audit(line.ladder.outputs, line.stub, None)
            with line.stub.lock:
                inspections += len(line.stub.records)
                keys.update(r["key"] for r in line.stub.records)
            load_after = os.getloadavg() if hasattr(os, "getloadavg") else ()
            log = line.gateway.lines()
        return {
            "mode": mode, "seconds": round(elapsed, 1), "cycles": cycles, "rechecks": rechecks, "rejects": rejects,
            "lost": len(lost), "wrong": len(wrong), "inspections": inspections, "distinct_keys": len(keys),
            "p50_ms": round(percentile(latencies, .50) * 1000, 2), "p95_ms": round(percentile(latencies, .95) * 1000, 2),
            "p99_ms": round(percentile(latencies, .99) * 1000, 2), "max_ms": round(max(latencies) * 1000, 2),
            "parts_per_minute": round(cycles / elapsed * 60, 1),
            "conditions": {"poll_s": poll, "watchdog_s": watchdog, "deadline_s": deadline, "seed": seed,
                           "load_before": [round(x, 2) for x in load_before],
                           "load_after": [round(x, 2) for x in load_after], "nice": os.nice(0) if hasattr(os, "nice") else None,
                           "cpus": len(os.sched_getaffinity(0)) if hasattr(os, "sched_getaffinity") else os.cpu_count(),
                           "python": platform.python_version(), "inference": "loopback stub, answers at once",
                           "camera": "spool stand-in, frame written when the token is armed"},
            "first_lost": lost[:5], "first_wrong": wrong[:5],
            "tracebacks": sum("Traceback" in row for row in log),
        }

    summary = asyncio.run(body())
    print("MEASURE", json.dumps(summary, ensure_ascii=False))
    out = os.environ.get("MODU_MEASURE_OUT")
    if out:
        Path(out).mkdir(parents=True, exist_ok=True)
        Path(out, f"{mode}.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
    assert summary["wrong"] == 0, summary["first_wrong"]
    assert summary["lost"] == 0, summary["first_lost"]
    assert summary["inspections"] == summary["cycles"] == summary["distinct_keys"]
    assert summary["tracebacks"] == 0
    assert summary["cycles"] > 0


def test_simulator_stops_when_modbus_translates_heartbeat_cancellation():
    async def run():
        writing = asyncio.Event()

        class End:
            async def write(self, seq, beat):
                writing.set()
                try:
                    await asyncio.Event().wait()
                except asyncio.CancelledError as error:
                    raise OSError("request cancelled") from error

        async with asyncio.timeout(2):
            async with Ladder(End()) as ladder:
                await writing.wait()
        assert ladder.task.done() and ladder.comm_errors == 1

    asyncio.run(run())
