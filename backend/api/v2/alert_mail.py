"""E-mail copies of operational and drift alerts.

The mail channel follows the webhook outbox rules in `decision_records`: one notice per continuing
condition, growing delays between attempts, a failed-alert list after ALERT_ATTEMPT_LIMIT attempts,
hourly re-admission for ALERT_RETRY_WINDOW, and a manual round an administrator can start. It keeps
its own tables so that a broken relay never holds back the MES webhook and the reverse.

Inspection decisions are never mailed: the channel carries alerts, not records.
"""
from contextlib import ExitStack
from datetime import datetime, timezone
from email.message import EmailMessage
from email.utils import format_datetime, make_msgid
import json
import logging
from pathlib import Path
import threading
import time
import unicodedata
from typing import Literal

from fastapi import APIRouter, Request, Response
from pydantic import BaseModel, ConfigDict, Field

from backend import mail_transport
from backend.assistant.catalogue import policy
from . import at_rest, alert_retries, mail_recipients, model_binding, routes, store, unread_notices
from .alert_retries import AlertKind as MailAlertType
from .display_names import local_timestamp
from .errors import ApiV2Error, not_found

router = APIRouter(prefix="/projects/{project_id}")
MAIL_ALERTS = alert_retries.ALERT_KINDS
ATTEMPT_HISTORY = 20
LEASE_SECONDS = mail_transport.DELIVERY_SECONDS + 30


def schema(db):
    mail_recipients.schema(db)
    db.execute("create table if not exists mes.reject_alerts(day text, channel text, primary key(day,channel))")
    db.execute("""create table if not exists mes.mail_route(id integer primary key check(id=1),
               recipients text not null, actor text, updated_at text)""")
    db.execute("create table if not exists mes.mail_active(kind text, id text, last_photo text, primary key(kind,id))")
    db.execute("""create table if not exists mes.mail_outbox(id integer primary key autoincrement,
               body text not null, attempts integer default 0, due real default 0)""")
    db.execute("""create table if not exists mes.mail_failed(id integer primary key, type text not null,
               body text not null, failed_at text not null, attempts integer not null)""")
    db.execute("create table if not exists mes.mail_round_start(id integer primary key, at real not null)")
    db.execute("create table if not exists mes.mail_manual_round(id integer primary key)")
    db.execute("create table if not exists mes.mail_first_failure(id integer primary key, at real not null)")
    db.execute("""create table if not exists mes.mail_attempts(id integer primary key, outbox_id integer,
               type text, at text, attempt integer, result text, error text, reply integer)""")


def _ledger():
    from . import decision_records
    return decision_records


def enqueue(db, body):
    """Queue one alert body when this project has mail recipients. Call inside the caller's transaction."""
    db.execute("insert into mes.mail_outbox(body) select ? where exists(select 1 from mes.mail_route)",
               (json.dumps(body, ensure_ascii=False),))


def changed(db, active, unavailable=()):
    """Would ``queue`` write anything? Asked every few seconds of every project, so before the write lock is taken."""
    prior = {(kind, identifier): last for kind, identifier, last in
             db.execute("select kind,id,last_photo from mes.mail_active")}
    if not db.execute("select 1 from mes.mail_route").fetchone():
        return bool(prior)
    for key in unavailable:
        prior.pop(key, None)
    return prior != {key: last for key, (last, _) in active.items()}


def queue(db, active, names=None, unavailable=frozenset()):
    """Mail each newly active condition once; forget conditions that ended (they may alert again)."""
    if not db.execute("select 1 from mes.mail_route").fetchone():
        db.execute("delete from mes.mail_active")
        return
    names = names or {}
    prior = {(kind, identifier): last for kind, identifier, last in
             db.execute("select kind,id,last_photo from mes.mail_active")}
    for key in prior.keys() - active.keys() - unavailable:
        db.execute("delete from mes.mail_active where kind=? and id=?", key)
    for key, (last_photo, body) in active.items():
        if key in prior and prior[key] == last_photo:
            continue
        db.execute("insert or replace into mes.mail_active values(?,?,?)", (*key, last_photo))
        enqueue(db, dict(body, inputName=names[key]) if names.get(key) else body)


# As for the receiver (``decision_records._EXPIRED``, ``_ROUNDS``).
_EXPIRED = """from mes.mail_outbox o join mes.mail_first_failure a using(id)
              where a.at<=:window and o.id not in (select id from mes.mail_manual_round)"""
