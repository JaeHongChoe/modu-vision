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
- ``region``: a person's answer to one region of an inspected photo (``evidenceHash``): a defect (``verdict`` NG) or
  no defect (none). It is no row of the photo's history: ``photo_history`` puts it at its place among the actions.
- ``legacy``: an entry written by an earlier version whose meaning cannot be recovered. What that version
  stored after it (``state``) stands, never as a pass. ``plain``: the entry itself was a plain decision (``opinions``).

The rules (a defective part is never passed; more review is acceptable):

1. A person can undo only their own action (a decision, an agreement, a disagreement, a settlement). After it they
   have no standing statement on the item: what they had said before the undone action is history as well and counts
   nowhere, neither a good nor a reject, until they state it again. What other people said is untouched. Two things
   are no such statement and stay: a repeated reject its author still holds on the original (rule 11), and what an
   earlier version left standing in a history this version cannot read. (Versions of 2026-12-21 let a person's own
   earlier reject stand again after their undo; such an item is a re-check now, until somebody states a verdict.)
2. A reject keeps the item out of pass until its own author undoes or changes it, or until a manager settles
   it (``settle``: an explicit action with a written reason, kept in the history). A pass by anyone else,
   with or without override, is a disagreement with that reject: the item waits for a person, with both
   decisions shown. A disagreement with a pass is such a word against passing as well (``objections``).
   A settlement as good is the manager's own stated good opinion and lifts no reject alone: the item is a pass
   only when no defect opinion counts any more by the reading of ``opinions`` (its author took it back, or two
   different identified people said good in so many words after it, the manager included). Until then the dispute stands
   with the manager's opinion in it (``SETTLEMENT_OPEN``); a later stated good by another identified person
   makes it a pass without a second settlement, unless a new word against passing came after it; when the author
   withdraws the reject, a pass has to be stated again (rule 6). A settlement as reject stands at once.
   Otherwise what stands is the latest action that is not undone; when it is undone, what somebody else had said
   before it stands again.
3. A disagreement leaves the item waiting for a person, and the disputed decision keeps its weight. It never
   ends the history: when a later settlement is undone, what the other people had said stands again.
4. After any person's action the item never falls back to the model's automatic pass.
5. A repeated decision stands only while its original stands. Once the server took it back, no decision made
   before that moment counts as a pass (a reject made before it stays a reject).
6. An undo never brings a pass back. When what stands after an undo is a pass somebody else had given, it stands as
   that person's opinion only: the item waits for a person, and a pass has to be stated again. The own earlier pass of
   whoever pressed undo is not even that (rule 1): the item waits, also for a second person's agreement no longer
   (``lapsed``). A line record whose first
   answer was a reject is a reject then. ``held``, which an earlier version recorded with an undo, is still
   read to name what stood against the pass.
7. An agreement counts only when both people can be identified (each account name is present and not empty
   after trimming), they differ after trimming, it comes from a different person than the decision it
   confirms (``two_people``) and the second person's own verdict is that decision; otherwise the decision still
   waits for its second person. (Versions before 2026-12-20 stored an agreement by the decision it named, without a
   verdict beside it: ``review_claims.earlier_answer``.)
8. (Merged into rule 6.)
9. A line record whose first answer was a reject is a reject for ever (``line``). The part went to the reject side
   and its number may already belong to another part, which the server cannot know. What people do on such a record
   changes opinions and evidence only, and nothing on it waits for anybody; the part is inspected again with a new
   request. A record of which nobody can say what the line was first told (``firstAnswerUnknown``) is never a pass.
10. An entry without an actor matches nothing: no undo and no later decision takes it back or replaces it. An entry of a
    line record that nobody can read is one, whomever it names (``line_events``), and so is a row of an inspected photo
    that says nothing (``photo_history.History``). Where it is a word against passing only a manager ends it, also when an
    undo in the form of an earlier version came after it, which closes what people said before (``nobodys``).
11. A repeated reject is the word of the person who gave it: on a photo that repeats it, someone else's pass is a
    disagreement with it as on the original photo. Its author can take it back here, and it ends when they no longer
    hold it on the original (``repeat_ended``). The photo is a re-check then, never the model's answer again. (Versions
    until 2026-12-17 went on showing the reject.)
12. Nothing is a pass while a defect opinion counts (``opinions.defect_opinion_stands``): the last question of ``fold``.
    A second person's agreement with a reject is one, and stands in the catalogue alone: whoever reads a stored pass
    asks for it, with the two-person check on or off (``decision_records.reject_agreed``).
