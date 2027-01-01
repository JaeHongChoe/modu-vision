"""May a pass that was given be handed out, or repeated, now?

Two kinds of condition keep a stored pass from being one:

- Something about the part: a second person is missing, a person rejected the same picture, the repeated decision was
  taken back. Such a record is no pass anywhere, in lists and counts as well (``decision_records.PASS_CONDITIONS``).
- A stop: the project, the model or the input changed after the answer (a drift hold, another operating model, a
  changed criterion, good label or region, a stop of the model after a miss). The ledger and the inspection keep what
  was answered.

Either way THE CURRENT VERDICT OF THE PASS IS RE-CHECK, with the reason of the condition, at every exit: lists, search,
photos, files, a new report, the assistant, the answer to a change, notices and copies. ``current`` is the one function
that says it, for the word a record holds and what holds it; no exit says it for itself. What was said at the time is
given beside it under one name only, ``recordedVerdict`` (``당시 판정`` in files and tables), never in the place of the
current verdict. A report that was issued is not issued again: it stays the record of its day.

THIS MODULE IS THE ONE PLACE that answers whether a stored pass may leave now: ``Stops.reason`` for a record of the
ledger, ``Stops.photo`` for a photo as its inspection holds it. Both ask the one list ``CONDITIONS``; no exit keeps
conditions of its own. They ask what the inspection itself asks before it lets the model's pass stand, against what was
read when the photo arrived and was judged (``basis``, kept with the record): nothing of the present is read in the
place of a value that is missing there.

A further condition is one more named entry of ``CONDITIONS``: which passes it is about, and one function
``(stops, given) -> reason code or None``. Every exit asks it from then on; neither the exits nor their arguments
change. What it needs of the photo's judging and ``Pass`` does not have goes into ``basis`` (kept with the record of an
inspected photo) or into the record of a line answer, never read from the present.

THE LIMIT of an action that nobody can read (``_actions_read``). A file that was damaged says nothing of it by itself. An exit
about one photo looks at the history of that photo and says re-check at once. A sum, a search and a count follow the
ledger and open no inspection. The first reader who meets the photo, on whatever page, in a list, a notice or a copy, names
it (``carried.unreadable_action``), a comparison of that photo in the background writes its record, and everything says the
same from then on. If the server stops in between, the comparison of its next start does it. Until somebody has met the
photo the sums can count it as the pass it was. The same holds for a pass whose stored result, or whose inspection's
settings, cannot be read (R796). A result
that was changed through the database has moved the change mark of its inspection: the follow-up loop sees that by itself in its
next round (``carried.look_at_inspections``)."""
from __future__ import annotations

import json
import logging
import os
import sqlite3
import time
from contextlib import closing, contextmanager
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path
from typing import Callable

from backend import release_gate
from backend.engine import finished_model, model_files

from . import (
    designation, drift_watch, field_evidence, field_reviews, inspection_region, localization_gate, model_binding, photo_history, record_recovery, record_wait, store, stored_values, verdicts,
)
from .decision_reasons import MESSAGES, reason_message
from .original_input import INPUT_GUIDANCE
from .errors import ApiV2Error

OPEN_ORIGINALS = 16   # inspections one answer keeps open at a time; it can name a thousand
BASIS_UNKNOWN = "pass_basis_unknown"   # the record does not keep what it was judged by
UNREADABLE = "pass_unconfirmed"        # something the question needs cannot be read now
FIELD = "handoutStop"                  # the field of a listed row: why its pass is not handed out now
HEADING = "지금 합격으로 내보내지 않는 이유"  # the same in a file people open
RECORDED = "recordedVerdict"           # what the model or a person said at the time, of a pass that is none now
RECORDED_HEADING = "당시 판정"           # the same in a file people open
RECHECK = {"OK": "REVIEW", "합격": "재검"}   # an inspection's words and the ledger's
SECOND_PERSON = "second_check_pending"
UNMATCHED = record_recovery.UNMATCHED
NOT_CARRIED = "carried_pass_ended"
LEARNING_UNCHECKED = "learning_check_failed"

MODEL_FILES = "model_files"
LINE, PHOTO = "line", "photo"                             # where the pass was given: a line answer, an inspected photo
OWN, REPEATED, PERSON = "own", "repeated", "person"       # what it rests on: the model, an earlier decision, a person


@dataclass(frozen=True)
class Pass:
    """One stored pass, as every condition reads it."""
    source: str             # ``LINE`` or ``PHOTO``
    by: str                 # ``OWN``, ``REPEATED`` or ``PERSON``
    model: str | None = None
    judged: dict | None = None          # an inspected photo: what it was judged by (``basis``); None: not known
    config: dict | None = None          # an inspected photo: the rule of its field evidence
    waiting: bool = False               # an inspected photo: a second person has still to answer
    photo: tuple | None = None          # an inspected photo: ``(run, pid)``
    pixels: str | None = None           # ... and the identity of its picture
    record: dict | None = None          # a line answer: the WHOLE record of the ledger
    # An inspected photo: does its history hold an action that nobody can read? None: nobody has asked its inspection yet.
    unread: bool | None = None
    intake: dict | None = None          # model, input and holds when the photo came in (``drift_watch.intake``)


@dataclass(frozen=True)
class Condition:
    name: str
    asked_of: frozenset                 # of ``(source, by)``
    ask: Callable                       # ``(stops, given) -> reason code or None``
    to_line: bool = False               # also of a pass a person gave a line record, when the line itself asks for it
    # Can its answer change for every pass of a model or of the project at once? Then a round of the loop asks it
    # (``ended_together``). None: nobody has said, and the test of ``REASONS`` fails.
    every: bool | None = None
    # Those of its answers that END WITHOUT ANYBODY'S ACT: the next round compares the ledger, the file can be read again.
    # Every other answer lasts until a person or new evidence changes it. Whoever promises what an act leaves asks this
    # (``Stops(lasting=True)``). None: nobody has said, and a test fails.
    ends: frozenset | None = None

# The heading of a file made while the settings cannot be read, whatever its rows say.
HEADING_UNREAD = HEADING + " (프로젝트 설정을 읽지 못해 이 파일의 합격을 모두 재검으로 표시했습니다)"

# The same codes hold a photo while it is judged; here the pass had been given before.
SINCE = {
    "model_not_designated": "판정한 뒤 운영 모델이 바뀌었습니다.",
    "normal_label_required": "양품 이름표가 정해지지 않았습니다.",
    "normal_label_changed": "판정한 뒤 양품 이름표가 바뀌었습니다.",
    "pass_rule_changed": "판정한 뒤 판정 기준이나 자동 합격 목표가 바뀌었습니다.",
    "pass_candidate_held": "운영 모델의 저장 평가가 지금 자동 합격 기준에 미치지 못합니다.",
    inspection_region.CHANGED_REASON: "판정한 뒤 검사 영역이 바뀌었거나, 바뀐 영역으로 운영 모델을 평가하지 않았습니다.",
    inspection_region.HIDDEN_REASON: "지금 검사 영역에 가린 곳이 있어 모델의 합격을 합격으로 쓰지 않습니다.",
    inspection_region.UNREADABLE_REASON: "판정 당시의 검사 영역을 확인할 수 없습니다.",
    field_evidence.DRIFT_HOLD: "사진이 들어온 뒤 변화 감지로 자동 합격을 보류했습니다.",
    model_binding.REASON: model_binding.RESTORE_FILES,
    verdicts.CONFLICT: "같은 사진에 합격이 아니라는 사람의 판정이 있습니다.",
    # Nobody can decide the photo while the two differ, and the comparison that ends it is made by itself (``carried``).
    record_recovery.BEHIND: "검사 파일과 결정 기록이 서로 달라 합격으로 두지 않습니다. 서버가 두 기록을 다시 대조해 맞추므로 지금 할 일은 "
                            "없습니다. 잠시 뒤 다시 열어도 그대로이면 서버 관리자에게 알리십시오.",
}


