"""Review assignments derived from the current photo and inspection records."""
from collections import Counter
from bisect import bisect_left
from contextlib import closing, contextmanager, nullcontext
from datetime import datetime, timezone
from functools import cache
import heapq
import json
import logging
import math
import os
import sqlite3
import time
from itertools import chain, groupby, islice
from typing import Annotated, Literal
from uuid import uuid4

import numpy as np

from backend import release_gate
from . import at_rest, record_wait, shared_cards
from .paging import Limit, Offset, listed, visible_projects
from fastapi import APIRouter, Query, Request
from pydantic import BaseModel, Field
from pydantic.json_schema import SkipJsonSchema

from backend.assistant.catalogue import policy
from . import field_reviews, field_settings as policy_controls
from .field_settings import FieldSettings, FieldSettingsChange
from . import access, carried, decision_records, display_names, held_now, history_entries, inspection, label_quality, label_requests, line_inference, line_originals, line_stops, moves, opinions, pass_stops, photo_pages, prelabel, review_claims, routes, shown, store, verdicts
from . import live_copies, model_binding, pass_releases, second_check_raise, seen_values, stored_values, unstarted, waiting_order, waiting_records, who_can_end
from .decision_reasons import LINE_SAMPLE_UNREADABLE, SAMPLE_UNREADABLE, SOURCE_WAITING, reason_message
from .errors import ApiV2Error, page_not_in_time
from .inspection_contract import SettlementState
from .legacy_inputs import require_readable

router = APIRouter(prefix="/projects/{project_id}/review")
KINDS = {"photo":"label", "proposal":"label", "correction":"label", "inspection":"inspect", "blocked":"inspect",
         "expert":"manage", "line":"inspect"}
LINE_WITHOUT_PHOTO = "lineWithoutPhoto"  # the key of ``counts`` for line records whose photo was not kept


class ClaimView(BaseModel):
    claimedBy: str | None
    claimedAt: datetime | None
    claimExpiresAt: datetime | None


class LabelRejection(BaseModel):
    reasons: list[label_quality.Reason]
    note: str = ""
    by: str
    at: str
    firstReviewer: str | None = None
    previousLabel: str | None = None


class ReviewGroup(BaseModel):
    total: int
    mine: int
    rejected: int
    firstRejection: LabelRejection | None = None
    # Photos sent back to a person (``blocked``): the first one's ``reasonText`` is the reason of all of them.
    sameReason: bool | None = None
    runCount: int | None = None


ReviewKind = Literal["line", "photo", "proposal", "inspection", "blocked", "expert", "second", "correction"]


class LineSender(BaseModel):
    """The line key a record arrived with: its number and the equipment name it had then."""
    id: str
    name: str | None = None


class LabelCorrection(BaseModel):
    """A label change somebody asked another person to confirm. The photo still has the original label."""
    original: label_requests.OriginalLabel
    proposal: label_requests.LabelProposal
    missed: bool
    evaluatedLabel: str | None = None


class Disagreement(BaseModel):
    """A disagreement a line record waits on: the decision that keeps its weight and the other opinion
    (None when the disagreement was an undo of someone else's decision). A manager settles it."""
    decision: Literal["OK", "NG"]
    opinion: Literal["OK", "NG"] | None = None
    settlement: SettlementState | None = None


class ReviewItem(ClaimView):
    id: str
    kind: ReviewKind
    group: ReviewGroup | None = None
    photoId: str | None = None
    photoName: str | None = None
    originalUrl: str | None = None
    partId: str | None = None
    # A line record whose photo was not kept (``line_inference.confirmation_basis`` is ``part``): false, with
    # what the line was answered automatically and why the record is in review. The part itself is checked.
    # The same for a record whose kept photo cannot be read any more, which ``photoUnreadable`` says.
    photoAvailable: bool | None = None
    photoUnreadable: bool | None = None
    # On such a record: the project's two-person check is on. The setting, the same for everybody and for every record; it
    # says nothing about this one.
    secondCheckOn: bool | None = None
    automaticResult: Literal["합격", "불합격", "재검"] | None = None
    reasonText: str | None = None
    # Why such a record has no photo to show (``line_originals``).
    originalNote: str | None = None
    # Which line sent such a record. Absent on records from before the sender was stored.
    lineSender: LineSender | None = None
    disagreement: Disagreement | None = None
    revision: int | None = None
    runDisplayName: str | None = None
    trial: bool = False
    jobId: str | None = None
    run: str | None = None
    source: Literal["photo", "inspection"] | None = None
    firstReviewer: str | None = None
    imported: bool = False   # a label that came with a file: ``firstReviewer`` brought it in
    decision: str | None = None
    # A blind second check: the first decision is not sent; the person sends their own verdict (``decide``).
    blind: bool = False
    # One person's reject that a second person confirms. It reads 불합격 for everybody and is no re-check, so it is a list of
    # its own, on Today and on every page that counts the second checks.
    confirmsReject: bool = False
    # People disagree about this photo (``verdicts.DISPUTED``): a list of its own on Today, also with the check switched off.
    disputed: bool = False
    # Such a photo in the list of the person who made the difference: nobody else in the project may decide it.
    nobodyElse: bool = False
    # A pass that the model alone gave earlier, while this version opens no automatic pass. The part may have left already,
    # so these photos are a group of their own, the oldest first.
    earlierPass: bool = False
    sorting: bool = False
    reason: str | None = None
    defectScore: float | None = None
    flaggedBy: str | None = None
    at: str | None = None
    rejection: LabelRejection | None = None
    correction: LabelCorrection | None = None


class LeftOut(BaseModel):
    inspections: int
    photos: int


class ModelStop(BaseModel):
    projectId: str
    reason: str
    count: int
    page: Literal["model", "settings", "region", "evidence"]


class ReviewQueueView(BaseModel):
    # One informational notice per project. Its photos still await a person in items.
    modelWarnings: dict[str, Literal["model_files_unconfirmed"]] = Field(default_factory=dict)
    modelStops: list[ModelStop] = Field(default_factory=list)
    items: list[ReviewItem]
    counts: dict[str, int]
    # Only a Today summary includes the other visible projects. An empty list
    # means no work, a missing project or an explicit error never means zero.
    otherProjects: dict[str, list[ReviewItem]] = Field(default_factory=dict)
    unavailable: dict[str, Literal["review_origin_missing", "upgrade_check_running", "records_preparing", "page_not_in_time", "unavailable"]] = Field(
        default_factory=dict)
    # In a Today summary, by project: when its items were read, if that is not now (its files are busy). Absent: all of now.
    readAt: dict[str, str] | None = None
    # On a summary, by project: the inspections that cannot be read now, and how many photos of them wait and are in no list
    # and no number of this answer. The operation status names these inspections. Absent: none.
    leftOut: dict[str, LeftOut] = Field(default_factory=dict)


class ReviewActionView(ClaimView):
    item: str


class Settings(BaseModel):
    # The two-person check (``review_claims``): 0 off, 100 on for every person's pass. The name is kept; no other
    # value is accepted (``require_check_value``), and a stored value between reads as on.
    secondCheckPercent: int = Field(ge=0, le=100, description="0: off. 100: every person's pass waits for a second "
                                    "person who agrees. No other value is accepted.")
    # The first person's name and opinion are not displayed to who can still give the second one, until it is stored.
    # On unless a manager turns it off. Absent in a request: left as it is.
    secondCheckBlind: bool | None = None
    # The first pass of a line record may rest on the statement that the part itself was checked, with a note, instead
    # of on the photo (``shown.require_part``); that of an inspected photo never does. On unless a manager turns it off.
    # Absent in a request: left as it is.
    partCheckAllowed: bool | None = None


class SettingsRead(BaseModel):
    """What the sender read of these settings before the change: at least the ones that the request changes."""
    secondCheckPercent: int | None = Field(default=None, ge=0, le=100)
    secondCheckBlind: bool | None = None
    partCheckAllowed: bool | None = None


class SettingsChange(BaseModel):
    """Only what is named changes. A setting that somebody else changed since ``expected`` was read refuses the whole save."""
    secondCheckPercent: int | None = Field(default=None, ge=0, le=100, description="0: off. 100: every person's pass waits for "
                                           "a second person who agrees. No other value is accepted. Absent: left as it is.")
    secondCheckBlind: bool | None = None
    partCheckAllowed: bool | None = None
    expected: SettingsRead | None = None


def require_seen(now: Settings, values, expected):
    """Refuse a save that was made on another state of these settings than the one in force.

    Together with other settings an off of the two-person check says nothing about what its sender meant: it can be the old
    value of a page that was opened before somebody turned the check on. Such a save has to name what it read. The check
    alone, by its own name, is the change itself."""
    seen = expected.model_dump(exclude_none=True) if expected else {}
    turned_off = now.secondCheckPercent and values.get("secondCheckPercent") == 0
    if (any(getattr(now, key) != value for key, value in seen.items())
            or turned_off and len(values) > 1 and "secondCheckPercent" not in seen):
        raise ApiV2Error(409, "review_settings_changed", policy_controls.CHANGED)


def require_check_value(value):
    """The two-person check of this release is off (0) or on for every pass (100)."""
    if value not in (0, review_claims.ON):
        raise ApiV2Error(422, "second_check_value",
                         "두 사람 확인은 0%(사용 안 함) 또는 100%(모든 합격)로만 설정할 수 있습니다.")


NEEDS_ACCOUNTS = ("로그인 없이 쓰는 설치에서는 사람을 구분할 수 없어 두 번째 확인을 마칠 수 없습니다. 두 사람 확인을 사용하려면 "
                  "먼저 팀 서버로 설치하고 확인할 사람마다 계정을 만드십시오.")


def require_accounts(request, state, value):
    """The check is not turned on where nobody signs in: no second person could ever be counted there, and every pass
    a person gives would stay a re-check. Where it is on already it stays until somebody turns it off."""
    if value and not review_claims.checking(state) and not access.has_accounts(request):
        raise ApiV2Error(409, "second_check_needs_accounts", NEEDS_ACCOUNTS)


def blind_second_check(state):
    return state.get("secondCheckBlind", True) is not False


class ReviewSettingsView(Settings):
    # Why the check cannot be turned on in this installation (``require_accounts``); absent where it can.
    secondCheckUnavailable: str | None = None
    missRateTarget: float | None = None
    validationPolicy: dict | None = None


class RaisePreview(BaseModel):
    """What turning the two-person check on (``secondCheckPercent`` 100) or off (0) would reach now
    (``second_check_raise``)."""
    secondCheckPercent: int
    current: int
    waiting: int      # people's passes that start waiting for a second person
    fallen: int       # the model's passes that lose their ground: catches of one person are no evidence while they wait
    ended: int        # turned on: the passes that become a re-check, ``waiting`` and ``fallen`` together
    deleted: int      # of ``ended``: in a deleted inspection, where nobody can confirm them
    standing: int     # turned off: the records that are a pass again
    # Their files (a watch's copy, a per-verdict copy) that move out of the pass folder, or into it if off. None: an output
    # folder does not answer, and the number is not known.
    passFolder: int | None
    copies: int       # always 0: no pass is carried (kept for clients that read it)
    lineAnswers: int  # always 0: no pass is carried (kept for clients that read it)
    notices: int      # notices the receiver gets: a correction of each pass it was told of, a pass when turned off


NO_STEP = "항목을 맡고 해당 검토 작업을 선택하십시오."


class Action(BaseModel):
    item: str = Field(max_length=256)
    # ``decide``: a blind second check of an inspected photo. The second person gives their own ``verdict``
    # without having seen the first; the server records it as agreeing or disagreeing with the first.
    action: Literal["claim","release","resolve","agree","disagree","takeover","decide"]
    expectedClaim: review_claims.ClaimGuard = None
    note: str = Field(default="", max_length=1000)
    reasons: list[label_quality.Reason] = Field(default_factory=list, max_length=7)
    verdict: str | None = Field(default=None, min_length=1, max_length=256)
    # How long the photo was on the second person's screen before the decision (ms); absent: unmeasured.
    visibleMs: int | None = Field(default=None, ge=0, le=86_400_000)
    seen: seen_values.Hidden = None   # what was on their screen; stored with the answer, decides nothing
    # For an inspected photo read only to refuse it (``shown.refuse_part``). Never stored.
    partChecked: SkipJsonSchema[bool] = Field(default=False, exclude=True)
    # A label request that makes a defect good, confirmed without the photo at full size: the scale of the press in
    # percent (100: the photo at its own resolution had not arrived). Absent: at full size.
    reducedScale: int | None = Field(default=None, ge=0, le=100)


class Flag(BaseModel):
    photoId: str
    reason: str = Field(min_length=1, max_length=1000)


def now():
    return datetime.now(timezone.utc).isoformat()


def identity(request):
    return getattr(request.state,"team_actor",{}).get("username","process-token")


# The queue needs neither the model policy nor the potentially large region arrays.
_QUEUE_FIELDS = ("name", "verdict", "reasons", "trial", "sorting", "prediction", "modelVerdict", "humanVerdict",
                 "source", "decisionSourceRun", "carriedDecision")


