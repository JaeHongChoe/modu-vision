"""The files of ended passes leave the pass folder before anything else is done for them (R221).

All of them leave by renames, then each is compared with its photo and recorded. What is known before the first rename is on the
disk once for the whole set, so that a stop at any point loses no file and nothing that a person has to be told."""
import os
import sqlite3
from contextlib import closing

import pytest

from backend.api.v2 import decision_records, inspection, live_copies as copies, model_binding, store
from backend.tests.test_copy_folder_mark_2026_12_24 import again, export, exported
from backend.tests.test_crosscheck_allowed_folders_2026_12_20 import isolated, local  # noqa: F401
from backend.tests.test_crosscheck_allowed_folders_round2_2026_12_22 import line  # noqa: F401
from backend.tests.test_crosscheck_paths import decide, shade, stop, until
from backend.tests.test_crosscheck_verdict import stored_evaluation_pass  # noqa: F401
from backend.tests.test_pass_copy_place_2026_12_22 import no_round_by_itself  # noqa: F401
from backend.tests.test_replaced_copy_2026_12_25 import saved_again

pytestmark = pytest.mark.usefixtures("opened_release")   # the files are passes of the model alone

PASS, REJECT, REVIEW = copies.FOLDERS
PARTS = 5


class Cut(BaseException):
    """The service stops here."""


class Floor:
    def __init__(self, line, kind):  # noqa: F811
        self.api, self.project, self.run, share, *_ = line
        for number in range(PARTS):
            (share / "in" / f"p{number}.png").write_bytes(shade(200 + number))
        until(lambda: len(list((share / "out" / PASS).glob("*.png"))) == PARTS, 60)
        stop(self.api, self.run)
        files, self.publication = list((share / "out" / PASS).glob("*.png")), ""
        if kind == "export":
            for path in files:   # only the per-verdict copy is left
                path.unlink()
            with self.ledger() as db:
                db.execute("delete from mes.copy_files")
            export(self.api, self.run).raise_for_status()
            files = exported(share)
            self.publication = files[0].parents[1].name
        self.files = sorted(files, key=lambda path: path.name)
        self.root = self.files[0].parents[1]
        assert len(self.files) == PARTS

    def ledger(self):
        return decision_records.connection(store.v2_dir(self.project))

    def ends(self):
        """What all these passes rest on is not what it was."""
        model_binding.folder(self.project, "model").joinpath("weights.bin").write_bytes(b"other files")

    def lies(self):
        return {folder: sorted(path.name for path in (self.root / folder).glob("*")) if (self.root / folder).is_dir() else []
                for folder in copies.FOLDERS}

    def queue(self, *columns):
        with self.ledger() as db:
            return db.execute(f"""select {','.join(columns)} from mes.live_copy_returns where publication=? order by name""",
                              (self.publication,)).fetchall()

    def labels(self):
        """Where the list, and the receipt of the inspection, say that each file lies."""
        with self.ledger() as db:
            listed = [row[0] for row in db.execute("select label from mes.copy_files where snapshot=? order by pid", (self.publication,))]
        with closing(sqlite3.connect(inspection.home(self.project) / self.run.split("/")[-1] / "run.sqlite")) as db:
            receipt = [row[0] for row in db.execute(*(("select label from export_copies where snapshot=? order by pid", (self.publication,))
                                                      if self.publication else ("select copiedLabel from snapshots order by pid",)))]
        return listed, receipt

    def reject(self, monkeypatch, word="NG"):
        """The drive refuses the first move, including its fallback. The test runs the next round."""
        refused = set()

        def unavailable(source, *args, **kwargs):
            refused.add(source)
            raise PermissionError("output drive is read-only")

        with monkeypatch.context() as patch:
            patch.setattr(copies, "_rename", unavailable)
            patch.setattr(copies, "settle", lambda *args, **kwargs: 0)
            for row in self.api.get(self.run + "/photos").json()["items"]:
                decide(self.api, self.run, self.api.get(self.run).json(), row["id"], word, row["decisionRevision"],
                       override=True, visibleMs=700).raise_for_status()
        assert refused == {path.name for path in self.files}

    def told(self):
        found = copies.issues(self.project)
        # (The watch's own files were taken away for the per-verdict copy, and that is told of them.)
        return [(item["state"], item.get("place")) for item in found["items"]
                if item["publication"] == self.publication] if found else []