def basis(recipe, item):
    """What an inspected photo was judged by and when it arrived, as its record keeps it. None when the inspection
    does not say (an earlier version), which is never filled in from the present. The versions from 5c7b68e00 (2026-12-09)
    until the result itself kept the time wrote it into the photo's sample assignment alone, as ``receivedAt``, never later
    than ``assignedAt`` beside it (R124). It is when the photo arrived, with two exceptions where the writer had no such time
    and took the inspection's ``createdAt``. A photo that a watch read only at a second attempt has the start of the watch:
    earlier than the photo, so every release since then stops the pass, one too many at most. An uploaded photo has the end
    of its upload: later than the photo by the upload, and a stop is missed only where a hold ended in between; the published
    version and those before it knew no hold, so none ended before their inspections were made. Without an assignment
    nothing says the time, and ``createdAt`` is not taken for it."""
    from . import watch

    frozen = recipe.get("policyState")
    received = item.get("receivedAt")
    if received is None:
        times = [field_evidence.assigned(item).get(name) for name in ("receivedAt", "assignedAt")]
        received = times[0] if all(type(time) in (int, float) for time in times) and 0 < times[0] <= times[1] else None
    if not isinstance(frozen, dict) or received is None:
        return None
    return dict(receivedAt=received, task=recipe.get("task"), createdAt=recipe.get("createdAt"),
                designationRevision=recipe.get("designationRevision"), normalRevision=frozen.get("normalRevision", 0),
                passRuleRevision=frozen.get("passRuleRevision", 0), modelFingerprint=item.get("modelFingerprint"),
                region=inspection_region.digest_of(frozen.get(inspection_region.KEY)),
                withoutSignal=watch.without_signal(recipe))


def arrival(recipe, item):
    """What the drift watch said when an inspected photo came in, as its record keeps it (``intake``)."""
    return drift_watch.intake(recipe.get("modelId"), drift_watch.input_of(recipe), item.get("driftSeen"))


def current(word, held):
    """THE current verdict: the word a record holds, and re-check for a pass that ``held`` (a stop, a missing second
    person) keeps from being one now. Any other word stays: only a pass can be held."""
    return RECHECK.get(word, word) if held else word


def put(row, held, keys=("verdict",), *, ended=False):
    """Write the current verdict over the words of a row that is shown (``keys``, the one that counts first), and what
    that one said at the time into ``recordedVerdict``. ``ended``: the photo waits for a person now, and had been a pass
    before (``verdicts.photo``, ``saidPass``); its row does not say so any more."""
    said = next((row[key] for key in keys if row.get(key) is not None), None)
    row.pop(RECORDED, None)
    if held and ended and said not in RECHECK:
        row[RECORDED] = "OK"
    if held and said in RECHECK:
        row.update({key: current(row[key], held) for key in keys if row.get(key) is not None})
        row[RECORDED] = said
    return row


def ended(record):
    """Had this ledger record, a re-check now, been a pass that was taken back since (the decision it repeated, or a
    pass that is not carried any more), or that an undo left as an opinion? The record itself says re-check then, with
    its own reason; ``RECORDED`` says what had been said, to every reader but a person whose second opinion the record
    waits for (``decision_records.hidden_review``)."""
    if record.get("sorting"):
        return False
    if record.get("source") != "api":
        return bool(record.get("saidPass"))
    returned = (record.get("sourceDecisionChanged") or {}).get("carriedDecision") or {}
    standing = verdicts.line(record)["standing"]
    return bool(returned.get("decision") == "OK" and not record.get("humanVerdict")
                or standing["kind"] == "decided" and standing["restored"] and verdicts.passes(standing["decision"])
                or standing["kind"] is None and standing["lapsed"])


def shown(code, assignment=None):
    """The stop as a listed row carries it (``handoutStop``)."""
    if code == model_binding.UNCONFIRMED and not release_gate.automatic_pass():
        # An older pass can lack a fingerprint. Keep the stop, but say first why even a match would need a person.
        return dict(code=code, message=release_gate.AUTOMATIC_PASS_MESSAGE +
                    " 운영 모델의 파일이 이 사진을 판정한 파일과 같은지는 확인되지 않았습니다.")
    return dict(code=code, message=SINCE.get(code) or reason_message(code, assignment)) if code else None


def with_models(project):
    """The server's own rounds know a project by its folder alone (``carried.follow_up``). The models lie in it, and a
    condition that could not find them would hold every pass of the model."""
    return project if not project or project.get("models_dir") else dict(
        project, models_dir=str(Path(project["project_dir"]) / "models"))