# Which line records a person can decide is one rule (line_inference.confirmation_basis). With it: which line
# sent the record, what the line was answered automatically and why the record is in review (the reason it had
# before a person's waiting pass).
_LINE_COLUMNS = f"""{line_inference.BASIS_SQL} AS basis,
    CASE WHEN json_type(body,'$.lineKey.id')='text' THEN json_extract(body,'$.lineKey.id') END AS sender,
    CASE WHEN json_type(body,'$.lineKey.name')='text' THEN json_extract(body,'$.lineKey.name') END AS sender_name,
    CASE WHEN {verdicts.FIRST_ANSWER_UNKNOWN_SQL} THEN NULL WHEN json_type(body,'$.sourceDecisionChanged')='object' THEN '합격'
         WHEN json_extract(body,'$.modelVerdict')='OK' THEN '합격'
         WHEN json_extract(body,'$.modelVerdict')='NG' THEN '불합격' ELSE '재검' END AS automatic,
    CASE WHEN json_extract(body,'$.lineSecondCheck.state')='pending'
         THEN coalesce(json_extract(body,'$.sourceDecisionChanged.reason'), {stored_values.reason_sql("initialReasons")})
         WHEN {stored_values.verdict_sql()}='합격' THEN
             CASE WHEN {history_entries.UNSUPPORTED_GOOD} THEN '{verdicts.LEGACY_HELD}' ELSE '{pass_stops.UNMATCHED}' END
         ELSE {stored_values.reason_sql()} END AS reason,
    json_object('prediction', json_extract(body,'$.prediction'), 'policy', json_object(
        'normalLabel', json_extract(body,'$.policy.normalLabel'),
        'noCutoffReason', json_extract(body,'$.policy.noCutoffReason'))) AS judged,
    CASE WHEN {stored_values.reason_sql()}='{verdicts.SETTLEMENT_OPEN}' THEN 'NG'
         WHEN json_extract(body,'$.overrideHistory[#-1].event')='disagreement'
         THEN coalesce(json_extract(body,'$.overrideHistory[#-1].act.verdict'),
                       json_extract(body,'$.overrideHistory[#-1].previous')) END AS disputed,
    CASE WHEN {stored_values.reason_sql()}='{verdicts.SETTLEMENT_OPEN}' THEN 'OK'
         WHEN json_extract(body,'$.overrideHistory[#-1].event')='disagreement'
         THEN json_extract(body,'$.overrideHistory[#-1].opinion') END AS opinion,
    CASE WHEN json_extract(body,'$.source')='api' AND ({stored_values.reason_sql()}='{verdicts.SETTLEMENT_OPEN}'
              OR json_extract(body,'$.overrideHistory[#-1].event')='disagreement') THEN body END AS said"""
# For the list of the line passes that were taken back (``carried.waiting``).
LINE_WAITS = f"({line_inference.BASIS_SQL}) IS NOT NULL AND {waiting_records.line_asked()}"
UNREADABLE_IN_FRONT = 20   # a summary passes over so many photos that cannot be read before it shows the next one unread
UNREADABLE = "unreadable"  # ``basis`` of a record whose kept photo cannot be read: decided like ``part``


@contextmanager
def _ledger(project):
    """The decision ledger to read, or None where it says nothing yet. Today reads every visible project. Do not create or
    upgrade a decision ledger on a queue read. Only absence is empty. An unreadable ledger must fail the read."""
    ledger = store.v2_dir(project) / decision_records.FILE
    try:
        ledger.lstat()
    except FileNotFoundError:
        yield None
        return
    with closing(sqlite3.connect(":memory:", uri=True, timeout=record_wait.seconds(ledger.parent, 15))) as db:
        decision_records.record_recovery.as_text(db, ledger.parent)
        db.execute("ATTACH DATABASE ? AS mes", (ledger.as_uri() + "?mode=ro",))
        # The first writer may have opened the file but not yet committed its schema.
        there = db.execute("SELECT 1 FROM mes.sqlite_master LIMIT 1").fetchone()
        yield db if there and db.execute("SELECT 1 FROM mes.decisions LIMIT 1").fetchone() else None


def _line_heads(db, state, actor, observed_at):
    """The line records that wait for ``actor`` or somebody else, in the order of the list: no more of each than the order,
    the numbers and the claims need, since a line that hands out no pass by itself leaves thousands a day here. The records
    with a photo first, then the ones whose photo was not kept or is gone, each in arrival order.

    Whether a photo can be decoded is asked of the ones that are shown (``_line_items``). ``broken``: it was asked before,
    and cannot. That moves no record: a page would lose the ones that take the place of what the page before it found."""
    waiting = list(waiting_records.lines(db))
    if any(row[2] is not None for row in waiting):
        shared_cards.personal()
        waiting = [row for row in waiting if row[2] is None or row[2] != actor]   # not their own pass again
    gone, broken = line_inference.photos_gone(db, {digest for _, basis, _, digest in waiting if basis == "photo"})
    heads = [dict(id=f"line/{did}", kind="line", photoAvailable=basis == "photo" and digest not in gone, digest=digest,
                  broken=digest in broken, place=place, claimedBy=review_claims.active_claim(state, f"line/{did}", observed_at).get("owner"))
             for place, (did, basis, _, digest) in enumerate(waiting)]
    return sorted(heads, key=_photo_first)


def _photo_first(head):
    return not head["photoAvailable"], head["place"]


def _line_records(db, heads):
    """What the list shows of these line records, by their number. One that waits no longer is not among them."""
    _, waits = waiting_records.line_columns()
    held = waiting_records.restored(db)   # the passes held after a restore, whatever else they say
    return {row[0]: row for row in db.execute(
        f"""SELECT id, name, revision, at, part, basis, automatic, reason, sender, sender_name, disputed, opinion, said,
                   judged, damaged, restored
            FROM (SELECT id, at, json_array_length(body,'$.overrideHistory') AS revision,
                         json_extract(body,'$.name') AS name, json_extract(body,'$.partId') AS part, {_LINE_COLUMNS},
                         {waiting_records.LINE_DAMAGED} AS damaged, {held} AS restored
                  FROM {waiting_records.READABLE} WHERE id IN (SELECT value FROM json_each(?))
                   AND json_extract(body,'$.source')='api' AND ({held} OR {waits}))""",
        (json.dumps([head["id"].removeprefix("line/") for head in heads]),)).fetchall()}


def _parsed(text):
    """What SQLite projected from a body, or None. It can read a body that is no UTF-8, and nobody else can
    (``record_recovery.as_text``): the list names that record and goes on, and the next comparison sets it aside."""
    try:
        return json.loads(text) if text else None
    except ValueError:
        return None


def _line_read(db, state, actor, observed_at, choose):
    """``(heads, records)``: what ``_line_items`` needs of the ledger, from one moment."""
    heads = _line_heads(db, state, actor, observed_at)
    return heads, _line_records(db, choose(heads, None))


def _line_items(project, state, actor, observed_at, choose, deadline=None, read=None):
    """The line records ``choose`` picks from the heads, whole. ``choose(heads, unreadable)``: ``unreadable(head)`` reads
    the photo; None instead of it asks for every record that can be picked, whatever the photos say. ``read`` (``_line_read``): what the
    ledger said at the moment of which the caller tells the rest. Every statement is read to its end, so nobody who writes waits while
    photos are read."""
    with _ledger(project) as db:
        if db is None:
            return

        def unreadable(*heads):
            """The photos of these records that are gone, are not what was judged or cannot be decoded."""
            return line_inference.unreadable_photos(db, {head["digest"] for head in heads if head["photoAvailable"]})

        if read is not None:
            heads, records = read
            chosen = choose(heads, unreadable)
        for _ in range(3 if read is None else 0):   # a decision stored between the two readings leaves a place that another record takes
            if deadline is not None:
                from .operation_trends import begin_complete
                begin_complete(db, project, deadline)
            heads = _line_heads(db, state, actor, observed_at)
            if deadline is not None:
                db.rollback()
            chosen = choose(heads, unreadable)
            records = _line_records(db, chosen)
            if len(records) == len({head["id"] for head in chosen}):
                break
        bad = unreadable(*chosen)
    # Of the ones that are shown together, those whose photo turns out unreadable stand behind the others.
    for head in sorted(chosen, key=lambda head: not head["photoAvailable"] or head["digest"] in bad):
        if (row := records.get(head["id"].removeprefix("line/"))) is None:
            continue
        (did, name, revision, at, part, basis, automatic, reason, sender, sender_name, disputed, opinion, body, judged,
         damaged, restored) = row
        fields = dict(photoName=_text(name), revision=revision, at=at, **({"partId": part} if part else {}))
        if disputed in ("OK", "NG"):
            # The record waits on a disagreement: both decisions, for the manager who settles it, and what the
            # last settlement answered already.
            said = _parsed(body)
            fields["disagreement"] = dict(decision=disputed, opinion=opinion if opinion in ("OK", "NG") else None,
                                          settlement=said and opinions.settlement_state(opinions.reading(said, state)))
        if basis == "photo" and (not head["photoAvailable"] or head["digest"] in bad):
            # A record whose kept photo is gone, is not the photo that was judged or cannot be decoded is not a dead end:
            # it says that its photo cannot be read, and the route decides it the same way (``decision_basis``).
            basis = UNREADABLE
        if basis == "photo":
            fields["originalUrl"] = f"/api/v2/projects/{project['id']}/line-decisions/{did}/photo"
        else:
            fields.update(photoAvailable=False, automaticResult=automatic, reason=reason,
                          reasonText=reason_message(reason, judged=_parsed(judged)) if reason else None,
                          **({"photoUnreadable": True} if basis == UNREADABLE else {}),
                          **({"secondCheckOn": True} if review_claims.checking(state) else {}),
                          **({"lineSender": dict(id=sender, name=sender_name)} if sender else {}))
        if reason == pass_stops.UNMATCHED:   # with a photo as well: the line was told a pass, and nothing else says why it is here
            fields.update(reason=reason, reasonText=LINE_SAMPLE_UNREADABLE)
        if restored:
            fields.update(reason="restored_pass_held", reasonText="복원 뒤 합격을 보류했습니다. 부품과 판정 기록을 확인하십시오.")
        if damaged:
            fields.update(reason=stored_values.UNREADABLE, reasonText=stored_values.MESSAGE)
        yield dict(id=head["id"], kind="line", **fields)


def _inspection_snapshot(db, state, *, own_rejects=(), whole=None):
    """The inspected photos that can wait, in ``review_items``. True: without the ordinary re-checks, about which the index says
    everything, unless they are among ``whole``. False: there is no index yet, and these are all. The caller releases the decision
    ledger before it opens any run or yields a partial page.

    Inspection commits update the run and ledger together. A reader holding a ledger
    cursor while it waits for the run can block that same commit. Keep only the queue
    projection and the latest review event in SQLite's temporary store.
    Historical corrections without an explicit decision are not second checks.
    They may have no run reference, so exclude them before opening any run.
    ``own_rejects``: passes people gave that are held now (``held_now``).
    """
    indexed = waiting_records.photo_candidates(db, state, own_rejects, whole)
    if indexed and _still_ahead(db, own_rejects):
        db.execute("CREATE TEMP TABLE review_items AS SELECT * FROM ahead WHERE id IN (SELECT id FROM looked) AND id IN (SELECT id FROM candidates)")
        _review_items(db, state, "id IN (SELECT id FROM candidates EXCEPT SELECT id FROM looked) AND", (), own_rejects, "INSERT INTO review_items")
    else:
        _review_items(db, state, "id IN (SELECT id FROM candidates) AND" if indexed else "", (), own_rejects)
    return indexed


def _review_items(db, state, which, args, own_rejects=(), into="CREATE TEMP TABLE review_items AS"):
    # With the check on every person's pass is asked about anyway; switched off, only the ones somebody answered about.
    second_checks = review_claims.checking(state)
    answered = [] if second_checks else review_claims.answered_photos(state)
    # Only re-read candidates already indexed by a write or the incremental fill.
    # Keep the ordinary waiting queries below even while that fill is incomplete.
    damaged = waiting_records.PHOTO_DAMAGED
    paths = ", ".join(f"'$.{key}'" for key in _QUEUE_FIELDS)
    answered_for = decision_records.ANSWERED.replace("mes.decisions.", "decisions.")
    db.execute(f"""{into}
        SELECT id, at, json_extract(body,'$.source') AS source,
               json_extract(body,'$.runId') AS run, json_extract(body,'$.rowId') AS pid,
               json_extract(body,'$.fieldAssignment.stream')='audit' AS audit,
               json_extract(body,'$.defectScore') AS score,
               {waiting_records.CHECKED_ENTRY} AS latest, {damaged} AS damaged,
               json_extract(body,{paths}) AS summary,
               -- A pass that is looked at with its whole record: one with an entry nobody can read
               -- (decision_records.unmatched), whether the two-person check is on or off; with the check off, one a second
               -- person answered about (decision_records.held_by_answer); with the check on, a person's pass whose history holds a manager's
               -- settlement (checked by who stands behind it, J5) or ends in no entry of a decision.
               CASE WHEN {stored_values.verdict_sql()}='합격' AND (
                    {decision_records.ILLEGIBLE} OR {answered_for} OR ? AND {waiting_records.SETTLED})
                    THEN body END AS whole
        FROM {waiting_records.READABLE}
        WHERE {which} json_extract(body,'$.source')!='api'
          AND (damaged OR {stored_values.verdict_sql()}='재검'
               OR (? AND json_extract(latest,'$.event')='decision')
               OR whole IS NOT NULL OR id IN (SELECT value FROM json_each(?)))""",
               (json.dumps(answered), second_checks, *args, second_checks, json.dumps(list(own_rejects))))


AHEAD, PART = 500, 200


def _read_ahead(db, state, whole, deadline):
    """Where many records have more to say than that they wait, read them before the moment of the answer, each ``PART`` in a
    transaction of its own. The answer reads the ones again that changed since (``_still_ahead``)."""
    if not waiting_records.ready(db):
        return
    since = waiting_order.last(db)
    waiting_records.photo_candidates(db, state, (), whole)
    # The ones that were written past the index are read at the moment itself: nothing names a second change of theirs.
    names = [identifier for identifier, in db.execute(f"SELECT id FROM candidates WHERE id NOT IN ({waiting_records.LIVE})").fetchall()]
    db.execute("DROP TABLE candidates")
    if len(names) <= AHEAD:
        return
    for start in range(0, len(names), PART):
        if record_wait.gone():
            raise shared_cards.Gone
        if time.monotonic() > deadline:
            raise page_not_in_time()
        _review_items(db, state, "id IN (SELECT value FROM json_each(?)) AND", (json.dumps(names[start:start + PART]),),
                      into="INSERT INTO ahead" if start else "CREATE TEMP TABLE ahead AS")
        db.commit()
    db.execute("CREATE TEMP TABLE looked AS SELECT value AS id FROM json_each(?)", (json.dumps(names),))
    db.execute("CREATE TEMP TABLE looked_at AS SELECT ? AS seq, ? AS mark", since)
    db.commit()


def _still_ahead(db, own_rejects):
    """Leave in ``looked`` the records that say what they said when they were read ahead."""
    if not db.execute("SELECT 1 FROM temp.sqlite_master WHERE name='looked_at'").fetchone():
        return False
    since = db.execute("SELECT seq,mark FROM looked_at").fetchone()
    if not waiting_order.follows(db, *since):
        return False
    db.execute(f"""DELETE FROM looked WHERE id IN (SELECT id FROM mes.trend_waiting_changes WHERE seq>?) OR id IN ({waiting_records.LIVE})
                   OR id IN (SELECT value FROM json_each(?))""", (since[0], json.dumps(list(own_rejects))))
    return True


