"""Classification policy boundaries. The site supplies synthetic training files, readiness and the prior
field count. The requests, workers, settings, decision records, reports and comparisons are real.
An unexpected setup failure must fail the suite even under a strict expected failure.
"""
import csv
import io
import json
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from backend.api.v2 import decision_records, field_evidence, inspection, leaving, store
from backend.engine import patch_inspection, patch_runtime
from backend.engine.getitune_runtime import Classifier
from backend.tests.test_crosscheck_verdict import decide, terminal
from backend.tests.test_earlier_good_name_by_a_photo_2026_12_26 import (
    CRACK, GOOD, MODEL, OLD, SCRATCH, site,  # noqa: F401
)
from backend.tests.test_model_without_the_good_class_2026_12_26 import choose, earlier_rename, never_learned
from backend.tests.test_team_server import ORIGIN


READ_EVIDENCE = field_evidence.read


class Disagreement(AssertionError):
    """Only a wrong answer, not a broken setup, is an expected failure."""


def expect(actual, expected):
    if actual != expected:
        raise Disagreement(f"{actual!r} != {expected!r}")


def binary(place):
    place.move(CRACK)
    place.train(passGate=dict(normalClass=OLD, cutoff=.7))
    return Path(place.project["models_dir"]) / MODEL


def model(place):
    return f"{place.base}/models/{MODEL}"


def upload(place, picture=None):
    sent = place.api.post(model(place) + "/inspections/upload",
                          files=[("files", ("part.png", picture or place.picture(), "image/png"))])
    run = f"{place.base}/inspections/{sent.raise_for_status().json()['id']}"
    return run, terminal(place.api, run)


def row(place, run):
    item, = place.api.get(run + "/photos").raise_for_status().json()["items"]
    return item


def single(place, picture=None):
    return place.api.post(model(place) + "/predict", files=dict(file=("part.png", picture or place.picture(), "image/png")))


def patch_model(place, monkeypatch):
    root = binary(place)
    (root / "classifier.onnx").unlink()
    (root / "patch.onnx").write_bytes(b"stand-in")
    meta = dict(engine="patch", input_size=[64, 64], classes=[OLD, CRACK], normalClasses=[OLD],
                threshold=.5, task="classification", patchSize=64, stride=64)
    (root / "model_meta.json").write_text(json.dumps(meta))
    rows, defect_photos = [], set()
    for photo in place.state()["photos"].values():
        defect = photo["label"] == CRACK
        if defect:
            defect_photos.add(store.photo_path(place.project, photo).read_bytes())
        rows.append(dict(name=photo["file"], truth=photo["label"], prediction=photo["label"], split="test",
                         confidence=.99, score=.99 if defect else .01, defective=defect, candidates=[],
                         verdict="NG" if defect else "REVIEW", verdictAtThreshold="NG" if defect else "OK"))
    (root / "patch-results.json").write_text(json.dumps(rows))
    # This is now a patch training. Do not keep a whole-photo evaluation of the removed classifier.
    from backend.tests.evaluation_record import measured_files
    with store.edit_job(place.project, MODEL) as entry:
        entry.pop("evaluation")
        entry.update(measured_files(root))

    def predict(self, source, **kwargs):
        score = .99 if source.getvalue() in defect_photos else .01
        return patch_inspection.inspect(source, self.meta, lambda batch: [score] * len(batch), overlay=False)

    monkeypatch.setattr(patch_runtime.Runtime, "predict", predict)


def crack_picture(place):
    photo = next(p for p in place.state()["photos"].values() if p["label"] == CRACK)
    return store.photo_path(place.project, photo).read_bytes()


def forecast(place):
    return place.api.get(model(place) + "/routing-forecast").raise_for_status().json()


def test_patch_forecast(site, monkeypatch):
    place = site(OLD)
    patch_model(place, monkeypatch)
    assert forecast(place)["evaluation"]["rejected"] == 44
    never_learned(place, monkeypatch, None)
    picture = crack_picture(place)
    assert single(place, picture).raise_for_status().json()["reason"] == "normal_label_changed"
    run, summary = upload(place, picture)
    assert summary["counts"] == {"REVIEW": 1} and row(place, run)["reasonCode"] == "normal_label_changed"
    view = forecast(place)["evaluation"]
    html = report(place, model(place))
    fresh = place.api.post(model(place) + "/evaluations").raise_for_status().json()["metrics"]
    assert not fresh.get("failed")
    assert fresh["review"] == fresh["total"] == 50
    stale_report = "<td>재검</td><td>6</td>" in html
    recorded = (view["review"], view["rejected"]) if view is not None else None
    expect((recorded, stale_report), ((50, 0) if view is not None else None, False))


