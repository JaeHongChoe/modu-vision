"""Independent checks on the joint tree. Synthetic records only."""
import hashlib
import unicodedata

import pytest

from backend.api.v2 import classification_gate, designation, label_names, routes, store, verdict
from backend.engine.getitune_runtime import Classifier
from backend.tests.test_earlier_good_name_by_a_photo_2026_12_26 import GOOD, MODEL, site  # noqa: F401


# Own copies of two small helpers: this file imports from no other cross-check.
def _three_classes(place):
    from backend.api.v2 import model_manifests

    place.train(engine="frozen_classifier", recipe="frozen_resnet18", pretrained=True, targetReviewShare=.1,
                passGate=dict(cutoff=.91, normalClass=GOOD, trainingDefectGroups=44, allowedTrainingMisses=0,
                              trainingMissTarget=.05, cutoffMethod="above_every_training_defect"))
    # The training route copies the input orientation into the job as well as the manifest.
    with store.edit_job(place.project, MODEL) as entry:
        manifest = model_manifests.read(place.project, entry["manifestDigest"])
        assert manifest[model_manifests.PIXELS] == model_manifests.UPRIGHT
        entry[model_manifests.PIXELS] = manifest[model_manifests.PIXELS]


def _predict(place, monkeypatch, picture):
    monkeypatch.setattr(Classifier, "predict", lambda *_: (GOOD, 1.))
    reply = place.api.post(f"{place.base}/models/{MODEL}/predict", files=dict(file=("part.png", picture, "image/png")))
    answer = reply.raise_for_status().json()
    if answer["verdict"] == "OK":
        assert designation.operating_criterion(place.project, place.state(), MODEL)["rule"] == "stored_evaluation"
    return answer["verdict"]


def nfd(name):
    return unicodedata.normalize("NFD", name)


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("third", [False, True], ids=["two-defects", "three-spellings-of-good"])
@pytest.mark.xfail(strict=True, raises=AssertionError, reason="Q1 Distinct old defect classes collapse into one learned name")
def test_another_defect_class(site, monkeypatch, third):  # noqa: F811
    place = site(GOOD)
    learned, new = (nfd(GOOD), nfd(GOOD[0]) + GOOD[1]) if third else ("균열", nfd("균열"))
    with store.transaction(place.project) as state:
        if third:
            state["labels"].remove("긁힘")
            state["labels"].append(learned)
            for row in state["photos"].values():
                if row["label"] == "긁힘":
                    row["storageFolder"] = "긁힘"
                    row["label"] = learned
        state["labels"].append(new)
    _three_classes(place)
    picture = place.picture()
    before = _predict(place, monkeypatch, picture)
    pid = "p_" + "f" * 32
    with store.transaction(place.project) as state:
        photo = dict(file="extra.png", name="extra.png", label=None, split=None, width=64, height=64,
                     added_at=2000., revision=1, sha256=hashlib.sha256(picture).hexdigest())
        store.photo_path(place.project, photo).parent.mkdir(parents=True, exist_ok=True)
        store.photo_path(place.project, photo).write_bytes(picture)
        state["photos"][pid] = photo
    place.api.patch(f"{place.base}/photos/{pid}", json=dict(
        revision=1, label=new, expectedNormal=False)).raise_for_status()
    state = place.state()
    if before != "OK" or new not in state["photoLabels"] or learned not in state["photoLabels"]:
        pytest.fail("No eligible baseline or both defect classes not present")
    actual = _predict(place, monkeypatch, picture), designation.unlearned(place.project, state, MODEL)
    print("Q1", third, actual)
    assert actual == ("REVIEW", "label_added_after_training")


@pytest.mark.xfail(strict=True, raises=routes.ApiV2Error, reason="Q2 The destination check calls both labels good")
def test_destination_agrees_with_verdict():
    state = dict(labels=["good", "Good"], photos={}, normal_label="Good")
    assert verdict.project_normal_classes(state["labels"], state) == {"Good"}
    routes.check_destination(state, "good", False)


