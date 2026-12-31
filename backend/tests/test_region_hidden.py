"""A project that hides something from the model gives no automatic pass, on any route.

Owner decision of 2026-12-22: "A project that has a hidden area (가리고 검사하지 않음) gives no automatic pass, on any
route: folder, live, single photo, line and its resend, carried answers, copies, exports. A would-be pass is a re-check
with one fixed reason. ... Projects without a hidden area are unaffected." And: "whatever is computed from stored
results states the region revision it was computed under and is not used as present evidence under another revision."
"""
import csv
import importlib.util
import io
import json
import time
import uuid
from pathlib import Path
from types import SimpleNamespace

import cv2
import numpy as np
import pytest
from fastapi import Request, UploadFile
from PIL import Image

from backend.api.v2 import (acceleration, calibration, decision_reasons, decision_records, designation, inspection,
                            inspection_folders, inspection_region, line_inference, localization_gate, model_manifests, packages, pass_stops,
                            report_cover, report_tables, routes, store, training_options)
from backend.api.v2.errors import ApiV2Error
from backend.api.v2.sample_project import PHOTOS
from backend.tests.photo_shown import look
from backend.tests.test_api_v2 import create, server, wait  # noqa: F401  (fixtures)
from backend.tests.test_operating_model import _project, mark_designated, stand_in_weights

COVER = dict(kind="rect", points=[[.72, .1], [.95, .9]], handling="mask", reason="고정 지그")
KEEP = dict(kind="rect", points=[[.72, .1], [.95, .9]], handling="review")
INNER = dict(kind="rect", points=[[.05, .05], [.7, .95]])
MODEL = "job_hidden"
PREDICT = routes._predict_model
HIDDEN, CHANGED = inspection_region.HIDDEN_REASON, inspection_region.CHANGED_REASON
UNREADABLE = inspection_region.UNREADABLE_REASON
STOP, SAID = pass_stops.HEADING, pass_stops.RECORDED_HEADING
SOURCES = ("single", "upload", "folder", "watch", "line")
REGIONS = {
    "excluded": dict(exclude=[COVER]),
    "outside": dict(include=[INNER], outside="mask", outsideReason="배경"),
}


def encoded(picture):
    out = io.BytesIO()
    Image.fromarray(picture).save(out, "PNG")
    return out.getvalue()


def part(shift=(0, 0)):
    """A bundled sample picture, moved by a share of its size."""
    picture = np.asarray(Image.open(PHOTOS / "OK" / "part-01.png").convert("RGB"))
    height, width = picture.shape[:2]
    move = np.float32([[1, 0, shift[0] * width], [0, 1, shift[1] * height]])
    return encoded(cv2.warpAffine(picture, move, (width, height), borderMode=cv2.BORDER_REPLICATE))


def put(api, base, revision, **body):
    return api.put(base + "/inspection-region", json=dict(expectedRevision=revision, **body))


def add_photos(api, pid, files):
    response = api.post(f"/api/v2/projects/{pid}/imports", files=[
        ("files", (name, data, "image/png")) for name, data in files.items()])
    assert response.status_code == 202, response.text
    assert wait(api, pid, response.json()["id"])["state"] == "done"
    return {row["name"]: row["id"] for row in api.get(f"/api/v2/projects/{pid}/photos?limit=100").json()["items"]}


def activate(project, revision=1, **extra):
    """Store a region; without one, something is hidden."""
    with store.transaction(project) as state:
        state[inspection_region.KEY] = dict(inspection_region.empty(revision), **(extra or dict(exclude=[COVER])))


@pytest.fixture
def operating(server, monkeypatch):  # noqa: F811
    """A detection project whose operating model passes every photo by itself."""
    app, api = server
    pid = create(api, "가린 영역 경로", "detection")
    project = _project(app, pid)
    stand_in_weights(project, MODEL)
    with store.transaction(project) as state:
        store.add_job(state, MODEL, "training", last_state="done")
    mark_designated(app.state.project_dir, pid, MODEL)
    monkeypatch.setattr(routes, "_model", lambda *_, **kw: {})
    monkeypatch.setattr(routes, "require_model_kind", lambda *_, **kw: {})
    monkeypatch.setattr(inspection, "Detector", lambda *_: object())
    monkeypatch.setattr(inspection.carry, "runtime_identity", lambda *_: "fixture")
    monkeypatch.setattr(localization_gate, "current", lambda *_: dict(threshold=.5, reviewAllNormal=False))
    monkeypatch.setattr(designation, "stored_pass_facts", lambda *_: dict(defects=30, missed=0, split="test"))
    # The release of line passes is a switch of its own (``line_answers``, where that module exists); here it is on.
    if importlib.util.find_spec("backend.api.v2.line_answers"):
        monkeypatch.setattr("backend.api.v2.line_answers.PASS_RELEASED", True)
    # The model was evaluated with whatever region is in force: only the hidden area can hold a pass here.
    monkeypatch.setattr(inspection_region, "held", lambda *_: False)

    def answer(request, project, model_id, data, name, **_):
        boxes = [dict(cls="defect", x=70, y=60, w=9, h=9, confidence=.9)] if name.startswith("ng") else []
        return dict(modelId=model_id, name=name, boxes=boxes, threshold=.5, width=160, height=128,
                    verdict="NG" if boxes else "OK", reason=None)
    monkeypatch.setattr(routes, "_predict_model", answer)
    return app, api, pid, _project(app, pid)


@pytest.fixture(scope="module")
def camera_root(tmp_path_factory):
    return tmp_path_factory.mktemp("hidden-camera")


def line(operating, data, name="piece.png", key=None):
    app, _, pid, project = operating
    request = Request(dict(type="http", app=app, path_params={"project_id": pid}))
    request.state.scoped_project = project
    request.state.line_key_id = "fixture"
    return line_inference.infer(pid, MODEL, request, UploadFile(io.BytesIO(data), filename=name), 30,
                                **({"idempotency_key": key} if key else {}))


def upload(api, base, name="piece.png", data=None):
    from backend.tests.test_inspection_region import finished
    run = api.post(f"{base}/models/{MODEL}/inspections/upload",
                   files={"files": (name, data or part())}).json()["id"]
    finished(api, f"{base}/inspections/{run}")
    return f"{base}/inspections/{run}"


