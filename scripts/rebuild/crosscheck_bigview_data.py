"""Synthetic data for crosscheck-bigview. Run as a module with the HTTP suite's temporary projects folder."""
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from importlib import import_module
from io import BytesIO
import json
import os
from pathlib import Path
import sys
from uuid import uuid4


def names():
    return ["가" * 64, ("긴 이름 " * 13)[:64], "9" * 64, *(s.ljust(64, "나") for s in ('%', '"', '<b>', '=', '-')),
            "끝" * 63 + ".", "판" * 63 + "갑", "판" * 63 + "을"]


def picture(i):
    from PIL import Image

    image = Image.new("RGB", (64, 64), (i % 256, i // 256 % 256, 64 + i // 65536))
    image.putpixel((i % 64, i // 64 % 64), (255, 255, 255))
    stream = BytesIO()
    image.save(stream, "PNG")
    return stream.getvalue()


def dataset(project, count=100000):
    from PIL import Image
    from backend.api.v2 import store

    folder = store.photos_dir(project)
    folder.mkdir(parents=True, exist_ok=True)
    labels = names() + [f"종류{j}" for j in range(12, 61)]
    special = [("L", 20000, 4000), ("RGB", 8, 8), ("RGB", 64, 1), ("RGB", 80, 40),
               ("I;16", 64, 64), ("RGBA", 64, 64), ("CMYK", 64, 64), ("L", 1000, 800)]
    with store.transaction(project) as state:
        state["labels"] = labels
        for i in range(count):
            key = f"p_{i:032x}"
            file = f"image-{i:06d}.png"
            w = h = 64
            if i < len(special):
                mode, w, h = special[i]
                img = Image.new(mode, (w, h), {"RGBA": (90, 10, 80, 100), "I;16": 30000}.get(mode, 90))
                img.paste(0, (0, 0, max(1, w // 4), max(1, h // 2)))
                exif = Image.Exif()
                if i == 3:
                    exif[274] = 6
                    w, h = h, w
                if i in (3, 6):
                    file = file.replace(".png", ".jpg")
                img.save(folder / file, exif=exif)
                data = (folder / file).read_bytes()
            else:
                data = picture(i)
                (folder / file).write_bytes(data)
            boxes = [dict(id=f"b{j}", x=j % 25 * 40, y=j // 25 * 40, w=20, h=20, cls=labels[j % 60])
                     for j in range(500)] if i == 7 else []
            state["photos"][key] = dict(id=key, file=file, name=file, width=w, height=h, label=None, boxes=boxes,
                                         reviewed=bool(boxes), added_at=1760000000 + i, sha256=sha256(data).hexdigest(),
                                         revision=0)


def inspection_rows(project, model, start, n, offset=0, *, old_pass=False):
    from backend.api.v2 import carried, decision_records, inspection, inspection_counts
    from backend.engine.job_store import ledger

    pid, run = project["id"], uuid4().hex
    root = inspection.home(project) / run
    root.mkdir(parents=True)
    spec = dict(projectId=pid, task="classification", modelId=model, folder=names()[offset % 11],
                mode="inspection", createdAt=start.isoformat(), policy={"normalLabel": "OK", "reviewThreshold": .6})
    with inspection.connection(root) as db:
        db.execute("create table run(spec text)")
        db.execute("insert into run values(?)", (json.dumps(spec),))
        db.execute("create table photos(id integer primary key,name text,result text,decision text,reviewer text,reviewedAt text)")
        inspection_counts.initialize(db)
        decision_records.attach(db, root.parent.parent)
        db.commit()
        db.execute("begin immediate")
        for i in range(1, n + 1):
            data = picture(100000 + i + offset * 10000)
            (root / str(i)).write_bytes(data)
            name = names()[i - 1] + ".png" if i <= 11 else f"photo-{i:05d}.png"
            verdict = "REVIEW" if i <= 300 or i > 9980 else "NG" if i <= 500 else "OK"
            if old_pass:
                verdict = "OK"
            result = dict(verdict=verdict, prediction="OK" if verdict == "OK" else "NG",
                          confidence=.55 if verdict == "REVIEW" else .99, width=64, height=64)
            if i > 9980 or (n == 21 and i == 21):
                result.update(processingError="processing_failed", reason="processing_failed", prediction=None)
            db.execute("insert into photos values(?,?,?,NULL,NULL,NULL)", (i, name, json.dumps(result)))
            entry = decision_records.derive(db, root, pid, spec, i)
            entry.update(time=(start + timedelta(milliseconds=i)).isoformat(), photoHash=sha256(data).hexdigest())
            decision_records.save(db, entry)
        carried.mark_schema(db)
        carried.sync(db, root, force=True)
    book = ledger()
    ref = book.submit(dict(workspace_id="local", project_id=pid, actor_id="test", mode="local"),
                      project["project_dir"], "inspection", {}, job_id=run)
    book.transition(run, ref.revision, "complete")
    return run


def seed(directory, kind="scale"):
    root = Path(directory).resolve().parent
    assert root.name.startswith(("mv-web-http-", "mv-opened-")) and Path(directory).name == "projects"
    os.environ.update(VISION_AI_STUDIO_USER_DATA_DIR=str(root / "data"), MODU_FLOW_TEMPLATE_DIR=str(root / "flow"),
                      MODU_SPLIT_MANIFEST_DIR=str(root / "splits"), MODU_THUMBNAIL_CACHE_DIR=str(root / "thumb"),
                      CUDA_VISIBLE_DEVICES="")
    os.environ.pop("VISION_RESOURCE_LEASE_DB", None)
    from fastapi.testclient import TestClient
    from backend.main import create_app
    from backend.api.v2 import store
    from backend.tests.model_fixture import write_model
    from backend.tests.test_api_v2 import create
    from backend.tests.test_operating_model import mark_designated

    charts = import_module("web.e2e-http.evaluation_charts_fixture")
    model = charts.MODEL
    app = create_app(project_dir=directory)
    api = TestClient(app, headers={"X-Vision-Token": app.state.api_token})
    try:
        if kind in ("photos", "examples"):
            data = create(api, names()[9], "detection")
            dataset(charts.project_of(directory, data), 8 if kind == "examples" else 100000)
            return dict(data=data)
        pid = charts.classification(api, directory)
        project = charts.project_of(directory, pid)
        mark_designated(directory, pid, model)
        start = datetime.now(timezone.utc) - timedelta(minutes=1)
        result = dict(project=pid, model=model)
        if kind in ("scale", "models"):
            from backend.engine.job_store import ledger

            book = ledger()
            with store.transaction(project) as state:
                for i in range(29):
                    key = f"job_large_{i:02d}"
                    write_model(Path(project["models_dir"]) / key, classes=["NG", "OK"])
                    store.add_job(state, key, "training", last_state="done")
                    actor = dict(workspace_id="local", project_id=pid, actor_id="test", mode="local")
                    ref = book.submit(actor, project["project_dir"], "training", {}, job_id=key)
                    book.transition(key, ref.revision, "complete")
            if kind == "models":
                return result
            result["run"] = inspection_rows(project, model, start, 10000)
            for i in range(1, 301):
                inspection_rows(project, model, start - timedelta(hours=i), 1, i)
            for i in range(198):
                create(api, f"목록 {i:03d}")
            result["data"] = create(api, names()[9], "detection")
            dataset(charts.project_of(directory, result["data"]))
        elif kind == "old":
            result["run"] = inspection_rows(project, model, start, 1, old_pass=True)
        elif kind == "clock":
            from zoneinfo import ZoneInfo

            zone = ZoneInfo(os.environ["MV_TIMEZONE"])
            day = datetime(2026, 3, 8, tzinfo=zone)
            for i, minutes in enumerate((-1, 0, 119, 181, 1439, 1440, -6 * 1440)):
                at = (day + timedelta(minutes=minutes)).astimezone(timezone.utc)
                run = inspection_rows(project, model, at, i + 1, i)
                if i == 4:
                    result["run"] = run
        elif kind == "keys":
            result["run"] = inspection_rows(project, model, start, 21)
        else:
            raise ValueError(kind)
    finally:
        api.close()
    return result


def clock_server():
    """Only the three daily queries see a different now. No stored answer is changed."""
    import runpy
    import_module("backend.main")  # Load the API in its usual order.
    from backend.api.v2 import decision_records, drift, operation_trends

    clock = Path(os.environ["MV_RECEIVER_DIR"]) / "site-clock"
    clock.with_suffix(".enabled").touch()

    class SiteClock(datetime):
        @classmethod
        def now(cls, tz=None):
            try:
                now = clock.read_text(encoding="utf-8").strip()
            except FileNotFoundError:
                return super().now(tz)
            return cls.fromisoformat(now).astimezone(tz)

    for module in (decision_records, drift, operation_trends):
        module.datetime = SiteClock
    sys.argv = [sys.argv[0], *sys.argv[2:]]
    runpy.run_module("web.e2e-http.receiver_backend", run_name="__main__")


if __name__ == "__main__":
    if sys.argv[1] == "serve-clock":
        clock_server()
    else:
        print(json.dumps(seed(*sys.argv[1:])), flush=True)
