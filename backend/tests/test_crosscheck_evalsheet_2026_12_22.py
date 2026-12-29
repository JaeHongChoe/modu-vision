"""Independent probes of the per-item sheet.

The findings are fixed and their expected-failure marks removed. Four probes were re-specified with the fix, by the
rulings on the review: a save sends back everything its preview was computed from (``request_of``), every picture is
compared from what was stored with it (the two pixel probes), and the blind second check compares a record nobody
judged with one the first person passed. Since the ruling of 2026-12-23 that no figure is refused because something
waits, a person who may still answer second reads every figure and is refused only the document.
"""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
import subprocess
import sys
from threading import Barrier

import pytest

from backend import team_restore
from backend.api.routes_project import _load_project_unfenced
from backend.api.v2 import carried, evaluation_newness, field_evidence, inspection, line_inference, store
from backend.api.v2 import decision_records as ledger
from backend.api.v2 import evaluation_sheets as sheets
from backend.api.v2.operation_time import server_zone
from backend.tests.test_api_v2 import save_good_label, server  # noqa: F401
from backend.tests.test_api_v2_reports import files
from backend.tests.test_day_one_routing import _image
from backend.tests.test_evaluation_sheets import (
    CAPACITY, TRAINED, Item, _detection, _segmentation, item, keep, reading_pixels, ready, saved, trained_on,
)
from backend.tests.test_field_evidence import config
from backend.tests.test_team_server import login, team  # noqa: F401


class Mismatch(AssertionError):
    pass


def check(actual, expected):
    if actual != expected:
        raise Mismatch(f"observed {actual!r}, expected {expected!r}")


def later_days(item):
    return dict(firstDay=item.clock.astimezone(server_zone()).date().isoformat(),
                lastDay=datetime.now(server_zone()).date().isoformat())


def request_of(sheet):
    return dict(expected=sheet["inputs"])


def assign(item, record, *, group=None, visual=None, scope="line"):
    with ledger.connection(store.v2_dir(item.project)) as db:
        record["fieldAssignment"] = field_evidence.assign(
            db, config("model"), record["photoHash"], group, scope, visual, False, record["modelWouldPass"],
            photo_score=.7, approximate=not group)
        ledger.save(db, record)


def test_compare_and_set_and_restatement(item):
    ready(item, defects=96)
    item.add("NG", partId=None)
    item.add("NG", candidate=True, partId=None)
    first = item.create()
    barrier = Barrier(2)

    def state(_):
        barrier.wait(timeout=10)
        return item.api.put(item.base + "/unnumbered-parts", json=dict(onePhotoPerPart=True, expectedAt=None))

    with ThreadPoolExecutor(2) as pool:
        responses = list(pool.map(state, range(2)))
    assert sorted(r.status_code for r in responses) == [200, 409]
    stated = item.create()
    item.state_one_per_part(False)
    withdrawn = item.create()
    item.state_one_per_part()
    again = item.create()
    assert stated["statement"]["at"] != again["statement"]["at"]
    for snapshot, count in zip([first, stated, withdrawn, again], [97, 98, 97, 98]):
        m = snapshot["misses"]
        assert (m["defectiveParts"], m["missedParts"], m["allParts"], m["numberedParts"]) == (count, 1, 98, 96)
        assert snapshot["conclusion"] == "hold" and m["unnumberedPhotos"] == 2
        assert item.api.get(item.base + "/evaluation-sheets/" + snapshot["id"]).json() == snapshot
        for key in ("basis", "photos", "load", "reviewTime", "newness"):
            assert snapshot[key] == first[key]
    assert first["evidence"] == withdrawn["evidence"] != stated["evidence"] == again["evidence"]
    assert len([e for e in store.read_state(item.project)["accessHistory"]
                if e["event"].startswith("unnumbered_parts_")]) == 3


