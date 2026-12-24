"""What the first page of a signed report says beyond its figures, and the facts it is said from.

The tables behind the first page keep the rows. A sentence here counts rows of those tables and names what it counts:
the first page never says more than the tables of the same file show."""
from __future__ import annotations

import hashlib
import json
from collections import Counter
from datetime import datetime, timezone

from . import access, review_claims, verdicts
from .decision_reasons import reason_message
from .errors import ApiV2Error


def in_zone(text, zone):
    """A time of the first page with the zone it is in, named as the tables behind name it (‘시각 표시 시간대’)."""
    from .display_names import zone_label

    return f"{text} ({zone_label(zone)})"


# ---------------------------------------------------------------- passes that are none any more

PASS = "합격"
DISPUTED_HERE = "이 검사에서 두 사람의 의견이 달라 다시 확인해야 합니다."
# The state of a photo whose result is not used any more, as its row says it (‘처리 상태’).
MODEL_STOPPED = "모델 사용 중지 · 원본 재검 필요"
INPUT_REFUSED = "사진 형식 확인 필요"
HELD_BEFORE = "앞선 검사에서 같은 사진이나 같은 이름의 사진에 사람이 확인할 판정이 남아 있어 다시 확인해야 합니다."


def withdrawn_state(details):
    """The state of a photo that waits because its result was withdrawn, or None."""
    if not details.get("needsReview"):
        return None
    return MODEL_STOPPED if details.get("modelInputIssue") else INPUT_REFUSED if details.get("inputIssue") else None


def _moment(value):
    try:
        moment = datetime.fromisoformat(value)
    except (TypeError, ValueError):
        return None
    return moment if moment.tzinfo is not None else moment.replace(tzinfo=timezone.utc)


def earlier_draw(run, pid, revision):
    """The place of a decision (0 to 99) in the draw of an earlier version, which asked a second person about a share of
    the decisions only: at N % those whose place is below N. The place follows from the decision's own name."""
    return int(hashlib.sha256(f"inspection/{run}-{pid}/{revision}".encode()).hexdigest(), 16) % 100


def one_person_was_enough(state, start, end=None, draw=None):
    """Did a pass that one person gave at ``start`` stand at some time until ``end`` (None: now)? It did while the
    two-person check was off. While it stood at 1 to 99 %, a pass that an earlier version recorded stood when that
    version had not drawn it (``draw``: ``earlier_draw``); this version reads such a setting as on for every pass, so a
    pass it recorded itself (``draw`` None) waited from the start.

    Read from the changes of the setting the project keeps (``access.audit``); without one the setting never changed.
    Nothing is known from before the first entry of a record that was cut at its limit, and a time that cannot be read
    proves nothing: False."""
    history, changes = state.get("accessHistory") or [], []
    for entry in history:
        if entry.get("event") == access.PERCENT_EVENT:
            at = _moment(entry.get("at"))
            if at is None:
                return False
            changes.append((at, entry))
    start, end = _moment(start), None if end is None else _moment(end)
    known = _moment(history[0].get("at")) if len(history) >= access.HISTORY_LIMIT else None
    if start is None or known is None and len(history) >= access.HISTORY_LIMIT:
        return False

    def stood(value):
        return (review_claims.percent(dict(secondCheckPercent=value)) == 0
                or draw is not None and type(value) is int and 0 < value < 100 and draw >= value)

    # The setting before the first change that is kept, then after each change, up to the setting of now.
    spans = [(known, stood(changes[0][1].get("previous", 0)))] if changes else []
    spans += [(at, stood(entry.get("current", 0))) for at, entry in changes[:-1]]
    spans.append((changes[-1][0] if changes else known, stood(state.get("secondCheckPercent", 0))))
    for index, (since, enough) in enumerate(spans):
        until = spans[index + 1][0] if index + 1 < len(spans) else None
        if enough and (until is None or until > start) and (end is None or since is None or since < end):
            return True
    return False


