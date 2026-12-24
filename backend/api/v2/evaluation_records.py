"""The decision ledger as the evaluation sheet reads it (evaluation_sheets.py): what a person said about each record,
whether the model alone would pass it under the criterion now in force, and which records show one part.

The period a sheet is made for plays no part here. Everything in this module is worked out over the whole ledger first;
the period then only chooses what is counted as new evidence.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone

from . import decision_records, field_evidence, history_entries, inspection_region
from .errors import ApiV2Error

REVIEW = ("재검", "REVIEW")
PAGE = 500
"""Records read by one statement. A longer read would keep the line from writing its next answer meanwhile."""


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


FIELDS = ("decisionId", "time", "receivedAt", "source", "trial", "runId", "rowId", "photoHash", "name", "partId", "verdict",
          "initialVerdict", "reasons", "initialReasons", "modelVerdict", "modelWouldPass", "wouldPass", "capture", "score",
          "prediction", "humanVerdict", "overrideHistory", "decisionSourceRun", "carriedDecision", "lineSecondCheck",
          "fieldAssignment", "sorting", "fieldScoreValid", "normalRevision", "policy.reviewThreshold",
          "policy.defectThreshold", "policy.normalLabel", "policy.inspectionRegion.digest", "policy.enhancement",
          "policy.modelCreatedAt")
LINKS = ("decisionId", "photoHash", "partId", "fieldAssignment.bundle", "fieldAssignment.linkedBundles",
         "fieldAssignment.group")


def _paths(names):
    return ",".join(f"'$.{name}'" for name in names)


_READ = f"""select at, id, json_extract(body,'$.modelId')=:model,
    case when json_extract(body,'$.modelId')=:model then json_extract(body,{_paths(FIELDS)})
         else json_extract(body,{_paths(LINKS)}) end,
    json_type(body,'$.policy.reviewThreshold') is not null,
    case when json_extract(body,'$.modelId')=:model then {history_entries.UNSUPPORTED_GOOD} end
    from mes.decisions where (at,id)>(:at,:id) order by at, id limit {PAGE}"""


def _pages(db, model):
    at = did = ""
    while True:
        rows = db.execute(_READ, dict(model=model, at=at, id=did)).fetchall()
        yield from (row[2:] for row in rows)
        if len(rows) < PAGE:
            return
        at, did = rows[-1][:2]


def read_records(db, model, links=None):
    """Every ledger record of the model, without pictures, regions or input statistics, in arrival order. ``links``
    receives what joins the records of other models to a part or a picture. Those are no evidence; they only join."""
    rows = []
    for own, raw, has_policy, unsupported in _pages(db, model):
        if not own:
            if links is not None:
                did, digest, part, bundle, linked, group = json.loads(raw)
                links.append(dict(decisionId=did, photoHash=digest, partId=part, fieldAssignment=dict(
                    bundle=bundle, linkedBundles=linked or [], group=group)))
            continue
        item = dict(zip(FIELDS, json.loads(raw)))
        policy_facts = {name[7:]: item.pop(name) for name in FIELDS if name.startswith("policy.")}
        policy_facts["inspectionRegion"] = {"digest": policy_facts.pop("inspectionRegion.digest")}
        item["criterion"] = criterion_of(policy_facts) if has_policy else None
        item["moment"] = instant(item["time"])
        if item["moment"] is None:
            raise ApiV2Error(409, "decision_summary_unavailable",
                             "시각을 확인할 수 없는 판정 기록이 있어 평가표를 만들 수 없습니다.")
        received = item["receivedAt"]
        # A photo handed over before the criterion was fixed is not a later one, whenever it was judged.
        item["arrived"] = item["moment"] if type(received) not in (int, float) or received <= 0 else min(
            item["moment"], datetime.fromtimestamp(received, timezone.utc))
        history = [e for e in item.pop("overrideHistory") or [] if isinstance(e, dict)]
        if history and history[-1].get("decision") and (item["lineSecondCheck"] or {}).get("state") == "pending":
            # The first person's pass waits for the second one, who may not learn of it from any figure: the record
            # reads exactly as one that nobody decided.
            history.pop()
        item["history"], item["unsupportedGood"] = history, bool(unsupported)
        rows.append(item)
    return rows


# ---------------------------------------------------------------- what a person said

def person_said(item):
    """The person's verdict the record shows, its own or repeated from an identical photo."""
    word = item.get("humanVerdict") or (item.get("carriedDecision") or {}).get("decision")
    return word if word in ("OK", "NG") else None


