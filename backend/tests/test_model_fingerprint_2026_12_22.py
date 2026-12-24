"""One answer to "is this still the model I noted earlier?". The assistant's cards, the maps of an inspection and the
upgrade comparison ask ``model_binding.fingerprint`` and ``matches``, or ``model_files.fingerprint`` without a project."""
import os
import subprocess
import sys
import time

import pytest

from backend.api.v2 import model_binding
from backend.engine import model_files

MODEL = "job_a"


def graph(external):
    """What an ONNX graph says about one tensor that it keeps in another file."""
    name = external.encode()
    return b"graph \x0a\x08location\x12" + bytes([len(name)]) + name


@pytest.fixture
def model(tmp_path):
    root = tmp_path / MODEL
    root.mkdir()
    (root / "classifier.onnx").write_bytes(graph("numbers"))
    (root / "numbers").write_bytes(b"0123")
    (root / "model_meta.json").write_text('{"classes": ["OK", "NG"]}')
    return dict(models_dir=str(tmp_path)), root


@pytest.fixture
def reads(monkeypatch):
    """How many files were read to be hashed."""
    count = []
    original = model_files.hashlib.file_digest

    class Counted:
        sha256 = staticmethod(model_files.hashlib.sha256)

        @staticmethod
        def file_digest(*args):
            count.append(args)
            return original(*args)

    monkeypatch.setattr(model_files, "hashlib", Counted)
    return count


def test_a_noted_model_has_the_identity_that_judging_records(model):
    project, root = model
    noted = model_binding.fingerprint(project, MODEL)
    assert noted == model_files.read(root).digest == model_files.fingerprint(root)
    assert model_binding.matches(project, MODEL, noted)
    # Neither results, nor pictures drawn into the folder, nor times are the model.
    (root / "results.json").write_text("{}")
    (root / "heatmaps").mkdir()
    (root / "heatmaps" / "a.png").write_bytes(b"x")
    os.utime(root / "classifier.onnx", (1, 1))
    assert model_binding.matches(project, MODEL, noted)


@pytest.mark.parametrize("name", ["classifier.onnx", "numbers", "model_meta.json"])
def test_other_bytes_are_another_model_even_under_the_same_size_and_time(model, monkeypatch, name):
    project, root = model
    # Keep the digests, as for a model that was written long ago. Not 0: two writes within one tick of the file
    # system's clock share a change time, which is what the waiting time is for.
    monkeypatch.setattr(model_files, "SETTLED_NS", 50_000_000)
    time.sleep(.1)
    path = root / name
    before, kept = path.stat(), path.read_bytes()
    noted = model_binding.fingerprint(project, MODEL)
    path.write_bytes(kept[:-1] + bytes([kept[-1] ^ 1]))
    os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns))
    assert path.stat().st_size == before.st_size and path.stat().st_mtime_ns == before.st_mtime_ns
    assert not model_binding.matches(project, MODEL, noted)
    path.write_bytes(kept)
    assert model_binding.matches(project, MODEL, noted)


def test_an_added_or_missing_weight_file_is_another_model(model):
    project, root = model
    noted = model_binding.fingerprint(project, MODEL)
    (root / "classifier-cam.onnx").write_bytes(b"other")
    assert not model_binding.matches(project, MODEL, noted)
    (root / "classifier-cam.onnx").unlink()
    (root / "numbers").unlink()
    assert not model_binding.matches(project, MODEL, noted)


def test_the_recipe_of_a_text_reader_is_its_model(tmp_path):
    """A reader without fitted weights has no weight file. Its rules and cutoffs decide what passes."""
    project = dict(models_dir=str(tmp_path))
    root = tmp_path / MODEL
    root.mkdir()
    (root / "model_meta.json").write_text("{}")
    assert model_binding.fingerprint(project, MODEL) is None
    (root / "recipe.json").write_text('{"threshold": 0.9}')
    noted = model_binding.fingerprint(project, MODEL)
    assert noted == model_files.read(root).digest
    (root / "recipe.json").write_text('{"threshold": 0.1}')
    assert not model_binding.matches(project, MODEL, noted)


def test_an_unknown_identity_is_never_the_same(model, tmp_path):
    project, root = model
    assert model_binding.fingerprint(project, "job_none") is None
    assert not model_binding.matches(project, "job_none", model_binding.fingerprint(project, "job_none"))
    assert not model_binding.matches(project, MODEL, None) and not model_binding.matches(project, MODEL, "")
    noted = model_binding.fingerprint(project, MODEL)
    target = tmp_path / "elsewhere"
    target.write_bytes((root / "classifier.onnx").read_bytes())
    (root / "classifier.onnx").unlink()
    (root / "classifier.onnx").symlink_to(target)
    assert model_binding.fingerprint(project, MODEL) is None and not model_binding.matches(project, MODEL, noted)


def test_a_model_that_is_being_replaced_is_not_the_same(model, monkeypatch):
    project, root = model
    noted = model_binding.fingerprint(project, MODEL)
    original = model_files.file_digest

    def replaced_meanwhile(path):
        digest = original(path)
        if path.name == "classifier.onnx":  # hashed already when the new one takes its place
            (root / "next").write_bytes(b"new graph")
            os.replace(root / "next", path)
        return digest

    with monkeypatch.context() as patch:
        patch.setattr(model_files, "file_digest", replaced_meanwhile)
        assert model_binding.fingerprint(project, MODEL) is None
        assert not model_binding.matches(project, MODEL, noted)
    # Between two files of a replacement: the new graph beside the old settings is neither the old nor the new model.
    half = model_binding.fingerprint(project, MODEL)
    assert half and half != noted
    (root / "model_meta.json").write_text('{"classes": ["NG", "OK"]}')
    assert model_binding.fingerprint(project, MODEL) not in (half, noted)


