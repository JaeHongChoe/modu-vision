"""Label drafts for the labelling editors: similar regions, boxes turned into outlines, drafts from confirmed photos.

A draft is never a label. Drafts live apart from the photo's labels (``label-drafts.sqlite`` in the project's v2
folder) until a person accepts them; accepting adds boxes or mask pixels and leaves the photo unconfirmed, so the
person still confirms the whole photo in the editor. Rejecting deletes the draft.

Engines (no weights are bundled or downloaded):
- similar regions: normalised cross-correlation (OpenCV), for shapes that repeat — parts, pads, marks;
- outlines from boxes: SAM 2.1 Hiera Tiny (Apache-2.0) when an administrator installed the smart-label engine,
  otherwise GrabCut (OpenCV);
- drafts from confirmed photos: the same matching, switched on only when it was right often enough on the photos
  the person already confirmed (each confirmed photo checked against the others).

The self-check result and every draft job are kept in the same file, so a reload, a second device or a server
restart still shows them. A job that was running when the server stopped is reported as failed (interrupted).
"""

from __future__ import annotations

import base64
import io
import json
import os
import sqlite3
import threading
import time
import uuid
from contextlib import closing, contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

import cv2
import numpy as np
from fastapi import APIRouter, Query, Request
from PIL import Image, ImageDraw
from .one_press import Receipt
from pydantic import BaseModel, ConfigDict, Field, model_validator

from backend.assistant.catalogue import policy
from backend.assistant.route_policy import EXCLUSIONS
from backend.engine import similar_regions as engine
from . import detection, photo_pages, read_form, routes, segmentation, smartlabel, store
from .access import ROUTES
from .errors import ApiV2Error, not_found

router = APIRouter(prefix="/projects/{project_id}")
_NAMES = dict(
    label_draft_engines="read", list_label_drafts="read", photo_label_drafts="read",
    find_similar_drafts="label", convert_box_drafts="label", example_drafts_status="read",
    start_example_drafts="label", label_draft_job="read", cancel_label_draft_job="label",
    decide_label_drafts="label",
)
ROUTES.update(_NAMES)
EXCLUSIONS.update({name: "작업자가 라벨링 화면에서 초안을 보고 직접 채택하거나 제외합니다." for name in _NAMES})

MAX_TARGETS = 50
MAX_DRAFTS_PER_PHOTO = 60
MIN_CONFIRMED = 3
CHECK_PHOTOS = 12
EXAMPLES_PER_CLASS = 8
# Drafts from confirmed photos are switched on only when, on those photos, at least half the drafts were right
# and at least three in ten labelled regions were found.
MIN_PRECISION = 0.5
MIN_RECALL = 0.3
Sensitivity = Literal["high", "normal", "low"]
Source = Literal["similar", "examples", "convert"]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class LabelDraft(BaseModel):
    id: str
    cls: str
    x: int
    y: int
    w: int
    h: int
    polygons: list[list[tuple[float, float]]] | None = None
    score: float
    source: Source
    createdAt: str


class DraftPhoto(Receipt):
    photoId: str
    file: str
    width: int
    height: int
    revision: int
    reviewed: bool
    drafts: list[LabelDraft]


class DraftList(BaseModel):
    photos: list[DraftPhoto]
    photoCount: int
    draftCount: int
    # The project's latest draft job while it runs or for RECENT_JOB_SECONDS after it ended, so a reloaded or second
    # browser picks up its progress (``DraftJob`` is declared below; the annotation is resolved at class creation).
    job: "DraftJob | None" = None


class DraftEngine(BaseModel):
    engine: Literal["template", "sam", "grabcut"]
    name: str
    licence: str
    device: Literal["cpu", "cuda"] | None = None  # where the separately installed engine computes


class DraftEngines(BaseModel):
    similar: DraftEngine
    outline: DraftEngine


class SimilarRequest(Strict):
    photoId: str = Field(min_length=1, max_length=128)
    box: tuple[float, float, float, float] | None = None
    boxId: str | None = Field(default=None, max_length=128)
    point: tuple[float, float] | None = None
    label: str | None = Field(default=None, max_length=200)
    photoIds: list[str] = Field(min_length=1, max_length=MAX_TARGETS)
    sensitivity: Sensitivity = "normal"
    turns: bool = False

    @model_validator(mode="after")
    def one_region(self):
        if sum(v is not None for v in (self.box, self.boxId, self.point)) != 1:
            raise ValueError("박스, 박스 ID, 점 중 하나로 예시 영역을 지정하십시오.")
        if len(set(self.photoIds)) != len(self.photoIds):
            raise ValueError("사진이 중복됩니다.")
        return self


class ConvertRequest(Strict):
    photoId: str = Field(min_length=1, max_length=128)
    label: str = Field(min_length=1, max_length=200)
    boxes: list[tuple[float, float, float, float]] = Field(min_length=1, max_length=20)


class ExampleCheck(BaseModel):
    sensitivity: Sensitivity
    drafts: int
    correct: int
    labels: int
    found: int


