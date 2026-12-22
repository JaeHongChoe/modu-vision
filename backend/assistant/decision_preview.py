"""Build an inspection approval from the human reviewer's own records, outside provider history."""

import hashlib
import json
import math
import os
import re
import stat
from contextlib import contextmanager, nullcontext
from pathlib import Path

from fastapi import HTTPException, Request
from pydantic import ValidationError

DECISIONS = {"review_inspection", "undo_inspection", "review_region", "confirm_line"}
UNAVAILABLE = "판정 대상이나 변경할 내용을 확인할 수 없습니다. 검사 번호와 사진, 판정 내용을 확인한 뒤 다시 요청하십시오."
CHANGED = "판정이나 검사 기준이 바뀌어 적용하지 않았습니다. 최신 기록을 확인한 뒤 다시 요청하십시오."
CLAIMED = "다른 사람이 검토 중이므로 판정을 바꾸지 않았습니다. 검토가 끝난 뒤 최신 기록을 확인하십시오."
IMAGE = "판정할 사진과 검사 기록이 일치하는지 확인할 수 없습니다. 사진 원본과 최신 기록을 확인하십시오."
BLOCKED = "처리하지 못한 사진은 합격으로 확정할 수 없습니다. 원본을 확인한 뒤 다시 검사하십시오."
# A pass on a line record without a kept photo is given by a person on the review screen, with the
# statement that the part itself was checked. It is never offered here.
PART = "사진이 보관되지 않은 라인 기록의 합격은 여기서 확정할 수 없습니다. 부품을 직접 확인한 사람이 라인 재검 화면에서 확정하십시오. 불합격은 여기서 기록할 수 있습니다."
PART_UNREADABLE = "보관한 사진을 읽을 수 없는 라인 기록의 합격은 여기서 확정할 수 없습니다. 부품을 직접 확인한 사람이 라인 재검 화면에서 확정하십시오. 불합격은 여기서 기록할 수 있습니다."
PART_STATEMENT = "부품을 직접 확인했다는 기록은 도우미에서 남길 수 없습니다. 사진을 확인하고 확정하십시오."
# An approval here is the decision of the person who gives it, never a second person's confirmation.
HELD = ("다른 사람이 먼저 판정해 두 사람 확인을 기다리는 사진입니다. 검토 목록에서 이 항목을 맡아 두 번째 판정을 기록하십시오. "
        "의견이 다르면 먼저 한 판정이 취소되고 사진은 재검으로 남습니다.")
WAITING = "두 사람 확인을 기다리는 라인 사진입니다. 처음 판정한 사람이 아닌 사람이 라인 재검 화면에서 사진을 확인하고 판정하십시오."
# For whoever must not learn a first verdict: the same words for every line photo in re-check. A refusal of only
# those that wait for a second person would tell that the first person passed them.
RECHECK = ("두 사람 확인을 사용하는 프로젝트에서는 재검 중인 라인 사진의 판정을 도우미에서 기록하지 않습니다. "
           "라인 재검 화면에서 사진을 보고 직접 판정하십시오.")
HIDDEN = ("다른 사람이 먼저 판정하여 두 사람 확인을 기다리는 사진입니다. 앞선 판정을 바꾸지 않았습니다. "
          "두 사람 확인 화면에서 사진을 보고 판정하십시오.")
OWN_SCREEN_ONLY = ("두 사람 확인은 도우미에서 기록하지 않습니다. 두 사람 확인 화면에서 사진을 보고 직접 판정하십시오. "
                   "여기서는 항목을 맡거나 해제할 수 있습니다.")


def _require(ok, reason=UNAVAILABLE):
    if not ok:
        raise HTTPException(412 if reason == CHANGED else 422, reason)


def _number(value, minimum=0):
    _require(type(value) is int and minimum <= value <= 2**53 - 1)
    return value


def _hex(value, length):
    _require(isinstance(value, str) and len(value) == length and re.fullmatch("[a-f0-9]+", value))
    return value


def _text(value):
    _require(isinstance(value, str) and value.strip() and not re.search(r"[\x00-\x1f\x7f\u202a-\u202e\u2066-\u2069]", value))
    return value


