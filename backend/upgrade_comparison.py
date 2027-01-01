"""Judge the same photos with the installed release and with the new one, before the new one may judge parts.

deploy/upgrade runs this one file twice, with the service stopped: once on the installed code (``capture``) and once on
the new code after its migration (``compare``). New code cannot run old code, so what the old release answers is
written down first, with the hashes of the photos, the model files and the criterion used.

    check    DATA NEXT              before anything stops: which photos, and is any model without a comparison
    capture  DATA NEXT OUT          answers of the code on PYTHONPATH
    compare  DATA BEFORE            the same photos again; writes the report
    missing  DATA NEXT KIND         a run that ended without an answer is a missing comparison too
    note     DATA NEXT OUTCOME      what became of the upgrade, in its latest report
    approve  DATA REPORT            an administrator goes on in spite of the report (terminal only)

``--cause FILE``: check, capture and compare write there why they failed, and ``missing`` puts it into the report.

Exit status: 0 goes on, 4 blocks the switch, 5 stops without offering approval (busy or project folders that need repair).

What is compared is the model's answer under the criterion in force: verdict, score, and reasons that come from the
picture. Holds are set aside, because after an upgrade the watch on input change may hold every input until it has seen
enough photos: read as answered, every photo would then be a re-check and the comparison would pass without comparing
anything. For the same reason a photo without a model verdict on the new side counts as not compared, and that blocks.

``Answers`` uses the predict request that every release has. Only on the new side, open each existing decision ledger
with that release before reporting the evidence removed in its recount.
"""

import argparse
import asyncio
from collections import Counter
from contextlib import closing, redirect_stdout
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import subprocess
import sys
import tempfile
import time

if __package__:
    from . import data_names
    from .team_upgrade_precheck import shown_name
    from .kept_line_photos import kept_photo, which_kept
else:  # the new release's comparison tools run beside an older installation
    import data_names
    from team_upgrade_precheck import shown_name
    from kept_line_photos import kept_photo, which_kept

REPORTS = Path("backups") / "upgrades"      # a return leaves the backups folder alone, so reports survive it
REFERENCES = "upgrade-comparison.json"      # the administrator's pinned inspections, part of every backup
RECENT = 100       # most recently judged photos per model in use
NOT_PASSED = 100   # and as many of the latest rejects and re-checks that are not among them
LEAST = .9         # share of the photos that must have been compared
KEEP_REPORTS = 20
LISTED = 500       # rows without effect on the switch that a report keeps
STALLED = 900      # seconds without progress after which a project's check of its records counts as hanging
BLOCKED = 4
NOT_APPROVABLE = 5
BUSY = NOT_APPROVABLE
RETRY_AFTER = 5     # seconds, as in the server's Retry-After for record_file_in_use
BUSY_LIMIT = 30    # seconds from the start of the first busy request, including time spent in requests
BUSY_RETRIES = 5
DEVICE_WARNING = "확인 필요 · 서비스의 판정 장치"

# Reasons that hold a pass because of the inputs seen so far, not because of the photo or the criterion.
WATCH_HOLDS = {"drift_hold", "drift_no_reference", "drift_calculation_failed", "drift_collecting"}
# Reasons of a re-check that is the answer itself: read from the picture, set by the criterion, or given together with
# what the model made of the photo. A re-check for any other reason is a hold this file does not know. It is never set
# aside as if the photo passed, and where the answer does not say what the model made of the photo, there is no verdict
# to compare (``meaning``). A reason missing here can block an upgrade too many, not hide a new pass.
TOLD = {
    "low_confidence", "box_limit", "unverified_empty_detection", "outside_inspection_region", "suspected_capture_fault",
    "anomaly_review_band", "anomaly_no_reject", "region_count_changed", "reference_size_changed",
    "learned_enhancement_requires_review", "normal_label_required", "miss_bound_exceeded", "independent_defect_missed",
    "no_independent_defect_check", "insufficient_good_score_variation", "calibration_defect_missed",
    "calibration_processing_failed", "stored_evaluation_required", "automatic_pass_suspended",
    "automatic_pass_override_revoked", "automatic_pass_not_offered", "line_not_offered", "pass_candidate_held", "no_completion_signal", "unverifiable_inputs",
    "learning_check_failed", "redesignation_confirmation_required", "confirmed_pass_miss", "unmeasured_pass_miss", "overdue_audit",
    "inspection_region_changed", "inspection_region_incomplete", "inspection_region_missed",
    "inspection_region_normal_changed"}
# Answers about the picture itself: no model verdict can exist, in any release.
PICTURE = {"unreadable", "too_large", "unsupported_depth", "multiple_frames"}
# What this release changes in every report, also with no photo to compare (``team_upgrade_precheck.RELEASE_NOTICES``; this
# file runs by itself too). It blocks nothing.
RELEASE_NOTICES = ("이번 버전은 자동 합격을 열지 않습니다. 합격 후보는 사람이 확인합니다.",
                   "자동 합격을 사용하던 프로젝트에서는 사람이 확인할 사진이 늘어납니다.")
KINDS = {
    "new_pass": "불합격이나 재검이던 사진이 합격으로 바뀜",
    "pass_unknown": "자동 합격을 허용하는지 확인하지 못했습니다.",
    "pass_released": "자동 합격 보류가 풀림",
    "not_compared": "새 버전이 모델 판정을 내지 못한 사진",
    "too_few": "모델 판정을 대조한 사진이 부족함",
    "no_photos": "대조할 사진이 없는 운영 모델",
    "reference_missing": "고정한 기준 자료를 읽을 수 없음",
    "model_changed": "운영 모델이 바뀜",
    "capture_failed": "이전 버전의 답을 기록하지 못함",
    "comparison_failed": "새 버전에서 대조를 마치지 못함",
}
# Findings that say there was no comparison at all. Approving one switches without any: no photo is looked at again.
WITHOUT = ("capture_failed", "comparison_failed")
WITHOUT_TEXT = ("이 결과를 승인하면 대조 없이 전환합니다. 다시 실행할 때도 대조하지 못하면 어느 프로젝트에서 사진이 합격으로 바뀌어도 "
                "알리거나 막지 않습니다. 먼저 원인을 해결하고 업그레이드를 다시 실행하십시오.")
LABEL = {"OK": "합격", "NG": "불합격", "REVIEW": "재검", None: "판정 없음"}
# As deploy/run gives them to the server: the interpreter of each optional runtime, and weights kept in the data folder.
INTERPRETERS = {"VISION_AI_PYTHON": ".team-backend", "MODU_GETITUNE_PYTHON": ".team-engine",
                "MODU_ANOMALY_PYTHON": ".team-anomaly", "MODU_OCR_TRAIN_PYTHON": ".team-ocr-train",
                "MODU_RFDETR_OBB_PYTHON": ".team-rfdetr-obb", "MODU_ENHANCEMENT_PYTHON": ".team-enhancement"}
WEIGHTS = {"MODU_ANOMALY_WEIGHTS": "resnet18.a1.safetensors", "MODU_RFDETR_OBB_WEIGHTS": "rfdetr/LibreRFDETRn-obb.pt",
           "MODU_REALESRNET_ONNX": "realesrnet/RealESRNet.onnx"}
SETTINGS = ("CUDA_VISIBLE_DEVICES", "MV_INSPECTION_DEVICE", "MODU_PATCH_ORT_DEVICE",
            "MV_DEVICE", "MODU_PATCH_ORT_SHARED", "MODU_OCR_WEIGHTS", "MODU_REALESRNET_ONNX_SHA256",
            "PRETRAINED_WEIGHTS_CACHE_DIR", "OMP_NUM_THREADS", *WEIGHTS, *list(INTERPRETERS)[2:])


def now():
    return datetime.now(timezone.utc).isoformat()


def write_json(path, value, data=None):
    """``data``: the data folder above ``path``, where the service may write. No folder below it is followed as a link."""
    data_names.write_json(data or path.parent, path.relative_to(data or path.parent), value, make=data is not None)


def _report(data, name):
    """A report or an approval as it lies in the data folder, where the service may write."""
    result = json.loads(data_names.read(data, REPORTS / name))
    if not name.endswith(".approval.json"):
        _display_names(result)  # Older reports can still be opened at the terminal and on the card.
    return result


def readonly(path):
    return closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True))


def tables(db):
    return {name for name, in db.execute("select name from sqlite_master where type='table'")}


# ---------- which photos ----------

# What reading one damaged record or settings file can raise.
DAMAGED = (OSError, sqlite3.Error, ValueError, KeyError, TypeError, AttributeError)


