"""Project the catalog's second opinions onto current field decisions.

Corrections and audit deadlines live in the decision ledger. Agreement lives in
the catalog. If a restart separates the two commits, compare their generations
before using a cached policy. Never replay the inspection or its webhook.
"""
from contextlib import ExitStack, contextmanager
from datetime import datetime
import hashlib
import json
import logging
import threading
from pathlib import Path
from uuid import uuid4

from . import opinions, read_form, review_claims, store

# What the receipts and records hold with the two-person check off. The prefix counts the forms: since 2 a record keeps
# who agreed. Older ones are filled once.
OFF = "2/off"
# Of more judged photos than this the receipts are read in steps, each in a transaction of its own (``review_recount``).
# Until the last one the evidence is that of no setting, and nothing passes on it (``recounting``).
INLINE = 1_000
PAGE = 500   # records of one short reading: a reader of this ledger keeps every writer from committing
COUNTED, PENDING, ROUND = 1, 2, 3   # the slots of ``field_review_state``
jobs, guard = {}, threading.Lock()


def _judged():
    """The records a second person can have been asked about, as evidence: no line record, and one with a history."""
    from . import field_evidence
    return f"""case when json_valid(body) then {field_evidence._REQUIRES_REPLAY}
        and json_array_length(body,'$.overrideHistory') is not 0 and json_extract(body,'$.source') is not 'api' end"""


def schema(db):
    db.execute("""create table if not exists mes.field_checks(
        check_id text primary key, rule text not null, agreed_at text)""")
    db.execute("""create index if not exists mes.field_pending_checks on field_checks(
        json_extract(rule,'$[0]'),check_id) where agreed_at is null""")
    db.execute("create table if not exists mes.field_review_state(slot integer primary key, version text not null)")
    db.execute(f"create index if not exists mes.field_judged_photos on decisions(id) where {_judged()}")


def born(db):
    """In the transaction that makes the ledger of a project without judgements (``carried.born``): every record it gets is
    written by this version, which keeps in it who agreed. So there is nothing to fill in until the settings change."""
    db.execute("insert or ignore into mes.field_review_state values(1,?)", (OFF,))


def _version(state):
    if not review_claims.checking(state):
        # With answers kept, what a second person said is asked about with the check off as well: read once more after an update.
        return OFF + ", with answers" if state.get("reviewResults") else OFF
    generation = state.get("inspectionReviewRevision")
    if not generation:
        # A legacy project gets a permanent marker on its next inspection review.
        results = state.get("reviewResults", {})
        if isinstance(results, dict):
            results = {k: v for k, v in results.items() if k.startswith("second/inspection/")}
        generation = hashlib.sha256(json.dumps(results, sort_keys=True).encode()).hexdigest()
    return f"2/{review_claims.percent(state)}/{generation}"


def _check(item, state):
    from . import decision_records

    from .field_evidence import assigned, countable

    if item.get("humanVerdict") not in ("OK", "NG") or not countable(assignment := assigned(item)):
        return
    outcome = decision_records.current_check(item, state)
    if outcome is None and decision_records.held_by_answer(item, state):
        return assignment["key"], None   # no evidence for a pass that a second person's answer holds, with the check off too
    if outcome is None:
        return
    agreed = decision_records.agreed_at(item, state) if outcome == "agreed" else None
    if agreed is not None:
        try:
            datetime.fromisoformat(agreed)
        except (TypeError, ValueError):
            agreed = None
    if outcome == "agreed" and agreed is None:
        # One record: it is no evidence until its second person can be read, and every other record is counted.
        logging.getLogger(__name__).warning("When the second person agreed to %s cannot be read", item.get("decisionId"))
    return assignment["key"], agreed


def _keep_agreements(db, item, state):
    """Keep in the record itself who agreed with its decisions, and after what. The agreements live in the catalog, which
    the evidence and the trends do not read; a time alone does not say that two people looked."""
    from . import decision_records
    try:
        said = opinions.agreements(item, state)
    except decision_records.ODD:
        decision_records.uninterpreted(item)   # named, and held at every exit; every other record is read
        return False
    if (item.get(opinions.KEPT) or []) == said:
        return False
    item.pop(opinions.KEPT, None)
    if said:
        item[opinions.KEPT] = said
    db.execute("update mes.decisions set body=" + (f"json_set(body,'$.{opinions.KEPT}',json(?))" if said else
               f"json_remove(body,'$.{opinions.KEPT}')") + " where id=?",
               (*([json.dumps(said, ensure_ascii=False)] if said else []), item["decisionId"]))
    return True


