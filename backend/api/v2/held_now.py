"""Which stored passes of inspected photos are a re-check now because of something outside their own inspection.

``pass_stops.Stops`` says it of one photo, wherever that photo is shown. A sum, a filter and a work list cannot ask it of every
photo of a project, so they ask here, of the ledger alone, and ALL OF THEM HERE: the summary of an inspection and its filter,
the overview, 오늘, the work list, the search and the trends. The five conditions, in the order in which ``CONDITIONS`` names them:

- a reject that nobody can link to its photo (``mes.unlinked_words``): it holds every pass of the project;
- the watch over changes (``pass_stops._change_watch``): it holds the passes the model gave, by what their photos' arrival
  kept (``drift_watch.intake``). A record that kept nothing of it is no pass;
- what people say of the same picture elsewhere (``carried.standing``): a reject, a dispute, a reject in an inspection that was
  deleted. It holds the model's passes and a person's own, also one given after that reject;
- how a photo came in (``pass_stops._signal``): without a completion signal the model alone passes none;
- this release (``release_gate.automatic_pass``): while it opens no automatic pass, every pass that an earlier one gave by the
  model alone waits for a person (docs/rebuild/design-release-locks-2026-12-23.md, 3.3).

The other stops of a model's pass (another operating model, a changed criterion, region or good label, other files) end the
passes of a whole period at once and are no work for a person: such a photo is in no list, and its own page says who can pass it.

The passes the model gave are named by ``trend_waiting`` (``PASSED``). WHILE THAT TABLE IS BEING FILLED AFTER AN UPDATE nobody can
say cheaply which of them something holds, so all of them wait (``Held.rest``): no sum says more passes than the photos do, for
any length of time (R682). They are found by the facts of the trends then, or by the records where those are not counted yet
either (``Held.passes``), and an inspection counts its own photos (``Held.inside``)."""
from collections import Counter, OrderedDict, defaultdict
from contextlib import closing, nullcontext
from functools import cached_property
import json
import os
import sqlite3
import time
from typing import NamedTuple

import numpy as np

from backend import release_gate
from .errors import ApiV2Error
from . import at_rest, carried, decision_reasons, decision_records, drift_watch, inspection, model_binding, opinions, pass_stops, record_recovery, record_wait, review_claims, store, stored_values, verdicts, waiting_order, waiting_records, watch

# Named in the queries: SQLite takes the index of the kinds instead and reads every pass of the model.
BASIS = "indexed by trend_waiting_model"
OLDEST = "indexed by trend_waiting_oldest"   # else it sorts every pass of the model for each part of the list
MODEL = f"w.kind={waiting_records.PASSED} and w.id not in (select id from mes.trend_lookup where dirty=1)"
# The same passes while ``trend_waiting`` is not complete. One that repeats a decision is among them: it is none either.
BY_FACTS = """(select id,at,'' as basis from mes.trend_facts
    where final='P' and human is null and trial=0 and instr(id,'-')>0) w"""
SAYS_PASS = f"""case when json_valid(body) then
    {stored_values.verdict_sql()}='합격' and json_extract(body,'$.source') in ('run','watch')
    and json_extract(body,'$.humanVerdict') is null and not coalesce(json_extract(body,'$.trial'),0)
    and not coalesce(json_extract(body,'$.sorting'),0) end"""
BY_RECORDS = f"(select id,at,'' as basis from mes.decisions where {SAYS_PASS}) w"
# The facts, and the records that were written past the index: what these say now, or said when they were counted.
BY_BOTH = f"""(select id,at,'' as basis from mes.trend_facts
    where final='P' and human is null and trial=0 and instr(id,'-')>0
    union all select d.id,d.at,'' from mes.trend_lookup l cross join mes.decisions d on d.id=l.id where l.dirty=1 and {SAYS_PASS}
    and not exists(select 1 from mes.trend_facts f where f.id=d.id and f.final='P' and f.human is null and f.trial=0)) w"""
UNFILLED = "evidence_check_running"   # their reason when this release opens the automatic pass
PREPARING = "이전 결정 기록을 정리하는 중입니다. 정리가 끝나면 확인할 목록과 건수를 표시합니다. 잠시 뒤 다시 시도하십시오."


INSPECTIONS = 2000   # of so many it is remembered what their photos were judged by (``_judged_there``)
UNINDEXED = 2000   # so many records that were written past the index are read by one question. More: the index is not whole


class Hold(NamedTuple):
    reason: str
    # Who can end it. None: whoever may decide the photo, because the model gave the pass.
    people: frozenset | None = None


