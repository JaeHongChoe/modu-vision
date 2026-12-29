"""What is asked right before a copy becomes visible in an output folder (``live_copies.may_appear``).

The folder's mark is read once more, through the handle that the rename goes through. A copy that takes minutes was refused
at its start only, and the share can go away, or somebody can remove the mark, while its files are written. And what its passes
rest on is compared once more for all of them: they are asked one after the other, so the first can be none any more when the
last was asked. Every place that puts a file into a pass folder asks the same."""
import os

import pytest

from backend.api.v2 import (
    decision_records, inspection, inspection_folders as folders, live_copies as copies, model_binding, pass_stops, store,
)
from backend.tests.test_crosscheck_allowed_folders_2026_12_20 import isolated, local  # noqa: F401
from backend.tests.test_crosscheck_allowed_folders_round2_2026_12_22 import line, reject, sorted_pass  # noqa: F401
from backend.tests.test_crosscheck_paths import decide, shade, stop, until  # noqa: F401
from backend.tests.test_crosscheck_verdict import stored_evaluation_pass  # noqa: F401
from backend.tests.test_copy_folder_mark_2026_12_24 import again, due, export, exported, mark_of
from backend.tests.test_pass_copy_place_2026_12_22 import no_round_by_itself  # noqa: F401
from backend.tests.test_review_claude_allowed_folders_2026_12_22 import replace_folder

OTHER = "e" * 32


def planned(project):
    with decision_records.connection(store.v2_dir(project)) as db:
        return db.execute("select count(*) from mes.copy_files where published=0").fetchone()[0]


def everything(folder):
    return sorted(str(path.relative_to(folder)) for path in folder.rglob("*"))


def at_the_receipt(monkeypatch, happens):
    """``happens`` once, when every file of a per-verdict copy is written, planned and compared: only the rename is left."""
    written, done = copies.exported, []

    def last(*args, **kwargs):
        written(*args, **kwargs)
        if not done:
            done.append(True)
            happens()

    monkeypatch.setattr(copies, "exported", last)
    return done


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("word", ["OK", "NG"])
@pytest.mark.parametrize("now, code", [("gone", "copy_folder_missing"), ("another", "copy_folder_other")])
def test_a_mark_that_changed_while_the_files_were_written_stops_the_whole_copy(  # noqa: F811
        sorted_pass, monkeypatch, now, code, word):
    api, project, run, share, *_ = sorted_pass
    decide(api, run, api.get(run).json(), 1, word, 0, override=True).raise_for_status()   # a person's word: no lock is in play
    again(project)
    mark, before = share / "out" / folders.MARK, everything(share / "out")
    kept = mark.read_text(encoding="utf-8")

    def changes():
        if now == "gone":
            mark.unlink()
        else:
            mark.write_text(kept.replace(mark_of(share), OTHER), encoding="utf-8")

    with monkeypatch.context() as patch:
        done = at_the_receipt(patch, changes)
        refused = export(api, run)
    assert done and (refused.status_code, refused.json()["code"]) == (409, code), refused.text
    # The sentence is the one a start without the mark gets, and nothing of this copy is left in the folder or on record.
    at_the_start = export(api, run)
    assert (at_the_start.status_code, at_the_start.json()) == (409, refused.json())
    assert everything(share / "out") == [name for name in before if now == "another" or name != folders.MARK]
    assert planned(project) == 0
    mark.write_text(kept, encoding="utf-8")
    assert export(api, run).status_code == 200
    assert len(exported(share)) == (word == "OK")


@pytest.mark.usefixtures("opened_release")
def test_the_mark_is_read_through_the_handle_of_the_publication(sorted_pass, monkeypatch):  # noqa: F811
    """Another folder at the path says nothing about the one the files are renamed in, neither for it nor against it."""
    api, _, run, share, *_ = sorted_pass
    moved = []
    with monkeypatch.context() as patch:
        at_the_receipt(patch, lambda: moved.append(replace_folder(share / "out")))
        assert export(api, run).status_code == 200
    (away, back), = moved
    assert everything(share / "out") == [] and len(list(away.glob("*_복사 */합격/*.png"))) == 1
    back()


# ------------------------------------------------------------------ what the passes rest on

def weights(project):
    return model_binding.folder(project, "model") / "weights.bin"


def verdicts(api, run):
    return {row["name"]: row["verdict"] for row in api.get(run + "/photos").json()["items"]}


@pytest.fixture
def three(line):  # noqa: F811
    """Three photos the model passed by itself, each with its copy in the pass folder; the watch has ended."""
    api, project, run, share, *_ = line
    for number in range(3):
        (share / "in" / f"part{number}.png").write_bytes(shade(200 + number))
    until(lambda: len(list((share / "out" / "합격").glob("*.png"))) == 3)
    stop(api, run)
    return api, project, run, share