class TakenBack:
    """Which photos of one inspection were a pass in it and are re-check now, which others wait for a person again, and
    of which the result itself is not used any more (``withdrawn``). A photo is in one of the three at most.

    A photo was a pass here when the inspection itself passed it (no hold of an earlier inspection on it), or when a
    person passed it in this inspection and that pass stood: one person was enough (the two-person check was off, or an
    earlier version had not drawn the pass for it), or a second person agreed, or a manager settled it as good. A pass
    that has only waited for its second person was re-check from the start, and a decision taken over from another
    inspection was given there: neither is counted here."""

    def __init__(self, db, state, run, histories):
        self.state, self.run, self.histories = state, run, histories
        tables = {row[0] for row in db.execute("select name from sqlite_master where type='table'")}
        self.actions = {}
        if "decision_actions" in tables:
            for pid, revision, body in db.execute("select pid,revision,body from decision_actions"):
                self.actions[pid, revision] = json.loads(body)
        self.passes, self.others, self.reasons, self.waiting = [], [], {}, set()
        self.withdrawn = dict.fromkeys((MODEL_STOPPED, INPUT_REFUSED), 0)

    def read(self, pid, automatic, value, final, waiting, details):
        """One photo, in the words of its row: ``automatic`` what the inspection said, ``value`` its stored decision,
        ``final`` what counts now, ``waiting`` for its second person."""
        if withdrawn := withdrawn_state(details):
            self.withdrawn[withdrawn] += 1
            return
        if final != "REVIEW" and not waiting:
            return
        blocked = details.get("needsReview")
        if self._inspection_passed(pid, automatic, details) or self._person_passed(pid, value, waiting, details):
            self.passes.append(pid)
            if waiting:
                self.waiting.add(pid)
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
        if not rows:   # an earlier version kept a decision without a history, and asked no second person about it
            return value.get("decision") == "OK" and not details.get("sourceRun")
        for index, row in enumerate(rows):
            if row["decision"] != "OK" or row["event"] not in ("decision", "settlement"):
                continue
            kind = self.actions.get((pid, row["revision"]), {}).get("kind")
            if kind == verdicts.CARRIED or kind is None and row["revision"] == 1 and details.get("sourceRun"):
                continue   # taken over; an earlier version wrote that as a decision
            last = index + 1 == len(rows)
            # A row without an action of its own was written by an earlier version (``photo_history``).
            draw = earlier_draw(self.run, pid, row["revision"]) if kind in (None, verdicts.LEGACY) else None
            until = None if last else rows[index + 1]["at"]
            if one_person_was_enough(self.state, row["at"], until, draw) or self._agreed(pid, row):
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
        photo is no pass now. Returns the three numbers of the first page, the last one by the state of the rows."""
        stopped.update({pid: dict(message=reason) for pid, reason in self.reasons.items()})
        for pid in self.passes:
            recorded.setdefault(pid, PASS)
            # A pass that waits for its second person says so in the state of its row, as at every exit; it is no stop.
            if pid not in stopped and pid not in self.waiting:   # taken back by hand, and nothing else holds the photo
                undone = (self.histories.get(pid) or [dict(event=None)])[-1]["event"] == "undo"
                stopped[pid] = dict(message=reason_message("decision_undone" if undone else "changed_evidence"))
        passes = set(self.passes)
        return dict(taken_back=len(passes), sent_back=len(set(self.others) | set(stopped) - passes),
                    withdrawn={state: count for state, count in self.withdrawn.items() if count})


def taken_back_notes(returned):
    """The sentences (``TakenBack.tell``). They count different photos and are never added."""
    taken_back, sent_back = (returned or {}).get("taken_back"), (returned or {}).get("sent_back")
    notes = []
    if taken_back:
        notes.append(f"판정한 뒤의 변경으로 합격 {taken_back:,}장을 재검으로 표시했습니다. 당시 판정과 이유는 ‘사진별 판정’에 있습니다.")
    if sent_back:
        notes.append(f"이견, 되돌린 판정, 앞선 검사의 판정 등 판정 기록의 사유로 사람이 다시 확인해야 하는 사진이 {sent_back:,}장 있습니다. "
                     "사진별 이유는 ‘사진별 판정’의 이유 열에 있습니다.")
    if withdrawn := (returned or {}).get("withdrawn"):
        named = ", ".join(f"{state} {count:,}장" for state, count in withdrawn.items())
        notes.append(f"판정 결과를 더 이상 쓰지 않아 원본을 다시 확인해야 하는 사진이 {sum(withdrawn.values()):,}장 있습니다({named}). "
                     "사진별 상태는 ‘사진별 판정’의 처리 상태 열에 있습니다.")
    return notes


# ---------------------------------------------------------------- disputes and their settlement

SETTLED_AS_PASS = "합격으로 정리한 이견"
SECOND_ANSWERS = "두 사람 확인 목록의 답"   # what the line of the second-check records counts
NAMED_AT_MOST = 10   # photo numbers a sentence of the first page lists


class Disputes:
    """The disagreements of one inspection, told as the history holds them (``decision_actions``): the rows of
    ‘판정 변경 이력’ get the verdict that was disputed, the opinion against it, the settled verdict and the lead's
    reason, and the first page counts photos, not answers. Counted is every photo on which two opinions stood against
    each other at some time (``verdicts.unsettled``), in whatever order they came: a reject after a pass too. A row an
    earlier version wrote without its action stays as it is."""

    def __init__(self, db, state, run, spec, histories, human, changes):
        self.db, self.state, self.run = db, state, run
        self.spec, self.sorting = spec, spec.get("mode") == "sorting"
        self.photos, self.settled = set(), {}   # settled: {photo: revision of its latest settlement}
        actions = {}
        if db.execute("select 1 from sqlite_master where type='table' and name='decision_actions'").fetchone():
            actions = {(pid, revision): json.loads(body) for pid, revision, body in
                       db.execute("select pid,revision,body from decision_actions")}
        reasons, disputed = {}, {}
        for row in changes.rows:
            pid, revision = row[0], row[1]
            action = actions.get((pid, revision), {})
            kind, word = action.get("kind"), lambda value, pid=pid: human(pid, value)
            stored = next((r for r in histories[pid] if r["revision"] == revision), None)
            if kind == verdicts.DISAGREE or (not action and stored is not None and stored["event"] == "decision"
                                             and stored["decision"] is None and stored["previous"] is not None):
                self.photos.add(pid)
                first = word(action.get("verdict")) or row[3]
                opinion = word(action.get("opinion"))
                disputed[pid] = first, opinion
                against = f"{opinion} 의견" if opinion else f"{first}에 동의하지 않음" if first else row[4]
                row[2:5] = "다른 의견", first, against
            elif kind == verdicts.SETTLE:
                self.photos.add(pid)
                self.settled[pid] = revision
                first, opinion = disputed.get(pid, (row[3], None))
                verdict = word(action.get("verdict"))
                row[3] = f"{first} · {opinion} 의견" if first and opinion else first or row[3]
                # Settled as good, and a defect opinion still counts: the photo waits (``settlement_open``).
                row[4] = verdict if stored is not None and stored["decision"] is not None else f"{verdict} (불합격 의견이 남아 재검)"
                reasons[pid, revision] = action.get("reason")
            elif kind == verdicts.DECIDE and stored is not None and stored["decision"] is None:
                row[4] = f"{word(action.get('verdict'))} 의견"
        self.changes, self.reasons = changes, reasons
        answers = Counter(row[0] for row in changes.rows)
        if db.execute("select 1 from sqlite_master where type='table' and name='region_decisions'").fetchone():
            answers.update(row[0] for row in db.execute("select pid from region_decisions"))
        self.photos.update(pid for pid, count in answers.items()
                           if count > 1 and pid not in self.photos and self._were_apart(pid))

    def _were_apart(self, pid):
        """Did a good and a defect opinion of two people ever stand together on this photo?"""
        from . import opinions
        from .decision_records import ODD

        try:
            said = opinions.with_agreements(self._history(pid).actions(), self.run, pid, self.state)
            return any(verdicts.unsettled(dict(events=said[:end])) for end in range(2, len(said) + 1))
        except ODD:   # a history that cannot be interpreted says nothing here; its pass is held elsewhere
            return False

    def facts(self, decisions):
        """The lines of the first page. ``decisions``: the rows of ‘사진별 판정’, whose current verdict they agree with."""
        if any(self.reasons.values()):
            self.changes.columns += ("사유",)
            for row in self.changes.rows:
                row.append(self.reasons.get((row[0], row[1])))
        if not self.photos:
            return []
        settled = {pid for pid, revision in self.settled.items() if self._stands(pid, revision)}
        text = f"{len(self.photos):,}장 · 이 가운데 담당자가 이견을 정리한 사진 {len(settled):,}장"
        facts = [["의견이 달랐던 사진", text]]
        passed = set() if self.sorting else {row[0] for row in decisions if row[4] == PASS}
        over = sorted(pid for pid in settled & passed if self._rejected_before(pid, self.settled[pid]))
        if over:
            named = f" (사진 번호 {', '.join(map(str, over))})" if len(over) <= NAMED_AT_MOST else ""
            facts.append([SETTLED_AS_PASS, f"{len(over):,}장{named} · 한 사람 이상이 불합격으로 판정했습니다."])
        return facts

    def _history(self, pid):
        from . import photo_history
        from .inspection_evidence import read

        return photo_history.History(self.db, pid, photo_history.row_of(self.db, pid), read(self.db, pid) or {}, self.spec)

    def _stands(self, pid, revision):
        """Did nobody take the settlement back?"""
        return revision not in self._history(pid).standing()["undone"]

    def _rejected_before(self, pid, revision):
        return any(verdicts.objects(event) for event in self._history(pid).actions()
                   if event["kind"] == verdicts.REGION or event["rev"] < revision)


# ---------------------------------------------------------------- figures of the training time

THEN = "학습 당시 이름표"   # as the lead's result page names them (``record.originalLabels``)


def _parts(change):
    other = change["edited"] - (change["splitOnly"] or 0)
    named = [("추가", change["added"]), ("삭제", change["removed"]),
             ("학습 자료 변경" if change["splitOnly"] is None else "이름표나 파일 변경", other),
             ("학습·평가 배정만 변경", change["splitOnly"] or 0)]
    return " · ".join(f"{name} {count:,}장" for name, count in named if count > 0)


def photo_changes(change):
    """The sentence of the lead's result page (``photoChanges`` in web/src/messages.record.ts), word for word."""
    count, n = change["count"], f"{change['count']:,}"
    if change["added"] == count:
        return f"사진 {n}장이 추가되었습니다."
    if change["removed"] == count:
        return f"사진 {n}장이 삭제되었습니다."
    if change["splitOnly"] == count:
        return f"사진 {n}장의 학습·평가 배정만 바뀌었습니다."
    if change["edited"] == count and change["splitOnly"] is None:
        return f"사진 {n}장의 학습 자료가 바뀌었습니다."
    if change["edited"] == count and not change["splitOnly"]:
        return f"사진 {n}장의 이름표나 파일이 바뀌었습니다."
    return f"사진 {n}장이 바뀌었습니다({_parts(change)})."


