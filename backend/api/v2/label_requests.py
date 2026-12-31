"""Ask a different person to check a label, starting from a photo a model judged wrongly.

A defective photo that a model passed is the evidence against that model. Turning its label into "good" removes
the miss from every later evaluation, so one person may not do it: the change is a request with a reason, and it
takes effect only when somebody else confirms it (``review_claims.may_confirm``, the rule of the two-person check).
Until then the photo keeps its original label. With a single user the request stays open.

Open requests live in the project's catalogue record (``labelRequests``). The complete original label and every
decided request live in the table ``label_requests``, written in the same catalogue commit (``settle``).

A request that cannot be interpreted is held and named (in the log, and in the list as ``unreadable``): it changes no
label, nobody can confirm it, and every other request, photo, evaluation and save goes on without it.
"""
import json
import time
import uuid
from collections import Counter
from datetime import datetime, timezone
from typing import Literal

from fastapi import APIRouter, Request
from pydantic import BaseModel, ConfigDict, Field

from backend.assistant.catalogue import policy
from backend.assistant.route_policy import EXCLUSIONS
from . import access, detection, label_names, label_quality, later_results, legacy_inputs, missed_evidence, model_manifests, photo_pages, review_claims, routes, shared_cards, store, stored_results
from .errors import ApiV2Error, not_found
from .paging import Limit, Offset

router = APIRouter(prefix="/projects/{project_id}/label-requests")
access.ROUTES.update({
    "ask_label_confirmation": "review", "list_label_requests": "read", "label_request_detail": "read",
    "withdraw_label_request": "review", "photo_label_check": "read",
})
EXCLUSIONS.update({
    "label_request_detail": "요청할 때의 원래 박스와 마스크는 화면에서 사진과 함께 직접 확인합니다.",
    "photo_label_check": "한 장의 현재 이름표와 고를 수 있는 제안은 확인 요청 창이 직접 읽습니다.",
    "withdraw_label_request": "확인 요청의 취소는 요청한 사람이나 담당자가 화면에서 사유를 적어 직접 합니다.",
})

SUPPORTED = ("classification", "anomaly", "detection", "segmentation")
MIN_REASON = 2
OPEN = "이 사진의 이름표 확인 요청이 열려 있습니다. 요청을 먼저 결정하십시오."
MARKS = ("label", "boxes", "maskClasses", "maskPng", "defectPixels", "labelmeShapes", "reviewed", "reviewedBy",
         "reviewedAt")
ORIGINAL = (*MARKS, "split", "sha256")
SCHEMA = (
    """CREATE TABLE IF NOT EXISTS label_requests(
        id TEXT PRIMARY KEY, photo TEXT NOT NULL, at TEXT NOT NULL, state TEXT NOT NULL, body TEXT NOT NULL)""",
    "CREATE INDEX IF NOT EXISTS label_requests_photo ON label_requests(photo)",
)

RequestState = Literal["open", "confirmed", "kept", "withdrawn", "outdated"]


class LabelProposal(BaseModel):
    """What the person asking thinks is right: another label, no defect at all, or marks to be corrected."""
    model_config = ConfigDict(extra="forbid")
    kind: Literal["label", "no_defect", "revise"]
    label: str | None = Field(default=None, max_length=store.MAX_LABEL + 20)


class RequestedPhoto(BaseModel):
    model_config = ConfigDict(extra="forbid")
    photoId: str = Field(max_length=128)
    revision: int = Field(ge=0)


class LabelRequestInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    photos: list[RequestedPhoto] = Field(min_length=1, max_length=200)
    proposal: LabelProposal
    reason: str = Field(max_length=500)


class WithdrawInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    note: str = Field(default="", max_length=500)


class OriginalLabel(BaseModel):
    """The label the photo had when the request was made. ``classes`` counts boxes, or pixels of a mask."""
    label: str | None = None
    reviewed: bool = False
    classes: dict[str, int] = Field(default_factory=dict)
    reviewedBy: str | None = None
    # How many separate defects were marked when the request was made; not known for requests made before it was kept.
    marks: int | None = None


class LabelRequestView(BaseModel):
    id: str
    photoId: str
    photoName: str
    # False once the photo was deleted or excluded: the request can only be read.
    photoAvailable: bool
    revision: int
    original: OriginalLabel
    proposal: LabelProposal
    reason: str
    # A recorded evaluation shows a model passing this photo while its label said defective.
    missed: bool
    evaluatedLabel: str | None = None
    requestedBy: str
    requestedAt: str
    state: RequestState
    decidedBy: str | None = None
    decidedAt: str | None = None
    note: str | None = None
    # A defect became good on a photo that was never at full size while it was looked at: the scale of the confirming
    # press in percent, 100 if the photo at its own resolution had not arrived. None: at full size, or not known.
    reducedScale: int | None = None
    mine: bool
    canWithdraw: bool


class LabelRequestTotals(BaseModel):
    open: int
    confirmed: int
    kept: int
    withdrawn: int
    outdated: int


class UnreadableRequest(BaseModel):
    """A stored request that cannot be interpreted. It is held: no label changed because of it."""
    id: str
    photoId: str | None = None
    photoName: str | None = None


class LabelRequestPage(BaseModel):
    items: list[LabelRequestView]
    # Entries of this page that cannot be interpreted. ``total`` counts them too, so a page has read items + unreadable.
    unreadable: list[UnreadableRequest]
    total: int
    totals: LabelRequestTotals


class LabelRequestDetail(LabelRequestView):
    # Exactly the stored label fields at the time of the request, including boxes and the mask.
    originalRecord: dict


class PhotoLabelCheck(BaseModel):
    """What the request dialog needs for one photo: its label now, what may be proposed, and the latest request."""
    photoId: str
    photoName: str
    revision: int
    current: OriginalLabel
    missed: bool
    evaluatedLabel: str | None = None
    # The label of the photo is not confirmed yet and no model missed it: label it first, nothing to ask.
    unconfirmed: bool
    proposals: list[LabelProposal]
    request: LabelRequestView | None = None


class LabelRequestsCreated(BaseModel):
    items: list[LabelRequestView]