def _display_names(report):
    """Only after the raw folder has served to find files. Leave identifiers and the evidence untouched."""
    for section in ("models", "unread", "blocks", "rows"):
        for row in report.get(section) or ():
            for field in ("projectName", "modelName", "name", "folder"):
                if isinstance(row.get(field), str):
                    row[field] = shown_name(row[field])
    for section in ("notices", "duplicateProjects", "invalidProjects"):
        if report.get(section):
            report[section] = [shown_name(text) for text in report[section]]


def _project_name(project, folder):
    name = project.get("name")
    if name is None or name == "":
        return shown_name(project.get("id") or folder.name)
    if isinstance(name, str) and name.strip():
        try:
            name.encode("utf-8")
            return shown_name(name)
        except UnicodeError:
            pass
    return None


class DuplicateProject(ValueError):
    def __init__(self, folders):
        self.folders = folders
        names = ", ".join(f"‘{name}’" for name in folders)
        super().__init__(f"전환 차단 · 프로젝트 번호가 같은 폴더가 있습니다({names}). "
                         "원본을 확인하고 사본을 projects 폴더 밖으로 옮긴 뒤 업그레이드를 다시 실행하십시오. "
                         "이 상태에서는 승인할 수 없습니다.")


class InvalidProject(ValueError):
    def __init__(self, folders):
        self.folders = folders
        names = ", ".join(f"‘{name}’" for name in folders)
        super().__init__(f"{data_names.PROJECT_UNREADABLE} 프로젝트 폴더 {names}의 project.json에서 프로젝트 번호와 "
                         "등록 위치를 확인하고 누락되거나 손상된 파일을 복구한 뒤 업그레이드를 다시 실행하십시오. "
                         "백업할 수 없는 상태에서는 승인할 수 없습니다.")


def approval_problem(report):
    """The same stop for the tool, the card and both approval paths. Report duplicates first."""
    if report.get("duplicateProjects"):
        return DuplicateProject(report["duplicateProjects"])
    if report.get("invalidProjects"):
        return InvalidProject(report["invalidProjects"])
    return None


def _projects(data, failed, copies=None, invalid=None):
    """Check identity before looking up even the first operating model. A copy can be inactive."""
    projects = data / "projects"
    groups = {}
    for folder in sorted(projects.iterdir()) if projects.is_dir() else ():
        if not folder.is_dir():
            continue
        try:
            manifest = data_names.web_manifest(folder)
            if manifest:
                project = data_names.project_info(data, manifest)
            elif (folder / "project.json").is_file():
                # Also find an inactive copy without a web catalogue.
                project = data_names.project_info(data, folder / "project.json", registered=False)
            else:
                continue
            groups.setdefault(project["id"], []).append((folder, project))
        except DAMAGED as exc:
            failed.append((shown_name(folder.name), type(exc).__name__))
    duplicates = [shown_name(folder.name) for group in groups.values() if len(group) > 1 for folder, _ in group]
    broken = [name for name, _ in failed]
    if copies is not None:
        copies.extend(duplicates)
    if invalid is not None:
        invalid.extend(broken)
    problem = approval_problem(dict(duplicateProjects=duplicates if copies is None else [],
                                    invalidProjects=broken if invalid is None else []))
    if problem:
        raise problem
    return [group[0] for group in groups.values() if len(group) == 1]


def _operating(folder, project):
    """The project of this folder when it has an operating model, or None."""
    catalogue, legacy = folder / "v2" / "catalog.sqlite", folder / "v2" / "state.json"
    if not (legacy.is_file() or catalogue.is_file()):
        return None
    state = None
    if catalogue.is_file():
        with readonly(catalogue) as db:
            row = db.execute("select body from meta where id=1").fetchone() if "meta" in tables(db) else None
            state = json.loads(row[0]) if row else None
    if state is None:
        state = json.loads(legacy.read_text(encoding="utf-8"))
    if state.get("activeModelId") and not legacy.is_file():
        raise ValueError("state.json")
    return dict(project=project["id"], name=_project_name(project, folder) or shown_name(folder.name), folder=folder, task=project.get("task"),
                model=state["activeModelId"], state=state) if state.get("activeModelId") else None


def in_use(data, unread=None, *, copies=None, invalid=None):
    """[{project, name, folder, task, model, state}] of every project with an operating model.

    Every project whose settings cannot be read is named: in ``unread``, the list of a caller that goes on without it,
    or in the ValueError that stops a comparison, which must not leave out a model in use.
    Only the overview supplies ``copies``: duplicate folders cannot be pinned or approved, even if readable."""
    found, failed = [], []
    if unread is not None and invalid is None:
        invalid = []
    for folder, project in _projects(data, failed, copies, invalid):
        try:
            target = _operating(folder, project)
        except DAMAGED as exc:
            failed.append((shown_name(folder.name), type(exc).__name__))
            continue
        if target:
            found.append(target)
    if failed and unread is None:
        raise ValueError(f"프로젝트 폴더 {', '.join(name for name, _ in failed)}의 설정을 읽지 못했습니다"
                         f"({', '.join(sorted({why for _, why in failed}))}).")
    if failed:
        unread.extend(name for name, _ in failed)
    return found


def references(data):
    try:
        return json.loads(data_names.read(data, REFERENCES)).get("references") or {}
    except FileNotFoundError:
        return {}


def photo_bytes(folder, source):
    """The original, by where it is stored. None when it is not there any more."""
    kind, key = source[0], source[-1]
    if kind == "line":
        path = folder / "v2" / "line-decisions.sqlite"
        with readonly(path) as db:
            return kept_photo(db, key)
    path = (folder / "v2" / "inspections" / source[1] / str(key) if kind == "run" else
            folder / "v2" / "originals" / key[:2] / key)
    return path.read_bytes() if path.is_file() and not path.is_symlink() else None


def _deleted(state):
    return {run for run, entry in (state.get("archivedInspections") or {}).items()
            if isinstance(entry, dict) and entry.get("deletedAt")}


def _stored(body):
    """What the record said at the time (``recordedVerdict``): it picks and counts photos, and no verdict is compared
    with it. It is not the current verdict: what stops a pass now (``pass_stops``) is worked out by the product, and
    this runs on both releases without it. A line record that carries its waiting second check counts as a re-check."""
    reasons = body.get("reasons") or []
    waiting = "second_check_pending" in reasons or (body.get("lineSecondCheck") or {}).get("state") == "pending"
    verdict = {"합격": "OK", "불합격": "NG", "재검": "REVIEW"}.get(body.get("verdict"))
    return dict(recordedVerdict="REVIEW" if waiting else verdict, reasons=reasons, score=body.get("score"),
                model=body.get("modelVerdict"), at=body.get("time"), **({"waiting": True} if waiting else {}))


def _each(target, rows, read, source):
    """What ``read`` makes of every record. One that cannot be read is left out and named in ``target``."""
    for position, identifier, body in rows:
        try:
            found = read(json.loads(body))
        except DAMAGED:
            # The fallback may scan the same table again. A number, even a nonempty one,
            # can belong to two rows (SQLite distinguishes TEXT from BLOB).
            target.setdefault("unread", {})[source, position] = identifier
            continue
        if found:
            yield found


def _record_number(identifier):
    """Display the number of each unread row without losing the original bytes."""
    if not identifier:
        return "번호 없음"
    try:
        text = identifier.decode("utf-8")
    except UnicodeDecodeError:
        pass
    else:
        # Reserve the escaped form and the unnamed marker. A literal replacement character
        # must not match a lossy approval made before we kept the bytes.
        if text.isprintable() and not text.startswith("바이트[") and text != "번호 없음" and "\ufffd" not in text:
            return text
    return f"바이트[{identifier.hex(' ')}]"


def judged(target, model):
    """Records with a kept original, newest first: (source, name, digest, stored answer)."""
    path = target["folder"] / "v2" / "line-decisions.sqlite"
    if not path.is_file():
        return
    deleted = _deleted(target["state"])
    with readonly(path) as db:
        known = tables(db)
        if "decisions" not in known:
            return

        def read(item):
            digest, run = item.get("photoHash"), item.get("runId")
            if model and item.get("modelId") != model or not digest or item.get("verdict") == "건너뜀" or run in deleted:
                return None
            if not isinstance(digest, str):
                raise TypeError("photoHash")
            if run:
                row = item.get("rowId") or item["decisionId"].rsplit("-", 1)[-1]
                source = ["run", run, str(row)]
                if not (target["folder"] / "v2" / "inspections" / run / str(row)).is_file():
                    return None
            elif digest in which_kept(db, [digest]):
                source = ["line", digest]
            else:
                return None
            return source, item.get("name") or "photo", digest, _stored(item)

        # A record that is no JSON has no model to ask for, and one that is no text ends the whole reading: both are
        # taken as they are and come to ``read``.
        # Only the two fields may be invalid text. The reader needs the database path as text.
        where, values = (("where case when json_valid(body) then coalesce(json_extract(body,'$.modelId')=?, 1) else 1 end",
                          (model,)) if model else ("", ()))
        query = f"select rowid,cast(id as blob),cast(body as blob) from decisions {where} order by at desc,id desc"
        yield from _each(target, db.execute(query, values), read, "decisions")


