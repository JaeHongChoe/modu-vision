"""A return names every withdrawal and every changed rule it would undo, and runs nothing somebody has changed.

One change per entry of upgrade_changes.ENTRIES, made in the real stores of the product where there is one.
"""
from contextlib import closing
from importlib import import_module
import json
import math
import re
import shutil
import sqlite3
import subprocess
from pathlib import Path

import pytest

from backend import release_gate, server_settings, upgrade_changes, upgrade_return
from backend.api.v2 import approval_revision, inspection_retention, line_keys, photo_pages
from backend.engine.shared_accounts import AccountStore

pytestmark = pytest.mark.usefixtures("opened_release")

PROJECT, FOLDER, USER = "0123abcd", "line-0123abcd", "u1"
LEDGER = f"projects/{FOLDER}/v2/line-decisions.sqlite"
CATALOG = f"projects/{FOLDER}/v2/catalog.sqlite"
RUN = f"projects/{FOLDER}/v2/inspections/{'a' * 32}/run.sqlite"


def sql(path, *statements):
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(path)) as db, db:
        for statement in statements:
            db.execute(*((statement,) if isinstance(statement, str) else statement))


def settings(data, **fields):
    with closing(sqlite3.connect(data / CATALOG)) as db, db:
        row = db.execute("select body from meta where id=1").fetchone()
        db.execute("insert or replace into meta(id,body) values(1,?)", (json.dumps({**json.loads(row[0]), **fields}),))


