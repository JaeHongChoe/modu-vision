"""Translate stored evaluation and inspection evidence into printable tables."""
from bisect import bisect_left
from collections import Counter, defaultdict
from contextlib import contextmanager
from copy import deepcopy
from dataclasses import dataclass, field
from datetime import datetime, timezone
from functools import partial
import base64
import io
import json
import sqlite3
from pathlib import Path

from PIL import Image, ImageOps

from . import (
    anomaly, decision_records, field_evidence, inspection, inspection_region, label_names, missed_evidence, pass_stops,
    report_cover, report_first_page, report_sorting, review_claims, review_counts, routes, store, stored_results,
    stored_values, verdict,
)
from .access import person_formatter
from .decision_reasons import SOURCE_WAITING
from .display_names import (display_zone, inspection_model_name, local_timestamp, model_number, model_reference,
                            task_title, zone_label)
from .inspection_evidence import read as read_evidence

DECISIONS = {None:"—","OK":"합격","NG":"불합격","REVIEW":"재검","confirm":"불량 확인","dismiss":"불량 아님"}
SPLITS = {"train":"학습","val":"검증","test":"시험"}
METRICS = {"found":"검출", "missed":"찾지 못한 위치 수", "false":"잘못 찾은 위치 수", "intersection":"교집합 픽셀",
           "union":"합집합 픽셀", "pixelIoU":"픽셀 IoU", "truthPixels":"정답 픽셀",
           "predictedPixels":"예측 픽셀", "matchedRegions":"일치 영역"}


CRITERION_REASON = "자동 합격 예외·보류 사유"   # the column of a photo's pass criterion: why it was allowed or held
PASS_RULE_LABELS = {"stored_evaluation": "저장 평가 기준 충족", "manager_exception": "담당자 서면 예외 허용",
                    "legacy_allowance": "기존 명시적 허용 유지", "held": "기준 미충족 · 합격 후보 재검"}


def label(value):
    return DECISIONS.get(value, value)


class Tables(list):
    """The report's tables, in order, with the first page (``cover``) that summarizes them. ``written_from``: what an
    inspection report was written from besides the inspection itself (``issuing``)."""
    cover = None
    written_from = None


def document_number(job_id):
    return "RPT-" + (job_id or "0" * 10)[:10].upper()


@dataclass
class Table:
    name: str
    columns: tuple
    rows: list = field(default_factory=list)
    thumbnails: dict = field(default_factory=dict)


def judged_thumb(root, pid):
    """The small picture beside a verdict. None: the photo that was judged cannot be shown, whatever file lies there now, and
    also when the record of the inspection is gone."""
    from .errors import ApiV2Error
    from .image_cache import judged_bytes
    path = root / str(pid)
    if path.is_symlink() or not (root / "run.sqlite").is_file():
        return None
    try:
        return _picture(io.BytesIO(judged_bytes(root, pid)))
    except (ApiV2Error, OSError, sqlite3.Error):
        return None


def thumb(path, root):
    """The small picture of a registered photo. A file of an inspection is no such one (``judged_thumb``)."""
    if path is None or path.is_symlink() or not path.resolve().is_relative_to(root.resolve()):
        return None
    if path.name.isdecimal():
        return judged_thumb(root, int(path.name))
    return _picture(path)


def _picture(source):
    try:
        with Image.open(source) as image:
            from .photo_format import representation_error
            if representation_error(image):
                return None
            picture = ImageOps.exif_transpose(image).convert("RGB")
            picture.thumbnail((200,150))
            data = io.BytesIO()
            picture.save(data, "JPEG", quality=75)
            return base64.b64encode(data.getvalue()).decode("ascii")
    except (OSError, ValueError, Image.DecompressionBombError):
        return None


def report_person(request):
    """Names people as the screens do; the local single-user token reads as 현장 사용자, not its id."""
    base = person_formatter(request)
    return lambda username: "현장 사용자" if username == "process-token" else base(username)


def policy_rows(policy, person, task=None):
    if not policy:
        return [["기준", "기록 없음"]]
    rows = []
    if task == "anomaly":
        rows.extend([["참조 사진", "양품"], ["이상 점수 기준", report_cover.thresholds(policy, task)]])
        settings = ()
    elif task in ("classification", "detection", "segmentation"):
        if policy.get("normalLabel") and task == "classification":
            rows.append(["양품 이름표", policy["normalLabel"]])
            if "savedNormalLabel" in policy:
                rows.append(["저장 평가의 양품 이름표", policy["savedNormalLabel"] or "지정 안 함"])
        rows.append(["판정 기준", report_cover.thresholds(policy, task)])
        if "savedThreshold" in policy:
            rows.append(["저장 평가 기준", report_cover.thresholds({"reviewThreshold": policy["savedThreshold"]}, task)])
        settings = ()
    else:
        settings = (("normalLabel", "양품 이름표"), ("reviewThreshold", "판정 기준값"),
                    ("defectThreshold", "불량 판정 기준값"))
    for key, name in (*settings, ("automaticPassSuspended", "자동 합격 보류")):
        value = policy.get(key)
        rows.append([name, ("예" if value else "아니오") if isinstance(value,bool) else value])
    if policy.get("automaticRejectHeld"):
        rows.append(["자동 불합격 중지", "예 · 불합격 후보도 사람이 확인합니다."])
    criterion = stored_values.pass_criterion(policy) or {}
    if criterion.get("rule") in PASS_RULE_LABELS:
        rows.append(["자동 합격 기준", PASS_RULE_LABELS[criterion["rule"]]])
    if criterion.get("reason") and not policy.get("autoOkOverride"):
        rows.append([f"자동 합격 {report_cover.reason_word(criterion)}", criterion["reason"]])
    if exception := policy.get("autoOkOverride"):
        rows.append(["자동 합격 예외 사유",exception.get("writtenReason") or exception.get("reason")])
        rows.append(["예외 승인자",person(exception.get("actor"))])
    return rows


def header(project, model_id, entry, generated, person, zone, *, sorting=False, inspection_spec=None):
    current = model_reference(project, model_id, entry=entry, zone=zone)
    saved = inspection_model_name(inspection_spec, zone, entry) if inspection_spec else None
    created = ((inspection_spec or {}).get("policy") or {}).get("modelCreatedAt")
    if not created and entry.get("created_at"):
        created = datetime.fromtimestamp(entry["created_at"], timezone.utc)
    return Table("보고서 정보", ("항목","내용"), [
        ["프로젝트",project["name"]], ["검사 유형","종류 분류" if sorting else task_title(project)],
        ["모델",saved or current], ["모델 번호",model_number(model_id)],
        *([["현재 모델 이름",current]] if saved and entry and saved != current else []),
        ["모델 생성 시각",local_timestamp(created, zone)],
        ["학습 작업자",person(entry.get("created_by"))],
        ["학습 데이터 검토자",", ".join(map(person, entry.get("reviewedBy") or [])) or None],
        *([["가져온 이름표","가져온 사람: " + ", ".join(map(person, entry["importedBy"]))]] if entry.get("importedBy") else []),
        ["보고서 생성 시각",local_timestamp(generated, zone)],
        # Every time in the report is rendered in this zone; the stored records stay in UTC.
        ["시각 표시 시간대",zone_label(zone)],
    ])


def truth_label(task, value):
    if task == "classification":
        return value
    return {"OK": "양품", "NG": "불량", "good": "양품", "defect": "불량"}.get(value, value)


def class_counts(task, result, rows, *, limited=False):
    title = "불량 종류별 집계 · 남은 박스만 집계" if limited else "불량 종류별 집계"
    table = Table(title, ("종류","항목","값"))
    for cls, metrics in result.get("perClass", {}).items():
        table.rows.extend([cls,METRICS.get(k,k),v] for k,v in metrics.items())
    if (matrix := result.get("confusion")) and matrix.get("cells"):
        for cls, cells, i in zip(matrix["labels"],matrix["cells"],range(len(matrix["labels"])),strict=True):
            table.rows.extend(([cls,"정답 사진",sum(cells)],[cls,"맞게 분류",cells[i]],
                               [cls,"다르게 분류",sum(cells)-cells[i]]))
    if not table.rows:
        counts = Counter((r["truth"],r["verdict"]) for r in rows if r["truth"] is not None)
        table.rows.extend([truth_label(task,cls),label(decision),count] for (cls,decision),count in counts.items())
    return table