@pytest.mark.usefixtures("opened_release")
def test_other_model_files_after_the_last_photo_was_asked_stop_the_whole_copy(three, monkeypatch):
    api, project, run, share = three
    before = everything(share / "out")
    with monkeypatch.context() as patch:
        done = at_the_receipt(patch, lambda: weights(project).write_bytes(b"other files"))
        refused = export(api, run)
    assert done and (refused.status_code, refused.json()["code"]) == (409, "copy_results_changed"), refused.text
    assert everything(share / "out") == before and planned(project) == 0
    assert set(verdicts(api, run).values()) == {"REVIEW"}
    assert export(api, run).json()["copied"] == {"재검": 3}   # the next copy has the verdicts of now


@pytest.mark.usefixtures("opened_release")
def test_settings_that_cannot_be_read_any_more_stop_the_whole_copy(three, monkeypatch):
    api, project, run, share = three
    before = everything(share / "out")
    with monkeypatch.context() as patch:
        at_the_receipt(patch, lambda: patch.setattr(pass_stops, "settings_read", lambda project: False))
        refused = export(api, run)
    assert (refused.status_code, refused.json()["code"]) == (409, "copy_results_changed"), refused.text
    assert everything(share / "out") == before and planned(project) == 0


@pytest.mark.usefixtures("opened_release")
def test_the_files_are_compared_once_for_the_whole_copy(three, monkeypatch):
    """At the plan, at the last question to each photo, and when it becomes visible: never once for a file."""
    api, project, run, share = three
    compared, moments, whole = [], [], model_binding.fingerprint
    monkeypatch.setattr(model_binding, "fingerprint", lambda *args: compared.append(len(moments)) or whole(*args))
    show = copies.show

    def visible(*args):
        moments.append(True)
        show(*args)
        moments.append(True)

    monkeypatch.setattr(copies, "show", visible)
    assert export(api, run).json()["copied"] == {"합격": 3}
    assert compared.count(0) == 2 and compared.count(1) == 1, compared


@pytest.mark.usefixtures("opened_release")
def test_a_pass_of_a_person_does_not_wait_for_the_model(sorted_pass, monkeypatch):  # noqa: F811
    api, project, run, share, *_ = sorted_pass
    decide(api, run, api.get(run).json(), 1, "OK", 0, override=True).raise_for_status()
    with monkeypatch.context() as patch:
        done = at_the_receipt(patch, lambda: weights(project).write_bytes(b"other files"))
        assert export(api, run).status_code == 200
    assert done and len(exported(share)) == 1


# ------------------------------------------------------------------ the first publication of a watch

def at_the_rename(monkeypatch, happens):
    """``happens`` once, in the thread that is about to rename the staged file of a watch into the pass folder."""
    appear, done = copies.StagedCopy._appear, []

    def last(staged):
        if staged.label == copies.PASS and not done:
            done.append(True)
            happens()
        appear(staged)

    monkeypatch.setattr(copies.StagedCopy, "_appear", last)
    return done


@pytest.mark.usefixtures("opened_release")
def test_a_watch_publishes_no_pass_of_other_model_files(line, monkeypatch):  # noqa: F811
    api, project, run, share, *_ = line
    seen, replace = [], copies._rename

    def renamed(src, src_dir_fd, dst, dst_dir_fd, file=None):
        replace(src, src_dir_fd, dst, dst_dir_fd, file)
        seen.append(sorted(path.name for path in (share / "out" / "합격").glob("*.png")))

    done = at_the_rename(monkeypatch, lambda: weights(project).write_bytes(b"other files"))
    monkeypatch.setattr(copies, "_rename", renamed)
    (share / "in" / "part.png").write_bytes(shade(200))
    until(lambda: list((share / "out" / "재검").glob("*.png")))
    stop(api, run)
    assert done and not any(seen) and verdicts(api, run) == {"part.png": "REVIEW"}
    assert planned(project) == 0 and not [path for path in (share / "out").iterdir() if path.name.startswith(".")]


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("now", ["missing", "other"])
def test_a_watch_whose_folder_lost_its_mark_goes_on_judging_and_copies_later(line, monkeypatch, now):  # noqa: F811
    api, project, run, share, *_ = line
    mark = share / "out" / folders.MARK
    kept = mark.read_text(encoding="utf-8")
    done = at_the_rename(monkeypatch, lambda: mark.unlink() if now == "missing" else mark.write_text(
        kept.replace(mark_of(share), OTHER), encoding="utf-8"))
    (share / "in" / "part.png").write_bytes(shade(200))
    until(lambda: done and due(api, run) == {"검사": now})
    (share / "in" / "next.png").write_bytes(shade(210))
    until(lambda: api.get(run).json()["processed"] == 2)
    assert not list((share / "out").rglob("*.png")) and planned(project) == 0
    assert not [path for path in (share / "out").iterdir() if path.name.startswith(".")]
    mark.write_text(kept, encoding="utf-8")
    until(lambda: len(list((share / "out" / "합격").glob("*.png"))) == 2)
    until(lambda: due(api, run) is None)


# ------------------------------------------------------------------ a move into the pass folder

