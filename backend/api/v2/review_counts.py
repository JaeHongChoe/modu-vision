"""The one place that counts re-checks and progress toward automatic pass. Read only: nothing here decides a verdict.

``재검`` is a verdict, not a number. Each number has its own name in the glossary (docs/manual/glossary.md and the
comment of web/src/messages.ts), and every screen, report and export reads it from here:

==========================  ===========================================  ==========================================
glossary entry              definition / denominator                     where
==========================  ===========================================  ==========================================
처음 재검                    sent to a person when inspected              ``inspected()["sent"]``
재검률                       처음 재검 / 판정한 사진                        ``inspected()["reviewRate"]``
확인 대기                    still 재검, or a pass that waits for its      ``inspected()["waiting"]``
                            second person
현재 판정 (합격, 불합격)      the verdict that stands now                  ``inspected()["passed"]``, ``["rejected"]``
확정분 수율                  합격 / (합격 + 불합격); while pass candidates    ``inspected()["yieldRate"]``,
                            wait the range they leave open (운영 추이)     ``["yieldHigh"]``
미처리                       no verdict, in no other number               ``inspected()["unprocessed"]``
평가 사진의 재검              evaluation photos at the current criteria    ``routed_counts()["review"]`` / ``["photos"]``
사람이 확인할 양              re-checks plus the random sample             ``routed_counts()["toPerson"]``, ``["personShare"]``
자동 합격까지 남은 조건        required / has / remaining per condition     ``model_outlook()["progress"]``
==========================  ===========================================  ==========================================

``inspected`` takes records, so a subset (one item, one period) is counted by the same rule as the whole. The live
count of an inspection (``inspection.status()["reviewCount"]``) stays in SQL next to the settle paths; a test holds the
two equal.

An unknown is never zero and never good: a rate without a base and a miss count without a compared defect are None, and
a photo whose true answer is not known is in no count of good photos.
"""
from __future__ import annotations

REVIEW, PASS, REJECT = ("REVIEW", "재검"), ("OK", "합격"), ("NG", "불합격")
"""Inspection files keep the codes and the decision ledger the Korean words; both are the same three verdicts."""

YIELD_WIDTH = .05
"""The widest range of a yield that is still told. A period that contains today always has a few waiting photos."""


def rates(total, passed, failed, pending, routed, candidates=0):
    """``routed`` / ``total`` is 재검률. None, never 0, without a base.

    The yield is a range while pass candidates (``candidates``) wait, because the rejects are decided at once and the
    passes are not: ``yieldRate`` if all of them turn out defective, ``yieldHigh`` if all are good. Both are the same
    number when none waits, and both are None when nothing is decided or the range is wider than ``YIELD_WIDTH``. Other
    photos that wait are left out."""
    base = passed + failed + candidates
    told = passed + failed > 0 and candidates <= base * YIELD_WIDTH
    return dict(yieldRate=passed / base if told else None, yieldHigh=(passed + candidates) / base if told else None,
                reviewRate=routed / total if total else None)


def inspected(records):
    """Counts of inspected photos: (verdict when inspected, verdict now, processed).

    ``verdict now`` is the one every exit shows: a pass that may not leave (``pass_stops``: it waits for its second
    person, for one) comes here as 재검, a reject stands at once. ``verdict when inspected`` is fixed at that moment;
    no later decision, undo or hold changes it. A photo without a result is counted as unprocessed and nowhere else,
    whatever verdict an earlier inspection left on it."""
    records = list(records)
    done = [(first, now) for first, now, processed in records if processed]
    judged, sent = len(done), sum(first in REVIEW for first, _ in done)
    waiting, passed, rejected = (sum(now in names for _, now in done) for names in (REVIEW, PASS, REJECT))
    return dict(photos=len(records), judged=judged, unprocessed=len(records) - judged, sent=sent, waiting=waiting,
                passed=passed, rejected=rejected, **rates(judged, passed, rejected, waiting, sent))


