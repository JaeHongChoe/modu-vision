"""An evaluation made before photos were read upright everywhere may not open an automatic pass (RC-5).

A finished whole-photo model whose stored evaluation meets the criterion is the starting point of every case, so a
photo it calls good really is passed without a person. The cases differ only in what the evaluation photos are.
"""
import hashlib
import io
import json
from pathlib import Path

from PIL import Image
import pytest

from backend.api.v2 import (classification_assessment, designation, evaluation_orientation as orientation,
                            model_binding, model_manifests, pass_stops, routes, store, training_options)
from backend.engine import class_activation as cam
from backend.tests.test_api_v2 import create, server  # noqa: F401
from backend.tests.test_crosscheck_explain_2026_12_20 import JOB, project_of, saved_result
from backend.tests.test_crosscheck_verdict import decide, model_pass, passed, stand_in, terminal, upload
from backend.tests.test_team_server import login, team  # noqa: F401
from backend.tests.test_v2_evaluation_charts import MODEL, charts, seeded  # noqa: F401

DESIGNATED = dict(at="2026-01-01T00:00:00+00:00", by="admin", reason="확인", action="designate")
TEST = [("NG", "NG", .97)] * 31 + [("OK", "OK", .98)] * 3
VALIDATION = [("NG", "NG", .96)] * 4 + [("OK", "OK", .97)] * 3


def photo_bytes(index, orientation=None, kind="JPEG"):
    image, exif = Image.new("RGB", (24, 12), (index, 255 - index, 40)), Image.Exif()
    if orientation:
        exif[274] = orientation
    stream = io.BytesIO()
    image.save(stream, kind, exif=exif)
    return stream.getvalue()


def staged_as_before(project, digest):
    """What an earlier version staged for a whole photo was the original itself, with its orientation tag."""
    source = model_manifests.directory(project, digest) / "photos"
    for photo in model_manifests.read(project, digest)["state"]["photos"].values():
        path = source / store.photo_folder(photo) / photo["file"]
        path.unlink()
        path.hardlink_to(model_manifests.object_path(project, photo["sha256"]))


def recorded_as_before(project, digest):
    """An earlier version did not record which pixels an input holds, so its record has another digest."""
    manifest = model_manifests.read(project, digest)
    del manifest[model_manifests.PIXELS]
    data = model_manifests.encoded(manifest)
    earlier = model_manifests.digest_bytes(data)
    folder = model_manifests.directory(project, digest)
    (folder / "manifest.json").write_bytes(data)
    folder.rename(model_manifests.directory(project, earlier))
    return earlier


def model_from_before(project, *, turned=(), region=None, copies=False):
    """A trained classifier exactly as an earlier version left it: figures, scores and frozen photos, no record.

    ``copies``: its input was staged by this version, with an upright copy of every turned photo."""
    photos, rows, scores = {}, [], []
    for index, (split, (truth, prediction, confidence)) in enumerate(
            [("test", row) for row in TEST] + [("val", row) for row in VALIDATION]):
        pid = f"p_{index:032x}"
        data = photo_bytes(index, 6 if (split, index) in turned else 1 if index % 2 else None)
        photo = dict(file=f"photo-{index}.jpg", name=f"photo-{index}.jpg", label=truth, split=split,
                     sha256=hashlib.sha256(data).hexdigest())
        path = store.photo_path(project, photo)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        photos[pid] = photo
        if split == "test":
            rows.append(dict(photoId=pid, name=photo["file"], truth=truth, prediction=prediction, confidence=confidence))
        else:
            scores.append([truth, prediction, confidence])
    state = dict(photos=photos, labels=["NG", "OK"], normal_label="OK")
    if region:
        state["inspectionRegion"] = region
    digest = model_manifests.freeze(project, state, {})
    if not region and not copies:  # Masked copies were upright before, too.
        staged_as_before(project, digest)
    if not copies:
        digest = recorded_as_before(project, digest)
    root = Path(project["models_dir"]) / MODEL
    root.mkdir(parents=True)
    (root / "classifier.onnx").touch()
    (root / "model_meta.json").write_text(json.dumps(dict(classes=["NG", "OK"], passGate=dict(normalClass="OK", cutoff=.6))))
    (root / "validation_scores.json").write_text(json.dumps(scores))
    (root / "getitune-input.json").write_text(json.dumps(dict(rows=[])))
    bad = sum(truth == "NG" for truth, _, _ in TEST)
    with store.transaction(project) as live:
        live.pop(model_binding.NOTED_ONCE)  # no start of this version has seen the data yet
        live.update(normal_label="OK", labels=["NG", "OK"], activeModelId=MODEL,
                    designationHistory=[dict(DESIGNATED, modelId=MODEL)])
        live["photos"].update({pid: dict(photo, reviewed=True, revision=1, name=photo["file"], width=24, height=12,
                                         added_at="2026-12-01T00:00:00+00:00")
                               for pid, photo in photos.items()})
        store.add_job(live, MODEL, "training", last_state="done", manifestDigest=digest,
                      splitCounts=dict(train=0, val=len(VALIDATION), test=len(TEST)),
                      frozenSource=str(model_manifests.directory(project, digest) / "photos"),
                      photos={f"{p['label']}/{p['file']}": pid for pid, p in photos.items()},
                      evaluation=dict(split="test", total=len(TEST), correct=len(TEST), usedForSelection=False, mistakes=[],
                                      evaluatedAt="2026-12-01T00:00:00", predictionRows=rows,
                                      confusion=dict(labels=["NG", "OK"], cells=[[bad, 0], [0, len(TEST) - bad]])))
    return photos


