"""What a comparison needs of the input record of a training, found without reading the whole record again.

The record (``manifests/<digest>/manifest.json``) never changes and is named by its digest. With 100,000 photos it has 40 MiB
of JSON, and a save of one label needs a few rows of it. Beside it lies ``comparison-<FORM>.bin``: where each photo stands in
the record, a digest of each row, and the ties of the photos as numbers (``evidence_units``). It holds no judgement. A row
is always read from the record itself, by the same functions as before.

The record stays the judge. Its digest is checked whenever its stamp is not the one that was checked in this process, and one
that is damaged, replaced or gone raises as ``model_manifests.read`` does. The file beside it carries the digest of the record
and one of its own content. Where one of them is wrong, or the file is missing, it is made again from the record. A backup
takes it along, and a copy without it is complete.

Nothing of it stays in the memory of the process: a save reads the tables it needs and lets them go.
"""
import hashlib
import json
import os
import struct
import tempfile
import threading
from collections import OrderedDict
from collections.abc import Mapping
from functools import cached_property
from pathlib import Path

import numpy as np

from . import evidence_units, label_names, model_manifests, read_form, store
from .errors import ApiV2Error

FORM = 2   # Raised when the file says something else than before (``test_label_save_form_2026_12_29.py`` watches this).
NAME = f"comparison-{FORM}.bin"
MAGIC = b"MVINPUT1"
COMPARED, TEST, CARRIED, DEFECT = 1, 2, 4, 8
# What was checked in this process: the stamp of a record and of the file beside it. Half a KiB for each, so at most 10 MiB:
# 200 projects with 30 models and two later evaluations of each. One beyond it has its digest checked again (0.1 s).
_CHECKED = 20_000
_checked: OrderedDict = OrderedDict()
_lock = threading.Lock()
_making: dict = {}


def _digest(data):
    return hashlib.blake2b(data, digest_size=16).digest()


def _table(rows, width, kind=np.uint8):
    return np.frombuffer(b"".join(rows), kind).reshape(-1, width)


def _places(data, manifest, photos):
    """``(at, size)`` of every photo in the text of the record, or None for a record in another form than ``encoded`` gives."""
    encoded, state = model_manifests.encoded, manifest["state"]
    at = 1
    for level, key in ((manifest, "state"), (state, "photos")):
        for name in sorted(level):
            start = encoded(name) + b":"
            if data[at:at + len(start)] != start:
                return None
            at += len(start)
            if name == key:
                break
            at += len(encoded(level[name])) + 1
        at += 1   # the bracket of the object that follows
    places = []
    for pid, photo in photos.items():
        name, row = encoded(pid) + b":", encoded(photo)
        begin = at + len(name)
        if data[at:begin] != name or data[begin:begin + len(row)] != row:
            return None
        places.append((begin, len(row)))
        at = begin + len(row) + 1
    return places


