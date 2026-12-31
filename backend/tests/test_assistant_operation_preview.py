"""Human-only approval targets and registration changes during assistant operations."""

import asyncio
import json
from pathlib import Path

import pytest
from fastapi import HTTPException, Request

from backend.api.v2 import inspection_folders
from backend.api.v2.errors import ApiV2Error
from backend.assistant import operation_preview
from backend.assistant.runtime import approval_target
from backend.tests.test_assistant_decision_preview import inspection_project, pending
from backend.tests.test_assistant_product_journeys import respond, session, start_journey, wait

pytest_plugins = ["backend.tests.test_team_server"]
REGISTRY = "/api/v2/server/inspection-folders"


@pytest.fixture
def pair(session, tmp_path_factory, monkeypatch):
    tmp_path = tmp_path_factory.mktemp("share")
    _, client = session
    monkeypatch.setenv("MODU_INSPECTION_ROOTS", str(tmp_path))
    src, dest = tmp_path / "incoming", tmp_path / "sorted"
    src.mkdir()
    dest.mkdir()
    body = dict(name="부품 검사", input=str(src), output=str(dest), outputName="보관용 사본")
    response = client.post(REGISTRY, json=body)
    response.raise_for_status()
    return body, response.json()["id"]


@pytest.mark.parametrize("name,invalid", [
    ("start_watch", dict(publication="unknown")),
    ("start_watch", dict(quietSeconds=float("inf"))),
    ("start_watch", dict(quietSeconds=float("nan"))),
    ("start_watch", dict(quietSeconds="4")),
    ("start_watch", dict(maxAttempts=True)),
    ("start_watch", dict(temporaryPattern="\n")),
    ("start_watch", dict(expectedIntervalSeconds=0)),
    ("start_watch", dict(copyTo=" \u202e")),
    ("start_watch", dict(outputRevision="a" * 64)),
    ("inspect_folder", dict(folder="")),
    ("inspect_folder", dict(bundleId=" ")),
    ("copy_inspection", dict(inputRevision="a" * 64)),
    ("copy_inspection", dict(bundleId="분류")),
    ("copy_inspection", dict(inspection={})),
], ids=["publication", "infinite", "nan", "coercion", "boolean", "blank-pattern", "interval", "bidi",
        "forged-output", "empty", "bundle", "forged-input", "ignored-option", "forged-run"])
def test_invalid_folder_requests_never_reach_the_reviewer(name, invalid):
    target = dict(jid="a" * 32) if name == "copy_inspection" else dict(model_id="job_afe901")
    with pytest.raises(HTTPException, match="422"):
        approval_target(name, dict(project_id="p", body={"folder": "등록", **invalid}, **target))


def test_watch_defaults_and_all_explicit_options_are_reviewed(pair, session, monkeypatch):
    app, _ = session
    body, _ = pair
    start = dict(project_id="p", model_id="job_abc234", body={"folder": body["name"]})
    target = approval_target("start_watch", start)
    assert target == {"project_id": "p", "model_id": "job_abc234", "folder": body["name"],
                      "publication": "settled", "quietSeconds": 5, "maxAttempts": 3, "temporaryPattern": "*.tmp*"}
    request = Request({"type": "http", "app": app.state.core})
    monkeypatch.setenv("MODU_INPUT_EXPECTED_INTERVAL_SECONDS", "375")
    assert operation_preview._directories(request, "start_watch", target)["defaultIntervalSeconds"] == 375
    options = dict(folder=body["name"], publication="marker", quietSeconds=1.25, maxAttempts=6,
                   temporaryPattern="*.pending", copyTo=body["name"], expectedIntervalSeconds=84)
    target = approval_target("start_watch", {**start, "body": options})
    assert options.items() <= target.items()
    info = operation_preview._directories(request, "start_watch", target)
    assert "defaultIntervalSeconds" not in info
    assert info["outputName"] == body["outputName"]
    assert len(info["inputRevision"]) == len(info["outputRevision"]) == 64
    assert info["inputRevision"] != info["outputRevision"]
    assert all(body[key] not in json.dumps(info) for key in ("input", "output"))
    with operation_preview.guard_folders("start_watch", info):
        for kind in ("input", "output"):
            with inspection_folders.registered(request, kind, body["name"]) as (path, _):
                assert path == Path(body[kind])
    assert inspection_folders.approved_folders.get() is None


