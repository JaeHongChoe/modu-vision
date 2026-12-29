"""Photo-screen bulk work beyond moving labels: assigning photos to a labeller, and excluding photos (restorable).

Assignment lives in the catalogue's own table `photo_assign` (photo id -> account name). Like tags it is never read by
training, evaluation or inspection; it only tells people whose photos these are, and the photo screen filters on it.
Only a team installation has people to assign to.

Exclusion takes photos out of the project without deleting them. The photo record leaves the project's photo list, so
nothing that reads the project (training, evaluation, counts, label checks, exports) sees it, and the file moves to the
project's `v2/excluded/` folder. Its record (label, split, boxes or mask, who added it) stays in the catalogue table
`excluded_photos`, so restoring puts the same photo, with the same id, split and annotation, back. Tags, capture
information and assignment are keyed by photo id and come back with it. Permanent deletion of an excluded photo is a
separate, confirmed step; deleting a photo directly (routes.delete_photos) stays permanent as before.

Excluding and restoring change what a model is trained on, so they are refused while a training or an import is
running (stricter than direct deletion, which may run next to a training that already froze its input).
"""

from __future__ import annotations

import json
import os
import time
import uuid
from pathlib import Path
from typing import Literal, Optional

from fastapi import APIRouter, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict, Field, model_validator

from backend.assistant.catalogue import policy
from . import access, missed_evidence, moves, photo_approval, photo_pages, photo_tags, store
from .errors import ApiV2Error, not_found
from .original_input import INPUT_GUIDANCE, stored_issue

router = APIRouter(prefix="/projects/{project_id}")

MAX_IDS = photo_tags.MAX_SELECTED
TASKS = ("classification", "anomaly", "detection", "segmentation")

SCHEMA = """
CREATE TABLE IF NOT EXISTS excluded_photos(id TEXT PRIMARY KEY, at REAL NOT NULL, by TEXT, body TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS excluded_order ON excluded_photos(at, id);
CREATE TABLE IF NOT EXISTS photo_assignment_undo(
    id TEXT PRIMARY KEY, revision TEXT NOT NULL, total INTEGER NOT NULL, actor TEXT NOT NULL,
    previous TEXT, assigned TEXT
);
CREATE INDEX IF NOT EXISTS assignment_batch ON photo_assignment_undo(revision);
"""


class WorkModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


def ensure(db) -> None:
    photo_tags.ensure(db)
    photo_tags.ensure_work(db)
    for statement in SCHEMA.split(";"):
        if statement.strip():
            db.execute(statement)


def excluded_dir(project) -> Path:
    return store.v2_dir(project) / "excluded"


def actor(request) -> dict | None:
    return getattr(request.state, "team_actor", None)


def actor_name(request) -> str:
    return (actor(request) or {}).get("username", access.LOCAL_OPERATOR_ID)


def project_of(request) -> dict:
    from .routes import _project
    project = _project(request)
    if project["task"] not in TASKS:
        raise ApiV2Error(422, "unsupported_task", "이 검사 유형의 사진은 여기서 제외할 수 없습니다.")
    return project


def clean_ids(ids) -> list[str]:
    out = list(dict.fromkeys(i for i in ids if isinstance(i, str) and store.PHOTO_ID.fullmatch(i)))
    if not out:
        raise ApiV2Error(422, "no_photos", "사진을 하나 이상 고르십시오.")
    return out


# ---------------------------------------------------------------- assignment


class PhotoAssign(WorkModel):
    expectedAssigned: Optional[int] = Field(default=None, ge=0)
    selection: Optional[photo_tags.PhotoSelection] = None
    # account name of the person; null removes the assignment
    person: Optional[str] = Field(default=None, max_length=200)
    undoRevision: Optional[str] = Field(default=None, pattern=r"^[0-9a-f]{32}$")

    @model_validator(mode="after")
    def one_operation(self):
        if self.undoRevision is not None:
            if self.model_fields_set != {"undoRevision"}:
                raise ValueError("되돌릴 때는 이전 작업 번호만 보내십시오.")
        elif self.selection is None:
            raise ValueError("사진을 선택하십시오.")
        return self


