"""Prospective evidence for one immutable model, normal label and pass cutoff."""
import hashlib
import io
import json
import logging
import re
import secrets
import time
from contextvars import ContextVar
from functools import lru_cache
from pathlib import Path

from PIL import Image

from . import designation, drift_watch, field_reviews, inspection_region, opinions, review_claims, store, verdicts
from .field_reviews import sync as sync_reviews
from .history_entries import BLANK, UNSUPPORTED_GOOD, blank, of_line, says
from .sequential_gate import needed, upper95
from .verdict import NO_VALID_CUTOFF

DEFAULT_GOOD_ONLY_MODE = "hold_until_verified"
DEFAULT_AUDIT_PERCENT = 5
# A bundle gathers photos that look alike (a coarse visual match) and draws its review stream once for all of them.
# Left unbounded, a group of dozens of similar photos is audited or passed as a whole, so one draw decides a large share of
# the sample. A visually matched bundle therefore takes at most this many photos; the next photo of the group starts a new
# bundle with its own draw. The new bundle is linked to the full one (``linkedBundles``): the evidence still counts the
# group as one unit, only the draw is independent. An exact match (same bytes or same lot) always joins its bundle.
BUNDLE_PHOTO_CAP = 5
REENTRY_REASON = "redesignation_confirmation_required"
# Automatic pass held by the drift watch (drift_watch.py) until a manager acknowledges it or a new designation.
DRIFT_HOLD = "drift_hold"
# The same watch cannot vouch for this input (yet): drift_watch.unwatched.
DRIFT_REASONS = (DRIFT_HOLD, *drift_watch.UNWATCHED)
# While automatic pass is held, a photo the model rejects by its own rule is recorded as a reject. It is never
# counted as field evidence unless a person confirms it; a small random share is still sent to a person.
REJECTED_STREAM = "rejected"
# Reasons that send a photo the model itself passed to a person (for records that do not keep ``modelWouldPass``).
HELD_REASONS = {"automatic_pass_suspended", "automatic_pass_override_revoked", "unverified_empty_detection",
                "pass_candidate_held", "inspection_region_changed"}
# Reasons that describe the pass authority itself; any other hold reason is replaced by the photo's own reason.
MISS_STOPS = ("confirmed_pass_miss", "unmeasured_pass_miss")
MODEL_STOPS = (*MISS_STOPS, "overdue_audit")
AUTHORITY_REASONS = (*MODEL_STOPS, *DRIFT_REASONS, "unverifiable_inputs", REENTRY_REASON, "model_not_designated")

# Match the partial indexes exactly, including when upgrading an existing ledger.
_OPENED = """(json_extract(body,'$.fieldAssignment.stream') not in ('held','rejected')
              or json_extract(body,'$.fieldOpenedAt') is not null)"""
_REQUIRES_REPLAY = """json_extract(body,'$.fieldAssignment.key') is not null and (
    coalesce(json_extract(body,'$.fieldAssignment.stream'),'') not in ('held','rejected')
    or json_extract(body,'$.fieldAssignment.excluded') is not 0
    or json_extract(body,'$.fieldAssignment.config.dense') is not 0
    or json_extract(body,'$.decisionSourceRun') is not null
    or json_extract(body,'$.humanVerdict') is not null
    or json_array_length(body,'$.overrideHistory') is not 0)"""


_WAITING_REVIEW = """json_extract(body,'$.verdict')='재검'
    and json_extract(body,'$.fieldAssignment.key') is not null
    and json_extract(body,'$.decisionSourceRun') is null
    and json_extract(body,'$.carriedDecision') is null
    and json_extract(body,'$.trial') is not 1"""


def schema(db):
    db.execute("create table if not exists mes.field_summary(key text primary key, body text not null)")
    # Photos drawn together in one bundle (see BUNDLE_PHOTO_CAP).
    db.execute("""create table if not exists mes.field_bundle_size(key text not null, bundle text not null,
        n integer not null, primary key(key, bundle)) without rowid""")
    # Keep each stop attached to its source rule, including legacy unscoped rules. A view
    # makes a correction, an undo, or a rebuild update the stop in the very same transaction.
    db.execute("""create index if not exists mes.field_stops_by_model on field_summary(json_extract(key,'$[0]'))
        where json_extract(body,'$.observedPassMiss')=1 or json_extract(body,'$.pendingDeadline') is not null""")
    db.execute("""create view if not exists mes.field_stops as
        select key,json_extract(key,'$[0]') as model,body from field_summary
        where json_extract(body,'$.observedPassMiss')=1 or json_extract(body,'$.pendingDeadline') is not null""")
    db.execute("""create index if not exists mes.field_misses_by_model on field_summary(json_extract(key,'$[0]'))
        where json_extract(body,'$.missScores') is not null""")
    db.execute("create table if not exists mes.field_notices(id integer primary key, key text, body text)")
    db.execute("create table if not exists mes.field_units(key text primary key, verifiedOpened integer not null default 0)")
    db.execute("create table if not exists mes.field_policy(key text primary key, config text, at real, gate text)")
    for index, paths in (("field_digest", ("$.fieldAssignment.key", "$.photoHash")),
                         ("field_group", ("$.fieldAssignment.key", "$.fieldAssignment.group"))):
        columns = ", ".join(f"json_extract(body,'{path}')" for path in paths)
        db.execute(f"create index if not exists mes.{index} on decisions({columns}) "
                   "where json_extract(body,'$.fieldAssignment.key') is not null")
    db.execute("""create index if not exists mes.field_records on decisions(
        json_extract(body,'$.fieldAssignment.key')) where json_extract(body,'$.fieldAssignment.key') is not null""")
    db.execute(f"""create index if not exists mes.field_opened on decisions(
        json_extract(body,'$.fieldAssignment.key')) where {_OPENED}""")
    db.execute(f"""create index if not exists mes.field_requires_replay on decisions(
        json_extract(body,'$.fieldAssignment.key')) where {_REQUIRES_REPLAY}""")
    # calibration.sampled_rejects checks the suspension threshold on each draw.
    db.execute("""create index if not exists mes.field_checked_rejects on decisions(
        json_extract(body,'$.modelId')) where json_extract(body,'$.fieldAssignment.rejected')=1
        and json_extract(body,'$.humanVerdict') in ('OK','NG')""")
    db.execute(f"""create index if not exists mes.field_waiting_review on decisions(id)
        where {_WAITING_REVIEW}""")
    # Legacy deletions can still block this model. Keep the lookup independent of
    # the number of completed inspections, even across changes of cutoff.
    db.execute("""create index if not exists mes.field_pending_audits on decisions(
        json_extract(body,'$.modelId'),json_extract(body,'$.runId'))
        where json_extract(body,'$.fieldAssignment.stream')='audit'
        and json_extract(body,'$.humanVerdict') is null
        and json_extract(body,'$.decisionSourceRun') is null
        and json_extract(body,'$.carriedDecision') is null""")
    # Keep the 64-bit image fingerprints in arrival order. The matching scan
    # need not load policies, regions or operator histories for unrelated photos.
    db.execute("""create index if not exists mes.field_candidates on decisions(
        json_extract(body,'$.fieldAssignment.key'),json_extract(body,'$.fieldAssignment.scope'),
        at,id,json_extract(body,'$.fieldAssignment.visual'),json_extract(body,'$.fieldAssignment.bundle'),
        json_extract(body,'$.fieldAssignment.group'),json_extract(body,'$.fieldAssignment.approximate'))
        where json_extract(body,'$.fieldAssignment.key') is not null""")
    field_reviews.schema(db)
    db.execute("""create table if not exists mes.field_recounts(
        at real not null, units integer not null, gates_closed integer not null, reason text not null)""")
    _restore_direct_counts(db)
    _recount_stored_evidence(db)


def _restore_direct_counts(db):
    """Repair previously cached favorable counts once, including re-entry, without replaying events."""
    db.execute("create table if not exists mes.field_repairs(name text primary key)")
    if db.execute("select 1 from mes.field_repairs where name='direct_counts'").fetchone():
        return
    db.execute("savepoint direct_counts")
    try:
        if db.execute("insert or ignore into mes.field_repairs values('direct_counts')").rowcount:
            changed = db.execute(f"""select json_extract(body,'$.fieldAssignment.key'),
                    json_extract(body,'$.fieldAssignment.config')
                from mes.decisions where {_REQUIRES_REPLAY}
                and json_extract(body,'$.decisionSourceRun') is null
                and json_extract(body,'$.carriedDecision') is not null
                and json_extract(body,'$.humanVerdict') is not null
                group by json_extract(body,'$.fieldAssignment.key')""")
            recount_withdrawals(db, {key: json.loads(raw) if raw else {} for key, raw in changed})
    except BaseException:
        db.execute("rollback to direct_counts")
        raise
    finally:
        db.execute("release direct_counts")


RECOUNT_REASON = "stored_evidence_recounted_per_record"


