"""Field decisions stay proposals until an operator confirms ground truth."""
import copy
from functools import lru_cache
import hashlib
import io
import json
from pathlib import Path
import re
import sqlite3
import stat
import tempfile
import time

from fastapi import APIRouter, Query, Request, Response
from PIL import Image, ImageOps
from .one_press import Receipt
from pydantic import BaseModel, Field
from starlette.datastructures import UploadFile

from backend.assistant.catalogue import policy
from backend.kept_line_photos import unverified_photo
from . import stored_values
from . import (decision_records, designation, display_names, duplicate_labels, evaluation_jobs, field_evidence,
               history_entries, inspection, line_originals, model_manifests, pass_stops, photo_pages, receiving,
               record_recovery, label_names, review_claims, response_models, routes, store, verdicts)
from .decision_reasons import reason_message
from .designation import FieldAssessment
from .errors import ApiV2Error, not_found
from .original_input import require_original

router = APIRouter(prefix="/projects/{project_id}/field")


class Send(BaseModel):
    decisionId: str
    flagged: bool = False
    decisionRevision: int | None = Field(default=None, ge=0)


class Freeze(BaseModel):
    decisionIds: list[str] = Field(min_length=1,max_length=500)
    decisionRevisions: dict[str, int] | None = Field(default=None, max_length=500)


class FieldEvent(BaseModel):
    run: str
    decisionId: str
    decision: str | None
    modelDecision: str | None
    trial: bool | None = None
    sorting: bool | None = None
    reviewer: str | None
    reviewedAt: str | None
    sentBy: str
    flagged: bool
    sentAt: float | None = None


class FieldCandidate(BaseModel):
    photoId: str
    proposedLabel: str | None
    pendingReview: bool
    provenance: list[FieldEvent]


class FieldCounts(BaseModel):
    byDecision: dict[str, int]
    byAgreement: dict[str, int]
    byDecisionAgreement: dict[str, dict[str, int]] = Field(default_factory=dict)
    confirmed: int


class WaitingTruth(BaseModel):
    """A frozen photo that waits for a decision, and where a person decides it: the photo ``photoId`` of the inspection
    ``run``, or the line record ``decisionId``. ``openable``: that place is still there."""
    decisionId: str
    name: str | None = None
    run: str | None = None
    photoId: str | None = None
    inspection: str | None = None
    reason: str
    message: str
    openable: bool = True


class FieldHoldout(BaseModel):
    count: int
    frozenAt: float | None
    trial: int
    unverified: int
    unavailable: int = 0
    # Of the counted photos: those that were frozen as a pass and that a person rejected since. They count as rejects.
    changedSinceFreeze: int = 0
    # Of the unverified photos: those that a person can put right, by name. While there is one nothing is compared.
    waiting: list[WaitingTruth] = Field(default_factory=list)
    byDecision: dict[str, int]


class FieldSummary(FieldCounts):
    holdout: FieldHoldout | None = None
    activeModelId: str | None
    since: float | None
    trial: FieldCounts | None = None
    unverifiedCount: int = 0
    suggestRetraining: bool
    reasons: list[str]


class HoldoutSize(BaseModel):
    count: int


class FieldPrediction(BaseModel):
    decisionId: str
    name: str | None = None
    modelVerdicts: dict[str, str | None] = Field(default_factory=dict)
    truth: str
    predictions: dict[str, str | None]
    trial: bool | None = None


class FieldComparison(Receipt):
    activeModelId: str
    candidateId: str
    items: list[FieldPrediction]
    changedSinceFreeze: int = 0
    facts: dict[str, FieldAssessment] = Field(default_factory=dict)
    correct: dict[str, int]


def _legacy_records(project, entries):
    """Look up old proposals in batches. Never guess the source of a missing record."""
    ids = list({e["decisionId"] for e in entries if "trial" not in e or "sorting" not in e})
    records = {}
    if ids:
        directory = store.v2_dir(project)
        modes = {}
        with decision_records.reading(directory) as db:
            for start in range(0, len(ids), 400):
                group = ids[start:start + 400]
                marks = ",".join("?" * len(group))
                for did, body in db.execute(f"select id,body from mes.decisions where id in ({marks})", group):
                    row = record_recovery.readable(body)
                    if row is None:
                        continue   # its source stays unknown, and the others are looked up
                    decision_records.restore_sorting(row, directory, modes)
                    records[did] = row
    return records


def _unsettled(row, state):
    """Whether the person's decision on this record still waits for its second person (``row`` is the stored
    ledger record). Neither a pass nor a reject is ground truth before that."""
    if row.get("source") == "api":   # a line record keeps its own second check (``verdicts.line``)
        return (row.get("lineSecondCheck") or {}).get("state") == "pending"
    return bool(row.get("source") in ("run", "watch") and row.get("humanVerdict")
                and decision_records.needs_second_check(row, state))


def _reads(row, stops):
    """What this stored ledger record reads now at every exit, and the person's decision that stands on it: its own
    word and what holds the record (``decision_records.show_verdict``), then the stops. A trial has no stops."""
    shown = decision_records.show_verdict(copy.deepcopy(row), stops.state)
    word = shown.get("verdict")
    if word == inspection.LABEL["OK"] and stops.reason(row):
        word = inspection.LABEL["REVIEW"]
    return word, shown.get("humanVerdict")


def _proposed(photo):
    return photo.get("decision") or photo.get("verdict") or photo.get("prediction")


def _line_unconfirmed(d):
    return ApiV2Error(
        409, "line_not_confirmed",
        "판정이 끝난 라인 사진만 사용할 수 있습니다. 재검 화면에서 합격 또는 불합격으로 확정된 뒤 사용하십시오.",
        details={"staleDecisionId": d["decisionId"]})


def _require_pass(project, d, photo, state, db):
    """THE question of both ways out of this module, the label candidate and the frozen truth: what is taken as an
    example of a good part, a person's pass or the model's own, reads pass now. Asked when the record is read and again
    under the project's lock, where everything that can stop a pass is written. A decision that waits for its second
    person is left to the callers, who refuse it with an answer of its own."""
    if d.get("sorting") or _proposed(photo) != "OK" or _unsettled(d, state) and not decision_records.unmatched(d, state):
        return
    if _reads(d, pass_stops.Stops(project, state, db))[0] == inspection.LABEL["OK"]:
        return
    if d["source"] == "api":
        raise _line_unconfirmed(d)
    raise ApiV2Error(409, "pass_stopped",
                     "이 사진의 합격은 지금 재검입니다. 원래 검사에서 재검 사유를 확인하고 합격 또는 불합격으로 확정한 뒤 사용하십시오.",
                     details={"staleDecisionId": d["decisionId"]})


def _require_second_person(d, photo, state):
    """Before a label is proposed from a person's pass, and again under the lock: the check may be turned on between."""
    if photo.get("decision") == "OK" and not d.get("sorting") and _unsettled(d, state):
        raise ApiV2Error(409, decision_records.SECOND_CHECK_PENDING, "두 사람 확인이 끝나면 이름표 후보로 보낼 수 있습니다.")


def _closed(row, photo):
    history = row.get("overrideHistory") or []
    return bool(photo.get("closureReason") or (history and isinstance(history[-1], dict)
                                                 and history[-1].get("closureReason")))


def _origin(row, photo):
    # A sorting category may itself be called OK, NG or REVIEW. An unreadable
    # photo closed as rejected is a disposition, never a predicted category.
    closed = _closed(row, photo)
    sorting = bool(row.get("sorting") and not closed)
    verdict = photo.get("verdict", row.get("modelVerdict"))
    model = None
    if not closed and not inspection.failed(photo):
        if sorting:
            if verdict is None:
                model = photo.get("prediction") or row.get("prediction")
        elif verdict in ("OK", "NG"):
            model = verdict
        elif verdict == "REVIEW":
            # A hold is a routing decision. Count an actual model verdict only
            # when we have evidence of it, including for previous releases.
            if row.get("rejectSample") or photo.get("sampleOf") == "NG" or photo.get("reason") == "reject_suspended":
                model = "NG"
            elif row.get("modelWouldPass") is True or inspection.held_model_good(photo, row):
                model = "OK"
    return dict(trial=bool(row.get("trial")), sorting=sorting, modelDecision=model)


