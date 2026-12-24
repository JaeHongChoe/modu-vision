"""Store the boxes a trained detection model proposed, without training one.

Arguments: projects folder, project id, model id, JSON ``{photo id: [box, ...]}``. A box has cls, x, y, w, h, score and
certainty in pixels of the photo. The rows are those that ``prelabel.propose`` writes, so every later step (reading,
accepting, refusing, confirming) is the product's own. Prints the job id.
"""
import json
import sys
import uuid

from backend.api.v2 import prelabel, photo_pages, store

from .evaluation_charts_fixture import project_of


def propose(project_dir, project_id, model, wanted):
    project = project_of(project_dir, project_id)
    jid = "prelabel_" + uuid.uuid4().hex
    state = store.read_state(project)
    targets = {pid: state["photos"][pid]["sha256"] for pid in wanted}
    counters = dict(shown=0, accepted=0, edited=0, rejected=0, added=0, activeMs=0)
    pending = {"jobs": {}}
    store.add_job(pending, jid, "prelabel", modelId=model, budget=3, modelVersion="fixture", targets=targets,
                  last_state="done", stage="done", completedPhotos=len(targets), totalPhotos=len(targets),
                  createdAt=prelabel.now(), finishedAt=prelabel.now(), created_by=None, calibration=None)
    with store.project_lock(project), prelabel.connection(project) as db:
        photo_pages.insert_jobs(db, pending["jobs"])
        for pid, boxes in wanted.items():
            batch = dict(jobId=jid, photoId=pid, photoVersion=targets[pid], modelId=model, modelVersion="fixture",
                         calibrationId="fixture", budget=3, threshold=.01, certainThreshold=.4,
                         createdAt=prelabel.now(), confirmedAt=None, confirmedBy=None, warnings=[], truncated=False,
                         counters=counters,
                         proposals=[dict(box, id=f"{jid}-{n}", status="pending") for n, box in enumerate(boxes)])
            db.execute("INSERT INTO prelabel_batches VALUES(?,?,?)", (jid, pid, json.dumps(batch)))
    return jid


if __name__ == "__main__":
    print(propose(sys.argv[1], sys.argv[2], sys.argv[3], json.loads(sys.argv[4])))
