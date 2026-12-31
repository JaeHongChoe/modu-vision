"""A model that may not inspect at the review threshold in force gets no automatic pass, whatever the field has shown (R289).

A model located the defect in 40 of 40 photos and operates. The threshold is raised, and the evaluation of the product at
the new one locates 16 of 40: every page says not to inspect with it. With enough defects confirmed in the field it still
passed parts by itself in a folder, live and on the line, and in the single photo test.
Only the output of the network is a stand-in here. Files, evaluations, gates, the field ledger and the routes are the product's.
"""
import json
import threading
from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient
from httpx import HTTPStatusError
from PIL import Image

from backend.api.v2 import (decision_records, designation, field_evidence, inspection, line_answers, listed_files,
                            localization_gate, model_binding, routes, store)
from backend.engine.training_recipes import YOLOX_TINY_SHA256
from backend.tests.evaluation_record import with_measured_files
from backend.tests.test_api_v2 import create
from backend.tests.test_crosscheck_paths import publish, shade, until
from backend.tests.test_crosscheck_verdict import project_of, rows, terminal
from backend.tests.test_v2_evaluation_charts import MODEL

COLOURS = {.95: (250, 0, 0), .8: (0, 250, 0), None: (0, 0, 250)}
RAISED = .9
WEAK, GOOD = [.95] * 16 + [.8] * 24, [.95] * 40   # how sure the model is of the defect in each evaluated photo
DENSE = ["detection", "segmentation"]


def sure_of(image):
    """How sure the stand-in is of a defect in this photo. A photo of the inspection shows none."""
    seen = image.convert("RGB").getpixel((5, 5))
    return next((score for score, colour in COLOURS.items()
                 if score and all(abs(a - b) < 20 for a, b in zip(seen, colour))), None)


@pytest.fixture
def product(tmp_path, monkeypatch):
    from backend.api.v2 import home_summary, routes
    from backend.engine.getitune_detection import Detector
    from backend.engine.segmentation_runtime import Segmenter
    from backend.team_server import make_app
    from backend.tests.test_team_server import ORIGIN, PASSWORD, login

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
        self.overflow_score, score = None, sure_of(image)
        return [] if score is None or score < minimum_score else [
            dict(x=2, y=2, w=10, h=10, cls="scratch", confidence=score)]

    def mask(self, image):
        score, size = sure_of(image), (image.size[1], image.size[0])
        found = np.zeros(size, np.uint8)
        if score:
            found[2:12, 2:12] = 1
        return found, np.full(size, score or 1, np.float32)

    monkeypatch.setattr(Detector, "load_files", settings)
    monkeypatch.setattr(Detector, "predict", boxes)
    monkeypatch.setattr(Segmenter, "load_files", settings)
    monkeypatch.setattr(Segmenter, "run", mask)
    original = routes._model
    monkeypatch.setattr(routes, "_model", lambda request, project, model_id, *, kind=None, require_files=True:
                        routes.require_model_kind(project, model_id, kind=kind) if model_id == MODEL
                        else original(request, project, model_id, kind=kind))
    monkeypatch.setattr(field_evidence, "excluded_inputs", lambda *_: (set(), set(), True))
    monkeypatch.setattr(field_evidence, "DEFAULT_AUDIT_PERCENT", 0)   # no photo is drawn as a sample
    monkeypatch.setattr(line_answers, "PASS_RELEASED", True)          # as shipped the line gives no pass at all
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("frontend")
    team = make_app(tmp_path / "data", dist, ORIGIN)
    team.state.accounts.bootstrap("admin", PASSWORD)
    with TestClient(team, base_url=ORIGIN) as api:
        api.headers.update(login(api, "admin"))

        def build(task, scores, *, beside=False):
            pid = create(api, "운영 모델", task)
            project = project_of(team.state.core, pid)
            evaluated(project, task, scores)
            base = f"/api/v2/projects/{pid}"
            if beside:
                # Before the upgrade a designation could be recorded without a stored evaluation.
                from backend.engine import model_files
                files = model_files.read(Path(project["models_dir"]) / MODEL)
                with store.transaction(project) as state:
                    model_binding.record(state, MODEL, dict(digest=files.digest, files=files.digests), "designation")
            api.get(f"{base}/models/{MODEL}/results").raise_for_status()   # the product evaluates and keeps it
            with_measured_files(project, MODEL)
            if not beside:
                files = model_binding.identity(project, MODEL)
                with store.transaction(project) as state:
                    model_binding.record(state, MODEL, files, "designation")
            return Doors(api, team, ORIGIN, project, base, inbox, out)
        yield build
        for item in api.get("/api/v2/projects").json().get("items", []):
            base = f"/api/v2/projects/{item['id']}"
            for run in api.get(base + "/inspections").json().get("items", []):
                if run["state"] in ("running", "paused", "accepted"):
                    api.post(f"{base}/inspections/{run['id']}/cancel")
        until(lambda: not inspection._workers, 30)


