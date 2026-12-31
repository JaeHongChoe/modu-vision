"""One good label against any number of kinds of defect: the pass line, and what a model without one is said to do.

The project of ``site`` has three labels: 6 good photos, 4 scratches and 40 cracks. ``test_the_line_*`` runs the fit of the
engine itself on made numbers in the place of the photo features (``MODU_ANOMALY_PYTHON``)."""
import csv
import io
import json
import os
from pathlib import Path
import subprocess

from fastapi.testclient import TestClient
import pytest

from backend import release_gate, webhook_transport
from backend.api.v2 import classification_gate, decision_reasons, field_evidence, model_manifests, pass_line, store, training_options
from backend.engine.getitune_runtime import Classifier
from backend.tests.test_api_v2 import save_good_label
from backend.tests.test_crosscheck_paths import until
from backend.tests.test_crosscheck_verdict import terminal
from backend.tests.test_earlier_good_name_by_a_photo_2026_12_26 import (  # noqa: F401
    CRACK, DOORS, GOOD, MODEL, SCRATCH, site,
)
from backend.tests.test_every_page_answers_as_the_doors_2026_12_26 import evaluated, forecast, model, report
from backend.tests.test_split_record_2026_12_22 import project_state
from backend.tests.test_team_server import ORIGIN

pytestmark = pytest.mark.usefixtures("opened_release")   # with --shipped-release the same cases say "never a pass"

ENGINE = Path(__file__).resolve().parents[1] / "engine"
FAST = dict(engine="frozen_classifier", recipe="frozen_resnet18", pretrained=True, targetReviewShare=.1)
# Every fine-tuned model names its engine, since the first version that trained one.
TUNED = dict(engine="getitune", recipe="efficientnet_b0")
LINE = dict(cutoff=.91, normalClass=GOOD, trainingDefectGroups=44, allowedTrainingMisses=0, trainingMissTarget=.05,
            cutoffMethod="above_every_training_defect")
EARLIER = dict(cutoff=None, normalClass=GOOD)               # what the versions before wrote for three labels
SHORT = dict(EARLIER, shortLabels=[SCRATCH])                # what a training of now writes for one photo of a kind
KINDS = {
    "a line": (dict(FAST, passGate=LINE), None),
    "trained before": (dict(FAST, passGate=EARLIER), "more_than_two_labels"),
    "one photo of a kind": (dict(FAST, passGate=SHORT), "no_training_pass_cutoff"),
    "fine-tuned": (dict(TUNED, pretrained=True, passGate=EARLIER), "model_without_pass_cutoff"),
    "from nothing": (dict(TUNED, pretrained=False, passGate=EARLIER), "trained_from_nothing"),
}
without_line = pytest.mark.parametrize("record, reason", [v for v in KINDS.values() if v[1]], ids=[k for k, v in KINDS.items() if v[1]])


@pytest.fixture
def place(site, monkeypatch):  # noqa: F811
    """Nothing is confirmed in the field yet, so automatic pass is held, as in the product today."""
    monkeypatch.setattr(training_options, "frozen_available", lambda: True)
    made = site(GOOD)
    made.opened = field_evidence.read
    monkeypatch.setattr(field_evidence, "read", made.count)
    written = made.train

    def train(**record):
        written(**record)
        with store.edit_job(made.project, MODEL) as entry:   # as every training of now notes it
            entry[model_manifests.PIXELS] = model_manifests.UPRIGHT
    made.train = train
    return made


def passes():
    """What the doors say of a photo that the model may pass by itself: a re-check while the release keeps that closed."""
    return "OK" if release_gate.automatic_pass() else "REVIEW"


def says(monkeypatch, label, confidence):
    monkeypatch.setattr(Classifier, "predict", lambda self, image: (label, confidence))


# ---------------------------------------------------------------- the line itself

