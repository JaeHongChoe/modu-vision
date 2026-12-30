"""품목 평가표: what holds it, what it counts, and that a stored sheet never changes.

The governing rule: no input may turn a hold into "expandable" while a defect the model would pass is on record,
a photo waits for a person, the evidence is thin, or the re-check load is unknown.
"""
from __future__ import annotations

import hashlib
import json
import time
from datetime import datetime, timedelta, timezone

import pytest

from backend.api.v2 import decision_records as ledger
from backend.api.v2 import evaluation_newness
from backend.api.v2 import evaluation_sheets as sheets
from backend.api.v2 import inspection, model_manifests, store
from backend.tests.photo_shown import look
from backend.tests.test_api_v2 import installed_optional_task_engines, server  # noqa: F401  (fixtures)
from backend.tests.test_api_v2_reports import files
from backend.tests.test_day_one_calibration import SHADES, _classifier_project
from backend.tests.test_day_one_routing import _image, _inspect
from backend.tests.test_team_server import login, team  # noqa: F401  (fixture)

CAPACITY = dict(shiftHours=8, reviewsPerShift=500)
TRAINED = "a" * 64


class Item:
    """One project with a designated classifier and a ledger that is written directly."""

    def __init__(self, server, monkeypatch, tmp_path):  # noqa: F811
        self.app, self.api, self.pid, self.project = _classifier_project(server, monkeypatch, tmp_path)
        self.base = f"/api/v2/projects/{self.pid}"
        self.policy = inspection.freeze_policy(self.project, "model")["policy"]
        with store.transaction(self.project) as state:
            # Designated ten days ago, so that the records below can lie in the past.
            for entry in state["designationHistory"]:
                entry["at"] = (datetime.now(timezone.utc) - timedelta(days=10)).isoformat()
            state.pop("criterionEvents", None)
        self.n = 0
        self.clock = datetime.now(timezone.utc) - timedelta(days=5)

    def add(self, truth, *, candidate=False, count=1, step=timedelta(minutes=10), pixels=True, **changes):
        """Records of the operating model. ``truth`` None: nobody has decided yet. ``pixels`` False: inspected before
        the pixels of every picture were stored."""
        made = []
        with ledger.connection(store.v2_dir(self.project)) as db:
            for _ in range(count):
                self.n += 1
                self.clock += step
                at = changes.get("time") or self.clock.isoformat()
                item = dict(decisionId=f"line-{self.n}", time=at, project=self.pid, source="api", modelId="model",
                            modelVersion=None, policy=self.policy, policyVersion="p", regions=[], reasons=["low_confidence"],
                            photoHash=hashlib.sha256(str(self.n).encode()).hexdigest(), name=f"part-{self.n}.png",
                            modelVerdict="REVIEW", modelWouldPass=candidate, initialVerdict="재검",
                            prediction="good" if candidate else "defect", score=.9999 if candidate else .7,
                            humanVerdict=truth, verdict={"OK": "합격", "NG": "불합격", None: "재검"}[truth],
                            overrideHistory=[dict(at=at, actor="inspector", decision=truth, previous=None, revision=1,
                                                  act=dict(kind="decide", verdict=truth))] if truth else [])
                if changes.get("source") == "run" and truth:
                    item["overrideHistory"][0].update(pid=changes.get("rowId", 1), event="decision")
                if truth == "NG":
                    item["partId"] = f"part-{self.n}"
                item.update({k: v for k, v in changes.items() if k != "time"})
                if pixels and item["photoHash"]:
                    item["pixels"] = "shown:" + item["photoHash"]
                ledger.save(db, item)
                made.append(item)
        if pixels:
            evaluation_newness.put(self.project, {i["photoHash"]: ("file:" + i["photoHash"], "shown:" + i["photoHash"])
                                                  for i in made if i["photoHash"]})
        return made

    def deleted_run(self, run):
        """The records of ``run`` are those of an inspection that a person deleted: they stay as they were. An
        inspection that is only not there holds every pass of its records (``pass_stops``)."""
        with store.transaction(self.project) as state:
            state.setdefault("archivedInspections", {})[run] = dict(deletedAt=self.clock.isoformat())
        return run

    def capacity(self, **value):
        current = self.api.get(self.base + "/evaluation-sheets").json()["capacity"]
        response = self.api.put(self.base + "/evaluation-sheet-capacity", json=dict(value, expected=current))
        assert response.status_code == 200, response.text
        return response.json()

    def preview(self, **days):
        # On a busy machine the reading goes on behind a first 202, and the page asks again.
        for _ in range(240):
            response = self.api.get(self.base + "/evaluation-sheet-preview", params=days)
            if response.status_code != 202:
                break
            time.sleep(.5)
        assert response.status_code == 200, response.text
        return response.json()

    def state_one_per_part(self, value=True):
        """What the project says about photos without a part number."""
        current = self.api.get(self.base + "/evaluation-sheets").json()["unnumberedParts"]
        response = self.api.put(self.base + "/unnumbered-parts", json=dict(onePhotoPerPart=value, expectedAt=current["at"]))
        assert response.status_code == 200, response.text
        return response.json()

    def create(self, **days):
        response = self.api.post(self.base + "/evaluation-sheets", json=dict(days, expected=self.preview(**days)["inputs"]))
        assert response.status_code == 201, response.text
        return response.json()


@pytest.fixture
def item(server, monkeypatch, tmp_path):  # noqa: F811
    return Item(server, monkeypatch, tmp_path)


@pytest.fixture
def reading_pixels(item):
    """Run just the service reader for tests whose application has no lifespan."""
    from types import SimpleNamespace
    import time
    from backend.api.v2 import inspection_writes

    app = SimpleNamespace(state=SimpleNamespace(project_dir=item.app.state.project_dir))
    inspection_writes.start(app)
    evaluation_newness.start_reader(app)
    try:
        yield
    finally:
        app.state.inspection_writes.close(time.monotonic() + 5)
        evaluation_newness.stop_reader(app)
        for thread in app.state.inspection_threads:
            thread.join(5)
            assert not thread.is_alive()


def codes(sheet):
    return [h["code"] for h in sheet["holds"]]


def ready(item, defects=97, **changes):
    """Everything a sheet needs except what a test takes away."""
    item.capacity(**CAPACITY)
    item.add("NG", count=defects, **changes)
    item.add("OK", candidate=True, count=20, **changes)


# ---------------------------------------------------------------- conclusion

@pytest.mark.usefixtures("opened_release")
def test_expandable_needs_every_condition_and_states_its_denominators(item):
    ready(item)
    sheet = item.preview()
    assert sheet["conclusion"] == "expandable" and sheet["holds"] == []
    assert sheet["misses"] == dict(defectiveParts=97, missedParts=0, defectivePhotos=97, missedPhotos=0, elsewhere=0,
                                   numberedParts=97, allParts=97, unnumberedPhotos=0, unnumberedCounted=False,
                                   unanswered=0, risks=0, missedRecords=0)
    assert sheet["photos"]["total"] == 117 == sum(v for k, v in sheet["photos"].items() if k != "total")
    assert sheet["evidence"]["requiredParts"] == 97 and sheet["evidence"]["upper95"] <= .05
    assert sheet["load"]["records"] == 117 and sheet["load"]["sent"] == 117
    assert sheet["load"]["waiting"] == 0 and sheet["load"]["reviewRate"] == 1
    # One re-check every ten minutes: 48 of them arrive within eight hours.
    assert sheet["load"]["peakShift"] == 48


