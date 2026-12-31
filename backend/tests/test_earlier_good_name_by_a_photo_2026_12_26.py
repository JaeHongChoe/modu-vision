"""A label that a photo brings into the project is a new label, also when the good label had that name before (R350).

The earlier name is refused at every door. Old projects are repaired at a start or before the first request.
Stand-ins
are the answer of the network, the confirmed defects of the field, and that the model is ready."""
import hashlib
import json
import unicodedata
from contextlib import contextmanager
from pathlib import Path

import pytest
import httpx
from fastapi.testclient import TestClient

from backend.engine import model_files
from backend.tests.evaluation_record import measured_files
from backend.tests.model_fixture import write_model
from backend.api.v2 import designation, field_evidence, inspection, model_manifests, routes, store, verdict
from backend.engine.class_semantics import class_semantics_record
from backend.engine.getitune_runtime import Classifier
from backend.engine.pass_cutoff import learned_good
from backend.tests.test_api_v2 import create, folder_drop, move_photos, photos, png, wait
from backend.tests.test_crosscheck_paths import publish, until
from backend.tests.test_crosscheck_verdict import project_of, terminal
from backend.tests.test_team_server import ORIGIN, PASSWORD, login

OLD, GOOD, SCRATCH, CRACK, MODEL = "Fine", "정상", "긁힘", "균열", "job_after_the_label"
DOORS = ("upload", "folder", "live", "single")


class Site:
    def __init__(self, api, project, inbox, again):
        self.api, self.project, self.inbox, self.again, self.n = api, project, inbox, again, 1000
        self.base, self.runs = f"/api/v2/projects/{project['id']}", []

    def picture(self):
        self.n += 1
        return png(dot=self.n)

    def state(self):
        return store.read_state(self.project)

    def restart(self):
        """The server ends and starts again on the same data."""
        self.api = self.again()

    def rename(self, old, new):
        self.api.patch(self.base + "/labels", params=dict(label=old), json=dict(name=new)).raise_for_status()

    def scratches(self):
        return [row for row in photos(self.api, self.project["id"])["items"] if row["label"] == SCRATCH]

    def move(self, label):
        move_photos(self.api, self.project["id"], [row["id"] for row in self.scratches()], label).raise_for_status()

    def train(self, *, missed=(), **record):
        """The model as a training of now leaves it: its classes are the labels of today, and it finds every defect but the
        first two of the label ``missed``, which it calls good. ``record``: what the model says of itself besides; it names the
        class that is good at that moment, and with two or none of them no class (``pass_cutoff.learned_good``).
        ``passGate=None``: a model from before that record."""
        state = self.state()
        order = sorted(pid for pid, photo in state["photos"].items() if photo["label"])
        truths = [state["photos"][photo]["label"] for photo in order]
        classes = sorted(set(truths))
        answers = list(truths)
        for i in [i for i, truth in enumerate(truths) if truth == missed][:2]:
            answers[i] = GOOD
        pairs = list(zip(truths, answers))
        wrong = [dict(photoId=photo, name=state["photos"][photo]["name"], truth=truth, prediction=answer, confidence=.99)
                 for photo, (truth, answer) in zip(order, pairs) if truth != answer]
        result = dict(split="test", total=len(order), correct=len(order) - len(wrong), mistakes=wrong, usedForSelection=False,
                      evaluatedAt="2026-12-26T00:00:00+00:00",
                      confusion=dict(labels=classes, cells=[[pairs.count((a, b)) for b in classes] for a in classes]),
                      predictionRows=[dict(photoId=photo, name=state["photos"][photo]["name"], truth=truth, prediction=answer,
                                           confidence=.99) for photo, (truth, answer) in zip(order, pairs)])
        good = sorted(verdict.project_normal_classes(store.all_labels(state), state))   # as ``routes._training_request``
        record = dict(dict(passGate=dict(cutoff=verdict.DEFAULT_REVIEW_THRESHOLD, normalClass=learned_good(good))), **record)
        if record["passGate"] is None:
            del record["passGate"]
        root = Path(self.project["models_dir"]) / MODEL
        write_model(root, classes=classes, **record)
        (root / "validation-groups.json").write_text(json.dumps(order), encoding="utf-8")
        (root / "validation_scores.json").write_text(json.dumps([(*pair, .99) for pair in pairs]), encoding="utf-8")
        (root / "validation-scores-upright.json").write_text(json.dumps(dict(
            sha256=hashlib.sha256((root / "validation_scores.json").read_bytes()).hexdigest())), encoding="utf-8")
        result.update(readUpright=True, modelFiles=model_files.fingerprint(root))
        with store.transaction(self.project) as state:
            store.add_job(state, MODEL, "training", last_state="done", evaluation=result, **measured_files(root),
                          splitCounts=dict(train=0, val=0, test=len(order)),
                          manifestDigest=model_manifests.freeze(self.project, state, {}))
            state["activeModelId"] = MODEL

    def doors(self):
        """What each door says of a new photo."""
        return {door: verdict for door, (verdict, _) in self.answers().items()}

    def answers(self):
        """The verdict and the reason of each door."""
        api, model = self.api, f"{self.base}/models/{MODEL}"

        def told(run):
            row, = api.get(run + "/photos").raise_for_status().json()["items"]
            return row["verdict"], row["reasonCode"]

        def finished(sent):
            run = f"{self.base}/inspections/{sent.raise_for_status().json()['id']}"
            terminal(api, run)
            self.runs.append(run)
            return told(run)

        def folder():
            path = self.inbox / "folder.png"
            path.write_bytes(self.picture())
            try:
                return finished(api.post(model + "/inspections/folder", json=dict(folder="cam")))
            finally:
                path.unlink()

        def live():
            sent = api.post(model + "/inspections/watch",
                            json=dict(folder="cam", quietSeconds=.1, publication="rename")).raise_for_status()
            run, path = f"{self.base}/inspections/{sent.json()['id']}", self.inbox / "live.png"
            publish(path, self.picture())
            until(lambda: api.get(run).json().get("processed") == 1, 60)
            answer = told(run)
            api.post(run + "/cancel")
            until(lambda: not inspection._workers, 60)
            path.unlink()
            return answer

        part = lambda: ("part.png", self.picture(), "image/png")  # noqa: E731
        upload = finished(api.post(model + "/inspections/upload", files=[("files", part())]))
        single = api.post(model + "/predict", files=dict(file=part())).raise_for_status().json()
        return dict(zip(DOORS, (upload, folder(), live(), (single["verdict"], single.get("reason")))))


