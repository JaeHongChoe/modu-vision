"""What each person says about the part of one decision record: the one reading of a record's history into opinions.

``verdicts`` says what stands on a record. This says who holds which opinion and which disputes are open, for whoever
counts defects a person found (the field evidence), shows people's answers (the evaluation sheet) or lets a manager
settle a disagreement. Nobody else reads opinions out of a history: ``reading`` is the one derivation. The rules:

- A defect opinion stops counting only when the person who gave it takes it back (an undo of their own action, or a
  later decision of theirs), or when two other people with different, identifiable accounts have each said good in so
  many words after it (``defect_opinion_stands``). A good given before the defect opinion did not look at what it
  names; whoever says good again after it counts from there. After is the place in the order of the actions, not the
  revision and not the time on a clock (``with_agreements``, ``with_regions``). Each defect opinion is asked on its own, and a person who
  rejects again holds a new one at that place.
- After an undo a person has no standing statement on the photo: what they had said before the action they took back is
  history too, a good and a reject alike, and an open dispute of theirs. They have to say it again. A repeated reject
  stays while its author holds it on the original, and so does what an earlier version left standing. Taking a
  confirmed region back does the same to the person's earlier good; their earlier reject stays (``verdicts`` rules 1
  and 13).
- Good is never inferred. Disputing a reject, or undoing someone else's, says nothing about the part being good; an
  entry without an actor, of the server, or that cannot be read says it neither.
- A word against a pass is a defect opinion even when the person did not say defect in so many words (``stated``
  False): the safe side.
- A region of an inspected photo that a person confirms as a defect is that person's stated defect opinion on the
  photo. They take it back by answering the same region as no defect, when they hold no other confirmed region; what
  they say about the photo as a whole does not take it back, and neither does somebody else's answer to the region.
  A region decision repeated from an earlier inspection is nobody's word here. It is never favourable evidence.
- An open dispute is kept apart from the opinions. Whoever disputes a decision without saying what the part is (an
  undo pressed on someone else's decision, an entry of an earlier version) leaves the dispute open. It ends when that
  person takes it back, or states an opinion of their own after it (a decision, an agreement, a settlement, or a
  dispute with a verdict). It does not end because the disputed decision was taken back or because somebody else
  settles or agrees. One that names nobody never ends.
- An earlier version's undo did not say what it took back, so what that version stored after its last row stands frozen
  there, never as a pass (``verdicts.LEGACY``). Where that last row is a plain decision (``plain``) nobody disputed anything
  with it: it is what its author said last, and a re-check that any reviewer decides again. A good read from it is not
  stated, so it never helps to end a defect opinion.
- Three questions, three functions. Everything unfavourable (a miss, a found defect) asks ``defect_opinion_stands``.
  Everything favourable asks ``undisputed_defect_stands`` (a caught defect as evidence for automatic passes) or
  ``undisputed_good_stands`` (a reject that was not needed). While a dispute is open both answer no.
- An installation without login has one user: entries that carry the stand-in name ("process-token") are one person,
  who can replace and take back their own word, but they are never counted as an identified person. An entry without
  any name is a word of its own that nobody can take back, and it takes nothing back.
  What a site must know: people who share an installation without login cannot be told apart, so one of them can take
  back another's reject. A line that uses automatic passes needs accounts.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, replace
from datetime import datetime

from . import history_entries, review_claims, verdicts
from .verdicts import AGREE, CARRIED, DECIDE, DISAGREE, LEGACY, REGION, RETURN, SETTLE, UNDO

GOOD, DEFECT = "OK", "NG"
# Where a record keeps the second person's answers: what ``with_agreements`` reads.
KEPT = "secondOpinions"
# Written where an account name goes when nobody was logged in, and by the server itself.
NOBODY = ("process-token", "server")


@dataclass(frozen=True)
class Opinion:
    """One person's opinion that stands on a record."""
    person: str | None      # the account name as recorded; None: the entry names nobody
    identified: bool        # an account of a person: neither missing nor a stand-in for no login
    opinion: str | None     # ``OK``, ``NG``, or None: they acted and said neither (disputed a reject, chose a class)
    stated: bool            # said in so many words; False: read from what they did
    act: str                # the kind of action it comes from (``verdicts``: decide, agree, disagree, settle, carried,
                            # legacy, region)
    revision: int | str | None   # that action's revision in the history (an agreement: of the decision agreed with)
    at: str | None


@dataclass(frozen=True)
class Dispute:
    """A disagreement whose author did not say what the part is, and that is still open."""
    person: str | None
    against: str | None     # the decision disputed, as far as the entry says
    revision: int | None
    at: str | None


