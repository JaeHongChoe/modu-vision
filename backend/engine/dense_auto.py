"""The automatic detection and segmentation setting: input size, tiling, training length and model.

The one-button training measures the reviewed training labels and the photo sizes, then picks:

* the input size and, for photos much larger than the input, overlapping tiles, so that the small
  defects (the tenth-percentile short edge of the training boxes) keep at least ``MIN_DEFECT_PIXELS`` input
  pixels, the finest YOLOX stride;
* a training length in optimizer steps rather than epochs, stopped early on validation recall;
* the largest detection model whose pretrained file an administrator approved and whose training fits
  the free GPU memory.

Measured on public sets in docs/rebuild/detection-quality-defaults.md. The engine records the plan in
the model metadata (``automaticSetting``) so the result screen and the manual can show why it was chosen.
"""

from math import ceil
from statistics import median

MIN_DEFECT_PIXELS = 8
TINY_SHARE = 0.04
WHOLE_INPUTS = (416, 640)
TILE_INPUT = 640
TILE_SIZES = (1024, 768, 640)
MAX_TILES = 64
# Optimizer steps at batch four. The earlier 700 GPU steps stopped PCB photos while recall still rose.
GPU_STEPS = 3000
CPU_STEPS = 250
GPU_EPOCHS = (30, 150)
CPU_EPOCHS = (10, 50)
# Validation epochs without improvement of COCO recall before stopping (after the engine's warm-up).
GPU_PATIENCE = 15
SEGMENTATION_PRETRAINED_LR = 0.00006


def box_geometry(train):
    """Short edges and long edges of the training boxes and the photo long sides, in photo pixels."""
    sizes = {image["id"]: (image["width"], image["height"]) for image in train.get("images", [])}
    short, long_, relative = [], [], []
    for ann in train.get("annotations", []):
        w, h = ann["bbox"][2:4]
        if w <= 0 or h <= 0 or ann["image_id"] not in sizes:
            continue
        short.append(min(w, h))
        long_.append(max(w, h))
        relative.append(min(w, h) / max(sizes[ann["image_id"]]))
    photo_long = [max(size) for size in sizes.values()]
    return short, long_, relative, photo_long


def percentile(values, q):
    ordered = sorted(values)
    if not ordered:
        return None
    index = min(len(ordered) - 1, max(0, int(round(q * (len(ordered) - 1)))))
    return ordered[index]


def sharp(edges, scale):
    """Small defects stay visible: the tenth percentile reaches the finest stride and fewer than
    ``TINY_SHARE`` of the boxes fall below half of it (the earlier 640 rule, kept for small tails)."""
    if percentile(edges, .1) * scale < MIN_DEFECT_PIXELS:
        return False
    return sum(edge * scale < MIN_DEFECT_PIXELS / 2 for edge in edges) < TINY_SHARE * len(edges)


def tile_count(width, height, tile, overlap):
    step = tile - overlap
    return (1 + ceil(max(0, width - tile) / step)) * (1 + ceil(max(0, height - tile) / step))


