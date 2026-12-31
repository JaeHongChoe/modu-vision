"""Stored records that are damaged, missing, or older than another copy of the same facts.

Three places keep what people decided about an inspected photo: the inspection file, the decision ledger and, in the
ledger's own database, the index of decisions (``carried``) and one compact row for the trends. They are written in one
transaction, so whenever they differ something was damaged, lost or restored. ``carried.ensure`` compares them at each
start; this module says what follows from a difference. The one principle: A PASS STANDS ONLY ON WHAT CAN BE SHOWN NOW.
What is missing, unreadable, older than the ledger or cannot be linked to its picture weighs like a reject of that
photo until a person has decided again. A reject is never replaced by older data.

- An inspection file that lacks actions the ledger holds is an older copy. The actions are added to its history
  (``catch_up``), and the one derivation (``verdicts``) says what stands: a reject stands again as the reject of the
  person who gave it. A pass does not: the server records a return (``BEHIND``) and the photo waits for a person. Where
  the two histories part, both are kept, and a reject of either stands.
- A ledger row that cannot be read names its photo through its key. Its text is kept apart (``set_aside``), a re-check
  stands in its place, and the row is written again from the inspection, when that can be shown to be the latest. A line
  record has no inspection: its re-check names the photo and the part as far as that can still be read, and until a
  person decides it again the count of its sample takes it for the worst it can have been.
- A reject whose picture cannot be told (``UNLINKED``) could be about any photo. While there is one, no pass is handed
  out (``pass_stops``), the project says which record it is, and each start tries again.
- A record whose inspection cannot be read (``UNAVAILABLE``) is no pass, and its rejects keep their weight.
"""
from __future__ import annotations

from collections import Counter
from datetime import datetime, timezone
import hashlib
import json
import math
import re
import sqlite3

from PIL import Image

from . import doubted_values, history_entries, inspection_evidence, photo_history, record_wait, stored_values, verdicts
from .decision_reasons import reason_details
from .original_input import INPUT_GUIDANCE

BEHIND = "record_behind"                 # the inspection and the ledger differ, or the inspection is the older one
DAMAGED = "record_damaged"               # the ledger row could not be read and could not be written again
UNMATCHED = "record_unmatched"           # the row can be read, and its history or its second check says nothing certain
UNAVAILABLE = "inspection_unavailable"   # the inspection file, or the photo in it, is not there or cannot be read
UNLINKED = "unlinked_reject"             # a reject somewhere cannot be linked to its picture
SAID = ("event", "decision", "actor", "at")   # what makes two rows of a history the same action
FACT = ("at", "model", "trial", "final", "human", "part", "name", "disputed")
# A row that is no record. For a connection that ``as_text`` was called for: a text can be JSON to SQLite and no UTF-8.
UNREADABLE = "(coalesce(case when json_valid(body) then json_type(body)='object' end,0)=0 or not is_text(cast(body as blob)))"
NO_TEXT = "\ufffd"   # in front of what is no UTF-8, so that nobody takes it for a record
AS_FOUND = "case when is_text(cast(body as blob)) then body else cast(body as blob) end"   # its bytes: every reading takes them
KEY = re.compile(r"(.+)-([1-9][0-9]{0,17})")
SKIPPED = re.compile(r"(.+)-skip-[0-9]{12,}")   # ``skip_key``
# What a line record says of the photo and of the model, and nothing about what was decided.
DESCRIBED = ("modelId", "modelVersion", "policy", "policyVersion", "photoHash", "name", "partId", "modelVerdict",
             verdicts.CAPTURE_FIELD)


def schema(db):
    # The text of ledger rows that could not be read, as it was found. ``restored``: when the row was written again.
    db.execute("""create table if not exists mes.damaged_decisions(
        id text primary key, at text, body, fact text, run text, pid integer, found text not null, restored text)""")
    db.execute("""create table if not exists mes.unlinked_words(
        id text primary key, run text, pid integer, name text, why text not null, at text not null)""")
    db.execute("create table if not exists mes.unread_runs(run text primary key, at text not null)")


_no_text = {}   # the ledgers a text was met in that is no UTF-8: {folder: (the texts, those the comparison was asked for)}


def as_text(db, directory):
    """For every connection that reads the ledger. One damaged byte makes Python refuse a whole answer of SQLite ("Could
    not decode to UTF-8"), and with it every other row. Such a text is handed out as one that is no JSON, so its record is
    one that cannot be read, and the project is compared again (``no_text``), which sets the row aside."""
    key = str(directory)

    def read(raw):
        try:
            return raw.decode()
        except UnicodeDecodeError:
            _no_text.setdefault(key, (set(), set()))[0].add(hashlib.sha256(raw).digest())
            return NO_TEXT + raw.decode(errors="backslashreplace")

    db.text_factory = read
    db.create_function("is_text", 1, lambda raw: raw is None or not read(raw).startswith(NO_TEXT), deterministic=True)
    history_entries.register(db)
    from . import waiting_records
    waiting_records.register(db)


def no_text(directory):
    """Was a text met in this ledger that is no UTF-8, since the last time this was asked? One the comparison leaves where
    it is (it is in no record) asks for no second one."""
    met, asked = _no_text.get(str(directory), ((), ()))
    if not (new := set(met) - set(asked)):
        return False
    asked |= new
    return True


def forget_text(directory):
    """The comparison replaced rows: what is met from now on is asked about again."""
    _no_text.pop(str(directory), None)


def now():
    return datetime.now(timezone.utc).isoformat()


def photo_key(identifier, home=None):
    """``(run, photo)`` of an inspected photo's record, from its key alone; None for a line record or a skipped file.
    ``home``: the folder of the inspections, for a run whose name does not have the usual form."""
    match = KEY.fullmatch(identifier) if isinstance(identifier, str) else None
    if match is None or match[1].endswith("-skip"):
        return None
    if not re.fullmatch("[a-f0-9]{32}", match[1]) and not (home is not None and (home / match[1]).is_dir()):
        return None
    return match[1], int(match[2])


def readable(body):
    """The record a ledger row holds, or None when it cannot be read as one."""
    try:
        item = json.loads(body)
    except (TypeError, ValueError, RecursionError):
        return None
    return item if isinstance(item, dict) else None


# ------------------------------------------------------------------ ledger rows that cannot be read

def keep_text(db, identifier, at, body, key):
    """Keep the text of a damaged row (``AS_FOUND``) before anything is written in its place, and what the trends knew of it."""
    known = db.execute("select 1 from mes.sqlite_master where name='trend_facts'").fetchone()
    fact = db.execute(f"select {','.join(FACT)} from mes.trend_facts where id=?", (identifier,)).fetchone() if known else None
    fact = dict(zip(FACT, fact)) if fact else None
    run, pid = key or (None, None)
    db.execute("""insert into mes.damaged_decisions values(?,?,?,?,?,?,?,null) on conflict(id) do update set
                  at=excluded.at,body=excluded.body,fact=excluded.fact,found=excluded.found,restored=null""",
               (identifier, at, body, json.dumps(fact, ensure_ascii=False) if fact else None, run, pid, now()))
    return fact


