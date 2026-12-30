import numpy as np
import pytest
from backend.tests.test_api_v2 import create, png, server, wait
from backend.tests.test_getitune_journey import unlearned_is_kept


def test_aligned_crop_refuses_missing_geometry_and_large_upload(server, monkeypatch):
    from backend.api.v2 import routes

    _, api = server
    pid = create(api, "aligned crop", "detection")
    url = f"/api/v2/projects/{pid}/models/test/aligned-crop"
    monkeypatch.setattr(routes, "require_model_kind", lambda *args, **kwargs: None)
    monkeypatch.setattr(routes, "_predict", lambda *args: {"alignment": {"verdict": "ALIGNED"}, "boxes": []})
    result = api.post(url, files={"file": ("sample.png", png())})
    assert result.status_code == 409 and result.json()["code"] == "alignment_review"
    monkeypatch.setattr(routes, "MAX_FILE_BYTES", 2)
    result = api.post(url, files={"file": ("sample.png", png())})
    assert result.status_code == 413 and result.json()["code"] == "too_large"
from PIL import Image

from backend.engine.oriented_geometry import RotatedBox, angle_error, minimum_box, rotated_iou, mask_box
from backend.engine.oriented_portable import alignment, aligned_crop


@pytest.mark.parametrize("angle",[-90,-89.99,-43,0,88.99])
@pytest.mark.parametrize("direction",[True,False])
def test_corner_contract(angle,direction):
    r = RotatedBox(cx=70,cy=80,width=32,height=5,angle=angle,direction=direction)
    back = minimum_box(r.corners(), directed=True)
    assert rotated_iou(r,back) > .999
    assert angle_error(r.angle,back.angle)<.001
    assert np.dot(r.corners()[0]-[70,80], back.corners()[0]-[70,80])>0


def test_review_and_pixel_edges():
    assert angle_error(-89,89)==2
    r = mask_box(np.ones((1,5),np.uint8))
    assert (r.width,r.height)==(5,1)
    box=dict(rotated=r.model_dump(),axisConfidence=.95,confidence=.9)
    for boxes,truncated,directed in [([],False,False),([box,box],False,False),([box],True,False),([box],False,True)]:
        assert alignment(boxes,.8,truncated,directed)["verdict"]=="REVIEW"
    assert aligned_crop(Image.new("RGB",(5,1)),box).size==(5,1)
    square = minimum_box([(1,1),(3,1),(3,3),(1,3)],True)
    assert square.direction is None
    assert alignment([dict(box,rotated=square.model_dump())],.8)["verdict"]=="REVIEW"


def test_class_matched_pointing_counts_duplicates_as_false():
    from backend.engine.oriented_metrics import summarize
    r = dict(cx=5,cy=7,width=6,height=1,angle=45)
    truth = dict(category_id=1, rotated=r)
    prediction = dict(cls="part",confidence=.9,rotated=r)
    result = summarize([([truth],[prediction,prediction])],["part"],(0,1))
    assert result["budgets"][0]["pointingRecall"] == 0
    assert result["budgets"][1]["pointingRecall"] == 1
    assert result["budgets"][1]["falsePerPhoto"] == 1


@pytest.mark.parametrize("fmt",["dota","yolo_obb","labelme","coco"])
def test_oriented_export_import(tmp_path, fmt):
    import io
    import zipfile
    from pathlib import PurePosixPath
    from types import SimpleNamespace
    from backend.api.v2 import label_exchange, label_export
    r = RotatedBox(cx=20,cy=20,width=24,height=4,angle=-43,direction=False)
    box = dict(cls="part",id="a",rotated=r.model_dump(),**dict(zip(("x","y","w","h"),r.envelope())))
    photo = dict(label=None,width=40,height=40,file="sample.png",boxes=[box])
    state = dict(photos={"p":photo},labels=["part"])
    archive = label_export.archive(state,"detection",fmt)
    raw = io.BytesIO()
    Image.new("RGB",(40,40)).save(raw,"PNG")
    with zipfile.ZipFile(io.BytesIO(archive)) as z:
        entries = {PurePosixPath(n): SimpleNamespace(file=io.BytesIO(z.read(n))) for n in z.namelist()}
    path = PurePosixPath("images/p-sample.png")
    entries[path] = SimpleNamespace(file=raw)
    sizes = {path:(40,40)}
    rows,_ = label_exchange.load_rows(entries,sizes,fmt)
    label_exchange.restore_directions(entries,sizes,rows)
    mapped = [(cls,label_exchange.bounds(b,poly,(40,40)),poly,None) for cls,b,poly,_ in rows[path]]
    data = label_exchange.photo_labels("detection",(40,40),mapped,True,fmt,"test")
    back = RotatedBox(**data["boxes"][0]["rotated"])
    assert rotated_iou(r,back)>.999
    assert back.direction is False


