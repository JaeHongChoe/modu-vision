"""Resolve effective review ownership consistently at every access boundary."""

from datetime import datetime, timedelta, timezone

CLAIM_TTL = timedelta(minutes=30)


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


def claim_fields(claim):
    expiry = expires_at(claim)
    return {"claimedBy": claim.get("owner"), "claimedAt": claim.get("at"),
            "claimExpiresAt": expiry.isoformat() if expiry else None}
