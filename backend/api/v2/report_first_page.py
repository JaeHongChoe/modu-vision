"""What the first page of a signed report says beyond its figures, and the facts it is said from.

The tables behind the first page keep the rows. A sentence here counts rows of those tables and names what it counts:
the first page never says more than the tables of the same file show."""
from __future__ import annotations

import json
from datetime import datetime, timezone

from . import access, review_claims, verdicts
from .decision_reasons import reason_message

# ---------------------------------------------------------------- passes that are none any more

PASS = "합격"
DISPUTED_HERE = "이 검사에서 두 사람의 의견이 달라 다시 확인해야 합니다."
HELD_BEFORE = "앞선 검사에서 같은 사진이나 같은 이름의 사진에 사람이 확인할 판정이 남아 있어 다시 확인해야 합니다."


def _moment(value):
    try:
        moment = datetime.fromisoformat(value)
    except (TypeError, ValueError):
        return None
    return moment if moment.tzinfo is not None else moment.replace(tzinfo=timezone.utc)


def check_was_off(state, start, end=None):
    """Was the two-person check off at some time from ``start`` to ``end`` (None: now)? A pass one person gave stands
    only while it is off. Read from the changes of the setting the project keeps (``access.audit``); without one the
    setting never changed. A time that cannot be read proves nothing: False."""
    changes = []
    for entry in state.get("accessHistory") or []:
        if entry.get("event") == access.PERCENT_EVENT:
            at = _moment(entry.get("at"))
            if at is None:
                return False
            changes.append((at, entry))
    start, end = _moment(start), None if end is None else _moment(end)
    if start is None:
        return False
    off = lambda value: review_claims.percent(dict(secondCheckPercent=value)) == 0  # noqa: E731
    # The setting before the first change that is kept, then after each change, up to the setting of now.
    spans = [(None, off(changes[0][1].get("previous", 0)))] if changes else []
    spans += [(at, off(entry.get("current", 0))) for at, entry in changes[:-1]]
    spans.append((changes[-1][0] if changes else None, review_claims.percent(state) == 0))
    for index, (since, is_off) in enumerate(spans):
        until = spans[index + 1][0] if index + 1 < len(spans) else None
        if is_off and (until is None or until > start) and (end is None or since is None or since < end):
            return True
    return False


class TakenBack:
    """Which photos of one inspection were a pass in it and are re-check now, and which others wait for a person again.

    A photo was a pass here when the inspection itself passed it (no hold of an earlier inspection on it), or when a
    person passed it in this inspection and that pass stood: the two-person check was off, or a second person agreed, or
    a manager settled it as good. A pass that has only waited for its second person was re-check from the start, and a
    decision taken over from another inspection was given there: neither is counted here."""

    def __init__(self, db, state, run, histories):
        self.state, self.run, self.histories = state, run, histories
        tables = {row[0] for row in db.execute("select name from sqlite_master where type='table'")}
        self.actions = {}
        if "decision_actions" in tables:
            for pid, revision, body in db.execute("select pid,revision,body from decision_actions"):
                self.actions[pid, revision] = json.loads(body)
        self.passes, self.others, self.reasons = [], [], {}

    def read(self, pid, automatic, value, final, waiting, details):
        """One photo, in the words of its row: ``automatic`` what the inspection said, ``value`` its stored decision,
        ``final`` what counts now, ``waiting`` for its second person."""
        if final != "REVIEW" and not waiting or details.get("inputIssue") or details.get("modelInputIssue"):
            return   # a result that was withdrawn is named in the state of its row
        blocked = details.get("needsReview")
        if self._inspection_passed(pid, automatic, details) or self._person_passed(pid, value, waiting, details):
            self.passes.append(pid)
        elif blocked:
            self.others.append(pid)
        if blocked:
            code = details.get("returnedFor")
            self.reasons[pid] = (reason_message(code) if code else
                                 DISPUTED_HERE if details.get("disagreedRevision") is not None else
                                 HELD_BEFORE if self._held_at_intake(pid, details) else reason_message("changed_evidence"))

    def _held_at_intake(self, pid, details):
        base = self.actions.get((pid, 0))
        if base is None:   # nobody acted on it, or an earlier version kept only the rows and nobody can say
            return bool(details.get("needsReview")) and not self.histories.get(pid)
        return bool(base.get("needsReview"))

    def _inspection_passed(self, pid, automatic, details):
        if automatic != "OK" or self._held_at_intake(pid, details):
            return False
        base = self.actions.get((pid, 0))
        if base is None:
            return not self.histories.get(pid)
        return base.get("known", True) is not False and not base.get("source")

    def _person_passed(self, pid, value, waiting, details):
        rows = self.histories.get(pid) or []
        if not rows:   # an earlier version kept a decision without a history
            return (value.get("decision") == "OK" and not details.get("sourceRun")
                    and (not waiting or check_was_off(self.state, value.get("reviewedAt"))))
        for index, row in enumerate(rows):
            if row["decision"] != "OK" or row["event"] not in ("decision", "settlement"):
                continue
            if self.actions.get((pid, row["revision"]), {}).get("kind") == verdicts.CARRIED:
                continue
            last = index + 1 == len(rows)
            if check_was_off(self.state, row["at"], None if last else rows[index + 1]["at"]) or self._agreed(pid, row):
                return True
            if row["event"] == "settlement" and not (last and waiting):
                return True
        return False

    def _agreed(self, pid, row):
        results = self.state.get("reviewResults")
        key = f"second/inspection/{self.run}-{pid}/{row['revision']}"
        check = results.get(key) if isinstance(results, dict) else None
        return bool(check and check.get("action") == "agree" and review_claims.second_check_matches(check, key, self.run, row))

    def tell(self, recorded, stopped):
        """Fill the two columns the sentences point to. ``recorded``: what was said at the time; ``stopped``: why the
        photo is no pass now. Returns the two numbers of the first page."""
        stopped.update({pid: dict(message=reason) for pid, reason in self.reasons.items()})
        for pid in self.passes:
            recorded.setdefault(pid, PASS)
        passes = set(self.passes)
        return dict(taken_back=len(passes), sent_back=len(set(self.others) | set(stopped) - passes))


def taken_back_notes(returned):
    """The two sentences (``TakenBack.tell``). They count different photos and are never added."""
    taken_back, sent_back = (returned or {}).get("taken_back"), (returned or {}).get("sent_back")
    notes = []
    if taken_back:
        notes.append(f"판정한 뒤의 변경으로 합격 {taken_back:,}장을 재검으로 표시했습니다. 당시 판정과 이유는 ‘사진별 판정’에 있습니다.")
    if sent_back:
        notes.append(f"이견, 되돌린 판정, 앞선 검사의 판정 등으로 사람이 다시 확인해야 하는 사진이 {sent_back:,}장 있습니다. "
                     "사진별 이유는 ‘사진별 판정’의 이유 열에 있습니다.")
    return notes
