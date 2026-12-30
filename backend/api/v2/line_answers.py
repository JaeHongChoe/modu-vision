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

**Neither.** The key, the number of the decision, the photo's hash and everything else the record will say of the request
(``arrived``) are written in one transaction before the model runs (``take_request``). A request that ends without an answer
frees its key at once: the same request sent again is judged as the same decision. One that is never sent again becomes a
re-check of its own after ``UNANSWERED_SECONDS`` (``_unanswered``), so each number that was given ends as a record.

The open answers live in this process, which owns the data folder (``line_inference._PROCESS_INSTANCE``)."""
from contextlib import closing
from datetime import datetime, timedelta, timezone
import json
import logging
import sqlite3
import threading
import time
from typing import NamedTuple
import uuid

import anyio
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse
from PIL import Image

from backend import line_timing
from . import carried, decision_records, field_evidence, inspection_evidence, line_keys, store, stored_values, verdicts
from .decision_reasons import reason_details
from .errors import ApiV2Error

NOT_DELIVERED = "not_delivered"
# The request says that nothing proves which trigger its photo belongs to (``capture``): it is never answered a pass.
CAPTURE_UNPROVEN = verdicts.CAPTURE_UNPROVEN
UNCONFIRMED, CONFIRMED = "unconfirmed", "confirmed"
# The webhook notice of an unconfirmed pass waits this long, so that a line answer is announced once, as it stands.
NOTICE_SECONDS = 60
# NO ANSWER OF THE LINE ROUTE CARRIES A PASS IN THIS RELEASE (``line_inference.handed_out``). Between the last look at the
# record and the bytes that leave, a person can still reject the part, its time can run out and a write can fail; nothing on
# the line may act on a pass yet either. This constant is the only switch: no setting, environment variable, request field
# or stored value reads or changes it. Tests of the pass path set it with the fixture ``line_passes`` (backend/conftest.py).
PASS_RELEASED = False
PASS_NOT_RELEASED = "line_pass_not_released"
# A finding this old belongs to no request of this process any more (a request waits 30 seconds at most).
LEFT_OVER_SECONDS = 90
# A request without an answer waits this long for the device to send it again: the gateway does so every 10 minutes at the
# latest, and a photo that is judged then can still be found defective. After that a person looks for the part.
UNANSWERED_SECONDS = 900
REJECT_WAIT_MS = 2000   # a reject waits this long for the ledger before the record is left to carry it alone
_INSTANCE = uuid.uuid4().hex
_guard = threading.Lock()
_open: dict[str, dict] = {}
_unreleased: dict[tuple, str | None] = {}   # (ledger, request key) that this process no longer judges and could not free -> its refusal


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
            if carried.keep_line_photo(db, stored, entry.get("data")):
                stored["fieldImageAvailable"] = True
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
            if carried.keep_line_photo(db, stored, entry.get("data")):
                stored["fieldImageAvailable"] = True
            _drop_notice(db, entry)
            decision_records.save(db, stored, evidence=False)
            return
        if entry.get("key") is not None and not stored.get("capture") and said_unproven(db, entry["key"]):
            # A resend said so while this answer was on its way out: the part has a pass that nothing proves.
            stored.update(answerState=NOT_DELIVERED, capture="unproven")
            _drop_notice(db, entry)
            if acted:
                out, _ = carried.derive_line(db, stored, task=entry["project"].get("task"))
                carried.store_line(db, entry["project"], stored, out, alert=False, decided=False)
                return
            stored["passStopped"] = _refused(item, CAPTURE_UNPROVEN)
            not_passed(stored, CAPTURE_UNPROVEN)
            if carried.keep_line_photo(db, stored, entry.get("data")):
                stored["fieldImageAvailable"] = True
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
        # The candidate that waited for a person is a pass that waits for nobody. A reject of a part that did leave as a pass
        # counts as a miss.
        decision_records.save(db, stored)
        if entry.get("original") and not acted:
            # The part goes on because of a person's decision. Should that decision change, this record is found again:
            # it stops counting as a pass and a person is asked to check the part. That includes a change made since.
            carried.record_line_copy(db, stored, entry["original"], entry["check"], entry.get("data"))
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
            if self.deadline is not None and time.monotonic() >= self.deadline:
                # The response was serialized before the connection check. It may have waited there.
                with anyio.CancelScope(shield=True):
                    answer = await run_in_threadpool(self.request.state.line_timeout)
                await JSONResponse(answer)(scope, receive, send)
                return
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


def _still_no_pass(db, stored):
    """What the device said of the photo joins a record that is no pass. Its verdict stays, and a person may still decide it. A
    defect a person found is no evidence for the part any more (``field_evidence.word``)."""
    db.execute("update mes.decisions set body=json_set(body,'$.capture','unproven') where id=?", (stored["decisionId"],))
    field_evidence.recount_record(db, stored)


def mark_unproven(project, key, decision_id, *, data=None):
    """A resend is the first to say that the photo of an answered request is not proven to be this part's: the record is no
    pass at any exit from now on, and later resends know it too. A person's pass stays in the history as theirs."""
    def change(db, stored):
        db.execute("update mes.line_requests set decision=json_set(decision,'$.capture','unproven') where key=?", (key,))
        stored["capture"] = "unproven"
        if stored.get("verdict") != "합격":
            _still_no_pass(db, stored)
        elif stored.get("overrideHistory"):
            out, _ = carried.derive_line(db, stored, task=project.get("task"))
            carried.store_line(db, project, stored, out, alert=False, decided=False)
        else:
            _taken_back(db, stored, CAPTURE_UNPROVEN, data)

    _write(project, decision_id, change)


