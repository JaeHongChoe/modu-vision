"""Checks confined to proof at startup and return, and ownership of moved files."""
import ctypes
import errno
import os
from types import SimpleNamespace

from backend.api.v2 import inspection, live_copies as live
from backend.tests.test_copy_folders_follow_2026_12_23 import floor, team  # noqa: F401
from backend.tests.test_crosscheck_deletion_2026_12_24 import (  # noqa: F401
    NAME, drain, expect, move, publish, pytestmark, site,
)


# DC01, by the coordinator's ruling (R174, B1): a start does not read every pass file. It leaves the edited file alone, and
# the next request for the copy names it.
def test_start_compares_the_pass_file_as_well_as_the_label(floor, monkeypatch):  # noqa: F811
    part = floor.copied("watch")
    floor.say(part, "OK")
    floor.check(part, live.PASS)
    drain()
    photo, = floor.out.rglob("*.png")
    photo.write_bytes(b"edited")
    compared = []
    compare = live._compare

    def observe(project, state, where, *args, **kwargs):
        result = compare(project, state, where, *args, **kwargs)
        if where == "1" and state is not None:
            compared.append(result)
        return result

    monkeypatch.setattr(live, "_compare", observe)
    live.settle(floor.project, start=True, retry=True, wait=None)
    drain()
    assert compared and compared[-1] is not None and floor.said(part) == live.PASS
    assert photo.read_bytes() == b"edited" and floor.issues() is None
    floor.say(part, "OK")
    live.settle(floor.project, wait=None, join=True)
    drain()
    assert floor.issues() == (0, 1, [("waiting", live.PASS, live.PASS)]) and photo.read_bytes() == b"edited"


def test_return_does_not_take_location_for_a_verdict(site, monkeypatch):  # noqa: F811
    from backend.tests.test_return_copies_2026_12_24 import Return, name

    # Both old verdicts are absent. Only the first old receipt says pass.
    made = Return(site, monkeypatch, {1: (None, live.PASS), 2: (None, None)})
    asked, told, written = made.back()
    assert made.places(2) == [live.REVIEW] and name(2) in asked
    expect(live.PASS not in made.places(1) or name(1) in asked, (asked, told, written))


def copy_only_volume(monkeypatch, write):
    def unsupported(*args, **kwargs):
        raise OSError(errno.ENOTSUP, "no links")

    local = SimpleNamespace(**vars(os))
    local.link, local.write = unsupported, write
    monkeypatch.setattr(live, "_renameat2", None)
    monkeypatch.setattr(live, "os", local)


# DC03, by the coordinator's ruling (R174, B2): without the kernel's refusal and without second names only a name that is
# made where there is none never replaces a file, so the unfinished file can be seen. The server does not call it a pass.
def test_copy_fallback_publishes_only_complete_passes(site, monkeypatch):  # noqa: F811
    source = publish(site)
    original = source.read_bytes()
    dest = site.out / live.PASS / NAME
    seen, tried, full = [], [], []

    def write(fd, chunk):
        if full:
            os.write(fd, chunk[:1])
            raise OSError(full.pop(), "full")
        seen.append((dest.exists() and dest.read_bytes(), site.recorded()))
        return os.write(fd, chunk)

    copy_only_volume(monkeypatch, write)
    link = live.os.link
    monkeypatch.setattr(live, "_renameat2", lambda *args: tried.append("kernel") or ctypes.set_errno(errno.ENOSYS) or -1)
    monkeypatch.setattr(live.os, "link", lambda *args, **kwargs: tried.append("second name") or link(*args, **kwargs))
    # A name that is taken is not replaced, and the copy keeps its place.
    dest.parent.mkdir(exist_ok=True)
    dest.write_bytes(b"another file")
    assert move(site, live.PASS)[:2] == (live.FAILED, live.TAKEN) and dest.read_bytes() == b"another file"
    dest.unlink()
    # A copy that fails leaves nothing unfinished.
    full.append(errno.ENOSPC)
    assert move(site, live.PASS)[0] == live.FAILED and not full and not dest.exists() and source.read_bytes() == original
    drain()
    seen.clear()
    tried.clear()
    result = move(site, live.PASS)
    drain()
    assert result[0] == live.MOVED and dest.read_bytes() == original and site.recorded() == [f"{live.PASS}/{NAME}"]
    assert tried == ["kernel", "second name"]
    assert seen == [(b"", [f"{live.REVIEW}/{NAME}"])], "the record has it in its old folder until the bytes were compared"


def test_return_moves_only_the_file_it_compared(site, monkeypatch):  # noqa: F811
    from backend.api.v2 import return_copies

    source = publish(site, live.PASS)
    saved = site.out / "original"
    real = inspection.child_directory

    def open_after_save(parent, label):
        if label == live.REJECT and not saved.exists():
            source.rename(saved)
            source.write_bytes(b"another file")
        return real(parent, label)

    monkeypatch.setattr(inspection, "child_directory", open_after_save)
    row = dict(run="a" * 32, pid=1, snapshot="", output="보관함", file=NAME, target=live.REJECT, project="sample")
    result = return_copies.leave(site.data, {"보관함": str(site.out)}, row, look=False)
    drain()
    assert saved.read_bytes() == b"original"
    expect(source.exists() and source.read_bytes() == b"another file", result)


def test_failed_copy_removes_only_its_own_output(site, monkeypatch):  # noqa: F811
    source = publish(site, live.REVIEW)
    dest = site.out / live.REJECT / NAME
    saved = site.out / "unfinished"

    def full(fd, chunk):
        assert os.path.samestat(os.fstat(fd), dest.stat())
        dest.rename(saved)
        dest.write_bytes(b"another file")
        raise OSError(errno.ENOSPC, "full")

    copy_only_volume(monkeypatch, full)
    result = move(site, live.REJECT)
    drain()
    assert result[0] == live.FAILED and saved.exists() and source.is_file()
    expect(dest.exists() and dest.read_bytes() == b"another file", result)
