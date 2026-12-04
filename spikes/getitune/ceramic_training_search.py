"""Server-only full-cohort v2 exercise. Reports only aggregate counts."""

import argparse
import hashlib
import json
import os
from collections import Counter
from pathlib import Path

from PIL import Image

from backend.api.v2 import store, verdict
from backend.engine.getitune_runtime import Classifier
from backend.tests.test_api_v2 import wait
from backend.tests.test_getitune_journey import live_daemon


def checked(reply):
    reply.raise_for_status()
    return reply.json()


def frozen_project(api, work, source, manifest):
    project = checked(
        api.post(
            "/api/v2/projects",
            json=dict(
                name="Ceramic GPU experiment", task="classification", normalLabel="ok"
            ),
        )
    )["id"]
    rows = json.loads(manifest.read_text(encoding="utf-8"))[0]["rows"]
    by_name = {(r["label"], r["name"]): r["split"] for r in rows}
    files = sorted(p for p in source.rglob("*") if (p.parent.name, p.name) in by_name)
    assert len(files) == len(by_name) == 438
    for i in range(0, len(files), 40):
        chunk = files[i : i + 40]
        reply = api.post(
            f"/api/v2/projects/{project}/imports",
            files=[("files", (p.name, p.read_bytes())) for p in chunk],
            data={
                "relativePaths": [f"ceramics/{p.parent.name}/{p.name}" for p in chunk]
            },
        )
        assert wait(api, project, checked(reply)["id"])["state"] == "done"
    (marker,) = work.glob("projects/*/v2/state.json")
    context = dict(
        project_dir=str(marker.parents[1]), task="classification", id=project
    )
    with store.transaction(context) as state:
        photos = state["photos"].values()
        assert len(photos) == 438
        groups = {}
        for p in photos:
            groups.setdefault(p["sha256"], []).append(p)
        moved = 0
        for members in groups.values():
            old = [by_name[(p["label"], p["name"])] for p in members]
            # Preserve all historic test photos and exclude their copies from fitting.
            split = max(old, key=("train", "val", "test").index)
            for p, previous in zip(members, old):
                p["split"] = split
                moved += previous != split
        print(
            "split",
            sorted(Counter((p["split"], p["label"]) for p in photos).items()),
            "reassigned",
            moved,
            flush=True,
        )
    return project


def report(work, project, model, name):
    (root,) = work.glob(f"projects/*/models/{model}")
    context = dict(project_dir=str(root.parents[1]), task="classification", id=project)
    state = store.read_state(context)
    clf = Classifier(root)
    assert clf.metadata["visible_gpu_count"] == 1 and clf.metadata[
        "training_device"
    ].startswith("cuda")
    val = clf.validation_scores()
    policy = verdict.validation_policy(val, {"ok"}, None)
    scores = []
    for p in state["photos"].values():
        if p["split"] == "test":
            with Image.open(store.photo_path(context, p)) as im:
                pred, conf = clf.predict(im)
            scores.append([p["label"], pred, round(conf, 4)])
    result = dict(
        name=name,
        model=model,
        epochs=clf.metadata["trainingOptions"]["epochsRun"],
        checkpoint=clf.metadata["checkpoint_selection"]["epoch"],
        splitDigest=state["jobs"][model]["splitDigest"],
        policy=policy,
        test=verdict.validation_counts(
            scores,
            {"ok"},
            policy["effectiveThreshold"],
            policy["effectiveDefectThreshold"],
            policy["reviewAllNormal"],
        ),
        testScores=scores,
        validationScores=val,
    )
    if clf.metadata.get("initialWeightsSha256"):
        parent = clf.metadata["trainingOptions"]["warmStart"]
        assert (
            hashlib.sha256(
                (root.parent / parent / "training.safetensors").read_bytes()
            ).hexdigest()
            == clf.metadata["initialWeightsSha256"]
        )
    (work / f"{name}.json").write_text(json.dumps(result), encoding="utf-8")
    metrics = ("missed", "rejected", "review")
    print(
        name,
        result["epochs"],
        result["checkpoint"],
        policy["selectedThreshold"],
        [policy["counts"][k] for k in metrics],
        [result["test"][k] for k in metrics],
        flush=True,
    )
    return result


