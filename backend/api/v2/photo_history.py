"""The decision history of an inspected photo, read and written for ``verdicts.photo``.

The history is the inspection's ``decisions`` table (one row per action: what stood before and after it, who
and when, as screens, reports and the CSV show it) and, beside it, ``decision_actions``: what each row means
for the derivation (``verdicts``), and at revision 0 the photo as it was before anyone acted on it (``base``).
A row without its action was written by an earlier version: a plain decision is read as one; the server's
return of a repeat is read as one; any other row (an undo of an earlier version, which recorded what stood
after it but not what it took back) freezes what that version stored (``legacy``), which never stands as a
pass.

What people answered about single regions of the photo is a history of its own (``region_decisions``); it is read
into the same order of actions (``opinions.with_regions``), because a confirmed defect is a word about the photo.

The photo's columns (``decision``, ``reviewer``, ``reviewedAt``) and the derived fields of its evidence are
always written from ``derive`` and nowhere else.
"""
from __future__ import annotations

from datetime import datetime, timezone
from functools import cache
from itertools import chain, pairwise
import json
import logging
from pathlib import Path
import sqlite3

from . import doubted_values, stored_values, verdicts
from .verdicts import CARRIED, DECIDE, DISAGREE, LEGACY, RETURN, SETTLE, UNDO

ACTIONS = """create table if not exists decision_actions(
    pid integer not null, revision integer not null, body text not null, primary key(pid, revision))"""
HISTORY = """create table if not exists decisions(
    pid integer, revision integer, event text, previous text, decision text,
    actor text, at text, primary key(pid, revision))"""


def kept(alias, path):
    """SQL for what an action kept in ``decision_actions`` (``alias``) says at ``path``. One that is no JSON says nothing,
    and ends no question about the other rows."""
    return f"case when json_valid({alias}.body) then json_extract({alias}.body,'$.{path}') end"


BASE = "base"   # row 0: the photo before anybody acted on it

# THE forms of an action: what can stand beside a row of ``decisions`` with this event, by whether a word stood before the
# row and whether one stands after it. A closed list of what the versions of this program write; an action of any other form
# was written over another one, and nobody can read it (``_belongs`` adds what its verdict has to be, and where ``legacy``
# stands).
# Who adds a kind, an event, or a rule of ``verdicts.photo`` by which a word stands where none stood adds the line here in the
# same change (and ``history_entries.KINDS`` for the ledger's entry). A form that is missing makes every photo that has it a
# re-check on which only a reject is stored. A line that a version wrote is never taken out: its rows stay in the files.
_SECOND, _UNDONE, _GOOD = ((DISAGREE, via) for via in ("second", "undo", "decide"))
FORMS = {
    # event, before, after
    ("decision", False, False): (DECIDE,),            # a pass on a photo whose region is a confirmed defect
    ("decision", False, True): (DECIDE, CARRIED),
    # A second person's other opinion, given then or entered by a start for an answer that an earlier version kept beside the
    # inspection alone (``carried.enter_differences``); and the same region, where the person changes their own reject.
    ("decision", True, False): (_SECOND, DECIDE),
    ("decision", True, True): (DECIDE,),
    ("disagreement", False, False): (_GOOD, _UNDONE),
    ("disagreement", False, True): (_GOOD,),          # the good that a settlement still waited for
    ("disagreement", True, False): (_UNDONE, _GOOD),
    ("settlement", False, False): (SETTLE,),
    ("settlement", False, True): (SETTLE,),
    ("settlement", True, False): (SETTLE,),
    ("settlement", True, True): (SETTLE,),
    ("undo", False, False): (UNDO, RETURN, _UNDONE),   # versions up to 2026-12-21 called that disagreement an undo
    ("undo", False, True): (UNDO,),
    ("undo", True, False): (UNDO, RETURN, _UNDONE),
    ("undo", True, True): (UNDO,),
}
KINDS = frozenset(form if isinstance(form, str) else form[0] for forms in FORMS.values() for form in forms) | {LEGACY}


def _once(pairs):
    found = dict(pairs)
    if len(found) != len(pairs):
        raise ValueError("a name twice")   # which of the two was meant, nobody can say
    return found


def _no_number(word):
    raise ValueError(word)   # NaN and Infinity are no JSON


_decode = json.JSONDecoder(object_pairs_hook=_once, parse_constant=_no_number).decode