def _made(manifest, data, digest):
    """The header and the tables. A record that a comparison cannot use raises here, as it did for the reading of all of it."""
    from . import inspection_region, missed_evidence
    from .duplicate_labels import UPRIGHT
    from .model_description import catalogue_labels

    frozen, encoded = manifest["state"], model_manifests.encoded
    photos = frozen["photos"]
    measured = bool((manifest.get("options") or {}).get("evaluationOf"))
    # An old project could have two distinct classes with the same comparison key.
    # Follow their exact spelling through renames before comparing today's labels.
    spelled = {row["label"] for row in photos.values() if row.get("label")}
    twins = len({model_manifests._name(label) for label in spelled}) != len(spelled)
    labels = sorted(spelled.union(catalogue_labels(frozen)))   # those without a photo too, as ``store.all_labels``
    # The names that only looked like the good one then (``label_names.apart``).
    others = label_names.apart(frozen) if manifest.get("task") == "classification" else frozenset()
    places = _places(data, manifest, photos) if data is not None else None
    rows = [encoded(photo) for photo in photos.values()]
    if inline := places is None:
        ends = np.cumsum([0, *map(len, rows)], dtype=np.int64)
        places = list(zip(ends[:-1].tolist(), map(len, rows)))
    flags, names = [], set()
    for photo in photos.values():
        flag = CARRIED if missed_evidence.flag(photo, "carried") else 0
        flag |= TEST if photo.get("split") == "test" else 0
        if not measured and photo.get("split") in ("val", "test"):
            flag |= COMPARED
            old = missed_evidence.present(photo)
            marks = model_manifests._marks(old) if old is not None else None
            if twins and marks and old.get("label"):
                names.add((1, old["label"]))
            for name in model_manifests.names_of(marks or {}):
                names.add((0, name))
        flags.append(flag)
    header = dict(
        form=FORM, record=digest, inline=inline, twins=twins, measured=measured, names=sorted(names),
        start=len(frozen.get("labelRenames") or ()), explicit=store.explicit_roles(frozen), labels=labels,
        good=model_manifests._good_in_force(frozen, labels),
        region=inspection_region.digest_of(frozen.get(inspection_region.APPLIED)),
        baseline="editBaseline" in manifest,
        normal_names=model_manifests._good_keys(frozen, store.normal_names(frozen)) if measured else None,
        settings={k: v for k, v in frozen.items() if k in ("review_threshold", "missRateTarget", "autoOkOverride",
                                                           "calibrations")} if measured else {})
    raw = [pid.encode() for pid in photos]
    tables = dict(pids=np.array(raw or [b""], bytes)[:len(raw)], places=np.array(places, np.int64).reshape(-1, 2),
                  flags=np.array(flags, np.uint8), rows=_table(map(_digest, rows), 16))
    header["ordered"] = _order(tables["pids"]) is None
    tables["state"] = np.frombuffer(encoded({key: value for key, value in frozen.items() if key != "photos"}), np.uint8)
    tables["used"] = np.frombuffer(encoded(sorted(spelled)), np.uint8)
    if inline:
        tables["text"] = np.frombuffer(b"".join(rows), np.uint8)
    if "editBaseline" in manifest:
        kept = manifest["editBaseline"]
        tables["before"] = np.array([pid.encode() for pid in kept] or [b""], bytes)[:len(kept)]
        tables["before_digests"] = _table(map(bytes.fromhex, kept.values()), 32)
    if measured:
        tables["measured"] = _table(model_manifests._compared_rows(photos, others=others).values(), 32)
    else:
        trained = evidence_units.Trained(manifest)
        tested = [at for at, flag in enumerate(flags) if flag & TEST]
        for at, (_, defect) in zip(tested, trained.test.values()):
            tables["flags"][at] |= DEFECT if defect else 0
        ties = np.zeros((len(tested), 3), np.int64)
        for row, (own, _) in zip(ties, trained.test.values()):
            row[:len(own)] = own
        tables.update(tested=np.array(tested, np.int64), ties=ties, tied=np.argsort(ties.ravel(), kind="stable"),
                      learned=trained.learned, earlier=trained.earlier)
        carried = [at for at, flag in enumerate(flags) if flag & CARRIED and flag & COMPARED]
        shas = list(photos.values()) if carried else []
        tables["carried"] = np.array([[at, evidence_units.token("file", shas[at]["sha256"]) if shas[at].get("sha256") else 0]
                                      for at in carried], np.int64).reshape(-1, 2)
        upright = (frozen.get(UPRIGHT) or {}).get("hashes") or {}
        header.update(parent=trained.parent,
                      upright={sha: upright[sha] for at in tested if (sha := json.loads(rows[at]).get("sha256")) in upright}
                      if upright else {})
        # Two records with the same tested and learned photos have the same evidence.
        header["evidence"] = hashlib.blake2b(b"".join(
            [b"\0".join(raw[at] for at in tested), tables["flags"][tested].tobytes(), ties.tobytes(),
             trained.learned.tobytes()]), digest_size=16).hexdigest()
    compared = [at for at, flag in enumerate(flags) if flag & COMPARED]
    header["signature"] = hashlib.blake2b(b"".join(
        [b"\0".join(raw[at] for at in compared), tables["rows"][compared].tobytes(), bytes([twins])]),
        digest_size=16).hexdigest()
    return header, tables