def _recount_stored_evidence(db):
    """Once, on upgrade: rebuild every stored summary from its decision records and close a gate that no longer holds.

    A stored summary must always equal a fresh recount of the same records. Summaries written before the group cap, or
    by the incremental shortcut that skipped a recount for a photo linked to a full group, may differ. The recount
    replaces them; a gate that was open only on the stored figures is closed (its photos go to review) and counted in
    ``mes.field_recounts`` for the administrator."""
    db.execute("create table if not exists mes.field_repairs(name text primary key)")
    if db.execute("select 1 from mes.field_repairs where name=?", (RECOUNT_REASON,)).fetchone():
        return
    db.execute("savepoint recount_stored")
    try:
        if db.execute("insert or ignore into mes.field_repairs values(?)", (RECOUNT_REASON,)).rowcount:
            units = db.execute("""select key,config from mes.field_policy
                where key in (select distinct json_extract(body,'$.fieldAssignment.key') from mes.decisions
                              where json_extract(body,'$.fieldAssignment.key') is not null)""").fetchall()
            if units:
                configs = {key: json.loads(raw) for key, raw in units}
                before = {key: not permission(config, read(db, key))["reviewAllNormal"] for key, config in configs.items()}
                recount_withdrawals(db, configs)
                closed = sum(opened and permission(configs[key], read(db, key))["reviewAllNormal"]
                             for key, opened in before.items())
                db.execute("insert into mes.field_recounts values(?,?,?,?)", (time.time(), len(units), closed, RECOUNT_REASON))
    except BaseException:
        db.execute("rollback to recount_stored")
        raise
    finally:
        db.execute("release recount_stored")


def latest_recount(db):
    """The last stored-evidence recount that closed a gate: (at, units, gates_closed) or None."""
    row = db.execute("""select at,units,gates_closed from mes.field_recounts where gates_closed>0
                        order by at desc limit 1""").fetchone()
    return dict(at=row[0], units=row[1], gatesClosed=row[2]) if row else None


def configuration(model, facts, state):
    # Older callers marked prospectiveOnly could not record a scored outcome.
    # A human confirmation of a defect is not that outcome, so it stays out.
    if facts.get("prospectiveOnly") or ("missRateUpper95" not in facts and not facts.get("onlyGoodCalibration")):
        return None
    cutoff = facts.get("effectiveThreshold", facts.get("threshold"))
    if cutoff is None or facts.get("reason") in NO_VALID_CUTOFF:
        return None
    dense = bool(facts.get("dense"))
    unit = [model, cutoff, facts.get("normalLabel"), "spatial-v2" if dense else "prospective-v2"]
    # Old four-element keys cannot tell which inspection rule was in force. Keep them for
    # never-edited projects. Even a return to the whole photo after an edit gets a scoped key.
    if region := state.get(inspection_region.KEY):
        unit.append(inspection_region.digest_of(region))
    config = dict(
        version=2, dense=dense, key=json.dumps(unit, ensure_ascii=False), cutoff=cutoff,
        ruleRevision=state.get("passRuleRevision", 0),
        validationDefects=facts.get("independentDefects", 0), validationMisses=facts.get("independentMisses", 0),
        goodOnly=bool(facts.get("onlyGoodCalibration")), baseReason=facts.get("reason"),
    )
    return current_controls(config, state, stream=drift_watch.ANY_INPUT)


def current_controls(config, state, *, stream, enforce_designation=False):
    """``stream``: the input the photo came from (drift_watch.stream_of, input_of), or ``drift_watch.ANY_INPUT`` for the
    status of the rule in the project as a whole, by which no photo may pass."""
    # Frozen recipes retain their scores, but cannot borrow an approval made for a later rule.
    same_rule = config.get("ruleRevision", 0) == state.get("passRuleRevision", 0)
    model = json.loads(config["key"])[0]
    return dict(
        config,
        storedPassHeld=not same_rule or ("storedPassFacts" in config
                        and designation.pass_criterion(
                            {**state, drift_watch.HOLD: None, drift_watch.SETTINGS: dict(holdAt="off")}, model,
                            config["storedPassFacts"])["rule"] == "held"),
        driftHeld=drift_watch.held(state, model),
        watchHeld=drift_watch.unwatched(state, model, stream),
        reentryAt=designation.reentry_at(state, model),
        designationMismatch=bool(enforce_designation and state.get("activeModelId") and state["activeModelId"] != model),
        pendingHours=state.get("fieldPendingHours", 24),
        target=store.miss_rate_target(state),
        mode=state.get("goodOnlyStartingMode", DEFAULT_GOOD_ONLY_MODE),
        percent=max(state.get("fieldAuditPercent", DEFAULT_AUDIT_PERCENT), review_claims.percent(state)),
    )


def empty():
    return dict(caught=0, missed=0, confirmedGood=0, unsampledGood=0, unsampledDefects=0, approximateUnits=False, auditBundles=0,
                auditCaught=0, auditEligibleCaught=0, auditMissed=0, auditGood=0, auditPending=0, auditUpper95=None, unsampledConfirmations=0,
                pendingDeadline=None, pendingSince=None, observedPassMiss=False, lastChange=None, waitingForReview=None)


CLOCK_SLACK = 300  # seconds an audit's draw time may lie ahead of the clock (small time corrections)


# What ``read`` answers in the place of the ledger while a setting is only considered (``field_reviews.supposed``).
supposed: ContextVar[dict] = ContextVar("supposed_field_evidence", default={})


def would_pass_at(score, source, key):
    """Whether the rule ``key`` would pass a photo that the rule ``source`` scored ``score`` and would have passed.

    Some scores rise with a defect, others with the good label; on which side of its own cutoff the passed photo lies
    says which. Where the two rules cannot be compared the answer is yes."""
    source, rule = json.loads(source), json.loads(key)
    if score is None or type(source[1]) not in (int, float) or type(rule[1]) not in (int, float) or source[2:] != rule[2:]:
        return True
    return score < rule[1] if score < source[1] else score >= rule[1]


def read(db, key):
    """Count only this rule's evidence. Carry stops and misses (never favorable counts) across rules.

    ``_otherMisses``: misses of the same model that another rule recorded and that this rule would pass
    too, whether or not that other rule stops the model, stopped it once, or has outweighed the miss since."""
    if key in supposed.get():
        return json.loads(supposed.get()[key])
    field, others = empty(), []
    rows = db.execute("""select key,body from mes.field_summary where key=?
        union all select key,body from mes.field_stops where model=? and key!=?""",
                      (key, json.loads(key)[0], key))
    for source, body in rows:
        if source == key:
            field = json.loads(body)
        else:
            others.append(json.loads(body))
    if others:
        field["_otherStops"] = others
    misses = sum(would_pass_at(score, source, key) for source, scores in db.execute(
        """select key,json_extract(body,'$.missScores') from mes.field_summary
        where json_extract(key,'$[0]')=? and json_extract(body,'$.missScores') is not null and key!=?""",
        (json.loads(key)[0], key)) for score in json.loads(scores))
    if misses:
        field["_otherMisses"] = misses
    return field


def stop_reason(records, target, at):
    """Evaluate each source rule independently, even after a change of region or cutoff.

    A pending sample is released by completing it. A counted miss must be corrected
    or meet the sequential bound in its own cohort. A miss outside that cohort has
    no corresponding denominator and cannot be cleared by accumulating other parts.
    """
    reason = None
    for source in records:
        deadline = source.get("pendingDeadline")
        # A sample assigned in the future means a clock correction would extend its deadline.
        # Apply this to the operating rule and all earlier rules of the same model.
        since = source.get("pendingSince")
        if deadline is not None and (at >= deadline or (since is not None and since > at + CLOCK_SLACK)):
            return "overdue_audit"
        if not source.get("observedPassMiss"):
            continue
        misses = source["missed"]
        if not misses or source.get("unmeasuredPassMiss") or not source.get("auditMissed"):
            reason = "unmeasured_pass_miss"
        else:
            bound = upper95(misses, source["caught"] + misses)
            if bound is None or bound > target:
                reason = reason or "confirmed_pass_miss"
    return reason


def stop_notice(db, model, target, reason):
    """Link to the unresolved source decision, never to a newer notice for another rule."""
    if reason not in MODEL_STOPS:
        return None
    now = time.time()
    for key, summary in db.execute("select key,body from mes.field_stops where model=?", (model,)):
        if stop_reason([json.loads(summary)], target, now) != reason:
            continue
        # The decision record is the authority on corrections, including old misses that
        # predate the stop rule and never produced a notification.
        overdue = reason == "overdue_audit"
        if overdue:
            predicate = f"""json_extract(body,'$.fieldAssignment.stream')='audit'
                and (json_extract(body,'$.humanVerdict') is null or {UNSUPPORTED_GOOD}
                     or id in (select check_id from mes.field_checks where agreed_at is null))
                and (coalesce(json_extract(body,'$.fieldAssignment.auditDeadline'),
                              json_extract(body,'$.fieldAssignment.assignedAt')+86400,0)<=?
                     or json_extract(body,'$.fieldAssignment.assignedAt')>?)"""
            args = [now, now + CLOCK_SLACK]
        else:
            predicate = """(json_extract(body,'$.fieldAssignment.wouldPass')=1
                     or json_extract(body,'$.modelWouldPass')=1 or json_extract(body,'$.modelVerdict')='OK')
                and json_array_length(body,'$.overrideHistory')>0
                and (json_extract(body,'$.fieldAssignment.stream')='audit'
                     or json_extract(body,'$.fieldAssignment.automaticPass')=1
                     or json_extract(body,'$.initialVerdict')='합격'
                     or json_extract(body,'$.fieldAssignment.config.driftHeld')=1
                     or json_extract(body,'$.fieldReviewPolicy.driftHeld')=1
                     or json_extract(body,'$.driftReviewHeld')=1)"""
            args = []
        found = (json.loads(raw) for raw, in db.execute(f"""select body from mes.decisions
            where json_extract(body,'$.fieldAssignment.key')=?
            and json_extract(body,'$.decisionSourceRun') is null and {predicate}
            order by at,id""", (key, *args)))
        item = next((row for row in found if overdue or _charged(row)), None)
        if item:
            history = item.get("overrideHistory") or []
            return dict(type="overdue_audit" if overdue else "field_pass_miss",
                        gate=dict(reviewAllNormal=True, reason=reason), modelId=model,
                        time=changed_at(history, item.get("time")),
                        decisionId=item["decisionId"], runId=item.get("runId"), rowId=item.get("rowId"),
                        lineDecisionId=item["decisionId"] if item.get("source") == "api" else None)
    return None