@pytest.mark.usefixtures("opened_release")
def test_one_part_short_of_the_evidence_rule_holds(item):
    ready(item, defects=96)
    sheet = item.preview()
    assert sheet["conclusion"] == "hold"
    assert sheet["holds"] == [dict(code="insufficient_defects", count=1)]


@pytest.mark.usefixtures("opened_release")
def test_five_defects_without_a_miss_are_not_proof(item):
    ready(item, defects=5, step=timedelta(minutes=30))
    sheet = item.preview()
    assert codes(sheet) == ["insufficient_defects"]
    assert sheet["misses"]["missedParts"] == 0 and sheet["evidence"]["upper95"] > .5
    assert sheet["evidence"]["additionalParts"] == 92


@pytest.mark.usefixtures("opened_release")
def test_one_miss_holds_however_many_defects_were_caught(item):
    ready(item, defects=1500, step=timedelta(minutes=1))
    item.add("NG", candidate=True)
    sheet = item.preview()
    assert sheet["evidence"]["upper95"] <= .05  # the rate alone would be within the target
    assert codes(sheet) == ["missed_defects"] and sheet["conclusion"] == "hold"
    assert sheet["misses"]["defectiveParts"] == 1501 and sheet["misses"]["missedParts"] == 1


def test_no_inspected_photo_holds_and_measures_nothing(item):
    item.capacity(**CAPACITY)
    sheet = item.preview()
    assert codes(sheet) == ["no_photos", "insufficient_defects"]
    assert sheet["evidence"]["upper95"] is None and sheet["load"]["observedHours"] is None
    assert sheet["reviewTime"]["seconds"] is None


# ---------------------------------------------------------------- photos nobody has judged

@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("record", [
    dict(),  # sent to a person who has not decided
    dict(modelVerdict="NG", modelWouldPass=False, initialVerdict="불합격", verdict="불합격", reasons=["NG"]),
    dict(modelVerdict="OK", modelWouldPass=True, initialVerdict="합격", verdict="합격", reasons=["OK"]),
])
def test_a_photo_without_a_person_is_neither_good_nor_defective_and_holds(item, record):
    ready(item)
    before = item.preview()
    item.add(None, **record)
    sheet = item.preview()
    assert sheet["photos"]["unconfirmed"] == 1 and codes(sheet) == ["unconfirmed"]
    assert sheet["photos"]["good"] == before["photos"]["good"]
    assert sheet["misses"] == before["misses"]


@pytest.mark.usefixtures("opened_release")
def test_a_verdict_waiting_for_the_second_person_is_not_complete_and_its_miss_counts_at_once(item):
    ready(item)
    item.add("OK", lineSecondCheck=dict(state="pending", decision="OK", first="inspector"))
    assert codes(item.preview()) == ["unconfirmed"]
    item.add("NG", candidate=True, verdict="재검")
    sheet = item.preview()
    assert codes(sheet) == ["missed_elsewhere", "unconfirmed"] and sheet["photos"]["unconfirmed"] == 2


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("decision,group", [("NG", "defect"), ("OK", "good")])
def test_run_verdicts_wait_for_the_required_second_check(item, decision, group):
    ready(item)
    before = item.preview()["photos"][group]
    run = item.deleted_run("c" * 32)
    item.add(decision, source="run", runId=run, rowId=1, decisionId=f"{run}-1", overrideHistory=[
        dict(pid=1, revision=1, event="decision", previous=None, decision=decision, actor="inspector", at=item.clock.isoformat(),
             act=dict(kind="decide", verdict=decision))])
    assert item.preview()["photos"][group] == before + 1
    with store.transaction(item.project) as state:
        state["secondCheckPercent"] = 100
    sheet = item.preview()
    assert sheet["photos"]["unconfirmed"] == 1 and sheet["photos"][group] == before
    assert codes(sheet) == ["unconfirmed"]
    # An unfinished second opinion holds a pass. The reject stands at once.
    trends = item.api.get(item.base + "/operation-trends", params=dict(days=30)).raise_for_status().json()
    assert sheet["load"]["waiting"] == trends["totals"]["pending"] == int(decision == "OK")
    assert trends["deletedPending"] == sheet["load"]["waiting"]


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("source", ["api", "run"])
def test_one_function_says_whether_a_second_person_is_missing(item, monkeypatch, source):
    """``decision_records.needs_second_check``: the sheet keeps no rule of its own beside it."""
    ready(item)
    good = item.preview()["photos"]["good"]
    run = item.deleted_run("d" * 32)
    waits, = item.add("OK", source=source, **(dict(runId=run, rowId=1, decisionId=run + "-1") if source == "run" else {}))
    assert item.preview()["photos"]["good"] == good + 1
    real = ledger.needs_second_check
    monkeypatch.setattr(ledger, "needs_second_check",
                        lambda row, state: row["decisionId"] == waits["decisionId"] or real(row, state))
    sheets._shared.clear()   # the rule changed and no file did: a kept preview could not show it
    sheet = item.preview()
    assert (sheet["photos"]["good"], sheet["photos"]["unconfirmed"], codes(sheet)) == (good, 1, ["unconfirmed"])


@pytest.mark.usefixtures("opened_release")
def test_two_people_who_disagree_on_the_same_photo_hold(item):
    ready(item)
    first, = item.add("OK")
    item.add("NG", photoHash=first["photoHash"])
    sheet = item.preview()
    assert codes(sheet) == ["conflicting"] and sheet["photos"]["conflicting"] == 1


# ---------------------------------------------------------------- new parts, from stored records

@pytest.mark.usefixtures("opened_release")
def test_trained_photos_are_left_out_but_their_miss_still_holds(item):
    ready(item)
    item.add("NG", photoHash=TRAINED)
    sheet = item.preview()
    assert sheet["photos"]["training"] == 1 and sheet["misses"]["defectiveParts"] == 97
    assert sheet["conclusion"] == "expandable"
    item.add("NG", candidate=True, photoHash=TRAINED)
    sheet = item.preview()
    assert codes(sheet) == ["missed_elsewhere"] and sheet["misses"]["elsewhere"] == 1
    assert sheet["misses"]["missedParts"] == 0


@pytest.mark.usefixtures("opened_release")
def test_an_unreadable_model_manifest_cannot_prove_new_photos(item, monkeypatch):
    ready(item)
    monkeypatch.setattr(model_manifests, "model_state", lambda *_: {"photos": {"t": {"sha256": None}}})
    sheet = item.preview()
    assert codes(sheet) == ["inputs_unverified"] and sheet["inputsVerified"] is False


@pytest.mark.usefixtures("opened_release")
def test_a_record_without_a_photo_digest_cannot_be_proved_new(item):
    ready(item)
    item.add("NG", photoHash=None)
    sheet = item.preview()
    assert codes(sheet) == ["inputs_unverified"] and sheet["photos"]["unidentified"] == 1


def test_photos_seen_before_the_threshold_was_set_are_not_new(item):
    item.capacity(**CAPACITY)
    old = item.add("NG", count=100)
    set_at = item.clock + timedelta(seconds=1)
    with store.transaction(item.project) as state:
        state.setdefault("accessHistory", []).append(dict(
            event="policy_target_changed", field="reviewThreshold", at=set_at.isoformat(), actor="manager"))
    sheet = item.preview()
    assert sheet["basis"]["fixedBy"] == "threshold" and sheet["photos"]["total"] == 0
    item.add("NG", photoHash=old[0]["photoHash"])
    item.add("NG")
    sheet = item.preview()
    assert sheet["photos"]["before_fixed"] == 1 and sheet["misses"]["defectiveParts"] == 1