def _unread_photos(db, project):
    """The inspected photos whose record nobody can read: no JSON at all, or JSON that is no record. Each gets a row of its own in
    ``review_items``, by what the number of the record and the kept facts still say: the photo waits, and nothing of it is confirmed.
    A record whose number names no photo of an inspection cannot be listed (``unreadableLines`` of the day names it)."""
    home = inspection.home(project)
    for identifier in waiting_records.unread(db):
        decision_records.unreadable_record(identifier)
        if not (key := decision_records.record_recovery.photo_key(identifier, home)):
            continue
        at, name, trial = db.execute("""SELECT d.at,f.name,f.trial FROM mes.decisions d
                                        LEFT JOIN mes.trend_facts f ON f.id=d.id WHERE d.id=?""", (identifier,)).fetchone()
        said = dict(name=_text(name), trial=bool(trial))
        db.execute("INSERT INTO review_items(id,at,source,run,pid,damaged,summary) VALUES(?,?,'run',?,?,1,?)",
                   (identifier, at, *key, json.dumps([said.get(field) for field in _QUEUE_FIELDS])))


MOMENTS = 3          # so often an answer begins again when it held the ledger for too long or too much changed meanwhile
HOLD_SECONDS = 1.0   # an answer that has not read what it needs by then lets go of the ledger, and is refused when it happens again


SPARE = 50   # so many more than a page shows are read for it at first (``_read_queue``)
NAMES = 50   # the names of so many photos of the list are read at a time


def _photo_names(db, identifiers):
    """Read only the names the page shows, from the same snapshot as the ranks."""
    return {did: _text(name) for did, name in db.execute(
        "select id,name from review_names where id in (select value from json_each(?))", (json.dumps(identifiers),))}


def _keep_names(db, identifiers):
    db.execute("create temp table review_names(id text primary key,name) without rowid")
    if identifiers:
        db.execute(f"""insert or ignore into review_names
                    select id,json_extract(body,'$.name') from {waiting_records.READABLE}
                    where id in (select value from json_each(?))""", (json.dumps(identifiers),))


def _place(score, run, photo):
    """The place of an inspected photo in the list, as SQLite sorts ``review_items``: without a score first, then the highest one."""
    number = isinstance(score, (int, float))
    return 0 if score is None else 2 if number else 1, -score if number else 0, str(run or ""), photo if isinstance(photo, int) else 0


def _score(rank):
    """The defect score that a ``rank`` of ``waiting_records`` stands for. None: the photo has none, or it is not said (audit)."""
    return None if rank == -math.inf else 0.0 - rank


def _unread_passes(db, models, state):
    """``{inspection: photos}`` of the inspections that the last comparison could not read (``unread_runs``). Their passes are
    held until one can (``pass_stops._inspection``), and no list asks a person for them: so many are left out. A pass that is
    held by something else as well is in the list."""
    found = {}
    for run in decision_records.record_recovery.unread(db, inspection.deleted_run_ids(state)):
        passes, = db.execute("select count(*) from mes.trend_facts where id>=? and id<? and final='P' and trial=0",
                             decision_records.record_recovery.keys(run)).fetchone()
        found[run] = max(0, passes - models.number(run, db))
    return found


def _run_photo(identifier):
    """A pending item without its original cannot be treated as a completed review."""
    run, _, photo = identifier.rpartition("-")
    if (not run or run in (".", "..") or "/" in run or "\\" in run
            or not photo.isascii() or not photo.isdigit() or len(photo) > 19 or int(photo) > 2**63 - 1):
        raise ApiV2Error(409, "review_origin_missing", "재검할 사진의 검사 기록을 확인할 수 없습니다. 담당자에게 문의하십시오.")
    return run, photo


def _text(name):
    """The name of a photo for the list. A damaged record can hold anything there, and the list goes on without it (R296)."""
    return name if isinstance(name, str) else None


def training_label_checks(state, request, task=None):
    """Current project totals, including labels the person starting training cannot review themselves."""
    percent = review_claims.percent(state)
    actor = getattr(request.state, "team_actor", None)
    if not percent or not actor or "operate" not in access.allowed_actions(access.role(state, actor)):
        return {}
    pending = below = 0
    decided = state.get("reviewResults", {})
    agreements = state.get("labelAgreements", {})
    for pid, photo in state["photos"].items():
        if photo.get("inputIssue") or not photo.get("reviewedBy") or review_claims.needs_label(photo, task):
            continue
        key = review_claims.second_key("photo", pid, photo.get("revision", 0), percent)
        if key is None:
            continue
        item = f"second/{key}"
        if item not in decided:
            pending += 1
            if item in agreements and label_quality.pending_agreement(agreements[item]).get("below"):
                below += 1
    return {"labelChecks": {"pending": pending, "below": below}}


NOBODY_ELSE = "판정할 수 있는 다른 사람이 없습니다. 이견을 정리하거나 본인의 의견을 되돌리십시오."
RAISED = "raised"   # on a row of ``entries`` alone: the person asking is the one whose word made the difference


def disagreement(entry):
    """Is this entry of a photo's history a person's disagreement with what somebody else had said?"""
    act = entry.get("act") if isinstance(entry, dict) else None
    return isinstance(act, dict) and act.get("kind") == verdicts.DISAGREE


def _every(heads, unreadable):
    return heads


def one_line(item):
    """For ``entries``: of the line records only this one."""
    return lambda heads, unreadable: [head for head in heads if head["id"] == item]


_specs = {}   # file of an inspection -> (what the file was, what the inspection was started with)
SPECS = 10_000


def _spec(root):
    """What an inspection was started with. A file that did not change since says the same."""
    file = root / "run.sqlite"
    try:
        found = file.stat()
        stamp = found.st_dev, found.st_ino, found.st_size, found.st_mtime_ns, found.st_ctime_ns
    except OSError:
        found = stamp = None   # opening it says why
    if stamp and (kept := _specs.get(str(file))) and kept[0] == stamp:
        return kept[1]
    with closing(sqlite3.connect(file.as_uri() + "?mode=ro", uri=True, timeout=record_wait.seconds(root.parent.parent, 5))) as db:
        spec = stored_values.run_spec(db)
    if stamp and time.time_ns() - found.st_mtime_ns > held_now.SETTLED:
        while len(_specs) >= SPECS:
            _specs.pop(next(iter(_specs)), None)
        _specs[str(file)] = stamp, spec
    return spec


class _Many:
    """The rows of one part of the list that are shown when their turn comes and about which there is nothing to ask before: those
    ``chosen`` of a part of ``waiting_order``. ``between`` hands out the ones between two places, without the ones before the page."""

    def __init__(self, order, part, chosen, key):
        self.order, self.part, self.rows, self.key = order, part, np.flatnonzero(chosen), key
        self.start = self.end = 0

    def __len__(self):
        return len(self.rows)

    def read(self, start, end):
        """The names of the records from ``start`` to ``end``, the only ones that ``between`` can hand out."""
        self.start, self.end = max(0, min(start, len(self))), max(0, min(end, len(self)))
        return [self.order.name(self.part, row) for row in self.rows[self.start:self.end]]

    def between(self, few, make, over):
        """``few``: ``(place, row)`` in the order of the list. None where a row would follow that was not read."""
        at = 0
        for place, item in chain(few, ((None, None),)):
            until = len(self) if place is None else bisect_left(range(len(self)), place, key=lambda n: self.key(self.rows[n]))
            at += over(until - at)
            for number in range(at, until):
                if not self.start <= number < self.end:
                    yield None
                    return
                yield make(self.rows[number])
            at = until
            if place is not None:
                yield item


