"""An execution starts with no reported amount. Budget arithmetic still starts at zero."""


def snapshot(record):
    """Keep a recorded zero only when a provider explicitly sent it. Preserve old positive totals."""
    tokens = record.get("usage")
    source = record.get("usageSource")
    if type(tokens) is not int or tokens < 0 or (tokens == 0 and source != "reported"):
        return dict(usage=None, usageSource="missing")
    return dict(usage=tokens, usageSource=source if source in ("reported", "estimated") else "legacy")


def page(db, scope, limit, offset):
    """Events carry cumulative counts. Count each visible run once, before grouping and pagination."""
    rows = db.execute("""
        WITH totals AS (
            SELECT r.id, r.actor, r.project,
                   MAX(CASE WHEN json_type(e.event, '$.usage') = 'integer'
                             AND json_extract(e.event, '$.usage') >= 0
                            THEN json_extract(e.event, '$.usage') END) AS tokens,
                   MAX(CASE json_extract(e.event, '$.usageSource')
                            WHEN 'estimated' THEN 2 WHEN 'reported' THEN 1 ELSE 0 END) AS source
            FROM runs r LEFT JOIN events e ON e.run_id = r.id
            WHERE (? IS NULL OR r.actor = ?)
            GROUP BY r.id
        )
        SELECT actor, project, count(*), sum(coalesce(tokens, 0)),
               sum(tokens IS NULL OR (tokens = 0 AND source = 0)),
               sum(source = 2), sum(coalesce(tokens, 0) > 0 AND source = 0)
        FROM totals WHERE project_visible(project)
        GROUP BY actor, project ORDER BY actor, project LIMIT ? OFFSET ?
    """, (scope, scope, limit, offset))
    items, by_user, by_project = [], {}, {}
    for user, project, runs, tokens, missing, estimated, legacy in rows:
        counts = dict(runs=runs, tokens=tokens, missingRuns=missing, estimatedRuns=estimated, legacyRuns=legacy)
        items.append(dict(user=user, project=project, **counts))
        for group, key in ((by_user, user), (by_project, project)):
            total = group.setdefault(key, {})
            for name, value in counts.items():
                total[name] = total.get(name, 0) + value
    return dict(items=items,
                byUser=[dict(user=k, **v) for k, v in by_user.items()],
                byProject=[dict(project=k, **v) for k, v in by_project.items()])
