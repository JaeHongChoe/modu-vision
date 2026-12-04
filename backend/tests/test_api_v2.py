"""/api/v2 classification journey on CPU with a tiny generated dataset (docs/rebuild/api-v2.md).

One module-scoped app trains twice (a 1-epoch run and a cancelled 100-epoch run) with the facade's smoke training
profile: ResNet-18 without downloaded weights, 64 px, batch 4. Every call goes over HTTP through the real middleware
stack with the process token, like the browser adapter will.
"""
from __future__ import annotations

import io
import json
import threading
import time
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


def wait(api, project, job, until=("done", "failed", "stopped"), timeout=180, condition=None):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        response = api.get(f"/api/v2/projects/{project}/jobs/{job}")
        assert response.status_code == 200, response.text
        view = response.json()
        if view["state"] in until or (condition and condition(view)):
            return view
        time.sleep(0.5)
    raise AssertionError(f"job {job} did not reach {until}: {view}")


def create(api, name="분류", task="classification"):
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
    assert job["import"] == {"added": 16, "skipped": []}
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
    moved = api.patch(f"/api/v2/projects/{project}/photos/{photo['id']}", json={"label": "NG"})
    assert moved.status_code == 200, moved.text
    assert moved.json()["photo"]["id"] == photo["id"] and moved.json()["photo"]["label"] == "NG"
    assert moved.json()["counts"]["labels"] == {"NG": 9, "OK": 7}
    back = api.patch(f"/api/v2/projects/{project}/photos/{photo['id']}", json={"label": "OK"})
    assert back.json()["photo"]["label"] == "OK" and back.json()["photo"]["split"] == photo["split"]
    thumbnail = api.get(photo["thumbnailUrl"])
    assert thumbnail.status_code == 200 and thumbnail.headers["content-type"] == "image/jpeg"
    started = api.post(f"/api/v2/projects/{project}/training", json={"speed": "fast"})
    assert started.status_code == 202, started.text
    model = started.json()["id"]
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
    assert saved["displayName"].endswith(" UTC") and model not in saved["displayName"]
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


