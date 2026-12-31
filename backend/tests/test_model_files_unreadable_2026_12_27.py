"""A lost description belongs to one model. No other project or choice depends on it."""
from datetime import datetime, timezone
import json
import os
import threading
from pathlib import Path
from types import SimpleNamespace

import pytest

from backend.tests.model_fixture import write_model
from backend.api.v2 import home_summary, inspection, line_inference, listed_files, routes, store
from backend.api.v2.errors import ApiV2Error
from backend.tests.test_earlier_good_name_by_a_photo_2026_12_26 import CRACK, MODEL, OLD, site  # noqa: F401
from backend.tests.stored_result_models import HARMED, WHOLE, two  # noqa: F401
from backend.tests.test_api_v2 import png, server  # noqa: F401

REAL_MODEL = routes._model
GRAPHS = dict(classification="classifier", detection="detector", segmentation="segmenter", anomaly="patchcore",
              patch="patch", anomalib="patchcore")
BROKEN = dict(empty=b"", cut=b'{"classes":', encoding=b"\xff", array=b"[]", text=b'"x"', number=b"2",
              null=b"null", boolean=b"true", object=b"{}", deep=b"[" * 100000, huge=b"9" * 400, nan=b"NaN")


def corruptions(kind, original):
    yield "absent", None
    yield "directory", None
    yield from BROKEN.items()
    needed = dict(classification=("classes", "input_size", "passGate", "targetReviewShare"),
                  detection=("classes", "input_size", "confidence"), segmentation=("classes", "input_size"),
                  patch=("classes", "threshold", "patchSize", "stride", "normalClasses"),
                  anomaly=("targetReviewShare", "tileSize", "overlap"))
    needed["anomalib"] = needed["anomaly"]
    for key in needed[kind]:
        yield key + " absent", json.dumps({k: v for k, v in original.items() if k != key}).encode()
    for key in (*needed[kind], "labels"):
        for value in (None, [None], "x", {}, True, 10 ** 399, float("nan")):
            yield f"{key}={value}", json.dumps(dict(original, **{key: value})).encode()


def fixture(two, kind, monkeypatch):
    task = {"patch": "classification", "anomalib": "anomaly"}.get(kind, kind)
    client, base, project = two(task, name=kind)
    # Use the real readiness gate. Only the training engine's receipt is a stand-in.
    monkeypatch.setattr(routes, "_model", REAL_MODEL)
    monkeypatch.setattr(routes, "_job_view", lambda *args, **kwargs: {"state": "done"})
    root = Path(project["models_dir"]) / HARMED
    path = root / ("patchcore-input.json" if task == "anomaly" else "model_meta.json")
    original = json.loads(path.read_text())
    if kind == "anomalib":
        original = write_model(root, "anomaly", anomalyMethod="fastflow", inputMode="whole")
    elif kind == "classification":
        original = write_model(root, "frozen_classifier", passGate=dict(normalClass="OK", cutoff=.7))
    elif kind == "patch":
        (root / "classifier.onnx").rename(root / "patch.onnx")
        original = write_model(root, "patch", patchSize=64, threshold=.4)
    return client, base, project, path, original


def refused(response, damage):
    assert response.status_code == 409, (damage, response.url, response.text[:400])
    assert response.json()["code"] in ("model_not_ready", "model_files_changed", "model_files_unconfirmed")
    assert "모델 파일" in response.json()["message"]


