"""Build an inspection approval from the human reviewer's own records, outside provider history.

No card lets a part pass that did not pass before (R148, ``own_page``). A pass a person gives is confirmed on its review
screen, also the first of the two that the two-person check asks for: a card that is there only when the other person is
missing would tell so. An undo and an answer to a region never bring a pass back (``verdicts`` rules 4, 6 and 13); should
an undo leave one, its card is not made either. A reject, an undo that ends a pass and a sorting class keep their cards.
"""

import copy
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

from backend import release_gate
from backend.api.v2 import stored_values

from . import own_page, records_preparing
DECISIONS = {"review_inspection", "undo_inspection", "review_region", "confirm_line"}
UNAVAILABLE = "판정 대상이나 변경할 내용을 확인할 수 없습니다. 검사와 사진, 판정 내용을 확인한 뒤 다시 요청하십시오."
CHANGED = "판정이나 검사 기준이 바뀌어 적용하지 않았습니다. 최신 기록을 확인한 뒤 다시 요청하십시오."
CLAIMED = "다른 사람이 검토 중이므로 판정을 바꾸지 않았습니다. 검토가 끝난 뒤 최신 기록을 확인하십시오."
IMAGE = "판정할 사진과 검사 기록이 일치하는지 확인할 수 없습니다. 사진 원본과 최신 기록을 확인하십시오."
BLOCKED = "처리하지 못한 사진은 합격으로 확정할 수 없습니다. 원본을 확인한 뒤 다시 검사하십시오."
# The photo of such a line record is not proven to show its part, kept or not. Whoever checked the part records it.
UNPROVEN = "실물을 확인한 사람이 직접 기록해야 합니다."
PART_STATEMENT = "부품을 직접 확인했다는 기록은 도우미에서 남길 수 없습니다. 사진을 확인하고 확정하십시오."
# An approval here is the decision of the person who gives it, never a second person's confirmation.
# A second opinion of any kind, on a photo or a line record and by whoever, is given on the review screen.
SECOND = ("두 번째 확인은 검토 화면에서 사진을 직접 보고 하십시오. "
          "도우미는 두 번째 확인 대상 사진의 판정을 기록하지 않습니다.")
HIDDEN = OWN_SCREEN_ONLY = WAITING = SECOND
# On the card of every reject by somebody from whom first opinions are hidden (``access.plain_reader``), whether or not
# there is one: over a pass that waits, a reject is the second opinion and leaves the photo in re-check. The card says so
# of any photo, beside the same ``outcome`` as always, so that it tells nobody whether this one waits.
OVER_A_WAITING_PASS = "reviewIfPassWaits"
# On the card of an undo that takes back what this person said as the second one: "agreement" with the first decision, or
# their own "opinion" on a photo about which people disagree.
TAKES_BACK = "takesBack"
# Two people's opinions on the item differ. ``RETURNED``: it came back for that, which the review screen tells everybody.
# ``OPINIONS``: the verdict that keeps its weight and the other opinion, which it tells only a manager who is to settle it.
RETURNED = "returnedForDisagreement"
OPINIONS = "opinions"
# For whoever must not learn a first verdict: the same words for every line photo in re-check. A refusal of only
# those that wait for a second person would tell that the first person passed them.
RECHECK = ("두 사람 확인을 사용하는 프로젝트에서는 재검 중인 라인 사진의 판정을 도우미에서 기록하지 않습니다. "
           "라인 재검 화면에서 사진을 보고 직접 판정하십시오.")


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
    _require(body.keys() <= schema.model_fields.keys() and "seen" not in body)   # what a page alone can say
    # A pass is refused with its own sentence and the way to the photo (``own_page``), whatever version of the record the
    # request names or leaves out. So that is looked at only after it is known that this is none (``decision_preview``).
    passes = body.get({"review_inspection": "decision", "confirm_line": "verdict"}.get(name)) == "OK"
    given = {key: body.get(key) for key in ("revision", "policyRevision") if key in schema.model_fields} if passes else {}
    try:
        fields = schema.model_validate({**body, **dict.fromkeys(given), **({"revision": 0} if name == "confirm_line" and passes
                                                                           else {})}, strict=True).model_dump()
    except ValidationError:
        raise HTTPException(422, UNAVAILABLE) from None
    fields.update(given)
    if name == "confirm_line":
        if not passes:
            _number(fields["revision"])
    elif name == "review_inspection":
        _require(not fields["partChecked"] and not fields["note"], PART_STATEMENT)
        _text(fields["decision"])
        if fields["closureReason"]:
            _text(fields["closureReason"])
        if not passes:
            _require_version(fields)
    return fields


