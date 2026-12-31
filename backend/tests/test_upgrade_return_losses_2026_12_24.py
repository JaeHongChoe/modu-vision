"""What a return leaves behind and what it would lose: the files that stay in a pass folder, and every record that cannot
be read, each named. And an exchange that was cut short never takes a file of the new release for the kept one."""
import json
from pathlib import Path
import sqlite3

import pytest

from backend import upgrade_changes, upgrade_return
from backend.api.v2 import live_copies
from backend.tests.test_upgrade_changes_2026_12_23 import CATALOG, FOLDER, LEDGER, site, sql  # noqa: F401  (fixture)

pytestmark = pytest.mark.skipif(not Path("/proc").is_dir(), reason="Linux installation")
RUN = "c" * 32
SNAPSHOT = "line_복사 2026-12-24"
OUT = "/srv/inspection/line-a"


def copies(path, *rows, queue=()):
    """The stored list of a release: (photo, folder of a per-verdict copy, name, verdict folder)."""
    with sqlite3.connect(path) as db:
        db.execute("attach database ? as mes", (str(path),))
        live_copies.schema(db)
        db.executemany("""insert or replace into mes.copy_files(run,pid,snapshot,folder,name,photo,label,published,at)
                          values(?,?,?,'라인 A',?,?,?,1,'')""",
                       [(RUN, pid, snapshot, name, f"part-{pid}.png", label) for pid, snapshot, name, label in rows])
        db.executemany("""insert into mes.live_copy_returns(run,pid,publication,name,folder,state,at,target)
                          values(?,?,'',?,'라인 A',?,'',?)""", [(RUN, *row) for row in queue])
    db.close()


def kept(data, path):
    return data / upgrade_return.KEPT / "data" / path


def passes(path, *photos):
    """The decision records of these photos, which every release with a ledger writes with the result and before any copy."""
    sql(path, "create table if not exists decisions(id text primary key, at text, body text)", *[
        ("insert into decisions values(?,'',?)", (f"{RUN}-{pid}", json.dumps({"decisionId": f"{RUN}-{pid}", "verdict": "합격"})))
        for pid in photos])


@pytest.fixture
def moved(site):  # noqa: F811
    """After the switch: one copy went from the review folder to the pass folder, one is new, one was a pass before."""
    data, checkout = site
    for root in (data, data / upgrade_return.KEPT / "data"):
        sql(root / upgrade_changes.FOLDERS, ("insert into folders values('o','라인 A',null,?,0,null)", (OUT,)))
    old = [(1, "", "moved.png", "재검"), (2, "", "before.png", "합격"), (3, "", "reject.png", "불합격")]
    copies(kept(data, LEDGER), *old)
    passes(kept(data, LEDGER), 2)
    copies(data / LEDGER, (1, "", "moved.png", "합격"), *old[1:], (4, SNAPSHOT, "4-new.png", "합격"))
    return data, checkout


NAMED = [f"{OUT}/합격/moved.png", f"{OUT}/{SNAPSHOT}/합격/4-new.png"]


@pytest.mark.usefixtures("opened_release")
def test_the_files_that_stay_in_a_pass_folder_are_named_before_and_after_a_return(moved):
    data, checkout = moved
    upgrade_return.mark(data, checkout, phase="opened")
    rows = upgrade_return.losses(data)
    assert sorted(row["id"] for row in rows) == sorted(NAMED)
    text = "\n".join(upgrade_return.loss_text(rows))
    assert "사본 2장이 그대로 남습니다" in text and "라인 입력을 열기 전에 빼십시오" in text
    assert all(f"- {name}" in text for name in NAMED) and "before.png" not in text and "reject.png" not in text
    # Nothing else would be lost, and the person is still asked.
    with pytest.raises(upgrade_return.LossNotAccepted):
        upgrade_return.put_back(data, checkout)
    _, notes = upgrade_return.put_back(data, checkout, upgrade_return.loss_digest(rows))
    again, = [Path(note.removeprefix("again ")) for note in notes if note.startswith("again ")]
    written = again.read_text(encoding="utf-8")
    assert "라인 입력을 열기 전에 빼십시오" in written and all(f"- {name}" in written for name in NAMED)