def keep_displaced(db, key, at, body, name):
    """The text of a record that is about to be written over although it is of another picture (``carried.displace``), under a
    key of its own: it is no record that has to be written again. The first one is kept, with the name its photo had."""
    db.execute("insert or ignore into mes.damaged_decisions values(?,?,?,?,null,null,?,?)",
               (key, at, body, json.dumps(dict(name=name), ensure_ascii=False), now(), now()))


def placeholder(db, identifier, at, fact, key, project_id):
    """The re-check that stands where a row cannot be read (or is gone) until it is written again."""
    fact = fact or {}
    model = fact.get("model")
    if not model and key:
        found = db.execute("""select json_extract(body,'$.modelId') from mes.decisions where id>=? and id<?
                              and json_valid(body) and id<>? limit 1""", (key[0] + "-", key[0] + ".", identifier)).fetchone()
        model = found[0] if found else None
    item = dict(decisionId=identifier, time=at or fact.get("at") or now(), project=project_id,
                source="run" if key else "api", modelId=model or "unknown", modelVersion=None, policy=None,
                policyVersion=None, photoHash=None, name=fact.get("name") or identifier, verdict="재검",
                initialVerdict="재검", initialReasons=[DAMAGED], reasons=[DAMAGED],
                reasonDetails=reason_details([DAMAGED]), humanVerdict=None, modelVerdict=None,
                regions=[], overrideHistory=[], decisionSourceRun=None, carriedDecision=None)
    if key:
        item.update(runId=key[0], rowId=key[1])
    else:
        item["firstAnswerUnknown"] = True   # nobody can say any more what the line was told (``verdicts`` rule 9)
        # A person can decide it by checking the part (``line_inference.confirmation_basis``).
        item["sourceDecisionChanged"] = dict(reason=DAMAGED, at=now(), revision=0, carriedDecision=None)
        if fact.get("part"):
            item["partId"] = fact["part"]
    if fact.get("trial"):
        item["trial"] = True
    return item


def skip_record(identifier, run, at, fact, project_id):
    """The receipt of a file that was skipped (``decision_records.skipped_frame``), as far as its key and the trends still say
    it. Nobody was given a verdict on it, so nothing waits."""
    fact, reasons = fact or {}, ["duplicate_content"]
    return dict(decisionId=identifier, runId=run, time=at or fact.get("at") or now(), project=project_id, source="watch",
                modelId=fact.get("model") or "unknown", modelVersion=None, policy=None, policyVersion=None, photoHash=None,
                name=fact.get("name") or identifier, verdict="건너뜀", reasons=reasons, reasonDetails=reason_details(reasons),
                overrideHistory=[], regions=[], discovery="scan")


def line_original(db, identifier):
    """The answer the line was given for this record, whole, as it is kept for the request key."""
    if not db.execute("select 1 from mes.sqlite_master where name='line_requests'").fetchone():
        return None
    for raw, in db.execute("""select decision from mes.line_requests where decision is not null and json_valid(decision)
                              and json_extract(decision,'$.decisionId')=?""", (identifier,)):
        item = readable(raw)
        if item and item.get("source") == "api" and item.get("verdict") in verdicts.LABEL.values():
            return item
    return None


def _line_word(db, identifier):
    """``(is the picture of this line record known, a person's word on it)`` from the index of the pictures."""
    row = db.execute("select word from mes.line_words where id=?", (identifier,)).fetchone() if db.execute(
        "select 1 from mes.sqlite_master where name='line_words'").fetchone() else None
    return row is not None, row and row[0]


def _legible(found):
    """The values of a damaged record that no byte is missing from (``readable`` of its text with a mark for each)."""
    return {key: value for key, value in found.items()
            if NO_TEXT not in json.dumps([key, value], ensure_ascii=False)} if isinstance(found, dict) else {}


def _counted(db, identifier):
    """``[(rule, was the record a miss there or did it wait for a person)]``, as the count kept it (``field_tally``)."""
    known = {name for name, in db.execute("select name from pragma_table_info('field_tally_rows','mes')")}
    if not known >= {"rule", "id", "pending", "missed"}:
        return []
    return db.execute("""select t.key,r.pending or r.missed from mes.field_tally_rows r join mes.field_tallies t on t.rule=r.rule
                         where r.id=?""", (identifier,)).fetchall()


def _sample(db, identifier, found, fact):
    """R468. The sample assignment of a line record that cannot be read, so that losing it makes no rule more favorable
    (``field_evidence.feared``): a miss that a person confirmed keeps counting, and a photo that waited keeps waiting, until a
    person decides the record again (``carried.store_line``). ``found``: what its text still says of it. The settings it was
    drawn with are left out, so it is no whole assignment and never favorable evidence. None where the record was neither,
    as the count says it, or for a ledger that keeps no such parts yet the trends (``harmless``)."""
    said, counted = _legible(found), _counted(db, identifier)
    said.pop("config", None)
    if counted:
        rules = [rule for rule, weighs in counted if weighs]
        if not rules:
            return None
        said["key"] = rules[0] if len(rules) == 1 else None   # None: one of every rule of its model, as it was before
    elif harmless(fact) and (fact["human"] or said.get("stream") != "audit"):
        return None
    return said or None


def line_record(db, identifier, stub, fact, body=None):
    """What takes the place of a line record that cannot be read: the answer kept for its request, with the reject that
    the index or the trends still know of (nobody can say whose: a manager settles it), also where the record waited because
    others said good (J6-1). The line's own answer of pass
    stands only when the trends, written with each record, say that nothing had changed it. Else a re-check. Where no answer
    was kept, what can still be read of the record itself (``body``) says which photo and which part it is, and no more."""
    original, (_, word) = line_original(db, identifier), _line_word(db, identifier)
    rejected = word in ("reject", "disputed") or word is None and bool(fact) and (fact["human"] == "NG" or bool(fact["disputed"]))
    if original is not None:
        original.setdefault("overrideHistory", [])
        untouched = bool(fact) and word is None and fact["human"] is None and (
            fact["final"] == {"합격": "P", "불합격": "F"}.get(original["verdict"], "R"))
        if untouched or original["verdict"] == verdicts.LABEL["NG"]:
            item = dict(original, initialVerdict=original["verdict"], initialReasons=stored_values.reason_codes(original.get("reasons")))
            if original.get("carriedDecision"):
                item["initialCarriedDecision"] = original["carriedDecision"]
        else:
            stub.pop("firstAnswerUnknown", None)   # it is known, and a person's good can confirm it
            item = dict(stub, **{key: original[key] for key in ("time", *DESCRIBED, "fieldAssignment") if key in original})
    else:
        found = readable(body.decode(errors="replace")) if isinstance(body, bytes) else None
        said = _legible(found)
        item = dict(stub, **{key: said[key] for key in DESCRIBED if key in said})
        if sample := _sample(db, identifier, (found or {}).get("fieldAssignment"), fact):
            item["fieldAssignment"] = sample
    if rejected:
        at = now()
        item.update(humanVerdict="NG", verdict=verdicts.LABEL["NG"], reasons=[DAMAGED], reasonDetails=reason_details([DAMAGED]),
                    # As a line decision is written: it has no ``event`` (``history_entries.LINE_KINDS``).
                    overrideHistory=[dict(actor=None, at=at, revision=1, decision="NG", previous=None,
                                          act=dict(kind=verdicts.DECIDE, verdict="NG"))])
    return item


