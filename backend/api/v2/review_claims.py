"""Resolve effective review ownership consistently at every access boundary."""

import json
import logging
import sqlite3
from collections import deque
from contextlib import nullcontext
from datetime import datetime, timedelta, timezone
from typing import Literal

from pydantic import BaseModel

from .errors import ApiV2Error

CLAIM_TTL = timedelta(minutes=30)


class ExpectedReviewClaim(BaseModel):
    claimedBy: str
    claimedAt: datetime


ClaimGuard = ExpectedReviewClaim | Literal["mine"] | None


def expert_requests(state, photo_id):
    """Pending questions keyed by review item, including an earlier single request."""
    saved = state.get("expertFlags", {}).get(photo_id)
    if saved is None:
        return {}
    if "requests" in saved:
        return saved["requests"]
    return {f"expert/{photo_id}": saved}


def may_confirm(first, actor):
    """The person who made a decision, or asked for one, never confirms it. An unknown first person cannot be
    told apart from the second, so nobody confirms that either. One rule for every two-person check, read as the
    settlement reads it (``verdicts.two_people``)."""
    from .verdicts import two_people

    return two_people(first, actor)


def needs_label(photo, task=None):
    """Same completion rule for the queue and its exclusive editing claim.

    A sorted photo rejected before 2026-12-24 kept ``reviewed`` without a label: it needs one again."""
    return (not photo.get("reviewed", bool(photo.get("label"))) or bool(photo.get("pendingLabel"))
            or (task in ("classification", "anomaly") and photo.get("label") is None))


def reconcile_label_claims(db, state, task=None):
    """End only finished editing claims, in the catalogue transaction that saves the label.

    Previously a completed task disappeared from the manager's list but still blocked corrections
    until expiry. Filter that state in old catalogues too, without scanning the whole photo table.
    Expert reviews and independent checks have their own explicit decision events.
    """
    claims = state.get("reviewClaims")
    if not claims:
        return
    photos = state.get("photos")
    if photos is None and state.get("labelClaimsReconciled"):
        return
    for item in tuple(claims):
        kind, _, pid = item.partition("/")
        if kind == "photo":
            if photos is not None:
                photo = photos.get(pid)
            else:
                row = db.execute("SELECT body FROM photos WHERE id=?", (pid,)).fetchone()
                photo = json.loads(row[0]) if row else None
            if photo is None or not needs_label(photo, task):
                del claims[item]
        elif kind == "proposal":
            from .prelabel import batches_for
            batches = batches_for(db, pid)
            if batches and batches[0].get("confirmedAt"):
                del claims[item]
    if photos is not None:
        state["labelClaimsReconciled"] = True


def require_expected(claim, user, expected: ClaimGuard):
    """A handoff targets a particular assignment, even when the same person took it again."""
    if expected is None:
        return
    if expected == "mine":
        matches = claim.get("owner") == user
    else:
        matches = (claim.get("owner") == expected.claimedBy
                   and datetime.fromisoformat(claim["at"]) == expected.claimedAt)
    if not matches:
        raise ApiV2Error(409, "review_claim_changed", "검토 배정이 바뀌었습니다. 맡은 사람과 시각을 다시 확인하십시오.")


def require_for_undo(claim, user, expected: ClaimGuard):
    """An undo needs no claim: the revision it names proves that nobody acted since, and the claim taken for the decision
    ended with it. A request that still names that claim of ``user``'s own (a page from before) is taken like one without.
    Who holds the item now is asked as for every other action."""
    if expected is not None and expected != "mine" and expected.claimedBy != user:
        require_expected(claim, user, expected)


def utc_now():
    return datetime.now(timezone.utc)


def expires_at(claim):
    return datetime.fromisoformat(claim["at"]) + CLAIM_TTL if claim else None


_unread = set()   # the claims that cannot be read and that the log named: once each, and not without end


def _says_who_and_when(item, claim):
    """Does the claim say who took it and when, so that its end can be computed (``expires_at``: not for a time at the end
    of the calendar, J4-8)? One that does not holds nobody off: its item is assigned again."""
    try:
        if claim["owner"].strip() and expires_at(claim).tzinfo is not None:
            return True
    except (AttributeError, KeyError, OverflowError, TypeError, ValueError):
        pass
    if item not in _unread and len(_unread) < 100:
        _unread.add(item)
        logging.getLogger(__name__).warning("Who took the review item %s and when cannot be read: it is assigned again", item)
    return False


def active_claim(state, item, at=None):
    claim = state.get("reviewClaims", {}).get(item)
    if not isinstance(claim, dict):
        # Legacy claims had no acquisition time and could otherwise block edits forever.
        return {}
    if not _says_who_and_when(item, claim):
        return {}
    if (at or utc_now()) >= expires_at(claim):
        return {}
    from .shared_cards import personal, until
    personal()   # its owner is shown the item, and nobody else
    until(expires_at(claim).timestamp())   # an answer that says who holds it is another one from then on
    return claim


# What a second person's answer about an inspected photo holds, exactly, as two spans of earlier versions stored it
# (``review_queue.review_action``): from 8a602e10e (2026-12-03) on, and with ``reasons`` from 84af5fc5b (2026-12-12) until
# 5ec5896c2 (2026-12-20), which added the second person's own ``verdict``. The published version wrote the second one.
_ANSWER = frozenset(("id", "kind", "firstReviewer", "decision", "source", "run", "runDisplayName", "photoId", "photoName",
                     "defectScore", "claimedBy", "claimedAt", "claimExpiresAt", "item", "action", "note", "who", "at"))
EARLIER_ANSWERS = (_ANSWER, _ANSWER | {"reasons"})
# The same about a photo of a trial inspection, from 89a3b7baf (2026-12-14) until 5ec5896c2, the published version included:
# the row of the queue said ``trial: True`` as well, and the answer keeps the row. Every version that wrote it wrote ``reasons``.
EARLIER_TRIAL_ANSWER = _ANSWER | {"reasons", "trial"}
# R190. The same about a class in an inspection that only sorts: the row said ``sorting: True`` as well, from the same version on.
EARLIER_CLASS_ANSWERS = (_ANSWER | {"reasons", "sorting"}, EARLIER_TRIAL_ANSWER | {"sorting"})