def evaluated(project, task, scores):
    """Independent test photos show one defect each and five good ones. Validation uses separate files."""
    from backend.api.v2 import model_manifests
    from backend.engine import segmentation_runtime

    root, photos = Path(project["models_dir"]) / MODEL, store.v2_dir(project) / "eval"
    root.mkdir(parents=True)
    photos.mkdir(parents=True)
    listed = []
    test = [*scores, *[None] * 5]
    for i, score in enumerate([*test, .95, None]):
        side = "test" if i < len(test) else "val"
        photo, truth = photos / f"{i}.png", photos / f"{i}.mask.png"
        image = Image.new("RGB", (32, 32), COLOURS[score])
        image.putpixel((0, 0), (i, i, i))
        image.save(photo)
        marked = np.zeros((32, 32), np.uint8)
        if score:
            marked[2:12, 2:12] = 1
        Image.fromarray(marked).save(truth)
        listed.append([str(photo), [[2, 2, 12, 12, 0]] if score else [], side, f"p{i}", photo.name]
                      if task == "detection" else [str(photo), str(truth), side, f"p{i}", photo.name])
    classes = ["scratch"] if task == "detection" else ["background", "scratch"]
    recipe = dict(rows=listed, classes=classes)
    if task == "detection":
        recipe.update(rows=listed[len(test):], heldOutRows=listed[:len(test)])
    (root / ("detector.onnx" if task == "detection" else "segmenter.onnx")).write_bytes(b"weights")
    (root / "getitune-input.json").write_text(json.dumps(recipe))
    (root / "model_meta.json").write_text(json.dumps(dict(
        classes=classes, confidence=.5, recipe="yolox_tiny", pretrained=True, initialWeightsSha256=YOLOX_TINY_SHA256,
        pretrainedWeights=dict(used=True, reason=None))))
    if task == "segmentation":
        segmentation_runtime.evaluate(root, recipe, threading.Event())
    originals = {}
    if task == "detection":
        for path, boxes, split, pid, name in listed:
            source = Path(path)
            row = dict(id=pid, revision=1, name=name, file=name, sha256=store.sha256_file(source), width=32, height=32,
                       reviewed=True, split=split, label=None, added_at=1000. + len(originals),
                       boxes=[dict(id="1", cls="scratch", x=2, y=2, w=10, h=10)] if boxes else [])
            model_manifests.preserve(project, row, source=source)
            originals[pid] = row
    digest = model_manifests.freeze(project, dict(photos=originals, labels=classes), {})
    with store.transaction(project) as state:
        # A positive control needs the same confirmed labels as its evaluation.
        if originals:
            state.update(labels=classes, photos=originals)
        store.add_job(state, MODEL, "training", last_state="done", signature="s", manifestDigest=digest,
                      splitCounts=dict(val=len(listed) - len(test), test=len(test)))
        state.update(fieldAuditPercent=0, secondCheckPercent=0, activeModelId=MODEL, designationHistory=[dict(
            id="1", at="2026-12-01T00:00:00+00:00", actor="local", origin="designation", modelId=MODEL,
            previousModelId=None)])