class Held:
    """The answer at one moment. ``persons`` and ``rejected``: ``{record: Hold}`` of the passes people gave, and of the model's
    passes on a picture somebody rejected. The model's passes that are held together are asked for (``model``)."""

    def __init__(self, project=None, state=None, db=None):
        self.project, self.persons, self.rejected = project, {}, {}
        self.watch, self.closed, self.unlinked, self.exempt, self.ready = None, {}, False, "", False
        # The reason of this release, which holds what nothing else does. It rests on nothing that is stored.
        self.release = None if release_gate.automatic_pass() else release_gate.AUTOMATIC_PASS_CODE
        self.rest = self.release   # the same, and while the index is being filled a reason in any case
        self.asks = False     # is there a ledger to ask?
        self.facts = False    # do the facts of the trends name every record?
        self.late = False     # were some records written past the index?
        self.itself = set()   # of these records the ones that the review list shows by what they say themselves
        self.oldest, self.kept, self.unkept = "", None, True   # an index and a table that an older ledger gets when it is next written
        if db is None or not record_wait.first(db, "select 1 from mes.sqlite_master where name='photo_decisions'").fetchone():
            return
        state = state or {}
        self.asks, self.ready = True, waiting_records.ready(db)
        if db.execute("select 1 from mes.sqlite_master where name='trend_lookup'").fetchone():
            late, = db.execute("select count(*) from (select 1 from mes.trend_lookup where dirty=1 limit ?)", (UNINDEXED + 1,)).fetchone()
            self.late, self.ready = bool(late), self.ready and late <= UNINDEXED
        self.deleted = inspection.deleted_run_ids(state)
        if db.execute("select 1 from mes.sqlite_master where name='unlinked_words'").fetchone():
            photos = {f"{run}-{pid}" for run, pid in pass_stops.unlinked_holds(db, self.deleted)}
            self.unlinked = bool(photos)
            self.exempt = photos.pop() if len(photos) == 1 else ""   # it says nothing against itself
        self.watch = _Watch(project, state)
        # The watch checks which ledger its last look used. A second connection could be kept out by the writer waiting for
        # this one, and could see another moment. The answer outlives the ledger, so it keeps what the watch asks of it.
        self.watch.stops.ledger = drift_watch.LedgerSeen(self.watch.stops.state, db)
        self.rest = self.release or (None if self.ready else UNFILLED)
        self.facts = _counted(db)
        apart = {}
        if self.ready:
            self.closed = self.watch.keys(db)
            made = {name for name, in db.execute(
                "select name from mes.sqlite_master where name in ('trend_waiting_oldest','trend_run_passes')")}
            self.oldest = OLDEST if "trend_waiting_oldest" in made else ""
            self.unkept = "trend_run_passes" not in made
            unsigned, apart = self.watch.unsigned(db, self.closed, self.deleted, self.unkept)   # the watch over changes is asked first
            self.closed = {**self.closed, **unsigned}
        self._by_picture(db, state)
        for identifier, reason in apart.items():   # what was said of the picture goes first
            self.rejected.setdefault(identifier, Hold(reason))
        if self.unlinked:
            self.persons.update((identifier, Hold(record_recovery.UNLINKED, frozenset())) for identifier, in db.execute(
                """select p.run||'-'||p.pid from mes.photo_decisions p join mes.trend_facts f on f.id=p.run||'-'||p.pid
                   where p.decision='OK' and p.trial=0 and p.sorting=0 and f.final='P' and f.human='OK'""" if self.facts else
                f"""select d.id from mes.photo_decisions p join mes.decisions d on d.id=p.run||'-'||p.pid
                   where p.decision='OK' and p.trial=0 and p.sorting=0 and case when json_valid(d.body) then
                       {stored_values.verdict_sql("d.body")}='합격' and json_extract(d.body,'$.humanVerdict')='OK' end""")
                if identifier != self.exempt and identifier.rpartition("-")[0] not in self.deleted)

    def _by_picture(self, db, state):
        """The passes whose picture somebody spoke about elsewhere: few, and each is asked as its own page asks."""
        weighs = review_claims.checking(state) or bool(state.get("reviewResults"))
        said = """select pixels from mes.line_words where word is not null
                  union select pixels from mes.photo_decisions p where sorting=0 and pixels is not null and (decision='NG'
                    or exists(select 1 from mes.photo_disputes d where d.run=p.run and d.pid=p.pid))"""
        if db.execute("select 1 from mes.sqlite_master where name='deleted_words'").fetchone():
            said += " union select pixels from mes.deleted_words where opinion='NG'"
        # A pass that waits for its second person, or that one of them answered about, weighs as well.
        twice = " union select pixels from mes.photo_decisions where sorting=0 and pixels is not null group by pixels having count(*)>1"
        every = " union select pixels from mes.photo_decisions where sorting=0 and pixels is not null"
        known, people, words = {}, {}, {}

        def against(pixels, photo, person):
            """The reason and the word that stand against passing this picture, or None (``pass_stops._rejected``)."""
            word = carried.standing(db, pixels, None, trial=False, sorting=False, exclude=photo, state=None if person else state,
                                    catalogue=state, deleted=self.deleted, known=known)
            return (word.get("reason") or verdicts.CONFLICT, word) if verdicts.against_pass(word) else None

        def spoken(identifier):
            if identifier not in people:
                people[identifier] = _spoken(db, identifier, state)
            return people[identifier]

        for run, pid, pixels in db.execute(
                f"""select p.run,p.pid,p.pixels from ({said + (twice if weighs else "")}) s cross join mes.photo_decisions p on p.pixels=s.pixels
                    where p.decision='OK' and p.trial=0 and p.sorting=0""").fetchall():
            if run in self.deleted or (found := against(pixels, (run, pid), True)) is None:
                continue
            identifier, (reason, word) = f"{run}-{pid}", found
            own = spoken(identifier)
            if own is None:
                continue   # no pass any more: it was sent back when the reject came
            if reason == verdicts.DELETED_REJECT:
                able = frozenset(carried.rejecters(db, pixels, self.deleted, state))
            else:
                row = word["row"] or {}
                there = spoken(row.get("line") or f"{row.get('run')}-{row.get('pid')}") or {}
                able = frozenset(name for name, opinion in {**there, **own}.items() if name)
            self.persons[identifier] = Hold(reason, able)
        if not self.ready:
            return
        # The model's passes: the answer is the same for every photo of a picture, none of which a person has decided.
        for pixels, identifier in db.execute(
                f"""select s.pixels,w.id from ({said + (every if weighs else "")}) s cross join mes.trend_waiting w
                    on w.digest=substr(s.pixels,1,{waiting_records.PICTURE}) where {MODEL}""").fetchall():
            run, _, pid = identifier.rpartition("-")
            if run in self.deleted:
                continue
            if pixels not in words:
                words[pixels] = against(pixels, (run, int(pid)), False)
            if words[pixels]:
                self.rejected[identifier] = Hold(words[pixels][0])
        # A record that was written past the index says it itself, until the background has read it again.
        late = db.execute("""select d.id,d.body from mes.trend_lookup l cross join mes.decisions d on d.id=l.id
                             where l.dirty=1 limit ?""", (UNINDEXED,)).fetchall()
        doubts = {identifier: said for identifier, *said in db.execute(
            f"""select id,case when json_valid(body) then {decision_records.ILLEGIBLE} end,
                       case when json_valid(body) then {waiting_records.PHOTO_DAMAGED} end
                from mes.decisions where id in (select value from json_each(?))""", (json.dumps([identifier for identifier, _ in late]),))} if late else {}
        for identifier, body in late:
            illegible, damaged = doubts[identifier]
            row, (run, _, pid) = record_recovery.readable(body), identifier.rpartition("-")
            if row is None or row.get("trial") or run in self.deleted or not pid.isdecimal() or not _models_own(row):
                continue
            if damaged or illegible and decision_records.unmatched(row, state):
                # It waits because of what its own record cannot say, as the index will have it: no second reason, and no second place.
                self.itself.add(identifier)
                continue
            reason = self._outside(identifier, *_arrival(row)) or row.get("pixels") and (
                against(row["pixels"], (run, int(pid)), False) or [None])[0] or self.watch.signal(
                    identifier, row.get("passBasis"), row.get("intake")) or self.release
            if reason:
                self.rejected[identifier] = Hold(reason)

    def model(self, where="1", args=(), *, few=False, whole=False, index=""):
        """``(query, arguments)`` for the model's passes that are held together: ``id`` and ``reason``. ``where``: about ``w``, the
        rows of ``trend_waiting``. ``few``: it names few of them, so they are found by their identifiers.
        ``whole``: every row is read, in no order. (A list that is read in parts goes by the identifiers.) ``index``: the one to take."""
        if not self.together:
            return "select null as id,null as reason where 0", ()
        column = "+w.basis" if few or self.unlinked else "w.basis"
        whose, said = f"{column} in ({','.join('?' * len(self.closed))})", list(self.closed)
        last = f"'{self.rest}'" if self.rest else "null"
        reason = f"case w.basis{' when ? then ?' * len(self.closed)} else {last} end" if self.closed else last
        named = [value for pair in self.closed.items() for value in pair]
        if self.rest:
            whose, said = "1", []
        if self.unlinked:   # it holds every pass but the one it may be about
            if not self.rest:
                whose, said = f"(w.id is not ? or {whose})", [self.exempt, *said]
            reason, named = f"case when w.id is not ? then '{record_recovery.UNLINKED}' else {reason} end", [self.exempt, *named]
        index = index or BASIS if whole and not few and not self.unlinked and not self.rest else index
        passes, named_so = self.passes(index)
        return f"select w.id,{reason} as reason from {passes} where {named_so} and {whose} and {where}", (*named, *said, *args)

    def passes(self, index=""):
        """``(relation w, condition)`` of the passes the model gave, with ``id``, ``at`` and ``basis``."""
        return (f"mes.trend_waiting w {index}", MODEL) if self.ready else (
            BY_RECORDS if not self.facts else BY_BOTH if self.late else BY_FACTS, "1")

    def table(self, db):
        """All the passes of the model that are held, in ``temp.held_models`` of this connection, for a query over many records."""
        db.execute("drop table if exists temp.held_models")
        db.execute("create temp table held_models(id text primary key) without rowid")
        query, args = self.model(whole=True)
        db.execute(f"insert or ignore into temp.held_models select id from ({query})", args)
        db.executemany("insert or ignore into temp.held_models values(?)", ((identifier,) for identifier in self.rejected))

    def same(self, other):
        """Do both hold the same passes?"""
        return all(getattr(self, name) == getattr(other, name) for name in (
            "rest", "unlinked", "exempt", "closed", "persons", "rejected"))

    @property
    def together(self):
        """Is there a hold over many of the model's passes at once?"""
        return self.asks and bool(self.rest or self.ready and (self.unlinked or self.closed))

    def photo(self, identifier, model, known, intake, *, came=False, judged=None):
        """The reason for this pass of the model, whose record is at hand (``known``: it keeps what it was judged by). None:
        nothing here holds it. ``came``: ask as well how the photo came in; ``judged`` is the ``passBasis`` then."""
        rejected = self.rejected[identifier].reason if identifier in self.rejected else None
        return (self._outside(identifier, model, known, intake) or rejected
                or came and self.watch and self.watch.signal(identifier, judged, intake) or self.rest)

    def _outside(self, identifier, model, known, intake):
        if self.unlinked and identifier != self.exempt:
            return record_recovery.UNLINKED
        return self.watch.reason(model, known, intake) if self.watch else None

    def first(self, identifier, reason):
        """``reason``: of the passes that are held together. What was said of the picture goes before how the photo came in and
        before the release."""
        return self.rejected[identifier].reason if reason in (self.rest, watch.NO_SIGNAL) and identifier in self.rejected else reason

    def record(self, row):
        """``photo`` for a stored record that says pass: only a pass the model gave alone is asked about."""
        return None if not _models_own(row) else self.photo(row.get("decisionId"), *_arrival(row), came=True,
                                                            judged=row.get("passBasis"))

    def of(self, run, *, ledger=None):
        """``{photo: Hold}`` of one inspection."""
        found = dict(self._runs.get(run, {}))
        if self.together:
            query, args = self.model("w.id>=? and w.id<?", record_recovery.keys(run), few=True)
            with opened(self.project, ledger) as db:
                found.update((int(identifier.rpartition("-")[2]), Hold(self.first(identifier, reason))) for identifier, reason in db.execute(query, args))
        return found

    def inside(self, run, db, spec):
        """``of`` for a reader that has the inspection open (``db``, ``spec``). Where every pass of the model waits, the inspection
        itself says which of its photos the model alone passed: also one that no ledger, or none of this version, names."""
        if not self.rest:
            return self.of(run)
        found = dict(self._runs.get(run, {}))
        if not spec.get("trial"):
            for pid, in db.execute("""select s.id from status_items s join photos p on p.id=s.id
                                      where s.processed=1 and s.pending=0 and s.bucket=json_quote('OK') and p.decision is null"""):
                unlinked = self.unlinked and f"{run}-{pid}" != self.exempt
                found.setdefault(pid, Hold(record_recovery.UNLINKED if unlinked else self.rest))
        return found
    def keep_numbers(self, db):
        """Read ``counted`` for every inspection at once, for a page that sums over them."""
        if self.together and not self.unkept:
            self.kept, self.dirty = defaultdict(dict), {
                identifier.rpartition("-")[0] for identifier, in db.execute("select id from mes.trend_lookup where dirty=1")}
            for run, basis, n in db.execute("select run,basis,n from mes.trend_run_passes"):
                self.kept[run][basis] = n

    def counted(self, run):
        """``(passes, held, named)`` of one inspection, without reading its records: how many passes the model gave in it, how many of
        them are held together, and those of ``of`` that are held by a word of their own and are not among them. None: only
        ``inside`` says it. Nothing is held together then, or the index does not name every record yet."""
        if not self.together or self.unkept or self.unlinked and self.exempt.rpartition("-")[0] == run:
            return None
        named = self._runs.get(run, {})
        numbers, dirty, among = self.kept.get(run, {}) if self.kept is not None else None, self.kept is not None and run in self.dirty, ()
        if numbers is None or named and not dirty:
            with opened(self.project) as db:
                if numbers is None:
                    dirty = db.execute("select 1 from mes.trend_lookup where dirty=1 and id>=? and id<? limit 1", record_recovery.keys(run)).fetchone()
                    numbers = dict(db.execute("select basis,n from mes.trend_run_passes where run=?", (run,)))
                if named:
                    query, args = self.model("w.id in (select value from json_each(?))", (json.dumps([f"{run}-{pid}" for pid in named]),), few=True)
                    among = {int(identifier.rpartition("-")[2]) for identifier, _ in db.execute(query, args)}
        if dirty:
            return None
        passes = sum(numbers.values())
        held = passes if self.release or self.unlinked else sum(n for basis, n in numbers.items() if basis in self.closed)
        return passes, held, {pid: hold for pid, hold in named.items() if pid not in among}

    def number(self, run, db):
        """How many passes of this inspection are held, without naming them."""
        named = self._runs.get(run, {})
        query, args = self.model("w.id>=? and w.id<? and w.id not in (select value from json_each(?))",
                                 (*record_recovery.keys(run), json.dumps([f"{run}-{pid}" for pid in named])), few=True)
        return len(named) + db.execute(f"select count(id) from ({query})", args).fetchone()[0]

    def deleted_run(self, run, entry):
        """The summary that was stored when an inspection was deleted (``entry``: of ``archivedInspections``). A deletion before
        this release counted what the model alone had passed as passed; the records of the photos stay, so those are counted as
        waiting here. A deletion under this release has done so itself and says it (``passesHeld``)."""
        summary = entry["summary"]
        passes = (summary.get("counts") or {}).get("OK")
        if not passes or entry.get("passesHeld") or summary.get("mode") == "sorting":
            return summary
        if not self.release and not (summary.get("watch") if self.asks else watch.without_signal(summary)):
            return summary   # a watch: how its photos came in is asked of their records, as every sum asks it (Z77)
        number = passes   # nobody can say any more which of them a person gave
        if self.asks:
            with opened(self.project) as db:
                number = min(passes, self.number(run, db))
        counts = {**summary["counts"], "OK": passes - number, "REVIEW": summary["counts"].get("REVIEW", 0) + number}
        return dict(summary, counts={key: n for key, n in counts.items() if n}, reviewCount=summary["reviewCount"] + number)

    @cached_property
    def _runs(self):
        found = defaultdict(dict)
        for identifier, hold in (*self.rejected.items(), *self.persons.items()):
            run, _, pid = identifier.rpartition("-")
            found[run][int(pid)] = hold
        return found

    def settings(self, state):
        """``state`` for a sum that asks ``decision_records.held_by_answer`` of the passes people gave."""
        return store.copied(state, **{review_claims.HELD_PASSES: {key: hold.reason for key, hold in self.persons.items()}}) if self.persons else state