def answered(db, item, out):
    """A person answered on a line record that could not be linked: unless they reject the part, nothing weighs any
    more, and neither does it once its picture is known."""
    if db.execute("select 1 from mes.unlinked_words where id=?", (item["decisionId"],)).fetchone() is None:
        return
    standing = out["standing"]
    good = standing["kind"] == "decided" and standing["human"] and verdicts.passes(standing["decision"])
    if good or _line_word(db, item["decisionId"])[0]:
        db.execute("delete from mes.unlinked_words where id=?", (item["decisionId"],))


def _finite(value):
    if isinstance(value, dict):
        return {key: _finite(entry) for key, entry in value.items()}
    if isinstance(value, list):
        return [_finite(entry) for entry in value]
    return None if isinstance(value, float) and not math.isfinite(value) else value


def set_aside(directory, file, home, project_id):
    """At each start, before anything else reads the ledger: every row that is no readable record is kept as it is
    beside the ledger, and a re-check takes its place, so that one damaged row keeps no other from being compared.
    That holds for every row (R467): each reader of the ledger may ask for all of them, and one that is no record ends the
    answer for the others. A line record that names no picture is listed with the rejects nobody can link (``unlink``) unless
    the trends say that no reject of a person was in it, until a person decides it. The receipt of a skipped file stays one.
    Returns how many were replaced. On a connection of its own: the ledger's own indexes read each row and refuse a
    damaged one."""
    path = directory / file
    if not path.is_file():
        return 0
    from . import operation_trends

    db = sqlite3.connect(":memory:", timeout=15, factory=record_wait.Ledger)
    try:
        as_text(db, directory)
        db.execute("attach database ? as mes", (str(path),))
        if not db.execute("select 1 from mes.sqlite_master where name='decisions'").fetchone():
            return 0
        found = db.execute(f"""select rowid,id,at,{AS_FOUND} from mes.decisions where coalesce(case when json_valid(body)
                               then json_type(body)='object' and json_extract(body,'$.decisionId')=id end,0)=0
                               or not is_text(cast(body as blob))""").fetchall()
        damaged, repaired, keys = [], [], []
        for row, identifier, at, body in found:
            item = readable(body)
            if not isinstance(identifier, str) or identifier.startswith(NO_TEXT):   # the record knows its key, or nobody
                known = item and item.get("decisionId")
                identifier = known if isinstance(known, str) and known else (
                    "unreadable-" + hashlib.sha256(f"{identifier or row}".encode()).hexdigest()[:16])
                keys.append((identifier, row))
            key = photo_key(identifier, home)
            if item is not None and item.get("decisionId") == identifier:
                repaired.append((json.dumps(_finite(item), ensure_ascii=False), identifier))   # a number no JSON has
            elif item is None or key is not None:
                damaged.append((identifier, at if isinstance(at, str) and not at.startswith(NO_TEXT) else None, body, key))
        if not damaged and not repaired:
            return 0
        db.execute("begin immediate")
        db.executemany("update or ignore mes.decisions set id=? where rowid=?", keys)
        schema(db)
        operation_trends.schema(db)
        for name, in db.execute("""select name from mes.sqlite_master where type='index' and tbl_name='decisions'
                                   and sql like '%json%'""").fetchall():
            db.execute('drop index mes."{}"'.format(name.replace('"', '""')))   # made again by the ledger's schema
        db.executemany("update mes.decisions set body=? where id=?", repaired)
        for identifier, at, body, key in damaged:
            fact = keep_text(db, identifier, at, body, key)
            skipped = SKIPPED.fullmatch(identifier)
            if skipped:
                item = skip_record(identifier, skipped[1], at, fact, project_id)
            else:
                item = placeholder(db, identifier, at, fact, key, project_id)
                if key is None:
                    item = line_record(db, identifier, item, fact, body)
            db.execute("update mes.decisions set at=?,body=? where id=?",
                       (at or item["time"], json.dumps(item, ensure_ascii=False), identifier))
            operation_trends.record(db, item)
            if key is None and not skipped and not _line_word(db, identifier)[0] and not harmless(fact):
                unlink(db, identifier, None, None, item["name"], "line")
        if damaged and db.execute("select 1 from mes.sqlite_master where name='notice_corrections'").fetchone():
            from . import decision_records
            decision_records.correction_warnings(db, changed={identifier: False for identifier, *_ in damaged})
        db.execute("commit")
        return len(damaged)
    except BaseException:
        if db.in_transaction:
            db.execute("rollback")
        raise
    finally:
        db.close()


def harmless(fact):
    """Does what the trends kept of a record (written with it) say that no person's word against a pass is in it?"""
    return bool(fact) and (fact["final"] == "P" or fact["final"] == "F" and fact["human"] is None)


# ------------------------------------------------------------------ which picture a word is about

def picture_of(root, pid, record=None):
    """The identity of a photo whose inspection lost it: from the original, when that still is the photo that was
    judged, else as the ledger kept it. None when nothing says it."""
    record = record or {}
    path = root / str(pid)
    try:
        if not path.is_symlink() and path.is_file():
            data = path.read_bytes()
            if not record.get("photoHash") or hashlib.sha256(data).hexdigest() == record["photoHash"]:
                return inspection_evidence.pixel_identity(data)
    except (OSError, SyntaxError, ValueError, Image.DecompressionBombError):
        pass
    kept = record.get("pixels")
    return kept if isinstance(kept, str) and kept else None


def record_of(db, run, pid):
    row = db.execute("select body from mes.decisions where id=?", (f"{run}-{pid}",)).fetchone()
    return (readable(row[0]) if row else None) or {}


