"""Independent cross-check reproductions for merge 6976edd329 (verification only).

Open findings are marked ``xfail(strict=True)``.
"""
import hashlib
import json
from pathlib import Path
import threading
from types import SimpleNamespace

import numpy as np
import pytest
from fastapi.testclient import TestClient
from PIL import Image

from backend.api.v2 import (
    decision_records,
    designation,
    evaluation_orientation,
    field_evidence,
    home_summary,
    inspection,
    line_answers,
    localization_gate,
    model_binding,
    model_manifests,
    routes,
    store,
)
from backend.engine import model_files
from backend.engine.training_recipes import YOLOX_TINY_SHA256
from backend.tests.evaluation_record import with_measured_files
from backend.tests.test_one_checked_reading_2026_12_25 import answering  # noqa: F401
from backend.tests.test_api_v2 import create, server  # noqa: F401
from backend.tests.test_crosscheck_paths import shade, until
from backend.tests.test_crosscheck_verdict import project_of, rows, terminal
from backend.tests.test_team_server import ORIGIN, PASSWORD, login, team  # noqa: F401
from backend.tests.test_evaluation_orientation_2026_12_22 import prepared  # noqa: F401
from backend.tests.test_v2_evaluation_charts import MODEL, seeded  # noqa: F401
from backend.tests.test_weak_model_no_pass_2026_12_25 import GOOD, WEAK, sure_of


def _make_detection_photos(project, scores):
    root, photos = Path(project["models_dir"]) / MODEL, store.v2_dir(project) / "eval"
    root.mkdir(parents=True, exist_ok=True)
    photos.mkdir(parents=True, exist_ok=True)
    listed, originals = [], {}
    colours = {0.95: (250, 0, 0), 0.8: (0, 250, 0), 0.3: (0, 250, 250), None: (0, 0, 250)}
    for i, score in enumerate([*scores, *[None] * 5]):
        photo = photos / f"{i}.png"
        Image.new("RGB", (32, 32), colours[score]).save(photo)
        boxes = [[2, 2, 12, 12, 0]] if score else []
        listed.append([str(photo), boxes, "val", f"p{i}", photo.name])
        source = Path(photo)
        row = dict(
            id=f"p{i}",
            revision=1,
            name=photo.name,
            file=photo.name,
            sha256=store.sha256_file(source),
            width=32,
            height=32,
            reviewed=True,
            split="val",
            label=None,
            added_at=1000. + i,
            boxes=[dict(id="1", cls="scratch", x=2, y=2, w=10, h=10)] if boxes else [],
        )
        model_manifests.preserve(project, row, source=source)
        originals[f"p{i}"] = row
    classes = ["scratch"]
    recipe = dict(rows=listed, classes=classes)
    (root / "detector.onnx").write_bytes(b"good-weights")
    (root / "getitune-input.json").write_text(json.dumps(recipe))
    (root / "model_meta.json").write_text(
        json.dumps(
            dict(
                classes=classes, task="detection",
                confidence=0.5,
                recipe="yolox_tiny",
                pretrained=True,
                initialWeightsSha256=YOLOX_TINY_SHA256,
                pretrainedWeights=dict(used=True, reason=None),
            )
        )
    )
    digest = model_manifests.freeze(project, dict(photos=originals, labels=classes), {})
    with store.transaction(project) as state:
        state.update(labels=classes, photos=originals)
    return root, digest, len(listed)


