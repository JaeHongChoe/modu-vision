"""Restore instructions survive an installation change and a cut during packaging."""
from contextlib import closing
import json
import signal
import sqlite3
import subprocess
import sys
import tarfile

import pytest

from backend import team_restore as restore
from backend.api.v2.server_setup import backup_overview
from backend.key_material import private_key


def test_legacy_archive_with_outer_directory_keeps_the_restore_marker_until_verified(tmp_path, monkeypatch):
    old = tmp_path / "old"
    (old / "projects").mkdir(parents=True)
    (old / "sample").write_text("source")
    archive = tmp_path / "old.tar.gz"
    with tarfile.open(archive, "w:gz") as tar:
        tar.add(old, arcname="original")
    target = tmp_path / "fresh"
    original = restore.inventory

    def check_marker(folder):
        assert (folder / restore.INCOMPLETE).is_file()
        return original(folder)

    monkeypatch.setattr(restore, "inventory", check_marker)
    restore.restore(target, archive)
    assert (target / "sample").read_text() == "source"
    assert not (target / restore.INCOMPLETE).exists()
    receipt = backup_overview(target, True).lastRestore
    assert receipt is not None and not receipt.verified and receipt.modelFiles is None
    assert receipt.resetItems is None


def test_a_restore_marker_cannot_be_provided_by_archive_contents(tmp_path):
    old = tmp_path / "old"
    (old / "projects").mkdir(parents=True)
    (old / restore.INCOMPLETE).write_text("partial")
    archive = tmp_path / "old.tar.gz"
    with tarfile.open(archive, "w:gz") as tar:
        tar.add(old, arcname=".")
    target = tmp_path / "fresh"
    with pytest.raises(ValueError):
        restore.restore(target, archive)
    assert not target.exists()


def add_store(root, kind):
    if kind == "service":
        (root / "secrets").mkdir()
        return
    if kind == "assistant":
        target = root / "assistant" / "assistant.sqlite"
        sql = "create table settings(secret text); insert into settings values ('');"
    elif kind == "webhook":
        target = root / "projects" / "test" / "v2" / "line-decisions.sqlite"
        sql = "create table hook(id integer); insert into hook values (1); create table decisions(id integer);"
    else:
        raise AssertionError(kind)
    target.parent.mkdir(parents=True)
    with closing(sqlite3.connect(target)) as db:
        db.executescript(sql)
        db.commit()


@pytest.mark.parametrize("kinds", [(), ("assistant",), ("webhook",), ("assistant", "service", "webhook")])
def test_reset_categories_survive_a_fresh_restore_without_files_or_addresses(tmp_path, capsys, kinds):
    root = tmp_path / "source"
    (root / "projects").mkdir(parents=True)
    for kind in kinds:
        add_store(root, kind)
    archive = tmp_path / "backup.tar.gz"
    restore.backup(root, archive)
    target = tmp_path / "fresh"
    restore.restore(target, archive)
    receipt = backup_overview(target, True).lastRestore
    assert receipt is not None and receipt.verified
    assert receipt.resetItems == list(kinds)
    assert str(root) not in receipt.model_dump_json()
    output = capsys.readouterr().out
    assert ("도우미 키" in output) == ("assistant" in kinds)
    assert ("새 서명 암호" in output) == ("webhook" in kinds)
    assert ("시험 전송" in output) == ("webhook" in kinds)
    assert ("재설정 필요" in output) == bool(kinds)


def test_receipt_from_before_reset_categories_does_not_mean_no_exclusions(tmp_path):
    folder = tmp_path / "backups"
    folder.mkdir()
    (folder / restore.RESTORE_STATUS).write_text(json.dumps(dict(
        verified=True, finishedAt="2026-12-14T00:00:00+00:00", projects=0, models=0, photos=0, decisions=0, modelFiles=0,
    )))
    old = backup_overview(tmp_path, True)
    assert not old.restoreIncomplete and old.lastRestore and old.lastRestore.resetItems is None


