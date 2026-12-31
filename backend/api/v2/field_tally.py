"""The count of one rule's evidence, kept by its parts, so that one decision changes it by what it changes (R117).

``field_evidence.summarize`` says what the count is: a pure function of all the records of a rule. It stays the one
definition. A start verifies the individual inputs and each step of the count. What is kept here gives the same numbers after one record changed without
reading the others again:

- ``field_tally_rows``: what the count reads of one record.
- ``field_tally_names``: what makes photos one unit (their bundle and the bundles it is linked with, the same bytes, the
  same lot), and the unit that has it. All records link their unit, including those that do not count. A row has the names
  that its record says itself; a unit has also those that its bundles were put under (``field_links``), so that the joining
  of two groups joins their units and changes no row of the records before it (``linked``).
- ``field_tally_units``: what one unit counts for, and its place in the order of arrival. A catch counts only as far as
  every unit before it was reviewed, so the first unit that waits is looked up and the ones before it are counted.
- ``field_tallies``: the sums of a rule.

A miss is one of its own whatever photos share its unit: a unit adds how many its records are. What the model gave each
(``missScores``) and those of the time after a return are read from the records that are one (``field_tally_misses``).

A unit belongs to a returning model only if even its earliest receipt is recent enough. The indexed column
``old`` now keeps this instant instead of a boolean for one particular date. ``receipts`` in the sums distinguishes
the two formats. Older sums are never used as if their parts had been converted."""
import hashlib
import json
import sqlite3
from contextlib import closing
from datetime import datetime

from . import field_links

STREAMS = {"unsampled": 0, "audit": 1}   # any other one is reviewed like a sample, without its clock
ADDED = ("missed", "unsampledConfirmations", "unsampledGood", "unsampledDefects", "auditBundles", "auditMissed", "auditPending",
         "auditCaught", "auditGood", "confirmedGood", "secondChecksPending", "approximateUnits", "observedPassMiss",
         "unmeasuredPassMiss", "missUnknown")
FACTS = ("counted", "stream", "good", "defect", "missed", "pending", "second", "excluded", "approximate", "unseen", "passMiss",
         "unmeasured", "deadline", "assigned", "changed", "barred", "missUnknown", "score", "received")
TABLES = ("field_tally_rows", "field_tally_units", "field_tally_names", "field_tally_cohorts", "field_tallies")


def schema(db):
    kept = {name for _, name, *_ in db.execute("pragma mes.table_info(field_tally_rows)")}
    # A partial restore can leave the sums but lose the members or the names.
    tables = {row[0] for row in db.execute("select name from mes.sqlite_master where type='table'")}
    incomplete = bool(set(TABLES) & tables) and not set(TABLES) <= tables
    if not incomplete and kept >= set(FACTS[:-1]) and "received" not in kept:
        db.execute("alter table mes.field_tally_rows add column received")
    elif incomplete or kept and not kept >= set(FACTS):   # of a version that read less of a record: every rule is counted anew (``change``)
        for table in TABLES:
            db.execute(f"drop table if exists mes.{table}")
    db.execute("""create table if not exists mes.field_tallies(rule integer primary key, key text not null unique, since real,
        sums text not null)""")
    db.execute(f"""create table if not exists mes.field_tally_rows(rule integer not null, id text not null, place text not null,
        unit integer not null, names blob not null, {', '.join(FACTS)}, primary key(rule, id)) without rowid""")
    db.execute("create index if not exists mes.field_tally_members on field_tally_rows(unit, place)")
    db.execute("""create index if not exists mes.field_tally_misses on field_tally_rows(rule, place, received, score)
        where missed=1 and counted=1""")
    db.execute("""create table if not exists mes.field_tally_units(unit integer primary key, rule integer not null,
        place text not null, pending integer, caught integer, eligible integer, whole integer, missed integer,
        deadline real, assigned real, changed text, old integer not null, sums text not null)""")
    for name, columns, where in (
            ("waits", "rule, place, old, unit", "pending=1"), ("caught", "rule, place, old", "caught=1"),
            ("eligible", "rule, place", "eligible=1"), ("whole", "rule, place, old", "whole=1"),
            ("due", "rule, deadline, assigned", "deadline is not null"),
            ("changed", "rule, changed", "changed is not null")):
        db.execute(f"create index if not exists mes.field_tally_{name} on field_tally_units({columns}) where {where}")
    db.execute("""create table if not exists mes.field_tally_names(rule integer not null, space integer not null,
        name blob not null, unit integer not null, primary key(rule, space, name)) without rowid""")
    db.execute("create index if not exists mes.field_tally_named on field_tally_names(space, unit)")
    db.execute("create table if not exists mes.field_tally_delta(rule integer, unit integer, sums text, sign integer)")
    db.execute("create table if not exists mes.field_tally_cohorts(unit integer primary key, rule integer not null, old integer not null)")