def detection_rows(project, model_id, result, *, suspended=False):
    from backend.engine.getitune_detection import Detector
    evaluation = stored_results.detector(project, model_id, result["validationPolicy"]["effectiveThreshold"])
    from .localization_gate import shown_scores
    raw = shown_scores(evaluation)
    samples = Detector(project, model_id).evaluation_rows(evaluation.get("split") or "val")["rows"]
    if len(raw) != len(samples):
        return []
    policy = result["validationPolicy"]
    threshold = policy["effectiveThreshold"]
    floor = min(threshold,max(.3,threshold-.2))
    allow_ok = policy["passEvidence"]["allowAutomaticPass"] and not suspended
    mistakes = {m["photoId"]:m for m in result["mistakes"]}
    rows = []
    for (_,_,_,pid,name), (defect, score, overflow) in zip(samples,raw,strict=True):
        decision = verdict.detection_verdict([] if score is None else [{"confidence":score}],threshold)
        if overflow is not None and overflow >= floor:
            decision = "REVIEW"
        before_guard = decision
        decision = verdict.routed(decision, not allow_ok)
        mistake = mistakes.get(pid,{})
        rows.append(dict(photoId=pid,name=name,truth="NG" if defect else "OK",verdict=decision,defective=defect,
                         verdictAtThreshold=before_guard, score=score, truncated=overflow is not None and overflow >= floor,
                         missedObjects=len(mistake.get("missed",[])),falseObjects=len(mistake.get("false",[]))))
    return rows


def rows_for_model(project, model_id, result, entry, state, policy):
    task = project["task"]
    if "photos" in result:
        split = result.get("split") or "test"
        replayed = task == "segmentation" and not policy.get("patch") and policy.get("reviewThreshold") is not None
        if replayed:   # the places and the verdicts at the criterion in use, as the summary and the table of the classes
            from .localization_gate import counted_at
            result = counted_at(result, policy["reviewThreshold"])
        rows = []
        for row in result["photos"]:
            if row.get("split") != split:
                continue
            truth = row.get("truth") or row.get("label")
            defect = row.get("defective")
            if defect is None and row.get("label") in ("good","defect"):
                defect = row["label"] == "defect"
            pid = row.get("photoId")
            if not pid and truth and row.get("name"):
                pid = entry.get("photos",{}).get(f"{truth}/{row['name']}")
            operating = row.get("verdict")
            if replayed:
                # Keep the training evaluation immutable. Replay its scores against
                # the same threshold and hold a new inspection would receive.
                from backend.engine.segmentation_runtime import decision
                score = row.get("score")
                if score is None:
                    raw, operating = None, None
                else:
                    raw, operating = decision(score, policy["reviewThreshold"], {
                        "allowAutomaticPass": policy.get("automaticPassSuspended") is False,
                    })
                row = dict(row, verdictAtThreshold=raw)
            missed = (sum(count["missed"] for count in row["perClass"].values()) if replayed and isinstance(row.get("perClass"), dict)
                      else len(row["missedRegions"]) if "missedRegions" in row else None)
            if task == "anomaly" and policy.get("reviewThreshold") is not None and "defectThreshold" in policy:
                operating = anomaly.score_decision(
                    row.get("score"), policy["reviewThreshold"], policy["defectThreshold"],
                    suspended=policy.get("automaticPassSuspended") is not False,
                )
            rows.append(dict(row, photoId=pid, truth=truth or (None if defect is None else "NG" if defect else "OK"),
                             defective=defect, verdict=operating,
                             missedObjects=missed,
                             falseObjects=len(row["falseRegions"]) if "falseRegions" in row else None))
        return rows, bool(rows) and all(r["verdict"] is not None for r in rows)
    if task == "detection":
        if "training" in (result.get("unreadResults") or ()):
            return [], False  # The verdict of a photo needs its scores and the list, which do not tell the same any more.
        rows = detection_rows(project, model_id, result, suspended=policy.get("automaticPassSuspended") is not False)
        return rows, len(rows) == result.get("totalPhotos")
    # Older evaluations only kept mistakes. Retain their held-out confusion table
    # and clearly distinguish missing serving-policy counts from zero errors.
    raw = (entry.get("evaluation") or {}).get("predictionRows")
    if raw is None:
        return [dict(photoId=(r.get("photo") or {}).get("id"),name=r.get("name"),truth=r["truth"],
                     prediction=r["prediction"],verdict=None) for r in result.get("mistakes",[])], False
    if policy.get("mode") == "sorting":
        return [dict(row, verdict=None) for row in raw], False
    # Keep the original answers and predictions. Interpret both using the normal model class
    # resolved by the inspection recipe, even if the role has moved since training.
    from backend.engine.getitune_runtime import classifier
    model = classifier(model_id, Path(project["models_dir"]))
    classes = ((model.metadata.get("classes") if model else None)
               or (result.get("confusion") or {}).get("labels") or [r["truth"] for r in raw if r.get("truth")])
    normal = {policy["normalLabel"]} if policy.get("normalLabel") in classes else set()
    if not normal or policy.get("reviewThreshold") is None:
        return [dict(row, verdict=None, verdictAtThreshold=None, defective=None) for row in raw], False
    # No pass line: the ordinary decision, and a defect called good is missed (``verdict.called_good_counts``).
    ordinary = (result.get("settingsForecast") or {}).get("ordinaryThreshold")
    from .missed_evidence import still_missed
    kept = still_missed(project, model_id, {r["photoId"] for r in raw if r.get("photoId") and r["truth"] in normal})
    result_rows = []
    for row in raw:
        cutoff = policy["reviewThreshold"]
        if row["prediction"] not in normal and policy.get("defectThreshold") is not None:
            cutoff = policy["defectThreshold"]
        decision = verdict.verdict(row["prediction"],row.get("confidence"),normal,cutoff)
        before_guard = decision
        decision = verdict.routed(decision, policy.get("automaticPassSuspended"),
                                  reject_held=policy.get("automaticRejectHeld"))
        defective = row["truth"] not in normal or row.get("photoId") in kept
        if ordinary is not None and row["prediction"] in normal:
            before_guard = "OK" if defective else verdict.verdict(row["prediction"], row.get("confidence"), normal, ordinary)
        result_rows.append(dict(row, verdict=decision, verdictAtThreshold=before_guard, defective=defective))
    return result_rows, bool(normal and raw)


def reading_summary(result):
    table = Table("모델 평가 집계", ("집계 구분", "문자 영역", "정답 문자", "문자 편집 거리",
                                     "완전히 일치한 문자열", "문자 정확도", "문자열 정확도"))
    metrics = result.get("metrics") or {}
    for key, name in (("before", "학습 전 전체"), ("after", "학습 후 전체")):
        if overall := (metrics.get(key) or {}).get("all"):
            table.rows.append([name, *(overall.get(k) for k in (
                "crops", "characters", "edits", "exact", "characterAccuracy", "wholeStringAccuracy"
            ))])
    if not table.rows:
        table.rows.append(["미측정", None, None, None, None, None, None])
    return table


def restoration_summary(result):
    table = Table("모델 평가 집계", ("집계 구분", "사진", "복원 단계", "PSNR (dB)", "SSIM", "선명도"))
    metrics = result.get("restorationMetrics") or {}
    for split in ("val", "test"):
        if cohort := metrics.get(split):
            for key, name in (("before", "복원 전"), ("after", "복원 후")):
                if scores := cohort.get(key):
                    table.rows.append([SPLITS[split], cohort.get("total"), name,
                                       *(scores.get(k) for k in ("psnrDb", "ssim", "laplacianVariance"))])
    if not table.rows:
        table.rows.append(["미측정", None, None, None, None, None])
    return table