class Stops:
    """The question asked of many passes at one moment: ``state`` is the project's catalogue state, ``ledger`` a
    connection that has the decision ledger attached (``mes``). What depends on the project alone is read once.
    ``gate``: the drift watch's own store, opened and locked by an exit for its last check (``drift_gate.commit``).

    ``standing``: of each kind of pass of a photo that nothing held, one, without what is its own (``ended_together``).
    ``kept``: see ``evidence``. ``lasting``: a question about what an act would leave. It leaves out that a decision is
    being stored at this moment (``being_written``), which is often the act itself, and it names a stop that lasts before
    one that ends by itself (``ENDING``): only where nothing lasting holds the pass is the answer such a one, and it means
    that nobody can say now."""

    def __init__(self, project, state, ledger, gate=None, *, kept=None, lasting=False):
        self.project = with_models(project)
        self.state, self.ledger, self.gate, self.lasting = state, ledger, gate, lasting
        self._known, self._reads, self._ahead = {}, {}, {}
        self._opened = None
        self.watched = {}   # each arrival that the drift watch let pass here (``watch_closed``)
        self.standing, self._kept_evidence = {}, kept
        self.pictures, self.names = set(), set()   # of the passes that a word elsewhere could end (``_rejected``)
        # What ``_rejected`` found out about the other photos of a picture. It is filled while passes are asked about, so it is
        # no answer to compare at the end (``once``, ``asked_again``).
        self.others = {}
        self._originals, self._read_photos = None, []   # and the photos that were asked, for ``unstarted`` (``originals``)
        self._lost = set()   # the inspections whose file cannot be read for another reason
        self._busy = {}   # the inspections whose file somebody was writing when it was asked, and what that says of a photo

    @property
    def unread(self):
        """The project's settings cannot be read now: nothing can be said about any pass, a person's own included
        (the share drawn for a second person is one of the settings)."""
        return not self.once("settings", lambda: settings_read(self.project))

    @property
    def heading(self):
        return HEADING_UNREAD if self.unread else HEADING

    def reason(self, record, *, to_line=False, counting=False):
        """Why the pass of this ledger record is not handed out now, or None: it is, or the record is no pass, or a
        person gave the pass themselves (a stop holds only what rests on the model or repeats an earlier decision).

        ``to_line``: the line that sent the photo asks. It gets a person's pass only while nothing changed since the photo
        arrived (``Condition.to_line``). The record then keeps that it was refused (``line_answers.keep_refusal``), and the
        entry ``refused`` says the same at every exit."""
        from . import unstarted

        if record.get("verdict") in stored_values.PASS and (
                view := stored_values.record(record))["verdict"] not in stored_values.PASS:
            return stored_values.UNREADABLE if stored_values.marks(view) else next(iter(view["reasons"]), stored_values.UNREADABLE)
        if record.get("verdict") not in stored_values.PASS or record.get("sorting"):
            return None
        if record.get("trial"):
            if counting or record.get("source") == "api":
                return None
            return self._asked(lambda: self._original_stop(record, required=False)
                               or _actions_read(self, self._given(record, kept=False)))
        if self.unread:
            return UNREADABLE
        if record.get("fieldAssignment") is not None and not field_evidence.complete(record["fieldAssignment"]):
            return UNMATCHED

        def check():
            if counting:
                # A sum opens no inspection: it follows the ledger (THE LIMIT above). One question is the exception: how the photos
                # of a folder came in, asked once of each inspection and kept (``_way_of_intake``).
                return self._first(replace(self._given(record, kept=False), unread=False), to_line)
            with self.originals():
                try:
                    given = self._given(record)
                    stop = self._first(given, to_line)
                    if given.source == PHOTO and (not stop or self._moment(stop)):
                        stop = self._original_stop(record) or stop
                except sqlite3.DatabaseError:   # its inspection does not open, busy or not. An old record needs it for its basis
                    if self._run(record) not in self._busy and self._run(record) not in self._lost:
                        raise
                    given, stop = self._given(record, kept=False), record_recovery.UNAVAILABLE
                if stop == record_recovery.UNAVAILABLE and self._run(record) in self._busy:
                    stop = self._without_the_file(record)
                    if stop is None or self._moment(stop):
                        return record_recovery.UNAVAILABLE   # of two moments that of the file, which has a limit of its own
                    self._read_photos.append((unstarted.no_pass, self._photo(record)))   # whatever the file says
                elif given.source == PHOTO:
                    self._read_photos.append((unstarted.not_busy, given.photo))
                    if not stop and unstarted.unsteady(self.project, *given.photo):
                        return record_recovery.UNAVAILABLE   # it ended because its file was busy, and the file is not free for long
                return stop
        return self._asked(check)

    def _without_the_file(self, record):
        """Somebody writes the inspection just now. What ends this pass all the same, because it needs nothing of that file:
        it does not wait for the writer, and it is the reason that is told. What the photo was judged by is part of its
        record, and only of an old one does it stand in the inspection alone."""
        given = self._given(record, kept=False)
        return self._first(given, leaving=OF_THE_FILE if given.judged is not None or given.by == PERSON else
                           OF_THE_FILE | OF_WHAT_JUDGED)

    def watch_closed(self, state, gate):
        """Asked by an exit that hands out many passes at once, right before it does, while neither the settings
        (``state``) nor the store of the drift watch (``gate``) can change: is one of the inputs closed by now?"""
        return any(drift_watch.closed_since_intake(state, record, ledger=self.ledger, gate=gate)
                   for record in self.watched.values())

    def odd(self, record):
        """Is it this record alone that keeps ``reason`` from answering, and not the project around it?"""
        try:
            self._given(record, kept=False)
        except (AttributeError, IndexError, KeyError, TypeError, ValueError):
            return True
        return False

    def rejected(self, record, *, picture_only=False):
        """Does a person's word stand against this pass, whatever else holds it? A sheet asks only
        about the picture. A line pass also answers for a file name that may have been reused."""
        reason = self._asked(lambda: _rejected(self, self._given(record), picture_only=picture_only))
        return reason in (verdicts.CONFLICT, verdicts.DELETED_REJECT)

    def momentary(self, record, why):
        """Is ``why`` only the drift watch without an answer for a moment, or the field evidence that is being counted with
        other settings (``field_reviews.recounting``), so that what was given of this pass stays (``drift_watch.momentary``)?
        Or that its inspection could not be read here because somebody was writing it (``unstarted.busy``)?
        Not where a person rejected the picture elsewhere, for a photo and a line answer alike:
        ``CONDITIONS`` names the watch first, and a person's reject never waits for it. Not for a record that is no pass, whatever its reason was."""
        if record.get("verdict") != verdicts.LABEL["OK"]:
            self.no_pass(record)
            return False
        return ((self._moment(why)
                 or why == record_recovery.UNAVAILABLE and self._being_written(record))
                and not self.rejected(record))

    def no_pass(self, record):
        """A person or a newer answer ended the pass: nobody waits for the file of its inspection any more."""
        from . import unstarted

        if self.project is not None:
            unstarted.no_pass(self.project, *self._photo(record))

    @staticmethod
    def _photo(record):
        run, _, pid = str(record.get("decisionId") or "").rpartition("-")
        return record.get("runId") or run, int(pid) if pid.isascii() and pid.isdecimal() else 0

    def _run(self, record):
        return self._photo(record)[0]

    def _being_written(self, record):
        from . import unstarted

        run, pid = self._photo(record)
        if run not in self._busy:
            return False
        known = self._busy[run]   # one look, however often it is asked
        if pid not in known:
            known[pid] = unstarted.busy(self.project, run, pid)
        return known[pid]

    def inspection(self, run):
        """What is wrong with the file of an inspection, or None. It holds every pass that was given there."""
        return _inspection(self, run)

    def evidence_closed(self, model, config):
        """Does what was found in the field keep the passes back that this model gave under this rule (``config``)? What the
        drift watch says is no such finding: no input is named here, and it fills only a place that nothing else holds."""
        found = self._asked(lambda: _field(self, Pass(PHOTO, OWN, model, config=config)))
        return found is not None and found not in field_evidence.DRIFT_REASONS

    def _given(self, record, *, kept=True):
        """The pass of a record. A record that waits for its second person, or that its history does not say pass of any more,
        is shown as re-check before (``decision_records.show_verdict``) and does not get here."""
        from . import decision_records

        repeated = bool(record.get("decisionSourceRun") or record.get("carriedDecision"))
        by = REPEATED if repeated else PERSON if record.get("humanVerdict") else OWN
        if record["source"] == "api":
            return Pass(LINE, by, record["modelId"], record=record, intake=record.get("intake"))
        run, _, pid = record["decisionId"].rpartition("-")
        photo, judged, pixels = (record.get("runId") or run, int(pid)), record.get("passBasis"), record.get("pixels")
        intake = record.get("intake")
        if kept and judged is None and by != PERSON:
            # Written before a record kept its basis: what its inspection kept when it judged the photo.
            judged, pixels, intake = self._kept(*photo)
        return Pass(
            PHOTO, by, record.get("modelId"), judged, field_evidence.assigned(record).get("config"),
            waiting=by == PERSON and (decision_records.unmatched(record, self.state)
                                      or decision_records.awaits_second(record, self.state)), photo=photo, pixels=pixels,
            intake=intake)

    def photo(self, recipe, item, details, run, *, waiting, unread):
        """The same for the pass of a photo as its inspection holds it (``recipe``: what it was judged with;
        ``waiting``: it is a person's pass that a second person has still to confirm; ``unread``: its history holds an
        action that nobody can read. The caller says it, who has the inspection open: ``photo_history.unreadable``)."""
        if stored_values.marks(recipe) or item.get("reason") == stored_values.UNREADABLE:
            return stored_values.UNREADABLE
        if recipe.get("mode") == "sorting":
            return None
        if recipe.get("trial"):
            return UNMATCHED if unread else self._in_a_trial((run, item["id"]), waiting) if item.get("decision") else None
        if self.unread:
            return UNREADABLE
        return self._asked(lambda: self._first(Pass(
            PHOTO, REPEATED if details.get("sourceRun") else PERSON if item.get("decision") else OWN,
            recipe.get("modelId"), basis(recipe, item), field_evidence.assigned(item).get("config"),
            waiting=waiting, photo=(run, item["id"]), pixels=details.get("pixels"), unread=unread, intake=arrival(recipe, item))))

    def _in_a_trial(self, photo, waiting):
        """A trial inspection hands nothing out, and nothing that changed since stops a pass there. What people say about the
        photo itself is asked all the same, as its record and the count of its inspection say it: a person's pass whose
        second person is missing, or that a second person's answer holds, is a re-check there too. Settings that are lost
        hold it no more than its record (``reason``)."""
        return SECOND_PERSON if waiting else self._asked(lambda: _answered(self, photo)[1])

    def _first(self, given, to_line=False, leaving=frozenset()):
        """The first condition that objects, of all but those named in ``leaving``. One whose ground is only a moment (``_moment``)
        hides none behind it: the pass ends now for a ground that lasts, and stands for the moment only where there is none."""
        ending = None
        for condition in CONDITIONS:
            if condition.name in leaving or not ((given.source, given.by) in condition.asked_of
                                                 or to_line and condition.to_line and given.by == PERSON):
                continue
            found = self._asked(condition.ask, self, given) if self.lasting or ending else condition.ask(self, given)
            if found and not (found in ENDING if self.lasting else self._moment(found) or ending and found == UNREADABLE):
                break
            ending = ending or found
        else:
            found = ending
        if found is None and given.source == PHOTO and not leaving:
            kind = (given.by, given.model if given.by == OWN else None, given.config and json.dumps(given.config, sort_keys=True),
                    given.intake and json.dumps(given.intake, sort_keys=True))
            self.standing.setdefault(kind, replace(given, photo=("", 0), pixels=None))
        return found

    def _moment(self, why):
        """Is this ground only that the drift watch or the count of the field evidence cannot answer just now (``momentary``)?"""
        return why == field_evidence.CHECK_RUNNING or drift_watch.momentary(self.state, why)

    def _asked(self, question, *facts):
        try:
            return question(*facts)
        except Exception as exc:   # a record or a store of any other shape is no answer either
            if record_wait.busy(exc):
                return UNREADABLE
            logging.exception("Whether a stored pass can be handed out now could not be read")
            return UNREADABLE   # "cannot tell" is never "nothing in the way"

    def rests(self):
        """What the answers given so far rest on and no lock keeps as it was: the settings, which could be read, and the files
        of the operating model where one of the passes asked for them (``MODEL_FILES``). The change watch is asked once more as
        well: whoever holds its store for these passes gives it back when the folder does not answer in time, and the
        thread that makes the rename may still be there (``live_copies.in_time``). The question that is returned is asked
        ONCE MORE FOR ALL OF THEM right before a file of theirs becomes visible (``live_copies.may_appear``): None, or the
        reason why none of them can be handed out by these answers any more. It uses no connection of the caller and takes no
        lock, because the thread that asks it is not the one that holds them; what it reads can be read beside a writer."""
        project, active, noted = self.project, (self.state or {}).get("activeModelId"), self._known.get(MODEL_FILES)

        def changed():
            if not settings_read(project):
                return UNREADABLE
            if noted and not model_binding.matches(project, active, noted):
                return model_binding.REASON
            if not self.watched:
                return None
            state = store.metadata(project)[0]
            return next(filter(None, (drift_watch.closed_since_intake(state, record)
                                      for record in list(self.watched.values()))), None)

        return lambda: self._asked(changed)

    def once(self, key, read):
        if key not in self._known:
            self._reads[key] = read
            self._known[key] = self._ahead.pop(key) if key in self._ahead else read()
        return self._known[key]

    def evidence(self, model, what, read):
        """What the results and the inputs of a model say. Whoever is given an answer has them read. A round of the loop asks
        the same every minute: it keeps the answer (``kept``) for as long as nothing changes that it is read from."""
        if self._kept_evidence is None:
            return read()
        source = self.once(("read from", model), lambda: _read_from(self, model))
        kept = self._kept_evidence.get((model, what))
        if source is not None and kept and kept[0] == source:
            return kept[1]
        found = read()
        if source is not None and _read_from(self, model) == source:
            self._kept_evidence[model, what] = source, found
        return found

    def ask_inspection(self, run, opened=None):
        """Ask now what a pass of this inspection asks of its file, which opens the file (``carried.follows``): for a
        caller that will hold a read transaction on it while the passes are asked about. The answer waits for the first
        pass that asks: without one, nothing rests on it (``asked_again``)."""
        known, self._known = self._known, {}
        reads, self._reads = self._reads, {}
        try:
            self._opened = opened
            self._asked(lambda: _inspection(self, run))
            self._ahead.update(self._known)
        finally:
            self._opened = None
            self._known, self._reads = known, reads

    def asked_again(self, state, ledger):
        """Once more, at the end of what leaves the system (``leaving``): is the answer to all that was asked once for
        its passes still the same? The files of the model are among it, whoever changed them. ``state`` and
        ``ledger`` as they are now. The number of questions does not grow with the number of passes."""
        before = self.state, self.ledger, self._known, self._reads, self._ahead
        self.state, self.ledger, self._known, self._reads, self._ahead = state, ledger, {}, {}, {}
        try:
            return all(self.once(key, read) == before[2][key] for key, read in before[3].items() if key in before[2])
        except Exception:   # what cannot be read now is not "the same"
            logging.exception("What decides the passes of a file could not be compared at its end")
            return False
        finally:
            self.state, self.ledger, self._known, self._reads, self._ahead = before

    @contextmanager
    def originals(self):
        """One read transaction per inspection that this answer asks about, for the last ``OPEN_ORIGINALS`` of them. All
        are closed before it is left."""
        if self._originals is not None:
            yield
            return
        self._originals = opened = {}
        try:
            yield
        finally:
            self._originals = None
            for db, _ in opened.values():
                db.close()
            # After the files are closed: no writer waits for this.
            noted, self._read_photos = self._read_photos, []
            for note, photo in noted:
                note(self.project, *photo)

    def _original_stop(self, record, *, required=True):
        from . import inspection

        key = record_recovery.KEY.fullmatch(record["decisionId"])
        if not key:
            return stored_values.UNREADABLE if required else None
        run, pid = key[1], int(key[2])
        if record.get("runId") not in (None, run):
            return stored_values.UNREADABLE
        if run in self.once("deleted", lambda: inspection.deleted_run_ids(self.state)):
            return None
        with self.originals():
            db, spec, item = self._original(run, pid)
            if item is not None and (stored_values.marks(spec) or stored_values.marks(item)):
                from . import carried

                carried.unreadable_action(db, {pid})
            if stored_values.marks(spec) or stored_values.marks(item) or required and item is None:
                return stored_values.UNREADABLE
        return None

    def _original(self, run, pid):
        from . import inspection, unstarted

        opened = self._originals
        if run not in opened:
            path = store.v2_dir(self.project) / "inspections" / run / "run.sqlite"
            if "/" in run or "\\" in run or run in (".", "..") or path.parent.is_symlink() or path.is_symlink():
                raise ValueError("Invalid inspection reference")
            if not store.run_file(path.parent):
                return None, None, None
            db = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=0)
            try:
                db.row_factory = sqlite3.Row
                db.execute("begin")
                recipes = inspection.photo_recipes(db, stored_values.run_spec(db))
            except BaseException as exc:
                db.close()
                if record_wait.busy(exc):
                    record_wait.later(path)
                    self._busy.setdefault(run, {})
                elif isinstance(exc, sqlite3.DatabaseError):
                    unstarted.inspection_unreadable(self.project, run, exc)
                    self._lost.add(run)
                raise
            while len(opened) >= OPEN_ORIGINALS:
                opened.pop(next(iter(opened)))[0].close()
            opened[run] = db, recipes
        db, recipe = opened[run]
        row = db.execute("select result from photos where id=?", (pid,)).fetchone()
        return db, recipe(pid), stored_values.photo(json.loads(row[0])) if row and row[0] is not None else None

    def _kept(self, run, pid):
        from . import inspection

        with self.originals():
            db, spec, item = self._original(run, pid)
            if item is None:
                return None, None, None
            kept = (inspection.carry.read(db, pid) or {}).get("pixels")
            return basis(spec, item), kept, arrival(spec, item)


