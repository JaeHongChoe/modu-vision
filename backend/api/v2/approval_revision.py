"""The project revision that an approval is checked against.

An approval is about what a person can change in the project. It is not about values that a
read records once and then serves unchanged, such as frozen results, the first held-out evaluation,
cached comparison scores, or a recorded duration. Those values are left out, so opening a model's
results in another place cannot fail an unrelated approval.

The revision is made of one digest per named part. A refusal can then say which part changed.
"""

import hashlib
import json
from contextlib import contextmanager, nullcontext
from contextvars import ContextVar

# Only the in-process caller sets the scope. HTTP clients cannot choose which
# dependencies the server checks. Reset it before any subsequent tool call.
_scope = ContextVar("approval_scope", default=None)
previewing = ContextVar("approval_preview", default=False)


@contextmanager
def dispatching():
    """What is not a question to the product, inside a run whose every request is a reading: the call that a person
    approved, and the provider's own turn."""
    reading = previewing.set(False)
    try:
        yield
    finally:
        previewing.reset(reading)


def removal_preview():
    current = _scope.get()
    return previewing.get() and current is not None and current[0] in {"initial_overview", "access", "delete_project"}


def scoped():
    return _scope.get() is not None


@contextmanager
def scope(name, args, *, preview=False):
    from . import read_form
    token = _scope.set((name, args))
    reading = previewing.set(preview)
    try:
        with read_form.collecting() if preview else nullcontext():
            yield
    finally:
        previewing.reset(reading)
        _scope.reset(token)


# Job fields written by reads. Each one is a copy of something that already exists, and an
# approval is never about it.
READ_RECORDS = frozenset({"frozenResults", "evaluation", "comparisonScores", "durationRecorded"})

# A hold and the policy that can place it remain material even while the
# background watch is rebuilding its measurement window after ledger loss.
DRIFT = {
    "driftHold": "변화 감지에 따른 자동 합격 보류",
    "driftHoldNumber": "변화 감지 보류 횟수",
    "driftHoldHistory": "변화 감지 보류 이력",
    "driftWatchSettings": "변화 감지 보류 설정",
    "driftReference": "변화 감지 기준 자료",
    "driftNotices": "변화 감지 통보 대기 내역",
}

# Order matters: it is the order of the revision and of the names in a refusal.
PARTS = (
    ("photos", "사진 기록", frozenset({
        "photos", "photoTombstones", "replacedPhotos", "partitionsPending", "customSplit", "frozenTrainingSplits",
    })),
    ("labels", "이름표", frozenset({
        "labels", "labelRevision", "normal_label", "normal_aliases", "normalRevision", "normalLabelRequired", "normalLabelCleared",
        "explicit_roles", "labelAgreements", "labelAgreementThreshold", "labelRejections", "labelClaimsReconciled",
        "expertFlags", "defectBook", "labelRequests", "labelRenames",
    })),
    ("models", "모델과 작업 기록", frozenset({
        "jobs", "activeModelId", "designationHistory", "designationRemoval", "keepRecentModels", "modelFiles",
        "evaluationFilesNotedAt",
        "calibrations", "calibrationHistory", "enhancementRecipe",
    })),
    ("criterion", "판정 기준", frozenset({
        "review_threshold", "missRateTarget", "targetReviewShare", "passRuleRevision", "passCriterionHistory",
        "autoOkOverride", "autoOkHistory", "autoPassException", "autoPassMinimumDefects", "autoPassPolicyVersion",
        "legacyUnverifiedPass", "passesBeforeTightening", "driftThresholds", "inspectionReviewRevision",
        "inspectionRegion",
    })),
    ("field", "현장 확인 설정", frozenset({
        "secondCheckPercent", "secondCheckFollow", "secondCheckBlind", "partCheckAllowed", "goodOnlyStartingMode", "fieldAuditPercent", "fieldPendingHours", "fieldHoldout",
        "fieldCandidates", "fieldComparisons", "fieldFrozenAt",
    })),
    *((key, label, frozenset({key})) for key, label in DRIFT.items()),
    ("reviews", "재검 기록", frozenset({"reviewResults", "reviewClaims", "archivedInspections"})),
    ("access", "접근 권한", frozenset({
        "projectRoles", "accessMode", "teamDefaultRole", "projectOwner", "accessHistory", "created_by", "account_user",
    })),
)
# Every other key, including keys added later, is still covered.
OTHER = ("settings", "그 밖의 프로젝트 설정")
NAME = ("name", "프로젝트 이름")
NAMES = {code: name for code, name, _ in PARTS} | dict([OTHER, NAME])