def model_rows(request, project, model_id, *, recorded_result=None):
    """The model report's evaluation photos with the operating verdict each one takes under the current policy.

    The routing forecast reads the same rows, so the report, the forecast and inspection share one rule
    (verdict.routed). Returns (result, state, entry, policy, rows, policy_known)."""
    result = recorded_result if recorded_result is not None else routes.model_results(project["id"],model_id,request)
    from . import model_manifests
    state = model_manifests.model_state(project, model_id)
    entry = stored_results.row(project, model_id, state["jobs"][model_id])
    if entry.get("deletedAt") or project["task"] in ("text_reading", "image_enhancement"):
        return result, state, entry, {}, [], False
    # The manifest supplies the evaluation cohort. Decisions must use the same
    # project controls as an inspection started now, including any later holds.
    policy = {}
    segmentation = project["task"] == "segmentation" and result.get("family") != "patch"
    replay = project["task"] in ("anomaly", "classification") or segmentation or (
        project["task"] == "detection" and result.get("family") != "patch")
    if entry.get("manifestDigest") and not entry.get("deletedAt"):
        if replay:
            recipe = inspection.freeze_policy(project, model_id)
            policy = recipe["policy"] or {}
            if recipe.get("mode") == "sorting":
                # With no good class the inspection worker tests the project cutoff, even for a trial run.
                policy = dict(mode="sorting", reviewThreshold=store.review_threshold(recipe["policyState"]))
            elif project["task"] == "classification" and inspection.lacks_one_good_class(
                    project, recipe["policyState"], model_id=model_id, learned=(result.get("confusion") or {}).get("labels")):
                # At every door each photo of such a model goes to a person, its rejects too, for this reason.
                policy.update(automaticPassSuspended=True, fieldReason="normal_label_changed", everyPhotoAsked=(
                    "normal_label_required" if recipe["policyState"].get("normalLabelRequired") else "normal_label_changed"))
        else:
            policy = inspection.run_policy(project, model_id, state) or {}
    if (result.get("validationPolicy") or {}).get("noPassLine"):
        policy["noPassLine"] = True
    if result.get("family") == "patch":
        policy["patch"] = True
    elif project["task"] == "classification" and policy.get("normalLabel"):
        original = store.normal_names(state)
        others = label_names.apart(state)
        if original != [] and label_names.meaning(policy["normalLabel"], others) not in {
                label_names.meaning(name, others) for name in original or ()}:
            policy["savedNormalLabel"] = store.normal_label(state)
    if (segmentation and result.get("threshold") is not None and policy.get("reviewThreshold") is not None
            and result["threshold"] != policy["reviewThreshold"]):
        policy["savedThreshold"] = result["threshold"]
    unread = "training" in (result.get("unreadResults") or ())
    if project["task"] == "detection" and unread:
        policy["automaticPassSuspended"] = True
    elif project["task"] == "detection" and "validationPolicy" in result:
        # Validation reuses these scores only under this cutoff. Never undo a later
        # regional or operating hold because the validation table alone would allow a pass.
        applied = result["validationPolicy"]
        if not applied["passEvidence"]["allowAutomaticPass"]:
            policy["automaticPassSuspended"] = True
        if policy.get("reviewThreshold") != applied["effectiveThreshold"]:
            policy.pop("reviewThreshold", None)
    if not replay and result.get("threshold") is not None:
        policy["reviewThreshold"] = result["threshold"]
    if not replay and "allowAutomaticPass" in (result.get("passEvidence") or {}):
        policy["automaticPassSuspended"] = not result["passEvidence"]["allowAutomaticPass"]
    from . import designation
    current = store.metadata(project)[0]
    if entry.get("manifestDigest") and not entry.get("deletedAt"):
        live = current.get(inspection_region.KEY)
        saved = state.get(inspection_region.APPLIED)
        context = inspection_region.pass_context(project, model_id, current)
        summary = context.get("regionEvaluation")
        if context.get("regionHold") and policy.get("mode") != "sorting":
            policy.update(context, automaticPassSuspended=True)
        if inspection_region.digest_of(live) != inspection_region.digest_of(saved):
            policy.update(context, regionMismatch="evaluated" if summary else "held")
            again = summary and summary.get("review") is not None and next(
                (item.get("metrics") for item in entry.get("evaluations") or () if item.get("id") == summary["evaluationId"]), None)
            work = review_counts.evaluation_work(again, policy.get("automaticPassSuspended") is not False) if again else None
            policy["regionNotice"] = report_cover.changed_region(saved, live, not summary, summary, work)
        elif context.get("regionHold") and summary:
            count = summary.get("missed")
            missed = f"{count:,}장" if count is not None else "미측정"
            policy["regionNotice"] = (
                f"{report_cover.region_label(live)}에서 다시 평가한 시험 사진 "
                f"{summary['evaluated']:,} / {summary['originalTotal']:,}장 · 놓친 불량 {missed}."
                # The report of a complete new evaluation has no scores of the training.
                + ("" if result.get("currentEvaluation") else " 사진별 점수는 학습 당시 이름표로 계산했습니다."))
        elif saved:
            policy["regionNotice"] = report_cover.region_label(saved)
    if not entry.get("deletedAt") and designation.needs_pretrained_file(project, model_id):
        weights = result.get("pretrainedWeights") or {}
        if weights.get("used"):
            policy["trainingNotice"] = ("학습에 사전 학습 파일을 사용했지만 운영 검사에 필요한 승인 기록을 확인할 수 없습니다. "
                                        "운영 모델로 지정할 수 없습니다.")
        elif weights.get("reason") == "server_disabled":
            policy["trainingNotice"] = "서버 실행 설정에서 사전 학습을 켠 뒤 승인된 파일로 다시 학습하십시오."
        else:
            policy["trainingNotice"] = "승인된 사전 학습 파일을 확인하고 다시 학습하십시오."
        policy["automaticPassSuspended"] = True
    if current.get("activeModelId") == model_id:
        criterion = designation.model_criterion(project, current, model_id, designation.stored_pass_facts(project, current, model_id))
        policy["passCriterion"] = criterion
        if criterion["rule"] == "held":
            policy["automaticPassSuspended"] = True
    rows, policy_known = [], False
    if not entry.get("deletedAt") and (entry.get("manifestDigest") or project["task"] != "detection"):
        rows, policy_known = missed_evidence.or_unknown(
            project, model_id, lambda: rows_for_model(project,model_id,result,entry,state,policy), (rows, policy_known))
    if replay and entry.get("manifestDigest") and policy.get("reviewThreshold") is None:
        rows = [dict(row, verdict=None) for row in rows]
        policy_known = False
    if policy.get("everyPhotoAsked"):
        # Which of them the model misses is not measured: nobody can tell which of its answers mean good.
        rows = [dict(row, verdict="REVIEW", verdictAtThreshold=None, defective=None, reason=policy["everyPhotoAsked"]) for row in rows]
        policy_known = bool(rows)
    from .model_use import display
    use = display(project, current, model_id, result, policy, rows, policy_known)
    return dict(result, modelUse=use), state, entry, policy, rows, policy_known


def _classification_validation_line(project, model_id, entry, current, facts, validation):
    """Only pair counts from the same assessment. Older reports can lack the scored rows."""
    from . import classification_assessment
    from .missed_evidence import keep_misses
    state = store.copied(store.without_photos(current, store.metadata(project)[1]), jobs={model_id: entry})
    assessment = missed_evidence.or_unknown(
        project, model_id, lambda: classification_assessment.read(project, state, model_id, entry))
    raw = "미측정"
    if (assessment and assessment.policy["counts"] == validation
            and keep_misses(project, state, model_id, entry, assessment.facts("test"), assessment) == facts
            and (measured := assessment.facts("val"))):
        raw = f"{measured['misclassifiedDefects']:,}장"
    return (f"불량을 양품으로 오분류 {raw} · 검증에서 놓친 불량 {validation['missed']:,}장"
            f" (불량 {validation['defects']:,}장 중, 자동 합격 보류 전)")


