"""What the joined copy folders must hold together: the one stored list of the copied files, and that a file is touched only
in the folder it was put in (docs/rebuild/crosscheck-allowed-folders-round3-2026-12-22.md, the section about the join).

- a planned pass that is neither staged nor there is not copied again, whoever meets the plan first;
- a pass folder that was away is looked into again when it is back, also after a person recorded the finding;
- a start asks the folders where the files lie: the store can be older than they are (a restore);
- one project whose look raises stops neither its own start nor another project."""
import logging
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from backend.api.v2 import decision_records, inspection, live_copies, store
from backend.tests.test_copy_folders_follow_2026_12_23 import (  # noqa: F401  (fixture)
    KINDS, PASS, REJECT, REVIEW, floor, folders, team,
)
from backend.tests.test_crosscheck_allowed_folders_2026_12_20 import (  # noqa: F401  (fixtures)
    REG, allow, client_for, isolated, local,
)
from backend.tests.test_crosscheck_allowed_folders_round2_2026_12_22 import (  # noqa: F401  (fixtures)
    line, reject, sorted_pass, status_of_copy,
)
from backend.tests.test_crosscheck_paths import decide, shade, stop, until
from backend.tests.test_crosscheck_verdict import (  # noqa: F401  (stored_evaluation_pass: autouse fixture)
    allow_exception, goodbad, model_pass, stand_in, stored_evaluation_pass,
)
from backend.tests.test_one_project_stops_no_start_2026_12_23 import MEMORY
from backend.tests.test_pass_copy_place_2026_12_22 import (  # noqa: F401  (no_round_by_itself: autouse fixture)
    alerts, listen, no_round_by_itself, receipt, shown,
)
from backend.tests.test_pass_copy_publications_2026_12_22 import record, unclear  # noqa: F401  (fixture)


def listed(project, **values):
    """Write into the stored list what an older store would say."""
    with decision_records.connection(store.v2_dir(project)) as db:
        db.execute(f"update mes.copy_files set {','.join(name + '=?' for name in values)}", tuple(values.values()))


def a_start(project):
    live_copies.settle(project, retry=True, wait=None, start=True)


# ------------------------------------------------------------------ a planned pass that is nowhere

@pytest.mark.parametrize("first", ["the watch that goes on", "the round over interrupted copies", "a move that waited"])
def test_a_planned_pass_that_is_nowhere_is_not_copied_again(unclear, monkeypatch, first):  # noqa: F811
    """Three places meet such a plan. Each of them used to copy the photo a second time."""
    api, project, run, share = unclear
    with decision_records.connection(store.v2_dir(project)) as db:
        db.execute("delete from mes.live_copy_returns")   # the server stopped before anybody was told
        assert db.execute("select label,published from mes.copy_files").fetchall() == [("합격", 0)]
    if first == "the round over interrupted copies":
        assert live_copies.unfinished(project) == 1
    elif first == "a move that waited":
        # Rejected and passed again before the mover came to it.
        with monkeypatch.context() as patch:
            patch.setattr(live_copies, "settle", lambda *args, **kwargs: 0)
            for word, revision in (("NG", 0), ("OK", 1)):
                answer = decide(api, run, api.get(run).json(), 1, word, revision, override=True, visibleMs=700)
                assert answer.status_code == 200, answer.text
        assert status_of_copy(project)[0] == "pending"
        live_copies.settle(project, wait=None)
    if first != "the watch that goes on":
        assert status_of_copy(project)[0] == "unclear" and shown(api, run)["unclear"] == 1
    api.post(run + "/watch/resume").raise_for_status()
    (share / "in" / "next.png").write_bytes(shade(210))
    until(lambda: list((share / "out" / "합격").glob("*next.png")))
    stop(api, run)
    a_start(project)
    assert not list((share / "out").rglob("*part.png")) and status_of_copy(project)[0] == "unclear"
    assert receipt(project, run)[0] == 1 and shown(api, run)["unclear"] == 1