@pytest.mark.parametrize("kind,name", [("input", "start_watch"), ("output", "start_watch"), ("input", "inspect_folder")])
def test_open_descriptor_must_still_match_the_approval(pair, session, kind, name):
    body, _ = pair
    request = Request({"type": "http", "app": session[0].state.core})
    target = dict(folder=body["name"], copyTo=body["name"] if name == "start_watch" else None)
    info = operation_preview._directories(request, name, target)
    path = Path(body[kind])
    path.rename(path.with_name("old"))
    path.mkdir()
    with pytest.raises(ApiV2Error) as caught, operation_preview.guard_folders(name, info):
        with inspection_folders.registered(request, kind, body["name"]):
            pytest.fail("A new directory cannot inherit the previous approval")
    assert caught.value.status == 412 and caught.value.code == "folder_changed"
    assert inspection_folders.approved_folders.get() is None


def run_target(project, **data):
    args, _, _ = project
    return dict(project_id=args["project_id"], jid=args["jid"], **data)


@pytest.mark.parametrize("change", ["new-registration", "replaced-directory", "display-name"])
@pytest.mark.parametrize("when", ["waiting", "dispatch"])
def test_copy_never_reaches_a_replacement_folder(session, pair, inspection_project, monkeypatch, when, change):
    app, client = session
    body, identifier = pair
    tool = "copy_inspection"
    args = run_target(inspection_project, body=dict(folder=body["name"]))
    rid, provider, event = pending(session, tool, args)
    target = event["target"]
    assert target["outputName"] == body["outputName"]
    assert target["inspection"]["reviewCount"] == target["inspection"]["processed"] == 1
    assert body["output"] not in json.dumps(event) and body["input"] not in json.dumps(event)
    dest = Path(body["output"])

    def replace():
        if change == "new-registration":
            client.delete(f"{REGISTRY}/{identifier}").raise_for_status()
            created = client.post(REGISTRY, json=body)
            created.raise_for_status()
            assert created.json()["id"] != identifier
        elif change == "display-name":
            response = client.patch(f"{REGISTRY}/{identifier}", json=dict(name=body["name"], outputName="새 이름"))
            response.raise_for_status()
        else:
            dest.rename(dest.with_name("old"))
            dest.mkdir()

    if when == "waiting":
        replace()
    else:
        invoke = app.state.assistant.invoke

        async def race(run, name, params):
            if name == tool:
                await asyncio.to_thread(replace)
            return await invoke(run, name, params)

        monkeypatch.setattr(app.state.assistant, "invoke", race)
    respond(client, rid, "approval", event, approve=True)
    end = wait(client, rid, "failed", "done")["events"][-1]
    assert end["type"] == "error" and end["status"] == 412, end
    assert end["reason"] == "assistant_operation_changed" and end["tool"] == tool
    # A registration puts its mark into the folder. Nothing else came in.
    assert not [path for folder in (dest, dest.with_name("old")) for path in folder.glob("*") if path.name != inspection_folders.MARK]
    assert provider.calls == [tool]


@pytest.mark.parametrize("name", ["cancel_inspection", "watch_control", "delete_inspection", "copy_inspection"])
def test_unavailable_action_is_refused_before_approval(session, inspection_project, name):
    _, client = session
    target = run_target(inspection_project)
    if name == "watch_control":
        target["action"] = "pause"
    if name == "copy_inspection":
        target["body"] = {"folder": "없는 이름"}
    rid, provider = start_journey(session, "대상을 확인하십시오.", [(name, target)], project=target["project_id"])
    view = wait(client, rid, "failed", "approval", "done")
    assert view["state"] == "failed" and not any(e["type"] == "approval" for e in view["events"])
    end = view["events"][-1]
    expected = "assistant_folder_unavailable" if name == "copy_inspection" else "assistant_operation_unavailable"
    if name == "delete_inspection":
        expected = "assistant_archive_first"
        assert "먼저 보관" in end["text"]
    assert end["reason"] == expected and end["tool"] == name
    assert provider.calls == [name]


