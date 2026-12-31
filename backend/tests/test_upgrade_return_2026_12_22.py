"""Acceptance: verdicts are compared before and after an upgrade, and the installation returns by itself.

A real server, real inspection records and the real upgrade tool in scratch folders (the installation of
test_acceptance_rollback_2026_12_22). The next release is the same code with one deliberate change. Every return is
checked the same way: the previous code is checked out, its server answers, an administrator can log in with the old
password and reads the inspection recorded before the upgrade.
"""
from contextlib import closing, contextmanager
import json
import os
import pty
import re
import sqlite3
import tarfile
from pathlib import Path

import httpx
import pytest

from backend import upgrade_comparison
from backend.tests import test_acceptance_rollback_2026_12_22 as rollback

pytestmark = rollback.pytestmark
REPO = rollback.REPO
JUDGE = "backend/engine/patch_inspection.py"
RULE = 'hits = candidates(records, meta["threshold"])'


class Installation(rollback.Site):
    def __init__(self, tmp):
        super().__init__(tmp)
        done = self.run(".team-backend/bin/python", REPO / "backend" / "tests" / "upgrade_site.py", self.data,
                        PYTHONPATH=str(self.checkout))
        self.seeded = json.loads(done.stdout.splitlines()[-1])
        self.project = f"/api/v2/projects/{self.seeded['project']}"
        self.ledger, = self.data.glob("projects/*/v2/line-decisions.sqlite")
        self.env["MV_UPGRADE_START_WAIT"] = "90"

    def withheld(self):
        assistant = self.data / "assistant" / "assistant.sqlite"
        return [(assistant, "insert or replace into settings(id,config,secret) values(?,?,?)", (1, "{}", "assistant-key")),
                (assistant, "insert or replace into local_secret(id,secret) values(?,?)", (1, "local-assistant-key")),
                (self.ledger, "insert or replace into hook(id,url,secret) values(?,?,?)",
                 (1, "https://127.0.0.1:9/verdicts", "signing-secret"))]

    def start(self):
        self.run("deploy/teamctl", "start")
        assert self.health() == 200, self.log.with_name("service.log.server").read_text()[-3000:]
        # What a backup leaves out on purpose, so a return may not come from the backup: the key of the assistant and
        # the receiver of the verdicts with its signing secret. The certificate key and two secret files are there too.
        for store, statement, row in self.withheld():
            with closing(sqlite3.connect(store)) as db, db:
                db.execute(statement, row)
        self.before = self.records()

    def source(self, name):
        return (REPO / name).read_text(encoding="utf-8")

    @contextmanager
    def browser(self):
        origin = f"https://localhost:{self.port}"
        with httpx.Client(base_url=origin, verify=rollback.ssl.create_default_context(cadata=self.certificate.decode()),
                          headers={"Origin": origin}, trust_env=False, timeout=60) as client:
            client.post("/api/session/login", json={"username": "admin", "password": rollback.PASSWORD}).raise_for_status()
            client.headers["X-CSRF-Token"] = client.cookies["__Host-mv-csrf"]
            yield client

    def records(self):
        with self.browser() as client:
            rows = client.get(f"{self.project}/inspections/{self.seeded['run']}/photos").raise_for_status().json()["items"]
        assert [row["verdict"] for row in rows] == self.seeded["verdicts"]
        return rows

    def upgrade(self, release, **options):
        return rollback.upgrade(self, release, check=False, **options)

    def report(self):
        return upgrade_comparison.recent(self.data)[0]

    def returned(self):
        """The previous release runs on the previous data and nothing of the attempt is left behind."""
        assert self.head() == self.previous
        assert self.run("git", "status", "--porcelain").stdout == ""
        assert self.health() == 200, self.log.with_name("service.log.server").read_text()[-3000:]
        assert self.records() == self.before
        assert (self.data / "tls" / "server.key").read_bytes() == self.key
        assert (self.data / "mail password").read_text() == "mail-relay-secret"
        assert (self.data / "secrets" / "note").read_text() == "kept in secrets"
        for store, statement, row in self.withheld():
            table, columns = re.search(r"into (\w+)\((.+?)\)", statement).groups()
            with closing(sqlite3.connect(store)) as db:
                assert db.execute(f"select {columns} from {table}").fetchall() == [row]
        assert not (self.data / ".before-upgrade").exists() and not (self.checkout / ".team-previous").exists()

    def kept_aside(self):
        return list(self.data.parent.glob("team data.after-upgrade-*"))


@pytest.fixture
def site(tmp_path):
    made = Installation(tmp_path)
    try:
        made.start()
        yield made
    finally:
        made.run("deploy/teamctl", "stop", check=False)