def test_interrupted_store_copy_is_removed_by_the_next_backup_of_the_same_installation(tmp_path):
    root = tmp_path / "source"
    (root / "projects").mkdir(parents=True)
    add_store(root, "assistant")
    output = tmp_path / "out"
    output.mkdir()
    preserved = output / "unrelated.sqlite"
    preserved.write_bytes(b"keep")
    archive = output / "backup.tar.gz"
    script = """
import os, signal, sys, tarfile
from pathlib import Path
from backend.team_restore import backup
add = tarfile.TarFile.addfile
def interrupt(self, member, *args, **kwargs):
    if member.name == 'assistant/assistant.sqlite':
        os.kill(os.getpid(), signal.SIGKILL)
    return add(self, member, *args, **kwargs)
tarfile.TarFile.addfile = interrupt
backup(Path(sys.argv[1]), Path(sys.argv[2]))
"""
    stopped = subprocess.run([sys.executable, "-c", script, root, archive], timeout=45)
    assert stopped.returncode == -signal.SIGKILL and not archive.exists()
    assert restore.backup_history(root)[0]["result"] == "unconfirmed"
    restore.backup(root, archive)
    assert set(output.iterdir()) == {archive, preserved}
    assert preserved.read_bytes() == b"keep"
    assert [r["result"] for r in restore.backup_history(root)] == ["succeeded", "unconfirmed"]


@pytest.fixture
def blank_archive(tmp_path):
    old = tmp_path / "old"
    (old / "projects").mkdir(parents=True)
    (old / "cache").mkdir()
    (old / "cache" / "sample").write_text("source")
    archive = tmp_path / "backup.tar.gz"
    restore.backup(old, archive)
    return archive


def test_a_concurrent_restore_cannot_clear_the_first_restore_in_progress(tmp_path, monkeypatch, blank_archive):
    dest = tmp_path / "fresh"
    inventory = restore.inventory
    attempts = []

    def compete(root):
        if root == dest and not attempts:
            attempts.append(root)
            before = root.stat().st_ino
            with pytest.raises(ValueError, match="진행|실행"):
                restore.restore(dest, blank_archive)
            assert root.stat().st_ino == before
            assert (root / restore.INCOMPLETE).is_file()
        return inventory(root)

    monkeypatch.setattr(restore, "inventory", compete)
    restore.restore(dest, blank_archive)
    assert attempts == [dest]
    assert (dest / "cache" / "sample").read_text() == "source"
    assert not (dest / restore.INCOMPLETE).exists()


@pytest.mark.parametrize("case", ["wrong", "link", "copied"])
def test_a_marker_must_belong_to_the_target_before_a_retry_can_remove_it(tmp_path, blank_archive, case):
    dest = tmp_path / "fresh"
    dest.mkdir(mode=0o700)
    kept = dest / "sample"
    kept.write_text("keep")
    marker = dest / restore.INCOMPLETE
    original = tmp_path / "interrupted"
    restore.begin_restore(original)
    if case == "wrong":
        marker.write_text("not an interrupted restore")
    elif case == "link":
        marker.symlink_to(original / restore.INCOMPLETE)
    elif case == "copied":
        marker.write_bytes((original / restore.INCOMPLETE).read_bytes())
    with pytest.raises(ValueError):
        restore.restore(dest, blank_archive)
    assert kept.read_text() == "keep" and marker.exists()
    assert (original / restore.INCOMPLETE).is_file()


def test_restore_never_deletes_a_nearby_directory_based_on_a_name_pattern(tmp_path, blank_archive):
    dest = tmp_path / "fresh[1]"
    unrelated = tmp_path / ".fresh1.restoring-manual"
    unrelated.mkdir()
    kept = unrelated / "sample"
    kept.write_text("keep")
    restore.restore(dest, blank_archive)
    assert kept.read_text() == "keep"
    assert (dest / "cache" / "sample").read_text() == "source"