@dataclass(frozen=True)
class Settlement:
    """The last settlement of a manager that nobody took back, and whether somebody said otherwise after it."""
    person: str | None
    decision: str | None
    reason: str | None
    revision: int | None
    at: str | None
    disputed_since: bool    # another opinion than the settled one, or a dispute, came after it


@dataclass(frozen=True)
class Reading:
    """What people say about one record. ``opinions``: in the order they were given, at most one per person; every
    entry that names nobody is one of its own."""
    opinions: tuple
    disputes: tuple
    settlement: Settlement | None

    @property
    def counting(self):
        """The defect opinions that still count. What comes after one in ``opinions`` was said after it."""
        def answered(place, defect):
            return len({_name(o.person) for o in self.opinions[place + 1:] if o.opinion == GOOD and o.stated
                        and o.identified and _name(o.person) != _name(defect.person)}) >= 2
        return [o for place, o in enumerate(self.opinions) if o.opinion == DEFECT and not answered(place, o)]

    @property
    def defect_counts(self):
        return bool(self.counting)

    @property
    def undisputed_defect(self):
        return (not self.disputes and not any(o.opinion == GOOD for o in self.opinions)
                and any(o.opinion == DEFECT and o.act != REGION for o in self.opinions))

    @property
    def undisputed_good(self):
        return (not self.disputes and not self.counting and any(o.opinion == GOOD and o.stated for o in self.opinions))

    @property
    def can_be_settled(self):
        """People disagree: a good and a defect opinion stand together, in whatever order they came, or a dispute is
        open. True also after a settlement, which takes nobody's opinion away (``settlement`` says what it was)."""
        return bool(self.disputes) or {GOOD, DEFECT} <= {o.opinion for o in self.opinions}

    @property
    def to_settle(self):
        """Is a manager to be asked? Not for what the last settlement answered already."""
        return self.can_be_settled and (self.settlement is None or self.settlement.disputed_since)

    @property
    def settled_against(self):
        """The defect opinions that still count after a manager settled as good. The settlement is one good of the two that
        end them (``counting``), so the record waits for their author, or for the good of one more person."""
        last = self.settlement
        return [] if last is None or last.decision != GOOD or last.disputed_since else self.counting


def reading(record, state):
    """What people say about ``record``, a whole record of the decision ledger. ``state``: the project's catalogue
    state, which keeps the second person's agreement with a decision on an inspected photo. Neither has a default:
    without the state an agreement would be missing and nobody would notice."""
    return read(_events(record, state))


def agreements(record, state):
    """The second person's answers to decisions on this inspected photo that the catalogue holds now, for the record to
    keep (``field_reviews``): whatever ``with_agreements`` reads of the catalogue, each with its ``key`` there. Every one,
    also about a decision that was replaced since (it is still that person's word) and one that its author took back."""
    results = state.get("reviewResults")
    if record.get("source") == "api" or not isinstance(results, dict):
        return []   # a line record has them in its own history
    run, pid = _photo_of(record)
    found = []
    for _, _, key, row in _asked(_photo_events(record), run, pid):
        taken = ((f"{key}/{review_claims.UNDONE}/{number}", check)
                 for number, check in enumerate(review_claims.undone_answers(state, key), 1))
        found += [dict(check, key=place) for place, check in (*taken, (key, results.get(key)))
                  if review_claims.second_check_matches(check, key, run, row)]
    return found


def kept(record):
    """``state`` for whoever has the record and no catalogue (the counts of the field evidence, the trends): the answers
    as the record keeps them. They are checked like those of the catalogue (``with_agreements``)."""
    return dict(reviewResults={check.get("key") or check["id"]: {name: value for name, value in check.items() if name != "key"}
                               for check in record.get(KEPT) or ()
                               if isinstance(check, dict) and isinstance(check.get("id"), str)})


def own_words(record):
    """Did anybody answer this very record, its photo or one of its regions? (Whatever they said, also when it was taken
    back.) Otherwise the record says at most what an earlier record's decision says. Answers in a form that no version
    wrote are somebody's all the same: whether they leave a miss is for the reading of the record to say."""
    if not isinstance(record.get("regionHistory"), list) and not isinstance(record.get("regionDecisions") or [], list):
        return True
    return bool(record.get("overrideHistory") or _region_answers(record))


def whole(record):
    """Can every entry be believed that ``reading`` takes the opinions on this photo record from (``history_entries``, the
    one reader)? Any other one could have been a reject. So whoever lets a reject go for what a reading does not say, or for
    a good it says, asks this first."""
    return history_entries.whole(record, words=not record.get("sorting")) and history_entries.last_answers(record)