DRIVER = """
import json, sys
sys.path.insert(0, sys.argv[1])
import numpy as np, torch
import frozen_classifier_fit as fit, pass_cutoff
numbers = json.load(open(sys.argv[2]))
class Stand(torch.nn.Module):
    def __init__(self, backbone):
        super().__init__()
    def forward(self, image):
        return image.mean((2, 3)).repeat(1, 4)[:, :8]
fit.Features = Stand
fit.extract = lambda encoder, paths, device: np.array([numbers[path] for path in paths], dtype=np.float32)
drawn, line = [], pass_cutoff.training_cutoff
def watched(scores, normal, groups, *targets):
    drawn.append(dict(scores=[float(s) for s in scores], normal=[bool(n) for n in normal]))
    return line(scores, normal, groups, *targets)
pass_cutoff.training_cutoff = watched
from pathlib import Path
fit.fit(Path(sys.argv[3]))
Path(sys.argv[3]).with_name("drawn.json").write_text(json.dumps(drawn))
"""


def fitted(folder, photos, good, *, groups=None):
    """``photos``: count by label. A kind of defect lies in its own direction from the good photos, and spreads over them."""
    import numpy as np
    folder.mkdir()
    draw, numbers, rows = np.random.default_rng(7), {}, []
    for direction, (label, count) in enumerate(photos.items()):
        for i in range(count):
            path = folder / f"{direction}-{i}.png"
            path.write_bytes(f"{direction}-{i}".encode())
            centre = np.zeros(8)
            if label != good:
                centre[direction] = 2.5
            numbers[str(path)] = (centre + draw.normal(0, .8, 8)).tolist()
            rows.append([str(path), label, "train"])
    recipe = dict(rows=rows, classes=sorted(photos), normal_classes=[good] if good else [], device="cpu", frozenBackbone="resnet18")
    if groups:
        recipe["groups"] = {str(folder / name): group for name, group in groups.items()} | {
            row[0]: row[0] for row in rows if Path(row[0]).name not in groups}
    for name, value in dict(numbers=numbers, recipe=recipe).items():
        (folder / f"{name}.json").write_text(json.dumps(value), encoding="utf-8")
    (folder / "driver.py").write_text(DRIVER, encoding="utf-8")
    subprocess.run([os.environ["MODU_ANOMALY_PYTHON"], "-I", str(folder / "driver.py"), str(ENGINE), str(folder / "numbers.json"),
                    str(folder / "recipe.json")], check=True, timeout=300, env=dict(os.environ, CUDA_VISIBLE_DEVICES=""))
    return (json.loads((folder / "model_meta.json").read_text(encoding="utf-8"))["passGate"],
            json.loads((folder / "drawn.json").read_text(encoding="utf-8")))


engine = pytest.mark.skipif(not os.getenv("MODU_ANOMALY_PYTHON"), reason="Requires the engine environment")


@engine
@pytest.mark.parametrize("photos", [
    {"b good": 60, "a": 30}, {"b good": 60, "a": 30, "c": 12}, {"b good": 60, "a": 30, "c": 12, "d": 9},
    {"b good": 60, "a": 40, "c": 3, "d": 2}], ids=["two labels", "three labels", "four labels", "a kind with two photos"])
def test_the_line_lies_above_every_training_defect_of_every_kind(tmp_path, photos):
    gate, drawn = fitted(tmp_path / "m", photos, "b good")
    defects = sum(photos.values()) - 60
    assert gate["cutoff"] is not None, "no line for this number of labels"
    assert (gate["cutoffMethod"], gate["trainingDefectGroups"], gate["allowedTrainingMisses"], gate["normalClass"]) == (
        "above_every_training_defect", defects, 0, "b good")
    seen, = drawn
    scores = [score for score, good in zip(seen["scores"], seen["normal"]) if not good]
    assert len(scores) == defects and max(scores) < gate["cutoff"] and gate["cutoff"] >= .6
    assert "shortLabels" not in gate


@engine
@pytest.mark.parametrize("photos, groups, short", [
    ({"b good": 60, "a": 30, "c": 1}, None, ["c"]),
    ({"b good": 60, "a": 30, "c": 2}, {"2-0.png": "part", "2-1.png": "part"}, ["c"]),
    ({"b good": 60, "a": 1, "c": 1}, None, ["a", "c"]),
], ids=["one photo of a kind", "two photos of one part", "two kinds with one photo"])
def test_a_kind_with_too_few_different_photos_leaves_no_line_and_is_named(tmp_path, photos, groups, short):
    gate, drawn = fitted(tmp_path / "m", photos, "b good", groups=groups)
    assert gate == dict(cutoff=None, normalClass="b good", shortLabels=short) and not drawn