13. A region a person confirms as a defect is their defect opinion on the photo (``opinions``): the photo is no pass,
    also not the automatic one. Taking such a region back is an undo (rule 6): no pass stands again by it, not a
    person's and not the automatic one (rule 4), and what that person had said for the photo before they confirmed the
    region is history (rule 1). Their earlier reject of the photo stays: the region said nothing against it.
"""
from __future__ import annotations

from . import stored_values

DECIDE, AGREE, DISAGREE, UNDO, RETURN, CARRIED, LEGACY = "decide", "agree", "disagree", "undo", "return", "carried", "legacy"
SETTLE = "settle"
REGION = "region"
PERSON = (DECIDE, AGREE, DISAGREE, UNDO, LEGACY, SETTLE)
OWN = (DECIDE, AGREE, DISAGREE, SETTLE)   # the actions a person can take back
CONFLICT = "conflicting_decisions"
DISPUTED = "opinions_differ"      # people disagree about this very photo (``waits_for``)
DELETED_REJECT = "deleted_inspection_reject"   # a person rejected the same picture in an inspection that was deleted
SOURCE_CHANGED = "source_decision_changed"
SECOND_CHECK_PENDING = "second_check_pending"
BLOCKED = "REVIEW"               # line reason: a person's decision was taken back and none is left
UNDONE = "decision_undone"       # photo: the same, never the automatic result again (rule 4)
SETTLEMENT_OPEN = "settlement_open"   # settled as good while a defect opinion still counts (rule 2)
REGION_DEFECT = "region_defect"       # a person confirmed a region of the photo as a defect (rule 13)
CAPTURE_UNPROVEN = "capture_unproven"
FIRST_ANSWER_UNKNOWN = "first_answer_unknown"   # nobody can say what the line was first told (rule 9)
LEGACY_HELD = "legacy_history"   # an earlier version's history that cannot be read as actions, held for a person
LABEL = {"OK": "합격", "NG": "불합격", "REVIEW": "재검"}
WORD = {value: key for key, value in LABEL.items()}


def two_people(first, second):
    """Rule 7: two account names, each present and not empty, that differ."""
    return (isinstance(first, str) and isinstance(second, str) and bool(first.strip()) and bool(second.strip())
            and first.strip() != second.strip())


def same_person(first, second):
    """Rule 10: is this the same named person? An entry without an actor is nobody's."""
    return isinstance(first, str) and bool(first.strip()) and first == second


def rejects(event):
    """A reject that weighs (a sorting class called NG is a name, not a reject)."""
    return bool(event) and event.get("verdict") == "NG" and not event.get("sorting")


def passes(event):
    """Any decision that is not a reject lets the part go on (a pass, or a sorting class)."""
    return bool(event) and event.get("verdict") is not None and not rejects(event)


def says_good(event):
    """Did a person say good with this action, in whatever form it was recorded?"""
    return passes(event) if event["kind"] in (DECIDE, AGREE, SETTLE) else event.get("opinion") == "OK"


def objects(event):
    """A person's word against passing the item (rule 2): their reject, their disagreement with a pass, or a
    reject an earlier version left."""
    kind = event["kind"]
    if kind in (DECIDE, SETTLE, CARRIED):
        return rejects(event)
    if kind == DISAGREE:
        # A pass given while someone else's word against passing stands is recorded as a disagreement with that
        # word (``via="decide"``; its ``verdict`` names what that word kept standing, which is a pass when the
        # word was itself a disagreement with a pass). It is that person's pass, never a word against passing.
        return (event.get("via") != "decide" and event.get("verdict") is not None and passes(event)
                and not event.get("sorting"))
    if kind == LEGACY:
        state = event.get("state") or {}
        return bool(event.get("unread")) or ((state.get("decision") == "NG" and not state.get("sorting"))
                or state.get("humanVerdict") == "NG" or state.get("verdict") == "불합격")
    return False


def _holder(event):
    """Whose word this is, as far as anybody can tell: of what an earlier version left, the person it names."""
    if event["kind"] != LEGACY:
        return event.get("actor")
    return None if event.get("unread") else (event.get("state") or {}).get("reviewer") or event.get("actor")


def nobodys(event):
    """A word against passing that names nobody (rule 10): an entry that nobody can read, or a reject without a person."""
    who = _holder(event)
    return objects(event) and not (isinstance(who, str) and who.strip())


