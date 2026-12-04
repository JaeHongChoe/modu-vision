import argparse
import asyncio
from dataclasses import dataclass
import logging
import math
import os
from pathlib import Path
import struct
import tomllib
from urllib.parse import urlsplit
from urllib.request import urlopen

from modu_line import Client
from protocols import INITIAL, transport


@dataclass(frozen=True)
class Config:
    mode: str
    host: str
    port: int
    inference_url: str
    image: str
    certificate: str | None = None
    watchdog: float = 2
    deadline: float = 7
    poll: float = .05

    def __post_init__(self):
        if (self.mode not in ("modbus-client", "modbus-server", "opcua-server")
                or not isinstance(self.host, str) or not self.host.strip()
                or type(self.port) is not int or not 0 < self.port < 65536):
            raise ValueError("invalid PLC endpoint")
        target = urlsplit(self.inference_url)
        if target.scheme not in ("https", "http") or not target.hostname or target.username or target.fragment:
            raise ValueError("invalid inference URL")
        if not all(type(x) in (float, int) and math.isfinite(x) for x in (self.poll, self.deadline, self.watchdog)) or not (
                .01 <= self.poll < self.watchdog / 3 and .1 <= self.watchdog <= 30 and self.poll < self.deadline <= 120):
            raise ValueError("invalid timing")
        if self.image.count("{trigger}") != 1:
            raise ValueError("image path must include {trigger}")
        source = urlsplit(self.image)
        if not (Path(self.image).is_absolute() or (source.scheme in ("http", "https") and source.hostname)):
            raise ValueError("expected absolute path or HTTP image URL")


def inspect(config, client, seq):
    source = config.image.replace("{trigger}", str(seq))
    limit = 32 * 1024 * 1024
    with (open(source, "rb") if Path(source).is_absolute() else urlopen(source, timeout=config.deadline)) as stream:
        data = stream.read(limit + 1)
    if not 0 < len(data) <= limit:
        raise ValueError("invalid image size")
    return client.inspect_bytes(data, f"{seq}.jpg")


async def serve(link, config, inspect_one):
    armed = False
    pending = None
    active = None
    seen = None
    live = False
    tick = 0
    last_id = [0] * 8
    status = INITIAL.copy()
    loop = asyncio.get_running_loop()
    changed = loop.time()
    started = changed
    try:
        while True:
            seq, heartbeat = await asyncio.wait_for(link.read(), config.watchdog)
            if not all(type(x) is int and 0 <= x <= 65535 for x in (seq, heartbeat)):
                raise ValueError("invalid PLC command")
            now = loop.time()
            if seen != heartbeat:
                live = seen is not None
                seen, changed = heartbeat, now
            if now - changed >= config.watchdog:
                live = False
            if pending is not None and pending.done() and active is None:
                pending.exception()
                pending = None
            if not live or seq == 0:
                active = None
                armed = live and seq == 0 and pending is None
                status = [0, 0, 3, tick, 0 if armed else 1] + last_id
            elif active != seq:
                active = seq
                status = [seq, 0, 3, tick, 2] + last_id
                if armed and pending is None:
                    pending = asyncio.create_task(asyncio.to_thread(inspect_one, seq))
                    started = now
                    status[1:3] = [1, 3]
                    status[4] = 0
                armed = False
            elif status[1]:
                if now - started >= config.deadline:
                    status[1], status[4] = 0, 3
                elif pending.done():
                    status[1] = 0
                    try:
                        decision = pending.result()
                        if decision.decision_id is None:
                            raise ValueError("missing decision")
                        last_id = list(struct.unpack(">8H", bytes.fromhex(decision.decision_id)))
                        status[5:] = last_id
                        status[2] = {"합격": 1, "불합격": 2, "재검": 3}[decision.verdict]
                    except Exception:
                        status[2], status[4] = 3, 4
                    pending = None
            tick = (tick + 1) % 65536
            status[3] = tick
            await asyncio.wait_for(link.write(status.copy()), config.watchdog)
            await asyncio.sleep(config.poll)
    finally:
        try:
            await asyncio.wait_for(link.write(INITIAL.copy()), config.watchdog)
        finally:
            if pending:
                await asyncio.gather(pending, return_exceptions=True)


async def main(config):
    client = Client(config.inference_url, os.environ["MODU_LINE_KEY"], config.certificate,
                    timeout=config.deadline)
    while True:
        try:
            async with transport(config.mode, config.host, config.port) as link:
                await serve(link, config, lambda seq: inspect(config, client, seq))
        except Exception:
            logging.exception("gateway disconnected")
            await asyncio.sleep(1)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("config", type=Path)
    with parser.parse_args().config.open("rb") as f:
        config = Config(**tomllib.load(f))
    asyncio.run(main(config))
