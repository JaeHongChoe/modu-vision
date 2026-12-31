"""Prospective evidence for one immutable model, normal label and pass cutoff."""
import hashlib
import io
import json
import logging
import re
import secrets
import time
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path
from typing import get_args

from PIL import Image

from backend import release_gate
from backend.engine import training_files
from . import designation, drift_watch, field_links, field_reviews, field_tally, inspection_region, opinions, reject_samples, review_claims, shared_cards, store, stored_values, verdicts
from .field_reviews import sync as sync_reviews
from .inspection_writes import prediction_write
from .history_entries import BLANK, UNSUPPORTED_GOOD, blank, of_line, says
from .sequential_gate import needed, upper95
from .verdict import UNSCORED

DEFAULT_GOOD_ONLY_MODE = "hold_until_verified"
DEFAULT_AUDIT_PERCENT = 5
# A bundle gathers photos that look alike (a coarse visual match) and draws its review stream once for all of them.
# Left unbounded, a group of dozens of similar photos is audited or passed as a whole, so one draw decides a large share of
# the sample. A visually matched bundle therefore takes at most this many photos; the next photo of the group starts a new
# bundle with its own draw. The new bundle is linked to the full one (``field_links``): the evidence still counts the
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
                "pass_candidate_held", "inspection_region_changed", "inspection_region_hidden", "line_pass_not_released",
                "learning_check_failed"}
# Reasons that describe the pass authority itself; any other hold reason is replaced by the photo's own reason.
MISS_STOPS = ("confirmed_pass_miss", "unmeasured_pass_miss")
MODEL_STOPS = (*MISS_STOPS, "overdue_audit")
CHECK_RUNNING = "evidence_check_running"
RELEASE_HOLD = release_gate.AUTOMATIC_PASS_CODE   # the reason of a gate; a photo it holds says ``pass_candidate_held``
AUTHORITY_REASONS = (*MODEL_STOPS, "label_added_after_training", CHECK_RUNNING, *DRIFT_REASONS, "unverifiable_inputs", REENTRY_REASON,
                     "model_not_designated")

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
    field_links.schema(db)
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
    reject_samples.schema(db)
    # calibration.sampled_rejects checks the suspension threshold on each draw.
    db.execute("""create index if not exists mes.field_checked_rejects on decisions(
        json_extract(body,'$.modelId')) where json_extract(body,'$.fieldAssignment.rejected')=1
        and json_extract(body,'$.humanVerdict') in ('OK','NG')""")
    from . import explanation_access
    explanation_access.schema(db)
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
    db.execute("drop index if exists mes.field_unnamed")   # of a development version: a record that is no JSON stopped it
    db.execute(f"create index if not exists mes.field_no_model on decisions(id) where {stored_values.UNASSIGNED}")
    db.execute(f"""create index if not exists mes.field_no_rule on decisions(json_extract(body,'$.modelId')) where {_UNNAMED}""")
    db.execute("""create table if not exists mes.field_behind(
        key text not null, id text not null, missed integer not null, primary key(key,id)) without rowid""")
    field_tally.schema(db)
    _restore_direct_counts(db)
    _recount_stored_evidence(db)


def _restore_direct_counts(db):
    """Repair previously cached favorable counts once, including re-entry, without replaying events."""
    db.execute("create table if not exists mes.field_repairs(name text primary key)")
    if db.execute("select 1 from mes.field_repairs where name='direct_counts'").fetchone():
        return
    db.execute("savepoint direct_counts")
    try:
        if not db.execute("select 1 from mes.decisions limit 1").fetchone():
            db.execute("insert or ignore into mes.field_repairs values('unit_receipts')")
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


# Raise the name with every change of what is counted: the stored figures are then rebuilt once more.
RECOUNT_REASON = "stored_evidence_without_uncalibrated_credit"
RECOUNT_REPORTED = RECOUNT_REASON + "_reported"


def removed_credits(db):
    """One receipt per project and upgrade. Missing supporting records leave both numbers unknown."""
    return db.execute("select confirmed_good,caught from mes.field_credit_recounts where reason=?",
                      (RECOUNT_REASON,)).fetchone()