class AssignmentGroup(BaseModel):
    person: Optional[str]
    ids: list[str]


class PhotoAssigned(BaseModel):
    photos: int
    # what each photo was assigned to before, grouped, so the screen can undo
    previous: list[AssignmentGroup]
    undoRevision: Optional[str] = None


class Assignable(BaseModel):
    value: str
    name: str
    role: str


class AssignablePeople(BaseModel):
    people: list[Assignable]


def labellers(request, state) -> list[dict]:
    """Enabled accounts that may label in this project, in name order."""
    accounts = getattr(request.app.state, "team_accounts", None)
    if accounts is None:
        raise ApiV2Error(409, "team_required", "사진 맡기기는 팀 서버에서 쓸 수 있습니다.")
    # the same name the filters and records show ("display (account)"), so a person reads the same everywhere
    format_person = access.person_formatter(request)
    out = []
    for user in accounts.users(enabled_only=True):
        if user.get("disabled"):
            continue
        assigned = access.role(state, user)
        if assigned and "label" in access.allowed_actions(assigned):
            out.append(dict(value=user["username"], name=format_person(user["username"]), role=assigned))
    return sorted(out, key=lambda p: p["name"].casefold())


@router.get("/photo-organize/people", response_model=AssignablePeople, openapi_extra=policy("read"))
def assignable_people(project_id: str, request: Request):
    """People photos can be assigned to: enabled accounts with the label role in this project (team server only)."""
    project = project_of(request)
    return dict(people=labellers(request, store.metadata(project)[0]))


def undo_rows(db, revision: str, who: str, eligible: set[str]):
    """Restore every affected photo together or none, never a later assignment."""
    rows = db.execute("""
        SELECT u.id, u.total, u.previous, u.assigned, a.person, p.digest
        FROM photo_assignment_undo u JOIN photos p ON p.id=u.id
        LEFT JOIN photo_assign a ON a.id=u.id
        WHERE u.revision=? AND u.actor=? ORDER BY u.id
    """, (revision, who)).fetchall()
    if not rows or any(total != len(rows) or expected != current or
                       (previous is not None and previous not in eligible)
                       for _, total, previous, expected, current, _ in rows):
        raise ApiV2Error(409, "assignment_changed",
                         "사진이나 맡김이 달라져 되돌리지 않았습니다. 맡은 사람과 권한을 다시 확인하십시오.")
    return rows


def _undo_assignment(db, revision, who, eligible):
    rows = undo_rows(db, revision, who, eligible)
    photo_approval.verify(photo_approval.undo, rows)
    # The same single-person operation produced every row, including an explicit unassignment.
    at = time.time()
    db.executemany("DELETE FROM photo_assign WHERE id=?", ((pid,) for pid, *_ in rows))
    db.executemany("INSERT INTO photo_assign(id,person,at,by) VALUES(?,?,?,?)",
                   ((pid, previous, at, who) for pid, _, previous, _, _, _ in rows if previous is not None))
    db.execute("DELETE FROM photo_assignment_undo WHERE revision=?", (revision,))
    return dict(photos=len(rows), previous=[dict(person=rows[0][3], ids=[row[0] for row in rows])])


@router.post("/photo-organize/assign", response_model=PhotoAssigned, response_model_exclude_unset=True,
             openapi_extra=policy("write", PhotoAssign))
