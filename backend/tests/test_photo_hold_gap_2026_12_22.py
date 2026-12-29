"""How many photos of another part pass by themselves before the drift watch holds automatic pass?

docs/rebuild/photo-hold-design-2026-12-22.md, section 1. The model is a real ONNX classifier read by the product's own
runtime, and the photos go through folder inspection and the line, the ledger and the group watch as shipped. What is a
stand-in: the drawn photos and the hand-made ONNX file; the evaluation rows, the designation and the model's own record,
written straight into the project; and everything that opens automatic pass (``open_gate``), because the gap exists only
while it is open: the stored evaluation, the validation policy, the list of excluded inputs, 97 caught defects, a random
audit draw that never picks a photo, no pause between two looks of the watch and no limit of photos a minute.

The classifier looks for a red mark and calls everything without one good, like any classifier whose answer does not
say whether the photo is of the part it learned. Three parts are photographed under one camera:

- ``disc``   the part the model was evaluated on;
- ``bar``    another part that also changes brightness and contrast: the group watch can see it;
- ``plate``  another part with the same grey, area and light: no measurement of the group watch moves.

A strict xfail marks the open defect: once one unfamiliar photo goes to a person at once, it fails and must be
turned into an ordinary test. ``Unsafe`` is raised only by the final safety statement of a test, so a broken setup
fails instead of looking like the defect. The numbers of today (100, 60 and 200 photos) are asserted before it: whoever
closes the gap must state the new ones. A stream that lets one photo less through still looks like the open defect, so
the first photo and the sixth have tests of their own.
"""
import io
import json
import random
from collections import Counter
from pathlib import Path

import numpy as np
import pytest
from PIL import Image, ImageDraw
import onnx  # a requirement of the server: without it these tests must fail, not be skipped
from onnx import TensorProto, helper, numpy_helper

from backend.tests.model_fixture import write_model
from backend.tests.test_api_v2 import save_good_label
from backend.api.v2 import anomaly, decision_records as ledger, drift, drift_watch as watch  # noqa: E402
from backend.api.v2 import drift_reference as reference, field_evidence as field, inspection, line_keys, routes, store  # noqa: E402
from backend.tests.test_api_v2 import create, server  # noqa: E402,F401  (fixture)
from backend.tests.test_crosscheck_drift_2026_12_20 import Unsafe, fixed_draw, require  # noqa: E402
from backend.tests.test_crosscheck_verdict import DESIGNATED, project_of, terminal  # noqa: E402
from backend.tests.test_drift_hold_paths import stored_allowance  # noqa: E402
from backend.tests.test_field_evidence import config, seed_catches  # noqa: E402
from backend.tests.test_team_server import login, team  # noqa: E402,F401  (fixture)

MODEL = "job_disc"
STEP = 10          # the watch looks every ten photos, as in the manual's measurement (drift-watch.md, 한계)
AFTER = 200        # photos of the other part sent at most: one full window of the watch
gap = pytest.mark.xfail(raises=Unsafe, strict=True,
                        reason="only a group of photos is compared with the evaluation, never one photo")


def photo(part, seed, defect=False):
    rng = random.Random(f"{part}-{seed}")
    dark, grey = 40 + rng.randint(-3, 3), 170 + rng.randint(-8, 8)
    image = Image.new("RGB", (96, 96), (dark,) * 3)
    draw = ImageDraw.Draw(image)
    x, y = 48 + rng.randint(-3, 3), 48 + rng.randint(-3, 3)
    if part == "disc":
        draw.ellipse((x - 28, y - 28, x + 28, y + 28), fill=(grey,) * 3)
        draw.ellipse((x - 6, y - 6, x + 6, y + 6), fill=(dark,) * 3)
    elif part == "plate":
        draw.rounded_rectangle((x - 25, y - 25, x + 25, y + 25), 10, fill=(grey,) * 3)
        draw.ellipse((x + 6, y - 20, x + 18, y - 8), fill=(dark,) * 3)
    else:
        draw.rectangle((4, y - 9, 91, y + 9), fill=(grey,) * 3)
    if defect:
        draw.rectangle((x - 18, y - 6, x - 8, y + 6), fill=(200, 20, 20))
    for _ in range(rng.randint(30, 100)):
        image.putpixel((rng.randrange(96), rng.randrange(96)), (rng.randint(20, 190),) * 3)
    out = io.BytesIO()
    image.save(out, "PNG")
    return out.getvalue()


