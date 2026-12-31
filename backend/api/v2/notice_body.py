"""What a notice to the receiver outside the server carries: the fields named here and nothing else.

A record of the ledger says who decided, how long they looked and what they wrote down. None of that leaves the
server: a notice names no account and carries no memo and no viewing time. A field that is new in a record or in an
alert is not sent until it is named here (and in the integration document, ``docs/rebuild/api-v2.md``).
"""
from __future__ import annotations

import logging

CARRIED = ("sourceRun", "decision", "reviewedAt")
# One entry of the history: what was done to the verdict, when and in what order. Not by whom.
HISTORY = ("revision", "event", "decision", "previous", "opinion", "secondCheck", "at")
# The fields of a decision notice. A tuple: the value is an object, or a list of objects, of which only these go out.
DECISION = {
    **dict.fromkeys((
        "decisionId", "noticeRevision", "time", "receivedAt", "project", "source", "runId", "rowId", "name", "partId",
        "approximatePart", "photoHash", "modelId", "modelVersion", "modelDisplayName", "policyVersion",
        "verdict", "initialVerdict", "humanVerdict", "modelVerdict", "modelWouldPass", "reasons",
        "prediction", "score", "defectScore", "regions", "inputStats", "alignment", "upright",
        "sorting", "trial", "publication", "discovery", "decisionSourceRun")),
    "reasonDetails": ("code", "message"),
    "overrideHistory": HISTORY,
    "regionDecisions": ("evidenceHash", "decision", "reviewedAt", "sourceRun", "sourcePhotoId"),
    "carriedDecision": CARRIED,
    "sourceDecisionChanged": {"reason": None, "at": None, "carriedDecision": CARRIED},
    "lineKey": ("id",),
    "policy": {**dict.fromkeys(("threshold", "effectiveThreshold", "reviewThreshold", "normalLabel", "modelCreatedAt",
                                "automaticPassSuspended", "reason")),
               "passCriterion": ("rule", "reason", "minimumDefects", "ruleRevision")},
    "rejectSample": ("percent", "receivedAt", "assignedAt"),
    "fieldAssignment": ("stream", "sampled", "percent", "wouldPass", "automaticPass", "suspended", "reason",
                        "assignedAt", "auditDeadline"),
}
_ALERT = ("type", "time", "project", "message")
_INPUT = ("inputType", "inputId", "modelId")
_FIELD = ("type", "time", "modelId", "decisionId", "runId", "rowId", "lineDecisionId", "goodOnlyUnverified",
          "goodOnlyFirstMiss", "gate", "previousGate", "history", "message")
FIELD_NOTICES = ("field_gate_opened", "field_gate_closed", "field_pass_miss")
# The fields of every other kind of notice, by its ``type``.
ALERTS = {
    "test": ("type", "project", "time"),
    "input_stopped": (*_ALERT, *_INPUT, "lastPhotoAt", "expectedIntervalSeconds"),
    "watch_behind": (*_ALERT, *_INPUT, "oldestWaitingAt", "waiting", "lost", "limitSeconds"),
    "frozen_camera": (*_ALERT, *_INPUT, "consecutive"),
    "designation_removed": _ALERT, "model_files_changed": _ALERT,
    "backup_failed": _ALERT, "backup_overdue": _ALERT, "low_disk_space": _ALERT,
    "inspection_on_cpu": _ALERT, "certificate_ending": _ALERT, "daily_rejections": _ALERT,
    "copies_confirm": _ALERT, "copies_not_written": _ALERT, "backups_unreadable": _ALERT,
    "drift_alert": ("type", "project", "day", "timeZone", "modelId", "metric", "value", "threshold", "evidence"),
    "drift_watch": (*_ALERT, "eventId", "modelId", "state", "level", "photos"),
    "reject_suspended": (*_ALERT, "modelId", "decisionId", "samples", "overturned", "overturnLower95", "pendingAtStop",
                         "limit"),
    "pass_copy_missing": (*_ALERT, "runId", "photoId", "name", "folder", "reason", "file", "folderChanged",
                          "folderUnconfirmed", "folderReleased"),
    "line_pass_withdrawn": (*_ALERT, "decisionId", "name", "partId", "reason"),
    # Many records at once (``notice_follow``): how many, and where the list is. No name of a photo or a part.
    "passes_changed": (*_ALERT, "change", "cause", "ended", "standing", "lines", "notices", "list"),
    **dict.fromkeys(FIELD_NOTICES, _FIELD),
}


def _named(value, fields):
    if isinstance(value, list):
        return [_named(entry, fields) if isinstance(entry, dict) else {"event": "unreadable"} for entry in value]
    if not isinstance(value, dict):
        return None
    fields = fields if isinstance(fields, dict) else dict.fromkeys(fields)
    return {key: value[key] if fields[key] is None else _named(value[key], fields[key])
            for key in value if key in fields}


def decision(record):
    """A decision notice from a record of the ledger (or from what an earlier version queued)."""
    from . import stored_values
    notice = _named(record, DECISION)
    if notice and "verdict" in notice and not notice.get("sorting"):
        word = stored_values.verdict(notice["verdict"])
        notice["verdict"] = word if word in stored_values.LABELS else "재검"
    return notice


def alert(notice):
    """Any other notice. Of a kind this version does not know, only what every notice says is sent."""
    kind = notice.get("type")
    fields = ALERTS.get(kind, _ALERT)
    if kind in ALERTS and (left := notice.keys() - set(fields)):
        logging.warning("Fields of a %s notice are not named and stay on the server: %s", kind, ", ".join(sorted(left)))
    return _named(notice, fields)
