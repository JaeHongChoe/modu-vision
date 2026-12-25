"""Findings of the tour of 2026-12-25: a model that stopped judging is not shown as operating, and an inspection that
was stopped names the photos it did not judge."""
import json
import threading

import pytest

from backend.api.v2 import inspection, model_binding
from backend.tests.test_api_v2 import installed_optional_task_engines, server  # noqa: F401
from backend.tests.test_crosscheck_paths import shade, until, watching  # noqa: F401
from backend.tests.test_crosscheck_verdict import model_pass, stand_in
from backend.tests.test_model_binding_2026_12_22 import operating, trained  # noqa: F401


def test_a_model_whose_files_changed_is_not_shown_as_operating(server, operating):  # noqa: F811
    _, api = server
    project, model_id, root = operating
    base = "/api/v2/projects/" + project["id"]

    def shown():
        row, = (item for item in api.get("/api/v2/home").json()["items"] if item["projectId"] == project["id"])
        return api.get(base).json()["modelFilesChangedAt"], row

    model_binding.load(project, model_id)
    since, before = shown()
    assert since is None
    (root / "model_meta.json").write_text(
        json.dumps(json.loads((root / "model_meta.json").read_text(encoding="utf-8")), indent=9), encoding="utf-8")
    with pytest.raises(model_binding.Changed):
        model_binding.load(project, model_id)
    since, row = shown()
    assert since == api.get(base + "/operations-status").json()["modelFilesChangedAt"] and since
    assert (row["automaticPassHeld"], row["passAuthority"], row["passReason"]) == (True, None, None)
    accepted = api.put(f"{base}/models/{model_id}/active", json=dict(reason="파일을 확인했습니다."))
    assert accepted.status_code == 200, accepted.text
    since, row = shown()
    assert since is None and row["automaticPassHeld"] == before["automaticPassHeld"]


def test_a_stopped_model_holds_the_passes_on_the_first_page(server, operating, monkeypatch):  # noqa: F811
    """Its evaluation opened the automatic pass. No photo passes while the model judges none."""
    _, api = server
    project, model_id, root = operating
    monkeypatch.setattr(inspection, "run_policy", lambda *_: dict(
        automaticPassSuspended=False, automaticRejectHeld=False, normalLabel="OK", verified=True,
        passCriterion=dict(reason="verified", minimumDefects=30, rule="stored_evaluation"),
        fieldConfig=dict(key="none", target=.05)))

    def said():
        row, = (item for item in api.get("/api/v2/home").json()["items"] if item["projectId"] == project["id"])
        return row["automaticPassHeld"], row["passAuthority"], row["passReason"]

    model_binding.load(project, model_id)
    assert said() == (False, "verified", "verified")
    (root / "model_meta.json").write_text(
        json.dumps(json.loads((root / "model_meta.json").read_text(encoding="utf-8")), indent=9), encoding="utf-8")
    with pytest.raises(model_binding.Changed):
        model_binding.load(project, model_id)
    assert said() == (True, None, None)


def test_a_stopped_inspection_names_the_photos_it_did_not_judge(watching, monkeypatch):  # noqa: F811
    api, base, *_ = watching
    second, go = threading.Event(), threading.Event()
    judged = []

    def model(*args, **more):
        judged.append(1)
        if len(judged) == 2:
            second.set()
            assert go.wait(20)
        return model_pass(*args, **more)

    stand_in(monkeypatch, model)
    names = [f"part-{number:03}.png" for number in range(130)]
    sent = api.post(base + "/models/model/inspections/upload", files=[
        ("files", (name, shade(number + 1), "image/png")) for number, name in enumerate(names)])
    assert sent.status_code == 202, sent.text
    run = base + "/inspections/" + sent.json()["id"]
    assert second.wait(20)
    api.post(run + "/cancel").raise_for_status()
    go.set()
    until(lambda: api.get(run).json()["state"] not in ("running", "stopping", "accepted"))
    ended = api.get(run).json()
    left = names[ended["processed"]:]
    assert ended["total"] == 130 and len(left) > 100
    first = api.get(run + "/unjudged").json()
    assert [photo["name"] for photo in first["items"]] == left[:100] and first["total"] == len(left)
    rest = api.get(f"{run}/unjudged?after={first['nextCursor']}").json()
    assert [photo["name"] for photo in rest["items"]] == left[100:]
    assert rest["nextCursor"] is None and rest["total"] is None
    assert {row["name"] for row in api.get(run + "/photos").json()["items"]}.isdisjoint(left)


def test_an_inspection_that_judged_everything_names_none(watching):  # noqa: F811
    api, base, *_ = watching
    sent = api.post(base + "/models/model/inspections/upload", files=[("files", ("a.png", shade(9), "image/png"))])
    run = base + "/inspections/" + sent.json()["id"]
    until(lambda: api.get(run).json()["processed"] == 1)
    assert api.get(run + "/unjudged").json() == dict(items=[], nextCursor=None, total=0)
