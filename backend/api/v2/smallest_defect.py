"""How large the smallest defect of a project is, in pixels of the original photo. The review page derives from it the
zoom at which that defect can be recognised.

Two sources, and the smaller one counts (``pixels``):

``labelled``  Measured on the confirmed photos of a detection or segmentation project. A drawn box counts with its short
              side, and the smallest of all boxes counts. In a mask the largest connected region of each class counts,
              with the short side of the box around it, if that is at least 3 pixels: the painted edge may leave crumbs.
              Where no class reaches 3 pixels, the largest region of the photo counts. The smallest photo counts. A
              small region beside a larger one of the same class is therefore not measured; the settings say so. Each
              photo is measured in its own pixels, nothing is scaled between photos of different resolutions. Other
              projects label whole photos: no size is known there.
``stated``    What a manager says must be found, in the settings of the project.

The measured sizes are kept in a small file of the project (``smallest-defect.sqlite``), one row for each photo and
revision of its label, so a mask is opened once. The name of its table stands for the rule above: sizes that were
measured by another rule are not read. That file can be deleted at any time.
"""
import base64
from contextlib import closing
import io
import json
import sqlite3
import threading
import time

import cv2
from fastapi import APIRouter, Request
import numpy as np
from PIL import Image
from pydantic import BaseModel, ConfigDict, Field

from backend.assistant.catalogue import policy
from backend.assistant.route_policy import EXCLUSIONS
from . import access, model_input_sizes, photo_pages, routes, store
from .errors import ApiV2Error

router = APIRouter()   # joined by ``inspection``, whose prefix names the project
# The access policy of these routes is registered here, as for the inspection region.
access.ROUTES.update(read_model_input_sizes="read", smallest_defect="read", state_smallest_defect="manage")
EXCLUSIONS.update(
    read_model_input_sizes="학습된 모델의 입력 크기와 가장 작은 불량을 결과 화면에 표시할 때만 읽습니다.",
    smallest_defect="작업자가 보는 검토 화면이 필요한 배율을 정할 때만 읽습니다.",
    state_smallest_defect="찾아야 하는 가장 작은 불량의 크기는 담당자가 프로젝트 설정에서 직접 정합니다.",
)

KEY = "smallestDefectPixels"
FILE = "smallest-defect.sqlite"
SIZES = "sizes_by_class"   # another name whenever ``mask_side`` measures differently
# Opening masks stops after this many seconds. The answer says so (``complete``) and the next one goes on from there.
BUDGET = 1.5
# An answer that took t seconds to make is good for this many times t, although the project changed meanwhile: every
# decision and claim counts the project's revision up, and only very few of them touch a label.
KEEP = 20
# A painted region with a shorter side may be a crumb of the edge.
CRUMB = 3
_answers = {}
_guard = threading.Lock()


class LabelledDefect(BaseModel):
    pixels: float
    photoId: str
    photoName: str


class SmallestDefect(BaseModel):
    """``pixels``: the smaller one of the two sizes; null: neither is known."""
    pixels: float | None
    labelled: LabelledDefect | None
    stated: int | None
    complete: bool = Field(description="False while masks are still being measured: a smaller one may follow.")
    canEdit: bool


class StatedDefect(BaseModel):
    expectedPixels: int | None = None
    model_config = ConfigDict(extra="forbid")
    pixels: int | None = Field(ge=1, le=10_000, description="Pixels of the original photo. Null takes the size back.")


def box_side(box):
    turned = box.get("rotated") or {}
    sides = [turned.get("width"), turned.get("height")] if turned else [box["w"], box["h"]]
    return float(min(sides))


def mask_side(png):
    """The size of the smallest defect of a mask, or None for an empty one. Each class has a value of its own."""
    with Image.open(io.BytesIO(base64.b64decode(png))) as image:
        values, painted = np.asarray(image), [value for value, count in enumerate(image.histogram()) if value and count]
    largest = []   # of each class: (area, short side)
    for value in painted:
        found = (values == value).astype(np.uint8)
        x, y, w, h = cv2.boundingRect(found)   # only this part is searched: large photos have several classes too
        _, _, stats, _ = cv2.connectedComponentsWithStats(found[y:y + h, x:x + w], connectivity=8)
        region = max(stats[1:], key=lambda row: row[cv2.CC_STAT_AREA])
        largest.append((region[cv2.CC_STAT_AREA], min(region[cv2.CC_STAT_WIDTH], region[cv2.CC_STAT_HEIGHT])))
    if not largest:
        return None
    return float(min((side for _, side in largest if side >= CRUMB), default=max(largest)[1]))


def smallest_box(db):
    best = None
    for pid, name, boxes in db.execute(
            """select id, json_extract(body,'$.name'), json_extract(body,'$.boxes') from photos
               where json_extract(body,'$.reviewed') and json_array_length(body,'$.boxes')>0 order by added, id"""):
        side = min(map(box_side, json.loads(boxes)))
        if best is None or side < best[0]:
            best = side, pid, name
    return best, True