def _require_version(fields):
    if fields["override"] or fields["revision"] is not None or fields["policyRevision"] is not None:
        _number(fields["revision"])
        _hex(fields["policyRevision"], 64)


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


def _check_image(db, target, raw, view, root=None):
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
    if root is None:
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


def require_own_screen(name, args):
    """The card of a queue item names it in words. An opinion on it is given where the photo is shown."""
    body = args.get("body") if name == "review_action" else None
    if isinstance(body, dict) and body.get("action") in ("agree", "disagree", "decide"):
        raise HTTPException(409, OWN_SCREEN_ONLY)


def _snapshot(db, ident):
    row = db.execute("select body from mes.decisions where id=?", (ident,)).fetchone()
    return row[0] if row else None


def _digest(raw):
    return hashlib.sha256(raw.encode()).hexdigest() if raw else None


WORDS = {"합격": "OK", "불합격": "NG"}


def _line_after(db, item, target, actor, state, project, unreadable=False):
    """What the confirmation route would leave on a line record: ``(event, record)``, by its own rules, over a
    copy. Nothing is written."""
    from backend.api.v2 import carried, inspection, line_inference, review_claims

    after = copy.deepcopy(item)
    event = line_inference.line_action(after, actor, target["verdict"], percent=review_claims.percent(state),
                                       decision_id=target["decision_id"], unreadable=unreadable)
    carried.keep_line_base(after)
    carried.freeze_line(after)
    after.setdefault("overrideHistory", []).append(event)
    deleted = lambda: inspection.deleted_run_ids(state)  # noqa: E731 (read only when needed)
    carried.derive_line(db, after, deleted=deleted, task=(project or {}).get("task"))
    return event, after


def _two_opinions(view, state, user, settlement, standing, opinion):
    """What the review screen tells a manager who is asked to settle (``SettlePanel``). ``settlement``: reads it
    (``opinions.settlement_state``), asked only for a manager."""
    from backend.api.v2 import access

    if access.role(state, user) in ("admin", "manager") and (settlement() or {}).get("toSettle"):
        view[OPINIONS] = dict(standing=standing, opinion=opinion)


def _line_disagreement(item, state, user, view):
    """``view`` with the two opinions on a line record, by the fields the review queue reads (``_LINE_COLUMNS``)."""
    from backend.api.v2 import opinions, verdicts

    last = (item.get("overrideHistory") or [{}])[-1]
    if (item.get("reasons") or [None])[0] == verdicts.SETTLEMENT_OPEN:
        standing, opinion = "NG", "OK"
    elif last.get("event") == "disagreement":
        standing, opinion = (last.get("act") or {}).get("verdict") or last.get("previous"), last.get("opinion")
    else:
        return
    if standing in ("OK", "NG"):
        _two_opinions(view, state, user, lambda: opinions.settlement_state(opinions.reading(item, state)),
                      standing, opinion if opinion in ("OK", "NG") else None)


