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
from uuid import uuid4

from . import opinions, read_form, review_claims, store

# What the receipts and records hold with the two-person check off. The prefix counts the forms: since 2 a record keeps
# who agreed. Older ones are filled once.
OFF = "2/off"


def schema(db):
    db.execute("""create table if not exists mes.field_checks(
        check_id text primary key, rule text not null, agreed_at text)""")
    db.execute("""create index if not exists mes.field_pending_checks on field_checks(
        json_extract(rule,'$[0]'),check_id) where agreed_at is null""")
    db.execute("create table if not exists mes.field_review_state(slot integer primary key, version text not null)")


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


def _rebuild(db, state):
    from . import decision_records, field_evidence, operation_trends

    previous = {i: (rule, at) for i, rule, at in db.execute("select check_id,rule,agreed_at from mes.field_checks")}
    checks, renamed, answered = {}, set(), json.dumps(review_claims.asked_photos(state))
    # Use the partial index, not a scan of every unreviewed arrival. A record whose decision was taken back keeps what
    # was agreed with it. With the check off only the photos somebody answered for, or whose record keeps an answer.
    identifiers = [i for i, in db.execute(f"""select id from mes.decisions where {field_evidence._REQUIRES_REPLAY}
            and json_array_length(body,'$.overrideHistory') is not 0 and json_extract(body,'$.source') is not 'api'
            and (? or {decision_records.ANSWERED} or json_type(body,'$.{opinions.KEPT}') is not null)""",
                                           (review_claims.checking(state), answered))]
    for identifier in identifiers:
        # ``json``: SQLite reads what no strict reader does, and gives it back in the strict form.
        item = json.loads(db.execute("select json(body) from mes.decisions where id=?", (identifier,)).fetchone()[0])
        if check := _check(item, state):
            if previous.get(identifier) != check:
                _mark_held(db, item, state, check[1])
            checks[identifier] = check
        if _keep_agreements(db, item, state):
            if field_evidence.countable(field_evidence.assigned(item)):   # another one is evidence for no rule
                renamed.add(item["fieldAssignment"]["key"])
            operation_trends.record(db, item)
    changed = previous.items() ^ checks.items()
    if not changed and not renamed:
        return False
    db.execute("delete from mes.field_checks")
    db.executemany("insert into mes.field_checks values(?,?,?)", ((i, *v) for i, v in checks.items()))
    affected = {key: {} for key in renamed | {key for _, (key, _) in changed}}
    field_evidence.recount_withdrawals(db, affected)
    # A change in the completed sample can itself require suspending automatic rejection.
    from . import calibration
    for model_id in {json.loads(key)[0] for key in affected}:
        sample = db.execute("""select json_extract(body,'$.project') from mes.decisions
            where json_extract(body,'$.modelId')=? and json_extract(body,'$.fieldAssignment.rejected')=1
            and json_extract(body,'$.humanVerdict') in ('OK','NG') limit 1""", (model_id,)).fetchone()
        if sample:
            calibration.refresh_model_safety(db, model_id, dict(project=sample[0]))
    return True


def _cached(db):
    saved = db.execute("select version from mes.field_review_state where slot=1").fetchone()
    return saved[0] if saved else None


def sync(db, state, *, previous=None, opinion=None, verify=False):
    """The caller holds the project lock or has exclusive offline access."""
    from . import drift_watch, field_evidence, operation_trends

    version = _version(state)
    cached = _cached(db)
    if not verify and cached == version:
        return False
    if not db.in_transaction:
        db.execute("begin immediate")
    db.execute("insert or replace into mes.field_review_state values(1,?)", (version,))
    if not opinion or previous != cached:
        return _rebuild(db, state)
    # An uninterrupted second review only has to update one receipt.
    identifier = f"{opinion['run']}-{opinion['photoId']}"
    row = db.execute("select json(body) from mes.decisions where id=?", (identifier,)).fetchone()
    if not row:
        return False
    item = json.loads(row[0])
    if not field_evidence.countable(field_evidence.assigned(item)):
        # No evidence. Where something is counted of it, it was some before and that goes (J3-12).
        counted = db.execute("select 1 from mes.field_checks where check_id=?", (identifier,)).fetchone()
        return bool(counted) and _rebuild(db, state)
    if update(db, item, state):
        item["fieldReviewPolicy"] = field_evidence.current_controls(
            item["fieldAssignment"]["config"], state, stream=drift_watch.ANY_INPUT)
        field_evidence.refresh(db, item, item, reviewed_at=opinion["at"])
        operation_trends.record(db, item)
        return True
    return False


def supposed(directory, state):
    """``{rule: evidence}`` (``field_evidence.supposed``) of the rules whose evidence would be another one with these
    settings: a catch that one person confirmed is none while its second person is awaited. The settings themselves would
    count it so; here everything that was written for the count is taken back."""
    from . import decision_records, field_evidence

    with decision_records.connection(directory) as db:
        db.execute("begin immediate")
        try:
            keys = [key for key, in db.execute("select key from mes.field_summary")]
            before = {key: json.dumps(field_evidence.read(db, key), sort_keys=True) for key in keys}
            if not sync(db, state):
                return {}
            after = {key: json.dumps(field_evidence.read(db, key), sort_keys=True) for key in keys}
            return {key: after[key] for key in keys if after[key] != before[key]}
        finally:
            db.rollback()


def is_current(db, state):
    return _cached(db) == _version(state)


def ensure_current(db, project, state):
    # A read may have started before an agreement. Never roll a newer cache
    # back to an earlier generation supplied by that request.
    # A reading writes nothing (``read_form``) and takes the count as it was made last: whoever acts on it asked for the
    # one of now before (``counted``), and what is written after it asks again.
    if not read_form.active() and _cached(db) != _version(state):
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
def transaction(project, check=None):
    """Keep the project lock across the catalog commit and the corresponding recount. The recount is made before the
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
            directory = store.v2_dir(project)
            if previous != _version(state) and (directory / decision_records.FILE).is_file():
                sync(recounted.enter_context(decision_records.connection(directory)), state,
                     previous=previous, opinion=opinion)
