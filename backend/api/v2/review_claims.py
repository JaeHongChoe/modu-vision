"""Resolve effective review ownership consistently at every access boundary."""

import hashlib
import json
from collections import deque
from datetime import datetime, timedelta, timezone
from typing import Literal

from pydantic import BaseModel

from .errors import ApiV2Error

CLAIM_TTL = timedelta(minutes=30)


class ExpectedReviewClaim(BaseModel):
    claimedBy: str
    claimedAt: datetime


ClaimGuard = ExpectedReviewClaim | Literal["mine"] | None


def expert_requests(state, photo_id):
    """Pending questions keyed by review item, including an earlier single request."""
    saved = state.get("expertFlags", {}).get(photo_id)
    if saved is None:
        return {}
    if "requests" in saved:
        return saved["requests"]
    return {f"expert/{photo_id}": saved}


def may_confirm(first, actor):
    """The person who made a decision, or asked for one, never confirms it. An unknown first person cannot be
    told apart from the second, so nobody confirms that either. One rule for every two-person check."""
    return bool(first) and first != actor


def needs_label(photo):
    """Same completion rule for the queue and its exclusive editing claim."""
    return not photo.get("reviewed", bool(photo.get("label"))) or bool(photo.get("pendingLabel"))


def reconcile_label_claims(db, state):
    """End only finished editing claims, in the catalogue transaction that saves the label.

    Previously a completed task disappeared from the manager's list but still blocked corrections
    until expiry. Filter that state in old catalogues too, without scanning the whole photo table.
    Expert reviews and independent checks have their own explicit decision events.
    """
    claims = state.get("reviewClaims")
    if not claims:
        return
    photos = state.get("photos")
    if photos is None and state.get("labelClaimsReconciled"):
        return
    for item in tuple(claims):
        kind, _, pid = item.partition("/")
        if kind == "photo":
            if photos is not None:
                photo = photos.get(pid)
            else:
                row = db.execute("SELECT body FROM photos WHERE id=?", (pid,)).fetchone()
                photo = json.loads(row[0]) if row else None
            if photo is None or not needs_label(photo):
                del claims[item]
        elif kind == "proposal":
            from .prelabel import batches_for
            batches = batches_for(db, pid)
            if batches and batches[0].get("confirmedAt"):
                del claims[item]
    if photos is not None:
        state["labelClaimsReconciled"] = True


def require_expected(claim, user, expected: ClaimGuard):
    """A handoff targets a particular assignment, even when the same person took it again."""
    if expected is None:
        return
    if expected == "mine":
        matches = claim.get("owner") == user
    else:
        matches = (claim.get("owner") == expected.claimedBy
                   and datetime.fromisoformat(claim["at"]) == expected.claimedAt)
    if not matches:
        raise ApiV2Error(409, "review_claim_changed", "검토 배정이 바뀌었습니다. 맡은 사람과 시각을 다시 확인하십시오.")


def utc_now():
    return datetime.now(timezone.utc)


def expires_at(claim):
    return datetime.fromisoformat(claim["at"]) + CLAIM_TTL if claim else None


def active_claim(state, item, at=None):
    claim = state.get("reviewClaims", {}).get(item)
    if not isinstance(claim, dict):
        # Legacy claims had no acquisition time and could otherwise block edits forever.
        return {}
    if (at or utc_now()) >= expires_at(claim):
        return {}
    return claim


def second_check_matches(check, key, jid, row):
    """Only a second opinion on this exact affirmative revision can be attributed to a person."""
    if not isinstance(check, dict) or row["event"] != "decision" or not row["decision"]:
        return False
    who, first = check.get("who"), row["actor"]
    if (not isinstance(who, str) or not who.strip() or not first or who == first
            or check.get("action") not in ("agree", "disagree")
            or check.get("kind") != "second" or check.get("source") != "inspection"
            or check.get("id") != key or check.get("item") != key
            or check.get("run") != jid or check.get("photoId") != str(row["pid"])
            or check.get("decision") != row["decision"] or check.get("firstReviewer") != first):
        return False
    try:
        verified = datetime.fromisoformat(check.get("at"))
        original = datetime.fromisoformat(row["at"])
        return verified.tzinfo is not None and original.tzinfo is not None and verified >= original
    except (TypeError, ValueError, OverflowError):
        return False


def second_key(kind, identifier, revision, percent):
    key = f"{kind}/{identifier}/{revision}"
    return key if percent == 100 or int(hashlib.sha256(key.encode()).hexdigest(), 16) % 100 < percent else None


