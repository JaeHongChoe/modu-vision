"""The photos of a project for a save that changes a few of them.

``Photos`` answers like the dictionary that ``photo_pages.records`` gives, and reads a row when somebody asks for it. Whoever
walks over all of them gets all of them, only as slowly as before. What a save needs to know about the others (labels,
counts, splits, equal pictures) is asked of the catalogue in one query, together with the rows that this save has changed.

A row that was never handed out is unchanged: the save writes the others (``changed``). It holds for one state of the
catalogue. When another one was committed in between, the reading is refused as the save would be.
"""
import json
import sqlite3
from collections import Counter
from collections.abc import MutableMapping
from contextlib import closing, contextmanager

from . import store

AT_ONCE = 30_000


class Photos(MutableMapping):
    def __init__(self, project, db, revision):
        self.project, self.revision, self._db = project, revision, None
        self._mark = self._counted = None
        self._was, self._now, self._gone, self._new = {}, {}, set(), {}
        self._draw = None   # the last answer of ``drawn``, and what it was given for
        self._whole, self._size = False, db.execute("SELECT count(*) FROM photos").fetchone()[0]

    # ------------------------------------------------------------ the catalogue

    @contextmanager
    def within(self, db):
        """During the commit the rows are read through its own connection."""
        before, self._db = self._db, db
        try:
            yield
        finally:
            self._db = before

    @contextmanager
    def reading(self):
        from . import photo_pages
        if self._db is not None:
            yield self._db
            return
        with closing(sqlite3.connect(f"{(store.v2_dir(self.project) / 'catalog.sqlite').as_uri()}?mode=ro", uri=True,
                                     timeout=photo_pages.WAIT_SECONDS)) as db:
            mark = store.catalogue_mark(self.project)
            if mark is None or mark != self._mark:
                now, = db.execute(f"SELECT coalesce(json_extract(body,'$.{photo_pages.REVISION}'),0) FROM meta").fetchone()
                if now != self.revision:
                    raise photo_pages.stale()
                self._mark = mark
            yield db

    def note(self, name, body):
        """Keep an answer about the stored photos, while they are the ones it was given for."""
        from . import input_answers, photo_pages, read_form
        if read_form.active():
            return
        if self._db is not None:
            input_answers._store(self._db, name, body)
            return
        with photo_pages.connection(self.project) as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(f"SELECT coalesce(json_extract(body,'$.{photo_pages.REVISION}'),0) FROM meta").fetchone()
            if row[0] == self.revision and input_answers._load(db, input_answers.BASE) and not input_answers._changes(db):
                input_answers._store(db, name, body)

    # ------------------------------------------------------------ single photos

    def _take(self, rows):
        for pid, split, body in rows:
            if pid not in self._was:
                photo = dict(json.loads(body), split=split)
                self._was[pid] = split, body, json.dumps(photo), photo.get("label")
                if pid not in self._gone and pid not in self._new:
                    self._now[pid] = photo

    def load(self, ids):
        new = [pid for pid in ids if isinstance(pid, str) and pid not in self._was]
        if self._whole or not new:
            return
        with self.reading() as db:
            for start in range(0, len(new), AT_ONCE):
                self._take(db.execute("SELECT id,split,body FROM photos WHERE id IN (SELECT value FROM json_each(?))",
                                      (json.dumps(new[start:start + AT_ONCE]),)).fetchall())
        for pid in new:
            self._was.setdefault(pid, None)

    def stored(self, ids):
        """These photos as the catalogue has them now, None for one it does not have."""
        self.load(ids)
        return {pid: dict(json.loads(row[1]), split=row[0]) if (row := self._was.get(pid)) else None for pid in ids}

    def __getitem__(self, pid):
        if pid in self._new:
            return self._new[pid]
        if pid not in self._now and pid not in self._gone:
            self.load([pid])
        return self._now[pid]

    def __contains__(self, pid):
        try:
            self[pid]
        except KeyError:
            return False
        return True

    def __setitem__(self, pid, photo):
        if pid in self._new or pid not in self:
            self._new[pid] = photo   # at the end, as a dictionary has it
        else:
            self._now[pid] = photo

    def __delitem__(self, pid):
        self[pid]
        if pid in self._new:
            del self._new[pid]
        else:
            del self._now[pid]
            self._gone.add(pid)

    def __len__(self):
        return self._size - len(self._gone) + len(self._new)

    # ------------------------------------------------------------ all of them

    def _all(self):
        if not self._whole:
            with self.reading() as db:
                rows = db.execute("SELECT id,split,body FROM photos").fetchall()
            self._take(rows)
            self._now = {pid: self._now[pid] for pid, *_ in rows if pid in self._now}
            self._whole = True

    def __iter__(self):
        self._all()
        return iter([*self._now, *self._new])

    def items(self):
        self._all()
        return {**self._now, **self._new}.items()

    def values(self):
        return dict(self.items()).values()

    def keys(self):
        return dict(self.items()).keys()

    # ------------------------------------------------------------ what this save does

    def changed(self):
        """The photos that are another one than in the catalogue, new or gone."""
        return [*self._gone, *(pid for pid in self._new if pid not in self._gone),
                *(pid for pid, photo in self._now.items() if json.dumps(photo) != self._was[pid][2]
                  or photo.get("split") != self._was[pid][0])]

    def write(self, db):
        """Only the rows that changed. The others keep their place, and a photo that came back stands at the end."""
        from . import photo_pages
        self.load(self._gone)
        counted = None if self._whole or self._counted is None else dict(self.sides())
        draw = self._draw if self._draw and self._draw[0] and self._draw[0] == self._key(self._draw[0][0]) else None
        gone = [pid for pid in self._gone if self._was.get(pid)]
        other = {pid: self._now[pid] for pid in self.changed() if pid in self._now}
        db.executemany("DELETE FROM photos WHERE id=?", ((pid,) for pid in gone))
        rewrite(db, other)
        photo_pages.insert_photos(db, self._new)
        self._now.update(self._new)
        for pid, photo in {**other, **self._new}.items():
            text = json.dumps(photo)
            self._was[pid] = photo.get("split"), text, text, photo.get("label")
        for pid in gone:
            if pid not in self._new:
                self._was[pid] = None
        self._size += len(self._new) - len(gone)
        self._gone, self._new, self._counted = set(), {}, counted
        self._draw = draw and ((draw[0][0], ()), draw[1])   # the same photos, now without a change

    def written(self, revision):
        self.revision = revision

    # ------------------------------------------------------------ questions about all of them

    def scan(self):
        """``(photo id, label, split, file digest)`` of every photo, in the order of the photos."""
        if self._whole:
            return [(pid, p.get("label"), p.get("split"), p.get("sha256")) for pid, p in self.items()]
        now = {pid: self.get(pid) for pid in self.changed()}
        with self.reading() as db:
            rows = db.execute("SELECT id,label,split,digest FROM photos").fetchall()
        if now:
            of = lambda pid: (pid, now[pid].get("label"), now[pid].get("split"), now[pid].get("sha256"))
            rows = [of(row[0]) if row[0] in now else row for row in rows if row[0] not in self._gone]
            rows += [of(pid) for pid in self._new]
        return rows

    def sides(self):
        """``{(label, split): photos}``"""
        if self._whole:
            return Counter((p.get("label"), p.get("split")) for p in self.values())
        if self._counted is None:
            with self.reading() as db:
                self._counted = {(label, split): n for label, split, n in db.execute(
                    "SELECT label,split,count(*) FROM photos GROUP BY label,split")}
        found = Counter(self._counted)
        for rows, step in ((self._now, 0), (self._gone, -1), (self._new, 1)):
            for pid in rows:
                before, photo = self._was.get(pid), rows[pid] if step != -1 else None
                if step != 1 and before:   # a new photo that was there before is among those that are gone
                    found[before[3], before[0]] -= 1
                if photo is not None:
                    found[photo.get("label"), photo.get("split")] += 1
        return +found

    def labels(self):
        """Every label that a photo has."""
        return {label for label, _ in self.sides() if label}

    def without_side(self):
        """``(photo id, label)`` of the labelled photos without a side."""
        changed = self.changed()
        with self.reading() as db:
            rows = db.execute("SELECT id,label FROM photos WHERE label IS NOT NULL AND (split IS NULL OR split NOT IN "
                              "('train','val','test'))").fetchall()
        rows = [row for row in rows if row[0] not in set(changed)] if rows else []
        return rows + [(pid, photo.get("label")) for pid in changed if (photo := self.get(pid)) is not None
                       and photo.get("label") and photo.get("split") not in ("train", "val", "test")]

    def files(self):
        """``(folder, file name, split)`` of every labelled photo that has a side, in the order of the photos. One at a time:
        100,000 rows at once make Python look through its whole memory for what can be freed."""
        return ((folder or label, file, split) for label, split, folder, file in self._files() if label and split in ("train", "val", "test"))

    def _files(self):
        of = lambda p: (p["label"], p.get("split"), p.get("storageFolder"), p["file"])
        if self._whole:
            yield from map(of, self.values())
            return
        now = {pid: photo for pid in self.changed() if (photo := self.get(pid)) is not None}
        with self.reading() as db:
            for pid, label, split, folder, file in db.execute(
                    "SELECT id,label,split,json_extract(body,'$.storageFolder'),json_extract(body,'$.file') FROM photos"):
                if pid in self._gone:
                    continue   # one that came back stands at the end
                yield of(now[pid]) if pid in now else (label, split, folder, file)
        yield from map(of, self._new.values())

    def linked(self, state):
        """The photos that share a file, a picture or a part with another one, and those that this save changed: what
        ``splits.part_groups`` needs of them. Every photo that is not here is a group of its own."""
        from . import duplicate_labels, photo_pages
        if self._whole:
            return {pid: _light(photo) for pid, photo in self.items()}
        upright = (state.get(duplicate_labels.UPRIGHT) or {}).get("hashes") or {}
        part = "json_extract(body,'$.groupKey')"
        now = {pid: photo for pid in self.changed() if (photo := self.get(pid)) is not None}
        with self.reading() as db:
            files = {*photo_pages._repeated(db, "digest"), *upright, *(p.get("sha256") for p in now.values())}
            pictures = {*photo_pages._repeated(db, photo_pages.PIXELS), *upright.values(),
                        *(duplicate_labels.picture(state, p) for p in now.values()), *(p.get("pixelSha256") for p in now.values())}
            parts = {*photo_pages._repeated(db, part), *(p.get("groupKey") for p in now.values())}
            found = {}
            for column, values in (("digest", files), (photo_pages.PIXELS, pictures), (part, parts)):
                if values := [value for value in values if value]:
                    for pid, label, split, digest, pixels, key, file, added in db.execute(
                            f"""SELECT id,label,split,digest,{photo_pages.PIXELS},{part},json_extract(body,'$.file'),added
                                FROM photos WHERE {column} IN (SELECT value FROM json_each(?))""", (json.dumps(values),)):
                        found[pid] = dict(label=label, split=split, sha256=digest, pixelSha256=pixels, groupKey=key, file=file,
                                          added_at=added)
        for pid in self._gone:
            found.pop(pid, None)
        found.update((pid, _light(photo)) for pid, photo in now.items())
        return found

    # ------------------------------------------------------------ the draw of an anomaly project

    def _key(self, asked):
        rows = {pid: self.get(pid) for pid in self.changed()}
        return asked, tuple(sorted((pid, photo and json.dumps({**photo, "split": None})) for pid, photo in rows.items()))

    def drawn(self, state, ratios=None, seed=None):
        """``splits.drawn`` of an anomaly project. It does not read the sides that the photos have, so the numbers hold
        until a photo changes in something else."""
        from . import splits
        seed = splits.SEED if seed is None else seed
        frozen = state.get("frozenTrainingSplits") or {}
        key = self._key((repr(ratios), seed, len(frozen))) if frozen else None
        if key is None or self._draw is None or self._draw[0] != key:
            moved, sides = splits.drawn("anomaly", state, ratios=ratios, seed=seed)
            self._draw = key, sides
            return moved, sides
        return None, self._draw[1]

    def same_identity(self):
        """No photo came, went or got another file or picture in this save: the catalogue answers for equal pictures."""
        keys = ("sha256", "pixelSha256", "groupKey", "added_at")
        changed = self.changed()
        return all(before is not None and (now := self.get(pid)) is not None and all(before.get(key) == now.get(key) for key in keys)
                   for pid, before in self.stored(changed).items())

    def copies(self, state, ids=None):
        """``routes._duplicates`` for these photos, or for all of them, by the index that the list uses."""
        from . import duplicate_labels, photo_pages
        if not self.same_identity():
            return duplicate_labels.copies(dict(state, photos=dict(self.items())))
        with self.reading() as db:
            linked = photo_pages._linked(db, None if ids is None else {pid: self[pid] for pid in ids if pid in self}, state, parts=False)
        return duplicate_labels.copies(dict(state, photos=linked))


