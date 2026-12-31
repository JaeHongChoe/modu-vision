"""The decision ledger as the evaluation sheet reads it (evaluation_sheets.py): what a person said about each record,
whether the model alone would pass it under the criterion now in force, and which records show one part.

The period a sheet is made for plays no part here. Everything in this module is worked out over the whole ledger first;
the period then only chooses what is counted as new evidence.
"""
from __future__ import annotations

import json
import logging
from datetime import datetime, timezone

from . import (
    decision_records, field_evidence, field_links, history_entries, inspection_region, opinions, pass_stops, record_recovery,
    store, stored_values, verdicts,
)

REVIEW, PASS = ("재검", "REVIEW"), ("합격", "OK")
PAGE = 500
"""Records read by one statement. A longer read would keep the line from writing its next answer meanwhile."""


CHANGE_LIMIT = 500_000
"""Bounded journal. Each insert retires at most one old key, never a bulk purge."""


def track_sheet_inputs(db):
    """A record, a picture/name that can change a different answer, or an entire inspection.
    A null key marks a shared question (for instance the model stop), compared by answer.
    Delivery receipts and derived lookup indexes are deliberately absent.
    """
    if db.execute("select 1 from mes.sqlite_master where name='sheet_changed_decisions_insert'").fetchone():
        return
    keys = {
        "decisions": "{r}.id,null,null,null",
        "photo_decisions": "{r}.run||'-'||{r}.pid,{r}.pixels,{r}.name,null",
        "photo_disputes": ("{r}.run||'-'||{r}.pid,"
                           "(select pixels from photo_decisions where run={r}.run and pid={r}.pid),"
                           "(select name from photo_decisions where run={r}.run and pid={r}.pid),null"),
        "photo_copies": "{r}.run||'-'||{r}.pid,null,null,null",
        "line_words": "{r}.id,case when {r}.word is not null then {r}.pixels end,null,null",
        "line_copies": "{r}.id,null,null,null",
        "deleted_words": "{r}.run||'-'||{r}.pid,{r}.pixels,null,null",
        "carry_pending": "{r}.run||'-'||{r}.pid,null,null,null",
        "unread_runs": "null,null,null,{r}.run",
        "unlinked_words": "{r}.id,null,null,null",
        "damaged_decisions": "{r}.id,null,null,null",
        "field_summary": "null,null,null,null",
        "field_checks": "{r}.check_id,null,null,null",
        "restored_records": "{r}.id,null,null,null",
    }
    # Publish the entire trigger set atomically, before pinning the first
    # cursor. No migration of the existing lookup rows is needed.
    with db:
        db.execute("begin immediate")
        for table, fields in keys.items():
            for event, images in (("insert", ("new",)), ("update", ("old", "new")), ("delete", ("old",))):
                steps = "".join(f"""
                    insert into sheet_changes(id,pixels,name,run) values({fields.format(r=image)});
                    delete from sheet_changes where seq=last_insert_rowid()-{CHANGE_LIMIT};""" for image in images)
                db.execute(f"""create trigger if not exists mes.sheet_changed_{table}_{event} after {event} on {table}
                    begin {steps} end""")


def sheet_revision(db):
    return db.execute("select coalesce(max(seq),0) from mes.sheet_changes").fetchone()[0]


def criterion_of(facts, model_created=None):
    """The part of a recorded policy that decides verdicts. Approvals, holds and evidence are not part of it."""
    if not isinstance(facts, dict) or "reviewThreshold" not in facts:
        return None
    region = facts.get("inspectionRegion") or {}
    return dict(passThreshold=facts.get("reviewThreshold"), rejectThreshold=facts.get("defectThreshold"),
                normalLabel=facts.get("normalLabel"),
                region=region.get("digest") or inspection_region.digest_of(None),
                enhancement=facts.get("enhancement"), modelCreatedAt=facts.get("modelCreatedAt") or model_created)


def instant(value):
    from .operation_trends import decision_time_utc
    try:
        return decision_time_utc(value)
    except (TypeError, ValueError, AttributeError, OverflowError):
        return None


KEPT = ("decisionId", "source", "trial", "runId", "rowId", "photoHash", "name", "partId", "verdict", "initialVerdict",
        "reasons", "initialReasons", "modelVerdict", "modelWouldPass", "wouldPass", "capture", "score", "prediction",
        "fieldAssignment", "fieldScoreValid", "normalRevision")
