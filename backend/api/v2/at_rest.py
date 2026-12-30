"""Has anything been written in a project since the last look at it? Asked of the state of its files, without opening one.

Every write of a project ends in one of its files, whichever thread, process or program makes it. So the change itself says
that a project is due, and no writer can forget to say so: a file that was written, exchanged, removed or put back has
another state. The loops of the service and the first page ask here before they open anything.

The state of a file tells one content from another only when the file was left alone for a while before it was read
(``SETTLED``): two writes can fall into one step of the clock of the file system. Until then nobody rests on it, and the
project is looked at as if nothing had been kept. A look too many is made then, and never one too few."""
import os
import threading
import time
from pathlib import Path

SETTLED = 2 * 10**9   # ns
LEDGER = "line-decisions.sqlite"   # ``decision_records.FILE``


def mark(path):
    """What tells one content of this file from another, None where there is none. A file that cannot be asked is like no
    other, not even like itself a moment ago."""
    try:
        file = os.stat(path)
    except (FileNotFoundError, NotADirectoryError):
        return None
    except OSError:
        return object()
    return file.st_dev, file.st_ino, file.st_size, file.st_mtime_ns, file.st_ctime_ns


def records(directory):
    """The settings, the ledger and the store of the change watch of one project. ``directory``: its ``v2`` folder."""
    folder = str(directory)
    return (mark(os.path.join(os.path.dirname(folder), "project.json")), *(mark(f"{folder}/{name}") for name in (
        "catalog.sqlite", "catalog.sqlite-wal", LEDGER, LEDGER + "-wal", "drift-watch.sqlite")))


def tree(folder, depth=3):
    """The files below a folder of a model, with their state."""
    try:
        with os.scandir(folder) as entries:
            found = sorted(entries, key=lambda entry: entry.name)
    except (FileNotFoundError, NotADirectoryError):
        return ()
    except OSError:
        return (object(),)
    rows = []
    for entry in found:
        rows.append((entry.name, mark(entry.path)))
        if depth and entry.is_dir():
            rows.append(tree(entry.path, depth - 1))
    return tuple(rows)


def inspections(directory):
    """The files of every inspection, and which there are."""
    home = f"{directory}/inspections"
    try:
        names = sorted(os.listdir(home))
    except (FileNotFoundError, NotADirectoryError):
        return ()
    except OSError:
        return (object(),)
    return tuple((name, *(mark(f"{home}/{name}/{file}") for file in (
        "run.sqlite", "run.sqlite-wal", "intake.sqlite", "intake.sqlite-wal"))) for name in names)


def by_heart(directory):
    """What the service knows of a project without a file that says it: a start that raised or is under way, inspections that do
    not open, settings that are lost, a comparison that is made again. Who rests on the files rests on this as well, or
    a project that is stopped in the memory alone would be told to nobody."""
    from . import carried, evaluation_orientation, pass_stops, unstarted

    return (unstarted.known(directory), pass_stops.known(directory), carried.known(directory),
            evaluation_orientation.checking(dict(project_dir=str(directory.parent))))


def everything(directory):
    """What a summary of the project is read from: its records, its inspections and the files of its models."""
    parent = os.path.dirname(str(directory))
    return (records(directory), mark(f"{directory}/line-ledger.json"), mark(f"{directory}/state.json"),
            inspections(directory), tree(f"{parent}/models"))


_jobs = (None, {})


def now():
    """The moment to be noted BEFORE the state of the files is read, for ``settled``."""
    return time.time_ns()


def jobs():
    """``{project folder: ((job, its state), ...)}`` of the ledger of all jobs, read again only when something was written there."""
    global _jobs
    from . import inspection

    ledger, at = inspection.ledger(), now()
    marks = mark(ledger.path), mark(f"{ledger.path}-wal")
    kept = _jobs
    if kept[0] == marks:
        return kept[1]
    found = {}
    with ledger._connect() as db:
        for project, job, state in db.execute("select project_key,id,state from jobs order by id"):
            found.setdefault(project, []).append((job, state))
    found = {project: tuple(rows) for project, rows in found.items()}
    _jobs = (marks if settled(marks, at) else None), found
    return found


def settled(marks, at):
    """Was every one of these files left alone for ``SETTLED`` when its state was read? ``at``: ``now()`` just before that."""
    limit = at - SETTLED

    def old(value):
        if value is None or isinstance(value, (str, bool)):
            return True
        if not isinstance(value, tuple):
            return False
        if len(value) == 5 and all(type(part) is int for part in value):
            return max(value[3], value[4]) < limit
        return all(map(old, value))
    return old(marks)


def ledgers(projects):
    """The ``v2`` folders of the projects that have a decision ledger, by one question to the file system each. A folder that is
    only linked is left out where it is looked at (``linked``)."""
    try:
        names = os.listdir(projects)
    except FileNotFoundError:
        return []
    root = str(projects)
    return [Path(root, name, "v2") for name in names if os.path.isfile(f"{root}/{name}/v2/{LEDGER}")]


def linked(directory):
    return (directory / LEDGER).is_symlink() or directory.is_symlink() or directory.parent.is_symlink()


class Resting:
    """The projects for which one loop has nothing to do, until a file of theirs changes or their own time comes."""

    def __init__(self):
        self._kept, self._guard = {}, threading.Lock()

    def holds(self, directory, marks, also=None):
        with self._guard:
            kept = self._kept.get(str(directory))
        return bool(kept and kept[0] == marks and kept[1] == also and time.monotonic() < kept[2])

    def keep(self, directory, marks, at, until, also=None):
        """``marks``, read at ``at`` (``now``): from before the work that found nothing to do. ``until``: when time alone makes
        the project due (monotonic), None when the loop has to come back at once."""
        with self._guard:
            if until is None or not settled(marks, at):
                self._kept.pop(str(directory), None)
            else:
                self._kept[str(directory)] = marks, also, until

    def forget(self):
        with self._guard:
            self._kept.clear()
