"""A backup that reports success can be restored: its manifest names the bytes that went into the archive.

The server is stopped for a backup, but a training in its own process goes on and writes into the folder of its model.
What it writes is copied whole, copied again, or named as the reason why there is no backup."""
import hashlib
import json
import os
from pathlib import Path
import sys
import tarfile
import time

import pytest
from fastapi.testclient import TestClient

from backend import team_restore
from backend.api.routes_project import _load_project_unfenced
from backend.api.v2 import store
from backend.main import create_app
from backend.tests.prepared_installation import prepare
from backend.tests.test_api_v2 import create
from backend.tests.test_operating_model import stand_in_weights

MODEL = "job_done"


@pytest.fixture(autouse=True)
def no_pause(monkeypatch):
    monkeypatch.setattr(team_restore, "COPY_PAUSE", 0)


@pytest.fixture
def place(tmp_path):
    """A server with one registered model, one more model folder and one installed weight: the folder of the model."""
    root = tmp_path / "server"
    app = create_app(project_dir=str(root / "projects"))
    with TestClient(app, headers={"X-Vision-Token": app.state.api_token}) as api:
        pid = create(api)
    home, = (root / "projects").glob(f"*-{pid}")
    project = _load_project_unfenced(home)
    with store.transaction(project) as state:
        store.add_job(state, MODEL, "training", last_state="done")
    stand_in_weights(project, MODEL)
    folder = home / "models" / MODEL
    (folder / "status.json").write_text("{}")
    (home / "models" / "job_running").mkdir()
    (home / "models" / "job_running" / "latest.pt").write_bytes(b"first epoch")
    (root / "weights").mkdir(exist_ok=True)
    (root / "weights" / "backbone.safetensors").write_bytes(b"backbone")
    return folder


def root_of(folder):
    return folder.parents[3]


def there_and_back(folder, name="backup"):
    """Back up, restore, and the restored folder of the model. The manifest is compared with the archive, not trusted."""
    root = root_of(folder)
    archive = root.parent / f"{name}.tar.gz"
    assert team_restore.backup(root, archive)["result"] == "succeeded"
    listed, held = manifest_of(archive), {}
    with tarfile.open(archive) as tar:
        for member in tar:
            parts = Path(member.name).parts
            if (parts[0] == "weights" or parts[2:3] == ("models",)) and not member.isdir():
                try:
                    held[member.name] = hashlib.sha256(tar.extractfile(member).read()).hexdigest()   # follows a link
                except KeyError:
                    assert member.issym()   # to nothing
    assert held == {**listed["weights"], **listed["model_files"]}
    team_restore.restore(root.parent / name, archive)
    return root.parent / name / folder.relative_to(root)


def manifest_of(archive):
    with tarfile.open(archive) as tar:
        return json.loads(tar.extractfile(team_restore.MANIFEST).read())


def while_copying(monkeypatch, name, act):
    """``act(path, count)`` each time the first bytes of the file ``name`` have been read for the archive."""
    read, seen = team_restore._Hashed.read, {}

    def reading(self, size=-1):
        data = read(self, size)
        if Path(self.stream.name).name == name and self.stream not in seen:
            seen[self.stream] = True
            act(Path(self.stream.name), len(seen))
        return data

    monkeypatch.setattr(team_restore._Hashed, "read", reading)
    return seen


def replaced(path, data):
    other = path.with_name("written beside")
    other.write_bytes(data)
    os.replace(other, path)


WRITERS = {
    "in place, the same size": lambda path: path.write_bytes(path.read_bytes()[::-1]),
    "shorter": lambda path: path.write_bytes(b"x"),
    "longer": lambda path: path.write_bytes(path.read_bytes() * 3),
    "another file of that name": lambda path: replaced(path, b"the next checkpoint"),
}


@pytest.mark.parametrize("how", WRITERS)
@pytest.mark.parametrize("name", ["best_model.pt", "status.json", "latest.pt", "backbone.safetensors"])
def test_a_file_that_changes_once_is_copied_again(place, monkeypatch, name, how):
    seen = while_copying(monkeypatch, name, lambda path, count: count == 1 and WRITERS[how](path))
    path, = root_of(place).rglob(name)
    before = path.read_bytes()
    restored = there_and_back(place)
    assert len(seen) == 2 and path.read_bytes() != before
    assert (root_of(restored) / path.relative_to(root_of(place))).read_bytes() == path.read_bytes()


