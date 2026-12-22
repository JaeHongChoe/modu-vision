"""Third security review C, branch au-manual-a: a return whose work folder lies in the data folder.

The web service may write in the data folder and nowhere else; deploy/rollback runs as the installing account without
that limit. Linux only (name space, mount). Run in a copy of the branch; without its code the file is skipped. The
test states the safe behaviour last."""
import sys

import pytest

pytest.importorskip("backend.team_rollback", reason="the branch au-manual-a is not merged here")
if sys.platform != "linux":
    pytest.skip("deploy/rollback and the mount need Linux", allow_module_level=True)

from backend.tests.test_rollback_set_aside_2026_12_22 import backup, site, unattended  # noqa: E402,F401


def test_a_work_folder_written_by_the_service_decides_nothing(site):  # noqa: F811
    backup(site)
    outside = site.data.parent / "outside the data folder"
    planted = site.data / ".after-upgrade-planted"
    (planted / "in").mkdir(parents=True)
    (planted / outside.name).write_text("written by the service")
    work = site.data / ".rollback"
    work.mkdir()
    (work / "state").write_text(f"{site.head()} {site.previous} before.tar.gz\n{planted / 'in'}\n")
    (work / "names").write_bytes(f"../{outside.name}".encode() + b"\0")
    (work / "plan.json").write_text("[]")
    # Without a terminal and without --accept-set-aside a return has to be refused before anything is changed.
    done = unattended(site, mounted=[site.data])
    print(done.returncode, done.stdout[-1500:], done.stderr[-1500:])
    if "Operation not permitted" in done.stderr or "AssertionError" in done.stderr:
        pytest.fail("the mount of the test could not be made")
    assert not outside.exists() and done.returncode == 1 and "--accept-set-aside" in done.stderr