"""What a sheet keeps of a record, as it is stored. ``verdict`` is the stored word; the current one is ``now``."""
LINKS = ("decisionId", "photoHash", "partId", "fieldAssignment", "name", "runId", "pixels", "photoPixels", "humanVerdict", "verdict")
LARGE = "'$.regions','$.inputStats','$.alignment','$.upright'"
"""Not read with a record: they say nothing about its verdict, and there can be thousands of areas on a photo."""

NAMELESS = "unknown"
"""The model of a record that was damaged and written again without it (``record_recovery.placeholder``). It may be any
model's, so it is this one's too."""
ODD = (*decision_records.ODD, ArithmeticError, OSError, RecursionError)
"""What a record of another form raises while it is read."""
_told = set()   # the records named in the log already

_READ = f"""select at, id, case when at is null or {record_recovery.UNREADABLE} then null
        when {stored_values.NO_MODEL} then null
        else json_extract(body,'$.modelId') in (:model,'{NAMELESS}') end,
    case when at is null or {record_recovery.UNREADABLE} then body
         when {stored_values.NO_MODEL} or json_extract(body,'$.modelId') in (:model,'{NAMELESS}') then json_remove(body,{LARGE},'$.policy')
         else json_extract(body,{",".join(f"'$.{name}'" for name in LINKS)}) end,
    case when json_valid(body) then case when json_extract(body,'$.modelId') in (:model,'{NAMELESS}')
         then json_quote(json_extract(body,'$.policy')) end end
    from mes.decisions where (at,id)>(:at,:id) and (at,id)<=(:end,:top) order by at, id limit :size"""


def _pages(db, model):
    # NULL never compares greater than the cursor. Use the same time index for
    # this separate question, without coalescing the key on every ordinary page.
    cursor = None
    while True:
        condition = " and id>?" if cursor is not None else ""
        rows = db.execute(f"select at,id,null,body,null from mes.decisions where at is null{condition} order by id limit ?",
                          (cursor, PAGE) if cursor is not None else (PAGE,)).fetchall()
        yield from rows
        if len(rows) < PAGE:
            break
        cursor = rows[-1][1]
    # A busy line can append faster than a page is processed. The change
    # journal covers everything beyond this fixed end, including backfills.
    last = db.execute("select at,id from mes.decisions where at is not null order by at desc,id desc limit 1").fetchone()
    if not last:
        return
    at = did = ""
    while True:
        rows = db.execute(_READ, dict(model=model, at=at, id=did, size=PAGE, end=last[0], top=last[1])).fetchall()
        yield from rows
        if len(rows) < PAGE:
            return
        at, did = rows[-1][:2]


