"""The joined result of the full regression (``scripts/ci/outcomes.py``) tells every test that no lane ran, and the fast lane
starts nothing that it cannot finish (``docs/rebuild/late-requests-second-2026-12-30.md``, sixth to eighth reading)."""
import getpass
import json
import os
from pathlib import Path
import platform
import re
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ElementTree

import pytest
import yaml

from scripts.ci import outcomes, record, related_checks, suite

ROOT = Path(__file__).parents[2]
ENGINE = "MODU_" + "GETITUNE_PYTHON"
FILE = "backend/tests/test_use.py"
ONLY_THERE = f"import os\nif not os.getenv('{ENGINE}'): pytest.skip('no engine', allow_module_level=True)\n"


def workflow(name):
    return yaml.safe_load((ROOT / ".github/workflows" / name).read_text(encoding="utf-8"))


@pytest.fixture
def lanes(tmp_path, monkeypatch):
    """Run a small tree as the processor lane and the engine lane do, and join what they leave."""
    monkeypatch.setattr(outcomes, "LANES", dict(backend=(1, 1), engine=(1, 1)))
    root, results = tmp_path / "tree", tmp_path / "results"
    (root / "backend/tests").mkdir(parents=True)
    (root / "backend/pytest.ini").write_text("[pytest]\n")
    env = {key: value for key, value in os.environ.items() if not key.startswith(("MODU_", "MV_", "PYTEST_"))}

    def run(source, listed=None, engine=True):
        (root / FILE).write_text("import pytest\n" + source, encoding="utf-8")
        for lane, more in (("backend", {}), ("engine", {ENGINE: sys.executable})):
            if lane == "backend" or engine:
                subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", FILE, "-p", "scripts.ci.record",
                                "--record", str(results / f"outcomes-{lane}" / "0.xml")], cwd=root, capture_output=True,
                               env=dict(env, PYTHONPATH=str(ROOT), GITHUB_RUN_ATTEMPT=os.environ.get("GITHUB_RUN_ATTEMPT", "1"), **more))
        lines, good = outcomes.report(results, root, listed or {})
        rows = (line.partition("    ") for line in lines if line.startswith("backend/"))
        return {test: frozenset(why[1:-1].split("] [")) if why else "" for test, _, why in rows}, good, "\n".join(lines)
    return run


@pytest.mark.parametrize("source, told", [
    ("def test_it():\n    pytest.skip('waiting')\n    assert False\n", ["test_it"]),                                       # Q53
    ("@pytest.mark.skip\ndef test_it(): assert False\n", ["test_it"]),                                                     # Q54
    (ONLY_THERE + "def test_one(): pass\n@pytest.mark.skipif(True, reason='waiting')\ndef test_it(): pass\n", ["test_it"]),   # Q56
    ("import shutil\ndef test_it():\n    if not shutil.which('no-such-tool'): pytest.skip('no tool')\n", ["test_it"]),
    ("def later(): pytest.skip('no')\nclass TestThat:\n    @pytest.mark.parametrize('a', ['x.y', 'z::w'])\n    def test_it(self, a):\n"
     "        if a == 'x.y': later()\n", ["TestThat::test_it[x.y]"]),
    ("@pytest.mark.xfail(run=False)\ndef test_it(): assert False\n", ["test_it"]),
    ("pytest.skip('gone', allow_module_level=True)\n", [""]),
    (ONLY_THERE + "def test_it(): pass\n", []),
    (f"import os\ndef test_it():\n    if not os.getenv('{ENGINE}'): pytest.skip('no engine')\n    assert False\n", []),
    ("@pytest.mark.xfail(strict=True)\ndef test_it(): assert False\n", []),
    ("@pytest.fixture\ndef broken(): assert False\ndef test_it(broken): pass\n", ["test_it"]),
    ("import functools\ndef closed(test):\n    @functools.wraps(test)\n    def inner(): pass\n    return inner\n@closed\ndef test_it(): pass\n", ["test_it"]),
    ("import unittest\nfrom unittest import mock\nclass TestThat(unittest.TestCase):\n    @mock.patch('os.getcwd')\n    def test_it(self, _): pass\n"
     "class TestOther:\n    def test_it(self): pass\n", []),
], ids=["body", "bare mark", "module opens", "a tool", "a helper", "never started", "whole file", "engine", "fails there", "expected",
        "error", "never called", "decorated"])
def test_a_test_that_no_lane_ran_is_told(lanes, source, told):
    names = ["::".join(filter(None, [FILE, name])) for name in told]
    found, good, text = lanes(source)
    assert list(found) == names and good is not bool(told), text
    assert ("NOT every test" in text) is bool(told)
    if told:
        assert lanes(source, found)[:2] == ({}, True), "named on the list with its reason"
        other, good, text = lanes(source, dict.fromkeys(names, "needs a GPU"))
        assert list(other) == names and not good and all(f"it says [needs a GPU], and what happens is {outcomes._told(found[name])}" in text for name in names)


TWICE = """@pytest.mark.parametrize('c', ['1'])
@pytest.mark.parametrize('b', ['y-z', 'z'])
@pytest.mark.parametrize('a', ['x', 'x-y'])
"""


