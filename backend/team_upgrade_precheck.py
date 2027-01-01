"""Inspect old catalogue records without modifying the source installation."""

import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import sys
import tempfile
import unicodedata


# Operating-system trees: an allowed folder may be neither inside one nor contain one (that refuses "/" and "/var").
SYSTEM_TREES = tuple(Path(item) for item in (
    "/proc", "/sys", "/dev", "/etc", "/boot", "/bin", "/sbin", "/lib", "/lib32", "/lib64", "/libx32", "/usr",
    "/run", "/var/run", "/var/lib", "/var/log", "/var/cache", "/var/spool", "/var/mail", "/root", "/snap",
    "/lost+found"))
# Shared top-level folders hold unrelated data: allow a folder inside them, not the folder itself.
TOO_BROAD = frozenset(Path(item) for item in ("/home", "/tmp", "/var", "/var/tmp", "/mnt", "/media", "/opt", "/srv"))


def shown_name(name, *, quote=False):
    """Keep Unicode spacing and joined characters, but no terminal controls or extra lines."""
    if quote and not one_line(name):
        return ascii(name)
    return re.sub(r"[\x00-\x1f\x7f-\x9f\u2028\u2029\ud800-\udfff]", "�", name)


def one_line(path):
    """A folder path without control characters or line breaks. Shared with the server's own check."""
    return not any(ord(ch) < 32 or 127 <= ord(ch) < 160 or ch in "\u2028\u2029" for ch in path)


def readable_review(text):
    """Shared with administration. This precheck must also run from stdin before the upgrade."""
    # Whitespace, format controls, combining marks and the blank Hangul and braille fillers
    # do not make a readable entry on their own. Keep ordinary accents and multi-script names.
    return isinstance(text, str) and any(
        unicodedata.category(ch)[0] in "LNPS" and ch not in "\u115f\u1160\u2800\u3164\uffa0" for ch in text
    )


def weight_approved(cache, digest):
    path = cache / f"{digest}.approval.json"
    try:
        receipt = json.loads(path.read_text(encoding="utf-8")) if path.is_file() and not path.is_symlink() else {}
        note = receipt.get("licenceNote")
        return receipt.get("sha256") == digest and readable_review(note)
    except (OSError, ValueError, AttributeError):
        return False


def records_unapproved_weights(project_dir, model_id, cache, *, metadata=None):
    if not re.fullmatch(r"[A-Za-z0-9_-]+", model_id):
        return True
    model = project_dir / "models" / model_id / "model_meta.json"
    if model.is_symlink() or model.parent.is_symlink() or metadata is None and not model.is_file():
        return True
    try:
        if metadata is None:  # The standalone upgrade check runs without the API.
            metadata = json.loads(model.read_text(encoding="utf-8"))
        digest = metadata.get("initialWeightsSha256")
        if not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest):
            return True
        return metadata.get("pretrained") is not True or not weight_approved(cache, digest)
    except (OSError, ValueError, TypeError, AttributeError):
        return True


def implicit_goodbad(state):
    """Only an old good/bad project still using the implicit, name-based rule."""
    return (state.get("variant") == "goodbad" and "explicit_roles" not in state
            and not state.get("normal_label") and not state.get("normalRevision")
            and not state.get("normalLabelCleared") and not state.get("normalLabelRequired"))


# What reading one damaged settings file or record can raise.
DAMAGED = (OSError, sqlite3.Error, ValueError, KeyError, TypeError, AttributeError)


def affected(data, cache, *, normal_checks=None, unread=None):
    """``unread``: gets the projects whose settings cannot be read. The upgrade goes on to the comparison, which stops
    for each of them and names it in its report; without the list the error is raised."""
    for directory in sorted((data / "projects").glob("*")):
        catalogue = directory / "v2" / "catalog.sqlite"
        legacy = directory / "v2" / "state.json"
        if any(p.is_symlink() for p in (directory, directory / "v2", catalogue, legacy)):
            continue
        if not legacy.is_file():
            continue
        manifest = directory / "project.json"
        if manifest.is_symlink() or manifest.exists() and not manifest.is_file():   # a pipe would be read for ever
            continue
        try:
            project = json.loads(manifest.read_text(encoding="utf-8"))
            if project["task"] not in ("detection", "segmentation") and not (
                    normal_checks is not None and project["task"] == "classification"):
                continue
            if catalogue.is_file():
                with sqlite3.connect(f"{catalogue.resolve().as_uri()}?mode=ro", uri=True) as db:
                    row = db.execute("select body from meta where id=1").fetchone()
                    state = json.loads(row[0]) if row else {}
            else:
                state = json.loads(legacy.read_text(encoding="utf-8"))
            normal, model = implicit_goodbad(state), state.get("activeModelId")
        except DAMAGED:
            if unread is None:
                raise
            unread.append(directory)
            continue
        if project["task"] == "classification":
            if normal:
                normal_checks.append(directory)
            continue
        if model and records_unapproved_weights(directory, model, cache):
            yield directory, model


