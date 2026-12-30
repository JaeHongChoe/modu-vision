"""Transactional, project-local photo catalogue with a one-time migration from state.json."""

import json
import sqlite3
import threading
import time
from contextlib import closing, contextmanager
from contextvars import ContextVar
from pathlib import Path

from . import record_wait
from . import duplicate_labels, legacy_inputs, read_form, review_claims, store

PIXELS = "json_extract(body,'$.pixelSha256')"

SCHEMA = """
CREATE TABLE IF NOT EXISTS meta(id INTEGER PRIMARY KEY, body TEXT, counts TEXT);
CREATE TABLE IF NOT EXISTS photos(id TEXT PRIMARY KEY, added REAL, label TEXT, split TEXT,
                                  digest TEXT, filename TEXT, body TEXT);
CREATE INDEX IF NOT EXISTS ordered ON photos(added,id);
CREATE INDEX IF NOT EXISTS labels ON photos(label,added,id);
CREATE INDEX IF NOT EXISTS splits ON photos(split,added,id);
CREATE INDEX IF NOT EXISTS hashes ON photos(digest,added,id);
CREATE INDEX IF NOT EXISTS filenames ON photos(label,filename);
CREATE TABLE IF NOT EXISTS parts(id TEXT PRIMARY KEY, gid TEXT);
CREATE INDEX IF NOT EXISTS part_group ON parts(gid);
CREATE TABLE IF NOT EXISTS jobs(id TEXT PRIMARY KEY, active INTEGER, pending INTEGER, body TEXT);
CREATE INDEX IF NOT EXISTS active_jobs ON jobs(active);
CREATE INDEX IF NOT EXISTS pending_jobs ON jobs(pending);
"""

# R6-4. The project state carries a revision. Every write of the state row checks it inside the write: a body
# made from an older read is refused, whichever process wrote the newer one (a per-process lock cannot see another
# interpreter). A write that keeps the revision it read is counted here; write_metadata counts its own.
REVISION = "stateRevision"
STALE = "project_changed"
REVISION_SCHEMA = f"""
CREATE TRIGGER IF NOT EXISTS meta_stale BEFORE UPDATE OF body ON meta
WHEN coalesce(json_extract(NEW.body,'$.{REVISION}'),0) NOT IN
     (coalesce(json_extract(OLD.body,'$.{REVISION}'),0), coalesce(json_extract(OLD.body,'$.{REVISION}'),0)+1)
BEGIN SELECT RAISE(ABORT,'{STALE}'); END;
DROP TRIGGER IF EXISTS meta_revision;
CREATE TRIGGER meta_revision AFTER UPDATE OF body ON meta
WHEN coalesce(json_extract(NEW.body,'$.{REVISION}'),0) = coalesce(json_extract(OLD.body,'$.{REVISION}'),0)
BEGIN UPDATE meta SET body=json_set(json_remove(body,'$.photoLabels'),'$.{REVISION}',coalesce(json_extract(OLD.body,'$.{REVISION}'),0)+1)
      WHERE id=NEW.id; END;
"""


def stale():
    return store.ApiV2Error(409, STALE, "다른 곳에서 프로젝트가 먼저 바뀌어 저장하지 않았습니다. "
                                        "최신 내용을 다시 불러온 뒤 다시 시도하십시오.")


def next_revision(db, body):
    """Check the revision the body was read at against the stored one, in the write transaction, and count it."""
    if not db.in_transaction:
        db.execute("BEGIN IMMEDIATE")
    row = db.execute(f"SELECT coalesce(json_extract(body,'$.{REVISION}'),0) FROM meta WHERE id=1").fetchone()
    if row is None:
        # A new catalogue has no row yet: the body it receives (a legacy state, a copy, a first state) is no change
        # anyone could have read before, so it keeps its own revision and the next save from it is counted.
        body[REVISION] = body.get(REVISION) or 0
        return body[REVISION]
    if (body.get(REVISION) or 0) != row[0]:
        raise stale()
    body[REVISION] = row[0] + 1
    return body[REVISION]


def created(db):
    """Whether the catalogue has its row in ``meta``. The creating transaction writes it last, so a file without it (just
    opened, or left by an interrupted start of an earlier version) is not a catalogue yet."""
    return bool(db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='meta'").fetchone()
                and db.execute("SELECT 1 FROM meta").fetchone())


def complete(db):
    """Whether every table exists and the first row is in. `pending_jobs` is the last thing SCHEMA creates."""
    return bool(db.execute("SELECT 1 FROM sqlite_master WHERE name='pending_jobs'").fetchone() and created(db))


WAIT_SECONDS = 30


def upgrade(db, done, make, script=""):
    """Carry out a step of the catalogue's creation or upgrade in one transaction, unless another connection has.

    It never takes the project lock. The order is project lock, ledger, catalogue: whoever opens the catalogue may
    hold the ledger already, and the owner of the project lock may be waiting for that ledger, or for a thread that
    opens the catalogue. The transaction alone keeps two connections apart. Whoever holds it may be past this step
    and wait for the ledger too, so the step is looked at again between short waits.
    """
    deadline = time.monotonic() + WAIT_SECONDS
    while not done():
        db.execute("PRAGMA busy_timeout=50")
        try:
            db.executescript("BEGIN IMMEDIATE;" + script)
        except sqlite3.OperationalError as error:
            if db.in_transaction or "locked" not in str(error) or time.monotonic() > deadline:
                raise
            continue
        finally:
            db.execute(f"PRAGMA busy_timeout={WAIT_SECONDS * 1000}")
        with db:
            if not done():
                make()
        return


