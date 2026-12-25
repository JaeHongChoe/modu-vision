"""Diagnosis only: the cases of 51709316087 with the client as it was and as it is, with and without writing threads."""
from functools import partial
import os
from pathlib import Path
import re
import sys
import threading
import time

import pytest

import diag_old_client
import linesim
import test_faults

HERE = str(Path(__file__).resolve().parent)
HOST = linesim.WINDOWS_HOST
HEAD = f"import sys; sys.path.append({HERE!r})\n"
OLD = "import diag_old_client; sys.modules['modu_line'] = diag_old_client\n"
MODES = linesim.MODES


def host(which):
    text = HOST.replace("stop = threading.Event()", "import diag_trace; diag_trace.install()\nstop = threading.Event()", 1)
    assert text != HOST
    return HEAD + (OLD if which == "old" else "") + text


def lines_of(folder):
    out = []
    for log in sorted(folder.rglob("gateway.log")):
        out += log.read_text(encoding="utf-8", errors="replace").splitlines()
    return out


@pytest.fixture
def load(request, tmp_path):
    stop, writes = threading.Event(), []

    def write(n):
        block = os.urandom(1 << 20)
        while not stop.is_set():
            start = time.monotonic()
            with open(tmp_path / f"load{n}", "wb") as file:
                for _ in range(16):
                    file.write(block)
                file.flush()
                os.fsync(file.fileno())
            writes.append(time.monotonic() - start)
    threads = [threading.Thread(target=write, args=(n,)) for n in range(4 if request.param else 0)]
    for thread in threads:
        thread.start()
    yield request.param
    stop.set()
    for thread in threads:
        thread.join()
    if writes:
        print(f"DIAG load: {len(writes)} writes of 16 MB, longest {max(writes):.2f} s", flush=True)


ROUNDS = [(False, n) for n in range(3)] + [(True, 0)]


@pytest.mark.parametrize("load,n", ROUNDS, indirect=["load"])
def test_faults_old_new(load, n, tmp_path, monkeypatch):
    monkeypatch.setattr(test_faults, "Line", partial(linesim.Line, deadline=1.0))   # as it was
    for mode in MODES:
        for name in ("next_number_without_returning_to_zero_is_recheck", "reused_number_needs_its_own_new_frame"):
            for which in (("old", "new") if n % 2 else ("new", "old")):
                monkeypatch.setattr(linesim, "WINDOWS_HOST", host(which))
                folder = tmp_path / f"{which}-{mode}-{name[:4]}"
                folder.mkdir()
                start, failed = time.monotonic(), None
                try:
                    getattr(test_faults, "test_" + name)(mode, folder)
                except Exception as error:   # AssertionError and the time limits of the simulator
                    failed = type(error).__name__
                found = lines_of(folder)
                print("DIAG", "load" if load else "calm", n, which, mode, name[:4], "FAILS " + failed if failed else "ok",
                      f"{time.monotonic() - start:.1f} s", flush=True)
                trace = [line for line in found if line.startswith("TRACE")]
                for line in ([l[:400] for l in found if not l.startswith((">>>>>", "Traceback"))][-60:] if failed else
                             [max(trace, key=lambda l: float(re.search(r"took ([\d.]+)", l)[1]))[:300]] if trace else []):
                    print("DIAG    ", line, flush=True)