@engine
def test_a_project_that_only_sorts_kinds_gets_no_line(tmp_path):
    gate, drawn = fitted(tmp_path / "m", {"a": 20, "b": 20, "c": 20}, None)
    assert gate == dict(cutoff=None, normalClass=None) and not drawn


# ---------------------------------------------------------------- what the model says of itself

def policy(record, labels=(GOOD, SCRATCH, CRACK), **changes):
    names = list(labels)
    state = project_state("classification", 3, 3, labels=names, photoLabels=names, normal_label=GOOD, explicit_roles=True)
    state.update(changes)
    good = {name for name in names if name == state["normal_label"]}
    return classification_gate.policy([], good, dict(record, classes=names), [], state, "job_a")


@pytest.mark.parametrize("record, reason", KINDS.values(), ids=KINDS)
def test_every_model_of_three_labels_has_its_own_reason_and_the_training_that_helps(monkeypatch, record, reason):
    monkeypatch.setattr(training_options, "frozen_available", lambda: True)
    facts = policy(record)
    if not reason:
        assert facts["effectiveThreshold"] == .91 and "noPassLine" not in facts and "passLine" not in facts
        assert facts["trainingCutoff"]["cutoffMethod"] == "above_every_training_defect"
        return
    assert (facts["reason"], facts["reviewAllNormal"], facts["noPassLine"]) == (reason, True, True)
    advice = facts["passLine"]["advice"]
    if reason == "no_training_pass_cutoff":
        assert f"‘{SCRATCH}’" in advice and "서로 다른 부품 사진을 추가" in advice and facts["remedy"] is None
        return
    assert "‘빠른 분류’를 선택해 다시 학습하십시오" in advice and facts["remedy"] == "fast_classifier"
    # Nothing here is learned in this version when the fast classifier is not on the server.
    monkeypatch.setattr(training_options, "frozen_available", lambda: False)
    without = policy(record)["passLine"]
    assert not without["retrain"] and "다시 학습하십시오" not in without["advice"]


@pytest.mark.parametrize("fast", [True, False])
def test_the_page_before_a_training_names_what_the_chosen_kind_costs_whatever_the_number_of_labels(monkeypatch, fast):
    monkeypatch.setattr(training_options, "frozen_available", lambda: fast)
    for names in ([GOOD, CRACK], [GOOD, CRACK, SCRATCH], [GOOD, CRACK, SCRATCH, "찍힘"]):
        state = project_state("classification", 20, 20, labels=names, normal_label=GOOD, explicit_roles=True)
        for i, row in enumerate(state["photos"].values()):
            row["label"] = names[i % len(names)]
        assert pass_line.before_training(state, pass_line.FROZEN) is None
        for kind in training_options.MODELS["classification"]:
            assert training_options.DISPLAY_NAMES[kind] in pass_line.before_training(state, kind)
        told = pass_line.before_default(state)
        if not fast:
            assert "설치되지 않아" in told["passLineNotice"]
            continue
        assert told["passLineNotice"] is None
        compared = {plan.model for plan in training_options.search_choices(dict(task="classification"), state)}
        for kind in training_options.MODELS["classification"]:
            assert (training_options.DISPLAY_NAMES[kind] in told["comparisonPassLineNotice"]) == (kind in compared)


# ---------------------------------------------------------------- every exit

def line(place, name):
    key = place.api.post(place.base + "/inference-keys", json=dict(name=name)).raise_for_status().json()["key"]
    client = TestClient(place.api.app, base_url=ORIGIN)   # no session, as the equipment
    answer = client.post(f"{place.base}/models/operating/infer", files=dict(file=("part.png", place.picture(), "image/png")),
                         headers=dict(Authorization="Bearer " + key))
    return answer.raise_for_status().json()


