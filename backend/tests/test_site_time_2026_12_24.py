"""One source of the installation's time zone (design-time-basis, batch 1).

The process runs with TZ=UTC (backend/conftest.py), as a server does whose host was left on UTC. The site is in
Asia/Seoul. The fixed instant is 06:08 of 24 December there, 21:08 of 23 December on the host, and 16:08 of 23
December in a browser in New York: three clocks and two dates, so a mistake cannot be right by accident.
"""
from datetime import date, datetime, timedelta, timezone
import json
import logging
import subprocess
import sys
import uuid
from zoneinfo import ZoneInfo

from fastapi.testclient import TestClient
import pytest

from backend import site_time
from backend.api.v2 import alert_mail, decision_records, display_names, inspection, operation_time
from backend.engine.job_store import ledger
from backend.main import create_app
from backend.tests.test_api_v2 import server  # noqa: F401
from backend.tests.test_api_v2_reports import context, files
from backend.tests.test_team_server import ORIGIN, login, team  # noqa: F401

UTC = timezone.utc
AT = datetime(2026, 12, 23, 21, 8, tzinfo=UTC)
SITE, SITE_DAY = "06:08", "2026-12-24"
OTHER_CLOCKS = ("21:08", "2108", "16:08", "1608", "2026-12-23")
CLOCK = "/api/v2/server/clock"


@pytest.fixture
def seoul(monkeypatch):
    monkeypatch.setenv("MV_TIMEZONE", "Asia/Seoul")


@pytest.fixture(autouse=True)
def fresh():
    site_time._named.cache_clear()
    yield
    site_time._named.cache_clear()
    site_time._host.cache_clear()


def test_every_form_of_an_instant_gives_the_time_of_the_installation(seoul):
    for instant in (AT, AT.isoformat(), "2026-12-23T21:08:00Z", "2026-12-23 21:08:00 UTC", AT.timestamp(),
                    AT.replace(tzinfo=None), AT.astimezone(ZoneInfo("America/New_York"))):
        assert site_time.text(instant) == "2026-12-24 06:08"
        assert site_time.text(instant, seconds=True) == "2026-12-24 06:08:00"
        assert site_time.file_stamp(instant) == "2026-12-24_0608"
        assert site_time.day_of(instant) == date(2026, 12, 24)
    assert (site_time.zone(), site_time.zone_name(), site_time.problem()) == (ZoneInfo("Asia/Seoul"), "Asia/Seoul", None)


def test_only_the_hour_that_exists_twice_carries_its_offset(monkeypatch):
    """The same texts as web/src/domain/siteTime.test.ts."""
    monkeypatch.setenv("MV_TIMEZONE", "Europe/Berlin")
    assert site_time.text("2026-10-24T23:59:59Z") == "2026-10-25 01:59"
    assert site_time.text("2026-10-25T00:30:00Z") == "2026-10-25 02:30 (UTC+02:00)"
    assert site_time.text("2026-10-25T01:30:15.250Z", seconds=True) == "2026-10-25 02:30:15 (UTC+01:00)"
    assert site_time.text("2026-10-25T02:00:00Z") == "2026-10-25 03:00"
    assert site_time.text("2026-03-29T00:59:00Z") == "2026-03-29 01:59"
    assert site_time.text("2026-03-29T01:00:00Z") == "2026-03-29 03:00"
    monkeypatch.setenv("MV_TIMEZONE", "Europe/London")
    assert site_time.text("2026-10-25T01:30:00Z") == "2026-10-25 01:30 (UTC)"
    monkeypatch.setenv("MV_TIMEZONE", "Australia/Lord_Howe")
    assert site_time.text("2026-04-04T15:10:00Z") == "2026-04-05 01:40 (UTC+10:30)"


