"""A restored decision must match the backup even if the number of records stayed the same."""
from contextlib import closing
import hashlib
import io
import json
import sqlite3
import tarfile

import pytest
from fastapi.testclient import TestClient

from backend import team_restore
from backend.api.v2 import decision_records
from backend.api.v2.server_setup import backup_overview
from backend.main import create_app
from backend.tests.test_api_v2 import create
from backend.tests.test_team_restore_photos import replace_member


@pytest.fixture
def decisions(tmp_path):
    root = tmp_path / "source"
    app = create_app(project_dir=str(root / "projects"))
    with TestClient(app, headers={"X-Vision-Token": app.state.api_token}) as api:
        pid = create(api)
    v2 = next((root / "projects").glob(f"*-{pid}/v2"))
    with decision_records.connection(v2) as db:
        decision_records.save(db, dict(
            decisionId="one", time="2026-06-03T01:01:02+09:00", modelId="a",
            source="run", verdict="재검", initialVerdict="재검", overrideHistory=[],
        ))
        db.execute("insert into mes.hook_actor values (1, 'removed')")
    return root, (v2 / decision_records.FILE).relative_to(root)


def manifest(archive):
    with tarfile.open(archive) as tar:
        return json.loads(tar.extractfile(team_restore.MANIFEST).read())


def test_decision_hash_covers_the_archived_copy_after_reset_and_before_relocation(decisions, tmp_path):
    root, name = decisions
    archive = tmp_path / "clean.tar.gz"
    team_restore.backup(root, archive)
    with tarfile.open(archive) as tar:
        data = tar.extractfile(str(name)).read()
    assert data != (root / name).read_bytes()
    assert manifest(archive)["decision_files"] == {str(name): hashlib.sha256(data).hexdigest()}
    target = tmp_path / "fresh"
    team_restore.restore(target, archive)
    with closing(sqlite3.connect(target / name)) as db:
        assert db.execute("select count(*) from hook_actor").fetchone() == (0,)
        assert json.loads(db.execute("select body from decisions").fetchone()[0])["verdict"] == "재검"


@pytest.mark.parametrize("which", ["verdict", "time", "history", "totals"])
def test_restore_refuses_changed_decisions_even_with_identical_counts(decisions, tmp_path, which):
    root, name = decisions
    archive = tmp_path / "clean.tar.gz"
    team_restore.backup(root, archive)

    def change(raw):
        copy = tmp_path / "copy.sqlite"
        copy.write_bytes(raw)
        with closing(sqlite3.connect(copy)) as db, db:
            if which == "totals":
                assert db.execute("update trend_totals set pass=1, pending=0").rowcount == 1
            elif which == "time":
                assert db.execute("update decisions set at='2026-06-04T03:01:02Z'").rowcount == 1
            else:
                row = json.loads(db.execute("select body from decisions").fetchone()[0])
                if which == "history":
                    row["overrideHistory"] = [{"decision": "OK"}]
                else:
                    row["verdict"] = "합격"
                assert db.execute("update decisions set body=?", (json.dumps(row),)).rowcount == 1
            assert db.execute("select count(*) from decisions").fetchone() == (1,)
        return copy.read_bytes()

    changed = tmp_path / "changed.tar.gz"
    replace_member(archive, changed, name, change)
    target = tmp_path / "fresh"
    with pytest.raises(ValueError, match="결정 기록 파일 SHA-256 불일치"):
        team_restore.restore(target, changed)
    assert not target.exists()
    team_restore.restore(target, archive)
    assert backup_overview(target, True).lastRestore.decisions == 1


def test_an_incomplete_decision_manifest_cannot_be_mistaken_for_an_old_archive(decisions, tmp_path, capsys):
    root, _ = decisions
    archive = tmp_path / "source.tar.gz"
    team_restore.backup(root, archive)
    metadata = manifest(archive)
    del metadata["decision_files"]
    incomplete = tmp_path / "incomplete.tar.gz"
    replace_member(archive, incomplete, team_restore.MANIFEST, lambda _: json.dumps(metadata).encode())
    target = tmp_path / "fresh"
    with pytest.raises(ValueError, match="결정 기록 파일 SHA-256 불일치"):
        team_restore.restore(target, incomplete)
    assert not target.exists()

    del metadata["snapshot_at"]
    old = tmp_path / "old.tar.gz"
    replace_member(archive, old, team_restore.MANIFEST, lambda _: json.dumps(metadata).encode())
    team_restore.restore(target, old)
    assert backup_overview(target, True).lastRestore.decisions == 1
    old_receipt = backup_overview(target, True).lastRestore
    assert old_receipt.archiveSha256 == team_restore.digest(old) and old_receipt.snapshotAt is None
    assert old.name not in old_receipt.model_dump_json()
    assert old_receipt.decisionFilesVerified is False
    assert "결정 기록 파일의 해시 기록이 없습니다" in capsys.readouterr().out


