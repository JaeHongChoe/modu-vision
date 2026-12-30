"""What the last save found out about the photos, so that the next one asks only about the photos that changed since.

A save compares the photos of the project with the input record of every model (``model_manifests.compare_inputs``). With
100,000 photos and twelve models that is more than a million rows, and one label changes one of them. Three tables lie beside
the photos in the catalogue and are written in the same commit:

- ``photo_answers``: how many photos of each record differ and in what, the photos that a later evaluation would see in
  another way, the photos that were changed since a training, and the sums of the boxes and areas.
- ``photo_changes``: the photos that were written since, each as it was then. Triggers of the catalogue fill it, so it
  holds whatever wrote them: this server, another process, an update or an earlier version.

So the answers always belong to the photos of today minus ``photo_changes``, and a save that is cut off leaves both as they
were. The settings an answer rests on (names, good label, upright pictures, requests, misses) are kept with it and compared
by their values. Where one of them is another one, where a record is new, or where too much changed, everything is compared
anew by the same functions. Every answer carries a proof of its own text: one that was damaged on the disk is no answer, and
everything is compared anew. Nothing here is read by a verdict: ``evaluationInputs`` and ``evidenceUnits`` stand in the
settings as before, and a save writes them from these answers.

So a save asks for the content before it goes on from an answer (``_proven``). The answer holds the digest of all photos it
was given for, and the photos of now, with ``photo_changes`` put back, have to give the same one. The recorded misses it knew
and the evidence in the settings are compared by a digest as well. ``photo_writes`` counts every write of a photo and every
commit of answers. An equal number proves nothing: it only finds most of the old answers without reading every photo, and it
is all that the figures of a page ask for (``_current``).
"""
import hashlib
import json
import threading
from collections import Counter
from contextlib import contextmanager
from pathlib import Path

from . import evidence_units, input_index, missed_evidence, model_manifests, store
from .duplicate_labels import UPRIGHT, picture

FORM = 4           # Raised when a kept answer gets another meaning (``test_label_save_form_2026_12_29.py`` watches this).
CHANGED = 20_000   # Changed photos beyond which everything is compared anew.
WRONG = 5_000      # Photos of one later evaluation that are kept by name.
BASE = "base"
EDITS = "edits:"
SUMS = "sums"
PARTS = "parts"

_OPEN = f"EXISTS(SELECT 1 FROM photo_answers WHERE name='{BASE}')"


def _trigger(name, event, row, values):
    return f"""CREATE TRIGGER IF NOT EXISTS {name} AFTER {event} ON photos WHEN {_OPEN}
        BEGIN INSERT INTO photo_changes SELECT {values} WHERE NOT EXISTS(SELECT 1 FROM photo_changes WHERE id={row}.id); END"""


def _counter(name, event, row):
    return f"""CREATE TRIGGER IF NOT EXISTS {name} AFTER {event} ON photos BEGIN
        INSERT INTO photo_writes SELECT {row}.id,0 WHERE {_OPEN} AND NOT EXISTS(SELECT 1 FROM photo_writes WHERE id={row}.id);
        UPDATE photo_writes SET n=n+1 WHERE id IN ('',{row}.id); END"""


# Not from 0: the count of another catalogue, or one that is made again, does not meet the number of an old answer.
_FIRST = "INSERT OR IGNORE INTO photo_writes VALUES('',abs(random() % 1000000000000))"

# A trigger that is made otherwise needs another name as well: a catalogue keeps the one it has under this name.
SCHEMA = (
    "CREATE TABLE IF NOT EXISTS photo_answers(name TEXT PRIMARY KEY, body TEXT NOT NULL)",
    "CREATE TABLE IF NOT EXISTS photo_changes(id TEXT PRIMARY KEY, split TEXT, body TEXT)",
    "CREATE INDEX IF NOT EXISTS photo_part_keys ON photos(json_extract(body,'$.groupKey'))",
    _trigger("photo_added", "INSERT", "NEW", "NEW.id,NULL,NULL"),
    _trigger("photo_removed", "DELETE", "OLD", "OLD.id,OLD.split,OLD.body"),
    _trigger("photo_changed", "UPDATE", "OLD", "OLD.id,OLD.split,OLD.body"),
    # '' counts all writes and commits and is never lowered; a photo has its writes since the last commit of answers.
    "CREATE TABLE IF NOT EXISTS photo_writes(id TEXT PRIMARY KEY, n INTEGER NOT NULL)",
    _FIRST,
    _counter("photo_added_counted", "INSERT", "NEW"),
    _counter("photo_removed_counted", "DELETE", "OLD"),
    _counter("photo_changed_counted", "UPDATE", "NEW"),
)