def assign_photos(project_id: str, request: Request, body: PhotoAssign, prepareUndo: bool = False):
    """Assign photos, clear their assignment, or restore one of this manager's unchanged batches."""
    project = project_of(request)
    who = actor_name(request)
    with store.project_lock(project), photo_pages.connection(project) as db:
        ensure(db)
        state, _ = photo_pages.metadata(db)
        access.require_action(access.role(state, actor(request)), "manage")
        eligible = {p["value"] for p in labellers(request, state)}
        if body.undoRevision is not None:
            return _undo_assignment(db, body.undoRevision, who, eligible)
        if body.person is not None and body.person not in eligible:
            raise ApiV2Error(422, "invalid_person", "이 프로젝트에서 라벨링할 수 있는 사람에게만 맡길 수 있습니다.")
        photo_pages.arrange(db, project)
        n = photo_tags.select(db, body.selection, project["task"])
        photo_approval.verify_selected(db, body)
        if not n:
            raise ApiV2Error(422, "no_photos", "조건에 맞는 사진이 없습니다.")
        groups: dict = {}
        for pid, person in db.execute("""SELECT c.id, w.person FROM chosen c LEFT JOIN photo_assign w USING(id)
                                         ORDER BY c.id"""):
            if person != body.person:
                groups.setdefault(person, []).append(pid)
        result = dict(photos=n, previous=[dict(person=p, ids=ids) for p, ids in groups.items()])
        assigned = sum(len(ids) for person, ids in groups.items() if person is not None)
        if body.expectedAssigned is not None and assigned > body.expectedAssigned:
            raise ApiV2Error(409, "assignment_increased", "이미 맡은 사람이 있는 사진이 늘었습니다. 수량을 다시 확인하십시오.",
                             details=dict(assigned=assigned))
        if not groups:
            return result
        # Keep the previous undo and timestamps for every unchanged member of a mixed batch.
        db.execute("DELETE FROM chosen WHERE (SELECT person FROM photo_assign WHERE id=chosen.id) IS ?", (body.person,))
        db.execute("DELETE FROM photo_assignment_undo WHERE id IN (SELECT id FROM chosen)")
        if prepareUndo and groups:
            revision = uuid.uuid4().hex
            total = sum(map(len, groups.values()))
            db.executemany("INSERT INTO photo_assignment_undo(id,revision,total,actor,previous,assigned) VALUES(?,?,?,?,?,?)",
                           ((pid, revision, total, who, before, body.person)
                            for before, ids in groups.items() for pid in ids))
            result["undoRevision"] = revision
        if body.person is None:
            db.execute("DELETE FROM photo_assign WHERE id IN (SELECT id FROM chosen)")
        else:
            db.execute("""INSERT INTO photo_assign(id,person,at,by) SELECT id,?,?,? FROM chosen WHERE 1
                          ON CONFLICT(id) DO UPDATE SET person=excluded.person, at=excluded.at, by=excluded.by""",
                       (body.person, time.time(), who))
    return result

# ---------------------------------------------------------------- exclusion


class PhotoIds(WorkModel):
    revisions: dict[str, int] | None = None
    ids: list[str] = Field(min_length=1, max_length=MAX_IDS)


class PhotosExcluded(BaseModel):
    revisions: dict[str, int]
    excluded: list[str]


class PhotosRestored(BaseModel):
    restored: list[str]
    # labels (or defect classes) deleted while the photos were excluded, listed again for them
    labelsAdded: list[str]


class ExcludedPhoto(BaseModel):
    revision: int
    id: str
    name: str
    label: Optional[str]
    excludedAt: float
    excludedBy: Optional[str]
    thumbnailUrl: str
    inputIssue: Literal["unsupported_depth", "multiple_frames"] | None = None
    canRestore: bool


class ExcludedPage(BaseModel):
    total: int
    items: list[ExcludedPhoto]
    nextCursor: Optional[str]


class PhotosPurged(BaseModel):
    deleted: list[str]


def stored_name(pid: str, photo: dict) -> str:
    return pid + (Path(photo["file"]).suffix.lower() or ".img")


def commit(project, state, change) -> None:
    """Assign splits, then write the excluded rows and the photo list in one catalogue transaction."""
    from .routes import _assign
    _assign(project, state)
    with photo_pages.connection(project) as db:
        ensure(db)
        change(db)
        photo_pages.replace(db, project, state)
        db.execute("DELETE FROM photo_assignment_undo WHERE id NOT IN (SELECT id FROM photos)")
    store.write_split_manifest(project, state)


def require_quiet(request, project) -> None:
    from .routes import _refuse_while_busy
    _refuse_while_busy(request, project, "사진을 제외하거나 되돌릴")


class ExcludeSelection(photo_tags.PhotoSelection):
    revisions: dict[str, int] | None = None