def _pressed(check):
    return check["action"] in ("agree", "disagree") and check["claimedBy"] == check["who"]


def earlier_answer(check):
    """Was this answer stored by a version that knew no ``verdict`` of the second person? Taken by name: exactly the keys of
    ``EARLIER_ANSWERS``, an answer of the person who held the item (nobody else could answer it). They saw the first
    decision and pressed that they agree with it, or that they do not; the first person was refused. One of any
    other form, with an empty verdict too, is none of these."""
    return isinstance(check, dict) and check.keys() in EARLIER_ANSWERS and _pressed(check)


def earlier_difference(check, trial, sorting=False):
    """Is this a different opinion that such a version stored? Also in the forms it had for a photo of a trial inspection and
    of one that only sorts, where ``trial`` and ``sorting`` say that the inspection it is about is one. (An agreement in
    these forms proves nothing: ``consents``.)"""
    if not isinstance(check, dict) or check.get("action") != "disagree":
        return False
    if earlier_answer(check):
        return True
    known = (bool(trial) and check.keys() == EARLIER_TRIAL_ANSWER) or (bool(sorting) and check.keys() in EARLIER_CLASS_ANSWERS)
    return (known and ("trial" not in check or bool(trial) and check["trial"] is True)
            and check.get("sorting", True) is True and _pressed(check))


def earlier_trial_agreement(check, trial):
    """Is this an agreement in the form that such a version had for a photo of a trial inspection, about one? It proves nothing
    toward a pass (``consents``), and a trial hands none out: known, and no answer that nobody can read."""
    return (bool(trial) and isinstance(check, dict) and check.keys() == EARLIER_TRIAL_ANSWER and check["trial"] is True
            and check["action"] == "agree" and _pressed(check))


PREFIX = "second/inspection/"


class Answers(dict):
    """The second persons' answers (``reviewResults``) as the settings of one project were read (``photo_pages.metadata``), with
    their index by photo once somebody asked for it. The settings do not say which project they are of, and a project and its
    restored copy can agree in every number: so the index stays with the answers it was made from and is nobody else's."""

    index = None   # how many answers there were, the last key, and ``{inspection: {photo: the keys}}``


def _by_photo(state):
    """The kept answers of second persons about inspected photos, by their photos, whatever they say. Asked for every record
    of a list, so the answers that were read once are sorted once (``Answers``). A new answer is added at the end, and one
    that its author took back gets a new key there (``take_answer_back``): their number and the last key say whether either
    happened since. An answer that was taken back is about nothing any more, and is not among them."""
    results = (state or {}).get("reviewResults")
    if not isinstance(results, dict) or not results:
        return {}
    kept, now = getattr(results, "index", None), (len(results), next(reversed(results)))
    if kept is not None and kept[:2] == now:
        return kept[2]
    found = {}
    for key in results:
        if isinstance(key, str) and key.startswith(PREFIX) and f"/{UNDONE}/" not in key:
            run, _, pid = key[len(PREFIX):].rpartition("/")[0].rpartition("-")
            found.setdefault(run, {}).setdefault(pid, []).append(key)
    if isinstance(results, Answers):
        results.index = *now, found
    return found


def answers_about(state, run, pid):
    """The keys of the kept answers about one inspected photo, whatever they say and whichever decision they name."""
    return _by_photo(state).get(run, {}).get(str(pid), ())


HELD_PASSES = "heldPasses"   # never stored: ``{record: reason}``, what a reader adds to the settings it holds (``held_now.Held.settings``)


def answered_photos(state):
    """The identifiers of the inspected photos about which a second person's answer is kept, whatever it says, and of those
    that are held from outside their inspection where the reader has asked for them (``held_now.Held.settings``)."""
    return sorted({f"{run}-{pid}" for run, photos in _by_photo(state).items() for pid in photos}.union((state or {}).get(HELD_PASSES, ())))


def asked_photos(state):
    """``answered_photos`` and those whose answers were all taken back: what the records keep of both
    (``opinions.agreements``)."""
    results = (state or {}).get("reviewResults")
    return sorted({key[len(PREFIX):].partition(f"/{UNDONE}/")[0].rpartition("/")[0]
                   for key in (results if isinstance(results, dict) else ()) if isinstance(key, str) and key.startswith(PREFIX)})


def answered_against(state, run, pid):
    """Does the catalogue keep an answer about this inspected photo that is anything but a second person's agreement with a
    pass? Asked where the record of the photo cannot say what became of the answer (``carried.second_rejects``)."""
    for key in answers_about(state, run, pid):
        check = state["reviewResults"][key]
        if not isinstance(check, dict) or check.get("action") != "agree":
            return True
        if earlier_trial_agreement(check, trial=True):
            check = dict(check, verdict=check.get("decision"))
        if not second_check_matches(check, key, run, dict(event="decision", decision="OK", actor=check.get("firstReviewer"),
                                                          at=check.get("at"), pid=pid)):
            return True
    return False


def earlier_differences(state):
    """``{inspection: its photos}`` with an ``earlier_difference`` as far as the answer says it. Whoever opens the inspection
    or its record compares whether it is a trial one, and one that sorts (``opinions.different``)."""
    results, found = (state or {}).get("reviewResults"), {}
    for key, check in results.items() if isinstance(results, dict) else ():
        if key.startswith("second/inspection/") and earlier_difference(check, trial=True, sorting=True):
            run, _, pid = key.removeprefix("second/inspection/").rpartition("/")[0].rpartition("-")
            if run and pid.isascii() and pid.isdecimal():
                found.setdefault(run, set()).add(int(pid))
    return found


