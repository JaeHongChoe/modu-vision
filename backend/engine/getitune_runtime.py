"""Serve the single-image GetiTune ONNX contract in the backend."""
from functools import cached_property
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
from PIL import Image, ImageOps

from backend.engine.checkpoint_paths import trusted_job_dir
from backend.engine.model_files import settings, stored, using


def upright(path):
    """The photo as inspection hands it to a model: EXIF orientation applied."""
    with Image.open(path) as image:
        return ImageOps.exif_transpose(image).convert("RGB")


def classifier(job_id, models_dir):
    root = trusted_job_dir(job_id, project_models_dir=models_dir)
    if root is None or root.parent != models_dir.resolve():
        return None
    meta = root / "model_meta.json"
    if not (root / "classifier.onnx").is_file():
        return None
    if meta.is_symlink() or not meta.is_file():
        raise ValueError("ONNX 모델 설정을 읽을 수 없습니다.")
    return Classifier(root)


class Classifier:
    files = None  # model_files.ModelFiles once bound

    def __init__(self, root):
        path = root / "classifier.onnx"
        if path.is_symlink() or not path.is_file():
            raise ValueError("ONNX 모델 파일을 찾을 수 없습니다.")
        self.root = root
        self.metadata = settings(root / "model_meta.json")

    @classmethod
    def held(cls, files):
        """The model in ``files``. Nothing is opened yet, and nothing is ever read from its folder."""
        model = cls.__new__(cls)
        model.root, model.files, model.metadata = files.root, files, files.json("model_meta.json")
        return model

    def load_files(self, files):
        """Judge from these bytes only: settings, scores and every session are taken from them now."""
        from .enhancement_runtime import from_files
        self.metadata = files.json("model_meta.json")
        self.files = files
        self.session = files.session("classifier.onnx")
        self.enhancement = from_files(files, self.metadata)

    @cached_property
    def session(self):
        from .inspection_session import session
        if self.files is not None:
            return self.files.session("classifier.onnx")
        return session(self.root / "classifier.onnx")

    @cached_property
    def cam_session(self):
        from .class_activation import graph
        import onnxruntime as ort
        options = ort.SessionOptions()
        options.intra_op_num_threads = 2
        data, _ = graph(self, "classifier-cam.onnx")
        return ort.InferenceSession(data, options, providers=["CPUExecutionProvider"])

    @cached_property
    def enhancement(self):
        from .enhancement_runtime import for_model, from_files
        return for_model(self.root, self.metadata) if self.files is None else from_files(self.files, self.metadata)

    def predict(self, image):
        if self.enhancement is not None:
            image = self.enhancement(image)
        from backend.engine.getitune_portable import classify
        return classify(self.session, self.metadata, image)

    def save_validation_scores(self, rows):
        scores = []
        for path, truth, split in rows:
            if split == "val":
                prediction, confidence = self.predict(upright(path))
                scores.append([truth, prediction, round(confidence, 4)])
        data = json.dumps(scores).encode()
        (self.root / "validation_scores.json").write_bytes(data)
        # Scores written before this receipt existed read the photos as stored.
        (self.root / "validation-scores-upright.json").write_text(
            json.dumps(dict(sha256=hashlib.sha256(data).hexdigest())), encoding="utf-8")

    @staticmethod
    def scores_read_upright(root):
        """True without scores, or when their receipt says that every photo was read upright."""
        scores, receipt = root / "validation_scores.json", root / "validation-scores-upright.json"
        if not scores.exists() and not scores.is_symlink():
            return True
        try:
            return (not scores.is_symlink() and not receipt.is_symlink()
                    and json.loads(receipt.read_text(encoding="utf-8"))["sha256"]
                    == hashlib.sha256(scores.read_bytes()).hexdigest())
        except (OSError, ValueError, KeyError, TypeError):
            return False

    def validation_scores(self):
        with using(self.files):
            text = stored(self.root / "validation_scores.json")
        return None if text is None else json.loads(text)

    def evaluate(self, source, *, rows=None):
        manifest = self.root / "getitune-input.json"
        if rows is None:
            if manifest.is_symlink():
                raise ValueError("학습 분할 파일을 읽을 수 없습니다.")
            rows = json.loads(manifest.read_text(encoding="utf-8"))["rows"]
        split = "test" if any(row[2] == "test" for row in rows) else "val"
        source = Path(source).resolve()
        labels = self.metadata["classes"]
        cells = [[0 for _ in labels] for _ in labels]
        predictions = []
        for name, truth, subset in rows:
            if subset != split:
                continue
            path = Path(name).resolve()
            if not path.is_relative_to(source):
                raise ValueError("학습 분할에 프로젝트 외부 사진이 있습니다.")
            prediction, confidence = self.predict(upright(path))
            cells[labels.index(truth)][labels.index(prediction)] += 1
            predictions.append(dict(file_path=str(path), file_name=path.name, ground_truth=truth,
                                    predicted_class=prediction, confidence=confidence, is_correct=prediction == truth))
        return dict(test_predictions=predictions, confusion_matrix=dict(matrix=cells, classes=labels),
                    evaluated_at=datetime.now(timezone.utc).isoformat(),
                    metrics=dict(evaluated_split=split, selection_overlap=split == "val"))