@pytest.fixture
def detection_team(tmp_path, monkeypatch):
    from backend.engine.getitune_detection import Detector
    from backend.team_server import make_app

    inbox, out = tmp_path / "in", tmp_path / "out"
    inbox.mkdir()
    out.mkdir()
    folders = tmp_path / "folders.json"
    folders.write_text(json.dumps({"input": {"cam": str(inbox)}, "output": {"sorted": str(out)}}))
    monkeypatch.setenv("MODU_INSPECTION_FOLDERS", str(folders))
    monkeypatch.setenv("MODU_INSPECTION_ROOTS", f"{inbox}:{out}")
    monkeypatch.setenv("VISION_AI_STUDIO_USER_DATA_DIR", str(tmp_path / "state"))
    for module in (designation, home_summary):
        monkeypatch.setattr(module, "needs_pretrained_file", lambda *_: False)

    def settings(self, files):
        self.meta, self.files, self.enhancement = files.json("model_meta.json"), files, None

    def boxes(self, image, minimum_score=0):
        raw = (
            self.files.held("detector.onnx").data
            if getattr(self, "files", None) is not None
            else (self.root / "detector.onnx").read_bytes()
        )
        self.overflow_score = None
        if b"blind" in raw:
            return []
        score = sure_of(image)
        return (
            []
            if score is None or score < minimum_score
            else [dict(x=2, y=2, w=10, h=10, cls="scratch", confidence=score)]
        )

    monkeypatch.setattr(Detector, "load_files", settings)
    monkeypatch.setattr(Detector, "predict", boxes)
    original = routes._model
    monkeypatch.setattr(
        routes,
        "_model",
        lambda request, project, model_id, *, kind=None, require_files=True: (
            routes.require_model_kind(project, model_id, kind=kind)
            if model_id == MODEL
            else original(request, project, model_id, kind=kind)
        ),
    )
    monkeypatch.setattr(field_evidence, "excluded_inputs", lambda *_: (set(), set(), True))
    monkeypatch.setattr(field_evidence, "DEFAULT_AUDIT_PERCENT", 0)
    monkeypatch.setattr(line_answers, "PASS_RELEASED", True)

    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("frontend")
    team = make_app(tmp_path / "data", dist, ORIGIN)
    team.state.accounts.bootstrap("admin", PASSWORD)
    with TestClient(team, base_url=ORIGIN) as api:
        api.headers.update(login(api, "admin"))

        def build(scores, *, designate_without_eval=False):
            pid = create(api, "검증 모델", "detection")
            project = project_of(team.state.core, pid)
            root, digest, count = _make_detection_photos(project, scores)
            with store.transaction(project) as state:
                store.add_job(
                    state,
                    MODEL,
                    "training",
                    last_state="done",
                    signature="s",
                    manifestDigest=digest,
                    splitCounts=dict(val=count, test=0),
                )
                state.update(fieldAuditPercent=0, secondCheckPercent=0)
                if designate_without_eval:
                    state.update(
                        activeModelId=MODEL,
                        designationHistory=[
                            dict(
                                id="1",
                                at="2026-12-01T00:00:00+00:00",
                                actor="admin",
                                origin="designation",
                                modelId=MODEL,
                                previousModelId=None,
                            )
                        ],
                    )
            if designate_without_eval:
                files = model_files.read(root)
                with store.transaction(project) as state:
                    model_binding.record(state, MODEL, dict(digest=files.digest, files=files.digests), "designation")
            return api, project, f"/api/v2/projects/{pid}", root, inbox, out

        yield build
        for item in api.get("/api/v2/projects").json().get("items", []):
            base = f"/api/v2/projects/{item['id']}"
            for run in api.get(base + "/inspections").json().get("items", []):
                if run["state"] in ("running", "paused", "accepted"):
                    api.post(f"{base}/inspections/{run['id']}/cancel")
        until(lambda: not inspection._workers, 30)


def _seed_good_classifier(project, *, model_id=MODEL):
    from backend.tests.model_fixture import description

    root = Path(project["models_dir"]) / model_id
    root.mkdir(parents=True, exist_ok=True)
    (root / "classifier.onnx").write_bytes(b"good-classifier-weights")
    meta = description(
        "classification",
        pretrained=True,
        passGate=dict(normalClass="OK", cutoff=0.6),
    )
    scores = [["NG", "NG", 0.99]] * 100 + [["OK", "OK", 0.99]] * 10
    groups = [f"bad-{i}" for i in range(100)] + [f"good-{i}" for i in range(10)]
    (root / "model_meta.json").write_text(json.dumps(meta))
    scores_bytes = json.dumps(scores).encode("utf-8")
    (root / "validation_scores.json").write_bytes(scores_bytes)
    (root / "validation-scores-upright.json").write_text(
        json.dumps(dict(sha256=hashlib.sha256(scores_bytes).hexdigest()))
    )
    (root / "validation-groups.json").write_text(json.dumps(groups))
    (root / "getitune-input.json").write_text(json.dumps(dict(rows=[])))
    digest = model_files.fingerprint(root)
    with store.transaction(project) as state:
        state.update(normal_label="OK", labels=["NG", "OK"])
        for index, label in enumerate(("NG", "OK")):
            state["photos"][f"p_{index:032x}"] = dict(
                id=f"p_{index:032x}",
                file=f"photo-{index}.jpg",
                name=f"photo-{index}.jpg",
                label=label,
                split="val",
                reviewed=True,
                revision=1,
                width=24,
                height=12,
                sha256=f"{index:064x}",
                added_at="2026-12-01T00:00:00+00:00",
            )
        eval_record = dict(
            split="val",
            total=len(scores),
            correct=len(scores),
            usedForSelection=False,
            mistakes=[],
            evaluatedAt="2026-12-20T03:00:00+00:00",
            predictionRows=[],
            confusion=dict(labels=["NG", "OK"], cells=[[100, 0], [0, 10]]),
            **{evaluation_orientation.READ: True, model_binding.EVALUATED: digest},
        )
        store.add_job(
            state,
            model_id,
            "training",
            last_state="done",
            splitCounts=dict(train=0, val=len(scores), test=0),
            evaluation=eval_record,
            frozenResults=dict(eval_record),
        )
    with_measured_files(project, model_id)
    return root, meta, scores


