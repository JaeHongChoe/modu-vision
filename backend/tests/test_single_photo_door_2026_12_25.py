"""The single photo gives the verdict and the reason that an inspection started at that moment would give (R324).

First a classifier whose evidence from the field is confirmed, at six doors: upload, named folder, live, the line by both
addresses and the single photo. Then the other kinds of model, the single photo beside an upload and the line. Stand-ins are
the answer of the network, the confirmed defects of the field, that the model is ready and, for the other kinds, that its own
evaluation leaves only the evidence of the field open."""
import io
import json
from pathlib import Path

import numpy as np
import pytest
from fastapi import Request, UploadFile
from PIL import Image

from backend.tests.model_fixture import write_model
from backend.api.v2 import (anomaly, designation, drift_watch, field_evidence, inspection, inspection_region, line_inference,
                            localization_gate, store)
from backend.tests.stored_result_models import HARMED, WHOLE, two  # noqa: F401
from backend.tests.test_api_v2 import server  # noqa: F401
from backend.tests.test_crosscheck_verdict import terminal
from backend.tests.test_names_of_deleted_labels_2026_12_25 import DOORS, MODEL, NFC, NFD, site  # noqa: F401
from backend.tests.test_one_checked_reading_2026_12_25 import answering  # noqa: F401

REGION = dict(revision=1, include=[dict(kind="rect", points=[[0, 0], [.6, 1]])])


def served_before(model):
    """The model was in operation, another one followed, and it came back."""
    return [dict(id=str(i), modelId=name, previousModelId=before, at=f"2026-12-{10 + i}T00:00:00+00:00", actor="admin", origin="manual")
            for i, (name, before) in enumerate([(model, None), ("job_between", model), (model, "job_between")])]


def drifted(model):
    return dict(modelId=model, level=2, placedAt="2026-12-19T00:00:00+00:00", measures=["brightness"])


HOLDS = {
    "too few defects": (lambda model: dict(autoPassMinimumDefects=5000), "pass_candidate_held"),
    "masked region": (lambda model: {inspection_region.KEY: dict(REGION, outside="mask")}, inspection_region.HIDDEN_REASON),
    "masked region and drift": (lambda model: {inspection_region.KEY: dict(REGION, outside="mask"),
                                              drift_watch.HOLD: drifted(model)}, inspection_region.HIDDEN_REASON),
    "changed region and drift": (lambda model: {inspection_region.KEY: REGION, drift_watch.HOLD: drifted(model)},
                                 field_evidence.DRIFT_HOLD),
    "another region": (lambda model: {inspection_region.KEY: REGION}, inspection_region.CHANGED_REASON),
    "back in operation": (lambda model: {designation.HISTORY: served_before(model)}, field_evidence.REENTRY_REASON),
    "a change seen": (lambda model: {drift_watch.HOLD: drifted(model)}, field_evidence.DRIFT_HOLD),
    "too few defects and a change seen": (lambda model: {"autoPassMinimumDefects": 5000, drift_watch.HOLD: drifted(model)},
                                          field_evidence.DRIFT_HOLD),
    "too few defects and another region": (lambda model: {"autoPassMinimumDefects": 5000, inspection_region.KEY: REGION},
                                           "pass_candidate_held"),
}


def change(project, fields):
    with store.transaction(project) as state:
        state.update(fields)


@pytest.mark.usefixtures("opened_release")
def test_without_a_hold_a_photo_passes_at_every_door(site):  # noqa: F811
    answers = site(NFC, NFD, missed=0).answers()
    assert {door: verdict for door, (verdict, _) in answers.items()} == dict.fromkeys(DOORS, "OK"), answers


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("hold", HOLDS)
def test_six_doors_hold_a_photo_for_one_reason(site, hold):  # noqa: F811
    place, (fields, reason) = site(NFC, NFD, missed=0), HOLDS[hold]
    change(place.project, fields(MODEL))

    assert place.answers() == dict.fromkeys(DOORS, ("REVIEW", reason))


@pytest.mark.usefixtures("opened_release")
def test_no_good_label(site):  # noqa: F811
    """The line takes no photo without one."""
    place = site(NFC, NFD, missed=0)
    change(place.project, dict(normalLabelRequired=True))

    refused, held = ("refused", "line_model_mode"), ("REVIEW", "normal_label_required")
    assert place.answers() == {door: refused if door.startswith("line") else held for door in DOORS}


@pytest.mark.usefixtures("opened_release")
def test_a_miss_in_the_stored_evaluation_holds_at_six_doors(site, monkeypatch):  # noqa: F811
    """The network is surer of this photo than of the two that it missed: the cut-off alone does not hold it."""
    from backend.engine.getitune_runtime import Classifier
    place = site(NFC, NFD, missed=2)
    monkeypatch.setattr(Classifier, "predict", lambda self, image: (NFC, 1.))
    assert place.answers() == dict.fromkeys(DOORS, ("REVIEW", "pass_candidate_held"))