def model_stop(project, model, state):
    """A stored evaluation or rule change cannot cancel a stop from a different cohort."""
    from . import decision_records, store

    if not model or "project_dir" not in project:
        return
    directory = store.v2_dir(project)
    if not (directory / decision_records.FILE).is_file():
        return
    with decision_records.connection(directory) as db:
        field_reviews.ensure_current(db, project, state)
        rows = db.execute("select body from mes.field_stops where model=?", (model,))
        return stop_reason((json.loads(r[0]) for r in rows), store.miss_rate_target(state), time.time())


def check_release(project, model, state):
    if reason := model_stop(project, model, state):
        from .errors import ApiV2Error
        from .decision_reasons import MESSAGES
        raise ApiV2Error(409, "limitation_changed", MESSAGES[reason])


def permission(config, field, *, at=None):
    misses = field["missed"] + field.get("_otherMisses", 0)
    defects = field["caught"] + misses
    bound = upper95(misses, defects)
    verified = bound is not None and bound <= config["target"]
    reason = config["baseReason"]
    if reason in (None, "miss_bound_exceeded", "independent_defect_missed"):
        # Only evidence clears this reason. Neither the starting mode nor a manager's exception or release does.
        reason = None if verified else "miss_bound_exceeded"
    stop = stop_reason((field, *field.get("_otherStops", ())), config["target"], time.time() if at is None else at)
    if stop:
        reason = stop
    if config.get("version") != 2 or config.get("inputsKnown") is False:
        reason = "unverifiable_inputs"
    reentry = reentry_facts(config, field)
    # A fresh cohort cannot clear an earlier rule's stop. Keep its corrective action visible.
    if reentry_pending(reentry) and not stop and reason != "unverifiable_inputs":
        reason = REENTRY_REASON
    if config.get("designationMismatch"):
        reason = "model_not_designated"
    # Only evidence opens the gate. No approval does: neither a manager's exception or release, nor the starting
    # mode, nor an older run recipe that still carries one (exception_policy).
    if config.get("storedPassHeld") and reason is None:
        reason = "stored_evaluation_required"
    # The drift watch only holds: it fills an empty reason and never replaces or clears another one.
    if config.get("driftHeld") and reason is None:
        reason = DRIFT_HOLD
    if config.get("watchHeld") and reason is None:
        reason = config["watchHeld"]
    # The two numbers of the bound mix units on purpose (every miss by itself, catches by part). Whoever shows a count
    # takes the ones that name their unit.
    return dict(independentDefects=defects, independentMisses=misses, missRateUpper95=bound,
                caughtParts=field["caught"], missedRecords=field["missed"],
                missedRecordsOfOtherRules=field.get("_otherMisses", 0),
                missUnknownRecords=field.get("missUnknown", 0),
                additionalZeroMissDefectsNeeded=needed(misses, defects, config["target"]) if reason in (None, "miss_bound_exceeded") else None,
                reason=reason, **({"reentryEvidence": reentry} if reentry else {}), reviewAllNormal=bool(reason), autoOkOverride=None,
                verified=verified and not reason, closedAgainReason="confirmed_pass_miss" if reason in MISS_STOPS else None)


def reentry_pending(fresh):
    return bool(fresh and (fresh["missed"] or fresh["additionalZeroMissDefectsNeeded"] or not fresh["confirmedGood"]))


def requires_new_review(assignment):
    """A stricter stop may be displayed, but never carry a verdict during re-entry."""
    return (assignment["stream"] == "audit" or assignment["reason"] == REENTRY_REASON
            or reentry_pending(assignment.get("reentryEvidence")))


def reentry_facts(config, field):
    at = config.get("reentryAt")
    if at is None:
        return None
    fresh = field.get("reentryEvidence") or {}
    if fresh.get("since") != at:
        fresh = dict(since=at, caught=0, missed=0, confirmedGood=0)
    misses, defects = fresh["missed"], fresh["missed"] + fresh["caught"]
    return dict(fresh, missRateUpper95=upper95(misses, defects),
                additionalZeroMissDefectsNeeded=needed(misses, defects, config["target"]))


def authority(gate):
    if gate["reviewAllNormal"]:
        return "held"
    if gate["verified"]:
        return "verified"
    return "manager_release" if gate["autoOkOverride"] else "unverified_pass"


def fingerprint(data):
    with Image.open(io.BytesIO(data)) as image:
        pixels = list(image.convert("L").resize((9, 8), Image.Resampling.LANCZOS).getdata())
    bits = sum((pixels[y*9+x] > pixels[y*9+x+1]) << (y*8+x) for y in range(8) for x in range(8))
    return f"{bits:016x}"


@lru_cache(maxsize=1024)
def _names_a_model(key):
    try:
        named = json.loads(key)
    except ValueError:
        return False
    return isinstance(named, list) and bool(named) and says(named[0])


_odd = set()   # the records whose sample assignment the log named: once each, and not without end


def assigned(item):
    """The sample assignment (``fieldAssignment``) of a record or of a judged photo, empty when there is none. One of
    another form than any version writes says nothing about the photo: it is no evidence. The one rule for that is
    ``complete``, also for a pass (``decision_records.legible``)."""
    found = item.get("fieldAssignment")
    if found is None or complete(found):
        return found or {}
    name = item.get("decisionId") or item.get("id")
    if name not in _odd and len(_odd) < 100:
        _odd.add(name)
        logging.getLogger(__name__).warning(
            "The sample assignment of the record %s cannot be interpreted: it counts as no evidence", name)
    return {}


def audited(item):
    """Was the photo drawn to be judged without the answer of the model? The word alone decides: when the rest of the
    assignment is damaged the answer stays hidden, although the record is no evidence."""
    found = item.get("fieldAssignment")
    return isinstance(found, dict) and found.get("stream") == "audit"


_COUNTED = frozenset(("stream", "bundle", "group", "excluded", "wouldPass"))   # what ``summarize`` reads of every one
# Every stream a version drew a photo into: the first three since the first version (2026-12-03), the last since 2026-12-12.
_STREAMS = ("audit", "held", "unsampled", REJECTED_STREAM)


# What the count reads of some only, since a later version began to write it, and what the versions write there: whether the
# unit is only as good as the photo, what the model said and was let do, how a reject was drawn, and an input taken back.
_FLAGS = ("approximate", "automaticPass", "newBundle", "rejected", "sampled", "withdrawn",
          "config.dense", "config.driftHeld", "config.goodOnly")
# A text, or empty: why the photo was held, what let it pass, and why the drift watch did not vouch for its input.
_TEXTS = ("reason", "passAuthority", "config.watchHeld")


def _number(value):
    return type(value) in (int, float)


def _optional(found, name, absent=True):
    """The value at ``name`` where it is there, and ``absent`` where it is not."""
    where, _, inner = name.rpartition(".")
    return (found[where] if where else found).get(inner, absent)


def complete(found):
    """Does an assignment say what every version wrote into one (all of ``_COUNTED``, the key of its sample, which names the
    model, and the settings it was drawn with), and is the rest that is counted what they write there? The one rule: a
    pass that carries another one is held until a person decides again (``decision_records.legible``), and it is no
    evidence (``assigned``). ``group`` is the unit as the operator named it, in any form, or null."""
    return (isinstance(found, dict) and isinstance(found.get("config"), dict) and bool(found["config"])
            and isinstance(found.get("key"), str) and _names_a_model(found["key"])
            and _COUNTED <= found.keys() and isinstance(found["stream"], str) and found["stream"] in _STREAMS
            and says(found["bundle"]) and isinstance(found["group"], str | None)
            and all(type(found[name]) is bool for name in ("excluded", "wouldPass"))
            and isinstance(found.get("linkedBundles", []), list) and all(map(says, found.get("linkedBundles", [])))
            and all(type(_optional(found, name)) is bool for name in _FLAGS)
            and all(_number(found.get(name, 0)) for name in ("assignedAt", "receivedAt"))
            and all(found.get(name) is None or _number(found[name]) for name in ("auditDeadline", "photoScore"))
            and all((text := _optional(found, name, None)) is None or says(text) for name in _TEXTS)
            and isinstance(found.get("reentryEvidence"), dict | None))


def _type(name):
    return f"json_type(body,'$.fieldAssignment.{name}')"