_ROUNDS = """from mes.mail_failed f join mes.mail_first_failure a using(id) left join mes.mail_round_start r using(id)
             where (coalesce(r.at,a.at)<=:round or coalesce(r.at,a.at)>:ahead) and a.at>:window"""


def _anything_due(db, now):
    """Can ``readmit`` or the sender have something to do? Asked every second of every project, without the write lock."""
    return bool(db.execute(f"""select exists(select 1 from mes.mail_route) and (
        exists(select 1 from mes.mail_outbox where (due<=:now or due>:late) and {alert_retries.sent_now("body")})
        or exists(select 1 {_EXPIRED} and {alert_retries.sent_now("o.body")})
        or exists(select 1 {_ROUNDS} and {alert_retries.sent_now("f.body")}))""", _ledger()._times(now)).fetchone()[0])


def readmit(db, now):
    """Return failed alerts to the outbox once an hour while the retry window is open."""
    ledger = _ledger()
    if not db.execute("select 1 from mes.mail_route").fetchone():
        return
    expired = db.execute(f"select o.id, o.body, a.at, o.attempts {_EXPIRED} and {alert_retries.sent_now('o.body')}", ledger._times(now)).fetchall()
    for oid, body, first, attempts in expired:
        kind = (unread_notices.read(body) or {}).get("type")
        if kind is None:
            _put_aside(db, oid, attempts)
            continue
        last = db.execute("select at from mes.mail_attempts where outbox_id=? order by id desc limit 1",
                          (oid,)).fetchone()
        at = last[0] if last else datetime.fromtimestamp(first, timezone.utc).isoformat()
        db.execute("insert or replace into mes.mail_failed values(?,?,?,?,?)", (oid, kind, body, at, attempts))
        db.execute("delete from mes.mail_outbox where id=?", (oid,))
    rows = db.execute(f"select f.id,f.body {_ROUNDS} and {alert_retries.sent_now('f.body')}", ledger._times(now)).fetchall()
    db.executemany("insert or replace into mes.mail_round_start values(?,?)", ((oid, now) for oid, _ in rows))
    db.executemany("insert into mes.mail_outbox(id,body) values(?,?)", rows)
    db.executemany("delete from mes.mail_failed where id=?", ((oid,) for oid, _ in rows))


# --- message -------------------------------------------------------------------------------------

