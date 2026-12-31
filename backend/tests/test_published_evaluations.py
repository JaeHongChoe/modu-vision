"""Run the published writers in isolation. Only the inference engine's answers are synthetic."""
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys

import pytest

from backend.api.v2 import designation, evaluation_orientation, listed_files, photo_pages, splits, store
from backend.tests.test_api_v2 import server  # noqa: F401
from backend.tests.stored_result_models import HARMED, two  # noqa: F401
from backend.tests.test_split_record_2026_12_22 import project_state, split


@pytest.fixture(scope="module")
def published(tmp_path_factory):
    root = tmp_path_factory.mktemp("published")
    base = Path(__file__).resolve().parents[2]
    version = (base / "scripts/acceptance/published_version").read_text().strip()
    if archive := os.environ.get("MV_PUBLISHED_BACKEND_ARCHIVE"):
        subprocess.run(["tar", "xzf", archive], cwd=root, check=True)
    elif subprocess.run(["git", "cat-file", "-e", version], cwd=base).returncode:
        pytest.skip("Requires the published version in git history")
    else:
        with (root / "source.tar").open("wb") as stream:
            subprocess.run(["git", "archive", version, "backend"], cwd=base, stdout=stream, check=True)
        subprocess.run(["tar", "xf", "source.tar"], cwd=root, check=True)

    def run(script, **inputs):
        env = dict(os.environ, PYTHONPATH=str(root))
        env.pop("VISION_RESOURCE_LEASE_DB", None)
        for name in ("VISION_AI_STUDIO_USER_DATA_DIR", "MODU_FLOW_TEMPLATE_DIR", "MODU_SPLIT_MANIFEST_DIR",
                     "MODU_THUMBNAIL_CACHE_DIR"):
            env[name] = str(root / name)
        answer = subprocess.run([sys.executable, "-c", script], cwd=root, env=env, text=True,
                                input=json.dumps(inputs, default=str), stdout=subprocess.PIPE, check=True)
        return json.loads(answer.stdout.splitlines()[-1])
    return run


@pytest.mark.parametrize("task", ["classification", "anomaly", "detection", "segmentation"])
def test_the_published_training_partition_survives_both_readers(published, task):
    state = published("""
import json, sys
from backend.api.v2 import store, anomaly, detection
data = json.load(sys.stdin)
task, state = data["task"], data["state"]
photos = state["photos"]
if task == "classification":
    store.assign_splits(state)
elif task == "anomaly":
    for pid, side in anomaly.partitions(photos).items():
        photos[pid]["split"] = side
else:
    detection.assign_splits(sorted(photos.items()), masks=task == "segmentation")
store.add_job(state, "job_old", "training", last_state="done", inputReference="r")
state["frozenTrainingSplits"] = {p["sha256"]: p["split"] for p in photos.values()}
print(json.dumps(state))
""", task=task, state=project_state(task, 2, 2) if task == "anomaly" else project_state(task))
    expected = {pid: p["split"] for pid, p in state["photos"].items()}
    with sqlite3.connect(":memory:") as db:
        assert photo_pages._record(db, state, state["photos"]) == splits.record(state) == state["frozenTrainingSplits"]
    assert split(task, state) == expected


