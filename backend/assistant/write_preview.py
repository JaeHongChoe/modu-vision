"""Approval cards for the assistant's writes that have no card of their own (security review RV-8).

Owner decision 2026-12-17: every assistant action that changes stored project data waits for a human approval card
that shows exactly what will change, and nothing is written before the person approves. The wording of the request
never grants or removes that. This module states, for each such tool, what the call will write: from the validated
request and, where a selection decides it, from the project read under its lock with the caller's access. The card
is computed again after approval and the write is refused (412) when anything differs.
"""

from collections import Counter
import json
from pathlib import Path

from fastapi import HTTPException
from pydantic import BaseModel, ValidationError
from starlette.requests import Request

from backend.contracts.josa import josa
from backend.api.v2 import photo_approval

from . import own_page

WRITES = (
    "exclude_photos", "restore_photos", "purge_excluded", "apply_photo_info", "assign_photos", "create_label", "create_project",
    "create_snapshot", "delete_snapshot", "describe_model", "compare_models", "set_recipe", "create_inspection_report", "create_model_report",
    "create_smart_proposal", "propagate_smart_prompt", "generate_synthetic_preview", "ask_label_confirmation",
    "reserve_import", "import_photos", "rename_label", "delete_label",
)
UNAVAILABLE = "바꿀 내용을 확인할 수 없습니다. 대상을 다시 읽은 뒤 요청하십시오."
GOOD_LABEL_ON_PAGE = ("이 이름표에는 확인 요청이 열렸거나 모델이 찾지 못한 불량으로 남은 사진이 있어 도우미가 양품 이름표로 지정할 수 없습니다. "
                      "‘사진과 이름표’ 화면에서 사진 수를 확인하고 직접 지정하십시오.")
LABEL_IN_USE = "사용 중인 이름표는 삭제할 수 없습니다. 사진과 이름표에서 사용 중인 사진을 확인하십시오."
LABEL_UNAVAILABLE = "이름표를 바꾸지 않았습니다. 새 이름이 등록된 이름이나 다른 이름표가 쓰던 이름과 겹치지 않는지 확인하십시오."
ROLES = {"good": "양품", "defect": "불량"}
# The names the screens use (web/src/messages.synthetic.ts, web/src/messages.enhancement.ts).
KINDS = {"scratch": "긁힘", "crack": "균열", "spot": "반점", "stain": "얼룩", "chip": "깨짐", "dent": "눌림",
         "discolouration": "변색", "particle": "이물"}
METHODS = {"restoration": "사진 쌍 복원", "denoise": "잡음 제거", "deblur": "흐림 보정", "clahe": "국소 대비 보정",
           "flat_field": "평탄장 보정", "illumination": "조명 보정", "sharpen": "선명화", "bicubic": "바이큐빅 확대",
           "lanczos": "Lanczos 확대", "realesrnet": "RealESRNet 4배 확대"}
RECIPE_FIELDS = (("scale", "배율"), ("strength", "강도"), ("sigma", "흐림 폭"), ("regularization", "정규화"),
                 ("clipLimit", "대비 한도"), ("gamma", "감마"), ("referenceGrid", "기준 격자"), ("modelId", "복원 모델"))
INFO_FIELDS = (("lot", "LOT"), ("camera", "카메라"), ("taken", "촬영 시각"))


def request_body(name, body):
    """What the card carries besides the lines: nothing of a large list (ids, paths, regions), which stays in the
    approved call itself and is counted on the card."""
    if not isinstance(body, dict):
        return {}
    if name in {"exclude_photos", "restore_photos", "purge_excluded", "apply_photo_info", "assign_photos", "reserve_import",
                "propagate_smart_prompt", "generate_synthetic_preview"}:
        return {}
    return body


def _parse(model, body):
    try:
        return model.model_validate(body if body is not None else {})
    except ValidationError:
        raise HTTPException(422, UNAVAILABLE) from None


def _quote(value):
    return "‘" + str(value) + "’"


def _count(n, unit="장"):
    return f"{n:,}{unit}"