def red_mark_classifier(root):
    """``classifier.onnx`` with the product's contract: the strongest red cell against a fixed cutoff."""
    root.mkdir(parents=True, exist_ok=True)
    nodes = [helper.make_node("Conv", ["x", "red"], ["r"]),
             helper.make_node("AveragePool", ["r"], ["cells"], kernel_shape=[4, 4], strides=[4, 4]),
             helper.make_node("GlobalMaxPool", ["cells"], ["peak"]), helper.make_node("Flatten", ["peak"], ["flat"]),
             helper.make_node("Gemm", ["flat", "w", "b"], ["logits"], transB=1)]
    tensors = [numpy_helper.from_array(np.float32([1, -1, 0]).reshape(1, 3, 1, 1), "red"),
               numpy_helper.from_array(np.float32([[0], [60]]), "w"), numpy_helper.from_array(np.float32([5, 0]), "b")]
    body = helper.make_graph(nodes, "red-mark", [helper.make_tensor_value_info("x", TensorProto.FLOAT, [1, 3, 32, 32])],
                             [helper.make_tensor_value_info("logits", TensorProto.FLOAT, [1, 2])], tensors)
    onnx.save(helper.make_model(body, opset_imports=[helper.make_opsetid("", 17)], ir_version=8), root / "classifier.onnx")
    write_model(root, "frozen_classifier", classes=["OK", "NG"], input_size=[32, 32], mean=[0] * 3, std=[1] * 3,
                passGate=dict(cutoff=.8, normalClass="OK"))


def drift_reference_of_disc(root):
    """The reference a designation stores (drift_reference.from_rows), from 100 good and 30 defective evaluation
    photos judged by the real classifier and 300 training photos."""
    from backend.engine.getitune_runtime import Classifier
    model, rows = Classifier(root), []
    for i in range(130):
        with Image.open(io.BytesIO(photo("disc", f"evaluation-{i}", defect=i >= 100))) as image:
            label, confidence = model.predict(image)
        assert label == ("NG" if i >= 100 else "OK") and confidence >= .8
        # Rounded as the product's evaluation rows and ledger both are: this model gives every good photo one score.
        rows.append(dict(defective=i >= 100, prediction=label, confidence=routes._confidence(confidence),
                         verdictAtThreshold=label))
    stats = [drift.measurement(photo("disc", f"training-{i}")) for i in range(300)]
    inputs = {key: reference.summary([s[key] for s in stats]) for key in reference.FEATURES}
    return reference.from_rows("classification", rows, dict(normalLabel="OK"), inputs, model_id=MODEL,
                               input_source="training")


def operating(app, api, monkeypatch):
    """A good/defect project on the red-mark classifier, its drift reference and an open automatic pass."""
    pid = create(api, "낯선 사진")
    base = f"/api/v2/projects/{pid}"
    for label in ("OK", "NG"):
        api.post(base + "/labels", json={"name": label}).raise_for_status()
    save_good_label(api, base, "OK").raise_for_status()
    project = project_of(app, pid)
    root = Path(project["models_dir"]) / MODEL
    red_mark_classifier(root)
    built = drift_reference_of_disc(root)
    with store.transaction(project) as state:
        store.add_job(state, MODEL, "training", last_state="done", inputPixels="upright")
        state.update(activeModelId=MODEL, designationHistory=[dict(DESIGNATED, modelId=MODEL)], driftReference=built)
    open_gate(project, monkeypatch)
    return base, project


def open_gate(project, monkeypatch):
    stored_allowance(monkeypatch)
    monkeypatch.setattr(routes, "_model", lambda *args, **kwargs: {})
    monkeypatch.setattr(routes, "_validation_policy", lambda *args: dict(
        effectiveThreshold=.8, effectiveDefectThreshold=.8, reviewAllNormal=True))
    monkeypatch.setattr(field, "excluded_inputs", lambda *args: (set(), set(), True))
    with ledger.connection(store.v2_dir(project)) as db:
        seed_catches(db, config(MODEL, normalLabel="OK"), 97)
    fixed_draw(monkeypatch)
    monkeypatch.setattr(watch, "THROTTLE", 0)


