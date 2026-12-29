"""A project under random edits. After every commit and in every request the answers are compared with those of the functions
of before (``label_save_measure``), which look at every photo and every row of every input record."""
import copy
import hashlib
import json
import random
import shutil
import sqlite3
import time
import uuid
from collections import Counter
from contextlib import closing
from pathlib import Path

import pytest

from backend.api import routes_dataset
from backend.api.v2 import (anomaly, detection, evidence_units, input_answers, input_index, missed_evidence, model_manifests,
                            photo_pages, photo_rows, routes, segmentation, splits, store)
from backend.api.v2.errors import ApiV2Error
from backend.team_server import make_app
from backend.tests import label_save_measure as measure
from backend.tests.evaluation_record import measured_files
from backend.tests.model_fixture import write_model
from backend.tests.test_api_v2 import create, png, wait
from backend.tests.test_crosscheck_verdict import project_of
from backend.tests.test_label_requests import act, ask
from backend.tests.test_team_server import ORIGIN, login
from fastapi.testclient import TestClient

ANSWERS = ("evaluationInputs", evidence_units.KEY)


def whole(state):
    """The state with a plain dictionary of its photos, read without a change to what the save knows of them."""
    photos = state["photos"]
    if not isinstance(photos, photo_rows.Photos):
        return dict(state, photos=copy.deepcopy(dict(photos)))
    with photos.reading() as db:
        rows = photo_pages.records(db, "photos")
    for pid in photos._gone:
        rows.pop(pid, None)
    for pid, photo in photos._now.items():
        rows[pid] = copy.deepcopy(photo)
    for pid, photo in photos._new.items():
        rows.pop(pid, None)
        rows[pid] = copy.deepcopy(photo)
    return dict(state, photos=rows)


def watch(monkeypatch, seen):
    """Every function that answers in a new way is followed by the one of before, on the same photos."""
    def around(module, name, check):
        real = getattr(module, name)

        def both(*args, **kwargs):
            try:
                expected = check(*args, **kwargs)
            except (OSError, ApiV2Error) as error:   # a record that is gone or damaged: the same refusal as before
                with pytest.raises(type(error)) as refused:
                    real(*args, **kwargs)
                assert str(refused.value) == str(error)
                raise
            found = real(*args, **kwargs)
            seen[name] += 1
            expected(found)
            return found
        monkeypatch.setattr(module, name, both)

    def commit(project, state, db):
        before = {key: copy.deepcopy(state[key]) for key in ANSWERS if key in state}

        def check(_):
            rows, photos = photo_pages.records(db, "photos"), state["photos"]
            if isinstance(photos, photo_rows.Photos):
                assert len(photos) == len(rows)
                known = {pid: photos.get(pid) for pid in photos._was}
                assert known == {pid: rows.get(pid) for pid in known}
            else:
                assert list(photos.items()) == list(rows.items())
            full = {**{key: value for key, value in state.items() if key not in ANSWERS}, **before, "photos": rows}
            measure.compare_inputs(project, full, db)
            for key in ANSWERS:
                assert state.get(key) == full.get(key), (key, type(photos).__name__, dict(
                    found=state.get(key), expected=full.get(key), before=before.get(key)))
        return check

    def registered(project, db, meta, jobs):
        full = copy.deepcopy(meta)
        measure.check_catalogue(project, db, full, jobs)

        def check(_):
            assert {key: meta.get(key) for key in ANSWERS} == {key: full.get(key) for key in ANSWERS}
        return check

    def sides(state):
        full = whole(state)
        changed = measure.assign_splits(full)

        def check(found):
            assert bool(found) == bool(changed)
            assert _splits(whole(state)) == _splits(full)
        return check

    def divided(state):
        full = whole(state)
        expected = measure.partitions(full["photos"], splits.record(full), state=full)

        def check(_):
            assert _splits(whole(state)) == {pid: expected.get(pid) for pid in full["photos"]}
        return check

    def counted(state, project=None):
        expected = measure.counts(whole(state), project)
        return lambda found: _same(found, expected)

    def copies(state, ids=None):
        expected = measure.duplicates(whole(state))

        def check(found):
            if ids is None:
                assert found == expected
            assert {pid: found.get(pid) for pid in ids or ()} == {pid: expected.get(pid) for pid in ids or ()}
        return check

    def edited(project, state, active):
        expected = measure.changes(project, whole(state), active)
        return lambda found: _same(found, expected)

    def manifest(folder, assignments, *args, **kwargs):
        def check(_):
            text = routes_dataset._split_manifest_file(folder).read_text(encoding="utf-8")
            assert text == json.dumps(json.loads(text), ensure_ascii=False, indent=2)
            assert list(json.loads(text)["assignments"].items()) == list(assignments.items())
        return check

    def grouped(db, project, state, first, regrouped):
        """Every save of a whole state wrote the parts of all photos. An import adds its own, and they stay until then."""
        def check(_):
            if project["task"] == "anomaly":
                now = dict(db.execute("SELECT id,gid FROM parts"))
                full = {pid: group[0] for group in splits.part_groups(photo_pages.records(db, "photos"), state) for pid in group}
                assert now == full, (regrouped, {pid: (now.get(pid), full.get(pid)) for pid in {*now, *full} if now.get(pid) != full.get(pid)})
        return check

    def divisions(project, state, source=None):
        rows = whole(state)["photos"].values()
        expected = {f"{store.photo_folder(p)}/{p['file']}": p["split"] for p in rows
                    if p["label"] and p.get("split") in splits.SPLITS}

        def check(_):
            path = routes_dataset._split_manifest_file(source or store.photos_dir(project))
            assert list(json.loads(path.read_text(encoding="utf-8"))["assignments"].items()) == list(expected.items())
        return check

    for module, name, check in (
            (input_answers, "compare", commit), (model_manifests, "check_catalogue", registered),
            (store, "assign_splits", sides), (anomaly, "divide", divided), (routes, "_counts", counted),
            (routes, "_duplicates", copies), (model_manifests, "changes", edited),
            (routes_dataset, "_write_split_manifest", manifest), (store, "write_split_manifest", divisions), (photo_pages, "_replaced", grouped)):
        around(module, name, check)
    for module, count in ((detection, measure.detection_counts), (segmentation, measure.segmentation_counts)):
        around(module, "counts", lambda state, count=count: lambda found, expected=count(whole(state)): _same(found, expected))