@pytest.mark.parametrize("kind", GRAPHS)
def test_pages_and_admission(two, kind, monkeypatch):  # noqa: F811
    client, base, project, path, original = fixture(two, kind, monkeypatch)
    model = f"{base}/models/{HARMED}"
    photo = ("part.png", png(), "image/png")
    before = client.get(base + "/models").raise_for_status().json()["items"]
    assert not any(row.get("filesUnreadable") for row in before)
    good = next(row for row in before if row["id"] == WHOLE)
    with store.transaction(project) as state:
        state["activeModelId"] = HARMED
    try:
        for damage, content in corruptions(kind, original):
            if path.is_dir():
                path.rmdir()
            if content is None:
                path.unlink(missing_ok=True)
                if damage == "directory":
                    path.mkdir()
            else:
                path.write_bytes(content)
            for url in ("/api/v2/home", "/api/v2/projects", base, base + "/operations-status"):
                response = client.get(url)
                assert response.status_code == 200, (damage, url, response.text[:400])
                if url in ("/api/v2/home", "/api/v2/projects"):
                    key = "projectId" if url.endswith("/home") else "id"
                    listed = {item[key]: item for item in response.json()["items"]}
                    assert project["id"] in listed, damage
                    if key == "projectId":
                        assert listed[project["id"]]["nextAction"] == "retrain_model", damage
            rows = {r["id"]: r for r in client.get(base + "/models").raise_for_status().json()["items"]}
            assert rows[WHOLE] == good and rows[HARMED].get("filesUnreadable"), damage
            refused(client.get(model + "/results"), damage)
            refused(client.put(model + "/active", json={"reason": "시험"}), damage)
            refused(client.post(model + "/inspections/upload", files={"files": photo}), damage)
            reply = client.post(model + "/predict", files={"file": photo})
            if reply.status_code == 200:
                assert reply.json()["verdict"] == "REVIEW" and reply.json()["reason"] == "model_files_changed"
            else:
                refused(reply, damage)
            with pytest.raises(ApiV2Error, match="모델 파일"):
                line_inference.evaluate(SimpleNamespace(), project, HARMED, photo[1], photo[0])
            with pytest.raises(ApiV2Error, match="모델 파일"):
                inspection.load_watch_model(SimpleNamespace(), project, {"modelId": HARMED})
        assert client.get(f"{base}/models/{WHOLE}/designation-preview").status_code == 200
    finally:
        if path.is_dir():
            path.rmdir()
        path.write_text(json.dumps(original))


@pytest.mark.parametrize("kind", GRAPHS)
def test_a_measurement_that_could_not_be_made_takes_no_model_away(two, kind, monkeypatch):  # noqa: F811
    """A training without a defect among its validation photos wrote NaN, also in the released version."""
    from backend.api.v2 import model_description
    client, base, project, path, original = fixture(two, kind, monkeypatch)

    def answers():
        from backend.tests.evaluation_record import with_measured_files
        with_measured_files(project, HARMED)
        rows = {row["id"]: row for row in client.get(base + "/models").raise_for_status().json()["items"]}
        return rows[HARMED], [(reply.status_code, reply.json()) for reply in
                              (client.get(f"{base}/models/{HARMED}{url}") for url in ("/results", "/designation-preview"))]
    path.write_text(json.dumps(original))
    try:
        whole = answers()
        assert not whole[0].get("filesUnreadable") and [status for status, _ in whole[1]] == [200, 200]
        measured = {"val/Dice": float("nan"), "val/mIoU": 1.0, "rounds": [float("inf"), {"loss": float("-inf")}]}
        path.write_text(json.dumps(dict(original, validation_metrics=measured)))
        assert answers() == whole
        saved = model_description.file(path, required=True)
        assert saved["validation_metrics"] == {"val/Dice": None, "val/mIoU": 1.0, "rounds": [None, {"loss": None}]}
    finally:
        path.write_text(json.dumps(original))


@pytest.mark.parametrize("kind", GRAPHS)
def test_candidate_beside_a_whole_model(two, kind, monkeypatch):  # noqa: F811
    client, base, project, path, original = fixture(two, kind, monkeypatch)
    model = f"{base}/models/{HARMED}"
    path.write_bytes(b"[" * 100000)
    try:
        for url in ("/results", "/designation-preview", "/package"):
            refused(client.get(model + url), url)
        refused(client.post(model + "/reports"), "report")
        if kind == "classification":
            explanation = client.get(model + "/explanations/photos/p_" + "0" * 32).raise_for_status().json()
            assert not explanation["available"] and explanation["reasonCode"]
        if kind in ("classification", "detection", "segmentation"):
            refused(client.post(base + "/training", json={"advanced": {"warmStart": HARMED}}), "training")
        if kind in ("classification", "detection"):
            refused(client.get(model + "/evaluation-charts"), "chart")
        assert client.get(f"{base}/models/{WHOLE}/designation-preview").status_code == 200
        assert client.get(f"{base}/models/{WHOLE}/results").status_code == 200
    finally:
        path.write_text(json.dumps(original))