def _written(header, tables):
    parts, at, table = [], 0, {}
    for name, values in tables.items():
        values = np.ascontiguousarray(values)
        data = values.tobytes()
        table[name] = [values.dtype.str, list(values.shape), at]
        padding = -len(data) % 16
        parts += [data, b"\0" * padding]
        at += len(data) + padding
    body = b"".join(parts)
    head = json.dumps(dict(header, tables=table, content=hashlib.sha256(body).hexdigest())).encode()
    head += b" " * (-(len(MAGIC) + 8 + 32 + len(head)) % 16)
    return b"".join([MAGIC, struct.pack("<Q", len(head)), hashlib.sha256(head).digest(), head, body])


class Unusable(ValueError):
    """The file beside a record is damaged, of another form or of another record: it is made again."""


class _File:
    """Read where it is asked, never mapped: a bad block or a file cut short is an error of one save, not the end of the server."""

    def __init__(self, path):
        self._file = os.open(path, os.O_RDONLY | getattr(os, "O_BINARY", 0))

    def __del__(self):
        if hasattr(self, "_file"):
            os.close(self._file)

    def read(self, at, size):
        parts = []
        os.lseek(self._file, at, os.SEEK_SET)   # not ``pread``: Windows has none. One loaded record has one reader.
        while size > 0:
            part = os.read(self._file, min(size, 1 << 30))
            if not part:
                raise Unusable
            parts.append(part)
            size -= len(part)
        return b"".join(parts)

    def size(self):
        return os.fstat(self._file).st_size


class _Text:
    def __init__(self, data):
        self.data = data

    def read(self, at, size):
        return self.data[at:at + size]


class _Tables:
    """Each table when it is asked for the first time."""

    def __init__(self, file, begin, table):
        self._file, self._begin, self._table, self._read = file, begin, table, {}

    def __contains__(self, name):
        return name in self._table

    def __getitem__(self, name):
        if name not in self._read:
            kind, shape, at = self._table[name]
            kind = np.dtype(kind)
            data = self._file.read(self._begin + at, int(np.prod(shape)) * kind.itemsize)
            self._read[name] = np.frombuffer(data, kind).reshape(shape)
        return self._read[name]


def _opened(path, digest, *, check):
    file = _File(path)
    first = file.read(0, 48)
    if first[:8] != MAGIC:
        raise Unusable
    size, = struct.unpack("<Q", first[8:16])
    if 48 + size > file.size():
        raise Unusable
    head = file.read(48, size)
    if hashlib.sha256(head).digest() != first[16:48]:
        raise Unusable
    header = json.loads(head)
    if header.get("form") != FORM or header.get("record") != digest:
        raise Unusable
    if check:
        found, at = hashlib.sha256(), 48 + size
        while at < file.size():
            block = file.read(at, min(1 << 22, file.size() - at))
            found.update(block)
            at += len(block)
        if found.hexdigest() != header["content"]:
            raise Unusable
    return header, _Tables(file, 48 + size, header["tables"])