def unlink(db, identifier, run, pid, name, why):
    db.execute("insert or replace into mes.unlinked_words values(?,?,?,?,?,?)", (identifier, run, pid, name, why, now()))


def note_unlinked(db, run, found, *, only=None):
    """``found``: ``{photo: (name, why)}``, everything of this inspection that cannot be linked now. (What is known of a
    picture by its bytes alone stays until they are met again: ``carried.linked``.)"""
    db.execute("delete from mes.unlinked_words where run=? and instr(id,'#')=0" + (" and pid=?" if only is not None else ""),
               (run,) if only is None else (run, only))
    for pid, (name, why) in found.items():
        unlink(db, f"{run}-{pid}", run, pid, name, why)


def weighing(own, disputes):
    """The photos of these index rows (``carried.index_rows``) whose word holds other passes of the same picture."""
    disputed = {tuple(row) for row in disputes}
    return [row for row in own if not row[7] and (row[4] == "NG" or (row[0], row[1]) in disputed)]


# ------------------------------------------------------------------ an inspection that is behind the ledger

def _rows(history):
    return [dict(zip(("revision", "event", "previous", "decision", "actor", "at"), row)) for row in history.rows]


def _same(mine, theirs):
    """Is this entry of the ledger the photo's own row? An author or a time that is damaged there (no version writes a blank
    or another kind) says nothing else: otherwise the person who decides the photo again would be told that its inspection
    is the older one."""
    return all(mine.get(key) == theirs.get(key) or key in ("actor", "at") and not (
        history_entries.says(theirs.get(key))) for key in SAID)


def newer(rows, entries):
    """What the ledger's history (``entries``) holds beyond the photo's own (``rows``): ``(entries, parted)``.
    ``parted``: the two differ from some action on, so neither is simply the older one."""
    common = 0
    for mine, theirs in zip(rows, entries):
        if isinstance(theirs, dict) and (mine["revision"] != theirs.get("revision") or not _same(mine, theirs)):
            break
        common += 1
    rest = [entry for entry in entries[common:] if not isinstance(entry, dict)
            or not any(_same(row, entry) for row in rows[common:])]
    return rest, bool(rest) and common < len(rows)


def lacked_answers(answers, known):
    """The answers to regions of a photo that the ledger holds (``answers``) and the inspection (``known``) does not. Both
    the writing (``_add_answers``) and the question whether an inspection is behind (``is_behind``) ask here, so nothing
    refuses an action that the comparison would not settle.

    One that no version can have written (``history_entries.answered``) is damage and says nothing: the last whole answer
    stays valid. Neither does a word for the part which the inspection does not hold although it holds a later answer: an
    older file lacks the last ones, and this one would come after them all. A confirmed defect is taken in any case."""
    def key(answer):
        return tuple(answer.get(name) for name in ("evidenceHash", "decision", "actor", "at"))

    here = Counter(key(answer) for answer in known)
    lacked = []
    for answer in filter(history_entries.answered, answers if isinstance(answers, list) else ()):
        if here[key(answer)]:
            here[key(answer)] -= 1
            lacked = [earlier for earlier in lacked if earlier["decision"] == "confirm"]
        else:
            lacked.append(answer)
    return lacked


def _against(history, events, run):
    """What the index says of the photo after ``events``: a reject that somebody's word supports (``carried.index_rows``)?"""
    from . import carried

    out = verdicts.photo(history.base, events, history.facts)
    return bool(verdicts.fold(events)["objections"]) and any((row[4], row[7]) == ("NG", 0) for row in carried.index_rows(
        run, history.pid, None, history.details, out, False)[0])


def _supported_by(record):
    """Do the entries of this record that can be read say by themselves that somebody's word against a pass stands on its
    photo? A reject of the photo needs more than a region that somebody confirmed as a defect."""
    from . import opinions

    entries, answers = (record.get(key) if isinstance(record.get(key), list) else [] for key in ("overrideHistory", "regionHistory"))
    said = opinions.read(opinions.with_regions(opinions._photo_events(dict(record, overrideHistory=entries)), [
        dict(answer, id=place) for place, answer in enumerate(filter(history_entries.answered, answers), 1)]))
    return any(one.act != verdicts.REGION or record.get("humanVerdict") != "NG" for one in said.counting)


def _rejects(record):
    """Does the record itself say that a person's reject, or a region confirmed as a defect, stands on its photo?"""
    return any(row[4] == "NG" for row in word_in(record, None, None, None)[0])


def _disputed(record):
    """... or that people differ about it (``carried.words_of`` asks the same of a deleted inspection)?"""
    from .carried import _disputed_there

    return _disputed_there(record)


def _explains(record, history, *, indexed):
    """Does the ledger's ``record`` lead by itself to a photo that waits although nobody's word stands against it? A reject
    that its author took back after another person had said good leaves the disagreement open, and the index keeps a reject
    in dispute for it. Then nothing is lost. ``indexed``: the index has that very row; without one the record's own re-check
    is asked.

    Only a history that can be read whole says so (``opinions.whole``), whose entries belong together
    (``history_entries.coherent``). An emptied one can be read too and explains nothing, and neither does one that leads to
    anything else than the record itself says: what it waits for (``reasons``, which not every version named; every one that
    knew ``BEHIND`` and ``UNMATCHED`` named these) and the regions that are confirmed on it (``regionDecisions``). A repeat
    that the server returned without saying why is no evidence for a pass (``history_entries``), but it is no reject either:
    here it is read."""
    from . import carried, opinions

    entries = record.get("overrideHistory")
    if isinstance(entries, list):
        record = dict(record, overrideHistory=[
            dict(entry, act=dict(entry["act"], reason="unnamed")) if isinstance(entry, dict) and entry.get("event") == "undo"
            and entry.get("decision") is None and entry.get("act") == dict(kind=verdicts.RETURN) else entry for entry in entries])
    if record.get("verdict") != verdicts.LABEL["REVIEW"] or not record.get("overrideHistory") or not opinions.whole(record):
        return False
    answers = record.get("regionHistory") or []
    if not history_entries.coherent(record["overrideHistory"], regions=bool(answers)):
        return False
    last = {answer["evidenceHash"]: answer["decision"] for answer in answers}
    if any(isinstance(region, dict) and region.get("decision") == "confirm" and region.get("reviewedAt") and not region.get("sourceRun")
           and last.get(region.get("evidenceHash")) != "confirm" for region in record.get("regionDecisions") or []):
        return False
    events = opinions.with_regions(opinions._photo_events(record), answers)
    out = verdicts.photo(history.base, events, {})
    reasons = stored_values.reason_codes(record.get("reasons"))
    if reasons[:1] == ["changed_evidence"] and len(reasons) > 1 and reasons[1] != verdicts.waits_for(out):
        return False
    if out["returnedFor"] in (BEHIND, UNMATCHED) and out["returnedFor"] not in reasons:
        return False
    if indexed:
        own, disputes, _ = carried.index_rows(None, None, None, None, out, False)
        return bool(disputes) and (own[0][4], own[0][7]) == ("NG", 0)
    # The undo of a version that wrote no ``act`` does not say what it left. The record does: the photo waits.
    # And a photo that the model did not pass waits by itself once nobody's word stands on it.
    standing = verdicts.fold(events)
    return out["needsReview"] or out["decision"] is None and history.base.get("verdict") == "REVIEW" or standing["kind"] == "legacy" and standing["by"].get("plain") is None