@pytest.mark.usefixtures("opened_release")
def test_a_start_that_nobody_confirmed_is_taken_back_and_names_them_too(moved):
    data, checkout = moved
    upgrade_return.mark(data, checkout, phase="starting")
    _, notes = upgrade_return.put_back(data, checkout)  # nobody is there to accept a list
    again, = [Path(note.removeprefix("again ")) for note in notes if note.startswith("again ")]
    assert all(f"- {name}" in again.read_text(encoding="utf-8") for name in NAMED)


@pytest.mark.usefixtures("opened_release")
def test_a_record_of_the_line_still_stops_that_return(moved):
    data, checkout = moved
    sql(data / LEDGER, "create table decisions(id text primary key, at text, body text)",
        """insert into decisions values('d1','','{"decisionId":"d1","verdict":"재검"}')""")
    upgrade_return.mark(data, checkout, phase="starting")
    with pytest.raises(upgrade_return.LossNotAccepted):
        upgrade_return.put_back(data, checkout)


@pytest.mark.usefixtures("opened_release")
def test_a_previous_release_without_the_list_says_by_its_receipts_what_was_a_pass(moved):
    data, _ = moved
    sql(kept(data, LEDGER), "drop table copy_files")
    passes(kept(data, LEDGER), 4)
    receipts = kept(data, f"projects/{FOLDER}/v2/inspections/{RUN}/run.sqlite")
    sql(receipts, "create table snapshots(pid integer, copied integer, copiedLabel text, copiedName text)",
        "insert into snapshots values(1,1,'재검','moved.png')", "insert into snapshots values(2,1,'합격','before.png')",
        "create table export_copies(snapshot text, pid integer, folder text, name text, at text)",
        ("insert into export_copies values(?,4,'라인 A','4-new.png','')", (SNAPSHOT,)))  # early releases: passes only
    assert [row["id"] for row in upgrade_return.losses(data)] == NAMED[:1]


@pytest.mark.usefixtures("opened_release")
def test_a_move_into_the_pass_folder_that_had_not_ended_is_named_as_unsure(moved):
    data, _ = moved
    copies(data / LEDGER, queue=[(3, "reject.png", "failed", "합격")])
    text = "\n".join(upgrade_return.loss_text(upgrade_return.losses(data)))
    assert f"- {OUT}/합격/reject.png (옮기던 중이어서 다른 판정 폴더에 있을 수 있음)" in text


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("why", [live_copies.NO_PROOF, live_copies.TAKEN])
def test_a_copy_that_was_not_let_into_the_pass_folder_is_not_named(moved, why):
    data, _ = moved
    copies(data / LEDGER, queue=[(3, "reject.png", "failed", "합격")])
    sql(data / LEDGER, ("update live_copy_returns set detail=?", (why,)))
    assert sorted(row["id"] for row in upgrade_return.losses(data)) == sorted(NAMED)


@pytest.mark.usefixtures("opened_release")
def test_a_long_list_is_counted_on_the_screen_and_whole_in_the_file(moved):
    data, _ = moved
    copies(data / LEDGER, *[(pid, "", f"{pid}.png", "합격") for pid in range(100, 200)])
    rows = upgrade_return.losses(data)
    text = "\n".join(upgrade_return.loss_text(rows))
    assert "사본 102장이" in text and text.count("- /srv/") == upgrade_return.COPIES_SHOWN and "나머지 52장은" in text
    assert upgrade_return.again_text(rows).count("- /srv/") == 102


@pytest.mark.usefixtures("opened_release")
def test_a_removed_registration_is_named_by_its_name(moved):
    data, _ = moved
    sql(data / upgrade_changes.FOLDERS, "delete from folders where id='o'")
    assert "출력 폴더 ‘라인 A’/합격/moved.png" in "\n".join(upgrade_return.loss_text(upgrade_return.losses(data)))


# ---------- records ----------

