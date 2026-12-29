"""Human-confirmed OCR labels, frozen crop snapshots and isolated recognizer training."""

import csv
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import threading
import time
from contextvars import copy_context
import uuid

from fastapi import APIRouter, Request
from PIL import Image, ImageOps
from pydantic import BaseModel, Field

from backend.assistant.catalogue import policy
from backend.engine.ocr_calibration import calibrate
from backend.engine import ocr_runtime
from backend.engine.process_isolation import session_isolation
from . import ocr_family as family, routes, store
from .errors import ApiV2Error
from .response_models import JobResponse, json_response

router = APIRouter()
BASE = "/projects/{project_id}/models/{model_id}/ocr"


class CsvImport(family.Strict):
    csv: str = Field(min_length=1, max_length=2_000_000)


class TranscriptImportResponse(BaseModel):
    draftPhotos: int


@router.post(BASE + "/transcripts/import", responses=json_response(TranscriptImportResponse),
             openapi_extra=policy("write", CsvImport))
def import_csv(project_id: str, model_id: str, request: Request, body: CsvImport):
    project = routes._project(request)
    with store.transaction(project) as state:
        routes._model(request, project, model_id, kind="ocr")
        if project["task"] != "text_reading":
            raise ApiV2Error(422, "wrong_task", "문자 읽기 프로젝트를 선택하십시오.")
        count = len(family.read(project, model_id)["regions"])
        reader = csv.DictReader(
            io.StringIO(body.csv.lstrip("\ufeff"), newline=""), strict=True
        )
        grouped = {}
        try:
            if reader.fieldnames != ["photoId", "region", "text", "revision"]:
                raise ApiV2Error(
                    422, "invalid_csv", "photoId,region,text,revision 열이 필요합니다."
                )
            for row in reader:
                pid, idx, text, rev = (
                    row["photoId"],
                    int(row["region"]) - 1,
                    row["text"],
                    int(row["revision"]),
                )
                record = grouped.setdefault(pid, {})
                if (
                    None in row
                    or idx in record
                    or not 0 <= idx < count
                    or not 0 < len(text) <= 256
                ):
                    raise ValueError
                record[idx] = (text, rev)
            if not grouped:
                raise ValueError
            for pid, rows in grouped.items():
                if len(rows) != count:
                    raise ValueError
                photo = routes._photo(project, state, pid)
                record = photo.setdefault("ocrTranscripts", {}).setdefault(
                    model_id, dict(revision=0, draft=None, accepted=None)
                )
                if any(rev != record["revision"] for _, rev in rows.values()):
                    raise ApiV2Error(
                        409, "revision_conflict", "최신 전사를 다시 여십시오."
                    )
                record.update(
                    draft=[rows[i][0] for i in range(count)],
                    revision=record["revision"] + 1,
                )
        except (csv.Error, ValueError, TypeError) as exc:
            raise ApiV2Error(
                422, "invalid_csv", "각 사진의 모든 영역과 수정 번호를 확인하십시오."
            ) from exc
    return dict(draftPhotos=len(grouped))


def accepted(project, model, state):
    seen = {}
    for photo in state["photos"].values():
        texts = photo.get("ocrTranscripts", {}).get(model, {}).get("accepted")
        if texts is None:
            continue
        key = photo["sha256"]
        if key in seen and seen[key][1] != texts:
            raise ApiV2Error(
                409, "conflicting_truth", "같은 사진의 확정 전사가 다릅니다."
            )
        seen[key] = (photo, texts)
    return sorted(seen.items())


def partition(key):
    slot = int(key[:8], 16) % 10
    return (
        "train"
        if slot < 6
        else "fit"
        if slot == 6
        else "audit"
        if slot == 7
        else "test"
    )


def save(project, recipe, root, model, stop):
    (root / "recipe.json").write_text(
        json.dumps(recipe, ensure_ascii=False), encoding="utf-8"
    )
    (root / "model_meta.json").write_text(
        json.dumps(dict(recipe=family.ENGINE, task="text_reading")), encoding="utf-8"
    )
    with store.edit_job(project,model) as entry:
        if stop.is_set():
            raise InterruptedError
        entry.update(last_state="done", stage="done")
    return dict(modelId=model, **recipe)


class Tune(family.Strict):
    epochs: int = Field(10, ge=1, le=30)


_running = {}