def create(db, project):
    """Create and fill the catalogue in one transaction, so that nobody ever opens part of one.

    Versions that created it statement by statement left part of one behind when the process stopped in between.
    Such a catalogue is completed here, and one from before the revision triggers gets them. An existing first row
    is never replaced.
    """
    def fill():
        replace(db, project, store.read_legacy(project), first=True)

    upgrade(db, lambda: complete(db) and counts_writes(db), fill, SCHEMA + REVISION_SCHEMA)
    # Include projects that never receive another import. Use the same short lock waits as for the tables.
    upgrade(db, lambda: has_pixels(db), lambda: db.execute(f"CREATE INDEX IF NOT EXISTS photo_pixels ON photos({PIXELS})"))


@contextmanager
def preview_connection(project):
    """The stored catalogue as it is, read-only, with missing work tables local to this connection. What a card or a
    tool result states is read through ``connection``, which also gives an older catalogue its current shape. One that
    nobody has finished is refused here: read as it is, it would be a project without photos."""
    with _stored(project) as db:
        if not complete(db):
            raise store.ApiV2Error(409, "catalog_unavailable", "사진 목록을 다시 확인하십시오.")
        yield db


@contextmanager
def _stored(project):
    from . import photo_tags, photo_work
    path = store.v2_dir(project) / "catalog.sqlite"
    db = sqlite3.connect(read_form.uri(path) if path.exists() else ":memory:", uri=True, factory=read_form.Reading)
    try:
        if not path.exists():
            db.executescript(SCHEMA)
            store.register_search(db)
            replace(db, project, store.read_legacy(project), first=True)
            db.commit()
        store.register_search(db)
        tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        for sql in (photo_tags.SCHEMA + photo_work.SCHEMA + photo_tags.ASSIGN_SCHEMA).split(";"):
            statement = sql.strip()
            if statement.startswith("CREATE TABLE") and statement.split("(")[0].split()[-1] not in tables:
                db.execute(statement.replace("CREATE TABLE", "CREATE TEMP TABLE", 1))
        db.commit()
        yield db.seal()
    finally:
        db.close()


@contextmanager
def arranged_connection(project):
    """The catalogue as the next write will find it. An older one is brought to its current shape, and the splits that
    an import left open are arranged, in a private copy. One that nobody has finished is finished there from the
    earlier records, as the next write will do. A card states and binds that, and the file stays as it was."""
    with _stored(project) as db:
        if repaired(db, project) and not metadata(db)[0].get("partitionsPending"):
            yield db
            return
        with closing(sqlite3.connect("", uri=True, factory=read_form.Reading)) as copy:
            db.backup(copy)
            copy.directory = store.v2_dir(project)   # the project it is a copy of (``metadata``)
            store.register_search(copy)
            for name, sql in db.execute("SELECT name,sql FROM sqlite_temp_master WHERE type='table'").fetchall():
                copy.execute(sql)   # the missing work tables are temporary and empty, and are not in the backup
            repair(copy, project)
            arrange(copy, project)
            copy.commit()
            yield copy.seal()


def arrange(db, project):
    """Finish the splits of an import inside the caller's transaction, before it selects or freezes photos by them."""
    state, _ = metadata(db)
    if state.get("partitionsPending"):
        finish_partitions(db, project, state)


_card = ContextVar("catalogue_reader", default=None)


class _Reader:
    """At most one idle connection. No cursor, transaction or answer passes from one question to the next."""

    db = None
    uses = 0

    def __init__(self, project):
        self.project = project
        self.owner = threading.get_ident()

    def close(self):
        if self.db is not None:
            self.db.close()
            self.db = None


@contextmanager
def card(project):
    reader = _Reader(project)
    token = _card.set(reader)
    try:
        yield
    finally:
        reader.owner = None
        _card.reset(token)
        reader.close()


def _stamp(path):
    try:
        st = path.stat()
    except OSError:
        return None
    return st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns


@contextmanager
def connection(project):
    if read_form.active():
        with arranged_connection(project) as db:
            yield db
        return
    directory = store.v2_dir(project)
    path = directory / "catalog.sqlite"
    reader = _card.get()
    if reader and (reader.project is not project or reader.owner != threading.get_ident()):
        reader = None
    stamp = _stamp(path) if reader else None
    timeout = record_wait.seconds(directory, WAIT_SECONDS)
    reuse = reader and reader.db is not None and stamp and stamp == reader.stamp
    if reuse:
        db, reader.db = reader.db, None
    else:
        if reader:
            reader.close()
        db = sqlite3.connect(path, timeout=timeout)
    try:
        if reuse:
            # PRAGMA takes effect at prepare time. Never reuse a prepared timeout, nor
            # restore time already spent on other files of this project.
            reader.uses += 1
            db.execute(f"pragma busy_timeout={int(timeout * 1000)} /*card {reader.uses}*/")
        else:
            repair(db, project)
            store.register_search(db)
        try:
            yield db
        except sqlite3.IntegrityError as error:
            if str(error) == STALE:
                raise stale() from error
            raise
        db.commit()
        if reader and stamp and reader.db is None:
            reader.db, reader.stamp = db, stamp
            db = None
    finally:
        if db is not None:
            db.close()


