"""The record as a person sees it who may be asked for a second opinion without knowing the first one.

One rule, in ``visible``: from a decision of someone else that waits for its second person on, nothing of that
photo's or line record's history is there for this person, until a decision on it is settled (nobody else has to be
asked about it, or a second person answered). What was hidden is then shown. Their own actions are always there.
Everything else in this module applies that rule:

- ``Seen.photo``: one inspected photo, derived again from its visible history (``verdicts.photo``).
- ``Seen.run``: the same for a whole inspection, in SQL. Temporary tables and views named like the stored ones
  (``photos``, ``evidence``, ``decisions``, ``status_counts`` ...) stand in front of them on this connection, so a
  query without a schema name reads the inspection as this person sees it.
- ``Seen.ledger``: the same for the decision ledger (``decisions``, ``trend_facts``, ``trend_totals`` ...).

A hidden record is not marked. It is the record as it was before that decision: the same verdict, reasons, history,
number, position and counts. The number of a photo's decision and the version of an inspection count what is visible.

Not used for managers and administrators (``access.hidden_reader``), for sorting inspections, and for projects that
do not hide first decisions or have the two-person check off.
"""
from __future__ import annotations

from collections import OrderedDict, namedtuple
from contextlib import closing
import hashlib
from itertools import groupby
import json
import sqlite3
import threading

from . import opinions, photo_history, review_claims, store, verdicts

SERVER = "server"
PENDING, SETTLED = "pending", "settled"

# One entry of a history: its number, what it was, the decision before and after it, who, when, and ``mark``
# (``carried``: the first row of a repeated decision; ``closed``: a failed photo closed with a reason; on a line
# record the state of its second check).
Entry = namedtuple("Entry", "rev event previous decision actor at mark", defaults=(None,))


def visible(entries, reader, weigh):
    """``(kept, hidden, times)`` of one history, oldest first. ``weigh(entry)`` is ``(PENDING, None)`` for a decision
    that waits for its second person, ``(SETTLED, when)`` for one nobody is asked about any more, ``(None, None)``
    for anything else. ``times[rev]``: since when an entry is visible, where that is later than its own time."""
    kept, hidden, times = [], [], {}
    for entry in entries:
        what, when = weigh(entry)
        if what == SETTLED:
            if when and when > (entry.at or ""):
                times[entry.rev] = when
            for earlier in hidden:
                times[earlier.rev] = when or entry.at
            kept += [*hidden, entry]
            hidden = []
        elif entry.actor in (reader, SERVER) or (what != PENDING and not hidden):
            kept.append(entry)
        else:
            hidden.append(entry)
    kept.sort(key=lambda entry: entry.rev)
    return kept, hidden, times


def weigh_photo(state, jid, pid):
    def weigh(entry):
        if entry.event in ("settlement", "disagreement"):
            return SETTLED, entry.at    # somebody answered the decision that waited, or a manager settled it
        if entry.event != "decision":
            return None, None
        if entry.decision is None:
            return SETTLED, entry.at    # a second person's other opinion: both are known from then on
        if entry.mark or not entry.actor or not str(entry.decision).strip():
            return SETTLED, entry.at
        row = dict(pid=pid, revision=entry.rev, event=entry.event, decision=entry.decision, actor=entry.actor, at=entry.at)
        outcome = review_claims.inspection_check_outcome(state, jid, row)
        if outcome == "pending":
            return PENDING, None
        answer = (state.get("reviewResults") or {}).get(f"second/inspection/{jid}-{pid}/{entry.rev}") if outcome else None
        return SETTLED, (answer.get("at") if isinstance(answer, dict) else None) or entry.at
    return weigh


def weigh_line(entry):
    if entry.mark == "pending":
        return PENDING, None
    if entry.mark or entry.event == "disagreement" or (entry.event != "undo" and entry.decision is not None):
        return SETTLED, entry.at
    return None, None