def _digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()[:24]


def _jobs(jobs):
    return {jid: {k: v for k, v in job.items() if k not in READ_RECORDS} if isinstance(job, dict) else job
            for jid, job in jobs.items()}


def _ended(job):
    """A model as the tools that use one see it. The end of a training is stored by the next ordinary view of the job,
    which can be the approved call itself, before it compares. Each of these tools refuses a model whose training still
    runs, so when that end was written down is no change. Any other end (failed, stopped, deleted) is one."""
    if isinstance(job, dict) and job.get("kind") == "training" and job.get("last_state") in ("queued", "running"):
        return {**job, "last_state": "done"}
    return job


# Catalogue tables containing only restartable background work. New tables are compared by default.
PROGRESS = {
    "original_transfer",  # progress of the copy, whose originals are compared separately
    "transfer_rate",     # throughput of that copy
    "suffixes",          # derived file-name lookup
    "training_keys",     # lookup built from the training inputs
    "photo_answers",     # prepared first-save responses
    "photo_writes",      # cursor for preparing those responses
    "missed_truths",     # cached evaluation answers
    "missed_defects",    # misses derived from those answers
    "missed_scans",      # cursor for scanning earlier evaluations
}


def _restart(entry):
    # A new cursor after losing a ledger or watch store. A restore or an unidentified restart still counts.
    return (isinstance(entry, dict) and entry.get("event") == "restarted"
            and (entry.get("cause") == "ledger" or entry.get("cause") == "store" and "backupAt" in entry and entry.get("modelId")))


def _earlier(entries):
    return next((row["earlierDigest"] for row in reversed(entries) if _restart(row) and "earlierDigest" in row), None)


def _history(entries):
    # Keep the entire chain of material entries, including one displaced by a restart at the history limit.
    prefix = _earlier(entries)
    for entry in entries:
        if not _restart(entry):
            prefix = _digest([prefix, entry])
    return prefix


def keep_displaced(history, event):
    """A cursor restart at capacity evicts a line. Carry its contribution to the approval on the new line."""
    if _restart(event):
        prefix = _earlier(history)
        if not _restart(history[0]):
            prefix = _digest([prefix, history[0]])
        if prefix:
            event["earlierDigest"] = prefix


def _caution(entry):
    # A caution enters and leaves the notification queue without a hold or a change to the policy.
    return isinstance(entry, dict) and entry.get("type") == "drift_watch" and entry.get("state") == "caution"


def deliveries(db, *, mail=False):
    """Retry times and partial receipts are delivery progress. Keep every new ordinary or abandoned delivery."""
    queue, failed = ("mail_outbox", "mail_failed") if mail else ("outbox", "failed_alerts")
    pending, count = set(), 0
    for oid, body in db.execute(f"select id, cast(body as blob) from mes.{queue}"):
        count += 1
        try:
            if _caution(json.loads(body)):
                continue
        except (ValueError, TypeError, RecursionError):
            pass  # unknown notices still count
        pending.add(oid)
    abandoned = frozenset(row[0] for row in db.execute(f"select id from mes.{failed}"))
    return count, len(abandoned), frozenset(pending), abandoned