def _project(core, user, project_id):
    from backend.api.v2 import store

    scoped = Request({"type": "http", "app": core, "state": {"team_actor": user}})
    project = core.state.context_registry.local_project(project_id, scoped)
    if not store.is_v2_project(Path(project["project_dir"])):
        raise HTTPException(404, UNAVAILABLE)
    return project, scoped


def _label_lines(task, bodies):
    """Per-label counts of the photos (classification, anomaly) or how many carry boxes and confirmations."""
    lines = []
    if task in ("classification", "anomaly"):
        labels = Counter(body.get("label") for body in bodies)
        for label, n in sorted(labels.items(), key=lambda item: (item[0] is None, str(item[0] or ""))):
            name = "이름표 없음" if label is None else ROLES.get(label, label) if task == "anomaly" else label
            lines.append(f"{_quote(name)} · {_count(n)}")
    else:
        boxed = sum(bool(body.get("boxes")) for body in bodies)
        if boxed:
            lines.append(f"박스가 있는 사진 {_count(boxed)}")
    reviewed = sum(bool(body.get("reviewed")) for body in bodies)
    if reviewed:
        lines.append(f"확인 완료로 표시된 사진 {_count(reviewed)}")
    return lines


def _selected(core, user, project_id, selection, action, body=None):
    """The photos a selection (ids or filter) picks now, read under the project lock with the caller's access."""
    from backend.api.v2 import access, photo_pages, photo_tags, store
    from backend.api.v2.errors import ApiV2Error

    project, _ = _project(core, user, project_id)
    try:
        with store.project_lock(project), photo_pages.arranged_connection(project) as db:
            state, _ = photo_pages.metadata(db)
            access.require_action(access.role(state, user), action)
            n = photo_tags.select(db, selection, project["task"])
            review, bodies = photo_approval.selected(db, body)
    except ApiV2Error as exc:
        raise HTTPException(exc.status, exc.message) from None
    if selection.ids is not None and n != len(set(selection.ids)):
        raise HTTPException(422, UNAVAILABLE)
    return project["task"], bodies, review


def _undo(core, user, project_id, revision):
    from backend.api.v2 import access, photo_pages, photo_work, store
    from backend.api.v2.errors import ApiV2Error

    project, request = _project(core, user, project_id)
    try:
        with store.project_lock(project), photo_pages.arranged_connection(project) as db:
            state, _ = photo_pages.metadata(db)
            access.require_action(access.role(state, user), "manage")
            eligible = {p["value"] for p in photo_work.labellers(request, state)}
            rows = photo_work.undo_rows(db, revision, photo_work.actor_name(request), eligible)
            return photo_approval.undo(rows)
    except ApiV2Error as exc:
        raise HTTPException(exc.status, exc.message) from None


def _excluded(core, user, project_id, ids, action):
    from backend.api.v2 import access, photo_pages, store
    from backend.api.v2.errors import ApiV2Error

    project, _ = _project(core, user, project_id)
    try:
        with store.project_lock(project), photo_pages.arranged_connection(project) as db:
            state, _ = photo_pages.metadata(db)
            access.require_action(access.role(state, user), action)
            bodies = {pid: json.loads(raw) for pid, raw in db.execute(
                "SELECT id,body FROM excluded_photos WHERE id IN (SELECT value FROM json_each(?)) ORDER BY id",
                (json.dumps(sorted(set(ids))),))}
    except ApiV2Error as exc:
        raise HTTPException(exc.status, exc.message) from None
    if len(bodies) != len(set(ids)):
        raise HTTPException(422, UNAVAILABLE)
    return project["task"], bodies


def _snapshot_for_removal(core, user, project_id, snapshot_id):
    """Names are unique within a project, but a new snapshot can reuse a deleted name. Always look up the id."""
    from backend.api.v2 import access, photo_pages, photo_tags, store
    from backend.api.v2.errors import ApiV2Error

    project, _ = _project(core, user, project_id)
    try:
        with store.project_lock(project), photo_pages.arranged_connection(project) as db:
            state, _ = photo_pages.metadata(db)
            access.require_action(access.role(state, user), "manage")
            _, name, _, _, _, summary = photo_tags.require_snapshot(db, snapshot_id)
            return name, json.loads(summary)["total"]
    except ApiV2Error as exc:
        raise HTTPException(exc.status, exc.message) from None


