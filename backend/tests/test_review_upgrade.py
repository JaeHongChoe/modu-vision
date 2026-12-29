"""Regression tests from the independent upgrade review."""
import io
import os

import pytest
from PIL import Image

from backend.api.v2 import original_input, watch_intake
from backend.api.v2.errors import ApiV2Error
from backend.tests.test_api_v2 import create, png, server, wait  # noqa: F401
from scripts.acceptance.mpo_fixture import camera_file


def camera_jpeg(*types):
    """A JPEG with a Multi-Picture Format preview, as many cameras write it (Pillow reports MPO, 2 frames)."""
    primary = Image.new("RGB", (64, 48), (120, 110, 100))
    primary.putpixel((10, 10), (0, 0, 0))
    data = camera_file(primary, *(types or (0x010001,)))
    with Image.open(io.BytesIO(data)) as image:
        if len(types) < 2:
            assert image.format == "MPO" and image.n_frames == 2
        else:
            assert image.format == "MPO" and image.n_frames == 1 + len(types)
    return data


def test_c01_camera_jpeg_with_preview_frame_is_still_accepted(server):  # noqa: F811
    """RA2-C01: ACCEPTED_FORMATS keeps MPO as 'a camera JPEG'; the base branch imported such files."""
    _, api = server
    base = "/api/v2/projects/" + create(api)
    files = [("files", ("camera.jpg", camera_jpeg(), "image/jpeg")), ("files", ("plain.png", png(), "image/png"))]
    response = api.post(base + "/imports", files=files)
    assert response.status_code == 202, response.text
    assert response.json()["import"].get("skipped", []) == [], response.json()["import"]
    assert api.get(base + "/photos/counts").json()["counts"]["total"] == 2


@pytest.mark.parametrize("kinds", [(0x010001,), (0x010002,), (0x010001, 0x010002)])
def test_c01_line_and_folder_input_check_accepts_camera_jpeg(tmp_path, kinds):
    """RA2-C01: the line API and the watched-folder intake share require_original; the base branch accepted MPO."""
    data = camera_jpeg(*kinds)
    original_input.require_original_bytes(data)
    with Image.open(io.BytesIO(data)) as image:
        original_input.require_original(image)  # folder intake, label import, defect book
        assert image.tell() == 0 and image.size == (64, 48)
        image.load()
    source = tmp_path / "camera.jpg"
    source.write_bytes(data)
    fd = os.open(tmp_path, os.O_RDONLY)
    try:
        photo = watch_intake.snapshot(fd, source.name, watch_intake.signature(source.stat()), len(data))
        assert photo.data == data
    finally:
        os.close(fd)


@pytest.mark.parametrize("kinds", [(0x020001,), (0x020002,), (0x020003,), (0x010001, 0x020002), (0,), (0x010003,)])
def test_other_picture_types_are_not_previews(tmp_path, kinds):
    data = camera_jpeg(*kinds)
    with pytest.raises(ApiV2Error) as error:
        original_input.require_original_bytes(data)
    assert error.value.status == 422 and error.value.code == "multiple_frames"
    path = tmp_path / "camera.jpg"
    path.write_bytes(data)
    assert original_input.stored_issue(path) == "multiple_frames"


def test_camera_preview_is_one_label_import_and_one_defect_reference(server):  # noqa: F811
    from backend.tests.test_api_v2_label_exchange import upload

    _, api = server
    pid = create(api, task="classification")
    base = f"/api/v2/projects/{pid}"
    data = camera_jpeg(0x010002)
    options = dict(format="folders", reviewed=True)
    result = upload(api, pid, [("scratch/camera.jpg", data)], **options)
    assert result.status_code == 200, result.text
    preview = result.json()["preview"]
    assert preview["photos"] == 1
    applied = api.post(base + "/label-imports/apply", json=dict(options, previewToken=preview["previewToken"]))
    assert applied.status_code == 200, applied.text
    item, = api.get(base + "/photos").json()["items"]
    assert item["name"] == "camera.jpg"

    pid = create(api, task="anomaly")
    base = f"/api/v2/projects/{pid}"
    job = api.post(base + "/imports", files={"files": ("camera.jpg", data)})
    assert job.status_code == 202 and wait(api, pid, job.json()["id"])["state"] == "done"
    item, = api.get(base + "/photos").json()["items"]
    result = api.post(base + "/defect-book/classes/defect/references",
                      json={"photoId": item["id"], "kind": "defect"})
    assert result.status_code == 200, result.text
    ref, = next(c["references"] for c in result.json()["classes"] if c["cls"] == "defect")
    assert ref["inputVerified"] and api.get(ref["imageUrl"]).status_code == 200