def lenient(site):
    """A release that lets the three rejected photos through."""
    text = site.source(JUDGE)
    assert text.count(RULE) == 1
    return site.release(JUDGE, text.replace(RULE, 'hits = candidates(records, meta["threshold"] + .4)'))


def test_a_new_pass_blocks_the_switch_and_only_its_own_approval_lets_it_through(site):
    release = lenient(site)
    done = site.upgrade(release)
    assert done.returncode == upgrade_comparison.BLOCKED, (done.stdout, done.stderr)
    assert "Team service started at" not in done.stdout
    assert "새로 합격 3장" in done.stdout and "불합격 → 재검(모델은 합격 후보)" in done.stdout
    assert f"이전 버전으로 되돌리고 서비스를 시작했습니다: {site.previous}" in done.stdout
    site.returned()
    assert not site.kept_aside()
    report = site.report()
    assert (report["result"], report["outcome"]) == ("blocked", "returned")
    assert sorted(item["name"] for item in report["blocks"]) == ["3.png", "4.png", "5.png"]
    assert {item["kind"] for item in report["blocks"]} == {"new_pass"}

    upgrade_comparison.approve(site.data, report["id"], "admin", "경계 사진 세 장을 직접 확인함")
    done = site.upgrade(release)
    assert done.returncode == 0, (done.stdout, done.stderr)
    assert "관리자가 승인해 계속합니다" in done.stdout
    assert site.head() == release and site.health() == 200
    assert (site.report()["result"], site.report()["outcome"]) == ("overridden", "opened")


BROKEN_INSTALL = """#!/bin/sh
# Like a package installation that dies half way: the runtime is already damaged.
rm -f .team-backend/bin/python
echo no packages >&2
exit 7
"""


@pytest.mark.parametrize("name,text", [
    ("deploy/install", BROKEN_INSTALL),
    ("backend/team_restore.py", rollback.MIGRATION_FAILS),
    ("backend/team_server.py", "raise SystemExit('the new server does not start')\n"),
], ids=["install fails and damages the runtime", "migration fails", "the service does not start"])
def test_a_step_that_fails_after_the_switch_returns_code_and_data(site, name, text):
    release = site.release(name, text)
    done = site.upgrade(release, MV_UPGRADE_START_WAIT="30")
    assert done.returncode not in (0, upgrade_comparison.BLOCKED), (done.stdout, done.stderr)
    assert "이전 코드와 데이터로 함께 되돌립니다" in done.stderr
    assert f"이전 버전으로 되돌리고 서비스를 시작했습니다: {site.previous}" in done.stdout, (done.stdout, done.stderr)
    site.returned()
    assert not site.kept_aside()


def test_a_migration_that_changes_data_before_it_fails_leaves_no_trace(site):
    photo, = site.data.glob(f"projects/*/v2/inspections/{site.seeded['run']}/1")
    before = photo.read_bytes()
    # The tool that makes the backup is the one that migrates.
    release = site.release("backend/team_restore.py", f"""
import sys
if __name__ == "__main__" and sys.argv[1] == "migrate":
    import sqlite3
    with open({str(photo)!r}, "r+b") as stream:
        stream.write(b"written over in place")
    with sqlite3.connect({str(site.ledger)!r}) as db:
        db.execute("drop table decisions")
        db.execute("delete from hook")
    with sqlite3.connect({str(site.data / "assistant" / "assistant.sqlite")!r}) as db:
        db.execute("delete from settings")
        db.execute("drop table local_secret")
    for name in ("tls/server.key", "secrets/note", "mail password"):
        with open({str(site.data)!r} + "/" + name, "w") as stream:
            stream.write("gone")
    sys.exit(5)
""" + site.source("backend/team_restore.py"))
    done = site.upgrade(release)
    assert done.returncode == 5, (done.stdout, done.stderr)
    assert "새 버전이 고쳐 쓴 파일 1개를 업그레이드 전 백업에서 가져왔습니다." in done.stdout
    site.returned()
    assert photo.read_bytes() == before


def test_a_release_that_cannot_judge_is_a_missing_comparison(site):
    release = site.release(JUDGE, site.source(JUDGE).replace(
        "    size, stride = meta[\"patchSize\"], meta[\"stride\"]\n", "    raise RuntimeError('no judgement')\n"))
    done = site.upgrade(release)
    assert done.returncode == upgrade_comparison.BLOCKED, (done.stdout, done.stderr)
    kinds = {item["kind"] for item in site.report()["blocks"]}
    assert "too_few" in kinds and kinds <= {"not_compared", "too_few"}
    site.returned()


