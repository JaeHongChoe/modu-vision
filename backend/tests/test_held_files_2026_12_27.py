"""A second program holds a project's file while the server is running."""
import os
import select
import sqlite3
import subprocess
import sys
import time
from contextlib import ExitStack, closing, contextmanager

import pytest

from backend.api.v2 import decision_records, inspection, photo_pages, shared_cards, store
from backend.tests.test_api_v2 import create, png, server  # noqa: F401
from backend.tests.test_crosscheck_paths import publish, until, watching  # noqa: F401
from backend.tests.test_crosscheck_verdict import goodbad, model_pass, stand_in, terminal
from backend.tests.test_names_of_deleted_labels_2026_12_25 import MODEL, NFC, NFD, site  # noqa: F401


@contextmanager
def held(file):
    assert file.is_file()
    script = """
import sqlite3, sys
db = sqlite3.connect(sys.argv[1], timeout=10)
db.execute("begin exclusive")
print("held", flush=True)
sys.stdin.read()
db.rollback()
db.close()
"""
    with subprocess.Popen([sys.executable, "-c", script, str(file)], stdin=subprocess.PIPE,
                          stdout=subprocess.PIPE, text=True) as process:
        try:
            assert select.select([process.stdout], [], [], 20)[0]
            assert process.stdout.readline().strip() == "held"
            yield
        finally:
            process.stdin.close()
            try:
                assert process.wait(10) == 0
            except subprocess.TimeoutExpired:
                process.kill()
                raise


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("kind", ["ledger", "catalogue"])
def test_no_single_pass(site, kind):  # noqa: F811
    place = site(NFC, NFD, missed=0)
    api, model = place.api, f"{place.base}/models/{MODEL}"

    def predict():
        return api.post(model + "/predict", files=dict(file=("new.png", place.picture(), "image/png")))

    directory = store.v2_dir(place.project)
    files = dict(ledger=directory / decision_records.FILE, catalogue=directory / "catalog.sqlite")
    live = api.post(model + "/inspections/watch", json=dict(folder="cam", quietSeconds=.1, publication="rename"))
    watch = f"{place.base}/inspections/{live.raise_for_status().json()['id']}"
    try:
        publish(place.inbox / "live.png", place.picture())
        until(lambda: api.get(watch).json().get("processed") == 1, 60)
        clean = predict().raise_for_status().json()
        assert clean["verdict"] == "OK", clean
        with held(files[kind]):
            answer = predict()
            assert answer.status_code == 503 or answer.json()["verdict"] == "REVIEW", answer.text
    finally:
        api.post(watch + "/cancel")
        until(lambda: not inspection._workers, 60)


@pytest.mark.parametrize("kind", ["catalogue", "inspection", "ledger"])
def test_short_page_and_project_read(server, monkeypatch, kind):
    app, api = server
    _, base, project = goodbad(app, api, "held")
    stand_in(monkeypatch, model_pass)
    run = api.post(base + "/models/model/inspections/upload",
                   files=[("files", ("old.png", png(), "image/png"))]).raise_for_status().json()["id"]
    path = f"{base}/inspections/{run}"
    terminal(api, path)
    directory = store.v2_dir(project)
    files = dict(inspection=inspection.home(project) / run / "run.sqlite",
                 ledger=directory / decision_records.FILE, catalogue=directory / "catalog.sqlite")
    own = dict(inspection=path, ledger=base + "/decisions", catalogue=base + "/photos")[kind]
    places = api.get("/api/v2/home").json()["places"]
    assert api.get(own).status_code == 200
    shared_cards.forget()   # figures of a moment ago would be shown with their time: this is about a page that has none
    with held(files[kind]):
        start = time.monotonic()
        home = api.get("/api/v2/home").raise_for_status().json()
        elapsed = time.monotonic() - start
        print(kind, "home", elapsed, "load", os.getloadavg()[0], flush=True)
        assert elapsed < 6
        assert home["places"] == places
        assert [(row["name"], row["reason"]) for row in home["stoppedProjects"]] == [("held", "project_summary_unavailable")]
        start = time.monotonic()
        assert api.get("/api/v2/home").json()["stoppedProjects"]
        assert time.monotonic() - start < 1
        start = time.monotonic()
        response = api.get(own)
        print(kind, "own", time.monotonic() - start, flush=True)
        assert time.monotonic() - start < 11
        assert (response.status_code, response.json()["code"], response.headers["retry-after"]) == (503, "record_file_in_use", "5")
    assert api.get(own).status_code == 200
    assert api.get("/api/v2/home").json()["items"]