def repair(db, project):
    """Bring a catalogue to the shape that this version reads: made whole first, then each later step of its own."""
    from . import input_answers, label_order
    create(db, project)
    upgrade(db, lambda: input_answers.ready(db), lambda: input_answers.make(db))
    upgrade(db, lambda: label_order.ready(db), lambda: label_order.make(db))   # before any commit can add or rename a kind
    legacy_inputs.ensure_index(db, project)
    if project.get("task") == "detection":
        ensure_reviewed_boxes(db)


def counts_writes(db):
    return bool(db.execute("SELECT 1 FROM sqlite_master WHERE name='meta_revision' AND instr(sql,'photoLabels')").fetchone())


def has_pixels(db):
    return bool(db.execute("SELECT 1 FROM sqlite_master WHERE name='photo_pixels'").fetchone())


def repaired(db, project):
    from . import label_order
    return (complete(db) and counts_writes(db) and has_pixels(db) and legacy_inputs.indexed(db) and label_order.ready(db)
            and not (project.get("task") == "detection" and needs_recount(db)))


def needs_recount(db):
    return db.execute("""SELECT 1 FROM meta WHERE json_type(counts, '$.reviewedBoxesPerClass') IS NULL
                          AND json_type(counts, '$.boxesPerClass') = 'object'""").fetchone()


def ensure_reviewed_boxes(db):
    """Repair earlier imports that counted unreviewed boxes toward training."""
    from .detection import readiness_counts

    def recount():
        counts = json.loads(db.execute("SELECT counts FROM meta").fetchone()[0])
        reviewed = dict.fromkeys(counts["boxesPerClass"], 0)
        reviewed.update(db.execute("""
            SELECT json_extract(box.value, '$.cls'), count(*)
            FROM photos AS p, json_each(p.body, '$.boxes') AS box
            WHERE json_extract(p.body, '$.reviewed')
            GROUP BY json_extract(box.value, '$.cls')
        """))
        counts["reviewedBoxesPerClass"] = reviewed
        counts.update(readiness_counts(counts["reviewed"], reviewed))
        db.execute("UPDATE meta SET counts=?", (json.dumps(counts),))

    upgrade(db, lambda: not needs_recount(db), recount)


def insert_photos(db, photos):
    db.executemany(
        "INSERT INTO photos VALUES(?,?,?,?,?,?,?)",
        (
            (
                pid,
                p["added_at"],
                p["label"],
                p.get("split"),
                p.get("sha256"),
                p["file"].casefold(),
                json.dumps(p),
            )
            for pid, p in photos.items()
        ),
    )


def insert_jobs(db, jobs, project=None, meta=None, raw=None):
    """Write job rows. With a project, the misses their results show are appended to the record in the same commit."""
    raw = raw or {jid: json.dumps(j) for jid, j in jobs.items()}
    db.executemany(
        "INSERT INTO jobs VALUES(?,?,?,?)",
        (
            (
                jid,
                *_job_marks(j),
                raw[jid],
            )
            for jid, j in jobs.items()
        ),
    )
    if project is not None:
        from . import missed_evidence
        missed_evidence.scan(db, project, metadata(db)[0] if meta is None else meta, jobs, raw)


def replace(db, project, state, *, first=False):
    """Store a whole state. Only the rows of photos and jobs that are other ones than in the catalogue are written."""
    from . import input_answers, photo_rows
    photos = state["photos"]
    if isinstance(photos, photo_rows.Photos):
        photos.write(db)
        with photos.within(db):
            _replaced(db, project, state, first, project["task"] == "anomaly" and input_answers.regrouped(db, state))
        photos.written(state.get(REVISION) or 0)
        return
    photo_rows.replace(db, project, photos)
    _replaced(db, project, state, first, True)


def save(project, state):
    """The photos that a save of one label changed, and the settings. The jobs stay as they are."""
    with connection(project) as db:
        photos = state["photos"]
        photos.write(db)
        with photos.within(db):
            write_metadata(db, project, state)
        photos.written(state.get(REVISION) or 0)


def _replaced(db, project, state, first, regrouped):
    if project["task"] == "anomaly" and regrouped:
        from . import input_answers
        _write_parts(db, state)
        input_answers.parted(db, state)
    replace_jobs(db, state["jobs"], project, state)
    write_metadata(db, project, state, first=first)


def _write_parts(db, state):
    """The group of every photo. A photo that shares nothing is a group of its own, and only what changed is written."""
    from .anomaly import part_groups
    photos = state["photos"]
    together = photos.linked(state) if hasattr(photos, "linked") else photos
    first = {pid: group[0] for group in part_groups(together, state) for pid in group}
    there = dict(db.execute("SELECT id,gid FROM parts"))
    ids = [pid for pid, in db.execute("SELECT id FROM photos")]
    db.executemany("INSERT OR REPLACE INTO parts VALUES(?,?)",
                   [(pid, first.get(pid, pid)) for pid in ids if there.pop(pid, None) != first.get(pid, pid)])
    db.executemany("DELETE FROM parts WHERE id=?", ((pid,) for pid in there))