def pin_weights(monkeypatch, path, digest):
    """A small file in place of the rotated detector's own one."""
    from backend.engine import training_recipes

    monkeypatch.setenv("MODU_RFDETR_OBB_WEIGHTS", str(path))
    monkeypatch.setattr(training_recipes, "RFDETR_OBB_WEIGHTS", (path.name, digest))


def register_weights(monkeypatch, digest):
    """The approval as an administrator records it: the installation command with the full digest and a review."""
    import sys
    from backend import team_pretrained

    monkeypatch.setattr(sys, "argv", ["register-pretrained", digest, "--licence-note", "시험: 사용 조건 확인"])
    team_pretrained.main()


@pytest.mark.parametrize("known", [True, False])
def test_a_rotated_model_is_designated_only_with_its_recorded_and_approved_weights(server, tmp_path, monkeypatch, known):
    """No worker needed: the record is the one the RF-DETR worker writes, the weight file a synthetic stand-in."""
    import hashlib
    import json
    from pathlib import Path
    from backend.api.v2 import designation, field_evidence, localization_gate, routes, store
    from backend.engine import rfdetr_fit
    from backend.tests.test_crosscheck_verdict import project_of
    from backend.tests.test_operating_model import stand_in_weights

    app, api = server
    pid = create(api, "회전 모델 지정", "detection")
    project = project_of(app, pid)
    weights = tmp_path / "rotated.pt"
    weights.write_bytes(b"synthetic rotated weights")
    digest = hashlib.sha256(weights.read_bytes()).hexdigest()
    cache = tmp_path / "approvals"   # absent: this server uses no other approved file
    monkeypatch.setenv("PRETRAINED_WEIGHTS_CACHE_DIR", str(cache))
    pin_weights(monkeypatch, weights, digest)
    monkeypatch.setattr(rfdetr_fit, "WEIGHTS_SHA256", digest)
    rfdetr_fit.verify_weights(weights)
    record = rfdetr_fit.record(dict(classes=["part"], advanced=dict(model="rfdetr_nano_obb")), 300)
    if not known:   # a model of a version whose worker did not record the file
        del record["initialWeightsSha256"]
    stand_in_weights(project, "rotated", name="detector.onnx")   # a designation names the files it accepts
    (Path(project["models_dir"]) / "rotated" / "model_meta.json").write_text(json.dumps(record), encoding="utf-8")
    with store.transaction(project) as state:
        store.add_job(state, "rotated", "training", last_state="done",
                      frozenResults=dict(modelId="rotated", task="detection"))
    monkeypatch.setattr(routes, "_model", lambda *args, **kwargs: {})
    monkeypatch.setattr(designation, "validation_facts", lambda *args: None)
    model = f"/api/v2/projects/{pid}/models/rotated"

    def required():
        answer = api.get(model + "/designation-preview")
        answer.raise_for_status()
        return answer.json()["pretrainedRequired"]

    def designate():
        return api.put(model + "/active", json={"reason": "회전 박스 시험"})

    assert required() and designate().json()["code"] == "pretrained_required"
    weights.write_bytes(b"another file")
    with pytest.raises(SystemExit):
        register_weights(monkeypatch, digest)
    assert required()
    weights.write_bytes(b"synthetic rotated weights")
    register_weights(monkeypatch, digest)
    assert required() is not known
    answer = designate()
    assert answer.status_code == (200 if known else 409), answer.text
    monkeypatch.setattr(field_evidence, "excluded_inputs", lambda *args: (set(), set(), True))
    evaluation = dict(perClass={"part": dict(found=9, missed=1)}, defectivePhotos=10, photosWithMatchedDefect=9)
    held = localization_gate.policy(project, "rotated", store.metadata(project)[0], evaluation)
    assert held["reviewAllNormal"] and held["reason"] == "rotated_pass_not_offered"


