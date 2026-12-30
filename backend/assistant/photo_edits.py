"""Keep label edits tied to the photos actually observed in this assistant run."""

import json
import re
from pathlib import Path

from fastapi import HTTPException, Request

from . import own_page


DELETION_UNAVAILABLE = "삭제할 사진 목록을 확인할 수 없습니다. 사진과 이름표에서 대상을 다시 선택하십시오."


REINDEX_CHANGED = "확인한 뒤 사진 폴더나 프로젝트가 바뀌어 색인을 변경하지 않았습니다. 사진과 백업을 대조한 뒤 다시 요청하십시오."
PHOTO_CHECK_FAILED = "사진 폴더나 보관한 원본을 확인할 수 없습니다. 관리 → 저장 공간에서 사진 폴더를 확인하고 백업과 대조하십시오."
REINDEX_BUSY = "사진을 사용하는 작업이 진행 중이어서 재색인하지 않았습니다. 작업이 끝난 뒤 다시 요청하십시오."


def photo_check_failed(response):
    if response.status_code == 412:
        raise HTTPException(412, REINDEX_CHANGED)
    if response.status_code in (409, 422):
        if response.json().get("code") in {"import_running", "training_running", "prelabel_running"}:
            raise HTTPException(409, REINDEX_BUSY)
        raise HTTPException(response.status_code, PHOTO_CHECK_FAILED)
    raise HTTPException(response.status_code, "사진 폴더를 확인할 수 없습니다.")


async def reindex_preview(run, base, project):
    """Disclose counts for approval. The catalogue and folder revision stays on the server."""
    from pydantic import ValidationError
    from backend.api.v2.response_models import PhotoReindexPreview

    response = await run["client"].post(base + "/photos/reindex-preview", headers={"If-Match": run["revision"]})
    if not response.is_success:
        photo_check_failed(response)
    try:
        plan = PhotoReindexPreview.model_validate(response.json(), strict=True)
    except ValidationError:
        raise HTTPException(422, PHOTO_CHECK_FAILED) from None
    counts = plan.model_dump(exclude={"revision", "projectName"})
    if (min(counts.values()) < 0 or not re.fullmatch(r"[0-9a-f]{64}", plan.revision)
            or plan.registered != plan.unchanged + plan.changed + plan.missing
            or plan.indexed != plan.unchanged + plan.changed + plan.added):
        raise HTTPException(422, PHOTO_CHECK_FAILED)
    if plan.projectName != run["project_name"] or plan.registered != project.get("photoCount"):
        raise HTTPException(412, REINDEX_CHANGED)
    run["reviewed_reindex"] = plan.revision
    return {"reindex": counts}


def deletion_body(name, target, body):
    from pydantic import ValidationError

    from backend.api.v2 import store
    from backend.api.v2.routes import DeletePhotosBody

    if name == "delete_photo":
        if body:
            raise HTTPException(422, DELETION_UNAVAILABLE)
        ids = [target["photo_id"]]
    else:
        try:
            ids = DeletePhotosBody.model_validate(body, strict=True).ids
        except ValidationError:
            raise HTTPException(422, DELETION_UNAVAILABLE) from None
    if any(not isinstance(pid, str) or not store.PHOTO_ID.fullmatch(pid) for pid in ids) or len(set(ids)) != len(ids):
        raise HTTPException(422, DELETION_UNAVAILABLE)
    return {} if name == "delete_photo" else {"ids": ids}


def deletion_preview(core, user, name, target):
    """Read only the requested rows, including photos beyond the first page. Never send names to a provider."""
    from backend.api.v2 import access, photo_pages, store
    from backend.api.v2.errors import ApiV2Error

    scoped = Request({"type": "http", "app": core, "state": {"team_actor": user}})
    project = core.state.context_registry.local_project(target["project_id"], scoped)
    if not store.is_v2_project(Path(project["project_dir"])):
        raise HTTPException(404, DELETION_UNAVAILABLE)
    single = name == "delete_photo"
    ids = [target["photo_id"]] if single else target["ids"]
    names = {}
    try:
        with store.project_lock(project), photo_pages.connection(project) as db:
            state, _ = photo_pages.metadata(db)
            access.require_action(access.role(state, user), "label" if single else "manage")
            for pid, raw in db.execute(
                "SELECT id,body FROM photos WHERE id IN (SELECT value FROM json_each(?))", (json.dumps(ids),)
            ):
                photo = json.loads(raw)
                if not access.can_delete_photo(state, user, photo):
                    raise HTTPException(403, "본인이 등록한 사진만 삭제할 수 있습니다.")
                access.check_photo_claim(scoped, state, pid)
                if isinstance(photo.get("file"), str) and photo["file"].strip():
                    names[pid] = photo["file"]
    except ApiV2Error as exc:
        raise HTTPException(exc.status, exc.message) from None
    if len(names) != len(ids):
        raise HTTPException(422, DELETION_UNAVAILABLE)
    return {"photoNames": names}