def test_visual_neighbour_is_not_a_part_number(item):
    ready(item, defects=96)
    item.clock = datetime.now(timezone.utc) - timedelta(hours=1)
    good, = item.add("OK", partId="numbered")
    loose, = item.add("NG", partId=None)
    assign(item, good, group="numbered", visual="0f")
    assign(item, loose, visual="0e")
    assert good["fieldAssignment"]["bundle"] == loose["fieldAssignment"]["bundle"]
    result = item.preview()
    check((result["misses"]["numberedParts"], result["misses"]["unnumberedPhotos"], result["conclusion"]),
          (96, 1, "hold"))


def test_second_view_of_an_old_folder(item):
    old, = item.add("NG", source="run", partId=None, policy=dict(item.policy, reviewThreshold=.95))
    assign(item, old, group="same", scope="run-a")
    ready(item, defects=96)
    new, = item.add("NG", source="run", partId=None)
    assign(item, new, group="same", scope="run-b")
    result = item.preview()
    check((result["misses"]["defectiveParts"], result["conclusion"]), (96, "hold"))


def test_training_alias_outside_period(item):
    item.add("NG", photoHash=TRAINED, partId="shared")
    item.clock += timedelta(days=2)
    days = later_days(item)
    ready(item, defects=96)
    item.add("NG", partId="shared")
    assert item.preview()["misses"]["defectiveParts"] == 96
    result = item.preview(**days)
    check((result["misses"]["defectiveParts"], result["conclusion"]), (96, "hold"))


def test_same_photo_under_two_numbers(item):
    link, = item.add("NG", partId="first")
    item.clock += timedelta(days=2)
    days = later_days(item)
    ready(item, defects=95)
    item.add("NG", partId="second", photoHash=link["photoHash"])
    item.add("NG", partId="first")
    assert item.preview()["misses"]["allParts"] == 96
    result = item.preview(**days)
    check((result["misses"]["allParts"], result["conclusion"]), (96, "hold"))


def test_earlier_line_image_saved_again(item):
    keep(item, saved(173), "NG", policy=dict(item.policy, reviewThreshold=.95))
    ready(item, defects=96)
    keep(item, saved(173, format="BMP"), "NG")
    result = item.preview()
    newness = result["newness"]
    assert (newness["compared"], newness["earlierPhotos"], newness["earlierWithPixels"]) == (117, 1, 1)
    check((result["photos"]["before_fixed"], result["conclusion"]), (1, "hold"))


@pytest.mark.usefixtures("reading_pixels")
def test_known_training_copy_needs_no_memory(item, monkeypatch):
    trained_on(item, monkeypatch, saved(174))
    ready(item, defects=96)
    data = saved(174, format="BMP")
    evaluation_newness.note(item.project, data)  # the line hands every photo over and did not keep this file
    evaluation_newness.drain()
    item.add("NG", photoHash=hashlib.sha256(data).hexdigest(), pixels=False)
    warm = item.preview()
    assert warm["photos"]["training"] == 1 and warm["conclusion"] == "hold"
    # A restarted server has only what is stored in the project; so has another project of the same server.
    fresh = subprocess.run([sys.executable, "-c", COLD, item.project["project_dir"], hashlib.sha256(data).hexdigest()],
                           capture_output=True, text=True, check=True)
    check(json.loads(fresh.stdout), list(evaluation_newness.identities(data)))
    other = dict(project_dir=str(Path(item.project["project_dir"]).with_name("another")))
    check(evaluation_newness.stored(other), {})


COLD = """import json, sys
from backend.api.v2 import evaluation_newness
print(json.dumps(evaluation_newness.stored(dict(project_dir=sys.argv[1]))[sys.argv[2]]))"""


def test_reused_trigger(item):
    item.add("NG", candidate=True, partId="7")
    item.clock += timedelta(days=2)
    item.add("NG", candidate=True, partId="7")
    result = item.preview()
    assert result["misses"]["missedPhotos"] == 2
    check(result["misses"]["missedParts"], 2)


def test_part_missed_outside_period_is_not_a_catch(item):
    item.add("NG", candidate=True, partId="shared")
    item.clock += timedelta(days=2)
    days = later_days(item)
    ready(item, defects=96)
    item.add("NG", partId="shared")
    result = item.preview(**days)
    assert result["misses"]["elsewhere"] == 1 and result["conclusion"] == "hold"
    check(result["evidence"]["met"], False)


