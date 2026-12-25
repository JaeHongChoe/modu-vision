"""An approval must refer to the photo and decision the human actually reviewed."""

import copy
import json
import time

import pytest
from fastapi import HTTPException

from backend.api.v2 import inspection
from backend.assistant import decision_preview, own_page
from backend.assistant.runtime import approval_target
from backend.tests.photo_shown import look
from backend.tests.test_api_v2 import png
from backend.tests.test_assistant_product_journeys import API, respond, session, start_journey, wait
from backend.tests.test_inspection_runs import terminal

pytest_plugins = ["backend.tests.test_team_server"]


@pytest.fixture
def inspection_project(session, monkeypatch):
    # Use deterministic localization in the route tests. The saved evidence is the product's own.
    _, client = session
    pid = client.post(API, json={"name": "판정 점검", "task": "detection"}).json()["id"]
    base = f"{API}/{pid}"
    monkeypatch.setattr(inspection.routes, "_model", lambda *args, **kwargs: None)
    monkeypatch.setattr(inspection, "Detector", lambda *args: object())
    monkeypatch.setattr(inspection, "run_policy", lambda *args: {"reviewThreshold": .5})
    monkeypatch.setattr(inspection.carry, "runtime_identity", lambda *args: "runtime")
    predicted = dict(verdict="REVIEW", boxes=[dict(x=1, y=2, w=8, h=3, confidence=.5)])
    monkeypatch.setattr(inspection.routes, "_predict", lambda *args, **kwargs: copy.deepcopy(predicted))
    submitted = client.post(base + "/models/job_bcad1234/inspections/upload",
                            files={"files": ("점검용.png", png())})
    submitted.raise_for_status()
    jid = submitted.json()["id"]
    path = f"{base}/inspections/{jid}"
    status = terminal(client, path)
    assert status["processed"] == 1
    return dict(project_id=pid, jid=jid, pid=1), path, status["policyRevision"]


def pending(session, tool, target):
    _, client = session
    final = {"text": "검사 기록을 확인하십시오."}
    steps = [(tool, target), ("final", final)]
    rid, provider = start_journey(session, "판정을 확인하십시오.", steps, project=target["project_id"])
    event = wait(client, rid, "approval", "failed")["events"][-1]
    assert event["type"] == "approval" and event["tool"] == tool, event
    return rid, provider, event


def approve(client, initiated, *, changed=False):
    rid, provider, event = initiated
    respond(client, rid, "approval", event, approve=True)
    view = wait(client, rid, "done", "failed")
    if changed:
        assert view["state"] == "failed"
        end = view["events"][-1]
        assert end["reason"] == "assistant_decision_changed"
        assert end["status"] == 412 and end["tool"] == event["tool"]
        assert provider.calls == [event["tool"]]
    else:
        assert view["state"] == "done", view["events"][-1]
        assert provider.calls == [event["tool"], "final"]


def test_review_approval_records_the_screen_time_instead_of_tool_arguments(session, inspection_project):
    _, client = session
    args, path, policy = inspection_project
    look(client, path, 1)
    client.post(path + "/photos/1/decision", json=dict(
        decision="OK", revision=0, policyRevision=policy, visibleMs=900)).raise_for_status()
    rid, _, event = pending(session, "review_inspection", dict(args, body=dict(
        decision="NG", override=True, policyRevision=policy, revision=1, visibleMs=9000)))
    assert all(row["path"] != "body.visibleMs" for row in event["writeValues"]["rows"])
    time.sleep(.5)  # the card has to have been open for the time that is reported
    respond(client, rid, "approval", event, approve=True, visibleMs=471)
    assert wait(client, rid, "done", "failed")["state"] == "done"
    row, = client.get(path.split("/inspections/")[0] + "/decisions").json()["items"]
    assert row["overrideHistory"][-1]["visibleMs"] == 471