def make_model(request, project, model_id, generated, job_id=None):
    from . import model_manifests
    result, state, entry, policy, rows, policy_known = model_rows(request, project, model_id)
    person = report_person(request)
    zone = display_zone(request)
    sorting = policy.get("mode") == "sorting"
    info = header(project,model_id,entry,generated,person,zone,sorting=sorting)
    cover_facts = dict(project=project, model_id=model_id, entry=entry, result=result,
                       generated=report_first_page.in_zone(local_timestamp(generated, zone), zone), document=document_number(job_id),
                       person=person, zone=zone, current=store.metadata(project)[0], title="모델 결과 보고서")
    deleted = bool(entry.get("deletedAt"))
    if deleted:
        info.rows.extend(report_cover.deletion_facts(entry, zone))
    if project["task"] in ("text_reading", "image_enhancement"):
        summary = reading_summary(result) if project["task"] == "text_reading" else restoration_summary(result)
        if project["task"] == "image_enhancement":
            info.rows.append(["입력 방식", report_cover.restoration_input(result)])
        tables = Tables([info, summary])
        tables.cover = report_cover.measure_cover(**cover_facts)
        return tables
    if deleted:
        split, total = report_cover.retained_scope(result)
    else:
        split = result.get("split") or ("test" if "independent" in result else None)
        total = report_cover.evaluated_photos(result, rows)
    overlap = bool(result.get("usedForSelection") or split == "val")
    sources = ("모델 선택에도 사용한 검증 사진" if overlap else
               "학습·모델 선택과 분리된 시험 사진" if split == "test" else "보류 사진 근거 기록 없음")
    if deleted and not split:
        sources = "평가 사진 구분 미확인"
    since = report_first_page.since_training(project, model_id, entry, result, split, zone)
    cover_facts["result"] = dict(result, sinceTraining=since)
    info.rows.extend([["집계 근거",sources],["평가 사진",total if total is not None else "알 수 없음" if result.get("unreadResults") else "미측정"],
                      ["데이터 변경", since["word"]]])
    info.rows.extend([name+" 사진", (entry.get("splitCounts") or {}).get(key)] for key,name in SPLITS.items())
    if policy.get("regionNotice"):
        info.rows.append(["검사 영역", policy["regionNotice"]])
    from . import evaluation_orientation
    # Without this the report of a model whose figures stand would not say why it passes nothing.
    learned = None if deleted or sorting else evaluation_orientation.training(project, model_id, entry)
    if learned:
        learned = evaluation_orientation.training_sentence(learned)
        info.rows.append([report_cover.LEARNED, learned])
    if not deleted and (fresh := result.get("currentEvaluation")):
        scores = fresh["metrics"]
        date = local_timestamp(fresh["evaluatedAt"], zone)
        judged = scores.get("goods") is not None or scores.get("defects") is not None   # as in model_use.retested
        numbers = [("시험 사진", fresh["evaluated"])]
        if scores.get("defects") is not None:
            numbers.append(("불량 사진", scores["defects"]))
        if scores.get("wrong") is not None:
            numbers.append(("정답과 같게 분류한 사진", fresh["evaluated"] - scores["wrong"]))
        # Without a good label there is no reject and no missed defect.
        if judged or scores.get("wrong") is None:
            numbers.append(("놓친 불량", scores.get("missed")))
        if judged:
            numbers.append(("과검출", scores.get("falseRejects")))
        measured = next((item.get("metrics") for item in entry.get("evaluations") or () if item.get("id") == fresh.get("id")), None)
        work = review_counts.evaluation_work(measured or scores, bool(measured) and policy.get("automaticPassSuspended") is not False)
        info.rows.extend([["현재 기준으로 다시 평가", date]] +
                         [[name, value if value is not None else "미측정"]
                          for name, value in [*numbers, *review_counts.work_rows(work, sorting=not judged)]])
        tables = Tables([info])
        cover = report_cover.model_cover(**cover_facts, rows=[], policy=policy, policy_known=False,
                                         sources="시험 사진 재평가", learned=learned, evaluated=fresh["evaluated"])
        cover.kpis = [report_cover.Kpi(name, str(value) + "장" if value is not None else "미측정",
                                      f"{parts} · {date}" if parts else date, "review")
                      for name, value, parts in [*((*number, None) for number in numbers),
                                                 review_counts.work_figure(work, sorting=not judged)]
                      # The first page has room for five. The table above keeps this one.
                      if name != "정답과 같게 분류한 사진" or not judged or scores.get("defects") is None]
        cover.notes = [f"{date}에 현재 기준으로 다시 평가했습니다. 이 평가는 자동 합격의 근거로 쓰지 않습니다."]
        cover.charts = []
        tables.cover = cover
        return tables
    if not deleted and (again := result.get("evaluationRequired") or evaluation_orientation.required(project, model_id, entry)):
        if policy.get("everyPhotoAsked") in ("normal_label_changed", "normal_label_required") and policy_known:
            # A hold requiring every photo to be checked is a fact even without any valid performance figure.
            info.rows.extend([["판정 기준", report_cover.HELD_REASONS[policy["everyPhotoAsked"]]],
                              *([name, value if value is not None else "미측정"] for name, value in review_counts.work_rows(
                                  report_cover.photo_work(project["task"], rows, policy))),
                              ["자동 합격 보류 전 판정에서 합격한 불량 사진", "미측정"]])
        return _unproven_model(info, again, policy, sources, sorting=sorting, learned=learned, **cover_facts)
    if (deleted and project["task"] == "classification" and not result.get("evaluationFacts")
            and (result.get("confusion") or result.get("correct") is not None)):
        return report_sorting.retained_model(info, sources, **cover_facts)
    if sorting:
        return report_sorting.make_model(info, rows, policy, sources, **cover_facts)
    if policy.get("trainingNotice"):
        from .display_names import TRIAL_NOTICE
        info.rows.extend([["검사 구분", TRIAL_NOTICE], ["사용 제한", policy["trainingNotice"]]])
    evaluation = policy.get("regionEvaluation")
    if evaluation or policy.get("regionMismatch"):
        scope = "학습 당시 검사 영역" if policy.get("regionMismatch") else "학습 당시 이름표"
        info.rows.append(["판정 집계 범위", scope])
        if evaluation:
            count = evaluation.get("missed")
            info.rows.append(["재평가 · 놓친 불량", count if count is not None else "미측정"])
    if not deleted:
        info.rows.extend(policy_rows(policy, person, project["task"]))
    is_anomaly = project["task"] == "anomaly"
    if is_anomaly and not deleted and report_sorting.valid_score(result.get("threshold")):
        info.rows.append(["시험 기준", f"이상 점수 {result['threshold']} 이상도 운영 기준에 따라 재검할 수 있습니다."])
    missed = sum(r.get("defective") is True and r["verdict"] == "OK" for r in rows)
    rejected = sum(r.get("defective") is False and r["verdict"] == "NG" for r in rows)
    cutoff_misses = sum(r.get("defective") is True and r.get("verdictAtThreshold") == "OK" for r in rows)
    cutoff_known = policy_known and all(r.get("verdictAtThreshold") is not None for r in rows)
    from .localization_gate import incomplete
    limited = project["task"] == "detection" and (incomplete(result) or any(r.get("truncated") for r in rows))
    facts = {} if limited else (result.get("evaluationFacts") or {})
    if limited:
        info.rows.append(["집계 제한", "박스 수 한도를 넘은 사진이 있어 놓친 불량과 과검출을 측정하지 못했습니다."])
    if facts:
        info.rows.extend([["불량 사진 집계", SPLITS.get(facts["split"], facts["split"])],
                          ["집계 사진", facts["total"]], ["불량 사진", facts["defects"]]])
        if facts.get("misclassifiedDefects") is not None:
            info.rows.append(["불량을 양품으로 오분류", facts["misclassifiedDefects"] if facts["defects"] else "미측정"])
        info.rows.append(["놓친 불량", facts["missed"] if facts["defects"] else "미측정"])
        if facts.get("misclassifiedDefects") is not None:
            validation = (result.get("validationPolicy") or {}).get("counts") or {}
            if facts["split"] == "test" and validation.get("defects"):
                info.rows.append(["검증 사진", _classification_validation_line(
                    project, model_id, entry, cover_facts["current"], facts, validation)])
        if facts.get("missedLocations") is not None:
            # A separate figure, never under the missed-defect name: the photo may still have been rejected.
            info.rows.append(["위치를 찾지 못한 불량 사진", facts["missedLocations"]])
    elif result.get("unreadResults"):
        info.rows.extend([["집계 제한", "저장된 평가 결과에 읽을 수 없는 부분이 있어 놓친 불량이 몇 장인지 알 수 없습니다."],
                          ["놓친 불량", "알 수 없음"]])
        cutoff_known = False
        policy_known = policy_known and "training" not in result["unreadResults"]  # As on the cover: the rows are not all.
    else:
        info.rows.append(["놓친 불량", "미측정"])
    if deleted:
        overcalls = report_cover.retained_overcalls(result, limited)
        info.rows.extend([["과검출 (저장 평가)", overcalls if overcalls is not None else "미측정"],
                          [review_counts.NAMES["all"], "미측정"], ["사진별 판정", "모델을 삭제해 다시 계산할 수 없습니다."]])
        counts = class_counts(project["task"], result, [], limited=limited)
        tables = Tables([info, counts] if counts.rows else [info])
        tables.cover = report_cover.model_cover(**cover_facts, rows=[], policy={}, policy_known=False, sources=sources)
        return tables
    has_defects = not limited and not result.get("unreadResults") and any(r.get("defective") is True for r in rows)
    has_goods = not limited and not result.get("unreadResults") and any(r.get("defective") is False for r in rows)
    if is_anomaly:
        overcalls = report_cover.anomaly_overcalls(result, entry, rows)
        info.rows.append(["과검출 (시험 기준 이상인 양품)", overcalls if overcalls is not None else "미측정"])
    reject_label = "운영 판정에서 불합격한 양품" if is_anomaly else "과검출 (양품을 불합격으로 판정)"
    info.rows.extend([["자동 합격 보류를 적용한 판정에서 합격한 불량 사진", missed if policy_known and has_defects else "미측정"],
                      [reject_label, rejected if policy_known and has_goods else "미측정"],
                      *([name, value if value is not None else "미측정"] for name, value in review_counts.work_rows(
                          report_cover.photo_work(project["task"], rows, policy) if policy_known else review_counts.UNKNOWN)),
                      ["집계 범위", report_cover.MODEL_SCOPE],
                      ["자동 합격 보류 전 판정에서 합격한 불량 사진", cutoff_misses if cutoff_known and has_defects else "미측정"]])
    if project["task"] in ("segmentation","anomaly") and (split == "test" or (entry.get("splitCounts") or {}).get("test")):
        info.rows.append(["자동 합격 기준 검토","시험 사진이 자동 합격 중지 여부에 사용될 수 있습니다."])
    if not policy_known:
        info.rows.append(["판정 수 집계","양품 이름표 또는 사진별 판정 근거가 부족합니다."])
    columns = ("사진", "정답", "이상 점수", "시험 기준 대비", "운영 판정") if is_anomaly else (
        "사진", "정답", "모델 분류", "기준값 판정", "운영 판정",
    )
    patch = result.get("family") == "patch"
    if patch:
        names = ("모델 분류",) if project["task"] == "classification" else ()
        columns = ("사진", "정답", *names, "사진 점수", "자동 합격 보류 전", "운영 판정")
    spatial = project["task"] in ("detection", "segmentation") and not patch
    if spatial:
        title = "박스 최고 확신도" if project["task"] == "detection" else "영역 최고 확신도"
        columns = ("사진", "정답", title, "현재 기준 보류 전", "운영 판정", "찾지 못한 위치 수", "잘못 찾은 위치 수")
    name = ("비운영 검사 결과" if policy.get("trainingNotice") else
            "이전 영역 기준" if policy.get("regionMismatch") else report_cover.MODEL_DECISION)
    columns = tuple(name if c == "운영 판정" else c for c in columns)
    if evaluation and not policy.get("regionMismatch"):
        columns = tuple("학습 당시 정답" if c == "정답" else c for c in columns)
    evidence = Table("사진별 결과", columns)
    def missed_first(row):
        return not (row.get("missedObjects") or
                    (row.get("defective") is True and "OK" in (row["verdict"],row.get("verdictAtThreshold"))))
    for r in sorted(rows,key=missed_first):
        if not missed_first(r) and (p := state["photos"].get(r.get("photoId"))):
            image = thumb(model_manifests.object_path(project,p["sha256"]),store.v2_dir(project)) if entry.get("manifestDigest") else None
            if image:
                evidence.thumbnails[len(evidence.rows)] = image
        common = [r["name"], truth_label(project["task"], r.get("truth"))]
        if is_anomaly:
            position = {"OK": "미만", "NG": "이상"}.get(r.get("verdictAtThreshold"), "미측정")
            evidence.rows.append([*common, r.get("score"), position, label(r["verdict"])])
        elif patch:
            # A rounded score could cross the displayed cutoff in either export.
            if project["task"] == "classification":
                common.append(r.get("prediction"))
            score = r.get("score")
            evidence.rows.append([*common, str(score) if report_sorting.valid_score(score) else None,
                                  label(r.get("verdictAtThreshold")), label(r["verdict"])])
        else:
            prediction = r.get("prediction")
            if spatial:
                prediction = report_sorting.photo_confidence(r.get("score"), policy.get("reviewThreshold"))
                if project["task"] == "detection":
                    if "score" in r and r["score"] is None:
                        prediction = "박스 없음"
                    if r.get("truncated"):
                        prediction = (prediction or "기록 없음") + " · 박스 수 한도 초과"
            row = [*common, prediction, label(r.get("verdictAtThreshold")), label(r["verdict"])]
            if spatial:
                if r.get("truncated"):
                    row.extend(["미측정", "미측정"])
                else:
                    row.extend([r.get("missedObjects"), r.get("falseObjects")])
            evidence.rows.append(row)
    shown = result
    if project["task"] == "segmentation":
        from .localization_gate import counted_at
        shown = counted_at(result, store.review_threshold(cover_facts["current"]))   # as the figures above the table
    tables = Tables([info,class_counts(project["task"],shown,rows,limited=limited),evidence])
    tables.cover = report_cover.model_cover(**cover_facts, rows=rows, policy=policy, policy_known=policy_known,
                                            sources=sources, learned=learned)
    return tables