def test_a_rotated_training_without_an_approved_file_starts_only_after_the_confirmation(server, tmp_path, monkeypatch):
    """The same question the default detector asks before the start, for the file this model starts from."""
    import hashlib
    from backend.api.v2 import routes, training_preparation
    from backend.api.v2.errors import ApiV2Error

    _, api = server
    weights = tmp_path / "rotated.pt"
    weights.write_bytes(b"synthetic rotated weights")
    digest = hashlib.sha256(weights.read_bytes()).hexdigest()
    pin_weights(monkeypatch, weights, digest)
    monkeypatch.setenv("PRETRAINED_WEIGHTS_CACHE_DIR", str(tmp_path / "approvals"))
    monkeypatch.setenv("MODU_RFDETR_OBB_PYTHON", str(weights))   # only its presence is looked at
    monkeypatch.setattr(routes, "_getitune_device", lambda *args, **kwargs: "cpu")
    base = f"/api/v2/projects/{create(api, '회전 학습 확인', 'detection')}"
    upload = api.post(base + "/imports", files=[
        ("files", (f"{i}.png", png(30 + i, i), "image/png")) for i in range(12)])
    assert wait(api, base.rsplit("/", 1)[1], upload.json()["id"])["state"] == "done"
    api.post(base + "/labels", json={"name": "part"}).raise_for_status()
    turned = RotatedBox(cx=16, cy=16, width=14, height=6, angle=30)
    box = dict(cls="part", id="a", rotated=turned.model_dump(), **dict(zip(("x", "y", "w", "h"), turned.envelope())))
    for photo in api.get(base + "/photos").json()["items"]:
        api.put(f"{base}/photos/{photo['id']}/annotation",
                json=dict(revision=0, reviewed=True, boxes=[box])).raise_for_status()

    def stop(*args, **kwargs):   # the start checks are over: nothing is trained here
        raise ApiV2Error(409, "stopped_by_test", "시험이 학습 시작 전에 멈췄습니다.")

    monkeypatch.setattr(training_preparation, "submit", stop)
    monkeypatch.setattr(routes, "_refuse_while_busy", stop)
    advanced = dict(model="rfdetr_nano_obb")

    def answers(**confirmed):
        return [api.post(base + "/training", json=dict(advanced=advanced, **confirmed)),
                api.post(base + "/training/search", json=dict(maxRuns=2, candidates=[advanced, dict(advanced, epochs=2)], **confirmed))]

    def told():
        return api.post(base + "/training/preflight", json=dict(advanced=advanced)).json()["designationBlocker"]

    for content in (b"another file", b"synthetic rotated weights"):   # an unknown file, then the right one unapproved
        weights.write_bytes(content)
        blocker = told()
        assert blocker["code"] == "pretrained_required" and "deploy/register-pretrained" in blocker["howToRegister"]
        for refused in answers():
            assert refused.status_code == 409 and refused.json()["code"] == "confirmation_required", refused.text
            assert refused.json()["details"] == dict(required=["pretrained_required"], designationBlocker=blocker)
            assert blocker["howToRegister"] in refused.json()["message"]
        assert [r.json()["code"] for r in answers(confirmations=["pretrained_required"])] == ["stopped_by_test"] * 2
    register_weights(monkeypatch, digest)
    assert told() is None
    assert [r.json()["code"] for r in answers()] == ["stopped_by_test"] * 2   # approved: nothing to confirm