def at_the_move(monkeypatch, happens):
    into, done = copies._into, []

    def last(parent, name, places, target):
        if target == copies.PASS and not done:
            done.append(True)
            happens()
        return into(parent, name, places, target)

    monkeypatch.setattr(copies, "_into", last)
    return done


def compared(project):
    copies.compare(project, again=True)
    copies.settle(project, retry=True, wait=None, join=True)


@pytest.mark.usefixtures("opened_release")
def test_no_copy_goes_back_for_a_pass_whose_model_files_change_again(sorted_pass, monkeypatch):  # noqa: F811
    api, project, run, _, _, _, path = sorted_pass
    original, held = weights(project).read_bytes(), path.parents[1] / copies.REVIEW / path.name
    weights(project).write_bytes(b"other files")
    compared(project)
    assert held.exists() and not path.exists()
    weights(project).write_bytes(original)
    with monkeypatch.context() as patch:
        done = at_the_move(patch, lambda: weights(project).write_bytes(b"third"))
        compared(project)
    assert done and held.exists() and not path.exists() and copies.issues(project) is None
    weights(project).write_bytes(original)
    compared(project)
    assert path.exists() and not held.exists()


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("way", ["a later pass", "a hold that ended"])
def test_no_copy_goes_into_a_pass_folder_that_lost_its_mark(sorted_pass, monkeypatch, way):  # noqa: F811
    api, project, run, share, _, _, path = sorted_pass
    original, mark = weights(project).read_bytes(), share / "out" / folders.MARK
    if way == "a later pass":
        reject(api, run, project)
        held = path.parents[1] / copies.REJECT / path.name
    else:
        weights(project).write_bytes(b"other files")
        compared(project)
        held = path.parents[1] / copies.REVIEW / path.name
    assert held.exists() and not path.exists()
    kept = mark.read_text(encoding="utf-8")
    with monkeypatch.context() as patch:
        done = at_the_move(patch, mark.unlink)
        if way == "a later pass":
            decide(api, run, api.get(run).json(), 1, "OK", 1, override=True).raise_for_status()
            again(project)
        else:
            weights(project).write_bytes(original)
            compared(project)
    assert done and held.exists() and not path.exists()
    item, = copies.issues(project)["items"]
    assert (item["state"], item["folderChanged"], item["target"]) == ("waiting", True, copies.PASS)
    mark.write_text(kept, encoding="utf-8")
    again(project)
    assert path.exists() and not held.exists() and copies.issues(project) is None


def test_a_rename_into_the_pass_folder_that_nobody_asked_for_is_not_made(tmp_path):
    """``_into`` has no answer of its own: who moves a file there without the last question gets an error. Nor is the question
    of an earlier move left for it (``test_the_question_of_one_move_is_gone_after_it``)."""
    (tmp_path / copies.REVIEW).mkdir()
    (tmp_path / copies.REVIEW / "a.png").write_bytes(b"a")
    fd = os.open(tmp_path, os.O_RDONLY)
    try:
        with pytest.raises(AttributeError):
            copies._into(fd, "a.png", [copies.REVIEW], copies.PASS)
    finally:
        os.close(fd)
    assert (tmp_path / copies.REVIEW / "a.png").exists() and not (tmp_path / copies.PASS).exists()


@pytest.mark.usefixtures("opened_release")
def test_the_question_of_one_move_is_gone_after_it(sorted_pass, monkeypatch):  # noqa: F811
    """It was asked of one folder and of what one pass rested on. The next move in the same thread has to set its own."""
    _, project, run, *_, path = sorted_pass
    held, original = path.parents[1] / copies.REVIEW / path.name, weights(project).read_bytes()
    weights(project).write_bytes(b"other files")
    compared(project)
    assert held.exists() and not path.exists()
    weights(project).write_bytes(original)
    real, left = copies._move, []

    def move(project, row, known_pass):
        found = real(project, row, known_pass)
        left.append((row.get("target"), found[0], dict(vars(copies._question))))
        return found

    monkeypatch.setattr(copies, "_move", move)
    compared(project)
    assert path.exists() and (copies.PASS, copies.MOVED, {}) in left and not any(question for *_, question in left), left


def test_whoever_makes_a_copy_visible_has_to_say_which_folder_was_opened(tmp_path):
    """A rule that is skipped by leaving an argument out is no rule."""
    fd = os.open(tmp_path, os.O_RDONLY)
    (tmp_path / "stage").mkdir()
    try:
        for call in (lambda: copies.show(fd, "out", "stage", "shown"),
                     lambda: copies.show(fd, "out", "stage", "shown", None, rests=None),
                     lambda: copies.StagedCopy(None, None, tmp_path, 1, fd),
                     lambda: inspection.copy_watch_results(tmp_path, None, fd),
                     lambda: inspection.sorted_copy(tmp_path, "out", fd, project_name="검사", unprocessed=0)):
            with pytest.raises(TypeError, match="opened"):
                call()
    finally:
        os.close(fd)
    assert [path.name for path in tmp_path.iterdir()] == ["stage"]
