"""What the joined copy folders must hold together: the one stored list of the copied files, and that a file is touched only
in the folder it was put in (docs/rebuild/crosscheck-allowed-folders-round3-2026-12-22.md, the section about the join).

- a planned pass that is neither staged nor there is not copied again, whoever meets the plan first;
- a pass folder that was away is looked into again when it is back, also after a person recorded the finding;
- a start asks the folders where the files lie: the store can be older than they are (a restore); what could not be asked
  then is asked in each round until it was, and what was found is on the operation page until a manager acknowledges it;
- one project whose look raises stops neither its own start nor another project."""
import logging
import shutil
import sqlite3
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from backend.api.v2 import decision_records, drift_watch, inspection, live_copies, pass_stops, store
from backend.tests.test_carried_decisions import photo
from backend.tests.test_copy_folders_follow_2026_12_23 import (  # noqa: F401  (fixture)
    KINDS, PASS, REJECT, REVIEW, finish_retry, floor, folders, team,
)
from backend.tests.test_crosscheck_allowed_folders_2026_12_20 import (  # noqa: F401  (fixtures)
    REG, allow, client_for, isolated, local, register,
)
from backend.tests.test_crosscheck_allowed_folders_round2_2026_12_22 import (  # noqa: F401  (fixtures)
    line, reject, sorted_pass, status_of_copy,
)
from backend.tests.test_crosscheck_paths import decide, publish, shade, stop, until
from backend.tests.test_crosscheck_verdict import (  # noqa: F401  (stored_evaluation_pass: autouse fixture)
    allow_exception, goodbad, model_pass, stand_in, stored_evaluation_pass,
)
from backend.tests.test_crosscheck_verdict_round5_2026_12_22 import percent
from backend.tests.test_crosscheck_verdict_round6_2026_12_22 import _restart
from backend.tests.test_drift_hold_paths import hold
from backend.tests.test_one_project_stops_no_start_2026_12_23 import MEMORY
from backend.tests.test_pass_copy_place_2026_12_22 import (  # noqa: F401  (no_round_by_itself: autouse fixture)
    alerts, listen, no_round_by_itself, receipt, shown,
)
from backend.tests.test_pass_copy_publications_2026_12_22 import record, unclear  # noqa: F401  (fixture)
from backend.tests.test_review_claude_allowed_folders_2026_12_22 import replace_folder
from backend.tests.test_verdict_enumeration import _copy, _put_back


def listed(project, **values):
    """Write into the stored list what an older store would say."""
    with decision_records.connection(store.v2_dir(project)) as db:
        db.execute(f"update mes.copy_files set {','.join(name + '=?' for name in values)}", tuple(values.values()))


def a_start(project):
    live_copies.settle(project, retry=True, wait=None, start=True)


def a_round(project):
    live_copies._retry_at.clear()
    finish_retry(project)


def findings(floor):
    """What the look found, as the operation page has it: ``(what, the folder the file lies in now, the file)``."""
    shown = floor.api.get(floor.base + "/operations-status").raise_for_status().json()["passCopyIssues"]
    items = [item for item in (shown or {"items": []})["items"] if item["finding"]]
    if shown:
        assert shown["found"] + shown["elsewhere"] + shown["unlisted"] == len(items)
    return items


def acknowledge(floor, item, who=None, **values):
    return (who or floor.api).post(floor.base + "/operations-status/pass-copies/acknowledge", json=dict(
        items=[{key: item[key] for key in ("run", "photoId", "publication", "finding")}], note="부품을 확인했습니다.", **values))


def found(floor, part, folder):
    """The one finding: this file was in the pass folder without a pass on record, and was moved to ``folder``."""
    item, = findings(floor)
    assert (item["state"], item["run"], item["photoId"], item["place"]) == ("found", part.id, part.pid, folder), item
    assert (floor.out / item["file"]).is_file() and item["file"].split("/")[-2] == folder
    acknowledge(floor, item).raise_for_status()


def into_the_pass_folder(floor):
    """By hand, as the folder is when the store is older than it."""
    file, = floor.out.rglob("*.png")
    (folder := file.parent.with_name(PASS)).mkdir(exist_ok=True)
    return file.rename(folder / file.name)


def on_no_list(floor, part):
    with decision_records.connection(store.v2_dir(floor.project)) as db:
        db.execute("delete from mes.copy_files")
        db.execute("delete from mes.live_copy_returns")
    with inspection.connection(inspection.home(floor.project) / part.id) as db:
        db.execute("update snapshots set copied=0,copiedLabel=null,copiedName=null,copiedStage=null")


