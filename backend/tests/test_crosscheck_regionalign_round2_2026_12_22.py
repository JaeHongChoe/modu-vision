"""Second cross-check of the covered-area feature, rewritten for the rule that replaced the position check.

Owner decision of 2026-12-22 on this round: "Two rounds show that one box cannot prove where the edge of a hidden area
lies. ... the position check is not released in this wave, and the rule becomes the simplest safe one. A project that has
a hidden area (가리고 검사하지 않음) gives no automatic pass, on any route: folder, live, single photo, line and its resend,
carried answers, copies, exports. A would-be pass is a re-check with one fixed reason."

The scenes with a fully hidden flaw stay and expect the re-check. The probes of the matching itself (two similar bores,
blur, exposure, picture sizes, palette depth, a missing or incomplete reference, workload of the check) are gone with
it; the original file is 4ac32143f. Two probes stay expected failures: they belong to the change of the line resend
and of the refused depth on a keyed request, which another branch makes."""
import io

import cv2
import numpy as np
import pytest

from backend.api.v2 import decision_records, inspection_region as region, routes, store, training_options
from backend.api.v2.decision_reasons import reason_message
from backend.api.v2.errors import ApiV2Error
from backend.tests.test_api_v2 import server  # noqa: F401
from backend.tests.test_crosscheck_regionalign_2026_12_22 import DEEP
from backend.tests.test_region_hidden import (  # noqa: F401
    COVER, HIDDEN, KEEP, MODEL, activate, add_photos, camera_root, encoded, evaluation, exported, inspect, line,
    operating, output, part, put, unreadable, upload,
)
from backend.tests.test_team_server import login, team  # noqa: F401


class Violation(AssertionError):
    """Only fail as expected after all setup and positive controls succeeded."""


def verify(ok, actual):
    if not ok:
        raise Violation(actual)


def defect(reason):
    return pytest.mark.xfail(strict=True, raises=Violation, reason=reason)


def box(x1, y1, x2, y2):
    return [[x1 / 512, y1 / 320], [x2 / 512, y2 / 320]]


SIDE = dict(COVER, points=box(374, 40, 500, 290))
LOW = dict(COVER, points=box(300, 198, 465, 275))


def plate(scene, flawed, moved):
    """One round bore, flat plate, no texture on the support. A black square travels with the material."""
    image = np.full((320, 512), 60, np.uint8)
    cv2.rectangle(image, (64, 50), (450, 265), 180, -1)
    cv2.circle(image, (112, 124), 10, 35, -1)
    if flawed:
        image[181:187, 357:363] = 0
    if not moved:
        return image
    turn = scene == "rotation"
    matrix = cv2.getRotationMatrix2D((112, 124), -5 if turn else 0, 1.08 if scene == "scale" else 1)
    if scene not in ("scale", "rotation"):
        matrix[0, 2] = 120 if scene in ("neighbor", "elsewhere") else 64
    image = cv2.warpAffine(image, matrix, (512, 320), borderValue=60)
    if scene == "neighbor":
        cv2.rectangle(image, (0, 50), (160, 265), 180, -1)
        cv2.circle(image, (112, 124), 10, 35, -1)
    elif scene == "elsewhere":
        # A second bore outside the original field now enters it, at the old bore's location.
        cv2.rectangle(image, (0, 50), (184, 265), 180, -1)
        cv2.circle(image, (112, 124), 10, 35, -1)
    elif scene in ("reflection", "partial", "tie", "other_type"):
        if scene == "other_type":
            cv2.rectangle(image, (0, 80), (200, 245), 180, -1)
            cv2.rectangle(image, (150, 60), (200, 168), 180, -1)
        else:
            cv2.rectangle(image, (80, 92), (144, 156), 180, -1)
        cv2.circle(image, (112, 124), 10, 35, -1)
        if scene == "partial":
            cv2.rectangle(image, (154, 98), (176, 150), 80, -1)
        elif scene != "tie":
            cv2.rectangle(image, (150, 98), (200, 150), 180, -1)
            if scene == "reflection":
                image[92:157, 80:145] = 255 - (255 - image[92:157, 80:145]) // 2
    elif scene == "jig":
        cv2.rectangle(image, (80, 92), (144, 156), 180, -1)
        cv2.circle(image, (112, 124), 10, 35, -1)
        cv2.rectangle(image, (150, 98), (200, 150), 180, -1)
    elif scene == "blur":
        image = cv2.GaussianBlur(image, (5, 5), 1)
    elif scene == "exposure":
        image = (image * .55 + 30).astype(np.uint8)
    return image


