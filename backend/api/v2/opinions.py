"""What each person says about the part of one decision record: the one reading of a record's history into opinions.

``verdicts`` says what stands on a record. This says who holds which opinion, for whoever counts defects a person
found (the field evidence) or shows people's answers (the evaluation sheet). Nobody else reads opinions out of a
history. The rules:

- A defect opinion stops counting only when the person who gave it takes it back (an undo of their own action, or a
  later decision of theirs), or when two people with different, identifiable accounts have each said good in so many
  words (``defect_opinion_stands``).
- Good is never inferred. Disputing a reject, or undoing someone else's, says nothing about the part being good; an
  entry without an actor, of the server, or that cannot be read says it neither.
- A word against a pass is a defect opinion even when the person did not say defect in so many words (``stated``
  False): the safe side.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime, timezone

from . import review_claims, verdicts
from .verdicts import AGREE, CARRIED, DECIDE, DISAGREE, LEGACY, RETURN, SETTLE, UNDO

GOOD, DEFECT = "OK", "NG"
# Written where an account name goes when nobody was logged in, and by the server itself.
NOBODY = ("process-token", "server")


@dataclass(frozen=True)
class Opinion:
    """One person's opinion that stands on a record."""
    person: str | None      # the account name as recorded; None: the entry names nobody
    identified: bool        # an account of a person: neither missing nor a stand-in for no login
    opinion: str | None     # ``OK``, ``NG``, or None: they acted and said neither (disputed a reject, chose a class)
    stated: bool            # said in so many words; False: read from what they did
    act: str                # the kind of action it comes from (``verdicts``: decide, agree, disagree, settle, carried, legacy)
    revision: int | None    # that action's revision in the record's history (an agreement: of the decision agreed with)
    at: str | None


def standing_opinions(record, state):
    """Each person's opinion that stands on ``record``, in the order they gave it (a tuple of ``Opinion``, at most one
    per person; every entry that names nobody is one of its own).

    ``record``: a whole record of the decision ledger. ``state``: the project's catalogue state, which keeps the second
    person's agreement with a decision on an inspected photo. Neither has a default: without the state an
    agreement would be missing and nobody would notice."""
    source, identifier = record["source"], record["decisionId"]
    results = state.get("reviewResults")
    if source == "api":
        events = verdicts.line_events(record)
        raw = record.get("overrideHistory") or []
        # An entry that ends in a stored state is an undo of an earlier version: whose action, its fields tell.
        entries = {event["rev"]: entry for event, entry in zip((e for e in events if e["kind"] != RETURN), raw)
                   if isinstance(entry, dict)}
        for event in events:
            if event["kind"] == LEGACY:
                event["previous"] = entries.get(event["rev"], {}).get("previous")
        events = _repeated(record.get("initialCarriedDecision") or record.get("carriedDecision")) + events
    else:
        run = record.get("runId") or identifier.rpartition("-")[0]
        events = _photo_events(record)
        events = _with_agreements(events, record, run, results if isinstance(results, dict) else {})
    return _standing(events)


def defect_opinion_stands(record, state):
    """Does a defect opinion about this record's part still count? See the rules above."""
    held = standing_opinions(record, state)
    good = {_name(o.person) for o in held if o.opinion == GOOD and o.stated and o.identified}
    return any(o.opinion == DEFECT for o in held) and len(good) < 2


def _name(actor):
    return actor.strip() if isinstance(actor, str) and actor.strip() else None


def _repeated(carried):
    """The decision a line answer repeated: a reject stays a defect opinion; a pass given to another photo is nobody's
    word about this one."""
    if not isinstance(carried, dict) or carried.get("decision") != DEFECT:
        return []
    return [dict(rev=0, kind=CARRIED, actor=carried.get("reviewer"), at=carried.get("reviewedAt"), verdict=DEFECT)]


