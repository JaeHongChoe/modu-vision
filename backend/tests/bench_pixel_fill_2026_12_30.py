"""CPU only, never collected. The first start after an update of a project whose photos have no pixel hash
(docs/rebuild/late-requests-second-2026-12-30.md).

python -m backend.tests.bench_pixel_fill_2026_12_30 NEW_FOLDER PHOTOS [CHUNKS [OTHER_DUPLICATE_LABELS.py [alone]]]

Every photo is a picture of its own with its true file hash, and one model was trained and tested on them. While the hashes
are filled, a person opens the list of photos, and then opens it and changes a label, once a second. CHUNKS ends the filling after so many
chunks (0: all). The next argument runs another version of the module (-: this one). ``alone``: nobody uses the server.
"""
import hashlib
import importlib.util
import io
import statistics
import sys
import threading
from pathlib import Path
from time import perf_counter as clock

from PIL import Image


def picture(i):
    image = Image.new("RGB", (64, 64), (i % 251, i // 251 % 251, i // 63001))
    data = io.BytesIO()
    image.save(data, format="PNG", compress_level=1)
    return data.getvalue()


def read():
    return int(open("/proc/self/io").readline().split()[1])


def main(root, count, chunks=0, other=None, alone=None):
    from backend.api.v2 import duplicate_labels, input_answers, store
    from backend.tests import bench_label_save_2026_12_29 as bench
    if other and other != "-":
        spec = importlib.util.spec_from_file_location("backend.api.v2.other_duplicate_labels", other)
        spec.loader.exec_module(module := importlib.util.module_from_spec(spec))
    else:
        module = duplicate_labels
    record = bench.record

    def own(task, i, total):
        pid, photo = record(task, i, total)
        photo.pop("pixelSha256")
        return pid, dict(photo, sha256=hashlib.sha256(picture(i)).hexdigest())
    bench.record = own
    app, api, base, project, _ = bench.seeded(root, "classification", count, 1)
    for pid, photo in store.read_state(project)["photos"].items():
        store.photo_path(project, photo).write_bytes(picture(int(pid[2:], 16)))
    api.get(base + "/photos?limit=50").raise_for_status()

    scans, saves, stop, ended = [], [], threading.Event(), threading.Event()
    digests, write = input_answers._photos_digests, store.write_state

    def scan(db):
        scans.append(1)
        return digests(db)

    def save(*args, **kwargs):
        begun = clock()
        try:
            return write(*args, **kwargs)
        finally:
            if threading.current_thread() is filling:
                saves.append(clock() - begun)
                if chunks and len(saves) >= chunks:
                    stop.set()
    input_answers._photos_digests, store.write_state = scan, save
    answer = {}

    def fill():
        try:
            answer["filled"] = module.fill_pixel_hashes(project, stop)
        finally:
            ended.set()
    filling, lists, labels = threading.Thread(target=fill), [], []
    before, begun = read(), clock()
    filling.start()
    while not ended.wait(1):
        for times, call in () if alone else ((lists, lambda: api.get(base + "/photos?limit=50")), (labels, lambda: _change(api, base, len(labels)))):
            at = clock()
            call().raise_for_status()
            times.append(clock() - at)
    took = clock() - begun
    state = store.read_state(project)
    print("RESULT", other or "this version", f"photos={count} filled={answer.get('filled')} seconds={took:.1f} whole_saves={len(saves)}",
          f"scans={len(scans)} read={(read() - before) / 2 ** 30:.2f}GiB without={sum('pixelSha256' not in p for p in state['photos'].values())}")
    print("RESULT one save of the whole project", f"median={statistics.median(saves):.2f}s" if saves else "none")
    for name, times in (("list", lists), ("label", labels)):
        if times:
            print("RESULT", name, f"n={len(times)} median={statistics.median(times):.3f}s longest={max(times):.3f}s")


def _change(api, base, at):
    item = api.get(f"{base}/photos?limit=50").raise_for_status().json()["items"][at % 50]
    return api.post(base + "/photos/move", json=dict(ids=[item["id"]], label="OK" if item["label"] == "NG" else "NG",
                                                     revisions={item["id"]: item["revision"]}))


if __name__ == "__main__":
    main(Path(sys.argv[1]), int(sys.argv[2]), int(sys.argv[3]) if sys.argv[3:] else 0, *sys.argv[4:6])