def test_busy_error(server, monkeypatch):
    _, api = server
    base = "/api/v2/projects/" + create(api)

    def busy(*args, **kwargs):
        raise sqlite3.OperationalError("database is locked")

    monkeypatch.setattr(photo_pages, "connection", busy)
    response = api.get(base + "/photos")
    assert response.status_code == 503 and response.json()["code"] == "record_file_in_use"
    assert response.headers["retry-after"] == "5"


@pytest.mark.parametrize("page", ["home", "projects", "today"])
def test_many_held_projects_share_one_wait(server, page, monkeypatch):  # noqa: F811
    from backend.api.v2 import unstarted
    from backend.tests.test_crosscheck_verdict import project_of
    # Today opens no project in which nothing waited and nothing changed. Here each one is opened, however long the case takes.
    monkeypatch.setattr(unstarted, "SETTLED", 10**15)
    app, api = server
    primary = create(api, "free")
    ids = [create(api, f"busy-{page}-{n}") for n in range(5)]
    route = "/api/v2/" + (f"projects/{primary}/review?summary=true&includeOtherProjects=true" if page == "today" else page)
    before = api.get(route).raise_for_status().json()
    with ExitStack() as stack:
        for pid in ids:
            stack.enter_context(held(store.v2_dir(project_of(app, pid)) / "catalog.sqlite"))
        for limit in (8, 2):
            start = time.monotonic()
            found = api.get(route).raise_for_status().json()
            elapsed = time.monotonic() - start
            print(page, "five held", elapsed, "load", os.getloadavg()[0])
            assert elapsed < limit
            if page == "home":
                assert found["places"] == before["places"]
                assert {item["projectId"] for item in found["stoppedProjects"]} == set(ids)
            elif page == "projects":
                assert primary in {item["id"] for item in found["items"]}
                assert {item["projectId"] for item in found["stoppedProjects"]} == set(ids)
            else:
                assert set(ids) == set(found["unavailable"])
    assert api.get(route).status_code == 200


def test_damaged_sizes_data_page(server):
    from backend.api.v2 import smallest_defect as sizes
    from backend.tests.test_crosscheck_verdict import project_of
    from backend.tests.test_smallest_defect_2026_12_24 import ask, paint, project

    app, api = server
    base, ids = project(api, "segmentation", [(40, 30)])
    paint(api, base, ids["0.png"], (40, 30), (1, 1, 5, 10))
    assert ask(api, base)["pixels"] == 5
    file = store.v2_dir(project_of(app, base.rsplit("/", 1)[1])) / sizes.FILE
    sizes._answers.clear()
    with closing(sqlite3.connect(file)) as db:
        page, = db.execute("select rootpage from sqlite_master where name=?", (sizes.SIZES,)).fetchone()
        length, = db.execute("pragma page_size").fetchone()
    with file.open("r+b") as stream:
        stream.seek((page - 1) * length)
        stream.write(bytes(length))
    assert ask(api, base)["pixels"] == 5


@pytest.mark.parametrize("locked", [True, False], ids=["locked", "readonly"])
def test_sizes_unavailable_is_not_damage(tmp_path, locked, monkeypatch):
    from backend.api.v2 import smallest_defect as sizes
    project = dict(project_dir=str(tmp_path))
    path = store.v2_dir(project) / sizes.FILE
    path.parent.mkdir()
    with closing(sqlite3.connect(path)) as db:
        db.execute("create table marker(i)")
    before = path.stat().st_ino
    connect = sqlite3.connect
    with closing(connect(":memory:")) as catalogue:
        catalogue.execute("create table photos(id,added,body)")
        if locked:
            with held(path), pytest.raises(sqlite3.OperationalError, match="locked"):
                sizes.smallest_mask(catalogue, project)
        else:
            monkeypatch.setattr(sqlite3, "connect", lambda *a, **k: connect(path.as_uri() + "?mode=ro", uri=True))
            with pytest.raises(sqlite3.OperationalError, match="readonly"):
                sizes.smallest_mask(catalogue, project)
    assert path.stat().st_ino == before
    with closing(connect(path)) as db:
        db.execute("select * from marker")