def registered(target):
    """Photos of the project itself, newest first, for a model that has no judged photo with a kept original."""
    path = target["folder"] / "v2" / "catalog.sqlite"
    if not path.is_file():
        return

    def read(photo):
        digest = photo.get("sha256") or ""
        if (target["folder"] / "v2" / "originals" / digest[:2] / digest).is_file() and digest:
            return ["photo", digest], photo.get("file") or "photo", digest, None

    with readonly(path) as db:
        if "photos" in tables(db):
            db.text_factory = bytes
            yield from _each(target, db.execute("select rowid,cast(id as blob),body from photos order by added desc,id desc"), read, "photos")


def _take(rows, recent, held):
    """The newest ``recent`` photos, then the newest ``held`` others that were not passed. One row per picture."""
    chosen, seen = [], set()
    for source, name, digest, stored in rows:
        if digest in seen:
            continue
        passed = stored is None or stored["recordedVerdict"] == "OK"
        if recent > 0:
            recent -= 1
        elif passed or held <= 0:
            if held <= 0:
                break
            continue
        else:
            held -= 1
        seen.add(digest)
        chosen.append(dict(source=source, name=name, sha256=digest, stored=stored))
    return chosen


def _pinned_run(target, run):
    """Folder of an inspection of this project that still exists, or None."""
    folder = target["folder"] / "v2" / "inspections" / run
    return folder if (re.fullmatch("[a-f0-9]{32}", run) and run not in _deleted(target["state"])
                      and (folder / "run.sqlite").is_file()) else None


def pinned_size(target, run):
    """Photos of the inspection, 0 when the run is gone, cannot be read, or one of its originals is gone."""
    folder = _pinned_run(target, run)
    if folder is None:
        return 0
    try:
        with readonly(folder / "run.sqlite") as db:
            photos = [str(pid) for pid, in db.execute("select id from photos")]
    except sqlite3.Error:
        return 0
    return len(photos) if all((folder / pid).is_file() and not (folder / pid).is_symlink() for pid in photos) else 0


def pinned(target, reference):
    """Every photo of the pinned inspection, or None when one of them cannot be read any more."""
    run = reference["runId"]
    folder = _pinned_run(target, run)
    if folder is None or pinned_size(target, run) != reference["photos"]:
        return None
    stored = {source[2]: row for source, _, _, row in judged(target, None) if source[0] == "run" and source[1] == run}
    chosen = []
    with readonly(folder / "run.sqlite") as db:
        for pid, name in db.execute("select id,name from photos order by id"):
            with (folder / str(pid)).open("rb") as stream:
                digest = hashlib.file_digest(stream, "sha256").hexdigest()
            chosen.append(dict(source=["run", run, str(pid)], name=name, sha256=digest, stored=stored.get(str(pid))))
    return chosen


def limit():
    value = os.environ.get("MV_COMPARE_PHOTOS", "").strip()
    if not value:
        return RECENT, NOT_PASSED
    if not value.isdecimal() or not 10 <= int(value) <= 5000:
        raise ValueError("MV_COMPARE_PHOTOS에는 운영 모델마다 대조할 최근 사진 수를 10부터 5000까지의 수로 지정하십시오.")
    return int(value), int(value)


def select(data):
    """(models with their photos, blocks). Read only, and possible while the service runs."""
    chosen, blocks, pins = [], [], references(data)
    recent, held = limit()
    for target in in_use(data):
        basis = "recent"
        if target["project"] in pins:
            basis, photos = "pinned", pinned(target, pins[target["project"]])
            if photos is None:
                blocks.append(block("reference_missing", target))
                photos = []
        else:
            photos = _take(judged(target, target["model"]), recent, held)
            if not photos:
                basis, photos = "other_model", _take(judged(target, None), recent, held)
            if not photos:
                basis, photos = "registered", _take(registered(target), recent, 0)
            if not photos:
                blocks.append(block("no_photos", target))
        stored = [photo["stored"] or {} for photo in photos]
        chosen.append(dict(
            project=target["project"], name=target["name"], task=target["task"], model=target["model"],
            folder=target["folder"].name, basis=basis, photos=photos,
            notPassed=sum(row.get("recordedVerdict") in ("NG", "REVIEW") for row in stored),
            waiting=sum(bool(row.get("waiting")) for row in stored),
            unread=sorted(_record_number(item) for item in target.get("unread", {}).values())))
    return chosen, blocks


def block(kind, target, photo=None, before=None, after=None):
    return dict(kind=kind, project=target["project"], projectName=target["name"], model=target["model"],
                **({"photo": photo["sha256"], "name": shown_name(photo["name"])} if photo else {}),
                **({"before": before, "after": after} if before or after else {}))


# ---------- the product's answers ----------

def files_digest(folder):
    """What the model is: its weights and settings, not the pictures and results drawn from it."""
    names = {".pt", ".pth", ".onnx", ".bin", ".xml", ".safetensors", ".ckpt", ".npz", ".data"}
    content = hashlib.sha256()
    for path in sorted(folder.rglob("*")) if folder.is_dir() else ():
        if path.is_file() and (path.suffix.lower() in names or path.name in ("model_meta.json", "recipe.json")):
            with path.open("rb") as stream:
                digest = hashlib.file_digest(stream, "sha256").hexdigest()
            content.update(f"{path.relative_to(folder).as_posix()}\0{digest}\n".encode())
    return content.hexdigest()


def criterion(state):
    """The settings that turn a score into a verdict."""
    region = state.get("inspectionRegion") or {}
    return dict(reviewThreshold=state.get("review_threshold"), normalLabel=state.get("normal_label"),
                normalLabels=state.get("normal_aliases"), calibrations=state.get("calibrations"),
                region=region.get("digest"), goodOnlyStartingMode=state.get("goodOnlyStartingMode"))


class CheckNotDone(ValueError):
    """The new release could not bring the records of a project up to date with its rules."""


class RecordsBusy(CheckNotDone):
    """A temporary refusal on either release gives no evidence about a verdict."""


def ask(client, method, project, path, **sent):
    """(reply, its body) of the release on PYTHONPATH, also for ``compare_readings``. A release may first bring the
    records of a project up to date with its own rules and answer nothing for it meanwhile. That is waited for: it is no
    answer about a photo. CheckNotDone when that check fails or stands still for ``STALLED`` seconds."""
    since, seen, failed = time.monotonic(), None, 0
    retries, deadline = 0, None
    busy = ("서버가 바빠 판정 기록을 확인하지 못했습니다. "
            f"재시도 한도({BUSY_LIMIT}초 이내, 최대 {BUSY_RETRIES}회)에 도달했습니다. "
            "잠시 후 업그레이드를 다시 시도하십시오.")
    while True:
        started = time.monotonic()
        if deadline is not None and started >= deadline:
            raise RecordsBusy(busy)
        with redirect_stdout(sys.stderr):
            reply = client.request(method, f"/api/v2/projects/{project}{path}", **sent)
        try:
            body = reply.json()
        except ValueError:
            body = {}
        code = body.get("code") if isinstance(body, dict) else None
        if code == "record_file_in_use" and reply.status_code == 503:
            if deadline is None:
                deadline = started + BUSY_LIMIT
            # Project readiness uses Retry-After in seconds. Never retry earlier than the
            # release asked for, even when that means there is no time left for another try.
            delay = reply.headers.get("Retry-After", "")
            delay = int(delay) if re.fullmatch(r"[0-9]{1,9}", delay) else RETRY_AFTER
            if retries >= BUSY_RETRIES or time.monotonic() + delay >= deadline:
                raise RecordsBusy(busy)
            retries += 1
            time.sleep(delay)
            continue
        deadline = None  # a records migration has its own, progress-based limit
        if code == "upgrade_check_failed":
            failed += 1
        elif code != "upgrade_check_running":
            return reply, body if isinstance(body, dict) else {}
        elif body.get("details") != seen:
            since, seen = time.monotonic(), body.get("details")
        if failed >= 3 or time.monotonic() - since > STALLED:
            far = f"(검사 기록 {seen.get('done')}/{seen.get('total')}건)" if seen else ""
            if seen and seen.get("recount"):
                far = f"({seen['recount']})"
            raise CheckNotDone(f"프로젝트 {project}의 이전 기록을 이 버전의 규칙으로 확인하는 일이 "
                               + ("실패했습니다." if failed >= 3 else f"{STALLED // 60}분 동안 진행되지 않았습니다{far}."))
        time.sleep(6 if code == "upgrade_check_failed" else 1)


