"""Read-only projections of stored JSON. Marks are attributes, never JSON keys.

A missing optional field belongs to an earlier writer. A present value of a
different kind is not permission. Never use these projections for a write.
"""
from functools import lru_cache
import json
import re

from . import pass_invariant, record_wait

UNREADABLE = "stored_unreadable"
MESSAGE = "저장한 기록의 일부를 읽을 수 없습니다. 부품을 다시 검사하거나 서버 관리자에게 백업 복원을 요청하십시오."
RULES = ("stored_evaluation", "manager_exception", "legacy_allowance", "held")
WORDS = ("OK", "NG", "REVIEW")
LABELS = ("합격", "불합격", "재검", "건너뜀", *WORDS)
VERDICTS = dict(zip(WORDS, LABELS))
PASS = (VERDICTS["OK"], "OK")


def verdict(word):
    """One meaning for both spellings, without rewriting the record or a sorting label."""
    return VERDICTS.get(word, word) if isinstance(word, str) else word


def verdict_sql(column="body"):
    """The same mapping for the index and its live tail. Only internal SQL identifiers here."""
    value = f"json_extract({column},'$.verdict')"
    cases = " ".join(f"when '{key}' then '{verdict(key)}'" for key in WORDS)
    return f"(case {value} {cases} else {value} end)"


MAX_TEXT = 4096


class Read(dict):
    """One fresh copy per read, including the paths below it that could not be read."""
    __slots__ = ("bad",)

    def __init__(self, raw):
        if isinstance(raw, dict):
            super().__init__(raw)
            self.bad = set() if type(raw) is dict else set(marks(raw))
        else:
            super().__init__()
            self.bad = {""}

    def wrong(self, key, default=None):
        self.bad.add(key)
        self[key] = default

    def fields(self, names, check, default=None):
        for key in names:
            value = self.get(key)
            if value is not None and not check(value):
                self.wrong(key, default)

    def child(self, key, read, *, required=False):
        if self.get(key) is None and not required:
            return
        part = read(self.get(key))
        if "" in part.bad:
            self.wrong(key)
        else:
            self[key] = part
            self.bad.update(f"{key}.{path}" for path in part.bad)


def marks(value):
    return getattr(value, "bad", ())


def _text(value):
    return isinstance(value, str) and 0 < len(value) <= MAX_TEXT


# Missing model names have existed in older releases. They cannot identify another
# model positively. Model-specific evidence must keep them on the unsafe side.
NO_MODEL = f"""(json_type(body,'$.modelId') is not 'text'
    or length(json_extract(body,'$.modelId')) not between 1 and {MAX_TEXT})"""


# The partial index covers only ambiguous assignments. Keep the ordinary exact
# model lookup on field_no_rule and the ordinary time range on decision_time.
UNASSIGNED = f"case when json_valid(body) then {NO_MODEL} else 0 end"


def named(record):
    return _text(record.get("modelId"))


def _boolean(value):
    return type(value) is bool


def _count(value):
    return type(value) is int and 0 <= value < 2**63


def _number(value):
    return type(value) in (float, int) and -1e100 < value < 1e100


def text(value):
    """A single stored text (a reason, an error), or None. What another kind of value said is not known."""
    return value if _text(value) else None


def sha256(value):
    """A stored digest of bytes, or None."""
    return value if isinstance(value, str) and re.fullmatch("[0-9a-f]{64}", value) else None


def count(value):
    return value if _count(value) else None


def moment(value):
    """A stored time that a clock and a calendar can have (until the year 9999), or None."""
    return value if type(value) in (float, int) and 0 <= value < 253402300800 else None


def _objects(value):
    return isinstance(value, list) and all(isinstance(item, dict) for item in value)


def _candidates(value):
    return _objects(value) and all(
        all(_count(part.get(k)) for k in ("x", "y", "width", "height", "area"))
        and _number(part.get("peakScore"))
        and (part.get("geometryScoreHash") is None or _text(part["geometryScoreHash"])) for part in value)


def _handled(value):
    return isinstance(value, dict) and all(_text(value.get(key)) for key in ("by", "at", "note"))


def _labels(value):
    return isinstance(value, list) and all(_text(item) for item in value)


def reason_codes(reasons):
    if isinstance(reasons, str):
        return [reasons] if _text(reasons) else []
    return [code for code in reasons if _text(code)] if isinstance(reasons, list) else []