@pytest.mark.parametrize("source, name", [
    (TWICE + "def test_it(a, b, c): pass\n", "test_it"),
    ("class TestThat:\n" + "".join(f"    {line}\n" for line in TWICE.splitlines()) + "    def test_it(self, a, b, c): pass\n", "TestThat::test_it"),
], ids=["function", "class"])
def test_two_tests_with_one_name_are_refused_and_named(lanes, tmp_path, source, name):
    """Three stacked decorators. All four combinations pass, and still two of them cannot be told apart."""
    name = f"{FILE}::{name}[x-y-z-1]"
    found, good, text = lanes(source)
    assert not good and "Two collected tests have one name" in text and list(found) == [name]
    assert "('x', 'y-z', '1') and ('x-y', 'z', '1')" in text
    assert not lanes(source, {name: "waiting"})[1], "no line of the list covers it"
    # The real conftest ends the collection. Nothing runs.
    done = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "-p", "backend.conftest", FILE], cwd=tmp_path / "tree",
                          env=dict(os.environ, PYTHONPATH=str(ROOT)), capture_output=True, encoding="utf-8")
    assert done.returncode == pytest.ExitCode.USAGE_ERROR and "passed" not in done.stdout
    assert "('x', 'y-z', '1') and ('x-y', 'z', '1')" in done.stdout + done.stderr


def test_one_test_that_is_chosen_twice_is_no_second_test(lanes, tmp_path):
    assert lanes("@pytest.mark.parametrize('a', ['x', 'x'])\ndef test_it(a): pass\n")[1]   # pytest numbers these itself
    done = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "-p", "backend.conftest", "--keep-duplicates", FILE,
                           FILE + "::test_it"], cwd=tmp_path / "tree", env=dict(os.environ, PYTHONPATH=str(ROOT)), capture_output=True, encoding="utf-8")
    assert done.returncode == 0, done.stdout + done.stderr


def test_every_folder_of_tests_refuses_two_tests_with_one_name():
    for path in ("backend/conftest.py", "integrations/tests/conftest.py"):
        assert "        refuse_doubled(items)\n" in "    " + (ROOT / path).read_text(encoding="utf-8").replace("\n", "\n    "), path


UNKNOWN = frozenset(["its own function cannot be identified"])
OPAQUE = "def opaque(test):\n    def check(*a): return test(*a)\n    return check\n"


@pytest.mark.parametrize("source, name", [
    (OPAQUE + "class TestThat:\n    @opaque\n    def test_it(self): pass\n", "TestThat::test_it"),
    ("class TestThat:\n    def opaque(test):\n        def check(self): pass\n        return check\n    @opaque\n    def test_it(self): pass\n", "TestThat::test_it"),
    ("def opaque(test):\n    def test_it(): pass\n    return test_it\n@opaque\ndef test_it(): pass\n", "test_it"),
    ("def check(): pass\ndef opaque(test): return check\n@opaque\ndef test_it(): pass\n", "test_it"),
    (OPAQUE + "@opaque\n@pytest.mark.parametrize('a', [1])\ndef test_it(): pass\n", "test_it"),
    ("import functools\n" + OPAQUE + "def linked(test):\n    @functools.wraps(test)\n    def inner(): return test()\n    return inner\n"
     "@linked\n@opaque\ndef test_it(): pass\n", "test_it"),
    ("def body(): pass\ntest_it = body\n", "test_it"),
], ids=["on a method", "inside a class", "the same name", "another function", "with a mark", "under a linked one", "assigned"])
def test_a_function_that_is_not_the_tests_own_gives_no_credit(lanes, source, name):
    """Also where the wrapper calls the test: nobody can see it. The list can name it with that reason."""
    found, good, text = lanes(source)
    assert found == {f"{FILE}::{name}": UNKNOWN} and not good, text
    assert lanes(source, found)[:2] == ({}, True)


@pytest.mark.parametrize("source", [
    "import functools\nclass TestThat:\n    def linked(test):\n        @functools.wraps(test)\n        def inner(self): return test(self)\n        return inner\n"
    "    @linked\n    def test_it(self): pass\n",
    "class Base:\n    def test_it(self): pass\n    @staticmethod\n    def test_still(): pass\nclass TestThat(Base): pass\n",
    "from other_tests import test_there as test_it\nfrom other_tests import *\n",
    "def made():\n    class TestThat:\n        def test_it(self): pass\n    return TestThat\nTestThat = made()\n",
], ids=["linked in a class", "inherited", "imported", "a made class"])
def test_the_own_function_is_found_where_it_is_defined(lanes, tmp_path, source):
    (tmp_path / "tree/other_tests.py").write_text("def test_there(): pass\ndef test_star(): pass\n")
    found, good, text = lanes(source)
    assert good and not found, text


BESIDE = "from pathlib import Path\ndef test_it(): Path('called').touch()\n"


@pytest.mark.parametrize("source, credited", [
    ("from there.test_use import test_it\n", True),
    ("from there.test_use import test_it as other\ndef swap(test): return other\n@swap\ndef test_it(): assert False\n", False),
    ("from there.test_use import test_it\nother = test_it\ndef swap(test): return other\n@swap\ndef test_it(): assert False\n", False),
    ("import there.test_use\ntest_it = there.test_use.test_it\n", False),
], ids=["imported", "a stand-in", "imported and defined", "assigned"])
def test_a_file_of_the_same_name_elsewhere_is_another_file(lanes, tmp_path, source, credited):
    (tmp_path / "tree/there").mkdir()
    (tmp_path / "tree/there/test_use.py").write_text(BESIDE)
    found, good, text = lanes(source)
    assert (tmp_path / "tree/called").is_file(), "it ran, whatever is said about it"
    assert (found, good) == (({}, True) if credited else ({FILE + "::test_it": UNKNOWN}, False)), text


def test_a_name_is_made_once_and_a_test_cannot_change_it(lanes):
    found, good, text = lanes("""import getpass, os, platform
from scripts.ci import record
@pytest.mark.parametrize('a', ['/lab/work/x', os.path.expanduser('~') + '/x', platform.node() + ' x'])
def test_it(a, monkeypatch):
    monkeypatch.setattr(record, '_known', lambda: {'/lab/work': 'work'})
    monkeypatch.setattr(platform, 'node', lambda: 'another')
    monkeypatch.setattr(getpass, 'getuser', lambda: 'another')
def test_skips(monkeypatch):
    monkeypatch.setattr(record, '_known', lambda: {})
""")
    assert good and not found, text