def lost_reject(db, run, pid, record, history, *, asked=False):
    """Does the project know a person's reject of this photo that neither the inspection (``history``) nor any readable entry
    of the ledger's ``record`` carries? Then something of it was damaged or an early version wrote none, and it stands as
    nobody's (``catch_up``). ``asked``: inside a change, whose own action is no trace of it.

    The index says so. It is written with the record, so what the record can still say has to explain its row: the settled
    disagreement does, for which the index has a reject too although nobody rejected the photo, and so does one whose
    reject was taken back (``_explains``). The inspection explains it with the very action (``seq``) the row was written for,
    or with what stood there then. An entry about another picture is not about this photo (``carried.displace``). Where it
    has no row the record's own verdict says it."""
    found = db.execute("select decision,sorting,seq,pixels from mes.photo_decisions where run=? and pid=?", (run, pid)).fetchone()
    disputed = False
    indexed = found is not None and db.execute(   # a row in dispute
        "select 1 from mes.photo_disputes where run=? and pid=?", (run, pid)).fetchone() is not None
    if found is None:
        # At the first start after an update there is no index yet, and a damaged one can lack the row: the record's own word.
        disputed = not (rejected := _rejects(record)) and _disputed(record)
        found = ("NG" if rejected or disputed else None, 0, None, record.get("pixels"))
    if found[0] != "NG" or found[1]:
        return False
    _, _, seq, pixels = found
    if None not in (pixels, (history.details or {}).get("pixels")) and pixels != history.details["pixels"] or _supported_by(record):
        return False
    if (indexed or disputed) and _explains(record, history, indexed=indexed):
        return False
    events = history.actions()
    numbers = [event["seq"] for event in events if type(event.get("seq")) is int]
    if seq and seq in numbers:
        return False
    if asked and numbers:
        events = [event for event in events if event.get("seq") != max(numbers)]
        numbers.remove(max(numbers))
    if seq is None:   # nothing says for which action the record was written: what stands now has to carry it
        # (A photo that waits without anybody's word, as for a withdrawn model result, has the reason of a dispute too.)
        return not _against(history, events, run) and not (
            disputed and verdicts.photo(history.base, events, history.facts)["needsReview"])
    if seq and numbers:
        end = next((place for place, event in enumerate(events) if (event.get("seq") or 0) > seq), len(events))
        return not _against(history, events[:end], run)
    # Actions of an early version have no number: one of them can be the one the row was written for.
    return not any(_against(history, events[:end], run) for end in range(len(events), 0, -1))


def _may_be_lost(db, run, pid, record):
    """The cheap question before ``lost_reject``, for every answer a person gives."""
    row = db.execute("select decision='NG' and sorting=0 from mes.photo_decisions where run=? and pid=?", (run, pid)).fetchone()
    return bool(row[0]) if row else _rejects(record) or _disputed(record)


def _history(db, pid):
    """The history of a photo as its inspection holds it now, or None: a receipt older than numbered photos has none."""
    from . import inspection

    if "id" not in {row[1] for row in db.execute("pragma main.table_info(photos)")}:
        return None
    recipe = inspection.photo_recipe(db, json.loads(db.execute("select spec from main.run").fetchone()[0]), pid)
    return photo_history.History(db, pid, photo_history.row_of(db, pid), inspection_evidence.read(db, pid), recipe)


def _was_followed(db, run):
    """Did the ledger follow the inspection when this write to it began (``carried.sync``)? Then the file holds everything
    the ledger ever knew of it."""
    return bool(db.execute("select 1 from main.sqlite_master where name='change_mark'").fetchone() and db.execute(
        "select 1 from mes.carry_runs r join main.change_mark m on m.began=r.mark where r.run=?", (run,)).fetchone())


def is_behind(db, run, pid):
    """Does the ledger hold an action of this photo, or an answer to one of its regions, that its inspection does not?
    Asked inside a change, when the inspection has the new one already. A person's reject that no readable action carries is
    one too (``lost_reject``)."""
    record = record_of(db, run, pid)
    if _may_be_lost(db, run, pid, record) and not _was_followed(db, run) and (history := _history(db, pid)) and lost_reject(
            db, run, pid, record, history, asked=True):
        return True
    if (answers := record.get("regionHistory")) and lacked_answers(answers, inspection_evidence.region_answers(db, pid)):
        return True
    entries = record.get("overrideHistory")
    if not isinstance(entries, list) or not entries:
        return False
    rows = [dict(zip(("revision", *SAID), row)) for row in db.execute(
        "select revision,event,decision,actor,at from main.decisions where pid=? order by revision", (pid,))]
    return bool(newer(rows, entries)[0])


def _believed(entry, photo):
    """What of an entry of the ledger may be written into an inspection: the entry itself when a version wrote it
    (``history_entries.accepted``), its place and its photo aside, which it gets anew. Of another one a reject stays, and
    the rest is an entry nobody could read. An author or a time that is none is null."""
    entry = dict(entry, pid=photo) if isinstance(entry, dict) else {}
    for key, good in (("actor", history_entries.says), ("at", history_entries.timed), ("previous", history_entries.says)):
        entry[key] = entry[key] if good(entry.get(key)) else None
    place = entry.get("revision") if type(entry.get("revision")) is int and 0 < entry["revision"] < 2**31 else 2**31
    if history_entries.accepted(dict(entry, revision=place), place, graded=False):
        return entry
    if entry.get("event") == "decision" and entry.get("decision") == "NG":
        return dict(event="decision", decision="NG", previous=None, actor=entry["actor"], at=entry["at"])
    return None


