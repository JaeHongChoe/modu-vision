"""Ruling after the cross-check of 2026-12-22: "A designated model does not change." What designation recorded is what
runs, a difference stops judging until a manager designates the model again, a stricter accelerated runtime is never
applied unnoticed, and one session judges many photos only with proof."""
import contextlib
import json
import os
from datetime import datetime

import pytest

from backend.tests.model_fixture import write_model
from backend.api.v2 import acceleration, designation, model_binding, session_reuse, store
from backend.engine import model_files
from backend.tests.test_acceleration import fake_openvino, finish, root_of, tiny_classifier, url  # noqa: F401
from backend.tests.test_api_v2 import create, imported, installed_optional_task_engines, png, server, train  # noqa: F401
from backend.tests.test_inspection_runs import terminal
from backend.tests.test_operating_model import _project


@pytest.fixture(scope="module")
def trained(server):
    app, api = server
    project = create(api, "모델 고정")
    imported(api, project, offset=9000)
    model_id = train(api, project)["modelId"]
    tiny_classifier(root_of(app, model_id))
    return project, model_id


@pytest.fixture
def operating(server, trained, monkeypatch):
    """The model as an earlier version left it: designated, without a recorded identity, its files as trained."""
    app, api = server
    pid, model_id = trained
    root = root_of(app, model_id)
    tiny_classifier(root)
    kept = {path: path.read_bytes() for path in root.iterdir() if path.is_file()}
    project = _project(app, pid)
    with store.transaction(project) as state:
        state["activeModelId"] = model_id
        state.pop(model_binding.KEY, None)
        state["designationHistory"] = [entry for entry in state.get("designationHistory") or []
                                       if not entry.get("filesChanged")]
    monkeypatch.setattr(session_reuse, "schedule", lambda *_: None)
    with session_reuse._db(project) as db:  # what a test before this one compared is not known here, in any order
        db.execute("delete from session_reuse")
        db.commit()
    yield project, model_id, root
    for path in root.iterdir():
        if path.is_file() and path not in kept:
            path.unlink()
    for path, data in kept.items():
        path.write_bytes(data)


def meta(project):
    return store.metadata(project)[0]


def test_the_identity_is_kept_outside_the_model_folder_and_names_every_loaded_file(operating):
    import onnx
    project, model_id, root = operating
    graph = onnx.load(root / "classifier.onnx")
    onnx.save_model(graph, root / "classifier.onnx", save_as_external_data=True, location="numbers", size_threshold=0)
    files = model_binding.load(project, model_id)
    record = meta(project)[model_binding.KEY]
    assert record["modelId"] == model_id and record["origin"] == "first_use" and record["digest"] == files.digest
    assert {"classifier.onnx", "numbers", "model_meta.json"} <= set(record["files"])  # a tensor file of any name
    assert not any(record["digest"].encode() in path.read_bytes() for path in root.rglob("*") if path.is_file())
    # The product's own output does not belong to the identity, and neither do times.
    (root / "heatmaps").mkdir(exist_ok=True)
    (root / "heatmaps" / "a.png").write_bytes(b"x")
    os.utime(root / "classifier.onnx", (1, 1))
    assert model_binding.load(project, model_id).digest == record["digest"]
    # A weight file that nothing named before could be loaded, so it is a change.
    (root / "extra.onnx").write_bytes((root / "classifier.onnx").read_bytes())
    with pytest.raises(model_binding.Changed):
        model_binding.load(project, model_id)


def test_loading_is_complete_before_the_first_photo(operating):
    """Ruling: "nothing is loaded lazily while judging". The files may even be gone once the model was loaded."""
    from PIL import Image
    from backend.api.v2 import inspection
    project, model_id, root = operating
    files = model_binding.load(project, model_id)
    runtime = model_files.bind(inspection.open_runtime(project, model_id), files)
    image = Image.new("RGB", (64, 64), (100, 120, 60))
    for path in list(root.iterdir()):
        if path.is_file():
            path.unlink()
    assert runtime.predict(image)[0] in ("OK", "NG")