def lane_ids(first, second):
    """One test with other parameters in the engine lane."""
    return (f"import os\nhere = {second!r} if os.getenv('{ENGINE}') else {first!r}\n"
            "@pytest.mark.parametrize('b', [here[1]])\n@pytest.mark.parametrize('a', [here[0]])\ndef test_it(a, b):\n"
            f"    if not os.getenv('{ENGINE}'): pytest.skip('no engine')\n")


@pytest.mark.parametrize("first, second, told", [
    (("a-b", "c"), ("a", "b-c"), True), (("a", "b-c"), ("a-b", "c"), True), (("a-b", "c"), ("a-b", "c"), False)], ids=["one", "turned", "the same"])
def test_one_name_for_two_lists_of_ids_proves_neither(lanes, first, second, told):
    name, source = f"{FILE}::test_it[a-b-c]", lane_ids(first, second)
    found, good, text = lanes(source)
    assert good is not told and list(found) == [name] * told, text
    if told:
        assert "One name stands for different parameters in two lanes" in text and "Give the parameters ids that differ" in text
        assert '["a-b", "c"] in outcomes-' in text and '["a", "b-c"] in outcomes-' in text
        assert not lanes(source, found)[1], "no line of the list covers it"


def test_an_imported_wrapper_gives_no_credit(lanes, tmp_path):
    (tmp_path / "tree/other_tests.py").write_text(OPAQUE + "@opaque\ndef test_there(): pass\n")
    assert lanes("from other_tests import test_there as test_it\n")[0] == {FILE + "::test_it": UNKNOWN}


PATHS = ["/Synthetic Folder/part/drawing.bin", "/홈 폴더/사진 모음/부품 그림.png", "C:\\사용자 이름\\part\\drawing.bin", "D:/Synthetic Folder/drawing.bin",
         "\\\\server name\\사진 모음\\drawing.bin", "//server/공유 폴더/drawing.bin", "\\Synthetic Folder\\drawing.bin", "/ leading/drawing.bin",
         "/drawing.bin", "file:///Synthetic Folder/drawing.bin", "/a#b (c)/[d]/drawing.bin"]


@pytest.mark.parametrize("path", PATHS)
@pytest.mark.parametrize("text", ["missing {}", "missing '{}' here", "({})", "x={}, y", "no part at {}: gone", "경로 {}"])
def test_no_part_of_an_absolute_path_is_left(path, text):
    for written in (path, repr(path)[1:-1]):
        told = record.public(text.format(written))
        assert told.startswith(text.split("{}")[0]) and "<path>" in told
        assert not any(part in told for part in ("drawing", "Synthetic", "Folder", "사진", "폴더", "사용자", "server", "그림", "leading"))


@pytest.mark.parametrize("text", ["camera / driver", "SAM2 / Grounding DINO (A / B)", "and/or, N/A, 3/4", "backend/tests/test_use.py:3: in test_it", "../x ./y",
                                  "GET /api/v2/projects/p?x=1 gave 409", "http://127.0.0.1:80/login", "<b>x</b>", "\\ud569\\uaca9"])
def test_what_is_no_path_is_left_as_it_is(text):
    assert record.public(text) == text


LINUX = {"/home/someone/site/repo": "work", "/home/someone": "home", "/home/someone/env": "python", "/tmp": "tmp", "/tmp/pytest-of-someone": "tmp"}
WINDOWS = {"D:\\a\\site\\repo": "work", "C:\\Users\\Some One": "home", "C:\\Users\\SOMEON~1\\AppData\\Local\\Temp": "tmp"}


@pytest.mark.parametrize("own, text, told", [
    (LINUX, "assert [('drift', '/home/someone/site/repo/t/second')] == [('copy', '/home/someone/site/repo/t/second'), 3]",
     "assert [('drift', '<work>/t/second')] == [('copy', '<work>/t/second'), 3]"),
    (LINUX, "/home/someone/env/bin/python: in /tmp/pytest-of-someone/pytest-0/a, not /home/someone.", "<python>/bin/python: in <tmp>/pytest-0/a, not <home>."),
    (LINUX, "no '/tmp/Synthetic Folder/사진 모음/a b.png' here", "no '<tmp>/Synthetic Folder/사진 모음/a b.png' here"),
    (LINUX, "copy /tmp/a b/c to /mnt/share/x and /tmp/d", "copy <tmp>/a b/c to <path>"),
    (LINUX, "PATH=/home/someone/env/bin:/opt/tool/bin:/tmp", "PATH=<python>/bin:<path>"),
    (LINUX, "gcc -I/home/someone/env/include file:///tmp/a", "gcc -I<python>/include file://<tmp>/a"),
    (LINUX, "at /home/someone/site/repository/x", "at <home>/site/repository/x"),
    (LINUX, "at /home/someone-else/x, then /tmp/a", "at <path>"),
    (LINUX, "at /mnt/home/someone/x", "at <path>"),
    (LINUX, "at /home/someone/site/repo/../../x", "at <path>"),
    (LINUX, "at /tmp/a/../../mnt/x", "at <path>"),
    (LINUX, "at /tmp/a b/../../mnt/x", "at <path>"),
    (LINUX, "at /tmp/a b/c d/.. and more", "at <path>"),
    (LINUX, "from /tmp/a, not ../b or a/...", "from <tmp>/a, not ../b or a/..."),
    (WINDOWS, "a D:\\a\\site\\repo\\x y\\..\\..\\other z", "a <path>"),
    (LINUX, "docs/tmp/x and ../tmp/y", "docs/tmp/x and ../tmp/y"),
    (WINDOWS, "a D:\\a\\site\\repo\\tests\\x y.py:3: b C:\\Users\\Some One\\z", "a <work>\\tests\\x y.py:3: b <home>\\z"),
    (WINDOWS, repr("D:\\a\\site\\repo\\t\\new") + " == 1", "'<work>\\\\t\\\\new' == 1"),
    (WINDOWS, "d:/a/site/repo/x and c:\\users\\someon~1\\appdata\\local\\temp\\y", "<work>/x and <tmp>\\y"),
    (WINDOWS, "D:\\a\\site\\repo\\x to C:\\ProgramData\\y and more", "<work>\\x to <path>"),
    (WINDOWS, "C:\\Users\\Another\\x", "<path>"),
    ({}, "a b, then /tmp/a", "a b, then <path>"),
])
def test_a_folder_of_this_run_becomes_its_role_and_the_line_goes_on(monkeypatch, own, text, told):
    monkeypatch.setattr(record, "_known", lambda: own)
    assert record.public(text) == told
    assert record.public(told) == told, "the lane reads the output of pytest once more"