def test_settings_that_cannot_be_read_stop_the_upgrade_and_an_approval_goes_on_without_a_comparison(site):
    """The report names the folder, and says of its approval that no project is compared."""
    broken = site.data / "projects" / "line-b-0badc0de"
    (broken / "v2").mkdir(parents=True)
    (broken / "project.json").write_text('{"id":"0badc0de","name":"B","task":"classification"}')
    (broken / "v2" / "state.json").write_text("{")
    release = lenient(site)
    done = site.upgrade(release)
    assert done.returncode == upgrade_comparison.BLOCKED, (done.stdout, done.stderr)
    assert upgrade_comparison.WITHOUT_TEXT in done.stdout and site.calls() == ["start"]
    report = site.report()
    finding, = report["blocks"]
    assert (report["result"], finding["kind"]) == ("blocked", "capture_failed")
    assert "프로젝트 폴더 line-b-0badc0de의 설정을 읽지 못했습니다" in finding["cause"]
    upgrade_comparison.approve(site.data, report["id"], "admin", "라인 B의 설정이 깨진 것을 확인함")
    done = site.upgrade(release)
    assert "어느 프로젝트의 판정도 대조하지 않았습니다" in done.stdout, (done.stdout, done.stderr)
    assert "새로 합격" not in done.stdout  # nobody was told of the three photos this release lets through


@pytest.mark.parametrize("name,failing", [
    ("backend/team_restore.py", """import sys
if __name__ == "__main__" and sys.argv[1] == "backup":
    sys.exit("disk error")
"""),
    # Enough room when the upgrade was checked, too little once the service stands still.
    ("backend/disk_space.py", """
import sys
if sys.argv[1:2] == ["backup"]:
    def capacity(path):
        return 10 * 1024**4, 0, 5 * 1024**3
""")], ids=["the tool fails", "too little space"])
def test_a_backup_that_fails_starts_the_untouched_service_again(site, name, failing):
    source = site.source(name)
    done = site.upgrade(site.release(name, source + failing if name.endswith("space.py") else failing + source))
    assert done.returncode == 1 and "The backup before the upgrade failed" in done.stderr, (done.stdout, done.stderr)
    assert ("디스크" in done.stderr) == name.endswith("space.py"), done.stderr
    assert f"이전 버전이 실행 중입니다: {site.previous}" in done.stdout
    assert site.calls() == ["start", "stop", "start"]
    assert not [path for path in (site.data / "backups").iterdir() if ".tar" in path.name or path.name.startswith(".backup-")]
    site.returned()


def test_a_check_that_fails_only_after_the_stop_starts_the_untouched_service_again(site, tmp_path):
    release = site.release("backend/team_upgrade_precheck.py", f"""
import pathlib, sys
if __name__ == "__main__":  # the tool that makes the backup imports this file
    seen = pathlib.Path({str(tmp_path / "checked once")!r})
    if seen.exists():
        sys.exit(3)
    seen.touch()
    sys.exit()
""" + site.source("backend/team_upgrade_precheck.py"))
    done = site.upgrade(release)
    assert done.returncode == 3, (done.stdout, done.stderr)
    assert f"이전 버전이 실행 중입니다: {site.previous}" in done.stdout
    assert site.calls() == ["start", "stop", "start"]
    assert not list((site.data / "backups").glob("*.tar.gz"))
    site.returned()


@pytest.mark.skipif(hasattr(os, "geteuid") and os.geteuid() == 0, reason="root writes into a read-only folder")
def test_a_checkout_that_cannot_be_switched_returns(site):
    release = lenient(site)
    folder = (site.checkout / JUDGE).parent
    folder.chmod(0o555)
    try:
        done = site.upgrade(release)
    finally:
        folder.chmod(0o755)
    assert done.returncode not in (0, upgrade_comparison.BLOCKED), (done.stdout, done.stderr)
    assert "새 버전의 파일을 모두 바꾸지 못했습니다" in done.stderr
    assert f"이전 버전으로 되돌리고 서비스를 시작했습니다: {site.previous}" in done.stdout, (done.stdout, done.stderr)
    site.returned()


REVISION = 'revision = os.getenv("MV_RUNNING_REVISION") or None'


@pytest.mark.parametrize("said", ["None", repr("0" * 40)], ids=["no revision", "another revision"])
def test_a_server_that_does_not_name_the_new_revision_has_not_started(site, said):
    text = site.source("backend/team_server.py")
    assert text.count(REVISION) == 1
    done = site.upgrade(site.release("backend/team_server.py", text.replace(REVISION, f"revision = {said}")))
    assert done.returncode == 1, (done.stdout, done.stderr)
    assert "Team service started at" not in done.stdout and "시작한 버전이 아닌 서버가 응답합니다" in done.stderr
    assert f"이전 버전으로 되돌리고 서비스를 시작했습니다: {site.previous}" in done.stdout
    site.returned()


ASKING_INSTALL = """#!/bin/sh
# Like the real installer: it asks at a terminal and leaves a mark of what it was told to install.
if [ -t 0 ]; then echo "asked at a terminal" >&2; fi
if read -r answer; then echo "waited for an answer" >&2; fi
env > "$SERVICE_LOG.install"
"""


