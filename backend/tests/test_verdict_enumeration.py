"""Enumeration of the verdict rules (crosscheck sections 12 and 14).

Sequences of actions by two reviewers and a manager are generated from these starts: the model's first
result (pass, review, reject), a repeated decision whose original can be rejected, a line record (the
model's pass, a repeat, a review), and histories an earlier version left (``LEGACY_PHOTOS``,
``LEGACY_LINES``: an undo that version stored as what stood after it, a pass over someone else's reject,
a kept reject, a second person's disagreement, a decision without history, an entry that cannot be read,
one person's double confirmation, a confirmed repeat whose link was dropped). After every step the safety
invariants are asserted:

1. no pass while a reject stands that its own author has neither taken back nor changed and that no manager
   settled (a pass by anyone else is a disagreement with it), nor while a disagreement with a pass stands
   that way, nor while a dispute or a return of a repeat stands that no later decision settled;
2. no automatic pass after any person's action (a repeated decision is a person's, and stands only while
   its original does);
3. a line answer, and a new inspection of the same picture, says pass only when what stands is a pass
   (also after a person rejected the same picture in a folder inspection);
4. everything that waits for a person is in the review queue;
5. what is stored equals what a fresh rebuild from the history gives.

Two tiers. ``test_every_sequence_*`` runs the derivation itself (``verdicts``, the action rules of the
decision route and the line confirmation, the index rule) over every sequence up to ``DEPTH`` (six) steps
from every start above. After each step of a line record the line also sends its request again. Each
state is also derived again after a restore of an earlier step's history (photos) or ledger (lines). That
tier is pure and fast, and its check of 5 compares the derivation with itself: the real tier is where 5
means something.

``test_real_stack_*`` drives the same actions through the routes, the stored inspection, the ledger, the
review queue and the line's resend with the photo's bytes and file name, and checks after every step:

- an inspected photo the model passed: every sequence up to ``REAL_PHOTO_DEPTH`` (four) steps, with the
  second person's disagreement and the manager's settlement;
- a photo that repeats a person's pass: two steps, with the original rejected;
- histories an earlier version left in an inspection, read by the first start after the upgrade: two steps
  from each (no second check: that version's decisions were never sampled);
- a line record: ``REAL_DEPTH`` (three) steps from the model's pass, two from each earlier version's record
  except the confirmed repeat (it needs its original's inspection; the pure tier and
  test_review_verdict_fourth_fixes_2026_12_20 generate it), with a person's reject of the same picture in a
  folder inspection. The project only answers the line until such a reject, and its earlier version's
  records are derived by the service's first start after the upgrade, before any request.

After the last step: a restart; a restore of the backup taken after the first step; a restore of a backup
whose ledger is a step behind its inspections (copied while the second step was written); and the latest
state read by a first start after an upgrade while another program holds the inspection's file locked
(photos); a restart and a restore of the ledger as it was after the first step (lines). Restores of other
steps, concurrent requests and restarts between steps are not generated here.

Symmetric cases are pruned: the first person to act is always the first reviewer, and an action the
product refuses (the 409 of an undo with nothing to take back, a second opinion on one's own decision, a
second rejection of an original already rejected, a settlement with nothing to settle) ends that branch.
"""
from __future__ import annotations

import copy
from datetime import datetime, timedelta, timezone
import itertools
import json
import sqlite3
import time

import pytest

from backend.api.v2 import access, carried, decision_records, inspection, line_inference, review_claims, store, verdicts
from backend.api.v2.errors import ApiV2Error
from backend.tests.photo_shown import keep_line_photo, look, look_line
from backend.tests.test_crosscheck_verdict import stored_evaluation_pass  # noqa: F401  (autouse fixture)
from backend.tests.test_team_server import team  # noqa: F401  (fixture)

DEPTH = 6
PEOPLE = ("alice", "bob")
MANAGER = "carol"
PASS_WORDS = ("OK",)


# ------------------------------------------------------------------ inspected photos (pure tier)

def _base(kind):
    common = dict(kind="base", known=True, decision=None, reviewer=None, reviewedAt=None, source=None,
                  sorting=False, needsReview=False, blockOnUndo=False, previousDecision=None, returnedFor=None)
    if kind == "model_pass":
        return dict(common, verdict="OK")
    if kind == "model_review":
        return dict(common, verdict="REVIEW")
    if kind == "model_reject":
        return dict(common, verdict="NG")
    if kind == "repeat_pass":
        return dict(common, verdict="REVIEW", decision="OK", reviewer="origin", reviewedAt="t0",
                    source=dict(sourceRun="s" * 32, sourcePhotoId=1, sourceSorting=False))
    if kind == "unknown_pass":
        # An earlier version did not record the photo before people acted (``photo_history.History``).
        return dict(common, known=False, verdict="OK")
    raise ValueError(kind)


def _row(rev, actor, kind, **fields):
    return dict(rev=rev, actor=actor, at=f"old{rev}", seq=None, kind=kind, sorting=False, **fields)


# Histories an earlier version left, as ``photo_history.History`` reads its rows: the start of a path
# (RV4-6). Its decision rows carry no action kind (``unverified``: one may have been a repeat's first row);
# an undo row of that version said what stood after it, which stands as it was stored (``legacy``).
LEGACY_PHOTOS = {
    # alice rejected and bob passed over it: that version recorded the pass as a plain decision.
    "legacy_override": ("model_review", [_row(1, "alice", verdicts.DECIDE, verdict="NG", unverified=True),
                                         _row(2, "bob", verdicts.DECIDE, verdict="OK", unverified=True)]),
    # alice rejected and took it back: that version returned the model's pass (RV3-1).
    "legacy_undo": ("model_pass", [_row(1, "alice", verdicts.DECIDE, verdict="NG", unverified=True),
                                   _row(2, "alice", verdicts.LEGACY, state=dict(decision=None, verdict="OK"))]),
    # alice rejected, bob took the reject back: that version stored bob's state with the reject kept.
    "legacy_kept_reject": ("model_pass", [_row(1, "alice", verdicts.DECIDE, verdict="NG", unverified=True),
                                          _row(2, "bob", verdicts.LEGACY, state=dict(decision="NG", reviewer="alice"))]),
    # alice passed (perhaps the first row of a repeat), and a second person disagreed in that version.
    "legacy_disagreed": ("model_review", [_row(1, "alice", verdicts.DECIDE, verdict="OK", unverified=True),
                                          _row(2, "bob", verdicts.DISAGREE, verdict="OK", via="second")]),
    # a decision that left no history in that version, on a photo it did not record.
    "legacy_unknown": ("unknown_pass", [_row(1, "alice", verdicts.DECIDE, verdict="OK", unverified=True)]),
}


def photo_passes(out, base):
    """What a count, a report and the line read as a pass."""
    if out["needsReview"]:
        return False
    if out["decision"] is not None:
        return out["decision"] in PASS_WORDS
    return base["verdict"] == "OK"


def _undone(events):
    """Independent of ``verdicts.fold``: the actions their own author took back."""
    by_rev = {event["rev"]: event for event in events}
    return {event["target"] for event in events
            if event["kind"] == verdicts.UNDO and event.get("target") in by_rev
            and by_rev[event["target"]].get("actor") == event.get("actor")
            and by_rev[event["target"]]["kind"] in (verdicts.DECIDE, verdicts.AGREE, verdicts.DISAGREE, verdicts.SETTLE)}


def _legacy_rejects(state):
    """What an earlier version stored, read as a reject (its own fields, not ``verdicts.objects``)."""
    state = state or {}
    return bool((state.get("decision") == "NG" and not state.get("sorting")) or state.get("humanVerdict") == "NG"
                or state.get("verdict") == "불합격")


