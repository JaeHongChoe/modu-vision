"""Take back a label that was just given: every photo gets its earlier label and its earlier confirmed state.

The client cannot do this with a second move. A move confirms what it stores, so a photo with an imported label that
nobody had checked would come back as checked, and the imported name would be lost. The server therefore remembers what
each move replaced (``remember``), for a day, and puts it back in one catalogue commit (``undo_label_move``): either
all photos named in the answer are restored, or none.

Only the person who gave the label can take it back, and only while the photo is as that move left it. A photo that
was changed since keeps its present label and is named in the answer.
"""
import json
import os
import time

from fastapi import APIRouter, Request
from pydantic import BaseModel, ConfigDict, Field

from backend.assistant.catalogue import policy
from backend.assistant.route_policy import EXCLUSIONS
from . import access, field_learning, legacy_inputs, moves, photo_pages, routes, store
from .label_requests import identity, refuse_label, refuse_open
from .response_models import PhotosMoved

router = APIRouter()
access.ROUTES["undo_label_move"] = access.ROUTES["bulk_move"]
EXCLUSIONS["undo_label_move"] = "되돌리기는 이름표를 붙인 사람이 사진 화면에서 바로 누릅니다."

KEEP_SECONDS = 24 * 3600
FIELDS = ("split", "labelSource", "pendingLabel", "reviewed", "reviewedBy", "reviewedAt")
SCHEMA = """CREATE TABLE IF NOT EXISTS label_undo(
    photo TEXT NOT NULL, after INTEGER NOT NULL, at REAL NOT NULL, actor TEXT NOT NULL, body TEXT NOT NULL,
    PRIMARY KEY(photo, after))"""


class UndoLabelMove(BaseModel):
    """``revisions``: photo id -> the revision the move left, which is one more than the revision it was sent with."""
    model_config = ConfigDict(extra="forbid")
    revisions: dict[str, int] = Field(min_length=1)


class LabelMoveUndone(PhotosMoved):
    """``items`` are the restored photos, ``changedSince`` the ones that keep their present label."""
    changedSince: list[str]


def _actor(request):
    return (getattr(request.state, "team_actor", None) or {}).get("username", "process-token")


def remember(request, project, state, ids, label):
    """Called before a move changes the photos. A move that is refused later leaves rows nobody can use."""
    now, rows = time.time(), []
    for pid in ids:
        photo = state["photos"][pid]
        revision = photo.get("revision", 0)
        before = dict(label=photo.get("label"), file=photo["file"], given=label, revision=revision,
                      renames=len(state.get("labelRenames") or ()),
                      fields={key: photo[key] for key in FIELDS if key in photo})
        rows.append((pid, revision + 1, now, _actor(request), json.dumps(before)))
    with photo_pages.connection(project) as db:
        db.execute(SCHEMA)
        db.execute("DELETE FROM label_undo WHERE at<?", (now - KEEP_SECONDS,))
        db.executemany("INSERT OR REPLACE INTO label_undo VALUES(?,?,?,?,?)", rows)


def _remembered(project, revisions, actor):
    with photo_pages.connection(project) as db:
        db.execute(SCHEMA)
        found = {}
        for pid, after in revisions.items():
            row = db.execute("SELECT body FROM label_undo WHERE photo=? AND after=? AND actor=?",
                             (pid, after, actor)).fetchone()
            if row:
                found[pid] = json.loads(row[0])
        return found


def replaced(project, state, revisions, actor):
    """{photo id: the label it had before the change that ``actor`` made to this revision}, under the names of today."""
    return {pid: _present(state, before["label"], before["renames"])
            for pid, before in _remembered(project, revisions, actor).items()}


def _present(state, name, renames):
    """The name a kind has today, when it was renamed after the move."""
    for old, new in (state.get("labelRenames") or [])[renames:]:
        if name is not None and name == old:
            if new is None:
                return name  # The caller skips a label that is no longer listed.
            name = new
    return name