# Older releases may have no such question. A failed request is different, even on the old side.
UNSUPPORTED = "unsupported"


def in_process(app, *, raises=False, **headers):
    """A client of ``app`` in this process: no port, and neither its start nor its background loops. The test client of the web
    framework does the same, and prints a warning for developers into the terminal of the administrator when it is loaded."""
    try:
        import httpx2 as httpx
    except ModuleNotFoundError:
        import httpx

    class Transport(httpx.BaseTransport):
        inside = httpx.ASGITransport(app=app, raise_app_exceptions=raises, client=("in-process", 0))

        def handle_request(self, request):
            async def answered():
                reply = await self.inside.handle_async_request(request)
                # As it was sent: the client decodes it once, by the headers that come with it.
                return reply.status_code, reply.headers, b"".join([part async for part in reply.aiter_raw()])
            status, sent, content = asyncio.run(answered())
            return httpx.Response(status, headers=sent, stream=httpx.ByteStream(content), request=request)

    return httpx.Client(transport=Transport(), base_url="http://testserver", headers=headers, follow_redirects=True)


class Answers:
    """The release on PYTHONPATH, asked photo by photo. No loop, input or delivery of the server is started."""

    def __init__(self, data):
        for variable, folder in (("VISION_AI_STUDIO_USER_DATA_DIR", "state"), ("MODU_FLOW_TEMPLATE_DIR", "flows"),
                                 ("MODU_SPLIT_MANIFEST_DIR", "splits"), ("MODU_THUMBNAIL_CACHE_DIR", "thumbs")):
            os.environ[variable] = str(data / folder)
        with redirect_stdout(sys.stderr):
            from backend.api.routes_training import training_job_manager
            from backend.engine.local_training_worker import recover_local_jobs
            from backend.main import create_app

            self.recover = lambda model: recover_local_jobs(training_job_manager, job_id=model)
            app = create_app(project_dir=str(data / "projects"))
        app.state.device_preference = os.environ.get("MV_DEVICE") or "cpu"
        self.client = in_process(app, **{"X-Vision-Token": app.state.api_token})
        self.device = os.environ.get("MODU_PATCH_ORT_DEVICE") or "cpu"

    def prepare(self, model):
        with redirect_stdout(sys.stderr):
            self.recover(model)

    def photo(self, project, model, name, image):
        reply, body = ask(self.client, "POST", project, f"/models/{model}/predict", files={"file": (name, image)})
        if not reply.is_success:
            return dict(kind="picture" if body.get("code") in PICTURE else "none",
                        reason=body.get("code") or str(reply.status_code))
        return meaning(body)

    def passes(self, project, model):
        """May this model pass photos by its stored evaluation? None when the question failed."""
        reply, body = ask(self.client, "GET", project, f"/models/{model}/designation-preview")
        if (reply.status_code == 404 and not body.get("code")) or (reply.is_success and "passCriterion" not in body):
            return UNSUPPORTED
        criterion = body.get("passCriterion")
        rule = criterion.get("rule") if reply.is_success and isinstance(criterion, dict) else None
        return rule != "held" if rule in ("held", "stored_evaluation", "manager_exception", "legacy_allowance") else None


def meaning(result):
    """One answer, holds set aside.

    ``verdict`` is what the criterion in force makes of the photo. ``candidate`` is whether the model alone would let
    it pass, before the evidence for its automatic passes is asked for; None when the answer does not tell."""
    reason = result.get("processingError") or result.get("reason")
    if result.get("processingError"):
        return dict(kind="picture" if reason in PICTURE else "none", reason=reason)
    verdict = "OK" if result.get("verdict") == "REVIEW" and reason in WATCH_HOLDS else result.get("verdict")
    label = result.get("prediction") if isinstance(result.get("prediction"), str) else None
    if label is None and isinstance(result.get("readings"), list):
        label = json.dumps([row.get("text") for row in result["readings"] if isinstance(row, dict)], ensure_ascii=False)
    if verdict not in ("OK", "NG", "REVIEW"):
        # A model that only sorts by kind has no verdict in either release. Its label is compared.
        return dict(kind="label", label=label) if label is not None else dict(kind="none", reason="no_verdict")
    if (verdict == "REVIEW" and reason and reason not in TOLD
            and result.get("verdictAtThreshold") is None and not result.get("heldModelGood")):
        return dict(kind="none", reason=reason)
    if reason == "learned_enhancement_requires_review":
        candidate = None
    elif "verdictAtThreshold" in result:
        candidate = result["verdictAtThreshold"] == "OK"
    else:
        candidate = bool(verdict == "OK" or result.get("heldModelGood") or reason == "unverified_empty_detection")
    score = result.get("confidence") if result.get("confidence") is not None else result.get("score")
    regions = result.get("boxes") if isinstance(result.get("boxes"), list) else result.get("regions")
    if score is None and isinstance(regions, list):
        score = max((row["confidence"] for row in regions if isinstance(row.get("confidence"), (int, float))), default=0.)
    return dict(kind="verdict", verdict=verdict, candidate=candidate, label=label,
                score=score if isinstance(score, (int, float)) else None,
                reason=reason if reason not in WATCH_HOLDS else None)


def differs(before, after):
    """new_pass, not_compared, both_none, lost_pass, changed or same."""
    if after["kind"] in ("none", "picture"):
        return "both_none" if before["kind"] == "none" or before["kind"] == after["kind"] else "not_compared"
    if before["kind"] == "verdict" and after["kind"] == "label":
        return "not_compared"
    if after["kind"] == "verdict":
        if after["verdict"] == "OK" and before.get("verdict") != "OK":
            return "new_pass"
        if after["candidate"] and before.get("candidate", False) is False:
            return "new_pass"
    if before.get("verdict") == "OK" and after.get("verdict") != "OK":
        return "lost_pass"
    keys = ("kind", "verdict", "candidate", "label", "reason")
    return "same" if all(before.get(key) == after.get(key) for key in keys) else "changed"


def shown(answer):
    if answer["kind"] == "label":
        return f"분류 · {answer['label']}"
    text = LABEL.get(answer.get("verdict"), "판정 없음")
    if answer["kind"] == "verdict" and answer["verdict"] != "OK" and answer["candidate"]:
        text += "(모델은 합격 후보)"
    return text


# ---------- the two runs ----------

def capture(data, following):
    chosen, blocks = select(data)
    ask = Answers(data) if any(target["photos"] for target in chosen) else None
    states = {target["project"]: target for target in in_use(data)}
    for target in chosen:
        folder = data / "projects" / target["folder"]
        target["criterion"] = criterion(states[target["project"]]["state"])
        target["modelSha256"] = files_digest(folder / "models" / target["model"])
        if not target["photos"]:
            continue
        ask.prepare(target["model"])
        target["passes"] = ask.passes(target["project"], target["model"])
        for photo in target["photos"]:
            image = photo_bytes(folder, photo["source"])
            photo["answer"] = (ask.photo(target["project"], target["model"], photo["name"], image)
                               if image is not None and hashlib.sha256(image).hexdigest() == photo["sha256"]
                               else dict(kind="none", reason="original_unavailable"))
        print(f"이전 버전의 답 기록 · {target['name']} · 사진 {len(target['photos'])}장", flush=True)
    return dict(version=1, next=following, capturedAt=now(), device=ask.device if ask else None, blocks=blocks,
                models=chosen)


def _removed_credits(data, directory, name):
    """Only a complete decision table can supply evidence. Do not create a ledger after record loss."""
    from backend.api.v2 import decision_records, field_evidence, record_wait

    path = data_names.own_store(data, directory.relative_to(data) / decision_records.FILE)
    if not path.is_file() or not path.stat().st_size:
        return None
    try:
        # The ordinary existing-file opening can recover a rollback journal. Do not migrate a partial restore
        # that no longer has decision bodies: creating an empty table would turn missing records into zero.
        with closing(sqlite3.connect(path.absolute().as_uri() + "?mode=rw", uri=True)) as db:
            if not {"id", "at", "body"} <= {row[1] for row in db.execute("pragma table_info(decisions)")}:
                return None
            if "field_repairs" not in tables(db) or not db.execute(
                    "select 1 from field_repairs where name=?", (field_evidence.RECOUNT_REASON,)).fetchone():
                print(f"{name} · 판정 기록을 다시 집계하고 있습니다.", flush=True)
        with decision_records.connection(directory) as db:
            if db.execute("select 1 from mes.field_repairs where name=?", (field_evidence.RECOUNT_REPORTED,)).fetchone():
                return (0, 0)
            return field_evidence.removed_credits(db)
    except json.JSONDecodeError:
        return None
    except sqlite3.DatabaseError as exc:
        # A damaged record can stop index creation before the recount. Preserve the comparison's list of
        # unread records. A busy store or a failed write must still interrupt the comparison.
        if record_wait.busy(exc):
            raise RecordsBusy("서버가 바빠 판정 기록을 확인하지 못했습니다. 잠시 후 업그레이드를 다시 시도하십시오.") from exc
        if str(exc) == "malformed JSON" or getattr(exc, "sqlite_errorcode", None) in (sqlite3.SQLITE_CORRUPT, sqlite3.SQLITE_NOTADB):
            return None
        raise


