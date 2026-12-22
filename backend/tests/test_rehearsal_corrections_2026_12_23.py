"""Corrections the trunk build has to carry (docs/rebuild/integration-rehearsal-2026-12-22.md, "재사용 전 바로잡을 것").

A strict xfail is a finding of the independent review of the rehearsal that the seam commit of the named merge closes: the
mark goes, the assertion stays."""
from __future__ import annotations

import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

from PIL import Image
import pytest

from backend import kept_line_photos, upgrade_readiness
from backend.api.v2 import decision_records, explanation_access, field_evidence, field_reviews, store
from backend.tests.test_api_v2 import server  # noqa: F401
from backend.tests.test_crosscheck_explain_2026_12_20 import inspected
from backend.tests.test_explanation_access_2026_12_22 import line_record
from backend.tests.test_review_claude_explain_2026_12_22 import join
from backend.tests.test_team_server import login, team  # noqa: F401

REPO = Path(__file__).resolve().parents[2]


@pytest.mark.parametrize("stored", ["same_file", "other_file"])   # the first is known by its digest, without the photo
def test_a_waiting_line_photo_kept_beside_the_ledger_hides_the_map(team, monkeypatch, stored):  # noqa: F811
    """rc-explain-1 with ft-lineorig-1. The photo is only where ft-lineorig-1 keeps it, not in the ledger."""
    app, owner = team
    owner.headers.update(login(owner, "admin"))
    project, _, root, url = inspected(app.state.core, owner, monkeypatch)
    other = join(app, owner, url.split("/inspections/")[0], "inspector")
    data = (root / "1").read_bytes()
    if stored == "other_file":   # the same picture saved again in another format
        out = io.BytesIO()
        Image.open(io.BytesIO(data)).convert("RGB").save(out, "BMP")
        data = out.getvalue()
    digest = hashlib.sha256(data).hexdigest()
    folder = store.v2_dir(project) / kept_line_photos.FOLDER
    folder.mkdir(exist_ok=True)
    line_record(project, "pending", digest=digest)
    explanation_access._pictures.clear()
    assert other.get(url).json()["available"] is (stored == "other_file")   # known by its digest alone, or by nothing yet
    (folder / digest).write_bytes(data)
    explanation_access._pictures.clear()
    with decision_records.connection(store.v2_dir(project)) as db:
        assert not db.execute("select count(*) from mes.field_images").fetchone()[0]
        assert kept_line_photos.kept_photo(db, digest) == data
    assert other.get(url).json()["reasonCode"] == "second_check" and other.get(url + ".png").status_code == 422
    assert owner.get(url).json()["available"]


class Discrepancy(AssertionError):
    """The finding itself. Any other exception, a KeyError of the set-up included, is a failure of the test."""


@pytest.mark.xfail(strict=True, raises=Discrepancy, reason="4c40667b2 rc-drift-1 and fx-verdict-6")
def test_an_agreement_with_a_revived_decision_is_kept_with_that_decision(tmp_path):
    """One person passes (1), a second agrees, the first rejects (2) and takes that back (3): decision 1 stands again."""
    at = "2026-12-22T00:00:0{}+00:00".format
    entry = dict(event="decision", pid=1, actor="one")
    item = dict(decisionId="run-1", source="run", runId="run", rowId=1, time=at(0), humanVerdict="OK", verdict="합격",
                fieldAssignment=dict(key="rule"), overrideHistory=[
                    dict(entry, revision=1, decision="OK", at=at(1), stands=True),
                    dict(entry, revision=2, decision="NG", at=at(2)),
                    dict(entry, revision=3, event="undo", decision=None, at=at(3))])
    state = dict(secondCheckPercent=100, reviewResults={
        "second/inspection/run-1/1": dict(
            who="two", action="agree", kind="second", source="inspection", id="second/inspection/run-1/1",
            item="second/inspection/run-1/1", run="run", photoId="1", decision="OK", firstReviewer="one", at=at(2))})
    assert decision_records.current_check(item, state) == "agreed"
    with decision_records.connection(tmp_path) as db:
        db.execute("insert into mes.decisions values(?,?,?)", ("run-1", item["time"], json.dumps(item)))
        try:
            field_reviews.update(db, item, state)
        except KeyError as missing:
            if missing.args != ("second/inspection/run-1/3",):
                raise
            raise Discrepancy("the agreement with decision 1 is looked for at the undo") from missing
        kept = json.loads(db.execute("select body from mes.decisions where id='run-1'").fetchone()[0])
    assert (kept["secondOpinion"]["actor"], kept["secondOpinion"]["revision"]) == ("two", 1)
    # Two people with different accounts said good, so the reject that was taken back does not stand.
    assert not field_evidence.defect_stands(kept)