def test_a_change_holds_every_photo_until_a_manager_designates_again(server, operating):
    _, api = server
    project, model_id, root = operating
    base = "/api/v2/projects/" + project["id"]
    model_binding.load(project, model_id)
    original = (root / "model_meta.json").read_bytes()
    changed = json.loads(original)
    changed["classes"] = changed["classes"][::-1]
    (root / "model_meta.json").write_text(json.dumps(changed), encoding="utf-8")

    def inspect(shade):
        response = api.post(f"{base}/models/{model_id}/inspections/upload",
                            files=[("files", (f"{shade}.png", png(shade), "image/png"))])
        assert response.status_code == 202, response.text
        run = f"{base}/inspections/{response.json()['id']}"
        assert terminal(api, run)["processed"] == 1
        return api.get(run + "/photos").json()["items"][0]

    held = inspect(11)
    assert (held["verdict"], held["reason"], held.get("prediction")) == ("REVIEW", "model_files_changed", None)
    assert not held.get("processingError") and "바뀌" in held["reasonMessage"]
    # The notice stays, also when the old bytes come back by themselves.
    (root / "model_meta.json").write_bytes(original)
    assert inspect(12)["reason"] == "model_files_changed"
    status = api.get(base + "/operations-status").json()
    assert "model_files_changed" in status["storageIssues"] and status["modelFilesChangedAt"]
    # Designating the same model again is possible, says why, and needs a reason.
    preview = api.get(f"{base}/models/{model_id}/designation-preview").json()
    # A missed defect in the evaluation is named first. The dialog then tells the changed files beside it.
    assert preview["warning"] in ("model_files_changed", "missed_defects")
    assert preview["reasonRequired"] and not preview["alreadyDesignated"] and preview["currentModelId"] == model_id
    assert api.put(f"{base}/models/{model_id}/active", json={}).json()["code"] == "reason_required"
    accepted = api.put(f"{base}/models/{model_id}/active", json=dict(reason="파일을 원래대로 되돌림"))
    assert accepted.status_code == 200, accepted.text
    status = api.get(base + "/operations-status").json()
    assert "model_files_changed" not in status["storageIssues"] and not status["modelFilesChangedAt"]
    assert inspect(13)["reason"] != "model_files_changed"
    assert api.get(f"{base}/models/{model_id}/designation-preview").json()["alreadyDesignated"]


def test_designating_other_bytes_records_them_and_keeps_passes_on_hold(server, operating):
    """The field evidence was earned by the earlier files. The new ones start without it."""
    _, api = server
    project, model_id, root = operating
    model_binding.load(project, model_id)
    before = meta(project)[model_binding.KEY]["digest"]
    settings = json.loads((root / "model_meta.json").read_bytes())
    settings["note"] = "other"
    (root / "model_meta.json").write_text(json.dumps(settings), encoding="utf-8")
    with pytest.raises(model_binding.Changed):
        model_binding.load(project, model_id)
    accepted = api.put(f"/api/v2/projects/{project['id']}/models/{model_id}/active", json=dict(reason="정정한 파일"))
    assert accepted.status_code == 200, accepted.text
    state = meta(project)
    assert state[model_binding.KEY]["digest"] == model_binding.load(project, model_id).digest != before
    entry = state["designationHistory"][-1]
    assert entry["filesChanged"] and designation.reentry_at(state, model_id) == datetime.fromisoformat(entry["at"]).timestamp()