def _replaced(api, base):
    def listed():
        row, = api.get(base + "/models").raise_for_status().json()["items"]
        return row

    until(lambda: (listed().get("modelUse") or {}).get("name") == "평가 미측정")
    return listed()


@pytest.mark.usefixtures("opened_release")
def test_f1_replaced_spatial_weights_need_a_reason_and_cannot_pass(detection_team):
    api, project, base, root, inbox, out = detection_team(GOOD)
    model_url = f"{base}/models/{MODEL}"
    # Evaluate while good weights are installed, then note the model files.
    api.get(model_url + "/results").raise_for_status()
    assert (root / "detection_evaluation.json").is_file()
    with_measured_files(project, MODEL)
    assert model_binding.evaluation_files(project, MODEL, store.job_entry(project, MODEL)).same is True

    # Replace detector weights with blind weights that locate 0/40 defects.
    (root / "detector.onnx").write_bytes(b"blind-weights")
    assert model_binding.evaluation_files(project, MODEL, store.job_entry(project, MODEL)).same is False

    listed = _replaced(api, base)
    preview = api.get(model_url + "/designation-preview").raise_for_status().json()
    home_item = next(
        item
        for item in api.get("/api/v2/home").raise_for_status().json()["items"]
        if item["projectId"] == project["id"]
    )
    assert listed["inspectionRefusal"] is preview["inspectionRefusal"] is None
    assert listed["modelUse"]["name"] == "평가 미측정"
    assert home_item["nextAction"] == "review_model"
    assert preview["warning"] == "evaluation_other_files" and preview["reasonRequired"]
    refused = api.put(model_url + "/active", json={})
    assert refused.status_code == 422 and refused.json()["details"]["warning"] == "evaluation_other_files"
    assert api.put(model_url + "/active", json={"reason": "확인함"}).status_code == 200
    assert api.get(base).json()["validationPolicy"]["reason"] == "stored_evaluation_required"
    from backend.tests.test_weak_model_no_pass_2026_12_25 import Doors
    doors = Doors(api, api.app, ORIGIN, project, base, inbox, out)
    doors.confirmed()
    _review_at_every_exit(doors)


def _review_at_every_exit(doors):
    import io
    import zipfile
    assert doors.single()[0] == "REVIEW"
    assert {v for v, _ in doors.folder()} == {"REVIEW"}
    answers, copies = doors.arrives(doors.watch())
    assert {v for v, _ in answers} == {"REVIEW"} and copies == {"재검"}
    key = doors.api.post(doors.base + "/inference-keys", json={"name": "검사 라인"}).raise_for_status().json()["key"]
    line, data = TestClient(doors.team, base_url=doors.origin), doors.photo()
    for _ in range(2):
        answer = line.post(doors.base + "/models/operating/infer", files={"file": ("part.png", data, "image/png")},
                           headers={"Authorization": "Bearer " + key, "Idempotency-Key": "same-part"}).raise_for_status()
        assert answer.json()["verdict"] == "재검", answer.text
    archive = doors.api.get(doors.model + "/package").raise_for_status()
    with zipfile.ZipFile(io.BytesIO(archive.content)) as package:
        assert json.loads(package.read("metadata.json"))["policy"]["suspendOK"] is True


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("task,graph", [("classification", "classifier"), ("anomaly", "patchcore"),
                                        ("segmentation", "segmenter"), ("detection", "detector")])
