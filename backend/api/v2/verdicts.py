"""What stands on an inspected photo or a line record: one derivation from its whole history.

The state of an inspected photo and of a line record (pass, reject, review; who decided; whether a repeated
decision still stands) is a pure function of its full decision history and the current facts. Every action
appends to that history and the state is derived again by ``fold``, through ``photo`` or ``line``. An undo
marks one earlier action as undone; nothing is ever restored from a saved earlier state. The decision route,
the line confirmation, the return of a repeat whose original changed, a resend from the line, and the reading
of the inspections after a start, a restore or an upgrade all call these functions and store what they return.

Kinds of action (``kind``):

- ``decide``: a person's decision (``verdict``). A line pass that the two-person confirmation selected is
  ``pending`` until a different person agrees.
- ``agree``: a different person confirms a pending pass (line records).
- ``disagree``: a person disputes the decision that stands (``verdict`` names it). A second person's other
  opinion (``via="second"``), an undo pressed on someone else's decision (``via="undo"``) and a pass given
  while someone else's reject stands (``via="decide"``, ``opinion`` is the pass) are all recorded so.
- ``settle``: a manager settles a disagreement with a decision (``verdict``) and a written ``reason``.
- ``undo``: a person takes back one of their own actions (``target``, its revision).
- ``return``: the server takes back a repeated decision whose original no longer stands (``reason``).
- ``carried``: the history entry of a repeated decision itself (part of the automatic first result).
- ``legacy``: an entry written by an earlier version whose meaning cannot be recovered. What that version
  stored after it (``state``) stands, never as a pass.

The rules (a defective part is never passed; more review is acceptable):

1. A person can undo only their own action (a decision, an agreement, a disagreement, a settlement). An undo
   marks exactly that action undone.
2. A reject keeps the item out of pass until its own author undoes or changes it, or until a manager settles
   it (``settle``: an explicit action with a written reason, kept in the history). A pass by anyone else,
   with or without override, is a disagreement with that reject: the item waits for a person, with both
   decisions shown. A disagreement with a pass is such a word against passing as well (``objections``).
   Otherwise what stands is the latest action that is not undone; when it is undone the earlier one stands
   again, because it was never undone itself.
3. A disagreement leaves the item waiting for a person, and the disputed decision keeps its weight. It never
   ends the history: when a later settlement is undone, the dispute stands again.
4. After any person's action the item never falls back to the model's automatic pass.
5. A repeated decision stands only while its original stands. Once the server took it back, no decision made
   before that moment counts as a pass (a reject made before it stays a reject).
6. A pass that an undo brings back is not a pass when, at that moment, a reject, a dispute or a pass waiting
   for its second person stood on the same picture anywhere (``held``, recorded with the undo), when the
   photo's model result was withdrawn, or when the pass was read from an earlier version's history
   (``unverified``: it may have been a repeat).
7. An agreement counts only when both people can be identified (each account name is present and not empty)
   and it comes from a different person than the decision it confirms (``two_people``); otherwise the decision
   still waits for its second person.
8. On a line record, a pass that an undo brings back is not a pass when, at that moment, rule 6 holds against
   it, or the record was drawn for the two-person check (now or by an earlier decision) and nobody else agreed
   with that pass (``held`` with ``kind="second_check"``, recorded with the undo): the record waits for a person.
"""
from __future__ import annotations

DECIDE, AGREE, DISAGREE, UNDO, RETURN, CARRIED, LEGACY = "decide", "agree", "disagree", "undo", "return", "carried", "legacy"
SETTLE = "settle"
PERSON = (DECIDE, AGREE, DISAGREE, UNDO, LEGACY, SETTLE)
OWN = (DECIDE, AGREE, DISAGREE, SETTLE)   # the actions a person can take back
CONFLICT = "conflicting_decisions"
CAPTURE_UNPROVEN = "capture_unproven"
# What ``unproven`` and ``passed_unproven`` read, for a caller that takes only parts of the stored records.
UNPROVEN_FIELDS = "'source',json_extract(body,'$.source'),'capture',json_extract(body,'$.capture')"
SOURCE_CHANGED = "source_decision_changed"
SECOND_CHECK_PENDING = "second_check_pending"
BLOCKED = "REVIEW"               # line reason: a person's decision was taken back and none is left
UNDONE = "decision_undone"       # photo: the same, never the automatic result again (rule 4)
LEGACY_HELD = "legacy_history"   # an earlier version's history that cannot be read as actions, held for a person
LABEL = {"OK": "합격", "NG": "불합격", "REVIEW": "재검"}
WORD = {value: key for key, value in LABEL.items()}