def reject_stands(events):
    """Rule 1, read from the raw history, independently of ``verdicts.fold``. Does something stand against a
    pass: a reject, or a disagreement with a pass (not a pass given again while a dispute stood, which is that
    person's pass, R5-15), that its own author has neither taken back nor changed
    by a later decision of their own and that no later settlement settled; or a dispute of a reject, or a
    return of a repeat, that no later pass that still stands (or settlement) followed?

    What an earlier version stored after an entry this version cannot read (``legacy``) replaces everything
    before it: a reject it stored is a reject of the person it names (or of that entry's author)."""
    barrier = max((index for index, event in enumerate(events) if event["kind"] == verdicts.LEGACY), default=None)
    if barrier is not None:
        legacy = events[barrier]
        state = legacy.get("state") or {}
        events = ([dict(legacy, kind=verdicts.DECIDE, verdict="NG", actor=state.get("reviewer") or legacy.get("actor"))]
                  if _legacy_rejects(state) else []) + events[barrier + 1:]
    undone = _undone(events)
    live = [(index, event) for index, event in enumerate(events) if event["rev"] not in undone and event["kind"] in (
        verdicts.DECIDE, verdicts.AGREE, verdicts.DISAGREE, verdicts.RETURN, verdicts.SETTLE)]

    def later(index):
        return [event for position, event in live if position > index]

    def settled(index):
        return any(event["kind"] == verdicts.SETTLE for event in later(index))

    for index, event in live:
        kind, verdict = event["kind"], event.get("verdict")
        if (kind == verdicts.DECIDE and verdict == "NG") or (
                kind == verdicts.DISAGREE and verdict in PASS_WORDS and event.get("via") != "decide"):
            # A person's word against passing: only its author or a manager ends it.
            # A later decision of the author's own ends it, also a pass that was recorded as a disagreement
            # because someone else's word against passing stood then.
            if not settled(index) and not any(
                    (other["kind"] == verdicts.DECIDE or (other["kind"] == verdicts.DISAGREE and other.get("via") == "decide"))
                    and other.get("actor") == event.get("actor") for other in later(index)):
                return True
        elif kind in (verdicts.DISAGREE, verdicts.RETURN):
            if not settled(index) and not any(
                    other["kind"] in (verdicts.DECIDE, verdicts.AGREE) and other.get("verdict") in PASS_WORDS
                    and not other.get("pending") for other in later(index)):
                return True
        elif kind == verdicts.SETTLE and verdict == "NG" and not settled(index):
            return True
    return False


def person_acted(events):
    return any(event["kind"] in (verdicts.DECIDE, verdicts.AGREE, verdicts.DISAGREE, verdicts.UNDO, verdicts.SETTLE)
               for event in events)


class Photo:
    """One inspected photo: its history, its stored state and the facts it is derived over."""

    def __init__(self, base):
        base, prefix = LEGACY_PHOTOS.get(base, (base, []))
        self.base = _base(base)
        self.events = [dict(rev=1, kind=verdicts.CARRIED, actor="origin")] if self.base["source"] else []
        self.events += copy.deepcopy(prefix)
        self.source_ok = True
        self.seq = 0
        self.stored = self.derive()

    def derive(self):
        return verdicts.photo(self.base, self.events, dict(withdrawn=False, hold=False, seq=None))

    def append(self, **event):
        self.seq += 1
        event.update(rev=(self.events[-1]["rev"] if self.events else 0) + 1, seq=self.seq, at=f"t{self.seq}")
        self.events.append(event)

    def act(self, action):
        """Apply one action as the decision route does; False when the product refuses it."""
        name = action[0]
        previous = self.stored["decision"]
        if name == "decide":
            _, user, verdict = action
            # As the decision route (``inspection.photo_action``): a pass over someone else's standing reject
            # is a disagreement with it; a pass that confirms the repeated one keeps following its original.
            kind, target, disputed = verdicts.decide_action(verdicts.fold(self.events), user, verdict)
            if kind == verdicts.DISAGREE:
                self.append(kind=kind, actor=user, target=target, verdict=disputed, sorting=False, via="decide",
                            opinion=verdict)
            else:
                confirms = (dict(sourceRun=self.base["source"]["sourceRun"]) if self.base["source"]
                            and verdict == self.base["decision"] and verdicts.fold(self.events)["returned"] is None
                            else None)
                self.append(kind=verdicts.DECIDE, actor=user, verdict=verdict, sorting=False, confirms=confirms)
        elif name == "settle":
            _, user, verdict = action
            if not verdicts.unsettled(verdicts.fold(self.events)):
                return False   # the route's 409 nothing_to_settle
            self.append(kind=verdicts.SETTLE, actor=user, verdict=verdict, sorting=False, reason="정리")
        elif name in ("undo", "disagree"):
            user = action[1]
            standing = verdicts.fold(self.events)
            found = inspection.undo_target(standing, self.base, user, previous)
            if found is None:
                return False
            kind, target, verdict, sorting = found
            if name == "disagree":
                # The second check: only a different person is asked, about a decision that stands. A
                # manager's settlement is not drawn for it (it settles a disagreement of two people).
                if (standing["top"] is None or standing["top"].get("actor") == user
                        or standing["top"].get("kind") == verdicts.SETTLE):
                    return False
                kind = verdicts.DISAGREE
            event = dict(kind=kind, actor=user, target=target)
            if kind == verdicts.DISAGREE:
                event.update(verdict=verdict, sorting=sorting, via="second" if name == "disagree" else "undo")
            self.append(**event)
            after = verdicts.fold(self.events)
            if (kind == verdicts.UNDO and after["kind"] == "decided" and verdicts.passes(after["decision"])
                    and not self.source_ok):
                # Rule 6: the same picture was rejected elsewhere (the original of this repeat) when the undo
                # brought a pass back.
                self.events[-1]["held"] = dict(sourceRun=self.base["source"]["sourceRun"], decision="NG")
        elif name == "source_rejected":
            if not self.base["source"] or not self.source_ok:
                return False
            self.source_ok = False
            if self.derive()["sourceRun"] or self.derive()["confirms"]:
                # The repeat, or a person's confirmation of it, is taken back (``carried.return_to_review``).
                self.append(kind=verdicts.RETURN, actor="server", reason=verdicts.SOURCE_CHANGED,
                            previous=dict(self.base["source"], decision=self.base["decision"]))
        else:
            raise ValueError(name)
        out = self.derive()
        if out["sourceRun"] and not self.source_ok:
            # The undo brought back a repeat whose original no longer stands: taken back in the same commit.
            self.append(kind=verdicts.RETURN, actor="server", reason=verdicts.SOURCE_CHANGED)
            out = self.derive()
        self.stored = out
        return True

    def check(self, path):
        out = self.stored
        assert out == self.derive(), path   # 5: stored is what a rebuild from the history gives
        passing = photo_passes(out, self.base)
        if passing:
            assert not reject_stands(self.events), (path, out)                                   # 1
            if person_acted(self.events):
                assert out["decision"] is not None, (path, out)                                  # 2
        if out["sourceRun"]:
            assert self.source_ok, (path, out)                                                   # 2
        own, disputes, copies = carried.index_rows("r", 1, "x.png", dict(pixels="p", fingerprint="f"), out, False)
        offered = [row for row in own if row[4] in PASS_WORDS and not disputes] + [row for row in copies if row[5] in PASS_WORDS]
        if offered:
            assert passing, (path, out, own, disputes)                                           # 3
        if out["disputedDecision"] is not None:
            assert disputes and own and own[0][4] == out["disputedDecision"], (path, out)        # a dispute weighs
        waiting = out["needsReview"] or (out["decision"] is None and self.base["verdict"] == "REVIEW")
        if waiting:
            assert not passing, (path, out)   # 4: what waits for a person is queued and no pass


PHOTO_ACTIONS = ([("decide", person, verdict) for person in PEOPLE for verdict in ("OK", "NG")]
                 + [("undo", person) for person in PEOPLE] + [("disagree", person) for person in PEOPLE]
                 + [("settle", MANAGER, "OK"), ("source_rejected",)])


def _canonical(path, action, people=PEOPLE):
    """Prune the reviewers' symmetry: the first person to act is always the first reviewer."""
    acted = [step[1] for step in path if len(step) > 1 and step[1] in people]
    return acted or len(action) < 2 or action[1] not in people or action[1] == people[0]


def _walk_photos(base):
    count = 0
    snapshots = []

    def walk(state, path):
        nonlocal count
        count += 1
        state.check(path)
        snapshots.append((len(path), copy.deepcopy(state)))
        if len(path) == DEPTH:
            return
        for action in PHOTO_ACTIONS:
            if not _canonical(path, action):
                continue
            nxt = copy.deepcopy(state)
            if nxt.act(action):
                walk(nxt, path + [action])
        # A restore of a backup taken at any earlier step of this path: the inspection's history as it was
        # then, everything else derived from it again (the index, the queue, what a repeat may say).
        for step in range(len(path)):
            restored = _replay(base, path[:step])
            restored.stored = restored.derive()
            restored.check(path + [("restore", step)])

    walk(Photo(base), [])
    return count


def _replay(base, path):
    state = Photo(base)
    for action in path:
        assert state.act(action)
    return state


def test_every_sequence_of_actions_on_an_inspected_photo_keeps_the_verdict_rules():
    started = time.monotonic()
    counts = {base: _walk_photos(base) for base in ("model_pass", "model_review", "model_reject", "repeat_pass",
                                                    *LEGACY_PHOTOS)}
    assert all(count > 1000 for count in counts.values()), counts
    print("photo sequences checked:", counts, f"{time.monotonic() - started:.1f}s")