def entries(project, state, request, *, photos=None, catalog=None, only_line=False, only_inspection=False, lines=_every, deadline=None, model_stops=None, model_warnings=None,
            held="each", focus=None, left_out=None, passed_over=None, remaining=None, apart=(), enough=None, cut=None,
            bulk=True, pass_many=None, window=0):
    """Everything that waits. The line records come first, those ``lines`` picks (``_line_items``). None: none of them.

    ``held``: of the model's passes that are held now (``held_now``, there can be as many as the project has) ``each`` one, last
    of the inspected photos; ``grouped``: one row for each inspection, which ``stands`` for so many photos; None: none of them;
    or the one item that is asked for. ``grouped`` is said of the ordinary re-checks as well (``waiting_records.open_groups``).
    ``focus``: an item that gets a row of its own all the same, and so do ``apart`` and the ones somebody claimed. ``left_out``: a dictionary that
    takes the inspections that cannot be read, with the number of photos that would have been looked at in each. ``passed_over``: asked of
    each of the model's passes and of the ordinary re-checks that has its place in the list, by its item: True when it lies before the page,
    so that no row is made of it.

    All that the list says of inspected photos is read from the ledger at one moment (``held`` ``grouped`` counts the many of an inspection after
    it). ``enough``: no more than so many of the ordinary re-checks and of the model's passes are read then. A list that would go on
    behind them ends, and says so in the set ``cut``: its caller asks for more, in another moment, and forgets this answer.

    ``bulk``: False when the caller wants none of the ordinary re-checks and passes that nobody claimed; they are not read then.
    A list with many of them in front of its page takes their places from ``waiting_order``: ``pass_many(number)`` says how many of
    that many rows lie before the page, and ``window`` how many behind its first one are read."""
    left_out = {} if left_out is None else left_out
    actor = identity(request)
    signed_in = getattr(request.state, "team_actor", None) is not None
    observed_at = review_claims.utc_now()
    role = access.role(state, getattr(request.state,"team_actor",None))
    percent = review_claims.percent(state)
    @cache
    def somebody_else():   # asked only where a row needs it
        shared_cards.not_kept()   # an account is changed without a file of the project
        return access.others_may(request, state, actor, "inspect")
    def row(kind, identifier, **fields):
        return dict(id=f"{kind}/{identifier}",kind=kind,**fields)
    def second(kind, identifier, first, value, revision, at=None, **fields):
        # With the check on every person's decision waits for a second person (review_claims.percent).
        if not percent:
            return
        shared_cards.personal()
        if not review_claims.may_confirm(first, actor):
            return
        key = review_claims.second_key(kind, identifier, revision, percent)
        if key is None:
            return
        item = row("second",key,firstReviewer=first,decision=value,source=kind,**fields)
        if not review_claims.answered(state.get("reviewResults", {}).get(item["id"]), kind):
            yield item
    run_names, specs = {}, {}
    mine = {}   # the photos that somebody passed and that the person asking can end, or has to see to: with the reason of the hold
    models = held_now.Held()
    ending = who_can_end.Ending(project, state, request)
    alone = {item.removeprefix("inspection/") for item in (*state.get("reviewClaims", {}), *apart, focus or "") if item.startswith("inspection/")}

    @cache
    def root_of(run):
        return inspection.home(project) / run

    @cache
    def files_of(run):
        # At a deep offset, one directory read replaces a path lookup per skipped record.
        try:
            with os.scandir(root_of(run)) as entries:
                return {entry.name for entry in entries if entry.name.isdecimal() and held_now.photo_there(entry)}
        except OSError:
            return None   # a folder may allow looking up a name but not listing it

    def present(run, pid, *, many=False):
        if (deep or many) and (files := files_of(run)) is not None:
            return pid in files
        return held_now.photo_there(root_of(run) / pid)

    deep = False

    def spec_of(run):
        """What an inspection was started with: None where it has no file any more, whose photos are shown all the same, and
        False where the file is there and cannot be read now. Such an inspection is named (``inspection_unreadable``) and
        its photos are left out, since none can be opened; the list goes on with every other one."""
        if run not in specs:
            root = root_of(run)
            specs[run] = None
            try:
                if not root.is_symlink() and (closed := unstarted.does_not_open(root)):
                    raise closed
                if store.run_file(root) and not (root.is_symlink() or os.path.islink(root / "run.sqlite")):
                    specs[run] = _spec(root)
            except unstarted.UNREADABLE as exc:
                if unstarted.passing(exc):
                    raise
                leave_out(run, exc)
        return specs[run]

    def leave_out(run, exc):
        unstarted.inspection_unreadable(project, run, exc)
        specs[run] = False
        left_out.setdefault(run, 0)

    passes, more = [], None if enough is None else enough + 1   # the model's passes that ``inspections`` found; one more tells that there are more

    def recheck(run, photo, rank, basis, **fields):
        """``(place, row)`` of a re-check about which there is nothing more to say than that it waits. Its name is read when it is shown."""
        spec = spec_of(run) or {}
        if run not in run_names:
            run_names[run] = (spec.get("displayName") or display_names.run_name(spec)) if spec else None
        score = _score(rank)
        return _place(score, run, photo), row("inspection", f"{run}-{photo}", run=run, runDisplayName=run_names[run], photoId=str(photo),
                                              photoName=None, defectScore=score, **fields,
                                              **({"trial": True} if basis == waiting_records.TRIAL or spec.get("trial") else {}))

    def ordinary(rows, unavailable):
        """The ordinary re-checks in the order of the list. The last one is None where more of them were there than were read."""
        coming[:] = [f"{run}-{photo}" for _, run, photo, _ in rows]
        places.update((did, place) for place, did in enumerate(coming))
        for rank, run, photo, basis in rows[:enough]:
            if run in unavailable:
                continue
            if spec_of(run) is False:
                left_out[run] += 1
            elif present(run, str(photo)):
                yield recheck(run, photo, rank, basis)
        if enough is not None and len(rows) > enough:
            rank, run, photo, _ = rows[enough]
            yield _place(_score(rank), run, photo), None

    def grouped(db, whole, runs):
        """Only the ledger and directory here. An inspection may be opened only after detaching the ledger."""
        for run, top, numbers in runs:
            if (folder := held_now.photos_there(project, run, top)) is None:
                continue
            there = (folder.last, folder.gone) if folder.gone or top > folder.last else ()
            for rank, photo, basis, number in waiting_records.open_groups(db, whole, run, numbers, *there):
                yield run, photo, rank, basis, number

    def representatives(groups, unavailable):
        found = []
        for run, photo, rank, basis, number in groups:
            if run in unavailable:
                continue
            if spec_of(run) is False:
                left_out[run] += number
                continue
            found.append(recheck(run, photo, rank, basis, **({"stands": number} if number > 1 else {})))
        return sorted(found, key=lambda entry: entry[0])

    names, places, coming = {}, {}, []   # ``coming``: the ordinary re-checks that were read, in their order

    def named(db, item):
        """This ordinary re-check with the name of its photo, which is read for some that follow it as well."""
        did = item["id"].removeprefix("inspection/")
        if did not in names:
            place = places.get(did, 0)
            some = coming[place:place + NAMES] or [did]
            names.update(_photo_names(db, some))
        return dict(item, photoName=names.get(did))

    def there(did):
        return present(*_run_photo(did), many=True)

    @contextmanager
    def once_more():
        """The ledger for one reading of a moment."""
        with _ledger(project) as db:
            if db is not None:
                db.execute("begin")
            yield db

    heads = None      # the line records at the moment of which the inspected photos are told
    many = {}         # part of ``waiting_order`` -> ``_Many``, where the list goes by it

    def ordered(db):
        """The order of what waits, where the ledger has too many rows to walk through, and which of their photos are there. Asked
        before the moment of the answer: folders are listed and inspections opened while nothing is held."""
        if deadline is None or not bulk or held != "grouped" and (held != "each" or enough is None):
            return None
        from .operation_trends import begin_complete
        begin_complete(db, project, deadline)
        db.rollback()
        if waiting_order.few(db) or held == "each" and enough <= waiting_order.FEW and not release_gate.automatic_pass():
            return None
        try:
            order = waiting_order.ready(db, store.v2_dir(project) / decision_records.FILE, deadline)
        except TimeoutError:
            raise ApiV2Error(503, "records_preparing", held_now.PREPARING) from None
        if order is None:
            return None
        closed = inspection.deleted_run_ids(state)
        if held == "each":
            closed = closed.union(routes.unlinked_inspections(request, project))
        return order, folders_of(order, closed, {}), closed

    def folders_of(order, closed, known, *, opening=True):
        """``opening``: False while the ledger is held: no inspection is opened then, and one that was not yet is asked when its photo
        is shown."""
        found = {}
        for run, top in order.tops.items():
            if run in closed:
                continue
            folder = known.get(run)
            if folder is None or folder.asked < top:
                if held == "each" and (spec_of(run) if opening else specs.get(run)) is False:
                    continue
                # Where the folder cannot be listed each photo is looked for when it is shown.
                folder = held_now.photos_there(project, run, top) or held_now._Folder((), top, top, frozenset())
            found[run] = folder
        return found

    def moment(db, order):
        """Everything the answer says of the ledger, in one transaction. False: let go of it and begin again."""
        nonlocal models, deep, heads
        mark = at_rest.store_mark(store.v2_dir(project) / decision_records.FILE)   # before anything is read of it
        asked = None
        many.clear()
        for found in (passes, *(() if model_stops is None else (model_stops,)), *(() if model_warnings is None else (model_warnings,))):
            found.clear()
        whole = set(review_claims.answered_photos(state))
        # A lazy stream. It reads nothing until the snapshot and its exclusions are fixed.
        runs = waiting_records.open_runs(db, whole) if held == "grouped" else ()
        if deadline is None:
            db.execute("begin")
        else:
            from .operation_trends import begin_complete
            begin_complete(db, project, deadline)
        began = time.monotonic()

        def late():
            return deadline is not None and time.monotonic() - began > HOLD_SECONDS

        if order is not None:
            order, folders, closed = order
            if (latest := waiting_order.now(db, store.v2_dir(project) / decision_records.FILE, order)) is None:
                return False
            if latest is not order:
                order, folders = latest, folders_of(latest, closed, folders, opening=False)
        if lines is not None and not only_inspection and (role == "admin" or role in access.ALLOWED[KINDS["line"]]):
            heads = _line_read(db, state, actor, observed_at, lines)
        models = held_now.read(project, state, ledger=db)
        # Only its author takes a reject back whose inspection is gone: the manager is told of it when the author cannot any
        # more (``who_can_end``). Of every other hold the manager is told as well.
        left_behind.clear()
        left_behind.update({did: ending.gone_reject(db, did, hold.people) for did, hold in models.persons.items()
                            if hold.reason == verdicts.DELETED_REJECT})
        if models.persons:   # which of these passes are asked of somebody depends on who asks
            shared_cards.personal()
            shared_cards.not_kept()   # what a manager is told of them depends on the accounts and on the page
        own_rejects.clear()
        own_rejects.update({did: hold for did, hold in models.persons.items() if actor in hold.people or left_behind.get(did)
                            or role in ("admin", "manager") and hold.reason != verdicts.DELETED_REJECT})
        unread.clear()
        unread.update(_unread_passes(db, models, state))
        apart_from = {identifier for identifier, in db.execute("select id from mes.trend_lookup where dirty=1")} if order is not None else set()

        def rows_of(part, without):
            return order.there(folders)[part] & ~waiting_order.among(order.parts[part].code, order.codes({*apart_from, *without}))

        if model_stops is not None and (role == "admin" or role in access.ALLOWED["inspect"]):
            def count_rows(bases):
                chosen = rows_of(waiting_order.PASSES, models.rejected) & order.of_bases(waiting_order.PASSES, bases)
                numbers = np.bincount(order.parts[waiting_order.PASSES].basis[chosen], minlength=1)
                return {order.bases.all[basis]: int(numbers[basis]) for basis in np.flatnonzero(numbers)}
            model_stops.extend(held_now.model_stops(models, db, state, there, count_rows if order is not None else None))
            if model_warnings is not None:
                asked = held_now.judged_files(models, db, there)
        # An answer kept about a photo names it among the candidates (``photo_candidates``): it is not looked up a second time.
        whole.update(own_rejects)
        if held == "grouped" or order is not None or not bulk:
            whole.update(alone)
        if late():
            return False
        indexed = _inspection_snapshot(db, state, own_rejects=own_rejects, whole=whole)
        _unread_photos(db, project)
        if late():
            return False
        groups, rechecks = [], []
        if order is not None:
            chosen = {waiting_order.OPEN: rows_of(waiting_order.OPEN, whole),
                      waiting_order.PASSES: rows_of(waiting_order.PASSES, alone) & held_now.in_order(models, order)}
        if indexed and order is not None and held == "grouped":
            for row, number in order.by_run(waiting_order.OPEN, chosen[waiting_order.OPEN], bases=True):
                run, photo = order.photo(waiting_order.OPEN, row)
                groups.append((run, photo, float(order.parts[waiting_order.OPEN].first[row]), order.basis(waiting_order.OPEN, row), number))
        elif indexed and order is None and bulk:
            if held == "grouped":
                groups = list(grouped(db, whole, runs))
            else:
                rechecks = waiting_records.open_rows(db, whole, more)
        if held == "each" and (order is not None or not bulk):
            passes.extend(held_now.waiting_models(project, models, only=sorted(alone), ledger=db))
        elif held == "each":
            passes.extend((did, reason, 1) for did, reason in held_now.waiting_rows(models, db, more))
        elif held == "grouped":
            passes.extend(held_now.waiting_models(project, models, only=sorted(alone), ledger=db))
            counted = None if order is None else {
                order.photo(waiting_order.PASSES, row)[0]: (order.name(waiting_order.PASSES, row), number)
                for row, number in order.by_run(waiting_order.PASSES, chosen[waiting_order.PASSES])}
            passes.extend(held_now.waiting_models(project, models, grouped=True, without=alone, ledger=db, counted=counted))
        elif held is not None:
            passes.extend(held_now.waiting_models(project, models, only=[held.removeprefix("inspection/")], ledger=db))
        # Cursor into each ordered stream. Even if every earlier candidate is visible,
        # the records before these positions cannot reach the page. Missing photos,
        # claims and exclusions only move its start further back.
        skip = remaining() if remaining is not None else 0
        deep = skip >= 16 and order is None
        before = db.execute("select count(*) from review_items").fetchone()[0] if skip else 0
        if order is not None and held == "each":
            singles = dict((did, reason) for did, reason, _ in passes)
            singles.update((did, reason) for did, reason in held_now.apart_rows(models, db) if did not in alone)
            times = held_now._times(db, list(singles))
            passes[:] = sorted((((times.get(did) or waiting_order.NO_TIME, did), (did, reason, 1)) for did, reason in singles.items()),
                               key=lambda entry: entry[0])
            open_rows = many[waiting_order.OPEN] = _Many(order, waiting_order.OPEN, chosen[waiting_order.OPEN], lambda row: open_place(order, row))
            pass_rows = many[waiting_order.PASSES] = _Many(order, waiting_order.PASSES, chosen[waiting_order.PASSES],
                                                           lambda row: order.key(waiting_order.PASSES, row))
            behind = skip - len(open_rows)
            ids = open_rows.read(skip - before, skip + window)
            pass_ids = pass_rows.read(behind - before - len(own_rejects) - len(passes), behind + window)
            why_held.update((did, reason) for did, reason, _ in held_now.waiting_models(project, models, only=pass_ids, ledger=db))
            ids += [*pass_ids, *singles]
            _keep_names(db, ids)
            coming[:] = []
        else:
            ordinary_start = max(0, skip - before)
            pass_start = max(0, ordinary_start - len(rechecks) - len(own_rejects))
            ids = [f"{run}-{photo}" for run, photo, *_ in groups]
            ids.extend(f"{run}-{photo}" for _, run, photo, _ in rechecks[ordinary_start:])
            pass_ids = [did for did, *_ in passes[pass_start:]]
            ids.extend(pass_ids)
            _keep_names(db, ids)
        db.commit()  # the ledger cannot be detached inside a transaction
        db.execute("DETACH DATABASE mes")
        if asked and any(asked) and held_now.files_unconfirmed(models, state, asked, mark, there, once_more):
            model_warnings[project["id"]] = model_binding.UNCONFIRMED
        if many:
            names.update(_photo_names(db, ids))
        elif pass_ids:
            names.update(_photo_names(db, pass_ids))
        return groups, rechecks, indexed

    def open_place(order, row):
        rank = float(order.parts[waiting_order.OPEN].first[row])
        return _place(_score(rank), *order.photo(waiting_order.OPEN, row))

    why_held = {}     # the reasons of the model's passes that ``many`` hands out
    left_behind, own_rejects, unread = {}, {}, {}

    def inspections():
        """First None, once the moment of the answer is read; then the photos."""
        with _ledger(project) as db:
            if db is None:
                return
            for again in range(MOMENTS):
                if record_wait.gone():
                    raise shared_cards.Gone
                order = ordered(db)
                designated = project.get("models_dir") and state.get("activeModelId")
                if release_gate.automatic_pass() and model_stops is not None and designated and waiting_records.ready(db) and db.execute(
                        f"select 1 from mes.trend_waiting where kind={waiting_records.PASSED} limit 1").fetchone():
                    # The first question reads every file of the model. Asked again below, it only looks whether one changed. While
                    # this release holds every pass they are asked about after the ledger was let go of.
                    model_binding.fingerprint(project, designated)
                if again == 0 and deadline is not None:
                    _read_ahead(db, state, {*review_claims.answered_photos(state), *(alone if held == "grouped" or order or not bulk else ())}, deadline)
                if found := moment(db, order):
                    break
                db.rollback()
                if time.monotonic() > deadline or again == MOMENTS - 1:
                    raise page_not_in_time()
            groups, rechecks, indexed = found
            yield   # the ledger is let go of, and nothing was counted as passed over yet
            unavailable = inspection.deleted_run_ids(state).union(routes.unlinked_inspections(request, project))
            left_out.update(unread)
            # Earlier ledger rows only recorded scores while automatic pass was held.
            # Recover their ranking from the original result and frozen run policy.
            db.execute("CREATE TEMP TABLE legacy_ranks(id TEXT PRIMARY KEY, run TEXT, pid INTEGER, score REAL)")
            legacy = db.execute("""SELECT id FROM review_items
                                   WHERE source IN ('run','watch') AND pid IS NULL ORDER BY id""")
            for run_id, members in groupby((record[0] for record in legacy), key=lambda did: _run_photo(did)[0]):
                if run_id in unavailable or not (spec := spec_of(run_id)):
                    continue
                path = inspection.home(project) / run_id / "run.sqlite"
                try:
                    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as old:
                        for did in members:
                            pid = int(did.rsplit("-", 1)[1])
                            saved = old.execute("SELECT result FROM photos WHERE id=?", (pid,)).fetchone()
                            score = inspection.defect_score(stored_values.photo(json.loads(saved[0])), spec) if saved and saved[0] else None
                            db.execute("INSERT INTO legacy_ranks VALUES(?,?,?,?)", (did, run_id, pid, score))
                except sqlite3.DatabaseError as exc:
                    if unstarted.passing(exc):
                        raise
                    leave_out(run_id, exc)
            records = db.execute("""SELECT d.id, summary, latest,
                       CASE WHEN d.audit THEN NULL WHEN l.id IS NULL THEN d.score ELSE l.score END AS rank_score,
                       d.whole, d.damaged, coalesce(l.run,d.run), coalesce(l.pid,d.pid)
                FROM review_items d LEFT JOIN legacy_ranks l ON d.id=l.id
                ORDER BY rank_score DESC NULLS FIRST, coalesce(l.run,d.run), coalesce(l.pid,d.pid), d.id""")
            told = (((_place(record[3], *record[-2:])), record) for record in records)
            if many:
                order = many[waiting_order.OPEN].order

                def shown_row(row):
                    run, photo = order.photo(waiting_order.OPEN, row)
                    if spec_of(run) is False or not present(run, str(photo)):
                        return ()
                    return recheck(run, photo, float(order.parts[waiting_order.OPEN].first[row]), order.basis(waiting_order.OPEN, row))[1]
                merged = many[waiting_order.OPEN].between(told, shown_row, pass_many)
            else:
                waiting = () if not indexed else representatives(groups, unavailable) if held == "grouped" else ordinary(rechecks, unavailable)
                merged = (record for _, record in heapq.merge(told, waiting, key=lambda entry: entry[0]))
            for record in merged:
                if record is None:
                    cut.add("rechecks")   # what stands behind the ones that were read is not known: nothing may follow
                    return
                if record == ():
                    continue   # its file went away since
                if isinstance(record, dict):
                    if passed_over is None or not passed_over(record["id"]):
                        yield named(db, record)
                    continue
                did, summary, latest, score, whole, damaged, *_ = record
                said, entry = _parsed(summary), _parsed(latest)
                damaged = damaged or said is None or bool(latest) and entry is None
                d = dict(zip(_QUEUE_FIELDS, said or ()))
                d["verdict"] = stored_values.verdict(d.get("verdict"))
                d["overrideHistory"] = [entry] if latest else []
                run, pid = _run_photo(did)
                if run in unavailable:
                    continue
                if not (damaged or d["verdict"] == "재검" or d["overrideHistory"] or whole):
                    continue
                if (spec := spec_of(run)) is False:
                    left_out[run] += 1
                    continue
                if not present(run, pid):
                    continue
                spec = spec or {}
                if run not in run_names:
                    run_names[run] = (spec.get("displayName") or display_names.run_name(spec)) if spec else None
                fields = dict(run=run, runDisplayName=run_names[run], photoId=pid, photoName=_text(d.get("name")),
                              defectScore=score)
                # A row that SQLite reads and nobody else does is no whole record: the next comparison sets it aside.
                record = decision_records.record_recovery.readable(whole)
                if damaged and not (record and decision_records.unmatched(record, state)):   # as ``pass_stops`` names it
                    yield row("inspection", did, **fields, reason=stored_values.UNREADABLE, reasonText=stored_values.MESSAGE,
                              **({"trial": True} if d.get("trial") is True else {}))
                    continue
                if d.get("trial") or spec.get("trial"):
                    fields["trial"] = True
                if spec.get("mode") == "sorting" and not d.get("sorting"):
                    decision_records.sorting_result(d)
                if record is None:
                    whole = None
                    record = dict(d, runId=run, rowId=int(pid), **{decision_records.history_entries.LAST_ONLY: True})
                if did in own_rejects and d["verdict"] != "재검" and (
                        own_rejects[did].reason == verdicts.DELETED_REJECT or not decision_records.awaits_second(record, state)):
                    mine[run, pid] = did, fields, own_rejects[did].reason, left_behind.get(did)
                if decision_records.unmatched(record, state):
                    # Nobody's second word can end this pass: it waits for a decision of its own, by anybody who may
                    # decide the photo (its first person too), and the reason says why.
                    code = decision_records.record_recovery.UNMATCHED
                    text = SAMPLE_UNREADABLE if decision_records.sample_unreadable(record) else reason_message(code)
                    yield row("inspection", did, **fields, reason=code, reasonText=text)
                    continue
                if whole and not percent and d["verdict"] != "재검":
                    # A second person's answer holds this pass (``held_by_answer``): it waits for them, or for one more good.
                    # Not of somebody whose good counts toward that already, unless nobody else can give one.
                    shared_cards.personal()
                    reason, read = decision_records.held_by_answer(record, state), dict(record, decisionId=did)
                    if reason and (actor not in (said := who_can_end.said(read, state, reason)) or ending.nobody_else(said)):
                        yield row("inspection", did, **fields, reason=reason,
                                  reasonText=ending.explained(reason_message(reason, judged=record), said))
                    continue
                if d["verdict"] != "재검" and whole:
                    # J5: a settled pass that fewer than two people stand behind waits for a person's own decision;
                    # not of one whose good already stands on it, unless nobody else can give one.
                    shared_cards.personal()
                    if decision_records.settled_check(record, state) in review_claims.UNCONFIRMED:
                        said = decision_records.settled_goods(record, state)
                        if actor not in said:
                            yield row("inspection", did, **fields)
                        elif ending.nobody_else(said):
                            yield row("inspection", did, **fields, reason=pass_stops.SECOND_PERSON,
                                      reasonText=ending.explained(reason_message(pass_stops.SECOND_PERSON), said))
                    if decision_records.settled_check(record, state) is not None:
                        continue
                if d["verdict"] == "재검":
                    reasons = stored_values.reason_codes(d["reasons"])
                    sent = {"changed_evidence", "drift_recheck"}
                    # One that waits because an earlier decision does is an ordinary re-check in every list: a kind of its own
                    # would tell the possible second person that somebody was first (R308). Whoever may know reads why.
                    waiting = SOURCE_WAITING in reasons
                    blocked = bool(sent & set(reasons)) and not waiting
                    # What sent the photo back, in the words of its inspection. ``changed_evidence`` alone says no more.
                    why = next((code for code in reasons if code not in sent), None) if blocked or waiting else None
                    disagrees = entry if blocked and disagreement(entry) else None
                    if disagrees and why is None:
                        why = verdicts.DISPUTED   # an earlier version kept no reason with it
                    if why:
                        fields.update(reason=why, reasonText=reason_message(why))
                    if why == verdicts.DISPUTED:
                        fields["disputed"] = True
                        shared_cards.personal()
                        if disagrees and signed_in and disagrees.get("actor") == actor:
                            # Somebody else's word is asked for. Where nobody else can give it, the photo stays with its author.
                            fields.update({RAISED: True} if somebody_else() else dict(nobodyElse=True, reasonText=NOBODY_ELSE))
                    yield row("blocked" if blocked else "inspection", did, **fields)
                else:
                    if not d["overrideHistory"]:
                        continue
                    event = decision_records.checked_entry(d["overrideHistory"])
                    # Undo may return a photo to an automatic category, not to human review, or bring an
                    # earlier person's decision back. Only the affirmative human revision that stands can be
                    # checked by a colleague.
                    if not isinstance(event, dict) or event.get("event") != "decision" or event.get("closureReason"):
                        continue
                    value, revision = event.get("decision"), event.get("revision")
                    if (not isinstance(value, str) or not value.strip() or value != d.get("humanVerdict")
                            or type(revision) is not int or revision < 1):
                        continue
                    if d.get("sorting"):
                        fields["sorting"] = True
                    yield from second("inspection", did, event.get("actor"), value, revision, at=event.get("at"), **fields)
    def model_passes():
        if many:
            rows = many[waiting_order.PASSES]
            found = rows.between(passes, lambda row: ((did := rows.order.name(waiting_order.PASSES, row)), why_held[did], 1), pass_many)
        else:
            found = iter(passes[:enough] if held == "each" and bulk else passes)
        unavailable = inspection.deleted_run_ids(state).union(routes.unlinked_inspections(request, project))
        while part := list(islice(found, 1 if many else NAMES)):   # ``pass_many`` counts what was taken before
            for record in part:
                if record is None:
                    cut.add("passes")
                    return
                did, reason, number = record
                run, pid = _run_photo(did)
                if run in unavailable:
                    continue
                if (spec := spec_of(run)) is False:
                    left_out[run] += number
                    continue
                if number == 1 and not present(run, pid):   # one row for many: the others stand
                    continue
                if passed_over is not None and passed_over("inspection/" + did):
                    continue
                spec = spec or {}
                if run not in run_names:
                    run_names[run] = (spec.get("displayName") or display_names.run_name(spec)) if spec else None
                yield row("inspection", did, run=run, runDisplayName=run_names[run], photoId=pid, photoName=_text(names.get(did)),
                          defectScore=None, reason=reason, reasonText=pass_stops.shown(reason)["message"],
                          **({"earlierPass": True} if models.release else {}),
                          **({"stands": number} if number > 1 else {}))
    def pending():
        # The photos are asked first, and with them the line records: both are of one moment. Between two moments a photo can be
        # decided and a line record come in, and the list would show neither.
        records = None if only_line else inspections()
        if records is not None:
            next(records, None)
        front = []
        if (lines is not None and not only_inspection
                and (role == "admin" or role in access.ALLOWED[KINDS["line"]])):
            front = list(_line_items(project, state, actor, observed_at, lines, deadline, heads))
        if only_line:
            yield from front
            return
        with closing(records):
            yield from front
            for item in records:
                mine.pop((item.get("run"), item.get("photoId")), None)   # it is asked of them already, as its second person
                yield item
        if cut:
            return
        for did, fields, reason, unended in mine.values():
            yield row("inspection", did, **fields, reason=reason, reasonText=unended or reason_message(reason) if reason == verdicts.DELETED_REJECT
                      else pass_stops.shown(reason)["message"])
        if held is not None:
            yield from model_passes()
            if enough is not None and not many and len(passes) > enough:
                cut.add("passes")
                return
        if only_inspection:
            return
        corrections = label_requests.by_photo(state)
        for pid,p in (state["photos"].items() if photos is None else photos):
            # Keep unreadable originals available for correction, not as impossible assignments.
            if p.get("inputIssue"):
                continue
            fields = dict(photoId=pid, photoName=p.get("file"))
            if review_claims.needs_label(p, project["task"]):
                rejection = label_quality.active_rejection(state, pid, p)
                yield row("photo", pid, **fields, **({"rejection": rejection} if rejection else {}))
            else:
                yield from second("photo",pid,p.get("reviewedBy"),p.get("label") or "confirmed",p.get("revision",0), **fields,
                                  **({"imported": True} if label_quality.imported_label(p) else {}))
            for item in label_requests.queue_items(corrections.get(pid, ()), p, actor):
                yield dict(item, **fields)
            for item_id, question in review_claims.expert_requests(state, pid).items():
                yield dict(id=item_id, kind="expert", **fields, **question)
        # The GET already has the photo catalogue open. Projects without a pre-label
        # batch table have no proposals and need no schema writes to show their queue.
        if catalog is not None and not catalog.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='prelabel_batches'").fetchone():
            return
        with (nullcontext(catalog) if catalog is not None else prelabel.connection(project)) as db:
            for pid, name in db.execute("""select distinct b.photo, json_extract(p.body, '$.file')
                                           from prelabel_batches b join photos p on p.id=b.photo
                                           where json_extract(p.body,'$.inputIssue') is null"""):
                batches = prelabel.batches_for(db,pid)
                if batches and not batches[0].get("confirmedAt"):
                    yield row("proposal", pid, photoId=pid, photoName=name, jobId=batches[0]["jobId"])
    for item in pending():
        category = KINDS[item.get("source",item["kind"])]
        if role == "admin" or role in access.ALLOWED[category]:
            yield {**item, **review_claims.claim_fields(
                review_claims.active_claim(state, item["id"], observed_at))}