def read_records(db, project, state, model, links=None, unread=None, criterion=None, sink=None, progress=None,
                 capture=None, identifiers=None):
    """Every ledger record of the model, without pictures, areas or input statistics, in arrival order. ``links``
    receives what joins the records of other models to a part or a picture. Those are no evidence; they only join.
    ``unread`` receives the records nobody can read as one, by name: each could be a missed defect of this model.

    Beside what the record stores (``KEPT``) each one says what is true of it now: ``now`` (the current verdict, as every
    list shows it), ``held`` (why its pass is none now, ``pass_stops``), ``person`` (the person's verdict it shows) and
    what people say about the part (``state``, ``found``, ``fell``)."""
    from . import carried
    # The optional shortlist materialises the entire set of pictures. For a large
    # ledger ask the same authoritative check directly, using its picture indexes.
    many = sink is not None and any(
        db.execute(f"select 1 from mes.{table} limit 1 offset 4096").fetchone()
        for table in ("line_words", "photo_decisions", "deleted_words"))
    # A replay must see new objections, without rebuilding the shortlist
    # for the whole ledger inside the short last transaction.
    possible = None if many or identifiers is not None else carried.objection_candidates(db, state)
    regions = regions_of(db)
    stops, modes, directory, rows = pass_stops.Stops(project, state, db), {}, store.v2_dir(project), []
    policy = stored_values.repeated_policies()
    if identifiers is None:
        source = _pages(db, model)
    else:
        select = _READ.partition("where (at,id)")[0] + "where id in (select value from json_each(:ids))"
        source = db.execute(select, dict(model=model, ids=json.dumps(identifiers))).fetchall()

    count = 0
    for at, did, own, raw, policy_text in source:
        count += 1
        if count % PAGE == 0 and progress:
            progress(count)
        if capture is not None:
            if (count - 1) % PAGE == 0:
                stops, modes = capture.page(state, db), {}
            stops.pictures.clear()
            stops.names.clear()
        elif sink is not None and (count - 1) % PAGE == 0:
            stops, modes = pass_stops.Stops(project, state, db), {}

        record = None
        try:
            if own is None:
                # SQLite calls a text with NaN no JSON; Python wrote it and reads it.
                record = record_recovery.readable(raw)
                if at is None or not record or not stored_values.named(record):
                    raise ValueError("Unknown ledger time or model")
                own = record["modelId"] in (model, NAMELESS)
            if not own:
                record = record if record is not None else dict(zip(LINKS, json.loads(raw), strict=True))
                item = _link(did, record)
                _usable(item)
                if capture is not None:
                    capture.put(at, did, "link", item, record, stops, regions)
                elif links is not None:
                    links.append(item)
                continue
            if record is None:
                record = json.loads(raw)
                record["policy"] = policy(policy_text)
            item = _read_one(did, record, state, stops, modes, directory)
            # Another hold can precede this one. Ask the door directly, even for a review
            # outside the period. Only a candidate under today's criterion becomes a risk.
            if item["state"] in OPEN and not item["found"] and not item["fell"]:
                answer = passes_now(project["task"], item, criterion, regions) if criterion else None
                if criterion is None or _candidate(item, answer):
                    if possible is None or possible(record) or (capture is not None and record["source"] != "api"):
                        item["fell"] = stops.rejected(record, picture_only=True)
                    elif capture is not None:
                        # No objection yet. Preserve the line's indexed identity
                        # for a later one, even if the body predates pixel keys.
                        seen = db.execute("select pixels from mes.line_words where id=?", (did,)).fetchone()
                        stops.pictures.update(seen or ())
            _usable(item)
        except ODD:
            if unread is None and capture is None:
                raise
            if did not in _told and len(_told) < decision_records.NAMED:
                _told.add(did)
                logging.warning("The decision record %s cannot be read; every evaluation sheet of the project holds", did,
                                exc_info=True)
            entry = _named(did, at, record)
            if capture is not None:
                capture.put(at, did, "unread", entry, {}, stops, regions)
            else:
                unread.append(entry)
            continue
        if capture is not None:
            capture.put(at, did, "row", item, record, stops, regions)
        elif sink is None:
            rows.append(item)
        else:
            sink(item, regions)
    if progress:
        progress(count)
    return rows


def _assignment(record):
    # Never treat a damaged assignment as an absent one: it might connect parts or name a miss.
    assignment = field_evidence.assigned(record)
    if record.get("fieldAssignment") is not None and not field_evidence.complete(assignment):
        raise ValueError("The sample assignment of the record cannot be interpreted")
    return assignment


def _link(did, record):
    return dict(decisionId=did, photoHash=record.get("photoHash"), partId=record.get("partId"),
                fieldAssignment=_assignment(record))


def _named(did, at, record):
    """What can still be said about a record that cannot be read."""
    known = {name: value for name in ("name", "partId", "runId") if isinstance(value := (record or {}).get(name), str)}
    moment = instant(at)
    return dict(kind="unreadable", name=known.get("name") or did, partId=known.get("partId"),
                time=moment.isoformat() if moment else None, decisionId=did, runId=known.get("runId"), rowId=None)


def _usable(item):
    """Ask everything a sheet will ask of this record alone, so that a record of another form shows here, by its name,
    and not in the middle of the count."""
    from .operation_trends import initial_verdict
    assignment = item.get("fieldAssignment") or {}
    hash((item["photoHash"], *group_of(item), *field_links.named(assignment)))
    if "verdict" in item:
        judged(item), recorded_pass(item), hash(initial_verdict(item))


def arrival(record, moment):
    received = record.get("receivedAt")
    # A photo handed over before the criterion was fixed is not a later one, whenever it was judged.
    return moment if type(received) not in (int, float) or received <= 0 else min(
        moment, datetime.fromtimestamp(received, timezone.utc))