def test_watch_queue_only_reaches_the_human_receipt(session, pair, inspection_project):
    from backend.tests.test_api_v2 import png
    from backend.tests.test_inspection_runs import terminal
    from backend.tests.test_operating_model import mark_designated
    from time import monotonic, sleep

    app, client = session
    body, _ = pair
    pid = inspection_project[0]["project_id"]
    model = "job_bcad1234"
    mark_designated(app.state.core.state.project_dir, pid, model)
    base = f"/api/v2/projects/{pid}"
    started = client.post(f"{base}/models/{model}/inspections/watch",
                          json={"folder": body["name"], "quietSeconds": 300})
    started.raise_for_status()
    jid = started.json()["id"]
    path = f"{base}/inspections/{jid}"
    args = dict(project_id=pid, jid=jid)

    def final(ctx):
        result = ctx["history"][-1]["result"]
        assert result["id"] == jid and result["total"] == result["processed"] == 0
        assert not {"queueLength", "folder", "watch"}.intersection(result)
        return {"text": "검사 기록을 확인하십시오."}

    try:
        (Path(body["input"]) / "접수.png").write_bytes(png())
        until = monotonic() + 10
        while client.get(path).json().get("queueLength") != 1:
            assert monotonic() < until
            sleep(.05)

        for name in ("inspection_status", "watch_control", "cancel_inspection"):
            target = dict(args, action="pause") if name == "watch_control" else args.copy()
            rid, provider = start_journey(session, "실시간 검사를 확인하십시오.",
                                          [(name, target), ("final", final)], project=pid)
            if name != "inspection_status":
                approval = wait(client, rid, "approval", "failed")["events"][-1]
                assert approval["type"] == "approval" and approval["tool"] == name
                respond(client, rid, "approval", approval, approve=True)
            receipt = wait(client, rid, "done", "failed")
            assert receipt["state"] == "done" and provider.calls == [name, "final"]
            step, = [e for e in receipt["events"] if e.get("operationId", "").startswith(name + "_")
                     and e["type"] in {"progress", "result"}]
            assert step["result"]["queueLength"] == 1
            assert step["result"]["total"] == 0
            assert not {"folder", "watch"}.intersection(step["result"])
    finally:
        client.post(path + "/cancel").raise_for_status()
        assert terminal(client, path)["state"] == "aborted"


def test_copied_files_are_counted_without_sending_folder_names(session, inspection_project, pair):
    _, client = session
    body, _ = pair
    tool = "copy_inspection"
    args = run_target(inspection_project, body={"folder": body["name"]})

    def final(ctx):
        result = ctx["history"][-1]["result"]
        assert result["runId"] == args["jid"] and result["processed"] == result["copiedCount"] == 1
        assert body["name"] not in str(result) and body["outputName"] not in str(result)
        return {"text": "검사 기록을 확인하십시오."}

    for _ in range(2):
        rid, _ = start_journey(session, "사진을 복사하십시오.", [(tool, args), ("final", final)],
                               project=args["project_id"])
        event = wait(client, rid, "approval", "failed")["events"][-1]
        respond(client, rid, "approval", event, approve=True)
        assert wait(client, rid, "done", "failed")["state"] == "done"
    assert len(list(Path(body["output"]).rglob("*.png"))) == 2


def test_missing_source_keeps_one_copy_receipt_and_stops_the_run(session, inspection_project, pair):
    app, client = session
    body, _ = pair
    tool = "copy_inspection"
    args = run_target(inspection_project, body={"folder": body["name"]})
    rid, provider, event = pending(session, tool, args)
    project = next(Path(app.state.core.state.project_dir).glob(f"*-{args['project_id']}"))
    photo = project / "v2" / "inspections" / args["jid"] / "1"
    photo.rename(photo.with_suffix(".missing"))
    respond(client, rid, "approval", event, approve=True)
    view = wait(client, rid, "failed", "done")
    assert view["state"] == "failed"
    receipt, end = view["events"][-2:]
    assert receipt["type"] == "result" and receipt["text"] == operation_preview.INCOMPLETE
    assert receipt["result"]["processed"] == 1 and receipt["result"]["copiedCount"] == 0
    assert receipt["result"]["runId"] == args["jid"]
    assert body["name"] not in str(receipt["result"]) and body["outputName"] not in str(receipt["result"])
    assert len([e for e in view["events"] if e["type"] == "result" and
                e["operationId"] == receipt["operationId"]]) == 1
    assert end["reason"] == "assistant_copy_incomplete" and end["status"] == 409 and end["tool"] == tool
    assert provider.calls == [tool]
    assert not list(Path(body["output"]).rglob("*.png"))


def test_archive_and_deletion_review_the_correct_run(session, inspection_project):
    _, client = session
    args = run_target(inspection_project)
    _, path, policy = inspection_project
    for tool in ("archive_inspection", "delete_inspection"):
        rid, _, event = pending(session, tool, args)
        context = event["target"]["inspection"]
        assert context["archived"] == (tool == "delete_inspection")
        assert context["policyRevision"] == policy and context["modelId"] == "job_bcad1234"
        assert context["reviewCount"] == 1 and context["total"] == context["processed"] == 1
        assert "사진 업로드 검사" in context["displayName"]
        assert context["folder"] is None
        assert context["createdAt"] and context["createdAt"] == client.get(path).json()["createdAt"]
        if tool == "delete_inspection":
            assert event["recoverable"] is False
        respond(client, rid, "approval", event, approve=True)
        assert wait(client, rid, "failed", "done")["state"] == "done"
        archive = client.get(path + "/archive").json()
        assert archive["archivedAt"] and bool(archive["deletedAt"]) == (tool == "delete_inspection")


