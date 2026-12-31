"""Maintain inspection status counts in the same SQLite transaction as each result or review."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from contextvars import copy_context
import json
import logging
import sqlite3

from . import record_wait
from . import stored_values
from .decision_reasons import MESSAGES, SOURCE_WAITING

_upgrades = ThreadPoolExecutor(max_workers=2, thread_name_prefix="inspection-counts")


def installed(db):
    return bool(db.execute("SELECT 1 FROM sqlite_master WHERE name='status_counts'").fetchone())


def _parts(db):
    found = {row[0] for row in record_wait.first(db, """SELECT name FROM sqlite_master
        WHERE (type='table' AND name IN ('status_counts','withdrawn_records','preview_repairs','held_copies_checked'))
        OR (type='index' AND name IN ('held_reject_ids','invalidated_input_ids','invalidated_model_ids',
                                      'handled_ids','decided_photo_ids','unreadable_result_ids'))""")}
    # The index of decided photos exists only where the photos table records who decided (``index_decided``).
    if DECIDED_INDEX not in found and not decided_columns(db):
        found.add(DECIDED_INDEX)
    return found


def shaped(db):
    """Whether everything a reader needs is there. The remaining marker only concerns copies in a watch's folders."""
    return len(_parts(db) - {"held_copies_checked"}) == 9


def ready(db):
    return len(_parts(db)) == 10


# Audit choices must not leak through their relative position, including at a page boundary.
# Like photos without a score, they are checked first, ordered by stable photo number.
def review_order(score="json_extract(result,'$.defectScore')"):
    return f"CASE WHEN json_extract(result,'$.fieldAssignment.stream')='audit' THEN -2 ELSE coalesce(-{score},-2) END"


def create_review_order(db):
    db.execute(f"""CREATE INDEX IF NOT EXISTS blind_review_order ON photos(({review_order()}),id)
                  WHERE result IS NOT NULL""")


def ensure_review_order(db):
    if db.execute("SELECT 1 FROM sqlite_master WHERE type='index' AND name='blind_review_order'").fetchone():
        return
    with db:
        create_review_order(db)
        db.execute("DROP INDEX IF EXISTS defect_order")


DECIDED_INDEX = "decided_photo_ids"


def decided_columns(db):
    """Whether the photos table records a decision and who made it (a run of an early version may not)."""
    return {"id", "decision", "reviewer"} <= {row[1] for row in db.execute("PRAGMA table_info(photos)")}


def index_decided(db):
    """The photos a person decided, with the decision and its author, readable without the model results
    (``review_claims``: a decision an earlier version left without history rows). Older runs get it in the
    upgrade step (``ready``); a photos table without those columns gets none."""
    if decided_columns(db):
        db.execute(f"CREATE INDEX IF NOT EXISTS {DECIDED_INDEX} ON photos(id, decision, reviewer) "
                   "WHERE decision IS NOT NULL")


def _index_reject_stop(db):
    # Reasons are immutable once a result is written. Older runs get the same partial index once.
    db.execute("""CREATE INDEX IF NOT EXISTS held_reject_ids ON photos(id)
                  WHERE json_extract(result,'$.reason')='reject_suspended'""")


# The state of a record without a picture that a person closed: no verdict, and nothing waits (HANDLED in the list).
HANDLED = "HANDLED"
IS_HANDLED = "json_type(result,'$.handled') IS NOT NULL"


def _index_handled(db):
    db.execute(f"CREATE INDEX IF NOT EXISTS handled_ids ON photos(id) WHERE {IS_HANDLED}")


def handled_count(db):
    return db.execute(f"SELECT count(*) FROM photos INDEXED BY handled_ids WHERE {IS_HANDLED}").fetchone()[0]


def note_handled(db, pid):
    """Closing a record is no decision, so it stays out of their log. It has its own, which says after which decision
    it happened: together the two give every change of a run one number (``change_number``)."""
    db.execute("CREATE TABLE IF NOT EXISTS handled_events(id INTEGER PRIMARY KEY, pid INTEGER NOT NULL, after INTEGER NOT NULL)")
    db.execute("INSERT INTO handled_events(pid,after) VALUES(?,?)", (pid, _last_decision(db)))