def disputed(record):
    """Does an inspected photo wait because people disagree about it, by the history of its own record? Such a record of a
    version before 2026-12-29 says only that the photo waits again; this version names it (``verdicts.DISPUTED``)."""
    out = verdicts.photo({}, with_regions(_photo_events(record), _region_answers(record)), {})
    return verdicts.waits_for(out) == verdicts.DISPUTED


def settlement_state(said):
    """What a screen shows a manager about a disagreement (``inspection_contract.SettlementState``), or None when there
    is neither a disagreement nor a settlement."""
    last = said.settlement
    if last is None and not said.can_be_settled:
        return None
    return dict(canSettle=said.can_be_settled, toSettle=said.to_settle,
                rejects=sum(o.opinion == DEFECT for o in said.opinions), last=last and dict(
        decision=last.decision, reason=last.reason, by=last.person, at=last.at, disputedSince=last.disputed_since))


def goods(said):
    """The identified people whose own stated good stands on the record now, one each (a ``Reading``). A dispute, an
    undo, an agreement without a verdict of its own and an entry that names nobody or no time are no good of anybody's."""
    return {o.person for o in said.opinions if o.opinion == GOOD and o.stated and o.identified and history_entries.timed(o.at)}


def goods_against_agreed(said):
    """Whose good counts already toward ending the reject that a second person agreed with (``agreed_reject_counts``): only a
    good that came after it does (``Reading.counting``). Whoever said good before it can say it again, and that one counts."""
    held = [place for place, opinion in enumerate(said.opinions) if opinion.act == AGREE and opinion in said.counting]
    return goods(said) & {opinion.person for opinion in said.opinions[max(held, default=-1) + 1:]}


def settled(events):
    """The two-person check of a pass on a record a manager settled (J5), from the record's actions in their order:
    ``(outcome, people)``. ``people``: the identified people whose own stated good stands now (``goods``) and whose last
    action is not an undo. After an undo a person has no standing statement: an undo restores nothing, also as an
    opinion (the ruling of 07:42), and an earlier version's entry that may have been an undo is read the same way.
    ``outcome``: ``agreed`` with two of them (the settlement is the manager's one good), ``pending`` with fewer, None
    when no settlement stands (``people`` is then empty). Asked only while the check is on."""
    said = read(events)
    if said.settlement is None:
        return None, set()
    last = {}
    for event in events:
        if (name := _name(event.get("actor"))) is not None:
            last[name] = event["kind"]
    people = {person for person in goods(said) if last.get(person) not in (UNDO, LEGACY)}
    return ("agreed" if len(people) >= 2 else "pending"), people


def settled_reading(record, state):
    """``settled`` of a whole record of the decision ledger (``reading``)."""
    return settled(_events(record, state))


def standing_opinions(record, state):
    """Each person's opinion that stands on ``record``, in the order they gave it (a tuple of ``Opinion``)."""
    return reading(record, state).opinions


def defect_opinion_stands(record, state):
    """Does a defect opinion about this record's part still count? The question of everything unfavourable (a miss, a
    found defect). See the rules above."""
    return reading(record, state).defect_counts


def agreed_reject_counts(record, state):
    """Does the defect opinion of a second person who agreed with a reject still count? The catalogue alone keeps it, so
    the history of the photo, from which the verdict is derived, does not say it (``decision_records.reject_agreed``)."""
    return _agreed_reject(reading(record, state))


def agreed_reject_counts_in(events, run, pid, state, trial):
    """``agreed_reject_counts`` of the photo's history in its inspection (``photo_history.History.actions``)."""
    return _agreed_reject(read(with_agreements(from_fold(events), run, pid, state, trial)))


def _agreed_reject(said):
    return any(opinion.act == AGREE for opinion in said.counting)


def undisputed_defect_stands(record, state):
    """Does a defect opinion stand that nobody speaks against, in whatever order they spoke? The question of
    everything favourable (a caught defect as evidence). False while anybody's good opinion stands, identified or
    not, while a dispute is open, and when the only defect opinions are confirmed regions."""
    return reading(record, state).undisputed_defect


def undisputed_good_stands(record, state):
    """Did people find the part good, with no defect opinion that counts and no dispute open? The question of whoever
    counts a reject that was not needed."""
    return reading(record, state).undisputed_good


def defects_that_count(events):
    """The defect opinions that count, for ``verdicts.fold`` about its own events: their revisions."""
    return [o.revision for o in read(from_fold(events)).counting]