def test_earlier_files_at_every_exit(task, graph, detection_team, answering, tmp_path, monkeypatch):  # noqa: F811
    from backend.tests.stored_result_models import finish, pictures
    from backend.tests.test_weak_model_no_pass_2026_12_25 import Doors

    api, _, _, _, inbox, out = detection_team(GOOD)
    pid = create(api, "이전 평가", task)
    base = f"/api/v2/projects/{pid}"
    project = project_of(api.app.state.core, pid)
    monkeypatch.setattr(model_files.ModelFiles, "session", lambda *args: object())
    finish(project, task, MODEL, pictures(project, task), 0, tmp_path / "weights", monkeypatch)
    if task in ("classification", "segmentation"):
        (Path(project["models_dir"]) / MODEL / "getitune-input.json").write_text(json.dumps(dict(rows=[])))
    with store.transaction(project) as state:
        state.update(fieldAuditPercent=0, secondCheckPercent=0)
    model = f"{base}/models/{MODEL}"
    api.get(model + "/results").raise_for_status()
    api.get(base + "/models").raise_for_status()  # Also invalidate a cached answer.
    (Path(project["models_dir"]) / MODEL / f"{graph}.onnx").write_bytes(b"replacement")
    listed = _replaced(api, base)
    assert listed["modelUse"]["name"] == "평가 미측정"
    assert listed["modelUse"]["action"] == ("다시 평가하십시오." if task == "classification" else "다시 학습하십시오.")
    assert next(row for row in api.get("/api/v2/home").json()["items"] if row["projectId"] == pid)["nextAction"] == "review_model"
    assert api.get(model + "/results").raise_for_status().json()["operatingEvidence"]["status"] != "open"
    assert api.put(model + "/active", json={}).status_code == 422
    api.put(model + "/active", json={"reason": "직접 확인"}).raise_for_status()
    policy = api.get(base).raise_for_status().json()["validationPolicy"]
    assert policy["reviewAllNormal"] and policy["reason"] == "stored_evaluation_required", policy
    _review_at_every_exit(Doors(api, api.app, ORIGIN, project, base, inbox, out))


@pytest.mark.usefixtures("opened_release")
def test_f2_replaced_classifier_weights_report_automatic_pass_open_and_usable(server, monkeypatch):  # noqa: F811
    from backend.engine import getitune_runtime

    app, api = server
    pid = create(api, "분류 검증", "classification")
    project = project_of(app, pid)
    root, meta, scores = _seed_good_classifier(project)

    def fake_classifier(model_id, models_dir):
        if model_id != MODEL:
            return None
        folder = Path(models_dir) / model_id
        return SimpleNamespace(
            root=folder,
            metadata=json.loads((folder / "model_meta.json").read_text()),
            validation_scores=lambda: json.loads((folder / "validation_scores.json").read_text()),
            files=None,
        )

    monkeypatch.setattr(getitune_runtime, "classifier", fake_classifier)
    monkeypatch.setattr(routes, "_job_view", lambda *a, **k: {"state": "done"})
    monkeypatch.setattr(field_evidence, "excluded_inputs", lambda *_: (set(), set(), True))
    base = f"/api/v2/projects/{pid}"
    facts = routes._field_policy(project, MODEL, fake_classifier(MODEL, project["models_dir"]), store.read_state(project))
    assert "fieldConfig" in facts, facts
    config = facts["fieldConfig"]
    from backend.tests import test_field_evidence as field

    with decision_records.connection(store.v2_dir(project)) as db:
        for i in range(97):
            field.confirm(db, field.inspect(db, config, f"c-{i:03}", group=f"c-part-{i}", score=0.99), "NG")
    # Before weight replacement, evaluation files match and automatic pass is open.
    assert model_binding.evaluation_files(project, MODEL, store.job_entry(project, MODEL)).same is True
    assert evaluation_orientation.stands(project, MODEL) is True
    pre_policy = api.get(base).raise_for_status().json()["validationPolicy"]
    assert pre_policy["reviewAllNormal"] is False, (
        pre_policy.get("reason"),
        pre_policy.get("independentDefects"),
        pre_policy.get("independentMisses"),
        pre_policy.get("missRateUpper95"),
        pre_policy.get("reentryEvidence"),
    )
    pre_evidence = api.get(f"{base}/models/{MODEL}/results").raise_for_status().json()["operatingEvidence"]
    assert pre_evidence["status"] == "open", pre_evidence

    # Replace classifier weights with damaged bytes.
    (root / "classifier.onnx").write_bytes(b"damaged-always-ok-weights")
    assert model_binding.evaluation_files(project, MODEL, store.job_entry(project, MODEL)).same is False

    project_view = api.get(base).raise_for_status().json()
    results = api.get(f"{base}/models/{MODEL}/results").raise_for_status().json()
    listed = _replaced(api, base)

    problems = []
    if project_view.get("validationPolicy", {}).get("reviewAllNormal") is not True:
        problems.append(f"project.validationPolicy={project_view.get('validationPolicy')!r}")
    if results.get("validationPolicy", {}).get("reviewAllNormal") is not True:
        problems.append(f"results.validationPolicy.reviewAllNormal={results.get('validationPolicy', {}).get('reviewAllNormal')!r}")
    if (results.get("operatingEvidence") or {}).get("status") == "open":
        problems.append("results.operatingEvidence.status == 'open'")
    if (listed.get("modelUse") or {}).get("code") == "usable":
        problems.append("models.modelUse.code == 'usable'")
    assert not problems, "; ".join(problems)


