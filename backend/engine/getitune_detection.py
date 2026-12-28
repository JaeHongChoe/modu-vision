"""Decode the exported YOLOX candidates and evaluate in original photo coordinates."""

from contextlib import nullcontext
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

from backend.engine import model_files, training_files
from backend.engine.checkpoint_paths import trusted_job_dir

from backend.engine.getitune_portable import detect, iou, rect, MAX_BOXES


OWN_EVALUATION = "detection_evaluation.json"   # at the threshold of the model itself


class Detector:
    files = None  # model_files.ModelFiles once bound
    cancelled = None  # the event of a training that may stop while its model is evaluated

    def __init__(self, project, model_id):
        from backend.api.v2 import model_description
        models = Path(project["models_dir"]).resolve()
        root = trusted_job_dir(model_id, project_models_dir=models)
        if root is None or root.parent != models:
            raise ValueError("모델을 찾을 수 없습니다.")
        for name in ("detector.onnx", "model_meta.json", "getitune-input.json"):
            if (root / name).is_symlink() or not (root / name).is_file():
                raise ValueError("모델 파일을 확인하십시오.")
        self.root = root
        self.project = project
        self.meta = model_description.file(root / "model_meta.json", required=True)

    @property
    def overflow_score(self):
        """The overflow score of the last photo this thread predicted: line photos may share one detector.

        AttributeError where this thread predicted none: None means "within the box limit", which nobody checked."""
        return self._calls().overflow_score

    @overflow_score.setter
    def overflow_score(self, value):
        self._calls().overflow_score = value

    def _calls(self):
        return self.__dict__.setdefault("_per_thread", threading.local())

    def load_files(self, files):
        """Judge from these bytes only: the settings and every session are taken from them now."""
        from backend.api.v2 import model_description
        from .enhancement_runtime import from_files
        self.meta = model_description.bound(files)
        self.session = files.session("detector.onnx")
        if "orientation.onnx" in files:
            self.orientation = files.session("orientation.onnx")
        self.enhancement = from_files(files, self.meta)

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

    def evaluation_file(self, override=None):
        """Where the evaluation at this cut-off is kept."""
        from backend.api.v2.verdict import detection_threshold
        changed = detection_threshold(self.meta, override) != detection_threshold(self.meta)
        return self.root / ("detection_evaluation_override.json" if changed else "detection_evaluation.json")

    def saved_evaluation(self, override=None, *, finish=False):
        """The evaluation at the model's own threshold is a file of the model and belongs to its identity: it is
        written once, before the model is designated, and never again while the model is the operating one. For
        another threshold setting the counts that decide are kept in the project record (``model_binding``).

        An operating model that lost this file is not the one that was designated, and every page says so. One
        whose identity was recorded without it keeps the evaluation outside its folder (``evaluation_jobs.keep``)."""
        from backend.api.v2 import evaluation_jobs, model_binding, store, stored_results
        from backend.api.v2.verdict import detection_threshold
        cutoff = detection_threshold(self.meta, override)
        own = cutoff == detection_threshold(self.meta)
        stored = self.root / OWN_EVALUATION
        path = stored if own else self.root / "detection_evaluation_override.json"
        if path.is_symlink():
            raise ValueError("평가 파일을 확인하십시오.")

        def valid():
            saved = stored_results.file(self.project, self.root.name, path.name) or {}
            return saved if saved.get("inclusiveCutoff") and saved.get("confidenceThreshold") == cutoff else None

        files = model_files.bundle(self.root)
        if files is not None:
            if own or OWN_EVALUATION not in files.digests:
                # An older designation without a file uses only an evaluation of these bytes, at either cutoff.
                return (valid() if own else None) or evaluation_jobs.kept(self.project, self.root.name, cutoff) or dict(
                    countsComplete=False, confidenceThreshold=cutoff, inclusiveCutoff=True, perClass={})
            if kept := model_binding.threshold_evaluation(self.project, self.root.name, cutoff, self, files):
                return kept
        if not finish and not stored.is_file() and evaluation_jobs.for_a_page():
            model_binding.require_evidence(self.project, self.root.name, OWN_EVALUATION, False)

        def beside():
            """Whether the evaluation must not become a file of the model."""
            return not finish and not stored.is_file() and model_binding.recorded(store.metadata(self.project)[0], self.root.name)

        def have():
            if beside():
                return evaluation_jobs.kept(self.project, self.root.name, cutoff)
            return valid() if path.is_file() else None

        def make():
            detector, noted = self, None
            if beside():
                noted = evaluation_jobs.basis(self.project, self.root.name)
                detector = Detector(self.project, self.root.name)   # its files are read after ``noted``
                result = detector.evaluate(cutoff)
                if not own:
                    self._write(path, result, None, lambda: None)
                evaluation_jobs.keep(self.project, self.root.name, cutoff, result, noted)
                return result
            with model_files.measuring(self.root, path.name) if own else nullcontext(lambda: None) as written:
                return self._write(path, detector.evaluate(cutoff), valid if own else None, written)

        def job():
            """The results of a project with a threshold of its own read two evaluations. One job makes both."""
            for each in cutoffs:
                self.saved_evaluation(each)

        setting = store.metadata(self.project)[0].get("review_threshold")
        cutoffs = sorted({cutoff, detection_threshold(self.meta), detection_threshold(self.meta, setting)})
        return evaluation_jobs.evaluated(self.project, self.root.name, tuple(cutoffs), have, make, job=job)

    def _write(self, path, result, valid, written):
        """``valid``: another reader may have finished the same evaluation first, and that one is kept."""
        fd, temporary = tempfile.mkstemp(dir=self.root)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as stream:
                json.dump(result, stream, ensure_ascii=False)
            if valid:
                try:
                    os.link(temporary, path)  # another reader may have finished the same evaluation first: keep that one
                    written()
                    return result
                except FileExistsError:
                    if saved := valid():
                        return saved
                except OSError:
                    pass  # a file system without links
            os.replace(temporary, path)
            written()
        finally:
            Path(temporary).unlink(missing_ok=True)
        if getattr(self, "project", None):
            # The next cut-off replaces this file. What it shows a model would have passed is recorded first.
            from backend.api.v2 import missed_evidence
            missed_evidence.refresh(self.project)
        return result

    def finish_evaluation(self):
        """The evaluation at the model's own threshold, made and kept when there is none yet."""
        return self.saved_evaluation(finish=True)

    def evaluate(self, cutoff=None):
        from backend.api.v2.verdict import detection_threshold
        cutoff = detection_threshold(self.meta, cutoff)
        classes = self.meta["classes"]
        counts = {c: dict(found=0, missed=0, false=0) for c in classes}
        mistakes = []
        recipe = training_files.recipe(self.project["project_dir"], json.loads(
            (self.root / "getitune-input.json").read_text(encoding="utf-8")), ("val",))
        rows = recipe["rows"]
        from backend.api.v2.model_manifests import prove
        prove(self.project, self.root.name, [(row[0], row[3], row[4]) for row in rows], recipe.get("snapshotDigests"))
        oriented_rows = []
        total = 0
        limited = 0
        validation_scores = []
        inference_seconds = []
        defective = 0
        found_photos = 0
        for name, truth, split, pid, display in rows:
            if split != "val":
                continue
            if self.cancelled is not None and self.cancelled.is_set():
                raise InterruptedError("The training was cancelled during its evaluation.")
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
            **extra, split="val",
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