def _names(row):
    a = row["fieldAssignment"]
    said = [*(("b", bundle) for bundle in field_links.named(a)), ("h", row["photoHash"]), ("g", a["group"])]
    return tuple(dict.fromkeys(hashlib.blake2b(f"{tag}{value}".encode("utf-8", "surrogatepass"), digest_size=12).digest()
                               for tag, value in said if value))


def _facts(row, word):
    """What is kept of a record that the count sees. ``word``: ``field_evidence.word``."""
    return dict(counted=int(word["counts"]), stream=STREAMS.get(word["stream"], 2), good=int(word["good"]),
                defect=int(word["truth"] == "NG"), missed=int(word["miss"]), pending=int(word["waits"]),
                second=int(word["second"]), excluded=int(word["excluded"]), approximate=int(word["approximate"]),
                unseen=int(word["unseen"]), passMiss=int(word["passMiss"]), unmeasured=int(word["unmeasured"]),
                deadline=word["deadline"], assigned=word["assigned"], changed=word["changed"], barred=int(word["barred"]),
                missUnknown=int(word["missUnknown"]), score=word["score"], received=_received(row))


def _place(row):
    return f"{row['at'] or ''}\x01{row['decisionId']}"   # sorts as (at, id)


def drop(db, key):
    if found := db.execute("select rule from mes.field_tallies where key=?", (key,)).fetchone():
        _delta(db, found[0], 0, "{}", 0)   # the rule number can be reused by the replacement
        for table in TABLES:
            db.execute(f"delete from mes.{table} where rule=?", found)


def confirmation_time(changed):
    """The progress window has an exact boundary, including offsets and fractions of a second."""
    try:
        return datetime.fromisoformat(changed).timestamp()
    except (TypeError, ValueError, OverflowError, OSError):
        return None


def confirmed_parts(db, key, since, received=0):
    """Recent first confirmations of distinct parts, or None if the records must be read.

    The unit decides whether the part is caught. Only the date comes from the views:
    the first confirmed defect, not the last change to any photo of the unit.
    """
    from . import field_evidence

    if db.execute("""select count(*) from mes.sqlite_master
                     where name in ('field_tallies','field_tally_rows','field_tally_units')""").fetchone()[0] != 3:
        return None
    rule = db.execute("select rule,sums from mes.field_tallies where key=?", (key,)).fetchone()
    if not rule or not json.loads(rule[1]).get("receipts"):
        return None
    rule_id = rule[0]
    threshold = received or float("-inf")
    # SQLite returns the id of the minimum place. Only an audit keeps its assignment time
    # in the tally, so get the first photo's actual timestamp from that one record.
    identifier, _ = db.execute("""select id,min(place) from mes.field_tally_rows
                                       where rule=?""", (rule_id,)).fetchone()
    if identifier is None:
        return None
    row = db.execute("select body from mes.decisions where id=?", (identifier,)).fetchone()
    if not row or (first := field_evidence.assigned(json.loads(row[0])).get("assignedAt")) is None:
        return None
    db.create_function("confirmation_time", 1, confirmation_time, deterministic=True)
    # The same units as _totals: never a unit with an excluded view, or a catch beyond
    # the first pending unit. Every receipt qualifies before the first return.
    count, = db.execute("""select count(*) from (
        select u.unit from mes.field_tally_units u join mes.field_tally_rows r on r.unit=u.unit
        where u.rule=? and u.caught=1 and u.old>=?
          and u.place < coalesce((select min(place) from mes.field_tally_units
                                  where rule=? and pending=1 and old>=?),x'ff')
          and r.counted=1 and r.defect=1
        group by u.unit having min(confirmation_time(r.changed))>=?
    )""", (rule_id, threshold, rule_id, threshold, since)).fetchone()
    return count, first


PROGRESS_EVERY = 1024