class Input:
    """One input record, as far as a comparison needs it."""

    def __init__(self, header, tables, record):
        self.__dict__.update({name: header.get(name) for name in (
            "twins", "measured", "start", "explicit", "labels", "good", "region", "baseline", "normal_names",
            "settings", "parent", "upright", "evidence", "signature", "ordered")})
        self.names = [tuple(name) for name in header["names"]]
        # A record in another form than ``encoded`` gives has its rows in the file beside it.
        self.tables, self._text = tables, None if header["inline"] else record

    def __len__(self):
        return len(self.tables["pids"])

    @cached_property
    def _order(self):
        """The photos stand in the order of their numbers, but for a record in another form."""
        return None if self.ordered else _order(self.tables["pids"])

    def find(self, pids, table="pids"):
        """The place of each photo in the record, -1 for one that it does not have."""
        order = self._order if table == "pids" else self._before
        return _find(self.tables[table], order, pids)

    @cached_property
    def _before(self):
        return _order(self.tables["before"])

    def pid(self, at):
        return self.tables["pids"][at].decode()

    def photo(self, at):
        begin, size = map(int, self.tables["places"][at])
        return json.loads(self.tables["text"][begin:begin + size].tobytes() if self._text is None else
                          self._text.read(begin, size))

    def flag(self, at):
        return int(self.tables["flags"][at])

    def row(self, at):
        """``(file digest, marks, carried)``: how the comparison sees the photo of the record."""
        from . import missed_evidence
        photo = self.photo(at)
        old = missed_evidence.present(photo)
        marks = model_manifests._marks(old) if old is not None else None
        if marks and old.get("label"):
            marks["originalLabel"] = old["label"]
        return photo.get("sha256"), marks, bool(self.flag(at) & CARRIED)

    def compared(self):
        return np.flatnonzero(self.tables["flags"] & COMPARED).tolist()

    @property
    def tested(self):
        """{photo: its place among the tested ones}. Not kept: a record that knows itself would stay in the memory."""
        return _Tested(self)

    def places(self, pids):
        """``tested`` for a few photos, asked for at once."""
        pids, tested = list(pids), self.tables["tested"]
        if not pids or not len(tested):
            return {}
        at = np.array(self.find(pids), np.int64)
        rows = np.minimum(np.searchsorted(tested, at), len(tested) - 1)
        return {pids[n]: int(rows[n]) for n in np.flatnonzero((at >= 0) & (tested[rows] == at)).tolist()}

    @cached_property
    def test(self):
        """{tested photo: (its ties, whether it is a defect by the record)}, as ``evidence_units.Trained`` has it."""
        return {pid: self.evidence_of(row) for pid, row in self.tested.items()}

    @property
    def learned(self):
        return self.tables["learned"]

    @property
    def earlier(self):
        return self.tables["earlier"]

    def evidence_of(self, row):
        return (tuple(number for number in self.tables["ties"][row].tolist() if number),
                bool(self.flag(self.tables["tested"][row]) & DEFECT))

    def ties_of(self, row, known):
        """The names behind the ties of a tested photo. They are read from the record where the photo of today (``known``)
        does not have them all."""
        numbers = {evidence_units.token(*tie): tie for tie in known}
        own = self.evidence_of(row)[0]
        if all(number in numbers for number in own):
            return [numbers[number] for number in own]
        photo = self.photo(self.tables["tested"][row])
        sha = photo.get("sha256")
        return evidence_units._names(sha, self.upright.get(sha) or photo.get("pixelSha256"), photo.get("groupKey"))

    def identity(self, at):
        from . import missed_evidence
        photo = self.photo(at)
        return {key: photo.get(key) for key, _ in missed_evidence.PICTURE_KEYS}

    @cached_property
    def _by_tie(self):
        order = self.tables["tied"]
        return self.tables["ties"].ravel()[order], order // 3

    def tied(self, numbers):
        """The places among the tested photos that carry one of these ties."""
        ties, rows = self._by_tie
        numbers = np.asarray(numbers, np.int64)
        left, right = np.searchsorted(ties, numbers, "left"), np.searchsorted(ties, numbers, "right")
        return sorted({int(row) for a, b in zip(left, right) if b > a for row in rows[a:b]})


class _Tested(Mapping):
    """``{photo: its place among the tested ones}`` without a list of all of them: a save asks for a few."""

    def __init__(self, record):
        self._record, self._at = record, record.tables["tested"]

    def __len__(self):
        return len(self._at)

    def __iter__(self):
        return (pid.decode() for pid in self._record.tables["pids"][self._at].tolist())

    def __getitem__(self, pid):
        return self._record.places([pid])[pid]

    def items(self):
        return zip(self, range(len(self)))


def _order(names):
    return None if len(names) < 2 or bool((names[:-1] <= names[1:]).all()) else np.argsort(names, kind="stable")


def _find(names, order, pids):
    if not len(names) or not len(pids):
        return [-1] * len(pids)
    width = names.dtype.itemsize
    asked = [pid.encode() for pid in pids]
    wanted = np.array([pid if len(pid) <= width else b"" for pid in asked], names.dtype)
    at = np.minimum(np.searchsorted(names, wanted, sorter=order), len(names) - 1)
    at = at if order is None else order[at]
    return [int(place) if names[place] == pid else -1 for place, pid in zip(at, asked)]


def _checked_record(project, digest):
    """The stamp of the record after its digest was checked under it, or None where there is no file."""
    path = model_manifests.directory(project, digest) / "manifest.json"
    key, stamp = str(path), model_manifests._stamp(path)
    if stamp is None:
        return key, None
    with _lock:
        if _checked.get(key, (None,))[0] == stamp:
            _checked.move_to_end(key)
            return key, stamp
    found = hashlib.sha256()
    with path.open("rb") as stream:
        while block := stream.read(1 << 22):
            found.update(block)
    if found.hexdigest() != digest:
        raise ApiV2Error(409, "manifest_integrity", "학습 입력 기록이 손상되었습니다.")
    if model_manifests._stamp(path) != stamp:
        return key, None   # it changes right now: read as a whole
    _note(key, stamp, None)
    return key, stamp


