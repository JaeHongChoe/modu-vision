"""Persistent directory scanner for live inspections on local disks and NAS mounts."""
from fnmatch import fnmatchcase
import json
import os
from pathlib import Path
import stat
import time
from typing import Literal

from PIL import Image
from pydantic import BaseModel, Field

from .errors import ApiV2Error
from .watch_intake import FileChanged, UndecodablePhoto, signature, snapshot


class Watch(BaseModel):
    folder: str
    publication: Literal["settled", "rename", "marker"] = "settled"
    quietSeconds: float = Field(default=5, ge=0.1, le=3600)
    maxAttempts: int = Field(default=3, ge=1, le=100)
    temporaryPattern: str = "*.tmp*"
    copyTo: str | None = None


def initialize(db):
    db.executescript("""
        CREATE TABLE watch_state(paused integer not null);
        INSERT INTO watch_state VALUES(0);
        CREATE TABLE arrivals(name text primary key, signature text, due real, attempts integer, done integer, previous_digest text);
        CREATE TABLE snapshots(pid integer primary key, digest text, copied integer default 0);
        CREATE INDEX by_digest ON snapshots(digest);
    """)


def marked(fd, name, info):
    for marker in (name + ".ready", ".batch.ready"):
        try:
            mark = os.stat(marker, dir_fd=fd, follow_symlinks=False)
        except FileNotFoundError:
            continue
        if stat.S_ISREG(mark.st_mode) and mark.st_mtime_ns >= info.st_mtime_ns:
            return True
    return False


def scan(root, db, folder, options, suffixes, byte_limit, *, dir_fd=None):
    now = time.time()
    missing = {r["name"] for r in db.execute("select name from arrivals where done=0")}
    incomplete = False

    def scan_error(_):
        nonlocal incomplete
        incomplete = True

    for directory, _, names, fd in os.fwalk(folder, follow_symlinks=False, onerror=scan_error, dir_fd=dir_fd):
        for name in sorted(names):
            if Path(name).suffix.lower() not in suffixes or fnmatchcase(name, options["temporaryPattern"]):
                continue
            try:
                info = os.stat(name, dir_fd=fd, follow_symlinks=False)
            except FileNotFoundError:
                continue
            if not stat.S_ISREG(info.st_mode):
                continue
            if options["publication"] == "marker" and not marked(fd, name, info):
                continue
            relative = str((Path(directory) / name).relative_to(folder))
            missing.discard(relative)
            sig = signature(info)
            encoded = json.dumps(sig)
            row = db.execute("select * from arrivals where name=?", (relative,)).fetchone()
            if not row or row["signature"] != encoded:
                db.execute("insert or replace into arrivals values(?,?,?,0,0,?)",
                           (relative, encoded, now + options["quietSeconds"], row["previous_digest"] if row else None))
                db.commit()
                continue
            if row["done"] or now < row["due"]:
                continue
            failure = None
            data = None
            digest = None
            try:
                arrived = snapshot(fd, name, sig, byte_limit)
                data, digest = arrived.data, arrived.digest
            except ApiV2Error:
                # A derived file stays in the source folder and never becomes an inspection snapshot.
                db.execute("update arrivals set done=1 where name=?", (relative,))
                db.commit()
                continue
            except (FileNotFoundError, FileChanged):
                continue
            except (OSError, ValueError, SyntaxError, Image.DecompressionBombError) as exc:
                if row["attempts"] + 1 < options["maxAttempts"]:
                    db.execute("update arrivals set attempts=attempts+1,due=? where name=?",
                               (now + options["quietSeconds"], relative))
                    db.commit()
                    continue
                if isinstance(exc, UndecodablePhoto):
                    data, digest = exc.photo.data, exc.photo.digest
                reason = "too_large" if str(exc) == "too_large" else "unreadable"
                failure = json.dumps(dict(verdict="REVIEW", processingError=reason, reason=reason))
            duplicate = digest and db.execute(
                "select 1 from snapshots where digest=?", (digest,)).fetchone()
            if not duplicate or (row["previous_digest"] and row["previous_digest"] != digest):
                pid = db.execute("insert into photos(name,result) values(?,?)",
                                 (relative, failure)).lastrowid
                if data is not None:
                    (root / str(pid)).write_bytes(data)
                db.execute("insert into snapshots(pid,digest) values(?,?)", (pid, digest))
            db.execute("update arrivals set done=1,previous_digest=? where name=?", (digest,relative))
            db.commit()
    if not incomplete and missing:
        db.executemany("update arrivals set done=1,signature='' where name=? and done=0",
                       ((name,) for name in missing))
        db.commit()