@pytest.mark.parametrize("kind", GRAPHS)
def test_missing_graph(two, kind, monkeypatch):  # noqa: F811
    client, base, project, path, _ = fixture(two, kind, monkeypatch)
    graph = path.parent / (GRAPHS[kind] + ".onnx")
    binary = graph.read_bytes()
    graph.unlink()
    try:
        for damage in ("missing", "empty", "directory"):
            if damage == "empty":
                graph.touch()
            if damage == "directory":
                graph.unlink()
                graph.mkdir()
            rows = {r["id"]: r for r in client.get(base + "/models").raise_for_status().json()["items"]}
            assert rows[HARMED]["filesUnreadable"] and not rows[WHOLE].get("filesUnreadable")
            refused(client.get(f"{base}/models/{HARMED}/results"), damage)
    finally:
        if graph.is_dir():
            graph.rmdir()
        graph.write_bytes(binary)


def test_live_next_photo(site, monkeypatch):  # noqa: F811
    from backend.engine.getitune_runtime import Classifier
    from backend.tests.test_crosscheck_paths import until

    place = site(OLD)
    place.move(CRACK)
    place.train(passGate=dict(normalClass=OLD, cutoff=.7))
    path = Path(place.project["models_dir"]) / MODEL / "model_meta.json"
    monkeypatch.setattr(Classifier, "predict", lambda self, image: (OLD, .99))
    sent = place.api.post(f"{place.base}/models/{MODEL}/inspections/watch", json=dict(folder="cam", quietSeconds=.1))
    run = f"{place.base}/inspections/{sent.raise_for_status().json()['id']}"
    try:
        (place.inbox / "first.png").write_bytes(place.picture())
        until(lambda: place.api.get(run).json().get("processed") == 1, 60)
        path.write_bytes(b"{")
        (place.inbox / "second.png").write_bytes(png(dot=8))
        until(lambda: place.api.get(run).json().get("processed") == 2, 60)
        rows = place.api.get(run + "/photos").raise_for_status().json()["items"]
        assert any(row["verdict"] == "REVIEW" and row["reasonCode"] == "model_files_changed" for row in rows)
    finally:
        place.api.post(run + "/cancel")
        until(lambda: not inspection._workers, 60)


def test_checked_link_and_held_bytes(tmp_path):
    from backend.api.v2 import model_description, stored_results
    from backend.engine import model_files

    linked = tmp_path / "model_meta.json"
    target = tmp_path / "other"
    linked.symlink_to(target)
    project = dict(task="classification", models_dir=tmp_path.parent)
    model = tmp_path.name
    good = b'{"classes":["OK","NG"]}'
    target.write_bytes(good)
    stored_results.described(project, model, linked.name)["classes"].clear()
    assert model_description.file(linked)["classes"] == ["OK", "NG"]
    held = model_files.ModelFiles(tmp_path, {}, {linked.name: good})
    target.write_bytes(b'{"classes":[null]}')
    with pytest.raises(model_description.Unread):
        stored_results.require(project, model, linked.name)
    with model_files.using(held):
        assert stored_results.file(project, model, linked.name)["classes"] == ["OK", "NG"]
    target.write_bytes(good)
    broken = model_files.ModelFiles(tmp_path, {}, {linked.name: b'{"classes":null}'})
    with pytest.raises(model_description.Unread):
        model_description.bound(broken)


def test_home_waits_for_the_files_of_a_recorded_evaluation(two, monkeypatch):  # noqa: F811
    from backend.engine import model_files

    # A new file cannot populate the ordinary digest cache yet.
    monkeypatch.setattr(model_files, "_settled", lambda stamp: False)
    client, _, project = two("classification")

    def home():
        rows = client.get("/api/v2/home").raise_for_status().json()["items"]
        return next(row for row in rows if row["projectId"] == project["id"])

    first = home()
    # What the evaluation allows is not known. The pass is held whatever it says, and that is told.
    assert first["automaticPassHeld"] is True and first["passCriterion"] is None, first
    listed_files._reader.submit(int).result(timeout=30)
    known = home()
    assert known["automaticPassHeld"] is True and known["passCriterion"]["certification"]["met"] is True


