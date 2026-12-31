"""The daily report's inputs. One fact per record, ordered by the ledger's (at,id).
Raise REVISION when the reading of a record alone changes.

summarize input                         source
unreadableRecords                       UNREAD or freshly read, regardless of the model
since, otherModels                      designation history and operation trends now
day, volume, model, trial, skipped       at, model and row eligibility, today's zone and active model
verdictMix, sortingCount, sortedByPerson verdict, flags, frozen run mode checked now for old inspections
reviewRate, reviewJudged                 known/review/automatic/candidate flags, today's holds per basis and photo
reviewed, overrideRate                   reviewed and different flags, current opinions for inspection decisions
passReviewed, passToFail, failToPass     same, including the original reject sample and capture checks
scores                                   individual scores, exact median at read
inputs                                   three individual measurements, fmean and training means at read
alerts, evidence, status                 today's limits, ordered ids, hashes and image links

No check of an inspection file under the ledger write lock. A dirty row, a person's
inspection decision or a legacy category record uses the ordinary display rules now.
"""
from collections import Counter
from datetime import timedelta
import json
from statistics import fmean, median

from backend import release_gate
from .verdict import NO_CUTOFF_FAMILY
from . import record_wait, decision_records, field_evidence, held_now, record_recovery, review_claims, stored_values, verdicts, waiting_records
from .operation_time import midnight_utc

REVISION = 4
SORTING, SORTED, REVIEWED, DIFFERENT, PASS, MISS, SAVED, REVIEW, UNKNOWN, AUTOMATIC, ALONE, CANDIDATE, PERSON, LINE = (
    1 << i for i in range(14))
LIVE, UNREAD = -1, -2


def schema(db):
    db.execute("create table if not exists mes.drift_fill(revision integer primary key, last integer, done integer)")
    if db.execute("""select count(*) from mes.sqlite_master where name in
                     ('drift_facts','drift_insert','drift_update','drift_delete')""").fetchone()[0] != 4:
        db.execute("delete from mes.drift_fill")
    db.execute("""create table if not exists mes.drift_facts(
        id text primary key, at text, model text, flags integer, verdict text, score, brightness, sharpness, pixels,
        witness text, digest text, url text, utc text, basis text, run text)""")
    db.execute("create index if not exists mes.drift_dates on drift_facts(at,id)")
    db.execute("create index if not exists mes.drift_changed on drift_facts(id) where flags is null")
    # A previous release can clear trend_lookup.dirty while knowing nothing of this reading.
    for event in ("insert", "update"):
        moved = "delete from drift_facts where id=old.id;" if event == "update" else ""
        db.execute(f"""create trigger if not exists mes.drift_{event} after {event} on decisions begin
            {moved}
            insert into drift_facts(id,at) select new.id,new.at where new.id is not null
            on conflict(id) do update set at=excluded.at,model=null,flags=null;
            end""")
    db.execute("""create trigger if not exists mes.drift_delete after delete on decisions
                  begin delete from drift_facts where id=old.id; end""")
    if not db.execute("select 1 from mes.drift_fill where revision=?", (REVISION,)).fetchone():
        db.execute("delete from mes.drift_fill")
        db.execute("insert into mes.drift_fill values(?,null,not exists(select 1 from mes.decisions))", (REVISION,))


def flags(row):
    model, human = row.get("modelVerdict"), row.get("humanVerdict")
    if row.get("rejectSample") and model == "REVIEW":
        model = "NG"
        row = dict(row, modelVerdict=model)
    known = model in ("OK", "NG", "REVIEW")
    bits = REVIEW if model == "REVIEW" else 0
    if row.get("sorting"):
        bits |= SORTING
        if row["verdict"].startswith("분류 · "):
            if human:
                bits |= SORTED
            known = known or ("modelVerdict" in row and model is None and row.get("prediction"))
    elif known and human in ("OK", "NG") and not verdicts.passed_unproven(row):
        bits |= REVIEWED
        if human != model:
            bits |= DIFFERENT
        if model == "OK":
            bits |= PASS
            if human == "NG":
                bits |= MISS
        elif model == "NG" and human == "OK":
            bits |= SAVED
    if not known:
        bits |= UNKNOWN
    if field_evidence.passed_automatically(row):
        bits |= AUTOMATIC
    if row["verdict"] == "합격" and not human:
        bits |= ALONE
    rule = row.get("policy")
    never = rule.get("noCutoffReason") if isinstance(rule, dict) else None
    if model == "REVIEW" and (isinstance(never, str) and never in NO_CUTOFF_FAMILY
                              or field_evidence.model_passed(row) is True
                              and field_evidence.assigned(row).get("stream") != "audit"):
        bits |= CANDIDATE
    return bits