def _text(said):
    return isinstance(said, str)


def _number(said):
    return type(said) is int and 0 <= said < 2**63


# What the index calculates with, where an action says it (``null`` says nothing): of any other type it held the index of the
# whole inspection back. The word that stood (``_WORD``) is said by row 0, by what an earlier version left (``state``), and by
# what a repeat or its confirmation names.
_WORD = dict(decision=_text, disputedDecision=_text, reviewer=_text, reviewedAt=_text, returnedFor=_text, sourceRun=_text,
             sourcePhotoId=_number)
_TYPES = dict(
    _WORD, seq=_number, target=lambda said: type(said) in (int, str),   # a revision, or ``region@<number>``
    verdict=_text, state=_WORD, source=_WORD, confirms=_WORD)


def _typed(found, types=_TYPES):
    for name, right in types.items():
        if (said := found.get(name)) is None:
            if name == "seq" and name in found:
                return False
        elif not (isinstance(said, dict) and _typed(said, right) if isinstance(right, dict) else right(said)):
            return False
    return True


def _belongs(found, revision, row, base, followed, entered):
    """Can this action stand beside its row (``FORMS``), and does it say what the row says? A decision or a settlement gives
    the word that stands after it. A decision that left none was held, by a defect that counts: it changed the word that
    stood, or confirms a repeat (``confirms``). A disagreement names the word that stood before; the good given over somebody
    else's word against passing names that word instead, and is the word that stands if one does. So does the disagreement
    that a start took from the answers beside the inspection (``carried.enter_differences``): it names the decision that was
    answered (``entered``), whatever had been said since.
    What its author thinks (``opinion``) is another word than the one it disputes where a second person said it, always there
    where it is the good given over somebody else's word, and never where they only pressed undo.
    ``legacy`` is what an earlier version left (``state``): beside any row of a photo without a row 0, since that version acted
    on it first (``keep_frozen``). Beside a row 0 a start took it from the ledger, with the word of its row and the model's
    (``record_recovery``), and never as a decision, which is read as one without an action of its own.
    ``carried`` is the first row of a photo that repeats another one. It says no verdict of its own, and it was written beside
    a row 0 that names what is repeated (``base_of``, ``source``), or, by a start that brought the history back from the
    ledger, before the action that came after it. The pass that a person gave last has neither."""
    kind, verdict = found["kind"], found.get("verdict")
    event, before, after = row
    if kind == LEGACY:
        left = found.get("state")
        return bool(left) and (base is None or event != "decision" and (left.get("decision"), left.get("verdict")) == (
            after, base.get("verdict")))
    form = (kind, found.get("via")) if kind == DISAGREE else kind
    if form not in FORMS.get((event, before is not None, after is not None), ()):
        return False
    if kind == CARRIED:
        source = (base or {}).get("source")
        named = isinstance(source, dict) and bool(source.get("sourceRun"))
        return revision == 1 and verdict is None and (named or followed)
    if kind in (DECIDE, SETTLE):
        return verdict == after if after is not None else verdict is not None and (
            kind == SETTLE or verdict != before or bool(found.get("confirms")))
    opinion = found.get("opinion")
    if form == _GOOD:
        return opinion is not None and after in (None, opinion)
    if form == _UNDONE and opinion is not None or form == _SECOND and opinion is not None and opinion == verdict:
        return False
    return (kind != DISAGREE or before is None or verdict == before
            or form == _SECOND and entered is not None and entered(found.get("target"), verdict))


def _entered(db, pid, revision):
    """For the disagreement beside row ``revision``: could a start have entered it for an answer to the decision ``target``,
    which said ``verdict``? The answer was given while that decision stood, so the row says a time before the one of the row
    that came next. Every other row is written after the rows before it."""
    def asked(target, verdict):
        if type(target) is not int or not 0 < target < revision:
            return False
        rows = [tuple(row) for row in db.execute("""select revision,event,decision,at from main.decisions
            where pid=? and revision between ? and ? order by revision""", (pid, target, revision))]
        try:
            times = [datetime.fromisoformat(row[3]) for row in rows]
            return rows[0][:3] == (target, "decision", verdict) and len(rows) > 2 and times[0] <= times[-1] < times[1]
        except (IndexError, TypeError, ValueError):   # no such row, none between, or a time that is none
            return False
    return asked