# The same for a query over ``mes.decisions``: an assignment that is there and is not ``complete``. (Every scored photo has
# one, so it is asked of all the records and stays in SQL.)
ODD_ASSIGNMENT = f"""(coalesce(json_type(body,'$.fieldAssignment'),'null')!='null' and (
    json_type(body,'$.fieldAssignment')!='object' or {_type('config')} is not 'object'
    or json_extract(body,'$.fieldAssignment.config')='{{}}'
    or case when {_type('key')} is 'text' then
        case when json_valid(json_extract(body,'$.fieldAssignment.key'))
             then {blank("json_extract(body,'$.fieldAssignment.key')", "$[0]")} else 1 end else 1 end
    or {_type('stream')} is not 'text' or json_extract(body,'$.fieldAssignment.stream') not in {_STREAMS}
    or {blank("body", "$.fieldAssignment.bundle")} or coalesce({_type('group')},'') not in ('text','null')
    or coalesce({_type('excluded')},'') not in ('true','false') or coalesce({_type('wouldPass')},'') not in ('true','false')
    or coalesce({_type('linkedBundles')},'array')!='array'
    or exists(select 1 from json_each(body,'$.fieldAssignment.linkedBundles') where type!='text' or trim(value,{BLANK})='')
    or coalesce({_type('assignedAt')},'real') not in ('integer','real')
    or coalesce({_type('receivedAt')},'real') not in ('integer','real')
    or {" or ".join(f"coalesce({_type(name)},'true') not in ('true','false')" for name in _FLAGS)}
    or {" or ".join(f"coalesce({_type(name)},'null') not in ('integer','real','null')" for name in ("auditDeadline", "photoScore"))}
    or {" or ".join(f"coalesce({_type(name)},'null')!='null' and {blank('body', f'$.fieldAssignment.{name}')}"
                    for name in _TEXTS)}
    or coalesce({_type('reentryEvidence')},'null') not in ('object','null')))"""


def countable(a):
    """Can an ``assigned`` one be counted? One that is there says all that is counted (``complete``)."""
    return complete(a)


def assignments(db, key):
    """The records of one sample that can be counted (``countable``). Another one stops none of them."""
    return (item for item in _assignments(db, key) if countable(assigned(item)))


def _assignments(db, key):
    """What the evidence reads of every record of a rule. Whatever ``missed_defect`` asks of a record is here too, so the
    excerpt and the whole record give one answer (a boolean stays one: SQLite would hand it over as a number)."""
    return (json.loads(row[0]) for row in db.execute(f"""select json_object(
        'fieldAssignment',json_extract(body,'$.fieldAssignment'),
        'overrideHistory',json_extract(body,'$.overrideHistory'),
        'driftReviewHeld',coalesce(json_extract(body,'$.driftReviewHeld'),json_extract(body,'$.fieldReviewPolicy.driftHeld'),0),
        'photoHash',json_extract(body,'$.photoHash'),
        'humanVerdict',json_extract(body,'$.humanVerdict'),
        'unsupportedGood',{UNSUPPORTED_GOOD},
        'decisionSourceRun',json_extract(body,'$.decisionSourceRun'),
        'carriedDecision',json_extract(body,'$.carriedDecision'),
        'runId',json_extract(body,'$.runId'),'rowId',json_extract(body,'$.rowId'),
        'needsSecondCheck',c.check_id is not null and c.agreed_at is null,
        'secondCheckedAt',c.agreed_at,'secondOpinions',json_extract(body,'$.secondOpinions'),'decisionId',id,
        'regionHistory',json_extract(body,'$.regionHistory'),'regionDecisions',json_extract(body,'$.regionDecisions'),
        'initialCarriedDecision',json_extract(body,'$.initialCarriedDecision'),'legacyState',json_extract(body,'$.legacyState'),
        'sourceDecisionChanged',json_extract(body,'$.sourceDecisionChanged'),
        'sorting',case json_type(body,'$.sorting') when 'true' then json('true') end,
        'modelWouldPass',case json_type(body,'$.modelWouldPass') when 'true' then json('true') when 'false' then json('false') end,
        'wouldPass',case json_type(body,'$.wouldPass') when 'true' then json('true') when 'false' then json('false') end,
        'modelVerdict',json_extract(body,'$.modelVerdict'),
        'initialReasons',json_extract(body,'$.initialReasons'),'reasons',json_extract(body,'$.reasons'),
        'source',json_extract(body,'$.source'),'capture',json_extract(body,'$.capture'),'initialVerdict',json_extract(body,'$.initialVerdict'))
        from mes.decisions left join mes.field_checks as c on c.check_id=id
        where json_extract(body,'$.fieldAssignment.key') is not null and json_extract(body,'$.fieldAssignment.key')=?
        order by at,id""", (key,)))


def photo_score(result, spec):
    if spec["task"] in ("detection", "segmentation"):
        regions = result.get("boxes" if spec["task"] == "detection" else "regions") or []
        return max((region["confidence"] for region in regions), default=0.)
    return result.get("score") if result.get("score") is not None else result.get("confidence")


def would_pass(result, spec):
    if spec["task"] in ("detection", "segmentation"):
        from .verdict import detection_verdict
        regions = result.get("boxes" if spec["task"] == "detection" else "regions", [])
        return detection_verdict(regions, spec["policy"]["reviewThreshold"]) == "OK"
    from .inspection import held_model_good
    return result.get("verdict") == "OK" or held_model_good(result, spec)


def score_valid(result, spec):
    from .anomaly import valid_score
    if spec["task"] in ("detection", "segmentation"):
        regions = result.get("boxes" if spec["task"] == "detection" else "regions")
        return (isinstance(regions, list) and not result.get("processingError")
                and not result.get("truncated") and all(valid_score(r.get("confidence")) for r in regions))
    if spec["task"] == "classification" and result.get("prediction") not in spec["classes"]:
        return False
    score = result.get("score") if result.get("score") is not None else result.get("confidence")
    return valid_score(score) and not result.get("processingError")


def _bundle_size(db, key, bundle):
    row = db.execute("select n from mes.field_bundle_size where key=? and bundle=?", (key, bundle)).fetchone()
    return row[0] if row else 0


def _hex(value):
    return isinstance(value, str) and re.fullmatch("[0-9a-f]+", value) is not None


def _linkable(a):
    """Can a new photo take over the draw of this earlier one? It is a unit of its own otherwise."""
    return (countable(assigned(dict(fieldAssignment=a))) and _hex(a.get("seed")) and len(a["seed"]) % 2 == 0
            and isinstance(a.get("percent"), (int, float)))


def _matching_bundles(db, key, digest, group, scope, visual, approximate):
    """Keep the earliest exact match for each bundle, then the earliest visual match.

    Returns the matches and the visually matched bundles that are already full (BUNDLE_PHOTO_CAP)."""
    matches = {}
    full = set()
    # An OR over two different expressions made SQLite read all decisions for
    # this key, even when the photo had no explicit group. Search both indexes.
    for _, _, raw in db.execute("""select at,id,json_extract(body,'$.fieldAssignment') from mes.decisions
        where json_extract(body,'$.fieldAssignment.key')=? and json_extract(body,'$.photoHash')=?
        union all select at,id,json_extract(body,'$.fieldAssignment') from mes.decisions
        where json_extract(body,'$.fieldAssignment.key')=? and json_extract(body,'$.fieldAssignment.group')=?
        order by at,id""", (key, digest, key, group)):
        if _linkable(assignment := json.loads(raw)):
            matches.setdefault(assignment["bundle"], assignment)
    if visual and (scope == "line" or approximate):
        candidates = db.execute("""select json_extract(body,'$.fieldAssignment.visual'),
            json_extract(body,'$.fieldAssignment.bundle'),id from mes.decisions
            where json_extract(body,'$.fieldAssignment.key')=? and json_extract(body,'$.fieldAssignment.scope')=?
            and (? or json_extract(body,'$.fieldAssignment.group') is null or json_extract(body,'$.fieldAssignment.approximate')=1)
            and (? != 'line' or at >= strftime('%Y-%m-%dT%H:%M:%S','now','-24 hours')) order by at,id""",
            (key, scope, scope == "line" and approximate, scope))
        fingerprint_value = int(visual, 16)
        for candidate, bundle, ident in candidates:
            if _hex(candidate) and bundle not in matches and (fingerprint_value ^ int(candidate, 16)).bit_count() <= 4:
                if _bundle_size(db, key, bundle) >= BUNDLE_PHOTO_CAP:
                    full.add(bundle)
                    continue
                raw, = db.execute("select json_extract(body,'$.fieldAssignment') from mes.decisions where id=?",
                                  (ident,)).fetchone()
                if _linkable(assignment := json.loads(raw)):
                    matches[bundle] = assignment
    return matches, full - matches.keys()