def _unproven_model(info, again, policy, sources, *, sorting, result, zone, learned=None, **cover_facts):
    """No current figure from an evaluation that did not measure what inspection judges. Its counts are kept as a
    dated record in a table of their own."""
    from . import evaluation_orientation
    reason = evaluation_orientation.sentence(again)
    head = evaluation_orientation.WAITING if again.get("checking") else evaluation_orientation.AGAIN
    figures = ("다르게 분류", "재검 예상") if sorting else ("놓친 불량", "과검출", review_counts.NAMES["all"])
    note = reason + ("" if again.get("checking") or again.get("status") == "unknown" else
                     " 다시 평가한 결과는 결과 화면의 평가 기록에 있습니다." if again["reevaluatedAt"]
                     else " 다시 평가하십시오." if again["canReevaluate"] else " 다시 평가할 시험 사진이 없으므로 다시 학습하십시오.")
    info.rows.extend([[head, note]] + [[name, head] for name in figures])
    facts = result.get("evaluationFacts") or {}
    record = Table("이전 평가 기록 · 현재 검사 성능 아님", ("항목", "값"))
    record.rows.extend([
        ["평가 시각", local_timestamp(again["evaluatedAt"], zone) or "기록 없음"],
        ["평가 사진", facts.get("total", result.get("total"))],
        *([] if sorting else [["불량 사진", facts.get("defects", "미측정")],
                              ["놓친 불량", facts.get("missed") if facts.get("defects") else "미측정"]]),
        ["정답과 같게 분류한 사진", result.get("correct")], ["사용 제한", reason]])
    tables = Tables([info, record])
    # Apply the change note after replacing the KPIs. No wording about training-time figures when none are shown.
    from . import report_first_page
    bare = {k: v for k, v in result.items() if k not in ("evaluationFacts", "confusion", "photos", "mistakes", "sinceTraining")}
    if sorting:   # nothing about missed defects or automatic pass
        cover = report_sorting.make_model(info, [], policy, sources, **cover_facts, zone=zone, result=bare).cover
    else:
        cover = report_cover.model_cover(**cover_facts, zone=zone, result=bare, rows=[], policy=policy, policy_known=False,
                                         sources=sources, learned=learned)
    cover.kpis = [report_cover.Kpi(name, head, reason, "review")
                  for name in (figures if sorting else ("놓친 불량", review_counts.NAMES["all"], "과검출"))]
    cover.notes = [f"저장된 평가: {note}"] + ([f"{report_cover.LEARNED}: {learned}"] if learned else [])
    tables.cover = report_first_page.of_training_time(cover, result.get("sinceTraining"))
    return tables


def table_exists(db, name):
    return bool(db.execute("select 1 from sqlite_master where type='table' and name=?",(name,)).fetchone())


def inspection_checks(current, jid, histories, human, person, timestamp):
    table = Table("두 사람 확인 이력", ("사진 번호", "판정 차수", "첫 판정", "첫 확인자", "두 번째 확인자", "확인 결과", "확인 시각",
                                      "첫 확인자의 이름과 의견 표시 여부"))
    results = current.get("reviewResults", {})
    if not isinstance(results, dict):
        return table, "두 사람 확인 기록을 읽을 수 없습니다."
    prefix = f"second/inspection/{jid}-"
    total = sum(key.startswith(prefix) for key in results)
    if not total:
        return table, None
    # The sample rate may have changed. Match the stored check without resampling or
    # transferring an earlier opinion to a later correction of the same photo.
    agreed = withdrawn = 0
    for pid, revisions in histories.items():
        for row in revisions:
            key = f"{prefix}{pid}/{row['revision']}"
            for given in review_claims.undone_answers(current, key):
                if review_claims.second_check_matches(given, key, jid, row):
                    withdrawn += 1   # its author took it back: listed, and no agreement in any number
                    table.rows.append([pid, row["revision"], human(pid, row["decision"]), person(row["actor"]),
                                       person(given["who"]), f"동의 후 되돌림({timestamp(given['undone']['at'])})",
                                       timestamp(given["at"]), review_claims.BASIS_LABELS[review_claims.basis_of(given)]])
            check = results.get(key)
            if not review_claims.second_check_matches(check, key, jid, row):
                continue
            agree = check["action"] == "agree"
            agreed += agree
            table.rows.append([pid, row["revision"], human(pid, row["decision"]), person(row["actor"]),
                               person(check["who"]), "동의" if agree else "다른 의견", timestamp(check["at"]),
                               review_claims.BASIS_LABELS[review_claims.basis_of(check)]])
    linked = len(table.rows)
    summary = f"동의 {agreed:,}건 · 다른 의견 {linked - agreed - withdrawn:,}건" if linked else "판정과 대조한 기록 없음"
    if withdrawn:
        summary += f" · 동의 후 되돌림 {withdrawn:,}건"
    if total > linked:
        summary += f" · 대조 불가 {total - linked:,}건"
    return table, summary