def test_missed_repeat_cannot_be_filtered_out(item):
    miss, = item.add("NG", candidate=True)
    item.clock += timedelta(days=2)
    days = later_days(item)
    ready(item)
    item.add("NG", photoHash=miss["photoHash"], partId=miss["partId"])
    assert item.preview()["misses"]["missedParts"] == 1
    result = item.preview(**days)
    check(result["conclusion"], "hold")


@pytest.mark.usefixtures("opened_release")
def test_training_photo_still_waits_for_a_person(item):
    ready(item)
    item.add(None, photoHash=TRAINED)
    result = item.preview()
    assert result["load"]["waiting"] == 1 and result["photos"]["training"] == 1
    check(result["conclusion"], "hold")


def test_newly_passed_known_defect(item):
    item.add("NG", prediction="good", score=.999, policy=dict(item.policy, reviewThreshold=.9999))
    ready(item)
    result = item.preview()
    assert result["basis"]["criterion"]["passThreshold"] == .998
    check((result["misses"]["elsewhere"], result["conclusion"]), (1, "hold"))


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("prepare,shade", [(_detection, 11), (_segmentation, 12)], ids=["detection", "segmentation"])
def test_line_spatial_candidate(server, monkeypatch, tmp_path, prepare, shade):
    from backend.engine import segmentation_runtime
    monkeypatch.setattr(segmentation_runtime, "Segmenter", lambda *_: object())
    api, pid, project, _ = prepare(server, monkeypatch, tmp_path)
    # The folder-only stub policy lacks the model timestamp that a line receipt also requires.
    policy = inspection.run_policy
    created = datetime.fromtimestamp(store.job_entry(project, "model")["created_at"], timezone.utc).isoformat()
    monkeypatch.setattr(inspection, "run_policy", lambda *args: dict(policy(*args), modelCreatedAt=created))
    base = f"/api/v2/projects/{pid}"
    data = _image(shade)
    result = line_inference.evaluate(None, project, "model", data, "empty.png")
    assert result["wouldPass"] is True and result["regions"] == []
    now = datetime.now(timezone.utc)
    row = dict(result, time=now.isoformat(), decisionId="f" * 32, source="api", name="empty.png", modelId="model",
               project=pid, partId="single", photoHash=hashlib.sha256(data).hexdigest(), overrideHistory=[])
    line_inference.record_line(project, row, data=data, group="single", part_id="single", received_at=now.timestamp(),
                               region_revision=line_inference._region_revision(store.metadata(project)[0]),
                               wait_limit=None, deadline=None, answering=False)
    assert row["fieldAssignment"]["wouldPass"] is True
    response = api.put(base + "/line-decisions/" + row["decisionId"] + "/confirmation",
                       json=dict(revision=0, verdict="NG"))
    assert response.is_success, response.text
    view = api.get(base + "/evaluation-sheet-preview").json()
    assert view["misses"]["defectiveParts"] == 1
    check(view["misses"]["missedParts"], 1)


def test_capacity_changed_between_preview_and_save(item):
    ready(item)
    item.capacity(shiftHours=8, reviewsPerShift=1)
    old = item.preview()
    assert old["conclusion"] == "hold"
    item.capacity(**CAPACITY)
    stored = item.api.post(item.base + "/evaluation-sheets", json=request_of(old))
    check((stored.status_code, stored.json().get("conclusion")), (409, None))


def test_statement_aba_on_save(item):
    old = item.preview()
    item.state_one_per_part()
    withdrawn = item.state_one_per_part(False)
    assert withdrawn["at"] is not None
    check(item.api.post(item.base + "/evaluation-sheets", json=request_of(old)).status_code, 409)