@router.post("/photos/exclude", response_model=PhotosExcluded, openapi_extra=policy("write", ExcludeSelection))
async def exclude_photos(project_id: str, request: Request, body: ExcludeSelection):
    """Take photos out of the project into its excluded list. They stop counting for training and evaluation and can
    be restored. All or nothing: an unknown photo, one claimed by someone else or one the caller may not remove
    refuses the whole request."""
    project = project_of(request)
    if body.filter is not None and (body.ids is not None or not body.selectionRevision):
        raise ApiV2Error(422, "invalid_selection", "제외할 사진을 다시 검색하고 목록을 확인하십시오.")
    return await run_in_threadpool(_exclude, request, project, body)


def _exclude(request, project, selection):
    from .routes import _approved_state, _photo
    person = actor(request)
    with store.project_lock(project):
        state = _approved_state(request, project, few=True)
        access.require_action(access.role(state, person), "label")
        if selection.filter is None:
            ids = clean_ids(selection.ids or [])
            moves.check_selected(state["photos"], ids, selection.revisions)
            if selection.selectionRevision is not None:
                photo_tags.check_selection_revision(selection.selectionRevision, sorted(ids))
        else:
            # Hold the project lock from the comparison through the journaled move. Never expand
            # a reviewed set to photos uploaded or newly matching in another window.
            with photo_pages.connection(project) as db:
                ensure(db)
                count = photo_tags.select(db, selection, project["task"])
                if count > MAX_IDS:
                    raise ApiV2Error(422, "too_many_photos", f"한 번에 사진 {MAX_IDS:,}장까지 제외할 수 있습니다.")
                ids = clean_ids(row[0] for row in db.execute("SELECT id FROM chosen ORDER BY id"))
        photo_approval.verify(photo_approval.excluded, {pid: state["photos"][pid] for pid in ids if pid in state["photos"]})
        for pid in ids:
            photo = _photo(project, state, pid)
            if not access.can_delete_photo(state, person, photo):
                raise ApiV2Error(403, "forbidden", "본인이 등록한 사진만 제외할 수 있습니다.")
            access.check_photo_claim(request, state, pid)
        require_quiet(request, project)
        from .label_requests import keep_found_misses
        keep_found_misses(project, state, ids)
        folder = excluded_dir(project)
        folder.mkdir(parents=True, exist_ok=True)
        now, who = time.time(), actor_name(request)
        rows, folders, revisions = [], set(), {}
        # Every file move is journaled before it happens; a failure or a power cut before the catalogue commit puts
        # the files back where the committed catalogue says (moves.recover), as for a label save.
        with moves.journaled(project):
            planned = [(pid, source, folder / stored_name(pid, state["photos"][pid])) for pid in ids
                       if (source := store.photo_path(project, state["photos"][pid])).is_file()]
            moves.record_exclusions(project, planned)
            for _, source, target in planned:
                os.replace(source, target)
            for pid in ids:
                photo = state["photos"].pop(pid)
                source = store.photo_path(project, photo)
                # A pending request still refers to this photo. Restoration advances its revision.
                revisions[pid] = photo.get("revision", 0)
                saved = dict(photo, renames=len(state.get("labelRenames") or ()))
                rows.append((pid, now, who, json.dumps(saved)))
                if source.parent not in (store.unlabeled_dir(project), store.photos_dir(project)):
                    folders.add(source.parent)
            if project["task"] == "classification":
                # Same as deletion: a label whose last photo leaves stays listed (empty) until deleted explicitly.
                photos = state["photos"]
                remaining = photos.labels() if hasattr(photos, "labels") else {p["label"] for p in photos.values()}
                listed = state.setdefault("labels", [])
                for label in dict.fromkeys(json.loads(r[3])["label"] for r in rows):
                    if label and label not in remaining and label not in listed:
                        listed.append(label)
            commit(project, state, lambda db: db.executemany(
                "INSERT OR REPLACE INTO excluded_photos VALUES(?,?,?,?)", rows))
        for path in folders:
            # an empty label folder would still be read as a class with no photos
            if path.is_dir() and store.empty(path):
                path.rmdir()
    return dict(excluded=ids, revisions=revisions)


