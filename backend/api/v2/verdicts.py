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
  opinion, and an undo pressed on someone else's decision (``via="undo"``), are both recorded so.
- ``undo``: a person takes back one of their own actions (``target``, its revision).
- ``return``: the server takes back a repeated decision whose original no longer stands (``reason``).
- ``carried``: the history entry of a repeated decision itself (part of the automatic first result).
- ``legacy``: an entry written by an earlier version whose meaning cannot be recovered. What that version
  stored after it (``state``) stands, never as a pass.

The rules (a defective part is never passed; more review is acceptable):

1. A person can undo only their own action. An undo marks exactly that action undone.
2. What stands is the latest action that is not undone. A later decision settles an earlier one; when it is
   undone the earlier one stands again, because it was never undone itself.
3. A disagreement leaves the item waiting for a person, and the disputed decision keeps its weight. It never
   ends the history: when a later settlement is undone, the dispute stands again.
4. After any person's action the item never falls back to the model's automatic pass.
5. A repeated decision stands only while its original stands. Once the server took it back, no decision made
   before that moment counts as a pass (a reject made before it stays a reject).
6. A pass that an undo brings back is not a pass when, at that moment, someone else's reject or a dispute
   stood on the same picture (``held``, recorded with the undo), when the photo's model result was withdrawn,
   or when the pass was read from an earlier version's history (``unverified``: it may have been a repeat).
"""
from __future__ import annotations

DECIDE, AGREE, DISAGREE, UNDO, RETURN, CARRIED, LEGACY = "decide", "agree", "disagree", "undo", "return", "carried", "legacy"
PERSON = (DECIDE, AGREE, DISAGREE, UNDO, LEGACY)
CONFLICT = "conflicting_decisions"
SOURCE_CHANGED = "source_decision_changed"
SECOND_CHECK_PENDING = "second_check_pending"
BLOCKED = "REVIEW"               # line reason: a person's decision was taken back and none is left
UNDONE = "decision_undone"       # photo: the same, never the automatic result again (rule 4)
LEGACY_HELD = "legacy_history"   # an earlier version's history that cannot be read as actions, held for a person
LABEL = {"OK": "합격", "NG": "불합격", "REVIEW": "재검"}
WORD = {value: key for key, value in LABEL.items()}


def rejects(event):
    """A reject that weighs (a sorting class called NG is a name, not a reject)."""
    return bool(event) and event.get("verdict") == "NG" and not event.get("sorting")


def passes(event):
    """Any decision that is not a reject lets the part go on (a pass, or a sorting class)."""
    return bool(event) and event.get("verdict") is not None and not rejects(event)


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
            if (target is not None and target["rev"] not in undone and target["kind"] in (DECIDE, AGREE)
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
    for event in live:
        kind = event["kind"]
        if kind == DECIDE:
            current = dict(current, kind="pending" if event.get("pending") else "decided", decision=event,
                           agreed=None, by=None)
        elif kind == AGREE:
            if current["kind"] == "pending" and event.get("target") in (None, current["decision"]["rev"]):
                current = dict(current, kind="decided", agreed=event)
        elif kind == DISAGREE:
            current = dict(current, kind="disputed", by=event)
        elif kind == RETURN:
            current["returned"] = event
            if not (current["kind"] == "decided" and rejects(current["decision"])):
                # Rule 5: whatever was decided before is no pass any more; a standing reject stays one.
                over = (current["decision"], current["agreed"]) if current["kind"] == "decided" else None
                current = dict(current, kind="returned", decision=None, agreed=None, by=event, over=over)
        elif kind == LEGACY:
            current = dict(current, kind="legacy", decision=None, agreed=None, by=event)
    top = None
    if current["kind"] in ("decided", "pending"):
        top = current["agreed"] or current["decision"]
    anchor = top["rev"] if top else None
    later = [event for event in events if anchor is not None and event["kind"] == UNDO and event["rev"] > anchor]
    restored = bool(later)
    held = later[-1].get("held") if later else None
    return dict(current, top=top, human=human, rejected=rejected, restored=restored, held=held, seq=seq,
                undone=undone)


def undo_action(standing, user):
    """What pressing undo appends, or None when nothing a person decided stands (nothing to take back).

    Returns ``(kind, target)``: an ``undo`` of the user's own action that stands, or a ``disagree`` with
    someone else's (rule 1). ``target`` is the revision of the action the undo is about."""
    top = standing["top"]
    if top is None:
        return None
    if top.get("actor") == user:
        return UNDO, top["rev"]
    return DISAGREE, top["rev"]


# ------------------------------------------------------------------ inspected photos

PHOTO_FIELDS = ("decision", "reviewer", "reviewedAt")
DETAIL_FIELDS = ("needsReview", "blockOnUndo", "returnedFor", "previousDecision", "disagreedRevision",
                 "disputedDecision", "sourceRun", "sourcePhotoId", "sourceSorting", "decisionSeq", "legacyHeld")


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
               disputedDecision=None, disputedSorting=False, sourceRun=None, sourcePhotoId=None,
               sourceSorting=None, decisionSeq=standing["seq"] if standing["seq"] is not None else facts.get("seq"),
               legacyHeld=False, sorting=False)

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
            hold(CONFLICT if standing["held"] else None, standing["held"])
        else:
            out.update(decision=event["verdict"], reviewer=event.get("actor"), reviewedAt=event.get("at"))
    elif kind == "disputed":
        event = standing["by"]
        hold()
        out.update(disagreedRevision=event["rev"], disputedDecision=event.get("verdict"),
                   disputedSorting=bool(event.get("sorting")))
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
        if not isinstance(entry, dict):
            continue
        rev = entry.get("revision") if type(entry.get("revision")) is int else index + 1
        event = dict(rev=rev, actor=entry.get("actor"), at=entry.get("at"), seq=None)
        kind = entry.get("event")
        if barrier and index + 1 == barrier.get("revision"):
            events.append(dict(event, kind=LEGACY, state=barrier.get("state") or {}))
            continue
        act = entry.get("act")
        if isinstance(act, dict) and act.get("kind") in (UNDO, DISAGREE, AGREE, DECIDE):
            # Written by this version: every action says what it is (``act``); the other fields are what
            # screens, reports and the line show, as before.
            event.update(kind=act["kind"], verdict=act.get("verdict"), target=act.get("target"),
                         pending=bool(act.get("pending")), via=act.get("via"), part=bool(entry.get("partChecked")))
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
        else:
            out.update(verdict=LABEL[event["verdict"]], humanVerdict=event["verdict"], reasons=["operator_decision"])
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
    return out


def _last_pending(events, before):
    found = None
    for event in events:
        if event is before:
            break
        if event["kind"] == DECIDE and event.get("pending"):
            found = event
    return found