REVISION_ERRORS = {
    "revision_required": "화면을 새로 고쳐 사진을 다시 연 뒤 저장하십시오.",
    "revision_conflict": "다른 곳에서 먼저 바뀌었습니다. 최신 내용을 다시 불러온 뒤 확인하고 다시 시도하십시오.",
}


class RevisionError(HTTPException):
    def __init__(self, code):
        super().__init__(409, REVISION_ERRORS[code])
        self.code = code


def checked_labels(history, name, photo_id, body):
    invalid = "사진과 변경할 이름표를 다시 확인하십시오."
    if not isinstance(body, dict):
        raise HTTPException(422, invalid)
    if name == "patch_photo" and "groupKey" in body and set(body) <= {"groupKey", "expectedGroupKey", "revision"}:
        if "revision" not in body:
            return body
    # Only an explicit null clears a label. Adding a revision to an empty patch must never clear it.
    elif "label" not in body:
        raise HTTPException(422, invalid)

    # A run stays within one project. Use the compact results actually shown to the provider,
    # never a fresh read that could silently replace the version the request was based on.
    seen = {}
    for item in history:
        if item.get("tool") not in {"list_photos", "photo_search", "patch_photo", "bulk_move"}:
            continue
        result = item["result"]
        for photo in [result.get("photo"), *result.get("items", [])]:
            if isinstance(photo, dict) and isinstance(photo.get("id"), str) and type(photo.get("revision")) is int:
                seen[photo["id"]] = photo["revision"]

    def checked(pid, given):
        if not isinstance(pid, str) or pid not in seen:
            raise RevisionError("revision_required")
        if given is not None and (type(given) is not int or given != seen[pid]):
            raise RevisionError("revision_conflict")
        return seen[pid]

    if name == "patch_photo":
        return {**body, "revision": checked(photo_id, body.get("revision"))}

    supplied = body.get("revisions")
    if supplied is None:
        supplied = {}
    ids = body.get("ids")
    if not isinstance(supplied, dict) or not isinstance(ids, list) or not all(isinstance(pid, str) for pid in ids):
        raise HTTPException(422, invalid)
    return {**body, "revisions": {pid: checked(pid, supplied.get(pid)) for pid in ids}}


def bind_destination(body, settings, labels=()):
    """Freeze the good role from the human preview, never from provider arguments. ``labels``: those of the same preview."""
    from backend.api.v2 import label_names

    body = dict(body)
    body.pop("expectedNormal", None)
    if isinstance(label := body.get("label"), str) and label:
        body["expectedNormal"] = label_names.is_good(
            dict(labels=list(labels), photos={}, normal_label=settings.get("normalLabel")), label.strip())
    return body


def changed_photos(name, args, chosen=None):
    """The photos on the board that a change of photos or labels names. ``chosen``: what a selection picked."""
    if name in ("patch_photo", "put_annotation", "delete_photo", "review_prelabel"):
        return [args["photo_id"]]
    if name in ("bulk_move", "delete_photos", "exclude_photos"):
        return list(chosen or args["body"].get("ids") or ())
    return []   # a restored photo is not on the board yet; the others name no photo


def refuse_end_of_hold(core, user, name, args, chosen=None):
    """No card for a change that ends a hold of the operating model (``pass_holds``)."""
    from backend.api.v2 import pass_holds, store

    scoped = Request({"type": "http", "app": core, "state": {"team_actor": user}})
    project = core.state.context_registry.local_project(args["project_id"], scoped)
    if not store.is_v2_project(Path(project["project_dir"])):
        return
    if (ends := pass_holds.ends_hold(project, name, args, chosen)) is not False:
        raise own_page.model_hold(changed_photos(name, args, chosen), ends)


def import_counts(raw):
    # Filenames and free-form diagnostics must stay local even for partial imports.
    receipt = raw.get("import")
    if not isinstance(receipt, dict):
        return {}
    added, skipped = receipt.get("added"), receipt.get("skipped")
    if type(added) is not int or added < 0 or not isinstance(skipped, list):
        return {}
    return {
        "added": added,
        "skippedCount": len(skipped),
        "unsupportedFormatCount": sum(
            isinstance(row, dict) and row.get("reason") == "unsupported_format" for row in skipped
        ),
    }


# Writes that can change the class of a photo or of a detection box. Each one waits for a human approval card that
# shows how many photos change and from which class to which (owner decision, security cross-check XS-4).
CLASS_CHANGES = ("patch_photo", "bulk_move", "put_annotation")
LABEL_REQUEST_DECISION = "이름표 확인 요청은 다른 사람이 사진을 직접 보고 화면에서 확정합니다. 도우미는 맡기와 맡기 해제만 할 수 있습니다."