def _refused(stored, reason):
    return dict(reason=reason, at=datetime.now(timezone.utc).isoformat(), reasons=stored.get("reasons") or [],
                revision=len(stored.get("overrideHistory") or []))


def _taken_back(db, stored, reason, data):
    stored["passStopped"] = _refused(stored, reason)
    not_passed(stored, reason)
    if carried.keep_line_photo(db, stored, data):
        stored["fieldImageAvailable"] = True
    db.execute("delete from mes.line_copies where id=?", (stored["decisionId"],))
    decision_records.save(db, stored)


# Facts about the part itself: such a record is no pass at any exit, in rows and counts alike. Every other reason is a stop
# that came after the answer.
ABOUT_THE_PART = frozenset((CAPTURE_UNPROVEN, "changed_evidence", "same_photo_other_part", verdicts.CONFLICT,
                            verdicts.DELETED_REJECT))


def refusal(stored):
    """The reason a line was already refused this pass for, or None. It stays refused when the stop ends: the line has sent
    the part to a person. A person who passes the record afterwards decides it anew."""
    found = stored.get("passStopped")
    if not found or (stored.get("humanVerdict") == "OK" and len(stored.get("overrideHistory") or []) > found["revision"]):
        return None
    return found["reason"]


_STRICTER = {"합격": 0, "재검": 1, "불합격": 2}


def first_answer(copy):
    """``(verdict, reasons)`` of the first answer to a request, by the copy kept with its key, or None when it cannot be known:
    a version that did not keep a record's first answer stored the record there after a person had decided it."""
    verdict, reasons = copy.get("verdict"), copy.get("reasons")
    if "initialVerdict" in copy:
        verdict, reasons = copy["initialVerdict"], copy.get("initialReasons")
    elif copy.get("overrideHistory"):
        return None
    return (verdict, stored_values.reason_codes(reasons)) if isinstance(verdict, str) and verdict in _STRICTER else None


def keep_first(item, told):
    """What the request key knows of the first answer (``first_answer``) goes into a record that people have decided, when the
    record does not say it or says a more lenient one: an earlier version took what stood after a person for it. True when it did."""
    if (told is None or not item.get("overrideHistory")
            or _STRICTER[told[0]] <= _STRICTER.get(item.get("initialVerdict"), -1)):
        return False
    item.update(initialVerdict=told[0], initialReasons=told[1])
    if told[0] != "합격":
        item.pop("initialCarriedDecision", None)
    return True