@pytest.mark.parametrize("record, reason", KINDS.values(), ids=KINDS)
def test_a_photo_called_good_is_a_recheck_at_every_exit_while_automatic_pass_is_held(place, monkeypatch, tmp_path, record, reason):
    out, second = tmp_path / "out", tmp_path / "second"
    out.mkdir()
    second.mkdir()
    monkeypatch.setenv("MODU_INSPECTION_ROOTS", os.pathsep.join(map(str, (place.inbox, second, out))))
    place.api.post("/api/v2/server/inspection-folders", json=dict(name="sorted", input=str(second), output=str(out))).raise_for_status()
    sent = []
    monkeypatch.setattr(webhook_transport, "destination", lambda url: (None, None))
    monkeypatch.setattr(webhook_transport, "post", lambda url, payload, headers: sent.append(json.loads(payload)) or 200)
    place.api.put(place.base + "/decision-webhook", json=dict(url="https://receiver.test/verdicts")).raise_for_status()
    place.train(**record)
    says(monkeypatch, GOOD, 1.)
    assert place.doors() == dict.fromkeys(DOORS, "REVIEW")
    exits = len(DOORS) - 1   # the check of a single photo keeps no record
    if release_gate.line():   # closed, there is no key and no answer to the line
        answer, exits = line(place, "설비"), exits + 1
        assert answer["verdict"] == "재검", answer
    run = place.runs[0]
    row, = place.api.get(run + "/photos").json()["items"]
    assert (row["verdict"], row["reasonCode"], row["passHoldReason"]) == ("REVIEW", "pass_candidate_held", reason)
    if reason:
        assert row["reasonMessage"] == decision_reasons.NEVER_OPENS[reason]
    table = list(csv.DictReader(io.StringIO(place.api.get(run + "/results.csv").content.decode("utf-8-sig"))))
    decisions = place.api.get(place.base + "/decisions?format=json").json()["items"]
    assert len(table) == 1 and len(decisions) >= exits
    assert "합격" not in table[0].values() and {item["verdict"] for item in decisions} == {"재검"}
    place.api.post(run + "/copy", json=dict(folder="sorted")).raise_for_status()
    assert {file.parent.name for file in out.rglob("*.png")} == {"재검"}
    made = place.api.post(run + "/reports").raise_for_status().json()["id"]
    view = f"{place.base}/report-jobs/{made}"
    until(lambda: place.api.get(view).json()["state"] in ("completed", "failed"), 60)
    html = place.api.get(view + "/html").raise_for_status().text
    assert '<td>합격</td>' not in html.split("합격 후보")[-1] and "재검" in html
    until(lambda: len([notice for notice in sent if notice.get("decisionId")]) >= exits, 60)
    assert {notice["verdict"] for notice in sent if notice.get("decisionId")} == {"재검"}


@without_line
def test_a_model_without_a_line_never_passes_whatever_the_field_confirmed(place, monkeypatch, record, reason):
    """``site`` counts 500 defects that people confirmed. With a line that opens automatic pass."""
    monkeypatch.setattr(field_evidence, "read", place.opened)
    place.train(**dict(FAST, passGate=LINE))
    says(monkeypatch, GOOD, 1.)
    assert place.doors() == dict.fromkeys(DOORS, passes())
    says(monkeypatch, GOOD, .9)   # below the line
    assert place.doors() == dict.fromkeys(DOORS, "REVIEW")
    place.train(**record)
    says(monkeypatch, GOOD, 1.)
    assert place.doors() == dict.fromkeys(DOORS, "REVIEW")
    told = forecast(place)
    helps = reason != "no_training_pass_cutoff" and release_gate.automatic_pass()   # closed: no way to a pass is named
    assert told["held"] and told["remedy"] == ("fast_classifier" if helps else None)


DAMAGED = ["text", [1], None, {}, dict(cutoff="0.9", normalClass=GOOD), dict(cutoff=True, normalClass=GOOD),
           dict(cutoff=-.1, normalClass=GOOD), dict(cutoff=1.2, normalClass=GOOD), dict(cutoff=.9), dict(cutoff=.9, normalClass=CRACK),
           dict(LINE, normalClass=[GOOD]), dict(EARLIER, shortLabels="긁힘"), dict(EARLIER, shortLabels=[1])]


