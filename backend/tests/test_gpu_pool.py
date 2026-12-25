from backend.engine import gpu_pool
from backend.engine.shared_scheduler import ResourceLeases


def test_capacity_and_leases(monkeypatch, tmp_path):
    pool = ResourceLeases(tmp_path / "leases")
    free = [1024, 1024]
    busy = set()
    def inventory(leases):
        return [dict(index=i, logicalIndex=i, uuid=str(i), freeMiB=mb,
                     externalProcess=i in busy, heldBy=[r["job_id"] for r in leases if r["selector"] == str(i)])
                for i, mb in enumerate(free)]
    monkeypatch.setattr(gpu_pool, "inventory", inventory)
    spec = dict(estimatedBytes=1024**3)
    assert gpu_pool.claim(pool, "first", spec)[0]["selector"] == "0"
    assert gpu_pool.claim(pool, "first", spec)[1] == "no_free_gpu"
    with pool.connect() as db:
        db.execute("update leases set expires=0 where job_id='first'")
    assert gpu_pool.claim(pool, "first", spec)[0]["selector"] == "0"
    assert gpu_pool.claim(pool, "second", spec)[0]["selector"] == "1"
    assert gpu_pool.claim(pool, "third", spec)[1] == "gpu_concurrency_limit"
    pool.release("first", terminal=True)
    free[0] -= 1
    assert gpu_pool.claim(pool, "third", spec)[1] == "insufficient_gpu_memory"
    free[0] += 1
    busy.add(0)
    assert gpu_pool.claim(pool, "third", spec)[1] == "no_free_gpu"
    busy.clear()
    with pool.connect() as db:
        gpu_pool.save_settings(db, '{"allowedGpuIndices":[0],"maxConcurrentJobs":1}')
    assert gpu_pool.claim(pool, "third", spec)[1] == "gpu_concurrency_limit"
    pool.release("second", terminal=True)
    assert gpu_pool.claim(pool, "third", dict(spec,pinned=1))[1] == "no_free_gpu"
    assert gpu_pool.claim(pool, "third", spec)[0]["selector"] == "0"


def test_inventory_tracks_visibility_and_foreign_processes(monkeypatch):
    monkeypatch.setenv("CUDA_VISIBLE_DEVICES", "GPU-b,0")
    def query(kind, fields):
        if kind == "gpu":
            return [["0", "GPU-a", "first", "1024", "512"], ["1", "GPU-b", "second", "2048", "1024"]]
        return [["GPU-a", "100"], ["GPU-b", "200"]]
    monkeypatch.setattr(gpu_pool, "query", query)
    monkeypatch.setattr(gpu_pool.Path, "read_bytes", lambda path: b"MODU_TRAINING_JOB=owned\x00")
    first, second = gpu_pool.inventory([dict(host="local-compute", selector="0", job_id="owned")])
    assert (first["logicalIndex"], first["heldBy"], first["externalProcess"]) == (1, ["owned"], False)
    assert (second["logicalIndex"], second["heldBy"], second["externalProcess"]) == (0, [], True)
    assert (second["name"], second["totalMiB"], second["freeMiB"]) == ("second", 2048, 1024)


def test_gpu_settings_round_trip_and_admin_check(monkeypatch, tmp_path):
    from fastapi.testclient import TestClient
    from backend.main import create_app
    from backend.engine import shared_scheduler
    pool = ResourceLeases(tmp_path / "leases")
    monkeypatch.setattr(shared_scheduler, "shared_leases", lambda: pool)
    monkeypatch.setattr(gpu_pool, "inventory", lambda leases: [])
    monkeypatch.setenv("PRETRAINED_WEIGHTS_CACHE_DIR", str(tmp_path))
    (tmp_path / "yolox_tiny_8x8.pth").write_bytes(b"unapproved")
    app = create_app(project_dir=str(tmp_path / "projects"))
    admin = True
    @app.middleware("http")
    async def actor(request, call_next):
        request.state.team_actor = {"administrator": admin, "username": "test"}
        return await call_next(request)
    api = TestClient(app, headers={"X-Vision-Token": app.state.api_token})
    path = "/api/v2/server/gpus"
    settings = dict(allowedGpuIndices=[1], maxConcurrentJobs=2)
    assert api.get(path + "/settings").json() == dict(
        allowedGpuIndices=None, maxConcurrentJobs=0, gpuCount=0, defaultConcurrency=0)
    view = dict(settings, gpuCount=0, defaultConcurrency=0)
    assert api.put(path + "/settings", json=settings).json() == view
    assert api.get(path).json() == dict(settings=view, devices=[], weightFiles={
        "mscan_t_20230227-119e8c9f.pth": "missing", "yolox_tiny_8x8.pth": "invalid",
    }, training=dict(state="ok", preference="auto", visibleDevices=None, message=None, action=None))
    assert api.put(path + "/settings", json=dict(settings, allowedGpuIndices=[1, 1])).status_code == 422
    admin = False
    assert api.put(path + "/settings", json=settings).status_code == 403