def fact(row):
    from . import drift

    score = row.get("score")
    proof = drift.evidence(row)
    return (flags(row), row["verdict"], score if isinstance(score, (float, int)) else None,
            *(drift._measured(row, key) for key in drift.FEATURES),
            proof["decisionId"], proof["photoHash"], proof["imageUrl"])


# Ask SQLite the very same question as day_rows, including malformed trial and unnamed models.
SOURCE = f"""id,at,case when {record_recovery.UNREADABLE} then null
             when coalesce(json_extract(body,'$.trial'),0)=0 and json_extract(body,'$.verdict') is not '건너뜀'
             then body else 0 end,case when not {record_recovery.UNREADABLE} then
             case when not {stored_values.NO_MODEL} then json_extract(body,'$.modelId') end end"""
WRITE = "insert or replace into mes.drift_facts values(" + ",".join("?" * 15) + ")"


def _derive(identifier, at, body, model):
    from . import drift

    skip = (identifier, at, None, 0) + (None,) * 11
    live = (identifier, at, None, LIVE) + (None,) * 11
    if body is None:
        return (identifier, at, None, UNREAD) + (None,) * 11
    if body == 0:
        return skip
    try:
        row = stored_values.record(json.loads(body))
        inspection = row.get("source") in ("run", "watch")
        person = inspection and bool(row.get("humanVerdict"))
        # An unproven capture can be shown differently when the line closes.
        if row.get("verdict") in stored_values.PASS and verdicts.capture_unproven(row):
            return live
        # The release can hold an otherwise sound line pass. Store its own
        # reading only. The release is asked on each request below.
        line = (row.get("source") == "api" and row.get("verdict") in stored_values.PASS
                and stored_values.named(row) and not stored_values.marks(row)
                and decision_records._line_says_otherwise(row, {}) is None)
        if not line and not drift._shown(row, None, {}, {}, None):
            return live
        if not isinstance(row.get("time"), str) or not row["time"].strip():
            return skip
        # _shown supplies missing verdict fields for damaged records before
        # day_rows restores the frozen mode of an older inspection.
        run = None
        if inspection and not row.get("sorting") and "humanVerdict" in row and "modelVerdict" in row:
            run = row.get("runId") or row["decisionId"].rsplit("-", 1)[0]
        basis = (waiting_records.arrival(row.get("modelId"), isinstance(row.get("passBasis"), dict), row.get("intake"))
                 if held_now._models_own(row) else None)
        bits, *fields = fact(row)
        if line:
            bits |= LINE
        if person:
            bits |= PERSON
        values = (identifier, at, model, bits, *fields, row["time"][:10], basis, run)
        for value in values:
            if isinstance(value, str):
                value.encode()
            elif value is not None and not isinstance(value, float) and not (isinstance(value, int) and -2**63 <= value < 2**63):
                return live
        return values
    except (*decision_records.ODD, OverflowError, RecursionError):
        return live


def record(db, identifier):
    # Read the persisted form, even when the caller has an older copy or has restored sorting.
    source = db.execute(f"select {SOURCE} from mes.decisions where id=?", (identifier,)).fetchone()
    if source:
        db.execute(WRITE, _derive(*source))


def during_trend_fill(db, lower, upper):
    """An older writer inserted rows into an already indexed ledger. If the
    trend fill visits them anyway, do the dirty work in that same turn."""
    if db.execute("select 1 from mes.drift_facts where flags is null limit 1").fetchone():
        rows = db.execute(f"""select {SOURCE} from mes.decisions where rowid>? and rowid<=?
                              and exists(select 1 from mes.drift_facts f where f.id=decisions.id and f.flags is null)""",
                          (lower, upper)).fetchall()
        db.executemany(WRITE, (_derive(*row) for row in rows))