def test_a_calibration_restarts_the_count(item):
    item.add("NG", count=3)
    with store.transaction(item.project) as state:
        state["calibrationHistory"] = [dict(id="c", modelId="model", at=(item.clock + timedelta(seconds=1)).isoformat())]
    item.add("NG")
    assert item.preview()["misses"]["defectiveParts"] == 1


def test_records_of_another_criterion_restart_the_count(item):
    item.add("NG", count=3)
    other = dict(item.policy, defectThreshold=.9)
    last, = item.add("NG", policy=other)
    item.add("NG", count=2)
    sheet = item.preview()
    assert sheet["basis"]["fixedBy"] == "criterion_change"
    assert sheet["basis"]["fixedAt"] == last["time"] and sheet["misses"]["defectiveParts"] == 2


def test_a_photo_received_before_the_criterion_was_fixed_is_not_a_later_one(item):
    item.add("NG", policy=dict(item.policy, defectThreshold=.9))
    fixed = item.clock
    item.add("NG", receivedAt=(fixed - timedelta(minutes=1)).timestamp())
    assert item.preview()["photos"]["total"] == 0


@pytest.mark.parametrize("score,holds", [(.9985, True), (.998, True), (.99799, False), (.99, False)])
def test_an_earlier_miss_holds_while_the_threshold_in_force_still_passes_it(item, score, holds):
    # The pass cut-off is .998 now. A miss exactly on the cut-off still counts.
    item.capacity(**CAPACITY)
    item.add("NG", candidate=True, score=score, policy=dict(item.policy, reviewThreshold=.95))
    item.add("NG", count=97)
    assert codes(item.preview()) == (["missed_elsewhere"] if holds else [])


def test_a_miss_under_another_region_holds_until_the_same_photo_is_caught_now(item):
    item.capacity(**CAPACITY)
    region = dict(item.policy, inspectionRegion=dict(digest="f" * 64))
    missed, = item.add("NG", candidate=True, policy=region)
    item.add("NG", count=97)
    assert codes(item.preview()) == ["missed_elsewhere"]
    item.add("NG", photoHash=missed["photoHash"])
    assert item.preview()["conclusion"] == "expandable"


@pytest.mark.usefixtures("opened_release")
def test_without_a_designation_record_nothing_proves_which_photos_came_later(item):
    ready(item)
    with store.transaction(item.project) as state:
        state["designationHistory"] = []
        state.pop("criterionEvents", None)
    sheet = item.preview()
    assert codes(sheet) == ["inputs_unverified"] and sheet["basis"]["fixedBy"] == "unknown"
    assert sheet["photos"]["total"] == 117


def test_a_record_with_a_clock_ahead_is_not_left_out(item):
    ready(item)
    item.add(None, time=(datetime.now(timezone.utc) + timedelta(hours=3)).isoformat())
    assert codes(item.preview()) == ["unconfirmed"]


@pytest.mark.usefixtures("opened_release")
def test_defects_without_a_part_number_are_shown_and_are_no_evidence(item):
    ready(item, defects=96)
    item.add("NG", count=4, partId=None)
    sheet = item.preview()
    misses = sheet["misses"]
    assert (misses["defectiveParts"], misses["numberedParts"], misses["allParts"]) == (96, 96, 100)
    assert misses["unnumberedPhotos"] == 4 and not misses["unnumberedCounted"]
    assert sheet["photos"]["defect"] == 100 and sheet["holds"] == [dict(code="insufficient_defects", count=1)]


@pytest.mark.parametrize("approximate,parts", [(True, 0), (False, 1)])
def test_a_bundle_names_a_part_only_where_the_gate_says_so(item, approximate, parts):
    item.add("NG", count=2, partId=None)
    from backend.api.v2 import field_evidence
    from backend.tests.test_field_evidence import config

    with ledger.connection(store.v2_dir(item.project)) as db:
        assignment = json.dumps(field_evidence.assign(db, config("model"), "picture", "B-1", "run", None, False, False,
                                                       approximate=approximate))
        db.execute("update mes.decisions set body=json_set(body,'$.fieldAssignment',json(?))", (assignment,))
    misses = item.preview()["misses"]
    assert misses["numberedParts"] == parts and misses["unnumberedPhotos"] == (0 if parts else 2)


@pytest.mark.usefixtures("opened_release")
def test_the_project_statement_counts_each_unnumbered_photo_once_and_is_printed_with_its_author(item):
    ready(item, defects=90)
    item.add("NG", count=7, partId=None)
    plain = item.create()
    assert plain["conclusion"] == "hold" and plain["statement"] is None
    setting = item.state_one_per_part()
    assert setting["onePhotoPerPart"] and setting["by"] and setting["at"]
    made = item.create()
    assert made["conclusion"] == "expandable" and made["misses"]["unnumberedCounted"]
    assert (made["misses"]["defectiveParts"], made["misses"]["numberedParts"]) == (97, 90)
    assert made["statement"] == dict(by=setting["by"], at=setting["at"])
    assert store.metadata(item.project)[0]["accessHistory"][-1]["unnumberedParts"] == made["statement"]
    withdrawn = item.state_one_per_part(False)
    now = item.preview()
    assert now["conclusion"] == "hold" and now["statement"] is None and now["misses"]["defectiveParts"] == 90
    # A sheet keeps what stood when it was made.
    assert item.api.get(f"{item.base}/evaluation-sheets/{made['id']}").json() == made
    history = store.metadata(item.project)[0]["accessHistory"]
    stated, back = [e for e in history if e["event"].startswith("unnumbered_parts_")]
    assert (stated["event"], stated["current"]) == ("unnumbered_parts_stated", setting)
    assert (back["event"], back["previous"], back["current"]) == ("unnumbered_parts_withdrawn", setting, withdrawn)
    assert stated["actor"] and back["actor"] and withdrawn["by"]
    html, _, _ = files(item.api, item.api.post(f"{item.base}/evaluation-sheets/{made['id']}/reports"))
    assert "부품 하나에 한 장씩 찍은 사진임을 확인함" in html and "프로젝트 담당자의 확인에 따라" in html
    assert "부품 번호로 확인한 불량 부품 90개 · 번호가 없는 불량 사진 7장까지 한 개씩 세면 97개" in html
    html, _, _ = files(item.api, item.api.post(f"{item.base}/evaluation-sheets/{plain['id']}/reports"))
    assert "확인 없음. 번호가 없는 불량 사진 7장은 근거로 세지 않음" in html


def test_a_sheet_is_refused_when_the_statement_changed_meanwhile(item):
    item.add("NG", count=2, partId=None)
    seen = item.preview()["inputs"]

    def make(at):
        return item.api.post(item.base + "/evaluation-sheets", json=dict(expected=dict(seen, statementAt=at)))

    first = item.state_one_per_part()["at"]
    item.state_one_per_part(False)
    # Seen while it stood, stored after it was withdrawn; then the other way round, and an earlier statement.
    assert make(first).json()["code"] == "unnumbered_parts_changed"
    second = item.state_one_per_part()["at"]
    for stale in (None, first):
        refused = make(stale)
        assert refused.status_code == 409 and refused.json()["code"] == "unnumbered_parts_changed"
    assert item.api.get(item.base + "/evaluation-sheets").json()["items"] == []
    # Patching the date into a stale preview is not a new preview.
    assert make(second).status_code == 409
    assert item.create()["statement"]["at"] == second


