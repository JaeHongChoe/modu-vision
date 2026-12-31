"""A model that knows neither the good label nor a standing earlier name of it is no sorter (R367), and one that knows more
than one of them passes nothing by any (R368).

The project was set up to say 합격 and 불합격. After such a change of the good label the operating model gave no verdict at
all: nothing passed, no defect was rejected, no photo was in a list, and no page said why. Now each photo goes to a person,
at every door and with one reason. Stand-ins as in ``test_earlier_good_name_by_a_photo_2026_12_26``, whose site this uses."""
from functools import partial
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
from fastapi.testclient import TestClient

from backend.tests.model_fixture import write_model
from backend.tests.test_api_v2 import save_good_label
from backend.api.v2 import decision_records, designation, field_evidence, inspection, routes, store
from backend.engine import patch_runtime
from backend.engine.class_semantics import class_semantics_record
from backend.api.v2.enhancement_options import EnhancementRecipe
from backend.engine.getitune_runtime import Classifier
from backend.tests.test_api_v2 import move_photos, photos
from backend.tests.test_crosscheck_paths import publish, until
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
    save_good_label(place.api, place.base, label).raise_for_status()


def name_taken(place, monkeypatch, name):
    """A label of today takes the earlier name of the good label, on the road of every new label."""
    place.rename(OLD, GOOD)
    with pytest.raises(httpx.HTTPStatusError) as error:
        renamed(place, name)
    assert error.value.response.json()["code"] == "label_name_used"
    earlier_rename(place, SCRATCH, name)
    assert designation.migrate(place.project)


def earlier_rename(place, old, new, *, good=False):
    """What an older version wrote before the name was reserved at the door."""
    with store.transaction(place.project) as state:
        for photo in state["photos"].values():
            if photo["label"] == old:
                photo.update(storageFolder=store.photo_folder(photo), label=new)
        state["labels"] = [new if name == old else name for name in state["labels"]]
        state.setdefault("labelRenames", []).append([old, new])
        if good:
            state.update(normal_label=new, normal_aliases=[old])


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


@pytest.mark.usefixtures("opened_release")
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


# ---------------------------------------------------------------- more than one class of the model stands for the good label

def two_names(place):
    """The model learned "긁힘" as a defect. That label goes, and then the good label gets its name."""
    place.move(CRACK)
    place.api.delete(place.base + "/labels", params=dict(label=SCRATCH)).raise_for_status()
    with pytest.raises(httpx.HTTPStatusError) as error:
        place.rename(OLD, SCRATCH)
    assert error.value.response.json()["code"] == "label_name_used"
    earlier_rename(place, OLD, SCRATCH, good=True)


def defect_name_becomes_good(place, monkeypatch, record):
    place.train(**record(OLD))
    two_names(place)
    return OLD, SCRATCH


def defect_had_an_earlier_name(place, monkeypatch, record, *, gone):
    """On an earlier version a defect came to an earlier name of the good label, a model learned it, and that label went before
    the update: no label of today says that the name was taken."""
    with earlier_version(monkeypatch):
        left_behind(place, OLD)
        place.train(**record(OLD))
        if gone == "deleted":
            taken = [row["id"] for row in photos(place.api, place.project["id"])["items"] if row["label"] == OLD]
            move_photos(place.api, place.project["id"], taken, CRACK).raise_for_status()
            place.api.delete(place.base + "/labels", params=dict(label=OLD))   # a label that stood on photos only is gone already
        else:
            place.rename(OLD, "흠집")
        # Only a project that did not yet log that act still has two candidates after the repair.
        with store.transaction(place.project) as state:
            state["labelRenames"] = [[OLD, GOOD]]
    place.restart()
    return GOOD, OLD


def name_still_taken(place, monkeypatch, record):
    """The state that the repair of a start ends (R363), before that repair."""
    with earlier_version(monkeypatch):
        left_behind(place, OLD)
        place.train(**record(OLD))
    monkeypatch.setattr(designation, "_end_taken_names", lambda project, meta, db: False)
    return GOOD, OLD


@pytest.mark.parametrize("record", [pytest.param(lambda name: dict(passGate=None), id="no pass line"),
                                    pytest.param(lambda name: dict(passGate=dict(cutoff=.5, normalClass=name)), id="pass line")])
@pytest.mark.parametrize("change", [
    pytest.param(defect_name_becomes_good, id="name of a defect"),
    pytest.param(partial(defect_had_an_earlier_name, gone="deleted"), id="deleted before the update"),
    pytest.param(partial(defect_had_an_earlier_name, gone="renamed"), id="renamed before the update"),
    pytest.param(name_still_taken, id="before the repair")])
