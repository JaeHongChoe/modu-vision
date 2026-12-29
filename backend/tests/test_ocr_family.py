import json
import pytest
from backend.engine import ocr_runtime as engine
from backend.tests.photo_shown import look
from backend.tests.folder_admin import admin_client
from backend.tests.test_api_v2 import server, create, png


@pytest.fixture
def provision_ocr(monkeypatch, tmp_path):
    for name in engine.files("mobile", "mobile"):
        (tmp_path / name).touch()
    monkeypatch.setenv("MODU_OCR_WEIGHTS", str(tmp_path))


@pytest.mark.parametrize(
    "text,rule,expected",
    [
        ("LOT-15", {"pattern": "@@@-##"}, True),
        ("LOT-I5", {"pattern": "@@@-##"}, False),
        ("79927398713", {"checksum": "luhn"}, True),
        ("１２", {"checksum": "luhn"}, False),
        ("가1", {"expected": "가1", "allowed": "가1", "length": 2}, True),
        ("A", {}, None),
    ],
)
def test_rule(text, rule, expected):
    assert engine.satisfies(text, rule) is expected


def test_recognize_drops_edge_spaces_from_blank_margin():
    import numpy as np

    alphabet = ["", " ", "A", "1"]
    # blank, space, A, blank, space, 1, space, space(repeat) -> " A 1 " decoded; edges are blank paper
    steps = [0, 1, 2, 0, 1, 3, 1, 1]
    probs = np.full((1, len(steps), len(alphabet)), 0.01, dtype=np.float32)
    for i, token in enumerate(steps):
        probs[0, i, token] = 0.9 - 0.01 * i

    class Session:
        def run(self, _, feeds):
            return [probs]

    text, scores = engine.recognize(np.zeros((48, 160, 3), dtype=np.uint8), Session(), alphabet)
    assert text == "A 1"
    assert len(scores) == 3 and scores[0] == pytest.approx(0.88)


def test_reader_made_before_edge_trimming_keeps_its_reading(monkeypatch):
    """Upgrading must not change what an existing reader returns for the same photo."""
    import numpy as np

    alphabet = ["", " ", "A"]
    steps = [2, 0, 1, 1]  # "A" followed by blank margin read as a space
    probs = np.full((1, len(steps), len(alphabet)), 0.001, dtype=np.float32)
    for i, token in enumerate(steps):
        probs[0, i, token] = 0.99

    class Session:
        def run(self, _, feeds):
            return [probs]

    monkeypatch.setattr(engine, "load", lambda *args: (None, Session(), alphabet))
    monkeypatch.setattr(engine, "detect", lambda *args: [[0, 0, 10, 10]])
    recipe = dict(automatic=True, regions=[dict(rule=dict(expected="A"))], threshold=0.5, policyVersion=2)
    before = engine.predict(png(), recipe, "")
    assert before["readings"][0]["text"] == "A " and before["verdict"] != "OK"
    without_version = engine.predict(png(), {k: v for k, v in recipe.items() if k != "policyVersion"}, "")
    assert without_version["readings"][0]["text"] == "A " and without_version["verdict"] != "OK"
    current = engine.predict(png(), dict(recipe, policyVersion=3), "")
    assert current["readings"][0]["text"] == "A" and current["verdict"] == "OK"


def test_no_pass_on_error_or_missing(monkeypatch):
    recipe = dict(
        automatic=True, regions=[dict(rule=dict(expected="OK"))], threshold=0.99
    )
    assert engine.predict(b"bad", recipe, "/missing")["verdict"] == "REVIEW"
    monkeypatch.setattr(engine, "load", lambda *args: (None, None, None))
    monkeypatch.setattr(engine, "detect", lambda *args: [])
    assert engine.predict(png(), recipe, "")["reason"] == "region_count_changed"
    monkeypatch.setattr(engine, "detect", lambda *args: [[0, 0, 10, 10]])
    monkeypatch.setattr(engine, "recognize", lambda *args: ("OK", [0.999, 0.989]))
    assert engine.predict(png(), recipe, "")["readings"][0]["verdict"] == "REVIEW"
    recipe.update(policyVersion=3, enhanced=True)
    monkeypatch.setattr(engine, "recognize", lambda *args: ("0K", [0.999, 0.999]))
    assert engine.predict(png(), recipe, "")["verdict"] == "NG"