def fold(events):
    """What stands after ``events`` (in order). Pure: the same history always gives the same answer.

    Returns a dict:

    ``kind``: ``decided``, ``pending``, ``disputed``, ``returned``, ``legacy`` or None (nothing but the
    automatic result); ``decision``: the decision event that stands (decided, pending); ``agreed``: the agree
    event that confirmed it; ``by``: the disagree, return or legacy event the state rests on; ``top``: the
    live action an undo would take back (the agreement when there is one, else the decision);
    ``human``: a person acted at any time (an undone action counts); ``rejected``: a person rejected at any
    time; ``restored``: the decision that stands was brought back by an undo; ``lapsed``: an own earlier pass that became
    history with an undo (rule 1), the latest one; ``held``: what that undo found standing against a pass on the same
    picture; ``undone``: the revisions their author no longer stands behind; ``returned``: the latest return event, if any; ``seq``: the
    order number of the latest action that has one; ``events``: what was given; ``defects``: the revisions of the
    defect opinions that count; ``regions``: did a person ever confirm a region as a defect.
    """
    by_rev, live, undone = {}, [], set()
    confirmed, withdrawn = {}, []   # rule 13: each person's confirmed regions; the answers that took one back
    said = []   # every action nobody took back, also from before what an earlier version left (for ``opinions``)
    human = rejected = False
    seq = lapsed = lapsed_by = None

    def lapse(undo, taken, only=lambda event: True):
        """Rule 1: what the author of ``undo`` had said before the action they took back is history as well."""
        nonlocal live, said, lapsed, lapsed_by
        gone = [event for event in said[:next(i for i, event in enumerate(said) if event is taken)]
                if event["kind"] in OWN and same_person(event.get("actor"), undo.get("actor")) and only(event)]
        for event in gone:
            undone.add(event["rev"])
            if event["kind"] != DISAGREE and passes(event):
                lapsed, lapsed_by = event, undo
        live = [event for event in live if not any(event is one for one in gone)]
        said = [event for event in said if not any(event is one for one in gone)]

    for event in events:
        kind = event["kind"]
        by_rev[event["rev"]] = event
        if event.get("seq") is not None and kind != REGION:
            seq = event["seq"]
        if kind == REGION:
            said.append(event)
            who = _key(event.get("actor"), event)
            before = confirmed.setdefault(who, {}).pop(event["evidenceHash"], None)
            if event.get("seq") is not None and (before is not None or rejects(event)):
                seq = event["seq"]   # no other answer to a region changes what stands
            if before is not None:
                live = [entry for entry in live if entry is not before]
            if rejects(event):
                confirmed[who][event["evidenceHash"]] = event
                live.append(event)
            elif before is not None:
                withdrawn.append(event)
                lapse(event, before, says_good)
            continue
        if kind in PERSON:
            human = True
        if kind == DECIDE and rejects(event):
            rejected = True
        if kind == UNDO:
            target = by_rev.get(event.get("target"))
            if (target is not None and target["rev"] not in undone and target["kind"] in (*OWN, CARRIED)
                    and same_person(target.get("actor"), event.get("actor")) and target in live):
                undone.add(target["rev"])
                lapse(event, target)
                live.remove(target)
                said.remove(target)
            continue
        said.append(event)
        if kind == LEGACY:
            # What the earlier version left stands as stored, and nothing a person said before it is opened again. A word of
            # nobody stays (rule 10): that version did not know what it was either, and only a manager ends it.
            live = [*(earlier for earlier in live if nobodys(earlier)), event]
            continue
        if kind == CARRIED and not rejects(event):
            continue
        live.append(event)
    current = dict(kind=None, decision=None, agreed=None, by=None, returned=None, over=None)
    objections = {}   # rule 2: each person's word against passing that stands, by person
    settled = None    # rule 2: the settlement as good that waits until no defect opinion counts
    for event in live:
        kind = event["kind"]
        actor = _key(event.get("actor"), event)
        if kind == REGION:
            settled = None   # the settlement did not see it; whether it counts is asked at the end
            continue
        if objects(event) or kind in (RETURN, LEGACY) or kind == DISAGREE and event.get("via") != "decide":
            settled = None   # a new dispute, which that settlement did not see
        if repeat_ended(event):
            objections = {who: word for who, word in objections.items() if word["kind"] != CARRIED}
        if kind == CARRIED:
            objections[actor] = event
        if kind == DECIDE:
            objections.pop(actor, None)   # a person's later decision replaces their own earlier word
            if passes(event) and objections:
                # Someone else's reject stands: this pass is a disagreement with it (an earlier version
                # recorded it as a decision). The item waits for a person.
                blocking = list(objections.values())[-1]
                current = dict(current, kind="disputed", decision=None, agreed=None, by=dict(
                    event, kind=DISAGREE, via="decide", opinion=event.get("verdict"), verdict=objected(blocking),
                    sorting=False, target=blocking["rev"]))
            else:
                if objects(event):
                    objections[actor] = event
                current = dict(current, kind="pending" if event.get("pending") else "decided", decision=event,
                               agreed=None, by=None)
        elif kind == AGREE:
            decision = current["decision"]
            if (current["kind"] == "pending" and event.get("target") in (None, decision["rev"])
                    and two_people(decision.get("actor"), event.get("actor"))
                    and event.get("verdict") in (None, decision.get("verdict"))):   # rule 7
                current = dict(current, kind="decided", agreed=event)
        elif kind == DISAGREE:
            if event.get("via") == "decide":
                objections.pop(actor, None)   # the person says pass now
            if objects(event):
                objections[actor] = event
            current = dict(current, kind="disputed", by=event)
        elif kind == SETTLE:
            if passes(event):
                objections.pop(actor, None)
                settled = event
            else:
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
            objections = {who: word for who, word in objections.items() if nobodys(word)}
            if objects(event):
                objections[_key(_holder(event), event)] = event
            current = dict(current, kind="legacy", decision=None, agreed=None, by=event)
        if settled is not None and (event is settled or current["kind"] == "disputed"):
            against = _defects_that_count(said[:said.index(event) + 1])
            if against:
                current = dict(current, kind="disputed", decision=None, agreed=None, by=dict(
                    settled, kind=DISAGREE, via="settle", opinion="OK", verdict="NG", sorting=False, target=against[-1]))
            else:
                objections = {}
                current = dict(current, kind="decided", decision=settled, agreed=None, by=None)
    against = _defects_that_count(said)
    if current["kind"] == "decided" and passes(current["decision"]) and against:
        # Rule 12. What gets here is a region confirmed as a defect, or a word against passing in an earlier version's
        # history that no action of it kept.
        event = current["agreed"] or current["decision"]
        current = dict(current, kind="disputed", decision=None, agreed=None, by=dict(
            event, kind=DISAGREE, via="decide", opinion=event.get("verdict"), verdict="NG", sorting=False, target=against[-1]))
    for event in _said_at(said, against):
        # A defect opinion that counts is a word against passing, whatever settlement or change of mind came over it:
        # its author can take it back, and the same picture is held for it elsewhere.
        objections.setdefault(_key(event.get("actor"), event), event)
    top = None
    if current["kind"] in ("decided", "pending"):
        top = current["agreed"] or current["decision"]
    place = next((index for index, event in enumerate(events) if event is top), len(events))
    later = [event for event in events[place + 1:] if event["kind"] == UNDO or any(event is one for one in withdrawn)]
    restored = bool(later)
    held = later[-1].get("held") if later else (lapsed_by or {}).get("held") if current["kind"] is None else None
    return dict(current, top=top, human=human, rejected=rejected, restored=restored, lapsed=lapsed, held=held, seq=seq,
                undone=undone, objections=objections, events=events, defects=against, regions=any(
                    event["kind"] == REGION and rejects(event) for event in events))