def _table(db, name):
    return db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)).fetchone() is not None


def _last_decision(db):
    return db.execute("SELECT coalesce(max(rowid),0) FROM decisions").fetchone()[0] if _table(db, "decisions") else 0


def _last_handled(db):
    return db.execute("SELECT coalesce(max(id),0) FROM handled_events").fetchone()[0] if _table(db, "handled_events") else 0


def change_number(db):
    """Grows with every decision, undo and closed record, also when the totals stay equal."""
    return _last_decision(db) + _last_handled(db)


def changed_since(db, number, shown=None):
    """``(sql, parameters)``: the photos changed after ``change_number`` was ``number``. None when there is no log.
    ``shown``: ``{photo: the last action that the reader is told of}``; of these photos no later one counts."""
    logs, parameters = [], []
    closed = _last_handled(db)
    if _table(db, "decisions"):
        before = "+(SELECT count(*) FROM handled_events h WHERE h.after<d.rowid)" if closed else ""
        logs.append(f"SELECT d.pid FROM decisions d WHERE d.rowid>? AND d.rowid{before}>?"
                    + " AND d.revision<=coalesce((SELECT value FROM json_each(?) WHERE key=d.pid),d.revision)" * bool(shown))
        parameters += [number - closed, number, *([json.dumps(shown)] if shown else [])]
    if closed:
        logs.append("SELECT pid FROM handled_events WHERE after+id>?")
        parameters.append(number)
    return (" UNION ".join(logs), parameters) if logs else None


def held_reject_count(db):
    return db.execute("""SELECT count(*) FROM photos
                         WHERE json_extract(result,'$.reason')='reject_suspended'
                         AND id NOT IN (""" + INVALIDATED + ")").fetchone()[0]


# Both sides use sparse indexes even when a watch contains millions of photos.
INVALIDATED = """SELECT pid FROM evidence WHERE json_extract(details,'$.inputIssue') IS NOT NULL
                UNION ALL SELECT pid FROM evidence WHERE json_extract(details,'$.modelInputIssue')=1"""


def inputs_checked(db):
    return bool(db.execute("SELECT 1 FROM sqlite_master WHERE type='index' AND name='invalidated_input_ids'").fetchone())


def model_inputs_checked(db):
    return bool(db.execute("SELECT 1 FROM sqlite_master WHERE type='index' AND name='invalidated_model_ids'").fetchone())


def has_model_hold(db):
    return bool(db.execute("""SELECT 1 FROM evidence INDEXED BY invalidated_model_ids
                              WHERE json_extract(details,'$.modelInputIssue')=1 LIMIT 1""").fetchone())


def model_review_count(db):
    return db.execute("""SELECT count(*) FROM evidence INDEXED BY invalidated_model_ids
                         WHERE json_extract(details,'$.modelInputIssue')=1
                         AND json_extract(details,'$.needsReview')=1""").fetchone()[0]


def invalidated_review_count(db):
    return db.execute("""SELECT count(*) FROM evidence INDEXED BY invalidated_input_ids
                         WHERE json_extract(details,'$.inputIssue') IS NOT NULL
                         AND json_extract(details,'$.needsReview')=1""").fetchone()[0]


def source_waiting_count(db):
    """The re-checks that wait because the decision of an earlier inspection does. Every total counts them with the photos that
    nobody decided (R308): a number of their own would say to the possible second person that somebody was first."""
    return db.execute("""SELECT count(*) FROM evidence INDEXED BY blocked_photo_ids
                         WHERE json_extract(details,'$.needsReview')=1
                         AND json_extract(details,'$.returnedFor')=?""", (SOURCE_WAITING,)).fetchone()[0]