# ---------------------------------------------------------------- what counts as a missed defect

def is_good(project, state, photo):
    """The photo's confirmed label says there is no defect. An evaluation row of a recorded miss never does."""
    if photo.get(missed_evidence.FLAG):
        return False
    task = project["task"]
    if task == "classification":
        from . import verdict
        label = photo.get("label")
        return bool(label) and label in verdict.project_normal_classes([label], state)
    if task == "anomaly":
        return photo.get("label") == "good"
    marks = photo.get("boxes") if task == "detection" else photo.get("defectPixels")
    return bool(photo.get("reviewed")) and not marks


def missed_in_evaluations(project, state, ids, db=None):
    """Photos among ``ids`` whose picture has an open record of a defect a model would have passed.

    Matched by picture content, so another label, another photo number or a new class role does not hide the miss.
    A miss that a person found by correcting the label since the evaluation counts like a recorded one (``found_misses``).
    """
    evidence = missed_evidence.load(project, state, db)
    found = {pid: evidence.of(pid, state["photos"].get(pid)) for pid in ids}
    missed = {pid: dict(modelId=record.last["model"], truth=record.evaluated_label) for pid, record in found.items() if record}
    since = found_misses(project, state, {pid: state["photos"][pid] for pid in ids
                                          if pid not in missed and pid in state["photos"]})
    return missed | {pid: dict(modelId=model_id, truth=state["photos"][pid].get("label")) for pid, model_id in since.items()}


def _goodness(project, state):
    """``is_good`` for many photos of one save. For a class it reads every label of the project, so each is asked once."""
    if project["task"] != "classification":
        return lambda photo: is_good(project, state, photo)
    known = {}

    def good(photo):
        key = photo.get("label"), bool(photo.get(missed_evidence.FLAG))
        if key not in known:
            known[key] = is_good(project, state, photo)
        return known[key]
    return good


def found_misses(project, state, photos):
    """The defects among ``photos`` that no record holds as a miss, although a model called them good: the label was
    corrected after the evaluation or the comparison (``later_results.found_misses``). ``{photo id: model id}``."""
    is_good_now = _goodness(project, state)
    defects = {pid: photo for pid, photo in photos.items() if missed_evidence.confirmed(project, photo)
               and not photo.get(missed_evidence.FLAG) and not is_good_now(photo)}
    return later_results.found_misses(project, state, defects) if defects else {}


def keep_found_misses(project, state, ids, into=None):
    """Call before one person takes the label off these photos, or the photos out of the project: a miss that only their
    label shows goes into the record of misses, so the way back to good still needs two people.
    ``into``: the state that is saved, where ``state`` shows the photo as it was before the save."""
    photos = {pid: state["photos"][pid] for pid in ids}
    if not any(job.get("evaluations") or job.get("comparisonScores") for job in state["jobs"].values()):
        return
    # What the record has already is asked first: it is quick, and few defects are left for the results of every model.
    evidence = missed_evidence.load(project, state)
    if found := found_misses(project, state, {pid: photo for pid, photo in photos.items() if not evidence.of(pid, photo)}):
        missed_evidence.keep_found(project, state if into is None else into, photos, found)


def _with_excluded(project, state, db=None):
    """Every photo of the project with the excluded ones, which come back with their label under its name of today."""
    if db is None:
        with photo_pages.connection(project) as opened:
            return _with_excluded(project, state, opened)
    labels, photos = store.all_labels(state), {}
    if db.execute("SELECT 1 FROM sqlite_master WHERE name='excluded_photos'").fetchone():
        photos = {pid: missed_evidence.renamed(state, json.loads(body), labels)
                  for pid, body in db.execute("SELECT id,body FROM excluded_photos")}
    photos.update(state["photos"])
    return photos


def keep_all_found_misses(project, state, db=None):
    """Call before the good label changes or ends, with the roles still in force: a miss that only today's labels show is one
    under these roles only. Without its row in the record one person moves the photo to the former good label while that is
    a defect class, and the way back makes it good (R546). The good label may be on no photo and in no list any more."""
    if project["task"] != "classification" or not any(
            job.get("evaluations") or job.get("comparisonScores") for job in state["jobs"].values()):
        return
    good = store.normal_label(state)
    if good and good not in store.all_labels(state):
        kept = store.copied(state, labels=[*(state.get("labels") or []), good])
        keep_all_found_misses(project, kept, db)
        if rows := kept.get("missedAgreements"):
            state["missedAgreements"] = rows
        return
    photos, evidence = _with_excluded(project, state, db), missed_evidence.load(project, state, db)
    missed_evidence.keep_found(project, state, photos, found_misses(
        project, state, {pid: photo for pid, photo in photos.items() if not evidence.of(pid, photo)}))


SLIP_SECONDS = 600


def _slips(project, state, before, after, user):
    """The photos whose defect label ``user`` gave by a slip of the hand and takes back now: it is their own last word on the
    photo, at most ten minutes old, and the label they give is the one the photo had before. Marks do not say what was there
    before them: there the person and the time are enough. Asked only for a miss that no record holds."""
    now = time.time()
    own = {pid for pid in after if user and before[pid].get("reviewedBy") == user
           and type(before[pid].get("reviewedAt")) in (int, float) and 0 <= now - before[pid]["reviewedAt"] <= SLIP_SECONDS}
    if not own or project["task"] not in ("classification", "anomaly"):
        return own
    from .label_undo import replaced
    earlier = replaced(project, state, {pid: before[pid].get("revision", 0) for pid in own}, user)
    return {pid for pid in own if pid in earlier and earlier[pid] == after[pid].get("label")}


def confirmation_required(ids, moved=False):
    message = ("모델이 찾지 못한 불량의 위치가 표시에서 빠집니다. 위치를 바꾸려면 사유를 적어 다른 사람에게 확인을 요청하십시오."
               if moved else
               "모델이 찾지 못한 불량 사진입니다. 양품으로 바꾸려면 사유를 적어 다른 사람에게 확인을 요청하십시오.")
    return ApiV2Error(409, "label_confirmation_required", message, details={"photoIds": sorted(ids)})