def request_decision(name, args, target, body):
    """Reject incomplete or ambiguous inputs instead of silently substituting another target."""
    from backend.api.v2.inspection import RegionDecision, Review
    from backend.api.v2.line_inference import LineConfirmation

    if name == "confirm_line":
        _hex(target["decision_id"], 32)
    else:
        _hex(target["jid"], 32)
        for key, minimum in (("pid", 1), ("index", 0)):
            if key not in target:
                continue
            value = target[key]
            if isinstance(value, str) and re.fullmatch("0|[1-9][0-9]*", value):
                value = int(value)
            target[key] = _number(value, minimum)

    if name == "undo_inspection":
        _require(not body)
        return {"revision": _number(args.get("revision"), 1),
                "policyRevision": _hex(args.get("policyRevision"), 64)}
    schema = {"review_inspection": Review, "review_region": RegionDecision, "confirm_line": LineConfirmation}[name]
    _require(body.keys() <= schema.model_fields.keys())
    try:
        fields = schema.model_validate(body, strict=True).model_dump()
    except ValidationError:
        raise HTTPException(422, UNAVAILABLE) from None
    if name == "confirm_line":
        _number(fields["revision"])
        # The statement that the part itself was checked is made on the review screen only.
        _require(not fields["partChecked"] and not fields["note"], PART)
    elif name == "review_inspection":
        _require(not fields["partChecked"] and not fields["note"], PART_STATEMENT)
        _text(fields["decision"])
        if fields["closureReason"]:
            _text(fields["closureReason"])
        if fields["override"] or fields["revision"] is not None or fields["policyRevision"] is not None:
            _number(fields["revision"])
            _hex(fields["policyRevision"], 64)
    return fields


def _region(row, evidence, target):
    i = target["index"]
    states = evidence.get("regions") or []
    boxes = row.get("candidates", row.get("regions", row.get("boxes", [])))
    _require(evidence.get("fingerprint") and i < len(states) and i < len(boxes))
    state, box = states[i], boxes[i]
    _require(target["evidenceHash"] == state.get("evidenceHash"), CHANGED)
    _require(state.get("decision") in (None, "confirm", "dismiss")
             and target["decision"] != state.get("decision"), CHANGED)
    bounds = [box.get("x"), box.get("y"), box.get("w", box.get("width")), box.get("h", box.get("height"))]
    _require(all(type(v) in (float, int) and math.isfinite(v) for v in bounds)
             and bounds[2] > 0 and bounds[3] > 0)
    x, y, w, h = bounds
    points = [[x, y], [x + w, y], [x + w, y + h], [x, y + h]]
    if box.get("rotated") is not None:
        from backend.engine.oriented_geometry import RotatedBox

        points = RotatedBox.model_validate(box["rotated"], strict=True).corners().tolist()
    _require(all(math.isfinite(n) for point in points for n in point))
    return {"count": len(states), "bounds": bounds, "points": points, "previous": state.get("decision"),
            "inherited": bool(state.get("sourceRun")), "evidenceHash": state["evidenceHash"]}


def _check_image(db, target, raw, view):
    """Check the stored original, even if a cached thumbnail is still readable."""
    from PIL import Image

    if not view["imageAvailable"]:
        return
    stored = json.loads(raw) if raw else {}
    digest = stored.get("photoHash")
    _require(digest and stored.get("name") == view["photoName"] and stored.get("modelId") == view["modelId"]
             and stored.get("project") == target["project_id"], IMAGE)
    if view["mode"] == "line":
        if "verdict" in target and target["verdict"] is None:
            return  # as the route: taking a decision back does not look at the photo again
        from backend.api.v2 import line_inference
        from backend.api.v2.errors import ApiV2Error

        try:
            # The same comparison the confirmation route makes before a decision.
            line_inference.check_photo(db, dict(stored, fieldImageAvailable=True))
        except ApiV2Error:
            raise HTTPException(422, IMAGE) from None
        return
    root = next(Path(file).parent for _, name, file in db.execute("pragma database_list") if name == "main")
    try:
        fd = os.open(root / str(target["pid"]), os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, "rb") as stream:
            _require(stat.S_ISREG(os.fstat(fd).st_mode), IMAGE)
            _require(hashlib.file_digest(stream, "sha256").hexdigest() == digest, IMAGE)
            if region := view.get("region"):
                stream.seek(0)
                with Image.open(stream) as image:
                    width, height = image.size
                    if image.getexif().get(274) in (5, 6, 7, 8):
                        width, height = height, width
                for axis, limit in enumerate((width, height)):
                    values = [point[axis] for point in region["points"]]
                    _require(max(values) > 0 and min(values) < limit, IMAGE)
                _require(region.get("imageSize", [width, height]) == [width, height], IMAGE)
                region["imageSize"] = [width, height]
    except (OSError, ValueError, Image.DecompressionBombError):
        raise HTTPException(422, IMAGE) from None