TITLES = {
    "inspection_on_cpu": "검사 판정 장치 변경",
    "input_stopped": "검사 입력 중지",
    "watch_behind": "폴더 감시 지연",
    "frozen_camera": "카메라 멈춤 의심",
    "backup_failed": "예약 백업 실패",
    "backup_overdue": "백업 기한 초과",
    "low_disk_space": "저장 공간 부족",
    "daily_rejections": "오늘 검사 불합격 비율 높음",
    "certificate_ending": "서버 인증서 만료",
    "copies_confirm": "검사 사본 정리 확인 필요",
    "copies_not_written": "검사 사본 저장 대기",
    "backups_unreadable": "최근 백업을 읽을 수 없음",
    "designation_removed": "운영 모델 지정 해제",
    "model_files_changed": "운영 모델 파일 변경",
    "drift_alert": "현장 판정 변화 감지",
    "drift_watch": "사진 변화 감지",
    "reject_suspended": "자동 불합격 중지",
    "pass_copy_missing": "거둔 합격의 사본 없음",
    "line_pass_withdrawn": "라인 합격의 근거 판정 변경",
    "passes_changed": "여러 기록의 합격 변경",
    "test": "시험 메일",
}
ACTIONS = {
    "inspection_on_cpu": "서버 관리자에게 GPU 상태 확인을 요청하십시오.",
    "daily_rejections": "운영 → 현황에서 오늘 검사한 사진의 불합격 수를 확인하고 촬영 조건과 모델을 점검하십시오.",
    "watch_behind": "운영 → 현황에서 기다리는 사진 수와 처리 속도를 확인하십시오. 판정하지 않은 부품은 합격으로 내보내지 마십시오.",
    "input_stopped": "운영 → 현황에서 검사 입력 상태를 확인하고, 카메라·폴더·라인 장비를 점검하십시오.",
    "frozen_camera": "운영 → 결정 기록에서 건너뛴 사진을 찾고 해당 부품을 다시 촬영해 검사하십시오.",
    "backup_failed": "서버의 백업 로그를 확인하고 백업을 다시 실행하십시오.",
    "backup_overdue": "예약 백업이 동작하는지 서버 관리자에게 확인을 요청하십시오.",
    "certificate_ending": "서버에서 새 인증서로 바꾸고 서비스를 다시 시작하십시오. 사용 설명서의 ‘Windows PC에서 접속하기’ 3절에 순서가 있습니다.",
    "low_disk_space": "관리 → 저장 공간에서 사용량을 확인하고 공간을 확보하십시오.",
    "copies_confirm": "관리 → 저장 공간의 검사 사본 정리에서 서버 날짜와 장수를 확인하고 답하십시오. 답할 때까지 사본을 지우지 않습니다.",
    "copies_not_written": "출력 폴더가 있는 디스크의 연결과 여유 공간을 확인하십시오. 검사 입력이 중지되었으면 운영 → 현황에서 재개하십시오. 사본을 모두 저장하면 상태가 끝납니다.",
    "backups_unreadable": "관리 → 저장 공간의 백업에서 읽을 수 없는 백업의 이름을 확인하고 새 백업을 실행하십시오.",
    "designation_removed": "운영 → 모델에서 운영 모델을 다시 지정하기 전까지 자동 판정이 멈춥니다.",
    "model_files_changed": model_binding.NOTICE,
    "drift_alert": "운영 → 변화 감지에서 해당 날짜의 근거 사진을 확인하십시오.",
    "drift_watch": "운영 → 현황의 변화 감지에서 무엇이 바뀌었는지 확인하고 카메라와 조명을 점검하십시오.",
    "reject_suspended": "운영 → 모델 → 첫날 기준 맞춤에서 확인한 사진으로 기준을 다시 맞추십시오. 그때까지 불합격 판정은 모두 재검으로 갑니다.",
    "pass_copy_missing": "합격 폴더에서 사본을 가져간 다음 공정을 확인하고 해당 부품을 찾아 다시 판정하십시오. 운영 → 현황에 사진 목록이 있습니다.",
    "line_pass_withdrawn": "라인이 이미 합격으로 받은 부품입니다. 해당 부품을 찾아 확인하고, 재검 목록에서 이 사진을 다시 판정하십시오. 운영 → 현황에 목록이 있습니다.",
    "passes_changed": "운영 → 현황에서 전체 목록을 받아, 이미 합격으로 내보낸 부품이 재검으로 바뀌었는지 확인하십시오.",
}
# The same alert about a copy that is still in the pass folder of a released folder.
RELEASED_COPY = ("등록 해제한 폴더의 합격 사본",
                 "해당 폴더의 합격 폴더에서 사본을 직접 꺼내고 부품을 다시 판정하십시오. 운영 → 현황에서 프로젝트 담당자나 "
                 "서버 관리자가 사본을 꺼냈다고 기록할 때까지 알림이 남습니다.")
# The same alert about a copy that could not be looked for: another folder is connected in the place of its own.
CHANGED_FOLDER = ("거둔 합격의 사본 확인 불가",
                  "원래의 판정별 복사 폴더를 다시 연결하고 해당 부품을 찾아 다시 판정하십시오. 다시 연결하면 서버가 1분 안에 사본을 "
                  "옮기거나, 합격 폴더에 없다고 다시 알립니다. 운영 → 현황에 사진 목록이 있습니다.")
# An earlier version recorded too little: reconnecting a folder decides nothing, a person has to look.
UNKNOWN_FOLDER = ("거둔 합격의 사본 확인 불가",
                  "사본을 넣었던 폴더의 합격 폴더를 직접 확인해 사본이 있으면 꺼내고 부품을 다시 판정하십시오. 운영 → 현황에서 "
                  "프로젝트 담당자나 서버 관리자가 확인한 내용을 기록할 때까지 알림이 남습니다.")
DRIFT_METRICS = {
    "reviewRate": "재검률",
    "passToFailRate": "합격 → 불합격 변경률",
    "brightness": "밝기 변화",
    "sharpness": "선명도 변화",
    "pixels": "사진 크기 변화",
}


def _plain(value, limit=200):
    """One line of user-entered text: no control characters, bounded length.

    Header fields (the subject) and the body share this, so a project name cannot add a
    second header line.
    """
    text = "".join(" " if unicodedata.category(ch).startswith("C") else ch for ch in str(value))
    text = " ".join(text.split())
    return text[:limit] + ("…" if len(text) > limit else "")


def _when(value):
    if not value:
        return "기록 없음"
    try:
        moment = datetime.fromisoformat(str(value))
    except ValueError:
        return _plain(value, 40)
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    local = moment.astimezone()
    offset = local.strftime("%z")
    return f"{local.strftime('%Y-%m-%d %H:%M:%S')} (UTC{offset[:3]}:{offset[3:]})"


