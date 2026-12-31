"""Cross-check of the deployment and update merges (docs/rebuild/crosscheck-merge-return-2026-12-29.md).

Every case was a defect (docs/rebuild/restore-seams-2026-12-29.md says how it was repaired)."""
import json
import os
from pathlib import Path
import shutil
import threading
import time

import pytest

from backend import team_restore
from backend.api.v2 import decision_records, inspection, notice_follow
from backend.tests import test_crosscheck_verdict as stand
from backend.tests.test_api_v2 import png
from backend.tests.test_crosscheck_verdict import model_pass, stand_in, stored_evaluation_pass  # noqa: F401  (fixture)
from backend.tests.test_crosscheck_verdict_second_2026_12_19 import reviewers  # noqa: F401  (fixture)
from backend.tests.test_notice_follow_2026_12_23 import drain
from backend.tests.test_one_verdict_at_every_exit import REJECT
from backend.tests.test_restore_followup import (  # noqa: F401  (fixtures)
    client, decide, held_by_receiver, isolated, receiver, store_of, two_projects, until,
)
from backend.tests.test_restored_passes_2026_12_24 import KINDS, Live, backed_up, held_names, resumed
from backend.tests.test_team_server import team  # noqa: F401  (fixture)


def all_sent(root, pid):
    for _ in range(20):
        if not decision_records.deliver(store_of(root, pid)):
            return


def test_a_receiver_registered_after_the_backup_never_gets_a_delivery_number_twice(two_projects, tmp_path, receiver):  # noqa: F811
    """The receiver was registered after the backup. After the restore it is registered again, as the screen asks."""
    source, _, quiet, _ = two_projects
    archive, root = tmp_path / "backup.tar.gz", tmp_path / "restored"
    team_restore.backup(source, archive)
    address = {"url": "https://receiver.test/mes"}
    with client(source) as api:   # the original server goes on
        assert api.put(f"/api/v2/projects/{quiet}/decision-webhook", json=address).status_code == 200
        for number in range(3):
            decide(source, quiet, f"after-{number}")
        all_sent(source, quiet)
    before = [number for number, _ in receiver]
    assert before, "the receiver got the notices of the original server"
    team_restore.restore(root, archive)
    with client(root) as api:
        assert api.put(f"/api/v2/projects/{quiet}/decision-webhook", json=address).status_code == 200
        decide(root, quiet, "rejected-on-the-restored-server")
        all_sent(root, quiet)
    after = [number for number, body in receiver[len(before):]]
    assert after, "the receiver got the notice of the restored server"
    assert not set(before) & set(after)


@pytest.fixture
def sorting(reviewers, monkeypatch, tmp_path_factory):  # noqa: F811
    """``test_restored_passes_2026_12_24.live`` with an output folder that the live inspection sorts its copies into."""
    monkeypatch.setattr(notice_follow, "ROLL_SECONDS", 0)
    made = Live(reviewers, monkeypatch)
    made.folder, made.inbox, made.out = (tmp_path_factory.mktemp(name) for name in ("elsewhere", "inbox", "sorted"))
    config = made.folder / "folders.json"
    config.write_text(json.dumps({"input": {"cam": str(made.inbox)}, "output": {"sorted": str(made.out)}}), encoding="utf-8")
    monkeypatch.setenv("MODU_INSPECTION_FOLDERS", str(config))
    monkeypatch.setenv("MODU_INSPECTION_ROOTS", os.pathsep.join((str(made.inbox), str(made.out))))
    monkeypatch.setattr(inspection, "load_watch_model", lambda request, project, recipe: object())
    stand._STORED_EVALUATION_PASSES["on"] = True
    made.busy, made.free = threading.Event(), threading.Event()

    def judged(name):
        if name == "waits.png" and not made.free.is_set():   # the model is at work when the backup is made
            made.busy.set()
            made.free.wait(60)
        return model_pass(name)

    stand_in(monkeypatch, judged)
    started = made.api.post(made.base + "/models/model/inspections/watch",
                            json=dict(folder="cam", quietSeconds=.1, publication="rename", copyTo="sorted"))
    assert started.status_code == 202, started.text
    made.run = f"{made.base}/inspections/{started.json()['id']}"
    made.copies = lambda name: sorted(path.parent.name for path in made.out.glob(f"*/*{name}") if path.parent.name[0] != ".")
    yield made
    made.free.set()
    made.api.post(made.run + "/cancel")
    until(lambda: not inspection._workers)


@pytest.mark.usefixtures("opened_release")
def test_a_photo_that_is_held_after_the_restore_is_not_put_into_the_pass_folder(sorting):
    """A photo waited for the model when the backup was made. The original server judged it, and a person rejected it."""
    live = sorting
    live.arrives("first.png", 1, 1)
    live.arrives("waits.png", 2, 2, judged=False)
    assert live.busy.wait(20)
    backed_up(live)
    live.free.set()
    until(lambda: all(row["result"] for row in live.photos()))
    drain(live)
    live.rejected_by_a_person()
    until(lambda: live.copies("waits.png") == ["불합격"])
    live.ends()
    resumed(live)
    until(lambda: all(row["result"] for row in live.photos()))
    drain(live)
    assert held_names(live) == ["waits.png"], "the server knows that the original server can have rejected this part"
    until(lambda: len(live.copies("first.png")) == 1)
    time.sleep(3)   # a watch copies within its next rounds
    assert "합격" not in live.copies("waits.png")


@pytest.mark.usefixtures("opened_release")
def test_a_second_restore_of_one_backup_gives_no_photo_number_twice(sorting, tmp_path):
    """The first restored server judged new parts and was lost as well. Its receiver knows their records by number."""
    live = sorting
    live.arrives("first.png", 1, 1)
    backed_up(live)
    live.ends()
    dist = Path(live.project["project_dir"]).parent.parent / "dist"
    resumed(live)
    number = live.first   # (the case was written when it was 10,000,002)
    live.arrives("part-a.png", 3, number)
    live.rejected_by_a_person()
    of_part_a = live.id
    live.ends()
    (live.inbox / "part-a.png").unlink()   # the line has taken the part and its photo away
    shutil.copytree(dist, live.folder / "restored/dist")   # (``restored`` takes the screens from the server before)
    again = tmp_path / "second"
    again.mkdir()
    shutil.copy2(live.folder / "backup.tar.gz", again)
    live.folder = again
    before = resumed(live)
    (live.inbox / "part-b.png").write_bytes(png(dot=4))
    until(lambda: any(row["name"] == "part-b.png" and row["result"] for row in live.photos()))
    drain(live)
    told = [notice["verdict"] for notice in live.receiver.sent[before:] if notice.get("decisionId") == of_part_a]
    live.number = number
    assert told == [] and all(held_by_receiver(live, **kind) == REJECT for kind in KINDS)