def decide(api, run, decision, **extra):
    """As the review screen sends it (``canOverride``): an answer that is no re-check is changed with ``override``."""
    photo, = api.get(run + "/photos").json()["items"]
    if photo["decision"] is None and photo["verdict"] in ("OK", "NG") and not photo.get("needsReview"):
        extra["override"] = True
    if decision == "OK":
        extra["visibleMs"] = 600   # a person who passes a photo has it open first
        look(api, run, 1)
    api.post(run + "/photos/1/decision", json=dict(
        decision=decision, revision=photo["decisionRevision"], policyRevision=api.get(run).json()["policyRevision"],
        **extra)).raise_for_status()


def inspect(operating, source, name, data, root, monkeypatch):
    app, api, pid, project = operating
    base = f"/api/v2/projects/{pid}"
    if source == "single":
        row = api.post(f"{base}/models/{MODEL}/predict", files={"file": (name, data)}).json()
        return inspection.LABEL[row["verdict"]], row.get("reason")
    if source == "line":
        row = line(operating, data, name)
        reason, = row["reasons"]
        return row["verdict"], None if reason in inspection.LABEL else reason  # the line names a plain verdict by itself
    post = f"{base}/models/{MODEL}/inspections/{source}"
    if source == "upload":
        response = api.post(post, files={"files": (name, data)})
    else:
        camera = root / "input"
        camera.mkdir(exist_ok=True)
        for old in camera.iterdir():
            old.unlink()
        (camera / name).write_bytes(data)
        listing = root / "folders.json"
        listing.write_text(json.dumps({"input": {"camera": str(camera)}}), encoding="utf-8")
        monkeypatch.setenv("MODU_INSPECTION_FOLDERS", str(listing))
        monkeypatch.setenv("MODU_INSPECTION_ROOTS", str(camera))
        response = api.post(post, json=dict(folder="camera", **(
            {"quietSeconds": .1, "publication": "rename"} if source == "watch" else {})))
    assert response.is_success, response.text
    run = f"{base}/inspections/{response.json()['id']}"
    try:
        deadline = time.monotonic() + 20
        while not (rows := [r for r in api.get(run + "/photos").json()["items"] if r["verdict"]]):
            assert time.monotonic() < deadline, api.get(run).json()
            time.sleep(.05)
    finally:
        if source == "watch":
            api.post(run + "/cancel").raise_for_status()
            while api.get(run).json()["state"] not in ("completed", "aborted", "failed"):   # the next case opens this folder
                assert time.monotonic() < deadline + 20, api.get(run).json()
                time.sleep(.05)
    return inspection.LABEL[rows[0]["verdict"]], rows[0].get("reason")


# ---------------------------------------------------------------- every route

@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("source", SOURCES)
@pytest.mark.parametrize(("stored", "name", "expected"), [
    ("excluded", "ok.png", ("재검", HIDDEN)),
    ("outside", "ok.png", ("재검", HIDDEN)),
    ("excluded", "ng.png", ("불합격", None)),
    ("review", "ok.png", ("합격", None)),
    (None, "ok.png", ("합격", None)),
])
def test_a_hidden_area_gives_no_pass_on_any_route(operating, camera_root, monkeypatch, source, stored, name, expected):
    if stored:
        activate(operating[3], **REGIONS.get(stored, dict(exclude=[KEEP])))
    assert inspect(operating, source, name, part(), camera_root, monkeypatch) == expected


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("source", SOURCES)
def test_an_area_hidden_while_the_model_runs_holds_that_photo(operating, camera_root, monkeypatch, source):
    project = operating[3]
    predict = routes._predict

    def switch(*args, **kwargs):
        result = predict(*args, **kwargs)
        activate(project)
        return result

    monkeypatch.setattr(routes, "_predict", switch)
    assert inspect(operating, source, "ok.png", part(), camera_root, monkeypatch) == ("재검", HIDDEN)


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("hidden", [False, True])
@pytest.mark.parametrize("source", ["upload", "line"])
def test_a_pass_of_a_person_is_not_repeated_for_the_next_photo(operating, monkeypatch, source, hidden):
    """No pass goes from one record to another (C1), whether something is hidden or not."""
    _, api, pid, project = operating
    base = f"/api/v2/projects/{pid}"
    # The model is not sure, so only the earlier decision of a person could pass the photo.
    monkeypatch.setattr(routes, "_predict_model", lambda request, project, model_id, data, name, **_: dict(
        modelId=model_id, name=name, boxes=[], threshold=.5, width=160, height=128,
        verdict="REVIEW", reason="low_confidence"))
    activate(project, exclude=[COVER if hidden else KEEP])
    first = upload(api, base)
    decide(api, first, "OK")
    row, = api.get(first + "/photos").json()["items"]
    assert row["decision"] == "OK"
    if source == "line":
        result = line(operating, part())
        assert result["verdict"] == "재검" and not result.get("carriedDecision")
    else:
        repeated, = api.get(upload(api, base) + "/photos").json()["items"]
        assert (repeated["decision"], repeated["verdict"], repeated["decisionSourceRun"]) == (None, "REVIEW", None)


