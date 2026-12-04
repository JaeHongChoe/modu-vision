"""Translate stored evaluation and inspection evidence into printable tables."""
from collections import Counter, defaultdict
from dataclasses import dataclass, field
import base64
import io
import json
from pathlib import Path

from PIL import Image, ImageOps

from . import inspection, routes, store, verdict
from .access import person_formatter
from .inspection_evidence import read as read_evidence

DECISIONS = {None:"—","OK":"합격","NG":"불합격","REVIEW":"재검","confirm":"결함 확인","dismiss":"결함 아님"}
SPLITS = {"train":"학습","val":"검증","test":"시험"}
METRICS = {"found":"검출", "missed":"미검", "false":"오검", "intersection":"교집합 픽셀",
           "union":"합집합 픽셀", "pixelIoU":"픽셀 IoU", "truthPixels":"정답 픽셀",
           "predictedPixels":"예측 픽셀", "matchedRegions":"일치 영역"}


def label(value):
    return DECISIONS.get(value, value)


@dataclass
class Table:
    name: str
    columns: tuple
    rows: list = field(default_factory=list)
    thumbnails: dict = field(default_factory=dict)


def thumb(path, root):
    if path is None or path.is_symlink() or not path.resolve().is_relative_to(root.resolve()):
        return None
    try:
        with Image.open(path) as image:
            picture = ImageOps.exif_transpose(image).convert("RGB")
            picture.thumbnail((200,150))
            data = io.BytesIO()
            picture.save(data, "JPEG", quality=75)
            return base64.b64encode(data.getvalue()).decode("ascii")
    except (OSError, ValueError, Image.DecompressionBombError):
        return None


def policy_rows(policy, person):
    if not policy:
        return [["기준", "기록 없음"]]
    rows = []
    for key, name in (
        ("normalLabel","정상 이름표"),("reviewThreshold","판정 기준값"),
        ("defectThreshold","결함 판정 기준값"),("automaticPassSuspended","자동 합격 중지"),
    ):
        value = policy.get(key)
        rows.append([name, ("예" if value else "아니오") if isinstance(value,bool) else value])
    if exception := policy.get("autoOkOverride"):
        rows.append(["자동 합격 예외 사유",exception.get("reason")])
        rows.append(["예외 승인자",person(exception.get("actor"))])
    return rows


def header(project, model_id, entry, generated, person):
    created = entry.get("created_at")
    return Table("보고서 정보", ("항목","내용"), [
        ["프로젝트",project["name"]], ["과제",{"classification":"분류","detection":"검출",
            "segmentation":"영역 표시","anomaly":"이상 탐지"}.get(project["task"],project["task"])],
        ["모델",entry.get("displayName") or model_id], ["모델 버전 ID",model_id],
        ["모델 생성 시각 (UTC)",routes._iso(round(created*1e9)) if created else None],
        ["학습 작업자",person(entry.get("created_by"))],
        ["학습 데이터 검토자",", ".join(map(person, entry.get("reviewedBy") or [])) or None],
        ["보고서 생성 시각 (UTC)",generated],
    ])


def class_counts(result, rows):
    table = Table("클래스별 집계", ("클래스","항목","값"))
    for cls, metrics in result.get("perClass", {}).items():
        table.rows.extend([cls,METRICS.get(k,k),v] for k,v in metrics.items())
    if matrix := result.get("confusion"):
        for cls, cells, i in zip(matrix["labels"],matrix["cells"],range(len(matrix["labels"])),strict=True):
            table.rows.extend(([cls,"정답 사진",sum(cells)],[cls,"맞게 분류",cells[i]],
                               [cls,"다르게 분류",sum(cells)-cells[i]]))
    if not table.rows:
        counts = Counter((r["truth"],r["verdict"]) for r in rows if r["truth"] is not None)
        table.rows.extend([label(cls),label(decision),count] for (cls,decision),count in counts.items())
    return table