def test_the_statement_never_overwrites_a_newer_one_and_repeating_it_keeps_its_author(item):
    url = item.base + "/unnumbered-parts"
    said = item.state_one_per_part()
    stale = item.api.put(url, json=dict(onePhotoPerPart=False, expectedAt=None))
    assert stale.status_code == 409 and stale.json()["code"] == "unnumbered_parts_changed"
    assert item.api.put(url, json=dict(onePhotoPerPart=True, expectedAt=said["at"])).json() == said
    for body in (dict(onePhotoPerPart=True), dict(onePhotoPerPart="yes", expectedAt=said["at"]),
                 dict(onePhotoPerPart=True, expectedAt=said["at"], by="someone")):
        assert item.api.put(url, json=body).status_code == 422
    assert item.api.get(item.base + "/evaluation-sheets").json()["unnumberedParts"] == said


def test_only_a_complete_statement_stands(tmp_path):
    from backend.api.v2 import unnumbered_parts
    project = dict(project_dir=tmp_path / "projects" / "p")
    said = dict(onePhotoPerPart=True, by="lead", at="2026-12-20T00:00:00+00:00")
    assert unnumbered_parts.standing(project, {unnumbered_parts.KEY: said}).model_dump() == dict(by=said["by"], at=said["at"])
    for state in ({}, {unnumbered_parts.KEY: None}, *({unnumbered_parts.KEY: dict(said, **{k: v})} for k, v in (
            ("onePhotoPerPart", False), ("by", None), ("at", None)))):
        assert unnumbered_parts.standing(project, state) is None


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("stated", [False, True])
def test_a_missed_photo_without_a_part_number_always_holds(item, stated):
    ready(item, defects=1500, step=timedelta(minutes=1))
    if stated:
        item.state_one_per_part()
    item.add("NG", candidate=True, partId=None)
    item.add("NG", partId=None)
    sheet = item.preview()
    assert codes(sheet) == ["missed_defects"] and sheet["misses"]["missedParts"] == 1
    assert sheet["misses"]["defectiveParts"] == (1502 if stated else 1501)
    assert sheet["misses"]["numberedParts"] == 1500 and sheet["misses"]["allParts"] == 1502


def test_views_of_one_part_are_one_part(item):
    ready(item)
    item.add("NG", count=3, partId="P-1")
    sheet = item.preview()
    assert sheet["misses"]["defectivePhotos"] == 100 and sheet["misses"]["defectiveParts"] == 98


def test_a_new_view_of_a_trained_part_is_not_a_new_part(item, monkeypatch):
    ready(item)
    monkeypatch.setattr(model_manifests, "model_state",
                        lambda *_: {"photos": {"t": {"sha256": TRAINED, "partId": "P-1"}}})
    item.add("NG", partId="P-1")
    assert item.preview()["photos"]["training"] == 1
    item.add("NG", photoHash=TRAINED, partId="P-2")
    item.add("NG", partId="P-2")
    sheet = item.preview()
    assert sheet["photos"]["linked"] == 1 and sheet["misses"]["defectiveParts"] == 97


@pytest.mark.usefixtures("opened_release")
def test_trials_and_repeated_verdicts_are_not_evidence(item):
    ready(item, defects=96)
    carried = dict(sourceRun="r", decision="NG", reviewer="inspector", reviewedAt=None)
    item.add("NG", trial=True)
    item.add("NG", overrideHistory=[], carriedDecision=carried, decisionSourceRun="r")
    sheet = item.preview()
    assert sheet["misses"]["defectiveParts"] == 96 and sheet["photos"]["repeated"] == 1
    assert codes(sheet) == ["insufficient_defects"]
    item.add(None, candidate=True, verdict="불합격", carriedDecision=carried, decisionSourceRun="r")
    assert "missed_elsewhere" in codes(item.preview())


@pytest.mark.usefixtures("opened_release")
def test_a_photo_the_model_could_not_judge_is_not_a_defect_it_caught(item):
    ready(item, defects=96)
    item.add("NG", modelVerdict=None, modelWouldPass=False, score=None, policy=None, reasons=["deadline_exceeded"])
    sheet = item.preview()
    assert sheet["photos"]["unjudged"] == 1 and sheet["misses"]["defectiveParts"] == 96
    assert codes(sheet) == ["insufficient_defects"]


# ---------------------------------------------------------------- the same picture in another file

def saved(shade, **options):
    """One picture, saved as a file of its own."""
    import io

    from PIL import Image
    image = Image.new("RGB", (24, 16), (shade, shade, shade))
    image.putpixel((3, 5), (255, 0, shade))
    out = io.BytesIO()
    image.save(out, **(options or dict(format="PNG")))
    return out.getvalue()


def keep(item, data, truth, **changes):
    """A line record whose photo was kept for the reviewer."""
    record, = item.add(truth, photoHash=hashlib.sha256(data).hexdigest(), pixels=False, **changes)
    with ledger.connection(store.v2_dir(item.project)) as db:
        db.execute("create table if not exists mes.field_images(digest text primary key, data blob not null)")
        db.execute("insert or ignore into mes.field_images values(?,?)", (record["photoHash"], data))
    return record


def trained_on(item, monkeypatch, data, **photo):
    from io import BytesIO

    from PIL import Image

    from backend.api.v2.duplicate_labels import pixel_digest
    photo = {"sha256": hashlib.sha256(data).hexdigest(), "pixelSha256": pixel_digest(Image.open(BytesIO(data))), **photo}
    monkeypatch.setattr(model_manifests, "model_state", lambda *_: {"photos": {"t": photo}})
    return photo


@pytest.mark.usefixtures("opened_release")
def test_a_training_photo_saved_again_is_not_new(item, monkeypatch):
    trained_on(item, monkeypatch, saved(90))
    ready(item, defects=96)
    again = saved(90, format="BMP")
    assert again != saved(90)
    keep(item, again, "NG")
    keep(item, saved(91), "NG")
    sheet = item.preview()
    assert sheet["photos"]["training"] == 1 and sheet["misses"]["defectiveParts"] == 97
    assert sheet["newness"] == dict(knownPhotos=1, knownWithPixels=1, compared=118, notCompared=0, copies=1,
                                    earlierPhotos=0, earlierWithPixels=0)
    # Its miss still counts, and another view of its part is not a new part either.
    keep(item, saved(90, format="TIFF"), "NG", candidate=True, partId="P-9")
    item.add("NG", partId="P-9")
    sheet = item.preview()
    assert codes(sheet) == ["missed_elsewhere"] and sheet["photos"]["linked"] == 1
    assert sheet["misses"]["defectiveParts"] == 97


def test_a_training_photo_without_stored_pixels_is_counted_as_not_comparable(item, monkeypatch):
    photo = trained_on(item, monkeypatch, saved(90), pixelSha256=None)
    keep(item, saved(90, format="BMP"), "NG")
    sheet = item.preview()
    assert sheet["photos"]["defect"] == 1
    assert (sheet["newness"]["knownPhotos"], sheet["newness"]["knownWithPixels"]) == (1, 0)
    # The project learnt the pixels later (duplicate_labels.fill_pixel_hashes); the manifest never changes.
    known = trained_on(item, monkeypatch, saved(90))["pixelSha256"]
    monkeypatch.setattr(model_manifests, "model_state", lambda *_: {"photos": {"t": photo}})
    with store.transaction(item.project) as state:
        state["photos"]["p1"] = dict(file="p1.png", name="p1.png", label="defect", sha256=photo["sha256"], pixelSha256=known, added_at=1.)
    assert item.preview()["photos"]["training"] == 1


@pytest.mark.usefixtures("opened_release")
def test_one_picture_in_two_files_is_one_photo(item):
    item.add("NG", count=1)
    keep(item, saved(80), "NG", partId=None)
    keep(item, saved(80, format="BMP"), "NG", partId=None)
    item.state_one_per_part()
    sheet = item.preview()
    assert sheet["photos"]["defect"] == 2 and sheet["misses"]["defectiveParts"] == sheet["misses"]["allParts"] == 2
    keep(item, saved(80, format="TIFF"), "OK", partId=None)
    assert "conflicting" in codes(item.preview())


