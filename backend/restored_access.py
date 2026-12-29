"""What a restored backup lets in again (security review SB-ft-adminops-1-1).

A backup holds the line keys, accounts, passwords and roles of its own moment. What was revoked, stopped, changed or
withdrawn since then works again after a restore, and nothing in the restored folder knows about it. So the restore says
it, with the time of the backup, and lists the line keys that work and the accounts with their roles. A key itself is
stored nowhere; only its number, name, project and date of issue are listed.

A list that cannot be read is None and is named as such: it is not an empty one.
"""
from contextlib import closing
from datetime import datetime, timezone
import json
import sqlite3

# The screen reads a receipt of up to 1 MiB. Longer lists stay in the output of the restore.
RECEIPT_LIMIT = 512 * 1024
ROLES = dict(manager="담당자", labeller="라벨러", inspector="검사자", viewer="보기 전용", team="팀원")


def _rows(path, read):
    """None: there is a store, but it cannot be read."""
    if path.is_symlink():
        return None
    if not path.is_file():
        return []
    try:
        with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=rw", uri=True)) as db:
            db.row_factory = sqlite3.Row
            return read(db, {row[0] for row in db.execute("select name from sqlite_master where type='table'")})
    except (sqlite3.Error, OverflowError, OSError, TypeError, ValueError):
        return None


def _names(root):
    """The name of every project, by its number."""
    names = {}
    for path in sorted((root / "projects").glob("*/project.json")):
        try:
            recorded = json.loads(path.read_bytes())
            names[str(recorded["id"])] = str(recorded.get("name") or recorded["id"])
        except (OSError, ValueError, TypeError, KeyError):
            pass  # shown by its number
    return names


def _line_keys(root, names):
    from backend.api.v2.line_keys import readable_name

    def read(db, tables):
        if "keys" not in tables:
            return []
        # Issue dates were first kept only in the audit, names came later.
        issued = {row[0]: row[1] for row in db.execute(
            "select key_id, min(at) from audit where event='created' group by key_id")} if "audit" in tables else {}
        if "key_stats" in tables:
            issued |= {row[0]: row[1] for row in db.execute("select id, created from key_stats where created is not null")}
        named = dict(tuple(row) for row in db.execute("select id, name from key_settings")) if "key_settings" in tables else {}
        return [dict(id=kid, name=named[kid] if kid in named and readable_name(named[kid]) else None,
                     project=names.get(project, project),
                     issuedAt=datetime.fromtimestamp(issued[kid], timezone.utc).isoformat() if issued.get(kid) else None)
                for kid, project in db.execute("select id, project from keys where revoked=0 order by project, id")]

    return _rows(root / "line-keys.sqlite", read)


def _project_access(root):
    """(state, name) of every project that has roles, or None when one cannot be read."""
    from backend import team_photo_inventory
    from backend.api.v2.photo_pages import metadata

    found = []
    try:
        for path in team_photo_inventory.project_manifests(root / "projects"):
            project = json.loads(path.read_bytes()) | dict(project_dir=str(path.parent))
            with team_photo_inventory._catalogue(project) as db:
                found.append((metadata(db)[0], str(project.get("name") or project["id"])))
    except Exception:  # the restore has already compared the roles; this only names them
        return None
    return found


def _accounts(root, projects):
    from backend.api.v2.access import role

    def read(db, tables):
        if "users" not in tables:
            return []
        found = []
        for row in db.execute("select id, username, administrator, disabled from users order by username"):
            person = dict(id=row["id"], username=row["username"], administrator=bool(row["administrator"]))
            roles = None
            if projects is not None:
                # "assigned": what the person has beyond the role a project gives to everyone.
                roles = [dict(project=name, role=given) for state, name in projects
                         if not person["administrator"] and (given := role(dict(state, accessMode="assigned"), person))]
            found.append(dict(username=person["username"], administrator=person["administrator"],
                              disabled=bool(row["disabled"]), roles=roles))
        return found

    return _rows(root / "accounts" / "accounts.sqlite", read)