def count_key(row):
    """Line records whose photo was not kept are counted under their own name, never among the photos."""
    return LINE_WITHOUT_PHOTO if row["kind"] == "line" and row.get("photoAvailable") is False else row["kind"]


def _overview(rows, user, focus=None):
    """Only the item a person opens and the totals shown on Today, in a single pass."""
    groups = {}
    focused = {}
    runs = {}
    reasons = {}
    counts = Counter()
    for row in rows:
        # Keep photo and inspection second checks in their own sections, and trials separate.
        kind = row["kind"]
        key = (kind, row.get("source"), bool(row.get("trial")), row.get("photoAvailable") is False,
               bool(row.get("confirmsReject")), bool(row.get("disputed")), bool(row.get("earlierPass")))
        number = row.pop("stands", 1)   # one row for so many photos of its inspection (``entries``)
        counts[count_key(row)] += number
        if key not in groups:
            groups[key] = dict(row, group=dict(total=0, mine=0, rejected=0))
            runs[key] = Counter()
        group = groups[key]["group"]
        if row["id"] == focus:
            focused[key] = dict(row, group=group)
        group["total"] += number
        runs[key][row.get("run")] += number
        if kind == "blocked":
            reasons.setdefault(key, set()).add(row.get("reason"))
        # Resume the first item already claimed. Otherwise open the first rejected label,
        # then the first available entry. Preserve the server's ranking within each tier.
        if row.get("rejection"):
            group["rejected"] += 1
            if group["rejected"] == 1:
                group["firstRejection"] = row["rejection"]
                if not group["mine"]:
                    groups[key] = dict(row, group=group)
        if row["claimedBy"] == user:
            group["mine"] += 1
            if group["mine"] == 1:
                groups[key] = dict(row, group=group)
    # Focus is applied only to visible entries, after checking role and effective claim.
    groups.update(focused)
    for key, first in groups.items():
        if key in reasons:
            first["group"]["sameReason"] = len(reasons[key]) == 1
        if None not in runs[key]:
            first["group"]["runCount"] = runs[key][first["run"]]
    return list(groups.values()), dict(counts)


@router.get("", response_model=ReviewQueueView, response_model_exclude_unset=True,
            openapi_extra=policy("read"))
def review_queue(project_id:str, request:Request, limit: Limit = 100, offset: Offset = 0,
                 includeClaimed: bool = False, claimedOnly: bool = False,
                 summary: bool = False, kind: ReviewKind | None = None, focus: str | None = None,
                 source: Literal["inspection", "photo"] | None = None,
                 rejects: bool | None = None, without: Annotated[list[str], Query(max_length=20)] = [],
                 includeOtherProjects: bool = False) -> dict:
    """``rejects``: only the second checks of a reject, or none of them (Today lists the two apart, and the page behind a
    number counts what the number counts). ``without``: items the person has just answered, whose answer is on its way."""
    project = routes._project(request)
    if includeOtherProjects:
        # Today shows personal, unfiltered groups only. Never carry a manager's
        # access to other people's claims into another project.
        if (not summary or includeClaimed or claimedOnly or kind or source or focus is not None or rejects is not None or without
                or offset or limit != 100):
            raise ApiV2Error(422, "invalid_request", "오늘의 확인 목록은 개인별 전체 요약으로만 조회할 수 있습니다.")
        return shared_cards.one_answer(request, ("today", project["id"]), WAIT_SECONDS, lambda: _today(project, request),
                                       shared_cards.today_walk, render=lambda value: ReviewQueueView.model_validate(
                                           value).model_dump_json(by_alias=True, exclude_unset=True))
    return _read_queue(project, request, limit=limit, offset=offset, includeClaimed=includeClaimed,
                       claimedOnly=claimedOnly, summary=summary, kind=kind, focus=focus, source=source, rejects=rejects,
                       without=frozenset(without))


COMPUTE_SECONDS, WAIT_SECONDS = 3., 3.5   # 오늘 waits so long for ledgers that are prepared, and for another page (``home_summary``)
_silent = {}   # project store -> the state of its catalogue in which nothing waited for anybody (``_says_nothing``)


def _says_nothing(project, state, role, groups):
    """Nothing of this project waits, whoever asks and until its catalogue changes: it has no decision ledger, nobody holds a claim,
    no second person is asked, and the list of an administrator, who sees every kind of work, is empty."""
    return (not groups and role == "admin" and not _has_ledger(project) and not review_claims.percent(state)
            and not any(state.get(key) for key in ("reviewClaims", "expertFlags")) and not label_requests.by_photo(state))


def _has_ledger(project):
    return os.path.lexists(store.v2_dir(project) / decision_records.FILE)