def consents(check, first):
    """Whether a recorded second opinion is a second person's agreement with ``first``'s decision, read
    strictly: two account names, each present and not empty after trimming, that differ after trimming, and an
    agreement that carries the second person's own verdict, equal to the first decision. An agreement without a
    verdict of its own proves nothing (J2): it cannot be compared, and the decision waits as ``unmatched``. An
    agreement given after seeing the first decision stores the value agreed with (``review_queue.review_action``). The
    versions that stored none are known by their exact form (R115, ``earlier_answer``): the decision they name is the one
    agreed with."""
    from .verdicts import two_people

    if not isinstance(check, dict) or not two_people(first, check.get("who")):
        return False
    return (check.get("action") == "disagree" or earlier_answer(check)
            or check.get("verdict") is not None and check.get("verdict") == check.get("decision"))


def second_check_matches(check, key, jid, row):
    """Only a second opinion on this exact affirmative revision can be attributed to a person."""
    if not isinstance(check, dict) or row["event"] != "decision" or not row["decision"]:
        return False
    first = row["actor"]
    if (not consents(check, first)
            or check.get("action") not in ("agree", "disagree")
            or check.get("kind") != "second" or check.get("source") != "inspection"
            or check.get("id") != key or check.get("item") != key
            or check.get("run") != jid or check.get("photoId") != str(row["pid"])
            or check.get("decision") != row["decision"] or check.get("firstReviewer") != first):
        return False
    try:
        verified = datetime.fromisoformat(check.get("at"))
        original = datetime.fromisoformat(row["at"])
        return verified.tzinfo is not None and original.tzinfo is not None and verified >= original
    except (TypeError, ValueError, OverflowError):
        return False


def basis_of(opinion):
    """Whether the first person's name and opinion were displayed to the account that gave this second opinion, as it
    was stored with it: ``hidden`` (not displayed), ``readable`` (displayed, or the server cannot say that they were
    not) or ``unknown`` for an opinion of a version that did not store it. It says nothing of what the person knew."""
    kept = opinion.get("firstOpinionHidden")
    return "hidden" if kept is True else "readable" if kept is False else "unknown"   # a damaged one says nothing


BASIS_LABELS = {"hidden": "표시하지 않음", "readable": "표시했거나 확인할 수 없음", "unknown": "기록 없음"}


def photo_basis(state, jid, pid, revision):
    """``basis_of`` the latest second opinion on an inspected photo, up to decision ``revision`` (an undo can let an
    earlier decision stand). None without one."""
    found = _latest_opinion(state, jid, pid, revision)
    return None if found is None else basis_of(found)


def agreed_by(db, state, jid, pid, revision, user):
    """Whether the outcome ``agreed`` of the decision that stands rests on an agreement ``user`` gave as the second person.
    The latest stored answer alone does not say so: it can be a reject that a settlement went past, or an agreement whose
    author rejected the photo afterwards in the ordinary review. ``db``: the run; ``revision``: the photo's latest. A file
    that cannot be read that way says False: one photo's sentence never fails the list it stands in."""
    results = state.get("reviewResults")
    agreed = [number for number in range(revision, 0, -1)
              if isinstance(results, dict)
              and isinstance(found := results.get(f"second/inspection/{jid}-{pid}/{number}"), dict)
              and found.get("who") == user and found.get("action") == "agree"]
    if not agreed or agreed[0] == revision:   # an agreement with the latest entry: nobody has said anything since
        return bool(agreed)
    from . import opinions, photo_history, verdicts
    from .decision_records import ODD
    from .inspection_evidence import read as details_of

    try:
        tables = {r[0] for r in db.execute("select name from sqlite_master where type='table'")}
        if not {"status_items", "decisions", "photos"} <= tables:   # as ``_check_outcomes`` and ``_settled_outcomes`` ask
            return False
        spec = json.loads(db.execute("select spec from run").fetchone()[0]) if "run" in tables else {}
        history = photo_history.History(db, pid, photo_history.row_of(db, pid), details_of(db, pid) or {}, spec,
                                        tables=tables)
        events = opinions.from_fold(opinions.with_agreements(history.actions(), jid, pid, state, spec.get("trial"),
                                                              sorting=spec.get("mode") == "sorting"))
        mine = next((word for word in opinions.read(events).opinions if word.person == user), None)
        if mine is None or mine.act != verdicts.AGREE:
            return False   # they said something else since, or took it back
        # A settled pass rests on people's goods (``_settled_outcomes``), any other decision on the answer to itself.
        return user in opinions.settled(events)[1] or mine.revision == (history.standing()["decision"] or {}).get("rev")
    except (*ODD, sqlite3.Error):
        return False


def _latest_opinion(state, jid, pid, revision):
    results = state.get("reviewResults")
    for number in range(revision, 0, -1) if isinstance(results, dict) else ():
        if isinstance(found := results.get(f"second/inspection/{jid}-{pid}/{number}"), dict):
            return found
    return None


def agreeing(state, jid, pid, revision, first):
    """The account whose agreement is the last answer to this decision, beside the ``first`` one. None where the last answer
    is no agreement (a settlement went past it)."""
    found = _latest_opinion(state, jid, pid, revision)
    who = found.get("who") if found and found.get("action") == "agree" else None
    return who if isinstance(who, str) and who != first else None


ON = 100   # the two-person check of this release: off (0) or every pass (100)


def percent(state):
    """The two-person check as it is read everywhere: 0 (off) or 100 (every person's pass waits for a second
    person). The setting keeps its stored name and number (``secondCheckPercent``); an earlier version's 1 to 99,
    and a value that cannot be read, are read as 100. Only an absent setting or 0 is off."""
    value = (state or {}).get("secondCheckPercent", 0)
    return 0 if type(value) is int and value == 0 else ON


def second_key(kind, identifier, revision, percent):
    """The review item of a decision's second check when the check is on (``percent`` as read by ``percent``)."""
    return f"{kind}/{identifier}/{revision}" if percent == ON else None


def checking(state):
    """Whether a person's pass waits for a second person now: the check is on. Asked at the moment a pass
    would be shown, counted or handed out, from the present setting and the record itself."""
    return percent(state) == ON


