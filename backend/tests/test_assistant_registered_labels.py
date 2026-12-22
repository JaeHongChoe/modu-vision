"""The import screen and assistant must use the same source and the same access checks."""

import json
from pathlib import Path
import shutil

from fastapi import Request
import pytest

from backend.api.v2 import inspection_folders
from backend.assistant.provider import FakeProvider
from backend.tests.test_api_v2 import png
from backend.tests.test_assistant_product_journeys import API, respond, result, start_journey
from backend.tests.test_team_assistant import BASE, session, wait  # noqa: F401
from backend.tests.test_team_server import login

pytest_plugins = ["backend.tests.test_team_server"]
REGISTRY = "/api/v2/server/inspection-folders"
TOOL = "import_labels_folder"
OPTIONS = dict(folder="원판 입력", format="folders", reviewed=False)
PROMPT = "원판 입력 폴더의 이름표를 미리 보고 확인하지 않은 상태로 가져오십시오."


def setup_source(session, tmp_path_factory, monkeypatch, case):
    tmp_path = tmp_path_factory.mktemp("share")
    app, admin = session
    monkeypatch.setenv("MODU_INSPECTION_ROOTS", str(tmp_path))
    monkeypatch.delenv("MODU_INSPECTION_FOLDERS", raising=False)
    project = admin.post(API, json={"name": "분류", "teamDefaultRole": "viewer"}).json()["id"]
    source = tmp_path / "input"
    if case == "other-project":
        other = admin.post(API, json={"name": "별도 자료"}).json()["id"]
        source = next(Path(app.state.core.state.project_dir).glob("*-" + other)) / "input"
    (source / "흠집").mkdir(parents=True)
    (source / "흠집" / "원본.png").write_bytes(png())
    if case == "other-project":
        assert admin.post(REGISTRY, json=dict(name=OPTIONS["folder"], input=str(source))).status_code == 422
        # A registration predating the allow-list must also be refused on read.
        with inspection_folders.registry(Request({"type": "http", "app": app.state.core})) as db:
            db.execute("insert into folders(id, name, input, legacy) values('old', ?, ?, 1)",
                       (OPTIONS["folder"], str(source)))
    elif case != "unregistered":
        row = admin.post(REGISTRY, json=dict(name=OPTIONS["folder"], input=str(source)))
        row.raise_for_status()
        if case == "removed":
            admin.delete(REGISTRY + "/" + row.json()["id"]).raise_for_status()
    if case == "outside":
        monkeypatch.setenv("MODU_INSPECTION_ROOTS", str(tmp_path / "inbox"))
    if case == "symlink":
        root = tmp_path / "inbox"
        root.mkdir()
        linked = root / "input"
        admin.delete(REGISTRY + "/" + row.json()["id"]).raise_for_status()
        linked.mkdir()
        admin.post(REGISTRY, json=dict(name=OPTIONS["folder"], input=str(linked))).raise_for_status()
        linked.rmdir()
        linked.symlink_to(source, target_is_directory=True)
        monkeypatch.setenv("MODU_INSPECTION_ROOTS", str(root))
    if case == "replaced":
        moved = source.rename(tmp_path / "old")
        shutil.copytree(moved, source)
    if case == "ambiguous":
        with inspection_folders.registry(Request({"type": "http", "app": app.state.core})) as db:
            db.execute("insert into folders(id, name, input, legacy) values('second', ?, ?, 1)",
                       ("원판  입력", str(source)))
    return project, source


@pytest.mark.parametrize("case", [
    "registered", "unregistered", "outside", "symlink", "removed", "replaced", "ambiguous", "other-project", "wrong-role",
])
def test_import_and_assistant_agree_on_the_source(session, tmp_path_factory, monkeypatch, case):  # noqa: F811
    app, client = session
    project, source = setup_source(session, tmp_path_factory, monkeypatch, case)
    base = f"{API}/{project}"
    if case == "wrong-role":
        client.headers.update(login(client, "member"))
    if case in ("replaced", "other-project"):
        item = client.get(REGISTRY).json()["items"][0]
        assert ("이름표" if case == "replaced" else "허용한 경로") in item["issues"]["input"]
        assert "identity" not in item
    direct = client.post(base + "/label-imports/folder", json=OPTIONS)
    app.state.assistant.provider = FakeProvider(lambda _: (TOOL, dict(project_id=project, body=OPTIONS)))
    response = client.post(BASE + "/runs", json=dict(project=project, message=PROMPT))
    response.raise_for_status()
    rid = response.json()["id"]
    view = wait(client, rid, "approval", "failed")
    accepted = view["state"] == "approval"
    if accepted:
        respond(client, rid, "approval", view["events"][-1], approve=False)
        wait(client, rid, "failed")
    assert (direct.is_success, accepted) == (case == "registered",) * 2
    assert str(source) not in json.dumps(view, ensure_ascii=False)
    if accepted:
        assert direct.json()["preview"]["photos"] == 1
        assert view["events"][-1]["target"]["applying"] is False
    elif case == "wrong-role":
        assert direct.status_code == view["events"][-1]["status"] == 403
    elif case == "ambiguous":
        assert direct.json()["code"] == "folder_ambiguous"
        assert view["events"][-1]["reason"] == "assistant_folder_ambiguous"
    else:
        assert view["events"][-1]["reason"] == "label_folder_unavailable"
    assert not client.get(base + "/photos").json()["items"]


