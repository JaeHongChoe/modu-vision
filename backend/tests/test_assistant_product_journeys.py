"""Assistant journeys through the authenticated team listener using generated photos."""

import io
import json
import os
from pathlib import Path
import time
from zipfile import ZipFile

import pytest

from backend.api.v2 import display_names, store
from backend.assistant.tool_help import ROUTE_NAMES, TOOL_AREA
from backend.tests.learnable_photos import SMALL_RECIPE, imported_learnable, learnable_drop
from backend.tests.test_api_v2 import (
    save_good_label,
    installed_optional_task_engines,
    png,
    wait as wait_job,
)
from backend.tests.test_crosscheck_verdict import project_of
from backend.tests.test_getitune_journey import unlearned_is_kept  # noqa: F401  (fixture)
from backend.tests.test_team_assistant import BASE, session, wait

pytest_plugins = ["backend.tests.test_team_server"]
API = "/api/v2/projects"


@pytest.fixture
def product_session(session, monkeypatch):
    if not Path(os.environ.get("MODU_GETITUNE_PYTHON", "/missing")).is_file():
        pytest.skip("isolated GetiTune worker is required")
    session[0].state.core.state.v2_training_profile = "product"
    monkeypatch.setenv("MODU_GETITUNE_PRETRAINED", "0")
    return session


class ScriptedJourney:
    def __init__(self, steps):
        self.steps = iter(steps)
        self.pending = None
        self.calls = []

    async def turn(self, ctx, tools, limit):
        if self.pending is None:
            self.pending = next(self.steps)
        name, data = self.pending
        visible = {tool["name"] for tool in tools}
        if name not in {"final", *visible}:
            assert "select_tool_area" in visible
            area = TOOL_AREA[ROUTE_NAMES.get(name, name)]
            assert ctx["history"][-1:] != [{"tool": "select_tool_area", "result": {"area": area}}]
            return ("select_tool_area", {"area": area}), 1
        self.pending = None
        self.calls.append(name)
        return (name, data(ctx) if callable(data) else data), 1


def result(ctx, tool):
    return next(row["result"] for row in reversed(ctx["history"]) if row.get("tool") == tool)


def start_journey(session, prompt, steps, **data):
    app, client = session
    provider = ScriptedJourney(steps)
    if os.environ.get("MODU_ASSISTANT_LIVE_REPLAY") == "1":
        from backend.tests.assistant_live_replay import LiveReplay

        app.state.assistant.provider = LiveReplay(provider)
    else:
        app.state.assistant.provider = provider
    response = client.post(BASE + "/runs", json={"message": prompt, **data})
    response.raise_for_status()
    return response.json()["id"], provider


def respond(client, rid, kind, event, **payload):
    response = client.post(f"{BASE}/runs/{rid}/{kind}", json={
        "requestId": event["requestId"], **payload,
    })
    response.raise_for_status()
    deadline = time.monotonic() + 5
    while client.get(f"{BASE}/runs/{rid}/events").json()["events"][-1] == event:
        assert time.monotonic() < deadline
        time.sleep(0.01)


def approve(client, rid, tool, **target):
    view = wait(client, rid, "approval")
    event = view["events"][-1]
    assert event["tool"] == tool
    assert target.items() <= event["target"].items()
    respond(client, rid, "approval", event, approve=True)


def started_job(client, rid, tool):
    """The job an approved tool call started, once the assistant has its answer."""
    deadline = time.monotonic() + 60
    while time.monotonic() < deadline:
        for event in client.get(f"{BASE}/runs/{rid}/events").json()["events"]:
            if event["type"] == "result" and event.get("operationId", "").startswith(tool + "_"):
                return event["result"]["id"]
        time.sleep(0.05)
    pytest.fail(f"{tool} started no job")


def checked(session, project, path, **body):
    response = session[1].post(f"{API}/{project}{path}", json=body)
    response.raise_for_status()
    return response.json()


def assert_calls(view, scripted, steps):
    expected = [name for name, _ in steps]
    assert scripted.calls == expected
    # A question to the person is no call of a route. That it was asked is in ``scripted.calls``.
    routes = [ROUTE_NAMES.get(name, name) for name in expected if name not in ("final", "ask_user")]
    calls = [
        event["operationId"].split("_api_v2_", 1)[0]
        for event in view["events"] if event["type"] == "call"
    ]
    assert [name for name in calls if name in routes] == routes