@pytest.fixture
def keeping(monkeypatch):
    """The first page keeps its answers: the files were left alone for long, and the change watch speaks."""
    from backend.api.v2 import at_rest, drift_watch, shared_cards

    monkeypatch.setattr(at_rest, "settled", lambda *_: True)
    monkeypatch.setattr(drift_watch, "speaks", lambda directory: True)
    shared_cards.forget()
    yield
    shared_cards.forget()


def test_home_keeps_no_answer_that_lacks_the_model_files(two, monkeypatch, keeping):  # noqa: F811
    """The files are older than the evaluation, and the look for the certification fails once. No reading is under way then, and
    no file changes afterwards. The next page has to look again."""
    from backend.engine import model_files

    monkeypatch.setattr(model_files, "_settled", lambda stamp: False)
    client, _, project = two("classification")
    old = datetime(2026, 12, 1, tzinfo=timezone.utc).timestamp()
    for file in (Path(project["models_dir"]) / WHOLE).rglob("*"):
        os.utime(file, (old, old))
    look, blind = listed_files.digests, [True]
    monkeypatch.setattr(listed_files, "digests", lambda root, at=None, noted=None: None if blind and at is None else look(root, at, noted))

    def home():
        rows = client.get("/api/v2/home").raise_for_status().json()["items"]
        return next(row for row in rows if row["projectId"] == project["id"])

    first = home()
    assert first["automaticPassHeld"] is True and first["passCriterion"] is None, first
    blind.clear()
    home()   # starts the reading
    listed_files._reader.submit(int).result(timeout=30)
    assert home()["passCriterion"]["certification"]["met"] is True


def test_home_tells_a_recorded_stop_while_the_files_are_checked(two, monkeypatch, keeping):  # noqa: F811
    """The digests are held back: the allowance is not known, and every stop on record is told at once (R781). Such an answer
    is not kept for the next page: the end of the reading changes no file."""
    from backend.api.v2 import calibration, decision_records, field_evidence
    from backend.engine import model_files

    monkeypatch.setattr(model_files, "_settled", lambda stamp: False)
    client, _, project = two("classification")
    model = store.read_state(project)["activeModelId"]
    with decision_records.connection(store.v2_dir(project)) as db:
        calibration.schema(db)
        db.execute("insert into mes.reject_safety values(?,?)", (model, json.dumps(dict(
            since=0., suspended=True, suspendedAt="2026-12-13T00:00:00+00:00"))))
    policy = inspection.run_policy

    def stopped(*args):   # the policy as it is, with a stop of the automatic pass on record as well
        return dict(policy(*args), fieldReason="overdue_audit", fieldConfig=dict(key="none", target=.05))
    monkeypatch.setattr(inspection, "run_policy", stopped)
    monkeypatch.setattr(field_evidence, "stop_notice", lambda db, model, target, reason: dict(type=reason, modelId=model))
    go = threading.Event()
    listed_files._reader.submit(go.wait, 60)
    try:
        def home():
            rows = client.get("/api/v2/home").raise_for_status().json()["items"]
            return next(row for row in rows if row["projectId"] == project["id"])

        for row in (home(), home()):
            assert row["automaticPassHeld"] is True and not row["automaticPassUnknown"], row
            assert row["passCriterion"] is None, row   # what the files decide
            assert row["passAuthority"] is None and row["passReason"] is None, row
            assert row["automaticRejectHeld"] is True, row
            assert row["latestFieldNotice"]["type"] == "overdue_audit", row
    finally:
        go.set()
    listed_files._reader.submit(int).result(timeout=30)
    known = home()
    assert known["automaticPassHeld"] is True and known["passCriterion"] and known["automaticRejectHeld"] is True
    assert known["latestFieldNotice"]["type"] == "overdue_audit"