def _light(photo):
    return dict({key: photo.get(key) for key in ("label", "split", "sha256", "pixelSha256", "groupKey", "file")},
                added_at=photo.get("added_at", 0))


def rewrite(db, photos):
    db.executemany("UPDATE photos SET added=?,label=?,split=?,digest=?,filename=?,body=? WHERE id=?",
                   ((p["added_at"], p["label"], p.get("split"), p.get("sha256"), p["file"].casefold(), json.dumps(p), pid)
                    for pid, p in photos.items()))


def replace(db, project, photos):
    """Write a whole dictionary of photos: the rows that are other ones than in the catalogue. In another order of the
    photos all of them are written, because the order says which of two equal files comes first."""
    from . import input_answers, photo_pages
    rows = db.execute("SELECT id,split,body FROM photos").fetchall()
    there = [pid for pid, *_ in rows if pid in photos]
    if len(there) * 2 < len(rows) or list(photos)[:len(there)] != there:
        if len(rows) > input_answers.CHANGED:
            input_answers.forget(db)
        db.execute("DELETE FROM photos")
        photo_pages.insert_photos(db, photos)
        return
    db.executemany("DELETE FROM photos WHERE id=?", ((pid,) for pid, *_ in rows if pid not in photos))
    changed = {}
    for pid, split, body in rows:
        if pid in photos and (photos[pid].get("split") != split or json.dumps(photos[pid]) != body):
            changed[pid] = photos[pid]
    rewrite(db, changed)
    photo_pages.insert_photos(db, dict(list(photos.items())[len(there):]))
