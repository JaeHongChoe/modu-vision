"""The order of what waits in one project, in memory, for a page far down a long list and for the sums of 오늘.

The place of a photo in the list depends on every photo in front of it: which of them still have a file, which somebody claimed.
SQLite can only walk there, and while it walks nobody can store a decision (a reader of the ledger keeps every writer out until it
has ended). So the small rows of ``trend_waiting`` that can be many (the ordinary re-checks and the passes the model gave) are kept
here as arrays, in the order of the list. A page then costs the same wherever it lies.

THIS DECIDES NOTHING AND IS NEVER OLDER THAN THE ANSWER. ``trend_waiting_changes`` names every row that was written since the arrays
were read. ``now`` reads these again inside the transaction of the answer, so the arrays say what the ledger says at that moment.
The rows are read in short parts (``STEP``), each a transaction of its own; what changes meanwhile is among the changes. A reading that
its request has no time to finish goes on with the next one.

A ledger with few rows is asked itself (``FEW``). So is one with a row whose name or time has no place here (``Unusable``)."""
from bisect import bisect_left
from collections import OrderedDict
from functools import cached_property
import json
import os
import threading
import time
from typing import NamedTuple

import numpy as np

from . import waiting_records

FEW = 2_000           # so many rows are walked through in the ledger: a few milliseconds
STEP = 5_000          # so many rows are read in one transaction
KEPT = 4_000_000      # rows of all projects together, some 50 bytes each. The ones asked last stay.
PHOTO = 40            # bits of the number of a photo in ``code``
NO_TIME = "~"         # behind every time


class Unusable(Exception):
    """The ledger has a row that the arrays cannot hold as SQLite sorts it."""


class Part(NamedTuple):
    first: np.ndarray   # what the rows are sorted by first: the time of a pass, the ``rank`` of a re-check
    code: np.ndarray    # the inspection (its number in ``Order.runs``) and the photo
    basis: np.ndarray   # number in ``Order.bases``

    def __len__(self):
        return len(self.code)


EMPTY = (Part(np.empty(0, "S32"), np.empty(0, np.int64), np.empty(0, np.int32)),
         Part(np.empty(0, np.float64), np.empty(0, np.int64), np.empty(0, np.int32)))
PASSES, OPEN = 0, 1


class Names:
    """Numbers for texts that come again and again. They are only added to, so every ``Order`` of a ledger shares them."""

    def __init__(self):
        self.all, self.number = [], {}

    def of(self, text):
        if (found := self.number.get(text)) is None:
            with _lock:
                if (found := self.number.get(text)) is None:
                    self.all.append(text)
                    found = self.number[text] = len(self.all) - 1
        return found