def detection_geometry(train, device):
    """Input size and tiling from the measured defect and photo sizes."""
    short, long_, relative, photo_long = box_geometry(train)
    gpu = device.startswith("cuda")
    plan = dict(boxCount=len(short), photoLongSide=median(photo_long) if photo_long else None,
                defectShortEdgeP10=percentile(short, .1), defectShortEdgeMedian=percentile(short, .5))
    if not short or not photo_long:
        return dict(plan, inputSize=416, tileSize=None, tileOverlap=None, reason="no_boxes")
    small = percentile(relative, .1)
    whole = [size for size in WHOLE_INPUTS if gpu or size == 416]
    for size in whole:
        if sharp(relative, size):
            return dict(plan, inputSize=size, tileSize=None, tileOverlap=None,
                        defectShortEdgeP10AtInput=small * size,
                        reason="whole_photo" if size == 416 else "small_defects_larger_input")
    largest = max(whole)
    if not gpu:
        # Tiles multiply the CPU work per photo; CPU training keeps the whole photo.
        return dict(plan, inputSize=largest, tileSize=None, tileOverlap=None,
                    defectShortEdgeP10AtInput=small * largest, reason="cpu_whole_photo")
    p10 = percentile(short, .1)
    widest = max((image["width"], image["height"]) for image in train["images"])
    # Tiles smaller than the photo and within the window limit, largest first. Take the largest that still
    # shows the small defects at the finest stride, otherwise the smallest one (640 is native pixels).
    usable = [tile for tile in TILE_SIZES if tile < plan["photoLongSide"]
              and tile_count(*widest, tile, tile // 4) <= MAX_TILES]
    if usable:
        clear = [tile for tile in usable if sharp(short, TILE_INPUT / tile)]
        tile = clear[0] if clear else usable[-1]
        return dict(plan, inputSize=TILE_INPUT, tileSize=tile, tileOverlap=tile // 4,
                    defectShortEdgeP10AtInput=p10 * TILE_INPUT / tile, reason="small_defects_tiles")
    return dict(plan, inputSize=largest, tileSize=None, tileOverlap=None,
                defectShortEdgeP10AtInput=small * largest, reason="largest_whole_photo")


def training_length(photos, device, tiles_per_photo=1.0):
    """Epoch limit from a step budget; early stopping ends most runs before it."""
    gpu = device.startswith("cuda")
    steps_per_epoch = max(1, ceil(photos * tiles_per_photo / 4))
    low, high = GPU_EPOCHS if gpu else CPU_EPOCHS
    epochs = max(low, min(high, ceil((GPU_STEPS if gpu else CPU_STEPS) / steps_per_epoch)))
    return dict(epochs=epochs, stepsPerEpoch=steps_per_epoch, patience=GPU_PATIENCE if gpu else None)


def time_budget(photos, device, epochs=None, steps_per_epoch=None):
    """Seconds after which the run stops at the next validation; scales with the planned steps."""
    if device.startswith("cuda"):
        steps = (epochs or 1) * (steps_per_epoch or 1)
        return max(900, 6 * photos, int(0.6 * steps))
    return max(900, 10 * photos)


def segmentation_budget(photos, device):
    """Segmentation tiles cost several times a detection step; the 600 s detection floor stopped
    pretrained SegNeXt-T at 8-12 epochs before validation Dice moved (see detection-quality-defaults.md)."""
    if device.startswith("cuda"):
        return max(1800, 8 * photos)
    return max(900, 10 * photos)


def detection_model(device, memory_fits, weight_state):
    """The largest detection model with an approved pretrained file whose training fits the GPU.

    ``memory_fits(model)`` answers for the planned batch and input; ``weight_state(model)`` is
    ``training_recipes.weight_state`` with approval required.
    """
    if not device.startswith("cuda"):
        return "yolox_tiny", "cpu"
    if weight_state("yolox_s") == "verified":
        if memory_fits("yolox_s"):
            return "yolox_s", "approved_larger_model"
        return "yolox_tiny", "larger_model_memory"
    return "yolox_tiny", "larger_model_not_approved"


# CUDA context and fixed allocations, then bytes per input pixel per photo, before the 25% margin.
# Measurements in detection-quality-defaults.md and training-memory-2026-12-27.md.
MEMORY = {
    "yolox_tiny": (0.5 * 1024**3, 1150),
    "yolox_s": (0.6 * 1024**3, 1900),
    "efficientnet_b0": (540 * 1024**2, 2700),
    "efficientnet_b3": (620 * 1024**2, 3800),
    "frozen_resnet18": (520 * 1024**2, 128),
    "segnext_t": (600 * 1024**2, 2350),
    "segnext_s": (680 * 1024**2, 3450),
}
MEMORY_MARGIN = 1.25
LARGEST = {"classification": "efficientnet_b3", "segmentation": "segnext_s", "detection": "yolox_s"}


def training_memory_bytes(model, batch, size, task="detection"):
    base, per_pixel = MEMORY[model if model in MEMORY else LARGEST[task]]
    return int(MEMORY_MARGIN * (base + batch * size * size * per_pixel))


def memory_model(task, options, defaults):
    return (options.get("model") or (defaults.get("automatic_setting") or {}).get("model")
            or defaults.get("backbone") or {"segmentation": "segnext_t", "detection": "yolox_tiny"}.get(task))


def memory_limit(free):
    return free * 4 // 5


def detection_plan(train, device, memory_fits, weight_state=None):
    """The whole one-button detection setting, recorded as the model's ``automaticSetting``."""
    if weight_state is None:
        from backend.engine.training_recipes import weight_state as state

        def weight_state(model):
            return state(model, require_approval=True)

    geometry = detection_geometry(train, device)
    model, model_reason = detection_model(device, lambda name: memory_fits(name, geometry["inputSize"]), weight_state)
    if device.startswith("cuda") and geometry["inputSize"] > 416 and not memory_fits(model, geometry["inputSize"]):
        geometry.update(inputSize=416, tileSize=None, tileOverlap=None, reason="gpu_memory_limit")
    photos = len(train.get("images", []))
    tiles = 1.5 if geometry["tileSize"] else 1.0
    length = training_length(photos, device, tiles)
    plan = dict(geometry, model=model, modelReason=model_reason, epochs=length["epochs"],
                stepsPerEpoch=length["stepsPerEpoch"], patience=length["patience"], trainPhotos=photos,
                trainingBudgetSeconds=time_budget(photos, device, length["epochs"], length["stepsPerEpoch"]))
    # The older record field the training screen and model list already read.
    short_416 = [416 * r for r in box_geometry(train)[2]]
    plan["inputSizePolicy"] = dict(inputSize=geometry["inputSize"], boxCount=len(short_416),
                                   shortSideBelow4At416Share=(sum(e < 4 for e in short_416) / len(short_416)
                                                              if short_416 else 0.0),
                                   reason=geometry["reason"])
    return plan
