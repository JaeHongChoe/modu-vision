"""Does a change of photos or labels end a hold of the operating model?

Two holds rest on the photos of today: a defect label is in use that the model never learned
(``classification_gate.unlearned_defect``), or the photos the model was evaluated on are not what they were
(``model_manifests.input_change``). A change that takes the last such photo away, or gives the evaluated photos their
recorded labels again, lets every pass the model gave before count at once. A person does that on the page of the photos;
the assistant makes no card for it and stores no approved one (R148).

It is asked twice. ``ends_hold`` answers before a card, on a copy of the state with the change made. What cannot be made on
a copy (``UNKNOWN``) has no card while such a hold stands. ``before`` and ``refuse`` stand around every write of the photos
(``photo_pages.write_metadata``) and compare what is really stored. That is asked of an approved act only
(``pass_releases.refusing``): the page is not changed. Without such a hold nothing is read but the settings."""
from __future__ import annotations

import json

from . import store
from .errors import ApiV2Error

CODE = "model_hold_ends"
KNOWN = frozenset({"patch_photo", "bulk_move", "put_annotation", "delete_photo", "delete_photos", "exclude_photos",
                   "restore_photos", "rename_label", "delete_label", "review_prelabel"})
UNKNOWN = frozenset({"import_labels_folder", "import_staged_labels", "reindex_photos"})
TOOLS = KNOWN | UNKNOWN


def _criterion(project, state, model_id):
    """Without the drift watch: it holds the same passes for a reason of its own, which ends without this act, and would
    hide here that the act ends one of the two."""
    from . import designation, drift_watch

    state = {**state, drift_watch.HOLD: None, drift_watch.SETTINGS: dict(holdAt="off")}
    return designation.model_criterion(project, state, model_id, designation.stored_pass_facts(project, state, model_id))


def _model(project, state):
    """The operating model of ``state``, which carries its job, while one of the two holds stands. Else None."""
    from . import designation, model_manifests
    from .model_kind import active_model

    model_id = active_model(project, state)
    if model_id is None:
        return None
    if ("evaluationInputs" not in state or model_manifests.input_change(state, state["jobs"][model_id]) is None) and (
            designation.unlearned(project, state, model_id) != "label_added_after_training"):
        return None
    return model_id if _criterion(project, state, model_id)["rule"] == "held" else None


def _settings(state, counts):
    """``state`` as every verdict reads it: the settings, the labels in use and the jobs, no photos."""
    settings = {key: value for key, value in state.items() if key not in ("photos", "jobs")}
    return dict(store.without_photos(settings, counts), jobs=state["jobs"])


def before(project, db, state):
    """Before an approved act writes its photos: the operating model that one of the two holds keeps back, or None."""
    from . import pass_releases, photo_pages

    if not pass_releases.asked() or db.execute("select 1 from meta").fetchone() is None:
        return None
    settings, counts = photo_pages.metadata(db)
    return _model(project, _settings(dict(settings, jobs=state["jobs"]), counts))


def refuse(project, model_id, state, counts):
    """In the same transaction, with what the act is about to store."""
    if model_id is not None and _criterion(project, _settings(state, counts), model_id)["rule"] != "held":
        raise ApiV2Error(409, CODE, "이 작업을 하면 운영 모델의 합격 보류가 끝나 지금 재검인 기록이 합격이 될 수 있습니다. "
                         "‘사진과 이름표’ 화면에서 직접 처리하십시오.")


def ends_hold(project, name, args, ids=None):
    """For a card. ``ids``: the photos that a selection chose. True: the act ends such a hold. None: such a hold stands, and
    nobody can say whether the act ends it. A request that its own route refuses ends nothing."""
    from pydantic import ValidationError

    from . import photo_pages

    with store.project_lock(project), photo_pages.connection(project) as db:
        state, counts = photo_pages.metadata(db)
        jobs = photo_pages.records(db, "jobs", f"WHERE id={_quoted(state.get('activeModelId'))}")
        model_id = _model(project, _settings(dict(state, jobs=jobs), counts))
        if model_id is None:
            return False
        if name in UNKNOWN:
            return None
        try:
            after = made(project, db, dict(state, jobs=jobs), name, args, ids)
        except (ApiV2Error, ValidationError, KeyError, TypeError):
            return False
        return _criterion(project, after, model_id)["rule"] != "held"