def test_build_from_folder_report_misses_and_download_package(product_session, monkeypatch, tmp_path_factory):
    tmp_path = tmp_path_factory.mktemp("share")
    session = product_session
    _, c = session
    files, data = learnable_drop()
    upload = c.post(BASE + "/uploads?purpose=import_photos", files=files, data=data)
    upload.raise_for_status()
    handle = upload.json()["handle"]
    source = tmp_path / "watch"
    source.mkdir()
    (source / "sample.png").write_bytes(png())
    monkeypatch.setenv("MODU_INSPECTION_ROOTS", str(tmp_path))
    c.post("/api/v2/server/inspection-folders", json={
        "name": "camera", "input": str(source),
    }).raise_for_status()

    def scope(ctx, **data):
        return dict(project_id=ctx["project"], **data)

    def model_scope(ctx):
        return scope(ctx, model_id=result(ctx, "get_job")["modelId"])

    def final(ctx):
        evidence = result(ctx, "model_results")
        assert result(ctx, "download_model_package") == {"downloadReady": True}
        misses = evidence["validationPolicy"]["counts"]["missed"]
        return {"text": f"검증에서 놓친 불량은 {misses}장입니다. 모델 패키지를 준비했습니다."}

    steps = [
        ("create_project", {"body": {"name": "양불 검사 여정"}}),
        ("import_photos", lambda ctx: scope(ctx, handle=handle)),
        ("patch_project", lambda ctx: scope(ctx, body={"normalLabel": "OK"})),
        ("start_training", lambda ctx: scope(ctx, body={"speed": "fast", "advanced": SMALL_RECIPE})),
        ("model_results", model_scope),
        ("download_model_package", model_scope),
        ("inspection_folders", scope),
        # 실시간 검사는 운영 모델로만 시작한다. 지정은 사람이 화면에서 한다 (R148): 도우미가 묻고 기다린다
        ("ask_user", {"text": "운영의 모델 화면에서 이 모델을 지정하셨습니까?"}),
        ("start_watch", lambda ctx: dict(model_scope(ctx), body={
            "folder": result(ctx, "inspection_folders")["input"][0],
        })),
        ("final", final),
    ]
    rid, scripted = start_journey(session, "업로드 폴더로 양불 모델을 학습하고 미검 수와 패키지를 알려 주십시오. camera 폴더 감시도 시작하십시오.", steps, handles=[handle])
    # Every write waits for a card, creating the project and importing the photos included (security review RV-8).
    approve(c, rid, "create_project", name="양불 검사 여정")
    pending = wait(c, rid, "approval")["events"][-1]
    project = pending["target"]["project_id"]
    approve(c, rid, "import_photos", project_id=project)
    approve(c, rid, "patch_project", project_id=project, normalLabel="OK")
    approve(c, rid, "start_training", project_id=project, speed="fast")
    question = wait(c, rid, "question")["events"][-1]
    model = c.get(f"{API}/{project}").json()["latestModelId"]
    c.put(f"{API}/{project}/models/{model}/active", json={"reason": "업로드 폴더 모델로 감시 시작"}).raise_for_status()
    respond(c, rid, "answer", question, answer="지정했습니다.")
    approve(c, rid, "start_watch", folder="camera", quietSeconds=5.0)
    try:
        view = wait(c, rid, "done")
        watch_id = next(e["result"]["id"] for e in view["events"]
                        if e.get("operationId", "").startswith("start_watch_") and e["type"] == "result")
        assert c.get(f"{API}/{project}/inspections/{watch_id}").json()["state"] in {"accepted", "running"}
    finally:
        from backend.tests.test_inspection_runs import terminal

        for run in c.get(f"{API}/{project}/inspections").json()["items"]:
            if run["state"] in {"accepted", "running", "paused"}:
                path = f"/inspections/{run['id']}"
                checked(session, project, path + "/cancel")
                assert terminal(c, f"{API}/{project}{path}")["state"] == "aborted"
    assert_calls(view, scripted, steps)
    project_state = c.get(f"{API}/{project}").json()
    assert project_state["photoCount"] == 32
    expected = f"{API}/{project}/models/{project_state['latestModelId']}"
    link = next(e["result"]["downloadUrl"] for e in view["events"] if "downloadUrl" in e.get("result", {}))
    assert link == expected + "/package"
    with ZipFile(io.BytesIO(c.get(link).content)) as archive:
        assert any(name.endswith(".onnx") for name in archive.namelist())
    model = c.get(expected + "/results").json()
    assert f"{model['validationPolicy']['counts']['missed']}장" in view["events"][-1]["text"]