def _read_from(stops, model):
    """Everything that ``Stops.evidence`` is read from, as one value: the settings, the record of the job, and each file of the
    model, of the inputs it was trained and evaluated with. None: a file is so new that a change of it could go unseen."""
    from . import notice_follow

    directory, root = store.v2_dir(stops.project), Path(stops.project["models_dir"]) / model
    with closing(sqlite3.connect((directory / "catalog.sqlite").resolve().as_uri() + "?mode=ro", uri=True, timeout=30)) as db:
        row = db.execute("select body from jobs where id=?", (model,)).fetchone()
    entry = json.loads(row[0]) if row else {}
    files = []
    for folder, folders, names in os.walk(root):
        if Path(folder) == root:
            folders[:] = [name for name in folders if name not in model_files.OUTPUT_FOLDERS]
        files += [Path(folder) / name for name in names]
    digests = {entry.get("manifestDigest"), *(item.get("manifestDigest") for item in entry.get("evaluations") or () if isinstance(item, dict))}
    files += [directory / "manifests" / digest / "manifest.json" for digest in digests if isinstance(digest, str)]
    if stops.project.get("task") == "anomaly":
        files += (directory / "family-inputs").glob("*/photos.json")
    stamps, now = [], time.time_ns()
    for path in sorted(files):
        try:
            info = path.stat(follow_symlinks=False)
        except OSError:
            stamps.append((str(path), None))
            continue
        if info.st_ctime_ns >= now - model_files.SETTLED_NS:
            return None
        stamps.append((str(path), info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns))
    return row and row[0], notice_follow.settings_mark(directory, stops.ledger), tuple(stamps)