def test_f3_designated_detector_beside_evaluation_disagrees_across_doors(detection_team):
    # Part 1: good model designated before detection_evaluation.json existed.
    api, good_project, good_base, good_root, inbox, _ = detection_team(GOOD, designate_without_eval=True)
    assert not (good_root / "detection_evaluation.json").is_file()
    good_results = api.get(f"{good_base}/models/{MODEL}/results").raise_for_status().json()
    assert good_results["validationRecall"]["object"]["hit"] == 40
    with model_files.using(model_binding.load(good_project, MODEL)):
        from backend.engine.getitune_detection import Detector
        assert Detector(good_project, MODEL).saved_evaluation()["photosWithMatchedDefect"] == 40
        assert localization_gate.stored_counts(good_project, MODEL, {})["photosWithMatchedDefect"] == 40
    assert good_results["operatingEvidence"]["reason"] == "miss_bound_exceeded"
    good_project_view = api.get(good_base).raise_for_status().json()

    # Confirm 97 field defects under the gate reported by the results evaluation.
    gate = localization_gate.policy(good_project, MODEL, store.metadata(good_project)[0], good_results)
    config = gate["fieldConfig"]
    from backend.tests import test_field_evidence as field

    prefix = f"{gate['threshold']}-"
    with decision_records.connection(store.v2_dir(good_project)) as db:
        for i in range(97):
            field.confirm(db, field.inspect(db, config, f"{prefix}{i:03}", group=f"{prefix}part-{i}", score=0.97), "NG")
    good_results = api.get(f"{good_base}/models/{MODEL}/results").raise_for_status().json()
    good_project_view = api.get(good_base).raise_for_status().json()
    (inbox / "check.png").write_bytes(shade(55))
    try:
        sent = api.post(f"{good_base}/models/{MODEL}/inspections/folder", json={"folder": "cam"})
        run_url = f"{good_base}/inspections/{sent.raise_for_status().json()['id']}"
        terminal(api, run_url)
        verdicts = {(row[0], row[1]) for row in rows(api, run_url).values()}
    finally:
        for path in inbox.iterdir():
            path.unlink()

    # Part 2: weak model (16/40 above cutoff 0.5) designated before detection_evaluation.json existed.
    weak_scores = [0.95] * 16 + [0.3] * 24
    _, weak_project, weak_base, weak_root, _, _ = detection_team(weak_scores, designate_without_eval=True)
    assert not (weak_root / "detection_evaluation.json").is_file()
    weak_results = api.get(f"{weak_base}/models/{MODEL}/results").raise_for_status().json()
    until(lambda: api.get(weak_base + "/models").raise_for_status().json()["items"][0].get("inspectionRefusal"))
    weak_listed, = api.get(weak_base + "/models").raise_for_status().json()["items"]
    weak_home = next(
        item
        for item in api.get("/api/v2/home").raise_for_status().json()["items"]
        if item["projectId"] == weak_project["id"]
    )

    problems = []
    good_res_reason = (good_results.get("operatingEvidence") or {}).get("reason")
    good_proj_reason = (good_project_view.get("validationPolicy") or {}).get("reason")
    if good_proj_reason == localization_gate.WEAK and good_res_reason != localization_gate.WEAK:
        problems.append(f"good project={good_proj_reason!r} while results={good_res_reason!r}")
    if any(reason == localization_gate.WEAK for _, reason in verdicts):
        problems.append(f"good folder inspection held: {sorted(verdicts)!r}")
    if weak_results.get("inspectionRefusal") is not None and weak_listed.get("inspectionRefusal") is None:
        problems.append(
            f"weak models.inspectionRefusal is None while results={weak_results['inspectionRefusal']['reason']!r}"
        )
    if weak_results.get("inspectionRefusal") is not None and weak_home.get("nextAction") != "retrain_model":
        problems.append(f"weak home.nextAction == {weak_home.get('nextAction')!r}")
    assert not problems, "; ".join(problems)