def two_people(first, second):
    """Rule 7: two account names, each present and not empty, that differ."""
    return (isinstance(first, str) and isinstance(second, str) and bool(first.strip()) and bool(second.strip())
            and first.strip() != second.strip())


def rejects(event):
    """A reject that weighs (a sorting class called NG is a name, not a reject)."""
    return bool(event) and event.get("verdict") == "NG" and not event.get("sorting")


def passes(event):
    """Any decision that is not a reject lets the part go on (a pass, or a sorting class)."""
    return bool(event) and event.get("verdict") is not None and not rejects(event)


def objects(event):
    """A person's word against passing the item (rule 2): their reject, their disagreement with a pass, or a
    reject an earlier version left."""
    kind = event["kind"]
    if kind in (DECIDE, SETTLE):
        return rejects(event)
    if kind == DISAGREE:
        # A pass given while someone else's word against passing stands is recorded as a disagreement with that
        # word (``via="decide"``; its ``verdict`` names what that word kept standing, which is a pass when the
        # word was itself a disagreement with a pass). It is that person's pass, never a word against passing.
        return (event.get("via") != "decide" and event.get("verdict") is not None and passes(event)
                and not event.get("sorting"))
    if kind == LEGACY:
        state = event.get("state") or {}
        return ((state.get("decision") == "NG" and not state.get("sorting"))
                or state.get("humanVerdict") == "NG" or state.get("verdict") == "불합격")
    return False


def fold(events):
    """What stands after ``events`` (in order). Pure: the same history always gives the same answer.

    Returns a dict:

    ``kind``: ``decided``, ``pending``, ``disputed``, ``returned``, ``legacy`` or None (nothing but the
    automatic result); ``decision``: the decision event that stands (decided, pending); ``agreed``: the agree
    event that confirmed it; ``by``: the disagree, return or legacy event the state rests on; ``top``: the
    live action an undo would take back (the agreement when there is one, else the decision);
    ``human``: a person acted at any time (an undone action counts); ``rejected``: a person rejected at any
    time; ``restored``: the decision that stands was brought back by an undo; ``held``: what that undo found
    standing against a pass on the same picture; ``returned``: the latest return event, if any; ``seq``: the
    order number of the latest action that has one.
    """
    by_rev, live, undone = {}, [], set()
    human = rejected = False
    seq = None
    for event in events:
        kind = event["kind"]
        by_rev[event["rev"]] = event
        if event.get("seq") is not None:
            seq = event["seq"]
        if kind in PERSON:
            human = True
        if kind == DECIDE and rejects(event):
            rejected = True
        if kind == UNDO:
            target = by_rev.get(event.get("target"))
            if (target is not None and target["rev"] not in undone and target["kind"] in OWN
                    and target.get("actor") == event.get("actor") and target in live):
                undone.add(target["rev"])
                live.remove(target)
            continue
        if kind == LEGACY:
            live = [event]   # what the earlier version left stands as stored; nothing before it is reopened
            continue
        if kind == CARRIED:
            continue
        live.append(event)
    current = dict(kind=None, decision=None, agreed=None, by=None, returned=None, over=None)
    objections = {}   # rule 2: each person's word against passing that stands, by person
    for event in live:
        kind = event["kind"]
        actor = event.get("actor")
        if kind == DECIDE:
            objections.pop(actor, None)   # a person's later decision replaces their own earlier word
            if passes(event) and objections:
                # Someone else's reject stands: this pass is a disagreement with it (an earlier version
                # recorded it as a decision). The item waits for a person.
                blocking = list(objections.values())[-1]
                current = dict(current, kind="disputed", decision=None, agreed=None, by=dict(
                    event, kind=DISAGREE, via="decide", opinion=event.get("verdict"), verdict=objected(blocking),
                    sorting=False, target=blocking["rev"]))
                continue
            if objects(event):
                objections[actor] = event
            current = dict(current, kind="pending" if event.get("pending") else "decided", decision=event,
                           agreed=None, by=None)
        elif kind == AGREE:
            decision = current["decision"]
            if (current["kind"] == "pending" and event.get("target") in (None, decision["rev"])
                    and two_people(decision.get("actor"), actor)):   # rule 7
                current = dict(current, kind="decided", agreed=event)
        elif kind == DISAGREE:
            if event.get("via") == "decide":
                objections.pop(actor, None)   # the person says pass now
            if objects(event):
                objections[actor] = event
            current = dict(current, kind="disputed", by=event)
        elif kind == SETTLE:
            objections = {actor: event} if objects(event) else {}
            current = dict(current, kind="decided", decision=event, agreed=None, by=None)
        elif kind == RETURN:
            current["returned"] = event
            if not (current["kind"] == "decided" and rejects(current["decision"])):
                # Rule 5: whatever was decided before is no pass any more; a standing reject stays one.
                over = (current["decision"], current["agreed"]) if current["kind"] == "decided" else None
                current = dict(current, kind="returned", decision=None, agreed=None, by=event, over=over)
        elif kind == LEGACY:
            state = event.get("state") or {}
            objections = {state.get("reviewer") or actor: event} if objects(event) else {}
            current = dict(current, kind="legacy", decision=None, agreed=None, by=event)
    top = None
    if current["kind"] in ("decided", "pending"):
        top = current["agreed"] or current["decision"]
    anchor = top["rev"] if top else None
    later = [event for event in events if anchor is not None and event["kind"] == UNDO and event["rev"] > anchor]
    restored = bool(later)
    held = later[-1].get("held") if later else None
    return dict(current, top=top, human=human, rejected=rejected, restored=restored, held=held, seq=seq,
                undone=undone, objections=objections)