def from_fold(events):
    """The events of ``verdicts.fold`` for ``read``. Which row of an earlier version may have been a repeat is read as
    in a record's history: the first only."""
    return [dict(event, unverified=event["rev"] == 1) if event.get("unverified") else event for event in events]


def _events(record, state):
    """The history of a record as actions, with what its first answer repeated and the second person's agreements."""
    source = record.get("source")   # one that does not say is read as an inspected photo, as everywhere else
    state.get("reviewResults")   # a caller without the state fails here also for a record that does not need it
    if source == "api":
        events = verdicts.line_events(record)
        events = _repeated(record.get("initialCarriedDecision") or record.get("carriedDecision")) + events
    else:
        events = with_regions(_photo_events(record), _region_answers(record))
        events = with_agreements(events, *_photo_of(record), state, record.get("trial"), record.get("sorting"))
    return events


def _photo_of(record):
    run, _, pid = record["decisionId"].rpartition("-")
    return record.get("runId") or run, record.get("rowId") or pid


def _name(actor):
    return actor.strip() if isinstance(actor, str) and actor.strip() else None


def _repeated(carried):
    """The decision a line answer repeated: a reject stays a defect opinion; a pass given to another photo is nobody's
    word about this one."""
    if not isinstance(carried, dict) or carried.get("decision") != DEFECT:
        return []
    return [dict(rev=0, kind=CARRIED, actor=carried.get("reviewer"), at=carried.get("reviewedAt"), verdict=DEFECT)]


def _region_answers(record):
    """What people answered about the photo's regions. A record stored before the ledger kept that history says only
    what each region's last answer was: a confirmation stands there, after everything else that was said."""
    if isinstance(record.get("regionHistory"), list):
        return record["regionHistory"]
    return [dict(id=index + 1, evidenceHash=region.get("evidenceHash"), decision="confirm", actor=region.get("reviewer"),
                 at=region.get("reviewedAt"), after=None)
            for index, region in enumerate(record.get("regionDecisions") or [])
            if isinstance(region, dict) and region.get("decision") == "confirm" and region.get("reviewedAt")
            and not region.get("sourceRun")]


def _photo_events(record):
    """The history rows of an inspected photo as actions. ``act`` says what each was; a row stored without it is read
    as what it certainly was. One that no version wrote (``history_entries.accepted``) says nothing for passing: where it is
    a reject it stays one, and otherwise it is a dispute."""
    events, words = [], not record.get("sorting")
    for index, row in enumerate(record.get("overrideHistory") or []):
        if not history_entries.accepted(row, index + 1, photo=record.get("rowId"), graded=words):
            row = row if isinstance(row, dict) else {}
            said = dict(rev=index + 1, actor=row["actor"] if history_entries.says(row.get("actor")) else None,
                        at=row["at"] if history_entries.timed(row.get("at")) else None)
            rejected = words and row.get("event") == "decision" and row.get("decision") == DEFECT
            events.append(dict(said, kind=DECIDE, verdict=DEFECT) if rejected else dict(said, actor=None, kind=LEGACY))
            continue
        name, decision, previous, act = row["event"], row["decision"], row["previous"], row.get("act")
        event = dict(rev=row["revision"], actor=row["actor"], at=row["at"], pid=row["pid"],
                     decision=decision, event=name, previous=previous)
        if isinstance(act, dict) and act.get("kind"):
            event.update(kind=act["kind"], verdict=act.get("verdict"), target=act.get("target"), via=act.get("via"),
                         opinion=act.get("opinion"), sorting=bool(act.get("sorting")), unverified=bool(act.get("unverified")),
                         repeatEnded=act.get("repeatEnded"), reason=act.get("reason"))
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
        if event["kind"] == LEGACY:
            event["plain"] = decision if name == "decision" else None
            if decision is None and previous is None:
                event.update(actor=None, unread=True)   # as ``photo_history.History`` reads it
        event["sorting"] = event.get("sorting") or bool(record.get("sorting") and event.get("verdict") not in (GOOD, DEFECT))
        events.append(event)
    return events


def _decided(event):
    """The decision a second person could answer with this row: ``(what it says, is that a class of the operator's)``. The row
    that stands frozen for an earlier version (``LEGACY``) is the decision its author made with it (``plain``): that version
    showed it as one, and the answer names its revision. Whoever reads a history for the answers beside it asks this, the
    ledger's record (``_photo_events``) and the inspection (``photo_history.History``) alike."""
    if event["kind"] == LEGACY:
        return event.get("plain"), bool(event.get("sorting") or (event.get("state") or {}).get("sorting"))
    return (event.get("verdict") if event["kind"] in (DECIDE, CARRIED) else None), bool(event.get("sorting"))