@pytest.mark.xfail(strict=True, reason="Q3 Verdict and evaluation disagree on an unlisted alternate spelling")
def test_one_spelling():
    state = dict(labels=[GOOD], photos={}, normal_label=GOOD)
    from backend.api.v2 import inspection_region
    if not inspection_region.evaluation_answers("classification", state).called_good(nfd(GOOD)):
        pytest.fail("Missing evaluation control")
    assert not label_names.apart(state)
    assert verdict.project_normal_classes([nfd(GOOD)], state) == {nfd(GOOD)}


@pytest.mark.parametrize("good", ["Good", "good"])
def test_recorded_role_wins(good):
    state = dict(labels=["good", "Good"], photos={}, normal_label=good)
    assert store.all_labels(state) == ["Good", "good"]
    assert store.normal_label(state) == good
    assert label_names.apart(state) == set(state["labels"]) - {good}


def test_names_and_old_model():
    state = dict(labels=["Good", "Fault"], photos={}, normal_label="Good", photoLabels=["Good", "Fault"],
                 labelRenames=[["Scratch", "Fault"]])
    assert not classification_gate.unlearned_defect(state, ["Good", "Scratch"])
    for other in ("Ｇｏｏｄ", "Go od", "good"):
        current = dict(state, labels=[*state["labels"], other], photoLabels=[other])
        assert classification_gate.unlearned_defect(current, ["Good", "Scratch"])
        assert not classification_gate.unlearned_defect(current, ["Good", other])
    assert store.clean_label("  Good ") == "Good"


PROJECTS = "/api/v2/projects"
KEY = {"Idempotency-Key": "late"}
CREATE = dict(headers=KEY, json=dict(name="늦은 요청"))


@pytest.mark.parametrize("damage", ["write", "truncated"])
@pytest.mark.xfail(strict=True, raises=AssertionError, reason="Q4 Deletion succeeds with no readable receipt")
def test_lost_project_record(tmp_path, monkeypatch, damage):
    from backend.api.v2 import project_removal
    from backend.tests.test_one_press_one_thing_2026_12_29 import client

    root = tmp_path / "projects"
    api = client(root)
    pid = api.post(PROJECTS, **CREATE).raise_for_status().json()["id"]
    record = root / project_removal.RECORD
    if damage == "write":
        monkeypatch.setattr(project_removal, "open", lambda *_a, **_k: (_ for _ in ()).throw(OSError()), raising=False)
    result = api.delete(f"{PROJECTS}/{pid}").raise_for_status().json()
    if damage == "write":
        monkeypatch.delattr(project_removal, "open")
    else:
        record.write_bytes(record.read_bytes()[:-10])
    again = client(root).post(PROJECTS, **CREATE)
    print("Q4", damage, result["complete"], again.status_code, again.json().get("id") == pid)
    assert (result["complete"], again.status_code, again.json().get("id") == pid) == (True, 410, False)


def test_intact_receipts_after_restore(tmp_path, monkeypatch):
    from backend import team_restore
    from backend.tests.test_one_press_one_thing_2026_12_29 import client

    from backend.tests.test_api_v2 import folder_drop

    root, archive = tmp_path / "data", tmp_path / "copy.tar.gz"
    api = client(root / "projects")
    pid = api.post(PROJECTS, **CREATE).raise_for_status().json()["id"]
    api.delete(f"{PROJECTS}/{pid}").raise_for_status()
    paths = []
    for name in ("첫째", "둘째"):
        pid = api.post(PROJECTS, json=dict(name=name)).raise_for_status().json()["id"]
        files, data = folder_drop(per_label=1, offset=100)
        api.post(f"{PROJECTS}/{pid}/imports", files=files, data=data).raise_for_status()
        paths.append(f"{PROJECTS}/{pid}/snapshots")
        sid = api.post(paths[-1], **CREATE).raise_for_status().json()["id"]
        if len(paths) == 1:
            api.delete(f"{paths[-1]}/{sid}").raise_for_status()
    monkeypatch.setattr(team_restore, "COPY_PAUSE", 0)
    assert team_restore.backup(root, archive)["result"] == "succeeded"
    restored = tmp_path / "restored"
    team_restore.restore(restored, archive)
    api = client(restored / "projects")
    assert api.post(PROJECTS, **CREATE).status_code == 410
    assert api.post(paths[0], **CREATE).status_code == 410
    assert api.post(paths[1], **CREATE).json()["id"] == sid


