"""Replay saved inspections through the current inference code on a restored copy."""

import argparse
from collections import Counter
from contextlib import closing, redirect_stdout
import json
import os
from pathlib import Path
import re
import sqlite3
import sys
from tempfile import TemporaryDirectory


PREDICTION_FIELDS = (
    "verdict", "verdictAtThreshold", "prediction", "confidence", "score",
    "boxes", "regions", "text", "readings", "processingError",
)


def readonly(path):
    return closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True))


def saved_photos(project):
    v2 = project / "v2"
    for folder in sorted((v2 / "inspections").glob("[!.]*")):
        if not re.fullmatch("[a-f0-9]{32}", folder.name) or folder.is_symlink():
            continue
        db_path = folder / "run.sqlite"
        if not db_path.is_file() or db_path.is_symlink():
            continue
        with readonly(db_path) as db:
            spec, = db.execute("select spec from run").fetchone()
            model = json.loads(spec).get("modelId")
            for pid, name, raw, decision in db.execute(
                "select id,name,result,decision from photos where result is not null order by id"
            ):
                source = folder / str(pid)
                data = source.read_bytes() if source.is_file() and not source.is_symlink() else None
                yield f"{folder.name}/{pid}", name, dict(json.loads(raw), decision=decision), model, data

    db_path = v2 / "line-decisions.sqlite"
    if not db_path.is_file() or db_path.is_symlink():
        return
    from backend.api.v2 import record_recovery

    with readonly(db_path) as db:
        record_recovery.as_text(db, v2)
        has_images = db.execute("select 1 from sqlite_master where name='field_images'").fetchone()
        for identifier, row in db.execute("select id,body from decisions order by at,id"):
            entry = record_recovery.readable(row)
            if entry is None:   # one damaged row: named, and the others are compared
                yield identifier, "", None, None, None
                continue
            if entry.get("runId"):
                continue
            image = db.execute("select data from field_images where digest=?", (entry.get("photoHash"),)
                               ).fetchone() if has_images else None
            recorded = {"verdict": entry.get("modelVerdict"), "decision": entry.get("verdict")}
            yield entry["decisionId"], entry["name"], recorded, entry.get("modelId"), image[0] if image else None


def changes(recorded, current):
    return {key: {"recorded": recorded.get(key), "current": current.get(key)}
            for key in PREDICTION_FIELDS
            if (key in recorded or key in ("verdict", "processingError"))
            and recorded.get(key) != current.get(key)}


def replay(project, model, predict, output):
    counts = Counter(compared=0, changed=0, unavailable=0)
    for identifier, name, recorded, recorded_model, image in saved_photos(project):
        if recorded is None:
            counts["unavailable"] += 1
            output(dict(record=identifier, unavailable="record_unreadable"))
            continue
        item = dict(record=identifier, photo=name, modelId=model,
                    recordedModelId=recorded.get("modelId") or recorded_model,
                    recordedDecision=recorded.get("decision"))
        if image is None:
            outcome = {"unavailable": "original_unavailable"}
        else:
            current = predict(name, image)
            if "requestError" in current:
                outcome = {"unavailable": current["requestError"]}
            else:
                counts["compared"] += 1
                outcome = {"changes": changes(recorded, current)}
                if not outcome["changes"]:
                    continue
        counts["changed" if "changes" in outcome else "unavailable"] += 1
        output(dict(item, **outcome))
    return dict(counts)


def main():
    parser = argparse.ArgumentParser(description="백업 사본의 사진을 현재 판독 코드와 모델로 다시 판독합니다.")
    parser.add_argument("project", help="프로젝트 ID")
    parser.add_argument("archive", type=Path, help="검증된 팀 백업 파일")
    parser.add_argument("--model", required=True, help="다시 판독할 모델 ID")
    args = parser.parse_args()
    if not re.fullmatch(r"[a-f0-9]{8}", args.project) or not re.fullmatch(r"[A-Za-z0-9_-]+", args.model):
        parser.error("프로젝트 ID와 모델 ID를 확인하십시오.")
    from backend.team_restore import restore

    def emit(value):
        print(json.dumps(value, ensure_ascii=False, allow_nan=False))

    with TemporaryDirectory(prefix="modu-compare-") as temporary:
        data = Path(temporary) / "data"
        for variable, folder in (
            ("VISION_AI_STUDIO_USER_DATA_DIR", "state"),
            ("MODU_FLOW_TEMPLATE_DIR", "flows"),
            ("MODU_SPLIT_MANIFEST_DIR", "splits"),
            ("MODU_THUMBNAIL_CACHE_DIR", "thumbs"),
            ("XDG_CACHE_HOME", "cache"),
            ("VISION_RESOURCE_LEASE_DB", "state/resource_leases.sqlite3"),
            ("PRETRAINED_WEIGHTS_CACHE_DIR", "state/getitune-weights"),
            ("MV_DATA", "."),
        ):
            os.environ[variable] = str(data / folder)
        # The restore inventory itself imports API modules. Bind their global
        # stores before restoring, so model recovery reads the temporary data.
        with redirect_stdout(sys.stderr):
            restore(data, args.archive.resolve())
        ocr = data / "weights" / "ppocr-v5-ko"
        if ocr.is_dir():
            os.environ["MODU_OCR_WEIGHTS"] = str(ocr)

        from fastapi.testclient import TestClient
        from backend.api.routes_training import training_job_manager
        from backend.engine.local_training_worker import recover_local_jobs
        from backend.main import create_app

        projects = data / "projects"
        project = next((path.parent for path in projects.glob("*/project.json")
                        if json.loads(path.read_text(encoding="utf-8"))["id"] == args.project), None)
        if project is None:
            parser.error("백업에 해당 프로젝트가 없습니다.")
        app = create_app(project_dir=str(projects))
        app.state.device_preference = "cpu"
        # Register the selected completed model's restored journal without
        # starting the app's input workers or webhook dispatcher.
        recover_local_jobs(training_job_manager, job_id=args.model)
        client = TestClient(app, headers={"X-Vision-Token": app.state.api_token})
        endpoint = f"/api/v2/projects/{args.project}/models/{args.model}/predict"

        def predict(name, image):
            response = client.post(endpoint, files={"file": (name, image)})
            body = response.json()
            if not response.is_success:
                return {"requestError": body.get("code") or str(response.status_code)}
            if body.get("boxes"):
                body["confidence"] = max(box["confidence"] for box in body["boxes"])
            return body

        # Do not start the app lifespan or any background input and delivery jobs.
        try:
            emit({"summary": replay(project, args.model, predict, emit)})
        finally:
            client.close()


if __name__ == "__main__":
    main()
