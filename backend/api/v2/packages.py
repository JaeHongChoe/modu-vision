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
from . import routes, store, verdict
from .errors import ApiV2Error

router = APIRouter()
LICENSE = """가중치 이용 안내
이 패키지는 자체 환경에서 추론을 실행할 수 있도록 구성되었습니다. 제품에서 내려받는 행위는
가중치, 학습 사진 또는 제3자 구성요소에 대한 별도의 이용허락을 부여하지 않습니다.
metadata.json의 pretrained, pretrained_source 또는 backbone을 확인하십시오.
상업 이용, 제3자 배포 및 재판매 가능 여부는 가중치와 데이터에 적용되는 개별 조건에 따릅니다.
확인되지 않은 조건은 권리자에게 확인해야 합니다.
"""


def metadata(project, model_id):
    task = project["task"]
    from . import photo_pages
    # Export the serving policy alongside the model's recorded evidence.
    with store.project_lock(project), photo_pages.connection(project) as db:
        state, counts = photo_pages.metadata(db)
        state.update(photos={}, labels=sorted(set(state.get("labels", [])) | set(counts.get("labels", {}))))
    threshold = store.review_threshold(state)
    operating = dict(threshold=threshold)
    root = Path(project["models_dir"])/model_id
    entry = store.job_entry(project, model_id)
    if entry.get("enhancementFit"):
        from .enhancement import read
        meta = read(project, model_id)
        meta.update(modelId=model_id, manifestDigest=entry.get("manifestDigest"), policy=dict(threshold=.5, suspendOK=True),
                    licenceNotes=LICENSE, runtimeVersions={name: version(name) for name in ("onnxruntime", "numpy", "Pillow")})
        return root / "enhancement.onnx", meta
    if (root/"patch.onnx").is_file():
        from .patch_family import read
        meta = read(root, "model_meta.json")
        source = meta.get("pretrained_source") or (
            "https://huggingface.co/timm/" + meta["recipe"].removeprefix("patch_") + ".a1_in1k"
        )
        libraries = ["onnxruntime", "numpy", "Pillow"]
        if meta.get("cellSize"):
            libraries.append("scipy")
        meta.update(
            modelId=model_id, manifestDigest=entry.get("manifestDigest"),
            policy=dict(threshold=meta["threshold"], suspendOK=True),
            licenceNotes="Apache-2.0 " + source,
            runtimeVersions={name: version(name) for name in libraries},
        )
        return root / "patch.onnx", meta
    if task == "anomaly":
        root, rows, facts = routes._anomaly_data(project, model_id, state)
        cfg = json.loads((root / "patchcore-input.json").read_text(encoding="utf-8"))
        meta = {
            k: cfg[k]
            for k in ("tileSize", "overlap", "backbone", "pretrained", "grayscale", "inputMode")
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
            suspendOK=bool(facts["reason"] and not facts["autoOkOverride"]),
        )
        splits = Counter(row["split"] for row in rows)
        if facts.get("policyVersion") in (2, 3):
            operating.update(policyVersion=facts["policyVersion"], failThreshold=facts["failThreshold"])
        if facts.get("policyVersion") == 3:
            operating.update({k:facts[k] for k in ("independentDefects", "independentMisses", "missRateTarget",
                                                   "missRateUpper95", "additionalZeroMissDefectsNeeded")})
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
            normal = verdict.normal_classes(
                meta["classes"], store.normal_names(state), roles
            )
            selected = routes._validation_policy(model, state) or {}
            operating.update(
                normal=sorted(normal),
                threshold=selected.get("effectiveThreshold", threshold),
                defectThreshold=selected.get("effectiveDefectThreshold", threshold),
                suspendOK=selected.get("reviewAllNormal", False),
            )
        elif task == "detection":
            model = Detector(project, model_id)
            meta, root, filename = dict(model.meta), model.root, "detector.onnx"
            if meta.get("family") == "oriented":
                operating["directionEnabled"] = state.get("directionEnabled",False)
            from .localization_gate import policy
            gate = policy(project, model_id, state, model.saved_evaluation().get("perClass", {}))
            operating.update(suspendOK=gate["reviewAllNormal"])
        elif task == "segmentation":
            from . import segmentation

            root = segmentation.model_root(project, model_id)
            meta = json.loads((root / "model_meta.json").read_text(encoding="utf-8"))
            filename = "segmenter.onnx"
            facts = segmentation.results(project, model_id, state)
            operating.update(threshold=facts["threshold"],
                             suspendOK=not facts["passEvidence"]["allowAutomaticPass"])
        else:
            raise ApiV2Error(
                409, "graph_unavailable", "지원되는 내보내기 그래프가 없습니다."
            )
        recipe = json.loads((root / "getitune-input.json").read_text(encoding="utf-8"))
        splits = Counter(row[2] for row in recipe["rows"])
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
        runtimeVersions={
            name: version(name) for name in ("onnxruntime", "numpy", "Pillow")
        },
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
    responses={200: {"content": {"application/zip": {"schema": {"type": "string", "format": "binary"}}}}},
)
def download_model_package(project_id: str, model_id: str, request: Request):
    project = routes._project(request)
    routes._model(request, project, model_id)
    if project["task"] == "text_reading":
        from .ocr_family import package
        return package(project, model_id)
    graph, meta = metadata(project, model_id)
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
            archive.write(graph, "model.onnx")
            if spec:
                from backend.engine import enhancement_portable
                archive.write(enhancement_portable.__file__, "enhancement_portable.py")
                if spec["method"] in LEARNED and graph != sidecar:
                    archive.write(sidecar, "enhancement.onnx")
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
            archive.writestr(
                "README.txt",
                "python -m pip install -r requirements.txt\n" +
                ("python predict.py photo.jpg derived.png\n원본과 별도 파일에 파생 사진을 저장합니다.\n"
                 if meta["task"] == "image_enhancement" else "python predict.py photo.jpg\n") +
                "결과는 JSON입니다. 이용 조건은 LICENCE.txt를 확인하십시오.\n",
            )
            archive.write(Path(__file__).with_name("package_example.py"), "predict.py")
            if "tileOverlap" in meta:
                archive.write(Path(getitune_portable.__file__).with_name("inspection_tiles.py"), "inspection_tiles.py")
            archive.write(getitune_portable.__file__, "portable.py")
            if meta.get("family") == "oriented":
                archive.write(Path(getitune_portable.__file__).with_name("oriented_portable.py"),"oriented_portable.py")
            if meta.get("family") == "oriented" and (meta.get("engine") != "rfdetr_obb" or meta.get("directionHead")):
                head = graph.parent/"orientation.onnx"
                if head.is_symlink() or not head.is_file():
                    raise ApiV2Error(409,"graph_unavailable","회전 모델 파일을 확인하십시오.")
                archive.write(head,"orientation.onnx")
            if meta.get("engine")=="patch":
                archive.write(Path(__file__).resolve().parents[3]/"third_party/label-studio/LICENSE","Apache-2.0.txt")
                archive.write(Path(patchcore_tiles.__file__).with_name("patch_inspection.py"),"patch_inspection.py")
                if meta.get("cellSize"):
                    archive.write(Path(patchcore_tiles.__file__).with_name("dense_patch.py"),"dense_patch.py")
            if meta.get("task") == "segmentation" and meta.get("engine") != "patch":
                from backend.engine import segmentation_geometry

                archive.write(segmentation_geometry.__file__, "segmentation_geometry.py")
            archive.write(patchcore_tiles.__file__, "patchcore_tiles.py")
        return FileResponse(
            path,
            media_type="application/zip",
            filename=f"{model_id}.zip",
            background=BackgroundTask(path.unlink, missing_ok=True),
        )
    except BaseException:
        path.unlink(missing_ok=True)
        raise