def refuse_unread(project):
    """After an update the evaluations are read again. Until that ends every photo counts as one a model may have missed."""
    if missed_evidence.reading(project):
        raise ApiV2Error(409, "missed_defects_unread",
                         "저장된 모델 평가에서 놓친 불량을 다시 확인하고 있습니다. 확인이 끝날 때까지 사진을 양품으로 "
                         "바꿀 수 없습니다. 잠시 뒤 다시 시도하십시오.")


def refuse_missed_to_good(project, state, before, after, db=None, *, user=None):
    """Refuse a direct save after which the label no longer shows a recorded miss: a good photo, or marks that leave
    the recorded place. ``before`` and ``after`` map photo ids to records.

    A finished label that already said something else stays editable; evaluations use the record in any case. While
    marks are being corrected for an open request they may move, because they count only after it is confirmed.
    ``user``: who saves. They take back their own slip of the hand alone (``_slips``).
    """
    if missed_evidence.reading(project):
        good = {label for label in {photo.get("label") for photo in (*before.values(), *after.values())}
                if is_good(project, state, dict(label=label))}
        if any(photo.get("label") in good and before[pid].get("label") not in good for pid, photo in after.items()):
            refuse_unread(project)
    # What is still being read is a miss under today's good label: no other label takes such a photo out of the defects.
    evidence = missed_evidence.load(project, state, db, stored=missed_evidence.reading(project))
    good, moved, unrecorded, is_good_now = [], [], {}, _goodness(project, state)
    for pid, photo in after.items():
        record = evidence.of(pid, before[pid])
        if record is None and missed_evidence.confirmed(project, photo) and is_good_now(photo):
            unrecorded[pid] = before[pid]
        if (record is None or not missed_evidence.confirmed(project, photo)
                or missed_evidence.shows_defect(project, state, record, photo)):
            continue
        if missed_evidence.confirmed(project, before[pid]) and not missed_evidence.shows_defect(
                project, state, record, before[pid]) and is_good(project, state, before[pid]) >= is_good(project, state, photo):
            continue
        correcting = any(r["proposal"]["kind"] == "revise" for _, r in pending(state, pid, before[pid]))
        if project["task"] in ("classification", "anomaly") or is_good(project, state, photo):
            good.append(pid)
        elif not correcting:
            moved.append(pid)
    if unrecorded:
        slips = _slips(project, state, unrecorded, {pid: after[pid] for pid in unrecorded}, user)
        good.extend(found_misses(project, state, {pid: photo for pid, photo in unrecorded.items() if pid not in slips}))
    if good or moved:
        raise confirmation_required(good or moved, moved=not good)


def refuse_open(state, ids, user=None):
    """While somebody else still has to answer a request, nothing outside it changes the label or the marks of its
    photo; otherwise the answer is taken away from them, or two ordinary steps reach the label that was asked for.
    Marks asked to be corrected change in the hands of the person who has claimed that request (``user``)."""
    requests, found = by_photo(state), {}
    for pid in ids:
        for identifier, record in requests.get(pid, ()):
            if outdated(record, state["photos"].get(pid)) or user is not None and record["proposal"]["kind"] == "revise" and (
                    review_claims.active_claim(state, f"correction/{identifier}").get("owner") == user):
                continue
            found[pid] = identifier
    if found:
        names = [state["photos"][pid].get("file") or pid for pid in list(found)[:3]]
        more = f" 외 {len(found) - 3}장" if len(found) > 3 else ""
        raise ApiV2Error(409, "label_request_open", OPEN if len(ids) == 1 else
                         f"고른 사진 가운데 {len(found)}장의 이름표 확인 요청이 열려 있습니다 ({', '.join(names)}{more}). "
                         "요청을 먼저 결정하십시오.",
                         details={"photoIds": sorted(found), "requestIds": sorted(found.values())})


def standing(state, photos=None):
    """The open requests that ``follow`` keeps alive when only the revision of their photo is about to move."""
    photos = state["photos"] if photos is None else photos
    return [record for record in open_requests(state).values() if not outdated(record, photos.get(record["photoId"]))]


def follow(state, records, renamed=()):
    """A new class name and a photo that comes back are no new label: a request on that photo still waits."""
    for record in records:
        if record["proposal"]["kind"] != "revise":
            record["revision"] = state["photos"][record["photoId"]].get("revision", 0)
        if renamed and record["proposal"].get("label") == renamed[0]:
            record["proposal"] = dict(record["proposal"], label=renamed[1])


def refuse_label(project, state, ids, label, user=None):
    if not label:
        keep_found_misses(project, state, ids)
    if label and project["task"] in ("classification", "anomaly"):
        refuse_missed_to_good(project, state, {pid: state["photos"][pid] for pid in ids},
                              {pid: dict(state["photos"][pid], label=label) for pid in ids}, user=user)


def refuse_good_class(project, state, label, confirmed=None, *, keep=True):
    """A class does not become the good label while its photos wait for an answer, or one person makes good what two have
    to confirm. An open request always has to be ended first. A defect a model missed stays in its record whatever the
    role of its label, so the change goes once the person names how many there are (``confirmed``) and the number is still
    right. Excluded photos count too, because they come back with their label and their request. ``keep``: False for a look
    that saves nothing.

    Returns the photos with an unsettled miss that the person confirmed."""
    if project["task"] != "classification":
        return []
    if is_good(project, state, dict(label=label)):
        if keep and store.normal_label(state) != label:   # only its name says so until now, and maybe that of another label too
            keep_all_found_misses(project, state)
        return []
    refuse_unread(project)
    photos = _with_excluded(project, state)
    chosen = {pid: photo for pid, photo in photos.items() if store.same_label(photo.get("label") or "", label)}
    asked = sorted({record["photoId"] for record in standing(state, photos)} & chosen.keys())
    evidence = missed_evidence.load(project, state)
    since = found_misses(project, state, {pid: photo for pid, photo in chosen.items() if not evidence.of(pid, photo)})
    missed = sorted(pid for pid, photo in chosen.items() if pid in since or evidence.of(pid, photo))
    if asked or missed and confirmed != len(missed):
        kinds = [f"이름표 확인 요청이 열린 사진 {len(asked)}장"] * bool(asked) + [
            f"모델이 찾지 못한 불량으로 남은 사진 {len(missed)}장"] * bool(missed)
        rest = ("확인 요청을 먼저 결정한 뒤 양품 이름표로 지정하십시오." if asked else
                "양품 이름표로 지정해도 이 사진들은 확정할 때까지 불량으로 셉니다. 사진 수를 확인한 뒤 지정하십시오.")
        raise ApiV2Error(409, "good_label_waiting", f"‘{label}’ 이름표에 {', '.join(kinds)}이 있습니다. {rest}",
                         details={"openRequests": len(asked), "unsettledMisses": len(missed)})
    if keep:
        keep_all_found_misses(project, state)
    return missed