def job(data, identifier, **body):
    sql(data / CATALOG, ("insert or replace into jobs values(?,0,0,?)", (identifier, json.dumps(body))))


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("before,after,listed,asks", [
    (dict(last_state="running"), dict(last_state="done"), True, True),
    (dict(last_state="done"), dict(last_state="done", note="기준 모델"), True, False),
    (dict(last_state="running"), dict(last_state="failed", error="interrupted"), False, False),  # ended by the stop
    (dict(last_state="running"), dict(last_state="failed", manifestDigest="x"), True, False),
])
def test_a_job_that_changed_is_listed(site, before, after, listed, asks):  # noqa: F811
    data, checkout = site
    for root, body in ((data / upgrade_return.KEPT / "data", before), (data, after)):
        job(root, "job1", **body)
    rows = upgrade_return.losses(data)
    assert [(row["kind"], row["id"]) for row in rows] == ([("job_changed", "job1")] if listed else [])
    assert ("상태나 결과가 바뀐" in "\n".join(upgrade_return.loss_text(rows))) == listed
    upgrade_return.mark(data, checkout, phase="starting")
    if asks:
        with pytest.raises(upgrade_return.LossNotAccepted):
            upgrade_return.put_back(data, checkout)
    else:
        upgrade_return.put_back(data, checkout)


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("opinions", ["read", "unreadable"])
def test_what_a_person_rejected_comes_first_and_by_name(site, monkeypatch, opinions):  # noqa: F811
    data, _ = site
    schema = "create table decisions(id text primary key, at text, body text)"

    def records(root, *bodies):
        sql(root / LEDGER, schema, *[("insert into decisions values(?,?,?)", (body["decisionId"], str(n), json.dumps(body)))
                                     for n, body in enumerate(bodies)])
    known = dict(decisionId="known", name="known.png", humanVerdict="NG", verdict="불합격")
    changed = dict(decisionId="changed", name="changed.png", humanVerdict="OK", verdict="합격")
    act = [dict(actor="reviewer", at="later", decision="NG")]
    records(data / upgrade_return.KEPT / "data", known, changed)
    records(data, dict(known, overrideHistory=[dict(actor="reviewer", at="later", decision="NG")]),
            dict(decisionId="new", name="new-pass.png", humanVerdict="OK", verdict="합격"),
            dict(changed, humanVerdict="NG", verdict="불합격", overrideHistory=act),
            dict(decisionId="line", name="line-reject.png", partId="part-7", humanVerdict="NG", verdict="불합격"))
    monkeypatch.setattr(upgrade_return, "_defects", lambda asked: None if opinions == "unreadable" else [
        body.get("humanVerdict") == "NG" for body, _ in asked])
    rows = upgrade_return.losses(data)
    assert [(row["id"], row["kind"]) for row in rows[:4]] == [
        ("changed", "decision"), ("line", "verdict"), ("known", "decision"), ("new", "verdict")]
    assert [row.get("reject") for row in rows[:4]] == [True, True, None, None], "a reject the kept data has is not lost"
    text = "\n".join(upgrade_return.loss_text(rows))
    assert text.startswith("되돌리면 사람이 불합격으로 판정한 기록 2건이 사라집니다.")
    assert text.index("changed.png") < text.index("line-reject.png · part-7") < text.index("새 판정 2건")
    again = upgrade_return.again_text(rows)
    assert again.count("line-reject.png") == 1 and "라인 입력을 열기 전에 다시 불합격으로 판정하십시오" in again


@pytest.mark.usefixtures("opened_release")
def test_every_record_that_cannot_be_read_is_named_and_the_others_are_listed(site):  # noqa: F811
    data, _ = site
    sql(data / LEDGER, "create table decisions(id text primary key, at text, body text)",
        *[("insert into decisions values(?,?,cast(? as text))", row) for row in (
            ("bad-1", "1", b"{"), ("bad-2", "2", b"[]"), ("good-1", "3", b'{"decisionId":"good-1","verdict":"OK"}'),
            ("bad-3", "4", b"\xff\xfe"), ("good-2", "5", b'{"decisionId":"good-2","verdict":"NG"}'))])
    sql(data / CATALOG, "insert into photos(id,label,body) values('p2','ok','{')", "update photos set body='{' where id='p1'",
        "update meta set body='{'")
    rows = upgrade_return.losses(data)
    unread = {row.get("id") for row in rows if row["kind"] == upgrade_changes.UNREAD}
    assert {"bad-1", "bad-2", "bad-3", "p1"} <= unread
    assert [row["id"] for row in rows if row["kind"] == "verdict"] == ["good-1", "good-2"]
    assert [row["id"] for row in rows if row["kind"] == "photo"] == ["p2"]
    text = "\n".join(upgrade_return.loss_text(rows))
    assert "비교하지 못함: 판정 · 검사 · bad-1" in text and "재검 목록과 자동 판정 보류" in text