def build(db, key, since, rows, *, stream=False, progress=None):
    """Keep the parts of ``rows``, all the records of the rule in their order."""
    drop(db, key)
    rule = db.execute("insert into mes.field_tallies(key,since,sums) values(?,?,'{}')", (key, since)).lastrowid
    if stream:
        # On an upgrade, link the records on disk. No list of all assignments or all units.
        known = {}
        for row, word in rows:
            if word["seen"]:
                names = _names(row)
                unit, gone = _unit_of(db, rule, 1, field_links.names_above(db, names, known))
                known.clear() if len(known) > 50_000 else None
                for other in gone:
                    db.execute("update mes.field_tally_rows set unit=? where unit=?", (unit, other))
                _put(db, rule, row, word, unit, names)
    else:
        _load(db, rule, rows)
    sums = dict.fromkeys(ADDED, 0) | {"receipts": True}
    if progress:
        total = db.execute("select count(distinct unit) from mes.field_tally_rows where rule=? and counted=1",
                           (rule,)).fetchone()[0]
    for done, unit in enumerate(_measured(db, "rule=?", (rule,)), 1):
        _add(sums, _store(db, rule, unit), 1)
        if progress and (done == total or done % PROGRESS_EVERY == 0):
            progress(done, total)
    db.execute("update mes.field_tallies set sums=?,since=? where rule=?", (json.dumps(sums), since, rule))
    return _totals(db, rule, sums, since)


def instant(value):
    """Use the same SQLite-representable time for the definition and its stored parts."""
    if type(value) is int and not -(2**63) <= value < 2**63:
        return float(max(-1e300, min(1e300, value)))
    return value


def _received(row):
    a = row["fieldAssignment"]
    return instant(a.get("receivedAt", a.get("assignedAt", 0)))


def _next(db, space):
    """A number no unit has. (Every unit has names, also one of which no record counts.)"""
    return db.execute("select coalesce(max(unit),0)+1 from mes.field_tally_names where space=?", (space,)).fetchone()[0]


def _joined(named):
    """``(names, unit, value)`` of each ``(names, value)``: what shares a name, directly or through others, is one unit."""
    parents = {}

    def root(name):
        while parents[name] != name:
            parents[name] = parents[parents[name]]
            name = parents[name]
        return name

    for names, _ in named:
        for name in names:
            parents.setdefault(name, name)
            parents[root(name)] = root(names[0])
    units = {}
    return [(names, units.setdefault(root(names[0]), len(units)), value) for names, value in named]


def _load(db, rule, rows):
    """Units of their own for these records. No other record of the rule has a name of theirs. Returns the units."""
    first, named, kept, known = _next(db, 1), {}, [], {}
    for every, unit, (names, row, facts) in _joined([(field_links.names_above(db, names := _names(row), known),
                                                      (names, row, _facts(row, word))) for row, word in rows if word["seen"]]):
        named.update(dict.fromkeys(every, first + unit))
        kept.append((rule, row["decisionId"], _place(row), first + unit, b"".join(names), *(facts[name] for name in FACTS)))
    db.executemany(f"insert into mes.field_tally_rows values({','.join('?' * (5 + len(FACTS)))})", kept)
    db.executemany("insert into mes.field_tally_names values(?,1,?,?)", ((rule, name, unit) for name, unit in named.items()))
    return {row[3] for row in kept}


def _measured(db, where, args):
    """What the records of each unit say together. A unit of which no record counts is none."""
    return db.execute(f"""select unit, min(place) as place, max(excluded), max(approximate), max(passMiss), max(unmeasured),
            sum(second), max(changed),
            max(stream=0), max(stream=0 and good), max(stream=0 and defect), max(stream=0 and missed),
            max(stream=1), max(stream=1 and good), max(stream=1 and defect), sum(stream=1 and missed), max(stream=1 and pending),
            max(stream>0 and good), max(pending), max(stream>0 and defect), sum(missed), max(good), max(defect),
            max(unseen), min(deadline), max(assigned), max(barred), sum(missUnknown)
        from mes.field_tally_rows where {where} and counted=1 group by unit""", args)


def _store(db, rule, measured):
    """Write one unit. Returns what it adds to the sums (the rules of ``field_evidence.summarize``)."""
    values, sums = _values(db, rule, measured)
    db.execute("insert or replace into mes.field_tally_units values(?,?,?,?,?,?,?,?,?,?,?,?,?)", values)
    _delta(db, rule, measured[0], values[-1], 1)
    return sums