def objected(event):
    """The decision an objection (``objects``) keeps standing: a reject, or the pass it disputes."""
    if event["kind"] == DISAGREE:
        return event.get("verdict")
    return "NG"


def undo_action(standing, user):
    """What pressing undo appends, or None when nothing a person decided stands (nothing to take back).

    Returns ``(kind, target)``: an ``undo`` of the user's own action that stands (their decision, agreement or
    settlement, or the disagreement the item waits on), or a ``disagree`` with someone else's (rule 1).
    ``target`` is the revision of the action the undo is about."""
    top = standing["top"]
    if top is None:
        by = standing["by"]
        if standing["kind"] == "disputed":
            if by is not None and by.get("actor") == user:
                return UNDO, by["rev"]
            own = standing["objections"].get(user)
            if own is not None and own["kind"] in OWN:
                return UNDO, own["rev"]   # the person takes back their own reject that is disputed
        return None
    if top.get("actor") == user:
        return UNDO, top["rev"]
    return DISAGREE, top["rev"]


def decide_action(standing, user, verdict, sorting=False):
    """What a person's decision appends (rule 2): ``(DECIDE, None, None)``, or ``(DISAGREE, target,
    disputed)`` when it is a pass and someone else's word against passing stands (``target`` is that word,
    ``disputed`` the decision it keeps standing)."""
    others = [event for actor, event in standing["objections"].items() if actor != user]
    if others and passes(dict(verdict=verdict, sorting=sorting)):
        return DISAGREE, others[-1]["rev"], objected(others[-1])
    return DECIDE, None, None


def unsettled(standing):
    """A disagreement stands that a manager may settle (``settle``). A reject nobody disputes is no
    disagreement: a manager who would pass it records their pass, which is one, and then settles it."""
    return standing["kind"] == "disputed"


def against_pass(word):
    """Rule 6: does what people say about the same picture elsewhere (``carried.standing``) stand against a
    pass here? A reject, a disagreement or a pass that waits for its second person (``conflict``), and also
    a reject made on the same evidence (``carry`` of an NG). The one test for an undo that brings a pass
    back on an inspected photo, a line answer sent again, and a new line pass at the moment it is recorded."""
    return word["kind"] in ("reject", "conflict") or word["decision"] == "NG"


# ------------------------------------------------------------------ inspected photos