@pytest.fixture(params=["watch", "export"])
def floor(line, request):  # noqa: F811
    return Floor(line, request.param)


def test_every_file_is_out_before_one_is_read_or_recorded(floor, monkeypatch):
    events, planned = [], []
    replace, digest, record = copies._rename, copies.file_digest, copies._record

    def renamed(source, src_dir_fd, target, dst_dir_fd, file=None):
        if source in {path.name for path in floor.files}:
            if not events:
                planned.extend(floor.queue("leaves", "leftAt"))
            events.append("out")
        return replace(source, src_dir_fd, target, dst_dir_fd, file)

    floor.ends()
    monkeypatch.setattr(copies, "_rename", renamed)
    monkeypatch.setattr(copies, "file_digest", lambda *args: events.append("read") or digest(*args))
    monkeypatch.setattr(copies, "_record", lambda *args: events.append("record") or record(*args))
    again(floor.project)
    assert events[:PARTS] == ["out"] * PARTS and events.count("out") == PARTS and {"read", "record"} <= set(events), events
    # What a stop from here on needs was on the disk before the first rename, for all of them.
    assert planned == [(f"{REVIEW}/{path.name}", None) for path in floor.files]
    assert floor.lies() == {PASS: [], REJECT: [], REVIEW: [path.name for path in floor.files]}
    assert floor.labels() == ([REVIEW] * PARTS,) * 2
    assert floor.told() == []
    assert floor.queue("state", "leaves", "leftAt") == [("moved", None, None)] * PARTS


def cut_at(patch, point):
    """The service stops at this point: nothing after it is carried out."""
    stopped, in_time, seen = [], copies._in_time, []

    def cut(*_, **__):
        stopped.append(True)
        raise Cut

    def waited(*args, **kwargs):
        found = in_time(*args, **kwargs)
        if stopped:
            raise Cut   # what stopped in the thread of a folder stopped as a whole
        return found

    def nth(name, count, holder=copies):
        real = getattr(holder, name)

        def counted(*args, **kwargs):
            seen.append(name)
            return cut() if len(seen) == count else real(*args, **kwargs)
        patch.setattr(holder, name, counted)

    patch.setattr(copies, "_in_time", waited)
    if point == "before the set is written":
        patch.setattr(copies, "_ways_out", cut)
    elif point == "before the first rename":
        patch.setattr(copies, "_go_out", cut)
    elif point == "among the renames":
        nth("_rename", 3, copies)
    elif point == "before the drive has the renames":
        patch.setattr(copies, "_flush", cut)
    elif point == "before the first record":
        patch.setattr(copies, "_record_left", cut)
    elif point == "among the records":
        nth("_record", 3)
    else:
        patch.setattr(copies, "RECORDED_AT_ONCE", 2)
        nth("_record_left", 2)
    return stopped


POINTS = ["before the set is written", "before the first rename", "among the renames", "before the drive has the renames",
          "before the first record", "among the records", "between two groups of records"]


@pytest.mark.parametrize("point", POINTS)
def test_a_stop_at_any_point_loses_nothing(floor, monkeypatch, point):
    """One of the files does not hold its photo any more: that is told after the stop as well."""
    odd = floor.files[-1]
    saved_again(odd)
    floor.ends()
    with monkeypatch.context() as patch:
        stopped = cut_at(patch, point)
        with pytest.raises(Cut):
            again(floor.project)
        assert stopped
    out = len(floor.lies()[PASS])
    assert out == {"before the set is written": PARTS, "before the first rename": PARTS, "among the renames": PARTS - 2}.get(point, 0)
    copies._passes.clear()
    again(floor.project, start=True)
    found = floor.lies()
    kept, = (name for name in found[REVIEW] if "합격에서_옮김" in name)
    assert found == {PASS: [], REJECT: [], REVIEW: sorted([path.name for path in floor.files[:-1]] + [kept])}
    assert (floor.root / REVIEW / kept).read_bytes() == shade(12)
    assert floor.told() == [("replaced", REVIEW)]
    assert floor.queue("state", "leaves", "leftAt") == [("moved", None, None)] * (PARTS - 1) + [("gone", None, None)]
    assert floor.labels() == ([REVIEW] * (PARTS - 1) + [PASS],) * 2   # nobody says that this photo lies in 재검
    again(floor.project, start=True)
    assert floor.lies() == found and floor.told() == [("replaced", REVIEW)]