def _restore(event, records):
    if "trial" in event and "sorting" in event:
        return event
    row = records.get(event["decisionId"])
    if not row:
        return dict(event, trial=None, sorting=None, modelDecision=None)
    return {**event, **_origin(row, {"verdict": event.get("modelDecision")})}


def _present_truths(project, state, frozen):
    """``{digest: "OK", "NG" or None}``: what each frozen photo is worth now. Nothing stored is rewritten.

    A photo frozen as a pass is worth what its record reads now: a pass, or a reject once a person rejected it (the
    part was passed and is a defect: every model has to catch it). None: it waits for a decision, because it reads
    re-check (its own record supports the good no longer, with the check on or off: ``decision_records.unmatched``),
    waits for its second person, or reads a reject that only the model gave. So does one whose record is not there or
    cannot be read: it holds the comparison by name (``_waiting``), and every other photo keeps its answer. A
    photo frozen as a reject stays one unless it is waiting for confirmation or its capture is unproven."""
    ids = {item["decisionId"]: digest for digest, item in frozen.items()}
    # A freeze of an earlier version may name no decision of the ledger; its source is unknown in any case (``_restore``).
    truths = {digest: None if item.get("decision") == "OK" and "trial" in item else item.get("decision")
              for digest, item in frozen.items()}
    with decision_records.reading(store.v2_dir(project)) as db:
        stops = pass_stops.Stops(project, state, db)
        with stops.originals():
            for did, body in db.execute("select id,body from mes.decisions where id in (select value from json_each(?))",
                                        (json.dumps(list(ids)),)).fetchall():
                row, digest = record_recovery.readable(body), ids[did]
                if row is not None:
                    try:
                        truths[digest] = _present_truth(row, frozen[digest], stops)
                    except decision_records.ODD:
                        decision_records.uninterpreted(dict(row, decisionId=did))
    return truths


def _present_truth(row, item, stops):
    if verdicts.capture_unproven(row) or _unsettled(row, stops.state):
        return None
    if item.get("decision") != "OK" or item.get("sorting") or row.get("sorting"):
        return item.get("decision")
    word, human = _reads(row, stops)
    return ("OK" if word == inspection.LABEL["OK"]
            else "NG" if word == inspection.LABEL["NG"] and human == "NG" else None)


WAITS = {
    "record_missing": "판정 기록을 찾거나 읽을 수 없습니다. 관리자에게 판정 번호를 알려 기록 점검을 요청하십시오.",
    "inspection_deleted": "원래 검사를 삭제해 판정을 확정할 수 없습니다. 관리자가 백업에서 검사를 복원해야 합니다.",
    "model_reject": "모델만 불합격으로 판정했습니다. 사람이 합격 또는 불합격으로 확정해야 합니다.",
    "second_reject": "한 사람이 불합격으로 판정했습니다. 다른 사람이 확인해야 합니다.",
    "waits": "현재 판정이 재검입니다. 사람이 합격 또는 불합격으로 확정해야 합니다.",
}


def _waiting(request, project, state, truths):
    """The frozen photos that wait, by name, with the reason every list gives (``decision_records.decision_response``)
    and the place where a person decides. A reader who may be the second person of a photo is told only that it waits."""
    frozen = {state["fieldHoldout"][digest]["decisionId"]: state["fieldHoldout"][digest]
              for digest, truth in truths.items() if truth is None}
    if not frozen:
        return []
    with decision_records.reading(store.v2_dir(project)) as db:
        rows = {did: record_recovery.readable(body) for did, body in db.execute(
            "select id,body from mes.decisions where id in (select value from json_each(?))",
            (json.dumps(list(frozen)),)).fetchall()}
    blind = getattr(request.state, "blind_reader", None)
    deleted, names = inspection.deleted_run_ids(state), {}
    return [_waits(request, project, state, item, rows.get(did), blind, deleted, names) for did, item in frozen.items()]


def _waits(request, project, state, item, row, blind, deleted, names):
    did = item["decisionId"]
    line = row is not None and row.get("source") == "api"
    run, _, pid = did.rpartition("-")
    if line or not re.fullmatch("[a-f0-9]{32}", run) or not pid.isdecimal():
        run = pid = None
    elif run not in names:
        names[run] = _inspection_name(request, project, run)
    reason, message = "record_missing", None
    if run in deleted:
        reason = "inspection_deleted"
    elif row is not None:
        try:
            reason, message = _why(request, project, state, row, blind)
        except (ApiV2Error, *decision_records.ODD):
            decision_records.uninterpreted(dict(row, decisionId=did))
            reason = "waits"
    return dict(decisionId=did, name=item.get("name"), run=run, photoId=pid, inspection=names.get(run), reason=reason,
                message=message or WAITS[reason], openable=reason not in ("record_missing", "inspection_deleted"))


def _why(request, project, state, row, blind):
    """``(code, sentence)`` of a record that waits; the sentence is None for the ones in ``WAITS``."""
    if decision_records.hidden_review(row, state, blind):
        return "waits", None
    if verdicts.capture_unproven(row):
        return verdicts.CAPTURE_UNPROVEN, UNPROVEN
    if row.get("verdict") == inspection.LABEL["NG"]:
        return ("second_reject" if _unsettled(row, state) else "model_reject"), None
    if _unsettled(row, state) and not decision_records.unmatched(row, state):
        return decision_records.SECOND_CHECK_PENDING, reason_message(decision_records.SECOND_CHECK_PENDING)
    shown, = decision_records.decision_response(request, project, [copy.deepcopy(row)], 1, "json")["items"]
    why = next((detail for detail in shown["reasonDetails"] if detail["code"] not in inspection.LABEL), None)
    return (why["code"], why["message"]) if why else ("waits", None)


def _inspection_name(request, project, run):
    """As the list of inspections names it, or None when its file cannot be read."""
    try:
        with inspection.connection(inspection.home(project) / run) as db:
            return display_names.run_name(stored_values.run_spec(db),
                                          display_names.display_zone(request))
    except (OSError, sqlite3.Error, ApiV2Error, *decision_records.ODD):
        return None


def comparison_stands(project, state, report, truths=None):
    """A stored comparison holds only for the truths it was made with: does every one of them read the same now?
    Whoever returns a stored report or decides on it asks this. ``truths``: ``_present_truths``, when it was read."""
    frozen = state.get("fieldHoldout", {})
    truths = _present_truths(project, state, frozen) if truths is None else truths
    now = {item["decisionId"]: truths[digest] for digest, item in frozen.items()}
    items = report.get("items") or []
    return bool(items) and all(row["truth"] is not None and now.get(row["decisionId"]) == row["truth"] for row in items)


def holdout_summary(project, state):
    return _holdout(project, state)[0]


def _holdout(project, state):
    """The summary of the frozen photos and what each of them is worth now."""
    frozen = state.get("fieldHoldout", {})
    if not frozen:
        return None, {}
    records = _legacy_records(project, frozen.values())
    truths = _present_truths(project, state, frozen)
    by_decision = {}
    trials = unknown = changed = 0
    for digest, value in frozen.items():
        row, truth = _restore(value, records), truths[digest]
        if row["sorting"] is not False or row["trial"] is None or truth not in ("OK", "NG"):
            unknown += 1
            continue
        trials += int(row["trial"])
        changed += truth != value["decision"]
        by_decision[truth] = by_decision.get(truth, 0) + 1
    return dict(count=len(frozen), frozenAt=state.get("fieldFrozenAt"), trial=trials,
                unavailable=sum(not _available(project, digest) for digest in frozen),
                unverified=unknown, changedSinceFreeze=changed, byDecision=by_decision), truths


def trained_with_field_photos(project, entry):
    """Whether photos from the field were among those this model was trained with. Every candidate of a search is
    trained with the same photos, so the mark of one is the mark of all: an earlier version set only the first."""
    return bool(entry.get("usedFieldCandidates")
                or entry.get("searchId") and search_used_field_photos(project, entry["searchId"]))