def _sorts(db):
    """Does this inspection, or did it before its model was replaced, name a class instead of a verdict? None: it does not say."""
    try:
        modes = [row[0] for row in db.execute("select json_extract(spec,'$.mode') from main.run")]
        if "watch_models" in _tables(db):
            modes += [row[0] for row in db.execute("select json_extract(previous_spec,'$.mode') from main.watch_models")]
    except sqlite3.Error:
        return None
    return "sorting" in modes if modes else None


def action(body, revision, row=None, base=None, followed=False, entered=None, sorts=None):
    """THE definition of an action that can be read: what is kept in ``decision_actions`` beside row ``revision``, or None
    where nobody can read it. It is a JSON object that says every name once and whose kind this version knows: ``base``
    beside row 0, one of ``KINDS`` beside any other. What the index calculates with has its type (``_TYPES``), and it has a
    form that its row can have (``_belongs``). ``body``: the bytes of the text; ``row``: the event of the row, the word that
    stood before it and the one after it, or None: the history has no such row, so nothing says what was done there (row 0
    never has one); ``base``: the action beside row 0 of the photo; ``followed``: another one comes after it;
    ``entered``: ``_entered`` of the row; ``sorts``: ``_sorts`` of its inspection. Only there an action names a class
    (``sorting``), and everywhere the action it is about (``target``) comes before it.
    A query has no twin of this that could say something else (as ``history_entries.register``)."""
    try:
        found = _decode(body.decode())
    except (AttributeError, RecursionError, ValueError):   # no text; nested too deep; no UTF-8, no JSON
        return None
    kind = found.get("kind") if isinstance(found, dict) else None
    known = kind == BASE if revision == 0 else isinstance(kind, str) and kind in KINDS
    target = found.get("target") if known else None
    read = known and _typed(found) and (revision == 0 or row is not None and _belongs(
        found, revision, row, base, followed, entered)
        and not (type(target) is int and not 0 < target < revision)
        and not (found.get("sorting") and sorts is not None and sorts() is False))
    return found if read else None


def read_actions(db, pids=None):
    """``(photo, revision, action or None)`` of these photos, or of the whole inspection. The one reader of the table.
    An action that the decision record contradicts (``doubted_values``) is one that nobody can read."""
    found = {name for name, in db.execute("select name from main.sqlite_master where type='table' and name in ('decisions',?)",
                                          (doubted_values.NAME,))}
    rows = "decisions" in found
    doubted = doubted_values.marked(db, doubted_values.ACTION, pids) if doubted_values.NAME in found else ()
    sql = f"""select a.pid,a.revision,case when typeof(a.body)='text' then cast(a.body as blob) end,
                     {"d.pid is not null,d.event,d.previous,d.decision" if rows else "0,null,null,null"}
              from main.decision_actions a {"left join main.decisions d on d.pid=a.pid and d.revision=a.revision" if rows else ""}"""
    if pids is not None:
        sql += " where a.pid in (select value from json_each(?))"
    rows = db.execute(sql + " order by a.pid,a.revision", () if pids is None else (json.dumps(list(pids)),))
    base, sorts = None, cache(lambda: _sorts(db))
    for (pid, revision, body, there, *row), after in pairwise(chain(rows, [(None,)])):
        found = None if (pid, str(revision)) in doubted else action(
            body, revision, row if there else None, base, after[0] == pid, _entered(db, pid, revision), sorts)
        yield pid, revision, found
        base = None if after[0] != pid else found if revision == 0 else base   # never the row 0 of another photo


NAMED = 1000   # damaged photos named in the log by one process
_named = set()


def unreadable(db, pids=None, tables=None):
    """The photos with an action in their history that nobody can read (``action``), on whatever row. It could have been a
    dispute, an undo or a reject, so nothing that stands above it is proven: such a photo is a re-check until somebody
    rejects it, and nothing but a reject is stored on it (``inspection.change_decision``). The row stays as it is. Where the
    inspection still stores a pass, whoever asks here names it to be compared (``carried.unreadable_action``).
    ``pids`` None: of the whole inspection."""
    if "decision_actions" not in (_tables(db) if tables is None else tables) or pids is not None and not pids:
        return set()
    found = {pid for pid, _, said in read_actions(db, pids) if said is None}
    if found:
        file = next((row[2] for row in db.execute("pragma database_list") if row[1] == "main"), "")
        for pid in sorted(found):
            if (name := (file, pid)) not in _named and len(_named) < NAMED:
                _named.add(name)
                logging.getLogger(__name__).warning(
                    "An action in the history of photo %s of the inspection %s cannot be read; its pass is held",
                    pid, Path(file).parent.name)
        from . import carried

        carried.unreadable_action(db, found)
    return found


