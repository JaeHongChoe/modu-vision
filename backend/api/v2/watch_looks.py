"""The looks of a running watch into its folder, beside the judging.

A photo that lies complete in the folder is secured in the file of the intake (``watch_journal``) at the latest
``quietSeconds + 2 * (LOOK_SECONDS + the time of one look)`` after its last byte was written, whatever the judging does:
one look finds it, and the first look after its quiet time secures it. The worker looks itself while nothing waits;
a thread of its own does while a verdict, a lock, a copy folder or the load of a model takes longer. A paused watch does not
look. After a restore the first look into a folder belongs to the worker, because it is written into the ledger."""
from contextlib import ExitStack, closing, contextmanager
import contextvars
import logging
import os
import sqlite3
import threading
import time

from . import drift_watch, inspection_folders as registry, record_wait, restored_passes, routes, store, watch, watch_journal, \
    watch_progress
from .errors import ApiV2Error
from .inspection_writes import InspectionStopped

LOOK_SECONDS = 1.   # from the end of a look to the next one, while the worker judges
PORTION = 8         # photos taken from the queue at a time: what was admitted belongs to the model of that moment
CLOSE_SECONDS = 10
SLOW_LOOK_SECONDS = 5   # named in the log: the time within which a photo is secured grows with it


class Looks:
    def __init__(self, request, project, root, recipe, db, writes, suffixes):
        self.request, self.project, self.root, self.recipe, self.writes = request, project, root, recipe, writes
        self.suffixes, self.options = suffixes, recipe["watch"]
        self.folder, self.first, self.identity = recipe["folder"], recipe.get("driftSeen"), recipe.get("watchFolderIdentity")
        self.floor = restored_passes.floor(db)
        self.latest, self.key = 0, None   # (``restored_passes.lying``, ``restored_passes.folder_key``)
        self.needs_worker, self.failure = False, None
        self.ended, self.lock, self.last = threading.Event(), threading.Lock(), None
        self.journal = watch_journal.open_for(root, db)
        self.sync(db)   # before the thread looks: a worker can begin under a watch that a fault or a person stopped
        self.pace = watch_progress.begin(root)
        self.thread = threading.Thread(target=contextvars.copy_context().run, args=(self._run,), name="WatchLooks", daemon=True)
        try:
            self.thread.start()
        except RuntimeError:
            logging.warning("No thread for the looks into the folder: they wait for the judging")
            self.thread, self.needs_worker = None, True

    def close(self):
        self.ended.set()   # a look that hangs in the folder stores nothing any more
        if self.thread is not None:
            self.thread.join(CLOSE_SECONDS)
        self.journal.close()
        watch_progress.end(self.root, self.pace)

    def check(self):
        """What ended the looks of the thread ends the watch, as when the worker meets it."""
        if self.failure is not None:
            turn, failure = self.failure
            if turn is None or turn == watch_journal.turn(self.journal):
                raise failure
            self.failure = None   # of the time before a pause: a person may have repaired the folder meanwhile

    def sync(self, db):
        """The looks rest while the watch is paused or stopped by a fault. Asked again under the lock of the file: whoever
        pauses or resumes stores it in ``run.sqlite`` first and here afterwards. Returns whether they rest."""
        rest = self._rests(db)
        if bool(self.journal.execute("select paused from watch_state").fetchone()[0]) != rest:
            self.journal.execute("begin immediate")
            rest = self._rests(db)
            self.journal.execute("update watch_state set paused=?", (int(rest),))
            self.journal.commit()
        if rest:
            self.failure = None   # of the folder before the stop: a person may repair it before resuming
        return rest

    @staticmethod
    def _rests(db):
        from .inspection import watch_error
        return bool(watch_error(db) or db.execute("select paused from watch_state").fetchone()[0])

    def lying(self, db, fd):
        """(``restored_passes.lying``.) Another volume can be mounted there under a running watch, so every round asks."""
        found = restored_passes.folder_key(fd)
        if self.key not in (None, found):
            logging.warning("The input folder %s is not the one of the last look (another volume or another folder): "
                            "what lay in it at the first look waits for a person", self.folder)
        self.key, self.latest = found, restored_passes.lying(db, self.folder, fd)
        self.needs_worker = self.thread is None

    def _open(self, opened):
        # Opening can also update the registry. Ask again before scanning a slow share.
        with self.writes.store(self.root.name):
            _, fd = opened.enter_context(registry.registered(self.request, "input", self.folder))
        st = os.fstat(fd)
        if self.identity and self.identity != [st.st_dev, st.st_ino]:
            raise ApiV2Error(409, "folder_changed", "등록한 검사 폴더가 변경되었습니다.")
        return fd

    def _state(self):
        """Read before the folder is listed. None: the look then says nothing about the holds (``watch.scan``)."""
        try:
            return store.without_photos(*store.metadata(self.project))
        except sqlite3.OperationalError as exc:
            if not record_wait.busy(exc):
                raise
            return None

    def look_first(self, db):
        """Before the model of a restored project is loaded: what arrives meanwhile is new."""
        if self.floor:
            with registry.registered(self.request, "input", self.folder) as (_, fd), self.lock:
                self.lying(db, fd)

    def round(self, db, *, behind, may_admit, record_skip, recipe):
        """One round of the worker: a look, unless photos of the last one still wait and the thread looks, and the next
        portion. Returns whether more of them wait."""
        own = self.journal
        taken = 0
        current = store.without_photos(*store.metadata(self.project))

        def in_hold(modified):
            return drift_watch.taken_in_hold(current, recipe["modelId"], modified)
        try:
            if behind and not self.needs_worker:
                with self.writes.store(self.root.name, db), self.writes.store(self.root.name, own):
                    taken = watch.admit_portion(self.root, db, own, routes.MAX_FILE_BYTES, may_admit, record_skip, PORTION, in_hold)
            else:
                with ExitStack() as opened:
                    fd = self._open(opened)
                    with self.writes.store(self.root.name, db), self.writes.store(self.root.name, own):
                        with self.lock:
                            if self.floor:
                                self.lying(db, fd)
                        taken = watch.scan(
                            self.root, db, ".", self.options, self.suffixes, routes.MAX_FILE_BYTES, dir_fd=fd,
                            may_admit=may_admit, record_skip=record_skip, check=registry.own_folders(self.request).refuse,
                            lying=self.latest, arrival=drift_watch.arrival(current), first=self.first, taken_in_hold=in_hold,
                            journal=own, portion=PORTION, looking=self._looking(), floor=self.floor, came=self.pace.came)
        except watch.Paused:
            pass   # what was stored before the pause still gets its record
        left = own.execute("select 1 from watch_superseded limit 1").fetchone() is not None
        return bool(taken and left)

    @contextmanager
    def _looking(self):
        """One look at a time. Not held while photos are taken from the queue: that waits for the ledger."""
        with self.lock:
            began = time.monotonic()
            yield
            self.last = time.monotonic()
            self.pace.looked()
            if self.last - began > SLOW_LOOK_SECONDS:
                logging.warning("A look into the input folder %s took %.1f s", self.folder, self.last - began)

    def _run(self):
        turn = None
        try:
            with closing(watch_journal.connect(self.root, self.ended)) as journal:
                pause = LOOK_SECONDS
                while not self.ended.wait(pause):
                    pause = LOOK_SECONDS
                    if self.last is not None and (rest := self.last + LOOK_SECONDS - time.monotonic()) > .05:
                        pause = rest   # the worker looked meanwhile
                        continue
                    turn = watch_journal.turn(journal)
                    if journal.execute("select paused from watch_state").fetchone()[0]:
                        continue
                    try:
                        self._look(journal)
                    except (watch.Paused, InspectionStopped):
                        continue
                    except Exception as exc:
                        if not (isinstance(exc, sqlite3.OperationalError) and record_wait.busy(exc)):
                            self.failure = turn, exc   # the worker ends the watch with it (``check``)
        except InspectionStopped:
            return
        except Exception as exc:
            if not self.ended.is_set():
                self.failure = turn, exc

    def _look(self, journal):
        from .lifecycle import check_space
        check_space(self.root)
        state = self._state()
        with ExitStack() as opened:
            fd = self._open(opened)
            if self.floor and (self.latest is None or restored_passes.folder_key(fd) != self.key):
                self.needs_worker = True
                return
            with self.writes.store(self.root.name, journal):
                watch.scan(self.root, journal, ".", self.options, self.suffixes, routes.MAX_FILE_BYTES, dir_fd=fd,
                           check=registry.own_folders(self.request).refuse, lying=self.latest,
                           arrival=state and drift_watch.arrival(state), first=self.first, journal=journal, admit=False,
                           looking=self._looking(), floor=self.floor, came=self.pace.came)