def started(project):
    """What a server start and every opening of the project do, and the check of the photos that follows them."""
    designation.reconcile_pass_policy(project)
    assert orientation.idle(60)
    return store.job_entry(project, MODEL)


def rule(project):
    state = store.read_state(project)
    return designation.pass_criterion(state, MODEL, designation.stored_pass_facts(project, state, MODEL))["rule"]


@pytest.fixture
def prepared(seeded):  # noqa: F811
    _, api, find = seeded
    pid = create(api, "이전 평가")
    return api, find(pid), "/api/v2/projects/" + pid


TURNED_TEST = {("test", 0), ("test", 7)}
TURNED_VALIDATION = {("val", len(TEST) + 1)}


def frozen(project, pid):
    entry = store.job_entry(project, MODEL)
    return Path(entry["frozenSource"]) / next(name for name, key in entry["photos"].items() if key == pid)


def lose(project, photos, pid):
    path = frozen(project, pid)
    path.unlink()
    model_manifests.object_path(project, photos[pid]["sha256"]).unlink()


def damage(project, photos, pid):
    path = frozen(project, pid)
    path.unlink()
    path.write_bytes(b"\xff\xd8\xff\xe0 cut short")


# ---------------------------------------------------------------- what the headers say

@pytest.mark.parametrize("kind", ["JPEG", "PNG", "TIFF", "WEBP"])
@pytest.mark.parametrize("value,expected", [(None, False), (1, False), (3, True), (6, True), (8, True), (2, True)])
def test_the_header_says_whether_a_photo_is_turned(tmp_path, kind, value, expected):
    path = tmp_path / "photo"
    path.write_bytes(photo_bytes(5, value, kind))
    assert orientation.turned(path) is expected


def test_a_png_without_orientation_information_is_not_decoded(tmp_path, monkeypatch):
    path = tmp_path / "photo.png"
    path.write_bytes(photo_bytes(5, None, "PNG"))
    monkeypatch.setattr(Image, "open", lambda *a, **k: pytest.fail("decoded"))
    assert orientation.turned(path) is False


def test_an_orientation_in_png_text_is_found(tmp_path):
    from PIL.PngImagePlugin import PngInfo

    info = PngInfo()
    info.add_itxt("XML:com.adobe.xmp", '<x:xmpmeta xmlns:x="adobe:ns:meta/"><rdf:Description tiff:Orientation="6"/></x:xmpmeta>')
    Image.new("RGB", (8, 4)).save(tmp_path / "a.png", pnginfo=info)
    assert orientation.turned(tmp_path / "a.png") is True


# ---------------------------------------------------------------- what is recorded for a model from before

CASES = {
    "normal": ({}, None, dict(status="unaffected", photos=0, unread=0)),
    "test": (TURNED_TEST, None, dict(status="affected", photos=2, unread=0)),
    "validation": (TURNED_VALIDATION, None, dict(status="affected", photos=1, unread=0)),
    "both": (TURNED_TEST | TURNED_VALIDATION, None, dict(status="affected", photos=3, unread=0)),
    "gone": ({}, lose, dict(status="unknown", photos=0, unread=1)),
    "damaged": ({}, damage, dict(status="unknown", photos=0, unread=1)),
    "gone_and_turned": (TURNED_TEST, lose, dict(status="affected", photos=2, unread=1)),
}