def _recount_stored_evidence(db):
    """Once, on upgrade: rebuild every stored summary from its decision records and close a gate that no longer holds.

    A stored summary must always equal a fresh recount of the same records. Summaries written before the group cap, or
    by the incremental shortcut that skipped a recount for a photo linked to a full group, may differ; so do those that
    left out the links of unanswered rejects or a waiting pass candidate outside the sample, or that counted an answer on
    a line record first answered with a reject. The recount
    replaces them; a gate that was open only on the stored figures is closed (its photos go to review) and counted in
    ``mes.field_recounts`` for the administrator."""
    db.execute("create table if not exists mes.field_repairs(name text primary key)")
    if db.execute("select 1 from mes.field_repairs where name=?", (RECOUNT_REASON,)).fetchone():
        return
    db.execute("savepoint recount_stored")
    try:
        if db.execute("insert or ignore into mes.field_repairs values(?)", (RECOUNT_REASON,)).rowcount:
            from . import evidence_check

            db.execute("""create table if not exists mes.field_credit_recounts(
                reason text primary key, confirmed_good integer, caught integer)""")
            keys = evidence_check.keys(db)
            old = {key: json.loads(raw) for key, raw in db.execute("select key,body from mes.field_summary")}
            # Look before replacing the parts: a deleted decision would otherwise look like a withdrawn credit.
            missing = bool(db.execute("""select 1 from mes.field_tally_rows as r
                left join mes.decisions as d on d.id=r.id where d.id is null limit 1""").fetchone())
            missing |= any(not db.execute("""select 1 from mes.decisions indexed by field_records
                where json_extract(body,'$.fieldAssignment.key') is not null
                and json_extract(body,'$.fieldAssignment.key')=? limit 1""", (key,)).fetchone() for key in old)
            if keys:
                configs = {key: json.loads(raw) for key, raw in db.execute("select key,config from mes.field_policy")
                           if key in keys}
                before = {key: not held_on_evidence(permission(config, read(db, key))) for key, config in configs.items()}
                # Even when startup batches later changes, this receipt needs the new count in this savepoint.
                token = _together.set(False)
                try:
                    recount_withdrawals(db, {key: configs.get(key) for key in keys})
                finally:
                    _together.reset(token)
                closed = sum(opened and held_on_evidence(permission(configs[key], read(db, key)))
                             for key, opened in before.items())
                db.execute("insert into mes.field_recounts values(?,?,?,?)", (time.time(), len(keys), closed, RECOUNT_REASON))
            # Sum losses per rule: a gain under another cutoff cannot cancel the removal.
            removed = [0, 0]
            for key, raw in db.execute("select key,body from mes.field_summary"):
                new = json.loads(raw)
                for i, name in enumerate(("confirmedGood", "caught")):
                    prior = old.get(key, {}).get(name)
                    if type(prior) is not int:
                        missing = True
                    else:
                        removed[i] += max(0, prior - new[name])
            good, caught = (None, None) if missing else removed
            db.execute("insert or replace into mes.field_credit_recounts values(?,?,?)",
                       (RECOUNT_REASON, good, caught))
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
    if cutoff is None or facts.get("reason") in UNSCORED:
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
            if at < deadline:
                shared_cards.until(since - CLOCK_SLACK)   # from then on the clock agrees with the draw
            return "overdue_audit"
        if deadline is not None:
            shared_cards.until(deadline)   # a page that is kept says no longer than this that the sample is in time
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
                     or json_extract(body,'$.fieldAssignment.passWithheld')=1
                     or json_extract(body,'$.initialVerdict')='합격'
                     or json_extract(body,'$.fieldAssignment.config.driftHeld')=1
                     or json_extract(body,'$.fieldReviewPolicy.driftHeld')=1
                     or json_extract(body,'$.driftReviewHeld')=1
                     or json_extract(body,'$.%s') is not null)""" % verdicts.CAPTURE_FIELD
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
        stop = stop_reason((json.loads(r[0]) for r in rows), store.miss_rate_target(state), time.time())
        return stop or (CHECK_RUNNING if field_reviews.recounting(db) else None)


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
    return hold_for_release(dict(
                independentDefects=defects, independentMisses=misses, missRateUpper95=bound,
                caughtParts=field["caught"], missedRecords=field["missed"],
                missedRecordsOfOtherRules=field.get("_otherMisses", 0),
                missUnknownRecords=field.get("missUnknown", 0),
                additionalZeroMissDefectsNeeded=needed(misses, defects, config["target"]) if reason in (None, "miss_bound_exceeded") else None,
                reason=reason, **({"reentryEvidence": reentry} if reentry else {}), reviewAllNormal=bool(reason), autoOkOverride=None,
                verified=verified and not reason, closedAgainReason="confirmed_pass_miss" if reason in MISS_STOPS else None))


def hold_for_release(gate):
    """While this release opens no automatic pass, a gate that nothing else holds is held for that: asked after every
    other reason, it fills an empty one and never replaces one that a person can act on."""
    if release_gate.automatic_pass() or gate.get("reviewAllNormal") or gate.get("reason"):
        return gate
    return dict(gate, reason=RELEASE_HOLD, reviewAllNormal=True, verified=False, autoOkOverride=None,
                additionalZeroMissDefectsNeeded=None)


def notice_now(event):
    """A stored notice of this ledger as it is told now, to the receiver outside and on 오늘. What an earlier version opened is
    closed while this release opens no automatic pass: a notice that calls the gate open names that hold, and one about an
    opening says beside it that it is history. No notice says how much evidence was still missing."""
    from . import release_answers

    gate = event.get("gate")
    if release_answers.closed() and isinstance(gate, dict) and not gate.get("reviewAllNormal"):
        before = event.get("previousGate")
        event = dict(event, gate=hold_for_release(dict(gate, reason=None)),
                     previousGate=hold_for_release(before) if isinstance(before, dict) else before)
        if event.get("type") == "field_gate_opened":
            event.update(history=True, message=release_gate.AUTOMATIC_PASS_MESSAGE)
    return release_answers.public(event)


def held_by_release_only(gate):
    """Is this gate (or the assignment made by it) held by the release lock and by nothing else?"""
    return gate.get("reason") == RELEASE_HOLD


def held_on_evidence(gate):
    """Would the gate be held without the release lock? What the stored evidence says, for a question about it."""
    return bool(gate["reviewAllNormal"]) and not held_by_release_only(gate)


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
    if not isinstance(key, str):
        return False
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
# unit is only as good as the photo, what the model said and was let do, whether its files are the ones that judged, how a
# reject was drawn, and an input taken back.
_FLAGS = ("approximate", "automaticPass", "filesUnproven", "newBundle", "passWithheld", "rejected", "sampled", "withdrawn",
          "config.dense", "config.driftHeld", "config.goodOnly")
# A text, or empty: why the photo was held, what let it pass, and why the drift watch did not vouch for its input.
# And the bundle that stood for the group of this one.
_TEXTS = ("reason", "passAuthority", "config.watchHeld", "bundleGroup")
# A number, or absent: when the photo was drawn and received, and how many bundles it matched where not all are named.
_NUMBERS = ("assignedAt", "receivedAt", "linkedBundleCount")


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
            and all(_number(found.get(name, 0)) for name in _NUMBERS)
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
    or {" or ".join(f"coalesce({_type(name)},'real') not in ('integer','real')" for name in _NUMBERS)}
    or {" or ".join(f"coalesce({_type(name)},'true') not in ('true','false')" for name in _FLAGS)}
    or {" or ".join(f"coalesce({_type(name)},'null') not in ('integer','real','null')" for name in ("auditDeadline", "photoScore"))}
    or {" or ".join(f"coalesce({_type(name)},'null')!='null' and {blank('body', f'$.fieldAssignment.{name}')}"
                    for name in _TEXTS)}
    or coalesce({_type('reentryEvidence')},'null') not in ('object','null')))"""


def countable(a):
    """Can an ``assigned`` one be counted? One that is there says all that is counted (``complete``)."""
    return complete(a)


def feared(found):
    """What an assignment that is not ``complete`` still says, and the worst of the rest. It is evidence for nothing
    (``word``: ``assignmentUnread``), but losing it must not make its rule more favorable: a miss a person confirmed keeps
    counting, and a sample that waited keeps waiting, until a person decides the photo again (that decision writes the
    assignment anew: ``decision_records.derive``)."""
    a = found if isinstance(found, dict) else {}
    links, times = a.get("linkedBundles"), [a.get(name) if _number(a.get(name)) else 0 for name in ("assignedAt", "auditDeadline")]
    return dict(
        config=a["config"] if isinstance(a.get("config"), dict) else {}, stream=a["stream"] if a.get("stream") in _STREAMS else "audit",
        bundle=a["bundle"] if says(a.get("bundle")) else None, group=a["group"] if isinstance(a.get("group"), str) else None,
        linkedBundles=[link for link in links if says(link)] if isinstance(links, list) else [],
        bundleGroup=a["bundleGroup"] if says(a.get("bundleGroup")) else None,
        excluded=a.get("excluded") is True, wouldPass=a.get("wouldPass") is not False, automaticPass=True,
        approximate=a.get("approximate") is not False, assignedAt=times[0], auditDeadline=times[1] or None,
        receivedAt=a["receivedAt"] if _number(a.get("receivedAt")) else times[0])


def assignments(db, key, *, include_unread=False):
    """Records of one sample. When grouping whole units, retain damaged links as the gate does."""
    return (row for row in _records(db, key) if include_unread or not row.get("assignmentUnread"))


def _records_of(key, columns):
    """The records of one rule as the count reads them. One whose assignment cannot be read stops none of the others, and is
    read as ``feared``; where it does not even name its rule, it is one of every rule of its model.
    A name that says no model is no rule's: it finds the records that say it and no others."""
    model = json.loads(key)[0] if _names_a_model(key) else None
    return (f"""json_extract(body,'$.fieldAssignment.key') is not null and json_extract(body,'$.fieldAssignment.key')=?
        union all select {columns} where {_UNNAMED} and json_extract(body,'$.modelId')=?
        union all select {columns} where {stored_values.UNASSIGNED} and {_UNNAMED} and ? is not null""", (key, model, model))


def _records(db, key):
    return _assignments(db, *_records_of(key, _READ))


# An assignment that names no rule (``_names_a_model``). A record that is no JSON is none of them, and stops nothing here: this
# is an index too, and a ledger may hold such a record when it is made.
_UNNAMED = f"""case when json_valid(body) then coalesce(json_type(body,'$.fieldAssignment'),'null')!='null' and
    case when {_type('key')} is 'text' then
        case when json_valid(json_extract(body,'$.fieldAssignment.key'))
             then {blank("json_extract(body,'$.fieldAssignment.key')", "$[0]")} else 1 end else 1 end else 0 end"""
_READ = f"""json_object(
        'stored',json_remove(body,'$.regions','$.inputStats','$.overrideHistory','$.fieldAssignment'),
        'fieldAssignment',json_extract(body,'$.fieldAssignment'),
        'overrideHistory',json_extract(body,'$.overrideHistory'),
        'driftReviewHeld',coalesce(json_extract(body,'$.driftReviewHeld'),json_extract(body,'$.fieldReviewPolicy.driftHeld'),0),
        'initialVerdict',coalesce(json_extract(body,'$.initialVerdict'),json_extract(body,'$.verdict')),
        'photoHash',json_extract(body,'$.photoHash'),
        'humanVerdict',json_extract(body,'$.humanVerdict'),'verdict',json_extract(body,'$.verdict'),{verdicts.CAPTURE_FIELDS},
        'unsupportedGood',{UNSUPPORTED_GOOD},
        'decisionSourceRun',json_extract(body,'$.decisionSourceRun'),
        'carriedDecision',json_extract(body,'$.carriedDecision'),
        'runId',json_extract(body,'$.runId'),'rowId',json_extract(body,'$.rowId'),
        'needsSecondCheck',c.check_id is not null and c.agreed_at is null,
        'secondCheckedAt',c.agreed_at,'decisionId',id,'at',at) as said,at,id
    from mes.decisions left join mes.field_checks as c on c.check_id=id"""