# ------------------------------------------------------------------ the two-person check of an inspected photo

CHECK_DEPTH = 5
RUN = "a" * 32
COPY_RUN = "c" * 32
_T0 = datetime(2026, 1, 1, tzinfo=timezone.utc)


def _at(clock):
    return (_T0 + timedelta(minutes=clock)).isoformat()


class CheckedPhoto(Photo):
    """An inspected photo with the two-person check (R5-1, R5-2): the project's percentage and its record of
    changes, a second person's agreement, and a repeat of the photo's decision in another inspection. Whether a
    person's pass waits is what the product derives (``review_claims.inspection_check_outcome`` over the record
    of changes); whether the repeat still stands is ``carried.supported`` over the ledger the decisions give."""

    def __init__(self, base):
        self.percent = 0
        self.trail = []
        self.results = {}
        self.copied = False
        self.waited = set()   # revisions of a person's pass that waited at some step
        super().__init__(base)

    def append(self, **event):
        super().append(**event)
        self.events[-1]["at"] = _at(self.seq)

    def state(self):
        return dict(secondCheckPercent=self.percent, accessHistory=list(self.trail), reviewResults=dict(self.results))

    def decision(self):
        """The person's decision that stands and that the check asks about (a journal decision row)."""
        standing = verdicts.fold(self.events)
        event = standing["decision"] if standing["kind"] == "decided" else None
        return event if event is not None and event["kind"] == verdicts.DECIDE else None

    def outcome(self):
        event = self.decision()
        if event is None:
            return None
        row = dict(pid=1, revision=event["rev"], event="decision", decision=event["verdict"], actor=event["actor"],
                   at=event["at"])
        return review_claims.inspection_check_outcome(self.state(), RUN, row)

    def counted(self):
        """A pass in every count and copy: what stands passes and is not a person's pass waiting for its second."""
        event = self.decision()
        return photo_passes(self.stored, self.base) and not (
            event is not None and verdicts.passes(event) and self.outcome() in review_claims.UNCONFIRMED)

    def act(self, action):
        name = action[0]
        if name == "percent":
            if action[1] == self.percent:
                return False
            self.seq += 1
            self.trail.append(dict(event=access.PERCENT_EVENT, at=_at(self.seq), previous=self.percent,
                                   current=action[1]))
            self.percent = action[1]
            return True
        if name == "agree":
            # The second person's agreement (``review_queue``): only with a person's decision that waits.
            event, user = self.decision(), action[1]
            if event is None or self.outcome() != "pending" or user == event["actor"]:
                return False
            drawn = review_claims.second_key("inspection", f"{RUN}-1", event["rev"],
                                             review_claims.draw_percent(self.state(), event["at"]))
            key = f"second/{drawn}"
            self.seq += 1
            self.results[key] = dict(who=user, action="agree", kind="second", source="inspection", id=key, item=key,
                                     run=RUN, photoId="1", decision=event["verdict"], firstReviewer=event["actor"],
                                     at=_at(self.seq))
            return True
        if name == "copy":
            # Another inspection repeats this photo's decision: only a person's pass that counts (``carried.apply``).
            if self.copied or self.decision() is None or not self.counted():
                return False
            self.copied = True
            return True
        return super().act(action)

    def ledger(self):
        db = sqlite3.connect(":memory:")
        db.row_factory = sqlite3.Row
        db.execute("attach ':memory:' as mes")
        db.execute("create table if not exists mes.decisions(id text primary key, body text)")
        carried.schema(db)
        own, disputes, _ = carried.index_rows(RUN, 1, "x.png", dict(pixels="p", fingerprint="f"), self.stored, False)
        db.executemany("insert into mes.photo_decisions values(?,?,?,?,?,?,?,?,?)", own)
        db.executemany("insert or ignore into mes.photo_disputes values(?,?)", [row[:2] for row in disputes])
        db.execute("insert into mes.carry_runs(run) values(?)", (RUN,))
        event = self.decision()
        record = dict(source="run", runId=RUN, rowId=1, humanVerdict=self.stored["decision"], overrideHistory=[
            dict(pid=1, event="decision", decision=event["verdict"], revision=event["rev"], actor=event["actor"],
                 at=event["at"])] if event else [])
        db.execute("insert into mes.decisions values(?,?)", (f"{RUN}-1", json.dumps(record)))
        return db

    def check(self, path):
        super().check(path)
        event = self.decision()
        outcome = self.outcome()
        if event is not None and verdicts.passes(event):
            if outcome in review_claims.UNCONFIRMED:
                self.waited.add(event["rev"])
            elif event["rev"] in self.waited:
                # R5-1: a decision that waited once waits until a different person agrees, whatever the
                # percentage did since.
                assert outcome == "agreed", (path, outcome, self.percent)
        if outcome == "agreed":
            check = next(iter(r for r in self.results.values() if r["firstReviewer"] == event["actor"]), None)
            assert check and verdicts.two_people(check["firstReviewer"], check["who"]), (path, check)
        if self.copied:
            # R5-2: a repeat stands only while its original is a pass that counts.
            db = self.ledger()
            try:
                stands = carried.supported(db, (COPY_RUN, 1, RUN, 1, "p", "OK", 0, 0), (), state=self.state()) is None
            finally:
                db.close()
            if stands:
                assert self.counted(), (path, self.stored, outcome)


CHECK_ACTIONS = ([("decide", person, verdict) for person in PEOPLE for verdict in ("OK", "NG")]
                 + [("undo", person) for person in PEOPLE] + [("agree", person) for person in PEOPLE]
                 + [("percent", 100), ("percent", 0), ("copy",)])


def _walk_checked(base):
    count = 0

    def walk(state, path):
        nonlocal count
        count += 1
        state.check(path)
        if len(path) == CHECK_DEPTH:
            return
        for action in CHECK_ACTIONS:
            if not _canonical(path, action):
                continue
            nxt = copy.deepcopy(state)
            if nxt.act(action):
                walk(nxt, path + [action])

    walk(CheckedPhoto(base), [])
    return count


def test_every_sequence_with_the_two_person_percentage_and_a_repeat_keeps_the_rules():
    """Confirm at 0%, a copy, a raise to 100%, a lower to 0%, a second person's agreement and the undo, in every
    order up to ``CHECK_DEPTH`` steps (R5-1, R5-2): a pass that waited once never counts again before a different
    person agrees, and a repeat never stands on a pass that does not count."""
    started = time.monotonic()
    counts = {base: _walk_checked(base) for base in ("model_pass", "model_review")}
    assert all(count > 1000 for count in counts.values()), counts
    print("two-person check sequences checked:", counts, f"{time.monotonic() - started:.1f}s")


# ------------------------------------------------------------------ line records (pure tier)

def _line_item(kind, names=None):
    item = _line_kind(kind)
    for entry in item["overrideHistory"]:
        if isinstance(entry, dict) and names:   # the people of the real tier
            entry["actor"] = names.get(entry["actor"], entry["actor"])
    return item


