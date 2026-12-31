"""Second-family review of the evidence-map fixes. Each defect case was a strict expected failure before its fix."""
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import shutil
import sqlite3
import time

from fastapi.testclient import TestClient
from PIL import Image
import pytest

from backend.api.v2 import explanations as api_maps
from backend.api.v2 import image_cache, import_files, inspection, model_manifests, moves, original_transfer, store
from backend.engine import class_activation as cam
from backend.tests.test_api_v2 import server  # noqa: F401
from backend.tests.test_crosscheck_explain_2026_12_20 import JOB, inspected, saved_result, seed
from backend.tests.test_crosscheck_verdict import decide, stand_in, upload
from backend.tests.test_review_pace_2026_12_20 import act, second_item
from backend.tests.test_team_server import login, team  # noqa: F401


# ---------------------------------------------------------------- the two-person check

def join(app, api, base, role):
    user = next(u for u in app.state.accounts.users() if u["username"] == "member")
    api.put(base + "/access/assignment", json={"userId": user["id"], "role": role}).raise_for_status()
    person = TestClient(app, base_url=api.base_url)
    person.headers.update(login(person, "member"))
    return person


@pytest.mark.parametrize("role,blind", [("inspector", True), ("inspector", False), ("manager", True)])
def test_second_person_cannot_obtain_the_map_before_deciding(team, monkeypatch, role, blind):  # noqa: F811
    app, first = team
    first.headers.update(login(first, "admin"))
    _, _, _, url = inspected(app.state.core, first, monkeypatch)
    run = url.split("/photos/")[0]
    base = run.split("/inspections/")[0]
    second = join(app, first, base, role)
    first.put(base + "/review/settings", json={"secondCheckPercent": 100, "secondCheckBlind": blind}).raise_for_status()

    def row(client):
        return client.get(run + "/photos").json()["items"][0]

    # Nobody has decided yet: this is an ordinary first look and the map is offered. An inspector who is not told of a first
    # opinion gets none: they would learn of the opinion from a map that disappears.
    untold = blind and role == "inspector"
    before = row(second).get("explanationUrl"), second.get(url).json()
    assert (bool(before[0]), before[1]["available"]) == (not untold, not untold)
    decide(first, run, first.get(run).json(), 1, "NG", 0, visibleMs=900).raise_for_status()

    assert row(second).get("explanationUrl") is None
    status = second.get(url)
    assert not untold or status.json() == before[1]
    assert not status.json().get("available") and not status.json().get("mapUrl"), status.text
    picture = second.get(url + ".png")
    assert picture.status_code in (403, 422) and picture.headers["content-type"] != "image/png"
    # The other photo is not being checked, and the first person has already seen this one.
    assert second.get(url.replace("/1/", "/2/")).json()["available"] is not untold
    assert row(first)["explanationUrl"] and first.get(url + ".png").is_success

    item = second_item(second, base)
    act(second, base, item, "claim").raise_for_status()
    assert not second.get(url).json().get("available")
    answer = dict(verdict="NG", visibleMs=900) if blind else dict(visibleMs=900)
    act(second, base, item, "decide" if blind else "agree", **answer).raise_for_status()
    assert row(second)["explanationUrl"] and second.get(url + ".png").is_success


# ---------------------------------------------------------------- the map says what it describes

def test_the_response_names_the_answer_the_map_argues_for(server, monkeypatch):  # noqa: F811
    api = server[1]
    _, _, _, url = inspected(*server, monkeypatch)
    computed, cached = api.get(url).json(), api.get(url).json()
    assert computed["available"] and cached["available"]
    assert computed["target"] == cached["target"] == "NG"


# ---------------------------------------------------------------- the cost of looking again

