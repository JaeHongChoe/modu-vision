"""A model passes by itself only by the class that its own record names as the good one it learned (R373).

A model that was trained while the project had no good label has no pass line. Later one of its defect classes can have the name
of the good label: the label went, a label of the same name was made for good photos and chosen as good. One class of the model
is good by its name then, and the rejects of other defects opened its passes. Site and stand-ins as in
``test_earlier_good_name_by_a_photo_2026_12_26``; the count of the evidence is the one of the product."""
import io
from types import SimpleNamespace

import numpy as np
from PIL import Image
import pytest

from backend.tests.test_api_v2 import save_good_label
from backend.api.v2 import decision_records, field_evidence, routes, store
from backend.engine import patch_runtime, pass_cutoff
from backend.engine.getitune_runtime import Classifier
from backend.tests.test_api_v2 import move_photos, photos
from backend.tests.test_crosscheck_verdict import decide, terminal
from backend.tests.test_earlier_good_name_by_a_photo_2026_12_26 import (  # noqa: F401
    CRACK, DOORS, MODEL, OLD, SCRATCH, site,
)

DEFECTS = 100


def another_part(number):
    """Parts that do not look alike: each is a unit of its own in the count."""
    pixels = np.random.default_rng(number).integers(0, 256, (8, 8, 3), dtype=np.uint8)
    buffer = io.BytesIO()
    Image.fromarray(pixels).resize((64, 64), Image.NEAREST).save(buffer, format="PNG")
    return buffer.getvalue()


def says(monkeypatch, label, confidence):
    monkeypatch.setattr(Classifier, "predict", lambda self, image: (label, confidence))


def caught(place):
    with decision_records.connection(store.v2_dir(place.project)) as db:
        keys = {key for key, in db.execute("select json_extract(body,'$.fieldAssignment.key') from mes.decisions") if key}
        return sum(field_evidence.summarize(field_evidence.assignments(db, key))["caught"] for key in keys)


def persons_reject(place, monkeypatch):
    """The model is not sure about parts with a crack, and a person rejects each of them."""
    says(monkeypatch, CRACK, .5)
    sent = place.api.post(f"{place.base}/models/{MODEL}/inspections/upload",
                          files=[("files", (f"crack-{i}.png", another_part(i), "image/png")) for i in range(DEFECTS)])
    run = f"{place.base}/inspections/{sent.raise_for_status().json()['id']}"
    summary = terminal(place.api, run)
    assert summary["counts"] == {"REVIEW": DEFECTS}
    for photo in range(1, DEFECTS + 1):
        decide(place.api, run, summary, photo, "NG", 0, visibleMs=700).raise_for_status()


@pytest.fixture
def place(site, monkeypatch):  # noqa: F811
    made = site(OLD)
    monkeypatch.setattr(field_evidence, "read", made.count)
    return made


def the_name_of_a_defect_becomes_good(place):
    """Through the API alone, for a model that was trained while the project had no good label."""
    label = place.base + "/labels"
    save_good_label(place.api, place.base, None).raise_for_status()
    place.train(passGate=None)
    place.move(CRACK)
    place.api.delete(label, params=dict(label=SCRATCH)).raise_for_status()
    place.api.post(label, json=dict(name=SCRATCH)).raise_for_status()
    good = [row["id"] for row in photos(place.api, place.project["id"])["items"] if row["label"] == OLD]
    move_photos(place.api, place.project["id"], good, SCRATCH).raise_for_status()
    save_good_label(place.api, place.base, SCRATCH).raise_for_status()


def test_the_rejects_of_other_defects_open_no_pass_for_an_old_defect_class(place, monkeypatch):
    the_name_of_a_defect_becomes_good(place)
    persons_reject(place, monkeypatch)
    says(monkeypatch, SCRATCH, .99)
    assert place.answers() == dict.fromkeys(DOORS, ("REVIEW", "normal_label_changed"))
    assert caught(place) == 0
    says(monkeypatch, CRACK, .99)   # its rejects stand
    assert place.doors() == dict.fromkeys(DOORS, "NG")


@pytest.mark.usefixtures("opened_release")
def test_a_model_with_a_pass_line_for_the_good_class_of_today_passes(place, monkeypatch):
    place.train(passGate=dict(cutoff=.6, normalClass=OLD))
    persons_reject(place, monkeypatch)
    says(monkeypatch, OLD, .99)
    assert place.answers() == dict.fromkeys(DOORS, ("OK", None))
    assert caught(place) == DEFECTS


def test_the_change_of_the_criterion_asks_the_same_question(place):
    """``inspection_region.check_approval``: a model without a pass line got through there."""
    from backend.api.v2 import inspection_region
    from backend.api.v2.errors import ApiV2Error

    the_name_of_a_defect_becomes_good(place)
    state = place.state()
    with pytest.raises(ApiV2Error) as refused:
        inspection_region.check_approval(place.project, MODEL, state, inspection_region.revision(state))
    assert refused.value.code == "normal_label_changed"


def test_a_patch_model_holds_its_good_at_the_single_photo(place):
    """Its engine never says 합격 by itself, so nothing was built for it."""
    place.train()
    meta = dict(classes=[OLD, CRACK], normalClasses=[OLD], task="classification", threshold=.5, patchSize=64, stride=64)
    model = patch_runtime.Runtime(None, meta)
    model.session = SimpleNamespace(run=lambda _, given: [np.zeros(len(given["tiles"]))])
    model.predict = lambda source: patch_runtime.Runtime.predict(model, source, overlay=False)
    said = routes._predict(None, place.project, MODEL, place.picture(), "part.png", runtime=model)
    assert (said["prediction"], said["verdict"], said["reason"]) == (OLD, "REVIEW", "automatic_pass_suspended")


@pytest.mark.parametrize("normal, named", [(["ok"], "ok"), ([], None), (["Fine", "ok"], None)])
def test_a_training_with_two_good_classes_names_none(normal, named):
    """Both trainings write what this says (``getitune_fit``, ``frozen_classifier_fit``)."""
    assert pass_cutoff.learned_good(normal) == named
