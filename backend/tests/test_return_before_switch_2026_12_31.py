"""An upgrade that was ended by force after it had kept its copy (R808). The earlier version can have recorded verdicts since:
no phase on record says that nothing was, and data that was never exchanged is not put back at all."""
from contextlib import closing
import json
from pathlib import Path
import re
import shutil
import sqlite3
import tarfile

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
        assert not (made.checkout.parent / "touched").exists(), "a step went to the kept tool of an earlier release"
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


# ---------- an upgrade that a release before R808 began (K115) ----------

KEPT_TOOL = ".team-previous/tools/upgrade"
SAID = "앞선 버전의 도구로 시작했습니다"
WRITER = "2ab0b5103d"   # the last form without the word ``installing``: the upgrade of the reader's case


def of_an_earlier_release(data, checkout):
    """The record and the kept tools as the releases before the word ``installing`` left them: their list knows a verdict of the window,
    their shell shows it only after the switch, and their programs put the copy back without a look at it."""
    tools = checkout / ".team-previous/tools"
    if tools.is_dir():
        for name, now, then in (("upgrade_return.py", 'if phase == "switching" and unattended:\n        return [row',
                                 'if phase == "switching":\n        return [row for row in () if row'),
                                ("upgrade", '"phase": "(opened|switching)"', '"phase": "(opened)"')):
            text = (tools / name).read_text(encoding="utf-8")
            assert text.count(now) == 1, name
            (tools / name).write_text(text.replace(now, then), encoding="utf-8")
    facts = {key: value for key, value in undo.record(data).items() if key != "installing"}
    undo.write_record(data, checkout, facts, tools=undo._tools(tools))


def waiting_for_the_receiver(site):
    with closing(sqlite3.connect(site.ledger)) as db:
        return [row[:2] for table in ("hook", "outbox") for row in db.execute(f"select * from {table}")]   # not how often it was tried


def earlier_tools(revision, folder):
    """The tool of an upgrade and its programs, unchanged, as that revision has them, but for ``data_names.py``. It is the one of today:
    the releases that these programs are laid over are of today, and their backup reads names there that the earlier file lacks."""
    with tarfile.open(Path(__file__).parent / "fixtures/earlier_upgrade_tools.tar.xz") as kept:
        kept.extractall(folder, [one for one in kept if one.name.startswith(revision)], filter="data")
    names = folder / revision / "backend/data_names.py"
    if names.exists():
        shutil.copyfile(upgrades.REPO / "backend/data_names.py", names)
    return folder / revision


def begun_by(site, revision, stand_in=True):
    """The tools of that revision begin an upgrade and are ended by force at the switch. Their record, their kept tools, and then the
    earlier version once more, that starts without a look at them. ``stand_in``: the kept tool and its programs leave ``touched`` when
    a step reaches them, and end. Returns the release of the next attempt, which is one of today.

    The tools are those of the repository at that revision, kept in fixtures/earlier_upgrade_tools.tar.xz (``git show REVISION:FILE`` for
    deploy/upgrade and its programs), so that the record is one that they wrote and no history is needed."""
    today = site.release("deploy/added", "#!/bin/sh\n")
    tools = earlier_tools(revision, site.checkout.parent / "earlier")
    for file in (tools / "backend").iterdir():
        shutil.copyfile(file, site.checkout / "backend" / file.name)
    release = site.release("deploy/install", INSTALLS)
    stop_at_the_switch(site)
    ended = site.run(tools / "deploy/upgrade", site.checkout, site.checkout / "deploy/teamctl", release, check=False)
    facts = json.loads((site.data / ".before-upgrade/return.json").read_text(encoding="utf-8"))
    assert ended.returncode == -9 and facts["phase"] == "switching" and "installing" not in facts, (ended.stdout, ended.stderr)
    if stand_in:
        kept, touched = site.checkout / ".team-previous/tools", site.checkout.parent / "touched"
        for path in kept.iterdir():
            if path.name == "upgrade":
                rollback.script(path, f"#!/bin/sh\ntouch '{touched}'\nexit 9\n")
            elif path.suffix == ".py" and path.name != "prepared.py":   # the guard of the start is asked, and does no step
                path.write_text(f"open({str(touched)!r}, 'w')\nraise SystemExit(9)\n", encoding="utf-8")
        undo.write_record(site.data, site.checkout, facts, tools=undo._tools(kept))
    site.run("deploy/teamctl", "start")
    assert site.health() == 200
    return today


def cut_and_judged(site):
    return begun_by(site, WRITER), judged(site, live.REJECT)


