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
        free, total = torch.cuda.mem_get_info()
        limit = int(mode) * 1024**3
        torch.cuda.set_per_process_memory_fraction(limit / total)
        if arguments[0] == "-c":
            # The allocator fraction alone leaves mem_get_info unchanged. Occupy the difference
            # only inside this short-lived probe, so that the real API sees the intended headroom.
            # Reset the allocator budget for this reservation only.
            torch.cuda.set_per_process_memory_fraction(1.)
            reserved = torch.empty(max(0, free - limit), dtype=torch.uint8, device="cuda")
            sys.argv = ["-c", *arguments[2:]]
            exec(arguments[1], {"__name__": "__main__"})
            return
    elif arguments[0].endswith("getitune_fit.py"):
        source = Path(arguments[1])
        recipe = json.loads(source.read_text())
        if mode == "retry" and not recipe.get("firstSeed"):
            recipe["advanced"]["learningRate"] = 0.
        elif mode.startswith("seed-"):
            recipe.setdefault("advanced", {})["seed"] = int(mode.split("-")[1])
        changed = source.with_name("lane-input.json")
        changed.write_text(json.dumps(recipe))
        sys.argv[1] = str(changed)
    runpy.run_path(sys.argv[0], run_name="__main__")


def instrument(args, mode):
    # A sibling tree of links; the installation, the product files and the interpreter stay untouched.
    root = args.install.parent / ("probe-" + mode)
    engine = root / ".team-engine/bin/python"
    engine.parent.mkdir(parents=True, exist_ok=True)
    for name in ("deploy", "backend", "web", ".team-backend", ".team-anomaly", ".team-rfdetr-obb"):
        if not (root / name).is_symlink():
            (root / name).symlink_to(args.install / name)
    real = shlex.quote(str(args.install / ".team-engine/bin/python"))
    script = shlex.quote(str(Path(__file__).resolve()))
    engine.write_text(f"""#!/bin/bash
if [[ "$1 $2 $3" == "-I -u "*getitune_fit.py ]]; then
    shift 2
    exec {real} -I -u {script} launch {mode} "$@"
elif [[ {mode} =~ ^[0-9]+$ && "$1 $2" == "-I -c" && "$3" == *mem_get_info* ]]; then
    shift
    exec {real} -I -u {script} launch {mode} "$@"
fi
exec {real} "$@"
""")
    engine.chmod(0o700)
    args.install = root


def receipt(api, base, answer):
    if answer.get("state") == "running" and answer["id"].startswith("eval_"):
        return api.wait(base + "/jobs/" + answer["id"], ("done",), every=.5)["result"]
    return answer


def probe(args, mode):
    if mode == "retry" or mode.isdigit():
        instrument(args, mode)
    with gate.server(args, log="service-" + mode, extra={"MODU_SMARTLABEL_DEVICE": "cuda"}) as origin:
        api = gate.client(args, origin)
        made = lambda family: json.loads((args.results / f"train-{family}.json").read_text())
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
            options = json.loads(root.read_text())["trainingOptions"]
            print("SAVED", options)
            assert (options["firstSeed"], options["seed"], options["startNumber"]) == (6, 7, 2)
        elif mode.isdigit():
            base = made("segmentation")["base"]
            options = dict(advanced=dict(model="segnext_t", batchSize=20, inputSize=512, epochs=1))
            for suffix in ("/training/preflight", "/training"):
                result = api.http.post(api.origin + "/api/v2" + base + suffix, json=options, timeout=120)
                print("MEMORY", mode, suffix, result.status_code, result.text[:1500], flush=True)
                if suffix == "/training" and result.ok:
                    print(gate.follow(api, base, result.json()["id"]))
                    raise AssertionError("oversized request admitted")
            assert result.status_code == 422 and "메모리" in result.text
        elif mode == "during":
            run = api.v2("POST", model + "/inspections/folder", json=dict(folder="judge"))["id"]
            watch = base + "/inspections/" + run
            before = api.v2("GET", watch)
            answer = receipt(api, base, api.v2("POST", model + "/evaluations"))
            after = api.v2("GET", watch)
            final = api.wait(watch, ("completed", "needs_review"))
            print("DURING", before, after, answer, final)
            assert before["state"] not in ("completed", "needs_review")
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