PHOTO_FIELDS = ("decision", "reviewer", "reviewedAt")
DETAIL_FIELDS = ("needsReview", "blockOnUndo", "returnedFor", "previousDecision", "disagreedRevision",
                 "disputedDecision", "disputedOpinion", "sourceRun", "sourcePhotoId", "sourceSorting", "decisionSeq",
                 "legacyHeld")


def photo(base, events, facts):
    """What stands on one inspected photo.

    ``base``: the photo before any person acted (``known`` False when an earlier version left no record of
    it): ``verdict`` (the model's), ``decision``/``reviewer``/``reviewedAt`` and ``source`` (a repeated
    decision), ``needsReview``, ``blockOnUndo``, ``previousDecision``, ``returnedFor``.
    ``facts``: ``withdrawn`` (the model result was withdrawn: an unusable input or model), ``hold`` (such a
    withdrawal waits for a person), ``seq`` (the order number stored by an earlier version).

    Returns the photo's columns (``decision``, ``reviewer``, ``reviewedAt``) and the derived fields of its
    evidence (``DETAIL_FIELDS``); ``disputedDecision`` is the decision that keeps its weight in a dispute,
    with ``disputedSorting``; ``sorting`` says whether the standing decision is a sorting class."""
    standing = fold(events)
    kind = standing["kind"]
    out = dict(decision=None, reviewer=None, reviewedAt=None, needsReview=False, blockOnUndo=False,
               returnedFor=None, previousDecision=base.get("previousDecision"), disagreedRevision=None,
               disputedDecision=None, disputedOpinion=None, disputedSorting=False, sourceRun=None, sourcePhotoId=None,
               sourceSorting=None, decisionSeq=standing["seq"] if standing["seq"] is not None else facts.get("seq"),
               legacyHeld=False, sorting=False, confirms=None)

    def hold(reason=None, previous=None):
        out.update(needsReview=True, blockOnUndo=True)
        if reason is not None:
            out["returnedFor"] = reason
        if previous is not None:
            out["previousDecision"] = previous

    if kind == "decided":
        event = standing["decision"]
        out["sorting"] = bool(event.get("sorting"))
        if facts.get("hold") and not rejects(event):
            # A withdrawal of the model result came after this decision: the photo waits for a person, the
            # decision itself is left as it was (an earlier version's hold).
            out.update(decision=event["verdict"], reviewer=event.get("actor"), reviewedAt=event.get("at"))
            hold()
        elif standing["restored"] and passes(event) and (standing["held"] or facts.get("withdrawn") or event.get("unverified")):
            held = standing["held"]
            # What stood against the pass is named when it was an inspected photo (a line record has no
            # inspection to show).
            hold(CONFLICT if held else None, held if (held or {}).get("sourceRun") else None)
        else:
            # ``confirms``: the person confirmed the pass this photo repeated; it follows that original too.
            out.update(decision=event["verdict"], reviewer=event.get("actor"), reviewedAt=event.get("at"),
                       confirms=event.get("confirms") or None)
    elif kind == "disputed":
        event = standing["by"]
        hold()
        out.update(disagreedRevision=event["rev"], disputedDecision=event.get("verdict"),
                   disputedOpinion=event.get("opinion"), disputedSorting=bool(event.get("sorting")))
    elif kind == "returned":
        event = standing["by"]
        hold(event.get("reason") or SOURCE_CHANGED, event.get("previous"))
    elif kind == "legacy":
        _legacy_photo(out, standing["by"].get("state") or {}, base)
    elif not standing["human"]:
        _base_photo(out, base, facts)
    elif not base.get("known"):
        # An earlier version did not record the photo before people acted on it: no automatic result to
        # return to. It waits for a person.
        hold(LEGACY_HELD)
        out["legacyHeld"] = True
    elif base.get("source") and standing["returned"] is None:
        # The repeated decision of the automatic result stands again (rule 5 is applied by the caller, which
        # compares it with its original before it is kept).
        _base_photo(out, base, facts)
    elif base.get("verdict") == "OK" or (base.get("verdict") == "NG" and standing["rejected"]) or facts.get("withdrawn"):
        hold(UNDONE)   # rule 4: never the model's automatic pass again (nor its reject, once a person rejected)
    else:
        out.update(needsReview=bool(base.get("needsReview")), blockOnUndo=bool(base.get("blockOnUndo")),
                   returnedFor=base.get("returnedFor") if base.get("needsReview") else None)
    return out


