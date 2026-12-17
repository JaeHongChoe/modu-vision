"""Acceptance review: a power cut during label saves never loses, misplaces or half-writes a photo.

Nine saves run in a row through the team listener: single-photo saves (each naming the revision it read), a
two-photo move, a move to "unlabelled" and back, a single delete and a two-photo delete. The harness cuts the power
with SIGKILL before every write boundary of the run (file opens for writing, renames, removals, SQLite statements
and commits), then at seeded random times, restarts the listener on what is left and compares every photo with the
last acknowledged save: the whole catalogue must equal the state after the acknowledged saves, or after the one save
that was in flight. Every photo's file must sit where its catalogue record says, with the bytes the record's digest
names (label drafts, the label queue and the backup read that file, not the preserved copy), every file in the label
folders must belong to exactly one photo, and every original must still read back.
"""
from backend.tests import fault_harness as h

SEED = 20261214


class LabelSaves:
    timeout = 120
    # The run takes under a second and a forked round runs slower than the calibration, so random times reach
    # twice the measured length: some rounds then finish and the last acknowledged state is checked too.
    overshoot = 2.0

    def prepare(self, client, headers, work):
        project = h.create_project(client, headers, "절단면 라벨")
        h.import_photos(client, headers, project, {"OK": 4, "NG": 4})
        rows = h.photo_rows(client, headers, project)
        ids = sorted(rows, key=lambda pid: rows[pid]["name"])
        initial = {pid: {"label": rows[pid]["label"], "revision": rows[pid]["revision"]} for pid in ids}
        _, named = h.catalogue_files(work, project)
        digests = {pid: named[pid][0]["sha256"] for pid in ids}
        ng = [pid for pid in ids if initial[pid]["label"] == "NG"]
        ok = [pid for pid in ids if initial[pid]["label"] == "OK"]
        plan = [("patch", [ok[0]], "NG"), ("patch", [ng[0]], "OK"), ("move", [ok[1], ok[2]], "NG"),
                ("patch", [ok[0]], "OK"), ("patch", [ng[1]], None), ("move", [ng[2], ng[3]], None),
                ("patch", [ng[1]], "OK"), ("delete", [ok[3]], None), ("delete-many", [ng[0], ng[2]], None)]
        ops, state = [], {pid: dict(value) for pid, value in initial.items()}
        for kind, targets, label in plan:
            revisions = {pid: state[pid]["revision"] for pid in targets}
            if kind.startswith("delete"):
                changes = {pid: None for pid in targets}
            else:
                changes = {pid: {"label": label, "revision": state[pid]["revision"] + 1} for pid in targets}
            for pid, change in changes.items():
                if change is None:
                    state.pop(pid)
                else:
                    state[pid].update(change)
            ops.append({"kind": kind, "ids": targets, "label": label, "revisions": revisions, "changes": changes})
        return {"project": project, "initial": initial, "digests": digests, "ops": ops}

    def operate(self, client, headers, ctx, ack):
        base = f"/api/v2/projects/{ctx['project']}"
        for index, op in enumerate(ctx["ops"]):
            if op["kind"] == "patch":
                pid = op["ids"][0]
                response = client.patch(f"{base}/photos/{pid}", headers=headers,
                                        json={"label": op["label"], "revision": op["revisions"][pid]})
            elif op["kind"] == "delete":
                response = client.delete(f"{base}/photos/{op['ids'][0]}", headers=headers)
            elif op["kind"] == "delete-many":
                response = client.post(f"{base}/photos/delete", headers=headers, json={"ids": op["ids"]})
            else:
                response = client.post(f"{base}/photos/move", headers=headers,
                                       json={"ids": op["ids"], "label": op["label"], "revisions": op["revisions"]})
            assert response.status_code == 200, response.text
            ack({"op": index})

    def check(self, client, headers, ctx, acks, work):
        project, ops = ctx["project"], ctx["ops"]
        acked = len(acks)
        allowed = [h.replay(ops, ctx["initial"], acked)]
        if acked < len(ops):
            allowed.append(h.replay(ops, ctx["initial"], acked + 1))
        rows = h.photo_rows(client, headers, project)
        found = {pid: {"label": row["label"], "revision": row["revision"]} for pid, row in rows.items()}
        problems = []
        if found not in allowed:
            wrong = {pid: (found.get(pid), [a.get(pid) for a in allowed]) for pid in set(found) | set(allowed[0])
                     if all(found.get(pid) != a.get(pid) for a in allowed)}
            problems.append(f"state: after {acked} acknowledged saves {wrong}")
        v2, named = h.catalogue_files(work, project)
        for pid, digest in ctx["digests"].items():
            if pid not in found:
                continue
            if h.file_digest(v2 / named[pid][1]) != digest:
                problems.append(f"file: photo {pid} ({found[pid]['label']}) is not at {named[pid][1]}")
            if h.original_digest(client, headers, project, pid).startswith("status"):
                problems.append(f"original: photo {pid} does not read back")
        files = h.stored_files(work, project)
        if files != sorted(path for _, path in named.values()):
            problems.append(f"files: label folders hold {files} for catalogue {sorted(named)}")
        return problems


SCENARIO = LabelSaves()


def test_power_cut_during_label_saves_keeps_the_last_acknowledged_catalogue(tmp_path):
    summary = h.sweep(tmp_path, f"{__name__}:SCENARIO", points=200, seed=SEED)
    assert summary["calibration"] == [], summary
    assert summary["violation_rounds"] == 0, summary
    # The cuts must land across the whole run: before the first save, between saves and after the last one.
    assert summary["acks"] == list(range(10)), summary
    assert summary["killed"] >= 150 and summary["completed"] >= 1, summary
