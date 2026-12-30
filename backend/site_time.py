"""The installation's time zone: the one place that decides which clock a person reads.

Stored instants and files for machines stay in UTC with an offset. Every time a person reads is in this zone, in the
form this module gives it. Standard library only: the restore and the command line use it before anything of
``backend.api`` may be imported.
"""
from datetime import date, datetime, time, timedelta, timezone
from functools import lru_cache
import logging
import os
from pathlib import Path
from typing import NamedTuple
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

SETTING = "MV_TIMEZONE"
# The browser learns the zone from this header of every /api/session/ answer, before it draws a page.
HEADER = "X-Modu-Site-Zone"


class Problem(NamedTuple):
    """Why the installation has no zone of its own. ``zone`` is the one used instead, that of the host."""
    kind: str  # "unset" or "unknown"
    setting: str
    zone: str


def _setting():
    return (os.environ.get(SETTING) or "").strip()


def zone():
    """The zone of the installation.

    ``MV_TIMEZONE`` (an IANA name such as Asia/Seoul, set in the service environment file) names it. Without it, or
    with a name nobody knows, the zone of the host (TZ, then /etc/localtime) applies and ``problem`` says so.
    """
    name = _setting()
    return (_named(name) if name else None) or _host(os.environ.get("TZ"))


def problem():
    """None when the setting names a zone; otherwise what an administrator has to put right."""
    name = _setting()
    if name and _named(name):
        return None
    return Problem("unknown" if name else "unset", name, zone_name(_host(os.environ.get("TZ"))))


def warn_unset():
    """Called once at the start of the server. Where no administrator signs in, its log is the only place that says it."""
    found = problem()
    if found and found.kind == "unset":
        logging.getLogger(__name__).warning(
            "%s is not set. Times are shown in the zone of the host (%s). Set it in the service environment file and "
            "restart the service.", SETTING, found.zone)


@lru_cache(maxsize=8)
def _named(name):
    try:
        return ZoneInfo(name)
    except (ValueError, OSError, ZoneInfoNotFoundError):  # OSError: the name of a folder of zones, such as "Asia"
        # Once for each name. The server still starts: a stopped line costs more than a wrong clock.
        logging.getLogger(__name__).error(
            "%s=%r names no time zone. Times are shown in the zone of the host (%s). Correct the service environment "
            "file and restart the service.", SETTING, name, zone_name(_host(os.environ.get("TZ"))))
        return None


@lru_cache(maxsize=8)
def _host(setting):
    # astimezone().tzinfo alone is today's *fixed offset*. Use the IANA rules so
    # a past date and the next midnight both respect daylight saving transitions.
    name = (setting or "").removeprefix(":")
    if setting is None:
        try:
            name = str(Path("/etc/localtime").resolve(strict=True))
        except (OSError, RuntimeError):
            pass
    name = name.rsplit("/zoneinfo/", 1)[-1]
    if name in {"UTC0", "Etc/UTC", "Etc/GMT", "GMT", "UTC"} or setting == "":
        return timezone.utc
    if name and not name.startswith("/"):
        try:
            return ZoneInfo(name)
        except (ValueError, OSError, ZoneInfoNotFoundError):
            pass
    # A local clock with no published zone name still needs an unambiguous offset.
    return timezone(datetime.now().astimezone().utcoffset())


def zone_name(of=None):
    """Asia/Seoul, UTC, or UTC+09:00 for a host clock that has no published name."""
    of = zone() if of is None else of
    return getattr(of, "key", None) or str(of)


def _local(instant):
    """An aware datetime, ISO text or Unix seconds on the clock of the installation. Text without an offset is UTC."""
    if isinstance(instant, str):
        instant = datetime.fromisoformat(instant.replace(" UTC", "+00:00"))
    elif isinstance(instant, (int, float)):
        instant = datetime.fromtimestamp(instant, timezone.utc)
    if instant.tzinfo is None:
        instant = instant.replace(tzinfo=timezone.utc)
    return instant.astimezone(zone())


def text(instant, seconds=False, *, offset=False):
    """``2026-12-24 06:08``. In the hour that exists twice at the end of summer time the offset follows it:
    ``2026-10-25 02:30 (UTC+01:00)``. ``web/src/domain/siteTime.ts`` writes the same."""
    local = _local(instant)
    shown = local.strftime("%Y-%m-%d %H:%M:%S" if seconds else "%Y-%m-%d %H:%M")
    if offset:  # A restore compares two clocks, including the offset even outside a repeated hour.
        return shown + local.strftime(" (UTC%z)")
    if local.replace(fold=0).utcoffset() == local.replace(fold=1).utcoffset():
        return shown
    return f"{shown} ({timezone(local.utcoffset())})"


def file_stamp(instant):
    """``2026-12-24_0608``, the form of every file name that carries a time."""
    return _local(instant).strftime("%Y-%m-%d_%H%M")


def day_of(instant) -> date:
    return _local(instant).date()


def midnight(day, of=None):
    """The first instant of a day in UTC. A day without a midnight begins with its first instant."""
    return datetime.combine(day, time.min, zone() if of is None else of).astimezone(timezone.utc)


def day_bounds(day):
    """The first instant of the day and that of the next one, in UTC. A day can have 23 or 25 hours."""
    return midnight(day), midnight(day + timedelta(days=1))


if __name__ == "__main__":
    # During a first installation even the product interpreter may not exist yet.
    import sys
    now = datetime.now(timezone.utc)
    print(_local(now).strftime("%Y%m%d-%H%M%S") if sys.argv[1:] == ["--certificate"] else text(now, seconds=True))