def ended_together(stops, standing):
    """``(condition, reason)`` of whatever keeps every pass of a kind that stood (``Stops.standing``) from being one now.

    It asks the functions that the exits ask, at this moment, and keeps no list of what they read: a condition is asked here
    because it says ``every``. What a further condition can end at once is so seen without a change here."""
    return tuple(sorted({(condition.name, found) for given in standing.values() for condition in CONDITIONS
                         if condition.every and (given.source, given.by) in condition.asked_of
                         and (found := stops._asked(condition.ask, stops, given))}))


def _second_person(stops, given):
    return SECOND_PERSON if given.waiting else None


def _repeated(stops, given):
    """No pass is given on another record's word: one that an earlier version repeated waits for a person."""
    return NOT_CARRIED


def _inspection_there(stops, given):
    """The inspection the photo was judged in is there and can be read. (One a person deleted was read and archived
    before: its records stay as they were.)"""
    return record_recovery.UNAVAILABLE if _inspection(stops, given.photo[0]) == record_recovery.UNAVAILABLE else None


def _inspection(stops, run):
    """What is wrong with the file of an inspection, asked once for each: it is not there or cannot be opened
    (``UNAVAILABLE``), or the ledger does not follow it (``BEHIND``)."""
    def look():
        from . import carried, inspection, unstarted

        if run in stops.once("deleted", lambda: inspection.deleted_run_ids(stops.state)):
            unstarted.inspection_gone(stops.project, run)   # there is no file to wait for any more
            return None
        root = store.v2_dir(stops.project) / "inspections" / run
        if unstarted.unreadable(stops.project, run):
            return record_recovery.UNAVAILABLE
        if os.path.islink(root / "run.sqlite") or not store.run_file(root) or stops.ledger.execute(
                "select 1 from mes.unread_runs where run=?", (run,)).fetchone():
            if exc := unstarted.does_not_open(root):
                unstarted.inspection_unreadable(stops.project, run, exc)
            return record_recovery.UNAVAILABLE
        number = unstarted.look()
        found = carried.follows(stops.project, run, stops.ledger, opened=stops._opened,
                                waits=() if "behind" in stops._known else (.02, .1),
                                busy=lambda: stops._busy.setdefault(run, {}))
        if found != record_recovery.UNAVAILABLE and stops._opened is None:   # (what a report opened is an earlier state of it)
            unstarted.file_answered(stops.project, run, number)
        if found == record_recovery.BEHIND:
            stops.once("behind", lambda: True)   # a ledger that was put back differs from many: waited for once
        return found

    return stops.once(("inspection", run), look)


def _ledger_agrees(stops, given):
    """The ledger follows the inspection and says pass of the photo as well. Both are written in one step: where they
    differ, one of them is an older copy or was damaged, and the pass is not the latest word that can be shown. The same
    for a record whose history or second check nobody can match (``decision_records.unmatched``). With the check off as well,
    a kept answer of a second person can hold the pass (``held_by_answer``)."""
    if _inspection(stops, given.photo[0]) == record_recovery.BEHIND:
        return record_recovery.BEHIND
    record, reason = _answered(stops, given.photo)
    return reason or (None if record and record.get("verdict") == verdicts.LABEL["OK"] else record_recovery.BEHIND)


def _actions_read(stops, given):
    """Nobody can read an action in the history of this very photo (``photo_history.unreadable``): a dispute, an undo or a
    reject could have been there. The inspection says it, and the ledger only after a comparison: the damage moved no mark.
    One question about one photo, whatever the size of its inspection."""
    from . import inspection

    unread = given.unread
    if unread is None:
        run, pid = given.photo
        if run in stops.once("deleted", lambda: inspection.deleted_run_ids(stops.state)):
            return None   # read and archived before it was deleted
        with stops.originals():
            db = stops._original(run, pid)[0]
            unread = db is not None and photo_history.damaged(db, pid)
    return UNMATCHED if unread else None


def _answered(stops, photo):
    """The ledger's record of an inspected photo, or None, and what in it or in a kept answer of a second person holds its pass."""
    from . import carried, decision_records

    row = stops.ledger.execute("select body from mes.decisions where id=?", ("{}-{}".format(*photo),)).fetchone()
    record = record_recovery.readable(row[0]) if row else None
    if row and record is None:
        carried.unreadable_row(stops.project, row[0])
    if record and decision_records.unmatched(record, stops.state):
        return record, record_recovery.UNMATCHED   # asked first: a value of its history that nobody can read is this too
    if record and stored_values.marks(stored_values.record(record)):
        return record, stored_values.UNREADABLE
    return record, decision_records.held_by_answer(record, stops.state) if record else None


def unlinked_holds(db, deleted):
    return [(run, pid) for run, pid in db.execute(
        "select run,case when instr(id,'#')=0 then pid end from mes.unlinked_words") if run not in deleted]


def _unlinked_reject(stops, given):
    """A reject that nobody can say the photo of could be about this very part."""
    def found():
        from . import inspection

        deleted = stops.once("deleted", lambda: inspection.deleted_run_ids(stops.state))
        return unlinked_holds(stops.ledger, deleted)

    others = [photo for photo in stops.once("unlinked", found) if photo != given.photo]
    return record_recovery.UNLINKED if others else None


def _basis(stops, given):
    return BASIS_UNKNOWN if given.judged is None else None


def _settings(stops, given):
    """What the photo was judged by was changed since. By the numbers: a change that was changed back counts."""
    judged = given.judged
    fixed = json.dumps({key: value for key, value in judged.items() if key != "receivedAt"}, sort_keys=True)

    def changed():
        from . import inspection

        recipe = dict(modelId=given.model, task=judged["task"], mode="inspection", createdAt=judged["createdAt"],
                      designationRevision=judged["designationRevision"], policyState=dict(
                          normalRevision=judged["normalRevision"], passRuleRevision=judged["passRuleRevision"]))
        if stops.state.get("normalLabelRequired"):
            return "normal_label_required"
        if inspection.crossed_designation(stops.state, recipe):
            return "model_not_designated"
        if inspection.crossed_normal_role(stops.state, recipe):
            return "normal_label_changed"
        if inspection.crossed_pass_rule(stops.state, recipe):
            return "pass_rule_changed"
        return None

    return stops.once(("settings", given.model, fixed), changed)


def _region(stops, given):
    """Something is hidden from the model now, or it judged under another region than the one in force."""
    if given.source == LINE:
        return inspection_region.outlived_record(given.record, stops.state)
    return inspection_region.outlived(given.judged["region"], stops.state)


def _model_files(stops, given):
    """Is the operating model still the files, under the designation, that gave the pass (``model_binding.pass_stop``)?
    A record that does not say which files judged it is stopped.

    A person's pass does not rest on the files. The line that asks for one gets it only while nothing changed since the
    photo arrived (``to_line``), and other files are such a change, as another operating model is (``line_basis``)."""
    judged_by = given.record if given.source == LINE else dict(
        modelId=given.model, modelFingerprint=given.judged.get("modelFingerprint"),
        designationRevision=given.judged.get("designationRevision"))
    if given.by == PERSON and not judged_by.get("modelFingerprint"):
        # The model never judged this photo (a timeout, for one), so no files are named. The designation the photo arrived
        # under is: its files are the ones on record, and a change of them is noted there.
        found = model_binding.recorded(stops.state, given.model)
        judged_by = dict(judged_by, modelFingerprint=found and found["digest"])
    active = stops.state.get("activeModelId")
    return model_binding.pass_stop(stops.state, judged_by, active and stops.once(
        MODEL_FILES, lambda: model_binding.fingerprint(stops.project, active)))


