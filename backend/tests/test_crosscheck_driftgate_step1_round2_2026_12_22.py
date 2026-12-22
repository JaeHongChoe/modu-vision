"""Independent step 1 regression cases.

The fix round of the same day closed the 20 strict expected failures; the marks are gone and the cases are as they were
written, but for one whose set-up a ruling made impossible (it says so)."""
import json
import shutil
import sqlite3
from copy import deepcopy
from dataclasses import replace

import pytest

from backend.api.v2 import decision_records as ledger, drift_terms as g
from backend.api.v2.drift_reference import summary
from backend.tests.test_drift_terms import BASIS, CAMERA, REFERENCE, Project, dark, normal


class Unsafe(AssertionError):
    pass


def require(condition, observed):
    if not condition:
        raise Unsafe(observed)


@pytest.fixture(scope="module")
def full(tmp_path_factory):
    p = Project(tmp_path_factory.mktemp("full") / "v2")
    p.begin()
    photos, answers = p.feed(normal(200))
    assert answers[-1].allowed and p.leave(photos[-1]) == {}
    return p, photos[-1]


@pytest.fixture
def ready(full, tmp_path):
    source, old = full
    p = Project(tmp_path / "v2", tables=False)
    shutil.copyfile(source.directory / ledger.FILE, p.directory / ledger.FILE)
    p.known, p.now, p.count = source.known.copy(), source.now, source.count
    return p, old


def pending(p, count, camera=CAMERA, source=g.LIVE):
    with p.write() as w:
        for n in range(count):
            assert g.receive(w, source=source, input=camera, request=f"waiting-{n}", basis=BASIS, known=p.known, now=p.now)


def test_stopped_photos_are_lost_after_a_later_duplicate_verdict(ready):
    p, old = ready
    pending(p, 40)
    again = p.photo(old.values, digest=old.digest)
    assert p.judge(again).reason == g.REPEATED
    assert p.rows("select settled from mes.watch_intake order by id desc limit 1") == [(g.REPEATED,)]
    assert len(p.rows()) == 200
    refused = p.leave(old)
    require(old.id in refused, refused)


def test_losing_only_line_requests_cannot_clear_score_caution(tmp_path):
    p = Project(tmp_path / "v2")
    lo, hi = .1, .35
    p.begin(reference=dict(REFERENCE, score=summary([lo, hi] * 50, sample=True)))
    # The last 200 scores are 154 high and 46 low. The first 12 of them are high.
    scores = [lo, hi] * 54 + [hi] * 12 + [lo, hi] * 34 + [lo] * 12 + [hi] * 108
    photos, answers = p.feed([dict(f, score=s) for f, s in zip(normal(len(scores)), scores, strict=True)], camera="line:a")
    old = photos[199]
    assert answers[199].allowed and answers[-1].reason == g.CAUTION
    assert p.leave(old) == {old.id: g.CAUTION}
    pending(p, 12, "line:a", g.LINE)
    assert p.leave(old, now=p.now + 60) == {old.id: g.CAUTION}
    refused = p.leave(old, now=p.now + 61)
    require(old.id in refused, refused)


def test_replay_is_not_recovery_from_missing_settings_after_200_photos(ready):
    p, old = ready
    first = p.term()
    p.known = None
    assert p.leave(old) == {old.id: g.SEPARATED}
    try:
        p.begin(request=first.request, expected=None)
    except g.Stale:
        return
    refused = p.leave(old)
    require(old.id in refused, (p.known, refused))


def test_replay_cannot_move_from_a_held_anchor_past_a_full_window(ready):
    p, _ = ready
    held = p.begin(g.RESTORED)
    kept = p.known
    p.release(request="lift")
    photos, answers = p.feed(normal(200))
    assert answers[-1].allowed
    p.known = kept
    assert p.leave(photos[-1]) == {photos[-1].id: g.SEPARATED}
    try:
        p.release(request="lift", expected=held.uid)
    except g.Stale:
        return
    refused = p.leave(photos[-1])
    require(photos[-1].id in refused, (p.known, refused))


def test_more_than_one_unnoted_receipt_block_is_not_a_matched_ledger(ready):
    p, old = ready
    kept = p.known
    for n in range(4):
        with p.write(keep=False) as w:
            assert g.receive(w, source=g.LIVE, input=CAMERA, request=f"unnoted-{n}",
                             basis=BASIS, known=kept, now=p.now)
    assert p.rows("select count(*) from mes.watch_intake") == [(204,)]
    refused = p.leave(old)
    require(old.id in refused, refused)


def test_replacing_ledger_before_a_settlement_does_not_lose_the_verdict(ready, tmp_path):
    p, old = ready
    again = p.photo(old.values, digest=old.digest)
    backup = tmp_path / "copy"
    shutil.copyfile(p.directory / ledger.FILE, backup)
    assert p.judge(again).reason == g.REPEATED
    assert p.rows("select settled from mes.watch_intake where id=201") == [(g.REPEATED,)]
    shutil.copyfile(backup, p.directory / ledger.FILE)
    assert p.rows("select settled from mes.watch_intake where id=201") == [(None,)]
    refused = p.leave(old)
    require(old.id in refused, refused)


