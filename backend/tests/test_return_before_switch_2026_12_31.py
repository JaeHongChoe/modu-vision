"""An upgrade that was ended by force after it had kept its copy (R808). The earlier version can have recorded verdicts since:
no phase on record says that nothing was, and data that was never exchanged is not put back at all."""
from contextlib import closing
import json
import re
import sqlite3

import pytest

from backend import upgrade_return as undo
from backend.api.v2 import live_copies as live
from backend.tests import test_acceptance_rollback_2026_12_22 as rollback
from backend.tests import test_return_copies_2026_12_24 as copies
from backend.tests import test_upgrade_return_2026_12_22 as upgrades
from backend.tests.output_copies import site as outputs  # noqa: F401  (fixture)
from backend.tests.test_upgrade_return_2026_12_22 import NONE_RUNS

pytestmark = rollback.pytestmark
VERDICTS = pytest.mark.parametrize("verdict", [live.PASS, live.REJECT, live.REVIEW], ids=["a pass", "a reject", "a re-check"])
LATER = "2099-01-01T00:00:00+00:00"
INSTALLS = "#!/bin/sh\nexit 0 # new\n"


def record(ledger, identifier, verdict):
    body = dict(decisionId=identifier, name="image.jpg", verdict=verdict, time=LATER)
    with closing(sqlite3.connect(ledger, timeout=30)) as db, db:
        db.execute("insert into decisions(id,at,body) values(?,?,?)", (identifier, LATER, json.dumps(body)))


def recorded(ledger):
    with closing(sqlite3.connect(ledger)) as db:
        return {row[0] for row in db.execute("select id from decisions")}


# ---------- the functions ----------

@pytest.fixture
def cut(outputs, monkeypatch):  # noqa: F811
    made = copies.Return(outputs, monkeypatch, {1: (live.PASS, live.PASS)}, phase="switching")
    undo.mark(made.data, made.checkout, decisions={"sample": 1})
    made.ledger = made.data / copies.LEDGER.format("sample")
    return made


@VERDICTS
@pytest.mark.parametrize("unattended", [False, True], ids=["by a person", "by itself"])
def test_a_verdict_of_the_window_leaves_the_live_data_only_with_consent(cut, verdict, unattended):
    new = f"{copies.RUN}-2"
    record(cut.ledger, new, verdict)
    undo.ready(cut.data, cut.checkout)
    with pytest.raises(undo.LossNotAccepted, match="사본을 만든 뒤에 새로 남은 기록"):
        undo.put_back(cut.data, cut.checkout, unattended=unattended)
    assert new in recorded(cut.ledger) and undo.record(cut.data)["phase"] == "switching", "nothing was changed"

    rows = undo.losses(cut.data)
    text = "\n".join(undo.loss_text(rows, unstarted=True))
    assert "다음 기록이 운영 데이터에서 빠집니다" in text and "- 새 판정 1건" in text
    aside, notes = undo.put_back(cut.data, cut.checkout, undo.loss_digest(rows), unattended)
    assert new not in recorded(cut.ledger) and new in recorded(aside / copies.LEDGER.format("sample"))
    assert undo.UNSTARTED in notes


@pytest.mark.parametrize("unattended", [False, True], ids=["by a person", "by itself"])
def test_a_switched_upgrade_that_recorded_nothing_goes_back_without_a_question(cut, unattended):
    assert undo.losses(cut.data) == []
    undo.ready(cut.data, cut.checkout)
    aside, _ = undo.put_back(cut.data, cut.checkout, unattended=unattended)
    assert aside.is_dir() and recorded(cut.ledger) == {f"{copies.RUN}-1"} and cut.places(1) == [live.PASS]


def test_more_verdicts_than_a_damaged_copy_had_are_a_record_too(cut):
    record(cut.ledger, f"{copies.RUN}-2", live.REJECT)
    copies.damage(cut.kept / copies.LEDGER.format("sample"), "decisions")
    assert "판정 1건이 늘었으나" in "\n".join(undo.loss_text(undo.losses(cut.data)))
    with pytest.raises(undo.LossNotAccepted):
        undo.put_back(cut.data, cut.checkout, unattended=True)


def test_a_change_of_the_settings_is_asked_about_when_a_person_returns():
    changed, new, told = dict(kind=undo.upgrade_changes.CHANGED), dict(kind="verdict"), dict(kind="job_changed", told=True)
    assert undo._asked([changed, new, told], "switching", False) == [changed, new, told]
    assert undo._asked([changed, new, told], "switching", True) == [new]
    assert undo._asked([changed, new, told], "starting", True) == [changed, new]