def _snapshot(db, ident):
    row = db.execute("select body from mes.decisions where id=?", (ident,)).fetchone()
    return row[0] if row else None


def _digest(raw):
    return hashlib.sha256(raw.encode()).hexdigest() if raw else None


def _line_after(db, item, target, actor, state, project):
    """What the confirmation route would leave on a line record: ``(event, record)``, by its own rules, over a
    copy. Nothing is written."""
    from backend.api.v2 import carried, inspection, line_inference

    after = json.loads(json.dumps(item))
    event = line_inference.line_action(after, actor, target["verdict"], percent=state.get("secondCheckPercent", 0),
                                       decision_id=target["decision_id"])
    carried.keep_line_base(after)
    carried.freeze_line(after)
    after.setdefault("overrideHistory", []).append(event)
    deleted = lambda: inspection.deleted_run_ids(state)  # noqa: E731 (read only when needed)
    out, _ = carried.derive_line(db, after, deleted=deleted, task=project.get("task"))
    if target["verdict"] is None and (held := line_inference.restore_held(
            db, state, after, out, target["decision_id"], event)):
        # The pass that would come back is no pass now: the route records that with the undo.
        event["act"]["held"] = held
        carried.derive_line(db, after, deleted=deleted, task=project.get("task"))
    return event, after


def _from_line(raw, target, user=None, db=None, state=None, project=None, blind=None):
    from backend.api.v2 import line_inference, line_revision

    item = json.loads(raw) if raw else {}
    actor = (user or {}).get("username", "process-token")
    masked = blind if line_revision.open_to(item, actor) else None
    _require(not (masked and item.get("verdict") == "재검"), RECHECK)
    # Which line records a person can decide, and on what, is one rule, the confirmation route's. As there, a
    # kept photo that cannot be read any more is no photo to decide on (taking a decision back never looks).
    basis, unreadable = line_inference.confirmation_basis(item), False
    if db is not None and basis == "photo" and target["verdict"] is not None:
        basis, unreadable = line_inference.decision_basis(db, item)
    _require(basis is not None
             and item.get("project") == target["project_id"] and item.get("decisionId") == target["decision_id"])
    history = item.get("overrideHistory")
    previous = item.get("humanVerdict")
    _require(isinstance(history, list) and previous in ("OK", "NG", None))
    current = line_revision.matches(None, target["decision_id"], target["revision"], len(history))
    waiting = item.get("lineSecondCheck") if (item.get("lineSecondCheck") or {}).get("state") == "pending" else None
    if waiting:
        # One person's pass waits for a different person. Its author may reject it or take it back here.
        # The second confirmation is made on the review screen, looking at the photo.
        _require(waiting.get("first") == actor and target["verdict"] != waiting.get("decision"), WAITING)
        _require(current, CHANGED)
        previous = waiting.get("decision")
    else:
        _require(current and previous != target["verdict"], CHANGED)
    _require(not (basis == "part" and target["verdict"] == "OK"), PART_UNREADABLE if unreadable else PART)
    initial = {"합격": "OK", "불합격": "NG", "재검": "REVIEW"}.get(item.get("initialVerdict", item.get("verdict")))
    _require(initial is not None)
    recorded = None
    if target["verdict"] is None and previous is not None:
        # An undo does not always return to the first answer: the card shows what it leaves.
        initial = line_inference.after_undo(item, actor)
        # Nor is it always an undo: on someone else's decision it is recorded as a disagreement, and the card
        # says so before the person approves.
        recorded = line_inference.undo_records(item, actor)
    waits = False
    if db is not None and project is not None:
        event, after = _line_after(db, item, target, actor, state or {}, project)
        waits = (after.get("lineSecondCheck") or {}).get("state") == "pending"
        if target["verdict"] is None and previous is not None:
            # With the facts the route compares: what the record repeated and what people said of the picture.
            initial = {"합격": "OK", "불합격": "NG"}.get(after.get("verdict"), "REVIEW")
        elif target["verdict"] == "OK" and event.get("event") == "disagreement":
            recorded = "disagreement"
    view = {"mode": "line", "photoName": _text(item.get("name")), "modelId": _text(item.get("modelId")),
            "recordedAt": _text(item.get("time")), "imageAvailable": basis == "photo",
            # The number the request named, and the one the confirmation route takes from this person.
            "revision": target["revision"], "sentRevision": line_revision.shown(masked, item["decisionId"], len(history)),
            "previous": previous, "initial": initial}
    if recorded is not None:
        view["recordedAs"] = recorded
    if waits:
        view["waitsForSecond"] = True
    return view