def test_completed_by_another_user_is_a_change_after_approval(session, inspection_project):
    _, client = session
    _, path, _ = inspection_project
    tool = "archive_inspection"
    rid, provider, event = pending(session, tool, run_target(inspection_project))
    client.post(path + "/archive").raise_for_status()
    respond(client, rid, "approval", event, approve=True)
    end = wait(client, rid, "failed", "done")["events"][-1]
    assert end["status"] == 412 and end["reason"] == "assistant_operation_changed" and end["tool"] == tool
    assert provider.calls == [tool]


@pytest.mark.parametrize("tool", ["archive_inspection", "delete_inspection"])
@pytest.mark.parametrize("kind", ["photo", "region"])
def test_do_not_retire_an_inspection_after_a_late_decision(session, inspection_project, monkeypatch, kind, tool):
    app, client = session
    _, path, policy = inspection_project
    if tool == "delete_inspection":
        client.post(path + "/archive").raise_for_status()
    rid, provider, event = pending(session, tool, run_target(inspection_project))
    runtime = app.state.assistant
    invoke = runtime.invoke

    def second_reviewer():
        if kind == "region":
            region = client.get(path + "/photos").json()["items"][0]["regionDecisions"][0]
            client.put(path + "/photos/1/regions/0/decision",
                       json=dict(evidenceHash=region["evidenceHash"], decision="confirm")).raise_for_status()
        else:
            client.post(path + "/photos/1/decision",
                        json=dict(decision="NG", revision=0, policyRevision=policy)).raise_for_status()

    async def competing(run, name, params):
        if name == tool:
            await asyncio.to_thread(second_reviewer)
        return await invoke(run, name, params)

    monkeypatch.setattr(runtime, "invoke", competing)
    respond(client, rid, "approval", event, approve=True)
    end = wait(client, rid, "failed", "done")["events"][-1]
    assert end["type"] == "error" and end["status"] == 412, end
    assert end["reason"] == "assistant_operation_changed" and end["tool"] == tool
    assert provider.calls == [tool]
    archive = client.get(path + "/archive").json()
    assert not archive["deletedAt"] and bool(archive["archivedAt"]) == (tool == "delete_inspection")
    photo = client.get(path + "/photos").json()["items"][0]
    if kind == "region":
        assert photo["regionDecisions"][0]["decision"] == "confirm"
    else:
        assert photo["decision"] == "NG"


def test_refused_operating_inspection_tells_the_reason(session, pair, inspection_project):
    from backend.api.v2 import localization_gate, store
    from backend.tests.model_fixture import write_model
    from backend.tests.test_may_inspect_2026_12_25 import MEASURED, detection
    from backend.tests.test_operating_model import _project, mark_designated
    app, client = session
    pid = inspection_project[0]["project_id"]
    model = "job_bcad1234"
    project = _project(app.state.core, pid)
    root = Path(project["models_dir"]) / model
    write_model(root, "detection")
    result = detection(*MEASURED)
    (root / "detection_evaluation.json").write_text(json.dumps(result))
    with store.transaction(project) as state:
        store.add_job(state, model, "training", last_state="done", frozenResults=dict(result, modelId=model))
    mark_designated(app.state.core.state.project_dir, pid, model)
    args = dict(project_id=pid, model_id=model, body=dict(folder=pair[0]["name"]))
    rid, _, event = pending(session, "inspect_folder", args)
    respond(client, rid, "approval", event, approve=True)
    end = wait(client, rid, "done", "failed")["events"][-1]
    assert end["reason"] == "model_may_not_inspect" and end["text"] == localization_gate.FEW_FOUND


@pytest.mark.parametrize("tool", ["review_inspection", "archive_inspection", "create_inspection_report"])
def test_inspection_deleted_while_approval_waits_is_named(session, inspection_project, tool):
    _, client = session
    args, path, _ = inspection_project
    target = dict(args, body=dict(decision="NG")) if tool == "review_inspection" else run_target(inspection_project)
    rid, _, card = pending(session, tool, target)
    client.post(path + "/archive").raise_for_status()
    client.delete(path, params=dict(expectedReviewCount=1)).raise_for_status()
    respond(client, rid, "approval", card, approve=True)
    end = wait(client, rid, "failed", "done")["events"][-1]
    assert end["reason"] == "assistant_inspection_deleted" and "삭제" in end["text"]