def damaged(db, pid):
    """The same of one photo, for whoever asks about many of them one by one: most have no action at all."""
    try:
        if db.execute("select 1 from main.decision_actions where pid=? limit 1", (pid,)).fetchone() is None:
            return False
    except sqlite3.OperationalError as exc:
        if "no such table" not in str(exc):
            raise
        return False
    return pid in unreadable(db, [pid])


def schema(db):
    from .carried import mark_actions

    db.execute(HISTORY)
    db.execute(ACTIONS)
    mark_actions(db)


def _tables(db):
    return {row[0] for row in db.execute("select name from main.sqlite_master where type='table'")}


def has_history(db, pid, tables=None):
    tables = _tables(db) if tables is None else tables
    return any(name in tables and db.execute(f"select 1 from main.{name} where pid=? limit 1", (pid,)).fetchone() is not None
               for name in ("decisions", "region_decisions"))


def row_of(db, pid):
    """The stored result of one photo as ``inspection.photo`` reads it, whatever the connection's row type;
    a photo without a result has none (it is only its name)."""
    from .inspection import values

    factory, db.row_factory = db.row_factory, sqlite3.Row
    try:
        row = db.execute("select * from main.photos where id=?", (pid,)).fetchone()
    finally:
        db.row_factory = factory
    if row is None:
        return dict(id=pid, name=None, verdict=None)
    if row["result"] is None:
        return dict(id=pid, name=row["name"], verdict=None)
    return values(row)


def model_verdict(row):
    """The model's own verdict of the stored result (a failed photo is never anything but review)."""
    from .inspection import failed

    if failed(row):
        return "REVIEW"
    return row.get("verdict")


def is_sorting(mode, decision, failed_photo, closed):
    from .carried import is_category

    return bool(decision is not None and is_category(mode, decision, failed_photo, closed))


def stored(db, pid, row, details, spec):
    """What the photo's columns and evidence say now (an earlier version's result, kept as its ``legacy``)."""
    from .inspection import failed

    details = details or {}
    raw = db.execute("select decision,reviewer,reviewedAt from main.photos where id=?", (pid,)).fetchone()
    decision, reviewer, reviewed = (raw[0], raw[1], raw[2]) if raw else (None, None, None)
    state = dict(decision=decision, reviewer=reviewer, reviewedAt=reviewed, verdict=model_verdict(row))
    for key in verdicts.DETAIL_FIELDS:
        if key in details:
            state[key] = details[key]
    state["sorting"] = is_sorting(spec.get("mode"), decision, failed(row), False)
    if details.get("disagreedRevision") is not None and "disputedDecision" not in details and "decisions" in _tables(db):
        said = db.execute("select previous from main.decisions where pid=? and revision=?",
                          (pid, details["disagreedRevision"])).fetchone()
        if said and said[0] is not None:
            state["disputedDecision"] = said[0]
            state["disputedSorting"] = is_sorting(spec.get("mode"), said[0], failed(row), False)
    return state


def base_of(db, pid, row, details, spec):
    """The photo before anyone acted on it, taken from its present state (only valid with no history)."""
    from .inspection import failed

    details = details or {}
    raw = db.execute("select decision,reviewer,reviewedAt from main.photos where id=?", (pid,)).fetchone()
    decision, reviewer, reviewed = (raw[0], raw[1], raw[2]) if raw else (None, None, None)
    source = None
    if details.get("sourceRun") and decision is not None:
        source = {key: details[key] for key in ("sourceRun", "sourcePhotoId", "sourceSorting") if key in details}
    return dict(kind="base", known=source is not None or decision is None, verdict=model_verdict(row),
                decision=decision if source else None, reviewer=reviewer if source else None,
                reviewedAt=reviewed if source else None, source=source,
                sorting=is_sorting(spec.get("mode"), decision, failed(row), False) if source else False,
                needsReview=bool(details.get("needsReview")), blockOnUndo=bool(details.get("blockOnUndo")),
                previousDecision=details.get("previousDecision"), returnedFor=details.get("returnedFor"))