def assign(db, config, digest, group, scope, visual, excluded, would_pass, *, photo_score=None, approximate=None,
           received_at=None, rejected=False, audit=True):
    """Assign one scored photo to a review stream. ``rejected`` means the model rejected the photo by the same rule
    the model report uses; while automatic pass is held such a photo stands as a reject (stream ``rejected``) and
    only a random share of ``percent`` goes to a person (``sampled``). ``audit=False`` (a commissioning request)
    draws no audit sample and samples no reject: the answer is the one an unsampled photo gets.

    The draw belongs to this record. Photos joined by a number or a similar look are one unit of favorable evidence at
    most, but a number can come back on another part, so it never hands on a draw: part 7 of today is drawn although
    part 7 of last week was not. (The resend of a request is answered from its record and never comes here.) Only the
    very same photo keeps the review it was once assigned, so inspecting it again cannot turn that into a pass; that
    an earlier record of it was not drawn excuses it from nothing."""
    key = config["key"]
    approximate = not group if approximate is None else approximate
    previous = None
    gate = permission(config, read(db, key))
    unit = db.execute("select verifiedOpened from mes.field_units where key=?", (key,)).fetchone()
    ever_open = not gate["reviewAllNormal"] or bool(unit and unit[0]) or bool(db.execute(
        f"select 1 from mes.decisions where json_extract(body,'$.fieldAssignment.key')=? and {_OPENED} limit 1",
        (key,)).fetchone())
    matches, full = _matching_bundles(db, key, digest, group, scope, visual, approximate)
    if matches:
        # The strictest unit names the bundle. A held-period reject names the unit, but no review follows from it.
        priority = {"audit": 0, "held": 1, "unsampled": 2, REJECTED_STREAM: 3}
        previous = min(matches.values(), key=lambda item: priority[item["stream"]])
    bundle = previous["bundle"] if previous else secrets.token_hex(16)
    same = [drawn for raw, in db.execute("""select json_extract(body,'$.fieldAssignment') from mes.decisions
        where json_extract(body,'$.fieldAssignment.key')=? and json_extract(body,'$.photoHash')=?
        and json_extract(body,'$.fieldAssignment.stream') in ('audit','held') order by at,id""", (key, digest))
        if _linkable(drawn := json.loads(raw))]
    inherited = min(same, key=lambda item: item["stream"], default=None)   # an audit before a hold
    seed = inherited["seed"] if inherited else secrets.token_hex(32)
    db.execute("""insert into mes.field_bundle_size(key, bundle, n) values(?,?,1)
        on conflict(key, bundle) do update set n=n+1""", (key, bundle))
    draw = hashlib.blake2b(bytes.fromhex(seed), digest_size=8).hexdigest()
    stream = "held" if not ever_open else "audit" if int(draw, 16)*100 < config["percent"]*2**64 else "unsampled"
    percent = config["percent"]
    if inherited:
        stream, percent = inherited["stream"], inherited["percent"]
    if reentry_pending(gate.get("reentryEvidence")) and not inherited:
        stream = "held"
    if config.get("version") == 2:
        register(db, key, gate["verified"])
    assigned_at = time.time()
    received_at = assigned_at if received_at is None else received_at
    # Inputs already in flight at the designation boundary can finish with a
    # human verdict. Their arrival cannot count toward the new sample.
    if config.get("reentryAt") and received_at < config["reentryAt"]:
        stream = "held"
    sampled = None
    # No hold can replace a mandatory audit with a second, weaker draw. An audit first drawn during
    # another hold is not mandatory yet: such a reject keeps its own draw.
    mandatory = stream == "audit" and (config.get("driftHeld") or (audit and inherited))
    if rejected and not would_pass and gate["reviewAllNormal"] and not mandatory:
        stream, percent = REJECTED_STREAM, config["percent"]
        if not audit:
            sampled = False
        elif digest:
            sampled = reject_sampled(key, digest, percent)
        else:
            photo_draw = hashlib.blake2b(seed.encode(), digest_size=8).hexdigest()
            sampled = int(photo_draw, 16)*100 < percent*2**64
    if not audit and stream == "audit":
        stream = "unsampled"
    excluded |= config.get("designationMismatch", False)
    deadline = assigned_at + 3600 * config.get("pendingHours", 24)
    return dict(key=key, config=config, bundle=bundle, group=group, scope=scope, visual=visual,
                linkedBundles=sorted((matches.keys() | full) - {bundle}), assignedAt=assigned_at, receivedAt=received_at, auditDeadline=deadline if stream == "audit" else None, approximate=approximate, photoScore=photo_score, seed=seed, draw=draw, stream=stream, excluded=excluded, wouldPass=would_pass,
                suspended=gate["reviewAllNormal"], reason=gate["reason"], reentryEvidence=gate.get("reentryEvidence"), passAuthority=authority(gate), automaticPass=bool(would_pass and stream == "unsampled" and not gate["reviewAllNormal"]),
                percent=percent, newBundle=previous is None, rejected=bool(rejected and not would_pass),
                **({"sampled": sampled} if sampled is not None else {}))


def reject_sampled(key, digest, percent):
    """Whether a reject of this photo, made while automatic pass is held, is sampled for a person.

    The draw depends only on the model's policy key and the photo's content: the same photo always draws the same
    way (inspecting it again never re-rolls the sample), and the routing forecast counts exactly the evaluation
    photos the inspection would sample (routing_forecast.routed_counts)."""
    draw = hashlib.blake2b(f"reject-sample\0{key}\0{digest}".encode(), digest_size=8).hexdigest()
    return int(draw, 16)*100 < percent*2**64


def route(model_verdict, assignment, *, held_good=False):
    """The verdict a scored photo takes from its stream, on top of the model's own verdict.

    Returns the fields to update, or None to keep the model's verdict. Held: a pass candidate goes to a person and
    a reject stands (a sampled one goes to a person). Open: an unsampled pass candidate passes, an audit draw goes
    to a person. Nothing here turns a held pass candidate into a pass."""
    stream, suspended = assignment["stream"], assignment["suspended"]
    if stream == REJECTED_STREAM:
        if assignment.get("sampled"):
            return dict(verdict="REVIEW", reason="reject_sample", heldModelGood=False, sampleOf="NG")
        if model_verdict == "NG":
            return dict(verdict="NG", reason=None, heldModelGood=False)
        # Any other verdict in this stream is held like a pass candidate (fail-safe).
    if not suspended and stream == "unsampled":
        return dict(verdict="OK", heldModelGood=False, reason=None) if held_good else None
    reason = assignment["reason"]
    if reason not in AUTHORITY_REASONS:
        if stream == "audit":
            reason = "audit_sample"
        elif stream == "held" and not suspended and assignment.get("newBundle") is False:
            # The project is open, but re-inspecting a held unit cannot change its draw.
            reason = "inherited_review"
        else:
            reason = "pass_candidate_held" if assignment["wouldPass"] else None
    update = dict(verdict="REVIEW", heldModelGood=bool(assignment["wouldPass"] and suspended))
    if reason or model_verdict != "REVIEW":
        update["reason"] = reason or "low_confidence"
    if model_verdict == "NG":
        update["sampleOf"] = "NG"
    return update


def unified_bundles(rows):
    # An explicit LOT or byte-identical photo can link two previously distinct
    # bundles. Replay these links before counting, including on later reverts.
    parents = {}
    aliases = {}
    def root(unit):
        while parents[unit] != unit:
            parents[unit] = parents[parents[unit]]
            unit = parents[unit]
        return unit
    for row in rows:
        a = row["fieldAssignment"]
        unit = a["bundle"]
        parents.setdefault(unit, unit)
        for linked in a.get("linkedBundles", []):
            parents.setdefault(linked, linked)
            parents[root(unit)] = root(linked)
        for tag, value in (("hash", row["photoHash"]), ("group", a["group"])):
            if value:
                other = aliases.setdefault((tag, value), unit)
                parents[root(unit)] = root(other)
    return {unit:root(unit) for unit in parents}


def changed_at(history, fallback=None):
    """When the last readable history entry was made; an entry an earlier version left unreadable says nothing."""
    times = [entry["at"] for entry in history or () if isinstance(entry, dict) and isinstance(entry.get("at"), str)
             and entry["at"]]
    return times[-1] if times else fallback


def _direct(row):
    return row.get("decisionSourceRun") is None and row.get("carriedDecision") is None


def confirmed(row):
    return bool(row.get("overrideHistory") and row.get("humanVerdict") and _direct(row))


def passed_automatically(row):
    """Whether this part was ever answered pass without a person looking at it, for good.

    ``automaticPass`` says what stands now: taking a line answer back (a recall, a changed original) clears it. The
    record's own first answer is kept once and never changed, so it is what a line record is asked. The very first version
    did not write ``automaticPass``: what the model saw as good outside a hold passed there."""
    a = row["fieldAssignment"]
    return bool(a.get("automaticPass", a.get("stream") != "held" and a.get("wouldPass"))
                or (row.get("source") == "api" and row.get("initialVerdict") == "합격"))


def model_passed(row):
    """Whether the model saw the part of this decision record as good, whatever then became of its pass: held, timed out,
    taken back or given. True or False; None when the record cannot tell (a record of an early version, a withdrawn
    prediction)."""
    assignment = assigned(row)
    if assignment.get("withdrawn"):
        return None
    if assignment.get("wouldPass") is True or row.get("wouldPass") is True:
        return True
    if isinstance(row.get("modelWouldPass"), bool):
        return row["modelWouldPass"]
    verdict = row.get("modelVerdict")
    if verdict is None and row.get("source") == "api":
        return False  # the line request ended before the model gave a verdict
    if verdict in ("OK", "NG"):
        return verdict == "OK"
    if isinstance(assignment.get("wouldPass"), bool):
        return assignment["wouldPass"]
    return True if set(row.get("initialReasons") or row.get("reasons") or []) & HELD_REASONS else None


def defect_stands(row):
    """Whether a person found this record's part defective and that still counts: the reading of ``opinions``, which
    says when a defect opinion ends. A record that stands as a person's reject is one in any case. ``row`` says itself
    who agreed with a decision on an inspected photo (``field_reviews``). An entry that no version wrote is read as what
    ``opinions`` says of it: a reject stays one. Where not even that can be read, the record says nothing of the kind: it is
    named, its pass is held and a person is asked (``decision_records.unmatched``). Neither says anything for the model
    (``summarize``)."""
    from . import decision_records
    if row.get("humanVerdict") == "NG":
        return True
    try:
        return opinions.defect_opinion_stands(row, opinions.kept(row))
    except decision_records.ODD:
        decision_records.uninterpreted(row)
        return False


def missed_defect(row):
    """Whether this decision record is a miss: a defect a person found in a part the model saw as good.

    The one meaning of a miss for every screen. ``row`` is one decision record, and every record is a miss of its own:
    a part number, a photo or a similar look never joins two of them. It is one whether the pass was given or held.
    True or False; None when a person found a defect and the record cannot tell what the model saw: that is not "no
    miss", and whoever counts says how many such records there are. A prediction withdrawn later takes no miss back."""
    if not defect_stands(row):
        return False
    return True if assigned(row).get("wouldPass") is True else model_passed(row)


