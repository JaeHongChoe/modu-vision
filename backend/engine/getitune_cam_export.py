"""Optional GetiTune ONNX explanation export for EfficientNet-B0/B3."""

import logging
from pathlib import Path
import shutil

import numpy as np
import onnxruntime as ort
from getitune.types.export import ExportFormat


def export_cam(engine, checkpoint, root, size):
    artifact = root / "classifier-cam.onnx"
    try:
        exported = Path(engine.export(
            checkpoint=checkpoint, export_format=ExportFormat.ONNX, explain=True
        ))
        options = ort.SessionOptions()
        options.intra_op_num_threads = 2
        model = ort.InferenceSession(str(exported), options, providers=["CPUExecutionProvider"])
        logits, maps = model.run(
            ["logits", "saliency_map"],
            {model.get_inputs()[0].name: np.zeros((1, 3, size, size), dtype=np.float32)},
        )
        if maps.ndim != 4 or maps.shape[:2] != logits.shape or not np.isfinite(logits).all():
            raise ValueError("Unexpected ReciproCAM output")
        shutil.copyfile(exported, artifact)
    except Exception:
        artifact.unlink(missing_ok=True)
        logging.getLogger(__name__).exception("Optional classifier explanation export unavailable")