def learning_unchecked(project, model_id):
    """``LEARNING_UNCHECKED`` for a model whose end check could not be made (``finished_model.require_learned``), or None.
    Nobody knows whether it tells a defect from a good part, and no evidence of the field says it. Only a new training
    ends that, so the answer rests on the mark alone. A folder that cannot be read raises: that is no "no mark"."""
    try:
        os.stat(Path(project["models_dir"]) / model_id / finished_model.CHECK_FAILED)
    except FileNotFoundError:
        return None
    return LEARNING_UNCHECKED


def _learning(stops, given):
    return stops.once(("learning", given.model), lambda: learning_unchecked(stops.project, given.model))


def _change_watch(stops, given):
    """The drift watch, asked with what it said when this photo came in: a hold since then, also one that has ended, and
    an input that it does not vouch for now."""
    kept = given.intake
    if not isinstance(kept, dict) or not kept.get("input") or not isinstance(kept.get("driftSeen"), dict):
        return BASIS_UNKNOWN   # an earlier version kept nothing of it: what happened since cannot be told
    key = json.dumps([given.model, kept], sort_keys=True)
    record = dict(modelId=given.model, intake=kept)
    held = stops.once(("watch", key), lambda: drift_watch.closed_since_intake(
        stops.state, record, ledger=stops.ledger, gate=stops.gate))
    if not held:
        stops.watched[key] = record
    if stops.lasting and held in drift_watch.UNWATCHED and drift_watch.hold_since_arrival(
            stops.state, given.model, kept["driftSeen"]):
        return field_evidence.DRIFT_HOLD   # it stays held when the watch can vouch for the input again
    return held


# The questions of a line answer are asked with the WHOLE record: what was read when its photo arrived is kept there
# (``line_inference.Intake``, the numbers of what it was judged by).

def _capture(stops, given):
    return verdicts.CAPTURE_UNPROVEN if verdicts.capture_unproven(given.record) else None


def _refused(stops, given):
    """A line was refused this pass already and has sent the part to a person: it stays so when the stop ends."""
    from . import line_answers

    return line_answers.refusal(given.record)


def _line_basis(stops, given):
    from . import line_inference

    return line_inference.basis_changed(stops.project, stops.state, given.record)


def _line(stops, given):
    """Could a new request with this photo pass by itself now?"""
    from . import line_inference

    policy, key = given.record.get("policy") or {}, (given.record.get("lineKey") or {}).get("id")
    return stops.once(("line", given.model, key, json.dumps(policy.get("fieldConfig"), sort_keys=True)),
                      lambda: line_inference.automatic_pass_held(stops.project, stops.state, given.record, stops.ledger))


def _being_written(stops, given):
    from . import line_inference, line_stops

    announced = not stops.lasting and stops.once("being written", lambda: line_stops.waiting(stops.project))
    return line_inference.STOP_UNCONFIRMED if announced else None


def _stored_evaluation(stops, given):
    def held():
        facts = stops.evidence(given.model, "evaluation", lambda: designation.stored_pass_facts(stops.project, stops.state, given.model))
        criterion = designation.model_criterion(stops.project, stops.state, given.model, facts)
        # (What the drift watch holds is named by ``change_watch``, which every such pass was asked before.)
        return None if drift_watch.held_by_watch(criterion) else designation.held_reason(criterion)

    return stops.once(("evaluation", given.model), held)


def _region_evaluated(stops, given):
    return stops.once(("region", given.model), lambda: inspection_region.CHANGED_REASON if stops.evidence(
        given.model, "region", lambda: inspection_region.held(stops.project, given.model, stops.state)) else None)


def _field(stops, given):
    """What was found in the field since the model's pass."""
    if not given.config:
        return None

    def closed():
        config = dict(localization_gate.with_refusal(stops.project, field_evidence.current_controls(
                          given.config, stops.state, stream=(given.intake or {}).get("input"), enforce_designation=True)),
                      inputsKnown=stops.evidence(given.model, "inputs",
                                                 lambda: field_evidence.excluded_inputs(stops.project, given.model)[2]))
        gate = field_evidence.permission(config, field_evidence.read(stops.ledger, config["key"]))
        if field_evidence.held_on_evidence(gate):   # the release lock is asked last, by its own entry
            return gate["reason"] if gate["reason"] in MESSAGES else "pass_candidate_held"
        if field_reviews.recounting(stops.ledger):
            return field_evidence.CHECK_RUNNING

    return stops.once(("field", given.model, (given.intake or {}).get("input"),
                       json.dumps(given.config, sort_keys=True)), closed)


def _rejected(stops, given, *, picture_only=False):
    """A person's word against passing the same picture, in another inspection or on the line. A person's own pass is
    held for a defect opinion as well, but not for a pass of the same picture that only waits for its second person
    (that says nothing against the part)."""
    from . import carried, inspection

    deleted, known = stops.once("deleted", lambda: inspection.deleted_run_ids(stops.state)), stops.others
    if given.source == LINE:
        # The picture as the record kept it. The model's own pass is held by a reject of the same file name as well, as a
        # new request is; a person has looked at this photo.
        identifier, own = given.record["decisionId"], given.by == OWN
        seen = stops.ledger.execute("select pixels from mes.line_words where id=?", (identifier,)).fetchone()
        stops.pictures.update(seen or ())
        name = None
        if own and not picture_only:
            name = given.record.get("name")
            stops.names.add(name)
        word = carried.standing(stops.ledger, seen and seen[0], name, trial=False,
                                sorting=False, line=identifier, state=stops.state if own else None,
                                catalogue=stops.state, deleted=deleted, known=known)
        if picture_only and word.get("onlyWaits"):
            return None
        return (word.get("reason") or verdicts.CONFLICT) if verdicts.against_pass(word) else None
    pixels = given.pixels
    if not pixels:   # a record of an earlier version: the index of the same inspection may know it
        indexed = stops.ledger.execute("select pixels from mes.photo_decisions where run=? and pid=?", given.photo).fetchone()
        pixels = indexed[0] if indexed else None
    pixels = pixels or picture(store.v2_dir(stops.project) / "inspections" / given.photo[0] / str(given.photo[1]))
    stops.pictures.add(pixels)
    word = carried.standing(stops.ledger, pixels, None, trial=False, sorting=False, exclude=given.photo,
                            state=None if given.by == PERSON else stops.state, catalogue=stops.state, deleted=deleted,
                            known=known)
    if picture_only and word.get("onlyWaits"):
        return None   # a pass that waits for its second person: nobody objected (R308)
    return (word.get("reason") or verdicts.CONFLICT) if verdicts.against_pass(word) else None


def _release(stops, given):
    """This release lets no pass out that rests on the model alone, whatever the evidence says."""
    return None if release_gate.automatic_pass() else release_gate.AUTOMATIC_PASS_CODE


def _signal(stops, given):
    """A watch without a completion method cannot know that the file it read was complete: such a pass needs a person. One answer
    for the list, the counts, the outputs and the copies: what the settings of the inspection say about its watch
    (``watch.without_signal``). A pass of this version has that answer in its record. For an earlier one the inspection is
    asked, once for all its photos; where it is gone, only a photo that no watch took in is known to have been complete."""
    from . import watch
    said = given.judged.get("withoutSignal") if given.judged else None
    if type(said) is not bool:
        run, pid = given.photo
        said = stops.once(("signal", run), lambda: _way_of_intake(stops, run, pid, given.intake))
    return watch.NO_SIGNAL if said else None


def _way_of_intake(stops, run, pid, intake):
    from . import watch
    if isinstance(intake, dict) and intake.get("input") == drift_watch.RUN:
        return False   # its record says that no watch took the photo in: no file is opened for a sum
    path = store.v2_dir(stops.project) / "inspections" / run / "run.sqlite"
    try:
        info = path.stat()
        state = str(path), info.st_ino, info.st_size, info.st_mtime_ns
    except OSError:
        state = None
    if state not in _ways:
        with stops.originals():
            _, recipe, _ = stops._original(run, pid)
        if recipe is None or state is None:
            return True
        _ways[state] = watch.without_signal(recipe)
        while len(_ways) > 4096:
            _ways.pop(next(iter(_ways)), None)
    return _ways.get(state, True)