@pytest.fixture
def site(tmp_path, monkeypatch):
    """``build(good)``: a project with this good label, scratches and cracks, and no model yet."""
    from backend.team_server import make_app
    inbox, dist, config = tmp_path / "in", tmp_path / "dist", tmp_path / "folders.json"
    inbox.mkdir()
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("frontend")
    config.write_text(json.dumps(dict(input=dict(cam=str(inbox)), output={})))
    monkeypatch.setenv("MODU_INSPECTION_FOLDERS", str(config))
    monkeypatch.setenv("MODU_INSPECTION_ROOTS", str(inbox))
    monkeypatch.setenv("VISION_AI_STUDIO_USER_DATA_DIR", str(tmp_path / "state"))
    counted = field_evidence.read
    monkeypatch.setattr(field_evidence, "read", lambda db, key: dict(counted(db, key), caught=500))
    monkeypatch.setattr(field_evidence, "excluded_inputs", lambda *a: (set(), set(), True))
    monkeypatch.setattr(field_evidence, "DEFAULT_AUDIT_PERCENT", 0)
    monkeypatch.setattr(routes, "_model", lambda request, project, model_id, *, kind=None, require_files=True:
                        routes.require_model_kind(project, model_id, kind=kind))
    running = []

    def start(*, first=False):
        while running:
            running.pop().__exit__(None, None, None)
        team = make_app(tmp_path / "data", dist, ORIGIN)
        if first:
            team.state.accounts.bootstrap("admin", PASSWORD)
        running.append(TestClient(team, base_url=ORIGIN).__enter__())
        running[0].headers.update(login(running[0], "admin"))
        return running[0]

    api = start(first=True)
    try:
        def build(good, *, listed=True):
            """``listed=False``: the labels stand on the photos only, as in an older project."""
            project = project_of(api.app.state.core, create(api, "이름표"))
            with store.transaction(project) as state:
                for i, label in enumerate([SCRATCH] * 4 + [CRACK] * 40 + [good] * 6):
                    data = png(dot=i)
                    photo = dict(file=f"photo-{i}.png", name=f"photo-{i}.png", label=label, split="test", width=64, height=64,
                                 added_at=1000. + i, revision=1, sha256=hashlib.sha256(data).hexdigest())
                    path = store.photo_path(project, photo)
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_bytes(data)
                    state["photos"][f"p_{i:032x}"] = photo
                state.update(labels=[good, SCRATCH, CRACK] if listed else [], normal_label=good, normal_aliases=[],
                             explicit_roles=True, fieldAuditPercent=0, secondCheckPercent=0)
            made = Site(api, project, inbox, start)
            made.count = counted   # what the product reads of its own evidence
            return made
        yield build
    finally:
        while running:
            running.pop().__exit__(None, None, None)