def _restore_record(project, state, photo) -> list[str]:
    """Fit a stored record into today's project. A label or class deleted while the photo was out is listed again
    (never dropped: the annotation comes back whole). Returns the labels or classes listed again."""
    task = project["task"]
    added = []
    from . import label_names
    photo.update(missed_evidence.renamed(state, photo))
    photo.pop("renames", None)
    if task == "classification" and photo.get("label") is not None:
        label = store.canonical_label(state, photo["label"])
        if label not in store.all_labels(state):
            state.setdefault("labels", []).append(label)
            added.append(label)
        photo["label"] = label
        photo["storageFolder"] = store.class_folder(label)
    elif task in ("detection", "segmentation"):
        used = ({b.get("cls") for b in photo.get("boxes") or []} if task == "detection"
                else set(photo.get("maskClasses") or []) | set((photo.get("defectPixels") or {}).keys()))
        classes = state.setdefault("labels", [])
        for cls in sorted(c for c in used if c and c not in classes):
            classes.append(cls)
            added.append(cls)
    label_names.add(project, state, added, source="restore")
    photo["revision"] = photo.get("revision", 0) + 1
    return added


@router.post("/photos/restore", response_model=PhotosRestored, openapi_extra=policy("write", PhotoIds))
async def restore_photos(project_id: str, request: Request, body: PhotoIds):
    """Put excluded photos back with their id, label, split and annotation. A label or defect class deleted in the
    meantime is listed again (and named in the answer) rather than dropping the photo's annotation."""
    project = project_of(request)
    return await run_in_threadpool(_restore, request, project, clean_ids(body.ids), body.revisions)


def _restore(request, project, ids, revisions=None):
    from .routes import _approved_state
    person = actor(request)
    with store.project_lock(project):
        state = _approved_state(request, project, few=True)
        access.require_action(access.role(state, person), "label")
        with photo_pages.connection(project) as db:
            ensure(db)
            marks = ",".join("?" * len(ids))
            found = {pid: json.loads(body) for pid, body in
                     db.execute(f"SELECT id, body FROM excluded_photos WHERE id IN ({marks})", ids)}
        photo_approval.verify(photo_approval.excluded, found)
        moves.check_selected(found, ids, revisions, excluded=True)
        missing = [pid for pid in ids if pid not in found]
        if missing:
            raise not_found("제외한 사진")
        for pid, photo in found.items():
            if pid in state["photos"]:
                raise ApiV2Error(409, "photo_exists", "이미 프로젝트에 있는 사진입니다.")
            if not access.can_delete_photo(state, person, photo):
                raise ApiV2Error(403, "forbidden", "본인이 등록한 사진만 되돌릴 수 있습니다.")
        require_quiet(request, project)
        added: list[str] = []
        names: dict[Path, set] = {}
        from . import label_requests
        waiting = label_requests.standing(state, found)
        with moves.journaled(project):
            planned = []
            for pid in ids:
                photo = found[pid]
                source = excluded_dir(project) / stored_name(pid, photo)
                if issue := stored_issue(source):
                    photo["inputIssue"] = issue
                added += _restore_record(project, state, photo)
                folder = store.photo_path(project, dict(photo, file="x")).parent
                if folder not in names:
                    folder.mkdir(parents=True, exist_ok=True)
                    names[folder] = store.names_in(folder)
                photo["file"] = store.free_file_name(folder, photo["file"], names[folder])
                target = store.photo_path(project, photo)
                if source.is_file():
                    planned.append((pid, source, target))
                state["photos"][pid] = photo
            moves.record_exclusions(project, planned, restoring=True)
            for _, source, target in planned:
                os.replace(source, target)
            label_requests.follow(state, waiting)
            commit(project, state, lambda db: db.execute(
                f"DELETE FROM excluded_photos WHERE id IN ({marks})", ids))
    return dict(restored=ids, labelsAdded=added)