@pytest.mark.parametrize("change", ["region", "role"])
def test_criterion_round_trip(item, change):
    ready(item)
    old = item.preview()
    if change == "region":
        url = item.base + "/inspection-region"
        assert item.api.put(url, json=dict(expectedRevision=0, include=[
            dict(kind="rect", points=[[.1, .1], [.8, .8]])])).is_success
        assert item.api.put(url, json=dict(expectedRevision=1)).is_success
    else:
        for label in ("defect", "good"):
            assert save_good_label(item.api, item.base, label).is_success
    new = item.preview()
    assert old["basis"]["criterion"]["version"] == new["basis"]["criterion"]["version"]
    check(new["misses"]["defectiveParts"], 0)


@pytest.mark.usefixtures("opened_release")
def test_restore_of_older_backup(monkeypatch, tmp_path):
    from fastapi.testclient import TestClient
    from backend.main import create_app

    # An isolated installation keeps this backup independent of other tests' model stubs.
    app = create_app(project_dir=str(tmp_path / "source" / "projects"))
    api = TestClient(app, headers={"X-Vision-Token": app.state.api_token})
    item = Item((app, api), monkeypatch, tmp_path)
    model = Path(item.project["models_dir"]) / "model"
    model.mkdir(parents=True, exist_ok=True)
    (model / "stub.bin").write_bytes(b"fixture")
    ready(item, defects=96)
    item.add("NG", partId=None)
    item.state_one_per_part()
    made = item.create()
    assert made["conclusion"] == "expandable"
    root = Path(item.project["project_dir"]).parents[1]
    archive, target = tmp_path / "early.tar.gz", tmp_path / "restored"
    team_restore.backup(root, archive)
    item.state_one_per_part(False)
    item.add("NG", candidate=True)
    assert item.preview()["misses"]["missedParts"] == 1
    team_restore.restore(target, archive)
    restored = _load_project_unfenced(target / "projects" / Path(item.project["project_dir"]).name)
    state = store.read_state(restored)
    assert sheets.load(restored, state, made["id"])[0].conclusion == "expandable"
    current = sheets.figures(restored, state)[0]
    check((current.conclusion, current.statement is None), ("hold", True))


def test_report_preserves_target(item):
    assert item.api.patch(item.base, json=dict(missRateTarget=.0496)).is_success
    made = item.create()
    assert made["evidence"]["target"] == .0496
    html, _, xml = files(item.api, item.api.post(item.base + "/evaluation-sheets/" + made["id"] + "/reports"))
    check(("4.96%" in html, "4.96%" in xml), (True, True))


def action(project, row, user, decision):
    with ledger.connection(store.v2_dir(project)) as db:
        event = line_inference.line_action(row, user, decision, percent=100, decision_id=row["decisionId"])
        row["overrideHistory"].append(event)
        carried.derive_line(db, row, task=project["task"])
        ledger.save(db, row)


@pytest.mark.parametrize("last", ["dispute", "undo"])
def test_unresolved_risk_outside_period(item, last):
    row, = item.add(None, candidate=True, partId="held")
    if last == "dispute":
        action(item.project, row, "first", "OK")
        assert row["lineSecondCheck"]["state"] == "pending"
        action(item.project, row, "second", "NG")
        assert row["lineSecondCheck"]["state"] == "disagreed"
    else:
        action(item.project, row, "first", "NG")
        assert item.preview()["misses"]["missedParts"] == 1
        action(item.project, row, "first", None)
    assert row["humanVerdict"] is None
    item.clock += timedelta(days=2)
    days = later_days(item)
    ready(item)
    assert item.preview()["conclusion"] == "hold"
    current = item.preview(**days)
    assert current["selection"]["outsideUnconfirmed"] == 1
    check(current["conclusion"], "hold")