class Order:
    """The rows at one moment. Never changed: ``after`` makes the next one."""

    def __init__(self, seq, mark, runs, bases, parts):
        self.seq, self.mark, self.runs, self.bases, self.parts = seq, mark, runs, bases, parts
        self._there = None

    def __len__(self):
        return sum(map(len, self.parts))

    # ------------------------------------------------------------------ rows

    def photo(self, part, row):
        code = int(self.parts[part].code[row])
        return self.runs.all[code >> PHOTO], code & (1 << PHOTO) - 1

    def name(self, part, row):
        return "%s-%d" % self.photo(part, row)

    def key(self, part, row):
        first = self.parts[part].first[row]
        return (first.decode(), self.name(part, row)) if part == PASSES else (float(first), *self.photo(part, row))

    def basis(self, part, row):
        return self.bases.all[self.parts[part].basis[row]]

    def codes(self, names):
        """The rows of these records, as far as there can be any."""
        found = []
        for name in names:
            run, _, photo = name.rpartition("-")
            if (number := self.runs.number.get(run)) is not None and photo.isascii() and photo.isdecimal() and len(photo) < 13:
                found.append(number << PHOTO | int(photo))
        return np.array(sorted(found), np.int64)

    @cached_property
    def tops(self):
        """``{inspection: the highest number of a photo that waits}``."""
        top = np.zeros(len(self.runs.all), np.int64)
        for part in self.parts:
            np.maximum.at(top, part.code >> PHOTO, part.code & (1 << PHOTO) - 1)
        return {self.runs.all[number]: int(top[number]) for number in np.flatnonzero(top)}

    # ------------------------------------------------------------------ questions over all rows

    def there(self, folders):
        """Of each part: which rows have a photo that can be opened. ``folders``: ``{inspection: held_now.photos_there}``; one that is
        not named has none."""
        if self._there and self._there[0] == folders:
            return self._there[1]
        last, gone = np.zeros(len(self.runs.all), np.int64), []
        for run, folder in folders.items():
            if (number := self.runs.number.get(run)) is not None and number < len(last):
                last[number] = folder.last
                if folder.gone:
                    gone.append(np.fromiter(folder.gone, np.int64, len(folder.gone)) | number << PHOTO)
        gone = np.sort(np.concatenate(gone)) if gone else None
        found = []
        for part in self.parts:
            photo = part.code & (1 << PHOTO) - 1
            shown = (photo > 0) & (photo <= last[part.code >> PHOTO])
            found.append(shown if gone is None else shown & ~among(part.code, gone))
        self._there = folders, found
        return found

    def of_bases(self, part, texts):
        return among(self.parts[part].basis, np.array(sorted(
            self.bases.number[text] for text in texts if text in self.bases.number), np.int32))

    def by_run(self, part, chosen, *, bases=False):
        """``[(row, number)]`` of the ``chosen`` rows: the first one of each inspection, in the order of the list, and how many it
        has. ``bases``: of each basis in it."""
        rows = np.flatnonzero(chosen)
        group = self.parts[part].code[rows] >> PHOTO
        if bases:
            group = group << 32 | self.parts[part].basis[rows]
        _, first, number = np.unique(group, return_index=True, return_counts=True)
        return list(zip(rows[first].tolist(), number.tolist()))

    # ------------------------------------------------------------------ the next moment

    def after(self, db, names, seq, mark):
        """The order once the rows of ``names`` are read again."""
        part_of = {waiting_records.PASSED: PASSES, waiting_records.PHOTO: OPEN}
        fresh = [], []
        for name, kind, at, rank, basis in db.execute(
                f"""select id,kind,at,rank,basis from mes.trend_waiting where id in (select value from json_each(?))
                    and (kind={waiting_records.PASSED} or {waiting_records.ORDINARY})""", (json.dumps(names),)).fetchall():
            fresh[part_of[kind]].append((self._first(part_of[kind], at, rank), self._code(name), self.bases.of(basis or "")))
        old, parts = self.codes(names), []
        for number, part in enumerate(self.parts):
            if len(old) and (known := among(part.code, old)).any():
                part = Part(*(column[~known] for column in part))
            if fresh[number]:
                part = self._with(number, part, fresh[number])
            parts.append(part)
        return Order(seq, mark, self.runs, self.bases, parts)

    def _with(self, number, part, rows):
        so_far = Order(0, None, self.runs, self.bases, [part, part])   # for the names of its rows
        new = self._part(number, rows)
        ours = Order(0, None, self.runs, self.bases, [new, new])
        rows = sorted(range(len(new)), key=lambda row: ours.key(number, row))
        places = [bisect_left(range(len(part)), ours.key(number, row), key=lambda row: so_far.key(number, row)) for row in rows]
        columns = []
        for before, added in zip(part, new):
            if added.dtype.itemsize > before.dtype.itemsize:
                before = before.astype(added.dtype)
            columns.append(np.insert(before, places, added[rows]))
        return Part(*columns)

    def _part(self, number, rows):
        first, code, basis = zip(*rows)
        try:
            return Part(np.array(first, "S" if number == PASSES else np.float64), np.array(code, np.int64), np.array(basis, np.int32))
        except (UnicodeEncodeError, OverflowError) as exc:
            raise Unusable from exc

    def _first(self, number, at, rank):
        if number == OPEN:
            return rank
        if at is not None and (not isinstance(at, str) or at >= NO_TIME):
            raise Unusable
        return NO_TIME if at is None else at

    def _code(self, name):
        run, _, photo = name.rpartition("-") if isinstance(name, str) else ("", "", "")
        if not run or run in (".", "..") or "/" in run or "\\" in run or not photo.isascii() or not photo.isdecimal() or len(photo) > 12 or photo != str(int(photo)):
            raise Unusable
        return self.runs.of(run) << PHOTO | int(photo)


def among(values, some):
    """Which of ``values`` are in ``some``, which is sorted."""
    if not len(some):
        return np.zeros(len(values), bool)
    return some[np.minimum(np.searchsorted(some, values), len(some) - 1)] == values


class _Reading:
    """The first reading of a ledger. ``go`` reads on from where the last request stopped."""

    def __init__(self, seq, mark):
        self.order = Order(seq, mark, Names(), Names(), EMPTY)
        self.lock, self.found, self.after, self.done = threading.Lock(), ([], []), None, 0

    # The four questions in the order of the list, each by the index that has it: SQLite sorts nothing.
    PARTS = ((PASSES, f"""select at,id,null,basis from mes.trend_waiting indexed by trend_waiting_oldest
                          where kind={waiting_records.PASSED} and at is not null and (at,id)>(?,?) order by at,id limit {{}}""", ("", "")),
             (PASSES, f"""select null,id,null,basis from mes.trend_waiting indexed by trend_waiting_oldest
                          where kind={waiting_records.PASSED} and at is null and ? is null and id>? order by id limit {{}}""", (None, "")),
             (OPEN, f"""select rank,{waiting_records.RUN},photo,basis from mes.trend_waiting indexed by trend_waiting_open
                        where {waiting_records.ORDINARY} and (rank,{waiting_records.RUN},photo)>(?,?,?)
                        order by rank,{waiting_records.RUN},photo limit {{}}""", (-np.inf, "", -1)))

    def go(self, db, deadline):
        while self.done < len(self.PARTS):
            part, query, start = self.PARTS[self.done]
            rows = db.execute(query.format(STEP), self.after or start).fetchall()
            order = self.order
            if rows:
                self.found[part].append(order._part(part, [
                    (order._first(part, at, at), order._code(name if photo is None else f"{name}-{photo}"), order.bases.of(basis or ""))
                    for at, name, photo, basis in rows]))
                self.after = rows[-1][:2] if part == PASSES else rows[-1][:3]
            if len(rows) < STEP:
                self.done, self.after = self.done + 1, None
            elif time.monotonic() >= deadline:
                return None
        parts = [Part(*map(np.concatenate, zip(*found))) if found else EMPTY[number] for number, found in enumerate(self.found)]
        return Order(self.order.seq, self.order.mark, self.order.runs, self.order.bases, parts)