def _line_kind(kind):
    item = dict(decisionId="L", source="api", project="p", time="t0", modelId="model", name="part.png",
                overrideHistory=[], regions=[], policy={})
    if kind == "model_pass":
        return dict(item, verdict="합격", reasons=["OK"])
    if kind == "repeat_pass":
        first = dict(sourceRun="s" * 32, decision="OK", reviewer="origin", reviewedAt="t0")
        return dict(item, verdict="합격", reasons=["operator_decision"], carriedDecision=first,
                    decisionSourceRun=first["sourceRun"])
    if kind == "review":
        return dict(item, verdict="재검", reasons=["low_confidence"])
    # Records an earlier version left (RV4-6), as that version stored them.
    if kind == "legacy_unreadable":   # an entry that cannot be read at all (X10)
        return dict(item, verdict="합격", reasons=["OK"], overrideHistory=[None])
    if kind == "legacy_undo":         # alice rejected and took it back: that version answered pass again (RV3-1)
        return dict(item, verdict="합격", reasons=["OK"], overrideHistory=[
            dict(actor="alice", at="old1", revision=1, decision="NG", previous=None),
            dict(actor="alice", at="old2", revision=2, event="undo", decision=None, previous="NG")])
    if kind == "legacy_override":     # alice rejected and bob passed over it (X1, X4 in that version)
        return dict(item, verdict="합격", reasons=["operator_decision"], humanVerdict="OK", overrideHistory=[
            dict(actor="alice", at="old1", revision=1, decision="NG", previous=None),
            dict(actor="bob", at="old2", revision=2, decision="OK", previous="NG")])
    if kind == "legacy_same_agreement":   # one person both confirmed and agreed (X16)
        return dict(item, verdict="합격", reasons=["operator_decision"], humanVerdict="OK", overrideHistory=[
            dict(actor="alice", at="old1", revision=1, decision="OK", previous=None, secondCheck="pending"),
            dict(actor="alice", at="old2", revision=2, decision="OK", previous="OK", secondCheck="agreed")])
    if kind == "legacy_missing_first":   # an agreement on a pass whose first person was not recorded (R5-8)
        return dict(item, verdict="합격", reasons=["operator_decision"], humanVerdict="OK", overrideHistory=[
            dict(actor=None, at="old1", revision=1, decision="OK", previous=None, secondCheck="pending"),
            dict(actor="bob", at="old2", revision=2, decision="OK", previous="OK", secondCheck="agreed")])
    if kind == "legacy_empty_second":   # an agreement by an empty account name (R5-8)
        return dict(item, verdict="합격", reasons=["operator_decision"], humanVerdict="OK", overrideHistory=[
            dict(actor="alice", at="old1", revision=1, decision="OK", previous=None, secondCheck="pending"),
            dict(actor="", at="old2", revision=2, decision="OK", previous="OK", secondCheck="agreed")])
    if kind == "legacy_confirmed_repeat":   # a repeat one person confirmed; the link was dropped (RV4-5)
        return dict(item, verdict="합격", reasons=["operator_decision"], humanVerdict="OK", carriedDecision=None,
                    initialVerdict="합격", initialReasons=["operator_decision"], overrideHistory=[
                        dict(actor="bob", at="old1", revision=1, decision="OK", previous=None)])
    raise ValueError(kind)


LEGACY_LINES = ("legacy_unreadable", "legacy_undo", "legacy_override", "legacy_same_agreement",
                "legacy_confirmed_repeat")
# Records with a person who cannot be identified (R5-8): the pure tier only.
UNNAMED_LINES = ("legacy_missing_first", "legacy_empty_second")


def _line_ledger(pixels, rejected):
    """The ledger of the pure tier, for the route's own comparison of a revived pass (``restore_held``): the line
    record's picture and, when a person rejected the same picture in a folder inspection, that reject."""
    db = sqlite3.connect(":memory:")
    db.row_factory = sqlite3.Row
    db.execute("attach ':memory:' as mes")
    db.execute("create table if not exists mes.decisions(id text primary key, body text)")
    carried.schema(db)
    db.execute("insert into mes.line_words(id,pixels) values('L',?)", (pixels,))
    if rejected:
        db.execute("insert into mes.photo_decisions values(?,?,?,?,?,?,?,?,?)",
                   ("f" * 32, 1, pixels, "part.png", "NG", 1, 0, 0, "fp"))
    return db


class Line:
    def __init__(self, kind, percent, names=None):
        self.item = _line_item(kind, names)
        self.percent = percent
        self.source_ok = True
        self.contradicted = False   # a person rejected the same picture in a folder inspection
        self.revived_over = False   # ... already when the latest undo brought a pass back
        if carried.unlinked_line(self.item):
            # The upgrade check (``carried.adopt_lines``): nothing names what this pass repeated, so it is
            # taken back and waits for a person.
            carried._mark_return(None, self.item, carried.UNVERIFIED, at="t")
        self.derive_and_store()

    def derive_and_store(self, contradicted=False):
        carried.keep_line_base(self.item)
        carried.freeze_line(self.item)
        out = verdicts.line(self.item, source_stands=self.source_ok, contradicted=contradicted)
        if out["withdraw"]:
            carried._mark_return(None, self.item, out["withdraw"], at="t")
            out = verdicts.line(self.item, source_stands=self.source_ok, contradicted=contradicted)
        carried._apply_line(self.item, out, "anomaly")
        return out

    def resend(self):
        """The line sends the same request again (``current_answer``): a stored pass is derived again with
        the facts of now, also whether a person rejected the same picture elsewhere, and kept as derived."""
        if self.item["verdict"] == "합격":
            self.derive_and_store(contradicted=self.contradicted)

    def act(self, action):
        name = action[0]
        if name in ("decide", "undo"):
            user = action[1]
            verdict = action[2] if name == "decide" else None
            try:
                event = line_inference.line_action(self.item, user, verdict, percent=self.percent, decision_id="L")
            except ApiV2Error:
                return False
            event["at"] = f"t{len(self.item['overrideHistory']) + 1}"
            self.item["overrideHistory"].append(event)
            if verdict is None:
                # The route's comparison when an undo brings a pass back (``confirm_line``, rule 8): a pass revived
                # this way is not a pass a person just gave. It compares the facts of that moment.
                self.revived_over = self.contradicted
                out = self.derive_and_store()
                db = _line_ledger("p", self.contradicted)
                try:
                    held = line_inference.restore_held(db, dict(secondCheckPercent=self.percent), self.item, out,
                                                       "L", event)
                finally:
                    db.close()
                if held:
                    event["act"]["held"] = held
        elif name == "settle":
            # A manager settles a disagreement on the record (``settle_line``), with a written reason.
            _, user, verdict = action
            out = verdicts.line(self.item, source_stands=self.source_ok)
            if not verdicts.unsettled(out["standing"]):
                return False   # the route's 409
            history = self.item["overrideHistory"]
            history.append(dict(actor=user, at=f"t{len(history) + 1}", revision=len(history) + 1, event="settlement",
                                decision=verdict, previous=None, reason="정리",
                                act=dict(kind=verdicts.SETTLE, verdict=verdict)))
        elif name == "source_rejected":
            if not self.item.get("initialCarriedDecision") or not self.source_ok:
                return False
            self.source_ok = False
        elif name == "photo_rejected":
            # A person rejects the same picture (the same pixels) in a folder inspection (RV4-3, X5).
            if self.contradicted:
                return False
            self.contradicted = True
            if self.item.get("initialCarriedDecision"):
                # What a repeat repeated no longer stands alone: a person's reject of the same picture stands
                # against it (``carried.supported``), and it is taken back (rule 5).
                self.source_ok = False
        else:
            raise ValueError(name)
        self.derive_and_store()
        return True

    def answer(self):
        """What a resend from the line is told (``current_answer``): the record derived again now."""
        again = copy.deepcopy(self)
        again.resend()
        return again.item["verdict"]

    def check(self, path):
        item = self.item
        fresh = copy.deepcopy(self)
        fresh.derive_and_store()
        assert {k: item.get(k) for k in ("verdict", "reasons", "humanVerdict", "carriedDecision", "lineSecondCheck")} == \
            {k: fresh.item.get(k) for k in ("verdict", "reasons", "humanVerdict", "carriedDecision", "lineSecondCheck")}, path  # 5
        events = verdicts.line_events(item)
        passing = item["verdict"] == "합격"
        if passing:
            assert not reject_stands(events), (path, item["reasons"], item["overrideHistory"])    # 1
            if person_acted(events):
                assert item["humanVerdict"] == "OK" or (item.get("carriedDecision") and self.source_ok), (path, item)  # 2
        if item.get("carriedDecision"):
            assert self.source_ok and not item.get("sourceDecisionChanged"), (path, item)            # 2
        if passing and (item.get("lineSecondCheck") or {}).get("state") == "agreed":
            check = item["lineSecondCheck"]
            assert verdicts.two_people(check.get("first"), check.get("second")), (path, check)       # rule 7
        if self.answer() == "합격":
            assert passing, path                                                                     # 3
            standing = verdicts.line(item)["standing"]
            if standing["restored"] and standing["kind"] == "decided" and standing["decision"]["kind"] == verdicts.DECIDE:
                # A pass an undo brought back is answered only when a pass given then would have been (rule 8). A
                # reject of the same picture made later does not take a person's own pass back (checked below).
                assert not self.revived_over, (path, item)
                drawn = any(isinstance(e, dict) and e.get("secondCheck") for e in item["overrideHistory"])
                assert standing["agreed"] or standing["decision"].get("confirms") or not drawn, (path, item)
            if self.contradicted:
                # Over a person's reject of the same picture only a person's own pass of this record answers
                # pass: never the model's pass, nor a confirmation of it.
                standing = verdicts.line(item)["standing"]
                decision = standing["decision"] if standing["kind"] == "decided" else None
                assert decision and not decision.get("confirms") and not item.get("carriedDecision"), (path, item)
        assert passing or item["verdict"] in ("재검", "불합격"), path                                 # 4 (재검 is queued)