@pytest.mark.parametrize("threshold", [None, .7])
def test_a_bound_read_waits_for_the_job_that_a_list_starts(detection_team, monkeypatch, threshold):
    from backend.engine.getitune_detection import Detector
    from backend.tests.test_a_lost_evaluation_starts_one_job_2026_12_25 import ended
    api, project, base, root, _, _ = detection_team(GOOD, designate_without_eval=True)
    with store.transaction(project) as state:
        state["review_threshold"] = threshold
    made = []
    evaluate = Detector.evaluate

    def count(self, cutoff):
        made.append((cutoff, threading.current_thread().name.split("_")[0]))
        return evaluate(self, cutoff)

    monkeypatch.setattr(Detector, "evaluate", count)
    with model_files.using(model_binding.load(project, MODEL)):
        assert not Detector(project, MODEL).saved_evaluation(threshold)["countsComplete"]
    assert not made
    api.get(base + "/models").raise_for_status()
    api.get("/api/v2/home").raise_for_status()
    ended()
    assert {thread for _, thread in made} <= {"model-evaluation"}, made
    api.get(f"{base}/models/{MODEL}/results").raise_for_status()
    ended()
    previous = list(made)
    assert previous
    with model_files.using(model_binding.load(project, MODEL)):
        assert Detector(project, MODEL).saved_evaluation(threshold)["photosWithMatchedDefect"] == 40
    (root / "detector.onnx").write_bytes(b"blind")
    with model_files.using(model_files.read(root)):
        assert not Detector(project, MODEL).saved_evaluation(threshold)["countsComplete"]
        assert not localization_gate.stored_counts(project, MODEL, dict(review_threshold=threshold))
    assert made == previous


def test_f4_undecided_blind_audit_sample_leaks_prediction_and_visual_overlays(server, monkeypatch):  # noqa: F811
    from backend.tests.test_crosscheck_explain_2026_12_20 import JOB, saved_result
    from backend.tests.test_crosscheck_verdict import stand_in

    _, api = server
    _, _, path, saved, eval_url = saved_result(*server, monkeypatch, "rotation")
    base = eval_url.split("/models/")[0]
    with monkeypatch.context() as patch:
        stand_in(
            patch,
            lambda _: dict(
                prediction=saved,
                confidence=0.98,
                verdict="REVIEW",
                reason="audit_sample",
                boxes=[dict(x=4, y=4, w=20, h=14, cls=saved, confidence=0.98)],
                regions=[dict(x=4, y=4, w=20, h=14, cls=saved)],
                fieldAssignment=dict(stream="audit", wouldPass=True, photoScore=0.98, reason="audit_sample"),
            ),
        )
        sent = api.post(
            f"{base}/models/{JOB}/inspections/upload",
            files=[("files", ("quadrants.png", path.read_bytes(), "image/png"))],
        )
        run = f"{base}/inspections/{sent.raise_for_status().json()['id']}"
        assert terminal(api, run)["reviewCount"] == 1

    photo_item = api.get(run + "/photos").raise_for_status().json()["items"][0]
    plain_img = api.get(run + "/photos/1/image?overlay=false").raise_for_status().content
    overlay_img = api.get(run + "/photos/1/image?overlay=true").raise_for_status().content
    plain_base = api.get(run + "/photos/1/view/base.jpg?overlay=false").raise_for_status().content
    overlay_base = api.get(run + "/photos/1/view/base.jpg?overlay=true").raise_for_status().content
    eval_meta = api.get(eval_url).raise_for_status().json()
    eval_map = api.get(eval_url + "/map.png")

    problems = []
    if photo_item.get("prediction") is not None:
        problems.append(f"photo_view leaks prediction={photo_item.get('prediction')!r}")
    if (photo_item.get("fieldAssignment") or {}).get("wouldPass") is not None:
        problems.append("photo_view leaks fieldAssignment.wouldPass")
    if photo_item.get("explanationUrl") is not None:
        problems.append("photo_view leaks explanationUrl")
    if photo_item.get("regions"):
        problems.append("photo_view leaks regions")
    import io

    from PIL import ImageChops

    def _differs(left: bytes, right: bytes) -> bool:
        with Image.open(io.BytesIO(left)) as a, Image.open(io.BytesIO(right)) as b:
            return ImageChops.difference(a.convert("RGB"), b.convert("RGB")).getbbox() is not None

    if _differs(overlay_img, plain_img):
        problems.append("image?overlay=true paints overlay pixels onto blind audit sample")
    if overlay_base != plain_base:
        problems.append("view/base.jpg?overlay=true returns overlay variant for blind audit sample")
    if eval_meta.get("available") is True or eval_map.status_code == 200:
        problems.append(
            f"same-pixel evaluation map exposed during pending audit (available={eval_meta.get('available')}, status={eval_map.status_code})"
        )
    assert not problems, "; ".join(problems)