def a_reject_in_the_pass_folder(floor):
    part = floor.copied("watch")
    floor.say(part, "NG")
    floor.check(part, REJECT)
    into_the_pass_folder(floor)
    return part


def without_settings(monkeypatch):
    """One busy moment: they cannot be read, and are not lost."""
    settings, busy = live_copies._settings, [True]
    monkeypatch.setattr(live_copies, "_settings", lambda project: None if busy else settings(project))
    return busy


# ------------------------------------------------------------------ a planned pass that is nowhere

@pytest.mark.usefixtures("opened_release")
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
    publish(share / "in" / "next.png", shade(210))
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
    replace, lost = live_copies._rename, []

    def cut(source, src_dir_fd, name, dst_dir_fd, file=None):
        if not lost and name.endswith("part.png"):
            lost.append(name)
            live_copies.os.unlink(source, dir_fd=src_dir_fd)
            raise OSError(5, "the drive went away")
        return replace(source, src_dir_fd, name, dst_dir_fd, file)

    monkeypatch.setattr(live_copies, "_rename", cut)
    publish(share / "in" / "part.png", shade(200))
    until(lambda: lost and not inspection._workers)
    assert shown(api, run) is None
    api.post(run + "/watch/resume").raise_for_status()
    until(lambda: [path.parent.name for path in (share / "out").glob("*/*part.png")] == [label])


# ------------------------------------------------------------------ a drive that was away

@pytest.mark.usefixtures("opened_release")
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
    finish_retry(project)   # the loop, not a start
    assert not copy.exists() and (share / "out" / REJECT / copy.name).is_file()
    assert status_of_copy(project)[0] == "moved" and shown(api, run) is None and len(alerts(project)) == 1


@pytest.mark.usefixtures("opened_release")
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
def test_a_start_finds_the_file_in_the_pass_folder_that_its_list_has_elsewhere(floor, caplog, kind, word, expected):  # noqa: F811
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
    with caplog.at_level(logging.WARNING):
        a_start(floor.project)
    lines = [entry.getMessage() for entry in caplog.records if file.name in entry.getMessage()]
    assert len(lines) == 2 and all(floor.project["id"] in line and part.id in line for line in lines), lines
    assert f"on record in {expected} and lies in {PASS}" in lines[0] and f"moved from {PASS} to {expected}" in lines[1], lines
    found(floor, part, expected)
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
    on_no_list(floor, part)
    # A file of an inspection that this store does not have is not this project's to move.
    (floor.out / PASS / f"{'b' * 32}-1-other.png").write_bytes(b"another project")
    a_start(floor.project)
    assert floor.files(part.run) == [(part.pid, REJECT)]
    assert [path.name for path in (floor.out / PASS).iterdir()] == [f"{'b' * 32}-1-other.png"]
    # Nor is it in the pass folder unseen (cross-check AC6): no project here has the inspection, so a person is told.
    unlisted = next(item for item in findings(floor) if item["state"] == "unlisted")
    assert unlisted["file"].startswith(f"{PASS}/{'b' * 32}") and unlisted["run"] == ""
    acknowledge(floor, unlisted).raise_for_status()
    found(floor, part, REJECT)


def test_a_photo_the_store_knows_as_a_pass_is_no_finding_when_its_file_is_in_no_list(floor):  # noqa: F811
    part = floor.copied("watch")
    floor.say(part, "OK")
    floor.check(part, PASS)
    on_no_list(floor, part)
    a_start(floor.project)
    floor.check(part, PASS)


# ------------------------------------------------------------------ the file of a pass that lies elsewhere

def a_pass_in(floor, folder, kind="watch"):
    part = floor.copied(kind)
    floor.say(part, "OK")
    floor.check(part, PASS)
    file, = floor.out.rglob("*.png")
    (there := file.parent.with_name(folder)).mkdir(exist_ok=True)
    return part, file.rename(there / file.name)


def a_pass_of_the_model(floor, monkeypatch):
    """Only such a pass can be held by the project; a person's is not."""
    stand_in(monkeypatch, model_pass)
    assert allow_exception(floor.api, floor.base).status_code == 200
    part = floor.copied("watch")
    assert folders(floor) == [PASS]
    return part


def a_hold(floor, on=True):
    if on:
        return hold(floor.project)
    with store.transaction(floor.project) as state:
        del state[drift_watch.HOLD]
        state[drift_watch.HOLDS] -= 1   # as if it had never been: a photo from before a hold stays a re-check after it


