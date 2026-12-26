"""Acceptance review: a power cut during a photo import never leaves half a batch or a lying job.

Two batches of photos are imported one after the other through the team listener. Each batch is acknowledged
twice: when the server accepts it (202 and a job id) and when the job reports done. The harness cuts the power
before every write boundary of the run and at seeded random times, and restarts the listener. Then:

* a batch whose job was acknowledged done is fully present, and every photo's file holds its uploaded bytes
  where its catalogue record says;
* any other batch is either fully present or fully absent, never partly;
* the job of an accepted batch tells the truth after the restart: done only if the batch is present, otherwise
  failed or stopped, and never still queued or running with nothing behind it;
* every file in the label folders belongs to exactly one photo record.
"""
import hashlib

from backend.tests import fault_harness as h

SEED = 20261215
BATCHES = 2
PER_BATCH = 3


def batch_files(index):
    from backend.tests.test_api_v2 import png

    files, paths, digests = [], [], {}
    for k in range(PER_BATCH):
        name = f"B{index}-{k}.png"
        data = png(shade=40 + index * 30, dot=index * 50 + k * 11 + 5)
        files.append(("files", (name, data, "image/png")))
        paths.append(f"OK/{name}")
        digests[name] = hashlib.sha256(data).hexdigest()
    return files, paths, digests


class Imports:
    timeout = 180
    overshoot = 2.0  # as for exclude and label: a forked round runs slower than the calibration, and some have to finish
    cut_after_completion = True

    def prepare(self, client, headers, work):
        project = h.create_project(client, headers, "수입 검사")
        h.import_photos(client, headers, project, {"OK": 2, "NG": 2})
        rows = h.photo_rows(client, headers, project)
        _, named = h.catalogue_files(work, project)
        initial = {row["name"]: named[pid][0]["sha256"] for pid, row in rows.items()}
        batches = [batch_files(i)[2] for i in range(BATCHES)]
        return {"project": project, "initial": initial, "batches": batches}

    def operate(self, client, headers, ctx, ack):
        base = f"/api/v2/projects/{ctx['project']}"
        for index in range(BATCHES):
            files, paths, _ = batch_files(index)
            response = client.post(f"{base}/imports", headers=headers, files=files, data={"relativePaths": paths})
            assert response.status_code == 202, response.text
            job = response.json()["id"]
            ack({"batch": index, "accepted": job})
            view = h.wait_job(client, headers, ctx["project"], job)
            assert view["state"] == "done", view
            ack({"batch": index, "done": job})

    def check(self, client, headers, ctx, acks, work):
        project = ctx["project"]
        problems = []
        rows = h.photo_rows(client, headers, project)
        by_name = {row["name"]: pid for pid, row in rows.items()}
        expected = dict(ctx["initial"])
        for name in ctx["initial"]:
            if name not in by_name:
                problems.append(f"lost: earlier photo {name}")
        accepted = {a["batch"]: a["accepted"] for a in acks if "accepted" in a}
        done = {a["batch"] for a in acks if "done" in a}
        for index, digests in enumerate(ctx["batches"]):
            present = [name for name in digests if name in by_name]
            if index in done and len(present) != len(digests):
                problems.append(f"lost: batch {index} acknowledged done but {len(present)}/{len(digests)} present")
            elif 0 < len(present) < len(digests):
                problems.append(f"partial: batch {index} has {len(present)}/{len(digests)} photos")
            if present:
                expected.update(digests)
            if index in accepted:
                response = client.get(f"/api/v2/projects/{project}/jobs/{accepted[index]}", headers=headers)
                state = response.json().get("state") if response.status_code == 200 else f"http {response.status_code}"
                if state == "done" and len(present) != len(digests):
                    problems.append(f"ledger: batch {index} job says done with {len(present)} photos")
                elif state not in ("done", "failed", "stopped"):
                    problems.append(f"ledger: batch {index} job reads {state} after restart")
                elif state != "done" and present:
                    problems.append(f"ledger: batch {index} job says {state} but its photos were added")
        v2, named = h.catalogue_files(work, project)
        for name, pid in by_name.items():
            if name not in expected:
                problems.append(f"extra: photo {name}")
                continue
            record, path = named[pid]
            if record["sha256"] != expected[name] or h.file_digest(v2 / path) != expected[name]:
                problems.append(f"file: {name} is not at {path} with its uploaded bytes")
            if h.original_digest(client, headers, project, pid).startswith("status"):
                problems.append(f"original: {name} does not read back")
        files = h.stored_files(work, project)
        if files != sorted(path for _, path in named.values()):
            problems.append(f"files: label folders hold {files} for catalogue {sorted(named)}")
        return problems


SCENARIO = Imports()


def test_power_cut_during_imports_leaves_whole_batches_and_a_truthful_ledger(tmp_path):
    summary = h.sweep(tmp_path, f"{__name__}:SCENARIO", points=200, seed=SEED)
    assert summary["calibration"] == [], summary
    assert summary["violation_rounds"] == 0, summary
    assert summary["acks"] == list(range(2 * BATCHES + 1)), summary
    assert summary["killed"] >= 150 and summary["completed"] >= 1, summary
    assert summary["points"] == summary["boundary_points"] + summary["time_points"] + 1, summary
    assert summary["completion_cut_acks"] == [2 * BATCHES], summary
