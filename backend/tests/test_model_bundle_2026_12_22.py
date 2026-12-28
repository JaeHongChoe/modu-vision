"""An answer rests on one bundle that is read once: the model files, the criterion and the stored evaluation facts.
Each test here fails when one of them is looked up again, or when something that is not known is taken for good."""
import json
from pathlib import Path
import subprocess
import sys

import numpy as np
from PIL import Image
import pytest

from backend.api.v2 import acceleration, localization_gate, model_binding, routes, session_reuse, store
from backend.engine import inspection_session, model_files
from backend.tests.test_api_v2 import create, png, server  # noqa: F401
from backend.tests.test_crosscheck_perf_2026_12_20 import graph
from backend.tests.test_model_binding_2026_12_22 import operating, trained  # noqa: F401
from backend.tests.test_operating_model import _project


def meta(project):
    return store.metadata(project)[0]


def write_model(root, scores=(9, 0)):
    (root / "classifier.onnx").write_bytes(graph(scores).SerializeToString())
    (root / "model_meta.json").write_text(json.dumps(dict(
        classes=["NG", "OK"], input_size=[32, 32], mean=[0] * 3, std=[1] * 3)))


def load_elsewhere(project, model_id):
    """A second process of the product uses the model for the first time, or again."""
    script = """
import json, sys
from backend.api.v2 import model_binding
try:
    print(model_binding.load(json.loads(sys.argv[1]), sys.argv[2]).digest)
except model_binding.Changed as exc:
    print(exc.code)
"""
    known = {key: str(project[key]) for key in ("id", "project_dir", "models_dir", "task")}
    done = subprocess.run([sys.executable, "-c", script, json.dumps(known), model_id], check=True, timeout=90,
                          capture_output=True, text=True)
    return done.stdout.split()[-1]


# ---------------------------------------------------------------- the stored identity decides (D3)

def test_the_process_that_records_second_uses_what_the_first_one_recorded(operating, monkeypatch):
    project, model_id, root = operating
    write_model(root)
    adopt, elsewhere = model_binding._adopt, []

    def other_first(*args):
        write_model(root, (0, 9))
        elsewhere.append(load_elsewhere(project, model_id))
        adopt(*args)

    monkeypatch.setattr(model_binding, "_adopt", other_first)
    used = model_binding.load(project, model_id)
    assert used.digest == elsewhere[0] == meta(project)[model_binding.KEY]["digest"] == model_files.read(root).digest


def test_the_process_that_comes_after_the_record_is_refused_with_other_files(operating):
    project, model_id, root = operating
    write_model(root)
    first = model_binding.load(project, model_id)
    assert load_elsewhere(project, model_id) == first.digest
    write_model(root, (0, 9))
    assert load_elsewhere(project, model_id) == model_binding.REASON
    write_model(root)
    with pytest.raises(model_binding.Changed):  # the stop was recorded by the other process
        model_binding.load(project, model_id)


def test_the_loser_is_refused_when_the_files_are_no_longer_those_of_the_record(operating, monkeypatch):
    project, model_id, root = operating
    write_model(root)
    adopt = model_binding._adopt

    def other_first(*args):
        write_model(root, (0, 9))
        load_elsewhere(project, model_id)
        write_model(root)  # and the first files come back
        adopt(*args)

    monkeypatch.setattr(model_binding, "_adopt", other_first)
    with pytest.raises(model_binding.Changed):
        model_binding.load(project, model_id)


def test_a_record_that_never_settles_gives_no_answer(operating, monkeypatch):
    project, model_id, root = operating
    write_model(root)
    monkeypatch.setattr(model_binding, "_adopt", lambda *_: None)
    with pytest.raises(model_binding.Changed) as refused:
        model_binding.load(project, model_id)
    assert refused.value.code == model_binding.UNCONFIRMED


# ---------------------------------------------------------------- designation without an identity (D5)

def test_a_designation_that_cannot_name_its_files_is_refused_and_stores_nothing(server, operating, monkeypatch):
    project, model_id, root = operating
    with store.transaction(project) as state:
        state["activeModelId"], state["designationHistory"] = None, []
    before = meta(project)
    with monkeypatch.context() as busy:
        busy.setattr(model_files, "read", lambda *_: (_ for _ in ()).throw(OSError("busy")))
        reply = server[1].put(f"/api/v2/projects/{project['id']}/models/{model_id}/active", json=dict(reason="확인"))
    assert reply.status_code == 409 and reply.json()["code"] == "model_files_unreadable"
    assert reply.json()["message"] == "모델 파일을 읽을 수 없어 운영 모델로 지정하지 못했습니다. 다시 시도해 주십시오."
    after = meta(project)
    assert (after["activeModelId"], after["designationHistory"]) == (None, []) and model_binding.KEY not in after
    assert before.get("passRuleRevision") == after.get("passRuleRevision")
    accepted = server[1].put(f"/api/v2/projects/{project['id']}/models/{model_id}/active", json=dict(reason="확인"))
    assert accepted.status_code == 200, accepted.text
    assert meta(project)[model_binding.KEY]["digest"] == model_files.read(root).digest