LINE_ACTIONS = ([("decide", person, verdict) for person in PEOPLE for verdict in ("OK", "NG")]
                + [("undo", person) for person in PEOPLE] + [("source_rejected",), ("photo_rejected",)]
                + [("settle", MANAGER, "OK")])


def _walk_lines(kind, percent):
    count = 0

    def walk(state, path, ledger):
        nonlocal count
        count += 1
        state.check(path)
        # The line may send the request again after any step; what that stores is checked as well.
        state.resend()
        state.check(path + [("resend",)])
        if len(path) == DEPTH:
            return
        for action in LINE_ACTIONS:
            if not _canonical(path, action):
                continue
            nxt = copy.deepcopy(state)
            if nxt.act(action):
                walk(nxt, path + [action], ledger + [copy.deepcopy(state)])
        # A restore of a backup copied while the last write was in progress: the ledger (the line record)
        # as it was one step earlier, the original's inspection as it is now. The start derives the record
        # again over the current facts; a repeat whose original changed is taken back then.
        for earlier in ledger:
            restored = copy.deepcopy(earlier)
            restored.source_ok = state.source_ok
            restored.contradicted = state.contradicted
            restored.derive_and_store()
            restored.check(path + [("restore", len(ledger))])

    walk(Line(kind, percent), [], [])
    return count


def test_every_sequence_of_actions_on_a_line_record_keeps_the_verdict_rules():
    started = time.monotonic()
    counts = {(kind, percent): _walk_lines(kind, percent)
              for kind, percent in itertools.product(("model_pass", "repeat_pass", "review", *LEGACY_LINES,
                                                      *UNNAMED_LINES), (0, 100))}
    assert all(count > 500 for count in counts.values()), counts
    print("line sequences checked:", counts, f"{time.monotonic() - started:.1f}s")


# ------------------------------------------------------------------ the real stack

REAL_DEPTH = 3
REAL_PHOTO_DEPTH = 4   # one more for the inspected photo (RV4-6, RV4-7): measured below the time it takes
STATED = dict(partChecked=True, note="부품을 직접 확인했습니다.")


def _paths(model, actions, depth, after=None):
    """Every canonical sequence of ``depth`` actions the pure model accepts, cut where it refuses one.
    ``after``: what the real tier does after every step as well (the line's resend)."""
    found = []
    people = tuple(dict.fromkeys(action[1] for action in actions if len(action) > 1))

    def walk(state, path):
        grown = False
        if len(path) < depth:
            for action in actions:
                if not _canonical(path, action, people):
                    continue
                nxt = copy.deepcopy(state)
                if nxt.act(action):
                    if after:
                        after(nxt)
                    grown = True
                    walk(nxt, path + [action])
        if not grown:
            found.append(path)

    walk(model, [])
    return found


@pytest.fixture(autouse=True)
def a_model_without_a_ledger(monkeypatch):
    """Merged with ft-lineorig-1: whether a photo is kept is asked of the ledger's folder, and ``Line`` has no ledger."""
    kept = carried.is_kept_soon
    monkeypatch.setattr(carried, "is_kept_soon", lambda db, *args: db is not None and kept(db, *args))


def _people(app, api, base, monkeypatch):
    """Two signed-in people of the same project (the second as an inspector) and every request as one of them."""
    from fastapi.testclient import TestClient

    from backend.tests.test_team_server import ORIGIN, login

    clients = {"admin": api}
    api.headers.update(login(api, "admin"))
    member = next(u["id"] for u in app.state.accounts.users() if u["username"] == "member")
    assert api.put(base + "/access/assignment", json={"userId": member, "role": "inspector"}).is_success
    other = TestClient(app, base_url=ORIGIN)
    other.headers.update(login(other, "member"))
    clients["member"] = other
    return clients


def _copy(path):
    import sqlite3
    from contextlib import closing

    target = sqlite3.connect(":memory:")
    with closing(sqlite3.connect(path)) as source:
        source.backup(target)
    return target


def _put_back(memory, path):
    import sqlite3
    from contextlib import closing

    with closing(sqlite3.connect(path, timeout=30)) as target:
        memory.backup(target)


def _pages(client, url, **params):
    """Every item of a paged list: photos page after the last id, the review queue by offset, at most 500
    a page; the decision record answers up to 1000 at once."""
    if url.endswith("/decisions"):
        items = client.get(url, params=dict(params, limit=1000)).json()["items"]
        assert len(items) < 1000, "more records than one page"
        return items
    items = []
    while True:
        cursor = (dict(after=items[-1]["id"]) if url.endswith("/photos") else dict(offset=len(items))) if items else {}
        answer = client.get(url, params=dict(params, limit=500, **cursor))
        assert answer.is_success, (url, answer.status_code, answer.text)
        page = answer.json()["items"]
        items += page
        if len(page) < 500:
            return items


def _restart(project, *, upgrade=False, locked=(), service=False):
    """Nothing in memory survives; the project is read again as at a start after a restore, or (``upgrade``)
    as at the first start after an upgrade, which reads every inspection again. ``locked``: inspection files
    another program (a backup, a virus scanner) holds locked for longer than that start waits (RV4-1).
    ``service``: by the service start itself (``inspection.recover_watches``), not by a request."""
    import sqlite3
    from contextlib import ExitStack, closing

    for name in ("_dirty", "_built", "_checking", "_stale", "_open"):
        getattr(carried, name).clear()
    carried.forget(project)
    if upgrade:
        with decision_records.connection(store.v2_dir(project)) as db:
            db.execute("update mes.carry_index set version=? where id=1", (carried.VERSION - 1,))
    with ExitStack() as stack:
        for path in locked:
            other = stack.enter_context(closing(sqlite3.connect(path, timeout=1)))
            other.execute("begin exclusive")
            stack.callback(other.rollback)
        if service:
            check = carried.start_check(project, stop=lambda: False)
            if check is not None:
                check.join()
        else:
            carried.ensure(project)


def _stored_equals_rebuild(project, run):
    """5: what the inspection and the ledger hold is what the one derivation gives from the histories."""
    import sqlite3
    from contextlib import closing

    from backend.api.v2 import photo_history

    root = inspection.home(project) / run
    with closing(sqlite3.connect((root / "run.sqlite").resolve().as_uri() + "?mode=ro", uri=True)) as db:
        db.row_factory = sqlite3.Row
        spec = json.loads(db.execute("select spec from run").fetchone()[0])
        for (pid,) in db.execute("select id from photos where result is not null").fetchall():
            details = inspection.carry.read(db, pid)
            history = photo_history.History(db, pid, photo_history.row_of(db, pid), details,
                                            inspection.photo_recipe(db, spec, pid))
            assert not photo_history.differs(db, pid, history.derive(), details), (run, pid, history.derive(), details)
        own, disputes, copies, _, _ = carried._scan(db, run)
    with decision_records.connection(store.v2_dir(project)) as db:
        for table, rows in (("photo_decisions", own), ("photo_disputes", disputes), ("photo_copies", copies)):
            stored = {tuple(row) for row in db.execute(f"select * from mes.{table} where run=?", (run,))}
            if table == "photo_decisions":   # the order numbers are the ledger's own; compare the rest
                stored = {row[:5] + row[6:] for row in stored}
                rows = [row[:5] + row[6:] for row in rows]
            assert stored == set(rows), (table, stored, rows)


def _check_photos(api, base, project, run, models, clients=None):
    from backend.tests.test_carried_decisions import run_id

    items = {p["id"]: p for p in _pages(api, run + "/photos")}
    queue = {(item.get("run"), str(item.get("photoId"))) for item in _pages(api, base + "/review", includeClaimed=True)
             if item["kind"] in ("inspection", "blocked")}
    # The second check, as each person sees it (nobody is asked about their own decision; nothing stays claimed
    # between steps, and only a manager reads the claimed items).
    seconds = {(item.get("run"), str(item.get("photoId"))) for client in (clients or {"admin": api}).values()
               for item in _pages(client, base + "/review") if item["kind"] == "second"}
    for pid, (model, path) in models.items():
        row = items[pid]
        out = model.stored
        assert (row["decision"], bool(row["needsReview"])) == (out["decision"], out["needsReview"]), (path, row, out)
        passing = photo_passes(out, model.base)
        model.check(path)                                                   # 1, 2 (with the history)
        if out["needsReview"] or (out["decision"] is None and model.base["verdict"] == "REVIEW"):
            assert (run_id(run), str(pid)) in queue, (path, row)            # 4
        counted = not row["needsReview"] and (row["decision"] == "OK" or (row["decision"] is None and row["verdict"] == "OK"))
        assert counted == passing, (path, row)                              # 3 (what a count and a report read)
        if clients and row["decision"] and not row["needsReview"] and row.get("secondCheck") not in (None, "agreed"):
            # 4: a decision that waits for its second person is asked of one, also after an undo brought it
            # back and after the second person took a disagreement back (RV4-7).
            assert row["secondCheck"] == "pending" and (run_id(run), str(pid)) in seconds, (path, row)
    _stored_equals_rebuild(project, run_id(run))                            # 5