def read_after(project, state):
    """The setting and the second persons' answers as they stand after the caller opened the records they are
    applied to (R6-26): a setting read before a record never counts that record's pass. A copy read earlier in the
    request is kept when nothing was saved since (the same project state revision)."""
    if project is None or state is None:
        return state
    from . import photo_pages, store
    with photo_pages.connection(project) as db:
        revision = db.execute(f"select coalesce(json_extract(body,'$.{photo_pages.REVISION}'),0) from meta").fetchone()[0]
        if revision == (state.get(photo_pages.REVISION) or 0):
            return state
        fresh, _ = photo_pages.metadata(db)
    # ``store.State``: the settings know their project's folder, where the change watch keeps what it confirmed (H8).
    return store.copied(fresh, **{key: state[key] for key in ("photos", "jobs") if key in state and key not in fresh})


def inspection_check_outcome(state, run_id, row):
    """Resolve an opinion against the exact current confirmation in a run or ledger page. A disagreement with a
    decision that stands again was taken back (``answered``): the decision waits for its second person. With
    the check on every person's decision is checked (``percent``)."""
    identifier = f"{run_id}-{row['pid']}"
    sampled = second_key("inspection", identifier, row["revision"], percent(state))
    if not sampled:
        return None
    key = f"second/{sampled}"
    results = state.get("reviewResults", {})
    if not isinstance(results, dict):
        return "unmatched"
    if key not in results:
        return "pending"
    if not second_check_matches(results[key], key, run_id, row):
        return "unmatched"
    return "pending" if not answered(results[key], "inspection") else "agreed"


def answered(check, source):
    """Whether a second check of the decision that stands is answered. Asked only about a decision that
    stands: a second person's disagreement with an inspection decision undoes it (``inspection.change_decision``),
    so when that decision stands again its second person took the disagreement back, and the decision waits for a
    second person again (in the queue and in every count, ``inspection_check_outcome``)."""
    return check is not None and not (source == "inspection" and isinstance(check, dict)
                                       and check.get("action") == "disagree")


# In the number of a second opinion whose author took it back: ``<item>/undone/<n>``. Under a number of its own it is
# no answer to anything any more, for every reader of the answers, and it stays on record.
UNDONE = "undone"


def undone_answers(state, item):
    """The answers to a second check that their authors took back, oldest first. ``undone`` says who did and when."""
    results, found = state.get("reviewResults"), []
    while isinstance(results, dict) and isinstance(
            answer := results.get(f"{item}/{UNDONE}/{len(found) + 1}"), dict):
        found.append(answer)
    return found


def take_answer_back(state, item, user, at):
    """Inside the catalogue transaction. Returns the answer, which counts no more."""
    results = state["reviewResults"]
    number = len(undone_answers(state, item)) + 1
    answer = results[f"{item}/{UNDONE}/{number}"] = dict(results.pop(item), undone=dict(who=user, at=at))
    return answer


def took_back(state, jid, pid, revision, user):
    """Whether ``user`` has taken back an agreement they gave while the photo had this number."""
    prefix, results = f"second/inspection/{jid}-{pid}/", state.get("reviewResults")
    return any(isinstance(answer, dict) and (answer.get("undone") or {}).get("who") == user
               and answer.get("afterRevision") == revision
               for key, answer in (results.items() if isinstance(results, dict) else ()) if key.startswith(prefix))


def require_records(expected, kind):
    """An undo whose sender said what they expect it to record (``undoRecords`` of the photo they were shown) records
    that or nothing. ``kind``: what it would record. ``expected`` None: they did not say."""
    from . import verdicts

    if expected == "undo" and kind == verdicts.DISAGREE:
        raise ApiV2Error(409, "undo_records_changed",
                         "되돌릴 본인의 기록이 남아 있지 않아 아무것도 기록하지 않았습니다. 최신 판정을 확인하십시오.")
    if expected == "disagreement" and kind != verdicts.DISAGREE:
        raise ApiV2Error(409, "undo_records_changed",
                         "마지막 기록이 본인의 것이어서 다른 의견으로 기록하지 않았습니다. 최신 판정을 확인하십시오.")


# A pass whose second person has not confirmed it (or whose confirmation cannot be matched) is no pass yet:
# every output shows and counts it as waiting (``unconfirmed_passes``).
UNCONFIRMED = ("pending", "unmatched")


def unconfirmed_passes(db, state, run_id, photo_ids=None):
    """The photos of a run whose pass waits for its second person, or, with the check off as well, whose record or history
    cannot be read (a pass of the model too) or whose pass a kept answer of a second person holds (``held_by_answers``)."""
    from .photo_history import unreadable

    tables = {row[0] for row in db.execute("select name from sqlite_master where type='table'")}
    odd = unreadable(db, photo_ids, tables) if "status_items" in tables else ()
    held = {row[0] for row in db.execute("""select id from status_items where id in (select value from json_each(?))
        and processed=1 and blocked=0 and pending=0 and bucket=json_quote('OK')""", (json.dumps(list(odd)),))} if odd else set()
    if not checking(state):
        return unreadable_records(db, run_id, photo_ids) | held | set(held_by_answers(db, state, run_id, photo_ids))
    waiting = {pid for pid, outcome in inspection_check_outcomes(db, state, run_id, photo_ids) if outcome in UNCONFIRMED}
    if not waiting:
        return held
    marks = ",".join("?" * len(waiting))
    return held | {row[0] for row in db.execute(f"select id from photos where decision='OK' and id in ({marks})", tuple(waiting))}


def withheld(outcome, decision):
    """Is what the first person said kept from whoever may decide second: a confirmation that waits, and a pass whose check
    cannot be matched, which a person has to decide again (``decision_records.hidden_review`` says it of a record)?"""
    return outcome == "pending" or outcome == "unmatched" and decision == "OK"