# ---------------------------------------------------------------- one read for everything (D1, D2, D15)

def test_settings_come_from_the_bundle_in_force_and_from_the_folder_without_one(tmp_path):
    root, other = tmp_path / "m", tmp_path / "other"
    for folder in (root, other):
        folder.mkdir()
        (folder / "model_meta.json").write_text('{"a": 1}')
    files = model_files.read(root)
    (root / "model_meta.json").write_text('{"a": 2}')
    (root / "recipe.json").write_text("{}")
    (other / "model_meta.json").write_text('{"a": 3}')
    with model_files.using(files):
        assert model_files.settings(root / "model_meta.json") == {"a": 1}
        assert model_files.stored(root / "recipe.json") is None  # came later: not part of this answer
        assert model_files.settings(other / "model_meta.json") == {"a": 3}  # another model
        with model_files.using(None):
            assert model_files.bundle(root) is files
        with pytest.raises(FileNotFoundError):
            model_files.settings(root / "recipe.json")
    assert model_files.settings(root / "model_meta.json") == {"a": 2} and model_files.bundle(root) is None


def test_the_answer_for_one_photo_names_the_stop_and_nothing_of_the_changed_model(server, operating):
    _, api = server
    project, model_id, root = operating
    write_model(root)
    model_binding.load(project, model_id)
    write_model(root, (0, 9))
    path = f"/api/v2/projects/{project['id']}/models/{model_id}/predict"
    for explain in ("", "?explain=true"):
        body = api.post(path + explain, files={"file": ("part.png", png(), "image/png")}).json()
        assert (body["verdict"], body["reason"]) == ("REVIEW", model_binding.REASON)
        assert body["prediction"] is None and body["confidence"] is None and not body.get("heatmapUrl")
        assert not body.get("modelFingerprint") and not body.get("processingError")
    assert model_binding.changed_at(meta(project))
    assert api.post(path.replace(model_id, "job_unknown"),
                    files={"file": ("part.png", png(), "image/png")}).status_code == 404


# ---------------------------------------------------------------- the evaluation the location gate reads (D20)

@pytest.fixture
def detector(server, monkeypatch):
    from backend.engine.getitune_detection import Detector
    app, api = server
    project = _project(app, create(api, "위치 근거", "detection"))
    model_id = "job_locations"
    root = Path(project["models_dir"]) / model_id
    root.mkdir(parents=True)
    (root / "detector.onnx").write_bytes(b"fixture")
    (root / "getitune-input.json").write_text("{}")
    (root / "model_meta.json").write_text(json.dumps(dict(confidence=.5, classes=["NG"])))
    with store.transaction(project) as state:
        store.add_job(state, model_id, "training", last_state="done")
        state.update(activeModelId=model_id, review_threshold=None)
    made = []

    def evaluate(self, cutoff=None):
        made.append(cutoff)
        return dict(inclusiveCutoff=True, confidenceThreshold=cutoff, defaultThreshold=.5, mistakes=[],
                    countsComplete=True, truncatedPhotos=0, totalPhotos=1, defectivePhotos=1,
                    photosWithMatchedDefect=1, validationScores=[[True, .95, None]],
                    perClass=dict(NG=dict(found=len(made), missed=0, false=0)), seconds=len(made))

    monkeypatch.setattr(Detector, "evaluate", evaluate)
    return project, model_id, root, made


def found(project, model_id, files, setting=None):
    from backend.engine.getitune_detection import Detector
    with model_files.using(files):
        return Detector(project, model_id).saved_evaluation(setting)["perClass"]


def test_the_evaluation_is_made_before_the_identity_and_never_again_for_the_operating_model(detector):
    from backend.engine.getitune_detection import Detector
    project, model_id, root, made = detector
    files = model_binding.load(project, model_id)
    assert made == [.5] and "detection_evaluation.json" in files.digests
    assert found(project, model_id, files)["NG"]["found"] == 1
    # The file goes away. A page that evaluates the model again shows its result and leaves the folder alone.
    (root / "detection_evaluation.json").unlink()
    assert Detector(project, model_id).saved_evaluation()["perClass"]["NG"]["found"] == 2
    assert not (root / "detection_evaluation.json").exists()
    with pytest.raises(model_binding.Changed):
        model_binding.load(project, model_id)
    # A designation makes it again and names the new one.
    assert "detection_evaluation.json" in model_binding.identity(project, model_id)["files"]