@pytest.mark.parametrize("running", [True, False])
def test_a_journal_that_is_gone_again_ends_only_the_look_after_the_stop(tmp_path, monkeypatch, running):
    """The space is measured while the service writes (seen in a hosted life: the upgrade was refused over such a file)."""
    (tmp_path / "ledger.sqlite").write_bytes(b"1234")
    monkeypatch.setattr(undo.os, "walk", lambda *a, **kw: [(str(tmp_path), [], ["ledger.sqlite", "ledger.sqlite-journal"])])
    if running:
        assert [path.name for path, _ in undo._scan(tmp_path, running=True)] == ["ledger.sqlite"]
    else:
        with pytest.raises(FileNotFoundError):
            list(undo._scan(tmp_path))


# ---------- the commands ----------

GUARD = 'if (starting and phase == "switching") or'


@pytest.fixture
def site(tmp_path):
    """The earlier version is one like the published: it does not look at the record of an upgrade when it starts."""
    made = upgrades.Installation(tmp_path)
    prepared = made.checkout / "deploy/prepared.py"
    text = prepared.read_text(encoding="utf-8")
    assert text.count(GUARD) == 1
    prepared.write_text(text.replace(GUARD, "if"), encoding="utf-8")
    made.previous = made.commit()
    try:
        made.start()
        yield made
    finally:
        made.run("deploy/teamctl", "stop", check=False)


def stop_at_the_switch(site, before=":", end="kill -KILL $PPID"):
    """The git of this installation ends the upgrade at its ``git checkout --detach``, once."""
    done = site.checkout.parent / "stopped"
    rollback.script(site.checkout.parent / "bin" / "git", f"""#!/usr/bin/env bash
if [[ "$1 $2" == "checkout --detach" && ! -e '{done}' ]]; then
    touch '{done}'
    {before}
    {end}
    exit 1
fi
exec /usr/bin/git "$@"
""")


def judged(site, verdict):
    """One more verdict of the inspection that is there, in the words of its own record. Returns its number."""
    new = f"{site.seeded['run']}-99"
    with closing(sqlite3.connect(site.ledger, timeout=30)) as db, db:
        body = json.loads(db.execute("select body from decisions limit 1").fetchone()[0])
        db.execute("insert into decisions(id,at,body) values(?,?,?)", (
            new, LATER, json.dumps(dict(body, decisionId=new, name="99.png", verdict=verdict, time=LATER))))
    return new


def left(site):
    return (site.data / ".before-upgrade").exists(), (site.checkout / ".team-previous").exists(), bool(site.kept_aside())


def printed(text):
    return [line.strip() for line in text.splitlines() if line.startswith("  MV_DATA=")][-1]


def by_hand(site, command):
    return site.run("env", "-u", "MV_DATA", "bash", "-c", command, check=False)


def kept_tool(site):
    return site.run(site.checkout / ".team-previous/tools/upgrade", "--return", site.checkout, site.checkout / "deploy/teamctl")


@VERDICTS
def test_an_upgrade_that_ended_before_the_switch_leaves_the_data_where_it_is(site, verdict):
    release = site.release("deploy/install", INSTALLS)
    stop_at_the_switch(site)
    assert site.upgrade(release).returncode == -9
    assert undo.record(site.data)["phase"] == "switching" and site.head() == site.previous
    site.run("deploy/teamctl", "start")
    assert site.health() == 200
    new = judged(site, verdict)
    calls = site.calls()

    refused = site.upgrade(release)
    assert refused.returncode == 1 and undo.BEFORE_SWITCH in refused.stderr, (refused.stdout, refused.stderr)
    assert "정리한 뒤 업그레이드를 다시 실행하십시오" in refused.stderr
    ended = by_hand(site, printed(refused.stderr))
    assert ended.returncode == 0, (ended.stdout, ended.stderr)
    assert "데이터를 그대로 두었습니다" in ended.stdout and "뒤에 남은 판정 1건도 그대로" in ended.stdout
    assert "새 버전" not in ended.stdout and f"이전 버전이 실행 중입니다: {site.previous}" in ended.stdout
    assert site.calls() == calls, "the service ran and was not touched"
    assert new in recorded(site.ledger) and left(site) == (False, False, False)

    done = site.upgrade(release)
    assert done.returncode == 0, (done.stdout, done.stderr)
    assert site.head() == release and new in recorded(site.ledger)


