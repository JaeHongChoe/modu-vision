"""What leaves the system is asked once more at its end.

An answer is one moment, its start. A page on the screen shows that moment and the next reading shows a change. A file
goes on without the system: a stored report, a file that is downloaded. So its passes are asked about while it is
written, and when it is complete it is asked ONCE whether anything that decides a pass changed since
(``Moment.holds``): one comparison for the file, never one for a row. If something did, the file is not handed out. It
is written again, ``TRIES`` times in all, and then the answer is a named refusal.

What decides a pass is asked of ``pass_stops`` itself (``Stops.asked_again``), so a condition that is added there is
compared here without a change."""
from __future__ import annotations

import functools
import json
import sqlite3
import tempfile
from contextlib import closing, contextmanager

from . import store
from .errors import ApiV2Error

TRIES = 3
BLOCK = 1024 * 1024
MESSAGE = "파일을 작성하는 동안 판정이나 모델 파일이 계속 바뀌어 내려받지 못했습니다. 진행 중인 판정이 끝난 뒤 다시 내려받으십시오."


class Changed(Exception):
    """Something that decides a pass changed while the file was written. The file is not handed out."""


def complete(build):
    """For a call that answers with a file: a file that was overtaken is written again, and then refused by name."""
    @functools.wraps(build)
    def written(*args, **kwargs):
        for _ in range(TRIES):
            try:
                return build(*args, **kwargs)
            except Changed:
                continue
        raise ApiV2Error(409, "changed_while_written", MESSAGE)

    return written


def spooled(project, chunks):
    """The complete file as ``(blocks, size)``. It lies in the data folder without a name, so nothing of it is left
    behind however the call or the process ends, and no byte is sent before ``chunks`` ended without ``Changed``."""
    from .lifecycle import check_space

    directory = store.v2_dir(project)
    check_space(directory)
    file = tempfile.TemporaryFile(dir=directory)
    try:
        checked = 0
        for chunk in chunks:
            file.write(chunk)
            if file.tell() - checked > BLOCK:
                checked = file.tell()
                check_space(directory)
        size = file.tell()
        file.seek(0)
    except BaseException:
        file.close()
        raise

    def blocks():
        with file:
            while block := file.read(BLOCK):
                yield block

    return blocks(), size


def _settings(state):
    """The project's settings without what people do in it all the time and no pass depends on (``WORK``)."""
    from .notice_follow import WORK

    return {key: value for key, value in state.items() if key not in WORK and key != "jobs"}


def _answers(state, ours):
    """The second persons' answers on the records of this file (``second/<kind>/<record>/<revision>``)."""
    results = (state or {}).get("reviewResults") or {}
    if not isinstance(results, dict):
        return results
    return {key: value for key, value in results.items() if len(part := key.split("/")) > 2 and ours(part[2])}


class Moment:
    """What the passes of one file rest on, as it was when the file was begun.

    ``run``: the file is about one inspection, and ``read`` the connection it is written from. The read transaction of
    that connection begins after the moment and ends in ``holds``, because no thread opens a second connection to a
    database file while it holds a read transaction on it: a writer that waits for the first keeps the second out, and
    all three wait until one gives up. So what the passes ask of the inspection's own file is asked here, before.
    ``live``: that inspection still goes on, so new photos are no difference. Without ``run`` the file is about
    records of the ledger, which are read through the moment (``of_records``) and by nobody before it. ``checks``:
    the settings the second persons' answers were taken from, where they were read after the moment."""

    def __init__(self, project, ledger, *, run=None, read=None, live=False):
        from . import pass_stops

        self.project, self.ledger, self.run, self.live, self.records = project, ledger, run, live, {}
        self.version = self._version()
        self.top = self._top()
        self.disputes = self._disputes()
        self.state = store.metadata(project)[0]
        self.checks = self.state
        self.stops = pass_stops.Stops(project, self.state, ledger)
        self.read = read
        if run is not None:
            self.inspection = self._inspection(read)
            self.stops.ask_inspection(run)
            self.ours = lambda record: record.startswith(run + "-")
        else:
            self.ours = lambda record: record in self.records

    def of_records(self, read, limit):
        """The records this file is about: ``read(ledger)`` gives ``[(record, its text)]``, the first ``limit`` of which
        the file will hold. They are read here, after the version of the ledger that they are compared with."""
        found = read(self.ledger)
        if self.ledger.in_transaction:
            self.ledger.commit()
        self.records = {record["decisionId"]: text for record, text in found[:limit]}
        return [record for record, _ in found]

    def _version(self):
        return self.ledger.execute("pragma mes.data_version").fetchone()[0]

    def _top(self):
        row = self.ledger.execute("select next from mes.carry_index where id=1").fetchone()
        return row[0] if row else 0

    def _disputes(self):
        return {row[0] for row in self.ledger.execute("""select p.pixels from mes.photo_disputes d
            join mes.photo_decisions p on p.run=d.run and p.pid=d.pid where p.pixels is not null""")}

    def _inspection(self, db):
        """Every write to a judged photo replaces the mark. A running inspection writes each new photo, so there only
        what people did counts: it is in the journal of the inspection."""
        tables = {row[0] for row in db.execute("select name from main.sqlite_master where type='table'")}
        journal = db.execute("select count(*),max(rowid) from decisions").fetchone() if "decisions" in tables else None
        marked = "change_mark" in tables and not self.live
        mark = db.execute("select mark from change_mark").fetchone() if marked else None
        return journal and tuple(journal), mark and tuple(mark)

    def holds(self):
        """Is everything that decides a pass of this file still as it was when the file was begun?"""
        from . import review_claims

        if self.read is not None:
            self.read.commit()   # every row is written: the reader of the file ends before anything is opened again
        state = store.metadata(self.project)[0]
        if _settings(state) != _settings(self.state) or _answers(state, self.ours) != _answers(self.checks, self.ours):
            return False
        if review_claims.percent(state) != review_claims.percent(self.checks):
            return False
        if self.run is not None:
            path = store.v2_dir(self.project) / "inspections" / self.run / "run.sqlite"
            with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=30)) as db:
                if self._inspection(db) != self.inspection:
                    return False
        if not self.stops.asked_again(state, self.ledger):
            return False
        return self._version() == self.version or not self._words()

    def _words(self):
        """The ledger was written to. Is it about a record of this file, or did a person say something since about a
        picture that this file passes? Whatever it was: the passes are asked again then."""
        if self.records and self.records != dict(self.ledger.execute(
                "select id,body from mes.decisions where id in (select value from json_each(?))",
                (json.dumps(list(self.records)),))):
            return True
        pictures, names = self.stops.pictures, self.stops.names
        if not pictures and not names:
            return False
        run = self.run
        said = self.ledger.execute("""select pixels,name from mes.photo_decisions where seq>? and run is not ?
            union all select pixels,null from mes.line_words where seq>? and word is not null""",
                                   (self.top, run, self.top))
        return any(pixels in pictures or name is not None and name in names for pixels, name in said) or bool(
            (self._disputes() - self.disputes) & pictures)


@contextmanager
def moment(project, **about):
    """The comparison of a file, with the ledger open beside it. Nothing is locked while the file is written."""
    from . import decision_records

    with decision_records.reading(store.v2_dir(project)) as ledger:
        if ledger.in_transaction:
            ledger.commit()
        yield Moment(project, ledger, **about)