@router.post("/projects/{project_id}/photos/move/undo", response_model=LabelMoveUndone, response_model_exclude_unset=True,
             summary="이름표 변경 되돌리기", openapi_extra=policy("write", UndoLabelMove))
def undo_label_move(project_id: str, request: Request, body: UndoLabelMove) -> dict:
    project = routes._project(request)
    if project["task"] != "anomaly":
        routes._classification(project)
    with store.project_lock(project):
        routes._refuse_while_busy(request, project, "이름표를 되돌릴", photo_edit=True)
        state = store.read_state(project, few=True)
        names = store.all_labels(state)
        restore = {}
        for pid, before in _remembered(project, body.revisions, _actor(request)).items():
            photo = state["photos"].get(pid)
            earlier = _present(state, before["label"], before["renames"])
            if (photo is None or photo.get("revision", 0) != body.revisions[pid]
                    or photo.get("label") != _present(state, before["given"], before["renames"])
                    or earlier is not None and earlier not in names):
                continue
            access.check_photo_claim(request, state, pid)
            legacy_inputs.require_readable(photo)
            restore[pid] = dict(before, label=earlier)
        refuse_open(state, restore, identity(request))
        for label in {before["label"] for before in restore.values()}:
            # The rule that needs a second person holds for an undo too: a recorded miss does not become good here.
            refuse_label(project, state, [pid for pid, before in restore.items() if before["label"] == label], label,
                         identity(request))
        if restore:
            _restore(project, state, restore)
        duplicates = routes._duplicates(state, list(restore))
        items = [routes._photo_view(project, state, pid, duplicates) for pid in restore]
        if state.get("fieldCandidates"):
            field_learning.leave_out_pending(project, state, items, state["photos"])
        return dict(inputChanges=routes._input_changes(project, state), counts=routes._counts(state, project), items=items,
                    changedSince=[pid for pid in body.revisions if pid not in restore])


def _restore(project, state, restore):
    """Move the files and write the catalogue once, with the journal that the ordinary move uses (``moves.apply``)."""
    root, taken, plan, left = store.v2_dir(project), {}, [], {}
    for pid, before in restore.items():
        photo, label = state["photos"][pid], before["label"]
        left[pid] = photo.get("revision", 0)
        if photo["label"] != label:
            if photo["label"] and photo["label"] not in state.setdefault("labels", []):
                state["labels"].append(photo["label"])  # the kind stays, empty, until it is deleted
            folder = store.photos_dir(project) / store.class_folder(label) if label else store.unlabeled_dir(project)
            if folder not in taken:
                taken[folder] = store.names_in(folder) if folder.exists() else set()
            source = store.photo_path(project, photo)
            name = store.free_file_name(folder, before["file"], taken[folder])
            plan.append((pid, str(source.relative_to(root)), str((folder / name).relative_to(root))))
            photo.update(label=label, file=name, storageFolder=store.class_folder(label) if label else None)
        for key in FIELDS:
            photo.pop(key, None)
        photo.update(before["fields"], revision=left[pid] + 1)
        photo.setdefault("split", None)
    journal = moves.journal(project)
    if plan:
        partial = journal.with_suffix(".tmp")
        with partial.open("w", encoding="utf-8") as stream:
            json.dump(plan, stream)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(partial, journal)
    try:
        for _, before, after in plan:
            source, target = root / before, root / after
            target.parent.mkdir(exist_ok=True)
            os.replace(source, target)
            moves._remove_empty(project, source.parent)
        routes._assign(project, state)
        store.write_split_manifest(project, state)
        store.write_state(project, state)
        journal.unlink(missing_ok=True)
    except BaseException:
        if plan:
            moves.recover(project)
        raise
    with photo_pages.connection(project) as db:
        for pid, before in restore.items():
            db.execute("DELETE FROM label_undo WHERE photo=? AND after=?", (pid, left[pid]))
            # The label given before the one just taken back is the last one again: it can be taken back next.
            db.execute("UPDATE OR REPLACE label_undo SET after=? WHERE photo=? AND after=?",
                       (left[pid] + 1, pid, before["revision"]))
