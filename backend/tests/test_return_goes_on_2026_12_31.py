"""A return that was cut short (K116). What is recorded before it goes on was in no list a person accepted, so it is asked about like
the records before the first step (P1), and no service starts while the record says that a return is under way (P2)."""
from contextlib import closing
import csv
import importlib.util
import io
import json
import sqlite3

import pytest

from backend import upgrade_return as undo
from backend.api.v2 import live_copies as live
from backend.tests import test_acceptance_rollback_2026_12_22 as rollback
from backend.tests import test_return_before_switch_2026_12_31 as earlier
from backend.tests import test_return_copies_2026_12_24 as copies
from backend.tests import test_upgrade_return_2026_12_22 as upgrades
from backend.tests.output_copies import site as outputs  # noqa: F401  (fixture)
from backend.tests.test_return_before_switch_2026_12_31 import (  # noqa: F401
    LATER, SAID, WRITER, begun_by, by_hand, cut, end_the_way_back, judged, printed, record, recorded, rejected_by_a_person)

pytestmark = earlier.pytestmark
NEW = f"{copies.RUN}-2"
LEDGER = copies.LEDGER.format("sample")
WAITS = "되돌리기가 아직 끝나지 않았습니다. 끝날 때까지 라인 입력을 열지 말고 라인은 모든 부품을 재검으로 보내십시오."
GUARD = """(starting and phase == "switching") or (phase == "returning" and (
                starting and (marker or not over) or marker and _returning(root)))"""


class Cut(Exception):
    pass