class Doors:
    """Every way a photo is judged. Each answers with the set of (verdict, reason) it gave."""
    def __init__(self, api, team, origin, project, base, inbox, out):
        self.api, self.team, self.origin, self.project, self.base = api, team, origin, project, base
        self.inbox, self.out, self.model, self.made = inbox, out, f"{base}/models/{MODEL}", 0

    def photo(self):
        self.made += 1
        return shade(40 + self.made)

    def gate(self):
        return localization_gate.current(self.project, MODEL, store.metadata(self.project)[0])

    def confirmed(self, count=97):
        """That many defects of the field, found by the model at the threshold in force and confirmed, and none missed."""
        from backend.tests import test_field_evidence as field
        config, prefix = self.gate()["fieldConfig"], f"{self.gate()['threshold']}-"
        with decision_records.connection(store.v2_dir(self.project)) as db:
            for i in range(count):
                field.confirm(db, field.inspect(db, config, f"{prefix}{i:03}", group=f"{prefix}part-{i}", score=.97), "NG")

    def raised(self):
        """The rule as a project of an earlier version has it stored. This version takes no higher threshold for detection."""
        if self.project["task"] == "detection":
            refused = self.api.patch(self.base, json={"reviewThreshold": RAISED})
            assert (refused.status_code, refused.json()["code"]) == (422, "looser_pass_rule"), refused.text
        with pytest.MonkeyPatch.context() as earlier:
            earlier.setattr(routes, "check_pass_rule", lambda *args, **kwargs: None)
            self.api.patch(self.base, json={"reviewThreshold": RAISED}).raise_for_status()

    def listed(self):
        """The model in the list, once the files that the list reads behind its first answer are known (``listed_files``)."""
        self.api.get(self.base + "/models").raise_for_status()
        listed_files._reader.submit(lambda: None).result(timeout=15)
        item, = self.api.get(self.base + "/models").raise_for_status().json()["items"]
        return item

    def pages(self):
        """What the result page, the list and the preview of a designation say."""
        listed = self.listed()
        said = [self.api.get(f"{self.model}/{page}").raise_for_status().json()["inspectionRefusal"]
                for page in ("results", "designation-preview")]
        return {refusal and refusal["reason"] for refusal in (*said, listed["inspectionRefusal"])}

    def finished(self, sent):
        run = self.base + "/inspections/" + sent.raise_for_status().json()["id"]
        terminal(self.api, run)
        return {(row[0], row[1]) for row in rows(self.api, run).values()}

    def upload(self):
        return self.finished(self.api.post(self.model + "/inspections/upload", files=[
            ("files", (f"p{i}.png", self.photo(), "image/png")) for i in range(2)]))

    def folder(self):
        for i in range(2):
            publish(self.inbox / f"f{i}.png", self.photo())
        try:
            return self.finished(self.api.post(self.model + "/inspections/folder", json={"folder": "cam"}))
        finally:
            for path in self.inbox.iterdir():
                path.unlink()

    def watch(self):
        return self.base + "/inspections/" + self.api.post(self.model + "/inspections/watch", json={
            "folder": "cam", "quietSeconds": .1, "publication": "rename", "copyTo": "sorted"}).raise_for_status().json()["id"]

    def arrives(self, run):
        """Two photos come to a live inspection: what it answered, and the folders its copies went to."""
        for i in range(2):
            publish(self.inbox / f"l{i}.png", self.photo())
        copies = lambda: [path for path in self.out.rglob("*.png") if not path.name.startswith(".")]
        until(lambda: self.api.get(run).json()["processed"] == 2 and len(copies()) == 2, 60)
        answers = {(row[0], row[1]) for row in rows(self.api, run).values()}
        self.api.post(run + "/cancel").raise_for_status()
        until(lambda: not inspection._workers, 30)
        return answers, {path.parent.name for path in copies()}

    def line(self):
        key = self.api.post(self.base + "/inference-keys", json={"name": "검사 라인"}).raise_for_status().json()["key"]
        answer = TestClient(self.team, base_url=self.origin).post(
            f"{self.base}/models/operating/infer", files={"file": ("part.png", self.photo(), "image/png")},
            headers={"Authorization": "Bearer " + key}).raise_for_status().json()
        return answer["verdict"], *answer["reasons"]

    def single(self):
        answer = self.api.post(self.model + "/predict", files={"file": ("part.png", self.photo(), "image/png")})
        return answer.raise_for_status().json()["verdict"], answer.json().get("reason")


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("task", DENSE)
def test_a_model_too_weak_for_the_raised_threshold_passes_nothing_by_itself(product, monkeypatch, task):
    doors = product(task, WEAK)
    doors.confirmed()
    assert doors.pages() == {None} and doors.gate()["reason"] is None
    assert doors.upload() == {("OK", None)} and doors.single() == ("OK", None)   # at the threshold it was made for

    doors.raised()
    assert doors.pages() == {"few_photos"} and doors.gate()["reason"] == "insufficient_localization"
    doors.confirmed(150)
    gate = doors.gate()
    assert gate["independentDefects"] == 150 and gate["independentMisses"] == 0
    assert gate["reviewAllNormal"] and gate["reason"] == "insufficient_localization" and not gate["verified"]

    for door in (doors.upload, doors.folder, doors.watch):   # no inspection begins with it
        with pytest.raises(HTTPStatusError) as refused:
            door()
        answer = refused.value.response
        assert (answer.status_code, answer.json()["code"], answer.json()["details"]["reason"]) == (
            409, "model_may_not_inspect", "few_photos"), answer.text
    with monkeypatch.context() as earlier:   # one that a version without this refusal began passes nothing either
        earlier.setattr(localization_gate, "operating_refusal", lambda *_: None)
        assert doors.upload() == {("REVIEW", "pass_candidate_held")}
        assert doors.folder() == {("REVIEW", "pass_candidate_held")}
        run = doors.watch()
    answers, copies = doors.arrives(run)
    assert answers == {("REVIEW", "pass_candidate_held")} and copies == {"재검"}
    assert doors.line()[0] == "재검"
    verdict, reason = doors.single()
    assert verdict == "REVIEW" and reason in ("unverified_empty_detection", "pass_candidate_held")


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("task", DENSE)
def test_a_model_that_is_good_at_the_raised_threshold_still_passes(product, task):
    doors = product(task, GOOD)
    doors.raised()
    assert doors.pages() == {None} and doors.gate()["reason"] == "miss_bound_exceeded"
    assert doors.single()[0] == "REVIEW"   # nothing confirmed at this threshold yet
    doors.confirmed()
    assert doors.gate()["reason"] is None
    assert doors.upload() == doors.folder() == {("OK", None)}
    answers, copies = doors.arrives(doors.watch())
    assert answers == {("OK", None)} and copies == {"합격"}
    assert doors.line()[0] == "합격" and doors.single() == ("OK", None)


