"""A model that knows neither the good label nor a standing earlier name of it is no sorter (R367).

The project was set up to say 합격 and 불합격. After such a change of the good label the operating model gave no verdict at
all: nothing passed, no defect was rejected, no photo was in a list, and no page said why. Now each photo goes to a person,
at every door and with one reason. Stand-ins as in ``test_earlier_good_name_by_a_photo_2026_12_26``, whose site this uses."""
import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from backend.api.v2 import inspection, routes, store
from backend.engine import patch_runtime
from backend.engine.class_semantics import class_semantics_record
from backend.engine.enhancement_runtime import LEARNED
from backend.engine.getitune_runtime import Classifier
from backend.tests.test_crosscheck_paths import until
from backend.tests.test_crosscheck_verdict import decide, terminal
from backend.tests.test_earlier_good_name_by_a_photo_2026_12_26 import (  # noqa: F401
    CRACK, DOORS, GOOD, MODEL, OLD, SCRATCH, earlier_version, left_behind, renamed, site,
)
from backend.tests.test_team_server import ORIGIN

ASKED = ("REVIEW", "normal_label_changed")


def answers(place, monkeypatch, *names):
    """What the doors say when the model answers with each of these names."""
    found = {}
    for answer in names:
        monkeypatch.setattr(Classifier, "predict", lambda self, image, answer=answer: (answer, .99))
        found[answer] = place.answers()
    return found


def everywhere(verdict, reason=None):
    return dict.fromkeys(DOORS, (verdict, reason))


def choose(place, label):
    place.api.patch(place.base, json=dict(normalLabel=label)).raise_for_status()


def name_taken(place, monkeypatch, name):
    """A label of today takes the earlier name of the good label, on the road of every new label."""
    place.rename(OLD, GOOD)
    renamed(place, name)


def found_at_a_start(place, monkeypatch, name):
    with earlier_version(monkeypatch):
        left_behind(place, name)
    place.restart()


def never_learned(place, monkeypatch, name):
    place.api.post(place.base + "/labels", json=dict(name="신규")).raise_for_status()
    choose(place, "신규")


CHANGES = [pytest.param(name_taken, OLD, id="name taken"), pytest.param(name_taken, "FINE", id="name taken in capitals"),
           pytest.param(found_at_a_start, OLD, id="start"), pytest.param(found_at_a_start, "FINE", id="start in capitals"),
           pytest.param(never_learned, None, id="label never learned")]


@pytest.mark.parametrize("change, name", CHANGES)
def test_every_photo_goes_to_a_person_at_every_door(site, monkeypatch, change, name):  # noqa: F811
    place = site(OLD)
    place.train()
    assert answers(place, monkeypatch, OLD, CRACK) == {OLD: everywhere("OK"), CRACK: everywhere("NG")}
    change(place, monkeypatch, name)
    seen = len(place.runs)
    assert answers(place, monkeypatch, OLD, CRACK) == {OLD: everywhere(*ASKED), CRACK: everywhere(*ASKED)}
    assert {place.api.get(run).json()["mode"] for run in place.runs[seen:]} == {"inspection"}
    assert place.api.get(place.base).json()["classificationMode"] == "inspection"


def test_a_record_of_its_own_makes_no_good_class(site, monkeypatch):  # noqa: F811
    place = site(OLD)
    place.train(class_semantics=class_semantics_record([CRACK, SCRATCH, OLD], {OLD: "normal"}))
    never_learned(place, monkeypatch, None)
    assert answers(place, monkeypatch, OLD, CRACK) == {OLD: everywhere(*ASKED), CRACK: everywhere(*ASKED)}


def test_a_live_inspection_goes_on_with_a_person_after_the_change(site, monkeypatch):  # noqa: F811
    place = site(OLD)
    place.train()
    monkeypatch.setattr(Classifier, "predict", lambda self, image: (CRACK, .99))
    sent = place.api.post(f"{place.base}/models/{MODEL}/inspections/watch", json=dict(folder="cam", quietSeconds=.1))
    run = f"{place.base}/inspections/{sent.raise_for_status().json()['id']}"

    def photo(number):
        (place.inbox / f"live-{number}.png").write_bytes(place.picture())
        until(lambda: (view := place.api.get(run).json()).get("processed") == number or view.get("error") or view.get("watchError"), 60)
        items = place.api.get(run + "/photos").json()["items"]
        return {row["name"]: (row["verdict"], row["reasonCode"]) for row in items}
    assert photo(1) == {"live-1.png": ("NG", None)}
    never_learned(place, monkeypatch, None)
    assert photo(2) == {"live-1.png": ("NG", None), "live-2.png": ASKED}
    place.api.post(run + "/cancel")
    until(lambda: not inspection._workers, 60)


