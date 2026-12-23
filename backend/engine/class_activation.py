"""Where a classifier looked, rendered independently of the product verdict.

Each classifier family uses one standard method that needs no retraining:

* ``reciprocam``: GetiTune EfficientNet models exported with ReciproCAM (gradient-free class activation by
  masking feature-map cells). Only models trained with the explanation export have it.
* ``class_activation``: the fast classifier on a convolutional backbone. The linear head over pooled feature maps
  is decomposed exactly onto feature-map cells (``linear_head_map``).
* ``patch_similarity``: the fast classifier on a vision transformer. The same decomposition on patch tokens: each
  token's dot product with the head's class direction.

A map never feeds back into a verdict, a score or an order. It is computed on request, bounded in time and memory,
and a photo without a map gets a plain reason instead of an error.
"""

from concurrent.futures import ThreadPoolExecutor, TimeoutError
import contextvars
from dataclasses import dataclass
import io
import logging
import threading
import time

import numpy as np
from PIL import Image, ImageFilter, ImageOps

COLOUR = (255, 60, 12)
# One map at a time per server process: a hard memory bound under concurrent requests.
_slot = threading.BoundedSemaphore(1)


@dataclass(frozen=True)
class Outcome:
    grid: np.ndarray | None
    method: str | None
    reason: str | None
    target: str | None = None
    milliseconds: int | None = None


def class_map(maps, index, count):
    if maps.ndim != 4 or maps.shape[:2] != (1, count) or not 0 <= index < count:
        return None
    grid = maps[0, index]
    if not grid.size or not np.isfinite(grid).all():
        return None
    low, high = float(grid.min()), float(grid.max())
    if high <= low:
        return None
    return np.rint(255 * (grid.astype(np.float32) - low) / (high - low)).astype(np.uint8)


def model_pixels(model, source):
    """The photo exactly as the classifier's prediction sees it, as a normalised NCHW array."""
    image = ImageOps.exif_transpose(source).convert("RGB")
    if model.enhancement is not None:
        from .enhancement_runtime import Processor
        image = Processor(model.enhancement.recipe, model.enhancement.graph, display=True)(image)
    meta = model.metadata
    resized = image.resize(tuple(meta["input_size"]), Image.Resampling.BILINEAR)
    pixels = np.asarray(resized, dtype=np.float32) / 255
    pixels = (pixels - np.float32(meta["mean"])) / np.float32(meta["std"])
    return np.ascontiguousarray(pixels.transpose(2, 0, 1)[None])


CAM = "classifier-cam.onnx"
GRAPH = "classifier.onnx"


def graph(model, name):
    """(bytes or None, digest) of the graph a map is drawn from.

    What the caller already read and compared with the recorded model (``map_graph``) comes first, then the files the
    model is bound to, and only then the folder. None: a prepared graph with this digest is used and nothing is read."""
    given = getattr(model, "map_graph", None)
    if given and given[0] == name:
        return given[1:]
    if getattr(model, "files", None) is not None:
        return model.files.held(name).data, model.files.digests[name]
    from .model_files import contents
    path = model.root / name
    if path.is_symlink() or not path.is_file():
        raise ValueError("판정 근거를 제공하는 분류 모델이 아닙니다.")
    return contents(path)


def method(model):
    """The map method for this stored classifier, or None when the family has none."""
    if model is None:
        return None
    if getattr(model, "files", None) is not None:
        has_cam = CAM in model.files
    else:
        cam = model.root / CAM
        has_cam = not cam.is_symlink() and cam.is_file()
    if has_cam:
        return "reciprocam"
    meta = model.metadata
    if meta.get("engine") == "frozen_classifier":
        return "patch_similarity" if "dinov2" in str(meta.get("recipe", "")) else "class_activation"
    return None


def camera_map(model, source, target=None, run_options=None):
    session = model.cam_session
    from .linear_head_map import check_shape, MAX_FEATURE_VALUES, MAX_CLASSES, Unsupported
    shapes = {output.name: output.shape for output in session.get_outputs()}
    dims = check_shape(shapes["saliency_map"])
    if dims[1] > MAX_CLASSES or dims[1] * dims[2] * dims[3] > MAX_FEATURE_VALUES:
        raise Unsupported("class outputs exceed the memory bound")
    logits, maps = session.run(
        ["logits", "saliency_map"],
        {session.get_inputs()[0].name: model_pixels(model, source)},
        run_options,
    )
    classes = model.metadata["classes"]
    index = classes.index(target) if target is not None else int(logits[0].argmax())
    return classes[index], class_map(maps, index, len(classes))