def delivered(before, after):
    # Pending deliveries may finish. A new delivery or any change to the abandoned set must be reviewed.
    return bool(before and after and after[2] <= before[2] and after[3] == before[3])


def parts(state):
    grouped = {code: {} for code, _, _ in PARTS} | {OTHER[0]: {}}
    owner = {key: code for code, _, keys in PARTS for key in keys}
    # drift_watch.holds reads an untouched project as zero. Once the watch
    # has written a hold, history or start, a missing number means unknown.
    if not any(k in state for k in ("driftHoldNumber", "driftHold", "driftHoldHistory", "driftWatchStart")):
        grouped["driftHoldNumber"]["driftHoldNumber"] = 0
    for key, value in state.items():
        if key in ("driftWatch", "driftWatchStart"):
            continue  # current measurements and the cursor, never the policy, reference or actual hold
        if key == "driftHoldHistory" and isinstance(value, list):
            value = _history(value)
            if not value:
                continue
        if key == "driftNotices" and isinstance(value, list):
            value = [entry for entry in value if not _caution(entry)]
            if not value:
                continue
        if key == "uprightPixels":
            continue  # orientation digest cache built after startup
        if key == "photos" and isinstance(value, dict):
            # Per-photo copy of that digest. The file hash, labels and every other photo field remain bound.
            value = {pid: {k: v for k, v in row.items() if k != "pixelSha256"} if isinstance(row, dict) else row
                     for pid, row in value.items()}
        if key in ("stateRevision", "photoLabels", "mapNotes"):
            continue  # counts every save, or is counted from the photos; the parts themselves are compared
        grouped[owner.get(key, OTHER[0])][key] = _jobs(value) if key == "jobs" and isinstance(value, dict) else value
    return {code: _digest(values) for code, values in grouped.items()}


def measured(state):
    """What a comparison or an evaluation is about beside its models: another value is another question (R567). Named one by
    one, because an evaluation itself writes answers into the settings, and must not become another question by that."""
    from .model_manifests import SETTINGS
    return _digest({key: state.get(key) for key in (
        *SETTINGS, "activeModelId", "calibrations", "inspectionRegion", "labelRequests", "missedAgreements", "normalLabelRequired",
        "normalRevision")})


FIELDS = {
    "secondCheckPercent": "두 사람 확인", "secondCheckBlind": "첫 확인자의 이름과 의견 표시 안 함",
    "partCheckAllowed": "부품 직접 확인 합격",
    "fieldAuditPercent": "현장 표본 확인 비율",
    "fieldPendingHours": "현장 표본 확인 기한", "goodOnlyStartingMode": "양품만으로 학습한 모델의 시작 조건",
    "driftThresholds": "변화 감지 기준", "watchBehindSeconds": "감시 지연 알림 기준", "keepRecentModels": "최근 모델 보관 수",
    "activeModelId": "운영 모델 지정", "directionEnabled": "방향 표시", "variant": "분류 방식",
    "normal_label": "양품 이름표", "labelRevision": "이름표 목록", "normalRevision": "양품 이름표 지정", "review_threshold": "판정 기준",
    "missRateTarget": "놓친 불량 비율 목표", "targetReviewShare": "확인으로 보낼 양품 비율",
    "passRuleRevision": "자동 합격 기준", "autoPassException": "자동 합격 예외", "autoOkOverride": "자동 합격 허용",
    "reader": "운영 리더 지정", "source": "리더 기준 사진과 보정 사진",
    "designationHistory": "운영 모델 지정 이력", "inspectionRegion": "검사 영역",
}
NAMES.update(FIELDS)
FIELD_KEYS = {"fieldAuditPercent", "fieldPendingHours", "goodOnlyStartingMode"}
# inspection.freeze_policy keeps these for the whole run, and they decide what the operating model may pass.
SAMPLING = tuple(sorted(FIELD_KEYS | {"secondCheckPercent"}))
# Alert and retention settings, the deletion log, upload receipts and used request numbers change neither a training nor an inspection.
UNRELATED = ("keepRecentModels", "watchBehindSeconds", "driftThresholds", "artifactAudit", "artifactAuditOffset", "import_keys",
             "usedRequests")