def _mark_held(db, item, state, agreed):
    if agreed:
        from . import drift_watch
        if drift_watch.held(state, item.get("modelId")):
            db.execute("update mes.decisions set body=json_set(body,'$.driftReviewHeld',1) where id=?",
                       (item["decisionId"],))


def update(db, item, state):
    """In the same transaction as a new, corrected or undone verdict, before counting it."""
    identifier = item["decisionId"]
    check = _check(item, state)
    kept = _keep_agreements(db, item, state)
    if check:
        _mark_held(db, item, state, check[1])
        return db.execute("""insert into mes.field_checks values(?,?,?)
            on conflict(check_id) do update set rule=excluded.rule, agreed_at=excluded.agreed_at
            where rule!=excluded.rule or agreed_at is not excluded.agreed_at""", (identifier, *check)).rowcount or kept
    return db.execute("delete from mes.field_checks where check_id=?", (identifier,)).rowcount or kept


def _asked(db, state):
    """The judged photos whose receipt or kept agreements can be others with these settings, a page at a time. A record whose
    decision was taken back keeps what was agreed with it. With the check off only the photos somebody answered for, or whose
    record keeps an answer."""
    from . import decision_records

    answered, after = json.dumps(review_claims.asked_photos(state)), ""
    while page := db.execute(f"select id from mes.decisions where {_judged()} and id>? order by id limit ?",
                             (after, PAGE)).fetchall():
        after, ids = page[-1][0], [i for i, in page]
        if not review_claims.checking(state):
            ids = [i for i, in db.execute(f"""select id from mes.decisions where id in (select value from json_each(?))
                and ({decision_records.ANSWERED} or json_type(body,'$.{opinions.KEPT}') is not null) order by id""",
                                          (json.dumps(ids), answered))]
        yield from ids


def again(db, identifier, state, asked):
    """The receipt and the kept agreements of one record with these settings. ``asked``: it can have a receipt (``_asked``).
    Returns the rules whose count reads something else of it now."""
    from . import field_evidence, operation_trends

    # ``json``: SQLite reads what no strict reader does, and gives it back in the strict form.
    row = db.execute("select json(body) from mes.decisions where id=? and json_valid(body)", (identifier,)).fetchone()
    now = db.execute("select rule,agreed_at from mes.field_checks where check_id=?", (identifier,)).fetchone()
    item = json.loads(row[0]) if row and asked else None
    check = _check(item, state) if item else None
    rules = {found[0] for found in (check, now) if found} if check != now else set()
    if rules and check:
        _mark_held(db, item, state, check[1])
        db.execute("insert or replace into mes.field_checks values(?,?,?)", (identifier, *check))
    elif rules:
        db.execute("delete from mes.field_checks where check_id=?", (identifier,))
    if item and _keep_agreements(db, item, state):
        if field_evidence.countable(field_evidence.assigned(item)):   # another one is evidence for no rule
            rules.add(item["fieldAssignment"]["key"])
        operation_trends.record(db, item)
    return rules


def to_read(db, state):
    """``(the records, those of them that can have a receipt)``."""
    asked = set(_asked(db, state))
    return sorted(asked.union(i for i, in db.execute("select check_id from mes.field_checks"))), asked


def _rebuild(db, state, *, whole=False):
    from . import field_evidence

    written, (identifiers, asked) = {}, to_read(db, state)
    for identifier in identifiers:
        for rule in again(db, identifier, state, identifier in asked):
            written.setdefault(rule, []).append(identifier)
    if not written:
        return False
    field_evidence.recount_records(db, written, whole=whole)
    suspended(db, {json.loads(key)[0] for key in written})
    return True


def suspended(db, models):
    """A change in the completed sample can itself require suspending automatic rejection."""
    from . import calibration
    for model_id in models:
        sample = db.execute("""select json_extract(body,'$.project') from mes.decisions
            where json_extract(body,'$.modelId')=? and json_extract(body,'$.fieldAssignment.rejected')=1
            and json_extract(body,'$.humanVerdict') in ('OK','NG') limit 1""", (model_id,)).fetchone()
        if sample:
            calibration.refresh_model_safety(db, model_id, dict(project=sample[0]))