@pytest.mark.usefixtures("opened_release")
def test_a_project_that_lost_its_description_is_compared_under_its_earlier_name(site):  # noqa: F811
    data, _ = site
    (data / "projects" / FOLDER / "project.json").unlink()
    job(data, "job1", last_state="done")
    rows = upgrade_return.losses(data)
    assert {(row["kind"], row.get("projectName") or row["name"]) for row in rows} == {("job", "검사"), ("change", "검사")}
    assert "설명 파일 없음 → 되돌리면 설명 파일 있음" in "\n".join(upgrade_return.loss_text(rows))


# ---------- the exchange ----------

@pytest.mark.usefixtures("opened_release")
def test_a_kept_entry_that_is_gone_stops_the_return_before_anything_moves(site):  # noqa: F811
    data, checkout = site
    kept(data, "projects").rename(data / "elsewhere")
    upgrade_return.mark(data, checkout, phase="opened")
    before = sorted(path.name for path in data.iterdir())
    rows = upgrade_return.losses(data)
    with pytest.raises(upgrade_return.Refused, match="사본에 projects 항목이 없어"):
        upgrade_return.put_back(data, checkout, upgrade_return.loss_digest(rows))
    assert sorted(path.name for path in data.iterdir()) == before
    assert upgrade_return.record(data)["phase"] == "opened"


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("live", ["of the new release", "missing"])
def test_a_return_that_goes_on_does_not_take_the_new_release_for_what_was_put_back(site, monkeypatch, live):  # noqa: F811
    data, checkout = site
    upgrade_return.mark(data, checkout, phase="opened")
    exchange = upgrade_return._exchange

    def cut(source, *rest):
        if source == data / upgrade_return.KEPT / "data":
            raise OSError("cut")
        exchange(source, *rest)

    monkeypatch.setattr(upgrade_return, "_exchange", cut)
    with pytest.raises(OSError, match="cut"):
        upgrade_return.put_back(data, checkout)
    monkeypatch.undo()
    kept(data, "projects").rename(checkout.parent / "lost")
    if live == "missing":
        (data / "projects").rename(checkout.parent / "lost too")
    with pytest.raises(upgrade_return.Refused, match="projects 항목이 되돌리기용 사본에도 없고"):
        upgrade_return.put_back(data, checkout)
    assert (data / upgrade_return.MARKER_FILE).exists()  # no server starts on it


@pytest.mark.usefixtures("opened_release")
def test_a_return_that_was_cut_after_one_entry_goes_on(site, monkeypatch):  # noqa: F811
    data, checkout = site
    upgrade_return.mark(data, checkout, phase="opened")
    rename, done = upgrade_return.os.rename, []

    def cut(source, target):
        if Path(source).parent == data / upgrade_return.KEPT / "data":
            if done:
                raise OSError("cut")
            done.append(target)
        rename(source, target)

    monkeypatch.setattr(upgrade_return.os, "rename", cut)
    with pytest.raises(OSError, match="cut"):
        upgrade_return.put_back(data, checkout)
    monkeypatch.undo()
    first = upgrade_return._aside(data, checkout)
    aside, _ = upgrade_return.put_back(data, checkout)
    assert aside == first and (aside / "projects").is_dir() and not (data / upgrade_return.MARKER_FILE).exists()
    assert (data / LEDGER).is_file()


@pytest.mark.usefixtures("opened_release")
def test_the_data_set_aside_never_shares_a_folder_with_an_earlier_return(site, monkeypatch):  # noqa: F811
    data, checkout = site
    upgrade_return.mark(data, checkout, phase="opened")
    taken = upgrade_return._new_aside(data)
    monkeypatch.setattr(upgrade_return, "_new_aside", lambda _: taken if not taken.exists() else taken.with_name(
        taken.name + "-2"))
    make = upgrade_return._make_aside

    def somebody_was_first(*args):
        taken.mkdir()
        (taken / "projects").write_text("an earlier return")
        return make(*args)

    monkeypatch.setattr(upgrade_return, "_make_aside", somebody_was_first)
    aside, _ = upgrade_return.put_back(data, checkout)
    assert aside.name == taken.name + "-2" and (taken / "projects").read_text() == "an earlier return"
    assert upgrade_return._aside(data, checkout) == aside


