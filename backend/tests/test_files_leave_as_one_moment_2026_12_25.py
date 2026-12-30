"""What leaves the system as a file is one moment: whatever decides a pass changed while the file was written, the file
that is handed out says what a new one says, or there is none."""
import csv
import io
import json
import sqlite3
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, contextmanager

import pytest

from backend.api.v2 import carried, decision_records, inspection, leaving, model_binding, store
from backend.tests import test_one_verdict_at_every_exit as exits
from backend.tests.test_a_report_is_one_moment_2026_12_25 import judged
from backend.tests.test_api_v2 import server  # noqa: F401
from backend.tests.test_crosscheck_verdict_second_2026_12_19 import line  # noqa: F401
from backend.tests.test_one_verdict_at_every_exit import reviewers, stored_evaluation_pass, team  # noqa: F401

pytestmark = pytest.mark.usefixtures("opened_release")


def rows_of(text):
    return list(csv.DictReader(io.StringIO(text)))


def verdicts_of(response, form):
    text = response.raise_for_status().content.decode("utf-8-sig")
    if form == "jsonl":
        return [json.loads(line)["verdict"] for line in text.splitlines()]
    return [row["현재 판정" if form == "inspection" else "판정"] for row in rows_of(text)]


FILES = {"inspection": lambda case: case.run + "/results.csv", "csv": lambda case: case.base + "/decisions?format=csv",
         "jsonl": lambda case: case.base + "/decisions?format=jsonl",
         "search": lambda case: case.base + "/decision-search?q=png&format=csv"}


def said_elsewhere(case, decision, *, same_picture):
    with inspection.connection(case.root) as db:
        pixels = json.loads(db.execute("select details from evidence where pid=1").fetchone()[0])["pixels"]
    with decision_records.connection(store.v2_dir(case.project)) as db:
        db.execute("""insert into mes.photo_decisions(run,pid,pixels,name,decision,seq,trial,sorting)
                      values('another',1,?,'z.jpg',?,?,0,0)""",
                   (pixels if same_picture else "0" * 64, decision, carried.next_seq(db)))


CHANGES = {
    "the files of the model": exits.other_model_files,
    "no files of the model": lambda case: (model_binding.folder(case.project, "model") / "weights.bin").unlink(),
    "a changed criterion": lambda case: case.settings(passRuleRevision=99),
    "a reject of the same picture elsewhere": lambda case: said_elsewhere(case, "NG", same_picture=True),
}


def after_the_first_question(monkeypatch, change):
    """Run ``change`` when the first pass of a file was asked about and found to stand. Returns how many were asked."""
    original, asked = leaving.Moment.__init__, []

    def begun(self, *args, **kwargs):
        original(self, *args, **kwargs)
        one = self.stops._asked

        def ask(*given):
            found = one(*given)
            asked.append(found)
            if found is None and not any(row is None for row in asked[:-1]):
                change()
            return found

        self.stops._asked = ask

    monkeypatch.setattr(leaving.Moment, "__init__", begun)
    return asked


def writings(monkeypatch):
    original, ended = leaving.Moment.holds, []
    monkeypatch.setattr(leaving.Moment, "holds", lambda self: ended.append(original(self)) or ended[-1])
    return ended


@pytest.mark.parametrize("name", CHANGES)
@pytest.mark.parametrize("form", FILES)
def test_a_change_during_the_writing_is_in_every_row_of_the_file(reviewers, monkeypatch, form, name):  # noqa: F811
    case = judged(exits.Case(reviewers, monkeypatch), 3)
    url = FILES[form](case)
    assert verdicts_of(case.api.get(url), form) == [exits.PASS] * 3
    with monkeypatch.context() as patch:
        ended = writings(patch)
        asked = after_the_first_question(patch, lambda: CHANGES[name](case))
        response = case.api.get(url)
    assert asked[0] is None and ended == [False, True]   # the first pass stood, then the file was written again
    said = verdicts_of(response, form)
    assert said == verdicts_of(case.api.get(url), form)
    # Each photo of this upload is another picture, so a word about the first one ends only that pass.
    assert said.count(exits.REVIEW) == (1 if "same picture" in name else 3)


