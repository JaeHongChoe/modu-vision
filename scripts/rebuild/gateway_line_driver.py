"""Trigger-to-result time through the real gateway against a running inspection server.

Used by measure_inspection_throughput.py. Each line is the real gateway process (Modbus server, the product's example
poll, watchdog and deadline), the loopback PLC ladder from integrations/tests/linesim.py and a camera stand-in that
writes a real JPEG for every armed token. Lines run at the same time against one server. Run with an interpreter that
has the gateway requirements (integrations/gateway/requirements.txt); the line key comes from MODU_LINE_KEY.
"""
import argparse
import asyncio
import json
import math
import os
import statistics
from pathlib import Path
import subprocess
import sys
import time

INTEGRATIONS = Path(__file__).resolve().parents[2] / "integrations"
sys.path[:0] = [str(INTEGRATIONS / "tests"), str(INTEGRATIONS / "gateway")]

from linesim import GatewayProcess, Ladder, SpoolCamera, plc_end  # noqa: E402

MODE = "modbus-server"
POLL, WATCHDOG, DEADLINE = .05, 2.0, 7.0  # integrations/gateway/example.toml


class JpegCamera(SpoolCamera):
    def __init__(self, spool, images):
        super().__init__(spool)
        self.images = images
        self.count = 0

    def _write(self, token, seq, want):
        data = self.images[self.count % len(self.images)]
        self.count += 1
        temporary = self.spool / f".{token}.tmp"
        temporary.write_bytes(data)
        os.replace(temporary, self.spool / f"{token}.jpg")


class KeyedGateway(GatewayProcess):
    """GatewayProcess with the real line key instead of the loopback stub's."""

    def start(self):
        env = dict(os.environ)
        paths = [str(INTEGRATIONS / "python"), str(INTEGRATIONS / "gateway")]
        env["PYTHONPATH"] = os.pathsep.join(paths + [p for p in sys.path if p and "site-packages" in p])
        env["PYTHONUNBUFFERED"] = "1"
        handle = self.log.open("a", encoding="utf-8")
        self.process = subprocess.Popen([sys.executable, str(INTEGRATIONS / "gateway" / "gateway.py"), str(self.config)],
                                        env=env, stdout=handle, stderr=subprocess.STDOUT, cwd=str(self.workdir))
        handle.close()
        self.starts += 1
        return self


async def line(index, args, images, ready):
    work = args.work / f"line-{index}"
    work.mkdir(parents=True, exist_ok=True)
    end = await plc_end(MODE).start()
    host, port = end.gateway_endpoint()
    spool = work / "spool"
    camera = JpegCamera(spool, images).start()
    settings = {"mode": MODE, "host": host, "port": port, "inference_url": args.url, "spool": str(spool),
                "poll": POLL, "watchdog": WATCHDOG, "deadline": DEADLINE, "status_file": str(work / "status.json"),
                **getattr(end, "gateway_settings", dict)()}
    gateway = KeyedGateway(work / "gateway", settings).start()
    ladder = Ladder(end, part_deadline=DEADLINE + 1.0, gateway_watchdog=max(.6, WATCHDOG * 1.5))
    await ladder.__aenter__()
    parts = []
    try:
        if not await ladder.idle(60):
            raise RuntimeError(f"line {index} never idle: {gateway.lines()[-10:]}")
        for seq in range(1, args.parts + 2):
            entry = await ladder.cycle(seq, idle_timeout=30)
            if seq == 1:
                await asyncio.wait_for(ready.wait(), timeout=90)  # all warm-ups must be over
                continue
            words = entry["words"] or []
            parts.append(dict(raised=entry["raised"], finished=entry["finished"],
                              seconds=entry["finished"] - entry["raised"], output=entry["output"],
                              result=words[2] if len(words) > 2 else None, error=words[4] if len(words) > 4 else None))
    finally:
        await ladder.__aexit__(None, None, None)
        gateway.stop()
        camera.stop()
        await end.stop()
    return parts


async def run(args):
    images = [p.read_bytes() for p in sorted(args.images.glob("*.jpg"))]
    ready = asyncio.Barrier(args.lines)
    lines = await asyncio.gather(*(line(i, args, images, ready) for i in range(args.lines)))
    parts = [p for one in lines for p in one]
    start = min(p["raised"] for p in parts)
    end = max(p["finished"] for p in parts)
    elapsed = end - start
    seconds = sorted(p["seconds"] for p in parts)

    outputs, errors = {}, {}
    for p in parts:
        outputs[p["output"]] = outputs.get(p["output"], 0) + 1
        errors[str(p["error"])] = errors.get(str(p["error"]), 0) + 1
    return dict(parts=len(parts), latency=dict(n=len(seconds), median=statistics.median(seconds),
                                               p95=seconds[math.ceil(.95 * len(seconds)) - 1],
                                               min=seconds[0] if seconds else None,
                                               max=seconds[-1] if seconds else None),
                stageStart=start, stageEnd=end, partsPerMinute=60 * len(parts) / elapsed, outputs=outputs, gatewayErrors=errors,
                settings=dict(mode=MODE, poll=POLL, watchdog=WATCHDOG, deadline=DEADLINE))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", required=True)
    parser.add_argument("--images", type=Path, required=True)
    parser.add_argument("--work", type=Path, required=True)
    parser.add_argument("--lines", type=int, default=1)
    parser.add_argument("--parts", type=int, default=12)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    args.out.write_text(json.dumps(asyncio.run(run(args))), encoding="utf-8")


if __name__ == "__main__":
    main()
