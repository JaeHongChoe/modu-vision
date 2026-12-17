"""Acceptance review: a power cut while photos are excluded and restored never loses or doubles a photo.

Six requests run in a row through the team listener: exclude one photo, exclude two, restore one, restore one,
exclude one more and restore the last two (each acknowledged). The harness cuts the power with SIGKILL before every
write boundary of the run and at seeded random times, restarts the listener on what is left and checks:

* the photos in the project and the excluded list equal the state after the acknowledged requests, or after the one
  request that was in flight, and no photo is in both or in neither;
* every photo in the project has its file where its catalogue record says, with its original bytes, and reads back;
* every excluded photo has its file in the excluded folder with its original bytes, and its thumbnail answers;
* the label folders and the excluded folder hold no other file.
"""
from backend.tests import fault_harness as h

SEED = 20261225
PLAN = [("exclude", [0]), ("exclude", [1, 2]), ("restore", [0]), ("restore", [1]), ("exclude", [3]),
        ("restore", [2, 3])]


def expected(ids, upto):
    out = set()
    for kind, picks in PLAN[:upto]:
        chosen = {ids[i] for i in picks}
        out = out | chosen if kind == "exclude" else out - chosen
    return out


class ExcludeRestore:
    timeout = 120
    overshoot = 2.0  # the run takes about a second; a forked round runs slower than the calibration

    def prepare(self, client, headers, work):
        project = h.create_project(client, headers, "절단면 제외")
        h.import_photos(client, headers, project, {"OK": 3, "NG": 3})
        rows = h.photo_rows(client, headers, project)
        ids = sorted(rows, key=lambda pid: rows[pid]["name"])
        _, named = h.catalogue_files(work, project)
        return {"project": project, "ids": ids, "labels": {pid: rows[pid]["label"] for pid in ids},
                "digests": {pid: named[pid][0]["sha256"] for pid in ids}}

    def operate(self, client, headers, ctx, ack):
        base = f"/api/v2/projects/{ctx['project']}"
        for index, (kind, picks) in enumerate(PLAN):
            response = client.post(f"{base}/photos/{kind}", headers=headers,
                                   json={"ids": [ctx["ids"][i] for i in picks]})
            assert response.status_code == 200, response.text
            ack({"op": index})

    def check(self, client, headers, ctx, acks, work):
        project, ids = ctx["project"], ctx["ids"]
        base = f"/api/v2/projects/{project}"
        allowed = [expected(ids, len(acks))]
        if len(acks) < len(PLAN):
            allowed.append(expected(ids, len(acks) + 1))
        rows = h.photo_rows(client, headers, project)
        listed = client.get(f"{base}/photos/excluded", headers=headers, params={"limit": 500})
        assert listed.status_code == 200, listed.text
        out = {row["id"] for row in listed.json()["items"]}
        problems = []
        if out not in allowed:
            problems.append(f"excluded {sorted(out)} after {len(acks)} acknowledged, allowed {[sorted(a) for a in allowed]}")
        if set(rows) & out or set(rows) | out != set(ids):
            problems.append(f"in project {sorted(rows)} and excluded {sorted(out)} do not split the photos")
        v2, named = h.catalogue_files(work, project)
        for pid in rows:
            if rows[pid]["label"] != ctx["labels"][pid]:
                problems.append(f"label: {pid} came back as {rows[pid]['label']}")
            if h.file_digest(v2 / named[pid][1]) != ctx["digests"][pid]:
                problems.append(f"file: photo {pid} is not at {named[pid][1]}")
            if h.original_digest(client, headers, project, pid) != ctx["digests"][pid]:
                problems.append(f"original: photo {pid} does not read back")
        excluded = v2 / "excluded"
        kept = sorted(p.name for p in excluded.iterdir() if not p.name.startswith(".")) if excluded.is_dir() else []
        for pid in out:
            stored = [name for name in kept if name.startswith(pid + ".")]
            if len(stored) != 1 or h.file_digest(excluded / stored[0]) != ctx["digests"][pid]:
                problems.append(f"excluded file: {pid} has {stored}")
            thumb = client.get(f"{base}/photos/excluded/{pid}/thumbnail", headers=headers)
            if thumb.status_code != 200:
                problems.append(f"excluded thumbnail: {pid} answers {thumb.status_code}")
        if len(kept) != len(out):
            problems.append(f"excluded folder holds {kept} for {sorted(out)}")
        files = h.stored_files(work, project)
        if files != sorted(path for _, path in named.values()):
            problems.append(f"files: label folders hold {files} for catalogue {sorted(named)}")
        return problems


SCENARIO = ExcludeRestore()


def test_power_cut_during_exclude_and_restore_keeps_every_photo_in_one_place(tmp_path):
    summary = h.sweep(tmp_path, f"{__name__}:SCENARIO", points=200, seed=SEED)
    assert summary["calibration"] == [], summary
    assert summary["violation_rounds"] == 0, summary
    assert summary["acks"] == list(range(len(PLAN) + 1)), summary
    assert summary["killed"] >= 150 and summary["completed"] >= 1, summary