def search_used_field_photos(project, search_id):
    """The same for a whole search. Yes when the record of the search or of one of its candidates is gone."""
    try:
        started = [row["jobId"] for row in store.job_entry(project, search_id)["candidates"] if row.get("jobId")]
        return any([store.job_entry(project, jid).get("usedFieldCandidates") for jid in started])
    except (ApiV2Error, KeyError, TypeError):
        return True


def designated_uncompared(project, state, model_id):
    """Whether the operating model was trained with photos from the field and took the place of another without the
    comparison on the fixed photos that is asked today. It stays in operation. A later comparison settles it."""
    if state.get("activeModelId") != model_id:
        return False
    for entry in reversed(designation.history(state)):
        if entry["modelId"] != model_id or entry.get("candidateField"):
            return False
        if entry.get("previousModelId") != model_id:   # it was not merely designated again
            break
    else:
        return False
    if entry.get("previousModelId") is None:
        return False
    if any(report.get("activeModelId") == model_id and (measured := (report.get("facts") or {}).get(model_id))
           and not measured["unavailable"] for report in state.get("fieldComparisons", {}).values()):
        return False
    return trained_with_field_photos(project, store.job_entry(project, model_id))


ONE_BY_ONE = 100   # so many passes at most are asked about each by itself


def _persons_passes(project, state, db, stops, rows):
    """``{record: does it read pass now}`` of the passes that people gave to inspected photos (``rows``: the records), as
    ``_reads`` says it of one. What was said elsewhere is asked for all at once (``held_now``), and each inspection is opened
    once for all of its photos. A record that is not in the answer has to be asked by itself: the model gave the pass, it
    came from the line, or its picture is not indexed."""
    from . import held_now, photo_history

    found, runs = {}, {}
    if stops.unread:
        return found
    outside = held_now.read(project, state, ledger=db)
    deleted = inspection.deleted_run_ids(state)
    keys = [(key[1], int(key[2])) for key in map(record_recovery.KEY.fullmatch, rows) if key]
    indexed = {f"{run}-{pid}" for run, pid in db.execute(
        """select p.run,p.pid from json_each(?) asked cross join mes.photo_decisions p
           on p.run=json_extract(asked.value,'$[0]') and p.pid=json_extract(asked.value,'$[1]')
           where p.pixels is not null and p.decision='OK' and p.trial=0 and p.sorting=0""", (json.dumps(keys),))}
    for did, row in rows.items():
        key = record_recovery.KEY.fullmatch(did)
        if (row is None or did not in indexed or not key or row.get("source") not in ("run", "watch") or row.get("humanVerdict") != "OK"
                or row.get("runId") not in (None, key[1]) or row.get("sorting") or row.get("trial")
                or row.get("decisionSourceRun") or row.get("carriedDecision")):
            continue
        try:
            found[did] = (row.get("verdict") == inspection.LABEL["OK"] and not stored_values.marks(stored_values.record(row))
                          and decision_records.pass_held(row, state) is None
                          and (row.get("fieldAssignment") is None or field_evidence.complete(row["fieldAssignment"]))
                          and did not in outside.persons and (not outside.unlinked or did == outside.exempt))
        except decision_records.ODD:
            continue   # asked by itself, which names it in the log
        if found[did] and key[1] not in deleted:
            runs.setdefault(key[1], {})[int(key[2])] = did
    with stops.originals():
        for run, photos in runs.items():
            for pid in _not_shown(stops, run, list(photos), photo_history):
                found[photos[pid]] = False
    return found


def _not_shown(stops, run, pids, photo_history):
    """The photos of one inspection whose pass its file does not bear out: the file or an action in the history cannot be read,
    the ledger does not follow it, or the stored result is none."""
    def ask():
        if stops.inspection(run):
            return pids
        db, spec, _ = stops._original(run, pids[0])
        if db is None:
            return pids
        there = {pid: result for pid, result in db.execute(
            "select id,result from photos where id in (select value from json_each(?))", (json.dumps(pids),))}
        recipe, unread = stops._originals[run][1], photo_history.unreadable(db, pids)
        return [pid for pid in pids if pid in unread or there.get(pid) is None or stored_values.marks(recipe(pid))
                or stored_values.marks(stored_values.photo(json.loads(there[pid])))]

    answer = stops._asked(ask)
    return pids if isinstance(answer, str) else answer


def out_of_force(project, state, only=None):
    """The candidates (their digests, among ``only``) whose proposed good rests on a pass that is none now: it waits for its
    second person, a person or the project holds it, or its record cannot be read (R274). It was asked when the photo was sent
    (``_require_pass``), and a pass can begin to wait afterwards. Such a label is offered to nobody and is in no count until
    the record reads pass again; nothing stored is changed. The same for every reader."""
    candidates = state.get("fieldCandidates", {})
    asked = {digest: item["events"][-1] for digest, item in candidates.items()
             if (only is None or digest in only) and item.get("events") and item["events"][-1].get("decision") == "OK"
             and not item["events"][-1].get("sorting")}
    if not asked:
        return set()
    held, read = set(asked), {}
    with decision_records.reading(store.v2_dir(project)) as db:
        for did, body in db.execute("select id,body from mes.decisions where id in (select value from json_each(?))",
                                    (json.dumps([event["decisionId"] for event in asked.values()]),)):
            read[did] = record_recovery.readable(body)
        stops, modes = pass_stops.Stops(project, state, db), {}
        together = _persons_passes(project, state, db, stops, read) if len(asked) > ONE_BY_ONE else {}
        with stops.originals():
            for digest, event in asked.items():
                if (row := read.get(event["decisionId"])) is None:
                    continue
                if event["decisionId"] in together:
                    if together[event["decisionId"]]:
                        held.discard(digest)
                    continue
                decision_records.restore_sorting(row, store.v2_dir(project), modes)
                try:
                    if row.get("sorting") or _reads(row, stops)[0] == inspection.LABEL["OK"]:
                        held.discard(digest)
                except decision_records.ODD:
                    decision_records.uninterpreted(dict(row, decisionId=event["decisionId"]))
    return held


def leave_out_pending(project, state, items, photos):
    """Take the label out of the photos (``items``, as a page gives them) whose proposal is not in force."""
    offered = {photos[item["id"]].get("sha256"): item for item in items
               if item.get("labelSource") == "field" and item.get("pendingLabel") is not None}
    for digest in out_of_force(project, state, offered) if offered else ():
        offered[digest]["pendingLabel"] = None


def annotate_pending(project, state, items, photos):
    """Keep the proposal's source next to its label, even after a reload."""
    leave_out_pending(project, state, items, photos)
    candidates = state.get("fieldCandidates", {})
    pending = {}
    for item in items:
        if item.get("labelSource") != "field" or item.get("pendingLabel") is None:
            continue
        digest = photos[item["id"]].get("sha256")
        events = candidates.get(digest, {}).get("events")
        if events and events[-1].get("decision") == item["pendingLabel"]:
            pending[item["id"]] = events[-1]
    records = _legacy_records(project, pending.values())
    for item in items:
        if item["id"] in pending:
            event = _restore(pending[item["id"]], records)
            item.update(pendingTrial=event["trial"], pendingSorting=event["sorting"])


def _record_unreadable(did):
    return ApiV2Error(409, "record_damaged", f"읽을 수 없는 판정 기록이 있습니다. 관리자에게 판정 번호 {did}의 기록 점검을 요청하십시오.",
                      details={"staleDecisionId": did})


UNPROVEN = "사진이 해당 부품의 것임을 확인할 수 없어 학습이나 평가에 사용할 수 없습니다."


def _require_proven(d):
    """Nobody can say that this photo shows the part its record names (``verdicts.capture_unproven``): whatever a person
    decided, it is no example of a good or of a defect. Asked when the record is read and again under the project's lock."""
    if verdicts.capture_unproven(d):
        raise ApiV2Error(409, verdicts.CAPTURE_UNPROVEN, UNPROVEN)


