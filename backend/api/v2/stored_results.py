"""The one checked reading of a stored result (R264).

What the training of a model, its later evaluations and its comparisons left is in the row of its job and in files beside
the model. Each reader takes it from here. The form of every field that a reader takes is described once, below, and it is
checked here whether the parts of a result agree (``result_agreement``). So no reader looks at the form again, and none
catches what a value of another form would raise: such an error is a fault of the code and shows as one.

``unread``   which kinds of result of a model have a damaged part; its numbers are unknown then, never zero.
``row``      the row of the job without the damaged parts, for a page that shows the rest.
``file``     one result file of the model, or ``Unread`` if it is damaged; ``described`` the same of the file about the model.
``require``  raises ``Unread`` if a result of the training is damaged. A page that shows other models too turns that into
             "unknown" (``missed_evidence.or_unknown``); every other route answers 409.

A field that is not there is not recorded, as in the results of earlier versions. One of another form is damaged: it is
left out, or its row if the row cannot be understood without it.
"""
import json
import logging
import stat
import threading
import time
from collections import OrderedDict
from functools import cache, cached_property
from pathlib import Path
from typing import Annotated, Any, Literal, NamedTuple, Optional

from pydantic import ConfigDict, Field, Strict, TypeAdapter
from typing_extensions import Required, TypedDict

from backend.engine import model_files
from . import result_agreement, store
from .errors import ApiV2Error

KINDS = ("training", "reevaluation", "comparison")
SUPPORTED = ("classification", "anomaly", "detection", "segmentation")
DETECTION_FILES = ("detection_evaluation.json", "detection_evaluation_override.json")
UNREAD = "저장된 평가 결과에 읽을 수 없는 부분이 있어 놓친 불량이 몇 장인지 알 수 없습니다."
STRICT = ConfigDict(strict=True, extra="allow", allow_inf_nan=False)


class Damaged(Exception):
    """Nothing of a value can be used."""


class Unread(ApiV2Error):
    """A stored result that a reader needs is damaged."""

    def __init__(self):
        super().__init__(409, "results_unreadable",
                         UNREAD + " 서버 관리자에게 이 모델의 저장된 평가를 확인하도록 요청하십시오.")


class NotMade(ApiV2Error):
    """The engine could not evaluate a detector again."""

    def __init__(self, exc):
        super().__init__(502, "evaluation_not_made",
                         "평가를 완료하지 못했습니다. 이전 평가가 있으면 그대로 유지됩니다. "
                         "다시 평가하십시오. 계속되면 관리자가 서버 로그를 확인하십시오.")
        self.__cause__ = exc


class NotMeasured(ApiV2Error):
    """The photos of its training cannot be measured any more. The answer says which photo it is."""

    def __init__(self, exc):
        super().__init__(409, exc.code, str(exc), details=exc.details)
        self.inputs = getattr(exc, "inputs", ())


# ---------------------------------------------------------------- what a form is

class Value:
    """One value. It is whole, or nothing of it is taken."""

    def __init__(self, form):
        self.form = form

    @cached_property
    def fits(self):
        return TypeAdapter(self.form, config=STRICT).validator.isinstance_python

    def part(self, value):
        raise Damaged

    def take(self, value):
        """``(what can be used of it, whether that is all)``."""
        return (value, True) if self.fits(value) else (self.part(value), False)


class Rows(Value):
    """A list. A damaged member is left out."""

    def __init__(self, member):
        super().__init__(list[member.form])
        self.member = member

    def part(self, value):
        if not isinstance(value, list):
            raise Damaged
        return [kept for _, kept in _members(self.member, enumerate(value))]


class Named(Value):
    """An object with a member for each name. A damaged member is left out."""

    def __init__(self, member):
        super().__init__(dict[str, member.form])
        self.member = member

    def part(self, value):
        if not isinstance(value, dict):
            raise Damaged
        return dict(_members(self.member, value.items()))