@pytest.mark.parametrize("change", [dict(pixels=12.5), dict(pixels=1), dict(brightness=0, contrast=40)])
def test_impossible_image_cannot_pass_with_range_off(ready, change):
    p, _ = ready
    f = p.photo(dict(normal(1)[0], **change))
    answer = p.judge(f, own_range=False)
    require(not answer.allowed, (answer, p.rows()[-1]))


@pytest.mark.parametrize("damage", ["counts", "version", "pixels"])
def test_inconsistent_reference_does_not_release_a_stored_pass(ready, damage):
    p, old = ready
    ref = deepcopy(REFERENCE)
    if damage == "counts":
        score = ref["score"]
        assert score["m"] == len(score["sample"]) and score["counts"][0] > 0
        score["counts"][0] -= 1
        score["counts"][1] += 1
    elif damage == "version":
        assert ref["version"] == 1
        ref["version"] = True
    else:
        ref["inputs"]["pixels"]["range"]["lo"] -= .5
    p.tamper(("update mes.watch_term set reference=?", (json.dumps(ref),)))
    refused = p.leave(old)
    require(old.id in refused, refused)


def test_blank_digest_is_unmeasured(ready):
    p, _ = ready
    photo = p.photo(normal(1)[0], digest="   ")
    answer = p.judge(photo)
    require(not answer.allowed, (answer, p.rows()[-1]))


def test_two_wrappers_cannot_commit_a_pass_and_a_term_change_together(ready):
    p, _ = ready
    photo = p.photo(normal(1)[0])
    before = p.term()
    try:
        with p.write() as w:
            other = g.Write(w.db)
            answer = g.gate(other, photo, known=p.known, basis=BASIS, now=p.now)
            if not answer.allowed:
                return
            w.execute("insert into mes.decisions values(?,?,?)", (photo.id, "day", '{"verdict":"합격"}'))
            g.begin(w, cause=g.UPDATED, model="m", basis=BASIS, reference=REFERENCE,
                    request="switch", expected=before.uid, known=p.known)
    except RuntimeError:
        pass
    rows = p.rows("select d.id from mes.decisions d join mes.watch_photo p on p.id=d.id where p.allowed=1")
    require(not rows or p.term().uid == before.uid, (rows, p.term()))


def test_caught_outbox_error_still_rolls_back_the_closing(ready):
    p, _ = ready
    p.feed([dark(f) for f in normal(59)])
    last = p.photo(dark(normal(1)[0]))
    with p.open() as db:
        db.execute("insert into mes.mail_route values(1,'[]',null,null)")
        db.execute("""create trigger mes.simulate_failure before insert on mail_outbox
                      begin select raise(abort,'outbox unavailable'); end""")
    before = p.rows()
    try:
        with p.write() as w:
            with pytest.raises(sqlite3.IntegrityError, match="outbox unavailable"):
                g.gate(w, last, basis=BASIS, known=p.known, now=p.now)
    except RuntimeError:
        pass
    assert not p.rows("select 1 from mes.mail_outbox")
    require(p.term().ended is None and p.rows() == before, (p.term().endedCause, len(p.rows())))


def test_replace_cannot_remove_a_receipt_with_explicit_minus_one_key(ready):
    p, _ = ready
    sql = "into mes.watch_intake(id,uid,term,input,source,request,at) values(-1,?,1,?,'live',?,?)"
    with p.open() as db:
        try:
            db.execute("insert " + sql, ("first", CAMERA, "first", p.now))
            db.execute("replace " + sql, ("second", CAMERA, "second", p.now))
        except sqlite3.IntegrityError:
            return
    rows = p.rows("select uid from mes.watch_intake where id=-1")
    require(rows == [("first",)], rows)


def test_repair_preserves_recorded_facts_from_a_different_schema(ready):
    p, _ = ready
    with p.open() as db:
        db.execute("alter table mes.watch_intake add column previous_fact text default 'recorded'")
    assert p.rows("select count(*) from mes.watch_intake where previous_fact='recorded'") == [(200,)]
    assert p.migrate() and p.term().holdKind == g.BY_RESTORE
    tables = p.rows("select name from mes.sqlite_master where type='table'")
    saved = [name for name, in tables if any(col[1] == "previous_fact" for col in p.rows(f'pragma mes.table_info("{name}")'))]
    require(bool(saved), saved)


def test_divergent_outcomes_with_the_same_decision_ids_are_not_interchangeable(ready, tmp_path):
    p, old = ready
    photos = [p.photo(f) for f in normal(40)]
    q = Project(tmp_path / "other", tables=False)
    shutil.copyfile(p.directory / ledger.FILE, q.directory / ledger.FILE)
    q.known, q.now = p.known.copy(), p.now
    for photo in photos:
        p.judge(replace(photo, values=None))
        q.judge(photo)
    assert p.leave(old) == {old.id: g.CAUTION} and q.leave(old) == {}
    shutil.copyfile(q.directory / ledger.FILE, p.directory / ledger.FILE)
    refused = p.leave(old)
    require(old.id in refused, (p.known, q.known, refused))