@pytest.mark.parametrize("facts,state,held", [
    (dict(automaticPassSuspended=False, fieldConfig={}), {}, False),
    (dict(automaticPassSuspended=True, fieldConfig=dict(key="k")), {}, False),   # only the criterion holds: it reads the files
    (dict(automaticPassSuspended=True, fieldConfig=dict(key="k"), fieldReason="stored_evaluation_required"), {}, False),
    (dict(automaticPassSuspended=True, enhancement=dict(method="clahe")), {}, False),
    (dict(automaticPassSuspended=True, fieldConfig=dict(key="k"), fieldReason="miss_bound_exceeded"), {}, True),
    (dict(automaticPassSuspended=True, fieldConfig=dict(key="k"), regionHeld=True), {}, True),
    (dict(automaticPassSuspended=True), dict(normalLabelRequired=True), True),
    (dict(automaticPassSuspended=True), {}, True),   # a model without any evidence of its own
])
def test_which_holds_need_no_model_file(facts, state, held):
    assert home_summary._held_without_evaluation(facts, state) is held


@pytest.mark.parametrize("kind", ["classification", "detection", "segmentation", "anomaly"])
def test_neighbour_and_replacement(two, kind, monkeypatch):  # noqa: F811
    _, other, neighbour = two("classification", name="다른 프로젝트")
    client, base, project, path, original = fixture(two, kind, monkeypatch)
    with store.transaction(project) as state:
        state["activeModelId"] = HARMED

    def pages():
        replies = [client.get(url).raise_for_status().json() for url in (other, other + "/models")]
        for url, key in (("/api/v2/home", "projectId"), ("/api/v2/projects", "id")):
            rows = {row[key]: row for row in client.get(url).raise_for_status().json()["items"]}
            assert {project["id"], neighbour["id"]} <= rows.keys()
            replies.append(rows[neighbour["id"]])
        return replies

    before = pages()
    if before[2]["passCriterion"] is None:   # its files are being read
        listed_files._reader.submit(int).result(timeout=30)
        before = pages()
    assert not before[2]["automaticPassUnknown"]
    assert before[2]["passCriterion"]["certification"]["met"] is True
    assert pages() == before
    path.unlink()
    try:
        assert pages() == before
        for url in ("/review/settings", "/inspection-region"):
            client.get(base + url).raise_for_status()
        other_model = f"{base}/models/{WHOLE}"
        preview = client.get(other_model + "/designation-preview").raise_for_status().json()
        assert preview["currentUnread"] is True
        made = client.put(other_model + "/active", json=dict(expectedActiveModelId=HARMED, reason="교체"))
        assert made.raise_for_status().json()["activeModelId"] == WHOLE
    finally:
        path.write_text(json.dumps(original))


@pytest.mark.parametrize("automatic", [False, True])
def test_manage_unreadable_candidate(server, automatic):  # noqa: F811
    from backend.api.routes_project import _load_project_unfenced
    from backend.tests.test_api_v2 import create, imported, train, wait_for_model_timings

    app, client = server
    pid = create(client, "후보 보관")
    project = _load_project_unfenced(next(app.state.project_dir.glob(f"*-{pid}")))
    base = f"/api/v2/projects/{pid}"
    imported(client, pid, per_label=4)
    old = train(client, pid)["modelId"]
    if automatic:
        recent = train(client, pid)["modelId"]
        client.put(base + "/retention", json={"keepRecentModels": 1},
                   headers={"X-Modu-Retention-Previous": "null"}).raise_for_status()
    wait_for_model_timings()
    root = Path(project["models_dir"]) / old
    (root / "model_meta.json").write_bytes(BROKEN["cut"])
    model = f"{base}/models/{old}"
    refused(client.get(model + "/results"), "cut")
    edit = dict(name="이전 후보", note="다시 학습")
    assert client.patch(model, json=edit).raise_for_status().json() == dict(id=old, **edit)
    if automatic:
        assert train(client, pid)["modelId"] not in (old, recent)
        assert not store.job_entry(project, recent).get("deletedAt")
    else:
        assert client.delete(model).raise_for_status().json()["deletedAt"]
    entry = store.job_entry(project, old)
    assert entry["displayName"] == edit["name"] and entry["note"] == edit["note"]
    assert entry["deletedAt"] and entry["resultSummary"]["resultUnavailable"] == "model_not_ready"
    assert not root.exists()