class InspectionPeriods:
    """One snapshot per designation, including consecutive changes before the next arrival."""

    def __init__(self, db, spec, zone):
        self.ends = []
        self.specs = []
        self.starts = [spec.get("createdAt")]
        if spec.get("watch") and table_exists(db, "watch_models"):
            for row in db.execute("select * from watch_models order by seq"):
                last = row["last_photo"]
                if type(last) is not int or last < (self.ends[-1] if self.ends else 0):
                    raise ValueError("실시간 검사 기준 변경 기록의 사진 번호가 올바르지 않습니다.")
                self.ends.append(last)
                self.starts.append(row["at"] if "at" in row.keys() else None)
                self.specs.append(stored_values.recipe(json.loads(row["previous_spec"])))
        self.specs.append(spec)
        self.models = [(model_number(s.get("modelId")), inspection_model_name(s, zone)) for s in self.specs]

    def photo(self, pid):
        index = bisect_left(self.ends, pid)
        return index + 1, *self.models[index]

    def ranges(self, db):
        first = 1
        last = db.execute("select coalesce(max(id),0) from photos").fetchone()[0]
        for end, spec in zip([*self.ends, last], self.specs, strict=True):
            yield first, end, spec
            first = end + 1

    def tables(self, db, task, person, timestamp):
        history = Table("검사 기준 변경 기록", ("구간", "적용 시작", "사진 번호", "모델 번호", "모델 이름", "검사 영역"))
        rules = Table("구간별 판정 기준", ("구간", "항목", "내용"))
        for i, (first, last, spec) in enumerate(self.ranges(db)):
            photos = "접수 없음" if last < first else f"{first:,}번" if first == last else f"{first:,}~{last:,}번"
            region = (spec.get("policyState") or {}).get(inspection_region.KEY)
            history.rows.append([i + 1, timestamp(self.starts[i], seconds=True), photos, *self.models[i], report_cover.region_label(region)])
            if spec.get("mode") == "sorting":
                rules.rows.append([i + 1, "재검 기준", report_sorting.threshold(spec.get("policy"))])
            else:
                rules.rows.extend([i + 1, *row] for row in policy_rows(spec.get("policy"), person, task))
        return history, rules


def recover_anomaly_thresholds(db, periods):
    # Older runs stored the reject edge only on a photo. Never copy it across
    # a model switch, even if a later interval has not received its first photo.
    for first, last, spec in periods.ranges(db):
        policy = spec.get("policy")
        if not policy or policy.get("defectThreshold") is not None:
            continue
        row = db.execute("""select result from photos where id between ? and ?
                            and json_type(result,'$.failThreshold') is not null order by id limit 1""",
                         (first, last)).fetchone()
        if row:
            policy["defectThreshold"] = json.loads(row[0])["failThreshold"]


SPATIAL_COLUMNS = {"detection": "검출 박스 수", "segmentation": "분할 영역 수"}


def held_at_intake(db, actions):
    """Photos an earlier inspection's hold sent to a person when they were inspected, whatever the model said then.

    Before the first action the hold is the present one; that action keeps the photo as it was until then
    (photo_history.keep_base). An undo later puts a photo back to a person, which is not where it started."""
    acted = table_exists(db, "decisions")
    present = """select pid from evidence where json_extract(details,'$.needsReview')=1
                 and json_extract(details,'$.inputIssue') is null and json_extract(details,'$.modelInputIssue') is null"""
    if acted:
        present += " and pid not in (select pid from decisions)"
    held = {row[0] for row in db.execute(present)} if table_exists(db, "evidence") else set()
    held.update(pid for (pid, revision), action in actions.items()
                if revision == 0 and action and action.get("needsReview"))
    return held


def blind_sample(value):
    # Older watches can carry assignment metadata on a closed automatic decision or a
    # sorted class. Only an actual audit review is blind, in a report including after confirmation.
    return (value.get("reason") == "audit_sample"
            or field_evidence.audited(value) and value.get("verdict") == "REVIEW"
            or inspection.undecided_sample(value))


def _good_answer(periods, pid):
    """The good label of the model that judged this photo."""
    policy = periods.specs[bisect_left(periods.ends, pid)].get("policy")
    return policy.get("normalLabel") if isinstance(policy, dict) else None


def inspection_prediction(value, task, *, processed=True):
    """Report the stored output, never infer a count from a held or corrected verdict."""
    if blind_sample(value):
        return "표본 확인"
    if task not in SPATIAL_COLUMNS:
        return value.get("score" if task == "anomaly" else "prediction")
    if not processed:
        return "미처리"
    findings = value.get("boxes" if task == "detection" else "regions")
    if (inspection.failed(value) or not isinstance(findings, list)
            or not all(isinstance(item, dict) and item for item in findings)):
        return "확인 불가"
    if value.get("truncated") or value.get("reason") == "box_limit":
        return f"일부 {len(findings):,}개" if findings else "확인 불가"
    return len(findings)


REJECT_CHECKS = {review_claims.CHECK_LABELS["pending"]: "두 사람 확인 대기",
                 review_claims.CHECK_LABELS["unmatched"]: "두 사람 확인 · 기록 대조 필요"}


def settled_state(final, check):
    """What a photo without a hold is waiting for, in the words of the screen. ``check``: its second-person word.

    A reject stands and stops the part at once, but it is not finished while its second person has not answered."""
    if final == "REVIEW":
        return "확인 대기"
    if final == "NG" and check in REJECT_CHECKS:
        return f"불합격으로 확정 · {REJECT_CHECKS[check]}"
    return "처리 완료"


