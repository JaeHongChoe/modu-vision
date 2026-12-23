"""Independent second labels, per-class agreement, rejection reasons and labeller workload.

A sampled second check of a labelled photo is done blind: the second person labels the photo
without seeing the first label, and the server compares the two per defect class
(box IoU for detection, pixel IoU for segmentation, class match for whole-photo labels).
A rejection returns the photo to the unconfirmed state so a disputed label never trains a model.
A defect that only the second person marked is never dropped in silence: an agreement either adds it to the label or
records that the second person took it back (``agree_label_check``).
"""
import base64
import io
import json
import time
import uuid
from datetime import datetime, timezone
from typing import ClassVar, Literal

import numpy as np
from fastapi import APIRouter, Query, Request
from PIL import Image, ImageDraw
from pydantic import BaseModel, ConfigDict, Field

from backend.assistant.catalogue import policy
from backend.assistant.route_policy import EXCLUSIONS
from . import access, review_claims, routes, store
from .errors import ApiV2Error

router = APIRouter(prefix="/projects/{project_id}")
access.ROUTES.update({
    "label_check": "review", "submit_label_check": "review", "agree_label_check": "review",
    "label_quality": "manage", "label_quality_settings": "manage", "label_checks_waiting": "manage",
})
EXCLUSIONS["agree_label_check"] = "내가 찾은 불량을 이름표에 더할지는 맡은 사람이 사진을 보며 화면에서 직접 고릅니다."

SUPPORTED = ("classification", "anomaly", "detection", "segmentation")
DEFAULT_THRESHOLD = 0.5
# Pairs below this IoU are not the same defect: both boxes count as unmatched.
MATCH_MIN = 0.1
# Two areas of one class are the same defect when they share at least this part of the smaller one.
SHARED_MIN = 0.1
# Two marks of one small defect: up to this longest side a difference of the outline by a pixel or two decides the score.
SMALL_MARK = 32
KEEP = 5000
Reason = Literal["missed_defect", "extra_label", "wrong_class", "inaccurate_region",
                 "definition_mismatch", "unclear_photo", "other"]


