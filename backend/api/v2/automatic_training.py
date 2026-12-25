"""Plan a bounded inspection search from training labels and the installed engines."""
from . import anomaly, detection, store, training_options as options
from .verdict import project_normal_classes

# What a classification compares its one-button training with. Each of them is a training of the EfficientNet model: the
# fast classifier has no setting of its own that could differ.
FURTHER_CLASSIFICATION = (dict(augmentation="strong"), dict(inputSize=320), dict(augmentation="none"))


# A search for which the server would choose the candidates (``picked``).
NO_FILE = "이 서버가 고를 수 있는 모델의 사전 학습 파일이 없어 후보 시험을 시작하지 않습니다."
REFUSED = "이 서버가 고르는 후보는 모두 사전 학습 파일 없이 처음부터 시작하므로 후보 시험을 시작하지 않습니다."
FILE_FIRST = "후보를 비교하려면 관리자가 먼저 ‘분류 경량형’ 모델의 사전 학습 파일을 설치해야 합니다."
SETTING_FIRST = "후보를 비교하려면 관리자가 먼저 서버의 사전 학습 설정을 확인해야 합니다."
ONE_BUTTON = "지금 학습하려면 학습 화면에서 기본 모델 1개를 학습하십시오."


def from_nothing(request, project, state, plan=None):
    """Would this candidate start without learned weights? ``None`` asks it of the one-button training itself.
    The answer is what the page says of such a start (``scratch_recipe.facts``), or None."""
    from . import routes

    return routes._scratch_facts(request, project, state, "fast", plan)


def further(request, project, state):
    """The candidates beside the one-button training of a classification. None of them starts from nothing: that takes
    many times as long, and its model could be chosen although it can never pass a photo by itself."""
    if from_nothing(request, project, state):
        return []  # from nothing there is one setting (scratch_recipe), so there is nothing to compare it with
    plans = [options.Advanced(**chosen) for chosen in FURTHER_CLASSIFICATION]
    return [plan for plan in plans if not from_nothing(request, project, state, plan)]


def single_reason(request, project, state):
    """Why an automatic training of this classification trains one model at every strength, or None."""
    if project["task"] != "classification" or further(request, project, state):
        return None
    return "from_nothing" if from_nothing(request, project, state) else "others_from_nothing"


def picked(request, project, state, plans, budget):
    """The candidates of a search for which the person named none, and why the server cannot choose two (or None).

    As in the one-button training, no candidate starts from nothing while a model with its file can be trained;
    without any such file the choice stays as it is. The search answers with the reason, and the catalogue gives it to
    the form, which says it before the press."""
    if project["task"] != "classification":
        return plans[:budget], None
    if not plans:  # the server is told to use the files, and there is none (options.search_choices)
        return [], f"{NO_FILE} {FILE_FIRST}"
    if not options.frozen_available():
        return plans[:budget], None
    # The weights belong to the model, whatever its input size.
    first = {plan.model: plan for plan in reversed(plans)}
    nothing = {model: from_nothing(request, project, state, plan) for model, plan in first.items()}
    chosen = [plan for plan in plans if not nothing[plan.model]][:budget]
    if len(chosen) >= 2:
        return chosen, None
    way = SETTING_FIRST if nothing[plans[0].model]["reason"] == "server_disabled" else FILE_FIRST
    return chosen, f"{REFUSED} {way} {ONE_BUTTON}"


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
        plans.extend(further(request, project, state))
    return plans[:budget]


def winner(rows, *, baseline=True):
    """Compare identical validation photos. Keep the baseline on ties or missing evidence.

    ``baseline`` is False when the first candidate of the plan left no model or learned nothing. Then nothing has to
    be improved on in every count: the candidate with the fewest missed defects is chosen, and the first of equals."""
    has_baseline, baseline = baseline, rows[0]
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
        if candidate_rank < best_rank and (not has_baseline
                                           or all(a <= b for a, b in zip(candidate_rank, baseline_rank))):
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
    from . import model_manifests
    from .errors import ApiV2Error

    digest = entry["manifestDigest"]
    source = model_manifests.directory(project, digest) / "photos"
    if source.resolve() != Path(entry["frozenSource"]).resolve():
        raise ApiV2Error(409, "manifest_integrity", "학습 입력 기록을 확인하십시오.")
    photos = model_manifests.read(project, digest)["state"]["photos"].values()
    split = "test" if any(p.get("label") and p.get("split") == "test" for p in photos) else "val"
    rows = []
    for photo in photos:
        if not photo.get("label") or photo.get("split") != split:
            continue
        path = source / store.photo_folder(photo) / photo["file"]
        if path.resolve() != path or not path.is_relative_to(source) or not path.is_file() or store.sha256_file(path) != photo["sha256"]:
            raise ApiV2Error(409, "photo_integrity", "평가 사진의 원본을 확인하십시오.")
        rows.append((str(path), photo["label"], split))
    return rows
