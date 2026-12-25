"""Examiner's driver (not for the product): each repair of d74f6b912..d07d3f67f taken out once in a copy of the tree, and the
cases that should notice it. The result of every run stands in the message of its case."""
import ast
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import pytest

ROOT = Path(__file__).resolve().parents[2]
CLIENT, COLLECTOR = "integrations/python/modu_line/__init__.py", "integrations/collector/collector.py"
GATEWAY, RECEIPTS = "integrations/gateway/gateway.py", "integrations/gateway/receipts.py"
T = "integrations/tests/"
REVIEW, RESULT, FAULTS, COLL, LOST = (T + n for n in (
    "test_review_claude_line_2026_12_22.py", "test_received_result.py", "test_faults.py", "test_collector.py", "test_no_photo_lost.py"))
CALL = [REVIEW, "-k", "address or trickle or slow_answer or deadline or remaining or retry or whole or silent"]
STORE = [RESULT]
LATE = [FAULTS, "-k", "slow_past_deadline or late_camera_frame or missing_camera"]
HELD = [COLL, LOST, "-p", "zz_windows"]
JOBS = {
    # name: (changes, tests)
    "base client": ([], CALL),
    "client: as before": ([(CLIENT, None, "zz/old_client.py")], CALL),
    "client: each address gets all that is left": ([(CLIENT, "left / (len(addresses) - i)", "left")], CALL),
    "client: the cut does nothing": ([(CLIENT, "opened.shutdown(socket.SHUT_RDWR)", "pass")], CALL),
    "client: a late connection is used": ([(CLIENT, 'raise TimeoutError("no connection in time")\n            opened', 'left = seconds\n            opened')], CALL),
    "client: remainingMs from before the connection": ([(CLIENT, "int((end - time.monotonic()) * 1000)", "int(left * 1000)")], CALL),
    "base stores": ([], STORE),
    "stores: a thread for each, as before": ([(RECEIPTS, None, "zz/old_receipts.py")], STORE),
    "stores: photo asked for before the record is stored": ([(GATEWAY, "if await asyncio.to_thread(part.record.wait, config.poll):", "if True:")], STORE),
    "stores: pass shown before it is stored": ([(GATEWAY, "await asyncio.wait_for(asyncio.wrap_future(receipts.show(target)), max(0, target.remaining()))", "receipts.show(target)")], STORE),
    "stores: no limit on the wait for the pass": ([(GATEWAY, "await asyncio.wait_for(asyncio.wrap_future(receipts.show(target)), max(0, target.remaining()))", "await asyncio.wrap_future(receipts.show(target))")], STORE),
    "stores: newest first": ([(RECEIPTS, "batch = self.queue[:]", "self.queue.reverse(); batch = self.queue[:]")], STORE),
    "stores: both layers off, a late pass is shown": ([
        (GATEWAY, "await asyncio.wait_for(asyncio.wrap_future(receipts.show(target)), max(0, target.remaining()))", "await asyncio.wrap_future(receipts.show(target))"),
        (GATEWAY, 'return "deadline" if now >= part.deadline_at else None', "return None"),
        (GATEWAY, "if clock() < passing.deadline_at:", "if True:"), (GATEWAY, "late = now >= passing.deadline_at", "late = False"),
        (GATEWAY, "limit = min(limit, max(0, passing.deadline_at - clock()))", "pass")], STORE),
    "base late": ([], LATE),
    "late: the part gets 1 s more than it has": ([(GATEWAY, "return config.deadline - (min(.3, config.deadline / 10) if margin is None else margin)", "return config.deadline + 1.0")], LATE),
    "late: 0.5 s more than it has": ([(GATEWAY, "return config.deadline - (min(.3, config.deadline / 10) if margin is None else margin)", "return config.deadline + .5")], LATE),
    "late: only the client looks at the clock": ([
        (GATEWAY, 'return "deadline" if now >= part.deadline_at else None', "return None"),
        (GATEWAY, "if clock() < passing.deadline_at:", "if True:"), (GATEWAY, "late = now >= passing.deadline_at", "late = False"),
        (GATEWAY, "late = clock() >= part.deadline_at", "late = False")], LATE),
    "late: nobody looks at the clock": ([
        (GATEWAY, 'return "deadline" if now >= part.deadline_at else None', "return None"),
        (GATEWAY, "if clock() < passing.deadline_at:", "if True:"), (GATEWAY, "late = now >= passing.deadline_at", "late = False"),
        (GATEWAY, "limit = min(limit, max(0, passing.deadline_at - clock()))", "pass"),
        (GATEWAY, "max(0, target.remaining()))", "30)"),
        (GATEWAY, "deadline=part.deadline_at, stop=part.closed", "deadline=None, stop=part.closed"),
        (GATEWAY, "late = clock() >= part.deadline_at", "late = False")], LATE),
    "base held": ([], HELD),
    "held: the collector as before": ([(COLLECTOR, None, "zz/old_collector.py")], HELD),
    "held: photo without a part, one try": ([(COLLECTOR, "replace_file(temporary, folder / name)", "os.replace(temporary, folder / name)")], HELD),
    "held: photo of the part, one try": ([(COLLECTOR, "replace_file(temporary, self.folder / name)", "os.replace(temporary, self.folder / name)")], HELD),
    "held: the refusal leaves _place": ([(COLLECTOR, "            if not sharing_error(error):\n                raise\n            LOG.warning(\"%s not placed", "            raise\n            LOG.warning(\"%s not placed")], HELD),
    "held: the cleanup raises": ([(COLLECTOR, "                except PermissionError as error:\n                    if not sharing_error(error):\n                        raise\n        return placed", "                except ZeroDivisionError:\n                    pass\n        return placed")], HELD),
    "held: no marker when the file is held": ([(COLLECTOR, "        gone, placed = take_away(), False\n", "        gone, placed = take_away(), False\n        if gone is False:\n            return False\n")], HELD),
    "held: no second try to take it away": ([(COLLECTOR, "            if gone is False:\n                gone = take_away()\n", "")], HELD),
    "held: line for a third frame too": ([(COLLECTOR, " and not (self.folder / marker).exists():", ":")], HELD),
    "held: every refusal is taken for a held file": ([(COLLECTOR, "            if not sharing_error(error):\n                raise\n            LOG.warning(\"%s not placed", "            LOG.warning(\"%s not placed")], HELD),
}
FOUND, LOCK = {}, threading.Lock()