@pytest.mark.parametrize("scene", [
    "neighbor", "elsewhere", "partial", "reflection", "other_type", "jig", "rotation", "scale",
])
def test_hidden_flaw(operating, tmp_path, monkeypatch, scene):
    """Every picture of these projects is a re-check, whatever a bore in it seems to prove."""
    def photo(moved, flawed):
        picture = plate(scene, flawed, moved)
        if scene == "jig":
            # The bore is in the stationary support in both views.
            cv2.rectangle(picture, (80, 92), (144, 156), 180, -1)
            cv2.circle(picture, (112, 124), 10, 35, -1)
        return encoded(picture)

    cover = LOW if scene == "rotation" else SIDE
    rule = dict(region.empty(1), exclude=[cover])
    activate(operating[3], exclude=[cover])
    for moved in (False, True):
        a, b = [region.geometry.masked_bytes(photo(moved, f), rule) for f in (False, True)]
        assert (a == b) == moved and photo(moved, False) != photo(moved, True)
    for moved in (False, True):
        assert inspect(operating, "line", "plate.png", photo(moved, True), tmp_path, monkeypatch) == ("재검", HIDDEN)


def test_label_hidden_by_a_small_shift(operating, tmp_path, monkeypatch):
    _, api, pid, project = operating
    base = f"/api/v2/projects/{pid}"
    image = cv2.resize(plate("shift", False, False), (1024, 640), interpolation=cv2.INTER_NEAREST)
    bad = image.copy()
    bad[360:370, 734:744] = 0
    ids = add_photos(api, pid, {"home.png": encoded(image), "bad.png": encoded(bad)})
    api.post(base + "/labels", json={"name": "scratch"}).raise_for_status()
    photo = next(row for row in api.get(base + "/photos").json()["items"] if row["id"] == ids["bad.png"])
    api.put(base + f"/photos/{photo['id']}/annotation", json=dict(
        revision=photo.get("revision", 0), reviewed=True,
        boxes=[dict(id="b", cls="scratch", x=734, y=360, w=10, h=10)])).raise_for_status()
    saved = put(api, base, 0, exclude=[SIDE])
    assert saved.is_success, saved.text
    rule = store.metadata(project)[0][region.KEY]
    for dx in (0, 18):
        good, flawed = [encoded(cv2.warpAffine(pic, np.float32([[1, 0, dx], [0, 1, 0]]), (1024, 640),
                                               borderValue=60)) for pic in (image, bad)]
        assert (region.geometry.masked_bytes(good, rule) == region.geometry.masked_bytes(flawed, rule)) == bool(dx)
    reply = inspect(operating, "line", "shift.png", flawed, tmp_path, monkeypatch)
    assert reply == ("재검", HIDDEN)


def keyed(operating, data, key):
    return line(operating, data, key=key)


@defect("Open, for the branch that owns the line resend: a keyed depth refusal must leave a recorded review")
def test_keyed_deep_input(operating):
    _, api, pid, project = operating
    activate(project)
    results = []
    for _ in range(2):
        try:
            row = keyed(operating, DEEP, "depth")
            results.append((row["verdict"], row["reasons"]))
        except ApiV2Error as exc:
            assert (exc.status, exc.code) == (422, "unsupported_depth")
            results.append((exc.status, exc.code))
    with decision_records.connection(store.v2_dir(project)) as db:
        exists = db.execute("select 1 from mes.sqlite_master where name='line_requests'").fetchone()
        reservations = db.execute("select count(*) from mes.line_requests").fetchone()[0] if exists else 0
        records = db.execute("select count(*) from mes.decisions").fetchone()[0]
    visible = api.get(f"/api/v2/projects/{pid}/decisions").json()["items"]
    verify(results == [("재검", ["unsupported_depth"])] * 2 and reservations == records == len(visible) == 1,
           (results, reservations, records, len(visible)))


