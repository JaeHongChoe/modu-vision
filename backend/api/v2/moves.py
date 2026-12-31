"""Recover interrupted filesystem moves using the committed catalogue as the decision record."""

import contextvars
import json
import os
from contextlib import contextmanager

from . import read_form, store

# The journal of the request that is moving photo files right now (single-photo saves; see ``journaled``).
_ACTIVE = contextvars.ContextVar("photo_move_journal", default=None)


def journal(project):
    return store.v2_dir(project) / "pending-move.json"


def recover(project):
    path = journal(project)
    if not path.exists():
        return
    with store.project_lock(project):
        if not path.exists():
            return
        # The files of a cut-off change may lie in either place until it is settled.
        read_form.require_write()
        root = store.v2_dir(project)
        entries = json.loads(path.read_text(encoding="utf-8"))
        if entries and entries[0][3:] == ["purge"]:
            _finish_purge(project, entries)
            path.unlink()
            return
        state = store.read_state(project)
        for entry in entries:
            pid, before, after = entry[:3]
            src, dest = root / before, root / after
            if entry[3:] == ["delete"]:
                if pid not in state["photos"]:
                    _finish_delete(project, before, after)  # committed: the file goes now
                continue  # not committed: the file was never touched
            if entry[3:] == ["restore"]:  # out of the excluded folder: committed once the photo is listed again
                if pid not in state["photos"] and dest.exists() and not src.exists():
                    src.parent.mkdir(exist_ok=True)
                    os.replace(dest, src)
                    _remove_empty(project, dest.parent)
                continue
            if entry[3:] == ["exclude"] and pid not in state["photos"]:
                _remove_empty(project, src.parent)  # committed: its label folder may be empty now
                continue
            if pid not in state["photos"]:
                continue
            wanted = store.photo_path(project, state["photos"][pid])
            if wanted == src and dest.exists():
                src.parent.mkdir(exist_ok=True)
                os.replace(dest, src)
            _remove_empty(project, (src if wanted == dest else dest).parent)
        store.write_split_manifest(project, state)
        path.unlink()


@contextmanager
def journaled(project):
    """Journal the photo file changes ``store.move_photo`` and ``store.delete_photo`` make inside the block.

    A single-photo save moved the file first and committed the catalogue after; a delete removed the file before
    the catalogue commit. A power cut between the two left a catalogue row pointing at a file that had moved or
    gone. Inside this block every move is written to the same journal the bulk move uses before the file moves, and
    every delete is written there and carried out only after the block (which holds the catalogue commit) has
    finished. The journal is removed after that; if the block fails, or the process dies, the next request puts
    every file where the committed catalogue says it is. Hold the project lock around the block.
    """
    entries = []
    token = _ACTIVE.set((project, entries))
    try:
        yield
    except BaseException:
        _ACTIVE.reset(token)
        if entries:
            recover(project)
        raise
    _ACTIVE.reset(token)
    for entry in entries:
        if entry[3:] == ("delete",):
            _finish_delete(project, entry[1], entry[2])
    if entries:
        journal(project).unlink(missing_ok=True)


@contextmanager
def deletion_plan(project):
    """Only defer_delete is allowed here. It touches no files until after catalogue commit."""
    active = _ACTIVE.get()
    if active is None or active[0] is not project or active[1]:
        raise RuntimeError("start the deletion plan in a fresh journal")
    entries = active[1]
    token = _ACTIVE.set((project, entries, set()))
    try:
        yield
        if entries:
            _write(project, entries)
    finally:
        _ACTIVE.reset(token)


def _journal(project, entry):
    active = _ACTIVE.get()
    if active is None or active[0] is not project:
        raise RuntimeError("photo files change only inside moves.journaled(project)")
    if len(active) == 3:
        if entry[3:] != ("delete",):
            raise RuntimeError("only deferred deletions can share a plan")
        active[2].add(entry[1])
        active[1].append(entry)
        return
    active[1].append(entry)
    _write(project, active[1])


def _write(project, entries):
    path = journal(project)
    tmp = path.with_suffix(".tmp")
    with tmp.open("w", encoding="utf-8") as stream:
        json.dump(entries, stream)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(tmp, path)


def record(project, pid, source, target):
    """Write one planned move to the journal before the file moves (called by ``store.move_photo``)."""
    root = store.v2_dir(project)
    _journal(project, (pid, str(source.relative_to(root)), str(target.relative_to(root))))


def record_exclusion(project, pid, source, target, restoring=False):
    """Journal a photo file moving into (or, when ``restoring``, out of) the excluded folder before it moves."""
    root = store.v2_dir(project)
    _journal(project, (pid, str(source.relative_to(root)), str(target.relative_to(root)),
                       "restore" if restoring else "exclude"))