@pytest.mark.parametrize("case", CASES)
def test_a_model_from_before_is_examined_once_and_only_an_unaffected_one_may_pass(prepared, monkeypatch, case):
    api, project, base = prepared
    turned, harm, expected = CASES[case]
    photos = model_from_before(project, turned=turned)
    if harm:
        harm(project, photos, f"p_{3:032x}")
    stored = store.job_entry(project, MODEL)["evaluation"]
    # Before anything was examined the evaluation is no evidence, and no request goes and looks at photos.
    assert rule(project) == "held"

    read = []
    headers = orientation.turned
    monkeypatch.setattr(orientation, "turned", lambda data: read.append(data) or headers(data))
    entry = started(project)
    kept = entry["evaluationOrientation"]
    assert {key: kept[key] for key in expected} == expected and kept["checkedAt"]
    assert len(read) == len(set(read)) == len(TEST) + len(VALIDATION) - (harm is not None)
    assert entry["evaluation"] == stored, "the stored evaluation is never rewritten"

    read.clear()
    allowed = expected["status"] == "unaffected"
    assert rule(project) == ("stored_evaluation" if allowed else "held")
    result = api.get(f"{base}/models/{MODEL}/results").json()
    notice = result.get("evaluationOrientation")
    assert notice == (None if allowed else dict(canReevaluate=True, **expected))
    assert result["correct"] == len(TEST) and result["total"] == len(TEST), "the figures stay visible"
    for path in ("/models", f"/models/{MODEL}/designation-preview", "/operations-status", ""):
        api.get(base + path).raise_for_status()
    charts(api, project["id"])
    assert not read, "a request read photo files"
    # The answer is kept. For one that could not be determined the next start looks again and reads nothing twice.
    again = started(project)
    assert not read
    assert again["evaluationOrientation"] == kept


def test_a_masked_copy_is_judged_by_what_the_evaluation_read(prepared):
    """Training with a masked region stores upright copies, so its evaluation was already right."""
    _, project, _ = prepared
    region = dict(include=[dict(kind="rect", points=[[0, 0], [.5, 1]])], outside="mask")
    photos = model_from_before(project, turned=TURNED_TEST, region=region)
    assert orientation.turned(model_manifests.object_path(project, photos[f"p_{0:032x}"]["sha256"]))
    assert started(project)["evaluationOrientation"]["status"] == "unaffected"
    # When only the original is left, the original is what can be read.
    frozen(project, f"p_{0:032x}").unlink()
    with store.edit_job(project, MODEL) as entry:
        del entry["evaluationOrientation"]
    assert started(project)["evaluationOrientation"] | dict(checkedAt=0) == dict(
        status="affected", photos=1, unread=0, evaluatedAt="2026-12-01T00:00:00", checkedAt=0,
        looked=dict(evaluation=["2026-12-01T00:00:00", "test", len(TEST)]))


def upright(project, photo):
    from PIL import ImageOps

    with Image.open(model_manifests.object_path(project, photo["sha256"])) as image:
        return ImageOps.exif_transpose(image).convert("RGB")


def tagged_again(project, photo):
    """The pixels of the original as they lie in its file, with its tag, saved anew: the picture is the same."""
    with Image.open(model_manifests.object_path(project, photo["sha256"])) as image:
        image.load()
        stream = io.BytesIO()
        image.save(stream, "PNG", exif=image.getexif())
    return stream.getvalue()


SAME, FOUND, UNPROVEN = dict(status="unaffected", photos=0, unread=0), dict(status="affected", photos=2, unread=0), \
    dict(status="affected", photos=1, unread=1)