@pytest.mark.usefixtures("opened_release")
def test_waiting_line_pass_reads_like_a_record_nobody_judged(item):
    ready(item)
    row, = item.add(None, candidate=True, name="held.png")
    snapshots = []
    for _ in range(2):
        figures, rows, outside = sheets.figures(item.project, store.read_state(item.project))
        body = figures.model_dump(mode="json")
        body.pop("countedAt")
        body["selection"].pop("end")  # the moment of the request
        made = item.create()
        path = store.v2_dir(item.project) / sheets.FOLDER / f"{made['id']}.json"
        stored = json.loads(path.read_bytes())  # both files are written from this and nothing else
        for key in ("id", "number", "createdAt"):
            stored["sheet"].pop(key)
        stored["sheet"].pop("countedAt")
        stored["sheet"]["selection"].pop("end")
        stored["sheet"]["inputs"].pop("previewId")  # unique to each request, like the end time
        listed = item.api.get(item.base + "/evaluation-sheets").json()["items"][0]
        snapshots.append((body, rows, outside, stored, {k: listed[k] for k in ("missedParts", "defectiveParts", "conclusion")}))
        action(item.project, row, "first", "OK") if len(snapshots) == 1 else None
    assert row["lineSecondCheck"]["state"] == "pending" and row["overrideHistory"]
    check(snapshots[0], snapshots[1])
    assert snapshots[0][0]["waitingPhotos"] == 1


def blind_project(team):  # noqa: F811
    app, api = team
    admin = login(api, "admin")
    pid = api.post("/api/v2/projects", headers=admin, json=dict(name="검토", task="classification")).json()["id"]
    project = _load_project_unfenced(next(Path(app.state.core.state.project_dir).glob(f"*-{pid}")))
    uid = next(u["id"] for u in app.state.accounts.users() if u["username"] == "member")
    base = "/api/v2/projects/" + pid
    assert api.put(base + "/access/assignment", headers=admin, json=dict(userId=uid, role="inspector")).is_success
    with store.transaction(project) as state:
        state.update(secondCheckPercent=100, secondCheckBlind=True)
    member = login(api, "member")
    for path, body in (("/unnumbered-parts", dict(onePhotoPerPart=True, expectedAt=None)),
                       ("/restored-state", dict(restoreId="x"))):
        assert api.put(base + path, headers=member, json=body).status_code == 403
    return api, project, pid, base, member


def test_a_second_person_reads_every_figure_and_gets_no_document(team):  # noqa: F811
    """Ruling of 2026-12-23: the figures are open to every reader; a document, which cannot be redacted after it was
    issued, waits until the second person has answered."""
    api, project, pid, base, member = blind_project(team)
    run, at = "a" * 32, datetime.now(timezone.utc).isoformat()
    with ledger.connection(store.v2_dir(project)) as db:
        ledger.save(db, dict(
            decisionId=run + "-1", time=at, name="test.png", photoHash="c" * 64, project=pid, source="run", runId=run,
            rowId=1, modelId="model", modelVerdict="REVIEW", modelWouldPass=True, humanVerdict="OK", verdict="합격",
            reasons=["low_confidence"], regions=[], overrideHistory=[
                dict(pid=1, revision=1, event="decision", decision="OK", previous=None, actor="first", at=at)]))
    missing = "/evaluation-sheets/" + "0" * 32
    figures = ("/evaluation-sheets", "/evaluation-sheet-preview", missing)
    documents = ("/report-jobs/unknown/html", "/report-jobs/unknown/xlsx", "/report-jobs/unknown/csv")

    def answers(paths):
        return [(answer.status_code, answer.json()) for answer in (api.get(base + path) for path in paths)]

    for path, (status, body) in zip(documents, answers(documents)):
        assert (status, body["code"]) == (404, "not_found"), path   # no such report, whatever waits
    assert api.post(base + missing + "/reports", headers=member).json()["code"] == "not_found"
    refused = api.post(base + "/models/model/reports", headers=member)
    assert (refused.status_code, refused.json()["code"]) == (403, "report_photos_open"), refused.text
    read = answers(figures)
    assert [status for status, _ in read] == [200, 409, 404]  # no operating model yet, no such sheet; never a refusal
    assert read[0][1].pop("canManage") is False
    login(api, "admin")
    whole = answers(figures)
    assert whole[0][1].pop("canManage") is True
    assert read == whole