def entries_of(record):
    """The history of a ledger record."""
    line = record.get("source") == "api"
    # Nothing on a record that was a reject when it arrived waits for anybody (``verdicts`` rule 9).
    waits = line and not verdicts.rejected_first(record)
    found = []
    for index, event in enumerate(record.get("overrideHistory") or []):
        if not isinstance(event, dict):
            continue
        rev = event.get("revision") if type(event.get("revision")) is int else index + 1
        if line:
            mark = event.get("secondCheck") if waits else None
        else:
            # A repeated decision keeps the time of the original, before this photo was even inspected.
            mark = ("closed" if event.get("closureReason") else
                    "carried" if (event.get("act") or {}).get("kind") == verdicts.CARRIED or index == 0 and str(event.get("at") or "~") < str(record.get("time") or "") else None)
        found.append(Entry(rev, event.get("event"), event.get("previous"), event.get("decision"), event.get("actor"),
                           event.get("at"), mark))
    return found


def settled_at(kept, weigh):
    """Since when the latest settled decision of a history is known to everyone, or None."""
    return max((when or "" for what, when in map(weigh, kept) if what == SETTLED), default=None)


def region_open(region, reader, since):
    """Whether this person may read an answer on a marked area: their own, one repeated from an earlier inspection,
    one given before a decision on the photo was settled."""
    return (not region.get("decision") or bool(region.get("sourceRun"))
            or answer_open(region.get("reviewer"), region.get("reviewedAt"), reader, since))


def answer_open(actor, at, reader, since):
    """The same for one row of the history of these answers (``inspection_evidence.region_answers``)."""
    return actor == reader or (since is not None and str(at or "") <= since)


def unanswered(region):
    return {**{k: v for k, v in region.items() if k not in ("sourcePhotoId", "reviewer", "reviewedAt")},
            "decision": None, "sourceRun": None}


# ---------------------------------------------------------------------- which ledger records have a history

ACTED = """create table if not exists mes.acted(id text primary key, line integer not null, version text not null,
    history text not null, regions text not null) without rowid"""


def acted(record):
    """The row that lets a reader's view be built without reading every record: ``None`` when nobody acted on it."""
    if record.get("source") not in ("api", "run", "watch") or record.get("sorting"):
        return None
    entries = entries_of(record)
    # Every answer counts, not only the last one of each area: a confirmed defect stays its author's opinion.
    answers = record.get("regionHistory")
    regions = ([dict(decision=answer["decision"], reviewer=answer.get("actor"), reviewedAt=answer.get("at"))
                for answer in answers if isinstance(answer, dict) and answer.get("decision")] if isinstance(answers, list) else
               [dict(decision=region["decision"], reviewer=region.get("reviewer"), reviewedAt=region.get("reviewedAt"))
                for region in record.get("regionDecisions") or []
                if isinstance(region, dict) and region.get("decision") and not region.get("sourceRun")])
    if not entries and not regions:
        return None
    version = f"{entries[-1].rev if entries else 0}/{max((str(region['reviewedAt']) for region in regions), default='')}"
    return (record["decisionId"], int(record["source"] == "api"), version,
            json.dumps([list(entry) for entry in entries], ensure_ascii=False), json.dumps(regions, ensure_ascii=False))


def note(db, identifier, record):
    """Keep ``mes.acted`` in step with one ledger record (called with every write of the ledger)."""
    try:
        row = acted(record) if isinstance(record, dict) and record.get("decisionId") == identifier else None
    except (TypeError, ValueError, AttributeError):
        row = None
    if row is None:
        db.execute("delete from mes.acted where id=?", (identifier,))
    else:
        db.execute("insert or replace into mes.acted values(?,?,?,?,?)", row)


# Settled histories stay settled until another entry is added, so they are weighed once per server start and setting
# (with the answers that settled them: a restored project may not have them yet).
_settled = OrderedDict()
_bodies = OrderedDict()
_guard = threading.Lock()
BODIES = 5000


def _settled_for(directory, state):
    key = str(directory), review_claims.percent(state), len(state.get("accessHistory") or [])
    with _guard:
        found = _settled.setdefault(key, {})
        _settled.move_to_end(key)
        while len(_settled) > 32:
            _settled.popitem(last=False)
    return found


