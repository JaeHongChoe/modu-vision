import json
import sqlite3

from backend.compare_readings import replay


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


def test_large_replay_reads_one_photo_at_a_time(tmp_path):
    import tracemalloc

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
    tracemalloc.start()
    try:
        counts = replay(tmp_path, "reader", lambda *_: {"verdict": "NG"}, lambda _: None)
        assert tracemalloc.get_traced_memory()[1] < 4 * 1024**2
    finally:
        tracemalloc.stop()
    assert counts == {"compared": count, "changed": count, "unavailable": 0}


def test_one_record_that_is_no_text_does_not_stop_the_comparison(tmp_path):
    (tmp_path / "v2").mkdir()
    good = json.dumps(dict(decisionId="line-2", name="part.png", modelId="old", modelVerdict="OK", verdict="합격", photoHash="d"))
    with sqlite3.connect(tmp_path / "v2" / "line-decisions.sqlite") as db:
        db.execute("create table decisions(id text primary key,at text,body text)")
        db.execute("create table field_images(digest text,data blob)")
        db.execute("insert into field_images values('d',?)", (b"synthetic",))
        db.execute("insert into decisions values('line-1','1',cast(? as text))", (b'{"name": "\xff"}',))
        db.execute("insert into decisions values('line-2','2',?)", (good,))
    reports = []
    counts = replay(tmp_path, "current", lambda name, image: {"verdict": "NG"}, reports.append)
    assert counts == {"compared": 1, "changed": 1, "unavailable": 1}
    assert reports[0] == {"record": "line-1", "unavailable": "record_unreadable"} and reports[1]["record"] == "line-2"