def test_a_second_power_cut_cannot_leave_a_half_deleted_restore_without_its_marker(tmp_path, blank_archive):
    dest = tmp_path / "fresh"
    restore.begin_restore(dest)
    (dest / "sample").write_text("partial")
    script = """
import os, sys, signal
from pathlib import Path
from backend.team_restore import restore, INCOMPLETE

unlink = os.unlink
def interrupt(path, *args, **kwargs):
    unlink(path, *args, **kwargs)
    if Path(path).name == INCOMPLETE:
        os.kill(os.getpid(), signal.SIGKILL)
os.unlink = interrupt
restore(Path(sys.argv[1]), Path(sys.argv[2]))
"""
    stopped = subprocess.run([sys.executable, "-c", script, dest, blank_archive], timeout=45)
    assert stopped.returncode == -signal.SIGKILL
    assert not dest.exists() or (dest / restore.INCOMPLETE).exists()
    restore.restore(dest, blank_archive)
    assert (dest / "cache" / "sample").read_text() == "source"
    assert not (dest / restore.INCOMPLETE).exists()


def test_a_retry_never_removes_the_archive_inside_its_destination(tmp_path, blank_archive):
    dest = tmp_path / "fresh"
    restore.begin_restore(dest)
    archive = dest / "only-copy.tar.gz"
    blank_archive.rename(archive)
    with pytest.raises(ValueError):
        restore.restore(dest, archive)
    assert archive.is_file() and (dest / restore.INCOMPLETE).is_file()


def test_location_binding_stops_an_empty_copy_before_staging(tmp_path):
    root = tmp_path / "copy"
    (root / "projects").mkdir(parents=True)
    (root / restore.BINDING).write_text(json.dumps({"root": str(tmp_path / "previous")}))
    archive = tmp_path / "copy.tar.gz"
    with pytest.raises(ValueError, match="backend.team_restore migrate"):
        restore.backup(root, archive)
    assert not archive.exists() and not (root / "backups").exists()
    assert restore.old_root(root) == str(tmp_path / "previous")


def test_an_unfinished_restore_is_not_an_installation_to_back_up(tmp_path):
    dest = tmp_path / "fresh"
    restore.begin_restore(dest)
    (dest / "projects").mkdir()
    archive = tmp_path / "partial.tar.gz"
    with pytest.raises(ValueError, match="복원"):
        restore.backup(dest, archive)
    assert not archive.exists()
    assert not (dest / "backups").exists()


def test_a_retry_can_still_recognize_the_previous_restore_marker(tmp_path, blank_archive):
    dest = tmp_path / "fresh"
    dest.mkdir(mode=0o700)
    (dest / restore.INCOMPLETE).write_text("restore in progress\n")
    restore.restore(dest, blank_archive)
    assert (dest / "cache" / "sample").read_text() == "source"
    assert not (dest / restore.INCOMPLETE).exists()


def test_backup_staging_cleanup_does_not_unlink_user_archives_in_the_same_folder(tmp_path):
    import hashlib

    root = tmp_path / "data"
    (root / "projects").mkdir(parents=True)
    prefix = f".backup-{hashlib.sha256(str(root.resolve()).encode()).hexdigest()[:12]}-"
    previous = tmp_path / (prefix + "retained.tar.gz")
    previous.write_bytes(b"keep")
    restore.backup(root, tmp_path / "next.tar.gz")
    assert previous.read_bytes() == b"keep"


@pytest.mark.parametrize("items", [["webhook", "webhook"], ["unknown"]])
def test_the_restore_record_rejects_malformed_categories_instead_of_reporting_a_false_count(tmp_path, items):
    folder = tmp_path / "backups"
    folder.mkdir()
    (folder / restore.RESTORE_STATUS).write_text(json.dumps(dict(
        verified=True, finishedAt="2026-12-14T00:00:00+00:00", projects=0, models=0, photos=0, decisions=0,
        modelFiles=0, resetItems=items,
    )))
    status = backup_overview(tmp_path, True)
    assert status.restoreIncomplete and status.lastRestore is None