def test_a_name_is_the_same_in_every_lane(tmp_path):
    """One lane has its files in /tmp and another one does not. A folder that only this machine has becomes its role."""
    (tmp_path / "test_use.py").write_text("import os, pytest\n@pytest.mark.parametrize('a', ['/tmp/x', os.environ['HOME'] + '/x'])\ndef test_it(a): pass\n")
    for number, folder in enumerate(("/tmp", str(tmp_path))):
        subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", f"--basetemp={tmp_path / 't'}", "-p", "scripts.ci.record", "--record",
                        f"{number}.xml", "test_use.py"], cwd=tmp_path, check=True, capture_output=True,
                       env=dict(os.environ, PYTHONPATH=str(ROOT), TMPDIR=folder, HOME=f"/home/someone{number}"))
        rows = ElementTree.parse(tmp_path / f"{number}.xml").iter("test")
        assert [row.get("name") for row in rows] == ["test_use.py::test_it[/tmp/x]", "test_use.py::test_it[<home>/x]"]


@pytest.mark.parametrize("text, told", [
    ("machine-7 of tester: USER=tester", "<host> of <user>: USER=<user>"), ("/tmp/jobs/tester/x", "<tmp>/jobs/<user>/x"),
    ("testers, my_tester and retester", "testers, my_tester and retester"), ("<user>@<host> in <tmp>/a", "<user>@<host> in <tmp>/a"),
])
def test_the_account_and_the_host_are_whole_words(monkeypatch, text, told):
    monkeypatch.setattr(record, "_known", lambda: {"/tmp": "tmp"})
    monkeypatch.setattr(record.platform, "node", lambda: "machine-7")
    monkeypatch.setattr(record.getpass, "getuser", lambda: "tester")
    assert record.public(text) == record.reason(text) == told == record.public(told)
    monkeypatch.setattr(record.getpass, "getuser", lambda: "me")
    assert record.public("me and tester") == "me and tester", "two letters are left"


def test_the_base_folder_of_pytest_is_a_folder_of_the_run_and_its_parent_is_not(tmp_path):
    """The Windows lanes name one below the common data folder, outside of the work folder, the home and the temporary folder."""
    for name in ("tree", "t", "common data"):
        (tmp_path / name).mkdir()
    (tmp_path / "tree/test_use.py").write_text("""import pytest
@pytest.mark.parametrize('at', ['a b', '..', '../../beside', '../../checks-old', 'a b/../../../beside'])
def test_it(tmp_path, at): pytest.skip(f'no {tmp_path}/{at}/x')
""")
    subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", f"--basetemp={tmp_path / 'common data/checks'}", "-p", "scripts.ci.record",
                    "--record", "0.xml", "test_use.py"], cwd=tmp_path / "tree", check=True, capture_output=True,
                   env=dict(os.environ, PYTHONPATH=str(ROOT), TMPDIR=str(tmp_path / "t"), HOME="/home/someone0"))
    told = [row.get("why") for row in ElementTree.parse(tmp_path / "tree/0.xml").iter("test")]
    assert sorted(told) == ["no <path>"] * 4 + ["no <tmp>/test_it_a_b_0/a b/x"]


def test_a_neighbour_of_the_base_folder_is_no_folder_of_the_run(monkeypatch):
    monkeypatch.setattr(record, "BASES", ["/srv/common data/checks"])
    record._known.cache_clear()
    try:
        assert record.public("/srv/common data/checks/x == 1") == "<tmp>/x == 1"
        for other in ("/srv/common data", "/srv/common data/other/x", "/srv/common data/checks-old/x"):
            assert record.public(f"at {other}") == "at <path>"
    finally:
        record._known.cache_clear()


def test_the_folders_of_this_run_are_known():
    roles = record._known()
    assert roles[str(Path.cwd())] == "work" and set(roles.values()) <= {"work", "home", "tmp", "python"}
    assert record.public(f"in {sys.prefix}/lib and {tempfile.gettempdir()}/pytest-of-{getpass.getuser()}/x") == "in <python>/lib and <tmp>/x"