def test_blind_reader_gets_the_figures_whatever_the_first_answer(team):  # noqa: F811
    api, project, pid, base, _ = blind_project(team)
    row = dict(decisionId="b" * 32, time=datetime.now(timezone.utc).isoformat(), name="test.png",
               photoHash="c" * 64, project=pid, source="api", modelId="model", modelVerdict="REVIEW",
               modelWouldPass=True, verdict="재검", reasons=["low_confidence"], regions=[], overrideHistory=[])
    with ledger.connection(store.v2_dir(project)) as db:
        ledger.save(db, row)
    undecided = api.get(base + "/evaluation-sheets").status_code
    action(project, row, "first", "OK")
    assert row["lineSecondCheck"]["state"] == "pending"
    check(api.get(base + "/evaluation-sheets").status_code, undecided)
    assert undecided == 200


def test_gate_credits_loose_and_pixel_copy(item, monkeypatch):
    trained_on(item, monkeypatch, saved(176))
    loose, = item.add("NG", partId=None)
    assign(item, loose)
    copied = keep(item, saved(176, format="BMP"), "NG")
    assign(item, copied, group=copied["partId"])
    with ledger.connection(store.v2_dir(item.project)) as db:
        totals = field_evidence.read(db, loose["fieldAssignment"]["key"])
    assert totals["approximateUnits"] and (totals["caught"], totals["missed"]) == (2, 0)
    assert item.preview()["misses"]["defectiveParts"] == 0
    item.state_one_per_part()
    assert item.preview()["misses"]["defectiveParts"] == 1


def test_csv_is_not_a_sheet_format(item):
    item.add("NG", candidate=True, name="evidence.png")
    made = item.create()
    job = item.api.post(item.base + "/evaluation-sheets/" + made["id"] + "/reports")
    html, _, xml = files(item.api, job)
    assert "evidence.png" in html and "evidence.png" in xml
    url = item.base + "/report-jobs/" + job.json()["id"]
    assert set(item.api.get(url).json()["downloadUrls"]) == {"html", "xlsx"}
    assert item.api.get(url + "/csv").status_code == 404


def test_model_switch_and_size_limit(item, monkeypatch):
    from backend.tests.test_operating_model import mark_designated
    old = item.preview()
    with store.transaction(item.project) as state:
        store.add_job(state, "next", "training", last_state="done")
    mark_designated(item.app.state.project_dir, item.pid, "next")
    assert item.preview()["basis"]["modelId"] == "next"
    changed = item.api.post(item.base + "/evaluation-sheets", json=request_of(old))
    assert changed.status_code == 409 and changed.json()["code"] == "evaluation_basis_changed"
    # Exercise the actual streaming reader and its selection limit. It hands
    # rows to the projection as it goes, without returning a list.
    assert sheets.MAX_RECORDS == 100_000
    monkeypatch.setattr(sheets, "MAX_RECORDS", 1)
    item.clock = datetime.now(timezone.utc)
    item.add(None, modelId="next", count=2, policy=None)
    refused = item.api.get(item.base + "/evaluation-sheet-preview")
    assert refused.status_code == 409 and refused.json()["code"] == "evaluation_sheet_too_large"


def test_report_identifies_miss_outside_period(item):
    item.add("NG", candidate=True, name="outside.png")
    item.clock += timedelta(days=2)
    days = later_days(item)
    ready(item)
    made = item.create(**days)
    assert made["misses"]["elsewhere"] == 1 and made["conclusion"] == "hold"
    job = item.api.post(item.base + "/evaluation-sheets/" + made["id"] + "/reports")
    html, _, xml = files(item.api, job)
    check(("outside.png" in html, "outside.png" in xml), (True, True))


def test_reused_trigger_before_fix_is_filtered_even_with_statement(item):
    item.add("NG", partId="7", policy=dict(item.policy, reviewThreshold=.95))
    item.add("NG", partId="7", candidate=True)
    for value in (False, True, False):
        item.state_one_per_part(value)
        result = item.preview()
        assert result["photos"]["before_fixed"] == 1
        assert (result["misses"]["allParts"], result["misses"]["elsewhere"]) == (0, 1)