class ExampleStatus(BaseModel):
    state: Literal["too_few", "unchecked", "on", "off"]
    confirmedPhotos: int
    minimumPhotos: int
    checkedPhotos: int = 0
    unreadablePhotos: int = 0
    sensitivity: Sensitivity | None = None
    checks: list[ExampleCheck] = Field(default_factory=list)
    minimumPrecision: float = MIN_PRECISION
    minimumRecall: float = MIN_RECALL


class ExamplesRequest(Strict):
    photoIds: list[str] = Field(min_length=1, max_length=MAX_TARGETS)


class DraftJob(Receipt):
    id: str
    kind: Literal["similar", "examples"]
    state: Literal["running", "done", "stopped", "failed"]
    stage: Literal["checking", "drafting", "finished"]
    completed: int
    total: int
    made: int
    error: str | None = None
    examples: ExampleStatus | None = None


class DraftRun(Receipt):
    job: DraftJob | None
    photos: list[DraftPhoto]


DraftList.model_rebuild()


class DecisionItem(Strict):
    photoId: str = Field(min_length=1, max_length=128)
    revision: int = Field(ge=0)
    accept: list[str] = Field(default_factory=list, max_length=MAX_DRAFTS_PER_PHOTO * 2)
    reject: list[str] = Field(default_factory=list, max_length=MAX_DRAFTS_PER_PHOTO * 2)


class DraftDecision(Strict):
    items: list[DecisionItem] = Field(min_length=1, max_length=200)


class DecidedPhoto(BaseModel):
    photoId: str
    revision: int
    accepted: int
    rejected: int


class DecisionConflict(BaseModel):
    photoId: str
    code: Literal["revision_conflict", "photo_missing", "draft_missing", "label_request_open"]
    message: str


class DraftDecisionResult(BaseModel):
    photos: list[DecidedPhoto]
    conflicts: list[DecisionConflict]


# ------------------------------------------------------------------ storage


def project_for(request):
    project = routes._project(request)
    if project["task"] not in ("detection", "segmentation"):
        raise ApiV2Error(422, "invalid_task", "위치 또는 영역 프로젝트를 선택하십시오.")
    return project


@contextmanager
def drafts_db(project):
    path = store.v2_dir(project) / "label-drafts.sqlite"
    with closing(read_form.connect(path)) as db, db:
        db.execute(
            "create table if not exists drafts(id text primary key, photo text not null, digest text not null,"
            " created real not null, body text not null)"
        )
        db.execute("create index if not exists drafts_photo on drafts(photo, created)")
        db.execute(
            "create table if not exists jobs(id text primary key, started real not null, updated real not null,"
            " boot text not null, body text not null)"
        )
        db.execute("create table if not exists checks(name text primary key, fingerprint text not null, body text not null)")
        yield db


def now_iso():
    return datetime.now(timezone.utc).isoformat()


def read_photo(project, photo_id):
    if not isinstance(photo_id, str) or not store.PHOTO_ID.match(photo_id):
        raise not_found("사진")
    with store.project_lock(project), photo_pages.connection(project) as db:
        return smartlabel.one_photo(db, photo_id)


def labels_of(project):
    with store.project_lock(project), photo_pages.connection(project) as db:
        state, _ = photo_pages.metadata(db)
    return list(state.get("labels", []))


def label_boxes(photo):
    """Existing labelled regions as pixel boxes with their class (detection boxes or mask components)."""
    if not photo.get("maskPng"):
        return [((b["x"], b["y"], b["w"], b["h"]), b["cls"]) for b in photo.get("boxes", [])]
    regions = []
    mask = decode_mask(photo)
    for index, cls in enumerate(photo.get("maskClasses", []), 1):
        count, _, stats, _ = cv2.connectedComponentsWithStats((mask == index).astype(np.uint8), 8)
        regions.extend(((int(s[0]), int(s[1]), int(s[2]), int(s[3])), cls) for s in stats[1:count])
    return regions


def decode_mask(photo):
    with Image.open(io.BytesIO(base64.b64decode(photo["maskPng"]))) as image:
        return np.asarray(image.convert("L"))


def valid_drafts(photo, rows, labels):
    """Drafts that still fit the photo: same file, a class that exists, not already labelled."""
    taken = label_boxes(photo)
    keep, stale = [], []
    for draft_id, digest, body in rows:
        draft = json.loads(body)
        draft.pop("requestDigest", None)
        draft.pop("inputDigest", None)
        box = (draft["x"], draft["y"], draft["w"], draft["h"])
        if (
            digest != photo["sha256"]
            or draft["cls"] not in labels
            or draft["x"] + draft["w"] > photo["width"]
            or draft["y"] + draft["h"] > photo["height"]
            or any(cls == draft["cls"] and engine._iou(box, b) >= 0.5 for b, cls in taken)
        ):
            stale.append(draft_id)
        else:
            keep.append(draft)
    return keep, stale


def photo_view(photo, drafts):
    return dict(
        photoId=photo["id"],
        file=photo.get("file", ""),
        width=photo["width"],
        height=photo["height"],
        revision=photo["revision"],
        reviewed=bool(photo.get("reviewed")),
        drafts=drafts,
    )