NG_AFTER = [dict(actor="reviewer", at="2099-01-01T00:00:00+00:00", decision="NG")]
BEFORE = [dict(actor="reviewer", at="2020-01-01T00:00:00+00:00", decision="NG")]


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("history, phase, stops", [
    ([], "starting", False), (BEFORE, "starting", False), (NG_AFTER, "starting", True),
    ([dict(actor="reviewer", decision="NG")], "starting", True),   # nobody can tell when
    ([], "opened", True)])                                         # a person returns: they are asked in any case
def test_a_record_written_again_from_its_inspection_stops_no_return_by_itself(site, history, phase, stops):  # noqa: F811
    """The kept text of a decision cannot be read, and the first start of the new release wrote the record again."""
    data, checkout = site
    schema = "create table decisions(id text primary key, at text, body text)"
    sql(kept(data, LEDGER), schema, ("insert into decisions values('d1','1','{')", ()))
    sql(data / LEDGER, schema, ("insert into decisions values('d1','1',?)", (json.dumps(
        dict(decisionId="d1", name="again.png", verdict="재검", overrideHistory=history)),)))
    upgrade_return.mark(data, checkout, phase=phase)
    rows = upgrade_return.losses(data)
    row, = [row for row in rows if row.get("id") == "d1"]
    assert row["kind"] == upgrade_changes.UNREAD
    if stops:
        with pytest.raises(upgrade_return.LossNotAccepted):
            upgrade_return.put_back(data, checkout)
        return
    _, notes = upgrade_return.put_back(data, checkout)
    again, = [Path(note.removeprefix("again ")) for note in notes if note.startswith("again ")]
    assert "비교하지 못함: 판정 · 검사 · d1" in again.read_text(encoding="utf-8")


@pytest.mark.usefixtures("opened_release")
def test_exchange_marks_the_kept_decisions_and_raises_both_numbers(site, monkeypatch):  # noqa: F811
    data, checkout = site
    for root in (data, data / upgrade_return.KEPT / "data"):
        sql(root / LEDGER, "create table decisions(id text primary key, at text, body text)",
            ("insert into decisions values('old','1',?)", (json.dumps(dict(decisionId="old", verdict="합격")),)),
            "create table outbox(id integer primary key autoincrement, body text)",
            "insert into outbox values(42,'{}')")
    upgrade_return.mark(data, checkout, phase="opened")
    clock = upgrade_return.restore_notices
    from types import SimpleNamespace
    monkeypatch.setattr(clock, "time", SimpleNamespace(time=lambda: 2_000_000_000))
    rows = upgrade_return.losses(data)
    upgrade_return.put_back(data, checkout, upgrade_return.loss_digest(rows))
    with sqlite3.connect(data / LEDGER) as db:
        assert db.execute("select id,agreed from restored_records").fetchall() == [("old", 0)]
        assert db.execute("select floor from restored_revision").fetchone()[0] >= 2_000_000_000_000 + clock.AHEAD
        assert db.execute("insert into outbox(body) values('{}')").lastrowid > 42 + clock.AHEAD


@pytest.mark.parametrize("queue", ("an empty queue", "no queue"))
def test_a_return_keeps_the_first_delivery_number_also_without_an_address(site, queue):  # noqa: F811
    """The new release got an address and told its receiver under the numbers 1, 2 and so on; the kept ledger knows none."""
    import time

    from backend.api.v2 import decision_records

    data, checkout = site
    for root in (data, data / upgrade_return.KEPT / "data"):
        with sqlite3.connect(root / LEDGER) as db:   # the real tables, as the first notice of the project finds them
            db.executescript("drop table hook; drop table reject_safety")
        with decision_records.connection((root / LEDGER).parent) as db:
            if queue == "no queue":
                db.execute("drop table mes.outbox")
    upgrade_return.mark(data, checkout, phase="opened")
    before = int(time.time() * 1000)
    upgrade_return.put_back(data, checkout, upgrade_return.loss_digest(upgrade_return.losses(data)))
    with decision_records.connection((data / LEDGER).parent) as db:
        assert db.execute("select count(*) from mes.outbox").fetchone()[0] == 0
        db.execute("insert or replace into mes.hook(id,url,secret) values(1,'','')")   # the address is entered now
        number = decision_records.queue_notice(db, "new", json.dumps(dict(decisionId="new", verdict="불합격")))
    assert number > before + upgrade_return.restore_notices.AHEAD