def unsupported_copies(rows):
    """Inherited decisions that the people who decided the photo no longer all support.

    ``rows`` are the decided photos of every inspection in one project:
    ``run, pid, decision, pixels, source_run, source_pid, held, trial, sorting, disputed``. A row with
    ``source_run`` repeats a person's decision from that inspection; any other row is the person's own
    decision. No pass is carried (this release): a repeat of a pass is returned in any case
    (``carried_pass_ended``, the server: carried.end_carried_passes). A repeat of a reject stands only while its
    original still says the same and no other person's decision on the same pixels differs (a reject by anyone
    counts, and so does a decision a second person disagreed with: ``disputed``, with the disputed decision as
    ``decision``). A row without a decision only says that its inspection exists. The server applies the same
    rule to its ledger (carried.py).
    """
    own, by_pixels, runs = {}, {}, set()
    rows = list(rows)
    for row in rows:
        runs.add(row["run"])
        if row.get("held") or (row.get("source_run") and not row.get("disputed")) or row.get("decision") is None:
            continue
        own[row["run"], row["pid"]] = row
        if row.get("pixels"):
            by_pixels.setdefault(row["pixels"], []).append(row)
    stale = []
    for row in rows:
        if row.get("held") or row.get("disputed") or not row.get("source_run") or row.get("decision") is None:
            continue
        if not (row["decision"] == "NG" and not row.get("sorting")):
            stale.append((row["run"], row["pid"], "carried_pass_ended"))
            continue
        source = row["source_run"]
        same = by_pixels.get(row.get("pixels"), [])
        if source in runs:
            if row.get("source_pid") is not None:
                originals = [own[source, row["source_pid"]]] if (source, row["source_pid"]) in own else []
            else:
                # Earlier versions did not record the photo number. The same pixels identify it.
                originals = [o for o in same if o["run"] == source]
            originals = [o for o in originals if o["decision"] == row["decision"]]
            if not originals:
                stale.append((row["run"], row["pid"], "source_decision_changed"))
                continue
            if originals[0].get("disputed"):
                stale.append((row["run"], row["pid"], "conflicting_decisions"))
                continue
        reject = row["decision"] == "NG" and not row.get("sorting")
        for other in same:
            other_reject = other["decision"] == "NG" and not other.get("sorting")
            weighs = other_reject or bool(other.get("disputed") and not other.get("sorting"))
            peer = bool(other.get("trial")) == bool(row.get("trial")) and bool(other.get("sorting")) == bool(row.get("sorting"))
            if (weighs or peer) and (other.get("disputed") or (other["decision"], other_reject) != (row["decision"], reject)):
                stale.append((row["run"], row["pid"], "conflicting_decisions"))
                break
    return stale


def inspection_rows(project_dir, unread=None):
    """Decided photos of one project's inspections, read without changing the old installation. ``unread``: a set that
    gets the project when something of it could not be read; what is counted then is not all of it."""
    unread = set() if unread is None else unread
    deleted = set()
    catalogue = project_dir / "v2" / "catalog.sqlite"
    if catalogue.is_file() and not catalogue.is_symlink():
        try:
            with sqlite3.connect(f"{catalogue.resolve().as_uri()}?mode=ro", uri=True) as db:
                row = db.execute("select body from meta where id=1").fetchone()
                archives = (json.loads(row[0]) if row else {}).get("archivedInspections") or {}
                deleted = {run for run, entry in archives.items() if isinstance(entry, dict) and entry.get("deletedAt")}
        except DAMAGED:
            unread.add(project_dir)
            return
    folder = project_dir / "v2" / "inspections"
    if folder.is_symlink() or not folder.is_dir():
        return
    for root in sorted(folder.iterdir()):
        path = root / "run.sqlite"
        if (root.name.startswith(".") or root.name in deleted or root.is_symlink() or path.is_symlink()
                or not path.is_file()):
            continue
        try:
            with sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True) as db:
                tables = {name for name, in db.execute("select name from sqlite_master where type='table'")}
                if "photos" not in tables or "evidence" not in tables or "run" not in tables:
                    continue
                spec = json.loads(db.execute("select spec from run").fetchone()[0])
                # The inspection exists even when nothing in it is decided now (its only decision was
                # undone): a repeat of that decision elsewhere has lost its original.
                yield dict(run=root.name, pid=None, decision=None)
                for pid, decision, raw in db.execute("""select photos.id,decision,details from photos
                        join evidence on evidence.pid=photos.id
                        where decision is not null or json_extract(details,'$.disagreedRevision') is not null"""):
                    details = json.loads(raw)
                    disputed = False
                    if decision is None:
                        # Two people disagreed and nobody has decided since. What the first one said still weighs.
                        said = db.execute("select previous from decisions where pid=? and revision=?",
                                          (pid, details["disagreedRevision"])).fetchone() if "decisions" in tables else None
                        if not said or said[0] is None:
                            continue
                        decision, disputed = said[0], True
                    yield dict(run=root.name, pid=pid, decision=decision, pixels=details.get("pixels"),
                               source_run=None if disputed else details.get("sourceRun"),
                               source_pid=details.get("sourcePhotoId"), disputed=disputed,
                               held=not disputed and bool(details.get("needsReview") or details.get("inputIssue")
                                                          or details.get("modelInputIssue")),
                               trial=bool(spec.get("trial")), sorting=spec.get("mode") == "sorting")
        except DAMAGED:
            unread.add(project_dir)  # never guessed at
            continue