def test_another_threshold_is_evaluated_once_and_its_counts_are_not_read_from_the_folder(detector):
    project, model_id, root, made = detector
    files = model_binding.load(project, model_id)
    assert found(project, model_id, files, .7)["NG"]["found"] == 2 and made == [.5, .7]
    (root / "detection_evaluation_override.json").write_text(json.dumps(dict(
        inclusiveCutoff=True, confidenceThreshold=.7, perClass=dict(NG=dict(found=99, missed=0, false=0)))))
    assert found(project, model_id, files, .7)["NG"]["found"] == 2 and made == [.5, .7]
    assert model_binding.load(project, model_id).digest == files.digest  # and it is no change of the model
    assert found(project, model_id, files, .8)["NG"]["found"] == 3
    with store.transaction(project) as state:
        model_binding.record(state, model_id, dict(digest="other", files={}), "designation")
    assert "thresholdEvaluation" not in meta(project)[model_binding.KEY]


def test_a_detector_that_was_never_evaluated_opens_no_pass(detector, monkeypatch):
    from backend.engine.getitune_detection import Detector
    project, model_id, root, _ = detector
    monkeypatch.setattr(Detector, "evaluate", lambda *_: (_ for _ in ()).throw(FileNotFoundError("photo")))
    files = model_binding.load(project, model_id)
    assert "detection_evaluation.json" not in files.digests
    with model_files.using(files):
        saved = Detector(project, model_id).saved_evaluation()
        assert localization_gate.detection_counts(saved) == {}
        assert not localization_gate.sufficient_localization(localization_gate.detection_counts(saved))


# ---------------------------------------------------------------- a proof that compared something (D6)

def test_defects_are_chosen_first_and_good_photos_keep_their_places():
    kinds = {f"g{n:03}": False for n in range(200)} | {"z": True}
    chosen = session_reuse._chosen(kinds)
    assert len(chosen) == session_reuse.LIMIT and chosen[0] == "z"
    kinds = {f"d{n:03}": True for n in range(300)} | {"good": False, "unlabelled": None}
    chosen = session_reuse._chosen(kinds)
    assert len(chosen) == session_reuse.LIMIT and "good" in chosen and "unlabelled" not in chosen
    assert sorted(session_reuse._chosen({"a": True, "b": None, "c": False})) == ["a", "b", "c"]


def test_a_proof_names_its_photos_and_falls_when_one_changes(operating, monkeypatch, tmp_path):
    project, model_id, root = operating
    write_model(root)
    files = model_binding.load(project, model_id)
    with store.transaction(project) as state:
        state["normal_label"] = "OK"
    photos = {}
    for name, label in (("good", "OK"), ("bad", "NG")):
        path = tmp_path / (name + ".png")
        path.write_bytes(png(10 if label == "OK" else 200))
        photos[name] = dict(label=label, path=path)
    monkeypatch.setattr(acceleration, "_photos", lambda *_: ("test", photos))
    monkeypatch.setattr(store, "photo_path", lambda _, photo: photo["path"])
    assert session_reuse.check(project, model_id) is True
    card = session_reuse.state(project, model_id)
    assert (card["state"], card["photos"], card["defects"], card["goods"]) == ("reused", 2, 1, 1)
    kept = photos["bad"]["path"].read_bytes()
    photos["bad"]["path"].write_bytes(png(201))
    assert not session_reuse.proven(project, model_id, files.digest)
    assert session_reuse.state(project, model_id)["state"] == "insufficient"
    photos["bad"]["path"].write_bytes(kept)
    assert session_reuse.proven(project, model_id, files.digest)
    photos["bad"]["path"].unlink()
    assert not session_reuse.proven(project, model_id, files.digest)


def test_a_proof_of_an_earlier_version_is_none(operating):
    project, model_id, root = operating
    write_model(root)
    files = model_binding.load(project, model_id)
    with acceleration._db(project) as db:
        db.execute("drop table if exists session_reuse")
        db.execute("""create table session_reuse(model text, digest text, environment text, photos integer,
                      differing integer, at text, primary key(model,digest,environment))""")
        db.execute("insert into session_reuse values(?,?,?,4,0,'2026-12-21T00:00:00+00:00')",
                   (model_id, files.digest, session_reuse._environment()))
        db.commit()
    assert not session_reuse.proven(project, model_id, files.digest)
    assert session_reuse.state(project, model_id)["state"] == "unchecked"


# ---------------------------------------------------------------- an approval names every file (D17)