def hidden_checks(db, state, run_id, reader, photo_ids=None):
    """The confirmations by someone else that are kept from ``reader`` (``withheld``). The caller holds the run snapshot."""
    if not reader or state.get("secondCheckBlind", True) is False:
        return set()
    found = dict(inspection_check_outcomes(db, state, run_id, photo_ids, exclude_actor=reader))
    # Of a check that cannot be matched the history does not always say whose it is: the photo does.
    from .inspection_counts import decided_columns

    odd = [pid for pid, outcome in found.items() if outcome == "unmatched"] if decided_columns(db) else []
    said = {row[0]: tuple(row)[1:] for row in db.execute(
        "select id,decision,reviewer from main.photos where id in (select value from json_each(?))", (json.dumps(odd),))} if odd else {}
    return {pid for pid, outcome in found.items() if withheld(outcome, said.get(pid, (None,))[0])
            and (outcome == "pending" or said[pid][1] != reader)}


def shown_number(rows, current, told=()):
    """The number a photo's last action has for somebody who is not told that a pass waits: that of the photo as it stood
    before. ``rows``: ``(number, decision, actor is the reader)`` of its actions, oldest first; ``told``: the numbers at which
    everybody, or this reader, was shown the pass because its second person had agreed; ``current``: the real number.
    Never less than what the reader was shown before (the screens keep the newer of two answers by it). A decision that they
    knew and that is none any more reads as taken back, one number later."""
    last = max((number for number in told if number <= current), default=0)
    decided = bool(last)
    for number, decision, own in reversed(rows):
        if number <= last:
            break
        if decision != "OK" or own:
            last, decided = number, decision is not None
            break
    return min(last + decided, current)


def numbers_shown(state, run_id, pid, reader):
    """``told`` of ``shown_number``: the agreements that stand, and those that the reader gave and took back."""
    item, results = f"{PREFIX}{run_id}-{pid}/", state.get("reviewResults")
    found = [int(key.rpartition("/")[2]) for key in answers_about(state, run_id, pid)
             if isinstance(results[key], dict) and results[key].get("action") == "agree" and key.rpartition("/")[2].isdecimal()]
    return found + [answer["afterRevision"] for key, answer in (results.items() if isinstance(results, dict) else ())
                    if key.startswith(item) and isinstance(answer, dict) and (answer.get("undone") or {}).get("who") == reader
                    and type(answer.get("afterRevision")) is int]


def untold(decision, previous, own):
    """An action of somebody else that left the photo the re-check it was, like a pass against a reject that two people
    already differ about: nothing changed for a reader who is not told of it."""
    return decision is None and previous is None and not own


def shown_revisions(db, state, run_id, reader, photo_ids):
    """``{photo: shown_number}`` of these photos of a run, whose pass waits and is not told to ``reader``. The number on the
    row and the one a decision of theirs is compared with (R195): both are asked here."""
    rows = {pid: [] for pid in photo_ids}
    if db.execute("select 1 from main.sqlite_master where name='decisions' and type='table'").fetchone():
        for pid, number, decision, actor, previous in db.execute("""select pid,revision,decision,actor,previous from main.decisions
                where pid in (select value from json_each(?)) order by pid,revision""", (json.dumps(list(rows)),)):
            if not untold(decision, previous, actor == reader):
                rows[pid].append((number, decision, actor == reader))
    return {pid: shown_number(said, said[-1][0] if said else 1, numbers_shown(state, run_id, pid, reader))
            for pid, said in rows.items()}


def told_numbers(db, state, run_id, reader, decisions):
    """``{photo: number}`` for those of these photos (``{photo: its decision}``) whose last action is not told to ``reader``
    (``access.plain_reader``): a pass that waits, or one that changed nothing for them (``untold``). The number is that of
    the last action they are told of. A photo that is not in it has its own number."""
    if not reader:
        return {}
    passed = [pid for pid, decision in decisions.items() if decision == "OK"]
    hidden = hidden_checks(db, state, run_id, reader, passed) if passed else ()
    found = shown_revisions(db, state, run_id, reader, hidden) if hidden else {}
    open_ones = [pid for pid, decision in decisions.items() if decision is None]
    if open_ones and db.execute("select 1 from main.sqlite_master where name='decisions' and type='table'").fetchone():
        last, own = {}, {}
        for pid, number, decision, actor, previous in db.execute("""select pid,revision,decision,actor,previous from main.decisions
                where pid in (select value from json_each(?)) order by pid,revision""", (json.dumps(open_ones),)):
            last[pid] = number
            if not untold(decision, previous, actor == reader):
                own[pid] = number
        found.update((pid, own[pid]) for pid, number in last.items() if own.get(pid, number) != number)
        # A pass that waited and that a comparison ended since, because it cannot be matched: the photo keeps the number it was
        # shown with. The comparison can come between the list and the answer, and the real number would say that somebody acted.
        if ended := _ended_unmatched(db, state, reader, list(last)):
            found.update(shown_revisions(db, state, run_id, reader, ended))
    return found


def _ended_unmatched(db, state, reader, photo_ids):
    """``decision_records.ended_unmatched`` for photos without a decision: what each waits for is in its evidence."""
    from . import decision_records

    if not photo_ids or not db.execute("select 1 from main.sqlite_master where name='evidence' and type='table'").fetchone():
        return set()
    return decision_records.ended_unmatched(db, state, reader, dict(tuple(row) for row in db.execute(
        """select pid,case when json_valid(details) then json_extract(details,'$.returnedFor') end from main.evidence
           where pid in (select value from json_each(?))""", (json.dumps(photo_ids),))))


def _ledger(db):
    """A context with the decision ledger attached for whoever reads a run: ``db`` itself when it has it, else a
    connection of its own. None: the run is no file of a project."""
    from pathlib import Path

    from . import decision_records

    files = {name: file for _, name, file in db.execute("pragma database_list")}
    if "mes" in files:
        return nullcontext(db)
    directory = Path(files["main"]).parent.parent.parent if files.get("main") else None
    if directory is None or not (directory / decision_records.FILE).is_file():
        return None
    return decision_records.connection(directory)