@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize("folder", [REVIEW, REJECT])
@pytest.mark.parametrize("recorded", [False, True])
def test_a_start_puts_no_file_back_into_the_pass_folder(floor, kind, folder, recorded):  # noqa: F811
    """A decision that was lost with the newer store may have taken it out. The page says where the file lies, and only a
    person who confirms the photo again brings it back, also after the finding was acknowledged."""
    part, file = a_pass_in(floor, folder, kind)
    a_start(floor.project)
    item, = findings(floor)
    assert (item["state"], item["place"], item["target"]) == ("elsewhere", folder, PASS)
    assert floor.out / item["file"] == file
    if recorded:
        assert acknowledge(floor, item, floor.other).status_code == 403
        first = acknowledge(floor, item)
        first.raise_for_status()
        again = acknowledge(floor, item)
        assert again.status_code == 200 and again.json() == first.json()
    for again in (a_round, a_start, a_round):
        live_copies._compare_at.clear()
        again(floor.project)
        assert folders(floor) == [folder] and len(findings(floor)) == int(not recorded)
    floor.say(part, "OK", floor.other)
    floor.check(part, PASS)


@pytest.mark.usefixtures("opened_release")
def test_a_hold_of_the_project_does_not_bring_that_file_back_when_it_ends(floor, monkeypatch):  # noqa: F811
    part = a_pass_of_the_model(floor, monkeypatch)
    file, = floor.out.rglob("*.png")
    (there := file.parent.with_name(REJECT)).mkdir(exist_ok=True)
    file.rename(there / file.name)
    a_start(floor.project)
    a_hold(floor)
    assert floor.said(part) == REVIEW
    a_start(floor.project)
    assert folders(floor) == [REJECT]
    a_hold(floor, False)
    assert floor.said(part) == PASS
    a_start(floor.project)
    assert folders(floor) == [REJECT] and [item["state"] for item in findings(floor)] == ["elsewhere"]


@pytest.mark.parametrize("word,expected", [("NG", REJECT), (None, REVIEW)])
def test_that_finding_is_over_when_the_photo_is_no_pass_any_more(floor, word, expected):  # noqa: F811
    part, _ = a_pass_in(floor, REVIEW)
    a_start(floor.project)
    assert len(findings(floor)) == 1
    floor.say(part, word)
    floor.check(part, expected)


def test_that_finding_is_over_when_somebody_brought_the_file_back(floor):  # noqa: F811
    part, file = a_pass_in(floor, REVIEW)
    a_start(floor.project)
    assert len(findings(floor)) == 1
    file.rename(floor.out / PASS / file.name)
    a_start(floor.project)
    floor.check(part, PASS)


# ------------------------------------------------------------------ what could not be asked at the start

def test_a_folder_that_does_not_answer_at_the_start_is_looked_into_when_it_does(floor):  # noqa: F811
    part = a_reject_in_the_pass_folder(floor)
    away = floor.out.rename(floor.out.with_name("away"))
    a_start(floor.project)
    away.rename(floor.out)
    assert folders(floor) == [PASS]
    a_round(floor.project)
    found(floor, part, REJECT)
    floor.check(part, REJECT)


@pytest.mark.parametrize("broken", ["the comparison raises", "the settings cannot be read"])
def test_a_list_that_a_round_corrected_is_compared_until_that_was_answered(floor, monkeypatch, broken):  # noqa: F811
    """The round in which the folder is back corrects the list and then breaks off. Nothing in the list says that the row
    is still to be compared."""
    part = a_reject_in_the_pass_folder(floor)
    away = floor.out.rename(floor.out.with_name("away"))
    a_start(floor.project)
    away.rename(floor.out)
    if broken == "the comparison raises":
        compare, busy = live_copies._compare, [True]

        def raises(*args, **kwargs):
            if busy:
                raise sqlite3.OperationalError("database is locked")
            return compare(*args, **kwargs)
        monkeypatch.setattr(live_copies, "_compare", raises)
    else:
        busy = without_settings(monkeypatch)
    a_round(floor.project)
    assert folders(floor) == [PASS]
    busy.clear()
    a_round(floor.project)
    found(floor, part, REJECT)
    floor.check(part, REJECT)


def test_files_in_no_list_are_still_looked_for_after_a_round_without_settings(floor, monkeypatch):  # noqa: F811
    part = a_reject_in_the_pass_folder(floor)
    on_no_list(floor, part)
    away = floor.out.rename(floor.out.with_name("away"))
    a_start(floor.project)
    busy = without_settings(monkeypatch)
    a_round(floor.project)
    away.rename(floor.out)
    a_round(floor.project)   # the folder is back, and what is in no list cannot be asked for yet
    assert folders(floor) == [PASS]
    busy.clear()
    a_round(floor.project)
    assert floor.files(part.run) == [(part.pid, REJECT)]
    found(floor, part, REJECT)