def test_backup_refuses_an_unreadable_folder_before_reporting_the_archive_complete(tmp_path, monkeypatch):
    root = tmp_path / "data"
    (root / "projects").mkdir(parents=True)
    (root / "assistant").mkdir()
    archive = tmp_path / "next.tar.gz"
    scan = restore.os.scandir

    def refuse(path):
        if path == str(root / "assistant") or path == root / "assistant":
            raise PermissionError("assistant")
        return scan(path)

    monkeypatch.setattr(restore.os, "scandir", refuse)
    with pytest.raises(PermissionError):
        restore.backup(root, archive)
    assert not archive.exists()
    assert not (root / "backups" / restore.BACKUP_STATUS).exists()


def test_a_backup_cannot_succeed_with_a_link_that_will_fail_its_own_restore_check(tmp_path):
    root = tmp_path / "data"
    (root / "projects").mkdir(parents=True)
    outside = tmp_path / "outside"
    outside.write_text("keep")
    (root / "cache").mkdir()
    (root / "cache" / "linked").symlink_to(outside)
    archive = tmp_path / "next.tar.gz"
    with pytest.raises(ValueError, match="링크"):
        restore.backup(root, archive)
    assert outside.read_text() == "keep" and not archive.exists()


def test_orphaned_sqlite_side_files_of_an_excluded_store_are_never_packed(tmp_path):
    root = tmp_path / "data"
    (root / "projects").mkdir(parents=True)
    (root / "assistant").mkdir()
    for suffix in ("-wal", "-shm", "-journal"):
        (root / "assistant" / ("assistant.sqlite" + suffix)).write_text("stale pages")
    archive = tmp_path / "next.tar.gz"
    restore.backup(root, archive)
    with tarfile.open(archive) as tar:
        assert not any(name.startswith("assistant/assistant.sqlite") for name in tar.getnames())
    target = tmp_path / "new"
    restore.restore(target, archive)
    assert backup_overview(target, True).lastRestore.resetItems == ["assistant"]


def test_an_additional_name_for_a_protected_store_cannot_put_its_original_pages_in_the_archive(tmp_path):
    root = tmp_path / "data"
    (root / "projects").mkdir(parents=True)
    add_store(root, "assistant")
    store = root / "assistant" / "assistant.sqlite"
    (root / "additional.sqlite").hardlink_to(store)
    archive = tmp_path / "next.tar.gz"
    with pytest.raises(ValueError, match="저장소"):
        restore.backup(root, archive)
    assert not archive.exists()
    assert store.exists() and (root / "additional.sqlite").samefile(store)


@pytest.mark.parametrize("suffix", ["archives", "accounts.sqlite"])
def test_matching_a_temporary_filename_does_not_prove_a_file_is_an_interrupted_copy(tmp_path, suffix):
    import hashlib

    root = tmp_path / "source"
    (root / "projects").mkdir(parents=True)
    prefix = f".backup-{hashlib.sha256(str(root.resolve()).encode()).hexdigest()[:12]}-"
    unrelated = tmp_path / (prefix + suffix)
    unrelated.write_bytes(b"keep")
    restore.backup(root, tmp_path / "next.tar.gz")
    assert unrelated.read_bytes() == b"keep"


def test_a_restore_command_cannot_redirect_the_retry_to_another_incomplete_installation(tmp_path, blank_archive):
    import os

    partial = tmp_path / "partial"
    restore.begin_restore(partial)
    (partial / "keep").write_text("keep")
    alias = tmp_path / "different"
    alias.symlink_to(partial, target_is_directory=True)
    result = subprocess.run(
        ["deploy/restore", blank_archive],
        env=dict(os.environ, VISION_AI_PYTHON=sys.executable, MV_DATA=str(alias)),
        text=True, capture_output=True, timeout=45,
    )
    assert result.returncode == 1 and "바로 가기" in result.stderr
    assert (partial / "keep").read_text() == "keep"
    assert (partial / restore.INCOMPLETE).exists()
    assert alias.is_symlink()