def one_photo(place, name):
    for row in place.scratches()[:2]:
        place.api.patch(f"{place.base}/photos/{row['id']}", json=dict(label=name, revision=row["revision"])).raise_for_status()


def many_photos(place, name):
    place.move(name)


def folder_read_again(place, name):
    folder = store.photos_dir(place.project) / name
    folder.mkdir()
    for i in range(2):
        (folder / f"found-{i}.png").write_bytes(place.picture())
    before = place.state()
    place.api.post(place.base + "/photos/reindex-preview").raise_for_status()
    assert place.state() == before   # looking first changes nothing
    assert place.api.post(place.base + "/photos/reindex").raise_for_status().json() == dict(indexed=52)


def new_label(place, name):
    place.api.post(place.base + "/labels", json=dict(name=name)).raise_for_status()
    place.move(name)


def renamed(place, name):
    place.rename(SCRATCH, name)


def imported(place, name):
    files, data = folder_drop(labels=(name,), per_label=2, offset=5000)
    job = place.api.post(place.base + "/imports", files=files, data=data).raise_for_status().json()
    assert wait(place.api, place.project["id"], job["id"])["state"] == "done"


BY_A_PHOTO = [one_photo, many_photos, folder_read_again]
AS_BEFORE = [new_label, renamed, imported]   # these three asked already


def asked(state):
    """What says that the good label was asked again: its revision, the revision of the rule, and the exceptions."""
    return (state.get("normalRevision", 0), state.get("passRuleRevision", 0), state.get("autoPassException"),
            [row["reason"] for row in state.get("passCriterionHistory", [])])


@pytest.mark.parametrize("name", [OLD, "FINE"])
@pytest.mark.parametrize("road", [*BY_A_PHOTO, *AS_BEFORE], ids=lambda road: road.__name__)
def test_a_defect_label_that_takes_an_earlier_name_of_the_good_label_is_no_good_label(site, monkeypatch, road, name):
    place = site(OLD)
    place.rename(OLD, GOOD)
    with store.transaction(place.project) as state:
        assert state["normal_aliases"] == [OLD]
        state["autoPassException"] = dict(enabled=True, reason="예외 신청")
    before = place.state()
    with pytest.raises(httpx.HTTPStatusError) as error:
        road(place, name)
    reply = error.value.response
    code = "label_source_name_used" if road in (folder_read_again, imported) else "label_name_used"
    assert (reply.status_code, reply.json()["code"]) == (409, code), reply.text
    assert name in reply.json()["message"]
    if road is folder_read_again:
        again = place.api.post(place.base + "/photos/reindex")
        assert (again.status_code, again.json()["code"]) == (409, code)
    state = place.state()
    assert name not in store.all_labels(state) and store.normal_label(state) == GOOD
    assert state["photos"] == before["photos"] and state["normal_aliases"] == [OLD]
    assert asked(state) == asked(before)


@pytest.mark.parametrize("road", BY_A_PHOTO, ids=lambda road: road.__name__)
def test_a_photo_with_another_new_label_leaves_the_good_label_alone(site, road):
    place = site(OLD)
    place.rename(OLD, GOOD)
    before = asked(place.state())
    road(place, "흠집")
    state = place.state()
    assert "흠집" in store.all_labels(state) and state["normal_aliases"] == [OLD] and asked(state) == before


@pytest.mark.parametrize("listed", [True, False])
def test_a_rename_keeps_the_earlier_names_of_the_good_label(site, listed):
    """A rename moves the photos on the same road; the name that the good label had just now stays its own, also when it looks the
    same as the new one. Photos that come to the good label or leave it change nothing."""
    composed, apart = "양품", unicodedata.normalize("NFD", "양품")
    place = site(composed, listed=listed)
    place.rename(composed, apart)
    assert place.state()["normal_aliases"] == [composed]
    before = asked(place.state())
    place.move(apart)
    state = place.state()
    assert not place.scratches() and state["normal_aliases"] == [composed] and asked(state) == before


# ---------------------------------------------------------------- a project that an earlier version left like this (R363)