def test_the_output_of_a_lane_shows_roles_and_nothing_of_the_machine(tmp_path, monkeypatch, capsys):
    """What pytest prints, and what a test writes past it. The name of a test stays whole, with the route in it."""
    (tmp_path / "test_use.py").write_text("""import atexit, os, pytest
atexit.register(lambda: os.write(2, 'left /홈 폴더/drawing.bin\\n'.encode()))
@pytest.mark.parametrize('page', ['/login', '/projects/p'])
def test_page(page, tmp_path):
    file = tmp_path / ('Synth' + 'etic Folder') / ('draw' + 'ing.bin')   # a trace shows this line
    print('printed', file)
    assert not open(file)
def test_skips(): pytest.skip('missing /Synthetic Folder/drawing.bin')
""", encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("PYTHONPATH", str(ROOT))
    assert suite.run([["test_use.py"]], tmp_path / "out") == 1
    told = capsys.readouterr().out
    assert "FAILED test_use.py::test_page[/login] - " in told and "FAILED test_use.py::test_page[/projects/p] - " in told
    assert "left <path>" in told and "missing <path>" in told and "홈" not in told
    printed = [line for line in told.splitlines() if line.startswith("printed ")]
    assert len(printed) == 2 and all(line.startswith("printed <tmp>/") and line.endswith("/Synthetic Folder/drawing.bin") for line in printed)
    assert "No such file or directory: '<tmp>/" in told
    assert not any(part in told for part in (tempfile.gettempdir(), str(tmp_path), str(ROOT), str(Path.home()), sys.prefix))
    names = {row.get("name") for row in ElementTree.parse(tmp_path / "out/0.xml").iter("test")}
    assert names == {"test_use.py::test_page[/login]", "test_use.py::test_page[/projects/p]", "test_use.py::test_skips"}


def test_every_hosted_run_of_the_tests_goes_through_the_plugin():
    for name in ("ci.yml", "ci-fast.yml", "line-windows.yml"):
        runs = [line for job in workflow(name)["jobs"].values() for step in job["steps"] for line in step.get("run", "").splitlines()
                if "-m pytest" in line]
        assert runs and all("-p scripts.ci.record --record" in line for line in runs), name


def test_a_record_that_cannot_be_read_shows_no_folder(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(outcomes, "LANES", dict(backend=(1, 1)))
    (tmp_path / "outcomes-backend").mkdir()
    for text in ('<outcomes attempt="1"><test name="backend/tests/test_gone.py::test_it" outcome="passed" entered="yes"/></outcomes>', "<outcomes"):
        (tmp_path / "outcomes-backend/0.xml").write_text(text)
        assert outcomes.main([str(tmp_path)]) == 1
        told = capsys.readouterr().out
        assert "The records cannot be read" in told and str(tmp_path) not in told and told.endswith("NOT every test is accounted for.\n")


def test_reasons_are_compared_one_by_one(tmp_path):
    test, both, one = "a.py::test_it", frozenset(["camera", "driver"]), frozenset(["camera / driver"])

    def lane(*reasons):
        return [{test: [("skipped", reason)]} for reason in reasons]
    path = tmp_path / "list.txt"
    for text, said in (("[driver]\n[camera]\na.py::test_it\n", both), ("[camera / driver]\na.py::test_it\n", one),
                       ("[lens]\nb.py::test_it\n[driver]\n\n# by hand\n[camera]\na.py::test_it\n", both)):
        path.write_text(text)
        listed = {test: outcomes.known(path)[test]}
        assert listed == {test: said}
        assert (outcomes.join(lane("camera", "driver"), listed) == ([], [])) is (said == both)
        assert (outcomes.join(lane("camera / driver", "camera / driver"), listed) == ([], [])) is (said == one)
        for other in (("camera",), ("camera", "driver", "lens"), ("camera / driver", "driver"), ("camera / driver", "camera", "driver")):
            (stale,) = outcomes.join(lane(*other), listed)[1]
            assert "and what happens is " + " ".join(f"[{reason}]" for reason in sorted(set(other))) in stale[1]


def test_the_list_cannot_name_what_runs_or_is_gone(lanes):
    found, good, text = lanes("def test_it(): pass\n", dict.fromkeys([FILE + "::test_it", FILE + "::test_gone"], "waiting"))
    assert list(found) == [FILE + "::test_gone", FILE + "::test_it"] and not good
    assert "no lane collected it" in text and "a lane runs it" in text


def test_a_lane_without_results_and_a_file_without_tests_are_told(lanes):
    _, good, text = lanes("def test_it(): pass\n", engine=False)
    assert not good and "outcomes-engine: 0 of 1 result files" in text
    found, good, text = lanes("def helper(): pass\n")
    assert list(found) == [FILE] and not good and "No lane collected anything" in text


@pytest.mark.parametrize("text", ["a.py::test_it\n", "[one]\na.py::test_it\n[two]\na.py::test_it\n"])
def test_every_line_of_the_list_has_one_reason(tmp_path, text):
    path = tmp_path / "list.txt"
    path.write_text(text)
    with pytest.raises(ValueError):
        outcomes.known(path)


def test_every_test_on_the_list_is_there_and_is_skipped(tmp_path):
    """Use the history of the backend lane, even when the developer has unpublished revisions (R808)."""
    from backend.tests.test_published_receipts import FIRST, SECOND, NO_FETCH

    listed = {test: why for test, why in outcomes.known().items() if test.startswith("backend/")}
    env = {key: value for key, value in os.environ.items()
           if not key.startswith(("MODU_", "MV_", "PYTEST_", "TORCH_HOME", "HF_", "XDG_CACHE", "VISION_QA_", "VISION_AI_STUDIO_REAL"))}
    (tmp_path / "home").mkdir()
    # Give the nested tests just HEAD and the public commits the lane fetched.
    # Keep the working files (including local edits) and the developer's git history untouched.
    history = tmp_path / "history"
    public = [(ROOT / "scripts/acceptance/published_version").read_text().strip(), FIRST, SECOND]
    here = [rev for rev in public if not subprocess.run(
        ["git", "cat-file", "-e", rev + "^{commit}"], cwd=ROOT, capture_output=True).returncode]
    if subprocess.check_output(["git", "rev-parse", "--is-shallow-repository"], cwd=ROOT).strip() == b"false":
        subprocess.run(["git", "init", "-q", "--bare", str(history)], check=True)
        subprocess.run(["git", "fetch", "--quiet", "--depth=1", "--no-tags", str(ROOT),
                        "HEAD:refs/heads/lane", *here], cwd=history, check=True)
        subprocess.run(["git", "symbolic-ref", "HEAD", "refs/heads/lane"], cwd=history, check=True)
        env.update(GIT_DIR=str(history), GIT_WORK_TREE=str(ROOT))
    writers = "backend/tests/test_published_receipts.py::test_each_published_first_notice"
    done = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", f"--basetemp={tmp_path / 't'}", *listed, writers,
                           "-p", "scripts.ci.record", "--record", str(tmp_path / "0.xml")], cwd=ROOT,
                          env=dict(env, CUDA_VISIBLE_DEVICES="", HOME=str(tmp_path / "home")),
                          capture_output=True, encoding="utf-8", errors="replace")
    assert done.returncode in (0, 5), done.stdout[-3000:] + done.stderr[-3000:]
    seen = outcomes.read([tmp_path / "0.xml"])
    for name, rev in (("December 4", FIRST), ("December 17", SECOND)):
        result, = seen.pop(f"{writers}[{name}]")
        if rev in here:
            assert result == ("passed", "")
        else:
            assert env.get("RECEIPT_FETCH_FAILED") == "1" and result == ("skipped", NO_FETCH)
    assert {test for test, states in seen.items() if {state for state, _ in states} != {"skipped"}} == set()
    assert seen.keys() == listed.keys()
    # The other lanes can stop at a second need. The list holds both then.
    assert {test: why for test, ((_, why),) in seen.items() if why not in listed[test]} == {}
    source = {test: test.split("::")[1].split("[")[0] for test in outcomes.known() if not test.startswith("backend/")}
    assert all(f"def {name}(" in (ROOT / test.split("::")[0]).read_text(encoding="utf-8") for test, name in source.items())