def test_a_settled_model_is_read_once_and_a_fresh_file_every_time(model, reads, monkeypatch):
    project, _ = model
    noted = model_binding.fingerprint(project, MODEL)
    assert len(reads) == 3
    assert model_binding.matches(project, MODEL, noted) and len(reads) == 6  # written within the last seconds
    monkeypatch.setattr(model_files, "SETTLED_NS", 0)
    assert model_binding.matches(project, MODEL, noted) and len(reads) == 9
    for _ in range(5):
        assert model_binding.matches(project, MODEL, noted)
    assert len(reads) == 9


def test_asking_writes_nothing(model):
    project, root = model  # a project without a record: a write to it would fail
    before = {path: (path.stat().st_mtime_ns, path.read_bytes()) for path in root.rglob("*")}
    assert model_binding.matches(project, MODEL, model_binding.fingerprint(project, MODEL))
    assert {path: (path.stat().st_mtime_ns, path.read_bytes()) for path in root.rglob("*")} == before


def test_the_upgrade_comparison_can_load_the_file_by_itself(model):
    """It runs beside the code of an older release, so nothing of the product or its packages may be needed."""
    _, root = model
    code = ("import runpy, sys; "
            "print(runpy.run_path(sys.argv[1])['fingerprint'](sys.argv[2]))")
    out = subprocess.run([sys.executable, "-I", "-S", "-c", code, model_files.__file__, str(root)],
                         capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stderr
    assert out.stdout.strip() == model_files.fingerprint(root)


def test_every_caller_reports_one_reason():
    from backend.api.v2 import decision_reasons
    assert model_binding.REASON == model_binding.Changed().code == "model_files_changed"
    assert "model_files_changed" in str(vars(decision_reasons))


@pytest.fixture
def judged(model):
    """The project's state and the record of a pass that the operating model gave just now."""
    project, root = model
    digest = model_binding.fingerprint(project, MODEL)
    state = dict(activeModelId=MODEL, designationHistory=[dict(modelId=MODEL)])
    model_binding.record(state, MODEL, dict(digest=digest, files={}), "designation")
    return state, dict(modelId=MODEL, modelFingerprint=digest, designationRevision=1), digest


def test_a_stored_pass_stands_while_the_model_is_the_one_that_judged(model, judged, reads):
    state, record, digest = judged
    assert model_binding.pass_stop(state, record, model_binding.fingerprint(model[0], MODEL)) is None
    with pytest.raises(TypeError):  # a caller of an earlier version does not go on without the question
        model_binding.pass_stop(state, record)
    count = len(reads)
    model_binding.pass_stop(state, record, digest)
    assert len(reads) == count  # the answer itself reads nothing


@pytest.mark.parametrize("name", ["classifier.onnx", "numbers", "model_meta.json"])
def test_a_stored_pass_stops_when_a_model_file_was_replaced(model, judged, name):
    state, record, _ = judged
    (model[1] / name).write_bytes(graph("numbers") + b" other" if name.endswith(".onnx") else b"9999")
    assert model_binding.pass_stop(state, record, model_binding.fingerprint(model[0], MODEL)) == model_binding.REASON


def test_a_stored_pass_stops_on_every_other_difference_and_on_everything_unknown(judged):
    state, record, digest = judged

    def stop(changes=(), current=digest, **values):
        return model_binding.pass_stop({**state, **dict(changes)}, {**record, **values}, current)

    files = state[model_binding.KEY]
    assert stop() is None
    # Found to differ earlier: the old files may be back, a manager has not designated them again.
    assert stop({model_binding.KEY: dict(files, changedAt="2026-12-22T00:00:00+00:00")}) == model_binding.REASON
    # Other files were designated under the same name.
    assert stop({model_binding.KEY: dict(files, digest="b")}, "b") == model_binding.REASON
    assert stop(modelFingerprint="b") == model_binding.REASON
    # The same files again, under a later designation.
    later = dict(designationHistory=state["designationHistory"] * 3)
    assert stop(later) == "redesignation_confirmation_required"
    assert stop(dict(activeModelId="job_b")) == stop(dict(activeModelId=None)) == "model_not_designated"
    # A folder that cannot be read, a record of an earlier version, a project without a recorded identity.
    unknown = model_binding.UNCONFIRMED
    assert stop(current=None) == stop(modelFingerprint=None) == stop(designationRevision=None) == unknown
    assert stop({model_binding.KEY: None}) == unknown
    old = {key: value for key, value in record.items() if key == "modelId"}
    assert model_binding.pass_stop(state, old, digest) == unknown


def test_every_reason_of_a_stopped_pass_has_a_sentence():
    from backend.api.v2.decision_reasons import reason_details
    codes = [model_binding.REASON, model_binding.UNCONFIRMED, "model_not_designated", "redesignation_confirmation_required"]
    other = reason_details(["no such reason"])[0]["message"]
    sentences = [row["message"] for row in reason_details(codes)]
    assert len(set(sentences)) == 4 and other not in sentences and not set(codes) & set(sentences)