def test_decision_and_undo_preview_matches_a_single_stored_photo(session, inspection_project):
    _, client = session
    args, path, policy = inspection_project

    def current():
        return client.get(path + "/photos").json()["items"][0]

    first = pending(session, "review_inspection", dict(args, body=dict(decision="NG")))
    target = first[-1]["target"]
    assert target["decision"] == "NG"
    assert target["review"].items() >= dict(photoName="점검용.png", mode="inspection",
            revision=0, policyRevision=policy, previous=None, initial="REVIEW", trial=True).items()
    assert current()["decision"] is None
    approve(client, first)
    assert current()["decision"] == "NG" and current()["decisionRevision"] == 1
    # R148: a pass over it has no card.
    rid, _ = start_journey(session, "합격으로 바꾸십시오.", [("review_inspection", dict(args, body=dict(
        decision="OK", override=True, policyRevision=policy, revision=1))), ("final", {"text": "확인하십시오."})],
        project=args["project_id"])
    assert wait(client, rid, "failed", "approval")["events"][-1]["reason"] == "assistant_own_page"
    assert current()["decision"] == "NG"
    undo = pending(session, "undo_inspection", dict(args, policyRevision=policy, revision=1))
    assert undo[-1]["target"]["review"]["previous"] == "NG"
    assert undo[-1]["target"]["review"]["recordedAs"] == "undo"   # the same person's own decision
    assert undo[-1]["target"]["policyRevision"] == policy
    approve(client, undo)
    assert current()["decision"] is None and current()["decisionRevision"] == 2


@pytest.mark.parametrize("tool", ["review_region", "review_inspection"])
@pytest.mark.parametrize("timing", ["waiting", "dispatch"])
def test_another_reviewer_wins_even_if_the_geometry_is_unchanged(
    session, inspection_project, monkeypatch, timing, tool
):
    _, client = session
    args, path, policy = inspection_project

    def current():
        return client.get(path + "/photos").json()["items"][0]

    original = current()["regionDecisions"][0]
    fingerprint = original["evidenceHash"]
    proposal = dict(args, body={"decision": "NG"})
    if tool == "review_region":
        proposal.update(index=0, body=dict(evidenceHash=fingerprint, decision="dismiss"))
    initiated = pending(session, tool, proposal)
    target = initiated[-1]["target"]
    if tool == "review_region":
        assert target["review"]["region"] == {
            "count": 1, "bounds": [1, 2, 8, 3], "previous": None, "inherited": False,
            "imageSize": [64, 64], "points": [[1, 2], [9, 2], [9, 5], [1, 5]],
            "evidenceHash": fingerprint, "endsPass": False,
        }
    writes = []

    def second_reviewer():
        if tool == "review_region":
            client.put(path + "/photos/1/regions/0/decision",
                       json=dict(evidenceHash=fingerprint, decision="confirm")).raise_for_status()
        else:
            look(client, path, 1)
            client.post(path + "/photos/1/decision",
                        json=dict(decision="OK", revision=0, policyRevision=policy)).raise_for_status()
        writes.append(tool)

    if timing == "waiting":
        second_reviewer()
    else:
        # The other writer arrives after the assistant's last read and before the ASGI dispatch.
        runtime = session[0].state.assistant
        invoke = runtime.invoke

        async def competing(run, name, params):
            if name == tool:
                import asyncio
                await asyncio.to_thread(second_reviewer)
            return await invoke(run, name, params)

        monkeypatch.setattr(runtime, "invoke", competing)
    approve(client, initiated, changed=True)
    assert writes == [tool]
    saved = current()
    assert saved["regionDecisions"][0]["evidenceHash"] == fingerprint
    if tool == "review_region":
        assert saved["regionDecisions"][0]["decision"] == "confirm"
        assert saved["decision"] is None
    else:
        assert saved["decision"] == "OK" and saved["decisionRevision"] == 1