def replace_jobs(db, jobs, project, meta):
    """``insert_jobs`` for all of them. A job that is the same keeps its row, and its results are read as before."""
    raw = {jid: json.dumps(job) for jid, job in jobs.items()}
    there = dict(db.execute("SELECT id,body FROM jobs"))
    if [jid for jid in there if jid in jobs] != list(jobs)[:len(there)]:
        there = {}
        db.execute("DELETE FROM jobs")
    db.executemany("DELETE FROM jobs WHERE id=?", ((jid,) for jid in there if jid not in jobs))
    db.executemany("UPDATE jobs SET active=?,pending=?,body=? WHERE id=?",
                   ((*_job_marks(jobs[jid]), raw[jid], jid) for jid, body in there.items() if jid in jobs and body != raw[jid]))
    insert_jobs(db, {jid: job for jid, job in jobs.items() if jid not in there}, raw=raw)
    from . import missed_evidence
    missed_evidence.scan(db, project, meta, jobs, raw)


def _job_marks(job):
    return job.get("last_state") not in ("done", "stopped", "failed"), job["kind"] == "import" and not job.get("finalized")


def _label_names(state, counts):
    return {*state.get("labels", []), *(counts.get("labels") or {})}


def _stamp_labels(db, state, counts):
    """Count every creation, renaming and deletion of a label. The names alone are not enough: after three renamings
    two labels can have exchanged their names, and an answer about the names would then mean other photos."""
    row = db.execute("SELECT json_object('labels',json_extract(body,'$.labels'),'labelRevision',"
                     "coalesce(json_extract(body,'$.labelRevision'),0)),counts FROM meta").fetchone()
    if row is None:
        return
    before = json.loads(row[0])
    # The stored number is never lowered by a caller that writes an older copy of the state.
    number = max(before.get("labelRevision", 0), state.get("labelRevision", 0))
    before["labels"] = before["labels"] or []
    if _label_names(before, json.loads(row[1])) != _label_names(state, counts):
        number += 1
    if number:
        state["labelRevision"] = number


def write_metadata(db, project, state, *, first=False):
    """``first``: the catalogue of a project of an earlier version is made. Its good label is looked at by ``designation.migrate``."""
    from . import pass_holds
    from .routes import _counts

    held = None if first else pass_holds.before(project, db, state)
    if not first:
        # Every write of the photos passes here. One that takes the last photo from a good label which is in no list (a photo
        # folder that is read again) ends the role as well.
        from .label_requests import keep_all_found_misses
        store.end_missing_role(project, state, store.all_labels(state),
                               lambda: any(job.get("kind") == "training" for job in state["jobs"].values()),
                               before=lambda: keep_all_found_misses(project, state, db))
    review_claims.reconcile_label_claims(db, state, project["task"])
    from .label_requests import settle
    settle(db, state)
    if project["task"] in ("classification", "anomaly", "detection", "segmentation"):
        from . import input_answers
        input_answers.compare(project, state, db)
    counts = _counts(state, project)
    pass_holds.refuse(project, held, state, counts)
    bins = {}
    photos = state["photos"]
    counted = sorted((*own, n) for own, n in photos.sides().items() if all(own)) if hasattr(photos, "sides") else db.execute(
        "SELECT label,split,count(*) FROM photos WHERE label IS NOT NULL AND split IS NOT NULL GROUP BY label,split")
    for label, split, n in counted:
        if label and split:
            bins.setdefault(label, dict(train=0, val=0, test=0))[split] += n
    counts["_label_splits"] = bins
    from .label_order import keep; keep(db, state, counts)
    counts["_duplicates"] = len(duplicate_labels.copies(dict(state, photos=_linked(db, None, state, parts=False))))
    _stamp_labels(db, state, counts)
    meta = {k: v for k, v in state.items() if k not in ("photos", "jobs", "photoLabels")}
    state[REVISION] = next_revision(db, meta)
    body = json.dumps(meta)
    if not db.execute("UPDATE meta SET body=?,counts=? WHERE id=1", (body, json.dumps(counts))).rowcount:
        db.execute("INSERT INTO meta VALUES(1,?,?)", (body, json.dumps(counts)))


def metadata(db):
    raw, counts = db.execute("SELECT body,counts FROM meta").fetchone()
    from .access import DEFAULT_ROLE
    body = json.loads(raw)
    if not isinstance(body, dict):
        raise ValueError("the project's settings are no object")   # an empty list would read as settings without any entry
    state = store.State(body)
    if isinstance(state.get("reviewResults"), dict):
        state["reviewResults"] = review_claims.Answers(state["reviewResults"])
    file = next((row[2] for row in db.execute("PRAGMA database_list").fetchall() if row[1] == "main"), "")
    state.directory = getattr(db, "directory", None) or (Path(file).parent if file else None)
    review_claims.reconcile_label_claims(db, state)
    state.setdefault("teamDefaultRole", DEFAULT_ROLE)
    counts = json.loads(counts)
    # Derived on every read. The revision trigger drops it on settings-only writes.
    state["photoLabels"] = store.photo_labels(counts)
    return state, counts