@pytest.mark.usefixtures("opened_release")
def test_a_line_decision_is_stored_with_the_model_that_judged_it(server, operating):
    """A resend, a notice and an export ask with these values (pass_stop), never with those of a later moment."""
    import io
    from fastapi import Request, UploadFile
    from backend.api.v2 import decision_records, line_inference

    app, _ = server
    project, model_id, root = operating

    def send(shade, key):
        request = Request(dict(type="http", app=app, path_params={"project_id": project["id"]}))
        request.state.scoped_project, request.state.line_key_id = project, "test"
        item = line_inference.infer(project["id"], "operating", request,
                                    UploadFile(io.BytesIO(png(shade)), filename=f"{shade}.png"),
                                    timeoutSeconds=30, idempotency_key=key, bundleId=None, partId=None,
                                    commissioningRun=None)
        with decision_records.connection(store.v2_dir(project)) as db:
            kept, = db.execute("select body from mes.decisions where id=?", (item["decisionId"],)).fetchone()
            resend, = db.execute("select decision from mes.line_requests where key=?", (key,)).fetchone()
        return json.loads(kept), json.loads(resend)

    for record in send(61, "bound-a"):
        state, current = meta(project), model_binding.fingerprint(project, model_id)
        assert record["modelVerdict"] in ("OK", "NG", "REVIEW"), record["reasons"]
        assert record["modelFingerprint"] == state[model_binding.KEY]["digest"] == current
        assert record["designationRevision"] == len(designation.history(state))
        assert model_binding.pass_stop(state, record, current) is None
        judged = record
    settings = json.loads((root / "model_meta.json").read_bytes())
    (root / "model_meta.json").write_text(json.dumps(dict(settings, note="other")), encoding="utf-8")
    # Before any photo has found the change, and after one has.
    assert model_binding.pass_stop(meta(project), judged, model_binding.fingerprint(project, model_id)) == model_binding.REASON
    held, _ = send(62, "bound-b")
    assert (held["verdict"], held["reasons"]) == ("재검", [model_binding.REASON])
    assert model_binding.pass_stop(meta(project), judged, judged["modelFingerprint"]) == model_binding.REASON


def test_a_text_reader_without_fitted_weights_is_bound_to_its_recipe(server, installed_optional_task_engines):
    """Its rules and cutoffs are the whole model: a looser cutoff would pass what the designated reader held."""
    app, api = server
    project = _project(app, create(api, "문자 읽기 고정", "text_reading"))
    root = model_binding.folder(project, "job_ocr_a")
    write_model(root, "text_reading")
    (root / "recipe.json").write_text('{"threshold": 0.9}')
    with store.transaction(project) as state:
        state["activeModelId"] = "job_ocr_a"
    files = model_binding.load(project, "job_ocr_a")
    assert meta(project)[model_binding.KEY]["digest"] == files.digest == model_binding.fingerprint(project, "job_ocr_a")
    from backend.api.v2 import inspection_evidence
    assert inspection_evidence.runtime_identity(root, files) is None  # the installed weights are not named by it
    (root / "recipe.json").write_text('{"threshold": 0.1}')
    with pytest.raises(model_binding.Changed):
        model_binding.load(project, "job_ocr_a")


def test_a_run_never_mixes_the_files_it_began_with(tmp_path):
    import sqlite3
    db = sqlite3.connect(tmp_path / "run.sqlite")
    model_binding.pin_schema(db)
    model_binding.pin(db, "m", 1, "a")
    model_binding.pin(db, "m", 1, "a")
    model_binding.pin(db, "m", 2, "b")  # the next designation of a live run is another period
    with pytest.raises(model_binding.Changed):
        model_binding.pin(db, "m", 1, "b")
    db.close()


def test_pinning_is_part_of_the_callers_transaction_and_names_its_columns(tmp_path):
    import sqlite3
    with contextlib.closing(sqlite3.connect(tmp_path / "run.sqlite")) as db:
        model_binding.pin_schema(db)
        db.execute("alter table model_files add column note text")  # another branch widened the table
        db.execute("create table other(n)")
        db.commit()
        db.execute("insert into other values(1)")
        model_binding.pin(db, "m", 1, "a")
        assert db.in_transaction
        db.rollback()  # the caller decides: neither half stays
        assert not db.execute("select 1 from model_files").fetchall() and not db.execute("select 1 from other").fetchall()


