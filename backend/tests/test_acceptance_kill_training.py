"""Acceptance review: a power cut during training never leaves a lying job, a broken model or a held device.

One quick training (the smoke recipe on the CPU) runs through the team listener; the start is acknowledged when the
server accepts it (202) and again when the job reports done. The harness cuts the power with SIGKILL before write
boundaries of the server process and at seeded random times (the training child and every process it started are
killed with it), restarts the listener on what is left and checks:

* the photos are unchanged;
* every training the history lists reaches done, failed or stopped after the restart, and none stays queued or
  running with nothing behind it;
* a training acknowledged done is still done, and every done training's model answers a prediction;
* the device is free: a new training starts and finishes.

Every round trains (or inspects with) a model, so the full sweep takes hours: the regular suite runs a short sample
(the same seed, 8 write boundaries and 4 random times) and checks it has no violation; ``MV_FAULT_FULL=1`` runs the
sweep the acceptance ledger records, with its counts.
"""
from backend.tests import fault_harness as h

SEED = 20261217
TERMINAL = ("done", "failed", "stopped")


def predicts(client, headers, project, model):
    from backend.tests.test_api_v2 import png

    response = client.post(f"/api/v2/projects/{project}/models/{model}/predict", headers=headers,
                           files={"file": ("probe.png", png(dot=1234), "image/png")})
    return response.status_code == 200 and response.json().get("prediction") in ("OK", "NG")


def settle(client, headers, project, timeout=240):
    """The history after every listed training reached a terminal state (or the deadline passed)."""
    import time

    deadline = time.monotonic() + timeout
    while True:
        runs = client.get(f"/api/v2/projects/{project}/trainings", headers=headers).json()["items"]
        if all(run["state"] in TERMINAL for run in runs) or time.monotonic() > deadline:
            return runs
        time.sleep(0.2)


class Training:
    timeout = 600
    every_boundary = 300

    def prepare(self, client, headers, work):
        project = h.create_project(client, headers, "학습 절단")
        h.import_photos(client, headers, project, {"OK": 6, "NG": 6})
        rows = h.photo_rows(client, headers, project)
        return {"project": project, "photos": {pid: [row["label"], row["revision"]] for pid, row in rows.items()}}

    def operate(self, client, headers, ctx, ack):
        project = ctx["project"]
        started = client.post(f"/api/v2/projects/{project}/training", headers=headers, json={"speed": "fast"})
        assert started.status_code == 202, started.text
        job = ctx["job"] = started.json()["id"]
        ack({"accepted": job})
        view = h.wait_job(client, headers, project, job, timeout=300)
        assert view["state"] == "done", view
        ack({"done": job})

    def check(self, client, headers, ctx, acks, work):
        project = ctx["project"]
        problems = []
        rows = h.photo_rows(client, headers, project)
        if {pid: [row["label"], row["revision"]] for pid, row in rows.items()} != ctx["photos"]:
            problems.append("photos: the catalogue changed")
        runs = settle(client, headers, project)
        states = {run["id"]: run["state"] for run in runs}
        for job, state in states.items():
            if state not in TERMINAL:
                problems.append(f"stuck: training {job} reads {state} after the restart")
            elif state == "done" and not predicts(client, headers, project, job):
                problems.append(f"model: done training {job} does not predict")
        accepted = next((a["accepted"] for a in acks if "accepted" in a), None)
        if accepted and accepted not in states:
            problems.append(f"lost: accepted training {accepted} is not in the history")
        if any("done" in a for a in acks) and states.get(accepted) != "done":
            problems.append(f"lost: training acknowledged done reads {states.get(accepted)}")
        again = client.post(f"/api/v2/projects/{project}/training", headers=headers, json={"speed": "fast"})
        if again.status_code != 202:
            problems.append(f"device: a new training is refused {again.status_code} {again.text[:200]}")
        else:
            view = h.wait_job(client, headers, project, again.json()["id"], timeout=300)
            if view["state"] != "done":
                problems.append(f"device: a new training ends {view['state']} {str(view.get('error'))[:200]}")
        return problems


SCENARIO = Training()


def test_power_cut_during_training_leaves_a_truthful_history_and_a_free_device(tmp_path):
    summary = h.sweep(tmp_path, f"{__name__}:SCENARIO", points=200, seed=SEED, timeout=14400,
                      short=(12, 8))
    assert summary["calibration"] == [], summary
    assert summary["violation_rounds"] == 0, summary
    if summary["points"] >= 200:  # the full sweep (MV_FAULT_FULL=1): the cuts land across the whole run
        assert summary["acks"] == [0, 1, 2], summary
        assert summary["killed"] >= 150 and summary["completed"] >= 1, summary
