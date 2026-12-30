"""Call the team's API. Only the isolated engine launcher is instrumented for the stated experiments."""
import json
import os
from pathlib import Path
import runpy
import shlex
import sys
import time
from types import SimpleNamespace

if sys.argv[1:2] != ["launch"]:
    import gpu_set as gate


def launch(mode, arguments):
    # The real interpreter has already consumed -I -u. Keep the engine's argument list.
    import torch
    sys.argv = arguments
    if mode.isdigit():
        _, total = torch.cuda.mem_get_info()
        torch.cuda.set_per_process_memory_fraction(int(mode) * 1024**3 / total)
    elif arguments[0].endswith("getitune_fit.py"):
        source = Path(arguments[1])
        recipe = json.loads(source.read_text(encoding="utf-8"))
        if mode == "retry" and not recipe.get("firstSeed"):
            recipe["advanced"]["learningRate"] = 0.
            recipe["epochs"] = 1
        elif mode.startswith("seed-"):
            recipe.setdefault("advanced", {})["seed"] = int(mode.split("-")[1])
        changed = source.with_name("lane-input.json")
        changed.write_text(json.dumps(recipe), encoding="utf-8")
        sys.argv[1] = str(changed)
    runpy.run_path(sys.argv[0], run_name="__main__")


def instrument(args, mode):
    # A sibling tree of links; the installation, the product files and the interpreter stay untouched.
    root = args.install.parent / ("probe-" + mode)
    engine = root / ".team-engine/bin/python"
    engine.parent.mkdir(parents=True, exist_ok=True)
    for name in ("deploy", "backend", "scripts", "web", ".team-backend", ".team-anomaly", ".team-rfdetr-obb"):
        if not (root / name).is_symlink():
            (root / name).symlink_to(args.install / name)
    real = shlex.quote(str(args.install / ".team-engine/bin/python"))
    script = shlex.quote(str(Path(__file__).resolve()))
    engine.write_text(f"""#!/bin/bash
if [[ "$1 $2 $3" == "-I -u "*getitune_fit.py ]]; then
    shift 2
    exec {real} -I -u {script} launch {mode} "$@"
fi
exec {real} "$@"
""", encoding="utf-8")
    engine.chmod(0o700)
    args.install = root


def receipt(api, base, answer):
    if answer.get("state") == "running" and answer["id"].startswith("eval_"):
        return api.wait(base + "/jobs/" + answer["id"], ("done",), every=.5)["result"]
    return answer