def _state(core, user, project_id):
    from backend.api.v2 import access, store

    project, _ = _project(core, user, project_id)
    state = store.read_state(project)
    if access.role(state, user) is None:
        raise HTTPException(403, UNAVAILABLE)
    return project, state


def check_good_label(core, user, project_id, label):
    """A class whose photos wait becomes the good label on its page only: there a person reads how many there are."""
    from backend.api.v2 import label_requests
    from backend.api.v2.errors import ApiV2Error

    project, state = _state(core, user, project_id)
    try:
        label_requests.refuse_good_class(project, state, label, keep=False)
    except ApiV2Error as exc:
        raise HTTPException(exc.status, GOOD_LABEL_ON_PAGE) from None


def check_new_label(core, user, project_id, label):
    """The rule of the page and the route: a new label takes no name that was another label's."""
    from backend.api.v2 import label_names, store
    from backend.api.v2.errors import ApiV2Error

    project, state = _state(core, user, project_id)
    try:
        label_names.refuse_other(project, state, [store.clean_label(label)])
    except ApiV2Error as exc:
        raise HTTPException(exc.status, LABEL_UNAVAILABLE) from None


def _label_request(core, user, project_id, body):
    """There is no card (AD-15): the second person reads the reason as the words of who asks. A request that the route would
    refuse is refused with its own words, before anybody is sent to a page. The reason of the call is not looked at."""
    from backend.api.v2 import access, label_requests
    from backend.api.v2.errors import ApiV2Error

    asked = _parse(label_requests.LabelRequestInput,
                   {**body, "reason": "사유는 화면에서"} if isinstance(body, dict) else body)
    project, state = _state(core, user, project_id)
    try:
        access.require_action(access.role(state, user), "review")
        rows = label_requests.checked_request(project, state, asked)
    except ApiV2Error as exc:
        raise HTTPException(exc.status, exc.message) from None
    board = project["task"] in ("classification", "anomaly") and all(
        missed and label_requests.is_good(project, state, {"label": proposal["label"]}) for _, proposal, missed in rows)
    raise own_page.label_confirmation([row.photoId for row in asked.photos], board)


def _label_change(core, user, name, args):
    """Count exactly the references the label routes will touch, including boxes and mask classes."""
    from backend.api.v2 import access, label_names, routes, segmentation, store
    from backend.api.v2.errors import ApiV2Error

    try:
        project, state = _state(core, user, args["project_id"])
        task = project["task"]
        if task not in {"classification", "detection", "segmentation"}:
            raise HTTPException(422, LABEL_UNAVAILABLE)
        old = routes._label(state, args.get("label"))
        normal = task == "classification" and store.normal_label(state) == old
        photos = state["photos"].values()
        if task == "detection":
            counts = [sum(box["cls"] == old for box in photo["boxes"]) for photo in photos]
            count = sum(n > 0 for n in counts)
            affected = f"사진 {_count(count)} · 박스 {_count(sum(counts), '개')}"
        elif task == "segmentation":
            count = sum(old in photo.get("maskClasses", []) for photo in photos)
            affected = f"영역 이름이 바뀌는 사진 {_count(count)}"
        else:
            count = sum(photo["label"] == old for photo in photos)
            affected = f"이름표가 바뀌는 사진 {_count(count)}"
        if name == "delete_label":
            if count or (task == "segmentation" and any(old in p.get("defectPixels", {}) for p in photos)):
                raise HTTPException(409, LABEL_IN_USE)
            lines = [f"빈 이름표 {josa(_quote(old), '을/를')} 삭제합니다.",
                     "이 이름표를 쓰는 사진은 0장입니다. 사진은 삭제하지 않습니다."]
            if normal:
                access.require_action(access.role(state, user), "manage")
                lines.append("프로젝트의 양품 이름표 지정도 해제합니다.")
        else:
            new = store.clean_label(_parse(routes.LabelBody, args.get("body")).name)
            if task == "segmentation":
                segmentation.require_classes([new])
            if new == old or store.find_label(state, new) not in (None, old):
                raise HTTPException(409, LABEL_UNAVAILABLE)
            label_names.refuse_other(project, state, [new], old)
            lines = [f"이름표 이름 · {_quote(old)} → {_quote(new)}", affected]
            if normal:
                lines.append("새 이름표도 양품으로 사용합니다.")
    except ApiV2Error as exc:
        if exc.status == 403:
            raise HTTPException(403, exc.message) from None
        raise HTTPException(exc.status, LABEL_UNAVAILABLE) from None
    return {"label": old, "writeChange": {"lines": lines}}


