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
_losses = {}  # last confirmed contents, until the receipt can be opened again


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


def read(directory, *, report=True, require_open=False):
    with lock(directory):
        return _read(directory, report=report, require_open=require_open)


def _read(directory, *, report, require_open):
    """Never show unverified fields. An unreadable receipt still proves there was a ledger."""
    try:
        mark = json.loads((directory / FILE).read_bytes())
    except OSError as exc:
        if isinstance(exc, FileNotFoundError) and not os.path.lexists(directory / FILE):
            return {}
        _damaged(directory, report)
        if require_open:
            raise
        return _fallback(directory)
    except (ValueError, RecursionError):
        mark = None
    if not _valid(mark):
        _damaged(directory, report)
        return _fallback(directory)
    result = dict(address=mark["address"])
    if mark.get("creating"):
        result["creating"] = True
    if "loss" in mark:
        loss = mark["loss"]
        result["loss"] = {key: loss[key] for key in ("foundAt", "hadAddress", "missingSince") if loss.get(key) is not None}
    _remember_loss(directory, result)
    return result


def _remember_loss(directory, mark):
    if "loss" in mark:
        _losses[directory] = dict(mark["loss"])
    else:
        _losses.pop(directory, None)


def _damaged(directory, report):
    _checked.pop(directory, None)
    if report and directory not in _unreadable:
        _unreadable.add(directory)
        logging.getLogger(__name__).warning("Cannot read line ledger mark in %s", directory.parent.name)


def _fallback(directory):
    result = dict(address=True)
    if directory in _losses:
        result["loss"] = dict(_losses[directory])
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
    _remember_loss(directory, mark)
    _unreadable.discard(directory)


def address(directory, enabled):
    """A committed ledger is authoritative. Retry a failed receipt on the next opening."""
    try:
        mark = read(directory, require_open=True)
    except OSError:
        return False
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
    first(directory)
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


def numbers_only(db):
    """Is this the ledger that a restore gave a project that had none (``restore_notices._give_ledgers``)? It holds numbers and
    no decision, and no server has completed it. For the question whether a ledger was lost it is none."""
    there = {row[0] for row in db.execute("select name from mes.sqlite_master where type='table'")}
    return ({"restored_numbers", "decisions"} <= there and "hook" not in there
            and db.execute("select 1 from mes.decisions limit 1").fetchone() is None)


def nothing_judged(project, directory, inspections):
    """Has nobody judged anything in this project: no ledger, or one of a restore with numbers only, and no sign of a lost
    one? Whoever opened such a ledger has completed it and written the receipt, so there the receipt is no sign: its loss is."""
    from .decision_records import FILE as LEDGER

    if not os.path.lexists(directory / LEDGER):
        return not expected(project, directory, inspections)
    try:
        with closing(sqlite3.connect(":memory:", uri=True)) as db:
            db.execute("attach database ? as mes", ((directory / LEDGER).resolve().as_uri() + "?mode=ro",))
            if not numbers_only(db):
                there = {row[0] for row in db.execute("select name from mes.sqlite_master where type='table'")}
                if not {"restored_numbers", "decisions", "carry_index"} <= there or db.execute(
                        "select 1 from mes.decisions union all select 1 from mes.carry_index limit 1").fetchone():
                    return False
                return ("loss" not in read(directory, report=False) and not _used_key(project, directory)
                        and not any(_judged(root) for root in inspections))
    except sqlite3.DatabaseError:
        return False   # whoever opens it says so
    return not expected(project, directory, inspections)


def first(directory):
    """Before the first ledger of this project is made: was there one? Then its loss is written down."""
    from . import carried

    mark = read(directory, report=False, require_open=True)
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


def _judged(root):
    # A running watch may have received nothing. A staged photo is not a judgement either.
    try:
        uri = (root / "run.sqlite").resolve().as_uri() + "?mode=ro"
        with closing(sqlite3.connect(uri, uri=True, timeout=0)) as db:
            return db.execute("select 1 from photos where result is not null or decision is not null limit 1").fetchone() is not None
    except (sqlite3.DatabaseError, OSError):
        return True  # a busy or damaged inspection cannot establish that its ledger was empty


def _used_key(project, directory):
    keys = directory.parent.parent.parent / "line-keys.sqlite"
    if not os.path.lexists(keys):
        return False
    with closing(sqlite3.connect(keys.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        if db.execute("select 1 from sqlite_master where type='table' and name='key_stats'").fetchone():
            sql = """select 1 from keys k join key_stats s on k.id=s.id
                     where k.project=? and s.last_used is not null limit 1"""
        else:  # before key_stats, the same successful requests are in the audit
            sql = "select 1 from audit where project=? and event='200' limit 1"
        return db.execute(sql, (project["id"],)).fetchone() is not None


def expected(project, directory, inspections):
    """Without a ledger or receipt, look for a judgement before creating either file."""
    if directory in _unwritten or os.path.lexists(directory / FILE):
        return True
    if not any(_judged(root) for root in inspections) and not _used_key(project, directory):
        return False
    with lock(directory):
        if not os.path.lexists(directory / FILE):
            _unwritten.add(directory)  # create must publish the receipt of the loss first
    return True


class EmptyLedger(sqlite3.DatabaseError):
    """Even the first start, before any follow-up round, must say which file stopped it."""


def require_tables(directory, table):
    if not table:
        # Even without a receipt the file proves there was a ledger. Keep that evidence
        # before an administrator removes the damaged file. Its receiver is unknown.
        with lock(directory):
            if not os.path.lexists(directory / FILE):
                address(directory, True)
        from . import carried
        carried.ledger_exchanged(directory)
        raise EmptyLedger("Empty line ledger")