def view_counts(db, project, counts):
    if project["task"] == "anomaly":
        counts["roleCounts"] = dict(good=0, defect=0, unlabeled=0)
        for label, count in db.execute("SELECT label, count(*) FROM photos GROUP BY label"):
            counts["roleCounts"][label or "unlabeled"] += count
    elif project["task"] == "segmentation":
        from . import segmentation

        # Older catalogues may have cached readiness for a reserved mask class.
        counts.update(segmentation.readiness(counts["reviewed"], counts["photosPerClass"]))
        if "roleCounts" not in counts:
            counts["roleCounts"] = segmentation_roles(db)
    return counts


def segmentation_roles(db):
    rows = db.execute("""SELECT CASE WHEN NOT json_extract(body, '$.reviewed') THEN 'unreviewed'
        WHEN EXISTS (SELECT 1 FROM json_each(body, '$.defectPixels')) THEN 'defect'
        ELSE 'good' END, count(*) FROM photos GROUP BY 1""")
    return dict(dict(good=0, defect=0, unreviewed=0), **dict(rows))


def records(db, table, where=""):
    payload = "json_set(body,'$.split',split)" if table == "photos" else "body"
    rows = {
        pid: json.loads(body)
        for pid, body in db.execute(f"SELECT id,{payload} FROM {table} {where}")
    }
    if table == "jobs":
        for jid, entry in rows.items():
            read_form.as_recorded(jid, entry)
    return rows


def finished_trainings(db):
    """What the settings revision reads of the jobs, without loading their results (counts are read often)."""
    return {jid: dict(kind="training", last_state="done") for jid, in db.execute(
        "SELECT id FROM jobs WHERE json_extract(body,'$.kind')='training' AND json_extract(body,'$.last_state')='done'")}


def page(project, cursor, limit, label, split, duplicate, role=None, *, actor=None, where=(), order="added"):
    """One page of photo views. `where` adds (SQL condition on alias p, arguments) pairs (see photo_tags)."""
    from .access import can_delete_photo, role as access_role
    from .routes import _photo_view
    from .detection import duplicate_split_warning

    with store.project_lock(project), connection(project) as db:
        state, counts = metadata(db)
        if state.get("partitionsPending"):
            finish_partitions(db, project, state)
            _, counts = metadata(db)
        counts.pop("_label_splits", None)
        filters, args = [clause for clause, _ in where], [a for _, values in where for a in values]
        for column, value in (("label", label), ("split", split)):
            if column == "label" and project["task"] == "segmentation" and value is not None:
                if value:
                    filters.append("EXISTS (SELECT 1 FROM json_each(p.body,'$.defectPixels') d WHERE d.key=?)")
                    args.append(value)
                else:
                    filters.append("NOT EXISTS (SELECT 1 FROM json_each(p.body,'$.defectPixels'))")
            elif (
                column == "label"
                and project["task"] == "detection"
                and value is not None
            ):
                if value:
                    filters.append(
                        "EXISTS (SELECT 1 FROM json_each(p.body,'$.boxes') b WHERE json_extract(b.value,'$.cls')=?)"
                    )
                    args.append(value)
                else:
                    filters.append("json_array_length(p.body,'$.boxes')=0")
            elif value is not None:
                filters.append(column + " IS ?")
                args.append(None if value == "" else value)
        if role is not None:
            if project["task"] == "anomaly" and role in ("good", "defect", "unlabeled"):
                filters.append("label IS ?")
                args.append(None if role == "unlabeled" else role)
            elif project["task"] == "segmentation" and role in ("good", "defect", "unreviewed"):
                filters.append("json_extract(p.body,'$.reviewed') = ?")
                args.append(int(role != "unreviewed"))
                if role != "unreviewed":
                    exists = "EXISTS (SELECT 1 FROM json_each(p.body,'$.defectPixels'))"
                    filters.append(exists if role == "defect" else "NOT " + exists)
            else:
                raise store.ApiV2Error(422, "invalid_role", "사진 역할을 확인하십시오.")
        if duplicate is not None:
            # Review and removal must agree even for a copy saved in another format.
            from .routes import _duplicates
            indexed = _linked(db, None, state, parts=False)
            duplicates = _duplicates(dict(state, photos=indexed))
            counts["_duplicates"] = len(duplicates)
            filters.append("id " + ("IN" if duplicate else "NOT IN") + " (SELECT value FROM json_each(?))")
            args.append(json.dumps(list(duplicates)))
        by_name = order == "name"
        if by_name:
            # The original filename (case-folded) is already kept up to date on every catalogue write.
            # Use the same index for initial loads and subsequent editor pages, including old projects.
            db.execute("CREATE INDEX IF NOT EXISTS photo_name_order ON photos(filename,id)")
        offset = 0
        if cursor:
            try:
                if by_name and cursor.startswith("name:"):
                    # Keep filenames out of URLs. A deleted anchor invalidates the page, never silently restarts it.
                    pid = cursor[5:]
                    if not store.PHOTO_ID.fullmatch(pid):
                        raise ValueError
                    anchor = db.execute("SELECT filename FROM photos WHERE id=?", (pid,)).fetchone()
                    if not anchor:
                        raise ValueError
                    filters.append("(filename,id)>(?,?)")
                    args.extend([anchor[0], pid])
                elif not by_name and cursor.startswith("p_"):
                    pid, added = cursor.split("~")
                    if not store.PHOTO_ID.fullmatch(pid):
                        raise ValueError
                    filters.append("(added,id)>(?,?)")
                    args.extend([float.fromhex(added), pid])
                else:
                    offset = int(cursor)
                    if not 0 <= offset < 2**63:
                        raise ValueError
            except (ValueError, OverflowError):
                raise store.ApiV2Error(
                    422, "invalid_request", "cursor가 올바르지 않습니다."
                ) from None
        where = " WHERE " + " AND ".join(filters) if filters else ""
        rows = db.execute(
            "SELECT id,json_set(body,'$.split',split) FROM photos p"
            + where
            + (" ORDER BY filename,id" if by_name else " ORDER BY added,id")
            + " LIMIT ? OFFSET ?",
            (*args, limit + 1, offset),
        ).fetchall()
        photos = {pid: json.loads(body) for pid, body in rows[:limit]}
        if duplicate is None:
            from .routes import _duplicates
            duplicates = _duplicates(dict(state, photos=_linked(db, photos, state, parts=False))) if counts["_duplicates"] else {}
        reviews = {}
        if duplicate and project["task"] in ("classification", "anomaly"):
            from .photo_duplicates import review_page
            reviews = review_page(db, state, photos, duplicates)
        items = []
        for pid, photo in photos.items():
            view = _photo_view(project, {"photos": photos}, pid, duplicates)
            if pid in reviews:
                view["duplicateOriginal"] = reviews[pid]
            if project["task"] == "detection" and duplicate_split_warning(db, pid, photo):
                view["warnings"].append(dict(code="duplicate_across_splits"))
            items.append(dict(
                view,
                canDelete=can_delete_photo(state, actor, photo),
                previewUrl=f"/api/v2/projects/{project['id']}/photos/{pid}/preview",
                originalUrl=(None if access_role(state, actor) == "viewer" else
                             f"/api/v2/projects/{project['id']}/photos/{pid}/original"),
                width=photo.get("width"),
                height=photo.get("height"),
            ))
        if state.get("fieldCandidates"):
            from .field_learning import annotate_pending
            annotate_pending(project, state, items, photos)
        next_cursor = None
        if len(rows) > limit:
            last = rows[limit - 1][0]
            next_cursor = "name:" + last if by_name else last + "~" + float(photos[last]["added_at"]).hex()
        return dict(
            items=items,
            nextCursor=next_cursor,
            duplicateCount=counts.pop("_duplicates"),
            counts=view_counts(db, project, counts),
        )


