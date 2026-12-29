"""Operating permission for spatial models. Checkpoint photos never add field evidence."""
from contextlib import contextmanager
import json
from pathlib import Path

from backend.engine.training_recipes import PINNED_WEIGHTS
from . import field_evidence, missed_evidence, model_binding, store, stored_results
from .errors import ApiV2Error, NotKnownYet


def shown_scores(evaluation):
    """[(defective, highest score, overflow score), ...] of the photos the evaluation shows."""
    return evaluation.get("testScores" if evaluation.get("split") == "test" else "validationScores") or ()


def validation_part(evaluation):
    """The same evaluation on the photos that chose the checkpoint. Rankings and cutoff previews read only this."""
    if "validation" not in evaluation:
        return evaluation
    return {**{key: value for key, value in evaluation.items() if key not in ("testScores", "mistakes")},
            **evaluation["validation"]}


def limited_photos(evaluation):
    """Both legacy and current evaluations must cover the whole review band.

    The engine counts truncations at the reject threshold. Inspection also needs
    boxes at the lower review threshold, which can overflow independently.
    """
    threshold = evaluation.get("confidenceThreshold")
    reported = evaluation.get("truncatedPhotos") or 0
    if threshold is None:
        return reported
    floor = min(threshold, max(.3, threshold - .2))
    limited = sum(row[2] is not None and row[2] >= floor for row in shown_scores(evaluation))
    return max(limited, reported)


def incomplete(evaluation):
    return evaluation.get("countsComplete") is False or bool(limited_photos(evaluation))


def detection_counts(evaluation):
    return {} if incomplete(evaluation) else evaluation.get("perClass", {})


def sufficient_localization(counts):
    found = sum(c["found"] for c in counts.values())
    total = found + sum(c["missed"] for c in counts.values())
    return found > total * .1


def weaker_counts(evaluation):
    """The counts the operating gate judges: a model that locates too little in either cohort stays held."""
    chosen = detection_counts(validation_part(evaluation))
    return detection_counts(evaluation) if sufficient_localization(chosen) else chosen


def weaker_segmentation_counts(rows):
    chosen = segmentation_counts(rows, "val")
    return segmentation_counts(rows) if sufficient_localization(chosen) else chosen


# A model that located a defect in fewer of the validation photos that hold one does not inspect.
PHOTO_LOCATION_TARGET = .7

FEW_FOUND = "이 모델로 검사하지 마십시오. 불량을 찾는 비율이 낮아 폴더 검사 화면에서 시험·운영 검사를 시작할 수 없습니다."
REFUSALS = {
    "box_limit": "이 모델로 검사하지 마십시오. 박스 수가 한도를 넘은 사진이 있어 불량을 찾는 비율을 확인하지 못했습니다.",
    "few_located": FEW_FOUND,
    "few_photos": FEW_FOUND,
}


def inspection_refusal(task, result, threshold=None):
    """A refusal on either cohort rules out inspection."""
    for part in cohorts(task, result):
        refusal = _cohort_refusal(task, part, threshold)
        if refusal:
            return refusal
    return None


def cohorts(task, result):
    yield result
    if not isinstance(result, dict) or result.get("family") == "patch":
        return
    if task == "detection" and "validation" in result:
        yield validation_part(result)
    if task == "segmentation" and result.get("photos") and shown_split(result["photos"]) == "test":
        yield dict(photos=[row for row in result["photos"] if row.get("split") == "val"])


def _cohort_refusal(task, result, threshold=None):
    """THE ONE ANSWER to "may a model with this evaluation inspect": None, or why not (``reason``, ``message``).

    The result page and both start screens say what this says, the home card leads to a new training by it, a
    designation is refused by it, and the gate gives no pass to a model that it refuses (``policy``). Only the weakness
    of the model itself is asked here: a missing approval of the pretrained file has its own answer
    (``designation.needs_pretrained_file``). A result without a measured defect gives no refusal.

    ``threshold``: the review threshold in force, for a segmentation (``located_at``). A detection is evaluated at it."""
    if task not in ("detection", "segmentation") or not isinstance(result, dict) or result.get("family") == "patch":
        return None
    try:
        if task == "detection" and incomplete(result):
            return dict(reason="box_limit", message=REFUSALS["box_limit"])
        recall = _measured_recall(task, result, threshold)
        found, total = recall["object"]["hit"], recall["object"]["total"]
        photos = recall.get("photo") or {}
        if not total:
            return None
        if not sufficient_localization({"all": dict(found=found, missed=total - found)}):
            reason = "few_located"
        elif photos.get("total") and photos["hit"] / photos["total"] < PHOTO_LOCATION_TARGET:
            reason = "few_photos"
        else:
            return None
    except (KeyError, TypeError, AttributeError, ValueError):
        return None
    return dict(reason=reason, message=REFUSALS[reason])


