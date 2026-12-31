"""What the two releases without notice_told can prove at the first opening.

Writer (December 2026)      Mark                                   Without it
04, 17 address and send    hook, actor, revision (17), attempts, queue  no known receiver
04, 17 run_record          humanVerdict, carriedDecision, history     still check the model
17 run_record              initialVerdict                            recheck modelVerdict even after undo
04, 17 run_record          modelVerdict without initialVerdict        unknown if both are missing
04, 17 inspection          carried NG before the first run_record     model OK can have left
04, 17 line_inference      initialVerdict at the first person's word  unknown after an edit
04, 17 untouched line      verdict and modelVerdict, empty history    unknown without either
17 withdraw_prediction     withdrawn_records in the inspection       unknown after withdrawal
04, 17 deliver             uninterrupted confirmations from id 1      no proof of delivery

Only a known non-pass from the first notice through the last needs no receipt.
A missing proof keeps the warning until a real delivery can settle it.
"""
from contextlib import closing
from pathlib import Path
import re
import sqlite3

from . import record_recovery, stored_values

NO_PASS = ("NG", "REVIEW", "불합격", "재검")
WITHDRAWN = ("unsupported_depth", "multiple_frames", "legacy_model_inputs", "legacy_model_reviewed")


def _original(db, item):
    """The old inspection may be attached already. Never wait for it under the ledger."""
    run, pid = item.get("runId"), item.get("rowId")
    if not isinstance(run, str) or not re.fullmatch("[a-zA-Z0-9_-]+", run) or type(pid) is not int:
        return None
    paths = {name: path for _, name, path in db.execute("pragma database_list")}
    root = Path(paths["mes"]).parent / "inspections"
    path = root / run / "run.sqlite"
    try:
        if root.is_symlink() or path.parent.is_symlink() or path.is_symlink():
            return None
        query = "select cast(body as blob) from main.withdrawn_records where pid=?"
        if paths.get("main") == str(path):
            row = db.execute(query, (pid,)).fetchone()
        else:
            with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=0)) as old:
                row = old.execute(query, (pid,)).fetchone()
        before = record_recovery.readable(row[0]) if row else None
        if before and before.get("decisionId") == item.get("decisionId"):
            return before
    except (sqlite3.Error, OSError, ValueError, OverflowError):
        pass
    return None


def _withdrawn(item):
    reasons = item.get("reasons") or []
    return ("modelWouldPass" in item and item["modelWouldPass"] is None
            or isinstance(reasons, list) and any(reason in WITHDRAWN for reason in reasons))


def _history(item):
    """False proves no pass, True names one, None means the shape cannot establish either."""
    if not item or item.get("source") not in ("run", "watch", "api"):
        return None
    if item.get("sorting") is True:
        return False
    if item.get("verdict") in stored_values.PASS or item.get("saidPass") or item.get("humanVerdict") in stored_values.PASS:
        return True
    history = item.get("overrideHistory")
    if not isinstance(history, list) or item.get("verdict") not in NO_PASS:
        return None
    for event in history:
        if not isinstance(event, dict) or "decision" not in event or "previous" not in event:
            return None
        for word in (event["previous"], event["decision"]):
            if word in stored_values.PASS:
                return True
            if word is not None and word not in NO_PASS:
                return None
    changed = item.get("sourceDecisionChanged")
    if changed is not None and not isinstance(changed, dict):
        return None
    carried = item.get("carriedDecision")
    for entry in (carried, item.get("initialCarriedDecision"), (changed or {}).get("carriedDecision")):
        if entry is not None:
            if not isinstance(entry, dict) or entry.get("decision") not in ("NG", "불합격"):
                return None
    if item.get("humanVerdict") not in (None, "NG", "불합격"):
        return None
    # In both inspections the inherited word is stored BEFORE the first
    # notice. Only a person's subsequent action clears its source.
    if (item["source"] in ("run", "watch") and not history and carried
            and carried.get("sourceRun") and item.get("humanVerdict") == "NG" and item["verdict"] in ("NG", "불합격")):
        return False
    first = item.get("initialVerdict")
    if item["source"] == "api":
        # Neither writer sets initialVerdict until the first edit. With no
        # edit the stored line answer was itself the only notice.
        if first is None and not history and item.get("modelVerdict") in NO_PASS:
            return False
    else:
        # On 17 December an undo with needsReview also rewrote initialVerdict
        # to review. The first notice could still have carried the model's OK.
        if item.get("modelVerdict") in stored_values.PASS:
            return True
        if first is None:
            first = item.get("modelVerdict")
    if first in stored_values.PASS:
        return True
    if first in NO_PASS:
        return False
    return None


