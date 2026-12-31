"""One project whose recorded times are all one fixed instant, and the server that shows it (site-time.spec.ts).

``seed <projects>`` writes a designated model, an inspection with one confirmed and one waiting photo and the
designation, all recorded at AT, and prints the ids. Any other arguments start the backend with them.
"""
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sys
import uuid

from fastapi.testclient import TestClient

from .evaluation_fixture import MODEL, allow_saved_model

AT = datetime(2026, 12, 23, 21, 8, tzinfo=timezone.utc)


def seed(project_dir):
    from backend.api.v2 import designation, display_names, inspection, photo_pages, store
    from backend.engine.job_store import ledger
    from backend.main import create_app
    from backend.tests.test_operating_model import mark_designated

    from .evaluation_charts_fixture import classification, project_of

    app = create_app(project_dir=project_dir)
    api = TestClient(app, headers={"X-Vision-Token": app.state.api_token})
    try:
        pid = classification(api, project_dir)
    finally:
        api.close()
    project, at = project_of(project_dir, pid), AT.isoformat()
    with store.transaction(project) as state:
        state["jobs"][MODEL]["created_at"] = AT.timestamp()
    mark_designated(project_dir, pid, MODEL)
    with photo_pages.connection(project) as db:
        meta, _ = photo_pages.metadata(db)
        meta[designation.HISTORY][-1]["at"] = at
        db.execute("UPDATE meta SET body=? WHERE id=1", (json.dumps(meta),))
    # The day a project was made is a place of batch 2; its record is a file of the project folder.
    record = Path(project["project_dir"]) / "project.json"
    if record.is_file():
        body = json.loads(record.read_text(encoding="utf-8"))
        body["created_at"] = at
        record.write_text(json.dumps(body, ensure_ascii=False), encoding="utf-8")

    run_id = uuid.uuid4().hex
    root = inspection.home(project) / run_id
    root.mkdir(parents=True)
    spec = dict(modelId=MODEL, folder="라인 입고", mode="inspection", createdAt=at,
                policy={"normalLabel": "OK", "reviewThreshold": .6, "modelCreatedAt": at})
    spec["modelDisplayName"] = "빠른 분류 · " + display_names.local_timestamp(AT)
    spec["displayName"] = display_names.run_name(spec)
    with inspection.connection(root) as db:
        db.execute("create table run(spec text)")
        db.execute("insert into run values(?)", (json.dumps(spec),))
        db.execute("create table photos(id integer primary key,name text,result text,decision text,reviewer text,reviewedAt text)")
        held = json.dumps(dict(verdict="REVIEW", prediction="NG", confidence=.55))
        db.execute("insert into photos values(1,'a.png',?,'OK','inspector',?)", (held, at))
        db.execute("insert into photos values(2,'b.png',?,NULL,NULL,NULL)", (held,))
    book = ledger()
    ref = book.submit(dict(workspace_id="local", project_id=pid, actor_id="test", mode="local"),
                      project["project_dir"], "inspection", {}, job_id=run_id)
    book.transition(run_id, ref.revision, "complete")
    return dict(project=pid, run=run_id, model=MODEL)


if __name__ == "__main__":
    from backend.tests.steady_disk.sitecustomize import install

    install()
    if sys.argv[1] == "seed":
        print(json.dumps(seed(sys.argv[2])))
        sys.stdout.flush()
        os._exit(0)  # nothing of the seeding process may outlive it: the server opens the same folder next
    from backend import main as server

    allow_saved_model()
    server.main()
