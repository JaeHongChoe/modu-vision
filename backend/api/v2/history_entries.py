"""Which entries of a record's history can be believed: the one reader of an entry.

Every entry that the verdict of an inspected photo rests on (the decision that stands, the goods behind a settled pass, a
word that ends a reject on another record, an opinion) is accepted here or nowhere. No other module looks at the number,
the author, the time, the kind or the ``act`` of an entry to say whether it is one: ``decision_records.legible`` asks for
the ledger's own verdict, ``opinions.whole`` for whoever lets a reject go for a word of the record, ``opinions`` before it
reads an entry as an action, and the queries ask the same functions (``FUNCTION``).

It is a closed list of what the versions of this program write, not a list of what is refused:

- ``event`` is one of ``KINDS``, and the ``act`` beside it is of a kind that goes with it. An entry without an ``act`` was
  written by a version before 2026-12-19, which had none: it is read as what its row says (``opinions``).
- ``revision`` is the place of the entry in the history. Every version since the first (2026-12-01) numbers the rows of a
  photo from 1 without a gap (a repeat gets its row 1 before anything is added), so no number can be above their count.
- ``pid`` is the photo of the record.
- ``actor`` is a name and ``at`` is a time with its offset. Both can be null, and nothing else, in an entry that no good
  rests on: that is how a start writes down what nobody could read (``record_recovery``). Such a word is nobody's.
- What the entry decided and what stood before it is a verdict, or null.
- What is added in some entries only (``OPTIONAL``) is absent or what the program writes there. Absent says nothing, since
  most entries have none of it.
"""
from __future__ import annotations

import json
from datetime import datetime

from .verdicts import AGREE, CARRIED, DECIDE, DISAGREE, LEGACY, RETURN, SETTLE, UNDO

KINDS = {"decision": (DECIDE, CARRIED, DISAGREE, LEGACY), "undo": (UNDO, RETURN, LEGACY),
         "disagreement": (DISAGREE, LEGACY), "settlement": (SETTLE, LEGACY)}
RESTORING = ("undo", "disagreement")   # a last row after which an earlier decision can stand (``checked_entry``)
VERDICTS = ("OK", "NG")
PASSED = ("합격", "OK")
VIA = ("second", "undo", "decide")


class _SummaryKey(str):
    """Only a summary built here can carry this key. A JSON key with the same text is never this object."""


LAST_ONLY = _SummaryKey("lastEntryOnly")  # passed as a keyword by the two summary readers


def says(value):
    """A name or a text: not blank, and one that can be written (half of a surrogate is no character)."""
    return isinstance(value, str) and bool(value.strip()) and (value.isascii() or _written(value))


def _written(value):
    try:
        return bool(value.encode())
    except UnicodeEncodeError:
        return False


# What ``strip`` takes from a text, for SQLite's ``trim``, which takes only spaces by itself.
BLANK = "char(" + ",".join(str(code) for code in range(0x3001) if chr(code).isspace()) + ")"


def blank(text, path):
    """``says`` in SQL, the other way round, of what is at ``path`` in the JSON ``text``."""
    return f"(json_type({text},'{path}') is not 'text' or trim(json_extract({text},'{path}'),{BLANK})='')"


def timed(value):
    """A time that a computer can compare: with its offset, as every version writes it."""
    if not isinstance(value, str):
        return False
    try:
        return datetime.fromisoformat(value).tzinfo is not None
    except ValueError:
        return False


def _flag(value, entry, graded):
    return value is True


def _text(value, entry, graded):
    return says(value)


def _closure(value, entry, graded):
    """A person closes a photo that could not be processed, as a reject. No pass has one."""
    return says(value) and entry.get("decision") == "NG"


def _stands(value, entry, graded):
    return value is True and entry["event"] in ("decision", "settlement")


def _length(value, entry, graded):
    return type(value) is int and value >= 0