def preview_then_apply(session, project):
    def apply(ctx):
        token = result(ctx, TOOL)["preview"]["previewToken"]
        return dict(project_id=project, body=dict(OPTIONS, previewToken=token))

    rid, _ = start_journey(session, PROMPT, [
        (TOOL, dict(project_id=project, body=OPTIONS)), (TOOL, apply),
        ("final", {"text": "확인하십시오."}),
    ], project=project)
    return rid


@pytest.mark.parametrize("change", ["none", "preview-dispatch", "between-cards", "apply-dispatch", "apply-ambiguous"])
def test_each_approval_and_open_pin_the_registration(session, tmp_path_factory, monkeypatch, change):  # noqa: F811
    app, client = session
    project, source = setup_source(session, tmp_path_factory, monkeypatch, "registered")
    runtime = app.state.assistant
    invoke = runtime.invoke
    attempted = []
    request = Request({"type": "http", "app": app.state.core})

    def replace():
        with inspection_folders.registry(request) as db:
            if change == "apply-ambiguous":
                db.execute("insert into folders(id, name, input, legacy) values('second', ?, ?, 1)",
                           ("원판  입력", str(source)))
            else:
                # Same name, same path, same opened directory, new registration.
                db.execute("update folders set id='second' where name=?", (OPTIONS["folder"],))

    async def race(run, name, args):
        if name != TOOL:
            return await invoke(run, name, args)
        applying = bool(args["body"].get("previewToken"))
        attempted.append(applying)
        if (applying and change in ("apply-dispatch", "apply-ambiguous")
                or not applying and change == "preview-dispatch"):
            replace()
        response = await invoke(run, name, args)
        if not applying and change == "between-cards":
            replace()
        return response

    monkeypatch.setattr(runtime, "invoke", race)
    rid = preview_then_apply(session, project)
    for applying in (False, True):
        view = wait(client, rid, "approval", "failed")
        if view["state"] == "failed":
            assert applying and change in ("preview-dispatch", "between-cards")
            break
        card = view["events"][-1]
        assert card["target"]["applying"] is applying
        assert str(source) not in json.dumps(card, ensure_ascii=False)
        assert not client.get(f"{API}/{project}/photos").json()["items"]
        respond(client, rid, "approval", card, approve=True)
    end = wait(client, rid, "done", "failed")
    assert attempted == ([False] if change in ("preview-dispatch", "between-cards") else [False, True])
    photos = client.get(f"{API}/{project}/photos").json()["items"]
    if change == "none":
        assert end["state"] == "done" and len(photos) == 1
        assert photos[0]["pendingLabel"] == "흠집" and photos[0]["reviewed"] is False
        assert photos[0].get("label") is None
    else:
        reason = "assistant_folder_ambiguous" if change == "apply-ambiguous" else "label_folder_unavailable"
        assert end["state"] == "failed" and end["events"][-1]["reason"] == reason
        assert not photos


def test_direct_preview_cannot_be_applied_to_a_registration_with_identical_files(session, tmp_path_factory, monkeypatch):  # noqa: F811
    _, client = session
    project, source = setup_source(session, tmp_path_factory, monkeypatch, "registered")
    url = f"{API}/{project}/label-imports/folder"
    token = client.post(url, json=OPTIONS).json()["preview"]["previewToken"]
    row = client.get(REGISTRY).json()["items"][0]
    client.delete(REGISTRY + "/" + row["id"]).raise_for_status()
    client.post(REGISTRY, json=dict(name=row["name"], input=str(source))).raise_for_status()
    changed = client.post(url, json=dict(OPTIONS, previewToken=token))
    assert changed.status_code == 409 and changed.json()["code"] == "preview_changed"
    assert not client.get(f"{API}/{project}/photos").json()["items"]


def test_migrated_source_is_bound_before_first_import_and_never_falls_back(session, tmp_path_factory, monkeypatch):  # noqa: F811
    _, client = session
    project, source = setup_source(session, tmp_path_factory, monkeypatch, "unregistered")
    tmp_path = source.parent
    config = tmp_path / "folders.json"
    config.write_text(json.dumps({"input": {OPTIONS["folder"]: str(source)}}), encoding="utf-8")
    monkeypatch.setenv("MODU_INSPECTION_FOLDERS", str(config))
    item = client.get(REGISTRY).json()["items"][0]
    assert not item["issues"]
    config.unlink()
    moved = source.rename(tmp_path / "renamed")
    shutil.copytree(moved, source)
    url = f"{API}/{project}/label-imports/folder"
    assert client.post(url, json=OPTIONS).json()["code"] == "folder_changed"
    assert "다시 등록" in client.get(REGISTRY).json()["items"][0]["issues"]["input"]
    client.delete(REGISTRY + "/" + item["id"]).raise_for_status()
    client.post(REGISTRY, json=dict(name=item["name"], input=str(source))).raise_for_status()
    assert not client.get(REGISTRY).json()["items"][0]["issues"]
    assert client.post(url, json=OPTIONS).json()["preview"]["photos"] == 1
    rid = preview_then_apply(session, project)
    card = wait(client, rid, "approval")["events"][-1]
    respond(client, rid, "approval", card, approve=False)
    assert not client.get(f"{API}/{project}/photos").json()["items"]