@pytest.mark.parametrize("gate", DAMAGED, ids=lambda gate: json.dumps(gate, ensure_ascii=True)[:60])
def test_a_damaged_record_of_the_line_passes_nothing(place, monkeypatch, gate):
    monkeypatch.setattr(field_evidence, "read", place.opened)
    place.train(**dict(FAST, passGate=LINE))
    says(monkeypatch, GOOD, 1.)
    meta = Path(place.project["models_dir"]) / MODEL / "model_meta.json"
    meta.write_text(json.dumps(dict(json.loads(meta.read_text(encoding="utf-8")), passGate=gate)), encoding="utf-8")
    sent = place.api.post(model(place) + "/inspections/upload", files=[("files", ("part.png", place.picture(), "image/png"))])
    if sent.status_code < 400:
        run = f"{place.base}/inspections/{sent.json()['id']}"
        assert "OK" not in terminal(place.api, run)["counts"]
    said = place.api.post(model(place) + "/predict", files=dict(file=("part.png", place.picture(), "image/png")))
    assert said.status_code >= 400 or said.json()["verdict"] != "OK"


# ---------------------------------------------------------------- the good label and the labels after the training

def test_the_line_of_three_labels_follows_a_new_name_and_ends_with_another_good_label(place, monkeypatch):
    monkeypatch.setattr(field_evidence, "read", place.opened)
    place.train(**dict(FAST, passGate=LINE))
    says(monkeypatch, GOOD, 1.)
    place.rename(GOOD, "합격품")
    assert place.doors() == dict.fromkeys(DOORS, passes())   # the same label under a new name
    save_good_label(place.api, place.base, CRACK).raise_for_status()   # exchanged
    for label in (GOOD, CRACK):
        says(monkeypatch, label, 1.)
        assert "OK" not in place.doors().values()
    save_good_label(place.api, place.base, None).raise_for_status()   # taken away
    says(monkeypatch, GOOD, 1.)
    assert "OK" not in place.doors().values()


def test_a_kind_that_came_after_the_training_holds_the_model(place, monkeypatch):
    monkeypatch.setattr(field_evidence, "read", place.opened)
    place.train(**dict(FAST, passGate=LINE))
    says(monkeypatch, GOOD, 1.)
    place.api.post(place.base + "/labels", json=dict(name="찍힘")).raise_for_status()
    one = place.scratches()[0]
    place.api.patch(f"{place.base}/photos/{one['id']}", json=dict(label="찍힘", revision=one["revision"])).raise_for_status()
    assert place.answers() == dict.fromkeys(DOORS, ("REVIEW", "label_added_after_training"))


# ---------------------------------------------------------------- one count of what such a model does

def listed(place):
    """The row of the model once its files are read. Until then the list says that it is checking and names no use."""
    row = lambda: next(item for item in place.api.get(place.base + "/models").raise_for_status().json()["items"]  # noqa: E731
                       if item["id"] == MODEL)
    until(lambda: not (row().get("evaluationRequired") or {}).get("checking"), 60)
    return row()


@without_line
def test_every_page_counts_the_defects_that_a_model_without_a_line_called_good(place, record, reason):
    """The stored answers: every good photo known, 2 of 4 scratches called good at .99, every crack found."""
    place.train(missed=SCRATCH, **record)
    results = place.api.get(model(place) + "/results").raise_for_status().json()
    counts = results["validationPolicy"]["testCounts"]
    assert (counts["missed"], counts["defects"], counts["good"], counts["review"], counts["reviewGood"]) == (2, 44, 6, 0, 0)
    assert results["evaluationFacts"]["missed"] == 2
    preview = place.api.get(model(place) + "/evaluation-charts").raise_for_status().json()["preview"]
    now = next(point for point in preview["sweep"] if point["threshold"] == preview["currentThreshold"])
    assert (preview["currentThreshold"], now["held"]["missed"], now["passCandidateDefects"]) == (.6, 0, 2)
    opened = now["opened"] and (now["opened"]["missed"], now["opened"]["review"])
    assert opened == ((2, 0) if release_gate.automatic_pass() else None)
    uses = dict(result=forecast(place)["modelUse"], list=listed(place)["modelUse"])
    assert None not in uses.values(), uses
    for where, use in uses.items():
        assert (use["code"], use["missed"], use["goodPassed"], use["noGoodPass"], use["noPassLine"]) == ("misses", 2, 6, False, True), where
        assert "불량 2장을 양품으로 보았습니다" in use["sentence"] and pass_line.CONFIRMED in use["sentence"], where
        assert "고급 학습에서 다시 학습" not in use["action"], where
    assert "‘긁힘’ 사진이 4장입니다" in uses["result"]["action"]
    preview = place.api.get(model(place) + "/designation-preview").raise_for_status().json()
    assert preview["candidate"]["missed"] == 2 and preview["reasonRequired"]