def _target(value, entry, graded):
    """The action an undo takes back or a disagreement is about: an earlier one, or an answer to a region."""
    if isinstance(value, str):
        return value.startswith("region@") and value[7:].isdecimal()
    return type(value) is int and 0 < value and (type(entry["revision"]) is not int or value < entry["revision"])


def _verdict(value, entry, graded):
    return value in VERDICTS if graded and isinstance(value, str) else says(value)


# What only some entries have, and what it is there. ``reason``: why a manager settled, null in an entry of another kind.
# ``partChecked`` and its ``note``: a pass given on the part itself, which no request can write on a photo any more
# (``shown.refuse_part``).
OPTIONAL = dict(closureReason=_closure, visibleMs=_length, stands=_stands, partChecked=_flag, viaAssistant=_flag,
                # What a browser measured (``seen_values``): an object, whose keys no verdict rests on.
                seen=lambda value, entry, graded: isinstance(value, dict),
                note=lambda value, entry, graded: isinstance(value, str),
                reason=lambda value, entry, graded: value is None or says(value))
ACT_OPTIONAL = dict(target=_target, verdict=_verdict, opinion=_verdict, reason=_text, unverified=_flag, repeatEnded=_flag,
                    sampleUnreadable=_flag, via=lambda value, entry, graded: isinstance(value, str) and value in VIA,
                    # A category is no word about good or defect: there is none in a record that is a pass or a reject.
                    sorting=lambda value, entry, graded: value is True and not graded)
_NEEDS = {DECIDE: ("verdict",), SETTLE: ("verdict",), DISAGREE: ("verdict",), RETURN: ("reason",)}   # what that kind always says


def accepted(entry, place, *, photo=None, graded=True):
    """Is this an entry some version of the program wrote? ``place``: its place in the history from 1 on, None where only
    this one was read. ``photo``: the number of the record's photo. ``graded``: the record says good or defect, and no
    category (which can have any name)."""
    if not isinstance(entry, dict) or not isinstance(entry.get("event"), str) or entry["event"] not in KINDS:
        return False
    if type(entry.get("revision")) is not int or entry["revision"] != place and (place is not None or entry["revision"] < 1):
        return False
    if type(entry.get("pid")) is not int or photo is not None and entry["pid"] != photo:
        return False
    if not all(key in entry and (entry[key] is None or good(entry[key])) for key, good in (("actor", says), ("at", timed))):
        return False
    if not all(key in entry and (entry[key] is None or _verdict(entry[key], entry, graded)) for key in ("decision", "previous")):
        return False
    if not all(good(entry[key], entry, graded) for key, good in OPTIONAL.items() if key in entry):
        return False
    if "act" not in entry:
        return True
    act = entry["act"]
    return (isinstance(act, dict) and isinstance(act.get("kind"), str)
            and (act["kind"] in KINDS[entry["event"]] or _undo_of_another(entry, act))
            and all(key in act for key in _NEEDS.get(act["kind"], ()))
            and all(good(act[key], entry, graded) for key, good in ACT_OPTIONAL.items() if key in act)
            # A decision says the same in both places, or nothing stood after it.
            and (act["kind"] not in (DECIDE, SETTLE) or entry["decision"] in (None, act["verdict"])))


def _undo_of_another(entry, act):
    """The versions from 5b70b5e1f (2026-12-19) on called the entry ``undo`` when a person pressed undo on what somebody else
    had decided, and their act said what it was: a disagreement with it. (7e21e2b8e gave it its name; the lines without that
    commit wrote it until 2026-12-22.) It is read as one, by its ``act``, and takes nothing back. They wrote what was disputed in both places, that nothing stood afterwards, and which action it was
    about; a repeated decision, which is no action of the photo, has none."""
    return (entry["event"] == "undo" and act["kind"] == DISAGREE and act.get("via") == "undo" and entry["decision"] is None
            and entry["previous"] is not None and act.get("verdict") == entry["previous"]
            and (entry["revision"] > 1 if "target" not in act else type(act["target"]) is int))


