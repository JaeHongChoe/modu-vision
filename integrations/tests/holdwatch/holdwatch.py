"""Test-only witness that the gateway's event loop stood in a file operation (never installed with the product).

A loaded Windows machine can keep one file operation for seconds. The line then answers a recheck, as it must, and
a test that expects the verdict of a normal part says nothing about the gateway. The witness runs inside the gateway
process, looks at the loop's own stack every 20 ms and writes how long it was seen inside a file operation. A loop
held by anything else, or a process that got no processor time, is not written: neither is an excuse.
"""
import asyncio
import sys
import threading
import time
import traceback

LONG = .3
MARK = "STOOD IN A FILE OPERATION"
# The functions of the gateway and the standard library that wait for the file system or for the log.
FILES = {"replace_file", "write_text", "write_bytes", "read_text", "read_bytes", "open", "mkdir", "stat", "exists",
         "unlink", "iterdir", "glob", "emit", "flush", "is_file", "_move", "prune"}


def watch(tell=lambda text: print(text, file=sys.stderr, flush=True)):
    now = {"since": None, "thread": None, "files": 0.0, "where": None}
    run = asyncio.events.Handle._run

    def handle(self):
        since = time.monotonic()   # the same clock in every process of this machine
        now.update(files=0.0, where=None, thread=threading.get_ident(), since=since)
        try:
            return run(self)
        finally:
            now["since"] = None
            if now["files"] >= LONG:
                tell(f"{MARK} {now['files']:.2f} s from {since:.3f} to {time.monotonic():.3f}: {now['where']}")

    def look():
        last = time.monotonic()
        while True:
            time.sleep(.02)
            at = time.monotonic()
            # A long gap between two looks is time this whole process did not run: only a little of it counts.
            step, last = min(at - last, .1), at
            since = now["since"]
            if since is None or at - since < .04:
                continue
            frames = traceback.extract_stack(sys._current_frames().get(now["thread"]))[-3:]
            if now["since"] == since and any(frame.name in FILES for frame in frames):
                now["files"] += step
                now["where"] = " < ".join(frame.name for frame in reversed(frames))
    asyncio.events.Handle._run = handle
    threading.Thread(target=look, daemon=True, name="holdwatch").start()
