"""Diagnosis only: prints what stands and for how long on this platform."""
import ctypes
import json
import logging
import os
from pathlib import Path
import socket
import statistics
import subprocess
import threading
import time

import pytest

import collector as collector_module
import diag_old_client
import line_platform
import modu_line
import test_collector as tc
import test_crosscheck_line_2026_12_22 as cross
import test_review_claude_line_2026_12_22 as review
from test_collector import line  # noqa: F401
from test_doctor import line_pc, pki, servers  # noqa: F401


def say(*values):
    print("DIAG", *values, flush=True)


def test_connect():
    say("localhost", [a[4][0] for a in socket.getaddrinfo("localhost", 80, type=socket.SOCK_STREAM)])
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        port = listener.getsockname()[1]
        for limit in (.45, .5, 5):
            for host in ("::1", "127.0.0.1", "localhost"):
                start = time.perf_counter()
                try:
                    socket.create_connection((host, port), limit).close()
                    end = "connected"
                except OSError as error:
                    end = type(error).__name__
                say("limit", limit, host, end, round(time.perf_counter() - start, 3))


@pytest.mark.parametrize("which", ["old", "new"])
def test_client(which, tmp_path, monkeypatch):
    client = (diag_old_client if which == "old" else modu_line).Client
    monkeypatch.setattr(cross, "Client", client)
    monkeypatch.setattr(review, "Client", client)
    for name, call in (("two_chunks", lambda n: cross.test_response_in_two_chunks()),
                       ("retry", lambda n: review.test_retry_keeps_the_first_deadline()),
                       ("remaining", lambda n: review.test_request_carries_the_remaining_time_of_the_part(tmp_path / f"r{n}"))):
        results = []
        for n in range(10):
            (tmp_path / f"r{n}").mkdir(exist_ok=True)
            try:
                call(n)
                results.append("ok")
            except Exception as error:
                results.append(str(error).splitlines()[0][:60])
        say(which, name, "ok", results.count("ok"), "of", len(results), [r for r in results if r != "ok"][:3])


def busy(folder, stop):
    block = os.urandom(1 << 20)
    n = 0
    while not stop.is_set():
        with open(folder / f"load-{threading.get_ident()}-{n % 8}", "wb") as f:
            f.write(block)
            f.flush()
            os.fsync(f.fileno())
        n += 1


@pytest.mark.parametrize("load", [0, 4])
def test_case3(load, tmp_path, monkeypatch, caplog):
    spent = []

    def timed(name, call):
        def inner(*args, **kw):
            start = time.perf_counter()
            try:
                return call(*args, **kw)
            finally:
                spent.append((name, (time.perf_counter() - start) * 1000))
        return inner
    monkeypatch.setattr(os, "replace", timed("replace", os.replace))
    monkeypatch.setattr(Path, "write_bytes", timed("write", Path.write_bytes))
    monkeypatch.setattr(Path, "mkdir", timed("mkdir", Path.mkdir))
    monkeypatch.setattr(Path, "read_text", timed("read", Path.read_text))
    stop = threading.Event()
    heavy = tmp_path / "load"
    os.makedirs(heavy)
    workers = [threading.Thread(target=busy, args=(heavy, stop)) for _ in range(load)]
    for w in workers:
        w.start()
    try:
        every, short = {}, 0
        for n in range(80):
            spool = tmp_path / f"s{n}"
            os.makedirs(spool)
            (spool / "armed.json").write_text(json.dumps({"part": 0, "token": None, "run": "production"}), encoding="utf-8")
            caplog.clear()
            source, c = tc.make(spool, "hardware")
            spent.clear()
            source.warm(time.monotonic() + .1)
            tc.run_for(c, .15)
            folder = spool / "unattributed"
            names = sorted(p.name for p in folder.iterdir()) if folder.is_dir() else []
            done = sum(line_platform.run_of(p) == "production" for p in names)
            for name, ms in spent:
                every.setdefault(name, []).append(ms)
            if len(names) != 5 or done != 5:
                short += 1
                say("load", load, "loop", n, "photos", done, "names", len(names), "still queued", len(source.queue),
                    "frames", c.counts["frames"], "log", [r.getMessage() for r in caplog.records],
                    "longest ms", sorted(((round(ms, 1), name) for name, ms in spent), reverse=True)[:6])
                tc.run_for(c, .5)
                say("   after another .5 s: photos", len(list(folder.iterdir())), "still queued", len(source.queue))
        say("load", load, "short", short, "of 80", {k: dict(n=len(v), median=round(statistics.median(v), 2),
            p99=round(sorted(v)[int(len(v) * .99)], 1), max=round(max(v), 1)) for k, v in every.items()})
    finally:
        stop.set()
        for w in workers:
            w.join()