def repeat_ended(event):
    """Rule 11: does this entry say that the person who gave the repeated reject no longer holds it on the original?
    Either the action found it so (``repeatEnded``), or the server took the repeat back for it."""
    return bool(event.get("repeatEnded") or event["kind"] == RETURN and not event.get("unverified")
                and event.get("reason") in (None, SOURCE_CHANGED))


def _key(actor, event):
    """Whose word this is: the account name, or this entry alone when it names nobody (rule 10)."""
    return actor if isinstance(actor, str) and actor.strip() else (None, event["rev"])


def _said_at(said, revisions):
    return [event for event in said if event["rev"] in revisions]


def _defects_that_count(said):
    """The revisions of the defect opinions that still count among the actions nobody took back, or []."""
    if not any(event["kind"] in (DISAGREE, LEGACY) or rejects(event) for event in said):   # the usual case, at no cost
        return []
    from . import opinions

    return opinions.defects_that_count(said)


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
            if by is not None and same_person(by.get("actor"), user):
                return UNDO, by["rev"]
            own = standing["objections"].get(user)
            if own is not None and own["kind"] in (*OWN, CARRIED):
                return UNDO, own["rev"]   # the person takes back their own reject that is disputed
        return None
    if same_person(top.get("actor"), user):
        return UNDO, top["rev"]
    return DISAGREE, top["rev"]


def without_repeat(standing):
    """What stands without the reject this photo repeated: its author no longer holds it on the original."""
    return dict(standing, objections={who: word for who, word in standing["objections"].items() if word["kind"] != CARRIED})