def _history_read(row):
    """Can every entry of what people said on this record be believed (``history_entries``, the one reader of an entry)?"""
    from . import decision_records
    if row.get("source") != "api":
        return decision_records.legible(row)
    history = row.get("overrideHistory") or []
    return isinstance(history, list) and all(of_line(entry, place) for place, entry in enumerate(history, 1))


def _charged(row):
    """A miss that this very record adds to its rule's evidence. A record nobody spoke about repeats another one's
    decision, and that one is charged."""
    return opinions.own_words(row) and missed_defect(row) is True


def _required_photo(a):
    """Does the evidence need a person's word on this photo? None: the assignment (``assigned``) does not say it."""
    if a.get("stream") not in _STREAMS or a["stream"] == "held" and a.get("excluded") not in (True, False):
        return None
    return bool(a["stream"] == "audit" or (a["stream"] == "held" and not a["excluded"])
                or (a["stream"] == REJECTED_STREAM and a.get("sampled") and not a.get("withdrawn")))


def _unknown_and_waiting(item):
    """A photo that waits for a person, whose assignment is there and does not say whether the evidence needs it, counts as
    one that it needs: its inspection stays until somebody has decided it. (A pass whose assignment is not ``complete``
    waits as well: ``decision_records.legible``.)"""
    return _required_photo(assigned(item)) is None and (
        item.get("verdict") == "재검" or item.get("verdict") == "합격" and not complete(item.get("fieldAssignment")))


def pending_archives(project, run_ids):
    """Archive hides ordinary work, never a required sample. Second opinions use their own queue."""
    from . import decision_records, photo_pages, store

    directory = store.v2_dir(project)
    if not run_ids or not (directory / decision_records.FILE).is_file():
        return set()
    with photo_pages.connection(project) as db:
        retired = {mid for mid, in db.execute("select id from jobs where json_extract(body,'$.deletedAt') is not null")}
    pending = set()
    with decision_records.connection(directory) as db:
        for run in run_ids:
            # ``json_object``: an assignment that is a text or a number stays one.
            rows = db.execute(f"""select json_object('modelId',json_extract(body,'$.modelId'),'verdict',json_extract(body,'$.verdict'),
                    'decisionId',id,'fieldAssignment',json_extract(body,'$.fieldAssignment'),
                    'decisionSourceRun',json_extract(body,'$.decisionSourceRun'),'carriedDecision',json_extract(body,'$.carriedDecision'))
                from mes.decisions where id>=? and id<? and json_extract(body,'$.trial') is not 1
                    and coalesce(json_type(body,'$.fieldAssignment'),'null')!='null'
                    and (json_extract(body,'$.verdict')='재검' or json_extract(body,'$.verdict')='합격' and {ODD_ASSIGNMENT})""",
                              (run + "-", run + "."))
            if any(item["modelId"] not in retired and (
                    _unknown_and_waiting(item) or _direct(item) and _required_photo(assigned(item)))
                   for item in (json.loads(raw) for raw, in rows)):
                pending.add(run)
    return pending


def pending_run_review(db, run_id, state):
    """Retain the originals for incomplete evidence, including earlier models in a watch.

    A plain automatic reject contributes nothing until someone confirms it voluntarily.
    It does not by itself oblige an inspector to review the run. Random samples do.
    """
    from . import decision_records

    # The decision primary key is "<run>-<photo>". Bound the lookup to this
    # run, including old records without the separate runId field.
    for body, in db.execute("""select body from mes.decisions where id>=? and id<?
            and coalesce(json_type(body,'$.fieldAssignment'),'null')!='null'""", (run_id + "-", run_id + ".")):
        item = json.loads(body)
        if item.get("trial") or state.get("jobs", {}).get(item.get("modelId"), {}).get("deletedAt"):
            continue
        if _unknown_and_waiting(item):
            return True
        if not _direct(item):
            continue
        if confirmed(item):
            if decision_records.needs_second_check(item, state):
                return True
        elif _required_photo(assigned(item)):
            return True
    return False


def _deleted_review(db, model, key, field, state):
    """Explain an unreachable review without changing the original counts or deadlines."""
    archives = state.get("archivedInspections", {})
    if not archives:
        return False

    def deleted(run):
        return bool(run and archives.get(run, {}).get("deletedAt"))

    if deleted((field.get("waitingForReview") or {}).get("runId")):
        return True
    audits = any(s.get("pendingDeadline") is not None for s in [field, *field.get("_otherStops", [])])
    if audits:
        pending = db.execute("""select json_extract(body,'$.runId') from mes.decisions
            where json_extract(body,'$.modelId')=? and json_extract(body,'$.fieldAssignment.stream')='audit'
            and json_extract(body,'$.humanVerdict') is null
            and json_extract(body,'$.decisionSourceRun') is null
            and json_extract(body,'$.carriedDecision') is null""", (model,))
        # (A good that its own record does not support waits like one nobody has given.)
        unsupported = db.execute(f"""select json_extract(body,'$.runId') from mes.decisions
            where json_extract(body,'$.fieldAssignment.key')=? and {_REQUIRES_REPLAY}
            and json_extract(body,'$.fieldAssignment.stream')='audit' and {UNSUPPORTED_GOOD}""", (key,))
        if any(deleted(run) for rows in (pending, unsupported) for run, in rows):
            return True
    if audits or field.get("secondChecksPending"):
        # A later change in the two-person policy may cover an older decision.
        checks = db.execute("""select json_extract(d.body,'$.runId') from mes.field_checks c
            join mes.decisions d on d.id=c.check_id where c.agreed_at is null
            and json_extract(c.rule,'$[0]')=? and (c.rule=? or json_extract(d.body,'$.fieldAssignment.stream')='audit')""",
                            (model, key))
        return any(deleted(run) for run, in checks)
    return False


def _counts_as_evidence(row):
    # A partial receipt cannot add a catch or a verified good part. Do not erase
    # a miss already charged to this rule when repairing its favorable counts.
    return _direct(row) or (_charged(row) and (not row.get("decisionSourceRun") or passed_automatically(row)))