def rejected_by_a_person(site, index):
    """Through the API of the running service."""
    with site.browser() as client:
        run = f"{site.project}/inspections/{site.seeded['run']}"
        policy = client.get(run).raise_for_status().json()["policyRevision"]
        row = client.get(f"{run}/photos").raise_for_status().json()["items"][index]
        client.post(f"{run}/photos/{row['id']}/decision", json=dict(
            decision="NG", override=True, revision=row["decisionRevision"], policyRevision=policy)).raise_for_status()
    return f"{site.seeded['run']}-{row['id']}"


def rejects(ledger):
    with closing(sqlite3.connect(ledger)) as db:
        return {key for key, body in db.execute("select id,body from decisions") if json.loads(body).get("humanVerdict") == "NG"}


def test_the_kept_tool_of_an_earlier_release_would_lose_the_verdict_without_a_word(site):
    """What the reader saw, so that the cases below stand on the same ground."""
    begun_by(site, WRITER, stand_in=False)
    assert rejected_by_a_person(site, 0) in rejects(site.ledger)
    done = kept_tool(site)
    assert "--accept-loss" not in done.stdout + done.stderr and not rejects(site.ledger), "nobody was asked"


def test_an_upgrade_begun_by_an_earlier_release_names_the_tool_that_runs(site):
    release = begun_by(site, WRITER)
    first = rejected_by_a_person(site, 0)
    calls, told = site.calls(), waiting_for_the_receiver(site)
    refused = site.upgrade(release)
    assert refused.returncode == 1 and SAID in refused.stderr and KEPT_TOOL not in refused.stderr, (refused.stdout, refused.stderr)
    command = printed(refused.stderr)
    assert f" {upgrades.REPO / 'deploy/upgrade'} --return " in command

    listed = by_hand(site, command)
    assert listed.returncode == 3 and "- 기존 판정에 사람이 남긴 확인 1건" in listed.stdout, (listed.stdout, listed.stderr)
    assert "전체 목록: " in listed.stdout and KEPT_TOOL not in listed.stdout + listed.stderr
    assert site.calls() == calls and rejects(site.ledger) == {first} and waiting_for_the_receiver(site) == told

    # The service goes on while the person reads (K117). One reject more is another list, and the consent was not for it.
    second = rejected_by_a_person(site, 1)
    again = by_hand(site, printed(listed.stdout))
    text = again.stdout + again.stderr
    assert again.returncode == 3 and "확인한 목록과 지금의 기록이 다릅니다" in text and "- 기존 판정에 사람이 남긴 확인 2건" in text, (
        again.stdout, again.stderr)
    assert KEPT_TOOL not in text and rejects(site.ledger) == {first, second}

    back = by_hand(site, printed(text))
    assert back.returncode == 0, (back.stdout, back.stderr)
    kept, = site.kept_aside()
    ledger, = kept.glob("projects/*/v2/line-decisions.sqlite")
    assert rejects(ledger) == {first, second} and not rejects(site.ledger)
    site.returned()


def test_the_consent_of_the_list_is_enough_when_nothing_was_recorded_since(site):
    release = begun_by(site, WRITER)
    first = rejected_by_a_person(site, 0)
    listed = by_hand(site, printed(site.upgrade(release).stderr))
    back = by_hand(site, printed(listed.stdout))
    assert listed.returncode == 3 and back.returncode == 0, (back.stdout, back.stderr)
    kept, = site.kept_aside()
    ledger, = kept.glob("projects/*/v2/line-decisions.sqlite")
    assert rejects(ledger) == {first}
    site.returned()


def test_a_record_of_the_first_tools_is_left_alone(site):
    """They kept their tool in the data folder and sealed nothing, so no tool of today can say whose it is: none of them runs."""
    release = begun_by(site, "d7cd1b7ff6", stand_in=False)
    first, tool = rejected_by_a_person(site, 0), ".before-upgrade/tools/upgrade"
    assert (site.data / tool).is_file()
    for done in (site.upgrade(release),
                 site.run(upgrades.REPO / "deploy/upgrade", "--return", site.checkout, site.checkout / "deploy/teamctl", check=False)):
        assert done.returncode == 1 and tool not in done.stdout + done.stderr and KEPT_TOOL not in done.stdout + done.stderr, (
            done.stdout, done.stderr)
        assert rejects(site.ledger) == {first} and (site.data / tool).is_file() and site.health() == 200