@pytest.fixture
def site(tmp_path):
    """An installation with something in every store, kept a moment ago: (data folder, checkout)."""
    data, checkout = tmp_path / "data", tmp_path / "checkout"
    folder = data / "projects" / FOLDER
    (folder / "v2").mkdir(parents=True)
    (folder / "project.json").write_text(json.dumps(dict(id=PROJECT, name="검사")))
    (data / "projects" / "old-9999ffff").mkdir()
    (data / "projects" / "old-9999ffff" / "project.json").write_text(json.dumps(dict(id="9999ffff", name="지난 검사")))
    accounts = AccountStore(data / upgrade_changes.ACCOUNTS)
    with accounts._db() as db:
        db.execute("insert into users(id,username,salt,password_hash,administrator) values(?,?,?,?,0)",
                   (USER, "worker", "salt-value", "hash-value"))
        db.execute("insert into members values(?,?,'manager')", (PROJECT, USER))
        db.execute("insert into legacy_admin_grants values(?,?)", (PROJECT, USER))
        db.execute("insert into external_identities values('oidc','issuer','subject',?)", (USER,))
        db.execute("insert into sessions(token_hash,user_id,expires) values('session',?,9e9)", (USER,))
        db.execute("create table sso_accounts(user_id text primary key, origin text, approved integer, "
                   "password_login integer, at real, label text)")
        db.execute("insert into sso_accounts values(?,'created',1,1,0,'')", (USER,))
    # An installation that served a line holds a key. This release issues none, so the gate opens for this one line only.
    with pytest.MonkeyPatch.context() as release:
        release.setattr(release_gate, "LINE", True)
        line_keys.issue(data / "projects", PROJECT, "admin", "라인 1", monitor=True)
    sql(data / upgrade_changes.FOLDERS,
        "create table folders(id text primary key, name text, input text, output text, legacy integer, outputName text)",
        "insert into folders values('f','입력','/in','/out',0,null)",
        "create table roots(id text primary key, path text, at real, actor text, pending integer)",
        "insert into roots values('r','/srv/photos',0,'admin',0)",
        "create table label_inputs(folder_id text primary key, identity text)", "insert into label_inputs values('f','1')")
    sql(data / upgrade_changes.ASSISTANT, "create table settings(id primary key, config, secret)",
        ("insert into settings values(1,?,'assistant-secret')", (json.dumps(dict(provider="openai", steps=24)),)),
        "create table local_secret(id primary key, secret)", "insert into local_secret values(1,'local-secret')",
        "create table subscription_settings(id integer primary key, enabled integer)",
        "insert into subscription_settings values(1,1)",
        "create table subscription_accounts(actor text primary key, email text)",
        "insert into subscription_accounts values('worker','a')")
    sql(data / LEDGER, "create table hook(id integer primary key, url text, secret text)",
        "insert into hook values(1,'https://mes.invalid/path?token=url-secret','signing-secret')",
        "create table mail_route(id integer primary key, recipients text, actor text, updated_at text)",
        "insert into mail_route values(1,'[\"a\"]','admin','')",
        "create table reject_safety(model text primary key, body text)",
        ("insert into reject_safety values('m1',?)", (json.dumps(dict(suspended=True)),)))
    sql(data / CATALOG, *[row for row in photo_pages.SCHEMA.split(";") if "CREATE TABLE" in row],
        ("insert into meta(id,body) values(1,?)", (json.dumps(dict(
            {key: "before" for key in upgrade_changes.SETTINGS}, projectRoles={USER: "manager"})),)),
        "insert into photos(id) values('p1')")
    sql(data / RUN, "create table watch_state(paused integer)", "insert into watch_state values(0)")
    sql(data / upgrade_changes.JOBS, "create table jobs(id text, state text, kind text)",
        ("insert into jobs values(?,'running','inspection')", ("a" * 32,)))
    model = folder / "models" / "m1"
    model.mkdir(parents=True)
    (model / "acceleration.json").write_text(json.dumps(dict(runtime="tensorrt")))

    tools = tmp_path / "tools"
    tools.mkdir()
    (tools / "upgrade_return.py").write_text("raise SystemExit('ran')\n")
    subprocess.run(["git", "init", "-q", str(checkout)], check=True)
    subprocess.run(["git", "-C", checkout, "-c", "user.name=t", "-c", "user.email=t@invalid", "commit", "-q",
                    "--allow-empty", "-m", "previous"], check=True)
    (data / "backups").mkdir()
    head = subprocess.run(["git", "-C", checkout, "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
    upgrade_return.keep(data, checkout, head, "next", data / "backups" / "a.tar.gz", tools=tools)
    assert upgrade_return.losses(data) == []
    return data, checkout


def table(store, statement):
    return lambda data: sql(data / (LEDGER if store == upgrade_changes.LEDGER else store), statement)


def revoke(data):
    with closing(sqlite3.connect(data / upgrade_changes.KEYS)) as db:
        key, = db.execute("select id from keys").fetchone()
    assert line_keys.revoke(data / "projects", PROJECT, key, "admin")


A, F, S, L = upgrade_changes.ACCOUNTS, upgrade_changes.FOLDERS, upgrade_changes.ASSISTANT, upgrade_changes.LEDGER
CHANGES = {
    "line_key": revoke,
    "line_key_settings": table(upgrade_changes.KEYS, "update key_settings set monitor_since=null"),
    "account": table(A, "update users set disabled=1, password_hash='other-hash'"),
    "membership": table(A, "delete from members"),
    "legacy_grant": table(A, "delete from legacy_admin_grants"),
    "sso_account": table(A, "update sso_accounts set password_login=0"),
    "identity": table(A, "delete from external_identities"),
    "folder": table(F, "update folders set output='/other'"),
    "folder_permit": table(F, "delete from roots"),
    "label_input": table(F, "update label_inputs set identity='2'"),
    "assistant_key": table(S, "update settings set secret=null"),
    "assistant_local_key": table(S, "delete from local_secret"),
    "assistant_subscription": table(S, "update subscription_settings set enabled=0"),
    "assistant_member": table(S, "delete from subscription_accounts"),
    "receiver": table(L, "delete from hook"),
    "mail_receiver": table(L, "update mail_route set recipients='[]'"),
    "model_changed": lambda data: settings(data, modelFiles=dict(modelId="m", changedAt="today")),
    "unlinked_words": lambda data: sql(data / LEDGER, "create table unlinked_words(id,run,pid,name,why,at)",
                                       "insert into unlinked_words values('i','r',1,'p','missing','today')"),
    "unread_runs": lambda data: sql(data / LEDGER, "create table unread_runs(run,at)",
                                    "insert into unread_runs values('r','today')"),
    "gpu_settings": lambda data: sql(data / upgrade_changes.RESOURCES, "create table gpu_settings(id,settings)",
                                     ("insert into gpu_settings values(1,?)",
                                      (json.dumps(dict(allowedGpuIndices=[1], maxConcurrentJobs=1)),))),
    "reject_stop": table(L, "update reject_safety set body='{\"suspended\": false}'"),
    "server:copy-retention-days": lambda data: server_settings.save(data, "copy-retention-days", 90, "admin", after=0),
    "server:backup-keep": lambda data: server_settings.save(data, "backup-keep", 30, "admin"),
    "runtime": lambda data: (data / "projects" / FOLDER / "models" / "m1" / "acceleration.json").unlink(),
    "live": lambda data: sql(data / upgrade_changes.JOBS, "update jobs set state='aborted'"),
    "project": lambda data: shutil.rmtree(data / "projects" / "old-9999ffff"),
    "deleted": lambda data: sql(data / CATALOG, "delete from photos"),
    **{f"setting:{key}": lambda data, key=key: settings(data, **{key: {} if key == "projectRoles" else "after"})
       for key in upgrade_changes.SETTINGS},
}


@pytest.mark.parametrize("entry", upgrade_changes.ENTRIES)
def test_every_entry_is_compared_and_named(site, entry):
    data, _ = site
    CHANGES[entry](data)
    rows = upgrade_return.losses(data)
    assert {row["entry"] for row in rows if row["kind"] == upgrade_changes.CHANGED} == {entry}
    text = "\n".join(upgrade_return.loss_text(rows))
    assert upgrade_changes.ENTRIES[entry] in text and "→ 되돌리면" in text
    listed = json.dumps(rows, ensure_ascii=False) + text + upgrade_return.again_text(rows)
    assert not re.search("salt-value|hash-value|other-hash|[a-z]+-secret|token=", listed)


UNREADABLE = {
    "a store that is gone": (lambda data: (data / A).unlink(), "계정"),
    "a store that is no database": (lambda data: (data / F).write_bytes(b"not a database" * 100), "허용한 서버 폴더"),
    "a table that is gone": (table(L, "drop table hook"), "판정 통보 주소"),
    "a column of a newer release": (table(A, "alter table members add column until real"), "until"),
    "a column that is gone": (table(F, "alter table roots drop column pending"), "승인 대기|pending"),
    "a setting of a newer release": (lambda data: settings(data, passWithoutAsking=True), "passWithoutAsking"),
    "settings that are no record": (lambda data: sql(data / CATALOG, "update meta set body='[1]'"), "프로젝트 설정"),
    "settings that are gone": (lambda data: (data / CATALOG).unlink(), "프로젝트 설정"),
    "a table of a newer release": (table(L, "create table pass_without_asking as select 1"), "판정 기록.*pass_without_asking"),
    "a table of a newer release beside the accounts": (table(A, "create table passes as select 1"), "계정.*passes"),
    "a store of a newer release": (table("grants.sqlite", "create table t as select 1"), "저장소 · grants.sqlite"),
    "a store of a newer release in a project": (table(f"projects/{FOLDER}/v2/grants.sqlite", "create table t as select 1"),
                                                f"저장소 · 검사 · projects/{FOLDER}/v2/grants.sqlite"),
    "a ledger that is no database": (lambda data: (data / LEDGER).write_bytes(b"broken" * 999), "새 기록"),
}


@pytest.mark.parametrize("case", UNREADABLE)
def test_what_cannot_be_compared_is_said_and_asked(site, case):
    data, checkout = site
    change, named = UNREADABLE[case]
    change(data)
    rows = upgrade_return.losses(data)
    told = [upgrade_changes.sentence(row) for row in rows if row["kind"] == upgrade_changes.UNREAD]
    assert any(line.startswith("비교하지 못함: ") and re.search(named, line) for line in told), rows
    assert "이전과 같습니다" not in "\n".join(upgrade_return.loss_text(rows))
    upgrade_return.mark(data, checkout, phase="opened")
    with pytest.raises(upgrade_return.LossNotAccepted):
        upgrade_return.put_back(data, checkout)


def test_the_lists_cover_what_the_product_writes(site, tmp_path):
    """A setting or a column nobody has sorted is told as not compared. It must not stay that way in a release."""
    keys = set().union(*(keys for _, _, keys in approval_revision.PARTS))
    sources = {path.stem: path.read_text(encoding="utf-8") for path in Path(approval_revision.__file__).parent.glob("*.py")}
    constants = set()
    for module, text in sources.items():
        keys |= set(re.findall(r'(?<!\.)\bstate(?:\[|\.(?:setdefault|pop)\()"([A-Za-z_]+)"\]? *=?', text))
        for owner, name in re.findall(
                r"(?<!\.)\bstate(?:\[|\.(?:setdefault|pop)\()\s*(?:(\w+)\.)?([A-Z_][A-Z_0-9]*)(?=\s*(?:\] *=(?!=)|[,)]))", text):
            # Several modules call a key of their own KEY or HISTORY: each name is read in the module it stands in.
            constants.add(getattr(import_module(f"backend.api.v2.{owner or module}"), name))
    assert "mapNotes" in constants
    keys |= constants
    assert {"stateRevision", "secondCheckFollow", "inspectionRegion", "modelFiles", "driftWatchSettings"} <= keys
    of_a_row = {"decision", "sorting", "disputedDecision", "disputedSorting", "verdict", "humanVerdict", "reasons",
                "lineSecondCheck", "project_context"}  # other dictionaries named state
    # Derived from the photo counts at read time. Unlike a stored setting, this must never enter either list.
    derived = {"photoLabels"}
    assert not derived & (upgrade_changes.SETTINGS.keys() | upgrade_changes.RECORDS)
    assert keys - of_a_row - derived <= upgrade_changes.SETTINGS.keys() | upgrade_changes.RECORDS
    assert not upgrade_changes.SETTINGS.keys() & upgrade_changes.RECORDS
    assert CHANGES.keys() == upgrade_changes.ENTRIES.keys()


def test_every_table_and_store_of_the_product_is_placed(site, tmp_path):
    """A table nobody has sorted is told as not compared. It must not stay that way in a release."""
    from backend import team_contents

    known = {store: tables | {entry.table for entry in upgrade_changes.TABLES if entry.store == store}
             for store, tables in upgrade_changes.LEFT.items()}
    product, attached = Path(upgrade_changes.__file__).parent, set()
    for path in product.rglob("*.py"):
        if "tests" not in path.relative_to(product).parts:
            attached |= set(re.findall(r"create table (?:if not exists )?(?:mes|\{place\})\.(\w+)", path.read_text(encoding="utf-8"), re.I))
    assert {"decisions", "restored_numbers", "copy_files"} <= attached <= known[L]
    modules = {  # store -> the modules that make tables in it and nowhere else
        A: "engine/shared_accounts team_sso", F: "folder_grants api/v2/inspection_folders", upgrade_changes.KEYS: "api/v2/line_keys",
        S: "assistant/runtime assistant/subscription/connections", upgrade_changes.JOBS: "engine/job_store",
        upgrade_changes.RESOURCES: "engine/shared_scheduler engine/gpu_pool",
        upgrade_changes.CATALOG: """api/v2/photo_pages api/v2/photo_tags api/v2/photo_work api/v2/label_order api/v2/label_requests
            api/v2/label_undo api/v2/missed_evidence api/v2/model_binding api/v2/prelabel api/v2/original_transfer"""}
    for store, names in modules.items():
        for name in names.split():
            made = set(re.findall(r"create table (?:if not exists )?(\w+)", (product / f"{name}.py").read_text(encoding="utf-8"), re.I))
            assert made and made <= known[store], (name, made - known[store])
    databases = {name for level in (team_contents.ROOT, team_contents.PROJECTS, team_contents.PROJECT, team_contents.V2,
                                    team_contents.ACCOUNTS, team_contents.ASSISTANT, team_contents.STATE)
                 for name in level if name.endswith(upgrade_changes.DATABASES)}
    listed = {name for names in upgrade_changes.STORES.values() for name in names.split()}
    assert databases <= listed | {store.rpartition("/")[2] for store in upgrade_changes.LEFT}


def test_a_return_says_what_is_to_be_done_again_and_ends_the_sessions(site):
    data, checkout = site
    upgrade_return.mark(data, checkout, phase="opened")
    revoke(data)
    rows = upgrade_return.losses(data)
    aside, notes = upgrade_return.put_back(data, checkout, upgrade_return.loss_digest(rows))
    written, = [Path(note.removeprefix("again ")) for note in notes if note.startswith("again ")]
    assert written.is_relative_to(checkout) and written.stat().st_mode & 0o077 == 0
    text = written.read_text(encoding="utf-8")
    assert "라인 키 · 검사 · 라인 1 · 폐기: 지금 예 → 되돌리면 아니요" in text
    with closing(sqlite3.connect(data / A)) as db:
        assert db.execute("select count(*) from sessions").fetchone() == (0,)
        assert db.execute("select count(*) from users").fetchone() == (1,)
    status = subprocess.run(["git", "-C", checkout, "status", "--porcelain"], capture_output=True, text=True)
    assert status.stdout == ""


def test_after_a_return_no_copy_is_deleted_until_the_period_is_saved_again(site, monkeypatch):
    data, checkout = site
    monkeypatch.setenv("MODU_INSPECTION_COPY_RETENTION_DAYS", "2")
    inspection_retention.note_environment(data)
    assert not inspection_retention.rule(data).unknown
    server_settings.save(data, inspection_retention.SETTING, 90, "admin", after=0)
    upgrade_return.mark(data, checkout, phase="opened")
    rows = upgrade_return.losses(data)
    assert "- 검사 출력 사본 보관 기한: 지금 90일 → 되돌리면 서비스 환경의 값" in upgrade_return.loss_text(rows)
    _, notes = upgrade_return.put_back(data, checkout, upgrade_return.loss_digest(rows))
    assert any("보관 기한을 다시 저장할 때까지" in note for note in notes)
    inspection_retention.note_environment(data)  # the service starts
    found = inspection_retention.rule(data)
    assert found.since == math.inf and "보관 기한을 다시 저장하십시오" in found.unknown


def edit_record(data, checkout, **fields):
    path = data / upgrade_return.KEPT / upgrade_return.RECORD
    path.write_text(json.dumps({**json.loads(path.read_text()), **fields}))


def reseal(data, checkout, **fields):
    """Even a record with a good digest may not lead anywhere else."""
    path = data / upgrade_return.KEPT / upgrade_return.RECORD
    upgrade_return.write_record(data, checkout, {**json.loads(path.read_text()), **fields})


TAMPERED = {
    "a changed tool": lambda data, checkout: (checkout / ".team-previous/tools/upgrade_return.py").write_text("print('x')"),
    "an added tool": lambda data, checkout: (checkout / ".team-previous/tools/json.py").write_text("print('x')"),
    "a changed record": lambda data, checkout: edit_record(data, checkout, phase="opened"),
    "an entry outside the folders": lambda data, checkout: reseal(data, checkout, entries=["../outside"]),
    "a runtime outside the folders": lambda data, checkout: reseal(data, checkout, runtimes=["../outside"]),
    "a changed list of links": lambda data, checkout: (data / ".before-upgrade/links.jsonl").write_text(
        json.dumps(["../../outside/keep", 1, 1]) + "\n"),
    "no digests": lambda data, checkout: (checkout / ".team-previous/seal.json").unlink(),
}


@pytest.mark.parametrize("case", TAMPERED)
def test_nothing_is_run_or_deleted_on_the_word_of_a_changed_file(site, tmp_path, case):
    data, checkout = site
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "keep").write_text("keep")
    TAMPERED[case](data, checkout)

    def everything():
        return {path.relative_to(tmp_path).as_posix(): path.read_bytes() for path in tmp_path.rglob("*")
                if path.is_file() and not path.is_symlink()}
    before = everything()
    for step in (lambda: upgrade_return.put_back(data, checkout), lambda: upgrade_return.discard(data, checkout),
                 lambda: upgrade_return.expire(data, checkout, 0), lambda: upgrade_return.room(data, checkout)):
        with pytest.raises(upgrade_return.Refused):
            step()
    assert {name: text for name, text in everything().items() if name != "data/backups/upgrade.lock"} == before