class Photo(namedtuple("Photo", "kept hidden decision reviewer reviewedAt details revision outcome waiting answers stands")):
    """One photo as one person sees it. ``answers``: the answers on its marked areas that they may read; ``stands``: the
    number of the decision an undo or a disagreement let stand (``decision_records.checked_entry``)."""

    def actions(self, history):
        """The visible part of ``photo_history.History.actions``."""
        kept = {entry.rev for entry in self.kept}
        events = [event for event in history.events if event["rev"] in kept]
        return opinions.with_regions(events, self.answers) if self.answers else events

    def record_answers(self):
        """``answers`` as the ledger's record of the photo has them for this person: placed by the visible numbers."""
        return [dict({k: v for k, v in answer.items() if k != "seq"}, after=answer["after"] if type(answer.get("after"))
                     is not int else sum(entry.rev <= answer["after"] for entry in self.kept)) for answer in self.answers]


class Seen:
    """What one hidden reader sees of one project, by the project state read for the request."""

    def __init__(self, project, state, reader):
        self.project, self.state, self.reader = project, state, reader
        self.views = {}    # the photos ``run`` shows otherwise than they are stored

    # ------------------------------------------------------------------ inspected photos

    def _history(self, db, pids=None):
        """The entries of each photo of an inspection with a history, from the stored tables."""
        tables = photo_history._tables(db)
        if "decisions" not in tables:
            return {}
        some = "" if pids is None else " where pid in (" + ",".join(str(int(pid)) for pid in pids) + ")"
        both = " and " if some else " where "
        carried = {row[0] for row in db.execute(
            f"select pid from main.decision_actions{some}{both}revision=1 and json_extract(body,'$.kind')='carried'")
                   } if "decision_actions" in tables else set()
        closed = {tuple(row) for row in db.execute(f"select pid,revision from main.decision_notes{some}")
                  } if "decision_notes" in tables else set()
        found, rowids = {}, {}
        for rowid, pid, rev, *rest in db.execute(
                f"""select rowid,pid,revision,event,previous,decision,actor,at from main.decisions{some}
                    order by pid,revision"""):
            mark = "closed" if (pid, rev) in closed else "carried" if rev == 1 and pid in carried else None
            found.setdefault(pid, []).append(Entry(rev, *rest, mark))
            rowids[pid, rev] = rowid
        self._rowids = rowids
        return found

    def _regions(self, db, pid, details, since):
        """The marked areas with the answers this person may read (``region_open``)."""
        if not details or all(region_open(region, self.reader, since) for region in details.get("regions") or []):
            return details
        return dict(details, regions=[region if region_open(region, self.reader, since) else
                                      self._own_answer(db, pid, unanswered(region)) for region in details["regions"]])

    def _own_answer(self, db, pid, region):
        if "region_decisions" not in photo_history._tables(db):
            return region
        before = "before" if "before" in {row[1] for row in db.execute("pragma main.table_info(region_decisions)")} else "null"
        rows = [tuple(row) for row in db.execute(
            f"select decision,actor,at,{before} from main.region_decisions where pid=? and evidenceHash=? order by id",
            (pid, region["evidenceHash"]))]
        own = next((row for row in reversed(rows) if row[1] == self.reader), None)
        if own:
            return dict(region, decision=own[0], reviewer=own[1], reviewedAt=own[2])
        repeated = rows[0][3] if rows else None
        return json.loads(repeated) if repeated else region

    def region_rows(self, db, jid):
        """The stored answers on marked areas that this person may read, by the rule of ``region_open``."""
        histories = self._history(db)
        for pid, rows in groupby(db.execute("select * from main.region_decisions order by pid,id"), key=lambda row: row["pid"]):
            weigh = weigh_photo(self.state, jid, pid)
            since = settled_at(visible(histories.get(pid, []), self.reader, weigh)[0], weigh)
            before = {}
            for row in rows:
                row = dict(row)
                if answer_open(row["actor"], row["at"], self.reader, since):
                    # The answer before it is the last one they may read.
                    area = row["evidenceHash"]
                    yield dict(row, previous=before[area]) if area in before else row
                    before.pop(area, None)
                else:
                    before.setdefault(row["evidenceHash"], row["previous"])

    def _unread(self, db, pids=None):
        """``{photo: answers}`` on marked areas of every photo somebody else answered."""
        if "region_decisions" not in photo_history._tables(db):
            return {}
        from .inspection_evidence import region_answers

        some = "" if pids is None else " and pid in (" + ",".join(str(int(pid)) for pid in pids) + ")"
        return {row[0]: region_answers(db, row[0], ("region_decisions",)) for row in db.execute(
            f"select distinct pid from main.region_decisions where actor is not ?{some}", (self.reader,)).fetchall()}

    def _open(self, answers, since):
        return [answer for answer in answers if answer_open(answer.get("actor"), answer.get("at"), self.reader, since)]

    def _derive(self, db, jid, pid, entries, spec, base, details, answers=None):
        """One photo with hidden entries, or whose areas someone else answered. ``answers``: ``_unread``."""
        weigh = weigh_photo(self.state, jid, pid)
        kept, hidden, times = visible(entries, self.reader, weigh)
        raw = db.execute("select decision,reviewer,reviewedAt from main.photos where id=?", (pid,)).fetchone()
        now = dict(decision=raw[0], reviewer=raw[1], reviewedAt=raw[2]) if raw else dict.fromkeys(verdicts.PHOTO_FIELDS)
        standing = stands = None
        since = settled_at(kept, weigh)
        history = None

        def read():
            from .inspection import photo_recipe
            return photo_history.History(db, pid, photo_history.row_of(db, pid), details, photo_recipe(db, spec, pid))

        if answers is None:
            history = read()
            answers = history.regions
        shown = self._open(answers, since)
        if hidden or len(shown) < len(answers):
            facts = photo_history.facts_of(details)
            if facts["withdrawn"] and not any(entry.decision for entry in kept):
                facts["hold"] = True    # whoever looked at the withdrawn result since is not known here
            if kept or shown:
                history = history or read()
                revs = {entry.rev for entry in kept}
                events = [event for event in history.events if event["rev"] in revs]
                actions = opinions.with_regions(events, shown) if shown else events
                out = verdicts.photo(history.base, actions, facts)
                fold = verdicts.fold(actions)
                standing, top = fold["decision"], fold.get("top")
                if fold["kind"] == "decided" and top and top.get("kind") in (verdicts.DECIDE, verdicts.SETTLE):
                    stands = next((number for number, entry in enumerate(kept, 1) if entry.rev == top["rev"]), None)
                # What an undo left is told by its own row: without the hidden decisions it left something else.
                kept = [entry if entry.event != "undo" else entry._replace(decision=verdicts.photo(
                    history.base, [event for event in events if event["rev"] <= entry.rev], facts)["decision"])
                    for entry in kept]
            else:
                out = verdicts.photo(base if base and base.get("kind") == "base" else dict(known=False), [], facts)
            if hidden:
                kept = [entry._replace(previous=before.decision if before else None)
                        for before, entry in zip([None, *kept], kept)]
            now = {key: out[key] for key in verdicts.PHOTO_FIELDS}
            if details is not None or photo_history.needed(out):
                details = photo_history.apply(dict(details or dict(pixels=None, fingerprint=None, regions=[])), out)
        elif raw and raw[0] is not None and kept:
            history = history or read()
            fold = history.standing()
            standing, top = fold["decision"], fold.get("top")
            stands = top["rev"] if (fold["kind"] == "decided" and top
                                    and top.get("kind") in (verdicts.DECIDE, verdicts.SETTLE)) else None
        details = self._regions(db, pid, details, since)
        outcome = None
        if standing and now["decision"] is not None:
            entry = next((entry for entry in kept if entry.rev == standing["rev"]), None)
            if entry and not entry.mark and entry.event == "decision":
                outcome = review_claims.inspection_check_outcome(self.state, jid, dict(
                    entry._asdict(), pid=pid, revision=entry.rev))
        # Asked now: the decision of someone else that stands, by the question every list asks.
        last = hidden[-1] if hidden else None
        waiting = last if last and weigh(last)[0] == PENDING and last.rev == entries[-1].rev and any(
            found == PENDING for _, found in review_claims.inspection_check_outcomes(db, self.state, jid, [pid])) else None
        return Photo(kept, hidden, now["decision"], now["reviewer"], now["reviewedAt"], details,
                     len(kept), outcome, waiting, shown, stands), times

    def _base(self, db, pid):
        if "decision_actions" not in photo_history._tables(db):
            return None
        row = db.execute("select body from main.decision_actions where pid=? and revision=0", (pid,)).fetchone()
        return json.loads(row[0]) if row else None

    def photo(self, db, jid, pid, spec):
        """One photo as this person sees it, from the stored tables (also inside a write), or None when that is the
        photo as stored. ``waiting``: the decision of someone else that asks for a second opinion right now."""
        if spec.get("mode") == "sorting":
            return None
        entries = self._history(db, [pid]).get(pid, [])
        weigh = weigh_photo(self.state, jid, pid)
        kept, hidden, _ = visible(entries, self.reader, weigh)
        answers = self._unread(db, [pid]).get(pid)
        if not hidden and (not answers or len(self._open(answers, settled_at(kept, weigh))) == len(answers)):
            return None
        return self._derive(db, jid, pid, entries, spec, self._base(db, pid), _details(db, pid), answers)[0]

    def run(self, db, jid):
        """Put this person's view in front of one inspection's tables. The caller has begun a transaction. Returns
        whether anything differs."""
        spec = json.loads(db.execute("select spec from main.run").fetchone()[0])
        if spec.get("mode") == "sorting":
            return False
        tables = photo_history._tables(db)
        histories = self._history(db)
        hidden, moved, order = {}, False, []
        for pid, entries in histories.items():
            kept, gone, times = visible(entries, self.reader, weigh_photo(self.state, jid, pid))
            moved = moved or bool(times)
            if gone:
                hidden[pid] = entries
            else:
                order += [(times.get(entry.rev, entry.at) or "", self._rowids[pid, entry.rev], pid, entry.rev, entry)
                          for entry in kept]
        answers = self._unread(db)
        masked = []
        for pid, given in answers.items():
            if pid not in hidden:
                weigh = weigh_photo(self.state, jid, pid)
                since = settled_at(visible(histories.get(pid, []), self.reader, weigh)[0], weigh)
                if len(self._open(given, since)) < len(given):
                    masked.append(pid)
        if not hidden and not masked and not moved:
            return False
        views = self.views = {}
        for pid in [*hidden, *masked]:
            view, times = self._derive(db, jid, pid, histories.get(pid, []), spec, self._base(db, pid), _details(db, pid),
                                       answers.get(pid, []))
            views[pid] = view
            if pid in hidden:
                order += [(times.get(entry.rev, entry.at) or "", self._rowids[pid, entry.rev], pid, number, entry)
                          for number, entry in enumerate(view.kept, 1)]
        self._shadow_run(db, tables, views, hidden, order)
        return True

    def _shadow_run(self, db, tables, views, hidden, order):
        from . import inspection_counts

        # ``hid``: a decision of the photo is hidden (elsewhere only answers on its areas are).
        db.execute("""create temp table seen_photos(id integer primary key, decision, reviewer, reviewedAt,
                      details text, revision integer, outcome text, hid integer)""")
        db.executemany("insert into temp.seen_photos values(?,?,?,?,?,?,?,?)", [
            (pid, view.decision, view.reviewer, view.reviewedAt,
             None if view.details is None else json.dumps(view.details), view.revision, view.outcome, pid in hidden)
            for pid, view in views.items()])
        if views:
            columns = [row[1] for row in db.execute("pragma main.table_info(photos)")]
            own = {"decision", "reviewer", "reviewedAt"}
            db.execute("create temp view photos as select " + ",".join(
                f"case when s.id is null then p.{name} else s.{name} end as {name}" if name in own else f"p.{name} as {name}"
                for name in columns) + " from main.photos p left join temp.seen_photos s on s.id=p.id")
        if "evidence" in tables:
            db.execute("""create temp view evidence as
                select pid, details from main.evidence where pid not in (select id from temp.seen_photos)
                union all select id as pid, details from temp.seen_photos where details is not null""")
        if views and "status_items" in tables:
            db.execute("create temp table seen_status as " + inspection_counts.status_sql(
                "(select * from photos where id in (select id from temp.seen_photos))"))
            db.execute("""create temp view status_items as
                select * from main.status_items where id not in (select id from temp.seen_status)
                union all select * from temp.seen_status""")
            db.execute("""create temp table status_counts as select processed,bucket,pending,blocked,sum(n) as n from (
                select processed,bucket,pending,blocked,n from main.status_counts
                union all select processed,bucket,pending,blocked,-1 from main.status_items where id in (select id from temp.seen_status)
                union all select processed,bucket,pending,blocked,1 from temp.seen_status)
                group by processed,bucket,pending,blocked having sum(n)>0""")
        if "decisions" in tables:
            db.execute("""create temp table decisions(pid integer, revision integer, event text, previous text,
                          decision text, actor text, at text, primary key(pid,revision))""")
            order.sort(key=lambda item: item[:2])
            db.executemany("insert into temp.decisions(rowid,pid,revision,event,previous,decision,actor,at) values(?,?,?,?,?,?,?,?)",
                           [(position, pid, number, entry.event, entry.previous, entry.decision, entry.actor, entry.at)
                            for position, (_, _, pid, number, entry) in enumerate(order, 1)])
        if not hidden:
            return
        numbers = [(pid, entry.rev, number) for pid in hidden for number, entry in enumerate(views[pid].kept, 1)]
        db.execute("create temp table seen_numbers(pid integer, stored integer, revision integer, primary key(pid,stored))")
        db.executemany("insert into temp.seen_numbers values(?,?,?)", numbers)
        # An action names the decision it is about by its number: by the visible one here.
        for table, column, shown in (
                ("decision_actions", "body", """case when json_type(t.body,'$.target')='integer' then json_set(t.body,'$.target',
                    (select o.revision from temp.seen_numbers o where o.pid=t.pid and o.stored=json_extract(t.body,'$.target')))
                    else t.body end"""),
                ("decision_notes", "reason", "t.reason")):
            if table in tables:
                db.execute(f"""create temp view {table} as
                    select pid,revision,{column} from main.{table} where pid not in (select id from temp.seen_photos where hid)
                    union all select n.pid,n.revision,{shown} from temp.seen_numbers n
                    join main.{table} t on t.pid=n.pid and t.revision=n.stored""")

    # ------------------------------------------------------------------ the ledger

    def line(self, record):
        """A line record as this person sees it (a new dictionary; the same one when nothing is hidden)."""
        kept, hidden, _ = visible(entries_of(record), self.reader, weigh_line)
        return line_before(record, kept) if hidden else record

    def events(self, record):
        """The stored entries of a ledger record's history that this person may read."""
        history = record.get("overrideHistory") or []
        if record.get("sorting") or record.get("source") not in ("api", "run", "watch"):
            return history
        run, _, pid = str(record.get("decisionId")).rpartition("-")
        if record["source"] != "api" and not pid.isdecimal():
            return history
        weigh = weigh_line if record["source"] == "api" else weigh_photo(self.state, run, int(pid))
        _, hidden, _ = visible(entries_of(record), self.reader, weigh)
        gone = {entry.rev for entry in hidden}
        return [event for index, event in enumerate(history) if isinstance(event, dict) and
                (event.get("revision") if type(event.get("revision")) is int else index + 1) not in gone]

    def _candidates(self, db):
        """``(id, entries, regions)`` of the records that differ for this person."""
        from .operation_trends import FILL_REVISION

        ready = {row[0] for row in db.execute("select name from mes.sqlite_master where name in ('acted','trend_ready')")}
        done = len(ready) == 2 and db.execute("select done from mes.trend_ready where id=?", (FILL_REVISION,)).fetchone()
        if done and done[0]:
            settled = _settled_for(store.v2_dir(self.project), self.state)
            results = self.state.get("reviewResults")
            results = results if isinstance(results, dict) else {}

            def known(identifier, version):
                stored, answers = settled.get(identifier, (None, ()))
                return stored == version and all(answer in results for answer in answers)

            open_ = [identifier for identifier, version in db.execute("select id,version from mes.acted")
                     if not known(identifier, version)]
            rows = (db.execute("select * from mes.acted where id=?", (identifier,)).fetchone()
                    for identifier in open_)
        else:
            # Records of an earlier version are still being read (``operation_trends.prepare``): look at every one.
            settled = {}
            rows = filter(None, (self._acted(body) for (body,) in db.execute("select body from mes.decisions")))
        for identifier, line, version, history, regions in rows:
            entries = [Entry(*entry) for entry in json.loads(history)]
            regions = json.loads(regions)
            run, _, pid = identifier.rpartition("-")
            if not line and not pid.isdecimal():
                continue
            weigh = weigh_line if line else weigh_photo(self.state, run, int(pid))
            kept, hidden, _ = visible(entries, None, weigh)
            if not hidden and all(region_open(region, None, settled_at(kept, weigh)) for region in regions):
                keys = () if line else (f"second/inspection/{identifier}/{entry.rev}" for entry in entries)
                settled[identifier] = version, tuple(key for key in keys if key in (self.state.get("reviewResults") or {}))
                continue
            kept, hidden, _ = visible(entries, self.reader, weigh)
            since = settled_at(kept, weigh)
            if hidden or not all(region_open(region, self.reader, since) for region in regions):
                yield identifier, kept, since

    @staticmethod
    def _acted(body):
        try:
            return acted(json.loads(body))
        except (TypeError, ValueError, AttributeError, KeyError):
            return None

    def ledger(self, db):
        """Put this person's view in front of the attached ledger (``decisions`` instead of ``mes.decisions``, and so
        on). Begins a transaction, so that the view and the query read the same state. Returns whether anything
        differs."""
        if not db.in_transaction:
            db.execute("begin")
        bodies = self._bodies(db, list(self._candidates(db)))
        if not bodies:
            return False
        db.execute("create temp table seen_records(id text primary key, body text)")
        db.executemany("insert into temp.seen_records values(?,?)", bodies.items())
        db.execute("""create temp view decisions as select d.id as id, d.at as at, coalesce(s.body, d.body) as body
                      from mes.decisions d left join temp.seen_records s on s.id=d.id""")
        from . import operation_trends
        if not db.execute("select 1 from mes.sqlite_master where name='trend_facts'").fetchone():
            return True    # a ledger of an earlier version that no route has opened for writing yet
        operation_trends.shadow(db, {identifier: json.loads(body) for identifier, body in bodies.items()})
        return True

    def _bodies(self, db, candidates):
        found, missing = {}, {}
        for identifier, kept, since in candidates:
            row = db.execute("select body from mes.decisions where id=?", (identifier,)).fetchone()
            if not row:
                continue
            record = json.loads(row[0])
            if record.get("source") == "api":
                found[identifier] = json.dumps(self.line(record), ensure_ascii=False)
                continue
            key = (str(store.v2_dir(self.project)), identifier, self.reader, tuple(entry.rev for entry in kept),
                   hashlib.sha256(row[0].encode()).digest())
            with _guard:
                body = _bodies.get(key)
                if body is not None:
                    _bodies.move_to_end(key)
            if body is not None:
                found[identifier] = body
            else:
                run, _, pid = identifier.rpartition("-")
                missing.setdefault(run, []).append((int(pid), identifier, kept, since, key, record))
        for run, members in missing.items():
            for identifier, key, body, keep in self._run_bodies(run, members):
                found[identifier] = body
                if keep:
                    with _guard:
                        _bodies[key] = body
                        while len(_bodies) > BODIES:
                            _bodies.popitem(last=False)
        return found

    def _run_bodies(self, run, members):
        """The ledger records of some photos of one inspection, written again from the inspection as this person
        sees it (``decision_records.derive``)."""
        from . import decision_records, inspection
        from .decision_reasons import reason_details

        root = inspection.home(self.project) / run
        path = root / "run.sqlite"
        if root.is_symlink() or path.is_symlink() or not path.is_file():
            for pid, identifier, kept, since, key, record in members:
                yield identifier, key, json.dumps(photo_before(record, kept, self.reader, since), ensure_ascii=False), False
            return
        with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=30)) as db:
            db.row_factory = sqlite3.Row
            db.execute("begin")
            differs = self.run(db, run)
            checks = dict(db.execute("select id,outcome from temp.seen_photos where hid")) if differs and db.execute(
                "select 1 from sqlite_temp_master where name='seen_photos'").fetchone() else {}
            spec = json.loads(db.execute("select spec from main.run").fetchone()[0])
            for pid, identifier, kept, since, key, record in members:
                body = decision_records.derive(db, root, record.get("project"), inspection.photo_recipe(db, spec, pid), pid,
                                               previous=record, view=self.views.get(pid) if differs else None)
                body["reasonDetails"] = reason_details(body.get("reasons", []), body.get("fieldAssignment"))
                if pid in checks:
                    body["seenCheck"] = checks[pid]
                same = [event["actor"] for event in body["overrideHistory"]] == [entry.actor for entry in kept]
                yield identifier, key, json.dumps(body, ensure_ascii=False, allow_nan=False), same