def _assignments(db, where, args):
    linked, known = field_links.kept(db), {}
    for raw, _, _ in db.execute(f"select {_READ} where {where} order by at,id", args):
        row = _assignment(json.loads(raw))
        if linked:   # what the record does not say itself: which group its bundles belong to now
            row["bundleGroups"] = field_links.groups(db, row["fieldAssignment"], known)
        yield row


# What ``missed_defect`` and ``opinions`` ask of a record besides: as they stand there, so the excerpt and the whole record
# give one answer.
_ASKED = (opinions.KEPT, "regionHistory", "regionDecisions", "initialCarriedDecision", "legacyState", "sourceDecisionChanged",
          "sorting", "trial", "modelWouldPass", "wouldPass", "modelVerdict", "initialReasons", "reasons", "name")


def _assignment(row):
    whole = row.pop("stored")
    row.update({name: whole[name] for name in _ASKED if name in whole})
    saved = stored_values.record(whole)
    row["storedUnreadable"] = bool(stored_values.marks(saved) or
                                   saved.get("source") and (not stored_values.named(saved) or row["at"] is None))
    if not complete(found := row["fieldAssignment"]):
        row.update(fieldAssignment=feared(found), assignmentUnread=True)
        if row["fieldAssignment"]["bundle"] is None:
            row["fieldAssignment"]["bundle"] = f"unread:{row['decisionId']}"
    return row


def photo_score(result, spec):
    if spec["task"] in ("detection", "segmentation"):
        regions = result.get("boxes" if spec["task"] == "detection" else "regions") or []
        return max((region["confidence"] for region in regions), default=0.)
    return result.get("score") if result.get("score") is not None else result.get("confidence")


ANSWER = "modelWouldPass"   # of a result, and of the record made of it: did the model call the photo good?


def keep_answer(result):
    """Before a hold that rests on the photo and not on the score takes a good of the model back: note the good. Nothing
    can tell it from an answer of the model afterwards."""
    if result.get("verdict") == "OK" or result.get("heldModelGood"):
        result[ANSWER] = True


def model_answer(result, spec):
    """Did the model call this photo good? Asked once, directly after ``routes._predict``, and kept as ``ANSWER``. Every hold
    after that changes the verdict of the record; the count, the record and the trend read what is kept here."""
    if result.get("processingError"):
        return False
    if spec.get("task") in ("detection", "segmentation") and spec.get("policy") and score_valid(result, spec):
        from .verdict import detection_verdict
        regions = result["boxes" if spec["task"] == "detection" else "regions"]
        return detection_verdict(regions, spec["policy"]["reviewThreshold"]) == "OK"
    from .inspection import held_model_good
    return result.get(ANSWER) is True or result.get("verdict") == "OK" or bool(held_model_good(result, spec))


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
            if _hex(candidate) and bundle not in matches and bundle not in full and (fingerprint_value ^ int(candidate, 16)).bit_count() <= 4:
                if _bundle_size(db, key, bundle) >= BUNDLE_PHOTO_CAP:
                    full.add(bundle)
                    continue
                raw, = db.execute("select json_extract(body,'$.fieldAssignment') from mes.decisions where id=?",
                                  (ident,)).fetchone()
                if _linkable(assignment := json.loads(raw)):
                    matches[bundle] = assignment
    return matches, full - matches.keys()


def _present(db, gate):
    """Only for new answers and the current display. Old passes and gate transitions use permission itself."""
    from . import evidence_check
    # It says more than the release lock.
    if not held_on_evidence(gate) and (evidence_check.running(db) or field_reviews.recounting(db)):
        return dict(gate, reviewAllNormal=True, reason=CHECK_RUNNING, verified=False, autoOkOverride=None,
                    closedAgainReason=None, additionalZeroMissDefectsNeeded=None)
    return gate