def drafts_for(project, photo_id, labels=None):
    photo = dict(read_photo(project, photo_id), id=photo_id)
    labels = labels if labels is not None else labels_of(project)
    with drafts_db(project) as db:
        rows = db.execute(
            "select id, digest, body from drafts where photo=? order by created, rowid", (photo_id,)
        ).fetchall()
        keep, stale = valid_drafts(photo, rows, labels)
        db.executemany("delete from drafts where id=?", [(i,) for i in stale])
    return photo_view(photo, keep)


def save_drafts(project, photo, drafts, *, fields=None):
    """Add drafts for one photo, keeping at most MAX_DRAFTS_PER_PHOTO (the newest)."""
    if not drafts:
        return 0
    stamp = time.time()
    with drafts_db(project) as db:
        if fields:
            for draft in drafts:
                draft.update(fields)
        db.executemany(
            "insert into drafts(id, photo, digest, created, body) values(?,?,?,?,?)",
            [(d["id"], photo["id"], photo["sha256"], stamp + i * 1e-6, json.dumps(d)) for i, d in enumerate(drafts)],
        )
        extra = db.execute(
            "select id from drafts where photo=? order by created desc, rowid desc limit -1 offset ?",
            (photo["id"], MAX_DRAFTS_PER_PHOTO),
        ).fetchall()
        db.executemany("delete from drafts where id=?", extra)
    return len(drafts)


def existing_draft_boxes(project, photo_id):
    with drafts_db(project) as db:
        rows = db.execute("select body from drafts where photo=?", (photo_id,)).fetchall()
    return [(d["x"], d["y"], d["w"], d["h"]) for d in (json.loads(r[0]) for r in rows)]


def new_draft(cls, box, score, source, polygons=None):
    x, y, w, h = (int(round(v)) for v in box)
    return dict(
        id=uuid.uuid4().hex, cls=cls, x=x, y=y, w=max(1, w), h=max(1, h), polygons=polygons,
        score=round(float(score), 4), source=source, createdAt=now_iso(),
    )


# ------------------------------------------------------------------ engines


def sam_installed():
    models = os.environ.get("MODU_SMARTLABEL_MODELS")
    return bool(
        os.environ.get("MODU_SMARTLABEL_PYTHON")
        and models
        and all((Path(models) / f"sam2.1_hiera_tiny.{p}.onnx").is_file() for p in ("encoder", "decoder"))
    )


def engines():
    outline = (
        dict(engine="sam", name="SAM 2.1 Hiera Tiny", licence="Apache-2.0 (Meta) · 관리자 설치",
             device="cuda" if os.environ.get("MODU_SMARTLABEL_DEVICE") == "cuda" else "cpu")
        if sam_installed()
        else dict(engine="grabcut", name="GrabCut (OpenCV)", licence="Apache-2.0 (OpenCV) · 모델 파일 없음")
    )
    return dict(
        similar=dict(engine="template", name="정규화 상호 상관 (OpenCV)", licence="Apache-2.0 (OpenCV) · 모델 파일 없음"),
        outline=outline,
    )


def outlines(project, photo, boxes, rgb=None):
    """Polygons and tight boxes for boxes on one photo: SAM when installed, else GrabCut."""
    results = []
    if sam_installed():
        try:
            data = smartlabel.payload(project, photo)
            width, height = photo["width"], photo["height"]
            for x, y, w, h in boxes:
                tile = max(width, height) > 1024 and w <= 1000 and h <= 1000
                prompt = smartlabel.Prompt(box=(x, y, min(width, x + w), min(height, y + h)), tile=tile)
                try:
                    out = smartlabel.infer({**data, **smartlabel.prompt_data(prompt, dict(photo, smartProposal={}))})
                    results.append((out["polygons"], tuple(out["tightBox"])))
                except ApiV2Error as exc:
                    if exc.code != "no_proposal":
                        raise
                    results.append((rect_polygon((x, y, w, h)), (x, y, w, h)))
            return results
        except ApiV2Error as exc:
            if exc.code != "smartlabel_unavailable":
                raise
            results = []
    if rgb is None:
        rgb = engine.load_rgb(store.photo_path(project, photo))
    for box in boxes:
        x, y, w, h = (int(round(v)) for v in box)
        mask = engine.grabcut_outline(rgb, (x, y, w, h))
        polygons = engine.outline(mask, (x, y))
        ys, xs = np.nonzero(mask)
        tight = (x + int(xs.min()), y + int(ys.min()), int(xs.max() - xs.min() + 1), int(ys.max() - ys.min() + 1))
        results.append((polygons, tight))
    return results


def rect_polygon(box):
    x, y, w, h = box
    return [[(x, y), (x + w, y), (x + w, y + h), (x, y + h)]]


def clamp_box(box, photo):
    x, y, w, h = box
    x, y = max(0, int(round(x))), max(0, int(round(y)))
    w = min(photo["width"] - x, int(round(w)))
    h = min(photo["height"] - y, int(round(h)))
    if w < 3 or h < 3:
        raise ApiV2Error(422, "invalid_region", "예시 영역이 너무 작습니다. 3픽셀 이상으로 지정하십시오.")
    return x, y, w, h