@pytest.mark.usefixtures("opened_release")
def test_f5_timed_out_line_reject_taken_from_findings_loses_pixel_identity(team, monkeypatch):  # noqa: F811
    import io

    from backend.api.v2 import line_inference, line_originals
    from backend.tests.test_crosscheck_explain_2026_12_20 import JOB, inspected
    from backend.tests.test_review_claude_explain_2026_12_22 import join

    app, owner = team
    owner.headers.update(login(owner, "admin"))
    project, _, root, url = inspected(app.state.core, owner, monkeypatch)
    base = url.split("/inspections/")[0]
    other = join(app, owner, base, "inspector")
    # First opinions are shown: where they are not, no map of the undecided photo is offered before the pass either.
    owner.put(base + "/review/settings", json=dict(secondCheckPercent=100, secondCheckBlind=False)).raise_for_status()

    out = io.BytesIO()
    Image.open(io.BytesIO((root / "1").read_bytes())).convert("RGB").save(out, "BMP")
    data = out.getvalue()
    known = dict(
        decisionId="line-1",
        project="p",
        time="2026-12-25T00:00:00+00:00",
        source="api",
        modelId=JOB,
        photoHash=hashlib.sha256(data).hexdigest(),
        name="part.bmp",
        verdict="재검",
        reasons=["timeout"],
        overrideHistory=[],
        policy={},
        regions=[],
        approximatePart=True,
    )
    said = dict(
        modelVerdict="NG",
        modelWouldPass=False,
        verdict="불합격",
        reasons=["NG"],
        prediction="NG",
        score=0.9,
        regions=[],
        policy={},
        modelVersion="1",
        policyVersion="1",
        modelFingerprint="f" * 64,
    )
    line_answers.keep_reject(project, known, said, key="part", fingerprint="[]", line_key="k", data=data)
    # Simulate the kept photo failing to persist / disappearing before the first person confirms the part.
    monkeypatch.setattr(line_originals, "keep", lambda *a, **k: None)
    line_inference.record_line(
        project,
        dict(known),
        data=data,
        region_revision=0,
        wait_limit=None,
        deadline=0.0,
        answering=True,
    )
    owner.put(
        base + "/line-decisions/line-1/confirmation",
        json=dict(revision=0, verdict="OK", visibleMs=900, partChecked=True, note="부품을 직접 확인함"),
    ).raise_for_status()
    with decision_records.connection(store.v2_dir(project)) as db:
        body = json.loads(db.execute("select body from mes.decisions where id='line-1'").fetchone()[0])
    assert body["lineSecondCheck"]["state"] == "pending"

    second_meta = other.get(url).raise_for_status().json()
    second_png = other.get(url + ".png")
    problems = []
    if second_meta.get("reasonCode") != "second_check":
        problems.append(
            f"second reviewer got reasonCode={second_meta.get('reasonCode')!r}, available={second_meta.get('available')!r}"
        )
    if second_png.status_code != 422:
        problems.append(f"second reviewer PNG status={second_png.status_code}")
    assert not problems, "; ".join(problems)


def test_f6_unsuitable_model_designates_without_reason(server, prepared, tmp_path, monkeypatch):  # noqa: F811
    from backend.tests import test_evaluation_orientation_2026_12_22 as old
    from backend.tests.stored_result_models import WHOLE, finish, pictures

    _, api = server
    monkeypatch.setattr(routes, "_job_view", lambda *a, **k: {"state": "done"})
    # Sub-case A: anomaly model with 0 misses and 0/6 good photos passed.
    pid = create(api, "이상 부적합", "anomaly")
    anom_project = project_of(server[0], pid)
    anom_base = f"/api/v2/projects/{pid}"
    ids = pictures(anom_project, "anomaly")
    finish(anom_project, "anomaly", WHOLE, ids, 0, tmp_path / "weights", monkeypatch)
    res_path = Path(anom_project["models_dir"]) / WHOLE / "anomaly-results.json"
    res_rows = json.loads(res_path.read_text(encoding="utf-8"))
    for row in res_rows:
        row["score"] = 0.95 if row["label"] == "good" else 0.90
    res_path.write_text(json.dumps(res_rows), encoding="utf-8")
    with_measured_files(anom_project, WHOLE)

    anom_forecast = api.get(f"{anom_base}/models/{WHOLE}/routing-forecast").raise_for_status().json()
    # The first list can still be waiting for the changed files to be read in the background.
    until(lambda: api.get(anom_base + "/models").raise_for_status().json()["items"][0].get("modelUse"))
    anom_listed, = api.get(anom_base + "/models").raise_for_status().json()["items"]
    assert (anom_forecast.get("modelUse") or {}).get("code") == "not_usable", anom_forecast.get("modelUse")
    assert (anom_listed.get("modelUse") or {}).get("code") == "not_usable", anom_listed.get("modelUse")
    anom_preview = api.get(f"{anom_base}/models/{WHOLE}/designation-preview").raise_for_status().json()
    anom_put = api.put(f"{anom_base}/models/{WHOLE}/active", json={})

    # Sub-case B: classification model requiring a reason until an inspection region is drawn.
    cls_api, cls_project, cls_base = prepared
    monkeypatch.setattr(old, "TEST", [(truth, prediction, 0.51) for truth, prediction, _ in old.TEST])
    old.model_from_before(cls_project)
    with store.transaction(cls_project) as state:
        state.pop("activeModelId")
        state["designationHistory"] = []
    old.started(cls_project)
    assert cls_api.put(f"{cls_base}/models/{MODEL}/active", json={}).status_code == 422
    cls_api.put(
        cls_base + "/inspection-region",
        json={
            "expectedRevision": 0,
            "include": [{"kind": "rect", "points": [[0.1, 0.1], [0.9, 0.9]]}],
            "outside": "review",
        },
    ).raise_for_status()
    cls_preview = cls_api.get(f"{cls_base}/models/{MODEL}/designation-preview").raise_for_status().json()
    cls_put = cls_api.put(f"{cls_base}/models/{MODEL}/active", json={})

    problems = []
    if not anom_preview.get("reasonRequired"):
        problems.append(f"anomaly preview reasonRequired={anom_preview.get('reasonRequired')!r}, warning={anom_preview.get('warning')!r}")
    if anom_put.status_code != 422:
        problems.append(f"anomaly PUT /active without reason returned {anom_put.status_code}")
    if not cls_preview.get("reasonRequired"):
        problems.append(f"classification (region changed) preview reasonRequired={cls_preview.get('reasonRequired')!r}, warning={cls_preview.get('warning')!r}")
    if cls_put.status_code != 422:
        problems.append(f"classification (region changed) PUT /active without reason returned {cls_put.status_code}")
    assert not problems, "; ".join(problems)