@pytest.mark.parametrize(("recipe", "size"), [("oriented_yolox_tiny", 320), ("rfdetr_nano_obb", 384)])
def test_oriented_worker_journey(unlearned_is_kept, tmp_path, tmp_path_factory, recipe, size, monkeypatch):
    import json
    import time
    import io
    import os
    from pathlib import Path
    from PIL import ImageDraw
    from backend.tests.test_getitune_journey import live_daemon
    from backend.tests.inspection_checks import verify_inspection_package
    native = recipe == "rfdetr_nano_obb"
    if not native and not Path(os.environ.get("MODU_GETITUNE_PYTHON","")).is_file():
        pytest.skip("requires isolated GetiTune worker")
    if native and not all(Path(os.getenv(key, "")).is_file() for key in
                              ("MODU_RFDETR_OBB_PYTHON", "MODU_RFDETR_OBB_WEIGHTS")):
        pytest.skip("requires isolated RF-DETR OBB worker")
    if native:
        monkeypatch.delenv("MODU_GETITUNE_PYTHON", raising=False)
        camera = tmp_path_factory.mktemp("share") / "camera"
        camera.mkdir()
        config = tmp_path / "folders.json"
        config.write_text(json.dumps({"input": {"camera": str(camera)}}), encoding="utf-8")
        monkeypatch.setenv("MODU_INSPECTION_FOLDERS", str(config))
        monkeypatch.setenv("MODU_INSPECTION_ROOTS", str(camera))
        monkeypatch.setenv("PRETRAINED_WEIGHTS_CACHE_DIR", str(tmp_path / "approvals"))
        from backend.engine import rfdetr_fit
    from contextlib import ExitStack
    with ExitStack() as stack:
        if native:
            from fastapi.testclient import TestClient
            from backend.team_server import make_app
            from backend.tests.test_team_server import ORIGIN, PASSWORD, login
            dist = tmp_path / "dist"
            (dist / "assets").mkdir(parents=True)
            (dist / "index.html").write_text("test", encoding="utf-8")
            monkeypatch.setenv("VISION_AI_STUDIO_USER_DATA_DIR", str(tmp_path / "data"))
            team = make_app(tmp_path, dist, ORIGIN)
            team.state.accounts.bootstrap("admin", PASSWORD)
            api = stack.enter_context(TestClient(team, base_url=ORIGIN))
            api.headers.update(login(api, "admin"))
        else:
            start = stack.enter_context(live_daemon(tmp_path))
            api, _ = start()
        pid = create(api,"축 정렬","detection")
        base = f"/api/v2/projects/{pid}"
        api.post(base+"/labels",json={"name":"part"}).raise_for_status()
        if recipe == "rfdetr_nano_obb":
            api.patch(base, json={"directionEnabled": True, "reviewThreshold": .02}).raise_for_status()
        files, boxes = [],{}
        for i in range(32 if native else 12):
            r = RotatedBox(cx=40,cy=40,width=30,height=7,angle=i*(5 if native else 13)-80, direction=True if native else None)
            im = Image.new("RGB",(80,80))
            ImageDraw.Draw(im).polygon([tuple(p) for p in r.corners()], fill="white")
            buffer = io.BytesIO()
            im.save(buffer,"PNG")
            name = f"{i}.png"
            boxes[name] = dict(cls="part",id="a",rotated=r.model_dump(),**dict(zip(("x","y","w","h"),r.envelope())))
            files.append(("files",(name,buffer.getvalue(),"image/png")))
        imported = api.post(base+"/imports",files=files).json()
        assert wait(api,pid,imported["id"])["state"]=="done"
        for p in api.get(base+"/photos").json()["items"]:
            response = api.put(base+"/photos/"+p["id"]+"/annotation",
                       json=dict(revision=0,reviewed=True,boxes=[boxes[p["name"]]]))
            response.raise_for_status()
            assert response.json()["photo"]["boxes"][0]["rotated"]["height"]==7
        # A single CPU epoch misses too many photos for a designation at the measured cutoff.
        advanced = dict(model=recipe, epochs=5 if native else 1, inputSize=size)
        if native:
            advanced["splitRatios"] = [.25,.65,.1]  # 32 photos: a test part is required from 30 on
        if native:
            flight = api.post(base+"/training/preflight", json=dict(speed="fast", advanced=advanced))
            flight.raise_for_status()
            assert flight.json()["device"] == "cpu"
            # No approval is recorded on this server yet: the person learns it before the training, not after it.
            asked = api.post(base+"/training", json=dict(speed="fast", advanced=advanced))
            assert asked.status_code == 409 and asked.json()["code"] == "confirmation_required", asked.text
            assert asked.json()["details"]["designationBlocker"] == flight.json()["designationBlocker"]
        response = api.post(base+"/training",json=dict(speed="fast",advanced=advanced,
                                                       **(dict(confirmations=["pretrained_required"]) if native else {})))
        response.raise_for_status()
        job = wait(api,pid,response.json()["id"],timeout=300)
        assert job["state"]=="done",job
        model = base+"/models/"+job["modelId"]
        result = api.get(model+"/results").json()
        assert result["orientedMetrics"]["truthBoxes"] > 0
        models = api.get(base + "/models").json()["items"]
        trained = next(item for item in models if item["id"] == job["modelId"])
        assert trained["warmStart"] is False
        # Use a low display threshold to exercise non-empty geometry after a short training.
        sample = files[13 if native else 0][1]
        output = api.post(model+"/predict",files={"file":sample}).json()
        if native:
            assert output["boxes"] and all("headScore" in box for box in output["boxes"])
            assert output["upright"]["verdict"] == "REVIEW"
            assert api.post(model+"/aligned-crop?mode=upright", files={"file": sample}).status_code == 409
        assert "alignment" in output
        verify_inspection_package(api,base,job["modelId"],tmp_path,output,sample[1])
        if native:
            mid = job["modelId"]
            calibration = api.post(base+"/prelabel-jobs", json={"modelId": mid})
            calibration.raise_for_status()
            assert wait(api,pid,calibration.json()["id"])["state"] == "done"
            photos = [item["id"] for item in api.get(base+"/photos").json()["items"]]
            proposal = api.post(base+"/prelabel-jobs", json={"modelId": mid, "budget": 5, "photoIds": photos})
            proposal.raise_for_status()
            assert wait(api,pid,proposal.json()["id"])["state"] == "done"
            proposals = [box for photo in photos for box in
                         api.get(base+"/photos/"+photo+"/prelabel").json()["batch"]["proposals"]]
            assert proposals and all("rotated" in item for item in proposals)
            # The worker started from the configured file; without its recorded approval the model stays refused.
            refused = api.put(model+"/active", json={"reason": "승인 기록 전"})
            assert refused.status_code == 409 and refused.json()["code"] == "pretrained_required"
            register_weights(monkeypatch, rfdetr_fit.WEIGHTS_SHA256)
            approved = api.put(model+"/active", json={"reason": "회전 박스 시험"})
            assert approved.status_code == 200, (approved.text, result.get("validationRecall"))
            watched = api.post(model+"/inspections/watch", json={"folder": "camera", "quietSeconds": .1})
            watched.raise_for_status()
            run = base+"/inspections/"+watched.json()["id"]
            (camera/"part.png").write_bytes(sample[1])
            deadline = time.monotonic()+30
            while api.get(run).json()["processed"] != 1:
                assert time.monotonic() < deadline
                time.sleep(.1)
            api.post(run+"/cancel").raise_for_status()
            while api.get(run).json()["state"] != "aborted":
                assert time.monotonic() < deadline
                time.sleep(.1)
            key = api.post(base+"/inference-keys", json={"name": "검사 라인"}).json()["key"]
            api.cookies.clear()
            decision = api.post(model+"/infer?timeoutSeconds=30", files={"file": sample},
                                headers={"Authorization": "Bearer "+key})
            decision.raise_for_status()
            assert decision.json()["regions"] == output["boxes"], decision.json()
            assert decision.json()["upright"] == output["upright"], decision.json()


