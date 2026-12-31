"""The supervisor's timings follow the inspection across busy retries."""
from threading import Event

from backend.api.v2 import inspection, store, watch_timing
from backend.tests.test_lock_order_2026_12_29 import factory, team  # noqa: F401


def test_watch_status_counts_only_committed_photos(factory, monkeypatch):  # noqa: F811
    plant, part = factory
    original = inspection.routes._predict
    owned = []

    def predict(*args, **kwargs):
        owned.append(store.project_lock(part.project)._is_owned())
        return original(*args, **kwargs)

    monkeypatch.setattr(inspection.routes, "_predict", predict)
    plant.sees(part, "next")
    assert owned == [False]
    data = plant.client.get(part.watch).raise_for_status().json()["watchTimings"]
    assert data["photos"]["count"] == 2
    assert data["model"]["count"] >= 2
    for key in ("ledgerWait", "projectWait", "writing"):
        assert data[key]["count"] >= 2
        assert 0 <= data[key]["worstMs"] <= data[key]["totalMs"]


def test_watch_retry_keeps_one_photo_and_reports_while_stalled(tmp_path, monkeypatch, caplog):
    now = 0
    monkeypatch.setattr(watch_timing, "monotonic", lambda: now)
    shutdown = Event()
    watches = watch_timing.Watches(shutdown)
    try:
        times = watches.start(tmp_path)
        times.begin("photos")
        with times.measure("model"):
            now += 1
        with times.measure("retry"):
            now += 10
        times = watches.start(tmp_path)
        times.begin("photos")
        with times.measure("model"):
            now += 2
        times.report("one")
        times.report("one")
        assert len(caplog.records) == 1
        with times.measure("projectWait"):
            now += 61
            times.report("one")
        assert len(caplog.records) == 2
        assert "projectWait" in caplog.messages[-1]
        times.end("photos")
        watches.finish(tmp_path)
        data = watches.get(tmp_path).snapshot()
        assert data["photos"] == dict(count=1, totalMs=74000, worstMs=74000)
        assert data["model"] == dict(count=2, totalMs=3000, worstMs=2000)
        assert data["retry"] == dict(count=1, totalMs=10000, worstMs=10000)
    finally:
        shutdown.set()


def test_overlapping_retries_keep_their_own_starts(monkeypatch):
    times = watch_timing.Times()
    now = 0
    monkeypatch.setattr(watch_timing, "monotonic", lambda: now)
    with times.measure("retry"):
        now = 2
        with times.measure("retry"):
            now = 5
        now = 7
    times.end("retry")
    assert times.snapshot()["retry"] == dict(count=2, totalMs=10000, worstMs=7000)


def test_damaged_clocks_and_log_handlers_do_not_change_work(monkeypatch):
    import pytest

    times = watch_timing.Times()
    with times.measure("model"):
        times.since.clear()
    times.totals.clear()
    with pytest.raises(ValueError, match="work"):
        with times.measure("retry"):
            raise ValueError("work")
    assert times.snapshot() is None

    def broken(*args):
        raise RuntimeError("log unavailable")

    monkeypatch.setattr(watch_timing.logging.Logger, "warning", broken)
    times.report("one")
    monkeypatch.setattr(watch_timing, "monotonic", broken)
    with times.measure("model"):
        pass
