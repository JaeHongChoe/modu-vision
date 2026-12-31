"""Whoever may be the second person gets no report that a photo is in which is still open for them.

A report says who decided what, and cannot be taken back after it was handed out. That a photo waits is not told either
(``access.plain_reader``): so the answer is one and the same for a photo nobody decided and for one that somebody else has
decided first. Asked when a report is ordered, ordered again, looked up and handed out, and once more when it is issued."""
import json
from contextlib import closing

from . import access, decision_records, held_now, inspection, record_recovery, stored_values, store, waiting_records
from .errors import ApiV2Error

OPEN = "report_photos_open"
SENTENCE = "아직 판정하지 않은 사진이 있어 보고서를 만들 수 없습니다. 남은 사진을 모두 판정한 뒤 만들거나 관리자에게 요청하십시오."
UNREADABLE = "읽을 수 없는 판정 기록이 있어 보고서를 만들 수 없습니다. 보고서는 프로젝트 담당자에게 요청하십시오."


def require_no_open_photo(request, project, kind, target):
    """``kind`` and ``target``: as in the order of a report. Managers, administrators and a project without the check by two
    persons are asked in ``access.enforce``."""
    state = store.metadata(project)[0]
    reader = access.plain_reader(state, getattr(request.state, "team_actor", None))
    directory = store.v2_dir(project)
    if not reader or not (directory / decision_records.FILE).is_file():
        return
    if (content := _content(state, kind, target)) is None:
        return   # there is no such thing: the route says so
    with decision_records.connection(directory) as db:
        if _any_open(db, project, state, reader, kind, target, *content):
            raise ApiV2Error(403, OPEN, SENTENCE)


def _content(state, kind, target):
    """``(model, until)`` of the records that are in the report; of an inspection, nothing more is needed. A sheet counts what
    its model had judged until then."""
    if kind == "evaluation":
        entry = next((entry for entry in state.get("evaluationSheets") or [] if entry["id"] == target), None)
        return entry and (entry["modelId"], entry["createdAt"][:19])
    return (target, None) if kind == "model" else (None, None)


PART = 2000


def _every(db, model):
    """The records that can be of this model, while the index is not complete. All are read, in parts: whoever saves a decision
    meanwhile waits for one part and not for the whole ledger."""
    last, plain = 0, model.isascii() and model.replace("-", "").replace("_", "").isalnum()
    while rows := db.execute("""select rowid,id,at,body,coalesce(json_valid(body),0) from mes.decisions where rowid>?
                                order by rowid limit ?""", (last, PART)).fetchall():
        for last, identifier, at, body, valid in rows:
            text = body if isinstance(body, str) else ""
            # No JSON, no text, or JSON that is no record (R660): it may be any photo of the model.
            if not valid or text.startswith(record_recovery.NO_TEXT) or not text.lstrip().startswith("{"):
                raise ApiV2Error(403, "decision_unreadable", UNREADABLE)
            # Reading a body takes most of the time. One without the name of the model is of another one.
            if not (plain and text) or model in text or "\\u00" in text:
                yield identifier, at, body


def _any_open(db, project, state, reader, kind, target, model, until):
    deleted, directory, modes = inspection.deleted_run_ids(state), store.v2_dir(project), {}
    # What the model passed and a person is asked about now. While the index is not complete each record says it itself.
    held = held_now.read(project, state, ledger=db)
    ready = held.ready
    if kind == "inspection":
        among, args = "d.id>=? and d.id<?", record_recovery.keys(target)
        unread = db.execute(f"select 1 from mes.decisions d where {among} and not coalesce(json_valid(body),0) limit 1", args).fetchone()
        rows = db.execute(f"select id,at,body from mes.decisions d where {among}", args)
    else:
        unread = ready and waiting_records.unread(db, nameless=False)   # a record that cannot be read may be any photo of the model
        if ready:
            # One small row stands for each record that can wait, so the ledger is not read for this.
            db.execute("drop table if exists temp.candidates")
            waiting_records.photo_candidates(db, state, ())
            db.execute(f"insert or ignore into temp.candidates select id from mes.trend_waiting where kind={waiting_records.LINE}")
            rows = db.execute("select d.id,d.at,d.body from temp.candidates c cross join mes.decisions d on d.id=c.id")
        else:
            rows = _every(db, model)
    if unread:
        rows.close()
        raise ApiV2Error(403, "decision_unreadable", UNREADABLE)

    def inside(identifier, at, of):
        """Nobody is asked about a photo of an inspection that was deleted."""
        return ((identifier or "").rpartition("-")[0] not in deleted and (kind == "inspection" or of == model)
                and (until is None or (at or "")[:19] <= until))

    # A refusal keeps this frame until it was answered; a reading left open in it would let nobody store meanwhile.
    with closing(rows):
        for identifier, at, body in rows:
            if (row := record_recovery.readable(body)) is None:
                raise ApiV2Error(403, "decision_unreadable", UNREADABLE)
            if not inside(identifier, at, row.get("modelId")):
                continue
            decision_records.restore_sorting(row, directory, modes)
            if row.get("sorting"):
                continue
            if (not row.get("humanVerdict") and stored_values.record(row)["verdict"] in ("재검", "REVIEW")
                    or decision_records.hidden_review(row, state, reader) or not ready and held.record(row)):
                return True
    if kind == "inspection":
        return any(hold.people is None for hold in held.of(target, ledger=db).values())
    for identifier in held.rejected:
        row = db.execute("select at,body from mes.decisions where id=?", (identifier,)).fetchone()
        if row and inside(identifier, row[0], (record_recovery.readable(row[1]) or {}).get("modelId")):
            return True
    if not ready or not held.together:
        return False   # not ready: each record was asked above
    query, given = held.model("w.basis in (select value from json_each(?)) and (? is null or substr(w.at,1,19)<=?)",
                              (json.dumps(held_now.bases(db, model)), until, until), index=held_now.BASIS)
    return any(identifier.rpartition("-")[0] not in deleted for identifier, _ in db.execute(query, given))