def recount_notices(data, pending=None):
    """Open even ledgers without an operating model. Do not create one for a project that lost its records."""
    from backend.api.v2 import decision_records, ledger_mark

    projects = data / "projects"
    if not projects.is_dir() or projects.is_symlink():
        return
    for folder in sorted(projects.iterdir()):
        if folder.is_symlink() or not (folder / "project.json").is_file():
            continue
        project = json.loads(data_names.read(data, folder.relative_to(data) / "project.json"))
        name = _project_name(project, folder)
        if name is None:
            yield f"프로젝트 폴더 ‘{shown_name(folder.name)}’에서 프로젝트 이름을 읽을 수 없습니다. 프로젝트 설정을 확인하십시오."
        name = name or shown_name(folder.name)
        directory = folder / "v2"
        if not os.path.lexists(directory / decision_records.FILE):
            inspections = directory / "inspections"
            runs = (run for run in inspections.glob("*/run.sqlite") if not run.is_symlink() and not run.parent.is_symlink())
            if ledger_mark.nothing_judged(project, directory, (run.parent for run in runs)):
                continue
        removed = _removed_credits(data, directory, name) if directory.is_dir() else None
        if removed is None or None in removed or "loss" in ledger_mark.read(directory, report=False):
            yield (f"{name} · 판정 기록이 부족해 현장 근거에서 제외한 양품과 불량 수를 알 수 없습니다. "
                   "판정 기록과 백업을 확인하십시오.")
        elif any(removed):
            good, caught = removed
            if pending is not None:
                pending.append(folder.name)
            yield (f"{name} · 점수 보정이 적용되지 않아 보류한 판정을 다시 집계해 확인한 양품 {good:,}개와 "
                   f"검출한 불량 {caught:,}개를 현장 근거에서 제외했습니다. 놓친 불량은 계속 집계합니다.")


def _model_name(folder, target):
    # Only on the new side. Do not open a writable catalogue or migrate the old installation for a display name.
    from backend.api.v2.display_names import model_name
    from backend.api.v2.training_options import ModelDescription
    path = folder / "v2/catalog.sqlite"
    try:
        row = None
        if path.is_file():
            with readonly(path) as db:
                if "jobs" in tables(db):
                    row = db.execute("select body from jobs where id=?", (target["model"],)).fetchone()
        entry = {}
        if row:
            entry = json.loads(row[0])
        elif (folder / "v2/state.json").is_file():
            state = json.loads((folder / "v2/state.json").read_text(encoding="utf-8"))
            entry = state.get("jobs", {}).get(target["model"], {})
        if not isinstance(entry, dict):
            return None
        # Apply the rename endpoint's input contract, including its Unicode names.
        if entry.get("displayName") is not None:
            name = ModelDescription(name=entry["displayName"]).name
            name.encode("utf-8")  # JSON can contain a lone surrogate.
            return shown_name(name.strip()) or None
        return shown_name(model_name(target["task"], entry))
    except (*DAMAGED, OverflowError, RecursionError):
        # Only the label is optional. The checks of model availability and its answers run separately.
        return None


def compare(data, before):
    current = {target["project"]: target for target in in_use(data)}
    ask = Answers(data) if any(target["photos"] for target in before["models"]) else None
    blocks, models, rows = list(before["blocks"]), [], []
    notices = []
    for target in before["models"]:
        folder = data / "projects" / target["folder"]
        active = current.get(target["project"])
        if active and active["model"] != target["model"]:
            blocks.append(block("model_changed", target))
        counts = dict.fromkeys(("same", "changed", "lost_pass", "new_pass", "not_compared", "both_none"), 0)
        moved, judged_both, held_candidates = [], 0, 0
        if target["photos"]:
            ask.prepare(target["model"])
            passes = ask.passes(target["project"], target["model"])
            if target["passes"] is None or type(passes) is not bool:
                blocks.append(block("pass_unknown", target))
            elif target["passes"] is False and passes:
                blocks.append(block("pass_released", target))
        for photo in target["photos"]:
            image = photo_bytes(folder, photo["source"])
            old = photo["answer"]
            new = (ask.photo(target["project"], target["model"], photo["name"], image)
                   if image is not None and hashlib.sha256(image).hexdigest() == photo["sha256"]
                   else dict(kind="none", reason="original_unavailable"))
            what = differs(old, new)
            # Only an unchanged pass candidate can be set aside. In particular never
            # hide a new pass, a different label, a low score or a missing answer.
            if (what == "lost_pass" and old.get("candidate") is True and new.get("candidate") is True
                    and new.get("verdict") == "REVIEW" and old.get("label") == new.get("label")
                    and new.get("reason") in ("automatic_pass_not_offered", "pass_candidate_held", "learning_check_failed")):
                held_candidates += 1
                what = "same"
            counts[what] += 1
            judged_both += old["kind"] in ("verdict", "label") and new["kind"] in ("verdict", "label")
            if old.get("score") is not None and new.get("score") is not None and what in ("same", "changed"):
                delta = abs(new["score"] - old["score"])
                if delta > 0:
                    moved.append(delta)
            if what in ("new_pass", "not_compared"):
                blocks.append(block(what, target, photo, shown(old), shown(new)))
            if what != "same":
                rows.append(dict(what=what, project=target["project"], projectName=target["name"], photo=photo["sha256"],
                                 name=shown_name(photo["name"]), before=old, after=new, stored=photo["stored"]))
        if target["photos"] and judged_both < LEAST * len(target["photos"]):
            blocks.append(block("too_few", target))
        name = _model_name(folder, target)
        if name is None:
            notices.append(f"{target['name']} · 운영 모델의 표시 이름을 읽을 수 없습니다. 모델 목록을 확인하십시오.")
            name = "표시 이름을 읽을 수 없는 운영 모델"
        models.append(dict(
            {key: target[key] for key in ("project", "name", "folder", "task", "model", "basis", "notPassed", "waiting",
                                          "modelSha256", "criterion")},
            modelName=name, photos=len(target["photos"]), judged=judged_both,
            unchanged=counts["same"], newPass=counts["new_pass"],
            heldCandidates=held_candidates, lostPass=counts["lost_pass"], changed=counts["changed"], notCompared=counts["not_compared"],
            unread=target.get("unread", []), neitherJudged=counts["both_none"], scoreMoved=len(moved), scoreMovedMost=max(moved, default=0),
            modelFilesChanged=files_digest(folder / "models" / target["model"]) != target["modelSha256"],
            criterionChanged=bool(active) and criterion(active["state"]) != target["criterion"],
            undesignated=active is None))
        print(f"새 버전과 대조 · {target['name']} · 사진 {len(target['photos'])}장", flush=True)
    weight = {"new_pass": 0, "not_compared": 1, "both_none": 2, "lost_pass": 3, "changed": 4}
    rows.sort(key=lambda row: weight[row["what"]])
    keep = sum(row["what"] in ("new_pass", "not_compared") for row in rows)
    # The comparison's requests go first: they already know when to retry a busy project.
    pending = []
    notices.extend(recount_notices(data, pending))
    if ask:
        from backend import inspection_device

        service = (inspection_device.read(data) or {}).get("device")
        for device in dict.fromkeys((before["device"], ask.device)):
            if service and device and service != device:
                notices.append(f"{DEVICE_WARNING} {service}에서 대조하지 못해 {device}에서 대조했습니다.")
    return dict(_recounted=pending, models=models, blocks=blocks, rows=rows[:max(keep, LISTED)], rowsTotal=len(rows), notices=notices,
                capturedAt=before["capturedAt"], deviceBefore=before["device"], deviceAfter=ask.device if ask else None)


# ---------- report and approval ----------

def key(item):
    """What an approval covers. The verdicts belong to it: a photo that now goes further is a new finding."""
    return json.dumps([item.get(name) for name in ("kind", "project", "model", "photo", "before", "after")],
                      ensure_ascii=False)