def _instant(text):
    try:
        moment = datetime.fromisoformat(text)
    except (TypeError, ValueError):
        return None
    return moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)


# The last answers of ``percent_trail``, each with a copy of the entries it was read from. A list's identity only
# finds the slot; the answer is used only when that copy equals the history asked about, entry by entry.
_trails = {}
_TRAILS_KEPT = 4


def percent_trail(state):
    """The recorded changes of the two-person percentage, oldest first, as ``(instant, percentage before it)``,
    and the instant before which the record may be incomplete (None when it is complete).

    Every change is recorded in the project's access record (``access.audit``). An earlier version trimmed that
    record beyond ``access.HISTORY_LIMIT`` entries without keeping these changes, so a record at that size says
    nothing about decisions older than its first entry.

    Many decisions are drawn from one state, so the answer is kept with the entries it was read from and given
    again only for a history equal to them (every entry, every field): another project's history, or the same
    project's after a restore, is read anew whatever its length and end times. ``access.audit`` only appends new
    entries and trims old ones; nothing changes an entry in place."""
    from .access import HISTORY_LIMIT, PERCENT_EVENT

    history = state.get("accessHistory") or []
    if not isinstance(history, list):
        history = []
    kept = _trails.get(id(history))
    if kept is not None and kept[0] == history:
        return kept[1]
    changes = []
    for entry in history:
        if isinstance(entry, dict) and entry.get("event") == PERCENT_EVENT:
            moment, previous = _instant(entry.get("at")), entry.get("previous")
            if moment is not None and type(previous) is int:
                changes.append((moment, previous))
    changes.sort(key=lambda change: change[0])
    first = history[0].get("at") if history and isinstance(history[0], dict) else None
    start = _instant(first) if len(history) >= HISTORY_LIMIT else None
    if start is None and len(history) >= HISTORY_LIMIT:
        start = datetime.max.replace(tzinfo=timezone.utc)   # an unreadable record: nothing is known
    found = (tuple(changes), start)
    if len(_trails) >= _TRAILS_KEPT:
        _trails.clear()
    _trails[id(history)] = (list(history), found)
    return found


def draw_percent(state, at):
    """The percentage a person's inspection decision made at ``at`` is drawn with for the two-person check: the
    highest one in force at any time from that decision until now (the one in force then, every one set since,
    and the current one). The draw is monotone in the percentage (``second_key``), so a decision drawn once
    stays drawn whatever the percentage does later: lowering it only affects decisions made afterwards, and
    raising it also draws earlier decisions, for good. The record of changes holds every percentage that was
    in force (each change keeps the one before it), so no flag is stored on the decision.
    A decision whose time cannot be read, or that is older than an incomplete record, is read as drawn."""
    current = state.get("secondCheckPercent", 0)
    changes, start = percent_trail(state)
    moment = _instant(at)
    if moment is None or (start is not None and moment < start):
        return 100
    return max([current, *(previous for changed, previous in changes if changed > moment)])


def checking(state):
    """Whether any person's inspection decision of the project can be drawn for the two-person check: the
    percentage is on now, was on before a recorded change, or the record of changes is incomplete."""
    state = state or {}
    if state.get("secondCheckPercent"):
        return True
    changes, start = percent_trail(state)
    return start is not None or any(previous for _, previous in changes)


def inspection_check_outcome(state, run_id, row):
    """Resolve an opinion against the exact current confirmation in a run or ledger page. A disagreement with a
    decision that stands again was taken back (``answered``): the decision waits for its second person. The
    draw uses the percentage in force when the decision was made (``draw_percent``)."""
    identifier = f"{run_id}-{row['pid']}"
    sampled = second_key("inspection", identifier, row["revision"], draw_percent(state, row["at"]))
    if not sampled:
        return None
    key = f"second/{sampled}"
    results = state.get("reviewResults", {})
    if not isinstance(results, dict):
        return "unmatched"
    if key not in results:
        return "pending"
    if not second_check_matches(results[key], key, run_id, row):
        return "unmatched"
    return "pending" if not answered(results[key], "inspection") else "agreed"


def answered(check, source):
    """Whether a second check of the decision that stands is answered. Asked only about a decision that
    stands: a second person's disagreement with an inspection decision undoes it (``inspection.change_decision``),
    so when that decision stands again its second person took the disagreement back, and the decision waits for a
    second person again (in the queue and in every count, ``inspection_check_outcome``)."""
    return check is not None and not (source == "inspection" and isinstance(check, dict)
                                       and check.get("action") == "disagree")


