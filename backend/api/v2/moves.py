"""Recover interrupted filesystem moves using the committed catalogue as the decision record."""

import json
import os

from . import store


def journal(project):
    return store.v2_dir(project) / "pending-move.json"


def recover(project):
    path = journal(project)
    if not path.exists():
        return
    with store.project_lock(project):
        if not path.exists():
            return
        root = store.v2_dir(project)
        state = store.read_state(project)
        for pid, before, after in json.loads(path.read_text(encoding="utf-8")):
            src, dest = root / before, root / after
            wanted = store.photo_path(project, state["photos"][pid])
            if wanted == src and dest.exists():
                src.parent.mkdir(exist_ok=True)
                os.replace(dest, src)
            _remove_empty(project, (src if wanted == dest else dest).parent)
        store.write_split_manifest(project, state)
        path.unlink()


def _remove_empty(project, folder):
    if (
        folder not in (store.photos_dir(project), store.unlabeled_dir(project))
        and folder.exists()
        and not any(folder.iterdir())
    ):
        folder.rmdir()


def apply(project, state, selected, label, *, keep_old_labels=True):
    root = store.v2_dir(project)
    folder = (
        store.photos_dir(project) / store.class_folder(label) if label else store.unlabeled_dir(project)
    )
    taken = {p.name.casefold() for p in folder.iterdir()} if folder.exists() else set()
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
        for _, before, after in plan:
            src = root / before
            os.replace(src, root / after)
            _remove_empty(project, src.parent)
        from .routes import _assign

        _assign(project, state)
        store.write_split_manifest(project, state)
        store.write_state(project, state)
        path.unlink()
    except BaseException:
        recover(project)
        raise