def reason_sql(field="reasons", *, contains=None):
    """SQLite's json_each visits one scalar once. Exclude object members and nested arrays.
    Works on plain connections too, including the ones used to read an older installation."""
    path = f"'$.{field}'"
    codes = (f"from json_each(body,{path}) as codes where json_type(body,{path}) in ('text','array') "
             f"and codes.type='text' and length(codes.value) between 1 and {MAX_TEXT}")
    if contains:
        return f"exists (select 1 {codes} and codes.value in ({contains}))"
    return f"(select codes.value {codes} limit 1)"


def evaluation(raw):
    if isinstance(raw, Read):
        return raw
    facts = Read(raw)
    for key in ("defects", "missed"):
        if not _count(facts.get(key)):
            facts.wrong(key)
    facts.fields(("total", "overcalls", "misclassifiedDefects", "missedLocations", "selectionMissed", "heldOutDefects",
                  "units", "leftOut"), _count)
    facts.fields(("split",), _text)
    criterion = facts.get("criterion")
    if criterion is not None and (not isinstance(criterion, dict) or type(criterion.get("counted")) is not bool
                                  or not all(_number(criterion.get(key)) and 0 <= criterion[key] <= 1
                                             for key in ("measured", "inUse"))):
        facts.wrong("criterion")
    defects = facts.get("defects")
    if defects is not None:
        for key in ("missed", "misclassifiedDefects", "missedLocations", "units", "leftOut"):
            if (facts.get(key) or 0) > defects:
                facts.wrong(key)
        if facts.get("total") is not None and facts["total"] < defects:
            facts.wrong("total")
    return facts


def _criterion(raw):
    value = Read(raw)
    if value.get("rule") not in RULES:
        value.wrong("rule")
    value.fields(("minimumDefects", "ruleRevision", "regionRevision"), _count)
    value.fields(("reason", "exceptionReason"), _text)
    value.fields(("exceptionEnabled",), _boolean)
    if value.get("rule") == "manager_exception" and not value.get("reason"):
        value.wrong("reason")
    value.child("facts", evaluation)  # early stored_evaluation also wrote null
    return value


def pass_criterion(policy):
    raw = policy.get("passCriterion") if isinstance(policy, dict) else None
    if not isinstance(raw, dict):
        return None
    return raw if isinstance(raw, Read) else _criterion(raw)


def _override(raw):
    value = Read(raw)
    value.fields(("writtenReason", "reason", "actor", "modelId"), _text)
    value.fields(("enabled",), _boolean)
    if not (value.get("reason") or value.get("writtenReason")):
        value.bad.add("")
    return value


def _reentry(raw):
    value = Read(raw)
    value.fields(("caught", "missed", "confirmedGood", "additionalZeroMissDefectsNeeded"), _count)
    return value


def _config(raw):
    config = Read(raw)
    config.child("storedPassFacts", evaluation)
    config.fields(("driftHeld", "verified", "dense", "storedPassRegion"), _boolean)
    config.fields(("missRateTarget", "reviewThreshold"), _number)
    return config


def repeated_policies():
    """Read identical policy text once per query. Do not use the version as a key:
    two damaged records can still have the same policy version."""
    @lru_cache(maxsize=16)
    def read(text):
        return None if text is None or text == "null" else _policy(json.loads(text))
    return read


def _policy(raw):
    if isinstance(raw, Read):
        return raw
    value = Read(raw)
    value.child("passCriterion", _criterion)
    value.child("autoOkOverride", _override)
    value.fields(("automaticPassSuspended", "automaticRejectHeld", "verified", "regionHeld", "normalLabelRequired",
                  "directionEnabled", "explicit_roles"), _boolean)
    value.fields(("fieldReason", "noCutoffReason", "normalLabel", "normal_label", "modelCreatedAt", "cutoffRemedy"), _text)
    value.fields(("reviewThreshold", "review_threshold", "defectThreshold", "missRateTarget", "savedThreshold",
                  "fieldAuditPercent", "secondCheckPercent", "fieldPendingHours"), _number)
    value.fields(("normalRevision", "passRuleRevision"), _count)
    value.fields(("inspectionRegion", "calibrations", "enhancement"), lambda v: isinstance(v, dict))
    value.child("reentryEvidence", _reentry)
    value.child("fieldConfig", _config)
    value.fields(("labels", "normal_aliases"), _labels, [])
    if "labels" in value and value["labels"] is None:
        value.wrong("labels", [])
    if value.bad:
        value["automaticPassSuspended"] = True
        value["verified"] = None
    return value