def smallest_mask(db, project):
    """``db``: the catalogue. Measured masks are read from the project's own file, new ones opened within ``BUDGET``."""
    rows = db.execute("""select id, json_extract(body,'$.name'), coalesce(json_extract(body,'$.revision'),0) from photos
                         where json_extract(body,'$.reviewed')
                           and exists(select 1 from json_each(body,'$.defectPixels')) order by added, id""").fetchall()
    path = store.v2_dir(project) / FILE
    for attempt in range(2):
        # Only damage reported by the disposable database permits deleting it. Reading a mask
        # from the catalogue may itself raise a DatabaseError.
        reading_mask = False
        try:
            with closing(sqlite3.connect(path, timeout=5)) as sizes, sizes:
                _sizes(sizes)
                known = {(pid, revision): side for pid, revision, side in sizes.execute(f"select photo,revision,side from {SIZES}")}
                until = time.monotonic() + BUDGET
                best, complete = None, True
                for pid, name, revision in rows:
                    if (pid, revision) not in known:
                        if time.monotonic() > until:
                            complete = False
                            continue
                        reading_mask = True
                        (png,) = db.execute("select json_extract(body,'$.maskPng') from photos where id=?", (pid,)).fetchone()
                        known[pid, revision] = side = mask_side(png) if png else None
                        reading_mask = False
                        sizes.execute(f"insert or replace into {SIZES} values(?,?,?)", (pid, revision, side))
                    side = known[pid, revision]
                    if side is not None and (best is None or side < best[0]):
                        best = side, pid, name
            return best, complete
        except sqlite3.DatabaseError as error:
            if attempt or reading_mask or getattr(error, "sqlite_errorcode", 0) & 255 not in (
                    sqlite3.SQLITE_CORRUPT, sqlite3.SQLITE_NOTADB):
                raise
            path.unlink(missing_ok=True)


def _sizes(db):
    db.execute("pragma synchronous=off")   # nothing here is lost for good: a mask is measured again
    db.execute(f"create table if not exists {SIZES}(photo text primary key, revision integer, side real) without rowid")
    db.execute("drop table if exists sizes")   # one region for each photo, all classes together


def labelled(project):
    """((side, photo, name) or None, whether every confirmed photo was measured)."""
    if project["task"] not in ("detection", "segmentation"):
        return None, True
    key = str(store.v2_dir(project))
    with photo_pages.connection(project) as db:
        revision = db.execute(f"select json_extract(body,'$.{photo_pages.REVISION}') from meta").fetchone()[0]
        with _guard:
            kept = _answers.get(key)
        if kept and (kept["revision"] == revision or time.monotonic() < kept["until"]):
            return kept["answer"], True
        start = time.monotonic()
        answer, complete = smallest_box(db) if project["task"] == "detection" else smallest_mask(db, project)
        now = time.monotonic()
    if complete:
        with _guard:
            _answers[key] = dict(revision=revision, answer=answer, until=now + KEEP * (now - start))
            while len(_answers) > 256:
                _answers.pop(next(iter(_answers)))
    return answer, complete


def may_edit(state, request):
    """Who may change the settings of the review (``review_queue.review_settings``)."""
    return access.role(state, getattr(request.state, "team_actor", None)) in ("admin", "manager")


def view(project, state, request):
    found, complete = labelled(project)
    stated = state.get(KEY)
    return SmallestDefect(
        pixels=min((size for size in (found and found[0], stated) if size is not None), default=None),
        labelled=found and LabelledDefect(pixels=found[0], photoId=found[1], photoName=found[2]),
        stated=stated, complete=complete, canEdit=may_edit(state, request))


@router.get("/smallest-defect", openapi_extra=policy("read"))
def smallest_defect(project_id: str, request: Request) -> SmallestDefect:
    project = routes._project(request)
    return view(project, store.metadata(project)[0], request)


@router.get("/smallest-defect/model-inputs", openapi_extra=policy("read"))
def read_model_input_sizes(project_id: str, request: Request) -> model_input_sizes.ModelInputSizes:
    project = routes._project(request)
    return model_input_sizes.for_project(project, view(project, store.metadata(project)[0], request))


@router.put("/smallest-defect", openapi_extra=policy("write", StatedDefect))
def state_smallest_defect(project_id: str, request: Request, body: StatedDefect) -> SmallestDefect:
    project = routes._project(request)
    with store.transaction(project) as state:
        if not may_edit(state, request):
            raise ApiV2Error(403, "forbidden", "프로젝트 담당자만 찾아야 하는 가장 작은 불량의 크기를 정할 수 있습니다.")
        if body.pixels != state.get(KEY):
            if "expectedPixels" in body.model_fields_set and body.expectedPixels != state.get(KEY):
                raise ApiV2Error(409, "smallest_defect_changed", "최소 불량 크기가 바뀌었으니 현재 값을 다시 확인하십시오.",
                                 details={"pixels": state.get(KEY)})
            access.audit(state, request, "smallest_defect_pixels", previous=state.get(KEY), current=body.pixels)
        if body.pixels is None:
            state.pop(KEY, None)
        else:
            state[KEY] = body.pixels
    return view(project, store.metadata(project)[0], request)
