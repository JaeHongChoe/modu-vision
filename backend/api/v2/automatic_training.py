"""Plan a bounded inspection search from training labels and the installed engines."""
from . import anomaly, detection, store, training_options as options
from .verdict import project_normal_classes


def candidates(request, project, budget):
    from . import routes

    task = project["task"]
    state = store.read_state(project)
    photos = state["photos"]
    assigned = routes._prepare_split(project, state, None)
    if task in ("detection", "segmentation"):
        reviewed = [(key, p) for key, p in sorted(photos.items()) if p.get("reviewed")]
        detection.assign_splits(reviewed, assigned, masks=task == "segmentation")
        labelled = [p for _, p in reviewed]
    else:
        labelled = [p for p in photos.values() if p.get("label")]
        if task == "anomaly":
            for key, split in (assigned or anomaly.partitions(photos)).items():
                photos[key]["split"] = split
        else:
            store.assign_splits(state)

    train = [p for p in labelled if p.get("split") == "train"]
    validation = [p for p in labelled if p.get("split") == "val"]
    if task in ("detection", "segmentation"):
        annotation = "boxes" if task == "detection" else "defectPixels"
        val_labels = {bool(p.get(annotation)) for p in validation}
    else:
        val_labels = {p["label"] for p in validation}
    # A repeated part or duplicate photo must not support a claim about a new group.
    if any(len({photos[pid].get("split") for pid in group} - {None}) > 1
           for group in anomaly.part_groups(photos)):
        return []
    if len(val_labels) < 2 or not train:
        return []
    if task == "classification":
        if routes._training_profile(request) in ("legacy", "smoke"):
            return []
        normals = project_normal_classes(store.all_labels(state), state)
        if normals and (not val_labels & normals or not val_labels - normals):
            return []
    # An empty recipe is the actual one-button baseline (including adaptive sizing).
    plans = [options.Advanced()]
    if task == "segmentation":
        defects = sorted({c for p in train for c in p.get("defectPixels", {})})
        if len(defects) == 1 and any(not p.get("defectPixels") for p in train):
            plans.append(options.Advanced(synthesis=options.Synthesis(
                mode="mixed", targetClass=defects[0], pasteFraction=1, syntheticPerGood=.25)))
        plans.extend([options.Advanced(learningRate=.00006), options.Advanced(inputSize=512),
                      options.Advanced(augmentation="none")])
    elif task == "detection":
        plans.extend([options.Advanced(augmentation="none"), options.Advanced(inputSize=640),
                      options.Advanced(tileSize=512, tileOverlap=128)])
    elif task == "anomaly":
        if options.available("anomalib_anomalydino_s"):
            plans.append(options.Advanced(model="anomalib_anomalydino_s"))
        plans.extend([options.Advanced(inputMode="tile"), options.Advanced(inputSize=384, inputMode="whole"),
                      options.Advanced(inputSize=384, inputMode="combined")])
    else:
        plans.extend([options.Advanced(augmentation="strong"), options.Advanced(inputSize=320),
                      options.Advanced(augmentation="none")])
    return plans[:budget]


def winner(rows):
    """Compare identical validation photos. Keep the baseline on ties or missing evidence."""
    baseline = rows[0]
    reference = baseline["validation"]
    keys = ["missed", "flaggedGood"] if reference.get("missed") is not None else []
    if reference.get("wrong") is not None:
        keys.append("wrong")
    higher_is_better = ("locationHits", "sufficientLocalization")
    keys.extend(key for key in higher_is_better if reference.get(key) is not None)
    if not keys or not reference.get("photoIdsHash") or any(reference.get(k) is None for k in keys):
        return baseline

    def rank(scores):
        return tuple(-scores[k] if k in higher_is_better else scores[k] for k in keys)

    baseline_rank = best_rank = rank(reference)
    best = baseline
    for row in rows[1:]:
        scores = row.get("validation") or {}
        if (row["state"] != "done" or scores.get("photoIdsHash") != reference["photoIdsHash"]
                or any(scores.get(k) is None for k in keys)):
            continue
        candidate_rank = rank(scores)
        if candidate_rank < best_rank and all(a <= b for a, b in zip(candidate_rank, baseline_rank)):
            best, best_rank = row, candidate_rank
    return best


def box_hits(predictions, targets, cutoff):
    from backend.engine.evaluation_evidence import match_objects

    def box(row):
        x, y = row["x"], row["y"]
        return dict(label=row["cls"], box=[x, y, x + row["w"], y + row["h"]],
                    confidence=row.get("confidence", 1.0))

    matches = match_objects([box(row) for row in predictions], [box(row) for row in targets],
                            confidence_threshold=cutoff)
    return len(matches["matches"])


def evaluation_rows(project, entry):
    from pathlib import Path
    from . import inspection_region, model_manifests
    from .errors import ApiV2Error

    digest = entry["manifestDigest"]
    source = model_manifests.directory(project, digest) / "photos"
    if source.resolve() != Path(entry["frozenSource"]).resolve():
        raise ApiV2Error(409, "manifest_integrity", "학습 입력 기록을 확인하십시오.")
    state = model_manifests.read(project, digest)["state"]
    photos, region = state["photos"].values(), state.get(inspection_region.APPLIED)

    def intact(path, photo):
        if store.sha256_file(path) == photo["sha256"]:
            return True
        # A photo that carries an orientation, or lies under a mask, is staged as an upright or masked copy.
        original = model_manifests.object_path(project, photo["sha256"])
        return (original.is_file() and store.sha256_file(original) == photo["sha256"]
                and inspection_region.placed(original, path, region))

    split = "test" if any(p.get("label") and p.get("split") == "test" for p in photos) else "val"
    rows = []
    for photo in photos:
        if not photo.get("label") or photo.get("split") != split:
            continue
        path = source / store.photo_folder(photo) / photo["file"]
        if path.resolve() != path or not path.is_relative_to(source) or not path.is_file() or not intact(path, photo):
            raise ApiV2Error(409, "photo_integrity", "평가 사진의 원본을 확인하십시오.")
        rows.append((str(path), photo["label"], split))
    return rows