# The same for a record of a production line, whose history has a form of its own: a decision has no ``event``, a second
# person's agreement is one too, and there is no ``pid``. (An undo of 2026-12-19 could be a disagreement as well.)
LINE_KINDS = {None: (DECIDE, AGREE), "undo": (UNDO, DISAGREE), "disagreement": (DISAGREE,), "settlement": (SETTLE,)}
LINE_OPTIONAL = dict(
    opinion=lambda value: value is None or value in VERDICTS, secondCheck=lambda value: value in ("pending", "agreed", "disagreed"),
    reason=lambda value: value is None or says(value), firstReviewer=lambda value: value is None or says(value),
    partChecked=lambda value: value is True, photoUnreadable=lambda value: value is True, note=lambda value: isinstance(value, str),
    visibleMs=lambda value: type(value) is int and value >= 0, seen=lambda value: isinstance(value, dict),
    viaAssistant=lambda value: value is True,
    # With a second opinion: was the first one not displayed to this person until then (``access.unaware``)?
    firstOpinionHidden=lambda value: isinstance(value, bool),
    # After an undo: whose decision stands again, and since when.
    restored=lambda value: isinstance(value, dict) and value.keys() == {"actor", "at"} and all(
        value[key] is None or good(value[key]) for key, good in (("actor", says), ("at", timed))))
LINE_ACT_OPTIONAL = dict(
    verdict=lambda value: value in VERDICTS, via=lambda value: value in VIA, pending=lambda value: isinstance(value, bool),
    confirms=lambda value: value is True, sampleUnreadable=lambda value: value is True,
    held=lambda value: value is None or isinstance(value, dict))


def _recovered(entry, place):
    """The reject that a start wrote into a line record nobody could read (``record_recovery.line_record``, from 17fa023ab of
    2026-12-23 until 2026-12-24): the one line entry whose ``event`` is ``decision``. It is the first of its history, names
    nobody, and is a reject like any other: nobody can take it back alone. It has the keys that start wrote and no other:
    always its time, a ``reason`` that says nothing, and no word of a second person (J6-8)."""
    return (place == 1 and timed(entry.get("at")) and type(entry.get("revision")) is int
            and entry == dict(actor=None, at=entry["at"], revision=1, event="decision", decision="NG", previous=None, reason=None,
                              act=dict(kind=DECIDE, verdict="NG")))


def of_line(entry, place):
    """Is this an entry of a line record that some version of the program wrote? Every version since the first (2026-12-03)
    gives it the number of its place. ``actor`` and ``at`` as in ``accepted``: null is nobody's word, and no pass rests on
    it (``verdicts.line``)."""
    if not isinstance(entry, dict) or not isinstance(entry.get("event"), str | None):
        return False
    if entry.get("event") not in LINE_KINDS and not _recovered(entry, place):
        return False
    if type(entry.get("revision")) is not int or entry["revision"] != place:
        return False
    if not all(key in entry and (entry[key] is None or good(entry[key])) for key, good in (("actor", says), ("at", timed))):
        return False
    if not all(key in entry and (entry[key] is None or entry[key] in VERDICTS) for key in ("decision", "previous")):
        return False
    if not all(good(entry[key]) for key, good in LINE_OPTIONAL.items() if key in entry):
        return False
    if "act" not in entry:
        return entry.get("event") != "settlement"   # always had one
    act = entry["act"]
    if not isinstance(act, dict) or act.get("kind") not in LINE_KINDS.get(entry.get("event"), (DECIDE,)):
        return False
    target = act.get("target")
    return (all(good(act[key]) for key, good in LINE_ACT_OPTIONAL.items() if key in act)
            and (target is None or type(target) is int and 0 < target < place)
            and (act["kind"] == UNDO or "verdict" in act)
            and (act["kind"] not in (DECIDE, AGREE, SETTLE) or entry["decision"] == act["verdict"]))