def _inspection_after(db, project, state, target, recipe, spec, actor, *, decision=None, previous=None, revision=0):
    """What a decision or an undo (``decision`` None) would leave on an inspected photo: the recorded action, what
    stands after it, and whether that is a pass a second person still has to confirm. By the derivation, the
    comparison with a repeat's original and the draw that the change itself applies; nothing is written."""
    from datetime import datetime, timezone

    from backend.api.v2 import carried, inspection, review_claims, verdicts

    pid, jid, trial = target["pid"], target["jid"], bool(spec.get("trial"))
    at = datetime.now(timezone.utc).isoformat()
    history, event, meta, out = inspection.photo_action(
        db, project, jid, pid, recipe, trial, actor, decision=decision, previous=previous, revision=revision + 1, at=at)
    if carried.copy_reason(db, jid, pid, out, inspection.carry.read(db, pid), trial,
                           lambda: inspection.deleted_run_ids(state), state=state):
        # The repeat that would stand again has lost its original: the server returns it at once.
        out = dict(out, decision=None, needsReview=True)
    waits = False
    standing = history.standing([event])
    if out["decision"] == "OK" and not out["needsReview"] and not out["sorting"] and standing["kind"] == "decided":
        made = standing["decision"]
        if made["kind"] == verdicts.DECIDE:
            row = dict(pid=pid, revision=made["rev"], event="decision", decision=made["verdict"],
                       actor=made.get("actor"), at=made.get("at"))
            waits = review_claims.inspection_check_outcome(state, jid, row) in review_claims.UNCONFIRMED
    return meta, out, waits


def _from_inspection(db, target, name, project=None, user=None, state=None):
    from backend.api.v2 import inspection

    pid, jid = target["pid"], target["jid"]
    row = inspection.photo(db, pid)
    evidence = inspection.carry.read(db, pid) or {}
    revision = inspection.decision_revision(db, row)
    spec = json.loads(db.execute("select spec from run").fetchone()[0])
    policy = _policy_revision(jid, spec, db)
    # An older photo from a live input can belong to a different model.
    recipe = inspection.photo_recipe(db, spec, pid)
    previous = row.get("decision")
    failed = inspection.failed(row)
    sorting = recipe.get("mode") == "sorting"
    initial = row.get("verdict")
    class_prediction = sorting and initial is None
    if class_prediction:
        initial = _text(row.get("prediction"))
    _require(recipe.get("mode") in ("sorting", "inspection"))
    if class_prediction:
        _require(initial in recipe["classes"])
    else:
        _require(initial in ("OK", "NG", "REVIEW"))
    if previous is not None:
        _text(previous)
        _require(previous in (recipe["classes"] if sorting and not failed else ("OK", "NG")))
    view = {"mode": recipe["mode"], "photoName": _text(row["name"]), "modelId": _text(recipe.get("modelId")),
            "trial": bool(recipe.get("trial")), "watch": bool(spec.get("watch")),
            "imageAvailable": not failed, "processingFailed": failed, "revision": revision,
            "policyRevision": policy, "previous": previous, "initial": initial, "initialClass": class_prediction,
            "needsReview": bool(evidence.get("needsReview")), "inherited": bool(evidence.get("sourceRun")),
            "reviewAfterUndo": bool(evidence.get("blockOnUndo"))}
    if name == "review_region":
        view["region"] = _region(row, evidence, target)
        return view
    if target["revision"] is not None:
        _require(revision == target["revision"] and target["policyRevision"] == policy, CHANGED)
    if name == "undo_inspection":
        _require(previous is not None, CHANGED)
        if project is not None:
            # An undo does not always return to the model's verdict: the card shows what it leaves, by the
            # rule the undo itself applies.
            meta, out, waits = _inspection_after(
                db, project, state or {}, target, recipe, spec, (user or {}).get("username", "process-token"),
                previous=previous, revision=revision)
            # On someone else's decision the undo is recorded as a disagreement: the card says so.
            view["recordedAs"] = "disagreement" if meta["kind"] == inspection.verdicts.DISAGREE else "undo"
            if out["needsReview"]:
                view["reviewAfterUndo"] = True
            elif waits:
                # The pass comes back and waits for its second person: the photo is a re-check until then.
                view.update(reviewAfterUndo=True, waitsForSecond=True)
            elif out["decision"] is not None and not failed:
                view.update(initial=out["decision"], initialClass=sorting, reviewAfterUndo=False)
            else:
                view["reviewAfterUndo"] = False
        return view

    decision = target["decision"]
    closure = target["closureReason"]
    if failed:
        _require(decision == "NG", BLOCKED)
        _require(closure and not target["override"])
    else:
        _require(not closure and decision in (recipe["classes"] if sorting else ("OK", "NG")))
    if not target["override"] and not (view["needsReview"] or view["inherited"]):
        _require(not class_prediction and initial == "REVIEW" and previous is None, CHANGED)
    if project is not None and decision == "OK" and not sorting and not failed:
        meta, _, waits = _inspection_after(
            db, project, state or {}, target, recipe, spec, (user or {}).get("username", "process-token"),
            decision=decision, previous=previous, revision=revision)
        if meta["kind"] == inspection.verdicts.DISAGREE:
            view["recordedAs"] = "disagreement"   # someone else's reject stands: this pass does not replace it
        elif waits:
            view["waitsForSecond"] = True
    return view