def settings_of(doors, run):
    with inspection.connection(store.v2_dir(doors.project) / "inspections" / run.rsplit("/", 1)[1]) as db:
        return json.loads(db.execute("select spec from run").fetchone()[0])


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("task", DENSE)
def test_a_live_inspection_of_an_earlier_version_goes_on_without_a_pass(product, monkeypatch, task):
    """Its settings were kept when the gate still asked for one defect in ten."""
    doors = product(task, WEAK)
    doors.raised()
    with monkeypatch.context() as earlier:
        earlier.setattr(localization_gate, "inspection_refusal", lambda *_: None)
        doors.confirmed(150)
        assert doors.gate()["reason"] is None
        run = doors.watch()
        until(lambda: settings_of(doors, run).get("policy"), 30)
    assert settings_of(doors, run)["policy"]["fieldConfig"]["baseReason"] == "miss_bound_exceeded"
    answers, copies = doors.arrives(run)
    assert answers == {("REVIEW", "pass_candidate_held")} and copies == {"재검"}


def test_without_a_kept_evaluation_at_the_threshold_it_is_made_first(product):
    """Nothing kept, and a record of an earlier version that does not say how many photos were located."""
    doors = product("detection", WEAK)
    doors.raised()
    doors.confirmed(150)
    override = Path(doors.project["models_dir"]) / MODEL / "detection_evaluation_override.json"
    for left in ((), ("confidenceThreshold", "inclusiveCutoff", "countsComplete", "perClass")):
        with store.transaction(doors.project) as state:
            kept = state[model_binding.KEY].pop("thresholdEvaluation", {})
            if left:
                state[model_binding.KEY]["thresholdEvaluation"] = {name: kept[name] for name in left}
        override.unlink(missing_ok=True)
        assert doors.upload() == {("REVIEW", "pass_candidate_held")}
        assert store.metadata(doors.project)[0][model_binding.KEY]["thresholdEvaluation"]["photosWithMatchedDefect"] == 16


@pytest.mark.usefixtures("opened_release")
def test_without_an_evaluation_that_can_be_made_nothing_passes(product):
    """No new reason: nothing measured is held by the same one, and the pages of the project open."""
    doors = product("detection", GOOD)
    doors.raised()
    doors.confirmed()
    run = doors.watch()
    until(lambda: settings_of(doors, run).get("policy"), 30)
    assert settings_of(doors, run)["policy"]["fieldConfig"]["baseReason"] == "miss_bound_exceeded"
    with store.transaction(doors.project) as state:
        state[model_binding.KEY].pop("thresholdEvaluation", None)
    (Path(doors.project["models_dir"]) / MODEL / "detection_evaluation_override.json").unlink(missing_ok=True)
    for photo in (store.v2_dir(doors.project) / "eval").iterdir():
        photo.unlink()
    assert doors.gate()["reason"] == "insufficient_localization"
    assert all(doors.api.get(page).status_code == 200 for page in (doors.base, "/api/v2/projects", doors.base + "/models"))
    # The live inspection was started while the evaluation was there.
    answers, copies = doors.arrives(run)
    assert answers == {("REVIEW", "pass_candidate_held")} and copies == {"재검"}
    assert doors.upload() == {("REVIEW", "pass_candidate_held")}
    assert doors.line()[0] == "재검" and doors.single()[0] == "REVIEW"