@pytest.mark.parametrize("missing", ["the share, the file is in no list", "the pass folder", "the drive of the pass folder"])
def test_a_folder_that_is_not_mounted_was_not_looked_into(floor, monkeypatch, missing):  # noqa: F811
    """An empty folder at the same path opens like the real one, and a pass folder that is not there holds nothing."""
    if missing == "the drive of the pass folder":
        other = floor.copied("watch", "other.png", 150)
        floor.say(other, "OK")
        floor.check(other, PASS)   # it is on record which folder the pass folder is
        kept, = floor.out.rglob("*.png")
        kept = kept.rename(floor.out.with_name(kept.name))
    part = a_reject_in_the_pass_folder(floor)
    if missing == "the drive of the pass folder":
        kept.rename(floor.out / PASS / kept.name)
    if missing.startswith("the share"):
        on_no_list(floor, part)
    place = floor.out if missing.startswith("the share") else floor.out / PASS
    away = place.rename(floor.out.with_name("away"))
    if missing != "the pass folder":
        (place if place.name == PASS else place / PASS).mkdir(parents=True)
    a_start(floor.project)
    looks, lying = [], live_copies._lying
    monkeypatch.setattr(live_copies, "_lying", lambda *args: looks.append(1) or lying(*args))
    a_round(floor.project)
    assert not looks   # nothing changed: one look at the folder itself is enough
    if missing != "the pass folder":
        shutil.rmtree(place)
    away.rename(place)
    a_round(floor.project)
    assert looks and floor.files(part.run) == [(part.pid, REJECT)]
    found(floor, part, REJECT)
    looks.clear()
    a_round(floor.project)
    assert not looks and not findings(floor)


@pytest.mark.usefixtures("opened_release")
def test_a_released_folder_is_looked_into_when_it_is_registered_again(sorted_pass):  # noqa: F811
    api, project, run, share, _, registration, copy = sorted_pass
    reject(api, run, project)
    (share / "out" / REJECT / copy.name).rename(copy)
    assert api.delete(registration).status_code == 204
    a_start(project)
    a_round(project)
    assert copy.is_file()   # the server may not open it
    register(api, share)
    a_round(project)
    assert not copy.exists() and (share / "out" / REJECT / copy.name).is_file()
    assert [item["state"] for item in shown(api, run)["items"]] == ["found"]


# ------------------------------------------------------------------ two different files with one name

def test_a_file_the_look_moves_replaces_no_other_file(floor, caplog):  # noqa: F811
    """Somebody put an edited picture into the review folder under the name of the copy."""
    part = floor.copied("watch")
    file = into_the_pass_folder(floor)
    edited = floor.out / REVIEW / file.name
    edited.write_bytes(shade(90))
    original = file.read_bytes()
    with caplog.at_level(logging.WARNING):
        a_start(floor.project)
    assert not file.exists() and edited.read_bytes() == shade(90)
    item, = findings(floor)
    assert (item["state"], item["place"], item["other"]) == ("found", REVIEW, file.name)
    moved = floor.out / item["file"]
    assert moved.name == f"{part.id}-{part.pid}-합격에서_옮김-a.png" and moved.read_bytes() == original
    assert any(file.name in entry.getMessage() and moved.name in entry.getMessage() for entry in caplog.records)
    acknowledge(floor, item).raise_for_status()
    floor.say(part, "OK")
    live_copies.settle(floor.project, wait=None, join=True)
    assert [path.read_bytes() for path in (floor.out / PASS).iterdir()] == [original]
    assert edited.read_bytes() == shade(90) and floor.issues() is None


@pytest.mark.parametrize("name", ["{run}-99-lost.png", "{run}-{pid}-a.png", "{run}-{pid}-lost.png"],
                         ids=["a number the inspection does not have", "other bytes than the photo", "another name than the copy"])