def test_a_kept_file_that_is_not_the_judged_one_is_not_compared(item, monkeypatch):
    trained_on(item, monkeypatch, saved(90))
    record, = item.add("NG", pixels=False)
    with ledger.connection(store.v2_dir(item.project)) as db:
        db.execute("create table if not exists mes.field_images(digest text primary key, data blob not null)")
        db.execute("insert into mes.field_images values(?,?)", (record["photoHash"], saved(90)))
    sheet = item.preview()
    assert sheet["photos"]["defect"] == 1 and sheet["newness"]["notCompared"] == 1


def test_a_failed_capture_is_no_defect_the_model_caught(item):
    from backend.api.v2.anomaly import CAPTURE_FAULT
    item.add("NG", reasons=[CAPTURE_FAULT], score=1.)
    sheet = item.preview()
    assert sheet["photos"]["unjudged"] == 1 and sheet["misses"]["defectiveParts"] == 0


# ---------------------------------------------------------------- the chosen period

def test_a_miss_outside_the_chosen_period_is_not_hidden(item):
    item.capacity(**CAPACITY)
    item.add("NG", candidate=True)
    item.add(None)
    item.clock += timedelta(days=2)
    day = (item.clock + timedelta(minutes=10)).astimezone().date()
    item.add("NG", count=97, step=timedelta(seconds=300))
    from backend.api.v2.operation_time import server_zone
    day = (item.clock - timedelta(seconds=300 * 96)).astimezone(server_zone()).date()
    last = datetime.now(server_zone()).date()
    sheet = item.preview(firstDay=day.isoformat(), lastDay=last.isoformat())
    assert sheet["selection"]["kind"] == "period" and sheet["misses"]["defectiveParts"] == 97
    assert sheet["selection"]["outsideRecords"] == 2 and sheet["selection"]["outsideUnconfirmed"] == 1
    assert codes(sheet) == ["missed_elsewhere"]


def test_a_period_is_checked(item):
    item.add("NG")
    url = item.base + "/evaluation-sheet-preview"
    assert item.api.get(url, params=dict(firstDay="2020-01-02")).status_code == 422
    assert item.api.get(url, params=dict(firstDay="2020-01-02", lastDay="2020-01-01")).status_code == 422
    assert item.api.get(url, params=dict(firstDay="2020-01-01", lastDay="2020-01-02")).json()["code"] == "before_fixed"


# ---------------------------------------------------------------- re-check load and time

def test_without_a_limit_the_load_is_shown_and_nothing_may_be_expanded(item):
    item.add("NG", count=97)
    sheet = item.preview()
    assert codes(sheet) == ["limit_unset"] and sheet["conclusion"] == "hold"
    assert sheet["load"]["sent"] == 97 and sheet["load"]["peakShift"] is None


def test_a_load_over_the_limit_or_seen_for_less_than_a_shift_holds(item):
    item.capacity(shiftHours=8, reviewsPerShift=47)
    item.add("NG", count=97)
    sheet = item.preview()
    assert sheet["holds"] == [dict(code="load_over_limit", count=48)]
    item.capacity(shiftHours=8, reviewsPerShift=48)
    assert item.preview()["conclusion"] == "expandable"
    item.capacity(shiftHours=24, reviewsPerShift=10_000)
    assert codes(item.preview()) == ["load_unobserved"]


def test_the_limit_is_both_values_or_none_and_never_overwrites_a_newer_one(item):
    url = item.base + "/evaluation-sheet-capacity"
    unset = dict(shiftHours=None, reviewsPerShift=None)
    assert item.api.put(url, json=dict(shiftHours=8, reviewsPerShift=None, expected=unset)).status_code == 422
    assert item.api.put(url, json=dict(shiftHours=8, reviewsPerShift=0, expected=unset)).status_code == 422
    assert item.capacity(**CAPACITY) == CAPACITY
    stale = item.api.put(url, json=dict(shiftHours=1, reviewsPerShift=1, expected=unset))
    assert stale.status_code == 409 and stale.json()["code"] == "review_capacity_changed"
    entry = store.metadata(item.project)[0]["accessHistory"][-1]
    assert entry["event"] == "review_capacity" and entry["previous"] == unset and entry["current"] == CAPACITY


def test_peak_load_is_the_busiest_window_not_an_average():
    hour = 3600.
    assert sheets.peak_load([0., 1 * hour, 7.9 * hour, 8 * hour, 30 * hour], 8) == (3, 0.)
    assert sheets.peak_load([50.] * 40 + [90 * hour], 8) == (40, 50.)
    assert sheets.peak_load([], 8) == (0, None)


def test_review_time_is_the_measured_part_and_never_zero_when_unmeasured(item):
    item.add("NG", count=2)
    assert item.preview()["reviewTime"] == dict(reviewed=2, measured=0, seconds=None, medianSeconds=None)
    item.add("NG", overrideHistory=[dict(at=item.clock.isoformat(), actor="a", decision="NG", previous=None, revision=1, visibleMs=4000)])
    item.add("NG", overrideHistory=[dict(at=item.clock.isoformat(), actor="a", decision="OK", previous=None, revision=1, visibleMs=2000),
                                    dict(at=item.clock.isoformat(), actor="a", decision="NG", previous="OK", revision=2, visibleMs=6000)])
    assert item.preview()["reviewTime"] == dict(reviewed=4, measured=2, seconds=12., medianSeconds=6.)


@pytest.mark.usefixtures("opened_release")
def test_the_recheck_counts_are_the_ones_of_the_operation_trends(item, monkeypatch):
    """처음 재검, 확인 대기 and 재검률 have one definition (review_counts); the sheet must not grow its own."""
    from backend.api.v2 import review_counts
    item.add("NG", count=3)
    item.add(None, count=2)
    item.add("OK", modelVerdict="OK", modelWouldPass=True, initialVerdict="합격", reasons=["OK"])
    load = item.preview()["load"]
    assert (load["records"], load["sent"], load["waiting"], load["reviewRate"]) == (6, 5, 2, 5 / 6)
    totals = item.api.get(item.base + "/operation-trends", params=dict(days=30)).json()["totals"]
    assert (totals["total"], totals["routed"], totals["pending"], totals["reviewRate"]) == (6, 5, 2, 5 / 6)
    counted = review_counts.inspected
    monkeypatch.setattr(review_counts, "inspected", lambda records: dict(counted(records), sent=4, waiting=1))
    sheets._shared.clear()   # as above: no file changed
    load = item.preview()["load"]
    assert (load["sent"], load["waiting"]) == (4, 1)


# ---------------------------------------------------------------- safety stops

@pytest.mark.usefixtures("opened_release")
def test_a_standing_stop_of_the_model_holds(item):
    from backend.api.v2 import drift_watch
    ready(item)
    with store.transaction(item.project) as state:
        state[drift_watch.HOLD] = dict(modelId="model", holdId="h", at=item.clock.isoformat())
    assert codes(item.preview()) == ["safety_stop"]


# ---------------------------------------------------------------- the stored record