def keep_refusal(project, decision_id, reason, *, data=None):
    """A line asked for its pass again and was told re-check for ``reason`` (``line_inference._pass_refused``). A fact about
    the part makes the model's own record a re-check. A stop that came after the answer never rewrites the record: what was
    answered stays there, and ``passStopped`` beside it says what the line was told since. Every exit reads that
    (``pass_stops``, the entry ``refused``), and the receiver of the notices hears the re-check. Returns the record as it stands after it, or None when it could not be
    written; the answer is the re-check all the same."""
    kept = []

    def change(db, stored):
        kept.append(stored)
        if stored.get("verdict") != "합격" or refusal(stored) is not None:
            return
        if reason in ABOUT_THE_PART and not stored.get("overrideHistory"):
            _taken_back(db, stored, reason, data)
            return
        stored["passStopped"] = _refused(stored, reason)
        db.execute("update mes.decisions set body=? where id=?", (json.dumps(stored, ensure_ascii=False), decision_id))
        told = not_passed(dict(stored), reason)
        told["reasonDetails"] = reason_details(told["reasons"], told.get("fieldAssignment"))
        decision_records.queue_notice(db, decision_id, json.dumps(told, ensure_ascii=False))

    try:
        _write(project, decision_id, change)
    except Exception:
        logging.exception("That a line was refused its pass could not be noted")
        return None
    return kept[0] if kept else None


def withdraw(db, project, stored, reason, *, key):
    """The device says that the pass did not arrive (``plc_not_accepted``, ``deadline_passed``, ``restart``), or that it
    may not use one (``capture_unproven``). The record becomes a re-check with the fixed reason, whatever a person decided on
    it before; a reject or a re-check stays. What the device said of its photo stays with the record and the request ``key``."""
    if reason == CAPTURE_UNPROVEN and not stored.get("capture"):
        stored["capture"] = "unproven"
        _request_table(db)
        db.execute("update mes.line_requests set capture='unproven',decision=json_set(decision,'$.capture','unproven') where key=?",
                   (key,))
        if stored["verdict"] != "합격":
            _still_no_pass(db, stored)
    if stored.get("answerState") == UNCONFIRMED:
        # The confirmation is still on its way: it must find that the device has answered it already.
        stored["answerState"] = NOT_DELIVERED
        if stored["verdict"] != "합격":
            stored["notDelivered"] = dict(reason=reason, at=datetime.now(timezone.utc).isoformat(), reasons=[])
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
        carried.store_line(db, project, stored, out, alert=False, decided=False)
        return
    not_passed(stored, NOT_DELIVERED)
    db.execute("delete from mes.line_copies where id=?", (stored["decisionId"],))
    decision_records.save(db, stored)


# ------------------------------------------------------------------ the request key

class Taken(NamedTuple):
    """What a request key stands for (``take_request``)."""
    answer: dict | None   # the stored answer, or None: this request is to be judged now
    decision_id: str      # the one decision this key ever points to
    unproven: bool        # this request, or an earlier one with the same key, said that its photo is not proven


def _request_table(db):
    db.execute("""create table if not exists mes.line_requests(
               key text primary key, fingerprint text, decision text, owner text, line_key text, decision_id text, capture text,
               arrived text, refused text)""")
    present = {column[1] for column in db.execute("pragma mes.table_info(line_requests)")}
    for column in ("owner", "line_key", "decision_id", "capture", "arrived", "refused"):
        if column not in present:
            db.execute(f"alter table mes.line_requests add column {column} text")
    db.execute("create index if not exists mes.line_requests_open on line_requests(key) where decision is null")   # asked every few seconds


def _conflict(message="같은 키로 다른 검사 요청을 보냈습니다."):
    raise ApiV2Error(409, "idempotency_conflict", message)