@pytest.fixture
def catalogue(tmp_path):
    from backend.tests.label_save_sequences import Site
    return Site(tmp_path / "data", "classification", 3)


def reference(place, name):
    pid = next(pid for pid, row in place.rows().items() if row["label"] == "NG")
    return place.api.post(place.base + "/defect-book/classes/references", params=dict(cls=name), headers=KEY,
                          json=dict(photoId=pid, kind="defect", caption="기준"))


@pytest.mark.xfail(strict=True, raises=AssertionError, reason="Q5 Live reference lookup only searches one class")
def test_reference_number_changes_class(catalogue):
    reference(catalogue, "NG").raise_for_status()
    assert reference(catalogue, "점").status_code == 409


@pytest.mark.xfail(strict=True, raises=AssertionError, reason="Q6 A removed class hides the deleted receipt")
def test_reference_class_gone(catalogue):
    name = "빈 종류"
    with store.transaction(catalogue.project) as state:
        state["labels"].append(name)
    reference(catalogue, name).raise_for_status()
    with store.transaction(catalogue.project) as state:
        state["labels"].remove(name)
    catalogue.api.delete(catalogue.base + "/defect-book/classes", params=dict(cls=name)).raise_for_status()
    reply = reference(catalogue, name)
    assert (reply.status_code, reply.json()["code"]) == (410, "request_item_deleted")


@pytest.mark.xfail(strict=True, raises=AssertionError, reason="Q7 An old bare import receipt answers another person")
def test_same_legacy_import(catalogue):
    from backend.tests.test_late_requests_2026_12_30 import drop
    first = drop(catalogue, catalogue.api, "late", 170).raise_for_status().json()
    with store.transaction(catalogue.project) as state:
        keys = state["import_keys"]
        keys["late"] = keys.pop(next(iter(keys)))
    catalogue.restart(server=True)
    other = drop(catalogue, catalogue.member, "late", 170).raise_for_status().json()
    print("Q7", other["id"] == first["id"], other.get("idempotentReplay"))
    assert other["id"] != first["id"]


@pytest.mark.xfail(strict=True, raises=AssertionError, reason="Q8 Old imports are made a second time")
def test_evicted_import(catalogue):
    from backend.tests.test_late_requests_2026_12_30 import drop
    first = drop(catalogue, catalogue.api, "late", 170).raise_for_status().json()
    with store.transaction(catalogue.project) as state:
        keys = state["import_keys"]
        row = next(iter(keys.values()))
        for n in range(routes.IDEMPOTENCY_KEPT - 1):
            keys[str(n)] = dict(row, at=row["at"] + 1)
    drop(catalogue, catalogue.member, "next", 180).raise_for_status()
    before = len(catalogue.rows())
    replay = drop(catalogue, catalogue.api, "late", 170).raise_for_status().json()
    print("Q8", replay["id"] == first["id"], len(catalogue.rows()) - before)
    assert (replay["id"], len(catalogue.rows())) == (first["id"], before)


@pytest.mark.usefixtures("opened_release")
@pytest.mark.xfail(strict=True, raises=AssertionError, reason="Q9 An intact older tally hides a correction")
def test_previous_base(site, monkeypatch):  # noqa: F811
    from backend.api.v2 import input_answers, model_manifests, photo_pages
    place = site(GOOD)
    _three_classes(place)
    state = place.state()
    digest = state["jobs"][MODEL]["manifestDigest"]
    pid, row = next((pid, p) for pid, p in state["photos"].items() if p["label"] == GOOD and p["split"] == "test")
    photo = store.photo_path(place.project, row).read_bytes()
    with photo_pages.connection(place.project) as db:
        raw, = db.execute("SELECT body FROM photo_answers WHERE name=?", (input_answers.BASE,)).fetchone()
        if digest not in input_answers._load(db, input_answers.BASE)["tallies"]:
            pytest.fail("The initial tally was not kept")
    place.api.patch(f"{place.base}/photos/{pid}", json=dict(revision=row["revision"], label="균열")).raise_for_status()
    if _predict(place, monkeypatch, photo) != "REVIEW":
        pytest.fail("No initial hold")
    with photo_pages.connection(place.project) as db:
        db.execute("UPDATE photo_answers SET body=? WHERE name=?", (raw, input_answers.BASE))
    other = place.scratches()[0]["id"]
    with store.transaction(place.project, few=True) as state:
        state["photos"][other]["revision"] += 1
    saved = place.state()
    full = dict(saved)
    with photo_pages.connection(place.project) as db:
        model_manifests.compare_inputs(place.project, full, db)
    if full["evaluationInputs"][digest] != dict(change="labels", photos=1):
        pytest.fail("No difference on full count")
    actual = _predict(place, monkeypatch, photo), saved["evaluationInputs"][digest]
    print("Q9", actual)
    assert actual == ("REVIEW", full["evaluationInputs"][digest])