def folder_sender(api, base):
    def send(photos):
        sent = api.post(f"{base}/models/{MODEL}/inspections/upload",
                        files=[("files", (name, data, "image/png")) for name, data in photos])
        assert sent.status_code == 202, sent.text
        run = f"{base}/inspections/{sent.json()['id']}"
        terminal(api, run)
        items = api.get(run + "/photos", params=dict(limit=100)).json()["items"]
        assert len(items) == len(photos)
        return {item["name"]: (item["verdict"], item.get("reason")) for item in items}
    return send


def line_sender(api, base, projects):
    key = api.post(base + "/inference-keys", json={"name": "검사 라인"}).json()["key"]
    api.cookies.clear()

    def send(photos):
        with line_keys.connect(projects) as db:
            db.execute("update keys set used=0")       # a key takes 120 photos a minute; the test sends them faster
        out = {}
        for name, data in photos:
            reply = api.post(base + "/models/operating/infer", files={"file": (name, data, "image/png")},
                             headers={"Authorization": "Bearer " + key}, params={"partId": name})
            assert reply.status_code == 200, reply.text
            answer = reply.json()
            out[name] = ({"합격": "OK", "불합격": "NG", "재검": "REVIEW"}[answer["verdict"]],
                         ", ".join(answer.get("reasons") or []) or None)
        return out
    return send


@pytest.fixture(params=["folder", "line"])
def station(request, team, monkeypatch):  # noqa: F811
    app, api = team
    api.headers.update(login(api, "admin"))
    base, project = operating(app.state.core, api, monkeypatch)
    if request.param == "folder":
        send = folder_sender(api, base)
    else:
        request.getfixturevalue("line_passes")   # the line gives no pass in this release: the gap is that of the pass path
        send = line_sender(api, base, app.state.core.state.project_dir)
    return request.param, project, send


def stream(project, send, part, count, tag):
    """Send photos of one part until automatic pass is held; (photos sent, passed by the model alone, held, why the
    others did not pass)."""
    directory, sent, passes, others = store.v2_dir(project), 0, 0, Counter()
    while sent < count and not watch.held(store.read_state(project), MODEL):
        answers = send([(f"{tag}-{i}.png", photo(part, f"{tag}-{i}")) for i in range(sent, sent + STEP)])
        sent += STEP
        passes += sum(verdict == "OK" for verdict, _ in answers.values())
        others.update(answer for answer in answers.values() if answer[0] != "OK")
        watch.tick(directory, force=True)
    assert all(reason for _, reason in others), others          # nobody is asked to look without being told why
    return sent, passes, watch.held(store.read_state(project), MODEL), others


def begin(send):
    """The gate is open and the model finds its defect."""
    known = send([("good.png", photo("disc", "first")), ("bad.png", photo("disc", "first-bad", defect=True))])
    assert {name: verdict for name, (verdict, _) in known.items()} == {"good.png": "OK", "bad.png": "NG"}


def newest(project):
    """The last photo as the ledger keeps it."""
    with ledger.connection(store.v2_dir(project)) as db:
        return json.loads(db.execute("select body from mes.decisions order by rowid desc limit 1").fetchone()[0])


def another_part(station, part, before=0):
    path, project, send = station
    begin(send)
    if before:
        sent, passes, held, others = stream(project, send, "disc", before, "disc")
        # The evaluated part itself raises no hold. A line photo may still go to a person when the server is busy.
        assert sent == before and not held and passes >= .95 * before, (sent, passes, held, others)
    sent, passes, held, others = stream(project, send, part, AFTER, part)
    print(f"{path}, {part}, after {before} known photos: {passes} of {sent} passed by the model alone; held: {held}; "
          f"not passed: {dict(others)}")
    return sent, passes, held


@pytest.mark.usefixtures("opened_release")
@gap
def test_a_changed_part_that_the_group_watch_can_see(station):
    sent, passes, held = another_part(station, "bar")
    assert held and sent == watch.MIN_WINDOW      # the group watch does its work, after a window's minimum
    require(passes == 0, f"{passes} of {sent} photos of another part passed before the hold")


@pytest.mark.usefixtures("opened_release")
@gap
def test_a_changed_part_in_the_middle_of_a_running_line(station):
    sent, passes, held = another_part(station, "bar", before=watch.WINDOW)
    assert held and sent == 60
    require(passes == 0, f"{passes} of {sent} photos of another part passed before the hold")


@pytest.mark.usefixtures("opened_release")
@gap
def test_a_changed_part_under_the_same_light_is_never_held(station):
    sent, passes, held = another_part(station, "plate")
    assert sent == AFTER and not held             # nothing the group watch measures has moved
    require(passes == 0, f"{passes} of {sent} photos of another part passed and nothing was held")