def test_a_large_file_is_whole_after_it_shrank_while_it_was_copied(place, monkeypatch):
    path = place / "best_model.pt"
    path.write_bytes(os.urandom(300_000))
    while_copying(monkeypatch, "best_model.pt", lambda path, count: count == 1 and os.truncate(path, 70_000))
    restored = there_and_back(place)
    assert (restored / "best_model.pt").read_bytes() == path.read_bytes() and path.stat().st_size == 70_000
    assert (restored / "status.json").read_text() == "{}"   # what follows it in the archive is whole as well


def command(monkeypatch, *args):
    monkeypatch.setattr(sys, "argv", ["team_restore", *map(str, args)])
    with pytest.raises(SystemExit) as ended:
        team_restore.main()
    return ended.value.code


@pytest.mark.parametrize("how", ["changes each time", "is gone"])
def test_a_file_that_never_rests_fails_the_backup_by_name(place, monkeypatch, capsys, how):
    act = dict(zip(("changes each time", "is gone"), (
        lambda path, count: path.write_bytes(b"epoch %d" % count), lambda path, count: path.unlink())))[how]
    root = root_of(place)
    prepare(root)
    seen = while_copying(monkeypatch, "latest.pt", act)
    archive = root.parent / "backup.tar.gz"
    monkeypatch.setenv("VISION_AI_STUDIO_USER_DATA_DIR", str(root / "state"))   # the command sets it
    before = os.umask(0o077)
    try:
        assert command(monkeypatch, "backup", root, archive) == 1
    finally:
        os.umask(before)
    name = str((place.parent / "job_running" / "latest.pt").relative_to(root))
    assert len(seen) == (team_restore.COPY_TRIES if how == "changes each time" else 1)
    last = team_restore.backup_history(root)[0]
    assert last["result"] == "failed" and name in last["error"] and name in capsys.readouterr().err
    assert sorted(path.name for path in root.parent.iterdir()) == ["server"]   # neither an archive nor a part of one
    assert not (root / "backups" / team_restore.BACKUP_STATUS).exists()


def after_the_copy(monkeypatch, act):
    """``act()`` between the last copied file and the manifest."""
    check = team_restore.check_members
    monkeypatch.setattr(team_restore, "check_members", lambda members: (check(members), act()) if isinstance(
        members, list) else check(members))


def test_a_file_that_comes_after_the_copy_is_in_neither(place, monkeypatch):
    """The measured case: ``timing.json`` of the model, written in the background, was in the manifest alone."""
    after_the_copy(monkeypatch, lambda: [(place / name).write_text("{}") for name in ("timing.json", "late.onnx")])
    restored = there_and_back(place)
    assert (place / "timing.json").is_file() and (place / "late.onnx").is_file()
    assert not (restored / "timing.json").exists() and not (restored / "late.onnx").exists()


def test_a_file_that_changes_after_its_copy_is_restored_as_it_was_copied(place, monkeypatch):
    before = (place / "best_model.pt").read_bytes()
    after_the_copy(monkeypatch, lambda: (place / "best_model.pt").write_bytes(b"trained on"))
    assert (there_and_back(place) / "best_model.pt").read_bytes() == before


@pytest.mark.parametrize("change", ["added", "changed", "removed"])
def test_a_file_that_moves_between_the_inventory_and_the_copy(place, monkeypatch, change):
    path = place / "epoch.ckpt"
    if change != "added":
        path.write_bytes(b"epoch 1")
    inventory = team_restore.inventory

    def then_a_writer(root):
        found = inventory(root)
        if root == root_of(place):
            path.unlink() if change == "removed" else path.write_bytes(b"epoch 2")
        return found

    monkeypatch.setattr(team_restore, "inventory", then_a_writer)
    restored = there_and_back(place) / "epoch.ckpt"
    assert not restored.exists() if change == "removed" else restored.read_bytes() == b"epoch 2"


