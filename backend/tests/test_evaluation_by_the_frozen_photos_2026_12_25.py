"""A classification model without a stored evaluation gets one after a move of the server, when its photos are proven
by the frozen manifest of its training. The fingerprint of its receipt cannot prove them there: it holds the path of
the folder and the times of its files. What that fingerprint refuses at an unchanged place stays refused."""
import json
import os
from pathlib import Path
import shutil

from fastapi.testclient import TestClient
import pytest

from backend.api import routes_dataset
from backend.api.v2 import explanations, model_manifests, store
from backend.engine.class_overrides import set_class_override
from backend.engine.dataset_fingerprint import fingerprint_dataset
from backend.engine.dataset_loaders import ClassificationDataset
from backend.engine.training_engine import workspace_scope
from backend.tests.test_api_v2 import create, imported, png
from backend.tests.test_crosscheck_explain_2026_12_20 import JOB, graph
from backend.tests.test_model_identity_after_a_move_2026_12_24 import moved, opened

HIDDEN = dict(include=[dict(kind="rect", points=[[0, 0], [.5, 1]])], outside="mask")


def model_of(root, **changed):
    """A server with a classification model whose training is done and whose evaluation was never stored."""
    from backend.main import create_app

    app = create_app(str(root / "projects"))
    with TestClient(app, headers={"X-Vision-Token": app.state.api_token}) as api:
        pid = create(api, "평가 전 모델")
        imported(api, pid, per_label=6)
    project = opened(root, pid)
    with store.transaction(project) as state:
        state["normal_label"] = "OK"
        store.assign_splits(state)
        photos = {f"{store.photo_folder(p)}/{p['file']}": key for key, p in state["photos"].items()}
        digest = model_manifests.freeze(project, dict(state, **changed), {})
        source = model_manifests.directory(project, digest) / "photos"
        with workspace_scope(project):
            store.write_split_manifest(project, state, source)
            fingerprint = fingerprint_dataset(source, studio_root=routes_dataset.STUDIO_ANNOTATIONS_DIR,
                                              split_manifest=routes_dataset._split_manifest_file(source))
            rows = [[str(path), data.classes[index], split] for split in ("train", "val", "test")   # as a training
                    for data in (ClassificationDataset(source, split=split),) for path, index in data.samples]
        store.add_job(state, JOB, "training", last_state="done", manifestDigest=digest, frozenSource=str(source),
                      photos=photos)
        state["activeModelId"] = JOB
    model = graph(Path(project["models_dir"]) / JOB)
    (model.root / "getitune-input.json").write_text(json.dumps(dict(rows=rows)), encoding="utf-8")
    (model.root / "job_receipt.json").write_text(json.dumps(dict(
        job_id=JOB, status="completed", task="classification", output_dir=str(model.root),
        source_dataset_path=str(source), dataset_fingerprint=fingerprint)), encoding="utf-8")
    return pid


def asked(root, pid, monkeypatch):
    """What the results page is answered, and the evaluation that is stored then."""
    from backend.main import create_app

    monkeypatch.setattr(explanations.routes, "_job_view", lambda *args, **kwargs: {"state": "done"})
    app = create_app(str(root / "projects"))
    with TestClient(app, headers={"X-Vision-Token": app.state.api_token}) as api:
        answer = api.get(f"/api/v2/projects/{pid}/models/{JOB}/results")
    return answer, store.job_entry(opened(root, pid), JOB).get("evaluation")


def without_time(evaluation):
    return {key: value for key, value in evaluation.items() if key != "evaluatedAt"}


@pytest.fixture
def place(tmp_path):
    """Makes the server, and moves it: the old folder is there again with other photos."""
    def make(where, **changed):
        root = tmp_path / "server"
        root.mkdir()
        pid = model_of(root, **changed)
        if where == "the same place":
            return root, pid
        target = tmp_path / "moved"
        moved(root, target, "today")
        shutil.copytree(tmp_path / "taken away", root)
        for path in root.glob("projects/*/v2/**/*.png"):
            path.unlink()   # not written over: a photo can be a second name of its original
            path.write_bytes(png(shade=1))
        return target, pid
    return make


def frozen(project):
    """The folder of the frozen photos, and one photo each of the training and of the evaluation."""
    entry = store.job_entry(project, JOB)
    photos = model_manifests.read(project, entry["manifestDigest"])["state"]["photos"].values()
    source = model_manifests.directory(project, entry["manifestDigest"]) / "photos"
    one = {p["split"]: source / store.photo_folder(p) / p["file"] for p in photos if p["label"] == "OK"}
    return source, one


def split_file(project, source):
    with workspace_scope(project):
        return routes_dataset._split_manifest_file(source)


def replaced(path, data):
    path.unlink()
    path.write_bytes(data)


def one_byte(path):
    data = bytearray(path.read_bytes())
    data[-1] ^= 1
    replaced(path, bytes(data))


def other_split(project, source, one):
    path = split_file(project, source)
    value = json.loads(path.read_bytes())
    name = one["val"].relative_to(source).as_posix()
    assert value["assignments"][name] == "val"
    value["assignments"][name] = "train"
    path.write_text(json.dumps(value), encoding="utf-8")


