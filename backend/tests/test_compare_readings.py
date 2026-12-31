from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys

import pytest

from backend.compare_readings import replay
from backend.tests.prepared_installation import prepare

REPO = Path(__file__).resolve().parents[2]
# The command itself, with a check of the restored records that takes ``seconds`` and hangs after ``stalled`` of them.
COMMAND = """
import sys, time
from backend import compare_readings, team_restore, upgrade_comparison
seconds, upgrade_comparison.STALLED = float(sys.argv.pop(1)), float(sys.argv.pop(1))
restored = team_restore.restore
def restore(*args):
    restored(*args)
    from backend.api.v2 import carried
    rebuild = carried.rebuild
    def slow(*args, **kwargs):
        print("the records are checked", file=sys.stderr)
        time.sleep(seconds)
        return rebuild(*args, **kwargs)
    carried.rebuild = slow
team_restore.restore = restore
if len(sys.argv) > 5:
    from types import SimpleNamespace
    status = int(sys.argv.pop())
    compare_readings.ask = lambda *args, **sent: (SimpleNamespace(is_success=False, status_code=status), {})
compare_readings.main()
"""


def python(*args, **env):
    return subprocess.run([sys.executable, *map(str, args)], cwd=REPO, capture_output=True, encoding="utf-8",
                          env={**os.environ, "PYTHONPATH": str(REPO), "CUDA_VISIBLE_DEVICES": "", **env}, timeout=240)


@pytest.fixture(scope="module")
def earlier(tmp_path_factory):
    """(project, model, backup) of an earlier release: this one has not yet read its records by its own rules."""
    root = tmp_path_factory.mktemp("earlier")
    data = root / "data"
    prepare(data)
    (data / "projects").mkdir(parents=True)
    seeded = python("backend/tests/upgrade_site.py", data)
    assert seeded.returncode == 0, seeded.stderr[-3000:]
    site = json.loads(seeded.stdout.splitlines()[-1])
    ledger, = data.glob("projects/*/v2/line-decisions.sqlite")
    with closing(sqlite3.connect(ledger)) as db, db:
        assert db.execute("update carry_index set version=version-1").rowcount == 1
    archive = root / "earlier.tar.gz"
    done = python("-m", "backend.team_restore", "backup", data, archive)
    assert done.returncode == 0, done.stderr[-3000:]
    return site["project"], site["model"], archive


def compared(earlier, tmp_path, seconds, stalled, *answer):
    project, model, archive = earlier
    return python("-c", COMMAND, seconds, stalled, project, archive, "--model", model, *answer, TMPDIR=str(tmp_path))


def test_a_backup_of_an_earlier_release_is_compared_once_its_records_are_checked(earlier, tmp_path):
    done = compared(earlier, tmp_path, 4, 60)   # longer than a request waits for the check
    assert done.returncode == 0, done.stderr[-3000:]
    assert "the records are checked" in done.stderr
    assert json.loads(done.stdout.splitlines()[-1]) == {"summary": {"compared": 6, "changed": 0, "unavailable": 0}}, done.stdout


def test_a_check_that_does_not_end_is_said_and_no_photo_is_called_unavailable(earlier, tmp_path):
    done = compared(earlier, tmp_path, 3600, 5)
    assert done.returncode == 1 and done.stdout == ""
    assert "사진을 다시 판독하지 못했습니다" in done.stderr and "진행되지 않았습니다" in done.stderr
    assert not list(tmp_path.glob("modu-compare-*"))   # the restored copy is gone


def test_a_project_that_cannot_be_opened_ends_the_comparison(earlier, tmp_path):
    """Its records are not up to date then: no photo is compared and none is called unavailable."""
    done = compared(earlier, tmp_path, 0, 60, 500)
    assert done.returncode == 1 and done.stdout == "" and "Traceback" not in done.stderr
    assert "사진을 다시 판독하지 못했습니다. 프로젝트를 열지 못했습니다(500)" in done.stderr


def test_reread_detects_text_and_keeps_the_stored_decision(tmp_path):
    run = tmp_path / "v2" / "inspections" / ("a" * 32)
    run.mkdir(parents=True)
    ledger = run / "run.sqlite"
    with sqlite3.connect(ledger) as db:
        db.execute("create table run(spec text)")
        db.execute("insert into run values(?)", ('{"modelId":"old"}',))
        db.execute("create table photos(id integer,name text,result text,decision text)")
        original = json.dumps({"verdict": "OK", "readings": [{"text": " A ", "verdict": "OK"}]})
        db.executemany("insert into photos values(?,?,?,?)", [
            (1, "text.png", original, "NG"),
            (2, "missing.png", original, None),
        ])
    (run / "1").write_bytes(b"synthetic")
    before = ledger.read_bytes()
    reports = []

    def predict(name, image):
        assert (name, image) == ("text.png", b"synthetic")
        return {"verdict": "OK", "readings": [{"text": "A", "verdict": "OK"}]}

    counts = replay(tmp_path, "current", predict, reports.append)
    assert counts == {"compared": 1, "changed": 1, "unavailable": 1}
    assert reports[0]["recordedModelId"] == "old"
    assert reports[0]["recordedDecision"] == "NG"
    assert reports[0]["changes"]["readings"]["recorded"][0]["text"] == " A "
    assert reports[0]["changes"]["readings"]["current"][0]["text"] == "A"
    assert reports[1]["unavailable"] == "original_unavailable"
    assert ledger.read_bytes() == before