def _photo(api, run, pid):
    """One photo of an inspection of any size (the list answers one page at a time)."""
    found = api.get(run + "/photos", params=dict(after=pid - 1, limit=1)).json()["items"]
    assert found and found[0]["id"] == pid, (pid, found)
    return found[0]


def _real_photo_act(clients, run, summary, pid, action, source_run=None):
    photo = _photo
    name = action[0]
    if name == "source_rejected":
        api = clients["admin"]
        current = photo(api, source_run, pid)
        return api.post(f"{source_run}/photos/{pid}/decision", json=dict(
            decision="NG", revision=current["decisionRevision"], policyRevision=summary["source"]["policyRevision"],
            override=True))
    api = clients[action[1]]
    current = photo(api, run, pid)
    look(api, run, pid)
    if name == "decide":
        return api.post(f"{run}/photos/{pid}/decision", json=dict(
            decision=action[2], revision=current["decisionRevision"], policyRevision=summary["policyRevision"],
            override=True))
    if name == "undo":
        return api.delete(f"{run}/photos/{pid}/decision", params=dict(
            revision=current["decisionRevision"], policyRevision=summary["policyRevision"]))
    if name == "settle":
        return api.post(f"{run}/photos/{pid}/settlement", json=dict(
            decision=action[2], reason="두 판정을 함께 보고 정리했습니다.", revision=current["decisionRevision"],
            policyRevision=summary["policyRevision"]))
    base = run.rsplit("/inspections/", 1)[0]
    from backend.tests.test_carried_decisions import run_id
    found = [item for item in _pages(api, base + "/review")
             if item["kind"] == "second" and item.get("run") == run_id(run) and str(item.get("photoId")) == str(pid)]
    if not found:
        return None
    # The check is blind (the default): the second person does not see the first decision and gives their own
    # verdict; giving the other one of pass and reject is recorded as a disagreement.
    assert found[0].get("blind") and "decision" not in found[0], found[0]
    # Construct the opposite vote from the manager's view. The inspector's photo is also blind.
    first = photo(clients["admin"], run, pid)["decision"]
    assert first in ("OK", "NG")
    if action[1] == "member":
        assert current["decision"] is None
    other = "NG" if first == "OK" else "OK"
    for step in (dict(action="claim"), dict(action="decide", verdict=other)):
        answer = api.post(base + "/review/actions", json={"item": found[0]["id"], "note": "긁힘이 보입니다.", **step})
        if not answer.is_success:
            return answer
    return answer


def _lockstep(clients, base, project, run, summary, paths, models, source_run=None):
    """Every path on its own photo, one step at a time for all of them; after each step every invariant,
    and a backup of both files after the first step. Then a restart, a restore of that backup, and a
    restore of a backup whose ledger was copied a step before its inspection (a copy taken during a write)."""
    from backend.tests.test_carried_decisions import run_id

    api = clients["admin"]
    inspections = [inspection.home(project) / run_id(found) / "run.sqlite" for found in (run, source_run) if found]
    files = (*inspections, store.v2_dir(project) / decision_records.FILE)
    backups, timings = [], []
    for step in range(max(len(path) for path in paths)):
        carried.idle(30)
        before = [_copy(path) for path in files]
        for pid, path in enumerate(paths, start=1):
            if step >= len(path):
                continue
            model = models[pid][0]
            started = time.monotonic()
            answer = _real_photo_act(clients, run, summary, pid, path[step], source_run)
            timings.append(time.monotonic() - started)
            assert answer is not None and answer.is_success, (path[:step + 1], answer and answer.text)
            assert model.act(path[step]), path[:step + 1]
            models[pid] = (model, path[:step + 1])
        _check_photos(api, base, project, run, models, clients)
        carried.idle(30)
        backups.append(([_copy(path) for path in files], before, {pid: (copy.deepcopy(m), p) for pid, (m, p) in models.items()}))
    _restart(project)
    _check_photos(api, base, project, run, models, clients)
    # A restore of the backup taken after the first step: every file as it was then.
    after, _, then = backups[0]
    for memory, path in zip(after, files):
        _put_back(memory, path)
    _restart(project)
    _check_photos(api, base, project, run, then, clients)
    # A backup copied while the second step was written: the ledger from before it, the inspections after it.
    after, before, later = backups[1]
    for memory, path in zip(after[:-1] + before[-1:], files):
        _put_back(memory, path)
    _restart(project)
    _check_photos(api, base, project, run, later, clients)
    # The latest state again, and the first start after an upgrade while another program holds the
    # inspection's file locked (RV4-1): what the index said of it stays, and it is read at the next start.
    after, _, now = backups[-1]
    for memory, path in zip(after, files):
        _put_back(memory, path)
    _restart(project, upgrade=True, locked=inspections[:1])
    _check_photos(api, base, project, run, now, clients)
    _restart(project)
    _check_photos(api, base, project, run, now, clients)
    return timings


def test_real_stack_every_sequence_on_an_inspected_photo_the_model_passed(team, monkeypatch):  # noqa: F811
    from backend.tests.test_crosscheck_verdict import allow_exception, goodbad, model_pass, stand_in, terminal, upload

    app, api = team
    from backend.tests.test_team_server import login
    api.headers.update(login(api, "admin"))
    _, base, project = goodbad(app.state.core, api, "판정 규칙 열거")
    clients = _people(app, api, base, monkeypatch)
    stand_in(monkeypatch, model_pass)
    assert allow_exception(api, base).status_code == 200
    api.put(base + "/review/settings", json={"secondCheckPercent": 100}).raise_for_status()
    paths = _paths(Photo("model_pass"), REAL_PHOTO_ACTIONS, REAL_PHOTO_DEPTH)
    run = upload(api, base, [f"part-{index}.png" for index in range(len(paths))])
    summary = terminal(api, run)
    models = {pid: (Photo("model_pass"), []) for pid in range(1, len(paths) + 1)}
    started = time.monotonic()
    timings = _lockstep(clients, base, project, run, summary, paths, models)
    timings.sort()
    print(f"real photo sequences: {len(paths)} paths, {len(timings)} decisions, "
          f"median {timings[len(timings) // 2] * 1000:.0f} ms, p90 {timings[int(len(timings) * .9)] * 1000:.0f} ms, "
          f"{time.monotonic() - started:.1f}s")


def test_real_stack_every_sequence_on_a_photo_that_repeats_a_persons_pass(team, monkeypatch):  # noqa: F811
    from backend.tests.test_crosscheck_verdict import goodbad, held_pass, stand_in, terminal, upload

    app, api = team
    from backend.tests.test_team_server import login
    api.headers.update(login(api, "admin"))
    _, base, project = goodbad(app.state.core, api, "이어받은 판정 열거")
    clients = _people(app, api, base, monkeypatch)
    stand_in(monkeypatch, held_pass)
    api.put(base + "/review/settings", json={"secondCheckPercent": 100}).raise_for_status()
    paths = _paths(Photo("repeat_pass"), REAL_PHOTO_ACTIONS + [("source_rejected",)], 2)
    names = [f"part-{index}.png" for index in range(len(paths))]
    source = upload(api, base, names)
    source_summary = terminal(api, source)
    for pid in range(1, len(paths) + 1):   # the originals: a person passes each picture
        look(api, source, pid)
        assert api.post(f"{source}/photos/{pid}/decision", json=dict(
            decision="OK", revision=0, policyRevision=source_summary["policyRevision"])).status_code == 200
    # ... and a second person agrees (blind: their own verdict). A pass that still waits for its second person is
    # no decision to repeat.
    from backend.tests.test_carried_decisions import run_id
    checks = [item for item in _pages(clients["member"], base + "/review")
              if item["kind"] == "second" and item.get("run") == run_id(source)]
    assert len(checks) == len(paths), checks
    for item in checks:
        look(clients["member"], source, int(item["photoId"]))
        for step in (dict(action="claim"), dict(action="decide", verdict="OK", visibleMs=600)):
            answer = clients["member"].post(base + "/review/actions", json={"item": item["id"], **step})
            assert answer.is_success, answer.text
    run = upload(api, base, names)
    summary = dict(terminal(api, run), source=source_summary)
    models = {pid: (Photo("repeat_pass"), []) for pid in range(1, len(paths) + 1)}
    items = api.get(run + "/photos", params=dict(limit=500)).json()["items"]
    assert all(item["decisionSourceRun"] for item in items), items   # every photo repeats its original
    for model, _ in models.values():
        model.base.update(reviewer="admin")
    timings = _lockstep(clients, base, project, run, summary, paths, models, source_run=source)
    timings.sort()
    print(f"real repeat sequences: {len(paths)} paths, median {timings[len(timings) // 2] * 1000:.0f} ms")