def record(project, did, expected=None, *, require_revision=False, plain=None):
    """``plain``: this account, when it is not told that a pass waits (``access.plain_reader``)."""
    with decision_records.connection(store.v2_dir(project)) as db:
        row = db.execute("select body from mes.decisions where id=?", (did,)).fetchone()
    if not row:
        raise ApiV2Error(404,"unknown_decision","판정 기록을 찾을 수 없습니다.")
    d = record_recovery.readable(row[0])
    if d is None:
        raise _record_unreadable(did)
    _require_proven(d)
    if d["source"] == "api":
        return _line_record(project, d, expected, require_revision)
    decision_records.restore_sorting(d, store.v2_dir(project), {})
    run,pid=did.rsplit("-",1)
    root=inspection.receipt(project,run)
    state = store.metadata(project)[0] if plain else None
    with inspection.connection(root) as db:
        db.execute("BEGIN")
        photo=inspection.photo(db,int(pid))
        details = inspection.carry.read(db, int(pid)) or {}
        if details.get("needsReview") and (details.get("inputIssue") or details.get("modelInputIssue")):
            raise ApiV2Error(409, "needs_review", "이전 판정을 사용할 수 없습니다. 원래 검사에서 사진을 다시 확인하십시오.",
                             details={"staleDecisionId": did})
        photo = inspection.checked_result(photo, details)
        # The browser uses the review revision it actually displayed, including for
        # each member of a holdout assembled over several pages.
        revision = inspection.decision_revision(db, photo)
        if plain:   # what they were shown (R195)
            revision = review_claims.told_numbers(db, state, run, plain, {int(pid): photo.get("decision")}).get(int(pid), revision)
        if expected is None and (require_revision or revision > 1):
            raise ApiV2Error(409, "revision_required", "판정을 다시 확인하십시오.",
                             details={"staleDecisionId": did})
        if expected is not None and expected != revision:
            raise ApiV2Error(409, "revision_conflict", "최신 판정을 다시 확인하십시오.",
                             details={"staleDecisionId": did})
    with decision_records.connection(store.v2_dir(project)) as db:
        _require_pass(project, d, photo, store.metadata(project)[0], db)
    file=root/str(int(pid))
    if not file.is_file() or file.is_symlink() or store.sha256_file(file)!=d["photoHash"]:
        raise ApiV2Error(409,"original_unavailable","기록과 일치하는 원본을 찾을 수 없습니다.")
    from .original_input import INPUT_GUIDANCE, stored_issue
    if issue := stored_issue(file):
        raise ApiV2Error(422, issue, INPUT_GUIDANCE[issue])
    return d,photo,file


class _LineOriginal:
    """The kept bytes of a line photo, read the way the stored file of an inspection photo is read here."""

    def __init__(self, data):
        self.data = data

    def open(self, mode="rb"):
        return io.BytesIO(self.data)

    def read_bytes(self):
        return self.data


def _line_record(project, d, expected, require_revision):
    """A line photo that a person decided, with its kept original, in the shape ``record`` gives for an inspection
    photo. Verdicts are read here, never changed: what stands is what ``verdicts.line`` derives."""
    from .line_inference import _photo_fault
    d = stored_values.record(d)
    stale = {"staleDecisionId": d["decisionId"]}
    standing = verdicts.line(d)["standing"]
    human = d.get("humanVerdict")
    if (human not in ("OK", "NG") or d["verdict"] != inspection.LABEL[human] or standing["kind"] != "decided"
            or standing["decision"]["verdict"] != human or d.get("carriedDecision") or d.get("decisionSourceRun")):
        # One answer for every decision that is not final, and before anything else is compared.
        raise _line_unconfirmed(d)
    revision = len(d.get("overrideHistory") or [])
    if expected is None and (require_revision or revision > 1):
        raise ApiV2Error(409, "revision_required", "판정을 다시 확인하십시오.", details=stale)
    if expected is not None and expected != revision:
        raise ApiV2Error(409, "revision_conflict", "최신 판정을 다시 확인하십시오.", details=stale)
    by = standing["decision"]
    photo = dict(verdict=d.get("modelVerdict"), reason=(d.get("initialReasons") or d.get("reasons") or [None])[0],
                 decision=human, reviewer=by.get("actor"), reviewedAt=by.get("at"))
    with decision_records.connection(store.v2_dir(project)) as db:
        _require_pass(project, d, photo, store.metadata(project)[0], db)
        data = unverified_photo(db, d.get("photoHash"))
        state = line_originals.state_of(store.v2_dir(project), d, ledger=db)
    if data is None:
        raise ApiV2Error(409, "original_unavailable", f"원본이 없어 사용할 수 없습니다. {state.message or ''}".strip(), details=stale)
    if _photo_fault(data, d["photoHash"]):  # also refuses the inputs that ``record`` refuses for a stored file
        raise ApiV2Error(409, "original_unavailable", "기록과 일치하는 원본을 찾을 수 없습니다.", details=stale)
    return d, photo, _LineOriginal(data)


def _part(d):
    """The part a photo shows, when the sender named it. Without that, only the photo itself is known. What is left of an
    assignment that nobody can interpret names no part."""
    assignment = field_evidence.assigned(d)
    return d.get("partId") or (assignment.get("group") if assignment.get("approximate") is False else None)


def _require_part(did, body):
    """``_part`` for whoever decides on the answer. A record that cannot be read, or whose sample assignment nobody can
    interpret, may have named a part: that is not the same as a photo that was sent without one. A reject that a person gave
    knowing of it ends that question (``decision_records.rejected_unread``)."""
    d = record_recovery.readable(body)
    if d is None or not d.get("partId") and d.get("fieldAssignment") is not None and not field_evidence.assigned(d) \
            and not decision_records.rejected_unread(d):
        raise _record_unreadable(did)
    return _part(d)


def _sent_parts(project, digests, *, index=False):
    """``{digest: parts}``: every number under which the line sent these photos, whatever became of the records."""
    directory, found = store.v2_dir(project), {}
    if not digests or not (directory / decision_records.FILE).is_file():
        return found
    with decision_records.connection(directory) as db:
        # A record that cannot be read may name one of these photos, under another number. A list goes on without it.
        # Whoever decides on the answer (an example, the frozen set, a split) is refused, with its name.
        if index:
            from .operation_trends import lookup_ready
            if lookup_ready(db):
                for body, in db.execute(f"""select body from mes.decisions where id in (
                        select id from mes.trend_lookup where digest in (select value from json_each(?))
                        union all select id from mes.trend_lookup where dirty=1)
                        and not {record_recovery.UNREADABLE}""", (json.dumps(sorted(digests)),)):
                    row = record_recovery.readable(body)
                    if row and row.get("source") == "api" and row.get("photoHash") in digests and (part := _part(row)):
                        found.setdefault(row["photoHash"], set()).add(part)
                return found
        damaged = None if index else db.execute(
            f"select id from mes.decisions where {record_recovery.UNREADABLE} order by id limit 1").fetchone()
    if damaged:
        raise _record_unreadable(damaged[0])
    ids = line_originals.decisions_of(directory, digests, index=index)
    with decision_records.connection(directory) as db:
        for digest, group in ids.items():
            for start in range(0, len(group), 400):
                part = group[start:start + 400]
                rows = db.execute(f"select id,body from mes.decisions where id in ({','.join('?' * len(part))})", part)
                # The index may name a record that was damaged since.
                found.setdefault(digest, set()).update(
                    _part(record_recovery.readable(body) or {}) if index else _require_part(did, body) for did, body in rows)
    return {digest: parts - {None} for digest, parts in found.items()}


def _looked_up(project, digests=(), state=None):
    """What the marks below need from the whole ledger and from files: ``(numbers, pictures)`` of the frozen photos,
    the proposals and ``digests``. Read before the lock that every answer to the line takes. What is frozen or proposed
    after that carries its own numbers and picture."""
    state = state or store.metadata(project)[0]
    frozen = state.get("fieldHoldout", {})
    return (_sent_parts(project, {*digests, *frozen, *state.get("fieldCandidates", {})}),
            {digest: duplicate_labels.picture(state, entry, digest) or _frozen_pixels(project, digest) for digest, entry in frozen.items()})