def verdict_state(item, state):
    """``OK`` or ``NG`` when a person's verdict on this very record is complete; otherwise what is missing."""
    history, human = item["history"], person_said(item)
    if history and history[-1].get("closureReason"):
        return "closed"
    if human is None:
        return "none"
    if item.get("verdict") in REVIEW:
        return "pending"
    if human == "OK" and item.get("unsupportedGood"):
        return "pending"  # its own history does not support the good (``history_entries.supports_good``): no evidence
    if item.get("source") == "api" and (item.get("lineSecondCheck") or {}).get("state") in ("pending", "disagreed"):
        return "pending"
    if item.get("decisionSourceRun") is not None or item.get("carriedDecision") is not None or not history:
        return "carried"
    # The one function that says whether a second person is still missing, asked for every record. It has no answer for
    # a line record yet, whose stored state is read above.
    if decision_records.needs_second_check(dict(item, overrideHistory=history), state):
        return "pending"
    return human


def reject_fell(history):
    """Whether somebody rejected the photo, or disagreed with a pass, in a history whose outcome is open."""
    last = None
    for event in history:
        kind = event.get("event")
        if event.get("decision") == "NG" or event.get("opinion") == "NG" or kind == "disagreement":
            return True
        if kind == "decision" and event.get("decision") is None:
            return True  # a second person's disagreement took the first decision of an inspection back
        if kind == "undo" and last and event.get("actor") not in (last, "server", None):
            return True
        last = event.get("actor") if event.get("decision") else last
    return False


NAMELESS = (None, "", "server", "process-token")
"""Actors that are no person: an installation without accounts records every action under one of these."""


def opinions_held(history):
    """{person: verdict} of the opinions their own author has not taken back.

    Good is only what a named person said in so many words. An undo or a dispute of a reject says nothing about the
    part, and neither does an action without an account, which cannot take a reject back either: nobody can tell that
    it was the same person. A defect counts from whoever reported it."""
    given, order = {}, []
    for event in history:
        actor, act = event.get("actor"), event.get("act") or {}
        opinion, kind = event.get("decision"), event.get("event")
        if kind == "disagreement" or (kind == "decision" and opinion is None):
            # A second person said otherwise about a decision that waited. Disputing a pass is a reject.
            opinion = event.get("opinion") or ("NG" if (act.get("verdict") or event.get("previous")) == "OK" else None)
        elif kind == "undo" or opinion is None:
            # Only one's own action is taken back. Pressed on another person's, it disputes that decision.
            if order and order[-1] == actor and actor not in NAMELESS and act.get("kind", "undo") == "undo":
                order.pop()
                given[actor].pop()
                # The record waits for a person again. An earlier reject of the same person stands, an earlier pass does
                # not come back.
                given[actor] = [None if said == "OK" else said for said in given[actor]]
            continue
        if opinion == "OK" and actor in NAMELESS:
            opinion = None
        # An action that says nothing keeps its place, so that taking it back does not take back what was said before.
        given.setdefault(actor, []).append(opinion)
        order.append(actor)
    held = {actor: [opinion for opinion in said if opinion] for actor, said in given.items()}
    return {actor: said[-1] for actor, said in held.items() if said}


def overruled(item, state):
    """Whether a pass stands over a reject opinion that somebody still holds, and fewer than two people said pass.
    One person's settlement does not turn a defect somebody found into a good part, and neither does a pass that its own
    record does not support."""
    if verdict_state(dict(item, unsupportedGood=False), state) != "OK":
        return False
    held = list(opinions_held(item["history"]).values())
    if "NG" not in held or held.count("OK") > 1:
        return False
    return decision_records.current_check(dict(item, overrideHistory=item["history"]), state) != "agreed"


# ---------------------------------------------------------------- what the model alone would do now