@without_line
def test_an_evaluation_anew_counts_as_the_first_one(place, monkeypatch, record, reason):
    from backend.tests.test_every_page_answers_as_the_doors_2026_12_26 import calls
    place.train(missed=SCRATCH, **record)
    kept = evaluated(place)["metrics"]   # from the answers that are stored
    assert (kept["missed"], kept["defects"]) == (2, 44), kept
    with store.edit_job(place.project, MODEL) as entry:
        entry["evaluation"].pop("predictionRows")   # now the photos are read
    says(monkeypatch, GOOD, .55)   # not sure, and still: a defect called good is a missed defect
    metrics = evaluated(place)["metrics"]
    assert calls(metrics) == {GOOD: {"REVIEW"}}
    assert (metrics["missed"], metrics["defects"]) == (44, 44), metrics


@without_line
def test_the_report_says_that_the_model_proposes_no_pass(place, record, reason):
    place.train(missed=SCRATCH, **record)
    html = report(place)
    assert "합격 기준 없음" in html and "모델이 양품으로 본" in html
    assert "<td>합격 후보</td><td>0" not in html


@pytest.mark.parametrize("missed, defects, passed, good, code", [
    (0, 44, 6, 6, "usable"), (2, 44, 6, 6, "misses"), (21, 44, 6, 6, "misses"), (22, 44, 6, 6, "not_usable"), (0, 44, 0, 6, "not_usable")])
def test_not_usable_is_said_only_of_a_model_that_is(missed, defects, passed, good, code):
    from backend.api.v2 import model_use
    counts = dict(total=good + defects, good=good, defects=defects, missed=missed, rejected=0, reviewGood=good - passed,
                  review=good - passed)
    use = model_use.answer(counts, no_line=True)
    assert use["code"] == code
    assert (pass_line.CONFIRMED in use["sentence"]) == (code != "not_usable")
    assert model_use.answer(dict(counts, review=50, reviewGood=good, missed=0, rejected=0), no_line=True)["code"] == "not_usable"


@pytest.mark.parametrize("labels, facts, says_first, step, label", [
    ({GOOD: 283, CRACK: 38, SCRATCH: 19}, dict(source="training_crossfit", noPassLine=True, reason="model_without_pass_cutoff"), "19장", "photos", SCRATCH),
    ({GOOD: 283, CRACK: 60, SCRATCH: 50}, dict(source="training_crossfit", noPassLine=True, reason="model_without_pass_cutoff"), "‘빠른 분류’", "settings", None),
    ({GOOD: 283, CRACK: 60, SCRATCH: 50}, dict(source="training_crossfit"), "이름표가 맞는지", "photos", None),
])
def test_the_first_advice_is_the_one_that_changes_something(monkeypatch, labels, facts, says_first, step, label):
    monkeypatch.setattr(training_options, "frozen_available", lambda: True)
    told = pass_line.helps(labels, facts)
    assert says_first in told.action and "고급 학습" not in told.action
    assert (told.step, told.label) == (step, label)
    monkeypatch.setattr(training_options, "frozen_available", lambda: False)
    if says_first == "‘빠른 분류’":
        told = pass_line.helps(labels, facts)
        assert "관리자에게" in told.action and told.step == "install"


# ---------------------------------------------------------------- an update of the server