@pytest.mark.parametrize("tool,params", [
    ("review_inspection", {"body": {"decision": "NG", "override": True}}),
    ("review_inspection", {"body": {"decision": "OK", "override": 1}}),
    ("review_inspection", {"body": {"decision": "NG", "revision": 0}}),
    ("review_inspection", {"body": {"decision": "NG", "policyRevision": "a" * 64}}),
    ("review_inspection", {"body": {"decision": "NG", "review": {"photoName": "다른 사진"}}}),
    ("review_inspection", {"body": {"decision": "NG"}, "pid": "01"}),
    ("undo_inspection", {"revision": 0, "policyRevision": "a" * 64}),
    ("undo_inspection", {"revision": 1, "policyRevision": "a" * 63}),
    ("review_region", {"index": -1, "body": {"decision": "confirm", "evidenceHash": "a" * 64}}),
    ("review_region", {"index": 1, "body": {"decision": "dismiss", "evidenceHash": "a" * 63}}),
    ("confirm_line", {"body": {"verdict": "NG", "revision": -1}}),
    ("confirm_line", {"body": {"revision": 1}}),
    ("confirm_line", {"body": {"verdict": "NG", "revision": False}}),
], ids=["no-override-version", "numeric-override", "missing-policy", "missing-revision", "spoofed-preview",
        "noncanonical-photo", "undo-zero", "undo-policy", "negative-region", "short-hash",
        "negative-line", "implicit-undo", "boolean-version"])
def test_invalid_decisions_never_reach_approval(tool, params):
    args = {"project_id": "p", "jid": "b" * 32, "pid": 1}
    if tool == "confirm_line":
        args = {"project_id": "p", "decision_id": "d" * 32}
    with pytest.raises(HTTPException, match="422"):
        approval_target(tool, {**args, **params})


@pytest.mark.parametrize("said", [dict(partChecked=True, note="부품을 직접 확인했습니다."), dict(partChecked=True),
                                  dict(note="부품을 직접 확인했습니다.")], ids=["statement", "box", "note"])
def test_no_card_says_that_the_part_of_an_inspected_photo_was_checked(session, inspection_project, said):
    _, client = session
    args, path, _ = inspection_project
    look(client, path, 1)
    target = dict(args, body=dict(decision="OK", **said))
    with pytest.raises(HTTPException) as refused:
        approval_target("review_inspection", {**target, "jid": args["jid"]})
    assert (refused.value.status_code, refused.value.detail) == (422, decision_preview.PART_STATEMENT)
    rid, _ = start_journey(session, "판정을 확인하십시오.", [("review_inspection", target), ("final", {"text": "확인했습니다."})],
                           project=args["project_id"])
    view = wait(client, rid, "approval", "done", "failed")
    assert view["state"] != "approval" and all(event["type"] != "approval" for event in view["events"]), view
    row, = client.get(path + "/photos").json()["items"]
    assert row["decision"] is None and row["decisionRevision"] == 0


def test_line_approval_includes_undo_effect_but_not_operator_identity():
    target = approval_target("confirm_line", {"project_id": "p", "decision_id": "c" * 32,
                                              "body": {"revision": 1, "verdict": None}})
    item = dict(project="p", decisionId="c" * 32, fieldAssignment={"line": True},
                initialVerdict="재검", humanVerdict="NG", verdict="불합격", modelId="job_ab1234",
                overrideHistory=[dict(actor="담당자", decision="NG")], source="api",
                name="재검.png", time="2026-01-01T00:00:00Z", fieldImageAvailable=True)
    view = decision_preview._from_line(json.dumps(item), target)
    assert view["previous"] == "NG" and view["initial"] == "REVIEW"
    assert view["photoName"] == "재검.png" and view["revision"] == 1 and view["imageAvailable"]
    assert "담당자" not in str(view)
    # Which line records can be decided is the confirmation route's rule: a kept photo that was scored is enough without
    # a field assignment. A record with neither a kept photo nor an assignment, or never scored, cannot be decided.
    assert decision_preview._from_line(json.dumps({**item, "fieldAssignment": None, "modelVerdict": "REVIEW"}), target)["imageAvailable"]
    for broken in ({"source": "watch"}, {"project": "other"}, {"fieldAssignment": None},
                   {"fieldAssignment": None, "modelVerdict": "REVIEW", "fieldImageAvailable": False}):
        with pytest.raises(HTTPException, match="422"):
            decision_preview._from_line(json.dumps({**item, **broken}), target)
    for changed in ({"overrideHistory": []}, {"humanVerdict": None}):
        with pytest.raises(HTTPException, match="412"):
            decision_preview._from_line(json.dumps({**item, **changed}), target)