def index_choice(db, identifier, raw):
    """Share the trend lookup's write, invalidation and background fill. A NULL arrival cannot
    contribute to an early refusal. Even a trial or a skip can move the criterion forward."""
    try:
        if not raw or not stored_values.named(raw) or not (moment := instant(raw.get("time"))):
            raise ValueError
        record = stored_values.record({k: v for k, v in raw.items()
                                       if k not in ("regions", "inputStats", "alignment", "upright")})
        if stored_values.marks(record):
            raise ValueError
        _assignment(record)
        _usable({key: record.get(key) for key in KEPT})
        criterion = criterion_of(record.get("policy"))
        arrived = None
        if (record.get("source") in ("api", "run", "watch") and not record.get("trial")
                and record["verdict"] != "건너뜀" and not damaged(record)
                and isinstance(record.get("overrideHistory") or [], list)
                and isinstance(record.get("carriedDecision") or {}, dict)):
            arrived = arrival(record, moment).isoformat()
        model = record["modelId"]
        model.encode()
        key = json.dumps(criterion, sort_keys=True) if criterion is not None else None
        values = model, moment.isoformat(), arrived, key, record.get("normalRevision")
    except ODD:
        db.execute("delete from mes.sheet_choices where id=?", (identifier,))
    else:
        db.execute("insert or replace into mes.sheet_choices values(?,?,?,?,?,?)", (identifier, *values))


def _read_one(did, record, state, stops, modes, directory):
    record = stored_values.record(record)
    if stored_values.marks(record):
        raise ValueError("The record cannot support this evaluation")
    assignment = _assignment(record)
    item = {name: record.get(name) for name in KEPT}
    if record.get("rejectSample") and item.get("modelVerdict") == "REVIEW":
        item["modelVerdict"] = "NG"
    item["decisionId"] = did
    item["criterion"] = criterion_of(record.get("policy"))
    item["moment"] = instant(record.get("time"))
    if item["moment"] is None:
        raise ValueError("The record has no time")
    item["arrived"] = arrival(record, item["moment"])
    item["history"] = [e for e in record.get("overrideHistory") or [] if isinstance(e, dict)]
    said = opinions.reading(record, state)
    shown = stored_values.Read(record)
    if record.get("verdict") in PASS:
        decision_records.restore_sorting(shown, directory, modes)
    stop = stops.reason(shown, counting=True) if decision_records.pass_held(shown, state) is None else None
    decision_records.show_verdict(shown, state)
    item.update(now=pass_stops.current(shown.get("verdict"), stop), held=stop)
    word = shown.get("humanVerdict") or (shown.get("carriedDecision") or {}).get("decision")
    item["person"] = word if word in ("OK", "NG") else None
    current = dict(shown, verdict=item["now"])
    item["state"] = verdict_state(current, state, said)
    # Opinions and misses survive a hold. Only affirmative evidence asks for a legible
    # record and, on a sampled photo, the field count's own reading of that decision.
    # A line has its own history format, read by opinions and pass_held via verdicts.line.
    item["barred"] = (verdicts.capture_unproven(record) if record["source"] == "api"
                      else not decision_records.legible(record))
    unsupported = record.get("humanVerdict") == "OK" and not history_entries.supports_good(record)
    if unsupported:
        item["barred"] = True
        if item["state"] == "OK":
            item["state"] = "pending"
    if assignment:
        evidence = field_evidence.word(dict(record, unsupportedGood=unsupported, needsSecondCheck=decision_records.needs_second_check(record, state)))
        item["barred"] |= (not evidence["counts"] or evidence["barred"] or evidence["excluded"]
                           or item["state"] == "OK" and not evidence["good"])
    if damaged(item) and item["state"] in OPEN:
        raise ValueError("The record was damaged and nobody has decided it again")
    rejected = item["person"] == "NG" and item["state"] != "closed"
    item["rejected"] = rejected
    item["found"] = rejected or item["state"] != "closed" and said.defect_counts
    item["fell"] = item["state"] in OPEN and not item["found"] and ever_against(record, state)
    return item


# ---------------------------------------------------------------- what a person said

OPEN = ("none", "pending", "disputed")
"""States in which somebody has still to answer."""