def summarize(rows, *, complete_good=False):
    # A carried decision repeats an earlier person's decision on identical
    # evidence. That evidence unit was counted (or excluded) with the original.
    # A held-period reject no person confirmed is not an observation: it neither
    # counts nor waits. Misses are seen in full because every pass candidate is held.
    rows = [row for row in rows if row["fieldAssignment"]["stream"] != REJECTED_STREAM or confirmed(row)]
    canonical = unified_bundles(rows)
    rows = [row for row in rows if _counts_as_evidence(row)]
    totals = empty()
    bundles = {}
    for row in rows:
        a = row["fieldAssignment"]
        bundle = bundles.setdefault(canonical[a["bundle"]], dict(
            approximate=False, excluded=False, passMiss=False, unseen=False, streams={}))
        bundle["approximate"] |= a.get("approximate", not a["group"])
        bundle["excluded"] |= a["excluded"]
        history = row.get("overrideHistory") or []
        if history:
            at = row.get("secondCheckedAt") or changed_at(history if isinstance(history, list) else ())
            if at:
                totals["lastChange"] = max(totals["lastChange"] or at, at)
        truth = row.get("humanVerdict") if history else None
        if truth == "OK" and row.get("unsupportedGood"):
            # The record is a re-check: its history does not support the good (``history_entries.supports_good``). The photo
            # waits for a person like one nobody has looked at. A reject counts, whatever became of its history.
            truth = None
        if a["config"].get("dense") and (a.get("photoScore") is None or type(a.get("wouldPass")) is not bool):
            bundle["excluded"] = True
        miss = _charged(row)
        # A defect in a part of which nobody knows what the model saw: neither a miss nor a catch, and counted as such.
        unknown = bool(history) and missed_defect(row) is None
        if unknown:
            totals["missUnknown"] = totals.get("missUnknown", 0) + 1
            bundle["unknown"] = True
        # What stands in a history that nobody can read could have been a reject too: neither a catch nor a good part.
        if history and not _history_read(row):
            bundle["unknown"] = True
        if miss and truth != "NG":
            truth = None    # people disagree: the part is a miss and still waits for its settlement
        # Pending second opinions never supply favorable evidence. A possible miss
        # is charged immediately and the original audit clock keeps running.
        second = bool(row.get("needsSecondCheck"))
        if second:
            totals["secondChecksPending"] = totals.get("secondChecksPending", 0) + 1
            if not miss:
                truth = None
        # A hold can never provide favorable evidence, even when another stop took precedence.
        # A human interception still charges a miss, including a unit outside the random sample.
        drift = a["config"].get("driftHeld") or row.get("driftReviewHeld")
        if drift:
            bundle["drift"] = True
        # Every miss joins the bound, wherever it was found: in the sample, under any hold, after a recall, or in a
        # pass nobody had drawn. It does not matter whether the photo may supply favorable evidence (``excluded``).
        if miss:
            # One per record. The same number, photo or look joins what speaks for the model, never its misses.
            totals["missed"] += 1
            totals.setdefault("missScores", []).append(a.get("photoScore"))
            bundle["missed"] = True
        passed = miss and (bool(drift) or a["stream"] == "audit" or passed_automatically(row))
        bundle["passMiss"] |= passed
        bundle["unmeasured"] = bundle.get("unmeasured", False) or (passed and a["stream"] != "audit")
        bundle["unseen"] |= a["stream"] == "unsampled" and bool(a.get("wouldPass") or passed_automatically(row))
        b = bundle["streams"].setdefault(a["stream"], dict(good=False, defect=False, missed=0, pending=False))
        b["good"] |= truth == "OK" and not verdicts.capture_unproven(row)
        b["defect"] |= truth == "NG"
        b["missed"] += miss
        b["pending"] |= truth is None or second
        if (truth is None or second) and a["stream"] != "unsampled" and "firstPending" not in bundle:
            bundle["firstPending"] = dict(runId=row.get("runId"), rowId=row.get("rowId"),
                                          decisionId=row.get("decisionId"), **({"secondCheck": True} if second else {}))
        if a["stream"] == "audit":
            deadline = a.get("auditDeadline") or a.get("assignedAt", 0) + 86400
            bundle["auditDeadline"] = min(bundle.get("auditDeadline", deadline), deadline)
            bundle["auditAssigned"] = max(bundle.get("auditAssigned", 0), a.get("assignedAt", 0))

    # Score-ranked review can resolve obvious defects first. Count favorable
    # outcomes only through the completed arrival-order prefix. Misses take
    # effect immediately, including when an earlier review is still pending.
    pending = False
    first_pending = None
    for bundle in bundles.values():
        totals["observedPassMiss"] |= bundle["passMiss"]
        # Outside the random sample a miss has no denominator, so later catches cannot outweigh it here. That holds
        # for this miss whatever else is found: a sampled miss found later must not lift it.
        if bundle["passMiss"] and (bundle["excluded"] or bundle["streams"].get("unsampled", {}).get("missed")
                                   or bundle["unmeasured"]):
            totals["unmeasuredPassMiss"] = True
        if bundle["streams"].get("audit", {}).get("pending"):
            first = totals["pendingDeadline"]
            deadline = bundle["auditDeadline"]
            totals["pendingDeadline"] = deadline if first is None else min(first, deadline)
            totals["pendingSince"] = max(totals.get("pendingSince") or 0, bundle["auditAssigned"])
        missed_part = bundle.get("missed", False)
        if bundle["excluded"]:
            continue
        streams = bundle["streams"]
        totals["approximateUnits"] |= bundle["approximate"]
        if "unsampled" in streams:
            b = streams["unsampled"]
            totals["unsampledConfirmations"] += b["good"] or b["defect"]
            totals["unsampledGood"] += (b["good"] and not b["defect"] and not bundle.get("drift")
                                        and not bundle.get("unknown"))
            totals["unsampledDefects"] += b["defect"]
        eligible = [b for stream,b in streams.items() if stream != "unsampled"]
        pending |= any(b["pending"] for b in eligible)
        first_pending = first_pending or bundle.get("firstPending")
        if "audit" in streams:
            b = streams["audit"]
            totals["auditBundles"] += 1
            totals["auditMissed"] += b["missed"]
            totals["auditPending"] += b["pending"]
            if not bundle.get("drift"):
                totals["auditCaught"] += b["defect"] and not b["missed"] and not bundle.get("unknown")
                totals["auditEligibleCaught"] += (b["defect"] and not b["missed"] and not pending
                                                  and not bundle.get("unknown"))
                totals["auditGood"] += b["good"] and not b["defect"] and not bundle.get("unknown")
        if bundle.get("drift"):
            continue
        defective = any(b["defect"] for b in eligible)
        # A part of which another photo passed without being drawn was not caught. If a number joined two parts here, a
        # catch is lost, which can only hold more; an undrawn photo the model did not pass takes nothing back.
        if defective and not missed_part and not bundle["unseen"] and not bundle.get("unknown"):
            if pending:
                totals["waitingForReview"] = first_pending
            else:
                totals["caught"] += 1
        totals["confirmedGood"] += (
            (not complete_good or not (pending or bundle["unseen"]))
            and any(b["good"] for b in (eligible if complete_good else streams.values())) and not missed_part
            and not bundle.get("unknown")
            and not any(b["defect"] for b in streams.values())
        )
    totals["auditUpper95"] = upper95(totals["auditMissed"], totals["auditEligibleCaught"] + totals["auditMissed"])
    return totals


def summarize_reentry(rows, since):
    # Apply identity links across both periods so replaying an old photo or
    # adding a view of an old part never supplies a new independent bundle.
    # A miss is one whatever part of before the same number once named.
    canonical = unified_bundles(rows)
    before = lambda row: row["fieldAssignment"].get("receivedAt", row["fieldAssignment"].get("assignedAt", 0)) < since
    old = {canonical[row["fieldAssignment"]["bundle"]] for row in rows if before(row)}
    fresh = [row for row in rows if canonical[row["fieldAssignment"]["bundle"]] not in old
             or (not before(row) and _charged(row))]
    summary = summarize(fresh, complete_good=True)
    return dict(since=since, **{k: summary[k] for k in ("caught", "missed", "confirmedGood")})


def register(db, key, verified):
    row = db.execute("select verifiedOpened from mes.field_units where key=?", (key,)).fetchone()
    if row is None or (verified and not row[0]):
        db.execute("insert into mes.field_units values(?,?) on conflict(key) do update set "
                   "verifiedOpened=max(verifiedOpened,excluded.verifiedOpened)", (key, int(verified)))


def persist_policy(db, config, totals):
    at = time.time()
    gate = permission(config, totals, at=at)
    db.execute("insert or replace into mes.field_policy values(?,?,?,?)",
               (config["key"], json.dumps(config), at, json.dumps(gate)))
    register(db, config["key"], gate["verified"])
    return gate


def change_target(project, state):
    from . import decision_records, store
    directory = store.v2_dir(project)
    if not (directory / decision_records.FILE).is_file():
        return []
    with decision_records.connection(directory) as db:
        db.execute("begin immediate")
        sync_reviews(db, state)
        for key, saved in db.execute("select key,config from mes.field_policy").fetchall():
            persist_policy(db, current_controls(json.loads(saved), state, stream=drift_watch.ANY_INPUT),
                           read(db, key))
        return [row[0] for row in db.execute("""select id from mes.decisions
            where json_extract(body,'$.fieldAssignment.automaticPass')=1 order by at,id""")]


def _recount(db, key, since):
    rows = list(assignments(db, key))
    totals = summarize(rows)
    if since:
        totals["reentryEvidence"] = summarize_reentry(rows, since)
    return totals


def _pending_only(db, item, previous, since):
    # summarize() drops unconfirmed held-period rejects before linking bundles.
    # In a re-entry period even such a link can invalidate a fresh observation.
    if previous or since:
        return False
    a = item["fieldAssignment"]
    if a["stream"] == REJECTED_STREAM:
        return not confirmed(item)
    # With only ordinary unreviewed held inputs there are no confirmations,
    # exclusions, deadlines or stops to merge. Only approximateUnits can change.
    return a["stream"] == "held" and not db.execute(
        f"select 1 from mes.decisions where json_extract(body,'$.fieldAssignment.key')=? and {_REQUIRES_REPLAY} limit 1",
        (a["key"],)).fetchone()


def recount_withdrawals(db, affected):
    """One recount per changed rule, without emitting an operator or line event.

    Rebuild every changed summary before evaluating cross-rule stops. A withdrawal
    can remove a favorable confirmation or make a previous miss unmeasurable.
    """
    models = set()
    for key, fallback in affected.items():
        models.add(json.loads(key)[0])
        config = db.execute("select config from mes.field_policy where key=?", (key,)).fetchone()
        since = (json.loads(config[0]) if config else fallback).get("reentryAt")
        totals = _recount(db, key, since)
        db.execute("insert or replace into mes.field_summary values(?,?)", (key, json.dumps(totals)))
    for model in models:
        policies = db.execute("""select key,config from mes.field_policy
                                 where json_extract(key,'$[0]')=?""", (model,)).fetchall()
        for key, raw in policies:
            persist_policy(db, json.loads(raw), read(db, key))


def recount_unsupported(db):
    """At each start: the stored count of a rule is made again when it holds a person's good that its own record does not
    support, or one whose assignment is no evidence. What damaged the record wrote no count."""
    recount_withdrawals(db, {key: {} for key, in db.execute(f"""select distinct json_extract(body,'$.fieldAssignment.key')
        from mes.decisions where {_REQUIRES_REPLAY} and json_type(body,'$.fieldAssignment.key')='text'
        and json_extract(body,'$.humanVerdict')='OK' and ({UNSUPPORTED_GOOD} or {ODD_ASSIGNMENT})""").fetchall()
        if _names_a_model(key)})