def today_card(request, project, deadline=None):
    """What waits in this project for whoever asks, computed now. None: they do not review here."""
    seen = unstarted.catalogue_state(project)
    if seen and _silent.get(str(store.v2_dir(project))) == seen and not _has_ledger(project):
        allowed = access.allowed_actions(access.role(unstarted.roles(project), getattr(request.state, "team_actor", None)))
        return dict(items=[], counts={}) if "review" in allowed else None
    return _read_queue(project, request, summary=True, today=True, seen=seen, deadline=deadline)


def _today(primary, request):
    """Keep the primary project's normal summary and add one item per other group. A page whose client left ends at the next
    project (``shared_cards.check``)."""
    from .operation_trends import FILL_SECONDS
    deadline = min(time.monotonic() + FILL_SECONDS, record_wait.began() + COMPUTE_SECONDS)
    page = shared_cards.Page(request, "today", COMPUTE_SECONDS, WAIT_SECONDS)
    unavailable, read_at = {}, {}

    def groups(project, deadline=deadline):
        if project is primary:
            shared_cards.not_kept()   # its manifest could not be read once more (``listed``)
        return today_card(request, project, deadline)

    def read(project):
        try:
            # A project whose inspections are being read again after an upgrade answers no queue either.
            carried.require_ready(project)
            found, _, at = page.figures(project, lambda again: groups(again) if again is project else groups(
                again, time.monotonic() + FILL_SECONDS))
            if at:
                read_at[project["id"]] = at
            return found
        except shared_cards.Gone:
            raise
        except shared_cards.NotInTime:
            code = "page_not_in_time"
        except ApiV2Error as exc:
            # The Today response names this project as unknown, even when
            # it is the primary one. A single-project list still propagates 503.
            code = exc.code if exc.code in ("review_origin_missing", carried.CHECK_RUNNING, "records_preparing",
                                             "page_not_in_time") else "unavailable"
        except (OSError, sqlite3.Error, ValueError, KeyError, TypeError) as exc:
            record_wait.remember(store.v2_dir(project), exc)
            code = "page_not_in_time" if record_wait.busy(exc) else "unavailable"
        # One damaged catalogue must not hide work in other projects. Do not
        # expose local paths, photo names or low-level errors in the response.
        if page.actor and not page.actor["administrator"]:
            settings = unstarted.roles(project)
            if not access.role(settings, page.actor):
                return None
            shared_cards.named(project, page.actor, settings)
        unavailable[project["id"]] = code
        return dict(items=[], counts={})

    result = read(listed(primary))
    if result is None:
        raise ApiV2Error(403, "forbidden", access.ACTION_DENIAL["review"])
    result = dict(result)   # the answer of the project is kept, and other pages take it
    others, left_out = {}, dict(result.get("leftOut") or {})
    warnings = dict(result.get("modelWarnings", {}))
    stops = list(result.get("modelStops", ()))
    for project in visible_projects(request):
        if project["id"] == primary["id"]:
            continue
        if project in getattr(request.state, "left_out", ()):
            unavailable[project["id"]] = "unavailable"
            continue
        other = read(project)
        if other is not None and project["id"] not in unavailable:
            others[project["id"]] = other["items"]
            stops.extend(other.get("modelStops", ()))
            warnings.update(other.get("modelWarnings", {}))
            left_out.update(other.get("leftOut") or {})
    if warnings:
        result["modelWarnings"] = warnings
    if stops:
        result["modelStops"] = stops
    return dict(result, otherProjects=others, unavailable=unavailable, **({"readAt": read_at} if read_at else {}),
                **({"leftOut": left_out} if left_out else {}))


def _read_queue(project, request, *, limit=100, offset=0, includeClaimed=False, claimedOnly=False,
                summary=False, kind=None, focus=None, source=None, today=False, rejects=None, without=frozenset(), seen=None, enough=None, deadline=None):
    from .operation_trends import FILL_SECONDS
    if deadline is None:
        deadline = time.monotonic() + FILL_SECONDS
    with photo_pages.connection(project) as db:
        state, _ = photo_pages.metadata(db)
        role = access.role(state, getattr(request.state, "team_actor", None))
        if today and "review" not in access.allowed_actions(role):
            return None
        if (includeClaimed or claimedOnly) and role not in ("admin", "manager"):
            raise ApiV2Error(403, "forbidden", "다른 사람이 맡은 항목은 담당자만 조회할 수 있습니다.")

        def photos():
            with closing(db.execute("select id,body from photos order by rowid")) as cursor:
                for pid, body in cursor:
                    yield pid, json.loads(body)

        blind = blind_second_check(state)
        if review_claims.checking(state):
            shared_cards.personal()   # who holds a second check is told less
        reader = access.blind_reader(project, state, getattr(request.state, "team_actor", None))
        ordinary = blind_role(state, role)   # a person's own work: which photos somebody passed before them is not told

        def public_item(item):
            if ordinary and waits_unseen(item):
                return as_recheck(item)
            if reader and item.get("reason") == SOURCE_WAITING:
                item = {key: value for key, value in item.items() if key not in ("reason", "reasonText")}
            if confirms_reject(item):
                item["confirmsReject"] = True   # that it is a reject everybody sees
            # Only the submitted agreement reveals the first label. Inspection
            # checks do need the verdict, and the internal review record retains it.
            if (item["kind"] == "second" and item.get("source") == "photo"
                    and project["task"] in label_quality.SUPPORTED):
                item.pop("decision", None)
            elif item["kind"] == "second" and item.get("source") == "inspection" and blind and not item.get("sorting"):
                # The second person decides before the first person's opinion is displayed to them.
                item.pop("decision", None)
                item["blind"] = True
                if reader:
                    # Whoever may decide second, a manager while they hold a check: neither the name nor the time.
                    item.pop("firstReviewer", None)
                    item.pop("at", None)
            return item

        user = identity(request)

        def wanted(item):
            if item.get(RAISED) and item["claimedBy"] != user and not (includeClaimed or claimedOnly):
                return False   # they have said their word: somebody else's is asked for
            if item["id"] in without or rejects is not None and rejects != bool(item.get("confirmsReject")):
                return False
            return ((not kind or item["kind"] == kind) and (source is None or item.get("source") == source)
                    and (item["claimedBy"] is not None if claimedOnly else includeClaimed or item["claimedBy"] in (None, user)))

        skip, line_groups, line_counts, left_out = offset, {}, {}, {}
        stops, warnings = [], {}

        def notices():
            return {**({"modelStops": stops} if stops else {}), **({"modelWarnings": warnings} if warnings else {})}

        def page(heads, unreadable):
            nonlocal skip
            heads = [head for head in heads if wanted(head)]
            skip = max(0, offset - len(heads))   # of the items behind the line records
            return heads[offset:offset + limit]

        def groups_of(heads, unreadable):
            nonlocal line_counts
            if unreadable is None:   # each that can stand for a group, whatever the photos say
                heads, some = [head for head in heads if wanted(head)], UNREADABLE_IN_FRONT + 2
                kinds = [[head for head in heads if (head["photoAvailable"] and not head["broken"]) == shown] for shown in (True, False)]
                return list({head["id"]: head for head in (
                    *kinds[0][:some], *kinds[1][:some], *(head for head in heads if head["claimedBy"] == user or head["id"] == focus))}.values())
            heads = sorted((dict(head, photoAvailable=head["photoAvailable"] and not head["broken"]) for head in heads
                            if wanted(head)), key=_photo_first)
            for passed_over in range(UNREADABLE_IN_FRONT + 1):
                groups, line_counts = _overview(heads, user, focus)
                shown_photo = next((head for head in groups if head["photoAvailable"]), None)
                if shown_photo is None or passed_over == UNREADABLE_IN_FRONT or not unreadable(shown_photo):
                    break
                # The photo that would be opened cannot be read: it belongs with the records without one.
                heads = [dict(head, photoAvailable=False) if head["id"] == shown_photo["id"] else head for head in heads]
                heads.sort(key=_photo_first)
            line_groups.update((head["id"], head["group"]) for head in groups)
            return groups

        def passed_over(item):
            """There can be as many passes of the model and ordinary re-checks as the project has photos: one that nobody claimed and that
            lies before the page only counts. The others are asked like every item (``wanted``)."""
            nonlocal skip
            if not skip or item in claims or item in without:
                return False
            skip -= 1
            return True

        def pass_many(number):
            nonlocal skip
            over = min(skip, number)
            skip -= over
            return over

        claims = state.get("reviewClaims", {})
        plain = (not summary and (role == "admin" or role in access.ALLOWED[KINDS["inspection"]])
                 and wanted(dict(id="", kind="inspection", claimedBy=None)))
        cut = set()   # a photo that others claimed or whose file is gone takes no place: some more than the page has are read
        enough = (enough or offset + limit + len(claims) + SPARE) if plain else None
        lines = (groups_of if summary else page) if kind in (None, "line") and source is None else None
        # The next inspection check should not walk the training catalogue on every decision.
        with closing(photos()) as rows, closing(entries(
                project, state, request, photos=rows, catalog=db, only_line=kind == "line",
                only_inspection=source == "inspection", lines=lines,
                held="grouped" if summary else "each", deadline=deadline, model_stops=stops, model_warnings=warnings,
                focus=focus, left_out=left_out, apart=without, enough=enough, cut=cut,
                passed_over=passed_over if plain else None, remaining=(lambda: skip) if plain else None,
                bulk=summary or plain, pass_many=pass_many, window=enough - offset if plain else 0)) as queue:
            # The filters see an item as it is shown: a waiting pass is no second check for who decides photos.
            available = (item for item in map(public_item, queue) if wanted(item))
            if summary:
                groups = []
                for item in available:
                    if item["kind"] != "line":
                        available = chain([item], available)
                        break
                    groups.append(dict(item, group=line_groups[item["id"]]))
                others, counts = _overview(available, user, focus)
                groups += others
                if seen and _says_nothing(project, state, role, groups):
                    _silent[str(store.v2_dir(project))] = seen
                groups = groups if today else groups[offset:offset + limit]
                line_originals.explain(project, groups)
                # Only what was read to its end can say it: a page stops where it is full.
                missing = dict(inspections=len(left_out), photos=sum(left_out.values())) if left_out else None
                return dict(items=groups, counts={**line_counts, **counts}, **notices(),
                            **({"leftOut": {project["id"]: missing}} if missing else {}))
            items = []
            for item in available:
                if item["kind"] != "line" and skip:
                    skip -= 1
                    continue
                items.append(item)
                if len(items) == limit:
                    break
            line_originals.explain(project, items)
    if cut and len(items) < limit:
        return _read_queue(project, request, limit=limit, offset=offset, includeClaimed=includeClaimed, claimedOnly=claimedOnly, kind=kind,
                           focus=focus, source=source, rejects=rejects, without=without, enough=8 * enough, deadline=deadline)
    return dict(items=items, counts=dict(Counter(count_key(r) for r in items)), **notices())


@router.get("/settings", response_model_exclude_none=True, openapi_extra=policy("read"))
def get_review_settings(project_id: str, request: Request) -> ReviewSettingsView:
    project = routes._project(request)
    state = store.read_state(project)
    facts = routes._roles(project, state) if project["task"] in ("anomaly","classification") else {}
    return ReviewSettingsView(secondCheckPercent=review_claims.percent(state),
                              secondCheckBlind=blind_second_check(state),
                              partCheckAllowed=shown.part_check_allowed(state),
                              secondCheckUnavailable=None if access.has_accounts(request) else NEEDS_ACCOUNTS,
                              missRateTarget=facts.get("missRateTarget") if facts.get("validationPolicy") else None,
                              validationPolicy=facts.get("validationPolicy"))


@router.get("/settings/raise", openapi_extra=policy("read"))
def review_settings_raise(project_id: str, request: Request,
                          percent: int = Query(ge=0, le=100)) -> RaisePreview:
    """Before the check is turned on or off: how many earlier passes and notices it would reach (the dialog says so)."""
    project = routes._project(request)
    state = store.read_state(project)
    if access.role(state, getattr(request.state, "team_actor", None)) not in ("admin", "manager"):
        raise ApiV2Error(403, "forbidden", "관리 담당자만 두 사람 확인 설정을 변경할 수 있습니다.")
    require_check_value(percent)
    require_accounts(request, state, percent)
    found = second_check_raise.preview(project, percent)
    return RaisePreview(secondCheckPercent=percent, current=review_claims.percent(state), **found)


def settings_in_force(state) -> Settings:
    return Settings(secondCheckPercent=review_claims.percent(state), secondCheckBlind=blind_second_check(state),
                    partCheckAllowed=shown.part_check_allowed(state))


@router.put("/settings",openapi_extra=policy("write",SettingsChange))
def review_settings(project_id:str,request:Request,body:SettingsChange) -> Settings:
    project = routes._project(request)
    values = body.model_dump(exclude_none=True, exclude={"expected"})
    with field_reviews.transaction(project) as state:
        if access.role(state, getattr(request.state, "team_actor", None)) not in ("admin", "manager"):
            raise ApiV2Error(403, "forbidden", "관리 담당자만 두 사람 확인 설정을 변경할 수 있습니다.")
        if not values:
            raise ApiV2Error(422, "invalid_request", "변경할 설정을 하나 이상 보내십시오.")
        percent = values.get("secondCheckPercent")
        if percent is not None:
            require_check_value(percent)
            require_accounts(request, state, percent)
        now = settings_in_force(state)
        require_seen(now, values, body.expected)
        before = now.secondCheckPercent
        if percent is not None:
            access.audit(state, request, "second_check_percent", previous=state.get("secondCheckPercent", 0), current=percent)
        if values.get("secondCheckBlind", now.secondCheckBlind) != now.secondCheckBlind:
            access.audit(state, request, "second_check_blind", previous=now.secondCheckBlind, current=body.secondCheckBlind)
        if values.get("partCheckAllowed", now.partCheckAllowed) != now.partCheckAllowed:
            access.audit(state, request, "part_check_allowed", previous=now.partCheckAllowed, current=body.partCheckAllowed)
        state.update(values)
        after = settings_in_force(state)
        changed = after.secondCheckPercent != before
        if changed:
            # The follow-up is stored with the change that causes it (R6-9): what cannot be reached now is retried.
            state[second_check_raise.FOLLOW] = dict(at=datetime.now(timezone.utc).isoformat(),
                                                    actor=(getattr(request.state, "team_actor", None) or {}).get("username"))
    if changed:
        # Turned on: a pass one person gave is no pass from now on. Turned off: it stands. Its copies follow at once,
        # out of the pass folder or into it (``second_check_raise``).
        try:
            second_check_raise.follow(project, (getattr(request.state, "team_actor", None) or {}).get("username"))
        except Exception:
            # The setting is stored, and with it what follows from it: the minute loop carries that out.
            logging.getLogger(__name__).exception("The copies follow the change of the second check later")
    return after