def _meaning(entry, moved, model):
    """The action (``photo_history``) that a history entry of the ledger records. ``model``: the photo's own verdict,
    which an entry nobody can read must not bring back as a pass."""
    if not isinstance(entry, dict):
        return dict(kind=verdicts.LEGACY, state=dict(verdict=model))
    act = entry.get("act")
    if isinstance(act, dict) and act.get("kind"):
        from .decision_records import ACT_FIELDS

        meta = {key: act[key] for key in ACT_FIELDS if key in act}
        meta["target"] = moved.get(meta.get("target"), meta.get("target"))
        reason = act.get("reason") or entry.get("reason")
        if reason:
            meta["reason"] = reason
        if isinstance(entry.get("visibleMs"), int):
            meta["visibleMs"] = entry["visibleMs"]
        if isinstance(entry.get("seen"), dict):
            meta["seen"] = entry["seen"]
        if entry.get("viaAssistant") is True:
            meta["viaAssistant"] = True
        if meta["kind"] != verdicts.LEGACY:
            return meta
    # An entry of an earlier version, read as ``photo_history.History`` reads its row.
    decision, previous = entry.get("decision"), entry.get("previous")
    if entry.get("event") == "decision" and decision is not None:
        return dict(kind=verdicts.DECIDE, verdict=decision, unverified=True, sorting=decision not in ("OK", "NG"))
    if entry.get("event") == "decision" and previous is not None:
        return dict(kind=verdicts.DISAGREE, verdict=previous, via="second")
    if entry.get("event") == "undo" and entry.get("actor") == "server" and decision is None:
        return dict(kind=verdicts.RETURN, reason=verdicts.SOURCE_CHANGED)
    return dict(kind=verdicts.LEGACY, state=dict(
        verdict=model, decision=decision, reviewer=entry.get("actor"), reviewedAt=entry.get("at")))


def _append(history, event, decision, actor, at, meta, previous=None):
    number = max((row[0] for row in history.rows), default=0) + 1
    history.append(number, event, previous, decision, actor, at, meta)
    return number


def _add_actions(history, entries, seq):
    """Append what the ledger holds beyond the photo's history. Returns whether anything was."""
    if not newer(_rows(history), entries)[0]:
        return False
    history.keep_frozen()
    history.carried_row()
    history.keep_base()
    rest, parted = newer(_rows(history), entries)
    before = history.standing()["objections"] if parted else {}
    moved = {}
    for index, entry in enumerate(rest):
        number, entry = entry.get("revision") if isinstance(entry, dict) else None, _believed(entry, history.pid)
        meta = _meaning(entry, moved, photo_history.model_verdict(history.row))
        if index == len(rest) - 1:
            meta["seq"] = seq
        entry = entry if isinstance(entry, dict) else {}
        place = _append(history, entry.get("event") or "undo", entry.get("decision"), entry.get("actor"),
                        entry.get("at"), meta, entry.get("previous"))
        if type(number) is int:
            moved[number] = place
        if entry.get("closureReason"):
            history.db.execute("""create table if not exists decision_notes(
                pid integer, revision integer, reason text not null, primary key(pid, revision))""")
            history.db.execute("insert or replace into decision_notes values(?,?,?)",
                               (history.pid, place, entry["closureReason"]))
    # Two histories that part have no common order: a reject of either stands, as among decisions without an order.
    after = history.standing()["objections"]
    for who, word in before.items():
        if who not in after and verdicts.rejects(word):
            _append(history, "decision", "NG", word.get("actor"), word.get("at"),
                    dict(kind=verdicts.DECIDE, verdict="NG", seq=seq))
    return bool(rest)


def _add_answers(history, answers):
    """The same for the answers people gave to the regions of the photo."""
    missing = lacked_answers(answers, history.regions)
    if not missing:
        return False
    db, pid = history.db, history.pid
    inspection_evidence.region_schema(db)
    details = inspection_evidence.read(db, pid)
    for answer in missing:
        place = {name: answer[name] for name, kind in (("after", int), ("seq", int), ("held", dict), ("viaAssistant", bool))
                 if type(answer.get(name)) is kind}
        db.execute("""insert into main.region_decisions(pid,evidenceHash,previous,decision,actor,at,place)
                      values(?,?,null,?,?,?,?)""",
                   (pid, answer["evidenceHash"], answer.get("decision"), answer.get("actor"), answer.get("at"),
                    json.dumps(place) if "after" in place else None))
        for region in (details or {}).get("regions") or []:
            if region.get("evidenceHash") == answer["evidenceHash"]:
                region.pop("sourcePhotoId", None)
                region.pop("viaAssistant", None)
                region.update(decision=answer.get("decision"), sourceRun=None, reviewer=answer.get("actor"),
                              reviewedAt=answer.get("at"),
                              **({"viaAssistant": True} if answer.get("viaAssistant") is True else {}))
    if details:
        db.execute("update main.evidence set details=? where pid=?", (json.dumps(details), pid))
        history.details = details
    history.regions = inspection_evidence.region_answers(db, pid)
    return True


def _rejected(out):
    return out["decision"] == "NG" and not out["sorting"] and not out["needsReview"]


def _agrees(fact, out, row):
    """Did the ledger, when it last wrote this photo, say what the inspection says now?"""
    if not fact:
        return False
    word = None if out["needsReview"] else out["decision"] or row.get("verdict")
    human = out["decision"] if out["decision"] in ("OK", "NG") else None
    # Closing without a photo changes the waiting count, not the verdict the ledger remembers.
    final = "R" if fact["final"] == "H" else fact["final"]
    return (final, fact["human"]) == ({"OK": "P", "NG": "F"}.get(word, "R"), human)


def keys(run, only=None):
    """The keys of an inspection's records in the ledger, or of the photo ``only``: from the first, up to the second."""
    return (run + "-", run + ".") if only is None else (f"{run}-{only}", f"{run}-{only} ")


def unread(db, deleted=()):
    """``{inspection: since}`` of those that the last comparison could not read. Their passes are held (``pass_stops``)."""
    if not db.execute("select 1 from mes.sqlite_master where name='unread_runs'").fetchone():
        return {}
    return {run: at for run, at in db.execute("select run,at from mes.unread_runs") if run not in deleted}


def knows(db, run, pid):
    """Does the project's record hold anything for this number of this inspection: a record, an entry of the index, a fact
    of the trends or a text that could not be read? For a photo that gets its number or its first result now it does only
    when the inspection file came back older."""
    return bool(db.execute("""select exists(select 1 from mes.decisions where id=?1)
        or exists(select 1 from mes.photo_decisions where run=?2 and pid=?3)
        or exists(select 1 from mes.trend_facts where id=?1) or exists(select 1 from mes.damaged_decisions where id=?1)""",
                           (f"{run}-{pid}", run, pid)).fetchone()[0])


def free_number(db, run, number):
    """``number``, the next one of the inspection file, or where the record knows it the first one after all it knows."""
    if not knows(db, run, number):
        return number
    between = keys(run)
    named = [int(key[2]) for identifier, in db.execute("""select id from mes.decisions where id>=?1 and id<?2
        union select id from mes.trend_facts where id>=?1 and id<?2 union select id from mes.damaged_decisions where id>=?1 and id<?2""",
                                                       between) if (key := KEY.fullmatch(identifier)) and key[1] == run]
    indexed, = db.execute("select coalesce(max(pid),0) from mes.photo_decisions where run=?", (run,)).fetchone()
    return max(number, indexed, *named) + 1