def test_f7_person_found_miss_leaves_warning_without_two_person_agreement(team, monkeypatch):  # noqa: F811
    from backend.api.v2 import training_options
    from backend.tests.test_evaluation_orientation_2026_12_22 import model_from_before, started
    from backend.tests.test_review_claude_explain_2026_12_22 import join

    app, owner = team
    owner.headers.update(login(owner, "admin"))
    pid = create(owner, "미검 해제", "classification")
    project = project_of(app.state.core, pid)
    base = f"/api/v2/projects/{pid}"
    second = join(app, owner, base, "manager")
    model_from_before(project)
    with store.transaction(project) as state:
        state.pop("activeModelId")
        state["designationHistory"] = []
    started(project)

    photos = store.read_state(project)["photos"]
    target_id, target = next(
        (photo_id, photo) for photo_id, photo in photos.items() if photo["split"] == "val" and photo["label"] == "OK"
    )

    def predict(request, project, model, data, name, **kwargs):
        label = next(p["label"] for p in store.read_state(project)["photos"].values() if p["name"] == name)
        return dict(
            prediction=label,
            confidence=0.98,
            verdict="OK" if label == "OK" else "NG",
            verdictAtThreshold="OK" if label == "OK" else "NG",
            heldModelGood=label == "OK",
        )

    monkeypatch.setattr(routes, "_predict", predict)
    monkeypatch.setattr(routes, "_job_view", lambda *a, **k: {"state": "done"})
    training_options.compare(None, project, [MODEL], "val")
    # A person discovers the photo called OK by the model is actually a defect.
    found = owner.patch(
        f"{base}/photos/{target_id}",
        json={"label": "NG", "revision": target["revision"]},
    ).raise_for_status().json()["photo"]
    before = owner.get(f"{base}/models/{MODEL}/designation-preview").raise_for_status().json()
    assert before["warning"] == "missed_defects" and before["reasonRequired"] is True, before
    assert owner.put(f"{base}/models/{MODEL}/active", json={}).status_code == 422

    # One person alone changes the defect photo back to good without two-person confirmation.
    patch_resp = second.patch(f"{base}/photos/{target_id}", json={"label": "OK", "revision": found["revision"]})
    after = owner.get(f"{base}/models/{MODEL}/designation-preview").raise_for_status().json()
    put_resp = owner.put(f"{base}/models/{MODEL}/active", json={})

    problems = []
    if patch_resp.status_code != 409 or patch_resp.json().get("code") != "label_confirmation_required":
        problems.append(
            f"single-person PATCH /photos/{{id}} returned {patch_resp.status_code} ({patch_resp.json().get('code')!r})"
        )
    if after.get("warning") != "missed_defects":
        problems.append(f"warning cleared to {after.get('warning')!r} (reasonRequired={after.get('reasonRequired')!r})")
    if put_resp.status_code != 422:
        problems.append(f"PUT /active without reason returned {put_resp.status_code}")
    assert not problems, "; ".join(problems)