class Record(Value):
    """An object with known fields; others are left as they are. Without a field of ``need`` nothing of it can be used. The
    fields of ``more`` may be null, those of ``sure`` are there or not."""

    def __init__(self, need, more, sure=None):
        self.need, self.more, self.sure = need, more, sure or {}
        self.fields = {**need, **self.sure, **more}
        form = TypedDict("Stored", {**{name: Required[field.form] for name, field in need.items()},
                                    **{name: field.form for name, field in self.sure.items()},
                                    **{name: Optional[field.form] for name, field in more.items()}}, total=False)
        form.__pydantic_config__ = STRICT
        super().__init__(form)

    @cached_property
    def fits(self):
        return TypeAdapter(self.form).validator.isinstance_python

    def part(self, value):
        if not isinstance(value, dict) or self.need.keys() - value.keys():
            raise Damaged
        kept = dict(value)
        for name, field in self.fields.items():
            if name in value and (name not in self.more or value[name] is not None):
                try:
                    kept[name], _ = field.take(value[name])
                except Damaged:
                    if name in self.need:
                        raise
                    del kept[name]
                    if name in self.sure and isinstance(field, Rows):
                        kept[name] = []
        return kept


def _members(member, items):
    for name, value in items:
        try:
            yield name, member.take(value)[0]
        except Damaged:
            continue


# ---------------------------------------------------------------- the forms

TEXT, NAME, FLAG = Value(str), Value(Annotated[str, Field(min_length=1)]), Value(bool)
NUMBER, COUNT = Value(float), Value(Annotated[int, Field(ge=0)])
SHARE = Value(Annotated[float, Field(ge=0, le=1)])
OBJECT, ANYTHING = Value(dict[str, Any]), Value(Any)
SPLIT = Value(Literal["train", "val", "test"])


def _each(form, *names):
    return dict.fromkeys(names, form)


def _triple(*forms):
    return Annotated[tuple[forms], Strict(False)]  # A list in the file. Its members stay strict.


def _form(need, more, sure):
    """A record of which this version of the form needs ``need``, whatever the general one says of these fields."""
    sure = {name: field for name, field in sure.items() if name not in need}
    return Record(need, {name: field for name, field in more.items() if name not in {*need, *sure}}, sure)


BOX = Record({}, {}, dict(cls=TEXT))
FOUND = Record(_each(COUNT, "found", "missed"), {**_each(COUNT, "false"), **_each(NUMBER, "intersection", "union", "pixelIoU")})
CONFUSION = Record(dict(labels=Value(list[str])), dict(cells=Value(list[list[COUNT.form]])))
TALLY = Record({}, _each(COUNT, "good", "defects", "flaggedGood", "missedDefects", "processingFailures"))

ROW = {**_each(TEXT, "photoId", "name", "truth", "prediction", "verdict", "verdictAtThreshold", "thumbnailUrl", "previewUrl",
               "originalUrl", "predictionUrl", "heatmapUrl", "heatmapKey", "predictionKey", "summary", "reason", "groupKey", "partId"),
       **_each(COUNT, "width", "height"), **_each(NUMBER, "score", "confidence"), "defective": FLAG, "split": SPLIT,
       **_each(Value(list[str]), "maskClasses", "truthMaskClasses"), **_each(Rows(OBJECT), "candidates", "foundRegions"),
       "photo": Record(dict(id=TEXT), {})}
ROW_SURE = {**_each(Rows(BOX), "missedRegions", "falseRegions", "missed", "false"), "perClass": Named(FOUND),
            "polygons": Rows(Record(dict(score=NUMBER), {}))}


def _row(**need):
    return _form(need, ROW, ROW_SURE)


SCORED = dict(split=SPLIT, score=Value(float | None))
WRONG_BOXES = _row(photoId=TEXT)
MASK = dict(photoId=TEXT, defective=FLAG)
DISTANCE = dict(photoId=TEXT, label=Value(Literal["good", "defect"]))
PATCH = dict(name=TEXT, defective=FLAG, verdict=TEXT, split=SPLIT)