def _same(found, expected):
    assert found == expected and json.dumps(found) == json.dumps(expected)


def _splits(state):
    return {pid: photo.get("split") for pid, photo in state["photos"].items()}


class Site:
    """``count`` photos of ``task``: some are the same file, some the same picture, some belong to one part."""

    def __init__(self, root, task, seed, count=48):
        self.root, self.task, self.random = root, task, random.Random(seed)
        self.done, self.refused, self.saved, self.number = Counter(), Counter(), None, 0
        (root / "dist" / "assets").mkdir(parents=True)
        (root / "dist" / "index.html").write_text("frontend", encoding="utf-8")
        self.start(first=True)
        self.id = create(self.api, "순서", task)
        self.base, self.project = f"/api/v2/projects/{self.id}", project_of(self.app.state.core, self.id)
        member = next(user["id"] for user in self.app.state.accounts.users() if user["username"] == "member")
        self.api.put(self.base + "/access/assignment", json=dict(userId=member, role="manager")).raise_for_status()
        self.classes = dict(classification=["OK", "NG", "점"], anomaly=["good", "defect"]).get(task, ["scratch", "점"])
        photos = dict(self.made(at) for at in range(count))
        with store.transaction(self.project) as state:
            state["photos"].update(photos)
            if task != "anomaly":
                state["labels"] = list(self.classes)
            if task == "classification":
                store.set_normal_label(state, "OK")
                state["explicit_roles"] = True
        self.train()

    def start(self, first=False):
        from backend.tests.test_team_server import PASSWORD
        self.app = make_app(self.root, self.root / "dist", ORIGIN)
        if first:
            self.app.state.accounts.bootstrap("admin", PASSWORD)
            self.app.state.accounts.create_user("member", PASSWORD)
        self.api, self.member = (TestClient(self.app, base_url=ORIGIN) for _ in range(2))
        self.api.headers.update(login(self.api, "admin"))
        self.member.headers.update(login(self.member, "member"))

    def restart(self, server=False):
        """What the process kept is gone. ``server``: the whole server is made again."""
        input_index._checked.clear()
        if server:
            self.start()
            self.project = project_of(self.app.state.core, self.id)

    # ------------------------------------------------------------ the photos

    def picture(self):
        self.number += 1
        return png(self.number % 250, self.number)

    def made(self, at):
        pid, data = f"p_{uuid.UUID(int=self.random.getrandbits(128)).hex}", self.picture()
        if at % 8 == 7:
            data = png(1, 1)   # copies of one file
        photo = dict(file=pid + ".png", name=pid + ".png", label=None, split=("train", "val", "test")[at % 3], width=64, height=64,
                     sha256=hashlib.sha256(data).hexdigest(), revision=1, added_at=1000. + at, reviewed=True,
                     reviewedAt=2000. + at, reviewedBy="admin")
        if at % 8 != 6:
            photo["pixelSha256"] = f"{at if at % 9 else 1:040x}"
        if at % 5 == 0:
            photo["groupKey"] = f"part{at % 4}"
        defect = at % 3 == 1 or at % 7 == 0
        if self.task in ("classification", "anomaly"):
            photo["label"] = self.classes[1 if defect else 0]
        elif self.task == "detection":
            photo["boxes"] = [dict(id=f"b{at}", cls="scratch", x=4., y=5., w=20., h=10.)] if defect else []
        else:
            photo.update(maskClasses=["scratch"] if defect else [], defectPixels={"scratch": 200} if defect else {},
                         maskPng=_mask(defect))
        path = store.photo_path(self.project, photo)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return pid, photo

    def rows(self):
        with photo_pages.connection(self.project) as db:
            return photo_pages.records(db, "photos")

    def meta(self):
        return store.metadata(self.project)[0]

    def some(self, most=6):
        rows = self.rows()
        chosen = self.random.sample(sorted(rows), min(len(rows), self.random.randint(1, most)))
        return {pid: rows[pid] for pid in chosen}

    def one(self):
        return next(iter(self.some(1).items()), (None, None))

    # ------------------------------------------------------------ edits: each gives the answer of its request, or None

    def names(self):
        return ["good", "defect"] if self.task == "anomaly" else store.all_labels(store.without_photos(*store.metadata(self.project)))

    def label(self):
        if self.task in ("detection", "segmentation"):
            return self.marks()
        pid, photo = self.one()
        return self.api.patch(f"{self.base}/photos/{pid}", json=dict(
            label=self.random.choice([None, *self.names()]), revision=photo.get("revision", 0)))

    def marks(self):
        if self.task in ("classification", "anomaly"):
            return self.move()
        pid, photo = self.one()
        cls, at = self.random.choice([None, *self.names()]), self.random.randint(1, 30)
        body = dict(revision=photo["revision"], reviewed=self.random.random() < .8)
        if self.task == "detection":
            boxes = [dict(id="new", cls=cls, x=at, y=1, w=9, h=9)] if cls else []
            return self.api.put(f"{self.base}/photos/{pid}/annotation", json=dict(body, boxes=boxes))
        strokes = [dict(kind="rectangle", cls=cls, points=[[at, 1], [at + 9, 9]])] if cls else []
        return self.api.put(f"{self.base}/photos/{pid}/mask", json=dict(body, strokes=strokes, base="empty"))

    def back(self):
        """One photo as the first training knew it."""
        folder = self.first()
        old = json.loads((folder / "manifest.json").read_bytes())["state"]["photos"]
        rows = self.rows()
        if not (known := sorted(old.keys() & rows.keys())):
            return None
        pid = self.random.choice(known)
        with store.transaction(self.project, few=True) as state:
            if not {box["cls"] for box in old[pid].get("boxes", [])} <= set(state["labels"]):
                return None   # no request writes a box of a label that is gone, and no count knows one
            photo = state["photos"][pid]
            for key in ("boxes", "maskClasses", "defectPixels", "maskPng", "reviewed", "groupKey"):
                photo.pop(key, None)
                if key in old[pid]:
                    photo[key] = copy.deepcopy(old[pid][key])
        return True

    def first(self):
        job = next(job for job in store.read_state(self.project)["jobs"].values()
                   if job.get("manifestDigest") and not job.get("deletedAt"))
        return model_manifests.directory(self.project, job["manifestDigest"])

    def move(self):
        if self.task in ("detection", "segmentation"):
            return self.marks()
        chosen = self.some()
        return self.api.post(self.base + "/photos/move", json=dict(
            ids=list(chosen), label=self.random.choice([None, *self.names()]),
            revisions={pid: photo.get("revision", 0) for pid, photo in chosen.items()}))

    def part(self):
        pid, photo = self.one()
        return self.api.patch(f"{self.base}/photos/{pid}", json=dict(
            groupKey=self.random.choice([None, "part0", "part1", f"part{self.random.randint(5, 9)}"]),
            expectedGroupKey=photo.get("groupKey"), **({} if self.task in ("detection", "segmentation") else dict(
                label=photo.get("label"), revision=photo.get("revision", 0)))))

    def exclude(self):
        return self.api.post(self.base + "/photos/exclude", json=dict(ids=list(self.some(4)))) if len(self.rows()) > 20 else None

    def excluded(self):
        items = self.api.get(self.base + "/photos/excluded").raise_for_status().json()["items"]
        return self.random.sample([item["id"] for item in items], min(len(items), self.random.randint(1, 4)))

    def restore(self):
        ids = self.excluded()
        return self.api.post(self.base + "/photos/restore", json=dict(ids=ids)) if ids else None

    def purge(self):
        ids = self.excluded()[:1]
        return self.api.post(self.base + "/photos/excluded/delete", json=dict(ids=ids)) if ids else None

    def delete(self):
        chosen = self.some(2)
        return self.api.post(self.base + "/photos/delete", json=dict(
            ids=list(chosen), revisions={pid: photo.get("revision", 0) for pid, photo in chosen.items()})) if len(
                self.rows()) > 20 else None

    def bring(self):
        """An import of a new file, or of one that the project has or had."""
        data = self.picture() if self.random.random() < .6 else png(1, 1)
        label = self.random.choice(self.names()) if self.task == "classification" else "사진"
        name = f"{label}-{self.number}.png"
        reply = self.api.post(self.base + "/imports", files=[("files", (name, data, "image/png"))],
                              data=dict(paths=json.dumps([f"묶음/{label}/{name}"])))
        if reply.status_code == 202:
            assert wait(self.api, self.id, reply.json()["id"])["state"] == "done"
        return reply

    def rename(self):
        if self.task == "anomaly":
            return self.move()
        old = self.random.choice(self.names())
        return self.api.patch(self.base + "/labels", params=dict(label=old), json=dict(
            name=self.random.choice([old.swapcase(), f"이름{self.random.randint(1, 40)}", *self.classes])))

    def another(self):
        if self.task == "anomaly":
            return self.move()
        return self.api.post(self.base + "/labels", json=dict(name=f"새{self.random.randint(1, 6)}"))

    def drop(self):
        if self.task == "anomaly":
            return self.move()
        return self.api.delete(self.base + "/labels", params=dict(label=self.random.choice(self.names())))

    def good(self):
        if self.task != "classification":
            return self.part()
        return self.api.patch(self.base, json=dict(normalLabel=self.random.choice([None, *self.names(), "OK", "OK"])))

    def shares(self):
        if self.task == "segmentation":
            return self.marks()
        with store.transaction(self.project) as state:
            if state.pop("customSplit", None) is None:
                state["customSplit"] = dict(ratios=self.random.choice([[.6, .2, .2], [.8, .1, .1]]), seed=self.random.randint(1, 9))
        return True

    def ask(self):
        pid, photo = self.one()
        kind = dict(kind="label", label=self.random.choice(self.names())) if self.task in ("classification", "anomaly") else \
            dict(kind=self.random.choice(["no_defect", "revise"]))
        return ask(self.api, self.base, dict(id=pid, revision=photo.get("revision", 0)), kind)

    def decide(self):
        asked = sorted(self.meta().get("labelRequests") or {})
        if not asked:
            return self.ask()
        chosen = self.random.choice(asked)
        if self.random.random() < .5:
            return self.api.post(f"{self.base}/label-requests/{chosen}/withdraw", json={})
        act(self.member, self.base, "correction/" + chosen, "claim")
        return act(self.member, self.base, "correction/" + chosen, self.random.choice(["agree", "disagree"]), note="확인했습니다.")

    def miss(self):
        """A model passed this photo while it was a defect."""
        pid, photo = self.one()
        truth = dict({key: value for key, value in photo.items() if key not in missed_evidence.DROPPED}, renames=len(
            self.meta().get("labelRenames") or ()))
        if self.task == "classification":
            truth["label"] = next((name for name in self.names() if name != self.meta().get("normal_label")), None)
        elif self.task == "anomaly":
            truth["label"] = "defect"
        with photo_pages.connection(self.project) as db:
            missed_evidence._create(db)
            missed_evidence._append(db, dict(
                kind="missed", sha256=photo["sha256"], pixels=photo.get("pixelSha256"), photo=pid, model="job_model_0",
                source=f"test{self.number}", truth=truth, at=time.time(),
                body=dict(cutoff=None, manifestDigest=None, regions=None, good=None, renames=truth["renames"], truthAt=0)))
        self.number += 1
        return self.marks()

    def turned(self):
        """The picture of a file was read upright: it is the one of another photo."""
        chosen = list(self.some(3).values())
        with store.transaction(self.project) as state:
            kept = state.setdefault("uprightPixels", {}).setdefault("hashes", {})
            for photo in chosen:
                kept[photo["sha256"]] = self.random.choice([f"{1:040x}", f"{self.random.randint(1, 9):040x}"])
        return True

    def elsewhere(self):
        """Another program writes rows of the catalogue, as an update does."""
        pid, photo = self.one()
        with photo_pages.connection(self.project) as db:
            if self.random.random() < .5:
                db.execute("UPDATE photos SET body=json_set(body,'$.groupKey',?) WHERE id=?", ("part1", pid))
            else:
                db.execute("UPDATE photos SET body=json_set(body,'$.pixelSha256',?) WHERE id=?", (f"{1:040x}", pid))
        return self.marks()

    def settings(self):
        with store.transaction(self.project, few=self.random.random() < .5) as state:
            state["note"] = self.random.random()
        return True

    def train(self):
        """A training enters the catalogue, from the photos of now or from those of a while ago, sometimes on an earlier model."""
        state = store.read_state(self.project)
        models = [mid for mid, job in state["jobs"].items() if job.get("manifestDigest") and not job.get("deletedAt")]
        if len(models) > 4:
            self.forget()
        options = {}
        if models and self.random.random() < .4:
            options = dict(config_overrides=dict(advanced=dict(warmStart=self.random.choice(models))))
        baseline = state["photos"] if self.random.random() < .2 else None
        digest = model_manifests.freeze(self.project, dict(state), dict(options, number=self.number), edit_baseline=baseline)
        model = f"job_model_{len(state['jobs'])}"
        write_model(Path(self.project["models_dir"]) / model, self.task)
        job = dict(kind="training", created_at=time.time(), last_state="done", manifestDigest=digest, inputReference=digest,
                   **measured_files(Path(self.project["models_dir"]) / model))
        if self.random.random() < .5:
            self.label()   # somebody saved while the training was prepared
        if self.random.random() < .5:
            with store.transaction(self.project) as state:
                state["jobs"][model] = job
        else:
            with store.project_lock(self.project), photo_pages.connection(self.project) as db:
                meta, _ = photo_pages.metadata(db)
                splits.remember(meta.setdefault("frozenTrainingSplits", {}), {
                    photo["sha256"]: photo["split"] for photo in state["photos"].values() if photo.get("split")})
                photo_pages.insert_jobs(db, {model: job})
                model_manifests.check_catalogue(self.project, db, meta, {model: job})
                db.execute("UPDATE meta SET body=? WHERE id=1", (json.dumps(meta),))
        return True

    def forget(self):
        with store.transaction(self.project) as state:
            model = next(mid for mid, job in state["jobs"].items() if job.get("manifestDigest") and not job.get("deletedAt"))
            state["jobs"][model]["deletedAt"] = "2026-12-29T00:00:00Z"
        return True

    def evaluate(self):
        """A later evaluation of a model on the photos of today."""
        live = store.read_state(self.project)
        models = [mid for mid, job in live["jobs"].items() if job.get("manifestDigest") and not job.get("deletedAt")]
        if not models:
            return self.train()
        model = self.random.choice(models)
        job = live["jobs"][model]
        state = model_manifests.model_state(self.project, model)
        cohort = {pid: photo for pid, photo in state["photos"].items() if photo.get("split") == "test"}
        evidence = missed_evidence.load(self.project, live)
        included, excluded, _ = model_manifests.reevaluation_inputs(self.project, job, cohort, live, evidence)
        if not included:
            return None
        state.update(model_manifests.criterion(live, model))
        state["photos"] = included
        if self.task == "classification":
            state.update(labels=store.all_labels(live), normal_label=store.normal_label(live), normal_aliases=live.get("normal_aliases", []),
                         explicit_roles=store.explicit_roles(live), labelRenames=live.get("labelRenames", []))
        try:
            digest = model_manifests.freeze(self.project, state, dict(evaluationOf=job["manifestDigest"], number=self.number))
        except FileExistsError:   # a recorded miss that left and its copy in the test have one file: also before this change
            return None
        with store.transaction(self.project) as now:
            now["jobs"][model].setdefault("evaluations", []).append(dict(
                id=uuid.uuid4().hex, modelId=model, partial=False, readUpright=True, trainingManifestDigest=job["manifestDigest"],
                modelFiles={"model": "x"}, manifestDigest=digest, exclusions=excluded, evaluated=len(included)))
        return True

    def backup(self):
        """The project folder is put back as it was a while ago, sometimes without the files beside the records."""
        folder, kept = Path(self.project["project_dir"]), self.root / "kept"
        if self.saved is None or self.random.random() < .5:
            shutil.rmtree(kept, ignore_errors=True)
            shutil.copytree(folder, kept, symlinks=True)
            self.saved = True
            return None
        with store.project_lock(self.project):
            for path in [*folder.iterdir()]:
                shutil.rmtree(path) if path.is_dir() else path.unlink()
            shutil.copytree(kept, folder, symlinks=True, dirs_exist_ok=True)
            if self.random.random() < .5:
                for path in folder.rglob(input_index.NAME):
                    path.unlink()
        return self.settings()

    # ------------------------------------------------------------ a sequence

    USUAL = ("label",) * 5 + ("marks",) * 5 + ("back",) * 3 + ("move", "part", "exclude", "restore", "restore", "delete")
    RARE = ("bring", "bring", "purge", "rename", "rename", "another", "drop", "good", "shares", "ask", "ask", "decide", "decide", "miss",
            "turned", "elsewhere", "settings", "train", "evaluate", "evaluate", "backup")

    def edit(self, name=None):
        name = name or self.random.choice(self.USUAL if self.random.random() < .7 else self.RARE)
        before = self.meta().get("stateRevision")
        for _ in range(100):   # after a backup was put back the server looks at its records first
            reply = getattr(self, name)()
            if reply in (None, True) or reply.status_code != 503:
                break
            time.sleep(.1)
        if reply is None:
            return False
        # Some answers name the active model after the photos were stored. These models have no files to name.
        if reply is not True and not reply.is_success and (name != "delete" or self.meta().get("stateRevision") == before):
            assert reply.status_code in (403, 404, 409, 422), (name, reply.status_code, reply.text[:2000])
            self.refused[name, reply.json().get("code"), reply.json().get("message")] += 1
            return False
        self.done[name] += 1
        self.stands()
        return True

    def stands(self):
        """What the pages read is what a comparison of everything gives, and the kept sums belong to the photos."""
        few = store.read_state(self.project, few=True)   # first: it finishes what an import left open
        with photo_pages.connection(self.project) as db:
            meta, _ = photo_pages.metadata(db)
            rows, jobs = photo_pages.records(db, "photos"), photo_pages.records(db, "jobs")
        full = dict(meta, photos=rows, jobs=jobs)
        model = next((mid for mid, job in reversed(jobs.items()) if job.get("manifestDigest") and not job.get("deletedAt")), None)
        _same(routes._counts(few, self.project), measure.counts(full, self.project))
        model_manifests.changes(self.project, few, model)
        assert routes._duplicates(few) == measure.duplicates(full)
        assert list(few["photos"].items()) == list(rows.items())
        for job in jobs.values():
            if job.get("manifestDigest") and not job.get("deletedAt"):
                whole_record = model_manifests.read(self.project, job["manifestDigest"])["state"]
                roles = input_index.recorded_state(self.project, job["manifestDigest"])
                assert store.all_labels(roles) == store.all_labels(whole_record) and len(roles["photos"]) == len(whole_record["photos"])
                assert {**roles, "photos": dict(roles["photos"])} == whole_record
                assert input_index.has_test(self.project, job["manifestDigest"]) == any(
                    photo.get("split") == "test" for photo in whole_record["photos"].values())

    def listed(self):
        """The list of the models, once the server has looked at their files in its own time."""
        for _ in range(300):
            found = _plain(self.api.get(self.base + "/models").json())
            if not any((item.get("evaluationRequired") or {}).get("checking") for item in found["items"]):
                break
            time.sleep(.1)
        return found

    def previewed(self):
        """The designation preview is the same one after everything was compared anew."""
        model = next((mid for mid, job in reversed(store.read_state(self.project)["jobs"].items())
                      if job.get("manifestDigest") and not job.get("deletedAt")), None)
        if model is None:
            return
        for _ in range(3):   # a save after a photo left may answer in another way once more (``evidence_units.unsettled``)
            with store.transaction(self.project):
                pass
        first = self.api.get(f"{self.base}/models/{model}/designation-preview")
        models = self.listed()
        with photo_pages.connection(self.project) as db:
            input_answers.forget(db)
        with store.transaction(self.project):
            pass
        again = self.api.get(f"{self.base}/models/{model}/designation-preview")
        assert (first.status_code, _plain(first.json())) == (again.status_code, _plain(again.json()))
        anew = self.listed()
        assert models == anew, [(one, other) for one, other in zip(models["items"], anew["items"]) if one != other]


