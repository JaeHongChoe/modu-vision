"""Bounded, anonymous trend aggregates for the assistant. Raw records stay on the team server."""

from datetime import timedelta

from fastapi import HTTPException

COUNTS = {"total", "passed", "failed", "pending", "routed"}
METRICS = COUNTS | {"candidates", "yieldRate", "yieldHigh", "reviewRate"}
COMPARISON = {"held", "confirmedPass", "confirmedFail", "open", "deletedOpen", "basisUnknown"}
MAX_TYPES = 20


def consistent(row):
    from backend.api.v2.review_counts import rates

    decided = row.passed + row.failed
    return (
        all(getattr(row, key) >= 0 for key in COUNTS)
        and decided + row.pending == row.total
        and row.routed <= row.total
        and 0 <= row.candidates <= row.pending
        and all(getattr(row, key) == value for key, value in rates(
            row.total, row.passed, row.failed, row.pending, row.routed, row.candidates).items())
    )


def summary(raw, alias):
    from backend.api.v2.operation_trends import MAX_DAYS, OperationTrends

    report = OperationTrends.model_validate(raw)
    period = (report.end - report.start).days + 1
    result = dict(start=report.start.isoformat(), end=report.end.isoformat(), periodDays=period)
    if report.preparing is not None:
        return dict(result, preparing=True)
    result["uncertainRecords"] = report.uncertainRecords
    # The date range is already bounded. A generic 100-row slice discards recent
    # days of longer periods, even when they are the only days with inspections.
    if (not 1 <= period <= MAX_DAYS or len(report.days) != period
            or not consistent(report.totals) or not all(map(consistent, report.days))
            or report.failedPhotos != report.totals.failed
            or report.deletedPending is None or not 0 <= report.deletedPending <= report.totals.pending
            or any(day.day != report.start + timedelta(days=n) for n, day in enumerate(report.days))
            or any(sum(getattr(day, key) for day in report.days) != getattr(report.totals, key)
                   for key in COUNTS)):
        raise HTTPException(502, "운영 추이의 기간과 일별 합계가 맞지 않습니다.")
    if report.uncertainRecords != 0:
        # As on the screen, surface positive evidence even before showing any rates.
        # Zero confirmed failures cannot establish that an unreadable record was good.
        result["partial"] = True
        if report.totals.failed:
            result["knownFailed"] = report.totals.failed
        if report.hold and report.hold.confirmedFail:
            result["knownMisses"] = report.hold.confirmedFail
        if report.deletedPending:
            result["knownDeletedPending"] = report.deletedPending
        return result

    result.update(
        totals=report.totals.model_dump(include=METRICS),
        days=[day.model_dump(mode="json", include=METRICS | {"day"}) for day in report.days],
        deletedPending=report.deletedPending,
        hold=report.hold.model_dump(include=COMPARISON) if report.hold else None,
        pareto=[dict(type=alias(row.type) if row.type else None, count=row.count)
                for row in report.pareto[:MAX_TYPES]],
        additionalTypes=max(len(report.pareto) - MAX_TYPES, 0),
    )
    return result