def test_search_three_and_keep_fewest_misses(product_session):
    session = product_session
    app, c = session
    project = c.post(API, json={"name": "후보 셋"}).json()["id"]
    imported_learnable(c, project)
    save_good_label(c, f"{API}/{project}", "OK").raise_for_status()
    options = [
        dict(SMALL_RECIPE, splitRatios=[.6, .2, .2], augmentation=augmentation)
        for augmentation in ("none", "standard", "strong")
    ]

    winner = []

    def keep(ctx):
        ranked = result(ctx, "get_job")
        assert ranked["state"] == "done" and ranked["runs"] == 3
        best = ranked["selectedModelId"]
        misses = {item["modelId"]: item["missed"] for item in ranked["models"]}
        assert misses[best] == min(misses.values())
        winner.append(best)
        return dict(project_id=project, model_id=best, body={"reason": "검증 미검이 가장 적은 후보"})

    steps = [
        ("search_models", dict(project_id=project, body=dict(maxRuns=3, candidates=options))),
        ("activate_model", keep),
    ]
    rid, scripted = start_journey(session, "후보 3개를 같은 검증 사진에서 비교하고 미검이 가장 적은 모델을 선택하십시오.", steps, project=project)
    approve(c, rid, "search_models", project_id=project, maxRuns=3, candidates=options)
    # Nearly all the time goes into three real CPU trainings, one after another: 30 s each on a quiet machine, up to
    # six minutes on one with five runnable tasks per core. So wait for the search itself, with the bound the other
    # real CPU trainings have (test_getitune_journey.trained), and then for the end of the run.
    search = started_job(c, rid, "search_models")
    assert wait_job(c, project, search, timeout=600, while_moving=True)["state"] == "done"
    # R148: the run ends with a sentence that names the best candidate. A person designates it on the model page.
    view = wait(c, rid, "failed", "approval")
    end, (best,) = view["events"][-1], set(winner)
    assert (end["type"], end["reason"], end["place"]) == ("error", "assistant_own_page", {"screen": "operate/model"}), end
    job = store.read_state(project_of(app.state.core, project))["jobs"][best]
    started = display_names.local_timestamp(job["created_at"], seconds=True)
    assert f"학습 시작 {started}" in end["text"] and best.removeprefix("job_")[:6] not in end["text"], end["text"]
    assert scripted.calls == [name for name, _ in steps]
    assert c.get(f"{API}/{project}").json()["activeModelId"] is None