def test_no_byte_is_sent_before_the_whole_file_was_compared(reviewers, monkeypatch):  # noqa: F811
    case = judged(exits.Case(reviewers, monkeypatch), 300)   # more than one round of rows
    transport, sent = case.api._transport, []
    application = transport.app

    async def watched(scope, receive, send):
        async def seen(message):
            if message["type"].startswith("http.response"):
                sent.append(len(ended))
            await send(message)
        await application(scope, receive, seen)

    original, rounds = inspection.handout_stops, []

    def after_a_round(*args, **kwargs):
        found = original(*args, **kwargs)
        rounds.append(len(found))
        if len(rounds) == 1:
            exits.other_model_files(case)
        return found

    before = sorted(path.name for path in store.v2_dir(case.project).iterdir())
    with monkeypatch.context() as patch:
        ended = writings(patch)
        patch.setattr(inspection, "handout_stops", after_a_round)
        patch.setattr(transport, "app", watched)
        response = case.api.get(case.run + "/results.csv")
    assert rounds[0] == 0 and ended == [False, True] and set(sent) == {2}
    assert verdicts_of(response, "inspection") == [exits.REVIEW] * 300
    assert int(response.headers["content-length"]) == len(response.content)
    assert sorted(path.name for path in store.v2_dir(case.project).iterdir()) == before