def _confirmed(db):
    """Both releases empty attempts on address changes but never reset the
    outbox sequence. Only a complete, ordered series can exclude a gap, an
    older pass delivered late or a different address. The last 20 attempts
    are all that survived. An empty queue alone proves nothing.
    """
    if not db.execute("""select 1 where exists(select 1 from mes.hook)
                       and exists(select 1 from mes.hook_actor)
                       and not exists(select 1 from mes.outbox)
                       and not exists(select 1 from mes.restored_revision)""").fetchone():
        return False
    rows = db.execute("""select outbox_id,attempt,http_status,error from mes.delivery_attempts order by id""").fetchall()
    last = db.execute("select seq from mes.sqlite_sequence where name='outbox'").fetchone()
    return (len(rows) >= 2 and (not last or last[0] == len(rows))
            and all(oid == n and attempt == 1 and type(status) is int and 200 <= status < 300 and not error
                    for n, (oid, attempt, status, error) in enumerate(rows, 1)))


def seed(db):
    """Only the first opening. A withdrawn prediction itself queued nothing."""
    if not db.execute("""select 1 where exists(select 1 from mes.hook) or exists(select 1 from mes.hook_actor)
                     or exists(select 1 from mes.hook_revision) or exists(select 1 from mes.outbox)
                     or exists(select 1 from mes.delivery_attempts)""").fetchone():
        return
    # The second release reserved due before sending. Both advanced attempts
    # on refusal. An untouched queue entry is not, by itself, a receipt.
    db.execute("""insert or ignore into mes.notice_told(id,verdict,sure)
        select json_extract(body,'$.decisionId'),'',0 from mes.outbox
        where (attempts>0 or due>0) and case when json_valid(body) then
            json_extract(body,'$.type') is null and json_type(body,'$.decisionId')='text'
            and json_extract(body,'$.verdict') in ('합격','OK') end""")
    confirmed = _confirmed(db)

    def receipts():
        for key, body, damaged in db.execute("""select d.id,cast(d.body as blob),x.id from mes.decisions d
                left join mes.damaged_decisions x on x.id=d.id and x.restored is null"""):
            item = record_recovery.readable(body) if damaged is None else None
            if item and item.get("sorting") is True:
                continue
            withdrawn = item and _withdrawn(item)
            previous = _original(db, item) if withdrawn else item
            possible = _history(previous)
            # A person could still pass the readable photo *after* a model
            # withdrawal. The saved original covers only the earlier history.
            if possible is False and (not withdrawn or _history(item) is False):
                continue
            if confirmed and possible and not withdrawn and item.get("verdict") in NO_PASS and item.get("overrideHistory"):
                yield key, item["verdict"], 1
            else:
                yield key, "", 0

    db.executemany("insert or ignore into mes.notice_told(id,verdict,sure) values(?,?,?)", receipts())
    # The old queue has no revision. Let the sender number it instead of
    # making another notice of the same decision in the first comparison.
    db.execute("""update mes.notice_told set queued=q.oid from (
        select json_extract(body,'$.decisionId') as decision,max(id) as oid from mes.outbox
        where case when json_valid(body) then json_extract(body,'$.type') is null end
        group by decision) q where notice_told.id=q.decision""")