def test_a_record_of_an_earlier_attempt_is_told(lanes, monkeypatch, tmp_path):
    """A job that ran again and left nothing, and a job that did not run again: what lies there is of the attempt before."""
    monkeypatch.setenv("GITHUB_RUN_ATTEMPT", "1")
    assert lanes("def test_it(): pass\n")[:2] == ({}, True)
    monkeypatch.setenv("GITHUB_RUN_ATTEMPT", "2")
    _, good, text = lanes("def test_it(): pass\n", engine=False)
    assert not good and "outcomes-engine: 0.xml is of attempt 1, and the newest is 2" in text and "outcomes-backend: 0.xml is" not in text
    monkeypatch.delenv("GITHUB_RUN_ATTEMPT")   # by hand, on files that were fetched
    assert not outcomes.report(tmp_path / "results", tmp_path / "tree", {})[1]
    monkeypatch.setenv("GITHUB_RUN_ATTEMPT", "2")
    assert lanes("def test_it(): pass\n")[:2] == ({}, True)
    monkeypatch.setenv("GITHUB_RUN_ATTEMPT", "3")
    assert not outcomes.report(tmp_path / "results", tmp_path / "tree", {})[1], "only the join ran again"


def test_a_record_holds_five_fields_and_nothing_else(tmp_path):
    """The record of a hosted run is public. Every value below is made up."""
    (tmp_path / "test_use.py").write_text(f"""import platform, pytest, sys
def test_fails(record_property, tmp_path):
    record_property('private-property', 'private-value')
    print('private-output'); print('private-error', file=sys.stderr)
    assert False, f'private-text {{tmp_path}}'
@pytest.fixture
def late():
    yield
    raise RuntimeError('private-teardown')
def test_ends(late): pass
@pytest.mark.xfail(reason='private-expected')
def test_expected(): raise ValueError('private-cause')
@pytest.mark.parametrize('part', ['one', 'two', 'three'])
def test_skips(part, tmp_path):
    pytest.skip({{'one': 'no tool in /private-mount/private-folder', 'three': f'no {{tmp_path}}/tool x', 'two': f'not on {{platform.node()}}\\nprivate-line'}}[part])
def test_windows(): pytest.skip(r'no C:\\Users\\private name\\tool')
""", encoding="utf-8")
    (tmp_path / "test_closed.py").write_text("import pytest\npytest.skip('no engine', allow_module_level=True)\n")
    (tmp_path / "test_wrong.py").write_text("raise RuntimeError('private-import')\n")
    done = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "--continue-on-collection-errors", "-p", "scripts.ci.record",
                           "--record", "out/0.xml", "."], cwd=tmp_path, env=dict(os.environ, PYTHONPATH=str(ROOT), GITHUB_RUN_ATTEMPT="7"), capture_output=True)
    assert done.returncode == 1, done.stdout
    text = (tmp_path / "out/0.xml").read_text(encoding="utf-8")
    assert "private" not in text and str(tmp_path) not in text and platform.node() not in text
    tree = ElementTree.fromstring(text)
    assert tree.tag == "outcomes" and tree.attrib == {"attempt": "7"} and {row.tag for row in tree} == {"test"}
    assert not any(row.text or row.tail or len(row) or row.attrib.keys() - {"name", "outcome", "entered", "why", "ids"} for row in tree)
    assert {row.get("name"): row.get("ids") for row in tree if row.get("ids")} == {f"test_use.py::test_skips[{part}]": f'["{part}"]' for part in ("one", "two", "three")}
    below = next(row for row in tree if row.get("name") == "test_use.py::test_skips[three]")
    assert re.fullmatch(r"no <tmp>/pytest-\d+/test_skips_three_0/tool x", below.get("why"))
    tree.remove(below)
    assert {row.get("name"): (row.get("outcome"), row.get("entered"), row.get("why")) for row in tree} == {
        "test_closed.py": ("skipped", "no", "no engine"), "test_wrong.py": ("failed", "no", None),
        "test_use.py::test_ends": ("failed", "yes", None), "test_use.py::test_expected": ("expected failure", "yes", None),
        "test_use.py::test_fails": ("failed", "yes", None), "test_use.py::test_skips[one]": ("skipped", "yes", "no tool in <path>"),
        "test_use.py::test_skips[two]": ("skipped", "yes", "not on <host>"), "test_use.py::test_windows": ("skipped", "yes", "no <path>")}