@pytest.mark.parametrize("part", ["model_meta.json", "classifier.onnx"])
def test_an_approval_without_the_complete_list_has_to_be_given_again(operating, monkeypatch, part):
    project, model_id, root = operating
    write_model(root)
    monkeypatch.setattr(inspection_session, "validators", [])
    monkeypatch.setattr(inspection_session, "availability", lambda *_: None)
    record = dict(runtime="openvino", files=acceleration._graph_files(root), versions=inspection_session.versions(),
                  device=inspection_session.device("openvino"))
    held = model_files.read(root).held("classifier.onnx")
    assert inspection_session.record_problem(root, record, held) is None
    assert inspection_session.record_problem(root, record) is None
    record["files"].pop(part)
    for graph_path in (held, None):
        assert inspection_session.record_problem(root, record, graph_path) in ("model_files_changed", "graph_not_checked")


# ---------------------------------------------------------------- a link on the way to a tensor

def external(location):
    """A graph that adds one tensor from another file to its input."""
    from onnx import TensorProto, helper, numpy_helper
    tensor = numpy_helper.from_array(np.full(4, 7, np.float32), "w")
    tensor.ClearField("raw_data")
    tensor.data_location = TensorProto.EXTERNAL
    for key, value in (("location", location), ("offset", "0"), ("length", "16")):
        tensor.external_data.add(key=key, value=value)
    made = helper.make_graph([helper.make_node("Add", ["x", "w"], ["y"])], "g",
                             [helper.make_tensor_value_info("x", TensorProto.FLOAT, [4])],
                             [helper.make_tensor_value_info("y", TensorProto.FLOAT, [4])], [tensor])
    return helper.make_model(made, opset_imports=[helper.make_opsetid("", 17)], ir_version=8).SerializeToString()


@pytest.mark.parametrize("name", ["inner/w.bin", "inner/deep/w.bin", "real/deep/w.bin"])
def test_a_model_with_a_tensor_behind_a_linked_folder_is_refused_as_a_whole(tmp_path, name):
    from backend.api.v2 import inspection_evidence
    root = tmp_path / "model"
    root.mkdir()
    write_model(root)
    (root / "classifier.onnx").write_bytes(external(name))
    outside = tmp_path / "outside"
    (outside / "deep").mkdir(parents=True)
    for folder in (outside, outside / "deep"):
        (folder / "w.bin").write_bytes(np.full(4, 7, np.float32).tobytes())
    link = root / ("real/deep" if name.startswith("real") else "inner")
    link.parent.mkdir(exist_ok=True)
    link.symlink_to(outside / "deep" if name.startswith("real") else outside, target_is_directory=True)
    with pytest.raises(ValueError):
        model_files.read(root)
    assert model_files.fingerprint(root) is None and inspection_evidence.runtime_identity(root) is None
    assert name not in acceleration._graph_files(root)
    link.unlink()
    (root / name).parent.mkdir(parents=True)
    (root / name).write_bytes(np.full(4, 7, np.float32).tobytes())
    assert name in model_files.read(root).digests  # the same model with a folder of its own
    linked = root.with_name("elsewhere")
    linked.symlink_to(root, target_is_directory=True)
    assert model_files.read(linked).digest == model_files.read(root).digest == model_files.fingerprint(root)


# ---------------------------------------------------------------- the stored score map (D19)

@pytest.mark.parametrize("written_with_digest", [True, False])
def test_a_score_map_is_drawn_only_from_the_evaluated_scores(server, tmp_path, written_with_digest):
    import hashlib
    from backend.api.v2 import anomaly_scores
    from backend.api.v2.errors import ApiV2Error
    app, api = server
    project = _project(app, create(api, "점수 지도"))
    row = dict(photoId="p_" + "b" * 32, score=.9)
    path = tmp_path / (row["photoId"] + ".scores.npy")
    scores = np.zeros((8, 8), np.float32)
    scores[1, 1] = .9
    np.save(path, scores)
    if written_with_digest:
        row["scoresDigest"] = hashlib.sha256(path.read_bytes()).hexdigest()
    assert (anomaly_scores.read(project, "m", tmp_path, row) == scores).all()
    moved = np.zeros_like(scores)
    moved[6, 6] = .9  # the same highest score at another place
    for changed in (moved, np.zeros_like(scores)):
        np.save(path, changed)
        with pytest.raises(ApiV2Error) as refused:
            anomaly_scores.read(project, "m", tmp_path, row)
        assert refused.value.message.startswith("지도를 표시할 수 없습니다")
    path.write_bytes(b"cut short")
    with pytest.raises(ApiV2Error):
        anomaly_scores.read(project, "m", tmp_path, row)
    np.save(path, scores)
    assert (anomaly_scores.read(project, "m", tmp_path, row) == scores).all()
