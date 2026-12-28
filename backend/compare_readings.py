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

from backend.kept_line_photos import kept_photo
from backend.upgrade_comparison import DAMAGED, CheckNotDone, ask


PREDICTION_FIELDS = (
    "verdict", "verdictAtThreshold", "prediction", "confidence", "score",
    "boxes", "regions", "text", "readings", "processingError",
)


def readonly(path):
    return closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True))


def saved_photos(project):
    """(record, photo, stored answer, model, original) of every record. Without a stored answer where the record or the
    ledger that has it cannot be read: that one is named, and the rest is read."""
    v2 = project / "v2"
    for folder in sorted((v2 / "inspections").glob("[!.]*")):
        if not re.fullmatch("[a-f0-9]{32}", folder.name) or folder.is_symlink():
            continue
        db_path = folder / "run.sqlite"
        if not db_path.is_file() or db_path.is_symlink():
            continue
        try:
            with readonly(db_path) as db:
                db.text_factory = bytes     # a text that is none would end the reading of the whole ledger
                spec, = db.execute("select spec from run").fetchone()
                model = json.loads(spec).get("modelId")
                for pid, name, raw, decision in db.execute(
                    "select id,name,result,decision from photos where result is not null order by id"
                ):
                    record, name = f"{folder.name}/{pid}", (name or b"").decode("utf-8", "replace")
                    try:
                        recorded = dict(json.loads(raw), decision=decision.decode() if decision is not None else None)
                    except (ValueError, TypeError):
                        yield record, name, None, model, None
                        continue
                    source = folder / str(pid)
                    try:
                        data = source.read_bytes() if source.is_file() and not source.is_symlink() else None
                    except OSError:
                        data = None
                    yield record, name, recorded, model, data
        except DAMAGED:
            yield folder.name, None, None, None, None

    db_path = v2 / "line-decisions.sqlite"
    if not db_path.is_file() or db_path.is_symlink():
        return
    try:
        with readonly(db_path) as db:
            # Preserve unreadable records for the report. Leave the ledger path as text for kept_photo.
            for identifier, row in db.execute("select cast(id as blob),cast(body as blob) from decisions order by at,id"):
                try:
                    entry = json.loads(row)
                    if entry.get("runId"):
                        continue
                    image = kept_photo(db, entry.get("photoHash"))
                    recorded = {"verdict": entry.get("modelVerdict"), "decision": entry.get("verdict")}
                    found = entry["decisionId"], entry["name"], recorded, entry.get("modelId"), image
                except DAMAGED:
                    found = (identifier.decode("utf-8", "replace") if isinstance(identifier, bytes) else str(identifier),
                             None, None, None, None)
                yield found
    except DAMAGED:
        yield db_path.name, None, None, None, None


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
                    recordedModelId=(recorded or {}).get("modelId") or recorded_model,
                    recordedDecision=(recorded or {}).get("decision"))
        if recorded is None:
            outcome = {"unavailable": "record_unreadable"}
        elif image is None:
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
        # As in the comparison of an upgrade: nothing the records ask for is carried out in a folder outside the copy.
        os.environ["MODU_UPGRADE_COMPARISON"] = "1"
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

        def predict(name, image):
            response, body = ask(client, "POST", args.project, f"/models/{args.model}/predict", files={"file": (name, image)})
            if not response.is_success:
                return {"requestError": body.get("code") or str(response.status_code)}
            if body.get("boxes"):
                body["confidence"] = max(box["confidence"] for box in body["boxes"])
            return body

        # Do not start the app lifespan or any background input and delivery jobs.
        try:
            # A backup of an earlier release is first brought up to date with the rules of this one. That is done before
            # the records are read: it writes them, and an open reading would hold it up. The list of photos needs no model.
            response, _ = ask(client, "GET", args.project, "/photos?limit=1")
            if not response.is_success:
                raise CheckNotDone(f"프로젝트를 열지 못했습니다({response.status_code}).")
            emit({"summary": replay(project, args.model, predict, emit)})
        except CheckNotDone as exc:
            parser.exit(1, f"사진을 다시 판독하지 못했습니다. {exc} 비교를 마치지 못했습니다.\n")
        finally:
            client.close()


if __name__ == "__main__":
    main()
