"""The first stack survives replacements, another occurrence of the same kind of failure."""
import json

from scripts.acceptance import day_run


def test_first_trace_per_type_and_last_frame(tmp_path, monkeypatch):
    moments = iter([day_run.datetime(2026, 1, 1, hour) for hour in range(1, 5)])
    monkeypatch.setattr(day_run, "now", lambda: next(moments))
    traces = day_run.Tracebacks(tmp_path)

    def trace(caller, kind):
        for line in ("Traceback (most recent call last):",
                     f'  File "personal-folder/{caller}.py", line 12, in request',
                     '    session("personal-value")',
                     '  File "personal-folder/book.py", line 9, in save',
                     "    print(personal_name)",
                     f"{kind}: personal-value"):
            answer = traces.line(line)
        return answer

    a = trace("first", "sqlite3.OperationalError")
    b = trace("other", "ValueError")
    assert trace("again", "sqlite3.OperationalError") == a
    assert trace("another", "ValueError") == b
    raw = (tmp_path / "exceptions.json").read_text(encoding="utf-8")
    assert "personal" not in raw and "again" not in raw
    saved = json.loads(raw)
    assert saved[a] == dict(count=2, first="2026-01-01T01:00:00", last="2026-01-01T03:00:00",
                            stack=["first.py 12 request", "book.py 9 save"])
    assert saved[b]["count"] == 2 and saved[b]["first"] < saved[b]["last"]
    assert saved[b]["stack"] == ["other.py 12 request", "book.py 9 save"]


def test_bad_trace_and_log_do_not_stop_the_next_line(tmp_path):
    from collections import Counter
    from threading import Lock
    from types import SimpleNamespace

    plant = day_run.Plant.__new__(day_run.Plant)
    plant.lock = Lock()
    plant.errors, plant.levels, plant.trace_sites = Counter(), Counter(), Counter()
    plant.traces = day_run.Tracebacks(tmp_path)
    logged = []

    def write(line):
        logged.append(line)
        if len(logged) == 1:
            raise ValueError("log")

    plant.log = SimpleNamespace(info=write)
    plant.traces.kinds["unknown Error"] = {}
    plant.logs([b"Traceback (most recent call last):", b"Error: bad bookkeeping", b"INFO next"])
    assert plant.errors["trace write"] == plant.errors["service log"] == 1
    assert logged[-1] == "INFO next" and plant.levels["INFO"] == 1
