"""Recipient-level accounting for one alert delivery, including later retry rounds."""

from dataclasses import dataclass
from hashlib import sha256
import json

from pydantic import BaseModel


class MailCoverage(BaseModel):
    total: int
    acceptedEarlier: int
    refused: int | None
    # One-based positions in the saved list. Never apply old positions to a changed route.
    refusedPositions: list[int] | None


def addresses(text):
    """The saved list, or None when it cannot be read. (``checked_recipients`` wrote it.)"""
    try:
        found = json.loads(text)
    except (TypeError, ValueError):
        return None
    return found if isinstance(found, list) and all(isinstance(address, str) for address in found) else None


def schema(db):
    db.execute("""create table if not exists mes.mail_accepted(
                  outbox_id integer, recipient text, primary key(outbox_id,recipient)) without rowid""")
    db.execute("""create table if not exists mes.mail_coverage(
                  attempt_id integer primary key, route text, total integer, prior integer, refused text)""")


def _identity(oid, address):
    # Keep no second copy of an old address. Match the route's case-insensitive deduplication.
    return sha256(f"{oid}\0{address.lower()}".encode()).hexdigest()


def route_key(recipients, revision):
    return sha256(json.dumps([revision, recipients]).encode()).hexdigest()


@dataclass(frozen=True)
class Delivery:
    oid: int
    addresses: list[str]
    revision: str | None
    targets: list[str]

    @classmethod
    def read(cls, db, oid, addresses, revision):
        known = {key for (key,) in db.execute(
            "select recipient from mes.mail_accepted where outbox_id=?", (oid,)
        )}
        pending = [a for a in addresses if _identity(oid, a) not in known]
        return cls(oid, addresses, revision, pending)

    def record(self, db, attempt_id, refused, error, *, completed):
        """Called inside the attempt transaction, only if the outbox entry is still live."""
        prior = len(self.addresses) - len(self.targets)
        if error == "recipients_refused":
            refused = self.targets
        if refused or prior:
            positions = None
            if not error or error == "recipients_refused":
                positions = json.dumps([i for i, a in enumerate(self.addresses, 1) if a in refused])
            db.execute("insert into mes.mail_coverage(attempt_id,route,total,prior,refused) values(?,?,?,?,?)",
                       (attempt_id, route_key(self.addresses, self.revision), len(self.addresses), prior, positions))
        if completed:
            db.execute("delete from mes.mail_accepted where outbox_id=?", (self.oid,))
        elif refused and not error:
            # Only an explicit partial SMTP receipt tells us which recipients the relay accepted.
            db.executemany("insert or ignore into mes.mail_accepted values(?,?)",
                           ((self.oid, _identity(self.oid, a)) for a in self.targets if a not in refused))


def history(db, route, limit):
    current = route_key(addresses(route[0]), route[2]) if route else None
    attempts = []
    rows = db.execute("""select a.outbox_id,a.type,a.at,a.attempt,a.result,a.error,a.reply,
                                c.route,c.total,c.prior,c.refused
                         from mes.mail_attempts a left join mes.mail_coverage c on c.attempt_id=a.id
                         order by a.id desc limit ?""", (limit,))
    for oid, kind, at, n, result, error, reply, saved, total, prior, raw in rows:
        item = dict(deliveryId=oid, type=kind or "unknown", attemptedAt=at, attempt=n, result=result,
                    error=error, reply=reply)
        if saved is not None:
            positions = json.loads(raw) if raw is not None else None
            item["coverage"] = dict(total=total, acceptedEarlier=prior,
                                    refused=len(positions) if positions is not None else None,
                                    refusedPositions=positions if saved == current else None)
        attempts.append(item)
    return attempts