def test_a_file_that_is_no_copy_of_its_photo_leaves_the_pass_folder_and_follows_nobody(floor, name):  # noqa: F811
    """The photos taken after the backup are lost with a restore, and their numbers are given again: the file in the pass
    folder shows another part than the photo that has its number."""
    part = floor.copied("watch")
    copy, = floor.out.rglob("*.png")
    (floor.out / PASS).mkdir()
    (floor.out / PASS / name.format(run=part.id, pid=part.pid)).write_bytes(shade(90))
    (floor.out / REVIEW).rename(floor.out / "held")
    (floor.out / REVIEW).write_bytes(b"a file in the place of the folder")
    a_start(floor.project)
    item, = findings(floor)
    assert (item["state"], item["place"]) == ("found", PASS)   # it cannot be moved yet, and that is what the page says
    refused = acknowledge(floor, item)
    assert refused.status_code == 422 and refused.json()["code"] == "copy_removal_required", refused.text
    (floor.out / REVIEW).unlink()
    (floor.out / "held").rename(floor.out / REVIEW)
    a_round(floor.project)
    assert not list((floor.out / PASS).iterdir())
    item, = findings(floor)
    lost = floor.out / item["file"]
    assert (item["state"], item["place"]) == ("found", REVIEW) and lost.read_bytes() == shade(90) and "합격에서_옮김" in lost.name
    acknowledge(floor, item).raise_for_status()
    floor.say(part, "OK")
    live_copies.settle(floor.project, wait=None, join=True)
    assert [path.name for path in (floor.out / PASS).iterdir()] == [copy.name] and lost.is_file()
    assert floor.issues() is None


# ------------------------------------------------------------------ one project whose look raises

@pytest.mark.usefixtures("opened_release")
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
            started = api.post(base + "/models/model/inspections/watch", json=dict(
                folder=name, copyTo=name, quietSeconds=.1, publication="rename"))
            assert started.status_code == 202, started.text
            run = base + "/inspections/" + started.json()["id"]
            publish(share / "in" / "part.png", shade(200))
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


@pytest.mark.parametrize("how", ["a decision", "an undo", "a start"])
def test_a_file_that_comes_back_after_its_report_was_acknowledged_leaves_the_pass_folder(floor, how):  # noqa: F811
    """The part was taken as the pass it was, rejected, and reported. A person dealt with the report; then somebody puts the
    file back. The acknowledgement was about the part, and does not keep the file of a reject in the pass folder."""
    part = floor.copied("watch")
    floor.say(part, "OK")
    floor.check(part, PASS)
    file, = floor.out.rglob("*.png")
    taken = file.rename(floor.out.parent / file.name)
    floor.say(part, "NG")
    live_copies.settle(floor.project, wait=None, join=True)
    item, = floor.api.get(floor.base + "/operations-status").raise_for_status().json()["passCopyIssues"]["items"]
    assert item["state"] == "missing"
    acknowledge(floor, item).raise_for_status()
    taken.rename(file)
    if how == "a start":
        a_start(floor.project)
    else:
        floor.say(part, None if how == "an undo" else "NG")
    live_copies.settle(floor.project, wait=None, join=True)
    assert folders(floor) == [REVIEW if how == "an undo" else REJECT]


def test_a_start_that_begins_just_before_the_rename_keeps_the_pass_out_until_its_last_step(floor, monkeypatch):  # noqa: F811
    """The question before the rename is asked again under the lock that holds until it is made (``_enter``)."""
    part, key = floor.copied("watch"), str(store.v2_dir(floor.project))
    begin = live_copies._begin

    def a_start_begins(*args):
        pass_stops.beginning(key)
        return begin(*args)

    try:
        with monkeypatch.context() as patch:
            patch.setattr(live_copies, "_begin", a_start_begins)
            floor.say(part, "OK")
            live_copies.settle(floor.project, wait=None, join=True)
        assert pass_stops.starting(floor.project) and folders(floor) == [REVIEW]
        a_round(floor.project)
        assert folders(floor) == [REVIEW]
    finally:
        pass_stops.begun(key)
    live_copies.begun(floor.project)
    floor.check(part, PASS)


# ------------------------------------------------------------------ a move that waits, and a file that lies elsewhere

def a_backup(floor, part):
    """What the project has on record now: the ledger with its list and its queue, and the inspection with its receipt."""
    return [(file, _copy(file)) for file in (store.v2_dir(floor.project) / decision_records.FILE,
                                             inspection.home(floor.project) / part.id / "run.sqlite")]


def restored(floor, backup):
    for file, kept in backup:
        _put_back(kept, file)
    _restart(floor.project)


def while_the_folder_is_away(floor, work):
    away = floor.out.rename(floor.out.with_name("away"))
    work()
    live_copies.settle(floor.project, wait=None, join=True)
    away.rename(floor.out)


def waiting(floor):
    with decision_records.connection(store.v2_dir(floor.project)) as db:
        return db.execute("select target from mes.live_copy_returns where state in ('pending','failed')").fetchall()