def record_exclusions(project, entries, restoring=False):
    """``record_exclusion`` for ``(photo, source, target)`` of a whole request, written once before the first file moves."""
    active, root = _ACTIVE.get(), store.v2_dir(project)
    if active is None or active[0] is not project or len(active) == 3:
        raise RuntimeError("photo files change only inside moves.journaled(project)")
    if entries:
        active[1].extend((pid, str(source.relative_to(root)), str(target.relative_to(root)), "restore" if restoring else "exclude")
                         for pid, source, target in entries)
        _write(project, active[1])


def defer_delete(project, pid, source, retired=None):
    """Plan the removal of a deleted photo's file (or its move to ``retired``) for after the catalogue commit."""
    root = store.v2_dir(project)
    _journal(project, (pid, str(source.relative_to(root)), str(retired.relative_to(root)) if retired else "",
                       "delete"))


def deleting(project, path):
    """Whether ``path`` is the file of a photo deleted earlier in the current block (still on disk until it ends)."""
    active = _ACTIVE.get()
    if active is None or active[0] is not project:
        return False
    relative = str(path.relative_to(store.v2_dir(project)))
    if len(active) == 3:
        return relative in active[2]
    return any(entry[3:] == ("delete",) and entry[1] == relative for entry in active[1])


def _finish_delete(project, before, after):
    root = store.v2_dir(project)
    source = root / before
    if source.is_file():
        if after:
            (root / after).parent.mkdir(exist_ok=True)
            os.replace(source, root / after)
        else:
            source.unlink()
    _remove_empty(project, source.parent)


def _remove_empty(project, folder):
    if (
        folder not in (store.photos_dir(project), store.unlabeled_dir(project))
        and folder.exists()
    ):
        with os.scandir(folder) as entries:
            if next(entries, None) is None:
                folder.rmdir()


def apply(project, state, selected, label, *, keep_old_labels=True):
    root = store.v2_dir(project)
    folder = (
        store.photos_dir(project) / store.class_folder(label) if label else store.unlabeled_dir(project)
    )
    taken = store.names_in(folder) if folder.exists() else set()
    if hasattr(state["photos"], "load"):
        state["photos"].load(selected)
    plan = []
    for pid in selected:
        p = state["photos"][pid]
        if p["label"] == label:
            continue
        if keep_old_labels and p["label"] and p["label"] not in state.setdefault("labels", []):
            state["labels"].append(p["label"])
        src = store.photo_path(project, p)
        name = store.free_file_name(folder, p["file"], taken)
        plan.append(
            (pid, str(src.relative_to(root)), str((folder / name).relative_to(root)))
        )
        p.update(label=label, file=name, storageFolder=store.class_folder(label) if label else None)
        if label is None:
            p["split"] = None
    if not plan:
        store.write_state(project, state)
        return
    path = journal(project)
    tmp = path.with_suffix(".tmp")
    with tmp.open("w", encoding="utf-8") as stream:
        json.dump(plan, stream)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(tmp, path)
    try:
        folder.mkdir(exist_ok=True)
        sources = set()
        for _, before, after in plan:
            src = root / before
            os.replace(src, root / after)
            sources.add(src.parent)
        for source in sources:
            _remove_empty(project, source)
        from .routes import _assign

        _assign(project, state)
        store.write_split_manifest(project, state)
        store.write_state(project, state)
        path.unlink()
    except BaseException:
        recover(project)
        raise


def check_selected(photos, ids, revisions, *, excluded=False):
    if revisions is None:
        return
    from .errors import ApiV2Error
    current = {pid: photos[pid].get("revision", 0) if pid in photos else None for pid in ids}
    changed = {pid: rev for pid, rev in current.items() if rev is None or revisions.get(pid) != rev}
    if changed:
        raise ApiV2Error(409, "exclusion_changed" if excluded else "photo_selection_changed",
                         "제외한 사진이 달라졌으니 제외함을 다시 확인하십시오." if excluded else
                         "선택한 사진이 달라졌으니 목록을 다시 확인하십시오.", details={"revisions": changed})


def _finish_purge(project, entries):
    """An absent file commits its own deletion. A file still on disk keeps its row."""
    from . import photo_pages
    root = store.v2_dir(project)
    removed = []
    for pid, before, _, _ in entries:
        try:
            (root / before).lstat()
        except FileNotFoundError:
            removed.append((pid,))
    with photo_pages.connection(project) as db:
        db.executemany("DELETE FROM excluded_photos WHERE id=?", removed)


def purge(project, files):
    """Under the project lock persist every intent before unlinking any excluded file."""
    from .errors import ApiV2Error
    root = store.v2_dir(project)
    entries = [(pid, str(path.relative_to(root)), "", "purge") for pid, path in files.items()]
    _write(project, entries)
    try:
        for path in files.values():
            path.unlink(missing_ok=True)
    except OSError as exc:
        raise ApiV2Error(503, "excluded_file_busy",
                         "지우지 못한 사진은 제외함에 남아 있으니 목록을 확인한 뒤 다시 시도하십시오.") from exc
    finally:
        _finish_purge(project, entries)
        journal(project).unlink(missing_ok=True)
