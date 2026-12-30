"""Prove the new-project hold in a folder run and a live watch, using the installed team's HTTP routes."""
import csv
import json
import os
from pathlib import Path
import time

import gpu_set as gate
from gpu_exercises import receipt, settings


def train(api, dataset, rows):
    base = "/projects/" + api.project("anomaly")
    photos = sorted(r["image"] for r in rows if r["split"] == "train" and r["label"] == "normal")
    assert len(photos) == 900
    # A separate service check, not a quality estimate. Never feed the official test to the fit.
    for start in range(0, 100, 25):
        api.import_photos(base, [(Path(p).name, (dataset / p).read_bytes(), "image/jpeg")
                                 for p in photos[start:start + 25]], data=dict(label="good"))
    job = api.v2("POST", base + "/training", json={"speed": "fast"})["id"]
    final, _ = gate.follow(api, base, job)
    assert final["state"] == "done" and final["device"].startswith("cuda:"), final
    model = base + "/models/" + final["modelId"]
    receipt(api, base, api.v2("GET", model + "/results"))
    api.v2("PUT", model + "/active", json={"reason": "양품만 학습한 모델의 재검 확인"})
    return base, model


def confirm(api, args, base, model, method, name, contents, proof):
    folder = f"hold-{method}-{time.time_ns()}"
    source = args.photos / folder
    source.mkdir()
    api.v2("POST", "/server/inspection-folders", json=dict(name=folder, input=str(source)))
    body = dict(folder=folder)
    if method == "watch":
        body["quietSeconds"] = .25
    else:
        (source / name).write_bytes(contents)
    start = proof.stat().st_size
    run = api.v2("POST", model + "/inspections/" + method, json=body)["id"]
    path = base + "/inspections/" + run
    try:
        if method == "watch":
            (source / name).write_bytes(contents)
        end = time.monotonic() + 90
        while time.monotonic() < end:
            status = api.v2("GET", path)
            if status["processed"] == 1:
                break
            time.sleep(.5)
        row, = api.v2("GET", path + "/photos")["items"]
        providers = {line.split()[1] for line in proof.read_bytes()[start:].decode().splitlines()
                     if line.split()[0] == str(args.server_pid)}
        detail = {k: row.get(k) for k in ("verdict", "score", "reason", "heldModelGood", "processingError")}
        print("HOLD", method, status["counts"], status["reviewCount"], detail, providers, flush=True)
        assert providers == {"CUDAExecutionProvider"}
        assert row["verdict"] == "REVIEW" and not row.get("processingError") and status["reviewCount"] == 1
        assert row.get("heldModelGood") or row.get("reason") == "pass_candidate_held"
    finally:
        if method == "watch":
            api.v2("POST", path + "/cancel")


def main(args):
    dataset = Path(os.environ["MV_DEV"]) / "data/datasets/public/visa"
    def rows(file):
        with (dataset / "split_csv" / file).open(encoding="utf-8") as stream:
            return [r for r in csv.DictReader(stream) if r["object"] == "candle"]

    one = rows("1cls.csv")
    held = {r["image"] for r in rows("2cls_highshot.csv") if r["split"] == "test"}
    proof = args.results / "hold-providers.txt"
    proof.write_text("", encoding="utf-8")
    with gate.server(args, log="hold", extra=dict(GPU_LANE_PROVIDERS=str(proof))) as origin:
        api = gate.client(args, origin)
        saved = args.results / "hold.json"
        if saved.exists():
            base, model = json.loads(saved.read_text(encoding="utf-8"))
        else:
            base, model = train(api, dataset, one)
            saved.write_text(json.dumps([base, model]), encoding="utf-8")
        methods = ["watch", "folder"]
        for r in one:
            p = r["image"]
            if r["label"] != "anomaly" or r["split"] != "test" or p not in held:
                continue
            data = (dataset / p).read_bytes()
            name = Path(p).name
            result = api.v2("POST", model + "/predict", files={"file": (name, data, "image/jpeg")})
            if result.get("score") is not None and result["score"] < result["threshold"]:
                print("CANDIDATE", result["score"], result["threshold"], result.get("reason"), flush=True)
                confirm(api, args, base, model, methods.pop(), name, data, proof)
                if not methods:
                    break
        assert not methods, "not enough held-out defect candidates"


if __name__ == "__main__":
    main(settings())