def _record(db, state, photos):
    """The split record of ``splits.record`` without loading every job."""
    from . import splits

    jobs = {} if state.get("frozenTrainingSplits") else {
        jid: dict(kind="training", inputReference=reference) for jid, reference in db.execute(
            "SELECT id,json_extract(body,'$.inputReference') FROM jobs WHERE json_extract(body,'$.kind')='training'")}
    return splits.record(dict(state, photos=photos, jobs=jobs))


def _repeated(db, column):
    # Selecting the JSON expression directly with GROUP BY makes SQLite fetch every photo body.
    # Keep the grouping inside the index, then read one row per repeated value.
    rows = db.execute(f"""SELECT {column} FROM photos WHERE rowid IN
                          (SELECT min(rowid) FROM photos GROUP BY {column} HAVING count(*) > 1)""")
    return {v for v, in rows if v}


def _linked(db, photos, state, *, parts=True):
    """Imports need parts too. Lists need just picture groups, seeded by one page or all repeated identities."""
    upright = (state.get(duplicate_labels.UPRIGHT) or {}).get("hashes") or {}
    if photos is None:
        # An old hash can be unique in the index yet equal to another picture when turned upright.
        digests = _repeated(db, "digest") | upright.keys()
        pictures = _repeated(db, PIXELS) | set(upright.values())
    else:
        digests = {p["sha256"] for p in photos.values() if p.get("sha256")}
        pictures = {pixel for p in photos.values() if (pixel := duplicate_labels.picture(state, p))}
    found = {}
    if parts:
        keys = {p["groupKey"] for p in photos.values() if p.get("groupKey")}
        digests.update(digest for digest, pixel in upright.items() if pixel in pictures)
        for column, values in (("digest", digests), (PIXELS, pictures), ("json_extract(body,'$.groupKey')", keys)):
            if not values:
                continue
            for pid, label, split, digest, pixels, key, added in db.execute(
                f"""SELECT id,label,split,digest,{PIXELS},json_extract(body,'$.groupKey'),added
                    FROM photos WHERE {column} IN (SELECT value FROM json_each(?))""", (json.dumps(list(values)),)):
                found[pid] = dict(label=label, split=split, sha256=digest, pixelSha256=pixels, groupKey=key, added_at=added)
        return found

    # A row without pixels can lead by bytes to one with pixels, then to an older file.
    seen_files, seen_pixels = set(), set()
    while digests or pictures:
        digests.update(d for d, pixel in upright.items() if pixel in pictures and d not in seen_files)
        seen_files.update(digests)
        seen_pixels.update(pictures)
        pending = (("digest", digests), (PIXELS, pictures))
        digests, pictures = set(), set()
        for column, values in pending:
            if not values:
                continue
            for pid, digest, pixel, added in db.execute(
                    f"SELECT id,digest,{PIXELS},added FROM photos WHERE {column} IN (SELECT value FROM json_each(?))",
                    (json.dumps(list(values)),)):
                if pid in found:
                    continue
                row = found[pid] = dict(sha256=digest, pixelSha256=pixel, added_at=added)
                if photos is None:  # All repeated identities are already in the two index results.
                    continue
                if digest and digest not in seen_files:
                    digests.add(digest)
                if (picture := duplicate_labels.picture(state, row)) and picture not in seen_pixels:
                    pictures.add(picture)
    return found