def _plain(value):
    if isinstance(value, dict):
        return {key: _plain(own) for key, own in value.items() if "evision" not in key and key not in ("etag", "stamp")}
    return [_plain(own) for own in value] if isinstance(value, list) else value


def _mask(defect):
    import base64
    import io
    from PIL import Image
    image = Image.new("L", (64, 64), 0)
    if defect:
        image.paste(1, (4, 4, 24, 14))
    out = io.BytesIO()
    image.save(out, "PNG")
    return base64.b64encode(out.getvalue()).decode()


def sequence(root, monkeypatch, task, seed, edits, *, restarted=False):
    seen = Counter()
    watch(monkeypatch, seen)
    site = Site(root, task, seed)
    tries = 0
    while sum(site.done.values()) < edits:
        tries += 1
        assert tries < edits * 4, (site.done, site.refused)
        if restarted:
            site.restart(server=tries % 25 == 0)
        try:
            site.edit()
            if tries % 30 == 0:
                site.previewed()
        except BaseException:
            print("edits", dict(site.done), "seed", seed, "try", tries)
            raise
    for name in {*site.USUAL, *site.RARE} - {*site.done, "backup"}:   # a kind that never came to an end by chance
        for _ in range(60):
            if site.edit(name):
                break
    print("RESULT", task, seed, "edits", sum(site.done.values()), dict(site.done), "refused", dict(site.refused), "compared", dict(seen))
    for name in {*site.USUAL, *site.RARE} - {"backup", "purge", "drop", "good"}:
        assert site.done[name] or name in ("rename", "another", "good", "shares"), (name, site.refused)
    return site, seen