def test_ending_it_starts_the_earlier_version_where_none_runs(site):
    stop_at_the_switch(site)
    assert site.upgrade(site.release("deploy/install", INSTALLS)).returncode == -9
    calls = site.calls()
    ended = kept_tool(site)
    assert site.calls() == [*calls, "start"] and "도 그대로" not in ended.stdout
    assert left(site) == (False, False, False)
    site.returned()


def test_an_upgrade_whose_switch_fails_whole_takes_nothing_back(site):
    stop_at_the_switch(site, end=":")
    done = site.upgrade(site.release("deploy/install", INSTALLS))
    assert done.returncode == 1 and undo.BEFORE_SWITCH in done.stdout, (done.stdout, done.stderr)
    assert "함께 되돌립니다" not in done.stderr and f"이전 버전이 실행 중입니다: {site.previous}" in done.stdout
    assert site.calls() == ["start", "stop", "start"] and not site.kept_aside()
    site.returned()


def test_a_checkout_that_was_cut_short_is_no_untouched_installation(site):
    """Some files of the new release lie there, git still names the earlier commit: the data is compared, and a person decides."""
    rollback.script(site.checkout / "deploy/added", "#!/bin/sh\n")
    release = site.release("deploy/install", INSTALLS)
    stop_at_the_switch(site, "echo half > deploy/added; echo '# half' >> deploy/install")
    assert site.upgrade(release).returncode == -9 and site.head() == site.previous
    site.run("deploy/teamctl", "start")
    assert site.health() == 200
    new = judged(site, live.REJECT)
    listed = site.run(site.checkout / ".team-previous/tools/upgrade", "--return", site.checkout, site.checkout / "deploy/teamctl",
                      check=False)
    assert listed.returncode == 3, (listed.stdout, listed.stderr)
    assert "운영 데이터에서 빠집니다" in listed.stdout and "- 새 판정 1건" in listed.stdout and site.health() == 200
    assert new in recorded(site.ledger)
    back = by_hand(site, printed(listed.stdout))
    assert back.returncode == 0, (back.stdout, back.stderr)
    kept, = site.kept_aside()
    assert f"되돌리기 전의 데이터는 {kept}에 남겨" in back.stdout and "새 버전에서 기록한" not in back.stdout
    ledger, = kept.glob("projects/*/v2/line-decisions.sqlite")
    assert new in recorded(ledger)
    assert not (site.checkout / "deploy/added").exists(), "the next upgrade would call it a change of somebody"
    site.returned()


def test_an_earlier_commit_checked_out_by_hand_is_no_untouched_installation(site):
    """The installer ran, so the runtimes and the data may be of the new release although the folder is as clean as before."""
    release = site.release("deploy/install", "#!/bin/sh\nkill -KILL $PPID\n")
    assert site.upgrade(release).returncode == -9
    site.run("git", "checkout", "-q", "--detach", site.previous)
    back = kept_tool(site)
    assert undo.BEFORE_SWITCH not in back.stdout and f"이전 버전으로 되돌리고 서비스를 시작했습니다: {site.previous}" in back.stdout
    site.returned()


def test_a_record_stops_the_return_by_itself_and_no_version_is_started(site):
    new = "in between"
    release = site.release("deploy/install", f"""#!/bin/sh
.team-backend/bin/python - <<'END'
import json, sqlite3
with sqlite3.connect({str(site.ledger)!r}) as db:
    db.execute("insert into decisions(id,at,body) values('in between','{LATER}',?)", (json.dumps(
        dict(decisionId="in between", name="image.jpg", verdict="불합격", time="{LATER}")),))
END
exit 7
""")
    done = site.upgrade(release)
    assert done.returncode == 7 and "- 새 판정 1건" in done.stderr, (done.stdout, done.stderr)
    assert done.stderr.splitlines()[-1] == NONE_RUNS and site.health() is None
    assert new in recorded(site.ledger) and undo.record(site.data)["phase"] == "switching"
    assert re.search(r"--accept-loss [0-9a-f]{16}", done.stderr)
    back = by_hand(site, printed(done.stderr))
    assert back.returncode == 0, (back.stdout, back.stderr)
    site.returned()


def test_the_lock_of_a_killed_git_is_named_before_anything_is_changed(site):
    release, command = upgrades.opened(site)
    lock = site.checkout / ".git/index.lock"
    lock.touch()
    calls = site.calls()
    done = site.run(*command, check=False)
    assert done.returncode == 1 and str(lock) in done.stderr and "아무것도 바꾸지 않았습니다" in done.stderr, (done.stdout, done.stderr)
    assert site.calls() == calls and site.head() == release