@router.get("/field-settings", openapi_extra=policy("read"))
def get_field_settings(project_id: str, request: Request) -> FieldSettings:
    state, _ = store.metadata(routes._project(request))
    return policy_controls.snapshot(state)


@router.put("/field-settings", openapi_extra=policy("write", FieldSettingsChange))
def field_settings(project_id: str, request: Request, body: FieldSettingsChange) -> FieldSettings:
    project = routes._project(request)
    with store.transaction(project) as state:
        return policy_controls.apply(state, request, body, project=project)


@router.post("/flag",openapi_extra=policy("write",Flag))
def flag_expert(project_id:str, request:Request, body:Flag) -> dict:
    project = routes._project(request)
    with store.transaction(project) as state:
        require_readable(routes._photo(project, state, body.photoId))
        reason = body.reason.strip()
        if not reason:
            raise ApiV2Error(422, "missing_reason", "확인이 필요한 이유를 입력하십시오.")
        user = identity(request)
        questions = review_claims.expert_requests(state, body.photoId)
        for previous in questions.values():
            if previous["reason"] == reason and previous["flaggedBy"] == user:
                return previous
        # A reviewer can answer only the question they opened. A later question
        # for the same photo gets its own claim and completed record.
        flag = dict(reason=reason, flaggedBy=user, at=now())
        questions[f"expert/{body.photoId}/{uuid4().hex}"] = flag
        state.setdefault("expertFlags", {})[body.photoId] = {"requests": questions}
    return flag


@router.get("/disagreements",openapi_extra=policy("read"))
def disagreements(project_id:str, request:Request, limit: Limit = 100, offset: Offset = 0) -> dict:
    """Every photo on which people's opinions differ: what a second person said in a second check, and every other
    difference that a manager has to settle, whichever screen it was recorded on (``open_differences``). In the order in
    which somebody differed; a photo stands in it once, and leaves when the settlement ends the difference or with its
    inspection. One settled as good while a reject still stands stays, with ``settled``: who settled it, when, and whose
    reject stands. It waits for one of them to take it back, or for the good of one more person."""
    project = routes._project(request)
    state = store.metadata(project)[0]
    deleted, items, said = inspection.deleted_run_ids(state), [], {}
    for body in state.get("reviewResults", {}).values():
        if not isinstance(body, dict) or body.get("action") != "disagree":
            continue
        if body.get("source") != "inspection":
            items.append(body)
        elif body.get("run") not in deleted and not body.get("sorting"):
            key = body.get("run"), str(body.get("photoId"))
            if key not in said or str(body.get("at")) > str(said[key].get("at")):
                said[key] = body
    found, answered = open_differences(project, state, deleted, said)
    items += [dict(body, **answered.get(key) or {}) for key, body in said.items() if answered.get(key, True)] + found
    items.sort(key=lambda one: str(one.get("at") or ""))
    items = items[offset:offset + limit]
    manages = access.role(state, getattr(request.state, "team_actor", None)) in ("admin", "manager")
    names = {}
    shown_items = []
    for item in items:
        item = dict(item)
        if (run := item.get("run")) and not item.get("runDisplayName"):
            if run not in names:
                names[run] = _run_name(project, run)
            item["runDisplayName"] = names[run]
        # Both opinions, for whoever settles them. A second check keeps them under other names.
        said = item.pop("firstOpinion", item.get("decision")), item.pop("laterOpinion", item.get("verdict"))
        if manages and item.get("source") in ("inspection", "line"):
            item.update(firstOpinion=said[0], laterOpinion=said[1])
        shown_items.append(item)
    return {"items": shown_items}


def _run_name(project, run):
    """The name people know an inspection by, or None where it cannot be read now: the list goes on without it."""
    root = inspection.home(project) / run
    try:
        if root.is_symlink() or os.path.islink(root / "run.sqlite") or not store.run_file(root):
            return None
        with closing(sqlite3.connect((root / "run.sqlite").as_uri() + "?mode=ro", uri=True,
                                     timeout=record_wait.seconds(root.parent.parent, 5))) as db:
            spec = stored_values.run_spec(db)
        return spec.get("displayName") or display_names.run_name(spec)
    except (*decision_records.ODD, OSError, sqlite3.Error):
        return None


def open_differences(project, state, deleted, listed):
    """The records of the decision ledger on which people disagree and that no settlement has answered since
    (``opinions.Reading.to_settle``) or that wait although one has (``settled_against``), without the inspected photos in
    ``listed``; and of ``listed`` those on which nothing is open any more (None) or that wait so (``settled``). ``who`` said the later opinion, or disputed the earlier one; ``firstReviewer`` said the one it
    differs from."""
    ledger = store.v2_dir(project) / decision_records.FILE
    found, answered = [], {}
    if not ledger.is_file():
        return found, answered
    with closing(sqlite3.connect(":memory:", uri=True, timeout=record_wait.seconds(ledger.parent, 15))) as db:
        decision_records.record_recovery.as_text(db, ledger.parent)
        db.execute("attach database ? as mes", (ledger.resolve().as_uri() + "?mode=ro",))
        if not db.execute("select 1 from mes.sqlite_master where name='decisions'").fetchone():
            return found, answered
        rows = db.execute(f"""select id,body from (select id,at,case when json_valid(body) then body end as body from mes.decisions
                                                   where {waiting_records.differing(db)})
                              where {waiting_records.CAN_DIFFER} order by at,id""")
        for identifier, body in rows:
            if (record := decision_records.record_recovery.readable(body)) is None:
                continue   # no UTF-8: the comparison puts it aside
            run, _, pid = identifier.rpartition("-")
            photo = record.get("source") != "api"
            if record.get("sorting") or photo and run in deleted:
                continue
            try:
                said = opinions.reading(dict(record, decisionId=identifier), state)
            except decision_records.ODD:   # one record: what was said of it in a second check stays in the list
                decision_records.uninterpreted(record)
                continue
            against, last = said.settled_against, said.settlement
            state_now = dict(settled=dict(by=last.person, at=last.at, rejectedBy=list(dict.fromkeys(
                one.person for one in against if one.person)))) if against else {}
            if photo and (run, pid) in listed:
                if not said.to_settle:
                    answered[run, pid] = state_now or None
                continue
            if not (said.to_settle or against):
                continue
            stated = [o for o in said.opinions if o.opinion]
            later = said.disputes[-1] if said.disputes else stated[-1]
            first = next((o for o in stated if o.person != later.person
                          and (said.disputes or o.opinion != later.opinion)), None)
            found.append(dict(kind="difference", source="inspection" if photo else "line", item=identifier,
                              photoName=_text(record.get("name")), firstReviewer=first and first.person, who=later.person,
                              firstOpinion=first and first.opinion,
                              laterOpinion=None if said.disputes else later.opinion or None,   # a dispute says no verdict of its own
                              note="", at=later.at, **state_now, **(dict(run=run, photoId=pid) if photo else {})))
    return found, answered


def second_opinion(project, state, user, row, body, blind):
    """The second person's action as it is recorded: ``agree`` or ``disagree`` with the first decision.

    In a blind check of an inspected photo the person sends their own ``verdict`` (``decide``) and the server
    compares it with the first decision; ``agree`` and ``disagree`` would tell that they saw it. A pass, whichever way it
    is sent, needs the server's record that this person was sent the photo and is refused when it is reported as seen for
    less than the minimum; a reject is the safe side."""
    first = row.get("decision")
    inspection_check = row.get("source") == "inspection"
    passing = lambda verdict: verdict is not None and (verdict != "NG" or bool(row.get("sorting")))  # noqa: E731
    if body.action == "decide":
        if not inspection_check or row.get("sorting") or body.verdict is None:
            raise ApiV2Error(422, "invalid_review", "합격·불합격 검사 사진의 두 사람 확인에서만 판정을 직접 고를 수 있습니다.")
        if body.verdict not in ("OK", "NG"):
            raise ApiV2Error(422, "invalid_decision", "판정 값을 확인하십시오.")
        chose_pass = passing(body.verdict)
        body = body.model_copy(update={"action": "agree" if body.verdict == first else "disagree"})
    else:
        if blind and inspection_check and not row.get("sorting"):
            raise ApiV2Error(409, "blind_second_check", "첫 확인자의 이름과 의견을 표시하지 않는 설정입니다. 화면을 다시 열어 판정을 고르십시오.")
        if inspection_check and body.action == "disagree" and body.verdict is not None and (
                body.verdict == first or not row.get("sorting") and body.verdict not in ("OK", "NG")):
            # Another opinion that is the first one says nothing, and the history would hold an action nobody can read.
            raise ApiV2Error(422, "invalid_decision", "판정 값을 확인하십시오.")
        # Agreeing with a pass lets it stand; a disagreement always leaves the photo for review.
        chose_pass = body.action == "agree" and passing(first)
    if inspection_check:
        inspection.refuse_hasty_pass(body.visibleMs, chose_pass)
    if inspection_check and chose_pass:
        shown.require(project, user, shown.inspected(row["run"], int(row["photoId"])))
    return body


def blind_role(state, role):
    """Whether somebody with this role decides second without being told that a first opinion waits: everybody who decides
    photos and does not manage them, while the first opinion is hidden (``access.enforce``: ``blind_reader``)."""
    return blind_second_check(state) and role not in ("admin", "manager")


def confirms_reject(item):
    """A second check of an inspected photo that is a reject for everybody already, not a re-check."""
    return (item["kind"] == "second" and item.get("source") == "inspection" and not item.get("sorting")
            and item.get("decision") == "NG")


def waits_unseen(item):
    """A second check of a pass: the photo is a re-check for everybody until its second person agrees."""
    return (item["kind"] == "second" and item.get("source") == "inspection" and not item.get("sorting")
            and not confirms_reject(item))


def as_recheck(item):
    """A photo that waits for its second person, in the lists of a person who may be that one: a re-check like any other.
    Its decision is recorded as the second opinion (``second_in_review``)."""
    kept = {key: value for key, value in item.items() if key not in ("firstReviewer", "decision", "source", "at")}
    return {**kept, "kind": "inspection", "id": f"inspection/{item['run']}-{item['photoId']}"}


def second_item(project, state, request, item):
    """The second check behind such a re-check (``as_recheck``), so that it is taken once, whichever list it is taken
    from. ``item`` itself when nothing of the photo waits for this person."""
    run, _, pid = item.removeprefix("inspection/").rpartition("-")
    if (not item.startswith("inspection/") or not run or not pid.isdecimal() or not review_claims.checking(state)
            or not blind_role(state, access.role(state, getattr(request.state, "team_actor", None)))):
        return item
    return next((row["id"] for row in entries(project, state, request, only_inspection=True, held=None)
                 if waits_unseen(row) and (row["run"], str(row["photoId"])) == (run, pid)), item)


def require_listed(project, state, request, item):
    """A second check by its own number, sent by a person who is not told that a first pass waits: only what their own
    list gives under that number (a reject to confirm, a sorting check). Everything else is an unknown item, in the same
    words whether a pass waits, nothing waits or there is no such photo. Asked before any claim is looked at; every row
    is read each time, so that neither the claim nor the time tells the three apart."""
    if (not item.startswith("second/inspection/")
            or not blind_role(state, access.role(state, getattr(request.state, "team_actor", None)))):
        return
    if item not in [row["id"] for row in entries(project, state, request, only_inspection=True, held=None) if not waits_unseen(row)]:
        raise ApiV2Error(404, "not_found", "검토 항목을 찾을 수 없습니다.")


def refuse_step(state, request, item, action):
    """A photo to look at again is judged on its page. A step of a second check sent for it by a person who is not told that a
    first pass waits is refused before the item is looked up: it is not listed once somebody has passed the photo, and an
    unknown item would tell it."""
    if (action in ("resolve", "agree", "disagree", "decide") and item.startswith("inspection/") and review_claims.checking(state)
            and blind_role(state, access.role(state, getattr(request.state, "team_actor", None)))):
        raise ApiV2Error(409, "invalid_review", NO_STEP)


@router.post("/actions", response_model=ReviewActionView, openapi_extra=policy("write", Action))
@line_stops.announces(lambda given: given["body"].action in ("disagree", "decide"))
def review_action(project_id:str,request:Request,body:Action) -> dict:
    if body.item.startswith(("inspection/", "second/inspection/")):
        shown.refuse_part(body.partChecked)
    return _act(project_id, request, body)


def waiting_for(db, state, jid, pid, user):
    """Does this photo of a run wait for a second person who may be ``user``?"""
    return "pending" in (outcome for _, outcome in review_claims.inspection_check_outcomes(
        db, state, jid, [pid], exclude_actor=user))


@line_stops.announces(lambda given: given["body"].decision != "OK")   # it waits for the project lock itself
def second_in_review(request, project_id, jid, pid, body):
    """The second person's decision, given in the ordinary one-by-one review of an inspection instead of from the list
    of second checks: a photo that waits for them is an ordinary re-check there. Recorded as their opinion exactly as
    from the list (the same word agrees, another one is a difference of opinion). True when it was; False: the photo
    waits for nobody's second word, and the decision is one like any other.
    ``body``: ``inspection.Review``, with the revision and the policy the person saw."""
    project = routes._project(request)
    root = inspection.context(request, jid)

    def waits(state):
        if not review_claims.checking(state):
            return False
        with inspection.connection(root) as db:
            return bool(waiting_for(db, state, jid, pid, identity(request)))

    # Asked without the lock first: decisions that need nothing of this share one commit (``_commit_review``).
    if not waits(store.metadata(project)[0]):
        return False
    with store.project_lock(project):
        state = store.metadata(project)[0]
        if not waits(state):
            return False
        row = next((r for r in entries(project, state, request, only_inspection=True, held=None) if r["kind"] == "second"
                    and r["source"] == "inspection" and (r["run"], r["photoId"]) == (jid, str(pid))), None)
        if row is None or row.get("sorting"):
            return False
        with inspection.connection(root) as db:
            decision_records.attach(db, store.v2_dir(project))
            spec = stored_values.run_spec(db)
            if body.policyRevision != inspection.policy_revision(jid, spec, db):
                raise ApiV2Error(409, "policy_changed", "검사 기준이 변경되었습니다. 다시 확인하십시오.")
            plain = getattr(request.state, "plain_reader", None)
            expected = review_claims.told_numbers(db, state, jid, plain, {pid: row["decision"]}).get(   # what they were shown (R195)
                pid, inspection.decision_revision(db, dict(id=pid)))
            if body.revision != expected:
                raise ApiV2Error(409, "revision_conflict", "최신 검사 결과를 다시 확인하십시오.")
            if check := decision_records.check_before_save.get():
                # An agreement writes no record of the photo: what a caller binds its decision to is asked here.
                check(db, dict(decisionId=f"{jid}-{pid}", project=project_id))
        _act(project_id, request, Action(item=row["id"], action="decide", verdict=body.decision, visibleMs=body.visibleMs,
                                          seen=body.seen), take=True)
        request.state.inspection_check_state = store.metadata(project)[0]
    return True


