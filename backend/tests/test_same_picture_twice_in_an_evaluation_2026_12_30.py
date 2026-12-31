"""A test photo can stand in for a deleted miss as well as for itself."""
from pathlib import Path

import pytest

from backend.api.v2 import evaluation_jobs, missed_evidence, model_manifests, routes, store
from backend.api.v2.errors import ApiV2Error
from backend.engine import model_files
from backend.tests.evaluation_record import measured_files
from backend.tests.model_fixture import write_model
from backend.tests.test_api_v2 import create, photos, png, save_good_label, server, wait  # noqa: F401
from backend.tests.test_crosscheck_verdict import project_of


MODEL = "job_two_photos"


def _apart(typed, raw, at="report"):
    """Where a typed answer says something else than the report of the finished job, which has more fields and no empty ones."""
    if isinstance(typed, dict) and isinstance(raw, dict):
        return [found for key, part in typed.items() if part is not None for found in _apart(part, raw.get(key), f"{at}.{key}")]
    if isinstance(typed, list) and isinstance(raw, list) and len(typed) == len(raw):
        return [found for n, parts in enumerate(zip(typed, raw)) for found in _apart(*parts, f"{at}[{n}]")]
    return [] if typed == raw else [(at, typed, raw)]


def trained(project, label, other_split):
    """A finished classifier with a saved good prediction on every test ID."""
    root = Path(project["models_dir"]) / MODEL
    write_model(root)
    with store.transaction(project) as state:
        rows = []
        for pid, photo in state["photos"].items():
            photo["split"] = other_split if photo["name"] == "copy.png" else "test"
            if photo["split"] == "test":
                rows.append(dict(photoId=pid, name=photo["name"], truth=label, prediction="OK", confidence=.99))
        n = len(rows)
        bad = n if label == "NG" else 0
        result = dict(split="test", total=n, correct=n - bad, usedForSelection=False, readUpright=True,
                      evaluatedAt="2026-12-30T00:00:00+00:00", modelFiles=model_files.fingerprint(root),
                      confusion=dict(labels=["NG", "OK"], cells=[[0, bad], [0, n - bad]]),
                      mistakes=rows[:bad], predictionRows=rows)
        store.add_job(state, MODEL, "training", last_state="done", evaluation=result, **measured_files(root),
                      splitCounts=dict(train=0, val=2 - n, test=n), manifestDigest=model_manifests.freeze(project, state, {}))


@pytest.mark.parametrize("case", ["deleted", "stay", "val", "returned", "single-return", "good", "poll"])
def test_later_evaluation_keeps_the_test_ids(server, monkeypatch, case):
    app, api = server
    pid = create(api, "같은 시험 사진 " + case)
    base = f"/api/v2/projects/{pid}"
    model = base + "/models/" + MODEL
    project = project_of(app, pid)
    for name in ("NG", "OK"):
        api.post(base + "/labels", json=dict(name=name)).raise_for_status()
    save_good_label(api, base, "OK").raise_for_status()
    label = "OK" if case == "good" else "NG"

    def add(name):
        reply = api.post(base + "/imports", files={"files": (name, png())}, data={"label": label})
        assert wait(api, pid, reply.raise_for_status().json()["id"])["state"] == "done"
        return next(p["id"] for p in photos(api, pid)["items"] if p["name"] == name)

    first, copy = add("first.png"), add("copy.png")
    trained(project, label, "val" if case in ("val", "single-return") else "test")
    monkeypatch.setattr(routes, "_training_view", lambda *a: dict(state="done", kind="training", stage="done"))
    old = api.get(model + "/results").raise_for_status().json()
    live = store.read_state(project)
    assert bool(missed_evidence.load(project, live).of(first, live["photos"][first])) == (label == "NG")
    if case != "stay":
        api.delete(base + "/photos/" + first).raise_for_status()
    if case in ("returned", "single-return"):
        api.delete(base + "/photos/" + copy).raise_for_status()
        add("returned.png")

    if case == "poll":
        monkeypatch.setattr(evaluation_jobs, "WAIT_SECONDS", 0)
    reply = api.post(model + "/evaluations")
    if case == "poll":
        assert reply.status_code == 202, reply.text
        job = wait(api, pid, reply.json()["id"])
        assert job["state"] == "done", job
        report = job["result"]
    else:
        assert reply.status_code == 201, reply.text
        report = reply.json()
    history, = api.get(model + "/evaluations").raise_for_status().json()
    # The answer of its creation and every later reading tell one evaluation with one set of numbers (R820).
    if case == "poll":
        assert _apart(history, report) == []
    else:
        assert history == report
    told = report["metrics"]
    assert None not in (told["modelReview"], told["heldPasses"]) and told["modelReview"] + told["heldPasses"] == told["review"]
    assert told["heldPasses"] == sum(call["modelVerdict"] == "OK" for call in told["photos"]) > 0
    page = api.get(model + "/results").raise_for_status().json()
    for key in ("evaluatedAt", "total", "correct", "confusion", "manifestDigest"):
        assert page[key] == old[key]
    if case == "good":
        assert report["exclusions"] == {first: "removed"}
        assert report["evaluated"] == 1 and report["recordedMisses"]["total"] == 0
        assert report["metrics"]["missed"] is None
        return

    expected = {first} if case in ("val", "single-return") else {first, copy}
    assert report["evaluated"] == report["originalTotal"] == len(expected)
    assert report["coverage"] == 1 and not report["partial"] and not report["exclusions"]
    assert report["recordedMisses"]["total"] == report["metrics"]["missed"] == len(expected)
    missed = api.get(f"{model}/evaluations/{report['id']}/missed").raise_for_status().json()
    assert {row["id"] for row in missed["items"]} == expected
    assert page["evaluationFacts"]["missed"] == len(expected)
    assert page["evaluationFacts"]["units"] == (0 if len(expected) == 1 else 1)
    assert not page.get("evaluationRequired")
    if case == "deleted":
        refused = api.put(model + "/active", json={})
        assert refused.status_code == 422 and refused.json()["code"] == "reason_required"
        done = api.put(model + "/active", json=dict(reason="놓친 불량을 확인했습니다."))
        assert done.raise_for_status().json()["activeModelId"] == MODEL


def test_different_originals_cannot_share_a_destination(tmp_path):
    project = dict(project_dir=str(tmp_path), task="classification")
    store.init_project(project)
    rows = {}
    for i in (1, 2):
        data = png(dot=i)
        digest = model_manifests.digest_bytes(data)
        original = model_manifests.object_path(project, digest)
        original.parent.mkdir(parents=True, exist_ok=True)
        original.write_bytes(data)
        rows[str(i)] = dict(label="NG", split="test", file="copy.png", sha256=digest)
    with pytest.raises(ApiV2Error) as error:
        model_manifests.freeze(project, dict(photos=rows), dict(evaluationOf="a" * 64))
    assert (error.value.status, error.value.code) == (409, "photo_integrity")
    assert not list((store.v2_dir(project) / "manifests").iterdir())