def test_enhancement_can_crop_sparse_text():
    import numpy as np

    crop = np.full((104, 368, 3), 238, dtype=np.uint8)
    crop[41:52, 155:161] = 15
    crop[41:52, 167:173] = 15
    assert engine.enhance(crop).shape == crop.shape
    trimmed = engine.enhance(crop, sparse=True)
    assert trimmed.shape[0] < 30 and trimmed.shape[1] < 30
    assert trimmed.min() < 30


def test_reader_catalogue_distinguishes_installed_reader_and_training(server, monkeypatch, tmp_path, provision_ocr):
    import sys

    _, api = server
    prefix = "/api/v2/projects/" + create(api, "문자 읽기", "text_reading")
    for path, available in ((tmp_path / "missing", False), (tmp_path, False), (sys.executable, True)):
        monkeypatch.setenv("MODU_OCR_TRAIN_PYTHON", str(path))
        mobile, large = api.get(prefix + "/training/catalogue").json()["models"]
        assert mobile["engineAvailable"] is True
        assert mobile["trainable"] is available
        assert large["trainable"] is False


@pytest.mark.usefixtures("opened_release")
def test_reader_api(server, monkeypatch, tmp_path, provision_ocr):
    _, api = server
    monkeypatch.setenv("MODU_OCR_WEIGHTS", str(tmp_path))
    monkeypatch.setattr(engine, "load", lambda *args: (None, None, None))
    monkeypatch.setattr(engine, "recognize", lambda *args: ("A", [0.999]))
    prefix = "/api/v2/projects/" + create(api, "문자 읽기", "text_reading")
    response = api.post(
        prefix + "/imports",
        files=[
            ("files", ("lot.png", png(), "image/png")),
            ("files", ("other.png", png(123), "image/png")),
        ],
    )
    assert response.status_code == 202, response.text
    photos = api.get(prefix + "/photos").json()
    pid = photos["items"][0]["id"]
    body = dict(
        referencePhotoId=pid,
        regions=[dict(box=[0, 0, 32, 32], rule=dict(expected="A"))],
        calibration=[dict(photoId=p["id"], texts=["A"]) for p in photos["items"]],
    )
    response = api.post(prefix + "/ocr/readers", json=body)
    assert response.status_code == 201, response.text
    model = prefix + "/models/" + response.json()["modelId"]
    history = api.get(prefix + "/designations").json()
    assert history["items"][0]["origin"] == "reader"
    assert history["activeModelId"] == response.json()["modelId"]
    malformed = api.post(model + "/ocr/transcripts/import", json={"csv": '"unterminated'})
    assert malformed.status_code == 422 and malformed.json()["code"] == "invalid_csv"
    transcript = model + "/photos/" + pid + "/transcript"
    assert api.get(transcript).json() == {
        "revision": 1, "draft": ["A"], "accepted": None, "trainingTexts": ["A"],
    }
    assert api.post(transcript + "/accept", json={"revision": 1}).json()[
        "accepted"
    ] == ["A"]
    assert api.put(transcript, json={"texts": ["B"], "revision": 0}).status_code == 409
    assert api.get(transcript).json()["accepted"] == ["A"]
    assert api.get(model + "/results").json()["threshold"] == 0.50
    # The reading matches the rule. An inspection passes no photo of a reader by itself, so this door does not either.
    read = api.post(model + "/predict", files={"file": ("lot.png", png())}).json()
    assert [row["verdict"] for row in read["readings"]] == ["OK"]
    assert (read["verdict"], read["reason"], read["heldModelGood"]) == ("REVIEW", "pass_candidate_held", True)
    assert (
        api.post(model + "/predict", files={"file": ("bad.jpg", b"broken")}).json()[
            "verdict"
        ]
        == "REVIEW"
    )

    assert (
        api.get(prefix + "/training/catalogue").json()["models"][0]["trainable"]
        is False
    )
    assert (
        api.get(prefix + "/models").json()["items"][0]["id"]
        == response.json()["modelId"]
    )
    assert api.get(prefix + "/models").json()["items"][0]["automatic"] is False
    csv = f"photoId,region,text,revision\n{pid},1,B,2\n"
    result = api.post(model + "/ocr/transcripts/import", json={"csv": csv})
    assert result.json() == {"draftPhotos": 1}
    assert api.get(transcript).json() == {
        "revision": 3,
        "accepted": ["A"],
        "draft": ["B"],
        "trainingTexts": ["A"],
    }
    assert (
        api.post(model + "/ocr/transcripts/import", json={"csv": csv}).status_code
        == 409
    )
    corrected = api.post(transcript + "/accept", json={"revision": 3}).json()
    assert corrected["accepted"] == ["B"] and corrected["trainingTexts"] == ["A"]
    source = tmp_path / "camera"
    source.mkdir()
    (source / "lot.png").write_bytes(png())
    folders = tmp_path / "folders.json"
    folders.write_text(json.dumps({"input": {"camera": str(source)}}), encoding="utf-8")
    monkeypatch.setenv("MODU_INSPECTION_FOLDERS", str(folders))
    monkeypatch.setenv("MODU_INSPECTION_ROOTS", str(source))
    monkeypatch.setattr(engine, "recognize", lambda *args: ("A", [0.5]))
    submission = api.post(model + "/inspections/folder", json={"folder": "camera"})
    assert submission.status_code == 202, submission.text
    from backend.tests.test_inspection_runs import terminal

    run = prefix + "/inspections/" + submission.json()["id"]
    assert terminal(api, run)["reviewCount"] == 1
    row = api.get(run + "/photos").json()["items"][0]
    assert row["readings"][0]["text"] == "A"
    api.post(
        run + f"/photos/{row['id']}/decision", json={"decision": "NG"}
    ).raise_for_status()
    assert api.get(run + "/photos").json()["items"][0]["decision"] == "NG"