def test_looking_again_does_not_read_unchanged_model_files_again(server, monkeypatch):  # noqa: F811
    from types import SimpleNamespace

    from backend.engine import model_files
    project, _, _, url = inspected(*server, monkeypatch)
    # Whatever reads a model file as a whole reports it here.
    api, keep, hashed = server[1], model_files._keep, []
    monkeypatch.setattr(model_files, "_keep", lambda path, *rest: hashed.append(Path(path)) or keep(path, *rest))
    weights = Path(project["models_dir"]) / JOB / "classifier.onnx"
    # A file written a moment ago is read every time: its next change could carry the same time.
    assert api.get(url).json()["available"] and api.get(url).json()["available"]
    assert hashed.count(weights) >= 4
    monkeypatch.setattr(model_files, "time", SimpleNamespace(time_ns=lambda: time.time_ns() + 60 * 10 ** 9))
    # Once the file is no longer new, one request reads it once: for its identity and for the map together.
    hashed.clear()
    assert api.get(url).json()["available"]
    assert hashed.count(weights) == 1
    hashed.clear()
    assert api.get(url).json()["available"] and api.get(url + ".png").is_success
    assert weights not in hashed
    # Other bytes with the same size and modification time are noticed.
    before, data = weights.stat(), bytearray(weights.read_bytes())
    data[-1] ^= 1
    weights.write_bytes(data)
    os.utime(weights, ns=(before.st_atime_ns, before.st_mtime_ns))
    assert (weights.stat().st_size, weights.stat().st_mtime_ns) == (before.st_size, before.st_mtime_ns)
    api.get(url)
    assert weights in hashed


# ---------------------------------------------------------------- looking is only a read

def _database(path):
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        tables = sorted(db.execute("SELECT type,name,sql FROM sqlite_master"), key=repr)
        rows = {}
        for kind, name, _ in tables:
            if kind == "table":
                rows[name] = sorted(map(repr, db.execute(f'SELECT * FROM "{name}"')))
        return tables, rows


def facts(project):
    """Every stored fact: all rows and schemas of all databases, and the content of every other file."""
    from backend.engine.job_store import ledger
    found = {"ledger": _database(Path(ledger().path))}
    folder = Path(project["project_dir"])
    for path in sorted(folder.rglob("*")):
        name = str(path.relative_to(folder))
        if path.is_dir() or path.name.endswith(("-wal", "-shm", "-journal", ".lock")):
            continue
        found[name] = (_database(path) if path.suffix == ".sqlite"
                       else hashlib.sha256(path.read_bytes()).hexdigest())
    return found


STATES = ["finished", "accepted", "worker_died", "worker_died_before_upgrade", "earlier_version", "return_queued",
          "staging_left", "originals_unfinished"]