@pytest.mark.usefixtures("opened_release")
def test_a_stored_sheet_keeps_its_figures_when_verdicts_change_later(item):
    ready(item)
    made = item.create()
    assert made["conclusion"] == "expandable" and made["createdBy"] and made["number"].startswith("EVS-")
    item.add("NG", candidate=True)
    assert item.preview()["conclusion"] == "hold"
    assert item.api.get(f"{item.base}/evaluation-sheets/{made['id']}").json() == made
    listed = item.api.get(item.base + "/evaluation-sheets").json()
    assert [e["id"] for e in listed["items"]] == [made["id"]] and listed["canManage"]
    second = item.create()
    listed = item.api.get(item.base + "/evaluation-sheets").json()["items"]
    assert [(e["id"], e["conclusion"]) for e in listed] == [(second["id"], "hold"), (made["id"], "expandable")]
    for method in ("put", "patch", "delete"):
        assert getattr(item.api, method)(f"{item.base}/evaluation-sheets/{made['id']}").status_code == 405


def test_an_altered_or_missing_file_is_refused(item):
    made = item.create()
    path = store.v2_dir(item.project) / "evaluation-sheets" / f"{made['id']}.json"
    original = path.read_bytes()
    path.write_bytes(original.replace(b'"conclusion": "hold"', b'"conclusion": "expandable"'))
    url = f"{item.base}/evaluation-sheets/{made['id']}"
    refused = item.api.get(url)
    assert refused.status_code == 409 and refused.json()["code"] == "evaluation_sheet_damaged"
    assert item.api.post(url + "/reports").status_code == 409
    path.write_bytes(original)
    assert item.api.get(url).json() == made
    path.unlink()
    assert item.api.get(url).status_code == 409
    assert item.api.get(f"{item.base}/evaluation-sheets/{'0' * 32}").status_code == 404


def test_a_sheet_is_refused_when_the_model_or_criterion_changed_meanwhile(item):
    item.add("NG")
    seen = item.preview()["inputs"]
    for changed in (dict(modelId="other"), dict(criterion="000000000000"), dict(fixedBy="region"), dict(target=.04)):
        response = item.api.post(item.base + "/evaluation-sheets", json=dict(expected=dict(seen, **changed)))
        assert response.status_code == 409 and response.json()["code"] == "evaluation_basis_changed"
    assert item.api.get(item.base + "/evaluation-sheets").json()["items"] == []


def test_projects_without_a_pass_verdict_or_an_operating_model_have_no_sheet(server, installed_optional_task_engines):  # noqa: F811
    from backend.tests.test_api_v2 import create
    _, api = server
    for task, reason in (("text_reading", "unsupported_task"), ("detection", "no_model")):
        base = f"/api/v2/projects/{create(api, '평가표 ' + task, task=task)}"
        assert api.get(base + "/evaluation-sheets").json()["unavailable"] == reason
        refused = api.get(base + "/evaluation-sheet-preview")
        assert refused.status_code == 409 and refused.json()["details"]["reason"] == reason


def test_the_report_states_the_stored_figures(item):
    ready(item, defects=5)
    item.add("NG", candidate=True, name="missed.png")
    made = item.create()
    item.add("NG", count=100)  # later data must not appear
    html, _, sheets_ = files(item.api, item.api.post(f"{item.base}/evaluation-sheets/{made['id']}/reports"))
    assert made["number"] in html and "확대 보류" in html and "missed.png" in html
    assert "불량 부품 6개 중 1개를 모델이 합격 후보로 보았습니다." in html
    assert "불량 부품 97개가 필요합니다" in html and "미측정" in html
    assert "확대 가능</p>" not in html
    cover = html[html.index('<section class="cover"'):html.index("</section>", html.index("class=notes"))]
    for limit in ("모델의 결과를 본 뒤 판정했을 수 있습니다", "부품 번호나 묶음 이름으로 셌습니다", "다시 압축하거나 크기를 바꾼 사진"):
        assert limit in cover, limit


# ---------------------------------------------------------------- the real inspection path

def test_inspected_photos_reach_the_sheet_only_after_a_person_decides(item):
    with store.transaction(item.project) as state:
        state["fieldAuditPercent"] = 1
    rows = _inspect(item.api, item.pid, [(f"{shade}.png", _image(shade)) for shade in SHADES])
    run = item.api.get(item.base + "/inspections").json()["items"][0]["id"]
    frozen = item.api.get(f"{item.base}/inspections/{run}").json()["policyRevision"]
    sheet = item.preview()
    assert sheet["photos"]["total"] == sheet["photos"]["unconfirmed"] == len(SHADES)
    assert sheet["basis"]["fixedBy"] == "designation" and sheet["misses"]["defectiveParts"] == 0
    for shade, (truth, _) in SHADES.items():
        row = rows[f"{shade}.png"]
        look(item.api, f"{item.base}/inspections/{run}", row["id"])
        response = item.api.post(f"{item.base}/inspections/{run}/photos/{row['id']}/decision", json=dict(
            decision="NG" if truth == "defect" else "OK", revision=0, policyRevision=frozen, visibleMs=3000,
            override=row["verdict"] != "REVIEW"))
        assert response.status_code == 200, response.text
    sheet = item.preview()
    assert sheet["photos"]["unconfirmed"] == 0
    assert sheet["photos"]["defect"] == 1 and sheet["photos"]["good"] == 2
    assert "missed_defects" not in codes(sheet) and "unconfirmed" not in codes(sheet)
    assert sheet["load"]["sent"] >= 1 and sheet["reviewTime"]["measured"] == sheet["reviewTime"]["reviewed"] >= 1


def _decide(api, base, rows, truths):
    run = api.get(base + "/inspections").json()["items"][0]["id"]
    frozen = api.get(f"{base}/inspections/{run}").json()["policyRevision"]
    for name, defective in truths.items():
        row = rows[name]
        look(api, f"{base}/inspections/{run}", row["id"])
        response = api.post(f"{base}/inspections/{run}/photos/{row['id']}/decision", json=dict(
            decision="NG" if defective else "OK", revision=0, policyRevision=frozen, visibleMs=2000,
            override=row["verdict"] != "REVIEW"))
        assert response.status_code == 200, (name, response.text)


def _detection(server, monkeypatch, tmp_path):  # noqa: F811
    import backend.api.v2.localization_gate as gate
    import backend.engine.getitune_detection as module
    from backend.tests.test_day_one_routing import DETECTED, FakeDetector, _fake_policy, _held_project
    app, api, pid, project = _held_project(server, monkeypatch, "detection")
    root = tmp_path / "detector"
    root.mkdir()
    detector = FakeDetector({shade: score for shade, (_, score) in DETECTED.items()}, root)
    detector.rows = [(defect, score, None) for defect, score in DETECTED.values()]
    monkeypatch.setattr(module, "Detector", lambda *_, **__: detector)
    monkeypatch.setattr(inspection, "Detector", lambda *_, **__: detector)
    monkeypatch.setattr(gate, "policy", lambda *_, **__: {"reviewAllNormal": True})
    _fake_policy(monkeypatch, .6)
    return api, pid, project, {shade: defect for shade, (defect, _) in DETECTED.items()}


def _segmentation(server, monkeypatch, tmp_path):  # noqa: F811
    from backend.engine.segmentation_runtime import decision
    from backend.tests.test_day_one_routing import SEGMENTED, _fake_policy, _fake_predict, _held_project
    app, api, pid, project = _held_project(server, monkeypatch, "segmentation")
    outputs = {}
    for shade, (_, score) in SEGMENTED.items():
        raw, decided = decision(score, .6, {"allowAutomaticPass": False})
        # The shape of segmentation.predict: regions with a confidence, and no score of the whole photo.
        outputs[shade] = dict(regions=[dict(confidence=score, cls="crack")] if score else [], threshold=.6,
                              verdictAtThreshold=raw, verdict=decided)
    _fake_predict(monkeypatch, outputs)
    _fake_policy(monkeypatch, .6)
    return api, pid, project, {shade: defect for shade, (defect, _) in SEGMENTED.items()}