def test_ocr_tuning_cancel_concurrent_submission_and_restart(server, monkeypatch, tmp_path, provision_ocr):
    import sys
    import threading
    import time
    from backend.api.v2 import ocr_learning, store
    from backend.engine import ocr_runtime
    from backend.tests.test_api_v2_lifecycle import routes_project

    app, api = server
    pid = create(api, "OCR job hardening", "text_reading")
    prefix = "/api/v2/projects/" + pid
    project = routes_project(next(app.state.project_dir.glob(f"*-{pid}")))
    monkeypatch.setenv("MODU_OCR_WEIGHTS", str(tmp_path))
    monkeypatch.setenv("MODU_OCR_TRAIN_PYTHON", sys.executable)
    monkeypatch.setattr(ocr_runtime, "load", lambda *args: (None, None, None))
    assert api.post(prefix + "/imports", files={"files": ("part.png", png())}).status_code == 202
    photo, = api.get(prefix + "/photos").json()["items"]
    model = api.post(prefix + "/ocr/readers", json={
        "referencePhotoId": photo["id"], "regions": [{"box": [0, 0, 32, 32]}],
    }).json()["modelId"]
    entered = threading.Event()

    def train(*args):
        entered.set()
        assert args[-1].wait(10)
        raise InterruptedError

    monkeypatch.setattr(ocr_learning, "train", train)
    submit = prefix + f"/models/{model}/ocr/fine-tune"
    accepted = api.post(submit, json={"epochs": 1})
    assert accepted.status_code == 202 and entered.wait(10)
    job = prefix + "/jobs/" + accepted.json()["id"]
    try:
        assert api.post(submit, json={"epochs": 1}).json()["code"] == "training_running"
    finally:
        assert api.post(job + "/cancel").status_code == 202
    deadline = time.monotonic() + 10
    while (state := api.get(job).json()["state"]) == "stopping" and time.monotonic() < deadline:
        time.sleep(.01)
    assert state == "stopped"
    with store.transaction(project) as project_state:
        store.add_job(project_state, "job_ocr_orphan", "training", last_state="running", ocr=True, ocrTune=True)
    from backend.api.v2 import routes
    assert api.get(prefix + "/jobs/job_ocr_orphan").json()["state"] == "running"
    assert store.job_entry(project, "job_ocr_orphan")["last_state"] == "running"
    routes.recover_trainings(app, project)
    assert store.job_entry(project, "job_ocr_orphan")["last_state"] == "failed"
    assert api.get(prefix + "/jobs/job_ocr_orphan").json()["state"] == "failed"