def test_live_rename(site, monkeypatch):
    from backend.tests.test_crosscheck_paths import until
    place = site(OLD)
    binary(place)
    monkeypatch.setattr(Classifier, "predict", lambda self, image: (CRACK, .99))
    place.rename(CRACK, "흠집")
    sent = place.api.post(model(place) + "/inspections/watch", json=dict(folder="cam", quietSeconds=.1))
    run = f"{place.base}/inspections/{sent.raise_for_status().json()['id']}"
    try:
        earlier_rename(place, OLD, CRACK, good=True)
        picture = place.picture()
        assert single(place, picture).raise_for_status().json()["reason"] == "normal_label_changed"
        (place.inbox / "part.png").write_bytes(picture)
        until(lambda: place.api.get(run).json().get("processed") == 1, 60)
        item = row(place, run)
        expect((item["verdict"], item["reasonCode"]), ("REVIEW", "normal_label_changed"))
    finally:
        place.api.post(run + "/cancel")
        until(lambda: not inspection._workers, 60)


def test_replay(site, monkeypatch):
    place = site(OLD)
    binary(place)
    never_learned(place, monkeypatch, None)
    monkeypatch.setattr(Classifier, "predict", lambda self, image: (CRACK, .99))
    assert single(place, crack_picture(place)).raise_for_status().json()["reason"] == "normal_label_changed"
    reply = place.api.post(model(place) + "/evaluations").raise_for_status().json()
    metrics = reply["metrics"]
    assert metrics["total"] == len(metrics["photos"]) == 50
    expect((metrics["review"], {call["verdict"] for call in metrics["photos"]}), (50, {"REVIEW"}))


@pytest.mark.usefixtures("opened_release")
@pytest.mark.xfail(strict=True, raises=Disagreement, reason="G4: the run counts a pass that the photo and CSV withdraw")
def test_rename_stored(site, monkeypatch):
    place = site(OLD)
    binary(place)
    monkeypatch.setattr(Classifier, "predict", lambda self, image: (OLD, .99))
    run, summary = upload(place)
    assert summary["counts"] == {"OK": 1}
    place.rename(CRACK, "흠집")
    earlier_rename(place, OLD, CRACK, good=True)
    item = row(place, run)
    assert item["verdict"] == "REVIEW" and item["recordedVerdict"] == "OK"
    assert exported(place, run)["현재 판정"] == "재검"
    html = report(place, run)
    assert "확인 대기 1장" in html
    assert "<td>확인 대기</td><td>1</td>" in html
    now = place.api.get(run).raise_for_status().json()
    trend = totals(place)
    home, = place.api.get("/api/v2/home").raise_for_status().json()["items"]
    expect((now["counts"], now["reviewCount"], trend["passed"], trend["pending"], home["reviewCount"]),
           ({"REVIEW": 1}, 1, 0, 1, 1))


def report(place, target):
    from backend.tests.test_crosscheck_paths import until
    job = place.api.post(target + "/reports").raise_for_status().json()
    path = place.base + "/report-jobs/" + job["id"]

    def state():
        return place.api.get(path).raise_for_status().json()["state"]

    until(lambda: state() in ("completed", "failed", "aborted"), 60)
    assert state() == "completed"
    return place.api.get(path + "/html").raise_for_status().text


def exported(place, run):
    body = place.api.get(run + "/results.csv").raise_for_status().content.decode("utf-8-sig")
    entry, = csv.DictReader(io.StringIO(body))
    return entry


@pytest.mark.usefixtures("opened_release")
def test_rename_unrelated(site, monkeypatch):
    place = site(OLD)
    place.rename(OLD, GOOD)
    place.move(CRACK)
    place.train(passGate=dict(normalClass=GOOD, cutoff=.7))
    monkeypatch.setattr(Classifier, "predict", lambda self, image: (GOOD, .99))
    picture = place.picture()
    run, summary = upload(place, picture)
    assert summary["counts"] == {"OK": 1}
    with pytest.raises(httpx.HTTPStatusError) as refused:
        place.rename(SCRATCH, OLD)
    assert refused.value.response.json()["code"] == "label_name_used"
    assert single(place, picture).raise_for_status().json()["verdict"] == "OK"
    expect(row(place, run)["verdict"], "OK")