def test_native_rotated_options_refuse_missing_engine_and_unsupported_settings(tmp_path, monkeypatch):
    from backend.api.v2.training_options import Advanced, resolve
    from backend.api.v2.errors import ApiV2Error

    def check(**options):
        return resolve("detection", Advanced(model="rfdetr_nano_obb", **options), {}, "cpu")

    monkeypatch.delenv("MODU_RFDETR_OBB_PYTHON", raising=False)
    with pytest.raises(ApiV2Error):
        check()
    marker = tmp_path / "installed"
    marker.touch()
    for key in ("MODU_RFDETR_OBB_PYTHON", "MODU_RFDETR_OBB_WEIGHTS"):
        monkeypatch.setenv(key, str(marker))
    assert check()["inputSize"] == 384
    for values in (dict(pretrained=False), dict(warmStart="job_other"), dict(inputSize=320), dict(augmentation="strong")):
        with pytest.raises(ApiV2Error):
            check(**values)


def test_strict_false_budget_counts_well_centred_loose_boxes():
    from backend.engine.oriented_metrics import summarize
    target = dict(cx=20, cy=20, width=20, height=5, angle=0)
    annotations = [dict(rotated=target, category_id=1)]
    predictions = [dict(rotated=dict(target, width=100), confidence=.9, cls="part"),
                   dict(rotated=target, confidence=.8, cls="part")]
    result = summarize([(annotations, predictions)], ["part"], budgets=(0, 1))
    assert [row["strictIou50Recall"] for row in result["budgets"]] == [0, 1]
    assert result["budgets"][1]["strictFalsePerPhoto"] == 1


def test_missed_rotated_annotation_keeps_ground_truth_geometry(tmp_path):
    import json
    from PIL import Image
    from backend.engine.getitune_detection import Detector

    image = tmp_path / "v2" / "part.png"
    image.parent.mkdir()
    Image.new("RGB", (64, 64)).save(image)
    rotated = dict(cx=20, cy=20, width=12, height=6, angle=20)
    recipe = dict(rows=[[str(image), [[13, 15, 27, 25, 0]], "val", "p_one", "part.png"]],
                  orientedLabels={str(image): [dict(bbox=[13, 15, 14, 10], category_id=1, rotated=rotated)]})
    (tmp_path / "getitune-input.json").write_text(json.dumps(recipe), encoding="utf-8")
    detector = Detector.__new__(Detector)
    detector.root = tmp_path
    detector.project = {"project_dir": str(tmp_path)}
    detector.meta = {"classes": ["part"], "confidence": .5}
    detector.predict = lambda _: []
    result = detector.evaluate()
    assert result["mistakes"][0]["missed"][0]["rotated"] == rotated
    assert result["orientedMetrics"]["truthBoxes"] == 1