@pytest.mark.parametrize("kind", GRAPHS)
def test_unfinished_job_precedes_file_check(two, kind, monkeypatch):  # noqa: F811
    client, base, project, path, _ = fixture(two, kind, monkeypatch)
    (path.parent / (GRAPHS[kind] + ".onnx")).unlink()
    url = f"{base}/models/{HARMED}/results"
    view = {"state": "running"}
    monkeypatch.setattr(routes, "_job_view", lambda *args, **kwargs: view)
    for status in ("running", "stopped", "failed", "queued", "stopping"):
        view["state"] = status
        response = client.get(url)
        assert response.status_code == 409
        assert response.json()["message"] == "학습이 끝난 모델만 쓸 수 있습니다."
        path.write_bytes(BROKEN["cut"])
    with store.edit_job(project, HARMED) as entry:
        entry["comparison"] = "waiting"
    view["state"] = "running"
    assert client.get(url).json()["message"] == "후보 시험이 끝나지 않은 후보입니다. 비교가 끝난 뒤 사용하십시오."
    view["state"] = "done"
    refused(client.get(url), "cut")


@pytest.mark.parametrize("kind", ["classification", "patch", "anomaly", "anomalib", "no_weights"])
def test_no_warm_start(two, kind, monkeypatch):  # noqa: F811
    from backend.api.v2 import training_options

    client, base, project, path, data = fixture(two, "classification" if kind == "no_weights" else kind, monkeypatch)
    if kind == "no_weights":
        data.update(engine="getitune", trainingContract=dict(
            classes=data["classes"], model="resnet18", inputSize=224, tileSize=None))
        path.write_text(json.dumps(data))
    options = {"warmStart": HARMED}
    for damaged in (False, True):
        if damaged:
            path.write_bytes(BROKEN["cut"])
        for suffix, body in (("", {"advanced": options}), ("/search", {"maxRuns": 2, "candidates": [options, {}]})):
            response = client.post(base + "/training" + suffix, json=body)
            if damaged:
                refused(response, kind)
            else:
                assert response.status_code == 422, response.text
                assert response.json()["code"] == "invalid_options"
                assert response.json()["message"] == "이전 모델에 이어 학습할 가중치가 없습니다."
        with pytest.raises(ApiV2Error) as raised:
            training_options.configure(None, project, None, {}, training_options.Advanced(**options), None, False)
        assert raised.value.code == ("model_not_ready" if damaged else "invalid_options")


@pytest.mark.parametrize("kind", ["detection", "segmentation"])
def test_tiled_model_overlap(two, kind, monkeypatch):  # noqa: F811
    client, base, _, path, data = fixture(two, kind, monkeypatch)
    url = f"{base}/models/{HARMED}/results"
    data.update(tileSize=256, autoTile=True)
    for overlap in (None, "absent", 256, 257):
        if overlap == "absent":
            data.pop("tileOverlap")
        else:
            data["tileOverlap"] = overlap
        path.write_text(json.dumps(data))
        refused(client.get(url), overlap)
    for overlap in ([0, 255, None] if kind == "segmentation" else [0, 255]):
        path.write_text(json.dumps(dict(data, autoTile=False, tileOverlap=overlap)))
        assert client.get(url).status_code == 200


@pytest.mark.parametrize("kind", ["patch", "anomaly"])
def test_package_requires_recipe_fields(two, kind, monkeypatch):  # noqa: F811
    client, base, _, path, data = fixture(two, kind, monkeypatch)
    key = "engine" if kind == "patch" else "paths"
    data["recipe"] = "patch_resnet18" if kind == "patch" else "patchcore"
    for value in (None, "other" if kind == "patch" else []):
        if value is None:
            del data[key]
        else:
            data[key] = value
        path.write_text(json.dumps(data))
        refused(client.get(f"{base}/models/{HARMED}/package"), key)


def test_training_inputs_are_not_cached(two, monkeypatch):  # noqa: F811
    from backend.api.v2 import model_description

    _, _, project, path, data = fixture(two, "anomaly", monkeypatch)
    data.update(paths=["sample", "another"], rows=[["sample"], ["another"]])
    path.write_text(json.dumps(data))
    saved = model_description.require(project, HARMED)
    assert "paths" not in saved and "rows" not in saved
    assert model_description.anomaly_input(project, HARMED)["paths"] == data["paths"]
    assert model_description.training_paths(path) == data["paths"]
    path.write_text(json.dumps(dict(data, paths=[])))
    with pytest.raises(model_description.Unread):
        model_description.require(project, HARMED)
