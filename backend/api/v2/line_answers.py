"""What happens to a line answer between the model and the device: a reject is written before anything else, a pass counts
only once it was handed over.

**A pass.** ``record_line`` first stores the record as what it is until the device has its answer: a re-check with the
reason ``not_delivered`` and ``answerState`` ``unconfirmed``. Nobody who reads the ledger (resend, listing, export,
webhook, counts) has to know this rule, and a process that ends here leaves no pass behind. The pass is written after the
response was sent within the part's own time (``finish``). The history of what people decided on the record and the success
of the answer are separate facts: a decision made in between stays, whatever happened to the answer.

**A reject.** The evaluation's own thread writes the model's reject the moment it is known (``keep_reject``). The record
takes it over in its own transaction. What is left over when that record could not be written answers the same request later
instead of a second evaluation (``found``), or becomes a record of its own (``recover``). A reject that arrives after the
request was answered (a timeout) is added to that record as the model's finding (``_add_late``).

The open answers live in this process, which owns the data folder (``line_inference._PROCESS_INSTANCE``)."""
from contextlib import closing
from datetime import datetime, timezone
import json
import logging
import sqlite3
import threading
import time
import uuid

import anyio
from fastapi.concurrency import run_in_threadpool

from . import carried, decision_records, line_originals, store
from .decision_reasons import reason_details

NOT_DELIVERED = "not_delivered"
# The request says that nothing proves which trigger its photo belongs to (``capture``): it is never answered a pass.
CAPTURE_UNPROVEN = "capture_unproven"
UNCONFIRMED, CONFIRMED = "unconfirmed", "confirmed"
# The webhook notice of an unconfirmed pass waits this long, so that a line answer is announced once, as it stands.
NOTICE_SECONDS = 60
# A finding this old belongs to no request of this process any more (a request waits 30 seconds at most).
LEFT_OVER_SECONDS = 90
REJECT_WAIT_MS = 2000   # a reject waits this long for the ledger before the record is left to carry it alone
_INSTANCE = uuid.uuid4().hex
_guard = threading.Lock()
_open: dict[str, dict] = {}


def not_passed(item, reason):
    """The answer is a review for ``reason``, and repeats nobody's decision. ``passWithheld``: the model alone would have
    passed the part, so field evidence counts a defect a person finds in it as a miss, as it does for a pass that left."""
    item.update(verdict="재검", reasons=[reason], decisionSourceRun=None, carriedDecision=None, regionDecisions=[])
    if isinstance(item.get("fieldAssignment"), dict):
        given = item["fieldAssignment"]
        item["fieldAssignment"] = dict(given, automaticPass=False)
        if given.get("automaticPass"):
            item["fieldAssignment"]["passWithheld"] = True
    return item


# ------------------------------------------------------------------ the pass

def opened(project, item, **facts):
    """A pass is about to be recorded: returns the record to store until the answer was handed over."""
    with _guard:
        _open[item["decisionId"]] = dict(facts, project=project, item=item)
    return dict(not_passed(dict(item), NOT_DELIVERED), answerState=UNCONFIRMED)


def noticed(decision_id, outbox):
    """The webhook notice of the unconfirmed record: the confirmation replaces it."""
    with _guard:
        _open[decision_id]["outbox"] = outbox


def is_open(decision_id):
    with _guard:
        return decision_id in _open


def close(decision_id):
    """The record was not written: nothing is open."""
    with _guard:
        return _open.pop(decision_id, None)


def _write(project, decision_id, change):
    """``change(db, stored)`` on the record in one transaction; the caller's precondition was met by the first record."""
    unchecked = decision_records.check_before_save.set(None)
    try:
        with store.project_lock(project), decision_records.connection(store.v2_dir(project)) as db:
            db.execute("begin immediate")
            row = db.execute("select body from mes.decisions where id=?", (decision_id,)).fetchone()
            if row:
                change(db, json.loads(row[0]))
    finally:
        decision_records.check_before_save.reset(unchecked)