def ready(db):
    """The last thing of ``SCHEMA`` is there. A card reads a catalogue as it is, also one without it."""
    return db.execute("SELECT 1 FROM sqlite_master WHERE type='trigger' AND name='photo_changed_counted'").fetchone() is not None


def make(db):
    for statement in SCHEMA:
        db.execute(statement)


def kept(db):
    """There are answers of this version, and they belong to the photos of the catalogue. Reads every photo."""
    return ready(db) and _proven(db, _photos_digests(db)) is not None


def forget(db):
    """No answer belongs to the photos any more. While there is none, the triggers write nothing down."""
    if ready(db):
        db.execute("DELETE FROM photo_answers")
        _next_commit(db)


def _next_commit(db):
    """No answer of before is current any more, also one that comes back later, and the changes are counted from here."""
    db.execute(_FIRST)
    db.execute("UPDATE photo_writes SET n=n+1 WHERE id=''")
    db.execute("DELETE FROM photo_writes WHERE id<>''")
    db.execute("DELETE FROM photo_changes")


def _commit(db):
    """The number of the last commit of answers: all that was counted but for the writes whose photos are in
    ``photo_changes``. A write that is missing there gives a number that no answer has."""
    row = db.execute("""SELECT n - (SELECT coalesce(sum(n),0) FROM photo_writes WHERE id<>'' AND id IN (SELECT id FROM photo_changes))
                        FROM photo_writes WHERE id=''""").fetchone()
    return row and row[0]


PROOF = ', "proof": "'


def _proof(name, text):
    return hashlib.sha256(f"{name}\0{text}".encode()).hexdigest() + '"}'


def _load(db, name):
    row = db.execute("SELECT CAST(body AS BLOB) FROM photo_answers WHERE name=?", (name,)).fetchone()
    try:
        text, _, proof = bytes(row[0]).decode().rpartition(PROOF) if row else ("", "", "")
        if not text or proof != _proof(name, text):
            return None
        found = json.loads(text + "}")
    except ValueError:
        return None
    return found if isinstance(found, dict) and found.get("form") == FORM else None


def _current(db, name):
    """A kept answer that the count of the writes does not refute, and that was given for the same photos as the base. This
    is no proof that they are the photos of the catalogue: what a verdict rests on asks ``_proven``."""
    found = _load(db, name)
    if found is None or type(found.get("commit")) is not int or found["commit"] != _commit(db) or not found.get("photos"):
        return None
    if name != BASE and ((base := _load(db, BASE)) is None or base.get("photos") != found["photos"]):
        return None
    return found


def _photo_number(pid, split, body):
    return int.from_bytes(hashlib.sha256(json.dumps([pid, split]).encode() + b"\0" + body).digest(), "big")


def _photos_digests(db):
    """``(then, now)``: the content of all photos of the catalogue with ``photo_changes`` put back, and as they are. A sum
    over the photos, so that a photo can be taken out and another one put in."""
    changes = {pid: (split, body) for pid, split, body in db.execute("SELECT id,split,CAST(body AS BLOB) FROM photo_changes")}
    same = other = 0
    for pid, split, body in db.execute("SELECT id,split,CAST(body AS BLOB) FROM photos"):
        number = _photo_number(pid, split, body)
        if pid in changes:
            other += number
        else:
            same += number
    then = sum(_photo_number(pid, split, body) for pid, (split, body) in changes.items() if body is not None)
    return tuple(f"{(same + own) % 2 ** 256:064x}" for own in (then, other))


def _proven(db, photos):
    """The base, if the photos it was given for are the photos of now minus ``photo_changes``, by their content.
    ``photos``: ``_photos_digests``."""
    base = _current(db, BASE)
    return base if base is not None and base["photos"] == photos[0] else None


def _keep(db, name, body):
    """``photos``: the digest of the photos it is for. An answer beside the base is for those of the base."""
    _store(db, name, {"photos": (_load(db, BASE) or {}).get("photos"), **body, "commit": _commit(db)})


def _store(db, name, body):
    text = json.dumps(dict(body, form=FORM))[:-1]
    db.execute("INSERT OR REPLACE INTO photo_answers VALUES(?,?)", (name, text + PROOF + _proof(name, text)))