# ---------------------------------------------------------------- storage

def request_ids(state):
    requests = state.get("labelRequests")
    return tuple(requests) if isinstance(requests, dict) else ()


def whole(identifier, record):
    """The record has every field its readers use, in the form they use it."""
    try:
        LabelRequestView.model_validate(view(record, None, "", False, decided=True))
        return record["id"] == identifier and type(record["revision"]) is int
    except missed_evidence.ODD:
        missed_evidence.name_it(None, f"the label request {identifier}")
        return False


def open_requests(state):
    """The open requests that can be interpreted. ``damaged`` has the others."""
    return {identifier: state["labelRequests"][identifier] for identifier in request_ids(state)
            if whole(identifier, state["labelRequests"][identifier])}


def damaged(state):
    """``id -> photo id``, or None where the record does not even say that."""
    return {identifier: photo_of(state["labelRequests"][identifier]) for identifier in request_ids(state)
            if not whole(identifier, state["labelRequests"][identifier])}


def photo_of(record):
    value = record.get("photoId") if isinstance(record, dict) else None
    return value if isinstance(value, str) else None


def _exists(db):
    return db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='label_requests'").fetchone()


def settle(db, state):
    """Called inside every catalogue commit: move original labels and decided requests to their table."""
    missed_evidence.settle(db, state)
    requests = state.get("labelRequests")
    ready = False  # The table and its index are checked each by itself, once per commit that writes a request.
    for identifier, record in open_requests(state).items():
        original = record.pop("originalRecord", None)
        if original is None and record["state"] == "open":
            continue
        if not ready:
            for statement in SCHEMA:
                db.execute(statement)
            ready = True
        if original is None:
            saved = _row(db, identifier)
            try:
                original = json.loads(saved[0])["originalRecord"] if saved else {}
            except missed_evidence.ODD:
                # The decision is stored in any case, together with the text that could not be read.
                original = {}
                record["unreadRecord"] = str(saved[0], "utf-8", "replace") if isinstance(saved[0], bytes) else saved[0]
                missed_evidence.name_it(None, f"the original label of the label request {identifier}")
        db.execute("INSERT OR REPLACE INTO label_requests(id,photo,at,state,body) VALUES(?,?,?,?,?)",
                   (identifier, record["photoId"], record["requestedAt"], record["state"],
                    json.dumps(dict(record, originalRecord=original))))
        if record["state"] != "open":
            del requests[identifier]


def _row(db, identifier):
    return next(missed_evidence.rows_of(db, "label_requests", ("body",), "WHERE id=?", (identifier,)), None)


def stored(project, identifier):
    """The complete copy of a request, written when it was made; None if there is none that can be interpreted."""
    with photo_pages.connection(project) as db:
        row = _row(db, identifier) if _exists(db) else None
    try:
        record = json.loads(row[0]) if row else None
        if record is not None:
            missed_evidence.checked_marks(record["originalRecord"])
    except missed_evidence.ODD:
        missed_evidence.name_it(project, f"the original label of the label request {identifier}")
        return None
    return record


def original_of(project, identifier):
    return (stored(project, identifier) or {}).get("originalRecord")


def saved_original(project, identifier):
    """For a step on this one request: it cannot go on without the original label."""
    original = original_of(project, identifier)
    if original is None:
        raise ApiV2Error(409, "label_request_damaged", "요청할 때의 원래 이름표 기록을 찾을 수 없습니다. 담당자에게 문의하십시오.",
                         details={"requestId": identifier})
    return original


def outdated(record, photo):
    """Somebody changed the label after the request, or the photo left the project."""
    if photo is None:
        return True
    return record["proposal"]["kind"] != "revise" and photo.get("revision", 0) != record["revision"]


def pending(state, photo_id, photo):
    """Requests on one photo that a second person can still decide."""
    for identifier, record in open_requests(state).items():
        if record["photoId"] == photo_id and not outdated(record, photo):
            yield identifier, record


def original_photos(project, state):
    """Every photo as evaluations must see it. Marks being corrected for an open request are saved on the photo
    before anybody confirms them; until then the photo counts with the marks it had when the request was made.

    If nobody can read what those were, the photo counts as not labelled yet: nothing learns from marks that one person
    may have changed alone. A recorded miss is counted from its own record in any case."""
    photos = dict(state["photos"])
    requests = open_requests(state)
    for identifier, photo_id in damaged(state).items():
        copy = stored(project, identifier)
        # The copy made with the request says the rest where the open record cannot be read.
        requests[identifier] = copy if copy and whole(identifier, copy) else dict(
            photoId=photo_id or photo_of(copy), proposal=dict(kind="revise"))
    for identifier, record in requests.items():
        photo = photos.get(record["photoId"])
        if photo is None or record["proposal"]["kind"] != "revise" or project["task"] not in ("detection", "segmentation"):
            continue
        kept = {key: value for key, value in photo.items() if key not in MARKS}
        original = original_of(project, identifier)
        if original is None:
            if not photo.get(missed_evidence.FLAG):
                photos[record["photoId"]] = dict(kept, label=None, boxes=[], reviewed=False)
            continue
        original = missed_evidence.renamed(state, original)
        if photo.get("sha256") == original.get("sha256"):
            photos[record["photoId"]] = dict(kept, **{key: original[key] for key in MARKS if key in original})
    return photos