def _from_line(raw, target, user=None, db=None, state=None, project=None, blind=None):
    from backend.api.v2 import line_inference, line_revision, pass_stops, review_claims, verdicts

    item = stored_values.record(json.loads(raw)) if raw else {}
    _require(target["verdict"] != "OK" or not stored_values.marks(item), stored_values.MESSAGE)
    actor = (user or {}).get("username", "process-token")
    masked = blind if line_revision.open_to(item, actor) else None
    # Which line records a person can decide, and on what, is one rule, the confirmation route's. As there, a
    # kept photo that cannot be read any more is no photo to decide on (taking a decision back never looks).
    basis, unreadable = line_inference.confirmation_basis(item), False
    if db is not None and basis == "photo" and target["verdict"] is not None:
        basis, unreadable = line_inference.decision_basis(db, item)
    known = (basis is not None
             and item.get("project") == target["project_id"] and item.get("decisionId") == target["decision_id"])
    shown = basis == "photo" and not item.get("capture")   # a photo that is not proven to show the part decides nothing
    if known and target["verdict"] == "OK":
        # The same for every record and reader, so it tells nobody whether this one waits for a second person.
        raise own_page.line_pass(target["decision_id"], _text(item.get("name")), shown)
    # The statement that the part itself was checked is made on the review screen only.
    stated = target.get("partChecked") or target.get("note")
    _require(not (item.get("capture") and stated), UNPROVEN)
    _require(not (masked and item.get("verdict") == "재검"), RECHECK)
    _require(not stated, PART_STATEMENT)
    _require(known)
    history = item.get("overrideHistory")
    previous = item.get("humanVerdict")
    _require(isinstance(history, list) and previous in ("OK", "NG", None))
    current = target["revision"] == len(history)
    waiting = item.get("lineSecondCheck") if (item.get("lineSecondCheck") or {}).get("state") == "pending" else None
    if waiting:
        # One person's pass waits for a different person. Its author may reject it or take it back here.
        if waiting.get("first") != actor:
            raise HTTPException(409, WAITING)
        _require(current, CHANGED)
        previous = waiting.get("decision")
    else:
        _require(current and previous != target["verdict"], CHANGED)
    initial = {**WORDS, "재검": "REVIEW"}.get(item.get("initialVerdict", item.get("verdict")))
    _require(initial is not None)
    # The part's verdict now, as every other exit gives it. ``previous`` is a person's opinion, which a record need
    # not follow, and a pass that is held or waits for its second person is none (``pass_stops``).
    stops = pass_stops.Stops(project, state or {}, db) if db is not None and project is not None else None

    def now(record):
        return pass_stops.current(WORDS.get(record.get("verdict"), "REVIEW"), stops and stops.reason(record))

    recorded, outcome, waits = None, None, False
    undoing = target["verdict"] is None and previous is not None
    if undoing:
        # An undo does not always return to the first answer: the card shows what it leaves.
        initial = line_inference.after_undo(item, actor)
        # Nor is it always an undo: on someone else's decision it is recorded as a disagreement, and the card
        # says so before the person approves.
        recorded = line_inference.undo_records(item, actor)
    if stops:
        # An undo does not always leave what it names: the card shows what the record will be, with the facts the
        # route compares: what the record repeated and what people said of the picture.
        _, after = _line_after(db, item, target, actor, state or {}, project, unreadable)
        waits = (after.get("lineSecondCheck") or {}).get("state") == "pending"
        outcome = {"verdict": now(after), "secondCheck": "pending" if waits else None}
        if undoing:
            initial = outcome["verdict"]
            if initial == "OK" and now(item) != "OK":
                raise own_page.line_pass(target["decision_id"], _text(item.get("name")), shown)
    view = {"mode": "line", "photoName": _text(item.get("name")), "modelId": _text(item.get("modelId")),
            "recordedAt": _text(item.get("time")), "imageAvailable": basis == "photo",
            "revision": len(history), "previous": previous, "initial": initial, "standing": now(item),
            # What the review screen says of the part: which one it is, and what the line was told of it.
            "partId": _text(item["partId"]) if item.get("partId") else None,
            "lineAnswer": None if verdicts.first_answer_unknown(item) else "OK" if item.get("sourceDecisionChanged") else
            {**WORDS, "재검": "REVIEW"}.get(verdicts.line_base(item)["verdict"])}
    if state is not None:
        _line_disagreement(item, state, user, view)
    if view["standing"] == "REVIEW" and WORDS.get(item.get("verdict")) == "OK":
        view[pass_stops.RECORDED] = "OK"   # what was answered, beside what it is now
    if outcome is not None:
        view["outcome"] = outcome
    if recorded is not None:
        view["recordedAs"] = recorded
    if waits:
        view["waitsForSecond"] = True
    return view