def _known_parts(project, entries, numbers):
    """``{digest: parts}`` of frozen photos or proposals (``{digest: entry}``): the numbers kept with them, and every
    number the same photo was sent under. Entries made before the part was kept are looked up in the ledger."""
    found = {digest: set(numbers.get(digest, ())) for digest in entries}
    old = {entry["decisionId"]: digest for digest, entry in entries.items() if "partId" not in entry}
    if old:
        with decision_records.connection(store.v2_dir(project)) as db:
            for start in range(0, len(old), 400):
                ids = list(old)[start:start + 400]
                for did, body in db.execute(f"select id,body from mes.decisions where id in ({','.join('?' * len(ids))})", ids):
                    found[old[did]].add(_require_part(did, body))
    return {digest: (found[digest] | set(entry.get("parts") or ()) | {entry.get("partId")}) - {None}
            for digest, entry in entries.items()}


# What says that two photos show the same part: the same file, the same picture in another file, the same number.
# Photos that agree in none of these may still show one part: this lowers the chance, it does not exclude it.

def _frozen_marks(project, state, looked_up):
    frozen = state.get("fieldHoldout", {})
    numbers, pictures = looked_up
    parts, marks = _known_parts(project, frozen, numbers), set()
    for digest, entry in frozen.items():
        pixels = duplicate_labels.picture(state, entry, digest) or pictures.get(digest)
        marks |= {("file", digest), ("picture", pixels), *(("part", part) for part in parts[digest])}
    return marks - {("picture", None)}


def _training_marks(project, state, looked_up):
    known = {p.get("sha256") for p in state["photos"].values()} | set(state.get("frozenTrainingSplits", {}))
    sent = {digest: dict(decisionId=item["events"][-1]["decisionId"], parts=item.get("parts"),
                         **({"partId": item["partId"]} if "partId" in item else {}))
            for digest, item in state.get("fieldCandidates", {}).items() if digest in known and item["events"]}
    marks = {("file", digest) for digest in known}
    marks |= {("part", part) for parts in _known_parts(project, sent, looked_up[0]).values() for part in parts}
    for photo in state["photos"].values():
        marks |= {("picture", duplicate_labels.picture(state, photo)), ("part", photo.get("groupKey"))}
    return {(kind, value) for kind, value in marks if value}


@lru_cache(maxsize=4096)
def _pixels_of(path, identity):
    try:
        with Image.open(path) as image:
            return duplicate_labels.pixel_digest(image)
    except (OSError, SyntaxError, ValueError, Image.DecompressionBombError):
        return None


def _frozen_pixels(project, digest):
    """Of a photo frozen before its picture was kept with it."""
    try:
        return _pixels_of(*_holdout_path(project, digest))
    except OSError:
        return None


def shares_a_part(project, state):
    """Whether the catalogue and the frozen evaluation show the same part. The part decides, not the file."""
    frozen = state.get("fieldHoldout", {})
    if not frozen:
        return False
    looked_up = _looked_up(project, state=state)
    return not _frozen_marks(project, state, looked_up).isdisjoint(_training_marks(project, state, looked_up))


def _require_unchanged(project, d, photo, state):
    """The caller holds the project's lock, under which decisions and stops change: the decision that was checked before
    must still be the one that stands, and a pass must still read pass."""
    with decision_records.connection(store.v2_dir(project)) as db:
        row = db.execute("select body from mes.decisions where id=?", (d["decisionId"],)).fetchone()
        now = record_recovery.readable(row[0]) if row else {}
        if now is None:
            raise _record_unreadable(d["decisionId"])
        _require_proven(now)
        if (any(now.get(key) != d.get(key) for key in ("verdict", "humanVerdict", "lineSecondCheck"))
                or len(now.get("overrideHistory") or []) != len(d.get("overrideHistory") or [])):
            raise ApiV2Error(409, "revision_conflict", "최신 판정을 다시 확인하십시오.",
                             details={"staleDecisionId": d["decisionId"]})
        _require_pass(project, dict(now, sorting=d.get("sorting")), photo, state, db)


def _import_name(name, file):
    """The import chooses files by extension. A camera may send none, or a wrong one: the content decides."""
    from backend.engine.dataset_loaders import SUPPORTED_IMAGE_EXTENSIONS
    name = Path(name).name or "photo"
    suffix = Path(name).suffix
    with file.open("rb") as stream, Image.open(stream) as image:
        usual = {"PNG": (".png",), "BMP": (".bmp",), "TIFF": (".tif", ".tiff"), "WEBP": (".webp",)}.get(
            image.format, (".jpg", ".jpeg"))
    if suffix.lower() in usual:
        return name
    return (name[:-len(suffix)] if suffix.lower() in SUPPORTED_IMAGE_EXTENSIONS else name) + usual[0]


class LinePhoto(BaseModel):
    """A line photo a person decided. ``originalReason`` says why its photo cannot be used, when it cannot."""
    decision: decision_records.DecisionRecord
    originalAvailable: bool
    originalReason: str | None = None
    # Why this photo cannot be put into the fixed evaluation set although it was decided.
    holdoutReason: str | None = None


class LinePhotoPage(BaseModel):
    items: list[LinePhoto]
    nextCursor: str | None


@router.get("/line-photos", openapi_extra=policy("read"))
def decided_line_photos(project_id: str, request: Request, after: str = "",
                        limit: int = Query(default=20, ge=1, le=100)) -> LinePhotoPage:
    """The line's counterpart of ``GET /decisions?reviewedOnly=true``: the latest decision of a person first."""
    from . import line_keys
    line_keys.require_line()
    from .line_inference import unreadable_photos
    project = routes._project(request)
    directory = store.v2_dir(project)
    order = decision_records.LINE_PAGE_ORDER
    filters = [decision_records.LINE_PAGE_CANDIDATE, f"not {record_recovery.UNREADABLE}",
               # A good that its own record does not support is not decided: it is in the list of what to confirm.
               f"not {history_entries.UNSUPPORTED_GOOD}"]
    args = []
    with decision_records.connection(directory) as db:
        if after:
            # Only a photo of this list has a place in it. Anything else is refused in one way.
            cursor = db.execute(f"select {order},id from mes.decisions where id=? and {' and '.join(filters)}",
                                (after,)).fetchone()
            if not cursor:
                raise ApiV2Error(422, "invalid_cursor", "확정된 라인 사진의 목록이 바뀌었습니다. 목록을 처음부터 다시 여십시오.")
            filters.append(f"({order},id) < (?,?)")
            args.extend(cursor)
        rows = [json.loads(body) for body, in db.execute(
            f"select body from mes.decisions where {' and '.join(filters)} order by {order} desc,id desc limit ?",
            (*args, limit + 1))]
        originals = {row["decisionId"]: line_originals.state_of(directory, row, ledger=db) for row in rows[:limit]}
        unreadable = unreadable_photos(db, {row["photoHash"] for row in rows[:limit]
                                            if originals[row["decisionId"]].state == "kept"})
        for row in rows[:limit]:
            if row.get("photoHash") in unreadable:
                originals[row["decisionId"]] = line_originals.checked(project, db, row, originals[row["decisionId"]])
    unproven = {row["decisionId"] for row in rows[:limit] if verdicts.capture_unproven(row)}
    with photo_pages.connection(project) as db:
        db.execute("BEGIN")
        state, _ = photo_pages.metadata(db)
        for row in rows[:limit]:
            if digest := row.get("photoHash"):
                row["reservedHoldout"] = digest in state.get("fieldHoldout", {})
                row["reservedTraining"] = digest in state.get("frozenTrainingSplits", {}) or db.execute(
                    "SELECT 1 FROM photos WHERE digest=? LIMIT 1", (digest,)).fetchone() is not None
    parts = _sent_parts(project, {row["photoHash"] for row in rows[:limit] if row.get("photoHash")}, index=True)
    page = decision_records.decision_response(request, project, rows, limit, "json")
    return dict(nextCursor=page["nextCursor"], items=[
        dict(decision=row, originalAvailable=(originals[row["decisionId"]].state == "kept"
                                              and originals[row["decisionId"]].reason is None
                                              and row["decisionId"] not in unproven),
             originalReason=UNPROVEN if row["decisionId"] in unproven else originals[row["decisionId"]].message,
             holdoutReason=UNPROVEN if row["decisionId"] in unproven else
             None if parts.get(row.get("photoHash")) else UNNUMBERED) for row in page["items"]])