@pytest.mark.parametrize("put,copies,expected", [
    # The staged file of a tagged photo as training left it: the photo itself before, its upright copy now.
    (None, False, FOUND), (None, True, SAME),
    # The same picture upright, written by somebody else. It proves something only where training made copies.
    ("upright", False, UNPROVEN), ("upright", True, SAME),
    # A file with another content is no proof on either side, whether it carries a tag or not.
    ("other", False, UNPROVEN), ("other", True, dict(status="unknown", photos=0, unread=1)),
    ("tagged", False, UNPROVEN), ("tagged", True, dict(status="unknown", photos=0, unread=1)),
])
def test_a_tagged_photo_is_compared_with_its_record_whether_or_not_a_copy_was_staged(prepared, put, copies, expected):
    _, project, _ = prepared
    photos = model_from_before(project, turned=TURNED_TEST, copies=copies)
    pid = f"p_{0:032x}"
    path, photo = frozen(project, pid), photos[pid]
    assert orientation.turned(model_manifests.object_path(project, photo["sha256"]))
    assert orientation.turned(path) is not copies
    if put:
        path.unlink()  # The name of the staged file only: the sealed original and the shared copy stay.
        if put == "upright":
            upright(project, photo).save(path, "PNG")
        elif put == "other":
            Image.new("RGB", (12, 24), "white").save(path, "PNG")
        else:
            path.write_bytes(tagged_again(project, photo))
            assert orientation.turned(path)
    record = started(project)["evaluationOrientation"]
    assert {key: record[key] for key in expected} == expected
    assert orientation.stands(project, MODEL) is (expected == SAME)


def test_an_upright_copy_proves_nothing_when_its_original_is_another_photo(prepared):
    _, project, _ = prepared
    photos = model_from_before(project, turned=TURNED_TEST, copies=True)
    original = model_manifests.object_path(project, photos[f"p_{0:032x}"]["sha256"])
    data = tagged_again(project, photos[f"p_{0:032x}"])
    original.unlink()
    original.write_bytes(data)  # The same picture, so only its content differs from the record.
    record = started(project)["evaluationOrientation"]
    assert (record["status"], record["photos"], record["unread"]) == ("unknown", 0, 1)


def test_an_evaluation_whose_photos_are_not_recorded_cannot_be_determined(prepared):
    _, project, _ = prepared
    model_from_before(project)
    with store.edit_job(project, MODEL) as entry:
        entry.pop("manifestDigest")
        entry["evaluation"]["predictionRows"][0]["photoId"] = None
    record = started(project)["evaluationOrientation"]
    # Without the frozen record nothing says which content an evaluation photo had, and one photo has no number
    # either. The validation scores have no list of their photos.
    assert (record["status"], record["photos"], record["unread"]) == ("unknown", 0, len(TEST) + len(VALIDATION))
    assert rule(project) == "held"


def test_other_tasks_are_never_held_by_this_rule(prepared):
    _, project, _ = prepared
    model_from_before(project, turned=TURNED_TEST)
    for task in ("detection", "segmentation", "anomaly", "text_reading", "image_enhancement"):
        assert orientation.stands(dict(project, task=task), MODEL)
        orientation.check_project(dict(project, task=task))
    assert "evaluationOrientation" not in store.job_entry(project, MODEL)


# ---------------------------------------------------------------- every reader that can open a pass

@pytest.fixture
def verified(monkeypatch):
    """Enough confirmed defects from the field, no missed one: with a sound evaluation such a model passes photos."""
    from backend.api.v2 import field_evidence

    counted = field_evidence.read
    monkeypatch.setattr(field_evidence, "read", lambda db, key: dict(counted(db, key), caught=500))


def no_samples(project):
    with store.transaction(project) as state:
        state.update(fieldAuditPercent=0, secondCheckPercent=0)


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("affected", [False, True])
def test_no_photo_is_passed_without_a_person_on_an_affected_evaluation(prepared, verified, monkeypatch, affected):
    api, project, base = prepared
    model_from_before(project, turned=TURNED_TEST if affected else ())
    # Isolate orientation from the independent hold on unmeasured upgrade files.
    from backend.tests.evaluation_record import with_measured_files
    with_measured_files(project, MODEL)
    no_samples(project)
    started(project)
    stand_in(monkeypatch, model_pass)
    run = upload(api, base, ["part.png"], model=MODEL)
    summary = terminal(api, run)
    assert passed(api, run) == (0 if affected else 1), summary
    if affected:
        # A person's pass still counts: only the automatic one is taken away.
        decide(api, run, summary, 1, "OK", 0).raise_for_status()
        assert passed(api, run) == 1