def test_a_file_in_the_excluded_folder_cannot_be_included_under_a_second_name(tmp_path):
    root = tmp_path / "source"
    (root / "projects").mkdir(parents=True)
    (root / "secrets").mkdir()
    excluded = root / "secrets" / "fixture"
    excluded.write_bytes(b"omitted")
    (root / "additional").hardlink_to(excluded)
    archive = tmp_path / "new.tar.gz"
    with pytest.raises(ValueError, match="다른 이름"):
        restore.backup(root, archive)
    assert not archive.exists()
    assert (root / "additional").samefile(excluded)


def sample_pem(label=b"PRIVATE KEY", newline=b"\n", body=b"ZmFrZQ=="):
    return newline.join((b"-----BEGIN " + label + b"-----", body, b"-----END " + label + b"-----"))


@pytest.mark.parametrize("label", [b"PRIVATE KEY", b"RSA PRIVATE KEY", b"EC PRIVATE KEY", b"OPENSSH PRIVATE KEY",
                                   b"ENCRYPTED PRIVATE KEY"])
@pytest.mark.parametrize("newline", [b"\n", b"\r\n", b"\\n", b"\\r\\n"])
def test_key_block_can_cross_reads_or_be_embedded_in_a_store(tmp_path, label, newline):
    sample = tmp_path / "store"
    pem = sample_pem(label, newline)
    for offset in (1, 9, pem.index(newline) + 1, len(pem) - 4):
        sample.write_bytes(b"\0" * ((1 << 20) - offset) + pem + b"\0trailer")
        assert private_key(sample)
    sample.write_bytes(sample_pem(label, newline, b"Z" * (2 << 20)))
    assert private_key(sample)


@pytest.mark.parametrize("fragment", [
    b"PRIVATE KEY-----", sample_pem().splitlines()[0], sample_pem().splitlines()[-1],
    sample_pem(body=b""), sample_pem(body=b" \n\t"), sample_pem(newline=b" "),
    sample_pem().replace(b"END PRIVATE", b"END RSA PRIVATE"), sample_pem(b"CERTIFICATE"),
])
def test_key_fragments_are_saved_intact(tmp_path, fragment):
    root = tmp_path / "source"
    (root / "projects").mkdir(parents=True)
    (root / "cache").mkdir()
    (root / "cache" / "note").write_bytes(fragment)
    archive = tmp_path / "backup.tar.gz"
    restore.backup(root, archive)
    with tarfile.open(archive) as tar:
        assert tar.extractfile("cache/note").read() == fragment


def test_large_pem_bundles_are_also_excluded_and_listed_for_restore(tmp_path):
    root = tmp_path / "source"
    (root / "projects").mkdir(parents=True)
    (root / "cache").mkdir()
    # Put one complete synthetic block across a read boundary, another after a large preamble.
    for name, offset in (("bundle", 65530), ("combined.pem", 183922), ("other", 0), ("boundary", (1 << 20) - 17)):
        (root / "cache" / name).write_bytes(b" " * offset + sample_pem() + b"\n" + b" " * 100000)
    (root / "cache" / "notes").write_text("일반 안내" * 18000)
    archive = tmp_path / "backup.tar.gz"
    restore.backup(root, archive)
    with tarfile.open(archive) as tar:
        assert "cache/notes" in tar.getnames()
        assert not set(tar.getnames()).intersection({"cache/bundle", "cache/combined.pem", "cache/other", "cache/boundary"})
    target = tmp_path / "fresh"
    restore.restore(target, archive)
    assert backup_overview(target, True).lastRestore.resetItems == ["tls"]
    assert (target / "cache" / "notes").read_text() == "일반 안내" * 18000