def test_sorting_label_ok_is_not_an_accept_and_a_failed_photo_never_passes(monkeypatch):
    import sqlite3
    from contextlib import closing

    args = {"project_id": "p", "jid": "c" * 32, "pid": 1, "body": {"decision": "OK"}}
    target = approval_target("review_inspection", args)
    spec = dict(mode="sorting", modelId="job_bcad1234", classes=["OK", "작은 부품"])
    row = dict(id=1, name="부품.png", verdict="REVIEW", decision=None)
    monkeypatch.setattr(inspection, "photo", lambda *_: row)
    monkeypatch.setattr(inspection, "decision_revision", lambda *_: 0)
    monkeypatch.setattr(inspection.carry, "read", lambda *_: {})
    with closing(sqlite3.connect(":memory:")) as db:
        db.execute("create table run(spec text)")
        # As a run file, or the copy of an older one that a card reads, always has them.
        db.execute("create table evidence(pid integer primary key, details text)")
        db.execute("""create index invalidated_model_ids on evidence(pid)
                      where json_extract(details,'$.modelInputIssue')=1""")
        db.execute("insert into run values(?)", (json.dumps(spec),))
        view = decision_preview._from_inspection(db, target, "review_inspection")
        assert view["mode"] == "sorting" and view["initial"] == "REVIEW"
        row["processingError"] = "unreadable"
        with pytest.raises(HTTPException) as exc:
            decision_preview._from_inspection(db, target, "review_inspection")
        assert exc.value.detail == decision_preview.BLOCKED
        closed = approval_target("review_inspection", {**args, "body": {"decision":"NG", "closureReason":"원본 판독 불가"}})
        # AD-15: the page makes the person type why, so a photo that could not be processed is closed there.
        with pytest.raises(own_page.OwnPage) as exc:
            decision_preview._from_inspection(db, closed, "review_inspection")
        assert exc.value.place == dict(screen="photo", run=args["jid"], photo=1) and "부품.png" in exc.value.detail


def test_region_approvals_use_run_local_references_without_disclosing_pixels_or_reviewer():
    from backend.assistant.runtime import Runtime, resolve_aliases
    raw = {"regionDecisions": [{"decision": "dismiss", "evidenceHash": "e" * 64,
                                "reviewer": "검사자", "reviewedAt": "2026-10-30T01:02:03Z"}],
           "overrideHistory": [{"actor": "검사자"}], "source": "api", "name": "시편.png"}
    run = {"labels": {}}
    runtime = object.__new__(Runtime)
    data = runtime.compact(run, raw)
    assert data["revision"] == 1
    assert "검사자" not in str(data) and "시편.png" not in str(data) and "e" * 64 not in str(data)
    region, = data["regionDecisions"]
    assert region["decision"] == "dismiss" and region["index"] == 0
    other = runtime.compact({"labels": {}}, raw)
    assert data == runtime.compact(run, raw)
    assert data["regionDecisions"] != other["regionDecisions"]
    args = {"body": {"evidenceHash": region["evidenceHash"]}, "label": region["evidenceHash"]}
    assert resolve_aliases(run, args) == {"body": {"evidenceHash": "e" * 64}, "label": region["evidenceHash"]}
    assert resolve_aliases({"labels": {}}, args) == args