def prepared():
    spec = importlib.util.spec_from_file_location("prepared", upgrades.REPO / "deploy/prepared.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def stop(*args, **more):
    raise Cut


def but_projects(kept, live_folder, aside, names, current):
    """The exchange of the data, ended between two moves."""
    EXCHANGE(kept, live_folder, aside, [name for name in names if name != "projects"], [name for name in current if name != "projects"])
    if "projects" in names:
        raise Cut


EXCHANGE = undo._exchange
PLACES = {"before the mark": ("_mark", stop), "after the mark": ("_exchange", stop), "between two moves": ("_exchange", but_projects)}


def cut_at(place, *site, accepted=None):
    name, end = PLACES[place]
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(undo, name, end)
        with pytest.raises(Cut):
            undo.put_back(*site, accepted)


# ---------- the functions ----------

@pytest.mark.parametrize("place", PLACES)
def test_a_record_that_was_in_no_list_stops_the_return_that_goes_on(cut, place):  # noqa: F811
    cut_at(place, cut.data, cut.checkout)
    assert undo.record(cut.data)["phase"] == "returning" and (cut.data / undo.MARKER_FILE).exists() is (place != "before the mark")
    record(cut.ledger, NEW, live.REJECT)
    before = undo.record(cut.data)
    with pytest.raises(undo.LossNotAccepted, match="확인한 목록에 없는 기록"):
        undo.put_back(cut.data, cut.checkout)
    assert NEW in recorded(cut.ledger) and undo.record(cut.data) == before, "nothing was changed"

    rows = undo.to_accept(cut.data)
    assert [(row["kind"], row["id"]) for row in rows] == [("verdict", NEW)]
    aside, _ = undo.put_back(cut.data, cut.checkout, undo.loss_digest(rows))
    assert recorded(cut.ledger) == {f"{copies.RUN}-1"} and NEW in recorded(aside / LEDGER)
    written, = (cut.checkout / undo.NOTES).glob("*.txt")
    assert "새 판정" in written.read_text(encoding="utf-8")


@pytest.mark.parametrize("place", PLACES)
@pytest.mark.parametrize("accepted", [False, True], ids=["nothing was recorded", "what was recorded was accepted"])
def test_a_return_that_goes_on_with_nothing_new_asks_nothing(cut, place, accepted):  # noqa: F811
    if accepted:
        record(cut.ledger, NEW, live.REJECT)
    cut_at(place, cut.data, cut.checkout, accepted=undo.loss_digest(undo.losses(cut.data)))
    assert undo.to_accept(cut.data) == []
    aside, _ = undo.put_back(cut.data, cut.checkout)
    assert recorded(cut.ledger) == {f"{copies.RUN}-1"} and (NEW in recorded(aside / LEDGER)) is accepted
    assert not (cut.data / undo.MARKER_FILE).exists()


def test_a_second_record_is_asked_about_after_the_first_was_accepted(cut):  # noqa: F811
    record(cut.ledger, NEW, live.REJECT)
    cut_at("after the mark", cut.data, cut.checkout, accepted=undo.loss_digest(undo.losses(cut.data)))
    record(cut.ledger, f"{copies.RUN}-3", live.REVIEW)
    rows = undo.to_accept(cut.data)
    assert [row["id"] for row in rows] == [f"{copies.RUN}-3"]
    cut_at("after the mark", cut.data, cut.checkout, accepted=undo.loss_digest(rows))
    assert undo.to_accept(cut.data) == [], "what was accepted on the way is on record"
    undo.put_back(cut.data, cut.checkout)
    written, = (cut.checkout / undo.NOTES).glob("*.txt")
    assert written.read_text(encoding="utf-8").count("새 판정") == 2


def test_a_record_that_changed_again_is_another_one_to_the_person_who_accepts(cut):  # noqa: F811
    def said(*history):
        body = dict(decisionId=f"{copies.RUN}-1", name="image.jpg", verdict=live.PASS, time=LATER, humanVerdict="OK", overrideHistory=[
            dict(actor="a", at=at, decision="OK") for at in history])
        with closing(sqlite3.connect(cut.ledger)) as db, db:
            db.execute("update decisions set body=? where id=?", (json.dumps(body), f"{copies.RUN}-1"))
        return undo.losses(cut.data)

    first, second = said("2098-01-01T00:00:00+00:00"), said("2098-01-01T00:00:00+00:00", LATER)
    assert first == second and first, "the list looks the same"
    with pytest.raises(undo.LossNotAccepted):
        undo.put_back(cut.data, cut.checkout, undo.loss_digest(first))
    cut_at("before the mark", cut.data, cut.checkout, accepted=undo.loss_digest(second))
    assert undo.to_accept(cut.data) == []
    said("2098-01-01T00:00:00+00:00", LATER, "2099-02-01T00:00:00+00:00")
    assert undo.to_accept(cut.data) == second


def test_a_return_of_a_tool_that_did_not_write_down_what_it_asked_is_asked_about_whole(cut):  # noqa: F811
    record(cut.ledger, NEW, live.REJECT)
    cut_at("before the mark", cut.data, cut.checkout, accepted=undo.loss_digest(undo.losses(cut.data)))
    facts = {key: value for key, value in undo.record(cut.data).items() if key not in ("asked", "finished")}
    undo.write_record(cut.data, cut.checkout, facts)
    assert [row["id"] for row in undo.to_accept(cut.data)] == [NEW]


@pytest.mark.parametrize("known", [True, False], ids=["written down", "by an earlier tool"])
def test_no_service_starts_until_the_return_is_at_its_end(cut, monkeypatch, known):  # noqa: F811
    start = prepared()
    monkeypatch.chdir(cut.checkout)

    def forget():
        if not known:
            undo.write_record(cut.data, cut.checkout, {key: value for key, value in undo.record(cut.data).items() if key != "finished"})

    for place in PLACES:
        cut_at(place, cut.data, cut.checkout)
        forget()
        marker = cut.data / undo.MARKER_FILE
        for there in ((True, False) if marker.exists() else (False,)):
            if not there:
                marker.unlink(missing_ok=True)
            with pytest.raises(ValueError, match="끝나지 않은 업그레이드 또는 되돌리기") as refused:
                start._unfinished(cut.data, True, False, False)
            assert "--return" in str(refused.value)
    undo.put_back(cut.data, cut.checkout)
    forget()
    assert start._unfinished(cut.data, True, False, False) is False
    (cut.data / undo.MARKER_FILE).write_bytes(b"set aside in progress\n")
    with pytest.raises(ValueError):
        start._unfinished(cut.data, True, False, False)


def test_after_the_end_nothing_leaves_the_data_any_more(cut):  # noqa: F811
    """The command can be run again when the start was not confirmed, and the previous version may have run since."""
    undo.put_back(cut.data, cut.checkout)
    record(cut.ledger, NEW, live.REJECT)
    (cut.data / "since").mkdir()
    assert undo.to_accept(cut.data) == []
    undo.put_back(cut.data, cut.checkout)
    assert NEW in recorded(cut.ledger) and (cut.data / "since").is_dir()


# ---------- the commands ----------

@pytest.fixture
def site(tmp_path):
    """Both versions start without a look at the record, like those that are published."""
    made = upgrades.Installation(tmp_path)
    path = made.checkout / "deploy/prepared.py"
    text = path.read_text(encoding="utf-8")
    assert text.count(GUARD) == 1
    path.write_text(text.replace(GUARD, 'marker and phase == "returning" and (starting or _returning(root))'), encoding="utf-8")
    made.previous = made.commit()
    try:
        made.start()
        yield made
    finally:
        made.run("deploy/teamctl", "stop", check=False)


WORDS = {"OK": live.PASS, "NG": live.REJECT, "REVIEW": live.REVIEW}


def everywhere(site):
    """{photo: (on the photo page, in the CSV, in the last notice that waits for the receiver or None)}."""
    with site.browser() as client:
        run = f"{site.project}/inspections/{site.seeded['run']}"
        page = {row["id"]: (row["name"], WORDS[row["decision"] or row["verdict"]]) for row in client.get(f"{run}/photos").raise_for_status().json()["items"]}
        table = list(csv.reader(io.StringIO(client.get(f"{run}/results.csv").raise_for_status().content.decode("utf-8-sig"))))
    header = next(row for row in table if "현재 판정" in row)
    sheet = {row[header.index("사진")]: row[header.index("현재 판정")] for row in table[table.index(header) + 1:] if len(row) == len(header)}
    told = {}
    with closing(sqlite3.connect(site.ledger)) as db:
        for (body,) in db.execute("select body from outbox order by coalesce(revision,0),id"):
            body = json.loads(body)
            if body.get("decisionId"):
                told[body["decisionId"]] = body["verdict"]
    return {pid: (verdict, sheet[name], told.get(f"{site.seeded['run']}-{pid}")) for pid, (name, verdict) in page.items()}


def under_way(site, monkeypatch, place):
    """An upgrade that ended in the installer of the new version, and a return that ended at ``place``."""
    rejected_by_a_person(site, 1)
    with site.browser() as client:
        rows = client.get(f"{site.project}/inspections/{site.seeded['run']}/photos").raise_for_status().json()["items"]
    assert rows[1]["decision"] == "NG"
    site.before, site.seeded["verdicts"] = rows, [row["verdict"] for row in rows]
    release = site.release("deploy/install", "#!/bin/sh\nkill -KILL $PPID\n")
    assert site.upgrade(release).returncode == -9
    monkeypatch.chdir(site.checkout)
    cut_at(place, site.data, site.checkout)
    assert undo.record(site.data)["phase"] == "returning"


def go_on(site):
    return site.run(site.checkout / ".team-previous/tools/upgrade", "--return", site.checkout, site.checkout / "deploy/teamctl", check=False)


@pytest.mark.parametrize("place", ["before the mark", "after the mark"])
def test_a_reject_made_while_the_return_was_cut_short_is_shown_and_needs_consent(site, monkeypatch, place):
    under_way(site, monkeypatch, place)
    if place == "before the mark":   # a person at the photo page of a version that does start
        site.run("deploy/teamctl", "start")
        assert site.health() == 200
        rejected_by_a_person(site, 0)
        found = "- 기존 판정에 사람이 남긴 확인 1건"
    else:
        judged(site, live.REJECT)
        found = "- 새 판정 1건"
    asked = go_on(site)
    assert asked.returncode == 3 and found in asked.stdout and "확인한 목록에 없는 기록" in asked.stdout, (asked.stdout, asked.stderr)
    assert "--accept-loss " in printed(asked.stdout) and WAITS in asked.stdout and upgrades.NONE_RUNS not in asked.stdout, "nobody asked the service"
    # A list that is not the one of now: nothing goes on, and no version is started.
    calls = site.calls()
    other = site.run(
        site.checkout / ".team-previous/tools/upgrade", "--return", "--accept-loss", "0" * 16, site.checkout, site.checkout / "deploy/teamctl", check=False)
    assert other.returncode == 3 and found in other.stderr and "start" not in site.calls()[len(calls):], (other.stdout, other.stderr)

    back = by_hand(site, printed(other.stderr))
    assert back.returncode == 0, (back.stdout, back.stderr)
    site.returned()
    for pid, (page, sheet, told) in everywhere(site).items():
        assert page == sheet and told in (None, page), pid
    assert sum(told is not None for _, _, told in everywhere(site).values()) == 1, "the reject from before the upgrade waits for the receiver"


@pytest.mark.parametrize("place", ["before the mark", "after the mark"])
def test_the_command_goes_on_without_a_question_when_nothing_is_new(site, monkeypatch, place):
    under_way(site, monkeypatch, place)
    back = go_on(site)
    assert back.returncode == 0 and "새로 남은 기록이 없습니다. 이어서 되돌립니다" in back.stdout, (back.stdout, back.stderr)
    site.returned()


def test_an_exported_tool_finds_its_programs_in_the_commit_it_came_from(site):
    """Also of a return that the kept tool began and that was cut short: there no upgrade gets as far as leaving them."""
    release = begun_by(site, WRITER, stand_in=False)
    end_the_way_back(site)
    cut_off = site.run(site.checkout / ".team-previous/tools/upgrade", "--return", site.checkout, site.checkout / "deploy/teamctl", check=False)
    assert cut_off.returncode and undo.record(site.data)["phase"] == "returning" and site.health() is None, (cut_off.stdout, cut_off.stderr)
    new = judged(site, live.REJECT)
    alone = site.checkout.parent / "exported"
    rollback.script(alone, (upgrades.REPO / "deploy/upgrade").read_text(encoding="utf-8"))
    refused = site.run(alone, site.checkout, site.checkout / "deploy/teamctl", release, check=False)
    assert refused.returncode == 1 and SAID in refused.stderr and f" {alone} --return " in printed(refused.stderr), (refused.stdout, refused.stderr)
    listed = by_hand(site, printed(refused.stderr))
    assert listed.returncode == 3 and "- 새 판정 1건" in listed.stdout and new in recorded(site.ledger), (listed.stdout, listed.stderr)
    back = by_hand(site, printed(listed.stdout))
    assert back.returncode == 0, (back.stdout, back.stderr)
    kept, = site.kept_aside()
    ledger, = kept.glob("projects/*/v2/line-decisions.sqlite")
    assert new in recorded(ledger)
    site.returned()