def _values(db, rule, measured):
    (unit, place, excluded, approximate, pass_miss, unmeasured, second, changed, unsampled, u_good, u_defect, u_missed,
     audit, a_good, a_defect, a_missed, a_pending, s_good, waits, s_defect, missed, any_good, any_defect,
     unseen, deadline, assigned, barred, miss_unknown) = measured
    sums = dict(secondChecksPending=second, observedPassMiss=pass_miss, missed=missed, missUnknown=miss_unknown,
                unmeasuredPassMiss=int(pass_miss and (excluded or u_missed or unmeasured)))
    caught = eligible = whole = 0
    if excluded:
        waits = 0
    else:
        favorable = not any_defect and not missed and not barred
        caught = int(s_defect and not missed and not unseen and not barred)
        eligible = int(audit and a_defect and not a_missed and not barred)
        whole = int(s_good and favorable and not unseen)
        sums.update(approximateUnits=approximate, confirmedGood=int(any_good and favorable),
                    unsampledConfirmations=int(u_good or u_defect), unsampledDefects=u_defect,
                    unsampledGood=int(u_good and not u_defect and not barred), auditBundles=audit, auditMissed=a_missed,
                    auditPending=a_pending, auditCaught=eligible, auditGood=int(a_good and not a_defect and not barred))
    # Include even an unconfirmed reject or a withdrawn assignment: it still links these photos.
    first_seen, = db.execute("select min(received) from mes.field_tally_rows where unit=?", (unit,)).fetchone()
    return (unit, rule, place, waits, caught, eligible, whole, missed, deadline if a_pending else None,
        assigned if a_pending else None, changed, first_seen, json.dumps(sums)), sums


def _add(sums, unit, sign):
    for name, number in unit.items():
        sums[name] += sign * number


def _totals(db, rule, sums, since):
    """The sums as ``field_evidence.summarize`` gives them (with what it counts since ``since``)."""
    from . import field_evidence

    def one(what, where, *args):
        return db.execute(f"select {what} from mes.field_tally_units where rule=? and {where}", (rule, *args)).fetchone()

    def before(column, first, more="", *args):
        return one("count(*)", f"{column}=1{more}" + (" and place<?" if first else ""), *args, *first[:1])[0]

    totals = field_evidence.empty()
    totals.update({name: sums[name] for name in ADDED[:ADDED.index("secondChecksPending")]})
    totals.update({name: sums[name] > 0 for name in ("approximateUnits", "observedPassMiss")})
    if sums["unmeasuredPassMiss"]:
        totals["unmeasuredPassMiss"] = True
    for name in ("secondChecksPending", "missUnknown"):
        if sums[name]:
            totals[name] = sums[name]
    missed = "from mes.field_tally_rows where rule=? and missed=1 and counted=1"
    if sums["missed"]:
        totals["missScores"] = [score for score, in db.execute(f"select score {missed} order by place", (rule,))]
    first = one("place,unit", "pending=1 order by place limit 1") or ()
    totals.update(caught=before("caught", first), auditEligibleCaught=before("eligible", first))
    if first and (held := one("count(*)", "caught=1 and place>=?", first[0])[0]):
        totals["waitingForReview"] = _waiting(db, first[1], held)
    totals["pendingDeadline"], totals["pendingSince"] = one("min(deadline),max(assigned)", "deadline is not null")
    totals["lastChange"] = one("max(changed)", "changed is not null")[0]
    totals["auditUpper95"] = field_evidence.upper95(totals["auditMissed"], totals["auditEligibleCaught"] + totals["auditMissed"])
    if since:
        first = one("place", "pending=1 and old>=? order by place limit 1", since) or ()
        totals["reentryEvidence"] = dict(
            since=since, caught=before("caught", first, " and old>=?", since),
            missed=db.execute(f"select count(*) {missed} and received>=?", (rule, since)).fetchone()[0],
            confirmedGood=before("whole", first, " and old>=?", since))
    return totals


def _waiting(db, unit, held):
    """The first photo of a unit that waits for a person, why it waits, and how many catches (``held``) wait with it."""
    from . import field_evidence

    found = db.execute("""select r.second,json_extract(d.body,'$.reasons','$.runId','$.rowId'),d.id
        from mes.field_tally_rows r join mes.decisions d on d.id=r.id
        where r.unit=? and r.counted=1 and r.pending=1 order by r.place limit 1""", (unit,)).fetchone()
    if not found:  # another unit may still await repair at startup
        return None
    second, body, identifier = found
    reasons, run, row = json.loads(body)
    return dict(runId=run, rowId=row, decisionId=identifier, returnedFor=field_evidence.returned_for(reasons), heldCaught=held,
                **({"secondCheck": True} if second else {}))