def since_training(project, model_id, entry, result, split, zone):
    """What changed since the figures of this model were made. The prediction rows are frozen: their baseline is
    compared with the live catalogue. ``word``: the row ‘데이터 변경’ of the tables. ``change``: the counts the lead's
    result page shows, None when nothing changed or nobody can say. ``evaluated``: how many of the photos the figures
    are of changed (None: not known). ``again``: the latest evaluation with the labels of its day, as ``(name, text)``."""
    out = dict(word="미측정", change=None, evaluated=None, again=None, changed=bool(result.get("stale")))
    if not entry.get("manifestDigest") or entry.get("deletedAt"):
        return dict(out, word="있음") if out["changed"] else out
    from . import model_manifests, photo_pages
    with photo_pages.connection(project) as db:
        photos = photo_pages.records(db, "photos")
    try:
        found = model_manifests.changes(project, dict(photos=photos, jobs={model_id: entry}), model_id)
    except (ApiV2Error, OSError):
        if not out["changed"]:
            raise
        found = None   # that something changed is known without the record: only the count is missing
    if found:
        found = found[0]
        if found["count"]:
            out.update(changed=True, change=dict(count=found["count"], splitOnly=found["splitOnlyCount"], **{
                key: len(found[key]) for key in ("added", "removed", "edited")}))
            out["evaluated"] = _evaluated_changes(project, found, photos, split)
        out["word"] = "없음"
    if out["changed"]:
        out.update(word="있음", again=_evaluated_again(project, entry, photos, zone))
    return out


