"""One-shot folder inspection must never report success for a partially read folder."""
import os
from pathlib import Path

import pytest

from backend.api.v2 import inspection
from backend.tests.folder_admin import admin_client
from backend.tests.test_api_v2 import create, png, server
from backend.tests.test_inspection_runs import terminal


def register_source(api, tmp_path, monkeypatch, name):
    source = tmp_path / "batch"
    source.mkdir()
    monkeypatch.setenv("MODU_INSPECTION_ROOTS", str(tmp_path))
    monkeypatch.setattr(inspection.routes, "_model", lambda *args, **kwargs: None)
    monkeypatch.setattr(inspection.routes, "_predict", lambda *args, **kwargs: dict(
        prediction="종류", confidence=1.0, verdict=None))
    admin_client(api.app).post("/api/v2/server/inspection-folders", json={"name": name, "input": str(source)}).raise_for_status()
    return source


def inspect(api, base, name):
    submission = api.post(base + "/models/test/inspections/folder", json={"folder": name})
    submission.raise_for_status()
    run = base + "/inspections/" + submission.json()["id"]
    return run, terminal(api, run)


@pytest.mark.parametrize("case,note", [
    ("count", "5,000장"),
    ("bytes", "4 GiB"),
    ("empty", "검사할 사진이 없습니다"),
    ("unreadable", "읽기 권한"),
    ("subdirectory", "읽기 권한"),
    ("replaced", "저장"),
])
def test_failed_intake_explains_the_problem_and_removes_uncommitted_copies(
        server, tmp_path, monkeypatch, case, note):
    app, api = server
    base = "/api/v2/projects/" + create(api)
    source = register_source(api, tmp_path, monkeypatch, case)
    photo = png()
    if case != "empty":
        (source / "first.png").write_bytes(photo)
        (source / "second.png").write_bytes(png(120))
    if case == "count":
        monkeypatch.setattr(inspection, "MAX_INSPECTION_FILES", 1)
    if case == "bytes":
        monkeypatch.setattr(inspection, "MAX_INSPECTION_BYTES", len(photo) + 1)
    if case in ("unreadable", "subdirectory"):
        # Exercise the error even when the suite runs with elevated privileges.
        blocked = "second.png"
        if case == "subdirectory":
            (source / "sub").mkdir()
            (source / blocked).rename(source / "sub" / blocked)
            blocked = "sub"
        open_file = os.open

        def partial(name, flags, *args, **kwargs):
            if name == blocked and kwargs.get("dir_fd") is not None:
                raise PermissionError("private-path")
            return open_file(name, flags, *args, **kwargs)

        monkeypatch.setattr(os, "open", partial)
    if case == "replaced":
        original = inspection.folder_sources

        def changing(fd):
            for name, stream in original(fd):
                yield name, stream
                if name == "first.png":
                    (source / name).write_bytes(png(170))

        monkeypatch.setattr(inspection, "folder_sources", changing)

    run, result = inspect(api, base, case)
    assert result["state"] == "failed"
    assert result["total"] == result["processed"] == result["reviewCount"] == 0
    assert note in result["stopReason"]
    assert "private-path" not in result["stopReason"] and str(tmp_path) not in result["stopReason"]
    assert api.get(run).json()["stopReason"] == result["stopReason"]
    assert api.get(base + "/inspections").json()["items"][0]["stopReason"] == result["stopReason"]
    assert not api.get(base + "/decisions").json()["items"]
    root, = Path(app.state.project_dir).glob("*/v2/inspections/" + result["id"])
    assert not [file for file in root.iterdir() if file.name.isdecimal()]
    assert not list(root.glob(".receiving-*"))
    assert len(list(source.rglob("*.png"))) == (0 if case == "empty" else 2)


def test_zero_byte_photo_is_a_reject_only_review_even_without_other_files(server, tmp_path, monkeypatch):
    _, api = server
    base = "/api/v2/projects/" + create(api)
    source = register_source(api, tmp_path, monkeypatch, "zero")
    (source / "blank.jpg").touch()
    run, result = inspect(api, base, "zero")
    assert result["state"] == "completed"
    assert result["total"] == result["processed"] == result["reviewCount"] == 1
    item, = api.get(run + "/photos").json()["items"]
    assert item["reason"] == "unreadable" and item["verdict"] == "REVIEW"
    body = {"revision": item["decisionRevision"], "policyRevision": result["policyRevision"]}
    url = run + "/photos/1/decision"
    assert api.post(url, json={**body, "decision": "OK"}).status_code == 422
    assert api.post(url, json={**body, "decision": "NG", "closureReason": "원본에 내용이 없습니다."}).is_success
    assert api.get(run).json()["counts"] == {"NG": 1}