def _inspection_after(db, project, state, target, recipe, spec, actor, *, decision=None, previous=None, revision=0):
    """What a decision or an undo (``decision`` None) would leave on an inspected photo: the recorded action, what
    stands after it, and whether that is a pass a second person still has to confirm. By the derivation, the
    comparison with a repeat's original and the setting that the change itself applies; nothing is written."""
    from datetime import datetime, timezone

    from backend.api.v2 import carried, inspection, review_claims, verdicts

    pid, jid, trial = target["pid"], target["jid"], bool(spec.get("trial"))
    at = datetime.now(timezone.utc).isoformat()
    history, event, meta, out = inspection.photo_action(
        db, project, jid, pid, recipe, trial, actor, decision=decision, closure_reason=None,
        previous=previous, revision=revision + 1, at=at)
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


def _agreement_back(db, state, target, view, actor, sorting):
    """Whether the undo takes back this person's own agreement, by the question the route asks
    (``review_queue.undo_agreement``). The photo's history does not hold an agreement. The card then says that the first
    decision stays and waits for a second person again."""
    from backend.api.v2 import review_claims, review_queue

    jid, pid = target["jid"], target["pid"]
    if view["previous"] is None or (own := review_queue.own_agreement(db, state, jid, pid, actor)) is None:
        return False
    left = dict(state, reviewResults={key: said for key, said in state["reviewResults"].items() if key != own})
    view.update(recordedAs="undo", initial=view["previous"], initialClass=sorting and not view["processingFailed"],
                reviewAfterUndo=bool(review_claims.unconfirmed_passes(db, left, jid, [pid])))
    view[TAKES_BACK] = "agreement"
    return True


def _refuse_pass(db, target, name, root):
    """The same words for every photo and reader, so they tell nobody whether this one waits for a second person. Only where
    the review screen takes no pass either (``require_readable``) its own reason is said instead of sending somebody there."""
    from backend.api.v2 import inspection

    if name != "review_inspection" or target["decision"] != "OK":
        return
    row = inspection.photo(db, target["pid"])
    recipe = inspection.photo_recipe(db, stored_values.run_spec(db), target["pid"])
    if recipe.get("mode") != "sorting" and not inspection.failed(row):
        inspection.require_readable(db, root, target["pid"])
        raise own_page.photo_pass(target["jid"], target["pid"], _text(row["name"]))


def _model_opinion(row, evidence, recipe):
    """Only facts the review screen uses. LineReview asks for an independent decision."""
    from backend.api.v2 import field_evidence, inspection

    shown = inspection.checked_result(row, evidence)
    if (field_evidence.audited(shown) or inspection.failed(shown)
            or shown.get("reason") == "legacy_model_inputs"):
        return {}
    facts = {key: shown[key] for key in ("verdict", "prediction", "confidence", "score", "threshold",
                                         "passThreshold", "failThreshold") if shown.get(key) is not None}
    for key in ("boxes", "regions", "candidates"):
        if isinstance(shown.get(key), list):
            facts[key] = len(shown[key])
    facts.update(task=recipe.get("task"), normal=(recipe.get("policy") or {}).get("normalLabel"))
    return {"modelOpinion": facts}