RESULT = {**_each(COUNT, "total", "correct", "missed", "falseRejects", "review", "policyVersion"),
          **_each(NUMBER, "threshold", "passThreshold", "failThreshold"), **_each(TEXT, "family", "evaluatedAt", "reason"), "split": SPLIT,
          **_each(FLAG, "usedForSelection", "stale", "heldOut", "readUpright"), "confusion": CONFUSION,
          "passEvidence": Record({}, dict(**_each(COUNT, "falsePasses", "defectiveValidationPhotos"), allowAutomaticPass=FLAG)),
          "validationRecall": Record({}, dict(photo=Record({}, _each(COUNT, "total", "hit")))),
          "validationPolicy": Record({}, dict(counts=Record({}, _each(COUNT, "total", "rejected"))))}
RESULT_SURE = {"perClass": Named(FOUND), **_each(Rows(_row()), "photos", "mistakes", "predictionRows")}
DETECTOR = _form({}, {**RESULT, **_each(SHARE, "confidenceThreshold", "defaultThreshold"), **_each(NUMBER, "iouThreshold"),
                      **_each(COUNT, "totalPhotos", "defectivePhotos", "photosWithMatchedDefect", "truncatedPhotos", "boxLimit"),
                      "countsComplete": FLAG, "selectionMissed": COUNT},
                 {**RESULT_SURE, "inclusiveCutoff": Value(Literal[True]), "mistakes": Rows(WRONG_BOXES),
                  "validation": Record({}, {**_each(COUNT, "totalPhotos", "defectivePhotos", "photosWithMatchedDefect",
                                                     "truncatedPhotos"), "split": SPLIT, "countsComplete": FLAG},
                                       {"perClass": Named(FOUND)}),
                  **_each(Value(list[_triple(bool, float | None, float | None)]), "validationScores", "testScores")})


def _result_form(more=None, **rows):
    return _form({}, {**RESULT, **(more or {})}, {**RESULT_SURE, **{name: Rows(row) for name, row in rows.items()}})


ANSWER = _row(truth=NAME, prediction=NAME)
RESULTS = dict(
    classification=_result_form(mistakes=ANSWER, predictionRows=ANSWER), detection=DETECTOR,
    segmentation=_result_form(photos=_row(**MASK)),
    anomaly=_result_form(_each(TALLY, "calibrationAtThreshold", "independent", "independentParts"), photos=_row(**DISTANCE)),
    patch=_result_form(photos=_row(**PATCH), mistakes=_row(name=TEXT, truth=NAME)))

# What the training leaves beside the model. Each reader of such a file relies on more than a page that shows its rows.
MASK_FILE = Rows(_row(**MASK, **SCORED, perClass=Named(FOUND)))
DISTANCE_FILE = Rows(_row(**DISTANCE, **SCORED))
DESCRIPTIONS = ("model_meta.json", "patchcore-input.json")
OWN_FILES = {
    "validation_scores.json": Value(list[_triple(NAME.form, NAME.form, float)]),
    "segmentation-results.json": MASK_FILE, "anomaly-results.json": DISTANCE_FILE,
    "patch-results.json": Rows(_row(**{**PATCH, **SCORED})),
    "validation-only.json": dict(segmentation=MASK_FILE, anomaly=DISTANCE_FILE), **dict.fromkeys(DETECTION_FILES, DETECTOR),
    # Its classes and its cut-off: without them nobody can say what the results of the model mean.
    **dict.fromkeys(DESCRIPTIONS, OBJECT)}

# One photo of a later evaluation or of a comparison, and what was counted over them.
CALL = Record(dict(photoId=TEXT), dict(missed=FLAG, defective=FLAG))
COUNTED = _each(COUNT, "total", "missed", "wrong", "failed", "defects", "misclassifiedDefects", "falseRejects", "review", "modelReview", "flaggedGood")
LATER = Record(dict(**_each(TEXT, "id", "modelId", "manifestDigest"), **_each(COUNT, "originalTotal", "evaluated", "excluded")),
               dict(metrics=Record(dict(modelId=TEXT), COUNTED)))
