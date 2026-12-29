"""Answers about photos that belong together which no changed photo asks for by itself."""
import time
from collections import Counter

from backend.api.v2 import evidence_units, missed_evidence, model_manifests, photo_pages, store
from backend.tests.label_save_sequences import Site, watch


def alone(photos):
    """The photos that share nothing with another one."""
    files, pictures = (Counter(photo.get(key) for photo in photos.values()) for key in ("sha256", "pixelSha256"))
    return {pid: photo for pid, photo in photos.items() if not photo.get("groupKey") and files[photo["sha256"]] == 1
            and photo.get("pixelSha256") and pictures[photo["pixelSha256"]] == 1}


def test_a_group_that_hangs_on_a_photo_that_left_is_asked_again_until_its_answer_stays(tmp_path, monkeypatch):
    """The answer about such a group is made from the one before it. When one of its photos is no defect any more, the save
    after that one, whatever it is about, tells less of the group. ``watch`` compares each save with the comparison of everything."""
    seen = Counter()
    watch(monkeypatch, seen)
    site = Site(tmp_path, "classification", 3)
    digest = site.first().name
    photos = alone(model_manifests.read(site.project, digest)["state"]["photos"])
    defect, good = [pid for pid, photo in photos.items() if photo["split"] == "test" and photo["label"] == "OK"][:2]
    tie, behind, far = [pid for pid, photo in photos.items() if photo["split"] == "train"][:3]

    def save(**changes):
        with store.transaction(site.project, few=True) as state:
            for pid, change in changes.items():
                if change is None:
                    del state["photos"][pid]
                else:
                    state["photos"][pid].update(change)
        entry, = [entry for entry in store.metadata(site.project)[0][evidence_units.KEY][digest]["groups"] if defect in entry["photos"]]
        return entry

    one = dict(pixelSha256="f" * 40)
    entry = save(**{defect: dict(label="NG", groupKey="one"), tie: dict(one, groupKey="one"), good: dict(one, label="NG"), behind: one})
    assert entry == dict(photos=sorted([defect, good]), out=True, by=sorted([tie, behind]))
    assert save(**{tie: None}) == dict(photos=sorted([defect, good]), out=True, by=[tie, behind])
    assert save(**{good: dict(label="OK")}) == dict(photos=[defect], out=True, by=[tie, behind])
    assert save(**{far: dict(label="점")}) == dict(photos=[defect], out=True, by=[tie])   # nobody touched the group
    assert save(**{far: dict(label="OK")}) == dict(photos=[defect], out=True, by=[tie])
    assert seen["compare"] >= 5


def test_the_parts_follow_a_picture_that_was_read_upright_and_another_file_name(tmp_path, monkeypatch):
    """No photo changes when a picture was read upright. Of two equal files the name says which is the first one."""
    seen = Counter()
    watch(monkeypatch, seen)
    site = Site(tmp_path, "anomaly", 3)
    first, second = sorted(list(alone(site.rows()).items())[:2], key=lambda item: item[1]["sha256"])

    def parts():
        with photo_pages.connection(site.project) as db:
            found = dict(db.execute("SELECT id,gid FROM parts"))
        return found[first[0]], found[second[0]]

    assert parts() == (first[0], second[0])
    with store.transaction(site.project, few=True) as state:
        state.setdefault("uprightPixels", {}).setdefault("hashes", {}).update({photo["sha256"]: "e" * 40 for _, photo in (first, second)})
    assert parts() == (first[0], first[0])

    with store.transaction(site.project, few=True) as state:
        state["photos"][second[0]].update(sha256=first[1]["sha256"], file="b.png")
        state["photos"][first[0]].update(file="a.png")
    assert parts() == (first[0], first[0])
    with store.transaction(site.project, few=True) as state:
        state["photos"][first[0]].update(file="c.png")
    assert parts() == (second[0], second[0])
    assert seen["_replaced"] >= 5


def test_a_miss_on_the_upright_picture_of_a_tested_photo_ends_a_later_evaluation(tmp_path, monkeypatch):
    """The record of misses knows a photo by its picture as it is read today. The training knew another one."""
    watch(monkeypatch, Counter())
    site = Site(tmp_path, "classification", 3)
    photos = alone(model_manifests.read(site.project, site.first().name)["state"]["photos"])
    tested = next(photo for photo in photos.values() if photo["split"] == "test" and photo["label"] == "OK")
    photo = next(photo for photo in photos.values() if photo["split"] == "train")
    far = [pid for pid, own in photos.items() if own["split"] == "train" and own["label"] == "OK"][-1]

    def save(label):
        with store.transaction(site.project, few=True) as state:
            state["photos"][far]["label"] = label
        return store.metadata(site.project)[0]["evaluationInputs"]

    with store.transaction(site.project) as state:
        state.setdefault("uprightPixels", {}).setdefault("hashes", {})[tested["sha256"]] = photo["pixelSha256"]
    before = set(save("NG"))
    assert site.evaluate() is True
    evaluation, = set(save("OK")) - before
    assert evaluation in save("NG")
    with photo_pages.connection(site.project) as db:
        missed_evidence._create(db)
        missed_evidence._append(db, dict(
            kind="missed", sha256="a" * 64, pixels=photo["pixelSha256"], photo="p_" + "a" * 32, model="job_model_0", source="test0",
            truth=dict(label="NG", file="a.png", name="a.png", sha256="a" * 64, renames=0), at=time.time(),
            body=dict(cutoff=None, manifestDigest=None, regions=None, good=["OK"], renames=0, truthAt=0)))
    assert evaluation not in save("OK")