def linear_map(model, source, target=None, run_options=None):
    from .linear_head_map import explainer
    classes = model.metadata["classes"]
    index, grid = explainer(model.root / GRAPH, held=graph(model, GRAPH)).explain(
        model_pixels(model, source), None if target is None else classes.index(target), run_options)
    return classes[index], grid


_worker = ThreadPoolExecutor(max_workers=1, thread_name_prefix="classification-map")
_current = contextvars.ContextVar("map_budget", default=None)


class Unavailable(Exception):
    pass


def check_deadline():
    budget = _current.get()
    if budget and time.monotonic() >= budget[0]:
        raise Unavailable("time_limit")


def bounded(work, seconds):
    """Reject contention immediately. Timed-out native work retains the slot until it actually exits."""
    if _current.get():
        check_deadline()
        return work()
    deadline = time.monotonic() + seconds
    slot = _slot
    if not slot.acquire(blocking=False):
        raise Unavailable("busy")
    budget = [deadline, None]

    def run():
        token = _current.set(budget)
        try:
            check_deadline()
            value = work()
            check_deadline()
            return value
        finally:
            _current.reset(token)
            slot.release()

    try:
        future = _worker.submit(contextvars.copy_context().run, run)
    except Exception:
        slot.release()
        raise
    try:
        return future.result(timeout=max(0, deadline - time.monotonic()))
    except TimeoutError:
        if budget[1] is not None:
            budget[1].terminate = True
        raise Unavailable("time_limit") from None


def explain(model, source, target=None, *, seconds=5.0):
    """Use the enclosing request's slot and deadline, or establish them for standalone measurements."""
    try:
        return bounded(lambda: _explain(model, source, target), seconds)
    except Unavailable as exc:
        return Outcome(None, None, str(exc))


def _explain(model, source, target):
    name = method(model)
    if name is None or (target is not None and target not in model.metadata.get("classes", [])):
        return Outcome(None, name, "unsupported_model")
    import onnxruntime as ort
    started = time.monotonic()
    options = ort.RunOptions()
    _current.get()[1] = options
    check_deadline()
    try:
        width, height = model.metadata["input_size"]
        if min(width, height) < 1 or width * height > 2048 ** 2:
            return Outcome(None, name, "unsupported_model")
        run = camera_map if name == "reciprocam" else linear_map
        label, grid = run(model, source, target, options)
        elapsed = round(1000 * (time.monotonic() - started))
        if options.terminate:
            return Outcome(None, name, "time_limit", milliseconds=elapsed)
        if grid is None:
            return Outcome(None, name, "no_evidence", label, elapsed)
        return Outcome(grid, name, None, label, elapsed)
    except Exception as exc:
        if options.terminate:
            return Outcome(None, name, "time_limit")
        from .linear_head_map import Unsupported
        if isinstance(exc, Unsupported):
            logging.getLogger(__name__).warning("Classifier map unavailable: %s", exc)
            return Outcome(None, name, "unsupported_model")
        logging.getLogger(__name__).exception("Classifier map failed")
        return Outcome(None, name, "failed")


def outline(grid, size):
    """A line around where the evidence reaches half of its peak, a little outside it.

    Nothing covers the area, however small it is: a colour over it would hide a faint defect from the person who
    decides. Where the area reaches the edge of the photo the line runs along that edge."""
    strength = np.asarray(Image.fromarray(np.asarray(grid, dtype=np.uint8)).resize(size, Image.Resampling.BILINEAR))
    if not strength.any():
        return Image.new("L", size, 0)
    line = max(2, round(max(size) / 200))
    area = Image.fromarray((strength >= strength.max() / 2).astype(np.uint8) * 255)
    inside = area.filter(ImageFilter.MaxFilter(4 * line + 1))
    border = np.array(inside.filter(ImageFilter.MaxFilter(2 * line + 1)))
    held = np.array(inside) > 0
    held[:line] = held[-line:] = held[:, :line] = held[:, -line:] = False
    border[held] = 0
    return Image.fromarray(border)


def overlay(grid, size, long_side=512):
    """A transparent PNG of the photo's aspect with the outline of where the model looked."""
    width, height = size
    scale = long_side / max(width, height, 1)
    shape = (max(1, round(width * scale)), max(1, round(height * scale)))
    alpha = outline(grid, shape)
    layer = Image.new("RGBA", shape, (*COLOUR, 0))
    layer.putalpha(alpha)
    stream = io.BytesIO()
    layer.save(stream, "PNG", optimize=False)
    return stream.getvalue()


def tint(image, grid):
    """The photo with the same outline drawn on it."""
    return Image.composite(Image.new("RGB", image.size, COLOUR), image, outline(grid, image.size))