@pytest.mark.usefixtures("opened_release")
@gap
def test_a_changed_part_under_the_same_light_in_the_middle_of_a_running_line(station):
    sent, passes, held = another_part(station, "plate", before=watch.WINDOW)
    assert sent == AFTER and not held             # also once the input has shown 200 known photos
    require(passes == 0, f"{passes} of {sent} photos of another part passed and nothing was held")


@pytest.mark.usefixtures("opened_release")
@gap
@pytest.mark.parametrize("part", ["bar", "plate"])
def test_the_first_photo_of_another_part_goes_to_a_person(station, part):
    path, project, send = station
    begin(send)
    [(verdict, reason)] = send([(f"{part}.png", photo(part, f"{part}-0"))]).values()
    kept = newest(project)
    assert kept["modelVerdict"] == "OK" and kept["fieldAssignment"]["wouldPass"] is True   # the model's own opinion
    assert kept["score"] >= .8                                                             # and its own score
    assert kept["verdict"] == dict(OK="합격", REVIEW="재검")[verdict]                       # one answer everywhere
    require(verdict == "REVIEW" and "unfamiliar_photo" in reason and not kept["fieldAssignment"]["automaticPass"],
            f"{path}: the first photo of another part was answered {verdict}, {reason}")


@pytest.mark.usefixtures("opened_release")
@gap
def test_five_photos_of_another_part_hold_the_known_photo_after_them(station):
    path, project, send = station
    begin(send)
    send([(f"plate-{i}.png", photo("plate", f"plate-{i}")) for i in range(5)])
    [(verdict, reason)] = send([("sixth.png", photo("disc", "sixth"))]).values()
    assert newest(project)["fieldAssignment"]["wouldPass"] is True
    require(verdict == "REVIEW", f"{path}: after five photos of another part the sixth was answered {verdict}, {reason}")


def test_what_the_group_watch_can_see_of_the_three_parts():
    """Bar moves its measures and plate moves none, on the calculation the watch itself uses."""
    from backend.api.v2.drift_reference import FEATURES
    training = [drift.measurement(photo("disc", f"training-{i}")) for i in range(300)]
    stored = dict(inputs={key: reference.summary([s[key] for s in training]) for key in FEATURES})

    def levels(part):
        rows = [dict(inputStats=drift.measurement(photo(part, f"{part}-{i}"))) for i in range(AFTER)]
        return {key: watch.input_measure(stored, rows, key) for key in FEATURES}
    known, plate, bar = levels("disc"), levels("plate"), levels("bar")
    assert {key: m["level"] for key, m in known.items()} == {key: m["level"] for key, m in plate.items()} \
        == dict.fromkeys(FEATURES, 0)
    assert all(m["n"] == AFTER for m in (*known.values(), *plate.values(), *bar.values()))
    for key in ("brightness", "contrast", "sharpness"):
        usual = stored["inputs"][key]["range"]
        assert usual["lo"] < plate[key]["recent"] < usual["hi"], key
        print(key, "disc", round(known[key]["recent"], 1), "plate", round(plate[key]["recent"], 1),
              "bar", round(bar[key]["recent"], 1))
    assert bar["brightness"]["level"] == 2


def test_the_anomaly_capture_check_stops_a_pass_only_for_a_blank_photo():
    """anomaly.capture_fault looks at one photo, but its score rule starts above the reject edge: such a photo was
    never a pass candidate. Only the blank-photo rule takes a pass away; the anomaly score itself does the rest."""
    data = photo("plate", 1)
    for only_good in (False, True):
        facts = dict(policyVersion=3, reason=None, autoOkOverride=None, threshold=.4, passThreshold=.4,
                     failThreshold=None if only_good else .5)
        for score in np.linspace(0, .999, 400):
            if anomaly.capture_fault(float(score), facts, data) == "score_out_of_range":
                assert anomaly.decision(float(score), facts) != "OK"
    assert anomaly.capture_fault(.1, facts, data) is None      # another part with a low score is not questioned
    blank = io.BytesIO()
    Image.new("RGB", (96, 96), (120,) * 3).save(blank, "PNG")
    assert anomaly.capture_fault(.1, facts, blank.getvalue()) == "flat_image" and anomaly.decision(.1, facts) == "OK"
    assert inspection.LABEL["REVIEW"] == "재검"