def decide_action(standing, user, verdict, sorting=False):
    """What a person's decision appends (rule 2): ``(DECIDE, None, None)``, or ``(DISAGREE, target,
    disputed)`` when it is a pass and someone else's word against passing stands (``target`` is that word,
    ``disputed`` the decision it keeps standing)."""
    others = [event for actor, event in standing["objections"].items() if actor != user]
    if others and passes(dict(verdict=verdict, sorting=sorting)):
        return DISAGREE, others[-1]["rev"], objected(others[-1])
    return DECIDE, None, None


def unsettled(standing):
    """A disagreement stands that a manager may settle (``settle``): a good and a defect opinion stand together, in
    whatever order they came, or a dispute is open (``opinions.Reading.can_be_settled``). The state of the item does
    not say it: a pass that somebody rejects, and a reject that somebody passes, are the same disagreement. A reject
    nobody disputes is none: a manager who would pass it records their pass, which is one, and then settles it."""
    from . import opinions

    return opinions.read(opinions.from_fold(standing["events"])).can_be_settled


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
                 "legacyHeld", "saidPass")


def waits_for(details):
    """Why an inspected photo waits for a person, by its stored evidence or by what ``photo`` derived, or None. An open
    disagreement is stored without a reason of its own, by this version as by every earlier one: the action that disagreed
    says it, whoever recorded it and whether the two-person check is on or off. So a stored photo is never written again
    for it, and every exit names it with one word (``DISPUTED``)."""
    if not details.get("needsReview"):
        return None
    return details.get("returnedFor") or (DISPUTED if details.get("disagreedRevision") is not None else None)


def photo(base, events, facts):
    """What stands on one inspected photo.

    ``base``: the photo before any person acted (``known`` False when an earlier version left no record of
    it): ``verdict`` (the model's), ``decision``/``reviewer``/``reviewedAt`` and ``source`` (a repeated
    decision), ``needsReview``, ``blockOnUndo``, ``previousDecision``, ``returnedFor``.
    ``facts``: ``withdrawn`` (the model result was withdrawn: an unusable input or model), ``hold`` (such a
    withdrawal waits for a person), ``seq`` (the order number stored by an earlier version).

    Returns the photo's columns (``decision``, ``reviewer``, ``reviewedAt``) and the derived fields of its
    evidence (``DETAIL_FIELDS``); ``disputedDecision`` is the decision that keeps its weight in a dispute,
    with ``disputedSorting``; ``sorting`` says whether the standing decision is a sorting class; ``regionDefect``:
    a region confirmed as a defect counts, whatever else stands (the index holds the same picture for it);
    ``earlierDefect``: the same of any defect opinion on a photo that stands as an earlier version left it;
    ``saidPass``: what waits for a person now had been a pass, which was taken back or which an undo does not bring back
    (``pass_stops.ended``)."""
    standing = fold(events)
    kind = standing["kind"]
    out = dict(decision=None, reviewer=None, reviewedAt=None, needsReview=False, blockOnUndo=False,
               returnedFor=None, previousDecision=base.get("previousDecision"), disagreedRevision=None,
               disputedDecision=None, disputedOpinion=None, disputedSorting=False, sourceRun=None, sourcePhotoId=None,
               sourceSorting=None, decisionSeq=standing["seq"] if standing["seq"] is not None else facts.get("seq"),
               legacyHeld=False, sorting=False, confirms=None, saidPass=False,
               regionDefect=any(event["rev"] in standing["defects"] for event in events if event["kind"] == REGION),
               earlierDefect=kind == "legacy" and bool(standing["defects"]))
    regions_only = out["regionDefect"] and all(event["kind"] == REGION for event in _said_at(events, standing["defects"]))
    # Rule 13 on the photo's automatic or repeated pass, which the events themselves do not hold.
    automatic = not base.get("needsReview") and (
        passes(dict(verdict=base.get("decision"), sorting=base.get("sorting"))) if base.get("source")
        else base.get("verdict") == "OK")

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
        elif standing["restored"] and passes(event):
            # Rule 6: an undo never brings a pass back. What an earlier version found standing against it is
            # named when it was an inspected photo (a line record has no inspection to show).
            held = standing["held"]
            out["saidPass"] = event["verdict"] == "OK" and not event.get("sorting")
            hold(CONFLICT if held else UNDONE, held if (held or {}).get("sourceRun") else None)
        else:
            # ``confirms``: the person confirmed the pass this photo repeated; it follows that original too.
            out.update(decision=event["verdict"], reviewer=event.get("actor"), reviewedAt=event.get("at"),
                       confirms=event.get("confirms") or None)
    elif kind == "disputed":
        event = standing["by"]
        hold(SETTLEMENT_OPEN if event.get("via") == "settle" else REGION_DEFECT if regions_only else None)
        out.update(disagreedRevision=event["rev"], disputedDecision=event.get("verdict"),
                   disputedOpinion=event.get("opinion"), disputedSorting=bool(event.get("sorting")))
    elif kind == "returned":
        event = standing["by"]
        said = next((word for word in reversed(events[:events.index(event)]) if word["kind"] in (CARRIED, DECIDE, SETTLE)
                     and word["rev"] not in standing["undone"]), None)
        last = said or dict(verdict=base.get("decision"), sorting=base.get("sorting"))
        out["saidPass"] = last["verdict"] == "OK" and not last.get("sorting")
        hold(event.get("reason") or SOURCE_CHANGED, event.get("previous"))
    elif kind == "legacy":
        _legacy_photo(out, standing["by"].get("state") or {}, base)
    elif standing["lapsed"] and not any(word["kind"] == CARRIED for word in standing["objections"].values()):
        # Rule 1: the person took their latest action back, and the pass they had given before it is history.
        held = standing["held"]
        out["saidPass"] = standing["lapsed"]["verdict"] == "OK" and not standing["lapsed"].get("sorting")
        hold(REGION_DEFECT if out["regionDefect"] else CONFLICT if held else UNDONE,
             held if (held or {}).get("sourceRun") else None)
    elif standing["regions"] and automatic and base.get("known"):
        out["saidPass"] = not base.get("sorting")
        hold(REGION_DEFECT if out["regionDefect"] else UNDONE)
    elif not standing["human"]:
        _base_photo(out, base, facts)
    elif not base.get("known"):
        # An earlier version did not record the photo before people acted on it: no automatic result to
        # return to. It waits for a person.
        hold(LEGACY_HELD)
        out["legacyHeld"] = True
    elif any(event["kind"] == CARRIED and event["rev"] in standing["undone"] for event in events):
        hold(UNDONE)   # the author of the repeated reject took it back here
    elif base.get("source") and standing["returned"] is None:
        # The repeated decision of the automatic result stands again (rule 5 is applied by the caller, which
        # compares it with its original before it is kept).
        _base_photo(out, base, facts)
    elif base.get("verdict") == "OK" or (base.get("verdict") == "NG" and standing["rejected"]) or facts.get("withdrawn"):
        out["saidPass"] = base.get("verdict") == "OK" and not facts.get("withdrawn")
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