def routed_counts(rows, held, percent, split=None, sampled=None):
    """Counts of the evaluation photos by operating verdict and the share that reaches a person.

    Held: rejects are sampled by the inspection's own draw (field_evidence.reject_sampled). ``sampled(row)`` answers
    it for one reject row (True/False), or None when the photo's content is unknown, which counts the expected share.
    Without ``sampled`` every reject counts the expected share. Open: the random audit is drawn per bundle at
    inspection time, so the forecast counts its expected share of every scored photo."""
    passed = sum(row["verdict"] == "OK" for row in rows)
    rejected = sum(row["verdict"] == "NG" for row in rows)
    review = sum(row["verdict"] == "REVIEW" for row in rows)
    defects, review_good = (sum(row["verdict"] == "REVIEW" and row.get("defective") is answer for row in rows)
                            for answer in (True, False))
    draws = []
    if held:
        draws = [sampled(row) if sampled else None for row in rows if row["verdict"] == "NG"]
        sample = sum(1 for d in draws if d is True) + sum(d is None for d in draws) * percent / 100
    else:
        sample = (passed + rejected) * percent / 100
    total = len(rows)
    to_person = review + sample
    from .calibration import interval95, person_interval95, upper95
    selected = sum(d is True for d in draws)
    unknown = sum(d is None for d in draws)
    if unknown == len(draws) or (percent == 100 and selected + unknown == rejected):
        low, high = person_interval95(review, total, percent)
    else:
        # With recorded draws the outcome is observed. If only some photo hashes
        # are missing, span the possible outcomes instead of rounding an expectation.
        low = interval95(review + selected, total)[0]
        high = interval95(review + selected + (unknown if percent else 0), total)[1]
    good = sum(row.get("defective") is False for row in rows)
    good_rejected = sum(row.get("defective") is False and row["verdict"] == "NG" for row in rows)
    if not good and any(row.get("defective") is None for row in rows):
        good = good_rejected = None   # one of them may be good: that there is none is not known
    return dict(split=split, photos=total, passed=passed, rejected=rejected, review=review, reviewDefects=defects,
                reviewGood=review_good, reviewUnknown=review - defects - review_good, rejectSample=round(sample, 1), toPerson=round(to_person, 1),
                personShare=to_person / total if total else 0.,
                personShareLow=low, personShareHigh=high,
                good=good, goodRejected=good_rejected, goodRejectUpper95=upper95(good_rejected, good) if good else None)


def held_review(scores):
    """How many photos of an evaluation made again go to a person while pass candidates do. ``scores["review"]`` was counted
    when the evaluation was made and can leave out the photos that the model would pass. None when the calls that say so
    are not all there: the number is then unknown, not the lower one."""
    if scores.get("review") is None:
        return None
    calls = scores.get("photos") or ()
    if not calls or len(calls) != scores.get("total", len(calls)):
        return None
    return sum(call.get("verdict") in ("REVIEW", "OK") for call in calls)


def held_scores(scores):
    """The sums of an evaluation made again as they are told now. While this release opens no automatic pass, ``review`` holds
    the pass candidates as well; ``recordedReview`` is then the number that was stored, where it is another one."""
    from . import release_answers
    if not release_answers.closed() or (now := held_review(scores)) == scores.get("review"):
        return scores
    return dict(scores, review=now, recordedReview=scores["review"])


def model_outlook(request, project, model_id):
    """The routing forecast of a model with ``progress``: each condition of automatic pass and two labelled estimates.

    The answer of ``/routing-forecast`` and of anything else that shows the same numbers. ``progress`` is None for
    tasks and modes that have no automatic pass. Both parts take the stored evaluation from one reading (``seen``), and
    settings that changed while it was computed start it again: one answer describes one moment, and names it by the
    settings revision and the newest evaluation."""
    from . import pass_progress, routes, routing_forecast, stored_results

    def compute():
        seen = {}
        out = routing_forecast.forecast(request, project, model_id, seen)
        history = stored_results.row(project, model_id).get("evaluations") or ()
        newest = max(history, key=lambda item: item.get("evaluatedAt") or 0, default={})
        return dict(routing_forecast.told(out), progress=pass_progress.build(project, model_id, seen, out["held"]),
                    settingsRevision=routes._policy_revision(seen["state"]), evaluationId=newest.get("id"))
    return at_one_moment(compute, lambda: settings(project, model_id))


CLAIMS = ("reviewClaims", "labelClaims")
"""Who is working on what: changes with every photo a person opens and is in no count."""


def settings(project, model_id):
    """What the forecast is computed from besides the photos: the project's settings and the model's own entry."""
    from . import store
    state = store.metadata(project)[0]
    return {k: v for k, v in state.items() if k not in CLAIMS}, store.job_entry(project, model_id)


def check_settings(state, run_id=None):
    """What decides which confirmations count and who is told what was said. Equal means the same moment for a count.

    ``run_id`` limits the opinions to one inspection, so a colleague's work elsewhere does not look like a change."""
    from .review_claims import percent
    results = state.get("reviewResults")
    results = results if isinstance(results, dict) else {}
    prefix = "second/inspection/" + (f"{run_id}-" if run_id else "")
    return (percent(state), state.get("secondCheckBlind", True) is not False,
            {key: value for key, value in results.items() if key.startswith(prefix)})


def at_one_moment(compute, moment, tries=3):
    """The result of ``compute`` when ``moment()`` said the same before and after it; otherwise computed again."""
    from .errors import ApiV2Error
    before = moment()
    for _ in range(tries):
        out = compute()
        after = moment()
        if after == before:
            return out
        before = after
    raise ApiV2Error(503, "settings_changing", "설정이 바뀌는 중입니다. 잠시 후 다시 시도하십시오.")
