"""The one reader of kept line photos. Everything that needs the photo of a line record asks here.

A photo can be in three places, and a caller does not have to know which: a file beside the decision ledger
(``backend/api/v2/line_originals.py`` writes and removes those), the memory of this process while it is on its way to
the disk, and the ledger itself (photos of earlier versions, and of a pass that repeats a person's decision). Code that
reads only one of them takes a photo that is kept for one that is not: ``test_kept_line_photos.py`` refuses it.

* ``which_kept``: whether photos are kept, for the digests a caller has. ``all_kept``: every photo that is kept.
  ``is_kept_soon``: the same for one photo, for code that must not wait for the disk.
* ``kept_photo``: the bytes, only when they are still the photo with that digest. ``unverified_photo``: the bytes as
  they are stored now, for a caller that tells a changed photo from one that is not there.
* ``kept_picture``: what the photo shows. The same picture saved again is another file with another digest: whoever asks
  whether two photos show the same compares pictures.
* ``photo_states``: where a photo is, or what became of it.
* ``mark_image_writes``: a number for each write of a photo that lies in the ledger itself.

``db`` is any open connection to a project's ``line-decisions.sqlite``: attached as ``mes``, or opened by itself, also
read-only. Nothing is written except by ``mark_image_writes``, and every statement is read to its end, so the ledger can
be detached afterwards.

Whether a person may decide a record on its photo is another question. ``fieldImageAvailable`` answers it
(``line_inference.confirmation_basis``) and is written with the decision, before the photo reaches the disk: it does not
say that the photo can be opened now, and photos of automatic passes and rejects are kept without it.

Only the standard library is used, and nothing of the product except in ``kept_picture``: deploy/upgrade runs tools of
the new release, copied out of it, on an installation whose own code may not have this file yet.
"""
from collections import Counter
from concurrent.futures import Future
from contextlib import closing
import hashlib
import os
from pathlib import Path
import re
import sqlite3
import stat
import threading
from typing import NamedTuple

FOLDER = "line-originals"
INDEX = "index.sqlite"            # in FOLDER: what happened to each photo (line_originals)
PASS_FOLDER = "line-passes"       # beside FOLDER; a backup takes only what people decided from it (team_restore)
REVIEW, PASSES = "review", "passes"
FOLDERS = {REVIEW: FOLDER, PASSES: PASS_FOLDER}
DIGEST = re.compile(r"[0-9a-f]{64}")
REMOVED = ("expired", "space")    # why line_originals deleted a photo, as its index has it

# The answers of ``photo_states``. The photo is there in the first three.
KEPT = "kept"                     # a file beside the ledger
BEING_WRITTEN = "being_written"   # still in the memory of this process: gone if the server stops now
IN_LEDGER = "in_ledger"           # in the ledger itself, without a period or a limit
DELETED = "deleted"               # its period was over, or space was needed
MISSING = "missing"               # it was kept, nobody deleted it, and it is not there
NOT_KEPT = "not_kept"             # no trace of it: never kept, or a pass whose period is over (its row goes with it)
UNKNOWN = "unknown"               # not there, and what happened to it cannot be read

# Set by line_originals in the process that keeps the photos. No other process has photos on their way.
arriving = lambda directory, digest: None  # noqa: E731
all_arriving = lambda directory: ()  # noqa: E731
going = set()   # (project store, digest): set aside to be deleted, and gone for whoever asks from that moment
reading = Counter()   # (project store, digest): how many readers of this process are reading the file. None goes then.
readers = threading.Lock()   # of the two above. No file is touched while it is held.


class Kept(NamedTuple):
    size: int
    # Another one after the file was written again: what was read under this mark still holds. For a photo in the
    # ledger only its size, which says too little: whoever remembers one of those asks ``mark_image_writes``.
    mark: tuple


def kept_photo(db, digest, *, bounded=False):
    """The photo with this SHA-256, or None: it is not kept, or what is stored is not that photo any more."""
    data = unverified_photo(db, digest, bounded=bounded)
    return data if isinstance(data, bytes) and hashlib.sha256(data).hexdigest() == digest else None