@pytest.mark.usefixtures("opened_release")
def test_single_changed(site, monkeypatch):
    from backend.api.v2 import inspection_region
    place = site(OLD)
    binary(place)
    monkeypatch.setattr(Classifier, "predict", lambda self, image: (OLD, .99))
    assert single(place).raise_for_status().json()["verdict"] == "OK"
    original = inspection_region.recheck

    def change(project, result):
        if result["verdict"] == "OK":
            choose(place, SCRATCH)
        return original(project, result)

    monkeypatch.setattr(inspection_region, "recheck", change)
    picture = place.picture()
    first = single(place, picture).raise_for_status().json()
    second = single(place, picture).raise_for_status().json()
    assert second["reason"] == "normal_label_changed"
    expect(first["verdict"], second["verdict"])


def test_deleted_role(site, monkeypatch):
    from backend.tests.test_api_v2 import move_photos
    place = site(OLD)
    binary(place)
    monkeypatch.setattr(Classifier, "predict", lambda self, image: (OLD, .99))
    good = [pid for pid, p in place.state()["photos"].items() if p["label"] == OLD]
    move_photos(place.api, place.project["id"], good, CRACK).raise_for_status()
    # Persisted result of deleting Fine while FINE was recorded, on the two previous versions.
    with store.transaction(place.project) as state:
        state.update(labels=[SCRATCH, CRACK], normal_label="FINE", explicit_roles=True)
    place.restart()
    assert OLD not in store.all_labels(place.state())
    page = place.api.get(place.base).raise_for_status().json()
    picture = place.picture()
    answer = single(place, picture).raise_for_status().json()
    run, summary = upload(place, picture)
    assert row(place, run).get("verdict") == answer.get("verdict")
    assert place.api.post(place.base + "/labels", json={"name": OLD}).status_code == 409
    reused = place.api.get(place.base).raise_for_status().json()
    again = single(place, picture).raise_for_status().json()
    expect((page.get("normalLabel") in (None, *page["labels"]), answer.get("verdict") == "OK",
            summary["counts"].get("OK", 0), reused.get("normalLabel"), again.get("verdict") == "OK"),
           (True, False, 0, None, False))


def test_metadata(site, monkeypatch):
    place = site(OLD)
    path = binary(place) / "model_meta.json"
    # Keep the HTTP status that an actual caller receives.
    monkeypatch.setattr(place.api._transport, "raise_server_exceptions", False)
    errors = {}
    for shape, data in (("empty", {}), ("null classes", {"classes": None}), ("array", []),
                        ("null gate", {"classes": [OLD, CRACK], "passGate": None}), ("missing ONNX settings", None)):
        if data is None:
            path.unlink()
        else:
            path.write_text(json.dumps(data))
        for url in ("", "/operations-status", "/models"):
            reply = place.api.get(place.base + url)
            if reply.status_code == 500:
                errors[shape, url] = 500
        if shape in ("array", "null classes"):
            reply = place.api.post(model(place) + "/inspections/upload",
                                   files=[("files", ("part.png", place.picture(), "image/png"))])
            if reply.status_code == 500:
                errors[shape, "upload"] = 500
    expect(errors, {})


def ledger_record(place, run):
    key = run.rsplit("/", 1)[1] + "-1"
    with decision_records.connection(store.v2_dir(place.project)) as db:
        return json.loads(db.execute("select body from mes.decisions where id=?", (key,)).fetchone()[0])


@pytest.mark.usefixtures("opened_release")
def test_picture_changes_between_questions(site, monkeypatch):
    place = site(OLD)
    binary(place)
    monkeypatch.setattr(Classifier, "predict", lambda self, image: (OLD, .99))
    picture = place.picture()
    first, one = upload(place, picture)
    second, two = upload(place, picture)
    assert one["counts"] == two["counts"] == {"OK": 1}
    original = ledger_record(place, first)
    with leaving.moment(place.project) as moment:
        assert moment.stops.reason(original) is None
        assert moment.holds()
        decide(place.api, second, two, 1, "NG", 0, override=True, visibleMs=700).raise_for_status()
        assert moment.stops.reason(original)
        assert not moment.holds()
    assert row(place, first)["verdict"] == "REVIEW"
    assert exported(place, first)["현재 판정"] == "재검"


def totals(place):
    return place.api.get(place.base + "/operation-trends").raise_for_status().json()["totals"]


