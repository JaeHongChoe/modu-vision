"""Read-only evidence of retried and held operating notices in the outbox."""

from typing import Literal, get_args

from pydantic import BaseModel


AlertKind = Literal[
    "input_stopped", "frozen_camera", "backup_failed", "backup_overdue", "low_disk_space",
    "designation_removed", "model_files_changed", "drift_alert", "reject_suspended", "pass_copy_missing",
    "line_pass_withdrawn", "drift_watch", "passes_changed",
    "inspection_on_cpu", "certificate_ending", "daily_rejections",
    "copies_confirm", "copies_not_written", "backups_unreadable",
]
# Delivery, retention during an outage and the public retry lists must agree on every alert type.
ALERT_KINDS = frozenset(get_args(AlertKind))


class RetryingAlert(BaseModel):
    deliveryId: int
    type: AlertKind | None
    attempts: int
    partial: bool = False


def _pending(*, mail: bool) -> str:
    # These first-failure ledgers contain only operating alerts. Neither an
    # unsent first attempt nor a retry of a decision or test is an alert here.
    # Start from this sparse ledger and look up outbox rows by primary key.
    first, outbox = ("mail_first_failure", "mail_outbox") if mail else ("alert_first_failure", "outbox")
    return f"from mes.{first} f cross join mes.{outbox} o on o.id=f.id"


def webhook_enabled(db) -> bool:
    return db.execute("select 1 from mes.hook where url is not null").fetchone() is not None


# Turning the webhook off preserves operating alerts, even before the first
# attempt. Match the same retention rule as decision_records.configure.
# (Of an entry that cannot be read the kind is not known: ``unread_notices`` takes it out at the next round.)
_KIND = "case when json_valid(o.body) then json_extract(o.body,'$.type') end"
_HELD = f"""from mes.outbox o where o.id in (select id from mes.alert_first_failure)
            or {_KIND} in ({','.join('?' for _ in ALERT_KINDS)})"""


def held_count(db) -> int:
    return db.execute("select count(*) " + _HELD, tuple(ALERT_KINDS)).fetchone()[0]


def held(db) -> list[RetryingAlert]:
    rows = db.execute(f"select o.id, {_KIND}, o.attempts " + _HELD + " order by o.id desc",
                      tuple(ALERT_KINDS))
    return [RetryingAlert(deliveryId=oid, type=kind if kind in ALERT_KINDS else None, attempts=attempts)
            for oid, kind, attempts in rows]


def count(db, *, mail: bool) -> int:
    return db.execute("select count(*) " + _pending(mail=mail)).fetchone()[0]


def pending(db, *, mail: bool) -> list[RetryingAlert]:
    # The body may contain private input names. Only known categories leave the ledger.
    partial = "exists(select 1 from mes.mail_accepted where outbox_id=f.id)" if mail else "0"
    rows = db.execute(f"select f.id, {_KIND}, o.attempts, {partial} " +
                      _pending(mail=mail) + " order by f.id desc")
    return [RetryingAlert(deliveryId=oid, type=kind if kind in ALERT_KINDS else None,
                          attempts=attempts, partial=bool(accepted))
            for oid, kind, attempts, accepted in rows]