def test_a_registered_model_without_a_copied_file_is_no_backup(place, monkeypatch):
    inventory = team_restore.inventory

    def then_gone(root):
        found = inventory(root)
        (place / "best_model.pt").unlink()
        return found

    monkeypatch.setattr(team_restore, "inventory", then_gone)
    with pytest.raises(ValueError, match=MODEL):
        team_restore.backup(root_of(place), root_of(place).parent / "backup.tar.gz")


# ------------------------------------------------------------------ files on their way to their own name

def _patch_results(folder):
    from tempfile import NamedTemporaryFile
    with NamedTemporaryFile(mode="w", encoding="utf-8", dir=folder, delete=False) as file:   # patch_family.results
        file.write("[]")
    Path(file.name).replace(folder / "patch-results.json")


def _bound_checkpoint(folder):
    import torch
    from backend.engine.training_provenance import persist_model_binding
    torch.save({"state": 1}, folder / "best_model.pt")
    (folder / "model_meta.json").write_text("{}")
    persist_model_binding(folder, {"dataset": "version"})


def _writers():
    from backend.api import routes_evaluation
    from backend.api.v2 import model_timing, training_curves
    from backend.engine import patchcore_runtime, training_status
    return {
        "timing": lambda folder: model_timing._write(folder, {}),
        "curves": lambda folder: training_curves._write(folder / "curves.json", {}),
        "status": lambda folder: training_status._atomic_json(folder / "status.json", {}),
        "evaluation": lambda folder: routes_evaluation._atomic_write_json(folder / "eval_results.json", {}),
        "heatmap": lambda folder: patchcore_runtime.save_overlay(folder, b"png"),
        "patch results": _patch_results,
        "binding": _bound_checkpoint,
    }


@pytest.mark.parametrize("writer", ["timing", "curves", "status", "evaluation", "heatmap", "patch results", "binding"])
def test_the_products_own_unfinished_files_are_in_neither(place, monkeypatch, writer):
    """The names are taken from the writers themselves: each is stopped just before its file gets its own name."""
    from backend.engine import training_status
    names, rename = [], os.replace

    def noted(source, target, **_):
        copy = Path(source).with_name(Path(source).name)
        names.append((copy, Path(source).read_bytes()))
        rename(source, target)

    monkeypatch.setattr(os, "replace", noted)
    monkeypatch.setattr(training_status, "replace_file", noted)
    monkeypatch.setattr(Path, "replace", lambda self, target: noted(self, target))
    _writers()[writer](place)
    monkeypatch.undo()
    assert names
    for path, data in names:   # as a cut writer leaves it
        path.write_bytes(data)
    kept = {path.name for path in place.rglob("*") if path.is_file()} - {path.name for path, _ in names}
    restored = there_and_back(place)
    assert {path.name for path in restored.rglob("*") if path.is_file()} == kept


@pytest.mark.parametrize("name", ["template.json", "tmp.json", "tmpl_data", "notes.tmp.json", "best.pt", "bound-checkpoint.pt",
                                  "0123456789abcdef0123456789abcdef", "heatmaps/0123456789abcdef0123456789abcdef.png"])
def test_a_name_that_only_looks_alike_is_backed_up(place, name):
    (place / name).parent.mkdir(exist_ok=True)
    (place / name).write_bytes(b"kept")
    assert (there_and_back(place) / name).read_bytes() == b"kept"


def test_the_rule_is_for_models_and_weights_only(place):
    other = root_of(place) / "state" / "jobs" / "note.tmp"
    other.parent.mkdir(parents=True, exist_ok=True)
    other.write_text("kept")
    assert (root_of(there_and_back(place)) / "state" / "jobs" / "note.tmp").read_text() == "kept"


def test_the_work_folder_of_a_running_training_does_not_stop_the_backup(place):
    """The training of rotated boxes links its photos by their full path, in a folder it removes at its end."""
    work = place / "tmpab12_cd9" / "images"
    work.mkdir(parents=True)
    (work / "0.png").symlink_to(place / "status.json")
    assert not (there_and_back(place) / "tmpab12_cd9").exists()