@pytest.mark.parametrize("state", STATES)
def test_opening_maps_changes_no_stored_fact_and_starts_no_work(server, monkeypatch, tmp_path, state):  # noqa: F811
    app, api = server
    monkeypatch.setattr(image_cache, "THUMBNAIL_CACHE_DIR", tmp_path / "cache")
    unfinished = state in ("accepted", "worker_died", "worker_died_before_upgrade")
    if unfinished:
        project, base, _ = seed(app, api)
        with monkeypatch.context() as patch:
            stand_in(patch, lambda _: dict(prediction="NG", confidence=.9, verdict="REVIEW"))
            patch.setattr(inspection, "launch", lambda *args: None)
            run = upload(api, base, ["a.png", "b.png"], model=JOB)
        root = inspection.home(project) / run.split("/")[-1]
        if state != "accepted":
            with inspection.connection(root) as db:
                judged = dict(prediction="NG", confidence=.9, verdict="REVIEW")
                inspection.carry.record_digest(judged, (root / "1").read_bytes())   # as the worker does
                db.execute("UPDATE photos SET result=? WHERE id=1", (json.dumps(judged),))
                # The worker writes the evidence with the result, including which model files judged the photo.
                db.execute("create table if not exists evidence(pid integer primary key, details text not null)")
                spec = json.loads(db.execute("SELECT spec FROM run").fetchone()[0])
                inspection.carry.write(db, 1, dict(
                    inspection.carry.evidence((root / "1").read_bytes(), spec, {}, None),
                    mapModel=api_maps.model_files.fingerprint(Path(project["models_dir"]) / JOB)))
            inspection.transition(root.name, "start")
            inspection.inspection_counts.ensure(root)
    else:
        project, _, root, url = inspected(app, api, monkeypatch)
        run = url.split("/photos/")[0]
    v2 = store.v2_dir(project)
    if state in ("earlier_version", "worker_died_before_upgrade"):
        Image.new("I;16", (16, 16)).save(root / "2", format="TIFF")
        with inspection.connection(root) as db:
            db.execute("DROP INDEX invalidated_input_ids")
    elif state == "return_queued":
        with closing(sqlite3.connect(v2 / inspection.decision_records.FILE)) as db, db:
            columns = {c[1] for c in db.execute("PRAGMA table_info(carry_pending)")}
            assert {"run", "pid"} <= columns
            db.execute("INSERT INTO carry_pending(run,pid,reason,actor) VALUES(?,1,'changed_evidence','t')", (root.name,))
    elif state == "staging_left":
        shutil.copytree(root, inspection.home(project) / ("." + "0" * 32))
    elif state == "originals_unfinished":
        (v2 / "originals-ready").unlink()

    started = []
    for module, name in ((inspection, "launch"), (inspection, "recover_staging"), (moves, "recover"),
                         (import_files, "recover"), (original_transfer, "start")):
        monkeypatch.setattr(module, name, lambda *args, _n=name, **kwargs: started.append(_n))
    before = facts(project)
    answers = []
    for pid in (1, 2, 99):
        for tail in ("/explanation", "/explanation.png", "/explanation"):
            answers.append(api.get(f"{run}/photos/{pid}{tail}"))
    for tail in ("", "/map.png"):
        answers.append(api.get(f"/api/v2/projects/{project['id']}/models/{JOB}/explanations/photos/p_{'2' * 32}{tail}"))
    assert all(a.status_code in (200, 404, 422) for a in answers), [a.text for a in answers]
    assert answers[0].json()["available"] is (state in ("finished", "worker_died", "staging_left", "originals_unfinished"))
    assert started == []
    after = facts(project)
    assert after.keys() == before.keys()
    assert [name for name in before if after[name] != before[name]] == []


def test_a_catalogue_of_an_earlier_version_is_upgraded_at_start_not_by_a_map(server, monkeypatch):  # noqa: F811
    """Opening any project address checks an earlier catalogue once. The service start does it before any request."""
    app, api = server
    project, _, _, _ = inspected(app, api, monkeypatch)
    catalogue = store.v2_dir(project) / "catalog.sqlite"

    def indexed():
        with closing(sqlite3.connect(catalogue)) as db:
            return bool(db.execute("SELECT 1 FROM sqlite_master WHERE name='photo_input_issues'").fetchone())

    with closing(sqlite3.connect(catalogue)) as db, db:
        db.execute("DROP INDEX photo_input_issues")
    assert not indexed()
    inspection.recover_watches(app)
    assert indexed()


def test_opening_result_maps_changes_no_stored_fact(server, monkeypatch, tmp_path):  # noqa: F811
    monkeypatch.setattr(image_cache, "THUMBNAIL_CACHE_DIR", tmp_path / "cache")
    project, _, _, _, url = saved_result(*server, monkeypatch, "automatic")
    before = facts(project)
    assert server[1].get(url).json()["available"] and server[1].get(url + "/map.png").is_success
    assert facts(project) == before


# ---------------------------------------------------------------- the pixels the verdict was made from