def detection_rows(project, model_id, result):
    from backend.engine.getitune_detection import Detector
    detector = Detector(project,model_id)
    evaluation = detector.saved_evaluation()
    raw = evaluation["validationScores"]
    samples = [r for r in json.loads((detector.root/"getitune-input.json").read_text(encoding="utf-8"))["rows"]
               if r[2] == "val"]
    if len(raw) != len(samples):
        return []
    policy = result["validationPolicy"]
    threshold = policy["effectiveThreshold"]
    floor = min(threshold,max(.3,threshold-.2))
    allow_ok = policy["passEvidence"]["allowAutomaticPass"]
    mistakes = {m["photoId"]:m for m in result["mistakes"]}
    rows = []
    for (_,_,_,pid,name), (defect, score, overflow) in zip(samples,raw,strict=True):
        decision = verdict.detection_verdict([] if score is None else [{"confidence":score}],threshold)
        if overflow is not None and overflow >= floor:
            decision = "REVIEW"
        before_guard = decision
        if decision == "OK" and not allow_ok:
            decision = "REVIEW"
        mistake = mistakes.get(pid,{})
        rows.append(dict(photoId=pid,name=name,truth="NG" if defect else "OK",verdict=decision,defective=defect,
                         verdictAtThreshold=before_guard,
                         missedObjects=len(mistake.get("missed",[])),falseObjects=len(mistake.get("false",[]))))
    return rows


def rows_for_model(project, model_id, result, entry, state, policy):
    task = project["task"]
    if "photos" in result:
        split = result.get("split") or "test"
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
            rows.append(dict(row, photoId=pid, truth=truth or (None if defect is None else "NG" if defect else "OK"),
                             defective=defect, verdict=row.get("verdict"),
                             missedObjects=len(row["missedRegions"]) if "missedRegions" in row else None,
                             falseObjects=len(row["falseRegions"]) if "falseRegions" in row else None))
        return rows, bool(rows) and all(r["verdict"] is not None for r in rows)
    if task == "detection":
        rows = detection_rows(project,model_id,result)
        return rows, len(rows) == result.get("totalPhotos")
    # Older evaluations only kept mistakes. Retain their held-out confusion table
    # and clearly distinguish missing serving-policy counts from zero errors.
    raw = (entry.get("evaluation") or {}).get("predictionRows")
    if raw is None:
        return [dict(photoId=(r.get("photo") or {}).get("id"),name=r["name"],truth=r["truth"],
                     prediction=r["prediction"],verdict=None) for r in result.get("mistakes",[])], False
    classes = (result.get("confusion") or {}).get("labels") or [r["truth"] for r in raw if r.get("truth")]
    from backend.engine.getitune_runtime import classifier
    from backend.api.routes_evaluation import _evaluation_class_semantics
    model = classifier(model_id,Path(project["models_dir"]))
    roles = _evaluation_class_semantics(model.metadata,"classification")["roles"] if model else None
    normal = verdict.normal_classes(classes,store.normal_names(state),roles)
    if not policy:
        normal = set()
    result_rows = []
    for row in raw:
        cutoff = (policy.get("reviewThreshold") if row["prediction"] in normal
                  else policy.get("defectThreshold")) or 0
        decision = verdict.verdict(row["prediction"],row["confidence"],normal,cutoff)
        before_guard = decision
        if decision == "OK" and policy.get("automaticPassSuspended"):
            decision = "REVIEW"
        result_rows.append(dict(row, verdict=decision, verdictAtThreshold=before_guard,
                                defective=row["truth"] not in normal if normal else None))
    return result_rows, bool(normal and raw)