def test_an_upgrade_asks_nothing_uses_the_settings_of_the_service_and_survives_the_receiver_check(site, tmp_path):
    cache = tmp_path / "weights outside"
    service = Path(site.env["HOME"]) / ".config" / "modu-team" / "env"
    service.write_text(service.read_text() + f"PRETRAINED_WEIGHTS_CACHE_DIR={cache}\n"
                       "MODU_WEBHOOK_ALLOWLIST=192.0.2.19/32\nMV_INSPECTION_DEVICE=cpu\n")
    site.release("deploy/install", ASKING_INSTALL)
    site.run("git", "checkout", "-q", "-")
    receivers = site.source("backend/webhook_transport.py")
    call = "    list_refused(parser.parse_args().data)\n"
    assert receivers.count(call) == 1
    rollback.script(site.checkout / "backend" / "webhook_transport.py", receivers.replace(
        call, f"""    open({str(tmp_path / "receivers")!r}, "w").write(os.environ["MODU_WEBHOOK_ALLOWLIST"])
    import sqlite3
    raise sqlite3.OperationalError("no such table: hook")
"""))
    release = site.commit()
    site.run("git", "checkout", "-q", "--detach", site.previous)

    terminal, ours = pty.openpty()
    try:
        done = rollback.subprocess.run(
            [REPO / "deploy" / "upgrade", site.checkout, site.checkout / "deploy" / "teamctl", release], cwd=site.checkout,
            env={**site.env, "MODU_WEBHOOK_ALLOWLIST": "a value of this shell"}, stdin=ours, capture_output=True,
            text=True, timeout=240)
    finally:
        os.close(terminal)
        os.close(ours)
    assert done.returncode == 0, (done.stdout, done.stderr)
    assert "asked at a terminal" not in done.stderr and "waited for an answer" not in done.stderr
    told = dict(line.partition("=")[::2] for line in site.log.with_name("service.log.install").read_text().splitlines())
    assert (told["PRETRAINED_WEIGHTS_CACHE_DIR"], told["MV_INSPECTION_DEVICE"], told["MV_DEVICE"], told["MV_YES"]) == (
        str(cache), "cpu", "cpu", "1")
    assert (tmp_path / "receivers").read_text() == "192.0.2.19/32"
    assert "판정 통보 주소를 확인하지 못했습니다" in done.stderr and "no such table: hook" in done.stderr
    assert f"Team service started at {release}" in done.stdout
    assert site.head() == release and site.health() == 200


NONE_RUNS = "지금 실행 중인 버전이 없으므로 라인은 모든 부품을 재검으로 보내십시오."


def digest_of(done):
    return re.search(r"--accept-loss ([0-9a-f]{16})", done.stdout).group(1)


def test_after_new_records_only_a_person_returns_and_sees_what_is_lost(site):
    release = site.release("deploy/install", "#!/bin/sh\nexit 0 # new\n")
    done = site.upgrade(release)
    assert done.returncode == 0, (done.stdout, done.stderr)
    tool = [site.checkout / "deploy" / "upgrade", "--return"]
    place = [site.checkout, site.checkout / "deploy" / "teamctl"]

    # The new server judges parts; a person finds a reject among the photos the model would have passed.
    with site.browser() as client:
        photo, = site.data.glob(f"projects/*/v2/inspections/{site.seeded['run']}/1")
        sent = client.post(f"{site.project}/models/{site.seeded['model']}/inspections/upload",
                           files=[("files", ("new part.png", photo.read_bytes() + b"\0", "image/png"))])
        assert sent.status_code == 202, sent.text
        run = f"{site.project}/inspections/{sent.json()['id']}"
        for _ in range(600):
            facts = client.get(run).json()
            if facts["state"] in ("completed", "needs_review", "failed"):
                break
            rollback.time.sleep(.1)
    first = site.run(*tool, *place, check=False)
    assert first.returncode == 3 and "새 판정 1건" in first.stdout, (first.stdout, first.stderr)
    assert site.head() == release and site.health() == 200
    with site.browser() as client:
        row, = client.get(run + "/photos").json()["items"]
        said = client.post(f"{run}/photos/{row['id']}/decision", json={
            "decision": "NG", "revision": 0, "policyRevision": facts["policyRevision"]})
        assert said.status_code == 200, said.text

    # The list the person saw is out of date: nothing is returned and the new one names the miss.
    stale = site.run(*tool, "--accept-loss", digest_of(first), *place, check=False)
    assert stale.returncode == 3, (stale.stdout, stale.stderr)
    assert "새 판정 1건" in stale.stdout and "놓침으로 확인한 불량 1건" in stale.stdout
    assert site.head() == release and site.health() == 200
    assert stale.stdout.splitlines()[-1] == f"새 버전이 실행 중입니다: {release}"
    # What a person rejected is named, and before every count.
    named = stale.stdout.index("사람이 불합격으로 판정한 기록 1건이 사라집니다")
    assert named < stale.stdout.index("new part.png") < stale.stdout.index("새 판정 1건")
    listed = json.loads(Path(re.search(r"전체 목록: (.+)", stale.stdout).group(1)).read_text())["records"]
    assert listed[0]["reject"] is True
    assert {(item["kind"], item["name"]) for item in listed if item["kind"] in ("verdict", "miss")} == {
        ("verdict", "new part.png"), ("miss", "new part.png")}

    done = site.run(*tool, "--accept-loss", digest_of(stale), *place, check=False)
    assert done.returncode == 0, (done.stdout, done.stderr)
    site.returned()
    kept, = site.kept_aside()
    ledger, = kept.glob("projects/*/v2/line-decisions.sqlite")
    with sqlite3.connect(ledger) as db:
        assert db.execute("select count(*) from decisions").fetchone() == (7,)
    assert site.report()["outcome"] == "returned_by_person"


