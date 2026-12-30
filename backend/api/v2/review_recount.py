"""The judged photos of a large project are read again after the two-person check was switched on or off."""
import json
import logging
import sqlite3
import time
from contextlib import closing
from pathlib import Path

from . import decision_records, evidence_check, field_evidence, field_reviews as reviews, record_recovery, record_wait, store


class Recount(evidence_check.Proof):
    """Read every judged photo with the settings of now, in steps that keep no decision waiting (R501). The receipts, the kept
    agreements and the parts of the count are those of ``field_reviews._rebuild``. A judgement in between writes its own, with the
    settings of now (``field_reviews.update``). A stopped server begins again, and goes past what is written."""
    again = False

    def run(self):
        pause = .05
        while self.active():
            try:
                with closing(sqlite3.connect(":memory:", uri=True, timeout=.5, factory=record_wait.Ledger)) as db:
                    record_recovery.as_text(db, self.directory)
                    db.execute("attach database ? as mes", (Path(self.path).as_uri() + "?mode=rw",))
                    while self.active() and not self.count(db):
                        pass
                with reviews.guard:
                    if self.active() and self.again:
                        self.again = False
                        continue
                    if reviews.jobs.get(self.path) is self:
                        del reviews.jobs[self.path]
                return
            except evidence_check.Cancelled:
                break
            except Exception as exc:
                if not self.active():
                    break
                if not record_wait.busy(exc):
                    logging.getLogger(__name__).exception("The reviewed photos are counted again later")
                    pause = max(pause, 5)
                self.pause(pause)
                pause = min(60, pause * 2)
        with reviews.guard:
            if reviews.jobs.get(self.path) is self:
                del reviews.jobs[self.path]

    def count(self, db):
        """Once over all of them. Returns whether nothing is left to do."""
        project = dict(project_dir=str(self.directory.parent))
        # (The first transaction waits for the one that asked.)
        turn = self.transaction(db, lambda: reviews._cached(db, reviews.ROUND) if reviews.recounting(db) else None, write=True)
        if turn is None:
            return True
        place, behind, (ids, asked) = 0, 0, reviews.to_read(db, store.metadata(project)[0])
        while True:
            start = time.monotonic()
            state = store.metadata(project)[0]
            wanted = reviews._version(state)

            def step():
                if reviews._cached(db, reviews.ROUND) != turn:
                    return None   # the settings were changed once more: from the first on
                if reviews._cached(db, reviews.PENDING) != wanted:
                    return place   # the change is not stored yet, or its author's process ended in between
                return self.part(db, state, wanted, ids, asked, place)

            before, place = place, self.transaction(db, step, write=True)
            if place is None or place > len(ids):
                return place is not None
            self.rest(start)
            behind = behind + 1 if place == before else 0
            if behind:
                self.pause(.05)
            if behind > 20:
                with decision_records.connection(self.directory) as other:
                    reviews.ensure_current(other, project, state)

    def part(self, db, state, wanted, ids, asked, place):
        """The next records, or after the last one the sums. Returns the next place: behind the end when all is done."""
        end = time.monotonic() + evidence_check.SLICE
        if place == len(ids):
            field_evidence.sum_parts(db)
            reviews.suspended(db, {json.loads(key)[0] for key, in db.execute("select key from mes.field_summary")
                            if field_evidence._names_a_model(key)})
            db.execute("insert or replace into mes.field_review_state values(?,?)", (reviews.COUNTED, wanted))
            db.execute("delete from mes.field_review_state where slot in (?,?)", (reviews.PENDING, reviews.ROUND))
            return place + 1
        while True:
            for rule in reviews.again(db, ids[place], state, ids[place] in asked):
                field_evidence.keep_part(db, rule, ids[place])
            place += 1
            if place == len(ids) or time.monotonic() >= end:
                return place