@pytest.mark.usefixtures("opened_release")
def test_evidence_that_is_not_confirmed_holds_at_six_doors(site, monkeypatch):  # noqa: F811
    place, counted = site(NFC, NFD, missed=0), field_evidence.read
    monkeypatch.setattr(field_evidence, "read", lambda db, key: dict(counted(db, key), caught=0))

    assert place.answers() == dict.fromkeys(DOORS, ("REVIEW", "pass_candidate_held"))


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("other", ["job_other", None])
def test_a_model_that_is_not_in_operation(site, other):  # noqa: F811
    """Live and the line take no photo for it. The other doors are a trial."""
    place = site(NFC, NFD, missed=0)
    change(place.project, {"activeModelId": other, designation.HISTORY: []})

    answers = place.answers()
    one = place.api.post(f"{place.base}/models/{MODEL}/predict", files=dict(file=("part.png", place.picture(), "image/png"))).json()

    assert one["heldModelGood"] is True
    trial = ("REVIEW", "trial_run")
    assert {door: answers.pop(door) for door in ("upload", "folder", "single")} == dict(upload=trial, folder=trial, single=trial)
    assert answers["live"] == answers["line by number"] == ("refused", "model_not_designated")
    assert answers["line"][0] != "OK"  # This address asks the operating model.


@pytest.mark.usefixtures("opened_release")
def test_the_single_photo_leaves_nothing_behind(site):  # noqa: F811
    """No sample is drawn, and no photo is counted for a bundle or as evidence."""
    from backend.api.v2 import decision_records
    place = site(NFC, NFD, missed=0)

    def stored():
        with decision_records.connection(store.v2_dir(place.project)) as db:
            return {name: db.execute(f"select count(*) from mes.{name}").fetchone()[0]
                    for name in ("decisions", "field_bundle_size", "field_units")}
    ask = lambda: place.api.post(f"{place.base}/models/{MODEL}/predict",  # noqa: E731
                                 files=dict(file=("part.png", place.picture(), "image/png"))).raise_for_status().json()
    assert ask()["verdict"] == "OK"
    before = stored()

    answer = ask()

    assert answer["verdict"] == "OK" and stored() == before
    assert not {"fieldAssignment", "passCriterion"} & set(answer)


# ---------------------------------------------------------------- the other kinds of model

@pytest.fixture
def doors(two, server, answering, monkeypatch, line_passes):  # noqa: F811
    """``build(task)``: the finished model without a miss in operation, its evidence confirmed, and three doors."""
    counted = field_evidence.read
    monkeypatch.setattr(field_evidence, "read", lambda db, key: dict(counted(db, key), caught=500))
    monkeypatch.setattr(field_evidence, "excluded_inputs", lambda *a: (set(), set(), True))
    monkeypatch.setattr(field_evidence, "DEFAULT_AUDIT_PERCENT", 0)

    def build(task, *, weights=True):
        client, base, project = two(task, with_test=task != "classification")
        if not weights and task in ("anomaly", "segmentation"):
            # A bound engine must have an identity, even when the network response is a stand-in.
            # Leave only scores and provenance. A declared but missing ONNX graph fails before binding.
            root = Path(project["models_dir"]) / WHOLE
            if task == "anomaly":
                (root / "patchcore.onnx").unlink()
                (root / "patchcore-input.json").unlink()
            else:
                (root / "segmenter.onnx").unlink()
                path = root / "model_meta.json"
                meta = json.loads(path.read_text())
                path.write_text(json.dumps({k: meta[k] for k in ("classes", "initialWeightsSha256", "pretrained")}))
            # The evaluation matches the remaining files. Only the identity of the network is missing.
            from backend.tests.evaluation_record import with_measured_files
            with_measured_files(project, WHOLE)
        change(project, dict(fieldAuditPercent=0, secondCheckPercent=0))
        if task == "anomaly":
            assessed = anomaly.assessment
            monkeypatch.setattr(anomaly, "assessment", lambda *a, **k: dict(assessed(*a, **k), reason="miss_bound_exceeded"))
        elif task in ("detection", "segmentation"):
            meta = json.loads((Path(project["models_dir"]) / WHOLE / "model_meta.json").read_text(encoding="utf-8"))
            monkeypatch.setitem(localization_gate.PINNED_WEIGHTS, meta.get("recipe"), ("", meta["initialWeightsSha256"]))
        noise = np.random.default_rng(1)

        def picture():
            out = io.BytesIO()
            Image.fromarray(noise.integers(0, 255, (64, 64, 3), np.uint8)).save(out, "PNG")
            return out.getvalue()

        def ask(model=WHOLE):
            path = f"{base}/models/{model}"
            sent = client.post(path + "/inspections/upload", files=[("files", ("part.png", picture(), "image/png"))])
            run = f"{base}/inspections/{sent.raise_for_status().json()['id']}"
            terminal(client, run)
            row, = client.get(run + "/photos").json()["items"]
            one = client.post(path + "/predict", files=dict(file=("part.png", picture(), "image/png")))
            one = one.raise_for_status().json()
            answers = dict(upload=(row["verdict"], row.get("reason")), single=(one["verdict"], one.get("reason")))
            if store.metadata(project)[0].get("activeModelId") == model:
                request = Request(dict(type="http", app=server[0], path_params={"project_id": project["id"]}, headers=[]))
                request.state.scoped_project, request.state.line_key_id = project, "fixture"
                line = line_inference.infer(project["id"], model, request, UploadFile(io.BytesIO(picture()), filename="part.png"), 30)
                verdict, = (key for key, word in inspection.LABEL.items() if word == line["verdict"])
                answers["line"] = (verdict, line["reasons"][0])
            return answers, one
        return project, ask
    return build


