"""Decode the exported YOLOX candidates and evaluate in original photo coordinates."""

from datetime import datetime, timezone
from functools import cached_property
import json
import os
import tempfile
import threading
import time
from pathlib import Path

import numpy as np
from PIL import Image

from backend.engine.checkpoint_paths import trusted_job_dir


from backend.engine.getitune_portable import detect, iou, rect, MAX_BOXES


class Detector:
    def __init__(self, project, model_id):
        models = Path(project["models_dir"]).resolve()
        root = trusted_job_dir(model_id, project_models_dir=models)
        if root is None or root.parent != models:
            raise ValueError("모델을 찾을 수 없습니다.")
        for name in ("detector.onnx", "model_meta.json", "getitune-input.json"):
            if (root / name).is_symlink() or not (root / name).is_file():
                raise ValueError("모델 파일을 확인하십시오.")
        self.root = root
        self.project = project
        self.meta = json.loads((root / "model_meta.json").read_text(encoding='utf-8'))

    @property
    def overflow_score(self):
        """The overflow score of the last photo this thread predicted: line photos may share one detector."""
        return getattr(self._calls(), "overflow_score", None)

    @overflow_score.setter
    def overflow_score(self, value):
        self._calls().overflow_score = value

    def _calls(self):
        return self.__dict__.setdefault("_per_thread", threading.local())

    @cached_property
    def session(self):
        from .inspection_session import session
        return session(self.root / "detector.onnx")

    @cached_property
    def orientation(self):
        from .inspection_session import session
        path = self.root / "orientation.onnx"
        if path.is_symlink() or not path.is_file():
            raise ValueError("회전 모델 파일을 확인하십시오.")
        return session(path)

    @cached_property
    def enhancement(self):
        if not self.meta.get("enhancement"):
            return None
        from .enhancement_runtime import for_model
        return for_model(self.root, self.meta)

    def predict(self, image, minimum_score=0):
        if self.enhancement is not None:
            image = self.enhancement(image)
        boxes, self.overflow_score = detect(self.session, self.meta, image, minimum_score)
        if self.meta.get("family") == "oriented" and (self.meta.get("engine") != "rfdetr_obb" or self.meta.get("directionHead")):
            from .oriented_portable import refine
            refine(image, boxes, self.orientation, direction_only=bool(self.meta.get("directionHead")))
        return boxes

    def saved_evaluation(self, override=None):
        from backend.api.v2.verdict import detection_threshold
        cutoff = detection_threshold(self.meta, override)
        path = self.root / "detection_evaluation.json"
        if cutoff != detection_threshold(self.meta):
            path = self.root / "detection_evaluation_override.json"
        if path.is_symlink():
            raise ValueError("평가 파일을 확인하십시오.")
        if path.is_file():
            saved = json.loads(path.read_text(encoding="utf-8"))
            if (saved.get("inclusiveCutoff") and saved.get("confidenceThreshold") == cutoff
                    and (saved.get("split") == "test" or not self._recipe().get("heldOutRows"))):
                return saved
        result = self.evaluate(cutoff)
        fd, temporary = tempfile.mkstemp(dir=self.root)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as stream:
                json.dump(result, stream, ensure_ascii=False)
            os.replace(temporary, path)
        finally:
            Path(temporary).unlink(missing_ok=True)
        return result

    def _recipe(self):
        return json.loads((self.root / "getitune-input.json").read_text(encoding="utf-8"))

    def evaluate(self, cutoff=None):
        """Measure the test photos when the training kept some apart, else the validation photos.

        The validation photos chose the checkpoint and the cutoff. Their scores (``validationScores``) and figures
        (``validation``) are always kept beside the shown ones: rankings and cutoff previews read only those."""
        validation = self.evaluate_split("val", cutoff)
        recipe = self._recipe()
        if not recipe.get("heldOutRows"):
            return validation
        test = self.evaluate_split("test", cutoff)
        scores = test.pop("validationScores")
        return dict(test, usedForSelection=False, testScores=scores, validationScores=validation["validationScores"],
                    validation={key: validation[key] for key in (
                        "split", "usedForSelection", "perClass", "truncatedPhotos", "countsComplete", "defectivePhotos",
                        "photosWithMatchedDefect", "totalPhotos")})

    def evaluate_split(self, cohort, cutoff=None):
        from backend.api.v2.verdict import detection_threshold
        cutoff = detection_threshold(self.meta, cutoff)
        classes = self.meta["classes"]
        counts = {c: dict(found=0, missed=0, false=0) for c in classes}
        mistakes = []
        recipe = self._recipe()
        rows = recipe.get("heldOutRows", []) if cohort == "test" else recipe["rows"]
        oriented_rows = []
        total = 0
        limited = 0
        validation_scores = []
        inference_seconds = []
        defective = 0
        found_photos = 0
        for name, truth, split, pid, display in rows:
            if split != cohort:
                continue
            path = Path(name).resolve()
            if not path.is_relative_to(
                (Path(self.project["project_dir"]) / "v2").resolve()
            ):
                raise ValueError("프로젝트 외부의 사진입니다.")
            with Image.open(path) as im:
                started = time.monotonic()
                predictions = self.predict(im)
                inference_seconds.append(time.monotonic() - started)
                width, height = im.size
            if "orientedLabels" in recipe:
                oriented_rows.append((recipe["orientedLabels"][name],predictions))
            total += 1
            overflow = getattr(self, "overflow_score", None)
            limited += int(overflow is not None and overflow >= cutoff)
            defective += bool(truth)
            validation_scores.append([bool(truth), max((box["confidence"] for box in predictions), default=None),
                                      overflow])
            remaining = list(enumerate(truth))
            rotated = recipe.get("orientedLabels", {}).get(name, [])
            false = []
            for b in predictions:
                if b["confidence"] < cutoff:
                    continue
                candidates = [(index, t) for index, t in remaining if classes[t[4]] == b["cls"]]
                if candidates:
                    overlap = iou(
                        np.array([b["x"], b["y"], b["x"] + b["w"], b["y"] + b["h"]]),
                        np.array([t for _, t in candidates])[:, :4],
                    )
                    if max(overlap) >= 0.5:
                        remaining.remove(candidates[overlap.argmax()])
                        counts[b["cls"]]["found"] += 1
                        continue
                false.append(b)
                counts[b["cls"]]["false"] += 1
            found_photos += len(remaining) < len(truth)
            missed = []
            for index, t in remaining:
                box = rect(classes[t[4]], t[:4])
                if index < len(rotated):
                    box["rotated"] = rotated[index]["rotated"]
                missed.append(box)
            for b in missed:
                counts[b["cls"]]["missed"] += 1
            if missed or false:
                mistakes.append(
                    dict(
                        photoId=pid,
                        name=display,
                        width=width,
                        height=height,
                        missed=missed,
                        false=false,
                    )
                )
        extra = {}
        if inference_seconds:
            extra["inferenceSecondsPerPhoto"] = dict(
                mean=float(np.mean(inference_seconds)), p90=float(np.quantile(inference_seconds, .9)),
                maximum=max(inference_seconds), photos=len(inference_seconds),
            )
        if oriented_rows:
            from .oriented_metrics import summarize
            extra.update(family="oriented", orientedMetrics=summarize(oriented_rows,classes))
        return dict(
            **extra, split=cohort,
            usedForSelection=True,
            perClass=counts,
            mistakes=mistakes,
            boxLimit=MAX_BOXES,
            truncatedPhotos=limited,
            countsComplete=limited == 0,
            defectivePhotos=defective,
            validationScores=validation_scores,
            photosWithMatchedDefect=found_photos,
            totalPhotos=total,
            inclusiveCutoff=True, confidenceThreshold=cutoff,
            defaultThreshold=detection_threshold(self.meta),
            iouThreshold=0.5,
            evaluatedAt=datetime.now(timezone.utc).isoformat(),
        )