@pytest.mark.usefixtures("opened_release")
@pytest.mark.usefixtures("line_passes")
@pytest.mark.parametrize("affected", [False, True])
def test_no_line_photo_is_passed_without_a_person_on_an_affected_evaluation(team, verified, monkeypatch, affected):  # noqa: F811
    app, api = team
    api.headers.update(login(api, "admin"))
    pid = create(api, "이전 평가 라인")
    base, project = "/api/v2/projects/" + pid, project_of(app.state.core, pid)
    model_from_before(project, turned=TURNED_TEST if affected else ())
    # Isolate orientation from the independent hold on unmeasured upgrade files.
    from backend.tests.evaluation_record import with_measured_files
    with_measured_files(project, MODEL)
    no_samples(project)
    started(project)
    stand_in(monkeypatch, model_pass)
    key = api.post(base + "/inference-keys", json={"name": "검사 라인"}).json()["key"]
    api.cookies.clear()
    answer = api.post(base + "/models/operating/infer", headers={"Authorization": "Bearer " + key},
                      files={"file": ("other.png", photo_bytes(99, None, "PNG"), "image/png")})
    assert answer.status_code == 200, answer.text
    assert answer.json()["verdict"] == ("재검" if affected else "합격"), answer.json()


def test_a_run_in_progress_is_asked_again_when_it_is_settled(prepared, verified, monkeypatch):
    """The answer is read at the moment a photo is settled, not when its run started."""
    api, project, base = prepared
    model_from_before(project)
    no_samples(project)
    started(project)

    def answer(name):
        with store.edit_job(project, MODEL) as entry:
            entry["evaluationOrientation"]["status"] = "unknown"
        return model_pass(name)

    stand_in(monkeypatch, answer)
    run = upload(api, base, ["part.png"], model=MODEL)
    terminal(api, run)
    assert passed(api, run) == 0


@pytest.mark.parametrize("affected", [False, True])
def test_a_pass_given_before_the_photos_were_examined_is_held_wherever_it_leaves(prepared, affected):
    """Every exit asks ``pass_stops`` about a stored pass: the model's own, of an inspection and of the line."""
    _, project, _ = prepared
    model_from_before(project, turned=TURNED_TEST if affected else ())
    from backend.tests.evaluation_record import with_measured_files
    with_measured_files(project, MODEL)
    started(project)
    stops = pass_stops.Stops(project, store.read_state(project), None)
    given = {name: pass_stops.Pass(source, pass_stops.OWN, MODEL, record=dict(modelId=MODEL))
             for name, source in (("stored_evaluation", pass_stops.PHOTO), ("line", pass_stops.LINE))}
    asked = {c.name: c.ask(stops, given[c.name]) for c in pass_stops.CONDITIONS if c.name in given}
    assert asked == dict.fromkeys(given, "pass_candidate_held" if affected else None)


def test_every_policy_view_holds_and_the_figures_stay(prepared):
    from backend.engine.getitune_runtime import classifier

    api, project, _ = prepared
    model_from_before(project, turned=TURNED_TEST)
    seen = {}
    now = charts(api, project["id"])
    assert now["preview"] is None and now["previewUnavailable"] == "evaluation_not_upright"
    for name in ("unchecked", "affected"):
        state, entry = store.read_state(project), store.job_entry(project, MODEL)
        model = classifier(MODEL, Path(project["models_dir"]))
        field = routes._field_policy(project, MODEL, model, state)
        read = classification_assessment.read(project, state, MODEL, entry)
        for policy in (field, read.policy):
            assert policy["reason"] == "stored_evaluation_required" and policy["reviewAllNormal"], name
        assert read.facts("test")["defects"] == 31 and read.facts("test")["missed"] == 0
        seen[name] = read.facts("test")
        started(project)
    assert seen["unchecked"] == seen["affected"]


@pytest.mark.parametrize("affected", [False, True])
def test_a_comparison_does_not_repeat_affected_answers(prepared, monkeypatch, affected):
    _, project, _ = prepared
    model_from_before(project, turned=TURNED_TEST if affected else ())
    started(project)
    judged = []

    def predict(request, project, model, data, name, **kwargs):
        judged.append(name)
        return dict(prediction="OK", confidence=.99, verdict="REVIEW", heldModelGood=True)

    monkeypatch.setattr(routes, "_predict", predict)
    state = store.read_state(project)
    state["photos"] = {pid: photo for pid, photo in state["photos"].items() if photo["split"] == "test"}
    scores = training_options._score(None, project, [MODEL], "test", state)["models"][0]
    assert len(judged) == (len(TEST) if affected else 0)
    # Upright, this model calls every defect good. The comparison says so instead of the old zero.
    assert scores["wrong"] == (31 if affected else 0)