def recipe(raw):
    if isinstance(raw, Read):
        return raw
    spec = Read(raw)
    spec.child("policy", _policy)
    if spec.get("policy") == {}:
        spec.bad.add("policy")
    spec.child("policyState", _policy, required="policyState" in spec)
    spec.fields(("classes",), _labels, [])
    if "classes" in spec and spec["classes"] is None:
        spec.wrong("classes", [])
    spec.fields(("trial", "holdCountRecorded"), _boolean, False)
    if "trial" in spec and spec["trial"] is None:
        spec.wrong("trial", False)
    spec.fields(("task", "createdAt", "folder", "displayName", "modelDisplayName"), _text)
    spec.fields(("watch",), lambda v: isinstance(v, dict))
    spec.setdefault("mode", "inspection")
    if spec["mode"] == "verdict":   # older name of a pass/fail inspection
        spec["mode"] = "inspection"
    if spec.get("mode") not in ("inspection", "sorting"):
        spec.wrong("mode", "inspection")
    spec.setdefault("modelId", "unknown")
    if not _text(spec.get("modelId")):
        spec.wrong("modelId", "unknown")
    return spec


def run_spec(db):
    return recipe(json.loads(record_wait.first(db, "select spec from run").fetchone()[0]))


def record(raw):
    if isinstance(raw, Read):
        return raw
    item = Read(raw)
    item.child("policy", _policy)
    item.fields(("passBasis", "alignment", "upright", "handled", "inputStats"), lambda v: isinstance(v, dict))
    item.fields(("approximatePart", "sorting", "trial", "modelWouldPass", "fieldScoreValid", "wouldPass"), _boolean)
    item.fields(("score", "defectScore"), _number)
    item.fields(("receivedAt",), lambda value: moment(value) is not None)
    item.fields(("normalRevision", "passRuleRevision", "regionRevision"), _count)
    item.fields(("prediction", "modelReason", "reasonBefore", "modelId", "modelVersion", "modelDisplayName", "policyVersion",
                 "photoHash", "runId", "partId", "publication", "discovery", "decisionSourceRun"), _text)
    item.fields(("regions", "regionDecisions"), _objects, [])
    for key in ("regions", "regionDecisions"):
        if key in item and item[key] is None:
            item[key] = []
    for key in ("name", "time", "decisionId", "project", "modelId"):
        if key in item and not _text(item[key]) and item.get("source") in ("api", "watch", "run"):
            if key == "modelId" and raw.get(key) is None and item.get("source") != "api":
                continue  # some earlier inspections have no model reference
            item.wrong(key, "기록 없음")
    item.fields(("modelVerdict",), lambda v: v in WORDS)
    if not item.get("sorting") and (item.get("source") == "api" or item.get("modelVerdict") in WORDS):
        item.fields(("humanVerdict",), lambda v: v in WORDS)
    else:
        item.fields(("humanVerdict",), _text)
    item.fields(("initialVerdict",), lambda v: v in LABELS or _sorted(v))
    word = item.get("verdict")
    if "verdict" not in item and not item.get("source"):
        item["verdict"] = "재검"  # a sample observation alone carries no verdict
    elif word not in LABELS and not _sorted(word):
        item.wrong("verdict", "재검")
    for key in ("reasons", "initialReasons"):
        if key not in item:
            continue
        reasons = item[key]
        codes = reason_codes(reasons)
        if not (_text(reasons) or isinstance(reasons, list) and len(reasons) == len(codes)):
            item.bad.add(key)
        item[key] = codes
    codes = item.setdefault("reasons", [])
    if word in ("합격", "OK") and not item.get("policy") and (item.get("policyVersion") or item.get("policy") == {}):
        # run_record has always stored {} and its actual digest for a
        # human decision on a photo inspected without an automatic policy.
        from .inspection_evidence import digest
        if not (item.get("source") in ("run", "watch") and item.get("humanVerdict") == "OK"
                and item.get("policy") == {} and item.get("policyVersion") == digest({})):
            item.bad.add("policy")
    if item.bad or word in ("합격", "OK") or "NG" in codes:
        # An inspected photo can have a later, sound human correction of
        # the model's reject. Only the first *line* answer is irreversible.
        earlier_reject = (item.get("initialVerdict") in ("불합격", "NG")
                          or "NG" in item.get("initialReasons", ()))
        reject = (word in ("불합격", "NG") or "NG" in codes
                  or item.bad and item.get("modelVerdict") == "NG"
                  or not item.get("sorting") and (item.get("humanVerdict") == "NG"
                      or earlier_reject and (item.bad or item.get("source") == "api")))
        failure = next((code for code in codes if code in pass_invariant.FAILURES), None)
        if reject:
            item["verdict"] = "불합격"
        elif item.bad or failure:
            item["verdict"] = "재검"
        if item.bad:
            item["reasons"] = [UNREADABLE] + [code for code in codes if code not in ("OK", UNREADABLE)]
            if item.get("humanVerdict") == "OK":
                item["humanVerdict"] = None
    return item