STARTS = {"inspect_folder", "inspect_uploaded", "start_watch", "activate_model"}
# What an inspection decision is judged by. The history is bound as well as the model: a model that was replaced
# and designated again is the same model under a new designation.
JUDGED_BY = ("secondCheckPercent", "secondCheckBlind", "fieldAuditPercent", "passRuleRevision", "missRateTarget",
             "normalRevision", "inspectionRegion", "activeModelId", "designationHistory")
SETTINGS = {
    "review_settings": {"secondCheckPercent", "secondCheckBlind", "partCheckAllowed", "fieldAuditPercent"},
    "field_settings": FIELD_KEYS | {"secondCheckPercent", "variant"},
    "drift_thresholds": {"driftThresholds"}, "set_retention": {"keepRecentModels"},
}


def _scoped_parts(state, name, args):
    body = args.get("body") or {}
    if name == "create_reader":
        ids = {body.get("referencePhotoId"), *(p.get("photoId") for p in body.get("calibration", []))}
        if model := body.get("transcriptModelId"):
            ids.update(pid for pid, photo in state.get("photos", {}).items()
                       if photo.get("ocrTranscripts", {}).get(model, {}).get("accepted"))
        return {"reader": _digest(state.get("activeModelId")),
                "source": _digest({i: state.get("photos", {}).get(i) for i in ids if i})}
    if name in SETTINGS:
        keys = SETTINGS[name]
    elif name == "patch_project":
        keys = set(body) & FIELDS.keys()
        if "normalLabel" in body:
            # The answer is about the labels the person saw, not only about their present names.
            keys.update(("normal_label", "normalRevision", "labelRevision"))
        if "reviewThreshold" in body:
            keys.add("review_threshold")
        if "fieldSettings" in body:
            keys.update(FIELD_KEYS)
        if set(body) & {"normalLabel", "reviewThreshold", "targetReviewShare", "missRateTarget"}:
            keys.update(("passRuleRevision", "autoPassException", "autoOkOverride", "activeModelId"))
    else:
        # These tools bind the selected rows separately in the catalogue transaction.
        if name in {"apply_photo_info", "assign_photos", "exclude_photos", "restore_photos", "purge_excluded"}:
            return {"photos": _digest(name)}
        if name == "delete_project":
            return parts(state)
        # Audit entries do not grant access. Compare actual roles and sharing settings.
        relevant = {k: v for k, v in state.items() if k not in ("accessHistory", "mapNotes")}
        if name in {"delete_photo", "delete_photos", "patch_photo", "bulk_move", "put_annotation",
                    "accept", "review_prelabel", "create_smart_proposal"}:
            ids = body.get("ids") or [args.get("photo_id")]
            return {"photos": _digest({pid: state.get("photos", {}).get(pid) for pid in ids}),
                    "labels": _digest(state.get("labels"))}
        if name in {"delete_model", "describe_model", "cancel_job", "measure_model_timing", "create_model_report"}:
            jid = args.get("model_id") or args.get("job_id")
            return {"models": _digest(_jobs({jid: state.get("jobs", {}).get(jid)})),
                    "activeModelId": _digest(state.get("activeModelId"))}
        if name in {"review_inspection", "undo_inspection", "review_region", "confirm_line"}:
            return {key: _digest(state.get(key)) for key in JUDGED_BY}
        if name in {"cancel_inspection", "delete_inspection", "archive_inspection", "watch_control",
                    "copy_inspection", "create_inspection_report"}:
            return {"reviews": _digest(state.get("archivedInspections", {}).get(args.get("jid")))}
        if name in {"review_action", "flag_expert", "send_candidate", "freeze_holdout", "cancel_embeddings"}:
            grouped = parts(relevant)
            bound = {k: grouped[k] for k in ("photos", "labels", "reviews", "field")}
            if name == "review_action":
                # A second opinion on an inspected photo is a decision like the first one.
                bound.update((key, _digest(state.get(key))) for key in JUDGED_BY)
            return bound
        if name in {"create_label", "delete_label", "rename_label", "create_snapshot", "import_photos",
                    "import_labels_folder", "import_staged_labels", "start_embeddings", "reindex_photos",
                    "ask_label_confirmation", "reserve_import", "propagate_smart_prompt", "generate_synthetic_preview"}:
            grouped = parts(relevant)
            return {k: grouped[k] for k in ("photos", "labels")}
        if name in {"set_access", "assign_role", "configure", "revoke_inference_key", "put_region_draft",
                    "delete_region_draft", "delete_snapshot"}:
            return {"access": parts(relevant)["access"]}
        if name in {"inspect_folder", "inspect_uploaded", "start_watch", "activate_model", "reevaluate",
                    "anomaly_auto_ok", "audit_enhancement", "fine_tune", "compare_field", "compare_models",
                    "search_models", "start_training", "start_prelabel", "paired_training", "set_recipe"}:
            # Training and inspection depend on the inputs, model and policy. Job status reads
            # outside the selected model and independent review settings cannot change them.
            chosen = {args.get("model_id"), body.get("modelId"), state.get("activeModelId"), *body.get("models", [])}
            relevant["jobs"] = {key: _ended(job) for key, job in state.get("jobs", {}).items() if key in chosen}
            for key in UNRELATED:
                relevant.pop(key, None)
            grouped = parts(relevant)
            # OTHER keeps the rule of parts(): a key that nobody has classified yet is still covered.
            bound = {k: grouped[k] for k in ("photos", "labels", "models", "criterion", *DRIFT, OTHER[0])}
            if name in STARTS:
                bound.update((k, _digest(state.get(k))) for k in SAMPLING)
            return bound
        return parts(relevant)
    bound = {key: _digest(state.get(key)) for key in sorted(keys)} or {"settings": _digest(name)}
    if name == "patch_project" and "reviewThreshold" in body:
        # The default threshold is the model's own. Without an operating model it is the latest finished one's.
        bound["models"] = _digest(sorted(jid for jid, job in state.get("jobs", {}).items()
                                         if job.get("kind") == "training" and job.get("last_state") == "done"
                                         and not job.get("deletedAt")))
    return bound