def append(db, project, state, counts):
    """Commit new photo rows and their job receipt in one transaction."""
    from . import detection, splits

    photos = state.pop("photos")
    jobs = state.pop("jobs")
    totals = counts.pop("_label_splits", {})
    is_classification = project["task"] == "classification"
    labeled = sum(bool(p["label"]) for p in photos.values())
    db.execute("CREATE INDEX IF NOT EXISTS photo_part_keys ON photos(json_extract(body,'$.groupKey'))")
    linked = _linked(db, photos, state)
    known = {p["sha256"] for p in linked.values()}
    pictures = {duplicate_labels.picture(state, p) for p in linked.values()}
    for photo in photos.values():
        pixel = duplicate_labels.picture(state, photo)
        counts["_duplicates"] += int(photo["sha256"] in known or bool(pixel and pixel in pictures))
        known.add(photo["sha256"])
        pictures.add(pixel)
    if is_classification:
        everything = {**linked, **photos}
        kept = _record(db, state, linked)
        fresh, groups = {}, []
        for ids in splits.part_groups(everything, state):
            # Even an original that lost its label still has its training record.
            sides = [(p["sha256"] not in kept, p["added_at"], pid, side) for pid in ids
                     if (p := linked.get(pid)) and (side := kept.get(p["sha256"]) or p["split"])]
            mine = [pid for pid in ids if pid in photos]
            side = min(sides)[-1] if sides else None
            fresh.update({pid: dict(photos[pid], split=side) for pid in mine})
            groups.append(mine)
        total = counts.get("total", 0) - counts.get("unlabeled", 0) + labeled
        custom = splits.chosen("classification", state, total=total)
        # A saved seed orders all the new batches together. Finish that draw once when the catalogue
        # is next read, as for anomaly projects. Recorded files already have their final side.
        if custom and any(digest not in kept for digest, in db.execute("SELECT digest FROM photos")):
            state["partitionsPending"] = True
        assigned = splits.assign("classification", fresh, kept, sticky=True,
                                 groups=groups, placed=totals, total=total, **(custom or dict(seed=store.SPLIT_SEED)))
        # Keep existing number keys. Folders first seen together used to be appended in name order,
        # independently of the order of the photos in the upload or the split draw.
        for label in sorted({p["label"] for p in photos.values() if p["label"]}):
            counts["labels"].setdefault(label, 0)
        for pid, photo in photos.items():
            label = photo["label"]
            if not label:
                counts["unlabeled"] += 1
                continue
            split = photo["split"] = assigned[pid]
            totals.setdefault(label, dict(train=0, val=0, test=0))[split] += 1
            counts[split] += 1
            counts["labels"][label] += 1
    counts["total"] += len(photos)
    counts["_label_splits"] = totals
    if project["task"] == "segmentation":
        from . import segmentation
        increment = segmentation.counts(dict(photos=photos,labels=state.get("labels",[])))
        for cls,n in increment["photosPerClass"].items():
            counts["photosPerClass"][cls] = counts["photosPerClass"].get(cls,0)+n
        counts["reviewed"] += increment["reviewed"]
        roles = counts.get("roleCounts") or segmentation_roles(db)
        counts["roleCounts"] = {k: roles[k] + n for k, n in increment["roleCounts"].items()}
        counts.update(segmentation.readiness(counts["reviewed"],counts["photosPerClass"]))
    if project["task"] == "detection":
        increment = detection.counts(
            dict(photos=photos, labels=state.get("labels", []))
        )
        for field in ("boxesPerClass", "reviewedBoxesPerClass"):
            for cls, n in increment[field].items():
                counts[field][cls] = counts[field].get(cls, 0) + n
        counts["reviewed"] += increment["reviewed"]
        counts.update(
            detection.readiness_counts(counts["reviewed"], counts["reviewedBoxesPerClass"])
        )
    if project["task"] == "anomaly":
        state["partitionsPending"] = True
        for ids in splits.part_groups({**linked, **photos}, state):
            mine = [pid for pid in ids if pid in photos]
            if not mine:
                continue
            gids = sorted({db.execute("SELECT gid FROM parts WHERE id=?", (pid,)).fetchone()[0]
                           for pid in ids if pid in linked})
            gid = gids[0] if gids else mine[0]
            for other in gids[1:]:  # the new photo shows that two groups are one part
                db.execute("UPDATE parts SET gid=? WHERE gid=?", (gid, other))
            db.executemany("INSERT INTO parts VALUES(?,?)", ((pid, gid) for pid in mine))
    insert_photos(db, photos)
    from .photo_tags import record_capture
    record_capture(db, project, photos)
    insert_jobs(db, jobs)
    _stamp_labels(db, state, counts)
    db.execute(
        "UPDATE meta SET body=?,counts=?", (json.dumps({k: v for k, v in state.items() if k != "photoLabels"}), json.dumps(counts))
    )