@line_timing.finds_stored
def take_request(project, key, fingerprint, line_key, *, owner, decision_id, unproven, only_key, arrived=None):
    """The stored answer of this request key, or the key is taken for a photo that is judged now. A request key belongs to
    the line key that used it first: another device is refused, whatever it sends. A stored answer of a version that kept
    no line key is given only when ``only_key()``: nobody else can have sent that request.

    ``unproven`` is part of what identifies a request, kept in its own column beside ``fingerprint`` because it only ever
    grows: a request that says more than the one before is still the same request, one that says less changes nothing. It
    is kept whatever becomes of the request that said it (refused, failed, still being judged, cut off with the process).

    ``arrived``: the record as far as it is known before the model runs, with the photo's hash and its time. It is written
    together with the key and the number, and becomes the record of a request that never gets an answer (``_unanswered``)."""
    mark = _mark(project, key)

    def known(number):
        return None if arrived is None else json.dumps(dict(arrived, decisionId=number), ensure_ascii=False)

    with decision_records.connection(store.v2_dir(project)) as db:
        db.execute("begin immediate")
        _request_table(db)
        row = db.execute("select fingerprint,decision,owner,line_key,decision_id,capture from mes.line_requests where key=?",
                         (key,)).fetchone()
        left = finding_of(db, key) if row is None or row[1] is None else None
        if left is not None and (left[0] != fingerprint or left[1] != line_key):
            _conflict()  # the model rejected the photo of this request and its record could not be written
        if row is None:
            decision_id = left[2] if left else decision_id
            db.execute("insert into mes.line_requests(key,fingerprint,owner,line_key,decision_id,capture,arrived) values(?,?,?,?,?,?,?)",
                       (key, fingerprint, owner, line_key, decision_id, "unproven" if unproven else None, known(decision_id)))
            return Taken(None, decision_id, unproven)
        # The input the request came from: the row and the stored answer both say it, and both must be this line key.
        owners = {row[3], (json.loads(row[1]).get("lineKey") or {}).get("id") if row[1] is not None else None} - {None}
        if line_key is not None and (owners != {line_key} if owners else row[1] is not None and not only_key()):
            _conflict("다른 라인 키가 이미 사용한 요청 키입니다. 새 요청 키로 사진을 제출하십시오.")
        free = row[2] is None or mark in _unreleased
        released = row[1] is None and free  # it had no answer: refused, or its record could not be written
        same = row[0] == fingerprint or _completes(row, fingerprint)
        if not same and not released:
            _conflict()
        if unproven and row[5] is None:
            db.execute("update mes.line_requests set capture='unproven' where key=?", (key,))
        unproven = unproven or row[5] is not None
        if row[1] is not None:
            answer = json.loads(row[1])
            return Taken(answer, answer["decisionId"], unproven)
        if row[2] == owner and not free:
            db.commit()  # what this request said of its photo is kept
            raise ApiV2Error(503, "decision_pending", "이 키의 검사가 아직 확정되지 않았습니다.", details=dict(decisionId=row[4]))
        # The team installation owns its data lock for the service lifetime. Another photo gets a decision of its own.
        decision_id = (left[2] if left else row[4] if same else None) or decision_id
        db.execute("update mes.line_requests set owner=?,line_key=coalesce(?,line_key),fingerprint=?,decision_id=?,arrived=?,refused=null where key=?",
                   (owner, line_key, fingerprint, decision_id, known(decision_id), key))
        was = _unreleased.pop(mark, db)   # before the commit: ``_unanswered`` frees no key that a new request holds
        try:
            db.commit()
        except BaseException:
            if was is not db:
                _unreleased[mark] = was
            raise
        return Taken(None, decision_id, unproven)


def _completes(row, fingerprint):
    """Is this the photo of a request whose first transfer was cut off? The server never had that photo's name and
    bytes, so they are not compared; the model, the part and the other conditions are."""
    if row[1] is None or stored_values.reason_codes(json.loads(row[1]).get("reasons")) != ["photo_incomplete"]:
        return False
    first, again = json.loads(row[0]), json.loads(fingerprint)
    return (first[:1], first[3:]) == (again[:1], again[3:])


def _mark(project, key):
    return str(store.v2_dir(project)), key


def release_request(project, key, refused=None):
    """The request ended without an answer. The same request sent again is judged again instead of waiting on this process
    for good, as the same decision, and what was said of the photo stays with the key. ``refused``: the device was told
    this reason, so no record has to say it. When the ledger cannot be written now the key is free all the same: this process
    knows it (``_unreleased``) and writes it later (``_unanswered``)."""
    try:
        with decision_records.connection(store.v2_dir(project)) as db:
            db.execute("update mes.line_requests set owner=null,refused=? where key=? and decision is null", (refused, key))
    except BaseException:
        _unreleased[_mark(project, key)] = refused
        raise


def said_unproven(db, key):
    return db.execute("select 1 from mes.line_requests where key=? and capture is not null", (key,)).fetchone() is not None


# ------------------------------------------------------------------ the reject

def schema(db):
    db.execute("""create table if not exists mes.line_findings(decision text primary key, key text, fingerprint text,
                  line_key text, owner text, at real, body text)""")


# What a scored photo says, without the answer that was made of it.
_LATE = ("modelVerdict", "modelWouldPass", "prediction", "score", "regions", "alignment", "upright", "modelVersion",
         "modelFingerprint", "policy", "policyVersion", "photoPixels")