def recover(project, model):
    from . import training_preparation
    with store.project_lock(project):
        entry = store.job_entry(project, model)
        if (
            entry["last_state"] in ("running", "queued", "stopping")
            and model not in _running
            and not (entry["last_state"] == "stopping" and entry.get("cancelOwner") == training_preparation.INSTANCE)
        ):
            with store.edit_job(project,model) as entry:
                entry.update(last_state="failed", error="학습 서버가 중단되었습니다.")


def status(project, model):
    with store.project_lock(project):
        entry = store.job_entry(project, model)
        return dict(
            id=model,
            projectId=project["id"],
            kind="training", modelKind="ocr",
            state=entry["last_state"],
            stage=entry["last_state"],
            **({"cancel": entry["cancel"]} if "cancel" in entry else {}),
            error=entry.get("error"), manifestDigest=entry.get("manifestDigest"), inputReference=entry.get("inputReference"),
        )


def cancel(project, model):
    from .training_preparation import stop_request
    with store.project_lock(project):
        view = status(project, model)
        if view["state"] not in ("running", "queued", "stopping"):
            raise ApiV2Error(409, "job_finished", "이미 끝난 작업입니다.")
        _running[model].set()
        with store.edit_job(project,model) as entry:
            entry.update(stop_request())
        return status(project, model)


def run_worker(cmd, stop):
    from backend.engine.training_exit import missing_from_log
    with tempfile.TemporaryFile() as errors, subprocess.Popen(
        cmd,
        cwd=Path(__file__).resolve().parents[3],
        env={**os.environ, "CUDA_VISIBLE_DEVICES": ""},
        stdout=subprocess.DEVNULL,
        stderr=errors,
        **session_isolation(),
    ) as proc:
        deadline = time.monotonic() + 3600
        while proc.poll() is None:
            if stop.wait(0.25) or time.monotonic() > deadline:
                proc.kill()
                proc.wait()
                if stop.is_set():
                    raise InterruptedError
                raise TimeoutError
        if proc.returncode:
            if proc.returncode == 1 and (message := missing_from_log(errors)):
                raise ApiV2Error(409, "training_package_missing", message)
            raise subprocess.CalledProcessError(proc.returncode, cmd)


@router.post(
    BASE + "/fine-tune", status_code=202, responses=json_response(JobResponse, 202),
    openapi_extra=policy("compute", Tune)
)
def fine_tune(project_id: str, model_id: str, request: Request, body: Tune):
    project = routes._project(request)
    from . import one_press
    return one_press.project_job(
        request, project, "ocr-tune", [model_id, body.model_dump(mode="json")],
        lambda fields: _start_tune(project, model_id, request, body, fields),
        lambda jid, entry: routes._job_view(request, project, jid, entry))


def _start_tune(project, model_id, request, body, fields):
    routes._model(request, project, model_id, kind="ocr")
    if project["task"] != "text_reading":
        raise ApiV2Error(422, "wrong_task", "문자 읽기 프로젝트를 선택하십시오.")
    recipe = family.read(project, model_id)
    python = family.training_engine()
    if not python:
        raise ApiV2Error(409, "ocr_engine_unavailable", "OCR 학습 환경을 설치하십시오.")
    if (
        recipe.get("automatic")
        or recipe.get("recognizer", "mobile") != "mobile"
        or recipe.get("digest")
    ):
        raise ApiV2Error(
            422,
            "unsupported_reader",
            "고정 영역의 한국어 사전학습 모델을 선택하십시오.",
        )
    model = "job_ocr_" + uuid.uuid4().hex
    stop = threading.Event()

    from . import model_manifests, photo_pages, training_preparation
    def prepare(jid,state):
        selected = {key for key,_ in accepted(project,model_id,state)} - set(recipe.get("calibrationPhotos",[]))
        photos = {pid:dict(p,split=partition(p["sha256"])) for pid,p in state["photos"].items()
                  if p["sha256"] in selected and p.get("ocrTranscripts",{}).get(model_id,{}).get("accepted") is not None}
        digest = model_manifests.freeze(project,dict(state,photos=photos),
                                        {"parent":model_id,"recipe":recipe,**body.model_dump()},edit_baseline=state["photos"])
        with store.edit_job(project,jid) as entry:
            if entry["last_state"] == "stopping":
                raise InterruptedError
            entry.pop("preparing")
            entry.update(manifestDigest=digest,last_state="running")
            _running[jid] = stop
        try:
            train(project,model_id,body,jid,recipe,python,stop)
        finally:
            with store.project_lock(project):
                _running.pop(jid,None)

    from backend.member_allowances import thread_slot
    with store.project_lock(project), photo_pages.connection(project) as db:
        routes._refuse_while_busy(request,project,"새로 학습")
        with thread_slot() as wrap:
            return training_preparation.dispatch(request,project,db,model,prepare,wrap=wrap,ocr=True,ocrTune=True,parent=model_id, **fields)