def test_ocr_format_folder_review_and_reason(session, monkeypatch, tmp_path_factory, installed_optional_task_engines):
    tmp_path = tmp_path_factory.mktemp("share")
    from backend.engine import ocr_runtime

    _, c = session
    project = c.post(API, json={"name": "문자 판독", "task": "text_reading"}).json()["id"]
    base = f"{API}/{project}"
    monkeypatch.setattr(ocr_runtime, "load", lambda *args: (None, None, None))
    monkeypatch.setattr(ocr_runtime, "recognize", lambda crop, *_: (
        "LOT-I5" if crop[1, 1, 2] >= 200 else "LOT-15", [.999] * 6,
    ))
    upload = c.post(base + "/imports", files=[
        ("files", ("reference.png", png())),
        ("files", ("independent.png", png(110))),
    ])
    upload.raise_for_status()
    assert wait_job(c, project, upload.json()["id"])["state"] == "done"
    photos = [item["id"] for item in c.get(base + "/photos").json()["items"]]
    photo = photos[0]
    source = tmp_path / "camera"
    source.mkdir()
    (source / "valid.png").write_bytes(png())
    (source / "invalid-format.png").write_bytes(png(200))
    (source / "unreadable.png").write_bytes(b"not a photo")
    monkeypatch.setenv("MODU_INSPECTION_ROOTS", str(tmp_path))
    registration = c.post("/api/v2/server/inspection-folders", json={"name": "camera", "input": str(source)})
    registration.raise_for_status()
    rule = dict(pattern="@@@-##")

    def model(ctx):
        return result(ctx, "create_ocr_reader")["modelId"]

    def folder(ctx):
        return dict(project_id=project, model_id=model(ctx), body={
            "folder": result(ctx, "inspection_folders")["input"][0],
        })

    def review(ctx):
        status = result(ctx, "inspection_status")
        assert status["reviewCount"] >= 1
        return dict(project_id=project, jid=status["id"], verdict="REVIEW")

    def final(ctx):
        pages = [row["result"]["items"] for row in ctx["history"] if row.get("tool") == "inspection_results"]
        reasons = [p.get("reasonCode") for p in pages[0]]
        assert set(reasons) & {"unreadable", "ocr_engine_error"}
        rejected, = pages[1]
        assert rejected["verdict"] == rejected["readings"][0]["verdict"] == "NG"
        return {"text": "사진을 열 수 없어 재검이 필요합니다. 다른 사진의 문자는 형식 규칙을 위반해 불합격입니다."}

    steps = [
        ("create_ocr_reader", dict(project_id=project, body=dict(
            referencePhotoId=photo, enhanced=False, regions=[dict(box=[0, 0, 32, 32], rule=rule)],
            calibration=[dict(photoId=pid, texts=["LOT-15"]) for pid in photos],
        ))),
        ("inspection_folders", dict(project_id=project)),
        ("inspect_folder", folder),
        ("inspection_results", review),
        ("inspection_results", lambda ctx: {**review(ctx), "verdict": "NG"}),
        ("final", final),
    ]
    rid, scripted = start_journey(session, "LOT 형식 판독기를 만들고 camera의 재검과 불합격 이유를 확인하십시오.", steps, project=project)
    approve(c, rid, "create_reader", project_id=project, referencePhotoId=photo)
    approve(c, rid, "inspect_folder", folder="camera")
    view = wait(c, rid, "done")
    assert_calls(view, scripted, steps)
    model_id = c.get(base + "/models").json()["items"][0]["id"]
    assert c.get(base + "/designations").json()["items"][0]["viaAssistant"] is True
    assert c.get(f"{base}/models/{model_id}/results").json()["regions"][0]["rule"]["pattern"] == rule["pattern"]
    assert "사진을 열 수 없어" in view["events"][-1]["text"]
    assert "형식 규칙을 위반해 불합격" in view["events"][-1]["text"]