UNNUMBERED = "부품 번호 없이 받은 사진이라 고정 평가에 넣을 수 없습니다. 학습에 쓰는 다른 사진이 같은 부품인지 확인할 수 없기 때문입니다. 이름표 후보로는 보낼 수 있습니다."


@router.post("/candidates",openapi_extra=policy("write",Send))
def send_candidate(project_id:str, request:Request, body:Send) -> FieldCandidate:
    project=routes._project(request)
    d,photo,file=record(project, body.decisionId, body.decisionRevision,
                        require_revision=bool(getattr(request.state, "team_actor", None)),
                        plain=getattr(request.state, "plain_reader", None))
    blind, read = getattr(request.state, "blind_reader", None), (d, photo)
    if hidden := decision_records.hidden_review(d, store.metadata(project)[0], blind):
        photo = dict(photo, decision=None, reviewer=None, reviewedAt=None)   # sent like a photo nobody decided
        d = dict(d, humanVerdict=None)
    _require_second_person(d, photo, store.metadata(project)[0])
    if inspection.failed(photo) or _closed(d, photo):
        raise ApiV2Error(409, "invalid_field_candidate",
                         "처리하지 못한 사진은 이름표 후보로 보낼 수 없습니다. 다시 촬영한 사진을 사용하십시오.")
    if not body.flagged and not (photo.get("reviewer") and photo.get("verdict") in ("NG","REVIEW")):
        raise ApiV2Error(409, "human_review_required",
                         "검사에서 불합격이나 재검으로 분류한 뒤 사람이 판정한 사진만 바로 보낼 수 있습니다. 그 밖의 사진은 검토 대상으로 표시하십시오.")
    stored, seen = read
    actor=inspection.actor(request)
    run = "line" if d["source"] == "api" else file.parent.name
    event=dict(run=run,decisionId=d["decisionId"],decision=_proposed(seen),**_origin(stored,seen),
               reviewer=seen.get("reviewer"),reviewedAt=seen.get("reviewedAt"),sentBy=actor,flagged=body.flagged)
    if hidden:
        event = _undecided(event, stored)
    proposed = event["decision"]
    part = _part(d)
    if run == "line" and not part and any((event.get("act") or {}).get("sampleUnreadable")
                                          for event in d.get("overrideHistory") or []):
        raise ApiV2Error(409, "part_unnumbered",
                         "부품 번호를 확인할 수 없어 같은 부품의 다른 사진이 고정 평가에 있는지 알 수 없습니다. 이름표 후보로 보낼 수 없습니다.")
    pixels = _picture(file)
    looked_up = _looked_up(project, {d["photoHash"]})
    with store.project_lock(project):
        state=store.read_state(project)
        _require_unchanged(project, *read, state)   # as it was read, also when its decision is not told here
        _require_second_person(d, photo, state)
        if project["task"] == "classification":  # The label of now, not the class name of the model or of that day.
            proposed = label_names.present(state, proposed)
            # A reject names no class. A good label that was called "NG" once does not make the photo a good one.
            if not event["sorting"] and event["decision"] == "NG" and proposed == store.normal_label(state):
                proposed = None
        digest=d["photoHash"]
        if digest in state.get("fieldHoldout",{}):
            raise ApiV2Error(409,"reserved_holdout","고정 평가 사진은 학습에 사용할 수 없습니다.")
        parts = looked_up[0].get(digest, set()) | ({part} - {None})
        if not {("picture", pixels), *(("part", name) for name in parts)}.isdisjoint(
                _frozen_marks(project, state, looked_up)):
            raise ApiV2Error(409, "reserved_holdout", "같은 부품의 사진이 고정 평가에 있어 학습에 사용할 수 없습니다.")
        pid=next((k for k,p in state["photos"].items() if p.get("sha256")==digest),None)
        existing = pid is not None
        if not pid:
            jid=receiving.reserve(project)["id"]
            receiving.advance(project,jid,"queued","waiting")
            try:
                name = _import_name(d["name"], file)
                with file.open("rb") as stream:
                    job=routes._import(request,project,[(Path(name),UploadFile(stream,filename=name))],
                                       None,None,jid,part_key=part)
                pid=job["keptPhotoIds"][0]
            except BaseException:
                receiving.finish(project,jid,False)
                raise
            else:
                receiving.finish(project,jid,True)
        with store.transaction(project) as state:
            item=state.setdefault("fieldCandidates",{}).setdefault(digest,dict(photoId=pid,events=[],sentAt=time.time()))
            # A number that was once known is never forgotten, whichever request comes again.
            item.update(photoId=pid, partId=part or item.get("partId"),
                        parts=sorted(parts | set(item.get("parts") or ()) | ({item.get("partId")} - {None})))
            # A retry of the latest send is idempotent. A → B → A is a new
            # proposal, otherwise the history would still describe B.
            previous = _restore(item["events"][-1], {d["decisionId"]: d}) if item["events"] else {}
            changed = any(previous.get(k) != v for k, v in event.items())
            if changed:
                item["events"].append({**event, "sentAt": time.time()})
            p=state["photos"][pid]
            pending = not p.get("label") and not p.get("reviewed") and proposed is not None
            if (proposed is None and event["decision"] == "NG" and not p.get("label") and not p.get("reviewed")
                    and p.get("labelSource") == "field" and p.get("pendingLabel")):
                # A corrected rejection also withdraws the earlier proposal on the same photo.
                p.update(pendingLabel=None, revision=p.get("revision", 0) + 1)
            if pending:
                if existing and (changed or p.get("pendingLabel") != proposed):
                    p["revision"] = p.get("revision", 0) + 1
                p.update(pendingLabel=proposed,labelSource="field")
            history = item["events"]
            records = _legacy_records(project, history)
            return dict(photoId=pid, proposedLabel=proposed, pendingReview=pending,
                        provenance=_withheld(project, [_restore(e, records) for e in history], state, blind))


def _undecided(event, row):
    """THE ONE SOURCE of what a proposal of a photo says to who must not know that its decision waits (``row``: its record,
    None when nobody can read it): the current verdict, and nobody's opinion. Without one it could only be sent flagged."""
    rejected, model, row = event["decision"] == "NG", event.get("modelDecision"), row or {}
    if not rejected and model == "NG" and row.get("modelVerdict") == "NG" and not row.get("rejectSample"):
        # The photo reads re-check now, and only a person can have changed the model's reject. One that was drawn for a
        # person (``reject_samples``) read re-check before anybody looked at it: nothing is left out of that.
        model = None
    return dict(event, decision="NG" if rejected else "REVIEW", modelDecision="NG" if rejected else model,
                reviewer=None, reviewedAt=None, flagged=True)


def _tells(event, row):
    """Is this proposal the decision that waits on its record? One of an earlier decision says nothing about it. Of a
    record that nobody can read, every proposal that names a person may be."""
    if row is None or not event.get("reviewer"):
        return bool(event.get("reviewer"))
    if row.get("source") == "api":
        check = row.get("lineSecondCheck") or {}
        waiting = check.get("first"), check.get("at")
    else:
        entry = decision_records.checked_entry(row.get("overrideHistory") or []) or {}
        waiting = entry.get("actor"), entry.get("at")
    return (event["reviewer"], event.get("reviewedAt")) == waiting


def _withheld(project, events, state, blind):
    """The proposals of a photo as they would read if the opinion that waits for this reader had not been given (R273)."""
    if not blind:
        return events
    with decision_records.connection(store.v2_dir(project)) as db:
        read = decision_records.record_recovery.readable    # a record nobody can read may be one that waits
        rows = {did: read(body) for did, body in db.execute(
            "select id,body from mes.decisions where id in (select value from json_each(?))",
            (json.dumps([event["decisionId"] for event in events]),))}
    told = []
    for event in events:
        did = event["decisionId"]
        row = rows.get(did)
        if did in rows and (row is None or decision_records.hidden_review(row, state, blind)) and _tells(event, row):
            event = _undecided(event, row)
        # Sent again without a change it is no new proposal (``send_candidate``): so it is here, once two read alike.
        if not told or {**event, "sentAt": None} != {**told[-1], "sentAt": None}:
            told.append(event)
    return told


def _counts():
    from collections import Counter
    return dict(byDecision=Counter(), byAgreement=Counter(), byDecisionAgreement={}, confirmed=0)