def is_pass(name, target):
    """Whether approving lets the part go on. A sorting class does, like a pass; closing a failed photo does not."""
    if name == "confirm_line":
        return target["verdict"] == "OK"
    return name == "review_inspection" and not target["closureReason"] and (
        target["decision"] == "OK" or target["review"]["mode"] == "sorting")


def require_own_screen(name, args):
    """The card of a queue item names it in words. An opinion on it is given where the photo is shown."""
    body = args.get("body") if name == "review_action" else None
    if isinstance(body, dict) and body.get("action") in ("agree", "disagree", "decide"):
        raise HTTPException(409, OWN_SCREEN_ONLY)


def _policy_revision(jid, spec, db):
    """As the decision routes work it out, with a hold on the run's model. A run that this version has not checked yet
    has no holds on record and lacks their index; a card reads it as it is and leaves the upgrade to the server."""
    from backend.api.v2 import inspection, inspection_counts

    return inspection.policy_revision(jid, spec, db if inspection_counts.model_inputs_checked(db) else None)


def _refuse_second_opinion(db, state, target, person):
    """A photo that waits for its second person takes that opinion by the second-check route only, where a different
    opinion cancels the first decision. Changing the decision here would put one person's word over another's."""
    from backend.api.v2 import review_claims

    if any(outcome == "pending" for _, outcome in review_claims.inspection_check_outcomes(
            db, state, target["jid"], [target["pid"]], exclude_actor=person)):
        raise HTTPException(409, HELD)