@pytest.mark.usefixtures("opened_release")
def test_a_backup_prepared_earlier_gets_the_time_of_the_exchange(site):  # noqa: F811
    from datetime import datetime, timezone

    data, checkout = site
    receipt = data / upgrade_return.KEPT / "data/backups" / upgrade_return.RESTORED
    receipt.parent.mkdir(exist_ok=True)
    receipt.write_text(json.dumps(dict(finishedAt="2001-01-01T00:00:00+00:00", snapshotAt="2000-12-01T00:00:00+00:00")))
    upgrade_return.mark(data, checkout, phase="opened")
    before = datetime.now(timezone.utc)
    _, notes = upgrade_return.put_back(data, checkout, upgrade_return.loss_digest(upgrade_return.losses(data)))
    restored = json.loads((data / "backups" / upgrade_return.RESTORED).read_bytes())
    assert restored["snapshotAt"] == "2000-12-01T00:00:00+00:00"
    exchanged = datetime.fromisoformat(restored["finishedAt"])
    assert before <= exchanged <= datetime.now(timezone.utc)
    assert any(exchanged.astimezone().strftime("이 서버의 시각은 %Y-%m-%d %H:%M:%S") in line for line in notes)


def test_return_names_records_and_shows_first_five_sheets(site):  # noqa: F811
    from backend.tests.test_upgrade_changes_2026_12_23 import settings

    data, _ = site
    sheets = [dict(id=str(n), number=f"S-{n}", createdAt=f"2026-12-29T0{n}:00Z") for n in range(7)]
    settings(data, evaluationSheets=sheets, uprightPixels={"hashes": {}}, fieldComparisons={"model": {"count": 1}})
    sql(data / CATALOG, "create table if not exists label_requests(id,photo,at,state,body)",
        "insert into label_requests values('request','p1','today','open','{}')",
        """update photos set body='{"boxes":[{"cls":"dent"}]}' where id='p1'""",
        "insert into photos(id) values('new')")
    job(data, "model", kind="training", last_state="done")
    root = (data / CATALOG).parent
    (root / "reports/report").mkdir(parents=True)
    sql(root / "unseen-comparisons.sqlite", "create table reports(pair,body)", "insert into reports values('pair','{}')")
    rows = upgrade_return.losses(data)
    text = "\n".join(upgrade_return.loss_text(rows))
    assert "평가표 7건" in text and "S-4 · 2026-12-29T04:00Z" in text and "S-5" not in text
    assert "S-6" in upgrade_return.again_text(rows)
    assert "uprightPixels" not in text and "비교하지 못함" not in text
    for label in ("추가한 사진", "이름표를 바꾼 사진", "학습한 모델", "보고서", "현장 비교", "미사용 사진 비교", "이름표 확인 요청"):
        assert label + " 1건" in text


def test_questions_on_one_photo_and_a_remeasurement_are_distinct_work(site):  # noqa: F811
    from backend.tests.test_upgrade_changes_2026_12_23 import settings

    data, _ = site
    job(data / upgrade_return.KEPT / "data", "trained", kind="training", last_state="done")
    job(data, "trained", kind="training", last_state="done", evaluatedFiles={"origin": "upgrade"})
    assert not upgrade_return.losses(data)
    job(data, "trained", kind="training", last_state="done", evaluations=[{"id": "new"}])
    settings(data, expertFlags={"photo": {"requests": {"q1": {}, "q2": {}}}}, labelRequests={"ask": {}})
    sql(data / CATALOG, "create table if not exists label_requests(id,photo,at,state,body)",
        "insert into label_requests values('ask','p1','today','open','{}')",
        "create table if not exists prelabel_batches(job,photo,body)",
        "insert into prelabel_batches values('batch','p1','{}')")
    text = "\n".join(upgrade_return.loss_text(upgrade_return.losses(data)))
    assert "전문가 확인 요청 2건" in text and "이름표 확인 요청 1건" in text
    assert "다시 평가한 기록 1건" in text and "모델 제안과 확인 1건" in text