def _hold(db, pid, decision, sorting, **reason):
    from .inspection_evidence import interpreted

    existing = db.execute("SELECT details FROM evidence WHERE pid=?", (pid,)).fetchone()
    details = interpreted(existing[0])[0] if existing else dict(
        fingerprint=None, pixels=None, regions=[], sourceRun=None, needsReview=False)
    # A sorting class called NG is not a human reject. Preserve stronger holds.
    if sorting or decision != "NG" or details.get("sourceRun"):
        details["needsReview"] = True
        details["inputHold"] = True   # a fact of the photo: what stands is derived over it (verdicts.photo)
    details.update(reason, blockOnUndo=True)
    db.execute("INSERT OR REPLACE INTO evidence VALUES(?,?)", (pid, json.dumps(details)))


def _check_old_inputs(db, root):
    """Once per older run, hold unusable predictions without changing the recorded result or decisions. Returns how many
    were held."""
    from .original_input import stored_issue

    held = 0
    if inputs_checked(db):
        return held
    if root is not None:
        row = db.execute("SELECT spec FROM run").fetchone() if db.execute(
            "SELECT 1 FROM sqlite_master WHERE name='run'").fetchone() else None
        sorting = bool(row and stored_values.recipe(json.loads(row[0])).get("mode") == "sorting")
        for pid, decision in db.execute("""SELECT id,decision
                FROM photos WHERE result IS NOT NULL AND json_extract(result,'$.processingError') IS NULL"""):
            issue = stored_issue(root / str(pid))
            if not issue:
                continue
            _hold(db, pid, decision, sorting, inputIssue=issue)
            held += 1
    db.execute("""CREATE INDEX invalidated_input_ids ON evidence(pid)
                  WHERE json_extract(details,'$.inputIssue') IS NOT NULL""")
    return held


def _affected_intervals(db, root):
    """Use the model in force at each camera frame, including earlier watch designations."""
    catalog = root.parent.parent / "catalog.sqlite"
    if catalog.is_symlink() or not catalog.is_file():
        return
    with closing(sqlite3.connect(catalog.resolve().as_uri() + "?mode=ro", uri=True, timeout=record_wait.seconds(root.parent.parent, 30))) as project:
        blocked = {mid for mid, in project.execute("SELECT id FROM jobs WHERE json_extract(body,'$.inputFormatBlocked')=1")}
    if not blocked:
        return
    spec = stored_values.run_spec(db)
    start = 1
    if spec.get("watch") and db.execute("SELECT 1 FROM sqlite_master WHERE name='watch_models'").fetchone():
        for last, raw in db.execute("SELECT last_photo,previous_spec FROM watch_models ORDER BY seq"):
            previous = stored_values.recipe(json.loads(raw))
            if previous.get("modelId") in blocked:
                yield start, last, previous
            start = last + 1
    if spec.get("modelId") in blocked:
        yield start, 2**63 - 1, spec


def _check_old_models(db, root):
    from .inspection import failed

    held = 0
    if model_inputs_checked(db):
        return held
    if root is not None:
        for first, last, spec in _affected_intervals(db, root):
            for pid, decision, raw in db.execute("""SELECT id,decision,result FROM photos
                    WHERE id BETWEEN ? AND ? AND result IS NOT NULL AND id NOT IN
                    (SELECT pid FROM evidence WHERE json_extract(details,'$.inputIssue') IS NOT NULL)""",
                    (first, last)):
                if not failed(stored_values.photo(json.loads(raw))):
                    _hold(db, pid, decision, spec.get("mode") == "sorting", modelInputIssue=True)
                    held += 1
    db.execute("""CREATE INDEX invalidated_model_ids ON evidence(pid)
                  WHERE json_extract(details,'$.modelInputIssue')=1""")
    return held


def _check_old_results(db, root):
    """A result is written whole now. Check earlier files once, leaving the result text alone."""
    if db.execute("SELECT 1 FROM sqlite_master WHERE type='index' AND name='unreadable_result_ids'").fetchone():
        return 0
    held = 0
    if root is not None:
        spec = stored_values.run_spec(db) if _table(db, "run") else {}
        sorting = spec.get("mode") == "sorting"
        for pid, decision, raw in db.execute("SELECT id, decision, result FROM photos WHERE result IS NOT NULL"):
            result = stored_values.photo(json.loads(raw))
            if (result.bad or stored_values.unproven(result, spec) or not sorting and result.get("verdict") is None) and not (
                    not sorting and result.get("verdict") == "NG" and decision in (None, "NG")):
                _hold(db, pid, decision, sorting, storedResultIssue=True)
                held += 1
    db.execute("""CREATE INDEX unreadable_result_ids ON evidence(pid)
                  WHERE json_extract(details,'$.storedResultIssue')=1""")
    return held


