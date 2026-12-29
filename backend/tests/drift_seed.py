"""What the drift watch stores, written by hand for tests that send no 200 photos and run no watch loop."""
import hashlib
import json
import os
import sqlite3
import time
from contextlib import closing
from pathlib import Path

from backend.api.v2 import decision_records, drift_gate, drift_watch as watch, store


# For a test of another rule over a bare settings dict, which has no project the watch could have looked at: a manager
# chose to be told only. The watch then holds nothing, by the shipped rule.
WATCH_OFF = {watch.SETTINGS: dict(holdAt="off")}


def baseline(model):
    """The smallest comparison baseline the shipped rule accepts."""
    return dict(modelId=model, builtAt="2026-01-01T00:00:00+00:00", calls=dict(m=30, review=0, reject=0))


# A look of the running loop takes the confirmation from an input that has no 200 photos. What was written by hand here
# never had them: such an input counts as one with a full window, in this process and for this project alone.
_by_hand, _finish = {}, drift_gate.finish


def _finished(directory, *args, full=None, **facts):
    _finish(directory, *args, full=full if full is None else {*full, *_by_hand.get(str(directory), ())}, **facts)


drift_gate.finish = _finished


def confirm_inputs(state, model_id, *streams, ledger=None):
    """Write what a look of the drift watch writes that saw a full window in range on these inputs. The look counts for
    an hour, as if the loop of a running service went on after it."""
    if ledger is None and not (state.directory / decision_records.FILE).is_file():
        with decision_records.connection(state.directory):
            pass    # a window in range was read from a ledger, so there is one
    _by_hand.setdefault(str(state.directory), set()).update(streams)
    facts = drift_gate.read(state.directory)
    if (facts or {}).get("lost"):
        drift_gate.recovered(state.directory)   # before a look can confirm anything, one began the window again
    last = (facts or {}).get("look")
    begun = last["at"] if last and not last["failed"] else time.monotonic() + 3600
    drift_gate.finish(state.directory, drift_gate.number(state.directory), model_id, begun,
                      ledger=watch.ledger_state(state.directory, ledger), basis=watch._basis(state, model_id),
                      confirmed=streams, at=watch.now_iso())


def already_satisfied(monkeypatch):
    """What the fixture ``drift_watch_already_satisfied`` of ``backend/conftest.py`` does. A test that starts a server
    process of its own calls it in there, because no fixture reaches another process."""
    from backend.api.v2 import photo_pages
    shipped, write, based = watch.unwatched, photo_pages.write_metadata, set()

    def with_baseline(db, project, state, **more):
        model, key = state.get("activeModelId"), (str(project["project_dir"]), state.get("activeModelId"))
        if model and watch.START not in state and key not in based:
            based.add(key)
            if (state.get(watch.REFERENCE) or {}).get("modelId") != model:
                state[watch.REFERENCE] = baseline(model)
        return write(db, project, state, **more)

    def unwatched(state, model_id, stream, *, ledger=None, gate=None):
        reason = shipped(state, model_id, stream, ledger=ledger, gate=gate)
        if reason != watch.COLLECTING or gate is not None or getattr(state, "directory", None) is None:
            return reason
        confirm_inputs(state, model_id, watch.RUN if stream == watch.ANY_INPUT else stream, ledger=ledger)
        return shipped(state, model_id, stream, ledger=ledger, gate=gate)

    monkeypatch.setattr(photo_pages, "write_metadata", with_baseline)
    monkeypatch.setattr(watch, "unwatched", unwatched)


def input_key(project, name):
    """``folder:<name>`` as the watch knows it: by the id of the registration that has this name now."""
    if not name.startswith(watch.FOLDER):
        return name
    name = name.removeprefix(watch.FOLDER)
    registry = store.v2_dir(project).parents[2] / "inspection-folders.sqlite"
    if registry.is_file():
        with closing(sqlite3.connect(registry)) as db:
            row = db.execute("select id from folders where name=?", (name,)).fetchone()
        if row:
            return watch.FOLDER + row[0]
    # Named in the settings file only, which the first use of the registry takes over with this id.
    settings = os.environ.get("MODU_INSPECTION_FOLDERS")
    named = json.loads(Path(settings).read_text(encoding="utf-8")) if settings else {}
    fields = [name, *(named.get(kind, {}).get(name) for kind in ("input", "output"))]
    return watch.FOLDER + hashlib.sha256(json.dumps(fields).encode("ascii")).hexdigest()[:32]


def found(project, model="model"):
    """A look found a change that calls for a hold, and the hold is not stored yet."""
    state = store.metadata(project)[0]
    directory = store.v2_dir(project)
    drift_gate.find(directory, drift_gate.number(directory), model, watch._standing(state, model), dict(
        hold=dict(level=2, measures=["brightness"], holdAt="severe", photos=200, inputs=[]),
        notice=dict(eventId="found", type="drift_watch", project=project["id"], modelId=model, state="held", level=2,
                    time=watch.now_iso(), photos=200, input=None, inputName=None, measure=None, inputSource=None,
                    message="found")))


def pending(project, model="model"):
    """Whether a change was found that is not stored as a hold yet."""
    state = store.metadata(project)[0]
    kept = ((drift_gate.read(store.v2_dir(project)) or {}).get("found") or {}).get(model)
    return bool(kept and kept["basis"] == watch._standing(state, model))


def restart(monkeypatch):
    """A new run of the service: nothing it held in memory is left, and it has looked at no project yet."""
    monkeypatch.setattr(drift_gate, "RUN", "another run")
    monkeypatch.setattr(watch, "_SEEN", {})
    monkeypatch.setattr(watch, "_TOLD", {})