def _percent(value):
    return f"{value * 100:.1f}%" if isinstance(value, (int, float)) else "-"


def _project_name(directory):
    try:
        manifest = json.loads((Path(directory).parent / "project.json").read_text(encoding="utf-8"))
        return _plain(manifest.get("name") or manifest.get("id") or "", 120), manifest.get("id")
    except (OSError, ValueError, AttributeError):
        return Path(directory).parent.name, Path(directory).parent.name


def compose(directory, body, delivery_id, recipients, origin=None, now=None):
    """Plain-text Korean message. Times are shown in the server's local time with the UTC offset."""
    kind = body.get("type")
    name, project_id = _project_name(directory)
    title, action = TITLES.get(kind, "운영 알림"), ACTIONS.get(kind)
    if kind == "pass_copy_missing" and body.get("folderReleased"):
        title, action = RELEASED_COPY
    elif kind == "pass_copy_missing" and body.get("folderUnconfirmed"):
        title, action = UNKNOWN_FOLDER
    elif kind == "pass_copy_missing" and body.get("folderChanged"):
        title, action = CHANGED_FOLDER
    lines = ["모두비전 운영 알림입니다." if kind != "test" else "모두비전 메일 통보 시험입니다.", ""]
    lines += [f"프로젝트: {name}", f"알림: {title}"]
    if body.get("time"):
        lines.append(f"발생 시각: {_when(body['time'])}")
    if kind in ("input_stopped", "frozen_camera", "watch_behind"):
        source = "라인 키" if body.get("inputType") == "line" else "실시간 검사 폴더"
        label = _plain(body.get("inputName") or body.get("inputId") or "", 120)
        lines.append(f"입력: {source} {label}".rstrip())
        if kind == "input_stopped":
            lines.append(f"마지막 사진: {_when(body.get('lastPhotoAt'))}")
        if kind == "watch_behind":
            lines.append(f"가장 오래 기다린 사진을 확인한 시각: {_when(body.get('oldestWaitingAt'))}")
            lines.append(f"기다리는 사진: {int(body.get('waiting') or 0):,}장")
            if body.get("lost"):
                lines.append(f"확보하기 전에 없어진 사진: {int(body['lost']):,}장")
            lines.append(f"알림 기준: {int(body.get('limitSeconds') or 0):,}초")
        if body.get("expectedIntervalSeconds"):
            lines.append(f"예상 사진 간격: {int(body['expectedIntervalSeconds'])}초")
    if kind == "drift_alert":
        metric = body.get("metric")
        zone = f" (현장 시간대 {_plain(body['timeZone'], 64)})" if body.get("timeZone") else ""
        lines.append(f"날짜: {_plain(body.get('day', ''), 20)}{zone}")
        lines.append(f"항목: {DRIFT_METRICS.get(metric, _plain(metric or '', 40))}")
        lines.append(f"값: {_percent(body.get('value'))} (허용 범위 {_percent(body.get('threshold'))} 이하)")
        if body.get("modelId"):
            lines.append(f"운영 모델: {_plain(body['modelId'], 80)}")
    if kind == "pass_copy_missing":
        lines.append(f"사진: {_plain(body.get('name') or '', 200)}")
        lines.append(f"판정별 복사 폴더: {_plain(body.get('folder') or '', 120)}")
        if body.get("folderReleased") or body.get("folderChanged"):
            lines.append(f"사본 파일: {_plain(body.get('file') or '', 300)}")
    if kind == "line_pass_withdrawn" and body.get("count"):
        lines.append(f"기록 수: {int(body['count']):,}건")
    elif kind == "line_pass_withdrawn":
        lines.append(f"사진: {_plain(body.get('name') or '', 200)}")
        if body.get("partId"):
            lines.append(f"부품 번호: {_plain(body['partId'], 128)}")
    if body.get("message"):
        lines.append(f"내용: {_plain(body['message'], 400)}")
    if kind == "passes_changed":
        if body.get("lines"):
            lines.append(f"이 가운데 라인 기록: {int(body['lines']):,}건")
        items, count = body.get("items") or [], int(body.get("ended") or 0) + int(body.get("standing") or 0)
        lines += ["", f"목록 (최근 {len(items)}건 / 전체 {count:,}건)"]
        lines += [" · ".join(filter(None, (
            _plain(item.get("name") or item.get("decisionId") or "", 120),
            f"부품 {_plain(item['partId'], 60)}" if item.get("partId") else "",
            f"지금 {item.get('verdict')}"))) for item in items]
    if kind == "test":
        lines.append("내용: 이 프로젝트의 운영 알림이 이 주소로 전달되는지 확인하는 메일입니다.")
    if action:
        lines += ["", f"조치: {action}"]
    if origin and project_id:
        page = ("operate/drift" if kind == "drift_alert" else "operate/model/calibration" if kind == "reject_suspended"
                else "operate")
        lines.append(f"화면: {origin}/p/{project_id}/{page}")
    lines += ["", "운영 알림은 문제가 생겼을 때만 보냅니다." if kind == "test"
              else "옮기지 못하는 사본마다 한 번 알립니다." if body.get("folderReleased")
              else "확인하지 못한 사본마다 한 번 알립니다." if body.get("folderChanged")
              else "사본이 없는 사진마다 한 번 알립니다." if kind == "pass_copy_missing"
              else "근거 판정이 바뀐 라인 합격마다 한 번 알립니다." if kind == "line_pass_withdrawn"
              else "한 번의 변경을 한 통으로 알립니다. 기록마다 따로 보내지 않습니다." if kind == "passes_changed"
              else "서버 날짜를 기준으로 프로젝트마다 하루에 한 번 알립니다." if kind == "daily_rejections"
              else "같은 상태가 이어지는 동안에는 다시 보내지 않습니다. 상태가 바뀌면 다시 알립니다.",
              f"전송 번호: {delivery_id}", "", "이 메일은 자동으로 발송되었습니다. 회신하지 마십시오."]
    config = mail_transport.settings()
    message = EmailMessage()
    message["Subject"] = f"[모두비전] {_plain(name, 120)}: {title}"
    message["From"] = config["sender"]
    message["To"] = ", ".join(recipients)
    message["Date"] = format_datetime(datetime.now(timezone.utc) if now is None else now)
    message["Message-ID"] = make_msgid(domain=config["sender"].rpartition("@")[2])
    message["Auto-Submitted"] = "auto-generated"
    message["X-Auto-Response-Suppress"] = "All"
    message["X-Modu-Delivery-Id"] = str(delivery_id)
    message.set_content("\n".join(lines) + "\n", charset="utf-8")
    return message.as_bytes()


