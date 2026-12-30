"""Photo organisation: tags, capture information (LOT, camera, capture time), filtered search and named snapshots.

Everything here lives in the project's catalogue (catalog.sqlite) in tables of its own, keyed by the stable photo
ID, so label moves, renames and catalogue rewrites leave it intact and backups carry it. None of it is read by
training, evaluation or inspection: organising photos can never change a verdict.

Capture information comes from three places only: the photo's own EXIF header (camera and capture time, read once
when the photo is added), a CSV file the user uploads, or a bulk edit on screen. It is never guessed from file names.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import re
import time
import uuid
from datetime import date, datetime
from typing import Literal, Optional

from fastapi import APIRouter, File, Query, Request, UploadFile
from fastapi.responses import Response
from .one_press import Receipt
from pydantic import BaseModel, ConfigDict, Field

from backend.assistant.catalogue import policy
from . import access, photo_pages, routes, store
from .errors import ApiV2Error, not_found

router = APIRouter(prefix="/projects/{project_id}")

# Ordinary rowid tables: backup restore (backend/team_restore.py) rewrites stored paths by rowid.
SCHEMA = """
CREATE TABLE IF NOT EXISTS photo_tags(id TEXT NOT NULL, tag TEXT NOT NULL, folded TEXT NOT NULL,
                                      PRIMARY KEY(id, folded));
CREATE INDEX IF NOT EXISTS tag_members ON photo_tags(folded, id);
CREATE TABLE IF NOT EXISTS photo_info(id TEXT PRIMARY KEY, lot TEXT, camera TEXT, taken TEXT,
                                      source TEXT, changed_by TEXT, changed_at REAL);