def _anomaly(server, monkeypatch, tmp_path):  # noqa: F811
    from backend.api.v2 import anomaly
    from backend.tests.test_day_one_routing import ANOMALY, _fake_policy, _fake_predict, _held_project
    app, api, pid, project = _held_project(server, monkeypatch, "anomaly")
    facts = dict(policyVersion=2, failThreshold=.7, passThreshold=.4, threshold=.4, reason="miss_bound_exceeded",
                 autoOkOverride=None)
    _fake_predict(monkeypatch, {shade: dict(score=score, regions=[], threshold=.4, verdict=anomaly.decision(score, facts))
                                for shade, (_, score) in ANOMALY.items()})
    _fake_policy(monkeypatch, .4)
    return api, pid, project, {shade: label == "defect" for shade, (label, _) in ANOMALY.items()}


# The photos each stub model would pass: an empty or weak detection below the review band, a mask score the
# segmentation decision passes, and an anomaly score below the pass cut-off.
PASSED = {_detection: {11, 21, 51}, _segmentation: {12, 22}, _anomaly: {13, 43}}


@pytest.mark.parametrize("prepare", PASSED, ids=lambda f: f.__name__.strip("_"))
def test_the_sheet_reads_real_inspections_of_every_model_kind(server, monkeypatch, tmp_path, prepare):  # noqa: F811
    """Upload, inspect with a stub predictor, decide, evaluate, store and report: which photos were pass candidates
    and which defects were missed must be what the model kind's own decision rule says."""
    api, pid, project, truths = prepare(server, monkeypatch, tmp_path)
    base = f"/api/v2/projects/{pid}"
    # Every photo in a folder of its own: the folder names the part.
    names = {shade: f"SYN-{shade}/{shade}.png" for shade in truths}
    rows = _inspect(api, pid, [(names[shade], _image(shade)) for shade in truths])
    rows = {shade: next(row for name, row in rows.items() if name.endswith(f"{shade}.png")) for shade in truths}
    preview = base + "/evaluation-sheet-preview"
    before = api.get(preview).json()
    assert before["photos"]["unconfirmed"] == before["photos"]["total"] == len(truths), before
    _decide(api, base, rows, truths)
    with ledger.connection(store.v2_dir(project)) as db:
        from backend.api.v2 import field_evidence
        passed = {int(record["name"].rsplit("/")[-1].split(".")[0]) for record in map(
            json.loads, (body for body, in db.execute("select body from mes.decisions")))
            if field_evidence.model_passed(record)}
    assert passed == PASSED[prepare]
    defects = {shade for shade, defective in truths.items() if defective}
    expected = defects & PASSED[prepare]
    sheet = api.get(preview).json()
    assert sheet["photos"]["defect"] == len(defects), sheet["photos"]
    assert sheet["photos"]["good"] == len(truths) - len(defects)
    assert sheet["misses"]["missedPhotos"] == sheet["misses"]["missedParts"] == len(expected)
    assert sheet["misses"]["allParts"] == len(defects)
    assert ("missed_defects" in codes(sheet)) is bool(expected) and sheet["conclusion"] == "hold"
    assert sheet["newness"]["compared"] == len(truths)
    made = api.post(base + "/evaluation-sheets", json=dict(expected=sheet["inputs"]))
    assert made.status_code == 201, made.text
    html, _, _ = files(api, api.post(f"{base}/evaluation-sheets/{made.json()['id']}/reports"))
    assert "확대 보류" in html and all(f"{shade}.png" in html for shade in expected)


# ---------------------------------------------------------------- who may do what

def test_only_a_manager_makes_a_sheet_sets_the_limit_or_states_one_photo_per_part(team):  # noqa: F811
    app, client = team
    admin = login(client, "admin")
    base = "/api/v2/projects/" + client.post("/api/v2/projects", headers=admin, json=dict(
        name="평가표 권한", task="classification")).json()["id"]
    uid = next(u["id"] for u in app.state.accounts.users() if u["username"] == "member")
    unset = dict(shiftHours=None, reviewsPerShift=None)
    make = dict(expected=dict(
        modelId="m", criterion="c", fixedAt="t", fixedBy="designation", capacity=unset, capacityAt=None, statementAt=None,
        target=.05, targetAt=None, safetyStop=None, restoreId=None, restoreConfirmedAt=None))
    for role in ("viewer", "inspector", "labeller", "manager"):
        admin = login(client, "admin")
        assert client.put(base + "/access/assignment", headers=admin, json=dict(userId=uid, role=role)).is_success
        member = login(client, "member")
        listed = client.get(base + "/evaluation-sheets")
        manager = role == "manager"
        assert listed.is_success and listed.json()["canManage"] is manager
        made = client.post(base + "/evaluation-sheets", headers=member, json=make)
        limit = client.put(base + "/evaluation-sheet-capacity", headers=member, json=dict(CAPACITY, expected=unset))
        said = client.put(base + "/unnumbered-parts", headers=member, json=dict(onePhotoPerPart=True, expectedAt=None))
        # A manager gets past the role check and is told that there is no operating model yet.
        assert (made.status_code, limit.status_code, said.status_code) == ((409, 200, 200) if manager else (403,) * 3), role
        setting = client.get(base + "/evaluation-sheets").json()["unnumberedParts"]
        assert (setting["onePhotoPerPart"], setting["by"]) == ((True, "member") if manager else (False, None))


def test_a_reviewer_who_still_owes_a_second_opinion_reads_the_same_figures(item, monkeypatch):
    """No figure is refused because something waits (ruling of 2026-12-23). The figures do not tell a first person's
    good: that photo counts as one nobody has decided. A first person's reject is in force at once and is counted, here
    as at every exit."""
    from backend.api.v2 import routes
    item.add("NG", overrideHistory=[dict(at=item.clock.isoformat(), actor="first", decision="NG", previous=None, revision=1)],
             lineSecondCheck=dict(state="pending", decision="NG", first="first"))
    item.add(None)
    with store.transaction(item.project) as state:
        state["secondCheckPercent"] = 100
    made = item.create()
    paths = [item.base + path for path in ("/evaluation-sheets", "/evaluation-sheets/" + made["id"], "/evaluation-sheet-preview")]
    everybody = [item.api.get(path).json() for path in paths]
    asked, original = [], routes._project

    def second_person(request):
        request.state.blind_reader = "second"
        asked.append(request.url.path)
        return original(request)

    monkeypatch.setattr(routes, "_project", second_person)
    answers = [item.api.get(path) for path in paths]
    assert [answer.status_code for answer in answers] == [200] * 3 and asked == paths
    for answer in (everybody[2], shown := answers[2].json()):
        answer.pop("countedAt")
        answer["selection"].pop("end")  # the moment of the request
    assert [answers[0].json(), answers[1].json(), shown] == everybody
    assert "unconfirmed" in codes(shown) and shown["waitingPhotos"] == 2
    assert shown["load"]["waiting"] == 1  # the reject is no 확인 대기 any more


def test_the_photos_waiting_for_a_person_say_how_many_the_product_rejected(item):
    """사람 확인 전 is larger than 확인 대기 by the automatic rejects. The server counts them, so both numbers add up."""
    from types import SimpleNamespace

    from backend.api.v2 import report_evaluation
    item.add(None)
    item.add(None, verdict="불합격", initialVerdict="불합격", modelVerdict="NG", reasons=[])
    sheet = item.preview()
    assert (sheet["waitingPhotos"], sheet["load"]["waiting"], sheet["waitingRejected"]) == (2, 1, 1)
    paper = SimpleNamespace(photos=SimpleNamespace(total=2), selection=SimpleNamespace(records=2), load=SimpleNamespace(waiting=1),
                            waitingRejected=1)
    assert report_evaluation.waiting_text(paper).startswith("자동 불합격 1장 포함 · ")