def _note(key, record, beside):
    with _lock:
        _checked[key] = record, beside
        _checked.move_to_end(key)
        while len(_checked) > _CHECKED:
            _checked.popitem(last=False)


def load(project, digest):
    """The record of this digest, or the error of ``model_manifests.read``."""
    key, stamp = _checked_record(project, digest)
    folder = model_manifests.directory(project, digest)
    if stamp is not None:
        if (found := _beside(folder, digest, key, stamp)) is not None:
            return found
        with _lock:
            making = _making.setdefault(key, threading.Lock())
        with making:   # one reading of the record for whoever asks at the same time
            try:
                return _beside(folder, digest, key, stamp) or _make(project, digest, folder, key, stamp)
            finally:
                with _lock:
                    _making.pop(key, None)
    return _make(project, digest, folder, key, stamp)


def _beside(folder, digest, key, stamp):
    path = folder / NAME
    beside = model_manifests._stamp(path)
    if beside is None:
        return None
    try:
        known = _checked.get(key) == (stamp, beside)
        header, tables = _opened(path, digest, check=not known)
        if not known:
            _note(key, stamp, beside)
        return Input(header, tables, None if header["inline"] else _File(folder / "manifest.json"))
    except (OSError, ValueError, KeyError, TypeError, struct.error):
        return None   # damaged, of another form or of another record: made again


def _make(project, digest, folder, key, stamp):
    manifest = model_manifests.read(project, digest)
    data = (folder / "manifest.json").read_bytes() if stamp is not None else None
    if data is not None and model_manifests.digest_bytes(data) != digest:
        data = None
    header, tables = _made(manifest, data, digest)
    del manifest
    if stamp is not None and not read_form.active():
        try:
            _store(folder / NAME, _written(header, tables))
        except OSError:
            pass   # A full disk keeps no save back. The next one reads the record again.
        else:
            if (found := _beside(folder, digest, key, stamp)) is not None:
                return found
    return Input(header, tables, None if header["inline"] else _Text(data))


def _store(path, content):
    file, name = tempfile.mkstemp(prefix=".comparison-", dir=path.parent)
    try:
        with os.fdopen(file, "wb") as stream:
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(name, path)
    except BaseException:
        Path(name).unlink(missing_ok=True)
        raise


class Recorded(Mapping):
    """The photos of a record for somebody who asks for their labels. Whoever asks for a photo has the record read as a whole."""

    def __init__(self, project, digest, record):
        self._asked, self._size, self._labels, self._photos = (project, digest), len(record), record.tables["used"].tobytes(), None

    def labels(self):
        return set(json.loads(self._labels))

    def _read(self):
        if self._photos is None:
            self._photos = model_manifests.read(*self._asked)["state"]["photos"]
        return self._photos

    def __len__(self):
        return self._size

    def __iter__(self):
        return iter(self._read())

    def __getitem__(self, pid):
        return self._read()[pid]


def recorded_state(project, digest):
    """``model_manifests.read(project, digest)["state"]`` for the roles and names of the training."""
    try:
        record = load(project, digest)
        return dict(json.loads(record.tables["state"].tobytes()), photos=Recorded(project, digest, record))
    except (KeyError, TypeError, AttributeError):   # a record that no comparison can use may still say its roles
        return model_manifests.read(project, digest)["state"]


def has_test(project, digest):
    try:
        return bool((load(project, digest).tables["flags"] & TEST).any())
    except (KeyError, TypeError, AttributeError):
        return any(photo.get("split") == "test" for photo in model_manifests.read(project, digest)["state"]["photos"].values())


def prepare(project, digest):
    """Behind a start: check the record and make what is missing beside it. What cannot be read is told by the next save."""
    try:
        load(project, digest)
    except (ApiV2Error, OSError, ValueError, KeyError, TypeError, AttributeError):
        return False
    return True
