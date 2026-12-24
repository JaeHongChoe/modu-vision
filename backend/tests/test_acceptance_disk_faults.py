"""Acceptance review: a full disk and a file size limit in the middle of the operations that write.

The same scenarios as the power-cut sweeps (import, label saves, training with its checkpoint, designation with
folder inspection and review confirmations that write decision records, and backup) run again, each round with a
write that fails part-way:

* ``full``: the round's work folder is a tmpfs that fills after a seeded random number of bytes between what the
  folder holds before the operations and what they add (ENOSPC, for SQLite and plain files alike, in the listener
  and in the training worker it starts). The product's own free-space reserve would refuse every one of these
  operations before writing (507 disk_nearly_full), so the rounds report a zero reserve: the space runs out after
  that check passed, as when another program fills the disk meanwhile;
* ``fsize``: RLIMIT_FSIZE at a seeded random size from 4 KiB to about 110 MiB (520 MiB for training, whose resumable
  state is one file of about 171 MiB), so a write past that offset fails (EFBIG), inherited by the training worker.

After the failed write, with space back and without a restart, the same listener must still answer the screens'
reads. Then the listener is restarted on what the full volume holds (or on the folder itself) and the scenario's
own check runs: everything acknowledged is still there, nothing claims more than happened, and the next operation
succeeds. Backup must leave no archive under its final name that does not restore, and no history entry for it.

Training and inspection rounds each run a model: in the regular suite their file size limit takes a short sample and
their full disk (whose volume sizing alone trains a few dozen times) is skipped. ``MV_FAULT_FULL=1`` runs both at the
size the acceptance ledger records.
"""
import errno
import os
import time

import pytest

from backend.tests import fault_harness as h
from backend.tests.test_acceptance_kill_backup import Backup
from backend.tests.test_acceptance_kill_import import Imports
from backend.tests.test_acceptance_kill_label import LabelSaves
from backend.tests.test_acceptance_kill_operation import Operation, folders
from backend.tests.test_acceptance_kill_training import Training
from backend.tests.test_team_server import team  # noqa: F401

SEEDS = {"import": 20261220, "label": 20261221, "training": 20261222, "operation": 20261223, "backup": 20261224}


def reads(paths):
    def after_full(self, client, headers, ctx):
        if "folders" in ctx:
            folders(ctx)
        base = f"/api/v2/projects/{ctx['project']}"
        problems = []
        for path in paths:
            response = client.get(base + path, headers=headers)
            if response.status_code != 200:
                problems.append(f"read after the failed write: {path or '/'} answered {response.status_code}")
        return problems
    return after_full


class ImportsOnAFullDisk(Imports):
    after_full = reads(["", "/photos?limit=500", "/photos/counts"])


class LabelSavesOnAFullDisk(LabelSaves):
    after_full = reads(["", "/photos?limit=500", "/photos/counts"])


class TrainingOnAFullDisk(Training):
    # The training's resumable state (model and optimiser) is a single file of about 171 MiB: the file size limits
    # go on to about 520 MiB, so 5 of the 46 let a run finish.
    file_limits = h.FILE_LIMITS + [int(4096 * 1.3 ** k) for k in range(40, 46)]

    def after_full(self, client, headers, ctx):
        """While the disk is full the job's status read answers 507 too (it records how the job ended); once space
        is back the same read must answer and reach an end state."""
        problems = reads(["", "/trainings", "/models", "/photos?limit=500"])(self, client, headers, ctx)
        if "job" in ctx:
            path = f"/api/v2/projects/{ctx['project']}/jobs/{ctx['job']}"
            deadline, response = time.monotonic() + 120, None
            while time.monotonic() < deadline:
                response = client.get(path, headers=headers)
                if response.status_code != 200 or response.json().get("state") in ("done", "failed", "stopped"):
                    break
                time.sleep(0.05)
            if response.status_code != 200 or response.json().get("state") not in ("done", "failed", "stopped"):
                problems.append(f"the training's status after the failed write: {response.status_code} {response.text[:160]}")
        return problems


class OperationOnAFullDisk(Operation):
    after_full = reads(["", "/inspections", "/decisions?limit=100", "/designations", "/operations-status"])


IMPORT, LABEL, TRAINING, OPERATION = (ImportsOnAFullDisk(), LabelSavesOnAFullDisk(), TrainingOnAFullDisk(),
                                      OperationOnAFullDisk())
BACKUP = Backup()

CASES = [("import", "IMPORT", 60, 3600), ("label", "LABEL", 60, 3600), ("training", "TRAINING", 40, 14400),
         ("operation", "OPERATION", 40, 14400), ("backup", "BACKUP", 60, 3600)]