def line_history(item):
    """The entries of a line record. A history that is no list is one entry that nobody can read (J6-6)."""
    history = item.get("overrideHistory")
    return history if isinstance(history, list) else [] if history is None else [history]


def line_events(item):
    """The line record's history as actions. Entries of earlier versions are read as what they were when
    that is certain; an undo or disagreement entry that cannot be read so ends in a ``legacy`` action that
    keeps what was stored (``legacyState``). An entry that nobody can read (``unread``) could have been a reject: it is
    a word of nobody against passing, which no person's good ends and a manager settles, as the reject of nobody that a
    start writes for a record it could not read. (A line record has no inspection to be written again from.)"""
    from . import history_entries

    history = line_history(item)
    events = []
    barrier = item.get("legacyState")
    for index, entry in enumerate(history):
        readable = isinstance(entry, dict)
        rev = entry.get("revision") if readable and type(entry.get("revision")) is int else index + 1
        event = dict(rev=rev, actor=entry.get("actor") if readable else None,
                     at=entry.get("at") if readable else None, seq=None)
        unread = not history_entries.of_line(entry, index + 1)   # no version wrote this
        if barrier and index + 1 == barrier.get("revision"):
            said = not unread and entry.get("event") is None and entry.get("secondCheck") != "disagreed"
            events.append(dict(event, kind=LEGACY, state=barrier.get("state") or {}, unread=unread,
                               previous=entry.get("previous") if readable else None, plain=entry.get("decision") if said else None))
            continue
        if unread:
            # Where it is a reject it stays one, and like any word nobody can read it is nobody's: also the person it names
            # does not take it back alone.
            event.update(rev=index + 1, actor=None)
            rejected = readable and entry.get("decision") == "NG" and entry.get("event") in (None, "decision", "settlement")
            events.append(dict(event, kind=DECIDE, verdict="NG") if rejected else dict(event, kind=LEGACY, state=None, unread=True))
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
                event["held"] = act["held"]   # what an earlier version recorded with an undo (rule 6)
        elif kind == "disagreement" or (kind is None and entry.get("secondCheck") == "disagreed"):
            event.update(kind=DISAGREE, verdict="OK", via="second", target=None)
        elif entry.get("secondCheck") == "agreed":
            event.update(kind=AGREE, verdict=entry.get("decision"), target=None)
        elif kind == UNDO or entry.get("decision") is None:
            # An undo of an earlier version: it said what stood after it, not what it took back.
            event.update(kind=LEGACY, state=None, previous=entry.get("previous"))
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
        return dict(verdict=item["initialVerdict"], reasons=stored_values.reason_codes(item.get("initialReasons")),
                    carried=item.get("initialCarriedDecision"))
    return dict(verdict=item.get("verdict"), reasons=stored_values.reason_codes(item.get("reasons")),
                carried=item.get("carriedDecision"))