def _caption(task, photo):
    label = photo.get("label")
    if task == "anomaly":
        label = ROLES.get(label)
    elif task in ("detection", "segmentation"):
        # A mask palette may still list a class after its last pixel was erased.
        kinds = (photo.get("defectPixels", {}) if task == "segmentation"
                 else [box["cls"] for box in photo.get("boxes", [])])
        label = ", ".join(dict.fromkeys(kinds)) or ("불량 없음" if photo.get("reviewed") else None)
    return label or "이름표 없음"


def _field_photos(core, user, name, args):
    """Use the ledger's own reader policy. Resolve the bytes only on a browser request."""
    from backend.api.v2 import access, decision_records, record_recovery, store
    from backend.api.v2.errors import ApiV2Error

    project, request = _project(core, user, args["project_id"])
    body = args["body"]
    sending = name == "send_candidate"
    ids = [body["decisionId"]] if sending else body["decisionIds"]
    try:
        with store.project_lock(project):
            state = store.metadata(project)[0]
            access.require_action(access.role(state, user), access.ROUTES[name])
            request.state.blind_reader = access.blind_reader(project, state, user)
            with decision_records.connection(store.v2_dir(project)) as db:
                records = {did: record_recovery.readable(raw) for did, raw in db.execute(
                    "select id,body from mes.decisions where id in (select value from json_each(?))", (json.dumps(ids),))}
            if len(records) != len(ids) or any(not row or row.get("decisionId") != did for did, row in records.items()):
                raise HTTPException(422, UNAVAILABLE)
            shown = decision_records.decision_response(request, project, [records[did] for did in ids], len(ids), "json")
    except ApiV2Error as exc:
        raise HTTPException(exc.status, exc.message) from None
    photos = []
    for row in shown["items"]:
        if row.get("inspectionDeleted"):
            from .operation_preview import DELETED
            raise HTTPException(422, DELETED)
        latest = (row.get("overrideHistory") or [{}])[-1]
        label = row.get("verdict")
        if row.get("sorting") and latest.get("decision") and not latest.get("closureReason"):
            label = latest["decision"]
        photos.append(dict(id=row["decisionId"], name=row.get("name") or row["decisionId"], label=label or "판정 없음"))
    return {"cardPhotos": photos}