@pytest.mark.parametrize("kind", ["patch", "learned enhancement"])
def test_the_other_kinds_of_classifier_give_the_same_reason(site, monkeypatch, kind):  # noqa: F811
    """A patch model judges by the good class it was trained with, and a learned enhancement has a reason of its own."""
    place = site(OLD)
    place.train()
    meta = dict(classes=[OLD, SCRATCH, CRACK], normalClasses=[OLD])
    if kind == "patch":
        model = patch_runtime.Runtime(None, meta)
        monkeypatch.setattr(patch_runtime.Runtime, "predict", lambda self, source: dict(prediction=CRACK, confidence=.99, verdict="NG"))
    else:
        spec = dict(method=sorted(LEARNED)[0])
        path = Path(place.project["models_dir"]) / MODEL / "model_meta.json"
        path.write_text(json.dumps(dict(meta, enhancement=spec)), encoding="utf-8")
        with store.edit_job(place.project, MODEL) as entry:
            entry["enhancement"] = spec
        model = SimpleNamespace(metadata=meta, files=None, root=path.parent, predict=lambda image: (CRACK, .99), validation_scores=lambda: None)
    asked = lambda: routes._predict(None, place.project, MODEL, place.picture(), "part.png", runtime=model)  # noqa: E731
    before = asked()
    assert (before["verdict"], before.get("reason")) == (("NG", None) if kind == "patch" else ("REVIEW", "learned_enhancement_requires_review"))
    never_learned(place, monkeypatch, None)
    after = asked()
    assert (after["verdict"], after["reason"], after["heldModelGood"]) == (*ASKED, False)


# ---------------------------------------------------------------- a photo judged so is a record like any other

@pytest.mark.parametrize("word", ["OK", "NG"])
def test_such_a_photo_waits_for_a_person_and_the_decision_counts(site, monkeypatch, word):  # noqa: F811
    place = site(OLD)
    place.train()
    never_learned(place, monkeypatch, None)
    monkeypatch.setattr(Classifier, "predict", lambda self, image: (CRACK, .99))
    api, base = place.api, place.base
    sent = api.post(f"{base}/models/{MODEL}/inspections/upload", files=[("files", ("part.png", place.picture(), "image/png"))])
    run = f"{base}/inspections/{sent.raise_for_status().json()['id']}"
    summary = terminal(api, run)
    assert summary["counts"] == {"REVIEW": 1} and summary["reviewCount"] == 1
    assert [row["name"] for row in api.get(run + "/photos", params=dict(verdict="REVIEW")).json()["items"]] == ["part.png"]
    card, = api.get("/api/v2/home").raise_for_status().json()["items"]
    assert card["reviewCount"] == 1 and card["reviewRunId"] == run.rsplit("/", 1)[1]
    day = summary["createdAt"][:10]
    counted = lambda: api.get(base + "/decision-summary", params=dict(start=day + "T00:00:00+00:00", end=day + "T23:59:59+00:00")).json()  # noqa: E731
    before = counted()
    decide(api, run, summary, 1, word, 0, visibleMs=700).raise_for_status()
    row, = api.get(run + "/photos").json()["items"]
    assert row["decision"] == word and not row["needsReview"]
    after = api.get(run).json()
    assert after["counts"] == {word: 1} and after["reviewCount"] == 0
    now, passed, rejected = counted(), word == "OK", word == "NG"
    assert (now["passed"] - before["passed"], now["failed"] - before["failed"]) == (passed, rejected), (before, now)


PAGES = ("", "/models", "/designations", "/operations-status", "/operation-trends", "/review", "/review/settings", *(
    f"/models/{MODEL}/{name}" for name in ("results", "calibration", "designation-preview", "routing-forecast",
                                           "evaluation-charts", "evaluations")))


def test_the_pages_and_the_reports_of_such_a_project_answer(site, monkeypatch):  # noqa: F811
    place = site(OLD)
    place.train()
    monkeypatch.setattr(Classifier, "predict", lambda self, image: (CRACK, .99))
    opened = lambda: {page: place.api.get(place.base + page).status_code for page in PAGES}  # noqa: E731
    before = opened()
    never_learned(place, monkeypatch, None)
    after = opened()
    assert all(status < 500 for status in after.values()) and after == before, (before, after)
    card, = place.api.get("/api/v2/home").raise_for_status().json()["items"]
    assert card["automaticPassHeld"] is True and card["passCriterion"]["rule"] == "held"
    place.answers()
    for target in (f"{place.base}/models/{MODEL}", place.runs[-1]):
        job = place.api.post(target + "/reports").raise_for_status().json()
        view = lambda: place.api.get(f"{place.base}/report-jobs/{job['id']}").raise_for_status().json()  # noqa: E731,B023
        until(lambda: view()["state"] in ("completed", "failed", "aborted"), 60)
        assert view()["state"] == "completed", view()
        place.api.get(f"{place.base}/report-jobs/{job['id']}/html").raise_for_status()


