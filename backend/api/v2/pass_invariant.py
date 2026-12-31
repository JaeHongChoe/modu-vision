"""Server invariant on a pass verdict, applied at the moment a result is finalized (folder, live and line inspection)
for every task type, whether or not the result carries a field assignment.

1. A result whose reason is ``miss_bound_exceeded`` never carries OK, in any model type and whatever authority is
   stored with it. The reason says the miss rate is not shown to be within the target; only a new evaluation (or
   verified field evidence) that meets the bound changes that.
2. No manager exception, release or unverified starting mode passes a photo in any model type (exception_policy).
   A result that claims one of them, by its pass authority or by the rule recorded with it, is held for a person.
3. A result whose reason names a failure (the photo was not scored, or a step after scoring failed before the
   answer was recorded) never carries OK. It goes to a person with that reason.
4. While ``release_gate.automatic_pass()`` is closed, no result carries OK on the model's word alone, in any model
   type and with any evidence. This is asked last: a failure keeps its own reason.

The rule that decides a pass is one function, ``designation.pass_criterion``, which never returns a release. This
module is the second, independent check on the finished result.
"""
from backend import release_gate

RELEASES = ("manager_release", "unverified_pass")
RELEASE_RULES = ("manager_exception", "legacy_allowance")
HELD = "pass_candidate_held"
# A pass candidate that waits for evidence. A detector that finds no box says it in words of its own.
LACKS_EVIDENCE = (HELD, "unverified_empty_detection")
FAILURES = ("processing_failed", "timeout", "inference_busy", "too_large", "unreadable", "no_verdict", "engine_error",
            "model_not_ready", "training_history_unavailable", "stored_unreadable")


def decide(task, *, verdict, reason, authority, rule=None):
    """Returns (verdict, reason, held) for a result that may carry OK; ``held`` is True when a pass candidate was
    just held (``heldModelGood``). A failure is refused with its own reason and is no held pass candidate."""
    if verdict != "OK":
        return verdict, reason, False
    if reason in FAILURES:
        return "REVIEW", reason, False
    if authority in RELEASES or rule in RELEASE_RULES or reason == "miss_bound_exceeded":
        return "REVIEW", HELD, True
    if not release_gate.automatic_pass():
        return "REVIEW", HELD, True
    return verdict, reason, False


def enforce(result, task):
    """English-verdict result of folder or live inspection."""
    authority = (result.get("fieldAssignment") or {}).get("passAuthority")
    rule = (result.get("passCriterion") or {}).get("rule")
    verdict, reason, held = decide(task, verdict=result.get("verdict"), reason=result.get("reason"),
                                   authority=authority, rule=rule)
    if verdict != result.get("verdict") or reason != result.get("reason"):
        result.update(verdict=verdict, reason=reason, **({"heldModelGood": True} if held else {}))
    return result


def enforce_line(item, task):
    """Korean-verdict item of line inference."""
    if item.get("verdict") != "합격":
        return item
    assignment = item.get("fieldAssignment")
    assignment = assignment if isinstance(assignment, dict) else {}   # (a stored one can be damaged)
    authority = assignment.get("passAuthority")
    rule = ((item.get("policy") or {}).get("passCriterion") or {}).get("rule")
    from .stored_values import reason_codes
    reasons = reason_codes(item.get("reasons")) or [None]
    verdict, reason, _ = decide(task, verdict="OK", reason=reasons[0], authority=authority, rule=rule)
    if verdict != "OK":
        item.update(verdict="재검", reasons=[reason])
        if assignment:
            assignment["automaticPass"] = False
    elif reason != reasons[0]:
        item["reasons"] = [reason] if reason else []
    return item