@pytest.mark.parametrize("label", [REVIEW, REJECT])
def test_another_planned_file_that_is_nowhere_is_copied_again(line, monkeypatch, label):  # noqa: F811
    """A reject or a re-check reaches its folder at least once: a second copy of it harms nobody."""
    api, project, run, share, _, _ = line
    monkeypatch.setattr(inspection, "watch_copy_label", lambda *args, **kwargs: label)
    replace, lost = live_copies.os.replace, []

    def cut(source, name, *args, **kwargs):
        if not lost and kwargs.get("src_dir_fd") is not None and name.endswith("part.png"):
            lost.append(name)
            live_copies.os.unlink(source, dir_fd=kwargs["src_dir_fd"])
            raise OSError(5, "the drive went away")
        return replace(source, name, *args, **kwargs)

    monkeypatch.setattr(live_copies.os, "replace", cut)
    (share / "in" / "part.png").write_bytes(shade(200))
    until(lambda: lost and not inspection._workers)
    assert shown(api, run) is None
    api.post(run + "/watch/resume").raise_for_status()
    until(lambda: [path.parent.name for path in (share / "out").glob("*/*part.png")] == [label])


# ------------------------------------------------------------------ a drive that was away

@pytest.mark.parametrize("recorded", [False, True])
def test_a_pass_folder_that_comes_back_is_looked_into_again(sorted_pass, recorded):  # noqa: F811
    """The part was reported as gone, because its pass folder was empty: the drive below it was not connected. A person's
    note about the part does not take the file out of the folder that comes back."""
    api, project, run, share, _, _, copy = sorted_pass
    listen(project)
    away = share / "away"
    copy.parent.rename(away)
    reject(api, run, project)
    assert status_of_copy(project) == ("missing", "pass_folder_missing") and len(alerts(project)) == 1
    if recorded:
        record(api, run, shown(api, run)["items"][0]).raise_for_status()
        assert shown(api, run) is None
    live_copies.settle(project, retry=True, wait=None)
    assert status_of_copy(project) == ("missing", "pass_folder_missing")
    away.rename(copy.parent)
    live_copies._retry_at.clear()
    live_copies.retry_waiting(project)   # the loop, not a start
    assert not copy.exists() and (share / "out" / REJECT / copy.name).is_file()
    assert status_of_copy(project)[0] == "moved" and shown(api, run) is None and len(alerts(project)) == 1


def test_a_pass_the_project_holds_leaves_the_pass_folder_when_that_is_back(sorted_pass, monkeypatch):  # noqa: F811
    api, project, run, share, _, _, copy = sorted_pass
    away = share / "away"
    copy.parent.rename(away)
    settings, held = live_copies._settings, [True]
    monkeypatch.setattr(live_copies, "_settings", lambda project: {**settings(project), "activeModelId": None}
                        if held else settings(project))
    live_copies.starting(project)
    live_copies.settle(project, retry=True, wait=None)
    assert shown(api, run)["missing"] == 0 and shown(api, run)["waiting"] == 1
    away.rename(copy.parent)
    live_copies.settle(project, retry=True, wait=None)
    assert not copy.exists() and (share / "out" / REVIEW / copy.name).is_file() and shown(api, run) is None


# ------------------------------------------------------------------ a store that is older than its folders

@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize("word,expected", [("NG", REJECT), (None, REVIEW)])
def test_a_start_finds_the_file_in_the_pass_folder_that_its_list_has_elsewhere(floor, kind, word, expected):  # noqa: F811
    """The backup was taken when the photo was no pass. It became one later, and the restored store does not know that."""
    part = floor.copied(kind)
    if word:
        floor.say(part, word)
    floor.check(part, expected)
    file, = floor.out.rglob("*.png")
    (pass_folder := file.parent.with_name(PASS)).mkdir(exist_ok=True)
    file.rename(pass_folder / file.name)
    live_copies._compare_at.clear()
    live_copies.settle(floor.project, retry=True, wait=None)
    assert folders(floor) == [PASS]   # nothing in the store differs: only a look into the folder can tell
    a_start(floor.project)
    floor.check(part, expected)


def test_a_start_finds_the_file_that_is_in_no_list(floor):  # noqa: F811
    part = floor.copied("watch")
    file, = floor.out.rglob("*.png")
    floor.say(part, "OK")
    floor.check(part, PASS)
    floor.say(part, "NG")
    floor.check(part, REJECT)
    file, = floor.out.rglob("*.png")
    file.rename(floor.out / PASS / file.name)
    with decision_records.connection(store.v2_dir(floor.project)) as db:
        db.execute("delete from mes.copy_files")
        db.execute("delete from mes.live_copy_returns")
    with inspection.connection(inspection.home(floor.project) / part.id) as db:
        db.execute("update snapshots set copied=0,copiedLabel=null,copiedName=null,copiedStage=null")
    # A file of an inspection that this store does not have is not this project's to move.
    (floor.out / PASS / f"{'b' * 32}-1-other.png").write_bytes(b"another project")
    a_start(floor.project)
    assert floor.files(part.run) == [(part.pid, REJECT)]
    assert [path.name for path in (floor.out / PASS).iterdir()] == [f"{'b' * 32}-1-other.png"]


