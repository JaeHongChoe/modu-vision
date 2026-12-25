"""TEMPORARY: where the time goes when a loaded machine holds a line up. Loaded only with MODU_TEST_TRACE=1."""
import asyncio
import sys
import threading
import time
import traceback

SLOW = .1


def say(text):
    print(f"TRACE {time.monotonic():.3f} {text}", file=sys.stderr, flush=True)


def timed(name, function, always=False):
    def call(*args, **kwargs):
        start = time.monotonic()
        try:
            return function(*args, **kwargs)
        finally:
            took = time.monotonic() - start
            if always or took > SLOW:
                say(f"{name} took {took:.3f} [{threading.current_thread().name}]")
    return call


def watch(label):
    """The whole process stood still, or one callback of the event loop held it: say where."""
    busy = {"since": None, "thread": None}
    run = asyncio.events.Handle._run

    def handle(self):
        start = time.monotonic()
        busy["since"], busy["thread"] = start, threading.get_ident()
        try:
            return run(self)
        finally:
            busy["since"] = None
            if time.monotonic() - start > SLOW:
                say(f"{label} loop callback took {time.monotonic() - start:.3f}")
    asyncio.events.Handle._run = handle

    def tick():
        last, told = time.monotonic(), None
        while True:
            time.sleep(.02)
            now = time.monotonic()
            if now - last > SLOW:
                say(f"{label} process stood still {now - last:.3f}")
            last = now
            since = busy["since"]
            if since is not None and now - since > SLOW and told != since:
                told = since
                frame = sys._current_frames().get(busy["thread"])
                where = " < ".join(f"{f.filename.replace(chr(92), '/').rsplit('/', 1)[-1]}:{f.lineno} {f.name}"
                                   for f in reversed(traceback.extract_stack(frame)[-9:]))
                say(f"{label} loop held {now - since:.3f} at {where}")
    threading.Thread(target=tick, daemon=True, name="trace").start()


def gateway_side():
    import gateway
    import mqtt_output
    import protocols
    watch("gateway")
    seen = [None, None]
    read, write = protocols.Opc.read, protocols.Opc.write

    async def opc_read(self):
        start = time.monotonic()
        words = await read(self)
        now = time.monotonic()
        if words[0] != seen[0]:
            say(f"gateway sees command {list(words)}")
        if seen[1] is not None and now - seen[1] > SLOW:
            say(f"gateway cycle gap {now - seen[1]:.3f} (this read {now - start:.3f})")
        seen[:] = [words[0], now]
        return words

    async def opc_write(self, frame):
        start = time.monotonic()
        await write(self, frame)
        if time.monotonic() - start > SLOW:
            say(f"gateway status write took {time.monotonic() - start:.3f}")
    protocols.Opc.read, protocols.Opc.write = opc_read, opc_write
    for name in ("arm", "confirm", "close", "take", "identity"):
        setattr(gateway.SpoolFrames, name, timed(f"spool {name}", getattr(gateway.SpoolFrames, name)))
    gateway.Health.flush = timed("health flush", gateway.Health.flush)
    import receipts
    for name in ("_record", "_store"):
        setattr(receipts.Receipts, name, timed(f"receipts {name}", getattr(receipts.Receipts, name)))
    box = mqtt_output.Outbox
    submit, record, ack = box.submit, box.record, box._ack

    def told_submit(self, trigger, *args, **kwargs):
        say(f"mqtt submit trigger={trigger}")
        return submit(self, trigger, *args, **kwargs)

    def told_record(self, trigger, *args, **kwargs):
        start = time.monotonic()
        try:
            return record(self, trigger, *args, **kwargs)
        finally:
            say(f"mqtt stored trigger={trigger} in {time.monotonic() - start:.3f}")

    def told_ack(self, sequence):
        say(f"mqtt puback row={sequence}")
        start = time.monotonic()
        try:
            return ack(self, sequence)
        finally:
            say(f"mqtt deleted row={sequence} in {time.monotonic() - start:.3f}")
    box.submit, box.record, box._ack = told_submit, told_record, told_ack
    drain = box._drain

    def told_drain(self, client):
        publish = client.publish

        def told_publish(topic, payload, **kwargs):
            import json
            message = json.loads(payload)
            say(f"mqtt publish trigger={message['trigger']} sequence={message['sequence']} late={message['late']}")
            return publish(topic, payload, **kwargs)
        client.publish = told_publish
        say("mqtt connected")
        return drain(self, client)
    box._drain = told_drain


def camera_clock():
    """For every photo the collector dates: its lag, the floor, how many agreed, and whether trust was taken back."""
    import collector
    captured = collector.Clock.captured

    def told(self, frame):
        before = self.trusted()
        value = captured(self, frame)
        if frame.device_seconds is not None:
            say(f"clock lag_ms={(frame.arrived - frame.device_seconds) * 1000:.1f} floor_ms={self.floor * 1000:.1f} "
                f"seen={self.seen} trusted={self.trusted()} taken_back={before and not self.trusted()}")
        return value
    collector.Clock.captured = told


def test_side():
    import linesim
    watch("test")
    camera_clock()
    for owner, names in ((linesim.ClientPlc, ("write", "read", "_connect", "_drop")),):
        for name in names:
            def wrap(function, name=name):
                async def call(self, *args):
                    start = time.monotonic()
                    try:
                        value = await function(self, *args)
                    except BaseException as error:
                        say(f"plc {name}{args} failed after {time.monotonic() - start:.3f}: {error!r}")
                        raise
                    if time.monotonic() - start > SLOW:
                        say(f"plc {name}{args} took {time.monotonic() - start:.3f}")
                    return value
                return call
            setattr(owner, name, wrap(getattr(owner, name)))