def _photo_events(record):
    """The history rows of an inspected photo as actions. ``act`` says what each was; a row stored without it is read
    as what it certainly was."""
    events = []
    for index, row in enumerate(record.get("overrideHistory") or []):
        if not isinstance(row, dict):
            events.append(dict(rev=index + 1, kind=LEGACY, actor=None, at=None))
            continue
        name, decision, previous, act = row.get("event"), row.get("decision"), row.get("previous"), row.get("act")
        event = dict(rev=row.get("revision", index + 1), actor=row.get("actor"), at=row.get("at"), pid=row.get("pid"),
                     decision=decision, event=name, previous=previous)
        if isinstance(act, dict) and act.get("kind"):
            event.update(kind=act["kind"], verdict=act.get("verdict"), target=act.get("target"), via=act.get("via"),
                         opinion=act.get("opinion"), sorting=bool(act.get("sorting")), unverified=bool(act.get("unverified")))
            if act["kind"] == CARRIED:
                event["verdict"] = decision
        elif name == "settlement":
            event.update(kind=SETTLE, verdict=decision)
        elif name == "decision" and decision is not None:
            # The first row can be a repeat, which an earlier version wrote as a decision.
            event.update(kind=DECIDE, verdict=decision, unverified=event["rev"] == 1)
        elif name in ("decision", "disagreement"):
            event.update(kind=DISAGREE, verdict=previous, opinion=row.get("opinion"))
        elif name == "undo" and row.get("actor") == "server":
            event.update(kind=RETURN)
        else:
            event.update(kind=LEGACY)
        event["sorting"] = event.get("sorting") or bool(record.get("sorting") and event.get("verdict") not in (GOOD, DEFECT))
        events.append(event)
    return events


def _with_agreements(events, record, run, results):
    """The second person's agreements, which the catalogue keeps, at the place in the history where they were given."""
    found = []
    for event in events:
        if event.get("event") != "decision" or not event.get("decision") or not event.get("at"):
            continue
        key = f"second/inspection/{run}-{event['pid']}/{event['rev']}"
        check = results.get(key)
        row = dict(event="decision", decision=event["decision"], actor=event["actor"], at=event["at"], pid=event["pid"])
        if review_claims.second_check_matches(check, key, run, row) and check["action"] == "agree":
            found.append(dict(rev=event["rev"], kind=AGREE, actor=check["who"], at=check["at"], verdict=event["decision"],
                              sorting=event.get("sorting")))
    merged = list(events)
    for agreement in found:
        given = _instant(agreement["at"])
        place = next((i for i, event in enumerate(merged) if (_instant(event.get("at")) or given) > given), len(merged))
        merged.insert(place, agreement)
    return merged


def _instant(text):
    try:
        moment = datetime.fromisoformat(text)
    except (TypeError, ValueError):
        return None
    return moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)


def _says(event):
    """``(opinion, stated)`` of one action."""
    kind, verdict = event["kind"], event.get("verdict")
    if event.get("sorting"):
        return None, False
    if kind in (DECIDE, AGREE, SETTLE):
        if verdict == GOOD:
            return GOOD, not event.get("unverified")
        return (DEFECT, True) if verdict == DEFECT else (None, False)
    if kind == CARRIED:
        return (DEFECT, False) if verdict == DEFECT else (None, False)
    if event.get("opinion") in (GOOD, DEFECT):
        return event["opinion"], True
    # A dispute without words of its own: against a pass it is a defect opinion, against a reject it says nothing.
    disputed = verdict if kind == DISAGREE else event.get("previous")
    against_pass = disputed == GOOD and event.get("via") != "decide"
    return (DEFECT, False) if against_pass else (None, False)


def _standing(events):
    live = []   # (key, revision, Opinion), oldest first
    for event in events:
        kind, name = event["kind"], _name(event.get("actor"))
        if kind == RETURN:
            continue   # the server's own act: nobody changed their mind
        if kind == UNDO:
            live = [entry for entry in live if not (entry[1] == event.get("target") and name and entry[0] == name
                                                    and entry[2].act not in (AGREE if _photo(event) else None, CARRIED))]
            continue
        if kind == LEGACY:
            if name and live and live[-1][0] == name:
                live.pop()   # an earlier version's undo takes back the latest action, which was this person's own
                continue
            state = event.get("state") or {}
            if (state.get("humanVerdict") or state.get("decision")) == DEFECT and not any(
                    entry[2].opinion == DEFECT for entry in live):
                # What that version left standing, whoever said it.
                holder = state.get("reviewer")
                live.append((_name(holder) or object(), event["rev"], _opinion(
                    dict(event, actor=holder), (DEFECT, False))))
        if name is None and _says(event)[0] is None:
            continue
        live.append((name or object(), event["rev"], _opinion(event, _says(event))))
    held = {}
    for key, _, given in live:
        before = held.get(key)
        if before is not None and given.act in (DISAGREE, LEGACY) and (
                given.opinion is None or given.opinion == before.opinion and before.stated):
            continue   # disputing someone else's decision does not take back what the person said themselves
        held.pop(key, None)
        held[key] = given
    return tuple(held.values())


def _photo(event):
    return "event" in event


def _opinion(event, says):
    actor = event.get("actor")
    name = _name(actor)
    return Opinion(person=name, identified=name is not None and name not in NOBODY, opinion=says[0], stated=says[1],
                   act=event["kind"], revision=event["rev"], at=event.get("at"))