def test_an_upgrade_records_the_identity_of_the_operating_model_once(operating):
    project, model_id, root = operating
    assert model_binding.upgrade(project) and not model_binding.upgrade(project)
    assert meta(project)[model_binding.KEY]["origin"] == "upgrade"


def test_stricter_verdicts_are_counted_and_shown_with_their_photos(server, operating, fake_openvino, monkeypatch):
    """Ruling 3 as far as ruling P4-2 leaves it: a verdict that moves from pass to re-check or reject is counted and
    every photo is named. There is no approval any more on which it could be shown."""
    _, api = server
    project, model_id, root = operating
    pid = project["id"]
    # Every photo is a confident pass on the reference runtime and a reject on the accelerated one.
    original = acceleration.compare
    monkeypatch.setattr(acceleration, "EXAMPLES", 1)

    def compare(reference, accelerated, normal, spec):
        _, _, rs, ac = original(reference, accelerated, normal, spec)
        return ["stricter"], -.1, rs, ac

    monkeypatch.setattr(acceleration, "compare", compare)
    started = api.post(url(pid, model_id, "/checks"), json={"runtime": "openvino"})
    assert started.status_code == 202, started.text
    report = finish(api, pid, model_id, started.json())
    assert report["state"] == "passed" and report["counts"]["stricter"] == report["counts"]["compared"] == 4, report
    assert [e["kind"] for e in report["examples"]] == ["stricter"] * 4  # beyond the cap on other examples


def test_a_proven_model_keeps_its_session_and_a_changed_one_loses_the_proof(server, operating):
    _, api = server
    project, model_id, root = operating
    files = model_binding.load(project, model_id)
    assert not session_reuse.proven(project, model_id, files.digest)
    assert session_reuse.state(project, model_id)["state"] == "unchecked"
    assert session_reuse.check(project, model_id) is True
    card = api.get(url(project["id"], model_id)).json()["sessionReuse"]
    assert card["state"] == "reused" and card["photos"] == 4 and card["differing"] == 0 and card["checkedAt"]
    assert session_reuse.proven(project, model_id, files.digest)
    assert not session_reuse.proven(project, model_id, "other")


def test_an_open_inspection_stops_keeping_its_session_when_the_proof_is_withdrawn(server, operating, monkeypatch):
    from backend.api.v2 import routes

    _, api = server
    project, model_id, root = operating
    digest = model_binding.load(project, model_id).digest
    assert session_reuse.check(project, model_id) is True and not session_reuse.withdrawn(project, model_id, digest)
    opened, before = [], []
    bind, predict = model_files.bind, routes._predict
    monkeypatch.setattr(model_files, "bind", lambda *args: opened.append(1) or bind(*args))

    def then_another_check_finds_a_difference(*args, **kwargs):
        before.append(len(opened))
        if len(before) == 2:
            with session_reuse._db(project) as db:
                db.execute("update session_reuse set differing=1")
                db.commit()
        return predict(*args, **kwargs)

    monkeypatch.setattr(routes, "_predict", then_another_check_finds_a_difference)
    base = f"/api/v2/projects/{project['id']}"
    started = api.post(f"{base}/models/{model_id}/inspections/upload",
                       files=[("files", (f"{i}.png", png(dot=7000 + i), "image/png")) for i in range(4)])
    assert started.status_code == 202, started.text
    assert terminal(api, f"{base}/inspections/{started.json()['id']}")["processed"] == 4
    assert session_reuse.withdrawn(project, model_id, digest)
    # One session served the first two photos, each later photo got its own.
    assert [count - before[0] for count in before] == [0, 0, 1, 2]


def test_a_missing_file_names_the_whole_copy_needed_before_redesignation(operating):
    project, model_id, root = operating
    model_binding.load(project, model_id)
    (root / "classifier.onnx").unlink()
    with pytest.raises(model_binding.Changed) as stopped:
        model_binding.load(project, model_id)
    assert "운영 모델 파일이 없거나 바뀌었습니다. 확인된 전체 사본을 되돌려 놓은 뒤 운영 모델을 다시 지정하십시오." in stopped.value.message