def test_installed_package(server, tmp_path, monkeypatch):
    import os
    import subprocess
    import sys
    import zipfile
    import io

    directory = os.getenv("MODU_OCR_TEST_ASSETS")
    if not directory:
        pytest.skip("optional PP-OCRv5 weights")
    monkeypatch.setenv("MODU_OCR_WEIGHTS", directory)
    _, api = server
    prefix = "/api/v2/projects/" + create(api, "패키지", "text_reading")
    api.post(
        prefix + "/imports", files={"files": ("lot.png", png())}
    ).raise_for_status()
    photo = api.get(prefix + "/photos").json()["items"][0]["id"]
    body = dict(referencePhotoId=photo, regions=[dict(box=[0, 0, 64, 64])])
    model = (
        prefix
        + "/models/"
        + api.post(prefix + "/ocr/readers", json=body).json()["modelId"]
    )
    res = api.get(model + "/package")
    res.raise_for_status()
    with zipfile.ZipFile(io.BytesIO(res.content)) as archive:
        archive.extractall(tmp_path)
        names = archive.namelist()
    readme = (tmp_path / "README.txt").read_text(encoding="utf-8")
    assert "모델 번호: " in readme and "job_" not in readme and all(name in readme for name in names)
    (tmp_path / "input.png").write_bytes(png())
    remote = api.post(model + "/predict", files={"file": ("input.png", png())}).json()
    example = subprocess.check_output(
        [sys.executable, "predict.py", "input.png"], cwd=tmp_path
    )
    result = json.loads(example)
    assert result["reason"] is None
    assert result["verdict"] == remote["verdict"] == "REVIEW"
    assert result["readings"] == remote["readings"]


def test_independent_calibration_and_weak_evidence_gate():
    from backend.engine.ocr_calibration import calibrate

    region = dict(rule={"pattern": "@@-##"})
    good = [("KA-12", dict(text="KA-12", confidence=0.8))]
    wrong = [("KA-13", dict(text="KA-12", confidence=0.9))]
    assert not calibrate([region], [good], [wrong])[0]["enabled"]
    assert region["threshold"] is None
    assert not calibrate([region], [good], [good])[0]["enabled"]
    known_bad = [("KA-O1", dict(text="KA-O1", confidence=0.99))]
    assert calibrate([region], [good, known_bad], [good])[0]["enabled"]
    very_good = [("KA-12", dict(text="KA-12", confidence=0.99999))]
    confidently_wrong = [("KA-O1", dict(text="KA-01", confidence=0.998))]
    assert not calibrate([region], [very_good, confidently_wrong], [very_good] * 2)[0][
        "enabled"
    ]
    weak = dict(rule={"length": 5})
    high = [("KA-12", dict(text="KA-12", confidence=0.999))]
    assert not calibrate([weak], [high], [high] * 28)[0]["enabled"]
    assert calibrate([weak], [high], [high] * 29)[0]["enabled"]