def located_at(rows, threshold):
    """The photo rows of a segmentation as an evaluation at this threshold counts them.

    The rows are written once, whatever the threshold. An area whose confidence stays below the threshold is no reject, and
    far enough below it is not even a re-check, so it is not found there: a detection counts its boxes the same way. A row
    that does not say how sure the model was of each area goes by the score of the photo."""
    if threshold is None:
        return rows

    def counted(row, name, count):
        found = count["found"]
        areas = [area.get("confidence") for area in row.get("foundRegions") or () if area.get("cls") == name]
        if len(areas) == found and None not in areas:
            sure = sum(confidence >= threshold for confidence in areas)
        else:
            sure = 0 if row.get("score") is not None and row["score"] < threshold else found
        return dict(count, found=sure, missed=count["missed"] + found - sure)

    return [dict(row, perClass={name: counted(row, name, count) for name, count in row["perClass"].items()}) for row in rows]


def counted_at(saved, threshold):
    """A stored segmentation evaluation as an evaluation at this threshold counts it: the verdict of every photo and the
    areas that were located (``located_at``), with the sums over them. THE ONE WAY from the rows of the training to a
    count at the criterion in use: the facts behind a pass, the result page, its report, the model list and the preview of
    a designation all come through here, also while that criterion is the one the rows were written with. An area that
    stays below the criterion is no finding, whatever the training wrote.

    The word of a photo is taken again only from a score that agrees with the word at the criterion it was written with. A
    record that names no criterion, or contradicts itself, keeps what it says: a miss that was written down stays one."""
    from .verdict import detection_pass_evidence, detection_verdict

    rows = saved.get("photos")
    if not isinstance(rows, list) or not rows or saved.get("family") == "patch":
        return saved
    if any(not isinstance(row.get("perClass"), dict) for row in rows):
        return saved   # an earlier record without the areas: nothing says what was located

    measured = saved.get("threshold")

    def verdict(row):
        if type(row.get("score")) not in (int, float) or type(measured) not in (int, float):
            return row
        boxes = [dict(confidence=row["score"])] if row["score"] else []
        if row.get("verdictAtThreshold") != detection_verdict(boxes, measured):
            return row
        return dict(row, verdictAtThreshold=detection_verdict(boxes, threshold))

    rows = [verdict(row) for row in located_at(rows, threshold)]
    counted = dict(saved, threshold=threshold, photos=rows)
    counted["validationRecall"] = validation_recall("segmentation", counted, segmentation_counts(rows))
    shown = [row for row in rows if row.get("split") == shown_split(rows)]
    if isinstance(saved.get("perClass"), dict):
        counted["perClass"] = {name: dict(sums, **{key: sum(row["perClass"].get(name, {}).get(key, 0) for row in shown)
                                                   for key in ("found", "missed")})
                               for name, sums in saved["perClass"].items()}
    if "falsePasses" in (saved.get("passEvidence") or {}):
        evidence = detection_pass_evidence([row.get("score") or 0 for row in rows
                                            if row.get("defective") and row.get("split") == "val"], threshold)
        counted["passEvidence"] = dict(evidence, **{key: value for key, value in saved["passEvidence"].items()
                                                    if key not in evidence or key == "allowAutomaticPass"})
    return counted