NEWER_REPORT = "더 최근에 작성된 보고서가 있으므로 승인할 때 최신 보고서도 확인하십시오."


def _compared(report):
    return {(row["project"], row["model"]): row for row in report["models"] if "judged" in row}


def _limits(found):
    """The first two elements are still read by the tool that knew only the minimum."""
    limits = None
    for item in found["covers"]:
        if not isinstance(item, str):
            raise ValueError
        entry = json.loads(item)
        if not isinstance(entry, list):
            raise ValueError
        if len(entry) == 6 and entry[0] in KINDS and all(v is None or isinstance(v, str) for v in entry):
            continue
        if limits is not None or len(entry) not in (2, 3) or entry[0] != "judged" or not isinstance(entry[1], list):
            raise ValueError
        limits = {}
        # An intermediate release recorded the minimum only. It cannot authorize additional gaps.
        details = entry[2] if len(entry) == 3 else [[0, "", ""]] * len(entry[1])
        if not isinstance(details, list):
            raise ValueError
        for minimum, detail in zip(entry[1], details, strict=True):
            if not isinstance(minimum, list) or not isinstance(detail, list):
                raise ValueError
            project, model, judged = minimum
            missing, name, display = detail
            if (not all(isinstance(v, str) for v in (project, model, name, display)) or not project or not model
                    or any(type(v) is not int or v < 0 for v in (judged, missing)) or (project, model) in limits):
                raise ValueError
            limits[project, model] = judged, missing, name, display
    return limits


def _read_approval(data, name):
    found = _report(data, name)
    if (not isinstance(found, dict) or any(not isinstance(found[k], str) or not found[k]
                                          for k in ("report", "next", "by", "at", "reason"))
            or name != found["report"] + ".approval.json" or not isinstance(found["covers"], list)
            or not isinstance(found.get("unread", []), list)):
        raise ValueError
    for row in found.get("unread", []):
        if not isinstance(row["project"], str) or not row["project"]:
            raise ValueError
        if "records" in row:
            if not isinstance(row["records"], list) or not all(isinstance(v, str) for v in row["records"]):
                raise ValueError
        elif type(row["total"]) is not int or row["total"] < 0:
            raise ValueError
    return found, _limits(found)


def _legacy_notice(following, identifier):
    return ("이전 버전의 관리 화면에서 승인한 기록에는 대조한 사진 수가 없어 이번 전환에 적용할 수 없습니다. "
            "설치 폴더에서 MV_DATA를 데이터 폴더로 지정하고 새 보고서를 확인한 뒤 서버 터미널에서 다음 명령으로 승인하십시오. "
            f'MV_DATA="$MV_DATA" bash <(git -C "$PWD" show {following[:12]}:deploy/upgrade) --approve-comparison "$PWD" {identifier}')


def _differences(found, blocks, facts, identifier="보고서번호", *, limits=...):
    """One approval at a time. Never pool approvals of different runs or trade one model's lost photos for another's."""
    covers = set(found["covers"])
    new = [item for item in blocks if key(item) not in covers]
    if new:
        yield f"승인한 보고서에 없던 전환 차단 항목이 {len(new):,}건 있습니다."
        for item in new[:10]:
            name = f" · {item['name']}" if item.get("name") else ""
            yield f"새 차단 항목 · {item['projectName']}{name} · {KINDS.get(item['kind'], item['kind'])}"
    if facts is None or without_comparison(facts):
        return
    counts = _limits(found) if limits is ... else limits
    allowed = {row["project"]: row for row in found.get("unread", ())} if counts is not None else {}
    for row in unread_records(facts):
        earlier = allowed.get(row["project"], {})
        if "records" in earlier:
            extra = sorted((Counter(row["records"]) - Counter(earlier["records"])).elements())
            if extra:
                yield f"{row['name']} · 승인할 때와 달리 읽지 못한 기록이 {len(extra):,}건 있습니다({', '.join(extra[:3])})."
        elif len(row["records"]) > earlier.get("total", 0):
            yield (f"{row['name']} · 읽지 못한 기록이 승인 당시 {earlier.get('total', 0):,}건에서 "
                   f"{len(row['records']):,}건으로 늘었습니다.")
    if counts is None:
        # The published approval recorded no minimum. It cannot vouch for any missing comparison.
        if unread_records(facts) or any(row.get("judged", 0) < row["photos"] for row in facts["models"]) or any(
                item["kind"] in ("too_few", "not_compared", "no_photos", "reference_missing") for item in blocks):
            yield _legacy_notice(found["next"], identifier)
        return
    if not facts["models"] and "deviceBefore" not in facts:
        return  # preflight has no comparison yet
    current = _compared(facts)
    for pair in sorted(counts.keys() | current.keys()):
        minimum, maximum, name, display = counts.get(pair, (0, 0, "", ""))
        row = current.get(pair, {})
        compared = row.get("judged", 0)
        missing = row.get("photos", 0) - compared
        label = shown_name(f"{row.get('name') or name or '이전 프로젝트'} · {row.get('modelName') or display or '운영 모델'}")
        if compared < minimum:
            yield f"{label}에서 대조한 사진이 승인 당시 {minimum:,}장에서 {compared:,}장으로 줄었습니다."
        if missing > maximum:
            yield f"{label}에서 대조하지 못한 사진이 승인 당시 {maximum:,}장에서 {missing:,}장으로 늘었습니다."


def approval_for(data, following, blocks, *, facts=None, changes=None, notices=None, identifier="보고서번호"):
    """Accept one complete approval. Explain a refusal against the most recent approval of this release."""
    accepted = None
    for path in sorted((data / REPORTS).glob("*.approval.json"), reverse=True):
        try:
            found, limits = _read_approval(data, path.name)
        except (*DAMAGED, RecursionError):
            if notices is not None:
                notices.append(f"승인 파일 ‘{path.name}’을 읽을 수 없어 이 승인을 적용하지 않았습니다. 파일과 백업을 확인하십시오.")
            continue
        if accepted or found["next"] != following:
            continue
        differences = list(_differences(found, blocks, facts, identifier, limits=limits))
        if not differences:
            accepted = found
        elif changes is not None and not changes:
            changes.extend(differences)
    return accepted


def finish(data, following, facts, *, receipt=None):
    """Write the report and say what it means. Returns the exit status."""
    folder = data / REPORTS
    identifier = f"{datetime.now(timezone.utc):%Y%m%dT%H%M%S%fZ}-{following[:12]}"
    changes, notices = [], []
    problem = approval_problem(facts)
    approval = None if problem else approval_for(
        data, following, facts["blocks"], facts=facts, changes=changes, notices=notices, identifier=identifier)
    blocked = problem or facts["blocks"] or unread_records(facts)
    if approval:
        changes.clear()
    if blocked and approval:
        result = "overridden"
    else:
        approval = None
        result = "blocked" if blocked or changes else "passed"
    facts = dict(facts)
    pending = facts.pop("_recounted", ())
    # No switch has been confirmed yet. Only this run's note can replace the provisional outcome.
    report = dict(facts, version=1, id=identifier, next=following, at=now(), result=result, outcome="stopped",
                  notices=[*RELEASE_NOTICES, *facts.get("notices", ()), *notices, *changes],
                  approval={name: approval[name] for name in ("by", "at", "reason", "report")} if approval else None)
    _display_names(report)
    write_json(folder / f"{identifier}.json", report, data)
    if receipt:
        receipt.write_text(identifier, encoding="ascii")
    # A failed report must not consume the notice. Leave the count itself available to later starts.
    if pending:
        from backend.api.v2 import decision_records, field_evidence

        for name in pending:
            directory = Path("projects") / name / "v2"
            path = data_names.own_store(data, directory / decision_records.FILE)
            with closing(sqlite3.connect(path.absolute().as_uri() + "?mode=rw", uri=True)) as db, db:
                db.execute("insert or ignore into field_repairs values(?)", (field_evidence.RECOUNT_REPORTED,))
    for old in report_files(data)[KEEP_REPORTS:]:
        data_names.remove(data, REPORTS / old.name)
    print("\n".join(summary(report)))
    if result == "blocked":
        print(f"보고서: {shown_name(str(folder / (identifier + '.json')))}")
    if problem:
        return NOT_APPROVABLE
    return BLOCKED if result == "blocked" else 0


def unread_records(report):
    """[{project, name, folder, records}]: the judgements a report says nothing about, because they cannot be read. A
    check that blocks has no models in its report and names them by themselves."""
    return [*(report.get("unread") or ()), *(
        dict(project=model["project"], name=model["name"], folder=model.get("folder"), records=model["unread"])
        for model in report["models"] if model.get("unread"))]