def preview(core, user, name, args, upload=None):
    """``{"writeChange": {"lines": [...]}}``: exactly what the call will write."""
    from backend.api.v2 import photo_tags, photo_work

    body = args.get("body")
    project_id = args.get("project_id")
    if name in {"send_candidate", "freeze_holdout"}:
        return _field_photos(core, user, name, args)
    if name == "compare_models":
        from backend.api.v2.training_options import Comparison
        from .comparison_preview import preview_comparison

        project, _ = _project(core, user, project_id)
        return preview_comparison(project, user, _parse(Comparison, body).models)
    if name == "exclude_photos":
        selection = _parse(photo_tags.PhotoSelection, body)
        if selection.filter is not None and not selection.selectionRevision:
            raise HTTPException(422, UNAVAILABLE)
        task, bodies, review = _selected(core, user, project_id, selection, "label")
        if not bodies:
            raise HTTPException(422, UNAVAILABLE)
        lines = [f"사진 {_count(len(bodies))}을 학습과 평가에서 뺍니다.", *_label_lines(task, bodies),
                 "뺀 사진은 다음 학습과 평가에 쓰이지 않습니다. ‘제외한 사진’에서 되돌릴 수 있습니다."]
    elif name in {"restore_photos", "purge_excluded"}:
        ids = _parse(photo_work.PhotoIds, body).ids
        purge = name == "purge_excluded"
        task, bodies = _excluded(core, user, project_id, ids, "manage" if purge else "label")
        review = photo_approval.excluded(bodies)
        if purge:
            names = {pid: photo.get("name") or photo.get("file") for pid, photo in bodies.items()}
            if len(names) != len(ids) or any(not isinstance(v, str) or not v.strip() for v in names.values()):
                raise HTTPException(422, UNAVAILABLE)
            lines = [f"제외한 사진 {_count(len(bodies))}의 파일과 기록을 영구 삭제합니다.",
                     *_label_lines(task, bodies.values()), "삭제한 뒤에는 복구할 수 없습니다."]
            return {"ids": ids, "photoNames": names, "writeChange": {"lines": lines}, "_review": review}
        lines = [f"제외한 사진 {_count(len(bodies))}을 프로젝트로 되돌립니다.", *_label_lines(task, bodies.values()),
                 "되돌린 사진은 다음 학습과 평가에 다시 쓰입니다."]
    elif name == "apply_photo_info":
        change = _parse(photo_tags.PhotoInfoChange, body)
        task, bodies, review = _selected(core, user, project_id, change.selection, "label", change)
        if not bodies:
            raise HTTPException(422, UNAVAILABLE)
        lines = [f"사진 {_count(len(bodies))}의 정보를 바꿉니다."]
        if change.addTags:
            lines.append("더하는 태그 · " + ", ".join(change.addTags))
        if change.removeTags:
            lines.append("지우는 태그 · " + ", ".join(change.removeTags))
        for field, title in INFO_FIELDS:
            value = getattr(change, field)
            if value.mode == "set":
                lines.append(f"{title} · {josa(_quote(value.value or ''), '으로/로')} 씁니다")
            elif value.mode == "clear":
                lines.append(f"{title} · 지웁니다")
        if len(lines) == 1:
            raise HTTPException(422, UNAVAILABLE)
        lines.append("이름표와 박스는 바뀌지 않습니다.")
    elif name == "assign_photos":
        assign = _parse(photo_work.PhotoAssign, body)
        if assign.undoRevision is not None:
            review = _undo(core, user, project_id, assign.undoRevision)
            lines = [f"이전에 맡긴 사진 {_count(len(review.ids))}을 맡기기 전 상태로 되돌립니다."]
        else:
            if assign.selection is None:
                raise HTTPException(422, UNAVAILABLE)
            task, bodies, review = _selected(core, user, project_id, assign.selection, "manage", assign)
            if not bodies:
                raise HTTPException(422, UNAVAILABLE)
            lines = [f"사진 {_count(len(bodies))}의 라벨링을 {_quote(assign.person)}에게 맡깁니다." if assign.person
                     else f"사진 {_count(len(bodies))}의 라벨링 담당을 해제합니다.",
                     "이름표와 박스는 바뀌지 않습니다."]
    elif name in {"rename_label", "delete_label"}:
        return _label_change(core, user, name, args)
    elif name == "patch_project":
        check_good_label(core, user, project_id, body["normalLabel"])
        return {}
    elif name == "ask_label_confirmation":
        _label_request(core, user, project_id, body)
    elif name == "create_label":
        check_new_label(core, user, project_id, _parse(_LabelBody, body).name)
        lines = [f"이름표 {josa(_quote(_parse(_LabelBody, body).name.strip()), '을/를')} 추가합니다.",
                 "사진의 이름표는 바뀌지 않습니다."]
    elif name == "create_project":
        from backend.api.v2.routes import CreateProjectBody

        from . import project_creation

        lines = project_creation.lines(_parse(CreateProjectBody, body))
    elif name == "create_snapshot":
        from backend.api.v2 import photo_pages, store

        snapshot = _parse(photo_tags.DataSnapshotBody, body)
        project, _ = _project(core, user, project_id)
        with store.project_lock(project), photo_pages.arranged_connection(project) as db:
            review = photo_approval.snapshot(db)
        title = " ".join(snapshot.name.split())
        if not title:
            raise HTTPException(422, UNAVAILABLE)
        lines = [f"지금의 사진과 이름표로 자료 시점 {josa(_quote(title), '을/를')} 저장합니다."]
        if snapshot.note and snapshot.note.strip():
            lines.append("메모 · " + " ".join(snapshot.note.split()))
        lines.append("사진과 이름표는 바뀌지 않습니다.")
    elif name == "delete_snapshot":
        title, count = _snapshot_for_removal(core, user, project_id, args.get("snapshot_id"))
        lines = [f"저장한 시점 {josa(_quote(title), '을/를')} 지웁니다. 기록한 사진은 {_count(count)}입니다.",
                 "저장한 시점 기록만 지워지며 사진과 이름표는 그대로입니다. 지운 시점은 되돌릴 수 없습니다."]
    elif name == "describe_model":
        from backend.api.v2.training_options import ModelDescription

        description = _parse(ModelDescription, body)
        _, state = _state(core, user, project_id)
        entry = state.get("jobs", {}).get(args.get("model_id"))
        if not isinstance(entry, dict):
            raise HTTPException(404, UNAVAILABLE)
        lines = ["이 모델의 이름이나 메모를 바꿉니다."]   # which one: ``card_models``
        for field, key, title in (("name", "displayName", "이름"), ("note", "note", "메모")):
            if field in description.model_fields_set:
                after = (getattr(description, field) or "").strip() or None
                lines.append(f"{title} · {_quote(entry.get(key) or '없음')} → {_quote(after or '없음')}")
        if len(lines) == 1:
            raise HTTPException(422, UNAVAILABLE)
    elif name == "set_recipe":
        from backend.api.v2.enhancement import EnhancementSetting

        setting = _parse(EnhancementSetting, body)
        _, state = _state(core, user, project_id)

        def told(model):
            return _name(core, user, name, dict(project_id=project_id, model_id=model), "model_id", model)

        lines = ["다음 학습과 검사의 전처리를 바꿉니다.",
                 "지금 · " + _recipe(state.get("enhancementRecipe"), told),
                 "바뀐 뒤 · " + _recipe(setting.recipe.model_dump(exclude_none=True) if setting.recipe else None, told),
                 "이미 학습한 모델은 바뀌지 않습니다."]
        return dict(writeChange={"lines": lines}, _sourceModel=(state.get("enhancementRecipe") or {}).get("modelId"))
    elif name == "create_inspection_report":
        from backend.api.v2 import inspection, store
        from .operation_preview import DELETED

        project, _ = _project(core, user, project_id)
        if args.get("jid") in inspection.deleted_run_ids(store.metadata(project)[0]):
            raise HTTPException(422, DELETED)
        lines = [f"{_thing(core, user, name, args, 'jid', args.get('jid'))}의 보고서 파일을 만듭니다.", "검사 결과와 판정은 바뀌지 않습니다."]
    elif name == "create_model_report":
        _state(core, user, project_id)
        lines = ["이 모델의 보고서 파일을 만듭니다.", "모델과 평가 결과는 바뀌지 않습니다."]
    elif name == "create_smart_proposal":
        lines = [f"{_thing(core, user, name, args, 'photo_id', args.get('photo_id'))}에 검토 전 자동 제안을 만듭니다.",
                 "제안은 사람이 검토해 받아들이기 전까지 이름표와 영역을 바꾸지 않습니다."]
    elif name == "propagate_smart_prompt":
        from backend.api.v2.smartlabel_transfer import SmartTransfer

        transfer = _parse(SmartTransfer, body)
        lines = [f"예시 사진 {_count(len(transfer.seeds))}을 바탕으로 "
                 f"{_thing(core, user, name, args, 'target', transfer.target)}에 검토 전 자동 제안을 만듭니다.",
                 "제안은 사람이 검토해 받아들이기 전까지 이름표와 영역을 바꾸지 않습니다."]
    elif name == "generate_synthetic_preview":
        if not isinstance(body, dict) or not isinstance(body.get("photoId"), str):
            raise HTTPException(422, UNAVAILABLE)
        options = body.get("options") if isinstance(body.get("options"), dict) else {}
        kinds = options.get("kinds") if isinstance(options.get("kinds"), list) else []
        lines = [f"{josa(_thing(core, user, name, args, 'photoId', body['photoId']), '으로/로')} 합성 불량 미리 보기를 만들어 저장합니다."]
        if kinds:
            lines.append("합성할 불량 종류 · " + ", ".join(KINDS.get(kind, str(kind)) for kind in kinds))
        lines.append("미리 보기는 학습 사진에 더해지지 않습니다.")
    elif name == "reserve_import":
        paths = body.get("paths") if isinstance(body, dict) else None
        count = len(paths) if isinstance(paths, list) else 0
        lines = [f"사진 가져오기 작업을 예약합니다 · 파일 {_count(count, '개')}",
                 "예약만 하며 사진은 아직 더해지지 않습니다."]
    elif name == "import_photos":
        if not upload or upload.tool != name or not upload.names:
            raise HTTPException(422, UNAVAILABLE)
        files, label = len(upload.names), upload.label
        lines = [f"첨부한 사진 {_count(files)}을 프로젝트에 넣습니다.",
                 f"이름표 · {_quote(label)}" if label else "이름표 · 폴더 이름을 따르거나 이름표 없이 넣습니다.",
                 "넣은 사진은 다음 학습과 평가에 쓰입니다."]
    else:
        raise HTTPException(422, UNAVAILABLE)
    if name in photo_approval.TOOLS:
        # Explicit IDs already appear under execution values. Expand filters and
        # per-photo current values here, including the complete undo assignment.
        if name in {"exclude_photos", "restore_photos", "apply_photo_info", "assign_photos"} and not (
                name == "assign_photos" and assign.undoRevision is not None):
            rows = [bodies[pid] for pid in review.ids] if name == "restore_photos" else bodies
            photos = [dict(id=pid, name=photo.get("file") or photo.get("name") or pid, label=_caption(task, photo))
                      for pid, photo in zip(review.ids, rows)]
            if name in {"apply_photo_info", "assign_photos"}:
                lines.extend(review.lines({photo["id"]: photo["name"] for photo in photos if photo["name"] != photo["id"]}))
            return {"cardPhotos": photos, "writeChange": {"lines": lines}, "_review": review}
        if name == "assign_photos":
            from .card_names import PHOTO, names

            told = names(core, user, name, dict(project_id=project_id, ids=list(review.ids)), {})
            lines.extend(review.lines({ident: text for (what, ident), text in told.items() if what == PHOTO}))
        return {"writeChange": {"lines": lines}, "_review": review}
    return {"writeChange": {"lines": lines}}


