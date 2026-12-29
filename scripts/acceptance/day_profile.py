"""Run with pytest -s. Use an isolated temporary team server and count calls in each request context."""
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from contextvars import ContextVar
import logging
import os
from pathlib import Path
import secrets
import sqlite3
import sys
import threading
import time

current = ContextVar("sample", default=None)
clock = time.perf_counter
background = defaultdict(Counter)
workers = ("InspectionWebhook", "DecisionFollowUp", "AlertMail")


def sample():
    row = current.get()
    if row is not None:
        return row
    name = threading.current_thread().name
    return background[name] if name in workers else None


def instrument(patch):
    import anyio.to_thread
    from backend.api.v2 import store
    connect, project_lock, submit = sqlite3.connect, store.project_lock, anyio.to_thread.run_sync

    def opened(event, args):
        if event == 'open' and (row := sample()) is not None:
            row["open"] += 1

    sys.addaudithook(opened)

    def counted(*args, **kwargs):
        start = clock()
        db = connect(*args, **kwargs)
        if (row := sample()) is not None:
            row["db_ms"] += 1000 * (clock() - start)
            row["db"] += 1
            row.setdefault("files", Counter())[Path(str(args[0] if args else kwargs['database'])).name] += 1
            def count(statement):
                row["sql"] += 1
            db.set_trace_callback(count)
        return db

    class Timed:
        def __init__(self, project):
            self.lock = project_lock(project)

        def acquire(self, *args, **kwargs):
            start = clock()
            result = self.lock.acquire(*args, **kwargs)
            if (row := sample()) is not None:
                row["lock_ms"] += 1000 * (clock() - start)
                row["lock"] += 1
            return result

        __enter__ = acquire

        def release(self):
            self.lock.release()

        def __exit__(self, *args):
            self.release()

    async def pool(fn, *args, **kwargs):
        start = clock()
        def call(*args):
            if (row := sample()) is not None:
                row["pool_ms"] += 1000 * (clock() - start)
                row["pool"] += 1
            return fn(*args)
        return await submit(call, *args, **kwargs)

    def monitor(fn, what):
        def step(*args, **kwargs):
            start = clock()
            try:
                return fn(*args, **kwargs)
            finally:
                if (row := sample()) is not None:
                    row[what] += 1
                    row[what + "_ms"] += 1000 * (clock() - start)
        return step

    from backend.api.v2 import operations_status
    patch.setattr(operations_status, "storage_issues", monitor(operations_status.storage_issues, "storage"))
    patch.setattr(Path, "resolve", monitor(Path.resolve, "resolve"))
    patch.setattr(anyio.to_thread, "run_sync", pool)
    patch.setattr(sqlite3, "connect", counted)
    patch.setattr(store, "project_lock", Timed)