KINDS = ("detection", "segmentation", "anomaly")


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("task", ["anomaly", "segmentation"])
def test_even_a_network_answer_is_not_a_pass_without_a_model_identity(doors, task):
    from backend.api.v2 import model_binding

    answers, _ = doors(task, weights=False)[1]()
    assert all(verdict == "REVIEW" for verdict, reason in answers.values()), answers
    assert answers["single"][1] == answers["line"][1] == model_binding.UNCONFIRMED


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("task", KINDS)
def test_the_other_kinds_pass_without_a_hold(doors, task):
    answers, _ = doors(task)[1]()
    assert {door: verdict for door, (verdict, _) in answers.items()} == dict.fromkeys(("upload", "single", "line"), "OK"), answers


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("hold", HOLDS)
@pytest.mark.parametrize("task", KINDS)
def test_the_other_kinds_hold_a_photo_for_one_reason(doors, task, hold):
    (project, ask), (fields, reason) = doors(task), HOLDS[hold]
    change(project, fields(WHOLE))

    answers, one = ask()

    assert answers == dict.fromkeys(("upload", "single", "line"), ("REVIEW", reason))
    assert one["heldModelGood"] is True


@pytest.mark.parametrize("task", KINDS)
def test_the_other_kinds_out_of_operation(doors, task):
    answers, one = doors(task)[1](HARMED)

    assert answers["single"] == answers["upload"] and answers["single"][0] == "REVIEW"
    assert one["heldModelGood"] is True


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("operating", [True, False])
@pytest.mark.parametrize("task", ["classification", "segmentation", "anomaly"])
def test_a_patch_model_passes_nothing_at_any_door(doors, monkeypatch, task, operating):
    """The runtime of these models never answers a pass. Its own reason stays, as in an inspection."""
    from backend.engine import patch_runtime
    project, ask = doors(task)
    root = Path(project["models_dir"]) / WHOLE
    meta = write_model(root, "patch", task=task, patchSize=64, stride=64)
    answer = dict(width=64, height=64, score=.1, candidates=[], regions=[], verdict="REVIEW", reason="automatic_pass_suspended",
                  threshold=.5, verdictAtThreshold="OK", **(dict(prediction="OK", confidence=.9) if task == "classification" else {}))

    class Patch(patch_runtime.Runtime):
        def __init__(self, root):
            self.root, self.meta = root, meta

        def predict(self, source, overlay=True):
            return dict(answer)
    made = lambda root: Patch(root) if (Path(root) / "patch.onnx").is_file() else None  # noqa: E731
    monkeypatch.setattr(patch_runtime, "load", made)
    for module in (inspection, line_inference):
        if hasattr(module, "load"):
            monkeypatch.setattr(module, "load", made)
    if not operating:
        change(project, dict(activeModelId=HARMED))

    answers, one = ask()

    assert set(answers.values()) == {("REVIEW", "automatic_pass_suspended")} and one["heldModelGood"] is True


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("when", ["before", "during", "stop", "same bytes", "region", "unreadable"])
def test_a_single_answer_does_not_outlive_the_files_or_region_it_read(site, monkeypatch, when):  # noqa: F811
    from backend.api.v2 import model_binding
    from backend.engine.getitune_runtime import Classifier

    place = site(NFC, NFD, missed=0)
    files = model_binding.load(place.project, MODEL)
    path = files.root / "classifier.onnx"
    expected = model_binding.REASON
    if when == "before":
        path.write_bytes(b"another model")
    elif when == "unreadable":
        def broken(*args):
            raise OSError("region unavailable")
        monkeypatch.setattr(inspection_region, "prepare", broken)
        expected = inspection_region.UNREADABLE_REASON
    else:
        def while_judging(self, image):
            if when == "region":
                change(place.project, {inspection_region.KEY: REGION})
            elif when == "stop":
                with store.transaction(place.project) as state:
                    state[model_binding.KEY]["changedAt"] = "2026-12-26T00:00:00+00:00"
            else:
                path.write_bytes(b"another model" if when == "during" else path.read_bytes())
            return NFC, .99
        monkeypatch.setattr(Classifier, "predict", while_judging)
        if when == "region":
            expected = inspection_region.CHANGED_REASON
        elif when == "same bytes":
            expected = "changed_evidence"
    reply = place.api.post(f"{place.base}/models/{MODEL}/predict", files=dict(file=("part.png", place.picture(), "image/png")))
    answer = reply.raise_for_status().json()
    assert (answer["verdict"], answer["reason"]) == ("REVIEW", expected)
    if when in ("before", "during", "stop", "same bytes"):
        assert answer["heldModelGood"] is False