def by_photo(state):
    """The open requests of every photo, for readers of all photos at once."""
    found = {}
    for identifier, record in open_requests(state).items():
        found.setdefault(record["photoId"], []).append((identifier, record))
    return found


def claim_items(state, photo_id):
    return [f"correction/{identifier}" for identifier, record in open_requests(state).items()
            if record["photoId"] == photo_id]


def now():
    return datetime.now(timezone.utc).isoformat()


def close(record, state, who, note=""):
    record.update(state=state, decidedBy=who, decidedAt=now(), **({"note": note} if note else {}))


def summary(project, photo):
    task = project["task"]
    classes = {}
    if task == "detection":
        for box in photo.get("boxes") or []:
            classes[box["cls"]] = classes.get(box["cls"], 0) + 1
    elif task == "segmentation":
        classes = dict(photo.get("defectPixels") or {})
    return dict(label=photo.get("label") if task in ("classification", "anomaly") else None,
                reviewed=not review_claims.needs_label(photo, task), classes=classes, reviewedBy=photo.get("reviewedBy"))


def view(record, photo, user, manager, *, decided=False):
    state = record["state"]
    if not decided and outdated(record, photo):
        state = "outdated"
    return dict({key: record[key] for key in ("id", "photoId", "photoName", "revision", "original", "proposal", "reason",
                                              "missed", "requestedBy", "requestedAt")},
                evaluatedLabel=record.get("evaluatedLabel"), state=state, photoAvailable=photo is not None,
                **{key: record.get(key) for key in ("decidedBy", "decidedAt", "note", "reducedScale")},
                mine=record["requestedBy"] == user,
                canWithdraw=record["state"] == "open" and (record["requestedBy"] == user or manager))


def identity(request):
    return getattr(request.state, "team_actor", {}).get("username", "process-token")


def is_manager(state, request):
    return access.role(state, getattr(request.state, "team_actor", None)) in ("admin", "manager")


def project_of(request):
    project = routes._project(request)
    if project["task"] not in SUPPORTED:
        raise ApiV2Error(422, "unsupported_task", "이 검사에서는 이름표 확인을 요청할 수 없습니다.")
    return project


# ---------------------------------------------------------------- asking

def checked_proposal(project, state, photo, proposal, missed=False):
    """The proposal as it will be applied, or a refusal that says what to send instead.

    A photo with an open record of a miss may already carry the good label (one person changed it before this rule).
    It counts as a defect until two people agree, so the label it already has may be proposed for that agreement."""
    invalid = ApiV2Error(422, "invalid_proposal", "제안할 이름표를 확인하십시오.")
    if project["task"] in ("detection", "segmentation"):
        if proposal.kind == "label" or proposal.label is not None:
            raise invalid
        if proposal.kind == "no_defect" and is_good(project, state, photo) and not missed:
            raise ApiV2Error(422, "proposal_unchanged", "이미 불량 표시가 없는 사진입니다.")
        return dict(kind=proposal.kind, label=None)
    if proposal.kind != "label" or not proposal.label:
        raise invalid
    if project["task"] == "anomaly":
        label = proposal.label
        if label not in ("good", "defect") or label == "good" and photo.get("labelmeShapes"):
            raise ApiV2Error(422, "invalid_role", "위치를 표시한 사진은 불량으로 지정하십시오.")
    else:
        label = store.canonical_label(state, store.clean_label(proposal.label))
        if label not in store.all_labels(state):
            raise ApiV2Error(422, "label_missing", "제안할 이름표가 없습니다. 이름표를 먼저 추가하십시오.")
    if label == photo.get("label") and not (missed and is_good(project, state, photo)):
        raise ApiV2Error(422, "proposal_unchanged", "지금 이름표와 같습니다. 다른 이름표를 고르십시오.")
    return dict(kind="label", label=label)


def checked_request(project, state, body):
    """``(photo, proposal, missed)`` for every photo asked about, or a refusal. Used by the route and by the
    assistant's approval card."""
    if len(body.reason.strip()) < MIN_REASON:
        raise ApiV2Error(422, "correction_reason_required", "이름표를 바꿔야 하는 사유를 두 글자 이상 적으십시오.")
    if len({row.photoId for row in body.photos}) != len(body.photos):
        raise ApiV2Error(422, "invalid_request", "같은 사진이 두 번 들어 있습니다.")
    chosen = {}
    for row in body.photos:
        photo = routes._photo(project, state, row.photoId)
        detection.check_revision(photo, row.revision)
        legacy_inputs.require_readable(photo)
        chosen[row.photoId] = photo
    missed = missed_in_evaluations(project, state, chosen)
    rows = []
    for pid, photo in chosen.items():
        if review_claims.needs_label(photo, project["task"]) and pid not in missed:
            raise ApiV2Error(409, "label_unconfirmed", "아직 이름표를 확정하지 않은 사진입니다. 이름표를 먼저 확정하십시오.")
        proposal = checked_proposal(project, state, photo, body.proposal, pid in missed)
        for identifier, _ in pending(state, pid, photo):
            raise ApiV2Error(409, "label_request_open",
                             "이 사진에는 확인을 기다리는 요청이 이미 있습니다. 요청이 끝난 뒤 다시 요청하십시오.",
                             details={"photoId": pid, "requestId": identifier})
        rows.append((photo, proposal, missed.get(pid)))
    return rows


@router.post("", status_code=201, response_model=LabelRequestsCreated, summary="이름표 확인 요청",
             openapi_extra=policy("write", LabelRequestInput))
def ask_label_confirmation(project_id: str, request: Request, body: LabelRequestInput) -> dict:
    """Record a proposed label and its reason. The label itself does not change here."""
    project = project_of(request)
    user = identity(request)
    created = []
    with store.transaction(project) as state:
        rows = checked_request(project, state, body)
        requests, earlier = state.setdefault("labelRequests", {}), open_requests(state)
        for asked, (photo, proposal, missed) in zip(body.photos, rows):
            pid = asked.photoId
            for record in earlier.values():
                if record["photoId"] == pid and record["state"] == "open":  # outdated: checked_request passed it
                    close(record, "outdated", user)
                    state.get("reviewClaims", {}).pop(f"correction/{record['id']}", None)
            record = dict(id=uuid.uuid4().hex, photoId=pid, photoName=photo["file"],
                          revision=photo.get("revision", 0), proposal=proposal,
                          original=dict(summary(project, photo), marks=label_quality.deleted_marks(project["task"], photo, {})),
                          reason=body.reason.strip(), missed=missed is not None,
                          evaluatedLabel=(missed or {}).get("truth"),
                          requestedBy=user, requestedAt=now(), state="open")
            created.append(view(record, photo, user, False))
            original = {k: photo[k] for k in ORIGINAL if k in photo}
            original["renames"] = len(state.get("labelRenames") or ())
            requests[record["id"]] = dict(record, originalRecord=original)
    return {"items": created}