def facts_of(details):
    details = details or {}
    withdrawn = bool(details.get("inputIssue") or details.get("modelInputIssue"))
    hold = details.get("inputHold")
    if hold is None:
        # An earlier version's hold of a withdrawn result: it stands while the photo still waits for a person.
        hold = withdrawn and bool(details.get("needsReview"))
    seq = details.get("decisionSeq")
    return dict(withdrawn=withdrawn, hold=bool(hold), seq=seq if type(seq) is int else None)


class History:
    """One photo's history, read once: ``base``, ``events`` and ``facts`` for ``verdicts.photo``."""

    def __init__(self, db, pid, row, details, spec, *, tables=None):
        from .inspection import failed
        from .inspection_evidence import region_answers

        self.db, self.pid, self.spec = db, pid, spec
        self.row, self.details = row, details
        tables = _tables(db) if tables is None else tables
        self.rows = ([tuple(r) for r in db.execute(
            "select revision,event,previous,decision,actor,at from main.decisions where pid=? order by revision", (pid,))]
            if "decisions" in tables else [])
        metas = {revision: said for _, revision, said in read_actions(db, [pid])} if "decision_actions" in tables else {}
        notes = ({r[0] for r in db.execute("select revision from main.decision_notes where pid=?", (pid,))}
                 if "decision_notes" in tables else set())
        self.metas = metas
        self.damaged = {revision for revision, meta in metas.items() if meta is None}   # ``unreadable``
        # Its stored result, or the settings it was judged with, cannot be read (``stored_values.photo``, ``recipe``).
        self.unread_result = (row.get("reason") == stored_values.UNREADABLE or bool(stored_values.marks(spec))
                              or "decision" in row and stored_values.unread(row, spec))   # it has a result (``row_of``)
        mode, broken = spec.get("mode"), failed(row)
        base = metas.get(0)
        self.base = base if base else (
            dict(kind="base", known=False, verdict=model_verdict(row)) if self.rows else base_of(db, pid, row, details, spec))
        self.facts = facts_of(details)
        self.regions = region_answers(db, pid, tables)
        self.events = []
        self.unread = None   # the last row of an earlier version that cannot be read as an action
        for revision, event, previous, decision, actor, at in self.rows:
            meta = metas.get(revision)
            item = dict(rev=revision, actor=actor, at=at)
            if revision in self.damaged:
                # As the record's own reader takes it (``opinions``): a reject stays one, anything else is a word that
                # names nobody and says nothing for passing.
                item.update(dict(kind=verdicts.DECIDE, verdict="NG", sorting=is_sorting(mode, decision, broken, False))
                            if event == "decision" and decision == "NG" else dict(kind=verdicts.LEGACY, state=None, actor=None))
            elif meta:
                item.update(kind=meta["kind"], verdict=meta.get("verdict"), target=meta.get("target"),
                            sorting=bool(meta.get("sorting")), held=meta.get("held"), reason=meta.get("reason"),
                            previous=previous if meta["kind"] == verdicts.LEGACY else meta.get("previous"),
                            seq=meta.get("seq"), via=meta.get("via"), state=meta.get("state"), unverified=bool(meta.get("unverified")),
                            opinion=meta.get("opinion"), confirms=meta.get("confirms"),
                            repeatEnded=meta.get("repeatEnded"))
                if meta["kind"] == verdicts.CARRIED:
                    item.update(self._repeated(decision))
            elif event == "decision" and decision is not None:
                # An earlier version's decision row. It may have been the first row of a repeat, which that
                # version wrote as a decision: a pass that an undo brings back does not stand unseen.
                item.update(kind=verdicts.DECIDE, verdict=decision, unverified=True,
                            sorting=is_sorting(mode, decision, broken, revision in notes))
            elif event == "decision" and previous is not None:
                # A second person's disagreement of an earlier version: the first decision keeps its weight.
                item.update(kind=verdicts.DISAGREE, verdict=previous, via="second",
                            sorting=is_sorting(mode, previous, broken, False))
            elif event == "undo" and actor == "server" and decision is None:
                item.update(kind=verdicts.RETURN, reason=verdicts.SOURCE_CHANGED)
                if revision == self.rows[-1][0] and details:
                    # The latest row: what that version showed with it.
                    item.update(reason=details.get("returnedFor") or verdicts.SOURCE_CHANGED,
                                previous=details.get("previousDecision"))
            else:
                item.update(kind=verdicts.LEGACY, state=None, previous=previous)
                self.unread = revision
            if item["kind"] == verdicts.LEGACY:
                # What its author said with it (``opinions``). Of an action nobody can read, nothing.
                item["plain"] = decision if event == "decision" and revision not in self.damaged else None
                if decision is None and previous is None and revision not in self.damaged:
                    item.update(actor=None, unread=True)   # the row says nothing: a word of nobody (``verdicts.nobodys``)
            self.events.append(item)
        raw = db.execute("select decision,reviewer,reviewedAt from main.photos where id=?", (pid,)).fetchone()
        if not self.rows and raw and raw[0] is not None and self.base.get("source"):
            # The repeat itself, before its first row is written (``carried_row``).
            self.events.append(dict(rev=1, actor=raw[1], at=raw[2], kind=verdicts.CARRIED, **self._repeated(raw[0])))
        elif not self.rows and raw and raw[0] is not None:
            # A decision of an earlier version that left no history: it is the photo's first action.
            self.events.append(dict(rev=1, actor=raw[1], at=raw[2], kind=verdicts.DECIDE, verdict=raw[0],
                                    unverified=True, sorting=is_sorting(mode, raw[0], broken, False)))
        if self.unread is not None:
            # Rows of an earlier version that cannot be read as actions: what it stored after the last of them
            # stands, frozen at that row. Taken from the photo as it is now unless it was recorded before.
            frozen = next((e for e in reversed(self.events) if e["kind"] == verdicts.LEGACY and e.get("state")), None)
            last = max(e["rev"] for e in self.events if e["rev"] not in metas)
            if frozen is None:
                self.frozen = (last, stored(db, pid, row, details, spec))
                for item in self.events:
                    if item["rev"] == last:
                        said = item.get("verdict") if item["kind"] == verdicts.DECIDE else None
                        item.update(kind=verdicts.LEGACY, state=self.frozen[1], plain=said)
            else:
                self.frozen = None
        else:
            self.frozen = None

    def _repeated(self, decision):
        """What the entry of a repeat says: the decision, and whether it is a sorting class (a name, no verdict)."""
        return dict(verdict=decision, sorting=bool((self.base.get("source") or {}).get("sourceSorting") or self.base.get("sorting")))

    def actions(self, extra=()):
        """Everything people did on the photo, in its order: the rows, the answers to its regions, then ``extra``."""
        from .opinions import with_regions

        return (with_regions(self.events, self.regions) if self.regions else self.events) + list(extra)

    def derive(self, extra=(), facts=None):
        out = verdicts.photo(self.base, self.actions(extra), dict(self.facts, **(facts or {})))
        if self.damaged and out["decision"] != "NG" and self.spec.get("mode") != "sorting":
            from .record_recovery import UNMATCHED

            # Whatever stands beside an action nobody can read is no pass, and waits for a person.
            out.update(decision=None, reviewer=None, reviewedAt=None, needsReview=True, blockOnUndo=True,
                       returnedFor=UNMATCHED, saidPass=out["saidPass"] or out["decision"] == "OK")
        elif (self.unread_result and self.spec.get("mode") != "sorting" and not out["needsReview"]
                and (out["decision"] == "OK" or out["decision"] is None and self.row.get("verdict") != "NG")):
            # Nor is a pass on a stored result or settings that cannot be read (R796): what it was given on is unknown.
            # A photo that waits already keeps its own reason, which can weigh on the same picture elsewhere (``index_rows``).
            out.update(decision=None, reviewer=None, reviewedAt=None, needsReview=True, blockOnUndo=True,
                       returnedFor=out.get("returnedFor") or stored_values.UNREADABLE,
                       saidPass=out["saidPass"] or out["decision"] == "OK")
        return out

    def standing(self, extra=()):
        return verdicts.fold(self.actions(extra))

    def keep_frozen(self):
        """Record what an earlier version's unreadable rows left, so that later derivations do not read it
        from the photo again (where this version will have written its own result)."""
        if self.frozen is None:
            return False
        schema(self.db)
        revision, state = self.frozen
        self.db.execute("insert or replace into main.decision_actions values(?,?,?)",
                        (self.pid, revision, json.dumps(dict(kind=verdicts.LEGACY, state=state))))
        doubted_values.written_now(self.db, self.pid, revision)
        self.metas[revision] = dict(kind=verdicts.LEGACY, state=state)
        self.frozen = None
        return True

    def keep_base(self):
        """Before the first action: the photo as it was until then."""
        if self.rows or 0 in self.metas:
            return
        schema(self.db)
        self.db.execute("insert or ignore into main.decision_actions values(?,?,?)",
                        (self.pid, 0, json.dumps(self.base)))
        self.metas[0] = self.base

    def append(self, revision, event, previous, after, actor, at, meta):
        schema(self.db)
        self.db.execute("insert into main.decisions values(?,?,?,?,?,?,?)",
                        (self.pid, revision, event, previous, after, actor, at))
        self.db.execute("insert into main.decision_actions values(?,?,?)", (self.pid, revision, json.dumps(meta)))
        item = dict(rev=revision, actor=actor, at=at, kind=meta["kind"], verdict=meta.get("verdict"),
                    target=meta.get("target"), sorting=bool(meta.get("sorting")), held=meta.get("held"),
                    reason=meta.get("reason"), previous=meta.get("previous"), seq=meta.get("seq"), via=meta.get("via"),
                    unverified=bool(meta.get("unverified")), opinion=meta.get("opinion"),
                    confirms=meta.get("confirms"), repeatEnded=meta.get("repeatEnded"))
        if meta["kind"] == verdicts.CARRIED:
            item.update(self._repeated(after))
        self.events.append(item)
        self.rows.append((revision, event, previous, after, actor, at))
        self.metas[revision] = meta
        return item

    def carried_row(self):
        """A repeat (or a decision of an earlier version without history) gets its own first row, as before."""
        if self.rows:
            return
        raw = self.db.execute("select decision,reviewer,reviewedAt from main.photos where id=?", (self.pid,)).fetchone()
        if not raw or raw[0] is None:
            return
        self.keep_base()
        meta = (dict(kind=verdicts.CARRIED) if self.base.get("source") else
                dict(kind=verdicts.DECIDE, verdict=raw[0], unverified=True,
                     sorting=is_sorting(self.spec.get("mode"), raw[0], False, False)))
        self.events = [e for e in self.events if e["rev"] != 1]
        self.append(1, "decision", None, raw[0], raw[1], raw[2], meta)