def _put(db, rule, row, word, unit, names):
    identifier = row["decisionId"]
    facts = _facts(row, word)
    db.execute(f"insert or replace into mes.field_tally_rows values({','.join('?' * (5 + len(FACTS)))})", (
        rule, identifier, _place(row), unit, b"".join(names), *(facts[name] for name in FACTS)))


def change(db, key, since, row, word, fetch, *, totals=True):
    """The sums after one record was written, or None when they have to be counted anew. ``fetch(ids)``: those records as
    the count reads them. ``totals`` False: more records follow, and what the sums say is asked after the last (``totals_of``)."""
    found = db.execute("select rule,since,sums from mes.field_tallies where key=?", (key,)).fetchone()
    if found is None or not (sums := json.loads(found[2])).get("receipts"):
        return None
    rule, identifier = found[0], row["decisionId"]
    names, units = _names(row) if word["seen"] else (), set()
    kept = db.execute("select unit,names from mes.field_tally_rows where rule=? and id=?", (rule, identifier)).fetchone()
    if kept and (not word["seen"] or kept[1] != b"".join(names)):
        # It holds its unit together no longer: the others of that unit are put together again.
        others = [other for other, in db.execute("select id from mes.field_tally_rows where unit=? and id!=?", (kept[0], identifier))]
        _forget(db, sums, kept[0])
        db.execute("delete from mes.field_tally_rows where unit=?", (kept[0],))
        db.execute("delete from mes.field_tally_names where space=1 and unit=?", (kept[0],))
        units |= _load(db, rule, fetch(others))
        kept = None
    if word["seen"]:
        if kept:
            unit = kept[0]
        else:
            unit, gone = _unit_of(db, rule, 1, field_links.names_above(db, names))
            for other in gone:
                _forget(db, sums, other)
                db.execute("update mes.field_tally_rows set unit=? where unit=?", (unit, other))
            units -= gone
        _put(db, rule, row, word, unit, names)
        units.add(unit)
    for unit in units:
        _forget(db, sums, unit)
        for measured in _measured(db, "unit=?", (unit,)):
            _add(sums, _store(db, rule, measured), 1)
    db.execute("update mes.field_tallies set sums=?,since=? where rule=?", (json.dumps(sums), since, rule))
    return _totals(db, rule, sums, since) if totals else sums


def linked(db, key, bundles):
    """``bundles`` were just put under another one (``field_links.join``): the units that have them are one with its unit from
    now on, in the same transaction. Nothing to do where no record of the rule has one of them yet."""
    found = _sums(db, key)
    if not found:
        return   # the rule is counted from its records, and they are read with the links
    (rule, sums), units = found, set()
    for bundle in bundles:
        name = field_links.name_of(bundle)
        if not db.execute("select 1 from mes.field_tally_names where rule=? and space=1 and name=?", (rule, name)).fetchone():
            continue
        unit, gone = _unit_of(db, rule, 1, field_links.names_above(db, (name,)))
        for other in gone:
            _forget(db, sums, other)
            db.execute("update mes.field_tally_rows set unit=? where unit=?", (unit, other))
        units -= gone
        if gone:
            units.add(unit)
    for unit in units:
        _forget(db, sums, unit)
        for measured in _measured(db, "unit=?", (unit,)):
            _add(sums, _store(db, rule, measured), 1)
    if units:
        db.execute("update mes.field_tallies set sums=? where rule=?", (json.dumps(sums), rule))


def _sums(db, key):
    found = db.execute("select rule,sums from mes.field_tallies where key=?", (key,)).fetchone()
    return (found[0], sums) if found and (sums := json.loads(found[1])).get("receipts") else None


def totals_kept(db, key):
    return _sums(db, key) is not None


def totals_of(db, key, since):
    """What the kept parts of a rule say, or None where none are kept."""
    return _totals(db, *found, since) if (found := _sums(db, key)) else None


