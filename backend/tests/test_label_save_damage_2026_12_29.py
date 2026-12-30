"""An input record that is damaged, replaced or gone after it was read holds its model at the next save, as before. The file
beside it decides nothing: a damaged one is made again."""
import json
import os
import shutil
from collections import Counter

import pytest

from backend.api.v2 import evidence_units, input_answers, input_index, model_manifests, photo_pages, store
from backend.tests.label_save_sequences import Site, watch


@pytest.fixture
def site(tmp_path, monkeypatch):
    watch(monkeypatch, Counter())   # after every save the functions of before are asked as well
    place = Site(tmp_path, "classification", 3)
    place.train()
    saved(place)
    return place


def saved(site):
    """One label is saved. The answer of the request names the changes since the newest model, and is refused as before where
    its record cannot be read; the label is stored all the same."""
    pid, photo = next((pid, photo) for pid, photo in site.rows().items() if photo.get("split") == "train")
    label = "NG" if photo["label"] == "OK" else "OK"
    try:
        reply = site.api.patch(f"{site.base}/photos/{pid}", json=dict(label=label, revision=photo["revision"]))
        assert reply.is_success or reply.json()["code"] == "manifest_integrity", reply.text
    except FileNotFoundError:
        pass
    assert site.rows()[pid]["label"] == label
    return site.meta()


def records(site):
    return [model_manifests.directory(site.project, digest) for digest in
            sorted(model_manifests.compared_digests(store.read_state(site.project)))]


