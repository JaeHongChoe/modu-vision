"""One reader of kept line photos (backend/kept_line_photos.py): wherever a photo lies, it is found, and nobody reads
the ledger's own table of photos beside it."""
import ast
from contextlib import closing
import hashlib
from io import BytesIO
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import threading
import time

import pytest
from PIL import Image

from backend import compare_readings, kept_line_photos, team_restore
from backend.api.v2 import carried, decision_records, line_inference, line_originals, operation_trends, store
from backend.api.v2.inspection_evidence import pixel_identity
from backend.kept_line_photos import (FOLDERS, PASSES, REVIEW, all_kept, kept_photo, kept_picture, photo_states,
                                      unverified_photo, which_kept)
from backend.tests.line_photos import damage, file_of, lose
from backend.tests.test_api_v2 import png
from backend.tests.test_line_originals import DAY, fresh, line, outcome  # noqa: F401
from backend.tests.test_team_server import team  # noqa: F401

ROOT = Path(__file__).parents[2]
PLACES = (REVIEW, PASSES, "arriving", "ledger")


def sha(data):
    return hashlib.sha256(data).hexdigest()


class Store:
    """A project's store with nothing in it but a ledger. SQLite names the ledger by its resolved path."""

    def __init__(self, root, monkeypatch):
        self.home, self.monkeypatch, self.waiting = root.resolve(), monkeypatch, {}
        self.path = self.home / decision_records.FILE
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("create table decisions(id text primary key, body text)")
        for name in FOLDERS.values():
            (self.home / name).mkdir()
        monkeypatch.setattr(kept_line_photos, "arriving", lambda home, digest: self.waiting.get((home, digest)))
        monkeypatch.setattr(kept_line_photos, "all_arriving",
                            lambda home: [digest for at, digest in self.waiting if at == home])

    def put(self, place, data):
        if place == "arriving":
            self.waiting[str(self.home), sha(data)] = data
        elif place == "ledger":
            with closing(sqlite3.connect(self.path)) as db, db:
                db.execute("create table if not exists field_images(digest text primary key, data blob not null)")
                db.execute("insert into field_images values(?,?)", (sha(data), data))
        else:
            (self.home / FOLDERS[place] / sha(data)).write_bytes(data)
        return sha(data)

    def open(self, how):
        if how == "alone":
            return closing(sqlite3.connect(self.path.as_uri() + "?mode=ro", uri=True))
        db = sqlite3.connect(":memory:", uri=True)
        db.execute("attach database ? as mes", (self.path.as_uri() + "?mode=ro",))
        return closing(db)


@pytest.fixture
def kept(tmp_path, monkeypatch):
    return Store(tmp_path, monkeypatch)


# ------------------------------------------------------------------ the two functions

@pytest.mark.parametrize("how", ["attached", "alone"])
@pytest.mark.parametrize("place", PLACES)
def test_a_photo_is_found_wherever_it_is_kept(kept, place, how):
    digest = kept.put(place, b"the photo")
    with kept.open(how) as db:
        assert kept_photo(db, digest) == b"the photo"
        assert which_kept(db, [digest])[digest].size == len(b"the photo")
        assert kept_photo(db, sha(b"another")) is None and which_kept(db, [sha(b"another"), None, ""]) == {}
        if how == "attached":
            db.execute("detach database mes")  # no statement is left open


def test_many_photos_are_asked_for_in_one_call(kept):
    everywhere = {kept.put(place, f"{place} {number}".encode()): len(f"{place} {number}")
                  for place in PLACES for number in range(450)}
    absent = [sha(str(number).encode()) for number in range(450)]
    with kept.open("attached") as db:
        found = which_kept(db, [*everywhere, *absent, *everywhere])
        assert {digest: photo.size for digest, photo in found.items()} == everywhere
        assert all_kept(db) == set(everywhere)
        with pytest.raises(TypeError):  # one digest would be read letter by letter, and answered with "not kept"
            which_kept(db, next(iter(everywhere)))


def test_an_empty_file_is_kept(kept):
    digest = kept.put(REVIEW, b"")
    with kept.open("alone") as db:
        assert digest in which_kept(db, [digest]) and kept_photo(db, digest) == b""


@pytest.mark.parametrize("place", PLACES)
def test_only_the_photo_itself_is_handed_over(kept, place):
    data, other = b"the photo", b"not it"
    digest = sha(data)
    if place == "arriving":
        kept.waiting[str(kept.home), digest] = other
    elif place == "ledger":
        kept.put(place, data)
        with closing(sqlite3.connect(kept.path)) as db, db:
            db.execute("update field_images set data=?", (other,))
    else:
        (kept.home / FOLDERS[place] / digest).write_bytes(other)
    with kept.open("attached") as db:
        assert digest in which_kept(db, [digest])
        assert kept_photo(db, digest) is None and kept_picture(db, digest) is None
        assert unverified_photo(db, digest) == other