def _base_photo(out, base, facts):
    source = base.get("source") or {}
    out.update(decision=base.get("decision"), reviewer=base.get("reviewer"), reviewedAt=base.get("reviewedAt"),
               sorting=bool(base.get("sorting")) and base.get("decision") is not None,
               needsReview=bool(base.get("needsReview")), blockOnUndo=bool(base.get("blockOnUndo")),
               returnedFor=base.get("returnedFor"), sourceRun=source.get("sourceRun"),
               sourcePhotoId=source.get("sourcePhotoId"), sourceSorting=source.get("sourceSorting"))
    if facts.get("hold") or (facts.get("withdrawn") and not (base.get("decision") == "NG" and not source)):
        out.update(needsReview=True, blockOnUndo=True)


def _legacy_photo(out, state, base):
    """What an earlier version stored after an entry this version cannot read: it stands, never as a pass."""
    out.update({key: state.get(key) for key in PHOTO_FIELDS})
    for key in ("needsReview", "blockOnUndo", "returnedFor", "previousDecision", "disagreedRevision",
                "disputedDecision", "sourceRun", "sourcePhotoId", "sourceSorting"):
        if key in state:
            out[key] = state[key]
    out["needsReview"], out["blockOnUndo"] = bool(out.get("needsReview")), bool(out.get("blockOnUndo"))
    out["disputedSorting"] = bool(state.get("disputedSorting"))
    out["sorting"] = bool(state.get("sorting"))
    decided_pass = out["decision"] is not None and not (out["decision"] == "NG" and not out["sorting"])
    automatic_pass = out["decision"] is None and state.get("verdict") == "OK"
    if not out["needsReview"] and (decided_pass or automatic_pass):
        out.update(decision=None, reviewer=None, reviewedAt=None, sourceRun=None, sourcePhotoId=None,
                   sourceSorting=None, needsReview=True, blockOnUndo=True, returnedFor=LEGACY_HELD, legacyHeld=True)


# ------------------------------------------------------------------ line records

def line_events(item):
    """The line record's history as actions. Entries of earlier versions are read as what they were when
    that is certain; an undo or disagreement entry that cannot be read so ends in a ``legacy`` action that
    keeps what was stored (``legacyState``)."""
    history = item.get("overrideHistory") or []
    events = []
    barrier = item.get("legacyState")
    for index, entry in enumerate(history):
        readable = isinstance(entry, dict)
        rev = entry.get("revision") if readable and type(entry.get("revision")) is int else index + 1
        event = dict(rev=rev, actor=entry.get("actor") if readable else None,
                     at=entry.get("at") if readable else None, seq=None)
        if barrier and index + 1 == barrier.get("revision"):
            events.append(dict(event, kind=LEGACY, state=barrier.get("state") or {}))
            continue
        if not readable:
            # An entry that cannot be read at all: what it did is unknown, so the record waits for a person
            # (it is never read as if nothing had happened).
            events.append(dict(event, kind=LEGACY, state=None))
            continue
        kind = entry.get("event")
        act = entry.get("act")
        if isinstance(act, dict) and act.get("kind") in (UNDO, DISAGREE, AGREE, DECIDE, SETTLE):
            # Written by this version: every action says what it is (``act``); the other fields are what
            # screens, reports and the line show, as before.
            event.update(kind=act["kind"], verdict=act.get("verdict"), target=act.get("target"),
                         pending=bool(act.get("pending")), via=act.get("via"), part=bool(entry.get("partChecked")),
                         opinion=entry.get("opinion"), reason=entry.get("reason"), confirms=bool(act.get("confirms")))
            if act["kind"] == UNDO and isinstance(act.get("held"), dict):
                event["held"] = act["held"]   # rule 6 and rule 8 on a line record (``line_inference.restore_held``)
        elif kind == "disagreement" or (kind is None and entry.get("secondCheck") == "disagreed"):
            event.update(kind=DISAGREE, verdict="OK", via="second", target=None)
        elif entry.get("secondCheck") == "agreed":
            event.update(kind=AGREE, verdict=entry.get("decision"), target=None)
        elif kind == UNDO or entry.get("decision") is None:
            # An undo of an earlier version: it said what stood after it, not what it took back.
            event.update(kind=LEGACY, state=None)
        else:
            event.update(kind=DECIDE, verdict=entry.get("decision"), pending=entry.get("secondCheck") == "pending",
                         part=bool(entry.get("partChecked")))
        events.append(event)
    marker = item.get("sourceDecisionChanged")
    if isinstance(marker, dict) and marker:
        at = marker.get("revision")
        if type(at) is not int or not 0 <= at <= len(history):
            # An earlier version did not say where in the history the return came: after every entry made
            # before it (all of them when that cannot be told, which never lets a later decision pass).
            when = marker.get("at")
            at = (sum(1 for entry in history if isinstance(entry, dict) and isinstance(entry.get("at"), str)
                      and entry["at"] < when) if isinstance(when, str) else len(history))
            at = at if all(isinstance(entry, dict) and isinstance(entry.get("at"), str) for entry in history) else len(history)
        position = at
        events.insert(_position(events, position), dict(rev=f"return@{position}", kind=RETURN,
                                                         reason=marker.get("reason"), at=marker.get("at")))
    return events