def is_reject(scored):
    return scored.get("modelVerdict") == "NG" or scored.get("verdict") == "불합격"


def picture(data):
    """The identity of the picture in these bytes (``inspection_evidence.pixel_identity``), or None when they cannot be read."""
    try:
        return inspection_evidence.pixel_identity(data) if data else None
    except (OSError, SyntaxError, ValueError, Image.DecompressionBombError):
        return None


def keep_reject(project, item, scored, *, key=None, fingerprint=None, line_key=None, data=None):
    """Called by the evaluation's own thread, before the request hears of the reject.

    The reject is kept with the picture it is about (``linePixels``). A process that ends now leaves a record that a first
    person can pass, and what this picture shows of the model's answer waits for the second person in every file of it."""
    if "linePixels" not in scored:
        pixels = picture(data)
        scored = dict(scored, linePixels=pixels, photoPixels=pixels)
    try:
        with decision_records.connection(store.v2_dir(project)) as db:
            db.execute(f"pragma busy_timeout={REJECT_WAIT_MS}")
            db.execute("begin immediate")
            row = db.execute("select body from mes.decisions where id=?", (item["decisionId"],)).fetchone()
            if row:
                stored = json.loads(row[0])
                if _add_late(stored, scored):
                    carried.line_pixels(db, stored, scored.get("linePixels"))
                    if carried.keep_line_photo(db, stored, data):
                        stored["fieldImageAvailable"] = True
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


def _kept(body):
    """The scored item of a kept reject. ``body`` is read as bytes (``cast(body as blob)``): SQLite's own error for a text
    that is not UTF-8 would end the reading of every other row. Whatever is no record raises one of ``ODD``, and the caller
    keeps the row: a reject that cannot be read is never replaced by a re-check."""
    item = json.loads(body)
    if not isinstance(item, dict):
        raise ValueError("a kept reject is not a record")
    return item


def take(db, item):
    """Inside the record's transaction: the finding moves into the record. True when it came too late for the answer."""
    row = db.execute("select cast(body as blob) from mes.line_findings where decision=?", (item.get("decisionId"),)).fetchone()
    if row is None:
        return False
    scored = _kept(row[0])
    db.execute("delete from mes.line_findings where decision=?", (item["decisionId"],))
    if not _add_late(item, scored):
        return False
    carried.line_pixels(db, item, scored.get("linePixels"))   # as ``keep_reject`` does for a record that is there first
    return True


def finding_of(db, key):
    """The reject already found for this request key, when its record could not be written: ``(fingerprint, line key,
    decision)``."""
    return db.execute("select fingerprint,line_key,decision from mes.line_findings where key=? order by at limit 1", (key,)).fetchone()


@line_timing.finds_stored
def found(project, key):
    """The scored item of that reject, or None. It answers the request; the photo is not evaluated again."""
    with decision_records.connection(store.v2_dir(project)) as db:
        row = db.execute("select cast(body as blob) from mes.line_findings where key=? order by at limit 1", (key,)).fetchone()
    return _kept(row[0]) if row else None


def recover(project):
    """Every few seconds: what a request left behind that ended without its answer. Returns how many records it made."""
    line_keys.require_line()
    return _findings(project) + _unanswered(project)


def _unanswered(project):
    """Requests that arrived and never got an answer (their record could not be written, the process ended): nobody sent them
    again, so each becomes a re-check under the number it was given, with the photo's hash, and answers a late resend. The
    model may or may not have seen the photo; what it rejected is a finding and is there already (``_findings``)."""
    directory = store.v2_dir(project)
    path = directory / decision_records.FILE
    if not path.is_file():
        return 0
    if waiting := [mark for mark in list(_unreleased) if mark[0] == str(directory)]:
        with decision_records.connection(directory) as db:
            db.execute("begin immediate")   # a new request with the key writes under the same lock
            freed = [(_unreleased[mark], mark[1]) for mark in waiting if mark in _unreleased]
            db.executemany("update mes.line_requests set owner=null,refused=? where key=? and decision is null", freed)
        for mark in waiting:
            _unreleased.pop(mark, None)
    before = (datetime.now(timezone.utc) - timedelta(seconds=UNANSWERED_SECONDS)).isoformat()
    left = """decision is null and refused is null and arrived is not null and coalesce(owner,'')<>?
              and json_extract(arrived,'$.time')<?"""
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=5)) as look:
        if "arrived" not in {row[1] for row in look.execute("pragma table_info(line_requests)")} or not look.execute(
                f"select 1 from line_requests where {left} limit 1", (_request_owner(), before)).fetchone():
            return 0
    done = 0
    with store.project_lock(project), decision_records.connection(directory) as db:
        db.execute("begin immediate")
        for key, text, capture in db.execute(
                f"select key,arrived,capture from mes.line_requests where {left}", (_request_owner(), before)).fetchall():
            item = json.loads(text)
            if finding_of(db, key) or db.execute("select 1 from mes.decisions where id=?", (item["decisionId"],)).fetchone():
                continue
            if capture:
                item["capture"] = "unproven"
            item["reasonDetails"] = reason_details(item["reasons"])
            decision_records.save(db, item)
            db.execute("update mes.line_requests set decision=? where key=?", (json.dumps(item), key))
            done += 1
    return done