def _from_inspection(db, target, name, project=None, user=None, state=None, plain=None, reader=None, root=None):
    """``plain``: this account, when somebody's pass waits for the second person and they are not told so
    (``access.plain_reader``): an ordinary re-check for them. The card and every refusal are then made from the photo as
    it is shown to them; the route records the decision as their second opinion (``review_queue.second_in_review``).
    ``reader``: this account, whatever the photo is, when first opinions are hidden from it."""
    from backend.api.v2 import decision_records, inspection, pass_stops, review_claims
    from backend.api.v2.decision_reasons import SOURCE_WAITING
    from backend.api.v2.errors import ApiV2Error

    pid, jid = target["pid"], target["jid"]
    row = inspection.photo(db, pid)
    evidence = inspection.carry.read(db, pid) or {}
    revision = inspection.decision_revision(db, row)
    spec = stored_values.run_spec(db)
    policy = inspection.policy_revision(jid, spec, db)
    actor = (user or {}).get("username", "process-token")
    # An older photo from a live input can belong to a different model.
    recipe = inspection.photo_recipe(db, spec, pid)
    stored_values.apply_photo(row, recipe)
    _require(target.get("decision") != "OK" or row.get("reason") != stored_values.UNREADABLE, stored_values.MESSAGE)
    if reader and spec.get("mode") != "sorting":   # as the photo gives it (R195)
        revision = review_claims.told_numbers(db, state or {}, jid, reader, {pid: row["decision"]}).get(pid, revision)
    if plain:
        row = dict(row, verdict="REVIEW", decision=None, reviewer=None, reviewedAt=None)
        evidence = dict(evidence, regions=decision_records.unanswered_regions(evidence.get("regions"), plain))
    if reader and evidence.get("needsReview") and evidence.get("returnedFor") == SOURCE_WAITING:
        # As the photo is shown to them (``decision_reasons.neutral_rows``).
        row = dict(row, verdict="REVIEW")
        evidence = dict(evidence, needsReview=False, blockOnUndo=False, returnedFor=None, saidPass=None)
    previous = row.get("decision")
    failed = inspection.failed(row)
    sorting = recipe.get("mode") == "sorting"
    initial = row.get("verdict")
    class_prediction = sorting and initial is None
    if class_prediction:
        initial = _text(row.get("prediction"))
    _require(recipe.get("mode") in ("sorting", "inspection"))
    if name != "review_inspection" or target["decision"] != "NG" and not sorting:
        # No card for what the route refuses (``change_decision``): the tool answers with its reason.
        inspection.require_readable(db, root or Path(jid), pid)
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
    view.update(_model_opinion(row, evidence, recipe))
    if state is not None:
        if inspection.came_back(row, evidence, revision, jid, state.get("reviewResults", {})):
            view[RETURNED] = True
        if revision > 1 and not sorting:
            _two_opinions(view, state, user, lambda: inspection.settlement_of(db, state, jid, spec, pid)[2],
                          *((evidence["disputedDecision"], evidence.get("disputedOpinion"))
                            if evidence.get("needsReview") and evidence.get("disputedDecision")
                            else (previous or "NG", "OK")))   # as ``ReviewMode`` names them
    # Said to be a pass, but none now: it waits for its second person or is stopped, as every other exit says.
    said_pass = not sorting and not failed and not view["needsReview"] and (previous or initial) == "OK"
    held = said_pass and project is not None and bool(
        review_claims.unconfirmed_passes(db, state or {}, jid, [pid])
        or inspection.stopped_passes(db, project, jid, spec, [pid], db))
    if name == "review_region":
        # A region confirmed as a defect is a defect opinion on the photo and ends its pass (``verdicts`` rule 13).
        # Any other region answer leaves the photo's verdict as it is.
        view["region"] = dict(_region(row, evidence, target),
                              endsPass=target["decision"] == "confirm" and said_pass and not held)
        return view
    if target["revision"] is not None:
        _require(revision == target["revision"] and target["policyRevision"] == policy, CHANGED)
    if name == "undo_inspection":
        _require(previous is not None or project is not None and not plain, CHANGED)
        if project is not None and _agreement_back(db, state or {}, target, view, actor, sorting):
            return view
        if project is not None:
            # An undo does not always return to the model's verdict: the card shows what it leaves, by the
            # rule the undo itself applies.
            try:
                meta, out, waits = _inspection_after(
                    db, project, state or {}, target, recipe, spec, actor, previous=previous, revision=revision)
            except ApiV2Error as error:
                _require(previous is not None or error.code != "no_decision", CHANGED)
                raise
            if previous is None:
                # No decision stands because people disagree: only what this person said themselves is taken back.
                view[TAKES_BACK] = "opinion"
            # On someone else's decision the undo is recorded as a disagreement: the card says so.
            view["recordedAs"] = "disagreement" if meta["kind"] == inspection.verdicts.DISAGREE else "undo"
            if out["needsReview"]:
                view["reviewAfterUndo"] = True
            elif waits:
                # The pass comes back and waits for its second person: the photo is a re-check until then.
                view.update(reviewAfterUndo=True, waitsForSecond=True)
            else:
                if out["decision"] is not None and not failed:
                    view.update(initial=out["decision"], initialClass=sorting)
                view["reviewAfterUndo"] = False
                if not sorting and not failed and view["initial"] == "OK" and (held or not said_pass):
                    raise own_page.photo_pass(jid, pid, view["photoName"])
        return view

    if held:
        # The card shows the verdict of now, as every other exit does, and what was said at the time beside it.
        now = pass_stops.put(dict(previous=previous, initial=initial), True, ("previous", "initial"))
        view.update(now)
        initial = now["initial"]
    decision = target["decision"]
    if failed:
        _require(decision == "NG" and not target["override"], BLOCKED)
        raise own_page.closing(jid, pid, view["photoName"])
    _require(not target["closureReason"] and decision in (recipe["classes"] if sorting else ("NG",)))
    if not target["override"] and not (view["needsReview"] or view["inherited"]):
        _require(not class_prediction and initial == "REVIEW" and previous is None, CHANGED)
    if project is not None:
        _, out, _ = _inspection_after(
            db, project, state or {}, target, recipe, spec, actor, decision=decision, previous=previous, revision=revision)
        after = "REVIEW" if out["needsReview"] or out["decision"] is None else out["decision"]
        view["outcome"] = {"verdict": after, "secondCheck": None}
        if reader and decision == "NG" and not sorting:
            view[OVER_A_WAITING_PASS] = True
    return view