def judged(item):
    """Whether the model gave this photo a usable result (a time-out or an unreadable photo has none)."""
    from .anomaly import CAPTURE_FAULT
    if CAPTURE_FAULT in [*(item.get("reasons") or []), *(item.get("initialReasons") or [])]:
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
    from .operation_trends import would_pass
    if (item.get("fieldAssignment") or {}).get("wouldPass") is True or item.get("wouldPass") is True:
        return True  # a line record keeps the model's own answer here; its flag is set after the pass was held
    return would_pass(item)


def pass_again(task, item, criterion, regions):
    """``field_evidence.would_pass``, the function the automatic-pass gate asks, over the stored figures of the record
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
        if inspection.defect_score(result, spec) is None:
            return None
    try:
        return field_evidence.would_pass(result, spec)
    except (TypeError, ValueError, KeyError):
        return None


def passes_now(task, item, criterion, regions=None):
    """Would the model with the criterion now in force pass this photo alone? None: the record cannot answer it.
    ``regions`` reads the stored areas of the record (only where the task needs them)."""
    recorded = recorded_pass(item)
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
        row = db.execute("select json_extract(body,'$.regions') from mes.decisions where id=?",
                         (item["decisionId"],)).fetchone()
        try:
            return json.loads(row[0]) if row and row[0] else None
        except ValueError:
            return None
    return read


def mark_risks(task, records, criterion, state, picture, regions):
    """Set what each record says about the model now, over the whole ledger:

    * ``pass``: the model alone would pass it. Worked out for every photo someone rejected; elsewhere as recorded.
    * ``miss``: a person rejected it and the model would pass it now, also when one other person settled it as good
      (``overruled``). A record that its figures cannot answer stays a miss when it was a pass candidate, until the
      same picture is judged and not passed under this criterion.
    * ``risk``: a pass candidate that somebody rejected and that nobody has settled.
    * ``unanswered``: a rejected photo whose figures cannot say whether it would pass now. It is no catch."""
    for item in records:
        item["open"] = verdict_state(item, state) in ("none", "pending")
        item["rejected"] = person_said(item) == "NG" and verdict_state(item, state) != "closed"
        item["fell"] = item["open"] and not item["rejected"] and reject_fell(item["history"])
        item["found"] = item["rejected"] or overruled(item, state)
        item["pass"] = (passes_now(task, item, criterion, regions) if item["found"] or item["fell"]
                        else recorded_pass(item))
    caught = {picture(item) for item in records if item.get("photoHash") and item["criterion"] == criterion
              and judged(item) and item["pass"] is False}
    for item in records:
        unknown = item["pass"] is None and picture(item) not in caught
        candidate = item["pass"] is True or (unknown and recorded_pass(item) is True)
        item["miss"] = item["found"] and candidate
        item["risk"] = item["fell"] and candidate
        item["unanswered"] = item["rejected"] and unknown and not candidate


# ---------------------------------------------------------------- which records show one part

def group_of(item):
    assignment = item.get("fieldAssignment") or {}
    return [value for value in (item.get("partId"), assignment.get("group")) if value]


def numbered(item):
    """Whether the record names the part it shows: a part number, or the folder or bundle an inspection was sent as.
    A line photo with only a bundle number stays uncertain, as it does for automatic pass (``approximate``)."""
    assignment = item.get("fieldAssignment") or {}
    return bool(item.get("partId") or (assignment.get("group") and not assignment.get("approximate")))


def units_of(records, picture, looks=True):
    """{decisionId: unit}. Records of one part number or folder, or of one picture, are one unit; with ``looks`` also
    records that look alike. Looking alike only takes evidence away: a photo that looks like a missed part is no proof
    of a miss, so what is known about a part is asked without it."""
    parents = {}

    def root(tag):
        while parents[tag] != tag:
            parents[tag] = parents[parents[tag]]
            tag = parents[tag]
        return tag

    first = {}
    for item in records:
        assignment = item.get("fieldAssignment") or {}
        tags = [("picture", picture(item)), *(("number", value) for value in group_of(item)),
                *(("bundle", value) for value in (assignment.get("bundle"), *(assignment.get("linkedBundles") or []))
                  if looks and value)]
        for tag in tags:
            parents.setdefault(tag, tag)
            parents[root(tag)] = root(tags[0])
        first[item["decisionId"]] = tags[0]
    return {did: root(tag) for did, tag in first.items()}