COMPARISON = Record({}, dict(split=TEXT, classificationCriterion=OBJECT, reviewThresholdOverride=NUMBER,
                             models=Rows(Record({}, {**COUNTED, "modelId": TEXT, "photos": Rows(CALL)}))))


@cache
def _shown():
    """The other fields of a result that its page gives on as they are, by the form of the answer."""
    from .response_models import ModelResultsResponse
    known = set.union(*({*form.fields} for form in RESULTS.values()))
    return {name: TypeAdapter(field.annotation).validator.isinstance_python
            for name, field in ModelResultsResponse.model_fields.items() if name not in known}


@cache
def _evaluation_shown():
    from .response_models import ManifestEvaluation
    return TypeAdapter(ManifestEvaluation).validator.isinstance_python


# ---------------------------------------------------------------- the reading

class Stored(NamedTuple):
    """``row``: the row of the job as a page can show it, without the damaged parts. ``found``: every row of a result that can be read, also those
    of a comparison or a later evaluation that is damaged beside them, for the record of missed defects. ``files``: the
    same of the detector's files. ``damaged``: the fields and files that are. ``same``: the row is the stored one."""
    row: dict
    found: dict
    files: dict
    damaged: tuple
    same: bool


def kinds(damaged):
    named = {dict(evaluations="reevaluation", comparisonScores="comparison").get(name, "training") for name in damaged}
    return tuple(kind for kind in KINDS if kind in named)


BOXES = ("missed", "false", "missedRegions", "falseRegions", "foundRegions")


def _titled(rows):
    """The rows of photos, each with a title for the page: a photo without a name takes its number, and the kind of a box
    that has none is empty. The defect counts whatever it is called."""
    def boxes(row):
        return {key: [box if "cls" in box else dict(box, cls="") for box in row[key]] for key in BOXES if row.get(key)
                and not all("cls" in box for box in row[key])}
    return [row if row.get("name") is not None and not (odd := boxes(row)) else
            dict(row, name=row.get("name") or row.get("photoId") or "", **boxes(row)) for row in rows]


def _published_links(project, model_id, value):
    """The published result linked to this same endpoint when it returned a JPEG.
    Only adapt the old local link. A malformed row must still fail the usual validation.
    Never change the frozen answer in the catalogue.
    """
    photos = value.get("explanationPhotos") if isinstance(value, dict) else None
    if not isinstance(photos, list) or not photos or not project.get("id"):
        return value
    base = f"/api/v2/projects/{project['id']}/models/{model_id}/explanations/photos/"
    converted = []
    for row in photos:
        if (not isinstance(row, dict) or "explanationUrl" in row or not isinstance(row.get("photoId"), str)
                or row.get("heatmapUrl") != base + row["photoId"]):
            return value
        item = dict(row)
        item["explanationUrl"] = item.pop("heatmapUrl")
        converted.append(item)
    return dict(value, explanationPhotos=converted)


def _result(project, entry, value):
    """One evaluation of the model itself, ``(what can be used, whether that is all)``."""
    from .missed_evidence import with_photos
    task = project["task"]
    if not isinstance(value, dict) or not value:  # An empty one tells nothing, and nobody ever wrote it.
        return {}, False
    kept, whole = RESULTS["patch" if value.get("family") == "patch" else task].take(value)
    if odd := [name for name, fits in _shown().items() if kept.get(name) is not None and not fits(kept[name])]:
        kept, whole = {name: field for name, field in kept.items() if name not in odd}, False
    if task != "classification" and kept.get("family") != "patch":
        kept = {**kept, **{key: titled for key in ("photos", "mistakes") if kept.get(key)
                           and (titled := _titled(kept[key])) != kept[key]}}
    if whole:
        try:
            result_agreement.check(task, with_photos(project, entry.get("manifestDigest"), kept))
        except (ApiV2Error, OSError, ValueError):  # Its parts differ, or the input of the training cannot be read.
            whole = False
    return kept, whole