def _finish_classification(db, state):
    from . import splits

    photos = records(db, "photos")
    custom = splits.chosen("classification", dict(state, photos=photos))
    _, counts = metadata(db)
    if custom:
        assigned = splits.assign("classification", photos, _record(db, state, photos), state=state, **custom)
        moves = [(side, pid) for pid, side in assigned.items() if side != photos[pid]["split"]]
        db.executemany("UPDATE photos SET split=? WHERE id=?", moves)
        for side, pid in moves:
            previous = photos[pid]["split"]
            bins = counts["_label_splits"].setdefault(photos[pid]["label"], dict.fromkeys(splits.SPLITS, 0))
            if previous:
                counts[previous] -= 1
                bins[previous] -= 1
            counts[side] += 1
            bins[side] += 1
    return counts


def _finish_anomaly(db, state):
    from . import anomaly, splits

    photos, groups = {}, {}
    for gid, pid, label, digest, split in db.execute(
            """SELECT gid,id,label,digest,split FROM parts JOIN photos USING(id)
               WHERE label IN ('good','defect') ORDER BY id"""):
        photos[pid] = dict(label=label, sha256=digest, split=split)
        groups.setdefault(gid, []).append(pid)
    assigned = splits.assign("anomaly", photos, _record(db, state, photos),
                             groups=list(groups.values()), **(splits.chosen("anomaly", state, total=len(photos)) or {}))
    db.executemany("UPDATE photos SET split=? WHERE id=?",
                   ((split, pid) for pid, split in assigned.items() if split != photos[pid]["split"]))
    train = sum(split == "train" for split in assigned.values())
    held = sum(split == "val" and photos[pid]["label"] == "good" for pid, split in assigned.items())
    defects = sum(p["label"] == "defect" for p in photos.values())
    _, counts = metadata(db)
    counts.update(anomaly.readiness_counts(counts["total"], train, held, defects))
    return counts


def finish_partitions(db, project, state):
    if state.pop("partitionsPending", False):
        counts = _finish_classification(db, state) if project["task"] == "classification" else _finish_anomaly(db, state)
        next_revision(db, state)
        db.execute(
            "UPDATE meta SET body=?,counts=?", (json.dumps({k: v for k, v in state.items() if k != "photoLabels"}), json.dumps(counts))
        )


def upload_name(db, folder, label, name, taken):
    """Allocate a case-insensitive name without walking older collisions for each upload."""
    import os

    def occupied(candidate):
        folded = candidate.casefold()
        return (
            folded in taken
            or (folder / candidate).exists()
            or db.execute(
                "SELECT 1 FROM photos WHERE label IS ? AND filename=?", (label, folded)
            ).fetchone()
            is not None
        )

    if not occupied(name):
        taken.add(name.casefold())
        return name
    db.execute(
        "CREATE TABLE IF NOT EXISTS suffixes(folder, name, next, PRIMARY KEY(folder,name))"
    )
    key = (str(folder.name), name.casefold())
    row = db.execute(
        "SELECT next FROM suffixes WHERE folder=? AND name=?", key
    ).fetchone()
    index = row[0] if row else 2
    stem, ext = os.path.splitext(name)
    while occupied(candidate := f"{stem}-{index}{ext}"):
        index += 1
    db.execute("INSERT OR REPLACE INTO suffixes VALUES(?,?,?)", (*key, index + 1))
    taken.add(candidate.casefold())
    return candidate


def publish_splits(project, photos, previous):
    """Apply changed assignments to unchanged live rows without replaying a frozen catalog."""
    from itertools import batched

    changes = ((pid,p) for pid,p in photos.items() if previous[pid] != p.get("split"))
    for batch in batched(changes,128):
        with store.project_lock(project), connection(project) as db:
            _, counts = metadata(db)
            for pid,p in batch:
                old, new = previous[pid], p.get("split")
                changed = db.execute("""UPDATE photos SET split=? WHERE id=? AND split IS ?
                    AND digest=? AND label IS ? AND coalesce(json_extract(body,'$.revision'),0)=?""",
                    (new,pid,old,p["sha256"],p.get("label"),p.get("revision",0))).rowcount
                if changed:
                    for key,delta in ((old,-1),(new,1)):
                        if key in counts:
                            counts[key] += delta
                        bins = counts.get("_label_splits",{}).get(p.get("label"),{})
                        if key in bins:
                            bins[key] += delta
            db.execute("UPDATE meta SET counts=?", (json.dumps(counts),))