def skip_key(run, number):
    return f"{run}-skip-{number:012d}"


def free_skip(db, run, number):
    """The same for the record of a photo that was skipped (``decision_records.skipped_frame``). The keys have 12 digits at
    least and 13 after a restore, so their order as text is not the order of the numbers."""
    if not db.execute("select 1 from mes.decisions where id=?", (skip_key(run, number),)).fetchone():
        return number
    last, = db.execute("select max(cast(substr(id,length(?1)+1) as integer)) from mes.decisions where id>=?1 and id<?1||':'",
                       (f"{run}-skip-",)).fetchone()
    return last + 1


def lost_rows(db, run, only=None):
    """``{photo: (what the trends kept of it, was it damaged)}`` of this inspection's photos whose ledger record cannot
    be read, or is not there although the ledger once held it (its index or its trends still name the photo). ``only``:
    of this photo."""
    found = {pid: (json.loads(fact) if fact else None, True) for pid, fact in db.execute(
        "select pid,fact from mes.damaged_decisions where run=?1 and restored is null and (?2 is null or pid=?2)", (run, only))}
    known = {pid: None for pid, in db.execute("""select pid from mes.photo_decisions p where run=?1 and pid>0
        and (?2 is null or pid=?2) and not exists(select 1 from mes.decisions d where d.id=p.run||'-'||p.pid)""", (run, only))}
    for identifier, *fact in db.execute(f"""select id,{','.join(FACT)} from mes.trend_facts f where id>=? and id<?
            and not exists(select 1 from mes.decisions d where d.id=f.id)""", keys(run, only)):
        key = KEY.fullmatch(identifier)
        if key and key[1] == run:
            known[int(key[2])] = dict(zip(FACT, fact))
    return {**{pid: (fact, False) for pid, fact in known.items()}, **found}


def decided(db):
    """The photos of an inspection (``db``: its file) that people acted on, each of which has a ledger record."""
    if "id" not in {row[1] for row in db.execute("pragma main.table_info(photos)")}:
        return set()
    tables = {row[0] for row in db.execute("select name from main.sqlite_master where type='table'")}
    acted = " union ".join(("select id from main.photos where decision is not null", *(
        f"select pid from main.{name}" for name in ("decisions", "region_decisions") if name in tables)))
    return {pid for pid, in db.execute(f"select id from main.photos where id in ({acted}) and result is not null")}


def catch_up(db, root, *, in_step, next_seq, only=None, strange=False):
    """Inside the transaction that reads one inspection (``db`` is its file, the ledger attached), before what stands
    is derived: the inspection gets what the ledger knows and it does not, and every photo of which the latest word
    cannot be shown waits for a person. ``in_step``: the file is the very one the ledger last followed (its change
    mark). Returns ``(whether the inspection was changed, the photos whose ledger record has to be written again)``.

    ``only``: the photo that got its first result just now (``carried.first_record``). The model has no say against a word
    that the ledger's record alone gives the photo, as for one that the file does not hold (``word_in``). ``strange``:
    that record is of another picture. Nothing of it is given to the photo, which waits for a person."""
    from . import carried, inspection

    if "id" not in {row[1] for row in db.execute("pragma main.table_info(photos)")}:
        return False, set()
    run = root.name
    ledger = {}
    for identifier, body in db.execute("""select id,body from mes.decisions where id>=? and id<? and case when json_valid(body)
            then json_array_length(body,'$.overrideHistory')>0 or json_array_length(body,'$.regionHistory')>0
                or json_extract(body,'$.humanVerdict')='NG' or json_extract(body,'$.reasons[0]')='changed_evidence' end""",
                                       keys(run, only)):
        key = KEY.fullmatch(identifier)
        if key and key[1] == run:
            ledger[int(key[2])] = readable(body)
    index = {pid: dict(decision=decision, seq=seq, sorting=bool(sorting)) for pid, decision, seq, sorting in db.execute(
        "select pid,decision,seq,sorting from mes.photo_decisions where run=?1 and pid>0 and (?2 is null or pid=?2)", (run, only))}
    lost = lost_rows(db, run, only)
    if strange:
        ledger, index, lost = {}, {}, {only: (None, False)}
    here = {only} if only is not None else {row[0] for row in db.execute("select id from main.photos where result is not null")}
    spec = json.loads(db.execute("select spec from main.run").fetchone()[0])
    changed = False
    for pid in sorted((set(ledger) | set(index) | set(lost)) & here if only is None else here):
        row = photo_history.row_of(db, pid)
        details = inspection_evidence.read(db, pid)
        recipe = inspection.photo_recipe(db, spec, pid)
        history = photo_history.History(db, pid, row, details, recipe)
        word, record = index.get(pid), ledger.get(pid) or {}
        history = doubted_values.compared(history, record)
        derived = history.derive()
        seq = derived["decisionSeq"] or 0
        number = word["seq"] if word and word["seq"] > seq else None
        # The inspection says the same against the pass by itself (a region confirmed as a defect, whose answer an
        # earlier version kept without its number): nothing is missing there.
        if number is not None and word["decision"] != "OK" and any(
                (row[4], bool(row[7])) == (word["decision"], word["sorting"])
                for row in carried.index_rows(run, pid, None, details, derived, False)[0]):
            number = None
        entries = record.get("overrideHistory") if isinstance(record.get("overrideHistory"), list) else []
        # (The very file that the ledger followed holds all of it: there only the index is asked.)
        unheld = not strange and (word is not None or not in_step) and lost_reject(
            db, run, pid, record or record_of(db, run, pid), history)
        added = _add_answers(history, record.get("regionHistory"))
        if newer(_rows(history), entries)[0]:
            added = _add_actions(history, entries, number or next_seq(db)) or added
        if added:   # as the next reader reads it
            details = inspection_evidence.read(db, pid)
            history = photo_history.History(db, pid, row, details, recipe)
        out = history.derive()
        said = None   # what is known beyond the inspection: a reject, or only that it is not the latest word
        changed = changed or added
        if unheld:   # also when something was added: what was damaged is not among it
            said = "NG"
        elif added:
            said = BEHIND if not out["needsReview"] and (out["decision"] or row.get("verdict")) == "OK" else None
        elif number is not None:
            said = "NG" if word["decision"] == "NG" and not word["sorting"] else BEHIND
        elif pid in lost and not _rejected(out):
            fact, _ = lost[pid]
            if word is None and fact and fact["human"] == "NG":
                said = "NG"
            elif not in_step and not _agrees(fact, out, row) and not (
                    word and (word["decision"], word["seq"]) == (out["decision"], seq)):
                said = BEHIND
        if only is not None and said is None and (out["decision"] or row.get("verdict")) == "OK" and not out["needsReview"]:
            alone = word_in(record_of(db, run, pid), run, pid, None)[0]
            said = None if strange or not alone else "NG" if alone[0][4] == "NG" else BEHIND
        if said is None or _rejected(out):
            continue
        changed = True
        history.keep_frozen()
        history.carried_row()
        history.keep_base()
        meta = dict(seq=number or next_seq(db))
        if said == "NG":
            # Somebody rejected the photo, and nothing says who: nobody can take it back alone (``verdicts`` rule 10).
            _append(history, "decision", "NG", None, now(), dict(meta, kind=verdicts.DECIDE, verdict="NG"), out["decision"])
        elif not carried.index_rows(run, pid, None, details, out, False)[1]:
            _append(history, "undo", None, "server", now(), dict(meta, kind=verdicts.RETURN, reason=BEHIND), out["decision"])
    # The ledger followed this very file, so it held a record of every photo that people decided in it.
    gone = {pid for pid in decided(db) if not db.execute(
        "select 1 from mes.decisions where id=?", (f"{run}-{pid}",)).fetchone()} if in_step else set()
    return changed, set(lost) & here | gone