@pytest.mark.parametrize("zone,day,first,hours", [
    ("Asia/Seoul", date(2026, 12, 24), datetime(2026, 12, 23, 15, tzinfo=UTC), 24),
    ("America/Santiago", date(2026, 9, 6), datetime(2026, 9, 6, 4, tzinfo=UTC), 23),  # begins at 01:00
    # Has two midnights. A past year: editions of the zone data differ about the later ones.
    ("America/Havana", date(2024, 11, 3), datetime(2024, 11, 3, 4, tzinfo=UTC), 25),
    ("Asia/Kolkata", date(2026, 12, 24), datetime(2026, 12, 23, 18, 30, tzinfo=UTC), 24),
])
def test_a_day_begins_with_its_first_instant_and_ends_with_the_next_day(monkeypatch, zone, day, first, hours):
    monkeypatch.setenv("MV_TIMEZONE", zone)
    assert site_time.day_bounds(day) == (first, first + timedelta(hours=hours))
    assert site_time.day_of(first) == day == site_time.day_of(first + timedelta(hours=hours, seconds=-1))
    assert operation_time.midnight_utc(day, operation_time.server_zone()) == first


def test_an_unknown_name_is_logged_once_and_told_with_the_zone_that_is_used_instead(monkeypatch, caplog):
    monkeypatch.setenv("TZ", "Europe/Berlin")
    for name in ("Mars/Olympus", "Asia", "../etc/passwd", "zone.tab"):
        monkeypatch.setenv("MV_TIMEZONE", name)
        caplog.clear()
        with caplog.at_level(logging.ERROR):
            assert site_time.zone_name() == "Europe/Berlin"
            assert site_time.problem() == ("unknown", name, "Europe/Berlin")
            assert site_time.text(AT) == "2026-12-23 22:08"
        record, = [r for r in caplog.records if r.name == "backend.site_time"]
        assert record.levelno == logging.ERROR and name in record.getMessage() and "Europe/Berlin" in record.getMessage()


@pytest.mark.parametrize("empty", [None, "", "  "])
def test_an_empty_setting_uses_the_host_and_says_so(monkeypatch, empty):
    if empty is None:
        monkeypatch.delenv("MV_TIMEZONE", raising=False)
    else:
        monkeypatch.setenv("MV_TIMEZONE", empty)
    monkeypatch.setenv("TZ", "UTC")
    assert (site_time.zone_name(), site_time.problem()) == ("UTC", ("unset", "", "UTC"))
    monkeypatch.setenv("MV_TIMEZONE", "UTC")  # stated on purpose: nothing to tell
    assert (site_time.zone_name(), site_time.problem()) == ("UTC", None)


@pytest.mark.parametrize("setting,warnings", [(None, 1), (" ", 1), ("Asia/Seoul", 0), ("Mars/Olympus", 0)])
def test_the_start_of_the_server_writes_one_warning_for_an_empty_setting(tmp_path, monkeypatch, caplog, setting, warnings):
    """Where no administrator signs in nobody reads the notice; the log of the service says it."""
    monkeypatch.setenv("TZ", "Europe/Berlin")
    monkeypatch.delenv("MV_TIMEZONE", raising=False)
    if setting is not None:
        monkeypatch.setenv("MV_TIMEZONE", setting)
    app = create_app(project_dir=str(tmp_path))
    with caplog.at_level(logging.WARNING), \
            TestClient(app, headers={"X-Vision-Token": app.state.api_token}) as client:
        for _ in range(2):  # reading the clock adds nothing
            assert client.get(CLOCK).status_code == 200
    told = [r for r in caplog.records if r.name == "backend.site_time" and r.levelno == logging.WARNING]
    assert len(told) == warnings
    for record in told:
        assert "MV_TIMEZONE is not set" in record.getMessage() and "Europe/Berlin" in record.getMessage()