def region_example(project, photo, body, labels):
    """The example region of the request: its class, pixel box and (for areas) its mask."""
    grey = engine.load_grey(store.photo_path(project, photo))
    mask = None
    if body.boxId is not None:
        match = next((b for b in photo.get("boxes", []) if b["id"] == body.boxId), None)
        if match is None:
            raise not_found("박스")
        cls, box = match["cls"], clamp_box((match["x"], match["y"], match["w"], match["h"]), photo)
    elif body.point is not None:
        if not photo.get("maskPng"):
            raise ApiV2Error(422, "invalid_region", "칠한 영역을 누르십시오.")
        full = decode_mask(photo)
        x, y = int(body.point[0]), int(body.point[1])
        if not (0 <= x < photo["width"] and 0 <= y < photo["height"]) or full[y, x] == 0:
            raise ApiV2Error(422, "invalid_region", "칠한 영역을 누르십시오.")
        index = int(full[y, x])
        _, components = cv2.connectedComponents((full == index).astype(np.uint8), connectivity=8)
        mask = components == components[y, x]
        ys, xs = np.nonzero(mask)
        cls = photo["maskClasses"][index - 1]
        box = clamp_box((xs.min(), ys.min(), xs.max() - xs.min() + 1, ys.max() - ys.min() + 1), photo)
    else:
        if body.label is None:
            raise ApiV2Error(422, "invalid_label", "결함 이름을 선택하십시오.")
        cls, box = body.label, clamp_box(body.box, photo)
    if cls not in labels:
        raise ApiV2Error(422, "invalid_label", "결함 이름을 선택하십시오.")
    try:
        example = engine.example_from(grey, box, mask)
    except engine.FlatTemplate as exc:
        raise ApiV2Error(422, "flat_region", "무늬가 거의 없는 영역이라 비슷한 곳을 찾을 수 없습니다. 테두리나 무늬가 보이게 지정하십시오.") from exc
    return cls, box, example, grey


def drafts_on(project, photo, cls, examples, matches, source, rgb_cache):
    """Drafts for matches on one photo: boxes for detection, outlines for segmentation."""
    if project["task"] == "detection":
        return [new_draft(cls, (m.x, m.y, m.w, m.h), m.score, source) for m in matches]
    drafts, unshaped = [], []
    for m in matches:
        placed = engine.placed_mask(examples[m.example], m)
        if placed is not None and placed.any():
            drafts.append(new_draft(cls, (m.x, m.y, m.w, m.h), m.score, source, engine.outline(placed, (m.x, m.y))))
        else:
            unshaped.append(m)
    if unshaped:
        shaped = outlines(project, photo, [(m.x, m.y, m.w, m.h) for m in unshaped], rgb_cache)
        for m, (polygons, tight) in zip(unshaped, shaped):
            drafts.append(new_draft(cls, tight, m.score, source, polygons))
    return drafts


# ------------------------------------------------------------------ jobs

_jobs_lock = threading.Lock()
_jobs: dict[str, dict] = {}
# This process. A stored job that says "running" under another boot was cut off by a restart.
BOOT = uuid.uuid4().hex
# How long a finished job is still offered to a newly opened editor (DraftList.job).
RECENT_JOB_SECONDS = 15 * 60
KEPT_JOBS = 20
INTERRUPTED = "서버가 다시 시작되어 초안 작업이 멈췄습니다. 다시 시작하십시오."
JOB_FIELDS = ("id", "kind", "state", "stage", "completed", "total", "made", "error", "examples")


def job_view(entry):
    return {k: entry[k] for k in JOB_FIELDS}


def store_job(project, entry):
    """Write the job's state (start, each photo, end). Old jobs beyond KEPT_JOBS are dropped."""
    view = job_view(entry)
    if "requestDigest" in entry:
        view.update(requestDigest=entry["requestDigest"], inputDigest=entry["inputDigest"])
    body = json.dumps(view, ensure_ascii=False)
    with drafts_db(project) as db:
        db.execute(
            "insert into jobs(id, started, updated, boot, body) values(?,?,?,?,?)"
            " on conflict(id) do update set updated=excluded.updated, body=excluded.body",
            (entry["id"], entry.get("started", time.time()), time.time(), BOOT, body),
        )
        db.execute(
            "delete from jobs where id not in (select id from jobs order by started desc limit ?)", (KEPT_JOBS,)
        )


def stored_job(project, row):
    """A stored job as the API shows it; a job left running by an earlier process becomes failed (interrupted)."""
    jid, updated, boot, body = row
    view = json.loads(body)
    if view["state"] == "running" and boot != BOOT:
        view.update(state="failed", stage="finished", error=INTERRUPTED)
        with drafts_db(project) as db:
            db.execute("update jobs set body=? where id=?", (json.dumps(view, ensure_ascii=False), jid))
    return job_view(view), updated


def latest_job(project):
    """The project's latest job while it runs, or for RECENT_JOB_SECONDS after it ended (for a reloaded editor)."""
    with _jobs_lock:
        live = [e for e in _jobs.values() if e["project"] == project["id"] and e["state"] == "running"]
        if live:
            return job_view(live[-1])
    with drafts_db(project) as db:
        row = db.execute("select id, updated, boot, body from jobs order by started desc limit 1").fetchone()
    if row is None:
        return None
    view, updated = stored_job(project, row)
    if view["state"] != "running" and time.time() - updated > RECENT_JOB_SECONDS:
        return None
    return view