# ---------------------------------------------------------------- evaluating again

def test_evaluating_again_clears_the_sentence_and_does_not_open_a_pass_by_itself(prepared, monkeypatch):
    api, project, base = prepared
    model_from_before(project, turned=TURNED_TEST)
    before = started(project)
    url = f"{base}/models/{MODEL}"
    assert api.get(url + "/results").json()["evaluationOrientation"]["canReevaluate"]
    truth = {photo["name"]: photo["label"] for photo in store.read_state(project)["photos"].values()}
    broken = {"on": True}

    def predict(request, project, model, data, name, **kwargs):
        if broken["on"] and name in ("photo-1.jpg", "photo-2.jpg", "photo-3.jpg", "photo-4.jpg"):
            raise ValueError("unreadable")
        return dict(prediction=truth[name], confidence=.97, verdict="REVIEW", heldModelGood=truth[name] == "OK")

    monkeypatch.setattr(routes, "_predict", predict)
    first = api.post(url + "/evaluations", json={})
    first.raise_for_status()
    # An incomplete one does not measure the model either.
    assert first.json()["partial"] and first.json()["readUpright"]
    assert api.get(url + "/results").json()["evaluationOrientation"]["status"] == "affected"
    broken["on"] = False
    done = api.post(url + "/evaluations", json={})
    done.raise_for_status()
    assert done.json()["readUpright"] and not done.json()["partial"]
    assert api.get(url + "/results").json().get("evaluationOrientation") is None
    after = store.job_entry(project, MODEL)
    assert after["evaluation"] == before["evaluation"]
    assert after["evaluationOrientation"]["status"] == "affected", "what was found stays on record"
    # The existing rule: a re-evaluation is no stored evaluation, so automatic pass stays held.
    assert rule(project) == "held"


def test_a_new_evaluation_records_that_it_was_read_upright(prepared, monkeypatch):
    from backend.api import routes_evaluation
    from backend.engine.getitune_runtime import Classifier

    _, project, _ = prepared
    model_from_before(project, turned=TURNED_TEST)
    with store.edit_job(project, MODEL) as entry:
        rows = entry.pop("evaluation")["predictionRows"]
    source = Path(store.job_entry(project, MODEL)["frozenSource"])
    monkeypatch.setattr(routes_evaluation, "_matches_source_dataset", lambda *a: True)
    listed = [[str(frozen(project, row["photoId"])), row["truth"], "test"] for row in rows]
    (Path(project["models_dir"]) / MODEL / "getitune-input.json").write_text(json.dumps(dict(rows=listed)))
    sizes = set()
    monkeypatch.setattr(Classifier, "predict", lambda self, image: sizes.add(image.size) or ("NG", .97))
    evaluation = routes._evaluate(None, project, MODEL)
    assert source.is_dir() and evaluation["readUpright"] is True
    # Two photos lie on their side in the file.
    assert sizes == {(24, 12), (12, 24)}
    # The older validation scores are examined after it, in the background, so nothing waits for the next start.
    assert orientation.idle(60)
    entry = store.job_entry(project, MODEL)
    assert entry["evaluationOrientation"]["status"] == "unaffected" and orientation.stands(project, MODEL)


@pytest.mark.parametrize("recorded", [False, True])
def test_a_result_map_explains_the_pixels_its_evaluation_read(server, monkeypatch, recorded):  # noqa: F811
    """An evaluation from before says neither how it read the photo nor which model files answered: it gets no map."""
    project, model, path, answer, url = saved_result(*server, monkeypatch, "rotation")
    staged_as_before(project, store.job_entry(project, JOB)["manifestDigest"])
    with store.edit_job(project, JOB) as entry:
        if not recorded:
            del entry["evaluation"]["readUpright"], entry["evaluation"]["modelFiles"]
    with Image.open(path) as photo:
        expected = cam.overlay(cam.explain(model, photo, answer).grid, photo.size)
    reply = server[1].get(url + "/map.png")
    if recorded:
        assert reply.is_success and reply.content == expected
        return
    body = server[1].get(url).json()
    assert reply.status_code == 422 and body["reasonCode"] == "unrecorded" and "다시 평가" in body["reason"]