@pytest.mark.parametrize("sidecar", ["-wal", "-journal", "-shm"])
def test_restore_does_not_replay_a_separate_journal_over_a_checked_decision_file(decisions, tmp_path, sidecar):
    root, name = decisions
    archive = tmp_path / "source.tar"
    # Use an uncompressed copy so we can add a member without touching the original.
    original = tmp_path / "original.tar.gz"
    team_restore.backup(root, original)
    with tarfile.open(original) as src, tarfile.open(archive, "w") as dst:
        for item in src:
            dst.addfile(item, src.extractfile(item) if item.isfile() else None)
        marker = tarfile.TarInfo(str(name) + sidecar)
        marker.size = 1
        dst.addfile(marker, io.BytesIO(b"0"))
    target = tmp_path / "fresh"
    with pytest.raises(ValueError, match="결정 기록"):
        team_restore.restore(target, archive)
    assert not target.exists()


@pytest.mark.usefixtures("opened_release")
def test_receipt_identifies_the_archive_actually_used_and_the_latest_first_decision(decisions, tmp_path):
    from datetime import datetime, timezone

    root, name = decisions
    # The later instant has the earlier calendar date. A correction does not move the first decision.
    with decision_records.connection((root / name).parent) as db:
        decision_records.save(db, dict(
            decisionId="two", time="2026-06-02T17:03:11.123456Z", modelId="b", source="api",
            initialVerdict="재검", verdict="불합격", overrideHistory=[{"at": "2026-06-05T10:04:00Z"}],
        ))
    archive = tmp_path / "first.tar.gz"
    begun = datetime.now(timezone.utc)
    row = team_restore.backup(root, archive)
    snapshot = manifest(archive)["snapshot_at"]
    assert begun <= datetime.fromisoformat(snapshot) <= datetime.fromisoformat(row["finishedAt"])
    moved = archive.rename(tmp_path / "선택한 파일.tar.gz")
    target = tmp_path / "fresh"
    team_restore.restore(target, moved)
    team_restore.backup(target, tmp_path / "next.tar.gz")
    report = backup_overview(target, True)
    receipt = report.lastRestore
    assert receipt and receipt.verified and receipt.decisionFilesVerified and not receipt.clockMismatch
    assert receipt.archiveSha256 == hashlib.sha256(moved.read_bytes()).hexdigest() and receipt.snapshotAt == snapshot
    assert moved.name not in receipt.model_dump_json() and archive.name not in receipt.model_dump_json()
    assert str(tmp_path) not in receipt.model_dump_json()
    assert report.history[0].archive == "next.tar.gz"
    assert receipt.decisions == 2 and receipt.undatedDecisions == 0
    assert receipt.latestDecisionAt == "2026-06-02T17:03:11.123456+00:00"
    assert datetime.fromisoformat(receipt.latestDecisionAt) < datetime.fromisoformat(receipt.snapshotAt)


@pytest.mark.usefixtures("opened_release")
def test_an_unreadable_first_time_cannot_create_a_false_latest_decision(decisions, tmp_path):
    root, name = decisions
    with closing(sqlite3.connect(root / name)) as db, db:
        for key, at, body in (
            ("local", "2026-06-02T17:45:05", '{"time": "2026-06-02T17:45:05"}'),
            ("different", "2026-06-02T17:45:05Z", '{"time": "2026-06-02T17:45:06Z"}'),
            ("missing", None, "{}"),
            ("invalid", "2026-06-02T17:45:05Z", '{"time": [1]}'),
            ("offset", "0001-01-01T00:00:00+09:00", '{"time": "0001-01-01T00:00:00+09:00"}'),
        ):
            db.execute("insert into decisions values(?,?,?)", (key, at, body))
    archive = tmp_path / "source.tar.gz"
    team_restore.backup(root, archive)
    target = tmp_path / "fresh"
    team_restore.restore(target, archive)
    receipt = backup_overview(target, True).lastRestore
    assert receipt and receipt.decisionFilesVerified and receipt.decisions == 6
    assert receipt.undatedDecisions == 5 and receipt.latestDecisionAt is None