def inherited_to_review(data, unread=None):
    """Per project folder, how many inherited decisions the upgrade returns to review."""
    for directory in sorted((data / "projects").glob("*")):
        if directory.is_symlink() or (directory / "v2").is_symlink() or not (directory / "v2").is_dir():
            continue
        count = len(unsupported_copies(inspection_rows(directory, unread)))
        if count:
            yield directory, count


LINE_REPEAT = ("json_extract(body,'$.source')='api' and json_extract(body,'$.verdict')='합격' "
               "and json_extract(body,'$.carriedDecision.sourceRun') is not null "
               "and json_extract(body,'$.humanVerdict') is null")


LINE_UNLINKED = ("json_extract(body,'$.source')='api' and json_extract(body,'$.verdict')='합격' "
                 "and json_extract(body,'$.humanVerdict') is not null "
                 "and json_extract(body,'$.carriedDecision') is null "
                 "and json_extract(body,'$.initialCarriedDecision') is null "
                 "and json_extract(body,'$.sourceDecisionChanged') is null "
                 "and coalesce(json_extract(body,'$.initialReasons[0]'),json_extract(body,'$.initialReasons'))='operator_decision'")


def _unlinked(item):
    """The server: carried.unlinked_line."""
    return (isinstance(item, dict) and item.get("humanVerdict") is not None
            and not any(isinstance(entry, dict) and entry.get("act") for entry in item.get("overrideHistory") or []))


# One damaged row must not hide the others: SQLite stops at a text that is no JSON, Python at one that is no UTF-8.
# (The server: record_recovery. This file also runs from stdin, without the rest of the program.)
RECORDS = "(select id,case when json_valid(body) then body end as body from decisions)"


def _undecoded(raw):
    return raw.decode(errors="surrogateescape")


def _is_text(value):
    try:
        value.encode() if isinstance(value, str) else value.decode()
    except (UnicodeError, AttributeError):
        return False
    return True


def unreadable_records(project_dir):
    """How many stored decision records cannot be read. The counts below leave them out."""
    ledger = project_dir / "v2" / "line-decisions.sqlite"
    if ledger.is_symlink() or not ledger.is_file():
        return 0
    try:
        with sqlite3.connect(f"{ledger.resolve().as_uri()}?mode=ro", uri=True) as db:
            if not db.execute("select 1 from sqlite_master where type='table' and name='decisions'").fetchone():
                return 0
            db.create_function("is_text", 1, _is_text)
            return db.execute("""select count(*) from decisions where coalesce(case when json_valid(body)
                then json_type(body)='object' and is_text(cast(body as blob)) end,0)=0""").fetchone()[0]
    except sqlite3.Error:
        return 0  # the file itself: reported by the upgrade


def line_passes(project_dir, unread=None):
    """How many stored line passes the upgrade takes back, as ``(kept, withdrawn, unverified)``.

    No pass is carried (this release): every line record that is a pass only because it repeated a person's
    decision becomes a re-check, followed or not, and so does an earlier version's such pass that one person then
    confirmed (the server: carried.end_carried_passes). ``kept`` and ``unverified`` are therefore 0; the three
    numbers stay for the report's line."""
    ledger = project_dir / "v2" / "line-decisions.sqlite"
    if ledger.is_symlink() or not ledger.is_file():
        return 0, 0, 0
    try:
        with sqlite3.connect(f"{ledger.resolve().as_uri()}?mode=ro", uri=True) as db:
            db.text_factory = _undecoded
            tables = {name for name, in db.execute("select name from sqlite_master where type='table'")}
            if "decisions" not in tables:
                return 0, 0, 0
            found = set()
            if "line_copies" in tables:
                found |= {identifier for identifier, decision in db.execute(
                    "select id,decision from line_copies where state in ('carried','decided')") if decision != "NG"}
            found |= {identifier for identifier, in db.execute(f"select id from {RECORDS} where {LINE_REPEAT}")}
            found |= {identifier for identifier, body in db.execute(f"select id,body from {RECORDS} where {LINE_UNLINKED}")
                      if _unlinked(json.loads(body))}
            withdrawn = 0
            for identifier in found:
                row = db.execute(f"select body from {RECORDS} where id=?", (identifier,)).fetchone() if _is_text(identifier) else None
                item = json.loads(row[0]) if row and row[0] and _is_text(row[0]) else {}
                withdrawn += bool(item.get("verdict") == "합격" and not item.get("sourceDecisionChanged"))
    except DAMAGED:
        if unread is not None:
            unread.add(project_dir)
        return 0, 0, 0  # never guessed at
    return 0, withdrawn, 0