@contextmanager
def earlier_version(monkeypatch):
    """Neither the question at a photo, nor the repair of a project that is opened, nor the look at how many good classes a model has
    and which one it learned, nor the comparison of its evaluation with the labels of today."""
    with monkeypatch.context() as earlier:
        from backend.api.v2 import label_names
        earlier.setattr(label_names, "good_aliases", lambda state: state.get("normal_aliases", []))
        earlier.setattr(label_names, "of_others", lambda *args: set())
        earlier.setattr(label_names, "apart", lambda state: frozenset())   # the verdict asks this one since 2026-12-30
        earlier.setattr(designation, "_end_taken_names", lambda project, meta, db: False, raising=False)
        earlier.setattr(model_manifests, "input_change", lambda state, entry: None)
        for module in (verdict, inspection):
            earlier.setattr(module, "one_good_class", lambda state, normal: True, raising=False)
            earlier.setattr(module, "own_good_class", lambda state, normal, metadata: True, raising=False)
        yield


def left_behind(place, name):
    """The good label "Fine" was renamed, and then the photos of a defect came to a label of that name."""
    place.rename(OLD, GOOD)
    with store.transaction(place.project) as state:
        for photo in state["photos"].values():
            if photo["label"] == SCRATCH:
                photo.update(storageFolder=store.photo_folder(photo), label=name)
        assert state["normal_aliases"] == [OLD] and name not in state["labels"]
        state["autoPassException"] = dict(enabled=True, reason="예외 신청")


def said(place, monkeypatch, *names):
    """What the doors say when the model answers with each of these names."""
    found = {}
    for answer in names:
        monkeypatch.setattr(Classifier, "predict", lambda self, image, answer=answer: (answer, .99))
        found[answer] = place.doors()
    return found


RECORDS = {
    "no record of its own": lambda name: dict(passGate=None),
    "roles": lambda name: dict(passGate=None, class_semantics=class_semantics_record([GOOD, name, CRACK], {GOOD: "normal", name: "normal", CRACK: "defect"})),
    "pass line": lambda name: dict(passGate=dict(cutoff=.5, normalClass=name)),
}


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("name, record", [(OLD, "no record of its own"), ("FINE", "no record of its own"), (OLD, "roles"), (OLD, "pass line")])
def test_a_model_trained_in_that_state_passes_nothing_by_the_name_after_a_start(site, monkeypatch, name, record):
    place = site(OLD)
    before = "REVIEW" if record == "pass line" else "OK"   # a pass line learned for two good labels holds both
    with earlier_version(monkeypatch):
        left_behind(place, name)
        place.train(**RECORDS[record](name))
        revision, rule, *_ = asked(place.state())
        assert said(place, monkeypatch, name) == {name: dict.fromkeys(DOORS, before)}
    place.restart()
    state = place.state()
    assert state["normal_aliases"] == [] and store.normal_label(state) == GOOD and state["activeModelId"] == MODEL
    assert state["normalRevision"] == revision + 1 and state["passRuleRevision"] > rule and not state.get("autoPassException")
    told, = [row for row in state["passCriterionHistory"] if row.get("origin") == "upgrade" and "이전 이름" in row["reason"]]
    assert f"‘{OLD}’" in told["reason"] and (told["actor"], told["normalLabel"], told["modelId"]) == ("server", GOOD, MODEL)
    for run in place.runs:   # a pass that was given by the name leaves no more
        row, = place.api.get(run + "/photos").raise_for_status().json()["items"]
        assert row["verdict"] == "REVIEW" and (before == "REVIEW" or row["reasonCode"] == "normal_label_changed"), row
    assert said(place, monkeypatch, GOOD, name) == {GOOD: dict.fromkeys(DOORS, "REVIEW"), name: dict.fromkeys(DOORS, "NG")}   # R373
    place.restart()   # and only once
    assert asked(place.state()) == asked(state)


@pytest.mark.usefixtures("opened_release")
def test_the_defects_that_such_a_model_took_for_good_count_as_missed_after_a_start(site, monkeypatch):
    """Between two good labels no answer was wrong. Now the two are missed defects, and they hold the pass of the good label too."""
    place = site(OLD)
    with earlier_version(monkeypatch):
        left_behind(place, OLD)
        place.train(missed=OLD, passGate=None)
        assert said(place, monkeypatch, GOOD) == {GOOD: dict.fromkeys(DOORS, "OK")}
    place.restart()
    found = designation.operating_criterion(place.project, place.state(), MODEL)
    assert found["rule"] == "held" and found["facts"]["misclassifiedDefects"] == 2
    assert said(place, monkeypatch, GOOD) == {GOOD: dict.fromkeys(DOORS, "REVIEW")}


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("name", [OLD, "FINE"])
def test_a_model_trained_after_the_start_passes_nothing_by_the_name(site, monkeypatch, name):
    place = site(OLD)
    with earlier_version(monkeypatch):
        left_behind(place, name)
    place.restart()
    place.train()
    assert said(place, monkeypatch, GOOD, name) == {GOOD: dict.fromkeys(DOORS, "OK"), name: dict.fromkeys(DOORS, "NG")}