def _details(db, pid):
    if "evidence" not in photo_history._tables(db):
        return None
    row = db.execute("select details from main.evidence where pid=?", (pid,)).fetchone()
    return json.loads(row[0]) if row else None


def line_before(record, kept):
    """A line record with only the entries ``kept`` of its history, derived again by the rules of ``verdicts``."""
    from . import carried

    row = json.loads(json.dumps(record))
    stored = {entry.rev: number for number, entry in enumerate(kept, 1)}
    history = [event for index, event in enumerate(row.get("overrideHistory") or [])
               if (event.get("revision") if type(event.get("revision")) is int else index + 1) in stored]
    carried.keep_line_base(row)
    for number, event in enumerate(history, 1):
        event["revision"] = number
        if isinstance(event.get("act"), dict) and type(event["act"].get("target")) is int:
            event["act"]["target"] = stored.get(event["act"]["target"])   # the visible number of what it is about
        if number == 1 or "previous" in event:
            event["previous"] = history[number - 2].get("decision") if number > 1 else None
    row["overrideHistory"] = history
    if not history:
        row.pop("legacyState", None)
    out = verdicts.line(row)
    row.update(verdict=out["verdict"], reasons=out["reasons"])
    for key in ("humanVerdict", "carriedDecision", "decisionSourceRun", "lineSecondCheck"):
        if out[key] is None:
            row.pop(key, None)
        else:
            row[key] = out[key]
    for key in ("partCheck", "secondCheck"):
        row.pop(key, None)
    return row