def test_a_script_that_was_exported_alone_is_named_as_it_was_started(site):
    release, new = cut_and_judged(site)
    alone = site.checkout.parent / "exported tool"
    alone.write_text((upgrades.REPO / "deploy/upgrade").read_text(encoding="utf-8"), encoding="utf-8")
    refused = site.run("bash", alone, site.checkout, site.checkout / "deploy/teamctl", release, check=False)
    assert refused.returncode == 1 and KEPT_TOOL not in refused.stderr, (refused.stdout, refused.stderr)
    listed = by_hand(site, printed(refused.stderr))
    assert " bash " in printed(refused.stderr) and " bash " in printed(listed.stdout)
    assert listed.returncode == 3 and "- 새 판정 1건" in listed.stdout and new in recorded(site.ledger), (listed.stdout, listed.stderr)


def end_the_way_back(site):
    """It goes as far as the code: there its program is ended by force, once, before the data is exchanged."""
    stopped = site.checkout.parent / "once"
    rollback.script(site.checkout.parent / "bin" / "git", f"""#!/usr/bin/env bash
if [[ "$1 $2" == "checkout -q" && ! -e '{stopped}' ]]; then touch '{stopped}'; kill -KILL $PPID; exit 1; fi
exec /usr/bin/git "$@"
""")
    return stopped


def test_a_return_that_is_cut_short_goes_on_with_the_tool_that_ran(site):
    """The way back can exchange the checkout and the tool in it, so its copy is named, and never the kept one."""
    _, new = cut_and_judged(site)
    listed = site.run(site.checkout / "deploy/upgrade", "--return", site.checkout, site.checkout / "deploy/teamctl", check=False)
    assert listed.returncode == 3 and "- 새 판정 1건" in listed.stdout, (listed.stdout, listed.stderr)
    stopped = end_the_way_back(site)
    ended = by_hand(site, printed(listed.stdout))
    assert stopped.exists() and ended.returncode and SAID in ended.stderr, (ended.stdout, ended.stderr)
    command = printed(ended.stderr)
    assert KEPT_TOOL not in ended.stdout + ended.stderr and " " + str(site.checkout / ".team-previous/running/upgrade") + " --return " in command
    assert undo.record(site.data)["phase"] == "returning"
    done = by_hand(site, command)
    assert done.returncode == 0, (done.stdout, done.stderr)
    kept, = site.kept_aside()
    ledger, = kept.glob("projects/*/v2/line-decisions.sqlite")
    assert new in recorded(ledger)
    site.returned()


def test_a_tool_alone_changes_nothing_without_its_programs(site):
    """The kept programs would put the copy back without a question, and would leave a pass of the window in its folder."""
    release, new = cut_and_judged(site)
    alone = site.checkout.parent / "alone"
    rollback.script(alone, (upgrades.REPO / "deploy/upgrade").read_text(encoding="utf-8") + "# of no commit that is here\n")
    rollback.script(site.checkout / "deploy/upgrade", "#!/bin/sh\nexit 9\n")
    calls = site.calls()
    refused = site.run(alone, "--return", site.checkout, site.checkout / "deploy/teamctl", check=False)
    assert refused.returncode == 1 and "아무것도 바꾸지 않았습니다" in refused.stderr and KEPT_TOOL not in refused.stderr, (refused.stdout, refused.stderr)
    assert site.calls() == calls and new in recorded(site.ledger)
    site.run("git", "checkout", "-q", "deploy/upgrade")
    again = site.run(alone, site.checkout, site.checkout / "deploy/teamctl", release, check=False)
    assert again.returncode == 1 and f" {alone} --return " in printed(again.stderr)
    listed = by_hand(site, printed(again.stderr))
    assert listed.returncode == 3 and "- 새 판정 1건" in listed.stdout, (listed.stdout, listed.stderr)