def make_inspection(request, project, root, generated, job_id=None):
    inspection.inspection_counts.ensure(root)
    person = report_person(request)
    zone = display_zone(request)
    timestamp = partial(local_timestamp, zone=zone)
    jid = root.name
    with decision_records.beside_inspection(root.parent.parent) as ledger, inspection.connection(root) as db:
        # Second opinions and the decision journal are committed under this same lock.
        # Release it as soon as both snapshots are fixed, before walking the photos.
        with store.project_lock(project):
            db.execute("begin")
            spec = stored_values.run_spec(db)
            current = store.metadata(project)[0]
        settings = _settings(deepcopy(current))
        model_id = spec["modelId"]
        entry = inspection._model_entry(project,model_id)
        sorting = spec.get("mode") == "sorting"
        info = header(project, model_id, entry, generated, person, zone, sorting=sorting, inspection_spec=spec)
        periods = InspectionPeriods(db, spec, zone)
        if periods.ends:
            info.rows.insert(2, ["검사 기준 변경", f"{len(periods.ends):,}회 · 아래 모델과 기준은 마지막 구간입니다. 구간별로 ‘검사 기준 변경 기록’을 확인하십시오."])
        basis = "비운영 검사 및 사용자 확인 이력 · 현장 판정 아님" if spec.get("trial") else "현장 검사 및 사용자 판정 이력"
        info.rows.extend([["검사 작업",jid],["검사 접수 시각",timestamp(spec.get("createdAt"))],
                          ["입력 폴더",spec.get("folder")],["집계 근거",basis]])
        if region := (spec.get("policyState") or {}).get(inspection_region.KEY):
            info.rows.append(["검사 영역", report_cover.region_label(region)])
        # Settings nobody can read say nothing of the region; the column of the stops says that they are not read.
        region_note = (None if sorting or not pass_stops.settings_read(project)
                       else report_cover.outlived_region(spec, current))
        if region_note:
            info.rows.append(["현재 검사 영역", region_note])
        if sorting:
            info.rows.extend([["분류 방식",report_sorting.SCOPE],["재검 기준",report_sorting.threshold(spec.get("policy"))]])
        else:
            info.rows.append(["놓친 불량·과검출 근거","자동 판정을 뒤집은 기록만 집계했습니다. 전체 사진에 독립 정답은 없습니다."])
        info.rows.extend(["모델 "+name+" 사진", (entry.get("splitCounts") or {}).get(key)]
                         for key,name in SPLITS.items())
        is_anomaly = project["task"] == "anomaly"
        if is_anomaly:
            recover_anomaly_thresholds(db, periods)
        if not sorting:
            info.rows.extend(policy_rows(spec.get("policy"), person, project["task"]))
        task = project["task"]
        model_column = SPATIAL_COLUMNS.get(task, "이상 점수" if is_anomaly else "모델 분류")
        if task in SPATIAL_COLUMNS:
            info.rows.append([model_column, "모델이 표시한 후보 수입니다. 0이어도 불량이 없다는 뜻은 아닙니다. ‘일부’는 한도 안에서 기록한 수입니다."])
        decisions = Table("사진별 판정", ("번호","사진",model_column,"자동 판정","현재 판정","수정 판정",
                                        "검토자","검토 시각","이전 검사 ID","변경 차수","처리 상태"))
        if not sorting:
            decisions.columns += ("자동 합격 기준", CRITERION_REASON)
        changes = Table("판정 변경 이력", ("사진 번호","차수","동작","이전 판정","변경 판정","작업자","시각"))
        region_changes = Table("영역 변경 이력", ("사진 번호","영역 식별자","이전 판정","변경 판정","작업자","시각"))
        regions = Table("영역 검토", ("사진 번호","영역 번호","영역 식별자","판정","검토자","시각","이전 검사 ID"))
        has_history = table_exists(db,"decisions")
        histories = defaultdict(list)
        # A category may be named NG. Only an explicit processing failure closure means rejection.
        closures = set()
        if sorting and table_exists(db, "decision_notes"):
            closures = {
                r[0] for r in db.execute("select distinct pid from decision_notes")
            }

        def human(pid, value):
            return report_sorting.category(value) if sorting and pid not in closures else label(value)

        if has_history:
            for row in db.execute("select * from decisions order by pid, revision"):
                histories[row["pid"]].append(row)
                changes.rows.append([row["pid"],row["revision"],{"undo": "되돌림", "disagreement": "다른 의견", "settlement": "이견 정리"}.get(row["event"], "판정"),
                                     human(row["pid"],row["previous"]),human(row["pid"],row["decision"]),person(row["actor"]),timestamp(row["at"])])
        # The photo's own reader distinguishes an absent action (legacy) from an unreadable one.
        from . import photo_history
        actions = ({(pid, revision): action for pid, revision, action in photo_history.read_actions(db)}
                   if table_exists(db, "decision_actions") else {})
        disputes = report_first_page.Disputes(db, current, jid, spec, histories, human, changes, actions)
        if table_exists(db,"region_decisions"):
            for row in db.execute("select * from region_decisions order by pid,id"):
                region_changes.rows.append([row["pid"],row["evidenceHash"],label(row["previous"]),
                                            label(row["decision"]),person(row["actor"]),timestamp(row["at"])])
        misses, others, counts, reviewers = [], [], Counter(), set()
        outcomes, moments = [], [row[6] for row in changes.rows] + [row[5] for row in region_changes.rows]
        reviewers.update(row[5] for row in changes.rows if row[5])
        reviewers.update(row[4] for row in region_changes.rows if row[4])
        through, decided = decision_records.through_assistant(db), decision_records.decided_through_assistant(db)
        for row in changes.rows:   # beside the name, after the names were counted
            row[5] = decision_records.with_assistant(row[5], (row[0], row[1]) in through)
        by_photo = {}
        progress = review_claims.inspection_check_progress(db, current, jid, by_photo=by_photo)
        if progress:
            pending = progress["pending"]
            text = f"대상 {sum(progress.values()):,}장 중 대기 {pending:,}장 · 동의 {progress['agreed']:,}장"
            if progress["disagreed"]:
                text += f" · 다른 의견 {progress['disagreed']:,}장"
            if progress["unmatched"]:
                text += f" · 대조 불가 {progress['unmatched']:,}장"
            info.rows.append(["현재 판정의 두 사람 확인", text])
        checks, check_summary = inspection_checks(current, jid, histories, human, person, timestamp)
        if check_summary:
            info.rows.append(["두 사람 확인 이력", check_summary])
            reviewers.update(row[4] for row in checks.rows)
            for row in checks.rows:
                row[3] = decision_records.with_assistant(row[3], (row[0], row[1]) in through)
            moments.extend(row[6] for row in checks.rows)
        from .seen_values import PassViews
        human_passes = PassViews()
        intake_holds = held_at_intake(db, actions)
        # A pass that waits for its second person is no pass yet: the report shows it as waiting.
        unconfirmed, stopped, heading, stops = set(), {}, pass_stops.HEADING, None
        if not sorting:
            # A new report says the verdicts of now. Why a pass is none any more is named beside it.
            unconfirmed, stopped, stops = _standing(project, db, spec, jid, current, ledger)
            heading = stops.heading
            from . import operation_trends, record_recovery
            # The same per-photo facts as the operating totals. A later return to review cannot
            # turn an automatic pass at intake into a held pass candidate.
            intake = {
                identifier: (routed, operation_trends.held_as(dict(held=held, human=human_word, miss=miss)))
                for identifier, routed, held, human_word, miss in ledger.execute(
                    "select id,routed,held,human,miss from mes.trend_facts where id>=? and id<? and trial=0",
                    record_recovery.keys(jid))
            }
        standing, recorded = (set(unconfirmed), dict(stopped), heading), {}
        taken = report_first_page.TakenBack(actions, current, jid, histories, spec.get("createdAt"))
        for raw in db.execute("select * from photos order by id"):
            pid = raw["id"]
            stored = raw["decision"]
            value = inspection.values(raw) if raw["result"] is not None else dict(raw,verdict=None)
            details = read_evidence(db,pid) or {}
            if raw["result"] is not None:
                stored_values.apply_photo(value, periods.specs[bisect_left(periods.ends, pid)])
            value = inspection.checked_result(value, details)
            blocked = details.get("needsReview")
            waiting = pid in unconfirmed and not blocked
            stop = stopped.get(pid)
            state = ("미처리" if raw["result"] is None else
                     "두 사람 확인 대기" if waiting else
                     report_first_page.withdrawn_state(details) or "재검토 필요" if blocked and details.get("returnedFor") != SOURCE_WAITING else
                     "합격 보류 · 재검 필요" if stop else None)
            if value.get("reason") == stored_values.UNREADABLE:
                state = stored_values.MESSAGE
            if details.get("inputIssue") or details.get("modelInputIssue"):
                # Leave old confirmations in the history, never beside a current hold as a correction.
                details = dict(details, sourceRun=None, regions=[])
            automatic = value["verdict"] or value.get("prediction")
            override = value["decision"]
            now = dict(automatic=automatic, override=override)
            if not sorting:
                pass_stops.put(now, blocked or waiting or stop, ("override", "automatic"), ended=blocked and details.get("saidPass"))
            final = "REVIEW" if blocked else (now["override"] or now["automatic"])
            actor = person(value["reviewer"])
            if actor:
                reviewers.add(actor)
                actor = decision_records.with_assistant(actor, pid in decided)
            if stored and not histories.get(pid):
                changes.rows.append([pid,1,"기존 판정",None,human(pid,stored),person(raw["reviewer"]),timestamp(raw["reviewedAt"])])
            for index, region in enumerate(details.get("regions",[]),1):
                if region.get("decision"):
                    regions.rows.append([pid,index,region["evidenceHash"],label(region["decision"]),
                                         decision_records.with_assistant(person(region.get("reviewer")), region.get("viaAssistant")),
                                         timestamp(region.get("reviewedAt")),region.get("sourceRun")])
                    if region.get("reviewer"):
                        reviewers.add(person(region["reviewer"]))
            model_value = inspection_prediction(value, task, processed=raw["result"] is not None)
            if sorting:
                sorted_photo = report_sorting.inspection_outcome(value, blocked, inspection.failed(value))
                status = sorted_photo["status"]
                projected = sorted_photo["final"]
                row = [pid,value["name"],model_value,sorted_photo["automatic"],projected,human(pid,override),
                       actor,timestamp(value["reviewedAt"]),details.get("sourceRun"),inspection.decision_revision(db,value),
                       state or status]
                others.append(row)
                counts[("class",report_sorting.category(model_value) or sorted_photo["automatic"],projected)] += 1
                counts[status] += 1
                outcomes.append(sorted_photo)
                moments.append(timestamp(value["reviewedAt"]))
                continue
            if said := now.get(pass_stops.RECORDED):
                recorded[pid] = label(said)
            if final == override == "OK" and not details.get("sourceRun") and raw["result"] is not None:
                last = histories[pid][-1] if histories[pid] else None
                revision = last["revision"] if last else None
                if last and last["event"] in decision_records.RESTORING:
                    # An undo can restore an earlier pass. Use the same action as the photo record.
                    history = photo_history.History(db, pid, photo_history.row_of(db, pid), details, spec)
                    revision = (history.standing().get("top") or {}).get("rev")
                human_passes.count(actions.get((pid, revision)))
            taken.read(pid, automatic, value, final, waiting, details)
            row = [pid,value["name"],model_value,label(now["automatic"]),label(final),
                   review_claims.first_said("pending") if waiting and override == "OK" else label(now["override"]),
                   actor,timestamp(value["reviewedAt"]),details.get("sourceRun"),inspection.decision_revision(db,value),
                   state or settled_state(final, by_photo.get(pid))]
            criterion = value.get("passCriterion") or {}
            row.extend([PASS_RULE_LABELS.get(criterion.get("rule")), criterion.get("reason")])
            routed, held_as = intake.get(f"{jid}-{pid}", (pid in intake_holds, None))
            first = "REVIEW" if routed else automatic
            (misses if first == "OK" and final == "NG" else others).append(row)
            processed = raw["result"] is not None
            if processed:
                category = "표본 확인" if blind_sample(value) else value.get("prediction") or automatic
                counts[("class", category, final)] += 1
            else:
                counts[("class", "미처리", "미처리")] += 1
                counts["미처리"] += 1
            outcomes.append(dict(id=pid, automatic=automatic, first=first, final=final, override=override,
                                 heldMiss=held_as == "held_ng", processed=processed,
                                 calledGood=(processed and final == "NG" and project["task"] == "classification"
                                             and category is not None and category == _good_answer(periods, pid))))
            moments.append(timestamp(value["reviewedAt"]))
        decisions.rows = misses + others
        if progress:
            decisions.columns += ("두 사람 확인",)
            for row in decisions.rows:
                row.append(by_photo.get(row[0]))
        returned, disputed = taken.tell(recorded, stopped), disputes.facts(decisions.rows)
        if recorded:
            decisions.columns += (pass_stops.RECORDED_HEADING,)
            for row in decisions.rows:
                row.append(recorded.get(row[0]))
        if stopped:
            decisions.columns += (heading,)
            for row in decisions.rows:
                row.append((stopped.get(row[0]) or {}).get("message"))
        if periods.ends:
            decisions.columns += ("구간", "모델 번호")
            for row in decisions.rows:
                row.extend(periods.photo(row[0])[:2])
        for index, row in enumerate(misses):
            image = judged_thumb(root, row[0])
            if image:
                decisions.thumbnails[index] = image
        info.rows.append(["검사 사진",len(decisions.rows)])
        if sorting:
            info.rows.extend([key, counts[key]] for key in ("자동 분류","사람 확정","확인 대기","불합격 마감","미처리"))
        else:
            counted = review_counts.inspected((row["first"], row["final"], row["processed"]) for row in outcomes)
            info.rows.extend([["처리한 사진", counted["judged"]], ["미처리", counted["unprocessed"]]])
            opposing = report_cover.opposing_passes(outcomes)
            given = any(row["processed"] and row["first"] == "OK" for row in outcomes)
            info.rows.extend([["놓친 불량 정정", len(misses) if given else "자동 합격 없음"],
                              *([[report_cover.CALLED_GOOD, sum(row["calledGood"] for row in outcomes)]]
                                if project["task"] == "classification" else []),
                              ["모델 판단과 다르게 합격", len(opposing)],
                              ["처음 재검", counted["sent"]], ["확인 대기", counted["waiting"]]])
        info.rows.append(["검사 검토자",", ".join(sorted(reviewers)) or None])
        classes = Table("종류·판정별 집계", ("모델 분류·판정","현재 판정","사진 수"))
        classes.rows.extend([label(k[1]),label(k[2]),count] for k,count in counts.items() if isinstance(k,tuple))
        history = periods.tables(db, project["task"], person, timestamp) if periods.ends else ()
        tables = Tables([info, *history, classes, decisions, changes, regions, region_changes])
        if not sorting and opposing:
            tables.append(Table("모델 판단과 다르게 합격한 사진", ("사진 번호",), [[pid] for pid in opposing]))
        if checks.rows:
            tables.append(checks)
    from backend.engine.job_store import ledger
    try:
        finished = ledger().record(jid)["updated_ns"] / 1e9
        moments.append(local_timestamp(datetime.fromtimestamp(finished, timezone.utc), zone))
    except Exception:  # noqa: BLE001 - the run record may predate the ledger; the decisions still give a period
        pass
    tables.cover = report_cover.inspection_cover(
        project=project, spec=spec, entry=entry, photos=outcomes, reviewers=sorted(reviewers),
        started=timestamp(spec.get("createdAt")), ended=max(filter(None, moments), default=None),
        generated=report_first_page.in_zone(local_timestamp(generated, zone), zone), document=document_number(job_id), person=person, zone=zone,
        current=current, title="현장 검사 보고서", switches=len(periods.ends),
        returned=returned)
    if lines := human_passes.lines():
        tables.cover.facts.append(["사람이 준 합격", " · ".join(lines)])
    if progress:
        tables.cover.facts.append(["현재 판정의 두 사람 확인", text])
    tables.cover.facts.extend(disputed)
    if check_summary:
        tables.cover.facts.append([report_first_page.SECOND_ANSWERS, check_summary])
    if region_note:
        tables.cover.facts.append(["현재 검사 영역", region_note])
    tables.written_from = None if sorting else standing, settings, stops
    return tables