def actual_evidence(place, key):
    with decision_records.connection(store.v2_dir(place.project)) as db:
        facts = field_evidence.summarize(field_evidence.assignments(db, key))
        return facts["caught"], facts["missed"]


def test_evidence_before_and_after(site, monkeypatch):
    place = site(OLD)
    binary(place)
    monkeypatch.setattr(field_evidence, "read", READ_EVIDENCE)
    with store.transaction(place.project) as state:
        state.update(fieldAuditPercent=100)
    monkeypatch.setattr(Classifier, "predict", lambda self, image: (CRACK, .99))
    before, checked = upload(place)
    decide(place.api, before, checked, 1, "NG", 0, visibleMs=700).raise_for_status()
    key = ledger_record(place, before)["fieldAssignment"]["key"]
    assert actual_evidence(place, key) == (1, 0)
    assert forecast(place)["field"]["confirmed"] == 1
    never_learned(place, monkeypatch, None)
    run, summary = upload(place)
    assert summary["reviewCount"] == totals(place)["pending"] == 1
    assert forecast(place)["field"] is None
    html = report(place, run)
    assert "확인 대기 1장" in html
    assert "<td>확인 대기</td><td>1</td>" in html
    assert ledger_record(place, run)["modelWouldPass"] is False
    assert not ledger_record(place, run).get("fieldAssignment")
    assert exported(place, run)["현재 판정"] == "재검"
    assert len(place.api.get(run + "/photos?verdict=REVIEW").json()["items"]) == 1
    decide(place.api, run, summary, 1, "NG", 0, visibleMs=700).raise_for_status()
    assert not ledger_record(place, run).get("fieldAssignment")
    assert actual_evidence(place, key) == (1, 0)
    assert totals(place)["failed"] == 2 and totals(place)["pending"] == 0
    assert exported(place, run)["현재 판정"] == "불합격"
    html = report(place, run)
    assert "확인 대기 0장" in html
    assert "<td>확인 대기</td><td>0</td>" in html
    choose(place, OLD)
    assert actual_evidence(place, key) == (1, 0)
    assert forecast(place)["field"]["confirmed"] == 1
    place.api.delete(before + "/photos/1/decision", params=dict(
        revision=1, policyRevision=checked["policyRevision"])).raise_for_status()
    assert actual_evidence(place, key) == (0, 0)
    assert forecast(place)["field"]["confirmed"] == 0


def gateway(place, picture):
    issued = place.api.post(place.base + "/inference-keys", json={"name": f"사진 {place.n}"}).raise_for_status().json()
    line = TestClient(place.api.app, base_url=ORIGIN)
    try:
        reply = line.post(place.base + "/models/operating/infer",
                          files=dict(file=("part.png", picture, "image/png")),
                          headers={"Authorization": "Bearer " + issued["key"]}).raise_for_status().json()
    finally:
        line.close()
    resumed = place.api.post(place.base + "/inference-keys/" + issued["id"] + "/resume")
    return reply["verdict"], reply.get("reasons"), resumed.status_code


@pytest.mark.usefixtures("opened_release")
def test_unrelated_changes(site, monkeypatch):
    place = site(OLD)
    binary(place)
    monkeypatch.setattr(Classifier, "predict", lambda self, image: (OLD, .99))
    key = forecast(place)["field"]
    place.rename(SCRATCH, "기타")
    place.api.delete(place.base + "/labels", params={"label": "기타"}).raise_for_status()
    place.api.post(place.base + "/labels", json={"name": "신규"}).raise_for_status()
    place.restart()
    assert forecast(place)["field"] == key
    picture = place.picture()
    assert single(place, picture).raise_for_status().json()["verdict"] == "OK"
    assert gateway(place, picture) == ("재검", ["line_pass_not_released"], 200)
    assert upload(place)[1]["counts"] == {"OK": 1}
    monkeypatch.setattr(Classifier, "predict", lambda self, image: (CRACK, .99))
    assert gateway(place, place.picture()) == ("불합격", ["NG"], 200)