def _drop_notice(db, entry):
    """The next save announces the record as it stands then."""
    if entry.get("outbox") is not None:
        db.execute("delete from mes.outbox where id=? and attempts=0", (entry["outbox"],))


def _keep_photo(project, stored, data):
    """A person has to look at the photo of this record now."""
    if data and stored.get("photoHash"):
        line_originals.keep_for_review(project, stored, data)
        stored["fieldImageAvailable"] = True


def withhold(decision_id, reason):
    """The pass is not given to the line after all: the record keeps the reason. The answer is a re-check also when this
    cannot be written; the record is one already. ``reason`` None: a person's decision on the record was answered."""
    entry = close(decision_id)
    if entry is None:
        return

    def change(db, stored):
        if stored.get("answerState") != UNCONFIRMED:
            return
        stored["answerState"] = NOT_DELIVERED
        if reason is not None and not stored.get("overrideHistory"):
            not_passed(stored, reason)
            _keep_photo(entry["project"], stored, entry.get("data"))
        _drop_notice(db, entry)
        decision_records.save(db, stored, evidence=False)
        if entry.get("key") is not None:
            db.execute("update mes.line_requests set decision=? where key=?", (json.dumps(stored), entry["key"]))

    try:
        _write(entry["project"], decision_id, change)
    except Exception:
        logging.exception("Why a pass was not given to the line could not be noted; the record is a re-check")


def finish(decision_id, delivered):
    """The response has left (or could not): the pass becomes the record's verdict, or the record stays a re-check."""
    with _guard:
        entry = _open.get(decision_id)
    if entry is None:
        return
    item = entry["item"]

    def change(db, stored):
        if stored.get("answerState") != UNCONFIRMED:
            return   # the device has said in the meantime that the pass did not arrive (``withdraw``)
        acted = bool(stored.get("overrideHistory"))
        if not delivered:
            stored["answerState"] = NOT_DELIVERED
            _keep_photo(entry["project"], stored, entry.get("data"))
            _drop_notice(db, entry)
            decision_records.save(db, stored, evidence=False)
            return
        stored["answerState"] = CONFIRMED
        if isinstance(item.get("fieldAssignment"), dict):
            stored["fieldAssignment"] = item["fieldAssignment"]
        if not acted:
            stored.update({name: item.get(name) for name in
                           ("verdict", "reasons", "decisionSourceRun", "carriedDecision", "regionDecisions")
                           if name in item})
        _drop_notice(db, entry)
        # Without a person's decision the evidence is the same as when the record was first written. With one, a reject of
        # a part that did leave as a pass counts as a miss.
        decision_records.save(db, stored, evidence=acted)
        if entry.get("original") and not acted:
            # The part goes on because of a person's decision. Should that decision change, this record is found again:
            # it stops counting as a pass and a person is asked to check the part. That includes a change made since.
            carried.record_line_copy(db, stored, entry["original"], entry["check"])
            carried.settle_line(db, entry["project"], stored, deleted=lambda: carried._deleted(entry["project"]))
        if entry.get("key") is not None:
            # A resend is answered from this copy, and what is needed to compare a repeated decision is kept with it.
            copy = dict(item, carriedCheck=entry["check"]) if entry.get("original") else item
            db.execute("update mes.line_requests set decision=? where key=?", (json.dumps(copy), entry["key"]))

    try:
        _write(entry["project"], decision_id, change)
    except Exception:
        logging.exception("A line pass could not be confirmed; its record stays a re-check")
    finally:
        close(decision_id)


class HandOver:
    """Sends the response of a line request and then says whether the pass in it was handed over within its time."""

    def __init__(self, response, request, decision_id, deadline):
        self.response, self.request = response, request
        self.decision_id, self.deadline = decision_id, deadline

    async def __call__(self, scope, receive, send):
        delivered = False
        try:
            gone = await _gone(getattr(self.request.state, "line_connection", None) or receive)
            await self.response(scope, receive, send)
            delivered = not gone and not (self.deadline is not None and time.monotonic() >= self.deadline)
        finally:
            with anyio.CancelScope(shield=True):
                await run_in_threadpool(finish, self.decision_id, delivered)