@pytest.mark.parametrize("orientation", [1, 3, 6, 8])
def test_inspection_map_explains_the_pixels_the_verdict_was_made_from(server, monkeypatch, orientation):  # noqa: F811
    """The author's lead: an EXIF photo might be judged as stored but explained upright. The real prediction path runs."""
    import io

    import numpy as np
    from PIL import ImageOps
    from backend.api.v2 import explanations
    from backend.engine.getitune_runtime import Classifier
    from backend.tests.test_crosscheck_verdict import terminal

    app, api = server
    project, base, model = seed(app, api)
    photo = Image.new("RGB", (80, 40), (80, 0, 0))
    photo.paste((180, 0, 0), (0, 0, 40, 20))
    photo.paste((255, 0, 0), (40, 20, 80, 40))
    exif = Image.Exif()
    exif[274] = orientation
    stream = io.BytesIO()
    photo.save(stream, "PNG", exif=exif)
    judged, explained = [], []
    predict, explain = Classifier.predict, explanations.explain
    monkeypatch.setattr(Classifier, "predict",
                        lambda self, image: judged.append(np.array(image.convert("RGB"))) or predict(self, image))
    monkeypatch.setattr(explanations, "explain", lambda m, image, target, **kwargs: explained.append(
        (np.array(ImageOps.exif_transpose(image).convert("RGB")), target)) or explain(m, image, target, **kwargs))
    monkeypatch.setattr(inspection.routes, "_model", lambda *args, **kwargs: {})
    sent = api.post(base + f"/models/{JOB}/inspections/upload", files=[("files", ("a.png", stream.getvalue(), "image/png"))])
    run = base + "/inspections/" + sent.json()["id"]
    terminal(api, run)
    row, = api.get(run + "/photos").json()["items"]
    assert row["prediction"] in ("NG", "OK"), row
    picture = api.get(row["explanationUrl"] + ".png")
    assert picture.is_success, picture.text
    (pixels, target), = explained
    assert target == row["prediction"]
    np.testing.assert_array_equal(pixels, judged[-1])
    # And the picture lies on the upright photo the screen shows.
    with Image.open(io.BytesIO(picture.content)) as layer, Image.open(io.BytesIO(stream.getvalue())) as opened:
        upright = ImageOps.exif_transpose(opened).size
        assert layer.width * upright[1] == layer.height * upright[0]


def test_a_result_photo_says_whether_the_model_answered_good(server, monkeypatch):  # noqa: F811
    """The screen keeps the map of a good answer off, also after the good label was renamed."""
    project, model, _, _, _ = saved_result(*server, monkeypatch, "plain")
    frozen = model_manifests.model_state(project, JOB)

    def answered(answer, **labels):
        state = dict(frozen, photos=dict(frozen["photos"]), jobs=json.loads(json.dumps(frozen["jobs"]))) | labels
        state["jobs"][JOB]["evaluation"]["predictionRows"][0]["prediction"] = answer
        return api_maps.result_photos(project, model, JOB, state)[0]["answeredGood"]

    good, bad = "OK", next(name for name in model.metadata["classes"] if name != "OK")
    assert answered(good, normal_label="OK") is True
    assert answered(bad, normal_label="OK") is False
    assert answered(good, normal_label="양품", normal_aliases=["OK"]) is None  # OK is still another label's
    renamed = dict(photos={pid: dict(photo, label="양품") for pid, photo in frozen["photos"].items()},
                   labels=["양품", bad], labelRenames=[["OK", "양품"]])
    assert answered(good, normal_label="양품", normal_aliases=["OK"], **renamed) is True
    assert answered(good, normal_label=None, explicit_roles=True) is None


def test_evaluation_and_inspection_judge_the_same_picture(server, monkeypatch):  # noqa: F811
    project, _, path, evaluated, _ = saved_result(*server, monkeypatch, "rotation")
    monkeypatch.setattr(inspection.routes, "_model", lambda *args, **kwargs: {})
    judged = inspection.routes._predict_model(None, project, JOB, path.read_bytes(), "a.png")
    assert judged["prediction"] == evaluated