def _measured_recall(task, result, threshold=None):
    """What this evaluation located, or None when it did not measure it."""
    if task == "detection":
        counts = {} if incomplete(result) else result.get("perClass")
    else:
        rows = located_at(result.get("photos") or [], threshold)
        result, counts = dict(result, photos=rows), segmentation_counts(rows) if rows else None
    # An earlier record can hold the summary without the rows it was counted from.
    return validation_recall(task, result, counts) if counts else result.get("validationRecall")


def recorded_refusal(project, model_id, state=None):
    """``inspection_refusal`` from the saved evaluations only, for the pages that never run a model.

    ``state``: answer for the review threshold in force, and None when no saved evaluation was made at it."""
    try:
        saved = _recorded_evaluation(project, model_id, state)
    except stored_results.Unread:
        return dict(reason="evaluation_unreadable", message="저장된 평가를 읽지 못했습니다. 결과 확인 화면에서 다시 확인하십시오.")
    except NotKnownYet:
        return None   # a list whose next look knows the files of the model
    if saved and model_binding.other_files(project, model_id):
        return None
    return inspection_refusal(project.get("task"), saved, store.review_threshold(state or {}))


def operating_refusal(project, model_id, state):
    """Only an adverse finding stops inspection. Missing or unreadable results still hold passes."""
    refusal = recorded_refusal(project, model_id, state)
    if refusal and refusal["reason"] in REFUSALS:
        return refusal


def _criteria(state):
    return state.get("activeModelId"), state.get("review_threshold")


@contextmanager
def start_lock(project, model_id):
    """Read the potentially large evaluation before locking the project for admission."""
    if project["task"] not in ("detection", "segmentation"):
        with store.project_lock(project):
            yield None
        return
    from . import designation
    for _ in range(2):
        state, _counts = store.metadata(project)
        # An earlier project can acquire its first designation in migrate, inside the lock.
        operating = state.get("activeModelId") == model_id or designation.HISTORY not in state
        refusal = operating_refusal(project, model_id, state) if operating else None
        with store.project_lock(project):
            if _criteria(store.metadata(project)[0]) == _criteria(state):
                yield refusal
                return
    raise ApiV2Error(409, "inspection_policy_changed",
                     "검사 모델이나 판정 기준이 바뀌었습니다. 현재 설정을 확인한 뒤 검사를 시작하십시오.")


def _recorded_evaluation(project, model_id, state):
    """The saved evaluation at the review threshold of ``state`` (without a state: the model's own), or None."""
    task = project.get("task")
    if task not in ("detection", "segmentation") or not project.get("models_dir"):
        return None

    def saved(name):
        return stored_results.file(project, model_id, name)

    if task == "segmentation":
        # The engine saves the photo rows as a list; the result screen reads the same rows.
        rows = saved("segmentation-results.json")
        return dict(photos=rows) if isinstance(rows, list) else None
    override = store.review_threshold(state) if state and state.get("review_threshold") is not None else None
    result = saved("detection_evaluation.json")
    if result is None and project.get("project_dir"):
        from . import evaluation_jobs
        from .verdict import detection_threshold
        if model_binding.recorded(store.metadata(project)[0], model_id):
            cutoff = detection_threshold(stored_results.described(project, model_id, "model_meta.json"), override)
            return evaluation_jobs.kept(project, model_id, cutoff)
    if override is None or result and result.get("confidenceThreshold") == override:
        return result
    result = saved("detection_evaluation_override.json")
    if result and result.get("confidenceThreshold") == override:
        return result
    # The operating model keeps this evaluation in the project record, not in a file of its folder.
    kept = (model_binding.recorded(store.metadata(project)[0], model_id) or {}).get("thresholdEvaluation")
    return kept if kept and kept.get("confidenceThreshold") == override and "defectivePhotos" in kept else None


# The reason of the gate that no evidence of the field, no exception of a manager and no starting mode clears.
WEAK = "insufficient_localization"
# Nothing stored says what the model finds: no evaluation, one that cannot be read, or one of other files.
MISSING = "stored_evaluation_required"