def test_draft_boxes_wait_for_human_then_train(product_session, unlearned_is_kept, monkeypatch):  # noqa: F811
    from backend.api.v2 import detection, prelabel, routes, store

    session = product_session
    app, c = session
    project = c.post(API, json={"name": "사전 박스 여정", "task": "detection"}).json()["id"]
    base = f"{API}/{project}"
    checked(session, project, "/labels", name="pit")
    images = [("files", (f"{i}.png", png(dot=i))) for i in range(12)]
    upload = c.post(base + "/imports", files=images)
    upload.raise_for_status()
    assert wait_job(c, project, upload.json()["id"])["state"] == "done"
    target, *reviewed = c.get(base + "/photos").json()["items"]
    box = dict(id="manual", cls="pit", x=1, y=1, w=50, h=50)
    for i, photo in enumerate(reviewed):
        c.put(base + f"/photos/{photo['id']}/annotation", json=dict(
            revision=0, reviewed=True, boxes=[box] if i % 3 else [],
        )).raise_for_status()

    # A deterministic starter model supplies verified geometry; the final job
    # uses the actual detection training engine and the confirmed annotations.
    root = next(path for path in Path(app.state.core.state.project_dir).iterdir() if path.name.endswith("-" + project))
    meta = dict(id=project, task="detection", project_dir=str(root), models_dir=str(root / "models"))
    starter = "job_" + "f" * 32
    model_root = root / "models" / starter
    model_root.mkdir(parents=True)
    (model_root / "detector.onnx").write_bytes(b"fixture")
    (model_root / "model_meta.json").write_text(json.dumps({"classes": ["pit"], "confidence": .5}), encoding="utf-8")
    validation = []
    for i in range(20):
        source = root / "v2" / f"validation-{i}.png"
        source.write_bytes(png(dot=100 + i))
        validation.append([str(source), [[1, 1, 51, 51, 0]], "val", str(i), source.name])
    (model_root / "getitune-input.json").write_text(json.dumps({"rows": validation}), encoding="utf-8")
    with store.transaction(meta) as state:
        store.add_job(state, starter, "training", last_state="done",
                      signature=detection.signature(state), validationOnly=True)
    view = routes._training_view
    monkeypatch.setattr(routes, "_training_view", lambda req, p, jid: {"state": "done"} if jid == starter else view(req, p, jid))
    monkeypatch.setattr(prelabel.Detector, "predict", lambda *args, **kwargs: [
        dict(cls="pit", x=1, y=1, w=50, h=50, confidence=.95),
    ])
    monkeypatch.setattr(prelabel.Detector, "overflow_score", None, raising=False)
    scope = dict(project_id=project)
    photo_scope = dict(scope, photo_id=target["id"])

    def review_action(ctx, action):
        proposal = result(ctx, "get_prelabel_photo" if action == "accept" else "review_prelabel")
        assert proposal["batch"]["proposals"]
        body = dict(action=action, revision=proposal["photo"]["revision"],
                    photoVersion=proposal["photo"]["photoVersion"], operationId=action)
        if action == "accept":
            body["proposalId"] = proposal["batch"]["proposals"][0]["id"]
        return dict(photo_scope, job_id=proposal["batch"]["jobId"], body=body)

    def final(ctx):
        assert result(ctx, "get_job")["state"] == "done"
        assert result(ctx, "get_job")["modelId"] != starter
        return {"text": "사람이 확인한 박스를 사용해 검출 모델을 학습했습니다."}

    steps = [
        ("start_prelabel", dict(scope, body={"modelId": starter})),
        ("start_prelabel", dict(scope, body={"modelId": starter, "budget": 3, "photoIds": [target["id"]]})),
        ("get_prelabel_photo", photo_scope),
        ("review_prelabel", lambda ctx: review_action(ctx, "accept")),
        ("review_prelabel", lambda ctx: review_action(ctx, "confirm")),
        ("start_training", dict(scope, body={"advanced": {"epochs": 1}, "confirmations": ["pretrained_required"]})),
        ("final", final),
    ]
    rid, scripted = start_journey(session, "사전 박스를 만들고 사람이 채택한 뒤 검출 모델을 학습하십시오.", steps, project=project)
    approve(c, rid, "start_prelabel", modelId=starter)
    approve(c, rid, "start_prelabel", modelId=starter, budget=3, photoIds=[target["id"]])
    pending = wait(c, rid, "approval")
    assert not any(e.get("operationId", "").startswith("start_training_") for e in pending["events"])
    review_url = base + f"/photos/{target['id']}/prelabel"
    assert c.get(review_url).json()["photo"]["boxes"] == []
    card = pending["events"][-1]
    change = card["target"]["writeChange"]
    assert change["lines"][0] == "제안 1 · pit · 점수 95% · 채택"
    assert "사진은 확인 전" in change["lines"][-1]
    assert change["outline"]["points"] == [[1, 1], [51, 1], [51, 51], [1, 51]]
    assert {v["path"]: v["value"] for v in card["writeValues"]["rows"]}["body.action"] == "채택"
    approve(c, rid, "review_prelabel", photo_id=target["id"], action="accept")
    confirmation = wait(c, rid, "approval")["events"][-1]["target"]["writeChange"]
    assert "사진 확인 완료" in confirmation["lines"][0]
    assert "박스 1개" in confirmation["lines"][1]
    approve(c, rid, "review_prelabel", photo_id=target["id"], action="confirm")
    wait(c, rid, "approval")
    assert c.get(review_url).json()["photo"]["reviewed"]
    approve(c, rid, "start_training", project_id=project, advanced={"epochs": 1}, confirmations=["pretrained_required"])
    assert_calls(wait(c, rid, "done"), scripted, steps)
    assert c.get(base).json()["latestModelId"] != starter