def other_class_on_top(project, source, one):
    with workspace_scope(project):
        set_class_override(Path(project["project_dir"]), source, one["val"], "NG", "작업자", "OK")


def folder_of_the_other(source, one):
    other, = (folder for folder in source.iterdir() if folder.is_dir() and folder != one["val"].parent)
    return other


def new_class(project, source, one):
    (source / "긁힘").mkdir()
    (source / "긁힘" / "1.png").write_bytes(png(shade=9))


def other_classes_of_the_model(project, source, one):
    path = Path(project["models_dir"]) / JOB / "model_meta.json"
    path.write_text(json.dumps(dict(json.loads(path.read_bytes()), classes=["OK", "긁힘"])), encoding="utf-8")


# What the fingerprint refuses -> the code of the answer. "named": the answer names the photo.
CHANGES = {
    "an evaluated photo changed": (lambda project, source, one: one_byte(one["val"]), "named"),
    "a training photo changed": (lambda project, source, one: one_byte(one["train"]), "named"),
    "a photo removed": (lambda project, source, one: one["train"].unlink(), "named"),
    "a label changed: the photo lies with another class": (
        lambda project, source, one: one["val"].rename(folder_of_the_other(source, one) / "moved.png"), "named"),
    "a label changed: a class chosen for the photo": (other_class_on_top, "model_stale"),
    "a photo added": (lambda project, source, one: (one["val"].parent / "new.png").write_bytes(png(shade=9)),
                      "model_stale"),
    "a class added": (new_class, "model_stale"),
    "a label file added": (lambda project, source, one: (one["val"].parent / "new.txt").write_text("1"), "model_stale"),
    "the split changed": (other_split, "model_stale"),
    "the split removed": (lambda project, source, one: split_file(project, source).unlink(), "model_stale"),
}
PLACES = ("the same place", "after a move")


@pytest.mark.parametrize("change", CHANGES)
@pytest.mark.parametrize("where", PLACES)
def test_what_the_fingerprint_refuses_stays_refused(place, monkeypatch, where, change):
    root, pid = place(where)
    project = opened(root, pid)
    source, one = frozen(project)
    apply, code = CHANGES[change]
    apply(project, source, one)
    answer, stored = asked(root, pid, monkeypatch)
    assert answer.status_code == 409 and stored is None, answer.text
    said = answer.json()
    if code == "named":
        photo = one["train" if "training" in change or "removed" in change else "val"].name
        assert said["code"] == "photo_integrity" and said["details"] == dict(evaluationPhoto=photo, changed="photo")
        assert photo in said["message"] and "학습 이후" in said["message"] and "다시 학습하십시오." in said["message"]
    else:
        assert (said["code"], said["message"]) == ("model_stale", "학습 이후 데이터가 바뀌었습니다.")


def test_a_move_gives_the_evaluation_of_the_unmoved_server(place, tmp_path, monkeypatch):
    root, pid = place("the same place")
    answer, before = asked(root, pid, monkeypatch)
    assert answer.status_code == 200 and before["total"], answer.text
    with store.edit_job(opened(root, pid), JOB) as job:
        del job["evaluation"], job["frozenResults"]
    moved(root, tmp_path / "moved", "today")
    answer, after = asked(tmp_path / "moved", pid, monkeypatch)
    assert answer.status_code == 200, answer.text
    assert without_time(after) == without_time(before)


def test_other_times_of_the_same_files_are_no_change(place, monkeypatch):
    """The only thing the fingerprint refuses at an unchanged place that is answered now: a restore is just that."""
    root, pid = place("the same place")
    for path in frozen(opened(root, pid))[0].rglob("*.png"):
        os.utime(path, (1, 1))
    answer, stored = asked(root, pid, monkeypatch)
    assert answer.status_code == 200 and stored["total"], answer.text


def no_manifest(project):
    with store.edit_job(project, JOB) as job:
        del job["manifestDigest"]


def only_for_choosing(project):
    with store.edit_job(project, JOB) as job:
        job["validationOnly"] = True


def receipt(**changed):
    def change(project):
        path = Path(project["models_dir"]) / JOB / "job_receipt.json"
        path.write_text(json.dumps(dict(json.loads(path.read_bytes()), **changed)), encoding="utf-8")
    return change


@pytest.mark.parametrize("change,code", [
    (no_manifest, "model_stale"), (receipt(source_dataset_path="/elsewhere/photos"), "model_stale"),
    (receipt(source_dataset_path=f"/elsewhere/v2/manifests/{'0' * 64}/photos"), "model_stale"),
    (receipt(dataset_fingerprint=None), "model_stale"), (receipt(status="failed"), "model_stale"),
    (lambda project: other_classes_of_the_model(project, None, None), "model_stale"),
    (only_for_choosing, "validation_only_candidate"),
], ids=["no manifest", "another folder", "another manifest", "no fingerprint", "not completed", "other classes",
        "a candidate"])
def test_what_is_not_proven_keeps_the_check_of_before(place, monkeypatch, change, code):
    root, pid = place("after a move")
    change(opened(root, pid))
    answer, stored = asked(root, pid, monkeypatch)
    assert (answer.status_code, answer.json()["code"], stored) == (409, code, None), answer.text
