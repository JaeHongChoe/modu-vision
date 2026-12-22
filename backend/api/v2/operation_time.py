"""One installation calendar for inspection totals, record filters and drift alerts."""
from datetime import datetime, time, timezone
from functools import lru_cache
import os
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


def server_zone():
    """The installation's calendar and display zone.

    Stored instants stay in UTC. ``MV_TIMEZONE`` (an IANA name such as Asia/Seoul, set in the service
    environment file) names the site's zone when the server's own clock runs in UTC or elsewhere;
    without it the server's local zone (TZ, then /etc/localtime) applies. An unknown name is ignored.
    """
    site = (os.environ.get("MV_TIMEZONE") or "").strip()
    if site and _named(site):
        return _named(site)
    return _zone(os.environ.get("TZ"))


@lru_cache(maxsize=8)
def _named(name):
    try:
        return ZoneInfo(name)
    except (ValueError, ZoneInfoNotFoundError):
        return None


@lru_cache(maxsize=8)
def _zone(setting):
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
        except (ValueError, ZoneInfoNotFoundError):
            pass
    # A local clock with no published zone name still needs an unambiguous offset.
    offset = datetime.now().astimezone().utcoffset()
    return timezone(offset)


def zone_name(zone):
    return getattr(zone, "key", None) or str(zone)


def midnight_utc(day, zone):
    return datetime.combine(day, time.min, zone).astimezone(timezone.utc)