def restored(tmp_path, block, *, secret):
    """Run the restore command of the preparation page on a small installation. Only stopping, starting and unpacking are
    stand-ins. The environment file of the service lies inside the data folder, which no backup contains."""
    checkout, data = tmp_path / "checkout", tmp_path / "data"
    (checkout / ".team-backend/bin").mkdir(parents=True)
    (checkout / "deploy").mkdir()
    (checkout / "backend").mkdir()
    shutil.copy(REPO / "backend/service_environment.py", checkout / "backend")
    python = checkout / ".team-backend/bin/python"
    python.write_text(f'#!/bin/sh\nexec "{sys.executable}" "$@"\n')
    controller, unpack = checkout / "deploy/teamctl", checkout / "deploy/restore"
    controller.write_text("#!/bin/sh\nexit 0\n")
    unpack.write_text('#!/bin/sh\nmkdir -p "$MV_DATA/projects"\n')
    for tool in (python, controller, unpack):
        tool.chmod(0o755)
    (data / "backups").mkdir(parents=True)
    (data / "backups/one.tar.gz").write_bytes(b"archive")
    named = data / "secrets/mail.txt"
    if secret:
        named.parent.mkdir()
        named.write_text("synthetic")
    environment = data / "service.env"
    environment.write_text(f"MODU_SMTP_PASSWORD_FILE={named}\n" if secret else "OTHER=1\n")
    env = {**os.environ, "MV_DATA": str(data), "MV_BACKUP_NAME": "one.tar.gz", "MODU_SERVICE_ENV": str(environment)}
    done = subprocess.run(["bash", "-c", block], cwd=checkout, env=env, text=True, capture_output=True, timeout=60)
    return done, environment.is_file(), named.is_file()


def test_the_restore_command_brings_back_a_secret_file_of_the_data_folder(tmp_path):
    """ft-upgradecmp-1 with au-manual-a. The places are asked for while the data folder is still where they point."""
    done, _, secret = restored(tmp_path, upgrade_readiness.RESTORE, secret=True)
    assert done.returncode == 0 and secret, done.stderr


def test_the_restore_command_would_lose_it_when_it_asked_after_the_move(tmp_path):
    """The power of the test above: the same command with the question moved behind the move."""
    lines = upgrade_readiness.RESTORE.splitlines(keepends=True)
    asked, = (line for line in lines if line.lstrip().startswith("withheld="))
    lines.remove(asked)
    lines.insert(next(n for n, line in enumerate(lines) if line.lstrip().startswith("mv -- ")) + 1, asked)
    done, _, secret = restored(tmp_path, "".join(lines), secret=True)
    assert done.returncode != 0 and not secret


@pytest.mark.xfail(strict=True, raises=Discrepancy, reason="aa4c4b29e ft-upgradecmp-1 and au-manual-a, ft-adminops-1")
def test_the_restore_command_brings_back_the_environment_file_of_the_data_folder(tmp_path):
    done, environment, _ = restored(tmp_path, upgrade_readiness.RESTORE, secret=False)
    assert done.returncode == 0, done.stderr
    if not environment:
        raise Discrepancy("the environment file stayed in the folder that was set aside")
