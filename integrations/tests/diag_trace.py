"""Diagnosis only: says where a gateway process stood for more than 0.1 s. Prints no environment."""
import asyncio
import os
import sys
import threading
import time
import traceback

SLOW = .1
WORST = {}


def say(text):
    print(f"TRACE {time.monotonic():.3f} {text}", file=sys.stderr, flush=True)


def note(name, took, extra="", always=False):
    WORST[name] = max(WORST.get(name, 0), took)
    if took > SLOW or always:
        say(f"{name} took {took:.3f}{extra}")


def timed(owner, name, label, extra=lambda *a: ""):
    function = getattr(owner, name)

    def call(*args, **kwargs):
        start = time.monotonic()
        try:
            return function(*args, **kwargs)
        finally:
            note(label, time.monotonic() - start, extra(*args))
    setattr(owner, name, call)


def watch(label):
    busy = {"since": None, "thread": None, "where": None}
    run = asyncio.events.Handle._run

    def handle(self):
        start = time.monotonic()
        busy.update(where=None, thread=threading.get_ident(), since=start)
        try:
            return run(self)
        finally:
            busy["since"] = None
            took = time.monotonic() - start
            note(label + " loop callback", took, f" at {busy['where']}")
    asyncio.events.Handle._run = handle

    def look():
        last = time.monotonic()
        while True:
            time.sleep(.02)
            now = time.monotonic()
            note(label + " process still", now - last)
            last, since = now, busy["since"]
            if since is not None and now - since > SLOW and busy["where"] is None:
                frame = sys._current_frames().get(busy["thread"])
                busy["where"] = " < ".join(f"{os.path.basename(f.filename)}:{f.lineno} {f.name}"
                                           for f in reversed(traceback.extract_stack(frame)[-7:]))
    threading.Thread(target=look, daemon=True, name="look").start()


def install():
    import gateway
    import modu_line
    import receipts
    watch("gateway")
    replace = gateway.replace_file

    def replace_file(source, target):
        start = time.monotonic()
        try:
            return replace(source, target)
        finally:
            note("replace_file", time.monotonic() - start, f" [{threading.current_thread().name}] {os.path.basename(str(target))[-30:]}")
    gateway.replace_file = replace_file
    timed(receipts.Receipts, "_record", "record on disk (results)", lambda self, rows: f" rows={len(rows)}")
    timed(receipts.Receipts, "_store", "record on disk (parts)", lambda self, rows: f" rows={len(rows)}")
    timed(gateway.SpoolFrames, "take", "photo taken")
    timed(gateway.SpoolFrames, "confirm", "photo confirmed")
    timed(modu_line.Client, "inspect_bytes", "client call")
