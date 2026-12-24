"""What leaves the system as a file is one moment: whatever decides a pass changed while the file was written, the file
that is handed out says what a new one says, or there is none."""
import csv
import io
import json

import pytest

from backend.api.v2 import carried, decision_records, inspection, leaving, model_binding, store
from backend.tests import test_one_verdict_at_every_exit as exits
from backend.tests.test_a_report_is_one_moment_2026_12_25 import judged
from backend.tests.test_api_v2 import server  # noqa: F401
from backend.tests.test_one_verdict_at_every_exit import reviewers, stored_evaluation_pass, team  # noqa: F401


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
    from contextlib import closing
    import sqlite3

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
        exits.stand.decide(case.api, case.run, exits.terminal(case.api, case.run), 1, "NG", 0).raise_for_status()

    assert held(True, another) and not held(False, another)
    assert not held(True, said)