def _later(items):
    """The later evaluations: those that can be shown, every readable row of the others too, and whether that is all."""
    if not isinstance(items, list):
        return [], [], False
    shown, found, whole = [], [], True
    for item in items:
        alone = dict(item, metrics=dict(item["metrics"], photos=None)) if LATER.fits(item) and item.get("metrics") else item
        if not LATER.fits(item) or not _evaluation_shown()(alone):
            whole = False
            if isinstance(item, dict) and isinstance(item.get("metrics"), dict):
                found.append(dict(item, metrics=dict(photos=_calls(item["metrics"].get("photos"))[0])))
            continue
        calls, all_of_them = _calls((item.get("metrics") or {}).get("photos"))
        found.append(alone if calls is None else dict(item, metrics=dict(item["metrics"], photos=calls)))
        if all_of_them:  # Photos that can be counted and not shown: the evaluation stands without them.
            shown.append(item if _evaluation_shown()(item) else alone)
        whole = whole and all_of_them
    return shown, found, whole


def _calls(rows):
    if rows is None:
        return None, True
    try:
        return CALLS.take(rows)
    except Damaged:
        return None, False


CALLS = Rows(CALL)


def _held(path):
    return model_files.bundle(path.parent) if path.name in model_files.SETTINGS else None


def _content(path):
    try:
        if (files := _held(path)) is not None:
            return files.json(path.name)
        return json.loads(path.read_bytes().decode("utf-8"))
    except (OSError, ValueError, RecursionError):  # Gone meanwhile, cut, or nested without an end.
        raise Damaged from None


def there(path):
    """Whether the model has this result file. A link to one is one, as it always was: results are moved to another disk."""
    if (files := _held(path)) is not None:
        return path.name in files
    return path.is_file()


def _files(root):
    """The result files of the model that are there."""
    return [path for path in (root / name for name in OWN_FILES) if there(path)]


def _file(project, entry, path):
    """``(what can be used, whether that is all)`` of one file."""
    if path.name in DESCRIPTIONS:
        from . import model_description
        try:
            return model_description.file(path, required=True), True
        except model_description.Unread:
            raise Damaged from None
    form = OWN_FILES[path.name]
    if isinstance(form, dict):
        form = form.get(project["task"], ANYTHING)
    kept, whole = form.take(_content(path))
    if form is DETECTOR:
        return _result(project, entry, kept) if whole and kept else (kept, False)
    if form is MASK_FILE and whole:
        try:
            for row in _titled(kept):
                result_agreement.segmented(row)
        except ValueError:
            whole = False
    return kept, whole


def check(project, model_id, entry):
    """Every stored result of the model, read and checked now."""
    if project.get("task") not in SUPPORTED:
        return Stored(entry, entry, {}, (), True)
    clean, damaged, files = dict(entry), [], {}
    for name in ("frozenResults", "evaluation", "resultSummary"):
        # Nobody ever wrote a frozen result that is null; the others may be.
        if name in entry and (entry[name] is not None or name == "frozenResults"):
            value = entry[name]
            if name == "frozenResults" and project["task"] == "classification":
                value = _published_links(project, model_id, value)
            clean[name], whole = _result(project, entry, value)
            if not whole and not (name == "resultSummary" and entry.get("deletedAt")):
                damaged.append(name)
    found = dict(clean)
    if "evaluations" in entry:
        clean["evaluations"], found["evaluations"], whole = _later(entry["evaluations"])
        damaged += ["evaluations"] * (not whole)
    if "comparisonScores" in entry:
        scores = entry["comparisonScores"]
        try:
            found["comparisonScores"], whole = COMPARISONS.take(scores)
        except Damaged:
            found["comparisonScores"], whole = {}, False
        clean["comparisonScores"] = scores if whole else {
            name: scores[name] for name in found["comparisonScores"] if COMPARISON.fits(scores[name])}
        damaged += ["comparisonScores"] * (not whole)
    for path in _files(Path(project["models_dir"]) / model_id) if project.get("models_dir") else ():
        try:
            content, whole = _file(project, entry, path)
        except Damaged:
            content, whole = None, False
        if not whole:
            damaged.append(path.name)
        if path.name in DETECTION_FILES and content is not None:
            files[path.name] = content
    from . import model_description
    name = model_description.ANOMALY if project["task"] == "anomaly" else model_description.META
    if name not in damaged and model_description.unreadable(project, model_id):
        damaged.append(name)
    return Stored(clean, found, files, tuple(damaged), clean == entry)