def test_stale_gpu_settings_do_not_overwrite_another_administrator(monkeypatch, tmp_path):
    from fastapi.testclient import TestClient
    from backend.main import create_app
    from backend.engine import shared_scheduler

    pool = ResourceLeases(tmp_path / "leases")
    monkeypatch.setattr(shared_scheduler, "shared_leases", lambda: pool)
    monkeypatch.setattr(gpu_pool, "inventory", lambda leases: [])
    app = create_app(project_dir=str(tmp_path / "projects"))
    api = TestClient(app, headers={"X-Vision-Token": app.state.api_token})
    path = "/api/v2/server/gpus/settings"
    paused = dict(allowedGpuIndices=[], maxConcurrentJobs=3)
    active = dict(allowedGpuIndices=None, maxConcurrentJobs=2)
    initial = {"X-Modu-Gpu-Previous": "[null,0]"}
    assert api.put(path, json=paused, headers=initial).status_code == 200
    for previous in ("[null,0]", "[null,3]", "[[],2]", "invalid"):
        refused = api.put(path, json=active, headers={"X-Modu-Gpu-Previous": previous})
        assert refused.status_code == 409
        assert refused.json()["code"] == "gpu_settings_changed"
        assert api.get(path).json() == dict(paused, gpuCount=0, defaultConcurrency=0)
    assert api.put(path, json=active, headers={"X-Modu-Gpu-Previous": "[[],3]"}).status_code == 200
    assert api.get(path).json() == dict(active, gpuCount=0, defaultConcurrency=0)


def test_the_first_write_makes_the_table_and_one_of_two_administrators_wins(monkeypatch, tmp_path):
    """An earlier version of the app may share the database: opening it and reading the settings add no table."""
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    from fastapi.testclient import TestClient
    from backend.main import create_app
    from backend.engine import shared_scheduler

    pool = ResourceLeases(tmp_path / "leases")
    monkeypatch.setattr(shared_scheduler, "shared_leases", lambda: pool)
    monkeypatch.setattr(gpu_pool, "inventory", lambda leases: [])

    def tables():
        with pool.connect() as db:
            return {row[0] for row in db.execute("select name from sqlite_master where type='table'")}

    api = TestClient(create_app(project_dir=str(tmp_path / "projects")))
    api.headers["X-Vision-Token"] = api.app.state.api_token
    path = "/api/v2/server/gpus"
    nothing = dict(allowedGpuIndices=None, maxConcurrentJobs=0, gpuCount=0, defaultConcurrency=0)
    assert api.get(path + "/settings").json() == api.get(path).json()["settings"] == nothing
    gpu_pool.claim(pool, "job", dict(estimatedBytes=1))
    refused = api.put(path + "/settings", json=dict(allowedGpuIndices=[], maxConcurrentJobs=1),
                      headers={"X-Modu-Gpu-Previous": "[[],3]"})
    assert (refused.status_code, refused.json()["code"]) == (409, "gpu_settings_changed")
    assert tables() == {"leases", "devices"}

    # Both read that nothing is stored, and both send that. They meet right before the write.
    from backend.api.v2 import routes
    together, read = Barrier(2, timeout=30), routes.get_gpu_settings

    def met(request):
        found = read(request)
        together.wait()
        return found

    monkeypatch.setattr(routes, "get_gpu_settings", met)

    def save(jobs):
        return api.put(path + "/settings", json=dict(allowedGpuIndices=[], maxConcurrentJobs=jobs),
                       headers={"X-Modu-Gpu-Previous": "[null,0]"})

    with ThreadPoolExecutor(2) as both:
        answers = dict(zip((2, 3), both.map(save, (2, 3))))
    monkeypatch.undo()
    assert sorted(answer.status_code for answer in answers.values()) == [200, 409], answers
    lost, = [answer for answer in answers.values() if answer.status_code == 409]
    assert lost.json()["code"] == "gpu_settings_changed"
    won, = [jobs for jobs, answer in answers.items() if answer.status_code == 200]
    with pool.connect() as db:
        assert gpu_pool.settings(db, 0) == dict(allowedGpuIndices=[], maxConcurrentJobs=won)
    assert tables() == {"leases", "devices", "gpu_settings"}