def _create_status_view(db):
    # A record without a picture that a person closed as handled keeps its place among the re-checks, but nothing waits.
    # A reject beside an error word that no version writes stays a reject (Z76, ``stored_values.photo``).
    known = ",".join(f"'{word}'" for word in MESSAGES)
    db.execute(f"""CREATE VIEW status_values AS
        SELECT id, processed, json_quote(coalesce(decision, verdict, prediction)) AS bucket,
               (decision IS NULL AND verdict='REVIEW' AND NOT handled) IS 1 AS pending, blocked
          FROM (SELECT id, result IS NOT NULL AS processed, json_extract(result,'$.prediction') AS prediction,
                  json_type(result,'$.handled') IS NOT NULL AS handled,
                  CASE WHEN blocked OR errored THEN 'REVIEW' ELSE json_extract(result,'$.verdict') END AS verdict,
                  CASE WHEN blocked OR (errored AND decision!='NG') THEN NULL ELSE decision END AS decision, blocked
             FROM (SELECT p.*, coalesce(json_extract(e.details,'$.needsReview'),0)=1 AS blocked,
                     (json_extract(result,'$.processingError') IS NOT NULL AND NOT (json_extract(result,'$.verdict')='NG'
                          AND json_extract(result,'$.processingError') NOT IN ({known})) OR json_extract(result,'$.reason') IN
                     ('processing_failed','unreadable','too_large','engine_error','model_evidence_unavailable',
                     'model_not_ready')) AS errored
                     FROM photos p LEFT JOIN evidence e ON p.id=e.pid))""")


def count_handled(db):
    """Runs that an earlier version started count every re-check without a decision as waiting."""
    if "handled" not in db.execute("SELECT sql FROM sqlite_master WHERE name='status_values'").fetchone()[0]:
        db.execute("DROP VIEW status_values")
        _create_status_view(db)


def initialize(db, *, legacy_root=None):
    """Returns how many photos of an older inspection the checks of its stored inputs held."""
    db.execute("CREATE TABLE IF NOT EXISTS evidence(pid INTEGER PRIMARY KEY, details TEXT NOT NULL)")
    db.execute("CREATE INDEX IF NOT EXISTS completed_photo_ids ON photos(id) WHERE result IS NOT NULL")
    create_review_order(db)
    index_decided(db)
    _index_reject_stop(db)
    _index_handled(db)
    db.execute("""CREATE INDEX IF NOT EXISTS held_good_ids ON photos(id)
                  WHERE json_extract(result,'$.heldModelGood')=1""")
    db.execute("""CREATE INDEX IF NOT EXISTS completed_verdict_ids
                  ON photos(json_extract(result,'$.verdict'),id) WHERE result IS NOT NULL""")
    db.execute("""CREATE INDEX IF NOT EXISTS blocked_photo_ids ON evidence(pid)
                  WHERE json_extract(details,'$.needsReview')=1""")
    held = _check_old_inputs(db, legacy_root) + _check_old_models(db, legacy_root) + _check_old_results(db, legacy_root)
    _create_status_view(db)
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
    if legacy_root is None:
        db.execute("CREATE TABLE withdrawn_records(pid INTEGER PRIMARY KEY, body TEXT NOT NULL)")
        db.execute("CREATE TABLE preview_repairs(pid INTEGER PRIMARY KEY)")
        db.execute("CREATE TABLE held_copies_checked(n INTEGER NOT NULL)")
    return held


def _connect(root):
    return closing(sqlite3.connect((root / "run.sqlite").resolve().as_uri() + "?mode=rw", uri=True, timeout=record_wait.seconds(root.parent.parent, 30)))