def test_the_backend_lane_has_what_its_tests_would_skip_for():
    """The published versions and Python 3.10 must be available before the suite starts."""
    steps = workflow("ci.yml")["jobs"]["backend"]["steps"]
    tests = next(at for at, step in enumerate(steps) if "scripts.ci.suite backend" in step.get("run", ""))
    fetch, = [step for step in steps[:tests] if "git fetch" in step.get("run", "")]
    from backend.tests.test_published_receipts import FIRST, SECOND
    assert fetch["run"].splitlines() == [
        "version=$(cat scripts/acceptance/published_version)", f"first={FIRST}", f"second={SECOND}",
        'git fetch --no-tags --depth=1 origin "$version"', 'git cat-file -e "$version^{commit}"',
        'if git fetch --no-tags --depth=1 origin "$first" "$second"; then',
        '  git cat-file -e "$first^{commit}"', '  git cat-file -e "$second^{commit}"', 'else',
        "  echo 'RECEIPT_FETCH_FAILED=1' >> \"$GITHUB_ENV\"", 'fi']
    assert fetch.keys() == {"name", "run"}, "it runs always, and its failure ends the job"
    assert {"python-version": "3.10", "architecture": "x64", "update-environment": False} in [step.get("with") for step in steps[:tests]]


def test_every_lane_leaves_its_results_and_nothing_else():
    jobs, kept = workflow("ci.yml")["jobs"], {}
    # Only the plugin writes there: no lane makes the full result files of pytest.
    assert "junit" not in str(jobs) and "junit" not in (ROOT / "scripts/ci/suite.py").read_text(encoding="utf-8")
    assert str(jobs).count("-p scripts.ci.record --record") == 3
    for name, job in jobs.items():
        for step in job["steps"]:
            if "upload-artifact" in step.get("uses", ""):
                assert step["if"] == "${{ !cancelled() }}" and step["with"].pop("path") == "${{ runner.temp }}/outcomes/*.xml"
                (axis, parts), = job.get("strategy", {}).get("matrix", {"": [""]}).items()
                kept |= {step["with"]["name"].replace("${{ matrix." + axis + " }}", str(part)):
                         str(job["steps"]).count("outcomes/0.xml") + str(job["steps"]).count("outcomes\\\\0.xml")
                         + str(job["steps"]).count("outcomes\\\\1.xml")
                         or (3 if "--processes 3" in str(job["steps"]) else 1) for part in parts}
                assert step["with"] == {"name": step["with"]["name"], "retention-days": 7, "if-no-files-found": "error", "overwrite": True}
    assert kept == outcomes.expected()
    last = jobs["outcomes"]
    assert set(last["needs"]) == set(outcomes.LANES) and last["if"] == "${{ !cancelled() }}"
    assert last["permissions"] == {"contents": "read", "actions": "read"}
    assert "continue-on-error" not in str(jobs)


# ---------------------------------------------------------------- a selection that the fast lane cannot finish

SHA = "a" * 40


@pytest.fixture
def github(tmp_path, monkeypatch):
    """What GitHub answers for the runs of a workflow. Every question is kept."""
    runs, asked = {}, []

    def answer(command, **_):
        path = command[2]
        asked.append(path)
        found = next((value for key, value in runs.items() if key in path), [])
        return subprocess.CompletedProcess(command, 0, json.dumps(found))
    monkeypatch.setattr(related_checks.subprocess, "run", answer)
    return runs, asked


def test_the_whole_package_is_not_started_and_cannot_be_merged_without_the_full_regression(tmp_path, monkeypatch, capsys, github):
    runs, asked = github
    files, output, summary = tmp_path / "files", tmp_path / "output", tmp_path / "summary"
    files.write_text("\n".join(suite.discover("backend")))
    monkeypatch.setenv("GITHUB_OUTPUT", str(output))
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))
    monkeypatch.setattr(suite, "run", lambda *_: pytest.fail("a part of it was started"))
    monkeypatch.setattr(sys, "argv", ["suite", "backend", "--plan", "--selection", str(files), "--part", "1/4", "--processes", "3"])
    assert suite.main() == 0
    assert output.read_text() == "fits=false\n" and "full regression on this exact head decides" in summary.read_text().replace("\n", " ")

    # The fast lane of this head is green now. The gate asks for the full regression only, and for this commit only.
    gate = ["full-regression", "--repo", "o/r", "--sha", SHA]
    done = dict(head_sha=SHA, status="completed", conclusion="success")
    runs["ci-fast.yml"] = [done]
    for full, passes in (([], False), ([dict(done, head_sha="b" * 40)], False), ([dict(done, status="in_progress", conclusion=None)], False),
                         ([dict(done, conclusion="failure")], False), ([dict(done, conclusion="cancelled")], False),
                         ([dict(done, conclusion="skipped")], False), ([done], True)):
        runs["workflows/ci.yml/"] = full
        assert related_checks.main(gate) == (0 if passes else 1), full
    assert set(asked) == {f"repos/o/r/actions/workflows/ci.yml/runs?head_sha={SHA}&per_page=50"}