class AgreementBox(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    cls: str = Field(min_length=1, max_length=200)
    x: float = Field(ge=0)
    y: float = Field(ge=0)
    w: float = Field(gt=0)
    h: float = Field(gt=0)


class AgreementRegion(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    cls: str = Field(min_length=1, max_length=200)
    points: list[tuple[float, float]] = Field(min_length=3, max_length=4000)


class SecondLabelInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    item: str = Field(max_length=256)
    label: str | None = Field(default=None, max_length=200)
    boxes: list[AgreementBox] = Field(default_factory=list, max_length=2000)
    regions: list[AgreementRegion] = Field(default_factory=list, max_length=500)


ExtraMarks = Literal["add", "wrong"]


class LabelAgreementInput(BaseModel):
    """An agreement that says what becomes of the defects only the second person marked. ``review_queue`` records it
    like every other agreement, so it has the fields that are read there."""
    model_config = ConfigDict(extra="forbid")
    item: str = Field(max_length=256)
    # add: my marks go into the label, drawn by me. wrong: they were no defects, and the record of the check says so.
    extraMarks: ExtraMarks
    note: str = Field(default="", max_length=1000)
    visibleMs: int | None = Field(default=None, ge=0, le=86_400_000)
    expectedClaim: review_claims.ClaimGuard = None
    action: Literal["agree"] = "agree"
    verdict: ClassVar[None] = None


class LabelAgreed(BaseModel):
    item: str


class LabelClassAgreement(BaseModel):
    cls: str
    unit: Literal["photo", "box", "pixel"]
    first: int
    second: int
    matched: int
    score: float
    missedByFirst: int
    missedBySecond: int


class LabelAgreementView(BaseModel):
    item: str
    photoId: str
    firstReviewer: str | None
    secondReviewer: str
    at: str
    task: str
    threshold: float
    overall: float
    below: bool
    missedByFirst: int
    classes: list[LabelClassAgreement]
    firstLabel: str | None = None
    secondLabel: str | None = None
    firstBoxes: list[AgreementBox] = []
    secondBoxes: list[AgreementBox] = []
    secondRegions: list[AgreementRegion] = []
    # Positions in secondBoxes or secondRegions of the defects the label lacks. An agreement has to settle them.
    secondOnly: list[int] = []
    firstMaskUrl: str | None = None
    bookVersion: int = 0


class LabelCheckPhoto(BaseModel):
    id: str
    name: str | None
    width: int | None
    height: int | None
    previewUrl: str
    originalUrl: str | None = None


class LabelCheckView(BaseModel):
    item: str
    task: str
    supported: bool
    photo: LabelCheckPhoto
    classes: list[str]
    threshold: float
    result: LabelAgreementView | None = None


class LabelClassStat(BaseModel):
    cls: str
    comparisons: int
    meanScore: float
    below: int
    missedByFirst: int
    missedBySecond: int


class LabellerStat(BaseModel):
    person: str
    # Photos this person confirmed on the screen. A label that came with a file is not among them (``imported``).
    confirmed: int
    # Labels this person brought in from files, confirmed by the import and not looked at here since.
    imported: int = 0
    confirmedRecent: int
    labels: int
    secondChecks: int
    rejectedByThem: int
    checkedByOthers: int
    rejectedReceived: int
    meanAgreement: float | None
    lastAt: str | None


class LabelComparison(BaseModel):
    item: str
    threshold: float | None = None
    photoId: str
    photoName: str | None
    firstReviewer: str | None
    secondReviewer: str
    overall: float
    below: bool
    missedByFirst: int
    decision: Literal["agree", "disagree"] | None
    reasons: list[Reason] = []
    note: str = ""
    # How many defects only the second person marked, and what the agreement did with them.
    secondOnly: int = 0
    extraMarks: ExtraMarks | None = None
    # False once the photo left the project: its name no longer opens anything.
    photoAvailable: bool = True
    at: str


class LabelQualityView(BaseModel):
    task: str
    threshold: float
    days: int
    comparisons: int
    decided: int
    rejected: int
    classes: list[LabelClassStat]
    people: list[LabellerStat]
    reasons: dict[str, int]
    recent: list[LabelComparison]


class LabelChecksWaiting(BaseModel):
    labels: int
    # Those among them that came with files and were never confirmed on the screen.
    imported: int


class LabelQualitySettings(BaseModel):
    agreementThreshold: float = Field(ge=0.3, le=0.95)


def threshold(state):
    return float(state.get("labelAgreementThreshold", DEFAULT_THRESHOLD))


def actor(request):
    return getattr(request.state, "team_actor", {}).get("username", "process-token")


# ---------------------------------------------------------------- agreement


def box_iou(a, b):
    ix = max(0.0, min(a["x"] + a["w"], b["x"] + b["w"]) - max(a["x"], b["x"]))
    iy = max(0.0, min(a["y"] + a["h"], b["y"] + b["h"]) - max(a["y"], b["y"]))
    inter = ix * iy
    union = a["w"] * a["h"] + b["w"] * b["h"] - inter
    return inter / union if union > 0 else 0.0


def matched_pairs(first, second):
    """Greedy one-to-one matching by highest IoU: ``(iou, index in first, index in second)``."""
    pairs = sorted(((box_iou(a, b), i, j) for i, a in enumerate(first) for j, b in enumerate(second)),
                   key=lambda t: (-t[0], t[1], t[2]))
    used_a, used_b, matched = set(), set(), []
    for iou, i, j in pairs:
        if iou < MATCH_MIN:
            break
        if i in used_a or j in used_b:
            continue
        used_a.add(i)
        used_b.add(j)
        matched.append((iou, i, j))
    return matched


def match_boxes(first, second):
    return [iou for iou, _, _ in matched_pairs(first, second)]


def unmatched_boxes(first, second):
    """Positions in ``second`` of the boxes that no box of the same class in ``first`` matches."""
    alone = []
    for cls in {b["cls"] for b in second}:
        mine = [j for j, b in enumerate(second) if b["cls"] == cls]
        found = {j for _, _, j in matched_pairs([b for b in first if b["cls"] == cls], [second[j] for j in mine])}
        alone += [j for at, j in enumerate(mine) if at not in found]
    return sorted(alone)


def box_agreement(first, second):
    rows = []
    for cls in sorted({b["cls"] for b in first} | {b["cls"] for b in second}):
        a = [b for b in first if b["cls"] == cls]
        b = [x for x in second if x["cls"] == cls]
        matched = match_boxes(a, b)
        total = len(a) + len(b) - len(matched)
        rows.append(dict(cls=cls, unit="box", first=len(a), second=len(b), matched=len(matched),
                         score=sum(matched) / total if total else 1.0,
                         missedByFirst=len(b) - len(matched), missedBySecond=len(a) - len(matched)))
    return rows


def label_agreement(first, second):
    if first == second:
        return [] if first is None else [dict(cls=first, unit="photo", first=1, second=1, matched=1, score=1.0,
                                              missedByFirst=0, missedBySecond=0)]
    rows = []
    for cls in sorted(c for c in {first, second} if c is not None):
        rows.append(dict(cls=cls, unit="photo", first=int(first == cls), second=int(second == cls), matched=0,
                         score=0.0, missedByFirst=int(second == cls), missedBySecond=int(first == cls)))
    return rows


def first_mask(photo):
    if not photo.get("maskPng"):
        return np.zeros((photo["height"], photo["width"]), dtype=np.uint8), []
    with Image.open(io.BytesIO(base64.b64decode(photo["maskPng"]))) as image:
        return np.asarray(image.convert("L")), list(photo.get("maskClasses", []))


def region_mask(width, height, regions, cls):
    # Same rasterisation as the mask editor's polygon strokes, so identical outlines agree exactly.
    image = Image.new("L", (width, height))
    draw = ImageDraw.Draw(image)
    for region in regions:
        if region["cls"] == cls:
            draw.polygon([(min(width - 1, int(x)), min(height - 1, int(y))) for x, y in region["points"]], 1)
    return np.asarray(image) > 0


def drawn(width, height, region):
    """The pixels of one region: ``(left, top, mask)`` cut to its surroundings."""
    xs = [min(width - 1, int(x)) for x, _ in region["points"]]
    ys = [min(height - 1, int(y)) for _, y in region["points"]]
    left, top = min(xs), min(ys)
    image = Image.new("L", (max(xs) - left + 1, max(ys) - top + 1))
    ImageDraw.Draw(image).polygon([(x - left, y - top) for x, y in zip(xs, ys)], 1)
    return left, top, np.asarray(image) > 0


def separate_marks(pixels, regions):
    """Compare a mask of one class with drawn regions, one defect at a time.

    Two people rarely draw the same outline, but a small second defect beside a large one must not disappear in the
    overlap of the large one. Returns the number of areas of the mask that no region shows, and the positions of the
    regions that show nothing of the mask."""
    import cv2
    height, width = pixels.shape
    total, areas, stats, _ = cv2.connectedComponentsWithStats(pixels.astype(np.uint8), connectivity=8)
    seen, alone = set(), []
    for index, region in enumerate(regions):
        left, top, mine = drawn(width, height, region)
        there = areas[top:top + mine.shape[0], left:left + mine.shape[1]][mine]
        shared = np.bincount(there, minlength=total)
        found = [area for area in np.flatnonzero(shared) if area
                 and shared[area] >= SHARED_MIN * min(there.size, stats[area, cv2.CC_STAT_AREA])]
        seen.update(found)
        if not found:
            alone.append(index)
    return total - 1 - len(seen), alone


def outline_only(a, b):
    """The pixels in which two masks differ only because two people outlined the same small defect.

    Below about 30 pixels a hand cannot repeat an outline, and one pixel more on each side halves the overlap. An area
    of ``a`` and an area of ``b`` that meet each other and nothing else count as the same mark when neither reaches
    further than ``rim`` pixels outside the other: 2 for compact marks at least 4 pixels thick, 1 for long ones and
    marks at least 2 thick (two scratches can lie 2 pixels from each other), 0 for a line of one pixel. What two people
    marked beside each other stays two marks: each would reach out by the distance of the two defects. Only specks one
    pixel wide with one free pixel between them, marked loosely, cannot be told from one dot. Larger areas are
    compared pixel by pixel as before."""
    import cv2

    def holds(mark, side):
        return cv2.erode(mark, np.ones((side, side), np.uint8)).any()

    total, areas, stats, _ = cv2.connectedComponentsWithStats((a | b).astype(np.uint8), connectivity=8)
    same = 0
    for area in range(1, total):
        left, top, width, height = stats[area, :4]
        if max(width, height) > SMALL_MARK + 4:
            continue
        here = (slice(top, top + height), slice(left, left + width))
        inside = areas[here] == area
        pair = [np.pad(mask[here] & inside, 4).astype(np.uint8) for mask in (a, b)]
        shared = int((pair[0] & pair[1]).sum())
        if any(cv2.connectedComponents(mark, connectivity=8)[0] != 2 or max(cv2.boundingRect(mark)[2:]) > SMALL_MARK
               for mark in pair) or shared < SHARED_MIN * min(int(mark.sum()) for mark in pair):
            continue
        # A compact mark holds a square of 4/7 of its length.
        rim = min(2 if holds(mark, max(4, -(-4 * max(cv2.boundingRect(mark)[2:]) // 7))) else int(holds(mark, 2))
                  for mark in pair)
        wide = [cv2.dilate(mark, np.ones((2 * rim + 1, 2 * rim + 1), np.uint8)) for mark in pair]
        if not ((pair[0] > wide[1]).any() or (pair[1] > wide[0]).any()):
            same += int((pair[0] ^ pair[1]).sum())
    return same


def compare_mask(photo, regions):
    """The rows per class, and the positions of the regions the label lacks."""
    pixels, palette = first_mask(photo)
    height, width = pixels.shape
    rows, only = [], []
    for cls in sorted(set(palette) | {r["cls"] for r in regions}):
        a = pixels == palette.index(cls) + 1 if cls in palette else np.zeros((height, width), dtype=bool)
        b = region_mask(width, height, regions, cls)
        first, second = int(a.sum()), int(b.sum())
        if not (first or second):
            continue
        inter = int(np.logical_and(a, b).sum())
        union = first + second - inter
        mine = [index for index, region in enumerate(regions) if region["cls"] == cls]
        missing, alone = separate_marks(a, [regions[index] for index in mine])
        only += [mine[index] for index in alone]
        rows.append(dict(cls=cls, unit="pixel", first=first, second=second, matched=inter,
                         score=(inter + outline_only(a, b)) / union if union else 1.0,
                         # Counted per area: one that the other person left empty is a missed defect.
                         missedByFirst=len(alone), missedBySecond=missing))
    return rows, sorted(only)


def areas_without(before, after):
    """How many separate areas of one mask have no counterpart in the other. The classes are not compared."""
    import cv2
    total, areas, stats, _ = cv2.connectedComponentsWithStats(before.astype(np.uint8), connectivity=8)
    others, places, sizes, _ = cv2.connectedComponentsWithStats(after.astype(np.uint8), connectivity=8)
    both = (areas > 0) & (places > 0)
    pairs, shared = np.unique(areas[both].astype(np.int64) * others + places[both], return_counts=True)
    kept = {int(pair // others) for pair, count in zip(pairs, shared) if count >= SHARED_MIN * min(
        stats[pair // others, cv2.CC_STAT_AREA], sizes[pair % others, cv2.CC_STAT_AREA])}
    return total - 1 - len(kept)


def deleted_marks(task, before, after):
    """How many defects marked in one record are not marked any more in another record of the same photo."""
    if task == "detection":
        first = before.get("boxes") or []
        return len(first) - len(match_boxes(first, after.get("boxes") or []))
    if task != "segmentation" or not before.get("maskPng"):
        return 0
    old = first_mask(before)[0] > 0
    new = first_mask(after)[0] > 0 if after.get("maskPng") else np.zeros_like(old)
    return areas_without(old, new) if old.shape == new.shape else areas_without(old, np.zeros_like(old))


def mask_agreement(photo, regions):
    return compare_mask(photo, regions)[0]


def first_label(project, photo):
    task = project["task"]
    if task in ("classification", "anomaly"):
        return dict(firstLabel=photo.get("label"))
    if task == "detection":
        return dict(firstBoxes=[dict(cls=b["cls"], x=b["x"], y=b["y"], w=b["w"], h=b["h"]) for b in photo.get("boxes", [])])
    return {}


def first_mask_url(project, pid):
    return f"/api/v2/projects/{project['id']}/photos/{pid}/mask" if project["task"] == "segmentation" else None


def summarize(rows, limit):
    overall = min((r["score"] for r in rows), default=1.0)
    missed = sum(r["missedByFirst"] for r in rows)
    return dict(overall=overall, missedByFirst=missed,
                below=overall < limit or missed > 0 or any(r["missedBySecond"] for r in rows))


def pending_agreement(record):
    """Recover precise scores for an undecided legacy submission from its original evidence."""
    if not record or record.get("exactScores") or not record.get("classes"):
        return record
    if record.get("task") == "detection" and "firstBoxes" in record and "secondBoxes" in record:
        rows = box_agreement(record["firstBoxes"], record["secondBoxes"])
    elif record.get("task") == "segmentation":
        rows = []
        for row in record["classes"]:
            union = row["first"] + row["second"] - row["matched"]
            rows.append(dict(row, score=row["matched"] / union if union else 1.0))
    else:
        return record
    return dict(record, classes=rows, exactScores=True, **summarize(rows, record["threshold"]))


def settled_marks(photo, record):
    """The undecided comparison with the defects only the second person marked.

    A comparison stored before they were kept is made again from the same evidence: the photo still has the revision
    the comparison was made for, because its item names it."""
    record = pending_agreement(record)
    if not record or "secondOnly" in record:
        return record
    if record.get("task") == "detection":
        return dict(record, secondOnly=unmatched_boxes(record.get("firstBoxes", []), record.get("secondBoxes", [])))
    if record.get("task") == "segmentation":
        rows, only = compare_mask(photo, record.get("secondRegions", []))
        return dict(record, classes=rows, secondOnly=only, **summarize(rows, record["threshold"]))
    return dict(record, secondOnly=[])


def compare(project, state, photo, body):
    task = project["task"]
    width, height = photo.get("width"), photo.get("height")
    classes = class_names(project, state)
    if task in ("classification", "anomaly"):
        if body.label is None or body.label not in classes:
            raise ApiV2Error(422, "invalid_label", "이름표를 선택하십시오.")
        first = photo.get("label")
        return label_agreement(first, body.label), dict(secondLabel=body.label, secondOnly=[])
    if task == "detection":
        boxes = []
        for box in body.boxes:
            if box.cls not in classes:
                raise ApiV2Error(422, "invalid_box", "박스의 결함 종류를 확인하십시오.")
            if width and height and (box.x + box.w > width + 0.5 or box.y + box.h > height + 0.5):
                raise ApiV2Error(422, "invalid_box", "사진 밖의 박스입니다.")
            boxes.append(box.model_dump())
        first = first_label(project, photo)["firstBoxes"]
        return box_agreement(first, boxes), dict(secondBoxes=boxes, secondOnly=unmatched_boxes(first, boxes))
    regions = []
    for region in body.regions:
        if region.cls not in classes:
            raise ApiV2Error(422, "invalid_mask_class", "영역의 결함 종류를 확인하십시오.")
        if any(not (0 <= x <= width and 0 <= y <= height) for x, y in region.points):
            raise ApiV2Error(422, "invalid_mask", "사진 밖의 좌표입니다.")
        regions.append(dict(cls=region.cls, points=[list(p) for p in region.points]))
    rows, only = compare_mask(photo, regions)
    return rows, dict(secondRegions=regions, secondOnly=only)


def class_names(project, state):
    if project["task"] == "anomaly":
        return ["good", "defect"]
    if project["task"] == "classification":
        return store.all_labels(state)
    return list(state.get("labels", []))


# ---------------------------------------------------------------- second item lookup


def trim_agreement_history(state):
    """Bound the submission history without erasing a current, undecided blind answer."""
    records = state.get("labelAgreements", {})
    if len(records) <= KEEP:
        return
    results = state.get("reviewResults", {})
    for item in list(records)[:-KEEP]:
        pid = records[item]["photoId"]
        photo = state["photos"].get(pid)
        # Eligibility and claims can change. Only a decision, a new photo revision or
        # removal of the photo makes it safe to expire this independent answer.
        if item not in results and photo is not None and item == f"second/photo/{pid}/{photo.get('revision', 0)}":
            continue
        del records[item]


def second_item(project, state, request, item):
    from .review_queue import entries
    if not item.startswith("second/photo/"):
        raise ApiV2Error(404, "not_found", "검토 항목을 찾을 수 없습니다.")
    row = next((r for r in entries(project, state, request) if r["id"] == item), None)
    if not row:
        raise ApiV2Error(404, "not_found", "검토 항목을 찾을 수 없습니다.")
    claim = review_claims.active_claim(state, item)
    if claim.get("owner") != actor(request):
        raise ApiV2Error(409, "claim_required", "항목을 맡은 뒤 독립 라벨을 진행하십시오.")
    return row


def view(project, state, row, request):
    assigned = access.role(state, getattr(request.state, "team_actor", None))
    pid = row["photoId"]
    source = f"/api/v2/projects/{project['id']}/photos/{pid}"
    photo = state["photos"][pid]
    record = settled_marks(photo, state.get("labelAgreements", {}).get(row["id"]))
    return dict(
        item=row["id"], task=project["task"], supported=project["task"] in SUPPORTED,
        photo=dict(id=pid, name=photo.get("file"), width=photo.get("width"), height=photo.get("height"),
                   previewUrl=source + "/preview",
                   originalUrl=source + "/original" if "export" in access.allowed_actions(assigned) else None),
        classes=class_names(project, state), threshold=threshold(state),
        result=dict(record, firstMaskUrl=first_mask_url(project, pid)) if record else None,
    )


@router.get("/review/label-check", response_model=LabelCheckView, response_model_exclude_none=True,
            summary="독립 라벨 비교 조회", openapi_extra=policy("read"))
def label_check(project_id: str, request: Request, item: str = Query(max_length=256)) -> dict:
    project = routes._project(request)
    state = store.read_state(project)
    return view(project, state, second_item(project, state, request, item), request)


@router.post("/review/label-check", response_model=LabelCheckView, response_model_exclude_none=True,
             summary="독립 라벨 제출", openapi_extra=policy("write", SecondLabelInput))
def submit_label_check(project_id: str, request: Request, body: SecondLabelInput) -> dict:
    project = routes._project(request)
    if project["task"] not in SUPPORTED:
        raise ApiV2Error(422, "unsupported_task", "이 과제는 독립 라벨 비교를 지원하지 않습니다.")
    with store.transaction(project) as state:
        row = second_item(project, state, request, body.item)
        records = state.setdefault("labelAgreements", {})
        if body.item in records:
            raise ApiV2Error(409, "already_submitted", "이 항목의 독립 라벨은 이미 제출했습니다.")
        photo = state["photos"][row["photoId"]]
        rows, second = compare(project, state, photo, body)
        limit = threshold(state)
        from . import defect_book
        records[body.item] = dict(
            item=body.item, photoId=row["photoId"], photoName=photo.get("file"), revision=photo.get("revision", 0),
            firstReviewer=row.get("firstReviewer"), secondReviewer=actor(request),
            # When the first person confirmed the label: their work still counts if it is returned.
            firstAt=photo.get("reviewedAt") if photo.get("reviewedBy") == row.get("firstReviewer") else None,
            at=datetime.now(timezone.utc).isoformat(), task=project["task"], threshold=limit,
            classes=rows, exactScores=True, **summarize(rows, limit), **first_label(project, photo), **second,
            bookVersion=defect_book.version(state),
        )
        trim_agreement_history(state)
        return view(project, state, row, request)


# ---------------------------------------------------------------- decisions


@router.post("/review/label-check/agree", response_model=LabelAgreed, summary="내가 찾은 불량을 정하고 동의",
             openapi_extra=policy("write", LabelAgreementInput))
def agree_label_check(project_id: str, request: Request, body: LabelAgreementInput) -> dict:
    """Agree with a label that lacks defects I marked: they are added to it, or recorded as my mistake.
    The label, the agreement and the answer are stored in one commit."""
    from .review_queue import _act
    if not body.item.startswith("second/photo/"):
        raise ApiV2Error(404, "not_found", "검토 항목을 찾을 수 없습니다.")
    return {"item": _act(project_id, request, body)["item"]}


def check_decision(project, state, row, body):
    """Refuse a label decision that skipped the independent label, gave no reason, or left defects unanswered that only
    the second person marked. With the answer ``add`` they are in the label when this returns."""
    if project["task"] not in SUPPORTED:
        return
    photo = state["photos"][row["photoId"]]
    record = settled_marks(photo, state.get("labelAgreements", {}).get(row["id"]))
    if not record:
        raise ApiV2Error(409, "independent_label_required", "독립 라벨을 먼저 제출하십시오.")
    note = body.note.strip()
    if body.action == "disagree":
        if not body.reasons:
            raise ApiV2Error(422, "reject_reason_required", "반려 사유를 하나 이상 선택하십시오.")
        if "other" in body.reasons and not note:
            raise ApiV2Error(422, "reject_note_required", "기타 사유의 내용을 의견에 적으십시오.")
    elif record["below"] and not note:
        raise ApiV2Error(422, "agreement_note_required",
                         "일치 점수가 기준보다 낮거나 한쪽에만 있는 결함이 있습니다. 동의하는 이유를 의견에 적으십시오.")
    if body.action == "agree":
        answer = getattr(body, "extraMarks", None)
        if project["task"] in ("classification", "anomaly") and photo.get("label") is None:
            raise ApiV2Error(409, "label_missing", "이름표가 없는 사진에는 동의할 수 없습니다. 목록을 새로 고치십시오.")
        if record["secondOnly"] and answer is None:
            raise ApiV2Error(422, "second_marks_unanswered",
                             "내가 표시한 불량이 이름표에 없습니다. 이름표에 더할지, 내 표시가 틀렸는지 고르십시오.",
                             details={"secondOnly": record["secondOnly"]})
        if answer and not record["secondOnly"]:
            raise ApiV2Error(409, "no_second_marks", "이름표에 없는 내 표시가 없습니다. 화면을 다시 열어 동의하십시오.")
        if answer == "add":
            add_marks(project, state, photo, record)
        if answer:
            record = dict(record, extraMarks=answer)
    # Persist any legacy precision recovery with this decision, leaving earlier decisions intact.
    state["labelAgreements"][row["id"]] = record


def add_marks(project, state, photo, record):
    """Put the defects only the second person marked into the label. Nothing of the first person's label is changed or
    removed. The label then has a new revision, last saved by the second person, so somebody else checks it again."""
    from . import label_requests, legacy_inputs
    pid, who = record["photoId"], record["secondReviewer"]
    legacy_inputs.require_readable(photo)
    if any(r["proposal"]["kind"] == "revise" for _, r in label_requests.pending(state, pid, photo)):
        raise ApiV2Error(409, "label_request_open",
                         "이 사진의 표시를 고치는 확인 요청이 끝나지 않았습니다. 요청이 끝난 뒤 다시 동의하십시오.")
    names = class_names(project, state)
    if project["task"] == "detection":
        added = [record["secondBoxes"][index] for index in record["secondOnly"]]
    else:
        added = [record["secondRegions"][index] for index in record["secondOnly"]]
    if any(mark["cls"] not in names for mark in added):
        raise ApiV2Error(409, "label_missing", "내 표시의 불량 종류가 삭제되거나 이름이 바뀌었습니다. 반려하고 다시 표시하십시오.")
    if project["task"] == "detection":
        width, height = photo["width"], photo["height"]
        at = datetime.now(timezone.utc).isoformat()
        for box in added:
            photo["boxes"].append(dict(
                box, id=uuid.uuid4().hex, w=min(box["w"], width - box["x"]), h=min(box["h"], height - box["y"]),
                createdBy=who, createdAt=at))
    else:
        paint_marks(photo, added)
    photo.update(revision=photo.get("revision", 0) + 1, reviewed=True, reviewedAt=time.time(), reviewedBy=who)


def paint_marks(photo, regions):
    """Paint regions on the background of the mask only: an area of the first person keeps every pixel."""
    pixels, palette = first_mask(photo)
    pixels, palette = pixels.copy(), list(palette)
    height, width = pixels.shape
    for region in regions:
        left, top, mine = drawn(width, height, region)
        if region["cls"] not in palette:
            if len(palette) >= 254:
                raise ApiV2Error(422, "invalid_mask_class", "마스크의 결함 종류를 확인하십시오.")
            palette.append(region["cls"])
        value = palette.index(region["cls"]) + 1
        there = pixels[top:top + mine.shape[0], left:left + mine.shape[1]]
        free = mine & (there == 0)
        if 2 * int((free | mine & (there == value)).sum()) < int(mine.sum()):
            raise ApiV2Error(409, "marks_overlap", "내 영역의 자리에 다른 종류의 영역이 있어 더할 수 없습니다. "
                             "종류가 다르면 반려하고, 내 표시가 틀렸으면 그렇게 답하십시오.")
        there[free] = value
    out = io.BytesIO()
    Image.fromarray(pixels).save(out, "PNG")
    counts = np.bincount(pixels.ravel(), minlength=len(palette) + 1)
    photo.update(maskPng=base64.b64encode(out.getvalue()).decode("ascii"), maskClasses=palette,
                 defectPixels={cls: int(counts[i + 1]) for i, cls in enumerate(palette) if counts[i + 1]})


def reject(project, state, row, body, who):
    """Return a disputed label to the unconfirmed state. Nothing here can make a photo pass."""
    pid = row["photoId"]
    photo = state["photos"].get(pid)
    if photo is None:
        return
    previous = photo.get("label")
    if project["task"] in ("classification", "anomaly"):
        if previous is not None:
            store.move_photo(project, state, pid, None)
            if project["task"] == "classification":
                store.assign_splits(state)
        # A photo that came with a confirmed label says so itself. Left at True it would count as confirmed without a
        # label, and nobody would be asked to label it. A label given to a photo without a source does not write the
        # field, so there it is removed and the missing label speaks.
        if "labelSource" in photo:
            photo["reviewed"] = False
        else:
            photo.pop("reviewed", None)
    else:
        photo["reviewed"] = False
    photo["revision"] = photo.get("revision", 0) + 1
    entry = dict(item=row["id"], photoId=pid, revision=photo["revision"], reasons=list(body.reasons),
                 note=body.note, by=who, at=datetime.now(timezone.utc).isoformat(),
                 firstReviewer=row.get("firstReviewer"), previousLabel=previous)
    active = state.setdefault("labelRejections", {})
    for key in [k for k, v in active.items() if state["photos"].get(k, {}).get("revision") != v["revision"]]:
        del active[key]
    active[pid] = entry


def active_rejection(state, pid, photo):
    entry = state.get("labelRejections", {}).get(pid)
    if entry and entry.get("revision") == photo.get("revision", 0):
        return {k: entry[k] for k in ("reasons", "note", "by", "at", "firstReviewer", "previousLabel")}
    return None


# ---------------------------------------------------------------- statistics


def _iso(seconds):
    return datetime.fromtimestamp(seconds, timezone.utc).isoformat() if seconds else None


def imported_label(photo):
    """A label that came with a file and that nobody has confirmed on the screen since. An import stores who brought it
    (``reviewedBy``, the first person of a second check) and no time; a confirmation always stores its time."""
    return bool(photo.get("labelSource")) and not photo.get("reviewedAt")


def training_importers(photos):
    """Who brought in labels that a training used and that nobody confirmed on the screen. The model keeps them apart
    from its reviewers, so its report never names an importer as one."""
    names = {photo["reviewedBy"] for photo in photos
             if photo.get("split") and photo.get("reviewedBy") and imported_label(photo)}
    return {"importedBy": sorted(names)} if names else {}


@router.get("/label-quality/waiting", summary="두 사람 확인을 켤 때 기다릴 이름표 수", openapi_extra=policy("read"))
def label_checks_waiting(project_id: str, request: Request) -> LabelChecksWaiting:
    """How many labels wait for a second person while the two-person check is on, asked whether it is on or not."""
    from . import photo_pages
    labels = imported = 0
    with photo_pages.connection(routes._project(request)) as db:
        state, _ = photo_pages.metadata(db)
        answers = state.get("reviewResults", {})
        for pid, body in db.execute("select id,body from photos"):
            photo = json.loads(body)
            if photo.get("inputIssue") or not photo.get("reviewedBy") or review_claims.needs_label(photo):
                continue
            key = review_claims.second_key("photo", pid, photo.get("revision", 0), review_claims.ON)
            if review_claims.answered(answers.get("second/" + key), "photo"):
                continue
            labels += 1
            imported += imported_label(photo)
    return LabelChecksWaiting(labels=labels, imported=imported)


@router.get("/label-quality", response_model=LabelQualityView, summary="라벨 품질 통계",
            openapi_extra=policy("read"))
def label_quality(project_id: str, request: Request, days: int = Query(7, ge=1, le=365)) -> dict:
    project = routes._project(request)
    state = store.read_state(project)
    limit = threshold(state)
    # A relabel or photo removal may have retired an older pending answer since the last submission.
    trim_agreement_history(state)
    records = list(state.get("labelAgreements", {}).values())
    results = state.get("reviewResults", {})
    since = time.time() - days * 86400
    people = {}

    def person(name):
        return people.setdefault(name, dict(person=name, confirmed=0, imported=0, confirmedRecent=0, labels=0, secondChecks=0,
                                             rejectedByThem=0, checkedByOthers=0, rejectedReceived=0,
                                             scores=[], last=0.0))

    task = project["task"]
    for photo in state["photos"].values():
        who = photo.get("reviewedBy")
        confirmed = photo.get("reviewed") if "reviewed" in photo else bool(photo.get("label"))
        if not who or not confirmed or photo.get("pendingLabel"):
            continue
        p = person(who)
        if imported_label(photo):
            p["imported"] += 1
            continue
        p["confirmed"] += 1
        at = photo.get("reviewedAt") or 0
        p["confirmedRecent"] += at >= since
        p["last"] = max(p["last"], at)
        p["labels"] += len(photo.get("boxes", [])) if task == "detection" else (
            len(photo.get("defectPixels", {})) if task == "segmentation" else 1)
    classes = {}
    reasons = {}
    recent = []
    decided = rejected = 0
    for record in records:
        result = results.get(record["item"], {})
        decision = result.get("action") if result.get("action") in ("agree", "disagree") else None
        if decision is None:
            record = pending_agreement(record)
        s = person(record["secondReviewer"])
        s["secondChecks"] += 1
        s["last"] = max(s["last"], datetime.fromisoformat(record["at"]).timestamp())
        if record.get("firstReviewer"):
            f = person(record["firstReviewer"])
            f["checkedByOthers"] += 1
            # A returned label leaves the photo unconfirmed, so the photo loop above no longer counts it.
            first_at = record.get("firstAt")
            if first_at is None:  # records written before firstAt was kept
                photo = state["photos"].get(record["photoId"], {})
                first_at = photo.get("reviewedAt") if photo.get("reviewedBy") == record["firstReviewer"] else None
            if isinstance(first_at, (int, float)):
                f["last"] = max(f["last"], first_at)
            f["scores"].append(record["overall"])
            f["rejectedReceived"] += decision == "disagree"
        s["rejectedByThem"] += decision == "disagree"
        decided += decision is not None
        rejected += decision == "disagree"
        for code in result.get("reasons", []) if decision == "disagree" else []:
            reasons[code] = reasons.get(code, 0) + 1
        for row in record["classes"]:
            c = classes.setdefault(row["cls"], dict(cls=row["cls"], comparisons=0, total=0.0, below=0,
                                                    missedByFirst=0, missedBySecond=0))
            c["comparisons"] += 1
            c["total"] += row["score"]
            c["below"] += row["score"] < limit or row["missedByFirst"] > 0 or row["missedBySecond"] > 0
            c["missedByFirst"] += row["missedByFirst"]
            c["missedBySecond"] += row["missedBySecond"]
        recent.append(dict(item=record["item"], photoId=record["photoId"], photoName=record.get("photoName"),
                           firstReviewer=record.get("firstReviewer"), secondReviewer=record["secondReviewer"],
                           threshold=record.get("threshold"), overall=record["overall"], below=record["below"],
                           missedByFirst=record["missedByFirst"],
                           decision=decision, reasons=result.get("reasons", []) if decision == "disagree" else [],
                           note=result.get("note", ""), at=record["at"],
                           secondOnly=len(record.get("secondOnly", [])), extraMarks=result.get("extraMarks"),
                           photoAvailable=record["photoId"] in state["photos"]))
    recent.sort(key=lambda r: r["at"], reverse=True)
    return dict(
        task=task, threshold=limit, days=days, comparisons=len(records), decided=decided, rejected=rejected,
        classes=[dict(cls=c["cls"], comparisons=c["comparisons"], meanScore=c["total"] / c["comparisons"],
                      below=c["below"], missedByFirst=c["missedByFirst"], missedBySecond=c["missedBySecond"])
                 for c in sorted(classes.values(), key=lambda c: (c["total"] / c["comparisons"], c["cls"]))],
        people=[dict({k: v for k, v in p.items() if k not in ("scores", "last")},
                     meanAgreement=sum(p["scores"]) / len(p["scores"]) if p["scores"] else None,
                     lastAt=_iso(p["last"]))
                for p in sorted(people.values(), key=lambda p: (-p["confirmed"], p["person"]))],
        reasons=reasons, recent=recent[:100],
    )


@router.put("/label-quality/settings", summary="라벨 일치 기준 변경",
            openapi_extra=policy("write", LabelQualitySettings))
def label_quality_settings(project_id: str, request: Request, body: LabelQualitySettings) -> LabelQualitySettings:
    with store.transaction(routes._project(request)) as state:
        access.audit(state, request, "label_agreement_threshold", previous=threshold(state),
                     current=body.agreementThreshold)
        state["labelAgreementThreshold"] = body.agreementThreshold
    return body


from . import expert_questions  # noqa: E402  (its routes stand beside these, under the same project)

router.include_router(expert_questions.router)