class _Progress(dict):
    """A job entry that writes itself to the project's draft file when its counters change (at most every 0.5 s)."""

    def __init__(self, owner, **values):
        super().__init__(**values)
        self._project = owner
        self._written = 0.0

    def __setitem__(self, key, value):
        super().__setitem__(key, value)
        if key in JOB_FIELDS:
            self._persist(key in ("state", "stage", "examples"))

    def update(self, *args, **kwargs):  # noqa: D401 - dict.update with persistence
        super().update(*args, **kwargs)
        self._persist(True)

    def _persist(self, force):
        now = time.monotonic()
        if not force and now - self._written < 0.5:
            return
        self._written = now
        try:
            store_job(self._project, self)
        except sqlite3.Error as exc:  # progress shown from memory still works
            import logging

            logging.getLogger(__name__).warning("label draft job not stored: %s", exc)


def start_job(project, kind, total, target, *, request=None, body=None):
    from . import one_press
    fields = one_press.stamp(request, kind, body.model_dump(mode="json")) if request else {}
    with _jobs_lock:
        if fields:
            with drafts_db(project) as db:
                found = one_press.existing(db, "jobs", fields)
            if found:
                return dict(job_entry(project, found[0]), idempotentReplay=True)
        if any(j["project"] == project["id"] and j["state"] == "running" for j in _jobs.values()):
            raise ApiV2Error(409, "job_active", "초안을 만드는 중입니다. 끝난 뒤 다시 시도하십시오.")
        while len(_jobs) >= 64:
            del _jobs[next(iter(_jobs))]
        from backend.member_allowances import thread_slot

        with thread_slot() as wrap:
            entry = _Progress(
                project, id=uuid.uuid4().hex, project=project["id"], kind=kind, state="running", stage="drafting",
                completed=0, total=total, made=0, error=None, examples=None, cancel=threading.Event(),
                started=time.time(), **fields,
            )
            _jobs[entry["id"]] = entry

            def run():
                try:
                    target(entry)
                    final = "stopped" if entry["cancel"].is_set() else "done"
                except ApiV2Error as exc:
                    final, entry["error"] = "failed", exc.message
                except (OSError, ValueError) as exc:
                    final, entry["error"] = "failed", "초안을 만들지 못했습니다. 사진 파일을 확인하십시오."
                    import logging

                    logging.getLogger(__name__).warning("label draft job failed: %s", exc)
                # State and stage change together so a poll never sees a finished state with a running stage.
                entry.update(state=final, stage="finished")

            try:
                store_job(project, entry)
                threading.Thread(target=wrap(run), daemon=True).start()
            except Exception as exc:
                _jobs.pop(entry["id"], None)
                message = "초안 작업을 시작하지 못했으니 다시 시도하십시오."
                try:
                    entry.update(state="failed", stage="finished", error=message)
                except (OSError, sqlite3.Error):
                    pass
                raise ApiV2Error(503, "draft_start_failed", message) from exc
            return job_view(entry)


def job_entry(project, jid):
    """A job of this project: from memory while this process knows it, otherwise from the project's draft file."""
    entry = _jobs.get(jid)
    if entry is not None and entry["project"] == project["id"]:
        return job_view(entry)
    if entry is not None:
        raise not_found("초안 작업")
    with drafts_db(project) as db:
        row = db.execute("select id, updated, boot, body from jobs where id=?", (jid,)).fetchone()
    if row is None:
        raise not_found("초안 작업")
    return stored_job(project, row)[0]


# ------------------------------------------------------------------ examples self-check


def confirmed_photos(state):
    rows = []
    for pid, photo in state["photos"].items():
        if photo.get("reviewed") and (photo.get("boxes") or photo.get("maskPng")):
            rows.append(dict(photo, id=pid))
    # The most recently confirmed last (photos confirmed before the time was recorded keep upload order).
    return sorted(rows, key=lambda p: p.get("reviewedAt") or 0)