@defect("Open, for the branch that owns the line resend: a keyed replay returns the automatic pass of an earlier region")
@pytest.mark.parametrize(("before", "after"), [
    (None, [COVER]), ([KEEP], [COVER]), (None, [KEEP]), ([KEEP], []),
], ids=["add_hidden", "hide_kept", "add_kept", "remove"])
def test_resend_after_change(operating, before, after):
    _, api, pid, project = operating
    base = f"/api/v2/projects/{pid}"
    if before:
        put(api, base, 0, exclude=before).raise_for_status()
    first = keyed(operating, part(), "first")
    assert first["verdict"] == "합격", first["reasons"]
    put(api, base, 1 if before else 0, exclude=after).raise_for_status()
    if COVER in after:
        fresh = keyed(operating, part(), "second")
        assert (fresh["verdict"], fresh["reasons"]) == ("재검", [HIDDEN])
    try:
        replay = keyed(operating, part(), "first")
    except ApiV2Error as exc:
        assert exc.status == 409
        return
    assert replay["decisionId"] == first["decisionId"]
    verify(replay["verdict"] == "재검", replay["verdict"])


def test_direct_settings_read(operating, monkeypatch):
    project = operating[3]
    activate(project)
    unreadable(monkeypatch, once=True)
    reply = routes._predict(None, project, MODEL, part(), "piece.png")
    assert (reply["verdict"], reply["reason"]) == ("REVIEW", region.UNREADABLE_REASON)


def test_incomplete_settings(operating):
    """A stored anchor of an earlier build, whole or damaged, is not read any more."""
    project = operating[3]
    for position in (dict(file="a" * 32), dict(file="a" * 32, tolerance=.02, anchor=[[.4, .37], [.61, .62]], input=True)):
        activate(project, exclude=[COVER], position=position)
        reply = routes._predict(None, project, MODEL, part(), "piece.png")
        assert (reply["verdict"], reply["reason"]) == ("REVIEW", HIDDEN)


def test_mask_change_invalidates_comparison(evaluation, monkeypatch):
    project, _ = evaluation
    activate(project, exclude=[COVER])

    def detect(request, project, model_id, data, name, **kwargs):
        from PIL import Image
        covered = Image.open(io.BytesIO(data)).convert("RGB").getpixel((130, 70)) == (128, 128, 128)
        boxes = [] if covered else [dict(x=128, y=68, w=4, h=4, confidence=.95)]
        return dict(verdict="OK" if covered else "NG", boxes=boxes, width=160, height=128, threshold=.5)

    monkeypatch.setattr(routes, "_predict_model", detect)
    before = training_options.compare(None, project, [MODEL])
    assert (before["models"][0]["missed"], before["regionRevision"]) == (1, 1)
    activate(project, 2, exclude=[dict(COVER, points=box(50, 30, 200, 150))])
    after = training_options.compare(None, project, [MODEL])
    assert (after["models"][0]["missed"], after["regionRevision"]) == (0, 2)


def test_preview_stale_credit(operating, monkeypatch):
    """A re-check confirmed under another region is no credit for the thresholds of this one."""
    from backend.api.v2 import calibration
    project = operating[3]
    activate(project)
    old_state = store.metadata(project)[0]
    activate(project, 2, exclude=[KEEP])
    monkeypatch.setattr(decision_records, "needs_second_check", lambda *_: False)
    with decision_records.connection(store.v2_dir(project)) as db:
        decision_records.save(db, dict(
            decisionId="a", modelId=MODEL, source="api", time="2026-01-01T00:00:00Z",
            policy=dict(inspectionRegion=region.receipt(old_state)), modelVerdict="REVIEW", reasons=[HIDDEN],
            prediction="good", score=.99, modelWouldPass=True, humanVerdict="NG", verdict="불합격",
            overrideHistory=[dict(decision="NG", revision=1, at="2026-01-01T00:01:00Z")]))
        rows, excluded = calibration.confirmed_rows(db, MODEL, {"good"}, store.metadata(project)[0])
    assert not rows and excluded == 1