@router.get("/photos/excluded", response_model=ExcludedPage, openapi_extra=policy("read"))
def excluded_photos(project_id: str, request: Request, cursor: Optional[str] = None, limit: int = 60):
    """Excluded photos, most recently excluded first."""
    project = project_of(request)
    if not 1 <= limit <= 500:
        raise ApiV2Error(422, "invalid_request", "limit은 1~500이어야 합니다.")
    after = ()
    if cursor:
        try:
            at, pid = cursor.split("~")
            after = (float.fromhex(at), pid)
        except ValueError:
            raise ApiV2Error(422, "invalid_request", "cursor가 올바르지 않습니다.") from None
    person = actor(request)
    format_person = access.person_formatter(request)
    with photo_pages.connection(project) as db:
        ensure(db)
        state, _ = photo_pages.metadata(db)
        total = db.execute("SELECT count(*) FROM excluded_photos").fetchone()[0]
        rows = db.execute("SELECT id, at, by, body FROM excluded_photos"
                          + (" WHERE (at, id) < (?, ?)" if after else "")
                          + " ORDER BY at DESC, id DESC LIMIT ?", (*after, limit + 1)).fetchall()
    items = []
    for pid, at, by, raw in rows[:limit]:
        photo = json.loads(raw)
        items.append(dict(id=pid, revision=photo.get("revision", 0), name=photo.get("name") or photo["file"], label=photo.get("label"), excludedAt=at,
                          excludedBy=format_person(by) if by else None,
                          inputIssue=photo.get("inputIssue") or stored_issue(excluded_dir(project) / stored_name(pid, photo)),
                          thumbnailUrl=f"/api/v2/projects/{project['id']}/photos/excluded/{pid}/thumbnail",
                          canRestore=access.can_delete_photo(state, person, photo)))
    last = rows[limit - 1] if len(rows) > limit else None
    return dict(total=total, items=items, nextCursor=f"{float(last[1]).hex()}~{last[0]}" if last else None)


@router.get("/photos/excluded/{photo_id}/thumbnail", response_class=Response,
            responses={200: {"content": {"image/jpeg": {}}}}, openapi_extra=policy("read"))
def excluded_thumbnail(project_id: str, photo_id: str, request: Request, size: int = 256):
    from .routes import _cached_jpeg
    project = project_of(request)
    with photo_pages.connection(project) as db:
        ensure(db)
        row = db.execute("SELECT body FROM excluded_photos WHERE id=?", (photo_id,)).fetchone()
    if not row:
        raise not_found("제외한 사진")
    photo = json.loads(row[0])
    path = excluded_dir(project) / stored_name(photo_id, photo)
    if issue := stored_issue(path):
        raise ApiV2Error(422, issue, INPUT_GUIDANCE[issue])
    if not path.is_file():
        raise ApiV2Error(409, "photo_integrity", "원본 사진을 찾을 수 없습니다.")
    edge = max(32, min(size, 1024))
    return Response(_cached_jpeg(str(path), photo.get("sha256", ""), edge), media_type="image/jpeg",
                    headers={"Cache-Control": "private, max-age=3600"})


@router.post("/photos/excluded/delete", response_model=PhotosPurged, openapi_extra=policy("destructive", PhotoIds))
def purge_excluded(project_id: str, request: Request, body: PhotoIds):
    """Delete excluded photos permanently (file and record). This cannot be undone."""
    project = project_of(request)
    ids = clean_ids(body.ids)
    with store.project_lock(project):
        with photo_pages.connection(project) as db:
            ensure(db)
            state, _ = photo_pages.metadata(db)
            access.require_action(access.role(state, actor(request)), "manage")
            marks = ",".join("?" * len(ids))
            found = {pid: json.loads(raw) for pid, raw in
                     db.execute(f"SELECT id, body FROM excluded_photos WHERE id IN ({marks})", ids)}
            photo_approval.verify(photo_approval.excluded, found)
            moves.check_selected(found, ids, body.revisions, excluded=True)
            if len(found) != len(ids):
                raise not_found("제외한 사진")
        moves.purge(project, {pid: excluded_dir(project) / stored_name(pid, photo) for pid, photo in found.items()})
    return dict(deleted=ids)


# Roles: reading is open to every project role; assigning needs the project manager; excluding and restoring need
# the label role plus, per photo, the same right as deleting it; permanent deletion needs the project manager.
access.ROUTES.update(
    assignable_people="read", assign_photos="manage", exclude_photos="label", restore_photos="label",
    excluded_photos="read", excluded_thumbnail="read", purge_excluded="manage",
)
from backend.assistant import route_policy  # noqa: E402

route_policy.APPROVAL_FIELDS["purge_excluded"] = ("project_id",)
