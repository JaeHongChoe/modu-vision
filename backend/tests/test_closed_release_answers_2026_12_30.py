"""The published version writes a project and answers for it. The present version reads the same folder after an update and a
copy of the backup after a restore. The comparison of the customer journey accepts what the closed release says differently,
by its values, and nothing else (docs/rebuild/customer-life-2026-12-30.md)."""
import json
import shutil
from types import SimpleNamespace

from fastapi.testclient import TestClient
import pytest

from backend.main import create_app
from backend.tests.test_published_evaluations import published  # noqa: F401  (fixture)
from scripts.acceptance import customer_api

MODEL = "job_" + "a" * 32
PUBLISHED = """
import json, sys
from pathlib import Path
from fastapi.testclient import TestClient
from backend.api.routes_project import _load_project_unfenced
from backend.api.v2 import store
from backend.main import create_app
from backend.tests import test_v2_evaluation_charts as fixture
inputs = json.load(sys.stdin)
fixture.MODEL = inputs["model"]
app = create_app(project_dir=inputs["projects"])
api = TestClient(app, headers={"X-Vision-Token": app.state.api_token})
pid = fixture.create(api, "customer goodbad 1", "classification")
folder, = Path(inputs["projects"]).glob("*-" + pid)
project = _load_project_unfenced(folder)
gate = dict(cutoff=inputs["cutoff"], normalClass="OK")
fixture.seed_classifier(project, dict(classes=["NG", "OK"], passGate=gate, engine="frozen_classifier", pretrained=True),
                        [tuple(row) for row in inputs["scores"]])
(Path(project["models_dir"]) / fixture.MODEL / "validation-groups.json").write_text(
    json.dumps([str(i) for i in range(len(inputs["scores"]))]))
with store.transaction(project) as state:
    state["activeModelId"] = fixture.MODEL
key = api.post(f"/api/v2/projects/{pid}/inference-keys", json=dict(name="line"))
assert key.status_code < 300, key.text
base = f"/api/v2/projects/{pid}"
model = base + "/models/" + fixture.MODEL
urls = ["/api/v2/projects", base, base + "/review/settings", base + "/operations-status", model + "/results",
        model + "/routing-forecast", model + "/evaluation-charts"]
print(json.dumps(dict(pid=pid, answers=[(url, r.status_code, r.text) for url in urls for r in [api.get(url)]])))
"""
SCORES = [("OK", "OK", .95), ("OK", "OK", .7), ("OK", "OK", .55), ("OK", "NG", .8),
          ("NG", "OK", .72), ("NG", "OK", .4), ("NG", "NG", .9), ("NG", "NG", .5)]
REFUSED = {   # what the hosted run of 2026-12-30 refused, by route
    "projects": {f".items[].validationPolicy.{name}" for name in (
        "counts.missed", "counts.review", "counts.reviewDefect", "counts.reviewGood", "independentMisses")},
    "operations-status": {".lineKeys.length"},
    "results": {".operatingEvidence.caught", ".operatingEvidence.independentMisses", ".operatingEvidence.validationMisses"},
    "routing-forecast": {".field", ".stored.minimum", ".stored.needed"},
    "evaluation-charts": {".preview.currentThreshold", ".preview.sweep[].opened"},
}


@pytest.fixture
def life(published, tmp_path, monkeypatch, capsys):  # noqa: F811
    """``read(step, data)``: the comparison of ``step`` on the server of that data folder, and what it refused."""
    def start(cutoff=None):
        data = tmp_path / "data"
        said = published(PUBLISHED, projects=data / "projects", model=MODEL, cutoff=cutoff, scores=SCORES)
        shutil.copytree(data, tmp_path / "backup")
        before = tmp_path / "before"
        before.mkdir()
        (before / "urls").write_text(json.dumps([url for url, _, _ in said["answers"]]), encoding="utf-8")
        (before / "events").write_text("[]", encoding="utf-8")
        (before / "sorted").write_text("{}", encoding="utf-8")
        for i, (url, status, text) in enumerate(said["answers"]):
            assert status == 200, (url, text)
            (before / str(i)).write_text(text, encoding="utf-8")
            (before / f"{i}.status").write_text("200", encoding="utf-8")
        return said["pid"]

    def read(step, folder):
        app = create_app(project_dir=str(tmp_path / folder / "projects"))
        http = TestClient(app, headers={"X-Vision-Token": app.state.api_token})
        for name, value in dict(root=tmp_path, step=step, get=lambda path: http.get("/api/v2" + path).json(),
                                verify_passes=lambda copies: None, expected_copies=dict,
                                api=SimpleNamespace(origin="", http=http)).items():
            monkeypatch.setattr(customer_api, name, value, raising=False)
        capsys.readouterr()
        customer_api.snapshot("before", False)
        out = capsys.readouterr().out
        return [line for line in out.splitlines() if line.startswith("FAILED")], out
    return SimpleNamespace(start=start, read=read, root=tmp_path)