def test_records_made_before_the_start_was_confirmed_stop_the_automatic_return(site):
    """The new server judged a part and then died: a return would lose that verdict, so nobody returns by himself."""
    server = site.source("backend/team_server.py")
    release = site.release("backend/team_server.py", f"""
import json, sqlite3, sys
if "serve" in sys.argv:
    with sqlite3.connect({str(site.ledger)!r}) as db:
        at, body = db.execute("select at,body from decisions limit 1").fetchone()
        db.execute("insert or ignore into decisions(id,at,body) values('new',?,?)",
                   (at, json.dumps(dict(json.loads(body), decisionId="new"))))
    db.close()
    sys.exit("died after its first verdict")
""" + server.replace("from __future__ import annotations\n", ""))
    done = site.upgrade(release, MV_UPGRADE_START_WAIT="10")
    assert done.returncode != 0
    assert "자동으로 되돌리지 않았습니다" in done.stderr and "새 판정 1건" in done.stderr, done.stderr[-1500:]
    assert done.stderr.splitlines()[-1].endswith(NONE_RUNS)
    assert site.head() == release
    accepted = re.search(r"--accept-loss ([0-9a-f]{16})", done.stderr).group(1)
    back = site.run(site.checkout / ".team-previous" / "tools" / "upgrade", "--return", "--accept-loss", accepted,
                    site.checkout, site.checkout / "deploy" / "teamctl", check=False)
    assert back.returncode == 0, (back.stdout, back.stderr)
    site.returned()


# ---------- the kept ledger cannot be read ----------

SPOIL = """
for path in __import__("pathlib").Path({!r}).glob(".before-upgrade/data/projects/*/v2/line-decisions.sqlite"):
    path.write_bytes(b"no database " * 1000)
"""


def verdicts(folder):
    ledger, = folder.glob("projects/*/v2/line-decisions.sqlite")
    with closing(sqlite3.connect(ledger)) as db:
        return db.execute("select count(*) from decisions").fetchone()[0]


def test_an_upgrade_that_fails_goes_back_also_when_the_kept_ledger_does_not_open(site):
    """No version could run otherwise. The only ledger that can be read is in the data of the attempt, and that stays."""
    release = site.release("deploy/install", f"#!/bin/sh\n.team-backend/bin/python - <<'E'\n{SPOIL.format(str(site.data))}E\nexit 7\n")
    done = site.upgrade(release)
    assert done.returncode == 7, (done.stdout, done.stderr)
    assert f"이전 버전으로 되돌리고 서비스를 시작했습니다: {site.previous}" in done.stdout, (done.stdout, done.stderr)
    assert "되돌린 판정 기록 파일이 손상되어 있습니다" in done.stdout and "v2/line-decisions.sqlite · 파일을 열 수 없음" in done.stdout
    kept, = site.kept_aside()
    last = done.stdout.splitlines()[-1]
    assert "손상된 판정 기록 파일 1개를 복원하십시오." in last and last.endswith(f"되돌리기 전의 데이터는 {kept}에 있습니다.")
    assert site.head() == site.previous and site.health() == 200
    assert verdicts(kept) == len(site.seeded["verdicts"]) and str(kept) in done.stdout


def follow_both_ways(site, text):
    """The two commands of a message, exactly as they are printed: the copy is given up, then the backup is used."""
    first, second = [line for line in text.splitlines() if line.startswith("  MV_DATA=")]
    done = site.run("env", "-u", "MV_DATA", "bash", "-c", first)
    assert "되돌리기용 사본을 지웠습니다" in done.stdout and not (site.data / ".before-upgrade").exists()
    listed = site.run("env", "-u", "MV_DATA", "bash", "-c", second, check=False)
    assert listed.returncode == 3 and "--accept-loss" in listed.stdout, (listed.stdout, listed.stderr)