def records_text(records):
    return f"읽을 수 없어 제외한 기록 {len(records)}건({', '.join(records[:3])}{' …' if len(records) > 3 else ''})"


def basis_text(model):
    text = {"pinned": "고정한 기준 자료", "recent": "최근 판정한 사진", "other_model": "다른 모델로 최근 판정한 사진",
            "registered": "프로젝트에 등록한 사진"}[model["basis"]]
    unread = model.get("unread") or []
    return f"{text} {model['photos']}장(당시 판정이 불합격·재검인 사진 {model['notPassed']}장)" + (
        f" · {records_text(unread)}" if unread else "")


def summary(report):
    warning = " · 장치 확인 필요" if any(line.startswith(DEVICE_WARNING) for line in report.get("notices", ())) else ""
    lines = [f"업그레이드 전후 판정 대조 · {report['next'][:12]}{warning}"]
    if not report["models"] and not report["blocks"] and not approval_problem(report):
        lines.append("운영 모델을 지정한 프로젝트가 없어 대조할 판정이 없습니다.")
    for row in report.get("unread") or ():
        lines.append(f"- {row['name']} · {records_text(row['records'])}")
    for model in report["models"]:
        lines.append(f"- {model['name']} · {basis_text(model)}")
        if "judged" not in model:
            continue
        lines.append(f"  대조한 사진 {model['judged']}장 · 새로 합격 {model['newPass']}장 · 합격에서 재검·불합격 {model['lostPass']}장 · 그 밖의 변화 "
                     f"{model['changed']}장 · 같음 {model['unchanged']}장 · 대조하지 못함 {model['notCompared']}장")
        if model.get("heldCandidates"):
            lines.append(f"  같은 판정 중 {model['heldCandidates']}장은 모델이 두 버전 모두 합격 후보로 판정했지만 "
                         "이번 버전에서는 사람이 확인합니다.")
        if model["scoreMoved"]:
            lines.append(f"  판정이 같은 사진 가운데 점수가 움직인 사진 {model['scoreMoved']}장 · 가장 큰 차이 {model['scoreMovedMost']:.4f}")
        if model["neitherJudged"]:
            lines.append(f"  두 버전 모두 모델 판정을 내지 못한 사진 {model['neitherJudged']}장")
        if not model["notPassed"] and model["photos"]:
            lines.append("  확인 필요 · 당시 판정이 불합격이나 재검인 사진이 없어 새로 생긴 합격을 찾기 어렵습니다.")
        for field, text in (("modelFilesChanged", "모델 파일이 바뀌었습니다."), ("criterionChanged", "판정 기준 설정이 바뀌었습니다."),
                            ("undesignated", "운영 모델 지정이 해제되었습니다.")):
            if model[field]:
                lines.append(f"  확인 필요 · {text}")
    if report.get("deviceBefore") != report.get("deviceAfter") and report.get("deviceAfter"):
        lines.append(f"확인 필요 · 판정 장치가 {report['deviceBefore']}에서 {report['deviceAfter']}(으)로 바뀌었습니다.")
    if any(model["photos"] for model in report["models"]):
        lines.append("사람의 판정은 대조하지 않았습니다. 두 번째 사람의 확인을 기다리는 합격도 합격의 근거로 쓰지 않았습니다.")
        lines.append("사진 수에 적은 당시 판정은 기록할 때의 판정이며, 지금의 판정 보류나 두 번째 확인을 기다리는지는 반영하지 "
                     "않습니다.")
    for kind, text in KINDS.items():
        found = [item for item in report["blocks"] if item["kind"] == kind]
        if found:
            lines.append(f"전환 차단 · {text} {len(found)}건")
            lines += [f"    {item['projectName']}" + (f" · {item['name']} · {item['before']} → {item['after']}"
                                                      if item.get("before") else "")
                      + (f" · 원인: {item['cause']}" if item.get("cause") else "") for item in found[:10]]
            if len(found) > 10:
                lines.append(f"    … 나머지 {len(found) - 10}건은 보고서에 있습니다.")
    if notices := report.get("notices"):   # a report of an earlier release has none
        lines.append(" ".join(notices[:len(RELEASE_NOTICES)]))
        lines.extend(notices[len(RELEASE_NOTICES):])
    if report["result"] == "blocked" and without_comparison(report):
        lines.append(WITHOUT_TEXT)
    if report["result"] == "blocked" and (unread := unread_records(report)):
        count = sum(len(row["records"]) for row in unread)
        lines.append(f"전환 차단 · 기록 {count:,}건을 읽을 수 없어 판정이 바뀌었는지 알 수 없습니다. "
                     "이 결과를 승인해도 확인한 것이 아닙니다.")
    if report["result"] == "overridden":
        lines.append(f"관리자가 승인해 계속합니다. {report['approval']['by']} · {report['approval']['at']} · "
                     f"{report['approval']['reason']}")
        if without_comparison(report):
            lines.append("어느 프로젝트의 판정도 대조하지 않았습니다. 합격으로 바뀐 사진이 있는지 알 수 없습니다.")
    elif report["result"] == "passed" and report["models"]:
        lines.append("불합격이나 재검이던 사진 가운데 합격으로 바뀐 사진이 없습니다.")
    return [shown_name(line) for line in lines]


def without_comparison(report):
    """[{kind, cause}] of the findings that say there was no comparison."""
    return [dict(kind=item["kind"], cause=item.get("cause")) for item in report["blocks"] if item["kind"] in WITHOUT]


def load(data, identifier):
    if not re.fullmatch(r"\d{8}T\d{12}Z-[0-9a-f]{7,12}", identifier):
        raise ValueError("보고서 번호를 확인하십시오.")
    try:
        return _report(data, f"{identifier}.json")
    except FileNotFoundError:
        raise ValueError("해당 보고서가 없습니다. 보고서 번호를 확인하십시오.") from None


def report_files(data):
    """Newest first."""
    return sorted((path for path in (data / REPORTS).glob("*.json") if not path.name.endswith(".approval.json")),
                  reverse=True)


def recent(data):
    """Reports, newest first. An unreadable one is left out here and stays on disk."""
    found = []
    for path in report_files(data):
        try:
            found.append(_report(data, path.name))
        except DAMAGED:
            continue
    return found


def approval(data, identifier):
    try:
        return _read_approval(data, f"{identifier}.approval.json")[0]
    except (*DAMAGED, RecursionError):
        return None


def _check_projects(data, report):
    if problem := approval_problem(report):
        raise problem
    _projects(data, [])  # Also refuse an older report while a copy is present.


def approve(data, identifier, by, reason, *, accounts=None, actor=None):
    """Record that an administrator, who has just proved the password, accepts exactly these findings, and what the
    report could not say: the records nobody could read, and that nothing was compared at all."""
    report, reason = load(data, identifier), " ".join(reason.split())
    _check_projects(data, report)
    if len(reason) < 10 or len(reason) > 1000:
        raise ValueError("승인 사유를 10자 이상 1,000자 이하로 적으십시오.")
    if report["result"] != "blocked":
        raise ValueError("전환을 막은 보고서만 승인할 수 있습니다.")
    # Serialize the terminal and web paths on the same Linux installation, including publication.
    with data_names.opened(data, REPORTS / f"{identifier}.json") as lock:
        if os.name == "posix":
            import fcntl
            fcntl.flock(lock, fcntl.LOCK_EX)
        if approval(data, identifier):
            raise ValueError("이미 승인한 보고서입니다.")
        if accounts is None:
            from backend.engine.shared_accounts import AccountStore
            accounts = AccountStore(data / "accounts" / "accounts.sqlite")
        found = dict(report=identifier, next=report["next"], by=by, at=now(), reason=reason,
                     covers=sorted({key(item) for item in report["blocks"]}), unread=unread_records(report),
                     withoutComparison=without_comparison(report))
        # Keep the minimum alongside the finding keys, including an empty list for a preflight approval.
        rows = _compared(report)
        compared = [[project, model, row["judged"]] for (project, model), row in rows.items()]
        details = [[row["photos"] - row["judged"], row["name"], row.get("modelName") or "운영 모델"]
                   for row in rows.values()]
        found["covers"].append(json.dumps(["judged", compared, details]))
        audit(accounts, actor or by, found)
        path = data / REPORTS / f"{identifier}.approval.json"
        try:
            write_json(path, found, data)
        except Exception:
            accounts.record_action(actor or by, "upgrade.comparison.override", "failed", report=identifier,
                                   approvedAt=found["at"], reason="승인 파일을 저장하지 못했습니다.")
            raise
        return found