def make_model(request, project, model_id, generated):
    result = routes.model_results(project["id"],model_id,request)
    from . import model_manifests
    state = model_manifests.model_state(project, model_id)
    entry = state["jobs"][model_id]
    person = person_formatter(request)
    info = header(project,model_id,entry,generated,person)
    split = result.get("split") or ("test" if "independent" in result else None)
    overlap = bool(result.get("usedForSelection") or split == "val")
    policy = {} if not entry.get("manifestDigest") or entry.get("deletedAt") else (inspection.run_policy(project,model_id,state) or {})
    if project["task"] == "detection" and "validationPolicy" in result:
        applied = result["validationPolicy"]
        policy.update(reviewThreshold=applied["effectiveThreshold"],
                      automaticPassSuspended=not applied["passEvidence"]["allowAutomaticPass"])
    if result.get("threshold") is not None:
        policy["reviewThreshold"] = result["threshold"]
    if "allowAutomaticPass" in (result.get("passEvidence") or {}):
        policy["automaticPassSuspended"] = not result["passEvidence"]["allowAutomaticPass"]
    rows, policy_known = rows_for_model(project,model_id,result,entry,state,policy) if not entry.get("deletedAt") and (entry.get("manifestDigest") or project["task"] != "detection") else ([],False)
    sources = ("모델 선택에도 사용한 검증 사진" if overlap else
               "학습·모델 선택과 분리된 시험 사진" if split == "test" else "보류 사진 근거 기록 없음")
    info.rows.extend([["집계 근거",sources],["평가 사진",result.get("total",result.get("totalPhotos",len(rows)))],
                      ["데이터 변경", "있음" if result.get("stale") else "없음"]])
    info.rows.extend([name+" 사진", (entry.get("splitCounts") or {}).get(key)] for key,name in SPLITS.items())
    info.rows.extend(policy_rows(policy,person))
    missed = sum(r.get("defective") is True and r["verdict"] == "OK" for r in rows)
    rejected = sum(r.get("defective") is False and r["verdict"] == "NG" for r in rows)
    review = sum(r["verdict"] == "REVIEW" for r in rows)
    cutoff_misses = sum(r.get("defective") is True and r.get("verdictAtThreshold") == "OK" for r in rows)
    cutoff_known = policy_known and all(r.get("verdictAtThreshold") is not None for r in rows)
    info.rows.extend([["사진 미검",missed if policy_known else None],
                      ["사진 오탈락",rejected if policy_known else None],["재검",review if policy_known else None],
                      ["자동 합격 제한 적용 전 미검",cutoff_misses if cutoff_known else None]])
    if project["task"] in ("segmentation","anomaly"):
        info.rows.append(["자동 합격 기준 검토","시험 사진이 자동 합격 중지 여부에 사용될 수 있습니다."])
    if not policy_known:
        info.rows.append(["판정 수 집계","정상 클래스 또는 사진별 판정 근거가 부족합니다."])
    evidence = Table("사진별 결과", ("사진","정답","모델 분류","기준값 판정","운영 판정","영역 미검","영역 오검"))
    def missed_first(row):
        return not (row.get("missedObjects") or
                    (row.get("defective") is True and "OK" in (row["verdict"],row.get("verdictAtThreshold"))))
    for r in sorted(rows,key=missed_first):
        if not missed_first(r) and (p := state["photos"].get(r.get("photoId"))):
            image = thumb(model_manifests.object_path(project,p["sha256"]),store.v2_dir(project)) if entry.get("manifestDigest") else None
            if image:
                evidence.thumbnails[len(evidence.rows)] = image
        evidence.rows.append([r["name"],label(r.get("truth")),r.get("prediction"),label(r.get("verdictAtThreshold")),label(r["verdict"]),
                              r.get("missedObjects"),r.get("falseObjects")])
    return [info,class_counts(result,rows),evidence]


def table_exists(db, name):
    return bool(db.execute("select 1 from sqlite_master where type='table' and name=?",(name,)).fetchone())