@pytest.mark.parametrize("task", ["classification", "detection", "segmentation", "anomaly"])
@pytest.mark.parametrize(("result", "expected"), [
    (dict(verdict="OK"), ("REVIEW", HIDDEN)),
    (dict(verdict="REVIEW", heldModelGood=True, reason="miss_bound_exceeded"), ("REVIEW", HIDDEN)),
    (dict(verdict="REVIEW", reason="unverified_empty_detection"), ("REVIEW", HIDDEN)),
    (dict(verdict="REVIEW", verdictAtThreshold="OK"), ("REVIEW", HIDDEN)),  # a segmentation model
    (dict(verdict="REVIEW", verdictAtThreshold="OK", reason="automatic_pass_suspended"), ("REVIEW", HIDDEN)),  # a patch model
    (dict(verdict="REVIEW", verdictAtThreshold="REVIEW"), ("REVIEW", None)),
    (dict(verdict="REVIEW", reason="low_confidence"), ("REVIEW", "low_confidence")),
    (dict(verdict="REVIEW", reason="capture_blur"), ("REVIEW", "capture_blur")),
    (dict(verdict="NG", reason="reject"), ("NG", "reject")),
    (dict(verdict=None), (None, None)),  # a sorted class is no pass
])
def test_one_fixed_reason_for_every_would_be_pass(operating, monkeypatch, task, result, expected):
    project = dict(operating[3], task=task)
    activate(project)
    monkeypatch.setattr(routes, "_predict_model", lambda *a, **kw: dict(result, width=160, height=128))
    found = routes._predict(None, project, MODEL, part(), "piece.png")
    assert (found["verdict"], found.get("reason")) == expected
    if expected[1] == HIDDEN:
        # A person gets the photo; the model's own answer still counts as a missed defect.
        assert training_options.model_verdict(found) == "OK"
        assert "가린 곳" in decision_reasons.reason_message(HIDDEN)


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("setting", [
    dict(position=dict(file="a" * 32, tolerance=.05, anchor=[[.4, .37], [.61, .62]])),
    dict(positionCheck=True, positionTolerance=.05, positionAnchor=[[.4, .37], [.61, .62]], referencePhotoId="p"),
])
def test_no_stored_setting_opens_a_pass_again(operating, monkeypatch, setting):
    project = operating[3]
    activate(project, exclude=[COVER], **setting)
    with store.transaction(project) as state:
        state["autoOkOverride"] = dict(actor="담당자", reason="예외", at="2026-01-01T00:00:00Z")
    result = routes._predict(None, project, MODEL, part(), "piece.png")
    assert (result["verdict"], result["reason"]) == ("REVIEW", HIDDEN)
    assert line(operating, part())["reasons"] == [HIDDEN]


def test_a_project_restored_from_its_backup_still_gives_no_pass(operating, tmp_path):
    from backend.api.routes_project import _load_project_unfenced
    from backend.engine.project_archive import create_archive, restore_archive
    project = operating[3]
    activate(project)
    archive = create_archive(project, tmp_path / "archives")
    restored = _load_project_unfenced(restore_archive(Path(archive["archive_path"]), tmp_path / "new"))
    result = routes._predict(None, restored, MODEL, part(), "piece.png")
    assert (result["verdict"], result["reason"]) == ("REVIEW", HIDDEN)


def test_the_policy_and_the_approval_say_the_same(operating, monkeypatch):
    _, api, pid, project = operating
    base = f"/api/v2/projects/{pid}"
    put(api, base, 0, exclude=[COVER]).raise_for_status()
    state = store.metadata(project)[0]
    assert inspection_region.pass_context(project, MODEL, state)["regionHold"] == HIDDEN
    assert api.get(base + "/inspection-region").json()["activeModel"]["approvalBlockedBy"] == HIDDEN
    assert inspection_region.package_record(project, MODEL)["approvalBlockedBy"] == HIDDEN
    facts = designation.describe_field_policy(dict(reason="insufficient_localization", reviewAllNormal=True),
                                              dict(rule="held", regionHold=HIDDEN))
    assert facts["reason"] == HIDDEN and facts["reviewAllNormal"]
    with pytest.raises(ApiV2Error, match="가린 곳"):
        inspection_region.check_approval(project, MODEL, state, 1)
    assert "합격 후보를 모두 재검" in report_cover.model_status(dict(regionHold=HIDDEN), None, True)[1]


def test_a_package_never_prints_a_pass_and_says_why(operating):
    rule = dict(inspection_region.geometry.canonical(dict(exclude=[COVER])), revision=1)
    text = packages.readme(dict(task="classification"), dict(task="classification", policy=dict(normal=["good"], suspendOK=True),
                                                             inspectionRegion=rule), [])
    assert "가린 곳이 있으므로 합격을 내지 않고" in text


# ---------------------------------------------------------------- settings that cannot be read

def unreadable(monkeypatch, *, once=False):
    read = store.metadata

    def fail(*args, **kwargs):
        if once:
            monkeypatch.setattr(store, "metadata", read)
        raise OSError("catalog")
    monkeypatch.setattr(store, "metadata", fail)


def test_unreadable_settings_give_an_answer_and_no_pass(operating, monkeypatch):
    project = operating[3]
    passed = routes._predict(None, project, MODEL, part(), "piece.png")
    assert passed["verdict"] == "OK"
    unreadable(monkeypatch, once=True)
    before = routes._predict(None, project, MODEL, part(), "piece.png")
    assert (before["verdict"], before["reason"]) == ("REVIEW", UNREADABLE)
    unreadable(monkeypatch)
    inspection_region.recheck(project, passed)
    assert (passed["verdict"], passed["reason"]) == ("REVIEW", UNREADABLE)


# ---------------------------------------------------------------- stored results after a change of the region

@pytest.fixture
def output(operating, tmp_path, monkeypatch):
    folder = tmp_path / "output"
    folder.mkdir()
    monkeypatch.setenv("MODU_INSPECTION_ROOTS", str(tmp_path))
    # The tests of this file share a server, and a server reads the list of MODU_INSPECTION_FOLDERS only once.
    with inspection_folders.registry(SimpleNamespace(app=operating[0])) as db:
        db.execute("delete from folders where name='target'")
        db.execute("insert into folders(id,name,output,legacy) values(?,'target',?,1)", (uuid.uuid4().hex, str(folder)))
    return folder


def exported(api, run):
    response = api.get(run + "/results.csv")
    assert response.is_success, response.text
    row, = csv.DictReader(io.StringIO(response.content.decode("utf-8-sig")))
    return row