@pytest.mark.usefixtures("opened_release")
def test_line_reads_the_camera_primary_once(server, monkeypatch):  # noqa: F811
    from fastapi import Request, UploadFile
    from backend.api.v2 import line_inference, store
    from backend.tests.test_api_v2_lifecycle import routes_project

    app, api = server
    pid = create(api)
    project = routes_project(next(app.state.project_dir.glob(f"*-{pid}")))
    with store.transaction(project) as state:
        store.add_job(state, "model", "training", last_state="done")
        state["activeModelId"] = "model"
        state["designationHistory"] = [{"modelId": "model"}]
    request = Request(dict(type="http", app=app, path_params={"project_id": pid}))
    request.state.scoped_project = project
    request.state.line_key_id = "test"
    calls = []

    def evaluate(request, project, model_id, data, name):
        with Image.open(io.BytesIO(data)) as image:
            image.load()
            calls.append((image.tell(), image.size))
        return dict(verdict="불합격", reasons=["NG"])

    monkeypatch.setattr(line_inference, "evaluate", evaluate)

    def send(kind):
        file = UploadFile(io.BytesIO(camera_jpeg(kind)), filename="camera.jpg")
        return line_inference.infer(pid, "model", request, file, 5)

    assert send(0x010002)["reasons"] == ["NG"]
    with pytest.raises(ApiV2Error) as refused:  # nobody could find the part of this request, so it leaves no record
        send(0x020002)
    assert refused.value.code == "multiple_frames"
    assert calls == [(0, (64, 48))]


def test_c01_stored_camera_jpeg_is_not_an_input_issue(tmp_path):
    """RA2-C01: stored_issue() marks stored camera JPEGs, which retires models trained on them after an upgrade."""
    path = tmp_path / "camera.jpg"
    path.write_bytes(camera_jpeg())
    assert original_input.stored_issue(path) is None


@pytest.mark.usefixtures("opened_release")
def test_t02_passes_before_a_mid_run_tightening_are_still_listed(server, monkeypatch):  # noqa: F811
    """RA2-T02: test_inspection_carry.test_running_inspection_uses_new_target_on_next_photo fails on the branch at
    the fieldAssignment assertion. This variant drops that assertion and checks only the safety outcome: the
    second photo is held and the pass made under the looser target is listed for a person to re-check."""
    from backend.api.v2 import decision_records, field_evidence, inspection
    from backend.tests.test_api_v2 import png as small_png
    from backend.tests.test_operating_model import mark_designated
    from backend.tests.test_field_evidence import config, seed_catches
    from backend.tests.test_inspection_carry import held_worker, register_test_models
    cfg = config("frozen")
    api, inspect, _, directory, _ = held_worker(server, monkeypatch, cfg)
    with decision_records.connection(directory) as db:
        seed_catches(db, cfg, 97)
    monkeypatch.setattr(field_evidence.secrets, "token_hex", lambda n: ("ab" if n == 32 else "cd") * n)
    base = "/api/v2/projects/" + directory.parent.name.rsplit("-", 1)[-1]
    register_test_models(server[0], base.rsplit("/", 1)[1], "frozen")
    mark_designated(server[0].state.project_dir, base.rsplit("/", 1)[1], "frozen")

    def predict(request, project, model_id, data, name, **kwargs):
        if name == "second.png":
            api.patch(base, json={"missRateTarget": .01}).raise_for_status()
        return dict(verdict="OK", boxes=[])
    monkeypatch.setattr(inspection.routes, "_predict", predict)
    run, _, rows = inspect("frozen", [("first.png", small_png(10)), ("second.png", small_png(200))])
    # The first pass was given; under the tighter target it may not leave and reads as a re-check.
    assert (rows["first.png"]["verdict"], rows["first.png"]["recordedVerdict"]) == ("REVIEW", "OK")
    assert rows["second.png"]["verdict"] == "REVIEW" and rows["second.png"].get("recordedVerdict") is None
    old_id = run.rsplit("/", 1)[1] + "-" + str(rows["first.png"]["id"])
    assert api.get(base).json()["passesBeforeTightening"] == [old_id]
