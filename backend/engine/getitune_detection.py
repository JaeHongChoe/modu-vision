"""Decode the exported YOLOX candidates and evaluate in original photo coordinates."""

from contextlib import nullcontext
from datetime import datetime, timezone
from functools import cached_property
import hashlib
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


INPUT = "getitune-input.json"
# The evaluation at the model's own threshold is a file of the model (``model_files.SETTINGS``), the other one is not.
OWN_EVALUATION, OTHER_EVALUATION = "detection_evaluation.json", "detection_evaluation_override.json"
TRAINING_ONLY = {".pt", ".pth", ".ckpt"}  # no session of a detector reads them


def _digest(evaluation):
    return hashlib.sha256(json.dumps(evaluation, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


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
        return self._evaluation_path(detection_threshold(self.meta, override))

    def identity(self):
        """What a measurement of this detector speaks for: the files that judge a photo (``model_files``), without the
        evaluation itself, and the photo list its training froze. None when it cannot be said."""
        from backend.api.v2 import listed_files
        from backend.api.v2.errors import NotKnownYet
        files = self.files or model_files.bundle(self.root)
        if files is not None:
            found = files.digests
        elif listed_files.active():
            found = listed_files.digests(self.root)
            if found is None and listed_files.awaited(self.root):
                raise NotKnownYet(None)
        else:
            found = model_files.digests(self.root)
        if found is None:
            return None
        judging = {name: digest for name, digest in found.items()
                   if name != OWN_EVALUATION and Path(name).suffix not in TRAINING_ONLY}
        return model_files.digest_of({**judging, INPUT: model_files.file_digest(self.root / INPUT)})

    def _evaluation_path(self, cutoff):
        from backend.api.v2.verdict import detection_threshold
        path = self.root / (OWN_EVALUATION if cutoff == detection_threshold(self.meta) else OTHER_EVALUATION)
        if path.is_symlink():
            raise ValueError("평가 파일을 확인하십시오.")
        return path

    def _read_evaluation(self, cutoff):
        """The stored evaluation at this cutoff on the photos the training kept apart for it, or None.

        The one at the model's own threshold is a file of the model: it comes from the files in force."""
        from backend.api.v2 import stored_results
        path = self._evaluation_path(cutoff)
        saved = stored_results.file(self.project, self.root.name, path.name) or {}
        same = (saved.get("inclusiveCutoff") and saved.get("confidenceThreshold") == cutoff
                and (saved.get("split") == "test" or not self._recipe().get("heldOutRows")))
        return saved if same else None

    def unchanged(self):
        """Whether the model files are those the evaluation at the end of the training measured.

        It asks what the evaluation is worth, not whether a pass may leave: that is ``model_binding.pass_stop``.
        Models of earlier versions carry no identity there and are taken as they are."""
        from backend.api.v2 import stored_results
        saved = stored_results.file(self.project, self.root.name, OWN_EVALUATION)
        trained = (saved or {}).get("measuredWith")
        return trained is None or model_files.same(trained, self.identity())

    def measurement(self):
        """The digest of the evaluation kept at another cutoff when these files made it, or None. ``model_binding``
        notes it in the project record of the operating model."""
        path = self.root / OTHER_EVALUATION
        if path.is_symlink() or not path.is_file():
            return None
        from backend.api.v2 import stored_results
        saved = stored_results.file(self.project, self.root.name, OTHER_EVALUATION) or {}
        return _digest(saved) if model_files.same(saved.get("measuredWith"), self.identity()) else None

    def _usable(self, saved, *, shown=False):
        """May this evaluation at another cutoff than the model's own be used?

        Its file is no part of the identity of the model, so for the operating model the project record has to know it.
        When the files changed since the designation nothing is recorded and nothing passes: what the present files
        measured may still be ``shown``, instead of measuring again at every opening."""
        from backend.api.v2 import model_binding, store
        if not model_files.same(saved.get("measuredWith"), self.identity()):
            return False
        operating = model_binding.recorded(store.metadata(self.project)[0], self.root.name)
        if not operating or operating.get("measurement") == _digest(saved):
            return True
        return bool(shown and operating.get("changedAt"))

    def recorded_evaluation(self, override=None):
        """The evaluation already measured at this cutoff, by these files, on the photos of the training, or None.

        It measures nothing. An evaluation on corrected labels or on other photos is never here: those are kept
        with the job (``evaluations``)."""
        from backend.api.v2.verdict import detection_threshold
        cutoff = detection_threshold(self.meta, override)
        saved = self._read_evaluation(cutoff)
        if saved is None or not self.unchanged():
            return None
        return saved if cutoff == detection_threshold(self.meta) or self._usable(saved) else None

    def saved_evaluation(self, override=None, *, finish=False):
        """The evaluation at the model's own threshold is a file of the model and belongs to its identity: it is
        written once, before the model is designated, and never again while the model is the operating one. For
        another threshold setting the counts that decide are kept in the project record (``model_binding``). A
        reading for the assistant measures and keeps nothing (``read_form``).

        An operating model that lost this file is not the one that was designated, and every page says so. One
        whose identity was recorded without it keeps the evaluation outside its folder (``evaluation_jobs.keep``)."""
        from backend.api.v2 import evaluation_jobs, model_binding, read_form, store
        from backend.api.v2.verdict import detection_threshold
        cutoff = detection_threshold(self.meta, override)
        own = cutoff == detection_threshold(self.meta)
        path = self._evaluation_path(cutoff)
        stored = self.root / OWN_EVALUATION
        files = model_files.bundle(self.root)
        if files is not None:
            if own or OWN_EVALUATION not in files.digests:
                # An older designation without a file uses only an evaluation of these bytes, at either cutoff.
                return (self._read_evaluation(cutoff) if own else None) or evaluation_jobs.kept(self.project, self.root.name, cutoff) or dict(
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
            if files and not own:
                # The bound counts already say which cutoff was measured. A
                # different one requires a new measurement, never that file.
                recorded = model_binding.recorded(store.metadata(self.project)[0], self.root.name)
                small = (recorded or {}).get("thresholdEvaluation")
                if small and small.get("confidenceThreshold") != cutoff:
                    return None
            saved = self._read_evaluation(cutoff)
            if saved and (own or self._usable(saved, shown=True)):
                return saved
            return None

        managed = self.project.get("id") and (store.v2_dir(self.project) / "catalog.sqlite").is_file()

        def make():
            detector = self
            if files and self.files is None:
                model_files.bind(detector, files)

            def basis():
                # The training worker has no catalogue entry yet.
                return (evaluation_jobs.basis(self.project, self.root.name) if managed
                        else self.identity())

            noted = basis()
            identity = self.identity()

            def measure():
                result = detector.evaluate(cutoff)
                if (not noted or noted != basis()
                        or not model_files.same(identity, self.identity())
                        or files and not model_binding.matches(self.project, self.root.name, files.digest)):
                    raise model_files.changed_during_evaluation()
                return dict(result, measuredWith=identity)

            def publish(result):
                if managed:
                    from backend.api.v2.stored_results import publish_detector
                    publish_detector(self.project, self.root.name, self.meta, result)
                return result

            if read_form.active():
                return read_form.once((str(self.root), noted, cutoff), measure)
            if beside():
                detector = Detector(self.project, self.root.name)   # its files are read after ``noted``
                result = measure()
                if not own:
                    self._write(path, result, None, lambda: None)
                evaluation_jobs.keep(self.project, self.root.name, cutoff, result, noted)
                return publish(result)
            with model_files.measuring(self.root, path.name) if own else nullcontext(lambda: None) as written:
                result = self._write(path, measure(), own, written)
            return publish(result)

        def job():
            """The results of a project with a threshold of its own read two evaluations. One job makes both."""
            for each in cutoffs:
                self.saved_evaluation(each)

        if not managed:
            return have() or make()
        setting = store.metadata(self.project)[0].get("review_threshold")
        cutoffs = sorted({cutoff, detection_threshold(self.meta), detection_threshold(self.meta, setting)})
        result = evaluation_jobs.evaluated(self.project, self.root.name, cutoff, have, make, job=job,
                                           together=tuple(cutoffs), aside=make)
        if files and not own:
            return model_binding.threshold_evaluation(self.project, self.root.name, cutoff, self, files) or result
        return result

    def _write(self, path, result, own, written):
        """``own``: another reader may have finished the same evaluation first, and that one is kept."""
        fd, temporary = tempfile.mkstemp(dir=self.root)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as stream:
                json.dump(result, stream, ensure_ascii=False)
            if own:
                try:
                    written(lambda: os.link(temporary, path))
                    return result
                except FileExistsError:
                    if saved := self._read_evaluation(result["confidenceThreshold"]):
                        return saved
                except OSError:
                    pass  # a file system without links
            if own:
                written(lambda: os.replace(temporary, path))
            else:
                os.replace(temporary, path)
        finally:
            Path(temporary).unlink(missing_ok=True)
        from backend.api.v2 import model_binding
        if not own:
            model_binding.note_measurement(self.project, self.root.name, _digest(result), result)
        if getattr(self, "project", None):
            # The next cut-off replaces this file. What it shows a model would have passed is recorded first.
            from backend.api.v2 import missed_evidence
            missed_evidence.refresh(self.project)
        return result

    def _recipe(self):
        return json.loads((self.root / INPUT).read_text(encoding="utf-8"))

    def evaluation_rows(self, cohort):
        """Only the list frozen before fitting can identify the photos of either cohort."""
        recipe = self._recipe()
        rows = recipe.get("heldOutRows", []) if cohort == "test" else recipe["rows"]
        return dict(recipe, rows=[row for row in rows if row[2] == cohort])

    def finish_evaluation(self):
        """The evaluation at the model's own threshold, made and kept when there is none yet."""
        return self.saved_evaluation(finish=True)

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
        recipe = training_files.recipe(self.project["project_dir"], self.evaluation_rows(cohort), (cohort,))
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
            if split != cohort:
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
            matches = box_matches(truth, predictions, classes, cutoff)
            matched = set(matches.values())
            remaining = [(i, t) for i, t in enumerate(truth) if i not in matched]
            rotated = recipe.get("orientedLabels", {}).get(name, [])
            false = []
            for index, b in enumerate(predictions):
                if b["confidence"] < cutoff:
                    continue
                if index in matches:
                    counts[b["cls"]]["found"] += 1
                else:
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

def box_matches(truth, predictions, classes, cutoff):
    """Evaluation order and ties matter. Return prediction index -> annotation index."""
    remaining = list(enumerate(truth))
    matches = {}
    for j, b in enumerate(predictions):
        if b["confidence"] < cutoff:
            continue
        candidates = [(i, t) for i, t in remaining if classes[t[4]] == b["cls"]]
        if candidates:
            overlap = iou(
                np.array([b["x"], b["y"], b["x"] + b["w"], b["y"] + b["h"]]),
                np.array([t for _, t in candidates])[:, :4],
            )
            if max(overlap) >= 0.5:
                target = candidates[overlap.argmax()]
                matches[j] = target[0]
                remaining.remove(target)
    return matches