def test_ocr_fine_tune_and_compare(server, tmp_path, monkeypatch):
    import os
    from backend.api.v2.ocr_learning import partition
    from scripts.rebuild.ocr_benchmark import sample
    import hashlib

    directory = os.getenv("MODU_OCR_TEST_ASSETS")
    if not directory or not os.getenv("MODU_OCR_TEST_TRAIN_PYTHON"):
        pytest.skip("optional installed OCR training worker")
    monkeypatch.setenv("MODU_OCR_WEIGHTS", directory)
    monkeypatch.setenv(
        "MODU_OCR_TRAIN_PYTHON", os.environ["MODU_OCR_TEST_TRAIN_PYTHON"]
    )
    _, api = server
    prefix = "/api/v2/projects/" + create(api, "전사 학습", "text_reading")
    truth = {}
    selected = {}
    for i in range(200):
        text, data = sample(i)
        split = partition(hashlib.sha256(data).hexdigest())
        if split not in selected:
            name = f"{i}.png"
            selected[split] = (name, data)
            truth[name] = text
        if len(selected) == 4:
            break
    api.post(
        prefix + "/imports", files=[("files", file) for file in selected.values()]
    ).raise_for_status()
    photos = api.get(prefix + "/photos").json()["items"]
    body = dict(
        referencePhotoId=photos[0]["id"],
        regions=[dict(box=[0, 0, 320, 72], rule=dict(length=9))],
    )
    parent = api.post(prefix + "/ocr/readers", json=body).json()["modelId"]
    model = prefix + "/models/" + parent
    csv = "photoId,region,text,revision\n" + "".join(
        f"{p['id']},1,{truth[p['name']]},0\n" for p in photos
    )
    api.post(model + "/ocr/transcripts/import", json={"csv": csv}).raise_for_status()
    for p in photos:
        api.post(
            model + "/photos/" + p["id"] + "/transcript/accept", json={"revision": 1}
        ).raise_for_status()
    result = api.post(
        prefix + "/training", json={"advanced": {"warmStart": parent, "epochs": 1}}
    )
    assert result.status_code == 202, result.text
    child = result.json()["modelId"]
    import time

    for _ in range(240):
        job = api.get(prefix + "/jobs/" + child).json()
        if job["state"] in ("done", "failed", "stopped"):
            break
        time.sleep(0.25)
    assert job["state"] == "done", job
    compare = api.post(prefix + "/models/compare", json={"models": [parent, child]})
    assert compare.status_code == 200, compare.text
    assert [m["crops"] for m in compare.json()["models"]] == [1, 1]
    models = {row["id"]: row for row in api.get(prefix + "/models").json()["items"]}
    assert models[child]["parent"] == parent and models[child]["recognizer"] == "mobile"
    pred = api.post(
        prefix + "/models/" + child + "/predict", files={"file": selected["test"]}
    ).json()
    assert pred["reason"] is None and pred["verdict"] == "REVIEW"
    assert api.get(prefix + "/models/" + child + "/package").status_code == 200


def test_installed_reader_inspects_new_serials(server, tmp_path, monkeypatch):
    import io
    import os
    from PIL import Image, ImageDraw, ImageFont
    from backend.tests.test_inspection_runs import terminal

    assets = os.getenv("MODU_OCR_TEST_ASSETS")
    if not assets:
        pytest.skip("optional PP-OCRv5 weights")
    monkeypatch.setenv("MODU_OCR_WEIGHTS", assets)
    folder = tmp_path / "incoming"
    folder.mkdir()
    monkeypatch.setenv("MODU_INSPECTION_ROOTS", str(tmp_path))
    font = ImageFont.truetype("DejaVuSans.ttf", 44)

    def marking(serial):
        image = Image.new("RGB", (320, 80), "white")
        ImageDraw.Draw(image).text((12, 8), serial, font=font, fill="black")
        output = io.BytesIO()
        image.save(output, "PNG")
        return output.getvalue()

    _, api = server
    admin_client(api.app).post("/api/v2/server/inspection-folders", json={"name": "일련번호", "input": str(folder)}).raise_for_status()
    base = "/api/v2/projects/" + create(api, task="text_reading")
    api.post(base + "/imports", files={"files": ("reference.png", marking("SN-000000"))}).raise_for_status()
    reference, = api.get(base + "/photos").json()["items"]
    recipe = {"referencePhotoId": reference["id"], "regions": [{"box": [0, 0, 320, 80]}]}
    model = api.post(base + "/ocr/readers", json=recipe).json()["modelId"]
    assert api.get(base + "/designations").json()["activeModelId"] == model
    for i in range(12):
        code = f"SN-{(15013 * i + 27391):06d}"
        (folder / f"{code}.png").write_bytes(marking(code))
    path = base + "/models/" + model
    api.get(path + "/results").raise_for_status()
    submitted = api.post(path + "/inspections/folder", json={"folder": "일련번호"})
    submitted.raise_for_status()
    run = base + "/inspections/" + submitted.json()["id"]
    assert terminal(api, run)["processed"] == 12
    rows = api.get(run + "/photos").json()["items"]
    assert len(rows) == 12
    exact = sum(row["readings"][0]["text"] == row["name"][:-4] for row in rows)
    print(f"Serial exact match: {exact}/{len(rows)}")
    assert exact >= 10
    first = run + f"/photos/{rows[0]['id']}/decision"
    look(api, run, rows[0]["id"])
    assert api.post(first, json={"decision": "OK"}).json()["decision"] == "OK"