def audit(accounts, actor, found):
    """In the account store's own audit trail as well, next to the other actions that ask for the password."""
    with accounts._db() as db:
        accounts._audit(db, actor, "upgrade.comparison.override", None, "allowed", report=found["report"],
                        next=found["next"], findings=len(found["covers"]) - 1, reason=found["reason"], approvedAt=found["at"],
                        unreadRecords=sum(len(row["records"]) for row in found["unread"]),
                        withoutComparison=bool(found["withoutComparison"]))


def approve_in_terminal(data, identifier):
    import getpass

    from backend.engine.shared_accounts import AccountError, AccountStore

    report = load(data, identifier)
    print("\n".join(summary(report)))
    if any(path.stem > identifier for path in report_files(data)):
        print(NEWER_REPORT)
    _check_projects(data, report)
    if not sys.stdin.isatty():
        raise ValueError("승인은 서버 터미널에서 관리자가 직접 하십시오.")
    accounts = AccountStore(data / "accounts" / "accounts.sqlite")
    name = input("관리자 로그인 아이디 > ").strip()
    password = getpass.getpass("비밀번호 > ")
    with accounts._db() as db:
        row = db.execute("select id from users where username=? and administrator=1 and disabled=0", (name,)).fetchone()
    try:
        if row is None:
            raise AccountError("invalid_current_password", "")
        accounts.verify_password(row["id"], password, "local-console")
    except AccountError as exc:
        raise ValueError("비밀번호를 여러 번 틀렸습니다. 잠시 뒤 다시 시도하십시오." if exc.code == "rate_limited"
                         else "사용 중인 관리자 계정과 비밀번호를 확인하십시오.") from None
    found = approve(data, identifier, name, input("승인 사유(10자 이상) > "), accounts=accounts, actor=row["id"])
    print("승인을 기록했습니다. 같은 버전으로 업그레이드를 다시 실행하십시오. " + (
        "그때도 대조하지 못하면 대조 없이 전환합니다." if found["withoutComparison"]
        else "새 차단 항목이나 읽지 못한 기록이 추가되거나 대조한 사진이 줄면 전환을 다시 막습니다."))


# ---------- running like the service ----------

def environment(data, checkout):
    """The settings deploy/run gives the server, so that both runs judge on the service's device and weights."""
    import service_environment

    found = dict(os.environ)
    found.update(service_environment.service_settings(data, SETTINGS))
    found.setdefault("MV_DEVICE", "cpu")
    for name, folder in INTERPRETERS.items():
        python = checkout / folder / "bin" / "python"
        if name in ("VISION_AI_PYTHON", "MODU_GETITUNE_PYTHON"):
            found[name] = str(python)
        elif os.access(python, os.X_OK):
            found.setdefault(name, str(python))
    for name, file in WEIGHTS.items():
        path = data / "weights" / file
        if path.is_file() and name != "MODU_REALESRNET_ONNX":
            found.setdefault(name, str(path))
    enhancement = data / "weights" / WEIGHTS["MODU_REALESRNET_ONNX"]
    digest = enhancement.with_name(enhancement.name + ".sha256")
    if not found.get("MODU_REALESRNET_ONNX") and enhancement.is_file() and digest.is_file() and digest.stat().st_size:
        found.update(MODU_REALESRNET_ONNX=str(enhancement),
                     MODU_REALESRNET_ONNX_SHA256=digest.read_text(encoding="utf-8").split()[0])
    readings = data / "weights" / "ppocr-v5-ko"
    if (readings / "det.onnx").is_file() or (readings / "server_det.onnx").is_file():
        found.setdefault("MODU_OCR_WEIGHTS", str(readings))
    found.setdefault("XDG_CACHE_HOME", str(data / "cache"))
    if libraries := next((checkout / ".team-backend" / "lib").glob("python3*/site-packages/tensorrt_libs"), None):
        found["LD_LIBRARY_PATH"] = ":".join(filter(None, [str(libraries), found.get("LD_LIBRARY_PATH")]))
    device = "cpu"
    # Ask that checkout. Only argparse rejecting the new command identifies an older interface.
    command = [sys.executable, "-B", "-m", "backend.inspection_device"]
    options = dict(cwd=checkout, capture_output=True, encoding="utf-8", errors="replace", timeout=135)
    settings = dict(found, PYTHONDONTWRITEBYTECODE="1")
    settings.pop("MV_DATA", None)
    try:
        probe = subprocess.run([*command, "probe-read-only", "--print-device"], env=settings, **options)
        if probe.returncode == 2 and not probe.stdout and re.search(
                r"(?m)^.*: error: argument command: invalid choice: 'probe-read-only'(?: \(choose from .*\))?$",
                probe.stderr):
            # Older probes always save their answer. Keep their writes away from the live record.
            with tempfile.TemporaryDirectory() as scratch:
                probe = subprocess.run([*command, "probe", "--data", scratch, "--print-device"],
                                       env=dict(settings, MV_DATA=scratch), **options)
        if probe.returncode == 0 and re.fullmatch(r"cuda:[0-9]+", probe.stdout.strip()):
            device = probe.stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        pass
    found["MODU_PATCH_ORT_DEVICE"] = device
    if found["MODU_PATCH_ORT_DEVICE"].startswith("cuda"):
        found.setdefault("MODU_PATCH_ORT_SHARED", "1")
    found["MODU_UPGRADE_COMPARISON"] = "1"
    return found


def cause_of(exc):
    """One line for the report. The message of a plain ValueError is this file's own and says enough."""
    text = " ".join(str(exc).split()) if type(exc) is ValueError else " ".join(f"{type(exc).__name__}: {exc}".split())
    return shown_name(text)[:500]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["check", "capture", "compare", "missing", "note", "approve"])
    parser.add_argument("data", type=Path)
    parser.add_argument("rest", nargs="+")
    parser.add_argument("--cause", type=Path)
    parser.add_argument("--report-id", type=Path)
    args = parser.parse_args()
    os.umask(0o077)

    def publish(following, facts):
        return finish(data, following, facts, receipt=args.report_id)

    data, rest = args.data.resolve(), args.rest
    try:
        if args.action == "compare":
            before = json.loads(Path(rest[0]).read_text(encoding="utf-8"))
        if args.action in ("capture", "compare") and "MODU_UPGRADE_COMPARISON" not in os.environ and in_use(data):
            # The library path only counts when a process starts.
            os.execve(sys.executable, [sys.executable, *sys.argv], environment(data, Path.cwd()))
        if args.action == "check":
            chosen, blocks = select(data)
            for target in chosen:
                if target["unread"] or not blocks:
                    print(f"대조할 사진 · {target['name']} · {basis_text(dict(target, photos=len(target['photos'])))}")
            if blocks:
                return publish(rest[0], dict(models=[], blocks=blocks, rows=[], rowsTotal=0,
                                              unread=unread_records(dict(models=chosen))))
        elif args.action == "capture":
            write_json(Path(rest[1]), capture(data, rest[0]))
        elif args.action == "compare":
            return publish(before["next"], compare(data, before))
        elif args.action == "missing":
            _projects(data, [])
            try:
                cause = args.cause.read_text(encoding="utf-8")
            except (AttributeError, FileNotFoundError):  # no such option, or a run that was ended from outside
                cause = "대조 도구가 이유를 남기지 않고 끝났습니다. 업그레이드 출력을 확인하십시오."
            blocks = [dict(kind=rest[1], project=None, projectName="전체 프로젝트", model=None, cause=cause)]
            return publish(rest[0], dict(models=[], blocks=blocks, rows=[], rowsTotal=0))
        elif args.action == "note":
            # An automatic return belongs only to this invocation. A busy check has no receipt.
            reports = [load(data, args.report_id.read_text(encoding="ascii"))] if args.report_id else recent(data)
            for report in reports:
                if report["next"] == rest[0]:
                    write_json(data / REPORTS / f"{report['id']}.json",
                               dict(report, outcome=rest[1], outcomeAt=now()), data)
                    break
        else:
            approve_in_terminal(data, rest[0])
    except (DuplicateProject, InvalidProject) as exc:
        if args.action == "approve":
            print(exc, file=sys.stderr)
            return NOT_APPROVABLE
        following = before["next"] if args.action == "compare" else rest[0]
        field = "duplicateProjects" if isinstance(exc, DuplicateProject) else "invalidProjects"
        return publish(following, dict(models=[], blocks=[], rows=[], rowsTotal=0,
                                       notices=[str(exc)], **{field: exc.folders}))
    except Exception as exc:
        if args.cause and args.action != "missing":
            args.cause.write_text(cause_of(exc), encoding="utf-8")
        if isinstance(exc, RecordsBusy):
            print(exc, file=sys.stderr)
            return BUSY
        if not isinstance(exc, (ValueError, OSError, sqlite3.Error)):
            raise
        print(f"업그레이드 전후 판정 대조 실패 · {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