CREATE INDEX IF NOT EXISTS info_lot ON photo_info(lot COLLATE NOCASE);
CREATE INDEX IF NOT EXISTS info_camera ON photo_info(camera COLLATE NOCASE);
CREATE INDEX IF NOT EXISTS info_taken ON photo_info(taken);
CREATE TABLE IF NOT EXISTS snapshots(id TEXT PRIMARY KEY, name TEXT NOT NULL, folded TEXT NOT NULL UNIQUE,
                                     note TEXT, created REAL NOT NULL, author TEXT, summary TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS snapshot_photos(sid TEXT NOT NULL, id TEXT NOT NULL, file TEXT, label TEXT, split TEXT,
                                           digest TEXT, annotation TEXT, tags TEXT, lot TEXT, camera TEXT,
                                           taken TEXT, PRIMARY KEY(sid, id));
"""

MAX_TAG = 40
MAX_TAGS_PER_PHOTO = 50
MAX_TEXT = 64
MAX_SNAPSHOTS = 100
MAX_SELECTED = 50_000
MAX_CSV_BYTES = 8 * 1024 * 1024
MAX_CSV_ROWS = 100_000
FACET_LIMIT = 500
SNAPSHOT_ID = re.compile(r"s_[0-9a-f]{32}")
JOB_ID = re.compile(r"[A-Za-z0-9_.:-]{1,128}")
CONTROL = re.compile(r"[\x00-\x1f\x7f]")
TAG_FORBIDDEN = re.compile(r"[,;|\x00-\x1f\x7f]")

# What a label edit changes on a photo. Kept as an SQL expression so a snapshot and today's catalogue are compared
# the same way, entirely inside SQLite.
ANNOTATION = ("json_array(p.label, json_extract(p.body,'$.boxes'), json_extract(p.body,'$.reviewed'),"
              " json_extract(p.body,'$.defectPixels'), json_extract(p.body,'$.maskClasses'),"
              " json_extract(p.body,'$.text'), coalesce(json_extract(p.body,'$.revision'),0))")
TAGS_OF = "(SELECT json_group_array(tag) FROM (SELECT tag FROM photo_tags t WHERE t.id=p.id ORDER BY t.folded))"


SNAPSHOT_COLUMNS = (f"p.id, json_extract(p.body,'$.file'), p.label, p.split, p.digest, "
                    f"{ANNOTATION}, {TAGS_OF}, i.lot, i.camera, i.taken")


def ensure(db) -> None:
    """Create the tables if needed. Statement by statement: executescript would commit an open import transaction."""
    if db.execute("SELECT 1 FROM sqlite_master WHERE name='snapshot_photos' "
                  "UNION ALL SELECT 1 FROM sqlite_temp_master WHERE name='snapshot_photos'").fetchone():
        return
    for statement in SCHEMA.split(";"):
        if statement.strip():
            db.execute(statement)


# ---------------------------------------------------------------- values


def clean_tag(raw: object) -> tuple[str, str]:
    if not isinstance(raw, str):
        raise ApiV2Error(422, "invalid_tag", "태그는 글자로 입력하십시오.")
    tag = " ".join(raw.split())
    if not tag or len(tag) > MAX_TAG or TAG_FORBIDDEN.search(tag):
        raise ApiV2Error(422, "invalid_tag",
                         f"태그는 1~{MAX_TAG}자로 입력하고 쉼표(,), 세미콜론(;), 세로선(|)은 쓰지 마십시오.")
    return tag, tag.casefold()


def clean_text(raw: object, what: str) -> Optional[str]:
    if raw is None:
        return None
    if not isinstance(raw, str):
        raise ApiV2Error(422, "invalid_photo_info", f"{what}는 글자로 입력하십시오.")
    value = " ".join(raw.split())
    if len(value) > MAX_TEXT or CONTROL.search(value):
        raise ApiV2Error(422, "invalid_photo_info", f"{what}는 {MAX_TEXT}자 이내로 입력하십시오.")
    return value or None


TAKEN_FORMATS = ("%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M", "%Y-%m-%d %H:%M", "%Y-%m-%d",
                 "%Y:%m:%d %H:%M:%S", "%Y/%m/%d %H:%M:%S", "%Y/%m/%d %H:%M", "%Y/%m/%d", "%Y.%m.%d %H:%M:%S",
                 "%Y.%m.%d %H:%M", "%Y.%m.%d")


def parse_taken(raw: object) -> Optional[str]:
    """Capture time as local wall-clock 'YYYY-MM-DDTHH:MM:SS' (EXIF has no zone), or None."""
    if raw is None:
        return None
    if not isinstance(raw, str):
        raise ApiV2Error(422, "invalid_taken", "촬영 일시는 2026-12-01 또는 2026-12-01 13:45 형식으로 입력하십시오.")
    text = raw.strip().rstrip("\x00").strip()
    if not text:
        return None
    for pattern in TAKEN_FORMATS:
        try:
            value = datetime.strptime(text, pattern)
        except ValueError:
            continue
        if 1970 <= value.year <= 2200:
            return value.strftime("%Y-%m-%dT%H:%M:%S")
    raise ApiV2Error(422, "invalid_taken", "촬영 일시는 2026-12-01 또는 2026-12-01 13:45 형식으로 입력하십시오.")


def capture(image) -> dict:
    """Camera and capture time from an opened image's EXIF header. Unreadable or absent fields are left out."""
    found = {}
    try:
        exif = image.getexif()
    except Exception:  # a damaged EXIF block must not refuse an otherwise readable photo
        return found
    def text(value):
        if isinstance(value, bytes):
            value = value.decode("ascii", "ignore")
        return " ".join(str(value).replace("\x00", " ").split()) if value else ""
    make, model = text(exif.get(271)), text(exif.get(272))
    camera = model if make and model.casefold().startswith(make.casefold()) else " ".join(filter(None, (make, model)))
    if camera and not CONTROL.search(camera):
        found["camera"] = camera[:MAX_TEXT]
    try:
        details = exif.get_ifd(0x8769)
    except Exception:
        details = {}
    for raw in (details.get(36867), details.get(36868), exif.get(306)):
        try:
            taken = parse_taken(text(raw)) if raw else None
        except ApiV2Error:
            taken = None
        if taken:
            found["taken"] = taken
            break
    return found


def record_capture(db, project, photos) -> None:
    """Store EXIF capture information of newly added photos (called inside the import transaction)."""
    from PIL import Image

    ensure(db)
    rows = []
    for pid, photo in photos.items():
        try:
            with Image.open(store.photo_path(project, photo)) as opened:
                found = capture(opened)
        except Exception:
            continue
        if found:
            rows.append((pid, None, found.get("camera"), found.get("taken"), "exif", None, time.time()))
    db.executemany("INSERT OR IGNORE INTO photo_info VALUES(?,?,?,?,?,?,?)", rows)


# ---------------------------------------------------------------- filters


class OrganizeModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class PhotoFilter(OrganizeModel):
    """All given conditions must hold. Tags: every listed tag must be on the photo."""
    q: Optional[str] = Field(default=None, max_length=100)
    tags: list[str] = Field(default_factory=list, max_length=10)
    untagged: bool = False
    lot: Optional[str] = Field(default=None, max_length=MAX_TEXT)
    camera: Optional[str] = Field(default=None, max_length=MAX_TEXT)
    takenFrom: Optional[date] = None
    takenTo: Optional[date] = None
    missing: Optional[Literal["lot", "camera", "taken"]] = None
    batch: Optional[str] = Field(default=None, max_length=128)
    snapshot: Optional[str] = Field(default=None, max_length=40)
    snapshotScope: Literal["in", "added", "changed", "infoChanged"] = "in"
    # Label state. Whole-photo labels: unlabeled / labeled. Boxes and masks: unreviewed (not confirmed yet),
    # reviewed (confirmed), marked (confirmed with at least one box or painted defect), empty (confirmed, none).
    labelState: Optional[Literal["unlabeled", "labeled", "unreviewed", "reviewed", "marked", "empty"]] = None
    # When the photo was added, as epoch seconds: addedFrom inclusive, addedTo exclusive (the screen sends the
    # bounds of the viewer's local days, so a day means the viewer's day).
    addedFrom: Optional[float] = Field(default=None, ge=0, le=1e11)
    addedTo: Optional[float] = Field(default=None, ge=0, le=1e11)
    # People: who confirmed the label, who did the blind second check, who the photo is assigned to.
    reviewer: Optional[str] = Field(default=None, max_length=200)
    checker: Optional[str] = Field(default=None, max_length=200)
    assignee: Optional[str] = Field(default=None, max_length=200)
    unassigned: bool = False
    # A model: its defective test photos that are no independent evidence (``evidence_units``).
    leftOut: Optional[str] = Field(default=None, max_length=128)


WHOLE_PHOTO = ("classification", "anomaly")
BOXES = "json_array_length(p.body,'$.boxes')"
PAINTED = "EXISTS (SELECT 1 FROM json_each(p.body,'$.defectPixels'))"  # as photo_pages.segmentation_roles
REVIEWED = "coalesce(json_extract(p.body,'$.reviewed'),0)"


def label_state(task: Optional[str], state: str) -> str:
    """SQL for one label state of this project's task (alias p). A state the task does not have is refused."""
    if task in WHOLE_PHOTO and state in ("unlabeled", "labeled"):
        return "p.label IS NULL" if state == "unlabeled" else "p.label IS NOT NULL"
    if task in ("detection", "segmentation") and state in ("unreviewed", "reviewed", "marked", "empty"):
        marked = f"coalesce({BOXES},0) > 0" if task == "detection" else PAINTED
        return {"unreviewed": f"NOT {REVIEWED}", "reviewed": REVIEWED,
                "marked": f"{REVIEWED} AND {marked}", "empty": f"{REVIEWED} AND NOT ({marked})"}[state]
    raise ApiV2Error(422, "invalid_filter", "이 검사 유형에서 고를 수 없는 이름표 상태입니다.")


ASSIGN_SCHEMA = """CREATE TABLE IF NOT EXISTS photo_assign(id TEXT PRIMARY KEY, person TEXT NOT NULL, at REAL,
                                                        by TEXT);"""


def ensure_work(db) -> None:
    """Assignment table (see photo_work); created here too so a filter on it works before the first assignment."""
    if db.execute("SELECT 1 FROM sqlite_temp_master WHERE name='photo_assign'").fetchone():
        return
    db.execute(ASSIGN_SCHEMA)
    db.execute("CREATE INDEX IF NOT EXISTS assign_person ON photo_assign(person, id)")


# A photo whose label an import brought in as confirmed and that nobody has confirmed here since. ``reviewedBy`` names
# the person who imported it, because the two-person check needs a first person; it is not their work.
IMPORTED = "import:"  # no account name holds a colon
VOUCHED = """(json_extract(p.body,'$.labelSource') IS NOT NULL AND json_extract(p.body,'$.reviewedBy') IS NOT NULL
              AND json_extract(p.body,'$.reviewedAt') IS NULL)"""


def where(db, f: PhotoFilter, task: Optional[str] = None) -> list[tuple[str, tuple]]:
    clauses = []
    if f.labelState:
        clauses.append((label_state(task, f.labelState), ()))
    if f.addedFrom is not None:
        clauses.append(("p.added >= ?", (f.addedFrom,)))
    if f.addedTo is not None:
        clauses.append(("p.added < ?", (f.addedTo,)))
    if f.reviewer:
        clauses.append((VOUCHED, ()) if f.reviewer == IMPORTED else
                       (f"json_extract(p.body,'$.reviewedBy') = ? AND NOT ({VOUCHED})", (f.reviewer,)))
    if f.checker:
        clauses.append(("""p.id IN (SELECT json_extract(a.value,'$.photoId') FROM meta m,
                           json_each(m.body,'$.labelAgreements') a WHERE json_extract(a.value,'$.secondReviewer')=?)""",
                        (f.checker,)))
    if f.assignee or f.unassigned:
        ensure_work(db)
        if f.assignee:
            clauses.append(("EXISTS (SELECT 1 FROM photo_assign w WHERE w.id=p.id AND w.person=?)", (f.assignee,)))
        if f.unassigned:
            clauses.append(("NOT EXISTS (SELECT 1 FROM photo_assign w WHERE w.id=p.id)", ()))
    if f.leftOut:
        from . import evidence_units
        job = db.execute("SELECT body FROM jobs WHERE id=?", (f.leftOut,)).fetchone()
        ids = evidence_units.left_out(photo_pages.metadata(db)[0], json.loads(job[0])) if job else []
        clauses.append(("p.id IN (SELECT value FROM json_each(?))", (json.dumps(ids),)))
    if f.q and f.q.strip():
        name = store.search_text(f.q.strip().casefold())
        column = "p.filename" if name.isascii() else "search_nfc(p.filename)"
        clauses.append((f"instr({column}, ?) > 0", (name,)))
    for raw in f.tags:
        _, folded = clean_tag(raw)
        clauses.append(("EXISTS (SELECT 1 FROM photo_tags t WHERE t.id=p.id AND t.folded=?)", (folded,)))
    if f.untagged:
        clauses.append(("NOT EXISTS (SELECT 1 FROM photo_tags t WHERE t.id=p.id)", ()))
    for column, value in (("lot", f.lot), ("camera", f.camera)):
        if value is not None and value.strip():
            clauses.append((f"EXISTS (SELECT 1 FROM photo_info i WHERE i.id=p.id AND i.{column}=? COLLATE NOCASE)",
                            (" ".join(value.split()),)))
    if f.takenFrom or f.takenTo:
        low = f.takenFrom.isoformat() if f.takenFrom else "0000"
        # Stored local times have a fixed T00:00:00..T23:59:59 suffix. Keep even date.max inclusive.
        high = (f.takenTo or date.max).isoformat() + "T24"
        clauses.append(("EXISTS (SELECT 1 FROM photo_info i WHERE i.id=p.id AND i.taken>=? AND i.taken<?)",
                        (low, high)))
    if f.missing:
        clauses.append((f"NOT EXISTS (SELECT 1 FROM photo_info i WHERE i.id=p.id AND i.{f.missing} IS NOT NULL)",
                        ()))
    if f.batch:
        if not JOB_ID.fullmatch(f.batch) or not db.execute(
                "SELECT 1 FROM jobs WHERE id=? AND json_extract(body,'$.kind')='import'", (f.batch,)).fetchone():
            raise not_found("가져온 묶음")
        clauses.append(("p.id IN (SELECT value FROM jobs j, json_each(j.body,'$.kept') WHERE j.id=?)", (f.batch,)))
    if f.snapshot:
        require_snapshot(db, f.snapshot)
        member = "SELECT 1 FROM snapshot_photos s WHERE s.sid=? AND s.id=p.id"
        if f.snapshotScope == "in":
            clauses.append((f"EXISTS ({member})", (f.snapshot,)))
        elif f.snapshotScope == "added":
            clauses.append((f"NOT EXISTS ({member})", (f.snapshot,)))
        elif f.snapshotScope == "infoChanged":
            clauses.append((f"""EXISTS (SELECT 1 FROM snapshot_photos s LEFT JOIN photo_info i ON i.id=s.id
                                        WHERE s.sid=? AND s.id=p.id AND {INFO_ONLY})""", (f.snapshot,)))
        else:
            clauses.append((f"EXISTS ({member} AND s.annotation IS NOT {ANNOTATION})", (f.snapshot,)))
    return clauses


def joined(clauses) -> tuple[str, list]:
    if not clauses:
        return "", []
    return " WHERE " + " AND ".join(c for c, _ in clauses), [a for _, args in clauses for a in args]


def require_snapshot(db, sid):
    if not isinstance(sid, str) or not SNAPSHOT_ID.fullmatch(sid):
        raise not_found("저장한 시점")
    row = db.execute("SELECT id,name,note,created,author,summary FROM snapshots WHERE id=?", (sid,)).fetchone()
    if not row:
        raise not_found("저장한 시점")
    return row


def has_conditions(f: PhotoFilter) -> bool:
    return any((f.q and f.q.strip(), f.tags, f.untagged, f.lot and f.lot.strip(), f.camera and f.camera.strip(),
                f.takenFrom, f.takenTo, f.missing, f.batch, f.snapshot, f.labelState, f.addedFrom is not None,
                f.addedTo is not None, f.reviewer, f.checker, f.assignee, f.unassigned))


def bin_clause(task: Optional[str], bin_key: Optional[str]) -> list[tuple[str, tuple]]:
    """One label column of the board: a label name, or '' for photos without a label (good/defect roles for anomaly)."""
    if bin_key is None:
        return []
    if task not in WHOLE_PHOTO:
        raise ApiV2Error(422, "invalid_request", "이름표 칸은 사진 분류에서만 고를 수 있습니다.")
    return [("p.label IS ?", (bin_key or None,))]


# ---------------------------------------------------------------- search


class PhotoSearchBody(OrganizeModel):
    filter: PhotoFilter = Field(default_factory=PhotoFilter)
    order: Literal["added", "name"] = "added"
    cursor: Optional[str] = Field(default=None, max_length=200)
    limit: int = Field(default=100, ge=0, le=500)
    withIds: bool = False
    # Whole-photo labels: restrict ids and items to one label column ('' = no label) ...
    bin: Optional[str] = Field(default=None, max_length=200)
    # ... and/or count the matches per label column, so the board pages each column on the server.
    bins: bool = False
    # Preview sources are checked against the full training split before filtering or paging.
    syntheticSources: bool = False


class SyntheticSourceCounts(BaseModel):
    good: int
    available: int
    normalRequired: bool


class PhotoSearchPage(BaseModel):
    total: int
    matched: int
    ids: Optional[list[str]] = None
    labels: Optional[list[Optional[str]]] = None
    items: list[dict]
    nextCursor: Optional[str]
    # label name ('' for no label) -> matching photos, when asked with `bins`
    binCounts: Optional[dict[str, int]] = None
    # The exact set counted on the board or returned in ids, independent of display order.
    selectionRevision: Optional[str] = None
    synthetic: Optional[SyntheticSourceCounts] = None


def selection_revision(ids) -> str:
    """Hash IDs in ascending order. The board and the final write can stream them without a size limit."""
    digest = hashlib.sha256()
    for pid in ids:
        digest.update(pid.encode())
        digest.update(b"\0")
    return digest.hexdigest()


def check_selection_revision(expected: str, ids) -> None:
    if selection_revision(ids) != expected:
        raise ApiV2Error(409, "selection_changed",
                         "선택한 사진이 달라져 변경하지 않았습니다. 사진 목록을 확인한 뒤 다시 시도하십시오.")


def readable(request) -> dict:
    return routes._project(request)


@router.post("/photo-search", response_model=PhotoSearchPage, response_model_exclude_unset=True,
             openapi_extra=policy("read", PhotoSearchBody))
def photo_search(project_id: str, request: Request, body: PhotoSearchBody):
    """Photos that meet every condition. `ids` follows the same order as the page."""
    project = readable(request)
    task = project.get("task")
    if body.syntheticSources:
        from .synthetic_previews import source_page
        return source_page(project, getattr(request.state, "team_actor", None), body)
    with photo_pages.connection(project) as db:
        ensure(db)
        conditions = where(db, body.filter, task)
        clauses = conditions + bin_clause(task, body.bin)
        sql, args = joined(clauses)
        total = db.execute("SELECT count(*) FROM photos").fetchone()[0]
        ids = labels = counts = revision = None
        if body.bins and task not in WHOLE_PHOTO:
            raise ApiV2Error(422, "invalid_request", "이름표 칸은 사진 분류에서만 고를 수 있습니다.")
        if body.withIds:
            order = "p.filename,p.id" if body.order == "name" else "p.added,p.id"
            rows = db.execute(f"SELECT p.id,p.label FROM photos p{sql} ORDER BY {order}", args).fetchall()
            ids, labels = [r[0] for r in rows], [r[1] for r in rows]
            matched = len(rows)
            revision = selection_revision(sorted(ids))
        elif body.bins and body.bin is None:
            # Count and identify the same rows, even if a second user is changing the catalogue.
            counts = {}

            def counted_ids():
                for pid, label in db.execute(f"SELECT p.id,p.label FROM photos p{sql} ORDER BY p.id", args):
                    key = label or ""
                    counts[key] = counts.get(key, 0) + 1
                    yield pid

            revision = selection_revision(counted_ids())
            matched = sum(counts.values())
        else:
            matched = db.execute(f"SELECT count(*) FROM photos p{sql}", args).fetchone()[0]
        if body.bins and counts is None:
            # every column's count, whichever column the page is for
            column_sql, column_args = joined(conditions)
            counts = {label or "": n for label, n in db.execute(
                f"SELECT p.label, count(*) FROM photos p{column_sql} GROUP BY p.label", column_args)}
    items, cursor = [], None
    if body.limit:
        page = photo_pages.page(project, body.cursor, body.limit, None, None, None, None,
                                actor=getattr(request.state, "team_actor", None), where=clauses, order=body.order)
        items, cursor = page["items"], page["nextCursor"]
    result = dict(total=total, matched=matched, ids=ids, labels=labels, items=items, nextCursor=cursor,
                  binCounts=counts)
    if revision is not None:
        result["selectionRevision"] = revision
    return result


# ---------------------------------------------------------------- facets


class FacetCount(BaseModel):
    value: str
    count: int


class ImportBatch(BaseModel):
    id: str
    at: Optional[float]
    count: int


class SnapshotChoice(BaseModel):
    id: str
    name: str
    created: float


class CaptureRange(BaseModel):
    first: Optional[str]
    last: Optional[str]


class PersonCount(BaseModel):
    """`value` is the account name the filter takes; `name` is how the screen shows the person."""
    value: str
    name: str
    count: int


class AddedRange(BaseModel):
    first: Optional[float]
    last: Optional[float]


class PhotoFacets(BaseModel):
    total: int
    tags: list[FacetCount]
    untagged: int
    lots: list[FacetCount]
    cameras: list[FacetCount]
    missing: dict[str, int]
    taken: CaptureRange
    batches: list[ImportBatch]
    snapshots: list[SnapshotChoice]
    labelStates: dict[str, int] = Field(default_factory=dict)
    added: AddedRange = Field(default_factory=lambda: AddedRange(first=None, last=None))
    reviewers: list[PersonCount] = Field(default_factory=list)
    checkers: list[PersonCount] = Field(default_factory=list)
    assignees: list[PersonCount] = Field(default_factory=list)
    unassigned: int = 0


@router.get("/photo-facets", response_model=PhotoFacets, openapi_extra=policy("read"))
def photo_facets(project_id: str, request: Request):
    """What can be filtered on, with how many photos carry each value (most common first)."""
    project = readable(request)
    with photo_pages.connection(project) as db:
        ensure(db)
        total = db.execute("SELECT count(*) FROM photos").fetchone()[0]
        tags = db.execute(f"""SELECT min(t.tag), count(*) c FROM photo_tags t JOIN photos p USING(id)
                              GROUP BY t.folded ORDER BY c DESC, t.folded LIMIT {FACET_LIMIT}""").fetchall()
        untagged = db.execute("""SELECT count(*) FROM photos p
                                 WHERE NOT EXISTS (SELECT 1 FROM photo_tags t WHERE t.id=p.id)""").fetchone()[0]
        values = {}
        for column in ("lot", "camera"):
            values[column] = db.execute(f"""SELECT min(i.{column}), count(*) c FROM photo_info i JOIN photos p USING(id)
                WHERE i.{column} IS NOT NULL GROUP BY i.{column} COLLATE NOCASE
                ORDER BY c DESC, i.{column} COLLATE NOCASE LIMIT {FACET_LIMIT}""").fetchall()
        present = db.execute("""SELECT count(i.lot), count(i.camera), count(i.taken), min(i.taken), max(i.taken)
                                FROM photo_info i JOIN photos p USING(id)""").fetchone()
        batches = db.execute("""SELECT j.id, json_extract(j.body,'$.finished_ns'), count(p.id)
            FROM jobs j, json_each(j.body,'$.kept') k JOIN photos p ON p.id=k.value
            WHERE json_extract(j.body,'$.kind')='import' GROUP BY j.id
            ORDER BY coalesce(json_extract(j.body,'$.finished_ns'),0) DESC LIMIT 50""").fetchall()
        snapshots = db.execute("SELECT id,name,created FROM snapshots ORDER BY created DESC").fetchall()
        task = project.get("task")
        states = (("unlabeled", "labeled") if task in WHOLE_PHOTO else
                  ("unreviewed", "reviewed", "marked", "empty") if task in ("detection", "segmentation") else ())
        label_states = {}
        if states:
            row = db.execute("SELECT " + ", ".join(f"count(*) FILTER (WHERE {label_state(task, k)})" for k in states)
                             + " FROM photos p").fetchone()
            label_states = dict(zip(states, row))
        added = db.execute("SELECT min(added), max(added) FROM photos").fetchone()
        reviewers = db.execute(f"""SELECT json_extract(p.body,'$.reviewedBy') r, count(*) c FROM photos p
            WHERE r IS NOT NULL AND NOT ({VOUCHED}) GROUP BY r ORDER BY c DESC, r LIMIT {FACET_LIMIT}""").fetchall()
        vouched = db.execute(f"SELECT count(*) FROM photos p WHERE {VOUCHED}").fetchone()[0]
        checkers = db.execute(f"""SELECT json_extract(a.value,'$.secondReviewer') r, count(DISTINCT p.id) c
            FROM meta m, json_each(m.body,'$.labelAgreements') a JOIN photos p ON p.id=json_extract(a.value,'$.photoId')
            WHERE r IS NOT NULL GROUP BY r ORDER BY c DESC, r LIMIT {FACET_LIMIT}""").fetchall()
        ensure_work(db)
        assignees = db.execute(f"""SELECT w.person, count(*) c FROM photo_assign w JOIN photos p USING(id)
            GROUP BY w.person ORDER BY c DESC, w.person LIMIT {FACET_LIMIT}""").fetchall()
        assigned = db.execute("SELECT count(*) FROM photo_assign w JOIN photos p USING(id)").fetchone()[0]
    person = access.person_formatter(request)
    people = lambda rows: [dict(value=v, name=person(v), count=c) for v, c in rows]
    return dict(
        total=total,
        tags=[dict(value=v, count=c) for v, c in tags],
        untagged=untagged,
        lots=[dict(value=v, count=c) for v, c in values["lot"]],
        cameras=[dict(value=v, count=c) for v, c in values["camera"]],
        missing=dict(lot=total - present[0], camera=total - present[1], taken=total - present[2]),
        taken=dict(first=present[3], last=present[4]),
        batches=[dict(id=j, at=(ns / 1e9 if ns else None), count=n) for j, ns, n in batches],
        snapshots=[dict(id=i, name=n, created=c) for i, n, c in snapshots],
        labelStates=label_states,
        added=dict(first=added[0], last=added[1]),
        reviewers=people(reviewers) + ([dict(value=IMPORTED, name="가져온 이름표", count=vouched)] if vouched else []),
        checkers=people(checkers),
        assignees=people(assignees),
        unassigned=total - assigned,
    )


# ---------------------------------------------------------------- selection: summary and bulk edit


class PhotoSelection(OrganizeModel):
    """Either the listed photos or every photo that meets the filter."""
    ids: Optional[list[str]] = Field(default=None, max_length=MAX_SELECTED)
    filter: Optional[PhotoFilter] = None
    selectionRevision: Optional[str] = Field(default=None, pattern=r"^[0-9a-f]{64}$")


def select(db, selection: PhotoSelection, task: Optional[str] = None) -> int:
    """Fill the temporary table `chosen` with existing photo IDs; return how many."""
    db.execute("CREATE TEMP TABLE IF NOT EXISTS chosen(id TEXT PRIMARY KEY) WITHOUT ROWID")
    db.execute("DELETE FROM chosen")
    if (selection.ids is None) == (selection.filter is None):
        raise ApiV2Error(422, "invalid_selection", "사진 목록과 조건 중 하나만 보내십시오.")
    if selection.ids is not None:
        db.execute("CREATE TEMP TABLE IF NOT EXISTS asked(id TEXT PRIMARY KEY) WITHOUT ROWID")
        db.execute("DELETE FROM asked")
        db.executemany("INSERT OR IGNORE INTO asked VALUES(?)",
                       ((i,) for i in selection.ids if isinstance(i, str) and store.PHOTO_ID.fullmatch(i)))
        db.execute("INSERT INTO chosen SELECT a.id FROM asked a JOIN photos p USING(id)")
    else:
        sql, args = joined(where(db, selection.filter, task))
        db.execute(f"INSERT INTO chosen SELECT p.id FROM photos p{sql}", args)
    if selection.selectionRevision is not None:
        check_selection_revision(selection.selectionRevision,
                                 (row[0] for row in db.execute("SELECT id FROM chosen ORDER BY id")))
    return db.execute("SELECT count(*) FROM chosen").fetchone()[0]


INFO_FIELDS = ("lot", "camera", "taken")


def info_snapshot(db, proposed):
    """Compare by photo, even when two values trade places or fall outside the displayed top values."""
    digests = {key: hashlib.sha256() for key in INFO_FIELDS}
    overwritten = 0
    for pid, *values in db.execute("SELECT id,lot,camera,taken FROM chosen LEFT JOIN photo_info USING(id) ORDER BY id"):
        different = False
        for key, value in zip(INFO_FIELDS, values):
            digests[key].update(json.dumps([pid, value]).encode())
            if key in proposed and value is not None and value != proposed[key]:
                different = True
        overwritten += different
    return dict(infoRevisions={k: d.hexdigest() for k, d in digests.items()}, overwritten=overwritten)


class PhotoSelectionSummary(BaseModel):
    assignmentCounts: dict[str, int] = {}
    selectionRevision: Optional[str] = None
    infoRevisions: dict[str, str] = {}
    overwritten: int = 0
    photos: int
    tags: list[FacetCount]
    lots: list[FacetCount]
    cameras: list[FacetCount]
    taken: CaptureRange
    missing: dict[str, int]


class PhotoSelectionBody(OrganizeModel):
    selection: PhotoSelection
    proposed: dict[Literal["lot", "camera", "taken"], Optional[str]] = {}


@router.post("/photo-organize/summary", response_model=PhotoSelectionSummary, openapi_extra=policy("read", PhotoSelectionBody))
def photo_selection_summary(project_id: str, request: Request, body: PhotoSelectionBody):
    """Tags and capture information present on the chosen photos (for the edit dialog)."""
    project = readable(request)
    with photo_pages.connection(project) as db:
        ensure(db)
        n = select(db, body.selection, project.get("task"))
        proposed = {k: parse_taken(v) if k == "taken" else clean_text(v, "LOT" if k == "lot" else "카메라")
                    for k, v in body.proposed.items()}
        snapshot = info_snapshot(db, proposed)
        ensure_work(db)
        snapshot["assignmentCounts"] = dict(db.execute(
            "SELECT person,count(*) FROM photo_assign JOIN chosen USING(id) GROUP BY person"))
        snapshot["selectionRevision"] = selection_revision(row[0] for row in db.execute("SELECT id FROM chosen ORDER BY id"))
        tags = db.execute(f"""SELECT min(t.tag), count(*) c FROM photo_tags t JOIN chosen USING(id)
                              GROUP BY t.folded ORDER BY c DESC, t.folded LIMIT {FACET_LIMIT}""").fetchall()
        values = {}
        for column in ("lot", "camera"):
            values[column] = db.execute(f"""SELECT min(i.{column}), count(*) c FROM photo_info i JOIN chosen USING(id)
                WHERE i.{column} IS NOT NULL GROUP BY i.{column} COLLATE NOCASE ORDER BY c DESC LIMIT 50""").fetchall()
        present = db.execute("""SELECT count(i.lot), count(i.camera), count(i.taken), min(i.taken), max(i.taken)
                                FROM photo_info i JOIN chosen USING(id)""").fetchone()
    return dict(photos=n, **snapshot, tags=[dict(value=v, count=c) for v, c in tags],
                lots=[dict(value=v, count=c) for v, c in values["lot"]],
                cameras=[dict(value=v, count=c) for v, c in values["camera"]],
                taken=dict(first=present[3], last=present[4]),
                missing=dict(lot=n - present[0], camera=n - present[1], taken=n - present[2]))


class PhotoInfoField(OrganizeModel):
    """keep: leave as is; set: write value; clear: remove."""
    mode: Literal["keep", "set", "clear"] = "keep"
    value: Optional[str] = Field(default=None, max_length=100)


class PhotoInfoChange(OrganizeModel):
    expectedInfo: Optional[dict[str, str]] = None
    expectedOverwritten: Optional[int] = Field(default=None, ge=0)
    selection: PhotoSelection
    addTags: list[str] = Field(default_factory=list, max_length=20)
    removeTags: list[str] = Field(default_factory=list, max_length=MAX_TAGS_PER_PHOTO)
    lot: PhotoInfoField = Field(default_factory=PhotoInfoField)
    camera: PhotoInfoField = Field(default_factory=PhotoInfoField)
    taken: PhotoInfoField = Field(default_factory=PhotoInfoField)


class PhotoInfoChanged(BaseModel):
    photos: int


def actor_name(request) -> Optional[str]:
    actor = getattr(request.state, "team_actor", None)
    return actor.get("username") if actor else None


def write_info(db, column, value, who, source):
    db.execute(f"""INSERT INTO photo_info(id,{column},source,changed_by,changed_at) SELECT id,?,?,?,? FROM chosen WHERE 1
                   ON CONFLICT(id) DO UPDATE SET {column}=excluded.{column}, source=excluded.source,
                   changed_by=excluded.changed_by, changed_at=excluded.changed_at""",
               (value, source, who, time.time()))


def add_tags(db, tags):
    for tag, folded in tags:
        db.execute("INSERT OR IGNORE INTO photo_tags SELECT id,?,? FROM chosen", (tag, folded))
    crowded = db.execute(f"""SELECT 1 FROM photo_tags t JOIN chosen USING(id) GROUP BY t.id
                             HAVING count(*) > {MAX_TAGS_PER_PHOTO} LIMIT 1""").fetchone()
    if crowded:
        raise ApiV2Error(422, "too_many_tags", f"사진 한 장에는 태그를 {MAX_TAGS_PER_PHOTO}개까지 붙일 수 있습니다.")


@router.post("/photo-organize/apply", response_model=PhotoInfoChanged, openapi_extra=policy("write", PhotoInfoChange))
def apply_photo_info(project_id: str, request: Request, body: PhotoInfoChange):
    """Add or remove tags and set or clear LOT, camera and capture time on the chosen photos, all or nothing."""
    project = readable(request)
    adding = [clean_tag(t) for t in body.addTags]
    removing = [clean_tag(t)[1] for t in body.removeTags]
    values = {}
    for column, what in (("lot", "LOT"), ("camera", "카메라")):
        change = getattr(body, column)
        if change.mode == "set":
            values[column] = clean_text(change.value, what)
            if values[column] is None:
                raise ApiV2Error(422, "invalid_photo_info", f"{what} 값을 입력하십시오.")
    if body.taken.mode == "set":
        values["taken"] = parse_taken(body.taken.value)
        if values["taken"] is None:
            raise ApiV2Error(422, "invalid_taken", "촬영 일시를 입력하십시오.")
    if not (adding or removing or any(getattr(body, c).mode != "keep" for c in ("lot", "camera", "taken"))):
        raise ApiV2Error(422, "nothing_to_change", "바꿀 내용을 하나 이상 고르십시오.")
    who = actor_name(request)
    with store.project_lock(project), photo_pages.connection(project) as db:
        ensure(db)
        photo_pages.arrange(db, project)
        n = select(db, body.selection, project.get("task"))
        from . import photo_approval
        photo_approval.verify_selected(db, body)
        if not n:
            raise ApiV2Error(422, "no_photos", "조건에 맞는 사진이 없습니다.")
        touched = {key: values.get(key) for key in INFO_FIELDS if getattr(body, key).mode != "keep"}
        if touched and (body.expectedInfo is not None or body.expectedOverwritten is not None):
            current = info_snapshot(db, touched)
            if ((body.expectedInfo is not None and any(body.expectedInfo.get(k) != current["infoRevisions"][k]
                                                      for k in touched))
                    or (body.expectedOverwritten is not None and body.expectedOverwritten != current["overwritten"])):
                raise ApiV2Error(409, "photo_info_changed", "촬영 정보가 바뀌었습니다. 현재 값을 다시 확인하십시오.",
                                 details=current)
        for folded in removing:
            db.execute("DELETE FROM photo_tags WHERE folded=? AND id IN (SELECT id FROM chosen)", (folded,))
        add_tags(db, adding)
        for column in ("lot", "camera", "taken"):
            change = getattr(body, column)
            if change.mode == "set":
                write_info(db, column, values[column], who, "edit")
            elif change.mode == "clear":
                db.execute(f"""UPDATE photo_info SET {column}=NULL, source='edit', changed_by=?, changed_at=?
                               WHERE id IN (SELECT id FROM chosen)""", (who, time.time()))
    return dict(photos=n)


# ---------------------------------------------------------------- CSV


HEADERS = {
    "file": ("파일", "파일이름", "파일명", "사진", "사진이름", "file", "filename", "name", "image"),
    "lot": ("lot", "lot번호", "lotno", "로트", "로트번호"),
    "camera": ("카메라", "camera", "촬영장비"),
    "taken": ("촬영일", "촬영일시", "촬영시각", "taken", "captured", "capturedat", "datetime", "date"),
    "tags": ("태그", "tags", "tag"),
}


def header_key(raw: str) -> Optional[str]:
    key = re.sub(r"[\s_\-.]", "", raw.strip().lstrip("\ufeff")).casefold()
    return next((name for name, aliases in HEADERS.items() if key in aliases), None)


def decode(data: bytes) -> str:
    for encoding in ("utf-8-sig", "cp949"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise ApiV2Error(422, "csv_encoding", "CSV 파일을 UTF-8 또는 CP949로 저장하십시오.")


class PhotoInfoCsvProblem(BaseModel):
    line: int
    name: str
    reason: Literal["not_found", "ambiguous", "invalid_value", "too_many_tags"]


class PhotoInfoCsvResult(BaseModel):
    overwritten: int = 0
    applied: bool
    rows: int
    matched: int
    matchedPhotos: int
    previewToken: str
    columns: list[str]
    problems: list[PhotoInfoCsvProblem]
    problemCount: int


@router.post("/photo-organize/csv", response_model=PhotoInfoCsvResult, openapi_extra=policy("write", upload="file"))
def import_photo_info_csv(project_id: str, request: Request, file: UploadFile = File(...),
                          apply: bool = Query(default=False), previewToken: str | None = Query(default=None)):
    """Read LOT, camera, capture time and tags per photo from a CSV (a header row names the columns). Rows are matched
    on the photo's file name. Without `apply` nothing is written; with it, only matched, valid rows are written."""
    project = readable(request)
    data = file.file.read(MAX_CSV_BYTES + 1)
    if len(data) > MAX_CSV_BYTES:
        raise ApiV2Error(413, "csv_too_large", "CSV 파일은 8 MiB 이하로 나누어 올리십시오.")
    text = decode(data)
    try:
        dialect = csv.Sniffer().sniff(text[:4096].split("\n", 1)[0], delimiters=",;\t")
    except csv.Error:
        dialect = csv.excel
    reader = csv.reader(io.StringIO(text), dialect)
    header = next(reader, None)
    if not header:
        raise ApiV2Error(422, "csv_header", "첫 줄에 열 이름(파일, LOT, 카메라, 촬영일, 태그)을 적으십시오.")
    columns = {}
    for index, name in enumerate(header):
        key = header_key(name)
        if key and key not in columns:
            columns[key] = index
    if "file" not in columns or len(columns) < 2:
        raise ApiV2Error(422, "csv_header", "첫 줄에 '파일' 열과 LOT, 카메라, 촬영일, 태그 중 하나 이상의 열을 적으십시오.")
    who = actor_name(request)
    problems, rows, planned = [], 0, []
    selected = {}
    with store.project_lock(project), photo_pages.connection(project) as db:
        ensure(db)
        names = {}
        for pid, folded, original in db.execute("SELECT id, filename, json_extract(body,'$.name') FROM photos"):
            names.setdefault(folded, set()).add(pid)
            if original and original.casefold() != folded:
                names.setdefault(original.casefold(), set()).add(pid)
        for line, row in enumerate(reader, start=2):
            if not any(cell.strip() for cell in row):
                continue
            rows += 1
            if rows > MAX_CSV_ROWS:
                raise ApiV2Error(413, "csv_too_large", f"CSV 한 파일에는 {MAX_CSV_ROWS:,}줄까지 넣을 수 있습니다.")
            cell = lambda key: row[columns[key]] if key in columns and columns[key] < len(row) else ""
            name = cell("file").strip().replace("\\", "/").rsplit("/", 1)[-1]
            ids = names.get(name.casefold(), set())
            if len(ids) != 1:
                problems.append(dict(line=line, name=name[:200], reason="not_found" if not ids else "ambiguous"))
                continue
            try:
                change = {key: clean_text(cell(key), "LOT" if key == "lot" else "카메라") for key in ("lot", "camera")}
                change["taken"] = parse_taken(cell("taken"))
                tags = [clean_tag(t) for t in re.split(r"[;|]", cell("tags")) if t.strip()]
            except ApiV2Error:
                problems.append(dict(line=line, name=name[:200], reason="invalid_value"))
                continue
            pid = next(iter(ids))
            if pid not in selected:
                selected[pid] = {row[0] for row in db.execute("SELECT folded FROM photo_tags WHERE id=?", (pid,))}
            existing = selected[pid]
            additions = {}
            for tag, folded in tags:
                if folded not in existing:
                    additions.setdefault(folded, tag)
            if len(existing) + len(additions) > MAX_TAGS_PER_PHOTO:
                problems.append(dict(line=line, name=name[:200], reason="too_many_tags"))
                continue
            existing.update(additions)
            planned.append((line, name, pid, change, [(tag, key) for key, tag in additions.items()]))
        before, overwritten = {}, set()
        for _, _, pid, change, _ in planned:
            previous = db.execute("SELECT lot,camera,taken FROM photo_info WHERE id=?", (pid,)).fetchone()
            for key, old in zip(INFO_FIELDS, previous or (None, None, None)):
                if change[key] is not None:
                    before.setdefault(pid, {})[key] = old
                    if old is not None and old != change[key]:
                        overwritten.add(pid)
        token = hashlib.sha256(json.dumps([project_id, planned, before, problems, list(columns)],
                                          ensure_ascii=False).encode()).hexdigest()
        if apply and previewToken != token:
            raise ApiV2Error(409, "csv_preview_changed", "적용할 사진이나 값이 바뀌었습니다. 새 미리보기를 확인하십시오.",
                             details=dict(matched=len(planned), overwritten=len(overwritten)))
        if apply:
            now = time.time()
            for line, name, pid, change, tags in planned:
                for column, value in change.items():
                    if value is not None:
                        db.execute(f"""INSERT INTO photo_info(id,{column},source,changed_by,changed_at)
                            VALUES(?,?,'csv',?,?) ON CONFLICT(id) DO UPDATE SET {column}=excluded.{column},
                            source='csv', changed_by=excluded.changed_by, changed_at=excluded.changed_at""",
                                   (pid, value, who, now))
                for tag, folded in tags:
                    db.execute("INSERT OR IGNORE INTO photo_tags VALUES(?,?,?)", (pid, tag, folded))
            crowded = db.execute(f"""SELECT id FROM photo_tags GROUP BY id
                                     HAVING count(*) > {MAX_TAGS_PER_PHOTO} LIMIT 1""").fetchone()
            if crowded:
                raise ApiV2Error(422, "too_many_tags",
                                 f"사진 한 장에는 태그를 {MAX_TAGS_PER_PHOTO}개까지 붙일 수 있습니다. CSV의 태그를 줄이십시오.")
    return dict(applied=apply, rows=rows, matched=len(planned), matchedPhotos=len({p[2] for p in planned}),
                previewToken=token, overwritten=len(overwritten), columns=sorted(columns, key=columns.get),
                problems=problems[:50], problemCount=len(problems))


# ---------------------------------------------------------------- snapshots


class DataSnapshotBody(OrganizeModel):
    name: str = Field(min_length=1, max_length=60)
    note: Optional[str] = Field(default=None, max_length=500)


class DataSnapshotSummary(BaseModel):
    total: int
    labels: dict[str, int]
    splits: dict[str, int]
    reviewed: Optional[int] = None
    tagged: int
    withLot: int


class DataSnapshotDiff(BaseModel):
    added: int
    removed: int
    changed: int
    infoChanged: int
    unchanged: int


class DataSnapshot(Receipt):
    id: str
    name: str
    note: Optional[str]
    created: float
    author: Optional[str]
    summary: DataSnapshotSummary
    diff: Optional[DataSnapshotDiff] = None


class DataSnapshotList(BaseModel):
    items: list[DataSnapshot]


def snapshot_view(row, request, diff=None):
    sid, name, note, created, author, summary = row
    view = dict(id=sid, name=name, note=note, created=created,
                author=access.person_formatter(request)(author) if author else None, summary=json.loads(summary))
    if diff is not None:
        view["diff"] = diff
    return view


def summarize(db, project, sid) -> dict:
    task = project["task"]
    rows = db.execute("SELECT label, split, tags, lot, annotation FROM snapshot_photos WHERE sid=?", (sid,))
    labels, splits = {}, dict(train=0, val=0, test=0, none=0)
    total = tagged = with_lot = reviewed = 0
    for label, split, tags, lot, annotation in rows:
        total += 1
        splits[split if split in splits else "none"] += 1
        tagged += tags not in (None, "[]")
        with_lot += lot is not None
        state = json.loads(annotation)
        if task in ("detection", "segmentation"):
            reviewed += bool(state[2])
            classes = ({b.get("cls") for b in state[1] or [] if isinstance(b, dict)} if task == "detection"
                       else set((state[3] or {}).keys()) if isinstance(state[3], dict) else set())
            for cls in classes:
                if cls:
                    labels[cls] = labels.get(cls, 0) + 1
        elif label:
            labels[label] = labels.get(label, 0) + 1
    out = dict(total=total, labels=dict(sorted(labels.items(), key=lambda kv: kv[0].casefold())),
               splits=splits, tagged=tagged, withLot=with_lot)
    if task in ("detection", "segmentation"):
        out["reviewed"] = reviewed
    return out


INFO_NOW = f"json_array(json({TAGS_OF}), i.lot, i.camera, i.taken)"
INFO_THEN = "json_array(json(coalesce(s.tags,'[]')), s.lot, s.camera, s.taken)"
INFO_ONLY = f"s.annotation IS {ANNOTATION} AND {INFO_THEN} IS NOT {INFO_NOW}"


def compare(db, sid) -> dict:
    added = db.execute("""SELECT count(*) FROM photos p WHERE NOT EXISTS
                          (SELECT 1 FROM snapshot_photos s WHERE s.sid=? AND s.id=p.id)""", (sid,)).fetchone()[0]
    removed, changed, info, same = db.execute(f"""SELECT
            count(*) FILTER (WHERE p.id IS NULL),
            count(*) FILTER (WHERE p.id IS NOT NULL AND s.annotation IS NOT {ANNOTATION}),
            count(*) FILTER (WHERE p.id IS NOT NULL AND {INFO_ONLY}),
            count(*) FILTER (WHERE p.id IS NOT NULL AND s.annotation IS {ANNOTATION} AND {INFO_THEN} IS {INFO_NOW})
        FROM snapshot_photos s LEFT JOIN photos p ON p.id=s.id LEFT JOIN photo_info i ON i.id=s.id
        WHERE s.sid=?""", (sid,)).fetchone()
    return dict(added=added, removed=removed, changed=changed, infoChanged=info, unchanged=same)


@router.get("/snapshots", response_model=DataSnapshotList, openapi_extra=policy("read"))
def list_snapshots(project_id: str, request: Request):
    project = readable(request)
    with photo_pages.connection(project) as db:
        ensure(db)
        rows = db.execute("SELECT id,name,note,created,author,summary FROM snapshots ORDER BY created DESC").fetchall()
    return dict(items=[snapshot_view(row, request) for row in rows])


@router.post("/snapshots", response_model=DataSnapshot, status_code=201, openapi_extra=policy("write", DataSnapshotBody))
def create_snapshot(project_id: str, request: Request, body: DataSnapshotBody):
    """Freeze the current photo list with labels, boxes, split, tags and capture information under a name."""
    project = readable(request)
    name = " ".join(body.name.split())
    if not name or CONTROL.search(name):
        raise ApiV2Error(422, "invalid_snapshot_name", "시점 이름을 입력하십시오.")
    note = " ".join(body.note.split()) if body.note else None
    from . import one_press
    key = one_press.number(request, "snapshot")
    sid = "s_" + (key[:32] if key else uuid.uuid4().hex)
    with store.project_lock(project), photo_pages.connection(project) as db:
        ensure(db)
        if key and db.execute("SELECT 1 FROM snapshots WHERE id=?", (sid,)).fetchone():
            row = require_snapshot(db, sid)
            one_press.check((row[1], row[2]), (name, note))
            return dict(snapshot_view(row, request, compare(db, sid)), idempotentReplay=True)
        if key:
            one_press.refuse_used(photo_pages.metadata(db)[0], sid)
        if db.execute("SELECT count(*) FROM snapshots").fetchone()[0] >= MAX_SNAPSHOTS:
            raise ApiV2Error(409, "too_many_snapshots",
                             f"저장한 시점은 프로젝트마다 {MAX_SNAPSHOTS}개까지 둘 수 있습니다. 쓰지 않는 시점을 지우십시오.")
        if db.execute("SELECT 1 FROM snapshots WHERE folded=?", (name.casefold(),)).fetchone():
            raise ApiV2Error(409, "snapshot_name_taken", "같은 이름의 시점이 있습니다. 다른 이름을 입력하십시오.")
        if not db.execute("SELECT 1 FROM photos LIMIT 1").fetchone():
            raise ApiV2Error(422, "no_photos", "사진이 없어 자료 시점을 저장할 수 없습니다.")
        photo_pages.arrange(db, project)
        from . import photo_approval
        photo_approval.verify(photo_approval.snapshot, db)
        db.execute(f"""INSERT INTO snapshot_photos SELECT ?, {SNAPSHOT_COLUMNS}
                       FROM photos p LEFT JOIN photo_info i ON i.id=p.id""", (sid,))
        summary = summarize(db, project, sid)
        row = (sid, name, note, time.time(), actor_name(request), json.dumps(summary))
        db.execute("INSERT INTO snapshots VALUES(?,?,?,?,?,?,?)", (*row[:2], name.casefold(), *row[2:]))
    return snapshot_view(row, request, dict(added=0, removed=0, changed=0, infoChanged=0, unchanged=summary["total"]))


@router.get("/snapshots/{snapshot_id}", response_model=DataSnapshot, openapi_extra=policy("read"))
def snapshot_detail(project_id: str, snapshot_id: str, request: Request):
    """One snapshot with how today's photos differ from it."""
    project = readable(request)
    with photo_pages.connection(project) as db:
        ensure(db)
        row = require_snapshot(db, snapshot_id)
        return snapshot_view(row, request, compare(db, snapshot_id))


@router.delete("/snapshots/{snapshot_id}", status_code=204, openapi_extra=policy("destructive"))
def delete_snapshot(project_id: str, snapshot_id: str, request: Request):
    project = readable(request)
    with store.project_lock(project), photo_pages.connection(project) as db:
        ensure(db)
        require_snapshot(db, snapshot_id)
        db.execute("DELETE FROM snapshot_photos WHERE sid=?", (snapshot_id,))
        db.execute("DELETE FROM snapshots WHERE id=?", (snapshot_id,))
        from . import one_press
        meta, _ = photo_pages.metadata(db)
        one_press.use_up(meta, snapshot_id, "시점")
        db.execute("UPDATE meta SET body=? WHERE id=1", (json.dumps(meta),))
    return Response(status_code=204)


def cell(value):
    from .report_files import spreadsheet_text
    return spreadsheet_text(value)


@router.get("/snapshots/{snapshot_id}/export", response_class=Response,
            responses={200: {"content": {"text/csv": {"schema": {"type": "string"}}}}}, openapi_extra=policy("read"))
def export_snapshot(project_id: str, snapshot_id: str, request: Request):
    """The snapshot's photo list as CSV (UTF-8 with BOM), with each photo's state compared with today."""
    project = readable(request)
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(("사진 번호", "파일", "이름표", "나눔", "SHA-256", "태그", "LOT", "카메라", "촬영 일시", "지금과 비교"))
    split_names = dict(train="학습", val="검증", test="시험")
    with photo_pages.connection(project) as db:
        ensure(db)
        sid, name, *_ = require_snapshot(db, snapshot_id)
        rows = db.execute(f"""SELECT s.id, s.file, s.label, s.split, s.digest, s.tags, s.lot, s.camera, s.taken,
                CASE WHEN p.id IS NULL THEN '삭제됨' WHEN s.annotation IS NOT {ANNOTATION} THEN '이름표 바뀜'
                     WHEN {INFO_THEN} IS NOT {INFO_NOW} THEN '태그·정보 바뀜' ELSE '같음' END
            FROM snapshot_photos s LEFT JOIN photos p ON p.id=s.id LEFT JOIN photo_info i ON i.id=s.id
            WHERE s.sid=? ORDER BY s.file COLLATE NOCASE, s.id""", (sid,))
        for pid, file, label, split, digest, tags, lot, camera, taken, state in rows:
            writer.writerow([cell(v) for v in (pid, file, label or "", split_names.get(split, ""), digest,
                                                 "; ".join(json.loads(tags or "[]")), lot or "", camera or "",
                                                 (taken or "").replace("T", " "), state)])
    safe = re.sub(r"[^0-9A-Za-z가-힣_-]+", "_", name).strip("_") or "snapshot"
    from urllib.parse import quote
    headers = {"Content-Disposition": f"attachment; filename=\"snapshot.csv\"; filename*=UTF-8''{quote(safe)}.csv"}
    return Response(out.getvalue().encode("utf-8-sig"), media_type="text/csv", headers=headers)


# Route roles (see access.ROUTES): reading is open to every project role, editing tags and capture information or
# freezing a snapshot needs the label role, deleting a snapshot needs the project manager.
access.ROUTES.update(
    photo_search="read", photo_facets="read", photo_selection_summary="read", list_snapshots="read",
    snapshot_detail="read", export_snapshot="export", apply_photo_info="label", import_photo_info_csv="label",
    create_snapshot="label", delete_snapshot="manage",
)
# Assistant exposure (see backend/assistant/route_policy.py): deleting a snapshot needs the approval card; the CSV is
# previewed and applied by the person on screen.
from backend.assistant import route_policy  # noqa: E402

route_policy.APPROVAL_FIELDS["delete_snapshot"] = ("project_id", "snapshot_id")
route_policy.EXCLUSIONS["import_photo_info_csv"] = "사진 정보 CSV는 작업자가 화면에서 미리 보고 직접 적용합니다."