def _old_at(revision):
    return f"2026-12-10T00:{revision:02d}:00+00:00"


def _as_an_earlier_version_left_it(project, run, pid, kind):
    """Write ``REAL_LEGACY_PHOTOS[kind]`` into the stored inspection, as that version kept it."""
    import sqlite3
    from contextlib import closing

    from backend.api.v2 import photo_history
    from backend.tests.test_carried_decisions import run_id

    rows, (decision, reviewer) = REAL_LEGACY_PHOTOS[kind]
    with closing(sqlite3.connect(inspection.home(project) / run_id(run) / "run.sqlite", timeout=30)) as db, db:
        photo_history.schema(db)
        db.execute("delete from decision_actions where pid=?", (pid,))
        db.execute("delete from decisions where pid=?", (pid,))
        db.executemany("insert into decisions values(?,?,?,?,?,?,?)",
                       [(pid, rev, event, previous, after, actor, _old_at(rev)) for rev, event, previous, after, actor in rows])
        db.execute("update photos set decision=?, reviewer=?, reviewedAt=? where id=?",
                   (decision, reviewer, _old_at(1) if decision else None, pid))
        found = db.execute("select details from evidence where pid=?", (pid,)).fetchone()
        if found:
            details = json.loads(found[0] or "{}")
            for key in ("needsReview", "blockOnUndo", "returnedFor", "previousDecision", "legacyHeld", "decisionSeq"):
                details.pop(key, None)
            db.execute("update evidence set details=? where pid=?", (json.dumps(details), pid))


def _earlier_photo(kind):
    """The model of ``REAL_LEGACY_PHOTOS[kind]``: the history ``LEGACY_PHOTOS`` gives, by the real tier's people,
    on a model pass that version kept no record of; an entry it cannot read keeps what it stored."""
    _, prefix = LEGACY_PHOTOS[kind]
    decision, reviewer = REAL_LEGACY_PHOTOS[kind][1]
    names = dict(alice="admin", bob="member")
    model = Photo("unknown_pass")
    model.events = []
    for row in copy.deepcopy(prefix):
        row.update(actor=names[row["actor"]], at=_old_at(row["rev"]))
        if row["kind"] == verdicts.LEGACY:
            row["state"] = dict(decision=decision, reviewer=reviewer, reviewedAt=_old_at(1) if decision else None,
                                verdict="OK", sorting=False)
        model.events.append(row)
    model.stored = model.derive()
    return model


def test_real_stack_every_sequence_after_an_earlier_versions_history(team, monkeypatch):  # noqa: F811
    """Histories an earlier version left in an inspection, read by the first start after the upgrade, and
    every sequence of two actions from each through the routes (RV4-6)."""
    from backend.tests.test_crosscheck_verdict import allow_exception, goodbad, model_pass, stand_in, terminal, upload

    app, api = team
    from backend.tests.test_team_server import login
    api.headers.update(login(api, "admin"))
    _, base, project = goodbad(app.state.core, api, "이전 판 이력 열거")
    clients = _people(app, api, base, monkeypatch)
    stand_in(monkeypatch, model_pass)
    assert allow_exception(api, base).status_code == 200
    starts = {kind: _earlier_photo(kind) for kind in REAL_LEGACY_PHOTOS}
    plan = [(kind, path) for kind, model in starts.items() for path in _paths(model, REAL_LEGACY_ACTIONS, 2)]
    run = upload(api, base, [f"part-{index}.png" for index in range(len(plan))])
    summary = terminal(api, run)
    for pid, (kind, _) in enumerate(plan, start=1):
        _as_an_earlier_version_left_it(project, run, pid, kind)
    _restart(project, upgrade=True)
    models = {pid: (copy.deepcopy(starts[kind]), [("earlier", kind)]) for pid, (kind, _) in enumerate(plan, start=1)}
    _check_photos(api, base, project, run, models, clients)
    started = time.monotonic()
    timings = _lockstep(clients, base, project, run, summary, [path for _, path in plan], models)
    timings.sort()
    print(f"real earlier-version sequences: {len(plan)} paths, median {timings[len(timings) // 2] * 1000:.0f} ms, "
          f"{time.monotonic() - started:.1f}s")


REAL_PHOTO_ACTIONS = ([("decide", person, verdict) for person in ("admin", "member") for verdict in ("OK", "NG")]
                      + [("undo", person) for person in ("admin", "member")]
                      + [("disagree", person) for person in ("admin", "member")]
                      + [("settle", "admin", "OK")])   # the administrator is the project's manager


# Histories an earlier version left in an inspection (RV4-6): the rows of its ``decisions`` table (revision,
# event, previous, decision, actor), what it stored in the photo's columns (decision, reviewer), and nothing
# in ``decision_actions``. The model reads them as ``photo_history.History`` describes (``LEGACY_PHOTOS``).
REAL_LEGACY_PHOTOS = {
    "legacy_override": ([(1, "decision", None, "NG", "admin"), (2, "decision", "NG", "OK", "member")], ("OK", "member")),
    "legacy_undo": ([(1, "decision", None, "NG", "admin"), (2, "undo", "NG", None, "admin")], (None, None)),
    "legacy_kept_reject": ([(1, "decision", None, "NG", "admin"), (2, "undo", "NG", "NG", "member")], ("NG", "admin")),
    "legacy_disagreed": ([(1, "decision", None, "OK", "admin"), (2, "decision", "OK", None, "member")], ("OK", "admin")),
    "legacy_unknown": ([], ("OK", "admin")),
}
REAL_LEGACY_ACTIONS = [action for action in REAL_PHOTO_ACTIONS if action[0] != "disagree"]


REAL_LINE_ACTIONS = ([("decide", person, verdict) for person in ("admin", "member") for verdict in ("OK", "NG")]
                     + [("undo", person) for person in ("admin", "member")] + [("photo_rejected",)])
# What an earlier version left on a line record, read at the service's first start after the upgrade in a
# project that only answers the line (RV4-2, RV4-6). A repeat confirmed before the upgrade (RV4-5) needs the
# inspection it repeated and is generated by the pure tier and test_review_verdict_fourth_fixes_2026_12_20.
REAL_LEGACY_LINES = [kind for kind in LEGACY_LINES if kind != "legacy_confirmed_repeat"]
PEOPLE_OF_THE_REAL_TIER = dict(alice="admin", bob="member")


def _line_records(project, monkeypatch, count):
    """``count`` line requests the product answered with an automatic pass under open field evidence."""
    import hashlib

    from backend.api.v2 import designation, field_evidence, model_manifests
    from backend.tests.test_api_v2 import png
    from backend.tests.test_field_evidence import config, seed_catches

    cfg = config("model")
    monkeypatch.setattr(designation, "stored_pass_facts", lambda *_: {"defects": 30, "missed": 0})
    monkeypatch.setattr(model_manifests, "model_state", lambda *args: {"photos": {"t": {"sha256": "a" * 64}}})
    monkeypatch.setattr(field_evidence, "DEFAULT_AUDIT_PERCENT", 0)
    with decision_records.connection(store.v2_dir(project)) as db:
        seed_catches(db, cfg, 97)
    state = store.metadata(project)[0]
    for index in range(count):
        data = png(dot=index)
        digest = hashlib.sha256(data).hexdigest()
        item = dict(decisionId=f"line-{index}", source="api", project=project["id"], time="2026-12-10T00:00:00+00:00",
                    modelId="model", modelVersion=None, policyVersion=None, name=f"part-{index}.png", photoHash=digest,
                    overrideHistory=[], policy=dict(fieldConfig=cfg), regions=[], reasons=["OK"], verdict="합격",
                    fieldScoreValid=True, wouldPass=True, modelVerdict="OK", score=.99)
        line_inference.record_line(project, item, data=data, normal_revision=state.get("normalRevision", 0),
                                   rule_revision=state.get("passRuleRevision", 0))
        assert item["verdict"] == "합격", (item["reasons"], item.get("fieldAssignment"))


