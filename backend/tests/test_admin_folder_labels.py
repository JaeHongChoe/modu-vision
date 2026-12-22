"""A displayed server-folder name must single out one registration."""

from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
from unicodedata import normalize

from fastapi import HTTPException, Request
import pytest

from backend.assistant import label_preview, operation_preview
from backend.tests.test_api_v2 import server


REGISTRY = "/api/v2/server/inspection-folders"


@pytest.fixture
def folders(server, tmp_path, tmp_path_factory, monkeypatch):
    from backend.tests.folder_admin import admin_client
    app, _ = server
    data = tmp_path_factory.mktemp("site")
    monkeypatch.setattr(app.state, "project_dir", str(data / "projects"))
    monkeypatch.setenv("MODU_INSPECTION_ROOTS", str(tmp_path))
    monkeypatch.delenv("MODU_INSPECTION_FOLDERS", raising=False)

    def make(n):
        src, dest = tmp_path / f"input-{n}", tmp_path / f"output-{n}"
        src.mkdir()
        dest.mkdir()
        return dict(input=str(src), output=str(dest))

    return app, admin_client(app), make


def test_hangul_forms_cannot_create_or_rename_to_the_same_label(folders):
    _, api, make = folders
    original = normalize("NFD", "입고 1")
    first = api.post(REGISTRY, json=dict(name=original, **make(1)))
    assert first.status_code == 201 and first.json()["name"] == original
    other = make(2)
    second = api.post(REGISTRY, json=dict(name="입고 2", **other)).json()
    before = api.get(REGISTRY).json()
    for label in ("입고 1", "입고\u00a01", original):
        for reply in (api.post(REGISTRY, json=dict(name=label, **other)),
                      api.patch(REGISTRY + "/" + second["id"], json=dict(name=label))):
            assert reply.status_code == 409
            assert reply.json()["code"] == "folder_name_taken"
            assert other["input"] not in reply.text
    assert api.get(REGISTRY).json() == before


def test_generated_and_custom_copy_labels_are_checked_together(folders):
    _, api, make = folders
    first = api.post(REGISTRY, json=dict(name="소재", **make(1))).json()
    other = make(2)
    second = api.post(REGISTRY, json=dict(name="출하", outputName="확정 · 판정별 복사 폴더", **other)).json()
    before = api.get(REGISTRY).json()
    for reply in (
        api.post(REGISTRY, json=dict(name="품질", outputName=normalize("NFD", "소재 · 판정별 복사 폴더"), **other)),
        api.post(REGISTRY, json=dict(name="확정", **other)),
        api.post(REGISTRY, json=dict(name="품질", outputName=second["outputName"], **other)),
        api.patch(REGISTRY + "/" + first["id"], json=dict(name="확정")),
        api.patch(REGISTRY + "/" + first["id"], json=dict(name="소재", outputName=second["outputName"])),
        api.patch(REGISTRY + "/" + second["id"], json=dict(name="출하", outputName="소재 · 판정별 복사 폴더")),
    ):
        assert reply.status_code == 409
        assert reply.json()["code"] == "folder_output_name_taken"
        assert other["output"] not in reply.text
    assert api.get(REGISTRY).json() == before
    # An input without a destination has no copy label. Clearing a custom label restores the default.
    third = api.post(REGISTRY, json=dict(name="확정", input=other["input"]))
    assert third.status_code == 201
    patched = api.patch(REGISTRY + "/" + second["id"], json=dict(name="출하", outputName=None))
    assert patched.status_code == 200 and patched.json()["outputName"] is None


def test_names_cannot_disappear_or_change_value_in_a_browser_picker(folders):
    _, api, make = folders
    current = api.post(REGISTRY, json=dict(name="시편", **make(1))).json()
    other = make(2)
    before = api.get(REGISTRY).json()
    for value in ("입고  1", "\u200b", "생\u200b산", "준비\ufeff 1", "\u3164", "\u0301", "측정\u202e1"):
        for labels in (dict(name=value), dict(name="보관", outputName=value)):
            for response in (api.post(REGISTRY, json=dict(**labels, **other)),
                             api.patch(REGISTRY + "/" + current["id"], json=labels)):
                assert response.status_code == 422
                assert response.json()["code"] == "invalid_folder_name"
    assert api.get(REGISTRY).json() == before


def test_variation_selectors_cannot_distinguish_two_folders(folders):
    _, api, make = folders
    original = "판재\ufe0f 1"
    first = api.post(REGISTRY, json=dict(name=original, outputName="품질\ufe0e", **make(1)))
    assert first.status_code == 201 and first.json()["name"] == original
    other = make(2)
    second = api.post(REGISTRY, json=dict(name="판재 2", **other)).json()
    for mark in ("", "\ufe01", "\U000e0100", "\U000e01ef", "\u180b", "\u180f"):
        for change, code in ((dict(name=f"판재{mark} 1"), "folder_name_taken"),
                             (dict(name="입고", outputName=f"품질{mark}"), "folder_output_name_taken")):
            for reply in (api.post(REGISTRY, json=dict(**change, **other)),
                          api.patch(REGISTRY + "/" + second["id"], json=change)):
                assert reply.status_code == 409 and reply.json()["code"] == code
    for label in ("판재\ufe0f 2", "판재\U000e0100 2"):
        duplicate = api.post(REGISTRY, json=dict(name=label, **other))
        assert duplicate.status_code == 409 and duplicate.json()["code"] == "folder_name_taken"
    assert len(api.get(REGISTRY).json()["items"]) == 2