def _photo(split, body):
    """A row as ``photo_pages.records`` gives it."""
    return None if body is None else dict(json.loads(body), split=split)


def _mark(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


NO_MISSES = [0, hashlib.sha256().hexdigest()]


def _misses(db, last):
    """``(misses, grown)``: the last number and the content of the record of misses, and whether all of ``last`` still stands
    in it as it was, so that only rows were added."""
    seq, content, grown = 0, hashlib.sha256(), last == NO_MISSES
    if missed_evidence._ready(db):
        columns = [name for _, name, *_ in db.execute("PRAGMA table_info(missed_defects)")]   # ``seq`` is the first one
        for row in missed_evidence.rows_of(db, "missed_defects", columns, "ORDER BY seq"):
            seq = row[0]
            content.update(repr(row).encode())
            grown = grown or last == [seq, content.hexdigest()]
    return [seq, content.hexdigest()], grown


def _corrected(project, state):
    """The photos whose marks are being corrected for an open request, as the comparison sees them until then."""
    from . import label_requests
    if not state.get("labelRequests") or project["task"] not in ("detection", "segmentation"):
        return {}
    damaged = label_requests.damaged(state)
    ids = {label_requests.photo_of(state["labelRequests"][identifier]) or label_requests.photo_of(
        label_requests.stored(project, identifier) if identifier in damaged else None)
        for identifier in label_requests.request_ids(state)}
    own = {pid: photo for pid in ids if pid and (photo := state["photos"].get(pid)) is not None}
    seen = label_requests.original_photos(project, dict(state, photos=own))
    return {pid: seen[pid] for pid in own if seen[pid] is not own[pid]}


class _There:
    """Is there a photo with this file among the photos before the change, or after it?"""

    def __init__(self, db, ids, changed):
        self.db, self.ids = db, ids
        self.own = {photo.get("sha256") for photo in changed if photo is not None}
        self._others = {}

    def __contains__(self, sha):
        if sha in self.own:
            return True
        if sha not in self._others:
            self._others[sha] = any(pid not in self.ids for pid, in self.db.execute("SELECT id FROM photos WHERE digest=?", (sha,)))
        return self._others[sha]


class _Answers:
    """The answers of one commit: those of the last one, taken over the photos that changed, or new ones."""

    def __init__(self, project, state, db, base, photos):
        """``photos``: the digest of the photos these answers are for."""
        self.project, self.state, self.db, self.base, self.photos, self.evidenced = project, state, db, base or {}, photos, {}
        self.tallies, self.chains, self.again, self.later, self.found, self._evidence = {}, {}, {}, {}, {}, None
        self.jobs = state.get("jobs") or {}
        self.before, self.now, self.waiting, self.folded = {}, {}, {}, {}
        if base:
            for pid, split, body, now_split, now_body in db.execute(
                    "SELECT c.id,c.split,c.body,p.split,p.body FROM photo_changes c LEFT JOIN photos p ON p.id=c.id"):
                if (split, body) != (now_split, now_body):
                    self.before[pid], self.now[pid] = _photo(split, body), _photo(now_split, now_body)
        self.corrected = _corrected(project, state)
        self.misses, self.grown = _misses(db, self.base.get("misses") or NO_MISSES)

    # ------------------------------------------------------------ shared readings

    def read(self, digest):
        if digest not in self.found:
            self.found[digest] = input_index.load(self.project, digest)
        return self.found[digest]

    def evidence(self):
        if self._evidence is None:
            self._evidence = missed_evidence.load(self.project, self.state, self.db, stored=True)
        return self._evidence

    def everything(self):
        """All photos as the comparison sees them. Only a record that is new here asks for them."""
        if not hasattr(self, "_everything"):
            photos = dict(self.state["photos"].items())
            photos.update(self.corrected)
            self._everything = photos, model_manifests._Files(photos)
        return self._everything

    # ------------------------------------------------------------ what a full comparison tells (``compare_inputs``)

    def tallied(self, digest, comparison, cohort, tally):
        self.tallies[digest] = dict(follows=comparison.follows(cohort), tally=tally)

    # ------------------------------------------------------------ the photos of the validation and the test

    def fold(self, comparison, digests):
        """Take the tallies of the last commit over the changed photos."""
        seen = self.base.get("corrected") or {}
        ids = {*self.before, *seen, *self.corrected}
        if ids:
            photos = self.state["photos"]
            before = {pid: seen[pid] if pid in seen else self.before[pid] if pid in self.before else photos.get(pid) for pid in ids}
            now = {pid: self.corrected[pid] if pid in self.corrected else self.now[pid] if pid in self.now else photos.get(pid) for pid in ids}
            files = [_There(self.db, ids, rows.values()) for rows in (before, now)]
            moved = sorted({evidence_units.token("file", sha) for sha in files[0].own ^ files[1].own if sha})
        for digest in digests:
            kept = (self.base.get("tallies") or {}).get(digest)
            if kept is None:
                continue
            try:
                cohort = self.read(digest)
                if kept["follows"] != comparison.follows(cohort):
                    continue   # another name: every photo of the record may be another one
                tally = list(kept["tally"])
                if ids:
                    order = list(ids)
                    rows = {at for at in cohort.find(order) if at >= 0 and cohort.flag(at) & input_index.COMPARED}
                    carried = cohort.tables["carried"]
                    if len(carried) and moved:   # a recorded miss that left the project asks for its file, not for its number
                        rows.update(at for at, number in carried.tolist() if number in moved)
                    for at in rows:
                        pid, row = cohort.pid(at), cohort.row(at)
                        stays = photos.get(pid) if pid not in ids else None
                        for photo, there, step in ((before.get(pid, stays), files[0], -1), (now.get(pid, stays), files[1], 1)):
                            how = comparison.difference(cohort, row, photo, there)
                            if how is not None:
                                tally[how] += step
                if min(tally) < 0:
                    continue   # cannot be the answer to these photos: counted anew
                self.tallies[digest] = dict(follows=kept["follows"], tally=tally)
            except model_manifests.UNREAD:
                continue

    def matches(self, comparison, digest):
        try:
            cohort = self.read(digest)
            if comparison.other_good(cohort):
                return dict(change="good", photos=0)
            if digest not in self.tallies:
                self.tallied(digest, comparison, cohort, comparison.tally(cohort, *self.everything()))
            return comparison.answer(cohort, self.tallies[digest]["tally"])
        except model_manifests.UNREAD:
            return dict(change="unreadable", photos=0)

    # ------------------------------------------------------------ independent evidence

    def _rests_on(self):
        good, others = evidence_units._good(self.project["task"], self.state)
        return [[*sorted(good), *sorted(others)], _upright(self.state)]

    def _new_misses(self):
        """The names under which the record knows a picture that got a row since the last commit."""
        last = self.base.get("misses") or NO_MISSES
        if self.misses == last:
            return set()
        evidence, names = self.evidence(), set()
        for sha, pixels, photo in missed_evidence.rows_of(self.db, "missed_defects", ("sha256", "pixels", "photo"), "WHERE seq>?", (last[0],)):
            pixels = picture(self.state, dict(sha256=sha, pixelSha256=pixels))
            names.update(key for key in (sha, pixels and "pixels:" + pixels, "photo:" + photo) if key)
        roots = {evidence.names[name] for name in names if name in evidence.names}
        return names | {name for name, root in evidence.names.items() if root in roots}

    def _of_misses(self, names):
        """``(photos, ties)`` of these names."""
        photos, ties = set(), set()
        for name in names:
            kind, _, value = name.partition(":")
            if kind == "photo" and value:
                photos.add(value)
            else:
                ties.add(("picture", value) if kind == "pixels" and value else ("file", name))
        # The record knows a photo by its picture as it is read today. One that was read upright since the training has
        # another picture there, and only its file leads to it.
        pictures = {value for kind, value in ties if kind == "picture"}
        ties |= {("file", sha) for sha, pixel in ((self.state.get(UPRIGHT) or {}).get("hashes") or {}).items() if pixel in pictures}
        return photos, ties

    def units(self, digests):
        """``evidence_units.compare``: only the photos that hang together with a changed one."""
        state = self.state
        answers, anew = {}, set(digests)
        before = state.get(evidence_units.KEY) if isinstance(state.get(evidence_units.KEY), dict) else {}
        self.rests = self._rests_on()
        if self.base.get("rests") == self.rests and self.base.get("waiting") is not None and self.grown:
            around, upright = evidence_units.Around(state, self.db), (state.get(UPRIGHT) or {}).get("hashes") or {}
            changed, ties = {*self.before, *self.base["waiting"]}, set()
            for row in [*map(tied, self.before.values()), *self.base["waiting"].values()]:
                if row:
                    ties.update(evidence_units._names(row[0], upright.get(row[0]) or row[1], row[2]))
            photos, missed = self._of_misses(self._new_misses())
            changed |= photos | around.holders(missed)
            ask = evidence_units._called_defects(self.project, state, self.db, self.evidence)
            for digest in digests:
                try:
                    chain = evidence_units.handed_down(self.jobs, digest, self.read)[2]
                    if (chain != (self.base.get("chains") or {}).get(digest) or not isinstance(before.get(digest), dict)
                            or _mark(before[digest]) != (self.base.get("evidenced") or {}).get(digest)):
                        continue   # the evidence in the settings is not the one that was given with the base
                    own = changed.union((self.base.get("again") or {}).get(digest, ()))
                    found = evidence_units.follow(self.project, state, digest, self.read, before[digest], around, ask, own,
                                                  ties) if own else before[digest]
                    if found is not None:
                        answers[digest], self.chains[digest] = found, chain
                except evidence_units.ODD:
                    continue
            anew -= answers.keys()
        if anew:
            evidence_units.compare(self.project, state, anew, self.read, self.db, self.chains)
            answers.update(state[evidence_units.KEY])
        state[evidence_units.KEY] = {digest: answers[digest] for digest in sorted(answers)}
        self.evidenced = {digest: _mark(answer) for digest, answer in answers.items()}
        self.again = {digest: pids for digest in answers
                      if (pids := evidence_units.unsettled(state["photos"], before.get(digest), answers[digest]))}

    # ------------------------------------------------------------ later evaluations

    def _seen_with(self, item, job):
        """What decides about a photo of a later evaluation beside the photo itself."""
        state = self.state
        return _mark([job["manifestDigest"], job.get("ocrTune"), job.get("parent"), item.get("exclusions"), item.get("evaluated"),
                      state.get("labelRenames") or [], store.all_labels(state), state.get("normal_label"), state.get("normal_aliases"),
                      state.get("explicit_roles"), state.get("variant"), state.get("normalLabelRequired"), self._rests_on()])

    def look(self, job, item, trained, measured):
        key, seen_with = item["manifestDigest"], self._seen_with(item, job)
        last = (self.base.get("later") or {}).get(key)
        wrong = None
        if last and last["with"] == seen_with and self.grown:
            asked = self._asked(trained)
            wrong = (set(last["wrong"]) - asked) | self._otherwise(job, item, trained, measured, asked)
            if not wrong and not last["whole"]:
                wrong = None
        whole = last["whole"] if wrong is not None else True
        if wrong is None:
            wrong = self._otherwise(job, item, trained, measured, None)
        self.later[key] = {"with": seen_with, "wrong": sorted(wrong)[:WRONG], "whole": whole and len(wrong) <= WRONG}
        return wrong

    def _asked(self, trained):
        """The tested photos that may be seen in another way since the last commit: changed ones, those with the file of a
        changed one (a photo that left is counted by its copy), and those with a new row in the record of misses."""
        if not hasattr(self, "_changed"):
            seen = self.base.get("corrected") or {}
            photos, ties = self._of_misses(self._new_misses())
            rows = [*self.before.values(), *self.now.values(), *seen.values(), *self.corrected.values()]
            ties |= {("file", row["sha256"]) for row in rows if row and row.get("sha256")}
            self._changed = {*photos, *self.before, *seen, *self.corrected}, [evidence_units.token(*tie) for tie in ties]
        pids, numbers = self._changed
        names = trained.tables["pids"][trained.tables["tested"]] if len(trained.tested) else []
        return {*trained.places(pids)} | {names[row].decode() for row in trained.tied(numbers)}

    def _otherwise(self, job, item, trained, measured, asked):
        rows = trained.tested if asked is None else dict(sorted(trained.places(asked).items(), key=lambda own: own[1]))
        if not rows:
            return set()
        cohort = {pid: trained.identity(trained.tables["tested"][row]) for pid, row in rows.items()}
        if asked is None:
            photos = self.state["photos"]
        else:
            photos = {pid: _photo(split, body) for pid, split, body in self.db.execute(
                """SELECT id,split,body FROM photos WHERE id IN (SELECT value FROM json_each(?))
                   OR digest IN (SELECT value FROM json_each(?)) ORDER BY rowid""",
                (json.dumps(list(cohort)), json.dumps([row["sha256"] for row in cohort.values() if row.get("sha256")])))}
        return model_manifests.measured_otherwise(
            self.project, job, item, dict(self.state, photos=photos), self.evidence(), cohort, measured, self.memo)

    # ------------------------------------------------------------ what was edited since a training, and the sums

    def fold_edits(self, digests):
        names = [name for name, in self.db.execute("SELECT name FROM photo_answers WHERE name LIKE ?", (EDITS + "%",))]
        for name in names:
            found, digest = _current(self.db, name), name[len(EDITS):]
            try:
                if found is None or digest not in digests:
                    raise ValueError
                self.folded[name] = _edits_after(found, self.read(digest), self.now) if self.before else found
            except model_manifests.UNREAD:
                self.db.execute("DELETE FROM photo_answers WHERE name=?", (name,))

    def fold_sums(self):
        found = _current(self.db, SUMS)
        if found is not None:
            self.folded[SUMS] = dict(sums=_sums_after(self.project["task"], found["sums"], self.before, self.now))

    def keep(self, waiting=None):
        """Written in the commit of the photos. ``waiting``: photos whose evidence nobody has asked about yet."""
        db, folded = self.db, dict(self.folded)
        if (parts := _current(db, PARTS)) is not None and (parts["written"] == self.photos or not _tied_otherwise(db)):
            folded[PARTS] = dict(parts, written=self.photos)   # otherwise written by the next save that writes parts
        db.execute("DELETE FROM photo_answers")
        _next_commit(db)
        _keep(db, BASE, dict(photos=self.photos, tallies=self.tallies, chains=self.chains, again=self.again, later=self.later,
                             evidenced=self.evidenced, corrected=self.corrected, misses=self.misses,
                             rests=getattr(self, "rests", None), waiting=waiting or {}))
        for name, body in folded.items():
            _keep(db, name, dict(body, photos=self.photos))


def tied(photo):
    """What tied a photo to others, to be asked later: its file, its own pixels, its part."""
    return photo and [photo.get("sha256"), photo.get("pixelSha256"), photo.get("groupKey")]


def _changes(db):
    return db.execute("SELECT count(*) FROM photo_changes").fetchone()[0]


def _tied_otherwise(db):
    """Whether a photo came, went, or got another file, file name, picture or part since the last commit. The names say which
    photo of a part is its first one (``store.draw_order``)."""
    own = lambda photo: photo and [*tied(photo), photo.get("file")]
    return any(own(_photo(None, before)) != own(_photo(None, now)) for before, now in db.execute(
        "SELECT c.body,p.body FROM photo_changes c LEFT JOIN photos p ON p.id=c.id"))


def _upright(state):
    return _mark((state.get(UPRIGHT) or {}).get("hashes") or {})


def regrouped(db, state):
    """Whether the parts of the photos may be other ones than those that were written last (``parted``)."""
    if not kept(db) or (parts := _current(db, PARTS)) is None:
        return True
    return parts["upright"] != _upright(state) or _tied_otherwise(db)


def parted(db, state):
    """The parts were written for the photos as they are now in ``db``."""
    if ready(db):
        _keep(db, PARTS, dict(upright=_upright(state), written=_photos_digests(db)[1]))


def compare(project, state, db):
    """``model_manifests.compare_inputs`` inside a commit, after the photos of ``state`` were written to ``db``."""
    digests = model_manifests.compared_digests(state)
    if not ready(db):
        return model_manifests.compare_inputs(project, state, db)
    photos = _photos_digests(db)
    base = _proven(db, photos)
    if base is None or _changes(db) > CHANGED:
        forget(db)
        base = None
    kept = _Answers(project, state, db, base, photos[1])
    if not digests:
        model_manifests.compare_inputs(project, state, db)
        kept.fold_edits(digests)
        kept.fold_sums()
        kept.rests = kept._rests_on()
        return kept.keep()
    comparison = model_manifests.Comparison(project, state)
    kept.memo = comparison.memo
    kept.fold(comparison, digests)
    state["evaluationInputs"] = {digest: kept.matches(comparison, digest) for digest in digests}
    kept.units(digests)
    model_manifests.compare_later(project, state, db, comparison.memo, kept.look)
    kept.fold_edits(digests)
    kept.fold_sums()
    kept.keep()


def prepare(project):
    """Behind a start: what the first save would have to find out from every photo and every record. It is stored only if
    nothing was committed while it was asked, and no lock is held for it. Whoever saves before finds it out alone."""
    from . import photo_pages, routes
    if project["task"] not in ("classification", "anomaly", "detection", "segmentation"):
        return
    with photo_pages.connection(project) as db:
        mark, photos = store.catalogue_mark(project), _photos_digests(db)
        meta, _ = photo_pages.metadata(db)
        state = dict(meta, jobs=photo_pages.records(db, "jobs"))
        digests = model_manifests.compared_digests(state)
        for digest in {*digests, *(item["manifestDigest"] for _, item in model_manifests.later_evaluations(project, state))}:
            input_index.prepare(project, digest)
        if not digests:
            return
        if _proven(db, photos) is None:
            state["photos"] = photo_pages.records(db, "photos")
            found, comparison = _Answers(project, state, db, None, photos[1]), model_manifests.Comparison(project, state)
            found.memo = comparison.memo
            state["evaluationInputs"] = {digest: found.matches(comparison, digest) for digest in digests}
            found.units(digests)
            model_manifests.compare_later(project, state, db, comparison.memo, found.look)
            db.commit()
            db.execute("BEGIN IMMEDIATE")
            if mark is None or store.catalogue_mark(project) != mark or _photos_digests(db)[1] != photos[1]:
                return
            forget(db)   # What lies there belongs to no commit, or to an earlier one.
            found.keep()
            db.commit()
    few = store.read_state(project, few=True)
    routes._input_changes(project, few)
    routes._counts(few, project)


def prepare_all(app):
    """After a start, one project after another, away from the requests. A stop is not kept waiting for more than one."""
    from . import decision_records, unstarted
    stop = app.state.inspection_shutdown

    def run():
        for folder in sorted(Path(app.state.project_dir).glob("*/v2")):
            if stop.is_set():
                return
            if folder.is_symlink() or folder.parent.is_symlink() or not (folder / "catalog.sqlite").is_file():
                continue
            with unstarted.logged(folder, "Preparing the comparison with the training inputs failed"):
                if not unstarted.held(folder.parent):
                    prepare(unstarted.project_of(folder.parent))

    thread = threading.Thread(target=run, name="InputAnswers", daemon=True)
    thread.start()
    decision_records.background(app, thread)
    return thread


@contextmanager
def joining(project, db, meta):
    """A training enters the catalogue (``check_catalogue``): it alone is compared, and the answers in the settings stay for
    the others. What was counted for them goes on from the photos of now, and their evidence waits for the next save."""
    from . import photo_pages
    if not ready(db):
        yield None
        return
    photos = _photos_digests(db)
    base = _proven(db, photos)
    if base is None or _changes(db) > CHANGED:
        forget(db)
        base = None
    state = dict(meta, photos=Rows(db), jobs=photo_pages.records(db, "jobs"))
    others, new = (_Answers(project, state, db, own, photos[1]) for own in (base, None))
    others.rests = others._rests_on()
    waiting = None
    if base is not None:
        comparison = model_manifests.Comparison(project, state)
        others.memo = comparison.memo
        digests = {digest for digest in base["tallies"] if digest in model_manifests.compared_digests(state)}
        others.fold(comparison, digests)
        others.fold_edits(model_manifests.compared_digests(state))
        others.fold_sums()
        if base.get("rests") == others.rests and base.get("waiting") is not None:
            waiting = {**{pid: tied(row) for pid, row in others.before.items()}, **base["waiting"]}
            others.chains, others.again, others.misses = dict(base["chains"]), dict(base.get("again") or {}), base["misses"]
            others.evidenced = dict(base["evidenced"])
            if not others.before and others.corrected == base["corrected"]:
                others.later = base["later"]
    yield new
    if waiting is None or len(waiting) > CHANGED:
        waiting, others.chains, others.again, others.later, others.misses = {}, {}, {}, {}, new.misses
    others.tallies.update(new.tallies)
    others.chains.update(new.chains)
    others.again.update(new.again)
    others.evidenced.update(new.evidenced)
    others.keep(waiting)


class Rows:
    """The photos of the catalogue, one at a time or all of them."""

    def __init__(self, db):
        self.db = db

    def get(self, pid, default=None):
        row = self.db.execute("SELECT split,body FROM photos WHERE id=?", (pid,)).fetchone()
        return _photo(*row) if row else default

    def __getitem__(self, pid):
        if (photo := self.get(pid)) is None:
            raise KeyError(pid)
        return photo

    def __contains__(self, pid):
        return self.db.execute("SELECT 1 FROM photos WHERE id=?", (pid,)).fetchone() is not None

    def items(self):
        for pid, split, body in self.db.execute("SELECT id,split,body FROM photos").fetchall():
            yield pid, _photo(split, body)

    def values(self):
        return (photo for _, photo in self.items())


# ---------------------------------------------------------------- edits since a training

LISTS = ("added", "removed", "edited", "split")


def _edits_after(found, record, photos):
    """The lists after these photos changed. None: a photo that left the project."""
    lists = {name: set(found[name]) for name in LISTS}
    for own in lists.values():
        own.difference_update(photos)
    order = list(photos)
    for pid, at in zip(order, record.find(order, "before" if record.baseline else "pids")):
        photo = photos[pid]
        if at < 0:
            if photo is not None:
                lists["added"].add(pid)
        elif photo is None:
            if record.baseline or not record.flag(at) & input_index.CARRIED:
                lists["removed"].add(pid)
        elif record.baseline:
            if model_manifests.edited(True, photo, record.tables["before_digests"][at].tobytes().hex()):
                lists["edited"].add(pid)
        elif record.tables["rows"][at].tobytes() != input_index._digest(model_manifests.encoded(photo)):
            how = model_manifests.edited(False, photo, record.photo(at))
            if how:
                lists["edited"].add(pid)
            if how == "split":
                lists["split"].add(pid)
    return {name: sorted(own) for name, own in lists.items()}


def _edits_of_all(record, photos):
    found = _edits_after(dict.fromkeys(LISTS, ()), record, photos)
    names = record.tables["before" if record.baseline else "pids"].tolist()
    gone = {pid: None for name in names if (pid := name.decode()) not in photos}
    return _edits_after(found, record, gone)


def edits(project, state, digest):
    """``model_manifests.changes`` for one model from what the last save kept, or None: all photos have to be read. Asked
    before a save as well: then with the photos that ``state`` holds changed."""
    from . import photo_pages, photo_rows
    photos = state["photos"]
    if not isinstance(photos, photo_rows.Photos):
        return None
    record = input_index.load(project, digest)
    with photos.reading() as db:
        if not ready(db):
            return None
        found, waiting = _current(db, EDITS + digest), {pid for pid, in db.execute("SELECT id FROM photo_changes")}
        if found is None:
            found = _edits_of_all(record, photo_pages.records(db, "photos"))
            if _current(db, BASE) is not None and not waiting:
                photos.note(EDITS + digest, found)
            waiting = ()
    ids = {*waiting, *photos.changed()}
    if ids:
        photos.load(ids)
        found = _edits_after(found, record, {pid: photos.get(pid) for pid in ids})
    return dict(added=found["added"], removed=found["removed"], edited=found["edited"],
                splitOnlyCount=None if record.baseline else len(found["split"]))


# ---------------------------------------------------------------- sums of boxes and areas

def _adds(task, photo):
    if photo is None:
        return
    yield "total"
    done = photo.get("reviewed")
    if task == "detection":
        for box in photo.get("boxes", []):
            yield "all:" + box["cls"]
            if done:
                yield "done:" + box["cls"]
    elif done:
        if photo.get("defectPixels"):
            yield "defect"
        for name in photo.get("defectPixels", {}):
            yield "done:" + name
    if done:
        yield "reviewed"
        if photo.get("split"):
            yield "split:" + photo["split"]


def _sums_after(task, sums, before, now):
    sums = Counter(sums)
    for rows, step in ((before, -1), (now, 1)):
        for photo in rows.values():
            for name in _adds(task, photo):
                sums[name] += step
    return {name: n for name, n in sums.items() if n}


def sums(photos):
    """The sums of ``_adds`` over the photos of a ``photo_rows.Photos``."""
    from . import photo_pages
    task = photos.project["task"]
    with photos.reading() as db:
        kept = ready(db) and _current(db, BASE) is not None
        found = _current(db, SUMS) if kept else None
        waiting = {pid: (_photo(split, body)) for pid, split, body in db.execute(
            "SELECT id,split,body FROM photo_changes")} if found else {}
        if found is None:
            found = dict(sums=_sums_after(task, {}, {}, photo_pages.records(db, "photos")))
            if kept and not _changes(db):
                photos.note(SUMS, found)
    total = _sums_after(task, found["sums"], waiting, photos.stored(waiting))
    changed = photos.changed()
    return Counter(_sums_after(task, total, photos.stored(changed), {pid: photos.get(pid) for pid in changed}))