def region_column(row):
    return next((dict(header=key, value=value) for key, value in row.items() if key.startswith("판정 당시 검사 영역")), None)


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize(("before", "after", "reason"), [
    (None, dict(exclude=[COVER]), HIDDEN),
    (None, dict(exclude=[KEEP]), CHANGED),
    (dict(exclude=[KEEP]), dict(include=[INNER]), CHANGED),
    (dict(exclude=[KEEP]), {}, CHANGED),
])
def test_after_the_change_the_csv_and_a_copy_say_recheck_with_the_reason(operating, output, before, after, reason):
    """One current verdict at every exit: a pass that is none now reads 재검, and what was said is named beside it."""
    _, api, pid, project = operating
    base = f"/api/v2/projects/{pid}"
    if before:
        put(api, base, 0, **before).raise_for_status()
    run = upload(api, base)
    first = exported(api, run)
    assert (first["현재 판정"], first[SAID], first[STOP]) == ("합격", "", "")
    put(api, base, 1 if before else 0, **after).raise_for_status()
    row = exported(api, run)
    assert (row["자동 판정"], row["현재 판정"], row[SAID]) == ("재검", "재검", "합격")
    assert row[STOP] == pass_stops.shown(reason)["message"]
    column = region_column(row)
    assert column["value"] == ("판 1" if before else "사진 전체")
    assert f"현재: 판 {2 if before else 1}" in column["header"]
    copied = api.post(run + "/copy", json={"folder": "target"})
    assert copied.is_success, copied.text
    assert copied.json()["copied"] == {"재검": 1} and copied.json()["regionHeld"] == 1
    file, = output.rglob("*.png")
    assert file.parent.name == "재검"


def ledger_row(api, base):
    return max(api.get(base + "/decisions").json()["items"], key=lambda row: row["time"])


@pytest.fixture
def judged_before_the_change(operating, output):
    """An automatic pass whose region changed afterwards."""
    _, api, pid, project = operating
    base = f"/api/v2/projects/{pid}"
    put(api, base, 0, exclude=[KEEP]).raise_for_status()
    run = upload(api, base)
    assert inspection_region.outlived_record(ledger_row(api, base), store.metadata(project)[0]) is None
    put(api, base, 1, include=[INNER]).raise_for_status()
    return api, base, run, project


@pytest.mark.usefixtures("opened_release")
def test_the_report_says_recheck_for_an_outlived_pass_and_what_was_said(operating, judged_before_the_change, output):
    from datetime import datetime, timezone
    api, base, run, project = judged_before_the_change
    request = Request(dict(type="http", app=operating[0], headers=[], query_string=b"", path_params={"project_id": operating[2]}))
    request.state.scoped_project = project
    tables = report_tables.make_inspection(request, project, inspection.home(project) / run.rsplit("/", 1)[1],
                                           datetime.now(timezone.utc))
    photos = next(t for t in tables if t.name == "사진별 판정")
    row, = (dict(zip(photos.columns, cells)) for cells in photos.rows)
    assert (row["자동 판정"], row["현재 판정"], row[SAID]) == ("재검", "재검", "합격")
    assert row[STOP] == pass_stops.shown(CHANGED)["message"]
    summary = dict(cells[:2] for t in tables if t.name != "사진별 판정" for cells in t.rows if len(cells) == 2)
    assert summary["확인 대기"] == 1 and "검사 뒤 영역이 바뀌었습니다" in summary["현재 검사 영역"]
    # What ``pass_stops`` asks of a line answer.
    record = dict(ledger_row(api, base), verdict="합격")   # as it is kept
    assert inspection_region.outlived_record(record, store.metadata(project)[0]) == CHANGED
    assert inspection_region.outlived_record(record, None) == UNREADABLE
    assert inspection_region.outlived_record(dict(record, humanVerdict="OK"), store.metadata(project)[0]) is None
    assert inspection_region.outlived_record(dict(record, humanVerdict="OK", decisionSourceRun="earlier"),
                                             store.metadata(project)[0]) == CHANGED


def test_a_line_answer_and_a_photo_get_the_same_answer():
    region = dict(inspection_region.empty(1), exclude=[KEEP])
    record = dict(verdict="합격", policy=dict(inspectionRegion=inspection_region.receipt({inspection_region.KEY: region})))
    photo = dict(inspectionRegion=record["policy"]["inspectionRegion"])
    states = [{}, {inspection_region.KEY: region}, {inspection_region.KEY: dict(region, exclude=[COVER])},
              {inspection_region.KEY: dict(region, revision=2, exclude=[], include=[INNER])}, None]
    expected = [CHANGED, None, HIDDEN, CHANGED, UNREADABLE]
    assert [inspection_region.outlived_record(record, s) for s in states] == expected
    assert [inspection_region.outlived(inspection_region.scored_digest(photo), s) for s in states] == expected
    # A record that lost its policy: unknown, unless the project never had a region.
    lost = dict(record, policy=None)
    assert [inspection_region.outlived_record(lost, s) for s in states] == [None, UNREADABLE, HIDDEN, UNREADABLE, UNREADABLE]
    assert inspection_region.outlived_record(lost, {inspection_region.HISTORY: [{}]}) == UNREADABLE
    for state in states:
        assert inspection_region.outlived_record(dict(lost, humanVerdict="OK"), state) is None
        assert inspection_region.outlived_record(dict(record, verdict="재검"), state) is None


@pytest.mark.parametrize("carried", [
    dict(carriedDecision=dict(sourceRun="earlier")),  # the older form: no decisionSourceRun
    dict(carriedDecision=dict(sourceRun="earlier"), decisionSourceRun="earlier"),
    dict(decisionSourceRun="earlier"),
])
@pytest.mark.parametrize("policy", [None, {}, dict(reviewThreshold=.5)])
def test_every_stored_form_of_a_repeated_pass_is_stopped(carried, policy):
    record = dict(verdict="합격", humanVerdict="OK", policy=policy, **carried)
    region = dict(inspection_region.empty(2), exclude=[COVER])
    expected = {HIDDEN: {inspection_region.KEY: region}, UNREADABLE: None,
                (CHANGED if policy else UNREADABLE): {inspection_region.KEY: dict(region, exclude=[KEEP])}}
    for reason, state in expected.items():
        assert inspection_region.outlived_record(record, state) == reason
    assert inspection_region.outlived_record(record, {}) is None
    # The same record as a person's own decision: they looked at the original.
    own = dict(verdict="합격", humanVerdict="OK", policy=policy)
    assert [inspection_region.outlived_record(own, state) for state in expected.values()] == [None] * len(expected)