def presses_pass(person, part):
    """합격 as the photo's page sends it (``useDecisions.record``): with ``override`` only on a verdict of the program that
    nobody confirmed yet. False: the page has the button off for this person (``canDecide``)."""
    row = photo(person, part.run, part.pid)
    pending = row.get("needsReview") is True or row["verdict"] == "REVIEW" and row["decision"] is None
    carried = bool(row.get("decisionSourceRun")) and row.get("needsReview") is not True
    nobody = row["decision"] is None and not row.get("processingError") and row["verdict"] in ("OK", "NG")
    if not (pending or carried or nobody or row.get("settledPassAsks") is True):
        return False
    flag = dict(override=True) if nobody and not pending and not carried else {}
    answer = decide(person, part.run, part.summary, part.pid, "OK", row["decisionRevision"], visibleMs=700, **flag)
    assert answer.status_code == 200, answer.text
    return True


def takes_back(person, part):
    """The one button of a photo that a person confirmed. Returns what the page says it records."""
    row = photo(person, part.run, part.pid)
    answer = person.delete(f"{part.run}/photos/{part.pid}/decision",
                           params=dict(revision=row["decisionRevision"], policyRevision=part.summary["policyRevision"]))
    assert answer.status_code == 200, answer.text
    return row["undoRecords"]


def shown_elsewhere(floor, folder):
    assert folders(floor) == [folder] and not waiting(floor)
    item, = findings(floor)
    assert (item["state"], item["place"], item["target"]) == ("elsewhere", folder, PASS)


def confirms_again(floor, part, checked=False):
    """What a person can do on the page. A pass of the program is confirmed with one press. A person's pass is taken back
    first, by the one who gave it. With the check by a second person the file waits for that person."""
    if not presses_pass(floor.api, part):
        refused = decide(floor.api, part.run, part.summary, part.pid, "OK", photo(floor.api, part.run, part.pid)["decisionRevision"],
                         visibleMs=700)
        assert (refused.status_code, refused.json()["code"]) == (409, "already_decided")
        assert takes_back(floor.api, part) == "undo"
        live_copies.settle(floor.project, wait=None, join=True)
        assert floor.said(part) == REVIEW and PASS not in folders(floor)
        assert presses_pass(floor.api, part)
    if checked:
        live_copies.settle(floor.project, wait=None, join=True)
        assert floor.said(part) == REVIEW and PASS not in folders(floor)
        floor.second(part, "OK")
    floor.check(part, PASS)


def stays_until_a_person_confirms(floor, part, folder):
    for again in (a_round, a_start, a_round):
        live_copies._compare_at.clear()
        again(floor.project)
        shown_elsewhere(floor, folder)
    confirms_again(floor, part)


def lies_elsewhere(floor, part):
    """The decision that moved the file is lost with the ledger: the record is a pass, the file lies in 재검."""
    older = _copy(store.v2_dir(floor.project) / decision_records.FILE)
    file, = floor.out.rglob("*.png")
    (there := file.parent.with_name(REVIEW)).mkdir(exist_ok=True)
    file.rename(there / file.name)
    _put_back(older, store.v2_dir(floor.project) / decision_records.FILE)
    _restart(floor.project)
    live_copies._compare_at.clear()
    a_start(floor.project)
    shown_elsewhere(floor, REVIEW)


@pytest.mark.parametrize("check", [100, 0], ids=["check on", "check off"])
def test_the_file_of_an_open_finding_moves_when_its_pass_is_confirmed_on_the_page(floor, check):  # noqa: F811
    """What each person's page has for a photo that is a person's pass and has the finding ``elsewhere``. ``_queue`` moves
    the file then, although the photo was a pass before as well. With the check on it moves with the second person."""
    percent(floor.api, floor.base, check)
    part = floor.copied("watch")
    floor.say(part, "OK")
    if check:
        floor.second(part, "OK")
    floor.check(part, PASS)
    assert photo(floor.api, part.run, part.pid).get("copyFolder") is None
    lies_elsewhere(floor, part)
    assert photo(floor.api, part.run, part.pid)["copyFolder"] == REVIEW   # the page of the photo says where the file is
    confirms_again(floor, part, checked=bool(check))
    assert photo(floor.api, part.run, part.pid).get("copyFolder") is None


@pytest.mark.usefixtures("opened_release")
def test_one_press_moves_the_file_of_an_open_finding_when_the_program_gave_the_pass(floor, monkeypatch):  # noqa: F811
    part = a_pass_of_the_model(floor, monkeypatch)
    lies_elsewhere(floor, part)
    assert presses_pass(floor.api, part)
    floor.check(part, PASS)