def write(db, pid, out, details):
    """Store what ``verdicts.photo`` derived: the photo's columns and its evidence. Returns the evidence
    as written (None when the photo has none and needs none)."""
    db.execute("update main.photos set decision=?,reviewer=?,reviewedAt=? where id=?",
               (out["decision"], out["reviewer"], out["reviewedAt"], pid))
    if details is None and not needed(out):
        return None   # as before: a photo without evidence gets some only when it has to wait or repeats
    details = dict(details) if details else dict(pixels=None, fingerprint=None, regions=[], sourceRun=None)
    apply(details, out)
    from .inspection_evidence import write as save
    save(db, pid, details)
    return details


def needed(out):
    return bool(out["needsReview"] or out["blockOnUndo"] or out["sourceRun"] or out["disputedDecision"] is not None)


def apply(details, out):
    details.update(needsReview=bool(out["needsReview"]), blockOnUndo=bool(out["blockOnUndo"]),
                   sourceRun=out["sourceRun"])
    for key in ("returnedFor", "previousDecision", "disagreedRevision", "disputedDecision", "disputedOpinion",
                "sourcePhotoId", "sourceSorting", "decisionSeq"):
        if out.get(key) is None:
            details.pop(key, None)
        else:
            details[key] = out[key]
    if out.get("disputedDecision") is not None:
        details["disputedSorting"] = bool(out.get("disputedSorting"))
    else:
        details.pop("disputedSorting", None)
    for key in ("legacyHeld", "saidPass"):
        if out.get(key):
            details[key] = True
        else:
            details.pop(key, None)
    return details


def differs(db, pid, out, details):
    """Does the stored photo say something else than ``out``?"""
    raw = db.execute("select decision,reviewer,reviewedAt from main.photos where id=?", (pid,)).fetchone()
    if raw is None:
        return False
    if (raw[0], raw[1], raw[2]) != (out["decision"], out["reviewer"], out["reviewedAt"]):
        return True
    if details is None:
        return needed(out)
    return apply(dict(details), out) != details


def now():
    return datetime.now(timezone.utc).isoformat()