# A pass whose second person has not confirmed it (or whose confirmation cannot be matched) is no pass yet:
# every output shows and counts it as waiting (``unconfirmed_passes``).
UNCONFIRMED = ("pending", "unmatched")


def unconfirmed_passes(db, state, run_id, photo_ids=None):
    """The photos of a run whose pass waits for its second person."""
    if not checking(state):
        return set()
    waiting = {pid for pid, outcome in inspection_check_outcomes(db, state, run_id, photo_ids) if outcome in UNCONFIRMED}
    if not waiting:
        return set()
    marks = ",".join("?" * len(waiting))
    return {row[0] for row in db.execute(f"select id from photos where decision='OK' and id in ({marks})", tuple(waiting))}


def check_settings(state, run_id=None):
    """What decides which confirmations count and who may read them. Equal means the same moment for a count.

    ``run_id`` limits the opinions to one inspection, so a colleague's work elsewhere does not look like a change."""
    results = state.get("reviewResults")
    results = results if isinstance(results, dict) else {}
    prefix = "second/inspection/" + (f"{run_id}-" if run_id else "")
    return (state.get("secondCheckPercent", 0), state.get("secondCheckBlind", True) is not False,
            {key: value for key, value in results.items() if key.startswith(prefix)})


def blind_reader(request, state):
    """The person who may not see others' pending confirmations, under the settings the answer is computed with."""
    return getattr(request.state, "review_reader", None) if state.get("secondCheckBlind", True) else None


def hidden_checks(db, state, run_id, reader, photo_ids=None):
    """Pending confirmations by someone else. The caller holds the run snapshot."""
    if not reader or state.get("secondCheckBlind", True) is False:
        return set()
    return {pid for pid, outcome in inspection_check_outcomes(
        db, state, run_id, photo_ids, exclude_actor=reader) if outcome == "pending"}


def inspection_check_outcomes(db, state, run_id, photo_ids=None, *, ordered=False, exclude_actor=None):
    """Sample the current confirmations, optionally only the visible page.

    Use the run's compact journal and status index, without reading model results or another run (a decision
    without history rows is found through the index of decided photos, ``inspection_counts.DECIDED_INDEX``).
    Undone, superseded and carried confirmations do not ask for a new opinion. Historical opinions belong only
    to the report history.
    """
    if not checking(state) or (photo_ids is not None and not photo_ids):
        return
    tables = {r[0] for r in db.execute("select name from sqlite_master where type='table'")}
    if "status_items" not in tables:
        return
    # A person's decision an earlier version left without any history row cannot be matched with a second
    # person's check: it is ``unmatched``, as the decision record says of it (``decision_records.current_check``),
    # so no count, list or copy treats as a pass what the record shows as waiting. A repeated decision (its
    # evidence names the inspection it repeated) is the original's, checked there.
    unread = []
    if "photos" in tables:
        from .inspection_counts import DECIDED_INDEX

        indexed = db.execute("select 1 from sqlite_master where type='index' and name=?", (DECIDED_INDEX,)).fetchone()
        legacy = f"""select p.id, p.reviewer from photos p {f"indexed by {DECIDED_INDEX}" if indexed else ""}
                     join status_items s on s.id=p.id
                     where p.decision is not null and trim(p.decision)!='' and coalesce(p.reviewer,'')!=''
                       and s.blocked=0 and s.pending=0 and s.processed=1 and s.bucket=json_quote(p.decision)
                       {"and not exists (select 1 from decisions d where d.pid=p.id)" if "decisions" in tables else ""}
                       {"and not exists (select 1 from evidence e where e.pid=p.id and json_extract(e.details,'$.sourceRun') is not null)"
                        if "evidence" in tables else ""}"""
        if photo_ids is not None:
            legacy += " and p.id in (" + ",".join("?" for _ in photo_ids) + ")"
        unread = [(pid, "unmatched") for pid, reviewer in db.execute(legacy, photo_ids or ()) if reviewer != exclude_actor]
    if "decisions" not in tables:
        yield from unread
        return
    if unread and ordered:
        # One stream ordered by photo, as the caller asked.
        found = sorted([*unread, *_journal_outcomes(db, state, run_id, tables, photo_ids, ordered, exclude_actor)])
        yield from found
        return
    yield from unread
    yield from _journal_outcomes(db, state, run_id, tables, photo_ids, ordered, exclude_actor)


