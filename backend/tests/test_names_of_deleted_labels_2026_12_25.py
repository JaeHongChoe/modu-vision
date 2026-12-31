"""The names of a deleted label stay its own, also after another label took the name it was deleted under (R305).

A project of an earlier version has two labels that look the same: the approved one and a defect class. The model finds
all 40 cracks and called two of the ten photos of the twin good. Two people settled the two photos, so only the stored
answers still say it. Each case ends with the criterion and with a photo at every door: upload, named folder, live, the
line by both addresses and the single photo. Stand-ins are the answer of the network, the confirmed defects of the field,
and that the model is ready."""
import hashlib
import json
import unicodedata
from collections import Counter
from pathlib import Path

from backend.tests.test_api_v2 import seen
import pytest
from fastapi.testclient import TestClient

from backend.api.v2 import (designation, field_evidence, inspection, label_names, missed_evidence, model_manifests, routes,
                            store, verdict)
from backend.tests.stored_answers import classified
from backend.tests.model_fixture import write_model
from backend.engine import model_files
from backend.tests.test_api_v2 import create, move_photos, photos, png
from backend.tests.test_crosscheck_paths import publish, until
from backend.tests.test_crosscheck_verdict import project_of, terminal
from backend.tests.test_team_server import ORIGIN, PASSWORD, login

NFC, NFD = "양품", unicodedata.normalize("NFD", "양품")
PAIRS = [pytest.param(NFC, NFD, id="approved composed"), pytest.param(NFD, NFC, id="approved decomposed")]
CRACK, MODEL, DOORS = "균열", "job_deleted_twin", ("upload", "folder", "live", "line", "line by number", "single")
HELD, PASSES = dict.fromkeys(DOORS, "REVIEW"), dict.fromkeys(DOORS, "OK")


def evaluated_classifier(root, meta, answers, result):
    """Record the validation scores and the files used for this evaluation, also after retraining."""
    write_model(root, **meta)
    data = json.dumps(answers).encode()
    (root / "validation_scores.json").write_bytes(data)
    (root / "validation-scores-upright.json").write_text(json.dumps(dict(sha256=hashlib.sha256(data).hexdigest())))
    result.update(readUpright=True, modelFiles=model_files.fingerprint(root))


class Site:
    def __init__(self, api, project, inbox, base):
        self.api, self.project, self.inbox, self.base, self.n = api, project, inbox, base, 1000

    def picture(self):
        self.n += 1
        return png(dot=self.n)

    def rename(self, old, new):
        return self.api.patch(self.base + "/labels", params=dict(label=old), json=dict(name=new))

    def move_to_crack(self, label):
        ids = [row["id"] for row in photos(self.api, self.project["id"])["items"] if row["label"] == label]
        move_photos(self.api, self.project["id"], ids, CRACK).raise_for_status()
        return ids

    def settle(self, ids):
        """Two people confirm the photos."""
        with store.transaction(self.project) as state:
            for photo in ids:
                missed_evidence.agree(state, "settled", photo, state["photos"][photo], f"r-{photo[-4:]}", "first", "second")
        assert not missed_evidence.load(self.project, store.read_state(self.project)).unsettled()

    def delete(self, label):
        self.api.delete(self.base + "/labels", params=dict(label=label)).raise_for_status()

    def rule(self):
        """The rule, and how many defects the stored answers call good."""
        found = designation.operating_criterion(self.project, store.read_state(self.project), MODEL)
        return found["rule"], found["facts"] and found["facts"]["misclassifiedDefects"]

    def assert_changed(self, notice):
        found = designation.operating_criterion(self.project, store.read_state(self.project), MODEL)
        assert (found["rule"], found["facts"]) == ("held", None)
        assert found["certification"]["reason"] == "other_criterion"
        assert found["certification"]["notice"] == notice + " 다시 학습하십시오."

    def counted_good(self, *classes):
        return verdict.project_normal_classes(classes, store.read_state(self.project))

    def doors(self):
        """What each door says of a photo that the network calls good."""
        return {door: verdict for door, (verdict, _) in self.answers().items()}

    def answers(self):
        """The verdict and the reason of each door, or the refusal of a door that takes no photo for this model."""
        api, model, names = self.api, f"{self.base}/models/{MODEL}", dict(재검="REVIEW", 합격="OK", 불합격="NG")
        refusal = lambda sent: ("refused", sent.json()["code"])  # noqa: E731

        def told(run):
            row, = api.get(run + "/photos").raise_for_status().json()["items"]
            return row["verdict"], row.get("reason")

        def finished(sent):
            run = f"{self.base}/inspections/{sent.raise_for_status().json()['id']}"
            terminal(api, run)
            return told(run)

        def folder():
            path = self.inbox / "folder.png"
            path.write_bytes(self.picture())
            try:
                return finished(api.post(model + "/inspections/folder", json=dict(folder="cam")))
            finally:
                path.unlink()

        def live():
            sent = api.post(model + "/inspections/watch", json=dict(folder="cam", quietSeconds=.1, publication="rename"))
            if sent.status_code == 409:
                return refusal(sent)
            run, path = f"{self.base}/inspections/{sent.raise_for_status().json()['id']}", self.inbox / "live.png"
            publish(path, self.picture())
            until(lambda: api.get(run).json().get("processed") == 1, 60)
            answer = told(run)
            api.post(run + "/cancel")
            until(lambda: not inspection._workers, 60)
            path.unlink()
            return answer

        key = api.post(self.base + "/inference-keys", json=dict(name="라인")).raise_for_status().json()["key"]

        def line(address):
            sent = api.line().post(f"{self.base}/models/{address}/infer", files=dict(file=("part.png", self.picture(), "image/png")),
                                   headers=dict(Authorization="Bearer " + key))
            if sent.status_code == 409:
                return refusal(sent)
            answer = sent.raise_for_status().json()
            return names[answer["verdict"]], answer["reasons"][0]

        def single():
            sent = api.post(model + "/predict", files=dict(file=("part.png", self.picture(), "image/png")))
            answer = sent.raise_for_status().json()
            return answer["verdict"], answer.get("reason")

        upload = finished(api.post(model + "/inspections/upload", files=[("files", ("part.png", self.picture(), "image/png"))]))
        return dict(zip(DOORS, (upload, folder(), live(), line("operating"), line(MODEL), single())))