def test_scope_of_count_proof():
    import sqlite3
    from contextlib import closing
    from backend.api.v2 import input_answers as kept

    with closing(sqlite3.connect(":memory:")) as first, closing(sqlite3.connect(":memory:")) as second:
        for db in (first, second):
            db.execute("CREATE TABLE photo_answers(name TEXT PRIMARY KEY, body TEXT)")
        kept._store(first, kept.BASE, dict(tallies={"one": [1]}))
        raw, = first.execute("SELECT body FROM photo_answers").fetchone()
        for name, text, accepted in [(kept.BASE, raw, True), (kept.SUMS, raw, False),
                                     (kept.BASE, raw[:-5] + "!", False), (kept.BASE, raw.replace("[1]", "[0]"), False)]:
            second.execute("INSERT OR REPLACE INTO photo_answers VALUES(?,?)", (name, text))
            assert (kept._load(second, name) is not None) is accepted


def test_corrections_in_receipt(catalogue):
    from backend.api.v2 import evaluation_jobs
    project = catalogue.project
    current = evaluation_jobs.asked_now(project)
    assert current == evaluation_jobs.asked_now(project)
    pid = next(iter(catalogue.rows()))
    for value in ("label", "split", "role", "threshold", "region", "class", "delete"):
        with store.transaction(project) as state:
            row = state["photos"][pid]
            if value == "label":
                row["label"] = "NG" if row["label"] == "OK" else "OK"
            elif value == "split":
                row["split"] = "test" if row["split"] != "test" else "train"
            elif value == "role":
                state["normalRevision"] = state.get("normalRevision", 0) + 1
            elif value == "threshold":
                state["review_threshold"] = .97
            elif value == "region":
                state["inspectionRegion"] = {"revision": 3}
            elif value == "class":
                state["labels"].append("new")
            else:
                del state["photos"][pid]
        changed = evaluation_jobs.asked_now(project)
        assert changed != current, value
        current = changed


def request_for(catalogue, monkeypatch):
    from types import SimpleNamespace
    monkeypatch.setattr(routes, "_project", lambda *_: catalogue.project)
    return SimpleNamespace(headers={"idempotency-key": "same"}, state=SimpleNamespace())


@pytest.mark.xfail(strict=True, raises=AssertionError, reason="Q10 Deleted model still answers a reevaluation")
def test_removed_model_receipt(catalogue, monkeypatch):
    from backend.api.v2 import evaluation_jobs
    request = request_for(catalogue, monkeypatch)
    project = catalogue.project
    mid = next(iter(store.read_state(project)["jobs"]))
    monkeypatch.setattr(routes, "_reevaluate", lambda *_: dict(modelId=mid, rankingAllowed=True))
    routes.reevaluate(project["id"], mid, request, None)
    with store.edit_job(project, mid) as job:
        job["deletedAt"] = "2026-12-30T00:00:00Z"
    evaluation_jobs.forget(project, mid)
    try:
        replay = routes.reevaluate(project["id"], mid, request, None)
    except routes.ApiV2Error as exc:
        assert exc.status == 410
    else:
        assert replay.get("deletedAt"), replay