@pytest.mark.parametrize("point", POINTS)
def test_a_stop_while_the_copies_of_an_earlier_release_leave(floor, monkeypatch, point):
    """The passes of the model alone end with the release (docs/rebuild/design-release-locks-2026-12-23.md, D7): wherever its
    first start stops, no file is lost, none is brought back, and the next start ends what was begun."""
    from backend import release_gate

    monkeypatch.setattr(release_gate, "AUTOMATIC_PASS", False)
    monkeypatch.setattr(release_gate, "LINE", False)
    names = [path.name for path in floor.files]
    before = {path.name: path.read_bytes() for path in floor.files}
    with monkeypatch.context() as patch:
        stopped = cut_at(patch, point)
        with pytest.raises(Cut):
            again(floor.project)
        assert stopped
    cut = floor.lies()
    assert sorted(cut[PASS] + cut[REVIEW]) == names and cut[REJECT] == []
    copies._passes.clear()
    for _ in range(2):
        again(floor.project, start=True)
        assert floor.lies() == {PASS: [], REJECT: [], REVIEW: names}
        assert {name: (floor.root / REVIEW / name).read_bytes() for name in names} == before
        assert floor.labels() == ([REVIEW] * PARTS,) * 2 and floor.told() == []


@pytest.mark.parametrize("cut", [False, True])
@pytest.mark.parametrize("same", [False, True])
def test_a_name_that_another_file_has_there_keeps_both(floor, monkeypatch, same, cut):
    mine, others = floor.files[0], floor.files[0].read_bytes() if floor.files else b""
    (floor.root / REVIEW).mkdir(exist_ok=True)
    (floor.root / REVIEW / mine.name).write_bytes(others if same else shade(12))
    floor.ends()
    if cut:
        with monkeypatch.context() as patch:
            cut_at(patch, "before the first record")
            with pytest.raises(Cut):
                again(floor.project)
        assert floor.lies()[PASS] == []
        copies._passes.clear()
    again(floor.project, start=cut)
    found = floor.lies()
    assert found[PASS] == [] and len(found[REVIEW]) == PARTS + (not same)
    assert sorted((floor.root / REVIEW / name).read_bytes() == others for name in found[REVIEW]) == [False] * (len(found[REVIEW]) - 1) + [True]
    assert floor.labels() == ([REVIEW] * PARTS,) * 2
    assert floor.told() == ([] if same else [("noted", REVIEW)])
    assert (floor.root / REVIEW / mine.name).read_bytes() == (others if same else shade(12))


def test_a_reject_folder_that_takes_nothing_holds_no_file_in_the_pass_folder(floor, monkeypatch):
    floor.reject(monkeypatch)
    (floor.root / REJECT).mkdir(exist_ok=True)
    replace, closed = copies._rename, [True]

    def renamed(source, src_dir_fd, target, dst_dir_fd, file=None):
        if closed and os.path.samestat(os.fstat(dst_dir_fd), os.stat(floor.root / REJECT)):
            raise PermissionError("no")
        return replace(source, src_dir_fd, target, dst_dir_fd, file)

    monkeypatch.setattr(copies, "_rename", renamed)
    again(floor.project)
    names = [path.name for path in floor.files]
    assert floor.lies() == {PASS: [], REJECT: [], REVIEW: names}
    assert floor.told() == [("waiting", REVIEW)] * PARTS   # they belong in 불합격
    closed.clear()
    again(floor.project)
    assert floor.lies() == {PASS: [], REJECT: names, REVIEW: []} and floor.told() == []
    assert floor.labels() == ([REJECT] * PARTS,) * 2