def _arrival(row):
    """Of a stored record, what the watch over changes is asked with (``Held.photo``)."""
    return row.get("modelId"), isinstance(row.get("passBasis"), dict), row.get("intake")


def _models_own(row):
    """Of a record that is no trial: does the pass rest on the model alone (``waiting_records.MODELS_OWN``)?"""
    return (stored_values.verdict(row.get("verdict")) == "합격" and row.get("source") in ("run", "watch") and not row.get("sorting")
            and all(row.get(key) is None for key in ("humanVerdict", "decisionSourceRun", "carriedDecision")))


def _counted(db):
    """Do the facts of the trends (``operation_trends.prepare``) name every record?"""
    from .operation_trends import FILL_REVISION

    return bool(db.execute("select 1 from mes.sqlite_master where name='trend_ready'").fetchone()
                and db.execute("select 1 from mes.trend_ready where id=? and done", (FILL_REVISION,)).fetchone())


class _Watch:
    """The watch over changes, asked once for all the passes whose photos came in alike (``waiting_records.arrival``)."""

    def __init__(self, project, state):
        # Without a connection of the caller: a record can be asked about after it is closed.
        self.stops, self.said = pass_stops.Stops(project, state, None), {}

    def reason(self, model, known, intake):
        text = waiting_records.arrival(model, known, intake)
        if text not in self.said:
            model, intake = json.loads(text)
            self.said[text] = self.stops._asked(pass_stops._change_watch, self.stops,
                                                pass_stops.Pass(pass_stops.PHOTO, pass_stops.OWN, model, intake=intake))
        return self.said[text]

    def signal(self, identifier, judged, intake):
        """Was this photo taken in without a completion signal (``pass_stops._signal``)? Then a person passes it."""
        def ask():
            run, _, pid = identifier.rpartition("-")
            return pass_stops._signal(self.stops, pass_stops.Pass(
                pass_stops.PHOTO, pass_stops.OWN, judged=judged, photo=(run, int(pid)), intake=intake))
        return self.stops._asked(ask)

    def unsigned(self, db, closed, deleted, unkept):
        """``({basis: reason}, {photo: reason})``. The way photos came in belongs to their inspection, as the row of a photo asks it.
        A basis has the start of the inspection in it and nearly always names one alone. Where the inspections of a basis
        differ, the photos of those without a signal are named one by one. ``closed``: held already, and not asked about."""
        runs = defaultdict(list)
        for run, basis in db.execute(f"""select distinct {waiting_records.RUN_IN_NAME.format("w.")},w.basis from mes.trend_waiting w
                where w.kind={waiting_records.PASSED}""" if unkept else "select run,basis from mes.trend_run_passes"):
            if run not in deleted:
                runs[basis].append(run)
        found, apart = {}, {}
        for basis, body in _bases(db, records=True):
            if basis in closed or not runs[basis]:
                continue
            row = record_recovery.readable(body) or {}
            said = {run: self.signal(f"{run}-0", row.get("passBasis"), row.get("intake")) for run in runs[basis]}
            if len(set(said.values())) == 1:
                if reason := said[runs[basis][0]]:
                    found[basis] = reason
            else:
                for run in filter(said.get, said):
                    apart.update((identifier, said[run]) for identifier, in db.execute(
                        f"select w.id from mes.trend_waiting w where w.id>=? and w.id<? and w.basis=? and {MODEL}",
                        (*record_recovery.keys(run), basis)))
        return found, apart

    def keys(self, db):
        """``{basis: reason}`` of the rows of ``trend_waiting`` that it holds. One record says for all of a basis what was read
        when its photo came in: the index leads from one basis to the next, whatever the number of the records."""
        found = {}
        for basis, example in _bases(db):
            if reason := self.reason(*waiting_records.arrived(example)):
                found[basis] = reason
        return found