@pytest.mark.parametrize("policy", [{}, dict(passCriterion="x"), dict(automaticPassSuspended=True), dict(inspectionRegion=None),
                                    dict(inspectionRegion=dict(revision=1))])
def test_a_record_without_its_policy_is_not_read_as_judged_on_the_whole_photo(policy):
    record = dict(verdict="합격", policy=policy)
    back_to_whole = {inspection_region.HISTORY: [dict(revision=1)]}
    assert inspection_region.outlived_record(record, back_to_whole) == UNREADABLE
    assert inspection_region.outlived_record(record, None) == UNREADABLE
    assert inspection_region.outlived_record(record, {}) is None  # never a region: nothing to be unsure of
    assert inspection_region.outlived_record(dict(record, policy=dict(reviewThreshold=.5)), back_to_whole) is None


@pytest.mark.parametrize("policy", ["damaged", dict(inspectionRegion="damaged"), dict(inspectionRegion=[1])])
def test_a_record_nobody_can_interpret_is_held_and_stops_nothing_else(policy):
    record = dict(verdict="합격", policy=policy)
    region = {inspection_region.KEY: dict(inspection_region.empty(1), exclude=[KEEP])}
    assert inspection_region.outlived_record(record, region) == UNREADABLE
    assert calibration._same_region(record, {}, inspection_region.digest_of(region[inspection_region.KEY]), True) is False


@pytest.mark.parametrize("stamp, said", [
    (None, "사진 전체"), ({}, "사진 전체"), (dict(revision=2), "판 2"), (dict(digest="x"), "영역 적용"),
    *((damaged, "확인 불가") for damaged in ("damaged", "", [1], [], 0, False))])
def test_only_a_photo_that_kept_no_region_reads_as_the_whole_photo(stamp, said):
    assert report_cover.scored_region_label(stamp) == said


@pytest.mark.usefixtures("opened_release")
def test_a_saved_policy_always_says_that_it_was_read(operating):
    """``recorded_digest`` tells a policy that was read by its threshold, also in a project without a region."""
    _, api, pid, _ = operating
    base = f"/api/v2/projects/{pid}"
    upload(api, base)
    policy = ledger_row(api, base)["policy"]
    assert "reviewThreshold" in policy and inspection_region.KEY not in policy
    line(operating, part())
    assert "reviewThreshold" in ledger_row(api, base)["policy"]


def test_the_trends_count_a_pass_held_by_a_hidden_area_as_held():
    from backend.api.v2 import field_evidence
    assert {HIDDEN, CHANGED} <= field_evidence.HELD_REASONS


def listed(api, base, run, place):
    if place == "list":
        return ledger_row(api, base)
    if place == "export":
        return json.loads(api.get(base + "/decisions?format=jsonl").raise_for_status().text.splitlines()[-1])
    if place == "search":
        return api.get(base + "/decision-search", params={"q": "piece"}).raise_for_status().json()["items"][0]
    return api.get(run + "/photos").raise_for_status().json()["items"][0]


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("place", ["list", "export", "search", "photos"])
def test_a_list_says_recheck_for_an_outlived_pass_and_names_the_stop(judged_before_the_change, place):
    api, base, run, _ = judged_before_the_change
    row = listed(api, base, run, place)
    said = ("REVIEW", "OK") if place == "photos" else ("재검", "합격")
    assert (row["verdict"], row[pass_stops.RECORDED], row[pass_stops.FIELD]["code"]) == (*said, CHANGED)


AFTER = pytest.mark.parametrize(("after", "reason"), [(dict(exclude=[COVER]), HIDDEN), (dict(include=[INNER]), CHANGED)],
                                ids=["hidden", "changed"])


def receiver(project, monkeypatch):
    """A receiver of the notices of this project, switched off. Returns what switches it on and gives what it got."""
    directory, sent, receiving = store.v2_dir(project), [], []

    def receive(url, body, headers):
        if receiving:
            sent.append(json.loads(body))
        return 200 if receiving else 503
    monkeypatch.setattr(decision_records.webhook_transport, "post", receive)
    with decision_records.connection(directory) as db:
        db.execute("insert into mes.hook values(1,'local-fixture','fixture')")

    def delivered():
        receiving.append(True)
        deadline = time.monotonic() + 20
        while not (verdicts := [notice["verdict"] for notice in sent if notice.get("verdict")]):
            assert time.monotonic() < deadline
            with decision_records.connection(directory) as db:
                db.execute("update mes.outbox set due=0")
            decision_records._deliver_one(directory)
        return verdicts
    return delivered


def verify_nothing_leaves(verdicts, record):
    """Neither the notice nor the record says 합격 now."""
    assert (verdicts, record["verdict"]) == (["재검"], "재검")


@pytest.mark.usefixtures("opened_release")
@AFTER
@pytest.mark.parametrize("source", ["upload", "line"])
def test_an_undo_brings_no_pass_back(operating, monkeypatch, source, after, reason):
    """An undo never brings a pass back (C2), the model's own included; nor does the region that changed since."""
    _, api, pid, project = operating
    base = f"/api/v2/projects/{pid}"
    put(api, base, 0, exclude=[KEEP]).raise_for_status()
    if source == "upload":
        run = upload(api, base)
        passed, = api.get(run + "/photos").json()["items"]
        assert passed["verdict"] == "OK"
        put(api, base, 1, **after).raise_for_status()
        decide(api, run, "NG")
        rejected, = api.get(run + "/photos").json()["items"]
        assert rejected["decision"] == "NG"
        delivered = receiver(project, monkeypatch)
        api.delete(run + "/photos/1/decision", params=dict(
            revision=rejected["decisionRevision"], policyRevision=api.get(run).json()["policyRevision"])).raise_for_status()
    else:
        first = line(operating, part())
        assert first["verdict"] == "합격"
        with decision_records.connection(store.v2_dir(project)) as db:
            # A person can decide a line record whose photo was kept (or that a classification or anomaly line assigned).
            db.execute("update mes.decisions set body=json_set(body,'$.fieldImageAvailable',json('true')) where id=?",
                       (first["decisionId"],))
        put(api, base, 1, **after).raise_for_status()
        path = f"{base}/line-decisions/{first['decisionId']}/confirmation"
        rejected = api.put(path, json=dict(revision=0, verdict="NG"))
        assert rejected.is_success and rejected.json()["verdict"] == "불합격", rejected.text
        delivered = receiver(project, monkeypatch)
        undone = api.put(path, json=dict(revision=1, verdict=None))
        assert undone.is_success, undone.text
    verify_nothing_leaves(delivered(), ledger_row(api, base))