def is_pass(name, target):
    """Whether approving lets the part go on. A sorting class does, like a pass."""
    if name == "confirm_line":
        return target["verdict"] == "OK"
    return name == "review_inspection" and (
        target["decision"] == "OK" or target["review"]["mode"] == "sorting")


def _refuse_second_opinion(db, state, target, person):
    """Nothing is recorded here on a photo that waits for its second person, except by the one who decided it first.
    One answer for every such photo and every tool, so it tells nothing about the first decision. Asked for readers
    who are told that the photo waits."""
    from backend.api.v2 import review_claims

    if any(outcome == "pending" for _, outcome in review_claims.inspection_check_outcomes(
            db, state, target["jid"], [target["pid"]], exclude_actor=person)):
        raise HTTPException(409, HIDDEN)


def standing(name, saved):
    """What the route answered that the record is now, which need not be the opinion that was given."""
    if name == "confirm_line":
        return {"standing": WORDS.get(saved.get("verdict"), "REVIEW")}
    decision = saved.get("decision") or saved.get("verdict")
    verdict = "REVIEW" if saved.get("needsReview") or not decision else decision
    # A sorting class is the project's own word. It is not handed to the provider.
    return {"standing": verdict} if verdict in ("OK", "NG", "REVIEW") else {}


def _identifier(name, target):
    return target["decision_id"] if name == "confirm_line" else f"{target['jid']}-{target['pid']}"


def claimed_by_other(state, name, target, owner):
    """The rule of ``access.enforce``: whoever took the photo or the line record in the queue decides it."""
    from backend.api.v2 import review_claims

    keys = ["line"] if name == "confirm_line" else ["inspection", "blocked"]
    return any(review_claims.active_claim(state, f"{key}/{_identifier(name, target)}").get("owner") not in (None, owner)
               for key in keys)


