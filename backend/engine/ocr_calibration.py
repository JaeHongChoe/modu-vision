"""Fit pass thresholds on confirmed photos and challenge them on separate photos."""


def floor(rule):
    if rule.get("expected") or rule.get("checksum"):
        return 0.50
    if rule.get("pattern"):
        return 0.65
    return 0.95 if any(value is not None for value in rule.values()) else 0.98


def calibrate(regions, fit, audit):
    """Each sample has one (truth, reading) per region. Unreadable samples never pass."""
    from .ocr_runtime import satisfies

    report = []
    for i, region in enumerate(regions):
        rule = region["rule"]

        def scores(samples):
            return [
                (row["confidence"], truth == row["text"])
                for sample in samples
                for truth, row in [sample[i]]
                if row and row["text"] and satisfies(row["text"], rule) is not False
            ]

        candidates = scores(fit)
        base = floor(rule)
        rejected_truths = sum(
            bool(row and row["text"] == truth and satisfies(truth, rule) is False)
            for sample in fit
            for truth, row in [sample[i]]
        )
        # A layout mask alone cannot discriminate a wrong digit in the right position.
        if base == 0.65 and not rejected_truths:
            base = 0.90
        errors = [s for s, right in candidates if not right]
        threshold = max([base, *errors])
        checked = [(s, right) for s, right in scores(audit) if s > threshold]
        required = 29 if base >= 0.95 or any(s >= base for s in errors) else 1
        enabled = (
            any(right and s > threshold for s, right in candidates)
            and len(checked) >= required
            and all(right for _, right in checked)
        )
        region["threshold"] = threshold if enabled else None
        report.append(
            dict(
                fit=len(fit),
                audit=len(audit),
                candidate=threshold,
                minimum=base,
                correctlyReadViolations=rejected_truths,
                requiredAuditPasses=required,
                auditPassed=len(checked),
                auditWrong=sum(not r for _, r in checked),
                enabled=enabled,
            )
        )
    return report
