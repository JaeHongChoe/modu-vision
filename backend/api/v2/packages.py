"""Download the same inference graph and operating point used by the server."""

from collections import Counter
from importlib.metadata import version
import json
from pathlib import Path
import tempfile
import zipfile

from fastapi import APIRouter, Request
from fastapi.responses import FileResponse
from starlette.background import BackgroundTask
from backend.assistant.catalogue import policy
from backend.engine import patchcore_tiles, getitune_portable
from backend.engine.getitune_runtime import classifier
from backend.engine.getitune_detection import Detector
from . import acceleration, calibration, designation, evaluation_jobs, inspection_region, model_kind
from . import response_models as output
from . import release_answers, routes, store, stored_results, verdict
from .display_names import TASK_NAMES, TRIAL_NOTICE, display_zone, model_number, model_reference, task_title
from .errors import ApiV2Error
from .package_privacy import portable_metadata, write_graph

router = APIRouter()
LICENSE = """가중치 이용 안내
이 패키지는 자체 환경에서 추론을 실행할 수 있도록 구성되었습니다. 제품에서 내려받는 행위는
가중치, 학습 사진 또는 제3자 구성요소에 대한 별도의 이용허락을 부여하지 않습니다.
metadata.json의 pretrained, pretrained_source 또는 backbone을 확인하십시오.
상업 이용, 제3자 배포 및 재판매 가능 여부는 가중치와 데이터에 적용되는 개별 조건에 따릅니다.
확인되지 않은 조건은 권리자에게 확인해야 합니다.
"""


FILE_ROLES = {
    "model.onnx": "추론 그래프",
    "metadata.json": "입력 크기, 정규화 값, 이름표, 판정 기준 (predict.py가 읽습니다)",
    "LICENCE.txt": "가중치와 구성요소의 이용 조건",
    "requirements.txt": "필요한 Python 패키지와 버전",
    "README.txt": "이 안내",
    "predict.py": "사진 한 장을 판정하는 예제",
    "portable.py": "전처리와 후처리",
    "patchcore_tiles.py": "타일 처리",
    "inspection_tiles.py": "검사 타일 처리",
    "segmentation_geometry.py": "영역 분할의 영역 계산",
    "region_geometry.py": "검사 영역과 제외 영역 적용 (서버와 같은 규칙)",
    "photo_format.py": "사진의 밝기 단계와 장수 확인",
    "oriented_portable.py": "회전 박스 후처리",
    "orientation.onnx": "회전 방향 그래프",
    "patch_inspection.py": "패치 검사",
    "dense_patch.py": "조밀 패치 검사",
    "enhancement_portable.py": "화질 개선 전처리",
    "enhancement.onnx": "화질 개선 그래프",
    "Apache-2.0.txt": "Apache-2.0 이용 허락 전문",
    "RealESRNet-LICENSE.txt": "RealESRNet 이용 허락 전문",
}


def _criteria(meta):
    from .rule_limit import rule_limit

    policy = meta["policy"]
    task = meta["task"]
    threshold = policy.get("threshold")
    if threshold is None:
        return ["기준 기록이 없습니다. 서버에서 확인하십시오."]
    if meta.get("engine") == "patch":
        return [f"작은 불량용 타일의 불량 점수가 {rule_limit(threshold, '이상')} 이상이면 불합격 후보입니다."]
    if task == "anomaly":
        fail = policy.get("failThreshold", threshold)
        return [f"이상 점수가 {rule_limit(threshold, '미만')} 미만이면 합격 후보입니다.",
                f"이상 점수가 {rule_limit(fail, '이상')} 이상이면 불합격 후보입니다." if fail is not None else "자동 불합격 기준이 없습니다.",
                "두 후보에 들지 않는 사진은 재검으로 보냅니다. 정확한 기준값은 metadata.json에 있습니다."]
    if task == "classification":
        normal = ", ".join(policy["normal"])
        defect = policy["defectThreshold"]
        return [f"양품 이름표({normal})로 분류하고 확신도가 {rule_limit(threshold, '이상')} 이상이면 합격 후보입니다.",
                f"불량 이름표로 분류하고 확신도가 {rule_limit(defect, '이상')} 이상이면 불합격 후보입니다.",
                "확신도가 해당 기준보다 낮으면 재검으로 보냅니다. 정확한 기준값은 metadata.json에 있습니다."]
    floor = min(threshold, max(0.3, threshold - 0.2))
    item, particle = ("박스", "가") if task == "detection" else ("영역", "이")
    return [f"찾은 {item}의 가장 높은 확신도가 {rule_limit(threshold, '이상')} 이상이면 불합격 후보입니다.",
            f"확신도가 {rule_limit(floor, '미만')} 이상인 {item}{particle} 없으면 합격 후보입니다."
            + (" 그 사이는 재검입니다." if floor < threshold else "")
            + " 정확한 기준값은 metadata.json에 있습니다."]