def collect(root, backed_up_at):
    """``backed_up_at``: the moment of the backup, or None when the archive does not say."""
    from backend.api.v2.access import team_default

    projects = _project_access(root)
    opened = None if projects is None else [
        dict(project=name, role=team_default(state)) for state, name in projects if state.get("accessMode", "team") == "team"]
    try:
        moment = datetime.fromisoformat(backed_up_at)
        backed_up_at = moment.astimezone(timezone.utc).isoformat() if moment.tzinfo else None
    except (TypeError, ValueError, OverflowError):
        backed_up_at = None
    return dict(backedUpAt=backed_up_at, lineKeys=_line_keys(root, _names(root)), accounts=_accounts(root, projects),
                openProjects=opened)


def for_receipt(access):
    """The same for the screen. Lists too long for the receipt are left out as a whole, with their length."""
    lists = ("lineKeys", "accounts", "openProjects")
    counts = {f"{name}Count": None if access[name] is None else len(access[name]) for name in lists}
    listed = len(json.dumps(access, ensure_ascii=False).encode()) <= RECEIPT_LIMIT
    return dict(access, **counts, listed=listed, **({} if listed else dict.fromkeys(lists)))


def _plain(text):
    """A name from an archive must not forge a line of the output or drive the terminal."""
    return "".join(char if char.isprintable() else "?" for char in str(text))


def told(access):
    from backend import release_gate
    from backend.api.v2.display_names import local_timestamp, zone_label

    opened, at = release_gate.line(), access["backedUpAt"]
    listed = "사용할 수 있는 라인 키" if opened else "회수하지 않은 라인 키"
    keys_back = ("회수했던 라인 키로 다시 판정을 요청할 수 있고, 사용 중지했던 계정과 이전 비밀번호로 다시 로그인할 수 있습니다. " if opened else
                 "회수했던 라인 키도 회수하기 전으로 되돌아왔습니다. 이번 버전은 라인에 판정을 보내지 않지만 키는 남아 있으므로, 회수했던 키를 "
                 "아래 '회수하지 않은 라인 키'에서 찾아 다시 회수하십시오. 사용 중지했던 계정과 이전 비밀번호로는 다시 로그인할 수 있습니다. ")
    when = f"백업 시각 {local_timestamp(at, seconds=True)}({zone_label()})" if at else "백업 시각(이 백업에서는 확인할 수 없음)"
    yield (f"접근 권한 확인 · {when} 뒤에 회수한 라인 키, 사용 중지한 계정, 변경한 비밀번호와 회수한 역할은 모두 백업할 때의 상태로 "
           f"되돌아왔습니다. {keys_back}"
           "아래 목록을 확인하고 라인 키 회수, 계정 사용 중지, 비밀번호와 역할 변경을 다시 하십시오.")
    keys, accounts, open_projects = access["lineKeys"], access["accounts"], access["openProjects"]
    if keys is None:
        yield f"재확인 필요 · 라인 키 저장소를 읽지 못해 {listed}를 나열하지 못했습니다."
    elif not keys:
        yield f"{listed} · 없음"
    for key in keys or ():
        issued = local_timestamp(key["issuedAt"], seconds=True) or "확인 불가"
        what = (f"{_plain(key['name'] or '이름 없음')} · 프로젝트 {_plain(key['project'])} · 발급 {issued} · "
                f"키 번호 {_plain(key['id'])}")
        yield f"사용할 수 있는 라인 키 · {what}" if opened else f"회수하지 않은 라인 키 · {what}"   # whole: the manual quotes them
    if accounts is None:
        yield "재확인 필요 · 계정 저장소를 읽지 못해 계정과 역할을 나열하지 못했습니다."
    for person in accounts or ():
        if person["administrator"]:
            roles = "관리자"
        elif person["roles"] is None:
            roles = "역할 확인 불가"
        else:
            roles = ", ".join(f"{_plain(item['project'])} {ROLES.get(item['role'], _plain(item['role']))}"
                              for item in person["roles"]) or "개별 역할 없음"
        yield f"계정 · {_plain(person['username'])} · {'사용 중지' if person['disabled'] else '사용 중'} · {roles}"
    if open_projects is None:
        yield "재확인 필요 · 프로젝트의 접근 설정을 읽지 못해 역할을 나열하지 못했습니다."
    for item in open_projects or ():
        yield f"팀 전체에 열린 프로젝트 · {_plain(item['project'])} · 기본 역할 {ROLES[item['role']]}"