@pytest.mark.usefixtures("opened_release")
@AFTER
@pytest.mark.parametrize("source", ["upload", "line"])
def test_a_notice_that_waited_brings_no_earlier_pass(operating, monkeypatch, source, after, reason):
    """The question is asked at the moment of sending, not only when the notice was made."""
    _, api, pid, project = operating
    base = f"/api/v2/projects/{pid}"
    delivered = receiver(project, monkeypatch)
    put(api, base, 0, exclude=[KEEP]).raise_for_status()
    if source == "line":
        assert line(operating, part())["verdict"] == "합격"
    else:
        upload(api, base)
    assert ledger_row(api, base)["verdict"] == "합격"
    put(api, base, 1, **after).raise_for_status()
    record = ledger_row(api, base)
    verify_nothing_leaves(delivered(), record)
    assert (record[pass_stops.RECORDED], record[pass_stops.FIELD]["code"]) == ("합격", reason)


@pytest.fixture
def judged_with_it_hidden(operating):
    """A line pass of an earlier version, given while the place that is hidden now was hidden already."""
    _, api, pid, project = operating
    base = f"/api/v2/projects/{pid}"
    first = line(operating, part(), key="first")
    assert first["verdict"] == "합격"
    activate(project)
    state = store.metadata(project)[0]
    region, revision = json.dumps(inspection_region.receipt(state)), inspection_region.revision(state)
    with decision_records.connection(store.v2_dir(project)) as db:
        db.execute("update mes.decisions set body=json_set(body,'$.policy.inspectionRegion',json(?),'$.regionRevision',?) "
                   "where id=?", (region, revision, first["decisionId"]))
        db.execute("update mes.line_requests set decision="
                   "json_set(decision,'$.policy.inspectionRegion',json(?),'$.regionRevision',?)", (region, revision))
    return api, base


@pytest.mark.usefixtures("opened_release")
def test_a_line_pass_judged_with_the_same_place_hidden_is_none(judged_with_it_hidden):
    row = ledger_row(*judged_with_it_hidden)
    assert (row["verdict"], row[pass_stops.RECORDED], row[pass_stops.FIELD]["code"]) == ("재검", "합격", HIDDEN)


@pytest.mark.usefixtures("opened_release")
def test_a_resend_of_a_line_pass_judged_with_the_same_place_hidden(operating, judged_with_it_hidden):
    try:
        answer = line(operating, part(), key="first")
    except ApiV2Error as refused:
        assert (refused.status, refused.code) == (409, HIDDEN)
    else:
        assert (answer["verdict"], answer["reasons"]) == ("재검", [HIDDEN])


@pytest.mark.usefixtures("opened_release")
def test_an_unchanged_region_and_a_person_keep_their_pass(operating, output):
    _, api, pid, project = operating
    base = f"/api/v2/projects/{pid}"
    put(api, base, 0, exclude=[KEEP]).raise_for_status()
    run = upload(api, base)
    copied = api.post(run + "/copy", json={"folder": "target"}).json()
    assert copied["copied"] == {"합격": 1} and copied["regionHeld"] == 0
    row = exported(api, run)
    assert row["현재 판정"] == "합격" and region_column(row)["value"] == "판 1"
    # A person looked at the original, hidden places included.
    put(api, base, 1, exclude=[COVER]).raise_for_status()
    assert exported(api, run)["현재 판정"] == "재검"
    decide(api, run, "OK")
    assert exported(api, run)["현재 판정"] == "합격"
    put(api, base, 2, include=[INNER]).raise_for_status()
    assert exported(api, run)["현재 판정"] == "합격"
    assert api.post(run + "/copy", json={"folder": "target"}).json()["copied"] == {"합격": 1}


@pytest.mark.usefixtures("opened_release")
def test_a_project_without_a_region_gets_the_same_csv_as_before(operating):
    _, api, pid, _ = operating
    row = exported(api, upload(api, f"/api/v2/projects/{pid}"))
    assert row["현재 판정"] == "합격" and region_column(row) is None


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("moment", ["before", "during"])
def test_a_copy_never_keeps_a_pass_when_the_region_cannot_be_told(operating, output, monkeypatch, moment):
    _, api, pid, project = operating
    base = f"/api/v2/projects/{pid}"
    put(api, base, 0, exclude=[KEEP]).raise_for_status()
    run = upload(api, base)
    if moment == "before":
        monkeypatch.setattr(pass_stops, "settings_read", lambda project: False)
        assert api.post(run + "/copy", json={"folder": "target"}).json()["copied"] == {"재검": 1}
        row = exported(api, run)
        assert (row["현재 판정"], row[SAID], row[pass_stops.HEADING_UNREAD]) == (
            "재검", "합격", pass_stops.shown(pass_stops.UNREADABLE)["message"])
        assert "현재: 확인 불가" in region_column(row)["header"]
        return
    copy_file = inspection.copy_file

    def change(*args):
        copy_file(*args)
        activate(project)
    monkeypatch.setattr(inspection, "copy_file", change)
    refused = api.post(run + "/copy", json={"folder": "target"})
    assert (refused.status_code, refused.json()["code"]) == (409, "copy_results_changed")
    assert not list(output.rglob("*.png"))


def test_a_live_copy_that_is_late_goes_to_the_review_folder(operating, output, monkeypatch):
    import os
    _, api, pid, project = operating
    run = upload(api, f"/api/v2/projects/{pid}")
    root = inspection.home(project) / run.rsplit("/", 1)[1]
    activate(project)
    with inspection.connection(root) as db:
        decision_records.attach(db, store.v2_dir(project))
        db.execute("create table snapshots(pid integer primary key, copied integer not null default 0)")
        db.execute("insert into snapshots(pid) values(1)")
        db.commit()
        recipe = dict(json.loads(db.execute("select spec from run").fetchone()[0]), watch=dict(copyTo=str(output)))
        fd = os.open(output, os.O_RDONLY)
        try:
            inspection.copy_watch_results(root, db, fd, recipe=recipe, project=project, opened=None)
        finally:
            os.close(fd)
    file, = output.rglob("*.png")
    assert file.parent.name == "재검"