def test_a_damaged_record_is_named_and_the_others_are_read_again(tmp_path):
    good = '{"verdict":"OK"}'

    def ledger(letter, spec, *rows):
        run = tmp_path / "v2" / "inspections" / (letter * 32)
        run.mkdir(parents=True)
        with sqlite3.connect(run / "run.sqlite") as db:
            db.execute("create table run(spec text)")
            db.execute("insert into run values(?)", (spec,))
            db.execute("create table photos(id integer primary key,name text,result text,decision text)")
            db.executemany("insert into photos values(?,?,cast(? as text),null)", rows)
        for row in rows:
            (run / str(row[0])).write_bytes(b"synthetic")
        return run

    ledger("a", "{}", (1, "1.png", "{"), (2, "2.png", good), (3, "3.png", b'{"verdict":"\xff"}'), (4, "4.png", good))
    ledger("b", "{", (1, "b.png", good))
    (ledger("c", "{}", (1, "c.png", good)) / "run.sqlite").write_bytes(b"no database at all" * 100)
    ledger("d", "{}", (1, "d.png", good))
    with sqlite3.connect(tmp_path / "v2" / "line-decisions.sqlite") as db:
        db.execute("create table decisions(id text primary key, at text, body text)")
        db.executemany("insert into decisions values(?,?,?)", [
            ("line-1", "1", "{"),
            ("line-2", "2", '{"decisionId":"line-2","name":"line.png","modelVerdict":"OK"}')])
    reports, seen = [], []
    counts = replay(tmp_path, "current", lambda name, _: seen.append(name) or {"verdict": "OK"}, reports.append)
    assert seen == ["2.png", "4.png", "d.png"]
    assert [(row["record"], row["unavailable"]) for row in reports] == [
        ("a" * 32 + "/1", "record_unreadable"), ("a" * 32 + "/3", "record_unreadable"), ("b" * 32, "record_unreadable"),
        ("c" * 32, "record_unreadable"), ("line-1", "record_unreadable"), ("line-2", "original_unavailable")]
    assert counts == {"compared": 3, "changed": 0, "unavailable": 6}


# In a process of its own: ``tracemalloc`` counts the memory of every thread of a process, so whatever earlier tests left
# running would be counted into the replay.
MEASURED = """
import sys, tracemalloc
from pathlib import Path
from backend.compare_readings import replay

held = []
def predict(name, image):
    if sys.argv[2] == "all photos at once":
        held.append(image)
    return {"verdict": "NG"}

tracemalloc.start()
counts = replay(Path(sys.argv[1]), "reader", predict, lambda _: None)
print(tracemalloc.get_traced_memory()[1], *(counts[key] for key in ("compared", "changed", "unavailable")))
"""


def test_large_replay_reads_one_photo_at_a_time(tmp_path):
    run = tmp_path / "v2" / "inspections" / ("b" * 32)
    run.mkdir(parents=True)
    count = 3000
    with sqlite3.connect(run / "run.sqlite") as db:
        db.execute("create table run(spec text)")
        db.execute("insert into run values('{}')")
        db.execute("create table photos(id integer primary key,name text,result text,decision text)")
        db.executemany("insert into photos values(?, 'test.png', ?, null)",
                       ((i, '{"verdict":"OK"}') for i in range(count)))
    sample = b'x' * 8192
    for i in range(count):
        (run / str(i)).write_bytes(sample)

    def measured(held):
        done = subprocess.run([sys.executable, "-c", MEASURED, str(tmp_path), held], capture_output=True, text=True, timeout=120,
                              cwd=Path(__file__).parents[2])
        assert done.returncode == 0, done.stderr
        peak, *counts = map(int, done.stdout.split())
        assert counts == [count, count, 0]
        return peak

    assert measured("one photo at a time") < 4 * 1024**2
    assert measured("all photos at once") > 4 * 1024**2   # the measure sees it when they are kept


def test_one_record_that_is_no_text_does_not_stop_the_comparison(tmp_path):
    (tmp_path / "v2").mkdir()
    digest = hashlib.sha256(b"synthetic").hexdigest()
    good = json.dumps(dict(decisionId="line-2", name="part.png", modelId="old", modelVerdict="OK", verdict="합격", photoHash=digest))
    with sqlite3.connect(tmp_path / "v2" / "line-decisions.sqlite") as db:
        db.execute("create table decisions(id text primary key,at text,body text)")
        db.execute("create table field_images(digest text,data blob)")
        db.execute("insert into field_images values(?,?)", (digest, b"synthetic"))
        db.execute("insert into decisions values('line-1','1',cast(? as text))", (b'{"name": "\xff"}',))
        db.execute("insert into decisions values('line-2','2',?)", (good,))
    reports = []
    counts = replay(tmp_path, "current", lambda name, image: {"verdict": "NG"}, reports.append)
    assert counts == {"compared": 1, "changed": 1, "unavailable": 1}
    assert reports[0] == {"record": "line-1", "unavailable": "record_unreadable"} and reports[1]["record"] == "line-2"