def _position(events, after):
    """Where a return made after the first ``after`` history entries goes among the events."""
    count = 0
    for index, event in enumerate(events):
        if count == after:
            return index
        if event["kind"] != RETURN:
            count += 1
    return len(events)


def line_base(item):
    """The record's own first answer, kept from the first time anything was derived over it."""
    if "initialVerdict" in item:
        return dict(verdict=item["initialVerdict"], reasons=list(item.get("initialReasons") or []),
                    carried=item.get("initialCarriedDecision"))
    return dict(verdict=item.get("verdict"), reasons=list(item.get("reasons") or []),
                carried=item.get("carriedDecision"))


def line(item, *, source_stands=True, contradicted=False):
    """What stands on one line record.

    ``source_stands``: the decision its first answer repeated still stands (rule 5); ``contradicted``: a
    person's decision on the same photo stands against the model's own pass of the first answer.
    Returns ``verdict``, ``reasons``, ``humanVerdict``, ``carriedDecision``, ``decisionSourceRun``,
    ``lineSecondCheck``, ``withdraw`` (a reason when the first answer's pass must be taken back now: the
    caller records that and derives again), ``copyState`` (what ``line_copies`` says) and ``legacy``."""
    base = line_base(item)
    events = line_events(item)
    standing = fold(events)
    kind = standing["kind"]
    out = dict(verdict="재검", reasons=[], humanVerdict=None, carriedDecision=None, decisionSourceRun=None,
               lineSecondCheck=None, withdraw=None, copyState=None, legacy=False, standing=standing)
    marked = standing["returned"] is not None
    if base["verdict"] == "합격" and base["carried"] and not marked and not source_stands:
        # Rule 5: what the first answer repeated no longer stands. It is taken back whatever was decided on
        # the record since (the caller records the return and derives again).
        out["withdraw"] = SOURCE_CHANGED
    if kind in ("decided", "pending"):
        event = standing["decision"]
        if kind == "pending":
            out.update(reasons=[SECOND_CHECK_PENDING],
                       lineSecondCheck=dict(state="pending", decision=event["verdict"], first=event.get("actor"),
                                            revision=event["rev"], at=event.get("at")))
        elif (standing["restored"] and passes(event) and standing["held"]
              and (standing["held"].get("kind") != "second_check" or not standing["agreed"])):
            # Rules 6 and 8: the undo brought back a pass that a decision made now would not give (a person's
            # word against passing the same picture stood, whoever had agreed; or the record is drawn for the
            # two-person check and nobody else agreed). The record waits for a person; the pass stays in the
            # history and is shown as the one that was undone.
            held = standing["held"]
            out.update(reasons=[SECOND_CHECK_PENDING if held.get("kind") == "second_check" else CONFLICT])
        else:
            out.update(verdict=LABEL[event["verdict"]], humanVerdict=event["verdict"], reasons=["operator_decision"])
            if event.get("confirms") and passes(event) and contradicted and not marked:
                # A person confirmed the model's own pass; a person's reject of the same picture elsewhere
                # stands against it as against the pass itself (the caller records the return).
                out["withdraw"] = CONFLICT
            if standing["agreed"]:
                agreed = standing["agreed"]
                out["lineSecondCheck"] = dict(state="agreed", decision=event["verdict"], first=event.get("actor"),
                                              revision=event["rev"], at=event.get("at"), second=agreed.get("actor"),
                                              secondAt=agreed.get("at"))
        out["copyState"] = "settled" if marked else "decided"
    elif kind == "disputed":
        event = standing["by"]
        out["reasons"] = [CONFLICT]
        if event.get("via") == "second":
            first = next((e for e in events if e["rev"] == event.get("target")), None) or _last_pending(events, event)
            out["lineSecondCheck"] = dict(state="disagreed", decision=event.get("verdict") or "OK", first=(first or {}).get("actor"),
                                          revision=(first or {}).get("rev"), at=(first or {}).get("at"),
                                          second=event.get("actor"), secondAt=event.get("at"))
        out["copyState"] = "settled" if marked else "decided"
    elif kind == "returned":
        reason = standing["by"].get("reason") or SOURCE_CHANGED
        decision, agreed = standing["over"] or (None, None)
        if passes(decision) and agreed and decision.get("part"):
            reason = CONFLICT   # two people passed the part itself: they and the changed original disagree
        out.update(reasons=[reason], copyState="withdrawn")
    elif kind == "legacy":
        state = standing["by"].get("state") or {}
        out.update(legacy=True, verdict=state.get("verdict") or "재검", reasons=list(state.get("reasons") or []),
                   humanVerdict=state.get("humanVerdict"), lineSecondCheck=state.get("lineSecondCheck"),
                   copyState="settled" if marked else "decided")
        if out["verdict"] != "불합격":
            # Never a pass: what an earlier version left after an entry this version cannot read waits for a person.
            out.update(verdict="재검", reasons=[LEGACY_HELD], humanVerdict=None,
                       lineSecondCheck=None if (state.get("lineSecondCheck") or {}).get("state") == "agreed"
                       else state.get("lineSecondCheck"))
    else:
        carried = base["carried"]
        if base["verdict"] == "합격" and carried and not marked:
            out.update(verdict="합격", reasons=list(base["reasons"]), carriedDecision=carried,
                       decisionSourceRun=carried.get("sourceRun"), copyState="carried")
        elif not standing["human"]:
            out.update(verdict=base["verdict"], reasons=list(base["reasons"]),
                       copyState="withdrawn" if marked else None)
            if base["verdict"] == "합격" and contradicted and not marked:
                out["withdraw"] = CONFLICT
        elif base["verdict"] == "합격" or (base["verdict"] == "불합격" and standing["rejected"]):
            out.update(reasons=[BLOCKED], copyState="withdrawn" if marked else None)   # rule 4
        else:
            out.update(verdict=base["verdict"], reasons=list(base["reasons"]), copyState="withdrawn" if marked else None)
        if marked and base["verdict"] == "합격":
            out.update(verdict="재검", reasons=[standing["returned"].get("reason") or SOURCE_CHANGED],
                       carriedDecision=None, decisionSourceRun=None, copyState="withdrawn")
    if unproven(item) and out["verdict"] == LABEL["OK"]:
        # Nothing proves that the photo shows this part (``line_answers.CAPTURE_UNPROVEN``): no pass at any exit. A person's
        # pass stays their opinion (``humanVerdict``, the history). Nobody's reject is touched.
        out.update(verdict="재검", reasons=[CAPTURE_UNPROVEN], carriedDecision=None, decisionSourceRun=None)
    return out


def unproven(item):
    """Does nothing prove that the photo of this line record shows its part? THE ONE PLACE that says which records those are:
    what a line is told, what leaves the product and every count ask here."""
    return bool(item.get("capture"))


def passed_unproven(item):
    """A person passed such a record: their opinion is kept, and it is no pass and no good part in any count."""
    return item.get("humanVerdict") == "OK" and unproven(item)


def _last_pending(events, before):
    found = None
    for event in events:
        if event is before:
            break
        if event["kind"] == DECIDE and event.get("pending"):
            found = event
    return found