def train(project, model_id, body, model, recipe, python, stop):
    root = Path(project["models_dir"]) / model
    root.mkdir()
    try:
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            rows, manifest = [], []
            groups = {"fit": [], "audit": []}
            from . import model_manifests
            confirmed = accepted(project, model_id, model_manifests.model_state(project, model))
            model_manifests.prove_originals(project, [photo for _, (photo, _) in confirmed])
            for key, (photo, texts) in confirmed:
                if stop.is_set():
                    raise InterruptedError
                if key in recipe.get("calibrationPhotos", []):
                    continue
                split = partition(key)
                source = model_manifests.object_path(project, key)
                manifest.append([key, texts, split])
                if split in groups:
                    path = work / (key + ".img")
                    shutil.copyfile(source, path)
                    groups[split].append((path, texts))
                    continue
                with Image.open(source) as raw:
                    im = ImageOps.exif_transpose(raw).convert("RGB")
                    if list(im.size) != recipe["size"]:
                        raise ApiV2Error(
                            422, "invalid_size", "참조 사진 크기와 일치해야 합니다."
                        )
                    for i, (region, text) in enumerate(
                        zip(recipe["regions"], texts, strict=True)
                    ):
                        path = work / f"{key}-{i}.png"
                        im.crop(region["box"]).save(path)
                        rows.append(dict(path=str(path), text=text, split=split,
                                         policyVersion=recipe.get("policyVersion"), rule=region["rule"]))
            if len(rows) > 4096:
                raise ApiV2Error(
                    422, "too_many_crops", "한 번에 학습할 영역은 4096개까지입니다."
                )
            if {r["split"] for r in rows} != {"train", "test"} or not all(
                groups.values()
            ):
                raise ApiV2Error(
                    422,
                    "insufficient_split",
                    "사진 해시로 나눈 학습·보정·검증·시험 그룹 모두에 확정 전사가 필요합니다.",
                )
            (work / "samples.json").write_text(json.dumps(rows), encoding="utf-8")
            cmd = [
                python,
                "-m",
                "backend.engine.ocr_train",
                str(work),
                str(family.assets()),
                "--epochs",
                str(body.epochs),
            ]
            if recipe.get("enhanced"):
                cmd.append("--enhanced")
            run_worker(cmd, stop)
            metrics = json.loads((work / "metrics.json").read_text(encoding="utf-8"))
            shutil.copyfile(work / "tuned.onnx", root / "tuned.onnx")
            recipe.update(
                parent=model_id,
                digest=metrics.pop("digest"),
                metrics=metrics,
                splitDigest=hashlib.sha256(
                    json.dumps(
                        [
                            recipe["size"],
                            [r["box"] for r in recipe["regions"]],
                            manifest,
                        ]
                    ).encode()
                ).hexdigest(),
            )
            (root / "split.json").write_text(
                json.dumps(manifest, ensure_ascii=False), encoding="utf-8"
            )
            observed = {}
            for split, photos in groups.items():
                observed[split] = []
                for path, texts in photos:
                    result = ocr_runtime.predict(
                        path.read_bytes(),
                        dict(recipe, tuned=str(root / "tuned.onnx")),
                        family.assets(),
                        recipe["provider"],
                    )
                    readings = (
                        result["readings"]
                        if result["reason"] is None
                        else [None] * len(texts)
                    )
                    observed[split].append(list(zip(texts, readings, strict=True)))
            recipe["calibration"] = calibrate(
                recipe["regions"], observed["fit"], observed["audit"]
            )
            limits = [r["threshold"] for r in recipe["regions"]]
            recipe["threshold"] = (
                max(limits) if all(t is not None for t in limits) else None
            )
        return save(project, recipe, root, model, stop)
    except BaseException as exc:
        shutil.rmtree(root, ignore_errors=True)
        if isinstance(exc, InterruptedError):
            raise
        if isinstance(exc, (subprocess.SubprocessError, OSError)):
            raise ApiV2Error(
                409, "training_failed", "학습 환경·입력 전사·제한 시간을 확인하십시오."
            ) from exc
        raise


