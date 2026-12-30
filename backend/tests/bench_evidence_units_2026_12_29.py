"""CPU only, no test of the suite: python -m pytest -s backend/tests/bench_evidence_units_2026_12_29.py
100,000 photos (a third of them with a part key, three photos to a part), twelve trainings with their own inputs."""
import json
import os
from statistics import median
from time import perf_counter as clock

from backend.api.v2 import model_manifests, store
from backend.engine.getitune_runtime import Classifier
from backend.tests.test_earlier_good_name_by_a_photo_2026_12_26 import MODEL, OLD, SCRATCH, site  # noqa: F401
from backend.tests.test_line_prerequisites_2026_12_22 import infer, line_key

COUNT, MODELS = int(os.environ.get("BENCH_PHOTOS", "100000")), 12


def show(name, call, times=9):
    took = []
    for i in range(times):
        start = clock()
        call(i)
        took.append(clock() - start)
    print(f"RESULT {name}: first {took[0]:.3f}  median {median(took):.3f}  max {max(took):.3f} s", flush=True)


def write_input(project, state, name):
    """The input record as ``freeze`` writes it, without a copy of 100,000 pictures."""
    frozen = {key: state[key] for key in ("photos", "labels", "normal_label", "normal_aliases", "explicit_roles") if key in state}
    data = model_manifests.encoded(dict(version=1, task=project["task"], state=frozen, options=dict(name=name)))
    digest = model_manifests.digest_bytes(data)
    folder = model_manifests.directory(project, digest)
    folder.mkdir(parents=True)
    (folder / "manifest.json").write_bytes(data)
    return digest


def test_scale(site, monkeypatch):  # noqa: F811
    place = site(OLD)
    place.train()
    monkeypatch.setattr(Classifier, "predict", lambda *_: (OLD, .99))
    api, base, project = place.api, place.base, place.project
    line = line_key(api, base, "검사")
    state = store.read_state(project)
    pattern = next(iter(state["photos"].values()))
    for i in range(COUNT):
        state["photos"][f"p_{i + 10**6:032x}"] = dict(
            pattern, file=f"b{i}.png", name=f"b{i}.png", label=SCRATCH if i % 5 == 0 else OLD, sha256=f"{i:064x}",
            pixelSha256=f"{i:040x}", split=("train", "val", "test")[(i // 3 % 20 >= 14) + (i // 3 % 20 >= 17)],
            added_at=2000. + i, **(dict(groupKey=f"part-{i // 3}") if i % 9 < 3 else {}))
    for i in range(MODELS):
        for photo in list(state["photos"].values())[-1 - i:]:
            photo["reviewedAt"] = 1. + i
        mid = MODEL if not i else f"job_bench_{i}"
        digest = write_input(project, state, mid)
        state["jobs"][mid] = dict(state["jobs"][MODEL], manifestDigest=digest)
    start = clock()
    store.write_state(project, state)
    print(f"RESULT first write, reading {MODELS} inputs: {clock() - start:.3f} s", flush=True)

    compare = model_manifests.compare_inputs

    def timed(*args):
        begin = clock()
        compare(*args)
        print(f"RESULT   of it the comparison: {clock() - begin:.3f} s", flush=True)
    monkeypatch.setattr(model_manifests, "compare_inputs", timed)

    def write(i):
        with store.transaction(project) as current:
            current["photos"][f"p_{10**6 + 1:032x}"]["groupKey"] = f"new-{i}"
    show("write of one part key", write, 5)
    show("line answer", lambda i: infer(api, base, line, place.picture(), request=f"r{i}").raise_for_status())
    for path in ("/models", "/home", "/operations-status"):
        url = "/api/v2/home" if path == "/home" else base + path
        show(path, lambda _: api.get(url).raise_for_status())
    # The worst case: every defect of the test photos is tied to a learned one.
    with store.transaction(project) as current:
        for photo in current["photos"].values():
            photo["groupKey"] = "one"
    print("RESULT settings kept for the test photos:",
          len(json.dumps(store.metadata(project)[0].get("evidenceUnits"))), "bytes", flush=True)
    show("line answer, all tied", lambda i: infer(api, base, line, place.picture(), request=f"t{i}").raise_for_status())
    show("/models, all tied", lambda _: api.get(base + "/models").raise_for_status())
    show("/operations-status, all tied", lambda _: api.get(base + "/operations-status").raise_for_status())