def signed(entry):
    """Can a person's good rest on this entry, which was ``accepted``: does it say good, and who said it and when? Nothing
    stood right after a settlement that somebody's defect opinion held; it stands once that no longer counts, and its act
    says what it was."""
    act = entry.get("act")
    if entry["event"] not in ("decision", "settlement") or not says(entry["actor"]) or not timed(entry["at"]):
        return False
    if act is None:
        return entry["decision"] == "OK"
    return (act["kind"] in (DECIDE, SETTLE) and act["verdict"] == "OK"
            and (entry["decision"] == "OK" or entry["event"] == "settlement"))


def answered(answer):
    """Can some version of the program have written this answer to a region into the record of a photo? Its own number is
    left aside: the inspection gives the answer another one (``record_recovery.lacked_answers``)."""
    return isinstance(answer, dict) and _answer(dict(answer, id=1))


def _answer(answer):
    """The same for a person's answer to one region of the photo (``inspection_evidence.region_answers``)."""
    after = answer.get("after") if isinstance(answer, dict) else None
    return (isinstance(answer, dict) and type(answer.get("id")) is int and answer["id"] > 0 and says(answer.get("evidenceHash"))
            and isinstance(answer.get("decision"), str) and answer["decision"] in ("confirm", "dismiss")
            and all(answer.get(key) is None or good(answer[key]) for key, good in (("actor", says), ("at", timed)))
            and (after is None or type(after) is int and after >= 0))


def _region(region):
    return (isinstance(region, dict) and region.get("decision") in (None, "confirm", "dismiss")
            and all(isinstance(region.get(key), str | None) for key in ("reviewer", "reviewedAt")))


def graded(row):
    """Is what people decided on this record good or defect? A sorting record says so itself; one of an earlier version
    does not, and only a record that is a pass is asked as a graded one there."""
    return not row.get("sorting") and row.get("verdict") in PASSED


def whole(row, *, words=None):
    """Is every entry of the record, and every answer to its regions, ``accepted``? ``words``: the record is asked for good
    and defect whatever its verdict is now (``graded``)."""
    history, answers = row.get("overrideHistory"), row.get("regionHistory")
    if not (isinstance(history, list | None) and isinstance(answers, list | None)):
        return False
    words = graded(row) if words is None else words
    history = history or []
    partial = row.get(LAST_ONLY) and any(key is LAST_ONLY for key in row)
    if not all(accepted(entry, None if partial else place, photo=row.get("rowId"), graded=words)
               for place, entry in enumerate(history, 1)):
        return False
    if sum("stands" in entry for entry in history) > 1:
        return False   # one decision stands
    return all(map(_answer, answers or []))


def coherent(entries, *, regions=False):
    """Do these entries belong together, each of which was ``accepted`` by itself? One value of one entry can be wrong and
    still be a valid one: the name of somebody else, a good where a reject stood. Then another entry of the history says so.
    ``regions``: people answered about the regions of the photo as well.

    - An entry began with the word that the entry before it left (not where a region was answered: that changes the word
      between two rows).
    - A disagreement leaves nothing standing, or the good it says (the second one that a held settlement waited for).
    - What it is about is somebody else's word, and it says which. (One about a repeat, which is no action of the photo, names
      nothing. What an entry without an ``act`` or one that is ``legacy`` said is not known.)
    - An undo is about an action of its own author.
    - A disagreement by a good says that good (``opinion``); one by pressing undo says nothing more.

    For the rows of an inspected photo, from the first on. It says nothing about a history whose last entries are gone."""
    for place, entry in enumerate(entries):
        act = entry.get("act") or {}
        if place and not regions and entry["previous"] != entries[place - 1]["decision"]:
            return False
        if act.get("kind") == DISAGREE and (
                entry["decision"] not in (None, act.get("opinion") if act.get("via") == "decide" else None)
                or act.get("via") in ("decide", "undo") and ("opinion" in act) != (act["via"] == "decide")):
            return False
        if act.get("kind") not in (DISAGREE, UNDO) or type(act.get("target")) is not int:
            continue
        about = entries[act["target"] - 1]
        own = says(entry["actor"]) and about["actor"] == entry["actor"]
        if own != (act["kind"] == UNDO):
            return False
        said = about.get("act") or {}
        if said.get("kind") in (UNDO, RETURN):   # nobody's word
            return False
        if act["kind"] == DISAGREE and said.get("kind", LEGACY) != LEGACY and act["verdict"] != said.get("verdict", about["decision"]):
            return False
    return True