def make_inspection(request, project, root, generated):
    person = person_formatter(request)
    jid = root.name
    with inspection.connection(root) as db:
        db.execute("begin")
        spec = json.loads(db.execute("select spec from run").fetchone()[0])
        model_id = spec["modelId"]
        entry = inspection._model_entry(project,model_id)
        info = header(project,model_id,entry,generated,person)
        info.rows.extend([["검사 작업",jid],["검사 접수 시각 (UTC)",spec.get("createdAt")],
                          ["입력 폴더",spec.get("folder")],["집계 근거","현장 검사 및 사용자 판정 이력"],
                          ["보류 시험 사진","해당 없음"],["미검·오탈락 근거","자동 판정을 뒤집은 기록만 집계했습니다. 전체 사진에 독립 정답은 없습니다."]])
        info.rows.extend(["모델 "+name+" 사진", (entry.get("splitCounts") or {}).get(key)]
                         for key,name in SPLITS.items())
        info.rows.extend(policy_rows(spec.get("policy"),person))
        decisions = Table("사진별 판정", ("번호","사진","모델 분류","자동 판정","현재 판정","수정 판정",
                                        "검토자","검토 시각 (UTC)","이전 검사 ID","변경 차수","처리 상태"))
        changes = Table("판정 변경 이력", ("사진 번호","차수","동작","이전 판정","변경 판정","작업자","시각 (UTC)"))
        region_changes = Table("영역 변경 이력", ("사진 번호","영역 식별자","이전 판정","변경 판정","작업자","시각 (UTC)"))
        regions = Table("영역 검토", ("사진 번호","영역 번호","영역 식별자","판정","검토자","시각 (UTC)","이전 검사 ID"))
        has_history = table_exists(db,"decisions")
        histories = defaultdict(list)
        if has_history:
            for row in db.execute("select * from decisions order by pid, revision"):
                histories[row["pid"]].append(row)
                changes.rows.append([row["pid"],row["revision"],"되돌림" if row["event"] == "undo" else "판정",
                                     label(row["previous"]),label(row["decision"]),person(row["actor"]),row["at"]])
        if table_exists(db,"region_decisions"):
            for row in db.execute("select * from region_decisions order by pid,id"):
                region_changes.rows.append([row["pid"],row["evidenceHash"],label(row["previous"]),
                                            label(row["decision"]),person(row["actor"]),row["at"]])
        misses, others, counts, reviewers = [], [], Counter(), set()
        reviewers.update(row[5] for row in changes.rows if row[5])
        reviewers.update(row[4] for row in region_changes.rows if row[4])
        for raw in db.execute("select * from photos order by id"):
            pid = raw["id"]
            stored = raw["decision"]
            value = inspection.values(raw) if raw["result"] is not None else dict(raw,verdict=None)
            details = read_evidence(db,pid) or {}
            blocked = details.get("needsReview")
            automatic = value["verdict"] or value.get("prediction")
            override = value["decision"]
            final = "REVIEW" if blocked else (override or automatic)
            actor = person(value["reviewer"])
            if actor:
                reviewers.add(actor)
            if stored and not histories.get(pid):
                changes.rows.append([pid,1,"기존 판정",None,label(stored),person(raw["reviewer"]),raw["reviewedAt"]])
            for index, region in enumerate(details.get("regions",[]),1):
                if region.get("decision"):
                    regions.rows.append([pid,index,region["evidenceHash"],label(region["decision"]),
                                         person(region.get("reviewer")),region.get("reviewedAt"),region.get("sourceRun")])
                    if region.get("reviewer"):
                        reviewers.add(person(region["reviewer"]))
            row = [pid,value["name"],value.get("prediction"),label(automatic),label(final),label(stored),
                   actor,value["reviewedAt"],details.get("sourceRun"),inspection.decision_revision(db,value),
                   "미처리" if raw["result"] is None else "재검 필요" if blocked else "처리 완료"]
            (misses if automatic == "OK" and final == "NG" else others).append(row)
            counts["falseRejects"] += automatic == "NG" and final == "OK"
            counts[("class",value.get("prediction") or automatic,final)] += 1
            counts["review"] += final == "REVIEW"
        decisions.rows = misses + others
        for index, row in enumerate(misses):
            image = thumb(root/str(row[0]),root)
            if image:
                decisions.thumbnails[index] = image
        info.rows.extend([["검사 사진",len(decisions.rows)],["미검 정정",len(misses)],["오탈락 정정",counts["falseRejects"]],
                          ["현재 재검",counts["review"]],["검사 검토자",", ".join(sorted(reviewers)) or None]])
        classes = Table("클래스·판정별 집계", ("모델 분류·판정","현재 판정","사진 수"))
        classes.rows.extend([label(k[1]),label(k[2]),count] for k,count in counts.items() if isinstance(k,tuple))
        return [info,classes,decisions,changes,regions,region_changes]