def readme(project, meta, files):
    """Plain-text guide for whoever receives the package without the product."""
    task = meta.get("task") or project["task"]
    policy = meta.get("policy") or {}
    restoration = task == "image_enhancement"
    sorting = task == "classification" and policy.get("normal") == [] and meta.get("engine") != "patch"
    title = task_title(project) if task == project["task"] else TASK_NAMES.get(task, task)
    if sorting:
        title = "종류 분류"
    lines = [
        "모델 패키지 사용 안내",
        *([TRIAL_NOTICE, "이 모델의 출력은 현장 판정이나 출하 근거로 사용할 수 없습니다."] if meta.get("trial") else []),
        "",
        f"모델: {meta.get('modelDisplayName') or '학습 모델'}",
        f"모델 번호: {meta.get('modelNumber') or '-'}",
        f"검사 유형: {title}",
    ]
    if classes := meta.get("classes"):
        lines.append("이름표: " + ", ".join(f"{i}={name}" for i, name in enumerate(classes)))
    if size := meta.get("input_size"):
        lines.append(f"입력 크기: {size[0]} x {size[1]} 픽셀")
    lines += [
        "",
        "서버 없이 한 대의 컴퓨터에서 실행합니다. 학습 사진과 서버의 결정 기록은 포함하지 않습니다.",
        "",
        "1. 준비",
        "   Python 3.13 환경에서 압축을 푼 폴더로 이동한 뒤 다음을 실행하십시오.",
        "   python -m pip install -r requirements.txt",
        "",
        "2. 사진 한 장 실행",
        "   photo.jpg를 원본 사진의 파일 이름으로 바꾸십시오. 결과는 한 줄의 JSON으로 출력됩니다.",
    ]
    if restoration:
        lines += [
            "   python predict.py photo.jpg derived.png",
            "   원본은 바꾸지 않고 파생 사진을 새 PNG 파일로 저장합니다. 이미 있는 파일에는 쓰지 않습니다.",
            "",
            "3. 결과 읽기",
            "   저장에 성공하면 derived는 true, enhanced는 새 파일의 경로입니다.",
            "   복원 사진은 검사 근거로 쓸 수 없어 verdict가 REVIEW로 표시됩니다.",
            "   reason이 enhancement_failed이면 사진과 출력 경로를 확인하고 새 파일 이름을 쓰십시오.",
            "",
            "4. 입력과 출력",
            "   원본을 RGB로 읽고 각 채널의 0~255 값을 0~1로 바꾸어 복원합니다.",
            "   원본과 같은 크기로 복원한 사진 아래에 파생 사진임을 알리는 띠를 붙입니다.",
            "   검사에는 원본을 사용하십시오.",
        ]
    elif sorting:
        lines += [
            "   python predict.py photo.jpg",
            "",
            "3. 결과 읽기",
            "   prediction은 고른 종류, confidence는 0~1의 확신도입니다.",
            "   종류만 고르므로 정상적으로 분류하면 verdict는 null입니다.",
            "",
            "4. 확인할 사진",
            "   사진을 읽지 못하거나 원본이 아니면 REVIEW입니다. reason을 확인하고 원본으로 다시 실행하십시오.",
        ]
    else:
        lines += [
            "   python predict.py photo.jpg",
            "",
            "3. 결과 읽기",
            ("   자동 불합격 중지 · 불합격 후보도 REVIEW(재검)이며 reason은 reject_suspended입니다."
             if policy.get("automaticRejectHeld") else
             "   verdict가 NG이면 불합격, REVIEW이면 재검입니다. reason에 사유가 있을 수 있습니다."),
            "   파생·합성 표지가 있거나 읽을 수 없는 사진은 재검입니다. 원본으로 다시 실행하십시오.",
        ]
        detail = {
            "classification": "   prediction은 고른 이름표, confidence는 0~1의 확신도입니다.",
            "detection": "   boxes는 찾은 위치 목록이며 각 항목에 이름표 번호(cls), 위치(x, y, w, h), confidence가 있습니다.",
            "segmentation": "   regions는 찾은 영역 목록이며 각 항목에 이름표, 면적, confidence가 있습니다.",
            "anomaly": "   score는 이상 점수입니다. 클수록 양품과 다릅니다. 불량 확률로 해석하지 마십시오.",
        }.get(task)
        if detail:
            lines.append(detail)
        lines += ["", "4. 패키지를 만들 때의 판정 기준 (metadata.json의 policy)"]
        lines += ["   " + line for line in _criteria(meta)]
        if policy.get("suspendOK"):
            lines.append("   서버의 현장 확인 기록을 조회할 수 없어 합격 후보도 모두 REVIEW로 보냅니다.")
        if (meta.get("enhancement") or {}).get("method") in ("restoration", "realesrnet"):
            lines.append("   학습한 모델로 사진을 보정하므로 불합격 후보도 사람이 확인합니다.")
    if region := meta.get("inspectionRegion"):
        masked = inspection_region.geometry.has_mask(region)
        lines.append(f"   검사 영역 판 {region.get('revision')}을 적용합니다 (metadata.json의 inspectionRegion)."
                     + (" 가린 영역은 회색으로 칠합니다." if masked else ""))
        if not sorting and not restoration:
            if masked:
                lines.append("   가린 곳의 불량은 검사하지 않습니다. 가린 곳이 있으므로 합격을 내지 않고 합격 후보를 모두 REVIEW로 보냅니다.")
            lines.append("   검사 영역 밖에서만 찾은 불량 후보는 REVIEW(outside_inspection_region)로 나옵니다.")
        if not sorting and region.get("approvalBlockedBy") == "inspection_region_normal_changed":
            lines.append("   자동 합격 보류 · 영역 평가 이후 양품 이름표가 바뀌었습니다. 현재 기준으로 다시 평가하십시오.")
        elif not region.get("evaluated"):
            lines.append("   이 모델은 이 검사 영역으로 평가되지 않았습니다. 서버에서 다시 평가한 뒤 쓰십시오.")
        if summary := region.get("latestEvaluation"):
            measured = f"   현재 영역에서 다시 평가한 시험 사진 {summary['evaluated']:,} / {summary['originalTotal']:,}장"
            if not sorting and not restoration:
                missed = summary.get("missed")
                measured += f" · 놓친 불량 {missed:,}장" if missed is not None else " · 놓친 불량 미측정"
                if region.get("approvalBlockedBy") == "inspection_region_missed":
                    lines.append("   자동 합격 보류 · 현재 검사 영역에서 불량을 놓쳤습니다. 놓친 사진의 이름표와 검사 영역을 확인하십시오.")
                elif region.get("approvalBlockedBy") == "inspection_region_incomplete":
                    lines.append("   자동 합격 보류 · 시험 사진 전체의 놓친 불량을 확인하지 못했습니다.")
            lines.append(measured)
    if not restoration:
        lines.append("   서버의 변경 사항은 반영되지 않습니다. 양품 이름표, 판정 기준, 검사 영역이나 자동 판정 상태가 바뀌면 새로 만든 패키지를 다시 내려받으십시오.")
    if meta.get("trial"):
        lines.append("   모든 결과에 trial=true와 trialNotice가 표시됩니다. 현장 판정으로 사용하지 마십시오.")
    lines += ["", "5. 들어 있는 파일"]
    roles = dict(FILE_ROLES)
    if restoration or sorting:
        roles.update({"predict.py": "사진 한 장 실행 예제", "metadata.json": "모델 정보와 실행 환경"})
    if restoration:
        roles["enhancement_portable.py"] = "사진 복원과 파생 표시"
    width = max(map(len, files), default=0)
    lines += [f"   {name.ljust(width)}  {roles.get(name, '보조 파일')}" for name in sorted(set(files))]
    lines += ["", "6. 이용 조건", "   LICENCE.txt를 확인하십시오. 내려받았다고 해서 가중치나 학습 사진의 이용 허락이 생기지는 않습니다.", ""]
    if meta.get("acceleration"):
        from .acceleration import package_readme
        lines += package_readme(meta["acceleration"], sorting=sorting)
    return "\n".join(lines)


