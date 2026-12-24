"""The rotation of backups deletes only what is on record, and only while a whole one stays (P2, DR10, DR11)."""
from datetime import datetime, timezone
import gzip
import io
import json
import os
import random
import tarfile

import pytest

from backend import backup_rotation, backup_schedule, team_restore
from backend.api.v2 import operations_status, server_setup

NOW = datetime(2026, 12, 24, tzinfo=timezone.utc)


def archive(path):
    data = random.Random(path.name).randbytes(65536)
    with tarfile.open(path, "w:gz") as tar:
        item = tarfile.TarInfo("photo")
        item.size = len(data)
        tar.addfile(tarfile.TarInfo("first"))
        tar.addfile(item, io.BytesIO(data))
    return path


def damage(path):
    """The first member still opens and the size is the recorded one."""
    with path.open("r+b") as stream:
        stream.seek(-4096, os.SEEK_END)
        stream.write(bytes(4096))
    with pytest.raises(Exception):
        gzip.decompress(path.read_bytes())


class Kind:
    """The archives of one folder, the oldest first, each on record as a success."""

    def __init__(self, root, kind):
        self.root, self.kind = root, kind
        folder = root / "backups" / "scheduled"
        folder.mkdir(parents=True)
        self.folder = folder if kind == "scheduled" else folder.parent
        name = "2026120{}T010000000000000Z.tar.gz" if kind == "scheduled" else "2026120{}T010000Z-aaaaaaaaaaaa-copy.tar.gz"
        self.paths = [archive(self.folder / name.format(day)) for day in range(1, 6)]
        for path in self.paths:
            self.record(path)

    def record(self, path):
        with path.open("rb") as stream:
            import hashlib
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
        team_restore.record_backup(self.root, dict(result="succeeded", kind=self.kind, archive=path.name,
                                                   sizeBytes=path.stat().st_size, archiveSha256=digest))

    def rotate(self):
        """Three stay."""
        return [path.name for path in backup_schedule.rotate(self.root, 3, None, now=NOW)]

    def view(self):
        return server_setup.backup_files(self.root)


@pytest.fixture(params=["scheduled", "upgrade"])
def kind(tmp_path, request):
    return Kind(tmp_path, request.param)


def test_what_is_beyond_the_number_goes_when_one_that_stays_is_whole(kind):
    assert sorted(kind.rotate()) == [path.name for path in kind.paths[:2]]
    assert not backup_schedule.unread_backups(kind.root)


def test_a_file_without_a_record_is_never_deleted_and_is_named(kind):
    stranger = kind.folder / kind.paths[0].name.replace("20261201", "20261130")
    archive(stranger)
    empty = kind.folder / kind.paths[0].name.replace("20261201", "20261129")
    empty.touch()
    assert sorted(kind.rotate()) == [path.name for path in kind.paths[:2]]
    assert stranger.is_file() and empty.is_file()
    named = [(file.name, file.folder, file.bytes) for file in kind.view().withoutRecord]
    folder = kind.folder.relative_to(kind.root).as_posix()
    assert named == [(empty.name, folder, 0), (stranger.name, folder, stranger.stat().st_size)]


def test_a_damaged_one_is_put_on_record_and_no_longer_counts(kind):
    newest = kind.paths[-1]
    damage(newest)
    assert kind.rotate() == [kind.paths[0].name], "four are left: three whole ones and the damaged one"
    file, = kind.view().damaged
    assert file.name == newest.name and backup_schedule.unread_backups(kind.root)
    assert "backups_unreadable" in operations_status.storage_issues(kind.root, NOW.timestamp())
    # Nothing is deleted for it later either, and a file that was put right counts again.
    assert not kind.rotate()
    archive(newest)
    assert not kind.view().damaged and not backup_schedule.unread_backups(kind.root)


def truncate(path):
    """It does not even open."""
    with path.open("r+b") as stream:
        stream.truncate(8)


def test_one_that_no_longer_opens_is_put_on_record_too(kind):
    newest = kind.paths[-1]
    truncate(newest)
    assert kind.rotate() == [kind.paths[0].name]
    assert [file.name for file in kind.view().damaged] == [newest.name]
    assert "backups_unreadable" in operations_status.storage_issues(kind.root, NOW.timestamp())
    assert not kind.rotate() and [file.name for file in kind.view().damaged] == [newest.name]


def test_when_none_opens_nothing_goes_and_all_are_named(kind):
    for path in kind.paths:
        truncate(path)
    assert not kind.rotate() and all(path.is_file() for path in kind.paths)
    assert [file.name for file in kind.view().damaged] == [path.name for path in kind.paths]
    assert "backups_unreadable" in operations_status.storage_issues(kind.root, NOW.timestamp())


def test_while_none_that_stays_is_whole_nothing_goes(kind):
    for path in kind.paths[1:]:
        damage(path)
    assert not kind.rotate() and all(path.is_file() for path in kind.paths)
    assert len(kind.view().damaged) >= 2 and backup_schedule.unread_backups(kind.root)


def test_a_file_with_other_content_is_not_the_backup_on_record(kind):
    """It is a whole archive, and its value is not the recorded one."""
    newest, backups = kind.paths[-1], kind.root / "backups"
    archive(newest.with_name("other")).replace(newest)
    for path in backups / "history.json", backups / backup_rotation.BACKUP_STATUS:   # an early record names no size
        if not path.exists():
            continue
        value = json.loads(path.read_text())
        for row in value if isinstance(value, list) else [value]:
            row.pop("sizeBytes", None)
        path.write_text(json.dumps(value))
    kind.rotate()
    assert [file.name for file in kind.view().damaged] == [newest.name]
