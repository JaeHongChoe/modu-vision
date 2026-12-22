"""Project the catalog's second opinions onto current field decisions.

Corrections and audit deadlines live in the decision ledger. Agreement lives in
the catalog. If a restart separates the two commits, compare their generations
before using a cached policy. Never replay the inspection or its webhook.
"""
from contextlib import contextmanager
import hashlib
import json
from uuid import uuid4

from . import review_claims, store


def schema(db):
    db.execute("""create table if not exists mes.field_checks(
        check_id text primary key, rule text not null, agreed_at text)""")
    db.execute("""create index if not exists mes.field_pending_checks on field_checks(
        json_extract(rule,'$[0]'),check_id) where agreed_at is null""")
    db.execute("create table if not exists mes.field_review_state(slot integer primary key, version text not null)")


def _version(state):
    percent = state.get("secondCheckPercent", 0)
    if not review_claims.checking(state):
        return "off"
    generation = state.get("inspectionReviewRevision")
    if not generation:
        # A legacy project gets a permanent marker on its next inspection review.
        results = state.get("reviewResults", {})
        if isinstance(results, dict):
            results = {k: v for k, v in results.items() if k.startswith("second/inspection/")}
        generation = hashlib.sha256(json.dumps(results, sort_keys=True).encode()).hexdigest()
    # The prefix names what the receipts and records hold: since 2 a record names who agreed. Older ones are filled once.
    # A recorded change of the percentage changes which earlier decisions are drawn (review_claims.draw_percent).
    return f"2/{percent}/{len(review_claims.percent_trail(state)[0])}/{generation}"


def _check(item, state):
    from . import decision_records

    if item.get("humanVerdict") not in ("OK", "NG"):
        return
    outcome = decision_records.current_check(item, state)
    if outcome is None:
        return
    agreed = None
    if outcome == "agreed":
        event = decision_records.checked_entry(item["overrideHistory"])
        key = f"second/inspection/{item['runId']}-{event['pid']}/{event['revision']}"
        agreed = state["reviewResults"][key]["at"]
    return item["fieldAssignment"]["key"], agreed


def _keep_opinion(db, item, state, agreed):
    """Name the person who agreed in the record itself. The agreement lives in the catalog, which the evidence, the
    trends and an export do not read; a time alone does not say that two people looked."""
    opinion = None
    if agreed:
        event = item["overrideHistory"][-1]
        result = state["reviewResults"][f"second/inspection/{item['runId']}-{event['pid']}/{event['revision']}"]
        opinion = dict(actor=result["who"], decision=event["decision"], at=result["at"], revision=event["revision"])
    if item.get("secondOpinion") == opinion:
        return False
    item.pop("secondOpinion", None)
    if opinion:
        item["secondOpinion"] = opinion
    db.execute("update mes.decisions set body=" + ("json_set(body,'$.secondOpinion',json(?))" if opinion else
               "json_remove(body,'$.secondOpinion')") + " where id=?",
               (*([json.dumps(opinion, ensure_ascii=False)] if opinion else []), item["decisionId"]))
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
    if check:
        _keep_opinion(db, item, state, check[1])
        _mark_held(db, item, state, check[1])
        return db.execute("""insert into mes.field_checks values(?,?,?)
            on conflict(check_id) do update set rule=excluded.rule, agreed_at=excluded.agreed_at
            where rule!=excluded.rule or agreed_at is not excluded.agreed_at""", (identifier, *check)).rowcount
    return db.execute("delete from mes.field_checks where check_id=?", (identifier,)).rowcount


def _rebuild(db, state):
    from . import field_evidence, operation_trends

    previous = {i: (rule, at) for i, rule, at in db.execute("select check_id,rule,agreed_at from mes.field_checks")}
    checks, named = {}, []
    if review_claims.checking(state):
        # Use the partial index, not a scan of every unreviewed arrival.
        for identifier, body in db.execute(f"""select id,body from mes.decisions where {field_evidence._REQUIRES_REPLAY}
                and json_extract(body,'$.humanVerdict') in ('OK','NG')
                and json_extract(body,'$.source') is not 'api'"""):
            item = json.loads(body)
            if check := _check(item, state):
                if check[1] or item.get("secondOpinion"):
                    named.append((item, check[1]))
                if previous.get(identifier) != check:
                    _mark_held(db, item, state, check[1])
                checks[identifier] = check
    changed = previous.items() ^ checks.items()
    renamed = set()
    for item, agreed in named:
        if _keep_opinion(db, item, state, agreed):
            renamed.add(item["fieldAssignment"]["key"])
            operation_trends.record(db, item)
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
    return saved[0] if saved else "off"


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
    row = db.execute("select body from mes.decisions where id=?", (identifier,)).fetchone()
    if not row:
        return False
    item = json.loads(row[0])
    if item.get("fieldAssignment") and update(db, item, state):
        item["fieldReviewPolicy"] = field_evidence.current_controls(
            item["fieldAssignment"]["config"], state, stream=drift_watch.ANY_INPUT)
        field_evidence.refresh(db, item, item, reviewed_at=opinion["at"])
        operation_trends.record(db, item)
        return True
    return False


def ensure_current(db, project, state):
    # A read may have started before an agreement. Never roll a newer cache
    # back to an earlier generation supplied by that request.
    if _cached(db) != _version(state):
        with store.project_lock(project):
            if (store.v2_dir(project) / "catalog.sqlite").is_file():
                state = store.metadata(project)[0]
            sync(db, state)


@contextmanager
def transaction(project, check=None):
    """Keep the project lock across the catalog commit and the corresponding recount."""
    from . import decision_records

    with store.project_lock(project):
        with store.transaction(project) as state:
            previous = _version(state)
            yield state
            opinion = None
            if check and check.action in ("agree", "disagree", "decide") and check.item.startswith("second/inspection/"):
                opinion = state["reviewResults"][check.item]
                state["inspectionReviewRevision"] = uuid4().hex
        directory = store.v2_dir(project)
        if previous != _version(state) and (directory / decision_records.FILE).is_file():
            with decision_records.connection(directory) as db:
                sync(db, state, previous=previous, opinion=opinion)
