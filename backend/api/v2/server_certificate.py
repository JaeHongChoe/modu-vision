"""When the certificate this server presents ends: read once at the start, told from 30 days before the end.

The file is read when the service starts, as the TLS listener does. After a renewal the PCs still get the former
certificate until the service is started again, and so does this answer.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import logging
from pathlib import Path
from typing import Literal

from cryptography import x509
from fastapi import APIRouter
from pydantic import BaseModel

from backend.assistant.catalogue import policy

from .operation_time import server_zone

router = APIRouter()
NOTICE_DAYS = 30
# An alert goes out on the first day at or below each of these, so never twice on one day of the calendar.
ALERT_DAYS = (-1, 0, 1, 3, 7, 14, NOTICE_DAYS)
KIND = "certificate_ending"


class ServerCertificate(BaseModel):
    # "none": this process presents no certificate (a proxy in front does, or the desktop installation).
    state: Literal["none", "valid", "ending", "ended", "unreadable"]
    daysLeft: int | None = None
    endsOn: str | None = None


@dataclass
class _Served:
    ends: datetime | None = None
    unreadable: bool = False


_served = _Served()


def end_date(path) -> datetime | None:
    """The end of the first certificate in the file (the server's own); None when it cannot be read."""
    try:
        return x509.load_pem_x509_certificate(Path(path).read_bytes()).not_valid_after_utc
    except (OSError, ValueError, x509.InvalidVersion):
        return None


def serve(path) -> None:
    """Remember the certificate file the service starts with; None behind a proxy."""
    _served.ends = end_date(path) if path else None
    _served.unreadable = bool(path) and _served.ends is None
    if _served.unreadable:
        logging.warning("The end date of the server certificate could not be read.")


def status(now: datetime | None = None) -> ServerCertificate:
    if _served.unreadable:
        return ServerCertificate(state="unreadable")
    if _served.ends is None:
        return ServerCertificate(state="none")
    now = now or datetime.now(timezone.utc)
    zone = server_zone()
    last = _served.ends.astimezone(zone).date()
    # Days of the calendar at the site, as a person counts them next to the date.
    left = (last - now.astimezone(zone).date()).days
    state = "ended" if now >= _served.ends else "ending" if left <= NOTICE_DAYS else "valid"
    return ServerCertificate(state=state, daysLeft=left, endsOn=last.isoformat())


def message(found: ServerCertificate) -> str:
    if found.state == "ended":
        return f"서버 인증서가 만료되었습니다({found.endsOn})."
    when = f"{found.daysLeft}일 뒤" if found.daysLeft else "오늘"
    return f"서버 인증서가 {when} 만료됩니다({found.endsOn})."


def alerts(project_id: str, now: float) -> dict:
    """The condition for ``operations_status.queue_alerts``: empty unless the certificate ends soon or has ended."""
    moment = datetime.fromtimestamp(now, timezone.utc)
    found = status(moment)
    if found.state not in ("ending", "ended"):
        return {}
    # A new value of the step is a new alert; the same one stays silent (text: the ledger compares it as text).
    step = str(next(days for days in ALERT_DAYS if max(found.daysLeft, -1) <= days))
    return {("server", "certificate"): (step, dict(
        type=KIND, project=project_id, time=moment.isoformat(timespec="seconds"), message=message(found)))}


@router.get("/server/certificate", openapi_extra=policy("direct", role="admin"))
def server_certificate() -> ServerCertificate:
    return status()