def _thing(core, user, tool, args, field, ident):
    """``_name`` in a sentence: 사진 ‘a.png’, or 이름을 확인할 수 없는 사진."""
    from .card_names import kind, unknown

    what, name = kind(tool, field), _name(core, user, tool, args, field, ident)
    return name if name == unknown(what) else f"{what} {name}"


def _name(core, user, tool, args, field, ident):
    """What the pages call the thing that ``args`` names by a number, or that it has no name any more."""
    from .card_names import kind, names, unknown

    what = kind(tool, field)
    name = names(core, user, tool, args, {}).get((what, ident))
    return _quote(name) if name else unknown(what)


def _recipe(recipe, told=str):
    """``told``: the name of the model with this number."""
    if not isinstance(recipe, dict):
        return "전처리 없음"
    method = METHODS.get(recipe.get("method"), str(recipe.get("method") or ""))
    parts = [_quote(recipe["name"]) + " · " + method if recipe.get("name") else method]
    for key, title in RECIPE_FIELDS:
        value = recipe.get(key)
        if value is None:
            continue
        if key == "modelId":
            value = told(value)
        elif key == "referenceGrid":
            value = ", ".join(f"{v:g}" for v in value)
        parts.append(f"{title} {value}")
    return " · ".join(parts)


class _LabelBody(BaseModel):
    name: str