_ways = {}   # {the file of an inspection as it was read: did its photos come in without a signal}, so no list opens it twice


def _line_offered(stops, given):
    """This release answers no line, so no line pass of an earlier version leaves it, whoever gave it."""
    return None if release_gate.line() else release_gate.LINE_CODE


def _of(*sources, by):
    return frozenset((source, one) for source in sources for one in by)


LASTS = frozenset()   # none of its answers ends by itself


def evidence_lets(stops, record):
    """Does the field evidence leave this pass of a model standing? Only ``field_evidence`` and ``line`` read it."""
    given = stops._given(record)
    return (_line if given.source == LINE else _field)(stops, given) is None


# Asked in this order; the first that objects names the reason. ``basis`` stands before everything that reads ``judged``.
CONDITIONS = (
    Condition("not_repeated", _of(LINE, PHOTO, by=(REPEATED,)), _repeated, every=False, ends=LASTS),
    # The setting that asks for a second person is one of the settings, which a round compares.
    Condition("second_person", _of(PHOTO, by=(PERSON,)), _second_person, every=False, ends=LASTS),
    Condition("capture", _of(LINE, by=(OWN, PERSON)), _capture, every=False, ends=LASTS),
    Condition("refused", _of(LINE, by=(OWN, PERSON)), _refused, every=False, ends=LASTS),
    Condition("inspection_there", _of(PHOTO, by=(OWN, PERSON)), _inspection_there, every=False,
              ends=frozenset({record_recovery.UNAVAILABLE})),
    Condition("ledger_agrees", _of(PHOTO, by=(OWN, PERSON)), _ledger_agrees, every=False,
              ends=frozenset({record_recovery.BEHIND})),
    Condition("actions_read", _of(PHOTO, by=(OWN, PERSON)), _actions_read, every=False, ends=LASTS),
    Condition("unlinked_reject", _of(LINE, PHOTO, by=(OWN, PERSON)), _unlinked_reject, every=True, ends=LASTS),
    Condition("basis", _of(PHOTO, by=(OWN,)), _basis, every=False, ends=LASTS),
    Condition("settings", _of(PHOTO, by=(OWN,)), _settings, every=True, ends=LASTS),
    Condition("inspection_region", _of(LINE, PHOTO, by=(OWN,)), _region, every=True, ends=LASTS),
    # After the hidden region: that says more.
    Condition("line_basis", _of(LINE, by=(OWN,)), _line_basis, to_line=True, every=True, ends=LASTS),
    # After ``line_basis``, which names another operating model or a changed criterion first.
    Condition(MODEL_FILES, _of(LINE, PHOTO, by=(OWN,)), _model_files, to_line=True, every=True,
              ends=frozenset({model_binding.UNCONFIRMED})),
    # Before every question about evidence (``line``, ``stored_evaluation``, ``field_evidence``): more of it does not help here.
    Condition("learning_check", _of(LINE, PHOTO, by=(OWN,)), _learning, every=True, ends=LASTS),
    Condition("line", _of(LINE, by=(OWN,)), _line, every=True, ends=LASTS),   # before the hold: it names a confirmed miss, for one
    Condition("change_watch", _of(LINE, PHOTO, by=(OWN,)), _change_watch, to_line=True, every=True,
              # A hold lasts until a person ends it, and still holds the passes given before it then. That the watch cannot
              # vouch for the input ends with its next round or with new photos (NO_REFERENCE: also with a check that runs).
              ends=frozenset(drift_watch.UNWATCHED)),
    Condition("being_written", _of(LINE, by=(OWN,)), _being_written, to_line=True, every=True,
              ends=frozenset({"stop_unconfirmed"})),
    Condition("stored_evaluation", _of(PHOTO, by=(OWN,)), _stored_evaluation, every=True, ends=LASTS),
    Condition("region_evaluated", _of(PHOTO, by=(OWN,)), _region_evaluated, every=True, ends=LASTS),
    Condition("field_evidence", _of(PHOTO, by=(OWN,)), _field, every=True, ends=frozenset({field_evidence.CHECK_RUNNING})),
    Condition("rejected_elsewhere", _of(LINE, PHOTO, by=(OWN, PERSON)), _rejected, every=False, ends=LASTS),
    # After what people said: that is about this photo, and this about how the folder is watched.
    Condition("completion_signal", _of(PHOTO, by=(OWN,)), _signal, every=False, ends=LASTS),
    # Last: every reason above is one a person can act on.
    Condition("release", _of(LINE, PHOTO, by=(OWN,)), _release, every=True, ends=LASTS),
    Condition("line_offered", _of(LINE, by=(OWN, REPEATED, PERSON)), _line_offered, to_line=True, every=False,   # it has no file
              ends=LASTS),
)

# What needs the file of the inspection, and what needs what the photo was judged by (``Pass.judged``, ``Pass.intake``). While
# somebody writes the file, every other condition is asked all the same (``Stops._without_the_file``).
OF_THE_FILE = frozenset({"inspection_there", "actions_read"})
OF_WHAT_JUDGED = frozenset({"basis", "settings", "inspection_region", MODEL_FILES, "change_watch", "completion_signal"})

# The answers that end by themselves, with the one that any question gives when something cannot be read now.
ENDING = frozenset({UNREADABLE}).union(*(condition.ends or () for condition in CONDITIONS))

# EVERY REASON BY WHICH AN EXIT CAN SAY RE-CHECK, and of what it says it. When a pass ends its file has to leave the pass
# folder. What ends one record is followed by whoever writes it (``live_copies.take_back``). What ends EVERY pass of a model or
# of the project is asked in each round of the loop (``live_copies._rests_on``), and each such reason has a case in
# ``test_every_shared_reason_ends_in_a_round_2026_12_25.py``. A reason that is not here fails a test there.
# TWO LIMITS, both in ``docs/manual/limits.md``. Settings that are LOST end every pass in the second round, not in the next one:
# one busy moment ends nothing (``settings_round``), so up to about 125 s. What ends the passes of ONE INSPECTION is not asked in
# each round, because that would open every inspection: its files leave with the comparison of all of them in its turn.
EVERY = "every pass of a model or of the project"
INSPECTION = "every pass of one inspection"
RECORD = "one record"
ANSWER = "one answer to a line, which has no file"
REASONS = {
    **dict.fromkeys((
        # the settings: what the photo was judged by, and who has to confirm it
        "normal_label_required", "normal_label_changed", "pass_rule_changed", "model_not_designated", SECOND_PERSON, UNREADABLE,
        inspection_region.HIDDEN_REASON, inspection_region.CHANGED_REASON, inspection_region.UNREADABLE_REASON,
        *field_evidence.DRIFT_REASONS, field_evidence.REENTRY_REASON,           # the change watch: a hold, or it cannot vouch
        model_binding.REASON, model_binding.UNCONFIRMED,                        # the files of the operating model
        LEARNING_UNCHECKED,                                                     # its training was never checked
        release_gate.AUTOMATIC_PASS_CODE,                                       # what this release opens at all
        "pass_candidate_held", "label_added_after_training",                    # evaluation and labels
        *field_evidence.MODEL_STOPS, "miss_bound_exceeded", "unverifiable_inputs",   # what was found in the field since
        record_recovery.UNLINKED), EVERY),
    **dict.fromkeys((record_recovery.UNAVAILABLE, record_recovery.BEHIND), INSPECTION),
    **dict.fromkeys((verdicts.CAPTURE_UNPROVEN, "line_pass_not_released", release_gate.LINE_CODE, "not_delivered", "no_photo", "photo_incomplete",
                     "unsupported_format", "derived_image", "synthetic", "invalid_request_key", "answer_unconfirmed",
                     "same_photo_other_part"), ANSWER),
    # Individual inspection results, including failures kept by line_inference.record_line.
    **dict.fromkeys(("model_deleted", "not_found", "line_model_mode", "enhancement_mismatch", "unsupported_model",
                     "learned_enhancement_requires_review", "calibration_processing_failed",
                     "insufficient_good_score_variation"), RECORD),
    **dict.fromkeys((
        BASIS_UNKNOWN, UNMATCHED, stored_values.UNREADABLE, NOT_CARRIED, verdicts.CONFLICT, verdicts.DISPUTED, verdicts.DELETED_REJECT, "changed_evidence", "source_decision_changed",
        "source_decision_waiting", "decision_undone", "first_answer_unknown", "legacy_history", "record_damaged", "settlement_open",
        "region_defect", "drift_recheck", "unverified_source", "restored_pass_held", "operator_decision", "duplicate_content", "sorted_by_model", "no_verdict",
        # Said while the photo is judged, or written into its record by an upgrade: such a photo was no pass from then on.
        # (Of an earlier pass the first one is only the answer until the count is done: ``Stops.momentary``.)
        field_evidence.CHECK_RUNNING, "field_confirmation", "inherited_review", "reject_suspended", "reject_sample", "audit_sample", "trial_run",
        "anomaly_review_band",
        "anomaly_no_reject", "suspected_capture_fault", "low_confidence", "too_large", "processing_failed", "unreadable",
        "replaced_before_inspection", "removed_before_inspection", "stopped_before_inspection", "stopped_without_copy",
        "kept_photo_unused", "secured_copy_changed", "no_completion_signal", "automatic_pass_suspended", "automatic_pass_override_revoked", "unverified_empty_detection", "box_limit",
        "outside_inspection_region", "independent_defect_missed", "no_independent_defect_check", "calibration_defect_missed",
        "model_evidence_unavailable", "legacy_model_inputs", "legacy_model_reviewed", "engine_error", "training_history_unavailable",
        "model_not_ready", "inference_busy", "commissioning_closed", "timeout", *INPUT_GUIDANCE), RECORD),
}


