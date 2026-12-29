"""Acceptance review: how the routes the main screens call scale with the data.

1x is the size of the bundled practice project: one project with 24 photos (12 per label), a trained model that is
the operating model, one folder inspection of 24 photos with its decision records and 24 line decisions. 10x and
50x multiply every part: photos, inspections, line decisions and projects (the extra projects hold 24 photos each).

Every GET the home, project, photo, training, model, inspection, decision and operations screens send is timed
(one warm-up call, then the median and the slowest of five) through the team listener, sign-in check included.

In the suite this runs at 1x and only checks that every route answers within a loose bound. Set
``MV_LOAD_SCALES=1,10,50`` and ``MV_LOAD_OUT=<file>`` to measure the three sizes and write the table.
"""
import json
import os
import resource
import statistics
import time

import pytest
from fastapi.testclient import TestClient

from backend.tests import fault_harness as h

pytestmark = pytest.mark.usefixtures("opened_release")

ROUTES = [
    "/api/v2/capabilities", "/api/v2/home", "/api/v2/projects", "/api/v2/projects?filter=active",
    "{p}", "{p}/photos?limit=100", "{p}/photos?limit=100&label=NG", "{p}/photos/counts", "{p}/photos/{photo}/thumbnail",
    "{p}/trainings", "{p}/training/catalogue", "{p}/training/estimate?speed=fast", "{p}/models",
    "{p}/models/{model}/results", "{p}/models/{model}/evaluation-charts", "{p}/models/{model}/designation-preview",
    "{p}/inspections", "{p}/inspections/{run}", "{p}/inspections/{run}/photos?limit=50",
    "{p}/inspections/{run}/photos?verdict=REVIEW&limit=50", "{p}/decisions?limit=50", "{p}/operations-status",
    "{p}/designations", "{p}/review/field-settings", "{p}/alert-mail", "{p}/inspection-folders",
    "{p}/review", "{p}/jobs/{model}", "/api/v2/server/admin-summary", "/api/v2/server/disk-usage",
    "/api/v2/server/queue", "/api/v2/server/member-allowances",
]
BOUND_SECONDS = 3.0


def build(client, headers, root, scale):
    from backend.tests.test_api_v2 import png

    project = h.create_project(client, headers, f"부하 {scale}배")
    base = f"/api/v2/projects/{project}"
    for batch in range(0, 12 * scale, 100):
        count = min(100, 12 * scale - batch)
        h.import_photos(client, headers, project, {"OK": count, "NG": count}, offset=2 * batch)
    started = client.post(f"{base}/training", headers=headers, json={"speed": "fast"})
    assert started.status_code == 202, started.text
    model = started.json()["id"]
    assert h.wait_job(client, headers, project, model, timeout=1800)["state"] == "done"
    assert client.put(f"{base}/models/{model}/active", headers=headers, json={"reason": "부하"}).status_code == 200
    camera = root / "camera"
    if not camera.exists():
        # The folder registry takes the environment's list once, on first use: one camera folder serves every size.
        camera.mkdir()
        for index in range(24):
            (camera / f"line-{index}.png").write_bytes(png(dot=5000 + index * 17))
        (root / "folders.json").write_text(json.dumps({"input": {"camera": str(camera)}, "output": {}}),
                                           encoding="utf-8")
        os.environ["MODU_INSPECTION_FOLDERS"] = str(root / "folders.json")
    run = None
    for _ in range(scale):
        submitted = client.post(f"{base}/models/{model}/inspections/folder", headers=headers,
                                json={"folder": "camera"})
        assert submitted.status_code == 202, submitted.text
        run = submitted.json()["id"]
        deadline = time.monotonic() + 600
        while client.get(f"{base}/inspections/{run}", headers=headers).json().get("state") not in (
                "aborted", "completed", "failed", "needs_review"):
            assert time.monotonic() < deadline
            time.sleep(0.05)
    for index in range(24 * scale):
        if index % 100 == 0:  # a line key takes 120 requests a minute
            key = client.post(f"{base}/inference-keys", headers=headers, json={"name": f"라인 {index}"}).json()["key"]
        answer = client.post(f"{base}/models/operating/infer", headers={"Authorization": f"Bearer {key}"},
                             files={"file": (f"l{index}.png", png(dot=9000 + index), "image/png")})
        assert answer.status_code == 200, answer.text
    for extra in range(scale - 1):
        other = h.create_project(client, headers, f"부하 {scale}배 추가 {extra}")
        h.import_photos(client, headers, other, {"OK": 12, "NG": 12})
    photo = next(iter(h.photo_rows(client, headers, project)))
    return {"p": base, "model": model, "run": run, "photo": photo}