def _cached(db, slot=COUNTED):
    saved = db.execute("select version from mes.field_review_state where slot=?", (slot,)).fetchone()
    return saved[0] if saved else None


def recounting(db):
    """Is the evidence between two settings of the two-person check? No pass of a model rests on it then."""
    return _cached(db, PENDING) is not None


def _whole(db, state, wanted, *, here):
    """Every judged photo is read with these settings: at once where they are few (or ``here``), else in steps, behind the
    transaction that asks for it."""
    db.execute("delete from mes.field_review_state where slot in (?,?)", (PENDING, ROUND))
    few = f"select count(*) from (select 1 from mes.decisions where {_judged()} limit ?)"
    if here or db.execute(few, (INLINE + 1,)).fetchone()[0] <= INLINE:
        db.execute("insert or replace into mes.field_review_state values(?,?)", (COUNTED, wanted))
        return _rebuild(db, state, whole=here)
    db.executemany("insert into mes.field_review_state values(?,?)", ((PENDING, wanted), (ROUND, uuid4().hex)))
    _go_on(db)
    return True


def sync(db, state, *, previous=None, opinion=None, verify=False):
    """The caller holds the project lock or has exclusive offline access."""
    from . import drift_watch, field_evidence, operation_trends

    wanted, waits = _version(state), _cached(db, PENDING)
    cached = waits or _cached(db)
    if not verify and cached == wanted:
        if waits:
            _go_on(db)   # (a server that was stopped in between)
        return False
    if not db.in_transaction:
        db.execute("begin immediate")
    if not opinion or previous != cached:
        return _whole(db, state, wanted, here=verify)
    db.execute("insert or replace into mes.field_review_state values(?,?)", (PENDING if waits else COUNTED, wanted))
    # An uninterrupted second review only has to update one receipt.
    identifier = f"{opinion['run']}-{opinion['photoId']}"
    if not opinion.get("at"):   # an answer was taken back: nobody is told of what the count makes of it
        rules = again(db, identifier, state, bool(db.execute(
            f"select 1 from mes.decisions where id=? and {_judged()}", (identifier,)).fetchone()))
        if rules:
            field_evidence.recount_records(db, {rule: [identifier] for rule in rules})
            suspended(db, {json.loads(key)[0] for key in rules})
        return bool(rules)
    row = db.execute("select json(body) from mes.decisions where id=?", (identifier,)).fetchone()
    if not row:
        return False
    item = json.loads(row[0])
    if not field_evidence.countable(field_evidence.assigned(item)):
        # No evidence. Where something is counted of it, it was some before and that goes (J3-12).
        counted = db.execute("select 1 from mes.field_checks where check_id=?", (identifier,)).fetchone()
        return bool(counted) and _whole(db, state, wanted, here=False)
    if update(db, item, state):
        item["fieldReviewPolicy"] = field_evidence.current_controls(
            item["fieldAssignment"]["config"], state, stream=drift_watch.ANY_INPUT)
        field_evidence.refresh(db, item, item, reviewed_at=opinion["at"])
        operation_trends.record(db, item)
        return True
    return False


def undone_with(db, before, after, photo):
    """For a question: the count after the agreement about ``photo`` was taken back (``transaction``)."""
    return sync(db, after, previous=_version(before), opinion=photo)


def supposed(directory, state):
    """``{rule: evidence}`` (``field_evidence.supposed``) of the rules whose evidence would be another one with these
    settings: a catch that one person confirmed is none while its second person is awaited. Only read, in short readings: no
    other request waits for the question."""
    from . import decision_records, field_evidence

    with decision_records.connection(directory) as db:
        if recounting(db) or _cached(db) == _version(state):
            return {}
        others, asked, after = {}, set(), ""
        for identifier in _asked(db, state):
            asked.add(identifier)
            _supposed_one(db, identifier, state, others)
        while page := db.execute("select check_id from mes.field_checks where check_id>? order by check_id limit ?",
                                 (after, PAGE)).fetchall():
            after = page[-1][0]
            for identifier, in page:
                if identifier not in asked:   # asked for with the settings of now, and with these no more
                    _supposed_one(db, identifier, None, others)
        if not others:
            return {}
        kept = {key: json.loads(body) for key, body in db.execute("select key,body from mes.field_summary")}
        then = kept | {key: field_evidence.count_with(db, key, records) for key, records in others.items()}
        said = {key: tuple(json.dumps(field_evidence.composed(key, one), sort_keys=True) for one in (kept, then)) for key in kept}
        return {key: after for key, (before, after) in said.items() if after != before}