def _unnamed(db, photo_ids, named, exclude_actor):
    """The passes of a person that stand in the inspection although its history names no row that a second person would
    confirm (``named``: the photos ``_check_outcomes`` has an outcome for). Ordinarily there is none but a repeat or a
    closed photo; the pass that ``exclude_actor`` gave is left out."""
    from .inspection_counts import decided_columns

    if not decided_columns(db) or not db.execute("select 1 from sqlite_master where name='status_items'").fetchone():
        return []
    return [pid for pid, reviewer in db.execute(f"""select p.id,p.reviewer from photos p join status_items s on s.id=p.id
        where p.decision='OK' and s.processed=1 and s.blocked=0 and s.pending=0 and s.bucket=json_quote('OK')
          {"" if photo_ids is None else "and p.id in (select value from json_each(?))"}""",
        () if photo_ids is None else (json.dumps(list(photo_ids)),))
        if pid not in named and (exclude_actor is None or reviewer != exclude_actor)]


def _as_recorded(db, state, run_id, found, unnamed=()):
    """The outcomes as the decision records say them. The history of the inspection answers for most, without reading
    a record. Where the record of a photo cannot be matched (an entry nobody can read, an odd answer of the second
    person, ``decision_records.unmatched``), or still waits, that is the word of every list, count and file: the photo
    is no pass on what the inspection says beside it. The same for a pass of which the inspection's history says nothing
    (``unnamed``)."""
    from . import decision_records

    ledger = _ledger(db) if found or unnamed else None
    if ledger is None:
        return found
    stricter = {}
    with ledger as book:
        ids = [pid for pid, outcome in found if outcome in ("agreed", "pending")] + list(unnamed)
        for at in range(0, len(ids), 500):
            for body, in book.execute("select body from mes.decisions where id in (select ?||'-'||value from json_each(?))",
                                      (run_id, json.dumps(ids[at:at + 500]))):
                record = decision_records.record_recovery.readable(body)
                if record is None or record.get("humanVerdict") is None:
                    continue   # another condition of a pass holds such a photo (``pass_stops``)
                outcome = decision_records.current_check(record, state)
                if outcome in UNCONFIRMED:
                    stricter[record.get("rowId")] = outcome
    return [(pid, stricter.get(pid, outcome) if outcome != "pending" or stricter.get(pid) == "unmatched" else outcome)
            for pid, outcome in found] + [(pid, stricter[pid]) for pid in unnamed if pid in stricter]


def unreadable_records(db, run_id, photo_ids=None):
    """The photos of a run that a stored record calls a pass although an entry of its history cannot be read
    (``decision_records.legible``): no pass with the two-person check off as well."""
    from . import decision_records

    if photo_ids is not None and not photo_ids:
        return set()
    if photo_ids is None:
        photo_ids = [row[0] for row in db.execute("select id from photos where decision='OK'")]
    ledger = _ledger(db) if photo_ids else None
    if ledger is None:
        return set()
    with ledger as book:
        return {int(identifier.rpartition("-")[2]) for identifier, in book.execute(
            f"""select id from mes.decisions where id in (select ?||'-'||value from json_each(?)) and json_valid(body)
                and json_extract(body,'$.verdict')='합격' and {decision_records.ILLEGIBLE}""",
            (run_id, json.dumps(list(photo_ids))))}


def held_by_answers(db, state, run_id, photo_ids=None):
    """``{photo: reason}`` of the photos of a run that a person passed and that a kept answer of a second person holds with
    the two-person check off as well (``decision_records.held_by_answer``)."""
    from . import decision_records

    results = state.get("reviewResults")
    if not isinstance(results, dict) or not results or "decisions" not in {row[0] for row in db.execute(
            "select name from sqlite_master where type='table'")}:
        return {}
    asked = None if photo_ids is None else set(photo_ids)
    answered = [int(pid) for pid in _by_photo(state).get(run_id, ()) if pid.isascii() and pid.isdecimal() and len(pid) < 19]
    pids = [pid for pid, in db.execute("""select id from photos where decision='OK' and id in (select value from json_each(?))
                                          order by id""", (json.dumps(answered),)) if asked is None or pid in asked]
    ledger = _ledger(db) if pids else None
    if ledger is None:
        return {}
    with ledger as book:
        found = book.execute("select id,body from mes.decisions where id in (select ?||'-'||value from json_each(?))",
                             (run_id, json.dumps(pids))).fetchall()
    records = ((int(identifier.rpartition("-")[2]), decision_records.record_recovery.readable(body)) for identifier, body in found)
    return {pid: reason for pid, record in records
            if record is not None and (reason := decision_records.held_by_answer(record, state))}


def inspection_check_outcomes(db, state, run_id, photo_ids=None, *, ordered=False, exclude_actor=None):
    """``_check_outcomes``, as the decision record says them (``_as_recorded``)."""
    if not checking(state) or photo_ids is not None and not photo_ids:
        return
    found = list(_check_outcomes(db, state, run_id, photo_ids, ordered=ordered, exclude_actor=exclude_actor))
    named = found if exclude_actor is None else _check_outcomes(db, state, run_id, photo_ids)
    said = _as_recorded(db, state, run_id, found, _unnamed(db, photo_ids, {pid for pid, _ in named}, exclude_actor))
    yield from sorted(said) if ordered and len(said) > len(found) else said