def _portable_versions():
    """The portable example starts on CPU even if the server uses the matching GPU wheel."""
    from backend.engine.inspection_session import ort_version
    return {"onnxruntime": ort_version(), "numpy": version("numpy"), "Pillow": version("Pillow")}


def metadata(project, model_id):
    task = project["task"]
    from . import photo_pages
    # Export the serving policy alongside the model's recorded evidence.
    with store.project_lock(project), photo_pages.connection(project) as db:
        state, counts = photo_pages.metadata(db)
        state.update(photos={}, labels=sorted(set(state.get("labels", [])) | set(counts.get("labels", {}))))
    threshold = store.review_threshold(state)
    # A standalone predictor cannot draw or resolve the current server audit.
    operating = dict(threshold=threshold, suspendOK=True, passHoldReason="live_field_gate_required")
    root = Path(project["models_dir"])/model_id
    entry = store.job_entry(project, model_id)
    if entry.get("enhancementFit"):
        from .enhancement import read
        meta = read(project, model_id)
        meta.update(modelId=model_id, manifestDigest=entry.get("manifestDigest"), policy=dict(suspendOK=True, passHoldReason="derived_image"),
                    licenceNotes=LICENSE, runtimeVersions=_portable_versions())
        return root / "enhancement.onnx", meta
    # Only the requested job is needed to check whether this is the operating model.
    active = model_kind.active_model(project, store.copied(state, jobs={model_id: entry}))
    trial = active != model_id or designation.needs_pretrained_file(project, model_id)
    notice = dict(trial=True, trialNotice=TRIAL_NOTICE) if trial else {}
    if (root/"patch.onnx").is_file():
        from .patch_family import read
        meta = read(root, "model_meta.json")
        if not (meta.get("pretrained_source") or meta.get("recipe")):
            from . import model_description
            raise model_description.Unread()
        source = meta.get("pretrained_source") or (
            "https://huggingface.co/timm/" + meta["recipe"].removeprefix("patch_") + ".a1_in1k"
        )
        libraries = _portable_versions()
        if meta.get("cellSize"):
            libraries["scipy"] = version("scipy")
        meta.update(
            modelId=model_id, manifestDigest=entry.get("manifestDigest"),
            policy=dict(threshold=meta["threshold"], suspendOK=True),
            licenceNotes="Apache-2.0 " + source,
            runtimeVersions=libraries,
            **notice,
        )
        return root / "patch.onnx", meta
    if task == "anomaly":
        root, rows, facts = routes._anomaly_data(project, model_id, state)
        from . import model_description
        cfg = model_description.anomaly_input(project, model_id)
        meta = {
            k: cfg[k]
            for k in ("tileSize", "overlap", "backbone", "pretrained", "grayscale", "inputMode",
                      "encoderSize", "bankPatches", "weightFile", "weightLicence")
            if k in cfg
        }
        meta.update(
            task=task,
            engine="anomalib/" + cfg.get("anomalyMethod", "PatchCore"),
            classes=["good", "defect"],
            engineVersion=cfg.get("anomalibVersion"),
            pretrained_source=cfg.get("weightSource") or "timm/" + cfg.get("backbone", "resnet18.a1_in1k"),
            weightsSha256=cfg.get("weightsSha256"),
            input_size=[cfg["tileSize"]] * 2,
            mean=[0.485, 0.456, 0.406],
            std=[0.229, 0.224, 0.225],
        )
        operating.update(
            reason=facts["reason"],
            threshold=facts["threshold"],
        )
        splits = Counter(row["split"] for row in rows)
        if facts.get("policyVersion") in (2, 3):
            operating.update(policyVersion=facts["policyVersion"], failThreshold=facts["failThreshold"])
        if facts.get("policyVersion") == 3:
            operating.update(release_answers.public({k: facts[k] for k in (
                "independentDefects", "independentMisses", "missRateTarget", "missRateUpper95",
                "additionalZeroMissDefectsNeeded")}))
        splits["train"] = len(cfg["paths"])
        filename = "patchcore.onnx"
    else:
        if task == "classification":
            model = classifier(model_id, Path(project["models_dir"]))
            if not model:
                raise ApiV2Error(
                    409, "graph_unavailable", "이 모델에 ONNX 파일이 없습니다."
                )
            meta, root, filename = dict(model.metadata), model.root, "classifier.onnx"
            from backend.api.routes_evaluation import _evaluation_class_semantics

            roles = _evaluation_class_semantics(meta, task)["roles"]
            normal = verdict.project_normal_classes(meta["classes"], state, roles)
            stored_results.require(project, model_id, "validation_scores.json")
            selected = routes._validation_policy(model, state) or {}
            operating.update(
                normal=sorted(normal),
                threshold=selected.get("effectiveThreshold", threshold),
                defectThreshold=selected.get("effectiveDefectThreshold", threshold),
            )
            if normal and calibration.project_reject_hold(project, state, model_id):
                operating["automaticRejectHeld"] = True
        elif task == "detection":
            model = Detector(project, model_id)
            meta, root, filename = dict(model.meta), model.root, "detector.onnx"
            operating["threshold"] = verdict.detection_threshold(meta, state.get("review_threshold"))
            if meta.get("family") == "oriented":
                operating["directionEnabled"] = state.get("directionEnabled",False)
        elif task == "segmentation":
            from . import segmentation

            root = segmentation.model_root(project, model_id)
            meta = stored_results.described(project, model_id, "model_meta.json")
            filename = "segmenter.onnx"
            facts = segmentation.results(project, model_id, state)
            operating.update(threshold=facts["threshold"])
        else:
            raise ApiV2Error(
                409, "graph_unavailable", "지원되는 내보내기 그래프가 없습니다."
            )
        recipe = json.loads((root / "getitune-input.json").read_text(encoding="utf-8"))
        splits = Counter(row[2] for row in recipe["rows"])
        # The worker receives no held-out test photos. The completed job records
        # how many were kept apart, independently of today's project contents.
        split_counts = entry.get("splitCounts") or {}
        if "test" in split_counts:
            splits.setdefault("test", split_counts["test"])
    notes = LICENSE
    if meta.get("engine") == "rfdetr_obb":
        notes += ("\nFine-tuned from LibreYOLO/LibreRFDETRn-obb (RF-DETR / LW-DETR). "
                  "Original weights and attribution: https://huggingface.co/LibreYOLO/LibreRFDETRn-obb "
                  "Trained on My First Project v8 by bobo on Roboflow Universe. "
                  "Weights modified by local fine-tuning and ONNX conversion. "
                  "Licence: https://creativecommons.org/licenses/by/4.0/\n")
    elif task == "anomaly" and cfg.get("anomalyMethod"):
        from backend.engine.anomalib_recipes import RECIPES
        spec = RECIPES.get("anomalib_" + cfg["anomalyMethod"])
        if spec and spec.sha256 == meta.get("weightsSha256"):
            notes += f"\nAnomalib and {spec.backbone} weights: Apache-2.0. {spec.weight_source}\n"
            notes += "로컬 양품으로 학습하고 ONNX로 변환한 모델입니다.\n"
        else:
            notes += "\n기록한 백본 지문을 승인 목록에서 찾을 수 없습니다.\n"
    elif meta.get("engine") == "frozen_classifier" or (task == "anomaly" and cfg.get("weightLicence") == "Apache-2.0"):
        notes += "\nApache-2.0 backbone weights. " + meta["pretrained_source"] + "\n"
    elif meta.get("pretrained"):
        notes += "\n이 모델은 사전학습 가중치를 사용했습니다. 해당 파일의 배포 허가는 미확인 상태입니다.\n"
    else:
        notes += "\n이 학습은 사전학습 가중치를 사용하지 않았습니다. 학습 데이터의 이용 조건은 별도로 확인하십시오.\n"
    meta.update(
        modelId=model_id, manifestDigest=entry.get("manifestDigest"),
        policy=operating,
        trainingPhotosBySplit=dict(splits),
        licenceNotes=notes,
        runtimeVersions=_portable_versions(),
        **notice,
    )
    if entry.get("enhancement") != meta.get("enhancement"):
        raise ApiV2Error(409, "enhancement_mismatch", "학습에 기록된 화질 개선 레시피를 확인하십시오.")
    if meta.get("engine") == "rfdetr_obb":
        meta["runtimeVersions"]["opencv-python-headless"] = version("opencv-python-headless")
    if task == "segmentation":
        meta["runtimeVersions"]["scipy"] = version("scipy")
    return root / filename, meta