@pytest.fixture
def site(tmp_path, monkeypatch, line_passes):
    """``build(good, twin)``: the finished project with the model in operation."""
    from backend.engine.getitune_runtime import Classifier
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
    team = make_app(tmp_path / "data", dist, ORIGIN)
    team.state.accounts.bootstrap("admin", PASSWORD)
    with TestClient(team, base_url=ORIGIN) as api:
        api.headers.update(login(api, "admin"))
        api.line = lambda: TestClient(team, base_url=ORIGIN)

        def build(good, twin, *, missed=2, renamed=None, pass_line=True):
            """``renamed``: the twin was called this already when the model was evaluated."""
            pid = create(api, "옛 프로젝트")
            project = project_of(team.state.core, pid)
            kinds, now = [twin] * 10 + [CRACK] * 40 + [good] * 6, renamed or twin
            with store.transaction(project) as state:
                for i, label in enumerate(kinds):
                    data = png(dot=i)
                    photo = dict(file=f"photo-{i}.png", name=f"photo-{i}.png", label=label, split="test", width=64, height=64,
                                 added_at=1000. + i, revision=1, sha256=hashlib.sha256(data).hexdigest())
                    path = store.photo_path(project, photo)
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_bytes(data)
                    state["photos"][f"p_{i:032x}"] = photo
                state.update(labels=[good, twin, CRACK], normal_label=good, normal_aliases=[], explicit_roles=True,
                             fieldAuditPercent=0, secondCheckPercent=0)
                state.pop("labelRenames", None)
            place = Site(api, project, inbox, f"/api/v2/projects/{pid}")
            if renamed:
                place.rename(twin, renamed).raise_for_status()
            classes = [good, now, CRACK]
            truths = [now if label == twin else label for label in kinds]
            answers = [(truth, good if i < missed else truth, .99) for i, truth in enumerate(truths)]
            table = Counter((truth, said) for truth, said, _ in answers)
            result = classified(classes, [[table[truth, said] for said in classes] for truth in classes])
            wrong = [row for row in answers if row[0] != row[1]]
            assert len(result["mistakes"]) == len(wrong)
            for i, row in enumerate(result["mistakes"]):
                row.update(photoId=f"p_{i:032x}", name=f"photo-{i}.png")
            result.update(usedForSelection=False, evaluatedAt="2026-12-12T00:00:00+00:00", predictionRows=[
                dict(photoId=f"p_{i:032x}", name=f"photo-{i}.png", truth=truth, prediction=said, confidence=score)
                for i, (truth, said, score) in enumerate(answers)])
            root = Path(project["models_dir"]) / MODEL
            root.mkdir(parents=True)
            meta = dict(classes=classes)
            if pass_line:
                meta["passGate"] = dict(cutoff=.9, normalClass=good)
            evaluated_classifier(root, meta, answers, result)
            with store.transaction(project) as state:
                store.add_job(state, MODEL, "training", last_state="done", evaluation=result,
                              splitCounts=dict(train=0, val=0, test=len(kinds)),
                              manifestDigest=model_manifests.freeze(project, state, {}))
                state["activeModelId"] = MODEL
            api.get(f"{place.base}/models/{MODEL}/results").raise_for_status()
            monkeypatch.setattr(Classifier, "predict", lambda self, image: (good, .99))
            return place

        yield build
        until(lambda: not inspection._workers, 30)