def run(args):
    work = args.work.resolve()
    work.mkdir(parents=True, exist_ok=True)
    for key in (
        "MODU_FLOW_TEMPLATE_DIR",
        "MODU_SPLIT_MANIFEST_DIR",
        "MODU_THUMBNAIL_CACHE_DIR",
    ):
        os.environ[key] = str(work / key)
    os.environ.pop("VISION_RESOURCE_LEASE_DB", None)
    with live_daemon(work) as start:
        api, _ = start("cuda:0", "1")
        record = work / "experiment.json"
        data = json.loads(record.read_text(encoding="utf-8")) if record.exists() else {}
        if not data:
            data["project"] = frozen_project(api, work, args.source, args.manifest)
            record.write_text(json.dumps(data), encoding="utf-8")
        project = data["project"]
        base = f"/api/v2/projects/{project}"
        common = dict(
            epochs=15, patience=5, seed=472, inputSize=224, learningRate=0.0049
        )
        if args.phase == "manual":
            for name, change in [
                ("default", None),
                ("reference", {}),
                ("larger", dict(inputSize=320)),
                ("b3", dict(model="efficientnet_b3")),
                ("strong", dict(augmentation="strong")),
                ("weight", dict(classWeights=dict(ok=1, ng=3))),
                ("warm", {}),
            ]:
                if name in data:
                    continue
                if name == "warm":
                    change = dict(warmStart=data["reference"])
                body = {} if change is None else dict(advanced={**common, **change})
                job = checked(api.post(base + "/training", json=body))
                done = wait(api, project, job["id"], timeout=3600)
                assert done["state"] == "done", done
                data[name] = job["id"]
                record.write_text(json.dumps(data), encoding="utf-8")
                print(name, "done", flush=True)
        if args.phase == "search":
            job = checked(
                api.post(
                    base + "/training/search",
                    json=dict(
                        maxRuns=3,
                        candidates=[
                            common,
                            {**common, "inputSize": 320},
                            {**common, "augmentation": "strong"},
                        ],
                    ),
                )
            )
            assert job["state"] == "queued" and job["runs"] == 0
            done = wait(api, project, job["id"], timeout=7200)
            assert done["state"] == "done", done
            assert done["runs"] == done["maxRuns"] == 3 and done["split"] == "val"
            (work / "search-job.json").write_text(json.dumps(done), encoding="utf-8")
            data.update(
                selected=done["selectedModelId"],
                **{
                    f"search{i + 1}": c["jobId"]
                    for i, c in enumerate(done["candidates"])
                },
            )
            record.write_text(json.dumps(data), encoding="utf-8")
        if args.phase == "report":
            reports = [
                report(work, project, model, name)
                for name, model in data.items()
                if name not in ("project", "selected")
            ]
            assert len({r["splitDigest"] for r in reports}) == 1
            if "selected" in data:
                search = json.loads(
                    (work / "search-job.json").read_text(encoding="utf-8")
                )
                for candidate in search["candidates"]:
                    result = next(
                        r for r in reports if r["model"] == candidate["jobId"]
                    )
                    observed = result["policy"]["counts"]
                    metrics = candidate["validation"]
                    assert (
                        metrics["missed"],
                        metrics["falseRejects"],
                        metrics["review"],
                    ) == (observed["missed"], observed["rejected"], observed["review"])
                print(
                    "selected",
                    next(r["name"] for r in reports if r["model"] == data["selected"]),
                )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("work", type=Path)
    parser.add_argument("source", type=Path)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("phase", choices=("manual", "search", "report"))
    run(parser.parse_args())