# --- delivery ------------------------------------------------------------------------------------

def deliver(directory, origin=None):
    from backend.engine.runtime_process_control import runtime_state_lock

    if not (directory / _ledger().FILE).is_file():
        return   # nothing was ever queued
    # The kernel releases this lock if the process exits during a bounded send.
    with ExitStack() as stack:
        try:
            stack.enter_context(runtime_state_lock(directory, filename="alert-mail.lock"))
        except ValueError:
            return
        _deliver_one(directory, origin)
        return True


def _put_aside(db, oid, attempts):
    """As for the receiver (``decision_records._put_aside``)."""
    reason, kind = unread_notices.set_aside(db, "mail", oid)
    logging.warning("The queued mail %s cannot be read and was taken out of the queue", oid)
    db.execute("""insert into mes.mail_attempts(outbox_id,type,at,attempt,result,error) values(?,?,?,?,'failed',?)""",
               (oid, kind, datetime.now(timezone.utc).isoformat(), attempts + 1, reason))
    db.execute("delete from mes.mail_accepted where outbox_id=?", (oid,))


def _deliver_one(directory, origin):
    ledger = _ledger()
    with ledger.connection(directory) as db:
        now = time.time()
        if not _anything_due(db, now):
            return
        db.execute("begin immediate")
        readmit(db, now)
        while row := db.execute(f"""select o.id,o.body,o.attempts,r.recipients,r.updated_at
                                   from mes.mail_outbox o, mes.mail_route r
                                   where (o.due<=? or o.due>?) and {alert_retries.sent_now("o.body")}
                                   order by o.id limit 1""",
                                (now, now + ledger.DUE_HORIZON)).fetchone():
            oid, body, attempts, recipients, updated_at = row
            if (notice := unread_notices.read(body)) is not None:
                break
            _put_aside(db, oid, attempts)
        else:
            return
        addresses = mail_recipients.addresses(recipients)
        delivery = mail_recipients.Delivery.read(db, oid, addresses or [], updated_at)
        db.execute("update mes.mail_outbox set due=? where id=?", (time.time() + LEASE_SECONDS, oid))
    kind = notice.get("type")
    recipients = delivery.targets
    reply = None
    refused = []
    try:
        # A test belongs only to the addresses the operator saw when sending it.
        if kind == "test" and notice.get("mailRevision", updated_at) != updated_at:
            raise mail_transport.MailError("route_changed")
        if addresses is None:   # the alert is kept and tried again: somebody has to save the addresses once more
            raise mail_transport.MailError("recipients_unreadable")
        if not delivery.addresses:
            raise mail_transport.MailError("not_configured")
        if recipients:
            refused = mail_transport.send(recipients, compose(directory, notice, oid, recipients, origin))
        error = None
    except mail_transport.MailError as exc:
        error, reply = exc.code, exc.reply
    except (mail_transport.MailConfigError, TypeError):
        error = "not_configured"
    except (OSError, ValueError):
        error = "request_failed"
    attempted_at = datetime.fromtimestamp(time.time(), timezone.utc).isoformat()
    with ledger.connection(directory) as db:
        db.execute("begin immediate")
        if not db.execute("select 1 from mes.mail_outbox where id=? and attempts=?", (oid, attempts)).fetchone():
            return
        result = ("failed" if error else "partial" if refused else
                  "sent" if recipients else "already_accepted")
        cursor = db.execute("""insert into mes.mail_attempts(outbox_id,type,at,attempt,result,error,reply)
                               values(?,?,?,?,?,?,?)""",
                            (oid, kind, attempted_at, attempts + 1, result,
                             error or ("recipients_partly_refused" if refused else None), reply))
        alert = kind in MAIL_ALERTS
        outstanding = error is not None or bool(refused)
        delivery.record(db, cursor.lastrowid, refused, error, completed=not alert or not outstanding)
        db.execute("delete from mes.mail_attempts where id <= (select max(id)-? from mes.mail_attempts)",
                   (ATTEMPT_HISTORY,))
        db.execute("delete from mes.mail_coverage where attempt_id not in (select id from mes.mail_attempts)")
        exhausted = alert and attempts + 1 >= ledger.ALERT_ATTEMPT_LIMIT
        if outstanding and alert:
            db.execute("insert or ignore into mes.mail_first_failure values(?,?)", (oid, time.time()))
        if not outstanding:
            db.execute("delete from mes.mail_first_failure where id=?", (oid,))
            db.execute("delete from mes.mail_round_start where id=?", (oid,))
        if outstanding and exhausted:
            db.execute("insert into mes.mail_failed values(?,?,?,?,?)", (oid, kind, body, attempted_at, attempts + 1))
        # A test message is tried once: its result is for the person who pressed the button.
        if not outstanding or exhausted or not alert:
            db.execute("delete from mes.mail_manual_round where id=?", (oid,))
            db.execute("delete from mes.mail_outbox where id=?", (oid,))
        else:
            db.execute("update mes.mail_outbox set attempts=attempts+1,due=? where id=?",
                       (time.time() + min(3600, 2 ** min(attempts + 1, 12)), oid))