def decision_preview(core, user, name, target):
    """Read the human-only context in one snapshot. Nothing here starts a stopped worker."""
    from backend.api.v2 import access, decision_records, inspection, line_inference, review_claims, store
    from backend.api.v2.errors import ApiV2Error

    request = Request({"type": "http", "app": core, "state": {"team_actor": user}})
    project = core.state.context_registry.local_project(target["project_id"], request)
    _require(store.is_v2_project(Path(project["project_dir"])))
    directory = store.v2_dir(project)
    try:
        from backend.api.v2 import carried
        carried.require_ready(project)  # as every route of the project: not during the check after an upgrade
        # The photo of a line record is read before the lock that every answer to the line takes.
        look = line_inference.looked_at(project, target["decision_id"]) if name == "confirm_line" else nullcontext()
        with look, store.project_lock(project):
            state = store.metadata(project)[0]
            access.require_action(access.role(state, user), "inspect")
            line = name == "confirm_line"
            ident = target["decision_id"] if line else f"{target['jid']}-{target['pid']}"
            keys = ["line"] if line else ["inspection", "blocked"]
            owner = (user or {}).get("username", "process-token")
            if any(review_claims.active_claim(state, f"{key}/{ident}").get("owner") not in (None, owner)
                   for key in keys):
                raise HTTPException(409, CLAIMED)
            if line:
                with decision_records.preview_connection(directory) as db:
                    raw = _snapshot(db, ident)
                    view = _from_line(raw, target, user, db, state, project,
                                      access.second_person_reader(project, state, user))
                    _check_image(db, target, raw, view)
            else:
                root = inspection.receipt(project, target["jid"])
                with inspection.preview_connection(root) as db:
                    decision_records.attach_preview(db, directory)
                    db.execute("begin")
                    hidden = review_claims.hidden_checks(
                        db, state, target["jid"], access.review_reader(project, state, user), [target["pid"]])
                    sorting = json.loads(db.execute("select spec from run").fetchone()[0]).get("mode") == "sorting"
                    if hidden and name == "review_region" and not sorting:
                        # Also the refusal of an unchanged answer would tell what the first person said.
                        raise HTTPException(409, HIDDEN)
                    if name in ("review_inspection", "undo_inspection") and (not hidden or sorting):
                        # A hidden one is refused by the caller, in words that do not tell more (``blind`` below).
                        _refuse_second_opinion(db, state, target, owner)
                    view = _from_inspection(db, target, name, project, user, state)
                    raw = _snapshot(db, ident)
                    if hidden and not sorting:
                        view.update(previous=None, initial="REVIEW", reviewAfterUndo=True, blind=True)
                        # Neither may tell what the hidden decision is.
                        view.pop("waitsForSecond", None)
                        if name == "review_inspection":
                            view.pop("recordedAs", None)
                            if target["decision"] == "OK":
                                view["waitsForSecond"] = True   # whatever stands, this is no pass on its own
                    _check_image(db, target, raw, view)
    except (ValueError, TypeError, KeyError, IndexError, OverflowError):
        raise HTTPException(422, UNAVAILABLE) from None
    except ApiV2Error as exc:
        if exc.status == 404:
            raise HTTPException(422, UNAVAILABLE) from None
        raise HTTPException(exc.status, exc.message) from None
    return {"review": view, "recordDigest": _digest(raw)}


def project_revision(core, user, project_id):
    """The revision of the project's rules as they are now, for the caller's approval scope. Nothing is written."""
    from backend.api.v2 import approval_revision, photo_pages

    request = Request({"type": "http", "app": core, "state": {"team_actor": user}})
    project = core.state.context_registry.local_project(project_id, request)
    with photo_pages.preview_connection(project) as db:
        return approval_revision.revision(photo_pages.metadata(db)[0])


@contextmanager
def guard_save(name, target, options, approved=None, current=None):
    """A region hash identifies the geometry only. Bind the outbox write to the previous human decision too.

    ``approved`` is the project revision of the card and ``current(project)`` reads it again. The decision routes hold the
    project lock from before this check until their commit, so no setting can change between the two."""
    if name not in DECISIONS:
        yield
        return
    from backend.api.v2 import decision_records, inspection
    from backend.api.v2.errors import ApiV2Error

    view = target["review"]
    if name == "review_inspection":
        # The route also accepts an initial decision without a revision. Do not leave a gap from 0 to 1.
        options["json"] = {**options["json"], "revision": view["revision"], "policyRevision": view["policyRevision"]}
    elif name == "confirm_line":
        options["json"] = {**options["json"], "revision": view.get("sentRevision", view["revision"])}
    ident = target["decision_id"] if name == "confirm_line" else f"{target['jid']}-{target['pid']}"
    def check(db, item):
        if item["decisionId"] != ident or item.get("project") != target["project_id"]:
            raise ApiV2Error(412, "revision_changed", CHANGED)
        if not approved or current(target["project_id"]) != approved:
            raise ApiV2Error(412, "revision_changed", CHANGED)
        raw = _snapshot(db, ident)
        if _digest(raw) != target["recordDigest"]:
            raise ApiV2Error(412, "revision_changed", CHANGED)
        if name == "review_region":
            spec = json.loads(db.execute("select spec from run").fetchone()[0])
            if _policy_revision(target["jid"], spec, db) != view["policyRevision"]:
                raise ApiV2Error(412, "revision_changed", CHANGED)
        try:
            _check_image(db, target, raw, view)
        except HTTPException:
            raise ApiV2Error(412, "photo_changed", IMAGE) from None

    token = decision_records.check_before_save.set(check)
    try:
        yield
    finally:
        decision_records.check_before_save.reset(token)