@pytest.mark.parametrize("cause", ["moved", "readonly", "damage", "model"])
def test_watch_reason(watching, monkeypatch, cause):
    api, _, project, start, drop, _ = watching
    file = store.v2_dir(project) / decision_records.FILE
    original = inspection.pending_rows
    errors = []

    def pending(request, project, root, recipe, db, load_model, writes):
        try:
            if cause == "moved":
                other = file.rename(file.with_suffix(".old"))
                try:
                    file.stat()
                finally:
                    other.rename(file)
            elif cause == "readonly":
                with closing(sqlite3.connect(file.as_uri() + "?mode=ro", uri=True)) as ledger:
                    ledger.execute("delete from decisions where 0")
            elif cause == "damage":
                path = root / "run.sqlite"
                original_file = path.rename(root / "saved")
                try:
                    path.write_bytes(b"damaged" * 100)
                    with closing(sqlite3.connect(path)) as damaged:
                        damaged.execute("select * from photos")
                finally:
                    original_file.replace(path)
            else:
                yield from original(request, project, root, recipe, db, load_model, writes)
        except Exception as exc:
            errors.append(exc)
            raise

    def missing(*args):
        raise OSError("model unavailable")

    monkeypatch.setattr(inspection, "pending_rows", pending)
    if cause == "model":
        monkeypatch.setattr(inspection, "load_watch_model", missing)
    run = start()
    drop("next.png", 88)
    until(lambda: errors and not inspection._workers, 30)
    monkeypatch.setattr(inspection, "pending_rows", original)
    monkeypatch.setattr(inspection, "load_watch_model", lambda *args: object())
    message = api.get(run).json()["stopReason"]
    api.post(run + "/cancel").raise_for_status()
    until(lambda: not inspection._workers, 30)
    if cause == "model":
        assert "모델" in message
    else:
        assert "기록" in message and "권한" in message and "다시 시작" in message and "모델" not in message
        if cause != "damage":
            assert "프로젝트" in message


def test_evaluation_error_stays_in_log(server, caplog, monkeypatch):
    from backend.api.v2 import evaluation_jobs, stored_results
    app, api = server
    _, _, project = goodbad(app, api, "evaluation")
    work = evaluation_jobs._Work(project, "results", None)
    work.view["modelId"] = "model"
    work.receipt()
    secret = "sample/folder/weights.bin"

    def broken():
        raise stored_results.NotMade(RuntimeError(secret))

    work(broken, ())
    with pytest.raises(stored_results.NotMade) as caught:
        work.answer(1)
    view = evaluation_jobs.status(project, work.view["id"])
    assert caught.value.code == view["code"] == "evaluation_not_made"
    assert secret not in str(view) and secret not in caught.value.message
    assert "이전 평가" in view["error"] and "로그" in view["error"]
    assert secret in caplog.text and work.view["id"] in caplog.text