def _evaluated_changes(project, found, photos, split):
    """How many of the photos the figures are of were changed or removed. A moved assignment alone changes no label."""
    from . import model_manifests

    manifest = model_manifests.read(project, found["manifestDigest"])
    frozen = manifest["state"]["photos"]
    evaluated = {pid for pid, photo in frozen.items() if split and photo.get("split") == split}
    if not evaluated:
        return None
    changed = evaluated & {*found["removed"], *found["edited"]}
    if "editBaseline" in manifest:   # kept as digests: which field changed is not known
        return len(changed)
    return sum(pid not in photos or _content(photos[pid]) != _content(frozen[pid]) for pid in changed)


def _content(photo):
    return {key: value for key, value in photo.items() if key not in ("inputIssue", "split")}


def _evaluated_again(project, entry, photos, zone):
    """The latest evaluation of this model, in the words and the order of the lead's result page."""
    from . import inspection_region, model_manifests
    from .display_names import local_timestamp

    history = entry.get("evaluations") or []
    if not history:
        return "다시 평가한 결과", "이 모델을 현재 이름표로 다시 평가하지 않았습니다."
    last = inspection_region.history_record(project, history[-1])
    scores = last.get("metrics") or {}
    at = local_timestamp(datetime.fromtimestamp(last["evaluatedAt"], timezone.utc), zone)
    parts = [f"마지막 평가 {in_zone(at, zone)}", f"시험 사진 {last['originalTotal']:,}장 중 {last['evaluated']:,}장 사용"]
    state = model_manifests.read(project, last["manifestDigest"])["state"]   # what it scored, with the labels it used
    if scores.get("failed") or "processing_failed" in (last.get("exclusions") or {}).values():
        parts.append("채점하지 못한 사진이 있습니다. 원본과 모델을 확인한 뒤 다시 평가하십시오.")
    elif not scores.get("total"):
        parts.append("평가할 사진이 남지 않았습니다.")
    elif scores.get("missed") is not None or scores.get("falseRejects") is not None:
        defects = (len(inspection_region.evaluation_answers(project["task"], state).defective)
                   if project["task"] in inspection_region.SUPPORTED else scores.get("defects"))
        known = lambda key: "미측정" if scores.get(key) is None else f"{scores[key]:,}장"  # noqa: E731
        among = "" if defects is None else f"불량 사진 {defects:,}장 중 "
        parts += [f"{among}놓친 불량 {known('missed')}", f"과검출 {known('falseRejects')}", f"재검 {known('review')}"]
    elif scores.get("correct") is not None or scores.get("wrong") is not None:
        correct = scores["correct"] if scores.get("correct") is not None else scores["total"] - scores["wrong"]
        parts.append(f"정답 {correct:,} / {scores['total']:,}장")
    else:
        parts.append("평가 결과를 확인할 수 없습니다.")
    if last.get("partial"):
        parts.append("부분 평가")
    text = " · ".join(parts)
    later = sum(pid not in photos or _content(photos[pid]) != _content(photo) for pid, photo in state["photos"].items())
    if later:
        text += f"{'' if text.endswith('.') else '.'} 이 평가 뒤에 시험 사진 {later:,}장이 다시 바뀌었습니다."
    return "다시 평가한 결과", text