def _nothing_waits(directory):
    """Is there no mail that time alone makes due?"""
    with _ledger().connection(directory) as db:
        return not db.execute("select 1 from mes.mail_route").fetchone() or not (
            db.execute("select 1 from mes.mail_outbox limit 1").fetchone()
            or db.execute("select 1 from mes.mail_failed limit 1").fetchone())


def _dispatch_file(file, origin, resting=None):
    from . import unstarted

    step, directory = "Alert mail ledger unavailable", file.parent
    resting = resting or at_rest.Resting()
    try:
        at, marks = at_rest.now(), (at_rest.records(directory), at_rest.by_heart(directory))
        if resting.holds(directory, marks) or at_rest.linked(directory) or _ledger().opening(directory):
            return
        if deliver(directory, origin):
            unstarted.works(directory, step)
            if at_rest.settled(marks, at):
                resting.keep(directory, marks, at, float("inf") if _nothing_waits(directory) and not unstarted.failing(directory) else None)
    except Exception as exc:
        unstarted.say(directory, step, exc)


def dispatch(app):
    """A sender thread of its own, so a slow relay never delays the MES webhook."""

    stop = app.state.inspection_shutdown

    def loop():
        resting = at_rest.Resting()
        while not stop.wait(1):
            origin = getattr(app.state, "public_origin", None)
            for directory in at_rest.ledgers(app.state.project_dir):
                if stop.is_set():
                    return
                # One damaged project never ends every project's mail.
                _dispatch_file(directory / _ledger().FILE, origin, resting)

    thread = threading.Thread(target=loop, name="AlertMail", daemon=True)
    thread.start()
    _ledger().background(app, thread)