def line_passes_to_review(data, unread=None):
    """Per project folder with such line passes, the three counts of ``line_passes``."""
    for directory in sorted((data / "projects").glob("*")):
        if directory.is_symlink() or (directory / "v2").is_symlink() or not (directory / "v2").is_dir():
            continue
        counts = line_passes(directory, unread)
        if any(counts):
            yield directory, counts


def single_person_line_passes(project_dir, unread=None):
    """How many stored line passes stand by one person's decision alone although the project's two-person
    confirmation selects them. The upgrade lists them for the administrator and leaves them as they are
    (the server applies the same rule: carried.single_line_passes)."""
    ledger = project_dir / "v2" / "line-decisions.sqlite"
    catalogue = project_dir / "v2" / "catalog.sqlite"
    if any(path.is_symlink() or not path.is_file() for path in (ledger, catalogue)):
        return 0
    try:
        with sqlite3.connect(f"{catalogue.resolve().as_uri()}?mode=ro", uri=True) as db:
            row = db.execute("select body from meta where id=1").fetchone()
            value = (json.loads(row[0]) if row else {}).get("secondCheckPercent", 0)
        # The check is off (0) or on for every pass; a stored value between is read as on (review_claims.percent).
        if type(value) is int and value == 0:
            return 0
        with sqlite3.connect(f"{ledger.resolve().as_uri()}?mode=ro", uri=True) as db:
            tables = {name for name, in db.execute("select name from sqlite_master where type='table'")}
            if "decisions" not in tables or "line_single_checked" in tables and db.execute(
                    "select 1 from line_single_checked where id=1").fetchone():
                return 0  # no records, or an installation that has listed them already
            count = 0
            db.text_factory = _undecoded
            for identifier, body in db.execute(f"""select id,body from {RECORDS}
                    where json_extract(body,'$.source')='api' and json_extract(body,'$.humanVerdict')='OK'
                    and json_extract(body,'$.verdict')='합격' and json_extract(body,'$.lineSecondCheck') is null"""):
                if not _is_text(body):
                    continue
                history = json.loads(body).get("overrideHistory") or []
                last = history[-1] if history and isinstance(history[-1], dict) else None
                if last is None or last.get("decision") != "OK":
                    continue
                count += 1
            return count
    except DAMAGED:
        if unread is not None:
            unread.add(project_dir)
        return 0  # never guessed at


# ------------------------------------------------------------------ what this release does not open

# This release answers no line, so it opens no installation that holds records of one, or data of a newer release
# (docs/rebuild/design-release-locks-2026-12-23.md, section 2). ``refusals`` only reads. ``UNKNOWN`` is what nobody can
# answer: this check before an update refuses it too. A start, a return and a restore do not (``line_records.refuse``): one
# damaged project never stops the others.
LEDGER_VERSION = 9   # the newest form of the ledger's index this release knows: ``carried.VERSION``
UNKNOWN, NEWER = "unknown", "newer"
LINE_NUMBER = re.compile(r"[0-9a-f]{32}")
LINE_ID = "length({0})=32 and {0} not glob '*[^0-9a-f]*'"      # a photo's record is named <inspection>-<photo>
PHOTO_ID = re.compile(r"[0-9a-f]{32}-(?:[1-9][0-9]{0,17}|skip-[0-9]{12,})")
# Every row of these is about a line record: the table and the column that holds the record's number (None: it has none).
LINE_TABLES = (("line_requests", "decision_id"), ("line_findings", "decision"), ("line_copies", "id"), ("line_words", "id"),
               ("line_single_passes", "id"), ("carry_lines", None))
# These hold records of photos too: a number of 32 characters is a line record's.
MIXED_TABLES = (("trend_facts", "id"), ("decision_revisions", "id"), ("field_checks", "check_id"), ("damaged_decisions", "id"),
                ("notice_told", "id"), ("notice_change_items", "id"), ("restored_records", "id"))
