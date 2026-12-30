"""The actual resize before prediction. No photo or model is opened for inference."""
from pathlib import Path

from pydantic import BaseModel

from backend.engine.checkpoint_paths import trusted_job_dir
from backend.engine.segmentation_geometry import tile_geometry
from . import model_description, photo_pages


class ModelInputSize(BaseModel):
    width: int
    height: int
    tile: int | None
    combined: bool
    reduces: bool
    smallerThanPixel: float | None


class ModelInputSizes(BaseModel):
    complete: bool
    items: dict[str, ModelInputSize]


def _positive(value):
    return type(value) is int and value > 0


def measured(task, meta, sources):
    """Sources are (width, height, defect side). Inspection regions mask pixels in place, never crop."""
    size = meta.get("input_size") or meta.get("inputSize") or (meta.get("trainingOptions") or {}).get("inputSize")
    tile = meta.get("tileSize") if task in ("detection", "segmentation") else None
    combined = False
    if meta.get("engine") == "patch":
        tile = size = meta.get("patchSize")
    elif task == "anomaly":
        size = meta.get("tileSize")
        tile = None if meta.get("inputMode") == "whole" else size
        combined = meta.get("inputMode") == "combined"
    if _positive(size):
        size = [size, size]
    if not isinstance(size, (list, tuple)) or len(size) != 2 or not all(map(_positive, size)):
        return None
    if tile and not _positive(tile):
        return None
    iw, ih = size
    reduces = bool(sources)
    missed = None
    for w, h, pixels in sources:
        if not (_positive(w) and _positive(h)):
            reduces = False
            continue
        part = tile
        if task == "segmentation" and tile and meta.get("autoTile"):
            overlap = meta.get("tileOverlap")
            if type(overlap) is not int or not 0 <= overlap < tile:
                return None
            part, _ = tile_geometry(meta, (w, h))
        if part:
            w, h = min(w, part), min(h, part)
        # A short side can lie along either axis. Equality is still one input pixel.
        reduces = reduces and (iw < w or ih < h)
        if pixels is not None and (pixels * iw < w or pixels * ih < h):
            missed = min(pixels, missed) if missed is not None else pixels
    return ModelInputSize(width=iw, height=ih, tile=tile or None, combined=combined, reduces=reduces, smallerThanPixel=missed)


def for_project(project, defect):
    """Read dimensions once for the whole page, outside the model list. A drawn mark belongs to its own photo."""
    items = {}
    sources = []
    with photo_pages.connection(project) as db:
        ids = [row[0] for row in db.execute(
            """SELECT id FROM jobs WHERE json_extract(body,'$.kind')='training'
                AND json_extract(body,'$.last_state')='done' AND json_extract(body,'$.deletedAt') IS NULL""")]
        sources.extend((w, h, defect.stated) for w, h in db.execute(
            "SELECT DISTINCT json_extract(body,'$.width'),json_extract(body,'$.height') FROM photos"))
        if defect.labelled:
            sources.extend((w, h, defect.labelled.pixels) for w, h in db.execute(
                "SELECT json_extract(body,'$.width'),json_extract(body,'$.height') FROM photos WHERE id=?",
                (defect.labelled.photoId,)))
    root = Path(project["models_dir"]).resolve()
    for model_id in ids:
        folder = trusted_job_dir(model_id, project_models_dir=root)
        if not folder or folder.parent != root:
            continue
        try:
            meta = model_description.require(project, model_id)
        except model_description.Unread:
            continue
        if record := measured(project["task"], meta, sources):
            items[model_id] = record
    return ModelInputSizes(complete=defect.complete, items=items)