def test_single_photo_engine_error_is_private(server, monkeypatch, caplog):
    from backend.api.v2 import model_binding
    app, api = server
    _, base, _ = goodbad(app, api, "prediction")

    def broken(*args):
        raise OSError("sample/folder/weights.bin")

    monkeypatch.setattr(model_binding, "load", broken)
    response = api.post(base + "/models/model/predict", files=dict(file=("new.png", png(), "image/png")))
    assert response.status_code == 502 and response.json()["code"] == "model_files_unreadable"
    assert "다른 사진" not in response.json()["message"]   # no photo was looked at
    assert "weights.bin" not in response.text and "weights.bin" in caplog.text


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("kind", ["catalogue", "ledger", "finished", "rejected", "comparison", "live"])
def test_line_and_watch_during_lock(site, kind, monkeypatch):  # noqa: F811
    from backend.api.v2 import carried, unstarted
    from backend.tests.test_crosscheck_verdict import decide

    place = site(NFC, NFD, missed=0)
    api, model = place.api, f"{place.base}/models/{MODEL}"
    key = api.post(place.base + "/inference-keys", json=dict(name="라인")).raise_for_status().json()["key"]

    def line(data):
        return api.line().post(place.base + "/models/operating/infer", files=dict(file=("part.png", data, "image/png")),
                               headers=dict(Authorization="Bearer " + key))

    assert line(place.picture()).raise_for_status().json()["verdict"] == "합격"
    previous = place.picture()
    sent = api.post(model + "/inspections/upload", files=[("files", ("old.png", previous, "image/png"))])
    jid = sent.raise_for_status().json()["id"]
    run = f"{place.base}/inspections/{jid}"
    summary = terminal(api, run)
    live = api.post(model + "/inspections/watch", json=dict(folder="cam", quietSeconds=.1, publication="rename"))
    wid = live.raise_for_status().json()["id"]
    watch = f"{place.base}/inspections/{wid}"
    directory, root = store.v2_dir(place.project), inspection.home(place.project)
    old = root / jid / "run.sqlite"
    files = dict(catalogue=directory / "catalog.sqlite", ledger=directory / decision_records.FILE,
                 finished=old, rejected=old, comparison=old, live=root / wid / "run.sqlite")
    data = previous if kind == "rejected" else place.picture()

    def recorded():
        with closing(sqlite3.connect(files["ledger"])) as db:
            return db.execute("select json_extract(body,'$.verdict') from decisions where id=?", (wid + "-2",)).fetchone()

    def stopped():
        with inspection.connection(root / wid) as db:
            return inspection.watch_error(db)

    try:
        publish(place.inbox / "live.png", place.picture())
        until(lambda: api.get(watch).json().get("processed") == 1, 60)
        assert api.get(watch + "/photos").json()["items"][0]["verdict"] == "OK"
        if kind == "rejected":
            decide(api, run, summary, 1, "NG", 0, override=True).raise_for_status()
        if kind == "finished":
            control = line(place.picture()).raise_for_status().json()
            assert control["verdict"] == "합격"
        with held(files[kind]), monkeypatch.context() as patch:
            # Shorten the test's waits only. The read tests above exercise the actual timeouts.
            short_waits(patch)
            if kind == "comparison":
                carried.ask_again(directory, jid, read=True)
                assert not carried.ready(place.project)
            publish(place.inbox / "arrival.png", data)
            if kind == "finished":
                answer = line(place.picture()).raise_for_status().json()
                # The line still reads prior regions. A busy history may hold this answer,
                # but never stops the project or the watch that already has its history.
                assert answer["verdict"] in ("재검", "합격")
                api.get(place.base + "/photos").raise_for_status()
                until(recorded, 60)
                assert recorded()[0] == "합격" and carried.ready(place.project)
                return
            if kind != "live":
                reply = line(data)
                assert reply.status_code in (409, 503, 504) or (
                    reply.status_code == 200 and reply.json()["verdict"] in ("재검", "불합격")), reply.text
            if kind == "live":
                until(lambda: unstarted.waits(place.project, wid), 45)
                assert not recorded()
            elif kind in ("catalogue", "ledger"):
                until(lambda: stopped() or unstarted.waits(place.project, wid), 120)
                with inspection.connection(root / wid) as db:
                    assert not db.execute("select 1 from photos where id=2 and result is not null").fetchone()
            elif kind == "comparison":
                until(lambda: recorded() or stopped() or unstarted.waits(place.project, wid), 60)
                assert not recorded() and not stopped() and not carried.ready(place.project)
                in_use(api.get(watch + "/photos"))
            else:
                until(recorded, 60)
                assert recorded()[0] in ("재검", "불합격")
        if kind in ("comparison", "live"):
            until(lambda: carried.ready(place.project), 60)
            until(recorded, 60)
            assert api.get(watch).json()["processed"] == 2
    finally:
        api.post(watch + "/cancel")
        until(lambda: not inspection._workers, 60)