def test_mixed_comparison(evaluation, monkeypatch):
    project, state = evaluation
    second = "second"
    with store.transaction(project) as current:
        store.add_job(current, second, "training", last_state="done")
    with store.edit_job(project, second) as job:
        job["manifestDigest"] = "a" * 64
    state["jobs"][second] = store.job_entry(project, second)
    score = training_options._score

    def change(*args, **kwargs):
        result = score(*args, **kwargs)
        activate(project)
        return result

    monkeypatch.setattr(training_options, "_score", change)
    result = training_options.compare(None, project, [MODEL, second])
    counts = [m["review"] for m in result["models"]]
    assert result["rankingAllowed"] and counts[0] == counts[1], counts


def test_copy_after_change(operating, output):
    """Coordinator, after this review: "a pass whose region changed later keeps 합격 in the list, in the export of the
    list, in the search and in a report about the finished inspection, and carries the field; a copy made now says 재검."
    """
    _, api, pid, _ = operating
    base = f"/api/v2/projects/{pid}"
    run = upload(api, base)
    assert exported(api, run)["현재 판정"] == "합격"
    put(api, base, 0, exclude=[COVER]).raise_for_status()
    row = exported(api, run)
    assert (row["자동 판정"], row["현재 판정"]) == ("합격", "합격")
    assert row["지금은 합격으로 내보내지 않는 이유"] == reason_message(HIDDEN)
    api.post(run + "/copy", json={"folder": "target"}).raise_for_status()
    file, = output.rglob("*.png")
    assert file.parent.name == "재검"


@defect("Open, for the branch that owns the line resend: HTTP and the review queue must agree about a refused line photo")
def test_keyed_depth_http(team):
    _, client = team
    headers = login(client, "admin")
    pid = client.post("/api/v2/projects", json={"name": "원본 깊이", "task": "classification"},
                      headers=headers).json()["id"]
    base = f"/api/v2/projects/{pid}"
    issued = client.post(base + "/inference-keys", json={"name": "검사"}, headers=headers).json()
    client.cookies.clear()
    response = client.post(base + "/models/missing/infer", files={"file": ("piece.png", DEEP)},
                           headers={"Authorization": "Bearer " + issued["key"], "Idempotency-Key": "depth"})
    login(client, "admin")
    visible = client.get(base + "/decisions").json()["items"]
    if response.status_code == 422:
        assert response.json()["code"] == "unsupported_depth"
        raise Violation((response.status_code, response.json()["code"], len(visible)))
    assert response.is_success
    verify(response.json()["verdict"] == "재검" and response.json()["reasons"] == ["unsupported_depth"]
           and len(visible) == 1, len(visible))


def test_assistant_can_distinguish_a_hidden_area(operating):
    from backend.assistant.runtime import Runtime
    _, api, pid, project = operating
    runtime = object.__new__(Runtime)

    def summary():
        return runtime.compact({"labels": {}}, api.get(f"/api/v2/projects/{pid}/inspection-region").json())

    whole = summary()
    activate(project)
    assert whole["region"]["masked"] is False and summary()["region"]["masked"] is True


def test_single_new_mask_unreadable_at_publication(operating, monkeypatch):
    project = operating[3]
    result = routes._predict(None, project, MODEL, part(), "piece.png")
    assert result["verdict"] == "OK"
    activate(project)
    unreadable(monkeypatch)
    region.recheck(project, result)
    assert (result["verdict"], result["reason"]) == ("REVIEW", region.UNREADABLE_REASON)


@pytest.mark.parametrize("earlier", ["unverified_empty_detection", "miss_bound_exceeded"])
def test_held_pass_has_one_fixed_reason(earlier):
    """Ruling: one fixed reason. The earlier hold stays in the recorded policy, not in the answer."""
    result = dict(verdict="REVIEW", heldModelGood=True, reason=earlier, verdictAtThreshold="OK")
    region.finish(result, dict(region.empty(1), exclude=[COVER]))
    assert (result["verdict"], result["reason"], result["verdictAtThreshold"]) == ("REVIEW", HIDDEN, "OK")