def test_another_person_leaves_the_file_of_an_open_finding_to_the_manager(floor):  # noqa: F811
    """The page of anybody but the one who gave the pass records another opinion. A manager settles it, and
    one more person says good, as after every such opinion."""
    part = floor.copied("watch")
    floor.say(part, "OK")
    floor.check(part, PASS)
    lies_elsewhere(floor, part)
    assert not presses_pass(floor.other, part)
    assert takes_back(floor.other, part) == "disagreement"
    live_copies.settle(floor.project, wait=None, join=True)
    assert floor.said(part) == REVIEW and folders(floor) == [REVIEW]
    floor.settle(part, "OK")
    floor.check(part, REVIEW)   # the settlement alone lifts no other opinion (``verdicts``, rule 2)
    assert presses_pass(floor.other, part)
    floor.check(part, PASS)


@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize("listed_in,lost,lies_in", [(REVIEW, "NG", REJECT), (REJECT, None, REVIEW)])
@pytest.mark.parametrize("first", [a_start, a_round])
def test_a_restored_move_into_the_pass_folder_leaves_a_file_that_lies_elsewhere(  # noqa: F811
        floor, kind, listed_in, lost, lies_in, first):
    """The backup was taken while a confirmed pass waited for its folder. Then the file went into the pass folder, a person
    took the pass back, and the store was restored: the record says pass, and that decision is on no record."""
    part = floor.copied(kind)
    if listed_in == REJECT:
        floor.say(part, "NG")
        floor.check(part, REJECT)
    backup = []

    def confirmed():
        floor.say(part, "OK")
        live_copies.settle(floor.project, wait=None, join=True)
        backup.extend(a_backup(floor, part))
    while_the_folder_is_away(floor, confirmed)
    assert backup[0][1].execute("select target,state in ('pending','failed') from live_copy_returns").fetchall() == [(PASS, 1)]
    a_round(floor.project)
    floor.check(part, PASS)
    floor.say(part, lost)
    floor.check(part, lies_in)
    restored(floor, backup)
    assert floor.said(part) == PASS and folders(floor) == [lies_in]
    first(floor.project)
    stays_until_a_person_confirms(floor, part, lies_in)


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("backed_up", ["the move out of the pass folder waited", "the file was moved out"])
def test_a_restored_hold_does_not_bring_a_rejected_file_back_when_it_ends(floor, monkeypatch, backed_up):  # noqa: F811
    """Not in one step into the pass folder, and not in two: first to the folder of the hold and then back with its end."""
    part, backup = a_pass_of_the_model(floor, monkeypatch), []

    def the_hold_begins():
        a_hold(floor)
        live_copies._compare_at.clear()
        a_round(floor.project)
        backup.extend(a_backup(floor, part))
    if backed_up == "the file was moved out":
        the_hold_begins()
        assert folders(floor) == [REVIEW]
    else:
        while_the_folder_is_away(floor, the_hold_begins)
        assert waiting(floor) == [(REVIEW,)]
    floor.say(part, "NG")
    live_copies.settle(floor.project, retry=True, wait=None)
    assert folders(floor) == [REJECT]
    restored(floor, backup)
    a_start(floor.project)
    assert folders(floor) == [REJECT]
    a_hold(floor, False)
    stays_until_a_person_confirms(floor, part, REJECT)


@pytest.mark.parametrize("kind", KINDS)
def test_a_pass_confirmed_while_the_folder_is_away_goes_there_when_it_is_back(floor, kind):  # noqa: F811
    """The ordinary case: the list knows of the reject, so the file lies where the list says."""
    part = floor.copied(kind)
    floor.say(part, "NG")
    floor.check(part, REJECT)
    while_the_folder_is_away(floor, lambda: floor.say(part, "OK"))
    assert waiting(floor) == [(PASS,)] and folders(floor) == [REJECT]
    a_round(floor.project)
    floor.check(part, PASS)


def test_a_move_that_a_stop_kept_off_the_record_is_shown_when_the_photo_passes_again(floor, monkeypatch):  # noqa: F811
    """The same without a restore: the file was moved, and the server stopped before the list knew. The list cannot tell
    this from a lost decision."""
    part = floor.copied("watch")

    def stopped(*args):
        raise sqlite3.OperationalError("the server stopped here")
    with monkeypatch.context() as patch:
        patch.setattr(live_copies, "_record", stopped)
        floor.say(part, "NG")
        live_copies.settle(floor.project, wait=None, join=True)
    assert folders(floor) == [REJECT]
    floor.say(part, "OK")
    live_copies.settle(floor.project, wait=None, join=True)
    stays_until_a_person_confirms(floor, part, REJECT)


def test_a_move_the_drive_did_not_confirm_is_on_record_and_no_finding(floor, monkeypatch):  # noqa: F811
    part = floor.copied("watch")

    def fails(*files):
        raise OSError(5, "the drive did not confirm")
    with monkeypatch.context() as patch:
        patch.setattr(live_copies, "_flush", fails)
        floor.say(part, "NG")
        live_copies.settle(floor.project, wait=None, join=True)
    assert folders(floor) == [REJECT]
    floor.say(part, "OK")
    floor.check(part, PASS)