def test_a_model_with_two_good_classes_passes_nothing(site, monkeypatch, change, record):  # noqa: F811
    place = site(OLD)
    names = change(place, monkeypatch, record)
    state = place.state()
    assert state["activeModelId"] == MODEL
    if change is name_still_taken:
        # Before the repair the reader already excludes the defect. Neither record authorizes the remaining class.
        assert state["normal_aliases"] == [OLD] and store.normal_names(state) == [GOOD]
        assert answers(place, monkeypatch, *names, CRACK) == {
            GOOD: everywhere(*ASKED), OLD: everywhere("NG"), CRACK: everywhere("NG")}
        return
    assert set(names) <= set(store.normal_names(state))
    seen = len(place.runs)
    assert answers(place, monkeypatch, *names, CRACK) == dict.fromkeys([*names, CRACK], everywhere(*ASKED))
    assert {place.api.get(run).json()["mode"] for run in place.runs[seen:]} == {"inspection"}
    card, = place.api.get("/api/v2/home").raise_for_status().json()["items"]
    assert card["automaticPassHeld"] is True


def test_what_a_person_finds_on_such_a_photo_is_no_evidence_for_the_model(site, monkeypatch):  # noqa: F811
    """The model calls a part good, the hold takes that back, and a person says 불합격. That is no defect that the model caught, also
    when a label of today takes the earlier name later and the model has one good class again."""
    place = site(OLD)
    defect_had_an_earlier_name(place, monkeypatch, lambda name: dict(passGate=dict(cutoff=.5, normalClass=GOOD)), gone="renamed")
    monkeypatch.setattr(Classifier, "predict", lambda self, image: (GOOD, .99))
    with store.transaction(place.project) as state:
        state["fieldAuditPercent"] = 100   # each photo is a sample that a person looks at

    def found_by_a_person():
        """The defects that the ledger holds for the model after a person rejected one more photo."""
        sent = place.api.post(f"{place.base}/models/{MODEL}/inspections/upload", files=[("files", ("part.png", place.picture(), "image/png"))])
        run = f"{place.base}/inspections/{sent.raise_for_status().json()['id']}"
        decide(place.api, run, terminal(place.api, run), 1, "NG", 0, visibleMs=700).raise_for_status()
        with decision_records.connection(store.v2_dir(place.project)) as db:
            keys = {key for key, in db.execute("select json_extract(body,'$.fieldAssignment.key') from mes.decisions") if key}
            sums = [field_evidence.summarize(field_evidence.assignments(db, key)) for key in keys]
        return sum(row["caught"] for row in sums), sum(row["missed"] for row in sums)
    assert found_by_a_person() == (0, 0)
    earlier_rename(place, "흠집", OLD)   # the defect takes back the name that the model learned; an unknown one would hold it
    assert designation.migrate(place.project)   # "Fine" is a label of today: the model has one good class
    assert store.normal_names(place.state()) == [GOOD]
    assert found_by_a_person() == (0, 1)   # the same answer of the model on such a part is a miss


def test_a_project_without_a_good_label_counts_its_good_classes_as_before(site, monkeypatch):  # noqa: F811
    """No role policy: the names that the product knows as good, also when a model has two of them."""
    place = site("good")
    place.train()
    path = Path(place.project["models_dir"]) / MODEL / "model_meta.json"
    write_model(path.parent, classes=["good", "ok", CRACK])
    with store.transaction(place.project) as state:
        for key in ("normal_label", "explicit_roles", "variant"):
            state.pop(key, None)
    waits = everywhere("REVIEW", "pass_candidate_held")   # The single photo now asks the same question.
    assert answers(place, monkeypatch, "good", "ok", CRACK) == {"good": waits, "ok": waits, CRACK: everywhere("NG")}


def test_a_record_of_its_own_makes_no_good_class(site, monkeypatch):  # noqa: F811
    place = site(OLD)
    place.train(class_semantics=class_semantics_record([CRACK, SCRATCH, OLD], {OLD: "normal"}))
    never_learned(place, monkeypatch, None)
    assert answers(place, monkeypatch, OLD, CRACK) == {OLD: everywhere(*ASKED), CRACK: everywhere(*ASKED)}