def test_day_profile(tmp_path, monkeypatch):
    for key, folder in zip(("VISION_AI_STUDIO_USER_DATA_DIR", "MODU_FLOW_TEMPLATE_DIR", "MODU_SPLIT_MANIFEST_DIR",
                            "MODU_THUMBNAIL_CACHE_DIR"), ("state", "flows", "splits", "thumbs")):
        monkeypatch.setenv(key, str(tmp_path / folder))
    monkeypatch.delenv('VISION_RESOURCE_LEASE_DB', raising=False)
    monkeypatch.setenv("MV_TIMEZONE", "Asia/Seoul")
    from fastapi.testclient import TestClient
    from backend.team_server import make_app
    dist = tmp_path / 'dist'
    (dist / 'assets').mkdir(parents=True)
    (dist / 'index.html').touch()
    origin = 'https://localhost'
    data = tmp_path / "team"
    (data / 'projects').mkdir(parents=True)
    app = make_app(data, dist, origin)
    app.state.core.state.v2_training_profile = "smoke"
    accounts = app.state.accounts
    password = "Aa7-" + secrets.token_urlsafe(24)
    accounts.bootstrap("admin", password)
    instrument(monkeypatch)
    with TestClient(app, base_url=origin) as client:
        client.headers.update({'Origin': origin})
        auth = client.post('/api/session/login', json=dict(username="admin", password=password))
        client.headers.update({'X-CSRF-Token': auth.json()['csrf_token']})
        def create(i):
            r = client.post('/api/v2/projects', json=dict(name=f"시험 {i}", task='classification'))
            r.raise_for_status()
            return r.json()['id']
        pid = create(0)
        base = f'/api/v2/projects/{pid}'
        pages = ['/api/session/me', '/api/v2/projects?limit=5', '/api/v2/projects?limit=500&offset=5',
                 '/api/v2/home?limit=500', base + '/review?summary=true&includeOtherProjects=true',
                 base + '/review/questions/answers', base + '/operations-status']

        def read(path):
            row = Counter(files=Counter())
            token = current.set(row)
            try:
                start = clock()
                r = client.get(path)
                row["ms"] = (clock() - start) * 1000
                r.raise_for_status()
                return ' '.join(f'{k}={round(v, 2)}' for k,v in row.items() if k != 'files') + str(row['files'].most_common(5))
            finally:
                current.reset(token)

        from scripts.acceptance.day_run import Plant, REG, photo
        def drain():
            for name, stats in list(background.items()):
                print("background", name, stats, flush=True)
                stats.clear()

        from backend.api.v2 import line_keys
        client.post(base + "/inference-keys", json=dict(name="입력")).raise_for_status()
        prev = 1
        for n in [1, 20, 200]:
            for i in range(prev, n):
                create(i)
            prev = n
            drain()
            # Control on the same live server: a separate connection per project, as before.
            read(pages[3])
            for _ in range(3):
                with monkeypatch.context() as previous:
                    previous.setattr(line_keys, "_input_reader", line_keys.connect)
                    print(n, "per-project", pages[3], read(pages[3]), flush=True)
                print(n, "per-page", pages[3], read(pages[3]), flush=True)
            for path in pages:
                read(path)
                print(n, "alone", path, read(path), flush=True)
            if n == 1:
                for i in range(40):
                    name = f"user{i}"
                    accounts.create_user(name, password)
                    accounts.login(name, password, transport='cookie')
                for path in pages[:2]:
                    print(n, "sessions", path, read(path), flush=True)
            drain()
            with ThreadPoolExecutor(8) as pool:
                work = [pool.submit(read, path) for path in pages + [pages[3]]]
                print(n, 'threads', threading.active_count(), os.getloadavg())
                for path, future in zip(pages, work):
                    print(n, "busy", path, future.result(), flush=True)

            drain()
        plant = Plant.__new__(Plant)
        plant.log = logging.getLogger(__name__)
        plant.sessions = [client]
        plant.projects, plant.models = [], []
        plant.samples, plant.errors, plant.lock = defaultdict(list), Counter(), threading.Lock()
        print("with-key", read(pages[3]), flush=True)
        plant.train("classification")
        focus = plant.projects[0]
        source = tmp_path / "input"
        source.mkdir()
        plant.call("allow", REG + "/roots", "POST", json=dict(path=str(source), password=password,
                   orderRevision=plant.call("folders", REG)["orderRevision"]))
        plant.call("register", REG, "POST", json=dict(name="camera", input=str(source)))
        path = focus + "/models/" + plant.models[0] + "/inspections/"
        detail = [focus + x for x in ('/operations-status', '/inspections', '/review?summary=true')]
        for n in range(21):
            if n in (0, 1, 20):
                drain()
                for url in detail + pages[3:6]:
                    print(n, "ended", url, read(url), flush=True)
            (source / "photo.png").write_bytes(photo(100 + n))
            watch = n % 2 == 0
            receipt = plant.call("start", path + ("watch" if watch else "folder"), "POST", json=dict(folder="camera"))
            run = focus + "/inspections/" + receipt['id']
            end = clock() + 90
            if watch:
                while plant.call("inspect", run)["state"] == "accepted":
                    assert clock() < end
                    time.sleep(.1)
                plant.call("pause", run + "/watch/pause", "POST")
                if n == 20:
                    with ThreadPoolExecutor(8) as pool:
                        paths = pages + [run, *detail]
                        for url, result in zip(paths, pool.map(read, paths)):
                            print("paused+20 busy", url, result, flush=True)
                plant.call("end", run + "/cancel", "POST")
            while plant.call("inspect", run)["state"] in ("accepted", "running", "paused", "stopping"):
                assert clock() < end
                time.sleep(.1)

        drain()
        # Reproduce the lane's account and role lookups after the hundredth user.
        for i in range(62):
            accounts.create_user(f"account{i}", password)
        accounts.create_user("zz-last", password)
        access = base + "/access"
        for url in ("/api/session/users", access):
            first = client.get(url).json()
            second = client.get(url, params={"offset": 100}).json()
            assert len(first["users"]) == 100
            assert "zz-last" not in {u["username"] for u in first["users"]}
            assert "zz-last" in {u["username"] for u in second["users"]}
            print("pages", url, len(first["users"]), len(second["users"]), flush=True)
        assert second["losingAccess"]
        body = dict(mode="assigned", defaultRole="team", losingAccess=first["losingAccess"])
        incomplete = client.put(access, json=body)
        print("partial", incomplete.status_code, incomplete.json().get("code"), flush=True)
        assert incomplete.status_code == 409 and incomplete.json()["code"] == "access_preview_changed"
        body["losingAccess"] += second["losingAccess"]
        assert client.put(access, json=body).status_code == 200
        # Same data and application after the service lifespan ends, without the dispatch loops.
    client = TestClient(app, base_url=origin, cookies=client.cookies, headers={"Origin": origin})
    for url in detail + pages:
        print("no-loops", url, read(url), flush=True)