@pytest.mark.parametrize("before,after", [(None, "part-1"), ("part-1", None), ("part-1", "part-2")])
def test_a_part_key_that_a_return_loses_is_named_with_its_photo(site, before, after):  # noqa: F811
    data, _ = site
    for root, part in ((data / upgrade_return.KEPT / "data", before), (data, after)):
        body = json.dumps({"name": "전면.png", **({"groupKey": part} if part else {})})
        sql(root / CATALOG, ("insert into photos(id,label,body) values('p9','ok',?)", (body,)))
    rows = upgrade_return.losses(data)
    assert [(row["kind"], row["id"], row["name"]) for row in rows] == [("part_key", "p9", "전면.png")]
    text = "\n".join(upgrade_return.loss_text(rows))
    assert "부품 키를 바꾼 사진 1건" in text and "같은 부품 키를 다시 입력하십시오" in text
    assert "부품 키를 바꾼 사진 · " in upgrade_return.again_text(rows) and "전면.png" in upgrade_return.again_text(rows)


# What a return repeats or makes wrong beside the records it loses, by the kind of record that brings the sentence.
ADVICE = {
    "miss": "놓침과 보류의 기록이 빠지면", "hold": "놓침과 보류의 기록이 빠지면", "part_key": "부품 키가 빠지면",
    "job": "가져오기 번호가 빠지면 이미 끝난 가져오기가 같은 번호로 다시 실행될 수 있습니다.",
}


@pytest.mark.parametrize("kind", upgrade_return.KINDS)
def test_every_kind_brings_its_own_sentence_and_no_other(kind):
    lines = upgrade_return.loss_text([dict(kind=kind, projectName="검사", id="a")])
    said = [line.strip() for line in lines if line.startswith("  ") and not line.startswith("  - ")]
    assert said.pop().startswith("감사 기록과 도우미 대화의 변경은 세지 않았습니다.")
    assert len(said) == (kind in ADVICE) and all(line.startswith(ADVICE[kind]) for line in said)


def test_an_import_since_the_update_says_that_its_number_can_run_again(site):  # noqa: F811
    from backend.tests.test_upgrade_changes_2026_12_23 import settings

    data, _ = site
    job(data / upgrade_return.KEPT / "data", "earlier", kind="import", last_state="done")
    job(data, "earlier", kind="import", last_state="done")
    assert ADVICE["job"] not in "\n".join(upgrade_return.loss_text(upgrade_return.losses(data)))
    job(data, "late", kind="import", last_state="done")
    settings(data, import_keys={"number": dict(job_id="late")})
    text = "\n".join(upgrade_return.loss_text(upgrade_return.losses(data)))
    assert "학습·가져오기 작업 1건" in text and ADVICE["job"] in text


def test_masks_and_drafts_are_streamed_and_only_digests_remain(tmp_path):
    project = tmp_path / "project"
    root = project / "v2"
    root.mkdir(parents=True)
    mask = "a" * 20_000
    body = json.dumps(dict(maskPng=mask, boxes=[dict(cls="흠집")], name="전면.png", groupKey="같은 부품"))
    sql(root / "catalog.sqlite", "create table photos(id,label,body)",
        ("insert into photos values('first','ng',?)", (body,)),
        ("insert into photos values('second','ng',?)", (body.replace(mask, mask[:-1] + "b"),)))
    sql(root / "label-drafts.sqlite", "create table drafts(id,body)",
        ("insert into drafts values('d',?)", (body,)))
    photos, drafts = upgrade_return._photos(project), upgrade_return._work_table(project, "draft")
    assert photos["first"] != photos["second"]
    assert len(repr(photos)) + len(repr(drafts)) < 1000
    assert photos["first"][2:4] == ("같은 부품", "전면.png")


def test_safety_counts_come_before_saved_work():
    rows = [dict(kind=kind, projectName="검사", id=kind) for kind in ("evaluationSheets", "miss", "hold", "verdict")]
    text = "\n".join(upgrade_return.loss_text(rows))
    assert text.index("새 판정") < text.index("놓침으로 확인한 불량") < text.index("자동 판정 보류") < text.index("평가표")