def line(item, *, source_stands=True, contradicted=False):
    """What stands on one line record: ``_line_stands``, under rule 9. The derivation decides, not the shape of the
    entry: a pass on a rejected record may be stored as a decision or as a disagreement with the reject."""
    out = _line_stands(item, source_stands=source_stands, contradicted=contradicted)
    base = line_base(item)
    if out["verdict"] == LABEL["OK"] and out["humanVerdict"] and not _signed(out["standing"]):
        out.update(verdict=LABEL["REVIEW"], reasons=[LEGACY_HELD], humanVerdict=None, lineSecondCheck=None)
    if out["verdict"] == LABEL["OK"]:
        reason = (FIRST_ANSWER_UNKNOWN if first_answer_unknown(item) else
                  CAPTURE_UNPROVEN if capture_unproven(item) else None)
        if reason:
            out.update(verdict=LABEL["REVIEW"], reasons=[reason], carriedDecision=None, decisionSourceRun=None)
            if reason == FIRST_ANSWER_UNKNOWN:
                out["humanVerdict"] = None   # no verdict of a person confirms a record nobody can place
    if base["verdict"] == LABEL["NG"]:
        by_person = out["humanVerdict"] == "NG"
        out.update(verdict=LABEL["NG"], humanVerdict="NG" if by_person else None,
                   reasons=out["reasons"] if by_person and out["reasons"] else list(base["reasons"]),
                   carriedDecision=None, decisionSourceRun=None, lineSecondCheck=None, withdraw=None)
    return out


def _signed(standing):
    """Does a person's pass that stands on a line record say who gave it and when, and who agreed and when? A settled one
    rests on the other goods as well: two people outweigh a reject (rule 12)."""
    from .history_entries import says, timed

    behind = [event for event in (standing["decision"], standing["agreed"]) if event is not None]
    if behind and behind[0]["kind"] == SETTLE:
        behind += [event for event in standing["events"] if says_good(event) and event["rev"] not in standing["undone"]]
    return all(says(event.get("actor")) and timed(event.get("at")) for event in behind)


CAPTURE_FIELD = "capture"   # what ``capture_unproven`` reads, for a query that loads single fields of a record
CAPTURE_FIELDS = f"'source',json_extract(body,'$.source'),'{CAPTURE_FIELD}',json_extract(body,'$.{CAPTURE_FIELD}')"


def capture_unproven(item):
    """Is it not proven that the photo of this line record shows the part the record names? The only place that knows
    what "not proven" means: every other module asks here and never reads the field itself. Nobody who looks at the
    photo can tell either, so a person's good is their opinion and no verdict: such a record is never a pass."""
    return item.get("source") == "api" and bool(item.get(CAPTURE_FIELD))


def first_answer_unknown(item):
    """Rule 9: people acted on this line record, and nothing says what the line had been told before that. A record
    stored without its first answer is one until the start compares it with the answer kept for its request
    (``carried._first_answer_kept``)."""
    return bool(item.get("firstAnswerUnknown") or (item.get("source") == "api" and "initialVerdict" not in item
                                                   and item.get("overrideHistory")))


# The same question of a line record (``source`` 'api') in SQL, its JSON in ``body``.
FIRST_ANSWER_UNKNOWN_SQL = """(coalesce(json_extract(body,'$.firstAnswerUnknown'),0)
    OR json_type(body,'$.initialVerdict') IS NULL AND coalesce(json_array_length(body,'$.overrideHistory'),0)>0)"""


def rejected_first(item):
    """Rule 9: was this line record's first answer a reject?"""
    return item.get("source") == "api" and line_base(item)["verdict"] == LABEL["NG"]


def _opinions_only(events):
    """Rule 9: the actions on a record whose first answer was a reject, each as what the person said. Nothing on it
    waits for a second person, so a pass that waited, an agreement with it and a pass stored as a disagreement
    with the reject are each that person's own pass, and a second person's stated reject is their own reject."""
    found = []
    for event in events:
        if event["kind"] == DECIDE and event.get("pending"):
            event = dict(event, pending=False)
        elif event["kind"] == AGREE:
            event = dict(event, kind=DECIDE)
        elif event["kind"] == DISAGREE and event.get("opinion") is not None and event.get("via") in ("decide", "second"):
            event = dict(event, kind=DECIDE, verdict=event["opinion"], via=None, target=None)
        found.append(event)
    return found