def unverified_photo(db, digest, *, bounded=False):
    """What is stored for this digest now, whether or not it is still that photo, or None when nothing is."""
    home, ledger = _home(db)
    read = _read_soon if bounded else _read
    data = read(home, digest) if home else None
    if data is None and digest and _has_table(db, ledger):
        rows = db.execute(f"select data from {ledger}.field_images where digest=?", (digest,)).fetchall()
        data = rows[0][0] if rows else None
    return data


def which_kept(db, digests):
    """``{digest: Kept}`` of those of ``digests`` whose photo is kept, without reading a photo. One call for many; for
    one, ``digest in which_kept(db, [digest])``."""
    if isinstance(digests, (str, bytes)):
        raise TypeError("which_kept takes several digests")  # its letters would be answered with "not kept"
    home, _ = _home(db)
    found, rest = {}, []
    for digest in dict.fromkeys(digests):
        if not digest:
            continue
        data = arriving(str(home), digest) if home else None
        if data is not None:
            found[digest] = Kept(len(data), ("arriving",))
        elif home and (file := file_of(home, digest)):
            info = file[1]
            found[digest] = Kept(info.st_size, (info.st_ino, info.st_mtime_ns, info.st_ctime_ns, info.st_size))
        else:
            rest.append(digest)
    found.update({digest: Kept(size, ("ledger", size)) for digest, size in in_ledger(db, rest).items()})
    return found


def is_kept_soon(db, digest, seconds=1):
    """``which_kept`` for one photo, for code that holds the project's lock: the line must not wait there for a folder
    that does not answer. False also when the answer did not come in time."""
    if not digest:
        return False
    home, _ = _home(db)
    if home:
        if arriving(str(home), digest) is not None:
            return True
        found = []
        look = threading.Thread(target=lambda: found.append(file_of(home, digest)), name="KeptLinePhoto", daemon=True)
        look.start()
        look.join(seconds)
        if found and found[0]:
            return True
    return bool(in_ledger(db, [digest]))


def all_kept(db):
    """The digests of every photo that is kept, also of those that no record is asked about."""
    home, ledger = _home(db)
    found = set()
    if home:
        found.update(all_arriving(str(home)))
        for group in FOLDERS:
            found.update(digest for digest in names(home, group) if file_of(home, digest))
    if _has_table(db, ledger):
        found.update(digest for digest, in db.execute(f"select digest from {ledger}.field_images").fetchall())
    return found


_picture_readers = threading.BoundedSemaphore(4)


def _read_soon(home, digest):
    """Bound the disk wait under a project lock. Only the caller touches SQLite. A timeout is not
    proof of a missing picture: let the transaction fail instead of forgetting a possible reject."""
    if not digest:
        return None
    if not _picture_readers.acquire(blocking=False):
        raise TimeoutError("Line picture readers busy")
    result = Future()

    def read():
        try:
            result.set_result(_read(home, digest))
        except Exception as exc:
            result.set_exception(exc)
        finally:
            _picture_readers.release()

    try:
        threading.Thread(target=read, name="KeptPicture", daemon=True).start()
    except Exception:
        _picture_readers.release()
        raise
    return result.result(timeout=1)


def kept_picture(db, digest):
    """``inspection_evidence.pixel_identity`` of a kept photo. None: there is nothing to compare with (not kept,
    changed or not a picture), which does not say that it shows something else. Decodes the photo each time."""
    from PIL import Image
    from backend.api.v2.inspection_evidence import pixel_identity
    data = kept_photo(db, digest, bounded=True)
    if data is None:
        return None
    try:
        return pixel_identity(data)
    except (OSError, SyntaxError, ValueError, Image.DecompressionBombError):
        return None


def mark_image_writes(db):
    """Let the ledger give a kept photo a new mark in every transaction that writes it or gives its name to other
    bytes, whoever writes. Photos kept before get their first mark here, so none stays without one."""
    if db.execute("select 1 from mes.sqlite_master where name='field_image_rewritten'").fetchall():
        return
    own = not db.in_transaction
    db.execute("create table if not exists mes.field_image_writes(digest text primary key, n integer not null)")
    db.execute("drop trigger if exists mes.field_image_updated")  # it did not see a change of the name alone
    db.execute("""insert or ignore into mes.field_image_writes(digest,n) select digest,random() from mes.field_images
                  where digest is not null""")
    for event, name in (("insert", "field_image_added"), ("update of digest,data", "field_image_rewritten")):
        db.execute(f"""create trigger if not exists mes.{name} after {event} on field_images begin
            insert into field_image_writes values(new.digest,random())
            on conflict(digest) do update set n=excluded.n; end""")
    if own:
        db.commit()


