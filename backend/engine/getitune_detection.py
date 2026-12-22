"""Decode the exported YOLOX candidates and evaluate in original photo coordinates."""

from datetime import datetime, timezone
from functools import cached_property, lru_cache
import hashlib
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


@lru_cache(maxsize=64)
def _digest(files):
    """One digest for ``((path, modified, size), ...)``. A changed file has another key, so it is read again."""
    total = hashlib.sha256()
    for name, _, size in files:
        total.update(f"{Path(name).name}:{size}:".encode())
        with open(name, "rb") as stream:
            while chunk := stream.read(1 << 20):
                total.update(chunk)
    return total.hexdigest()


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

    def identity(self):
        """The model files and the photo list its training froze: what a measurement speaks for."""
        paths = [self.root / name for name in ("detector.onnx", "orientation.onnx", "model_meta.json", "getitune-input.json")]
        return _digest(tuple((str(path), path.stat().st_mtime_ns, path.stat().st_size) for path in paths if path.is_file()))

    def _evaluation_path(self, cutoff):
        from backend.api.v2.verdict import detection_threshold
        path = self.root / ("detection_evaluation.json" if cutoff == detection_threshold(self.meta)
                            else "detection_evaluation_override.json")
        if path.is_symlink():
            raise ValueError("평가 파일을 확인하십시오.")
        return path

    def _read_evaluation(self, cutoff):
        path = self._evaluation_path(cutoff)
        if not path.is_file():
            return None
        saved = json.loads(path.read_text(encoding="utf-8"))
        same = (saved.get("inclusiveCutoff") and saved.get("confidenceThreshold") == cutoff
                and (saved.get("split") == "test" or not self._recipe().get("heldOutRows")))
        return saved if same else None

    def unchanged(self):
        """Whether the model files are those the evaluation at the end of the training measured.

        Models of earlier versions carry no digest there and are taken as they are."""
        from backend.api.v2.verdict import detection_threshold
        path = self._evaluation_path(detection_threshold(self.meta))
        trained = json.loads(path.read_text(encoding="utf-8")).get("measuredWith") if path.is_file() else None
        return trained in (None, self.identity())

    def recorded_evaluation(self, override=None):
        """The evaluation already measured at this cutoff, by these files, on the photos of the training, or None.

        It measures nothing. An evaluation on corrected labels or on other photos is never here: those are kept
        with the job (``evaluations``)."""
        from backend.api.v2.verdict import detection_threshold
        cutoff = detection_threshold(self.meta, override)
        saved = self._read_evaluation(cutoff)
        if saved is None or not self.unchanged():
            return None
        return saved if cutoff == detection_threshold(self.meta) or saved.get("measuredWith") == self.identity() else None

    def saved_evaluation(self, override=None):
        from backend.api.v2.verdict import detection_threshold
        cutoff = detection_threshold(self.meta, override)
        path = self._evaluation_path(cutoff)
        saved = self._read_evaluation(cutoff)
        if saved and (cutoff == detection_threshold(self.meta) or saved.get("measuredWith") == self.identity()):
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
        validation = dict(self.evaluate_split("val", cutoff), measuredWith=self.identity())
        recipe = self._recipe()
        if not recipe.get("heldOutRows"):
            return validation
        test = self.evaluate_split("test", cutoff)
        scores = test.pop("validationScores")
        return dict(test, measuredWith=validation["measuredWith"], usedForSelection=False, testScores=scores, validationScores=validation["validationScores"],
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