@router.get("", response_model=LabelRequestPage, summary="이름표 확인 요청 목록", openapi_extra=policy("read"))
def list_label_requests(project_id: str, request: Request, limit: Limit = 50, offset: Offset = 0,
                        state: Literal["open", "decided", "all"] = "all", photoId: str | None = None) -> dict:
    project = project_of(request)
    user = identity(request)
    with photo_pages.connection(project) as db:
        db.execute("BEGIN")
        saved, _ = photo_pages.metadata(db)
        manager = is_manager(saved, request)

        def photo(pid):
            row = db.execute("SELECT body FROM photos WHERE id=?", (pid,)).fetchone()
            return json.loads(row[0]) if row else None

        lost = [dict(id=identifier, photoId=pid, photoName=(photo(pid) or {}).get("file") if pid else None)
                for identifier, pid in damaged(saved).items() if photoId is None or pid in (None, photoId)]
        current = [view(record, photo(record["photoId"]), user, manager) for record in open_requests(saved).values()
                   if photoId is None or record["photoId"] == photoId]
        current.sort(key=lambda row: (row["requestedAt"], row["id"]), reverse=True)
        totals = dict.fromkeys(LabelRequestTotals.model_fields, 0)
        for row in current:
            totals[row["state"]] += 1
        # A request overtaken by another change waits for nobody: it is listed with the finished ones, before them.
        waiting = [row for row in current if row["state"] == "open"]
        overtaken = [row for row in current if row["state"] != "open"]
        decided, where, values = 0, "state!='open'", []
        if photoId is not None:
            where, values = where + " AND photo=?", [photoId]
        if _exists(db):
            for name, count in Counter(name for name, in missed_evidence.rows_of(
                    db, "label_requests", ("state",), f"WHERE {where}", values)).items():
                if name in totals:
                    totals[name] += count
                decided += count
        first = {"open": [*lost, *waiting], "decided": overtaken, "all": [*lost, *waiting, *overtaken]}[state]
        page = first[offset:offset + limit]
        lost, items = [row for row in page if "state" not in row], [row for row in page if "state" in row]
        if state != "open" and decided and len(page) < limit:
            start = max(0, offset - len(first))
            for identifier, pid, raw in list(missed_evidence.rows_of(
                    db, "label_requests", ("id", "photo", "body"), f"WHERE {where} ORDER BY at DESC,id DESC LIMIT ? OFFSET ?",
                    (*values, limit - len(page), start))):
                record = _decided(identifier, raw)
                if record is None:
                    lost.append(dict(id=identifier, photoId=pid, photoName=(photo(pid) or {}).get("file")))
                else:
                    items.append(view(record, photo(record["photoId"]), user, manager, decided=True))
    total = len(first) + (decided if state != "open" else 0)
    return dict(items=items, unreadable=lost, total=total, totals=totals)


def _decided(identifier, raw):
    """A request of the table, or None: ``whole`` has named it."""
    try:
        record = json.loads(raw)
    except ValueError:
        record = None
    return record if whole(identifier, record) else None


def _latest(db, saved, photo_id, photo, user, manager):
    waiting = [record for record in open_requests(saved).values() if record["photoId"] == photo_id]
    if waiting:
        return view(waiting[0], photo, user, manager)
    rows = missed_evidence.rows_of(db, "label_requests", ("id", "body"),
                                   "WHERE photo=? AND state!='open' ORDER BY at DESC,id DESC", (photo_id,)) if _exists(db) else ()
    record = next(filter(None, (_decided(*row) for row in rows)), None)
    return view(record, photo, user, manager, decided=True) if record else None


@router.get("/photo/{photo_id}", response_model=PhotoLabelCheck, summary="사진 한 장의 이름표 확인 상태",
            openapi_extra=policy("read"))
def photo_label_check(project_id: str, photo_id: str, request: Request) -> dict:
    project = project_of(request)
    state = store.read_state(project)
    photo = routes._photo(project, state, photo_id)
    missed = missed_in_evaluations(project, state, [photo_id]).get(photo_id)
    task = project["task"]
    if task in ("detection", "segmentation"):
        proposals = [dict(kind="revise"), *([] if is_good(project, state, photo) and not missed
                                            else [dict(kind="no_defect")])]
    else:
        names = ("good", "defect") if task == "anomaly" else store.all_labels(state)
        proposals = [dict(kind="label", label=name) for name in names
                     if (name != photo.get("label") or missed and is_good(project, state, photo))
                     and not (task == "anomaly" and name == "good" and photo.get("labelmeShapes"))]
    with photo_pages.connection(project) as db:
        latest = _latest(db, state, photo_id, photo, identity(request), is_manager(state, request))
    return dict(photoId=photo_id, photoName=photo["file"], revision=photo.get("revision", 0),
                current=summary(project, photo), missed=missed is not None, evaluatedLabel=(missed or {}).get("truth"),
                unconfirmed=review_claims.needs_label(photo, task) and missed is None, proposals=proposals, request=latest)


@router.get("/{request_id}", response_model=LabelRequestDetail, summary="이름표 확인 요청 한 건",
            openapi_extra=policy("read"))
