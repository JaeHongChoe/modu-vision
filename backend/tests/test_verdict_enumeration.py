"""Proof by enumeration of the verdict rules (crosscheck section 12).

Every sequence of actions up to ``DEPTH`` steps, over two reviewers, the model's first result, a repeated
decision whose original can be rejected, and a line record, is generated. After every step the safety
invariants are asserted:

1. no pass while a reject stands that its own author has not taken back and that no later decision settled;
2. no automatic pass after any person's action (a repeated decision is a person's, and stands only while
   its original does);
3. a line answer, and a new inspection of the same picture, says pass only when what stands is a pass;
4. everything that waits for a person is in the review queue;
5. what is stored equals what a fresh rebuild from the history gives (after a restart and after a restore
   of a backup taken at any earlier step, including one copied while a write was in progress).

Two tiers. ``test_every_sequence_*`` runs the derivation itself (``verdicts``, the action rules of the
decision route and the line confirmation, the index rule) over every sequence up to ``DEPTH`` (six)
steps, with a restore of the state after any earlier step: it is pure and fast. ``test_real_stack_*``
drives the same actions through the routes, the stored inspection, the ledger, the review queue, a restart
and a file-level restore, for every sequence up to ``REAL_DEPTH`` (three) steps, two for a repeated
decision (each step there is a full request and commit).

Symmetric cases are pruned: the first person to act is always the first reviewer, and an action the
product refuses (the 409 of an undo with nothing to take back, a second opinion on one's own decision, a
second rejection of an original already rejected) ends that branch.
"""
from __future__ import annotations

import copy
import itertools
import json
import time

from backend.api.v2 import carried, decision_records, inspection, line_inference, store, verdicts
from backend.api.v2.errors import ApiV2Error
from backend.tests.photo_shown import keep_line_photo, look, look_line
from backend.tests.test_crosscheck_verdict import stored_evaluation_pass  # noqa: F401  (autouse fixture)
from backend.tests.test_team_server import team  # noqa: F401  (fixture)

DEPTH = 6
PEOPLE = ("alice", "bob")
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
    raise ValueError(kind)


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
            and by_rev[event["target"]]["kind"] in (verdicts.DECIDE, verdicts.AGREE)}


def reject_stands(events):
    """Rule 1, read from the raw history: is there a reject (or a dispute, or a return of a repeat) that is
    not taken back by its author and not followed by a later decision of a pass that still stands?"""
    undone = _undone(events)
    live = [(index, event) for index, event in enumerate(events) if event["rev"] not in undone and event["kind"] in (
        verdicts.DECIDE, verdicts.AGREE, verdicts.DISAGREE, verdicts.RETURN)]
    blocking = [index for index, event in live if event["kind"] in (verdicts.DISAGREE, verdicts.RETURN)
                or (event["kind"] == verdicts.DECIDE and event.get("verdict") == "NG")]
    if not blocking:
        return False
    later = [event for index, event in live if index > blocking[-1] and event["kind"] in (verdicts.DECIDE, verdicts.AGREE)
             and event.get("verdict") in PASS_WORDS and not event.get("pending")]
    return not later


def person_acted(events):
    return any(event["kind"] in (verdicts.DECIDE, verdicts.AGREE, verdicts.DISAGREE, verdicts.UNDO) for event in events)


class Photo:
    """One inspected photo: its history, its stored state and the facts it is derived over."""

    def __init__(self, base):
        self.base = _base(base)
        self.events = [dict(rev=1, kind=verdicts.CARRIED, actor="origin")] if self.base["source"] else []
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
            self.append(kind=verdicts.DECIDE, actor=user, verdict=verdict, sorting=False)
        elif name in ("undo", "disagree"):
            user = action[1]
            standing = verdicts.fold(self.events)
            found = inspection.undo_target(standing, self.base, user, previous)
            if found is None:
                return False
            kind, target, verdict, sorting = found
            if name == "disagree":
                # The second check: only a different person is asked, about a decision that stands.
                if standing["top"] is None or standing["top"].get("actor") == user:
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
            if self.derive()["sourceRun"]:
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
                 + [("source_rejected",)])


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
    counts = {base: _walk_photos(base) for base in ("model_pass", "model_review", "model_reject", "repeat_pass")}
    assert all(count > 1000 for count in counts.values()), counts
    print("photo sequences checked:", counts, f"{time.monotonic() - started:.1f}s")


# ------------------------------------------------------------------ line records (pure tier)

def _line_item(kind):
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
    raise ValueError(kind)


