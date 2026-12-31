"""Private, disposable working space for a ledger larger than a sheet.

No project table, transaction or file. SQLite's empty filename is a temporary database
removed on close. Only this connection can write the values we marshal and read back.
Rows are replayable in insertion order. Maps are used for whole-ledger membership and
links, never as an ordering of the evidence.
"""
from contextlib import closing, contextmanager
from datetime import datetime
from itertools import batched, count
import json
import marshal
import sqlite3

from backend.engine.sqlite_wal import use_no_journal


@contextmanager
def workspace():
    with closing(sqlite3.connect("")) as db:
        use_no_journal(db)
        db.execute("pragma temp_store=file")
        db.execute("pragma cache_size=-16384")
        yield Working(db)


class Working:
    def __init__(self, db):
        self.db, self.names = db, count()

    def mapping(self):
        return Mapping(self.db, f"m{next(self.names)}")

    def rows(self):
        return Rows(self.db, f"r{next(self.names)}")

    def ordered(self, rows):
        self.db.execute("create table appendix(kind, at, id, body)")
        self.db.executemany("insert into appendix values(?,?,?,?)", (
            (r["kind"], r["time"] or "", r["decisionId"], json.dumps(r, ensure_ascii=False, allow_nan=False))
            for r in rows))
        return (body for body, in self.db.execute("select body from appendix order by kind,at,id,rowid"))


class Mapping:
    def __init__(self, db, name):
        self.db = db
        db.execute(f"create table {name}(key primary key, value) without rowid")
        self.read = f"select value from {name} where key=?"
        self.put = f"insert or replace into {name} values(?,?)"
        self.scan = f"select value from {name}"

    def get(self, key, default=None):
        row = self.db.execute(self.read, (marshal.dumps(key, 2),)).fetchone()
        return marshal.loads(row[0]) if row else default

    def __contains__(self, key):
        return self.db.execute(self.read, (marshal.dumps(key, 2),)).fetchone() is not None

    def __setitem__(self, key, value):
        self.db.execute(self.put, (marshal.dumps(key, 2), marshal.dumps(value)))

    def values(self):
        return (marshal.loads(row[0]) for row in self.db.execute(self.scan))


class Rows:
    def __init__(self, db, name):
        self.db, self.size = db, 0
        db.execute(f"create table {name}(body)")
        self.put = f"insert into {name} values(?)"
        self.scan = f"select body from {name} order by rowid"

    def append(self, item):
        self.db.execute(self.put, (marshal.dumps(item),))
        self.size += 1

    def __len__(self):
        return self.size

    def __iter__(self):
        return (marshal.loads(row[0]) for row in self.db.execute(self.scan))


def packed(item):
    return dict(item, arrived=item["arrived"].isoformat(), moment=item["moment"].isoformat())


def unpack(item):
    for key in ("arrived", "moment"):
        item[key] = datetime.fromisoformat(item[key])
    return item


class Together:
    def __init__(self, *groups):
        self.groups = groups

    def __iter__(self):
        for group in self.groups:
            yield from group


def pixels_for_sheet(work, project, state, model, hashes, seen, first, rest, note_pixels):
    """Same priority as evaluation_newness.compare. Read just one batch of pixel rows at a time."""
    from . import evaluation_newness as photos
    def read(batch, note=None):
        return photos.sheet_pixels(project, batch, note)

    held = state.get("fieldHoldout") or {}
    reserved = photos._reserved(project, state, read(held)[0])
    asked = work.mapping()
    for batch in batched(Together(first, seen, rest), 4096):
        wanted = {}
        for item in batch:
            digest = item.get("photoHash")
            if digest and digest not in asked:
                wanted[digest] = item
                asked[digest] = True
        found, _ = read(wanted)
        missing = [item for key, item in wanted.items() if key not in found]
        if missing or reserved:
            photos.catch_up(project, missing, reserved)
            reserved = {}
    if reserved:
        photos.catch_up(project, [], reserved)

    # The identity of a picture belongs to the first record of it, with earlier
    # pictures taking precedence over the selected defects.
    held_pixels, _ = read(held, note_pixels)
    trained, with_pixels = photos.known_pixels(project, state, model, hashes, held_pixels)
    unread = len(photos._reserved(project, state, held_pixels))
    earlier = earlier_with = 0
    owner, same, copies, compared = (work.mapping() for _ in range(4))
    gaps = work.rows()
    for group in (seen, first, rest):
        for batch in batched(group, 4096):
            found, shut = read(i.get("photoHash") for i in batch)
            for item in batch:
                digest = item.get("photoHash")
                if not digest or digest in same:
                    continue
                file, shown = found.get(digest, (None, None))
                if group is seen:
                    earlier += 1
                    earlier_with += bool(shown)
                    if digest in shut:
                        gaps.append(item)
                unread += digest not in found and digest not in shut
                previous = owner.get(shown) if shown else None
                if shown and not previous:
                    owner[shown] = digest, group is seen
                same[digest] = previous[0] if previous else digest
                if file in trained and digest not in hashes:
                    copies[digest] = "training"
                elif group is not seen and previous and previous[1]:
                    copies[digest] = "before_fixed"
                if file is not None and shown is not None:
                    compared[digest] = True
    return copies, same, {} if gaps else compared, dict(
        knownPhotos=len(hashes), knownWithPixels=with_pixels, unread=unread, gaps=gaps,
        earlierPhotos=earlier, earlierWithPixels=earlier_with)