def _bases(db, *, records=False):
    """``(basis, what was read when the photo came in)`` of the model's passes, one example for all that came in alike."""
    last = ""
    while row := db.execute(f"""select basis from mes.trend_waiting {BASIS} where kind={waiting_records.PASSED} and basis>?
                                order by basis limit 1""", (last,)).fetchone():
        last, = row
        # A body that was damaged since the index read it is no example. Where there is no other, it says nothing, and that holds them.
        for example in (f"""{"d.body" if records else waiting_records.ARRIVAL} from mes.trend_waiting w {BASIS} cross join mes.decisions d on d.id=w.id
                            where w.basis=? and json_valid(d.body) and {MODEL}""", f"x'' from mes.trend_waiting w {BASIS} where w.basis=? and {MODEL}"):
            if found := db.execute(f"select {example} limit 1", (last,)).fetchone():
                yield last, found[0]
                break


def bases(db, model):
    """The ``basis`` of every row of ``trend_waiting`` that is a pass of this model."""
    return [basis for basis, example in _bases(db) if waiting_records.arrived(example)[0] == model]


def name_words(db, project, jid, items, blind, *, ledger=None):
    """Say on each photo that a word about the same picture elsewhere holds which photo that word is on (``rejectElsewhere``).
    ``items``: with their verdict of now. ``blind``: the person asking, when they decide without being told of a first opinion;
    they learn nothing here while this photo or the other one waits for their own (``decision_records.hidden_review``), nor that
    the decision of an earlier inspection waits (``decision_reasons.before_the_source``)."""
    if blind:
        decision_reasons.neutral_rows(items)
    asked = [item for item in items if verdicts.CONFLICT in (item.get("returnedFor") if item.get("needsReview") else None,
                                                             item.get("reasonCode"))]
    if not asked:
        return
    from . import inspection_evidence

    state = store.metadata(project)[0]
    deleted, known, names = inspection.deleted_run_ids(state), {}, {}
    with opened(project, ledger) as book:
        def record(identifier):
            row = book.execute("select body from mes.decisions where id=?", (identifier,)).fetchone()
            return record_recovery.readable(row[0]) if row else None

        for item in asked:
            own = record(f"{jid}-{item['id']}")
            pixels = (inspection_evidence.read(db, item["id"]) or {}).get("pixels")
            if own is None or not pixels:
                continue
            given = item.get("decision") or item.get("needsReview")   # a person's pass, also one that came back
            row = carried.standing(book, pixels, None, trial=False, sorting=False, exclude=(jid, item["id"]), deleted=deleted,
                                   state=None if given else state, catalogue=state, known=known)["row"]
            there = row and (row.get("line") or row.get("run") and f"{row['run']}-{row['pid']}")
            word = record(there) if there else None
            if word is None or blind and (decision_records.hidden_review(own, state, blind)
                                          or decision_records.hidden_review(word, state, blind)):
                continue
            run = None if row.get("line") else row["run"]
            if run and run not in names:
                names[run] = _run_name(project, run)
            name = word.get("name")
            item["rejectElsewhere"] = dict(
                run=run, runDisplayName=names.get(run), photoId=row["pid"] if run else None, lineDecisionId=row.get("line"),
                photoName=name if isinstance(name, str) else None, disputed=bool(row.get("disputed") or not row.get("reject")))


