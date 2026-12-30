"""Publish the staged files of a v2 receipt and undo interrupted publications."""

import json
import os
import shutil
import uuid

from . import photo_pages, read_form, store

_INSTANCE = uuid.uuid4().hex


class BatchFiles:
    def __init__(self, project, jid):
        self.project = project
        self.root = store.v2_dir(project)
        self.stage = self.root / ".uploads" / f"{_INSTANCE}-{jid}"
        self.stage.mkdir(parents=True)
        self.targets = []
        self.published = []
        self.originals = {}

    def add(self, path, data):
        target = self.stage / str(len(self.targets))
        target.write_bytes(data)
        self.targets.append(path.relative_to(self.root))

    def original(self, digest, data):
        """Stage a separate inode for verified upload bytes, exactly once per digest."""
        from .model_manifests import object_path

        dest = object_path(self.project, digest)
        if digest in self.originals or dest.exists():
            return
        dest.parent.mkdir(parents=True, exist_ok=True)
        self.originals[digest] = self.stage / str(len(self.targets))
        self.add(dest, data)

    def publish(self):
        from concurrent.futures import ThreadPoolExecutor
        def sync(path):
            with path.open("rb") as stream:
                os.fsync(stream.fileno())
        if self.originals:
            with ThreadPoolExecutor(max_workers=8) as pool:
                list(pool.map(sync, self.originals.values()))
        manifest = self.stage / "targets.json"
        tmp = self.stage / "targets.tmp"
        with tmp.open("w", encoding="utf-8") as stream:
            json.dump([str(p) for p in self.targets], stream)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(tmp, manifest)
        for i, relative in enumerate(self.targets):
            dest = self.root / relative
            dest.parent.mkdir(exist_ok=True)
            os.replace(self.stage / str(i), dest)
            self.published.append(dest)

    def rollback(self):
        for dest in self.published:
            _discard(self.project, dest)

    def close(self):
        shutil.rmtree(self.stage, ignore_errors=True)


def _discard(project, path):
    path.unlink(missing_ok=True)
    folder = path.parent
    if (
        folder not in (store.photos_dir(project), store.unlabeled_dir(project))
        and folder.exists()
        and not any(folder.iterdir())
    ):
        folder.rmdir()


def recover(project):
    if read_form.active():
        return
    root = store.v2_dir(project)
    folder = root / ".uploads"
    if not folder.is_dir():
        return
    for stage in folder.iterdir():
        owner, _, jid = stage.name.partition("-")
        if owner == _INSTANCE:
            continue
        with store.project_lock(project), photo_pages.connection(project) as db:
            manifest = stage / "targets.json"
            if (
                manifest.exists()
                and not db.execute("SELECT 1 FROM jobs WHERE id=?", (jid,)).fetchone()
            ):
                for i, relative in enumerate(
                    json.loads(manifest.read_text(encoding="utf-8"))
                ):
                    if not (stage / str(i)).exists():
                        _discard(project, root / relative)
            shutil.rmtree(stage, ignore_errors=True)
