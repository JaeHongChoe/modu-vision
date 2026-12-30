"""Only a defect label carried by a photo can suspend the learned pass."""
import pytest

from backend.api.v2 import carried, decision_records, drift_watch, evidence_check, field_evidence, field_reviews, localization_gate, store
from backend.engine.getitune_runtime import Classifier
from backend.tests import drift_seed
from backend.tests.test_crosscheck_paths import until
from backend.tests.test_earlier_good_name_by_a_photo_2026_12_26 import (  # noqa: F401
    CRACK, DOORS, MODEL, OLD, SCRATCH, site,
)
from backend.tests.test_line_prerequisites_2026_12_22 import infer, line_key

ADDED = "label_added_after_training"


@pytest.fixture
def confirmed_line(site, monkeypatch, opened_release, line_passes):  # noqa: F811
    """Give the line and upload their full windows before the first policy is frozen.
    The test supplies those looks. A service round over the empty test ledger must not race them."""
    monkeypatch.setattr(drift_watch, "tick", lambda *args, **kwargs: None)
    place = site(OLD)
    place.train()
    monkeypatch.setattr(Classifier, "predict", lambda *_: (OLD, .99))
    key = line_key(place.api, place.base, "검사")
    project = place.project
    streams = drift_watch.LINE + key["id"], drift_watch.RUN

    def compared():
        if not carried.ready(project):
            return False
        with decision_records.connection(store.v2_dir(project)) as db:
            return not (evidence_check.running(db) or field_reviews.recounting(db))

    until(compared)
    state = store.metadata(project)[0]
    drift_seed.confirm_inputs(state, MODEL, *streams)
    assert all(drift_watch.unwatched(state, MODEL, stream) is None for stream in streams)
    return place, key


@pytest.mark.usefixtures("opened_release")
def test_unlearned_label_holds_pass(confirmed_line, monkeypatch):
    place, key = confirmed_line
    api, base = place.api, place.base
    model = base + "/models/" + MODEL

    def line():
        return infer(api, base, key, place.picture()).raise_for_status().json()

    api.post(base + "/labels", json=dict(name="찍힘")).raise_for_status()
    place.rename(CRACK, "갈라짐")
    assert line()["verdict"] == "합격"
    place.move("찍힘")
    answer = line()
    assert (answer["verdict"], answer["reasons"]) == ("재검", [ADDED])
    assert place.answers() == dict.fromkeys(DOORS, ("REVIEW", ADDED))
    assert api.get(model + "/routing-forecast").raise_for_status().json()["holdReason"] == ADDED
    assert api.get(model + "/results").raise_for_status().json()["operatingEvidence"]["reason"] == ADDED
    monkeypatch.setattr(Classifier, "predict", lambda *_: (CRACK, .99))
    assert place.doors() == dict.fromkeys(DOORS, "NG")
    assert line()["verdict"] == "불합격"
    with store.transaction(place.project) as state:
        for photo in state["photos"].values():
            if photo["label"] == "찍힘":
                photo["label"] = SCRATCH
    monkeypatch.setattr(Classifier, "predict", lambda *_: (OLD, .99))
    assert line()["verdict"] == "합격"


@pytest.mark.parametrize("task", ["detection", "segmentation"])
def test_spatial_gate_uses_saved_localization(task, monkeypatch):
    monkeypatch.setattr(field_evidence, "apply", lambda project, model, state, facts: facts)
    state = dict(labels=[SCRATCH], photos={})
    counts = {SCRATCH: dict(found=12, missed=0)}

    evaluation = (dict(perClass=counts) if task == "detection" else
                  dict(photos=[dict(split="val", defective=True, perClass=counts, score=.99)]))

    def gate():
        return localization_gate.policy(dict(task=task), MODEL, state, evaluation)

    before = gate()
    state.update(labels=[SCRATCH, CRACK], photos={"p": {"label": CRACK}})
    assert gate() == before and before["reason"] == "scratch_initialization"


def test_label_membership_uses_catalogue_counts_and_standing_names():
    from backend.api.v2 import classification_gate

    class NoWalk(dict):
        def values(self):
            raise AssertionError("photo catalogue walked")

    state = store.without_photos(dict(normal_label=OLD, explicit_roles=True, labelRenames=[["Dent", "찍힘"]]),
                                 dict(labels={OLD: 10, SCRATCH: 10, "찍힘": 1, "빈 이름표": 0}))
    state["photos"] = NoWalk(p={"label": "찍힘"})
    classes = [OLD, SCRATCH]
    assert classification_gate.unlearned_defect(state, classes)
    for name in ("Dent", "dent", "찍힘"):
        assert not classification_gate.unlearned_defect(state, [*classes, name])
    state["normal_label"] = None
    assert not classification_gate.unlearned_defect(state, classes)