def _add(counts, event, confirmed):
    decision = event["decision"] or "unknown"
    if event["sorting"]:
        decision = f"분류 · {decision}"
    if not event["reviewer"] or event["modelDecision"] is None or event["decision"] is None:
        agreement = "unknown"
    else:
        agreement = "agree" if event["decision"] == event["modelDecision"] else "disagree"
    counts["byDecision"][decision] += 1
    counts["byAgreement"][agreement] += 1
    counts["byDecisionAgreement"].setdefault(decision, dict(agree=0, disagree=0, unknown=0))[agreement] += 1
    counts["confirmed"] += int(confirmed)


@router.get("",openapi_extra=policy("read"))
def field_summary(project_id:str,request:Request) -> FieldSummary:
    project = routes._project(request)
    state = store.read_state(project)
    active = routes.active_model(project, state)
    since = state["jobs"].get(active, {}).get("created_at")
    held = out_of_force(project, state)
    candidates = [item for digest, item in state.get("fieldCandidates", {}).items() if digest not in held]
    records = _legacy_records(project, (c["events"][-1] for c in candidates))
    field, trial = _counts(), _counts()
    unknown = 0
    for c in candidates:
        event = _restore(c["events"][-1], records)
        photo = state["photos"].get(c["photoId"], {})
        sent_at = event.get("sentAt") or c["sentAt"]
        reviewed_at = photo.get("reviewedAt")
        if not isinstance(reviewed_at, (int, float)):
            reviewed_at = 0
        if since is not None and max(sent_at, reviewed_at) <= since:
            continue
        if event["trial"] is None:
            unknown += 1
            continue
        confirmed = bool(photo.get("reviewedBy") and (photo.get("label") or photo.get("reviewed"))
                         and (since is None or reviewed_at > since))
        _add(trial if event["trial"] else field, event, confirmed)
    suggest = field["confirmed"] >= 10
    holdout, truths = _holdout(project, state)
    if holdout:
        holdout["waiting"] = _waiting(request, project, state, truths)
    return dict(activeModelId=active, since=since, **field, trial=trial if trial["byDecision"] else None,
                holdout=holdout, unverifiedCount=unknown, suggestRetraining=suggest,
                reasons=["confirmed_field_photos_at_least_10"] if suggest else [])


def _picture(file):
    """None: the file cannot be decoded, so only the file itself can be compared."""
    try:
        with file.open("rb") as stream, Image.open(stream) as image:
            return duplicate_labels.pixel_digest(image)
    except (OSError, SyntaxError, ValueError, Image.DecompressionBombError):
        return None


class _Staged:
    """The checked bytes of a line photo in a file of their own, ready to be moved into the evaluation set."""

    def __init__(self, path, data):
        self.path = path
        path.write_bytes(data)


@router.post("/holdout",openapi_extra=policy("write",Freeze))
def freeze_holdout(project_id:str,request:Request,body:Freeze) -> HoldoutSize:
    project=routes._project(request)
    def selected(did):
        try:
            return record(project, did, (body.decisionRevisions or {}).get(did),
                          require_revision=body.decisionRevisions is not None or bool(getattr(request.state, "team_actor", None)),
                          plain=getattr(request.state, "plain_reader", None))
        except ApiV2Error as exc:
            if exc.details is None:
                exc.details = {"staleDecisionId": did}
            raise

    def invalid(index, did, reason, code="invalid_holdout"):
        return ApiV2Error(409, code, f"평가 목록 {index}번 사진은 {reason} 이 사진을 목록에서 빼고 다시 시도하십시오.",
                          details={"staleDecisionId": did})

    if store.metadata(project)[0].get("fieldHoldout"):
        raise ApiV2Error(409,"already_frozen","평가 사진이 이미 고정되었습니다.")
    folder=store.v2_dir(project)/"field-holdout"
    folder.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".line-", dir=folder) as aside:
        # The photos of line records are read here, before the lock that every answer to the line takes.
        lines, pictures = {}, {}
        for index, did in enumerate(dict.fromkeys(body.decisionIds)):
            d, p, file = selected(did)
            pictures[d["photoHash"]] = _picture(file) or d["photoHash"]
            if d["source"] == "api":
                lines[did] = d, p, _Staged(Path(aside) / str(index), file.read_bytes())
        looked_up = _looked_up(project, pictures)

        with store.transaction(project) as state:
            if state.get("fieldHoldout"):
                raise ApiV2Error(409,"already_frozen","평가 사진이 이미 고정되었습니다.")
            catalog = {p.get("sha256") for p in state["photos"].values()}
            trained = _training_marks(project, state, looked_up)
            frozen, truths = {}, {}
            for index, did in enumerate(body.decisionIds, 1):
                if did in lines:
                    d, p, _ = lines[did]
                    _require_unchanged(project, d, p, state)
                else:
                    d,p,_=selected(did)
                digest=d["photoHash"]
                parts = looked_up[0].get(digest, set()) | ({_part(d)} - {None})
                if inspection.failed(p) or _closed(d, p):
                    raise invalid(index, did, "처리하지 못해 비교에 쓸 수 없습니다.")
                if d.get("sorting"):
                    raise invalid(index, did, "종류만 분류해 합격·불합격 비교에 쓸 수 없습니다.")
                if digest in catalog or ("picture", pictures[digest]) in trained:
                    raise invalid(index, did, "이미 프로젝트에 있습니다.")
                if digest in state.get("frozenTrainingSplits", {}):
                    raise invalid(index, did, "이미 학습 자료에 포함되었습니다.")
                if did in lines and not parts:
                    raise invalid(index, did, "부품 번호가 없어 같은 부품의 다른 사진이 학습에 있는지 확인할 수 없습니다.",
                                  "part_unnumbered")
                if not trained.isdisjoint(("part", part) for part in parts):
                    raise invalid(index, did, "같은 부품의 다른 사진이 이미 프로젝트에 있습니다.")
                hidden = decision_records.hidden_review(d, state, getattr(request.state, "blind_reader", None))
                if hidden and getattr(request.state, "tell_waiting", True):    # the manager holds the second check; which verdict waits is not said
                    raise invalid(index, did, "두 사람 확인을 마치지 않아 비교에 쓸 수 없습니다.")
                if hidden or not p.get("reviewer") or p.get("decision") not in ("OK","NG"):
                    raise invalid(index, did, "사람의 합격·불합격 판정이 없습니다.")
                if _unsettled(d, state):
                    raise ApiV2Error(409, decision_records.SECOND_CHECK_PENDING,
                                     f"평가 목록 {index}번 사진은 두 사람 확인을 마친 뒤에 고정할 수 있습니다.",
                                     details={"staleDecisionId": did})
                if truths.setdefault(pictures[digest], p["decision"]) != p["decision"]:
                    raise invalid(index, did, "목록에 있는 같은 사진과 판정이 다릅니다.", "conflicting_truth")
                if digest in frozen:
                    # Whichever of them stays, the photo keeps every number it was sent under.
                    parts |= set(frozen[digest]["parts"])
                    frozen[digest]["parts"] = sorted(parts)
                    # A duplicate must not erase a trial marker based on selection order.
                    if not d.get("trial"):
                        continue
                frozen[digest]=dict(decision=p["decision"], decisionId=did, name=d["name"], reviewer=p["reviewer"],
                                    partId=_part(d), parts=sorted(parts), pixelSha256=pictures[digest],
                                    trial=bool(d.get("trial")), sorting=False)
            for digest,item in frozen.items():
                if item["decisionId"] in lines:
                    lines[item["decisionId"]][2].path.replace(folder/digest)
                    continue
                _,_,src=selected(item["decisionId"])
                data=src.read_bytes()
                if hashlib.sha256(data).hexdigest()!=digest:
                    raise ApiV2Error(409,"original_changed","평가 원본이 변경되었습니다.")
                (folder/digest).write_bytes(data)
            state.update(fieldHoldout=frozen,fieldFrozenAt=time.time())
    return {"count":len(frozen)}


def _holdout_path(project, digest):
    folder = store.v2_dir(project) / "field-holdout"
    if folder.is_symlink() or not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest):
        raise OSError("invalid holdout")
    path = folder / digest
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode):
        raise OSError("invalid holdout")
    return path, (info.st_dev, info.st_ino, info.st_ctime_ns, info.st_size)


