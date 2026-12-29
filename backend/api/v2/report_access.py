"""Whoever may be the second person gets no report that a photo is in which is still open for them.

A report says who decided what, and cannot be taken back after it was handed out. That a photo waits is not told either
(``access.plain_reader``): so the answer is one and the same for a photo nobody decided and for one that somebody else has
decided first. Asked when a report is ordered, ordered again, looked up and handed out, and once more when it is issued."""
import json

from . import access, decision_records, held_now, inspection, record_recovery, stored_values, store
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
    """``(condition, arguments)`` of the records that are in the report. A sheet counts what its model had judged until then."""
    if kind == "inspection":
        return "d.id>=? and d.id<?", record_recovery.keys(target)
    if kind == "model":
        return "json_extract(d.sound,'$.modelId')=?", (target,)
    entry = next((entry for entry in state.get("evaluationSheets") or [] if entry["id"] == target), None)
    return entry and ("json_extract(d.sound,'$.modelId')=? and substr(d.at,1,19)<=?", (entry["modelId"], entry["createdAt"][:19]))


def _any_open(db, project, state, reader, kind, target, where, args):
    deleted, directory, modes = inspection.deleted_run_ids(state), store.v2_dir(project), {}
    records = "(select id,at,body,case when json_valid(body) then body end as sound from mes.decisions)"
    # A record that cannot be read may be any photo of the model; that of an inspection names it.
    if db.execute(f"select 1 from {records} d where d.sound is null and {where if kind == 'inspection' else '1'} limit 1",
                  args if kind == "inspection" else ()).fetchone():
        raise ApiV2Error(403, "decision_unreadable", UNREADABLE)

    def there(identifier):
        """Nobody is asked about a photo of an inspection that was deleted."""
        return identifier.rpartition("-")[0] not in deleted

    for identifier, raw in db.execute(f"""select d.id,d.sound from {records} d where {where}
            and (json_extract(d.sound,'$.humanVerdict') is not null or json_extract(d.sound,'$.verdict') in ('재검','REVIEW')
                 or json_extract(d.sound,'$.lineSecondCheck.state')='pending')""", args):
        if not there(identifier):
            continue
        row = json.loads(raw)
        decision_records.restore_sorting(row, directory, modes)
        if row.get("sorting"):
            continue
        if (not row.get("humanVerdict") and stored_values.record(row)["verdict"] in ("재검", "REVIEW")
                or decision_records.hidden_review(row, state, reader)):
            return True
    # What the model passed and a person is asked about now.
    held = held_now.read(project, state, ledger=db)
    if kind == "inspection":
        return any(hold.people is None for hold in held.of(target, ledger=db).values())
    query, given = held.model()
    return any(there(identifier) for identifier, in db.execute(
        f"""select d.id from (select id from ({query}) union select value from json_each(?)) h
            cross join {records} d on d.id=h.id where {where}""", (*given, json.dumps(list(held.rejected)), *args)))