@pytest.mark.parametrize("place", PLACES)
def test_the_same_picture_in_another_file_is_recognized(kept, place):
    """What hides a map during the second check, and tells a new photo from one seen before, compares pictures."""
    def saved(level):
        out = BytesIO()
        with Image.open(BytesIO(png(7))) as image:
            image.save(out, "PNG", compress_level=level)
        return out.getvalue()

    first, again = saved(0), saved(9)
    assert sha(first) != sha(again) and pixel_identity(first) == pixel_identity(again)
    digest, another = kept.put(place, first), kept.put(place, png(8))
    with kept.open("attached") as db:
        assert which_kept(db, [sha(again)]) == {}
        assert [d for d in all_kept(db) if kept_picture(db, d) == pixel_identity(again)] == [digest]
        assert kept_picture(db, another) not in (None, pixel_identity(again))
        assert kept_picture(db, sha(again)) is None
        assert kept_picture(db, kept.put(place, b"no picture")) is None


def test_what_became_of_a_photo_is_told_apart(kept):
    here = {place: kept.put(place, place.encode()) for place in PLACES}
    asked = {name: sha(name.encode()) for name in ("expired", "space", "missing", "kept", "never")}
    index = kept.home / kept_line_photos.FOLDER / kept_line_photos.INDEX
    with closing(sqlite3.connect(index)) as db, db:
        db.execute("create table photos(digest text primary key, state text)")
        db.executemany("insert into photos values(?,?)", [(asked[name], name) for name in asked if name != "never"])
    with kept.open("attached") as db:
        assert photo_states(db, [*here.values(), *asked.values()]) == {
            here[REVIEW]: "kept", here[PASSES]: "kept", here["arriving"]: "being_written", here["ledger"]: "in_ledger",
            asked["expired"]: "deleted", asked["space"]: "deleted", asked["missing"]: "missing", asked["kept"]: "missing",
            asked["never"]: "not_kept"}
        index.write_bytes(b"no database at all, and long enough to be told apart from an empty one" * 20)
        assert photo_states(db, [here[REVIEW], asked["never"]]) == {here[REVIEW]: "kept", asked["never"]: "unknown"}
        index.unlink()
        assert photo_states(db, [asked["expired"]]) == {asked["expired"]: "not_kept"}


@pytest.mark.parametrize("place", [REVIEW, PASSES])
def test_a_photo_that_is_being_deleted_is_gone_for_every_reader(kept, place):
    digest = kept.put(place, b"old")
    key = str(kept.home), digest
    kept_line_photos.going.add(key)
    try:
        with kept.open("attached") as db:
            assert kept_photo(db, digest) is None and which_kept(db, [digest]) == {} and all_kept(db) == set()
            assert photo_states(db, [digest]) == {digest: "deleted"}
    finally:
        kept_line_photos.going.discard(key)
    assert line_originals._going is kept_line_photos.going


def test_other_bytes_of_the_same_length_get_another_mark(kept):
    digest = kept.put(REVIEW, b"first")
    path = kept.home / FOLDERS[REVIEW] / digest
    with kept.open("attached") as db:
        before = which_kept(db, [digest])[digest]
        assert which_kept(db, [digest])[digest] == before
        path.write_bytes(b"other")
        os.utime(path, ns=(path.stat().st_atime_ns, path.stat().st_mtime_ns + 1))  # a coarse clock may not have moved
        after = which_kept(db, [digest])[digest]
    assert after.size == before.size and after.mark != before.mark


@pytest.mark.parametrize("place", [REVIEW, PASSES, "ledger"])
def test_a_copy_of_the_one_file_reads_photos_without_the_product(kept, tmp_path_factory, place):
    """deploy/upgrade runs copied tools of the new release on an installation that may not have this module."""
    digest = kept.put(place, b"the photo")
    tools = tmp_path_factory.mktemp("tools")
    shutil.copy(kept_line_photos.__file__, tools)
    code = ("import sys, sqlite3; sys.path.insert(0, sys.argv[1]); import kept_line_photos as photos;"
            "db = sqlite3.connect(sys.argv[2], uri=True);"
            "assert photos.kept_photo(db, sys.argv[3]) == b'the photo' and sys.argv[3] in photos.which_kept(db, sys.argv[3:]);"
            "assert photos.all_kept(db) == set(sys.argv[3:]) == set(photos.photo_states(db, sys.argv[3:]));"
            "assert not any(name.split('.')[0] == 'backend' for name in sys.modules)")
    subprocess.run([sys.executable, "-I", "-S", "-c", code, tools, kept.path.as_uri() + "?mode=ro", digest],
                   check=True, cwd=tools)