def shape(db, root, stored=False):
    """Bring one inspection file to the shape that this version reads. ``stored``: also correct its ledger entries.
    Returns how many photos the checks of its stored inputs held, and what the ledger has to count again."""
    from . import preview_repair

    if not installed(db):
        held = initialize(db, legacy_root=root)
    else:
        _index_reject_stop(db)
        _index_handled(db)
        index_decided(db)
        held = _check_old_inputs(db, root) + _check_old_models(db, root) + _check_old_results(db, root)
    db.execute("CREATE TABLE IF NOT EXISTS withdrawn_records(pid INTEGER PRIMARY KEY, body TEXT NOT NULL)")
    return held, preview_repair.receipts(db, root, stored)


def _upgrade(root):
    """Returns whether a watch's pass copies now wait to leave the pass folder, and whether this step held photos."""
    from . import decision_records, field_evidence, live_copies

    queued = 0
    with _connect(root) as db, decision_records.run_connection(db):
        directory = root.parent.parent
        records = directory / decision_records.FILE
        stored = records.is_file() and not records.is_symlink()
        if stored:
            decision_records.attach(db, directory)
        decision_records.reserve_run(db, root)
        # This step holds photos itself when one of the checks of stored inputs has not been made yet.
        holds = not installed(db) or not inputs_checked(db) or not model_inputs_checked(db)
        held, affected = shape(db, root, stored)
        holds |= bool(held)
        if stored:
            rows = db.execute(f"""SELECT p.id,p.decision,e.details FROM photos p JOIN evidence e ON e.pid=p.id
                                  WHERE p.id IN ({INVALIDATED}) AND p.id NOT IN (SELECT pid FROM withdrawn_records)""")
            for pid, decision, raw in rows:
                config = decision_records.withdraw_prediction(db, root.name, pid, decision, json.loads(raw))
                if config:
                    affected[config["key"]] = config
            field_evidence.recount_withdrawals(db, affected)
        # Whenever this step holds photos, and once per inspection for one an earlier version already held:
        # a photo returned to review here may have been copied into a watch's pass folder, and whatever
        # reads that folder still takes it for a pass. Its copy is queued with the hold and moved right
        # after the commit. A copy already dealt with is left alone, so this is safe to repeat.
        marked = db.execute("SELECT 1 FROM sqlite_master WHERE name='held_copies_checked'").fetchone()
        if holds or not marked:
            try:
                queued = live_copies.held_by_upgrade(db, root) if stored else 0
            except Exception:
                # The holds above must still be kept. Without the marker this is tried again next time.
                logging.getLogger(__name__).exception("Pass copies of held photos could not be checked")
                return True, held > 0
            if not marked:
                db.execute("CREATE TABLE held_copies_checked(n INTEGER NOT NULL)")
                db.execute("INSERT INTO held_copies_checked VALUES(?)", (queued,))
        # This step may have held photos before their table had a change trigger. The ledger does not follow the
        # inspection then until it was read again, and holds its passes (carried.follows). Where it held none, nothing
        # changed that the ledger knows.
        from . import carried
        if carried.marked(db):
            carried.mark_schema(db, touch=held > 0)
    return bool(queued), held > 0


def ensure(root):
    from . import read_form
    if read_form.active():
        return   # inspection.connection reads an older file from a repaired private copy
    with _connect(root) as db:
        if ready(db):
            return
    queued, held = _upgrades.submit(copy_context().run, _upgrade, root).result()
    if held:
        # The ledger is behind this inspection now. It is compared here, before the caller reads the inspection (a comparison
        # that starts while a route reads it would wait for that route, which waits for the comparison), and not when
        # somebody passes the first photo of it and is told that the two differ.
        from . import carried
        carried.compare_again(root)
    if queued:
        from . import live_copies
        live_copies.after_upgrade(root)


def read(db):
    rows = list(db.execute("SELECT * FROM status_counts"))
    total = sum(r["n"] for r in rows)
    blocked = sum(r["n"] for r in rows if r["blocked"])
    buckets = [dict(bucket=json.loads(r["bucket"]), pending=r["pending"], n=r["n"])
               for r in rows if r["processed"]]
    return total, blocked, buckets