NOTICE_TABLES = ("outbox", "failed_alerts", "mail_outbox", "mail_failed")
NEWER_TABLES = ("earlier_lines", "earlier_line_requests", "unknown_records")
# Every body of a ledger is read once. A mark in the ledger then says that this question (its version) was asked of all of
# them and that none was a line's. Two triggers take the mark away with the first body that is not plainly a photo's: they
# lie in the file, so an earlier version that writes there takes it away too. ``line_records`` writes them.
# Another question about the bodies needs another number here.
QUESTION, QUESTION_TABLE = 1, "line_question"
_OF_A_PHOTO = """coalesce(case when json_valid(new.body) then json_type(new.body)='object'
    and json_extract(new.body,'$.source') in ('run','watch') and json_extract(new.body,'$.recordFormat') is null end,0)"""
QUESTION_TRIGGERS = {f"{QUESTION_TABLE}_{event.split()[0]}": (
    f"{QUESTION_TABLE}_{event.split()[0]} after {event} on decisions when not {_OF_A_PHOTO} "
    f"begin delete from {QUESTION_TABLE}; end") for event in ("insert", "update of id,body")}


def _store(path):
    """A connection that reads the store and writes nothing beside it. SQLite follows a link to a store, not one to its log."""
    logs = [path.with_name(path.name + end) for end in ("-wal", "-journal")]
    if any(log.is_symlink() for log in logs):
        raise OSError("a link stands in the place of a log")
    whole = not any(log.exists() and log.stat().st_size for log in logs)   # nothing is waiting beside the file
    return sqlite3.connect(f"{path.as_uri()}?mode=ro" + ("&immutable=1" if whole else ""), uri=True)


def _read(path, ask):
    """``ask`` of the store. Again when it cannot be read: the running service may have written meanwhile. A store with an
    unfinished change in its journal cannot be read in place without finishing it: a copy elsewhere is asked."""
    path = path.resolve()   # the logs lie beside the store itself
    for last in (False, True):
        db = _store(path)
        try:
            return ask(db)
        except sqlite3.Error:
            if last and not path.with_name(path.name + "-journal").exists():
                raise
        finally:
            db.close()
    with tempfile.TemporaryDirectory() as folder:
        copy = Path(folder) / path.name
        for end in ("", "-journal"):
            shutil.copyfile(path.with_name(path.name + end), copy.with_name(copy.name + end))
        db = sqlite3.connect(copy)
        try:
            return ask(db)
        finally:
            db.close()


def _tables(db):
    db.text_factory = _undecoded
    if db.execute("pragma schema_version").fetchone()[0] == 0:   # also the first look into the file: it must be a database
        return {}
    return {name: {row[1]: row[5] for row in db.execute(f"pragma table_info({name})")}   # its place in the primary key
            for name, in db.execute("select name from sqlite_master where type='table'")}


def asked_before(db):
    """Did this question read every body of the ledger already, and has nothing been written since that could answer it
    differently? The mark counts only with both triggers as they were made."""
    if not db.execute("select 1 from sqlite_master where type='table' and name=?", (QUESTION_TABLE,)).fetchone():
        return False
    made = dict(db.execute("select name,sql from sqlite_master where type='trigger' and tbl_name='decisions'"))
    return (all(made.get(name) == "CREATE TRIGGER " + text for name, text in QUESTION_TRIGGERS.items())
            and db.execute(f"select 1 from {QUESTION_TABLE} where version=?", (QUESTION,)).fetchone() is not None)


def _line_numbers(table, column, ordered):
    """The numbers of line records in a table that has as many rows as there are photos. In their order the photos of an
    inspection follow the bare number (``-`` comes before ``.``), so one look for each inspection finds every bare one."""
    if not ordered:
        return f"select {column} from {table} where {LINE_ID.format(column)}"
    return f"""with recursive first(id) as (select min({column}) from {table} union all
        select (select min({column}) from {table} where {column}>max(first.id,substr(first.id,1,32)||'.')) from first where id is not null)
        select id from first where {LINE_ID.format('id')}"""