_lock = threading.Lock()
_orders = OrderedDict()   # ledger -> its ``Order``; None: ``Unusable``, with the change that was the last one then
_readings = {}            # ledger -> ``_Reading``


def few(db, limit=None):
    """Are there so few rows that the ledger itself is asked?"""
    limit = FEW if limit is None else limit
    return not any(db.execute(f"select 1 from mes.trend_waiting indexed by {index} where {which} limit 1 offset ?", (limit,)).fetchone()
                   for index, which in (("trend_waiting_oldest", f"kind={waiting_records.PASSED}"),
                                        ("trend_waiting_open", waiting_records.ORDINARY)))


def last(db):
    return db.execute("select seq,mark from mes.trend_waiting_changes order by seq desc limit 1").fetchone()


def follows(db, seq, mark):
    """Is everything that changed since still named? The first change that is not known to the arrays follows on this one."""
    return db.execute("select 1 from mes.trend_waiting_changes where seq=? and mark=?", (seq, mark)).fetchone() is not None


def _changed(db, order, limit):
    return db.execute("select seq,id,mark from mes.trend_waiting_changes where seq>? order by seq limit ?", (order.seq, limit)).fetchall()


def _advance(db, order, rows):
    if not rows:
        return order
    return order.after(db, list({name for _, name, _ in rows if name is not None}), rows[-1][0], rows[-1][2])


def _keep(path, order):
    with _lock:
        _orders[path] = order
        _orders.move_to_end(path)
        while len(_orders) > 1 and sum(len(kept) for kept in _orders.values() if isinstance(kept, Order)) > KEPT:
            _orders.popitem(last=False)


def _key(path):
    return os.path.realpath(path)


def ready(db, path, deadline):
    """The order of this ledger, at most ``STEP`` changes old. Every statement is a transaction of its own. None: the ledger is asked
    itself. TimeoutError: it is not read to its end yet, and the next request goes on with it."""
    path = _key(path)
    if not db.execute("select 1 from mes.sqlite_master where name='trend_waiting_changes'").fetchone():
        return None
    while True:
        order = _orders.get(path)
        if order is None or not follows(db, *(order if isinstance(order, tuple) else (order.seq, order.mark))):
            order = _first(db, path, deadline)
        if isinstance(order, tuple):
            return None
        rows = _changed(db, order, STEP + 1)
        if len(rows) <= STEP:
            _keep(path, order)
            return order
        try:
            _keep(path, _advance(db, order, rows[:STEP]))
        except Unusable:
            _keep(path, tuple(last(db)))
            return None
        if time.monotonic() >= deadline:
            raise TimeoutError


def prepared(db, path, deadline):
    """For the background: read on in the order of a large ledger, before anybody asks. False: it is not read to its end yet."""
    with _lock:
        if _key(path) in _orders or sum(len(kept) for kept in _orders.values() if isinstance(kept, Order)) > KEPT // 2:
            return True   # whoever asks reads the rest, and the ledgers that are asked stay
    if few(db):
        return True
    try:
        ready(db, path, deadline)
    except TimeoutError:
        return False
    return True


def _first(db, path, deadline):
    with _lock:
        reading = _readings.get(path)
    if reading is None or not follows(db, reading.order.seq, reading.order.mark):
        made = _Reading(*last(db))
        with _lock:
            # Two requests may have come to this: they read it together.
            reading = _readings[path] = made if _readings.get(path) is reading else _readings[path]
    if not reading.lock.acquire(timeout=max(0, deadline - time.monotonic())):
        raise TimeoutError
    try:
        order = _orders.get(path)
        if isinstance(order, Order) and follows(db, order.seq, order.mark):
            return order   # whoever had the lock before has finished it
        try:
            order = reading.go(db, deadline)
        except Unusable:
            order = tuple(last(db))
        if order is None:
            raise TimeoutError
        _keep(path, order)
        with _lock:
            if _readings.get(path) is reading:
                del _readings[path]
        return order
    finally:
        reading.lock.release()


def now(db, path, order):
    """``order`` as the ledger is in the transaction of ``db``. None: too much changed since; let go of the ledger and ask ``ready``
    again."""
    if not follows(db, order.seq, order.mark):
        return None
    rows = _changed(db, order, STEP + 1)
    if len(rows) > STEP:
        return None
    try:
        latest = _advance(db, order, rows)
    except Unusable:
        _keep(_key(path), tuple(last(db)))
        return None
    if latest is not order:
        _keep(_key(path), latest)   # nobody can have a later one: no write ends while this transaction is open
    return latest