def test_a_pass_that_stands_again_before_its_turn_stays(floor, monkeypatch):
    weights = model_binding.folder(floor.project, "model") / "weights.bin"
    original, go_out = weights.read_bytes(), copies._go_out
    floor.ends()
    monkeypatch.setattr(copies, "_go_out", lambda *args: weights.write_bytes(original) and go_out(*args))
    again(floor.project)
    assert floor.lies()[PASS] == [path.name for path in floor.files] and floor.told() == []
    assert floor.labels() == ([PASS] * PARTS,) * 2 and floor.queue("leaves") == [(None,)] * PARTS


def test_no_file_leaves_for_a_pass_that_stands_again_before_its_turn(floor, monkeypatch):
    """Not for a moment: whoever takes good parts from the folder just then would miss one."""
    weights = model_binding.folder(floor.project, "model") / "weights.bin"
    original, go_out, replace, moved, asked = weights.read_bytes(), copies._go_out, copies._rename, [], []

    def renamed(source, src_dir_fd, target, dst_dir_fd, file=None):
        if source in {path.name for path in floor.files}:
            moved.append(source)
        return replace(source, src_dir_fd, target, dst_dir_fd, file)

    floor.ends()
    monkeypatch.setattr(copies, "_rename", renamed)
    monkeypatch.setattr(copies, "_go_out", lambda *args: asked.append(weights.write_bytes(original)) or go_out(*args))
    again(floor.project)
    assert asked and moved == [] and floor.lies()[PASS] == [path.name for path in floor.files]


def test_a_pass_that_stands_again_after_the_stop_goes_back_without_a_finding(floor, monkeypatch):
    """The server took the files out itself: that is on record, so none counts as found in another folder."""
    weights = model_binding.folder(floor.project, "model") / "weights.bin"
    original = weights.read_bytes()
    floor.ends()
    with monkeypatch.context() as patch:
        cut_at(patch, "before the first record")
        with pytest.raises(Cut):
            again(floor.project)
    assert floor.lies()[PASS] == []
    copies._passes.clear()
    weights.write_bytes(original)
    again(floor.project, start=True)
    assert floor.lies()[PASS] == [path.name for path in floor.files] and floor.told() == []
    assert floor.labels() == ([PASS] * PARTS,) * 2


def test_a_file_taken_before_its_turn_is_reported_and_the_others_leave(floor, monkeypatch):
    floor.reject(monkeypatch)
    floor.files[2].unlink()
    again(floor.project)
    assert floor.lies() == {PASS: [], REJECT: [path.name for path in floor.files if path != floor.files[2]], REVIEW: []}
    assert [state for state, _ in floor.told()] == ["missing"]


def test_a_person_sees_how_many_are_left_in_the_pass_folder(floor, monkeypatch):
    """The number falls with the files, not with what is recorded about them; a file that is out and only waits for its record
    is no notice."""
    seen, replace, together = [], copies._rename, copies._record_left

    def told():
        found = copies.issues(floor.project)
        seen.append(found and (found["inPassFolder"], found["waiting"], {item["place"] for item in found["items"]}))

    def renamed(source, src_dir_fd, target, dst_dir_fd, file=None):
        if source == floor.files[0].name:
            told()
        return replace(source, src_dir_fd, target, dst_dir_fd, file)

    floor.ends()
    monkeypatch.setattr(copies, "_rename", renamed)
    monkeypatch.setattr(copies, "_record_left", lambda *args: told() or together(*args))
    again(floor.project)
    assert seen[0] == (PARTS, PARTS, {PASS}) and seen[1:] and set(seen[1:]) == {None}, seen
    assert copies.issues(floor.project) is None


def test_a_file_that_waits_in_the_review_folder_is_not_counted_as_in_the_pass_folder(floor, monkeypatch):
    floor.reject(monkeypatch)
    (floor.root / REJECT).mkdir(exist_ok=True)
    replace = copies._rename

    def renamed(source, src_dir_fd, target, dst_dir_fd, file=None):
        if os.path.samestat(os.fstat(dst_dir_fd), os.stat(floor.root / REJECT)):
            raise PermissionError("no")
        return replace(source, src_dir_fd, target, dst_dir_fd, file)

    monkeypatch.setattr(copies, "_rename", renamed)
    again(floor.project)
    found = copies.issues(floor.project)
    assert found["waiting"] == PARTS and found["inPassFolder"] == 0
