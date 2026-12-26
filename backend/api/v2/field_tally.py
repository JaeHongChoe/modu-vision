"""The count of one rule's evidence, kept by its parts, so that one decision changes it by what it changes (R117).

``field_evidence.summarize`` says what the count is: a pure function of all the records of a rule. It stays the one
definition, and every start compares with it. What is kept here gives the same numbers after one record changed without
reading the others again:

- ``field_tally_rows``: what the count reads of one record.
- ``field_tally_names``: what makes photos one unit (their bundle and the bundles it is linked with, the same bytes, the
  same lot), and the unit that has it. Space 0 holds every record, for the question whether a unit is new since a model
  came back (``summarize_reentry``); space 1 those the count sees.
- ``field_tally_units``: what one unit counts for, and its place in the order of arrival. A catch counts only as far as
  every unit before it was reviewed, so the first unit that waits is looked up and the ones before it are counted.
- ``field_tallies``: the sums of a rule.

Nothing here is read when it is not there, or was made for another date of a model's return: the caller counts anew then."""
import hashlib
import json
from datetime import datetime

STREAMS = {"unsampled": 0, "audit": 1}   # any other one is reviewed like a sample, without its clock
ADDED = ("missed", "unsampledConfirmations", "unsampledGood", "unsampledDefects", "auditBundles", "auditMissed", "auditPending",
         "auditCaught", "auditGood", "confirmedGood", "secondChecksPending", "approximateUnits", "observedPassMiss",
         "unmeasuredPassMiss")
FACTS = ("counted", "stream", "good", "defect", "missed", "pending", "second", "excluded", "approximate", "drift", "passMiss",
         "deadline", "assigned", "changed", "barred", "heldMiss")
TABLES = ("field_tally_rows", "field_tally_units", "field_tally_names", "field_tally_cohorts", "field_tallies")


def schema(db):
    kept = {name for _, name, *_ in db.execute("pragma mes.table_info(field_tally_rows)")}
    if kept and not kept >= set(FACTS):   # of a version that read less of a record: every rule is counted anew (``change``)
        for table in TABLES:
            db.execute(f"drop table if exists mes.{table}")
    db.execute("""create table if not exists mes.field_tallies(rule integer primary key, key text not null unique, since real,
        sums text not null)""")
    db.execute(f"""create table if not exists mes.field_tally_rows(rule integer not null, id text not null, place text not null,
        unit integer not null, names blob not null, {', '.join(FACTS)}, primary key(rule, id)) without rowid""")
    db.execute("create index if not exists mes.field_tally_members on field_tally_rows(unit, place)")
    db.execute("""create table if not exists mes.field_tally_units(unit integer primary key, rule integer not null,
        place text not null, pending integer, caught integer, eligible integer, whole integer, missed integer,
        deadline real, assigned real, changed text, old integer not null, sums text not null)""")
    for name, columns, where in (
            ("waits", "rule, place, old, unit", "pending=1"), ("caught", "rule, place, old", "caught=1"),
            ("eligible", "rule, place", "eligible=1"), ("whole", "rule, place, old", "whole=1"),
            ("missed", "rule, old, missed", "missed>0"), ("due", "rule, deadline, assigned", "deadline is not null"),
            ("changed", "rule, changed", "changed is not null")):
        db.execute(f"create index if not exists mes.field_tally_{name} on field_tally_units({columns}) where {where}")
    db.execute("""create table if not exists mes.field_tally_names(rule integer not null, space integer not null,
        name blob not null, unit integer not null, primary key(rule, space, name)) without rowid""")
    db.execute("create index if not exists mes.field_tally_named on field_tally_names(space, unit)")
    db.execute("create table if not exists mes.field_tally_cohorts(unit integer primary key, rule integer not null, old integer not null)")


def _names(row):
    a = row["fieldAssignment"]
    said = [("b", a["bundle"]), *(("b", linked) for linked in a.get("linkedBundles", ())), ("h", row["photoHash"]), ("g", a["group"])]
    return tuple(dict.fromkeys(hashlib.blake2b(f"{tag}{value}".encode("utf-8", "surrogatepass"), digest_size=12).digest()
                               for tag, value in said if value))


def _facts(row, word):
    """What is kept of a record that the count sees. ``word``: ``field_evidence.word``."""
    return dict(counted=int(word["counts"]), stream=STREAMS.get(word["stream"], 2), good=int(word["good"]),
                defect=int(word["truth"] == "NG"), missed=int(word["miss"]), pending=int(word["waits"]),
                second=int(word["second"]), excluded=int(word["excluded"]), approximate=int(word["approximate"]),
                drift=int(word["drift"]), passMiss=int(word["passMiss"]), deadline=word["deadline"], assigned=word["assigned"],
                changed=word["changed"], barred=int(word["barred"]), heldMiss=int(word["heldMiss"]))