def test_a_live_inspection_goes_on_with_a_person_after_the_change(site, monkeypatch):  # noqa: F811
    place = site(OLD)
    place.train()
    monkeypatch.setattr(Classifier, "predict", lambda self, image: (CRACK, .99))
    sent = place.api.post(f"{place.base}/models/{MODEL}/inspections/watch", json=dict(folder="cam", quietSeconds=.1, publication="rename"))
    run = f"{place.base}/inspections/{sent.raise_for_status().json()['id']}"

    def photo(number):
        publish(place.inbox / f"live-{number}.png", place.picture())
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
        spec = EnhancementRecipe(name="화질 개선", method="realesrnet").resolved()
        path = Path(place.project["models_dir"]) / MODEL / "model_meta.json"
        write_model(path.parent, enhancement=spec, **meta)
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

@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("change", [lambda place, monkeypatch: never_learned(place, monkeypatch, None), lambda place, monkeypatch: two_names(place)],
                         ids=["no good class", "two good classes"])
def test_the_line_refuses_such_a_model(site, monkeypatch, change):  # noqa: F811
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
    change(place, monkeypatch)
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


def without_a_role_policy(place):
    """As a project of an earlier version: nothing says which label is good."""
    with store.transaction(place.project) as state:
        for key in ("normal_label", "explicit_roles", "variant"):
            state.pop(key, None)


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("named", ["good", CRACK])
def test_naming_the_good_label_that_was_in_force_anyway_changes_nothing(site, monkeypatch, named):  # noqa: F811
    """The known name was the good class when the model was evaluated. Naming another one is a change."""
    place = site("good")
    without_a_role_policy(place)
    place.train()
    found = lambda: designation.operating_criterion(place.project, place.state(), MODEL)  # noqa: E731
    before = found()
    assert before["rule"] == "stored_evaluation" and answers(place, monkeypatch, "good") == {"good": everywhere("OK")}

    choose(place, named)

    after = found()
    if named == "good":
        assert (after["rule"], after["facts"]) == ("stored_evaluation", before["facts"])
        assert answers(place, monkeypatch, "good", CRACK) == {"good": everywhere("OK"), CRACK: everywhere("NG")}
    else:
        assert (after["rule"], after["facts"], after["certification"]["reason"]) == ("held", None, "other_criterion")
        assert after["certification"]["notice"] == "평가한 뒤 양품 이름표가 바뀌었습니다. 다시 학습하십시오."
        assert answers(place, monkeypatch, "good", CRACK) == {"good": everywhere("NG"), CRACK: everywhere(*ASKED)}


@pytest.mark.usefixtures("opened_release")
def test_the_start_that_records_the_good_label_in_force_changes_nothing(site, monkeypatch):  # noqa: F811
    """A good/bad project of an earlier version judged by the known name. The update writes that name down."""
    place = site("good")
    without_a_role_policy(place)
    with store.transaction(place.project) as state:
        state["variant"] = "goodbad"
    place.train(passGate=dict(cutoff=.5, normalClass="good"))
    assert store.normal_label(place.state()) is None

    assert designation.migrate(place.project)
    with store.transaction(place.project):
        pass   # The next write of the photos compares again.

    assert store.normal_label(place.state()) == "good"
    found = designation.operating_criterion(place.project, place.state(), MODEL)
    assert (found["rule"], found["facts"]["defects"], found["facts"]["missed"]) == ("stored_evaluation", 44, 0)
    assert answers(place, monkeypatch, "good", CRACK) == {"good": everywhere("OK"), CRACK: everywhere("NG")}


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("good", ["good", OLD])
def test_a_project_without_a_role_policy_keeps_its_fallback(site, monkeypatch, good):  # noqa: F811
    place = site(good)
    without_a_role_policy(place)
    place.train()   # After that: no project loses a role policy that it once had.
    known = good == "good"   # a name that the product knows as good; "Fine" is none
    found = answers(place, monkeypatch, good, CRACK)
    assert found == {good: everywhere("OK" if known else None), CRACK: everywhere("NG" if known else None)}


@pytest.mark.usefixtures("opened_release")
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


@pytest.mark.parametrize("confidence", [.99, 1.])
def test_an_open_policy_cannot_override_the_wrong_recorded_class(site, monkeypatch, confidence):  # noqa: F811
    place = site(OLD)
    name_still_taken(place, monkeypatch, lambda label: dict(passGate=dict(cutoff=.5, normalClass=label)))
    monkeypatch.setattr(Classifier, "predict", lambda self, image: (GOOD, confidence))
    monkeypatch.setattr(routes, "_field_policy", lambda *_: dict(effectiveThreshold=1., reviewAllNormal=False))
    answer = routes._predict_from(None, place.project, MODEL, place.picture(), "part.png", policy_state=place.state(), runtime=None)
    assert (answer["verdict"], answer["reason"]) == ASKED
