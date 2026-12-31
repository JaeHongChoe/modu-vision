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

    def photo(i, defect):
        x0, y0 = 40 + (i % 5) * 6, 30 + (i % 4) * 4
        y, x = np.mgrid[0:96, 0:160]
        n = (x * 7 + y * 11 + i * 13) % 12
        im = np.where((np.hypot(x - 80, y - 48) < 40)[..., None], np.stack([150 + n, 155 + n, 157 + n], -1),
                      np.stack([224 + n, 225 + n, 223 + n], -1))
        if defect:
            im[y0:y0 + 14, x0:x0 + 40] = (55, 43, 40)
        out = io.BytesIO()
        Image.fromarray(im.astype(np.uint8)).save(out, "PNG")
        return out.getvalue(), dict(x=x0, y=y0, w=40, h=14)

    ended = []
    with live_daemon(Path(folder)) as start:
        api, _ = start()
        for number in range(times):
            pid = create(api, f"probe {number}", "detection")
            base = f"/api/v2/projects/{pid}"
            api.post(base + "/labels", json=dict(name="긁힘")).raise_for_status()
            made = {f"part-{i:03d}.png": photo(i, i < defects) for i in range(count)}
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


if __name__ == "__main__":
    machine()
    rates(sys.argv[1], int(sys.argv[2]), int(sys.argv[3]), int(sys.argv[4]), json.loads(sys.argv[5]))