@lru_cache(maxsize=4096)
def _unchanged(path, identity):
    """Cache only the validation result while the sealed file identity is unchanged."""
    if store.sha256_file(path) != path.name:
        return False
    with Image.open(path) as image:
        require_original(image)
    return True


def _available(project, digest):
    try:
        return _unchanged(*_holdout_path(project, digest))
    except (ApiV2Error, OSError, ValueError, SyntaxError, Image.DecompressionBombError):
        return False


def _holdout_bytes(project, digest):
    """Check the actual bytes again for comparison and for the operator's review."""
    changed = ApiV2Error(409, "original_changed", "고정할 때와 같은 평가 원본을 확인할 수 없습니다.")
    try:
        path, _ = _holdout_path(project, digest)
        data = path.read_bytes()
    except OSError:
        raise changed from None
    if hashlib.sha256(data).hexdigest() != digest:
        raise changed
    return data


@router.get("/holdout/{decision_id}/image", response_class=Response,
            responses={200: {"content": {"image/png": {}}}}, openapi_extra=policy("read"))
def holdout_image(project_id: str, decision_id: str, request: Request):
    project = routes._project(request)
    with photo_pages.connection(project) as db:
        matches = db.execute(
            "select entry.key from meta, json_each(meta.body, '$.fieldHoldout') entry "
            "where json_extract(entry.value, '$.decisionId')=? limit 2", (decision_id,)
        ).fetchall()
    if len(matches) != 1:
        raise not_found("고정한 평가 사진")
    data = _holdout_bytes(project, matches[0][0])
    try:
        with Image.open(io.BytesIO(data)) as image:
            require_original(image)
            out = io.BytesIO()
            ImageOps.exif_transpose(image).convert("RGB").save(out, format="PNG")
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
        raise ApiV2Error(422, "unreadable", "고정한 평가 사진을 열 수 없습니다.") from None
    return Response(out.getvalue(), media_type="image/png", headers={"Cache-Control": "private, no-store"})


@router.post("/compare/{model_id}", responses=response_models.json_response(response_models.EvaluationPending, 202),
             openapi_extra=policy("write"))
def compare_field(project_id: str, model_id: str, request: Request) -> FieldComparison:
    project = routes._project(request)

    def now():
        state = store.metadata(project)[0]
        return [evaluation_jobs.asked_now(project), _present_truths(project, state, state.get("fieldHoldout", {}))]
    return evaluation_jobs.comparison(request, project, "field", model_id,
        lambda receipt: evaluation_jobs.run(project, "comparison", compare_holdout, request, project, model_id,
                                            receipt=receipt), now=now, models=[model_id])


def _at_threshold(prediction):
    """Separate a model pass sent to a person from an uncertain model verdict."""
    if inspection.failed(prediction):
        return None
    raw = prediction.get("verdictAtThreshold")
    if raw in ("OK", "NG", "REVIEW"):
        return raw
    if prediction.get("reason") == "learned_enhancement_requires_review":
        return None
    if inspection.held_model_good(prediction, {}):
        return "OK"
    verdict = prediction.get("verdict")
    return verdict if verdict in ("OK", "NG", "REVIEW") else None


def assessment(rows, mid):
    measured = [r for r in rows if r["modelVerdicts"].get(mid) in ("OK", "NG", "REVIEW")
                and r["predictions"].get(mid) in ("OK", "NG", "REVIEW")]
    defects = [r for r in measured if r["truth"] == "NG"]
    goods = [r for r in measured if r["truth"] == "OK"]
    missed = [r for r in defects if r["modelVerdicts"][mid] == "OK"]
    return dict(total=len(rows), trial=sum(bool(r["trial"]) for r in rows),
                defects=len(defects), missed=len(missed) if defects else None,
                heldMissed=sum(r["predictions"][mid] == "REVIEW" for r in missed),
                goods=len(goods), overcalls=sum(r["modelVerdicts"][mid] == "NG" for r in goods) if goods else None,
                review=sum(r["predictions"][mid] == "REVIEW" for r in measured),
                unavailable=len(rows) - len(measured))


def compare_holdout(request, project, model_id):
    with photo_pages.connection(project) as db:
        db.execute("BEGIN")
        state, _ = photo_pages.metadata(db)
        rows = db.execute("SELECT id,body FROM jobs WHERE id IN (?,?)", (state.get("activeModelId"), model_id))
        state["jobs"] = {jid: json.loads(body) for jid, body in rows}
    active = routes.active_model(project, state)
    previous = state.get("fieldComparisons", {}).get(model_id)
    summary, truths = _holdout(project, state)
    if summary and summary["unverified"]:
        waiting = sum(truth is None for truth in truths.values())
        unknown = summary["unverified"] - waiting
        raise ApiV2Error(409, "invalid_holdout", " ".join(filter(None, (
            waiting and f"평가 사진 {waiting}장이 결정을 기다리고 있어 비교할 수 없습니다. "
                        "‘현장에서 배운 것’의 비교 항목에서 해당 사진을 열어 합격 또는 불합격으로 확정하십시오.",
            unknown and f"출처나 합격·불합격 판정을 확인할 수 없는 평가 사진이 {unknown}장 있어 비교할 수 없습니다."))))
    if summary and summary["unavailable"]:
        raise ApiV2Error(409, "original_changed", "고정한 평가 원본을 모두 확인할 수 없습니다. 관리자에게 복구를 요청하십시오.")
    if (previous and previous["activeModelId"] == active and previous.get("facts")
            and all(not value["unavailable"] for value in previous["facts"].values())
            and comparison_stands(project, state, previous, truths)):
        return previous
    routes._model(request, project, model_id)
    policies = {mid: model_manifests.model_state(project, mid) for mid in (active, model_id) if mid}
    candidate = state["jobs"].get(model_id, {})
    frozen = policies[model_id].get("fieldHoldout", {}) if candidate.get("manifestDigest") else {}
    if (not frozen or not active or not state["jobs"][active].get("manifestDigest") or model_id == active
            or candidate["created_at"] <= policies[model_id].get("fieldFrozenAt", 0)):
        raise ApiV2Error(409, "comparison_unavailable", "고정 평가셋과 이후 학습한 후보 모델 및 운영 모델이 필요합니다.")
    rows = []
    records = _legacy_records(project, frozen.values())
    for digest, item in frozen.items():
        data = _holdout_bytes(project, digest)
        scores, raw = {}, {}
        for mid in (active, model_id):
            prediction = routes._predict(request, project, mid, data, item["name"], policy_state=policies[mid])
            raw[mid] = _at_threshold(prediction)
            scores[mid] = prediction.get("verdict") if raw[mid] is not None else None
        origin = _restore(item, records)
        if origin["sorting"]:
            raise ApiV2Error(409, "invalid_holdout", "종류 분류가 포함된 사진으로 합격·불합격을 비교할 수 없습니다.")
        rows.append(dict(decisionId=item["decisionId"], name=item["name"], truth=truths[digest],
                         predictions=scores, modelVerdicts=raw, trial=origin["trial"]))
    report = dict(activeModelId=active, candidateId=model_id, items=rows,
                  changedSinceFreeze=sum(truths[digest] != item["decision"] for digest, item in frozen.items()),
                  facts={mid: assessment(rows, mid) for mid in (active, model_id)},
                  correct={mid: sum(r["truth"] == r["predictions"][mid] for r in rows) for mid in (active, model_id)})
    with store.project_lock(project), photo_pages.connection(project) as db:
        fresh, _ = photo_pages.metadata(db)
        if fresh.get("activeModelId") != active:
            raise ApiV2Error(409, "designation_changed", "운영 모델이 바뀌었습니다. 새 운영 모델과 다시 비교하십시오.")
        if not comparison_stands(project, fresh, report):
            raise ApiV2Error(409, "holdout_changed", "비교하는 동안 평가 사진의 판정이 바뀌었습니다. 다시 비교하십시오.")
        fresh.setdefault("fieldComparisons", {})[model_id] = report
        db.execute("UPDATE meta SET body=?", (json.dumps(fresh),))
    return report