def test_first_photo_renews_a_running_watch_once(site, monkeypatch):
    from backend.api.v2 import inspection
    from backend.tests.test_api_v2 import move_photos
    from backend.tests.test_crosscheck_paths import until

    place = site(OLD)
    place.train()
    monkeypatch.setattr(Classifier, "predict", lambda *_: (OLD, .99))
    api, base = place.api, place.base
    api.post(base + "/labels", json=dict(name="찍힘")).raise_for_status()
    recipe = inspection.freeze_policy(place.project, MODEL)
    state = recipe["policyState"]
    old = {key: value for key, value in state.items() if key not in ("photoLabels", "labelRenames")}
    previous = inspection.run_policy(place.project, MODEL, old)
    assert previous["automaticPassSuspended"] and previous["fieldReason"] == ADDED

    sent = api.post(base + "/models/" + MODEL + "/inspections/watch", json=dict(folder="cam", quietSeconds=.1))
    run = base + "/inspections/" + sent.raise_for_status().json()["id"]
    try:
        moved = [row["id"] for row in place.scratches()[:2]]
        for number in range(1, 6):
            if number == 2:
                move_photos(api, place.project["id"], moved[:1], "찍힘").raise_for_status()
            if number == 4:   # a second label of this kind changes no answer, nor does another name of a learned one
                move_photos(api, place.project["id"], moved[1:], "얼룩").raise_for_status()
                place.rename(CRACK, "갈라짐")
            if number == 5:
                move_photos(api, place.project["id"], moved, SCRATCH).raise_for_status()
            (place.inbox / f"frame{number}.png").write_bytes(place.picture())
            until(lambda: api.get(run).raise_for_status().json().get("processed") == number, 60)
        changes = api.get(run).raise_for_status().json()["modelSwitches"]
        assert [change["lastPhotoNumber"] for change in changes] == [1, 4]   # the hold came, and it went with the last such photo
        rows = api.get(run + "/photos").raise_for_status().json()["items"]
        assert sorted(row["name"] for row in rows if row["reasonCode"] == ADDED) == [f"frame{number}.png" for number in (2, 3, 4)]
    finally:
        api.post(run + "/cancel")
        until(lambda: not inspection._workers, 60)


def test_the_labels_of_the_photos_are_counted_at_each_reading_and_never_stored(tmp_path):
    from fastapi.testclient import TestClient

    from backend.main import create_app
    from backend.tests.test_api_v2 import create, imported
    from backend.tests.test_api_v2_lifecycle import routes_project

    app = create_app(project_dir=str(tmp_path / "projects"))
    api = TestClient(app, headers={"X-Vision-Token": app.state.api_token})
    for task, labels in (("classification", ("OK", "NG")), ("anomaly", ("good", "defect"))):
        pid = create(api, name=task, task=task)
        imported(api, pid, labels=labels)
        project = routes_project(next(app.state.project_dir.glob(f"*-{pid}")))
        counted = store.read_state(project)["photoLabels"]
        assert counted == store.preview_state(project)["photoLabels"]
        assert task == "anomaly" or counted == sorted(labels)
        assert counted == store.metadata(project)[0]["photoLabels"]
        from backend.api.v2 import photo_pages
        with photo_pages.connection(project) as db:
            assert "photoLabels" not in db.execute("select body from meta").fetchone()[0]


def test_unknown_membership_cannot_release_a_pass():
    from backend.api.v2 import classification_gate, designation
    state = dict(activeModelId=MODEL)
    assert classification_gate.unlearned_defect(state, [OLD, CRACK])
    assert designation.pass_criterion(state, MODEL, dict(split="test", defects=100, missed=0))["rule"] == "held"


@pytest.mark.parametrize("task", ["detection", "anomaly"])
def test_photo_labels_do_not_change_other_model_kinds(task):
    from backend.api.v2 import designation
    from backend.tests.drift_seed import WATCH_OFF
    state = dict(activeModelId=MODEL, photoLabels=["찍힘"], **WATCH_OFF)
    criterion = designation.model_criterion(dict(task=task), state, MODEL, dict(split="test", defects=100, missed=0))
    assert criterion["rule"] == "stored_evaluation"