def test_unproven_line_capture_cannot_add_a_good_photo(item):
    item.add("OK", capture="unproven")
    sheet = item.preview()
    assert sheet["photos"]["good"] == 0 and sheet["load"]["waiting"] == 1


def test_a_reject_of_the_same_picture_stops_a_good_even_from_another_model(item):
    from backend.api.v2 import carried, verdicts

    good, = item.add("OK")
    reject, = item.add("NG", modelId="earlier")
    carried.compare(item.project)
    with ledger.connection(store.v2_dir(item.project)) as db:
        for row in (good, reject):
            carried.line_pixels(db, row, "same-picture")
            carried.keep_line_word(db, row, verdicts.line(row), True)
    sheet = item.preview()
    assert sheet["photos"]["good"] == 0 and sheet["load"]["waiting"] == 1


@pytest.mark.usefixtures("opened_release")
def test_an_ended_good_role_never_offers_a_sheet_on_the_old_basis(item):
    ready(item)
    assert item.preview()["conclusion"] == "expandable"
    with store.transaction(item.project) as state:
        store.ask_for_good_label(state, "이름표 없음")
    item.add(None, candidate=True, verdict="합격")
    blocked = item.api.get(item.base + "/evaluation-sheet-preview")
    assert blocked.status_code == 409 and blocked.json()["details"]["reason"] == "no_criterion"
    assert store.read_state(item.project)["criterionEvents"][-1]["kind"] == "normal_label"


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("source,when,own", [
    ("line", "before", "OK"), ("inspection", "after", None), ("deleted", "outside", None),
    ("line", "after", "NG"),
])
def test_another_records_reject_holds_a_candidate_until_the_word_ends(item, source, when, own):
    from backend.api.v2 import carried, pass_stops, verdicts
    from backend.api.v2.operation_time import server_zone

    automatic = dict(modelVerdict="OK", initialVerdict="합격", verdict="합격") if own is None else {}
    candidate, = item.add(own, candidate=True, name="0001.png", **automatic)
    earlier, = item.add("NG", modelId="earlier", **(
        {} if source == "line" else dict(source="run", decisionId="previous-1", runId="previous", rowId=1)))
    if source == "deleted":
        item.deleted_run("previous")
    carried.compare(item.project)
    with ledger.connection(store.v2_dir(item.project)) as db:
        pixels = candidate["pixels"]
        carried.line_pixels(db, candidate, pixels)
        if source == "line":
            carried.line_pixels(db, earlier, pixels)
            carried.keep_line_word(db, earlier, verdicts.line(earlier), True)
        else:
            db.execute("insert or replace into mes.photo_decisions values('previous',1,?,?,'NG',1,0,0,null)",
                       (pixels, earlier["name"]))
            if source == "deleted":
                carried.keep_words(db, "previous", store.read_state(item.project), earlier["time"])
                db.execute("delete from mes.photo_decisions where run='previous'")
        assert candidate["name"] != earlier["name"]
        assert pass_stops.Stops(item.project, store.read_state(item.project), db).rejected(candidate)

    days = {}
    if when == "before":
        with store.transaction(item.project) as state:
            state.setdefault("accessHistory", []).append(dict(event="policy_target_changed", field="reviewThreshold",
                                                            at=(item.clock + timedelta(seconds=1)).isoformat()))
    if when == "outside":
        item.clock += timedelta(days=2)
        days = dict(firstDay=item.clock.astimezone(server_zone()).date().isoformat(),
                    lastDay=datetime.now(server_zone()).date().isoformat())
    ready(item)
    sheet = item.preview(**days)
    assert sheet["conclusion"] == "hold"
    if own == "NG":
        assert sheet["misses"]["missedParts"] == 1 and sheet["misses"]["risks"] == 0
        return
    assert "unresolved_risk" in codes(sheet)
    assert sheet["misses"]["risks"] == 1 and sheet["misses"]["missedRecords"] == 0
    if source in ("inspection", "deleted"):
        stored = item.create(**days)
        assert "unresolved_risk" in codes(stored) and stored["misses"]["risks"] == 1
    if when == "before":
        assert sheet["basis"]["fixedBy"] == "threshold"
        # A later decision replaces the refusal. The old refusal belongs only to that other record.
        earlier.update(humanVerdict="OK", verdict="합격")
        earlier["overrideHistory"].append(dict(at=item.clock.isoformat(), actor="inspector", decision="OK",
                                               previous="NG", revision=2, act=dict(kind="decide", verdict="OK")))
        with ledger.connection(store.v2_dir(item.project)) as db:
            ledger.save(db, earlier)
            carried.keep_line_word(db, earlier, verdicts.line(earlier), True)
            assert not pass_stops.Stops(item.project, store.read_state(item.project), db).rejected(candidate)
        restored = item.preview()
        assert restored["misses"]["risks"] == 0 and restored["conclusion"] == "expandable"


def test_only_matching_pass_candidates_ask_for_another_records_word(item, monkeypatch):
    from backend.api.v2 import carried, pass_stops, verdicts

    item.add(None, candidate=True, count=8)
    candidate, = item.add(None, candidate=True)
    held, = item.add(None)
    other, = item.add("NG", modelId="earlier")
    carried.compare(item.project)
    with ledger.connection(store.v2_dir(item.project)) as db:
        for row in (candidate, held, other):
            carried.line_pixels(db, row, "shared")
        carried.keep_line_word(db, other, verdicts.line(other), True)
    asked, original = [], pass_stops.Stops.rejected

    def counted(stops, record, *, picture_only=False):
        assert picture_only
        asked.append(record["decisionId"])
        return original(stops, record, picture_only=picture_only)

    monkeypatch.setattr(pass_stops.Stops, "rejected", counted)
    assert item.preview()["misses"]["risks"] == 1
    assert asked == [candidate["decisionId"]]


def test_a_reused_file_name_holds_the_line_but_is_no_picture_risk(item):
    from backend.api.v2 import carried, line_inference, live_copies, pass_stops

    name = "0001.png"
    candidate, = item.add(None, candidate=True, modelVerdict="OK", initialVerdict="합격", verdict="합격", name=name)
    item.add("NG", source="run", modelId="earlier", decisionId="later-1", runId="later", rowId=1, name=name)
    carried.compare(item.project)
    data, other = _image(20), _image(200)
    pixels, different = line_inference._pixels(data), line_inference._pixels(other)
    assert pixels and different and pixels != different
    with ledger.connection(store.v2_dir(item.project)) as db:
        carried.line_pixels(db, candidate, pixels)
        db.execute("insert into mes.photo_decisions values('later',1,?,?,'NG',1,0,0,null)", (different, name))
    with ledger.connection(store.v2_dir(item.project)) as db:
        state = store.read_state(item.project)
        stops = pass_stops.Stops(item.project, state, db)
        assert line_inference.contradicted(item.project, db, data, name)
        assert not line_inference.contradicted(item.project, db, data, "other.png")
        assert stops.rejected(candidate) and live_copies._rejected_since(json.dumps(candidate), stops)
        assert not carried.objection_candidates(db, state)(candidate)
        assert not stops.rejected(candidate, picture_only=True)
    for sheet in (item.preview(), item.create()):
        assert sheet["misses"]["risks"] == 0 and "unresolved_risk" not in codes(sheet)
