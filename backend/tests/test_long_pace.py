"""The count uses one snapshot but doesn't hold up publication while decoding dirty records."""
from contextlib import closing
import json
import sqlite3

from backend.api.v2 import decision_records, review_pace


def test_commit_while_pace_decodes_a_changed_history(tmp_path, monkeypatch):
    event = dict(actor="one", decision="OK", at="2026-01-01", visibleMs=12)
    item = json.dumps(dict(overrideHistory=[event]))
    with decision_records.connection(tmp_path) as db:
        db.executemany("insert into mes.decisions values(?,'',?)", [("a", item), ("b", item)])
    read, changes = review_pace._read, []

    def inspect(body):
        if not changes:
            with closing(sqlite3.connect(tmp_path / decision_records.FILE, timeout=0)) as writer, writer:
                writer.execute("update decisions set body='{}' where id='b'")
            changes.append(True)
        return read(body)

    monkeypatch.setattr(review_pace, "_read", inspect)
    with decision_records.connection(tmp_path) as db:
        expected = [False, [["one", "2026-01-01", 12]]]
        assert list(review_pace.entries(db)) == [expected, expected]
        assert changes
        assert list(review_pace.entries(db)) == [expected]


def test_dirty_pace_keeps_damaged_records(tmp_path):
    from backend.api.v2 import record_recovery

    with decision_records.connection(tmp_path) as db:
        bodies = [None, "{}", '{"overrideHistory":[]}', '{"overrideHistory":3}',
                  json.dumps(dict(overrideHistory=[], initialReasons=[record_recovery.DAMAGED])),
                  json.dumps(dict(initialReasons=[record_recovery.DAMAGED, "extra"]))]
        db.executemany("insert into mes.decisions values(?,'',?)", list(enumerate(bodies)))
        assert list(review_pace.entries(db)) == [[True, []]] * 4