def test_journey_predict_one_new_photo(server, trained):
    app, api = server
    project, model = trained
    response = api.post(f"/api/v2/projects/{project}/models/{model}/predict",
                        files={"file": ("new.png", png(dot=200), "image/png")})
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["prediction"] in {"OK", "NG"} and body["verdict"] in {"OK", "NG", "REVIEW"}
    assert 0 < body["confidence"] <= 1
    assert not list((Path(app.state.project_dir)).glob("*/v2/predict/*")), "the uploaded photo is not kept"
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
        return api.patch(f"/api/v2/projects/{project}/photos/{photo['id']}", json={"label": "OK" if photo["label"] == "NG" else "NG"})
    with ThreadPoolExecutor(max_workers=20) as pool:
        responses = list(pool.map(edit, range(20)))
    assert all(r.status_code == 200 for r in responses)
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
    labeled = api.patch(f"/api/v2/projects/{project}/photos/{by_name['loose.png']['id']}", json={"label": "NG"})
    assert labeled.json()["photo"]["label"] == "NG" and labeled.json()["photo"]["split"] in {"train", "val"}
    cleared = api.patch(f"/api/v2/projects/{project}/photos/{by_name['OK-1.png']['id']}", json={"label": None})
    cleared_photo = cleared.json()["photo"]
    assert cleared_photo.pop("reviewedBy") == "process-token" and cleared_photo.pop("reviewedAt") > 0
    assert cleared_photo | {"thumbnailUrl": None} == {
        "id": by_name["OK-1.png"]["id"],
        "name": "OK-1.png",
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
    joined = api.patch(f"/api/v2/projects/{project}/photos/{by_name['copy.png']['id']}", json={"label": "ng"})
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
                moved = client.patch(f"/api/v2/projects/{project}/photos/{photo['id']}", json={"label": labels[1]})
                assert moved.status_code == 200, moved.text
                client.patch(f"/api/v2/projects/{project}/photos/{photo['id']}", json={"label": labels[0]})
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
    assert api.patch(f"/api/v2/projects/{b}/photos/{photos_a[0]['id']}", json={"label": "nut"}).status_code == 404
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


def test_predict_with_a_normal_class_fills_the_verdict_from_the_top_label(server, trained):
    app, api = server
    project, model = trained
    assert api.patch(f"/api/v2/projects/{project}", json={"reviewThreshold": 0}).status_code == 200
    try:
        body = api.post(f"/api/v2/projects/{project}/models/{model}/predict",
                        files={"file": ("new.png", png(dot=201), "image/png")}).json()
        assert body["verdict"] == ("OK" if body["prediction"] == "OK" else "NG")
    finally:
        api.patch(f"/api/v2/projects/{project}", json={"reviewThreshold": None})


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
    moved = api.patch(f"/api/v2/projects/{project}/photos/{ok[3]['id']}", json={"label": "긁힘"})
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


def test_wrong_photo_keeps_its_photo_after_it_is_moved(server):
    app, api = server
    project = create(api, "옮긴 오답")
    imported(api, project, per_label=4, offset=7000)
    model = train(api, project)["modelId"]
    first = api.get(f"/api/v2/projects/{project}/models/{model}/results").json()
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
    wrong = first["mistakes"][0]["photo"]
    other = "NG" if wrong["label"] == "OK" else "OK"
    assert api.patch(f"/api/v2/projects/{project}/photos/{wrong['id']}", json={"label": other}).status_code == 200
    after = api.get(f"/api/v2/projects/{project}/models/{model}/results")
    assert after.status_code == 200, after.text
    body = after.json()
    assert body == first
    assert len(first["splitDigest"]) == 64
    for field in ("splitDigest", "splitCounts", "evaluatedAt", "correct", "total", "confusion"):
        assert body[field] == first[field]
    assert [m["photo"]["id"] for m in body["mistakes"]] == [m["photo"]["id"] for m in first["mistakes"]]
    moved = next(m for m in body["mistakes"] if m["photo"]["id"] == wrong["id"])
    assert moved["photo"]["label"] == wrong["label"] and moved["truth"] == wrong["label"]  # truth as evaluated
    assert api.delete(f"/api/v2/projects/{project}/photos/{wrong['id']}").status_code == 200
    gone = next(m for m in api.get(f"/api/v2/projects/{project}/models/{model}/results").json()["mistakes"]
                if m["name"] == moved["name"])
    assert gone == moved
    archived = api.get(gone["photo"]["thumbnailUrl"])
    assert archived.status_code == 200 and archived.headers["content-type"] == "image/jpeg"

    _, _, later_sheets = files(api, api.post(report_url))
    # Only the report generation time is expected to change.
    import re
    timestamp = r"\d{4}-\d{2}-\d{2}T[\d:.+-]+Z?"
    assert re.sub(timestamp, "", later_sheets) == re.sub(timestamp, "", original_sheets)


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
    assert body["verdict"] == ("OK" if body["prediction"] == "좋음" else "NG")
    # Review below the threshold
    assert api.patch(f"/api/v2/projects/{project}", json={"reviewThreshold": 0.99}).json()["reviewThreshold"] == 0.99
    assert judge()["verdict"] == "REVIEW"
    assert api.patch(f"/api/v2/projects/{project}", json={"reviewThreshold": None}).json()["reviewThreshold"] == 0.6
    assert api.patch(f"/api/v2/projects/{project}", json={"reviewThreshold": 1.5}).status_code == 422
    api.patch(f"/api/v2/projects/{project}", json={"reviewThreshold": 0})
    # Renaming the normal label keeps the role, also for the model trained with the old name
    renamed = api.patch(f"/api/v2/projects/{project}/labels/좋음", json={"name": "합격"})
    assert renamed.json()["normalLabel"] == "합격"
    body = judge()
    assert body["prediction"] in {"좋음", "나쁨"} and body["verdict"] == ("OK" if body["prediction"] == "좋음" else "NG")
    # Another label taking the old name is not normal
    api.patch(f"/api/v2/projects/{project}/labels/나쁨", json={"name": "좋음"})
    assert "좋음" not in state_of(app, project)["normal_aliases"]
    assert api.get(f"/api/v2/projects/{project}").json()["normalLabel"] == "합격"
    # Changing the role later must name an existing label; null clears it
    assert api.patch(f"/api/v2/projects/{project}", json={"normalLabel": "없는것"}).status_code == 404
    assert api.patch(f"/api/v2/projects/{project}", json={"normalLabel": "좋음"}).json()["normalLabel"] == "좋음"
    assert api.patch(f"/api/v2/projects/{project}", json={"normalLabel": None}).json()["normalLabel"] is None
    assert judge()["verdict"] is None  # 합격/좋음 are not built-in normal names
    # Deleting the (empty) normal label removes the role
    api.post(f"/api/v2/projects/{project}/labels", json={"name": "보류"})
    api.patch(f"/api/v2/projects/{project}", json={"normalLabel": "보류"})
    deleted = api.delete(f"/api/v2/projects/{project}/labels/보류")
    assert deleted.json()["normalLabel"] is None


def test_built_in_normal_name_still_gives_a_verdict_with_the_default_review(server, trained):
    app, api = server
    project, model = trained
    view = api.get(f"/api/v2/projects/{project}").json()
    assert view["normalLabel"] is None and view["reviewThreshold"] == 0.6
    body = api.post(f"/api/v2/projects/{project}/models/{model}/predict",
                    files={"file": ("n.png", png(dot=202), "image/png")}).json()
    expected = "REVIEW" if body["confidence"] < 0.6 else ("OK" if body["prediction"] == "OK" else "NG")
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


def test_duration_estimate_uses_finished_matching_run(server,trained):
    _, api = server
    project, jid = trained
    base = f"/api/v2/projects/{project}"
    view = api.get(base+"/training/estimate").json()
    job = api.get(base+"/jobs/"+jid).json()
    assert view["basis"]["task"] == "classification"
    assert {"jobId":jid,"seconds":job["elapsedSeconds"]} in view["basis"]["samples"]
    assert view["estimatedSeconds"] > 0
    assert api.get(base+"/training/estimate?speed=precise").json()["basis"] is None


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