def test_a_start_puts_no_file_back_into_the_pass_folder(floor):  # noqa: F811
    """A decision that was lost with the newer store may have taken it out."""
    part = floor.copied("watch")
    floor.say(part, "OK")
    floor.check(part, PASS)
    file, = floor.out.rglob("*.png")
    file.rename(floor.out / REVIEW / file.name)
    a_start(floor.project)
    assert folders(floor) == [REVIEW]


def test_a_folder_that_does_not_answer_at_the_start_is_looked_into_when_it_does(floor):  # noqa: F811
    part = floor.copied("watch")
    floor.say(part, "NG")
    floor.check(part, REJECT)
    file, = floor.out.rglob("*.png")
    (floor.out / PASS).mkdir(exist_ok=True)
    file.rename(floor.out / PASS / file.name)
    away = floor.out.with_name("away")
    floor.out.rename(away)
    a_start(floor.project)
    away.rename(floor.out)
    assert folders(floor) == [PASS]
    live_copies._retry_at.clear()
    live_copies.retry_waiting(floor.project)
    floor.check(part, REJECT)


# ------------------------------------------------------------------ one project whose look raises

def test_a_project_whose_folders_cannot_be_compared_stops_no_other_at_a_start(tmp_path, monkeypatch, caplog):
    """A real start of the service with two projects that both have a file to take out of the pass folder."""
    data = tmp_path / "data"
    (data / "projects").mkdir(parents=True)
    stand_in(monkeypatch, model_pass)
    monkeypatch.setattr(inspection, "load_watch_model", lambda *args: object())
    parts = []
    with client_for(data) as api:
        for name in ("하나", "둘"):
            share = tmp_path / name
            for folder in ("in", "out"):
                (share / folder).mkdir(parents=True)
            allow(api, share)
            api.post(REG, json=dict(name=name, input=str(share / "in"), output=str(share / "out"))).raise_for_status()
            _, base, project = goodbad(api.app.core, api, name)
            assert allow_exception(api, base).status_code == 200
            started = api.post(base + "/models/model/inspections/watch", json=dict(folder=name, copyTo=name, quietSeconds=.1))
            assert started.status_code == 202, started.text
            run = base + "/inspections/" + started.json()["id"]
            (share / "in" / "part.png").write_bytes(shade(200))
            until(lambda: list((share / "out" / PASS).glob("*part.png")))
            stop(api, run)
            reject(api, run, project)
            file, = (share / "out" / REJECT).glob("*part.png")
            file.rename(share / "out" / PASS / file.name)   # the store is older than the folder
            parts.append(SimpleNamespace(base=base, project=project, share=share, name=file.name))
    until(lambda: not inspection._workers, 30)
    for module, names in MEMORY:   # a new process knows nothing of what this one compared
        for name in names:
            getattr(module, name).clear()
    broken, whole = parts
    lying, raising = live_copies._lying, [True]

    def raises(project, *args):
        if raising and project["id"] == broken.project["id"]:
            raise RuntimeError("a folder nobody can read")
        return lying(project, *args)

    monkeypatch.setattr(live_copies, "_lying", raises)
    with caplog.at_level(logging.ERROR), client_for(data) as api:
        until(lambda: (whole.share / "out" / REJECT / whole.name).is_file(), 30)
        until(lambda: any(broken.project["id"] in entry.getMessage() for entry in caplog.records), 30)
        for part in parts:
            assert api.get(part.base + "/operations-status").status_code == 200
        assert (broken.share / "out" / PASS / broken.name).is_file()
        raising.clear()
        live_copies._retry_at[str(store.v2_dir(broken.project))] = time.monotonic() + 3600
        live_copies.settle(broken.project, retry=True, wait=None)
        assert (broken.share / "out" / REJECT / broken.name).is_file()
    assert not list(Path(broken.share / "out" / PASS).glob("*.png"))