def decides_label_request(body):
    """A person confirms a requested label while looking at the photo, never through a card without it."""
    return (isinstance(body, dict) and str(body.get("item", "")).startswith("correction/")
            and body.get("action") not in ("claim", "release", "takeover"))


CLASS_CHANGE_UNAVAILABLE = "바꿀 사진과 이름표를 확인할 수 없습니다. 사진 목록을 다시 읽은 뒤 요청하십시오."
CLASS_CHANGE_CHANGED = "확인한 뒤 사진의 이름표나 박스가 바뀌어 저장하지 않았습니다. 최신 내용을 다시 읽은 뒤 요청하십시오."


def class_change_body(name, body):
    """What the card states besides the counts. Photo ids and boxes stay in the approved call itself."""
    if not isinstance(body, dict):
        raise HTTPException(422, CLASS_CHANGE_UNAVAILABLE)
    if name == "put_annotation":
        return {"reviewed": body.get("reviewed")} if isinstance(body.get("reviewed"), bool) else {}
    return {key: body[key] for key in ("label", "groupKey") if key in body}


def _class_request(name, args):
    from pydantic import ValidationError

    from backend.api.v2 import detection, store
    from backend.api.v2.routes import MovePhotosBody, PhotoPatchBody

    body = args.get("body")
    try:
        if name == "bulk_move":
            parsed = MovePhotosBody.model_validate(body)
            ids, label, relabel = list(dict.fromkeys(parsed.ids)), parsed.label, True
        elif name == "patch_photo":
            parsed = PhotoPatchBody.model_validate(body)
            ids, label, relabel = [args["photo_id"]], parsed.label, "label" in parsed.model_fields_set
        else:
            parsed = detection.Annotation.model_validate(body)
            ids, label, relabel = [args["photo_id"]], None, False
    except (ValidationError, KeyError, TypeError):
        raise HTTPException(422, CLASS_CHANGE_UNAVAILABLE) from None
    if any(not isinstance(pid, str) or not store.PHOTO_ID.fullmatch(pid) for pid in ids):
        raise HTTPException(422, CLASS_CHANGE_UNAVAILABLE)
    return parsed, ids, label, relabel