@pytest.mark.parametrize("score,verdict", [(.99, "NG"), (.51, "REVIEW")])
def test_proposal(site, monkeypatch, score, verdict):
    place = site("NG")
    place.move(CRACK)
    place.train(passGate=dict(normalClass="NG", cutoff=.7))
    place.rename("NG", GOOD)
    monkeypatch.setattr(Classifier, "predict", lambda self, image: (CRACK, score))
    run, summary = upload(place)
    assert row(place, run)["verdict"] == verdict
    decide(place.api, run, summary, 1, "NG", 0, override=True, visibleMs=700).raise_for_status()
    proposed = place.api.post(place.base + "/field/candidates", json=dict(
        decisionId=run.rsplit("/", 1)[1] + "-1", decisionRevision=1)).raise_for_status().json()
    # The reject is no class. The good label was called that once, and the photo is not offered as a good one.
    assert proposed["proposedLabel"] is None and place.state()["normal_aliases"] == ["NG"]
    pid = proposed["photoId"]
    photo = place.state()["photos"][pid]
    assert not photo.get("label") and not photo.get("pendingLabel")
    named = place.api.patch(place.base + "/photos/" + pid, json=dict(label="NG", revision=photo.get("revision", 0)))
    assert named.status_code == 409 and place.state()["normal_aliases"] == ["NG"]


def test_shapes(site, monkeypatch):
    place = site(OLD)
    binary(place)
    monkeypatch.setattr(Classifier, "predict", lambda self, image: (CRACK, .99))
    run, _ = upload(place)
    root = store.v2_dir(place.project) / "inspections" / run.rsplit("/", 1)[1]
    monkeypatch.setattr(place.api._transport, "raise_server_exceptions", False)
    with inspection.connection(root) as db:
        spec = json.loads(db.execute("select spec from run").fetchone()[0])
    answers = []
    for bad in (None, {"labels": None}, ["old"]):
        saved = dict(spec, policyState=bad)
        if bad is None:
            saved.pop("policyState")
        with inspection.connection(root) as db:
            db.execute("update run set spec=?", (json.dumps(saved),))
            db.commit()
        answers.append([place.api.get(run + page).status_code for page in ("", "/photos", "/results.csv")])
    assert answers[0] == answers[1] == [200, 200, 200]
    expect([code for code in answers[2] if code == 500], [])


@pytest.mark.parametrize("act", ["rename", "new", "move", "photo", "folder", "import"])
def test_frozen_policy_refuses_old_name(site, monkeypatch, act):
    from backend.tests.test_earlier_good_name_by_a_photo_2026_12_26 import (
        asked, folder_read_again, imported, many_photos, one_photo,
    )
    place = site(OLD)
    place.train(passGate=dict(normalClass=OLD, cutoff=None))
    place.rename(OLD, GOOD)
    before = place.state()
    acts = {
        "rename": lambda: place.rename(SCRATCH, OLD),
        "new": lambda: place.api.post(place.base + "/labels", json={"name": OLD}).raise_for_status(),
        "move": lambda: many_photos(place, OLD),
        "photo": lambda: one_photo(place, OLD),
        "folder": lambda: folder_read_again(place, OLD),
        "import": lambda: imported(place, OLD),
    }
    called = []

    def predict(self, image):
        if not called:
            try:
                acts[act]()
            except httpx.HTTPStatusError as error:
                assert error.response.status_code == 409
            called.append(True)
        return CRACK, .99

    monkeypatch.setattr(Classifier, "predict", predict)
    run, summary = upload(place)
    state = place.state()
    assert called and OLD not in store.all_labels(state) and store.normal_label(state) == GOOD
    assert state["normal_aliases"] == [OLD] and state["photos"] == before["photos"]
    assert asked(state) == asked(before)
    assert summary["counts"] == {"NG": 1} and row(place, run)["verdict"] == "NG"
    assert ledger_record(place, run)["verdict"] == "불합격"


@pytest.mark.parametrize("act", ["choose", "clear", "delete"])
def test_frozen_policy(site, monkeypatch, act):
    from backend.tests.test_api_v2 import move_photos
    place = site(OLD)
    place.train(passGate=dict(normalClass=OLD, cutoff=None))
    place.rename(OLD, GOOD)
    if act == "delete":
        good = [pid for pid, p in place.state()["photos"].items() if p["label"] == GOOD]
        move_photos(place.api, place.project["id"], good, CRACK).raise_for_status()
    acts = {
        "choose": lambda: choose(place, SCRATCH),
        "clear": lambda: choose(place, None),
        "delete": lambda: place.api.delete(place.base + "/labels", params={"label": GOOD}).raise_for_status(),
    }
    called = []

    def predict(self, image):
        if not called:
            acts[act]()
            called.append(True)
        return CRACK, .99

    monkeypatch.setattr(Classifier, "predict", predict)
    run, summary = upload(place)
    assert called and summary["counts"] == {"REVIEW": 1}
    assert row(place, run)["reasonCode"] == "normal_label_changed"
    assert not ledger_record(place, run).get("fieldAssignment")