def verdict_state(record, state, said):
    """What people's answers amount to on this very record. ``record``: the record as it is shown now
    (``decision_records.show_verdict``, ``pass_stops``); ``said``: people's opinions (``opinions.reading``).

    * ``OK``, ``NG``: complete, and nobody speaks against it. A confirmed good part and a caught defect are favourable,
      so each is asked of ``opinions`` as such.
    * ``none``: no person's verdict stands. ``pending``: one was given, and the record still waits for a person.
    * ``disputed``: people disagree and a manager has still to settle it. ``settled``: a manager did, and somebody's
      other opinion stands: the verdict holds, and it is no favourable evidence.
    * ``carried``: a verdict taken over from another record, or a good that may be one.
    * ``unproven``: a person said good of a photo that is not proven to show its part. Nobody can answer it better.
    * ``closed``: a photo without a result that was closed as rejected."""
    history = record.get("overrideHistory") or []
    human = record.get("humanVerdict") or (record.get("carriedDecision") or {}).get("decision")
    good = any(opinion.opinion == "OK" and opinion.stated for opinion in said.opinions)
    if history and isinstance(history[-1], dict) and history[-1].get("closureReason"):
        return "closed"
    if human not in ("OK", "NG"):
        if verdicts.capture_unproven(record) and good and not said.defect_counts:
            return "unproven"
        if not verdicts.rejected_first(record):
            return "none"
        # The part went to the reject side and stays a reject; nothing on this record waits for anybody.
        human = "OK" if good else None
        if human is None:
            return "none"
    elif record.get("verdict") in REVIEW or record.get("secondCheck") not in (None, "agreed"):
        return "pending"
    elif record.get("decisionSourceRun") is not None or record.get("carriedDecision") is not None or not history:
        return "carried"
    # The one function that says whether a second person is still missing.
    elif decision_records.needs_second_check(record, state):
        return "pending"
    if said.undisputed_good if human == "OK" else said.undisputed_defect:
        return human
    if said.can_be_settled:
        return "disputed" if said.to_settle else "settled"
    return "carried"


def ever_against(record, state):
    """Did anybody hold a defect opinion or dispute a decision at any moment of this history, taken back since or not?
    Asked of a record whose outcome is open. It is no opinion of anybody now; it only keeps a sheet from passing over
    a photo that somebody once refused."""
    def against(**until):
        said = opinions.reading(dict(record, **until), state)
        return said.defect_counts or bool(said.disputes)

    history, answers = record.get("overrideHistory") or [], record.get("regionHistory") or []
    return (any(against(overrideHistory=history[:end], regionHistory=[]) for end in range(1, len(history) + 1))
            or any(against(regionHistory=answers[:end]) for end in range(1, len(answers) + 1)))


# ---------------------------------------------------------------- what the model alone would do now

def damaged(item):
    """Does the record stand in the place of one that could not be read (``record_recovery``)? What the model had said
    is not known."""
    return record_recovery.DAMAGED in (item.get("initialReasons") or [])


def judged(item):
    """Whether the model gave this photo a usable result (a time-out or an unreadable photo has none)."""
    from .anomaly import CAPTURE_FAULT
    if any(CAPTURE_FAULT in stored_values.reason_codes(item.get(key)) for key in ("reasons", "initialReasons")):
        return False  # the score describes a failed capture, not the part
    if item.get("modelVerdict") in ("OK", "NG") or item.get("modelWouldPass") is True:
        return True
    if item.get("fieldScoreValid") is True or "photoScore" in (item.get("fieldAssignment") or {}):
        # Areas were measured; a segmentation record has no score of the whole photo. An assignment is made only from a
        # valid result. A withdrawn one keeps the key without a value: its photo ends ``undetermined``, which holds.
        return True
    score = item.get("score")
    return type(score) in (int, float) and 0 <= score <= 1


def recorded_pass(item):
    """Whether the model alone judged the photo good when it was inspected, whatever held its pass afterwards.
    None when the record cannot tell."""
    from .field_evidence import model_passed
    if damaged(item):
        return None
    if (item.get("fieldAssignment") or {}).get("wouldPass") is True or item.get("wouldPass") is True:
        return True  # a line record keeps the model's own answer here; its flag is set after the pass was held
    return model_passed(item)


def pass_again(task, item, criterion, regions):
    """``field_evidence.model_answer``, the function the automatic-pass gate asks, over the stored figures of the record
    and the cut-offs of ``criterion``. None when the figures cannot answer it."""
    from . import inspection
    spec = dict(task=task, policy=dict(reviewThreshold=criterion["passThreshold"], normalLabel=criterion["normalLabel"],
                                       automaticPassSuspended=True))
    if task in ("detection", "segmentation"):
        if not isinstance(regions, list):
            return None
        result = dict(boxes=regions, regions=regions)
    else:
        result = dict(verdict="REVIEW", score=item.get("score"), confidence=item.get("score"))
        if task == "classification":
            result["prediction"] = item.get("prediction")
    try:
        if task not in ("detection", "segmentation") and inspection.defect_score(result, spec) is None:
            return None
        return field_evidence.model_answer(result, spec)
    except ODD:
        return None