def _line_records(db, found=None):
    """``(NEWER, UNKNOWN or None, the numbers of the line records the ledger holds)``. A table that cannot be read hides
    nothing of the others: ``found`` has theirs when the error is raised."""
    tables, found, unread, errors = _tables(db), set() if found is None else found, False, []

    def rows(statement):
        try:
            yield from db.execute(statement)
        except sqlite3.Error as error:
            errors.append(error)

    if any(True for name in NEWER_TABLES if name in tables for _ in rows(f"select 1 from {name} limit 1")):
        return NEWER, found
    if "carry_index" in tables:
        for version, in rows("select version from carry_index where id=1"):
            if type(version) is not int or version > LEDGER_VERSION:
                return NEWER, found
    if "decisions" in tables and not asked_before(db):
        for identifier, readable, form in rows("""
                select id, json is not null, json_extract(json,'$.recordFormat') is not null from (
                    select id, case when json_valid(body) then case when json_type(body)='object' then body end end as json
                    from decisions)
                where json is null or coalesce(json_extract(json,'$.source'),'') not in ('run','watch')
                   or json_extract(json,'$.recordFormat') is not null"""):
            number = identifier if isinstance(identifier, str) else ""
            if form:
                return NEWER, found
            if readable or LINE_NUMBER.fullmatch(number):
                found.add(identifier)
            elif not PHOTO_ID.fullmatch(number):
                unread = True   # neither the body nor the number says what it is
    for table, column in LINE_TABLES:
        if table in tables:
            found.update(name or None for name, in rows(f"select {column if column in tables[table] else 'null'} from {table}"))
    if "legacy_held" in tables:
        found.update(name for name, in rows("select id from legacy_held where kind='line'"))
    if "trend_line_reviews" in tables:
        known = "unreadable=0" if "unreadable" in tables["trend_line_reviews"] else "1"
        found.update(name for name, in rows(f"select id from trend_line_reviews where {known}"))
    for table, column in MIXED_TABLES:
        if table in tables:
            found.update(name for name, in rows(_line_numbers(table, column, tables[table].get(column) == 1)))
    for table in NOTICE_TABLES:
        if table in tables:   # one that cannot be read is no evidence of its own: the records were asked above
            found.update(name or None for name, in rows(f"""select json_extract(body,'$.decisionId') from (
                    select case when json_valid(body) then body end as body from {table})
                where json_extract(body,'$.source')='api' or json_extract(body,'$.type')='line_pass_withdrawn'"""))
    if errors:
        raise errors[0]
    return (UNKNOWN if unread else None), found


def _line_photos(db):
    tables = _tables(db)
    return {row[0] for table in ("uses", "named") if table in tables for row in db.execute(f"select id from {table}")}


def _there(path):
    """Links are followed, as the product follows them. What may not be looked at, or a link that leads nowhere, raises."""
    try:
        os.stat(path)
    except (FileNotFoundError, NotADirectoryError):
        if os.path.islink(path):
            raise
        return False
    return True


def project_refusal(folder):
    """What this release says of the project: ``NEWER``, the number of its line records, ``UNKNOWN`` or None. The files of
    its records are asked. That its ``project.json`` is damaged says nothing about a line."""
    found, unknown, home = set(), False, folder / "v2"

    def ledger(path):
        why, _ = _read(path, lambda db: _line_records(db, found))
        return why

    def photos(path):
        if _there(path / "index.sqlite"):
            found.update(_read(path / "index.sqlite", _line_photos))
        elif any(files for *_, files in os.walk(path, onerror=_raise)):
            return UNKNOWN   # photos of a line, and nothing that says of which records
        return None

    try:
        if not _there(folder) or not _there(home):
            return None
        os.listdir(home)
    except OSError:
        return UNKNOWN
    for name, ask in (("line-decisions.sqlite", ledger), ("line-originals", photos)):
        try:
            why = ask(home / name) if _there(home / name) else None
        except DAMAGED:
            why = UNKNOWN
        if why == NEWER:
            return NEWER
        unknown |= why == UNKNOWN
    if found:
        return max(1, len(found - {None}))
    return UNKNOWN if unknown else None


def _raise(error):
    raise error


def refusals(data, *, projects=None, ask=project_refusal):
    """``(name of the project's folder, UNKNOWN, NEWER or the number of its line records)``, for each of which there is
    something to say. Read it to the end before the first change of the data."""
    projects = Path(data) / "projects" if projects is None else Path(projects)
    try:
        if not _there(projects):
            return
        folders = sorted(projects.iterdir())
    except OSError:
        yield projects.name, UNKNOWN
        return
    for folder in folders:
        if (why := ask(folder)) is not None:
            yield folder.name, why


def refusal_lines(found):
    for name, why in found:
        said = {UNKNOWN: "판정 기록을 읽을 수 없어 라인 기록이 있는지 확인하지 못했습니다.",
                NEWER: "더 새로운 버전이 저장한 자료입니다."}.get(why, f"라인 기록 {why:,}건" if isinstance(why, int) else "")
        yield f"이 버전으로 올릴 수 없는 프로젝트 | {shown_name(name, quote=True)} | {said}"


STOPPED = ("라인 기록 때문에 업그레이드를 멈췄습니다. 이번 버전은 라인 연동을 제공하지 않으며, 라인 기록이 있는 설치를 열지 않습니다. "
           "대상 버전으로 전환하거나 자료를 변환하지 않았습니다. 지금 버전을 계속 사용하거나, 새 데이터 폴더에 이 버전을 따로 설치하십시오.")