def with_refusal(project, config):
    """The settings that a recipe or a record carries, with today's answer about its model at its own cutoff.

    One of an earlier version asked only for one defect in ten, so evidence of the field could open its gate for a model
    that may not inspect. Without an evaluation at that cutoff nothing says that it may. Asked wherever such settings
    decide about a pass."""
    if json.loads(config["key"])[3:4] == ["spatial-v2"]:
        model_id, cutoff = json.loads(config["key"])[:2]
        state = dict(review_threshold=cutoff)
        try:
            result = _recorded_evaluation(project, model_id, state)
        except stored_results.Unread:
            return dict(config, baseReason=MISSING)
        if model_binding.other_files(project, model_id):
            return dict(config, baseReason=MISSING)
        if result is None or inspection_refusal(project.get("task"), result, store.review_threshold(state)):
            return dict(config, baseReason=WEAK)
    return config


class InspectionGate:
    """Reuse only the localization finding within one inspection. Field controls still change on every photo."""

    def __init__(self):
        self.last = self.refusal = None

    def check(self, project, config, stamp):
        basis = json.loads(config["key"])
        if basis[3:4] != ["spatial-v2"]:
            return config
        model, cutoff = basis[:2]
        # The runtime stamp includes the primary evaluation. Older installations can store
        # an alternate evaluation beside it, in the catalogue, or in the evaluation ledger.
        key = self._key(project, model, cutoff, stamp)
        if key is None or key != self.last:
            checked = with_refusal(project, config)
            self.last = key
            self.refusal = checked["baseReason"] if checked is not config else None
        return dict(config, baseReason=self.refusal) if self.refusal else config

    @staticmethod
    def _key(project, model, cutoff, stamp):
        if stamp is None:
            return None
        catalogue = store.catalogue_mark(project)
        if not catalogue:
            return None
        marks = []
        if project["task"] == "detection":
            folder = Path(project["models_dir"]) / model
            for path in (folder / stored_results.DETECTION_FILES[1], store.v2_dir(project) / "evaluation-jobs.sqlite"):
                try:
                    st = path.stat()
                except FileNotFoundError:
                    marks.append(None)
                except OSError:
                    return None
                else:
                    marks.append((st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns))
        return model, cutoff, stamp, catalogue, tuple(marks)


def policy(project, model_id, state, evaluation):
    """The gate of a spatial model. ``evaluation``: the one at the threshold in force, as ``inspection_refusal`` takes it.

    A model that may not inspect by it gets no pass on its own word, whatever the field has shown. The same for one whose
    evaluation measured no defect."""
    meta = {}
    if project.get("models_dir"):
        meta = missed_evidence.or_unknown(project, model_id, lambda: stored_results.described(project, model_id, "model_meta.json"), {})
    from . import classification_gate
    # YOLOX-S counts once its pinned file is approved; the automatic setting uses it then (dense_auto).
    approved = PINNED_WEIGHTS.get(meta.get("recipe"))
    initialized = bool(approved and meta.get("pretrained") and meta.get("initialWeightsSha256") == approved[1])
    task, threshold = project.get("task"), store.review_threshold(state)
    if task == "detection":
        from .verdict import detection_threshold
        threshold = detection_threshold(meta, state.get("review_threshold"))
    recall = _measured_recall(task, evaluation, threshold)
    if model_binding.other_files(project, model_id):
        reason = MISSING
    elif meta.get("recipe") == "rfdetr_nano_obb":
        reason = "rotated_pass_not_offered"
    elif meta and classification_gate.unlearned_defect(state, meta.get("classes"), spatial=True):
        reason = "label_added_after_training"
    elif (not recall or not recall["object"]["total"] or inspection_refusal(task, evaluation, threshold)
            or any(not measured or not measured["object"]["total"]
                   for measured in (_measured_recall(task, part, threshold) for part in list(cohorts(task, evaluation))[1:]))):
        reason = WEAK
    else:
        reason = "miss_bound_exceeded" if initialized else "scratch_initialization"
    # Validation localization screens model quality. Release requires fresh scored bundles.
    facts = dict(threshold=threshold, missRateUpper95=None, independentDefects=0,
                 independentMisses=0, reason=reason, reviewAllNormal=True,
                 dense=True)
    return field_evidence.apply(project, model_id, state, facts)


def shown_split(rows):
    """Test photos chose nothing, so they are what is shown whenever a model has some."""
    return "test" if any(row["split"] == "test" for row in rows) else "val"


