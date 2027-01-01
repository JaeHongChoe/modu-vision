"""Second reading. Compare the answer that leaves with a direct reading after the last change."""
import asyncio
from contextlib import closing
from datetime import datetime
import json
from pathlib import Path
import shutil
import sqlite3
import threading
import time
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from backend.api.v2 import (
    access, at_rest, drift_gate, field_evidence, first_figures, home_summary, record_wait, routes, shared_cards, store, unstarted,
)
from backend.tests.test_api_v2 import create, server  # noqa: F401
from backend.tests.test_busy_projects_2026_12_31 import Writer, asked, figures_end
from backend.tests.test_crosscheck_verdict import project_of, terminal, upload
from backend.tests.test_listed_between_questions_2026_12_30 import listed, renamed  # noqa: F401
from backend.tests.test_team_server import ORIGIN, login, team  # noqa: F401


class WrongAnswer(AssertionError):
    pass


def expect(actual, expected):
    if actual != expected:
        raise WrongAnswer((actual, expected))


@pytest.fixture
def sample(server, monkeypatch, request):  # noqa: F811
    app, api = server
    project = project_of(app, create(api, request.node.name))
    clock = at_rest.now
    monkeypatch.setattr(at_rest, "now", lambda: clock() + 3_000_000_000)
    shared_cards.forget()

    def page(name=None, kind="projects"):
        actor = dict(id=name, username=name, administrator=False) if name else None
        req = SimpleNamespace(app=app, state=SimpleNamespace(team_actor=actor))
        return shared_cards.Page(req, kind, 60, 60)

    yield project, page, api
    shared_cards.forget()


def test_hl1_wal_demotion_and_removal(sample, monkeypatch):
    project, page, _ = sample
    actor = page("a").actor
    with store.transaction(project) as state:
        state.update(accessMode="assigned", projectRoles={"a": "manager"})
    monkeypatch.setattr(unstarted, "SETTLED", 0)
    path = store.v2_dir(project) / "catalog.sqlite"
    with closing(sqlite3.connect(path)) as db:
        assert db.execute("pragma journal_mode=wal").fetchone() == ("wal",)
        db.execute("pragma wal_autocheckpoint=0")
        db.execute("pragma wal_checkpoint(truncate)")
        before = at_rest.mark(path)
        assert access.role(unstarted.roles(project), actor) == "manager"
        for roles in ({"a": "viewer"}, {}):
            db.execute("update meta set body=json_set(body,'$.projectRoles',json(?))", (json.dumps(roles),))
            db.commit()
            assert at_rest.mark(path) == before
            assert access.role(unstarted.roles(project), actor) == roles.get("a")
            assert access.visible(project, actor) == bool(roles)


def assign(project, a, b):
    with store.transaction(project) as state:
        state.update(projectRoles={"a": a, "b": b}, passesBeforeTightening=7)


def direct(page, project):
    return routes._list_card(page.request, project, page.actor)


def test_hl2_every_field_after_exchanging_roles(sample):
    project, page, _ = sample
    for roles in (("manager", "viewer"), ("viewer", "manager")):
        assign(project, *roles)
        for name in "abba":
            p = page(name)
            answer = p.figures(project, lambda row: direct(p, row))[0]
            assert answer == direct(p, project)
            assert ("passesBeforeTightening" in answer) == (answer["access"]["role"] == "manager")


@pytest.mark.xfail(strict=True, raises=WrongAnswer, reason="HL9 the computing reader gets the intermediate role")
def test_hl9_viewer_again_before_the_answer_leaves(sample):
    project, page, _ = sample
    assign(project, "viewer", "manager")
    req, seen = page("a").request, []

    def compute():
        p = page("a")

        def read(row):
            if seen:
                return direct(p, row)
            assign(row, "manager", "manager")
            answer = direct(p, row)
            seen.append(answer["access"]["role"])
            assign(row, "viewer", "manager")
            return answer
        return p.figures(project, read)[0]

    answer = shared_cards.one_answer(req, "projects", 60, compute)
    assert seen == ["manager"]
    current = direct(page("a"), project)
    assert current["access"]["role"] == "viewer" and "passesBeforeTightening" not in current
    expect(answer, current)