# What this release changes for everybody who upgrades to it. This file runs by itself, taken from the target commit, so
# the text is that of the target whatever release is installed. The first sentence is ``release_gate``'s; empty once it
# opens automatic pass (backend/tests/test_release_lock_upgrade.py holds the two together). It refuses nothing.
RELEASE_NOTICES = ("이번 버전은 자동 합격을 열지 않습니다. 합격 후보는 사람이 확인합니다.",
                   "자동 합격을 사용하던 프로젝트에서는 사람이 확인할 사진이 늘어납니다.")


def service_setting(data, name):
    """The upgrade runs in a terminal. The service that starts afterwards reads its own environment file."""
    file = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "modu-team/env"
    try:
        lines = file.read_text(encoding="utf-8").splitlines()
    except (OSError, ValueError):
        lines = []
    values = dict(line.split("=", 1) for line in lines if "=" in line and not line.lstrip().startswith("#"))
    values = {key.strip(): value.strip("\"'") for key, value in values.items()}
    if values.get("MV_DATA") and Path(values["MV_DATA"]).resolve() == data.resolve():
        return values.get(name, "")
    return os.environ.get(name, "")


def refused_roots(data):
    """Fixed inspection folders the new version refuses to start with (inspection_folders.validate_startup)."""
    own = [path.resolve() for path in (data, Path.cwd(), *(Path.home() / name for name in (".ssh", ".config", ".gnupg")))]

    def overlaps(first, second):
        return first.is_relative_to(second) or second.is_relative_to(first)

    for value in filter(None, service_setting(data, "MODU_INSPECTION_ROOTS").split(os.pathsep)):
        path = Path(value)
        plain = value == value.strip() and path.is_absolute() and path.anchor == "/" and ".." not in path.parts
        if not plain or not one_line(value) or any(place in TOO_BROAD or any(overlaps(place, tree) for tree in (*SYSTEM_TREES, *own))
                            for place in (path, path.resolve())):
            yield value


def closed_registrations(data):
    """Registered folders outside every allowed folder. The new version keeps them and opens none of them."""
    file = data / "inspection-folders.sqlite"
    if file.is_symlink() or not file.is_file():
        return
    fixed = [Path(value) for value in service_setting(data, "MODU_INSPECTION_ROOTS").split(os.pathsep) if value]
    try:
        with sqlite3.connect(f"{file.resolve().as_uri()}?mode=ro", uri=True) as db:
            tables = {name for name, in db.execute("select name from sqlite_master where type='table'")}
            rows = db.execute("select name,input,output from folders order by name").fetchall() if "folders" in tables else []
            added = []
            if "roots" in tables:
                waiting = "pending" in {column[1] for column in db.execute("pragma table_info(roots)")}
                added = [Path(path) for path, in db.execute(
                    "select path from roots" + (" where pending=0" if waiting else ""))]
    except sqlite3.Error:
        return  # An unreadable registry is reported by the server itself, never guessed at here.
    allowed = fixed + [path for path in added if not any(other.is_relative_to(path) for other in fixed)]
    for name, *paths in rows:
        outside = [path for path in paths if path and not any(Path(path).is_relative_to(root) for root in allowed)]
        if outside:
            shown = ", ".join(shown_name(path, quote=True) for path in outside)
            yield f"{name} ({shown})"


def signing_certificate(data):
    """The certificate of an earlier deploy/self-signed-cert, which could sign for other sites: the upgrade replaces it.
    The same conditions as ``--signs-others`` there; a certificate that cannot be read is left to the installer."""
    try:
        from cryptography import x509
        certificate = x509.load_pem_x509_certificate((data / "tls/server.crt").read_bytes())
        names = certificate.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
        names = [str(name.value) for name in names if isinstance(name, (x509.DNSName, x509.IPAddress))]
        return (certificate.subject == certificate.issuer
                and certificate.extensions.get_extension_for_class(x509.BasicConstraints).value.ca
                and len(names) >= 3 and names[-2:] == ["localhost", "127.0.0.1"])
    except Exception:
        return False