def photo_before(record, kept, reader, since):
    """The ledger record of an inspected photo whose inspection is gone. What the model said about it is not known
    any more: no reason is given (``decision_records.decision_response`` does the same for an undecided one)."""
    numbers = {entry.rev for entry in kept}
    history = [event for event in record.get("overrideHistory") or [] if event.get("revision") in numbers]
    last = history[-1].get("decision") if history else None
    regions = [region if region_open(region, reader, since) else unanswered(region)
               for region in record.get("regionDecisions") or []]
    if isinstance(record.get("regionHistory"), list):
        record = dict(record, regionHistory=[answer for answer in record["regionHistory"] if isinstance(answer, dict)
                                             and answer_open(answer.get("actor"), answer.get("at"), reader, since)])
    row = dict(record, verdict=verdicts.LABEL.get(last, "재검"), humanVerdict=last,
               reasons=["operator_decision"] if last else [], overrideHistory=history, regionDecisions=regions,
               carriedDecision=None)
    for key in ("partCheck", "secondCheck", "fieldReviewPolicy", "fieldOpenedAt", "driftReviewHeld", "saidPass"):
        row.pop(key, None)
    if not row.get("regionHistory"):
        row.pop("regionHistory", None)
    return row


def outcomes(db, state, run_id, photo_ids=None, *, ordered=False):
    """The second checks of an inspection as this connection shows it: ``review_claims.inspection_check_outcomes`` of
    the stored decisions, with the photos ``Seen.run`` changed taken from the view."""
    if not db.execute("select 1 from sqlite_temp_master where name='seen_photos'").fetchone():
        yield from review_claims.inspection_check_outcomes(db, state, run_id, photo_ids, ordered=ordered)
        return
    changed = dict(db.execute("select id,outcome from temp.seen_photos"))
    found = [(pid, outcome) for pid, outcome in review_claims.inspection_check_outcomes(db, state, run_id, photo_ids)
             if pid not in changed]
    wanted = None if photo_ids is None else set(photo_ids)
    found += [(pid, outcome) for pid, outcome in changed.items() if outcome and (wanted is None or pid in wanted)]
    yield from sorted(found) if ordered else found


def changed(db):
    """The photos of which this connection hides a decision (``Seen.run``)."""
    if not db.execute("select 1 from sqlite_temp_master where name='seen_photos'").fetchone():
        return frozenset()
    return frozenset(row[0] for row in db.execute("select id from temp.seen_photos where hid"))


def of(request, project):
    """The view of the account asking, or None when it reads the records as stored."""
    reader = getattr(request.state, "hidden_reader", None)
    return Seen(project, request.state.hidden_state, reader) if reader else None


def for_account(project, state, actor):
    """The same outside a request of this one project (the start screen, another project's queue, the assistant)."""
    from . import access

    reader = access.hidden_reader(state, actor)
    return Seen(project, state, reader) if reader else None