def _check_lines(clients, base, project, models):
    from backend.tests.test_api_v2 import png

    api = clients["admin"]
    records = {r["decisionId"]: r for r in _pages(api, base + "/decisions")}
    # A pass that waits for a second person is in the queue of the other person.
    queue = {item["id"] for who, client in clients.items() for item in _pages(
        client, base + "/review", kind="line", **({"includeClaimed": True} if who == "admin" else {}))}
    with decision_records.connection(store.v2_dir(project)) as db:
        for identifier, (model, path) in models.items():
            record = records[identifier]
            # The model missed a defect in one of these records, so its own stored passes are listed as what a resend is
            # answered now (``line_inference.show_standing_pass``), with the first answer beside it. Never the reverse.
            shown_again = record.get("changedAfterFirstReply") or {}
            assert not shown_again or record["verdict"] == "재검", (path, record)
            assert (shown_again.get("firstVerdict") or record["verdict"], record.get("humanVerdict")) == (
                model.item["verdict"], model.item.get("humanVerdict")), (path, record)
            model.check(path)                                                                     # 1, 2
            if record["verdict"] == "재검" and not shown_again:
                assert f"line/{identifier}" in queue, (path, record["reasons"])                   # 4
            # A resend as the line makes it: the same photo bytes and file name (``_line_records``).
            index = int(identifier.rsplit("-", 1)[1])
            sent = dict(data=png(dot=index), name=f"part-{index}.png")
            kept = json.loads(db.execute("select body from mes.decisions where id=?", (identifier,)).fetchone()[0])
            answer = line_inference.current_answer(project, dict(kept, verdict="합격", reasons=["OK"]), **sent)
            # The second half of every resend: a pass that stands on the record is asked once more.
            stopped = answer["verdict"] == "합격" and line_inference._pass_refused(
                project, answer, **sent, part_id=None, check=None, asked=time.monotonic(), wait_limit=60, deadline=None)
            assert answer["verdict"] != "합격" or stopped or record["verdict"] == "합격", (path, answer)    # 3
            assert answer["verdict"] != "합격" or model.answer() == "합격", (path, answer)        # 3
            model.resend()                                                                        # what it stores
            stored = json.loads(db.execute("select body from mes.decisions where id=?", (identifier,)).fetchone()[0])
            assert (stored["verdict"], stored.get("humanVerdict")) == (model.item["verdict"], model.item.get("humanVerdict")), (path, stored)
            fresh = copy.deepcopy(stored)
            carried.derive_line(db, fresh, task=project["task"])
            keys = ("verdict", "reasons", "humanVerdict", "carriedDecision", "lineSecondCheck", "sourceDecisionChanged")
            assert {k: stored.get(k) for k in keys} == {k: fresh.get(k) for k in keys}, (path, stored, fresh)  # 5
        db.rollback()


def _as_an_earlier_version_left_the_line(project, identifier, kind):
    """Write ``_line_item(kind)`` over a recorded line pass, as that version kept the record."""
    old = _line_item(kind, PEOPLE_OF_THE_REAL_TIER)
    with decision_records.connection(store.v2_dir(project)) as db:
        body = json.loads(db.execute("select body from mes.decisions where id=?", (identifier,)).fetchone()[0])
        for key in ("initialVerdict", "initialReasons", "initialCarriedDecision", "legacyState", "lineSecondCheck",
                    "humanVerdict", "carriedDecision", "decisionSourceRun"):
            body.pop(key, None)
        body.update({key: copy.deepcopy(old[key]) for key in ("verdict", "reasons", "overrideHistory", "humanVerdict",
                                                              "carriedDecision", "initialVerdict", "initialReasons")
                     if key in old})
        db.execute("update mes.decisions set body=? where id=?", (json.dumps(body), identifier))
        db.commit()


def _reject_pictures(api, base, indices):
    """A person rejects, in one folder inspection, the same pictures (the same pixels) as these line records."""
    from backend.tests.test_api_v2 import png
    from backend.tests.test_crosscheck_verdict import terminal

    files = [("files", (f"part-{index}.png", png(dot=index), "image/png")) for index in indices]
    sent = api.post(base + "/models/model/inspections/upload", files=files)
    assert sent.status_code == 202, sent.text
    run = base + "/inspections/" + sent.json()["id"]
    summary = terminal(api, run)
    for item in _pages(api, run + "/photos"):
        answer = api.post(f"{run}/photos/{item['id']}/decision", json=dict(
            decision="NG", revision=item["decisionRevision"], policyRevision=summary["policyRevision"], override=True))
        assert answer.status_code == 200, answer.text


def test_real_stack_every_sequence_on_a_line_record(team, monkeypatch):  # noqa: F811
    from backend.tests.test_api_v2 import png
    from backend.tests.test_crosscheck_verdict import goodbad, model_pass, stand_in

    app, api = team
    from backend.tests.test_team_server import login
    api.headers.update(login(api, "admin"))
    _, base, project = goodbad(app.state.core, api, "라인 판정 열거")
    clients = _people(app, api, base, monkeypatch)
    stand_in(monkeypatch, model_pass)
    plan = [("model_pass", path) for path in _paths(Line("model_pass", 100), REAL_LINE_ACTIONS, REAL_DEPTH, Line.resend)]
    for kind in REAL_LEGACY_LINES:
        plan += [(kind, path) for path in _paths(Line(kind, 100, PEOPLE_OF_THE_REAL_TIER), REAL_LINE_ACTIONS, 2,
                                                 Line.resend)]
    _line_records(project, monkeypatch, len(plan))
    for index in range(len(plan)):   # a second person agrees on the photo only
        keep_line_photo(project, f"line-{index}", png(dot=index))
    # Every action is tried as it is, also taking back another person's waiting pass, which a person who must not
    # know of it cannot do: the first verdict is shown here.
    api.put(base + "/review/settings", json={"secondCheckPercent": 100, "secondCheckBlind": False}).raise_for_status()
    for index, (kind, _) in enumerate(plan):
        if kind != "model_pass":
            _as_an_earlier_version_left_the_line(project, f"line-{index}", kind)
    paths = [path for _, path in plan]
    models = {f"line-{index}": (Line(kind, 100, PEOPLE_OF_THE_REAL_TIER), [("earlier", kind)])
              for index, (kind, _) in enumerate(plan)}
    # The service's first start after the upgrade, in a project that only answers the line: the records an
    # earlier version left are derived by the start itself, before any request.
    assert not inspection.home(project).exists()
    _restart(project, upgrade=True, service=True)
    with decision_records.connection(store.v2_dir(project)) as db:
        for identifier, (model, path) in models.items():
            body = json.loads(db.execute("select body from mes.decisions where id=?", (identifier,)).fetchone()[0])
            assert (body["verdict"], body.get("humanVerdict")) == (model.item["verdict"], model.item.get("humanVerdict")), (path, body)
    _check_lines(clients, base, project, models)
    ledger = store.v2_dir(project) / decision_records.FILE
    backups, timings = [], []
    for step in range(max(len(path) for path in paths)):
        rejected = [index for index, path in enumerate(paths) if step < len(path) and path[step] == ("photo_rejected",)]
        if rejected:
            _reject_pictures(api, base, rejected)
        for index, path in enumerate(paths):
            if step >= len(path):
                continue
            identifier = f"line-{index}"
            model = models[identifier][0]
            action = path[step]
            if action[0] != "photo_rejected":
                verdict = action[2] if action[0] == "decide" else None
                body = dict(revision=len(model.item["overrideHistory"]), verdict=verdict,
                            **(STATED if verdict == "OK" else {}))
                if verdict == "OK":
                    look_line(clients[action[1]], base, identifier)
                started = time.monotonic()
                answer = clients[action[1]].put(f"{base}/line-decisions/{identifier}/confirmation", json=body)
                timings.append(time.monotonic() - started)
                assert answer.is_success, (path[:step + 1], answer.text)
            assert model.act(action), path[:step + 1]
            models[identifier] = (model, path[:step + 1])
        _check_lines(clients, base, project, models)
        backups.append((_copy(ledger), {key: (copy.deepcopy(m), p) for key, (m, p) in models.items()}))
    _restart(project)
    _check_lines(clients, base, project, models)
    memory, then = backups[0]   # a restore of the ledger as it was after the first step
    _put_back(memory, ledger)
    _restart(project)
    for key, (model, _) in then.items():
        model.contradicted = models[key][0].contradicted   # the inspections are as they are now
    _check_lines(clients, base, project, then)
    timings.sort()
    print(f"real line sequences: {len(paths)} paths ({len(plan) - sum(kind == 'model_pass' for kind, _ in plan)} from "
          f"an earlier version), {len(timings)} confirmations, "
          f"median {timings[len(timings) // 2] * 1000:.0f} ms, p90 {timings[int(len(timings) * .9)] * 1000:.0f} ms")
