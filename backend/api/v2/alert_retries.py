"""Read-only evidence of retried and held operating notices in the outbox."""

from typing import Literal, get_args

from pydantic import BaseModel

from backend import release_gate


AlertKind = Literal[
    "input_stopped", "frozen_camera", "backup_failed", "backup_overdue", "low_disk_space",
    "designation_removed", "model_files_changed", "drift_alert", "reject_suspended", "pass_copy_missing",
    "line_pass_withdrawn", "drift_watch", "passes_changed",
    "inspection_on_cpu", "certificate_ending", "daily_rejections",
    "copies_confirm", "copies_not_written", "backups_unreadable", "watch_behind",
]
# Delivery, retention during an outage and the public retry lists must agree on every alert type.
ALERT_KINDS = frozenset(get_args(AlertKind))


class RetryingAlert(BaseModel):
    deliveryId: int
    type: AlertKind | None
    attempts: int
    partial: bool = False


# The notice that an input of the line stopped. This release answers no line, so none of them is sent, neither one that
# waits nor one that failed. They stay in their tables (docs/rebuild/design-release-locks-2026-12-23.md, 1.5).
_LINE_INPUT = """coalesce(case when json_valid({0}) then json_extract({0},'$.type')='input_stopped'
                           and json_extract({0},'$.inputType')='line' end,0)"""


def sent_now(body: str) -> str:
    """SQL: does this release send the queued notice whose text is in the column ``body``? The one rule of the receiver, the
    mail, their hourly rounds and the numbers of what is tried again."""
    return "1" if release_gate.line() else f"not {_LINE_INPUT.format(body)}"


def refuse_line_input(db, body: str) -> None:
    """The same for a person who asks to send one again."""
    if not db.execute(f"select {sent_now('body')} from (select ? as body)", (body,)).fetchone()[0]:
        from .line_keys import require_line
        require_line()


def _pending(*, mail: bool) -> str:
    # These first-failure ledgers contain only operating alerts. Neither an
    # unsent first attempt nor a retry of a decision or test is an alert here.
    # Start from this sparse ledger and look up outbox rows by primary key.
    first, outbox = ("mail_first_failure", "mail_outbox") if mail else ("alert_first_failure", "outbox")
    return f"from mes.{first} f cross join mes.{outbox} o on o.id=f.id and {sent_now('o.body')}"


def webhook_enabled(db) -> bool:
    return db.execute("select 1 from mes.hook where url is not null").fetchone() is not None


# Turning the webhook off preserves operating alerts, even before the first
# attempt. Match the same retention rule as decision_records.configure.
# (Of an entry that cannot be read the kind is not known: ``unread_notices`` takes it out at the next round.)
_KIND = "case when json_valid(o.body) then json_extract(o.body,'$.type') end"


def _held() -> str:
    return f"""from mes.outbox o where (o.id in (select id from mes.alert_first_failure)
               or {_KIND} in ({','.join('?' for _ in ALERT_KINDS)})) and {sent_now('o.body')}"""


def held_count(db) -> int:
    return db.execute("select count(*) " + _held(), tuple(ALERT_KINDS)).fetchone()[0]


def held(db) -> list[RetryingAlert]:
    rows = db.execute(f"select o.id, {_KIND}, o.attempts " + _held() + " order by o.id desc",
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