def photo_states(db, digests):
    """``{digest: state}`` for every one of ``digests``, with the constants above. It does not say that the bytes are
    still the photo: ``kept_photo`` does. Why one record has no photo is told by ``line_originals.state_of``."""
    digests = list(dict.fromkeys(digests))
    home, _ = _home(db)
    kept = which_kept(db, digests)
    found = {digest: {"arriving": BEING_WRITTEN, "ledger": IN_LEDGER}.get(photo.mark[0], KEPT)
             for digest, photo in kept.items()}
    rest = [digest for digest in digests if digest not in kept]
    if not rest:
        return found
    try:
        rows = _index_states(home, rest) if home else {}
    except (OSError, sqlite3.Error):
        return found | dict.fromkeys(rest, UNKNOWN)
    for digest in rest:
        if (str(home), digest) in going or rows.get(digest) in REMOVED:
            found[digest] = DELETED
        else:
            found[digest] = MISSING if digest in rows else NOT_KEPT
    return found


# ------------------------------------------------------------------ for line_originals

def names(directory, group):
    """The digests of a folder's files. Raises when the folder is there and cannot be read."""
    try:
        with os.scandir(folder(directory, group)) as entries:
            return {entry.name for entry in entries if DIGEST.fullmatch(entry.name)}
    except FileNotFoundError:
        return set()


def folder(directory, group=REVIEW):
    return Path(directory) / FOLDERS[group]


def file_of(directory, digest):
    """The stored file and its ``lstat``, in whichever class it is, or None."""
    if not isinstance(digest, str) or not DIGEST.fullmatch(digest) or (str(directory), digest) in going:
        return None
    for group in FOLDERS:
        path = folder(directory, group) / digest
        try:
            info = path.lstat()
        except OSError:
            continue
        if stat.S_ISREG(info.st_mode) and not path.parent.is_symlink():
            return path, info
    return None


def file_bytes(directory, digest):
    key = str(directory), digest
    with readers:
        reading[key] += 1  # from before the first look: a file that a reader found is not deleted under that reader
    try:
        for _ in range(2):  # once more: it may just have moved from one class to the other
            found = file_of(directory, digest)
            if found is None:
                return None
            try:
                return found[0].read_bytes()
            except OSError:
                continue
        return None
    finally:
        with readers:
            reading[key] -= 1
            if not reading[key]:
                del reading[key]


def in_ledger(db, digests):
    """``{digest: size}`` of the photos that lie in the ledger itself."""
    _, ledger = _home(db)
    digests = list(digests)
    found = {}
    if digests and _has_table(db, ledger):
        for start in range(0, len(digests), 400):
            part = digests[start:start + 400]
            found.update(db.execute(f"""select digest,length(data) from {ledger}.field_images
                                        where digest in ({",".join("?" * len(part))})""", part).fetchall())
    return found


def home_of(db):
    """The folder of the ledger this connection has open, or None in memory."""
    return _home(db)[0]


def _index_states(home, digests):
    path = folder(home) / INDEX
    if not path.is_file():
        return {}
    found = {}
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=15)) as index:
        for start in range(0, len(digests), 400):
            part = digests[start:start + 400]
            found.update(index.execute(f"""select digest,state from photos
                                           where digest in ({",".join("?" * len(part))})""", part).fetchall())
    return found


def _read(home, digest):
    data = arriving(str(home), digest)
    return data if data is not None else file_bytes(home, digest)


def _home(db):
    """The folder of the ledger this connection has open (None in memory), and the ledger's name in it."""
    files = {name: path for _, name, path in db.execute("pragma database_list").fetchall()}
    ledger = "mes" if "mes" in files else "main"
    return Path(files[ledger]).parent if files.get(ledger) else None, ledger


def _has_table(db, ledger):
    return bool(db.execute(f"select 1 from {ledger}.sqlite_master where name='field_images'").fetchall())