def test_a_change_of_the_second_check_follows_no_file_that_list_and_receipt_place_apart(floor, monkeypatch):  # noqa: F811
    """Only the ledger was lost: the receipt of the inspection still knows of the reject. That is no confirmation."""
    part = floor.copied("watch")
    floor.say(part, "NG")
    floor.check(part, REJECT)
    with monkeypatch.context() as patch:
        patch.setattr(live_copies, "take_back", lambda *args, **kwargs: False)
        floor.say(part, "OK")
    listed(floor.project, label=REVIEW)
    for value in (100, 0):
        percent(floor.api, floor.base, value)
        live_copies.settle(floor.project, wait=None, join=True)
        assert folders(floor) == [REJECT]
    stays_until_a_person_confirms(floor, part, REJECT)


def on_the_list(floor):
    with decision_records.connection(store.v2_dir(floor.project)) as db:
        return [row[0] for row in db.execute("select label from mes.copy_files")]


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("held_by", ["the project", "the second check"])
def test_a_file_of_that_name_in_another_folder_says_nothing_about_the_copy(floor, monkeypatch, held_by):  # noqa: F811
    """Another folder is connected at the path of the registered one and has a file of the copy's name in 불합격, while the
    pass is held. The copy still lies in 합격 of the real folder: its move stays due until that is back."""
    if held_by == "the project":
        a_pass_of_the_model(floor, monkeypatch)
    else:
        part = floor.copied("watch")
        floor.say(part, "OK")
        floor.check(part, PASS)
    file, = floor.out.rglob("*.png")
    away, back = replace_folder(floor.out)
    (floor.out / REJECT).mkdir()
    (floor.out / REJECT / file.name).write_bytes((away / PASS / file.name).read_bytes())
    a_hold(floor) if held_by == "the project" else percent(floor.api, floor.base, 100)
    live_copies._compare_at.clear()
    a_round(floor.project)
    assert waiting(floor) == [(REVIEW,)] and on_the_list(floor) == [PASS] and not findings(floor)
    assert folders(floor) == [REJECT] and (away / PASS / file.name).is_file()
    if held_by == "the project":
        back()
        a_round(floor.project)
        assert folders(floor) == [REVIEW] and on_the_list(floor) == [REVIEW] and floor.issues() is None
    else:
        (away / PASS / file.name).unlink()   # the part went on with its file
        back()
        a_round(floor.project)
        assert floor.issues() == (1, 0, [("missing", None, None)])


@pytest.mark.usefixtures("opened_release")
def test_a_file_elsewhere_in_a_folder_that_was_never_recorded_is_not_followed_out_of_the_pass_folder(  # noqa: F811
        floor, monkeypatch):
    """An earlier version did not write down which folder it was. The file is not moved and the list not changed; a person
    is told that the server cannot say where the copy is."""
    a_pass_of_the_model(floor, monkeypatch)
    file, = floor.out.rglob("*.png")
    (there := file.parent.with_name(REJECT)).mkdir(exist_ok=True)
    file.rename(there / file.name)
    listed(floor.project, output=None, inside=None)
    a_hold(floor)
    live_copies._compare_at.clear()
    for _ in range(2):
        a_round(floor.project)
        assert waiting(floor) == [(REVIEW,)] and on_the_list(floor) == [PASS] and folders(floor) == [REJECT]
        assert status_of_copy(floor.project) == ("failed", live_copies.PLACE_UNKNOWN)
        assert floor.issues()[2] == [("unconfirmed", None, None)]


def test_a_file_elsewhere_in_a_folder_that_was_never_recorded_is_not_followed_into_the_pass_folder(  # noqa: F811
        floor, monkeypatch):
    part = floor.copied("watch")
    floor.say(part, "NG")
    floor.check(part, REJECT)
    with monkeypatch.context() as patch:
        patch.setattr(live_copies, "take_back", lambda *args, **kwargs: False)
        floor.say(part, "OK")
    with decision_records.connection(store.v2_dir(floor.project)) as db:
        db.execute("delete from mes.live_copy_returns")
        db.execute("update mes.copy_files set label=?,output=null,inside=null,depends=1", (REVIEW,))
    live_copies._compare_at.clear()
    for _ in range(2):
        a_round(floor.project)
        assert waiting(floor) == [(PASS,)] and on_the_list(floor) == [REVIEW] and folders(floor) == [REJECT]
        assert status_of_copy(floor.project) == ("failed", live_copies.NOT_SHOWN)