def test_closed_report_and_outlook_name_the_blind_spot():
    from backend.api.v2.evidence_outlook import CLOSED_BECAUSE

    hidden = report_cover.outlived_region({}, {inspection_region.KEY: dict(revision=3, exclude=[COVER])})
    sentence = "가린 곳이 있습니다. 가린 곳의 불량은 모델이 볼 수 없습니다."
    assert CLOSED_BECAUSE[HIDDEN] == sentence
    assert hidden == f"판 3 · 가림 적용 · {sentence}"
    changed = report_cover.outlived_region({}, {inspection_region.KEY: dict(revision=3, exclude=[KEEP])})
    assert changed.endswith("검사 뒤 영역이 바뀌었습니다.")
    assert report_cover.held_reason("rotated_pass_not_offered", None) == (
        CLOSED_BECAUSE["rotated_pass_not_offered"]) == "회전 박스 모델의 합격 후보도 사람이 확인합니다."


def test_the_inspection_report_says_its_passes_are_history(opened_release):
    from backend.api.v2.evidence_outlook import CLOSED_BECAUSE

    assert CLOSED_BECAUSE[HIDDEN] == "가린 곳이 있어 자동 합격이 없습니다."
    assert report_cover.held_reason("rotated_pass_not_offered", None) == (
        CLOSED_BECAUSE["rotated_pass_not_offered"]) == "회전 박스 모델에는 자동 합격을 제공하지 않으므로 합격 후보도 사람이 확인합니다."
    spec = dict(policyState={})
    assert report_cover.outlived_region(spec, {}) is None
    hidden = report_cover.outlived_region(spec, {inspection_region.KEY: dict(revision=3, exclude=[COVER])})
    history = "검사 당시의 자동 합격은 이 보고서에서 재검으로 표시하고, 당시 판정은 따로 적습니다."
    assert hidden == f"판 3 · 가림 적용 · 가린 곳이 있어 자동 합격이 없습니다. {history}"
    changed = report_cover.outlived_region(spec, {inspection_region.KEY: dict(revision=3, exclude=[KEEP])})
    assert changed.endswith(f"검사 뒤 영역이 바뀌었습니다. {history}")


# ---------------------------------------------------------------- comparison and threshold preview

@pytest.fixture
def evaluation(operating, monkeypatch):
    from backend.api.v2 import model_timing
    from backend.engine import getitune_detection

    project = operating[3]
    data = part()
    digest = model_manifests.digest_bytes(data)
    source = model_manifests.object_path(project, digest)
    source.parent.mkdir(parents=True, exist_ok=True)
    source.write_bytes(data)
    photo = dict(name="test.png", label=None, split="test", sha256=digest, boxes=[dict(cls="defect", x=40, y=40, w=9, h=9)])
    with store.edit_job(project, MODEL) as job:
        job["manifestDigest"] = "a" * 64
    state = dict(photos={"p": photo}, jobs={MODEL: store.job_entry(project, MODEL)})
    monkeypatch.setattr(model_manifests, "model_state", lambda *a: state.copy())
    monkeypatch.setattr(getitune_detection, "Detector", type("Detector", (), {"__new__": lambda *a: object()}))
    monkeypatch.setattr(model_timing, "record_comparison", lambda *a: None)
    return project, state


@pytest.mark.usefixtures("opened_release")   # while every pass is held, a region adds no re-check to see
def test_a_comparison_is_scored_again_under_another_region(evaluation):
    project, _ = evaluation
    whole = training_options.compare(None, project, [MODEL])
    assert whole["regionRevision"] is None and whole["models"][0]["review"] == 0
    activate(project)
    hidden = training_options.compare(None, project, [MODEL])
    assert hidden["regionRevision"] == 1
    # The person gets the photo, and the model's miss is still a miss.
    assert (hidden["models"][0]["review"], hidden["models"][0]["missed"]) == (1, 1)
    activate(project, 2, exclude=[KEEP])
    review = training_options.compare(None, project, [MODEL])
    assert (review["regionRevision"], review["models"][0]["review"]) == (2, 0)


@pytest.mark.usefixtures("opened_release")   # while every pass is held, a region adds no re-check to see
def test_all_compared_models_share_one_region(evaluation, monkeypatch):
    project, state = evaluation
    with store.transaction(project) as current:
        store.add_job(current, "second", "training", last_state="done")
    with store.edit_job(project, "second") as job:
        job["manifestDigest"] = "a" * 64
    state["jobs"]["second"] = store.job_entry(project, "second")
    score = training_options._score

    def change(*args, **kwargs):
        result = score(*args, **kwargs)
        activate(project)
        return result

    monkeypatch.setattr(training_options, "_score", change)
    result = training_options.compare(None, project, [MODEL, "second"])
    assert result["rankingAllowed"] and [m["review"] for m in result["models"]] == [0, 0]
    again = training_options.compare(None, project, [MODEL, "second"])
    assert again["regionRevision"] == 1 and [m["review"] for m in again["models"]] == [1, 1]


def test_a_comparison_without_readable_settings_is_refused(evaluation, monkeypatch):
    monkeypatch.setattr(inspection_region, "live", lambda project: None)
    with pytest.raises(ApiV2Error) as refused:
        training_options.compare(None, evaluation[0], [MODEL])
    assert refused.value.code == "settings_unreadable"


def test_a_search_ranks_all_candidates_under_the_region_it_started_with(evaluation):
    project, state = evaluation
    state["photos"]["p"]["split"] = "val"
    policy = {"review_threshold": None, inspection_region.KEY: None}
    activate(project)
    row = training_options.compare(None, project, [MODEL], "val", policy)
    assert row["regionRevision"] is None and row["models"][0]["review"] == 0
    # A search stored before this version has no region of its own and uses the one in force.
    row = training_options.compare(None, project, [MODEL], "val", {"review_threshold": None})
    assert row["regionRevision"] == 1 and row["models"][0]["review"] == 1