def flipped(path):
    data = bytearray(path.read_bytes())
    data[len(data) // 2] ^= 1
    info = path.stat()
    path.write_bytes(data)
    os.utime(path, ns=(info.st_atime_ns, info.st_mtime_ns))


def cut(path):
    path.write_bytes(path.read_bytes()[:-10])


@pytest.mark.parametrize("restarted", [False, True])
@pytest.mark.parametrize("what", ["flipped", "cut", "replaced", "gone", "folder gone"])
def test_a_record_that_changed_after_it_was_read_holds_the_model(site, tmp_path, what, restarted):
    folder, other = records(site)[:2]
    path = folder / "manifest.json"
    before = site.meta()
    assert before["evaluationInputs"][folder.name] != dict(change="unreadable", photos=0)
    shutil.copytree(folder, tmp_path / "whole", symlinks=True)
    dict(flipped=lambda: flipped(path), cut=lambda: cut(path), gone=path.unlink,
         replaced=lambda: os.replace(shutil.copy(other / "manifest.json", tmp_path / "other"), path),
         **{"folder gone": lambda: shutil.rmtree(folder)})[what]()
    if restarted:
        site.restart()
    meta = saved(site)
    assert meta["evaluationInputs"][folder.name] == dict(change="unreadable", photos=0)
    assert meta[evidence_units.KEY][folder.name] is None
    assert meta["evaluationInputs"][other.name] != dict(change="unreadable", photos=0)
    shutil.rmtree(folder, ignore_errors=True)
    shutil.copytree(tmp_path / "whole", folder, symlinks=True)
    meta = saved(site)
    assert meta["evaluationInputs"][folder.name] != dict(change="unreadable", photos=0)
    assert meta[evidence_units.KEY][folder.name] is not None


@pytest.mark.parametrize("what", ["flipped", "cut", "empty", "of another record", "gone"])
def test_the_file_beside_a_record_is_made_again(site, what):
    folder, other = records(site)[:2]
    path = folder / input_index.NAME
    whole = path.read_bytes()
    dict(flipped=lambda: flipped(path), cut=lambda: cut(path), empty=lambda: path.write_bytes(b""), gone=path.unlink,
         **{"of another record": lambda: shutil.copy(other / input_index.NAME, path)})[what]()
    saved(site)
    assert path.read_bytes() == whole


def test_every_byte_of_the_file_beside_a_record_is_checked(site):
    path = records(site)[0] / input_index.NAME
    whole = path.read_bytes()
    for at in range(0, len(whole), max(1, len(whole) // 60)):
        data = bytearray(whole)
        data[at] ^= 255
        path.write_bytes(data)
        input_index.load(site.project, path.parent.name)
        assert path.read_bytes() == whole, at


def test_a_disk_that_takes_no_file_keeps_no_save_back(site, monkeypatch):
    for folder in records(site):
        (folder / input_index.NAME).unlink()

    def full(*_):
        raise OSError(28, "No space left on device")
    monkeypatch.setattr(input_index, "_store", full)
    saved(site)
    assert not [folder for folder in records(site) if (folder / input_index.NAME).exists()]


@pytest.mark.parametrize("statement", ["UPDATE photo_answers SET body='{'", "UPDATE photo_answers SET body='[]'",
                                       "DELETE FROM photo_answers", "UPDATE photo_answers SET body=json_set(body,'$.form',0)"])
def test_answers_that_cannot_be_read_are_found_anew(site, statement):
    with photo_pages.connection(site.project) as db:
        db.execute(statement)
    saved(site)
    with photo_pages.connection(site.project) as db:
        assert input_answers._load(db, input_answers.BASE)
    saved(site)


def test_every_byte_of_a_kept_answer_is_checked(site):
    """A digit that turned into another one is still JSON: the answer has to prove itself (R573)."""
    with photo_pages.connection(site.project) as db:
        kept = db.execute("SELECT name,body FROM photo_answers").fetchall()
        assert {name for name, _ in kept} >= {input_answers.BASE}
        for name, whole in kept:
            assert input_answers._load(db, name) is not None
            for at in range(0, len(whole), max(1, len(whole) // 80)):
                for other in ("0", "1", "\x7f"):
                    broken = whole[:at] + other + whole[at + 1:]
                    db.execute("UPDATE photo_answers SET body=? WHERE name=?", (broken, name))
                    assert (input_answers._load(db, name) is None) == (broken != whole), (name, at)
            db.execute("UPDATE photo_answers SET body=CAST(X'FF' || CAST(body AS BLOB) AS TEXT) WHERE name=?", (name,))
            assert input_answers._load(db, name) is None
            db.execute("UPDATE photo_answers SET body=? WHERE name=?", (whole, name))
        db.execute("INSERT INTO photo_answers SELECT 'edits:other', body FROM photo_answers WHERE name=?", (input_answers.BASE,))
        assert input_answers._load(db, "edits:other") is None   # nor is one answer taken for another
        db.execute("DELETE FROM photo_answers WHERE name='edits:other'")
    saved(site)


def test_a_start_prepares_the_first_save(site, monkeypatch):
    """Without the answers of the last save, as after an update: they are made behind the start, and the next save reads no
    record as a whole and asks for no photo that did not change."""
    with photo_pages.connection(site.project) as db:
        input_answers.forget(db)
    for folder in records(site):
        (folder / input_index.NAME).unlink()
    site.restart()
    settings = json.dumps(site.meta()["evaluationInputs"])
    input_answers.prepare(site.project)
    assert json.dumps(site.meta()["evaluationInputs"]) == settings
    monkeypatch.setattr(input_index, "_make", None)
    monkeypatch.setattr(input_answers._Answers, "everything", None)
    pid, photo = next((pid, photo) for pid, photo in site.rows().items() if photo.get("split") == "test")
    site.api.patch(f"{site.base}/photos/{pid}", json=dict(label=None, revision=photo["revision"])).raise_for_status()


def test_what_a_start_prepared_is_not_kept_after_a_save_in_between(site, monkeypatch):
    with photo_pages.connection(site.project) as db:
        input_answers.forget(db)
    real = input_answers._Answers.units

    def units(self, digests):
        real(self, digests)
        with photo_pages.connection(site.project) as db:
            db.execute("UPDATE photos SET body=json_set(body,'$.groupKey','spät') WHERE rowid=(SELECT min(rowid) FROM photos)")
    monkeypatch.setattr(input_answers._Answers, "units", units)
    input_answers.prepare(site.project)
    with photo_pages.connection(site.project) as db:
        assert input_answers._load(db, input_answers.BASE) is None
    monkeypatch.setattr(input_answers._Answers, "units", real)
    saved(site)
