"""Stored times stay in UTC; the installation's named zone is used only for display and exports."""
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import pytest

from backend import site_time
from backend.api.v2 import display_names, operation_time


@pytest.fixture(autouse=True)
def fresh(monkeypatch):
    monkeypatch.delenv("MV_TIMEZONE", raising=False)
    yield
    site_time._named.cache_clear()


def test_site_zone_overrides_server_clock(monkeypatch):
    monkeypatch.setenv("TZ", "UTC")
    assert operation_time.server_zone() == timezone.utc
    assert display_names.zone_label() == "UTC"
    monkeypatch.setenv("MV_TIMEZONE", "Asia/Seoul")
    assert operation_time.server_zone() == ZoneInfo("Asia/Seoul")
    assert display_names.zone_label() == "Asia/Seoul"
    stored = datetime(2026, 12, 18, 23, 30, tzinfo=timezone.utc)
    # The stored instant is untouched; only the rendering moves to the site's wall clock (next day 08:30).
    assert display_names.local_timestamp(stored) == "2026-12-19 08:30"
    assert display_names.local_timestamp(stored.isoformat()) == "2026-12-19 08:30"


def test_unknown_site_zone_is_reported(monkeypatch):
    """The server starts on the zone of the host, and the setting is named to every administrator."""
    monkeypatch.setenv("TZ", "UTC")
    for name, kind in (("Mars/Olympus", "unknown"), ("../etc", "unknown"), (" ", "unset")):
        monkeypatch.setenv("MV_TIMEZONE", name)
        assert operation_time.server_zone() == timezone.utc
        assert site_time.problem() == (kind, name.strip(), "UTC")


def test_site_zone_wins_over_reader_zone(monkeypatch):
    monkeypatch.setenv("MV_TIMEZONE", "Asia/Seoul")
    reader = ZoneInfo("Europe/Berlin")
    assert display_names.zone_label(reader) == "Asia/Seoul"
    stored = datetime(2026, 12, 18, 23, 30, tzinfo=timezone.utc)
    assert display_names.local_timestamp(stored, reader) == "2026-12-19 08:30"