def score_current(project, model_id, parent, photos):
    from backend.engine.ocr_train import distance
    from . import model_manifests
    crops = characters = edits = exact = 0
    rows = accepted(project, parent, {"photos": photos})
    model_manifests.prove_originals(project, [photo for _, (photo, _) in rows])
    for digest, (photo, truth) in rows:
        data = model_manifests.object_path(project, digest).read_bytes()
        prediction = family.prediction(project, model_id, data, photo["name"])
        readings = prediction.get("readings", [])
        if len(readings) != len(truth) or prediction.get("processingError"):
            raise ApiV2Error(409, "ocr_evaluation_failed", "시험 사진의 고정 영역을 읽을 수 없습니다.")
        for reading, target in zip(readings, truth, strict=True):
            crops += 1
            characters += len(target)
            edits += distance(reading["text"], target)
            exact += reading["text"] == target
    return dict(modelId=model_id, crops=crops, characters=characters, edits=edits, exact=exact,
                characterAccuracy=1-edits/characters if characters else None,
                wholeStringAccuracy=exact/crops if crops else None)


def comparison_digest(jobs, model):
    # A pretrained reader's baseline is the before score saved by its tuned child.
    source = model if jobs[model].get("ocrTune") else next(
        (child for child in jobs if jobs[child].get("parent") == model), None)
    return jobs.get(source, {}).get("manifestDigest")


def compare(request, project, models):
    if len(set(models)) != len(models):
        raise ApiV2Error(422, "invalid_models", "서로 다른 모델을 선택하십시오.")
    for model in models:
        routes._model(request, project, model, kind="ocr")
    recipes = {model: family.read(project, model) for model in models}
    from . import model_manifests
    jobs = {mid: store.job_entry(project, mid) for mid in models}
    children = [r for r in recipes.values() if r.get("splitDigest")]
    digests, cohorts, transcripts = [], [], []
    for mid in models:
        digest = comparison_digest(jobs, mid)
        if not digest:
            raise ApiV2Error(409, "different_split", "같은 시험 자료의 평가 기록이 없습니다.",
                             details={"comparability": "not_comparable"})
        frozen = model_manifests.read(project, digest)
        parent = frozen["options"]["parent"]
        test = {pid: p for pid, p in frozen["state"]["photos"].items() if p.get("split") == "test"}
        digests.append(digest)
        cohorts.append({pid: p["sha256"] for pid, p in test.items()})
        transcripts.append({pid: p["ocrTranscripts"][parent]["accepted"] for pid, p in test.items()})
    if not children or any(cohort != cohorts[0] for cohort in cohorts[1:]):
        raise ApiV2Error(409, "different_split", "시험 사진 구성이 다릅니다.",
                         details={"comparability": "not_comparable"})
    changed = sum(any(truth[pid] != transcripts[0][pid] for truth in transcripts[1:]) for pid in cohorts[0])
    entries = []
    for model, recipe in recipes.items():
        metrics = recipe.get("metrics", {}).get("after")
        if metrics is None:
            metrics = next(
                (r["metrics"]["before"] for r in children if r.get("parent") == model),
                None,
            )
        if metrics is None:
            raise ApiV2Error(
                409, "different_split", "시험 자료에 대응하는 기준 모델을 선택하십시오."
            )
        entries.append(dict(modelId=model, **metrics["all"]))
    return dict(
        task="text_reading",
        split="test",
        splitDigest=children[0]["splitDigest"],
        comparability="same_manifest" if all(jobs[mid].get("manifestDigest") for mid in models) and len(set(digests)) == 1 else "same_photos",
        manifestDigests=digests, differentLabelPhotos=changed, rankingAllowed=not changed,
        canReevaluate=all(jobs[mid].get("ocrTune") for mid in models),
        models=entries,
    )


def options(project, advanced):
    values = advanced.model_dump(exclude_none=True) if advanced else {}
    parent = values.pop("warmStart", None) or store.metadata(project)[0].get(
        "activeModelId"
    )
    epochs = values.pop("epochs", 10)
    if (
        not parent
        or values.pop("model", family.ENGINE) != family.ENGINE
        or values
        or not 1 <= epochs <= 30
    ):
        raise ApiV2Error(
            422, "invalid_options", "한국어 리더와 1~30회 학습을 선택하십시오."
        )
    return parent, Tune(epochs=epochs)