def test_an_archive_of_an_earlier_version_with_such_a_file_is_still_restored(place, monkeypatch):
    (place / "latest.tmp").write_bytes(b"left behind")
    (place / "bound-checkpoint-abcdefgh.pt").write_bytes(b"left behind")
    with monkeypatch.context() as patch:
        patch.setattr(team_restore, "_in_flight", lambda relative: False)
        restored = there_and_back(place)
    assert (restored / "latest.tmp").is_file() and (restored / "bound-checkpoint-abcdefgh.pt").is_file()


# ------------------------------------------------------------------ links, keys and the other kinds

def test_linked_model_files_are_listed_as_a_restore_shows_them(place):
    root = root_of(place)
    os.link(root / "weights" / "backbone.safetensors", place / "backbone.safetensors")
    os.link(place / "status.json", place / "zz-status.json")
    (place / "export").mkdir()
    (place / "export" / "model.onnx").write_bytes(b"graph")
    (place / "current.onnx").symlink_to("export/model.onnx")
    (place / "again.onnx").symlink_to("current.onnx")
    (place / "nothing.json").symlink_to("export/not there")
    restored = there_and_back(place)
    assert (restored / "again.onnx").read_bytes() == b"graph" and (restored / "nothing.json").is_symlink()
    assert (restored / "backbone.safetensors").read_bytes() == b"backbone"
    assert (restored / "zz-status.json").read_text() == "{}"


def test_a_model_file_that_leads_out_of_the_models_is_followed(place):
    """The bytes lie elsewhere in the data folder under a name that is copied first."""
    first = root_of(place) / "a-photo"
    first.write_bytes(b"photo")
    os.link(first, place / "reference.bin")
    assert (there_and_back(place) / "reference.bin").read_bytes() == b"photo"


def test_a_link_to_a_file_the_backup_leaves_out_is_no_backup(place):
    (place / "export").mkdir()
    (place / "export" / "model.tmp").write_bytes(b"unfinished")
    (place / "current.onnx").symlink_to("export/model.tmp")
    with pytest.raises(ValueError, match="current.onnx"):
        team_restore.backup(root_of(place), root_of(place).parent / "backup.tar.gz")


def test_a_private_key_that_comes_during_the_copy_is_no_backup(place, monkeypatch):
    note = root_of(place) / "state" / "jobs" / "note.txt"
    note.parent.mkdir(parents=True, exist_ok=True)
    note.write_text("nothing")
    key = "\n".join(("-----BEGIN PRIVATE KEY" + "-----", "AAAA", "-----END PRIVATE KEY" + "-----"))
    while_copying(monkeypatch, "note.txt", lambda path, count: path.write_text(key))
    with pytest.raises(ValueError, match="state/jobs/note.txt"):
        team_restore.backup(root_of(place), root_of(place).parent / "backup.tar.gz")


def test_a_writer_that_never_stops_leaves_a_whole_backup_or_none(place, monkeypatch):
    """No stop at a chosen place: files appear, change and go while real backups run."""
    import threading
    monkeypatch.setattr(team_restore, "COPY_PAUSE", 0.01)
    folder, stop, results = place.parent / "job_running", threading.Event(), []

    def train():
        number = 0
        while not stop.is_set():
            number += 1
            with (folder / "local_worker.log").open("ab") as log:
                log.write(b"line %d\n" % number)
            for name in ("status.json", "latest.pt"):
                (folder / f".{name}-abcdefgh.tmp").write_text(json.dumps(dict(epoch=number, text="x" * (number % 7000))))
                os.replace(folder / f".{name}-abcdefgh.tmp", folder / name)
            (folder / f"epoch-{number % 5}.pt").unlink(missing_ok=True)
            (folder / f"epoch-{(number + 2) % 5}.pt").write_bytes(b"%d" % number * 2000)
            time.sleep(0.002)

    writer = threading.Thread(target=train)
    writer.start()
    try:
        for number in range(25):
            try:
                there_and_back(place, f"round{number}")
                results.append("restored")
            except ValueError as refused:
                assert "job_running/" in str(refused) and "바뀌거나 없어졌습니다" in str(refused), refused
                results.append("named")
    finally:
        stop.set()
        writer.join()
    print("backups beside a writer:", {word: results.count(word) for word in sorted(set(results))})