@pytest.mark.parametrize("phase", ["switching", "starting", "returning"])
@pytest.mark.parametrize("earlier", [True, False])
def test_no_sentence_names_the_kept_tool_of_an_earlier_release(cut, monkeypatch, phase, earlier):
    """Every place that prints the command for an unfinished upgrade: the refusal of the next one, and the start of the service."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("prepared", upgrades.REPO / "deploy/prepared.py")
    prepared = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(prepared)
    undo.mark(cut.data, cut.checkout, phase=phase, installing=True, asked=[])
    if earlier:
        of_an_earlier_release(cut.data, cut.checkout)
    for running in ("/tools of today/upgrade", None):
        monkeypatch.delenv("MV_RETURN_TOOL", raising=False)
        if running:
            monkeypatch.setenv("MV_RETURN_TOOL", running)
        with pytest.raises(undo.Refused) as refused:
            undo.room(cut.data, cut.checkout)
        said = [str(refused.value)]
        monkeypatch.chdir(cut.checkout)
        if phase != "starting":   # that service may start
            marker = cut.data / undo.MARKER_FILE
            if phase == "returning":
                marker.write_bytes(b"set aside in progress\n")
            with pytest.raises(ValueError) as stopped:
                prepared._unfinished(cut.data, True, False, False)
            marker.unlink(missing_ok=True)
            said.append(str(stopped.value))
            assert ("/deploy/upgrade --return" in said[1]) is (earlier and running is None)
        for one in said:
            assert (KEPT_TOOL in one) is not earlier and (SAID in one) is earlier, one
            assert ("bash '/tools of today/upgrade' --return" in one) is bool(earlier and running), one


def test_a_finished_upgrade_and_the_word_are_no_earlier_form():
    assert undo.begun_earlier(dict(phase="switching", openedAt=None)) and undo.begun_earlier(dict(phase="returning", asked=[]))
    assert not undo.begun_earlier(dict(phase="switching", openedAt=None, installing=False)) and not undo.begun_earlier(dict(phase="opened", openedAt=LATER))
    for word in (dict(openedAt=LATER), dict(installing=True), dict(installing=False, openedAt=LATER, finished=False)):   # K124
        assert undo.begun_earlier(dict(phase="returning", **word)) and not undo.begun_earlier(dict(phase="returning", asked=[], **word))


def test_the_places_that_can_name_the_kept_tool_are_these():
    """A new one has to ask ``begun_earlier`` as well, or say why not."""
    shell = (upgrades.REPO / "deploy/upgrade").read_text(encoding="utf-8")
    assert [line.strip() for line in shell.splitlines() if "$way/tools/upgrade" in line] == [
        "elif [[ -x $way/tools/upgrade ]]; then", "with=$way/tools/upgrade",
        'return_command "$way/tools/upgrade" "$digest" >&2']   # the end of an upgrade that this very tool began: the kept one is its copy
    module = (upgrades.REPO / "backend/upgrade_return.py").read_text(encoding="utf-8")
    assert module.count('TOOLS / "upgrade"') == 1 and module.count("_return_command(data, checkout, unfinished)") == 2 == module.count("_return_command(") - 1
    assert (upgrades.REPO / "deploy/prepared.py").read_text(encoding="utf-8").count("tools/upgrade") == 1


@pytest.mark.parametrize("writer", [None, WRITER], ids=["today", "an earlier release"])
def test_the_next_upgrade_over_a_cut_checkout_names_the_way_back(site, writer):
    """Its files stop the upgrade before the record is read (K120)."""
    if writer:
        release = begun_by(site, writer)
    else:
        release = site.release("deploy/install", INSTALLS)
        stop_at_the_switch(site)
        assert site.upgrade(release).returncode == -9
    install = site.checkout / "deploy/install"
    install.write_text(install.read_text(encoding="utf-8") + "# half\n", encoding="utf-8")
    calls = site.calls()
    refused = site.upgrade(release)
    assert refused.returncode == 1 and "아무것도 바꾸지 않았습니다" in refused.stderr and site.calls() == calls, (refused.stdout, refused.stderr)
    assert (SAID in refused.stderr) is bool(writer) is not (KEPT_TOOL in refused.stderr)
    back = by_hand(site, printed(refused.stderr))
    assert back.returncode == 0, (back.stdout, back.stderr)
    site.returned()


def test_a_file_somebody_changed_is_no_unfinished_upgrade(site):
    release = site.release("deploy/install", INSTALLS)
    install = site.checkout / "deploy/install"
    install.write_text(install.read_text(encoding="utf-8") + "# mine\n", encoding="utf-8")
    refused = site.upgrade(release)
    assert refused.returncode == 1 and "직접 고친 파일" in refused.stderr and "--return" not in refused.stderr


def test_the_tools_of_an_installation_speak_korean():
    """A sentence in English that is added to one of them is noticed here (K120, K122)."""
    said = re.compile(r"""\b(?:echo|printf|usage)\b[^"'#]*(["'])(.*?)\1|:\?([^}]*)\}""")
    found = []
    for name in ("install", "backup", "restore", "upgrade"):
        for number, line in enumerate((upgrades.REPO / "deploy" / name).read_text(encoding="utf-8").splitlines(), 1):
            for quoted in said.finditer(line.partition("  # ")[0]):
                words = quoted[2] or quoted[3] or ""
                if re.search(r"(?<![\w/=])[A-Za-z]{2,} [A-Za-z][A-Za-z_-]+(?![\w/])", re.sub(r"\$\([^)]*\)|\$\{[^}]*\}|\$\w+", "", words)) and not re.search("[가-힣]", words):
                    found.append(f"deploy/{name}:{number}: {words}")
    assert not found, found
    shell = (upgrades.REPO / "deploy/upgrade").read_text(encoding="utf-8")
    assert re.findall(r"^\s*git checkout .*", shell, re.M) == ['git checkout --detach -q "$next"  # both versions are named above, where the service stops']