@pytest.mark.parametrize("setting,zone", [("Asia/Seoul", "Asia/Seoul"), ("Mars/Olympus", "UTC"), ("", "UTC")])
def test_a_server_process_starts_with_any_setting_and_the_module_needs_only_the_standard_library(setting, zone):
    """The restore uses this module before anything of ``backend.api`` may be imported."""
    code = ("import sys; from backend import site_time; print(site_time.zone_name()); "
            "print(*(m for m in sys.modules if m.startswith(('backend.', 'fastapi', 'pydantic'))))")
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=60,
                          env={"PATH": "/usr/bin:/bin", "TZ": "UTC", "MV_TIMEZONE": setting, "PYTHONPATH": "."})
    assert done.returncode == 0, done.stderr
    assert done.stdout.split("\n")[:2] == [zone, "backend.site_time"]
    assert ("names no time zone" in done.stderr) == (setting == "Mars/Olympus")


def test_every_answer_of_the_account_server_names_the_zone(team, seoul):  # noqa: F811
    _, client = team
    session = "/api/session/"

    def named(response, status):
        assert (response.status_code, response.headers.get("x-modu-site-zone")) == (status, "Asia/Seoul"), response.url
        return response

    # Before the sign-in: the page that asks for the password shows a time too, and ``me`` answers null.
    assert named(client.get(session + "me?optional=1"), 200).json() is None
    named(client.get(session + "me"), 401)
    named(client.get(session + "sso/options"), client.get(session + "sso/options").status_code)
    credentials = {"username": "member", "password": "not-the-password"}
    named(client.post(session + "login", headers={"Origin": ORIGIN}, json=credentials), 401)
    named(client.post(session + "login", headers={"Origin": ORIGIN, "Content-Length": "9999"}, content=b"{}"), 413)
    headers = login(client, "member")
    for path in ("me", "me?optional=1", "people"):
        named(client.get(session + path), 200)
    named(client.get(session + "users"), 403)
    named(client.post(session + "login", headers=headers, json={"username": 5}), 422)
    named(client.post(session + "logout", headers=headers), 200)
    # Files and the project API do not carry it; there the web asks /server/clock.
    for path in ("/", "/api/v2/projects"):
        assert "x-modu-site-zone" not in client.get(path).headers


def test_everybody_reads_the_clock_and_only_administrators_read_the_problem(team, monkeypatch):  # noqa: F811
    app, client = team
    member = TestClient(app, base_url=ORIGIN)
    assert member.get(CLOCK).status_code == 401
    login(member, "member")
    login(client, "admin")
    monkeypatch.setenv("TZ", "UTC")
    for setting, zone, problem in (
        ("Asia/Seoul", "Asia/Seoul", None),
        ("Mars/Olympus", "UTC", dict(kind="unknown", setting="Mars/Olympus", zone="UTC")),
        ("", "UTC", dict(kind="unset", setting="", zone="UTC")),
    ):
        monkeypatch.setenv("MV_TIMEZONE", setting)
        for reader, told in ((client, problem), (member, None)):
            before = datetime.now(UTC)
            answer = reader.get(CLOCK)
            assert answer.status_code == 200, answer.text
            body = answer.json()
            assert before <= datetime.fromisoformat(body.pop("now")) <= datetime.now(UTC)
            assert body == dict(timeZone=zone, problem=told)
            assert reader.get("/api/session/me").headers["x-modu-site-zone"] == zone


def test_the_single_user_server_reads_the_clock_with_its_problem(server, monkeypatch):  # noqa: F811
    monkeypatch.setenv("TZ", "UTC")
    monkeypatch.delenv("MV_TIMEZONE", raising=False)
    api = context(server)[0]
    assert api.get(CLOCK).json()["problem"] == dict(kind="unset", setting="", zone="UTC")