def measure(client, headers, ids):
    table = {}
    for template in ROUTES:
        path = template.format(**ids)
        first = client.get(path, headers=headers)
        if first.status_code != 200:
            table[template] = {"status": first.status_code, "body": first.text[:200]}
            continue
        times = []
        for _ in range(5):
            started = time.perf_counter()
            response = client.get(path, headers=headers)
            times.append((time.perf_counter() - started) * 1000)
            assert response.status_code == 200, (template, response.status_code)
        table[template] = {"median_ms": round(statistics.median(times), 1), "max_ms": round(max(times), 1)}
    return table


@pytest.fixture
def listener(tmp_path, monkeypatch):
    from backend.team_server import make_app

    monkeypatch.delenv("MODU_INSPECTION_FOLDERS", raising=False)
    monkeypatch.setenv("MODU_INSPECTION_ROOTS", str(tmp_path / "camera"))
    (tmp_path / "dist" / "assets").mkdir(parents=True)
    (tmp_path / "dist" / "index.html").write_text("frontend", encoding="utf-8")
    app = make_app(tmp_path / "data", tmp_path / "dist", h.ORIGIN)
    app.state.core.state.v2_training_profile = "smoke"
    app.state.accounts.bootstrap("admin", h.PASSWORD)
    client = TestClient(app, base_url=h.ORIGIN)
    login = client.post("/api/session/login", headers={"Origin": h.ORIGIN},
                        json={"username": "admin", "password": h.PASSWORD})
    assert login.status_code == 200, login.text
    yield client, {"Origin": h.ORIGIN, "X-CSRF-Token": login.json()["csrf_token"]}, tmp_path
    os.environ.pop("MODU_INSPECTION_FOLDERS", None)


def test_the_main_screens_answer_in_time_at_each_data_size(listener):
    client, headers, root = listener
    scales = [int(value) for value in os.environ.get("MV_LOAD_SCALES", "1").split(",")]
    results = {}
    for scale in scales:
        # Each size is measured on its own installation-wide data: earlier sizes stay, like a growing site.
        started = time.monotonic()
        ids = build(client, headers, root, scale)
        built = time.monotonic() - started
        print(f"{scale}x built in {built:.0f} s", flush=True)
        results[scale] = {"build_seconds": round(built, 1), "routes": measure(client, headers, ids),
                          "peak_rss_mib": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss // 1024}
        if os.environ.get("MV_LOAD_OUT"):  # written after every size, so a later size that fails keeps the earlier
            with open(os.environ["MV_LOAD_OUT"], "w", encoding="utf-8") as handle:
                json.dump(results, handle, ensure_ascii=False, indent=1)
        refused = {route: row for route, row in results[scale]["routes"].items() if "status" in row}
        assert not refused, refused
        slow = {route: row for route, row in results[scale]["routes"].items() if row["median_ms"] > BOUND_SECONDS * 1000}
        assert not slow or scale > 1, slow
    print(json.dumps({scale: sorted(((row["median_ms"], route) for route, row in data["routes"].items()),
                                    reverse=True)[:8] for scale, data in results.items()}, ensure_ascii=False))