def fill(db):
    """One turn of DecisionIndexFill. Compute without holding up a writer.
    A later commit invalidates the chunk, including the cursor it started at."""
    from . import operation_trends as trends

    version = db.execute("pragma mes.data_version").fetchone()
    last, done = db.execute("select last,done from mes.drift_fill where revision=?", (REVISION,)).fetchone()
    dirty = "select id from mes.drift_facts where flags is null"
    if done and not db.execute(dirty + " limit 1").fetchone():
        return True
    # Leave room for the filesystem commit and for the next line request.
    size = min(1000, trends.FILL_CHUNK)
    if done:
        rows = db.execute(f"select {SOURCE} from mes.decisions where id in ({dirty} limit ?)", (size,)).fetchall()
    else:
        where = "" if last is None else "where rowid>?"
        rows = db.execute(f"select {SOURCE},rowid from mes.decisions {where} order by rowid limit ?",
                          (size,) if last is None else (last, size)).fetchall()
    values = [_derive(*row[:4]) if row[0] is not None else None for row in rows]
    db.execute("begin immediate")
    if db.execute("pragma mes.data_version").fetchone() != version:
        db.rollback()
        return False
    written = 0
    for step in trends._steps():
        batch = values[written:written+step]
        db.executemany(WRITE, (value for value in batch if value is not None))
        written += len(batch)
        if written == len(rows):
            break
    if not done:
        done = written == len(rows) < size
        db.execute("update mes.drift_fill set last=?,done=? where revision=?",
                   (rows[written-1][-1] if written else last, done, REVISION))
    db.commit()
    return done and not db.execute(dirty + " limit 1").fetchone()


def summarize(rows, baseline, limits):
    from .drift import FEATURES

    mix, counts = Counter(), Counter()
    scores, measurements = [], [[], [], []]
    for bits, verdict, score, brightness, sharpness, pixels, *_ in rows:
        mix[verdict] += 1
        counts[bits] += 1
        if score is not None:
            scores.append(score)
        measurements[0].append(brightness)
        measurements[1].append(sharpness)
        measurements[2].append(pixels)

    def number(mask):
        return sum(count for bits, count in counts.items() if bits & mask)

    volume, reviewed, passes, missed = len(rows), number(REVIEWED), number(PASS), number(MISS)
    judged = bool(number(AUTOMATIC | ALONE) or not number(CANDIDATE))
    rate = number(REVIEW) / volume if volume and not number(UNKNOWN) else None
    loss = missed / passes if passes else None
    alerts, inputs = [], {}

    def check(metric, value, threshold, mask=0):
        if value is not None and value > threshold:
            evidence = [dict(decisionId=r[6], photoHash=r[7], imageUrl=r[8]) for r in rows if not mask or r[0] & mask]
            alerts.append(dict(metric=metric, value=value, threshold=threshold, evidence=evidence))

    if judged:
        check("reviewRate", rate, limits.reviewRate, REVIEW)
    check("passToFailRate", loss, limits.passToFailRate, MISS)
    for key, values in zip(FEATURES, measurements):
        avg = fmean(values) if values and None not in values else None
        ref = (baseline or {}).get(key)
        relative = abs(avg-ref)/max(abs(ref), 1) if ref is not None and avg is not None else None
        inputs[key] = dict(mean=avg, trainingMean=ref, relativeChange=relative)
        check(key, relative, limits.inputRelativeChange)
    unknown = (rate is None or not judged or loss is None or len(scores) != volume or
               any(v["relativeChange"] is None for v in inputs.values()))
    return dict(status="alert" if alerts else "unknown" if unknown else "within_thresholds",
                volume=volume, verdictMix=dict(mix), reviewRate=rate, reviewJudged=judged, reviewed=reviewed,
                sortingCount=number(SORTING), sortedByPerson=number(SORTED),
                overrideRate=number(DIFFERENT)/reviewed if reviewed else None,
                passToFailRate=loss, passReviewed=passes, passToFail=missed, failToPass=number(SAVED),
                scores=dict(count=len(scores), min=min(scores), median=median(scores), max=max(scores)) if scores else None,
                inputs=inputs, alerts=alerts)