def bad_record(body):
    """For SQLite projections of the review queue. Do not send rejects to a pass queue."""
    from .record_recovery import readable
    raw = readable(body)
    if raw is None:
        return 0
    value = record(raw)
    return int(bool(value.bad) and value["verdict"] == "재검")


def _sorted(word):
    return _text(word) and word.startswith("분류 · ")


# Most photos only have a few of these fields. Visit the fields in the
# result once instead of probing for every other family on every CSV row.
_PHOTO_FIELDS = {
    **dict.fromkeys(("reason", "processingError", "prediction", "name", "modelId"), _text),
    **dict.fromkeys(("confidence", "score", "defectScore", "reviewThreshold", "failThreshold"), _number),
    **dict.fromkeys(("heldModelGood", "modelWouldPass"), _boolean),
    **dict.fromkeys(("boxes", "regions", "readings"), _objects),
    **dict.fromkeys(("inspectionRegion", "enhancement"), lambda v: isinstance(v, dict)),
    "receivedAt": lambda v: moment(v) is not None,
    "photoDigest": lambda v: sha256(v) is not None,   # ``inspection_evidence.DIGEST``
    "candidates": _candidates, "handled": _handled, "verdictAtThreshold": lambda v: v in WORDS,
}


def photo_text(text):
    """``photo`` of the text of a row. One that is no JSON (Z75) is a photo of which nothing can be read."""
    try:
        return photo(json.loads(text))
    except (ValueError, TypeError):
        return photo(None)


def unproven(result, spec):
    """Does an inspection that writes the digest of every judged photo hold this result without one (Z68)? A photo that could
    not be judged may have none: its bytes were never read."""
    if not spec.get("recordsPhotoDigests") or sha256(result.get("photoDigest")):   # ``inspection_evidence.RECORDS``
        return False
    from .inspection import failed
    return not failed(result)


def no_verdict(result, spec):
    return spec.get("mode") != "sorting" and result.get("verdict") is None


def unread(result, spec):
    """Is this stored result (``photo``) one that the pages of its inspection call unreadable (``apply_photo``)?"""
    return bool(marks(result) or unproven(result, spec) or no_verdict(result, spec))


def photo(raw):
    if isinstance(raw, Read):
        return raw
    result = Read(raw)
    if "photoDigest" in result and result["photoDigest"] is None:   # no version wrote the name without its value
        result.bad.add("photoDigest")
    for key, value in result.items():
        if value is not None and (check := _PHOTO_FIELDS.get(key)) and not check(value):
            result.wrong(key)
    # A result is never the source of the row identity or a human decision.
    for key in ("id", "decision", "reviewer", "reviewedAt"):
        if key in result:
            result.bad.add(key)
            del result[key]
    if "passCriterion" in result:
        result.child("passCriterion", _criterion)
    if result.get("name") is None:
        result.pop("name", None)   # the photo row itself still has its name
    result.setdefault("verdict", None)   # a sorting result says null: every reader asks for the name
    if result.get("verdict") not in WORDS and not (result.get("verdict") is None and result.get("prediction")):
        result.wrong("verdict", "REVIEW")
    if result.get("verdict") in ("OK", "NG"):
        # A word that this version does not know beside a verdict that would stand alone (Z67). On a re-check it changes nothing:
        # a person decides that photo, and the word can be one of a later version.
        from .decision_reasons import MESSAGES
        for key in ("reason", "processingError"):
            if result.get(key) is not None and result[key] not in MESSAGES:
                result.wrong(key)
    if result.get("reason") == "NG":
        result["verdict"] = "NG"
    elif result.get("verdict") == "OK" and result.get("reason") in pass_invariant.FAILURES:
        result["verdict"] = "REVIEW"
    if result.bad:
        reject = result.get("verdict") == "NG" or result.get("verdictAtThreshold") == "NG"
        result.update(verdict="NG" if reject else "REVIEW", reason=UNREADABLE)
    return result


def apply_photo(item, spec=None):
    """A readable rejection stands even when its context cannot be recovered."""
    if (marks(spec) or item.get("reason") == UNREADABLE or spec is not None and unproven(item, spec) or
            spec is not None and spec.get("mode") != "sorting" and item.get("verdict") is None):
        if item.get("decision") != "NG":
            item.update(decision=None, reviewer=None, reviewedAt=None)
        item.update(verdict="NG" if item.get("verdict") == "NG" else "REVIEW", reason=UNREADABLE)
    return item