class Line:
    def __init__(self, kind, percent):
        self.item = _line_item(kind)
        self.percent = percent
        self.source_ok = True
        self.derive_and_store()

    def derive_and_store(self):
        carried.keep_line_base(self.item)
        carried.freeze_line(self.item)
        out = verdicts.line(self.item, source_stands=self.source_ok)
        if out["withdraw"]:
            carried._mark_return(None, self.item, out["withdraw"], at="t")
            out = verdicts.line(self.item, source_stands=self.source_ok)
        carried._apply_line(self.item, out, "anomaly")
        return out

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
        elif name == "source_rejected":
            if not self.item.get("initialCarriedDecision") or not self.source_ok:
                return False
            self.source_ok = False
        else:
            raise ValueError(name)
        self.derive_and_store()
        return True

    def answer(self):
        """What a resend from the line is told (``current_answer``): the record derived again now."""
        again = copy.deepcopy(self)
        again.derive_and_store()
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
        if self.answer() == "합격":
            assert passing, path                                                                     # 3
        assert passing or item["verdict"] in ("재검", "불합격"), path                                 # 4 (재검 is queued)


LINE_ACTIONS = ([("decide", person, verdict) for person in PEOPLE for verdict in ("OK", "NG")]
                + [("undo", person) for person in PEOPLE] + [("source_rejected",)])


def _walk_lines(kind, percent):
    count = 0

    def walk(state, path, ledger):
        nonlocal count
        count += 1
        state.check(path)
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
            restored.derive_and_store()
            restored.check(path + [("restore", len(ledger))])

    walk(Line(kind, percent), [], [])
    return count


def test_every_sequence_of_actions_on_a_line_record_keeps_the_verdict_rules():
    started = time.monotonic()
    counts = {(kind, percent): _walk_lines(kind, percent)
              for kind, percent in itertools.product(("model_pass", "repeat_pass", "review"), (0, 100))}
    assert all(count > 500 for count in counts.values()), counts
    print("line sequences checked:", counts, f"{time.monotonic() - started:.1f}s")


# ------------------------------------------------------------------ the real stack

REAL_DEPTH = 3
STATED = dict(partChecked=True, note="부품을 직접 확인했습니다.")


def _paths(model, actions, depth):
    """Every canonical sequence of ``depth`` actions the pure model accepts, cut where it refuses one."""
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
                    grown = True
                    walk(nxt, path + [action])
        if not grown:
            found.append(path)

    walk(model, [])
    return found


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


def _restart(project):
    """Nothing in memory survives; the project is read again as at a start after a restore or an upgrade."""
    for name in ("_dirty", "_built", "_checking", "_stale", "_open"):
        getattr(carried, name).clear()
    carried.forget(project)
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


def _check_photos(api, base, project, run, models):
    from backend.tests.test_carried_decisions import run_id

    items = {p["id"]: p for p in api.get(run + "/photos", params=dict(limit=500)).json()["items"]}
    queue = {(item.get("run"), str(item.get("photoId"))) for item in
             api.get(base + "/review", params=dict(limit=500, includeClaimed=True)).json()["items"]
             if item["kind"] in ("inspection", "blocked")}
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
    _stored_equals_rebuild(project, run_id(run))                            # 5


def _real_photo_act(clients, run, summary, pid, action, source_run=None):
    from backend.tests.test_carried_decisions import photo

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
    base = run.rsplit("/inspections/", 1)[0]
    from backend.tests.test_carried_decisions import run_id
    found = [item for item in api.get(base + "/review", params=dict(limit=500)).json()["items"]
             if item["kind"] == "second" and item.get("run") == run_id(run) and str(item.get("photoId")) == str(pid)]
    if not found:
        return None
    # The first decision is shown here: with it hidden an inspector is not told that a second opinion is wanted, so
    # they could not choose to disagree or to take the decision back (``test_first_opinion_unseen_2026_12_22``).
    assert found[0]["decision"] == current["decision"] in ("OK", "NG"), found[0]
    for step in (dict(action="claim"), dict(action="disagree")):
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
        _check_photos(api, base, project, run, models)
        carried.idle(30)
        backups.append(([_copy(path) for path in files], before, {pid: (copy.deepcopy(m), p) for pid, (m, p) in models.items()}))
    _restart(project)
    _check_photos(api, base, project, run, models)
    # A restore of the backup taken after the first step: every file as it was then.
    after, _, then = backups[0]
    for memory, path in zip(after, files):
        _put_back(memory, path)
    _restart(project)
    _check_photos(api, base, project, run, then)
    # A backup copied while the second step was written: the ledger from before it, the inspections after it.
    after, before, later = backups[1]
    for memory, path in zip(after[:-1] + before[-1:], files):
        _put_back(memory, path)
    _restart(project)
    _check_photos(api, base, project, run, later)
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
    api.put(base + "/review/settings", json={"secondCheckPercent": 100, "secondCheckBlind": False}).raise_for_status()
    paths = _paths(Photo("model_pass"), REAL_PHOTO_ACTIONS, REAL_DEPTH)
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
    api.put(base + "/review/settings", json={"secondCheckPercent": 100, "secondCheckBlind": False}).raise_for_status()
    paths = _paths(Photo("repeat_pass"), REAL_PHOTO_ACTIONS + [("source_rejected",)], 2)
    names = [f"part-{index}.png" for index in range(len(paths))]
    source = upload(api, base, names)
    source_summary = terminal(api, source)
    for pid in range(1, len(paths) + 1):   # the originals: a person passes each picture
        look(api, source, pid)
        assert api.post(f"{source}/photos/{pid}/decision", json=dict(
            decision="OK", revision=0, policyRevision=source_summary["policyRevision"])).status_code == 200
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