def test_no_version_runs_when_the_new_one_does_not_start_and_the_kept_ledger_is_broken(site):
    """Both ways back are whole commands, and the last line says what the line does meanwhile."""
    server = site.source("backend/team_server.py")
    release = site.release("backend/team_server.py", f"""
import sys
if "serve" in sys.argv:
{SPOIL.format(str(site.data)).replace(chr(10), chr(10) + "    ")}
    sys.exit("does not start")
""" + server.replace("from __future__ import annotations\n", ""))
    done = site.upgrade(release, MV_UPGRADE_START_WAIT="10")
    assert done.returncode != 0 and "자동으로 되돌리지 않았습니다" in done.stderr, (done.stdout, done.stderr)
    assert done.stderr.splitlines()[-1] == f"새 버전도 시작하지 못했습니다. {NONE_RUNS}"
    assert site.head() == release and site.health() is None
    follow_both_ways(site, done.stderr)


def test_a_new_version_stays_when_the_kept_ledger_does_not_open(site, tmp_path):
    """Its first start fails. The second one, after the decision not to return, does not."""
    server, once = site.source("backend/team_server.py"), tmp_path / "started once"
    release = site.release("backend/team_server.py", f"""
import pathlib, sys
if "serve" in sys.argv and not pathlib.Path({str(once)!r}).exists():
    pathlib.Path({str(once)!r}).touch()
{SPOIL.format(str(site.data)).replace(chr(10), chr(10) + "    ")}
    sys.exit("died at its first start")
""" + server.replace("from __future__ import annotations\n", ""))
    done = site.upgrade(release, MV_UPGRADE_START_WAIT="30")
    assert done.returncode != 0 and once.exists()
    assert "자동으로 되돌리지 않았습니다" in done.stderr and f"새 버전이 실행 중입니다: {release}" in done.stderr, done.stderr[-2500:]
    assert ".before-upgrade/data/projects/" in done.stderr and "--from-backup" in done.stderr
    assert site.head() == release and site.health() == 200
    assert "되돌리려면:" not in done.stderr, "a command that is refused is not offered"


def test_a_person_is_refused_before_the_service_stops_when_the_kept_ledger_does_not_open(site):
    release = site.release("deploy/install", "#!/bin/sh\nexit 0 # new\n")
    done = site.upgrade(release)
    assert done.returncode == 0, (done.stdout, done.stderr)
    exec(SPOIL.format(str(site.data)))
    calls = site.calls()
    tool, place = site.checkout / "deploy" / "upgrade", [site.checkout, site.checkout / "deploy" / "teamctl"]
    back = site.run(tool, "--return", *place, check=False)
    assert back.returncode == 1 and "line-decisions.sqlite(파일을 열 수 없음" in back.stderr, (back.stdout, back.stderr)
    assert "아무것도 바꾸지 않았습니다" in back.stderr
    assert site.calls() == calls and site.head() == release and site.health() == 200
    follow_both_ways(site, back.stderr)


def test_a_person_returns_to_a_ledger_with_a_damaged_page_after_the_question(site):
    release = site.release("deploy/install", "#!/bin/sh\nexit 0 # new\n")
    done = site.upgrade(release)
    assert done.returncode == 0, (done.stdout, done.stderr)
    kept, = site.data.glob(".before-upgrade/data/projects/*/v2/line-decisions.sqlite")
    with closing(sqlite3.connect(kept)) as db:
        size, = db.execute("pragma page_size").fetchone()
        page, = db.execute("select rootpage from sqlite_master where name='decisions'").fetchone()
    with kept.open("r+b") as stream:
        stream.seek((page - 1) * size)
        stream.write(b"\xff" * size)
    tool, place = site.checkout / "deploy" / "upgrade", [site.checkout, site.checkout / "deploy" / "teamctl"]
    first = site.run(tool, "--return", *place, check=False)
    assert first.returncode == 3 and "line-decisions.sqlite (파일이 손상됨)" in first.stdout, (first.stdout, first.stderr)
    back = site.run(tool, "--return", "--accept-loss", digest_of(first), *place, check=False)
    assert back.returncode == 0, (back.stdout, back.stderr)
    assert "되돌린 판정 기록 파일이 손상되어 있습니다" in back.stdout
    assert back.stdout.splitlines()[-1].endswith(f"새 버전의 데이터는 {site.kept_aside()[0]}에 있습니다.")
    assert site.head() == site.previous and site.health() == 200


# ---------- what is asked before the stop, and which version runs after it ----------