def made(project, db, state, name, args, ids=None):
    """``_settings`` with the act of ``name`` made, as the catalogue would have them after its route."""
    from . import model_manifests, photo_pages, routes

    after = dict(state, photos=photo_pages.records(db, "photos"))
    _make(project, after, db, name, args, ids)
    model_manifests.compare_inputs(project, after, db)
    return _settings(after, routes._counts(after, project))


def _quoted(text):
    return "'" + str(text or "").replace("'", "''") + "'"


def _make(project, state, db, name, args, ids):
    """The change of the route on ``state`` alone: what the two holds read of it."""
    from . import detection, photo_work, prelabel
    from .routes import MovePhotosBody, PhotoPatchBody

    photos, body, task = state["photos"], args.get("body"), project["task"]
    if name in ("patch_photo", "bulk_move"):
        if name == "bulk_move":
            asked = MovePhotosBody.model_validate(body)
            chosen = asked.ids
        else:
            asked, chosen = PhotoPatchBody.model_validate(body), [args["photo_id"]]
            if "label" not in asked.model_fields_set:
                return
        label = asked.label
        if label and task != "anomaly":
            label = store.canonical_label(state, store.clean_label(label))
        for pid in chosen:
            photo = photos[pid]
            _keep_label(state, photo)
            photo["label"] = label or None
            if "labelSource" in photo:
                photo.pop("pendingLabel", None)
                photo["reviewed"] = bool(label)
    elif name == "put_annotation":
        detection.update(photos[args["photo_id"]], detection.Annotation.model_validate(body), state.get("labels", []))
    elif name in ("delete_photo", "delete_photos", "exclude_photos"):
        for pid in ids or ([args["photo_id"]] if name == "delete_photo" else body["ids"]):
            _keep_label(state, photos.pop(pid))
    elif name == "restore_photos":
        for pid, raw in db.execute("select id,body from excluded_photos where id in (select value from json_each(?))",
                                   (json.dumps(ids or body["ids"]),)).fetchall():
            photo = json.loads(raw)
            photo_work._restore_record(project, state, photo)
            photos[pid] = photo
    elif name == "rename_label":
        _rename(state, task, store.find_label(state, args["label"]), store.clean_label(body["name"]))
    elif name == "delete_label":
        gone = store.find_label(state, args["label"])
        state["labels"] = [label for label in state.get("labels", []) if label != gone]
        if store.normal_label(state) == gone:
            state.update(normal_label=None, explicit_roles=True)
        state["labelRenames"] = [*(state.get("labelRenames") or []), [gone, None]]
    elif name == "review_prelabel":
        photo, review = photos[args["photo_id"]], prelabel.PrelabelReview.model_validate(body)
        batch = {batch["jobId"]: batch for batch in prelabel.batches_for(db, args["photo_id"])}[args["job_id"]]
        prelabel.apply_review(photo, batch, review, state.get("labels", []), "", "")


def _keep_label(state, photo):
    """A label whose last photo leaves stays in the list."""
    if photo.get("label") and photo["label"] not in state.setdefault("labels", []):
        state["labels"].append(photo["label"])


def _rename(state, task, old, new):
    if old is None or new == old:
        return
    normal = store.normal_label(state) == old
    aliases = store.renamed_aliases(state, old, new)
    for photo in state["photos"].values():
        if photo.get("label") == old:
            photo["label"] = new
        for box in photo.get("boxes") or ():
            if box.get("cls") == old:
                box["cls"] = new
        if old in (photo.get("maskClasses") or ()):
            photo["maskClasses"] = [new if name == old else name for name in photo["maskClasses"]]
        if old in (photo.get("defectPixels") or ()):
            photo["defectPixels"][new] = photo["defectPixels"].pop(old)
    state["labels"] = [new if name == old else name for name in state.get("labels", [])]
    state["labelRenames"] = [*(state.get("labelRenames") or []), [old, new]]
    if normal and task == "classification":
        state.update(normal_label=new, normal_aliases=aliases)