def decision_preview(core, user, name, target):
    """Read the human-only context in one snapshot. Nothing here starts a stopped worker."""
    from backend.api.v2 import access, decision_records, inspection, line_inference, pass_releases, pass_stops, read_form, review_claims, store
    from backend.api.v2.errors import ApiV2Error

    if name == "confirm_line" and not release_gate.line():
        # The route refuses it as well. A card would ask a person for a decision that nothing can store.
        raise HTTPException(403, release_gate.LINE_MESSAGE)
    request = Request({"type": "http", "app": core, "state": {"team_actor": user}})
    project = core.state.context_registry.local_project(target["project_id"], request)
    _require(store.is_v2_project(Path(project["project_dir"])))
    directory = store.v2_dir(project)
    try:
        from backend.api.v2 import carried
        carried.require_ready(project)  # as every route of the project: not during the check after an upgrade
        # The photo of a line record is read before the lock that every answer to the line takes.
        look = line_inference.looked_at(project, target["decision_id"]) if name == "confirm_line" else nullcontext()
        many = pass_releases.many(project)   # before the lock as well
        # Read as a card whoever calls this: an older record is brought to its current shape in a private copy.
        with read_form.collecting(), look, store.project_lock(project):
            state = store.metadata(project)[0]
            access.require_action(access.role(state, user), "inspect")
            owner = (user or {}).get("username", "process-token")
            if name != "confirm_line" and target["jid"] in inspection.deleted_run_ids(state):
                from .operation_preview import DELETED
                raise HTTPException(422, DELETED)
            if claimed_by_other(state, name, target, owner):
                raise HTTPException(409, CLAIMED)
            ident, second = _identifier(name, target), False
            if name == "confirm_line":
                with decision_records.connection(directory) as db:
                    raw = _snapshot(db, ident)
                    view = _from_line(raw, target, user, db, state, project,
                                      access.second_person_reader(project, state, user))
                    _check_image(db, target, raw, view)
            else:
                root = inspection.receipt(project, target["jid"])
                with inspection.connection(root) as db:
                    decision_records.attach(db, directory)
                    db.execute("begin")
                    _refuse_pass(db, target, name, root)
                    if name == "review_inspection":
                        _require_version(target)
                    plain = access.plain_reader(state, user)
                    waits = (plain and stored_values.run_spec(db).get("mode") != "sorting"
                             and bool(review_claims.hidden_checks(db, state, target["jid"], plain, [target["pid"]])))
                    # A waiting pass is a re-check like any other for this person: a refusal would tell them that
                    # somebody was first. A reject that waits is one for everybody, and is answered in the second check.
                    unseen = waits and inspection.photo(db, target["pid"])["decision"] == "OK"
                    hidden = waits and not unseen
                    if not waits:
                        # Whoever is told that the photo waits confirms it on the review screen.
                        _refuse_second_opinion(db, state, target, owner)
                    elif hidden and name == "review_region":
                        # Also the refusal of an unchanged answer would tell what the first person said.
                        raise HTTPException(409, HIDDEN)
                    view = _from_inspection(db, target, name, project, user, state, plain if unseen else None, plain, root)
                    raw = _snapshot(db, ident)
                    if hidden:
                        # The card shows the verdict every reader gets, not who said it. It is not offered (``Runtime``).
                        view["blind"] = True
                        view.pop(pass_stops.RECORDED, None)
                    _check_image(db, target, raw, view, root)
                    second = unseen and inspection.decision_revision(db, dict(id=target["pid"]))
            if not view.get("blind"):   # that one is not offered at all
                if many:
                    raise own_page.releases(name, target, many=True)
                _refuse_release(core, project, user, state, name, target, view, second)
    except (ValueError, TypeError, KeyError, IndexError, OverflowError):
        raise HTTPException(422, UNAVAILABLE) from None
    except ApiV2Error as exc:
        records_preparing.refused(exc.status, exc.code)
        if exc.status == 404:
            raise HTTPException(422, UNAVAILABLE) from None
        raise HTTPException(exc.status, exc.message) from None
    return {"review": view, "recordDigest": _digest(raw)}