def opened(site):
    """An upgrade that went through, on an installation that stood on a branch. Returns (release, the command of a return)."""
    release = site.release("deploy/install", "#!/bin/sh\nexit 0 # new\n")
    site.run("git", "checkout", "-q", "-B", "installed", site.previous)
    done = site.upgrade(release)
    assert done.returncode == 0, (done.stdout, done.stderr)
    return release, [site.checkout / "deploy" / "upgrade", "--return", site.checkout, site.checkout / "deploy" / "teamctl"]


@pytest.mark.parametrize("branch", ["is gone", "is used by another folder", "has moved", "is there"])
def test_a_branch_that_cannot_be_put_back_does_not_end_a_return(site, tmp_path, branch):
    _, command = opened(site)
    if branch == "is gone":
        site.run("git", "branch", "-D", "installed")
        said = f"git -C {site.checkout} checkout -b installed {site.previous}"
    elif branch == "is used by another folder":
        site.run("git", "worktree", "add", "-q", tmp_path / "other", "installed")
        said = f"git -C {site.checkout} checkout installed"
    elif branch == "has moved":
        site.run("git", "branch", "-f", "installed", "HEAD")
        said = f"git -C {site.checkout} log --oneline {site.previous[:12]}..installed"
    calls = site.calls()
    done = site.run(*command, check=False)
    assert done.returncode == 0, (done.stdout, done.stderr)
    assert site.calls() == [*calls, "stop", "start"]
    site.returned()
    if branch == "is there":
        assert "브랜치" not in done.stdout and site.run("git", "branch", "--show-current").stdout == "installed\n"
        return
    asked, told = [line for line in done.stdout.splitlines() if "이전에 쓰던 브랜치 installed" in line]
    assert asked == told and said in told, "asked before the stop, and said again after the return"
    assert site.run("git", "branch", "--show-current").stdout == ""
    if branch == "is gone":   # the command as it is printed
        site.run("bash", "-c", told[told.index("git -C "):])
        assert site.run("git", "branch", "--show-current").stdout == "installed\n" and site.head() == site.previous


def write_over(site):
    """A photo is written into in place. The kept name shares its content, so the return needs the backup for it."""
    photo, = site.data.glob(f"projects/*/v2/inspections/{site.seeded['run']}/1")
    with photo.open("r+b") as stream:
        stream.write(b"written over in place")
    os.utime(photo, (1, 1))
    archive, = (site.data / "backups").glob("*.tar.gz")
    return archive


@pytest.mark.parametrize("archive", ["is gone", "is cut short", "lacks the file"])
def test_a_backup_that_is_needed_and_cannot_be_used_is_said_before_the_stop(site, archive):
    release, command = opened(site)
    path, calls = write_over(site), site.calls()
    if archive == "is gone":
        path.unlink()
    elif archive == "is cut short":
        path.write_bytes(path.read_bytes()[:2000])
    else:
        with tarfile.open(path, "w:gz"):
            pass
    done = site.run(*command, check=False)
    assert done.returncode == 1, (done.stdout, done.stderr)
    assert "고쳐 쓴 파일 1개를 업그레이드 전 백업에서 가져와야 합니다" in done.stderr and str(path) in done.stderr
    assert "아무것도 바꾸지 않았습니다" in done.stderr
    assert site.calls() == calls and site.head() == release and site.health() == 200


def controller(site, tmp_path, on, once):
    """The service controller of the installation, with something that happens at its first ``on``."""
    made, seen = tmp_path / "controller", tmp_path / "happened"
    rollback.script(made, f"""#!/usr/bin/env bash
if [[ $1 == {on} && ! -e '{seen}' ]]; then touch '{seen}'; {once}; fi
exec '{site.checkout}/deploy/teamctl' "$@"
""")
    return made


@pytest.mark.parametrize("fails", ["the stop", "the backup"])
def test_an_upgrade_that_stops_before_the_switch_without_a_version_says_what_the_line_does(site, tmp_path, fails):
    """Nothing was changed, and the previous version does not start again."""
    tool = site.release("backend/team_restore.py", "import sys\nif sys.argv[1:2] == ['backup']:\n    sys.exit('the archive cannot be written')\n"
                        + site.source("backend/team_restore.py"))
    broken = controller(site, tmp_path, "start", "exit 1")
    if fails == "the stop":
        broken.write_text(broken.read_text().replace("exec '", "if [[ $1 == stop ]]; then '" + str(site.checkout) + "/deploy/teamctl' stop; exit 1; fi\nexec '"))
    done = site.run(REPO / "deploy" / "upgrade", site.checkout, broken, tool, check=False, MV_UPGRADE_START_WAIT="5")
    assert done.returncode == 1 and site.head() == site.previous and site.health() is None, (done.stdout, done.stderr)
    assert ("The backup before the upgrade failed" in done.stderr) == (fails == "the backup")
    assert "코드와 데이터를 바꾸기 전이므로" in done.stderr and "이전 버전의 시작을 확인하지 못했습니다" in done.stderr
    assert done.stderr.splitlines()[-1] == "이전 버전이 실행 중인지 확인하지 못했습니다. 확인할 때까지 라인은 모든 부품을 재검으로 보내십시오."