def _supposed_one(db, identifier, state, others):
    """Add to ``others`` (``{rule: {record: what the count would read of it}}``) what is another one about this record with these
    settings, as ``_rebuild`` writes it. ``state`` None: it would have no receipt."""
    from . import decision_records, drift_watch, field_evidence

    now = db.execute("select rule,agreed_at from mes.field_checks where check_id=?", (identifier,)).fetchone()
    row = db.execute("select json(body) from mes.decisions where id=? and json_valid(body)", (identifier,)).fetchone()
    if row is None:
        return
    item, said = json.loads(row[0]), dict(needsSecondCheck=False, secondCheckedAt=None)
    check, rules = _check(item, state) if state is not None else None, set()
    if check:
        said.update(needsSecondCheck=check[1] is None, secondCheckedAt=check[1])
    if check != now:
        rules = {found[0] for found in (check, now) if found}
        if check and check[1] and drift_watch.held(state, item.get("modelId")):
            said["driftReviewHeld"] = 1
    if state is not None and field_evidence.countable(field_evidence.assigned(item)):
        try:
            agreed = opinions.agreements(item, state)
        except decision_records.ODD:   # held at every exit, whatever it kept
            agreed = item.get(opinions.KEPT) or []
        if agreed != (item.get(opinions.KEPT) or []):
            said[opinions.KEPT] = agreed or None
            rules.add(item["fieldAssignment"]["key"])
    for rule in rules:
        others.setdefault(rule, {})[identifier] = said


def _path(db):
    return next(path for _, name, path in db.execute("pragma database_list") if name == "mes")


def _go_on(db):
    """See that somebody reads the rest. The thread waits for the transaction that asks, and ends where nothing is asked."""
    from . import evidence_check, review_recount

    path = _path(db)
    if not path:
        return   # a ledger in memory: a question, which is taken back
    with guard:
        if job := jobs.get(path):
            job.again = True
        else:
            folder = Path(path).parent
            evidence_check.launch(folder, lambda stop: jobs.setdefault(path, review_recount.Recount(folder, path, {}, stop)))


def is_current(db, state):
    return not recounting(db) and _cached(db) == _version(state)


def ensure_current(db, project, state):
    # A read may have started before an agreement. Never roll a newer cache
    # back to an earlier generation supplied by that request.
    # A reading writes nothing (``read_form``) and takes the count as it was made last: whoever acts on it asked for the
    # one of now before (``counted``), and what is written after it asks again.
    if not read_form.active() and not is_current(db, state):
        with store.project_lock(project):
            if (store.v2_dir(project) / "catalog.sqlite").is_file():
                state = store.metadata(project)[0]
            sync(db, state)


def counted(project):
    """Count with the settings of now, for a caller whose next reading writes nothing."""
    from . import decision_records

    directory = store.v2_dir(project)
    if not read_form.active() and (directory / decision_records.FILE).is_file():
        with decision_records.connection(directory) as db:
            ensure_current(db, project, store.metadata(project)[0])


@contextmanager
def transaction(project, check=None, *, undone=None):
    """``undone``: the inspected photo whose agreement is taken back in it, ``dict(run, photoId)``.

    Keep the project lock across the catalog commit and the corresponding recount. The recount is made before the
    catalog is written and stored after it: when it fails nothing of the change is stored, and a stop between the two is
    noticed by the next reader (``ensure_current``)."""
    from . import decision_records

    with store.project_lock(project), ExitStack() as recounted:
        with store.transaction(project) as state:
            previous = _version(state)
            yield state
            opinion = None
            if check and check.action in ("agree", "disagree", "decide") and check.item.startswith("second/inspection/"):
                opinion = state["reviewResults"][check.item]
                state["inspectionReviewRevision"] = uuid4().hex
            if undone:
                opinion = undone
                state["inspectionReviewRevision"] = uuid4().hex   # the evidence that rests on the agreement is counted again
            directory = store.v2_dir(project)
            if previous != _version(state) and (directory / decision_records.FILE).is_file():
                sync(recounted.enter_context(decision_records.connection(directory)), state,
                     previous=previous, opinion=opinion)