def _refuse_release(core, project, user, state, name, target, view, second):
    """No card for an act after which any other photo or line record counts as passed and does not now. The route itself
    is asked (``pass_releases.asking``) and stores nothing; it asks again when it stores the approved act. ``second``: the
    photo's own number, where the route would record the decision as this person's second opinion
    (``review_queue.second_in_review``)."""
    from backend.api.v2 import access, inspection, line_inference, pass_releases, read_form
    from backend.api.v2.errors import ApiV2Error

    request = Request({"type": "http", "app": core, "path_params": dict(project_id=target["project_id"]), "headers": [],
                       "state": dict({"team_actor": user} if user else {}, scoped_project=project,
                                     plain_reader=access.plain_reader(state, user),
                                     inspection_archives=state.get("archivedInspections", {}))})
    place = target["project_id"], target.get("jid"), target.get("pid")
    try:
        with pass_releases.asking() as question:
            if name == "confirm_line":
                line_inference.confirm_line(target["project_id"], target["decision_id"], line_inference.LineConfirmation(
                    revision=target["revision"], verdict=target["verdict"]), request)
            elif name == "review_region":
                inspection.review_region(*place, target["index"], request, inspection.RegionDecision(
                    decision=target["decision"], evidenceHash=target["evidenceHash"]))
            elif name == "undo_inspection":
                inspection.undo_inspection(*place, request, target["revision"], target["policyRevision"], view["recordedAs"])
            elif second:
                inspection.change_decision(request, *place, None, second, None, override=True, disagreement=True,
                                           opinion=target["decision"])
            else:
                inspection.change_decision(request, *place, target["decision"], view["revision"], view["policyRevision"],
                                           target["override"])
    except ApiV2Error as exc:
        if exc.code in (pass_releases.UNSURE, pass_releases.MANY):
            raise own_page.releases(name, target, many=exc.code == pass_releases.MANY) from None
        if exc.status >= 500 or exc.code == read_form.refused().code:
            raise
        return   # The route refuses the act as it is asked for. It asks this again before it would store it.
    if question.found and question.found["total"]:
        raise own_page.releases(name, target, question.found)


def rules_now(core, user, name, target):
    """The revision of the project's rules as they are now, for the caller's approval scope, and whether somebody else
    has taken the item. Nothing is written."""
    from backend.api.v2 import approval_revision, photo_pages

    request = Request({"type": "http", "app": core, "state": {"team_actor": user}})
    project = core.state.context_registry.local_project(target["project_id"], request)
    with photo_pages.preview_connection(project) as db:
        state = photo_pages.metadata(db)[0]
    return approval_revision.revision(state), claimed_by_other(
        state, name, target, (user or {}).get("username", "process-token"))


@contextmanager
def guard_save(name, target, options, approved=None, current=None):
    """A region hash identifies the geometry only. Bind the outbox write to the previous human decision too.

    ``approved`` is the project revision of the card and ``current(name, target)`` reads it again, with who has taken the
    item. The decision routes hold the project lock from before this check until their commit, so no setting can change
    and nobody can take the item between the two."""
    if name not in DECISIONS:
        yield
        return
    from backend.api.v2 import decision_records, inspection
    from backend.api.v2.errors import ApiV2Error

    view = target["review"]
    if name == "review_inspection":
        # The route also accepts an initial decision without a revision. Do not leave a gap from 0 to 1.
        options["json"] = {**options["json"], "revision": view["revision"], "policyRevision": view["policyRevision"]}
    ident = _identifier(name, target)

    def check(db, item):
        if item["decisionId"] != ident or item.get("project") != target["project_id"]:
            raise ApiV2Error(412, "revision_changed", CHANGED)
        rules, claimed = current(name, target)
        if claimed:
            raise ApiV2Error(412, "claimed", CLAIMED)
        if not approved or rules != approved:
            raise ApiV2Error(412, "revision_changed", CHANGED)
        raw = _snapshot(db, ident)
        if _digest(raw) != target["recordDigest"]:
            raise ApiV2Error(412, "revision_changed", CHANGED)
        if name == "review_region":
            spec = stored_values.run_spec(db)
            if inspection.policy_revision(target["jid"], spec, db) != view["policyRevision"]:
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