@pytest.mark.parametrize("form", FILES)
def test_a_file_that_is_overtaken_every_time_is_refused_by_name(reviewers, monkeypatch, form):  # noqa: F811
    case = judged(exits.Case(reviewers, monkeypatch), 2)
    before = sorted(path.name for path in store.v2_dir(case.project).iterdir())
    original, count = leaving.Moment.holds, []

    def moving(self):
        count.append(1)
        (model_binding.folder(case.project, "model") / "weights.bin").write_bytes(b"files %d" % len(count))
        return original(self)

    # The model is the designated one again at each start, so that every writing begins with a pass.
    kept = (model_binding.folder(case.project, "model") / "weights.bin").read_bytes()
    begin = leaving.Moment.__init__

    def begun(self, *args, **kwargs):
        (model_binding.folder(case.project, "model") / "weights.bin").write_bytes(kept)
        begin(self, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(leaving.Moment, "holds", moving)
        patch.setattr(leaving.Moment, "__init__", begun)
        response = case.api.get(FILES[form](case))
    assert (response.status_code, response.json()["code"], len(count)) == (409, "changed_while_written", leaving.TRIES)
    assert "다시 내려받으십시오" in response.json()["message"]
    assert sorted(path.name for path in store.v2_dir(case.project).iterdir()) == before


@pytest.mark.parametrize("form", FILES)
def test_work_that_no_pass_of_the_file_rests_on_does_not_write_it_again(reviewers, monkeypatch, form):  # noqa: F811
    case = judged(exits.Case(reviewers, monkeypatch), 2)

    def others_work():
        said_elsewhere(case, "NG", same_picture=False)
        with store.transaction(case.project) as state:
            state.setdefault("reviewResults", {})["second/inspection/another-1/1"] = dict(action="agree", who="b")

    with monkeypatch.context() as patch:
        ended = writings(patch)
        after_the_first_question(patch, others_work)
        assert verdicts_of(case.api.get(FILES[form](case)), form) == [exits.PASS] * 2
    assert ended == [True]


@pytest.mark.parametrize("form", FILES)
def test_the_model_files_are_compared_once_at_each_end_however_many_rows(reviewers, monkeypatch, form):  # noqa: F811
    case = judged(exits.Case(reviewers, monkeypatch), 40)
    original, read = model_binding.fingerprint, []
    monkeypatch.setattr(model_binding, "fingerprint", lambda *args: read.append(1) or original(*args))
    assert len(verdicts_of(case.api.get(FILES[form](case)), form)) == 40
    assert len(read) == 2


def test_new_photos_of_an_inspection_that_goes_on_are_no_change(reviewers, monkeypatch):  # noqa: F811
    case = judged(exits.Case(reviewers, monkeypatch), 2)
    root = case.root

    def held(live, change):
        with closing(sqlite3.connect(root / "run.sqlite")) as db:
            db.row_factory = sqlite3.Row
            with leaving.moment(case.project, run=root.name, read=db, live=live) as moment:
                change()
                return moment.holds()

    def another():
        with inspection.connection(root) as other:
            other.execute("update photos set result=json_set(result,'$.confidence',.9) where id=2")

    def said():
        exits.stand.decide(case.api, case.run, exits.terminal(case.api, case.run), 1, "NG", 0,
                           override=True).raise_for_status()

    assert held(True, another) and not held(False, another)
    assert not held(True, said)


def a_writer_waits(root):
    """Come back when a writer of this file waits until its readers have ended: nobody can begin to read it then."""
    path = (root / "run.sqlite").resolve().as_uri() + "?mode=ro"
    for _ in range(1200):
        with closing(sqlite3.connect(path, uri=True, timeout=0)) as look:
            try:
                look.execute("select 1 from run").fetchone()
            except sqlite3.OperationalError:
                return
        time.sleep(.005)
    raise AssertionError("No writer waited for the file")


def during_the_first_rows(monkeypatch, action):
    """Run ``action`` once, while the rows of ``results.csv`` are read."""
    original, rounds = inspection.handout_stops, []

    def rows_read(*args, **kwargs):
        rounds.append(1)
        if len(rounds) == 1:
            action()
        return original(*args, **kwargs)

    monkeypatch.setattr(inspection, "handout_stops", rows_read)


SOON = 15   # seconds: a writer that is kept out gives up after 30


def test_a_decision_during_a_download_is_saved_and_is_in_the_file(reviewers, monkeypatch):  # noqa: F811
    case = judged(exits.Case(reviewers, monkeypatch), 3)
    summary = exits.terminal(case.api, case.run)
    with ThreadPoolExecutor(1) as person, monkeypatch.context() as patch:
        said = []

        def reject():
            said.append(person.submit(exits.stand.decide, case.api, case.run, summary, 1, "NG", 0, override=True,
                                      visibleMs=600))
            a_writer_waits(case.root)

        ended = writings(patch)
        during_the_first_rows(patch, reject)
        begun = time.monotonic()
        response = case.api.get(case.run + "/results.csv")
        answer = said[0].result()
        took = time.monotonic() - begun
    assert answer.status_code == 200, answer.text
    assert ended == [False, True] and took < SOON
    assert verdicts_of(response, "inspection") == ["불합격", exits.PASS, exits.PASS]


def test_an_inspection_goes_on_while_its_results_are_downloaded(reviewers, monkeypatch):  # noqa: F811
    case = exits.Case(reviewers, monkeypatch)
    exits.stand._STORED_EVALUATION_PASSES["on"] = True
    go_on = []

    def slowly(name):
        if name == "photo-0.png":
            return exits.model_pass(name)
        for _ in range(4000):   # the second photo waits for the download: the inspection still runs then
            if go_on:
                break
            time.sleep(.005)
        return exits.model_pass(name)

    exits.stand_in(monkeypatch, slowly)
    case.run = exits.upload(case.api, case.base, [f"photo-{number}.png" for number in range(12)])
    for _ in range(2000):
        if case.api.get(case.run).raise_for_status().json()["counts"].get("OK"):
            break
        time.sleep(.01)

    def next_photo():
        go_on.append(1)
        a_writer_waits(case.root)

    with monkeypatch.context() as patch:
        ended = writings(patch)
        during_the_first_rows(patch, next_photo)
        begun = time.monotonic()
        response = case.api.get(case.run + "/results.csv")
        took = time.monotonic() - begun
    done = exits.terminal(case.api, case.run)
    assert (done["state"], done["counts"]["OK"]) == ("completed", 12)
    assert ended == [True] and took < SOON   # a new photo of an inspection that goes on is no change
    assert set(verdicts_of(response, "inspection")) == {exits.PASS}


@pytest.mark.parametrize("name", CHANGES)
def test_a_change_between_the_moment_and_the_first_row_is_in_the_file(reviewers, monkeypatch, name):  # noqa: F811
    """The moment of the file begins before its rows are read, so nothing falls between the two."""
    case = judged(exits.Case(reviewers, monkeypatch), 2)
    original, begun = leaving.Moment.__init__, []

    def then_a_change(self, *args, **kwargs):
        original(self, *args, **kwargs)
        begun.append(1)
        if len(begun) == 1:
            CHANGES[name](case)

    with monkeypatch.context() as patch:
        patch.setattr(leaving.Moment, "__init__", then_a_change)
        said = verdicts_of(case.api.get(case.run + "/results.csv"), "inspection")
    assert said == verdicts_of(case.api.get(case.run + "/results.csv"), "inspection") and exits.REVIEW in said


LEDGER_FILES = {"csv": "/decisions?limit=1000&format=csv", "jsonl": "/decisions?limit=1000&format=jsonl",
                "search": "/decision-search?q=part&limit=200&format=csv",
                "search-jsonl": "/decision-search?q=part&limit=200&format=jsonl"}


def at_the_beginning_of_the_moment(monkeypatch, change, *, after):
    """Run ``change`` once, directly before the comparison of a file begins, or directly after it has."""
    original, begun = leaving.moment, []

    def once():
        begun.append(1)
        if len(begun) == 1:
            change()

    @contextmanager
    def moment(*args, **kwargs):
        if not after:
            once()
        with original(*args, **kwargs) as found:
            if after:
                once()
            yield found

    monkeypatch.setattr(leaving, "moment", moment)


def words_of(case, form, name):
    """The verdict of the record of this photo in the file, or None: it is not in it."""
    text = case.api.get(case.base + LEDGER_FILES[form]).raise_for_status().content.decode("utf-8-sig")
    if form.endswith("jsonl"):
        found = [row["verdict"] for row in map(json.loads, text.splitlines()) if row.get("name") == name]
    else:
        found = [row["판정"] for row in rows_of(text) if row["사진"] == name]
    return found[0] if found else None


@pytest.mark.parametrize("after", (False, True), ids=("before", "after"))
@pytest.mark.parametrize("form", LEDGER_FILES)
@pytest.mark.parametrize("word", ("rejected", "taken back"))
def test_a_word_on_a_line_record_as_the_comparison_begins_is_in_the_file(
        reviewers, line, monkeypatch, word, form, after):  # noqa: F811
    """No record is read before the moment the file is compared with: a pass that ended in between leaves in none."""
    api, _, base, project = reviewers
    case = exits.SimpleNamespace(api=api, base=base, project=project)
    said = 0
    if word == "taken back":   # a person's pass; what stands after it is taken back is no pass
        exits.hold(project)
        api.put(line[0], json=exits.GOOD | dict(revision=0)).raise_for_status()
        said = 1
    assert words_of(case, form, "part.png") == exits.PASS
    ends = exits.DEFECT if word == "rejected" else exits.TAKEN_BACK
    with monkeypatch.context() as patch:
        at_the_beginning_of_the_moment(
            patch, lambda: api.put(line[0], json=ends | dict(revision=said)).raise_for_status(), after=after)
        found = words_of(case, form, "part.png")
    assert found == words_of(case, form, "part.png") == ("불합격" if word == "rejected" else exits.REVIEW)


@pytest.mark.parametrize("after", (False, True), ids=("before", "after"))
@pytest.mark.parametrize("form", LEDGER_FILES)
def test_a_reject_of_a_photo_as_the_comparison_begins_is_in_the_file(reviewers, monkeypatch, form, after):  # noqa: F811
    case = exits.Case(reviewers, monkeypatch).automatic()
    assert words_of(case, form, "part.png") == exits.PASS

    def reject():
        exits.stand.decide(case.api, case.run, exits.terminal(case.api, case.run), 1, "NG", 0,
                           override=True, visibleMs=600).raise_for_status()

    with monkeypatch.context() as patch:
        at_the_beginning_of_the_moment(patch, reject, after=after)
        found = words_of(case, form, "part.png")
    assert found == words_of(case, form, "part.png") == "불합격"


def test_the_file_of_an_inspection_is_not_opened_again_among_its_rows(reviewers, monkeypatch):  # noqa: F811
    """A second connection beside the read transaction waits for a writer, up to a quarter of a second for each file.
    What the passes ask of the file of their inspection is asked before that transaction and used by the first one."""
    case = judged(exits.Case(reviewers, monkeypatch), 3)
    url, asked, follows, begun = FILES["inspection"](case), [], carried.follows, leaving.Moment.__init__
    assert verdicts_of(case.api.get(url), "inspection") == [exits.PASS] * 3

    def moment(self, *args, **kwargs):
        begun(self, *args, **kwargs)
        asked.append("the rows")

    monkeypatch.setattr(leaving.Moment, "__init__", moment)
    monkeypatch.setattr(carried, "follows", lambda *args, **more: asked.append("asked") or follows(*args, **more))
    assert verdicts_of(case.api.get(url), "inspection") == [exits.PASS] * 3
    assert asked == ["asked", "the rows", "asked"]   # the last one compares, when every row is written