def short_waits(patch):
    connect = sqlite3.connect
    patch.setattr(sqlite3, "connect", lambda *a, **kw: connect(*a, **dict(kw, timeout=.3)))


def in_use(response):
    assert (response.status_code, response.json().get("code"), response.headers.get("retry-after")) == (
        503, "record_file_in_use", "5"), response.text


def completed(place, name):
    from backend.tests.test_crosscheck_verdict import decide

    sent = place.api.post(f"{place.base}/models/{MODEL}/inspections/upload",
                          files=[("files", (name, place.picture(), "image/png"))])
    jid = sent.raise_for_status().json()["id"]
    run = f"{place.base}/inspections/{jid}"
    summary = terminal(place.api, run)
    decide(place.api, run, summary, 1, "NG", 0, override=True).raise_for_status()
    return jid


def test_compare_only_the_unfinished_inspection(site, monkeypatch):  # noqa: F811
    from backend.api.v2 import carried

    place = site(NFC, NFD, missed=0)
    project = place.project
    first, second = sorted([completed(place, "left.png"), completed(place, "right.png")])
    directory = store.v2_dir(project)
    reread = carried._reread
    reads = []

    def count(project, root, *args):
        reads.append(root.name)
        mark = reread(project, root, *args)
        if root.name == first:
            # The first comparison leaves a field recount for the end of this round.
            with decision_records.connection(directory) as db:
                key, = db.execute("select key from mes.field_summary limit 1").fetchone()
                decision_records.field_evidence.recount_withdrawals(db, {key: None})
                assert db.execute("select 1 from mes.field_behind").fetchone()
        return mark

    def snapshot():
        with decision_records.connection(directory) as db:
            assert not db.execute("select * from mes.field_behind").fetchall()
            return [db.execute(f"select * from mes.{table} order by 1").fetchall()
                    for table in ("decisions", "field_summary", "photo_decisions")]

    def totals():
        return [place.api.get(f"{place.base}/inspections/{jid}").json()["counts"] for jid in (first, second)]

    counts = totals()
    with store.project_lock(project):
        for jid in (first, second):
            carried.ask_again(directory, jid, read=True)
        carried.ensure(project)
        expected = snapshot()
        assert all(expected)
        monkeypatch.setattr(carried, "_reread", count)
        for jid in (first, second):
            carried.ask_again(directory, jid, read=True)
        with held(inspection.home(project) / second / "run.sqlite"), monkeypatch.context() as patch:
            short_waits(patch)
            with pytest.raises(sqlite3.OperationalError, match="locked"):
                carried.ensure(project)
            assert not carried.ready(project)
            with decision_records.connection(directory) as db:
                assert list(db.execute("select run from mes.carry_runs")) == [(first,)]
                assert not db.execute("select * from mes.unread_runs").fetchall()
            assert expected == snapshot()
        carried.ensure(project)
        assert reads == [first, second, second]
        assert carried.ready(project) and expected == snapshot()
    assert totals() == counts


def test_start_while_comparison_is_owed(site, monkeypatch):  # noqa: F811
    from backend.api.v2 import carried, unstarted

    place = site(NFC, NFD, missed=0)
    project, api = place.project, place.api
    jid = completed(place, "earlier.png")
    api.__exit__(None, None, None)
    carried.ask_again(store.v2_dir(project), jid, read=True)
    with held(inspection.home(project) / jid / "run.sqlite"), monkeypatch.context() as patch:
        short_waits(patch)
        api.__enter__()
        assert not carried.ready(project)
        in_use(api.get(place.base + "/photos"))
        home = api.get("/api/v2/home").raise_for_status().json()
        assert home["places"] == 1 and home["stoppedProjects"][0]["reason"] == "project_summary_unavailable"
    until(lambda: carried.ready(project) and not unstarted.held(project["project_dir"]), 60)
    api.get(place.base + "/photos").raise_for_status()
