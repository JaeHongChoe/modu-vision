"""GetiTune probabilities to original pixels, connected regions and photo decisions."""

from functools import cached_property
import json
import time
from pathlib import Path

import numpy as np
from PIL import Image

from backend.api.v2.verdict import detection_pass_evidence, detection_verdict
from backend.engine.segmentation_geometry import components, run_mask


REGION_MATCH_IOU = 0.1


def compare(truth, pred, classes, confidence, *, correspondence=None):
    t, targets = components(truth, classes)
    p, regions = components(pred, classes, confidence)
    both = (p > 0) & (t > 0) & (pred == truth)
    stride = len(regions) + 1
    pairs, intersections = np.unique(
        t[both].astype(np.int64) * stride + p[both], return_counts=True
    )
    candidates = []
    for pair, n in zip(pairs, intersections):
        i, j = divmod(int(pair), stride)
        i -= 1
        j -= 1
        iou = n / (targets[i]["area"] + regions[j]["area"] - n)
        if iou >= REGION_MATCH_IOU:
            candidates.append((iou, i, j))
    hits, used = set(), {}
    for _, i, j in sorted(candidates, reverse=True):
        if i not in hits and j not in used:
            hits.add(i)
            used[j] = i
    if correspondence is not None:
        correspondence.update(targets=targets, regions=regions, matches=used, componentIds=p)
    missed = [r for i, r in enumerate(targets) if i not in hits]
    false = [r for j, r in enumerate(regions) if j not in used]
    counts = {}
    for k, c in enumerate(classes[1:], 1):
        counts[c] = dict(
            found=sum(targets[i]["cls"] == c for i in hits),
            missed=sum(r["cls"] == c for r in missed),
            false=sum(r["cls"] == c for r in false),
            intersection=int(((truth == k) & (pred == k)).sum()),
            union=int(((truth == k) | (pred == k)).sum()),
        )
    return dict(
        perClass=counts,
        foundRegions=[r for j, r in enumerate(regions) if j in used],
        missedRegions=missed,
        falseRegions=false,
        defective=bool(targets),
        score=max((r["confidence"] for r in regions), default=0.0),
    )


class Segmenter:
    files = None  # model_files.ModelFiles once bound

    def __init__(self, root):
        from backend.api.v2 import model_description
        self.root = root
        self.meta = model_description.file(root / "model_meta.json", required=True)

    @staticmethod
    def _options():
        import onnxruntime as ort
        options = ort.SessionOptions()
        options.intra_op_num_threads = 4
        return options

    def load_files(self, files):
        """Judge from these bytes only: the settings and every session are taken from them now."""
        from backend.api.v2 import model_description
        from .enhancement_runtime import from_files
        self.meta = model_description.bound(files)
        self.files = files
        self.session = files.session("segmenter.onnx", self._options())
        self.enhancement = from_files(files, self.meta)

    @cached_property
    def session(self):
        from .inspection_session import session
        return session(self.root / "segmenter.onnx", self._options())

    @cached_property
    def enhancement(self):
        from .enhancement_runtime import for_model
        return for_model(self.root, self.meta)

    def run(self, im):
        if self.enhancement is not None:
            im = self.enhancement(im)
        return run_mask(self.session, self.meta, im)


def overlay(mask, classes):
    colours = np.zeros((256, 4), np.uint8)
    for i in range(1, len(classes)):
        colours[i] = [(i * 97) % 256, (i * 53) % 256, (i * 191) % 256, 155]
    return Image.fromarray(colours[mask])


def evaluate(root, recipe, cancelled, validation_only=False):
    from .model_files import measuring
    target = "validation-only.json" if validation_only else "segmentation-results.json"
    with measuring(root, target) as written:
        rows = _rows(root, recipe, cancelled, validation_only)
        if rows is not None:
            written(lambda: (root / target).write_text(json.dumps(rows), encoding="utf-8"))


def _rows(root, recipe, cancelled, validation_only):
    from backend.api.v2.image_cache import save_mask
    from backend.api.v2.model_manifests import prove_inputs

    given = [row for row in recipe["rows"] if row[2] == "val" or row[2] != "train" and not validation_only]
    prove_inputs(root.name, "segmentation", [(row[0], row[3], row[4]) for row in given])
    runtime = Segmenter(root)
    rows = []
    for image, maskpath, split, pid, name in given:
        if cancelled.is_set():
            return
        with Image.open(image) as im, Image.open(maskpath) as mask:
            start = time.monotonic()
            pred, confidence = runtime.run(im)
            elapsed = time.monotonic() - start
            row = compare(np.asarray(mask), pred, recipe["classes"], confidence)
        # The input lies directly in the project's v2 folder, or one level below it when a region is hidden.
        project_root = next((p for p in Path(image).parents if p.name == "v2"), Path(image).parent.parent)
        key = save_mask(project_root, root.name, overlay(pred, recipe["classes"]))
        rows.append(dict(inferenceSeconds=elapsed, photoId=pid, name=name, split=split, width=pred.shape[1],
                         height=pred.shape[0], maskClasses=recipe["classes"][1:],
                         predictionKey=key, **row))
    return rows


def assessment(rows, threshold, *, suspend=None):
    val = [r["score"] for r in rows if r["defective"] and r["split"] == "val"]
    facts = detection_pass_evidence(val, threshold)
    for row in rows:
        row["verdictAtThreshold"], row["verdict"] = decision(
            row["score"], threshold, facts
        )
    independent = [r for r in rows if r["split"] == "test"]
    if any(r["defective"] and r["verdictAtThreshold"] == "OK" for r in independent):
        facts["allowAutomaticPass"] = False
        for row in rows:
            row["verdictAtThreshold"], row["verdict"] = decision(
                row["score"], threshold, facts
            )
    if suspend is not None:
        facts["allowAutomaticPass"] = not suspend
        for row in rows:
            row["verdictAtThreshold"], row["verdict"] = decision(row["score"], threshold, facts)
    totals = {}
    evaluation_rows = independent or [row for row in rows if row["split"] == "val"]
    for row in evaluation_rows:
        for c, values in row["perClass"].items():
            sums = totals.setdefault(c, dict.fromkeys(values, 0))
            for k, v in values.items():
                sums[k] += v
    for values in totals.values():
        values["pixelIoU"] = (
            values["intersection"] / values["union"] if values["union"] else None
        )
    return dict(
        split="test" if independent else "val",
        threshold=threshold,
        passEvidence=facts,
        perClass=totals,
        photos=rows,
    )


def decision(score, threshold, facts):
    raw = detection_verdict([dict(confidence=score)] if score else [], threshold)
    return raw, "REVIEW" if raw == "OK" and not facts["allowAutomaticPass"] else raw