COMPARISONS = Named(COMPARISON)


# ---------------------------------------------------------------- the answer is kept

# Damage that changes no mark of a file is seen after so many seconds at the latest (R344).
_kept, _guard, KEEP, SECONDS = OrderedDict(), threading.Lock(), 512, 60


def _mark(path):
    """The identity of a file. A link has two: its own, and that of the file it leads to now."""
    if (files := _held(path)) is not None:
        return path.name, files.digests[path.name]
    own = path.lstat()
    return path.name, *((info.st_dev, info.st_ino, info.st_mtime_ns, info.st_ctime_ns, info.st_size)
                        for info in ((own, path.stat()) if stat.S_ISLNK(own.st_mode) else (own,)))


def _marks(project, model_id, *, compare_held=False):
    """The identity of what the results are read from: the catalogue, whose counter moves with each commit, and the files."""
    marks = [store.catalogue_mark(project)]
    if project.get("models_dir"):
        from . import model_description
        try:
            marks.append(model_description.graph_marks(project, Path(project["models_dir"]) / model_id))
        except OSError:
            return None
    for path in _files(Path(project["models_dir"]) / model_id) if project.get("models_dir") else ():
        try:
            if compare_held and path.name in model_files.SETTINGS:
                if not stat.S_ISREG(path.lstat().st_mode):
                    return None
                marks.append((path.name, model_files.file_digest(path)))
            else:
                marks.append(_mark(path))
        except OSError:
            return None
    return tuple(marks) if marks[0] else None


def _key(project, model_id):
    root = project.get("models_dir")
    held = bool(root and model_files.bundle(Path(root) / model_id) is not None)
    return str(project["project_dir"]), str(root), model_id, held


def _known(project, model_id):
    """The kept answer ``(damaged, same)``, if it is not old and everything it was read from is the same still."""
    if not project.get("project_dir"):
        return None
    key = _key(project, model_id)
    with _guard:
        kept = _kept.get(key)
        held = None if key[-1] else _kept.get((*key[:-1], True))
    if kept and time.monotonic() - kept[2] < SECONDS and kept[0] == _marks(project, model_id):
        return kept[1]
    # Inference used held bytes. The last check before a line pass asks about the folder of today.
    # Only reuse that reading when the catalogue, the file list and the contents still match.
    # Never lend a reading of the mutable folder to a held model.
    if held and time.monotonic() - held[2] < SECONDS and held[0] == _marks(project, model_id, compare_held=True):
        return held[1]
    return None


def _asked(project, model_id, entry):
    """``(damaged, same)`` of ``check``. The answer is kept for the next one who asks. An ``entry`` that is not the one in the
    catalogue is read each time."""
    if project.get("task") not in SUPPORTED:
        return (), True
    if entry is None:
        if (told := _known(project, model_id)) is not None:
            return told
        entry = store.job_entry(project, model_id)
    if getattr(entry, "damaged", None) is not None:
        return entry.damaged, True  # ``row`` has asked, and has made it.
    marks = _marks(project, model_id) if getattr(entry, "mark", None) else None
    if marks and marks[0] == entry.mark and (told := _known(project, model_id)) is not None:
        return told
    began = time.monotonic()
    stored = check(project, model_id, entry)
    told = stored.damaged, stored.same
    if marks:
        with _guard:
            _kept[_key(project, model_id)] = ((entry.mark, *marks[1:]), told, began)
            _kept.move_to_end(_key(project, model_id))
            while len(_kept) > KEEP:
                _kept.popitem(last=False)
    return told