def passes_now(task, item, criterion, regions=None):
    """Would the model with the criterion now in force pass this photo alone? None: the record cannot answer it.
    ``regions`` reads the stored areas of the record (only where the task needs them)."""
    recorded = recorded_pass(item)
    if damaged(item):
        return None
    if (item.get("fieldAssignment") or {}).get("withdrawn"):
        return True if recorded and item["criterion"] == criterion else None
    if not judged(item):
        return False
    before = item["criterion"]
    if before == criterion:
        if recorded is True or item.get("modelVerdict") == "NG":
            return recorded is True
    elif before is None or any(before[k] != criterion[k] for k in ("region", "enhancement", "modelCreatedAt")):
        return None  # another picture or another model was judged; its figures say nothing about this criterion
    needed = task in ("detection", "segmentation")
    again = pass_again(task, item, criterion, regions(item) if needed and regions else None)
    return recorded if again is None and before == criterion else again


def regions_of(db):
    def read(item):
        row = db.execute("select body from mes.decisions where id=?", (item["decisionId"],)).fetchone()
        return (record_recovery.readable(row[0]) or {}).get("regions") if row else None
    return read


def _candidate(item, answer, *, caught=False):
    """An unknown answer keeps a former candidate until the picture is caught under today's criterion."""
    if answer is None and not caught:
        return item["wasCandidate"] if "wasCandidate" in item else recorded_pass(item) is True
    return answer is True


def mark_risks(task, records, criterion, picture, regions):
    """Set what each record says about the model now, over the whole ledger (``found`` and ``fell`` come from
    ``read_records``):

    * ``pass``: the model alone would pass it. Worked out for every photo someone rejected; elsewhere as recorded.
    * ``miss``: a defect opinion about it counts and the model would pass it now, also when one other person settled it as
      good. A record that its figures cannot answer stays a miss when it was a pass candidate, until the same picture is
      judged and not passed under this criterion.
    * ``risk``: an open candidate with its own earlier refusal or a standing objection on another record.
    * ``unanswered``: a rejected photo whose figures cannot say whether it would pass now. It is no catch."""
    for item in records:
        item["pass"] = (passes_now(task, item, criterion, regions) if item["found"] or item["fell"]
                        else recorded_pass(item))
    caught = {picture(item) for item in records if item.get("photoHash") and item["criterion"] == criterion
              and judged(item) and item["pass"] is False}
    for item in records:
        mark_one(item, picture, caught)


def mark_one(item, picture, caught):
    caught_now = item["pass"] is None and picture(item) in caught
    candidate = _candidate(item, item["pass"], caught=caught_now)
    item["miss"] = item["found"] and candidate
    item["risk"] = item["fell"] and candidate
    item["unanswered"] = item["rejected"] and item["pass"] is None and not caught_now and not candidate


# ---------------------------------------------------------------- which records show one part

def group_of(item):
    assignment = item.get("fieldAssignment") or {}
    return [value for value in (item.get("partId"), assignment.get("group")) if value]


def numbered(item):
    """Whether the record names the part it shows: a part number, or the folder or bundle an inspection was sent as.
    A line photo with only a bundle number stays uncertain, as it does for automatic pass (``approximate``)."""
    assignment = item.get("fieldAssignment") or {}
    return bool(item.get("partId") or (assignment.get("group") and not assignment.get("approximate")))


def unit_lookup(records, picture, looks=True, mapping=dict, joined=()):
    """Look up the final unit of any item. One part number, folder or picture is one unit. With ``looks`` also
    records that look alike. Looking alike only takes evidence away: a photo that looks like a missed part is no proof
    of a miss, so what is known about a part is asked without it. ``joined``: the bundles that the ledger says are one,
    in pairs (``field_links.pairs``); a record names only some of them."""
    parents = mapping()

    def root(tag):
        # Roots need no entry. A single picture can be its own root in both maps.
        while (parent := parents.get(tag)) is not None:
            if (grand := parents.get(parent)) is None:
                return parent
            parents[tag] = grand
            tag = grand
        return tag

    for item in records:
        assignment = item.get("fieldAssignment") or {}
        tags = [("number", value) for value in group_of(item)]
        if looks:
            tags.extend(("bundle", value) for value in field_links.named(assignment))
        if tags:
            owner = root(("picture", picture(item)))
            for tag in tags:
                other = root(tag)
                if other != owner:
                    parents[other] = owner
    for bundle, higher in joined if looks else ():
        one, other = root(("bundle", bundle)), root(("bundle", higher))
        if one != other:
            parents[one] = other
    return lambda item: root(("picture", picture(item)))


def units_of(records, picture, looks=True):
    records = list(records)
    lookup = unit_lookup(records, picture, looks)
    return {item["decisionId"]: lookup(item) for item in records}