def probe(args, mode):
    if mode == "retry" or mode.isdigit():
        instrument(args, mode)
    extra = {"MODU_SMARTLABEL_DEVICE": "cuda"}
    if mode.isdigit():
        extra["GPU_LANE_FREE_GIB"] = mode
    with gate.server(args, log="service-" + mode, extra=extra) as origin:
        api = gate.client(args, origin)
        made = lambda family: json.loads((args.results / f"train-{family}.json").read_text(encoding="utf-8"))
        first = made("quick")
        base = first["base"]
        model = base + "/models/" + first["model"]
        if mode == "retry":
            from backend.tests.learnable_photos import learnable_drop, SMALL_RECIPE
            project = api.v2("POST", "/projects", json=dict(task="classification", name=f"재시작 {int(time.time())}",
                                                             variant="goodbad", normalLabel="OK"))
            base = "/projects/" + project["id"]
            files, data = learnable_drop(32)
            api.import_photos(base, [row for _, row in files], data=data)
            job = api.v2("POST", base + "/training", json=dict(advanced=dict(SMALL_RECIPE, seed=6)))["id"]
            final, seen = gate.follow(api, base, job)
            print("RETRY", json.dumps([final, seen], ensure_ascii=False))
            assert final["state"] == "done"
            root = next(args.data.rglob(f"{job}/model_meta.json"))
            options = json.loads(root.read_text(encoding="utf-8"))["trainingOptions"]
            print("SAVED", options)
            assert (options["firstSeed"], options["seed"], options["startNumber"]) == (6, 7, 2)
        elif mode.isdigit():
            base = made("segmentation")["base"]
            options = dict(advanced=dict(model="segnext_t", batchSize=20, inputSize=512, epochs=1))
            for suffix in ("/training/preflight", "/training"):
                result = api.http.post(api.origin + "/api/v2" + base + suffix, json=options, timeout=120)
                print("MEMORY", mode, suffix, result.status_code, result.text[:1500], flush=True)
                if suffix.endswith("preflight"):
                    facts = result.json()["memory"]
                    assert not facts["fits"] and 0 < facts["availableBytes"] <= int(mode) * 1024**3
                    continue
                assert result.status_code == 202
                job = result.json()["id"]
                started = time.monotonic()
                state, seen = gate.follow(api, base, job, seconds=180, until=lambda j: (
                    j.get("waitReason") == "insufficient_gpu_memory" or time.monotonic() - started > 60))
                print("QUEUED", state.get("waitReason"), seen)
                print("LAST", state, flush=True)
                if state["state"] in ("done", "failed", "stopped"):
                    raise AssertionError("request was not held in the queue")
                api.v2("POST", base + "/jobs/" + job + "/cancel")
                final, _ = gate.follow(api, base, job, seconds=90)
                print("STOP", final["state"], final.get("cancel"))
                assert state.get("waitReason") == "insufficient_gpu_memory" and final["state"] == "stopped"
        elif mode == "during":
            run = api.v2("POST", model + "/inspections/folder", json=dict(folder="judge"))["id"]
            watch = base + "/inspections/" + run
            before = api.v2("GET", watch)
            deadline = time.monotonic() + 240
            while not before["processed"] and time.monotonic() < deadline:
                time.sleep(.5)
                before = api.v2("GET", watch)
            assert 0 < before["processed"] < before["total"]
            answer = receipt(api, base, api.v2("POST", model + "/evaluations"))
            after = api.v2("GET", watch)
            final = api.wait(watch, ("completed", "needs_review"))
            print("DURING", before, after, answer, final)
            assert final["processed"] == final["total"] == 360 and after["processed"] > before["processed"]
        elif mode == "unseen":
            job = api.v2("POST", base + "/training", json=dict(advanced=dict(model="patch_resnet18", epochs=3)))["id"]
            final, _ = gate.follow(api, base, job)
            assert final["state"] == "done", final
            ids = [first["model"], final["modelId"]]
            path = base + "/models/unseen"
            query = dict(first=ids[0], second=ids[1])
            preview = api.v2("GET", path, params=query)
            print("PREVIEW", preview, flush=True)
            receipt(api, base, api.v2("POST", path, json=dict(models=ids, revision=preview["revision"])))
            answer = api.v2("GET", path, params=query)
            print("UNSEEN", answer)
            assert answer["result"] and not answer["processingFailed"]
        elif mode == "trt":
            path = model + "/acceleration"
            view = api.v2("GET", path)
            print("RUNTIMES", view["runtimes"], view["inspection"], flush=True)
            check = api.v2("POST", path + "/checks", json=dict(runtime="tensorrt"))
            deadline = time.monotonic() + 600
            while check["state"] == "running" and time.monotonic() < deadline:
                time.sleep(.5)
                check = api.v2("GET", path + "/checks/" + check["id"])
            print("TRT", check)
            assert check["state"] == "passed"
        elif mode == "smart":
            path = made("segmentation")["base"] + "/photos"
            photo = api.v2("GET", path)["items"][0]
            suggestion = api.v2("POST", path + "/" + photo["id"] + "/smart-proposal", json=dict(positive=[[220, 170]]))
            print("SMART", suggestion.keys(), gate.compute_apps())
        else:
            raise ValueError(mode)


def settings():
    return SimpleNamespace(**{k: Path(os.environ["GPU_SET_" + k.upper()]) for k in
                              ("install", "data", "results", "photos", "pretrained")})


if __name__ == "__main__":
    if sys.argv[1] == "launch":
        launch(sys.argv[2], sys.argv[3:])
    else:
        probe(settings(), sys.argv[1])
