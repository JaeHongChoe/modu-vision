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
사람이 확인할 사진            evaluation photos that reach a person at the ``evaluation_work()["review"]``,
                            current criteria, before the random sample   ``routed_counts()["review"]``
재검 (평가 사진)               those of them the model was not sure of      ``evaluation_work()["own"]``
보류한 합격 후보               those it would pass while the pass is held   ``evaluation_work()["held"]``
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


NAMES = dict(all="사람이 확인할 사진", own="재검", held="보류한 합격 후보", unmeasured="미측정")
"""The three names of the photos of an evaluation that go to a person, and the word for a number nobody knows. ``all`` is
never called 재검. The pages have the same four in web/src/domain/reviewCount.ts; reviewNames.test.ts holds the two equal."""


UNKNOWN = dict(review=None, own=None, held=None)


def answered(scores):
    """The calls of an evaluation when every photo has one."""
    calls = scores.get("photos") or ()
    return calls if calls and not scores.get("failed") and len(calls) == scores.get("total", len(calls)) else None


def own_review(scores):
    """The photos the model itself was not sure of. An evaluation from before ``modelReview`` tells them only when its calls
    still show the passes as passes, or when nothing went to a person; otherwise they are unknown, never the total."""
    for key in ("modelReview", "recordedReview"):
        if scores.get(key) is not None:
            return scores[key]
    if scores.get("review") == 0:
        return 0
    calls = answered(scores) or ()
    if any(call.get("verdict") == "OK" for call in calls):
        return sum(call.get("verdict") == "REVIEW" for call in calls)
    return None


def evaluation_work(scores, held):
    """The one count of an evaluation made again: ``review`` is every photo that goes to a person, ``own`` and ``held`` are its
    two parts, None where the record does not tell them. ``held``: no pass leaves without a person now."""
    total, own = held_review(scores) if held else scores.get("review"), own_review(scores)
    told = scores.get("heldPasses")
    if told is None and None not in (total, own) and own <= total and answered(scores):
        told = total - own
    return dict(review=total, own=own, held=told)


def routed_work(calls, suspended):
    """The same three numbers of photos with their operating verdict: ``calls`` are (operating verdict, the model's own).
    Where the parts do not add up, a reject that is held for one, neither is told."""
    sent = [own for verdict, own in calls if verdict == "REVIEW"]
    if not suspended:
        return dict(review=len(sent), own=len(sent), held=0)
    own, held = (sum(value == word for value in sent) for word in ("REVIEW", "OK"))
    known = own + held == len(sent)
    return dict(review=len(sent), own=own if known else None, held=held if known else None)


def _parts(work):
    own, held, total = work["own"], work["held"], work["review"]
    if None not in (own, held) and total is not None and own + held != total:
        return None
    return " + ".join(f"{NAMES[key]} {work[key]:,}" for key in ("own", "held") if work[key] is not None) or None


def work_text(work):
    """One phrase, as ``reviewText`` of the pages: ``사람이 확인할 사진 7장(재검 2 + 보류한 합격 후보 5)``."""
    total, parts = work["review"], _parts(work)
    if total is None:
        return f"{parts}장" if parts else f"{NAMES['all']} {NAMES['unmeasured']}"
    if work["own"] == total and work["held"] == 0:
        return f"{NAMES['own']} {total:,}장"
    return f"{NAMES['all']} {total:,}장" + (f"({parts})" if parts else "")


def work_rows(work, *, sorting=False):
    """The rows of a table, (name, number), None for an unknown number. A sorting model passes nothing: what it sends to a
    person is its own 재검."""
    if sorting:
        return [(f"{NAMES['own']} 예상", work["review"])]
    if work["review"] is not None and work["own"] == work["review"] and work["held"] == 0:
        return [(NAMES["own"], work["own"])]
    return [(NAMES["all"], work["review"]), (NAMES["own"], work["own"]), (NAMES["held"], work["held"])]


def work_figure(work, *, sorting=False):
    """The one figure of a first page: (name, number, what it consists of or None)."""
    name, number = work_rows(work, sorting=sorting)[0]
    return name, number, _parts(work) if name == NAMES["all"] else None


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
    the pass candidates as well; ``recordedReview`` is then the number that was stored, where it is another one, and
    ``heldPasses`` the pass candidates, where the record tells them."""
    from . import release_answers
    if not release_answers.closed():
        own = own_review(scores)
        return scores if own is None or scores.get("modelReview") is not None else dict(scores, modelReview=own)
    now = held_review(scores)
    told = scores if now == scores.get("review") else dict(scores, review=now, recordedReview=scores["review"])
    held = evaluation_work(told, True)["held"]
    return told if held is None or told.get("heldPasses") == held else dict(told, heldPasses=held)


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