def supposed(db, key, since, said):
    """What the parts would say if the count read this of these records: ``said`` has each as ``(row, word)``. The ledger is only
    read: the units that change, and what the totals ask of the others, are laid beside it in memory. None: it cannot be said
    from the parts."""
    if not (found := _sums(db, key)):
        return None
    rule, sums = found
    with closing(sqlite3.connect(":memory:")) as own:
        own.execute("attach database ':memory:' as mes")
        schema(own)
        own.execute("create table mes.decisions(id text primary key, body text)")

        def lay(table, rows):
            for row in rows:
                own.execute(f"insert or replace into mes.{table} values({','.join('?' * len(row))})", row)

        def members(unit):
            lay("field_tally_rows", db.execute("select * from mes.field_tally_rows where unit=? and rule=?", (unit, rule)))

        lay("field_tally_rows", db.execute("select * from mes.field_tally_rows where rule=? and missed=1 and counted=1", (rule,)))
        units, after = set(), 0
        while page := db.execute("""select * from (select * from mes.field_tally_units where unit>? order by unit limit 5000)
                                    where rule=? and (pending=1 or caught=1 or eligible=1 or whole=1 or deadline is not null
                                                      or changed is not null)""", (after, rule)).fetchall():
            lay("field_tally_units", page)
            after = page[-1][0]
        for row, word in said:
            kept = db.execute("select unit,names from mes.field_tally_rows where rule=? and id=?",
                              (rule, row["decisionId"])).fetchone()
            if kept is None:
                continue   # it is none of this rule
            if not word["seen"] or kept[1] != b"".join(_names(row)):
                return None
            if kept[0] not in units:
                members(kept[0])
                units.add(kept[0])
            _put(own, rule, row, word, kept[0], _names(row))
        for unit in units:
            before = db.execute("select sums from mes.field_tally_units where unit=?", (unit,)).fetchone()
            if before:
                _add(sums, json.loads(before[0]), -1)
            own.execute("delete from mes.field_tally_units where unit=?", (unit,))
            for measured in _measured(own, "unit=?", (unit,)):
                _add(sums, _store(own, rule, measured), 1)
        if first := own.execute("""select unit from mes.field_tally_units where rule=? and pending=1
                                   order by place limit 1""", (rule,)).fetchone():
            if first[0] not in units:
                members(first[0])
            supposed_rows = {row["decisionId"]: row for row, _ in said}
            for identifier, body in db.execute("""select id,json_extract(body,'$.reasons','$.runId','$.rowId') from mes.decisions
                    where id in (select id from mes.field_tally_rows where unit=? and rule=?)""", (*first, rule)).fetchall():
                kept = dict(zip(("reasons", "runId", "rowId"), json.loads(body)))
                if identifier in supposed_rows:   # why it waits is part of what is supposed
                    kept["reasons"] = supposed_rows[identifier].get("reasons")
                lay("decisions", [(identifier, json.dumps(kept))])
        return _totals(own, rule, sums, since)


# While a reader sums the units in slices, changes to units it already read have to travel with
# the writer's commit (or roll back with it). No work is recorded outside that short phase.
summing = {}


def _delta(db, rule, unit, raw, sign):
    if summing and any(path in summing for _, name, path in db.execute("pragma database_list") if name == "mes"):
        db.execute("insert into mes.field_tally_delta values(?,?,?,?)", (rule, unit, raw, sign))


def _forget(db, sums, unit):
    if said := db.execute("select sums,rule from mes.field_tally_units where unit=?", (unit,)).fetchone():
        _delta(db, said[1], unit, said[0], -1)
        _add(sums, json.loads(said[0]), -1)
        db.execute("delete from mes.field_tally_units where unit=?", (unit,))


def _unit_of(db, rule, space, names):
    """The unit that has these names from now on, and those that became part of it: the one with the most names stays."""
    marks = ",".join("?" * len(names))
    # ``+unit``: grouped by the bare column SQLite walks the names of ALL units (``field_tally_named``) for every record.
    found = [unit for unit, in db.execute(f"""select unit from mes.field_tally_names where rule=? and space=? and name in ({marks})
                                              group by +unit""", (rule, space, *names))]
    if len(found) > 1:
        found.sort(key=lambda unit: -db.execute("select count(*) from mes.field_tally_names where space=? and unit=?",
                                                (space, unit)).fetchone()[0])
    if found:
        unit = found[0]
    else:
        unit = _next(db, space)
    db.executemany("update mes.field_tally_names set unit=? where space=? and unit=?", ((unit, space, other) for other in found[1:]))
    db.executemany("insert or ignore into mes.field_tally_names values(?,?,?,?)", ((rule, space, name, unit) for name in names))
    return unit, set(found[1:])
