"""What the server refused: nothing is sent again without end and without a trace.

Photos inspected apart and not-delivered reports are sent until the server has them. A refusal is one of three:
  key       401, 403: the server does not take this line key. Nothing more is sent, no photo is touched. It goes on
            when a part's own request is answered again, or with the next start of the gateway.
  content   400, 409, 413, 415, 422: the server refuses this one for what it is. It is put aside, counted and
            shown with its reason, and sent again only by hand (doctor.py --send-again).
  later     everything else (no connection, 404 of a server without the call, 429, 5xx, and a 409 for the state
            of the project, which every request would get): sent again, ever more slowly.

A photo put aside stays where it is, in unattributed/; the record here names it. It is told by name, size and time of
the file, so a new photo under the same name is a new one.
"""
from datetime import datetime, timezone
import hashlib
import json
import logging
import os
from pathlib import Path
import threading

LOG = logging.getLogger("modu.gateway")
FOLDER = "refused"
KEY, CONTENT, LATER = "key", "content", "later"
PHOTO, REPORT = "photo", "report"
LONGEST = 600.0   # seconds between two attempts at the most
PROJECT = {"inference_busy", "line_model_mode", "model_not_designated", "model_unavailable", "model_not_ready",
           "model_deleted", "unsupported_model"}


def judge(status, code=None):
    if status in (401, 403):
        return KEY
    return CONTENT if status in (400, 409, 413, 415, 422) and code not in PROJECT else LATER


def identify(kind, name, *more):
    return hashlib.sha256("\0".join(map(str, (kind, name, *more))).encode("utf-8", "surrogatepass")).hexdigest()[:32]


def photo_id(path):
    found = os.stat(path)
    return identify(PHOTO, Path(path).name, found.st_size, found.st_mtime_ns)


class Refusals:
    def __init__(self, folder):
        self.folder = Path(folder) / FOLDER
        self.lock = threading.Lock()
        self.known = {}        # id -> record
        self.stopped = None    # why nothing is sent at all
        self.delayed = None    # why the last attempt has to be repeated
        self.look()

    def look(self):
        """Somebody may have asked for another attempt: a record that is gone counts no more. One that could not be
        stored is stored now: the check command knows only the files."""
        with self.lock:
            left = [item for item in self.known.items() if not item[1].get("stored")]
        for ident, record in left:
            self._store(ident, record)
        try:
            names = {entry.name[:-5] for entry in os.scandir(self.folder) if entry.name.endswith(".json")}
        except FileNotFoundError:
            names = set()
        except OSError:
            return
        with self.lock:
            for ident in [ident for ident, record in self.known.items() if ident not in names and record.get("stored")]:
                del self.known[ident]
            new = names - self.known.keys()
        found = {ident: self._read(ident) for ident in new}   # without the lock: `summary` is asked on the PLC cycle
        with self.lock:
            self.known = {**found, **self.known}

    def _read(self, ident):
        try:
            return dict(json.loads((self.folder / f"{ident}.json").read_text(encoding="utf-8")), stored=True)
        except (OSError, ValueError, TypeError):
            return dict(kind=PHOTO, name="?", reason="record_unreadable", at="", stored=True)

    def __contains__(self, ident):
        return ident in self.known

    def add(self, kind, name, ident, reason):
        record = dict(kind=kind, name=name, reason=reason, at=datetime.now(timezone.utc).isoformat())
        LOG.error("%s refused by the server, not sent again until asked: %s (%s)", kind, name, reason)
        error = self._store(ident, record)
        if error:   # known in this run, and look() tries again
            LOG.warning("refusal not recorded yet (%s)", type(error).__name__)
        with self.lock:
            self.known[ident] = record

    def _store(self, ident, record):
        try:
            self.folder.mkdir(parents=True, exist_ok=True)
            temporary = self.folder / f".{ident}.tmp"
            temporary.write_text(json.dumps(record, ensure_ascii=False), encoding="utf-8")
            os.replace(temporary, self.folder / f"{ident}.json")
            record["stored"] = True
        except OSError as error:
            return error

    def keep(self, kind, idents):
        """Forget the records of this kind whose photo is no longer there."""
        with self.lock:
            gone = [ident for ident, record in self.known.items() if record["kind"] == kind and ident not in idents]
            for ident in gone:
                del self.known[ident]
        for ident in gone:
            (self.folder / f"{ident}.json").unlink(missing_ok=True)

    def stop(self, reason):
        if self.stopped is None:
            LOG.error("the server refuses the line key (%s): nothing more is sent apart from the parts themselves", reason)
        self.stopped = reason

    def resume(self):
        self.stopped = None

    def summary(self):
        """For the state file."""
        with self.lock:
            records = list(self.known.values())
        latest = max(records, key=lambda record: record["at"], default=None)
        return dict(refusedPhotos=sum(r["kind"] == PHOTO for r in records),
                    refusedReports=sum(r["kind"] == REPORT for r in records),
                    refusedReason=latest and latest["reason"], sendingStopped=self.stopped, sendingDelayed=self.delayed)


# ---------------------------------------------------------------------- for the check command

def records(folder):
    return list(Refusals(folder).known.values())


def send_again(folder):
    """Every refused photo and report is sent once more. Returns how many."""
    count = 0
    for path in (Path(folder) / FOLDER).glob("*.json"):
        path.unlink(missing_ok=True)
        count += 1
    return count