def own_agreement(db, state, jid, pid, user, *, agreed=None):
    """The number of ``user``'s agreement with the decision that stands on this photo, when an undo by them takes that
    agreement back: they gave it as the second person, and nobody has said anything about the photo since. Else None.
    While the check is off nothing waits for a second person and there is no agreement to take back: the decision stands
    on the first person's word, and an undo by somebody else is a disagreement with it (``inspection.undo_target``).
    ``db``: the run. ``agreed``: whether the second check of the photo ended in an agreement, when the caller knows."""
    results = state.get("reviewResults")
    if not review_claims.checking(state) or not isinstance(results, dict):
        return None
    revision = inspection.decision_revision(db, dict(id=pid))
    found = next((key for number in range(revision, 0, -1)
                  if isinstance(answer := results.get(key := f"second/inspection/{jid}-{pid}/{number}"), dict)
                  and answer.get("action") == "agree" and answer.get("who") == user), None)
    if found is None:
        return None
    answers = inspection.carry.region_answers(db, pid)
    latest = (revision, answers[-1]["id"] if answers else 0)
    if (results[found].get("afterRevision"), results[found].get("afterRegion")) != latest:
        return None
    if agreed is None:
        agreed = "agreed" in (outcome for _, outcome in review_claims.inspection_check_outcomes(db, state, jid, [pid]))
    return found if agreed else None


@line_stops.announces(lambda given: True)   # the pass waits again, and holds the same picture on the line, as an undo does
def undo_agreement(request, project_id, jid, pid, revision, expected_policy, records=None):
    """The second person takes back their agreement, the latest entry of the photo (``own_agreement``). The photo is what
    it was before the answer: the first person's decision waits for a second person, who may be the same one again. The
    answer stays on record with who took it back and when (``review_claims.undone_answers``). True when it was; False: there is
    no such agreement, and the undo is one like any other (``inspection.change_decision``). ``records``: what the caller
    expects of it (``review_claims.require_records``)."""
    project, user = routes._project(request), inspection.actor(request)
    root = inspection.context(request, jid)

    def mine(state):
        with inspection.connection(root) as db:
            return own_agreement(db, state, jid, pid, user)

    # Asked without the lock first: most undos are of a person's own decision.
    if mine(store.metadata(project)[0]) is None:
        return False
    pass_releases.require_countable(project)
    with store.project_lock(project):
        if (item := mine(store.metadata(project)[0])) is None:
            return False
        with inspection.connection(root) as db:
            decision_records.attach(db, store.v2_dir(project))
            spec = stored_values.run_spec(db)
            if expected_policy != inspection.policy_revision(jid, spec, db):
                raise ApiV2Error(409, "policy_changed", "검사 기준이 변경되었습니다. 다시 확인하십시오.")
            if revision != inspection.decision_revision(db, dict(id=pid)):
                raise ApiV2Error(409, "revision_conflict", "최신 검사 결과를 다시 확인하십시오.")
            review_claims.require_records(records, verdicts.UNDO)
            if check := decision_records.check_before_save.get():
                check(db, dict(decisionId=f"{jid}-{pid}", project=project_id))   # as in ``second_in_review``
        if pass_releases.asked():
            _agreement_releases(project, root, pid, item, user)
        with field_reviews.transaction(project, undone=dict(run=jid, photoId=pid)) as state:
            answer = review_claims.take_answer_back(state, item, user, now())
            if answer.get("decision") == "OK" and not answer.get("sorting"):
                # As for the agreement itself: the notice is queued first and rendered under the project lock, after the
                # commit below. A receiver that was told the pass gets its correction.
                decision_records.announce(store.v2_dir(project), f"{jid}-{pid}")
            with inspection.connection(root) as db:
                decision_records.begin_run_write(db, root)
                inspection.carried.require_compared(project)
                live_copies.take_back(project, db, root, pid, "decision_changed", user, state=state, judged=True)
                request.state.withdraw_warning = getattr(db, "withdraw_warning", None)
                if answer.get("decision") == "OK" and not answer.get("sorting"):
                    request.state.correction_warning = decision_records.correction_due(db, f"{jid}-{pid}")
        request.state.inspection_check_state = store.metadata(project)[0]
    live_copies.settle(project, join=True)
    return True


def _agreement_releases(project, root, pid, item, user):
    """What would count as passed without this agreement. It holds nothing by itself; the evidence about the model rests
    on it (``field_reviews``)."""
    state = store.metadata(project)[0]
    after = store.copied(state, reviewResults=dict(state["reviewResults"]), inspectionReviewRevision=uuid4().hex)
    review_claims.take_answer_back(after, item, user, now())
    with pass_releases.trial(project, root) as db:
        pass_releases.answer(pass_releases.released(
            project, db, lambda: field_reviews.undone_with(db, state, after, dict(run=root.name, photoId=pid)),
            own=[f"{root.name}-{pid}"], after=after))


def expected_records(request, jid, pid, revision):
    """What an undo that does not say it (``undo_inspection``) is taken to expect. Taking an agreement back leaves the
    number of the photo as it was, so the same request sent twice passes that check and would be a disagreement with the
    first person: from somebody who took their agreement back at this number only an undo is expected. Else None: every
    other undo gives the photo a new number, and a repeat is refused by it."""
    state = store.metadata(routes._project(request))[0]
    return "undo" if review_claims.took_back(state, jid, pid, revision, inspection.actor(request)) else None


@contextmanager
def _agreements(project):
    """The decisions a second person agrees to in this block, which commits the agreement at its end. Only then does it count
    for a restored record: an agreement that was not stored after all must release no pass."""
    agreed = []
    yield agreed
    for identifier in agreed:
        decision_records.agreement_stored(store.v2_dir(project), identifier)


def _act(project_id, request, body, *, take=False):
    """``take``: the person did not take the item before; it is theirs for this one step unless somebody else has it."""
    project=routes._project(request)
    user=identity(request)
    asked = body.item
    # Which photos of the line can be shown does not matter for a claim, and is not looked up under the lock.
    with (line_inference.without_photos(), store.project_lock(project), _agreements(project) as agreed,
          moves.journaled(project), field_reviews.transaction(project, body) as state):
        if not take:   # ``take``: the number is the server's own (``second_in_review``)
            require_listed(project, state, request, asked)
            refuse_step(state, request, asked, body.action)
        if body.action in ("claim", "release"):
            body = body.model_copy(update={"item": second_item(project, state, request, body.item)})
        claims=state.setdefault("reviewClaims",{})
        at = review_claims.utc_now()
        claim = review_claims.active_claim(state, body.item, at)
        owner = claim.get("owner")
        takeover = body.action == "takeover"
        if takeover and access.role(state, getattr(request.state, "team_actor", None)) not in ("admin", "manager"):
            raise ApiV2Error(403, "forbidden", "담당자만 맡은 사람을 변경할 수 있습니다.")
        release = body.action == "release"
        releasing_other = release and owner and owner != user
        if releasing_other and access.role(state, getattr(request.state, "team_actor", None)) not in ("admin", "manager"):
            raise ApiV2Error(403, "claim_release_forbidden", "담당자만 다른 사람의 검토 배정을 해제할 수 있습니다.")
        review_claims.require_expected(claim, user, body.expectedClaim)
        if releasing_other:
            access.audit(state, request, "review_release", item=body.item, previousOwner=owner,
                         previousClaimedAt=claim["at"], note=body.note)
        if not (takeover or release) and owner and owner!=user:
            raise ApiV2Error(409,"claimed","다른 사람이 검토 중입니다.")
        if take and not owner:
            claim, owner = {"owner": user, "at": at.isoformat()}, user
            claims[body.item] = claim
        if release and owner:
            del claims[body.item]
        else:
            line = body.item.startswith("line/")
            row=next((r for r in entries(project,state,request,only_line=line,lines=one_line(body.item) if line else None,
                                         held=body.item if body.item.startswith("inspection/") else None)
                      if r["id"]==body.item),None)
            if not row:
                raise ApiV2Error(404,"not_found","검토 항목을 찾을 수 없습니다.")
            if owner == user and row["kind"] == "second" and body.action in ("agree", "disagree", "decide"):
                body = second_opinion(project, state, user, row, body, blind_second_check(state))
                if (body.action == "agree" and row.get("source") == "inspection" and not row.get("sorting")
                        and row.get("decision") != "NG"):
                    # No pass is stored on a photo with an action nobody can read, whoever sends it.
                    root = inspection.context(request, row["run"])
                    with inspection.connection(root) as db:
                        inspection.require_readable(db, root, int(row["photoId"]))
                # Whether the first opinion was displayed to this person before theirs is stored with it. Everyone in a
                # sorting inspection could read it, and a manager or an administrator before they took the check.
                unaware = row.get("source") == "inspection" and not row.get("sorting") and access.unaware(
                    state, getattr(request.state, "team_actor", None),
                    *inspection.said_before(request, row["run"], int(row["photoId"]), int(body.item.rsplit("/", 1)[1])))
                # Once they had agreed they were shown the first opinion. That they took it back changes nothing of it.
                unaware = unaware and not any(answer.get("who") == user
                                              for answer in review_claims.undone_answers(state, body.item))
            if takeover:
                if owner in (None, user):
                    raise ApiV2Error(409, "invalid_review", "다른 사람이 맡은 항목을 선택하십시오.")
                access.audit(state, request, "review_takeover", item=body.item,
                             previousOwner=owner, previousClaimedAt=claim["at"], note=body.note)
                claims[body.item] = {"owner": user, "at": at.isoformat()}
            elif body.action=="claim":
                claims[body.item] = claim or {"owner": user, "at": at.isoformat()}
            elif owner == user and row["kind"] == "correction" and body.action in ("agree", "disagree"):
                label_requests.decide(request, project, state, body.item, body.action, body.note, user,
                                      getattr(body, "reducedScale", None))
                del claims[body.item]
            elif owner==user and ((row["kind"]=="second" and body.action in ("agree","disagree"))
                                    or (row["kind"]=="expert" and body.action=="resolve")):
                if row["kind"] == "second" and row.get("source") == "photo":
                    label_quality.check_decision(project, state, row, body)
                if row["kind"] == "second" and row.get("source") == "inspection" and body.action == "disagree":
                    # The first decision is undone whether or not the photo is a field sample. Only the
                    # sample statistics depend on the assignment (change_decision reads it from the row).
                    inspection.change_decision(request, project_id, row["run"], int(row["photoId"]), None,
                                               int(body.item.rsplit("/", 1)[1]), None, override=True, disagreement=True,
                                               opinion=body.verdict, visible_ms=body.visibleMs, seen=body.seen)
                if (row["kind"] == "second" and row.get("source") == "inspection" and body.action == "agree"
                        and row.get("decision") == "OK" and not row.get("sorting")):
                    # The pass stands from the commit below on. Its notice is queued first and rendered under
                    # the project lock (decision_records._published), so a stop in between loses nothing.
                    decision_records.announce(store.v2_dir(project), f"{row['run']}-{row['photoId']}")
                    agreed.append(f"{row['run']}-{row['photoId']}")
                state.setdefault("reviewResults",{})[body.item]={**row,**body.model_dump(exclude={"expectedClaim","reducedScale"}),"who":user,"at":now()}
                if row["kind"] == "second" and row.get("source") == "inspection":
                    state["reviewResults"][body.item]["firstOpinionHidden"] = unaware
                if (row["kind"] == "second" and row.get("source") == "inspection" and body.action == "agree"
                        and body.verdict is None):
                    # J2: an agreement given after seeing the first decision is that decision in the second person's
                    # own words: the value agreed with is stored with it, so that it can be compared.
                    state["reviewResults"][body.item]["verdict"] = row.get("decision")
                if row["kind"] == "second" and row.get("source") == "inspection" and body.action == "agree":
                    # Its place among the photo's actions: a clock does not say what came first (``opinions``).
                    state["reviewResults"][body.item].update(inspection.answer_place(request, row["run"], int(row["photoId"])))
                    # The pass stands from the commit below on, and its copies belong in the pass folder. They are queued
                    # first and compared again under the project lock when they are moved, so a stop in between, or an
                    # answer that is not saved after all, ends in the right folder.
                    root = inspection.context(request, row["run"])
                    with inspection.connection(root) as db:
                        decision_records.begin_run_write(db, root)
                        inspection.carried.require_compared(project)
                        live_copies.take_back(project, db, root, int(row["photoId"]), "second_check_agreed", user, state=state,
                                              judged=True)
                if row["kind"] == "second" and row.get("source") == "photo":
                    if body.action == "disagree":
                        label_quality.reject(project, state, row, body, user)
                    label_quality.trim_agreement_history(state)
                if row["kind"] == "expert":
                    state["reviewResults"][body.item]["requestedAt"] = row["at"]
                    pid = row["photoId"]
                    questions = review_claims.expert_requests(state, pid)
                    del questions[body.item]
                    if questions:
                        state["expertFlags"][pid] = {"requests": questions}
                    else:
                        del state["expertFlags"][pid]
                del claims[body.item]
            else:
                raise ApiV2Error(409, "invalid_review", NO_STEP)
    live_copies.settle(project, join=True)   # after the commit; what a disagreement queued is under way already
    return {"item": asked, **review_claims.claim_fields(claims.get(body.item, {}))}