def last_answers(row):
    """The answers to the regions as a record from before their history says them: only the last of each."""
    regions = row.get("regionDecisions") if row.get("regionHistory") is None else None
    return isinstance(regions, list | None) and all(map(_region, regions or []))


def legible(row):
    """Can everything be believed that the verdict of this record rests on: the whole history, and the entry of the good
    that stands (``signed``)? A record without any entry names nobody. One that repeats another record is asked about
    there, and a category can be called OK. A record whose name is no text, or whose regions nobody can read, was not
    written by any version (R296): it is as unknown."""
    if not whole(row) or not last_answers(row) or not isinstance(row.get("name"), str | None):
        return False
    if (row.get("humanVerdict") != "OK" or row.get("sorting") or row.get("decisionSourceRun") or row.get("carriedDecision")):
        return True
    said = checked_entry(row.get("overrideHistory"))
    return said is not None and signed(said)


def supports_good(row):
    """Does the good that a person gave on this record hold by its own history? Whoever counts or uses a person's good asks
    this, since the record says ``humanVerdict`` whatever became of its history: what the reader does not take is no evidence
    for anything. (A person's reject is never asked: it counts, also where its history is damaged.) A record of a line is
    asked for what stands on it, which reads every entry by ``of_line`` (a history that is no list is one it does not take)."""
    if row.get("source") != "api":
        return legible(row)
    from .verdicts import line

    return line(row)["humanVerdict"] == "OK"


def checked_entry(history):
    """The history entry a second person checks: the person's decision that stands. That is the last entry,
    or, when the last one let an earlier decision stand, that decision (marked ``stands`` by ``decision_records.derive``)."""
    if not history:
        return None
    last = history[-1]
    if isinstance(last, dict) and last.get("event") in RESTORING:
        return next((event for event in reversed(history) if isinstance(event, dict) and event.get("stands")), last)
    return last


# ------------------------------------------------------------------ the same for a query over ``mes.decisions``
# A function gets a stored text as its bytes: SQLite hands no other text over than UTF-8, and one lost byte in one record
# would end the whole query (``record_recovery.as_text``).

_READ = ("overrideHistory", "regionHistory", "rowId", "verdict", "humanVerdict", "sorting", "decisionSourceRun",
         "carriedDecision", "regionDecisions", "name")
FUNCTION = "history_unread"
# Asked only of a record on which somebody said something: the many that rest on the model alone have no entry to read.
UNREAD = f"""case when coalesce(json_extract(body,'$.overrideHistory'),'[]')<>'[]'
        or coalesce(json_extract(body,'$.regionHistory'),'[]')<>'[]' or json_extract(body,'$.humanVerdict') is not null
        then {FUNCTION}(cast(json_extract(body,{",".join(f"'$.{key}'" for key in _READ)}) as blob)) else 0 end"""


# A person's good that its own record does not support (``supports_good``), of the whole record.
UNSUPPORTED = "good_unsupported"
UNSUPPORTED_GOOD = f"case when json_extract(body,'$.humanVerdict')='OK' then {UNSUPPORTED}(cast(body as blob)) else 0 end"


def register(db):
    """The one reader for the queries of this connection. SQL has no twin of it that could say something else."""
    db.create_function(FUNCTION, 1, _unread, deterministic=True)
    db.create_function(UNSUPPORTED, 1, _unsupported, deterministic=True)


def _unread(raw):
    try:
        return int(not legible(dict(zip(_READ, json.loads(raw)))))
    except (RecursionError, ValueError):
        return 1   # Python reads no such number, and no such record either (``record_recovery.readable``)


def _unsupported(raw):
    try:
        return int(not supports_good(json.loads(raw)))
    except (RecursionError, ValueError):
        return 1