def _run_name(project, run):
    from . import display_names, stored_values

    root = inspection.home(project) / run
    try:
        if root.is_symlink() or not store.run_file(root):
            return None
        with inspection.connection(root) as other:
            spec = stored_values.run_spec(other)
        return spec.get("displayName") or display_names.run_name(spec)
    except Exception:   # the link is worth more than the name
        return None


MODEL_PAGE = {
    "model_not_designated": "model", "pass_rule_changed": "settings",
    "normal_label_required": "settings", "normal_label_changed": "settings",
    "inspection_region_hidden": "region", "inspection_region_changed": "region", "inspection_region_unreadable": "region",
    "model_files_changed": "model", "model_files_unconfirmed": "model",
    "pass_candidate_held": "evidence", "label_added_after_training": "evidence",
}


# What a record says of the settings it was judged under. One without any of them is of an earlier version.
SETTINGS = frozenset({"task", "createdAt", "designationRevision", "normalRevision", "passRuleRevision", "region"})


def model_stops(held, db, state, present, count_rows=None):
    """Partition model holds for the work list, in the snapshot of its photo rows. ``count_rows``: how many of the indexed rows of
    these bases there are to count (``waiting_order``), so that a great many are not asked one by one.

    A person still has to decide every model pass in the shipped release.
    Only when automatic pass is open can one action replace those decisions.
    Unreadable evidence always belongs to the affected photo.
    """
    if not held.ready:
        return []
    stops = pass_stops.Stops(held.project, state, db)
    checks = [condition for condition in pass_stops.CONDITIONS if condition.name in (
        "settings", "inspection_region", "model_files", "stored_evaluation", "region_evaluated")]

    def reason(record):
        basis = record.get("passBasis")
        if basis is None or isinstance(basis, dict) and not SETTINGS.intersection(basis):
            return None   # an earlier record: no model-wide change inferred from absent settings
        if not isinstance(basis, dict) or not SETTINGS.issubset(basis):
            return pass_stops.UNREADABLE
        identifier = record.get("decisionId")
        if not isinstance(identifier, str) or not identifier.rpartition("-")[2].isdecimal():
            return None
        if held.release:
            return None   # the files of the model are asked about without the ledger (``files_unconfirmed``)
        given = stops._given(record, kept=False)
        for condition in checks:
            if code := stops._asked(condition.ask, stops, given):
                return code if code in MODEL_PAGE else pass_stops.UNREADABLE

    # A basis includes the stored settings. A damaged one must not refuse
    # the list, or take the other settings of that arrival out of it.
    counts, reasons = Counter(), {}
    for basis, body in _bases(db, records=True):
        if basis in held.closed:
            continue
        code = reason(record_recovery.readable(body) or {})
        if code == pass_stops.UNREADABLE:
            held.closed[basis] = code
        elif code:
            reasons[basis] = code

    def count(identifier, code):
        if identifier.rpartition("-")[0] not in held.deleted and identifier not in held.rejected and present(identifier):
            counts[code] += 1

    if reasons and count_rows and not held.unlinked:
        for basis, number in count_rows(list(reasons)).items():
            counts[reasons[basis]] += number
    elif reasons:
        # Only the affected bases. The kept totals cannot tell a missing
        # file from a photo, or which passes have an objection of their own.
        where, args = ("w.id=?", (held.exempt,)) if held.unlinked else (
            "w.basis in (select value from json_each(?))", (json.dumps(list(reasons)),))
        for identifier, basis in db.execute(f"""select w.id,w.basis from mes.trend_waiting w
                                                where {where} and {MODEL}""", args):
            if basis in reasons:
                count(identifier, reasons[basis])
    if held.late:
        # MODEL above excludes every dirty id. Use its current body exactly once.
        for identifier, body in db.execute("""select l.id,d.body from mes.trend_lookup l
                cross join mes.decisions d on d.id=l.id where l.dirty=1"""):
            if identifier in held.itself or identifier in held.rejected and held.rejected[identifier].reason != held.release:
                continue
            record = record_recovery.readable(body) or {}
            if _models_own(record) and not record.get("trial") and (code := reason(record)):
                if code == pass_stops.UNREADABLE:
                    if identifier.rpartition("-")[0] not in held.deleted:
                        held.rejected[identifier] = Hold(code)
                else:
                    count(identifier, code)
    return [dict(projectId=held.project["id"], reason=code, count=n, page=MODEL_PAGE[code])
            for code, n in sorted(counts.items()) if n > 0]