async def _gone(receive):
    """Has the device closed the connection already? A receive that does not answer at once means no."""
    message = {}
    with anyio.CancelScope() as look:
        look.cancel()
        message = await receive()
    return message.get("type") == "http.disconnect"


def mark_unproven(project, key):
    """A resend says of an answered request that its photo is not proven to be this part's: later resends know it too."""
    with store.project_lock(project), decision_records.connection(store.v2_dir(project)) as db:
        db.execute("update mes.line_requests set decision=json_set(decision,'$.capture','unproven') where key=?", (key,))


def take_back(project, decision_id, reason, *, data=None):
    """A line asked for its pass again and was told re-check for ``reason`` (``line_inference.automatic_pass_stop``). The
    record, its notice and the counts say so from now on; ``passStopped`` keeps what the first answer was. A person's
    decision on the record is theirs and stays. The answer is the re-check also when this cannot be written."""
    def change(db, stored):
        if stored.get("verdict") != "합격" or stored.get("overrideHistory"):
            return
        stored["passStopped"] = dict(reason=reason, at=datetime.now(timezone.utc).isoformat(), reasons=stored.get("reasons") or [])
        if reason == CAPTURE_UNPROVEN:
            stored["capture"] = "unproven"
        not_passed(stored, reason)
        _keep_photo(project, stored, data)
        db.execute("delete from mes.line_copies where id=?", (decision_id,))
        decision_records.save(db, stored)

    try:
        _write(project, decision_id, change)
    except Exception:
        logging.exception("A pass a line was refused is still on record")


def withdraw(db, project, stored, reason):
    """The device says that the pass did not arrive (``plc_not_accepted``, ``deadline_passed``, ``restart``), or that it
    may not use one (``capture_unproven``). The record becomes a re-check with the fixed reason, whatever a person decided on it before; a reject or a re-check stays."""
    if stored.get("answerState") == UNCONFIRMED:
        # The confirmation is still on its way: it must find that the device has answered it already.
        stored["answerState"] = NOT_DELIVERED
        if stored["verdict"] != "합격":
            decision_records.save(db, stored, evidence=False)
            return
    if stored["verdict"] != "합격":
        return
    at = datetime.now(timezone.utc).isoformat()
    stored["answerState"] = NOT_DELIVERED
    stored["notDelivered"] = dict(reason=reason, at=at, reasons=stored.get("reasons") or [])
    if stored.get("overrideHistory"):
        # A person's decision made it a pass. Their history stays; what stands after this return is a re-check until
        # somebody decides the record again (``verdicts``: a return is an action like any other).
        carried.keep_line_base(stored)
        carried.freeze_line(stored)
        earlier = stored.get("sourceDecisionChanged") or {}
        stored["sourceDecisionChanged"] = dict(
            reason=NOT_DELIVERED, at=at, revision=len(stored["overrideHistory"]),
            carriedDecision=earlier.get("carriedDecision") or stored.get("initialCarriedDecision"))
        out, _ = carried.derive_line(db, stored, task=project.get("task"))
        carried.store_line(db, project, stored, out, alert=False)
        return
    not_passed(stored, NOT_DELIVERED)
    db.execute("delete from mes.line_copies where id=?", (stored["decisionId"],))
    decision_records.save(db, stored)


# ------------------------------------------------------------------ the reject

def schema(db):
    db.execute("""create table if not exists mes.line_findings(decision text primary key, key text, fingerprint text,
                  line_key text, owner text, at real, body text)""")


# What a scored photo says, without the answer that was made of it.
_LATE = ("modelVerdict", "modelWouldPass", "prediction", "score", "regions", "alignment", "upright", "modelVersion",
         "policy", "policyVersion")


def is_reject(scored):
    return scored.get("modelVerdict") == "NG" or scored.get("verdict") == "불합격"


