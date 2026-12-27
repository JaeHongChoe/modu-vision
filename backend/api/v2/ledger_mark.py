"""The project keeps this receipt beside the ledger. It contains no destination or signing key."""
from contextlib import closing
from datetime import datetime, timezone
import json
import logging
import os
from pathlib import Path
import sqlite3
import tempfile
import threading

from backend.team_restore import write_json
from .history_entries import timed

FILE = "line-ledger.json"
_locks = {}
_checked = {}  # the receipt last checked against the ledger
_unreadable = set()
_unwritten = set()


def lock(directory):
    return _locks.setdefault(str(directory), threading.RLock())


def _valid(mark):
    if (not isinstance(mark, dict) or not isinstance(mark.get("address"), bool)
            or not isinstance(mark.get("creating", False), bool)):
        return False
    if "loss" not in mark:
        return not mark.get("creating")
    loss = mark["loss"]
    return (isinstance(loss, dict) and timed(loss.get("foundAt")) and isinstance(loss.get("hadAddress"), bool)
            and (loss.get("missingSince") is None or timed(loss["missingSince"])))


def read(directory, *, report=True):
    """Never show unverified fields. An unreadable receipt still proves there was a ledger."""
    try:
        mark = json.loads((directory / FILE).read_bytes())
    except FileNotFoundError:
        return {}
    except (OSError, ValueError, RecursionError):
        mark = None
    if not _valid(mark):
        with lock(directory):
            _checked.pop(directory, None)
            if report and directory not in _unreadable:
                _unreadable.add(directory)
                logging.getLogger(__name__).warning("Cannot read line ledger mark in %s", directory.parent.name)
        return dict(address=True)
    result = dict(address=mark["address"])
    if mark.get("creating"):
        result["creating"] = True
    if "loss" in mark:
        loss = mark["loss"]
        result["loss"] = {key: loss[key] for key in ("foundAt", "hadAddress", "missingSince") if loss.get(key) is not None}
    return result


def _stamp(directory):
    info = (directory / FILE).stat()
    return info.st_ino, info.st_size, info.st_ctime_ns


def current(directory):
    """Only one stat on the usual opening. Read the receipt again if it changed or disappeared."""
    try:
        return _checked.get(directory) == _stamp(directory)
    except OSError:
        return False


def save(directory, mark):
    write_json(directory / FILE, mark, durable=os.name == "posix")
    _unreadable.discard(directory)


def address(directory, enabled):
    """A committed ledger is authoritative. Retry a failed receipt on the next opening."""
    mark = read(directory)
    try:
        if directory in _unreadable or mark.get("address") != enabled or mark.get("creating"):
            mark.pop("creating", None)
            save(directory, dict(mark, address=enabled))
        _checked[directory] = _stamp(directory)
    except OSError:
        _checked.pop(directory, None)
        if directory not in _unwritten:
            _unwritten.add(directory)
            logging.getLogger(__name__).warning("Cannot write line ledger mark in %s", directory.parent.name)
        return False
    _unwritten.discard(directory)
    return True


def create(path, schema):
    """Publish only a committed file. No empty public file even on a stop in the middle of creation.
    A concurrent restore wins the name. The receipt of a loss precedes publication and survives retries."""
    from . import carried

    directory = path.parent
    mark = read(directory, report=False)
    if directory in _unwritten:
        mark = dict(mark, address=True)
    if mark and not mark.get("creating"):
        carried.ledger_exchanged(directory)
        loss = dict(foundAt=datetime.now(timezone.utc).isoformat(), hadAddress=mark["address"])
        # A second disappearance must not clear an outstanding warning about a receiver.
        previous = mark.get("loss")
        if previous and previous["hadAddress"]:
            loss.update(hadAddress=True, missingSince=previous.get("missingSince", previous["foundAt"]))
        save(directory, dict(address=False, creating=True, loss=loss))
        logging.getLogger(__name__).error("Line ledger missing in %s at %s. Line decisions lost, restore address=%s",
                                         directory.parent.name, loss["foundAt"], loss["hadAddress"])
    with tempfile.NamedTemporaryFile(dir=directory, delete=False) as stream:
        temp = Path(stream.name)
    try:
        with closing(sqlite3.connect(":memory:")) as db, db:
            db.execute("attach database ? as mes", (str(temp),))
            db.execute("begin immediate")
            schema(db)
            carried.born(db, directory)
        try:
            os.link(temp, path)
        except FileExistsError:
            return False
        return True
    finally:
        temp.unlink(missing_ok=True)


class EmptyLedger(sqlite3.DatabaseError):
    """Even the first start, before any follow-up round, must say which file stopped it."""


def require_tables(directory, table):
    if not table and (directory / FILE).exists():
        from . import carried
        carried.ledger_exchanged(directory)
        raise EmptyLedger("Empty line ledger")