@pytest.mark.parametrize("mode", ["full", "fsize"])
@pytest.mark.parametrize("name,target,points,timeout", CASES, ids=[case[0] for case in CASES])
def test_a_write_that_fails_part_way_keeps_every_record_true(tmp_path, mode, name, target, points, timeout):
    trains = name in ("training", "operation")  # every round trains or inspects with a model
    sampled = trains and not os.environ.get("MV_FAULT_FULL")
    if sampled and mode == "full":
        # Sizing the volume alone runs a few dozen trainings; the ledger records the full run.
        pytest.skip("a full disk during training or inspection runs with MV_FAULT_FULL=1 (about an hour each)")
    summary = h.sweep(tmp_path, f"{__name__}:{target}", points=points, seed=SEEDS[name] + (mode == "fsize"),
                      timeout=timeout, mode=mode, short=(6, 6) if trains else None)
    assert summary["calibration"] == [], summary
    assert summary["violation_rounds"] == 0, summary["violations"]
    if not sampled:
        # The limits must actually bite: some rounds were refused part-way, and the run fits in the largest ones.
        assert summary["refusals"], summary
        assert summary["completed"] >= 1, summary
    if mode == "full" and name in ("import", "label", "operation"):
        # A request that ran out of space answers with the free-space message (507), never a bare server error.
        assert not [refusal for refusal in summary["refusals"] if "Internal Server Error" in refusal], summary



def test_an_administrators_import_that_finds_the_disk_full_is_refused_with_the_free_space_message(team, monkeypatch):
    """The import records its upload receipt first. An administrator counts against no allowance, so there is no
    lease to hand back when that write fails: the answer is still the free-space refusal, and nothing is queued."""
    from backend.api.v2 import receiving
    from backend.tests.test_team_server import login

    app, client = team
    headers = login(client, "admin")
    project = client.post("/api/v2/projects", headers=headers, json={"name": "가득 찬 디스크", "task": "classification"})
    project = project.json()["id"]

    def full(*args, **kwargs):
        raise OSError(errno.ENOSPC, "No space left on device")

    monkeypatch.setattr(receiving, "remember", full)
    sent = client.post(f"/api/v2/projects/{project}/imports", headers=headers,
                       files=[("files", ("OK-1.png", b"not read", "image/png"))], data={"relativePaths": ["OK/OK-1.png"]})
    assert sent.status_code == 507, sent.text
    assert sent.json()["code"] == "disk_nearly_full"
    assert not [key for key in receiving._slots if project in key[0]]


def test_a_sqlite_io_error_on_a_full_volume_is_refused_with_the_free_space_message(team, monkeypatch):
    """A write-ahead log or shared-memory file that cannot grow on a full disk surfaces as SQLite's "disk I/O error",
    not SQLITE_FULL (seen in the full-disk sweep of designation and inspection, where the job ledger opens in WAL
    mode). While the volume is out of room it answers 507 like any other shortage; on a roomy volume the same error
    is one of a file that cannot be read, and no shortage."""
    import sqlite3

    from backend.api.v2 import lifecycle, receiving, unstarted
    from backend.tests.test_team_server import login

    app, client = team
    headers = login(client, "admin")
    project = client.post("/api/v2/projects", headers=headers, json={"name": "가득 찬 로그", "task": "classification"})
    project = project.json()["id"]

    def io_error(*args, **kwargs):
        exc = sqlite3.OperationalError("disk I/O error")
        exc.sqlite_errorcode, exc.sqlite_errorname = sqlite3.SQLITE_IOERR | (19 << 8), "SQLITE_IOERR_SHMSIZE"
        raise exc

    def send():
        return client.post(f"/api/v2/projects/{project}/imports", headers=headers,
                           files=[("files", ("OK-1.png", b"not read", "image/png"))],
                           data={"relativePaths": ["OK/OK-1.png"]})

    monkeypatch.setattr(receiving, "remember", io_error)
    real = lifecycle.capacity
    monkeypatch.setattr(lifecycle, "capacity", lambda path: (real(path)[0], 4096, 0))
    sent = send()
    assert sent.status_code == 507, sent.text
    assert sent.json()["code"] == "disk_nearly_full"
    monkeypatch.setattr(lifecycle, "capacity", lambda path: (real(path)[0], 1 << 40, 0))
    sent = send()   # a file that cannot be read, whatever the room: the answer says who has to do what (R7-4)
    assert (sent.status_code, sent.json()["code"]) == (503, unstarted.FILE), sent.text


def test_a_change_from_a_session_that_cannot_be_extended_on_a_full_disk_still_gets_an_answer(team):
    """Every change extends the session first (the team listener's own write, before the request reaches the core
    and its free-space answer). On a full disk that extension is skipped: the session ends sooner, never later, and
    the request is answered instead of failing as a server error (seen once in the full-disk sweep of designation)."""
    import sqlite3
    from contextlib import contextmanager

    from backend.tests.test_team_server import login

    app, client = team
    headers = login(client, "admin")
    accounts, real = app.state.accounts, app.state.accounts._db
    full = sqlite3.OperationalError("database or disk is full")
    full.sqlite_errorcode, full.sqlite_errorname = sqlite3.SQLITE_FULL, "SQLITE_FULL"

    class NoRoomForSessions:
        def __init__(self, db):
            self.db = db

        def execute(self, sql, *args):
            if sql.startswith("UPDATE sessions SET expires"):
                raise full
            return self.db.execute(sql, *args)

        def __getattr__(self, name):
            return getattr(self.db, name)

    @contextmanager
    def no_room():
        with real() as db:
            yield NoRoomForSessions(db)

    accounts._db = no_room
    try:
        created = client.post("/api/v2/projects", headers=headers, json={"name": "연장 없음", "task": "classification"})
    finally:
        del accounts._db
    assert created.status_code in (200, 201), created.text