REAL_PHOTO_ACTIONS = ([("decide", person, verdict) for person in ("admin", "member") for verdict in ("OK", "NG")]
                      + [("undo", person) for person in ("admin", "member")]
                      + [("disagree", person) for person in ("admin", "member")])


REAL_LINE_ACTIONS = ([("decide", person, verdict) for person in ("admin", "member") for verdict in ("OK", "NG")]
                     + [("undo", person) for person in ("admin", "member")])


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
    api = clients["admin"]
    records = {r["decisionId"]: r for r in api.get(base + "/decisions", params=dict(limit=500)).json()["items"]}
    # A pass that waits for a second person is in the queue of the other person.
    queue = {item["id"] for who, client in clients.items() for item in client.get(base + "/review", params=dict(
        kind="line", limit=500, **({"includeClaimed": True} if who == "admin" else {}))).json()["items"]}
    with decision_records.connection(store.v2_dir(project)) as db:
        for identifier, (model, path) in models.items():
            record = records[identifier]
            assert (record["verdict"], record.get("humanVerdict")) == (model.item["verdict"], model.item.get("humanVerdict")), (path, record)
            model.check(path)                                                                     # 1, 2
            if record["verdict"] == "재검":
                assert f"line/{identifier}" in queue, (path, record["reasons"])                   # 4
            answer = line_inference.current_answer(project, dict(decisionId=identifier, verdict="합격", reasons=["OK"]))
            assert answer["verdict"] != "합격" or record["verdict"] == "합격", (path, answer)    # 3
            stored = json.loads(db.execute("select body from mes.decisions where id=?", (identifier,)).fetchone()[0])
            fresh = copy.deepcopy(stored)
            carried.derive_line(db, fresh, task=project["task"])
            keys = ("verdict", "reasons", "humanVerdict", "carriedDecision", "lineSecondCheck", "sourceDecisionChanged")
            assert {k: stored.get(k) for k in keys} == {k: fresh.get(k) for k in keys}, (path, stored, fresh)  # 5
        db.rollback()


def test_real_stack_every_sequence_on_a_line_record(team, monkeypatch):  # noqa: F811
    from backend.tests.test_api_v2 import png
    from backend.tests.test_crosscheck_verdict import goodbad, model_pass, stand_in

    app, api = team
    from backend.tests.test_team_server import login
    api.headers.update(login(api, "admin"))
    _, base, project = goodbad(app.state.core, api, "라인 판정 열거")
    clients = _people(app, api, base, monkeypatch)
    stand_in(monkeypatch, model_pass)
    paths = _paths(Line("model_pass", 100), REAL_LINE_ACTIONS, REAL_DEPTH)
    _line_records(project, monkeypatch, len(paths))
    for index in range(len(paths)):   # a second person agrees on the photo only
        keep_line_photo(project, f"line-{index}", png(dot=index))
    # Every action is tried as it is, also taking back another person's waiting pass, which a person who must not
    # know of it cannot do: the first verdict is shown here.
    api.put(base + "/review/settings", json={"secondCheckPercent": 100, "secondCheckBlind": False}).raise_for_status()
    models = {f"line-{index}": (Line("model_pass", 100), []) for index in range(len(paths))}
    ledger = store.v2_dir(project) / decision_records.FILE
    backups, timings = [], []
    for step in range(max(len(path) for path in paths)):
        for index, path in enumerate(paths):
            if step >= len(path):
                continue
            identifier = f"line-{index}"
            model = models[identifier][0]
            action = path[step]
            verdict = action[2] if action[0] == "decide" else None
            body = dict(revision=len(model.item["overrideHistory"]), verdict=verdict, **(STATED if verdict == "OK" else {}))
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
    _check_lines(clients, base, project, then)
    timings.sort()
    print(f"real line sequences: {len(paths)} paths, {len(timings)} confirmations, "
          f"median {timings[len(timings) // 2] * 1000:.0f} ms, p90 {timings[int(len(timings) * .9)] * 1000:.0f} ms")