def test_catalogue_labels(site, monkeypatch):
    from backend.api.v2 import photo_pages
    place = site(OLD)
    binary(place)
    monkeypatch.setattr(Classifier, "predict", lambda self, image: (CRACK, .99))
    monkeypatch.setattr(place.api._transport, "raise_server_exceptions", False)
    results = []
    for value in ([], None, [None]):
        with photo_pages.connection(place.project) as db:
            if value == []:
                db.execute("update meta set body=json_remove(body,'$.labels')")
            else:
                db.execute("update meta set body=json_set(body,'$.labels',json(?))", (json.dumps(value),))
        page = place.api.get(place.base).status_code
        reply = place.api.post(model(place) + "/inspections/upload",
                               files=[("files", ("part.png", place.picture(), "image/png"))])
        if reply.status_code == 202:
            terminal(place.api, place.base + "/inspections/" + reply.json()["id"])
        results.append((page, reply.status_code))
    assert results[0] == (200, 202)
    expect([result for result in results if 500 in result], [])


def test_label_with_upload(site, monkeypatch):
    place = site(OLD)
    binary(place)
    place.rename(OLD, GOOD)
    refused = []

    def predict(self, image):
        refused.append(place.api.post(place.base + "/imports", data={"label": OLD},
                                      files=[("files", ("one.png", place.picture(), "image/png"))]).status_code)
        return CRACK, .99

    monkeypatch.setattr(Classifier, "predict", predict)
    run, summary = upload(place)
    assert refused == [409] and place.state()["normal_aliases"] == [OLD]
    assert summary["counts"] == {"NG": 1} and row(place, run)["verdict"] == "NG"


def test_folder_spelling(site, monkeypatch):
    """The stored folder of the good label is written in capitals by hand: it is read as the label it was."""
    place = site(OLD, listed=False)
    place.train(passGate=dict(normalClass=OLD, cutoff=None))

    def predict(self, image):
        root = store.photos_dir(place.project)
        (root / OLD).rename(root / "FINE")
        place.api.post(place.base + "/photos/reindex").raise_for_status()
        return CRACK, .99

    monkeypatch.setattr(Classifier, "predict", predict)
    run, summary = upload(place)
    assert store.normal_label(place.state()) == OLD and "FINE" not in store.all_labels(place.state())
    assert summary["counts"] == {"NG": 1}
    assert row(place, run)["verdict"] == "NG"



def test_checkpoint_replay(site, monkeypatch):
    from types import SimpleNamespace
    from backend.engine import trainer

    place = site(OLD)
    root = binary(place)
    (root / "classifier.onnx").rename(root / "best_model.pt")
    (root / "model_meta.json").unlink()
    (root / "validation_scores.json").unlink()
    (root / "validation-groups.json").unlink()
    monkeypatch.setattr(trainer, "infer", lambda *a, **kw: SimpleNamespace(
        metadata=dict(classes=[OLD, CRACK]), predictions=dict(predicted_class=CRACK, confidence=.99)))
    defects = {pid for pid, photo in place.state()["photos"].items() if photo["label"] == CRACK}
    picture = crack_picture(place)
    assert len(defects) == 44
    assert single(place, picture).raise_for_status().json()["verdict"] == "NG"
    place.rename(CRACK, "흠집")
    earlier_rename(place, OLD, CRACK, good=True)
    assert single(place, picture).raise_for_status().json()["reason"] == "normal_label_changed"
    run, summary = upload(place, picture)
    assert summary["counts"] == {"REVIEW": 1}
    assert row(place, run)["reasonCode"] == "normal_label_changed"
    response = place.api.post(model(place) + "/evaluations").raise_for_status().json()
    saved = place.api.get(model(place) + "/evaluations").raise_for_status().json()
    metrics = next(item["metrics"] for item in saved if item["id"] == response["id"])
    wrong = [item for item in metrics["photos"] if item["photoId"] in defects]
    assert len(wrong) == 44 and {item["prediction"] for item in wrong} == {CRACK}
    expect((metrics["review"], sum(item["verdict"] == "OK" for item in wrong), metrics["missed"]), (50, 0, None))
    page = place.api.get(model(place) + f"/evaluations/{response['id']}/missed")   # nothing was measured, so nothing is listed
    assert page.status_code == 409 and page.json()["code"] == "evaluation_photos_unavailable"