def test_an_area_counts_by_how_sure_the_model_is_of_it():
    count = dict(found=2, missed=1, false=0)
    said = dict(perClass=dict(scratch=count), score=.95,
                foundRegions=[dict(cls="scratch", confidence=.95), dict(cls="scratch", confidence=.7)])
    silent = dict(perClass=dict(scratch=count), score=.8)   # a row that does not name its areas goes by its own score
    at = lambda row, threshold: localization_gate.located_at([row], threshold)[0]["perClass"]["scratch"]
    assert at(said, None) == at(said, .7) == at(silent, .8) == count
    assert at(said, .9) == dict(found=1, missed=2, false=0) and at(silent, .9) == dict(found=0, missed=3, false=0)


def test_spatial_key_before_dense_flag_still_checks_the_model():
    original = dict(key=json.dumps([MODEL, RAISED, None, "spatial-v2"]), baseReason="miss_bound_exceeded")
    assert localization_gate.with_refusal(dict(task="detection"), original)["baseReason"] == localization_gate.WEAK


def test_home_asks_for_the_model_at_the_threshold_in_force(product):
    from backend.api.v2.home_summary import model_action

    doors = product("detection", WEAK)
    doors.raised()
    state = store.read_state(doors.project)
    assert model_action(doors.project, state, MODEL, MODEL, MODEL) == "retrain_model"


def test_other_files_do_not_speak_for_either_split(product):
    doors = product("detection", WEAK)
    doors.raised()
    assert localization_gate.recorded_refusal(doors.project, MODEL, dict(review_threshold=RAISED))
    root = Path(doors.project["models_dir"]) / MODEL
    (root / "detector.onnx").write_bytes(b"other")
    assert model_binding.other_files(doors.project, MODEL)
    assert localization_gate.recorded_refusal(doors.project, MODEL, dict(review_threshold=RAISED)) is None
    assert doors.gate()["reason"] == localization_gate.MISSING
    assert designation.stored_pass_facts(doors.project, store.metadata(doors.project)[0], MODEL) is None
    item = doors.listed()
    assert item["modelUse"]["name"] == "평가 미측정"
    assert item["inspectionRefusal"] is None
    home, = doors.api.get("/api/v2/home").raise_for_status().json()["items"]
    assert home["nextAction"] == "review_model"


def test_beside_evaluation_keeps_test_and_validation(product):
    from backend.api.v2 import evaluation_jobs
    from backend.engine import model_files
    from backend.engine.getitune_detection import Detector

    doors = product("detection", GOOD, beside=True)
    project = doors.project
    assert not (Path(project["models_dir"]) / MODEL / "detection_evaluation.json").exists()
    saved = evaluation_jobs.kept(project, MODEL, .5)
    assert saved["split"] == "test" and saved["photosWithMatchedDefect"] == 40
    assert saved["validation"]["photosWithMatchedDefect"] == 1
    with model_files.using(model_binding.load(project, MODEL)):
        assert Detector(project, MODEL).saved_evaluation() == saved
        assert localization_gate.stored_counts(project, MODEL, {}) == saved
    assert doors.gate()["reason"] == "miss_bound_exceeded"


def test_damaged_independent_scores_are_not_a_weak_model(product):
    doors = product("detection", GOOD)
    path = Path(doors.project["models_dir"]) / MODEL / "detection_evaluation.json"
    saved = json.loads(path.read_text())
    assert saved["split"] == "test" and saved["validation"]["split"] == "val"
    config = doors.gate()["fieldConfig"]
    saved["testScores"][0] = "damaged"
    path.write_text(json.dumps(saved))
    assert localization_gate.with_refusal(doors.project, config)["baseReason"] == localization_gate.MISSING
    assert localization_gate.recorded_refusal(doors.project, MODEL)["reason"] == "evaluation_unreadable"
    assert designation.stored_pass_facts(doors.project, store.metadata(doors.project)[0], MODEL) is None
    item = doors.listed()
    assert item["inspectionRefusal"]["reason"] == "evaluation_unreadable"
    home, = doors.api.get("/api/v2/home").raise_for_status().json()["items"]
    assert home["nextAction"] == "review_model"