def label_request_detail(project_id: str, request_id: str, request: Request) -> dict:
    project = project_of(request)
    with photo_pages.connection(project) as db:
        saved, _ = photo_pages.metadata(db)
        row = _row(db, request_id) if _exists(db) else None
        if row is None:
            raise not_found("이름표 확인 요청")
        record = _decided(request_id, row[0])
        if record is None or not isinstance(record.get("originalRecord"), dict):
            raise ApiV2Error(409, "label_request_damaged", "이 요청의 기록을 읽을 수 없습니다. 담당자에게 문의하십시오.",
                             details={"requestId": request_id})
        # The copy in the table is from the day of the request; its photo may have moved on with it (``follow``).
        record.update(open_requests(saved).get(request_id, {}))
        photo = db.execute("SELECT body FROM photos WHERE id=?", (record["photoId"],)).fetchone()
    shown = view(record, json.loads(photo[0]) if photo else None, identity(request), is_manager(saved, request),
                 decided=record["state"] != "open")
    return dict(shown, originalRecord=record["originalRecord"])


@router.post("/{request_id}/withdraw", response_model=LabelRequestView, summary="이름표 확인 요청 취소",
             openapi_extra=policy("write", WithdrawInput))
def withdraw_label_request(project_id: str, request_id: str, request: Request, body: WithdrawInput) -> dict:
    """Only the person who asked, or a manager, may take a request back. The label stays as it was: marks changed for
    the request were never confirmed, so the original marks return."""
    project = project_of(request)
    user = identity(request)
    with store.transaction(project) as state:
        record = open_requests(state).get(request_id)
        if record is None:
            raise not_found("확인을 기다리는 요청")
        manager = is_manager(state, request)
        if record["requestedBy"] != user and not manager:
            raise ApiV2Error(403, "forbidden", "요청한 사람이나 담당자만 요청을 취소할 수 있습니다.")
        photo = state["photos"].get(record["photoId"])
        if record["proposal"]["kind"] == "revise" and photo is not None:
            _put_back(project, state, photo, saved_original(project, request_id))
        close(record, "withdrawn", user, body.note.strip())
        state.get("reviewClaims", {}).pop(f"correction/{request_id}", None)
        access.audit(state, request, "label_request_withdrawn", item=request_id, requestedBy=record["requestedBy"])
        shown = view(record, photo, user, manager, decided=True)
    return shown


# ---------------------------------------------------------------- the second person's decision

def queue_items(requests, photo, actor):
    """Open requests on this photo (its entry in ``by_photo``), for everyone except the person who asked."""
    for identifier, record in requests:
        shared_cards.personal()
        if not outdated(record, photo) and review_claims.may_confirm(record["requestedBy"], actor):
            yield dict(id=f"correction/{identifier}", kind="correction", flaggedBy=record["requestedBy"],
                       reason=record["reason"], at=record["requestedAt"], revision=photo.get("revision", 0),
                       correction={key: record.get(key) for key in ("original", "proposal", "missed", "evaluatedLabel")})


def _put_back(project, state, photo, original):
    original = missed_evidence.renamed(state, original)
    if _same_label(photo, original) or photo.get("sha256") != original.get("sha256"):
        return
    for key in MARKS:
        photo.pop(key, None)
    photo.update({key: original[key] for key in MARKS if key in original}, revision=photo.get("revision", 0) + 1)


def _same_label(photo, original):
    return model_manifests.truth(photo) == model_manifests.truth(original) and (
        bool(photo.get("reviewed")) == bool(original.get("reviewed")))


def decide(request, project, state, item, action, note, user, reduced_scale=None):
    """Apply or refuse one open request. The caller holds the lock, the move journal and the reviewer's claim.

    ``reduced_scale``: the page says that the photo was never at full size, and the scale of this press."""
    identifier = item.partition("/")[2]
    record = open_requests(state).get(identifier)
    photo = state["photos"].get(record["photoId"]) if record else None
    if record is None or outdated(record, photo):
        raise ApiV2Error(409, "label_request_outdated", "요청한 뒤 사진의 이름표가 바뀌었습니다. 목록을 새로 고치십시오.")
    if not review_claims.may_confirm(record["requestedBy"], user):
        raise ApiV2Error(403, "own_request", "요청한 사람은 확정할 수 없습니다. 다른 사람이 확인해야 합니다.")
    note = note.strip()
    kind = record["proposal"]["kind"]
    pid = record["photoId"]
    if kind == "revise":
        original = missed_evidence.renamed(state, saved_original(project, identifier))
    if action == "disagree":
        if len(note) < MIN_REASON:
            raise ApiV2Error(422, "correction_reason_required", "원래 이름표를 유지하는 사유를 두 글자 이상 적으십시오.")
        if kind == "revise" and not _same_label(photo, original):
            raise ApiV2Error(409, "label_request_changed",
                             "요청한 뒤 표시가 바뀌었습니다. 고친 표시를 확정하거나 원래 표시로 되돌린 뒤 유지하십시오.")
        close(record, "kept", user, note)
        return
    access.check_photo_claim(request, state, pid)
    legacy_inputs.require_readable(photo)
    routes._refuse_while_busy(request, project, "이름표를 바꿀", photo_edit=True)
    previous = record["original"]
    if kind == "revise":
        if not photo.get("reviewed") or photo.get("reviewedBy") != user or _same_label(photo, original):
            raise ApiV2Error(409, "label_request_unchanged",
                             "사진을 열어 표시를 고쳐 저장한 뒤 확정하십시오. 고칠 것이 없으면 원래 이름표 유지를 선택하십시오.")
        require_reason(label_quality.deleted_marks(project["task"], original, photo), note)
    elif kind == "no_defect":
        require_reason(label_quality.deleted_marks(project["task"], photo, {}), note)
        _clear_marks(project, state, pid, photo, user)
    else:
        label = record["proposal"]["label"]
        if project["task"] == "classification" and label not in store.all_labels(state):
            raise ApiV2Error(409, "label_request_outdated", "제안한 이름표가 삭제되거나 이름이 바뀌었습니다. 다시 요청하십시오.")
        # One label per photo: the good label in place of a defect is the same act as deleting a defect mark.
        # So is the agreement that a recorded miss is good, even if its label has the good role by now.
        to_good = is_good(project, state, dict(label=label)) and (
            bool(record.get("missed")) or not is_good(project, state, photo))
        if to_good and len(note) < MIN_REASON:
            raise ApiV2Error(422, "correction_reason_required",
                             "불량 이름표가 양품으로 바뀝니다. 불량이 아니라고 본 사유를 두 글자 이상 적으십시오.")
        if to_good and reduced_scale is not None:
            record["reducedScale"] = reduced_scale
        store.move_photo(project, state, pid, label)
        routes._review_label(request, photo, True)
        routes._assign(project, state)
        if project["task"] == "classification":
            store.write_split_manifest(project, state)
    # Two people have now said what this photo shows. A request on it that nobody can read holds it no longer; the copy
    # made with that request stays in the table.
    replaced = [lost for lost, owner in damaged(state).items() if pid in (owner, photo_of(stored(project, lost)))]
    for lost in replaced:
        del state["labelRequests"][lost]
    if replaced:
        record["replaced"] = replaced
    close(record, "confirmed", user, note)
    # The agreement is kept with the picture content: it survives a rename, a deletion and a new photo number.
    missed_evidence.agree(state, "settled" if is_good(project, state, photo) else "truth", pid, photo, identifier,
                          record["requestedBy"], user)
    # The photo carries its own history, so the reason and both people survive exports of the catalogue.
    photo.setdefault("labelCorrections", []).append(dict(
        previous=previous["label"], previousClasses=previous["classes"], label=photo.get("label"),
        classes=summary(project, photo)["classes"], reason=record["reason"], at=time.time(),
        actor=record["requestedBy"], requestedBy=record["requestedBy"], confirmedBy=user, requestId=identifier,
        revision=photo.get("revision", 0),
        **({"reducedScale": record["reducedScale"]} if "reducedScale" in record else {})))