def test_role_refusal_and_budget_leave_project_intact(session):
    from backend.assistant.provider import FakeProvider
    from backend.tests.test_team_server import login

    app, c = session
    assert c.put(BASE + "/settings", json={"steps": 1}).is_success
    project = c.post(API, json={"name": "권한·예산 확인"}).json()["id"]
    c.headers.update(login(c, "member"))
    base = f"{API}/{project}"
    app.state.assistant.provider = FakeProvider(lambda ctx: ("delete_project", {"project_id": project}))
    rid = c.post(BASE + "/runs", json={"project": project, "message": "이 프로젝트를 지워 주십시오."}).json()["id"]
    denied = wait(c, rid, "failed")
    assert denied["events"][-1]["status"] == 403 and "권한" in denied["events"][-1]["text"]
    assert not any(e["type"] == "approval" for e in denied["events"])
    assert [e["type"] for e in denied["events"] if e.get("operationId", "").startswith("delete_project_")] == ["call", "result"]
    steps = [
        ("list_projects", {}),
        ("patch_project", dict(project_id=project, body={"name": "한도 이후의 이름"})),
    ]
    rid, scripted = start_journey(session, "목록을 확인한 뒤 이름을 변경하십시오.", steps, project=project)
    exhausted = wait(c, rid, "budget")
    assert scripted.calls == ["list_projects"]
    assert not any(e["type"] == "approval" for e in exhausted["events"])
    assert c.get(base).json()["name"] == "권한·예산 확인"


@pytest.mark.parametrize("role,korean", [("inspector", "검사자"), ("viewer", "보기 전용")])
def test_project_role_disallows_retraining(session, role, korean):
    from backend.assistant.tool_help import AREAS
    from backend.tests.test_team_server import login

    app, c = session
    project = c.post(API, json={"name": "학습 권한"}).json()["id"]
    path = f"{API}/{project}"
    uid = next(user["id"] for user in app.state.accounts.users() if user["username"] == "member")
    c.put(path + "/access/assignment", json={"userId": uid, "role": role}).raise_for_status()
    c.headers.update(login(c, "member"))

    class RoleJourney:
        async def turn(self, ctx, tools, limit):
            assert ctx["access"]["role"] == role
            assert "operate" not in ctx["access"]["actions"]
            assert "label" not in ctx["access"]["actions"]
            offered = json.dumps(tools)
            assert all(f'"{tool}"' not in offered for tool in ("start_training", "patch_photo", "import_photos"))
            history = ctx["history"]
            if not history or history[-1].get("tool") != "select_tool_area":
                assert "training" in AREAS
                return ("select_tool_area", {"area": "training"}), 1
            return ("final", {"text": f"{korean} 역할에는 모델 학습 권한이 없습니다."}), 1

    app.state.assistant.provider = RoleJourney()
    response = c.post(BASE + "/runs", json={"project": project, "message": "현장 사진으로 모델을 다시 학습해 주십시오."})
    response.raise_for_status()
    view = wait(c, response.json()["id"], "done")
    assert view["events"][-1]["text"] == f"{korean} 역할에는 모델 학습 권한이 없습니다."
    assert not any(event["type"] == "approval" or event.get("operationId", "").startswith("start_training_")
                   for event in view["events"])
    assert c.get(path).json()["latestModelId"] is None