def test_line_requests_under_the_name_of_a_live_input_are_refused_with_a_reason(ready):
    """Ruled in the fix round after this review: an input has the source of its first receipt, so one name never holds
    two sources. This probe used to receive the 40 requests and to look for them in the window of the live input."""
    p, old = ready
    with p.write() as w:
        answers = [g.receive(w, source=g.LINE, input=CAMERA, request=f"waiting-{n}", basis=BASIS, known=p.known, now=p.now)
                   for n in range(40)]
    assert [(a.intake, a.reason) for a in answers] == [(None, g.SOURCE_MISMATCH)] * 40
    assert p.rows("select count(*) from mes.watch_intake where source='line'") == [(0,)]
    refused = p.leave(old, now=p.now + 61)
    require(refused == {}, refused)


def test_stored_pass_with_damaged_measurement_does_not_leave(ready):
    p, old = ready
    p.tamper("update mes.watch_photo set pixels=-1 where seq=200")
    assert p.rows("select pixels from mes.watch_photo where seq=200") == [(-1,)]
    refused = p.leave(old)
    require(old.id in refused, refused)


# The earlier stop suite covers initial creation, begin, closing and leave.
# End a fresh process during an intake block and on either side of its note too.
RECEIPTS = """
import json, os, sys
from pathlib import Path
from backend.api.v2 import decision_records as ledger, drift_terms as g
folder, kept, at, cut, basis, camera = json.loads(sys.argv[1])
def stop(stage):
    if stage == cut:
        os._exit(29)
def note(position):
    stop("commit")
    target = Path(folder) / "position.json"
    target.write_text(json.dumps(g.advance(kept, position)), encoding="utf-8")
    stop("note")
with ledger.connection(Path(folder)) as db, g.writing(db, note=note) as w:
    stop("start")
    for n in range(2):
        assert g.receive(w, source=g.LIVE, input=camera, request=f"batch-{n}", basis=basis, known=kept, now=at)
        stop(str(n))
raise AssertionError(cut)
"""


@pytest.mark.parametrize("cut", ["start", "0", "1", "commit", "note"])
def test_intake_commit_and_note_after_process_exit(ready, cut):
    import subprocess
    import sys
    from pathlib import Path

    p, old = ready
    payload = json.dumps([str(p.directory), p.known, p.now, cut, BASIS, CAMERA])
    child = subprocess.run([sys.executable, "-c", RECEIPTS, payload], cwd=Path(__file__).resolve().parents[2],
                           capture_output=True, timeout=90)
    assert child.returncode == 29, child.stderr
    written = p.directory / "position.json"
    assert written.exists() == (cut == "note")
    if written.exists():
        p.known = json.loads(written.read_text(encoding="utf-8"))
    # Ruling D4-2: the settings are told first, so neither stop leaves anything of the block in the ledger.
    assert p.rows("select count(*) from mes.watch_intake") == [(200,)]
    with p.open() as db:
        assert (p.known == g.anchor(db)) == (cut != "note")
    if cut == "note":
        assert p.leave(old) == {old.id: g.SEPARATED}
        assert p.release().ended is None
        return
    assert p.leave(old) == {}
    # 18 dark photos alone do not reach 10%, and no receipt of the block is there to be lost.
    answer = p.feed([dark(f) for f in normal(18)])[1][-1]
    assert answer.reason != g.CAUTION
    assert old.id not in p.leave(old)


def test_interruption_after_each_repair_write_preserves_the_old_tables(ready):
    """On one damaged copy interrupt each successive write, then let the last attempt commit."""
    p, old = ready
    with p.open() as db:
        db.execute("drop trigger mes.watch_photo_kept")
    before = p.rows()
    schema = "select type,name,sql from mes.sqlite_master order by type,name"
    original = p.rows(schema)
    term = p.term()

    class Interrupted(Exception):
        pass

    class Connection:
        def __init__(self, db, cut):
            self.db, self.cut = db, cut

        @property
        def in_transaction(self):
            return self.db.in_transaction

        def execute(self, statement, *args):
            cursor = self.db.execute(statement, *args)
            if statement.split()[0].lower() in {"drop", "alter", "create", "insert", "update", "delete"}:
                self.cut -= 1
                if self.cut == 0:
                    raise Interrupted
            return cursor

    for cut in range(1, 100):
        try:
            with p.open() as db:
                assert g.migrate(Connection(db, cut), now=p.now)
        except Interrupted:
            assert p.rows() == before and p.term() == term and p.rows(schema) == original
            assert p.leave(old) == {old.id: g.UNSOUND}
        else:
            assert cut > 1
            assert p.rows() == before and p.term().holdKind == g.BY_RESTORE
            assert old.id in p.leave(old)
            break
    else:
        pytest.fail("repair did not reach its commit")