# --- routes --------------------------------------------------------------------------------------

class MailServer(BaseModel):
    configured: bool
    problem: str | None = None
    host: str | None = None
    port: int | None = None
    security: Literal["starttls", "tls", "none"] | None = None
    sender: str | None = None
    authenticated: bool = False


class MailAttempt(BaseModel):
    deliveryId: int
    type: str
    attemptedAt: str
    attempt: int
    result: Literal["sent", "partial", "failed", "already_accepted"]
    coverage: mail_recipients.MailCoverage | None = None
    error: str | None = None
    reply: int | None = None


class FailedMail(BaseModel):
    deliveryId: int
    type: MailAlertType
    failedAt: str
    attempts: int
    partial: bool = False


class FailedMailList(BaseModel):
    failed: list[FailedMail]
    retrying: list[alert_retries.RetryingAlert] = Field(default_factory=list)
    blocked: Literal["relay", "recipients"] | None = None


class AlertMailState(BaseModel):
    server: MailServer
    enabled: bool
    recipients: list[str]
    configuredBy: str | None = None
    updatedAt: str | None = None
    pendingCount: int
    attempts: list[MailAttempt]
    failed: list[FailedMail]


class MailRecipients(BaseModel):
    model_config = ConfigDict(extra="forbid")
    recipients: list[str] = Field(max_length=mail_transport.MAX_RECIPIENTS)


class MailQueued(BaseModel):
    deliveryId: int


def _failed(db):
    rows = db.execute("""select id, type, failed_at, attempts,
                                exists(select 1 from mes.mail_accepted where outbox_id=f.id)
                         from mes.mail_failed f order by failed_at desc, id desc""")
    return [dict(deliveryId=i, type=t, failedAt=at, attempts=n, partial=bool(partial))
            for i, t, at, n, partial in rows]


def _directory(request):
    return store.v2_dir(routes._project(request))


@router.get("/alert-mail", response_model_exclude_unset=True, openapi_extra=policy("read"))
def alert_mail_state(project_id: str, request: Request, response: Response) -> AlertMailState:
    with _ledger().reading(_directory(request)) as db:
        db.execute("begin")
        route = db.execute("select recipients,actor,updated_at from mes.mail_route").fetchone()
        pending, _, revision = _ledger().queue_state(db, mail=True)
        response.headers[_ledger().QUEUE_REVISION] = revision
        attempts = mail_recipients.history(db, route, ATTEMPT_HISTORY)
        failed = _failed(db)
    # Addresses that cannot be read reach nobody: the page offers to save them again.
    recipients = mail_recipients.addresses(route[0]) or [] if route else []
    return dict(server=MailServer(**mail_transport.summary()).model_dump(), enabled=bool(recipients),
                recipients=recipients, configuredBy=route[1] if route else None,
                updatedAt=route[2] if route else None, pendingCount=pending, failed=failed,
                attempts=attempts)


def relay_blocked(db) -> bool:
    """A missing or invalid relay matters only to projects that enabled mail."""
    return bool(db.execute("select 1 from mes.mail_route").fetchone()) and not mail_transport.summary()["configured"]


@router.get("/alert-mail/failures", openapi_extra=policy("read"))
def alert_mail_failures(project_id: str, request: Request) -> FailedMailList:
    directory = _directory(request)
    if not (directory / _ledger().FILE).is_file():
        return {"failed": []}
    with _ledger().connection(directory) as db:
        db.execute("begin")
        failed = _failed(db)
        blocked = "relay" if relay_blocked(db) else None
        route = db.execute("select recipients from mes.mail_route").fetchone()
        if failed and not (route and mail_recipients.addresses(route[0])):
            blocked = "recipients"
        return {"failed": failed, "retrying": alert_retries.pending(db, mail=True), "blocked": blocked}


def checked_recipients(values):
    result, seen = [], set()
    for value in values:
        address = mail_transport.valid_address(value.strip() if isinstance(value, str) else value)
        if not address:
            raise ApiV2Error(422, "invalid_recipient", f"메일 주소 형식이 아닙니다: {_plain(value, 80)}",
                             details={"recipient": _plain(value, 80)})
        if address.lower() not in seen:
            seen.add(address.lower())
            result.append(address)
    return result