def test_hl3_two_deadlines_earliest_first(sample, monkeypatch):
    project, page, _ = sample
    at = [time.time()]
    monkeypatch.setattr(shared_cards, "time", SimpleNamespace(time=lambda: at[0], monotonic=time.monotonic))
    sources = [dict(pendingDeadline=at[0] + n) for n in (11, 4)]

    def read():
        return field_evidence.stop_reason(sources, .05, at[0])
    assert page().ask(project, read) == (None, True)
    assert page().ask(project, read) == (None, False)
    at[0] += 4
    assert page().ask(project, read)[0] == read() == "overdue_audit"


def test_hl4_home_after_replacement(sample):
    project, _, api = sample

    def home():
        return next(row["name"] for row in api.get("/api/v2/home").raise_for_status().json()["items"]
                    if row["projectId"] == project["id"])
    assert home() == project["name"]
    renamed(Path(project["project_dir"]), "새 이름")
    assert home() == "새 이름"


def test_hl5_only_the_same_look_can_be_renewed(sample, monkeypatch, real_watch):
    project, page, _ = sample
    folder = store.v2_dir(project)
    at = [time.monotonic()]
    monkeypatch.setattr(drift_gate, "time", SimpleNamespace(monotonic=lambda: at[0]))
    number = drift_gate.number(folder)
    drift_gate.finish(folder, number, "m", at[0], ledger=None, basis="b", confirmed=[], at="")

    def read():
        return drift_gate.looking(drift_gate.read(folder))
    assert page().ask(project, read) == (True, True)
    assert page().ask(project, read) == (True, False)
    at[0] += drift_gate.STALL + 1
    drift_gate.refresh(folder, at[0], number + 1)
    assert page().ask(project, read)[0] == read() is False


def test_hl6_wal_wakes_a_rest(sample):
    project, _, _ = sample
    folder, rest = store.v2_dir(project), at_rest.Resting()
    path = folder / drift_gate.FILE
    with closing(sqlite3.connect(path)) as db:
        assert db.execute("pragma journal_mode=wal").fetchone() == ("wal",)
        db.execute("pragma wal_autocheckpoint=0")
        db.execute("create table sample(n)")
        first = at_rest.records(folder)
        rest.keep(folder, first, at_rest.now(), float("inf"))
        assert rest.holds(folder, first)
        db.execute("insert into sample values(1)")
        db.commit()
        after = at_rest.records(folder)
        assert first[-1][0] == after[-1][0]
        assert not rest.holds(folder, after)


def test_hl7_two_unreadable_subfolders_one_project(sample, monkeypatch):
    project, _, api = sample
    folders = {store.photos_dir(project) / name for name in ("one", "two")}
    for folder in folders:
        folder.mkdir(parents=True)
        (folder / "photo").write_bytes(b"123")
    url = f"/api/v2/projects/{project['id']}/disk-usage"
    full = api.get(url).raise_for_status().json()
    listing = Path.iterdir

    def denied(path):
        if path in folders:
            raise PermissionError
        return listing(path)
    monkeypatch.setattr(Path, "iterdir", denied)
    part = api.get(url).raise_for_status().json()
    assert full["bytes"]["photos"] - part["bytes"]["photos"] == 6
    assert part["unavailableProjects"] == 1


@pytest.mark.xfail(strict=True, raises=WrongAnswer, reason="HL10 the rest of the page outlives the figures")
def test_hl10_age_when_the_page_leaves(sample, monkeypatch):
    project, page, _ = sample
    start = time.time()
    elapsed = [0.]
    mono = time.monotonic()
    monkeypatch.setattr(shared_cards, "time", SimpleNamespace(
        time=lambda: start + elapsed[0], monotonic=lambda: mono + elapsed[0]))
    first = page()
    first.figures(project, lambda row: direct(first, row))
    elapsed[0] = 9.9
    seen = []

    def compute():
        p = page()
        # Nothing left for another calculation. Change an input so the unchanged-file answer cannot serve.
        p.computing_until = mono
        try:
            _, _, when = p.figures(project, lambda row: direct(p, row))
        except shared_cards.NotInTime:
            return None
        seen.append(when)
        elapsed[0] = 11.9
        return when

    (store.v2_dir(project) / "line-ledger.json").write_text("{}", encoding="utf-8")
    stamp = shared_cards.one_answer(first.request, "projects", 60, compute)
    if stamp:
        assert seen and abs(datetime.fromisoformat(stamp).timestamp() - start) < .001
        expect(start + elapsed[0] - datetime.fromisoformat(stamp).timestamp() <= 10, True)