def _journal_outcomes(db, state, run_id, tables, photo_ids, ordered, exclude_actor):
    sql = """select d.pid, d.revision, d.event, d.decision, d.actor, d.at
             from decisions d join status_items s on s.id=d.pid
             where d.event='decision' and d.revision>0 and d.actor!=''
               and trim(d.decision)!='' and s.blocked=0 and s.pending=0 and s.processed=1
               and s.bucket=json_quote(d.decision)"""
    if "decision_actions" in tables:
        # The decision that stands is the one to check. An undo can bring an earlier decision back (verdicts
        # rule 2): undo rows and the actions they took back come after it without replacing it.
        # A repeated decision (the first row a repeat gets, ``photo_history.carried_row``) is the original's,
        # checked there; an undo that brings it back does not make it a new confirmation to check here.
        sql += """ and not exists (select 1 from decision_actions c where c.pid=d.pid and c.revision=d.revision
                                     and json_extract(c.body,'$.kind')='carried')
               and not exists (select 1 from decision_actions u where u.pid=d.pid
                                     and json_extract(u.body,'$.kind')='undo'
                                     and json_extract(u.body,'$.target')=d.revision)
               and not exists (select 1 from decisions newer
                               where newer.pid=d.pid and newer.revision>d.revision
                                 and not exists (select 1 from decision_actions a where a.pid=newer.pid
                                                 and a.revision=newer.revision and json_extract(a.body,'$.kind')='undo')
                                 and not exists (select 1 from decision_actions u where u.pid=newer.pid
                                                 and json_extract(u.body,'$.kind')='undo'
                                                 and json_extract(u.body,'$.target')=newer.revision))"""
    else:
        sql += """ and not exists (select 1 from decisions newer
                                   where newer.pid=d.pid and newer.revision>d.revision)"""
    if "decision_notes" in tables:
        sql += """ and not exists (select 1 from decision_notes n
                                   where n.pid=d.pid and n.revision=d.revision)"""
    if photo_ids is not None:
        sql += " and d.pid in (" + ",".join("?" for _ in photo_ids) + ")"
    if ordered:
        sql += " order by d.pid"
    for row in db.execute(sql, photo_ids or ()):
        if row["actor"] == exclude_actor:
            continue
        if outcome := inspection_check_outcome(state, run_id, row):
            yield row["pid"], outcome


def pending_check_page(db, state, run_id, *, after, before, limit):
    """Count the current range and keep only one page, even when earlier rows have disappeared."""
    ids = deque(maxlen=limit)
    total = preceding = 0
    for pid, outcome in inspection_check_outcomes(db, state, run_id, ordered=True):
        if outcome != "pending":
            continue
        total += 1
        if before is not None:
            if pid < before:
                ids.append(pid)
                preceding = total - len(ids)
        elif pid <= after:
            preceding += 1
        elif len(ids) < limit:
            ids.append(pid)
    return list(ids), preceding, total


CHECK_LABELS = {"pending": "대기", "agreed": "동의", "disagreed": "다른 의견", "unmatched": "대조 불가"}


def inspection_check_progress(db, state, run_id, *, by_photo=None):
    """Count the same sample for every role, including the first reviewer."""
    counts = dict(pending=0, agreed=0, disagreed=0, unmatched=0)
    for pid, outcome in inspection_check_outcomes(db, state, run_id):
        counts[outcome] += 1
        if by_photo is not None:
            by_photo[pid] = CHECK_LABELS[outcome]
    return counts if any(counts.values()) else None


def inspection_check_version(state, run_id):
    """One immutable result per confirmed revision. A claim alone does not change the report."""
    results = state.get("reviewResults", {})
    prefix = f"second/inspection/{run_id}-"
    return sum(key.startswith(prefix) for key in results) if isinstance(results, dict) else 0


def inspection_claims(state, run_id, username):
    """Only disclose this run's effective locks, never the identities of coworkers."""
    now = utc_now()
    prefix = f"{run_id}-"
    result = {}
    for key in state.get("reviewClaims", {}):
        kind, _, reference = key.partition("/")
        if kind not in ("inspection", "blocked") or not reference.startswith(prefix):
            continue
        photo = reference[len(prefix):]
        if not photo.isascii() or not photo.isdecimal() or result.get(photo) == "other":
            continue
        owner = active_claim(state, key, now).get("owner")
        if owner is not None:
            # A claim by a colleague on either queue blocks the same decision in access.enforce.
            result[photo] = "mine" if owner == username else "other"
    return result


def claim_fields(claim):
    expiry = expires_at(claim)
    return {"claimedBy": claim.get("owner"), "claimedAt": claim.get("at"),
            "claimExpiresAt": expiry.isoformat() if expiry else None}