# ------------------------------------------------------------------ who asks, on a real line

@pytest.mark.usefixtures("opened_release")
def test_every_reader_of_this_product_finds_a_photo_that_is_a_file(line):  # noqa: F811
    review, passed, reject = line.send(png(1)), line.passed(png(2)), outcome(line, png(3), "reject")
    assert file_of(line.project, sha(png(1))).parent.name == "line-originals"
    assert file_of(line.project, sha(png(2))).parent.name == "line-passes"
    items = {png(1): review, png(2): passed, png(3): reject}
    with decision_records.connection(store.v2_dir(line.project)) as db:
        assert not db.execute("select 1 from mes.sqlite_master where name='field_images'").fetchall()
        assert set(which_kept(db, map(sha, items))) == set(map(sha, items)) == all_kept(db)
        assert line_inference.unreadable_photos(db, list(map(sha, items))) == set()
        for data, item in items.items():
            assert kept_photo(db, item["photoHash"]) == data
            assert operation_trends.evidence_url(line.pid, item, db)
            assert line_originals.state_of(store.v2_dir(line.project), item, ledger=db).state == "kept"
    assert all(line.photo(item).status_code == 200 for item in items.values())
    seen = []
    counts = compare_readings.replay(Path(line.project["project_dir"]), "model",
                                     lambda name, data: seen.append(data) or {}, lambda _: None)
    assert sorted(seen) == sorted(items) and counts["unavailable"] == 0


@pytest.mark.usefixtures("opened_release")
def test_the_queue_reads_a_replaced_photo_of_the_same_length_again(line):  # noqa: F811
    item = line.send(png(4))
    path = file_of(line.project, sha(png(4)))
    assert line.queue()[0].get("photoAvailable") is not False
    path.write_bytes(bytes(path.stat().st_size))
    os.utime(path, ns=(path.stat().st_atime_ns, path.stat().st_mtime_ns + 1))
    assert line.queue()[0]["photoAvailable"] is False
    assert line.photo(item).status_code == 409


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("sent_again", [True, False])
def test_a_pass_taken_back_can_be_decided_on_its_photo(line, monkeypatch, sent_again):  # noqa: F811
    """Whether the photo came again with the request or is only the file that was kept when it first came."""
    item = line.passed(png(5))
    assert file_of(line.project, sha(png(5))).parent.name == "line-passes"
    monkeypatch.setattr(line_inference, "contradicted", lambda *_, **__: True)
    line_inference.current_answer(line.project, item, data=png(5) if sent_again else None, name=item["name"])
    row, = line.queue()
    assert row["id"] == "line/" + item["decisionId"] and row.get("photoAvailable") is not False
    assert line.photo(item).status_code == 200
    assert [entry["reviewable"] for entry in carried.waiting(line.project)[1]["items"]] == [True]
    if not sent_again:  # the record keeps its mark, and the list says what is there
        lose(line.project, sha(png(5)))
        assert [entry["reviewable"] for entry in carried.waiting(line.project)[1]["items"]] == [False]


@pytest.mark.usefixtures("opened_release")
def test_the_states_of_a_photo_of_the_line(line, monkeypatch):  # noqa: F811
    def state(data):
        with decision_records.connection(store.v2_dir(line.project)) as db:
            return photo_states(db, [sha(data)])[sha(data)]

    release, write = threading.Event(), line_originals._write
    with monkeypatch.context() as slow:
        slow.setattr(line_originals, "_write", lambda *args: (release.wait(30), write(*args)))
        try:
            item = line.send(png(10))
            assert item["verdict"] == "재검" and state(png(10)) == "being_written"
            with decision_records.connection(store.v2_dir(line.project)) as db:
                assert sha(png(10)) in all_kept(db) and kept_photo(db, sha(png(10))) == png(10)
        finally:
            release.set()
        assert line_originals.drain()
    assert state(png(10)) == "kept"
    line.passed(png(11))
    assert line_originals.drain() and state(png(11)) == "kept"
    line.confirmed(png(15))
    assert line_originals.drain()
    line_originals.sweep(line.project, time.time() + 31 * DAY)
    assert state(png(15)) == "deleted" and state(png(10)) == "kept"
    assert state(png(11)) == "not_kept"  # a pass past its period leaves no row behind
    lose(line.project, sha(png(10)))
    assert state(png(10)) == "missing" and state(png(12)) == "not_kept"
    line.send(png(13))
    damage(line.project, sha(png(13)))
    with decision_records.connection(store.v2_dir(line.project)) as db:
        assert state(png(13)) == "kept" and kept_photo(db, sha(png(13))) is None