class Days:
    """Holds and settings shared by all days of a question or notification."""

    def __init__(self, db, directory, model, state, held, zone, baseline, limits):
        self.db, self.directory, self.model, self.state = db, directory, model, state
        self.held, self.zone, self.baseline, self.limits = held, zone, baseline, limits
        self.checks = held.settings(state)
        # What an inspection decision says on its own is enough only while no
        # person is asked and no answer or hold from elsewhere can speak about it.
        self.ask_people = (review_claims.checking(self.checks) or "reviewResults" in self.checks
                           or bool(self.checks.get(review_claims.HELD_PASSES)))
        self.modes, self.closed, self.unsigned = {}, {}, {}
        self.ready = (db.execute("select 1 from mes.sqlite_master where name='drift_fill'").fetchone()
                      and db.execute("select done from mes.drift_fill where revision=?", (REVISION,)).fetchone() == (1,)
                      and db.execute("select 1 from mes.decisions limit 1").fetchone()
                      and not db.execute("select 1 from mes.decisions where id is null").fetchone()
                      and record_wait.ledger_intact(db))

    def _held(self, basis, identifier):
        if self.held.unlinked and identifier != self.held.exempt or identifier in self.held.rejected:
            return True
        if basis not in self.closed:
            model, intake = json.loads(basis)
            self.closed[basis] = self.held.photo(identifier, model, intake is not None, intake)
        return self.closed[basis] or self._came_unsigned(identifier, json.loads(basis)[1])

    def _came_unsigned(self, identifier, intake):
        """All photos of an inspection came in one way (``pass_stops._signal``): one of its records is read."""
        run = identifier.rpartition("-")[0]
        if run not in self.unsigned:
            body = self.db.execute("select body from mes.decisions where id=?", (identifier,)).fetchone()
            judged = (record_recovery.readable(body[0]) or {}).get("passBasis") if body else None
            self.unsigned[run] = self.held.watch.signal(identifier, judged, intake)
        return self.unsigned[run]

    def _sorting(self, run):
        if run not in self.modes:
            decision_records.restore_sorting(dict(source="run", runId=run, humanVerdict=None, modelVerdict=None),
                                             self.directory, self.modes)
        return self.modes[run]

    def read(self, day, utc=None, unread=None):
        from . import drift

        if not self.ready:
            rows = drift._dated(drift.day_rows(self.db, day, self.model, self.directory, self.modes,
                                                self.zone, self.state, self.held, unread))
            if utc and not any(r["time"].startswith(utc) for r in rows):
                return None
            return drift.summarize(rows, self.baseline, self.limits)
        lower, upper = (decision_records._ledger_bound(midnight_utc(d, self.zone))
                        for d in (day, day + timedelta(days=1)))
        facts, found = [], not utc
        line_open = release_gate.line()
        # Finish the query before checking holds. While the lookup is being
        # rebuilt the watch may need to open the ledger for a new basis.
        rows = self.db.execute("""select flags,verdict,score,brightness,sharpness,pixels,witness,digest,url,
                                      case when ? then utc end,basis,run,
                                      case when flags is null or flags<0 or run is not null or flags & ? then id end
                                      from mes.drift_facts where at>=? and at<? and (model=? or model is null)
                                      order by at,id""", (bool(utc), PERSON, lower, upper, self.model)).fetchall()
        for row in rows:
            bits, verdict = row[:2]
            stamp, basis, run, identifier = row[9:]
            if bits == UNREAD:
                decision_records.unreadable_record(identifier)
                if unread is not None:
                    unread.append(identifier)
                continue
            if (bits is None or bits == LIVE or self.ask_people and bits & PERSON
                    or run and self._sorting(run)):
                current = drift._dated(drift.day_rows(self.db, day, self.model, self.directory, self.modes,
                                                       self.zone, self.checks, self.held, unread, identifier=identifier))
                if not current:
                    continue
                stamp = current[0]["time"][:10]
                facts.append(fact(current[0]))
            elif verdict is None:
                continue
            elif bits & LINE and not line_open:
                # show_verdict makes it a re-check and removes the person's good.
                held_bits = bits & ~(REVIEWED | DIFFERENT | PASS | MISS | SAVED | ALONE)
                facts.append((held_bits, "재검" if verdict == "합격" else "REVIEW", *row[2:9]))
            elif basis and self._held(basis, row[6]):
                facts.append((bits & ~ALONE, "재검", *row[2:9]))
            else:
                facts.append(row[:9])
            found = found or stamp == utc
        return summarize(facts, self.baseline, self.limits) if found else None