def segmentation_counts(rows, split=None):
    split = split or shown_split(rows)
    values = [c for row in rows if row["split"] == split for c in row["perClass"].values()]
    return {"all": {key: sum(c[key] for c in values) for key in ("found", "missed")}}


def validation_recall(task, result, counts, split=None):
    """Report matched targets of the shown photos using the evaluator's already matched counts."""
    def rate(hit, total):
        return dict(hit=hit, total=total, rate=hit / total if total else None)

    if task == "detection":
        if incomplete(result):
            return None
        hit, total = result.get("photosWithMatchedDefect"), result.get("defectivePhotos")
        photos = rate(hit, total) if hit is not None and total is not None else None
    else:
        rows = result.get("photos", [])
        split = split or shown_split(rows)
        defects = [row for row in rows if row["split"] == split and row["defective"]]
        hits = sum(any(c["found"] for c in row["perClass"].values()) for row in defects)
        photos = rate(hits, len(defects))
    found = sum(c["found"] for c in counts.values())
    missed = sum(c["missed"] for c in counts.values())
    return dict(photo=photos, object=rate(found, found + missed))


def measured_counts(project, model_id, threshold, detector=None):
    """The detector's evaluation including both photo and location counts. One that cannot measure the photos of its training
    found nothing: it opens no pass, and everything else goes on. The results page says which photo it is."""
    from .errors import NotKnownYet
    try:
        return stored_results.detector(project, model_id, threshold, detector)
    except stored_results.NotMeasured:
        return {}
    except NotKnownYet as pending:
        if not pending.failed:
            raise
        return {}


def make_for_a_page(project, model_id, root):
    """A page does not say that a model finds too little while its first job evaluates it: ``NotKnownYet``. Without an
    evaluation, and after a job that failed, there are no counts, and those open no pass."""
    from backend.engine.getitune_detection import Detector
    from . import evaluation_jobs, training_options
    from .errors import ApiV2Error, NotKnownYet

    if not evaluation_jobs.in_a_job(project, model_id):
        return
    try:
        if project["task"] == "detection":
            Detector(project, model_id).saved_evaluation()
        else:
            training_options.finish_evidence(project, root, "segmentation")
    except NotKnownYet as pending:
        if not pending.failed:
            raise
    except (ApiV2Error, OSError, ValueError, RuntimeError):
        pass   # the results page of the model says what is wrong with it


def current(project, model_id, state):
    """The permission by the evaluation stored with the model. One that is damaged, or that the engine cannot make again for
    the cut-off in force, shows nothing: automatic pass stays held, and the project, its list and an inspection go on
    without its numbers."""
    try:
        counts = missed_evidence.or_unknown(project, model_id, lambda: stored_counts(project, model_id, state))
    except stored_results.NotMade:
        counts = None
    facts = policy(project, model_id, state, counts or {})
    return dict(facts, reason="model_evidence_unavailable", reviewAllNormal=True) if counts is None else facts


def stored_counts(project, model_id, state):
    root = Path(project["models_dir"]) / model_id
    name = "detection_evaluation.json" if project["task"] == "detection" else "segmentation-results.json"
    if not stored_results.there(root / name):
        if project["task"] == "detection" and model_binding.recorded(store.metadata(project)[0], model_id):
            # A look or a line request never makes this evaluation. Only the results job supplies it.
            return _recorded_evaluation(project, model_id, state) or {}
        make_for_a_page(project, model_id, root)
    if project["task"] == "detection":
        if not stored_results.there(root / name):
            return {}
        return measured_counts(project, model_id, state.get("review_threshold"))
    return dict(photos=stored_results.file(project, model_id, "segmentation-results.json") or [])


def recall_first_sorting(scores):
    """Describe pre-hold review routing at a validation-derived zero-miss cutoff."""
    rows = [(positive, score or 0.) for positive, score, *_ in scores]
    positives = [score for positive, score in rows if positive]
    if not positives:
        return None
    threshold = min(positives)
    good = [score for positive, score in rows if not positive]
    return dict(threshold=threshold, defects=len(positives), good=len(good),
                goodSaved=sum(score < threshold for score in good))