# The conditions of a line pass that read its picture, its time or what was said of it: the same under all settings.
_OF_THE_RECORD = frozenset({"capture", "refused", "change_watch", "rejected_elsewhere"})


def line_passes_return(project, now, then):
    """Would a pass that the model gave on the line, held under the settings ``now``, be one again under ``then``? Asked
    before the assistant offers a change of the settings. A photo of an inspection never returns so: its settings are
    compared by their numbers (``_settings``), while a line record is asked what a new request would be. A ledger with
    more records than such a question may read (``pass_releases.BOUND``) is not read: the answer is yes there."""
    from . import decision_records, pass_releases

    directory = store.v2_dir(project)
    if not (directory / decision_records.FILE).is_file():
        return False
    if pass_releases.many(project):
        return True
    with decision_records.connection(directory) as db:
        # One record answers for all that were judged by the same: the latest, which a later designation stops last.
        # Whether something else holds that one record is left out, and what holds it only until it ends by itself is no
        # stop under ``then``: the answer is yes rather than no.
        same = ",".join(f"json_extract(body,'$.{name}')" for name in (
            "modelId", "policy", "lineKey.id", "modelFingerprint", "designationRevision", "normalRevision",
            "passRuleRevision", "regionRevision"))
        rows = db.execute(f"""select body,max(at) from mes.decisions where json_valid(body)
                              and json_extract(body,'$.source')='api' and json_extract(body,'$.verdict')=?
                              and json_extract(body,'$.humanVerdict') is null group by {same}""",
                          (verdicts.LABEL["OK"],)).fetchall()
        before, after = Stops(project, now, db, lasting=True), Stops(project, then, db, lasting=True)

        def held(stops, record):
            return stops._asked(lambda: stops._first(stops._given(record), leaving=_OF_THE_RECORD))

        return any(held(before, record) and (held(after, record) or UNREADABLE) in ENDING
                   for record in (json.loads(row[0]) for row in rows))


def picture(path):
    """The identity of a photo whose inspection kept none (an earlier version), read from the photo itself."""
    found = path.stat()
    return _picture(str(path), found.st_mtime_ns, found.st_size)


@lru_cache(maxsize=4096)
def _picture(path, changed, size):
    from .inspection_evidence import pixel_identity

    return pixel_identity(Path(path).read_bytes())


_said = set()    # project stores whose unreadable settings are in the log since they were read last
_not_started = set()   # project stores whose start raised (``unstarted``): nobody compared what a pass of theirs needs
_beginning = set()     # project stores whose start is under way: nothing becomes a pass outside before all its steps are made
_unread = {}     # project store -> [since when the loop finds its settings unreadable, how many rounds in a row]


def not_started(key):
    _not_started.add(key)


def started(key):
    _not_started.discard(key)


def beginning(key):
    _beginning.add(key)


def begun(key):
    _beginning.discard(key)


def starting(project):
    """Is a start of the project under way? Its records are compared then, and what is no pass any more leaves the pass
    folder; but no file enters it and no receiver is told of a pass before the last step of the start was made."""
    return str(store.v2_dir(project)) in _beginning


def known(directory):
    """What only the memory of the service says of the passes of this project (``at_rest.by_heart``)."""
    key = str(directory)
    return key in _not_started, key in _beginning, _unread.get(key, (None, 0))[1] > 1


def forget(root):
    """The service starts again for the projects of this folder."""
    for keys in (_not_started, _beginning):
        for key in [key for key in list(keys) if Path(key).resolve().is_relative_to(root)]:
            keys.discard(key)


def settings_read(project):
    """``settings_kept``, where a file that cannot be read is an answer too: no. So is a project whose start raised."""
    key = str(store.v2_dir(project))
    if key in _not_started:
        return False
    try:
        kept = settings_kept(project)
    except (OSError, ValueError, KeyError, TypeError, AttributeError, sqlite3.Error, ApiV2Error):
        if key not in _said:   # asked for every pass: said once
            _said.add(key)
            logging.exception("The settings of a project could not be read")
        return False
    _said.discard(key)
    return kept


def settings_round(project, *, start=False):
    """One look in each round of the loop (``live_copies.retry_waiting``), and at the comparison of a start. A file can be
    unreadable for one busy moment: that holds what is asked just then and changes nothing that was given. From the second
    round in a row, and at a start at once, the settings are LOST (``settings_lost``). True: that begins or ends now."""
    key = str(store.v2_dir(project))
    if settings_read(project):
        return (_unread.pop(key, None) or (None, 0))[1] > 1
    found = _unread.setdefault(key, [datetime.now(timezone.utc).isoformat(), 0])
    before, found[1] = found[1], 2 if start else found[1] + 1
    return before < 2 <= found[1]


def settings_lost(project):
    """Every pass of the project is a re-check then in what was given before as well: its files leave the pass folder
    (``live_copies.compare``) and the receiver of its notices is told (``notice_follow``), until they are read again."""
    return unread_since(project) is not None and not settings_read(project)


def unread_since(project):
    """Since when the settings are lost, as the last round of the loop found them."""
    since, rounds = _unread.get(str(store.v2_dir(project)), (None, 0))
    return since if rounds > 1 else None


def settings_kept(project):
    """Are the project's settings there to be read? Any reading of lost settings (a page of the project is enough)
    leaves an empty catalogue behind, which holds nothing and asks for no second person. A project that gave a pass
    has a model, so a catalogue without any is not its own. Settings that can be read and are no object are none."""
    directory = store.v2_dir(project)
    catalogue = directory / "catalog.sqlite"
    if os.path.lexists(catalogue):   # what is there and is no file cannot be read; it is not missing
        with closing(sqlite3.connect(catalogue.resolve().as_uri() + "?mode=ro", uri=True)) as db:
            kept = db.execute("select case when json_valid(body) then json_type(body) end,body from meta").fetchone()
            # The reader of the product itself decides what SQLite refuses: the NaN that it writes and reads.
            if kept and (kept[0] or type(json.loads(kept[1]))) not in ("object", dict):
                raise ValueError("The settings of a project are an object")
            return kept is not None and db.execute("select 1 from jobs limit 1").fetchone() is not None
    file = store.state_file(project)
    return file.is_file() and bool(json.loads(file.read_text(encoding="utf-8")).get("jobs"))