def _settings(state):
    """The project's settings without who is working on what at the moment, which no report says."""
    return {key: value for key, value in state.items() if key not in ("stateRevision", "reviewClaims", "labelClaimsReconciled")}


def _standing(project, db, spec, jid, state, ledger):
    """What the project and its ledger say about this inspection's passes: the photos that wait for a second person, why
    each other pass is none now, and who was asked (``pass_stops.Stops``)."""
    unconfirmed = review_claims.unconfirmed_passes(db, state, jid)
    facts = (f"{inspection.PASS_FACTS} from photos p left join evidence e on e.pid=p.id"
             if table_exists(db, "evidence") else inspection.NO_FACTS)
    stops = pass_stops.Stops(project, state, ledger)
    stops.ask_inspection(jid, db)
    # A pass whose record cannot be matched waits for no second person: it is named with that reason.
    asked = {pid for pid, outcome in review_claims.inspection_check_outcomes(db, state, jid, list(unconfirmed))
             if outcome == "pending"}
    stopped = inspection.handout_stops(
        db, stops, spec, jid, db.execute(f"select p.*, {facts} where p.result is not null"), asked)
    return unconfirmed - set(stopped), stopped, stops


@contextmanager
def issuing(project, root):
    """Around the writing of one inspection report. Gives ``issue(tables, publish)``: is everything still as the report
    was written? Then ``publish()`` runs before anything can change (True). Otherwise nothing is published (False) and
    the report has to be written again. A report that was issued stays as it is (``reports.issued``).

    Compared: the inspection (any commit), the project's settings, the ledger, and what was asked once for all passes,
    the files of the model among it (``Stops.asked_again``). The ledger gets a record with every line answer, so a
    commit there is no difference by itself: what it says about this inspection's passes is."""
    inspection.inspection_counts.ensure(root)
    with inspection.connection(root) as db, decision_records.connection(store.v2_dir(project)) as ledger:
        def versions():
            return (db.execute("pragma data_version").fetchone()[0],
                    ledger.execute("pragma mes.data_version").fetchone()[0])

        read = versions()

        def issue(tables, publish):
            standing, settings, stops = tables.written_from
            with store.project_lock(project):
                db.execute("begin immediate")
                try:
                    ledger.execute("begin immediate")
                    try:
                        now, state = versions(), store.metadata(project)[0]
                        if now[0] != read[0] or _settings(state) != settings:
                            return False
                        if stops is not None and not stops.asked_again(state, ledger):
                            return False
                        if now[1] != read[1] and standing is not None:
                            spec = stored_values.run_spec(db)
                            unconfirmed, stopped, asked = _standing(project, db, spec, root.name, state, ledger)
                            if (set(unconfirmed), stopped, asked.heading) != standing:
                                return False
                        publish()
                        return True
                    finally:
                        ledger.rollback()
                finally:
                    db.rollback()

        yield issue