@pytest.mark.usefixtures("opened_release")
def test_a_model_from_before_the_rename_passes_nothing_by_the_name_after_a_start(site, monkeypatch):
    """Its class "Fine" was the good one. The name went to a defect, as when a new label takes it: this model has no good class
    (``test_model_without_the_good_class_2026_12_26``)."""
    place = site(OLD)
    with earlier_version(monkeypatch):
        place.train()
        left_behind(place, OLD)
        assert said(place, monkeypatch, OLD) == {OLD: dict.fromkeys(DOORS, "OK")}
    place.restart()
    for run in place.runs:
        row, = place.api.get(run + "/photos").raise_for_status().json()["items"]
        assert (row["verdict"], row["reasonCode"]) == ("REVIEW", "normal_label_changed")
    assert said(place, monkeypatch, OLD) == {OLD: dict.fromkeys(DOORS, "REVIEW")}
    found = designation.operating_criterion(place.project, place.state(), MODEL)
    assert (found["rule"], found["facts"], found["certification"]["reason"]) == ("held", None, "other_criterion")
    assert found["certification"]["notice"] == "평가한 뒤 사진 4장의 이름표가 바뀌었습니다. 다시 학습하십시오."


def test_a_project_of_an_earlier_version_is_repaired_when_it_is_opened(site, monkeypatch):
    """A project that comes back from an archive while the server runs has no start."""
    place = site(OLD)
    with earlier_version(monkeypatch):
        left_behind(place, OLD)
    designation._repaired.pop(designation._catalogue(place.project)[0], None)  # The archive has a different catalogue.
    place.api.get(place.base).raise_for_status()
    assert place.state()["normal_aliases"] == [] and store.normal_label(place.state()) == GOOD


@pytest.mark.parametrize("listed", ["on photos", "without photos", "only the good label"])
def test_a_start_ends_a_name_only_when_a_label_of_today_has_it(site, listed):
    composed, apart = "양품", unicodedata.normalize("NFD", "양품")
    place = site(composed)
    place.rename(composed, apart)   # the good label looks like its earlier name, and is no other label
    with store.transaction(place.project) as state:
        if listed == "without photos":
            state["labels"].append(composed)
        elif listed == "on photos":
            next(photo for photo in state["photos"].values() if photo["label"] == SCRATCH).update(label=composed)
        assert state["normal_aliases"] == [composed]
    before = asked(place.state())
    kept = listed == "only the good label"
    assert designation.migrate(place.project) is not kept
    state = place.state()
    assert store.normal_label(state) == apart and state["normal_aliases"] == ([composed] if kept else [])
    assert (asked(state) == before) is kept
    assert not designation.migrate(place.project)


# ---------------------------------------------------------------- the good label is deleted (R370)

@pytest.mark.parametrize("again", [OLD, "FINE"])
def test_the_good_role_ends_with_its_label_in_every_spelling(site, again):
    """The photo folder of the good label gets its name in capitals and is read again: the good label is recorded in one spelling
    and stands on the board in the other. It is deleted, and a later label of the name is a new label."""
    place = site(OLD, listed=False)
    # Reindex now folds this spelling into the existing label. Reproduce the earlier catalogue directly.
    with store.transaction(place.project) as state:
        for photo in state["photos"].values():
            if photo["label"] == OLD:
                photo.update(storageFolder=store.photo_folder(photo), label="FINE")
    good = [row["id"] for row in photos(place.api, place.project["id"])["items"] if row["label"] == "FINE"]
    assert len(good) == 6
    move_photos(place.api, place.project["id"], good, CRACK).raise_for_status()
    state = place.state()
    assert state["normal_label"] == OLD and store.normal_label(state) == "FINE"
    revision = state.get("normalRevision", 0)
    place.api.delete(place.base + "/labels", params=dict(label="FINE")).raise_for_status()
    place.api.post(place.base + "/labels", json=dict(name=again)).raise_for_status()
    state = place.state()
    assert again in store.all_labels(state) and store.normal_label(state) is None and store.normal_names(state) is None
    assert state["normalRevision"] == revision + 1