@pytest.mark.xfail(strict=True, raises=AssertionError, reason="Q11 New unseen revision conflicts under the same number")
def test_new_unseen_revision(catalogue, monkeypatch):
    from backend.api.v2 import evaluation_jobs, unseen_comparison as unseen
    request = request_for(catalogue, monkeypatch)

    def start(request, project, body, receipt):
        return evaluation_jobs.run(project, "comparison", lambda: dict(revision=body.revision), receipt=receipt)
    monkeypatch.setattr(unseen, "_begin_comparison", start)
    for revision in ("a" * 64, "b" * 64):
        body = unseen.UnseenRequest(models=["one", "two"], revision=revision)
        try:
            reply = unseen.compare_unseen(catalogue.id, request, body)
        except routes.ApiV2Error as exc:
            if exc.code != "idempotency_conflict":
                raise
            reply = dict(error=exc.code)
        assert reply == dict(revision=revision)


@pytest.mark.xfail(strict=True, reason="Q12 Failed comparison replays as running")
def test_failed_receipt(catalogue):
    import json
    from backend.api.v2 import evaluation_jobs as jobs
    number = "a" * 64
    jobs._write(catalogue.project, dict(id="eval_" + number[:32], projectId=catalogue.id, inputDigest="f",
                                       kind="comparison", state="failed", stage="failed"))
    reply = jobs.previous(catalogue.project, number, "f")
    assert json.loads(reply.body)["state"] == "failed"


@pytest.mark.xfail(strict=True, reason="Q16 A default pytest suffix is outside the backend matrix")
def test_suffix_file(tmp_path):
    from scripts.ci import suite
    folder = tmp_path / "backend/tests"
    folder.mkdir(parents=True)
    (folder / "sample_test.py").write_text("def test_it(): pass\n")
    assert "backend/tests/sample_test.py" in suite.discover("backend", tmp_path)


@pytest.mark.xfail(strict=True, reason="Q17 A module imported by ordinary import is not followed")
def test_module_import(tmp_path):
    from scripts.ci import suite
    folder = tmp_path / "backend/tests"
    folder.mkdir(parents=True)
    (folder / "support.py").write_text("import os\nENGINE = os.getenv('MODU_" + "GETITUNE_PYTHON')\n")
    (folder / "test_sample.py").write_text(
        "import pytest\nimport backend.tests.support as support\n"
        "@pytest.mark.skipif(not support.ENGINE, reason='engine')\ndef test_it(): pass\n")
    assert "backend/tests/test_sample.py" in suite.discover("engine", tmp_path)


def test_space_retry(tmp_path, monkeypatch):
    from types import SimpleNamespace
    from backend.api.v2 import upgrade_space
    starts = []

    def start():
        starts.append(True)
        raise RuntimeError("start")
    monkeypatch.setattr(upgrade_space, "threading", SimpleNamespace(Thread=lambda **_: SimpleNamespace(start=start)))
    for _ in range(2):
        assert upgrade_space.notice(tmp_path) is None
    assert len(starts) == 2 and tmp_path not in upgrade_space._active


@pytest.mark.usefixtures("opened_release")
def test_result_and_report_after_twin_edit(site, monkeypatch):  # noqa: F811
    from backend.api.v2 import report_tables

    place = site(GOOD)
    with store.transaction(place.project) as state:
        state["labels"].append(nfd(GOOD))
    _three_classes(place)
    assert _predict(place, monkeypatch, place.picture()) == "OK"
    state = place.state()
    pid, row = next((pid, p) for pid, p in state["photos"].items() if p["label"] == GOOD)
    place.api.patch(f"{place.base}/photos/{pid}", json=dict(
        revision=row["revision"], label=nfd(GOOD), expectedNormal=False)).raise_for_status()
    result = place.api.get(f"{place.base}/models/{MODEL}/results").raise_for_status().json()
    assert result["evaluationRequired"]["change"] == "labels"
    assert not result.get("currentEvaluation")
    _, _, _, policy, rows, _ = report_tables.model_rows(None, place.project, MODEL, recorded_result=result)
    assert policy["automaticPassSuspended"] and rows and all(row["verdict"] != "OK" for row in rows)