def _check_outcomes(db, state, run_id, photo_ids=None, *, ordered=False, exclude_actor=None):
    """Sample the current confirmations, optionally only the visible page.

    Use the run's compact journal and status index, without reading model results or another run (a decision
    without history rows is found through the index of decided photos, ``inspection_counts.DECIDED_INDEX``).
    Undone, superseded and carried confirmations do not ask for a new opinion. Historical opinions belong only
    to the report history.
    """
    if not checking(state) or (photo_ids is not None and not photo_ids):
        return
    tables = {r[0] for r in db.execute("select name from sqlite_master where type='table'")}
    if "status_items" not in tables:
        return
    # A person's decision an earlier version left without any history row cannot be matched with a second
    # person's check: it is ``unmatched``, as the decision record says of it (``decision_records.current_check``),
    # so no count, list or copy treats as a pass what the record shows as waiting. A repeated decision (its
    # evidence names the inspection it repeated) is the original's, checked there.
    unread = []
    from .inspection_counts import DECIDED_INDEX, decided_columns

    # A photos table of an early version that does not record who decided has no person's decision to find here
    # (a decision without an author is not asked about, as below).
    if "photos" in tables and decided_columns(db):
        indexed = db.execute("select 1 from sqlite_master where type='index' and name=?", (DECIDED_INDEX,)).fetchone()
        legacy = f"""select p.id, p.reviewer from photos p {f"indexed by {DECIDED_INDEX}" if indexed else ""}
                     join status_items s on s.id=p.id
                     where p.decision is not null and trim(p.decision)!='' and coalesce(p.reviewer,'')!=''
                       and s.blocked=0 and s.pending=0 and s.processed=1 and s.bucket=json_quote(p.decision)
                       {"and not exists (select 1 from decisions d where d.pid=p.id)" if "decisions" in tables else ""}
                       {"and not exists (select 1 from evidence e where e.pid=p.id and json_extract(e.details,'$.sourceRun') is not null)"
                        if "evidence" in tables else ""}"""
        if photo_ids is not None:
            legacy += " and p.id in (" + ",".join("?" for _ in photo_ids) + ")"
        unread = [(pid, "unmatched") for pid, reviewer in db.execute(legacy, photo_ids or ()) if reviewer != exclude_actor]
    if "decisions" not in tables:
        yield from unread
        return
    odd = _unread_actions(db, tables, photo_ids)
    unread += [(pid, "unmatched") for pid in odd]
    # J5: a pass on a photo whose history holds a manager's settlement is checked by who stands behind it, as the
    # decision record says (``decision_records.settled_check``); its exact revision is not asked about.
    settled = {pid: (outcome, own) for pid, outcome, own in _settled_outcomes(db, state, run_id, tables, photo_ids,
                                                                              exclude_actor)
               if outcome is not None and pid not in odd}
    unread += [(pid, outcome) for pid, (outcome, own) in settled.items() if not own]
    if unread and ordered:
        # One stream ordered by photo, as the caller asked.
        found = sorted([*unread, *_journal_outcomes(db, state, run_id, tables, photo_ids, ordered, exclude_actor,
                                                    skip=settled.keys() | odd)])
        yield from found
        return
    yield from unread
    yield from _journal_outcomes(db, state, run_id, tables, photo_ids, ordered, exclude_actor, skip=settled.keys() | odd)


def settled_waiting_for(db, state, run_id, photo_ids, user):
    """The photos whose settled pass waits for one more person's good, which ``user`` may give (J5): nobody whose good
    stands on it already, as in their list (``review_queue.entries``)."""
    if not checking(state) or not photo_ids:
        return set()
    tables = {r[0] for r in db.execute("select name from sqlite_master where type='table'")}
    if not {"status_items", "decisions"} <= tables:
        return set()
    return {pid for pid, outcome, own in _settled_outcomes(db, state, run_id, tables, photo_ids, user)
            if outcome in UNCONFIRMED and not own}


def _settled_outcomes(db, state, run_id, tables, photo_ids, exclude_actor):
    """``(pid, outcome, own)`` for every photo of the run that a person passed and whose history holds a settlement:
    the outcome of ``opinions.settled`` (None: no settlement stands; the exact check applies then). ``own``: the
    pass stands on the good of ``exclude_actor`` too, so it is neither hidden from them nor asked of them."""
    import json

    from . import opinions, photo_history
    from .inspection_evidence import read as details_of

    sql = """select distinct d.pid from decisions d join photos p on p.id=d.pid join status_items s on s.id=d.pid
             where d.event='settlement' and p.decision='OK' and s.blocked=0 and s.pending=0 and s.processed=1"""
    if photo_ids is not None:
        sql += " and d.pid in (" + ",".join("?" for _ in photo_ids) + ")"
    if "photos" not in tables:
        return
    pids = [row[0] for row in db.execute(sql, photo_ids or ())]
    if not pids:
        return
    spec = json.loads(db.execute("select spec from run").fetchone()[0]) if "run" in tables else {}
    if spec.get("mode") == "sorting":
        return
    from .decision_records import ODD, uninterpreted

    for pid in pids:
        try:
            history = photo_history.History(db, pid, photo_history.row_of(db, pid), details_of(db, pid) or {}, spec,
                                            tables=tables)
            outcome, people = opinions.settled(opinions.from_fold(opinions.with_agreements(
                history.actions(), run_id, pid, state, spec.get("trial"))))
        except ODD:   # one photo: its pass is held, as its record says (``decision_records.current_check``)
            outcome, people = uninterpreted(dict(runId=run_id, rowId=pid)), set()
        yield pid, outcome, exclude_actor is not None and exclude_actor in people


def _unread_actions(db, tables, photo_ids):
    """The photos where a person's decision stands that is no reject, with an action in the history that nobody can read
    (``photo_history.unreadable``): nobody can say which decision a second person would have to confirm. A reject stays
    one without it."""
    from .photo_history import unreadable

    odd = unreadable(db, photo_ids, tables) if {"photos", "status_items"} <= tables else ()
    return {row[0] for row in db.execute(
        """select p.id from photos p join status_items s on s.id=p.id
           where p.id in (select value from json_each(?)) and trim(p.decision)!='' and p.decision!='NG'
             and s.blocked=0 and s.pending=0 and s.processed=1 and s.bucket=json_quote(p.decision)""",
        (json.dumps(list(odd)),))} if odd else set()