def _asked(events, run, pid):
    """The decisions of this photo that a second person could answer: ``(its index, the action, the key of an answer to it,
    that decision as ``review_claims.second_check_matches`` compares it)``. The action has the kind, the verdict and the
    class of ``_decided``."""
    for index, event in enumerate(events):
        said, named = _decided(event)
        if said and event.get("at"):
            yield (index, dict(event, verdict=said, sorting=named), f"second/inspection/{run}-{pid}/{event['rev']}",
                   dict(event="decision", decision=said, actor=event["actor"], at=event["at"], pid=pid))


def _kept(events, run, pid, results):
    """What the catalogue keeps as a second person's answer to a decision of this photo, readable or not: ``(its index, the
    action it is about, the answer, its key, that decision)`` (``_asked``)."""
    for index, event, key, row in _asked(events, run, pid):
        if key in results:
            yield index, event, results[key], key, row


def _answers(events, run, pid, results):
    """The second person's answers that are about a decision of this photo: ``(its index, the action it is about, the
    answer)`` (``_kept``)."""
    for index, event, check, key, row in _kept(events, run, pid, results):
        if review_claims.second_check_matches(check, key, run, row):
            yield index, event, check


def _taken_back(events, run, pid, state):
    """The same of the answers that their authors took back (``review_claims.undone_answers``), the oldest first."""
    for index, event, key, row in _asked(events, run, pid):
        for check in review_claims.undone_answers(state, key):
            if review_claims.second_check_matches(check, key, run, row):
                yield index, event, check


def _unclear(events, run, pid, state, trial, sorting=False):
    """The places of the decisions with a kept answer that says nothing here (R239): it cannot be matched with its decision,
    or it differs from it in a form that no version wrote, and the history holds no word of its author since."""
    for index, event, check, key, row in _kept(events, run, pid, state["reviewResults"]):
        if not review_claims.second_check_matches(check, key, run, row):
            if not (review_claims.earlier_trial_agreement(check, trial) and review_claims.second_check_matches(
                    dict(check, verdict=check["decision"]), key, run, row)):
                yield index
        elif (check["action"] == "disagree" and not review_claims.earlier_difference(check, trial, sorting)
              and not _spoke_since(events, index, check["who"])):
            yield index


def _spoke_since(events, index, person):
    return any(later["kind"] != REGION and _name(later.get("actor")) == _name(person) for later in events[index + 1:])


def good_since_unclear(record, state):
    """The people whose own stated good came after the last decision of this photo with an answer that nobody can read
    (``_unclear``), or None where there is no such answer. Two of them end what it holds, as with the two-person check on: a
    new decision and a second person who agrees with it. An answer about a decision that the history does not have (R297)
    was given at its time, for want of a place (``_known_before``)."""
    if not isinstance(state.get("reviewResults"), dict):
        return None
    events, run, pid = _photo_events(record), record.get("runId"), record.get("rowId")
    places = [events[_last_stood(events, index)]["rev"] for index in _unclear(events, run, pid, state, record.get("trial"),
                                                             record.get("sorting"))]
    known = {key for *_, key, _ in _kept(events, run, pid, state["reviewResults"])}
    places += [_known_before(events, state["reviewResults"][key]) for key in review_claims.answers_about(state, run, pid)
               if key not in known]
    if not places:
        return None
    said, last = reading(record, state), max(places)
    return {o.person for o in said.opinions if o.person in goods(said) and type(o.revision) is int and o.revision > last}


def _known_before(events, check):
    """The last entry of the history that is not certainly later than this answer: all of them where its time cannot be read."""
    at = check.get("at") if isinstance(check, dict) else None
    later = (lambda entry: history_entries.timed(entry.get("at")) and datetime.fromisoformat(entry["at"]) > datetime.fromisoformat(at)
             ) if history_entries.timed(at) else lambda entry: False
    return max((entry["rev"] for entry in events if not later(entry)), default=0)


def different(events, run, pid, state, trial, sorting=False):
    """R116. The different opinions of a second person that the published version (and those before 8c7e74bda, 2026-12-18)
    kept beside the inspection alone, where nothing in the photo's history says it: ``(index of the decision, the
    disagreement)``. That is an answer in the exact form of those versions (``review_claims.earlier_difference``; ``trial``:
    is the inspection a trial one; ``sorting``: does it only sort, R190) after which the history holds no word of that person:
    where the version entered it, or the person decided or undid something themselves, there is one, and it counts. It is a
    disagreement with that decision like any other, and its author did not say what the part is."""
    results = state.get("reviewResults")
    if not isinstance(results, dict):
        return []
    return [(index, _objection(event, check)) for index, event, check in _answers(events, run, pid, results)
            if review_claims.earlier_difference(check, trial, sorting) and not _spoke_since(events, index, check["who"])]


