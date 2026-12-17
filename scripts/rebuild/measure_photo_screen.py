"""Measure the photo screen's server calls on a large classification project (default 50,000 photos).

Builds a project through the public API (folder imports of small generated PNGs, half OK / half NG, a share left
unlabelled), adds tags and capture information on part of it, then times what the photo screen asks for: the counts,
the first page of each label column, a later page, the filter facets and searches with several conditions, and the
bulk edits. Every timing is the median of a few repeats, in milliseconds, printed as one JSON object.

    python scripts/rebuild/measure_photo_screen.py --photos 50000 [--keep DIR]

With --keep the project folder is left in DIR so a backend can be started on it for browser checks
(`python -m backend.main --project-dir DIR/projects`). Without it everything is removed at the end.
Runs on CPU only and writes nothing outside the given or a temporary folder.
"""

from __future__ import annotations

import argparse
import io
import json
import shutil
import statistics
import sys
import tempfile
import time
from pathlib import Path

from PIL import Image


def png(i: int) -> bytes:
    buffer = io.BytesIO()
    # Distinct pixels per photo so no two are duplicates.
    Image.new("RGB", (48, 32), (i % 251, (i // 251) % 251, (i // 63001) % 251 + 2)).save(buffer, "PNG")
    return buffer.getvalue()


def timed(fn, repeat=5):
    samples, result = [], None
    for _ in range(repeat):
        start = time.perf_counter()
        result = fn()
        samples.append((time.perf_counter() - start) * 1000)
    return round(statistics.median(samples), 1), result


def ok(response, status=200):
    if response.status_code != status:
        raise SystemExit(f"{response.request.method} {response.request.url} -> {response.status_code}: {response.text[:500]}")
    return response.json() if response.content else None


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--photos", type=int, default=50_000)
    parser.add_argument("--batch", type=int, default=1000)
    parser.add_argument("--keep", type=Path, default=None)
    parser.add_argument("--unlabelled-share", type=float, default=0.2)
    args = parser.parse_args()

    from fastapi.testclient import TestClient

    from backend.main import create_app

    root = args.keep or Path(tempfile.mkdtemp(prefix="mv-photo-screen-"))
    (root / "projects").mkdir(parents=True, exist_ok=True)
    app = create_app(project_dir=str(root / "projects"))
    app.state.device_preference = "cpu"
    api = TestClient(app, headers={"X-Vision-Token": app.state.api_token})
    out: dict = dict(photos=args.photos)
    try:
        project = ok(api.post("/api/v2/projects", json={"name": f"사진 {args.photos:,}장", "task": "classification",
                                                         "variant": "goodbad"}), 201)["id"]
        base = f"/api/v2/projects/{project}"
        start = time.monotonic()
        unlabelled_every = round(1 / args.unlabelled_share) if args.unlabelled_share else 0
        for offset in range(0, args.photos, args.batch):
            files, paths = [], []
            for i in range(offset, min(args.photos, offset + args.batch)):
                name = f"part_{i:06d}.png"
                if unlabelled_every and i % unlabelled_every == 0:
                    paths.append(name)
                else:
                    paths.append(f"{('OK', 'NG')[i % 2]}/{name}")
                files.append(("files", (name, png(i), "image/png")))
            job = ok(api.post(base + "/imports", files=files, data={"relativePaths": paths}), 202)
            for _ in range(600):
                view = ok(api.get(f"{base}/jobs/{job['id']}"))
                if view["state"] in ("done", "failed", "stopped"):
                    break
                time.sleep(0.2)
            if view["state"] != "done":
                raise SystemExit(f"import failed: {view}")
        out["importSeconds"] = round(time.monotonic() - start, 1)

        # Tags and capture information on part of the photos (as a user would after import).
        page = ok(api.post(base + "/photo-search", json={"filter": {}, "limit": 0, "withIds": True}))
        ids = page["ids"]
        for k, chunk in enumerate(range(0, len(ids), 5000)):
            ok(api.post(base + "/photo-organize/apply", json={
                "selection": {"ids": ids[chunk:chunk + 5000:3]},
                "addTags": [f"라인 {k % 3 + 1}"], "lot": {"mode": "set", "value": f"LOT-{k:03d}"},
                "camera": {"mode": "set", "value": f"카메라 {k % 2 + 1}"}}))

        t = {}
        t["counts"], _ = timed(lambda: ok(api.get(base + "/photos/counts")))
        t["firstPageOK60"], first = timed(lambda: ok(api.get(base + "/photos", params={"label": "OK", "limit": 60})))
        t["firstPageUnlabelled60"], _ = timed(lambda: ok(api.get(base + "/photos", params={"label": "", "limit": 60})))
        cursor = first["nextCursor"]
        t["secondPageOK60"], _ = timed(lambda: ok(api.get(base + "/photos", params={"label": "OK", "limit": 60,
                                                                                   "cursor": cursor})))
        t["facets"], _ = timed(lambda: ok(api.get(base + "/photo-facets")))
        searches = {
            "name": {"q": "part_0123"}, "nameWide": {"q": "part_01"},
            "tag": {"tags": ["라인 1"]},
            "untagged": {"untagged": True},
            "lotCamera": {"lot": "LOT-001", "camera": "카메라 2"},
            "takenRange": {"takenFrom": "2026-01-01", "takenTo": "2026-12-31"},
        }
        for key, condition in searches.items():
            t[f"searchCount_{key}"], res = timed(lambda c=condition: ok(api.post(base + "/photo-search", json={
                "filter": c, "limit": 0})))
            out.setdefault("matched", {})[key] = res["matched"]
            t[f"searchIdsAndPage60_{key}"], _ = timed(lambda c=condition: ok(api.post(base + "/photo-search", json={
                "filter": c, "limit": 60, "withIds": True})))
        t["searchPage500_untagged"], _ = timed(lambda: ok(api.post(base + "/photo-search", json={
            "filter": {"untagged": True}, "limit": 500})), repeat=3)
        # board columns with a filter: per-label counts, one column's first page, the next page, all its ids
        wide = {"q": "part_0"}
        t["binCounts_nameWide"], res = timed(lambda: ok(api.post(base + "/photo-search", json={
            "filter": wide, "limit": 0, "bins": True})))
        out["binCounts_nameWide"] = res["binCounts"]
        t["binFirstPage60_OK"], res = timed(lambda: ok(api.post(base + "/photo-search", json={
            "filter": wide, "bin": "OK", "limit": 60})))
        later = res["nextCursor"]
        t["binNextPage120_OK"], _ = timed(lambda: ok(api.post(base + "/photo-search", json={
            "filter": wide, "bin": "OK", "limit": 120, "cursor": later})))
        t["binIds_OK"], res = timed(lambda: ok(api.post(base + "/photo-search", json={
            "filter": wide, "bin": "OK", "limit": 0, "withIds": True})), repeat=3)
        out["binIds_OK"] = len(res["ids"])
        t["labelState_unlabeled"], res = timed(lambda: ok(api.post(base + "/photo-search", json={
            "filter": {"labelState": "unlabeled"}, "limit": 0, "bins": True})))
        out.setdefault("matched", {})["labelState_unlabeled"] = res["matched"]
        t["addedRange"], _ = timed(lambda: ok(api.post(base + "/photo-search", json={
            "filter": {"addedFrom": 0, "addedTo": 1e11}, "limit": 0, "bins": True})))
        t["reviewer"], _ = timed(lambda: ok(api.post(base + "/photo-search", json={
            "filter": {"reviewer": "nobody"}, "limit": 0, "bins": True})))
        current = ok(api.get(base + "/photos", params={"label": "OK", "limit": 200}))["items"]
        revisions = {p["id"]: p["revision"] for p in current}
        ok_ids = list(revisions)

        def move(ids):
            return ok(api.post(base + "/photos/move", json={
                "ids": ids, "label": "NG", "revisions": {pid: revisions[pid] for pid in ids},
            }))

        t["move1"], _ = timed(lambda: move(ok_ids[:1]), repeat=1)
        t["move100"], _ = timed(lambda: move(ok_ids[100:200]), repeat=1)
        t["delete1"], _ = timed(lambda: ok(api.post(base + "/photos/delete", json={"ids": ok_ids[1:2]})), repeat=1)
        t["exclude100"], _ = timed(lambda: ok(api.post(base + "/photos/exclude", json={"ids": ok_ids[100:200]})),
                                   repeat=1)
        t["excludedPage60"], _ = timed(lambda: ok(api.get(base + "/photos/excluded", params={"limit": 60})))
        t["restore100"], _ = timed(lambda: ok(api.post(base + "/photos/restore", json={"ids": ok_ids[100:200]})),
                                   repeat=1)
        preview = ok(api.post(base + "/photo-search", json={"filter": {"untagged": True}, "limit": 0, "bins": True}))
        t["tagFilter"], changed = timed(lambda: ok(api.post(base + "/photo-organize/apply", json={
            "selection": {"filter": {"untagged": True}, "selectionRevision": preview["selectionRevision"]},
            "addTags": ["측정"]})), repeat=1)
        assert changed["photos"] == preview["matched"]
        out["ms"] = t
    finally:
        if not args.keep:
            shutil.rmtree(root, ignore_errors=True)
    print(json.dumps(out, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    raise SystemExit(main())