@pytest.mark.xfail(strict=True, raises=WrongAnswer, reason="HL11 a restored project inherits the discarded version's figures")
def test_hl11_same_path_restore_after_deletion(listed, monkeypatch, tmp_path):  # noqa: F811
    api, base, folder, say, kept = listed
    pid = base.rsplit("/", 1)[1]
    backup = tmp_path / "backup"
    shutil.copytree(folder, backup)
    terminal(api, upload(api, base, ["b.png"]))
    renamed(folder, "폐기한 이름")
    assert kept() == ("폐기한 이름", 2)
    folder.rename(tmp_path / "discarded")
    assert say() is None
    shutil.copytree(backup, folder)
    with monkeypatch.context() as patch:
        patch.setattr(home_summary, "COMPUTE_SECONDS", -1)
        patch.setattr(routes, "LIST_COMPUTE_SECONDS", -1)
        earlier = [asked(api, kind, pid) for kind in ("projects", "home")]
    assert say() == ("처음 이름", 1)
    for row, _, _ in earlier:
        if row:
            expect((row["name"], row.get("awaitingReviewCount", 1)), ("처음 이름", 1))


@pytest.mark.xfail(strict=True, raises=WrongAnswer, reason="HL12 a busy project still shows figures after damage")
def test_hl12_damage_before_the_next_reader_starts(listed, monkeypatch, server):  # noqa: F811
    api, base, _, _, _ = listed
    pid = base.rsplit("/", 1)[1]
    writer = Writer(project_of(server[0], pid))
    # Both background readers are still on other projects.
    monkeypatch.setattr(shared_cards, "_reading", shared_cards.READERS)
    with writer:
        assert asked(api, "home", pid)[1]
    writer.file.write_bytes(b"no database" * 500)
    figures, at, told = asked(api, "home", pid)
    shared_cards.forget()
    assert asked(api, "home", pid)[2]
    expect((figures, at, bool(told)), (None, None, True))


@pytest.mark.xfail(strict=True, raises=WrongAnswer, reason="HL13 a full room claims that old decisions are being indexed")
def test_hl13_saturated_page_on_an_empty_server(monkeypatch):
    monkeypatch.setattr(record_wait, "PAGE_SECONDS", .01)
    sent = []

    async def run():
        scope = dict(type="http", method="GET", path="/api/v2/home", headers=[], query_string=b"")
        room = asyncio.Semaphore(0)
        monkeypatch.setitem(record_wait._rooms, asyncio.get_running_loop(), {scope["path"]: room})

        async def send(message):
            sent.append(message)

        async def receive():
            await asyncio.Event().wait()

        with record_wait.reading(scope) as page:
            await page.answer(None, scope, receive, send)
    asyncio.run(run())
    assert sent[0]["status"] == 503
    body = json.loads(sent[1]["body"])
    expect("이전 결정 기록" in body["message"], False)


def test_first_figures_during_an_account_change(team, monkeypatch):  # noqa: F811
    app, api = team
    with api:
        api.headers.update(login(api, "admin"))
        pid = create(api, "시작 전")
        users = api.get("/api/session/users").raise_for_status().json()["users"]
        member_id = next(row["id"] for row in users if row["username"] == "member")
    figures_end()
    shared_cards.forget()
    entered, resume = threading.Event(), threading.Event()
    original = first_figures.FirstFigures._read
    finished = []

    def hold(self, directory, kinds, people):
        if not entered.is_set():
            entered.set()
            if not resume.wait(30):
                return
        original(self, directory, kinds, people)
        finished.extend(person["id"] for person in people)

    monkeypatch.setattr(first_figures.FirstFigures, "_read", hold)
    with api:
        try:
            assert entered.wait(30)
            member = TestClient(app, base_url=ORIGIN)
            login(member, "member")
            path = "/api/session/users/" + member_id
            api.patch(path, json={"disabled": True}).raise_for_status()
            assert member.get("/api/v2/projects").status_code == 401
            api.patch(f"/api/v2/projects/{pid}", json={"name": "시작 후"}).raise_for_status()
            assert not finished
        finally:
            resume.set()
        figures_end()
        assert member_id in finished
        api.patch(path, json={"disabled": False}).raise_for_status()
        assert member.get("/api/v2/projects").status_code == 401
        login(member, "member")
        row, _, _ = asked(member, "projects", pid)
        assert row["name"] == "시작 후" and row["access"]["role"] == "viewer"
        member.close()