def _check_mail_revision(db, request):
    row = db.execute("select updated_at from mes.mail_route").fetchone()
    current = row[0] if row else None
    revision = request.headers.get("X-Modu-Mail-Revision")
    if revision is not None and revision != (current or "none"):
        raise ApiV2Error(412, "stale_mail", "받을 주소가 바뀌었습니다. 현재 주소를 불러와 다시 확인하십시오.")
    return current


@router.put("/alert-mail", response_model_exclude_unset=True, openapi_extra=policy("direct"))
def set_alert_mail(project_id: str, request: Request, body: MailRecipients, response: Response) -> AlertMailState:
    recipients = checked_recipients(body.recipients)
    if recipients and not mail_transport.summary()["configured"]:
        raise ApiV2Error(409, "mail_unavailable",
                         "설치 관리자가 서비스 환경에 메일 중계 서버를 설정해야 메일 통보를 켤 수 있습니다.")
    actor = getattr(request.state, "team_actor", {}).get("username", "process-token")
    with _ledger().connection(_directory(request)) as db:
        db.execute("begin immediate")
        _check_mail_revision(db, request)
        _ledger().check_queue(db, request, mail=True)
        if recipients:
            if not db.execute("select 1 from mes.mail_route").fetchone():
                # Conditions that are already active are mailed to the first recipients.
                db.execute("delete from mes.mail_active")
            db.execute("insert or replace into mes.mail_route values(1,?,?,?)",
                       (json.dumps(recipients), actor, datetime.now(timezone.utc).isoformat()))
        else:
            db.execute("delete from mes.mail_route")
            db.execute("delete from mes.mail_active")
            db.execute("delete from mes.mail_accepted where outbox_id in (select id from mes.mail_outbox)")
            db.execute("delete from mes.mail_first_failure where id in (select id from mes.mail_outbox)")
            db.execute("delete from mes.mail_outbox")
            db.execute("delete from mes.mail_manual_round")
            db.execute("delete from mes.mail_round_start")
    return alert_mail_state(project_id, request, response)


@router.post("/alert-mail/test", status_code=202, openapi_extra=policy("direct"))
def test_alert_mail(project_id: str, request: Request) -> MailQueued:
    if not mail_transport.summary()["configured"]:
        raise ApiV2Error(409, "mail_unavailable", "설치 관리자가 서비스 환경에 메일 중계 서버를 설정해야 합니다.")
    body = dict(type="test", project=project_id, time=datetime.now(timezone.utc).isoformat())
    with _ledger().connection(_directory(request)) as db:
        db.execute("begin immediate")
        body["mailRevision"] = _check_mail_revision(db, request)
        cursor = db.execute("insert into mes.mail_outbox(body) select ? where exists(select 1 from mes.mail_route)",
                            (json.dumps(body),))
        if not cursor.rowcount:
            raise ApiV2Error(409, "mail_disabled", "메일 받을 주소를 먼저 저장하십시오.")
        return {"deliveryId": cursor.lastrowid}


@router.post("/alert-mail/failures/{delivery_id}/retry", status_code=202, openapi_extra=policy("direct"))
def retry_alert_mail(project_id: str, delivery_id: int, request: Request) -> MailQueued:
    directory = _directory(request)
    if not (directory / _ledger().FILE).is_file():
        raise not_found("전송 실패 메일")
    with _ledger().connection(directory) as db:
        db.execute("begin immediate")
        row = db.execute("select body,unixepoch(failed_at) from mes.mail_failed where id=?", (delivery_id,)).fetchone()
        if not row:
            raise not_found("전송 실패 메일")
        alert_retries.refuse_line_input(db, row[0])
        if not db.execute("select 1 from mes.mail_route").fetchone():
            raise ApiV2Error(409, "mail_disabled", "메일 받을 주소를 먼저 저장하십시오.")
        if not mail_transport.summary()["configured"]:
            raise ApiV2Error(409, "mail_unavailable", "메일 중계 서버 설정을 복구한 뒤 다시 보내십시오.")
        if row[1] is not None:
            db.execute("insert or ignore into mes.mail_first_failure values(?,?)", (delivery_id, row[1]))
        db.execute("insert or replace into mes.mail_manual_round values(?)", (delivery_id,))
        db.execute("insert or replace into mes.mail_round_start values(?,?)", (delivery_id, time.time()))
        db.execute("insert into mes.mail_outbox(id,body) values(?,?)", (delivery_id, row[0]))
        db.execute("delete from mes.mail_failed where id=?", (delivery_id,))
    return {"deliveryId": delivery_id}