def rewritten(db, run, pids):
    """The ledger records of these photos were written again from their inspection."""
    db.executemany("update mes.damaged_decisions set restored=? where run=? and pid=? and restored is null",
                   [(now(), run, pid) for pid in pids])


# ------------------------------------------------------------------ records without their inspection, or their photo in it

def word_in(record, run, pid, pixels):
    """The index rows of a person's word against a pass, read from the ledger record alone: ``(own, disputes)``, as
    ``carried.index_rows`` gives them from the inspection. What the record says the photo waits for (``reasons``)
    decides. Its last action is asked only where no reason names it; there an undo weighs."""
    from .carried import HELD_WORD

    if record.get("sorting") or record.get("decisionSourceRun"):
        return [], []
    name, trial = record.get("name"), int(bool(record.get("trial")))
    if record.get("verdict") == "불합격" and record.get("humanVerdict") == "NG":
        return [(run, pid, pixels, name, "NG", 0, trial, 0, None)], []
    if record.get("verdict") != "재검":
        return [], []
    reasons = stored_values.reason_codes(record.get("reasons"))
    waits = reasons[1] if reasons[:1] == ["changed_evidence"] and len(reasons) > 1 else None
    if waits == verdicts.REGION_DEFECT:
        return [(run, pid, pixels, name, "NG", 0, trial, 0, None)], [(run, pid)]
    history = record.get("overrideHistory")
    last = history[-1] if isinstance(history, list) and history else None
    act = last.get("act") if isinstance(last, dict) else None
    act = act if isinstance(act, dict) else {}
    kind = act.get("kind")
    # (Any other first reason is the model's own: the photo is back at its re-check and waits for nobody's word.)
    unnamed = waits is None and (not reasons or reasons[0] in ("changed_evidence", "legacy_model_inputs", *INPUT_GUIDANCE))
    if (waits in (verdicts.UNDONE, verdicts.DISPUTED, verdicts.SETTLEMENT_OPEN, BEHIND, UNMATCHED) or kind == verdicts.DISAGREE
            or kind == verdicts.RETURN and act.get("reason") == BEHIND
            or unnamed and kind in (verdicts.UNDO, verdicts.LEGACY)):
        return [(run, pid, pixels, name, HELD_WORD, 0, trial, 0, None)], [(run, pid)]
    return [], []


def without_photo(db, root, here, save, state):
    """The ledger records of one inspection whose photo its file does not hold (``here``: the photos it holds; none at
    all when the file cannot be read). ``save``: a pass among them is stored as a re-check from now on; without it
    (the whole file cannot be read now) the record stays as it is and ``pass_stops`` holds its pass. Returns the index
    rows that keep the weight of what people said there, and what cannot be linked: ``(own, disputes, unlinked)``.
    ``state``: the project's settings. A second person's agreement with a reject that still counts is kept there alone, and
    such a photo has the row of a held one, whatever else its record says (R301)."""
    from .carried import HELD_WORD
    from .decision_records import agreed_reject_left

    run = root.name
    own, disputes, unlinked = [], [], {}
    kept = {row[1]: tuple(row) for row in db.execute(
        "select run,pid,pixels,name,decision,seq,trial,sorting,fingerprint from mes.photo_decisions where run=?", (run,))}
    disputed = {row[0] for row in db.execute("select pid from mes.photo_disputes where run=?", (run,))}
    damaged = {pid: json.loads(fact) if fact else None for pid, fact in db.execute(
        "select pid,fact from mes.damaged_decisions where run=? and restored is null", (run,))}
    records = {}
    for identifier, body in db.execute("select id,body from mes.decisions where id>=? and id<?", (run + "-", run + ".")).fetchall():
        key = KEY.fullmatch(identifier)
        if not key or key[1] != run or int(key[2]) in here:
            continue
        pid, record = int(key[2]), readable(body) or {}
        records[pid] = record
        if save is not None and record.get("verdict") == verdicts.LABEL["OK"]:
            record.update(verdict="재검", reasons=["changed_evidence", UNAVAILABLE], saidPass=True)
            save(record)
    for pid in sorted(set(records) | set(kept) | set(damaged)):
        if pid in here or pid <= 0:
            continue
        record = records.get(pid, {})
        if pid in kept:
            rows = [kept[pid]], [(run, pid)] if pid in disputed else []
            if not kept[pid][2] and (pixels := picture_of(root, pid, record)):
                rows = [(*kept[pid][:2], pixels, *kept[pid][3:])], rows[1]
        elif pid in damaged:
            if not harmless(damaged[pid]):
                unlinked[pid] = ((damaged[pid] or {}).get("name"), "record")
            continue
        else:
            rows = word_in(record, run, pid, pixels := picture_of(root, pid, record))
            if not rows[0] and not record.get("sorting") and agreed_reject_left(record, state):
                rows = [(run, pid, pixels, record.get("name"), HELD_WORD, 0, int(bool(record.get("trial"))), 0, None)], [(run, pid)]
        own += rows[0]
        disputes += rows[1]
        if any(not row[2] for row in weighing(*rows)) and not any(
                isinstance(entry, dict) and entry.get("closureReason") for entry in record.get("overrideHistory") or []):
            # (A photo closed because it could not be processed never had a picture to link.)
            unlinked[pid] = (rows[0][0][3], "picture")
    return own, disputes, unlinked