def test_one_instant_has_one_clock_on_papers_files_names_and_pages(server, seoul, monkeypatch):  # noqa: F811
    """Section 5.1 for the server alone. The browser's part is web/e2e-http/site-time.spec.ts."""
    api, project, prefix = context(server)
    run_id, at = uuid.uuid4().hex, AT.isoformat()
    root = inspection.home(project) / run_id
    root.mkdir(parents=True)
    spec = dict(modelId=uuid.uuid4().hex, folder="라인 입고", mode="inspection", createdAt=at,
                policy={"normalLabel": "정상", "reviewThreshold": .4, "modelCreatedAt": at})
    spec["modelDisplayName"] = "빠른 분류 · " + display_names.local_timestamp(AT)
    spec["displayName"] = display_names.run_name(spec)
    with inspection.connection(root) as db:
        db.execute("create table run(spec text)")
        db.execute("insert into run values(?)", (json.dumps(spec),))
        db.execute("create table photos(id integer primary key,name text,result text,decision text,reviewer text,reviewedAt text)")
        db.execute("insert into photos values(1,'a.png',?,'OK','검토자',?)",
                   (json.dumps(dict(verdict="REVIEW", prediction="defect")), at))
    book = ledger()
    ref = book.submit(dict(workspace_id="local", project_id=project["id"], actor_id="test", mode="local"),
                      project["project_dir"], "inspection", {}, job_id=run_id)
    book.transition(run_id, ref.revision, "complete")
    run = prefix + f"/inspections/{run_id}"
    # A remote reader's zone changes nothing.
    reader = {"X-Modu-Timezone": "America/New_York"}
    csv = api.get(run + "/results.csv", headers=reader)
    html, _, sheets = files(api, api.post(run + "/reports", headers=reader))
    detail = api.get(run, headers=reader).json()
    shown = {
        "names": detail["displayName"] + detail["modelDisplayName"],
        "file name": display_names.run_export_name("외관", spec),
        "CSV file": csv.content.decode("utf-8-sig"),
        "paper": html,
        "workbook": sheets,
    }
    for where, text in shown.items():
        assert SITE_DAY in text and (SITE in text or "0608" in text), where
        assert not [clock for clock in OTHER_CLOCKS if clock in text], where
    # What a program reads keeps the instant with its offset.
    assert datetime.fromisoformat(detail["createdAt"]) == AT

    class Now(datetime):
        @classmethod
        def now(cls, tz=None):
            return AT.astimezone(tz)

    monkeypatch.setattr(decision_records, "datetime", Now)
    day = api.get(prefix + "/operation-day").json()
    assert (day["day"], day["timeZone"]) == (SITE_DAY, "Asia/Seoul")
    assert datetime.fromisoformat(day["start"]) == datetime(2026, 12, 23, 15, tzinfo=UTC)


def test_retention_and_restore_show_the_site_time_but_keep_the_original_instant(seoul, caplog):
    from backend import team_restore
    from backend.api.v2 import inspection_retention

    body = {"left": {}, "removed": 1, "checkedAt": AT.timestamp() + 86400}
    inspection_retention._tell("보관함", body, 1)
    assert "기준 시각 2026-12-24 06:08:00" in caplog.text
    assert body["checkedAt"] == AT.timestamp() + 86400
    assert team_restore._shown_time(AT) == "2026-12-24 06:08:00 (UTC+0900)"


def test_places_of_later_batches_still_show_another_clock(seoul):
    """Named, not skipped: each of these lines fails when its batch repairs the place, and is then removed."""
    # Batch 3: an alert mail shows the clock of the host.
    assert alert_mail._when(AT.isoformat()) == "2026-12-23 21:08:00 (UTC+00:00)"
    # Batch 4: a bound that is only a date begins at midnight in UTC, 09:00 in the installation.
    assert decision_records.parse_bound("2026-12-24") == datetime(2026, 12, 24, tzinfo=UTC)


def test_the_old_names_are_the_shared_functions(seoul):
    assert operation_time.server_zone is site_time.zone
    assert display_names.local_timestamp(AT) == site_time.text(AT)
    assert display_names.local_timestamp("없음") == "없음" and display_names.local_timestamp(None) is None