def test_a_stop_before_the_switch_names_the_version_it_asked_to_start(site):
    """Nobody waits for the answer of the service, so only the request can be said."""
    tool = site.release("backend/team_restore.py", "import sys\nif sys.argv[1:2] == ['backup']:\n    sys.exit('the archive cannot be written')\n"
                        + site.source("backend/team_restore.py"))
    done = site.upgrade(tool, MV_UPGRADE_START_WAIT="0")
    assert site.health() == 200   # first: a server that has not announced itself yet could not be stopped at the end
    assert done.returncode == 1 and site.head() == site.previous, (done.stdout, done.stderr)
    assert done.stdout.splitlines()[-1] == f"이전 버전의 시작을 요청했습니다: {site.previous}"
    assert "실행 중입니다" not in done.stdout


def test_a_return_that_ends_before_the_exchange_starts_the_new_version_again(site, tmp_path):
    """The backup is there when it is asked about, and gone after the stop."""
    release, command = opened(site)
    path, calls = write_over(site), site.calls()
    command[-1] = controller(site, tmp_path, "stop", f"mv '{path}' '{path}.away'")
    done = site.run(*command, check=False)
    assert done.returncode == 1 and "백업에서 가져올 수 없어" in done.stderr, (done.stdout, done.stderr)
    assert "1개는 되돌릴 때 업그레이드 전 백업에서 가져옵니다" in done.stdout
    assert site.calls() == [*calls, "stop", "start"] and site.head() == release and site.health() == 200
    assert done.stderr.splitlines()[-1] == f"새 버전이 실행 중입니다: {release}"
    path.with_name(path.name + ".away").rename(path)
    done = site.run(*command, check=False)
    assert done.returncode == 0, (done.stdout, done.stderr)
    site.returned()


def test_a_return_that_is_cut_short_after_the_exchange_says_so_last_and_goes_on(site, tmp_path):
    _, command = opened(site)
    command[-1] = controller(site, tmp_path, "start", "exit 1")
    done = site.run(*command, check=False)
    assert done.returncode == 1, (done.stdout, done.stderr)
    *_, further, last = done.stderr.splitlines()
    assert last == "이전 버전이 실행 중인지 확인하지 못했습니다. 확인할 때까지 라인은 모든 부품을 재검으로 보내십시오."
    assert further.startswith("  MV_DATA=") and site.health() is None
    done = site.run("bash", "-c", further, check=False)
    assert done.returncode == 0, (done.stdout, done.stderr)
    site.returned()


def test_an_upgrade_whose_backup_is_gone_starts_the_new_version_again(site, tmp_path):
    """By itself: the first start writes a photo over and fails, and the backup that has it is gone."""
    server, once = site.source("backend/team_server.py"), tmp_path / "started once"
    release = site.release("backend/team_server.py", f"""
import pathlib, sys
if "serve" in sys.argv and not pathlib.Path({str(once)!r}).exists():
    pathlib.Path({str(once)!r}).touch()
    data = pathlib.Path({str(site.data)!r})
    photo, = data.glob("projects/*/v2/inspections/{site.seeded['run']}/1")
    with photo.open("r+b") as stream:
        stream.write(b"written over in place")
    for archive in (data / "backups").glob("*.tar.gz"):
        archive.unlink()
    sys.exit("died at its first start")
""" + server.replace("from __future__ import annotations\n", ""))
    done = site.upgrade(release, MV_UPGRADE_START_WAIT="30")
    assert done.returncode != 0 and once.exists()
    assert "자동으로 되돌리지 않았습니다" in done.stderr and "파일이 없음" in done.stderr, done.stderr[-2500:]
    assert done.stderr.splitlines()[-1] == f"새 버전이 실행 중입니다: {release}"
    assert site.head() == release and site.health() == 200


def test_a_second_project_folder_stops_before_the_service_stops_and_offers_no_approval(site):
    import shutil

    folder = site.ledger.parents[1]
    copy = folder.with_name(folder.name + "-copy")
    shutil.copytree(folder, copy)
    done = site.upgrade(lenient(site))
    said = done.stdout + done.stderr
    assert done.returncode == 5, said
    assert all(word in said for word in (f"‘{folder.name}’", f"‘{copy.name}’", "사본", "projects 폴더 밖으로")), said
    assert "--approve-comparison" not in said and "관리자가 승인한 뒤" not in said
    assert site.report()["result"] == "blocked"
    assert site.head() == site.previous and site.health() == 200 and site.calls() == ["start"]
    assert not site.kept_aside()