def damaged(project, model_id, entry=None):
    """Which stored results of the model are damaged, by their names."""
    return _asked(project, model_id, entry)[0]


def unread(project, model_id, entry=None):
    """The kinds of result of this model that have a damaged part, in the order of ``KINDS``."""
    return kinds(damaged(project, model_id, entry))


def row(project, model_id, entry=None):
    """The row of the job as every reader may take it: without the damaged parts of its results. It knows what was damaged,
    so whoever is given it does not ask again."""
    if entry is None:
        entry = store.job_entry(project, model_id)
    if getattr(entry, "damaged", None) is not None:
        return entry
    told, same = _asked(project, model_id, entry)
    clean = store.JobRow(entry if same else check(project, model_id, entry).row)
    clean.mark, clean.damaged = getattr(entry, "mark", None), told
    return clean


def require(project, model_id, name):
    """Raise ``Unread`` if this result file of the model is damaged. One that is not there is not."""
    if name in DESCRIPTIONS:
        described(project, model_id, name)
        return
    known, path = _known(project, model_id), Path(project["models_dir"]) / model_id / name
    told = known and known[0]
    if told is None and there(path):
        try:
            told = () if _file(project, {}, path)[1] else (name,)
        except Damaged:
            told = (name,)
    if name in (told or ()):
        raise Unread()


def file(project, model_id, name):
    """The content of one result file, None if the model has none. The caller may change what it gets."""
    if name in DESCRIPTIONS:
        return described(project, model_id, name) or None
    require(project, model_id, name)
    path = Path(project["models_dir"]) / model_id / name
    if not there(path):
        return None
    try:
        content = _content(path)
    except Damaged:
        raise Unread() from None
    return _titled(content) if name in ("segmentation-results.json", "anomaly-results.json") else content


def described(project, model_id, name):
    """What the training wrote about the model itself, ``{}`` if it has no such file."""
    from . import model_description
    return model_description.file(Path(project["models_dir"]) / model_id / name)


def kept_detector(project, body, threshold):
    """A detector evaluation kept beside the catalogue has the same form as one kept in its folder."""
    try:
        saved, whole = _result(project, {}, json.loads(body))
    except (ValueError, RecursionError, Damaged):
        raise Unread() from None
    if not whole or not saved.get("inclusiveCutoff") or saved.get("confidenceThreshold") != threshold:
        raise Unread()
    return saved


def detector(project, model_id, override, model=None):
    """The evaluation of a detector at this cut-off, by ``model`` if it is loaded already. The engine makes it if the stored
    one is for another. A damaged one is not replaced."""
    from backend.engine.getitune_detection import Detector
    from backend.engine.training_files import MissingPicture
    try:
        model = model or Detector(project, model_id)
        for name in DETECTION_FILES:
            try:
                require(project, model_id, name)
            except Unread:
                if model.evaluation_file(override).name == name:
                    raise
        return model.saved_evaluation(override)
    except MissingPicture as exc:
        raise NotMeasured(exc) from None
    except (OSError, ValueError, RuntimeError) as exc:
        logging.getLogger(__name__).exception("Evaluation failed for model %s", model_id)
        raise NotMade(exc) from exc


def latest(entry):
    """The last later evaluation of a row as it is in the catalogue, None without one."""
    items = entry.get("evaluations")
    if items is None and "evaluations" not in entry or items == []:
        return None
    if not isinstance(items, list) or not _later(items[-1:])[2]:
        raise Unread()
    return items[-1]


def summary(entry):
    """What was kept of a deleted model."""
    kept = entry.get("resultSummary")
    return kept if isinstance(kept, dict) else {}