def test_redacted_store_is_preserved_and_a_remaining_key_marker_blocks_publication(tmp_path):
    root = tmp_path / "source"
    (root / "projects").mkdir(parents=True)
    (root / "assistant").mkdir()
    original = root / "assistant" / "assistant.sqlite"
    marker = sample_pem().decode()
    with closing(sqlite3.connect(original)) as db:
        db.executescript("create table local_secret(value);create table notes(body);")
        db.execute("insert into local_secret values(?)", (marker,))
        db.execute("insert into notes values('보관 자료')")
        db.commit()
    archive = tmp_path / "backup.tar.gz"
    restore.backup(root, archive)
    target = tmp_path / "fresh"
    restore.restore(target, archive)
    with closing(sqlite3.connect(target / "assistant" / "assistant.sqlite")) as db:
        assert db.execute("select count(*) from local_secret").fetchone() == (0,)
        assert db.execute("select * from notes").fetchall() == [("보관 자료",)]
    assert backup_overview(target, True).lastRestore.resetItems == ["assistant"]
    with closing(sqlite3.connect(original)) as db:
        db.execute("insert into notes values(?)", (marker,))
        db.commit()
    refused = tmp_path / "refused.tar.gz"
    with pytest.raises(ValueError, match="개인 키") as blocked:
        restore.backup(root, refused)
    assert "assistant/assistant.sqlite" in str(blocked.value) and str(root) not in str(blocked.value)
    assert not refused.exists()
    with closing(sqlite3.connect(original)) as db:
        assert db.execute("select count(*) from notes").fetchone() == (2,)


def test_an_incomplete_scan_does_not_publish_the_unchecked_file(tmp_path, monkeypatch):
    root = tmp_path / "source"
    (root / "projects").mkdir(parents=True)
    sample = root / "cache" / "extra"
    sample.parent.mkdir()
    sample.write_bytes(b"other")
    path_type = type(sample)
    original = path_type.open
    failed = False

    def fail_once(path, *args, **kwargs):
        nonlocal failed
        if path == sample and not failed:
            failed = True
            raise PermissionError("read failed")
        return original(path, *args, **kwargs)

    monkeypatch.setattr(path_type, "open", fail_once)
    archive = tmp_path / "backup.tar.gz"
    with pytest.raises(PermissionError):
        restore.backup(root, archive)
    assert failed and not archive.exists()


@pytest.mark.parametrize("relative", ["projects/flowcharts/example", "weights/example", "cache/records.sqlite"])
def test_protected_data_with_a_key_marker_is_never_silently_dropped(tmp_path, relative):
    root = tmp_path / "source"
    (root / "projects").mkdir(parents=True)
    sample = root / relative
    sample.parent.mkdir(parents=True, exist_ok=True)
    sample.write_bytes(sample_pem())
    archive = tmp_path / "backup.tar.gz"
    with pytest.raises(ValueError, match="개인 키") as blocked:
        restore.backup(root, archive)
    assert relative in str(blocked.value) and str(root) not in str(blocked.value)
    assert sample.exists() and not archive.exists()


@pytest.mark.parametrize("kind", ["assistant", "webhook", "excluded", "nested-exclusion"])
def test_a_directory_link_must_not_let_a_protected_store_enter_the_backup_under_another_name(tmp_path, kind):
    root = tmp_path / "source"
    (root / "projects").mkdir(parents=True)
    if kind in ("assistant", "webhook"):
        add_store(root, kind)
        path = root / ("assistant" if kind == "assistant" else "projects/test/v2")
        dest = path.with_name("alternate")
        path.rename(dest)
        path.symlink_to(dest.name, target_is_directory=True)
    else:
        dest = root / "alternate"
        dest.mkdir()
        (dest / "placeholder").touch()
        path = root / "secrets"
        if kind == "nested-exclusion":
            path.mkdir()
            path = path / "other"
        path.symlink_to(dest, target_is_directory=True)
    out = tmp_path / "data.tar.gz"
    with pytest.raises(ValueError, match="바로 가기"):
        restore.backup(root, out)
    assert not out.exists() and path.is_symlink() and dest.is_dir()