def keep_reject(project, item, scored, *, key=None, fingerprint=None, line_key=None, data=None):
    """Called by the evaluation's own thread, before the request hears of the reject."""
    try:
        with decision_records.connection(store.v2_dir(project)) as db:
            db.execute(f"pragma busy_timeout={REJECT_WAIT_MS}")
            db.execute("begin immediate")
            row = db.execute("select body from mes.decisions where id=?", (item["decisionId"],)).fetchone()
            if row:
                stored = json.loads(row[0])
                if _add_late(stored, scored):
                    _keep_photo(project, stored, data)
                    unchecked = decision_records.check_before_save.set(None)
                    try:
                        decision_records.save(db, stored, evidence=False)
                    finally:
                        decision_records.check_before_save.reset(unchecked)
                return
            db.execute("insert or replace into mes.line_findings values(?,?,?,?,?,?,?)",
                       (item["decisionId"], key, fingerprint, line_key, _INSTANCE, time.time(),
                        json.dumps(dict(item, **scored), ensure_ascii=False)))
    except Exception:
        logging.exception("A line reject could not be written ahead of its record")


def _add_late(stored, scored):
    """The answer (a timeout) was given without this finding. Its verdict stays, the finding joins the record."""
    if stored.get("modelVerdict") is not None:
        return False
    stored.update({name: scored[name] for name in _LATE if name in scored})
    stored["lateFinding"] = dict(at=datetime.now(timezone.utc).isoformat())
    return True


def take(db, item):
    """Inside the record's transaction: the finding moves into the record. True when it came too late for the answer."""
    row = db.execute("select body from mes.line_findings where decision=?", (item["decisionId"],)).fetchone()
    if row is None:
        return False
    db.execute("delete from mes.line_findings where decision=?", (item["decisionId"],))
    return _add_late(item, json.loads(row[0]))


def finding_of(db, key):
    """The reject already found for this request key, when its record could not be written: ``(fingerprint, line key)``."""
    return db.execute("select fingerprint,line_key from mes.line_findings where key=? order by at limit 1", (key,)).fetchone()


def found(project, key):
    """The scored item of that reject, or None. It answers the request; the photo is not evaluated again."""
    with decision_records.connection(store.v2_dir(project)) as db:
        row = db.execute("select body from mes.line_findings where key=? order by at limit 1", (key,)).fetchone()
    return json.loads(row[0]) if row else None


def recover(project):
    """Rejects left over by a process that ended, or by a record that could not be written and was never asked for again:
    each becomes a record that waits for a person, and answers a resend of its request."""
    path = store.v2_dir(project) / decision_records.FILE
    if not path.is_file():
        return 0
    left = "owner<>? or at<?"
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=5)) as look:
        if (not look.execute("select 1 from sqlite_master where name='line_findings'").fetchone()
                or not look.execute(f"select 1 from line_findings where {left}",
                                    (_INSTANCE, time.time() - LEFT_OVER_SECONDS)).fetchone()):
            return 0
    done = 0
    with store.project_lock(project), decision_records.connection(store.v2_dir(project)) as db:
        db.execute("begin immediate")
        rows = db.execute(f"select decision,key,fingerprint,line_key,body from mes.line_findings where {left}",
                          (_INSTANCE, time.time() - LEFT_OVER_SECONDS)).fetchall()
        for decision, key, fingerprint, line_key, body in rows:
            db.execute("delete from mes.line_findings where decision=?", (decision,))
            if db.execute("select 1 from mes.decisions where id=?", (decision,)).fetchone():
                continue
            item = json.loads(body)
            for name in ("carriedCheck", "linePixels", "wouldPass", "fieldPhotoScore", "fieldScoreValid"):
                item.pop(name, None)
            not_passed(item, NOT_DELIVERED)
            item.update(answerState=NOT_DELIVERED, reasonDetails=reason_details([NOT_DELIVERED]))
            decision_records.save(db, item)
            if key is not None:
                db.execute("insert or replace into mes.line_requests(key,fingerprint,decision,owner,line_key) "
                           "values(?,?,?,?,?)", (key, fingerprint, json.dumps(item), _INSTANCE, line_key))
            done += 1
    return done
