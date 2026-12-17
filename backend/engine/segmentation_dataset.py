"""Materialize only training and checkpoint-selection examples in the engine dataset."""

from segmentation_geometry import tile_geometry, windows

from datumaro.experimental import Dataset, Sample
from datumaro.experimental.categories import MaskCategories
from datumaro.experimental.fields import (
    Subset,
    image_path_field,
    mask_field,
    subset_field,
)
import numpy as np
from PIL import Image


class Row(Sample):
    image: str = image_path_field()
    masks: np.ndarray = mask_field(channels_first=True, has_channels_dim=True)
    subset: Subset = subset_field()


def dataset(recipe, work, subsets):
    classes = recipe["classes"]
    data = Dataset(
        Row,
        categories={
            # Datumaro validates pixel values against the colour map. Index 255
            # is a loss ignore value, while the model still has len(classes) labels.
            "masks": MaskCategories.generate(
                size=256 if "tileOverlap" in recipe else len(classes), labels=classes
            )
        },
    )
    hist = np.zeros(len(classes), dtype=np.int64)
    count = 0
    size = (recipe["input_size"],) * 2
    policy = recipe.get("advanced", {}).get("synthesis")
    from synthetic_defects import count_regions, donors, synthesis_unavailable, training_sample, tile_roi

    rng = np.random.default_rng(recipe.get("advanced", {}).get("seed", 472))
    pool = donors(recipe, policy, rng) if policy else []
    counts = dict(realDefectPhotos=0, goodPhotos=0, syntheticDefects=0, pastedDefects=0)
    # Keep the draw order of successful runs. A very small training set can draw zero
    # times even with a positive rate. Retain only coordinates, never a full image.
    fallback = None
    attempted = False

    def generate(image, box, roi, pid, i, j):
        nonlocal count
        sampled = training_sample(
            np.asarray(image.crop(box).convert("RGB")),
            policy,
            rng,
            pool,
            roi=roi,
            cls=classes.index(policy["targetClass"]),
        )
        if sampled is None:
            return
        rgb, exact, pasted = sampled
        label = np.asarray(Image.fromarray(exact).resize(size, Image.Resampling.NEAREST))
        if not label.any():
            return
        generated_path = work / f"synthetic-{pid}-{i}-{j}.png"
        Image.fromarray(rgb).resize(size, Image.Resampling.BILINEAR).save(generated_path)
        data.append(Row(image=str(generated_path), masks=label[None], subset=subsets["train"]))
        hist[:] += np.bincount(label.ravel(), minlength=len(classes))
        count += 1
        counts["syntheticDefects"] += 1
        counts["pastedDefects"] += pasted

    for path, maskpath, split, pid, _ in recipe["rows"]:
        if split == "test":
            continue
        with Image.open(path) as im, Image.open(maskpath) as truth:
            good = truth.getbbox() is None
            if policy and split == "train":
                if not good and (
                    policy["mode"] == "syntheticOnly"
                    or rng.random() >= policy["realFraction"]
                ):
                    continue
                counts["goodPhotos" if good else "realDefectPhotos"] += 1
                if not good:
                    counts["realDefectRegions"] = counts.get(
                        "realDefectRegions", 0
                    ) + count_regions(np.asarray(truth))
            kept_empty = False
            tile_size, overlap = tile_geometry(recipe, im.size)
            boxes = list(windows(im.size, tile_size, overlap))
            if overlap is not None and split == "train":
                from inspection_tiles import clipped_mask, mask_regions, texture
                ids, areas = mask_regions(np.asarray(truth))
                backgrounds = [box for box in boxes if not truth.crop(box).getbbox()]
                ranked = sorted(backgrounds, key=lambda box: texture(im, box), reverse=True)
                allowed = set(ranked[:max(1, (len(boxes)-len(ranked))//3)])
                boxes = [box for box in boxes if box not in backgrounds or box in allowed]
            if policy and split == "train" and good:
                boxes = [
                    boxes[j]
                    for j in rng.choice(len(boxes), min(12, len(boxes)), replace=False)
                ]
            if policy and split == "val" and len(boxes) > 12:
                # Keep every annotated tile and a fixed sample of background for checkpoint selection.
                # Independent evaluation still reads every pixel of every held-out photo.
                background_sample = set(rng.choice(len(boxes), 12, replace=False))
                boxes = [
                    box
                    for i, box in enumerate(boxes)
                    if i in background_sample or truth.crop(box).getbbox()
                ]
            for i, box in enumerate(boxes):
                crop = truth.crop(box)
                if overlap is not None and split == "train" and crop.getbbox():
                    values = clipped_mask(crop, box, ids, areas)
                    if not np.any((values > 0) & (values < 255)):
                        continue
                    crop = Image.fromarray(values)
                mask = np.asarray(crop.resize(size, Image.Resampling.NEAREST))
                if np.all(mask == 255):
                    continue
                if policy and split == "train" and good:
                    roi = tile_roi(policy, im.size, box)
                    ratio = (
                        policy["syntheticPerGood"]
                        if min(roi[2] - roi[0], roi[3] - roi[1]) >= policy["size"][0]
                        else 0
                    )
                    if ratio > 0 and fallback is None:
                        fallback = path, box, roi, pid, i
                    for j in range(int(ratio) + int(rng.random() < ratio % 1)):
                        attempted = True
                        generate(im, box, roi, pid, i, j)
                if split == "train" and not mask.any():
                    if overlap is None and kept_empty and not (policy and good):
                        continue
                    kept_empty = True
                imgpath = work / f"{pid}-{i}.png"
                im.crop(box).resize(size, Image.Resampling.BILINEAR).save(imgpath)
                data.append(
                    Row(image=str(imgpath), masks=mask[None], subset=subsets[split])
                )
                if split == "train":
                    hist += np.bincount(mask[mask != 255], minlength=len(classes))
                    count += 1
    if policy:
        if not attempted and fallback is not None:
            path, box, roi, pid, i = fallback
            with Image.open(path) as im:
                generate(im, box, roi, pid, i, 0)
        if not counts["syntheticDefects"]:
            synthesis_unavailable("synthesis_empty")
        recipe["synthesisCounts"] = counts
    weights = np.sqrt(hist.max() / np.maximum(hist, 1)).clip(1, 50)
    return data, count, weights.tolist()