def test_normalized_label_check_is_atomic(folders):
    _, api, make = folders
    bodies = [dict(name=normalize(form, "입력"), **make(i)) for i, form in enumerate(("NFC", "NFD"))]
    with ThreadPoolExecutor(2) as pool:
        replies = list(pool.map(lambda body: api.post(REGISTRY, json=body), bodies))
    assert sorted(r.status_code for r in replies) == [201, 409]
    assert len(api.get(REGISTRY).json()["items"]) == 1


@pytest.fixture
def migrated(folders, tmp_path, monkeypatch):
    app, api, make = folders
    values = ("장비 1", normalize("NFD", "장비 1"), "장비  1", "별도 설비", "준비  2", "\u200b")
    paths = {label: make(i) for i, label in enumerate(values)}
    config = tmp_path / "registry.json"
    config.write_text(json.dumps({kind: {n: p[kind] for n, p in paths.items()}
                                  for kind in ("input", "output")}), encoding="utf-8")
    monkeypatch.setenv("MODU_INSPECTION_FOLDERS", str(config))
    return app, api, paths


def test_repair_legacy_labels_without_changing_paths_or_overwriting_other_problems(migrated):
    _, api, paths = migrated
    Path(paths["장비 1"]["output"]).rmdir()
    page = api.get(REGISTRY, params={"limit": 1}).json()
    assert "name" in page["items"][0]["issues"]
    rows = {r["name"]: r for r in api.get(REGISTRY).json()["items"]}
    assert rows.keys() == paths.keys()
    assert "output" in rows["장비 1"]["issues"]
    assert not rows["별도 설비"]["issues"]
    for n, (name, row) in enumerate(rows.items()):
        if name == "별도 설비":
            continue
        assert "name" in row["issues"]
        if name == "장비 1":
            continue
        response = api.patch(REGISTRY + "/" + row["id"], headers={"X-Modu-Folder-Revision": row["revision"]},
                             json=dict(name=f"수리 {n}"))
        assert response.status_code == 200
        assert paths[name].items() <= response.json().items()
    final = api.get(REGISTRY).json()
    assert page["orderRevision"] != final["orderRevision"]
    remaining = [(r["name"], set(r["issues"])) for r in final["items"] if r["issues"]]
    assert remaining == [("장비 1", {"output"})]


def test_assistant_refuses_ambiguous_folders_and_allows_the_repaired_target(migrated):
    app, api, paths = migrated
    Path(app.state.project_dir).mkdir(exist_ok=True)
    project = api.post("/api/v2/projects", json={"name": "등록 위치 확인"}).json()["id"]
    request = Request({"type": "http", "app": app})
    for label in paths.keys() - {"별도 설비"}:
        for tool, options in (("inspect_folder", dict(folder=label)), ("copy_inspection", dict(folder=label)),
                              ("start_watch", dict(folder="별도 설비", copyTo=label))):
            with pytest.raises(HTTPException) as stopped:
                operation_preview._directories(request, tool, options)
            assert stopped.value.status_code == 422 and stopped.value.detail == operation_preview.AMBIGUOUS_FOLDER
        with pytest.raises(HTTPException) as stopped:
            label_preview.check_label_folder(app, None, project, label)
        assert stopped.value.status_code == 409 and stopped.value.detail == operation_preview.AMBIGUOUS_FOLDER
    assert label_preview.check_label_folder(app, None, project, "별도 설비")
    rows = api.get(REGISTRY).json()["items"]
    for n, row in enumerate(rows):
        if normalize("NFC", " ".join(row["name"].split())) == "장비 1" and row["name"] != "장비 1":
            assert api.patch(REGISTRY + "/" + row["id"], json=dict(name=f"새 설비 {n}")).status_code == 200
    assert label_preview.check_label_folder(app, None, project, "장비 1")
    info = operation_preview._directories(request, "start_watch", dict(folder="별도 설비", copyTo="장비 1"))
    assert len(info["inputRevision"]) == len(info["outputRevision"]) == 64
    assert all(p not in str(info) for pair in paths.values() for p in pair.values())


def test_a_copy_name_collision_only_blocks_the_destinations(folders):
    from backend.api.v2.inspection_folders import registry

    app, api, make = folders
    first = api.post(REGISTRY, json=dict(name="입력 1", **make(1))).json()
    second = api.post(REGISTRY, json=dict(name="입력 2", **make(2))).json()
    request = Request({"type": "http", "app": app})
    # A previous release let the custom label match another destination's default.
    with registry(request) as db:
        db.execute("update folders set outputName=? where id=?",
                   ("입력 1 · 판정별 복사 폴더", second["id"]))
    for row in api.get(REGISTRY).json()["items"]:
        assert set(row["issues"]) == {"outputName"}
        details = operation_preview._directories(request, "inspect_folder", dict(folder=row["name"]))
        assert len(details["inputRevision"]) == 64
        with pytest.raises(HTTPException) as stopped:
            operation_preview._directories(request, "copy_inspection", dict(folder=row["name"]))
        assert stopped.value.status_code == 422 and stopped.value.detail == operation_preview.AMBIGUOUS_FOLDER
    renamed = api.patch(REGISTRY + "/" + second["id"], json=dict(name="입력 2", outputName="분류 사본"))
    assert renamed.status_code == 200
    assert all(not item["issues"] for item in api.get(REGISTRY).json()["items"])
    result = operation_preview._directories(request, "start_watch",
                                            dict(folder=first["name"], copyTo=second["name"]))
    assert result["outputName"] == "분류 사본"