def test_the_gate_reads_the_whole_history_of_a_head_or_refuses(monkeypatch, capsys):
    """GitHub lists by creation, and a run that is started again keeps its place."""
    history, asked = [], []

    def answer(command, **_):
        page = int((re.search(r"&page=(\d+)$", command[2]) or [0, 1])[1])
        asked.append(page)
        return subprocess.CompletedProcess(command, 0, json.dumps(history[(page - 1) * 50:page * 50]))
    monkeypatch.setattr(related_checks.subprocess, "run", answer)
    gate = ["full-regression", "--repo", "o/r", "--sha", SHA]
    for older, pages in ((48, 1), (49, 2), (50, 2), (120, 3)):
        history[:], asked[:] = [started("success", 2)] * older + [started("failure", 3)], []
        assert related_checks.main(gate) == 1 and "it ended with failure" in capsys.readouterr().out
        assert asked == list(range(1, pages + 1))
    history[:], asked[:] = [started("success", 2)] * (50 * related_checks.HISTORY_PAGES), []
    assert related_checks.main(gate) == 1
    assert capsys.readouterr().out.startswith(f"Refused: {SHA} has 500 full regressions or more") and len(asked) == related_checks.HISTORY_PAGES


def test_a_run_without_a_start_was_created():
    run = dict(started("None", 2), run_started_at=None, created_at="2026-12-30T02:00:00Z")
    assert ", created 2026-12-30T02:00:00Z, is the newest" in related_checks.gate_decision([run], SHA)[1]
    assert ", at an unknown time, is the newest" in related_checks.gate_decision([dict(run, created_at=None)], SHA)[1]


@pytest.mark.parametrize("runs, passes", [
    ("failure 2, success 1", False), ("success 1, failure 2", False), ("success 2, failure 1", True), ("timed_out 2, success 1", False),
    ("cancelled 2, success 1", False), ("cancelled 3, failure 2, success 1", False), ("cancelled 1", False), ("success 3, cancelled 2", True),
    ("None 2, success 1", False), ("None 3, failure 2, success 1", False), ("success 1, None 2", False), ("success 3, None 2", True)])
def test_the_full_regression_that_was_started_last_decides(runs, passes):
    """The number is the hour at which it was started. ``None`` still runs."""
    assert related_checks.gate_decision([started(*run.split()) for run in runs.split(", ")], SHA)[0] is passes


def started(told, hour, number=7, attempt=1):
    return dict(head_sha=SHA, status="in_progress" if told == "None" else "completed", conclusion=None if told == "None" else told, id=number,
                run_attempt=attempt, run_started_at=f"2026-12-30T0{hour}:00:00Z", created_at="2026-12-30T00:00:00Z", html_url="page")


def test_a_run_that_is_started_twice_after_a_success_decides_each_time():
    """GitHub lists a run once, with its last attempt. The gate names the run and says why it waits or refuses."""
    green, said = started("success", 1, number=5), []
    for told, hour, attempt in (("None", 2, 1), ("cancelled", 2, 1), ("None", 3, 2), ("failure", 3, 2), ("success", 4, 3)):
        passes, text = related_checks.gate_decision([started(told, hour, 9, attempt), green], SHA)
        assert f"run 9, attempt {attempt}, started 2026-12-30T0{hour}:00:00Z" in text and text.endswith("page")
        said.append((passes, text.split(":")[0], text))
    assert [row[:2] for row in said] == [(False, "Waiting"), (False, "Refused"), (False, "Waiting"), (False, "Refused"), (True, "Passed")]
    assert "not finished (in_progress)" in said[0][2] and "it was cancelled" in said[1][2] and "ended with failure" in said[3][2]
    # The run of the success itself is started again.
    assert related_checks.gate_decision([started("None", 6, 5, 2), started("success", 4, 9)], SHA)[1].startswith("Waiting: run 5, attempt 2")


def test_the_gate_runs_for_every_pull_request_on_its_own_head():
    flow = workflow("ci-merge-gate.yml")
    (name, job), = flow["jobs"].items()
    assert "pull_request" in flow["on"] and name == "full-regression" and not {"if", "continue-on-error", "needs"} & job.keys()
    step = job["steps"][-1]
    assert step["run"] == 'python scripts/ci/related_checks.py full-regression --repo "$REPO" --sha "$SHA"'
    assert step["env"]["SHA"] == "${{ github.event.pull_request.head.sha || github.sha }}" and not {"if", "continue-on-error"} & step.keys()
    # A job that waits for the others and is skipped would not make the run red.
    assert all(job.get("if", "") in ("", "${{ !cancelled() }}") for job in workflow("ci.yml")["jobs"].values())


def test_the_limit_is_measured_by_the_longest_process_of_a_part(monkeypatch, capsys):
    monkeypatch.setattr(suite, "SECONDS", {name: {"backend": suite.FAST_MINUTES * 60 + more} for name, more in (("a", 0), ("b", 1))})
    assert suite.plan(["test_a.py"], 4, 3) and not suite.plan(["test_a.py", "test_b.py"], 4, 3)
    assert suite.minutes(["test_a.py"] * 1, 4, 3) == suite.FAST_MINUTES
    steps = {step.get("id") or step.get("name"): step for step in workflow("ci-fast.yml")["jobs"]["backend"]["steps"]}
    assert "--plan" in steps["select"]["run"] and steps[related_checks.FAST_STEP]["if"] == "steps.select.outputs.fits != 'false'"
    assert suite.FAST_MINUTES < workflow("ci-fast.yml")["jobs"]["backend"]["timeout-minutes"]


def test_a_fast_run_that_started_nothing_does_not_count_as_checked(github):
    runs, _ = github
    runs["ci-fast.yml/runs"] = [[1, "a"], [2, "b"], [3, "c"]]
    runs["runs/1/jobs"], runs["runs/2/jobs"], runs["runs/3/jobs"] = ["skipped"] * 4, ["success"] * 4, ["success", "skipped"]
    assert related_checks.passed_fast_heads("o/r", "branch") == ["b"]