def fingerprint(rows, labels):
    """When a stored self-check still stands: until the confirmed photos double (3, 6, 12, 24, ...) or the classes change.

    Re-checking on every confirmation would cost seconds of CPU per photo; the check is an estimate that
    gates drafts a person still reviews, so it is repeated only when the evidence has grown materially.
    """
    step = max(0, len(rows) // MIN_CONFIRMED).bit_length()
    return step, tuple(labels), 2  # Exclude checks that counted unreadable photos.


def build_examples(project, photos, labels):
    """Up to EXAMPLES_PER_CLASS examples per class from the given confirmed photos (each photo's labels in order)."""
    by_class: dict[str, list] = {}
    for photo in photos:
        try:
            grey = engine.load_grey(store.photo_path(project, photo))
        except (OSError, ValueError):
            continue
        mask = decode_mask(photo) if photo.get("maskPng") else None
        for box, cls in label_boxes(photo):
            if cls not in labels or len(by_class.get(cls, [])) >= EXAMPLES_PER_CLASS:
                continue
            part = None
            if mask is not None:
                index = photo["maskClasses"].index(cls) + 1
                x, y, w, h = box
                part = np.zeros(mask.shape, bool)
                region = mask[y : y + h, x : x + w] == index
                part[y : y + h, x : x + w] = region
            try:
                by_class.setdefault(cls, []).append(engine.example_from(grey, box, part))
            except engine.FlatTemplate:
                continue
    return by_class


def example_matches(grey, by_class, sensitivity, exclude=()):
    found = []
    for cls, examples in by_class.items():
        for m in engine.find_similar(grey, examples, sensitivity=sensitivity, exclude=exclude):
            found.append((cls, m))
    return found


def check_examples(project, state, labels, cancel=None, progress=None):
    """Leave-one-photo-out on the latest confirmed photos: how often drafts would have been right."""
    rows = confirmed_photos(state)
    status = dict(confirmedPhotos=len(rows), minimumPhotos=MIN_CONFIRMED)
    if len(rows) < MIN_CONFIRMED:
        return dict(status, state="too_few")
    key = fingerprint(rows, labels)
    cached = stored_check(project, key)
    if cached:
        return dict(cached, confirmedPhotos=len(rows))
    sample = rows[-CHECK_PHOTOS:]
    checked = 0
    tallies = {s: dict(sensitivity=s, drafts=0, correct=0, labels=0, found=0) for s in engine.SENSITIVITY}
    for i, photo in enumerate(sample):
        if cancel is not None and cancel.is_set():
            return dict(status, state="unchecked")
        others = [p for p in sample if p["id"] != photo["id"]]
        by_class = build_examples(project, others, labels)
        truth = [(b, c) for b, c in label_boxes(photo) if c in labels]
        try:
            grey = engine.load_grey(store.photo_path(project, photo))
        except (OSError, ValueError):
            if progress:
                progress(i + 1, len(sample))
            continue
        checked += 1
        found = example_matches(grey, by_class, "high")
        for sensitivity, tally in tallies.items():
            floor = engine.SENSITIVITY[sensitivity]
            kept = [(c, m) for c, m in found if m.score >= floor]
            boxes = [(c, (m.x, m.y, m.w, m.h)) for c, m in kept]
            tally["drafts"] += len(boxes)
            tally["correct"] += sum(any(c == tc and engine._iou(b, tb) >= 0.5 for tb, tc in truth) for c, b in boxes)
            tally["labels"] += len(truth)
            tally["found"] += sum(any(c == tc and engine._iou(b, tb) >= 0.5 for c, b in boxes) for tb, tc in truth)
        if progress:
            progress(i + 1, len(sample))
    chosen = None
    for sensitivity in ("high", "normal", "low"):
        t = tallies[sensitivity]
        if checked != len(sample):
            break
        if t["drafts"] and t["labels"] and t["correct"] / t["drafts"] >= MIN_PRECISION and t["found"] / t["labels"] >= MIN_RECALL:
            chosen = sensitivity
            break
    result = dict(
        status, state="on" if chosen else "off", checkedPhotos=checked, sensitivity=chosen,
        checks=list(tallies.values()), unreadablePhotos=len(sample) - checked,
    )
    if checked == len(sample):
        save_check(project, key, result)
    return result


def stored_check(project, key):
    """The stored self-check if it still stands for this fingerprint (see ``fingerprint``)."""
    with drafts_db(project) as db:
        row = db.execute("select fingerprint, body from checks where name='examples'").fetchone()
    if row is None or row[0] != json.dumps(key, ensure_ascii=False):
        return None
    return json.loads(row[1])


def save_check(project, key, result):
    with drafts_db(project) as db:
        db.execute(
            "insert into checks(name, fingerprint, body) values('examples',?,?)"
            " on conflict(name) do update set fingerprint=excluded.fingerprint, body=excluded.body",
            (json.dumps(key, ensure_ascii=False), json.dumps(result, ensure_ascii=False)),
        )


# ------------------------------------------------------------------ routes


@router.get("/label-drafts/engines", openapi_extra=policy("direct"))
def label_draft_engines(project_id: str, request: Request) -> DraftEngines:
    project_for(request)
    return engines()


@router.get("/label-drafts", openapi_extra=policy("direct"))
def list_label_drafts(project_id: str, request: Request, limit: int = Query(100, ge=1, le=200)) -> DraftList:
    project = project_for(request)
    labels = labels_of(project)
    with drafts_db(project) as db:
        ids = [r[0] for r in db.execute("select photo, min(created) c from drafts group by photo order by c")]
    photos, drafts, count = [], 0, 0
    for pid in ids:
        try:
            view = drafts_for(project, pid, labels)
        except ApiV2Error as exc:
            if exc.code != "not_found":
                raise
            with drafts_db(project) as db:
                db.execute("delete from drafts where photo=?", (pid,))
            continue
        if view["drafts"]:
            count += 1
            drafts += len(view["drafts"])
            if len(photos) < limit:
                photos.append(view)
    return dict(photos=photos, photoCount=count, draftCount=drafts, job=latest_job(project))


@router.get("/photos/{photo_id}/label-drafts", openapi_extra=policy("direct"))
def photo_label_drafts(project_id: str, photo_id: str, request: Request) -> DraftPhoto:
    project = project_for(request)
    return drafts_for(project, photo_id)


def similar_on(project, photo, cls, examples, source_box, sensitivity, turns, same):
    """Matches on one photo, skipping labelled regions, existing drafts and the example itself."""
    grey = engine.load_grey(store.photo_path(project, photo))
    exclude = [b for b, _ in label_boxes(photo)] + existing_draft_boxes(project, photo["id"])
    if same and source_box:
        exclude.append(source_box)
    return engine.find_similar(grey, examples, sensitivity=sensitivity, turns=turns, same_photo=same, exclude=exclude)


def _single_photo(request, project, kind, body, begin, view):
    from . import one_press
    fields = one_press.stamp(request, kind, body.model_dump(mode="json"))
    with one_press.admission(fields.get("requestDigest")):
        if fields:
            with drafts_db(project) as db:
                found = one_press.existing(db, "drafts", fields)
            if found:
                return dict(view(), idempotentReplay=True)
        begin(fields)
        return view()


@router.post("/label-drafts/similar", openapi_extra=policy("direct"))
def find_similar_drafts(project_id: str, request: Request, body: SimilarRequest) -> DraftRun:
    project = project_for(request)
    labels = labels_of(project)
    source = dict(read_photo(project, body.photoId), id=body.photoId)
    cls, box, example, _ = region_example(project, source, body, labels)
    targets = []
    for pid in body.photoIds:
        targets.append(dict(read_photo(project, pid), id=pid))

    def one(photo, fields=None):
        matches = similar_on(project, photo, cls, [example], box, body.sensitivity, body.turns, photo["id"] == source["id"])
        return save_drafts(project, photo, drafts_on(project, photo, cls, [example], matches, "similar", None),
                           fields=fields)

    if len(targets) == 1:
        return _single_photo(request, project, "similar", body, lambda fields: one(targets[0], fields),
                             lambda: dict(job=None, photos=[drafts_for(project, targets[0]["id"], labels)]))

    def run(entry):
        for photo in targets:
            if entry["cancel"].is_set():
                return
            entry["made"] += one(photo)
            entry["completed"] += 1

    job = start_job(project, "similar", len(targets), run, request=request, body=body)
    return dict(job=job, photos=[], **({"idempotentReplay": True} if job.get("idempotentReplay") else {}))


@router.post("/label-drafts/convert", openapi_extra=policy("direct"))
def convert_box_drafts(project_id: str, request: Request, body: ConvertRequest) -> DraftPhoto:
    project = project_for(request)
    if project["task"] != "segmentation":
        raise ApiV2Error(422, "invalid_task", "영역 분할 프로젝트에서 박스를 영역으로 바꿀 수 있습니다.")
    labels = labels_of(project)
    if body.label not in labels:
        raise ApiV2Error(422, "invalid_label", "결함 이름을 선택하십시오.")
    photo = dict(read_photo(project, body.photoId), id=body.photoId)

    def convert(fields):
        boxes = [clamp_box(b, photo) for b in body.boxes]
        drafts = [
            new_draft(body.label, tight, 1.0, "convert", polygons)
            for polygons, tight in outlines(project, photo, boxes)
            if polygons
        ]
        save_drafts(project, photo, drafts, fields=fields)

    return _single_photo(request, project, "convert", body, convert,
                         lambda: drafts_for(project, body.photoId, labels))


@router.get("/label-drafts/examples", openapi_extra=policy("direct"))
def example_drafts_status(project_id: str, request: Request) -> ExampleStatus:
    project = project_for(request)
    state = store.read_state(project)
    rows = confirmed_photos(state)
    if len(rows) < MIN_CONFIRMED:
        return dict(state="too_few", confirmedPhotos=len(rows), minimumPhotos=MIN_CONFIRMED)
    cached = stored_check(project, fingerprint(rows, list(state.get("labels", []))))
    if cached:
        return dict(cached, confirmedPhotos=len(rows))
    return dict(state="unchecked", confirmedPhotos=len(rows), minimumPhotos=MIN_CONFIRMED)


@router.post("/label-drafts/examples", status_code=202, openapi_extra=policy("direct"))
def start_example_drafts(project_id: str, request: Request, body: ExamplesRequest) -> DraftJob:
    project = project_for(request)
    if len(set(body.photoIds)) != len(body.photoIds):
        raise ApiV2Error(422, "invalid_photos", "사진이 중복됩니다.")
    state = store.read_state(project)
    labels = list(state.get("labels", []))
    targets = [routes._photo(project, state, pid) | {"id": pid} for pid in body.photoIds]
    targets = [p for p in targets if not p.get("reviewed")]

    def run(entry):
        entry["stage"] = "checking"

        def progress(done, total):
            entry.update(completed=done, total=total)

        status = check_examples(project, state, labels, entry["cancel"], progress)
        entry["examples"] = status
        if status["state"] != "on" or entry["cancel"].is_set():
            return
        entry.update(stage="drafting", completed=0, total=len(targets))
        by_class = build_examples(project, confirmed_photos(state)[-CHECK_PHOTOS:], labels)
        for photo in targets:
            if entry["cancel"].is_set():
                return
            fresh = dict(read_photo(project, photo["id"]), id=photo["id"])
            if not fresh.get("reviewed") and not existing_draft_boxes(project, photo["id"]):
                grey = engine.load_grey(store.photo_path(project, fresh))
                exclude = [b for b, _ in label_boxes(fresh)]
                made = []
                for cls, examples in by_class.items():
                    matches = engine.find_similar(grey, examples, sensitivity=status["sensitivity"], exclude=exclude)
                    made += drafts_on(project, fresh, cls, examples, matches, "examples", None)
                    exclude += [(d["x"], d["y"], d["w"], d["h"]) for d in made]
                entry["made"] += save_drafts(project, fresh, made)
            entry["completed"] += 1

    return start_job(project, "examples", 0, run, request=request, body=body)


@router.get("/label-draft-jobs/{jid}", openapi_extra=policy("direct"))
def label_draft_job(project_id: str, jid: str, request: Request) -> DraftJob:
    project = project_for(request)
    with _jobs_lock:
        return job_entry(project, jid)


@router.post("/label-draft-jobs/{jid}/cancel", openapi_extra=policy("direct"))
def cancel_label_draft_job(project_id: str, jid: str, request: Request) -> DraftJob:
    project = project_for(request)
    with _jobs_lock:
        view = job_entry(project, jid)
        entry = _jobs.get(jid)
        if view["state"] != "running" or entry is None:
            raise ApiV2Error(409, "job_finished", "이미 끝난 작업입니다.")
        entry["cancel"].set()
        return job_view(entry)


def paint(photo, drafts, labels):
    classes = list(photo.get("maskClasses", []))
    mask = (
        Image.open(io.BytesIO(base64.b64decode(photo["maskPng"]))).convert("L").copy()
        if photo.get("maskPng")
        else Image.new("L", (photo["width"], photo["height"]))
    )
    draw = ImageDraw.Draw(mask)
    for draft in drafts:
        if draft["cls"] not in classes:
            classes.append(draft["cls"])
        if len(classes) > 254:
            raise ApiV2Error(422, "invalid_mask_class", "종류 수 제한입니다.")
        index = classes.index(draft["cls"]) + 1
        for polygon in draft.get("polygons") or rect_polygon((draft["x"], draft["y"], draft["w"], draft["h"])):
            if len(polygon) >= 3:
                draw.polygon([tuple(p) for p in polygon], fill=index)
            else:
                draw.point([tuple(p) for p in polygon], fill=index)
    buf = io.BytesIO()
    mask.save(buf, "PNG")
    segmentation.replace_png(photo, base64.b64encode(buf.getvalue()).decode("ascii"), classes, labels)


@router.post("/label-drafts/decide", openapi_extra=policy("direct"))
def decide_label_drafts(project_id: str, request: Request, body: DraftDecision) -> DraftDecisionResult:
    from . import label_requests
    project = project_for(request)
    if any(item.accept for item in body.items):
        routes._refuse_while_busy(request, project, "라벨을 수정", photo_edit=True)
    decided, conflicts, removed = [], [], []
    with store.transaction(project) as state:
        labels = list(state.get("labels", []))
        with drafts_db(project) as db:
            for item in body.items:
                photo = state["photos"].get(item.photoId)
                if photo is None:
                    conflicts.append(dict(photoId=item.photoId, code="photo_missing", message="사진이 없습니다."))
                    continue
                if photo["revision"] != item.revision:
                    conflicts.append(dict(
                        photoId=item.photoId, code="revision_conflict",
                        message="다른 곳에서 라벨이 바뀌었습니다. 사진을 다시 열어 확인하십시오.",
                    ))
                    continue
                rows = db.execute(
                    "select id, digest, body from drafts where photo=?", (item.photoId,)
                ).fetchall()
                current, stale = valid_drafts(dict(photo, id=item.photoId), rows, labels)
                removed += stale
                by_id = {d["id"]: d for d in current}
                wanted = set(item.accept) | set(item.reject)
                if wanted - set(by_id):
                    conflicts.append(dict(
                        photoId=item.photoId, code="draft_missing",
                        message="이미 처리했거나 더 이상 맞지 않는 초안이 있습니다. 목록을 새로 고치십시오.",
                    ))
                    continue
                accepted = [by_id[i] for i in item.accept if i not in item.reject]
                if accepted:
                    try:
                        label_requests.refuse_open(state, [item.photoId], label_requests.identity(request))
                    except ApiV2Error as refused:
                        conflicts.append(dict(photoId=item.photoId, code=refused.code, message=refused.message))
                        continue
                    if project["task"] == "detection":
                        boxes = [
                            detection.Box(id=d["id"], cls=d["cls"], x=d["x"], y=d["y"], w=d["w"], h=d["h"])
                            for d in accepted
                        ]
                        detection.validate_boxes(photo, boxes, labels)
                        detection.accept_drafts(photo, boxes, now_iso())
                    else:
                        paint(photo, accepted, labels)
                        trail = photo.setdefault("labelDrafts", {"accepted": 0})
                        trail.update(accepted=trail.get("accepted", 0) + len(accepted), at=now_iso())
                    photo.update(revision=photo["revision"] + 1, reviewed=False)
                    photo.pop("reviewedBy", None)
                removed += list(wanted)
                decided.append(dict(
                    photoId=item.photoId, revision=photo["revision"], accepted=len(accepted),
                    rejected=len(wanted) - len(accepted),
                ))
    with drafts_db(project) as db:
        db.executemany("delete from drafts where id=?", [(i,) for i in removed])
    return dict(photos=decided, conflicts=conflicts)