@pytest.mark.parametrize("timing", ["before", "waiting", "dispatch"])
@pytest.mark.parametrize("change", ["claim", "original", "symlink"])
def test_claim_or_unverifiable_photo_never_writes(session, inspection_project, monkeypatch, timing, change):
    from pathlib import Path

    from backend.api.v2 import review_claims

    app, client = session
    args, path, _ = inspection_project
    pid = args["project_id"]
    jid = args["jid"]
    root = next(Path(app.state.core.state.project_dir).glob(f"*-{pid}")) / "v2" / "inspections" / jid
    photo = root / "1"
    tool = "review_inspection"
    proposal = {**args, "body": {"decision": "NG"}}
    before = client.get(path + "/photos").json()["items"][0]
    assert before["decision"] is None and before["decisionRevision"] == 0
    look(client, path, 1)

    def interfere():
        if change == "claim":
            prior = review_claims.active_claim

            def claimed(state, item, at=None):
                return {"owner": "담당자"} if item == f"blocked/{jid}-1" else prior(state, item, at)

            monkeypatch.setattr(review_claims, "active_claim", claimed)
        elif change == "original":
            photo.write_bytes(png(dot=29))
        else:
            saved = photo.with_name("prior")
            photo.rename(saved)
            photo.symlink_to(saved)

    if timing == "before":
        interfere()
        rid, provider = start_journey(session, "확정하십시오.", [(tool, proposal)], project=pid)
    else:
        rid, provider, event = pending(session, tool, proposal)
        if timing == "waiting":
            interfere()
        else:
            runtime = app.state.assistant
            invoke = runtime.invoke

            async def race(run, name, params):
                if name == tool:
                    interfere()
                return await invoke(run, name, params)

            monkeypatch.setattr(runtime, "invoke", race)
        time.sleep(.5)
        respond(client, rid, "approval", event, approve=True, visibleMs=450)

    view = wait(client, rid, "failed", "done", "approval")
    end = view["events"][-1]
    assert view["state"] == "failed", end
    reason = "assistant_decision_claimed" if change == "claim" else "assistant_decision_image"
    assert end["tool"] == tool and end["reason"] == reason
    assert end["status"] == (409 if change == "claim" else 422)
    assert provider.calls == [tool]
    assert client.get(path + "/photos").json()["items"][0] == before


def test_selected_region_uses_oriented_original_coordinates(tmp_path):
    import hashlib
    import sqlite3
    from contextlib import closing

    from PIL import Image

    from backend.engine.oriented_geometry import RotatedBox

    rotated = {"cx": 12, "cy": 25, "width": 6, "height": 3, "angle": 30}
    detection = {"x": 8, "y": 21, "w": 8, "h": 8, "rotated": rotated}
    evidence = {"fingerprint": "a" * 64, "regions": [{"evidenceHash": "f" * 64, "sourceRun": "earlier"}]}
    target = {"pid": 1, "project_id": "p", "evidenceHash": "f" * 64, "index": 0, "decision": "confirm"}
    region = decision_preview._region(dict(boxes=[detection]), evidence, target)
    assert region["points"] == RotatedBox(**rotated).corners().tolist() and region["inherited"]
    exif = Image.Exif()
    exif[274] = 6
    photo = tmp_path / "1"
    Image.new("RGB", (60, 20)).save(photo, format="JPEG", exif=exif)
    raw = json.dumps(dict(photoHash=hashlib.sha256(photo.read_bytes()).hexdigest(),
                          name="회전", modelId="job_1234", project="p"))
    view = dict(mode="inspection", imageAvailable=True, photoName="회전", modelId="job_1234", region=region)
    with closing(sqlite3.connect(tmp_path / "run.sqlite")) as db:
        decision_preview._check_image(db, target, raw, view)
        assert region["imageSize"] == [20, 60]
        region["points"] = [[x + 100, y] for x, y in region["points"]]
        with pytest.raises(HTTPException, match="422"):
            decision_preview._check_image(db, target, raw, view)


def test_line_image_must_still_match_the_actual_record():
    import hashlib
    import sqlite3
    from contextlib import closing

    data = png()
    digest = hashlib.sha256(data).hexdigest()
    raw = json.dumps(dict(photoHash=digest, name="시편", modelId="job_1234", project="p"))
    view = dict(mode="line", imageAvailable=True, photoName="시편", modelId="job_1234")
    with closing(sqlite3.connect(":memory:")) as db:
        db.execute("attach database ':memory:' as mes")
        db.execute("create table mes.field_images(digest text primary key, data blob)")
        db.execute("insert into mes.field_images values(?,?)", (digest, data))
        decision_preview._check_image(db, {"project_id": "p"}, raw, view)
        db.execute("update mes.field_images set data=?", (png(dot=37),))
        with pytest.raises(HTTPException, match="422"):
            decision_preview._check_image(db, {"project_id": "p"}, raw, view)
        db.execute("delete from mes.field_images")
        with pytest.raises(HTTPException, match="422"):
            decision_preview._check_image(db, {"project_id": "p"}, raw, view)
        decision_preview._check_image(db, {"project_id": "p"}, raw, dict(view, imageAvailable=False))