@pytest.mark.parametrize("task", ["segmentation", "anomaly"])
@pytest.mark.parametrize("region", [dict(exclude=[COVER]), dict(include=[INNER], outside="mask", outsideReason="배경"),
                                    dict(exclude=[COVER, dict(kind="rect", points=[[0, 0], [.2, .2]], handling="review")])])
def test_the_stored_scores_of_a_candidate_are_counted_like_new_ones(operating, monkeypatch, task, region):
    """The candidate search counts from the rows kept at training. Both ways see the same model output here."""
    from backend.engine import patchcore_runtime, segmentation_runtime

    project = dict(operating[3], task=task)
    root = Path(project["models_dir"]) / MODEL
    # The score of the strongest place, where it is (x, y), and whether the part is defective.
    cases = [(.1, (60, 60), False), (.1, (60, 60), True), (.8, (60, 60), True), (.8, (60, 60), False), (.8, (4, 4), False),
             (.8, (4, 4), True), (.45, (60, 60), False), (.15, (60, 60), False)]
    photos, rows, outputs = {}, [], []
    for index, (score, (x, y), defective) in enumerate(cases):
        data = part((index / 200, 0)) if index != 7 else encoded(np.full((128, 160, 3), 90, np.uint8))  # a blank frame
        digest = model_manifests.digest_bytes(data)
        path = model_manifests.object_path(project, digest)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        pid = f"p{index}"
        photos[pid] = dict(name=pid + ".png", split="val", sha256=digest, boxes=[], defectPixels=9 if defective else 0,
                           label="defect" if defective else "good")
        row = dict(photoId=pid, name=pid, split="val")
        if task == "anomaly":
            scores = np.full((128, 160), .05, np.float32)
            scores[y:y + 9, x:x + 9] = score
            np.save(root / f"{pid}.scores.npy", scores)
            rows.append(dict(row, label=photos[pid]["label"], groupKey=pid, partId=pid, score=float(scores.max()), polygons=[]))
            outputs.append((scores, []))
        else:
            truth, found = np.zeros((2, 128, 160), np.uint8)
            truth[60:69, 60:69] = defective
            found[y:y + 9, x:x + 9] = score >= .3
            confidence = np.full((128, 160), score, np.float32)
            rows.append(dict(row, width=160, height=128,
                             **segmentation_runtime.compare(truth, found, ["background", "defect"], confidence)))
            outputs.append((found, confidence))
    for name in ("validation-only", task + "-results"):
        (root / (name + ".json")).write_text(json.dumps(rows), encoding="utf-8")
    (root / "patchcore-input.json").write_text(json.dumps(dict(targetReviewShare=.2, anomalyPolicyVersion=2)), encoding="utf-8")
    meta = dict(classes=["background", "defect"])
    (root / "model_meta.json").write_text(json.dumps(meta), encoding="utf-8")
    answers = []
    monkeypatch.setattr(patchcore_runtime, "evaluate", lambda *_: answers.pop(0))
    monkeypatch.setattr(segmentation_runtime, "Segmenter",
                        lambda *_: SimpleNamespace(meta=meta, run=lambda _: answers.pop(0)))
    monkeypatch.setattr(routes, "_predict_model", PREDICT)
    state = dict(photos=photos, jobs={MODEL: store.job_entry(project, MODEL)}, review_threshold=.5,
                 **{inspection_region.KEY: dict(inspection_region.empty(1), **region)})

    def counted(stored):
        answers[:] = outputs
        monkeypatch.setattr(inspection_region, "same_as_training", lambda *_: stored)
        row, = training_options._score(None, project, [MODEL], "val", state, ranking_candidates=True)["models"]
        assert bool(answers) == stored  # which of the two ways was taken
        return {key: row.get(key) for key in ("total", "photoIdsHash", "missed", "flaggedGood", "falseRejects", "review",
                                              "failed", "wrong", "sizeBytes")}
    fast = counted(True)
    assert fast == counted(False)
    # Every part the model finds good is a re-check, and the defect among them is a miss. In the third region the two
    # findings in its corner are re-checks as well.
    corner = len(region.get("exclude", [])) == 2
    assert [fast[key] for key in ("missed", "flaggedGood", "falseRejects", "review")] == [1, 5, *((1, 6) if corner else (2, 4))]


def test_the_two_models_of_a_speed_check_are_still_compared_by_their_own_answers(operating):
    rule = dict(inspection_region.empty(1), exclude=[COVER])
    a = dict(verdict="REVIEW", prediction="good", confidence=.99, heldModelGood=True)
    b = dict(a, verdict="OK", heldModelGood=False)
    before = acceleration.compare(a, b, ("good",), dict(mode="inspection"))[0]
    for item in (a, b):
        inspection_region.finish(item, rule)
        assert (item["verdict"], item["reason"]) == ("REVIEW", HIDDEN)
    assert "lenient" in before and "lenient" in acceleration.compare(a, b, ("good",), dict(mode="inspection"))[0]
    assert "stricter" in acceleration.compare(b, a, ("good",), dict(mode="inspection"))[0]
    unsure = inspection_region.finish(dict(a, verdict="REVIEW", reason="low_confidence", heldModelGood=False), rule)
    assert "lenient" in acceleration.compare(unsure, b, ("good",), dict(mode="inspection"))[0]


# ---------------------------------------------------------------- the assistant

def test_the_assistant_can_tell_a_hidden_area_from_a_whole_photo(operating):
    from backend.assistant.runtime import Runtime
    _, api, pid, _ = operating
    base = f"/api/v2/projects/{pid}"
    runtime = object.__new__(Runtime)

    def summary():
        return runtime.compact({"labels": {}}, api.get(base + "/inspection-region").json())

    assert summary()["region"] == dict(revision=0, masked=False, whole=True)
    put(api, base, 0, exclude=[dict(COVER, name="비밀 지그")]).raise_for_status()
    found = summary()
    assert found["region"] == dict(revision=1, masked=True, whole=False)
    assert "지그" not in json.dumps(found, ensure_ascii=False)