def test_empty_restore_is_distinct_from_a_receipt_that_did_not_collect_times(tmp_path):
    root = tmp_path / "source"
    (root / "projects").mkdir(parents=True)
    archive = tmp_path / "source.tar.gz"
    team_restore.backup(root, archive)
    target = tmp_path / "fresh"
    team_restore.restore(target, archive)
    receipt = backup_overview(target, True).lastRestore
    assert receipt.decisions == receipt.undatedDecisions == 0 and receipt.latestDecisionAt is None
    assert receipt.snapshotAt and receipt.archiveSha256 == team_restore.digest(archive) and not receipt.clockMismatch
    assert receipt.decisionFilesVerified is True
    path = target / "backups" / team_restore.RESTORE_STATUS
    raw = json.loads(path.read_bytes())
    for key in ("snapshotAt", "archiveSha256", "latestDecisionAt", "undatedDecisions", "decisionFilesVerified"):
        del raw[key]
    path.write_text(json.dumps(raw))
    old = backup_overview(target, True)
    assert old.lastRestore and not old.restoreIncomplete
    assert old.lastRestore.snapshotAt is old.lastRestore.undatedDecisions is old.lastRestore.decisionFilesVerified is None


def test_restore_reports_clock_reversals_but_rejects_impossible_time_and_count_claims(tmp_path):
    folder = tmp_path / "backups"
    folder.mkdir()
    path = folder / team_restore.RESTORE_STATUS
    before = "2026-03-04T01:00:00.123455+00:00"
    after = "2026-03-04T01:00:00.123456+00:00"
    base = dict(archiveSha256="a" * 64, projects=1, photos=0, models=0, decisions=1, verified=True,
                modelFiles=0, finishedAt=after, snapshotAt=after, decisionFilesVerified=True,
                latestDecisionAt=before, undatedDecisions=0)
    for row in (dict(base, snapshotAt=before, latestDecisionAt=after), dict(base, finishedAt=before)):
        path.write_text(json.dumps(row))
        receipt = backup_overview(tmp_path, True).lastRestore
        assert receipt and receipt.clockMismatch
    for update in (
        {"latestDecisionAt": None}, {"latestDecisionAt": "2026-03-04"}, {"snapshotAt": "2026-03-04T00:00:00"},
        {"decisions": 0}, {"undatedDecisions": -1}, {"undatedDecisions": 2, "latestDecisionAt": None},
        {"undatedDecisions": 1}, {"undatedDecisions": True}, {"decisionFilesVerified": 1},
        {"verified": False, "modelFiles": None}, {"archiveSha256": "folder/other.tar.gz"},
        {"archiveSha256": "x" * 64}, {"archiveSha256": "0" * 63},
    ):
        path.write_text(json.dumps({**base, **update}))
        view = backup_overview(tmp_path, True)
        assert view.restoreIncomplete and view.lastRestore is None, update


def test_restore_does_not_issue_a_digest_for_a_file_changed_during_extraction(tmp_path, monkeypatch):
    root = tmp_path / "source"
    (root / "projects").mkdir(parents=True)
    archive = tmp_path / "source.tar.gz"
    team_restore.backup(root, archive)
    original = tarfile.TarFile.extractall

    def replace_after_read(*args, **kwargs):
        original(*args, **kwargs)
        with archive.open("ab") as out:
            out.write(b"changed")

    monkeypatch.setattr(tarfile.TarFile, "extractall", replace_after_read)
    target = tmp_path / "fresh"
    with pytest.raises(ValueError, match="복원 중 백업 파일"):
        team_restore.restore(target, archive)
    assert not target.exists()


@pytest.mark.parametrize("invalid", [None, "2026-06-02", "2026-06-02T12:00:30", "0001-01-01T00:00:00+01:00"])
def test_an_invalid_snapshot_time_does_not_publish_a_restore_receipt(tmp_path, invalid):
    root = tmp_path / "source"
    (root / "projects").mkdir(parents=True)
    archive = tmp_path / "source.tar.gz"
    team_restore.backup(root, archive)
    changed = tmp_path / "changed.tar.gz"
    raw = manifest(archive)
    raw["snapshot_at"] = invalid
    replace_member(archive, changed, team_restore.MANIFEST, lambda _: json.dumps(raw).encode())
    target = tmp_path / "fresh"
    with pytest.raises(ValueError, match="백업 기준 시각"):
        team_restore.restore(target, changed)
    assert not target.exists()