# ---------------------------------------------------------------- the line

def test_the_line_refuses_such_a_model_as_before(site, monkeypatch):  # noqa: F811
    """A photo gets a re-check that names the refusal, a request with a key of its own gets the refusal itself, and the line key
    does not resume."""
    place = site(OLD)
    place.train()
    monkeypatch.setattr(Classifier, "predict", lambda self, image: (OLD, .99))

    def sent(address, **headers):
        key = place.api.post(place.base + "/inference-keys", json=dict(name=f"라인 {place.n}")).raise_for_status().json()
        line = TestClient(place.api.app, base_url=ORIGIN)   # no session, as the equipment
        answer = line.post(f"{place.base}/models/{address}/infer", files=dict(file=("part.png", place.picture(), "image/png")),
                           headers=dict(Authorization="Bearer " + key["key"], **headers))
        resumed = place.api.post(f"{place.base}/inference-keys/{key['id']}/resume")
        return (answer.status_code, answer.json().get("verdict"), answer.json().get("reasons") or answer.json().get("code"),
                resumed.status_code, resumed.json() if resumed.status_code == 200 else resumed.json()["code"])
    asked = [sent("operating"), sent(MODEL), sent("operating", **{"Idempotency-Key": "part-1"})]
    assert all(row[0] == row[3] == 200 and row[2] != ["line_model_mode"] for row in asked)
    never_learned(place, monkeypatch, None)
    asked = [sent("operating"), sent(MODEL), sent("operating", **{"Idempotency-Key": "part-2"})]
    refused = (200, "재검", ["line_model_mode"], 409, "line_model_mode")
    assert asked == [refused, refused, refused]


# ---------------------------------------------------------------- what stays as it is

def test_a_project_for_which_sorting_was_chosen_sorts(site, monkeypatch):  # noqa: F811
    place = site(OLD)
    place.train()
    choose(place, None)
    assert answers(place, monkeypatch, OLD, CRACK) == {OLD: everywhere(None), CRACK: everywhere(None)}
    assert place.api.get(place.base).json()["classificationMode"] == "sorting"
    assert {place.api.get(run).json()["mode"] for run in place.runs} == {"sorting"}


@pytest.mark.parametrize("good", ["good", OLD])
def test_a_project_without_a_role_policy_keeps_its_fallback(site, monkeypatch, good):  # noqa: F811
    place = site(good)
    place.train()
    with store.transaction(place.project) as state:
        for key in ("normal_label", "explicit_roles", "variant"):
            state.pop(key, None)
    known = good == "good"   # a name that the product knows as good; "Fine" is none
    found = answers(place, monkeypatch, good, CRACK)
    assert found == {good: everywhere("OK" if known else None), CRACK: everywhere("NG" if known else None)}


def test_a_model_that_knows_a_standing_earlier_name_passes(site, monkeypatch):  # noqa: F811
    place = site(OLD)
    place.train()
    place.rename(OLD, GOOD)
    assert answers(place, monkeypatch, OLD, CRACK) == {OLD: everywhere("OK"), CRACK: everywhere("NG")}


def test_a_good_label_that_is_required_keeps_its_own_reason(site, monkeypatch):  # noqa: F811
    place = site(OLD)
    place.train()
    with store.transaction(place.project) as state:
        state.update(normal_label=None, normalLabelRequired=True)
    held = everywhere("REVIEW", "normal_label_required")
    assert answers(place, monkeypatch, OLD, CRACK) == {OLD: held, CRACK: held}


def test_an_inspection_that_started_before_the_change_keeps_its_reason(site, monkeypatch):  # noqa: F811
    place = site(OLD)
    place.train()
    changed = []

    def predict(self, image):
        if not changed:
            changed.append(1)
            with store.transaction(place.project) as state:
                state["labels"].append("신규")
                store.set_normal_label(state, "신규")
        return CRACK, .99
    monkeypatch.setattr(Classifier, "predict", predict)
    sent = place.api.post(f"{place.base}/models/{MODEL}/inspections/upload",
                          files=[("files", (f"part-{i}.png", place.picture(), "image/png")) for i in range(2)])
    run = f"{place.base}/inspections/{sent.raise_for_status().json()['id']}"
    assert terminal(place.api, run)["mode"] == "inspection"
    assert [(row["verdict"], row["reasonCode"]) for row in place.api.get(run + "/photos").json()["items"]] == [ASKED, ASKED]