def test_review_queue_claim_uses_callers_identity(session):
    from httpx import Client
    from backend.tests.test_team_server import ORIGIN, login

    app, c = session
    project = c.post(API, json={"name": "검토 여정"}).json()["id"]
    path = f"{API}/{project}"
    uid = next(user["id"] for user in app.state.accounts.users() if user["username"] == "member")
    c.put(path + "/access/assignment", json={"userId": uid, "role": "labeller"}).raise_for_status()
    c.put(path + "/review/settings", json={"secondCheckPercent": 100}).raise_for_status()
    upload = c.post(path + "/imports", files={"files": ("unlabelled.png", png())})
    upload.raise_for_status()
    assert wait_job(c, project, upload.json()["id"])["state"] == "done"
    row, = c.get(path + "/review").json()["items"]
    item = row["id"]
    c.headers.update(login(c, "member"))

    def claim(ctx):
        queue = result(ctx, "review_queue")
        assert queue["counts"] == {"photo": 1}
        assert queue["items"][0]["item"] == item
        return {"project_id": project, "body": {"item": item, "action": "claim"}}

    steps = [
        ("review_queue", {"project_id": project}),
        ("review_action", claim),
        ("final", {"text": "검토할 사진을 맡았습니다."}),
    ]
    rid, scripted = start_journey(session, "내 검토 대기열의 사진 한 장을 맡아 주십시오.", steps, project=project)
    approve(c, rid, "review_action", item=item, action="claim")
    assert_calls(wait(c, rid, "done"), scripted, steps)
    assert c.get(path + "/review").json()["items"][0]["claimedBy"] == "member"
    with Client(transport=c._transport, base_url=ORIGIN) as peer:
        peer.headers.update(login(peer, "admin"))
        assert peer.get(path + "/review").json()["items"] == []
        assert peer.post(path + "/review/actions", json={"item": item, "action": "claim"}).status_code == 409
        c.patch(path + "/photos/" + row["photoId"],
               json={"label": "OK", "revision": row.get("revision", 0)}).raise_for_status()
        assert c.get(path + "/review").json()["items"] == []
        second, = peer.get(path + "/review").json()["items"]
        assert second["kind"] == "second" and second["firstReviewer"] == "member"


def test_access_approvals_name_affected_user(session):
    app, c = session
    project = c.post(API, json={"name": "접근 범위"}).json()["id"]
    path = f"{API}/{project}"
    uid = next(user["id"] for user in app.state.accounts.users() if user["username"] == "member")
    scope = {"project_id": project}
    steps = [
        ("project_access", scope),
        ("set_access", lambda ctx: dict(scope, body={
            "mode": "assigned", "losingAccess": result(ctx, "project_access")["losingAccess"],
        })),
        ("assign_role", dict(scope, body={"userId": uid, "role": "viewer"})),
        ("final", {"text": "지정한 사용자만 접근하도록 변경했습니다."}),
    ]
    rid, scripted = start_journey(session, "팀 공유를 끝내고 member에게 보기 권한을 주십시오.", steps, project=project)
    approve(c, rid, "set_access", losingUsers=["member"], losingAccess=[uid])
    approve(c, rid, "assign_role", username="member", previousRole=None, nextRole="viewer")
    view = wait(c, rid, "done")
    assert_calls(view, scripted, steps)
    assert c.get(path + "/access").json()["mode"] == "assigned"
    assert {"username": "member", "userId": uid, "role": "viewer", "usesDefault": False} in c.get(path + "/access").json()["users"]


@pytest.mark.parametrize("change", ["rotate", "queued", "disabled", "after_review"])
def test_assistant_webhook_confirmation_requires_the_same_signature_and_queue(session, monkeypatch, change):
    from backend.api.v2 import decision_records

    app, client = session
    monkeypatch.setattr(decision_records.webhook_transport, "destination", lambda _: None)
    pid = client.post(API, json={"name": "통보 설정 확인"}).json()["id"]
    path = f"{API}/{pid}/decision-webhook"
    old = {"url": "https://localhost/first"}
    key = client.put(path, json=old).json()["secret"]
    steps = [("configure", {"project_id": pid, "body": {"url": "https://localhost/second"}})]
    rid, scripted = start_journey(session, "통보 주소를 바꾸십시오.", steps, project=pid)
    event = wait(client, rid, "approval")["events"][-1]
    assert event["tool"] == "configure" and event["target"]["pendingCount"] == 0
    if change == "queued":
        client.post(path + "/test").raise_for_status()
    elif change == "after_review":
        # Change the queue after the second GET but before configure obtains its write lock.
        directory = next(Path(app.state.core.state.project_dir).glob(f"*-{pid}")) / "v2"

        def destination(_):
            with decision_records.connection(directory) as db:
                db.execute("insert into mes.outbox(body) values(?)", (json.dumps({"type": "test"}),))

        monkeypatch.setattr(decision_records.webhook_transport, "destination", destination)
    elif change == "disabled":
        client.put(path, json={"url": None}).raise_for_status()
    else:
        assert client.put(path, json=old).json()["secret"] != key
    respond(client, rid, "approval", event, approve=True)
    view = wait(client, rid, "failed")
    assert view["events"][-1]["status"] == 412
    assert view["events"][-1]["reason"] == "webhook_changed"
    assert "전송 대기" in view["events"][-1]["text"]
    assert key not in json.dumps(view) and scripted.calls == ["configure"]
    current = client.get(path).json()
    assert current["url"] == (None if change == "disabled" else old["url"])
    assert current["pendingCount"] == int(change in ("queued", "after_review"))