def _judged(record):
    """``(model, identity of its files, designation)`` by which this record says it was judged. None: a version that kept this in the
    inspection alone wrote it. False: what it says is damaged, and the photo itself says so."""
    basis = record.get("passBasis")
    if basis is None or isinstance(basis, dict) and not SETTINGS.intersection(basis):
        return None
    if not isinstance(basis, dict) or not SETTINGS.issubset(basis):
        return False
    return record.get("modelId"), basis.get("modelFingerprint"), basis["designationRevision"]


def judged_files(held, db, present):
    """What the photos that wait in the shipped release say about the files that judged them, read in the snapshot of the
    list: ``(known, older)``. ``known``: ``_judged`` of one waiting photo for all that were judged alike. ``older``: ``{(inspection,
    model): photos}`` where only the inspection says it, with the photos that the index does not name; the others are read when it matters
    (``waiting_in``). A photo in a deleted inspection, or one that is gone, does not wait and says nothing."""
    known, older = set(), {}
    if not (held.ready and held.release):
        return known, older

    def waits(identifier):
        run, _, pid = identifier.rpartition("-")
        return pid.isdecimal() and run not in held.deleted and present(identifier)

    for basis, example in list(_bases(db, records=True)):
        if not (record := record_recovery.readable(example)):
            continue   # none of them can be read, and each photo says so
        judged = _judged(record)
        if judged is None:
            # One row for each inspection. Its photos can be as many as the project has.
            of = "select run from mes.trend_run_passes where basis=?" if not held.unkept else (
                f"""select distinct substr(rtrim(w.id,'0123456789'),1,length(rtrim(w.id,'0123456789'))-1)
                    from mes.trend_waiting w {BASIS} where w.basis=? and {MODEL}""")
            older.update({(run, record.get("modelId")): [] for run, in db.execute(of, (basis,)) if run not in held.deleted})
        elif judged:
            with closing(db.execute(f"select w.id from mes.trend_waiting w {BASIS} where w.basis=? and {MODEL}", (basis,))) as rows:
                if any(waits(identifier) for identifier, in rows):
                    known.add(judged)
    if held.late:
        for identifier, body in db.execute("""select l.id,d.body from mes.trend_lookup l
                cross join mes.decisions d on d.id=l.id where l.dirty=1"""):
            record = record_recovery.readable(body) or {}
            if identifier not in held.itself and _models_own(record) and not record.get("trial") and waits(identifier):
                run, _, pid = identifier.rpartition("-")
                if (judged := _judged(record)) is None:
                    older.setdefault((run, record.get("modelId")), []).append(int(pid))
                elif judged:
                    known.add(judged)
    return known, older


def waiting_in(db, run):
    """The photos of this inspection that wait although the model passed them, by the index."""
    return [int(identifier.rpartition("-")[2]) for identifier, in db.execute(
        f"select w.id from mes.trend_waiting w where w.id>? and w.id<? and {MODEL} order by w.id", (run + "-", run + "."))]


_in_inspections = OrderedDict()   # inspection file -> (its state, what its photos were judged by)


def _judged_there(stops, run, model):
    """``_judged`` of the photos of an inspection as the page of the photo reads it (``Stops._kept``): of one for all with the same
    settings and files. Read again only when something was written there."""
    path = store.v2_dir(stops.project) / "inspections" / run / "run.sqlite"
    at, state = at_rest.now(), (at_rest.store_mark(path), model)
    kept = _in_inspections.get(str(path))
    if kept and kept[0] == state:
        return kept[1]
    found = set()
    try:
        with stops.originals():
            db, *_ = stops._original(run, 0)
            if db is None:
                return found
            part = "(select count(*) from watch_models m where m.last_photo<photos.id)" if db.execute(
                "select 1 from sqlite_master where name='watch_models'").fetchone() else "null"   # a bare number would name a column
            for pid, in db.execute(f"""select min(id) from photos where json_valid(result) group by {part},
                    json_extract(result,'$.modelFingerprint'), json_type(result,'$.receivedAt') is null,
                    json_type(result,'$.fieldAssignment.receivedAt') is null""").fetchall():
                if judged := _judged_one(stops, run, model, pid):
                    found.add(judged)
    except (OSError, sqlite3.Error, ValueError, KeyError, TypeError, AttributeError):
        return found   # the inspection is named as one that cannot be read, and so is each photo of it
    if at_rest.settled(state[0], at):
        _in_inspections[str(path)] = state, found
        while len(_in_inspections) > INSPECTIONS:
            _in_inspections.pop(next(iter(_in_inspections)), None)
    return found


def _judged_one(stops, run, model, pid):
    basis = stops._kept(run, pid)[0]
    return basis and (model, basis["modelFingerprint"], basis["designationRevision"])


def files_unconfirmed(held, state, asked, mark, present, ledger):
    """Does a photo that waits have model files that cannot be confirmed? Asked while nobody holds the ledger: after a start
    the first question reads every file of the model. ``asked``: ``judged_files`` of the ledger as it was in ``mark``.
    A decision that was stored meanwhile can have ended the wait, so the ledger is read again then. The files are known by
    then. After the third time the last answer stands: a line stores decisions all day. ``ledger``: opens it for one reading."""
    stops, told = pass_stops.Stops(held.project, state, None), {}
    file = store.v2_dir(held.project) / decision_records.FILE

    def unconfirmed(judged):
        if judged not in told:
            model, files, designation = judged
            given = pass_stops.Pass(pass_stops.PHOTO, pass_stops.OWN, model,
                                    dict(modelFingerprint=files, designationRevision=designation))
            told[judged] = stops._asked(pass_stops._model_files, stops, given) == model_binding.UNCONFIRMED
        return told[judged]

    def among(run, model, late):
        """Is it a photo that waits? The others of the inspection can have been decided."""
        if not any(map(unconfirmed, _judged_there(stops, run, model))):
            return False
        with ledger() as db:
            photos = [*late, *(waiting_in(db, run) if db else ())]
        with stops.originals():
            return any(present(f"{run}-{pid}") and stops._asked(
                lambda: (judged := _judged_one(stops, run, model, pid)) and unconfirmed(judged)) is True for pid in photos)

    for _ in range(3):
        known, older = asked
        found = any(map(unconfirmed, known)) or any(among(run, model, late) for (run, model), late in older.items())
        now = at_rest.store_mark(file)
        if now == mark:
            break
        try:
            mark = now
            with ledger() as db:
                asked = judged_files(held, db, present) if db else (set(), {})
        except sqlite3.Error as exc:
            if not record_wait.busy(exc):
                raise
            break
    return found