def word_after_reject(item, standing):
    """What people say on a line record whose first answer was a reject against passing the same picture elsewhere:
    ``reject``, ``review`` or None. Read from what each person's word is now, because the verdict of such a record
    never changes. The first question is whether a defect opinion counts (``fold`` keeps each as an objection): it
    weighs whatever others say. Only then a reject that was taken back while its author did not decide again (and
    nobody settled) leaves the picture waiting for a person; good opinions alone say nothing."""
    words = set()
    for event in standing["objections"].values():
        if event["kind"] != LEGACY:
            words.add("review" if event["kind"] == DISAGREE else "reject")
        elif event.get("unread"):
            words.add("review")
        elif "NG" in ((event.get("state") or {}).get("humanVerdict"), (event.get("state") or {}).get("decision")):
            words.add("reject")   # an earlier version kept a person's reject; its first answer is nobody's word
    if words:
        return "reject" if "reject" in words else "review"
    if standing["kind"] == "legacy" and (standing["by"].get("state") or {}).get("verdict") != LABEL["NG"]:
        return "review"
    events = _opinions_only(line_events(item))
    barrier = max((index for index, event in enumerate(events) if event["kind"] == LEGACY), default=-1)
    for index, event in enumerate(events):
        if (event["kind"] in (DECIDE, SETTLE) and rejects(event) and (event["rev"] in standing["undone"] or index < barrier)
                and not any(later["rev"] not in standing["undone"] and (later["kind"] == SETTLE or later["kind"] == DECIDE
                            and later.get("actor") == event.get("actor")) for later in events[index + 1:])):
            return "review"
    return None


def _line_stands(item, *, source_stands, contradicted):
    """What stands on one line record.

    ``source_stands``: the decision its first answer repeated still stands (rule 5); ``contradicted``: a
    person's decision on the same photo stands against the model's own pass of the first answer.
    Returns ``verdict``, ``reasons``, ``humanVerdict``, ``carriedDecision``, ``decisionSourceRun``,
    ``lineSecondCheck``, ``withdraw`` (a reason when the first answer's pass must be taken back now: the
    caller records that and derives again), ``copyState`` (what ``line_copies`` says) and ``legacy``."""
    base = line_base(item)
    events = line_events(item)
    if base["verdict"] == LABEL["NG"]:
        events = _opinions_only(events)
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
        elif standing["restored"] and passes(event):
            # Rule 6: an undo never brings a pass back. The record waits for a person (a reject when its first
            # answer was one); the pass stays in the history and is shown as the one that was undone.
            held = standing["held"] or {}
            if base["verdict"] == "불합격":
                out.update(verdict="불합격", reasons=list(base["reasons"]))
            else:
                out.update(reasons=[CONFLICT if held and held.get("kind") != "second_check" else BLOCKED])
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
        out["reasons"] = [SETTLEMENT_OPEN if event.get("via") == "settle" else CONFLICT]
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
        out.update(legacy=True, verdict=state.get("verdict") or "재검", reasons=stored_values.reason_codes(state.get("reasons")),
                   humanVerdict=state.get("humanVerdict"), lineSecondCheck=state.get("lineSecondCheck"),
                   copyState="settled" if marked else "decided")
        if out["verdict"] != "불합격":
            # Never a pass: what an earlier version left after an entry this version cannot read waits for a person.
            out.update(verdict="재검", reasons=[LEGACY_HELD], humanVerdict=None,
                       lineSecondCheck=None if (state.get("lineSecondCheck") or {}).get("state") == "agreed"
                       else state.get("lineSecondCheck"))
    elif standing["lapsed"] and base["verdict"] != "불합격":
        # Rule 1: whoever pressed undo has no statement here any more, a pass that waited for its second person included.
        held = standing["held"] or {}
        out.update(reasons=[CONFLICT if held and held.get("kind") != "second_check" else BLOCKED],
                   copyState="settled" if marked else "decided")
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


def passed_unproven(item):
    """A person passed such a record: their opinion is kept, and it is no pass and no good part in any count."""
    return item.get("humanVerdict") == "OK" and capture_unproven(item)


def _last_pending(events, before):
    found = None
    for event in events:
        if event is before:
            break
        if event["kind"] == DECIDE and event.get("pending"):
            found = event
    return found