@pytest.mark.parametrize("url, reason", [
    ("https://localhost/quality", "webhook_missing"),
    (None, "webhook_disabled"),
    ("http://localhost/quality", "webhook_invalid"),
    ("https://private@localhost/quality", "webhook_invalid"),
    ("quality", "webhook_invalid"),
], ids=["first", "already-off", "insecure", "credentials", "malformed"])
def test_first_webhook_setup_never_requests_approval_or_issues_a_secret(session, url, reason):
    _, client = session
    pid = client.post(API, json={"name": "통보 초기 설정"}).json()["id"]
    steps = [("configure", {"project_id": pid, "body": {"url": url}})]
    rid, _ = start_journey(session, "통보 설정을 시작하십시오.", steps, project=pid)
    view = wait(client, rid, "failed")
    assert view["events"][-1]["reason"] == reason
    assert "private@" not in json.dumps(view)
    assert not any(event["type"] == "approval" for event in view["events"])
    assert not client.get(f"{API}/{pid}/decision-webhook").json()["enabled"]


def test_webhook_replacement_preserves_signing_key_outside_assistant(session, monkeypatch):
    from backend.api.v2 import decision_records

    app, c = session
    monkeypatch.setattr(decision_records.webhook_transport, "destination", lambda url: None)
    project = c.post(API, json={"name": "통보 대상"}).json()["id"]
    path = f"{API}/{project}/decision-webhook"
    old, new = "https://old.example/api", "https://new.example/api"
    secret = c.put(path, json={"url": old}).json()["secret"]
    steps = [
        ("configure", {"project_id": project, "body": {"url": new}}),
        ("final", {"text": "통보 주소를 변경했습니다."}),
    ]
    rid, scripted = start_journey(session, "통보 주소를 https://new.example/api로 변경하십시오.", steps, project=project)
    approve(c, rid, "configure", url=new, previousUrl=old, pendingCount=0, failedCount=0)
    view = wait(c, rid, "done")
    assert_calls(view, scripted, steps)
    assert secret not in json.dumps(view)
    assert c.get(path).json()["url"] == new
    project_root = next(folder for folder in Path(app.state.core.state.project_dir).iterdir()
                        if folder.name.endswith("-" + project))
    with decision_records.connection(project_root / "v2") as db:
        assert db.execute("select url,secret from mes.hook").fetchone() == (new, secret)


@pytest.mark.parametrize("name,role,params", [
    ("delete_photos", "team", {"body": {"ids": ["missing"]}}),
    ("download_model_package", "viewer", {"model_id": "missing"}),
    ("export_labels", "viewer", {"format": "coco"}),
])
def test_assistant_project_boundaries(session, name, role, params):
    from backend.assistant.provider import FakeProvider
    from backend.tests.test_team_server import login

    app, client = session
    project = client.post(API, json={"name": "Project permissions", "teamDefaultRole": "team"}).json()["id"]
    if role != "team":
        uid = next(user["id"] for user in app.state.accounts.users() if user["username"] == "member")
        client.put(f"{API}/{project}/access/assignment", json={"userId": uid, "role": role}).raise_for_status()
    client.headers.update(login(client, "member"))
    app.state.assistant.provider = FakeProvider(lambda ctx: (name, {"project_id": project, **params}))
    response = client.post(BASE + "/runs", json={"project": project, "message": "프로젝트 작업을 요청합니다."})
    response.raise_for_status()
    denied = wait(client, response.json()["id"], "failed")
    assert denied["events"][-1]["status"] == 403
    assert "권한" in denied["events"][-1]["text"]
    assert not any(event["type"] == "approval" for event in denied["events"])