@pytest.mark.parametrize("task", ["detection", "segmentation", "anomaly"])
def test_the_published_result_still_counts_two_misses(published, two, task):  # noqa: F811
    # The published detector wrote validationScores on val only. It never
    # wrote the independent testScores that newer detectors can also keep.
    split = "val" if task == "detection" else "test"
    client, base, project = two(task, frozen=False, with_test=split == "test")
    # Keep only the engine outputs. The old server writes the manifest, catalogue and frozen result itself.
    seed = store.read_state(project)
    entry = seed["jobs"][HARMED]
    state = {k: seed[k] for k in ("photos", "labels", "version") if k in seed}
    state["jobs"] = {}
    before = published("""
import json, sys
from starlette.requests import Request
from backend.api.v2 import model_manifests, routes, training_options, store
inputs = json.load(sys.stdin)
project, state, mid = inputs["project"], inputs["state"], inputs["mid"]
digest = model_manifests.freeze(project, state, {})
store.add_job(state, mid, "training", last_state="done", manifestDigest=digest, **inputs["details"])
state["frozenTrainingSplits"] = {p["sha256"]: p["split"] for p in state["photos"].values()}
store.write_state(project, state)
request = Request({"type":"http","headers":[]})
routes._project = lambda request: project
# As in the current two-model fixture, the output files stand in for a completed
# engine run. The subprocess has no live training job in its own job ledger.
routes._model = lambda request, project, model_id, *, kind=None: routes.require_model_kind(project, model_id, kind=kind)
routes._record_results(request, project, mid, "기존 모델", state["jobs"][mid])
print(json.dumps(training_options.project_models(project["id"], request)["items"][0]["metrics"]))
""", project=project, state=state, mid=HARMED, details={k: entry[k] for k in ("signature", "splitCounts") if k in entry})
    designation.reconcile_pass_policy(project)
    assert evaluation_orientation.idle(60)
    client.get(base + "/models").raise_for_status()
    listed_files._reader.submit(lambda: None).result(timeout=10)
    item, = client.get(base + "/models").raise_for_status().json()["items"]
    assert before[split]["missed"] == 2, before
    assert item["metrics"][split]["missed"] == 2, item
    assert item["metrics"][split]["earlierMissed"] == 2
    assert not item.get("unreadResults")


def test_a_published_display_link_is_not_damaged_evidence(two):  # noqa: F811
    from backend.api.v2 import model_binding, stored_results

    client, base, project = two("classification", frozen=False)
    url = f"{base}/models/{HARMED}"
    with store.transaction(project) as state:
        state.pop(model_binding.NOTED_ONCE, None)
        job = state["jobs"][HARMED]
        job.pop(model_binding.NOTED)
        job["evaluation"].pop(model_binding.EVALUATED, None)
        row = job["evaluation"]["predictionRows"][0]
        pid = row["photoId"]
        link = f"{url}/explanations/photos/{pid}"
        legacy = dict(photoId=pid, name=row["name"], split="test", originalUrl=f"{base}/photos/{pid}/original",
                      heatmapUrl=link, heatmapLabel="모델이 참고한 위치 · 판정 참고용")
        job["frozenResults"] = dict(job["evaluation"], modelId=HARMED, explanationPhotos=[legacy])
        state["activeModelId"] = HARMED
    designation.reconcile_pass_policy(project)
    assert evaluation_orientation.idle(60)
    result = client.get(url + "/results").raise_for_status().json()
    assert not result.get("unreadResults"), result
    assert result["explanationPhotos"][0]["explanationUrl"] == link
    assert result["evaluationFacts"]["missed"] == 2
    assert result["evaluationFiles"]["status"] == "noted"
    client.get(base + "/models").raise_for_status()
    listed_files._reader.submit(lambda: None).result(timeout=10)
    items = client.get(base + "/models").raise_for_status().json()["items"]
    assert next(i for i in items if i["id"] == HARMED)["metrics"]["test"]["missed"] == 2
    assert designation.operating_criterion(project, store.read_state(project), HARMED)["rule"] == "held"
    saved = store.job_entry(project, HARMED)
    assert saved["frozenResults"]["explanationPhotos"] == [legacy]
    saved["frozenResults"]["explanationPhotos"][0]["heatmapUrl"] = "invalid"
    assert "frozenResults" in stored_results.check(project, HARMED, saved).damaged