def refresh(db, item, previous, *, reviewed_at=None):
    a = item["fieldAssignment"]
    from .calibration import refresh_safety
    refresh_safety(db, item)
    before = read(db, a["key"])
    # Derived stops never belong to this rule's persisted counts.
    others = {name: before.pop(name) for name in ("_otherStops", "_otherMisses") if name in before}
    config = item.get("fieldReviewPolicy") or a["config"]
    since = config.get("reentryAt")
    # An unconfirmed new bundle at the tail cannot change the completed prefix.
    # Most production inputs after opening never receive a human revision.
    # A new bundle linked to a full one is not a tail: it merges with that group in the count (linkedBundles).
    append = (not previous and a.get("newBundle") and not a.get("linkedBundles") and not item.get("overrideHistory")
              and _direct(item)
              and not db.execute("select 1 from mes.decisions where (at,id)>(?,?) limit 1",
                                 (item["time"], item["decisionId"])).fetchone())
    if ((append and (not since or (before.get("reentryEvidence") or {}).get("since") == since))
            or _pending_only(db, item, previous, since)):
        totals = dict(before)
        if a["stream"] == "audit":
            first = totals.get("pendingDeadline")
            deadline = a.get("auditDeadline") or a.get("assignedAt", 0) + 86400
            totals["pendingDeadline"] = deadline if first is None else min(first, deadline)
            totals["pendingSince"] = max(totals.get("pendingSince") or 0, a.get("assignedAt", 0))
        if not a["excluded"] and a["stream"] != REJECTED_STREAM:
            totals["approximateUnits"] |= a.get("approximate", not a["group"])
            totals["auditBundles"] += a["stream"] == "audit"
            totals["auditPending"] += a["stream"] == "audit"
    else:
        totals = _recount(db, a["key"], since)
    db.execute("insert or replace into mes.field_summary values(?,?)", (a["key"], json.dumps(totals)))
    totals.update(others)
    before.update(others)
    new_miss = _charged(item) and not _charged(previous) and not item.get("decisionSourceRun")
    now = persist_policy(db, config, totals) if config.get("version") == 2 else permission(config, totals)
    prior = permission(config, before)
    # Recompute the cached policy of related rules when their cross-rule hold changes.
    # Decisions always consult the live stop view, including as deadlines expire.
    deadline = "pendingDeadline"
    if (before.get(deadline) != totals.get(deadline) or before.get("pendingSince") != totals.get("pendingSince")
            or before.get("observedPassMiss")
            or totals.get("observedPassMiss")
            or before.get("missScores") != totals.get("missScores")):
        model = json.loads(a["key"])[0]
        policies = db.execute("""select key,config from mes.field_policy
            where key!=? and json_extract(key,'$[0]')=?""", (a["key"], model)).fetchall()
        for key, raw in policies:
            persist_policy(db, json.loads(raw), read(db, key))
    opened = not now["reviewAllNormal"] and prior["reviewAllNormal"]
    if opened and not item.get("fieldOpenedAt"):
        at = totals["lastChange"] or item["time"]
        db.execute("update mes.decisions set body=json_set(body,'$.fieldOpenedAt',?) where id=?",
                   (at, item["decisionId"]))
    closed = now["reviewAllNormal"] and not prior["reviewAllNormal"]
    kinds = ["field_gate_opened"] if opened else []
    if closed or (new_miss and (a["stream"] == "audit" or (a["config"].get("goodOnly") and passed_automatically(item))
                                or a["config"].get("driftHeld") or item.get("driftReviewHeld"))):
        kinds.append("field_pass_miss" if new_miss else "field_gate_closed")
    if kinds:
        at = reviewed_at or changed_at(item.get("overrideHistory"), item["time"])
        unverified = (config["goodOnly"] and config["mode"] == "pass_while_unverified"
                      and not prior["verified"] and not prior["reviewAllNormal"] and not prior["reason"])
        first_miss = ("field_pass_miss" in kinds and unverified and not before["observedPassMiss"]
                      and not db.execute("select 1 from mes.field_notices where key=? "
                                         "and json_extract(body,'$.goodOnlyFirstMiss')=1 limit 1",
                                         (a["key"],)).fetchone())
        row_id = item.get("rowId")
        for kind in kinds:
            event = dict(type=kind, time=at, modelId=item["modelId"], decisionId=item["decisionId"],
                         runId=item.get("runId"), rowId=str(row_id) if row_id is not None else None,
                         lineDecisionId=item["decisionId"] if item.get("source") == "api" else None,
                         goodOnlyUnverified=unverified,
                         goodOnlyFirstMiss=kind == "field_pass_miss" and first_miss,
                         gate=now, previousGate=prior)
            body = json.dumps(event)
            db.execute("insert into mes.field_notices(key,body) values(?,?)", (a["key"], body))
            db.execute("insert into mes.outbox(body) select ? where exists(select 1 from mes.hook)", (body,))


def apply(project, model_id, state, facts):
    from . import decision_records, store
    from .approval_revision import previewing
    config = configuration(model_id, facts, state)
    if not config or "project_dir" not in project:
        return facts
    directory = store.v2_dir(project)
    # Frozen run recipes pin the scorer and cutoff. Authority is always current.
    if (directory / "catalog.sqlite").is_file():
        state = store.metadata(project)[0]
        config = current_controls(config, state, stream=drift_watch.ANY_INPUT)
    config["inputsKnown"] = excluded_inputs(project, model_id)[2]
    with decision_records.connection(directory) as db:
        field_reviews.ensure_current(db, project, state)
        field = read(db, config["key"])
        if "waitingForReview" not in field:
            waiting = summarize(assignments(db, config["key"]))["waitingForReview"]
            field["waitingForReview"] = waiting
            if not previewing.get():   # a preview of the assistant opens the ledger to read only
                db.execute("""update mes.field_summary set body=json_set(body,'$.waitingForReview',json(?))
                              where key=? and json_type(body,'$.waitingForReview') is null""",
                           (json.dumps(waiting), config["key"]))
        gate = permission(config, field)
        if _deleted_review(db, model_id, config["key"], field, state):
            field["deletedReview"] = True
        field.pop("_otherStops", None)
        field.pop("_otherMisses", None)
        if not previewing.get():   # the next ordinary read registers it
            register(db, config["key"], gate["verified"])
        registered, opened = db.execute("select count(*),coalesce(sum(verifiedOpened),0) from mes.field_units").fetchone()
        notice = db.execute("select body from mes.field_notices where key=? order by id desc limit 1",
                            (config["key"],)).fetchone()
    gate.update(registeredUnits=registered, verifiedOpenedUnits=opened)
    if gate["reviewAllNormal"] and notice and gate["reason"] not in (*MODEL_STOPS, "unverifiable_inputs"):
        kind = json.loads(notice[0])["type"]
        if kind != "field_gate_opened":
            gate["closedAgainReason"] = kind
    return dict(facts, fieldConfig=config, fieldEvidence=field, missRateTarget=config["target"]) | gate


def excluded_inputs(project, model_id):
    from . import model_manifests
    from .errors import ApiV2Error
    try:
        frozen = model_manifests.model_state(project, model_id)
        photos = frozen["photos"]
    except ApiV2Error as exc:
        if exc.status != 404:
            return set(), set(), False
        frozen = {}
        photos = {}
    except (OSError, ValueError):
        return set(), set(), False
    # All frozen splits are excluded from prospective field evidence.
    inputs = list(photos.values())
    if not inputs and project.get("task") == "anomaly":
        recipe = Path(project["models_dir"]) / model_id / "patchcore-input.json"
        if recipe.is_file() and not recipe.is_symlink():
            try:
                saved = json.loads(recipe.read_text(encoding="utf-8"))
                paths = [Path(name) for name in saved.get("paths", [])]
                # Older anomaly recipes reference the content-addressed photos.json
                # frozen before training. Verify the directory digest and train set.
                family = Path(project["project_dir"]).resolve() / "v2" / "family-inputs"
                if paths and all(p.is_relative_to(family) and len(p.relative_to(family).parts) >= 2 for p in paths):
                    snapshot = family / paths[0].relative_to(family).parts[0]
                    manifest = snapshot / "photos.json"
                    if not snapshot.is_symlink() and manifest.is_file() and not manifest.is_symlink():
                        payload = manifest.read_bytes()
                        if snapshot.name == "anomaly-v2-" + hashlib.sha256(payload).hexdigest():
                            frozen_rows = json.loads(payload)
                            train = {snapshot / r["file"] for r in frozen_rows if r["split"] == "train" and r["label"] == "good"}
                            if train == set(paths):
                                inputs = frozen_rows
            except (OSError, ValueError, KeyError, TypeError):
                return set(), set(), False
    groups = {p[k] for p in inputs for k in ("partId", "groupKey") if p.get(k)}
    hashes = {p["sha256"] for p in inputs if p.get("sha256")}
    for reuse in frozen.get("priorFieldEvidence", []):
        hashes.update(reuse["hashes"])
        groups.update(reuse["groups"])
    known = bool(inputs) and all(re.fullmatch(r"[a-f0-9]{64}", p.get("sha256") or "") for p in inputs)
    inherited = frozen.get("inheritedInputs")
    if inherited:
        known = known and inherited["known"]
        hashes.update(inherited.get("hashes", []))
        groups.update(inherited.get("groups", []))
    return hashes, groups, known


def prior_field_inputs(project, photos):
    """Freeze all known aliases of a previously confirmed bundle reused by training."""
    from . import decision_records, store
    directory = store.v2_dir(project)
    if not (directory / decision_records.FILE).is_file():
        return []
    hashes = {p["sha256"] for p in photos}
    groups = {p[k] for p in photos for k in ("partId", "groupKey") if p.get(k)}
    reused = []
    with decision_records.connection(directory) as db:
        for key, in db.execute("""select distinct json_extract(body,'$.fieldAssignment.key') as key
                                  from mes.decisions where json_type(body,'$.fieldAssignment.key')='text' order by key"""):
            rows = list(assignments(db, key))
            units = unified_bundles(rows)
            by_unit = {}
            for row in rows:
                a = row["fieldAssignment"]
                members = by_unit.setdefault(units[a["bundle"]], [])
                members.append(row)
            for unit, members in by_unit.items():
                if not any(r["humanVerdict"] and r["overrideHistory"] and not r["decisionSourceRun"]
                           and not r["fieldAssignment"]["excluded"] for r in members):
                    continue
                digests = {r["photoHash"] for r in members if r["photoHash"]}
                ids = {r["fieldAssignment"]["group"] for r in members if r["fieldAssignment"]["group"]}
                if digests & hashes or ids & groups:
                    reused.append(dict(key=key, bundle=unit, hashes=sorted(digests), groups=sorted(ids)))
    return reused
