"""Temporary measurement: the ledger is written back while the running service has the empty file open."""
import json, os, sqlite3, threading, time
from contextlib import closing

import pytest

from backend.tests.test_unreadable_files_2026_12_24 import *  # noqa
from backend.tests.test_unreadable_files_2026_12_24 import PASS, REVIEW, ledger_of, plant, stopped_now, told  # noqa
from backend.tests.test_team_server import team  # noqa

CASES = ([("test", 0, n) for n in range(24)] + [("burn", 0, n) for n in range(36)]
         + [("wal", d, n) for d in (0, .002, .01, .03) for n in range(5)]
         + [("sweep", n * .02, 0) for n in range(40)])


def wait(what, seconds):
    began = time.monotonic()
    while time.monotonic() - began < seconds:
        if what():
            return round(time.monotonic() - began, 2)
        time.sleep(.05)


@pytest.mark.parametrize("way,gap,n", CASES, ids=[f"{w}-{int(g * 1000)}-{n}" for w, g, n in CASES])
def test_overlap(plant, told, way, gap, n, caplog):  # noqa: F811
    odd, kept, before = plant.odd, [], len(told.verdicts(plant.odd.run))
    file = ledger_of(odd)

    def damage():
        with closing(sqlite3.connect(file)) as db:
            db.execute("pragma wal_checkpoint(truncate)")
        kept.append(file.read_bytes())
        with file.open("r+b") as out:
            out.seek(4096)
            out.write(b"\xff" * (len(kept[0]) - 4096))
    plant.restarted(damage)
    assert wait(lambda: isinstance(stopped_now(plant, odd), dict), 60) is not None
    assert wait(lambda: plant.folder(odd) == REVIEW, 60) is not None
    stop, seen = threading.Event(), None
    if way == "burn":
        def spin():
            while not stop.is_set():
                sum(range(200))
        for _ in range(4):
            threading.Thread(target=spin, daemon=True).start()
    for more in file.parent.glob(file.name + "-*"):
        more.unlink()
    began = time.monotonic()
    with file.open("wb") as out:
        opened = time.monotonic()
        if way == "wal":
            while time.monotonic() - opened < 5 and not any(
                    one.exists() and one.stat().st_size for one in (file, file.with_name(file.name + "-wal"), file.with_name(file.name + "-journal"))):
                pass
            time.sleep(gap)
        elif way == "sweep":
            time.sleep(gap)
        seen = {one.name[len(file.name):]: one.stat().st_size for one in file.parent.glob(file.name + "*")}
        out.write(kept[0])
        out.flush()
        window = time.monotonic() - opened
    stop.set()
    started = wait(lambda: stopped_now(plant, odd) is None, 90)
    back = wait(lambda: stopped_now(plant, odd) is None and plant.folder(odd) == PASS, 20 if started is None else 75)
    wait(lambda: told.verdicts(odd.run)[before:] == [REVIEW, PASS], 5)
    try:
        with closing(sqlite3.connect(file)) as db:
            state = dict(check=db.execute("pragma quick_check(1)").fetchone()[0])
            for table in ("hook", "decisions", "copy_files", "live_copy_returns", "notice_told"):
                state[table] = db.execute(f"select count(*) from {table}").fetchone()[0]
            state["returns"] = db.execute("select state,detail,target from live_copy_returns").fetchall()
    except Exception as exc:  # noqa: BLE001
        state = repr(exc)
    line = (f"OVERLAP {way} {gap:.3f} #{n} window {window * 1000:.1f}ms files {json.dumps(seen)} started {started} back {back} "
            f"told {told.verdicts(odd.run)[before:]} size {len(kept[0])}->{file.stat().st_size} {state}")
    print(line)
    assert started is not None and back is not None and told.verdicts(odd.run)[before:] == [REVIEW, PASS], line