def unknown_sentence(again=False):
    """Nobody can say whether something changed: the training kept no record of its photos to compare with."""
    return (f"학습 후 사진이나 이름표가 바뀌었는지 확인할 수 없습니다. {_which(again)} {THEN}로 낸 값이며 "
            "현재 이름표의 수치가 아닐 수 있습니다.")


def _which(again):
    return "재평가를 뺀 평가 수치는" if again else "이 보고서의 평가 수치는"


def change_sentence(since, again=False):
    """How many photos changed since the training, and what that means for the figures of this page. ``again``: one of
    them is of the later evaluation (``재평가``), and the sentence is not about that one."""
    changed = f"학습 후 {photo_changes(since['change'])} {_which(again)} {THEN}로 낸 값"
    if since["evaluated"]:
        return (f"{changed}이며 현재 이름표의 수치가 아닙니다. "
                f"평가 사진 가운데 바뀌었거나 삭제된 사진은 {since['evaluated']:,}장입니다.")
    if since["evaluated"] == 0:
        return f"{changed}입니다. 평가에 쓴 사진의 이름표와 파일은 바뀌지 않았습니다."
    return f"{changed}이며 현재 이름표의 수치가 아닐 수 있습니다."


def of_training_time(cover, since):
    """The first page of a model report whose photos changed since its figures were made: every figure says that it is
    of the labels of then, one sentence says what changed, one line gives the latest evaluation. Where nobody can say
    whether something changed (‘미측정’ in the tables), one line says so. Otherwise as it was."""
    if not since:
        return cover
    again = any(kpi.label.startswith("재평가") for kpi in cover.kpis)
    if not since["changed"]:
        if since["word"] == "미측정":
            cover.facts.append(["학습 후 변경", unknown_sentence(again)])
        return cover
    for kpi in cover.kpis:
        if "학습 당시" not in kpi.label and not kpi.label.startswith("재평가"):
            kpi.label = f"{THEN} · {kpi.label}"
    for row in cover.basis:
        if row[0] == "저장 평가" and "장 중" in row[1] or row[0] in ("자동 분류 예상", "자동 분류 중 오류"):
            row[1] = f"{row[1]} ({THEN})"
    for chart in cover.charts:
        if chart.percent_axis:
            if chart.bars[0].segments:
                chart.note += f" 저장 평가는 {THEN}로 낸 값입니다."
        elif "학습 당시" not in chart.title:
            chart.title = f"{THEN} · {chart.title}"
    if since["change"]:
        cover.facts.append(["학습 후 변경", change_sentence(since, again)])
    if since["again"]:
        cover.facts.append(list(since["again"]))
    return cover