def _objection(event, check):
    """The entry for the different opinion ``check`` about the decision ``event``."""
    return dict(rev=f"answer@{event['rev']}", kind=DISAGREE, actor=check["who"], at=check["at"], target=event["rev"],
                verdict=event["verdict"], sorting=event.get("sorting"), via="second")


def _as_an_undo(events, run, pid, state, trial, sorting=False):
    """R295. The different opinions that the first versions (until 8c7e74bda) wrote into the history themselves, as an undo
    that does not say what it is (``LEGACY``): the photo is a re-check for it, but as that version left it, and nothing names
    the decision that is disputed, which is what holds the same picture. In the form of ``different``, one for each of
    their authors, as long as its author said nothing else since and the defect opinion in it counts: their own about a
    pass, the first person's about a reject."""
    results = state.get("reviewResults")
    if not isinstance(results, dict):
        return []
    found = {}
    for index, event, check in _answers(events, run, pid, results):
        if review_claims.earlier_difference(check, trial, sorting):
            since = [later for later in events[index + 1:] if later["kind"] != REGION and _name(later.get("actor")) == _name(check["who"])]
            if len(since) == 1 and since[0]["kind"] == LEGACY and since[0].get("plain") is None:
                found[_name(check["who"])] = index, _objection(event, check)
    if not found:
        return []
    against = {_name(opinion.person) for opinion in read(with_agreements(events, run, pid, state, trial, sorting)).counting}
    decided = {event["rev"]: event["actor"] for event in events}
    return [(index, said) for index, said in found.values()
            if _name(said["actor"] if said["verdict"] == GOOD else decided[said["target"]]) in against]


def to_enter(events, run, pid, state, trial, *, rejected, sorting=False):
    """The different opinions of a second person that a start enters into the photo's history (``carried.enter_differences``):
    those it does not hold at all, and those that it holds as an undo. Not one of these on a photo that is a reject now
    (``rejected``, R299): the undo is in its verdict already, which an entry would make a re-check. The index holds the same
    picture for it all the same (``carried.index_rows``)."""
    return different(events, run, pid, state, trial, sorting) + (
        [] if rejected else _as_an_undo(events, run, pid, state, trial, sorting))


def not_entered(record, state):
    """Is there a different opinion on this record of an inspected photo that a start still has to enter (``to_enter``)?"""
    if record.get("source") not in ("run", "watch") or not (record.get("overrideHistory") and (state or {}).get("reviewResults")):
        return False
    return bool(to_enter(_photo_events(record), record.get("runId"), record.get("rowId"), state, record.get("trial"),
                         rejected=record.get("verdict") in ("불합격", "NG"), sorting=record.get("sorting")))


def with_agreements(events, run, pid, state, trial, sorting=False):
    """The actions of an inspected photo with the second person's agreements, which the catalogue keeps, each at the
    place in the order where it was given: the catalogue says after which revision and which region answer
    (``afterRevision``, ``afterRegion``). An agreement of an earlier version says neither, and its time is no order. It
    is read against passing: an agreement with a pass came at once after that pass, one with a reject as late as it
    can have come. So is a different opinion that a version kept there alone (``different``, which asks for ``trial`` and
    ``sorting``). An
    agreement that its author took back is there with its undo right after it (``review_claims.undone_answers``): it says
    nothing any more, and neither does what they had said before it."""
    results = state.get("reviewResults")
    if not isinstance(results, dict):
        return events
    found = []
    for index, event, check in sorted([*_taken_back(events, run, pid, state), *_answers(events, run, pid, results)],
                                      key=lambda entry: entry[0]):
        if check["action"] == "agree" and (event["kind"] != LEGACY or event["verdict"] == DEFECT):
            # (A frozen pass is none, and an agreement makes it none either. One with a frozen reject is a defect opinion.)
            found.append((index, check, dict(rev=event["rev"], kind=AGREE, actor=check["who"], at=check["at"],
                                             verdict=event["verdict"], sorting=event.get("sorting"), apart=True)))
    apart = [(_last_stood(events, index), objection) for index, objection in different(events, run, pid, state, trial, sorting)]
    if not found and not apart:
        return events
    places = apart
    for index, check, agreement in found:
        after = check.get("afterRevision")
        if type(after) is int and after >= agreement["rev"]:
            region = check.get("afterRegion")
            place = _place(events, after, region if type(region) is int else 0)
        elif agreement["verdict"] == GOOD and not agreement["sorting"]:
            place = index
        else:
            place = _last_stood(events, index)
        places.append((place, agreement))
        if undone := check.get("undone"):
            places.append((place, dict(rev=agreement["rev"], kind=UNDO, actor=undone["who"], at=undone["at"],
                                       target=agreement["rev"], apart=True)))
    return _inserted(events, places)