if __name__ == "__main__":
    data = Path(sys.argv[1])
    if found := list(refusals(data)):   # before anything else is said: nothing of it would happen
        print(*refusal_lines(found), STOPPED, sep="\n", file=sys.stderr)
        sys.exit(3)
    if RELEASE_NOTICES and "--again" not in sys.argv[2:]:   # the upgrade runs this check twice
        print("업그레이드 뒤 달라지는 점:", *RELEASE_NOTICES, file=sys.stderr)
    for name in closed_registrations(data):
        print(f"업그레이드 후 열 수 없는 서버 폴더 | {shown_name(name)} | 등록할 수 있는 경로 밖에 있습니다. 업그레이드한 뒤 "
              "관리 → 서버 폴더에서 입력과 복사 경로를 각각 추가하십시오. 그 전에는 이 폴더로 검사할 수 없습니다.", file=sys.stderr)
    if signing_certificate(data):
        print("업그레이드 시 자체 서명 인증서 교체 예정 | 이전 판이 만든 인증서는 다른 사이트의 인증서에도 서명할 수 있습니다. "
              "새 인증서로 바뀌면 이 서버에 접속하는 PC와 라인 PC마다 새 인증서를 신뢰하도록 설치하고 이전 인증서를 "
              "제거해야 합니다. 라인 PC는 새 인증서를 받을 때까지 서버에 연결하지 못해 부품을 재검으로 보냅니다.",
              file=sys.stderr)
    if refused := list(refused_roots(data)):
        for value in refused:
            print(f"업그레이드 후 서비스를 시작할 수 없는 설정 | MODU_INSPECTION_ROOTS | {shown_name(value, quote=True)} | "
                  "운영체제 폴더, 여러 용도의 최상위 폴더, 제품의 데이터 폴더나 설치 폴더와 겹치는 경로와 제어 문자가 있는 "
                  "경로는 쓸 수 없습니다. 그 안의 검사용 폴더로 바꾸십시오.",
                  file=sys.stderr)
        sys.exit(3)
    cache = Path(os.environ.get("PRETRAINED_WEIGHTS_CACHE_DIR") or data / "state/getitune-weights")
    normal_checks, unsettled, unread = [], [], set()
    rows = list(affected(data, cache, normal_checks=normal_checks, unread=unsettled))
    for directory in normal_checks:
        print(f"업그레이드 시 양품 이름표 확인 예정 | {shown_name(directory.name)} | "
              "기존 이름에서 하나로 정해지면 기록합니다. 그 외에는 라인 검사를 중지하고 사진을 재검으로 보냅니다.",
              file=sys.stderr)
    for directory, count in inherited_to_review(data, unread):
        print(f"업그레이드 시 이어받은 판정 재검 예정 | {shown_name(directory.name)} | {count}장 | "
              "이번 판부터 합격은 이어받지 않습니다. 이어받은 합격과, 원래 검사에서 판정이 바뀌었거나 같은 사진의 판정이 "
              "서로 다른 이어받은 판정을 재검으로 되돌립니다.", file=sys.stderr)
    for directory, (tracked, withdrawn, unverified) in line_passes_to_review(data, unread):
        print(f"업그레이드 시 라인 합격 확인 예정 | {shown_name(directory.name)} | 사람의 판정을 이어받아 라인에 합격으로 답한 기록 "
              f"{tracked + withdrawn + unverified}건 | 그대로 유지 {tracked}건 | 이어받은 합격 종료로 재검 {withdrawn}건 | "
              f"원래 판정을 확인할 수 없어 재검 {unverified}건 | 재검으로 바뀐 기록은 합격으로 세지 않으며 "
              "운영 현황에 알립니다. 이미 보낸 답은 바꾸지 않습니다.", file=sys.stderr)
    for directory in sorted((data / "projects").glob("*")):
        if directory.is_symlink() or (directory / "v2").is_symlink() or not (directory / "v2").is_dir():
            continue
        if count := unreadable_records(directory):
            print(f"업그레이드 시 읽을 수 없는 결정 기록 확인 예정 | {shown_name(directory.name)} | {count}건 | 이 안내의 다른 건수에는 "
                  "포함하지 않았습니다. 업그레이드 뒤 처음 시작할 때 원문을 따로 보관하고, 검사 기록으로 다시 만들 수 없으면 "
                  "재검으로 둡니다.", file=sys.stderr)
        if count := single_person_line_passes(directory, unread):
            print(f"업그레이드 시 라인 합격 두 사람 확인 안내 예정 | {shown_name(directory.name)} | 두 사람 확인 대상인데 한 사람의 "
                  f"판정만으로 합격이 된 라인 기록 {count}건 | 기록은 바꾸지 않고 운영 현황에 목록과 건수를 알립니다.",
                  file=sys.stderr)
    for directory in unsettled:
        print(f"프로젝트 설정을 읽지 못해 확인하지 못함 | {shown_name(directory.name)}", file=sys.stderr)
    for directory in sorted(unread - {*unsettled}):
        print(f"기록을 읽지 못해 세지 못함 | {shown_name(directory.name)}", file=sys.stderr)
    for directory, model in rows:
        print(f"업그레이드 시 운영 모델 지정 해제 예정 | {shown_name(directory.name)} | {shown_name(model)}", file=sys.stderr)
    if rows and "--ack-pretrained-removal" not in sys.argv[2:]:
        print("지정 해제 대상을 확인한 뒤 --ack-pretrained-removal 옵션으로 다시 실행하십시오.", file=sys.stderr)
        sys.exit(3)