def prepare(item, task, criterion, regions):
    from . import evaluation_records as records, release_answers
    item["pass"] = (records.passes_now(task, item, criterion, regions)
                    if item["found"] or item["fell"] else records.recorded_pass(item))
    if item["pass"] is None:
        item["wasCandidate"] = records.recorded_pass(item) is True
    if assignment := item.get("fieldAssignment"):
        item["fieldAssignment"] = release_answers.public(
            {k: v for k, v in assignment.items() if k not in ("config", "key")})


def project_records(work, db, project, state, model, criterion, first, last, now, hashes, groups, progress,
                    note_pixels, projection=None, snapshot=None):
    """Spool once, then replay without keeping a project connection busy."""
    from . import evaluation_records as records, evaluation_sheets as sheets, field_links
    if projection is None:
        raw, links, unread = work.rows(), work.rows(), work.rows()

        def keep(item, regions):
            prepare(item, project["task"], criterion, regions)
            raw.append(packed(item))

        records.read_records(db, project, state, model, links, unread, criterion, keep, progress)
    else:
        raw, links, unread = projection
    fixed, why, designated = sheets.fixed_at(state, model, criterion, (unpack(i) for i in raw), now)
    start, end, zone = sheets._bounds(first, last, fixed, now)
    seen, priority, rest = work.rows(), [], work.rows()
    chosen, skipped, outside, waiting = [], 0, 0, 0

    def selected(item):
        return item["arrived"] > fixed and not item.get("trial") and start <= item["arrived"] and (
            last is None or item["arrived"] < end)

    for row in raw:
        item = unpack(row)
        reference = {key: item.get(key) for key in (
            "decisionId", "photoHash", "name", "runId", "rowId", "partId", "fieldAssignment")}
        reference["arrived"] = item["arrived"].isoformat()
        if item["arrived"] <= fixed or item.get("trial"):
            seen.append(reference)
        elif selected(item):
            if item["verdict"] == "건너뜀":
                skipped += 1
            else:
                chosen.append(item)
                if len(chosen) > sheets.MAX_RECORDS:
                    sheets._refuse_size(len(chosen))
                if item["person"] == "NG":
                    priority.append(item)
            if item["person"] != "NG":
                rest.append(reference)
        else:
            rest.append(reference)
            if item["verdict"] != "건너뜀":
                outside += 1
                waiting += item["state"] in records.OPEN

    copies, same, compared, newness = pixels_for_sheet(work, project, state, model, hashes, seen, priority, rest, note_pixels)

    def picture(item):
        return same.get(item.get("photoHash"), item.get("photoHash")) or item["decisionId"]

    caught = work.mapping()
    for item in raw:
        if item["photoHash"] and item["criterion"] == criterion and item["pass"] is False and records.judged(item):
            caught[picture(item)] = True
    for item in chosen:
        records.mark_one(item, picture, caught)
    known, risks = work.rows(), work.rows()
    missed_records = 0
    for item in raw:
        records.mark_one(item, picture, caught)
        if (snapshot and item["pass"] is None and (item["found"] or item["fell"])
                and picture(item) in caught):
            snapshot.suppressed(item["decisionId"])
        missed_records += item["miss"]
        if item["miss"] or item["risk"] or item["unanswered"]:
            risks.append(item)
        known.append({key: item[key] for key in ("photoHash", "decisionId", "partId", "fieldAssignment", "miss")})
    rows, tally = sheets.classify(chosen, seen, hashes, groups, copies, same, Together(known, links),
                                  mapping=work.mapping, snapshot=snapshot, joined=field_links.pairs(db))
    return (fixed, why, designated, start, end, zone, chosen, skipped, outside, waiting,
            copies, compared, newness, picture, rows, tally, risks, missed_records, unread)