def test_an_update_changes_no_stored_model_evaluation_or_verdict(place, monkeypatch):
    place.train(missed=SCRATCH, **dict(FAST, passGate=EARLIER))
    says(monkeypatch, GOOD, 1.)
    assert place.doors() == dict.fromkeys(DOORS, "REVIEW")
    root = Path(place.project["models_dir"]) / MODEL
    files = {path.name: path.read_bytes() for path in root.iterdir() if path.is_file()}
    kept = store.job_entry(place.project, MODEL).get("evaluation")
    seen = place.api.get(place.runs[0] + "/photos").json()["items"]
    place.restart()
    forecast(place), listed(place)
    assert {path.name: path.read_bytes() for path in root.iterdir() if path.is_file()} == files
    assert store.job_entry(place.project, MODEL).get("evaluation") == kept
    assert place.api.get(place.runs[0] + "/photos").json()["items"] == seen
    assert place.doors() == dict.fromkeys(DOORS, "REVIEW")


def test_a_record_of_an_earlier_version_keeps_its_reason_for_the_assistant():
    from backend.assistant.runtime import no_pass_reason
    for message in ("이름표가 3개 이상인 모델에는 합격 기준을 정하지 않으므로 재검으로 보냈습니다.",
                    decision_reasons.NEVER_OPENS["more_than_two_labels"]):
        assert no_pass_reason(dict(reasonDetails=[dict(code="pass_candidate_held", message=message)])) == "more_than_two_labels"


# ---------------------------------------------------------------- the first day on the line

def test_the_first_day_criterion_holds_for_every_kind_of_defect():
    """``calibration.fit_pass`` asks only whether a photo is good, so a missed defect of any kind raises the line."""
    from backend.api.v2 import calibration
    rows = [dict(truth="OK", normal=True, score=.99)] * 90 + [dict(truth="NG", normal=False, score=.8)] * 9
    assert calibration.fit_pass(rows, .91)["reason"] == "no_defect_passes"
    raised = calibration.fit_pass([*rows, dict(truth="NG", normal=True, score=.95)], .91)
    assert raised["changed"] and raised["cutoff"] > .95


# ---------------------------------------------------------------- no miss is measured where there is no line

@without_line
def test_a_model_without_a_line_has_no_miss_rate_and_nobody_reads_a_zero(place, monkeypatch, record, reason):
    """Nothing reaches the 1 that stands in for the line, so "0 missed, at most 31.3 %" stood beside defects called good."""
    from backend.api.v2 import designation, evidence_outlook, report_cover, routes
    monkeypatch.setattr(training_options, "frozen_available", lambda: True)
    rows = [(GOOD, GOOD, .99)] * 9 + [(CRACK, GOOD, .99)] * 4 + [(CRACK, CRACK, .99)] * 5
    state = project_state("classification", 3, 3, labels=[GOOD, SCRATCH, CRACK], photoLabels=[GOOD, SCRATCH, CRACK],
                          normal_label=GOOD, explicit_roles=True)
    facts = classification_gate.policy(rows, {GOOD}, dict(record, classes=[GOOD, SCRATCH, CRACK]), list(range(18)), state, "m")
    assert (facts["independentDefects"], facts["independentMisses"], facts["missRateUpper95"]) == (9, None, None)
    line = classification_gate.policy(rows, {GOOD}, dict(FAST, classes=[GOOD, SCRATCH, CRACK], passGate=LINE), list(range(18)), state, "m")
    assert (line["independentDefects"], line["independentMisses"]) == (9, 4) and line["missRateUpper95"] > .4   # as before
    seen = routes._evidence_view("m", facts, .05)
    assert (seen["independentMisses"], seen["validationMisses"], seen["caught"], seen["missRateUpper95"]) == (None,) * 4
    assert "놓친 불량 기록 없음" in report_cover.field_bar(seen).text
    assert evidence_outlook.caught_among(facts) is None and field_evidence.configuration("m", facts, state) is None
    assert "fieldMissed" not in designation.approval_basis(state, dict(minimumDefects=30, facts=None), .6, policy=facts)
    assert routes._release_revision(state, facts)
    # The pages of the product, with the same record.
    place.train(missed=SCRATCH, **record)
    evidence = place.api.get(model(place) + "/results").raise_for_status().json()["operatingEvidence"]
    assert evidence["independentMisses"] is None and evidence["missRateUpper95"] is None
    assert forecast(place).get("field") is None
    html = report(place)
    assert "놓친 불량 0개" not in html and "놓칠 수 있는 비율의 상한" not in html