def reader(path, sharing):
    if os.name != "nt":
        f = open(path, "rb")
        return f.close
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateFileW.restype = ctypes.c_void_p
    handle = kernel.CreateFileW(str(path), 0x80000000, sharing, None, 3, 0, None)
    assert handle not in (None, ctypes.c_void_p(-1).value), ctypes.get_last_error()
    return lambda: kernel.CloseHandle(ctypes.c_void_p(handle))


@pytest.mark.parametrize("what,sharing", [("read+write", 3), ("read+write+delete", 7)])
@pytest.mark.parametrize("hold", [.002, .05, .5])
def test_reader(line, monkeypatch, caplog, what, sharing, hold):  # noqa: F811
    """Another program (a virus scanner, a backup) reads the photo at the moment it gets its name."""
    write = Path.write_bytes

    def opened(self, data):
        write(self, data)
        if "unattributed" in str(self.parent):
            close = reader(self, sharing)
            threading.Timer(hold, close).start()
    monkeypatch.setattr(Path, "write_bytes", opened)
    caplog.set_level(logging.WARNING)
    (line / "armed.json").write_text(json.dumps({"part": 0, "token": None, "run": "production"}), encoding="utf-8")
    source, c = tc.make(line, "hardware")
    source.warm(time.monotonic() + .1)
    tc.run_for(c, .3 + 5 * hold)
    time.sleep(hold + .1)
    names = [p.name for p in (line / "unattributed").iterdir()]
    say("reader shares", what, "for", hold, "s: photos", sum(not n.startswith(".") for n in names), "of 5, temporary files left",
        sum(n.startswith(".") for n in names), "log", sorted({r.getMessage() for r in caplog.records}))


def test_many(line, caplog):  # noqa: F811
    spool, lost, spent = collector_module.Spool(line), {}, []
    for _ in range(3000):
        start = time.perf_counter()
        try:
            spool.unattributed(None, b"\xff\xd8" + os.urandom(60000), "production")
        except OSError as error:
            key = (type(error).__name__, getattr(error, "winerror", None))
            lost[key] = lost.get(key, 0) + 1
        spent.append((time.perf_counter() - start) * 1000)
    if os.name == "nt":
        done = subprocess.run(["powershell", "-NoProfile", "-Command", "(Get-MpComputerStatus).RealTimeProtectionEnabled"],
                              capture_output=True, text=True)
        say("scanner on:", done.stdout.strip())
    spent.sort()
    say("3000 photos, not kept", lost, "ms median", round(spent[1500], 2), "p99", round(spent[2970], 1), "max", round(spent[-1], 1))


def test_doctor_missing_photo_folder(line_pc, monkeypatch, tmp_path):  # noqa: F811
    site, photos = line_pc.site, tmp_path / "photos"
    del site.settings["spool"]
    site.settings["image"] = str(photos / "{trigger}.jpg")
    for state in ("missing", "there"):
        rows, failed = site.check(monkeypatch, camera=False)
        say("photo folder", state, "failed", failed, "config", rows["config"], "spool", rows["spool"])
        photos.mkdir(exist_ok=True)


@pytest.mark.parametrize("which", ["old", "new"])
@pytest.mark.parametrize("slow", [0, .1, .3])
def test_receipt_file(which, slow, tmp_path, monkeypatch):
    """The end of a part reaches the disk ``slow`` seconds late: which form of the test still sees it?"""
    import diag_old_received
    import receipts
    import test_received_result
    store = receipts.Receipts._store

    def late(self, rows):
        time.sleep(slow if any(row[7] is not None or row[8] is not None for row in rows) else 0)
        store(self, rows)
    monkeypatch.setattr(receipts.Receipts, "_store", late)
    module, results = diag_old_received if which == "old" else test_received_result, []
    for n in range(10):
        (tmp_path / f"n{n}").mkdir()
        try:
            module.test_a_new_session_reports_nothing_and_an_earlier_reply_stays(tmp_path / f"n{n}")
            results.append("ok")
        except Exception as error:
            results.append(str(error).splitlines()[0][:60])
    say("receipt", which, "disk late by", slow, "ok", results.count("ok"), "of 10", [r for r in results if r != "ok"][:1])