def test_check_in_progress_keeps_a_known_loss_separate(two, monkeypatch):  # noqa: F811
    from backend.api.v2 import model_binding
    client, base, project = two("classification", frozen=False)
    with store.transaction(project) as state:
        job = state["jobs"][HARMED]
        job["evaluation"].pop(model_binding.EVALUATED, None)
        job[model_binding.NOTED]["origin"] = "upgrade"
    monkeypatch.setattr(listed_files, "awaited", lambda _: True)
    items = client.get(base + "/models").raise_for_status().json()["items"]
    item = next(i for i in items if i["id"] == HARMED)
    assert item["evaluationRequired"]["checking"]
    metric = item["metrics"]["test"]
    assert metric.get("missed") is None and metric["earlierMissed"] == 2


def test_published_classification_rows_match_the_frozen_test_photos(published, two):  # noqa: F811
    from backend.api.v2 import classification_assessment

    _, _, project = two("classification", frozen=False)
    current = store.read_state(project)
    seed = {k: current[k] for k in ("photos", "labels", "normal_label", "version") if k in current}
    result = published("""
import json, sys
from pathlib import Path
from backend.api.v2 import model_manifests, routes, store
from backend.engine import getitune_runtime

inputs = json.load(sys.stdin)
project, state, mid = inputs["project"], inputs["state"], inputs["mid"]
state["jobs"] = {}
digest = model_manifests.freeze(project, state, {})
source = model_manifests.directory(project, digest) / "photos"
files = {p["label"] + "/" + p["file"]: pid for pid, p in state["photos"].items()}
store.add_job(state, mid, "training", last_state="done", manifestDigest=digest, frozenSource=str(source),
              photos=files, splitCounts=dict(train=0, val=0, test=len(files)))
store.write_state(project, state)
predictions = [dict(file_path=str(source / name), file_name=Path(name).name, ground_truth=name.split("/")[0],
                    predicted_class=name.split("/")[0], confidence=.99, is_correct=True) for name in files]
bad = sum(row["ground_truth"] == "NG" for row in predictions)
getitune_runtime.classifier = lambda *args: None
routes._server_device = lambda request: "cpu"
routes._engine = lambda *args, **kwargs: dict(metrics=dict(evaluated_split="test"), test_predictions=predictions,
    evaluated_at="2026-12-01T00:00:00", confusion_matrix=dict(classes=["NG", "OK"], matrix=[[bad, 0], [0, len(files)-bad]]))
print(json.dumps(routes._evaluate(None, project, mid)))
""", project=project, state=seed, mid=HARMED)
    entry = store.job_entry(project, HARMED)
    assert result == entry["evaluation"]
    scores, problem = classification_assessment.replay(entry, ["NG", "OK"], project=project)
    assert not problem and len(scores) == len(seed["photos"])
    assert {row["photoId"] for row in result["predictionRows"]} == set(seed["photos"])


FORECAST = """
import json, sys
from backend.api.v2 import calibration, designation, report_tables, routing_forecast, store
inputs = json.load(sys.stdin)
rows = inputs["rows"]
photos = {row["photoId"]: dict(sha256=row["photoId"]) for row in rows}
report_tables.model_rows = lambda *_: (dict(split="test"), dict(photos=photos), {}, dict(automaticPassSuspended=True), rows, True)
store.read_state = lambda *_: dict(fieldAuditPercent=inputs["percent"])
store.job_entry = lambda _, model: dict(id=model, kind="training")
designation.stored_pass_facts = lambda *_: None
routing_forecast.field_gate = lambda *_: {}
routing_forecast.daily_volume = lambda *_: None
calibration.project_reject_hold = lambda *_: False
print(json.dumps(routing_forecast.forecast(None, dict(task="detection", project_dir=inputs["folder"]), "model")))
"""


@pytest.mark.parametrize("review, rejected, percent", [
    (8, 0, 5), (6, 10, 50), (6, 10, 0), (0, 10, 100), (6, 10, 100),
    (8, 0, 0), (8, 0, 100), (0, 10, 0), (0, 10, 50),   # no reject; no good photo
    (1, 0, 0), (1, 0, 50), (1, 0, 100), (0, 1, 0), (0, 1, 50), (0, 1, 100)])   # one photo
