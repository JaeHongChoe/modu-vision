"""/api/v2 classification journey on CPU with a tiny generated dataset (docs/rebuild/api-v2.md).

One module-scoped app trains twice (a 1-epoch run and a cancelled 100-epoch run) with the facade's smoke training
profile: ResNet-18 without downloaded weights, 64 px, batch 4. Every call goes over HTTP through the real middleware
stack with the process token, like the browser adapter will.
"""
from __future__ import annotations

import io
import json
import sys
import threading
import time
import unicodedata
from contextlib import contextmanager, nullcontext
from datetime import datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image


def png(shade: int = 100, dot: int = 0) -> bytes:
    # Classes deliberately share one color: the tiny model cannot separate them, so wrong photos exist.
    image = Image.new("RGB", (64, 64), (shade, 120, 60))
    dot %= 64 * 64
    image.putpixel((dot % 64, dot // 64), (0, 0, 0))
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def folder_drop(labels=("OK", "NG"), per_label=8, root="data", offset=0):
    files, paths = [], []
    for li, label in enumerate(labels):
        for i in range(per_label):
            name = f"{label}-{i}.png"
            files.append(("files", (name, png(dot=offset + li * per_label + i), "image/png")))
            paths.append(f"{root}/{label}/{name}" if root else f"{label}/{name}")
    return files, {"relativePaths": paths}


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    from backend.main import create_app
    app = create_app(project_dir=str(tmp_path_factory.mktemp("v2") / "projects"))
    app.state.device_preference = "cpu"
    app.state.v2_training_profile = "smoke"
    api = TestClient(app, headers={"X-Vision-Token": app.state.api_token})
    return app, api


def _position(view):
    return view.get("state"), view.get("stage"), view.get("epoch"), view.get("step")


def wait_for_model_timings():
    """Finish already queued measurements before replacing prediction hooks or comparing model records.

    Training completion schedules measurement on one worker. A sentinel behind its queue also waits for
    measurements which have not yet started, unlike checking the current model's measuring flag.
    """
    from backend.api.v2 import model_timing
    model_timing._background.submit(lambda: None).result(timeout=180)


def wait(api, project, job, until=("done", "failed", "stopped"), timeout=180, condition=None, while_moving=False):
    """Poll a job until it ends or ``condition`` holds.

    ``while_moving`` is for real CPU training, whose speed follows the load of the machine (eight shards share it):
    past ``timeout`` the wait goes on only while the job keeps reporting a new stage, epoch or step at least once
    every two minutes, and never beyond four times ``timeout``. A job that stops moving still fails at ``timeout``.
    An automatic training job moves when one of its candidate trainings does. Two minutes, because preparing a
    training and finishing it report nothing in between: with the test held to a fifth of its usual speed those two
    silences measured 64 and 72 seconds."""
    start = moved = time.monotonic()
    seen = None
    while True:
        response = api.get(f"/api/v2/projects/{project}/jobs/{job}")
        assert response.status_code == 200, response.text
        view = response.json()
        if view["state"] in until or (condition and condition(view)):
            return view
        now = time.monotonic()
        marker = (_position(view), *(
            (row.get("state"), _position(row.get("progress") or {})) for row in view.get("candidates") or []
        ))
        if marker != seen:
            seen, moved = marker, now
        if now - start >= timeout and not (while_moving and now - moved < 120 and now - start < 4 * timeout):
            raise AssertionError(f"job {job} did not reach {until} in {now - start:.0f}s: {view}")
        time.sleep(0.5)


@contextmanager
def anomaly_engine_installed():
    """State the anomaly engine as installed. Most tests of photos, evidence and policy need an anomaly project, not its
    optional training engine, and must not depend on the machine they run on. A test that trains checks the real
    installation instead, and the refusal without the engine has its own tests (test_v2_data_readiness.py)."""
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr("backend.api.v2.task_availability.anomaly_installed", lambda: True)
        yield


@pytest.fixture
def installed_optional_task_engines(monkeypatch, tmp_path):
    """Advertise installations for tests that stub inference or seed saved models."""
    from backend.engine.ocr_runtime import files

    for filename in files("mobile", "mobile"):
        (tmp_path / filename).touch()
    monkeypatch.setenv("MODU_OCR_WEIGHTS", str(tmp_path))
    monkeypatch.setenv("MODU_ENHANCEMENT_PYTHON", sys.executable)
    with anomaly_engine_installed():
        yield


def seen(api, path):
    """The settings revision a person has on the screen: choosing the good label must name it."""
    return {"If-Match": api.get(path).headers["etag"]}


def save_good_label(api, path, label):
    """Choose the good label of the project at ``path`` (``/api/v2/projects/{id}``), or None for no good label, as a
    person does who has just read the labels. The server refuses the choice without the revision they read."""
    return api.patch(path, headers=seen(api, path), json={"normalLabel": label})


def create(api, name="분류", task="classification"):
    with anomaly_engine_installed() if task == "anomaly" else nullcontext():
        response = api.post("/api/v2/projects", json={"name": name, "task": task})
    assert response.status_code == 201, response.text
    return response.json()["id"]


def imported(api, project, **drop):
    files, data = folder_drop(**drop)
    response = api.post(f"/api/v2/projects/{project}/imports", files=files, data=data)
    assert response.status_code == 202, response.text
    job = response.json()
    assert job["kind"] == "import" and job["projectId"] == project
    assert wait(api, project, job["id"])["state"] == "done"
    return job


def relabel(api, project, photo, label, *, reason=None):
    """A label save names the revision the caller just read."""
    current = photo["revision"] if "revision" in photo else next(
        row["revision"] for row in photos(api, project, limit=500)["items"] if row["id"] == photo["id"])
    return api.patch(f"/api/v2/projects/{project}/photos/{photo['id']}",
                     json={"label": label, "revision": current, **({"reason": reason} if reason else {})})


def move_photos(api, project, ids, label):
    listing = {row["id"]: row["revision"] for row in photos(api, project, limit=500)["items"]}
    return api.post(f"/api/v2/projects/{project}/photos/move",
                    json={"ids": ids, "label": label, "revisions": {pid: listing[pid] for pid in ids if pid in listing}})


def photos(api, project, **params):
    response = api.get(f"/api/v2/projects/{project}/photos", params=params)
    assert response.status_code == 200, response.text
    return response.json()


def no_server_paths(payload, app):
    text = json.dumps(payload, ensure_ascii=False)
    assert str(Path(app.state.project_dir).resolve()) not in text and app.state.api_token not in text


@pytest.fixture(scope="module")
def trained(server):
    """Create → import by folder drop → photos → relabel → train (1 epoch) → the model id."""
    app, api = server
    project = create(api, "검사 분류")
    job = imported(api, project)
    assert job["import"] == {"added": 16, "skipped": [], "recordedDefects": 0}
    listing = photos(api, project)
    assert listing["counts"] == {"total": 16, "train": 12, "val": 4, "test": 0, "unlabeled": 0,
                                 "labels": {"NG": 8, "OK": 8}}
    assert {p["label"] for p in listing["items"]} == {"OK", "NG"}
    no_server_paths(listing, app)
    # Paging
    first = photos(api, project, limit=10)
    rest = photos(api, project, limit=10, cursor=first["nextCursor"])
    assert len(first["items"]) == 10 and len(rest["items"]) == 6 and rest["nextCursor"] is None
    # Relabel there and back (the file moves, the id stays)
    photo = listing["items"][0]
    moved = relabel(api, project, photo, "NG")
    assert moved.status_code == 200, moved.text
    assert moved.json()["photo"]["id"] == photo["id"] and moved.json()["photo"]["label"] == "NG"
    assert moved.json()["counts"]["labels"] == {"NG": 9, "OK": 7}
    back = relabel(api, project, moved.json()["photo"], "OK")
    assert back.json()["photo"]["label"] == "OK" and back.json()["photo"]["split"] == photo["split"]
    thumbnail = api.get(photo["thumbnailUrl"])
    assert thumbnail.status_code == 200 and thumbnail.headers["content-type"] == "image/jpeg"
    started = api.post(f"/api/v2/projects/{project}/training", json={"speed": "fast"})
    assert started.status_code == 202, started.text
    model = started.json()["id"]
    # No status request settles this run. The worker must publish it by itself.
    from backend.api.v2 import store
    from backend.tests.test_crosscheck_paths import until
    from backend.tests.test_operating_model import _project
    current = _project(app, project)
    until(lambda: store.job_entry(current, model)["last_state"] in ("done", "failed"), 180)
    assert store.job_entry(current, model)["last_state"] == "done"
    from backend.api.v2 import routes
    until(lambda: routes._kept_evaluation(current, model) is not None, 60)
    done = wait(api, project, model)
    assert done["state"] == "done" and done["modelId"] == model and done["device"] == "cpu", done
    return project, model


def test_journey_results_list_wrong_photos_from_engine_facts_only(server, trained):
    app, api = server
    project, model = trained
    response = api.get(f"/api/v2/projects/{project}/models/{model}/results")
    assert response.status_code == 200, response.text
    result = response.json()
    models = api.get(f"/api/v2/projects/{project}/models").json()["items"]
    saved = next(item for item in models if item["id"] == model)
    assert saved["displayName"] == result["modelDisplayName"]
    assert model not in saved["displayName"]
    datetime.strptime(saved["displayName"].rsplit(" · ", 1)[1], "%Y-%m-%d %H:%M")
    assert result["split"] == "val" and result["usedForSelection"] is True and result["total"] == 4
    assert result["correct"] == 4 - len(result["mistakes"])
    assert result["mistakes"], "identical-looking classes must leave wrong photos"
    val_ids = {p["id"] for p in photos(api, project)["items"] if p["split"] == "val"}
    for mistake in result["mistakes"]:
        assert mistake["photo"]["id"] in val_ids
        assert mistake["truth"] != mistake["prediction"] and 0 < mistake["confidence"] <= 1
        # Only engine facts: truth, prediction, confidence and split; never a physical cause.
        assert mistake["summary"] == (f"정답 {mistake['truth']}, 모델 판정 {mistake['prediction']} "
                                      f"(확신도 {mistake['confidence']:.0%}). 검증 사진입니다.")
    assert result["confusion"]["labels"] and sum(map(sum, result["confusion"]["cells"])) == 4
    no_server_paths(result, app)


def test_journey_predict_one_new_photo(server, trained, tmp_path, monkeypatch):
    app, api = server
    project, model = trained
    response = api.post(f"/api/v2/projects/{project}/models/{model}/predict",
                        files={"file": ("new.png", png(dot=200), "image/png")})
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["prediction"] in {"OK", "NG"}
    # The model was just trained and has no field evidence: a normal top label goes to a person and never
    # passes, and only a defect prediction can be a reject.
    assert body["verdict"] in ({"REVIEW"} if body["prediction"] == "OK" else {"NG", "REVIEW"}), body
    assert 0 < body["confidence"] <= 1
    assert not list((Path(app.state.project_dir)).glob("*/v2/predict/*")), "the uploaded photo is not kept"
    data = io.BytesIO()
    Image.new("L", (3072, 256), 114).save(data, "TIFF")
    preview = api.post(f"/api/v2/projects/{project}/models/{model}/predict?explain=true",
                       files={"file": ("one.tif", data.getvalue(), "image/tiff")}).json()
    assert (preview["width"], preview["height"]) == (3072, 256)
    with Image.open(io.BytesIO(api.get(preview["originalUrl"]).content)) as image:
        assert image.format == "PNG" and image.width == 2048 and image.height == 171
    import base64
    from backend.api.v2 import image_cache
    monkeypatch.setattr(image_cache, "THUMBNAIL_CACHE_DIR", tmp_path / "trial-preview")
    other = io.BytesIO()
    Image.new("L", (3072, 256), 112).save(other, "TIFF")
    inline = api.post(f"/api/v2/projects/{project}/models/{model}/predict?explain=true",
                      data={"preview": "inline"}, files={"file": ("second.tif", other.getvalue(), "image/tiff")}).json()
    assert inline["width"] == 3072 and inline["height"] == 256
    assert inline["originalUrl"].startswith("data:image/png;base64,")
    with Image.open(io.BytesIO(base64.b64decode(inline["originalUrl"].split(",")[1], validate=True))) as image:
        assert image.format == "PNG" and image.size == (2048, 171) and image.getpixel((67, 33)) == (112, 112, 112)
    assert not list(image_cache.THUMBNAIL_CACHE_DIR.glob("v2-*.png"))
    assert not list((Path(app.state.project_dir)).glob("*/v2/predict/*"))
    bad = api.post(f"/api/v2/projects/{project}/models/{model}/predict", files={"file": ("x.png", b"nope", "image/png")})
    assert bad.status_code == 422 and bad.json()["code"] == "unreadable"


def test_cancel_stays_stopping_until_exit_and_release_are_confirmed(server):
    app, api = server
    project = create(api, "동시 편집")
    imported(api, project)
    started = api.post(f"/api/v2/projects/{project}/training", json={"speed": "precise"})
    assert started.status_code == 202, started.text
    job = started.json()["id"]
    running = wait(api, project, job, until=("done", "failed", "stopped"),
                   condition=lambda v: v["state"] == "running" and (v["epoch"] or 0) >= 1)
    assert running["state"] == "running", running
    # Conflicting state while it runs
    again = api.post(f"/api/v2/projects/{project}/training", json={})
    assert again.status_code == 409 and again.json()["code"] == "training_running"
    before_edits = photos(api, project)["items"]
    some_photo = before_edits[0]["id"]
    from concurrent.futures import ThreadPoolExecutor
    def edit(index):
        photo = before_edits[index % len(before_edits)]
        return photo["id"], relabel(api, project, photo, "OK" if photo["label"] == "NG" else "NG")
    with ThreadPoolExecutor(max_workers=20) as pool:
        results = list(pool.map(edit, range(20)))
    # Twenty saves at once, four of them a second save of a photo with the revision both read: every photo is saved
    # once, and the second save of the same revision is refused instead of silently replacing the first.
    by_photo = {}
    for pid, response in results:
        by_photo.setdefault(pid, []).append(response)
    for pid, answers in by_photo.items():
        assert sorted(r.status_code for r in answers) == [200] + [409] * (len(answers) - 1), [r.text for r in answers]
        assert all(r.json()["code"] == "revision_conflict" for r in answers if r.status_code == 409)
    responses = [r for _, r in results if r.status_code == 200]
    assert len(responses) == len(before_edits)
    assert all(any(c["modelId"] == job for c in r.json()["inputChanges"]) for r in responses)
    for busy in (api.post(f"/api/v2/projects/{project}/labels", json={"name": "새것"}),
                 api.patch(f"/api/v2/projects/{project}/labels/OK", json={"name": "Good"}),
                 api.delete(f"/api/v2/projects/{project}/labels/OK")):
        assert busy.status_code == 409, busy.text
    root = next(app.state.project_dir.glob("*-" + project))
    from backend.api.v2 import model_manifests, store
    context = {"project_dir": str(root), "task": "classification"}
    digest = store.job_entry(context, job)["manifestDigest"]
    archived = model_manifests.read(context, digest)["state"]["photos"][some_photo]
    before_hash = archived["sha256"]
    current = store.read_state(context)["photos"][some_photo]
    source = store.photo_path(context, current)
    source.write_bytes(png(dot=2025))
    reindex = api.post(f"/api/v2/projects/{project}/photos/reindex")
    assert reindex.status_code == 200, reindex.text
    live = store.read_state(context)
    replacement = live["replacedPhotos"][some_photo]
    assert replacement != some_photo and some_photo not in live["photos"]
    assert model_manifests.digest_bytes(model_manifests.object_path(context, before_hash).read_bytes()) == before_hash
    assert api.delete(f"/api/v2/projects/{project}/photos/{replacement}").status_code == 200
    assert running["stage"] == "training" and running["startedAt"] and running["finishedAt"] is None
    assert running["elapsedSeconds"] > 0
    cancelled = api.post(f"/api/v2/projects/{project}/jobs/{job}/cancel")
    assert cancelled.status_code == 202, cancelled.text
    assert cancelled.json()["state"] == "stopping" and cancelled.json()["cancel"]["requested"] is True
    seen = []
    final = wait(api, project, job, condition=lambda v: seen.append(v["state"]) and False)
    assert final["state"] == "stopped", final
    assert final["cancel"] == {"requested": True, "exitConfirmed": True, "reservationReleased": True}
    assert final["stage"] == "stopped"
    # The ledger's end event can land just after exit and release are confirmed: finishedAt is null until then.
    ended = wait(api, project, job, until=(), condition=lambda v: v["finishedAt"] is not None, timeout=30)
    assert ended["state"] == "stopped" and ended["finishedAt"] >= ended["startedAt"]
    assert set(seen) <= {"stopping", "stopped"}, seen  # never "stopped" before confirmation, never back to running
    # A stopped job is not a model
    assert api.get(f"/api/v2/projects/{project}/models/{job}/results").status_code == 409
    finished = api.post(f"/api/v2/projects/{project}/jobs/{job}/cancel")
    assert finished.status_code == 202 and finished.json()["state"] == "stopped"


def test_errors_have_code_message_and_meaningful_status(server, trained):
    app, api = server
    project, model = trained
    unknown = api.get("/api/v2/projects/deadbeef/photos")
    assert unknown.status_code == 404 and unknown.json()["code"] == "not_found" and unknown.json()["message"]
    assert api.get("/api/v2/projects/..%2F..%2Fetc/photos").status_code == 404
    assert api.get(f"/api/v2/projects/{project}/jobs/job_0_nope").status_code == 404
    assert api.get(f"/api/v2/projects/{project}/models/job_0_nope/results").status_code == 404
    photo = photos(api, project)["items"][0]["id"]
    for bad in ({"label": 3}, {"colour": "x"}):
        response = api.patch(f"/api/v2/projects/{project}/photos/{photo}", json=bad)
        assert response.status_code == 422 and set(response.json()) == {"code", "message"}, (bad, response.text)
    assert api.patch(f"/api/v2/projects/{project}/photos/p_{'0' * 32}", json={"label": "OK"}).status_code == 404
    assert api.post("/api/v2/projects", json={"name": "x", "task": "ocr"}).status_code == 422
    assert api.post("/api/v2/projects", json={"name": ""}).status_code == 422
    assert api.post("/api/v2/projects", content=b"{", headers={"Content-Type": "application/json"}).status_code == 422
    # Process token protection is unchanged (its body keeps the old shape until browser session login exists).
    assert TestClient(app).get("/api/v2/projects").status_code == 401
    # A client-sent project header cannot redirect a path-scoped request.
    other = create(api, "다른 프로젝트")
    redirected = api.get(f"/api/v2/projects/{other}/photos", headers={"X-Vision-Project": project})
    assert redirected.status_code == 200 and redirected.json()["counts"]["total"] == 0
    # Unsafe relative paths are refused before anything is written
    for path in ("../evil.png", "/abs/x.png", "OK/../../x.png", "C:/x.png"):
        response = api.post(f"/api/v2/projects/{other}/imports", files=[("files", ("x.png", png(), "image/png"))],
                            data={"relativePaths": [path]})
        assert response.status_code == 422 and response.json()["code"] == "invalid_path", (path, response.text)
    nothing = api.post(f"/api/v2/projects/{other}/imports", files=[("files", ("a.txt", b"hi", "text/plain"))],
                       data={"relativePaths": ["OK/a.txt"]})
    assert nothing.status_code == 422 and nothing.json()["code"] == "no_images"


def test_fewer_than_two_labels_unlabeled_and_duplicates(server):
    app, api = server
    project = create(api, "이름표 하나")
    imported(api, project, labels=("OK",), per_label=3, root="")
    refused = api.post(f"/api/v2/projects/{project}/training", json={})
    assert refused.status_code == 422 and refused.json()["code"] == "not_enough_labels"
    # Loose files have no label; an exact copy is a duplicate hint
    files = [("files", ("loose.png", png(dot=300), "image/png")), ("files", ("copy.png", png(dot=0), "image/png"))]
    response = api.post(f"/api/v2/projects/{project}/imports", files=files,
                        data={"relativePaths": ["loose.png", "copy.png"]})
    assert response.status_code == 202, response.text
    wait(api, project, response.json()["id"])
    listing = photos(api, project)
    by_name = {p["name"]: p for p in listing["items"]}
    assert by_name["loose.png"]["label"] is None and by_name["loose.png"]["split"] is None
    assert by_name["copy.png"]["duplicateOf"] == by_name["OK-0.png"]["id"]
    assert listing["counts"]["unlabeled"] == 2 and listing["duplicateCount"] == 1
    # Giving one a new label, then clearing another
    labeled = relabel(api, project, by_name["loose.png"], "NG")
    assert labeled.json()["photo"]["label"] == "NG" and labeled.json()["photo"]["split"] in {"train", "val"}
    cleared = relabel(api, project, by_name["OK-1.png"], None)
    cleared_photo = cleared.json()["photo"]
    assert cleared_photo.pop("reviewedBy") == "process-token" and cleared_photo.pop("reviewedAt") > 0
    assert cleared_photo | {"thumbnailUrl": None} == {
        "id": by_name["OK-1.png"]["id"],
        "name": "OK-1.png",
        "revision": by_name["OK-1.png"]["revision"] + 1,
        "thumbnailUrl": None,
        "originalUrl": f"/api/v2/projects/{project}/photos/{by_name['OK-1.png']['id']}/original",
        "width": 64,
        "height": 64,
        "label": None,
        "split": None,
    }
    small = api.post(f"/api/v2/projects/{project}/training", json={})
    assert small.status_code == 422 and small.json()["code"] == "not_enough_photos"
    # Label names are case-insensitive: "ng" joins the existing NG folder
    joined = relabel(api, project, by_name["copy.png"], "ng")
    assert joined.json()["photo"]["label"] == "NG"


def test_segmentation_project_readiness(server):
    _, api = server
    pid = create(api, "영역", "segmentation")
    path = f"/api/v2/projects/{pid}"
    assert api.get(path).json()["task"] == "segmentation"
    assert not api.get(path+"/photos").json()["counts"]["ready"]
    response = api.post(path+"/training", json={})
    assert response.status_code == 422 and response.json()["code"] == "not_enough_masks"


def test_two_projects_interleave_without_crossing(server, trained):
    """Interleaved requests on two projects (from two threads) each read and write only their own project, ids of
    one project are 404 in the other, and the process-global current project is never set or changed."""
    app, api = server
    assert getattr(app.state, "current_project", None) is None
    first_trained, model = trained
    a, b = create(api, "A"), create(api, "B")
    errors = []

    def journey(project, labels):
        try:
            client = TestClient(app, headers={"X-Vision-Token": app.state.api_token})
            imported(client, project, labels=labels, per_label=3, offset=1000 if labels[0] == "cat" else 2000)
            for _ in range(5):
                listing = photos(client, project)
                assert set(listing["counts"]["labels"]) == set(labels), listing["counts"]
                photo = listing["items"][0]
                moved = relabel(client, project, photo, labels[1])
                assert moved.status_code == 200, moved.text
                relabel(client, project, moved.json()["photo"], labels[0])
        except BaseException as exc:  # reported in the main thread
            errors.append(exc)

    threads = [threading.Thread(target=journey, args=(a, ("cat", "dog"))),
               threading.Thread(target=journey, args=(b, ("bolt", "nut")))]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(120)
    assert not errors, errors
    photos_a, photos_b = photos(api, a)["items"], photos(api, b)["items"]
    assert {p["label"] for p in photos_a} == {"cat", "dog"} and {p["label"] for p in photos_b} == {"bolt", "nut"}
    # Foreign ids are 404
    assert relabel(api, b, photos_a[0], "nut").status_code == 404
    assert api.get(f"/api/v2/projects/{b}/photos/{photos_a[0]['id']}/thumbnail").status_code == 404
    assert api.get(f"/api/v2/projects/{a}/jobs/{model}").status_code == 404
    assert api.get(f"/api/v2/projects/{a}/models/{model}/results").status_code == 404
    assert api.post(f"/api/v2/projects/{a}/models/{model}/predict",
                    files={"file": ("n.png", png(), "image/png")}).status_code == 404
    # Each project's registered source is its own photo folder
    root = Path(app.state.project_dir)
    for project in (a, b):
        manifest = json.loads(next(root.glob(f"*-{project}/project.json")).read_text(encoding="utf-8"))
        assert manifest["source_dataset_dir"] == str((root / Path(manifest["project_dir"]).name / "v2" / "photos").resolve())
    assert getattr(app.state, "current_project", None) is None
    # The old routes still answer as before (unchanged error body shape outside /api/v2)
    old = api.get("/api/dataset/imports/does-not-exist", headers={"X-Vision-Project": a})
    assert old.status_code == 404 and "detail" in old.json()


# ---------------------------------------------------------------- follow-up fixes (docs/rebuild/web-http-adapter.md)

def train(api, project, speed="fast"):
    started = api.post(f"/api/v2/projects/{project}/training", json={"speed": speed})
    assert started.status_code == 202, started.text
    done = wait(api, project, started.json()["id"])
    assert done["state"] == "done", done
    return done


@pytest.mark.parametrize("labels", [("좋음", "나쁨"), ("나사", "너트", "와셔")])
def test_predict_without_a_normal_class_returns_the_top_label_and_no_verdict(server, labels):
    app, api = server
    project = create(api, "판정 " + "/".join(labels))
    imported(api, project, labels=labels, per_label=4, offset=3000)
    model = train(api, project)["modelId"]
    response = api.post(f"/api/v2/projects/{project}/models/{model}/predict",
                        files={"file": ("new.png", png(dot=4000), "image/png")})
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["prediction"] in labels and 0 < body["confidence"] <= 1
    assert body["verdict"] is None  # no class is a recognised normal class


def stored_threshold(app, project, value):
    """Prepare a project whose stored threshold is ``value``. The route takes none that makes a pass easier."""
    from backend.api.v2 import store
    folder, = Path(app.state.project_dir).glob(f"*-{project}")
    with store.transaction({"project_dir": str(folder), "task": "classification"}) as state:
        state["review_threshold"] = value


def test_predict_holds_a_normal_top_label_without_prospective_evidence(server, trained):
    app, api = server
    project, model = trained
    stored_threshold(app, project, 0)   # the route takes no looser rule
    try:
        body = api.post(f"/api/v2/projects/{project}/models/{model}/predict",
                        files={"file": ("new.png", png(dot=201), "image/png")}).json()
        assert body["verdict"] == ("REVIEW" if body["prediction"] == "OK" else "NG")
    finally:
        stored_threshold(app, project, None)


def test_wrapper_folder_is_stripped_despite_hidden_and_non_image_files(server):
    app, api = server
    project = create(api, "감싼 폴더")
    files, data = folder_drop(per_label=2, root="dataset", offset=5000)
    files += [("files", (".DS_Store", b"\0\0", "application/octet-stream")),
              ("files", ("memo.txt", "메모".encode(), "text/plain"))]
    data["relativePaths"] += ["dataset/.DS_Store", "dataset/memo.txt"]
    response = api.post(f"/api/v2/projects/{project}/imports", files=files, data=data)
    assert response.status_code == 202, response.text
    assert sorted(s["reason"] for s in response.json()["import"]["skipped"]) == ["hidden", "not_image"]
    wait(api, project, response.json()["id"])
    assert photos(api, project)["counts"]["labels"] == {"NG": 2, "OK": 2}


@pytest.mark.parametrize("first", ["NFC", "NFD"])
def test_same_class_across_korean_folder_spellings_keeps_its_first_name(server, first):
    _, api = server
    project = create(api)
    initial = tuple(unicodedata.normalize(first, name) for name in ("양품", "불량"))
    other = tuple(unicodedata.normalize("NFD" if first == "NFC" else "NFC", name) for name in initial)
    imported(api, project, labels=initial, per_label=1)
    imported(api, project, labels=other, per_label=1, offset=2)
    listing = photos(api, project)
    assert listing["counts"]["labels"] == dict.fromkeys(initial, 2)
    assert {row["name"] for row in listing["items"]} == {f"{label}-0.png" for label in initial + other}
    base = f"/api/v2/projects/{project}"
    duplicate = api.post(base + "/labels", json={"name": other[0]})
    assert duplicate.status_code == 409 and duplicate.json()["code"] == "label_exists"
    renamed = api.patch(base + "/labels/" + initial[1], json={"name": other[0]})
    assert renamed.status_code == 409 and renamed.json()["code"] == "label_exists"
    assert save_good_label(api, base, other[0]).json()["normalLabel"] == initial[0]
    assert photos(api, project)["counts"]["labels"] == dict.fromkeys(initial, 2)


def test_folder_spelling_does_not_expand_the_approved_model_role(server):
    from backend.api.v2.verdict import project_normal_classes

    alias = unicodedata.normalize("NFD", "양품")
    legacy = {"normal_label": "양품", "photos": {}, "labels": [alias, "불량"]}
    assert project_normal_classes([alias, "불량"], legacy) == set()
    _, api = server
    project = api.post("/api/v2/projects", json={"name": "첫 등록", "normalLabel": "양품"}).json()["id"]
    imported(api, project, labels=(alias, "불량"), per_label=1)
    assert photos(api, project)["counts"]["labels"] == {"양품": 1, "불량": 1}


def test_legacy_equivalent_labels_stay_separate_until_the_operator_renames_one(server):
    from backend.api.v2 import store

    app, api = server
    project = create(api)
    base = f"/api/v2/projects/{project}"
    imported(api, project, labels=("양품", "불량"), per_label=3)
    alias = unicodedata.normalize("NFD", "양품")
    folder, = Path(app.state.project_dir).glob(f"*-{project}")
    with store.transaction({"project_dir": str(folder), "task": "classification"}) as state:
        state["labels"] = ["양품", alias, "불량"]
        state["normal_label"] = "양품"
    before = photos(api, project)["counts"]["labels"]
    assert before == {"양품": 3, alias: 0, "불량": 3}
    selection = save_good_label(api, base, alias)
    assert selection.status_code == 422 and selection.json()["code"] == "ambiguous_label"
    automatic = api.post(base + "/training", json={"candidateBudget": 2})
    assert automatic.status_code == 422 and automatic.json()["code"] == "ambiguous_label"
    for path in ("/training/preflight", "/training"):
        refused = api.post(base + path, json={})
        assert refused.status_code == 422 and refused.json()["code"] == "ambiguous_label"
    files, data = folder_drop(labels=("양품",), per_label=1, offset=9)
    upload = api.post(base + "/imports", files=files, data=data)
    assert upload.status_code == 422 and upload.json()["code"] == "ambiguous_label"
    assert photos(api, project)["counts"]["labels"] == before
    changed = api.patch(base + "/labels/" + alias, json={"name": "확인 전"})
    assert changed.status_code == 200
    assert changed.json()["counts"]["labels"] == {"양품": 3, "확인 전": 0, "불량": 3}
    assert changed.json()["normalLabel"] == "양품"


@pytest.mark.parametrize("paths", [["양품/a.png", "불량/a.png"], ["a.png", "a.png"]])
def test_skipped_duplicate_filename_keeps_the_request_position(server, paths):
    _, api = server
    base = "/api/v2/projects/" + create(api)
    for bad in (1, 0):
        files = [("files", ("a.png", b"broken" if i == bad else png(dot=i))) for i in range(2)]
        result = api.post(base + "/imports", files=files, data={"relativePaths": paths})
        assert result.status_code == 202, result.text
        job = result.json()
        assert job["import"]["skipped"] == [{"name": "a.png", "reason": "unreadable", "sourceIndex": bad}]
        assert api.get(base + "/jobs/" + job["id"]).json()["import"] == job["import"]


def test_conflicting_class_folders_are_never_imported_as_normal(server):
    _, api = server
    created = api.post("/api/v2/projects", json={"name": "겹친 폴더", "variant": "goodbad", "normalLabel": "정상"})
    project = created.json()["id"]
    base = f"/api/v2/projects/{project}"
    paths = ["정상/a.png", "정상/불량/b.png", "양품/NG/c.png", "모음/OK/불량/d.png"]
    files = [("files", (path.split("/")[-1], png(dot=i), "image/png")) for i, path in enumerate(paths)]
    refused = api.post(base + "/imports", files=files, data={"relativePaths": paths, "label": "정상"})
    assert refused.status_code == 422 and refused.json()["code"] == "label_folder_conflict"
    assert photos(api, project)["counts"]["total"] == 0
    result = api.post(base + "/imports", files=files, data={"relativePaths": paths})
    assert result.status_code == 202, result.text
    assert {p["name"]: p["label"] for p in photos(api, project)["items"]} == {
        "a.png": "정상", "b.png": None, "c.png": None, "d.png": None,
    }


def test_project_variant_is_kept_and_returned(server):
    app, api = server
    created = api.post("/api/v2/projects", json={"name": "변형", "variant": "goodbad"})
    assert created.status_code == 201 and created.json()["variant"] == "goodbad"
    project = created.json()["id"]
    assert api.get(f"/api/v2/projects/{project}").json()["variant"] == "goodbad"
    listed = {row["id"]: row for row in api.get("/api/v2/projects").json()["items"]}
    assert listed[project]["variant"] == "goodbad"
    changed = api.patch(f"/api/v2/projects/{project}", json={"variant": "kinds", "name": "새 이름"})
    assert changed.status_code == 200 and changed.json()["variant"] == "kinds" and changed.json()["name"] == "새 이름"
    assert api.patch(f"/api/v2/projects/{project}", json={"variant": None}).json()["variant"] is None
    assert api.post("/api/v2/projects", json={"name": "x", "variant": "v" * 51}).status_code == 422
    assert api.post("/api/v2/projects", json={"name": "plain"}).json()["variant"] is None


def test_jobs_report_ledger_times_and_real_stages(server, trained):
    app, api = server
    project, model = trained
    done = api.get(f"/api/v2/projects/{project}/jobs/{model}").json()
    assert done["stage"] == "done" and done["engineStage"]
    assert done["createdAt"] <= done["startedAt"] <= done["finishedAt"]
    assert done["elapsedSeconds"] > 0 and done["epoch"] == done["epochs"] == 1
    again = api.get(f"/api/v2/projects/{project}/jobs/{model}").json()
    assert again["elapsedSeconds"] == done["elapsedSeconds"]  # a finished job's time does not keep growing
    imports = [jid for jid, job in state_of(app, project)["jobs"].items() if job["kind"] == "import"]
    view = api.get(f"/api/v2/projects/{project}/jobs/{imports[0]}").json()
    assert view["stage"] == "done" and view["startedAt"] and view["finishedAt"]


def test_delete_photos_and_manage_labels(server):
    app, api = server
    project = create(api, "정리")
    imported(api, project, per_label=4, offset=6000)
    items = photos(api, project)["items"]
    ok = [p for p in items if p["label"] == "OK"]
    one = api.delete(f"/api/v2/projects/{project}/photos/{ok[0]['id']}")
    assert one.status_code == 200 and one.json()["counts"]["labels"] == {"NG": 4, "OK": 3}
    assert api.delete(f"/api/v2/projects/{project}/photos/{ok[0]['id']}").status_code == 404
    # A bulk delete is all or nothing: one unknown id deletes nothing
    bad = api.post(f"/api/v2/projects/{project}/photos/delete", json={"ids": [ok[1]["id"], "p_" + "0" * 32]})
    assert bad.status_code == 404 and photos(api, project)["counts"]["total"] == 7
    many = api.post(f"/api/v2/projects/{project}/photos/delete", json={"ids": [ok[1]["id"], ok[2]["id"]]})
    assert many.status_code == 200 and many.json()["counts"]["labels"] == {"NG": 4, "OK": 1}
    # Empty label, rename, delete
    created = api.post(f"/api/v2/projects/{project}/labels", json={"name": "긁힘"})
    assert created.status_code == 201 and created.json()["counts"]["labels"]["긁힘"] == 0
    assert api.post(f"/api/v2/projects/{project}/labels", json={"name": "ok"}).json()["code"] == "label_exists"
    assert api.get(f"/api/v2/projects/{project}").json()["labels"] == ["NG", "OK", "긁힘"]
    refused = api.post(f"/api/v2/projects/{project}/training", json={})
    assert refused.status_code == 422 and refused.json()["code"] == "not_enough_photos"
    moved = relabel(api, project, ok[3], "긁힘")
    assert moved.json()["counts"]["labels"] == {"NG": 4, "OK": 0, "긁힘": 1}  # OK stays as an empty label
    renamed = api.patch(f"/api/v2/projects/{project}/labels/{'긁힘'}", json={"name": "Scratch"})
    assert renamed.status_code == 200 and renamed.json()["counts"]["labels"] == {"NG": 4, "OK": 0, "Scratch": 1}
    photo = next(p for p in photos(api, project)["items"] if p["id"] == ok[3]["id"])
    assert photo["label"] == "Scratch" and api.get(photo["thumbnailUrl"]).status_code == 200
    assert api.patch(f"/api/v2/projects/{project}/labels/Scratch", json={"name": "ng"}).json()["code"] == "label_exists"
    assert api.patch(f"/api/v2/projects/{project}/labels/Scratch", json={"name": "scratch"}).json()["labels"] == ["NG", "OK", "scratch"]
    assert api.delete(f"/api/v2/projects/{project}/labels/scratch").json()["code"] == "label_not_empty"
    assert api.delete(f"/api/v2/projects/{project}/labels/OK").json()["labels"] == ["NG", "scratch"]
    assert api.delete(f"/api/v2/projects/{project}/labels/OK").status_code == 404
    folders = sorted(p.name for p in next(Path(app.state.project_dir).glob(f"*-{project}/v2/photos")).iterdir())
    from backend.api.v2.store import class_folder
    assert folders == sorted(map(class_folder, ("NG", "scratch")))  # an empty label never has a folder (no class without photos)


def test_model_report_shows_a_missed_defect_with_its_photo(server, monkeypatch):
    """A model that let a defect pass still gets its report, and the missed photo is pictured in it."""
    app, api = server
    project = create(api, "놓친 불량 보고서")
    imported(api, project, per_label=4, offset=7400)
    model = train(api, project)["modelId"]
    from backend.api.v2 import report_tables
    from backend.tests.test_api_v2_reports import files
    evaluated = report_tables.model_rows
    missed = []

    def with_a_missed_defect(request, project_, model_id):
        result, state, entry, policy, rows, known = evaluated(request, project_, model_id)
        row = next(r for r in rows if (state["photos"].get(r.get("photoId")) or {}).get("sha256"))
        row.update(defective=True, truth="NG", verdict="OK", verdictAtThreshold="OK")
        missed.append(row["name"])
        return result, state, entry, policy, rows, known

    monkeypatch.setattr(report_tables, "model_rows", with_a_missed_defect)
    html, _, _ = files(api, api.post(f"/api/v2/projects/{project}/models/{model}/reports"))
    assert missed
    pictured = f'<td>{missed[0]}<img alt="판정 근거 사진" src="data:image/jpeg;base64,'
    assert any(line.startswith(pictured) for line in html.split("<tr>"))


def test_detection_search_without_candidates_picks_its_own(server, monkeypatch):
    """A search request that names no candidates reads the project's boxes to choose them; it must not fail there."""
    app, api = server
    from backend.api.v2 import search_jobs
    from backend.api.v2.errors import ApiV2Error
    project = create(api, "후보 없는 탐색", task="detection")
    chosen = []

    def stop_before_training(request, project_, candidates, max_runs, **kwargs):
        chosen.extend(candidates)
        raise ApiV2Error(409, "stopped_by_test", "시험이 학습 시작 전에 멈췄습니다.")

    monkeypatch.setattr(search_jobs, "submit", stop_before_training)
    response = api.post(f"/api/v2/projects/{project}/training/search", json={"maxRuns": 2})
    assert response.status_code == 409 and response.json()["code"] == "stopped_by_test", response.text
    assert len(chosen) == 2 and all(c.model != "oriented_yolox_tiny" for c in chosen)


def test_wrong_photo_keeps_its_photo_after_it_is_moved(server):
    app, api = server
    # The smoke model cannot separate the classes, so it almost always gets an evaluation photo wrong; the photos
    # that land in the evaluation split are drawn afresh for each project, and now and then it gets them all right.
    for attempt in range(5):
        project = create(api, f"옮긴 오답 {attempt}")
        imported(api, project, per_label=4, offset=7000 + attempt * 20)
        model = train(api, project)["modelId"]
        first = api.get(f"/api/v2/projects/{project}/models/{model}/results").json()
        if first["mistakes"]:
            break
    assert first["mistakes"]
    from backend.tests.test_api_v2_reports import files
    report_url = f"/api/v2/projects/{project}/models/{model}/reports"
    _, _, original_sheets = files(api, api.post(report_url))
    before = {p["id"]: p["split"] for p in photos(api, project)["items"]}
    imported(api, project, per_label=1, offset=7900)
    latest = {p["id"]: p["split"] for p in photos(api, project)["items"]}
    assert all(latest[pid] == split for pid, split in before.items())
    new_ids = latest.keys() - before.keys()
    assert len(new_ids) == 2 and all(latest[pid] in ("train", "val") for pid in new_ids)
    # The newly added photos change only the catalogue indicator, not the evaluation.
    _, _, added_sheets = files(api, api.post(report_url))
    wrong = first["mistakes"][0]["photo"]
    other = "NG" if wrong["label"] == "OK" else "OK"
    if other == "OK":
        # A missed defect becomes good only with a second person. Another defect label is an ordinary correction.
        refused = relabel(api, project, wrong, other, reason="원본의 표면을 다시 확인했습니다.")
        assert refused.status_code == 409 and refused.json()["code"] == "label_confirmation_required"
        other = "긁힘"
        assert api.post(f"/api/v2/projects/{project}/labels", json={"name": other}).status_code in (200, 201)
    assert relabel(api, project, wrong, other, reason="원본의 표면을 다시 확인했습니다.").status_code == 200
    after = api.get(f"/api/v2/projects/{project}/models/{model}/results")
    assert after.status_code == 200, after.text
    body = after.json()
    for key in ("evaluationOrientation", "evaluationRequired"):
        notice = body.pop(key)
        assert (notice["status"], notice["change"], notice["photos"]) == ("inputs", "labels", 1)
    assert body == first
    # A correction joins live revisions only on request. Its read must not alter the frozen evidence.
    edit_url = f"/api/v2/projects/{project}/models/{model}/results?includeCurrentLabels=true"
    editable = api.get(edit_url).json()
    target = editable.pop("currentLabels")[wrong["id"]]
    assert target == dict(label=other, revision=wrong["revision"] + 1, predictionAvailable=True)
    for key in ("evaluationOrientation", "evaluationRequired"):
        assert editable.pop(key) == after.json()[key]
    assert editable == first
    label_url = f"/api/v2/projects/{project}/photos/{wrong['id']}"
    stale = api.patch(label_url, json=dict(label=wrong["label"], revision=wrong["revision"], existingLabelOnly=True))
    assert stale.status_code == 409 and stale.json()["code"] == "revision_conflict"
    renamed = api.patch(label_url, json=dict(label="없는 이름표", revision=target["revision"], existingLabelOnly=True))
    assert renamed.status_code == 409 and renamed.json()["code"] == "revision_conflict"
    assert api.get(edit_url).json()["currentLabels"][wrong["id"]] == target
    assert len(first["splitDigest"]) == 64
    for field in ("splitDigest", "splitCounts", "evaluatedAt", "correct", "total", "confusion"):
        assert body[field] == first[field]
    assert [m["photo"]["id"] for m in body["mistakes"]] == [m["photo"]["id"] for m in first["mistakes"]]
    moved = next(m for m in body["mistakes"] if m["photo"]["id"] == wrong["id"])
    assert moved["photo"]["label"] == wrong["label"] and moved["truth"] == wrong["label"]  # truth as evaluated
    assert api.delete(f"/api/v2/projects/{project}/photos/{wrong['id']}").status_code == 200
    removed = api.get(f"/api/v2/projects/{project}/models/{model}/results").raise_for_status().json()
    for key in ("evaluationOrientation", "evaluationRequired"):
        notice = removed.pop(key)
        assert (notice["status"], notice["change"], notice["photos"]) == ("inputs", "gone", 1)
    assert removed == first
    gone = next(m for m in removed["mistakes"] if m["name"] == moved["name"])
    assert gone == moved
    assert api.get(edit_url).json()["currentLabels"][wrong["id"]] is None
    archived = api.get(gone["photo"]["thumbnailUrl"])
    assert archived.status_code == 200 and archived.headers["content-type"] == "image/jpeg"

    _, workbook, later_sheets = files(api, api.post(report_url))
    # All historical answers are identical. Apart from the document identity the live catalogue
    # indicator must change in exactly one cell, from unchanged to changed. The first sheet is the first page: it says
    # that its figures are of the training time (test_papers_first_page_2026_12_24.py).
    import re
    original_sheets, added_sheets = (sheets.split("</worksheet>", 1)[1] for sheets in (original_sheets, added_sheets))
    identity = r"\d{4}-\d{2}-\d{2}T[\d:.+-]+Z?|\d{4}-\d{2}-\d{2} \d{2}:\d{2}|RPT-[0-9A-F]{10}"
    indicator = r'(>데이터 변경</t></is></c><c [^>]+><is><t [^>]+>)없음(</t>)'
    expected, replacements = re.subn(indicator, r"\g<1>있음\g<2>", original_sheets)
    assert replacements == 1
    assert re.sub(identity, "", added_sheets) == re.sub(identity, "", expected)

    # Once an evaluated photo is gone the workbook separates the dated record from today's figures.
    from xml.etree import ElementTree
    from backend.api.v2.display_names import local_timestamp

    def rows(sheet):
        return [tuple("".join(cell.itertext()) for cell in row)
                for row in ElementTree.fromstring(sheet + "</worksheet>").findall(".//{*}row")]

    assert "이전 평가 기록 · 현재 검사 성능 아님" in workbook
    _, info, record, end = later_sheets.split("</worksheet>")
    assert end == ""
    reason = "평가한 사진 1장이 현재 목록에 없습니다."
    now = rows(re.sub(identity, "", info))
    previous = rows(re.sub(identity, "", expected.split("</worksheet>")[0]))
    assert now[:-4] == previous[:previous.index(("시험 사진", str(first["splitCounts"]["test"]))) + 1]
    assert now[-4:] == [("다시 평가 필요", reason + " 다시 평가할 시험 사진이 없으므로 다시 학습하십시오."),
                        ("놓친 불량", "다시 평가 필요"), ("과검출", "다시 평가 필요"), ("사람이 확인할 사진", "다시 평가 필요")]
    facts = first["evaluationFacts"]
    assert rows(record) == [
        ("항목", "값"), ("평가 시각", local_timestamp(first["evaluatedAt"])), ("평가 사진", str(first["total"])),
        ("불량 사진", str(facts["defects"])), ("놓친 불량", str(facts["missed"])),
        ("정답과 같게 분류한 사진", str(first["correct"])), ("사용 제한", reason)]


# ---------------------------------------------------------------- label roles, review verdict, project delete, resend

def test_verdict_rule():
    from backend.api.v2.verdict import DEFAULT_REVIEW_THRESHOLD, normal_classes, verdict
    assert normal_classes(["좋음", "나쁨"], ["좋음"], None) == {"좋음"}
    assert normal_classes(["좋음", "나쁨"], [], None) == set()           # no recorded and no recognised name
    assert normal_classes(["OK", "NG"], [], None) == {"OK"}              # built-in names only as a fallback
    assert normal_classes(["OK", "NG"], ["ng"], None) == {"NG"}          # the recorded role wins, any case
    assert normal_classes(["OK", "NG"], ["합격"], None) == {"OK"}        # recorded label not in this model
    assert verdict("좋음", 0.9, set()) is None
    assert verdict("좋음", 0.9, {"좋음"}) == "OK" and verdict("나쁨", 0.9, {"좋음"}) == "NG"
    assert verdict("좋음", 0.59, {"좋음"}) == "REVIEW" and DEFAULT_REVIEW_THRESHOLD == 0.6
    assert verdict("좋음", 0.59, {"좋음"}, review_threshold=0.5) == "OK"
    assert verdict("나쁨", None, {"좋음"}) == "NG"


def state_of(app, project):
    from backend.api.v2 import store
    folder, = Path(app.state.project_dir).glob(f"*-{project}")
    return store.read_state({"project_dir":str(folder), "task":json.loads((folder/"project.json").read_text(encoding="utf-8"))["task"]})


def test_recorded_normal_label_drives_pass_fail_and_review(server):
    app, api = server
    created = api.post("/api/v2/projects", json={"name": "양품", "variant": "goodbad", "normalLabel": "좋음",
                                                 "reviewThreshold": 0})
    assert created.status_code == 201 and created.json()["normalLabel"] == "좋음"
    assert created.json()["reviewThreshold"] == 0
    project = created.json()["id"]
    imported(api, project, labels=("좋음", "나쁨"), per_label=4, offset=8000)
    model = train(api, project)["modelId"]

    def judge():
        response = api.post(f"/api/v2/projects/{project}/models/{model}/predict",
                            files={"file": ("n.png", png(dot=8100), "image/png")})
        assert response.status_code == 200, response.text
        return response.json()

    body = judge()
    assert body["verdict"] == ("REVIEW" if body["prediction"] == "좋음" else "NG")
    # Review below the threshold
    assert api.patch(f"/api/v2/projects/{project}", json={"reviewThreshold": 0.99}).json()["reviewThreshold"] == 0.99
    assert judge()["verdict"] == "REVIEW"
    # The default is looser than .99: a reset is refused as any looser value is.
    reset = api.patch(f"/api/v2/projects/{project}", json={"reviewThreshold": None})
    assert (reset.status_code, reset.json()["code"]) == (422, "looser_pass_rule")
    assert api.patch(f"/api/v2/projects/{project}", json={"reviewThreshold": 1.5}).status_code == 422
    stored_threshold(app, project, None)
    assert api.get(f"/api/v2/projects/{project}").json()["reviewThreshold"] == 0.6
    stored_threshold(app, project, 0)
    # Renaming the normal label keeps the role, also for the model trained with the old name
    renamed = api.patch(f"/api/v2/projects/{project}/labels/좋음", json={"name": "합격"})
    assert renamed.json()["normalLabel"] == "합격"
    body = judge()
    assert body["prediction"] in {"좋음", "나쁨"} and body["verdict"] == ("REVIEW" if body["prediction"] == "좋음" else "NG")
    # The model still answers with the old name of the good label. A defect label that took it would make every
    # defect passed under that name look correct, so the rename is refused.
    refused = api.patch(f"/api/v2/projects/{project}/labels/나쁨", json={"name": "좋음"})
    assert refused.status_code == 409 and refused.json()["code"] == "label_name_used"
    # A new label may not take it either
    refused = api.post(f"/api/v2/projects/{project}/labels", json={"name": "좋음"})
    assert refused.status_code == 409 and refused.json()["code"] == "label_name_used"
    assert state_of(app, project)["normal_aliases"] == ["좋음"]
    api.post(f"/api/v2/projects/{project}/labels", json={"name": "우수"}).raise_for_status()
    assert api.get(f"/api/v2/projects/{project}").json()["normalLabel"] == "합격"
    # Changing the role later must name an existing label; null clears it
    assert save_good_label(api, f"/api/v2/projects/{project}", "없는것").status_code == 404
    assert save_good_label(api, f"/api/v2/projects/{project}", "우수").json()["normalLabel"] == "우수"
    assert save_good_label(api, f"/api/v2/projects/{project}", None).json()["normalLabel"] is None
    assert judge()["verdict"] is None  # 합격/좋음 are not built-in normal names
    # Deleting the (empty) normal label removes the role
    api.post(f"/api/v2/projects/{project}/labels", json={"name": "보류"})
    save_good_label(api, f"/api/v2/projects/{project}", "보류")
    deleted = api.delete(f"/api/v2/projects/{project}/labels/보류")
    assert deleted.json()["normalLabel"] is None


@pytest.mark.parametrize("variant", ["goodbad", "kinds", None])
def test_no_good_label_is_distinct_from_legacy_automatic_roles(server, variant):
    from backend.api.v2 import inspection, store, verdict

    app, api = server
    created = api.post("/api/v2/projects", json={"name": "종류 기준", "variant": variant})
    created.raise_for_status()
    project = created.json()["id"]
    url = "/api/v2/projects/" + project
    labels = ["합격", "REVIEW"]
    for name in labels:
        api.post(url + "/labels", json={"name": name}).raise_for_status()

    def roles(expected):
        state = state_of(app, project)
        assert verdict.normal_classes(labels, store.normal_names(state), {"합격": "normal"}) == expected
        mode = inspection.classification_mode({"task": "classification"}, "model", state, meta={"classes": labels})
        assert mode == ("inspection" if expected else "sorting")

    roles(set() if variant else {"합격"})
    # Merely changing display metadata must not change the policy.
    api.patch(url, json={"variant": None if variant else "kinds"}).raise_for_status()
    roles(set() if variant else {"합격"})
    save_good_label(api, url, "REVIEW").raise_for_status()
    roles({"REVIEW"})
    save_good_label(api, url, None).raise_for_status()
    roles(set())


def test_built_in_normal_name_still_gives_a_verdict_with_the_default_review(server, trained):
    app, api = server
    project, model = trained
    view = api.get(f"/api/v2/projects/{project}").json()
    assert view["normalLabel"] is None and view["reviewThreshold"] == 0.6
    body = api.post(f"/api/v2/projects/{project}/models/{model}/predict",
                    files={"file": ("n.png", png(dot=202), "image/png")}).json()
    expected = "REVIEW" if body["confidence"] < 0.6 or body["prediction"] == "OK" else "NG"
    assert body["verdict"] == expected


def test_import_resend_with_the_same_idempotency_key_adds_nothing(server):
    app, api = server
    project = create(api, "재전송")
    files, data = folder_drop(per_label=2, offset=9000)
    first = api.post(f"/api/v2/projects/{project}/imports", files=files, data=data, headers={"Idempotency-Key": "drop-1"})
    assert first.status_code == 202 and first.json()["idempotentReplay"] is False
    again = api.post(f"/api/v2/projects/{project}/imports", files=files, data=data, headers={"Idempotency-Key": "drop-1"})
    assert again.status_code == 202 and again.json()["idempotentReplay"] is True
    assert again.json()["id"] == first.json()["id"]
    wait(api, project, first.json()["id"])
    assert photos(api, project)["counts"]["total"] == 4
    other, other_data = folder_drop(per_label=2, offset=9100)
    conflict = api.post(f"/api/v2/projects/{project}/imports", files=other, data=other_data,
                        headers={"Idempotency-Key": "drop-1"})
    assert conflict.status_code == 409 and conflict.json()["code"] == "idempotency_conflict"
    assert api.post(f"/api/v2/projects/{project}/imports", files=files, data=data,
                    headers={"Idempotency-Key": "bad key!"}).status_code == 422
    assert photos(api, project)["counts"]["total"] == 4
    # Without a key a resend is a new request (the copies are marked duplicateOf)
    plain = api.post(f"/api/v2/projects/{project}/imports", files=files, data=data)
    wait(api, project, plain.json()["id"])
    listing = photos(api, project)
    assert listing["counts"]["total"] == 8 and listing["duplicateCount"] == 4


def test_delete_project_removes_only_its_folder_and_refuses_while_training(server):
    app, api = server
    keep = create(api, "남길 프로젝트")
    imported(api, keep, per_label=2, offset=9500)
    project = create(api, "지울 프로젝트")
    imported(api, project, per_label=3, offset=9600)
    root = Path(app.state.project_dir)
    folder = next(root.glob(f"*-{project}"))
    job = api.post(f"/api/v2/projects/{project}/training", json={"speed": "precise"}).json()["id"]
    refused = api.delete(f"/api/v2/projects/{project}")
    assert refused.status_code == 409 and refused.json()["code"] == "training_running" and folder.is_dir()
    api.post(f"/api/v2/projects/{project}/jobs/{job}/cancel")
    assert wait(api, project, job)["state"] == "stopped"
    # Open in the old desktop renderer: refused
    from backend.api.routes_project import _load_project_unfenced
    app.state.current_project = _load_project_unfenced(folder)
    try:
        assert api.delete(f"/api/v2/projects/{project}").json()["code"] == "project_open"
    finally:
        app.state.current_project = None
    deleted = api.delete(f"/api/v2/projects/{project}")
    assert deleted.status_code == 200, deleted.text
    body = deleted.json()
    assert body["deleted"] == project and body["recoverable"] is False and body["complete"] is True
    assert body["removed"]["photos"] == 6 and body["removed"]["trainingRuns"] == 1 and body["removed"]["bytes"] > 0
    assert not folder.exists() and not list(root.glob(f".deleted-{project}-*"))
    assert api.get(f"/api/v2/projects/{project}").status_code == 404
    assert project not in {row["id"] for row in api.get("/api/v2/projects").json()["items"]}
    assert photos(api, keep)["counts"]["total"] == 4  # the other project is untouched
    assert api.delete(f"/api/v2/projects/{project}").status_code == 404


def test_duration_estimate_uses_finished_matching_run(server, trained):
    _, api = server
    project, jid = trained
    base = f"/api/v2/projects/{project}"
    job = wait(api, project, jid, until=("failed", "stopped"),
               condition=lambda row: row["state"] == "done" and row.get("finishedAt"), timeout=30)
    assert job["state"] == "done" and job["finishedAt"], job
    view = api.get(base+"/training/estimate").raise_for_status().json()
    assert view["basis"]["task"] == "classification"
    assert {"jobId":jid,"seconds":job["elapsedSeconds"]} in view["basis"]["samples"]
    assert view["estimatedSeconds"] > 0
    assert api.get(base+"/training/estimate?speed=precise").json()["basis"] is None


def test_estimate_after_done_before_the_ledger_commits(server, monkeypatch):
    from backend.api.routes_training import TrainingLedgerLink

    _, api = server
    project = create(api)
    imported(api, project)
    base = f"/api/v2/projects/{project}"
    entered, release, committed = threading.Event(), threading.Event(), threading.Event()
    submitted = threading.Event()
    finish = TrainingLedgerLink.finished

    def paused(link, status, error=None):
        if not submitted.wait(30) or link.job_id != jid:
            return finish(link, status, error)
        entered.set()
        if not release.wait(240):
            return finish(link, status, error)
        finish(link, status, error)
        committed.set()

    # The worker has published the model and released its lock when it calls finished.
    monkeypatch.setattr(TrainingLedgerLink, "finished", paused)
    try:
        started = api.post(base + "/training", json={"speed": "fast"}).raise_for_status()
        jid = started.json()["id"]
        submitted.set()
        assert entered.wait(180), f"{jid} did not reach ledger completion"
        first = api.get(base + "/jobs/" + jid).raise_for_status().json()
        assert first["state"] == "running" and first["stage"] == "finishing", first
        assert not first.get("modelId")
        wait_for_model_timings()
    finally:
        release.set()
    assert committed.wait(60), f"{jid} did not finish writing the ledger"
    first = wait(api, project, jid)
    assert first["state"] == "done", first
    estimate = api.get(base + "/training/estimate").raise_for_status().json()
    # No further read should be needed to record the sample.
    job = api.get(base + "/jobs/" + jid).raise_for_status().json()
    assert job["finishedAt"] and job["elapsedSeconds"] > 0, job
    sample = {"jobId": jid, "seconds": job["elapsedSeconds"]}
    again = api.get(base + "/training/estimate").raise_for_status().json()
    assert sample in again["basis"]["samples"], again
    assert sample in estimate["basis"]["samples"], estimate


def test_classification_model_list_reads_only_jobs_and_metadata(server, monkeypatch):
    from backend.api.v2 import photo_pages

    _, api = server
    project = create(api)
    original = photo_pages.records

    def records(db, table, where=""):
        assert table != "photos", "listing models must not decode the photo catalogue"
        return original(db, table, where)

    monkeypatch.setattr(photo_pages, "records", records)
    assert api.get(f"/api/v2/projects/{project}/models").json() == {"items": [], "activeModelId": None}


def test_worker_evaluates_once_without_holding_the_project(server, monkeypatch, caplog):
    from backend.api import routes_training
    from backend.api.v2 import durations, model_timing, routes, store, training_curves
    from backend.assistant.comparison_preview import preview_comparison
    from backend.tests.test_operating_model import _project

    app, api = server
    pid = create(api, "학습 종료와 조회")
    imported(api, pid, offset=1750)
    project = _project(app, pid)
    entered, release, queued, resume, curve = (threading.Event() for _ in range(5))
    calls = []
    evaluate = routes._evaluate

    def held(request, current, mid, *args, **kwargs):
        if current["id"] == pid:
            calls.append(mid)
            entered.set()
            assert release.wait(60)
        return evaluate(request, current, mid, *args, **kwargs)

    def measure(*args):
        calls.append("timing")
        queued.set()
        assert resume.wait(60)
        raise RuntimeError("timing unavailable")

    def final_curve(*args):
        calls.append("curve")
        curve.set()
        raise OSError("curve unavailable")

    def unavailable(*args):
        calls.append("duration")
        raise OSError("estimate unavailable")

    monkeypatch.setattr(routes, "_evaluate", held)
    monkeypatch.setattr(durations, "record", unavailable)
    monkeypatch.setattr(model_timing, "after_training", measure)
    monkeypatch.setattr(training_curves, "observe", final_curve)
    base = f"/api/v2/projects/{pid}"
    started = api.post(base + "/training", json={"speed": "fast"}).raise_for_status()
    mid = started.json()["id"]
    lock = store.project_lock(project)
    try:
        assert entered.wait(180)
        assert lock.acquire(timeout=5), "evaluation held the project lock"
        lock.release()
        assert api.get(base).raise_for_status().json()["id"] == pid
        manager, jobs = routes_training.training_job_manager, routes_training.job_ledger()
        assert routes_training._own_data_folder(jobs.path.parent)
        routes_training._ledger_maintenance_tick(manager, jobs)
        assert calls == [mid]
        release.set()
        assert queued.wait(60)
        if lock.acquire(blocking=False):
            lock.release()
            pytest.fail("done was visible before timing was queued")
    finally:
        release.set()
        resume.set()
    assert curve.wait(60)
    from backend.tests.test_crosscheck_paths import until
    until(lambda: f"Could not record final training curve for {mid}" in caplog.text)
    assert wait(api, pid, mid)["state"] == "done"
    assert store.job_entry(project, mid)["last_state"] == "done"
    assert preview_comparison(project, {"administrator": True}, [mid])["comparisonSplit"] == "val"
    assert calls == [mid, "duration", "timing", "curve"]
    for what in ("record training duration", "queue model timing", "record final training curve"):
        assert f"Could not {what} for {mid}" in caplog.text
