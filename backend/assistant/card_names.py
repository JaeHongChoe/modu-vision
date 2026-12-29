"""The names, as the pages show them, of whatever an approved call names by an internal number.

A card is read by a person: they see ``a.png`` and never ``p_3f…``. The number itself travels beside the name (``id``), for the
technical details that only an administrator opens. Where a thing has no name any more, the card says that, not the number.
Nothing here says what somebody decided: only names, and for models and jobs when they were started."""

import json
from contextlib import closing
from pathlib import Path

PHOTO, MODEL, RUN, JOB, RECORD, SNAPSHOT, PROJECT, PERSON, KEY, ITEM = (
    "사진", "모델", "검사", "작업", "결정 기록", "저장한 시점", "프로젝트", "사용자", "라인 키", "항목")
KINDS = {
    **dict.fromkeys(("photo_id", "photoId", "ids", "photoIds", "referencePhotoId", "highPhotoId", "lowPhotoId", "donorId"), PHOTO),
    **dict.fromkeys(("model_id", "modelId", "transcriptModelId", "models", "leftOut"), MODEL),
    **dict.fromkeys(("decision_id", "decisionId", "decisionIds"), RECORD),
    **dict.fromkeys(("snapshot_id", "snapshot"), SNAPSHOT), **dict.fromkeys(("userId", "losingAccess"), PERSON),
    **dict.fromkeys(("job_id", "jobId"), JOB),
    "jid": RUN, "project_id": PROJECT, "kid": KEY, "item": ITEM,
}
# What the server needs to find the same record again, also a mark of a photo (``id``: the card names a mark by its class and
# place, as the pages do). It names nothing that a person decides.
TECHNICAL = frozenset({"revision", "revisions", "operationId", "photoVersion", "proposalId", "answerRegionIds", "selectionRevision",
                       "policyRevision", "decisionRevision", "decisionRevisions", "evidenceHash", "id", "pid", "index", "undoRevision", "runId", "visibleMs", "activeMs"})
JOBS = {"training": "모델 학습", "search": "후보 학습", "import": "사진 가져오기", "prelabel": "사전 박스 만들기"}
FEATURES = "특징 계산"


def kind(tool, field):
    if tool == "cancel_embeddings" and field == "jid":
        return JOB
    if tool == "propagate_smart_prompt" and field == "target":
        return PHOTO
    return KINDS.get(field)


def unknown(what):
    return f"이름을 확인할 수 없는 {what}"


def asked(tool, args):
    """``{(kind, id)}`` for every internal number in the arguments."""
    found = set()

    def walk(value, field):
        if isinstance(value, dict):
            for key, child in value.items():
                walk(child, key)
        elif isinstance(value, list):
            for child in value:
                walk(child, field)
        elif isinstance(value, str) and (what := kind(tool, field)):
            found.add((what, value))

    walk(args, None)
    return found


def _jobs(state, ids):
    from backend.api.v2 import display_names

    names = {}
    for ident in ids:
        job = state["jobs"].get(ident)
        if job and (name := JOBS.get(job.get("kind"))):
            when = display_names.local_timestamp(job.get("created_at"), seconds=True)
            names[ident] = f"{name} · {when} 접수" if when else name
    return names


def _runs(project, state, ids):
    from fastapi import HTTPException

    from backend.api.v2 import inspection
    from backend.api.v2.errors import ApiV2Error

    names = {}
    for ident in ids:
        try:
            names[ident] = inspection.status(inspection.receipt(project, ident), check_state=state)["displayName"]
        except (ApiV2Error, HTTPException, OSError, KeyError, TypeError, ValueError):
            continue
    return names


def _records(project, ids):
    from backend.api.v2 import decision_records, store

    directory = store.v2_dir(project)
    if not ids or not (directory / decision_records.FILE).is_file():
        return {}
    with decision_records.connection(directory) as db:
        rows = db.execute("select id, case when json_valid(body) then json_extract(body,'$.name') end from mes.decisions "
                          "where id in (select value from json_each(?))", (json.dumps(sorted(ids)),)).fetchall()
    return {ident: name for ident, name in rows if isinstance(name, str)}


def _in_project(project, wanted):
    from backend.api.v2 import photo_pages, store

    from .card_models import named

    names = {}
    with store.project_lock(project), photo_pages.arranged_connection(project) as db:
        state, _ = photo_pages.metadata(db)
        if photos := wanted.get(PHOTO):
            listed = json.dumps(sorted(photos))
            for table in ("excluded_photos", "photos"):
                with closing(db.execute(f"select id, body from {table} where id in (select value from json_each(?))", (listed,))) as rows:
                    for ident, body in rows:
                        photo = json.loads(body)
                        names[PHOTO, ident] = photo.get("file") or photo.get("name")
        if wanted.get(MODEL) or wanted.get(JOB):
            state["jobs"] = photo_pages.records(db, "jobs")
            names.update(((MODEL, i), name) for i, name in named(project, state, wanted.get(MODEL, ())).items())
            names.update(((JOB, i), name) for i, name in _jobs(state, wanted.get(JOB, ())).items())
        for ident in wanted.get(SNAPSHOT, ()):
            row = db.execute("select name from snapshots where id=?", (ident,)).fetchone()
            names[SNAPSHOT, ident] = row and row[0]
    names.update(((RUN, i), name) for i, name in _runs(project, state, wanted.get(RUN, ())).items())
    names.update(((RECORD, i), name) for i, name in _records(project, wanted.get(RECORD, ())).items())
    return names


def names(core, user, tool, args, target, people=()):
    """``{(kind, id): name}`` of what the call names. ``people``: the accounts of this server."""
    from backend.api.v2 import store
    from starlette.requests import Request

    wanted = {}
    for what, ident in asked(tool, args):
        wanted.setdefault(what, set()).add(ident)
    found = {(PERSON, person["id"]): person["username"] for person in people}
    project_id = args.get("project_id")
    if not isinstance(project_id, str):
        return found
    found[PROJECT, project_id] = target.get("projectName")
    # The two cards that read the thing itself have named it already.
    if "kid" in args:
        found[KEY, args["kid"]] = (target.get("lineKey") or {}).get("name")
    if ITEM in wanted:
        found.update(((ITEM, item), (target.get("reviewItem") or {}).get("photoName")) for item in wanted[ITEM])
    if wanted.keys() & {PHOTO, MODEL, JOB, SNAPSHOT, RUN, RECORD}:
        request = Request({"type": "http", "app": core, "state": {"team_actor": user}})
        project = core.state.context_registry.local_project(project_id, request)
        if store.is_v2_project(Path(project["project_dir"])):
            found.update(_in_project(project, wanted))
    # The two cards that stop a job have read it. Its kind is the word that they already say, whichever ledger holds the job.
    if tool == "cancel_embeddings":
        found[JOB, args["jid"]] = FEATURES
    elif tool == "cancel_job" and (job := target.get("job")):
        found[JOB, args["job_id"]] = JOBS.get(job["kind"])
    return {key: name for key, name in found.items() if isinstance(name, str) and name.strip()}