def test_an_update_moves_the_photos_for_a_person_by_the_sample_of_the_rejects_only(
        published, tmp_path, review, rejected, percent):
    """The same evaluation, held, without a pass line. The published release sent none of its rejects to a person (R669)."""
    from scripts.acceptance import customer_api

    rows = [dict(verdict=verdict, defective=verdict == "NG", photoId=f"{number:064x}")
            for number, verdict in enumerate(["REVIEW"] * review + ["NG"] * rejected)]
    inputs = dict(rows=rows, percent=percent, folder=str(tmp_path))
    before = published(FORECAST, **inputs)
    base = Path(__file__).resolve().parents[2]
    env = dict(os.environ, PYTHONPATH=str(base), VISION_AI_STUDIO_USER_DATA_DIR=str(tmp_path / "data"))
    after = json.loads(subprocess.run([sys.executable, "-c", FORECAST], cwd=base, env=env, text=True, input=json.dumps(inputs),
                                      stdout=subprocess.PIPE, check=True).stdout.splitlines()[-1])
    assert before["evaluation"]["rejectSample"] == 0

    def moved(answer):
        return {field for field in customer_api.changes(before, answer)
                if field.startswith((".daily", ".evaluation.")) and not field.endswith("+")}
    if not rejected:   # what the customer installation met
        assert moved(after) == ({".daily.toPersonLow", ".evaluation.personShareLow"} if percent else set())
        assert after["evaluation"]["personShareLow"] == pytest.approx(
            percent / 100 + (1 - percent / 100) * before["evaluation"]["personShareLow"])
    else:
        drawn = after["evaluation"]["rejectSample"]
        assert bool(moved(after)) == bool(drawn) and (percent % 100 or drawn == rejected * percent / 100)
    assert after["evaluation"]["goodRejectUpper95"] == before["evaluation"]["goodRejectUpper95"]
    if percent == 100:   # nothing is left to chance
        assert (after["evaluation"]["personShareLow"], after["evaluation"]["personShareHigh"]) == (1, 1)
    assert not moved(customer_api.sampled_rejects(before, after))
    # A figure that moved for another reason stays a difference.
    for part, key in (("evaluation", "personShareLow"), ("evaluation", "review"), ("daily", "toPersonHigh")):
        wrong = dict(after, **{part: dict(after[part], **{key: after[part][key] - .01})})
        assert f".{part}.{key}" in moved(customer_api.sampled_rejects(before, wrong))
    assert customer_api.sampled_rejects(before, dict(after, held=False)) == dict(after, held=False)


@pytest.mark.parametrize("percent, drawn", [(0, 0), (0, 3), (50, 3), (100, 9), (100, 10)])
def test_the_number_drawn_has_to_be_the_one_that_the_share_leaves(percent, drawn):
    """An answer that agrees with itself and drew some at 0 %, or not all at 100 %, is a real difference."""
    from backend.api.v2 import calibration
    from scripts.acceptance import customer_api

    def answer(sample, low, high):
        share = (6 + sample) / 16
        return dict(held=True, auditPercent=percent, evaluation=dict(
            photos=16, passed=0, rejected=10, review=6, good=6, goodRejected=0, rejectSample=sample, toPerson=6 + sample,
            personShare=share, personShareLow=low, personShareHigh=high), daily=dict(
            photos=1000, toPerson=round(1000 * share), toPersonLow=round(1000 * low), toPersonHigh=round(1000 * high)))
    before = answer(0, *calibration.interval95(6, 16))
    observed = answer(drawn, *calibration.interval95(6 + drawn, 16))
    certain = answer(drawn, *calibration.person_interval95(6, 16, percent))
    right = observed if percent < 100 else certain
    agrees = (percent, drawn) not in ((0, 3), (100, 9))
    assert (customer_api.sampled_rejects(before, right) == before) == agrees
    if percent:   # the interval of the other rule is refused
        other = certain if percent < 100 else observed
        assert customer_api.sampled_rejects(before, other) == other != before