def comparison(entry, key):
    """A kept comparison that a page can show. Any other is scored again."""
    from .response_models import ComparisonResponse
    kept = (entry.get("comparisonScores") or {}).get(key)
    return kept if kept and kept.get("models") and TypeAdapter(ComparisonResponse).validator.isinstance_python(kept) else None


def detection_results(project, model_id, state, evaluation, suspend=None):
    from backend.api.v2.verdict import detection_validation_policy
    from .localization_gate import (incomplete, limited_photos, policy as localization_policy, recall_first_sorting,
                                    shown_scores, validation_part)
    split = evaluation.get("split") or "val"
    rows = shown_scores(evaluation)
    if suspend is None:
        suspend = localization_policy(project, model_id, state, evaluation)["reviewAllNormal"]
    policy = detection_validation_policy(rows, state.get("review_threshold"), suspend=suspend,
                                         default=evaluation["defaultThreshold"], split=split)
    evidence = policy["passEvidence"]
    selection = {}
    if split == "test":
        # A defect missed among the validation photos keeps the pass closed even when no test photo was missed.
        chosen = validation_part(evaluation)
        passed = detection_validation_policy(chosen["validationScores"], state.get("review_threshold"),
                                             default=evaluation["defaultThreshold"])["passEvidence"]["falsePasses"]
        selection = dict(selectionMissed=None if incomplete(chosen) else
                         max(passed, chosen["defectivePhotos"] - chosen["photosWithMatchedDefect"]))
    scores = [score for defective, score, _ in rows if defective and score is not None]
    warnings = []
    limited = limited_photos(evaluation)
    complete = not incomplete(evaluation)
    if not complete:
        evidence.update(falsePasses=None, zeroMissUpper95AtFixedThreshold=None, allowAutomaticPass=False)
        warnings.append({"code": "box_limit", "message":
                         f'{"시험" if split == "test" else "검증"} 사진 {limited}장에서 박스 수가 한도를 넘어 놓친 불량과 과검출을 측정하지 못했습니다.'})
    if not evidence["allowAutomaticPass"]:
        warnings.append({"code": "unverified_empty_detection", "message":
                         "검증에서 빈 검출 결과의 양품 통과를 확인하지 못해 재검으로 보냅니다."})
    return {**{k: v for k, v in evaluation.items() if k not in (
                "validationScores", "testScores", "validation", "inclusiveCutoff", "defaultThreshold", "measuredWith")}, **selection,
            "countsComplete": complete, "truncatedPhotos": limited, "qualityWarnings": warnings,
            "validationPolicy": policy, "recallFirstSorting": (recall_first_sorting(evaluation.get("validationScores", []))
                                                               if complete and not incomplete(validation_part(evaluation)) else None),
            "passEvidence": evidence, "modelId":model_id,
            "defectivePhotosWithPrediction": sum(score >= evaluation["confidenceThreshold"] for score in scores)}


def publish_detector(project, model_id, meta, evaluation):
    """Refresh only the figures, at measurement time and at the current threshold."""
    from . import evaluation_jobs, model_binding
    from .verdict import detection_threshold

    with store.project_lock(project):
        entry = store.job_entry(project, model_id)
        frozen = entry.get("frozenResults")
        if not frozen or not isinstance(frozen, dict) or not entry.get("manifestDigest"):
            return
        state = store.metadata(project)[0]
        threshold = detection_threshold(meta, state.get("review_threshold"))
        if (threshold != evaluation["confidenceThreshold"]
                or model_binding.other_files(project, model_id, entry)
                and evaluation_jobs.kept(project, model_id, threshold) != evaluation):
            return
        latest = detection_results(project, model_id, state, evaluation)
        with store.edit_job(project, model_id) as current:
            if current.get("frozenResults") == frozen and current.get("manifestDigest") == entry["manifestDigest"]:
                current["frozenResults"] = dict(frozen, **latest)