def _journal_outcomes(db, state, run_id, tables, photo_ids, ordered, exclude_actor, skip=()):
    from .photo_history import kept

    sql = """select d.pid, d.revision, d.event, d.decision, d.actor, d.at
             from decisions d join status_items s on s.id=d.pid
             where d.event='decision' and d.revision>0
               and trim(d.decision)!='' and s.blocked=0 and s.pending=0 and s.processed=1
               and s.bucket=json_quote(d.decision)"""
    if "decision_actions" in tables:
        # The decision that stands is the one to check. An undo can bring an earlier decision back (verdicts
        # rule 2): undo rows and the actions they took back come after it without replacing it.
        # A repeated decision (the first row a repeat gets, ``photo_history.carried_row``) is the original's,
        # checked there; an undo that brings it back does not make it a new confirmation to check here.
        sql += f""" and not exists (select 1 from decision_actions c where c.pid=d.pid and c.revision=d.revision
                                     and {kept("c", "kind")}='carried')
               and not exists (select 1 from decision_actions u where u.pid=d.pid
                                     and {kept("u", "kind")}='undo'
                                     and {kept("u", "target")}=d.revision)
               and not exists (select 1 from decisions newer
                               where newer.pid=d.pid and newer.revision>d.revision
                                 and not exists (select 1 from decision_actions a where a.pid=newer.pid
                                                 and a.revision=newer.revision and {kept("a", "kind")}='undo')
                                 and not exists (select 1 from decision_actions u where u.pid=newer.pid
                                                 and {kept("u", "kind")}='undo'
                                                 and {kept("u", "target")}=newer.revision))"""
    else:
        sql += """ and not exists (select 1 from decisions newer
                                   where newer.pid=d.pid and newer.revision>d.revision)"""
    if "decision_notes" in tables:
        sql += """ and not exists (select 1 from decision_notes n
                                   where n.pid=d.pid and n.revision=d.revision)"""
    if photo_ids is not None:
        sql += " and d.pid in (" + ",".join("?" for _ in photo_ids) + ")"
    if ordered:
        sql += " order by d.pid"
    for row in db.execute(sql, photo_ids or ()):
        if row["pid"] in skip:
            continue   # a settled pass, asked about above (``_settled_outcomes``)
        if not (row["actor"] or "").strip():
            # A decision row without its author cannot be matched with a second person: the ledger says the same
            # (``decision_records.current_check``), so the summary counts it as waiting too (R6-13).
            yield row["pid"], "unmatched"
            continue
        if row["actor"] == exclude_actor:
            continue
        if outcome := inspection_check_outcome(state, run_id, row):
            yield row["pid"], outcome


def pending_check_page(db, state, run_id, *, after, before, limit):
    """Count the current range and keep only one page, even when earlier rows have disappeared."""
    ids = deque(maxlen=limit)
    total = preceding = 0
    for pid, outcome in inspection_check_outcomes(db, state, run_id, ordered=True):
        if outcome != "pending":
            continue
        total += 1
        if before is not None:
            if pid < before:
                ids.append(pid)
                preceding = total - len(ids)
        elif pid <= after:
            preceding += 1
        elif len(ids) < limit:
            ids.append(pid)
    return list(ids), preceding, total


def first_said(outcome):
    """What a file people open says in the column of the person's verdict while that pass waits: what the first person
    said is no verdict in force, and nobody changed it to a re-check either (S59)."""
    return f"첫 판정: 합격 · {'기록 대조 필요' if outcome == 'unmatched' else '두 번째 확인 대기'}"


CHECK_LABELS = {"pending": "대기", "agreed": "동의", "disagreed": "다른 의견", "unmatched": "대조 불가"}


def inspection_check_progress(db, state, run_id, *, by_photo=None):
    """Count the same sample for every role, including the first reviewer."""
    counts = dict(pending=0, agreed=0, disagreed=0, unmatched=0)
    for pid, outcome in inspection_check_outcomes(db, state, run_id):
        counts[outcome] += 1
        if by_photo is not None:
            by_photo[pid] = CHECK_LABELS[outcome]
    return counts if any(counts.values()) else None


def inspection_check_version(state, run_id, reader=None):
    """Changes with every answer and with every one that is taken back. A claim alone does not change the report.
    ``reader``: somebody who is not told of a first opinion that waits (``access.blind_reader``). An agreement that was taken
    back would tell them of one, so it leaves the number of a photo that nobody has decided."""
    results = state.get("reviewResults", {})
    prefix = f"second/inspection/{run_id}-"
    if not isinstance(results, dict):
        return 0
    # An answer taken back counts for both, so that the number never returns to an earlier one.
    again = 0 if reader else 2
    return sum(again if f"/{UNDONE}/" in key else 1 for key in results if key.startswith(prefix))


def inspection_claims(state, run_id, username, *, second=False):
    """Only disclose this run's effective locks, never the identities of coworkers. ``second``: for a person whose list
    holds the second checks as ordinary re-checks (``review_queue.as_recheck``), also the locks of those."""
    now = utc_now()
    prefix = f"{run_id}-"
    result = {}
    for key in state.get("reviewClaims", {}):
        kind, _, reference = key.partition("/")
        if second and key.startswith("second/inspection/"):
            kind, reference = "inspection", key.removeprefix("second/inspection/").rpartition("/")[0]
        if kind not in ("inspection", "blocked") or not reference.startswith(prefix):
            continue
        photo = reference[len(prefix):]
        if not photo.isascii() or not photo.isdecimal() or result.get(photo) == "other":
            continue
        owner = active_claim(state, key, now).get("owner")
        if owner is not None:
            # A claim by a colleague on either queue blocks the same decision in access.enforce.
            result[photo] = "mine" if owner == username else "other"
    return result


def end_claim(project, state, run_id, photo_id, user):
    """The claim of ``user`` on a photo of an inspection ends when the decision it was taken for is stored: from then on
    it would only keep everybody else from the photo. ``state``: as this request read it; nothing is written when it holds
    no such claim."""
    end_claims(project, state, [f"{kind}/{run_id}-{photo_id}" for kind in ("inspection", "blocked")], user)


def end_claims(project, state, items, user):
    """``end_claim`` for any items of the review list."""
    from . import store

    if not any(active_claim(state, item).get("owner") == user for item in items):
        return
    with store.transaction(project) as now:
        for item in items:
            if active_claim(now, item).get("owner") == user:
                del now["reviewClaims"][item]


def claim_fields(claim):
    expiry = expires_at(claim)
    return {"claimedBy": claim.get("owner"), "claimedAt": claim.get("at"),
            "claimExpiresAt": expiry.isoformat() if expiry else None}