@pytest.mark.usefixtures("opened_release")
def test_a_restore_brings_both_histories_back_with_the_photos(line, tmp_path_factory):  # noqa: F811
    """The change of the keeping of line photos is in ``artifactAudit``, with a retention and an offset of its own, and
    the change of the share of second checks in ``accessHistory``."""
    item = line.send(png(14))
    saved = line.api.put(line.base + "/line-originals/settings", json=dict(
        days=40, gigabytes=None, passes=False, passDays=7, passGigabytes=None))
    assert saved.status_code == 200, saved.text
    with store.transaction(line.project) as state:
        state["artifactAuditOffset"] = 12
        state.setdefault("accessHistory", []).append(dict(event="second_check_changed", before=100, after=0))
    names = ("artifactAudit", "artifactAuditOffset", "accessHistory", "lineOriginals")
    before = {name: store.metadata(line.project)[0][name] for name in names}
    assert before["artifactAudit"][-1]["action"] == "set_line_originals"
    assert line_originals.drain()
    root = line.folder.parents[3]
    output = tmp_path_factory.mktemp("recovery")
    team_restore.migrate(root, str(root))
    team_restore.backup(root, output / "copy.tar.gz")
    team_restore.restore(output / "restored", output / "copy.tar.gz")
    home = output / "restored" / line.folder.parent.relative_to(root)
    after = store.metadata(dict(line.project, project_dir=str(home.parent)))[0]
    assert {name: after[name] for name in names} == before
    with decision_records.connection(home) as db:
        assert kept_photo(db, item["photoHash"]) == png(14)


# ------------------------------------------------------------------ nobody reads beside it

OWNER = "backend/kept_line_photos.py"
# The comparison of an update knows the names of the tables it leaves out, and reads none of them.
NAMES_IT = {("backend/upgrade_changes.py", None)}


def table_users(source):
    """The functions of a module that name the ledger's table of photos in a string that is no docstring."""
    tree, found = ast.parse(source), set()
    prose = {id(node.value) for node in ast.walk(tree) if isinstance(node, ast.Expr)}

    def visit(node, function):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            function = node.name
        if (isinstance(node, ast.Constant) and isinstance(node.value, str) and "field_images" in node.value.lower()
                and id(node) not in prose):
            found.add(function)
        for child in ast.iter_child_nodes(node):
            visit(child, function)

    visit(tree, None)
    return found


def test_only_the_reader_reads_the_table_of_photos():
    users = set()
    for path in (path for top in ("backend", "deploy", "scripts") for path in (ROOT / top).rglob("*.py")):
        name = path.relative_to(ROOT).as_posix()
        if name == OWNER or name.startswith("backend/tests/"):
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        if "field_images" in text.lower():
            users |= {(name, function) for function in table_users(text)} - NAMES_IT
    assert not users, ("These use the ledger's table of photos themselves and take a photo that is kept as a file for one "
                       f"that is not. Use {OWNER}: {sorted(users, key=str)}")


@pytest.mark.parametrize("read", [
    'db.execute("select data from mes.field_images where digest=?", (digest,))',
    'db.execute("SELECT data FROM mes.FIELD_IMAGES")',
    'db.execute(f"select digest from field_images where digest in ({marks})")',
    '"field_images" in tables(db)',
])
def test_the_search_finds_a_direct_read(read):
    assert table_users(f'def reader(db):\n    """About field_images."""\n    return {read}\n') == {"reader"}
    assert table_users('def reader(db):\n    """About field_images."""\n    # field_images\n') == set()


def test_a_slow_disk_cannot_block_an_old_record_or_silently_lose_its_picture(kept, monkeypatch):
    digest = kept.put(REVIEW, png(31))
    release, ended = threading.Event(), threading.Event()
    read = kept_line_photos._read

    def delayed(*args):
        try:
            release.wait(4)
            return read(*args)
        finally:
            ended.set()

    monkeypatch.setattr(kept_line_photos, "_read", delayed)
    with kept.open("attached") as db:
        try:
            with pytest.raises(TimeoutError):
                kept_picture(db, digest)
        finally:
            release.set()
            assert ended.wait(2)
        assert kept_picture(db, digest)