def _place(row):
    return f"{row['at'] or ''}\x01{row['decisionId']}"   # sorts as (at, id)


def drop(db, key):
    if found := db.execute("select rule from mes.field_tallies where key=?", (key,)).fetchone():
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

    A miss on any view rules out the entire part, even if that view cannot contribute a catch.
    The stream and checks below are the facts of field_evidence.word already kept for each view.
    """
    from . import field_evidence

    if db.execute("""select count(*) from mes.sqlite_master
                     where name in ('field_tallies','field_tally_rows')""").fetchone()[0] != 2:
        return None
    rule = db.execute("select rule,since from mes.field_tallies where key=?", (key,)).fetchone()
    if not rule or (rule[1] or 0) != received:
        return None
    found = rule[:1]
    # SQLite returns the id of the minimum place. Only an audit keeps its assignment time
    # in the tally, so get the first photo's actual timestamp from that one record.
    identifier, _, held = db.execute("""select id,min(place),sum(drift) from mes.field_tally_rows
                                       where rule=?""", found).fetchone()
    if identifier is None:
        return None
    row = db.execute("select body from mes.decisions where id=?", (identifier,)).fetchone()
    if not row or (first := field_evidence.assigned(json.loads(row[0])).get("assignedAt")) is None:
        return None
    # An unreadable assignment can join units in the conservative gate tally. Progress
    # omits it entirely, including its links. Only drift rows can be unreadable (word).
    if held and db.execute(f"""select 1 from mes.field_tally_rows r join mes.decisions d on d.id=r.id
                              where r.rule=? and r.drift=1 and {field_evidence.ODD_ASSIGNMENT} limit 1""", found).fetchone():
        return None
    db.create_function("confirmation_time", 1, confirmation_time, deterministic=True)
    # The same units as _totals: never a unit with an excluded view, or a catch beyond
    # the first pending unit. old is always zero when this rule has no reentry date.
    count, = db.execute("""select count(*) from (
        select u.unit from mes.field_tally_units u join mes.field_tally_rows r on r.unit=u.unit
        where u.rule=? and u.caught=1 and u.old=0
          and u.place < coalesce((select min(place) from mes.field_tally_units
                                  where rule=? and pending=1 and old=0),x'ff')
          and r.counted=1 and r.defect=1
        group by u.unit having min(confirmation_time(r.changed))>=?
    )""", (*found, *found, since)).fetchone()
    return count, first


def build(db, key, since, rows):
    """Keep the parts of ``rows``, all the records of the rule in their order."""
    drop(db, key)
    rule = db.execute("insert into mes.field_tallies(key,since,sums) values(?,?,'{}')", (key, since)).lastrowid
    if since:
        cohorts, first = _joined([(_names(row), _received(row) < since) for row, _ in rows]), _next(db, 0)
        old, named = {}, {}
        for names, unit, is_old in cohorts:
            old[first + unit] = old.get(first + unit, False) or is_old
            named.update(dict.fromkeys(names, first + unit))
        db.executemany("insert into mes.field_tally_cohorts values(?,?,?)", ((unit, rule, int(said)) for unit, said in old.items()))
        db.executemany("insert into mes.field_tally_names values(?,0,?,?)", ((rule, name, unit) for name, unit in named.items()))
    _load(db, rule, rows)
    sums = dict.fromkeys(ADDED, 0)
    for unit in _measured(db, "rule=?", (rule,)):
        _add(sums, _store(db, rule, since, unit), 1)
    db.execute("update mes.field_tallies set sums=? where rule=?", (json.dumps(sums), rule))
    return _totals(db, rule, sums, since)


def _received(row):
    a = row["fieldAssignment"]
    return a.get("receivedAt", a.get("assignedAt", 0))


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
    first, named, kept = _next(db, 1), {}, []
    for names, unit, (row, facts) in _joined([(_names(row), (row, _facts(row, word))) for row, word in rows if word["seen"]]):
        named.update(dict.fromkeys(names, first + unit))
        kept.append((rule, row["decisionId"], _place(row), first + unit, b"".join(names), *(facts[name] for name in FACTS)))
    db.executemany(f"insert into mes.field_tally_rows values({','.join('?' * (5 + len(FACTS)))})", kept)
    db.executemany("insert into mes.field_tally_names values(?,1,?,?)", ((rule, name, unit) for name, unit in named.items()))
    return {row[3] for row in kept}


def _measured(db, where, args):
    """What the records of each unit say together. A unit of which no record counts is none."""
    return db.execute(f"""select unit, min(place) as place, max(excluded), max(approximate), max(drift and missed),
            max(passMiss), sum(second), max(changed),
            max(stream=0), max(stream=0 and good), max(stream=0 and defect), max(stream=0 and missed),
            max(stream=1), max(stream=1 and good), max(stream=1 and defect), max(stream=1 and missed), max(stream=1 and pending),
            max(stream>0), max(pending), max(stream>0 and defect), max(missed), max(good), max(defect),
            min(deadline), max(assigned), max(barred), max(heldMiss)
        from mes.field_tally_rows where {where} and counted=1 group by unit""", args).fetchall()


def _store(db, rule, since, measured):
    """Write one unit. Returns what it adds to the sums (the rules of ``field_evidence.summarize``)."""
    (unit, place, excluded, approximate, drift_miss, pass_miss, second, changed, unsampled, u_good, u_defect, u_missed,
     audit, a_good, a_defect, a_missed, a_pending, sampled, waits, s_defect, any_missed, any_good, any_defect,
     deadline, assigned, barred, held_miss) = measured
    sums = dict(secondChecksPending=second, observedPassMiss=pass_miss, unmeasuredPassMiss=int(pass_miss and (excluded or u_missed)))
    caught = eligible = whole = 0
    if excluded:
        waits, sums["missed"] = 0, drift_miss
    else:
        missed = int((sampled or drift_miss or held_miss) and any_missed)
        good = int(any_good and not any_defect and not barred)
        caught = int(s_defect and not missed and not unsampled and not barred)
        eligible = int(audit and a_defect and not a_missed and not barred)
        whole = int(good and sampled and not unsampled)
        sums.update(missed=missed, approximateUnits=approximate, confirmedGood=good,
                    unsampledConfirmations=int(u_good or u_defect), unsampledDefects=u_defect,
                    unsampledGood=int(u_good and not u_defect and not barred), auditBundles=audit, auditMissed=a_missed,
                    auditPending=a_pending, auditCaught=eligible, auditGood=int(a_good and not a_defect and not barred))
    old = 0
    if since:
        old = db.execute("""select max(c.old) from mes.field_tally_names n
            join mes.field_tally_names a on a.rule=n.rule and a.space=0 and a.name=n.name
            join mes.field_tally_cohorts c on c.unit=a.unit where n.space=1 and n.unit=?""", (unit,)).fetchone()[0]
    db.execute("insert or replace into mes.field_tally_units values(?,?,?,?,?,?,?,?,?,?,?,?,?)", (
        unit, rule, place, waits, caught, eligible, whole, sums["missed"], deadline if a_pending else None,
        assigned if a_pending else None, changed, old, json.dumps(sums)))
    return sums


def _add(sums, unit, sign):
    for name, number in unit.items():
        sums[name] += sign * number


def _totals(db, rule, sums, since):
    """The sums as ``field_evidence.summarize`` gives them (with what it counts since ``since``)."""
    from . import field_evidence

    def one(what, where, *args):
        return db.execute(f"select {what} from mes.field_tally_units where rule=? and {where}", (rule, *args)).fetchone()

    def before(column, first, more=""):
        return one("count(*)", f"{column}=1{more}" + (" and place<?" if first else ""), *first[:1])[0]

    totals = field_evidence.empty()
    totals.update({name: sums[name] for name in ADDED[:ADDED.index("secondChecksPending")]})
    totals.update({name: sums[name] > 0 for name in ("approximateUnits", "observedPassMiss")})
    if sums["unmeasuredPassMiss"]:
        totals["unmeasuredPassMiss"] = True
    if sums["secondChecksPending"]:
        totals["secondChecksPending"] = sums["secondChecksPending"]
    first = one("place,unit", "pending=1 order by place limit 1") or ()
    totals.update(caught=before("caught", first), auditEligibleCaught=before("eligible", first))
    if first and one("1", "caught=1 and place>=? limit 1", first[0]):
        totals["waitingForReview"] = _waiting(db, first[1])
    totals["pendingDeadline"], totals["pendingSince"] = one("min(deadline),max(assigned)", "deadline is not null")
    totals["lastChange"] = one("max(changed)", "changed is not null")[0]
    totals["auditUpper95"] = field_evidence.upper95(totals["auditMissed"], totals["auditEligibleCaught"] + totals["auditMissed"])
    if since:
        first = one("place", "pending=1 and old=0 order by place limit 1") or ()
        totals["reentryEvidence"] = dict(
            since=since, caught=before("caught", first, " and old=0"),
            missed=one("coalesce(sum(missed),0)", "missed>0 and old=0")[0], confirmedGood=before("whole", first, " and old=0"))
    return totals


def _waiting(db, unit):
    """The first photo of a unit that waits for a person."""
    second, run, row, identifier = db.execute("""select r.second,json_extract(d.body,'$.runId'),json_extract(d.body,'$.rowId'),d.id
        from mes.field_tally_rows r join mes.decisions d on d.id=r.id
        where r.unit=? and r.counted=1 and r.pending=1 order by r.place limit 1""", (unit,)).fetchone()
    return dict(runId=run, rowId=row, decisionId=identifier, **({"secondCheck": True} if second else {}))


def change(db, key, since, row, word, fetch):
    """The sums after one record was written, or None when they have to be counted anew. ``fetch(ids)``: those records as
    the count reads them."""
    found = db.execute("select rule,since,sums from mes.field_tallies where key=?", (key,)).fetchone()
    if found is None or found[1] != since:
        return None
    rule, sums, identifier = found[0], json.loads(found[2]), row["decisionId"]
    names, units = _names(row), set()
    kept = db.execute("select unit,names from mes.field_tally_rows where rule=? and id=?", (rule, identifier)).fetchone()
    if kept and since and kept[1] != b"".join(names):
        return None   # what it was one unit with before is not kept for a model's return
    if since:
        cohort, gone = _unit_of(db, rule, 0, names)
        before = [said for unit in (cohort, *gone)
                  for said, in db.execute("select old from mes.field_tally_cohorts where unit=?", (unit,))]
        old = _received(row) < since or any(before)
        db.executemany("delete from mes.field_tally_cohorts where unit=?", ((unit,) for unit in gone))
        db.execute("insert or replace into mes.field_tally_cohorts values(?,?,?)", (cohort, rule, int(old)))
        if old and 0 in before:   # units that were new belong together with an old one now
            units |= {unit for unit, in db.execute("""select distinct n.unit from mes.field_tally_names a
                join mes.field_tally_names n on n.rule=a.rule and n.space=1 and n.name=a.name
                join mes.field_tally_units u on u.unit=n.unit and u.old=0 where a.space=0 and a.unit=?""", (cohort,))}
    if kept and (not word["seen"] or kept[1] != b"".join(names)):
        # It holds its unit together no longer: the others of that unit are put together again.
        others = [other for other, in db.execute("select id from mes.field_tally_rows where unit=? and id!=?", (kept[0], identifier))]
        _forget(db, sums, kept[0])
        db.execute("delete from mes.field_tally_rows where unit=?", (kept[0],))
        db.execute("delete from mes.field_tally_names where space=1 and unit=?", (kept[0],))
        units.discard(kept[0])
        units |= _load(db, rule, fetch(others))
        kept = None
    if word["seen"]:
        if kept:
            unit = kept[0]
        else:
            unit, gone = _unit_of(db, rule, 1, names)
            for other in gone:
                _forget(db, sums, other)
                db.execute("update mes.field_tally_rows set unit=? where unit=?", (unit, other))
            units -= gone
        facts = _facts(row, word)
        db.execute(f"insert or replace into mes.field_tally_rows values({','.join('?' * (5 + len(FACTS)))})", (
            rule, identifier, _place(row), unit, b"".join(names), *(facts[name] for name in FACTS)))
        units.add(unit)
    for unit in units:
        _forget(db, sums, unit)
        for measured in _measured(db, "unit=?", (unit,)):
            _add(sums, _store(db, rule, since, measured), 1)
    db.execute("update mes.field_tallies set sums=? where rule=?", (json.dumps(sums), rule))
    return _totals(db, rule, sums, since)


def _forget(db, sums, unit):
    if said := db.execute("select sums from mes.field_tally_units where unit=?", (unit,)).fetchone():
        _add(sums, json.loads(said[0]), -1)
        db.execute("delete from mes.field_tally_units where unit=?", (unit,))


def _unit_of(db, rule, space, names):
    """The unit that has these names from now on, and those that became part of it: the one with the most names stays."""
    marks = ",".join("?" * len(names))
    found = [unit for unit, in db.execute(f"""select unit from mes.field_tally_names where rule=? and space=? and name in ({marks})
                                              group by unit""", (rule, space, *names))]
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