def _countable(held, db):
    """Until the facts of the trends name every record, a list of the passes that wait reads them all: not those of a large ledger."""
    from . import pass_releases

    if held.together and not held.ready and not held.facts and pass_releases._many(db):
        from . import operation_trends
        raise operation_trends.preparing(store.v2_dir(held.project), PREPARING)


def apart_rows(held, db):
    """``(record, reason)`` of the passes that are named one by one and not held together with all the others."""
    query, args = held.model("w.id in (select value from json_each(?))", (json.dumps(list(held.rejected)),), few=True)
    among = {identifier for identifier, _ in db.execute(query, args)}
    return [(identifier, held.rejected[identifier].reason) for identifier in sorted(held.rejected) if identifier not in among]


def waiting_rows(held, db, limit=None):
    """Every pass of the model that waits because of this, for the work list: ``[(record, reason)]``, the first ``limit`` of them. In
    the order of the records; while this release holds them all, the oldest come first: their parts may have left long ago.

    The caller reads them in the transaction in which it read ``held`` and everything else that its answer shows. Read in parts, one
    that a person decides or takes back meanwhile would be in no part, and one that the index names again in two of them."""
    _countable(held, db)
    tail, rows = apart_rows(held, db), []
    if held.together:
        # A record without a time has no place among the oldest.
        parts = [("w.at is not null", "w.at,w.id"), ("w.at is null", "w.id")]
        for where, order in parts:
            if limit is None or len(rows) < limit:
                query, args = held.model(where, index=held.oldest if held.rest else "")
                rows += ((identifier, held.first(identifier, reason)) for identifier, reason in db.execute(
                    f"{query} order by {order} limit ?", (*args, -1 if limit is None else limit - len(rows))).fetchall())
    if tail:
        rows.extend(tail)
        times = _times(db, [identifier for identifier, _ in rows])
        rows.sort(key=lambda pair: _oldest(times, pair[0]))
    return rows if limit is None else rows[:limit]


def _times(db, identifiers):
    return dict(db.execute("select id,at from mes.decisions where id in (select value from json_each(?))",
                           (json.dumps(identifiers),)))


def _oldest(times, identifier):
    return times.get(identifier) is None, times.get(identifier), identifier


def in_order(held, order):
    """``held.model`` for the rows of ``waiting_order``: which of the passes are held together."""
    rows = order.parts[waiting_order.PASSES]
    if not held.together:
        return np.zeros(len(rows), bool)
    if held.rest:
        return np.ones(len(rows), bool)
    chosen = order.of_bases(waiting_order.PASSES, held.closed)
    return chosen | ~waiting_order.among(rows.code, order.codes([held.exempt])) if held.unlinked else chosen


def waiting_models(project, held, *, grouped=False, only=None, without=(), ledger=None, counted=None):
    """The same for a list that shows sums or some of them: ``(record, reason, number)``. ``grouped``: one of each inspection, with the
    number of its photos that can be opened (``photos_there``). ``only``: of these records. ``without``: not these. ``counted``:
    ``{inspection: (its first record, number)}`` of the ones that are held together, where they were counted already. The ledger is let
    go of before a row is given."""
    if not held.rejected and not held.together or only is not None and not only:
        return
    asked = held.rejected.keys() if only is None else only
    with opened(project, ledger) as db:
        query, args = held.model("w.id in (select value from json_each(?))", (json.dumps(list(asked)),), few=True)
        among = dict(db.execute(query, args).fetchall())   # of these, the ones that are held together with all the others
        if only is None:
            _countable(held, db)
    if only is not None:
        for identifier in only:
            if identifier in among or identifier in held.rejected:
                yield identifier, held.first(identifier, among.get(identifier) or held.rejected[identifier].reason), 1
        return
    passes, named_so = held.passes()
    alone = sorted(identifier for identifier in held.rejected if identifier not in among and identifier not in without)
    if grouped:
        runs, rejected = {}, defaultdict(list)
        for identifier in among:
            rejected[identifier.rpartition("-")[0]].append(identifier)
        with opened(project, ledger) as db:
            if counted is not None:
                # A picture somebody rejected elsewhere stands for the others here as well.
                times = _times(db, among)
                firsts = {run: min(names, key=lambda name: _oldest(times, name)) for run, names in (
                    (run, [name for name in names if name not in without and _is_there(project, name)]) for run, names in rejected.items())
                    if names}
                firsts = {run: (firsts.get(run, first), number) for run, (first, number) in counted.items()}
                query, given = held.model("w.id in (select value from json_each(?))", (json.dumps([first for first, _ in firsts.values()]),), few=True)
                said = dict(db.execute(query, given).fetchall())
                runs = {run: [first, held.first(first, said[first]), number] for run, (first, number) in firsts.items()}
            # From one inspection to the next: sorting all the rows by their inspection would take most of the time.
            after = ""
            while counted is None and held.together and (found := db.execute(
                    f"select w.id from {passes} where {named_so} and w.id>? order by w.id limit 1", (after,)).fetchone()):
                run = found[0].rpartition("-")[0]
                first, after = record_recovery.keys(run)
                where, args = "w.id>=? and w.id<? and w.id not in (select value from json_each(?))", (first, after, json.dumps(list(without)))
                query, given = held.model(where, args, few=True)
                photo = f"cast(substr({{}},{len(first) + 1}) as integer)"
                number, top = db.execute(f"select count(*),max({photo.format('id')}) from ({query})", given).fetchone()
                if number and (folder := photos_there(project, run, top)) and (folder.gone or top > folder.last):
                    query, given = held.model(f"{where} and {photo.format('w.id')}<=? and {photo.format('w.id')} not in (select value from json_each(?))",
                                              (*args, folder.last, json.dumps(sorted(folder.gone))), few=True)
                    number, = db.execute(f"select count(*) from ({query})", given).fetchone()
                if number:
                    order = "w.at is null,w.at,w.id"
                    # A picture somebody rejected elsewhere stands for the others: what was said of it is never covered.
                    shown, reason = db.execute(f"{query} order by w.id in (select value from json_each(?)) desc,{order} limit 1",
                                               (*given, json.dumps(rejected[run]))).fetchone()
                    runs[run] = [shown, held.first(shown, reason), number]
        with opened(project, ledger) as db:
            times = _times(db, [*alone, *(row[0] for row in runs.values())])

        def place(identifier):
            # A specific reject still represents the group before an ordinary held pass.
            reason = held.rejected.get(identifier)
            return not reason or reason.reason in (held.rest, *held.closed.values()), _oldest(times, identifier)

        tops = Counter()
        for identifier in alone:
            run, _, pid = identifier.rpartition("-")
            tops[run] = max(tops[run], int(pid))
        folders = {run: photos_there(project, run, top) for run, top in tops.items()}
        for identifier in alone:
            run, _, pid = identifier.rpartition("-")
            folder = folders[run]
            if folder and int(pid) <= folder.last and int(pid) not in folder.gone:
                row = runs.setdefault(run, [identifier, held.rejected[identifier].reason, 0])
                row[2] += 1
                if place(identifier) < place(row[0]):
                    row[:2] = identifier, held.rejected[identifier].reason
        found = sorted(runs.values(), key=lambda row: _oldest(times, row[0]))
        yield from map(tuple, found)
        return
    with opened(project, ledger) as db:
        rows = waiting_rows(held, db)
    yield from ((identifier, reason, 1) for identifier, reason in rows if identifier not in without)