def answer(life, step, name):
    urls = json.loads((life.root / "before/urls").read_text(encoding="utf-8"))
    i, = [i for i, url in enumerate(urls) if url.endswith("/" + name)]
    return life.root / step / str(i), life.root / "before" / str(i)


def test_an_update_and_a_restore_say_the_same_of_the_published_data(life):
    life.start()
    assert life.read("compare", "data")[0] == []
    failed, out = life.read("restore-1", "backup")
    assert failed == []
    for name, fields in REFUSED.items():
        new, old = (json.loads(path.read_text(encoding="utf-8")) for path in answer(life, "restore-1", name))
        assert fields <= set(customer_api.changes(old, new)), name
    assert "as this release says it" in out


@pytest.mark.parametrize("name, spoil, refused", [
    ("results", lambda a: a["validationPolicy"]["counts"].update(missed=1), ".validationPolicy.counts.missed"),
    ("results", lambda a: a["validationPolicy"]["heldCounts"].update(good=3), ".validationPolicy.counts.missed"),
    ("results", lambda a: a["validationPolicy"].update(independentMisses=1), ".validationPolicy.independentMisses"),
    ("results", lambda a: a["validationPolicy"].update(noPassLine=False), ".operatingEvidence.caught"),
    ("results", lambda a: a["operatingEvidence"].update(caught=3), ".operatingEvidence.caught"),
    ("routing-forecast", lambda a: a["stored"].update(needed=0), ".stored.needed"),
    ("routing-forecast", lambda a: a.update(notShown=None), ".field"),
    ("evaluation-charts", lambda a: a["preview"].update(currentThreshold=.7), ".preview.currentThreshold"),
    ("evaluation-charts", lambda a: a["preview"]["sweep"][0].update(passCandidateDefects=0), ".preview.sweep[].opened"),
    ("operations-status", lambda a: a["lineKeys"].append(dict(keyId="another")), ".lineKeys"),
], ids=lambda value: value if isinstance(value, str) else "")
def test_any_other_value_is_still_refused(life, name, spoil, refused):
    life.start()
    assert life.read("compare", "data")[0] == []
    after, before = answer(life, "compare", name)
    old, new = (json.loads(path.read_text(encoding="utf-8")) for path in (before, after))
    policy = json.loads(answer(life, "compare", "results")[0].read_text(encoding="utf-8"))["validationPolicy"]
    group = {"operations-status": customer_api.PROJECT}.get(name, customer_api.MODEL) + "/" + name

    def left(answer):
        kept = customer_api.closed_release(group, old, answer, lambda: policy)
        return {field for field in customer_api.changes(old, kept) if not field.endswith("+")} - customer_api.expected(group)
    assert not left(new)
    spoil(new)
    assert any(field.startswith(refused) for field in left(new)), left(new)


def test_a_model_with_a_pass_line_keeps_its_counts(life):
    """Only what automatic pass still needs is left out. The counts and the misses are those of the published version."""
    life.start(cutoff=.75)
    life.read("compare", "data")
    for name in ("results", "projects"):
        new, old = (json.loads(path.read_text(encoding="utf-8")) for path in answer(life, "compare", name))
        new, old = (a["items"][0] if name == "projects" else a for a in (new, old))
        for key in ("missed", "defects", "good", "rejected"):
            assert new["validationPolicy"]["counts"][key] == old["validationPolicy"]["counts"][key]
        assert new["validationPolicy"]["independentMisses"] == old["validationPolicy"]["independentMisses"] is not None


def test_a_restore_that_counts_differently_from_the_update_is_a_failure(life):
    life.start()
    life.read("compare", "data")
    path, _ = answer(life, "compare", "results")
    kept = json.loads(path.read_text(encoding="utf-8"))
    kept["validationPolicy"]["counts"]["missed"] += 1
    path.write_text(json.dumps(kept), encoding="utf-8")
    failed, _ = life.read("restore-1", "backup")
    assert failed == ["FAILED restore-1: /api/v2/projects/*/models/*/results differs from the answer after the update "
                      ".validationPolicy.counts.missed"]