@router.get(
    "/projects/{project_id}/models/{model_id}/package", openapi_extra=policy("read"),
    response_class=FileResponse,
    responses={200: {"content": {"application/zip": {"schema": {"type": "string", "format": "binary"}}}}}
    | output.json_response(output.EvaluationPending, 202),
)
def download_model_package(project_id: str, model_id: str, request: Request):
    """202 with a job when many photos have to be compared or evaluated first. Ask again when that job is done."""
    return evaluation_jobs.answered(lambda: model_package(project_id, model_id, request))


def model_package(project_id, model_id, request):
    project = routes._project(request)
    routes._model(request, project, model_id)
    if project["task"] == "text_reading":
        from .ocr_family import package
        return package(project, model_id)
    graph, meta = metadata(project, model_id)
    meta = portable_metadata(meta)
    if region := inspection_region.package_record(project, model_id):
        meta["inspectionRegion"] = region
        if project["task"] == "anomaly":
            meta["runtimeVersions"]["opencv-python-headless"] = version("opencv-python-headless")
    meta.update(modelDisplayName=model_reference(project, model_id, zone=display_zone(request)),
                modelNumber=model_number(model_id))
    if project["task"] in acceleration.SUPPORTED_TASKS and not meta.get("enhancement"):
        meta["acceleration"] = acceleration.package_summary()
    if graph.is_symlink() or not graph.is_file():
        raise ApiV2Error(409, "graph_unavailable", "ONNX 파일을 찾을 수 없습니다.")
    spec = meta.get("enhancement")
    if spec:
        from backend.engine.enhancement_runtime import LEARNED
        from backend.engine.enhancement_assets import sha256
        sidecar = graph.parent / "enhancement.onnx"
        if spec["method"] in LEARNED and (
            sidecar.is_symlink() or not sidecar.is_file() or sha256(sidecar) != spec.get("graphSha256")
        ):
            raise ApiV2Error(409, "graph_unavailable", "화질 개선 ONNX 파일을 확인하십시오.")
        meta["runtimeVersions"].update({k: version(k) for k in ("opencv-python-headless", "scipy")})
        meta["licenceNotes"] += "\n화질 개선 결과는 파생 사진입니다. 검사 근거 원본을 함께 보관하십시오.\n"
        if spec["method"] == "realesrnet":
            meta["licenceNotes"] += "\nRealESRNet, Xintao Wang (2021), BSD-3-Clause. Safetensors converted to ONNX.\n"
    with tempfile.NamedTemporaryFile(suffix=".zip", delete=False) as tmp:
        path = Path(tmp.name)
    try:
        with zipfile.ZipFile(path, "w") as archive:
            digest = write_graph(archive, graph, "model.onnx")
            if spec:
                from backend.engine import enhancement_portable
                archive.write(enhancement_portable.__file__, "enhancement_portable.py")
                if spec["method"] in LEARNED and graph != sidecar:
                    digest = write_graph(archive, sidecar, "enhancement.onnx")
                if digest and spec["method"] in LEARNED:
                    meta["enhancement"] = dict(spec, graphSha256=digest)
                if spec["method"] == "realesrnet":
                    archive.write(Path(__file__).resolve().parents[3] / "third_party/realesrnet/LICENSE",
                                  "RealESRNet-LICENSE.txt")
            archive.writestr(
                "metadata.json", json.dumps(meta, ensure_ascii=False, indent=2)
            )
            archive.writestr("LICENCE.txt", meta["licenceNotes"])
            if project["task"] == "anomaly" and meta["engine"] != "anomalib/PatchCore":
                archive.write(Path(__file__).resolve().parents[3] / "third_party/anomalib/LICENSE",
                              "Apache-2.0.txt")
            archive.writestr(
                "requirements.txt",
                "".join(f"{k}=={v}\n" for k, v in meta["runtimeVersions"].items()),
            )
            archive.write(Path(__file__).with_name("package_example.py"), "predict.py")
            archive.write(Path(__file__).with_name("photo_format.py"), "photo_format.py")
            archive.write(Path(__file__).with_name("region_geometry.py"), "region_geometry.py")
            if "tileOverlap" in meta:
                archive.write(Path(getitune_portable.__file__).with_name("inspection_tiles.py"), "inspection_tiles.py")
            archive.write(getitune_portable.__file__, "portable.py")
            if meta.get("family") == "oriented":
                archive.write(Path(getitune_portable.__file__).with_name("oriented_portable.py"),"oriented_portable.py")
            if meta.get("family") == "oriented" and (meta.get("engine") != "rfdetr_obb" or meta.get("directionHead")):
                head = graph.parent/"orientation.onnx"
                if head.is_symlink() or not head.is_file():
                    raise ApiV2Error(409,"graph_unavailable","회전 모델 파일을 확인하십시오.")
                write_graph(archive, head, "orientation.onnx")
            if meta.get("engine")=="patch":
                archive.write(Path(__file__).resolve().parents[3]/"third_party/label-studio/LICENSE","Apache-2.0.txt")
                archive.write(Path(patchcore_tiles.__file__).with_name("patch_inspection.py"),"patch_inspection.py")
                if meta.get("cellSize"):
                    archive.write(Path(patchcore_tiles.__file__).with_name("dense_patch.py"),"dense_patch.py")
            if meta.get("task") == "segmentation" and meta.get("engine") != "patch":
                from backend.engine import segmentation_geometry

                archive.write(segmentation_geometry.__file__, "segmentation_geometry.py")
            archive.write(patchcore_tiles.__file__, "patchcore_tiles.py")
            archive.writestr("README.txt", readme(project, meta, archive.namelist() + ["README.txt"]))
        return FileResponse(
            path,
            media_type="application/zip",
            filename=f"model-{model_number(model_id)}.zip",
            background=BackgroundTask(path.unlink, missing_ok=True),
        )
    except BaseException:
        path.unlink(missing_ok=True)
        raise