class _Folder(NamedTuple):
    state: tuple
    asked: int         # the numbers up to this one were looked for
    last: int          # the highest number of a photo that is there
    gone: frozenset    # the lower numbers that are not


_folders = {}   # folder of an inspection -> ``_Folder``
KEPT, SETTLED = 4096, 2 * 10**9   # so many of them; so long (ns) after its last change the state of a folder names one content


def photo_there(path):
    """A numeric entry stands for one photo only when it is a regular file."""
    try:
        return path.is_file() if isinstance(path, os.DirEntry) else store.file_there(path)
    except OSError:
        return False


def _is_there(project, identifier):
    run, _, pid = identifier.rpartition("-")
    folder = photos_there(project, run, int(pid))
    return folder is None or int(pid) <= folder.last and int(pid) not in folder.gone


def photos_there(project, run, top):
    """Which photos of an inspection up to number ``top`` can be opened: those whose file is there. The folder is listed once for all of them, and
    again when it changed. None: it cannot be read, which whoever asks says of the inspection itself."""
    root = inspection.home(project) / run
    try:
        found = root.stat()
        state = found.st_dev, found.st_ino, found.st_mtime_ns
        if (kept := _folders.get(str(root))) and kept.state == state and kept.asked >= top:
            return kept
        with os.scandir(root) as entries:
            there = {int(e.name) for e in entries if e.name.isascii() and e.name.isdecimal()
                     and not e.name.startswith("0") and int(e.name) <= top and photo_there(e)}
    except FileNotFoundError:
        return _Folder((), top, 0, frozenset())
    except OSError:
        return None
    last = max(there, default=0)
    folder = _Folder(state, top, last, frozenset(range(1, last + 1)) - there if len(there) < last else frozenset())
    if time.time_ns() - found.st_mtime_ns > SETTLED:
        while len(_folders) >= KEPT:
            _folders.pop(next(iter(_folders)), None)
        _folders[str(root)] = folder
    return folder


def _spoken(db, identifier, state):
    """``{person: what they say}`` of a record: whose good stands on it, and whose defect opinion counts. None: the record is
    a person's pass no more, or cannot be read."""
    row = db.execute("select body from mes.decisions where id=?", (identifier,)).fetchone()
    record = record_recovery.readable(row[0]) if row else None
    if record is None:
        return None
    if record.get("humanVerdict") == "OK" and stored_values.verdict(record.get("verdict")) != verdicts.LABEL["OK"]:
        return None
    try:
        return {person: opinion for person, opinion, _ in carried._people(opinions.reading(dict(record, decisionId=identifier), state))}
    except decision_records.ODD:
        return {}


def opened(project, ledger=None):
    """``ledger``, or a connection of its own that waits for nobody who writes."""
    return nullcontext(ledger) if ledger else decision_records.preview_connection(store.v2_dir(project))


def _held(project, state, db, sums):
    held = Held(project, state, db)
    if sums:
        held.keep_numbers(db)
    return held


def read(project, state, *, ledger=None, sums=False):
    """``ledger``: a connection that has the decision ledger attached. ``sums``: many inspections are counted (``Held.counted``)."""
    if ledger is None and not (store.v2_dir(project) / decision_records.FILE).is_file():
        return Held(project)
    with opened(project, ledger) as db:
        # The caller may already be reading its totals or writing a decision.
        if db.in_transaction:
            return _held(project, state, db, sums)
        db.execute("begin")
        try:
            return _held(project, state, db, sums)
        finally:
            db.rollback()


class Moment:
    """For an answer that counts several inspections. Each is a file of its own beside the ledger, so nothing can read them all
    at one moment: what holds the passes is read before, and compared after the last one was counted (``lasted``)."""

    def __init__(self, project, state):
        self.project, self.state = project, state

    @cached_property
    def held(self):
        return self.read()

    def read(self, ledger=None):
        """The first question, through the connection that reads the records. Without one, for a page that sums over inspections."""
        from .operation_trends import begin_complete

        self.mark = self._written()
        if ledger is None and not (store.v2_dir(self.project) / decision_records.FILE).is_file():
            self.held = Held(self.project)
            return self.held
        with opened(self.project, ledger) as db:
            begin_complete(db, self.project)
            try:
                self.held = read(self.project, self.state, ledger=db, sums=ledger is None)
            finally:
                db.rollback()
        return self.held

    def _written(self):
        """Has nobody stored a decision, the files say so without being opened."""
        return at_rest.store_mark(store.v2_dir(self.project) / decision_records.FILE)

    def lasted(self):
        """Does the same still hold every pass? When not, the inspections are counted again."""
        return "held" not in self.__dict__ or self.mark == self._written() or read(self.project, self.state).same(self.held)


def at_one_moment(project, state, count, tries=3):
    """``count(moment)``, once more when a decision that holds or frees a pass was stored meanwhile."""
    for _ in range(tries):
        moment = Moment(project, state)
        found = count(moment)
        if moment.lasted():
            return found
    raise ApiV2Error(503, "settings_changing", "판정이 바뀌는 중입니다. 잠시 후 다시 시도하십시오.")