def _request_owner():
    from . import line_inference   # it imports this module

    return line_inference._PROCESS_INSTANCE


def _findings(project):
    """Rejects left over by a process that ended, or by a record that could not be written and was never asked for again:
    each becomes a record that waits for a person, and answers a resend of its request."""
    path = store.v2_dir(project) / decision_records.FILE
    if not path.is_file():
        return 0
    left, unusable = "owner<>? or at<?", _unusable.setdefault(str(path), set())
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=5)) as look:
        if (not look.execute("select 1 from sqlite_master where name='line_findings'").fetchone()
                or all(decision in unusable for decision, in look.execute(
                    f"select cast(decision as blob) from line_findings where {left}", (_INSTANCE, time.time() - LEFT_OVER_SECONDS)))):
            return 0
    done = 0
    with store.project_lock(project), decision_records.connection(store.v2_dir(project)) as db:
        db.execute("begin immediate")
        columns = ",".join(f"cast({name} as blob)" for name in ("decision", "key", "fingerprint", "line_key", "body"))
        rows = db.execute(f"select {columns} from mes.line_findings where {left}",
                          (_INSTANCE, time.time() - LEFT_OVER_SECONDS)).fetchall()
        for row in rows:
            if row[0] in unusable:
                continue
            db.execute("savepoint one_finding")
            try:
                done += _recovered(db, *(None if text is None else text.decode() for text in row[:4]), row[4])
            except (*decision_records.ODD, OverflowError, sqlite3.ProgrammingError, sqlite3.InterfaceError):
                # This one stays where it is, so its request gets no pass, and it is named once. The others go on.
                db.execute("rollback to one_finding")
                unusable.add(row[0])
                logging.exception("The reject kept for the line decision %s cannot be read", row[0].decode(errors="replace"))
            db.execute("release one_finding")
    return done


_unusable: dict[str, set] = {}   # ledger -> the kept rejects that cannot be read, each in the log once


def _recovered(db, decision, key, fingerprint, line_key, body):
    """One reject of ``recover``: whether it became a record."""
    db.execute("delete from mes.line_findings where decision=?", (decision,))
    if db.execute("select 1 from mes.decisions where id=?", (decision,)).fetchone():
        return False
    item = _kept(body)
    # What a person says later about this record holds the same picture under any other key.
    carried.line_pixels(db, item, item.get("linePixels"))
    for name in ("carriedCheck", "linePixels", "wouldPass", "fieldPhotoScore", "fieldScoreValid", "filesUnproven"):
        item.pop(name, None)
    not_passed(item, NOT_DELIVERED)
    item.update(answerState=NOT_DELIVERED, reasonDetails=reason_details([NOT_DELIVERED]))
    decision_records.save(db, item)
    if key is not None:
        # One request key points to one decision, for good: a key that has an answer, or was given to another
        # decision since, is not turned to this one.
        _request_table(db)
        db.execute("insert or ignore into mes.line_requests(key,fingerprint,owner,line_key,decision_id) values(?,?,?,?,?)",
                   (key, fingerprint, _INSTANCE, line_key, decision))
        db.execute("update mes.line_requests set decision=?,owner=? where key=? and decision is null "
                   "and coalesce(decision_id,?)=?", (json.dumps(item), _INSTANCE, key, decision, decision))
    return True
