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
GATE = (GATEWAY, 'return "deadline" if now >= part.deadline_at else None', "return None")
FRAME = [(GATEWAY, "if clock() < passing.deadline_at:", "if True:"), (GATEWAY, "late = now >= passing.deadline_at", "late = False"),
         (GATEWAY, "limit = min(limit, max(0, passing.deadline_at - clock()))", "pass")]
LOOP = (GATEWAY, "late = clock() >= part.deadline_at", "late = False")
WAIT = (GATEWAY, "max(0, target.remaining()))", "30)")
ASK = [(GATEWAY, "deadline=part.deadline_at, stop=part.closed", "deadline=None, stop=part.closed"), (GATEWAY, "timeout=config.deadline, commissioning", "timeout=config.deadline + 5, commissioning")]
OLD = [(T + "linesim.py", None, "zz/old_linesim.py"), (FAULTS, None, "zz/old_faults.py")]
MORE = [RESULT, REVIEW, *(T + n for n in ("test_no_pass.py", "test_handshake.py", "test_crosscheck_line_2026_12_22.py", "test_crosscheck_line_2026_12_20.py"))]
CASES = {"only the client looks at the clock": [GATE, *FRAME, LOOP, WAIT], "only the client does not": ASK, "nobody, the client included": [GATE, *FRAME, LOOP, WAIT, *ASK]}
JOBS = {}
VERIFIED = (COLLECTOR, "return not self.owed and (", "return (")
BEHIND = [REVIEW, "-k", "stays_one_photo_behind"]
ARG = (REVIEW, "def test_camera_that_stays_one_photo_behind(tmp_path, server):", "def test_camera_that_stays_one_photo_behind(tmp_path, server, proven):")
ALOOF = (GATEWAY, "        temporary = self.folder / \".armed.json.tmp\"\n", "        temporary = self.folder / \".armed.json.tmp\"; time.sleep(%s)\n")
JOBS["behind: base"] = ([], BEHIND)
JOBS["behind: the rule for a missing frame off"] = ([VERIFIED], BEHIND)
JOBS["behind: a proven camera"] = ([ARG], BEHIND)
JOBS["behind: a proven camera, the rule off"] = ([ARG, VERIFIED], BEHIND)
TAKE_ALL = [(COLLECTOR, "            return captured >= armed.armed_at\n", "            return True\n"), (COLLECTOR, "return not self.owed and (", "return True or (")]
PAIR = [REVIEW, "-k", "stays_one_photo_behind or late_exposure_after"]
ARG2 = (REVIEW, "def test_late_exposure_after_a_line_pause(tmp_path, server):", "def test_late_exposure_after_a_line_pause(tmp_path, server, proven):")
JOBS["both: every photo is taken for the part"] = (TAKE_ALL, PAIR)
JOBS["both: a proven camera"] = ([ARG, ARG2], PAIR)
JOBS["both: a proven camera, every photo is taken for the part"] = ([ARG, ARG2, *TAKE_ALL], PAIR)
for wait in (.1, .25, .5):
    JOBS[f"behind: armed.json {wait} s late"] = ([(ALOOF[0], ALOOF[1], ALOOF[2] % wait)], BEHIND)
G1 = [T + f"test_{n}.py" for n in ("crosscheck_line_2026_12_20", "crosscheck_line_2026_12_22", "crosscheck_line_round_2026_12_23", "handshake", "mqtt_output", "no_pass", "no_photo_lost")]
G2 = [T + f"test_{n}.py" for n in ("protocols", "received_result", "review_claude_line_2026_12_22", "review_mqtt_code_2026_12_19", "review_line_windows_2026_12_18", "windows", "review_commission_2026_12_19", "part_code", "opcua_security", "measure", "gige")]
for wait in (.15, .35):
    slow = [(RECEIPTS, "        if not results:\n            return\n", f"        if not results:\n            return\n        time.sleep({wait})\n"),
            (RECEIPTS, "        if not rows:\n            return\n", f"        if not rows:\n            return\n        time.sleep({wait})\n")]
    for label, tests in (("the short tests, first half", G1), ("the short tests, second half", G2), ("the matrix", [FAULTS])):
        JOBS[f"each transaction {wait} s longer: {label}"] = (slow, tests)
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
                             cwd=folder, capture_output=True, text=True, timeout=1800)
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
    pytest.fail("\n".join(["RESULT " + head, *("  " + f for f in failed[:70]), f"  ({len(failed)} failed)"]), pytrace=False)