def assign(db, config, digest, group, scope, visual, excluded, would_pass, *, photo_score=None, approximate=None,
           received_at=None, rejected=False, audit=True, unproven=False):
    """Assign one scored photo to a review stream. ``rejected`` means the model rejected the photo by the same rule
    the model report uses; while automatic pass is held such a photo stands as a reject (stream ``rejected``) and
    only a random share of ``percent`` goes to a person (``sampled``). ``audit=False`` (a commissioning request)
    draws no audit sample and samples no reject: the answer is the one an unsampled photo gets. ``unproven``: nothing proves
    which files of the model judged the photo (``filesUnproven``).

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
    if would_pass:
        gate = _present(db, gate)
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
    # Which bundles are one is stored once, beside the records: a record that named all of them grew with every photo of its
    # kind before it (R696). It names those that it tied to the group first.
    others = (matches.keys() | full) - {bundle}
    unit_group, tied = field_links.join(db, bundle, others, new=previous is None)
    field_tally.linked(db, key, tied)
    some = sorted(sorted(others, key=lambda one: (one not in tied, one))[:field_links.NAMED])
    deadline = assigned_at + 3600 * config.get("pendingHours", 24)
    return dict(key=key, config=config, bundle=bundle, group=group, scope=scope, visual=visual,
                linkedBundles=some, assignedAt=assigned_at, receivedAt=received_at, auditDeadline=deadline if stream == "audit" else None, approximate=approximate, photoScore=photo_score, seed=seed, draw=draw, stream=stream, excluded=excluded, wouldPass=would_pass,
                suspended=gate["reviewAllNormal"], reason=gate["reason"], reentryEvidence=gate.get("reentryEvidence"), passAuthority=authority(gate), automaticPass=bool(would_pass and stream == "unsampled" and not gate["reviewAllNormal"]),
                percent=percent, newBundle=previous is None, rejected=bool(rejected and not would_pass),
                **({"bundleGroup": unit_group} if unit_group != bundle else {}),
                **({"linkedBundleCount": len(others)} if len(others) > len(some) else {}),
                **({"sampled": sampled} if sampled is not None else {}), **({"filesUnproven": True} if unproven else {}))


def undrawn(project, config, state, would_pass, drift_held=False, *, stream):
    """What ``assign`` finds for a photo that nobody keeps: the gate now, without a sample, a bundle or a record."""
    from . import decision_records, store
    config = current_controls(config, state, stream=stream, enforce_designation=True)
    config["driftHeld"] = drift_held or config["driftHeld"]
    with decision_records.connection(store.v2_dir(project)) as db:
        gate = permission(config, read(db, config["key"]))
        if would_pass:
            gate = _present(db, gate)
    return dict(stream="unsampled", suspended=gate["reviewAllNormal"], reason=gate["reason"], wouldPass=would_pass,
                passAuthority=authority(gate), config=config)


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
        elif assignment["wouldPass"]:
            region = reason == "stored_evaluation_required" and (assignment.get("config") or {}).get("storedPassRegion")
            reason = inspection_region.CHANGED_REASON if region else "pass_candidate_held"
        else:
            reason = None
    update = dict(verdict="REVIEW", heldModelGood=bool(assignment["wouldPass"] and suspended))
    if reason or model_verdict != "REVIEW":
        update["reason"] = reason or "low_confidence"
    if model_verdict == "NG":
        update["sampleOf"] = "NG"
    return update


def unified_bundles(rows):
    # An explicit LOT or byte-identical photo can link two previously distinct
    # bundles. Replay these links before counting, including on later reverts.
    # ``bundleGroups``: what the ledger says of the bundles beside the record (``field_links``).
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
        for linked in (*field_links.named(a), *row.get("bundleGroups", ())):
            parents.setdefault(linked, linked)
            parents[root(unit)] = root(linked)
        for tag, value in (("hash", row["photoHash"]), ("group", a["group"])):
            if value:
                other = aliases.setdefault((tag, value), unit)
                parents[root(unit)] = root(other)
    return {unit:root(unit) for unit in parents}


def changed_at(history, fallback=None):
    """When the last readable history entry was made; an entry an earlier version left unreadable says nothing, nor does a
    history that is no list."""
    times = [entry["at"] for entry in (history if isinstance(history, list) else ()) if isinstance(entry, dict) and isinstance(entry.get("at"), str)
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
    a = _seen(row)
    return bool(a.get("automaticPass", a.get("stream") != "held" and a.get("wouldPass"))
                or (row.get("source") == "api" and row.get("initialVerdict") == "합격"))


def _seen(row):
    """The assignment a record is asked with: ``assigned``, or for the count the worst that an unreadable one says (``feared``)."""
    return row["fieldAssignment"] if row.get("assignmentUnread") else assigned(row)


def model_passed(row):
    """Whether the model saw the part of this decision record as good, whatever then became of its pass: held, timed out,
    taken back or given. True or False; None when the record cannot tell (a record of an early version, a withdrawn
    prediction)."""
    assignment = _seen(row)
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
    return True if set(stored_values.reason_codes(row.get("initialReasons") or row.get("reasons"))) & HELD_REASONS else None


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
    return True if _seen(row).get("wouldPass") is True else model_passed(row)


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


def _held_candidate(a, verdict):
    """A pass candidate outside the sample that went to a person: automatic pass was open before and is held again, or
    the answer was lowered. The draw it got while the gate was open does not say that nobody looks at it. (The very first
    version did not write ``automaticPass``: the verdict alone says then whether the photo waits.)"""
    return bool(a["stream"] == "unsampled" and _answered_good(a)
                and (not a.get("automaticPass", True) or verdict in ("재검", "REVIEW")))


def _required_photo(a, verdict):
    """Does the evidence need a person's word on this photo, whose record says ``verdict`` now? None: the assignment
    (``assigned``) does not say it."""
    if a.get("stream") not in _STREAMS or a["stream"] in ("held", "unsampled") and a.get("excluded") not in (True, False):
        return None
    if a["stream"] == "unsampled" and a.get("wouldPass") not in (True, False):
        return None
    return bool(a["stream"] == "audit" or (a["stream"] == "held" and not a["excluded"])
                or (_held_candidate(a, verdict) and not a["excluded"])
                or (a["stream"] == REJECTED_STREAM and a.get("sampled") and not a.get("withdrawn")))


def _unknown_and_waiting(item):
    """A photo that waits for a person, whose assignment is there and does not say whether the evidence needs it, counts as
    one that it needs: its inspection stays until somebody has decided it. (A pass whose assignment is not ``complete``
    waits as well: ``decision_records.legible``.)"""
    return not reject_samples.drawn(item) and _required_photo(assigned(item), item.get("verdict")) is None and (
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
                    'rejectSample',json_extract(body,'$.rejectSample'),
                    'decisionSourceRun',json_extract(body,'$.decisionSourceRun'),'carriedDecision',json_extract(body,'$.carriedDecision'))
                from mes.decisions where id>=? and id<? and json_extract(body,'$.trial') is not 1
                    and (coalesce(json_type(body,'$.fieldAssignment'),'null')!='null' or ({reject_samples.DRAWN}))
                    and (json_extract(body,'$.verdict')='재검' or json_extract(body,'$.verdict')='합격' and {ODD_ASSIGNMENT})""",
                              (run + "-", run + "."))
            if any((not stored_values.named(item) or item["modelId"] not in retired) and (
                    _unknown_and_waiting(item) or _direct(item) and (reject_samples.drawn(item) or _required_photo(assigned(item), item["verdict"])))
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
    for body, in db.execute(f"""select body from mes.decisions where id>=? and id<?
            and (coalesce(json_type(body,'$.fieldAssignment'),'null')!='null' or ({reject_samples.DRAWN}))""", (run_id + "-", run_id + ".")):
        item = json.loads(body)
        if item.get("trial") is True or (stored_values.named(item)
                and state.get("jobs", {}).get(item["modelId"], {}).get("deletedAt")):
            continue
        if _unknown_and_waiting(item):
            return True
        if not _direct(item):
            continue
        if confirmed(item):
            if decision_records.needs_second_check(item, state):
                return True
        elif reject_samples.drawn(item) or _required_photo(assigned(item), item.get("verdict")):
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


def _answered_good(assignment):
    """What the model answered for this photo: good, whatever became of that answer (a hold, a withheld or a lowered pass). The
    one place where the count asks for it; every rule about a good answer that did not go out starts here."""
    return bool(assignment["wouldPass"])


def _deleted_second_checks(db, model, state):
    """How many photos of deleted inspections one person passed that wait for a second person now. Nobody can confirm
    them there: with the two-person check on they are the cause the operation page names."""
    from . import decision_records

    runs = [run for run, entry in state.get("archivedInspections", {}).items() if entry.get("deletedAt")]
    if not runs or not review_claims.checking(state):
        return 0
    rows = db.execute("""select d.body from json_each(?) as r cross join mes.decisions d
                          on d.id>r.value||'-' and d.id<r.value||'.' where json_valid(d.body)
                          and json_extract(d.body,'$.humanVerdict')='OK' and json_extract(d.body,'$.modelId')=?
                          and coalesce(json_extract(d.body,'$.trial'),0)=0""", (json.dumps(runs), model))
    items = (decision_records.record_recovery.readable(body) for body, in rows)
    return sum(item is not None and decision_records.pass_held(item, state) == [decision_records.SECOND_CHECK_PENDING]
               for item in items)


def _counts_as_evidence(row):
    # A partial receipt cannot add a catch or a verified good part. Do not erase
    # a miss already charged to this rule when repairing its favorable counts.
    return _direct(row) or (_charged(row) and (not row.get("decisionSourceRun") or passed_automatically(row)))


def _model_passed(assignment):
    """The model passed this input by itself, whether or not the line was given that pass (``line_answers.not_passed``)."""
    return assignment.get("automaticPass", True) or bool(assignment.get("passWithheld"))   # (the very first version did not say it)


def hold_new_label(assignment, reason):
    """The label arrived between the draw and the final check. Retain
    the score and its rule, but never count this draw as favorable."""
    if assignment and reason == "label_added_after_training":
        assignment.update(suspended=True, passAuthority="held", reason=reason,
                          config=dict(assignment["config"], baseReason=reason))


def withheld(assignment, given):
    """The answer that went out, on the assignment: ``given``: it was the model's own pass. A pass the model gave
    (``assign``) and a later hold took back is noted, so that a defect a person finds in the part is a miss of that pass."""
    if assignment.get("automaticPass") and not given:
        assignment["passWithheld"] = True
    assignment["automaticPass"] = given


def word(row):
    """What the count reads of one record: ``seen``: the rule has it, and it links the photos of its unit; ``counts``: it is an
    observation, and its decision is its own (``_counts_as_evidence``). ``truth``: what a person said, where it is evidence;
    ``waits``: a person is still to say it. ``good``: it is a good and favorable evidence. ``miss``: it is a miss, one of its
    own whatever photos share its unit, with the ``score`` the model gave (``_charged``). ``missUnknown``: a person found a
    defect and nothing says what the model saw. ``barred``: its unit gives nothing favorable. ``unseen``: the photo
    was not drawn for a person. ``unmeasured``: a miss of a pass outside the sample. Every reader of the count asks here for it and
    for the rest: ``summarize`` and the parts (``field_tally``)."""
    a = row["fieldAssignment"]
    history = row.get("overrideHistory") or []
    truth = row.get("humanVerdict") if history else None
    if truth == "OK" and (row.get("unsupportedGood") or row.get("assignmentUnread")):
        # The record is a re-check: its history does not support the good (``history_entries.supports_good``), or its
        # assignment cannot be read. The photo waits for a person like one nobody has looked at. A reject counts,
        # whatever became of its history.
        truth = None
    miss = _charged(row)
    if miss and truth != "NG":
        truth = None    # people disagree: the part is a miss and still waits for its settlement
    # Pending second opinions never supply favorable evidence. A possible miss
    # is charged immediately and the original audit clock keeps running.
    second = bool(row.get("needsSecondCheck"))
    if second and not miss:
        truth = None
    # A defect in a part of which nobody knows what the model saw: neither a miss nor a catch, and counted as such.
    miss_unknown = bool(history) and missed_defect(row) is None
    # What stands in a history that nobody can read could have been a reject too: neither a catch nor a good part.
    unread = miss_unknown or bool(history) and not _history_read(row)
    # A hold can never provide favorable evidence, even when another stop took precedence.
    # A human interception still charges a miss, including a unit outside the random sample.
    # The same holds for a defect on a line photo that nothing ties to its part: it may be the defect of another one.
    drift = bool(a["config"].get("driftHeld") or row.get("driftReviewHeld") or row.get("assignmentUnread")
                 or (truth == "NG" or miss) and verdicts.capture_unproven(row))
    # The files of the model changed around this photo, and nothing proves that the ones it is named after judged it: no
    # evidence for them, and a miss all the same.
    added = "label_added_after_training"
    # A valid photo score can survive a failed calibration. It still charges a miss, but cannot
    # earn a catch or a confirmed good, even after a review replaces the displayed reason.
    held = (drift or a["config"].get("baseReason") in (
                added, "calibration_processing_failed", "insufficient_good_score_variation")
            or a.get("reason") == added
            or bool(a.get("filesUnproven") or row.get("storedUnreadable") or stored_values.marks(row)))
    audit = a["stream"] == "audit"
    given = passed_automatically(row)
    passed = miss and (drift or audit or given or a["stream"] != "held" and _model_passed(a))
    return dict(
        # A held-period reject no person confirmed neither counts nor waits. It still shows which photos are of one part.
        seen=True, counts=_counts_as_evidence(row) and (a["stream"] != REJECTED_STREAM or miss or confirmed(row)),
        stream=a["stream"],
        # A person passed it, and nothing proves that the photo shows the part they passed: reviewed, no favorable evidence.
        truth=truth, good=truth == "OK" and not verdicts.capture_unproven(row), miss=miss, second=second,
        score=field_tally.instant(a.get("photoScore")) if miss else None, missUnknown=miss_unknown,
        # Outside the sample an automatic pass waits for nobody, and a defect found on one is a pass miss (``passMiss``). It is
        # no reason to forget a candidate that a person has to look at, nor its defect.
        waits=(truth is None or second) and (a["stream"] != "unsampled" or _held_candidate(a, row.get("verdict"))),
        # The line was told reject: a person's answer is a found defect or an over-detection opinion, and in this release
        # neither opens automatic pass. A miss is charged like any other.
        barred=held or unread or verdicts.rejected_first(row),
        excluded=bool(a["excluded"] or a["config"].get("dense") and (
            a.get("photoScore") is None or type(a.get("wouldPass")) is not bool)),
        approximate=bool(a.get("approximate", not a["group"])),
        passMiss=passed, unmeasured=passed and not audit,
        unseen=a["stream"] == "unsampled",
        deadline=field_tally.instant(a.get("auditDeadline") or a.get("assignedAt", 0) + 86400) if audit else None,
        assigned=field_tally.instant(a.get("assignedAt", 0)) if audit else None,
        changed=(row.get("secondCheckedAt") or changed_at(history) or None) if history else None)


def returned_for(reasons):
    """Why a photo waits again, by the reasons of its record: the word that its inspection has for it (``verdicts.waits_for``),
    or None when nothing sent it back, as on a photo that nobody has judged."""
    from .inspection_contract import ReturnedFor

    return next((code for code in stored_values.reason_codes(reasons) if code in get_args(ReturnedFor)), None)


def summarize(rows, *, complete_good=False, counted=None):
    """The count of a rule from all its records, in the order of their arrival: the definition. ``field_tally`` keeps it
    by its parts, and is compared with this at every start."""
    # A carried decision repeats an earlier person's decision on identical
    # evidence. That evidence unit was counted (or excluded) with the original.
    # Misses are seen in full because every pass candidate is held.
    rows = [(row, word(row)) for row in rows]
    canonical = unified_bundles(row for row, _ in rows)
    totals = empty()
    bundles = {}
    for row, said in rows:
        if not said["counts"]:
            continue
        bundle = bundles.setdefault(canonical[row["fieldAssignment"]["bundle"]], dict(
            approximate=False, excluded=False, passMiss=False, unmeasured=False, unseen=False, barred=False, miss=False, streams={}))
        for name in ("approximate", "excluded", "passMiss", "unmeasured", "unseen", "barred", "miss"):
            bundle[name] |= said[name]
        if said["changed"]:
            totals["lastChange"] = max(totals["lastChange"] or said["changed"], said["changed"])
        if said["second"]:
            totals["secondChecksPending"] = totals.get("secondChecksPending", 0) + 1
        if said["missUnknown"]:
            totals["missUnknown"] = totals.get("missUnknown", 0) + 1
        # Every miss joins the bound, wherever it was found: in the sample, under any hold, after a recall, or in a
        # pass nobody had drawn. It does not matter whether the photo may supply favorable evidence (``excluded``).
        if said["miss"]:
            # One per record. The same number, photo or look joins what speaks for the model, never its misses.
            totals["missed"] += 1
            totals.setdefault("missScores", []).append(said["score"])
        b = bundle["streams"].setdefault(said["stream"], dict(good=False, defect=False, missed=0, pending=False))
        b["good"] |= said["good"]
        b["defect"] |= said["truth"] == "NG"
        b["missed"] += said["miss"]
        b["pending"] |= said["waits"]
        if said["waits"] and "firstPending" not in bundle:
            bundle["firstPending"] = dict(runId=row.get("runId"), rowId=row.get("rowId"),
                                          decisionId=row.get("decisionId"), returnedFor=returned_for(row.get("reasons")),
                                          **({"secondCheck": True} if said["second"] else {}))
        if said["stream"] == "audit":
            bundle["auditDeadline"] = min(bundle.get("auditDeadline", said["deadline"]), said["deadline"])
            bundle["auditAssigned"] = max(bundle.get("auditAssigned", 0), said["assigned"])

    # Score-ranked review can resolve obvious defects first. Count favorable
    # outcomes only through the completed arrival-order prefix. Misses take
    # effect immediately, including when an earlier review is still pending.
    pending = False
    first_pending = None
    for unit, bundle in bundles.items():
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
        if bundle["excluded"]:
            continue
        streams = bundle["streams"]
        totals["approximateUnits"] |= bundle["approximate"]
        if "unsampled" in streams:
            b = streams["unsampled"]
            totals["unsampledConfirmations"] += b["good"] or b["defect"]
            totals["unsampledGood"] += b["good"] and not b["defect"] and not bundle["barred"]
            totals["unsampledDefects"] += b["defect"]
        eligible = [b for stream,b in streams.items() if stream != "unsampled"]
        pending |= any(b["pending"] for b in streams.values())
        first_pending = first_pending or bundle.get("firstPending")
        if "audit" in streams:
            b = streams["audit"]
            totals["auditBundles"] += 1
            totals["auditMissed"] += b["missed"]
            totals["auditPending"] += b["pending"]
            if not bundle["barred"]:
                totals["auditCaught"] += b["defect"] and not b["missed"]
                totals["auditEligibleCaught"] += b["defect"] and not b["missed"] and not pending
                totals["auditGood"] += b["good"] and not b["defect"]
        if bundle["barred"]:
            continue
        defective = any(b["defect"] for b in eligible)
        # A part of which another photo was not drawn is no catch, whatever the model said of that photo. If a number
        # joined two parts here, a catch is lost, which can only hold more.
        if defective and not bundle["miss"] and not bundle["unseen"]:
            if pending:
                totals["waitingForReview"] = first_pending
                first_pending["heldCaught"] = first_pending.get("heldCaught", 0) + 1
            else:
                totals["caught"] += 1
                if counted is not None:
                    counted.append(unit)
        totals["confirmedGood"] += (
            (not complete_good or not (pending or bundle["unseen"]))
            and any(b["good"] for b in (eligible if complete_good else streams.values())) and not bundle["miss"]
            and not any(b["defect"] for b in streams.values())
        )
    totals["auditUpper95"] = upper95(totals["auditMissed"], totals["auditEligibleCaught"] + totals["auditMissed"])
    return totals


def received_since(rows, since):
    # Apply identity links across both periods so replaying an old photo or
    # adding a view of an old part never supplies a new independent bundle.
    canonical = unified_bundles(rows)
    old = {canonical[row["fieldAssignment"]["bundle"]] for row in rows
           if field_tally._received(row) < since}
    return [row for row in rows if canonical[row["fieldAssignment"]["bundle"]] not in old]


def summarize_reentry(rows, since):
    summary = summarize(received_since(rows, since), complete_good=True)
    # A miss is one whatever part of before the same number once named.
    missed = sum(said["miss"] and said["counts"] for said in (word(row) for row in rows if field_tally._received(row) >= since))
    return dict(since=since, caught=summary["caught"], missed=missed, confirmedGood=summary["confirmedGood"])


def register(db, key, verified):
    """Keep that this rule's evidence has opened automatic pass once. ``assign`` draws the stream of every later photo
    from it, so only a transaction that records a decision may write it (``assign``, ``refresh``; for the records that a
    start wrote, its end: ``finish``, by ``_announce``). A policy that is only
    looked at (a screen, a commissioning request, an answer that timed out) or recounted never does."""
    row = db.execute("select verifiedOpened from mes.field_units where key=?", (key,)).fetchone()
    if row is None or (verified and not row[0]):
        db.execute("insert into mes.field_units values(?,?) on conflict(key) do update set "
                   "verifiedOpened=max(verifiedOpened,excluded.verifiedOpened)", (key, int(verified)))


def persist_policy(db, config, totals):
    at = time.time()
    gate = permission(config, totals, at=at)
    db.execute("insert or replace into mes.field_policy values(?,?,?,?)",
               (config["key"], json.dumps(config), at, json.dumps(gate)))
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


def _counting_rows(db, key):
    """Report work within one large rule, including old ledgers that do not yet keep per-unit receipts."""
    progress = _recount_progress.get()
    if not progress:
        yield from _records(db, key)
        return
    # The same selection includes damaged assignments from the outset. The denominator stays fixed.
    count = "count(*) from mes.decisions"
    where, args = _records_of(key, count)
    total = sum(n for n, in db.execute(f"select {count} where {where}", args))
    for done, row in enumerate(_records(db, key), 1):
        yield row
        if done == total or done % field_tally.PROGRESS_EVERY == 0:
            progress.records(done, total)


def _recount(db, key, since):
    """The count of a rule from all its records: what the count is (``summarize``)."""
    return _totals(list(_counting_rows(db, key)), since)


def _totals(rows, since):
    totals = summarize(rows)
    if since:
        totals["reentryEvidence"] = summarize_reentry(rows, since)
    return totals


def _count_again(db, key, since):
    """The same, and its parts are kept from here on (``field_tally``), unless they say something else."""
    from . import evidence_check
    if evidence_check.large(db):
        rows = ((row, word(row)) for row in _counting_rows(db, key))
        progress = _recount_progress.get()
        return field_tally.build(db, key, since, rows, stream=True, progress=progress.groups if progress else None)
    rows = list(_counting_rows(db, key))
    totals = _totals(rows, since)
    if field_tally.build(db, key, since, [(row, word(row)) for row in rows]) != totals:
        logging.getLogger(__name__).error("The parts of the count of a rule do not give its count: it is counted anew each time")
        field_tally.drop(db, key)
    return totals


def _after_change(db, key, since):
    # An old ledger gets the receipt column filled by the startup comparison (finish), in
    # the same commit as the proof against the whole count. Never build it in a request.
    if not db.execute("select 1 from mes.field_repairs where name='unit_receipts'").fetchone():
        return _recount(db, key, since)
    return _count_again(db, key, since)


def _count_one(db, key, since, identifier, reads=True, *, totals=True):
    """The count after one record of the rule was written: by what this record changes, and anew only where nothing is kept.
    ``reads`` False: the rule had the record until now, and has it no more. ``totals``: ``field_tally.change``.
    """
    def read_again(identifiers):
        return [(row, word(row)) for row in _assignments(db, "id in (select value from json_each(?))", (json.dumps(identifiers),))]

    if not db.execute("select 1 from mes.field_repairs where name='unit_receipts'").fetchone():
        return _recount(db, key, since)
    current = read_again([identifier])
    if not current:   # a removed record may still have a kept row
        row, said = dict(decisionId=identifier), dict(seen=False)
    else:
        (row, said), = current
    if not reads:
        said = dict(said, seen=False)
    return field_tally.change(db, key, since, row, said, read_again, totals=totals) or _count_again(db, key, since)


# Set while a start (or a restore) writes many records: they are counted once at its end (``finish``), and what each of
# them changed is kept in ``mes.field_behind`` with the record.
_together: ContextVar[bool] = ContextVar("field_evidence_together", default=False)
_recount_progress = ContextVar("field_evidence_progress", default=None)


class _RecountProgress:
    """Each rule has its own record and group totals. Never report the rule number as a record count."""
    def __init__(self, report):
        self.report = report
        self.rule = ""
        self.message = None
        self.check_stop = None

    def begin(self, index, label):
        # A small rule may report only its final total, or have no records at all.
        if index > 1 and self.check_stop:
            self.check_stop()
        self.rule = label

    def records(self, done, total):
        self.message = f"{self.rule}판정 기록 {total:,}건 가운데 {done:,}건을 읽었습니다."
        self.report(done, total)

    def groups(self, done, total):
        self.message = f"{self.rule}부품 묶음 {total:,}개 가운데 {done:,}개를 집계했습니다."
        self.report(done, total)


def recount_message():
    current = _recount_progress.get()
    return current.message if current else None


@contextmanager
def together(*, progress=None):
    """Batch changes until ``finish``, except for the upgrade recount and its receipt."""
    token = _together.set(True)
    report = _recount_progress.set(_RecountProgress(progress) if progress else None)
    try:
        yield _recount_progress.get()
    finally:
        _recount_progress.reset(report)
        _together.reset(token)


def _behind(db, key, identifier="", missed=False):
    db.execute("""insert into mes.field_behind values(?,?,?) on conflict(key,id) do update
                  set missed=max(missed,excluded.missed)""", (key, identifier, int(missed)))


def recovered(db):
    """set_aside writes directly, before save() or any of the indexes are available.

    Capture the old membership before an inspection can replace the placeholder.
    Look at unresolved entries even after an interrupted start.
    """
    from . import record_recovery
    for identifier, raw in db.execute("""select d.id,d.body from mes.damaged_decisions x
            join mes.decisions d on d.id=x.id where x.restored is null and json_valid(d.body)"""):
        # SQLite takes a text with a damaged byte for valid JSON. Python cannot read it, and it names no rule.
        item = record_recovery.readable(raw)
        keys = {key for key, in db.execute("""select key from mes.field_tallies t where exists
                (select 1 from mes.field_tally_rows r where r.rule=t.rule and r.id=?)""", (identifier,))}
        if item is not None:
            keys.update(rules_of(db, item.get("fieldAssignment"), item.get("modelId")))
        for key in keys:
            _behind(db, key, identifier)


def _since(db, key, fallback=None):
    config = db.execute("select config from mes.field_policy where key=?", (key,)).fetchone()
    return (json.loads(config[0]) if config else fallback or {}).get("reentryAt")


def recount_withdrawals(db, affected):
    """One recount per changed rule, without emitting an operator or line event. ``affected``: for each rule its settings, or
    ``only_record`` where one record was written and nothing else.

    Rebuild every changed summary before evaluating cross-rule stops. A withdrawal
    can remove a favorable confirmation or make a previous miss unmeasurable.
    """
    if _together.get():
        for key, fallback in affected.items():
            _behind(db, key, ((fallback or {}).get("onlyRecord") or ("",))[0])
        return
    progress = _recount_progress.get()
    for index, (key, fallback) in enumerate(affected.items(), 1):
        if progress:
            progress.begin(index, f"집계 기준 {index:,}/{len(affected):,} · ")
        one = (fallback or {}).get("onlyRecord")
        since = _since(db, key, fallback)
        _keep(db, key, _count_one(db, key, since, *one) if one else _after_change(db, key, since))
    _policies(db, {json.loads(key)[0] for key in affected})


def keep_part(db, key, identifier):
    """The parts of a rule after the count reads something else of this record: their sum is asked after the last record
    (``sum_parts``). Of a rule without parts all is counted then."""
    from . import evidence_check
    if field_tally.totals_kept(db, key):
        _count_one(db, key, _since(db, key), identifier, evidence_check.belongs(db, key, identifier), totals=False)


def recount_records(db, written, *, whole=False):
    """``recount_withdrawals`` where it is known which records changed: ``{rule: the records}``. ``whole``: the rules are counted
    from all their records."""
    if whole or _together.get():
        recount_withdrawals(db, {key: {} for key in written})
        return
    for key, identifiers in written.items():
        for identifier in identifiers:
            keep_part(db, key, identifier)
        since = _since(db, key)
        _keep(db, key, field_tally.totals_of(db, key, since) or _after_change(db, key, since))
    _policies(db, {json.loads(key)[0] for key in written})


def sum_parts(db):
    """The count of every rule after ``keep_part``."""
    changed = set()
    for key, in db.execute("""select key from mes.field_summary union select key from mes.field_tallies
                              union select rule from mes.field_checks""").fetchall():
        if _names_a_model(key):
            since = _since(db, key)
            _save_count(db, key, field_tally.totals_of(db, key, since) or _after_change(db, key, since), changed)
    _policies(db, changed)


def count_with(db, key, others):
    """The count of a rule if it read this of these records: ``{record: what would be another one}``
    (``field_reviews.supposed``)."""
    since, identifiers, said = _since(db, key), sorted(others), []
    for start in range(0, len(identifiers), 500):
        for row in _assignments(db, "id in (select value from json_each(?))", (json.dumps(identifiers[start:start + 500]),)):
            row.update(others[row["decisionId"]])
            said.append((row, word(row)))
    return field_tally.supposed(db, key, since, said) or _totals(
        [row | others.get(row["decisionId"], {}) for row in _records(db, key)], since)


def composed(key, summaries):
    """What ``read`` says of a rule in a ledger with these summaries (``{rule: its count}``)."""
    model, field = json.loads(key)[0], dict(summaries.get(key) or empty())
    rest = {other: count for other, count in summaries.items()
            if other != key and _names_a_model(other) and json.loads(other)[0] == model}
    if others := [count for count in rest.values() if count.get("observedPassMiss") or count.get("pendingDeadline") is not None]:
        field["_otherStops"] = others
    if misses := sum(would_pass_at(score, other, key) for other, count in rest.items() for score in count.get("missScores") or ()):
        field["_otherMisses"] = misses
    return field


def _keep(db, key, totals):
    db.execute("insert or replace into mes.field_summary values(?,?)", (key, json.dumps(totals)))


def _policies(db, models):
    for model in models:
        policies = db.execute("""select key,config from mes.field_policy
                                 where json_extract(key,'$[0]')=?""", (model,)).fetchall()
        for key, raw in policies:
            persist_policy(db, json.loads(raw), read(db, key))


def rules_of(db, found, model):
    """The rules whose count reads a record with this assignment: the one it names, or every one of its model."""
    if found is None:
        return set()
    if isinstance(found, dict) and isinstance(found.get("key"), str) and _names_a_model(found["key"]):
        return {found["key"]}
    return {key for key, in db.execute("select key from mes.field_summary where json_extract(key,'$[0]')=?", (model,))}


def only_record(db, item, rules):
    """For ``recount_withdrawals``: of these rules only the record ``item``, as it is written now, has changed. Its assignment
    may name none (``rules_of``), so that every rule of its model reads it: none of them is counted anew for it."""
    reading = rules_of(db, item.get("fieldAssignment"), item.get("modelId"))
    return {rule: dict(onlyRecord=(item["decisionId"], rule in reading)) for rule in rules}


def recount_record(db, item):
    """What the count reads of this record was written without a decision (``decision_records.save``): only it is counted."""
    recount_withdrawals(db, only_record(db, item, rules_of(db, item.get("fieldAssignment"), item.get("modelId"))))


def finish(db, *, verify=True):
    """Finish the start's own writes before answering. Return the rules that still need a background check."""
    from . import evidence_check
    behind, rebuild = {}, set()
    for key, identifier, missed in db.execute("select key,id,missed from mes.field_behind"):
        if identifier:
            behind.setdefault(key, []).append((identifier, missed))
        else:
            rebuild.add(key)
    keys = set(behind) | rebuild
    if verify:
        keys.update(evidence_check.keys(db))
        db.execute("delete from mes.field_tally_delta")
    # A change to one rule can stop another rule for the same model, also on
    # an inspection-only retry that does not need a new proof.
    prior = keys | {key for key, in db.execute("select key from mes.field_policy") if _names_a_model(key)}
    before = {key: read(db, key) for key in prior}
    current = db.execute("select 1 from mes.field_repairs where name='unit_receipts'").fetchone()
    changed, check = set(), {}
    progress = _recount_progress.get()
    for index, key in enumerate(sorted(keys), 1):
        if progress:
            progress.begin(index, f"판정 반영 후 집계 기준 {index:,}/{len(keys):,} · ")
        since = _since(db, key)
        kept = db.execute("select rule,sums from mes.field_tallies where key=?", (key,)).fetchone()
        if not current or key in rebuild or not kept or not evidence_check.current(kept[1]):
            totals = _count_again(db, key, since)
        else:
            if verify:
                check[key] = kept[0]
            if key not in behind:
                continue
            for identifier, _ in behind[key]:
                totals = _count_one(db, key, since, identifier, evidence_check.belongs(db, key, identifier))
        _save_count(db, key, totals, changed)
    _tell(db, before, changed, behind)
    db.execute("delete from mes.field_behind")
    db.execute("insert or ignore into mes.field_repairs values('unit_receipts')")
    if check and not evidence_check.large(db):
        evidence_check.verify_here(db, check)
        return {}
    return check


def _save_count(db, key, totals, changed):
    stored = db.execute("select body from mes.field_summary where key=?", (key,)).fetchone()
    if stored is None or json.loads(stored[0]) != totals:
        _keep(db, key, totals)
        changed.add(json.loads(key)[0])


def _tell(db, before, changed, behind):
    _policies(db, changed)
    sampled = {}   # the last reject of each model that was drawn for a person, for the question of its automatic reject
    for key, written in behind.items():
        records = {}
        for identifier, missed in written:
            if row := db.execute("select json(body) from mes.decisions where id=? and json_valid(body)", (identifier,)).fetchone():
                records[identifier] = json.loads(row[0]), missed
        whole = [(item, missed) for item, missed in records.values() if countable(assigned(item)) and item["fieldAssignment"]["key"] == key]
        whole.sort(key=lambda entry: (entry[0]["time"], entry[0]["decisionId"]))
        for item, missed in [entry for entry in whole if entry[1]] or whole[-1:]:
            _announce(db, item, before[key], read(db, key), missed=bool(missed))
            before[key] = read(db, key)   # what changed is told once
        sampled.update({item["modelId"]: item for item, _ in whole if item["fieldAssignment"].get("rejected") and item.get("modelId")})
    # A repair can remove evidence with no surviving decision to announce it.
    # For a delayed decision above, before[key] already holds its new count.
    for model in changed:
        for key, raw, gate in db.execute("""select key,config,gate from mes.field_policy
                                           where json_extract(key,'$[0]')=?""", (model,)):
            if key not in before:
                continue
            prior, now = permission(json.loads(raw), before[key]), json.loads(gate)
            if not prior["reviewAllNormal"] and now["reviewAllNormal"]:
                _queue_field_notice(db, key, dict(type="field_gate_closed", time=datetime.now(timezone.utc).isoformat(),
                                                  modelId=model, decisionId="", gate=now, previousGate=prior))
    from .calibration import refresh_safety
    for item in sampled.values():
        refresh_safety(db, item)


recount_unsupported = finish   # (its name while it asked only the rules that hold a good without support)


def refresh(db, item, previous, *, reviewed_at=None):
    a = item["fieldAssignment"]
    key = a["key"]
    new_miss = _charged(item) and not _charged(previous) and not item.get("decisionSourceRun")
    was = previous.get("fieldAssignment")
    others = set() if was is None or complete(was) and was["key"] == key else rules_of(db, was, item.get("modelId")) - {key}
    if _together.get():
        _behind(db, key, item["decisionId"], new_miss)
        for other in others:
            _behind(db, other, item["decisionId"])
        return
    from .calibration import refresh_safety
    refresh_safety(db, item)
    before = read(db, key)
    config = item.get("fieldReviewPolicy") or a["config"]
    _keep(db, key, _count_one(db, key, config.get("reentryAt"), item["decisionId"]))
    if others:   # the record was one of another rule, or its assignment did not say of which
        recount_withdrawals(db, only_record(db, item, others))
    _announce(db, item, before, read(db, key), missed=new_miss, reviewed_at=reviewed_at)


def _announce(db, item, before, totals, *, missed, reviewed_at=None):
    """Store what the rule of ``item`` allows with its new count, and tell what opened or closed with it."""
    a = item["fieldAssignment"]
    config = item.get("fieldReviewPolicy") or a["config"]
    now = persist_policy(db, config, totals) if config.get("version") == 2 else permission(config, totals)
    if config.get("version") == 2:
        register(db, a["key"], now["verified"])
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
            register(db, key, persist_policy(db, json.loads(raw), read(db, key))["verified"])
    opened = not now["reviewAllNormal"] and prior["reviewAllNormal"]
    if opened and not item.get("fieldOpenedAt"):
        at = totals["lastChange"] or item["time"]
        db.execute("update mes.decisions set body=json_set(body,'$.fieldOpenedAt',?) where id=?",
                   (at, item["decisionId"]))
    closed = now["reviewAllNormal"] and not prior["reviewAllNormal"]
    if field_reviews.recounting(db):   # what opens or closes the gate then is the count that is not done: nothing passes
        opened = closed = False
    kinds = ["field_gate_opened"] if opened else []
    # A defect that left as good is told whatever the state of the rule: closed long before, or by the release itself.
    if closed or (missed and (a["stream"] == "audit" or passed_automatically(item)
                              or (a["config"].get("goodOnly") and _model_passed(a))
                              or a["config"].get("driftHeld") or item.get("driftReviewHeld")
                              or verdicts.capture_unproven(item))):
        kinds.append("field_pass_miss" if missed else "field_gate_closed")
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
            _queue_field_notice(db, a["key"], event)


def _queue_field_notice(db, key, event):
    body = json.dumps(event)
    db.execute("insert into mes.field_notices(key,body) values(?,?)", (key, body))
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
    with prediction_write(), decision_records.connection(directory) as db:
        if not previewing.get():   # a preview of the assistant opens the ledger to read only
            field_reviews.ensure_current(db, project, state)
        field = read(db, config["key"])
        if "waitingForReview" not in field:
            waiting = summarize(assignments(db, config["key"]))["waitingForReview"]
            field["waitingForReview"] = waiting
            if not previewing.get():   # a preview of the assistant opens the ledger to read only
                db.execute("""update mes.field_summary set body=json_set(body,'$.waitingForReview',json(?))
                              where key=? and json_type(body,'$.waitingForReview') is null""",
                           (json.dumps(waiting), config["key"]))
        gate = _present(db, permission(config, field))
        if _deleted_review(db, model_id, config["key"], field, state):
            field["deletedReview"] = True
            if waiting := _deleted_second_checks(db, model_id, state):
                field["deletedSecondChecks"] = waiting
        field.pop("_otherStops", None)
        field.pop("_otherMisses", None)
        # What the unit counts would be with this rule in use: shown, never stored (``register``).
        # The keys are only compared, as bytes: one that is not UTF-8 stops no other rule.
        units, own = dict(db.execute("select cast(key as blob),verifiedOpened from mes.field_units")), config["key"].encode()
        units[own] = max(units.get(own, 0), int(gate["verified"]))
        notice = db.execute("select body from mes.field_notices where key=? order by id desc limit 1",
                            (config["key"],)).fetchone()
    gate.update(registeredUnits=len(units), verifiedOpenedUnits=sum(units.values()))
    if held_on_evidence(gate) and notice and gate["reason"] not in (*MODEL_STOPS, CHECK_RUNNING, "unverifiable_inputs"):
        kind = json.loads(notice[0])["type"]
        if kind != "field_gate_opened":
            gate["closedAgainReason"] = kind
    return dict(facts, fieldConfig=config, fieldEvidence=field, missRateTarget=config["target"]) | gate


def _frozen_input(name, family):
    """Where a training photo named by an older anomaly recipe lies in this project, or None.

    The recipe is part of what the model is known by, so a move of the server leaves its paths as they were written.
    The part before ``v2/family-inputs`` is only a place (``training_files``). What is behind it is proven by
    ``excluded_inputs``."""
    path = training_files.present(family.parent.parent, name)
    return path if path and path.is_relative_to(family) and len(path.relative_to(family).parts) > 1 else None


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
                from . import model_description
                names = model_description.training_paths(recipe)
                # Older anomaly recipes reference the content-addressed photos.json
                # frozen before training. Verify the directory digest and train set.
                family = Path(project["project_dir"]).resolve() / "v2" / "family-inputs"
                paths = [_frozen_input(name, family) for name in names]
                if paths and all(paths):
                    snapshot = family / paths[0].relative_to(family).parts[0]
                    manifest = snapshot / "photos.json"
                    if not snapshot.is_symlink() and manifest.is_file() and not manifest.is_symlink():
                        payload = manifest.read_bytes()
                        if snapshot.name == "anomaly-v2-" + hashlib.sha256(payload).hexdigest():
                            frozen_rows = json.loads(payload)
                            train = {snapshot / r["file"] for r in frozen_rows if r["split"] == "train" and r["label"] == "good"}
                            if train == set(paths):
                                inputs = frozen_rows
            except (model_description.Unread, OSError, ValueError, KeyError, TypeError):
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