def class_change_preview(core, user, name, args):
    """Current classes of exactly the photos in the request, read under the project lock with the caller's access."""
    from collections import Counter

    from backend.api.v2 import access, label_requests, photo_pages, store
    from backend.api.v2.errors import ApiV2Error

    parsed, ids, label, relabel = _class_request(name, args)
    scoped = Request({"type": "http", "app": core, "state": {"team_actor": user}})
    project = core.state.context_registry.local_project(args["project_id"], scoped)
    if not store.is_v2_project(Path(project["project_dir"])):
        raise HTTPException(404, CLASS_CHANGE_UNAVAILABLE)
    try:
        with store.project_lock(project), photo_pages.connection(project) as db:
            state, _ = photo_pages.metadata(db)
            access.require_action(access.role(state, user), "label")
            photos = {pid: json.loads(raw) for pid, raw in db.execute(
                "SELECT id,body FROM photos WHERE id IN (SELECT value FROM json_each(?))", (json.dumps(ids),))}
            # The routes refuse to turn a defect that a model missed into a good photo. Refuse it before the card
            # too, so nobody is asked to approve what only a second person may confirm.
            clears = name == "put_annotation" and parsed.reviewed and not parsed.boxes
            if clears or relabel and label:
                state["photos"] = photos
                state["jobs"] = photo_pages.records(db, "jobs")
            for pid in photos:
                access.check_photo_claim(scoped, state, pid)
            if relabel or name == "put_annotation":
                label_requests.refuse_open(dict(state, photos=photos), ids, label_requests.identity(scoped))
            if relabel and label is not None and project["task"] != "anomaly":
                # The spelling the route will store (an existing label matched without regard to case).
                label = store.clean_label(label)
                names = set(state.get("labels", [])) | {
                    row[0] for row in db.execute("SELECT DISTINCT label FROM photos WHERE label IS NOT NULL")}
                if label not in names:
                    # The same matching the route uses (store.find_label) on the catalogue's labels.
                    key = store.label_key(label)
                    label = store.distinct_labels([n for n in names if store.label_key(n) == key]).get(key) or label
            if len(photos) == len(ids):
                if relabel:
                    label_requests.refuse_label(project, state, ids, label)
                elif clears:
                    label_requests.refuse_missed_to_good(
                        project, state, photos, {ids[0]: dict(photos[ids[0]], boxes=[], reviewed=True)})
    except ApiV2Error as exc:
        if exc.code == "label_confirmation_required":
            # No card, whatever reason the call brings (AD-15).
            raise own_page.missed_defects(exc.message, ids, (exc.details or {}).get("photoIds", ids)) from None
        raise HTTPException(exc.status, exc.message) from None
    if name == "put_annotation" and (project["task"] != "detection" or len(photos) != 1):
        from .prelabel_preview import UNFIT
        raise HTTPException(422, UNFIT)
    if len(photos) != len(ids):
        raise HTTPException(422, CLASS_CHANGE_UNAVAILABLE)
    # The card must describe the photos as the assistant read them; a newer save by someone else wins.
    if name == "bulk_move":
        expected = dict(parsed.revisions or {})
    elif name == "put_annotation" or relabel:
        expected = {ids[0]: parsed.revision}
    else:
        expected = {}
    if any(photos[pid].get("revision", 0) != expected.get(pid) for pid in expected if pid in photos) or (
            name == "bulk_move" and set(ids) - expected.keys()):
        raise RevisionError("revision_conflict")
    changes, unchanged, moved = Counter(), 0, []
    if name == "put_annotation":
        from copy import deepcopy
        from backend.api.v2 import detection
        from .prelabel_preview import UNFIT, drawing

        # The editor can omit a rotation while keeping its envelope. Apply that rule here too.
        photo = photos[ids[0]]
        stored = {box["id"]: box for box in photo["boxes"]}
        if not state.get("directionEnabled") and any(b.rotated and b.rotated.direction is not None for b in parsed.boxes):
            raise HTTPException(422, UNFIT)
        after = deepcopy(photo)
        try:
            detection.update(after, parsed, state.get("labels", []))
        except ApiV2Error as exc:
            raise HTTPException(exc.status, UNFIT if exc.code == "invalid_box" else exc.message) from None
        saved = {box["id"]: box for box in after["boxes"]}
        picture = drawing(after, after["boxes"], len(stored.keys() - saved.keys()))
        for box in stored.keys() | saved.keys():
            old, new = (stored.get(box) or {}).get("cls"), (saved.get(box) or {}).get("cls")
            if old != new:
                changes[(old, new)] += 1
            elif _box_record(stored.get(box)) != _box_record(saved.get(box)):
                # Same class, any other stored value (place, size, angle, head, or a later attribute): the card
                # lists the whole record before → after (security review RV-9, S2-2).
                moved.append({"cls": new, "before": _box_record(stored.get(box)),
                              "after": _box_record(saved.get(box))})
            else:
                unchanged += 1
    elif relabel:
        for pid in ids:
            old = photos[pid].get("label")
            if old == label:
                unchanged += 1
            else:
                changes[(old, label)] += 1
    summary = dict(
        task=project["task"], unit="box" if name == "put_annotation" else "photo", photoCount=len(ids),
        changes=[{"from": old, "to": new, "count": count}
                 for (old, new), count in sorted(changes.items(), key=lambda item: (item[0][0] or "", item[0][1] or ""))],
        unchanged=unchanged,
    )
    if relabel and label and parsed.reason:
        summary["reason"] = parsed.reason.strip()
    if name == "put_annotation":
        summary["boxCount"] = len(parsed.boxes)
        summary["moved"] = sorted(moved, key=lambda row: (row["cls"] or "", json.dumps(row, sort_keys=True)))
        return {"classChange": summary, "drawing": picture}
    if name == "bulk_move":
        # Which photos, as the card of a deletion says. A photo without a readable name is no photo to approve.
        names = {pid: photos[pid].get("file") for pid in ids}
        if any(not isinstance(file, str) or not file.strip() for file in names.values()):
            raise HTTPException(422, CLASS_CHANGE_UNAVAILABLE)
        return {"classChange": summary, "ids": ids, "photoNames": names}
    return {"classChange": summary}


def _box_record(box):
    """Every stored value of one box, so a new attribute cannot change without appearing on the card.

    Numbers are rounded to 0.1 pixel. The box id is the match key and is not itself a change.
    """
    if not isinstance(box, dict):
        return {}
    # The id matches the two sides. A class change is counted on its own line, so it is not repeated here.
    return {key: _box_value(value) for key, value in sorted(box.items()) if key not in {"id", "cls"}}


def _box_value(value):
    if isinstance(value, bool) or value is None:
        return value
    if isinstance(value, (int, float)):
        return round(float(value), 1)
    if isinstance(value, str):
        return value
    if isinstance(value, dict):
        return {key: _box_value(item) for key, item in sorted(value.items())}
    if isinstance(value, (list, tuple)):
        return [_box_value(item) for item in value]
    return value
