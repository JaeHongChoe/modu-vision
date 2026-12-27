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

FILE = "line-ledger.json"
_locks = {}


def lock(directory):
    return _locks.setdefault(str(directory), threading.RLock())


def read(directory):
    try:
        return json.loads((directory / FILE).read_bytes())
    except FileNotFoundError:
        return {}


def save(directory, mark):
    write_json(directory / FILE, mark, durable=os.name == "posix")


def address(directory, enabled):
    """After the schema or a change of destination commits, under the same lock as creation."""
    mark = read(directory)
    if mark.get("address") != enabled or mark.get("creating"):
        mark.pop("creating", None)
        save(directory, dict(mark, address=enabled))


def create(path, schema):
    """Publish only a committed file. No empty public file even on a stop in the middle of creation.
    A concurrent restore wins the name. The receipt of a loss precedes publication and survives retries."""
    from . import carried

    directory = path.parent
    mark = read(directory)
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
        address(directory, False)
        return True
    finally:
        temp.unlink(missing_ok=True)


def require_tables(directory, table):
    if not table and (directory / FILE).exists():
        from . import carried
        carried.ledger_exchanged(directory)
        raise sqlite3.DatabaseError("Empty line ledger")
