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


def evaluation_rows(project, entry, *, splits=None):
    """The photos of the model's frozen manifest to evaluate: the test photos, without any the validation photos.
    ``splits``: all photos of these splits instead. Each is compared with what the manifest says of it."""
    from pathlib import Path
    from . import inspection_region, model_manifests
    from .errors import ApiV2Error

    digest = entry["manifestDigest"]
    source = model_manifests.directory(project, digest) / "photos"
    if source.resolve() != Path(entry["frozenSource"]).resolve():
        raise ApiV2Error(409, "manifest_integrity", "학습 입력 기록을 확인하십시오.")
    state = model_manifests.read(project, digest)["state"]
    photos, region = state["photos"].values(), state.get(inspection_region.APPLIED)
    if splits is None:
        splits = ("test",) if any(p.get("label") and p.get("split") == "test" for p in photos) else ("val",)
    rows = []
    for photo in photos:
        if not photo.get("label") or photo.get("split") not in splits:
            continue
        path = source / store.photo_folder(photo) / photo["file"]
        there = path.resolve() == path and path.is_relative_to(source) and path.is_file()
        try:
            changed = model_manifests.frozen_difference(project, photo, path, region) if there else "photo"
        except (ValueError, TypeError, KeyError, AttributeError):
            raise ApiV2Error(409, "manifest_integrity", "학습 입력 기록의 검사 영역을 읽을 수 없어 평가하지 "
                             "않았습니다. 다시 학습하십시오.") from None
        if changed:
            name = photo.get("name") or photo["file"]
            said = f"학습 이후 사진이 없어졌거나 바뀌어 평가하지 않았습니다: {name}. 다시 학습하십시오."
            if changed == "original":
                said = (f"보관한 사진 원본이 없거나 내용이 달라 평가하지 않았습니다: {name}. "
                        "관리자에게 사진 폴더 확인과 재색인을 요청하십시오.")
            raise ApiV2Error(409, "photo_integrity", said, details=dict(evaluationPhoto=name, changed=changed))
        rows.append((str(path), photo["label"], photo["split"]))
    return rows


def rows_after_a_move(project, model, entry):
    """All photos of a model that was trained at another place, or None: they are not proven, so the refusal by the
    fingerprint of its receipt stands. That fingerprint holds the path of the training folder and the times of its
    files, so no model keeps it through a restore.

    The proof: the receipt names a frozen manifest that this project holds, every photo of it is as it was, nothing
    else lies in the folder or in the labels kept beside it, and the reader that made the list for the training finds
    the same photos, labels, split and classes now."""
    from backend.api.routes_dataset import STUDIO_ANNOTATIONS_DIR
    from backend.engine.annotation_storage import dataset_overlay_scopes
    from backend.engine.checkpoint_paths import completed_job_receipt
    from backend.engine.dataset_fingerprint import _files_under
    from backend.engine.dataset_loaders import ClassificationDataset
    from backend.engine.training_files import present
    from . import model_manifests

    digest = entry.get("manifestDigest")
    receipt = completed_job_receipt(model.root) or {}
    trained_on = receipt.get("source_dataset_path")
    if not digest or entry.get("validationOnly") or not trained_on or not receipt.get("dataset_fingerprint"):
        return None
    source = model_manifests.directory(project, digest) / "photos"
    if present(project["project_dir"], trained_on) != source:
        return None
    splits = ("train", "val", "test")
    frozen = evaluation_rows(project, entry, splits=splits)
    try:
        found = [(str(path), dataset.classes[index], split) for split in splits
                 for dataset in (ClassificationDataset(source, split=split),) for path, index in dataset.samples]
        beside = [path for scope in dataset_overlay_scopes(source, STUDIO_ANNOTATIONS_DIR)
                  for path in _files_under(scope) if path.relative_to(scope).parts[0] != "metadata"]
        lying = sorted(map(str, _files_under(source)))
    except (OSError, ValueError):
        return None
    if (beside or lying != sorted(path for path, _, _ in frozen) or sorted(found) != sorted(frozen)
            or {label for _, label, _ in found} != set(model.metadata["classes"])):
        return None
    return found