def require_reason(deleted, note):
    """A defect mark goes only with a written reason of the person who confirms it, like an original label that stays."""
    if deleted and len(note) < MIN_REASON:
        raise ApiV2Error(422, "correction_reason_required",
                         f"불량 표시 {deleted}개가 지워집니다. 불량이 아니라고 본 사유를 두 글자 이상 적으십시오.",
                         details={"deletedMarks": deleted})


def _clear_marks(project, state, pid, photo, user):
    if project["task"] == "detection":
        from . import prelabel
        with prelabel.connection(project) as db:
            batches = prelabel.batches_for(db, pid)
        if batches and not batches[0].get("confirmedAt"):
            raise ApiV2Error(409, "prelabel_confirmation_required",
                             "사전 박스에서 사진 확인을 완료한 뒤 확정하십시오.")
        photo["boxes"] = []
    else:
        from . import segmentation
        segmentation.render(photo, [], state.get("labels", []))
    photo.update(revision=photo.get("revision", 0) + 1, reviewed=True, reviewedAt=time.time(), reviewedBy=user)
    photo.pop("pendingLabel", None)


# ---------------------------------------------------------------- what changed between two evaluations

def changes_between(project, job, trained, cohort_state, live, photos):
    """Compare the labels of the evaluated photos with those of the previous result of the same model.

    ``photos`` are the live records of the evaluated photos. A recorded miss is counted as a defect whatever its label
    says, but a change of that label is still a change and is listed here. None (shown as not recorded): the earlier
    result cannot be read, which does not stop the new one."""
    try:
        return _changes_between(project, job, trained, cohort_state, live, photos)
    except (ApiV2Error, OSError):
        missed_evidence.name_it(project, "the previous evaluation of a model")
        return None


def _changes_between(project, job, trained, cohort_state, live, photos):
    previous = stored_results.latest(job)
    earlier = trained["photos"]
    if previous:
        earlier = model_manifests.read(project, previous["manifestDigest"])["state"]["photos"]
    # Without a good label (sorting) a change has no direction to count.
    directed = project["task"] != "classification" or store.normal_names(cohort_state) is not None
    others = label_names.apart(cohort_state) if project["task"] == "classification" else frozenset()

    def truth(photo):
        return model_manifests.truth(photo, others=others)

    people, compared, returned, changed, renamed, to_good, to_defect = {}, 0, 0, 0, 0, 0, 0
    for pid, row in cohort_state["photos"].items():
        now = missed_evidence.present(row)
        before = missed_evidence.present(earlier[pid]) if pid in earlier else None
        if now is None or before is None and pid not in trained["photos"]:
            continue
        if before is None:  # The previous evaluation did not use this photo: compare with the training record.
            before = trained["photos"][pid]
            returned += 1
        compared += 1
        if truth(before) == truth(now):
            continue
        # A new class name moves the revision, but nobody reviewed the photo again. Without a logged rename or a named
        # reviewer nothing explains the change, and it is reported as made by an unknown person.
        stamp = now.get("reviewedAt"), now.get("reviewedBy")
        if (truth(missed_evidence.renamed(live, before)) == truth(now)
                or any(stamp) and stamp == (before.get("reviewedAt"), before.get("reviewedBy"))):
            renamed += 1
            continue
        changed += 1
        was_good, good = (is_good(project, cohort_state, {k: v for k, v in photo.items() if k != missed_evidence.FLAG})
                          for photo in (before, now))
        to_good += good and not was_good
        to_defect += was_good and not good
        last = ((photos.get(pid) or {}).get("labelCorrections") or [{}])[-1]
        # A rename moves the revision, not the time of the last review.
        if last.get("confirmedBy") and last.get("at", 0) >= (now.get("reviewedAt") or 0):
            who = last["requestedBy"], last["confirmedBy"]
        else:
            who = now.get("reviewedBy"), None
        people[who] = people.get(who, 0) + 1
    return dict(since="evaluation" if previous else "training", sinceEvaluationId=previous["id"] if previous else None,
                compared=compared, returned=returned, changed=changed, toGood=to_good if directed else None,
                toDefect=to_defect if directed else None, renamed=renamed,
                people=[dict(changedBy=who, confirmedBy=second, count=count) for (who, second), count in
                        sorted(people.items(), key=lambda row: (-row[1], row[0][0] or "", row[0][1] or ""))],
                openRequests=sum(not outdated(record, live["photos"].get(record["photoId"]))
                                 and record["photoId"] in cohort_state["photos"]
                                 for record in open_requests(live).values()))
