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


def basis_of(opinion):
    """``hidden`` or ``readable``: what the second person could know of the first opinion, as it was stored with
    theirs; ``unknown`` for an opinion of a version that did not store it."""
    return {True: "hidden", False: "readable"}.get(opinion.get("firstOpinionHidden"), "unknown")


# The word for hiding stands only where the fact was stored with the opinion.
BASIS_LABELS = {"hidden": "첫 판정이 가려진 상태에서 제출", "readable": "첫 판정을 볼 수 있는 상태에서 제출", "unknown": "기록 없음"}


def photo_basis(state, jid, pid, revision):
    """``basis_of`` the second opinion on this decision of an inspected photo, None without one."""
    results = state.get("reviewResults")
    found = results.get(f"second/inspection/{jid}-{pid}/{revision}") if isinstance(results, dict) else None
    return basis_of(found) if isinstance(found, dict) else None


def second_key(kind, identifier, revision, percent):
    key = f"{kind}/{identifier}/{revision}"
    return key if percent == 100 or int(hashlib.sha256(key.encode()).hexdigest(), 16) % 100 < percent else None


def inspection_check_outcome(state, run_id, row):
    """Resolve an opinion against the exact current confirmation in a run or ledger page."""
    identifier = f"{run_id}-{row['pid']}"
    sampled = second_key("inspection", identifier, row["revision"], state.get("secondCheckPercent", 0))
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
    return "agreed" if results[key]["action"] == "agree" else "disagreed"


def hidden_checks(db, state, run_id, reader, photo_ids=None):
    """Pending confirmations by someone else. The caller holds the run snapshot."""
    if not reader or state.get("secondCheckBlind", True) is False:
        return set()
    return {pid for pid, outcome in inspection_check_outcomes(
        db, state, run_id, photo_ids, exclude_actor=reader) if outcome == "pending"}


def inspection_check_outcomes(db, state, run_id, photo_ids=None, *, ordered=False, exclude_actor=None):
    """Sample the current confirmations, optionally only the visible page.

    Use the run's compact journal and status index, without reading photos, model
    results or another run. Undone, superseded and carried confirmations do not
    ask for a new opinion. Historical opinions belong only to the report history.
    """
    percent = state.get("secondCheckPercent", 0)
    if not percent or (photo_ids is not None and not photo_ids):
        return
    tables = {r[0] for r in db.execute("select name from sqlite_master where type='table'")}
    if "decisions" not in tables:
        return
    sql = """select d.pid, d.revision, d.event, d.decision, d.actor, d.at
             from main.decisions d join main.status_items s on s.id=d.pid
             where d.event='decision' and d.revision>0 and d.actor!=''
               and trim(d.decision)!='' and s.blocked=0 and s.pending=0 and s.processed=1
               and s.bucket=json_quote(d.decision)
               and not exists (select 1 from main.decisions newer
                               where newer.pid=d.pid and newer.revision>d.revision)"""
    if "decision_notes" in tables:
        sql += """ and not exists (select 1 from main.decision_notes n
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


def pending_check_page(db, state, run_id, *, after, before, limit, outcomes=inspection_check_outcomes):
    """Count the current range and keep only one page, even when earlier rows have disappeared."""
    ids = deque(maxlen=limit)
    total = preceding = 0
    for pid, outcome in outcomes(db, state, run_id, ordered=True):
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


def inspection_check_progress(db, state, run_id, *, by_photo=None, outcomes=inspection_check_outcomes):
    """Count the same sample for every role, including the first reviewer."""
    counts = dict(pending=0, agreed=0, disagreed=0, unmatched=0)
    for pid, outcome in outcomes(db, state, run_id):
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
