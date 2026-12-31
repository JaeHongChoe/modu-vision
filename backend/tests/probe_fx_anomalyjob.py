"""Temporary: how repeatable the trainings of two cases are on a hosted machine. Not part of the hand-in."""
import hashlib
import json
import os
from pathlib import Path
import sys
import time


def say(*parts):
    print("RESULT", *parts, flush=True)


def machine():
    text = Path("/proc/cpuinfo").read_text()
    name = next(l.split(":")[1].strip() for l in text.splitlines() if l.startswith("model name"))
    flags = next(l for l in text.splitlines() if l.startswith("flags")).split()
    memory = Path("/proc/meminfo").read_text().split()[1]
    say("machine", name, "cores", os.cpu_count(), "avx512f", "avx512f" in flags, "vnni", "avx512_vnni" in flags, "memKB", memory)


def rates(folder, count, defects, times, advanced):
    """How many of so many projects of the photos of ``seedDetection(count, defects)`` end as nothing learned."""
    import io
    from PIL import Image
    import numpy as np
    from backend.tests.test_api_v2 import create, wait
    from backend.tests.test_getitune_journey import live_daemon

    def photo(i, defect, shade):
        x0, y0 = 40 + (i % 5) * 6, 30 + (i % 4) * 4
        y, x = np.mgrid[0:96, 0:160]
        n = (x * 7 + y * 11 + i * 13) % 12
        im = np.where((np.hypot(x - 80, y - 48) < 40)[..., None], np.stack([150 + n, 155 + n, 157 + n], -1),
                      np.stack([224 + n + shade, 225 + n, 223 + n], -1))
        if defect:
            im[y0:y0 + 14, x0:x0 + 40] = (55, 43, 40)
        out = io.BytesIO()
        Image.fromarray(im.astype(np.uint8)).save(out, "PNG")
        return out.getvalue(), dict(x=x0, y=y0, w=40, h=14)

    ended = []
    with live_daemon(Path(folder)) as start:
        api, _ = start()
        first = int(os.environ.get('FIRST', '0'))
        for number in range(first, first + times):
            pid = create(api, f"probe {number}", "detection")
            base = f"/api/v2/projects/{pid}"
            api.post(base + "/labels", json=dict(name="긁힘")).raise_for_status()
            made = {f"part-{i:03d}.png": photo(i, i < defects, number - 16) for i in range(count)}
            names = list(made)
            for s in range(0, count, 40):
                job = api.post(base + "/imports", files=[("files", (n, made[n][0], "image/png")) for n in names[s:s + 40]])
                assert wait(api, pid, job.json()["id"])["state"] == "done"
            for row in api.get(base + "/photos?limit=500").json()["items"]:
                i = int(row["name"][5:8])
                api.put(f"{base}/photos/{row['id']}/annotation", json=dict(revision=row["revision"], reviewed=True, boxes=(
                    [dict(id=f"b-{i}", cls="긁힘", **made[row["name"]][1])] if i < defects else []))).raise_for_status()
            began = time.monotonic()
            job = api.post(base + "/training", json=dict(speed="fast", confirmations=["pretrained_required"], **(
                dict(advanced=advanced) if advanced else {})))
            assert job.status_code == 202, job.text
            job = job.json()["id"]
            view = wait(api, pid, job, timeout=1200)
            root, = Path(folder).glob(f"projects/*/models/{job}")
            text = (root / "local_worker.log").read_text(errors="replace")
            ended.append((view.get("failure") or {}).get("code") or view["state"])
            say(count, defects, advanced or "", "project", number, ended[-1], round(time.monotonic() - began), "s mark", (root / "learning-check-failed").exists(),
                *[l.split("apart:")[-1][-120:] for l in text.splitlines() if "tells nothing apart" in l])
    say("SUM", count, defects, advanced or "", ended.count("nothing_learned"), "of", len(ended), "nothing learned", sorted(set(ended)))


def twins(folder):
    """The same photos uploaded twice, in another order: are the weights the same bytes?"""
    import random
    from backend.tests.test_api_v2 import create, wait
    from backend.tests.test_api_v2_segmentation import sample
    from backend.tests.test_getitune_journey import live_daemon

    settings = dict(
        detection=dict(model="yolox_tiny", inputSize=320, batchSize=4, epochs=50, patience=50, seed=472, learningRate=.001, augmentation="none"),
        segmentation=dict(model="segnext_t", inputSize=256, batchSize=4, epochs=8, seed=472))
    with live_daemon(Path(folder)) as start:
        api, _ = start()
        for task, advanced in settings.items():
            found = []
            for salt in range(2):
                pid = create(api, f"twin {salt}", task)
                order = list(range(20))
                random.Random(salt).shuffle(order)
                job = api.post(f"/api/v2/projects/{pid}/imports", files=[f for n in order for f in sample(n)]).json()["id"]
                assert wait(api, pid, job)["state"] == "done"
                job = api.post(f"/api/v2/projects/{pid}/training", json=dict(speed="fast", confirmations=["pretrained_required"], advanced=advanced))
                assert job.status_code == 202, job.text
                view = wait(api, pid, job.json()["id"], timeout=1200)
                weights = list(Path(folder).glob(f"projects/*/models/{job.json()['id']}/training.safetensors"))
                found.append((view["state"], *[hashlib.sha256(w.read_bytes()).hexdigest()[:16] for w in weights]))
            say("TWINS", task, found, "SAME" if found[0] == found[1] and len(found[0]) == 2 else "DIFFERENT")


if __name__ == "__main__":
    machine()
    if sys.argv[2] == "twins":
        twins(sys.argv[1])
        sys.exit()
    rates(sys.argv[1], int(sys.argv[2]), int(sys.argv[3]), int(sys.argv[4]), json.loads(sys.argv[5]))
