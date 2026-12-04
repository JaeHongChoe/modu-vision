"""Maintain inspection status counts in the same SQLite transaction as each result or review."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import json
import sqlite3

_upgrades = ThreadPoolExecutor(max_workers=2, thread_name_prefix="inspection-counts")


def installed(db):
    return bool(db.execute("SELECT 1 FROM sqlite_master WHERE name='status_counts'").fetchone())


def initialize(db):
    db.execute("CREATE TABLE IF NOT EXISTS evidence(pid INTEGER PRIMARY KEY, details TEXT NOT NULL)")
    db.execute("CREATE INDEX IF NOT EXISTS completed_photo_ids ON photos(id) WHERE result IS NOT NULL")
    db.execute("""CREATE INDEX IF NOT EXISTS defect_order ON photos(coalesce(-json_extract(result,'$.defectScore'),-2),id)
                  WHERE result IS NOT NULL""")
    db.execute("""CREATE INDEX IF NOT EXISTS held_good_ids ON photos(id)
                  WHERE json_extract(result,'$.heldModelGood')=1""")
    db.execute("""CREATE INDEX IF NOT EXISTS completed_verdict_ids
                  ON photos(json_extract(result,'$.verdict'),id) WHERE result IS NOT NULL""")
    db.execute("""CREATE INDEX IF NOT EXISTS blocked_photo_ids ON evidence(pid)
                  WHERE json_extract(details,'$.needsReview')=1""")
    db.execute("""CREATE VIEW status_values AS
        SELECT id, processed, json_quote(coalesce(decision, verdict, prediction)) AS bucket,
               (decision IS NULL AND verdict='REVIEW') IS 1 AS pending, blocked
          FROM (SELECT id, result IS NOT NULL AS processed, json_extract(result,'$.prediction') AS prediction,
                  CASE WHEN blocked OR errored THEN 'REVIEW' ELSE json_extract(result,'$.verdict') END AS verdict,
                  CASE WHEN blocked OR (errored AND decision!='NG') THEN NULL ELSE decision END AS decision, blocked
             FROM (SELECT p.*, coalesce(json_extract(e.details,'$.needsReview'),0)=1 AS blocked,
                     (json_extract(result,'$.processingError') IS NOT NULL OR json_extract(result,'$.reason') IN
                     ('processing_failed','unreadable','too_large','engine_error','model_evidence_unavailable')) AS errored
                     FROM photos p LEFT JOIN evidence e ON p.id=e.pid))""")
    db.execute("""CREATE TABLE status_items(id INTEGER PRIMARY KEY, processed, bucket, pending, blocked)""")
    db.execute("""CREATE TABLE status_counts(processed, bucket, pending, blocked, n INTEGER NOT NULL,
                                              PRIMARY KEY(processed,bucket,pending,blocked)) WITHOUT ROWID""")
    db.execute("""CREATE TRIGGER add_status AFTER INSERT ON status_items BEGIN
        INSERT INTO status_counts VALUES(NEW.processed, NEW.bucket, NEW.pending, NEW.blocked, 1)
        ON CONFLICT DO UPDATE SET n=n+1; END""")
    db.execute("""CREATE TRIGGER remove_status AFTER DELETE ON status_items BEGIN
        UPDATE status_counts SET n=n-1 WHERE (processed,bucket,pending,blocked)=
            (OLD.processed,OLD.bucket,OLD.pending,OLD.blocked);
        DELETE FROM status_counts WHERE n=0; END""")
    for table, key, columns in (("photos","id","result,decision"), ("evidence","pid","details")):
        for event, clause, row in (("insert","INSERT","NEW"), ("update","UPDATE OF "+columns,"NEW"), ("delete","DELETE","OLD")):
            db.execute(f"""CREATE TRIGGER status_{table}_{event} AFTER {clause} ON {table} BEGIN
                DELETE FROM status_items WHERE id={row}.{key};
                INSERT INTO status_items SELECT * FROM status_values WHERE id={row}.{key}; END""")
    db.execute("INSERT INTO status_items SELECT * FROM status_values")


def _connect(root):
    return closing(sqlite3.connect((root / "run.sqlite").resolve().as_uri() + "?mode=rw", uri=True, timeout=30))


def _upgrade(root):
    with _connect(root) as db, db:
        db.execute("BEGIN IMMEDIATE")
        if not installed(db):
            initialize(db)


def ensure(root):
    with _connect(root) as db:
        if installed(db):
            return
    _upgrades.submit(_upgrade,root).result()


def read(db):
    rows = list(db.execute("SELECT * FROM status_counts"))
    total = sum(r["n"] for r in rows)
    blocked = sum(r["n"] for r in rows if r["blocked"])
    buckets = [dict(bucket=json.loads(r["bucket"]), pending=r["pending"], n=r["n"])
               for r in rows if r["processed"]]
    return total, blocked, buckets