def tree(folder, changes):
    for entry in ROOT.iterdir():
        if entry.name not in ("integrations", ".git", ".pytest_cache"):
            (folder / entry.name).symlink_to(entry)
    shutil.copytree(ROOT / "integrations", folder / "integrations", ignore=shutil.ignore_patterns("__pycache__", "test_zz_examiner.py", "conftest_all"))
    conftest = folder / "integrations/tests/conftest.py"
    conftest.write_text(conftest.read_text(encoding="utf-8").split("# examiner")[0], encoding="utf-8")
    for name, old, new in changes:
        path = folder / name
        if old is None:
            path.write_text((ROOT / new).read_text(encoding="utf-8"), encoding="utf-8")
            continue
        text = path.read_text(encoding="utf-8")
        assert text.count(old) == 1, (name, text.count(old), old)
        path.write_text(text.replace(old, new), encoding="utf-8")


def one(name, base):
    changes, tests = JOBS[name]
    folder = base / re.sub(r"\W+", "-", name)
    folder.mkdir()
    start = time.monotonic()
    try:
        tree(folder, changes)
        if tests is HELD:
            path = folder / COLL
            text = path.read_text(encoding="utf-8")
            text = text.replace('skipif(os.name != "nt"', "skipif(False")
            body = re.search(r"@contextmanager\ndef opened\(path, write\):.*?\n\n\n", text, re.S).group(0)
            path.write_text(text.replace(body, "@contextmanager\ndef opened(path, write):\n    with open(path, 'rb'):\n        yield\n\n\n"), encoding="utf-8")
            assert "skipif(False" in path.read_text(encoding="utf-8")
        got = subprocess.run([sys.executable, "-m", "pytest", "-q", "-rf", "--tb=line", "-p", "no:cacheprovider", f"--basetemp={folder}/tmp", *tests],
                             cwd=folder, capture_output=True, text=True, timeout=900)
        lines = got.stdout.splitlines()
        failed = [re.sub(r"^FAILED integrations/tests/", "", l)[:150] for l in lines if l.startswith("FAILED")]
        last = lines[-1] if lines else got.stderr[-600:]
        if got.returncode not in (0, 1):
            last += " EXIT %d %s" % (got.returncode, (got.stdout + got.stderr)[-900:])
    except Exception as error:
        failed, last = [], f"{type(error).__name__}: {str(error)[:900]}"
    return f"{name} [{time.monotonic() - start:.0f} s]: {last}", failed


@pytest.fixture(scope="session")
def results(tmp_path_factory):
    base = tmp_path_factory.mktemp("undo")
    with ThreadPoolExecutor(3) as pool:
        return dict(zip(JOBS, pool.map(lambda name: one(name, base), JOBS)))


@pytest.mark.parametrize("name", JOBS)
def test_undo(results, name):
    head, failed = results[name]
    pytest.fail("\n".join(["RESULT " + head, *("  " + f for f in failed[:14]), f"  ({len(failed)} failed)"]), pytrace=False)


def test_probe():
    got = subprocess.run([sys.executable, "zz/serve_probe.py"], cwd=ROOT, capture_output=True, text=True, timeout=600)
    pytest.fail("RESULT probe\n" + got.stdout[-7000:] + got.stderr[-1500:], pytrace=False)