def with_regions(events, answers):
    """The actions of an inspected photo with people's answers to its regions, each at the place in the order where it
    was given. ``answers``: the rows of the region history, oldest first (``inspection_evidence.region_answers``). One
    without its place (``after``) was given after everything else, as far as anybody can tell. A release never comes behind a
    confirmation of the same region that follows it in the history: where its place says so, the place is damaged."""
    answers, afters, confirmed = list(answers), [], {}
    for answer in reversed(answers):
        after, region = answer.get("after") if type(answer.get("after")) is int else math.inf, answer["evidenceHash"]
        if answer["decision"] == "confirm":
            confirmed[region] = min(after, confirmed.get(region, math.inf))
        else:
            after = min(after, confirmed.get(region, math.inf))
        afters.append(after)
    places = []
    for answer, after in zip(answers, reversed(afters)):
        place = _place(events, after, None) if after != math.inf else len(events) - 1
        places.append((place, dict(rev=f"region@{answer['id']}", kind=REGION, region=answer["id"], actor=answer.get("actor"),
                                   at=answer.get("at"), evidenceHash=answer["evidenceHash"], held=answer.get("held"),
                                   seq=answer.get("seq"), verdict=DEFECT if answer["decision"] == "confirm" else None)))
    return _inserted(events, places)


def _place(events, after, region):
    """The index of the last action up to revision ``after`` (and, among the region answers given at that revision, up
    to the answer ``region``; None: before them all). -1: before everything."""
    place = -1
    for index, event in enumerate(events):
        if event["kind"] == REGION:
            if region is not None and place == index - 1 and event["region"] <= region:
                place = index
        elif type(event["rev"]) is int and event["rev"] <= after:
            place = index
    return place


def _last_stood(events, index):
    """The last place at which the decision at ``index`` still stood."""
    place = index
    for end in range(index + 1, len(events)):
        standing = verdicts.fold(events[:end + 1])
        if (standing["kind"] == "decided" and standing["decision"]["rev"] == events[index]["rev"]
                or standing["kind"] == "legacy" and standing["by"]["rev"] == events[index]["rev"]
                or standing["kind"] is None and standing["returned"] is None and events[index]["kind"] == CARRIED):
            place = end
    return place


def _inserted(events, places):
    after = {}
    for place, event in places:
        after.setdefault(place, []).append(event)
    merged = list(after.get(-1, ()))
    for index, event in enumerate(events):
        merged += [event, *after.get(index, ())]
    return merged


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
    if kind == LEGACY and (plain := event.get("plain")) is not None:
        named = (event.get("state") or {}).get("sorting")   # a class of the operator's, whatever its name
        return (plain if plain in (GOOD, DEFECT) and not named else None), False
    if event.get("opinion") in (GOOD, DEFECT):
        return event["opinion"], True
    # A dispute without words of its own: against a pass it is a defect opinion, against a reject it says nothing.
    disputed = verdict if kind == DISAGREE else event.get("previous")
    against_pass = disputed == GOOD and event.get("via") != "decide"
    return (DEFECT, False) if against_pass else (None, False)