def revision(state):
    current = _scope.get()
    values = _scoped_parts(state, *current) if current else parts(state)
    return '"' + ".".join(f"{code}-{digest}" for code, digest in values.items()) + '"'


def with_name(revision_value, name):
    """The project name is kept in project.json, outside the state."""
    return revision_value[:-1] + f".{NAME[0]}-{_digest(name)}" + '"'


def _split(value):
    if not isinstance(value, str) or len(value) < 2 or value[0] != '"' or value[-1] != '"':
        return None
    found = {}
    for item in value[1:-1].split("."):
        code, _, digest = item.partition("-")
        if code not in NAMES or not digest or code in found:
            return None
        found[code] = digest
    return found


def changed(expected, current):
    """Names of the parts that differ, in a fixed order. An unreadable revision names the whole project."""
    before, after = _split(expected), _split(current)
    if before is None or after is None or before.keys() != after.keys():
        return ["프로젝트 전체"]
    return [NAMES[code] for code in before if before[code] != after[code]]


def message(names):
    if not names:
        return "확인한 뒤 프로젝트가 바뀌어 실행하지 않았습니다. 프로젝트를 다시 확인하십시오."
    return ("확인한 뒤 " + ", ".join(dict.fromkeys(names))
            + " 항목이 바뀌어 실행하지 않았습니다. 바뀐 내용을 확인한 뒤 다시 요청하십시오.")