def refused(reply):
    assert (reply.status_code, reply.json()["code"]) == (409, "label_name_used"), reply.text


@pytest.mark.usefixtures("opened_release")
def test_the_same_model_without_a_miss_passes_at_every_door(site):
    """What the other cases would show if the stored answers for the twin counted as good ones."""
    place = site(NFC, NFD, missed=0)

    assert place.rule() == ("stored_evaluation", 0) and place.doors() == PASSES


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("way", [["x"], ["x", "y"]], ids=["by one name", "by two names"])
@pytest.mark.parametrize("good, twin", PAIRS)
def test_the_name_of_a_deleted_twin_is_not_free_by_way_of_its_last_one(site, good, twin, way):
    place = site(good, twin)
    assert place.rule() == ("held", 2)
    for old, new in zip([twin, *way], way):
        place.rename(old, new).raise_for_status()
    # Renaming the defect twin changes none of the six good photos.
    assert place.rule() == ("held", 2)
    place.settle(place.move_to_crack(way[-1])[:2])
    place.delete(way[-1])
    place.rename(good, way[-1]).raise_for_status()  # No record knows this name. The label may have it.

    refused(place.rename(way[-1], twin))
    for name in way[:-1]:
        place.rename(way[-1], name).raise_for_status()
        refused(place.rename(name, twin))
    refused(place.api.post(place.base + "/labels", json=dict(name=twin)))

    assert place.counted_good(good, twin, CRACK) == {good}
    place.assert_changed("평가한 뒤 사진 10장의 이름표가 바뀌었습니다.")
    assert place.doors() == HELD


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("good, twin", PAIRS)
def test_the_last_name_of_a_deleted_twin_is_its_own_where_an_evaluation_knows_it(site, good, twin):
    place = site(good, twin, renamed="x")
    place.settle(place.move_to_crack("x")[:2])
    place.delete("x")

    refused(place.rename(good, "x"))
    refused(place.rename(good, twin))

    assert place.counted_good(good, "x", CRACK) == {good}
    place.assert_changed("평가한 뒤 사진 10장의 이름표가 바뀌었습니다.")
    assert place.doors() == HELD


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("chosen", ["twin", "crack"])
def test_another_good_label_makes_no_good_answer_of_an_old_one(site, chosen):
    """The good label can be changed after an evaluation (``PATCH /projects/{id}``), once no two labels look the same. An
    answer that said the old good label is no pass then, neither a stored one nor one of today."""
    place = site(NFC, NFD)
    choose = lambda label, **told: place.api.patch(place.base, headers=seen(place.api, place.base), json=dict(normalLabel=label, **told))  # noqa: E731
    asked = choose(CRACK)
    assert (asked.status_code, asked.json()["code"]) == (422, "ambiguous_label")
    place.rename(NFD, "x").raise_for_status()
    assert place.rule() == ("held", 2)

    if chosen == "twin":
        asked = choose("x")
        assert (asked.status_code, asked.json()["code"], asked.json()["details"]["unsettledMisses"]) == (409, "good_label_waiting", 2)
        choose("x", unsettledMisses=2).raise_for_status()
    else:
        choose(CRACK).raise_for_status()

    assert place.counted_good(NFC, NFD, CRACK) == {NFD if chosen == "twin" else CRACK}
    place.assert_changed("평가한 뒤 양품 이름표가 바뀌었습니다.")
    assert place.doors() == dict.fromkeys(DOORS, "NG")  # The network still says the old good label.
    assert len(missed_evidence.load(place.project, store.read_state(place.project)).unsettled()) == 2


def test_the_history_keeps_the_names_of_a_deleted_label_apart():
    log = [["a", "x"], ["x", None], ["b", "x"]]
    assert label_names.history(dict(labelRenames=log)) == ({"x": ["b"]}, set(), [["a"]])
    assert label_names.history(dict(labelRenames=[*log, ["x", "y"], [None, "x"]])) == ({"y": ["b"], "x": []}, set(), [["a"]])
    state = dict(labels=["x", "crack"], photos={}, labelRenames=log, normal_label="x")
    assert label_names.names_of(state, "x") == ["x", "b"] and label_names.present(state, "a") == "a"
    assert "a" in label_names.theirs(state, "x") and "a" in label_names.theirs(state)