def read(events):
    """The one derivation, from the actions in their order. A pure function."""
    live = []       # (key, place, event, Opinion), oldest first
    regions = {}    # person -> the regions they confirmed as a defect and did not take back: {region: (place, event)}
    disputes = []   # (key, place, event)
    for place, event in enumerate(events):
        kind, name = event["kind"], _name(event.get("actor"))
        if verdicts.repeat_ended(event):   # the person took the repeated reject back on the original
            live = [entry for entry in live if entry[3].act != CARRIED]
        if kind == RETURN:
            continue   # the server's own act: nobody changed their mind
        if kind == REGION:
            confirmed = regions.setdefault(name or object(), {})
            before = confirmed.pop(event["evidenceHash"], None)
            if event.get("verdict") == DEFECT:
                confirmed[event["evidenceHash"]] = (place, event)
            elif before is not None and name:
                live = [entry for entry in live if not (_own_before(entry, name, before[0]) and entry[3].opinion == GOOD)]
            continue
        if kind == UNDO:
            taken = next((entry for entry in [*live, *disputes] if name and entry[0] == name
                          and entry[2]["rev"] == event.get("target")
                          and bool(entry[2].get("apart")) == bool(event.get("apart"))), None)
            if taken is not None:   # an agreement (``apart``) has the number of its decision, and an undo of its own
                live = [entry for entry in live if entry[2] is not taken[2] and not _own_before(entry, name, taken[1])]
                disputes = [entry for entry in disputes if entry[2] is not taken[2] and not _own_before(entry, name, taken[1])]
            continue
        if kind == LEGACY and event.get("unread"):
            # An entry of a line record that nobody can read: a word of nobody against passing (``verdicts.line_events``).
            live.append((object(), place, event, _opinion(dict(event, actor=None), (DEFECT, False))))
            disputes.append((object(), place, event))
            continue
        if kind == LEGACY:
            if event.get("plain") is None and name and live and live[-1][0] == name and (not disputes or disputes[-1][1] <= live[-1][1]):
                gone = live.pop()   # an earlier version's undo takes back the latest action, which was this person's own
                live = [entry for entry in live if not _own_before(entry, name, gone[1])]
                disputes = [entry for entry in disputes if entry[1] != gone[1] and not _own_before(entry, name, gone[1])]
                continue
            state = event.get("state") or {}
            if (state.get("humanVerdict") or state.get("decision")) == DEFECT and not any(
                    entry[3].opinion == DEFECT for entry in live):
                # What that version left standing, whoever said it.
                holder = state.get("reviewer")
                live.append((_name(holder) or object(), place, event, _opinion(dict(event, actor=holder), (DEFECT, False))))
        says = _says(event)
        key = name or object()
        if kind in (DISAGREE, LEGACY) and not says[1] and event.get("plain") is None:
            disputes.append((key, place, event))
        if name is None and says[0] is None:
            continue
        live.append((key, place, event, _opinion(event, says)))
    held = {}
    for key, place, event, given in live:
        before = held.get(key, (None, None))[1]
        if before is not None and given.act in (DISAGREE, LEGACY):
            if given.opinion is None:
                continue   # disputing someone else's decision does not take back what the person said themselves
            if given.opinion == before.opinion == GOOD and event.get("plain"):
                continue   # their good stands where they said it: a frozen one makes it no newer
            if given.opinion == before.opinion and before.stated:
                given = replace(given, stated=True)   # they say it again: it holds from here on
        held[key] = (place, given)
    for key, confirmed in regions.items():
        if not confirmed:
            continue
        place, event = max(confirmed.values(), key=lambda entry: entry[0])
        before = held.get(key)
        if before is not None and before[1].opinion == DEFECT:   # their reject of the photo itself, said again here
            held[key] = (max(place, before[0]), replace(before[1], stated=True))
        else:
            held[key] = (place, _opinion(event, (DEFECT, True)))
    spoke = [(key, place) for key, place, event, given in live if given.stated or event.get("plain")
             or event["kind"] in (DECIDE, AGREE, SETTLE)]
    disputes = [(place, event) for key, place, event in disputes
                if not any(who == key and at > place for who, at in spoke)]
    return Reading(tuple(given for _, given in sorted(held.values(), key=lambda entry: entry[0])),
                   tuple(Dispute(_name(event.get("actor")), event.get("verdict") or event.get("previous"), event["rev"],
                                 event.get("at")) for _, event in disputes),
                   _settlement(live, regions, disputes))


def _own_before(entry, name, place):
    """Is this an action of ``name`` from before ``place``? Neither a repeated reject nor what an earlier version left is
    one: they are no statement the person made here."""
    return entry[0] == name and entry[1] < place and entry[2]["kind"] in verdicts.OWN


def _settlement(live, regions, disputes):
    last = next(((place, event) for _, place, event, _ in reversed(live) if event["kind"] == SETTLE), None)
    if last is None:
        return None
    place, event = last
    since = ([given.opinion for _, at, _, given in live if at > place]
             + [DEFECT for confirmed in regions.values() for at, _ in confirmed.values() if at > place])
    return Settlement(_name(event.get("actor")), event.get("verdict"), event.get("reason"), event["rev"], event.get("at"),
                      any(said is not None and said != event.get("verdict") for said in since)
                      or any(at > place for at, _ in disputes))


def _opinion(event, says):
    actor = event.get("actor")
    name = _name(actor)
    return Opinion(person=name, identified=name is not None and name not in NOBODY, opinion=says[0], stated=says[1],
                   act=event["kind"], revision=event["rev"], at=event.get("at"))
